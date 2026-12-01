-- astar_carrier.lua
--
-- Flight operations for carriers and LHAs.
--
-- A carrier steams into the wind while its deck is needed: around the launches and
-- recoveries planned in the ATO, whenever aircraft are actually launching or inbound, or
-- when asked to from the F10 menu. In between it uses A* to regain sea room, so that the
-- next into-wind leg starts with enough safe water ahead of it, centred on its station.
--
-- With Moose's AIRBOSS the recovery windows stay AIRBOSS's. Its turn into the wind is
-- replaced, because it plots a straight leg 24 hours long without looking for land.

if not RETPATH then
    return
end

local dist = RETPATH.dist
local NM = RETPATH.NM
local KNOT = 0.514444

local TICK = 20               -- seconds
local MIN_SPEED = 4           -- knots
local MAX_SPEED = 30          -- knots
local MAX_OFF_WIND = 45       -- degrees, to line the wind up with an angled deck
local MAX_LEG = 35 * NM       -- longest into-wind leg to plan for
local LEG_MARGIN = 2 * NM
local DEFAULT_OPS = 30 * 60   -- leg to be ready for when nothing is planned
local LONGEST_OPS = 75 * 60   -- longer windows are split by a reposition
local MIN_INTO_WIND = 5 * 60  -- do not turn back out of the wind sooner than this
local LIVE_HOLD = 5 * 60      -- keep the deck open this long after the last aircraft
local DECK_TIMEOUT = 25 * 60  -- how long a player may sit on deck before it stops counting
local SOFT_LIMIT = 8 * 60     -- less safe water than this: move when the pattern is clear
local HARD_LIMIT = 150        -- less than this: move now
local PATTERN_RANGE = 9000
local PATTERN_CEILING = 1500
local INBOUND_CEILING = 4500
local LOITER_LEG = 2.5 * NM
local LOITER_SPEED = 10 * KNOT
local ARRIVED = 1500

RETPATH.carrier_options = {
    wind_over_deck = 25, -- knots
    inbound_range = 25,  -- nm
    lead = 5 * 60,       -- seconds
    airboss_ato_windows = false,
}

-- Into-wind course --------------------------------------------------------------------

-- Wind at deck height: the heading it comes from (radians) and its speed in knots.
function RETPATH.wind_at(x, y)
    local v = atmosphere.getWind({ x = x, y = 18, z = y })
    local speed = math.sqrt(v.x * v.x + v.z * v.z)
    local from = speed > 0 and math.atan2(-v.z, -v.x) or 0
    return from, speed / KNOT
end

-- Course (radians) and speed (knots) that put the wind down the landing area. Keep in
-- step with flight_ops_course() in pathingdata.py, which puts the BRC on the kneeboard.
function RETPATH.flight_ops_course(upwind, wind, deck_angle, wind_over_deck, max_speed)
    local angle = math.rad(deck_angle)
    local cross = wind_over_deck * math.sin(angle)
    local speed
    if wind > math.abs(cross) then
        speed = wind_over_deck * math.cos(angle) - math.sqrt(wind * wind - cross * cross)
    else
        speed = wind_over_deck - wind
    end
    speed = math.max(MIN_SPEED, math.min(max_speed, speed))
    if wind < 0.5 or math.abs(deck_angle) < 0.1 then
        return upwind, speed
    end
    local best, best_cross = 0, math.huge
    for offset = -MAX_OFF_WIND, MAX_OFF_WIND, 0.5 do
        local ship = math.rad(offset)
        local ax = -wind - speed * math.cos(ship)
        local ay = -speed * math.sin(ship)
        local deck = ship + angle
        local crosswind = math.abs(ax * math.sin(deck) - ay * math.cos(deck))
        if crosswind < best_cross - 1e-9 then
            best, best_cross = offset, crosswind
        end
    end
    return upwind + math.rad(best), speed
end

-- Controller --------------------------------------------------------------------------

local Carrier = {}
Carrier.__index = Carrier
RETPATH.Carrier = Carrier
RETPATH.carriers = {}

local function parse_windows(list)
    local windows = {}
    for _, text in ipairs(list or {}) do
        local start, stop = string.match(text, "^(%-?%d+):(%-?%d+)$")
        if start then
            windows[#windows + 1] = { start = tonumber(start), stop = tonumber(stop) }
        end
    end
    return windows
end

function Carrier.new(item)
    local unit = Unit.getByName(item.unit)
    if not unit or not unit:isExist() then
        return nil
    end
    local self = setmetatable({
        name = item.group,
        title = item.name or item.group,
        unit = unit,
        side = item.side == "blue" and coalition.side.BLUE or coalition.side.RED,
        kind = item.kind == "LHA" and "LHA" or "CV",
        deck_angle = tonumber(item.deckAngle) or 0,
        station = { x = tonumber(item.stationX), y = tonumber(item.stationY) },
        windows = parse_windows(item.windows),
        recoveries = parse_windows(item.recoveries),
        mode = "START",
        escorts = {},
        on_deck = {},
        live_until = -1,
        manual_until = -1,
        turns = 0,
    }, Carrier)
    local x, y = RETPATH.unit_xy(unit)
    if not self.station.x or not self.station.y then
        self.station = { x = x, y = y }
    end
    self.clearance = RETPATH.SHIP_KIND[self.kind].clearance
    self.min_depth = RETPATH.ship_min_depth(self.kind, x, y)
    local ok, desc = pcall(unit.getDesc, unit)
    local top = ok and desc and tonumber(desc.speedMax)
    self.max_speed = math.min(MAX_SPEED, top and top > 1 and top / KNOT or MAX_SPEED)
    local heading = RETPATH.unit_heading(unit)
    for _, name in ipairs(item.escorts or {}) do
        local offset = RETPATH.formation_offset(unit, heading, name)
        if offset then
            table.insert(self.escorts, { name = name, offset = offset })
        end
    end
    return self
end

function Carrier:alive()
    return self.unit and self.unit:isExist()
end

function Carrier:position()
    return RETPATH.unit_xy(self.unit)
end

-- Time-sliced work: only one plan at a time, the latest wins.
function Carrier:submit(what, fn, done)
    if self.job then
        self.job.cancelled = true
    end
    local job
    job = RETPATH.submit(self.name .. " " .. what, RETPATH.PRIORITY.CARRIER, fn, function(result)
        if self.job == job then
            self.job = nil
        end
        if self:alive() then
            done(result)
        end
    end)
    self.job = job
end

-- The profile is rebuilt whenever it is used, as the threats move.
function Carrier:profile(with_threats)
    local x, y = self:position()
    return RETPATH.naval_profile({
        clearance = self.clearance,
        min_depth = self.min_depth,
        start = { x = x, y = y },
        threats = with_threats and RETPATH.hostile_threats(self.side, "naval", self.name) or {},
        threat_weight = RETPATH.SHIP_KIND[self.kind].threat_weight,
    })
end

-- Course (radians) and speed (knots) for flight operations.
function Carrier:course()
    local x, y = self:position()
    local upwind, wind = RETPATH.wind_at(x, y)
    if self.airboss then
        -- Use AIRBOSS's own answer, so that the ship steers what Marshal announces.
        local want = self.airboss_wind or RETPATH.carrier_options.wind_over_deck
        local ok, heading, speed = pcall(self.airboss.GetHeadingIntoWind, self.airboss, want)
        if ok and type(heading) == "number" and type(speed) == "number"
            and heading == heading and speed == speed then
            return math.rad(heading), math.max(MIN_SPEED, math.min(self.max_speed, speed)), wind
        end
    end
    if wind < 0.5 then
        -- No wind: no reason to turn.
        local steady = self.axis or RETPATH.unit_heading(self.unit)
        return steady, math.min(self.max_speed, RETPATH.carrier_options.wind_over_deck), wind
    end
    local heading, speed = RETPATH.flight_ops_course(upwind, wind, self.deck_angle,
        RETPATH.carrier_options.wind_over_deck, self.max_speed)
    return heading, speed, wind
end

function Carrier:say(text)
    RETPATH.log(self.title .. ": " .. text)
    trigger.action.outTextForCoalition(self.side, self.title .. ": " .. text, 15)
end

-- Steer along points (the first is the current position). speed in m/s.
function Carrier:steer(points, speed)
    local x, y = self:position()
    points[1] = { x = x, y = y }
    local ahead = {}
    for i = 2, #points do
        ahead[#ahead + 1] = { x = points[i].x, y = points[i].y, speed = speed }
    end
    RETPATH.sail(self.name, ahead, speed)
    RETPATH.sail_formation(self.escorts, points, speed, self.kind, self.axis)
    self.route = points
    self.route_index = 2
    self.route_speed = speed
    self.turns = self.turns + 1
    RETPATH.draw(self.name, points, self.side)
    self:sync_airboss(points, speed)
end

-- Distance left on the current route.
function Carrier:remaining()
    if not self.route then
        return 0
    end
    local x, y = self:position()
    while self.route_index < #self.route do
        local a, b = self.route[self.route_index], self.route[self.route_index + 1]
        local passed = (x - a.x) * (b.x - a.x) + (y - a.y) * (b.y - a.y) > 0
        if not passed and dist(x, y, a.x, a.y) > 800 then
            break
        end
        self.route_index = self.route_index + 1
        if self.airboss then
            self.airboss.currentwp = math.min(self.route_index - 1, #self.airboss.waypoints)
        end
    end
    local next_point = self.route[self.route_index]
    local total = dist(x, y, next_point.x, next_point.y)
    for i = self.route_index + 1, #self.route do
        total = total + dist(self.route[i - 1].x, self.route[i - 1].y, self.route[i].x,
            self.route[i].y)
    end
    return total
end

-- Demand --------------------------------------------------------------------------------

local IGNORED_GROUPS = { "RescueHelo", "TankerS3", "AWACS", "E2D" }

local function ignored(name)
    for _, part in ipairs(IGNORED_GROUPS) do
        if string.find(name, part, 1, true) then
            return true
        end
    end
    return false
end

-- Look at the friendly aircraft around the ship.
function Carrier:sense(now)
    self.busy = false
    self.live_reason = nil
    local x, y = self:position()
    local range = RETPATH.carrier_options.inbound_range * NM
    local seen_on_deck = {}
    for _, category in ipairs({ Group.Category.AIRPLANE, Group.Category.HELICOPTER }) do
        for _, group in pairs(coalition.getGroups(self.side, category) or {}) do
            if group:isExist() and not ignored(group:getName()) then
                for _, unit in pairs(group:getUnits() or {}) do
                    if unit:isExist() then
                        self:sense_unit(unit, x, y, range, now, seen_on_deck)
                    end
                end
            end
        end
    end
    for name in pairs(self.on_deck) do
        if not seen_on_deck[name] then
            self.on_deck[name] = nil
        end
    end
    if self.live_reason then
        self.live_until = now + LIVE_HOLD
    end
end

function Carrier:sense_unit(unit, x, y, range, now, seen_on_deck)
    local p = unit:getPoint()
    local d = dist(x, y, p.x, p.z)
    if d > range then
        return
    end
    local name = unit:getName()
    if not unit:inAir() then
        -- Parked AI is launched on schedule. A player getting ready is live demand, until
        -- they have flown or have clearly just left the aircraft on deck.
        if d < 500 and unit:getPlayerName() then
            seen_on_deck[name] = true
            if self.on_deck[name] == nil then
                self.on_deck[name] = now
            end
            local since = self.on_deck[name]
            if since and now - since < DECK_TIMEOUT then
                self.live_reason = "aircraft on deck"
            end
        end
        return
    end
    if self.on_deck[name] ~= nil then
        self.on_deck[name] = false -- has flown: not waiting to launch any more
        seen_on_deck[name] = true
    end
    if d < PATTERN_RANGE and p.y < PATTERN_CEILING then
        self.busy = true
        self.live_reason = "aircraft in the pattern"
    elseif p.y < INBOUND_CEILING then
        local v = unit:getVelocity()
        local closing = -(v.x * (p.x - x) + v.z * (p.z - y)) / math.max(d, 1)
        if closing > 30 then
            self.live_reason = "aircraft inbound"
        end
    end
end

-- Whether the deck is needed now, until when, and why.
function Carrier:demand(now)
    local till, reason = -1, nil
    local function want(stop, why)
        if stop > now and stop > till then
            till, reason = stop, why
        end
    end
    for _, w in ipairs(self.windows) do
        if now >= w.start - RETPATH.carrier_options.lead then
            want(w.stop, "planned flight operations")
        end
    end
    want(self.manual_until, "flight operations requested")
    if self.live_until > now then
        want(now + DEFAULT_OPS / 2, self.live_reason or "aircraft nearby")
    end
    return till > now, till, reason
end

-- All windows still ahead, including AIRBOSS's, in mission seconds.
function Carrier:next_window(now)
    local best
    local function consider(start, stop)
        if start > now and (not best or start < best.start) then
            best = { start = start, stop = stop }
        end
    end
    for _, w in ipairs(self.windows) do
        consider(w.start, w.stop)
    end
    if self.airboss then
        local shift = now - timer.getAbsTime()
        for _, w in pairs(self.airboss.recoverytimes or {}) do
            if not w.OVER then
                consider(w.START + shift, w.STOP + shift)
            end
        end
    end
    return best
end

-- Into the wind ---------------------------------------------------------------------------

local OFF_WIND = { 0, -10, 10, -20, 20 }

-- Turn into the wind and stay on that course until `till`. With force the best leg
-- available is taken, however short.
function Carrier:turn_into_wind(till, reason, force)
    local now = timer.getTime()
    local heading, speed, wind = self:course()
    local mps = speed * KNOT
    local need = math.min(MAX_LEG, math.max(0, till - now) * mps + LEG_MARGIN)
    -- Enough for a useful recovery; less than this and it is better to move first.
    local useful = math.min(need, 12 * 60 * mps)
    local x, y = self:position()
    local extending = self.mode == "INTO_WIND"
    self:submit("into wind", function()
        local profile = self:profile(false)
        local best
        for _, off in ipairs(OFF_WIND) do
            -- In a calm any course will do, so there is no such thing as off wind.
            local course = heading + math.rad(wind < 0.5 and off * 4 or off)
            local room = RETPATH.sea_room(profile, x, y, course, need)
            if not best or room > best.room * 1.5 then
                best = { course = course, room = room }
            end
            if best.room >= need then
                break
            end
        end
        return best
    end, function(best)
        if not best then
            return
        end
        if best.room < useful and not force then
            if self.mode == "REPOSITION" then
                return -- already on the way to better water
            end
            self:reposition(nil, true)
            return
        end
        if best.room < 1000 then
            self:escape()
            return
        end
        local cx, cy = self:position()
        local leg = math.max(500, best.room - 500)
        self.axis = best.course
        self.mode = "INTO_WIND"
        self.urgent = false
        if not extending then
            self.into_wind_since = timer.getTime()
            self:say(string.format("turning into the wind, course %03d, %d knots (%s)",
                math.floor(math.deg(best.course) + 0.5) % 360, math.floor(speed + 0.5),
                reason or "flight operations"))
        end
        self.extended = timer.getTime()
        self:steer({
            { x = cx, y = cy },
            { x = cx + math.cos(best.course) * leg, y = cy + math.sin(best.course) * leg },
        }, mps)
    end)
end

-- Nowhere good to go: steam towards the most open water there is.
function Carrier:escape()
    local x, y = self:position()
    self:submit("escape", function()
        local profile = self:profile(false)
        local best
        for k = 0, 23 do
            local heading = k * math.pi / 12
            local room = RETPATH.sea_room(profile, x, y, heading, 15 * NM)
            if not best or room > best.room then
                best = { heading = heading, room = room }
            end
        end
        return best
    end, function(best)
        if not best or best.room < 500 then
            RETPATH.warn(self.name .. ": no safe water in any direction, holding")
            self.mode = "HOLD"
            self.hold_until = timer.getTime() + 300
            return
        end
        local leg = best.room * 0.8
        self.mode = "REPOSITION"
        self.urgent = true
        self:steer({
            { x = x, y = y },
            { x = x + math.cos(best.heading) * leg, y = y + math.sin(best.heading) * leg },
        }, 12 * KNOT)
    end)
end

-- Reposition --------------------------------------------------------------------------------

local ALONG = { 0.5, 0.75, 1, 0.25, 0 }
local ACROSS = { 0, 4, -4, 8, -8, 14, -14, 24, -24 }

-- Go to where the next into-wind leg should start. Urgent means the deck is needed now
-- and the only problem is running out of water.
function Carrier:reposition(window, urgent)
    local now = timer.getTime()
    local heading, speed = self:course()
    local mps = speed * KNOT
    local duration = DEFAULT_OPS
    local available = 45 * 60
    if window then
        duration = math.min(LONGEST_OPS, window.stop - window.start + RETPATH.carrier_options.lead)
        available = math.max(0, window.start - RETPATH.carrier_options.lead - now - 120)
    end
    if urgent then
        available = 0
    end
    local need = math.min(MAX_LEG, duration * mps + LEG_MARGIN)
    local transit = math.min(self.max_speed, 25) * KNOT
    local x, y = self:position()
    local fx, fy = math.cos(heading), math.sin(heading)
    local threats = RETPATH.hostile_threats(self.side, "naval", self.name)
    self:submit("reposition", function()
        local profile = self:profile(true)
        local candidates = {}
        local function consider(cx, cy)
            RETPATH.spend(1)
            if not profile.node(cx, cy) then
                return
            end
            local room = RETPATH.sea_room(profile, cx, cy, heading, need)
            if room < 2 * NM then
                return
            end
            local d = dist(x, y, cx, cy)
            -- Where the middle of the leg ends up relative to the station.
            local mx, my = cx + fx * room / 2, cy + fy * room / 2
            local late = math.max(0, d / transit - available) / 60
            local score = 12 * room / need
                - 0.2 * dist(mx, my, self.station.x, self.station.y) / NM
                - 2 * RETPATH.range_cost(mx, my, threats, 1)
                - 2 * RETPATH.range_cost(cx, cy, threats, 1)
                - (urgent and 0.35 or 0.1) * late
                - 0.05 * d / NM
            candidates[#candidates + 1] = { x = cx, y = cy, score = score, room = room }
        end
        for _, along in ipairs(ALONG) do
            for _, across in ipairs(ACROSS) do
                consider(self.station.x - fx * need * along - fy * across * NM,
                    self.station.y - fy * need * along + fx * across * NM)
            end
        end
        for _, back in ipairs({ 0.3, 0.6, 1 }) do
            for _, across in ipairs({ 0, 3, -3, 8, -8 }) do
                consider(x - fx * need * back - fy * across * NM,
                    y - fy * need * back + fx * across * NM)
            end
        end
        table.sort(candidates, function(a, b)
            return a.score > b.score
        end)
        for i = 1, math.min(3, #candidates) do
            local c = candidates[i]
            if dist(x, y, c.x, c.y) < ARRIVED then
                return { points = { { x = x, y = y }, { x = c.x, y = c.y } }, here = true }
            end
            local points = RETPATH.plan_ship({
                name = self.name,
                side = self.side,
                kind = self.kind,
                start = { x = x, y = y },
                goal = { x = c.x, y = c.y },
            })
            if points and #points >= 2 then
                return { points = points }
            end
        end
        return nil
    end, function(result)
        if not result then
            RETPATH.warn(self.name .. ": found no better water to move to")
            self:escape()
            return
        end
        self.axis = self.axis or heading
        self.positioned_for = window and window.start or nil
        self.urgent = urgent or false
        if result.here then
            self:loiter()
            return
        end
        local length = RETPATH.path_length(result.points)
        local pace = 14 * KNOT
        if urgent then
            pace = transit
        elseif available > 0 then
            pace = math.max(10 * KNOT, math.min(transit, length / available))
        else
            pace = transit
        end
        self.mode = "REPOSITION"
        if urgent then
            self:say("out of sea room, repositioning")
            self:pause_airboss(length / pace + 240)
        end
        self:steer(result.points, pace)
    end)
end

-- Wait in place, on a short racetrack across the wind.
function Carrier:loiter()
    local x, y = self:position()
    local heading = self:course()
    self.mode = "LOITER"
    self:submit("loiter", function()
        local profile = self:profile(false)
        for _, turn in ipairs({ 90, -90, 60, -60, 30, -30, 0, 180, 150, -150 }) do
            local course = heading + math.rad(turn)
            local tx, ty = x + math.cos(course) * LOITER_LEG, y + math.sin(course) * LOITER_LEG
            if profile.node(tx, ty)
                and RETPATH.sea_room(profile, x, y, course, LOITER_LEG) >= LOITER_LEG then
                return { x = tx, y = ty }
            end
        end
        return nil
    end, function(target)
        if not target then
            self:escape()
            return
        end
        self:steer({ { x = x, y = y }, target }, LOITER_SPEED)
    end)
end

-- Tick -----------------------------------------------------------------------------------------

-- Returns "hard" or "soft" when the current into-wind leg is running out, or nil.
function Carrier:running_out()
    if self.mode ~= "INTO_WIND" or not self.route_speed then
        return nil
    end
    local left = self:remaining() / math.max(self.route_speed, 1)
    if left < HARD_LIMIT then
        return "hard"
    elseif left < SOFT_LIMIT then
        return "soft"
    end
    return nil
end

-- Steam into the wind, moving first (or in between) when there is not enough water.
function Carrier:stay_into_wind(now, till, reason)
    if self.mode == "REPOSITION" and self.urgent then
        if self:remaining() < ARRIVED then
            self:turn_into_wind(till, reason, true)
        end
        return
    end
    if self.mode == "HOLD" and now < self.hold_until then
        return
    end
    if self.mode ~= "INTO_WIND" then
        if self.mode == "REPOSITION" and self.waited and now - self.waited < 60
            and self:remaining() > ARRIVED then
            return -- asked recently and there was not enough room here yet
        end
        self.waited = now
        self:turn_into_wind(till, reason)
        return
    end
    local left = self:running_out()
    if left and till - now > 60 then
        if now - (self.extended or 0) > 120 then
            -- The leg may have been plotted for a shorter time: see if it can go on.
            local x, y = self:position()
            local ahead = RETPATH.sea_room(self:profile(false), x, y, self.axis,
                self.route_speed * SOFT_LIMIT * 2)
            if ahead > self:remaining() + 2 * NM then
                self:turn_into_wind(till, reason, true)
                return
            end
        end
        local clear = not self.busy and not self:airboss_pattern_busy()
        if left == "hard" or clear then
            self:reposition(nil, true)
        end
    end
end

function Carrier:tick(now)
    self:sense(now)
    if self.job then
        return -- still thinking
    end
    if self:airboss_owns() then
        self:stay_into_wind(now, self:airboss_until(now), "AIRBOSS recovery")
        return
    end
    local need, till, reason = self:demand(now)
    if need then
        self:stay_into_wind(now, till, reason)
        return
    end
    if self.mode == "INTO_WIND" then
        local settled = now - (self.into_wind_since or 0) >= MIN_INTO_WIND
        local out = self:running_out()
        if out == "hard" or (not self.busy and (settled or out)) then
            self:reposition(self:next_window(now), false)
        end
    elseif self.mode == "REPOSITION" then
        if self:remaining() < ARRIVED then
            self:loiter()
        end
    elseif self.mode == "LOITER" then
        local window = self:next_window(now)
        if window and self.positioned_for ~= window.start then
            self:reposition(window, false)
        elseif self:remaining() < 1000 then
            self:turn_racetrack()
        end
    elseif self.mode ~= "HOLD" or now >= self.hold_until then
        self:reposition(self:next_window(now), false)
    end
end

-- The other end of the racetrack.
function Carrier:turn_racetrack()
    local back = self.route[1]
    local x, y = self:position()
    self.mode = "LOITER"
    self:steer({ { x = x, y = y }, { x = back.x, y = back.y } }, LOITER_SPEED)
end

-- AIRBOSS ------------------------------------------------------------------------------------------

function Carrier:airboss_owns()
    local ab = self.airboss
    return ab ~= nil and (ab.turnintowind or ab:IsRecovering() or ab:IsPaused()) and true or false
end

function Carrier:airboss_pattern_busy()
    local ab = self.airboss
    return ab ~= nil and ab.Qpattern ~= nil and #ab.Qpattern > 0
end

-- When the current or next AIRBOSS window ends, in mission seconds.
function Carrier:airboss_until(now)
    local stop
    local abs = timer.getAbsTime()
    local first
    for _, w in pairs(self.airboss.recoverytimes or {}) do
        if not w.OVER and w.STOP > abs and (not first or w.START < first) then
            first, stop = w.START, w.STOP
        end
    end
    if not stop then
        return now + DEFAULT_OPS
    end
    return now + (stop - abs)
end

-- Tell AIRBOSS where the ship is going, for its ETA, turn calls and standstill check.
function Carrier:sync_airboss(points, speed)
    local ab = self.airboss
    if not ab then
        return
    end
    local waypoints = {}
    for _, p in ipairs(points) do
        local coord = COORDINATE:New(p.x, 0, p.y)
        coord:SetVelocity(speed)
        waypoints[#waypoints + 1] = coord
    end
    ab.waypoints = waypoints
    ab.currentwp = 1
end

function Carrier:pause_airboss(duration)
    local ab = self.airboss
    if ab and ab:IsRecovering() then
        -- Always with a duration: without one the bundled AIRBOSS calls a method that
        -- does not exist.
        ab:RecoveryPause(math.floor(duration))
    end
end

function Carrier:attach_airboss(ab)
    self.airboss = ab
    ab.retpath = self
    local carrier = self

    function ab.CarrierTurnIntoWind(instance, _time, vdeck, _uturn)
        local now = timer.getTime()
        carrier.airboss_wind = vdeck and vdeck / KNOT or nil
        instance.Creturnto = instance:GetCoordinate()
        instance.turnintowind = true
        instance.detour = true
        if carrier.mode == "INTO_WIND" then
            carrier.mode = "START" -- AIRBOSS may want a different wind over the deck
        end
        carrier:stay_into_wind(now, carrier:airboss_until(now), "AIRBOSS recovery")
        return instance
    end

    function ab.CarrierResumeRoute(instance, _coord)
        instance.turnintowind = false
        instance.detour = false
        carrier.airboss_wind = nil
        if carrier:alive() and RETPATH.unit_speed(carrier.unit) < 0.3 and not carrier.job then
            carrier.mode = "START" -- standing still: plan afresh
        end
        return instance
    end

    function ab._PatrolRoute(instance)
        return instance
    end

    -- Routes AIRBOSS issued before this point call these by name when they complete.
    if not RETPATH.airboss_resume then
        RETPATH.airboss_resume = AIRBOSS._ResumeRoute
        AIRBOSS._ResumeRoute = function(group, instance, coord)
            if instance and instance.retpath then
                return instance:CarrierResumeRoute(coord)
            end
            return RETPATH.airboss_resume(group, instance, coord)
        end
        RETPATH.airboss_passing = AIRBOSS._PassingWaypoint
        AIRBOSS._PassingWaypoint = function(group, instance, i, final)
            if instance and instance.retpath then
                return nil
            end
            return RETPATH.airboss_passing(group, instance, i, final)
        end
    end

    if RETPATH.carrier_options.airboss_ato_windows then
        self:add_ato_windows()
    end
end

-- Add the recoveries planned in the ATO to AIRBOSS's own windows.
function Carrier:add_ato_windows()
    local ab = self.airboss
    local abs, now = timer.getAbsTime(), timer.getTime()
    local case = 1
    for _, w in pairs(ab.recoverytimes) do
        case = w.CASE or case -- day or night was already decided by the airboss plugin
        break
    end
    for _, r in ipairs(self.recoveries) do
        local start, stop = abs + math.max(60, r.start - now), abs + r.stop - now
        local free = stop - start > 300
        for _, w in pairs(ab.recoverytimes) do
            if start < w.STOP + 600 and stop > w.START - 600 then
                free = false
            end
        end
        if free then
            ab:AddRecoveryWindow(start - abs, stop - abs, case, nil, true,
                RETPATH.carrier_options.wind_over_deck, true)
            RETPATH.log(string.format("%s: added recovery window from the ATO, +%d to +%d min",
                self.title, math.floor(r.start / 60), math.floor(r.stop / 60)))
        end
    end
end

-- F10 menu ------------------------------------------------------------------------------------------

local menus = {}

function Carrier:add_menu()
    menus[self.side] = menus[self.side]
        or missionCommands.addSubMenuForCoalition(self.side, "Carrier operations")
    local menu = missionCommands.addSubMenuForCoalition(self.side, self.title, menus[self.side])
    missionCommands.addCommandForCoalition(self.side, "Request flight ops (30 min)", menu, function()
        self.manual_until = timer.getTime() + DEFAULT_OPS
        self:say("flight operations approved for 30 minutes")
    end)
    missionCommands.addCommandForCoalition(self.side, "End requested flight ops", menu, function()
        self.manual_until = -1
        self:say("flight operations request ended")
    end)
    missionCommands.addCommandForCoalition(self.side, "Report status", menu, function()
        self:say(self:status())
    end)
end

local MODE_TEXT = {
    START = "under way",
    INTO_WIND = "into the wind",
    REPOSITION = "repositioning",
    LOITER = "on station",
    HOLD = "holding position",
}

function Carrier:status()
    if not self:alive() then
        return "no contact"
    end
    local now = timer.getTime()
    local heading, speed = self:course()
    local text = string.format("%s, heading %03d at %d knots. Flight ops course %03d, %d knots.",
        MODE_TEXT[self.mode],
        math.floor(math.deg(RETPATH.unit_heading(self.unit)) + 0.5) % 360,
        math.floor(RETPATH.unit_speed(self.unit) / KNOT + 0.5),
        math.floor(math.deg(heading) + 0.5) % 360, math.floor(speed + 0.5))
    local window = self:next_window(now)
    if window then
        text = text .. string.format(" Next window in %d min.",
            math.max(0, math.floor((window.start - now) / 60)))
    end
    return text
end

-- Start ----------------------------------------------------------------------------------------------

function RETPATH.start_carriers(items)
    for _, item in pairs(items or {}) do
        local carrier = Carrier.new(item)
        if carrier then
            RETPATH.carriers[carrier.name] = carrier
            local ab = AirbossInstances and AirbossInstances[item.unit]
            if ab then
                carrier:attach_airboss(ab)
            end
            carrier:add_menu()
        end
    end
    timer.scheduleFunction(function(_, now)
        for name, carrier in pairs(RETPATH.carriers) do
            if not carrier:alive() then
                RETPATH.carriers[name] = nil
            else
                local ok, err = pcall(carrier.tick, carrier, now)
                if not ok then
                    env.error("RETPATH: " .. name .. ": " .. tostring(err))
                end
            end
        end
        return now + TICK
    end, nil, timer.getTime() + 1)
end
