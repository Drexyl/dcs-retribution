from __future__ import annotations

import math
from typing import Any

import pytest

from tests.pathing import harness


@pytest.fixture
def lua() -> Any:
    return harness.make_lua()


def points(lua: Any, name: str = "POINTS") -> list[tuple[float, float]]:
    assert lua.eval(name) is not None, lua.eval("REASON")
    return [(p.x, p.y) for p in lua.eval(name).values()]


def samples(
    path: list[tuple[float, float]], step: float = 25
) -> list[tuple[float, float]]:
    out = []
    for (ax, ay), (bx, by) in zip(path, path[1:]):
        n = max(1, int(math.hypot(bx - ax, by - ay) / step))
        out += [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n) for k in range(n + 1)]
    return out


# An island across the direct route, and shoals east of it.
SEA = """
MOCK.surface = function(x, y)
    if math.abs(x - 20000) < 2000 and math.abs(y) < 8000 then return 1 end
    if math.abs(x - 20000) < 2000 and y >= 8000 and y < 20000 then return 2 end
    return 3
end
"""


def test_ship_goes_round_land_and_shoals_with_clearance(lua: Any) -> None:
    lua.execute(SEA + """
        POINTS, REASON = RETPATH.search({ start = {x=0,y=0}, goal = {x=40000,y=0},
            profile = RETPATH.naval_profile({ clearance = 1000 }),
            delta = 1000, margin = 40000 })
        """)
    path = points(lua)
    surface = lua.eval("MOCK.surface")
    assert all(surface(x, y) == 3 for x, y in samples(path))
    # West is the short way: land ends at y=-8000, shoals run to y=20000 in the east.
    assert min(y for _, y in path) < -8900


def test_small_island_inside_a_wide_clearance_is_seen(lua: Any) -> None:
    lua.execute("""
        -- 1500 m radius island, 2500 m off the direct route: inside the clearance, but
        -- nowhere near its rim.
        MOCK.surface = function(x, y)
            return (x - 20000)^2 + (y - 2500)^2 < 1500^2 and 1 or 3
        end
        P = RETPATH.naval_profile({ clearance = 5000 })
        """)
    assert lua.eval("P.node(20000, 0)") is None
    assert lua.eval("RETPATH.line_cost(P, 0, 0, 40000, 0, 1000)") is None
    assert lua.eval("P.node(20000, -5000)") is not None


def test_ship_avoids_water_shallower_than_its_draught(lua: Any) -> None:
    lua.execute("""
        MOCK.surface = function() return 3 end
        MOCK.depth = function(x, y)
            if math.abs(x - 20000) < 3000 and math.abs(y) < 5000 then return 8 end
            return -90 -- sign differs between reports; only the magnitude matters
        end
        local function go(depth)
            return RETPATH.search({ start = {x=0,y=0}, goal = {x=40000,y=0},
                profile = RETPATH.naval_profile({ clearance = 500, min_depth = depth }),
                delta = 1000, margin = 40000 })
        end
        DEEP, SHALLOW = go(20), go(5)
        """)
    assert max(abs(y) for _, y in points(lua, "DEEP")) >= 5000
    assert max(abs(y) for _, y in points(lua, "SHALLOW")) < 1


def test_ship_in_a_tight_berth_can_leave(lua: Any) -> None:
    lua.execute("""
        MOCK.surface = function(x, y)
            if x < 500 and math.abs(y) > 200 then return 1 end
            if x < -200 then return 1 end
            return 3
        end
        POINTS, REASON = RETPATH.search({ start = {x=0,y=0}, goal = {x=30000,y=0},
            profile = RETPATH.naval_profile({ clearance = 1000, start = {x=0,y=0} }),
            delta = 1000, margin = 20000 })
        """)
    assert points(lua)[-1] == (30000, 0)


def test_naval_threat_is_given_a_berth(lua: Any) -> None:
    lua.execute("""
        MOCK.surface = function() return 3 end
        local threat = { x = 30000, y = 2000, range = 12000 }
        POINTS, REASON = RETPATH.search({ start = {x=0,y=0}, goal = {x=60000,y=0},
            profile = RETPATH.naval_profile({ clearance = 500, threats = {threat},
                threat_weight = 4 }),
            delta = 2000, margin = 40000 })
        """)
    closest = min(math.hypot(x - 30000, y - 2000) for x, y in samples(points(lua)))
    assert closest > 10000


def test_sea_room_stops_at_the_coast(lua: Any) -> None:
    lua.execute("""
        MOCK.surface = function(x, y) return x > 20000 and 1 or 3 end
        local p = RETPATH.naval_profile({ clearance = 1000 })
        NORTH = RETPATH.sea_room(p, 0, 0, 0, 50000)
        SOUTH = RETPATH.sea_room(p, 0, 0, math.pi, 50000)
        """)
    assert 18000 <= lua.eval("NORTH") <= 19000
    assert lua.eval("SOUTH") == 50000


# A river along x=5000..5200 with one bridge, reached by road, at y=3000.
RIVER = """
MOCK.surface = function(x, y) return (x > 5000 and x < 5200) and 3 or 1 end
MOCK.road = function(x, y) return x, 3000 end
MOCK.road_path = function(x1, y1, x2, y2)
    return { {x=x1, y=3000}, {x=x2, y=3000} }
end
"""


def test_river_is_only_crossed_on_the_bridge(lua: Any) -> None:
    lua.execute(RIVER + """
        POINTS, REASON = RETPATH.search({ start = {x=0,y=0}, goal = {x=10000,y=0},
            profile = RETPATH.ground_profile({}), delta = 300, margin = 8000 })
        """)
    path = [(p.x, p.y, p.road) for p in lua.eval("POINTS").values()]
    surface = lua.eval("MOCK.surface")
    crossings = 0
    for (ax, ay, aroad), (bx, by, broad) in zip(path, path[1:]):
        wet = any(surface(x, y) == 3 for x, y in samples([(ax, ay), (bx, by)]))
        if wet:
            crossings += 1
            assert aroad and broad and ay == by == 3000
    assert crossings == 1


def test_unbridged_river_has_no_path(lua: Any) -> None:
    lua.execute("""
        MOCK.surface = function(x, y) return (x > 5000 and x < 5200) and 3 or 1 end
        POINTS = RETPATH.search({ start = {x=0,y=0}, goal = {x=10000,y=0},
            profile = RETPATH.ground_profile({}), delta = 300, margin = 4000 })
        """)
    assert lua.eval("POINTS") is None


def test_long_way_round_by_road_is_not_a_bridge(lua: Any) -> None:
    lua.execute(RIVER + """
        MOCK.road_path = function(x1, y1, x2, y2)
            return { {x=x1, y=3000}, {x=x1, y=90000}, {x=x2, y=90000}, {x=x2, y=3000} }
        end
        POINTS = RETPATH.search({ start = {x=0,y=0}, goal = {x=10000,y=0},
            profile = RETPATH.ground_profile({}), delta = 300, margin = 4000 })
        """)
    assert lua.eval("POINTS") is None


def test_vehicles_avoid_cliffs(lua: Any) -> None:
    lua.execute("""
        -- A 300 m ridge with 45 degree flanks, with a pass at y > 4000.
        MOCK.height = function(x, y)
            if y > 4000 then return 0 end
            return math.max(0, 300 - math.abs(x - 5000))
        end
        POINTS, REASON = RETPATH.search({ start = {x=0,y=0}, goal = {x=10000,y=0},
            profile = RETPATH.ground_profile({}), delta = 300, margin = 9000 })
        """)
    crossing = [y for x, y in samples(points(lua)) if abs(x - 5000) < 250]
    assert crossing and min(crossing) > 3900


def test_vehicles_prefer_the_masked_side_of_a_hill(lua: Any) -> None:
    lua.execute("""
        -- A threat east of the route can see everything east of y = -1500.
        MOCK.visible = function(a, b) return a.z > -1500 end
        local threat = { x = 5000, y = 2500, range = 6000 }
        local function go(los)
            return RETPATH.search({ start = {x=0,y=0}, goal = {x=10000,y=0},
                profile = RETPATH.ground_profile({ threats = {threat}, los_weight = los }),
                delta = 300, margin = 6000 })
        end
        MASKED, DIRECT = go(3), go(0)
        """)
    masked = [y for x, y in samples(points(lua, "MASKED")) if 3500 < x < 6500]
    assert masked and max(masked) <= -1400
    assert max(abs(y) for _, y in points(lua, "DIRECT")) < 400


def test_no_threat_cost_around_the_objective(lua: Any) -> None:
    lua.execute("""
        local threat = { x = 10000, y = 0, range = 4000 }
        P = RETPATH.ground_profile({ threats = {threat}, threat_weight = 2, los_weight = 2,
            ignore = { x = 10000, y = 0, radius = 2000 } })
        """)
    assert lua.eval("P.exposure(9500, 0)") == 0
    assert lua.eval("P.exposure(7000, 0)") > 2


def test_dead_threats_stop_counting_and_live_ones_move(lua: Any) -> None:
    lua.execute("""
        MOCK.add_group({ name = "boat", side = 1, category = 3, units = { {x=500, y=600} } })
        RETPATH.load_threats({
            { group = "boat", side = "red", domain = "naval", x = "0", y = "0", range = "1000" },
            { group = "gone", side = "red", domain = "naval", x = "0", y = "0", range = "1000" },
        })
        RETPATH.refresh_threats()
        LIST = RETPATH.hostile_threats(coalition.side.BLUE, "naval")
        """)
    assert lua.eval("#LIST") == 1
    assert (lua.eval("LIST[1].x"), lua.eval("LIST[1].y")) == (500, 600)
    assert lua.eval("#RETPATH.hostile_threats(coalition.side.RED, 'naval')") == 0
    assert lua.eval("#RETPATH.hostile_threats(coalition.side.BLUE, 'ground')") == 0
