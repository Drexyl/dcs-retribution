-- A controller for Blue's players, with MOOSE's AWACS.
--
-- Players check in with the F10 menu. The controller then gives them a station, pictures,
-- bogey dope and declarations, and assigns targets to them.
--
-- MOOSE's AWACS usually launches an aircraft and fighters of an airwing. Here the
-- controller sits in the AWACS flights that the campaign has planned, on their frequency
-- and with their callsign. There is no service before one of them is on its way, and it
-- ends when the last one is shot down or lands. The controller sees what these aircraft
-- and the other radars of the side see, and never sends AI fighters.
--
-- MOOSE itself isn't changed, only the objects that are created here are.

RECKONING.awacs = {}

local awacs = RECKONING.awacs

local BLUE = coalition.side.BLUE
local LOOK_INTERVAL = 30
-- In meters. MOOSE uses the same height for its own aircraft.
local ON_STATION_HEIGHT = 3000
-- In nautical miles.
local AREA_RADIUS = 60
local CONTROL_RADIUS = 200
local STATION_RADIUS = 10
local STATION_BEHIND_FRONT = 30

local function is_on_station(name)
    local group = Group.getByName(name)
    local unit = group and group:isExist() and group:getUnit(1)
    return unit and unit:isExist() and unit:inAir() and unit:getPoint().y > ON_STATION_HEIGHT
end

--- The middle of the fighting, and the heading from Blue towards Red.
local function area()
    local fronts = RECKONING.data.fronts or {}
    if #fronts > 0 then
        local x, y = 0, 0
        for _, front in ipairs(fronts) do
            x, y = x + front.x / #fronts, y + front.y / #fronts
        end
        -- With several fronts, it is the one closest to the middle of them.
        local closest, closest_distance
        for _, front in ipairs(fronts) do
            local distance = (front.x - x) ^ 2 + (front.y - y) ^ 2
            if not closest or distance < closest_distance then
                closest, closest_distance = front, distance
            end
        end
        return { x = closest.x, y = closest.y }, math.rad(closest.heading)
    end
    -- Without a front, it is halfway between the closest two bases.
    local best, blue, red
    for _, a in pairs(RECKONING.data.bases or {}) do
        for _, b in pairs(RECKONING.data.bases or {}) do
            if a.side == BLUE and b.side == coalition.side.RED then
                local distance = (a.x - b.x) ^ 2 + (a.y - b.y) ^ 2
                if not best or distance < best then
                    best, blue, red = distance, a, b
                end
            end
        end
    end
    if not best then
        return nil
    end
    return { x = (blue.x + red.x) / 2, y = (blue.y + red.y) / 2 },
        math.atan2(red.y - blue.y, red.x - blue.x)
end

-- MOOSE asks these for the aircraft that the controller sits in.
local seat = {
    GetGroup = function()
        return awacs.flight and GROUP:FindByName(awacs.flight.group)
    end,
    GetCoordinate = function(self)
        local group = self:GetGroup()
        return group and group:GetCoordinate()
    end,
    GetState = function()
        return "Airborne"
    end,
}

-- MOOSE wants an airwing to launch aircraft from. It never uses this one.
local no_airwing = {
    SetUsingOpsAwacs = function() end,
    RemoveUsingOpsAwacs = function() end,
}

--- Takes the place of MOOSE's own voice, so that calls of other modules wait for these.
local function voice(flight, callsign)
    return {
        SetCoordinate = function() end,
        PlayTextExt = function(_, text)
            if RECKONING.radio:has_voice() then
                RECKONING.radio:say({
                    side = BLUE,
                    from = callsign,
                    text = text,
                    frequency = flight.frequency,
                    modulation = flight.modulation,
                    voice_only = true,
                })
            end
        end,
    }
end

--- Starts the service without an aircraft or a group on the ground of MOOSE's own.
local function begin(self)
    self.ControlZone = ZONE_RADIUS:New(
        "FEZ-" .. self.AOName,
        self.OpsZone:GetVec2(),
        UTILS.NMToMeters(self.ControlZoneRadius)
    )
    self.ZoneSet = SET_ZONE:New()
    self.ZoneSet:AddZone(self.ControlZone)
    self.RejectZoneSet = SET_ZONE:New()
    self.AwacsFG = seat
    self.AwacsInZone, self.AwacsReady = true, true
    self:_StartIntel(seat:GetGroup())
    self:_NewRadioEntry(
        string.format(
            self.gettext:GetEntry("SUNRISE", self.locale),
            self.callsigntxt,
            self.callsigntxt
        ),
        nil,
        0,
        false,
        true,
        false,
        false,
        true
    )
    self.sunrisedone = true
    self:__CheckRadioQueue(-10)
    self:__Started(-5)
    self:__Status(-LOOK_INTERVAL)
end

function awacs:open(flight)
    local middle, heading = area()
    if not middle then
        return
    end
    self.flight = flight
    local callsign = string.match(flight.callsign or "", "%a+") or "Magic"
    self.count = (self.count or 0) + 1
    local suffix = self.count > 1 and " " .. self.count or ""
    local behind = UTILS.NMToMeters(STATION_BEHIND_FRONT)
    local ops = ZONE_RADIUS:New("Area" .. suffix, middle, UTILS.NMToMeters(AREA_RADIUS))
    local station = ZONE_RADIUS:New("Station" .. suffix, {
        x = middle.x - math.cos(heading) * behind,
        y = middle.y - math.sin(heading) * behind,
    }, UTILS.NMToMeters(STATION_RADIUS))
    -- MOOSE looks this one up by its name.
    _DATABASE:AddZone(station:GetName(), station)

    local service = AWACS:New(
        "AWACS " .. callsign .. suffix,
        no_airwing,
        BLUE,
        "None",
        nil,
        ops,
        station:GetName(),
        flight.frequency,
        flight.modulation
    )
    service.GCI = true
    service.ControlZoneRadius = CONTROL_RADIUS
    service.callsigntxt = callsign
    -- Bearings and distances are from the bullseye.
    service:SetBullsEyeAlias("Bullseye")
    service:SetAICAPDetails(nil, 0)
    service.AwacsSRS = voice(flight, callsign)
    service.SuppressScreenOutput = RECKONING.radio:has_voice()
        and not RECKONING.option("textWithVoice")
    -- Otherwise MOOSE would let every group of the side report what it sees.
    local names = RECKONING.airpicture:sources(BLUE)
    service.DetectionSet = SET_GROUP:New():FilterFunction(function(group)
        return names[group:GetName()] ~= nil
    end)
    service.onafterStart = function(this)
        begin(this)
    end
    self.service = service
    service:Start()
    RECKONING.log:info("%s controls on %.3f", callsign, flight.frequency)
end

function awacs:close()
    local service = self.service
    self.service, self.flight = nil, nil
    for _, menus in pairs(service.clientmenus:GetDataTable()) do
        menus.basemenu:Remove()
    end
    service.AwacsInZone = false
    service.clientset:FilterStop()
    service:Stop()
end

function awacs:look()
    if self.flight and is_on_station(self.flight.group) then
        return
    end
    local next_flight
    for _, flight in ipairs(self.flights) do
        if not next_flight and is_on_station(flight.group) then
            next_flight = flight
        end
    end
    if self.service then
        local callsign, lost = self.service.callsigntxt, self.flight
        self:close()
        if RECKONING.alert:has_players(BLUE) then
            RECKONING.radio:say({
                side = BLUE,
                from = "Air defence command",
                text = callsign .. " is off the air."
                    .. (next_flight and " Check in with the other AWACS." or ""),
                frequency = lost.frequency,
                modulation = lost.modulation,
                priority = 80,
            })
        end
    end
    if next_flight then
        self:open(next_flight)
    end
end

RECKONING.module({
    name = "awacs",
    enabled = function()
        return RECKONING.option("blueAwacs") == true
    end,
    start = function(self)
        awacs.flights = {}
        for _, flight in ipairs(RECKONING.data.awacs or {}) do
            if flight.side == BLUE then
                table.insert(awacs.flights, flight)
            end
        end
        if #awacs.flights == 0 then
            RECKONING.log:info("Blue has no AWACS")
            return
        end
        self:every(LOOK_INTERVAL, function()
            awacs:look()
        end, 1)
    end,
    stop = function()
        if awacs.service then
            awacs:close()
        end
    end,
})
