-- Photo reconnaissance.
--
-- Players work the camera themselves with MOOSE's TARS: start the film from the F10
-- menu, fly over the target straight and level, and bring the film home. Flights
-- without players take their pictures on the way past what they were sent to.
--
-- Pictures only count if they come home. Those of an aircraft that is still flying when
-- the mission ends count as well if no player flies it, because the campaign lands it.

RECKONING.recon = { film = {} }

local recon = RECKONING.recon

local LOOK_INTERVAL = 5
-- Slower than this, in m/s, an aircraft that touched down has landed. The deck of a
-- carrier at full speed moves too.
local LANDED_SPEED = 20
-- Of MOOSE's TARS, in seconds. Its own defaults take a minute and a half.
local LANDING_DELAY, DEBRIEF_DELAY = 5, 10
-- What is looked at is a little above the ground, so that the ground doesn't hide it.
local EYE_LEVEL = 5

local BY_PILOT = "Worked by the pilot on reconnaissance flights"
local ANY_AIRCRAFT = "Worked by the pilot in any suitable aircraft"

-- For aircraft that TARS doesn't know.
local PLANE_CAMERA = {
    minAlt = 60, maxAlt = 9000, maxRoll = 15, maxPitch = 20, fov = 60, duration = 400,
    offset = math.rad(40), overlap = 0.25, min_interval = 3,
}
local HELICOPTER_CAMERA = {
    minAlt = 20, maxAlt = 1200, maxRoll = 35, maxPitch = 25, fov = 40, duration = 400,
    offset = math.rad(12), overlap = 0.5, min_interval = 5,
}

local function distance_to_leg(x, y, a, b)
    local dx, dy = b.x - a.x, b.y - a.y
    local length = dx * dx + dy * dy
    local t = length > 0 and ((x - a.x) * dx + (y - a.y) * dy) / length or 0
    t = math.max(0, math.min(1, t))
    return math.sqrt((x - a.x - t * dx) ^ 2 + (y - a.y - t * dy) ^ 2)
end

--- How far a place is from the photo run of a flight.
function recon:distance_to_run(points, x, y)
    local nearest = math.huge
    for i = 1, math.max(1, #points - 1) do
        nearest = math.min(nearest, distance_to_leg(x, y, points[i], points[i + 1] or points[i]))
    end
    return nearest
end

--- Remembers that something was photographed. The film is lost with the aircraft.
function recon:expose(unit_name, side, id)
    local film, unit = self.film[unit_name], Unit.getByName(unit_name)
    if not film or film.object ~= unit.id_ then
        -- The same name can belong to a new aircraft.
        film = { side = side, pictures = {}, count = 0, object = unit.id_ }
        self.film[unit_name] = film
    end
    film.by_player = unit:getPlayerName() ~= nil
    if not film.pictures[id] then
        film.count = film.count + 1
    end
    -- A later picture shows the later damage.
    local count = RECKONING.intel:count(id)
    if film.pictures[id] ~= count then
        film.pictures[id] = count
        RECKONING.results:mark_changed()
    end
    return film
end

--- Calls f with the id of every enemy site and base for which in_view(x, y) is true.
function recon:each_in_view(side, in_view, f)
    for _, places in ipairs({ RECKONING.data.sites or {}, RECKONING.data.bases or {} }) do
        for id, place in pairs(places) do
            -- Off-map bases have a place on the map, but nothing is there.
            local is_there = place.kind ~= "OFF_MAP"
            if is_there and place.side ~= side and place.side ~= 0 and in_view(place.x, place.y) then
                f(id)
            end
        end
    end
end

--- Calls f with the id of everything within the range of a camera.
function recon:each_in_range(side, at, range, f)
    self:each_in_view(side, function(x, y)
        if (x - at.x) ^ 2 + (y - at.z) ^ 2 > range ^ 2 then
            return false
        end
        local ground = land.getHeight({ x = x, y = y })
        return land.isVisible(at, { x = x, y = ground + EYE_LEVEL, z = y })
    end, f)
end

--- Takes the pictures of an aircraft whose camera works by itself.
function recon:look(flight, unit)
    local at, range = unit:getPoint(), flight.recon.range
    if self:distance_to_run(flight.recon.points, at.x, at.z) > range then
        return
    end
    self:each_in_range(flight.side, at, range, function(id)
        self:expose(unit:getName(), flight.side, id)
    end)
end

--- The film of an aircraft is safe. Its side gets to see the pictures.
function recon:develop(unit_name)
    local film, unit = self.film[unit_name], Unit.getByName(unit_name)
    if not film then
        return
    end
    self.film[unit_name] = nil
    if unit and unit.id_ ~= film.object then
        -- Taken by an earlier aircraft of that name, which never came home.
        return
    end
    local new = 0
    for id, count in pairs(film.pictures) do
        RECKONING.results:add_photo(film.side, id, count)
        if RECKONING.intel:show(film.side, id, "assessed", "photos") then
            new = new + 1
        end
    end
    RECKONING.radio:say({
        side = film.side,
        from = "Intelligence",
        text = string.format(
            "Reconnaissance film is in. %d places photographed, %d of them new to us.",
            film.count,
            new
        ),
    })
end

function recon:lose(unit_name)
    if self.film[unit_name] then
        RECKONING.log:detail("The film of %s is lost", unit_name)
        self.film[unit_name] = nil
        RECKONING.results:mark_changed()
    end
end

local function has_stopped(unit)
    if unit:inAir() then
        return false
    end
    local v = unit:getVelocity()
    return v.x ^ 2 + v.y ^ 2 + v.z ^ 2 < LANDED_SPEED ^ 2
end

-- Players -------------------------------------------------------------------------

--- Adds the site of everything on a TARS picture to the film.
local function expose_picture(tars, session, targets)
    local unit, params = session.unit, tars.parameters[session.type]
    local seen = {}
    for name, target in pairs(targets) do
        local group = target:IsInstanceOf("UNIT") and target:GetGroup()
        local id = RECKONING.intel.by_static[name]
            or group and RECKONING.intel.by_group[group:GetName()]
        if id then
            seen[id] = true
        end
    end
    -- TARS doesn't see wrecks, bases and buildings of the map.
    local steady = math.abs(unit:GetRoll() or 0) < params.maxRoll
        and math.abs(unit:GetPitch() or 0) < params.maxPitch
    local flight = (RECKONING.data.flights or {})[unit:GetGroup():GetName()]
    if steady and flight and flight.recon then
        -- Their flight plan is made for this. The cameras of TARS see from less than a
        -- mile to a few miles, and a helicopter's nothing at all from low altitude.
        recon:each_in_range(session.coa, unit:GetVec3(), flight.recon.range, function(id)
            seen[id] = true
        end)
    end
    local at = session:_OffsetCalc(unit, params, 0)
    if steady and at.alt > params.minAlt and at.alt < params.maxAlt then
        local a, b, shift = session:_CalcFootprint(params, math.max(at.alt, 1))
        at = session:_OffsetCalc(unit, params, shift)
        recon:each_in_view(session.coa, function(x, y)
            return TARS_SESSION.isInEllipse(x, y, at.x, at.z, a, b, at.rad)
        end, function(id)
            seen[id] = true
        end)
    end
    for id in pairs(seen) do
        recon:expose(session.objectName, session.coa, id)
    end
end

--- Creates MOOSE's TARS, set up for this campaign.
function recon:create_tars(module)
    -- Otherwise TARS keeps scores, with messages to everyone.
    local scoring = TARS.mooseScoring
    TARS.mooseScoring = false
    local tars = TARS:New("en")
    TARS.mooseScoring = scoring
    tars.landingDelay, tars.debriefDelay = LANDING_DELAY, DEBRIEF_DELAY
    tars.targetNameFilter = { enabled = false, keywords = {} }
    tars.filmLimitEnabled = false
    tars.detectStatics = true
    -- An empty text is part of every type's name.
    tars.statics = { farps = true, captureExceptions = true, captureExceptionsList = { "" } }

    local planned = function(name)
        local flight = (RECKONING.data.flights or {})[name]
        return flight ~= nil and flight.task == "Recon"
    end
    function tars:_MatchRecoNameFilter(name)
        return planned(name) or RECKONING.option("cameras") == ANY_AIRCRAFT
    end
    function tars:CheckIfRecon(unit)
        local group = unit and unit:GetGroup()
        if group and planned(group:GetName()) and self.parameters[unit:GetTypeName()] then
            -- The campaign sent them, whatever else they carry.
            return true
        end
        return TARS.CheckIfRecon(self, unit)
    end
    function tars:CreateInstance(unit)
        local session = TARS.CreateInstance(self, unit)
        function session:FindTargets()
            local targets = TARS_SESSION.FindTargets(self)
            module:run(expose_picture, tars, self, targets)
            return targets
        end
        function session:_CalcInterval(of, params)
            local interval = TARS_SESSION._CalcInterval(self, of, params)
            if planned(of:GetGroup():GetName()) then
                -- Theirs cover a circle, not only what is ahead. Leave no gaps.
                return math.min(interval, LOOK_INTERVAL)
            end
            return interval
        end
        return session
    end
    return tars
end

--- Gives a player on a reconnaissance flight the camera without having to ask for it.
function recon:equip(tars, dcs_unit, player)
    local unit = UNIT:FindByName(dcs_unit:getName())
    if not unit then
        return
    end
    local type_name = dcs_unit:getTypeName()
    if not tars.parameters[type_name] then
        local is_helicopter = dcs_unit:getGroup():getCategory() == Group.Category.HELICOPTER
        local params = UTILS.DeepCopy(is_helicopter and HELICOPTER_CAMERA or PLANE_CAMERA)
        params.name = type_name .. " camera"
        tars.parameters[type_name] = params
    end
    tars.reconTypes[type_name] = true
    -- In pictures, of which planned flights take more than TARS expects.
    tars.parameters[type_name].duration =
        math.max(tars.parameters[type_name].duration, PLANE_CAMERA.duration)
    tars:AddBaseMenu(unit, player)
    local menu = tars.groundMenus[player]
    if not menu then
        return
    end
    if not menu.approved then
        menu.approved = true
        tars:_MenuRemoveValidation(player)
    end
    if dcs_unit:inAir() and not tars:GetInstance(dcs_unit:getName()) then
        -- Started in the air, or before the scripts did.
        tars:CreateInstance(unit)
        tars:_MenuAddFilmControls(player)
        trigger.action.outTextForGroup(
            dcs_unit:getGroup():getID(),
            "Camera ready. Start the film from the F10 menu before the target, and stay "
                .. "straight and level over it.",
            15
        )
    end
end

--- Brings in the films of players who landed, and drops those of players who left.
--
-- Doesn't wait for events: DCS also sends them if only another member of the crew leaves,
-- and TARS then forgets the aircraft.
function recon:check_players(tars)
    local home, lost = {}, {}
    for name, film in pairs(self.film) do
        if film.by_player then
            local unit = Unit.getByName(name)
            if not unit or unit.id_ ~= film.object or not unit:getPlayerName() then
                -- Whoever leaves in flight leaves the film behind.
                lost[#lost + 1] = name
            elseif has_stopped(unit) then
                local moose_unit = tars and UNIT:FindByName(name)
                if not tars or moose_unit and tars:IsNearAlliedBase(moose_unit) then
                    home[#home + 1] = name
                end
            end
        end
    end
    for _, name in ipairs(lost) do
        self:lose(name)
    end
    for _, name in ipairs(home) do
        self:develop(name)
    end
end

--- Stops the film of a player who landed with it running. TARS waits for the pilot.
function recon:stop_after_landing(tars)
    for name, session in pairs(tars.instances) do
        local unit = Unit.getByName(name)
        if session.capturing and session.wasCapturing and unit and has_stopped(unit) then
            tars:StopCapture(session)
        end
    end
end

-- The module ----------------------------------------------------------------------

RECKONING.module({
    name = "recon",
    enabled = function()
        if RECKONING.option("cameras") == ANY_AIRCRAFT then
            return true
        end
        for _, flight in pairs(RECKONING.data.flights or {}) do
            if flight.recon then
                return true
            end
        end
        return false
    end,
    start = function(self)
        local by_hand = RECKONING.option("cameras", BY_PILOT)
        by_hand = by_hand == BY_PILOT or by_hand == ANY_AIRCRAFT
        local tars = by_hand and recon:create_tars(self) or nil
        recon.tars = tars

        local flights = {}
        for name, flight in pairs(RECKONING.data.flights or {}) do
            if flight.recon then
                flights[#flights + 1] = { name = name, data = flight }
            end
        end
        table.sort(flights, function(a, b)
            return a.name < b.name
        end)

        self:every(LOOK_INTERVAL, function()
            for _, flight in ipairs(flights) do
                local group = Group.getByName(flight.name)
                for _, unit in ipairs(group and group:isExist() and group:getUnits() or {}) do
                    local player = unit:getPlayerName()
                    if by_hand and flight.data.players then
                        if player then
                            recon:equip(tars, unit, player)
                        end
                    elseif unit:isActive() and unit:inAir() then
                        recon:look(flight.data, unit)
                    elseif recon.film[unit:getName()] and has_stopped(unit) then
                        recon:develop(unit:getName())
                    end
                end
            end
            if tars then
                recon:stop_after_landing(tars)
            end
            recon:check_players(tars)
        end)

        local function lost(event)
            local unit = event.initiator
            local ok, name = pcall(function()
                return unit and unit:getName()
            end)
            if ok and name then
                recon:lose(name)
            end
        end
        for _, id in ipairs({
            world.event.S_EVENT_DEAD,
            world.event.S_EVENT_CRASH,
            world.event.S_EVENT_UNIT_LOST,
            world.event.S_EVENT_PILOT_DEAD,
            world.event.S_EVENT_EJECTION,
        }) do
            self:on(id, lost)
        end
        self:on(world.event.S_EVENT_LAND, function(event)
            local unit = event.initiator
            local film = unit and unit.getName and recon.film[unit:getName()]
            if film and not (unit.getPlayerName and unit:getPlayerName()) then
                recon:develop(unit:getName())
            end
        end)
    end,
})

--- Films that are still on their way home, except those that players have to land with.
-- An aircraft that is gone without having been lost was taken off the map at home.
function recon:on_the_way()
    local films = {}
    for name, film in pairs(self.film) do
        if not film.by_player or (not self.tars and Unit.getByName(name)) then
            films[#films + 1] = film
        end
    end
    return films
end
