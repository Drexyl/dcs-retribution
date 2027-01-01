"""Runs the live battlefield framework with the real, unmodified MOOSE."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from dcs import Mission, Point
from dcs.terrain import Caucasus
from dcs.vehicles import Armor

from game.missiongenerator.luatables import lua_table
from game.missiongenerator.scriptedgroups import References
from .dcsworld import DcsWorld, lua51

DATA = """
dcsRetribution = {
    plugins = { reckoning = {} },
    Reckoning = {
        radio = { [2] = { frequency = 251, modulation = 0 } },
        bases = { ["base-1"] = { name = "Kutaisi" } },
        owners = { ["Colt 1"] = "campaign" },
        pools = {
            ["aircraft/a"] = { side = 2, kind = "aircraft", type = "F-15C", count = 4 },
            ["vehicle/b"] = { side = 1, kind = "vehicle", type = "T-90", count = 2 },
        },
    },
}
function make_group(name, id, ...)
    local units = {}
    for i, unit_name in ipairs({ ... }) do
        units[i] = {
            name = unit_name, unitId = id * 100 + i, type = "M-1 Abrams",
            x = 0, y = i * 20, heading = 0, skill = "High",
        }
    end
    return {
        name = name, groupId = id, x = 0, y = 0, task = "Ground Nothing", units = units,
        route = { points = { { x = 0, y = 0, type = "Turning Point", action = "Off Road",
            speed = 0, task = { id = "ComboTask", params = { tasks = {} } } } } },
    }
end
function entry(when, group)
    return { when = when, side = 2, country = 2, category = 2, group = group }
end
"""


def start(
    tmp_path: Path, before: str = "", saved_games: Path | None = None
) -> DcsWorld:
    world = DcsWorld(saved_games=saved_games or tmp_path)
    world.execute("mock.country_side[2] = 2")
    world.execute(DATA)
    world.execute(before)
    world.load_plugin("base")
    world.load_plugin("reckoning")
    return world


@pytest.fixture
def world(tmp_path: Path) -> Iterator[DcsWorld]:
    world = start(tmp_path)
    yield world
    assert world.errors == []


def state(tmp_path: Path) -> dict[str, Any]:
    data = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_failing_module_is_switched_off_alone(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("""
        good, bad, stopped = 0, 0, 0
        RECKONING.module({
            name = "bad",
            start = function(self)
                self:every(10, function() bad = bad + 1 error("broken") end)
                self:on(world.event.S_EVENT_SHOT, function() bad = bad + 100 end)
                assert(RECKONING.claims:claim("Tanks", "bad"))
                RECKONING.menus:command(self, 2, "Bad", "Press", function() end)
            end,
            stop = function() stopped = stopped + 1 error("also broken") end,
        })
        RECKONING.module({
            name = "good",
            start = function(self) self:every(10, function() good = good + 1 end) end,
        })
        """)
    world.advance(206)
    assert world.eval("bad") == 5
    assert world.eval("good") == 20
    assert world.eval("stopped") == 1
    world.execute("mock.event({ id = world.event.S_EVENT_SHOT })")
    assert world.eval("bad") == 5
    assert world.eval('RECKONING.claims:owner("Tanks")') is None
    assert world.eval("next(mock.commands)") is None
    modules = {m["name"]: m for m in state(tmp_path)["reckoning"]["modules"]}
    assert modules["bad"]["state"] == "failed"
    assert modules["good"]["state"] == "running"
    assert len(world.lines_with("Module bad was switched off")) == 1


def test_module_that_cannot_start(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("""
        RECKONING.module({ name = "a", start = function() error("no") end })
        RECKONING.module({ name = "b", start = function() b = true end })
        RECKONING.module({
            name = "c", enabled = function() return false end,
            start = function() c = true end,
        })
        """)
    world.advance(6)
    assert world.eval("RECKONING.modules.a.state") == "failed"
    assert world.eval("b") is True
    assert world.eval("c") is None
    assert world.eval("RECKONING.modules.c.state") == "off"


def test_repeating_call_can_end_itself(world: DcsWorld) -> None:
    world.execute("""
        calls, later = 0, nil
        RECKONING.module({ name = "a", start = function(self)
            self:every(5, function() calls = calls + 1 return calls < 3 end, 0)
            self:after(7, function(a, b, c) later = c end, 1, nil, 3)
        end })
        """)
    world.advance(100)
    assert world.eval("calls") == 3
    assert world.eval("later") == 3


def test_claims(world: DcsWorld) -> None:
    world.execute("""
        claims = RECKONING.claims
        assert(not claims:claim("Colt 1", "chief", 100), "the campaign keeps its flights")
        assert(claims:claim("Tanks", "chief"))
        assert(claims:claim("Tanks", "chief"), "claiming twice is fine")
        assert(not claims:claim("Tanks", "brigade"), "same priority")
        assert(claims:claim("Tanks", "chief", 1, function(name) lost = name end))
        assert(claims:claim("Tanks", "brigade", 5))
        assert(lost == "Tanks")
        assert(not claims:release("Tanks", "chief"))
        assert(claims:owner("Tanks") == "brigade")
        assert(#claims:groups_of("brigade") == 1)
        claims:release_all("brigade")
        assert(claims:owner("Tanks") == nil)
        """)


def test_reserves_are_limited_and_losses_counted_once(
    world: DcsWorld, tmp_path: Path
) -> None:
    world.execute("""
        reserves = RECKONING.reserves
        assert(reserves:draw("aircraft/a", 5) == nil)
        assert(reserves:draw("unknown", 1) == nil)
        assert(reserves:draw("aircraft/a", 0) == nil)
        draw = reserves:draw("aircraft/a", 3, "chief")
        assert(reserves:available("aircraft/a") == 1)
        assert(#reserves:find(2, "aircraft") == 1 and #reserves:find(1, "aircraft") == 0)
        coalition.addGroup(2, 2, make_group("QRF", 7, "QRF-1", "QRF-2", "QRF-3"))
        draw:attach({ "QRF-1", "QRF-2", "QRF-3" })
        mock.event({
            id = world.event.S_EVENT_KILL, target = Unit.getByName("QRF-1"),
            initiator = Unit.getByName("QRF-2"),
        })
        mock.destroy("QRF-1")
        """)
    assert world.eval('reserves.pools["aircraft/a"].lost') == 1
    world.execute("draw:give_back()")
    assert world.eval('reserves:available("aircraft/a")') == 3
    # Home again, so it isn't the reserve's loss anymore.
    world.execute('mock.destroy("QRF-2")')
    world.advance(20)
    assert state(tmp_path)["reckoning"]["reserves"] == [
        {"pool": "aircraft/a", "size": 4, "drawn": 3, "lost": 1, "out": 0}
    ]


GROUPS = """
RECKONING_GROUPS = {
    entry("start", make_group("SAM", 11, "SAM-1", "SAM-2")),
    entry("request", make_group("Convoy", 12, "Convoy-1")),
}
"""


def test_groups_keep_names_and_losses(tmp_path: Path) -> None:
    world = start(tmp_path, GROUPS)
    # Other plugins look for their groups while they load.
    assert world.eval('Group.getByName("SAM"):getID()') == 11
    assert world.eval('GROUP:FindByName("SAM"):CountAliveUnits()') == 2
    assert world.eval("RetUtils.getGroupNameById(11)") == "SAM"
    assert world.eval('Group.getByName("Convoy")') is None
    assert world.eval('RECKONING.spawner:spawn("Convoy") ~= nil')
    assert world.eval('RECKONING.spawner:spawn("Convoy")') is None
    world.execute('mock.destroy("SAM-2")')
    world.advance(20)
    report = state(tmp_path)
    assert report["dead_events"] == ["SAM-2"]
    assert report["reckoning"]["spawned"]["count"] == 2
    assert world.errors == []


def test_groups_that_dcs_changes_or_refuses_are_reported(tmp_path: Path) -> None:
    before = GROUPS + 'mock.renumber_groups = true mock.refuse_groups["SAM"] = true'
    world = start(tmp_path, before)
    world.execute('RECKONING.spawner:spawn("Convoy")')
    world.advance(20)
    report = state(tmp_path)["reckoning"]["spawned"]
    assert report["failed"] == ["SAM"]
    assert report["renumbered"] == ["Convoy"]
    assert report["count"] == 1


def test_moose_accepts_a_scripted_group_as_template(tmp_path: Path) -> None:
    before = """
        local template = make_group("Template", 20, "Template-1", "Template-2")
        template.lateActivation = true
        RECKONING_GROUPS = { entry("start", template) }
    """
    world = start(tmp_path, before)
    world.execute("""
        platoon = PLATOON:New("Template", 2, "1st Platoon")
        assert(platoon and platoon.templategroup, "no cohort")
        spawned = SPAWN:NewWithAlias("Template", "Copy"):Spawn()
        """)
    assert world.eval("platoon.aircrafttype") == "M-1 Abrams"
    assert world.eval("spawned:CountAliveUnits()") == 2
    assert world.errors == []


def test_calls_are_text_without_srs(world: DcsWorld) -> None:
    world.execute('RECKONING.radio:say({ side = 2, from = "Magic", text = "Hello" })')
    world.execute('RECKONING.radio:say({ side = 1, text = "Privet" })')
    messages = [(m.target, m.text) for m in world.eval("mock.messages").values()]
    assert messages == [(2, "[251.000] Magic: Hello"), (1, "Privet")]


@pytest.fixture
def srs_world(tmp_path: Path) -> DcsWorld:
    config = tmp_path / "Config"
    config.mkdir()
    (config / "Moose_MSRS.lua").write_text(
        'MSRS_Config = { Path = "C:\\\\SRS", Port = 5002, Backend = "srsexe" }'
    )
    world = start(tmp_path)
    world.execute("""
        spoken = {}
        function MSRS:PlayTextExt(text, delay, frequency)
            spoken[#spoken + 1] = {
                text = text, side = self.coalition, frequency = frequency,
                at = timer.getTime(),
            }
        end
        """)
    return world


def test_calls_on_one_frequency_wait_for_each_other(srs_world: DcsWorld) -> None:
    srs_world.execute("""
        local text = "This is a rather long call that takes a while to say"
        RECKONING.radio:say({ side = 2, text = text })
        RECKONING.radio:say({ side = 2, text = "Second" })
        RECKONING.radio:say({ side = 2, text = "Elsewhere", frequency = 260 })
        """)
    srs_world.advance(60)
    spoken = {
        s.text: (s.side, s.frequency, s.at) for s in srs_world.eval("spoken").values()
    }
    assert len(spoken) == 3
    assert {side for side, _, _ in spoken.values()} == {2}
    assert spoken["Elsewhere"][1:] == (260, 0)
    assert spoken["Second"][1] == 251
    assert spoken["Second"][2] > 3
    assert srs_world.eval("#mock.messages") == 0
    assert srs_world.errors == []


def test_voice_can_be_switched_off_or_joined_by_text(srs_world: DcsWorld) -> None:
    srs_world.execute("""
        dcsRetribution.plugins.reckoning.textWithVoice = true
        RECKONING.radio:say({ side = 2, text = "Both" })
        dcsRetribution.plugins.reckoning.radioCalls = "Text only"
        RECKONING.radio:say({ side = 2, text = "Text" })
        """)
    srs_world.advance(30)
    assert [s.text for s in srs_world.eval("spoken").values()] == ["Both"]
    assert srs_world.eval("#mock.messages") == 2


def test_broken_voice_falls_back_to_text(srs_world: DcsWorld) -> None:
    srs_world.execute("""
        MSRSQUEUE.NewTransmission = function() error("no radio") end
        RECKONING.radio:say({ side = 2, text = "Hello" })
        """)
    assert srs_world.eval("mock.messages[1].text") == "[251.000] Hello"


def test_no_call_is_lost_when_srs_fails(srs_world: DcsWorld) -> None:
    srs_world.execute("""
        RECKONING.radio:say({ side = 2, text = "Works" })
        RECKONING.radio:say({ side = 2, text = "Waits" })
        function MSRS:PlayTextExt() error("no gRPC") end
        RECKONING.radio:say({ side = 2, text = "Fails", from = "Magic", frequency = 260 })
        RECKONING.radio:say({ side = 2, text = "Later", frequency = 260 })
        """)
    srs_world.advance(60)
    assert [s.text for s in srs_world.eval("spoken").values()] == ["Works"]
    assert [m.text for m in srs_world.eval("mock.messages").values()] == [
        "[260.000] Magic: Fails",
        "[260.000] Later",
        "[251.000] Waits",
    ]


@pytest.mark.parametrize("with_text", [False, True])
def test_failure_while_calls_are_waiting(srs_world: DcsWorld, with_text: bool) -> None:
    srs_world.eval("dcsRetribution.plugins.reckoning").textWithVoice = with_text
    srs_world.execute("""
        local speak = MSRS.PlayTextExt
        function MSRS:PlayTextExt(text, ...)
            if text == "Second" then error("SRS is gone") end
            return speak(self, text, ...)
        end
        for _, text in ipairs({ "First", "Second", "Third" }) do
            RECKONING.radio:say({ side = 2, text = text })
        end
        """)
    srs_world.advance(60)
    assert [s.text for s in srs_world.eval("spoken").values()] == ["First"]
    messages = [m.text for m in srs_world.eval("mock.messages").values()]
    expected = ["[251.000] Second", "[251.000] Third"]
    assert messages == (["[251.000] First"] if with_text else []) + expected


def test_names_with_quotes() -> None:
    lua = lua51.LuaRuntime()
    names = ['M551 "Sheridan"', "a\\", 'x"]=error("ran"),["y', "two\nlines"]
    lua.execute(lua_table({"flights": {n: {n: n} for n in names}}, "data"))
    flights = lua.globals().data.flights
    assert sorted(flights) == sorted(names)
    for name in names:
        assert flights[name][name] == name


def test_datalink_networks_are_not_references() -> None:
    mission = Mission(Caucasus())
    usa = mission.country("USA")
    for i in range(3):
        mission.vehicle_group(
            usa, f"Tanks {i}", Armor.M_1_Abrams, Point(0, i * 500, mission.terrain)
        )
    assert any("EPLRS" in str(g.points[0].dict()) for g in usa.vehicle_group)
    assert References.in_mission(mission).groups == set()


def test_one_bad_group_does_not_stop_the_others(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("""
        local function entry(name, unit)
            return { when = "start", side = 2, country = 2, category = 2, group = {
                name = name, groupId = 900, units = unit, route = { points = {} },
            } }
        end
        local good = { { name = "Good-1", type = "M-1 Abrams", x = 0, y = 0, unitId = 901 } }
        RECKONING.spawner:load({ entry("Bad", nil), entry("Good", good) })
        """)
    assert world.eval('Group.getByName("Good") ~= nil')
    failed = world.eval("RECKONING.results.spawned.failed")
    assert list(failed.values()) == ["Bad"]


def test_menus(world: DcsWorld) -> None:
    world.execute("""
        module = RECKONING.module({ name = "a", start = function(self)
            RECKONING.menus:command(self, 2, "Tasks", "Press", function(value)
                pressed = value
            end, 42)
        end })
        """)
    world.advance(6)
    world.execute('mock.commands["2/Reckoning/Tasks/Press"]()')
    assert world.eval("pressed") == 42
    world.execute("module:shut_down('stopped')")
    assert world.eval("next(mock.commands)") is None


def test_diagnostics(tmp_path: Path) -> None:
    world = start(tmp_path, "dcsRetribution.plugins.reckoning.diagnostics = true")
    world.advance(6)
    world.execute('mock.commands["2/Reckoning/Diagnostics/Status"]()')
    assert "Voice: text only" in world.eval("mock.messages[1].text")
    assert world.errors == []


def test_results(world: DcsWorld, tmp_path: Path) -> None:
    world.execute("""
        local results = RECKONING.results
        results:add_intel(2, "site-1", "identified", "DRONE")
        results:set_stock("base-1", "fuel", 10)
        results:set_stock("base-1", "fuel", 7)
        results:add_delivery("transfer-1", "base-1", 3)
        results:set_task("task-1", "success")
        results:add_capture("base-1", 2)
        """)
    world.advance(20)
    report = state(tmp_path)
    assert report["base_capture_events"] == ["base-1||2||Kutaisi"]
    results = report["reckoning"]
    assert results["version"] == 1
    assert results["intel"] == [
        {"side": 2, "site": "site-1", "level": "identified", "source": "DRONE"}
    ]
    assert results["stock"] == [{"base": "base-1", "item": "fuel", "amount": 7}]
    assert results["deliveries"] == [
        {"transfer": "transfer-1", "base": "base-1", "amount": 3}
    ]
    assert results["tasks"] == [{"id": "task-1", "result": "success"}]


def test_results_that_cannot_be_written_do_not_cost_the_losses(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("""
        coalition.addGroup(2, 2, make_group("Tanks", 5, "Tank-1"))
        mock.destroy("Tank-1")
        RECKONING.results.export = function() error("broken") end
        """)
    world.advance(20)
    report = state(tmp_path)
    assert report["dead_events"] == ["Tank-1"]
    assert "reckoning" not in report


def test_state_file_without_the_plugin(tmp_path: Path) -> None:
    world = DcsWorld(saved_games=tmp_path)
    world.load_plugin("base")
    world.advance(20)
    assert "reckoning" not in state(tmp_path)
    assert world.errors == []


#: Time passes with each look at the clock.
SLOW_CLOCK = "local t = 0 os.clock = function() t = t + 0.001 return t end"


@pytest.mark.parametrize("before", [SLOW_CLOCK, "os.clock = nil", ""])
def test_long_work_is_done_in_steps(tmp_path: Path, before: str) -> None:
    world = start(tmp_path, before)
    world.execute("""
        steps, finished = {}, 0
        module = RECKONING.module({ name = "a", start = function(self)
            self:in_steps(function()
                for i = 1, 1000 do
                    steps[timer.getTime()] = true
                    RECKONING.breathe()
                end
                worked = true
            end, function() finished = finished + 1 end)
        end })
        """)
    world.advance(60)
    assert world.eval("worked") is True
    assert world.eval("finished") == 1
    if before:
        assert len(list(world.eval("steps"))) > 3
    # Outside of it, this does nothing.
    world.execute("RECKONING.breathe()")
    assert world.errors == []


def test_work_that_fails_between_steps(tmp_path: Path) -> None:
    world = start(tmp_path, SLOW_CLOCK)
    world.execute("""
        finished = 0
        module = RECKONING.module({ name = "a", start = function(self)
            self:in_steps(function()
                for i = 1, 100 do RECKONING.breathe() end
                error("broken")
            end, function() finished = finished + 1 end)
        end })
        """)
    world.advance(60)
    assert world.eval("finished") == 1
    assert world.eval("module.errors") == 1
    assert world.eval("module.state") == "running"
    assert len(world.errors) == 1 and "broken" in world.errors[0]


def test_work_ends_with_its_module(tmp_path: Path) -> None:
    world = start(tmp_path, SLOW_CLOCK)
    world.execute("""
        count = 0
        module = RECKONING.module({ name = "a", start = function(self)
            self:in_steps(function()
                while true do count = count + 1 RECKONING.breathe() end
            end, function() end)
        end })
        """)
    world.advance(10)
    world.execute("module:shut_down('stopped') before = count")
    world.advance(10)
    assert world.eval("before > 0 and count == before")
