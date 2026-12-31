"""Runs the script for the newer mission types with the real, unmodified MOOSE."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from game.reckoningresults import ReckoningResults
from .dcsworld import DcsWorld

#: Flights of Blue around an enemy column with a radar, and a warship.
DATA = """
local function flight(task, x, y, more)
    local data = { side = 2, task = task, frequency = 250, players = false }
    data.mission = { id = task, name = "Senaki", x = x, y = y, radius = 1000 }
    for key, value in pairs(more or {}) do data[key] = value end
    return data
end
dcsRetribution = {
    plugins = { reckoning = {} },
    Reckoning = {
        fog = "full",
        radio = {},
        bases = {
            home = { name = "Kutaisi", side = 2, x = 0, y = 0 },
            theirs = { name = "Sochi", side = 1, x = 90000, y = 0 },
        },
        flights = {
            Medevac = flight("Medevac", 30000, 0, { helicopter = true }),
            Team = flight("Special Forces", 30000, 5000, { helicopter = true }),
            Engineers = flight("Runway Repair", 30000, 9000),
            Fac = flight("FAC(A)", 50000, 0),
            Listener = flight("ELINT", 0, 50000),
            Fighter = flight("Intercept", 0, 0),
            Hunter = flight("Killbox", 60000, 0),
        },
        sites = {
            ["00000000-0000-0000-0000-000000000001"] = { name = "RAMROD", side = 1, kind = "air defenses", base = "theirs",
                x = 60000, y = 1000, groups = { "Radar" }, statics = {} },
        },
        intel = { [1] = {}, [2] = {} },
        air_defence = { [1] = {}, [2] = { sites = {}, radars = { { group = "Ears" } } } },
    },
}
local function group(side, category, name, type_name, x, y, alt)
    coalition.addGroup(side, category, { name = name, x = x, y = y, units = { {
        name = name .. " 1", type = type_name, x = x, y = y, alt = alt, heading = 0,
        skill = "High" } } })
    return mock.units[name .. " 1"]
end
mock.country_side[1], mock.country_side[2] = 1, 2
medevac = group(2, 1, "Medevac", "UH-1H", 100, 0, 0)
team = group(2, 1, "Team", "UH-1H", 100, 0, 300)
engineers = group(2, 0, "Engineers", "C-130", 100, 0, 3000)
fac = group(2, 0, "Fac", "A-10C_2", 0, 80000, 3000)
listener = group(2, 0, "Listener", "S-3B", 0, 50000, 8000)
fighter = group(2, 0, "Fighter", "F-15C", 0, 300, 0)
fighter.on_ground = true
hunter = group(2, 0, "Hunter", "A-10C_2", 60000, 90000, 3000)
group(2, 2, "Ears", "55G6 EWR", 0, 0, 0)
tank = group(1, 2, "Column", "T-72B", 50000, 1000, 0)
radar = group(1, 2, "Radar", "1L13 EWR", 60000, 1000, 0)
ship = group(2, 3, "Ship", "PERRY", 40000, -9000, 0)
ship.ammo = { { count = 300, desc = { category = Weapon.Category.SHELL } } }
smoke, circles = {}, {}
trigger.action.smoke = function(at, color) smoke[#smoke + 1] = { at = at, color = color } end
trigger.action.circleToAll = function(side, _, at, radius)
    circles[#circles + 1] = { side = side, at = at, radius = radius }
end
function fly(unit, x, y, height)
    unit.x, unit.y, unit.alt, unit.on_ground, unit.speed = x, y, height, height == 0, 0
end
function human(unit) unit.player_name = "Maverick" end
"""


def start(folder: Path, before: str = "") -> DcsWorld:
    world = DcsWorld(saved_games=folder)
    world.execute(DATA)
    world.execute(before)
    world.load_plugin("base")
    world.load_plugin("reckoning")
    world.advance(7)
    return world


def results(world: DcsWorld, folder: Path) -> ReckoningResults:
    assert world.errors == []
    assert world.lines_with("Error in FSM handler") == []
    world.execute("mock.event({ id = world.event.S_EVENT_MISSION_END })")
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    return ReckoningResults.from_json(state["reckoning"])


def tasks(world: DcsWorld, folder: Path) -> dict[str, str]:
    return {t.id: t.result for t in results(world, folder).tasks}


def press(world: DcsWorld, text: str) -> str:
    commands: dict[Any, Any] = dict(world.eval("mock.commands").items())
    (command,) = [f for name, f in commands.items() if text in str(name) and f]
    command()
    return messages(world)[-1]


def messages(world: DcsWorld) -> list[str]:
    return [str(m.text) for m in world.eval("mock.messages").values()]


def test_nothing_is_done_without_flying(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.advance(120)
    found = results(world, tmp_path)
    assert found.tasks == ()
    assert "missions" in found.working_modules


def test_player_brings_the_wounded_home(tmp_path: Path) -> None:
    world = start(tmp_path, "human(medevac)")
    world.execute("fly(medevac, 29000, 0, 100)")
    world.advance(6)
    assert any("Green smoke" in m for m in messages(world))
    assert world.eval("smoke[1].at.x") == 30000
    world.execute("fly(medevac, 30100, 0, 0)")
    world.advance(20)
    # Too short.
    world.execute("fly(medevac, 30100, 0, 50)")
    world.advance(20)
    assert not any("aboard" in m for m in messages(world))
    world.execute("fly(medevac, 30100, 0, 0)")
    world.advance(40)
    assert any("aboard" in m for m in messages(world))
    assert tasks(world, tmp_path) == {}
    world.execute("fly(medevac, 1000, 0, 0)")
    world.advance(6)
    assert tasks(world, tmp_path) == {"Medevac": "success"}


@pytest.mark.parametrize("player", [True, False])
def test_the_wounded_die_with_their_helicopter(tmp_path: Path, player: bool) -> None:
    world = start(tmp_path, "human(medevac)" if player else "")
    world.execute("fly(medevac, 30100, 0, 0)")
    world.advance(40)
    # The campaign lands AI flights that are still on their way.
    expected = {} if player else {"Medevac": "success"}
    assert tasks(world, tmp_path) == expected
    world.execute("mock.destroy('Medevac 1')")
    world.advance(6)
    assert tasks(world, tmp_path) == {"Medevac": "failed"}


def test_team_is_dropped(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("fly(team, 30000, 5200, 0)")
    world.advance(40)
    assert tasks(world, tmp_path) == {"Special Forces": "success"}


def test_engineers_jump_from_low_level(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("fly(engineers, 30000, 9000, 3000)")
    world.advance(10)
    assert tasks(world, tmp_path) == {}
    world.execute("fly(engineers, 30000, 9000, 300)")
    world.advance(10)
    assert tasks(world, tmp_path) == {"Runway Repair": "success"}


def test_players_decide_when_engineers_jump(tmp_path: Path) -> None:
    world = start(tmp_path, "human(engineers)")
    assert "Too far" in press(world, "Drop the engineers")
    world.execute("fly(engineers, 30000, 9000, 3000)")
    assert "Too high" in press(world, "Drop the engineers")
    world.execute("fly(engineers, 30000, 9000, 300)")
    world.advance(10)
    assert tasks(world, tmp_path) == {}
    assert "The engineers are at Senaki" in press(world, "Drop the engineers")
    assert tasks(world, tmp_path) == {"Runway Repair": "success"}


def test_controller_marks_what_it_sees(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.advance(60)
    assert not any("T-72B" in m for m in messages(world))
    world.execute("fly(fac, 50000, 8000, 3000)")
    world.advance(60)
    assert any("1 enemy vehicles, T-72B" in m for m in messages(world))
    assert results(world, tmp_path).failed_modules == ()


def test_player_controller_marks_and_smokes(tmp_path: Path) -> None:
    world = start(tmp_path, "human(fac)")
    assert "No enemy" in press(world, "Smoke the nearest target")
    world.execute("fly(fac, 50000, 8000, 3000)")
    world.advance(61)
    assert not any("T-72B" in m for m in messages(world))
    assert "T-72B" in press(world, "Mark the nearest target")
    assert "Red smoke" in press(world, "Smoke the nearest target")
    assert world.eval("smoke[1].at.x") == 50000
    world.execute("mock.hidden = function() return true end")
    assert "No enemy" in press(world, "Smoke the nearest target")


def test_radars_are_heard_while_they_are_on(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.advance(120)
    assert results(world, tmp_path).intel == ()
    world.execute("radar.getRadar = function() return true end")
    world.advance(100)
    (report,) = results(world, tmp_path).intel
    assert (report.level.name, report.source.name) == ("LOCATED", "ELINT")


def test_players_are_scrambled(tmp_path: Path) -> None:
    world = start(tmp_path, "human(fighter)")
    assert "Nothing" in press(world, "Where is the nearest raid")
    world.execute("""
        coalition.addGroup(1, 0, { name = "Raid", x = 70000, y = 0, units = { {
            name = "Raid 1", type = "Su-24M", x = 70000, y = 0, alt = 5000, heading = 0,
            skill = "High" } } })
        mock.detected["Ears"] = { "Raid 1" }
        """)
    world.advance(100)
    calls = [m for m in messages(world) if "Scramble" in m]
    assert len(calls) == 1 and "1 aircraft" in calls[0]
    assert "miles" in press(world, "Where is the nearest raid")


def test_killboxes_are_on_the_map_of_their_side(tmp_path: Path) -> None:
    world = start(tmp_path)
    assert [(c.side, c.at.x) for c in world.eval("circles").values()] == [(2, 60000)]


def test_where_to_go(tmp_path: Path) -> None:
    world = start(tmp_path, "human(hunter)")
    text = press(world, "Where do I have to go")
    assert "Killbox, Senaki" in text and "elevation 0 ft" in text


def test_ships_fire_at_a_mark(tmp_path: Path) -> None:
    world = start(tmp_path)
    assert "Put a mark" in press(world, "Fire at the newest mark")
    world.execute("""
        world.getMarkPanels = function()
            return {
                { idx = 1, coalition = 2, initiator = fighter, pos = { x = 90000, y = 0, z = 0 } },
                { idx = 2, coalition = 1, initiator = tank, pos = { x = 0, y = 0, z = 0 } },
            }
        end
        """)
    assert "No warship" in press(world, "Fire at the newest mark")
    world.execute("""
        world.getMarkPanels = function()
            return { { idx = 3, coalition = 2, initiator = fighter,
                pos = { x = 50000, y = 0, z = 0 } } }
        end
        """)
    assert "Firing" in press(world, "Fire at the newest mark")
    task = world.eval("Group.getByName('Ship').current_task")
    assert task.id == "FireAtPoint" and task.params.point.x == 50000
    assert "not ready" in press(world, "Fire at the newest mark")
