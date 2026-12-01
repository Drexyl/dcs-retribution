from __future__ import annotations

import heapq
import math
import random
from typing import Any, Optional

import pytest

from tests.pathing import harness

STEPS = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
DELTA = 100

GRID_PROFILE = """
function make_profile(cells)
    local function at(x, y)
        return cells[math.floor(x / 100 + 0.5) .. ":" .. math.floor(y / 100 + 0.5)]
    end
    return {
        node = at,
        edge = function(ax, ay, bx, by, ma, mb)
            return RETPATH.dist(ax, ay, bx, by) * (ma + mb) / 2
        end,
    }
end
"""


@pytest.fixture(scope="module")
def lua() -> Any:
    runtime = harness.make_lua()
    runtime.execute(GRID_PROFILE)
    return runtime


def set_cells(lua: Any, cells: dict[tuple[int, int], float]) -> None:
    lua.globals().CELLS = lua.table_from({f"{i}:{j}": m for (i, j), m in cells.items()})


def dijkstra(
    cells: dict[tuple[int, int], float], start: tuple[int, int], goal: tuple[int, int]
) -> Optional[float]:
    best = {start: 0.0}
    queue = [(0.0, start)]
    while queue:
        cost, cell = heapq.heappop(queue)
        if cell == goal:
            return cost
        if cost > best[cell]:
            continue
        for di, dj in STEPS:
            other = (cell[0] + di, cell[1] + dj)
            if other not in cells:
                continue
            step = DELTA * math.hypot(di, dj) * (cells[cell] + cells[other]) / 2
            if cost + step < best.get(other, math.inf):
                best[other] = cost + step
                heapq.heappush(queue, (cost + step, other))
    return None


def test_inherits_from_the_real_astar(lua: Any) -> None:
    assert lua.eval("ASTAR.version") is not None
    lua.execute("""
        a = RETPATH_ASTAR:New({ start = {x=0,y=0}, goal = {x=1,y=1},
            profile = {node = function() return 1 end, edge = function() return 1 end},
            delta = 100, margin = 1000 })
        """)
    assert lua.eval("a:IsInstanceOf('ASTAR')")
    # Instances must not share node tables through the class.
    assert lua.eval("ASTAR.nodes ~= a.nodes")


@pytest.mark.parametrize("seed", range(25))
def test_matches_dijkstra_on_random_weighted_grids(lua: Any, seed: int) -> None:
    rng = random.Random(seed)
    cells = {
        (i, j): rng.choice([1.0, 1.0, 1.5, 3.0])
        for i in range(-1, 22)
        for j in range(-1, 16)
        if rng.random() > 0.28
    }
    start, goal = (0, 0), (20, 13)
    cells[start] = cells[goal] = 1.0
    set_cells(lua, cells)
    lua.execute(f"""
        local astar = RETPATH_ASTAR:New({{
            start = {{x = 0, y = 0}}, goal = {{x = {goal[0] * DELTA}, y = {goal[1] * DELTA}}},
            profile = make_profile(CELLS), delta = {DELTA}, margin = 1e6 }})
        PATH, COST = astar:GetPath()
        """)
    expected = dijkstra(cells, start, goal)
    if expected is None:
        assert lua.eval("PATH") is None
        assert lua.eval("COST") == "no path"
    else:
        assert lua.eval("COST") == pytest.approx(expected)


def wall_cells(gap: Optional[int]) -> dict[tuple[int, int], float]:
    cells = {(i, j): 1.0 for i in range(-2, 23) for j in range(-12, 13)}
    for j in range(-12, 13):
        if j != gap:
            cells.pop((10, j))
    return cells


def test_smoothed_path_goes_through_the_gap_and_never_crosses_the_wall(
    lua: Any,
) -> None:
    cells = wall_cells(gap=8)
    set_cells(lua, cells)
    lua.execute("""
        POINTS = RETPATH.search({ start = {x=0,y=0}, goal = {x=2000,y=0},
            profile = make_profile(CELLS), delta = 100, margin = 5000 })
        """)
    points = [(p.x, p.y) for p in lua.eval("POINTS").values()]
    assert points[0] == (0, 0) and points[-1] == (2000, 0)
    assert len(points) <= 6
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        n = 200
        for k in range(n + 1):
            x, y = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
            cell = (math.floor(x / 100 + 0.5), math.floor(y / 100 + 0.5))
            assert cell in cells, f"crossed the wall at {x}, {y}"


def test_sealed_wall_has_no_path(lua: Any) -> None:
    set_cells(lua, wall_cells(gap=None))
    lua.execute("""
        POINTS, REASON = RETPATH.search({ start = {x=0,y=0}, goal = {x=2000,y=0},
            profile = make_profile(CELLS), delta = 100, margin = 5000 })
        """)
    assert lua.eval("POINTS") is None
    assert lua.eval("REASON") == "no path"


def test_node_limit_is_reported(lua: Any) -> None:
    set_cells(lua, wall_cells(gap=8))
    lua.execute("""
        POINTS, REASON = RETPATH.search({ start = {x=0,y=0}, goal = {x=2000,y=0},
            profile = make_profile(CELLS), delta = 100, margin = 5000, max_nodes = 20 })
        """)
    assert lua.eval("POINTS") is None
    assert lua.eval("REASON") == "node limit"


def test_plan_retries_with_a_wider_search(lua: Any) -> None:
    set_cells(lua, wall_cells(gap=8))
    lua.execute("""
        POINTS = RETPATH.plan({ name = "t", start = {x=0,y=0}, goal = {x=2000,y=0},
            profile = make_profile(CELLS),
            attempts = { {delta=100, margin=300}, {delta=100, margin=5000} } })
        """)
    assert lua.eval("POINTS") is not None


def test_jobs_are_time_sliced_prioritised_and_isolated() -> None:
    lua = harness.make_lua()
    lua.execute("""
        RETPATH.budget = 10
        RETPATH.TICK_SECONDS = 1000
        ORDER = {}
        MAX_PER_TICK, per_tick, last_time = 0, 0, -1
        local function work(name, n)
            return function()
                for i = 1, n do
                    if timer.getTime() ~= last_time then per_tick, last_time = 0, timer.getTime() end
                    per_tick = per_tick + 1
                    MAX_PER_TICK = math.max(MAX_PER_TICK, per_tick)
                    RETPATH.spend(1)
                end
                return name
            end
        end
        local function done(r) ORDER[#ORDER + 1] = tostring(r) end
        RETPATH.submit("low", RETPATH.PRIORITY.CONVOY, work("low", 50), done)
        RETPATH.submit("bad", RETPATH.PRIORITY.SHIP, function() error("boom") end, done)
        RETPATH.submit("high", RETPATH.PRIORITY.CARRIER, work("high", 50), done)
        MOCK.run(10, 0.05)
        """)
    assert list(lua.eval("ORDER").values()) == ["high", "nil", "low"]
    assert lua.eval("MAX_PER_TICK") <= 11
    assert lua.eval("RETPATH.pending_jobs()") == 0
    assert any("boom" in e for e in harness.errors(lua))


def test_library_is_inert_without_moose() -> None:
    lua = harness.make_lua(moose=False)
    assert lua.eval("RETPATH") is None
