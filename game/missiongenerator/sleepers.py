"""Ground groups that may sleep while nothing is near. See reckoning_sleepers.lua.

MOOSE's Tiresias switches the AI of ground groups off and hides them from the AI of the
other side. Done to everything, that blinds the air defence network, which uses the
radars of guns as well, and AI pilots can't fire anti-radiation missiles at sites that
they can't see. So this doesn't list exceptions. It lists the groups that are safe, and
the script leaves everything else alone.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, TYPE_CHECKING

from dcs.unittype import VehicleType

from game.data.radar_db import UNITS_WITH_RADAR
from game.data.units import ANTI_AIR_UNIT_CLASSES, UnitClass
from game.dcs.groundunittype import GroundUnitType
from game.missiongenerator.airdefence import AirDefenceEngine
from game.theater.theatergroundobject import (
    CoastalSiteGroundObject,
    MissileSiteGroundObject,
    NavalGroundObject,
    TheaterGroundObject,
)

if TYPE_CHECKING:
    from game import Game
    from game.missiongenerator.missiondata import MissionData
    from game.settings import Settings
    from game.theater.theatergroup import TheaterGroup

#: These shoot at something that is too far away to wake them.
_LONG_RANGE = (CoastalSiteGroundObject, MissileSiteGroundObject, NavalGroundObject)

_NEEDED_CLASSES = {
    *ANTI_AIR_UNIT_CLASSES,
    UnitClass.MISSILE,
    UnitClass.ANTISHIP_MISSILE,
} - {UnitClass.AAA}

#: Guns on the list of units that don't belong there: one shoots at weapons and has a
#: radar, the other has missiles.
_NOT_JUST_GUNS = {"HEMTT_C-RAM_Phalanx", "CH_9K35"}

#: In metres. Modern guns that see farther have a radar or the like.
_BY_EYE = 10000


def is_gun(unit_type: type[VehicleType]) -> bool:
    return any(
        u.unit_class is UnitClass.AAA for u in GroundUnitType.for_dcs_type(unit_type)
    )


def may_sleep(unit_type: type[VehicleType]) -> bool:
    """Whether nobody misses a vehicle of this type while no aircraft is near.

    Nothing with a radar may: others are warned by it, jam it or shoot at it from far
    away. Neither may anything with missiles against aircraft.
    """
    if unit_type in UNITS_WITH_RADAR or unit_type.id in _NOT_JUST_GUNS:
        return False
    classes = {u.unit_class for u in GroundUnitType.for_dcs_type(unit_type)}
    if not classes or classes & _NEEDED_CLASSES:
        return False
    return UnitClass.AAA not in classes or unit_type.detection_range <= _BY_EYE


def blue_takes_orders(settings: Settings) -> bool:
    """Whether somebody can order Blue's vehicles around on the F10 map.

    They don't follow orders while their AI is off. Only Blue has slots for that. Game
    masters can order Red's around too, but they rarely do.
    """
    return settings.tactical_commander_count > 0 or settings.game_masters_count > 0


class SleeperData:
    def __init__(
        self, game: Game, mission_data: MissionData, network: set[str]
    ) -> None:
        """network has the names of all groups that belong to the air defence network."""
        self.game = game
        # Without Skynet, nothing but the guns themselves uses what they see.
        self.guns_report = (
            AirDefenceEngine.from_settings(game.settings) is AirDefenceEngine.SKYNET
        )
        self.network = network
        self.blue_takes_orders = blue_takes_orders(game.settings)
        # AI pilots may fire at these before they are close enough to wake them.
        self.targets = {
            flight.package.target.id
            for flight in mission_data.flights
            if isinstance(flight.package.target, TheaterGroundObject)
        }

    def as_lua(self) -> list[dict[str, Any]]:
        return [
            {"group": group.group_name, "guns": guns}
            for group, guns in self._sleepers()
        ]

    def _sleepers(self) -> Iterator[tuple[TheaterGroup, bool]]:
        for tgo in self.game.theater.ground_objects:
            if (
                isinstance(tgo, _LONG_RANGE)
                or tgo.id in self.targets
                or self.game.iads_considerate_culling(tgo)
                or (self.blue_takes_orders and tgo.control_point.captured.is_blue)
            ):
                continue
            for group in tgo.groups:
                types = {
                    u.type
                    for u in group.units
                    if u.alive and issubclass(u.type, VehicleType)
                }
                if not types or not all(may_sleep(t) for t in types):
                    continue
                guns = any(is_gun(t) for t in types)
                if group.group_name in self.network and (self.guns_report or not guns):
                    continue
                yield group, guns
