"""Runs the logistics script with the real, unmodified MOOSE."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from game.reckoningresults import ReckoningResults
from .dcsworld import DcsWorld

HOME, FRONT, THEIRS = (
    "00000000-0000-0000-0000-000000000001",
    "00000000-0000-0000-0000-000000000002",
    "00000000-0000-0000-0000-000000000003",
)

#: A player's helicopter and jet at Kutaisi, and an empty missile site of Senaki's.
DATA = f"""
dcsRetribution = {{
    plugins = {{ reckoning = {{}} }},
    Reckoning = {{
        radio = {{}},
        bases = {{
            ["{HOME}"] = {{ name = "Kutaisi", side = 2, x = 0, y = 0 }},
            ["{FRONT}"] = {{ name = "Senaki", side = 2, x = 40000, y = 0 }},
            ["{THEIRS}"] = {{ name = "Sochi", side = 1, x = 90000, y = 0 }},
        }},
        supply = {{
            level = "full",
            bases = {{
                ["{HOME}"] = {{ fuel = 100, munitions = 50, weapons = 0 }},
                ["{FRONT}"] = {{ fuel = 0, munitions = 0, weapons = 0 }},
                ["{THEIRS}"] = {{ fuel = 70, munitions = 70, weapons = 70 }},
            }},
            silent = {{ {{ group = "SAM", base = "{FRONT}" }} }},
        }},
        sites = {{
            sam = {{ name = "RAMROD", side = 2, kind = "air defenses", base = "{FRONT}",
                    x = 40000, y = 1000, groups = {{ "SAM" }}, statics = {{}} }},
        }},
    }},
}}
local function group(category, name, type_name, x, y, alt)
    coalition.addGroup(2, category, {{ name = name, x = x, y = y, units = {{ {{
        name = name .. " 1", type = type_name, x = x, y = y, alt = alt, heading = 0,
        skill = "High" }} }} }})
end
mock.country_side[2] = 2
group(1, "Huey", "UH-1H", 100, 0, 0)
group(0, "Eagle", "F-15C", 0, 300, 0)
group(2, "SAM", "Kub 1S91 str", 40000, 1000, 0)
huey, eagle = mock.units["Huey 1"], mock.units["Eagle 1"]
huey.on_ground, huey.player_name = true, "Maverick"
eagle.on_ground, eagle.player_name = true, "Goose"
eagle.ammo = {{
    {{ count = 4, desc = {{ category = Weapon.Category.MISSILE,
        missileCategory = Weapon.MissileCategory.AAM }} }},
    {{ count = 600, desc = {{ category = Weapon.Category.SHELL }} }},
    {{ count = 2, desc = {{ category = Weapon.Category.BOMB }} }},
}}
trigger.action.setUnitInternalCargo = function(name, kg) cargo = kg end
function fire(unit, category, missile)
    mock.event({{ id = world.event.S_EVENT_SHOT, initiator = unit, weapon = {{
        getDesc = function()
            return {{ category = category, missileCategory = missile }}
        end }} }})
end
function fly(unit, x, height)
    unit.x, unit.alt, unit.on_ground = x, height, height == 0
end
"""


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path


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
    world.execute("mock.event({ id = world.event.S_EVENT_MISSION_END })")
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    return ReckoningResults.from_json(state["reckoning"])


def commands(world: DcsWorld) -> dict[str, Any]:
    return {
        str(name).split("/", 1)[1]: f
        for name, f in world.eval("mock.commands").items()
        if "Supplies" in str(name) and f
    }


def press(world: DcsWorld, text: str) -> str:
    """Selects a menu entry and returns what the player is told."""
    (command,) = [f for name, f in commands(world).items() if text in name]
    command()
    return str(list(world.eval("mock.messages").values())[-1].text)


def runs(found: ReckoningResults) -> list[tuple[str, str, str, float]]:
    return [
        (str(r.origin), str(r.destination), r.kind, round(r.tonnes, 1))
        for r in found.supply_runs
    ]


def test_aircraft_use_is_counted(folder: Path) -> None:
    world = start(folder)
    world.execute("""
        fly(eagle, 5000, 3000)
        mock.event({ id = world.event.S_EVENT_TAKEOFF, initiator = eagle })
        fire(eagle, Weapon.Category.MISSILE, Weapon.MissileCategory.AAM)
        fire(eagle, Weapon.Category.BOMB)
        fire(eagle, Weapon.Category.BOMB)
        fire(eagle, Weapon.Category.SHELL)
        eagle.fuel = 0.4
        """)
    world.advance(31)
    (sortie,) = results(world, folder).sorties
    assert sortie.unit == "Eagle 1"
    # 60% of the 5 tonnes that every aircraft holds here.
    assert sortie.fuel == pytest.approx(3000)
    assert sortie.fired == {"aa": 0.25, "other": 1}


def test_fuel_of_two_flights_adds_up(folder: Path) -> None:
    world = start(folder)
    world.execute("""
        for _ = 1, 2 do
            eagle.fuel = 1
            fly(eagle, 5000, 3000)
            mock.event({ id = world.event.S_EVENT_TAKEOFF, initiator = eagle })
            eagle.fuel = 0.5
            fly(eagle, 0, 0)
            mock.event({ id = world.event.S_EVENT_LAND, initiator = eagle })
        end
        """)
    (sortie,) = results(world, folder).sorties
    assert sortie.fuel == pytest.approx(5000)
    assert sortie.fired == {}


def test_site_shots_belong_to_its_base(folder: Path) -> None:
    world = start(folder)
    world.execute("fire(mock.units['SAM 1'], Weapon.Category.MISSILE)")
    found = results(world, folder)
    assert {str(base): shots for base, shots in found.site_shots.items()} == {FRONT: 1}
    assert found.sorties == ()


def test_only_transports_have_the_menu(folder: Path) -> None:
    world = start(folder)
    names = list(world.eval("mock.commands").keys())
    huey = world.eval("Group.getByName('Huey'):getID()")
    supplies = [str(n) for n in names if "Supplies" in str(n)]
    assert supplies and all(n.startswith(f"{huey}/") for n in supplies)


def test_player_flies_supplies_to_another_base(folder: Path) -> None:
    world = start(folder)
    # The mock's aircraft lift ten tonnes, of which 35% is freight, counted five times.
    assert "3.5 t of fuel loaded at Kutaisi" in press(world, "Load fuel")
    assert world.eval("cargo") == pytest.approx(3500)
    assert "Unload it first" in press(world, "Load munitions")
    world.execute("fly(huey, 20000, 0)")
    assert "no base of ours" in press(world, "Unload")
    world.execute("fly(huey, 40500, 0)")
    assert "counts as 18 t" in press(world, "Unload")
    assert world.eval("cargo") == 0
    assert "nothing in the hold" in press(world, "Unload")
    assert runs(results(world, folder)) == [(HOME, FRONT, "fuel", 17.5)]


def test_airdrop_from_low_level_only(folder: Path) -> None:
    world = start(folder)
    press(world, "Load fuel")
    world.execute("fly(huey, 40500, 900)")
    assert "Too high" in press(world, "Unload")
    world.execute("fly(huey, 40500, 200)")
    assert "dropped at Senaki" in press(world, "Unload")
    assert runs(results(world, folder)) == [(HOME, FRONT, "fuel", 14)]


def test_bringing_it_back_is_no_delivery(folder: Path) -> None:
    world = start(folder)
    press(world, "Load fuel")
    assert "Returned" in press(world, "Unload")
    assert world.eval(f"RECKONING.data.supply.bases['{HOME}'].fuel") == 100
    assert runs(results(world, folder)) == []


def test_cannot_take_what_is_not_there(folder: Path) -> None:
    world = start(folder)
    assert "no guided weapons to spare" in press(world, "Load guided weapons")
    world.execute("fly(huey, 90000, 0)")
    assert "no base of ours" in press(world, "Load fuel")
    world.execute("fly(huey, 0, 100)")
    assert "Land at a base first" in press(world, "Load fuel")
    assert runs(results(world, folder)) == []


def test_load_is_lost_with_the_aircraft(folder: Path) -> None:
    world = start(folder)
    press(world, "Load fuel")
    world.execute("""
        mock.event({ id = world.event.S_EVENT_CRASH, initiator = huey })
        fly(huey, 40500, 0)
        """)
    assert "nothing in the hold" in press(world, "Unload")
    assert runs(results(world, folder)) == []


def test_crate_counts_once_it_rests_at_another_base(folder: Path) -> None:
    world = start(folder)
    assert "is ahead of you" in press(world, "With munitions")
    crate = "mock.statics['Supplies #1']"
    world.advance(30)
    assert world.eval(f"{crate}.x") == pytest.approx(130)
    world.execute(f"{crate}.x = 41000")
    world.advance(10)
    assert world.eval(f"{crate} ~= nil")
    world.advance(10)
    assert not world.eval(f"{crate} ~= nil")
    assert runs(results(world, folder)) == [(HOME, FRONT, "munitions", 10.5)]


def test_empty_site_fires_again_after_a_delivery(folder: Path) -> None:
    world = start(folder)
    held = "Group.getByName('SAM').options"
    roe = f"{held}[AI.Option.Ground.id.ROE]"
    hold, fire = (
        world.eval(f"AI.Option.Ground.val.ROE.{name}")
        for name in ("WEAPON_HOLD", "OPEN_FIRE")
    )
    assert world.eval(roe) == hold
    press(world, "Load munitions")
    world.execute("fly(huey, 40500, 0)")
    press(world, "Unload")
    world.advance(121)
    assert world.eval(roe) == fire
    assert world.errors == []


def test_skynet_cannot_free_an_empty_site(folder: Path) -> None:
    skynet = """
        SkynetIADSAbstractRadarElement = { goLive = function(site)
            local free = AI.Option.Air.val.ROE.WEAPON_FREE
            Group.getByName(site:getDCSName()):getController():setOption(0, free)
            lives = (lives or 0) + 1
        end }
        site = setmetatable(
            { getDCSName = function() return "SAM" end },
            { __index = SkynetIADSAbstractRadarElement })
        """
    world = start(folder, skynet)
    roe = "Group.getByName('SAM').options[AI.Option.Ground.id.ROE]"
    world.execute("site:goLive()")
    assert world.eval("lives") == 1
    assert world.eval(roe) == world.eval("AI.Option.Ground.val.ROE.WEAPON_HOLD")


def test_what_planned_flights_need_stays(folder: Path) -> None:
    world = start(
        folder,
        f"""
        dcsRetribution.Reckoning.supply.bases["{HOME}"].reserved =
            {{ fuel = 99, munitions = 50, weapons = 0 }}
        """,
    )
    assert "0.2 t of fuel loaded" in press(world, "Load fuel")
    press(world, "Unload")
    assert "no munitions to spare" in press(world, "Load munitions")


def test_shots_of_the_dead_and_of_ships(folder: Path) -> None:
    world = start(folder)
    world.execute("""
        local sam = mock.units["SAM 1"]
        local describe = sam.getDesc
        sam.getDesc = function() return { category = Unit.Category.SHIP } end
        fire(sam, Weapon.Category.MISSILE)
        sam.getDesc = describe
        sam.isExist = function() return false end
        sam.getGroup = function() error("It is gone") end
        fire(sam, Weapon.Category.MISSILE)
        """)
    assert results(world, folder).site_shots == {}


def test_nothing_runs_without_logistics(folder: Path) -> None:
    world = start(folder, "dcsRetribution.Reckoning.supply = nil")
    assert world.eval("RECKONING.modules.supply.state") == "off"
    world.execute("fire(eagle, Weapon.Category.BOMB)")
    assert commands(world) == {}
    assert results(world, folder).sorties == ()


def test_runs_can_be_switched_off(folder: Path) -> None:
    world = start(folder, "dcsRetribution.plugins.reckoning.supplyRuns = false")
    assert world.eval("RECKONING.modules.supply.state") == "running"
    assert commands(world) == {}
