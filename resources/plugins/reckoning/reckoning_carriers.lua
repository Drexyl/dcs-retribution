-- Carriers turn into the wind to launch and recover aircraft, and go back afterwards.
--
-- The mission file sends every carrier straight into the wind, which is also what happens
-- without this script. The campaign has checked that there is room for the ships along
-- that course (RECKONING.data.carriers), so they only ever go up and down this lane:
-- into the wind at the speed that aircraft need when somebody wants to use the deck, and
-- back toward the start when nobody does.
--
-- A carrier stays on course for the launches and recoveries that the campaign planned,
-- while aircraft are close by and low, while a player sits on the deck, and for half an
-- hour if a player asks for it in the F10 menu.
--
-- Carriers that MOOSE's AIRBOSS steers are left alone.

RECKONING.carriers = { ships = {} }

local carriers = RECKONING.carriers

local LOOK_INTERVAL = 20
-- A group of ships needs this long to turn around and get up to speed, in seconds.
local TURN_TIME = 420
-- For how long a player's request holds.
local REQUEST_TIME = 1800
-- Aircraft within this distance and height want to land, or have just taken off.
local PATTERN_DISTANCE = 18000
local PATTERN_HEIGHT = 1300
local DECK_DISTANCE = 250
-- After the last aircraft, in case of a bolter.
local LINGER = 300
-- Without anything to do, a carrier goes up and down this part of its lane, in meters.
local BOX_LENGTH = 12000
local BOX_SPEED = 6
local RETURN_SPEED = 10
-- If there is too little sea ahead, it launches with less wind over the deck instead of
-- turning away halfway. It doesn't go slower than this, in m/s, and only changes its
-- speed if that makes a difference.
local SLOWEST = 5
local SPEED_CHANGE = 1.5
-- How close to an end of the lane it turns.
local MARGIN = 1500

local function ship_of(ship)
    local unit = Unit.getByName(ship.unit)
    return unit and unit:isExist() and unit or nil
end

--- How far up its lane a carrier is, in meters.
local function progress(ship, unit)
    local point = unit:getPoint()
    local dx, dy = ship.finish.x - ship.start.x, ship.finish.y - ship.start.y
    return ((point.x - ship.start.x) * dx + (point.z - ship.start.y) * dy) / ship.length
end

--- The ship's beacons, as the mission file switches them on.
local function beacon_commands(ship)
    local group = GROUP:FindByName(ship.group)
    local template = group and group:GetTemplate()
    local points = template and template.route and template.route.points
    local task = points and points[1] and points[1].task
    local found = {}
    for _, entry in pairs(task and task.params and task.params.tasks or {}) do
        local action = entry.params and entry.params.action
        if action and string.find(action.id or "", "^Activate") then
            found[#found + 1] = action
        end
    end
    return found
end

function carriers:steer(module, ship, unit, target, speed)
    local here = unit:getPoint()
    local function point(place, action)
        return {
            type = "Turning Point",
            action = action or "Turning Point",
            x = place.x,
            y = place.y,
            alt = 0,
            alt_type = "BARO",
            speed = speed,
            speed_locked = true,
            ETA_locked = false,
            task = { id = "ComboTask", params = { tasks = {} } },
        }
    end
    unit:getGroup():getController():setTask({
        id = "Mission",
        params = { route = { points = { point({ x = here.x, y = here.z }), point(target) } } },
    })
    -- Ships can lose their beacons with a new route.
    module:after(5, function()
        local group = Group.getByName(ship.group)
        if group and group:isExist() then
            for _, command in ipairs(ship.beacons) do
                group:getController():setCommand(command)
            end
        end
    end)
end

local function heading_text(ship)
    local magnetic = (ship.course - UTILS.GetMagneticDeclination()) % 360
    local degrees = math.floor(magnetic + 0.5) % 360
    return string.format("%03d", degrees == 0 and 360 or degrees)
end

local function clock_text(time)
    local clock = (timer.getTime0() + time) % 86400
    return string.format("%02d:%02d", math.floor(clock / 3600), math.floor(clock / 60) % 60)
end

function carriers:call(ship, text)
    if #(coalition.getPlayers(ship.side) or {}) == 0 then
        return
    end
    RECKONING.radio:say({
        side = ship.side,
        from = ship.name,
        text = text,
        frequency = ship.frequency,
        modulation = ship.modulation,
        priority = 60,
    })
end

--- Whether aircraft of its side are at the ship.
local function deck_is_busy(ship, unit)
    local center = unit:getPoint()
    for _, category in ipairs({ Group.Category.AIRPLANE, Group.Category.HELICOPTER }) do
        for _, group in ipairs(coalition.getGroups(ship.side, category) or {}) do
            for _, aircraft in ipairs(group:isExist() and group:getUnits() or {}) do
                local point = aircraft:getPoint()
                local dx, dz = point.x - center.x, point.z - center.z
                local distance = math.sqrt(dx * dx + dz * dz)
                if not aircraft:isActive() then
                    -- It isn't there yet.
                elseif aircraft:inAir() then
                    if distance < PATTERN_DISTANCE and point.y < PATTERN_HEIGHT then
                        return true
                    end
                elseif distance < DECK_DISTANCE and aircraft:getPlayerName() then
                    return true
                end
            end
        end
    end
    return false
end

--- The planned launch or recovery that is on, or starts within the given time.
local function planned(ship, now, ahead)
    for _, window in ipairs(ship.windows) do
        if now >= window.from - ahead and now <= window.to then
            return window
        end
    end
    return nil
end

local function next_window(ship, now)
    for _, window in ipairs(ship.windows) do
        if window.from > now then
            return window
        end
    end
    return nil
end

--- How far up its lane a carrier may be while it has nothing to do. If the lane is short,
--- there must be enough of it left for the next time that the deck is needed.
local function box_length(ship, now)
    local length = math.min(BOX_LENGTH, ship.length - MARGIN)
    local coming = next_window(ship, now)
    if coming then
        local needed = (coming.to - coming.from + TURN_TIME) * ship.speed + MARGIN
        length = math.min(length, ship.length - needed)
    end
    return math.max(length, 2 * MARGIN)
end

--- What the carrier should do: "wind", "back" or "box".
function carriers:decide(ship, unit, now)
    if deck_is_busy(ship, unit) then
        ship.busy_until = now + LINGER
    end
    local busy = now < (ship.busy_until or 0)
    local wanted = busy
        or now < (ship.requested_until or 0)
        or planned(ship, now, TURN_TIME) ~= nil
    local along = progress(ship, unit)
    if wanted then
        if along < ship.length - MARGIN then
            -- With no sea left, a carrier went back only a moment ago.
            if not ship.out_of_room or busy or along < ship.length / 2 then
                ship.out_of_room = false
                return "wind"
            end
        elseif busy or planned(ship, now, 0) then
            -- Better to stop at the end of the lane than to turn under somebody's gear,
            -- or away from the wind while others are still to come.
            return ship.order or "wind"
        else
            ship.out_of_room = true
        end
        return "back"
    end
    ship.out_of_room = false
    if along > box_length(ship, now) then
        return "back"
    elseif along < MARGIN or ship.order == "box" then
        return "box"
    end
    return "back"
end

--- How fast to go into the wind, so that the lane lasts as long as the deck is needed.
function carriers:speed_for_wind(ship, unit, now)
    local window = planned(ship, now, TURN_TIME)
    local last = math.max(ship.requested_until or 0, window and window.to or 0)
    if last <= now then
        return ship.speed
    end
    local ahead = ship.length - MARGIN - progress(ship, unit)
    return math.min(ship.speed, math.max(SLOWEST, ahead / (last - now)))
end

function carriers:look_at(module, ship)
    local unit = ship_of(ship)
    if not unit then
        return
    end
    local now = timer.getTime()
    local order = self:decide(ship, unit, now)
    local speed = order == "wind" and self:speed_for_wind(ship, unit, now)
    if order == ship.order then
        if
            speed
            and math.abs(speed - ship.steaming) > SPEED_CHANGE
            -- One that waits at the end of its lane has nowhere to go.
            and progress(ship, unit) < ship.length - MARGIN
        then
            ship.steaming = speed
            self:steer(module, ship, unit, ship.finish, speed)
        end
        return
    end
    local before = ship.order
    ship.order = order
    RECKONING.log:detail("%s: %s", ship.name, order)
    if order == "wind" then
        ship.steaming = speed
        self:steer(module, ship, unit, ship.finish, speed)
        if before ~= nil then
            self:call(
                ship,
                "99, Mother is turning into the wind, B R C "
                    .. heading_text(ship)
                    .. ". Ready deck in five minutes."
            )
        end
    elseif order == "back" then
        self:steer(module, ship, unit, ship.start, RETURN_SPEED)
        if before == "wind" then
            self:call(ship, "99, Mother is turning out of the wind. The deck is closed.")
        end
    else
        self:steer(module, ship, unit, ship.finish, BOX_SPEED)
    end
end

function carriers:describe(ship)
    local unit = ship_of(ship)
    if not unit then
        return ship.name .. " has been sunk."
    end
    local now = timer.getTime()
    local lines = {}
    if ship.order == "wind" then
        lines[1] = string.format("%s is steaming into the wind.", ship.name)
    else
        lines[1] = string.format("%s is not into the wind. The deck is closed.", ship.name)
    end
    lines[2] = string.format("BRC %s magnetic", heading_text(ship))
    if ship.frequency then
        lines[#lines + 1] = string.format("Radio %.3f MHz", ship.frequency)
    end
    if ship.tacan then
        lines[#lines + 1] = "TACAN " .. ship.tacan
    end
    if now < (ship.requested_until or 0) then
        lines[#lines + 1] = "Into the wind until " .. clock_text(ship.requested_until)
    end
    local current, coming = planned(ship, now, 0), next_window(ship, now)
    if current then
        lines[#lines + 1] = "Deck in use until " .. clock_text(current.to)
    end
    if coming then
        lines[#lines + 1] = string.format(
            "Next planned launch or recovery: %s to %s",
            clock_text(coming.from),
            clock_text(coming.to)
        )
    end
    return table.concat(lines, "\n")
end

function carriers:request(module, ship)
    if not ship_of(ship) then
        trigger.action.outTextForCoalition(ship.side, self:describe(ship), 10)
        return
    end
    local now = timer.getTime()
    ship.requested_until = now + REQUEST_TIME
    ship.out_of_room = false
    if ship.order == "wind" then
        self:call(ship, "Roger. We stay into the wind for 30 minutes, B R C " .. heading_text(ship) .. ".")
    else
        self:look_at(module, ship)
        if ship.order ~= "wind" then
            self:call(ship, "Negative, we are out of sea room and have to go back first.")
        end
    end
end

RECKONING.module({
    name = "carriers",
    enabled = function()
        return #(RECKONING.data.carriers or {}) > 0 and RECKONING.option("carriers", true)
    end,
    start = function(self)
        for _, ship in ipairs(RECKONING.data.carriers) do
            if ship_of(ship) and RECKONING.claims:claim(ship.group, "carriers") then
                local dx, dy = ship.finish.x - ship.start.x, ship.finish.y - ship.start.y
                ship.length = math.sqrt(dx * dx + dy * dy)
                ship.beacons = beacon_commands(ship)
                table.insert(carriers.ships, ship)
                RECKONING.menus:command(self, ship.side, "Carriers", ship.name .. ": status", function()
                    trigger.action.outTextForCoalition(ship.side, carriers:describe(ship), 20)
                end)
                RECKONING.menus:command(
                    self,
                    ship.side,
                    "Carriers",
                    ship.name .. ": turn into the wind for 30 minutes",
                    function()
                        carriers:request(self, ship)
                    end
                )
            end
        end
        self:every(LOOK_INTERVAL, function()
            for _, ship in ipairs(carriers.ships) do
                carriers:look_at(self, ship)
            end
        end)
    end,
})
