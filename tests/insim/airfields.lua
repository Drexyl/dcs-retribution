-- Do the weather reports, the tower and the carrier work, and does the tower leave the
-- AI alone?

TEST:start("9-airfields", 60)

local airfields, carriers = RECKONING.airfields, RECKONING.carriers
local REQUEST, RELEASE, RETURN = 300, 900, 1800
local takeoffs, landings = {}, {}
local seen = { landing = 0, takeoff = 0 }

world.addEventHandler({
    onEvent = function(_, event)
        local list = event.id == world.event.S_EVENT_TAKEOFF and takeoffs
            or event.id == world.event.S_EVENT_LAND and landings
        if list and event.initiator then
            pcall(function()
                list[event.initiator:getName()] = event.place and event.place:getName() or "?"
            end)
        end
    end,
})

local function module_runs(name)
    return function()
        return RECKONING.modules[name].state == "running", RECKONING.modules[name].state
    end
end
TEST:at(20, "airfields run", module_runs("airfields"))
TEST:at(20, "carriers run", module_runs("carriers"))

-- Airfield ----------------------------------------------------------------------------

TEST:at(30, "there is a weather report", function()
    local text = airfields:report(airfields.fields[1])
    TEST.note("ATIS " .. string.gsub(text, "\n", " / "))
    return string.find(text, "Altimeter") ~= nil and string.find(text, "Active runway") ~= nil
end)

TEST:within(900, "an AI flight takes off with a tower", function()
    return takeoffs["Circuit-1"] ~= nil
end)
TEST:within(2400, "it lands again", function()
    return landings["Circuit-1"] ~= nil, landings["Circuit-1"]
end)
timer.scheduleFunction(function()
    local traffic = airfields:traffic(airfields.fields[1])
    seen.landing = math.max(seen.landing, traffic.landing)
    seen.takeoff = math.max(seen.takeoff, traffic.takeoff)
    return timer.getTime() + 5
end, nil, timer.getTime() + 10)
TEST:within(2400, "the tower sees it take off", function()
    return seen.takeoff > 0
end)
TEST:within(2400, "the tower sees it land", function()
    return seen.landing > 0
end)
TEST:at(100, "the tower gives it no orders", function()
    for _, flight in ipairs(airfields.fields[1].control.flights) do
        if flight.groupname == "Circuit" then
            return false
        end
    end
    return true
end)

-- What the tower thinks of players, if there are any.
local told = {}
timer.scheduleFunction(function()
    local tower = airfields.fields[1].control
    for _, flight in ipairs(tower and tower.flights or {}) do
        local ok, status = pcall(tower.GetFlightStatus, tower, flight)
        if ok and told[flight.groupname] ~= status then
            told[flight.groupname] = status
            TEST.note(string.format("TOWER %s: %s", flight.groupname, tostring(status)))
        end
    end
    return timer.getTime() + 5
end, nil, timer.getTime() + 10)

-- Carrier -----------------------------------------------------------------------------

local ship = carriers.ships[1]
local function movement()
    local unit = Unit.getByName("Carrier-1")
    local speed, ahead = unit:getVelocity(), unit:getPosition().x
    local heading = math.deg(math.atan2(ahead.z, ahead.x)) % 360
    return heading, math.sqrt(speed.x ^ 2 + speed.z ^ 2)
end
local function steams(course, least)
    return function()
        local heading, speed = movement()
        local off = math.abs((heading - course + 180) % 360 - 180)
        return off < 10 and speed > least,
            string.format("heading %03d, %.0f knots", heading, speed * 1.94384)
    end
end

TEST:at(250, "an idle carrier stays in its area", function()
    ship = carriers.ships[1]
    local _, speed = movement()
    return ship.order == "box" and speed < 9, string.format("%.0f knots", speed * 1.94384)
end)
timer.scheduleFunction(function()
    carriers:request(RECKONING.modules.carriers, carriers.ships[1])
end, nil, timer.getTime() + REQUEST)
TEST:within(RELEASE - 20, "it goes into the wind when asked", steams(270, 11))
timer.scheduleFunction(function()
    carriers.ships[1].requested_until = 0
end, nil, timer.getTime() + RELEASE)
timer.scheduleFunction(function()
    TEST:within(RETURN - RELEASE - 100, "it goes back afterwards", steams(90, 7))
end, nil, timer.getTime() + RELEASE + 60)
timer.scheduleFunction(function()
    Group.getByName("Hornet"):activate()
end, nil, timer.getTime() + RETURN)
TEST:within(RETURN + 900, "it turns for an aircraft that comes to land", function()
    local ready = timer.getTime() > RETURN and carriers.ships[1].order == "wind"
    local steaming, detail = steams(270, 11)()
    return ready and steaming, detail
end)
TEST:within(3500, "that aircraft lands on it", function()
    return landings["Hornet-1"] ~= nil, landings["Hornet-1"]
end)
