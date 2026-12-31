"""Kneeboard pages about the target, the threats and the task of a flight.

Everything here comes from what the flight's side knows. DCS can't deliver pictures of
the real place, so the target is drawn from the positions that are known.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from dcs import Point
from pyproj import CRS, Geod, Transformer

from game.ato.flighttype import FlightType
from game.ato.flightwaypointtype import FlightWaypointType
from game.intel.knowledge import (
    Knowledge,
    knowledge_of,
    sees_everything,
    site_of,
)
from game.intel.report import KnownUnit
from game.intel.searcharea import SearchArea
from game.logistics.stock import Stock
from game.theater import ControlPoint, FrontLine, TheaterGroundObject
from game.theater.missiontarget import MissionTarget
from game.theater.theatergroundobject import IadsGroundObject, NavalGroundObject
from game.transfers import SupplyOrder
from game.utils import Distance, meters, nautical_miles

if TYPE_CHECKING:
    from game.ato.flight import Flight
    from game.coalition import Coalition
    from game.missiongenerator.aircraft.flightdata import FlightData

#: What else is drawn around the target.
SURROUNDINGS = nautical_miles(5)
#: How close to the route an air defence must reach to be listed.
MARGIN = nautical_miles(10)
MOST_THREATS = 22
MOST_UNITS = 14

_ON_THE_WAY = frozenset(FlightWaypointType) - {
    FlightWaypointType.DIVERT,
    FlightWaypointType.BULLSEYE,
}


# Coordinates -------------------------------------------------------------------------


@lru_cache(maxsize=8)
def _to_utm(zone: int, north: bool) -> Transformer:
    crs = CRS.from_dict({"proj": "utm", "zone": zone, "south": not north})
    return Transformer.from_crs("EPSG:4326", crs, always_xy=True)


def mgrs(lat: float, lng: float) -> str:
    """The position to ten meters, such as 37T GG 1234 5678."""
    zone = _utm_zone(lat, lng)
    easting, northing = _to_utm(zone, lat >= 0).transform(lng, lat)
    band = "CDEFGHJKLMNPQRSTUVWX"[min(19, max(0, int((lat + 80) // 8)))]
    columns = ("ABCDEFGH", "JKLMNPQR", "STUVWXYZ")[(zone - 1) % 3]
    column = columns[int(easting // 100000) - 1]
    rows = "ABCDEFGHJKLMNPQRSTUV"
    row = rows[(int(northing // 100000) + (0 if zone % 2 else 5)) % 20]
    return (
        f"{zone}{band} {column}{row} "
        f"{int(easting % 100000 // 10):04} {int(northing % 100000 // 10):04}"
    )


def _utm_zone(lat: float, lng: float) -> int:
    if 56 <= lat < 64 and 3 <= lng < 12:
        # Norway and Svalbard have zones of their own.
        return 32
    if lat >= 72 and 0 <= lng < 42:
        return 31 if lng < 9 else 33 if lng < 21 else 35 if lng < 33 else 37
    return min(60, int((lng + 180) // 6) + 1)


_EARTH = Geod(ellps="WGS84")


def true_bearing(start: Point, end: Point) -> float:
    """In degrees. North on the flat map of DCS is up to 12 degrees off."""
    a, b = start.latlng(), end.latlng()
    return _EARTH.inv(a.lng, a.lat, b.lng, b.lat)[0] % 360


def positions_of(point: Point) -> tuple[str, str]:
    """Degrees, minutes and seconds, and MGRS."""
    where = point.latlng()
    return where.format_dms(include_decimal_seconds=True), mgrs(where.lat, where.lng)


# What is known -----------------------------------------------------------------------


@dataclass(frozen=True)
class DrawnUnit:
    position: Point
    name: str
    alive: bool


@dataclass(frozen=True)
class KnownSite:
    """An enemy site as a side sees it."""

    name: str
    position: Point
    units: tuple[DrawnUnit, ...]
    #: In meters. 0 if it is unknown or there is none.
    threat_range: float
    #: How sure and how old this is. Empty without fog of war.
    summary: str
    is_air_defense: bool
    #: Nobody knows what is there, so the range is only a guess.
    is_range_assumed: bool = False

    @property
    def main_type(self) -> str:
        """What there is most to fear, or most of."""
        names = [u.name for u in self.units if u.alive]
        return max(names, key=names.count) if names else ""


def known_site(coalition: Coalition, tgo: TheaterGroundObject) -> KnownSite | None:
    """None if the side doesn't know where it is."""
    owner = tgo.control_point.captured
    assumed = False
    if sees_everything(coalition.game, coalition.player, owner):
        units = tuple(DrawnUnit(u.position, u.type_name, u.alive) for u in tgo.units)
        threat = tgo.max_threat_range().meters
        name, position, summary = tgo.name, tgo.position, ""
    else:
        known = knowledge_of(coalition, tgo)
        if known is None or not known.is_exact:
            return None
        units = tuple(_drawn(known))
        threat = max((r for r, _ in known.ranges_to_avoid), default=0)
        name, position, summary = known.name, known.position, known.summary
        assumed = threat > 0 and not known.is_identified
    is_armed = isinstance(tgo, (IadsGroundObject, NavalGroundObject))
    return KnownSite(name, position, units, threat, summary, is_armed, assumed)


def _drawn(known: Knowledge) -> Iterator[DrawnUnit]:
    reported: dict[int, KnownUnit] = {u.id: u for u in known.units}
    # Where they stood when they were seen: the site may have moved since.
    now, then = known.tgo.position, known.position
    for unit in known.tgo.units:
        if (report := reported.get(unit.id)) is not None:
            at = unit.position + (then - now)
            yield DrawnUnit(at, report.name, report.alive)


def known_sites(coalition: Coalition) -> Iterator[KnownSite]:
    """Every enemy site that a side knows the place of."""
    for cp in coalition.game.theater.control_points_for(coalition.player.opponent):
        for tgo in cp.ground_objects:
            if (site := known_site(coalition, tgo)) is not None:
                yield site


@dataclass(frozen=True)
class Target:
    name: str
    position: Point
    #: Of the area to search or hunt in, in meters. 0 if it is a place.
    radius: float
    site: KnownSite | None
    #: Where the enemy is from there, in degrees, if it is a front line.
    enemy_heading: float | None = None

    @staticmethod
    def of(flight: FlightData) -> Target | None:
        """None if the flight has nothing to do at one place on the ground."""
        coalition = flight.squadron.coalition
        target: MissionTarget = flight.package.target
        if isinstance(target, SearchArea):
            return Target(target.name, target.position, target.radius, None)
        tgo = site_of(target)
        if tgo is not None and not tgo.is_friendly(coalition.player):
            site = known_site(coalition, tgo)
            if site is None:
                return None
            return Target(site.name, site.position, 0, site)
        if isinstance(target, FrontLine):
            heading = target.blue_forward_heading
            if not coalition.player.is_blue:
                heading = heading.opposite
            return Target(target.name, target.position, 0, None, heading.degrees)
        if isinstance(target, ControlPoint) and not target.is_fleet:
            return Target(target.name, target.position, 0, None)
        return None


@dataclass(frozen=True)
class Threat:
    site: KnownSite
    #: How close the route comes to it, in meters.
    passes: float
    #: The numbers of the waypoints before and after that.
    leg: tuple[int, int]

    @property
    def is_in_range(self) -> bool:
        return self.passes < self.site.threat_range

    @property
    def leg_text(self) -> str:
        first, second = self.leg
        return str(first) if first == second else f"{first}-{second}"


def threats_near(flight: FlightData, margin: Distance = MARGIN) -> list[Threat]:
    """Known air defences along the route. Those that reach the route the furthest come
    first, and those whose range is a guess last.
    """
    route = [
        (i, w.position)
        for i, w in enumerate(flight.waypoints)
        if w.waypoint_type in _ON_THE_WAY
    ]
    if not route:
        return []
    found = []
    for site in known_sites(flight.squadron.coalition):
        if site.threat_range <= 0 or not site.is_air_defense:
            continue
        passes, leg = min(
            (_distance_to_leg(site.position, a, b), (i, j))
            for (i, a), (j, b) in zip(route, route[1:] or route)
        )
        if passes <= site.threat_range + margin.meters:
            found.append(Threat(site, passes, leg))
    return sorted(
        found,
        key=lambda t: (
            t.site.is_range_assumed,
            t.passes - t.site.threat_range,
            t.site.name,
        ),
    )


def _distance_to_leg(spot: Point, a: Point, b: Point) -> float:
    dx, dy = b.x - a.x, b.y - a.y
    length = dx * dx + dy * dy
    t = ((spot.x - a.x) * dx + (spot.y - a.y) * dy) / length if length else 0.0
    t = max(0.0, min(1.0, t))
    return math.hypot(spot.x - a.x - t * dx, spot.y - a.y - t * dy)


# What to do --------------------------------------------------------------------------

CHECKLISTS: dict[FlightType, Sequence[str]] = {
    FlightType.BDA: (
        "Stay clear until the attack is over, then fly over the target.",
        "The pictures only count if you land at a friendly base.",
    ),
    FlightType.ELINT: (
        "Fly the racetrack. Radars that are on for a while are reported by themselves "
        "and marked on the F10 map.",
        "You are outside the reach of known air defences. Unknown ones may be closer.",
    ),
    FlightType.SURVEILLANCE: (
        "Stay on the racetrack and keep the area in sight.",
        "Report what you see: F10 menu, Reckoning.",
    ),
    FlightType.KILLBOX: (
        "The killbox is on the F10 map. Attack enemy vehicles inside it.",
        "Check for friendly troops before you attack near the front line.",
    ),
    FlightType.SCUD_HUNT: (
        "The area is on the F10 map. Launchers hide in it, with the rest of the site.",
        "Report the site when you find it, even if you can't attack: F10 menu.",
    ),
    FlightType.FAC_A: (
        "Find enemy vehicles from friendly territory.",
        "F10 menu, My mission: mark the nearest target on the map, or smoke it.",
        "Call in other flights on the package frequency.",
    ),
    FlightType.HVA_CAP: (
        "Stay between the enemy and the aircraft that you protect.",
        "Don't follow fighters that turn away.",
    ),
    FlightType.INTERCEPTION: (
        "Wait for the scramble call, on the ground or on the racetrack.",
        "F10 menu, My mission: where the nearest raid is.",
    ),
    FlightType.CONVOY_ESCORT: (
        "Look along the road ahead of the convoy.",
        "Attack what threatens it. Don't leave it for targets far away.",
    ),
    FlightType.MEDEVAC: (
        "Land at the aid station. Green smoke marks it once you are close.",
        "Stay on the ground for 30 seconds.",
        "Take the wounded to any friendly base. They count when you land there.",
    ),
    FlightType.SPECIAL_FORCES: (
        "Stay low. Land at the drop-off, which green smoke marks once you are close.",
        "Stay on the ground for 30 seconds.",
        "The team watches the target for the next turns.",
    ),
    FlightType.RUNWAY_REPAIR: (
        "The runway is damaged. In an aeroplane, drop the engineers over the airfield "
        "from below 1600 ft: F10 menu, My mission.",
        "In a helicopter, land there and wait 30 seconds.",
    ),
    FlightType.CSAR: (
        "The survivor is near the pickup point.",
        "Land or hover close to them, then take them to a friendly base.",
    ),
    FlightType.TRANSPORT: ("Land at the destination to deliver the load.",),
    FlightType.AIR_ASSAULT: (
        "Pick the troops up and drop them close to the target.",
        "Leave the area quickly. Others deal with the defences.",
    ),
}

#: Where these flights go, for the table on the page.
_PLACES = {
    FlightWaypointType.FIELD_LANDING: "Landing zone",
    FlightWaypointType.AIRDROP: "Drop",
    FlightWaypointType.PATROL_TRACK: "Racetrack",
    FlightWaypointType.PATROL: "Racetrack end",
    FlightWaypointType.CSAR_PICKUP: "Survivor",
    FlightWaypointType.PICKUP_ZONE: "Pickup",
    FlightWaypointType.DROPOFF_ZONE: "Drop-off",
    FlightWaypointType.CARGO_STOP: "Destination",
}


def places_of(flight: FlightData) -> list[tuple[int, str, Point]]:
    return [
        (i, _PLACES[w.waypoint_type], w.position)
        for i, w in enumerate(flight.waypoints)
        if w.waypoint_type in _PLACES
    ]


def cargo_of(flight: FlightData) -> list[str]:
    """What a transport flight carries, one line each."""
    planned: Flight | None = next(
        (f for f in flight.package.flights if str(f.id) == flight.flight_id), None
    )
    if planned is None or planned.cargo is None:
        return []
    cargo = planned.cargo
    route = f"{cargo.origin.name} to {cargo.destination.name}"
    if isinstance(cargo, SupplyOrder):
        return [route, *_describe_stock(cargo.cargo)]
    return [route] + [f"{count} x {unit}" for unit, count in cargo.units.items()]


def _describe_stock(stock: Stock) -> list[str]:
    lines = []
    if stock.fuel >= 0.5:
        lines.append(f"{stock.fuel:.0f} t of fuel")
    if stock.munitions >= 0.5:
        lines.append(f"{stock.munitions:.0f} t of munitions")
    lines += [f"{n} x {name}" for name, n in sorted(stock.weapons.items()) if n > 0]
    return lines[:8]


def scale_for(extent: float) -> float:
    """A round length for the scale bar, in meters."""
    for length in (50.0, 100, 200, 500, 1000, 2000, 5000, 10000, 20000):
        if length >= extent / 4:
            return length
    return 50000.0


def distance_text(length: float) -> str:
    return f"{length:.0f} m" if length < 1000 else f"{length / 1000:.0f} km"


def threat_range_text(site: KnownSite) -> str:
    text = f"{meters(site.threat_range).nautical_miles:.0f}"
    return f"{text}?" if site.is_range_assumed else text
