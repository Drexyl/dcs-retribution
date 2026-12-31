"""Air defence run by MOOSE's MANTIS, SEAD and SHORAD."""

from __future__ import annotations

from pathlib import Path

import pytest

from .dcsworld import DcsWorld
from .test_reckoning_framework import start

NETWORK = """
local function site(name, id, side, x, y, ...)
    local group = make_group(name, id)
    for i, kind in ipairs({ ... }) do
        group.units[i] = { name = name .. " unit " .. i, unitId = id * 100 + i,
            type = kind, x = x, y = y + i * 50, heading = 0, skill = "Excellent" }
    end
    group.x, group.y = x, y
    coalition.addGroup(side, 2, group)
end
mock.country_side[1] = 1
mock.type_attributes = {}
for _, kind in ipairs({ "Kub 1S91 str", "Tor 9A331", "S-300PS 40B6M tr" }) do
    mock.type_attributes[kind] = { ["Ground Units"] = true, ["Air Defence"] = true,
        ["SAM related"] = true, ["SAM TR"] = true, SAM = true, ["SAM elements"] = true }
end
local by_name = Unit.getDescByName
function Unit.getDescByName(name)
    return { attributes = mock.type_attributes[name] or {} }
end
site("0001 | Kub", 1, 1, 0, 0, "Kub 1S91 str")
site("0012 | Kub", 12, 1, 60000, 0, "Kub 1S91 str")
site("0002 | EWR", 2, 1, 20000, 0, "1L13 EWR")
site("0003 | Tor", 3, 1, 1000, 0, "Tor 9A331")
site("0004 | Hawk", 4, 2, 300000, 0, "Hawk tr")
site("0005 | SHORAD tanks", 5, 1, 5000, 0, "T-90")
site("0006 | Modded", 6, 1, 10000, 0, "Some modded SAM")
for _, name in ipairs({ "Power", "Comms", "HQ" }) do
    coalition.addStaticObject(1, { name = name .. " object", type = ".Command Center",
        x = 0, y = 0 })
end
function fly(name, id, x, y, alt)
    local group = make_group(name, id, name .. " 1")
    group.units[1].type = "F-16C_50"
    group.units[1].x, group.units[1].y, group.units[1].alt = x, y, alt
    coalition.addGroup(2, 0, group)
end
function radar(name)
    return Group.getByName(name).emitting
end
dcsRetribution.Reckoning.awacs = {}
dcsRetribution.Reckoning.air_defence = {
    engine = "moose",
    [1] = {
        sites = {
            { group = "0001 | Kub", range = 25000, sees = 70000, power = { "Power" },
                comms = { "Comms" } },
            { group = "0012 | Kub", range = 25000, sees = 70000, power = {},
                comms = {} },
            { group = "0003 | Tor", range = 12000, sees = 20000 },
            { group = "0006 | Modded", range = 90000, sees = 20000 },
            { group = "Culled", range = 1, sees = 1 },
        },
        radars = { { group = "0002 | EWR", range = 0, sees = 200000, power = {},
            comms = {} } },
        command = { { name = "HQ", power = {}, comms = {} } },
    },
    [2] = {
        sites = { { group = "0004 | Hawk", range = 40000, sees = 90000, power = {},
            comms = {} } },
        radars = {},
        command = {},
    },
}
"""


def script_errors(world: DcsWorld) -> list[str]:
    return [e for e in world.errors if "RECKONING" in e or "script error" in e]


@pytest.fixture
def world(tmp_path: Path) -> DcsWorld:
    world = start(tmp_path, NETWORK)
    world.advance(60)
    assert script_errors(world) == []
    return world


def radar(world: DcsWorld, name: str) -> bool:
    return bool(world.eval("radar")(name))


def test_sites_wait_until_something_comes_into_range(world: DcsWorld) -> None:
    assert not radar(world, "0001 | Kub")
    assert not radar(world, "0012 | Kub")
    assert not radar(world, "0003 | Tor")
    # Without any radar in its network, a site must look for itself.
    assert radar(world, "0004 | Hawk")
    # Only the campaign's list counts, whatever a group is called.
    assert world.eval('Group.getByName("0005 | SHORAD tanks").emitting') is None

    world.execute("""
        fly("Viper", 50, 78000, 0, 5000)
        mock.detected["0002 | EWR"] = { "Viper 1" }
    """)
    world.advance(90)
    assert radar(world, "0012 | Kub")
    assert not radar(world, "0001 | Kub")
    # The campaign knows that this one, which MOOSE has never heard of, shoots far.
    assert radar(world, "0006 | Modded")

    world.execute("mock.destroy('Viper 1')")
    world.advance(300)
    assert not radar(world, "0012 | Kub")
    assert script_errors(world) == []


def test_a_site_without_power_stays_dark(world: DcsWorld) -> None:
    world.execute("""
        StaticObject.getByName("Power object"):destroy()
        fly("Viper", 50, 5000, 0, 5000)
        mock.detected["0002 | EWR"] = { "Viper 1" }
    """)
    world.advance(90)
    assert not radar(world, "0001 | Kub")
    assert radar(world, "0003 | Tor")
    # Nothing that MOOSE does can switch it on.
    world.execute("""
        RECKONING.airdefence.networks[1].mantis.Shorad:WakeUpShorad("0001 | Kub", 20000, 600)
        GROUP:FindByName("0001 | Kub"):EnableEmission(true)
    """)
    world.advance(5)
    assert not radar(world, "0001 | Kub")
    assert script_errors(world) == []


@pytest.mark.parametrize("lost", ["Comms object", "HQ object"])
def test_a_site_that_is_cut_off_is_on_its_own(world: DcsWorld, lost: str) -> None:
    world.execute(f'StaticObject.getByName("{lost}"):destroy()')
    world.advance(30)
    assert radar(world, "0001 | Kub")
    # Only the loss of the headquarters concerns the others.
    assert radar(world, "0012 | Kub") == (lost == "HQ object")
    # It keeps what it sees to itself.
    world.execute("""
        fly("Viper", 50, 78000, 0, 5000)
        mock.detected["0001 | Kub"] = { "Viper 1" }
    """)
    world.advance(90)
    assert radar(world, "0012 | Kub") == (lost == "HQ object")
    assert script_errors(world) == []


def test_sites_without_an_early_warning_radar_look_for_themselves(
    world: DcsWorld,
) -> None:
    world.execute("mock.destroy('0002 | EWR unit 1')")
    world.advance(30)
    assert radar(world, "0001 | Kub")
    assert radar(world, "0012 | Kub")
    assert script_errors(world) == []


@pytest.mark.parametrize("may_move", [False, True])
def test_a_site_that_is_shot_at_goes_quiet(tmp_path: Path, may_move: bool) -> None:
    option = f"dcsRetribution.plugins.reckoning.sitesMove = {str(may_move).lower()}"
    world = start(tmp_path, NETWORK + option)
    world.advance(60)
    world.execute("""
        fly("Viper", 50, 20000, 0, 5000)
        mock.detected["0002 | EWR"] = { "Viper 1" }
    """)
    world.advance(90)
    assert radar(world, "0001 | Kub")
    world.execute("""
        -- Every crew notices, and soon. Otherwise both are left to chance.
        local sead = RECKONING.airdefence.networks[1].mantis.mysead
        for _, skill in pairs(sead.TargetSkill) do
            skill.Evade, skill.DelayOn = 0, { 5, 10 }
        end
        local missile = {
            alive = true, id_ = 99,
            isExist = function(self) return self.alive end,
            getTarget = function() return Unit.getByName("0001 | Kub unit 1") end,
            getTypeName = function() return "weapons.missiles.AGM_88" end,
            getName = function() return "99" end,
            getCategory = function() return Object.Category.WEAPON end,
            getDesc = function() return { category = 1, displayName = "AGM-88C",
                missileCategory = 6, attributes = {} } end,
            getPoint = function() return { x = 15000, y = 8000, z = 0 } end,
            getPosition = function() return { p = { x = 15000, y = 8000, z = 0 },
                x = { x = -1, y = 0, z = 0 } } end,
            getVelocity = function() return { x = -100, y = 0, z = 0 } end,
            getLauncher = function() return Unit.getByName("Viper 1") end,
            getCoalition = function() return 2 end,
            getCountry = function() return 2 end,
        }
        setmetatable(missile, { __index = Weapon })
        MISSILE = missile
        tasks_before = Group.getByName("0001 | Kub").current_task
        mock.event({ id = world.event.S_EVENT_SHOT, weapon = missile,
            initiator = Unit.getByName("Viper 1") })
    """)
    world.advance(45)
    assert not radar(world, "0001 | Kub")
    stayed = world.eval('Group.getByName("0001 | Kub").current_task == tasks_before')
    assert stayed != may_move
    # The other side's MANTIS has nothing to do with it.
    blue = "RECKONING.airdefence.networks[2].mantis.mysead"
    assert world.eval(f"next({blue}.SuppressionState)") is None
    assert "0001 | Kub" not in list(world.eval(f"{blue}.SEADGroupPrefixes").keys())
    world.execute("MISSILE.alive = false")
    world.advance(400)
    assert radar(world, "0001 | Kub")
    assert script_errors(world) == []


def test_awacs_is_an_early_warning_radar(tmp_path: Path) -> None:
    world = start(
        tmp_path,
        NETWORK + """
        fly("Magic", 60, 310000, 0, 9000)
        dcsRetribution.Reckoning.awacs = { { group = "Magic", side = 2 } }
        """,
    )
    world.advance(60)
    assert not radar(world, "0004 | Hawk")
    world.execute("mock.destroy('Magic 1')")
    world.advance(30)
    assert radar(world, "0004 | Hawk")
    assert script_errors(world) == []


def test_off_with_skynet(tmp_path: Path) -> None:
    world = start(tmp_path, NETWORK.replace('"moose"', '"skynet"'))
    world.advance(60)
    assert world.eval("RECKONING.modules.airdefence.state") == "off"
    assert world.eval('Group.getByName("0001 | Kub").emitting') is None
