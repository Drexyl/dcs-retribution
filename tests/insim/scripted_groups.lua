-- Do groups that are created by script behave like those in the mission file?

TEST:start("1-scripted-groups", 12)

-- Names and ids -------------------------------------------------------------------

local function same_ids(name)
    local expected = EXPECTED[name]
    local group = Group.getByName(name)
    if not group then
        return false, "the group does not exist"
    end
    local differences = {}
    if tonumber(group:getID()) ~= expected.group then
        differences[#differences + 1] =
            string.format("group %s instead of %d", tostring(group:getID()), expected.group)
    end
    for unit_name, id in pairs(expected.units) do
        local unit = Unit.getByName(unit_name)
        if not unit then
            differences[#differences + 1] = unit_name .. " does not exist"
        elseif tonumber(unit:getID()) ~= id then
            differences[#differences + 1] = string.format(
                "unit %s instead of %d",
                tostring(unit:getID()),
                id
            )
        end
    end
    return #differences == 0, table.concat(differences, ", ")
end

for _, name in ipairs({
    "Scripted trucks",
    "Scripted ship",
    "Scripted transport",
    "Scripted infantry",
    "Scripted late group",
}) do
    TEST:at(10, "ids: " .. name, function()
        return same_ids(name)
    end)
end

TEST:at(60, "ids: created on request", function()
    assert(RECKONING.spawner:spawn("Scripted request"), "not created")
    return same_ids("Scripted request")
end)

TEST:at(20, "late activation", function()
    local group = Group.getByName("Scripted late group")
    assert(not group:getUnit(1):isActive(), "it was active from the start")
    trigger.action.activateGroup(group)
    return true
end)
TEST:at(30, "late activation: activated", function()
    return Group.getByName("Scripted late group"):getUnit(1):isActive()
        and same_ids("Scripted late group")
end)

-- Orders in the mission file that name a group by its id --------------------------

for name, title in pairs({
    ["Scripted trucks"] = "attack by id",
    ["Control trucks"] = "attack by id: control",
}) do
    TEST:within(660, title, TEST.losses(name, EXPECTED_SIZE[name]))
end

local function escorted(transport, escort)
    return function()
        local a, b = Unit.getByName(transport), Unit.getByName(escort)
        if not a or not b then
            return false, "one of the aircraft is gone"
        end
        local distance = TEST.distance(a, b) / 1000
        return distance < 25, string.format("%.1f km apart", distance)
    end
end
TEST:at(420, "escort by id", escorted("Scripted transport-1", "Escort of scripted-1"))
TEST:at(420, "escort by id: control", escorted("Control transport-1", "Escort of control-1"))

-- Says how the pickup went, so that a failure explains itself.
local flights = {}
local function watch(helicopter, infantry)
    local flight = { closest = math.huge, landings = {} }
    flights[helicopter] = flight
    timer.scheduleFunction(function(_, now)
        local heli, soldier = Unit.getByName(helicopter), Unit.getByName(infantry)
        if heli and soldier then
            local distance = TEST.distance(heli, soldier)
            flight.closest = math.min(flight.closest, distance)
            local down = not heli:inAir()
            if down and not flight.down then
                flight.landings[#flight.landings + 1] =
                    string.format("landed at %d s, %.0f m away", now, distance)
            end
            flight.down = down
        end
        return now + 2
    end, nil, timer.getTime() + 2)
end

local function embarked(infantry, helicopter)
    watch(helicopter, infantry)
    return function()
        local flight = flights[helicopter]
        local how = #flight.landings > 0 and table.concat(flight.landings, "; ")
            or string.format("never landed, closest %.0f m", flight.closest)
        if Unit.getByName(infantry) then
            local heli = Unit.getByName(helicopter)
            return false, (heli and "still on the ground" or "the helicopter is gone")
                .. "; helicopter " .. how
        end
        for _, name in ipairs(dead_events) do
            if name == infantry then
                return false, "the soldier died"
            end
        end
        return true, how
    end
end
TEST:within(690, "embark by id", embarked("Scripted infantry-1", "Lift for scripted-1"))
TEST:within(690, "embark by id: control", embarked("Control infantry-1", "Lift for control-1"))

-- Triggers in the mission file, and losses ----------------------------------------

for _, kind in ipairs({ "Scripted", "Control" }) do
    local suffix = kind == "Control" and ": control" or ""
    local flag = kind == "Control" and "72" or "71"
    local name = kind .. " target"
    TEST:at(15, "trigger waits for the group" .. suffix, function()
        return trigger.misc.getUserFlag(flag) == 0
    end)
    timer.scheduleFunction(function()
        TEST.explode(Unit.getByName(name .. "-1"))
        return nil
    end, nil, timer.getTime() + 40)
    TEST:at(60, "trigger sees the loss" .. suffix, function()
        return trigger.misc.getUserFlag(flag) == 1
    end)
    TEST:at(60, "campaign sees the loss" .. suffix, function()
        for _, list in ipairs({ dead_events, unit_lost_events, kill_events }) do
            for _, dead in ipairs(list) do
                if dead == name .. "-1" then
                    return true
                end
            end
        end
        return false
    end)
end
