-- Do cameras, sensors and the reports about them work?

TEST:start("6-recon", 25)

local BLUE = coalition.side.BLUE

local function film_of(group_name)
    local group = Group.getByName(group_name)
    for _, unit in ipairs(group and group:getUnits() or {}) do
        local film = RECKONING.recon.film[unit:getName()]
        if film then
            return film, unit
        end
    end
end

local function in_picture(id)
    return ((RECKONING.results.photos or {})[BLUE] or {})[id]
end

local function reported(id)
    for _, entry in ipairs(RECKONING.results.intel) do
        if entry.side == BLUE and entry.site == id then
            return true, entry.level .. " by " .. entry.source
        end
    end
    return false, "not reported"
end

-- Modules -------------------------------------------------------------------------

TEST:at(20, "modules run", function()
    local states = {}
    for _, name in ipairs({ "intel", "recon", "spotting" }) do
        states[#states + 1] = name .. " " .. RECKONING.modules[name].state
    end
    local text = table.concat(states, ", ")
    return text == "intel running, recon running, spotting running", text
end)

-- A flight without players --------------------------------------------------------

TEST:within(600, "camera takes pictures of the target", function()
    local film = film_of("Photo flight")
    return film ~= nil and film.pictures.depot ~= nil,
        film and string.format("%d of 4 trucks counted", film.pictures.depot or 0) or "no film"
end)
TEST:within(600, "camera is off on the way", function()
    -- They fly right over these long before the target.
    local film = film_of("Photo flight")
    return film ~= nil and film.pictures.wayside == nil, film and "film is running" or "no film"
end)
TEST:within(1450, "pictures count after the landing", function()
    return in_picture("depot") ~= nil, "no pictures yet"
end)

-- What sensors find ---------------------------------------------------------------

local function sensors_see(group_name, target_name)
    return function()
        local group = Group.getByName(group_name)
        local seen = 0
        for _, unit in ipairs(group and group:getUnits() or {}) do
            for _, target in ipairs(unit:getController():getDetectedTargets(
                Controller.Detection.VISUAL, Controller.Detection.OPTIC, Controller.Detection.RADAR
            )) do
                local object = target.object
                if object and object:isExist() and object.getGroup
                    and object:getGroup():getName() == target_name then
                    seen = seen + 1
                end
            end
        end
        return seen > 0, string.format("%d seen", seen)
    end
end

for _, watcher in ipairs({ "Drone", "Attackers" }) do
    local id = watcher == "Drone" and "camp" or "column"
    local target = watcher == "Drone" and "Camp" or "Column"
    -- If the sensors never pick it up there is nothing to report.
    TEST:within(1200, "control: sensors of " .. watcher, sensors_see(watcher, target))
    TEST:within(1300, "find is reported: " .. watcher, function()
        return reported(id)
    end)
end
TEST:at(1320, "nobody hears about what nobody found", function()
    local found, detail = reported("hidden")
    return not found, detail
end)

-- Measured ------------------------------------------------------------------------

TEST:within(900, "measured: time to look", function()
    if not os or not os.clock or not film_of("Photo flight") then
        return false, "no clock"
    end
    local flight = RECKONING.data.flights["Photo flight"]
    local _, unit = film_of("Photo flight")
    local start = os.clock()
    for _ = 1, 100 do
        RECKONING.recon:look(flight, unit)
    end
    return true, string.format("%.2f ms", (os.clock() - start) * 10)
end)

-- Only if somebody flies ----------------------------------------------------------

local function when(name, f)
    timer.scheduleFunction(function()
        local ok, done, detail = pcall(f)
        if ok and done then
            TEST:result("flown: " .. name, true, detail)
            return nil
        end
        return timer.getTime() + 5
    end, nil, timer.getTime() + 5)
end

when("player has a camera", function()
    local tars = RECKONING.recon.tars
    return tars and next(tars.instances) ~= nil, next(tars and tars.instances or {})
end)
when("player filmed the target", function()
    local film = film_of("Camera")
    return film and film.pictures.depot ~= nil, film and film.count .. " places"
end)
when("player reported what is in sight", function()
    for _, entry in ipairs(RECKONING.results.intel) do
        if entry.site == "visible" then
            return true, entry.level
        end
    end
end)
timer.scheduleFunction(function()
    trigger.action.outText(
        "If you want to do more than watch:\n"
            .. "- F-14B 'Camera': start the film in the F10 menu (Task TARS), fly straight "
            .. "and level over the mark 'Depot', land at Senaki.\n"
            .. "- Any aircraft: F10 menu, 'Report what I see'. There is a truck beside the "
            .. "runway at Batumi.",
        60
    )
    return nil
end, nil, timer.getTime() + 35)
