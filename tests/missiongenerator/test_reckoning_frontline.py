"""Keeps attacks out of lakes, with the real, unmodified MOOSE."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from dcs import Mission, Point
from dcs.point import PointAction
from dcs.task import Hold
from dcs.terrain import Caucasus
from dcs.vehicles import Armor

from .dcsworld import DcsWorld
from .test_reckoning_framework import start

HELPERS = """
    function points()
        local task = mock.groups["Tanks"].current_task
        return task and task.params.route.points or {}
    end
    -- The waypoints in the order in which DCS goes to them, with its switches.
    function way(first)
        local all, order, here = points(), {}, first or 1
        while all[here] and #order < 60 do
            order[#order + 1] = here
            local following = here + 1
            for _, task in pairs(all[here].task.params.tasks) do
                if task.id == "Hold" then return order end
                local action = task.params.action
                if action and action.id == "SwitchWaypoint" then
                    following = action.params.goToWaypointIndex
                end
            end
            here = following
        end
        return order
    end
"""


def begin(tmp_path: Path, surface: str, goals: list[tuple[float, float]]) -> DcsWorld:
    mission = Mission(Caucasus())
    group = mission.vehicle_group(
        mission.country("USA"),
        "Tanks",
        Armor.M_1_Abrams,
        Point(0, 0, mission.terrain),
        group_size=4,
    )
    for goal in goals:
        group.add_waypoint(Point(*goal, mission.terrain), PointAction.Cone, 15)
    # Where the group stays until it has to retreat to the last waypoint.
    group.points[-2].tasks.append(Hold())
    path = tmp_path / "mission.miz"
    mission.save(path)
    world = DcsWorld(mission=path, saved_games=tmp_path)
    world.execute("dcsRetribution = { plugins = { reckoning = {} }, Reckoning = {} }")
    world.execute('dcsRetribution.Reckoning.front_groups = { "Tanks" }')
    world.execute(HELPERS + f"mock.surface = function(x, y) return {surface} end")
    world.load_plugin("base")
    world.load_plugin("reckoning")
    world.advance(20)
    return world


def is_dry(world: DcsWorld, way: list[tuple[float, float]]) -> bool:
    return all(
        world.eval("mock.surface")(ax + (bx - ax) * i / 100, ay + (by - ay) * i / 100)
        == 1
        for (ax, ay), (bx, by) in zip(way, way[1:])
        for i in range(101)
    )


LAKE = "x > 2000 and x < 3000 and y > -600 and y < 700 and 3 or 1"
GOALS = [(50.0, 0.0), (6000.0, 0.0), (-2500.0, 0.0)]


def test_dry_route_is_left_alone(tmp_path: Path) -> None:
    world = begin(tmp_path, "1", GOALS)
    assert world.eval("RECKONING.frontline.checked") == 1
    assert world.eval("#points()") == 0
    assert world.errors == []


def test_attack_goes_around_a_lake(tmp_path: Path) -> None:
    world = begin(tmp_path, LAKE, GOALS)
    points: Any = world.eval("points()")
    order = list(world.eval("way()").values())
    assert order[:2] == [1, 2] and order[-1] == 3
    assert is_dry(world, [(points[i].x, points[i].y) for i in order])
    # The trigger for the retreat knows its waypoint by the number, and it is the end.
    assert (points[4].x, points[4].y) == (-2500, 0)
    assert list(world.eval("way(4)").values()) == [4]
    assert world.errors == []


@pytest.mark.parametrize(
    "first,second",
    [
        ((1976, 126, 581, 411), (3955, -487, 623, 2980)),
        ((2000, 0, 500, 400), (4200, 300, 500, 2500)),
        ((1500, -200, 400, 1500), (3000, 200, 400, 1500)),
    ],
)
def test_attack_goes_around_two_lakes(
    tmp_path: Path,
    first: tuple[int, int, int, int],
    second: tuple[int, int, int, int],
) -> None:
    lakes = " or ".join(
        f"((x - {x}) / {length}) ^ 2 + ((y - {y}) / {width}) ^ 2 < 1"
        for x, y, length, width in (first, second)
    )
    goals = [(50.0, 0.0), (9000.0, 0.0), (-2500.0, 0.0)]
    world = begin(tmp_path, f"({lakes}) and 3 or 1", goals)
    points: Any = world.eval("points()")
    order = list(world.eval("way()").values())
    assert order[:2] == [1, 2] and order[-1] == 3
    assert is_dry(world, [(points[i].x, points[i].y) for i in order])
    assert world.errors == []


def test_attack_stops_at_a_river(tmp_path: Path) -> None:
    world = begin(tmp_path, "x > 2000 and x < 2300 and 3 or 1", GOALS)
    points: Any = world.eval("points()")
    last = points[list(world.eval("way()").values())[-1]]
    # Close to the bank, however wide the group is.
    assert 1800 < last.x < 1950
    assert world.eval('RECKONING.frontline.held["Tanks"]')
    assert world.eval("RECKONING.frontline.stopped") > 0


def test_goal_in_the_water_is_moved(tmp_path: Path) -> None:
    world = begin(tmp_path, "x > 5500 and x < 7000 and 3 or 1", GOALS)
    points: Any = world.eval("points()")
    assert 5000 < points[3].x < 5500


@pytest.mark.parametrize("shore, detours", [(60, True), (100, False)])
def test_the_wings_stay_dry_too(tmp_path: Path, shore: int, detours: bool) -> None:
    # The last tank is 60 m from the first.
    lake = f"x > 2000 and x < 2600 and y > {shore} and y < 900 and 3 or 1"
    world = begin(tmp_path, lake, GOALS)
    assert (world.eval("RECKONING.frontline.detours") > 0) == detours
    if detours:
        # They don't spread out again next to the water.
        assert world.eval("points()[3].action") == "Off Road"


def test_a_group_between_two_lakes_drives_in_a_column(tmp_path: Path) -> None:
    lakes = (
        "x > 1000 and x < 7000 and math.abs(y) > 60 and math.abs(y) < 9000 and 3 or 1"
    )
    world = begin(tmp_path, lakes, GOALS)
    points: Any = world.eval("points()")
    order = list(world.eval("way()").values())
    assert order[-1] == 3 and points[3].action == "Off Road"
    assert is_dry(world, [(points[i].x, points[i].y) for i in order])
