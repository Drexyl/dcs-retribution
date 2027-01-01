"""The groups whose way the mission script looks after. See reckoning_movement.lua."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum
from typing import Any, TYPE_CHECKING

from dcs import Mission
from dcs.unitgroup import MovingGroup
from dcs.vehicles import vehicle_map

from game.missiongenerator.scriptedgroups import SIDE_IDS
from game.missiongenerator.sleepers import may_sleep
from game.theater.theatergroundobject import GenericCarrierGroundObject

if TYPE_CHECKING:
    from game.settings import Settings
    from game.unitmap import UnitMap


class MoverKind(Enum):
    CONVOY = "convoy"
    CARGO_SHIP = "cargo ship"
    FLEET = "fleet"


@dataclass(frozen=True)
class Mover:
    group_name: str
    kind: MoverKind
    side: int
    #: Where it goes, without where it starts.
    points: list[tuple[float, float]]
    #: In metres per second.
    speed: float
    #: Whether nobody misses it when it has arrived. See sleepers.py.
    can_sleep: bool = False

    @classmethod
    def from_group(cls, group: MovingGroup[Any], kind: MoverKind, side: int) -> Mover:
        return cls(
            str(group.name),
            kind,
            side,
            [(p.position.x, p.position.y) for p in group.points[1:]],
            max(p.speed for p in group.points[1:]),
            kind is MoverKind.CONVOY
            and all(
                u.type in vehicle_map and may_sleep(vehicle_map[u.type])
                for u in group.units
            ),
        )

    def as_lua(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "side": self.side,
            "speed": self.speed,
            "points": [{"x": x, "y": y} for x, y in self.points],
            "can_sleep": self.can_sleep,
        }


def fleets_patrol(settings: Settings) -> bool:
    plugins = settings.plugins
    return bool(plugins.get("reckoning")) and bool(
        plugins.get("reckoning.fleetPatrols", True)
    )


def find_movers(mission: Mission, unit_map: UnitMap) -> list[Mover]:
    """Must run before groups are taken out of the mission file.

    Front line groups aren't included, because a new route would delete the orders that
    they have for each waypoint. Neither are carriers and their escorts, which have to
    stay on course.
    """

    def search() -> Iterator[Mover]:
        for name, coalition in mission.coalition.items():
            side = SIDE_IDS[name]
            for country in coalition.countries.values():
                for vehicles in country.vehicle_group:
                    if len(vehicles.points) > 1 and _all_in(vehicles, unit_map.convoys):
                        yield Mover.from_group(vehicles, MoverKind.CONVOY, side)
                for ships in country.ship_group:
                    if len(ships.points) < 2 or _is_carrier_group(ships, unit_map):
                        continue
                    if _all_in(ships, unit_map.cargo_ships):
                        yield Mover.from_group(ships, MoverKind.CARGO_SHIP, side)
                    elif _all_in(ships, unit_map.theater_objects):
                        yield Mover.from_group(ships, MoverKind.FLEET, side)

    return list(search())


def _is_carrier_group(group: MovingGroup[Any], unit_map: UnitMap) -> bool:
    return any(
        isinstance(unit.theater_unit.ground_object, GenericCarrierGroundObject)
        for unit in (unit_map.theater_units(str(u.name)) for u in group.units)
        if unit is not None
    )


def _all_in(group: MovingGroup[Any], names: dict[str, Any]) -> bool:
    return bool(group.units) and all(str(u.name) in names for u in group.units)
