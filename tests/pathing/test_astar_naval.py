from __future__ import annotations

import math
from typing import Any

import pytest

from tests.pathing import harness

ISLAND = """
MOCK.surface = function(x, y)
    if math.abs(x - 30000) < 3000 and y > -20000 and y < 8000 then return 1 end
    return 3
end
"""


def route(lua: Any, group: str) -> list[tuple[float, float]]:
    return [(p.x, p.y) for p in lua.eval(f"MOCK.groups['{group}'].route").values()]


def on_water(lua: Any, path: list[tuple[float, float]]) -> bool:
    surface = lua.eval("MOCK.surface")
    for (ax, ay), (bx, by) in zip(path, path[1:]):
        for k in range(201):
            if surface(ax + (bx - ax) * k / 200, ay + (by - ay) * k / 200) != 3:
                return False
    return True


def cargo(lua: Any, terrain: str, *, threats: str = "{}", run: int = 60) -> None:
    lua.execute(terrain + f"""
        MOCK.add_group({{ name = "cargo", side = 2, category = 3, units = {{ {{x=0,y=0}} }},
            route = {{ {{x=0,y=0,speed=6}}, {{x=60000,y=0,speed=6,
                task={{id="ComboTask",params={{tasks={{"KEEP"}}}}}}}} }} }})
        RETPATH.load_threats({threats})
        RETPATH.start_ships({{ {{ group = "cargo", side = "blue", kind = "cargo" }} }})
        MOCK.run({run}, 0.05)
        """)
    assert harness.errors(lua) == []


def test_cargo_ship_is_routed_round_an_island() -> None:
    lua = harness.make_lua()
    cargo(lua, ISLAND)
    path = route(lua, "cargo")
    assert path[-1] == (60000, 0)
    assert len(path) > 2 and on_water(lua, path)
    assert (
        lua.eval(
            "MOCK.groups.cargo.route[#MOCK.groups.cargo.route].task.params.tasks[1]"
        )
        == "KEEP"
    )
    assert lua.eval("MOCK.groups.cargo.route[2].speed") == 6


def test_clear_route_is_left_alone() -> None:
    lua = harness.make_lua()
    cargo(lua, "MOCK.surface = function() return 3 end")
    assert lua.eval("MOCK.groups.cargo.set_count") is None


def test_unreachable_destination_keeps_the_original_route() -> None:
    lua = harness.make_lua()
    cargo(lua, "MOCK.surface = function(x, y) return x > 30000 and 1 or 3 end", run=240)
    assert lua.eval("MOCK.groups.cargo.set_count") is None
    assert any("keeping its route" in line for line in harness.log(lua))


THREAT = """{ { group = "battery", side = "red", domain = "naval",
                x = "30000", y = "3000", range = "15000" } }"""
BATTERY = """
MOCK.surface = function() return 3 end
MOCK.add_group({ name = "battery", side = 1, category = 2, units = { {x=30000,y=3000} } })
"""


def test_cargo_ship_avoids_a_coastal_battery_but_friends_do_not() -> None:
    lua = harness.make_lua()
    cargo(lua, BATTERY + "RETPATH.loaded = true", threats=THREAT)
    path = route(lua, "cargo")
    closest = min(
        math.hypot(ax + (bx - ax) * k / 100 - 30000, ay + (by - ay) * k / 100 - 3000)
        for (ax, ay), (bx, by) in zip(path, path[1:])
        for k in range(101)
    )
    assert closest > 11000
    own = harness.make_lua()
    cargo(own, BATTERY, threats=THREAT.replace("red", "blue"))
    assert own.eval("MOCK.groups.cargo.set_count") is None


def test_threat_detour_is_limited() -> None:
    lua = harness.make_lua()
    # A threat covering the whole strait: avoiding it would mean an endless detour.
    cargo(lua, BATTERY, threats=THREAT.replace("15000", "200000"))
    if lua.eval("MOCK.groups.cargo.set_count") is not None:
        path = route(lua, "cargo")
        length = sum(math.dist(a, b) for a, b in zip(path, path[1:]))
        assert length < 60000 * 2.1


def test_stuck_ship_is_replanned() -> None:
    lua = harness.make_lua()
    lua.execute("timer.scheduleFunction(RETPATH.run_watchdog, nil, 60)")
    cargo(lua, ISLAND)
    before = lua.eval("MOCK.groups.cargo.set_count")
    lua.execute("MOCK.groups.cargo.holding = true; MOCK.run(900, 1)")
    assert lua.eval("MOCK.groups.cargo.set_count") > before
    assert harness.errors(lua) == []


@pytest.fixture
def formation() -> Any:
    lua = harness.make_lua()
    lua.execute("""
        -- A channel 5 km wide between x=20000 and x=40000, open sea elsewhere.
        MOCK.surface = function(x, y)
            if x > 20000 and x < 40000 and math.abs(y) > 2500 then return 1 end
            return 3
        end
        POINTS = { {x=0,y=0}, {x=10000,y=0}, {x=22000,y=0}, {x=38000,y=0}, {x=55000,y=0}, {x=75000,y=0} }
        function go(forward, right)
            return RETPATH.formation_route(POINTS, { x = forward, y = right },
                { forward = forward, right = right }, 1,
                { RETPATH.naval_profile({ clearance = 400 }) }, 8)
        end
        """)
    return lua


def test_escort_keeps_station_then_closes_up_then_opens_out(formation: Any) -> None:
    formation.execute("R = go(1000, 6000)")
    pts = [(p.x, p.y) for p in formation.eval("R").values()]
    assert pts[0] == pytest.approx((11000, 6000))
    # Inside the channel there is only room near the middle.
    assert all(abs(y) <= 2100 for x, y in pts if 20000 < x < 40000)
    assert pts[-1] == pytest.approx((76000, 6000))
    assert on_water(formation, pts)


def test_escort_speed_is_bounded(formation: Any) -> None:
    formation.execute("R = go(-3000, 2000)")
    speeds = [p.speed for p in formation.eval("R").values()]
    assert all(8 * 0.69 <= s <= 8 * 1.36 for s in speeds)


def test_offset_round_trips_through_heading() -> None:
    lua = harness.make_lua()
    lua.execute("""
        MOCK.surface = function() return 3 end
        local cv = MOCK.add_group({ name = "cv", side = 2, category = 3,
            units = { {x=1000,y=2000,heading=math.pi/2} } })
        MOCK.add_group({ name = "dd", side = 2, category = 3, units = { {x=0,y=5000} } })
        O = RETPATH.formation_offset(cv.units[1], math.pi / 2, "dd")
        """)
    # Heading east: 3 km east is ahead, 1 km south is to the right.
    assert lua.eval("O.forward") == pytest.approx(3000)
    assert lua.eval("O.right") == pytest.approx(1000)
