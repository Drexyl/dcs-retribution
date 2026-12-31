"""Moves badly placed units, with the real, unmodified MOOSE."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from .dcsworld import DcsWorld
from .test_reckoning_framework import start

WOOD = "mock.obstacles = { { x = 0, y = 30, r = %d } }\n"
WATER = "mock.surface = function(x, y) return y < 200 and 3 or 1 end\n"
SAM = 'make_group("SAM", 11, "SAM-1", "SAM-2", "SAM-3")'


def option(value: str) -> str:
    return f'dcsRetribution.plugins.reckoning.placement = "{value}"\n'


def by_script(when: str = "start") -> str:
    return f'RECKONING_GROUPS = {{ entry("{when}", {SAM}) }}\n'


#: A group that was in the mission file: DCS and MOOSE know it from the start.
IN_MISSION = f"""
    mock.in_mission = {SAM}
    env.mission.coalition.blue.country = {{
        {{ id = 2, name = "USA", vehicle = {{ group = {{ mock.in_mission }} }} }},
    }}
    coalition.addGroup(2, 2, mock.in_mission)
"""


def positions(world: DcsWorld) -> list[tuple[float, float]]:
    found: list[tuple[float, float]] = []
    for i in (1, 2, 3):
        point: Any = world.eval(f'Unit.getByName("SAM-{i}"):getPoint()')
        found.append((point.x, point.z))
    return found


ORIGINAL = [(0, 20), (0, 40), (0, 60)]


def assert_apart(places: list[tuple[float, float]], metres: float) -> None:
    for i, a in enumerate(places):
        for b in places[:i]:
            assert math.dist(a, b) >= metres


def test_units_in_the_open_stay(tmp_path: Path) -> None:
    world = start(tmp_path, by_script())
    assert positions(world) == ORIGINAL
    assert world.eval("RECKONING.placement.checked") == 3


def test_only_the_unit_in_the_trees_moves(tmp_path: Path) -> None:
    before = "mock.obstacles = { { x = 0, y = 0, r = 25 } }\n" + by_script()
    world = start(tmp_path, before)
    places = positions(world)
    assert places[1:] == ORIGINAL[1:]
    assert 25 <= math.dist(places[0], (0, 0)) < 100
    assert_apart(places, 15)
    # The group starts from its first waypoint.
    point = world.eval('_DATABASE:GetGroupTemplate("SAM").route.points[1]')
    assert (point.x, point.y) == (places[0][0], places[0][1] - 20)


def test_group_in_a_wood_moves_as_it_stands(tmp_path: Path) -> None:
    world = start(tmp_path, WOOD % 250 + by_script())
    places = positions(world)
    dx, dy = places[0][0], places[0][1] - 20
    assert places == [(x + dx, y + dy) for x, y in ORIGINAL]
    assert all(math.dist(p, (0, 30)) > 250 for p in places)
    assert math.hypot(dx, dy) <= 500


def test_group_with_nowhere_to_go_stays(tmp_path: Path) -> None:
    world = start(tmp_path, WOOD % 2000 + by_script())
    assert positions(world) == ORIGINAL
    assert world.lines_with("found no clear ground")
    assert world.eval("RECKONING.results.spawned.count") == 1


def test_groups_do_not_share_a_place(tmp_path: Path) -> None:
    other = SAM.replace("SAM", "EWR").replace("11", "12")
    before = (
        f'RECKONING_GROUPS = {{ entry("start", {SAM}), entry("start", {other}) }}\n'
    )
    world = start(tmp_path, WOOD % 60 + before)
    moved = [(m.x, m.y) for m in world.eval("RECKONING.placement.moved").values()]
    assert len(moved) == 6
    assert_apart(moved, 15)


@pytest.mark.parametrize("no_trees", ["", "Disposition = nil\n"])
def test_group_created_later_leaves_the_water(tmp_path: Path, no_trees: str) -> None:
    world = start(tmp_path, WATER + no_trees + by_script("request"))
    world.advance(10)
    assert world.eval('RECKONING.spawner:spawn("SAM") ~= nil')
    places = positions(world)
    assert all(y >= 200 for _, y in places)
    assert_apart(places, 15)
    assert world.errors == []


def test_ship_created_later_leaves_the_land(tmp_path: Path) -> None:
    ship = 'local e = entry("request", make_group("Ship", 9, "Ship-1")) e.category = 3 '
    world = start(tmp_path, WATER.replace("y < 200", "y > 900"))
    world.execute(
        ship + 'RECKONING.spawner:load({ e }) RECKONING.spawner:spawn("Ship")'
    )
    assert world.eval('Unit.getByName("Ship-1"):getPoint().z') >= 1400
    assert world.errors == []


def test_infantry_and_paved_ground_are_left_alone(tmp_path: Path) -> None:
    infantry = """
        function Unit.getDescByName() return { attributes = { Infantry = true } } end
    """
    assert positions(start(tmp_path, WOOD % 100 + infantry + by_script())) == ORIGINAL
    road = "mock.surface = function() return 4 end\n"
    assert positions(start(tmp_path, WOOD % 100 + road + by_script())) == ORIGINAL


def test_groups_in_the_mission_file(tmp_path: Path) -> None:
    trees = WOOD % 100
    world = start(tmp_path, trees + option("Groups created by script") + IN_MISSION)
    assert positions(world) == ORIGINAL

    world = start(tmp_path, trees + option("All ground units") + IN_MISSION)
    places = positions(world)
    assert all(math.dist(p, (0, 30)) > 100 for p in places)
    assert world.eval('Group.getByName("SAM"):getID()') == 11
    assert world.eval("RECKONING.results.spawned.count") == 0
    world.advance(20)
    # Moved, not lost, and not moved again.
    assert world.eval("#dead_events + #unit_lost_events + #kill_events") == 0
    assert positions(world) == places
    assert world.errors == []


def test_switched_off(tmp_path: Path) -> None:
    world = start(tmp_path, WOOD % 100 + option("Off") + by_script())
    assert positions(world) == ORIGINAL


def test_a_fault_does_not_cost_the_group(tmp_path: Path) -> None:
    broken = "Disposition.getSimpleZones = function() error('changed') end\n"
    world = start(tmp_path, broken + by_script())
    assert positions(world) == ORIGINAL
    assert len(world.lines_with("Placing SAM failed")) >= 1


def test_nothing_is_put_on_top_of_another_group(tmp_path: Path) -> None:
    """Whether the other group exists already or is created later."""
    trees = "mock.obstacles = { { x = 0, y = -20, r = 60 } }\n"
    alone = start(tmp_path, trees + by_script())
    x, y = positions(alone)[0]
    other = f"""
        other = make_group("Other", 12, "Other-1")
        other.units[1].x, other.units[1].y = {x}, {y}
    """
    for how in (
        f'RECKONING_GROUPS = {{ entry("start", {SAM}), entry("start", other) }}\n',
        "coalition.addGroup(2, 2, other)\n" + by_script(),
        "coalition.addGroup(2, 2, other)\n" + IN_MISSION + option("All ground units"),
    ):
        world = start(tmp_path, trees + other + how)
        point = world.eval('Unit.getByName("Other-1"):getPoint()')
        assert (point.x, point.z) == (x, y)
        assert_apart([*positions(world), (x, y)], 15)
        assert positions(world)[0] != (0, 20)
        assert world.errors == []


def test_waypoints_near_the_start_move_too(tmp_path: Path) -> None:
    before = f"""
        local group = {SAM}
        for i, y in ipairs({{ 50, 5000 }}) do
            group.route.points[i + 1] = {{ x = 0, y = y, type = "Turning Point" }}
        end
        RECKONING_GROUPS = {{ entry("start", group) }}
    """
    world = start(tmp_path, WOOD % 250 + before)
    dx = positions(world)[0][0]
    dy = positions(world)[0][1] - 20
    points = world.eval('_DATABASE:GetGroupTemplate("SAM").route.points')
    assert [(points[i].x, points[i].y) for i in (1, 2, 3)] == [
        (dx, dy),
        (dx, 50 + dy),
        (0, 5000),
    ]


def test_vehicles_at_a_helipad_stay(tmp_path: Path) -> None:
    pad = """
        mock.add_airbase("FARP", 50, 0, 90, 2, 2)
        mock.airbases[1].getDesc = function()
            return { category = Airbase.Category.HELIPAD, attributes = {} }
        end
    """
    assert positions(start(tmp_path, WOOD % 100 + pad + by_script())) == ORIGINAL


def test_infantry_leaves_the_water(tmp_path: Path) -> None:
    infantry = """
        function Unit.getDescByName() return { attributes = { Infantry = true } } end
    """
    world = start(tmp_path, WATER + infantry + by_script("request"))
    world.advance(10)
    world.execute('RECKONING.spawner:spawn("SAM")')
    assert all(y >= 200 for _, y in positions(world))


def test_ships_keep_their_distance_and_shallow_water(tmp_path: Path) -> None:
    surface = (
        "mock.surface = function(x, y) return y > 900 and 3 or y > 500 and 2 or 1 end"
    )
    world = start(tmp_path, surface)
    world.execute("""
        local group = make_group("Ships", 9, "Ship-1", "Ship-2", "Ship-3")
        for i, y in ipairs({ 1450, 50, 700 }) do group.units[i].y = y end
        local e = entry("request", group)
        e.category = 3
        RECKONING.spawner:load({ e })
        RECKONING.spawner:spawn("Ships")
        """)
    places = [
        (p.x, p.z)
        for i in (1, 2, 3)
        if (p := world.eval(f'Unit.getByName("Ship-{i}"):getPoint()'))
    ]
    assert places[0] == (0, 1450)
    assert places[2] == (0, 700)
    assert places[1][1] >= 1400
    assert_apart(places, 500)
    assert world.errors == []


@pytest.mark.parametrize("infantry", ["true", "false"])
def test_a_wooded_shore_is_better_than_the_water(tmp_path: Path, infantry: str) -> None:
    before = f"""
        function Unit.getDescByName()
            return {{ attributes = {{ Infantry = {infantry} }} }}
        end
        mock.obstacles = {{ {{ x = 0, y = 200, r = 3000 }} }}
    """
    world = start(tmp_path, WATER + before + by_script("request"))
    world.advance(10)
    world.execute('RECKONING.spawner:spawn("SAM")')
    assert all(y >= 200 for _, y in positions(world))
    assert_apart(positions(world), 15)


def test_nothing_is_put_on_a_farp(tmp_path: Path) -> None:
    pad = """
        mock.obstacles = { { x = 0, y = 30, r = 60 } }
        mock.add_airbase("FARP", 50, -200, 30, 2, 2)
        mock.airbases[1].getDesc = function()
            return { category = Airbase.Category.HELIPAD, attributes = {} }
        end
        function Disposition.getSimpleZones()
            return { { x = -160, y = 30 }, { x = 200, y = 30 } }
        end
    """
    world = start(tmp_path, pad + by_script().replace('"SAM-1", ', ""))
    assert world.eval('Unit.getByName("SAM-2"):getPoint().x') >= 0
    assert all(p.x > 0 for p in world.eval("RECKONING.placement.moved").values())


def test_units_do_not_block_their_own_place(tmp_path: Path) -> None:
    """They do for DCS, which must not make the check move them."""
    world = start(tmp_path, option("All ground units") + IN_MISSION)
    assert positions(world) == ORIGINAL
    assert world.eval("RECKONING.placement.checked") == 3
