"""Runs the airfield and carrier scripts with the real, unmodified MOOSE."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from .dcsworld import DcsWorld
from .test_reckoning_framework import start

WEATHER = """
    env.mission.weather = {
        atmosphere_type = 0, visibility = { distance = 80000 }, groundTurbulence = 0,
        clouds = { base = 2000, density = 3, thickness = 200, iprecptns = 0 },
        qnh = 760, season = { temperature = 15 }, enable_fog = false,
        wind = { atGround = { speed = 4, dir = 90 } },
    }
"""

FIELD = WEATHER + """
    mock.country_side[1] = 1
    mock.add_airbase("Kutaisi", 25, 0, 0, 2, 2)
    mock.add_airbase("Senaki-Kolkhi", 23, 50000, 0, 1, 1)
    dcsRetribution.Reckoning.airfields = { {
        base = "base-1", name = "Kutaisi", airbase = "Kutaisi", side = 2, x = 0, y = 0,
        atis = { frequency = 119.5, modulation = 0 },
        tower = { frequency = 263, modulation = 0 }, tacan = 44,
        ils = { { frequency = 109.75, runway = "08" } },
    } }
    function make_jet(name, side, x, y, alt)
        coalition.addGroup(side, 0, { name = name, x = x, y = y, task = "CAP",
            route = { points = { { x = x, y = y, alt = alt, speed = 0,
                type = "TakeOffParking", action = "From Parking Area",
                task = { id = "ComboTask", params = { tasks = {} } } } } },
            units = { { name = name .. " 1", type = "F-15C", x = x, y = y, alt = alt,
                heading = 0, skill = "High" } } })
    end
    make_jet("Eagle", 2, 1000, 900, 0)
    make_jet("Bandit", 1, 200, 900, 0)
    eagle, bandit = mock.units["Eagle 1"], mock.units["Bandit 1"]
    eagle.on_ground, eagle.player_name = true, "Goose"
    bandit.on_ground, bandit.player_name = true, "Ivan"
"""


def control(kind: str) -> str:
    return f'dcsRetribution.plugins.reckoning.airfieldControl = "{kind}"\n'


def begin(tmp_path: Path, before: str) -> DcsWorld:
    world = start(tmp_path, before)
    # MOOSE knows these from the mission file, which there isn't here.
    world.execute("""
        for name, unit in pairs(mock.units) do
            if unit.player_name then _DATABASE:AddClient(name) end
        end
        if carrier then
            _DATABASE.Templates.Groups["CVN"] = { Template = carrier }
        end
        """)
    world.advance(10)
    return world


def press(world: DcsWorld, text: str) -> str:
    """Selects a menu entry and returns what is on the screen."""
    (command,) = [f for n, f in world.eval("mock.commands").items() if text in str(n)]
    command()
    return messages(world)[-1]


def problems(world: DcsWorld) -> list[str]:
    """MOOSE only logs an error in one of its state machines, and carries on."""
    return world.errors + world.lines_with("Error in FSM handler")


def messages(world: DcsWorld) -> list[str]:
    return [str(m.text) for m in world.eval("mock.messages").values()]


def test_players_can_read_the_weather(tmp_path: Path) -> None:
    world = begin(tmp_path, FIELD)
    text = press(world, "Kutaisi")
    assert "Kutaisi" in text and "ATIS 119.500 MHz, tower 263.000 MHz" in text
    assert "44" in text and ";" not in text
    assert problems(world) == []


def test_a_lost_airfield_has_no_information(tmp_path: Path) -> None:
    world = begin(tmp_path, FIELD)
    world.execute("mock.airbases[1].side = 1")
    assert "no longer ours" in press(world, "Kutaisi")
    assert problems(world) == []


def test_nothing_to_do(tmp_path: Path) -> None:
    world = begin(tmp_path, FIELD + "dcsRetribution.plugins.reckoning.atis = false")
    assert world.eval("RECKONING.modules.airfields.state") == "off"


def test_players_who_taxi_too_fast_are_told(tmp_path: Path) -> None:
    world = begin(tmp_path, FIELD + control("Taxi speed warnings"))
    world.execute("eagle.speed = 10")
    world.advance(20)
    assert not [m for m in messages(world) if "too fast" in m]
    world.execute("eagle.speed, bandit.speed = 25, 25")
    world.advance(20)
    # Once, and not to the enemy.
    assert len([m for m in messages(world) if "too fast" in m]) == 1
    assert world.eval("eagle:isExist()")
    world.advance(20)
    assert len([m for m in messages(world) if "too fast" in m]) == 2
    assert problems(world) == []


def test_the_tower_only_handles_players(tmp_path: Path) -> None:
    tower = "Tower (taxi, take-off and landing clearance)"
    world = begin(
        tmp_path,
        FIELD + control(tower) + """
        jet("Tanker", 2, -300, 900, 0)
        mock.units["Tanker 1"].on_ground = true
        """.replace("jet(", "make_jet(") + "",
    )
    assert problems(world) == []
    world.advance(60)
    names = world.eval("""(function()
        local names = {}
        for _, flight in ipairs(RECKONING.airfields.fields[1].control.flights) do
            names[#names + 1] = flight.groupname
        end
        return table.concat(names, ",")
    end)()""")
    assert names == "Eagle"
    assert problems(world) == []


TOWERS = FIELD + control("Tower (taxi, take-off and landing clearance)") + """
    table.insert(dcsRetribution.Reckoning.airfields, {
        base = "base-2", name = "Senaki", airbase = "Senaki-Kolkhi", side = 1,
        x = 50000, y = 0, atis = { frequency = 120.5, modulation = 0 },
        tower = { frequency = 264, modulation = 0 },
    })
"""


def tower_menus(world: DcsWorld, group: str) -> set[str]:
    """The airfields in the menu that MOOSE makes for a player."""
    world.execute(f"_DATABASE:GetOpsGroup('{group}'):_UpdateMenu()")
    root = world.eval(f"_DATABASE:GetOpsGroup('{group}').menu.atc.root")
    return {str(name) for name in root.Menus.keys()} - {"Help"}


def test_nobody_sees_the_towers_of_the_enemy(tmp_path: Path) -> None:
    world = begin(tmp_path, TOWERS)
    world.advance(30)
    assert tower_menus(world, "Eagle") == {"Kutaisi"}
    assert tower_menus(world, "Bandit") == {"Senaki-Kolkhi"}
    assert problems(world) == []


def test_a_captured_airfield_closes_its_tower(tmp_path: Path) -> None:
    world = begin(tmp_path, TOWERS)
    world.advance(30)
    field = "RECKONING.airfields.fields[1]"
    assert world.eval(f"{field}.atis_service._ShouldTransmit()")
    world.execute("mock.airbases[1].side = 1")
    world.advance(60)
    assert world.eval(f"{field}.closed and {field}.control:Is('Stopped')")
    assert not world.eval(f"{field}.atis_service._ShouldTransmit()")
    assert tower_menus(world, "Eagle") == set()
    # Nor does it say anything any more.
    before = len(messages(world))
    world.execute(f"""
        local flight = _DATABASE:GetOpsGroup("Eagle")
        {field}.control:TransmissionTower("Cleared to land", flight)
        updates = 0
        local check = {field}.control._CheckQueues
        {field}.control._CheckQueues = function(...)
            updates = updates + 1
            return check(...)
        end
        """)
    world.advance(120)
    assert world.eval("updates") == 0
    assert not [m for m in messages(world)[before:] if "Cleared" in m]
    assert not world.eval("RECKONING.airfields.fields[2].closed")
    assert problems(world) == []


def test_a_player_in_the_holding_pattern_can_divert(tmp_path: Path) -> None:
    batumi = """
        mock.add_airbase("Batumi", 22, -40000, 0, 2, 2)
        table.insert(dcsRetribution.Reckoning.airfields, {
            base = "base-3", name = "Batumi", airbase = "Batumi", side = 2,
            x = -40000, y = 0, atis = { frequency = 121.5, modulation = 0 },
            tower = { frequency = 265, modulation = 0 },
        })
        """
    world = begin(tmp_path, TOWERS + batumi)
    world.execute("""
        eagle.on_ground, eagle.alt, eagle.speed, eagle.x = false, 3000, 150, 20000
        mock.event({ id = world.event.S_EVENT_TAKEOFF, initiator = eagle,
            place = mock.airbases[1] })
        """)
    world.advance(60)
    world.execute("""
        flight = _DATABASE:GetOpsGroup("Eagle")
        tower = RECKONING.airfields.fields[1].control
        tower:_PlayerRequestInbound("Eagle")
        """)
    world.advance(60)
    assert world.eval("flight:IsInbound() and flight.flightcontrol == tower")
    world.execute("mock.airbases[1].side = 1")
    world.advance(60)
    assert world.eval("flight:IsAirborne() and flight.stack == nil")
    assert world.eval("#tower.flights") == 0
    assert any("no longer ours" in m for m in messages(world))
    assert "Batumi" in tower_menus(world, "Eagle")
    # The other tower takes him.
    world.execute("""
        other = _DATABASE:GetFlightControl("Batumi")
        eagle.x = -30000
        other:_PlayerRequestInbound("Eagle")
        """)
    world.advance(60)
    assert world.eval("flight:IsInbound() and flight.flightcontrol == other")
    assert problems(world) == []


def test_wingmen_are_not_traffic(tmp_path: Path) -> None:
    world = begin(tmp_path, TOWERS)
    world.execute("""
        descends = function() return { x = 0, y = -5, z = 0 } end
        for name, unit in pairs({ ["Eagle 1"] = eagle }) do
            unit.on_ground, unit.alt, unit.getVelocity = false, 300, descends
        end
        coalition.addGroup(2, 0, { name = "Pair", x = 2000, y = 0, units = {
            { name = "Pair 1", type = "F-15C", x = 2000, y = 0, alt = 300,
              heading = 0, skill = "High" },
            { name = "Pair 2", type = "F-15C", x = 2100, y = 0, alt = 300,
              heading = 0, skill = "High" } } })
        for _, name in ipairs({ "Pair 1", "Pair 2" }) do
            mock.units[name].getVelocity = descends
        end
        """)
    landing = "RECKONING.airfields:traffic(RECKONING.airfields.fields[1]).landing"
    world.advance(20)
    assert world.eval(landing) == 1
    world.execute('mock.units["Pair 1"].player_name = "Iceman"')
    world.advance(20)
    assert world.eval(landing) == 0


CARRIER = """
    carrier = { name = "CVN", groupId = 31, x = 0, y = 0,
        route = { points = { { x = 0, y = 0, speed = 12, type = "Turning Point",
            action = "Turning Point", task = { id = "ComboTask", params = { tasks = {
                { id = "WrappedAction", params = { action = { id = "ActivateBeacon",
                    params = { channel = 74 } } } },
                { id = "WrappedAction", params = { action = { id = "SetFrequency",
                    params = {} } } } } } } } } },
        units = { { name = "CVN 1", unitId = 3101, type = "CVN_71", x = 0, y = 0,
            heading = 0, skill = "High" } } }
    coalition.addGroup(2, 3, carrier)
    dcsRetribution.Reckoning.carriers = { {
        name = "CVN-71", base = "base-1", side = 2, group = "CVN", unit = "CVN 1",
        frequency = 305, modulation = 0, tacan = "74X TRO",
        start = { x = 0, y = 0 }, finish = { x = 80000, y = 0 }, course = 0, speed = 13,
        windows = { { from = 3000, to = 3600 } },
    } }
    coalition.addGroup(2, 0, { name = "Hornet", x = 0, y = 90000, units = { {
        name = "Hornet 1", type = "FA-18C_hornet", x = 0, y = 90000, alt = 6000,
        heading = 0, skill = "High" } } })
    hornet, ship = mock.units["Hornet 1"], mock.units["CVN 1"]
    hornet.player_name = "Maverick"
    function goal()
        local task = mock.groups["CVN"].current_task
        local points = task and task.params.route.points
        return points and points[#points].x or -1
    end
"""


def order(world: DcsWorld) -> Any:
    return world.eval("RECKONING.carriers.ships[1].order")


def test_a_carrier_goes_back_until_it_is_needed(tmp_path: Path) -> None:
    world = begin(tmp_path, CARRIER)
    world.execute("ship.x = 20000")
    world.advance(30)
    assert order(world) == "back" and world.eval("goal()") == 0
    # Its beacons are switched on again, but nothing else is.
    ids = [c.id for c in world.eval('mock.groups["CVN"].commands').values()]
    assert ids == ["ActivateBeacon"]
    world.execute("ship.x = 1000")
    world.advance(30)
    assert order(world) == "box"
    # It has turned by the time that the planned launch begins.
    world.advance(2530)
    assert order(world) == "wind" and world.eval("goal()") == 80000
    assert problems(world) == []


def test_a_short_lane_is_kept_for_the_next_launch(tmp_path: Path) -> None:
    short = """
        local lane = dcsRetribution.Reckoning.carriers[1]
        lane.finish.x, lane.windows = 20000, { { from = 1200, to = 1800 } }
    """
    world = begin(tmp_path, CARRIER + short)
    # A long lane would let it idle here.
    world.execute("ship.x = 5500")
    world.advance(30)
    assert order(world) == "back"
    world.execute("ship.x = 1000")
    for time in range(40, 1761, 20):
        world.advance(20)
        world.execute(f"""
            local speeds = {{ wind = 13, back = -10, box = 6 }}
            ship.x = ship.x + 20 * speeds[RECKONING.carriers.ships[1].order]
            """)
        if time >= 1200 - 400:
            assert order(world) == "wind", time
    assert problems(world) == []


@pytest.mark.parametrize(
    "length,begin_at,end_at",
    [(10000, 1200, 1860), (20000, 1200, 3000), (10000, 90, 7281)],
)
def test_a_lane_lasts_until_the_deck_is_free(
    tmp_path: Path, length: int, begin_at: int, end_at: int
) -> None:
    short = f"""
        local lane = dcsRetribution.Reckoning.carriers[1]
        lane.finish.x = {length}
        lane.windows = {{ {{ from = {begin_at}, to = {end_at} }} }}
    """
    world = begin(tmp_path, CARRIER + short)
    for time in range(40, end_at - 40, 20):
        world.advance(20)
        world.execute("""
            local lane = RECKONING.carriers.ships[1]
            local speeds = { wind = lane.steaming, back = -10, box = 6 }
            -- It stops where its route ends.
            ship.x = math.min(ship.x + 20 * speeds[lane.order], lane.finish.x)
            """)
        if time >= begin_at - 380:
            assert order(world) == "wind", time
    assert world.eval("RECKONING.carriers.ships[1].steaming") >= 5
    assert problems(world) == []


def test_a_carrier_that_waits_is_not_steered(tmp_path: Path) -> None:
    short = """
        local lane = dcsRetribution.Reckoning.carriers[1]
        lane.finish.x, lane.windows = 10000, { { from = 0, to = 300 } }
    """
    world = begin(tmp_path, CARRIER + short)
    world.execute("ship.x = 10000 hornet.y, hornet.x, hornet.alt = 5000, 10000, 500")
    world.advance(200)
    world.execute('mock.groups["CVN"].current_task = nil')
    world.advance(300)
    assert order(world) == "wind"
    assert world.eval("goal()") == -1
    assert problems(world) == []


def test_a_carrier_turns_for_players(tmp_path: Path) -> None:
    world = begin(tmp_path, CARRIER)
    world.execute("ship.x = 20000")
    world.advance(30)
    press(world, "turn into the wind")
    assert order(world) == "wind"
    assert "BRC" in press(world, "status")
    world.advance(1900)
    assert order(world) == "back"
    world.execute("hornet.y, hornet.x, hornet.alt = 5000, 20000, 500")
    world.advance(30)
    assert order(world) == "wind"
    # Not a moment after the last one has landed or left, either.
    world.execute("hornet.y = 90000")
    world.advance(200)
    assert order(world) == "wind"
    world.advance(200)
    assert order(world) == "back"
    assert problems(world) == []


def test_no_sea_room_left(tmp_path: Path) -> None:
    world = begin(tmp_path, CARRIER)
    world.execute("ship.x = 79500")
    world.advance(30)
    press(world, "turn into the wind")
    assert order(world) == "back"
    assert any("sea room" in m for m in messages(world))
    # It doesn't turn around again after the first mile.
    world.execute("ship.x = 70000")
    world.advance(30)
    assert order(world) == "back"
    # With somebody in the pattern, it stays as it is.
    world.execute("hornet.y, hornet.x, hornet.alt = 5000, 70000, 500")
    world.advance(30)
    assert order(world) == "wind"
    world.execute("ship.x = 79500 hornet.x = 79500")
    world.advance(30)
    assert order(world) == "wind"
    assert problems(world) == []


def test_a_sunk_carrier_is_left_alone(tmp_path: Path) -> None:
    world = begin(tmp_path, CARRIER)
    world.execute('mock.destroy("CVN 1")')
    world.advance(60)
    assert "has been sunk" in press(world, "status")
    assert problems(world) == []


def test_airboss_keeps_its_carriers(tmp_path: Path) -> None:
    taken = 'dcsRetribution.Reckoning.owners["CVN"] = "airboss"'
    world = begin(tmp_path, CARRIER + taken)
    assert world.eval("#RECKONING.carriers.ships") == 0
