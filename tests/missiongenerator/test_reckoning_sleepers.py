"""Ground groups that sleep while nothing is near, with MOOSE's TIRESIAS."""

from __future__ import annotations

from pathlib import Path

import pytest

from .dcsworld import DcsWorld
from .test_reckoning_framework import start

MILE = 1852

GROUPS = """
dcsRetribution.plugins.reckoning.sleepers =
    "Wake up 25 NM from aircraft and 10 NM from helicopters"
mock.country_side[1] = 1
mock.type_attributes = {
    ["Kub 1S91 str"] = { ["Ground Units"] = true, ["SAM related"] = true, SAM = true },
    ["ZU-23 Emplacement"] = { ["Ground Units"] = true, AAA = true },
}
function put(name, id, side, category, kind, x, y)
    local group = make_group(name, id, name .. " 1")
    group.units[1].type, group.units[1].x, group.units[1].y = kind, x, y
    group.units[1].alt = category < 2 and 3000 or 0
    coalition.addGroup(side, category, group)
end
put("Tanks", 1, 1, 2, "T-90", 0, 0)
put("Guns", 2, 1, 2, "ZU-23 Emplacement", 1000, 0)
put("SAM", 3, 1, 2, "Kub 1S91 str", 2000, 0)
put("Other tanks", 4, 1, 2, "T-90", 3000, 0)
put("Artillery", 5, 1, 2, "T-90", 4000, 0)
dcsRetribution.Reckoning.owners = { Artillery = "artillery" }
dcsRetribution.Reckoning.sleepers = {
    { group = "Tanks", guns = false }, { group = "Guns", guns = true },
    { group = "Artillery", guns = false }, { group = "Culled", guns = false },
}
function invisible(name)
    local answer = false
    for _, command in ipairs(Group.getByName(name).commands) do
        if command.id == "SetInvisible" then answer = command.params.value end
    end
    return answer
end
function asleep(name)
    return Group.getByName(name).ai_on == false and invisible(name)
end
function touched(name)
    local group = Group.getByName(name)
    return group.ai_on ~= nil or group.emitting ~= nil or #group.commands > 0
        or next(group.options) ~= nil
end
function move(name, x, y)
    local unit = Group.getByName(name):getUnit(1)
    unit.x, unit.y = x, y
end
"""


def problems(world: DcsWorld) -> list[str]:
    return world.errors + world.lines_with("Error in FSM handler")


@pytest.fixture
def world(tmp_path: Path) -> DcsWorld:
    world = start(tmp_path, GROUPS)
    world.advance(30)
    return world


def asleep(world: DcsWorld, name: str) -> bool:
    return bool(world.eval("asleep")(name))


def test_only_listed_groups_are_touched(world: DcsWorld) -> None:
    assert asleep(world, "Tanks")
    assert asleep(world, "Guns")
    for name in ("SAM", "Other tanks", "Artillery"):
        assert not world.eval("touched")(name)
    # MOOSE would look at whatever appears during the mission.
    world.execute('put("Dropped", 9, 1, 2, "T-90", 5000, 0)')
    world.advance(120)
    assert not world.eval("touched")("Dropped")
    assert list(world.eval("{ RECKONING.sleepers:count() }").values()) == [2, 2]
    assert problems(world) == []


@pytest.mark.parametrize(
    "category, miles, wakes",
    [(0, 24, True), (0, 27, False), (1, 9, True), (1, 12, False)],
)
def test_aircraft_wake_them(
    world: DcsWorld, category: int, miles: float, wakes: bool
) -> None:
    world.execute(f'put("Viper", 20, 2, {category}, "F-16C_50", {-miles * MILE}, 0)')
    world.advance(25)
    assert asleep(world, "Tanks") is not wakes
    assert asleep(world, "Guns") is not wakes
    if wakes:
        assert world.eval('Group.getByName("Tanks").ai_on') is True
        assert world.eval('Group.getByName("Guns").emitting') is True
        world.execute('move("Viper", -300000, 0)')
        world.advance(25)
        assert asleep(world, "Tanks") and asleep(world, "Guns")
    assert problems(world) == []


def test_own_and_parked_aircraft_do_not(world: DcsWorld) -> None:
    world.execute("""
        put("Flanker", 20, 1, 0, "Su-27", 0, 500)
        put("Parked", 21, 2, 0, "F-16C_50", 0, 500)
        Group.getByName("Parked"):getUnit(1).on_ground = true
    """)
    world.advance(45)
    assert asleep(world, "Tanks")
    # A helicopter that has landed may have brought troops.
    world.execute("""
        put("Huey", 22, 2, 1, "UH-1H", 0, 500)
        Group.getByName("Huey"):getUnit(1).on_ground = true
    """)
    world.advance(25)
    assert not asleep(world, "Tanks")
    assert problems(world) == []


@pytest.mark.parametrize("category, kind", [(2, "Soldier M4"), (3, "PERRY")])
def test_enemies_on_the_ground_and_ships_wake_them(
    world: DcsWorld, category: int, kind: str
) -> None:
    world.execute(f'put("Enemy", 20, 2, {category}, "{kind}", -15500, 0)')
    world.advance(25)
    assert not asleep(world, "Tanks")
    assert asleep(world, "Guns")
    world.execute('mock.destroy("Enemy 1")')
    world.advance(25)
    assert asleep(world, "Tanks")
    assert problems(world) == []


def test_a_hit_wakes_them_at_once(world: DcsWorld) -> None:
    world.execute("""
        mock.event({
            id = world.event.S_EVENT_HIT, target = Group.getByName("Tanks"):getUnit(1),
        })
    """)
    assert not asleep(world, "Tanks")
    world.advance(500)
    assert not asleep(world, "Tanks")
    assert asleep(world, "Guns")
    world.advance(150)
    assert asleep(world, "Tanks")
    assert problems(world) == []


def test_another_module_can_take_one(world: DcsWorld) -> None:
    world.execute('assert(RECKONING.claims:claim("Tanks", "chief", 5))')
    assert not asleep(world, "Tanks")
    world.advance(60)
    assert not asleep(world, "Tanks")
    assert asleep(world, "Guns")
    assert problems(world) == []


def test_everything_wakes_up_when_the_module_stops(world: DcsWorld) -> None:
    world.execute('RECKONING.modules.sleepers:shut_down("stopped")')
    for _ in range(2):
        assert not asleep(world, "Tanks") and not asleep(world, "Guns")
        assert world.eval('Group.getByName("Guns").emitting') is True
        world.advance(60)
    assert problems(world) == []


def test_nothing_stays_asleep_when_the_module_fails(world: DcsWorld) -> None:
    world.execute('function coalition.getGroups() error("broken") end')
    world.advance(200)
    assert world.eval("RECKONING.modules.sleepers.state") == "failed"
    assert not asleep(world, "Tanks") and not asleep(world, "Guns")


def test_lost_groups_are_forgotten(world: DcsWorld) -> None:
    world.execute('mock.destroy("Tanks 1")')
    world.advance(60)
    assert list(world.eval("{ RECKONING.sleepers:count() }").values()) == [1, 1]
    assert problems(world) == []


def test_off_by_default(tmp_path: Path) -> None:
    off = 'dcsRetribution.plugins.reckoning.sleepers = "Off"'
    world = start(tmp_path, GROUPS + off)
    world.advance(60)
    assert world.eval("RECKONING.modules.sleepers.state") == "off"
    assert not world.eval("touched")("Tanks")
    # A convoy that arrives asks for it anyway.
    assert world.eval('RECKONING.sleepers:add("Other tanks", false)') is False


def test_convoy_sleeps_after_it_has_arrived(tmp_path: Path) -> None:
    world = start(
        tmp_path,
        GROUPS + """
        put("Convoy", 30, 1, 2, "Ural-375", 100000, 0)
        put("Long convoy", 31, 1, 2, "Ural-375", 100000, 5000)
        local function mover(x, y)
            return { kind = "convoy", side = 1, speed = 15, can_sleep = true,
                points = { { x = x, y = y } } }
        end
        dcsRetribution.Reckoning.movers = {
            Convoy = mover(100100, 0), ["Long convoy"] = mover(150000, 5000),
        }
        """,
    )
    world.advance(150)
    assert asleep(world, "Convoy")
    assert not asleep(world, "Long convoy")
    assert problems(world) == []


def test_every_aircraft_of_a_flight_counts(world: DcsWorld) -> None:
    world.execute("""
        local group = make_group("Vipers", 40, "Vipers 1", "Vipers 2")
        group.units[1].x, group.units[2].x = -300000, 5000
        coalition.addGroup(2, 0, group)
        Group.getByName("Vipers"):getUnit(1).on_ground = true
    """)
    world.advance(25)
    assert not asleep(world, "Tanks") and not asleep(world, "Guns")
    assert problems(world) == []


@pytest.mark.parametrize("event", [True, False])
def test_a_group_that_a_player_drives_is_left_alone(
    world: DcsWorld, event: bool
) -> None:
    world.execute("""
        local unit = Group.getByName("Tanks"):getUnit(1)
        unit.player_name = "Commander"
    """)
    if event:
        world.execute("""
            mock.event({ id = world.event.S_EVENT_PLAYER_ENTER_UNIT,
                initiator = Group.getByName("Tanks"):getUnit(1) })
        """)
    else:
        world.advance(25)
    assert not asleep(world, "Tanks")
    assert world.eval('RECKONING.claims:owner("Tanks")') is None
    world.execute('Group.getByName("Tanks"):getUnit(1).player_name = nil')
    world.advance(60)
    assert not asleep(world, "Tanks")
    assert asleep(world, "Guns")
    assert problems(world) == []


def test_a_group_that_moved_while_awake_is_found(world: DcsWorld) -> None:
    world.execute("""
        put("Viper", 20, 2, 0, "F-16C_50", 0, 0)
        move("Tanks", 100000, 0)
    """)
    world.advance(25)
    world.execute('move("Viper", 100000, 1000)')
    world.advance(25)
    assert not asleep(world, "Tanks")
    assert asleep(world, "Guns")
    assert problems(world) == []
