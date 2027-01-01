"""Checks that the test missions for DCS are sound, as far as that works without DCS."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import cast

import shapely as shp
from dcs.terrain import Caucasus

from game.plugins import LuaPluginManager
from game.settings import Settings
from game.theater import ConflictTheater
from game.theater.landmap import load_landmap
from game.theater.pathing import sea_paths
from tests.missiongenerator.dcsworld import DcsWorld
from .make_missions import (
    make_airfields_mission,
    make_logistics_mission,
    make_air_defence_mission,
    make_cohorts_mission,
    make_missions_mission,
    make_movement_mission,
    make_performance_mission,
    make_pickups_mission,
    make_placement_mission,
    make_recon_mission,
    make_scripted_groups_mission,
)

AIRFIELDS = """
    mock.add_airbase("Kobuleti", 24, -317962, 635633, 2, 2)
    mock.add_airbase("Senaki-Kolkhi", 23, -281782, 647279, 2, 2)
"""


def results(world: DcsWorld) -> dict[str, bool]:
    return {r.name: r.passed for r in world.eval("TEST.results").values()}


def test_scripted_groups_mission(tmp_path: Path) -> None:
    (tmp_path / "Logs").mkdir()
    world = DcsWorld(make_scripted_groups_mission(tmp_path), tmp_path)
    world.advance(5)
    assert world.eval("RECKONING.results.spawned.count") == 6
    world.advance(1100)
    passed = results(world)
    for name, result in passed.items():
        # Nothing moves or shoots here, and there are no triggers.
        if name.startswith(("ids", "late", "trigger waits")):
            assert result, name
    assert len(passed) == 18
    assert not [e for e in world.errors if "script error" in e or "RECKONING|" in e]
    report = tmp_path / "Logs/reckoning-test-1-scripted-groups.txt"
    assert "PASS ids: Scripted ship" in report.read_text()


def test_cohorts_mission(tmp_path: Path) -> None:
    world = DcsWorld(make_cohorts_mission(tmp_path), tmp_path, AIRFIELDS)
    world.advance(1200)
    passed = results(world)
    # Ground units never get anywhere here, but Moose has created everything.
    for name in ("brigade starts", "airwing starts", "airwing takes off"):
        assert passed[name], name
        assert passed[f"{name}: control"], name
    assert passed["loss of a reserve is counted"]
    details = " ".join(world.lines_with("FAIL brigade carries out an order"))
    assert "nothing was created" not in details
    assert not [e for e in world.errors if "script error" in e or "RECKONING|" in e]


def test_placement_mission(tmp_path: Path) -> None:
    # The wood and the city, and the sea west of Kobuleti.
    before = """
        mock.obstacles = {
            { x = -290782, y = 651279, r = 200 },
            { x = -351438, y = 620439, r = 300 },
        }
        Unit.getDescByName = function(name)
            return { attributes = { Infantry = name == "Soldier M4" } }
        end
        mock.surface = function(x, y)
            return x > -330000 and x < -300000 and y < 627800 and 3 or 1
        end
    """
    world = DcsWorld(make_placement_mission(tmp_path), tmp_path, before)
    world.advance(900)
    passed = results(world)
    failed = [n for n, ok in passed.items() if not ok]
    # Nothing shoots here.
    assert failed == ["attack on the moved trucks"], world.lines_with("FAIL")
    assert len(passed) == 34, sorted(passed)
    assert not [e for e in world.errors if "script error" in e or "RECKONING|" in e]


def test_movement_mission(tmp_path: Path) -> None:
    # The same map that the routes were planned on.
    landmap = load_landmap(Path("resources/theaters/caucasus/landmap.p"))
    assert landmap is not None
    paths = sea_paths(cast(ConflictTheater, SimpleNamespace(landmap=landmap)))
    assert paths is not None
    world = DcsWorld(make_movement_mission(tmp_path), tmp_path)
    world.lua.globals().is_sea = lambda x, y: shp.contains_xy(paths.area, x, y).item()
    # And a lake near Senaki.
    world.execute("""
        mock.surface = function(x, y)
            local lake = (x + 290000) ^ 2 + (y - 653202) ^ 2 < 200 ^ 2
            return (lake or is_sea(x, y)) and 3 or 1
        end
    """)
    world.advance(1510)
    passed = results(world)
    assert len(passed) == 17
    # Nothing moves here.
    for name in (
        "ship on a bad route goes around",
        "planned route needs no change",
        "patrol box is in deep water",
        "measured: depth",
        "routes around the lake",
        "no front line group in the water",
    ):
        assert passed[name], (name, world.lines_with(name))
    assert "1 new routes" in " ".join(world.lines_with("held convoy")) or "2 new" in (
        " ".join(world.lines_with("held convoy"))
    )
    assert not [e for e in world.errors if "script error" in e or "RECKONING|" in e]


def test_recon_mission(tmp_path: Path) -> None:
    before = """
        mock.detected["Drone"] = { "Camp-1", "Camp-2" }
        mock.detected["Attackers"] = { "Column-1" }
    """
    world = DcsWorld(make_recon_mission(tmp_path), tmp_path, before)
    world.advance(60)
    world.execute("""
        local jet, depot = Unit.getByName("Photo flight-1"), Unit.getByName("Depot-1")
        jet.x, jet.y = depot.x, depot.y
    """)
    world.advance(60)
    world.execute("""
        local jet = Unit.getByName("Photo flight-1")
        jet.on_ground = true
        mock.event({ id = world.event.S_EVENT_LAND, initiator = jet })
    """)
    world.advance(1400)
    passed = results(world)
    assert [n for n, ok in passed.items() if not ok] == [], world.lines_with("FAIL")
    assert len(passed) == 10
    assert not [e for e in world.errors if "script error" in e or "RECKONING|" in e]


def test_air_defence_mission(tmp_path: Path) -> None:
    before = """
        mock.add_airbase("Kutaisi", 25, -284887, 683859, 2, 2)
        mock.add_airbase("Gudauta", 21, -196974, 516290, 1, 0)
        function Unit:getRadar()
            return self.radar == true, nil
        end
        for _, side in ipairs({ "blue", "red" }) do
            for _, country in pairs(mission.coalition[side].country) do
                for _, group in pairs(country.plane and country.plane.group or {}) do
                    if group.uncontrolled then PARKED = PARKED or {} PARKED[group.name] = true end
                end
            end
        end
        function each_parked(f)
            for name in pairs(PARKED) do
                local group = Group.getByName(name)
                if group then f(group:getUnit(1), group) end
            end
        end
        function started(group)
            for _, command in ipairs(group.commands) do
                if command.id == "Start" then return true end
            end
        end
    """
    world = DcsWorld(make_air_defence_mission(tmp_path), tmp_path, before)
    world.execute("""
        each_parked(function(unit) unit.on_ground = true end)
        for _, unit in ipairs(Group.getByName("Control site").units) do unit.radar = true end
        mock.detected["Red radar"] = { "Blue raid-1", "Blue raid-2", "Target" }
        mock.detected["Blue radar"] = { "Red raid-1", "Red raid-2" }
    """)
    world.advance(90)
    world.execute("""
        for name, base in pairs({ ["Red raid"] = "Kutaisi", ["Blue raid"] = "Gudauta" }) do
            local at = RECKONING.data.bases[base]
            for _, unit in ipairs(Group.getByName(name).units) do
                unit.x, unit.y = at.x + 60000, at.y
            end
        end
    """)
    world.advance(120)
    # Everyone is asked to start, and nobody was before.
    world.execute("""
        STARTED = 0
        each_parked(function(unit, group)
            if started(group) then STARTED = STARTED + 1 end
            unit.on_ground, unit.alt, unit.speed = false, 3000, 250
            mock.event({ id = world.event.S_EVENT_TAKEOFF, initiator = unit })
        end)
        Group.getByName("Missile site"):getUnit(1).radar = true
    """)
    assert world.eval("STARTED") == 4
    world.advance(60)
    world.execute("""
        for _, name in ipairs({ "Blue alert 1", "Red alert 2", "Missile site" }) do
            local unit = Group.getByName(name):getUnit(1)
            mock.event({ id = world.event.S_EVENT_SHOT, initiator = unit })
        end
    """)
    world.advance(1700)
    world.execute("""
        for _, name in ipairs({ "Blue alert 1", "Red alert 2" }) do
            local unit = Group.getByName(name):getUnit(1)
            unit.on_ground = true
            mock.event({ id = world.event.S_EVENT_LAND, initiator = unit })
        end
    """)
    world.advance(1100)
    passed = results(world)
    assert [n for n, ok in passed.items() if not ok] == [], world.lines_with("FAIL")
    assert len(passed) == 16
    assert not [e for e in world.errors if "script error" in e or "RECKONING|" in e]


def test_airfields_mission(tmp_path: Path) -> None:
    airport = Caucasus().airports["Kutaisi"]
    x, y = airport.position.x, airport.position.y
    airbase = f"mock.add_airbase([[Kutaisi]], {airport.id}, {x}, {y}, 2, 2)"
    world = DcsWorld(make_airfields_mission(tmp_path), tmp_path, airbase)
    world.execute("""
        function reports(event, name)
            local unit = Unit.getByName(name)
            mock.event({ id = world.event[event], initiator = unit,
                place = mock.airbases[1] })
        end
        function steam(heading, speed)
            local ship = Unit.getByName("Carrier-1")
            ship.heading, ship.speed = math.rad(heading), speed
        end
        circuit, hornet = Unit.getByName("Circuit-1"), Unit.getByName("Hornet-1")
        circuit.on_ground, home = true, { circuit.x, circuit.y }
        Unit.getByName("Player Hornet Pilot #1").on_ground = true
        steam(270, 6)
        """)
    world.advance(299)
    assert world.eval("RECKONING.carriers.ships[1].order") == "box"
    world.advance(30)
    assert world.eval("RECKONING.carriers.ships[1].order") == "wind"
    world.execute("steam(270, 12.5) reports('S_EVENT_TAKEOFF', 'Circuit-1')")
    world.advance(700)
    assert world.eval("RECKONING.carriers.ships[1].order") == "box"
    world.execute("steam(90, 9)")
    world.advance(800)
    world.execute("""
        local ship = Unit.getByName("Carrier-1")
        hornet.x, hornet.y, hornet.alt = ship.x, ship.y + 5000, 300
        steam(270, 12.5)
        reports('S_EVENT_LAND', 'Circuit-1')
        """)
    world.advance(60)
    world.execute("reports('S_EVENT_LAND', 'Hornet-1')")
    world.advance(1800)
    failed = {n for n, ok in results(world).items() if not ok}
    # Nothing really moves here.
    assert failed <= {"the tower sees it take off", "the tower sees it land"}
    assert len(results(world)) == 13
    problems = world.errors + world.lines_with("Error in FSM handler")
    assert not [e for e in problems if "script error" in e or "RECKONING|" in e]
    assert not [e for e in problems if "FSM" in e]


def test_missions_mission(tmp_path: Path) -> None:
    world = DcsWorld(make_missions_mission(tmp_path), tmp_path)
    world.execute("""
        for _, name in ipairs({ "Medevac", "Teams", "Engineers" }) do
            local unit = Unit.getByName(name .. "-1")
            local mission = dcsRetribution.Reckoning.flights[name].mission
            unit.x, unit.y = mission.x, mission.y
            unit.on_ground = name ~= "Engineers"
            unit.alt, unit.speed = name == "Engineers" and 200 or 0, 0
        end
        local radar = Group.getByName("Radar"):getUnit(1)
        radar.getRadar = function() return true end
        guns = { { count = 600, desc = { category = Weapon.Category.SHELL } } }
        Unit.getByName("Destroyer-1").ammo = guns
        """)
    world.advance(200)
    world.execute("""
        guns[1].count = 580
        local unit = Unit.getByName("Medevac-1")
        local home = dcsRetribution.Reckoning.bases.Kutaisi
        unit.x, unit.y = home.x, home.y
        """)
    world.advance(2300)
    passed = results(world)
    assert [n for n, ok in passed.items() if not ok] == [], world.lines_with("FAIL")
    assert len(passed) == 11
    assert not [e for e in world.errors if "script error" in e or "RECKONING|" in e]


def test_logistics_mission(tmp_path: Path) -> None:
    airports = Caucasus().airports
    airbases = "\n".join(
        f"mock.add_airbase([[{name}]], {airports[name].id}, "
        f"{airports[name].position.x}, {airports[name].position.y}, 2, 2)"
        for name in ("Kutaisi", "Senaki-Kolkhi")
    )
    world = DcsWorld(make_logistics_mission(tmp_path), tmp_path, airbases)
    world.execute("""
        function shoot(name, category)
            mock.event({ id = world.event.S_EVENT_SHOT,
                initiator = Group.getByName(name):getUnit(1), weapon = {
                    getDesc = function() return { category = category } end } })
        end
        circuit = Unit.getByName("Circuit-1")
        circuit.on_ground = true
        Group.getByName("Attackers of bombers"):getUnit(1).ammo = {
            { count = 4, desc = { category = Weapon.Category.BOMB } } }
    """)
    world.advance(300)
    world.execute("""
        circuit.on_ground = false
        mock.event({ id = world.event.S_EVENT_TAKEOFF, initiator = circuit })
        circuit.fuel, circuit.on_ground = 0.6, true
        mock.event({ id = world.event.S_EVENT_LAND, initiator = circuit })
        shoot("Supplied site", Weapon.Category.MISSILE)
        shoot("Attackers of bombers", Weapon.Category.BOMB)
        shoot("Attackers of bombers", Weapon.Category.BOMB)
        ROE = AI.Option.Ground.id.ROE
        HOLD, FIRE = AI.Option.Ground.val.ROE.WEAPON_HOLD, AI.Option.Ground.val.ROE.OPEN_FIRE
    """)
    assert world.eval("Group.getByName('Empty site').options[ROE] == HOLD")
    world.advance(600)
    assert world.eval("Group.getByName('Empty site').options[ROE] == FIRE")
    world.execute("shoot('Empty site', Weapon.Category.MISSILE)")
    world.advance(700)
    passed = results(world)
    assert [n for n, ok in passed.items() if not ok] == [], world.lines_with("FAIL")
    assert len(passed) == 12
    assert not [e for e in world.errors if "script error" in e or "RECKONING|" in e]


def test_performance_mission(tmp_path: Path) -> None:
    world = DcsWorld(make_performance_mission(tmp_path), tmp_path)
    world.execute("""
        -- Nothing moves here by itself.
        function bring(name, target, away)
            local a, b = Group.getByName(name), Group.getByName(target):getUnit(1)
            for _, unit in ipairs(a.units) do unit.x, unit.y = b.x + away, b.y end
        end
        function shoot(name, kind)
            local unit = Group.getByName(name):getUnit(1)
            mock.event({ id = world.event[kind], initiator = unit })
        end
    """)
    world.advance(200)
    # At long range, while everything else sleeps.
    world.execute('shoot("Weasels", "S_EVENT_SHOT")')
    world.advance(20)
    assert world.eval("{ RECKONING.sleepers:count() }")[1] == 66
    assert "enemy tanks wake them" not in results(world)
    world.execute("""
        bring("Visitor", "Guns", 1000)
        bring("Raiders", "Ambushed", 12000)
        bring("Attackers of planned target", "Planned target", 8000)
        bring("Searchers", "Found trucks", 8000)
    """)
    world.advance(30)
    assert world.eval("{ RECKONING.sleepers:count() }")[1] == 63
    world.execute("""
        shoot("Guns", "S_EVENT_SHOOTING_START")
        shoot("Ambushed", "S_EVENT_SHOT")
        shoot("Attackers of planned target", "S_EVENT_SHOT")
        shoot("Searchers", "S_EVENT_SHOT")
    """)
    world.advance(60)
    world.execute("""
        local unit = Unit.getByName("Shelled-2")
        mock.event({ id = world.event.S_EVENT_HIT, target = unit })
    """)
    world.advance(1900)
    passed = results(world)
    assert [n for n, ok in passed.items() if not ok] == [], world.lines_with("FAIL")
    assert len(passed) == 16
    assert not [e for e in world.errors if "script error" in e or "RECKONING|" in e]


def test_pickups_mission(tmp_path: Path) -> None:
    world = DcsWorld(make_pickups_mission(tmp_path), tmp_path)
    # As seen in DCS: they board, and stay where they were as far as scripts can tell.
    # The one named "Scripted" leaves nobody behind but waits in full.
    world.execute("""
        waits = { Campaign = 78, Scripted = 300, Nobody = 300 }
        function Unit:inAir()
            local wait = waits[self.name:match("^%a+")]
            local since = timer.getTime() - 200
            return not wait or since < 0 or since > wait
        end
        for name in pairs(waits) do
            local heli = Unit.getByName(name .. " helicopter-1")
            local soldier = Unit.getByName(name .. " soldier-1")
            if heli and soldier then heli.x, heli.y = soldier.x, soldier.y - 150 end
        end
    """)
    world.advance(5)
    world.execute("""
        local heli = Unit.getByName("Scripted helicopter-1")
        local soldier = Unit.getByName("Scripted soldier-1")
        heli.x, heli.y = soldier.x, soldier.y - 150
    """)
    world.advance(800)
    passed = {name.split(":")[0]: ok for name, ok in results(world).items()}
    assert passed == {
        "Campaign": True,
        "Scripted": False,
        "Nobody": True,
        "Cluster": False,  # never landed
        "Unnamed": False,
    }
    assert not [e for e in world.errors if "script error" in e or "RECKONING|" in e]


def test_scripted_soldier_keeps_his_boarding_order(tmp_path: Path) -> None:
    world = DcsWorld(make_pickups_mission(tmp_path), tmp_path)
    world.advance(5)
    assert world.eval("RECKONING.results.spawned.count") == 1
    assert world.eval(
        'tonumber(Group.getByName("Scripted soldier"):getID())'
        ' == EXPECTED["Scripted soldier"].group'
    )


def test_other_tests_get_the_default_plugins(tmp_path: Path) -> None:
    LuaPluginManager.load_settings(Settings())
    before = {p.identifier: p.enabled for p in LuaPluginManager.plugins()}
    make_cohorts_mission(tmp_path)
    assert {p.identifier: p.enabled for p in LuaPluginManager.plugins()} == before
