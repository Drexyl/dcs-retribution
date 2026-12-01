from __future__ import annotations

import math
from typing import Any

from tests.pathing import harness

# A river from x=5000 to x=5200 with one bridge, at y=3000.
RIVER = """
MOCK.surface = function(x, y) return (x > 5000 and x < 5200) and 3 or 1 end
MOCK.road = function(x, y) return x, 3000 end
MOCK.road_path = function(x1, y1, x2, y2) return { {x=x1, y=3000}, {x=x2, y=3000} } end
"""

# Spawn, reform (hold 600 s), attack, objective (hold), fallback.
TANKS = """
MOCK.add_group({ name = "tanks", side = 2, category = 2, units = { {x=0,y=0}, {x=0,y=20} },
    route = {
        {x=0,y=0,speed=5,action="Off Road",task={id="ComboTask",params={tasks={"ALARM"}}}},
        {x=50,y=0,speed=5,action="Off Road",task={id="ComboTask",params={tasks={
            {id="ControlledTask",params={task={id="Hold"},stopCondition={duration=600}}} }}}},
        {x=10000,y=0,speed=5,action="Off Road",task={id="ComboTask",params={tasks={"ATTACK"}}}},
        {x=14000,y=0,speed=5,action="Off Road",task={id="ComboTask",params={tasks={"HOLD"}}}},
        {x=-2500,y=0,speed=5,action="Off Road",task={id="ComboTask",params={tasks={}}}},
    } })
MOCK.groups.tanks.holding = true
RETPATH.start_front_line({ { group = "tanks", side = "blue", artillery = "false",
    preferRoads = "false", retreatIndex = "5", retreatX = "-2500", retreatY = "0" } })
"""


def points(lua: Any, group: str) -> list[Any]:
    return list(lua.eval(f"MOCK.groups['{group}'].route").values())


def first_task(point: Any) -> Any:
    tasks = point.task.params.tasks
    return tasks[1] if tasks is not None else None


def advance(extra: str = RIVER, run: int = 30) -> Any:
    lua = harness.make_lua()
    lua.execute(extra + TANKS + f"MOCK.run({run}, 0.05)")
    assert harness.errors(lua) == []
    return lua


def test_advance_uses_the_bridge_and_keeps_every_task_in_order() -> None:
    lua = advance()
    route = points(lua, "tanks")
    tasks = [first_task(p) for p in route]
    assert [t for t in tasks if isinstance(t, str)] == ["ALARM", "ATTACK", "HOLD"]
    hold = tasks[1]
    assert hold.id == "ControlledTask"
    # The hold restarts with the new route, so only what was left of it remains.
    assert 560 < hold.params.stopCondition.duration <= 600
    assert (route[-1].x, route[-1].y) == (-2500, 0), "fallback waypoint stays last"
    crossing = [
        (a, b) for a, b in zip(route, route[1:]) if a.x < 5000 < b.x and b.x < 14000
    ]
    assert len(crossing) == 1
    a, b = crossing[0]
    assert a.y == b.y == 3000
    assert b.action == "On Road"


def test_fallback_leg_is_not_planned() -> None:
    # The way to the fallback point crosses the river again, but it is only ever used
    # by the trigger, from wherever the group is then.
    lua = advance()
    route = points(lua, "tanks")
    assert (route[-2].x, route[-2].y) == (14000, 0)


def test_open_ground_is_left_alone() -> None:
    lua = advance(extra="")
    assert lua.eval("MOCK.groups.tanks.set_count") is None


def test_unreachable_objective_keeps_the_original_route() -> None:
    lua = advance(
        extra="MOCK.surface = function(x, y) return (x > 5000 and x < 5200) and 3 or 1 end ",
        run=200,
    )
    assert lua.eval("MOCK.groups.tanks.set_count") is None
    assert any("keeping its route" in line for line in harness.log(lua))


def test_group_already_past_its_reform_point_does_not_turn_back() -> None:
    lua = harness.make_lua()
    lua.execute(
        RIVER
        + TANKS.replace(
            "RETPATH.start", "MOCK.groups.tanks.units[1].x = 600 RETPATH.start"
        )
        + "MOCK.run(30, 0.05)"
    )
    route = points(lua, "tanks")
    assert route[0].x == 600
    assert all(p.x >= 600 for p in route[1:-1])


def test_retreat_plans_a_covered_way_back() -> None:
    lua = advance()
    lua.execute("""
        local u = MOCK.groups.tanks.units
        u[1].x, u[2].x = 12000, 12000
        HANDLED = RETPATH.retreat("tanks")
        AGAIN = RETPATH.retreat("tanks")
        MOCK.run(30, 0.05)
        """)
    assert lua.eval("HANDLED") and lua.eval("AGAIN")
    route = points(lua, "tanks")
    assert (route[0].x, route[-1].x) == (12000, -2500)
    assert any(p.y == 3000 for p in route), "falls back over the bridge"
    assert all(first_task(p) is None for p in route)


def test_retreat_without_a_path_goes_straight_back() -> None:
    lua = advance()
    lua.execute("""
        local u = MOCK.groups.tanks.units
        u[1].x, u[2].x = 12000, 12000
        MOCK.road = function() return nil end
        RETPATH.retreat("tanks")
        MOCK.run(200, 0.05)
        """)
    route = points(lua, "tanks")
    assert [(p.x, p.y) for p in route] == [(12000, 0), (-2500, 0)]


def test_retreat_is_not_overwritten_by_a_late_plan() -> None:
    lua = harness.make_lua()
    lua.execute(RIVER + TANKS + """
        RETPATH.retreat("tanks")
        MOCK.run(30, 0.05)
        """)
    route = points(lua, "tanks")
    assert (route[-1].x, route[-1].y) == (-2500, 0) and len(route) == 2


def test_unknown_group_falls_through_to_the_original_task() -> None:
    lua = advance()
    assert lua.eval("RETPATH.retreat('nobody')") is False


def test_artillery_only_moves_to_fall_back() -> None:
    lua = harness.make_lua()
    lua.execute(
        RIVER
        + TANKS.replace('artillery = "false"', 'artillery = "true"')
        + "MOCK.run(30, 0.05)"
    )
    assert lua.eval("MOCK.groups.tanks.set_count") is None
    lua.execute("HANDLED = RETPATH.retreat('tanks') MOCK.run(30, 0.05)")
    assert lua.eval("HANDLED")
    assert points(lua, "tanks")[-1].x == -2500


def test_terrain_only_awareness_never_checks_line_of_sight() -> None:
    threat = """
        MOCK.add_group({ name = "enemy", side = 1, category = 2, units = { {x=7000,y=500} } })
        RETPATH.load_threats({ { group = "enemy", side = "red", domain = "ground",
            x = "7000", y = "500", range = "3500" } })
        """
    lua = advance(extra=RIVER + threat + "RETPATH.awareness = 0 ")
    assert lua.eval("MOCK.los_calls") == 0
    lua = advance(extra=RIVER + threat + "RETPATH.awareness = 2 ")
    assert lua.eval("MOCK.los_calls") > 0


# A road grid: roads every 3 km in both directions, everything in between is fields.
ROAD_GRID = """
local function snap(v) return math.floor(v / 3000 + 0.5) * 3000 end
MOCK.road = function(x, y) return snap(x), snap(y) end
MOCK.road_path = function(x1, y1, x2, y2)
    local points, x, y = { {x=x1, y=y1} }, snap(x1), snap(y1)
    local gx, gy = snap(x2), snap(y2)
    while x ~= gx or y ~= gy do
        if x ~= gx then x = x + (gx > x and 3000 or -3000)
        else y = y + (gy > y and 3000 or -3000) end
        points[#points + 1] = { x = x, y = y }
    end
    points[#points + 1] = { x = x2, y = y2 }
    return points
end
"""
CONVOY = """
MOCK.add_group({ name = "convoy", side = 2, category = 2, units = { {x=0,y=0} },
    route = { {x=0,y=0,speed=11,action="On Road"}, {x=30000,y=0,speed=11,action="On Road",
        task={id="ComboTask",params={tasks={"KEEP"}}}} } })
RETPATH.start_convoys({ { group = "convoy", side = "blue" } })
MOCK.run(60, 0.05)
"""
AMBUSH = """
MOCK.add_group({ name = "ambush", side = 1, category = 2, units = { {x=15000,y=500} } })
RETPATH.load_threats({ { group = "ambush", side = "red", domain = "ground",
    x = "15000", y = "500", range = "4000" } })
"""


def test_convoy_drives_round_an_ambush_by_road() -> None:
    lua = harness.make_lua()
    lua.execute(ROAD_GRID + AMBUSH + CONVOY)
    assert harness.errors(lua) == []
    route = points(lua, "convoy")
    assert (route[-1].x, route[-1].y) == (30000, 0)
    assert first_task(route[-1]) == "KEEP"
    assert all(p.action == "On Road" for p in route)
    assert min(math.hypot(p.x - 15000, p.y - 500) for p in route) > 4000
    length = sum(math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(route, route[1:]))
    assert length <= 30000 * 1.5


def test_convoy_does_not_make_an_endless_detour() -> None:
    lua = harness.make_lua()
    lua.execute(ROAD_GRID + AMBUSH.replace('"4000"', '"20000"') + CONVOY)
    assert harness.errors(lua) == []
    route = points(lua, "convoy")
    length = sum(math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(route, route[1:]))
    assert length <= 30000 * 1.5 + 1


def test_long_convoy_leg_is_split_for_dcs() -> None:
    lua = harness.make_lua()
    lua.execute(ROAD_GRID + CONVOY)
    route = points(lua, "convoy")
    legs = [math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(route, route[1:])]
    assert max(legs) <= 13000


def test_convoy_without_roads_is_left_alone() -> None:
    lua = harness.make_lua()
    lua.execute(CONVOY)
    assert lua.eval("MOCK.groups.convoy.set_count") is None
    assert harness.errors(lua) == []


def test_watchdog_replans_a_stuck_convoy_a_limited_number_of_times() -> None:
    lua = harness.make_lua()
    lua.execute(
        ROAD_GRID + "timer.scheduleFunction(RETPATH.run_watchdog, nil, 60)" + CONVOY
    )
    before = lua.eval("MOCK.groups.convoy.set_count")
    lua.execute("MOCK.groups.convoy.holding = true MOCK.run(3600, 1)")
    assert lua.eval("MOCK.groups.convoy.set_count") - before == 2


def test_watchdog_leaves_a_fighting_or_holding_group_alone() -> None:
    lua = harness.make_lua()
    lua.execute(RIVER + "timer.scheduleFunction(RETPATH.run_watchdog, nil, 60)" + TANKS)
    lua.execute("MOCK.run(60, 0.05)")
    before = lua.eval("MOCK.groups.tanks.set_count")
    lua.execute("MOCK.run(1800, 1)")  # holding at the start
    assert lua.eval("MOCK.groups.tanks.set_count") == before


def test_watchdog_leaves_a_group_alone_once_it_has_arrived() -> None:
    # The objective is in a lake, so the group stops on the shore instead.
    lua = harness.make_lua()
    lua.execute(
        "timer.scheduleFunction(RETPATH.run_watchdog, nil, 60)"
        "MOCK.surface = function(x, y) return x > 13200 and 3 or 1 end" + TANKS
    )
    lua.execute("MOCK.run(60, 0.05)")
    route = points(lua, "tanks")
    assert route[-2].x <= 13200
    lua.execute(f"""
        local u = MOCK.groups.tanks.units
        u[1].x, u[2].x = {route[-2].x}, {route[-2].x}
        COUNT = MOCK.groups.tanks.set_count
        MOCK.run(1800, 1)
        """)
    assert lua.eval("MOCK.groups.tanks.set_count") == lua.eval("COUNT")


def test_replanned_group_never_turns_back_to_passed_waypoints() -> None:
    lua = harness.make_lua()
    lua.execute(
        "timer.scheduleFunction(RETPATH.run_watchdog, nil, 60)"
        + ROAD_GRID
        + CONVOY.replace(
            "{x=30000,y=0", '{x=9000,y=0,speed=11,action="On Road"}, {x=30000,y=0'
        )
    )
    # Drive past the first waypoint, then break down between waypoints.
    lua.execute("""
        while MOCK.groups.convoy.units[1].x < 15000 do MOCK.run(10, 1) end
        MOCK.groups.convoy.holding = true
        COUNT = MOCK.groups.convoy.set_count
        MOCK.run(600, 1)
        """)
    assert lua.eval("MOCK.groups.convoy.set_count") > lua.eval("COUNT")
    assert all(p.x >= 12000 for p in points(lua, "convoy"))


def test_full_start_up_with_everything_enabled_and_disabled() -> None:
    data = """{ FrontLine = { { group = "tanks", side = "blue", artillery = "false",
        preferRoads = "false", retreatIndex = "5", retreatX = "-2500", retreatY = "0" },
        { group = "never generated", side = "red", retreatIndex = "0" } },
        Convoys = { { group = "missing", side = "red" } }, Ships = {}, Carriers = {},
        Threats = {} }"""
    tanks = TANKS[: TANKS.index("RETPATH.start")]
    on = harness.make_lua(data=data)
    on.execute(RIVER + tanks)
    harness.start(on)
    on.execute("MOCK.run(60, 0.05)")
    assert harness.errors(on) == []
    assert on.eval("MOCK.groups.tanks.set_count") == 1
    off = harness.make_lua(data=data, options="{ ground = false }")
    off.execute(RIVER + tanks)
    harness.start(off)
    off.execute("MOCK.run(60, 0.05)")
    assert off.eval("MOCK.groups.tanks.set_count") is None
    # With ground pathing off the trigger must run the original task.
    assert off.eval("RETPATH.retreat('tanks')") is False


def test_main_is_inert_in_missions_without_data() -> None:
    lua = harness.make_lua(load=False)
    lua.execute("dcsRetribution.Pathing = nil")
    for name in harness.LIBRARY_FILES + [harness.MAIN_FILE]:
        harness.run_file(lua, harness.PLUGIN_DIR / name)
    lua.execute("MOCK.run(60, 1)")
    assert lua.eval("RETPATH") is None
    assert harness.errors(lua) == []
