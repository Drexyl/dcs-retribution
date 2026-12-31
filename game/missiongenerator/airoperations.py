"""What the mission script needs to run airfields and carriers.

See reckoning_airfields.lua and reckoning_carriers.lua.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional, TYPE_CHECKING

from dcs.task import Modulation

from game.radio.radios import MHz, Radio, RadioFrequency, RadioRange, RadioRegistry, kHz
from game.runways import RunwayData
from game.theater import Player
from game.theater.pathing import sea_paths

if TYPE_CHECKING:
    from game import Game
    from game.ato.flight import Flight
    from game.missiongenerator.missiondata import CarrierInfo, MissionData
    from game.settings import Settings
    from game.theater import ControlPoint

#: The part of the VHF band that civil and nearly all military radios have.
_ATIS_RADIO = Radio(
    "ATIS", (RadioRange(MHz(118), MHz(136), kHz(25), modulation=Modulation.AM),)
)

#: How much room a group of ships needs on both sides of its course, in metres.
_LANE_MARGIN = 3000
#: A shorter way isn't worth turning around for.
_SHORTEST_LANE = 10000
#: Seconds that a group of ships needs to turn around. The same as in the script.
_TURN_TIME = 420

#: Between two uses of the deck. In less time a carrier gets nowhere and back.
_WORTH_TURNING = 1200

#: What airboss.lua looks for.
_AIRBOSS_CARRIERS = ("cvn", "stennis", "forrestal")
_AIRBOSS_LHAS = ("lha", "tarawa", "hms_invincible", "essex")

_LAUNCH = (timedelta(minutes=-3), timedelta(minutes=8))
_RECOVERY = (timedelta(minutes=-10), timedelta(minutes=15))


def _has_option(settings: Settings, name: str, default: Any) -> Any:
    plugins = settings.plugins
    return plugins.get("reckoning") and plugins.get(f"reckoning.{name}", default)


@dataclass(frozen=True)
class PlayerAirfield:
    """An airfield that players of its side start from, land at or may divert to."""

    base: ControlPoint
    runway: RunwayData


def player_airfields(game: Game, mission_data: MissionData) -> list[PlayerAirfield]:
    bases = {
        cp.dcs_airport.name: cp
        for cp in game.theater.controlpoints
        if cp.dcs_airport is not None and cp.runway_is_operational()
    }
    found: dict[str, PlayerAirfield] = {}
    for flight in mission_data.flights:
        if not flight.client_units:
            continue
        for runway in (flight.departure, flight.arrival, flight.divert):
            base = bases.get(runway.airfield_name) if runway is not None else None
            if (
                runway is not None
                and base is not None
                and base.captured is flight.friendly
            ):
                found.setdefault(runway.airfield_name, PlayerAirfield(base, runway))
    return [found[name] for name in sorted(found)]


def assign_atis_frequencies(
    game: Game, mission_data: MissionData, registry: RadioRegistry
) -> dict[str, RadioFrequency]:
    """Returns the ATIS frequencies by the name of the airfield."""
    if not _has_option(game.settings, "atis", True):
        return {}
    return {
        airfield.runway.airfield_name: registry.alloc_for_radio(_ATIS_RADIO)
        for airfield in player_airfields(game, mission_data)
    }


def _frequency(frequency: RadioFrequency) -> dict[str, Any]:
    return {
        "frequency": frequency.mhz,
        "modulation": 0 if frequency.modulation is Modulation.AM else 1,
    }


def airfields_as_lua(game: Game, mission_data: MissionData) -> list[dict[str, Any]]:
    airfields = []
    for airfield in player_airfields(game, mission_data):
        base, runway = airfield.base, airfield.runway
        airport = base.dcs_airport
        assert airport is not None
        data: dict[str, Any] = {
            "base": str(base.id),
            "name": base.name,
            "airbase": airport.name,
            "side": 2 if base.captured.is_blue else 1,
            "x": base.position.x,
            "y": base.position.y,
        }
        if (atis := mission_data.atis.get(airport.name)) is not None:
            data["atis"] = _frequency(atis)
        if runway.atc is not None:
            data["tower"] = _frequency(runway.atc)
        if runway.tacan is not None:
            # MOOSE always reads out X-ray.
            if runway.tacan.band.name == "X":
                data["tacan"] = runway.tacan.number
        ils = [
            {"frequency": r.ils.mhz, "runway": r.runway_name}
            for r in RunwayData.for_pydcs_airport(game.theater, airport)
            if r.ils is not None
        ]
        if ils:
            data["ils"] = ils
        airfields.append(data)
    return airfields


def _windows(
    base: ControlPoint, flights: Iterator[Flight], start: datetime
) -> list[dict[str, float]]:
    """When aircraft launch from a carrier or come back, in seconds after the start."""
    windows = []
    for flight in flights:
        plan = flight.flight_plan
        if flight.departure is base:
            takeoff = plan.takeoff_time()
            windows.append((takeoff + _LAUNCH[0], takeoff + _LAUNCH[1]))
        if flight.arrival is base:
            landing = plan.landing_time
            windows.append((landing + _RECOVERY[0], landing + _RECOVERY[1]))
    merged: list[tuple[float, float]] = []
    for begin, end in sorted(windows):
        a, b = (begin - start).total_seconds(), (end - start).total_seconds()
        if b <= 0:
            continue
        if merged and a <= merged[-1][1] + _WORTH_TURNING:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((max(a, 0), b))
    return [{"from": a, "to": b} for a, b in merged]


def airboss_steers(settings: Settings, carrier: CarrierInfo) -> bool:
    """True if the Airboss plugin takes the carrier over. It goes by the type's name."""
    plugins = settings.plugins
    if not plugins.get("airboss") or not carrier.blue.is_blue:
        return False
    ship = carrier.ship_group.units[0].type.lower()
    if any(name in ship for name in _AIRBOSS_CARRIERS):
        return True
    return any(name in ship for name in _AIRBOSS_LHAS) and bool(
        plugins.get("airboss.enableForLHA", True)
    )


def _lane(
    game: Game, carrier: CarrierInfo, longest_use: float
) -> Optional[dict[str, Any]]:
    """The way into the wind that the mission file gives the carrier, if it is wide.

    None if land leaves too little of it for the longest time that the deck is needed.
    Then the carrier does better to keep to its route.
    """
    points = carrier.ship_group.points
    paths = sea_paths(game.theater)
    if len(points) < 2 or paths is None:
        return None
    start, finish = points[0].position, points[1].position
    length = start.distance_to_point(finish)
    course = start.heading_between_point(finish)
    needed = max(_SHORTEST_LANE, (longest_use + _TURN_TIME) * points[1].speed)
    while not paths.is_open(start, finish, _LANE_MARGIN):
        length *= 0.75
        if length < needed:
            return None
        finish = start.point_from_heading(course, length)
    return {
        "start": {"x": start.x, "y": start.y},
        "finish": {"x": finish.x, "y": finish.y},
        "course": course,
        "speed": points[1].speed,
    }


def carriers_as_lua(
    game: Game, mission_data: MissionData, start: datetime
) -> list[dict[str, Any]]:
    """The carriers that the script may steer."""
    if not _has_option(game.settings, "carriers", True):
        return []
    carriers = []
    for carrier in mission_data.carriers:
        if airboss_steers(game.settings, carrier):
            continue
        side = game.coalition_for(carrier.blue)
        flights = (f for package in side.ato.packages for f in package.flights)
        windows = _windows(carrier.base, flights, start)
        longest = max((w["to"] - w["from"] for w in windows), default=0)
        if (lane := _lane(game, carrier, longest)) is None:
            continue
        carriers.append(
            {
                "name": carrier.base.name,
                "base": str(carrier.base.id),
                "side": 2 if carrier.blue is Player.BLUE else 1,
                "group": carrier.group_name,
                "unit": carrier.unit_name,
                "tacan": f"{carrier.tacan} {carrier.callsign}",
                "windows": windows,
                **_frequency(carrier.freq),
                **lane,
            }
        )
    return carriers
