from __future__ import annotations

import itertools
import math
import random
from types import SimpleNamespace
from typing import Any

import pytest
from dcs import Mission, Point
from dcs.terrain import Caucasus
from dcs.unitgroup import VehicleGroup
from dcs.vehicles import Armor
from shapely.geometry import MultiPolygon, box

from game.ground_forces.ai_ground_planner import CombatGroupRole
from game.missiongenerator.formations import _BY_ROLE, arrange
from game.theater import ConflictTheater
from game.theater.landmap import Landmap
from game.utils import Heading


def group_of(size: int) -> VehicleGroup:
    mission = Mission(Caucasus())
    return mission.vehicle_group(
        mission.country("USA"),
        "Tanks",
        Armor.M_1_Abrams,
        Point(0, 0, mission.terrain),
        group_size=size,
    )


NO_MAP: Any = SimpleNamespace(landmap=None)


@pytest.mark.parametrize("role", list(CombatGroupRole))
def test_every_role_has_room_between_vehicles(role: CombatGroupRole) -> None:
    spacing = _BY_ROLE[role][0]
    for size in (1, 2, 4, 8, 12):
        for _ in range(10):
            group = group_of(size)
            arrange(group, role, Heading.from_degrees(70), NO_MAP)
            assert (group.units[0].position.x, group.units[0].position.y) == (0, 0)
            for a, b in itertools.combinations(group.units, 2):
                assert a.position.distance_to_point(b.position) > spacing * 0.3


def test_groups_are_not_all_rows() -> None:
    def off_line(group: VehicleGroup) -> float:
        a, b = group.units[0].position, group.units[-1].position
        length = a.distance_to_point(b)
        return max(
            abs((u.position.x - a.x) * (b.y - a.y) - (u.position.y - a.y) * (b.x - a.x))
            / length
            for u in group.units
        )

    random.seed(1)
    distances = []
    for _ in range(50):
        group = group_of(4)
        arrange(group, CombatGroupRole.TANK, Heading.from_degrees(0), NO_MAP)
        distances.append(off_line(group))
    assert sum(d > 20 for d in distances) > 25


def test_nobody_stands_in_the_water() -> None:
    theater = object.__new__(ConflictTheater)
    theater.__dict__["terrain"] = Caucasus()
    theater.landmap = Landmap(
        inclusion_zones=MultiPolygon([box(-1000, -1000, 1000, 15)]),
        exclusion_zones=MultiPolygon(),
        sea_zones=MultiPolygon([box(-1000, 15, 1000, 1000)]),
    )
    for heading in range(0, 360, 45):
        group = group_of(6)
        arrange(group, CombatGroupRole.TANK, Heading.from_degrees(heading), theater)
        for unit in group.units:
            assert theater.is_on_land(unit.position) or math.isclose(
                unit.position.y, 15, abs_tol=1
            )
