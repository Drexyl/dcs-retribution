-- Do sleeping groups wake up in time, and how much do they save?

TEST:start("11-performance", 36)

local sleepers = RECKONING.sleepers
local shots, far_shots, farthest = {}, 0, 0

world.addEventHandler({
    onEvent = function(_, event)
        pcall(function()
            local group = event.initiator and event.initiator:getGroup():getName()
            local fired = event.id == world.event.S_EVENT_SHOT
                or event.id == world.event.S_EVENT_SHOOTING_START
            if not fired then
                return
            end
            shots[group] = (shots[group] or 0) + 1
            if group == "Weasels" then
                local away = TEST.distance(event.initiator, Unit.getByName("Radar site-1"))
                farthest = math.max(farthest, away)
                far_shots = far_shots + 1
            end
        end)
    end,
})

local function is_asleep(name)
    local record = sleepers.records[name]
    local data = record and record.group.Tiresias
    return data ~= nil and data.AIOff == true and data.invisible == true
end

TEST:at(20, "modules run", function()
    local states, running = {}, true
    for _, name in ipairs({ "sleepers", "profiler" }) do
        local module = RECKONING.modules[name]
        running = running and module ~= nil and module.state == "running"
        states[#states + 1] = name .. " " .. (module and module.state or "missing")
    end
    return running, table.concat(states, ", ")
end)
TEST:at(40, "groups fall asleep", function()
    local asleep, all = sleepers:count()
    return asleep == all and all == SLEEPERS, string.format("%d of %d", asleep, SLEEPERS)
end)
TEST:at(45, "missile site is left alone", function()
    return GROUP:FindByName("Radar site").Tiresias == nil
end)

-- The jets must see the site from farther away than anything wakes up.
TEST:within(1200, "jets fire at a radar from far away", function()
    return far_shots > 0, string.format("%d missiles, %.0f km", far_shots, farthest / 1000)
end)
local on_planned = TEST.attacked("Attackers of planned target", "Planned target", 4)
local on_sleeping = TEST.attacked("Attackers", "Target trucks", 4)
local on_found = TEST.attacked("Searchers", "Found trucks", 4)

TEST:within(1300, "jets attack a planned target, which never sleeps", on_planned)
-- If they don't fire although the group woke up, they just didn't see it.
local found_slept, found_woke = false, nil
TEST:within(1300, "jets that search an area find a group that slept", function()
    found_slept = found_slept or is_asleep("Found trucks")
    if found_slept and not found_woke and not is_asleep("Found trucks") then
        found_woke = timer.getTime()
    end
    local attacked, detail = on_found()
    local state = not found_slept and "never slept"
        or found_woke and string.format("woke up at %.0f s", found_woke)
        or "never woke up"
    return found_slept and attacked, detail .. ", " .. state
end)
-- The campaign never does this. Seen in DCS: they don't fire.
on_sleeping() -- counts them
TEST:at(1300, "measured: jets with orders to attack a sleeping group", function()
    local _, detail = on_sleeping()
    return true, detail
end)
TEST:within(900, "guns wake up and shoot", function()
    return (shots["Guns"] or 0) > 0
end)
TEST:at(60, "tanks sleep before the enemy comes", function()
    return is_asleep("Ambushed")
end)
local slept = false
TEST:within(900, "enemy tanks wake them", function()
    slept = slept or is_asleep("Ambushed")
    return slept and not is_asleep("Ambushed"), not slept and "never slept" or nil
end)
TEST:within(1500, "woken tanks fight", function()
    return (shots["Ambushed"] or 0) > 0
end)

-- Damage while asleep --------------------------------------------------------------------

local asleep_before
TEST:at(300, "group is asleep when it is bombed", function()
    asleep_before = is_asleep("Bombed")
    TEST.explode(Unit.getByName("Bombed-1"))
    return asleep_before
end)
TEST:at(330, "loss of a sleeping unit is counted", function()
    return TEST.is_lost("Bombed-1")
end)
-- By rockets from farther away than anything else that wakes it.
local hit = false
world.addEventHandler({
    onEvent = function(_, event)
        pcall(function()
            if event.id == world.event.S_EVENT_HIT then
                hit = hit or event.target:getGroup():getName() == "Shelled"
            end
        end)
    end,
})
local shelled_slept = false
TEST:within(900, "a hit wakes the group", function()
    shelled_slept = shelled_slept or is_asleep("Shelled")
    return hit and shelled_slept and not is_asleep("Shelled"),
        hit and "was hit" or string.format("no hits, %d salvoes", shots["Rockets"] or 0)
end)

-- What it costs --------------------------------------------------------------------------

local function usual(rates)
    table.sort(rates)
    return rates[math.ceil(#rates / 2)] or 0
end

local with_sleepers
timer.scheduleFunction(function()
    with_sleepers = usual(RECKONING_PROFILER.rates)
    RECKONING_PROFILER.rates = {}
    RECKONING_PROFILER:write()
    RECKONING.modules.sleepers:shut_down("stopped")
    return nil
end, nil, timer.getTime() + 1510)
TEST:at(2100, "measured: steps of the simulation per second", function()
    local without = usual(RECKONING_PROFILER.rates)
    return true, string.format("%.0f asleep, %.0f awake", with_sleepers, without)
end)
TEST:at(2105, "measured: time that scripts take", function()
    return true, table.concat(RECKONING_PROFILER:report(4), " / ")
end)
