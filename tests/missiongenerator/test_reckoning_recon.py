"""Runs the reconnaissance scripts with the real, unmodified MOOSE."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from .dcsworld import DcsWorld

#: A blue jet and a blue helicopter, and red sites north (x) of them.
DATA = """
dcsRetribution = {
    plugins = { reckoning = {} },
    Reckoning = {
        radio = { [1] = { frequency = 252, modulation = 0 },
                  [2] = { frequency = 251, modulation = 0 } },
        bases = {
            home = { name = "Kutaisi", side = 2, x = 0, y = 0 },
            theirs = { name = "Sochi", side = 1, x = 50000, y = 3000 },
        },
        flights = {
            ["Jet"] = {
                side = 2, task = "Recon", players = false,
                recon = { range = 9260, points = { { x = 50000, y = 0 } } },
            },
            ["Scout"] = { side = 2, task = "CAS", players = true },
            ["Drone"] = { side = 2, task = "BAI", players = false, drone = true },
            ["Eagle"] = { side = 2, task = "BARCAP", players = false },
        },
        sites = {
            sam = { name = "RAMROD", side = 1, kind = "air defenses", base = "theirs",
                    x = 50000, y = 1000, groups = { "SAM" }, statics = {} },
            depot = { name = "BANDIT", side = 1, kind = "buildings", base = "theirs",
                      x = 52000, y = 0, groups = {}, statics = { "Depot 1", "Depot 2" } },
            far = { name = "DISTANT", side = 1, kind = "ground forces", base = "theirs",
                    x = 90000, y = 0, groups = { "Tanks" }, statics = {} },
            ours = { name = "OURS", side = 2, kind = "air defenses", base = "home",
                     x = 50000, y = 0, groups = {}, statics = {} },
        },
        intel = {
            [1] = {},
            [2] = { sam = { level = "suspected", x = 51000, y = 0, radius = 9000, age = 0 } },
        },
    },
}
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
group(2, 1, "Scout", "UH-1H", 0, 500, 1, 100)
group(2, 0, "Drone", "MQ-9 Reaper", 0, 900, 1, 5000)
group(2, 0, "Eagle", "F-15C", 0, 1500, 1, 5000)
group(0, 2, "SAM", "Kub 1S91 str", 50000, 1000, 3)
group(0, 2, "Tanks", "T-90", 90000, 0, 3)
for i = 1, 2 do
    coalition.addStaticObject(0, { name = "Depot " .. i, type = "Warehouse", x = 52000, y = i * 50 })
end
mock.add_airbase("Kutaisi", 25, 0, 0, 2, 2)
mock.add_airbase("Sochi", 18, 50000, 3000, 1, 0)
function move(name, x, y, fields)
    local unit = mock.units[name]
    unit.x, unit.y = x, y
    for key, value in pairs(fields or {}) do unit[key] = value end
end
function land_at_home(name)
    move(name, 100, 0, { alt = 0, on_ground = true, speed = 0 })
    mock.event({ id = world.event.S_EVENT_LAND, initiator = mock.units[name] })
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


def reports(world: DcsWorld, folder: Path) -> dict[str, tuple[str, str]]:
    """The level and source for each site that was reported last."""
    world.execute("mock.event({ id = world.event.S_EVENT_MISSION_END })")
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    intel = state["reckoning"]["intel"]
    if not intel:
        # An empty table could be either in Lua.
        return {}
    assert all(i["side"] == 2 for i in intel)
    return {i["site"]: (i["level"], i["source"]) for i in intel}


def messages(world: DcsWorld) -> str:
    return "\n".join(str(m.text) for m in world.eval("mock.messages").values())


def commands(world: DcsWorld, text: str) -> list[Any]:
    found = world.eval("mock.commands").items()
    return [f for name, f in found if text in str(name) and f]


PHOTO = ("assessed", "PHOTO")


def test_flights_without_players_photograph_what_they_pass(folder: Path) -> None:
    world = start(folder)
    world.execute('move("Jet 1", 47000, 0)')
    world.advance(6)
    world.execute('land_at_home("Jet 1")')
    assert "3 places photographed" in messages(world)
    assert world.errors == []
    assert reports(world, folder) == {"sam": PHOTO, "depot": PHOTO, "theirs": PHOTO}


def test_camera_is_off_away_from_the_target(folder: Path) -> None:
    world = start(folder)
    # Right over a site, but nowhere near where they were sent.
    world.execute('move("Jet 1", 90000, 0)')
    world.advance(6)
    assert reports(world, folder) == {}


def test_terrain_hides_a_site(folder: Path) -> None:
    world = start(folder, "mock.hidden = function(_, to) return to.x == 52000 end")
    world.execute('move("Jet 1", 47000, 0)')
    world.advance(6)
    assert "depot" not in reports(world, folder)


def test_pictures_on_the_way_home_count(folder: Path) -> None:
    world = start(folder)
    world.execute('move("Jet 1", 47000, 0)')
    world.advance(6)
    assert reports(world, folder)["sam"] == PHOTO


def test_film_is_lost_with_the_aircraft(folder: Path) -> None:
    world = start(folder)
    world.execute('move("Jet 1", 47000, 0)')
    world.advance(6)
    world.execute('mock.destroy("Jet 1")')
    assert reports(world, folder) == {}


def test_film_that_is_home_is_safe(folder: Path) -> None:
    world = start(folder)
    world.execute('move("Jet 1", 47000, 0)')
    world.advance(6)
    world.execute('land_at_home("Jet 1")')
    world.execute('mock.destroy("Jet 1")')
    assert reports(world, folder)["sam"] == PHOTO


def test_damage_after_the_picture_is_not_known(folder: Path) -> None:
    world = start(folder)
    world.execute('move("Jet 1", 47000, 0)')
    world.advance(6)
    world.execute('move("Jet 1", 0, 0)')
    world.advance(6)
    world.execute('mock.destroy("SAM 1")')
    found = reports(world, folder)
    assert found["sam"] == ("identified", "PHOTO")
    assert found["depot"] == PHOTO


def test_later_picture_shows_the_damage(folder: Path) -> None:
    world = start(folder)
    world.execute('move("Jet 1", 47000, 0)')
    world.advance(6)
    world.execute('mock.destroy("SAM 1")')
    world.advance(6)
    assert reports(world, folder)["sam"] == PHOTO


# A player works the camera of TARS.

PLAYER = """
dcsRetribution.Reckoning.flights["Jet"].players = true
mock.units["Jet 1"].player_name = "Viper"
"""


def press(world: DcsWorld, text: str) -> None:
    (command,) = commands(world, text)
    command()


def fly_over(world: DcsWorld) -> None:
    # The camera of the F-14 looks 40 degrees below the horizon.
    world.execute('move("Jet 1", 50000 - 3000 / math.tan(math.rad(40)), 1000)')


def test_player_films_the_target(folder: Path) -> None:
    world = start(folder, PLAYER)
    world.advance(6)
    fly_over(world)
    world.advance(20)
    # Nothing happens until the pilot starts the film.
    assert world.eval('RECKONING.recon.film["Jet 1"]') is None
    press(world, "Start filming")
    world.advance(20)
    assert world.eval('RECKONING.recon.film["Jet 1"].pictures["sam"]') == 3
    press(world, "Stop filming")
    world.execute('land_at_home("Jet 1")')
    world.advance(40)
    # Of the F10 map, by TARS.
    assert world.eval('RECKONING.recon.tars.marks.blue["SAM 1"]') is not None
    assert "Reconnaissance film is in" in messages(world)
    assert world.errors == []
    assert reports(world, folder)["sam"] == PHOTO


def test_forgetting_to_stop_the_film_is_fine(folder: Path) -> None:
    world = start(folder, PLAYER)
    world.advance(6)
    fly_over(world)
    press(world, "Start filming")
    world.advance(20)
    world.execute('land_at_home("Jet 1")')
    world.advance(6)
    assert reports(world, folder)["sam"] == PHOTO


def test_player_has_to_bring_the_film_home(folder: Path) -> None:
    world = start(folder, PLAYER)
    world.advance(6)
    fly_over(world)
    press(world, "Start filming")
    world.advance(20)
    # In a field.
    world.execute('move("Jet 1", 30000, 0, { on_ground = true, alt = 0 })')
    world.advance(30)
    assert reports(world, folder) == {}


def test_banked_camera_sees_nothing(folder: Path) -> None:
    world = start(folder, PLAYER)
    world.execute("""
        local steady = Unit.getPosition
        function Unit:getPosition()
            local position = steady(self)
            local s = math.sin(math.rad(60))
            position.y = { x = 0, y = 0.5, z = s }
            position.z = { x = 0, y = -s, z = 0.5 }
            return position
        end
        """)
    world.advance(6)
    fly_over(world)
    press(world, "Start filming")
    world.advance(20)
    assert world.eval('RECKONING.recon.film["Jet 1"]') is None


@pytest.mark.parametrize("stays, kept", [(True, True), (False, False)])
def test_only_the_pilot_takes_the_film_along(
    folder: Path, stays: bool, kept: bool
) -> None:
    world = start(folder, PLAYER)
    world.advance(6)
    fly_over(world)
    press(world, "Start filming")
    world.advance(20)
    if not stays:
        world.execute('mock.units["Jet 1"].player_name = nil')
    world.execute("""
        mock.event({ id = world.event.S_EVENT_PLAYER_LEAVE_UNIT,
                     initiator = mock.units["Jet 1"] })
        """)
    world.advance(6)
    assert (world.eval('RECKONING.recon.film["Jet 1"]') is not None) == kept
    # It has to come home, though.
    assert reports(world, folder) == {}


CREW_LEAVES = """
    mock.event({ id = world.event.S_EVENT_PLAYER_LEAVE_UNIT,
                 initiator = mock.units["Jet 1"] })
"""


def test_crew_member_leaves_after_the_landing(folder: Path) -> None:
    world = start(folder, PLAYER)
    world.advance(6)
    fly_over(world)
    press(world, "Start filming")
    world.advance(20)
    world.execute('land_at_home("Jet 1")')
    world.execute(CREW_LEAVES)
    world.advance(6)
    assert reports(world, folder)["sam"] == PHOTO


@pytest.mark.parametrize("cameras", ["", "Automatic"])
def test_a_new_aircraft_has_no_film(folder: Path, cameras: str) -> None:
    option = f'dcsRetribution.plugins.reckoning.cameras = "{cameras}"'
    world = start(folder, PLAYER + (option if cameras else ""))
    world.advance(6)
    fly_over(world)
    if not cameras:
        press(world, "Start filming")
    world.advance(20)
    assert world.eval('RECKONING.recon.film["Jet 1"]') is not None
    world.execute(CREW_LEAVES)
    # The same slot again, before anybody looked.
    world.execute("""
        local old = mock.units["Jet 1"]
        old.id_ = old.id_ + 5000
        land_at_home("Jet 1")
        """)
    world.advance(6)
    assert reports(world, folder) == {}


def test_flight_that_is_taken_off_the_map_at_home(folder: Path) -> None:
    world = start(folder)
    world.execute('move("Jet 1", 47000, 0)')
    world.advance(6)
    world.execute('Group.getByName("Jet"):destroy()')
    world.advance(20)
    assert reports(world, folder)["sam"] == PHOTO


@pytest.mark.parametrize("begin", [0, 2, 4])
def test_no_gaps_between_pictures(folder: Path, begin: int) -> None:
    before = PLAYER + 'mock.units["Jet 1"].type_name = "F-16C_50"'
    world = start(folder, before)
    world.advance(6)
    world.execute('move("Jet 1", 30000, -7000, { alt = 6100, speed = 230 })')
    world.advance(begin)
    press(world, "Start filming")
    for _ in range(170):
        world.execute('move("Jet 1", mock.units["Jet 1"].x + 230, -7000)')
        world.advance(1)
    assert world.eval('RECKONING.recon.film["Jet 1"].pictures["sam"]') == 3


def test_low_helicopter_films_what_it_passes(folder: Path) -> None:
    before = """
        local flight = dcsRetribution.Reckoning.flights["Scout"]
        flight.task = "Recon"
        flight.recon = { range = 5556, points = { { x = 47000, y = 1000 } } }
        mock.units["Scout 1"].player_name = "Goose"
        mock.units["Scout 1"].type_name = "OH-6A"
        mock.units["Scout 1"].alt = 61
    """
    world = start(folder, before)
    world.advance(6)
    world.execute('move("Scout 1", 47000, 1000)')
    press(world, "Start filming")
    world.advance(10)
    assert world.eval('RECKONING.recon.film["Scout 1"].pictures["sam"]') == 3


def test_player_can_fly_twice(folder: Path) -> None:
    world = start(folder, PLAYER)
    takeoff = 'mock.event({ id = world.event.S_EVENT_TAKEOFF, initiator = mock.units["Jet 1"] })'
    for expected in (1, 2):
        world.advance(6)
        fly_over(world)
        press(world, "Start filming")
        world.advance(20)
        press(world, "Stop filming")
        world.execute('land_at_home("Jet 1")')
        world.advance(60)
        assert messages(world).count("Reconnaissance film is in") == expected
        world.execute('move("Jet 1", 0, 0, { on_ground = false, alt = 3000 })')
        world.execute(takeoff)
    assert world.errors == []


def test_automatic_cameras_for_players(folder: Path) -> None:
    world = start(
        folder, PLAYER + 'dcsRetribution.plugins.reckoning.cameras = "Automatic"'
    )
    world.execute('move("Jet 1", 47000, 0)')
    world.advance(6)
    assert commands(world, "Start filming") == []
    world.execute('land_at_home("Jet 1")')
    world.advance(6)
    assert reports(world, folder)["sam"] == PHOTO


# Live intelligence.


def test_contacts_are_called_marked_and_reported(folder: Path) -> None:
    world = start(
        folder,
        """
        mock.detected["Eagle"] = { "SAM 1", "SAM 2" }
        marks = {}
        trigger.action.markToCoalition = function(_, text, point, side)
            marks[#marks + 1] = text
        end
        """,
    )
    world.advance(150)
    text = messages(world)
    call = "New contact from a pilot: RAMROD (air defenses), bullseye 355 for 27."
    assert text.count(call) == 1
    assert world.eval("#marks") == 1
    (picture,) = commands(world, "2/Reckoning/Intelligence/What was found")
    picture()
    assert "RAMROD (air defenses): located" in messages(world)
    assert world.errors == []
    assert reports(world, folder) == {"sam": ("located", "PILOT")}


def test_drones_recognize_what_they_see(folder: Path) -> None:
    world = start(folder, 'mock.detected["Drone"] = { "Tanks 1" }')
    world.advance(100)
    assert reports(world, folder) == {"far": ("identified", "DRONE")}


def test_a_better_look_counts(folder: Path) -> None:
    world = start(folder, 'mock.detected["Eagle"] = { "SAM 1" }')
    world.advance(100)
    world.execute('mock.detected["Drone"] = { "SAM 1" }')
    world.advance(100)
    assert reports(world, folder) == {"sam": ("identified", "DRONE")}


def test_what_is_known_is_not_called_again(folder: Path) -> None:
    world = start(
        folder,
        """
        dcsRetribution.Reckoning.intel[2].sam.level = "identified"
        mock.detected["Eagle"] = { "SAM 1" }
        """,
    )
    world.advance(150)
    assert "New contact" not in messages(world)
    # But the campaign hears that it's still there.
    assert reports(world, folder) == {"sam": ("located", "PILOT")}


def test_no_live_intel_without_fog(folder: Path) -> None:
    world = start(
        folder,
        """
        dcsRetribution.Reckoning.intel = nil
        mock.detected["Eagle"] = { "SAM 1" }
        mock.units["Scout 1"].player_name = "Goose"
        """,
    )
    world.advance(100)
    assert world.eval("RECKONING.modules.intel.state") == "off"
    assert world.eval("RECKONING.modules.spotting.state") == "off"
    assert "New contact" not in messages(world)
    assert world.errors == []


# What players see.


def test_player_reports_what_is_in_sight(folder: Path) -> None:
    world = start(folder, 'mock.units["Scout 1"].player_name = "Goose"')
    world.advance(10)
    report = "Report what I see"
    press(world, report)
    assert "Nothing of interest" in messages(world)
    world.execute('move("Scout 1", 44000, 0)')
    press(world, report)
    assert world.errors == []
    text = messages(world)
    assert "RAMROD (air defenses), 3 NM" in text
    # In the row behind it.
    assert "BANDIT (buildings), 4 NM" in text
    assert "DISTANT" not in text
    assert "OURS" not in text
    world.execute('move("Scout 1", 46000, 0)')
    press(world, report)
    assert reports(world, folder) == {
        "sam": ("identified", "PILOT"),
        "depot": ("located", "PILOT"),
    }


def test_hidden_sites_cannot_be_reported(folder: Path) -> None:
    world = start(
        folder,
        """
        mock.units["Scout 1"].player_name = "Goose"
        mock.hidden = function() return true end
        """,
    )
    world.execute('move("Scout 1", 49000, 0)')
    world.advance(10)
    press(world, "Report what I see")
    assert reports(world, folder) == {}


def test_scout_helicopters_report_what_their_sight_shows(folder: Path) -> None:
    world = start(
        folder,
        """
        mock.units["Scout 1"].player_name = "Goose"
        mock.units["Scout 1"].type_name = "OH58D"
        """,
    )
    world.advance(40)
    recce = "RECKONING.modules.spotting.scouts"
    world.execute(f"""
        local targets = {{}}
        for i = 1, 12 do targets[i] = {{}} end
        targets[3] = {{ UNIT:FindByName("SAM 1") }}
        for _, scouts in ipairs({recce}) do
            if scouts.Coalition == 2 then
                scouts:TargetDetected(targets, _DATABASE:AddClient("Scout 1"), "Goose")
            end
        end
        """)
    assert world.errors == []
    assert reports(world, folder) == {"sam": ("identified", "PILOT")}
