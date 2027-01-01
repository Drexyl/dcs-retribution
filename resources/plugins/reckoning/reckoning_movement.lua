-- Looks after the ways of convoys, cargo ships and fleets.
--
-- The campaign plans every route on its map of land and sea (game/theater/pathing.py).
-- Here the routes meet the real terrain:
--
--   * Ships: before they get there, each leg is checked for land and shallow water. If
--     there is any, MOOSE's Core.Astar looks for a way around it.
--   * Convoys and ships that stop where they shouldn't: first Core.Astar looks for a way
--     around whatever is ahead, then a convoy goes to the nearest road and takes it from
--     there. If nothing helps, their side is told, once.
--
-- DCS keeps driving them. A group only gets a new route if something is wrong with the
-- one it has, and keeps its rules of engagement and other options. That is why this
-- doesn't use MOOSE's ARMYGROUP and NAVYGROUP, which take a group over completely.
--
-- RECKONING.data.movers lists the groups; see reckoningdata.py. A group that another
-- module or plugin moves is left alone.

RECKONING.movement = { movers = {}, reports = 0 }

local movement = RECKONING.movement

-- Seconds.
local INTERVAL = 5 -- between two looks. A few groups are looked at each time
local ROUND = 60 -- in which every group is looked at once
local PATIENCE = 180 -- standing still for this long means stuck
local UNDER_FIRE = 600 -- vehicles that are attacked scatter and stop for a while
local TRY_AGAIN = 900 -- after everything has failed

-- Metres.
local MOVED = 30 -- less than this counts as standing still
local HELPED = 300 -- this far from where it was stuck, a group is on its way again
local ARRIVED = { road = 400, sea = 1500 } -- how close counts as having been there
local NEARLY = 1500 -- a convoy that stops this close to its destination has arrived
local AHEAD = 2000 -- how far a way around something on land may be
local BLOCKED = 80 -- around whatever was in the way
local SOUNDING = 250 -- between two places where the depth is measured
local HARBOUR = 3000 -- shallow water this close to either end of a route is a port
local DRAUGHT = 12
local STEEPEST = 0.35 -- metres up for each metre forward
-- MOOSE compares every place with every other, so a finer grid costs a lot.
-- Each of these has about 200: the first finds long ways around, the second passages.
local GRIDS = { { steps = 12, width = 1 }, { steps = 20, width = 0.45 } }
local LEGS = 8 -- of a ship's route, checked at each look

-- Plugins that only tell a group when to use its radar and weapons.
local DOES_NOT_MOVE_THEM = { skynetiads = true }

local WATER = land.SurfaceType.WATER

local function distance(a, b)
    return math.sqrt((a.x - b.x) ^ 2 + (a.y - b.y) ^ 2)
end

local function between(a, b, share)
    return { x = a.x + (b.x - a.x) * share, y = a.y + (b.y - a.y) * share }
end

local function distance_to_line(point, a, b)
    local dx, dy = b.x - a.x, b.y - a.y
    local length = dx * dx + dy * dy
    local share = 0
    if length > 0 then
        share = ((point.x - a.x) * dx + (point.y - a.y) * dy) / length
        share = math.max(0, math.min(1, share))
    end
    return distance(point, between(a, b, share))
end

local function living_units(name)
    local group = Group.getByName(name)
    local units = {}
    if group and group:isExist() then
        for _, unit in ipairs(group:getUnits() or {}) do
            if unit:isExist() and unit:getLife() >= 1 then
                units[#units + 1] = unit
            end
        end
    end
    return units
end

local function place_of(unit)
    local position = unit:getPoint()
    return { x = position.x, y = position.z }
end

--- Where the unit is that has got furthest. An immobilised one may be left behind.
local function foremost(units, goal)
    local best, closest = nil, math.huge
    for _, unit in ipairs(units) do
        local place = place_of(unit)
        local away = goal and distance(place, goal) or 0
        if away < closest then
            best, closest = place, away
        end
    end
    return best
end

-- Terrain ----------------------------------------------------------------------------

local function is_deep(point)
    if land.getSurfaceType(point) ~= WATER then
        return false
    end
    if not land.getSurfaceHeightWithSeabed then
        return true
    end
    local ok, _, depth = pcall(land.getSurfaceHeightWithSeabed, point)
    -- Some maps have no seabed. There the depth is 0 everywhere.
    return not ok or not depth or depth <= 0 or depth >= DRAUGHT
end

--- Whether a ship can go straight from a to b.
-- @param is_port whether shallow water in a place is all right, optional
local function is_deep_all_the_way(a, b, is_port)
    local steps = math.max(1, math.ceil(distance(a, b) / SOUNDING))
    for i = 0, steps do
        local place = between(a, b, i / steps)
        if not is_deep(place) and not (is_port and is_port(place)) then
            return false
        end
    end
    return true
end

local function is_drivable(a, b)
    local steps = math.max(1, math.ceil(distance(a, b) / 50))
    local last = land.getHeight(a)
    for i = 1, steps do
        local place = between(a, b, i / steps)
        local kind = land.getSurfaceType(place)
        if kind == WATER or kind == land.SurfaceType.SHALLOW_WATER then
            return false
        end
        local height = land.getHeight(place)
        if math.abs(height - last) > STEEPEST * distance(a, b) / steps then
            return false
        end
        last = height
    end
    return true
end

--- Looks for a way on one grid. See find_way.
local function search(grid, a, b, surfaces, passable, avoid)
    local length = distance(a, b)
    local cell = length / grid.steps
    local start, goal = COORDINATE:NewFromVec2(a), COORDINATE:NewFromVec2(b)
    local astar = ASTAR:New()
    astar:SetStartCoordinate(start)
    astar:SetEndCoordinate(goal)
    -- MOOSE asks this for each place of the grid, which takes a while to make.
    astar.CheckValidSurfaceType = function(...)
        RECKONING.breathe()
        return ASTAR.CheckValidSurfaceType(...)
    end
    -- A little longer than the way.
    astar:CreateGrid(surfaces, length * grid.width, cell * 2, cell, cell)
    -- The two ends, wherever the grid is.
    astar:AddNodeFromCoordinate(start)
    astar:AddNodeFromCoordinate(goal)
    astar:SetValidNeighbourFunction(function(one, other)
        -- MOOSE asks this tens of thousands of times.
        RECKONING.breathe()
        local p = { x = one.coordinate.x, y = one.coordinate.z }
        local q = { x = other.coordinate.x, y = other.coordinate.z }
        if distance(p, q) > cell * 1.5 then
            return false
        end
        for _, place in ipairs(avoid or {}) do
            if distance_to_line(place, p, q) < BLOCKED then
                return false
            end
        end
        return passable(p, q)
    end)
    local path = astar:GetPath()
    -- MOOSE starts and ends at the closest places it has, which may be others.
    if
        not path
        or #path < 2
        or path[1].coordinate:Get2DDistance(start) > 1
        or path[#path].coordinate:Get2DDistance(goal) > 1
    then
        return nil
    end
    local way = {}
    for i = 2, #path do
        way[#way + 1] = { x = path[i].coordinate.x, y = path[i].coordinate.z }
    end
    return way
end

--- A way from a to b, with MOOSE's pathfinder. Takes long, see RECKONING.breathe.
-- @param passable whether a group can go straight from one place to another
-- @param avoid a list of places to stay away from
-- @return the places in between and b, or nil.
function movement:find_way(a, b, surfaces, passable, avoid)
    if distance(a, b) < 1 then
        return nil
    end
    for _, grid in ipairs(GRIDS) do
        local way = search(grid, a, b, surfaces, passable, avoid)
        if way then
            return way
        end
    end
    return nil
end

-- Routes -----------------------------------------------------------------------------

--- Gives a group a new route.
-- @param way the places to go to before the rest of the old route, may be empty
function movement:send(mover, way, first_action)
    local group = GROUP:FindByName(mover.name)
    -- Somebody may have taken it while this looked for a way.
    if not group or not self:may_move(mover.name) then
        return false
    end
    -- Nor did it stand still meanwhile.
    local here = foremost(living_units(mover.name), mover.points[mover.next])
    if not here then
        return false
    end
    local speed = mover.speed * 3.6
    local points = {}
    local function add(place, action)
        local coordinate = COORDINATE:NewFromVec2(place)
        if mover.is_ship then
            points[#points + 1] = coordinate:WaypointNaval(speed, 0)
        else
            points[#points + 1] = coordinate:WaypointGround(speed, action)
        end
    end
    add(here, first_action or "On Road")
    for _, place in ipairs(way) do
        add(place, "Off Road")
    end
    for i = mover.next, #mover.points do
        add(mover.points[i], "On Road")
    end
    group:Route(points, 1)
    mover.rerouted = mover.rerouted + 1
    return true
end

--- The place where a ship reaches deep water. DCS may take the port itself for land.
local function outside_port(port, other)
    local length = distance(port, other)
    for away = 0, math.min(HARBOUR, length), SOUNDING do
        local place = length > 0 and between(port, other, away / length) or port
        if is_deep(place) then
            return away > 0 and place or port
        end
    end
    return port
end

local function port_check(mover)
    local finish = mover.points[#mover.points]
    return function(place)
        return land.getSurfaceType(place) ~= land.SurfaceType.LAND
            and math.min(distance(place, mover.start), distance(place, finish)) < HARBOUR
    end
end

--- Checks the next leg of a ship's route, one at a time.
-- @return true if there was something to check.
function movement:sound_ahead(mover)
    local i = mover.sounded + 1
    if i > #mover.points then
        return false
    end
    local a, b = mover.points[i - 1] or mover.start, mover.points[i]
    mover.sounded = i
    local is_port = port_check(mover)
    -- A fleet sails the same legs again and again.
    local leg = string.format("%.0f %.0f %.0f %.0f", a.x, a.y, b.x, b.y)
    local way = mover.legs[leg]
    if way == nil then
        way = {}
        local from = i == 1 and outside_port(a, b) or a
        local to = i == #mover.points and outside_port(b, a) or b
        if not is_deep_all_the_way(from, to, is_port) then
            way = self:find_way(from, to, { WATER }, function(p, q)
                return is_deep_all_the_way(p, q, is_port)
            end)
            if way then
                if from ~= a then
                    table.insert(way, 1, from)
                end
                if to == b then
                    way[#way] = nil
                end
                RECKONING.log:info("%s goes around land or shallow water", mover.name)
            else
                way = {}
                RECKONING.log:warn(
                    "%s: land or shallow water ahead, and no way around it",
                    mover.name
                )
            end
        end
        mover.legs[leg] = way
    end
    if #way == 0 then
        return true
    end
    for offset, place in ipairs(way) do
        table.insert(mover.points, i + offset - 1, place)
    end
    mover.sounded = i + #way
    if mover.next > i then
        mover.next = mover.next + #way
    end
    mover.changed = true
    return true
end

--- Where a convoy meets the road again behind whatever stopped it.
local function road_ahead(here, goal)
    local road = land.findPathOnRoads("roads", here.x, here.y, goal.x, goal.y)
    for _, point in ipairs(road or {}) do
        local away = distance(point, here)
        if away >= AHEAD then
            return away < 2 * AHEAD and { x = point.x, y = point.y } or nil
        end
    end
    return distance(here, goal) < 2 * AHEAD and goal or nil
end

local function nearest_road(here)
    local x, y = land.getClosestPointOnRoads("roads", here.x, here.y)
    return x and y and { x = x, y = y } or nil
end

-- What to try, in this order. Each returns true if the group got a new route.
local remedies = {}

function remedies.go_around(mover, here)
    local goal = mover.points[mover.next]
    if mover.is_ship then
        local is_port = port_check(mover)
        local to = mover.next == #mover.points and outside_port(goal, here) or goal
        local way = movement:find_way(here, to, { WATER }, function(p, q)
            return is_deep_all_the_way(p, q, is_port)
        end)
        if not way then
            return false
        end
        if to == goal then
            way[#way] = nil
        end
        return movement:send(mover, way)
    end
    local target = road_ahead(here, goal)
    if not target then
        return false
    end
    -- Whatever is in the way is probably just ahead.
    local toward = distance(here, target)
    mover.blocked[#mover.blocked + 1] = between(here, target, math.min(1, 100 / toward))
    local way = movement:find_way(
        here,
        target,
        { land.SurfaceType.LAND, land.SurfaceType.ROAD },
        is_drivable,
        mover.blocked
    )
    return way ~= nil and movement:send(mover, way, "Off Road")
end

function remedies.take_the_road(mover, here)
    if mover.is_ship then
        -- There are none at sea, but a fresh order gets some ships going.
        return movement:send(mover, {})
    end
    local road = nearest_road(here)
    if not road or distance(road, here) < 10 then
        return movement:send(mover, {})
    end
    return movement:send(mover, { road }, "Off Road")
end

local ORDER = { "go_around", "take_the_road" }

local function describe_place(mover, here)
    local nearest, closest = nil, math.huge
    for _, base in pairs(RECKONING.data.bases or {}) do
        local away = distance(base, here)
        if away < closest then
            nearest, closest = base, away
        end
    end
    if not nearest then
        return ""
    end
    return string.format(", %d kilometres from %s", closest / 1000 + 0.5, nearest.name)
end

function movement:report(mover, here)
    if mover.reported then
        return
    end
    mover.reported = true
    self.reports = self.reports + 1
    local where = describe_place(mover, here)
    RECKONING.log:warn("%s is stuck%s", mover.name, where)
    local what = mover.kind == "convoy" and "A convoy"
        or mover.kind == "fleet" and "A fleet"
        or "A cargo ship"
    RECKONING.radio:say({
        side = mover.side,
        from = "Movement control",
        text = what .. " can't continue" .. where .. ".",
        priority = 30,
    })
end

-- Watching ---------------------------------------------------------------------------

local function has_passed(mover, here)
    local reached = mover.is_ship and ARRIVED.sea or ARRIVED.road
    local goal = mover.points[mover.next]
    if distance(here, goal) < reached then
        return true
    end
    -- Convoys stop on the road, wherever the campaign's waypoint is.
    local road = not mover.is_ship and nearest_road(goal)
    if road and distance(here, road) < reached then
        return true
    end
    -- The road may lead past the campaign's waypoint at some distance.
    local after = mover.points[mover.next + 1]
    return not mover.is_ship
        and after ~= nil
        and distance(here, after) < distance(goal, after)
        and distance(here, goal) < distance(goal, after) / 2
end

function movement:look_at(mover, now)
    local units = living_units(mover.name)
    if #units == 0 then
        return "gone"
    end
    if not units[1]:isActive() then
        return "waiting"
    end
    for _, unit in ipairs(units) do
        if unit:getPlayerName() then
            -- Somebody drives it with Combined Arms.
            mover.since = now
            return "moving"
        end
    end
    if not self:may_move(mover.name) then
        return "taken"
    end
    local here = foremost(units, mover.points[mover.next])
    mover.start = mover.start or here
    while mover.points[mover.next] and has_passed(mover, here) do
        mover.next = mover.next + 1
    end
    if mover.next > #mover.points then
        return "arrived"
    end
    if mover.is_ship then
        for _ = 1, LEGS do
            if not self:sound_ahead(mover) then
                break
            end
        end
        if mover.sounded < #mover.points then
            return "checking"
        end
    end
    if mover.changed then
        mover.changed = not self:send(mover, {})
    end

    local has_moved = false
    for _, unit in ipairs(units) do
        local last = mover.last[unit:getName()]
        has_moved = has_moved or not last or distance(place_of(unit), last) >= MOVED
    end
    if has_moved then
        for _, unit in ipairs(units) do
            mover.last[unit:getName()] = place_of(unit)
        end
        mover.since = math.max(now, mover.since or 0)
        if mover.stuck_at and distance(here, mover.stuck_at) > HELPED then
            RECKONING.log:info("%s is on its way again", mover.name)
            mover.stuck_at, mover.tried, mover.reported = nil, 0, false
            mover.blocked = {}
        end
        return "moving"
    end
    if now - mover.since < PATIENCE then
        return "moving"
    end

    local near = mover.is_ship and HARBOUR or NEARLY
    if mover.next == #mover.points and distance(here, mover.points[mover.next]) < near then
        return "arrived"
    end

    mover.stuck_at = mover.stuck_at or here
    while mover.tried < #ORDER do
        mover.tried = mover.tried + 1
        local remedy = ORDER[mover.tried]
        if remedies[remedy](mover, here) then
            RECKONING.log:info("%s is stuck. Trying: %s", mover.name, remedy)
            mover.since = now
            return "helped"
        end
    end
    self:report(mover, here)
    mover.tried = 0
    mover.since = now + TRY_AGAIN - PATIENCE
    return "stuck"
end

function movement:may_move(name)
    local owner = RECKONING.claims:owner(name)
    return owner == nil or owner == "movement" or DOES_NOT_MOVE_THEM[owner] == true
end

function movement:load(data)
    for name, entry in pairs(data or {}) do
        RECKONING.claims:claim(name, "movement")
        if #entry.points > 0 and self:may_move(name) then
            local points = {}
            for i, point in ipairs(entry.points) do
                points[i] = { x = point.x, y = point.y }
            end
            self.movers[#self.movers + 1] = {
                name = name,
                kind = entry.kind,
                is_ship = entry.kind ~= "convoy",
                side = entry.side,
                speed = entry.speed,
                points = points,
                can_sleep = entry.can_sleep,
                next = 1,
                sounded = 0,
                legs = {},
                last = {},
                tried = 0,
                rerouted = 0,
                blocked = {},
            }
        end
    end
    table.sort(self.movers, function(a, b)
        return a.name < b.name
    end)
end

RECKONING.module({
    name = "movement",
    enabled = function()
        return RECKONING.option("movement", true)
            and next(RECKONING.data.movers or {}) ~= nil
    end,
    start = function(self)
        movement:load(RECKONING.data.movers)
        local by_name, turn = {}, 0
        for _, mover in ipairs(movement.movers) do
            by_name[mover.name] = mover
        end
        local function look_at_next()
            turn = turn % #movement.movers + 1
            local mover = movement.movers[turn]
            mover.state = movement:look_at(mover, timer.getTime())
            if mover.state == "gone" or mover.state == "arrived" or mover.state == "taken" then
                RECKONING.claims:release(mover.name, "movement")
                if mover.state == "arrived" and mover.can_sleep then
                    RECKONING.sleepers:add(mover.name, false)
                end
                table.remove(movement.movers, turn)
                turn = turn - 1
            end
        end
        -- A few groups at a time, so that the mission never stands still for long.
        local function look()
            for _ = 1, math.ceil(#movement.movers * INTERVAL / ROUND) do
                if #movement.movers > 0 then
                    look_at_next()
                end
            end
        end
        local busy = false
        self:every(INTERVAL, function()
            if not busy then
                busy = true
                self:in_steps(look, function()
                    busy = false
                end)
            end
            return busy or #movement.movers > 0
        end)
        self:on(world.event.S_EVENT_HIT, function(event)
            local target = event.target
            if not target or not target.getGroup then
                return
            end
            local group = target:getGroup()
            local mover = group and by_name[group:getName()]
            if mover then
                mover.since = timer.getTime() + UNDER_FIRE
            end
        end)
    end,
})
