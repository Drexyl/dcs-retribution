"""Data handed to the in-mission A* pathing plugin (resources/plugins/astarpathing)."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from typing import Optional, TYPE_CHECKING

from dcs.unittype import ShipType, VehicleType
from dcs.weather import Wind

from game.data.units import UnitClass
from game.theater.controlpoint import NavalControlPoint
from game.theater.theatergroundobject import (
    CarrierGroundObject,
    CoastalSiteGroundObject,
    GenericCarrierGroundObject,
    NavalGroundObject,
    ShipGroundObject,
    VehicleGroupGroundObject,
)
from game.utils import Heading, mps

if TYPE_CHECKING:
    from game import Game
    from game.ato.flightplans.flightplan import FlightPlan
    from game.missiongenerator.luagenerator import LuaItem
    from game.missiongenerator.missiondata import MissionData
    from game.settings import Settings
    from game.theater import ControlPoint, Player, TheaterGroundObject
    from game.theater.theatergroup import TheaterGroup

PLUGIN_ID = "astarpathing"

# pydcs threat ranges are dominated by SAMs for warships, and by indirect fire for some
# vehicles. Cap them at something a ship or a vehicle column would actually stay out of.
MAX_WARSHIP_RANGE = 60000
MAX_GROUND_RANGE = 4000

# Classes that fire directly on vehicles. Artillery and SAMs are not avoided.
DIRECT_FIRE_CLASSES = {
    UnitClass.TANK,
    UnitClass.IFV,
    UnitClass.APC,
    UnitClass.ATGM,
    UnitClass.RECON,
}

# How long around a planned takeoff or landing the deck must be into the wind.
LAUNCH_BEFORE = timedelta(minutes=10)
LAUNCH_AFTER = timedelta(minutes=10)
RECOVERY_BEFORE = timedelta(minutes=10)
RECOVERY_AFTER = timedelta(minutes=15)
# Turning out of the wind for less than this is not worth it.
MIN_GAP = timedelta(minutes=15)

# Angle of the landing area relative to the keel in degrees, by pydcs ship ID. The
# supercarrier values match Moose's AIRBOSS so that both agree on the course.
DECK_ANGLES = {
    "CVN_71": -9.1359,
    "CVN_72": -9.1359,
    "CVN_73": -9.1359,
    "CVN_75": -9.1359,
    "Stennis": -9.1359,
    "VINSON": -9.1359,
    "Forrestal": -9.1359,
    "Essex": -9.1359,
    "KUZNECOW": -7.0,
    "CV_1143_5": -7.0,
    "ara_vdm": -8.0,
}

MIN_OPS_SPEED = 4.0  # knots
MAX_OPS_SPEED = 30.0  # knots
MAX_OFF_WIND = 45.0  # degrees


def pathing_enabled(settings: Settings) -> bool:
    return bool(settings.plugins.get(PLUGIN_ID, False))


def pathing_option(settings: Settings, mnemonic: str) -> bool:
    if not pathing_enabled(settings):
        return False
    return bool(settings.plugins.get(f"{PLUGIN_ID}.{mnemonic}", True))


def airboss_controls(settings: Settings, control_point: ControlPoint) -> bool:
    """True when Moose's AIRBOSS decides this carrier's recovery course."""
    if not control_point.captured.is_blue:
        return False
    if not settings.plugins.get("airboss", False):
        return False
    if isinstance(control_point, NavalControlPoint) and control_point.is_lha:
        return bool(settings.plugins.get("airboss.enableForLHA", True))
    return True


def flight_ops_course(
    wind: Wind, deck_angle: float, wind_over_deck: float
) -> tuple[Heading, float]:
    """The course and speed (knots) that put the wind down the landing area.

    This is the same calculation astar_carrier.lua makes in the mission, so that the
    BRC on the kneeboard is the course the ship steams. `wind.direction` is the direction
    the wind blows towards, as in DCS.
    """
    wind_speed = mps(wind.speed).knots
    upwind = math.radians((wind.direction + 180) % 360)
    angle = math.radians(deck_angle)
    cross = wind_over_deck * math.sin(angle)
    if wind_speed > abs(cross):
        speed = wind_over_deck * math.cos(angle) - math.sqrt(wind_speed**2 - cross**2)
    else:
        speed = wind_over_deck - wind_speed
    speed = max(MIN_OPS_SPEED, min(MAX_OPS_SPEED, speed))
    if wind_speed < 0.5 or abs(deck_angle) < 0.1:
        return Heading.from_degrees(round(math.degrees(upwind))), speed

    # The speed may have been limited, so search for the course with the least crosswind
    # on the deck rather than solving for it.
    best = 0.0
    best_cross = math.inf
    offset = -MAX_OFF_WIND
    while offset <= MAX_OFF_WIND:
        ship = math.radians(offset)
        # Apparent wind with the upwind direction as the x axis.
        ax = -wind_speed - speed * math.cos(ship)
        ay = -speed * math.sin(ship)
        deck = ship + angle
        crosswind = abs(ax * math.sin(deck) - ay * math.cos(deck))
        if crosswind < best_cross - 1e-9:
            best, best_cross = offset, crosswind
        offset += 0.5
    return Heading.from_degrees(round(math.degrees(upwind) + best) % 360), speed


def merge_windows(
    windows: Iterable[tuple[float, float]], min_gap: float
) -> list[tuple[float, float]]:
    merged: list[tuple[float, float]] = []
    for start, stop in sorted(windows):
        if merged and start - merged[-1][1] < min_gap:
            merged[-1] = (merged[-1][0], max(merged[-1][1], stop))
        else:
            merged.append((start, stop))
    return merged


class PathingDataGenerator:
    def __init__(
        self, game: Game, mission_data: MissionData, mission_start: datetime
    ) -> None:
        self.game = game
        self.mission_data = mission_data
        self.mission_start = mission_start

    def generate(self, root: LuaItem) -> None:
        self._front_line(root.add_item("FrontLine"))
        self._convoys(root.add_item("Convoys"))
        self._ships(root.add_item("Ships"))
        self._carriers(root.add_item("Carriers"))
        self._threats(root.add_item("Threats"))

    @staticmethod
    def _side(player: Player) -> str:
        return "blue" if player.is_blue else "red"

    def _front_line(self, items: LuaItem) -> None:
        prefer_roads = self.game.settings.perf_frontline_units_prefer_roads
        for info in self.mission_data.pathing_front_line:
            item = items.add_item()
            item.add_key_value("group", info.group_name)
            item.add_key_value("side", self._side(info.player))
            item.add_key_value("artillery", str(info.artillery).lower())
            item.add_key_value("preferRoads", str(prefer_roads).lower())
            item.add_key_value("retreatIndex", str(info.retreat_index or 0))
            if info.retreat is not None:
                item.add_key_value("retreatX", str(info.retreat.x))
                item.add_key_value("retreatY", str(info.retreat.y))

    def _convoys(self, items: LuaItem) -> None:
        for group_name, player in self.mission_data.pathing_convoys:
            item = items.add_item()
            item.add_key_value("group", group_name)
            item.add_key_value("side", self._side(player))

    def _ships(self, items: LuaItem) -> None:
        for group_name, player in self.mission_data.pathing_cargo_ships:
            item = items.add_item()
            item.add_key_value("group", group_name)
            item.add_key_value("side", self._side(player))
            item.add_key_value("kind", "cargo")
        for tgo in self.game.theater.ground_objects:
            if not isinstance(tgo, ShipGroundObject) or tgo.target_position is None:
                continue
            for group in self._alive_groups(tgo):
                item = items.add_item()
                item.add_key_value("group", group.group_name)
                item.add_key_value("side", self._side(tgo.control_point.captured))
                item.add_key_value("kind", "warship")

    def _carriers(self, items: LuaItem) -> None:
        for cp in self.game.theater.controlpoints:
            if not isinstance(cp, NavalControlPoint):
                continue
            for tgo in cp.ground_objects:
                if isinstance(tgo, GenericCarrierGroundObject):
                    self._carrier(items, cp, tgo)

    def _carrier(
        self, items: LuaItem, cp: NavalControlPoint, tgo: GenericCarrierGroundObject
    ) -> None:
        groups = self._alive_groups(tgo)
        if not groups or groups[0] is not tgo.groups[0]:
            return  # The carrier itself is gone; its escorts keep their own route.
        if not cp.runway_is_operational():
            return
        lead = next(u for u in groups[0].units if u.alive)
        windows, recoveries = self._flight_ops(cp)
        item = items.add_item()
        item.add_key_value("group", groups[0].group_name)
        item.add_key_value("unit", lead.unit_name)
        item.add_key_value("name", cp.name)
        item.add_key_value("side", self._side(cp.captured))
        item.add_key_value(
            "kind", "CV" if isinstance(tgo, CarrierGroundObject) else "LHA"
        )
        item.add_key_value("deckAngle", str(self.deck_angle(cp)))
        item.add_key_value("stationX", str(tgo.position.x))
        item.add_key_value("stationY", str(tgo.position.y))
        item.add_data_array("escorts", [g.group_name for g in groups[1:]])
        item.add_data_array("windows", self._encode(windows))
        item.add_data_array("recoveries", self._encode(recoveries))

    @staticmethod
    def deck_angle(cp: ControlPoint) -> float:
        carrier_type = cp.get_carrier_group_type()
        if carrier_type is None:
            return 0.0
        return DECK_ANGLES.get(carrier_type.id, 0.0)

    @staticmethod
    def _encode(windows: list[tuple[float, float]]) -> list[str]:
        return [f"{start:.0f}:{stop:.0f}" for start, stop in windows]

    def _flight_ops(
        self, cp: ControlPoint
    ) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
        """Windows during which the deck is needed, in seconds from mission start."""
        launches: list[tuple[float, float]] = []
        recoveries: list[tuple[float, float]] = []
        for package in self.game.ato_for(cp.captured).packages:
            for flight in package.flights:
                plan = flight.flight_plan
                if flight.departure == cp:
                    if (window := self._launch_window(plan)) is not None:
                        launches.append(window)
                if flight.arrival == cp:
                    if (window := self._recovery_window(plan)) is not None:
                        recoveries.append(window)
        gap = MIN_GAP.total_seconds()
        return merge_windows(launches + recoveries, gap), merge_windows(recoveries, gap)

    def _launch_window(self, plan: FlightPlan) -> Optional[tuple[float, float]]:  # type: ignore[type-arg]
        try:
            takeoff = plan.takeoff_time()
            start = max(plan.startup_time(), takeoff - LAUNCH_BEFORE)
        except Exception:
            # A flight plan without usable timing must never stop mission generation.
            logging.exception("Could not determine launch time for A* pathing")
            return None
        return self._window(start, takeoff + LAUNCH_AFTER)

    def _recovery_window(self, plan: FlightPlan) -> Optional[tuple[float, float]]:  # type: ignore[type-arg]
        try:
            landing = plan.landing_time
        except NotImplementedError:
            return None
        except Exception:
            logging.exception("Could not determine landing time for A* pathing")
            return None
        return self._window(landing - RECOVERY_BEFORE, landing + RECOVERY_AFTER)

    def _window(self, start: datetime, stop: datetime) -> Optional[tuple[float, float]]:
        start_seconds = (start - self.mission_start).total_seconds()
        stop_seconds = (stop - self.mission_start).total_seconds()
        if stop_seconds <= 0:
            return None  # Already over, e.g. after fast forward.
        return max(0.0, start_seconds), stop_seconds

    @staticmethod
    def _alive_groups(tgo: TheaterGroundObject) -> list[TheaterGroup]:
        return [g for g in tgo.groups if any(u.alive for u in g.units)]

    def _threats(self, items: LuaItem) -> None:
        for tgo in self.game.theater.ground_objects:
            if tgo.control_point.captured.is_neutral:
                continue
            for group in self._alive_groups(tgo):
                for domain, reach in self._group_threat(tgo, group):
                    self._threat(
                        items,
                        group.group_name,
                        tgo.control_point.captured,
                        domain,
                        reach,
                        tgo.position.x,
                        tgo.position.y,
                    )
        for info in self.mission_data.pathing_front_line:
            if info.direct_fire_range > 0:
                self._threat(
                    items,
                    info.group_name,
                    info.player,
                    "ground",
                    min(info.direct_fire_range, MAX_GROUND_RANGE),
                    info.position.x,
                    info.position.y,
                )

    @staticmethod
    def _group_threat(
        tgo: TheaterGroundObject, group: TheaterGroup
    ) -> Iterator[tuple[str, float]]:
        if isinstance(tgo, CoastalSiteGroundObject):
            reach = max((u.threat_range.meters for u in group.units), default=0)
            yield "naval", reach
        elif isinstance(tgo, NavalGroundObject):
            reach = max(
                (
                    u.threat_range.meters
                    for u in group.units
                    if issubclass(u.type, ShipType)
                ),
                default=0,
            )
            yield "naval", min(reach, MAX_WARSHIP_RANGE)
        elif isinstance(tgo, VehicleGroupGroundObject):
            reach = max(
                (
                    u.threat_range.meters
                    for u in group.units
                    if u.alive
                    and issubclass(u.type, VehicleType)
                    and u.unit_type is not None
                    and u.unit_type.unit_class in DIRECT_FIRE_CLASSES
                ),
                default=0,
            )
            yield "ground", min(reach, MAX_GROUND_RANGE)

    def _threat(
        self,
        items: LuaItem,
        group_name: str,
        player: Player,
        domain: str,
        reach: float,
        x: float,
        y: float,
    ) -> None:
        if reach <= 0:
            return
        item = items.add_item()
        item.add_key_value("group", group_name)
        item.add_key_value("side", self._side(player))
        item.add_key_value("domain", domain)
        item.add_key_value("range", f"{reach:.0f}")
        item.add_key_value("x", str(x))
        item.add_key_value("y", str(y))


__all__ = [
    "PathingDataGenerator",
    "airboss_controls",
    "flight_ops_course",
    "merge_windows",
    "pathing_enabled",
    "pathing_option",
]
