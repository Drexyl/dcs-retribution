-- Do AI flights carry out the newer missions, and do the scripts notice?

TEST:start("10-missions", 40)

local missions = RECKONING.missions
local flights = RECKONING.data.flights

local function result_of(name)
    local task = RECKONING.results.tasks[flights[name].mission.id]
    return task and task.result == "success", task and task.result or "no result"
end

TEST:at(20, "missions run", function()
    return RECKONING.modules.missions.state == "running", RECKONING.modules.missions.state
end)

-- What the landing missions do on the way.
local lowest = {}
timer.scheduleFunction(function()
    for _, name in ipairs({ "Medevac", "Teams", "Engineers" }) do
        local unit = Unit.getByName(name .. "-1")
        local mission = flights[name].mission
        if unit and unit:isExist() then
            local at = unit:getPoint()
            local away = math.sqrt((at.x - mission.x) ^ 2 + (at.z - mission.y) ^ 2)
            local height = at.y - land.getHeight({ x = at.x, y = at.z })
            if away < mission.radius and height < (lowest[name] or 99999) then
                lowest[name] = height
                if not unit:inAir() then
                    TEST.note(string.format("%s stands %.0f m from the spot", name, away))
                end
            end
        end
    end
    return timer.getTime() + 5
end, nil, timer.getTime() + 5)

for name, text in pairs({
    Medevac = "a helicopter fetches the wounded",
    Teams = "a helicopter sets a team down",
    Engineers = "a transport aircraft drops engineers",
}) do
    TEST:within(1500, text, function()
        local passed, detail = result_of(name)
        return passed, string.format("%s, lowest %.0f m", detail, lowest[name] or -1)
    end)
end
TEST:within(2200, "the helicopter with the wounded flies on and lands", function()
    local unit, home = Unit.getByName("Medevac-1"), RECKONING.data.bases.Kutaisi
    local at = unit and unit:isExist() and unit:getPoint()
    return at ~= nil
        and at ~= false
        and not unit:inAir()
        and math.sqrt((at.x - home.x) ^ 2 + (at.z - home.y) ^ 2) < 4000
end)

-- Controllers and listeners -------------------------------------------------------------

TEST:within(900, "a forward air controller marks vehicles", function()
    return missions.marks.Controller ~= nil
end)
TEST:within(900, "an aircraft that listens finds a radar", function()
    for _, item in ipairs(RECKONING.results.intel) do
        if item.site == "radar" and item.source == "ELINT" then
            return true
        end
    end
    return false
end)
TEST:at(600, "it doesn't report a site without a radar", function()
    for _, item in ipairs(RECKONING.results.intel) do
        if item.site == "trucks" and item.source == "ELINT" then
            return false
        end
    end
    return true
end)

-- Naval gunfire -------------------------------------------------------------------------

-- As if a player had put a mark on the map.
local shots, shells_fell = 0, nil
local target = flights.Gunnery.mission
world.addEventHandler({
    onEvent = function(_, event)
        if event.id == world.event.S_EVENT_SHOOTING_START and event.initiator then
            pcall(function()
                if event.initiator:getName() == "Destroyer-1" then
                    shots = shots + 1
                end
            end)
        elseif event.id == world.event.S_EVENT_HIT and event.target then
            pcall(function()
                if string.find(event.target:getName(), "Shore", 1, true) then
                    shells_fell = true
                end
            end)
        end
    end,
})
local function shells()
    local count = 0
    for _, item in ipairs(Unit.getByName("Destroyer-1"):getAmmo() or {}) do
        if item.desc and item.desc.category == Weapon.Category.SHELL then
            count = count + item.count
        end
    end
    return count
end
local before
timer.scheduleFunction(function()
    before = shells()
    local original = world.getMarkPanels
    world.getMarkPanels = function()
        return {
            {
                idx = 1,
                coalition = coalition.side.BLUE,
                initiator = Unit.getByName("Destroyer-1"),
                pos = { x = target.x, y = 0, z = target.y },
            },
        }
    end
    pcall(missions.fire_at_mark, missions, coalition.side.BLUE)
    world.getMarkPanels = original
end, nil, timer.getTime() + 120)
TEST:within(600, "a warship fires at a mark on the map", function()
    local used = before and before - shells() or 0
    return shots > 0 or used > 0, string.format("%d shells", used)
end)
TEST:at(700, "it stops after 20 shells", function()
    local used = before - shells()
    return used > 0 and used <= 24, string.format("%d shells", used)
end)
TEST:at(720, "what the shells hit", function()
    TEST.note("measured: shells hit the trucks: " .. tostring(shells_fell or false))
    return true
end)
