-- Do the air defence network, alert fighters, Red's ground control and the AWACS work?

TEST:start("7-air-defence", 50)

local BLUE, RED = coalition.side.BLUE, coalition.side.RED

local shots, landed, sam_shots = {}, {}, 0
world.addEventHandler({
    onEvent = function(_, event)
        pcall(function()
            local group = event.initiator and event.initiator:getGroup():getName()
            if event.id == world.event.S_EVENT_SHOT then
                shots[group] = (shots[group] or 0) + 1
                if group == "Missile site" then
                    sam_shots = sam_shots + 1
                end
            elseif event.id == world.event.S_EVENT_LAND then
                landed[group] = true
            end
        end)
    end,
})

local function first_unit(name)
    local group = Group.getByName(name)
    local unit = group and group:isExist() and group:getUnit(1)
    return unit and unit:isExist() and unit or nil
end

--- Whether any vehicle of a group has its radar on.
local function radar_on(name)
    local group = Group.getByName(name)
    for _, unit in ipairs(group and group:getUnits() or {}) do
        if unit:getRadar() then
            return true
        end
    end
    return false
end

TEST:at(20, "modules run", function()
    local states, running = {}, true
    for _, name in ipairs({ "airdefence", "alert", "redgci", "awacs" }) do
        local module = RECKONING.modules[name]
        running = running and module ~= nil and module.state == "running"
        states[#states + 1] = name .. " " .. (module and module.state or "missing")
    end
    return running, table.concat(states, ", ")
end)

-- The missile site ----------------------------------------------------------------

-- The same site, but no script looks after it.
TEST:within(120, "control: radar on without a network", function()
    return radar_on("Control site")
end)
TEST:at(120, "site is quiet while nothing is near", function()
    return not radar_on("Missile site")
end)
TEST:within(900, "site wakes up for the target", function()
    return radar_on("Missile site"), "radar stayed off"
end)
TEST:within(900, "site shoots", function()
    return sam_shots > 0, "no missiles"
end)

-- Fighters on alert ---------------------------------------------------------------

local function airborne(prefix)
    local count = 0
    for i = 1, 2 do
        local unit = first_unit(prefix .. " " .. i)
        if unit and unit:inAir() then
            count = count + 1
        end
    end
    return count
end

for prefix, raid in pairs({ ["Blue alert"] = "Red raid", ["Red alert"] = "Blue raid" }) do
    TEST:at(5, "parked at the start: " .. prefix, function()
        return airborne(prefix) == 0 and first_unit(prefix .. " 1") ~= nil
    end)
    TEST:within(1200, "both take off: " .. prefix, function()
        return airborne(prefix) == 2, airborne(prefix) .. " in the air"
    end)
    TEST:within(1800, "they shoot: " .. prefix, function()
        local count = (shots[prefix .. " 1"] or 0) + (shots[prefix .. " 2"] or 0)
        return count > 0, count .. " missiles"
    end)
    -- The raid can't be shot down, so it is taken away for the fighters to go home.
    -- So is the missile site's target, which Red's fighters may have chosen.
    timer.scheduleFunction(function()
        for _, name in ipairs({ raid, "Target" }) do
            local group = Group.getByName(name)
            if group and group:isExist() then
                group:destroy()
            end
        end
        return nil
    end, nil, timer.getTime() + 1810)
    TEST:within(2900, "one comes home: " .. prefix, function()
        return landed[prefix .. " 1"] or landed[prefix .. " 2"] or false, "none landed"
    end)
end
TEST:at(2950, "no aircraft were added", function()
    local extra = {}
    for _, side in ipairs({ RED, BLUE }) do
        for _, group in ipairs(coalition.getGroups(side, Group.Category.AIRPLANE)) do
            if not AIRCRAFT[group:getName()] then
                extra[#extra + 1] = group:getName()
            end
        end
    end
    return #extra == 0, table.concat(extra, ", ")
end)

-- The AWACS -----------------------------------------------------------------------

TEST:within(300, "controller comes on the air", function()
    return RECKONING.awacs.service ~= nil
end)
TEST:within(900, "controller sees the raid", function()
    local service = RECKONING.awacs.service
    local count = service and service.Contacts:Count() or 0
    return count > 0, count .. " groups"
end)

-- Only if somebody flies ----------------------------------------------------------

timer.scheduleFunction(function()
    local service = RECKONING.awacs.service
    for _, managed in pairs(service and service.ManagedGrps or {}) do
        if managed.IsPlayer then
            TEST:result("flown: player checked in", true)
            return nil
        end
    end
    return timer.getTime() + 5
end, nil, timer.getTime() + 60)
timer.scheduleFunction(function()
    trigger.action.outText(
        "If you want to do more than watch: take the F-15C 'Eagle', which is in the air. "
            .. "In the F10 menu, open 'AWACS Magic' and check in, then ask for a picture and "
            .. "bogey dope. The controller is on 255.000 AM.",
        60
    )
    return nil
end, nil, timer.getTime() + 35)
