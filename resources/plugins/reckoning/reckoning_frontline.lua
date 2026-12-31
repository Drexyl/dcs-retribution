-- Keeps front line groups out of lakes and rivers.
--
-- The campaign's map only knows the sea, so a planned attack can lead through a lake.
-- Once, right after the start, every leg that is driven off the road is checked on the
-- real terrain, as wide as the group is. If there is water in the way, MOOSE's Core.Astar
-- looks for a way around it. If there is none, the group stops at the shore.
--
-- The orders at the waypoints and the retreat, which a trigger in the mission file starts
-- by the number of its waypoint, have to stay as they are. So the new waypoints go to the
-- end of the route, and "switch waypoint" commands lead there and back.

RECKONING.frontline = { waiting = {}, checked = 0, detours = 0, stopped = 0, held = {} }

local frontline = RECKONING.frontline

-- Metres.
local STEP = 40 -- between two places that are checked
local MARGIN = 30 -- on both sides of the group
local NARROW = 40 -- what a column needs
local MOST_WATERS = 10 -- on one leg
local SHORE = 100 -- how far from the water to stop
local WIDEST = 250
local SAME_WATER = 300 -- a shorter dry stretch than this doesn't count
local ROOM = { 200, 800, 2000, 5000 } -- before and after the water, to go around it
local DRY_LAND = 3000 -- how far to look for it if a waypoint is in the water

local GROUPS = 3 -- checked at each look

local GROUND = { land.SurfaceType.LAND, land.SurfaceType.ROAD, land.SurfaceType.RUNWAY }

local function is_wet(x, y)
    local kind = land.getSurfaceType({ x = x, y = y })
    return kind == land.SurfaceType.WATER or kind == land.SurfaceType.SHALLOW_WATER
end

local function distance(a, b)
    return math.sqrt((a.x - b.x) ^ 2 + (a.y - b.y) ^ 2)
end

local function along(a, b, away)
    local share = away / math.max(distance(a, b), 1)
    return { x = a.x + (b.x - a.x) * share, y = a.y + (b.y - a.y) * share }
end

--- The parts of a leg that have water within some distance of it.
-- @return a list of { from, to } in metres from a.
local function water_between(a, b, half_width)
    local length = distance(a, b)
    if length < 1 then
        return {}
    end
    local side_x, side_y = -(b.y - a.y) / length, (b.x - a.x) / length
    local lines = math.max(1, math.ceil(half_width / STEP))
    local steps = math.ceil(length / STEP)
    local found = {}
    for step = 0, steps do
        local away = length * step / steps
        local place = along(a, b, away)
        for line = -lines, lines do
            local offset = half_width * line / lines
            if is_wet(place.x + side_x * offset, place.y + side_y * offset) then
                local last = found[#found]
                if last and away - last.to < SAME_WATER then
                    last.to = away
                else
                    found[#found + 1] = { from = away, to = away }
                end
                break
            end
        end
    end
    return found
end

local function dry_place(point)
    for radius = 100, DRY_LAND, 100 do
        for i = 0, 15 do
            local angle = i * math.pi / 8
            local x = point.x + radius * math.cos(angle)
            local y = point.y + radius * math.sin(angle)
            if not is_wet(x, y) and #water_between({ x = x - 40, y = y }, { x = x + 40, y = y }, 40) == 0 then
                return { x = x, y = y }
            end
        end
    end
    return nil
end

--- A way around one stretch of water.
-- @return the places to go to, or nil.
local function way_around(a, b, water, half_width)
    local length = distance(a, b)
    for _, room in ipairs(ROOM) do
        local from = along(a, b, math.max(0, water.from - room))
        local to = along(a, b, math.min(length, water.to + room))
        local way = RECKONING.movement:find_way(from, to, GROUND, function(p, q)
            return #water_between(p, q, half_width) == 0
        end)
        if way then
            table.insert(way, 1, from)
            return way
        end
        if water.from <= room and water.to + room >= length then
            return nil
        end
    end
    return nil
end

local function add_task(point, task)
    point.task = point.task or { id = "ComboTask", params = { tasks = {} } }
    local tasks = point.task.params.tasks
    local number = 0
    for key in pairs(tasks) do
        number = math.max(number, key)
    end
    task.enabled, task.auto, task.number = true, false, number + 1
    tasks[number + 1] = task
end

local function switch_to(point, from, to)
    add_task(point, {
        id = "WrappedAction",
        params = {
            action = {
                id = "SwitchWaypoint",
                params = { fromWaypointIndex = from, goToWaypointIndex = to },
            },
        },
    })
end

local function hold(point)
    add_task(point, { id = "Hold", params = {} })
end

--- Where to stop on a leg that leads into water: before a column would get wet, which is
--- later than for a wide formation.
local function shore(a, b, water)
    for _, narrow in ipairs(water_between(a, b, NARROW)) do
        if narrow.to >= water.from then
            return along(a, b, math.max(0, narrow.from - SHORE))
        end
    end
    return along(a, b, math.max(0, water.from - SHORE))
end

--- Changes a route so that it stays on land.
-- @param points the route as in the mission file
-- @param half_width of the group
-- @return whether there was anything to change.
function frontline:keep_dry(name, points, half_width)
    local count = #points
    local changed = false
    for i = 2, count do
        if is_wet(points[i].x, points[i].y) then
            local place = dry_place(points[i])
            if place then
                points[i].x, points[i].y = place.x, place.y
                changed = true
            end
        end
    end
    local detour = false
    for i = 2, count do
        local a, b = points[i - 1], points[i]
        local waters = {}
        -- Roads have bridges.
        if b.action ~= "On Road" then
            waters = water_between(a, b, half_width)
        end
        local first = #points + 1
        local blocked = false
        if #waters > 0 then
            -- In any wider formation, some of them would drive or end up in the water.
            b.action = "Off Road"
            changed = true
        end
        -- One water after the other. The next one is looked for from where the last way
        -- around ended, so that nobody turns back.
        local here = a
        for _ = 1, MOST_WATERS do
            local water = water_between(here, b, half_width)[1]
            if b.action == "On Road" or not water then
                break
            end
            local way = way_around(here, b, water, half_width)
                or way_around(here, b, water, NARROW)
            local behind = along(here, b, math.min(distance(here, b), water.to + STEP))
            if not way and #water_between(here, behind, 0) > 0 then
                way = { shore(here, b, water) }
                blocked = true
            end
            for _, place in ipairs(way or {}) do
                points[#points + 1] = {
                    x = place.x,
                    y = place.y,
                    alt = land.getHeight(place),
                    alt_type = "BARO",
                    type = "Turning Point",
                    -- In a column, to get through between the water and whatever else.
                    action = "Off Road",
                    speed = b.speed,
                    speed_locked = true,
                    ETA = 0,
                    ETA_locked = false,
                    task = { id = "ComboTask", params = { tasks = {} } },
                }
            end
            here = way and way[#way] or behind
            if blocked or distance(here, b) < 1 then
                break
            end
        end
        if #points >= first then
            detour, changed = true, true
            switch_to(a, i - 1, first)
            if blocked then
                hold(points[#points])
                self.stopped = self.stopped + 1
                self.held[name] = true
                RECKONING.log:warn("%s stops at the water. There is no way around it", name)
            else
                switch_to(points[#points], #points, i)
                self.detours = self.detours + 1
                RECKONING.log:info("%s goes around water", name)
            end
        end
    end
    if detour then
        -- What used to be the end isn't any more.
        hold(points[count])
    end
    return changed
end

--- Finds the routes of all vehicle groups in the mission file.
local function mission_routes(wanted)
    local routes = {}
    for _, side in pairs(env.mission.coalition) do
        for _, country in pairs(side.country or {}) do
            for _, group in pairs(country.vehicle and country.vehicle.group or {}) do
                local name = env.getValueDictByKey(group.name)
                if wanted[name] and group.route then
                    routes[name] = group.route.points
                end
            end
        end
    end
    return routes
end

function frontline:check(entry)
    local group = Group.getByName(entry.name)
    local first = group and group:isExist() and group:getUnit(1)
    if not first or not RECKONING.movement:may_move(entry.name) then
        return
    end
    self.checked = self.checked + 1
    local points = UTILS.DeepCopy(entry.points)
    local start = first:getPoint()
    points[1].x, points[1].y = start.x, start.z
    local half_width = 0
    for _, unit in ipairs(group:getUnits()) do
        local place = unit:getPoint()
        half_width = math.max(half_width, distance(points[1], { x = place.x, y = place.z }))
    end
    half_width = math.min(half_width + MARGIN, WIDEST)
    if self:keep_dry(entry.name, points, half_width) then
        group:getController():setTask({
            id = "Mission",
            params = { route = { points = points } },
        })
    end
end

RECKONING.module({
    name = "frontline",
    enabled = function()
        return RECKONING.option("movement", true)
            and next(RECKONING.data.front_groups or {}) ~= nil
    end,
    start = function(self)
        local wanted = {}
        for _, name in pairs(RECKONING.data.front_groups) do
            wanted[name] = true
        end
        for name, points in pairs(mission_routes(wanted)) do
            if #points > 1 then
                table.insert(frontline.waiting, { name = name, points = points })
            end
        end
        table.sort(frontline.waiting, function(a, b)
            return a.name < b.name
        end)
        self:every(0.5, function()
            for _ = 1, GROUPS do
                local entry = table.remove(frontline.waiting)
                if entry then
                    -- One bad route mustn't stop the check of the others.
                    RECKONING.guard("Route of " .. entry.name, frontline.check, frontline, entry)
                end
            end
            return #frontline.waiting > 0
        end)
    end,
})
