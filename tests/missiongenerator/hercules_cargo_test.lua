-- hercules_cargo_test.lua
--
-- Standalone unit test for Retribution's additions to
-- resources/plugins/herculescargo/Hercules_Cargo.lua under a mocked DCS
-- environment. Run by tests/missiongenerator/test_lua_plugin_scripts.py
-- (through lupa).

local SCRIPT = "resources/plugins/herculescargo/Hercules_Cargo.lua"

local passed = 0
local function check(cond, label)
    if not cond then
        error("FAILED: " .. label, 2)
    end
    passed = passed + 1
end

local now = 0
local scheduled = {}
local flags = {}
local groups = {}
local adopted = {}
local handler

timer = {
    getTime = function() return now end,
    scheduleFunction = function(fn, args, time)
        table.insert(scheduled, { fn = fn, args = args, time = time })
        return #scheduled
    end,
    removeFunction = function() end,
}
trigger = { action = { setUserFlag = function(flag, value) flags[flag] = value end } }
world = { event = { S_EVENT_SHOT = 1 }, addEventHandler = function(h) handler = h end }
Group = { Category = { GROUND = 2 } }
Weapon = { getDesc = function(weapon) return { typeName = weapon.type_name } end }
Unit = { getByName = function() return nil end }
coalition = { addGroup = function(_, _, group) table.insert(groups, group) end }
RetributionCTLD = { adopt_troops = function(name) table.insert(adopted, name) end }

dofile(SCRIPT)

local function run_until(time)
    now = time
    for _, entry in ipairs(scheduled) do
        if not entry.done and entry.time <= time then
            entry.done = true
            entry.fn(entry.args, entry.time)
        end
    end
end

local function shoot(group_name, type_name)
    handler:onEvent({
        id = 1,
        weapon = { type_name = type_name },
        initiator = {
            getName = function() return group_name .. " unit" end,
            getGroup = function() return { getName = function() return group_name end } end,
        },
    })
end

-- The drop task ends once, a minute after the first paratrooper.
shoot("Bomber group", "weapons.bombs.Mk_82")
shoot("Herc group", "weapons.bombs.Squad 30 x Soldier [7950lb]")
now = 30
shoot("Herc group", "weapons.bombs.Squad 30 x Soldier [7950lb]")
check(#scheduled == 1, "one timer per flight")
run_until(59)
check(flags["airdrop-Herc group"] == nil, "time for the whole flight to drop")
run_until(61)
check(flags["airdrop-Herc group"] == true, "flag ends the drop task")
check(flags["airdrop-Bomber group"] == nil, "other weapons are ignored")

-- Landed soldiers are handed to the CTLD plugin.
Hercules_Cargo.Soldier_SpawnGroup({ x = 0, z = 0 }, "Soldier M4 GRG", 0, 2, 0)
check(#groups == 1 and #groups[1].units == 10, "squad of ten")
check(#adopted == 0, "not before the group exists")
run_until(now + 2)
check(#adopted == 1 and adopted[1] == groups[1].name, "squad gets orders")

RetributionCTLD = nil
Hercules_Cargo.Soldier_SpawnGroup({ x = 0, z = 0 }, "Soldier M4 GRG", 0, 2, 0)
run_until(now + 2)
check(#adopted == 1, "works without the CTLD plugin")

print(string.format("ok - %d assertions", passed))
