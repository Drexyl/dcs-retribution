"""Helps stuck convoys and ships, with the real, unmodified MOOSE."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .dcsworld import DcsWorld
from .test_reckoning_framework import start

CONVOY = """
    -- Whatever the group looks like, it is a list of units and a route.
    coalition.addGroup(2, 2, make_group("Convoy", 21, "Truck-1", "Truck-2"))
    dcsRetribution.Reckoning.movers = { Convoy = {
        kind = "convoy", side = 2, speed = 11, points = { { x = 9000, y = 0 } },
    } }
"""
SHIP = """
    coalition.addGroup(2, 3, make_group("Freighter", 22, "Freighter-1"))
    dcsRetribution.Reckoning.movers = { Freighter = {
        kind = "cargo ship", side = 2, speed = 8, points = { { x = 40000, y = 0 } },
    } }
"""
HELPERS = """
    function place(name, x, y) mock.units[name].x, mock.units[name].y = x, y end
    function mover() return RECKONING.movement.movers[1] end
    function route(name)
        local task = mock.groups[name].current_task
        return task and task.params.route.points or {}
    end
"""


def begin(tmp_path: Path, before: str) -> DcsWorld:
    world = start(tmp_path, before)
    world.execute(HELPERS)
    return world


def route(world: DcsWorld, name: str) -> list[tuple[float, float, str]]:
    points: Any = world.eval(f'route("{name}")')
    return [(p.x, p.y, p.action) for p in points.values()]


def test_moving_convoy_is_left_alone(tmp_path: Path) -> None:
    world = begin(tmp_path, CONVOY)
    for minute in range(12):
        world.execute(f'place("Truck-1", {minute * 600}, 20)')
        world.advance(60)
    assert route(world, "Convoy") == []
    world.execute('place("Truck-1", 8900, 0)')
    world.advance(120)
    assert world.eval("#RECKONING.movement.movers") == 0
    assert world.eval('RECKONING.claims:owner("Convoy")') is None
    assert world.errors == []


def test_stuck_convoy_goes_around(tmp_path: Path) -> None:
    lake = """
        mock.surface = function(x, y)
            return x > 400 and x < 1200 and y > -300 and y < 300 and 3 or 1
        end
    """
    world = begin(tmp_path, CONVOY + lake)
    world.execute("""land.findPathOnRoads = function(_, x1, y1, x2, y2)
        local road = {}
        for x = x1, x2, 100 do road[#road + 1] = { x = x, y = 0 } end
        return road
    end""")
    world.advance(250)
    points = route(world, "Convoy")
    assert len(points) > 3
    assert points[-1:] == [(9000, 0, "On Road")]
    # Every leg off the road keeps out of the lake.
    way = [(x, y) for x, y, _ in points[:-1]]
    for (ax, ay), (bx, by) in zip(way, way[1:]):
        for i in range(21):
            x, y = ax + (bx - ax) * i / 20, ay + (by - ay) * i / 20
            assert not (400 < x < 1200 and -300 < y < 300)
    # Once it is on its way, a later problem starts from the beginning again.
    world.execute('place("Truck-1", 1500, 500)')
    world.advance(120)
    assert world.eval("mover().tried") == 0
    assert world.eval("RECKONING.movement.reports") == 0
    assert world.errors == []


def test_hopeless_convoy_is_reported_once(tmp_path: Path) -> None:
    # An island. Nothing helps.
    before = """
        mock.surface = function(x) return 3 end
        dcsRetribution.Reckoning.bases["base-1"].x = 30000
        dcsRetribution.Reckoning.bases["base-1"].y = 0
    """
    world = begin(tmp_path, CONVOY + before)
    world.advance(3600)
    assert world.eval("RECKONING.movement.reports") == 1
    assert world.lines_with("Convoy is stuck, 30 kilometres from Kutaisi")
    assert world.errors == []


def test_attacked_convoy_gets_time(tmp_path: Path) -> None:
    world = begin(tmp_path, CONVOY)
    world.advance(10)
    world.execute("""mock.event({
        id = world.event.S_EVENT_HIT, time = 0, target = mock.units["Truck-1"],
    })""")
    world.advance(600)
    assert route(world, "Convoy") == []
    world.advance(400)
    assert route(world, "Convoy") != []


def test_destroyed_convoy_is_forgotten(tmp_path: Path) -> None:
    world = begin(tmp_path, CONVOY)
    world.execute('mock.destroy("Truck-1") mock.destroy("Truck-2")')
    world.advance(120)
    assert world.eval("#RECKONING.movement.movers") == 0
    assert world.errors == []


def test_convoy_of_another_module_is_left_alone(tmp_path: Path) -> None:
    owned = 'dcsRetribution.Reckoning.owners.Convoy = "ctld"\n'
    world = begin(tmp_path, CONVOY + owned)
    world.advance(1000)
    assert route(world, "Convoy") == []


def test_switched_off(tmp_path: Path) -> None:
    option = "dcsRetribution.plugins.reckoning.movement = false\n"
    world = begin(tmp_path, CONVOY + option)
    world.advance(1000)
    assert route(world, "Convoy") == []


def test_ship_in_open_water_keeps_its_route(tmp_path: Path) -> None:
    world = begin(tmp_path, SHIP + "mock.surface = function() return 3 end")
    world.execute('place("Freighter-1", 0, 0)')
    world.advance(100)
    assert route(world, "Freighter") == []
    assert world.errors == []


def test_ship_goes_around_shallow_water(tmp_path: Path) -> None:
    shoal = """
        mock.surface = function() return 3 end
        land.getSurfaceHeightWithSeabed = function(p)
            local shallow = p.x > 15000 and p.x < 25000 and math.abs(p.y) < 5000
            return 0, shallow and 4 or 100
        end
    """
    world = begin(tmp_path, SHIP + shoal)
    world.advance(100)
    points = route(world, "Freighter")
    assert len(points) > 2
    assert points[-1][:2] == (40000, 0)
    way = [(x, y) for x, y, _ in points]
    for (ax, ay), (bx, by) in zip(way, way[1:]):
        for i in range(101):
            x, y = ax + (bx - ax) * i / 100, ay + (by - ay) * i / 100
            assert not (15000 < x < 25000 and -5000 < y < 5000)
    assert world.errors == []


PORT = """
    mock.surface = function(x, y)
        local island = x > 15000 and x < 25000 and math.abs(y) < 5000
        return (island or x > %d) and 1 or 3
    end
"""


def test_port_on_land_does_not_stop_the_check(tmp_path: Path) -> None:
    world = begin(tmp_path, SHIP + PORT % 39500)
    world.advance(100)
    points = route(world, "Freighter")
    assert len(points) > 3
    assert points[-1][:2] == (40000, 0)
    assert world.errors == []


def test_ship_that_stops_at_the_quay_has_arrived(tmp_path: Path) -> None:
    world = begin(tmp_path, SHIP + PORT % 38000)
    world.advance(100)
    # Past the island, and as far as it can get.
    world.execute('place("Freighter-1", 38000, 0) mover().next = #mover().points')
    world.advance(1000)
    assert world.eval("RECKONING.movement.reports") == 0
    assert world.eval("#RECKONING.movement.movers") == 0


def test_convoy_that_leaves_a_wreck_behind_is_moving(tmp_path: Path) -> None:
    world = begin(tmp_path, CONVOY)
    for minute in range(12):
        world.execute(f'place("Truck-2", {minute * 600}, 20)')
        world.advance(60)
    assert route(world, "Convoy") == []
    world.execute('place("Truck-2", 8900, 0)')
    world.advance(120)
    assert world.eval("#RECKONING.movement.movers") == 0


def test_player_may_stop_a_convoy(tmp_path: Path) -> None:
    world = begin(tmp_path, CONVOY)
    world.execute('mock.units["Truck-2"].player_name = "Somebody"')
    world.advance(1000)
    assert route(world, "Convoy") == []


def test_ship_with_no_way_keeps_its_route(tmp_path: Path) -> None:
    wall = "mock.surface = function(x) return x > 15000 and x < 25000 and 1 or 3 end"
    world = begin(tmp_path, SHIP + wall)
    world.advance(100)
    assert route(world, "Freighter") == []
    assert world.lines_with("no way around it")
    assert world.errors == []
