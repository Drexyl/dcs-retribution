"""Runs the script for live data with the real, unmodified MOOSE."""

from __future__ import annotations

from pathlib import Path

from game.livemission import LivePicture, LiveUnit, LiveUnitKind
from game.livemission.picture import EnemyKnowledge
from game.theater import Player
from .dcsworld import DcsWorld

DATA = """
dcsRetribution = { plugins = { reckoning = {} }, Reckoning = { mission_id = "abc" } }
local function group(country, category, name, type_name, x, y, count, alt)
    local units = {}
    for i = 1, count do
        units[i] = { name = name .. " " .. i, type = type_name, x = x, y = y + (i - 1) * 30,
                     alt = alt or 0, heading = 0, skill = "High" }
    end
    coalition.addGroup(country, category, { name = name, x = x, y = y, units = units })
end
mock.country_side[2], mock.country_side[0] = 2, 1
group(2, 0, "Jet", "F-14B", 0, 0, 2, 3000)
group(0, 2, "Tanks", "T-90", 50000, 1000, 2)
group(0, 3, "Boat", "MOLNIYA", 60000, 1000, 1)
coalition.addStaticObject(0, { name = 'The "Depot"', type = "Warehouse", x = 52000, y = 50 })
mock.units["Jet 1"].speed = 200
mock.units["Jet 1"].heading = math.pi / 2
mock.units["Jet 2"].player_name = "Somebody"
"""


def start(folder: Path, before: str = "") -> DcsWorld:
    world = DcsWorld(saved_games=folder)
    world.execute(DATA)
    world.execute(before)
    world.load_plugin("base")
    world.load_plugin("reckoning")
    world.advance(8)
    return world


def picture(folder: Path) -> LivePicture:
    return LivePicture.from_json((folder / "live.json").read_text(encoding="utf-8"))


def units(folder: Path) -> dict[str, LiveUnit]:
    return {u.name: u for u in picture(folder).units}


def test_everything_is_written(tmp_path: Path) -> None:
    start(tmp_path)
    assert picture(tmp_path).mission_id == "abc"
    assert not picture(tmp_path).ended
    found = units(tmp_path)
    assert set(found) == {"Jet 1", "Jet 2", "Tanks 1", "Tanks 2", "Boat 1"}
    jet = found["Jet 1"]
    assert (jet.type_id, jet.side, jet.kind) == (
        "F-14B",
        Player.BLUE,
        LiveUnitKind.PLANE,
    )
    assert (jet.x, jet.y, jet.altitude_m) == (0, 0, 3000)
    assert (jet.heading, jet.speed_mps) == (90, 200)
    assert jet.in_air and not jet.is_player
    assert found["Jet 2"].is_player
    assert found["Tanks 1"].kind is LiveUnitKind.VEHICLE
    assert found["Boat 1"].kind is LiveUnitKind.SHIP


def test_it_keeps_up(tmp_path: Path) -> None:
    world = start(tmp_path)
    before = picture(tmp_path).time
    world.execute('mock.units["Jet 1"].x = 7000; mock.units["Tanks 1"].x = 51000')
    world.advance(6)
    assert picture(tmp_path).time > before
    assert units(tmp_path)["Jet 1"].x == 7000
    world.advance(15)
    assert units(tmp_path)["Tanks 1"].x == 51000


def test_detection_is_forgotten(tmp_path: Path) -> None:
    world = start(tmp_path, 'mock.detected["Jet"] = { "Tanks 1", "Jet 2" }')
    found = units(tmp_path)
    assert found["Tanks 1"].enemy_knowledge is EnemyKnowledge.RECOGNIZED
    assert found["Tanks 2"].enemy_knowledge is EnemyKnowledge.NOTHING
    assert found["Jet 2"].enemy_knowledge is EnemyKnowledge.NOTHING
    world.execute("mock.detected = {}")
    world.advance(20)
    assert units(tmp_path)["Tanks 1"].enemy_knowledge is EnemyKnowledge.NOTHING


def test_losses_are_counted_once(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("""
        mock.event({ id = world.event.S_EVENT_KILL, initiator = mock.units["Jet 1"],
                     target = mock.units["Tanks 1"] })
        mock.destroy("Tanks 1")
        mock.event({ id = world.event.S_EVENT_DEAD,
                     initiator = StaticObject.getByName('The "Depot"') })
        mock.event({ id = world.event.S_EVENT_DEAD })
    """)
    world.advance(20)
    tank, depot = picture(tmp_path).losses
    assert (tank.name, tank.type_id, tank.side) == ("Tanks 1", "T-90", Player.RED)
    assert (tank.x, tank.y) == (50000, 1000)
    assert (tank.killer, tank.killer_side) == ("Jet 1", Player.BLUE)
    assert (depot.name, depot.kind) == ('The "Depot"', LiveUnitKind.BUILDING)
    assert depot.killer is None and depot.killer_side is None
    assert "Tanks 1" not in units(tmp_path)


def test_objects_that_are_gone_do_no_harm(tmp_path: Path) -> None:
    """DCS raises errors for these, and too many errors switch a module off."""
    world = start(tmp_path)
    world.execute("""
        local gone = setmetatable({}, { __index = function()
            return function() error("Object doesn't exist") end
        end })
        for _ = 1, 10 do
            mock.event({ id = world.event.S_EVENT_KILL, initiator = gone,
                         target = mock.units["Tanks 1"] })
            mock.event({ id = world.event.S_EVENT_DEAD, initiator = gone })
        end
    """)
    assert world.eval('RECKONING.modules["live"].errors') == 0


def test_coming_back_unseen(tmp_path: Path) -> None:
    """A player that was shot down gets a new aircraft with the same name."""
    world = start(tmp_path, 'mock.detected["Tanks"] = { "Jet 1" }')
    assert units(tmp_path)["Jet 1"].enemy_knowledge is EnemyKnowledge.RECOGNIZED
    world.execute("""
        local jet = mock.units["Jet 1"]
        mock.detected = {}
        mock.event({ id = world.event.S_EVENT_DEAD, initiator = jet })
        jet.x, jet.type_name, jet.id_ = -90000, "F-16C_50", 999999
    """)
    world.advance(5)
    [loss] = picture(tmp_path).losses
    assert loss.type_id == "F-14B" and loss.x == 0
    assert loss.enemy_knowledge is EnemyKnowledge.RECOGNIZED
    back = units(tmp_path)["Jet 1"]
    assert (back.x, back.type_id) == (-90000, "F-16C_50")
    assert back.enemy_knowledge is EnemyKnowledge.NOTHING
    # That aircraft is lost too, and DCS reports it again much later.
    world.execute("""
        local jet = mock.units["Jet 1"]
        mock.event({ id = world.event.S_EVENT_KILL, initiator = mock.units["Tanks 1"],
                     target = jet })
        mock.event({ id = world.event.S_EVENT_DEAD, initiator = jet })
        mock.event({ id = world.event.S_EVENT_CRASH, initiator = jet })
    """)
    world.advance(300)
    world.execute("""
        mock.event({ id = world.event.S_EVENT_DEAD, initiator = mock.units["Jet 1"] })
    """)
    world.advance(5)
    first, second = picture(tmp_path).losses
    assert first.killer is None and second.killer == "Tanks 1"
    assert second.type_id == "F-16C_50"


def test_late_news_of_an_old_wreck(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("""
        wreck = setmetatable({}, { __index = mock.units["Jet 1"] })
        wreck.id_, wreck.x = mock.units["Jet 1"].id_, 0
        mock.event({ id = world.event.S_EVENT_DEAD, initiator = wreck })
    """)
    world.advance(10)
    # It still exists.
    assert "Jet 1" not in units(tmp_path)
    world.execute('mock.units["Jet 1"].id_, mock.units["Jet 1"].x = 999999, -90000')
    world.advance(31)
    world.execute("""
        mock.event({ id = world.event.S_EVENT_KILL, initiator = mock.units["Tanks 1"],
                     target = wreck })
        mock.event({ id = world.event.S_EVENT_CRASH, initiator = wreck })
    """)
    world.advance(5)
    assert len(picture(tmp_path).losses) == 1
    assert units(tmp_path)["Jet 1"].x == -90000
    world.execute("""
        mock.event({ id = world.event.S_EVENT_CRASH, initiator = mock.units["Jet 1"] })
    """)
    world.advance(5)
    first, second = picture(tmp_path).losses
    assert (first.x, second.x) == (0, -90000)
    assert first.killer is None and second.killer is None


def test_a_wreck_in_sight_does_not_give_the_next_aircraft_away(tmp_path: Path) -> None:
    world = start(tmp_path, 'mock.detected["Tanks"] = { "Jet 1" }')
    world.execute("""
        mock.event({ id = world.event.S_EVENT_DEAD, initiator = mock.units["Jet 1"] })
    """)
    world.advance(20)
    world.execute("""
        RECKONING.live.look_around = function() end
        mock.units["Jet 1"].id_ = 999999
    """)
    world.advance(6)
    assert units(tmp_path)["Jet 1"].enemy_knowledge is EnemyKnowledge.NOTHING


def test_a_wreck_with_another_id(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("""
        local tank = mock.units["Tanks 1"]
        mock.event({ id = world.event.S_EVENT_KILL, initiator = mock.units["Jet 1"],
                     target = tank })
        local wreck = setmetatable({ id_ = 999999 }, { __index = tank })
        mock.event({ id = world.event.S_EVENT_DEAD, initiator = wreck })
        mock.event({ id = world.event.S_EVENT_UNIT_LOST, initiator = tank })
    """)
    world.advance(6)
    [loss] = picture(tmp_path).losses
    assert loss.killer == "Jet 1"


def test_the_kill_can_be_told_late(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("""
        local tank = mock.units["Tanks 1"]
        mock.destroy("Tanks 1")
        mock.event({ id = world.event.S_EVENT_KILL, initiator = mock.units["Jet 1"],
                     target = tank })
    """)
    world.advance(6)
    [loss] = picture(tmp_path).losses
    assert loss.killer == "Jet 1" and loss.killer_side is Player.BLUE
    assert "Tanks 1" not in units(tmp_path)


def test_a_unit_that_is_lost_at_once(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("""
        coalition.addGroup(0, 2, { name = "New", x = 5, y = 6, units = {
            { name = "New 1", type = "T-55", x = 5, y = 6, heading = 0, skill = "High" },
        } })
        mock.destroy("New 1")
    """)
    world.advance(6)
    [loss] = picture(tmp_path).losses
    assert (loss.type_id, loss.kind, loss.x) == ("T-55", LiveUnitKind.VEHICLE, 5)


def test_bunkers_count_as_vehicles(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("""
        coalition.addGroup(0, 2, { name = "New", x = 5, y = 6, units = {
            { name = "New 1", type = "Bunker", x = 5, y = 6, heading = 0, skill = "High" },
        } })
        mock.units["New 1"].getCategoryEx = function() return 4 end
        mock.destroy("New 1")
    """)
    world.advance(6)
    assert [x.kind for x in picture(tmp_path).losses] == [LiveUnitKind.VEHICLE]


def test_one_bad_unit_does_not_hide_the_others(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("""
        mock.units["Jet 1"].getVelocity = function() error("No velocity") end
        mock.units["Jet 2"].x = 4000
    """)
    world.advance(60)
    found = units(tmp_path)
    assert found["Jet 2"].x == 4000 and "Jet 1" not in found
    assert world.eval('RECKONING.modules["live"].errors') == 0


def test_the_end_is_written(tmp_path: Path) -> None:
    world = start(tmp_path)
    world.execute("mock.event({ id = world.event.S_EVENT_MISSION_END })")
    assert picture(tmp_path).ended


def test_it_can_be_switched_off(tmp_path: Path) -> None:
    start(tmp_path, "dcsRetribution.plugins.reckoning.liveData = false")
    assert not (tmp_path / "live.json").exists()
