-- Airfields that players use: weather and runway information (ATIS) and a tower.
--
-- The campaign lists the airfields where players start, land or may divert to
-- (RECKONING.data.airfields). MOOSE's ATIS writes the reports. With SRS they are read out
-- on the airfield's ATIS frequency, over and over while a player of that side is flying.
-- Without SRS, and also with it, players can ask for them in the F10 menu.
--
-- MOOSE's FLIGHTCONTROL runs the tower. It clears players to taxi, take off and land in
-- turn. It would give orders to AI aircraft too, and replace the routes that the campaign
-- gave them, so here it only gets to see the players. The AI's take-offs and landings are
-- counted as traffic that players have to wait for.
--
-- MOOSE's ATC_GROUND isn't used, because it destroys the aircraft of players who taxi too
-- fast or leave the taxiway. Players who are too fast get a warning here.

RECKONING.airfields = { fields = {}, warned = {} }

local airfields = RECKONING.airfields

-- An ATIS report takes most of a minute to read.
local ATIS_INTERVAL = 75
-- In meters per second. About 35 knots.
local TAXI_SPEED = 18
local TAXI_INTERVAL = 5
local WARN_AGAIN = 30
local CAPTURE_INTERVAL = 30
-- How far from the middle of an airfield aircraft count as being on it, in meters.
local FIELD_RADIUS = 5000
-- AI aircraft that come down within this distance and height are about to land.
local FINAL_DISTANCE = 12000
local FINAL_HEIGHT = 700
local TRAFFIC_AGE = 10
-- Entries for one page of the menu. DCS shows ten.
local PAGE = 9

local function players_of(side)
    return coalition.getPlayers(side) or {}
end

local function is_ours(field)
    local base = AIRBASE:FindByName(field.airbase)
    return base ~= nil and base:GetCoalition() == field.side
end

-- ATIS --------------------------------------------------------------------------------

--- Creates the ATIS of an airfield. It isn't started, so it does nothing by itself.
local function new_atis(field)
    local atis = ATIS:New(field.airbase, field.atis.frequency, field.atis.modulation)
    if not atis then
        return nil
    end
    if field.tower then
        atis:SetTowerFrequencies({ field.tower.frequency })
    end
    if field.tacan then
        atis:SetTACAN(field.tacan)
    end
    for _, ils in ipairs(field.ils or {}) do
        atis:AddILS(ils.frequency, ils.runway)
    end
    -- MOOSE would play sound files that the mission doesn't have.
    atis.useSRS = true
    atis._ShouldTransmit = function()
        return #players_of(field.side) > 0 and is_ours(field)
    end
    local report = atis.onafterReport
    atis.onafterReport = function(self, from, event, to, text)
        self.reckoning_text = text
        report(self, from, event, to, text)
    end
    return atis
end

--- Reads the reports out over SRS.
local function start_reading(field)
    local atis = field.atis_service
    atis:SetSRS()
    atis:SetQueueUpdateTime(ATIS_INTERVAL)
    -- MOOSE's own queue would stop for good after an error.
    atis.msrsQ = {
        NewTransmission = function(_, text)
            if RECKONING.radio:has_voice() then
                RECKONING.radio:say({
                    side = field.side,
                    from = field.name .. " information",
                    text = text,
                    frequency = field.atis.frequency,
                    modulation = field.atis.modulation,
                    voice_only = true,
                })
            end
        end,
        SetTransmitOnlyWithPlayers = function() end,
    }
    atis:Start()
end

--- What the ATIS of an airfield says now.
function airfields:report(field)
    if not is_ours(field) then
        return field.name .. " is no longer ours."
    end
    local atis = field.atis_service
    atis.reckoning_text = nil
    -- A report that is only shown doesn't have to be read out as well.
    local queue = atis.msrsQ
    if queue then
        atis.msrsQ = { NewTransmission = function() end }
    end
    RECKONING.guard("ATIS " .. field.name, atis.Broadcast, atis)
    atis.msrsQ = queue
    local text = atis.reckoning_text
    if not text then
        return "There is no information for " .. field.name .. "."
    end
    return string.format(
        "%s\nATIS %.3f MHz%s",
        string.gsub(text, ";", ""),
        field.atis.frequency,
        field.tower and string.format(", tower %.3f MHz", field.tower.frequency) or ""
    )
end

function airfields:start_atis(module)
    local count = { 0, 0 }
    for _, field in ipairs(self.fields) do
        local ok, atis = RECKONING.guard("ATIS " .. field.name, new_atis, field)
        if ok and atis then
            field.atis_service = atis
            if RECKONING.radio:has_voice() then
                RECKONING.guard("ATIS " .. field.name, start_reading, field)
            end
            local page = math.floor(count[field.side] / PAGE)
            count[field.side] = count[field.side] + 1
            RECKONING.menus:command(
                module,
                field.side,
                page == 0 and "Airfield information" or "Airfield information " .. page + 1,
                field.name,
                function()
                    trigger.action.outTextForCoalition(field.side, self:report(field), 40)
                end
            )
        end
    end
end

-- Tower -------------------------------------------------------------------------------

local function player_in(group)
    for _, unit in ipairs(group and group:GetUnits() or {}) do
        local object = unit:GetDCSObject()
        if object and object:isExist() and object:getPlayerName() then
            return true
        end
    end
    return false
end

local function is_on_runway(field, unit)
    local point = unit:getPoint()
    for _, runway in pairs(field.runways) do
        if runway.zone and runway.zone:IsVec2InZone({ x = point.x, y = point.z }) then
            return true
        end
    end
    return false
end

local function distance_to(field, point)
    return math.sqrt((point.x - field.x) ^ 2 + (point.z - field.y) ^ 2)
end

--- The aircraft of a flight without players. FLIGHTCONTROL knows about the others, and
--- counts a player's wingmen with the player.
local function ai_units(group)
    local units = group:isExist() and group:getUnits() or {}
    for _, unit in ipairs(units) do
        if unit:getPlayerName() then
            return {}
        end
    end
    return units
end

--- How many AI flights are landing at an airfield and taking off from it.
function airfields:traffic(field)
    local now = timer.getTime()
    if field.traffic and now - field.traffic.time < TRAFFIC_AGE then
        return field.traffic
    end
    local traffic = { time = now, landing = 0, takeoff = 0 }
    for _, category in ipairs({ Group.Category.AIRPLANE, Group.Category.HELICOPTER }) do
        for _, group in ipairs(coalition.getGroups(field.side, category) or {}) do
            local landing, takeoff = false, false
            for _, unit in ipairs(ai_units(group)) do
                local point = unit:getPoint()
                local distance = distance_to(field, point)
                if not unit:isActive() then
                    -- It isn't there yet.
                elseif unit:inAir() then
                    local height = point.y - land.getHeight({ x = point.x, y = point.z })
                    landing = landing
                        or distance < FINAL_DISTANCE
                            and height < FINAL_HEIGHT
                            and unit:getVelocity().y < -1
                elseif distance < FIELD_RADIUS and is_on_runway(field, unit) then
                    -- One that broke down there mustn't close the airfield.
                    takeoff = takeoff or UNIT:Find(unit):GetVelocityMPS() > 5
                end
            end
            traffic.landing = traffic.landing + (landing and 1 or 0)
            traffic.takeoff = traffic.takeoff + (takeoff and 1 or 0)
        end
    end
    field.traffic = traffic
    return traffic
end

function airfields:open_tower(module, field)
    local tower =
        FLIGHTCONTROL:New(field.airbase, field.tower.frequency, field.tower.modulation)
    if not tower then
        return
    end
    -- It would draw them for both sides.
    tower:SetMarkHoldingPattern(false)
    -- Two may land at a time, also while somebody takes off.
    tower:SetLimitLanding(2, 1)
    if field.atis_service then
        tower:SetATIS(field.atis_service)
    end

    local function speak(from, text)
        if RECKONING.radio:has_voice() then
            RECKONING.radio:say({
                side = field.side,
                from = from,
                text = tower:_GetTextForSpeech(text),
                frequency = field.tower.frequency,
                modulation = field.tower.modulation,
                voice_only = true,
            })
        end
    end
    tower.TransmissionTower = function(self, text, flight, delay)
        self.Tlastmessage = timer.getAbsTime() + (delay or 0)
        module:after(delay or 0.1, function()
            if not field.closed then
                speak(self.alias, text)
                self:TextMessageToFlight(text, flight, 15)
            end
        end)
    end
    tower.TransmissionPilot = function(self, text, flight)
        self.Tlastmessage = timer.getAbsTime()
        local player = flight:_GetPlayerData()
        if player and player.myvoice then
            speak("Pilot", text)
        end
    end
    tower._CreateFlightGroup = function(self, group)
        if group and group:GetCoalition() == field.side and player_in(group) then
            return FLIGHTCONTROL._CreateFlightGroup(self, group)
        end
    end
    -- MOOSE offers every player every tower, also the enemy's.
    tower._CreatePlayerMenu = function(self, flight, menu)
        if flight.group:GetCoalition() == field.side and not field.closed then
            return FLIGHTCONTROL._CreatePlayerMenu(self, flight, menu)
        end
    end
    tower.CountFlights = function(self, status, group_status, ai)
        local count = FLIGHTCONTROL.CountFlights(self, status, group_status, ai)
        if group_status ~= nil or ai == false then
            return count
        end
        local traffic = airfields:traffic(field)
        if status == nil or status == FLIGHTCONTROL.FlightStatus.LANDING then
            count = count + traffic.landing
        end
        if status == nil or status == FLIGHTCONTROL.FlightStatus.TAKEOFF then
            count = count + traffic.takeoff
        end
        return count
    end
    -- Stopping it doesn't stop this, which would go on to clear players to land.
    tower.onbeforeStatusUpdate = function(self)
        return not field.closed and FLIGHTCONTROL.onbeforeStatusUpdate(self)
    end
    tower:Start()
    field.control = tower
end

--- Lets go of the players that a tower was handling, so that others can take them. The
--- same as when they abort their approach themselves.
local function dismiss(field)
    local control, flights = field.control, {}
    for _, flight in ipairs(control.flights) do
        flights[#flights + 1] = flight
    end
    for _, flight in ipairs(flights) do
        trigger.action.outTextForGroup(
            flight.group:GetID(),
            field.name .. " Tower is closed. The airfield is no longer ours.",
            20
        )
        if flight.stack then
            flight.stack.flightgroup, flight.stack = nil, nil
        end
        flight.Tholding = nil
        control:_RemoveFlight(flight)
        if flight:IsInbound() or flight:IsHolding() or flight:IsLanding() then
            flight:Cruise()
            flight.currbase = nil
        end
    end
end

--- An airfield that the enemy took has no tower any more, also if it is taken back.
function airfields:close_lost_towers()
    for _, field in ipairs(self.fields) do
        if field.control and not field.closed and not is_ours(field) then
            field.closed = true
            field.control:Stop()
            RECKONING.guard("Tower " .. field.name, dismiss, field)
            for _, player in ipairs(players_of(field.side)) do
                local flight = _DATABASE:GetOpsGroup(player:getGroup():getName())
                if flight then
                    flight:_UpdateMenu(0.5)
                end
            end
        end
    end
end

--- Players who were there before the towers opened.
function airfields:welcome_players()
    for side = 1, 2 do
        for _, player in ipairs(players_of(side)) do
            local group = GROUP:Find(player:getGroup())
            for _, field in ipairs(self.fields) do
                if field.control and field.side == side and group then
                    field.control:_CreateFlightGroup(group)
                    break
                end
            end
        end
    end
end

function airfields:watch_taxiing()
    local now = timer.getTime()
    for _, field in ipairs(self.fields) do
        for _, unit in ipairs(players_of(field.side)) do
            local name = unit:getName()
            if
                unit:isExist()
                and unit:getDesc().category == Unit.Category.AIRPLANE
                and not unit:inAir()
                and distance_to(field, unit:getPoint()) < FIELD_RADIUS
                and UNIT:Find(unit):GetVelocityMPS() > TAXI_SPEED
                and not is_on_runway(field, unit)
                and now - (self.warned[name] or -WARN_AGAIN) >= WARN_AGAIN
            then
                self.warned[name] = now
                trigger.action.outTextForGroup(
                    unit:getGroup():getID(),
                    field.name .. " Tower: slow down, you are taxiing too fast.",
                    10
                )
            end
        end
    end
end

RECKONING.module({
    name = "airfields",
    enabled = function()
        local control = RECKONING.option("airfieldControl", "Off")
        return #(RECKONING.data.airfields or {}) > 0
            and (RECKONING.option("atis", true) or control ~= "Off")
    end,
    start = function(self)
        for _, field in ipairs(RECKONING.data.airfields) do
            local base = AIRBASE:FindByName(field.airbase)
            if base then
                field.runways = base:GetRunways()
                table.insert(airfields.fields, field)
            end
        end
        if RECKONING.option("atis", true) then
            airfields:start_atis(self)
        end
        local control = RECKONING.option("airfieldControl", "Off")
        if control == "Off" then
            return
        end
        if control ~= "Taxi speed warnings" then
            for _, field in ipairs(airfields.fields) do
                if field.tower and #field.runways > 0 then
                    RECKONING.guard(
                        "Tower " .. field.name, airfields.open_tower, airfields, self, field
                    )
                end
            end
            airfields:welcome_players()
            self:every(CAPTURE_INTERVAL, function()
                airfields:close_lost_towers()
            end)
        end
        self:every(TAXI_INTERVAL, function()
            airfields:watch_taxiing()
        end)
    end,
    stop = function()
        for _, field in ipairs(airfields.fields) do
            if field.control and not field.closed then
                field.control:Stop()
            end
            if field.atis_service then
                field.atis_service:Stop()
            end
        end
    end,
})
