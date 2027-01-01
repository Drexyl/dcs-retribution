"""Measures how much time scripts take."""

from __future__ import annotations

from pathlib import Path

import pytest

from .dcsworld import DcsWorld
from .test_reckoning_framework import DATA

PROFILER = Path("resources/plugins/reckoning/reckoning_profiler.lua")

#: Time only passes when a script says so.
CLOCK = """
CLOCK = 0
os.clock = function() return CLOCK end
function work(milliseconds) CLOCK = CLOCK + milliseconds / 1000 end
"""


def bare(before: str = CLOCK) -> DcsWorld:
    world = DcsWorld()
    world.execute(before)
    world.execute(PROFILER.read_text(encoding="utf-8"))
    return world


def milliseconds(world: DcsWorld, name: str) -> int | None:
    entry = world.eval("RECKONING_PROFILER.entries")[name]
    return None if entry is None else round(entry.seconds * 1000)


def test_time_is_counted_for_whoever_set_it_up() -> None:
    world = bare()
    world.execute("""
        RECKONING_PROFILER:loading("a")
        timer.scheduleFunction(function(argument, now)
            seen = { argument, now }
            work(5)
            -- Later calls belong to the same plugin.
            timer.scheduleFunction(function() work(7) end, nil, now + 1)
            return now + 10
        end, "argument", 1)
        RECKONING_PROFILER:loading("b")
        handler = { onEvent = function(self, event) assert(self == handler) work(3) end }
        world.addEventHandler(handler)
        work(20)
        RECKONING_PROFILER:loading(nil)
    """)
    world.advance(15)
    assert list(world.eval("seen").values()) == ["argument", 11]
    assert milliseconds(world, "a") == 24
    world.execute("mock.event({ id = 1 })")
    assert milliseconds(world, "b") == 3
    world.execute("world.removeEventHandler(handler) mock.event({ id = 1 })")
    assert milliseconds(world, "b") == 3
    assert "b 20 ms" in world.eval("RECKONING_PROFILER:load_report()")
    assert world.errors == []


def test_calls_inside_others_are_counted_once() -> None:
    world = bare()
    world.execute("""
        timer.scheduleFunction(function()
            work(10)
            results = { RECKONING_PROFILER:measure("inner", function(a, b)
                work(4)
                return a, nil, b
            end, 1, 3) }
        end, nil, 1)
    """)
    world.advance(5)
    assert milliseconds(world, "mission file") == 10
    assert milliseconds(world, "inner") == 4
    assert round(world.eval("RECKONING_PROFILER.total") * 1000) == 14
    assert world.eval("results[1] == 1 and results[2] == nil and results[3] == 3")


def test_errors_look_as_if_nobody_measured() -> None:
    world = bare()
    world.execute("""
        timer.scheduleFunction(function()
            RECKONING_PROFILER:measure("inner", function() work(1) error("broken") end)
        end, nil, 1)
        timer.scheduleFunction(function() work(2) end, nil, 2)
    """)
    world.advance(5)
    assert len(world.errors) == 1 and world.errors[0].endswith("broken")
    assert milliseconds(world, "inner") == 1
    assert milliseconds(world, "mission file") == 2


def test_functions_can_still_be_removed() -> None:
    world = bare()
    world.execute("""
        local id = timer.scheduleFunction(function() ran = true end, nil, 5)
        timer.removeFunction(id)
    """)
    world.advance(10)
    assert world.eval("ran") is None


def profiled(tmp_path: Path, before: str = "") -> DcsWorld:
    world = DcsWorld(saved_games=tmp_path)
    world.execute("mock.country_side[2] = 2")
    world.execute(DATA)
    world.execute(before)
    world.execute(PROFILER.read_text(encoding="utf-8"))
    for name in ("base", "reckoning"):
        world.execute(f'RECKONING_PROFILER:loading("{name}")')
        world.load_plugin(name)
    world.execute("RECKONING_PROFILER:loading(nil)")
    return world


def test_with_moose_and_the_modules(tmp_path: Path) -> None:
    world = profiled(tmp_path)
    world.execute("""
        RECKONING.module({ name = "busy", start = function(self)
            self:every(10, function() for i = 1, 1e5 do end end)
            self:on(world.event.S_EVENT_SHOT, function() shot = true end)
        end })
        local machine = FSM:New()
        machine:SetStartState("A")
        machine:AddTransition("*", "Tick", "*")
        machine:__Tick(5)
    """)
    world.advance(700)
    world.execute("mock.event({ id = world.event.S_EVENT_SHOT })")
    assert world.eval("shot")
    names = set(world.eval("RECKONING_PROFILER.entries"))
    assert {"base", "reckoning", "reckoning: busy", "MOOSE EVENT", "MOOSE FSM"} <= names
    world.execute('mock.commands["2/Reckoning/Performance/Script load"]()')
    shown = world.eval("mock.messages[#mock.messages].text")
    assert "Scripts took" in shown and "Steps of the simulation" in shown
    written = world.lines_with("RECKONING|PROFILE|")
    assert any("reckoning: busy" in line for line in written)
    assert any("Loading: " in line and "base" in line for line in written)
    assert world.errors == []


@pytest.mark.parametrize("gone", ["os = nil", "os.clock = nil"])
def test_without_a_clock_nothing_changes(tmp_path: Path, gone: str) -> None:
    world = profiled(tmp_path, "original = timer.scheduleFunction " + gone)
    assert world.eval("timer.scheduleFunction == original")
    world.advance(6)
    assert world.eval("RECKONING.modules.profiler.state") == "running"
    world.execute('mock.commands["2/Reckoning/Performance/Script load"]()')
    assert "can't be timed" in world.eval("mock.messages[#mock.messages].text")
