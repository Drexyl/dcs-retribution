-- astar_ground.lua
--
-- Front line units, their retreats, and convoys. Also the watchdog that re-plans for
-- groups that should be moving but are not.

if not RETPATH then
    return
end

local dist = RETPATH.dist

-- Watchdog ----------------------------------------------------------------------------

local WATCH_PERIOD = 60   -- seconds between checks
local WATCH_STILL = 5     -- checks without movement before acting
local WATCH_MOVED = 60    -- metres that count as movement over one check
local WATCH_RETRIES = 2

RETPATH.watched = {}

-- opts: expect_moving() -> bool, replan()
function RETPATH.watch(name, opts)
    RETPATH.watched[name] = {
        expect_moving = opts.expect_moving,
        replan = opts.replan,
        still = 0,
        retries = opts.retries or WATCH_RETRIES,
    }
end

function RETPATH.run_watchdog(_, now)
    for name, entry in pairs(RETPATH.watched) do
        local lead = RETPATH.group_lead(name)
        if not lead or entry.retries <= 0 then
            RETPATH.watched[name] = nil
        else
            local x, y = RETPATH.unit_xy(lead)
            local moved = not entry.x or dist(x, y, entry.x, entry.y) > WATCH_MOVED
            entry.x, entry.y = x, y
            -- Always asked, as this is also where progress along the route is tracked.
            local expected = entry.expect_moving()
            if moved or not expected then
                entry.still = 0
            else
                entry.still = entry.still + 1
                if entry.still >= WATCH_STILL then
                    entry.still = 0
                    entry.retries = entry.retries - 1
                    RETPATH.log(name .. " is stuck, planning a new route")
                    entry.replan()
                end
            end
        end
    end
    return now + WATCH_PERIOD
end

-- Planning -------------------------------------------------------------------------------

local THREAT_WEIGHT = { [0] = 0, [1] = 1.5, [2] = 1 }
local LOS_WEIGHT = { [0] = 0, [1] = 0, [2] = 2 }
local MIN_LEG = 800          -- metres; shorter legs are driven as they are
local MAX_LEG_POINTS = 8     -- vehicles slow down at every waypoint
local FIGHT_RADIUS = 2500    -- no threat cost this close to the objective of an attack
local NEAR_START = 80        -- metres: still at (or on the way to) the reform waypoint

RETPATH.awareness = 2

local function round_delta(length)
    local want = length / 35
    for _, delta in ipairs({ 150, 300, 600 }) do
        if want <= delta then
            return delta
        end
    end
    return 1000
end

-- Plan a cross country leg. Must run inside a job.
-- spec: name, side, start, goal, prefer_roads, retreat
function RETPATH.plan_ground(spec)
    local length = dist(spec.start.x, spec.start.y, spec.goal.x, spec.goal.y)
    local level = RETPATH.awareness
    local threats = level > 0 and RETPATH.hostile_threats(spec.side, "ground", spec.name) or {}
    local scale = spec.retreat and 2 or 1
    local ignore
    if not spec.retreat then
        ignore = { x = spec.goal.x, y = spec.goal.y, radius = FIGHT_RADIUS }
    end

    local function profile(with_threats)
        return RETPATH.ground_profile({
            off_road = spec.prefer_roads and 1.6 or 1.05,
            threats = with_threats and threats or {},
            threat_weight = THREAT_WEIGHT[level] * scale,
            los_weight = LOS_WEIGHT[level] * scale,
            ignore = ignore,
        })
    end

    local aware = profile(true)
    local gx, gy = RETPATH.nearest_valid(aware, spec.goal.x, spec.goal.y, 1500, 100)
    if not gx then
        return nil, "goal not reachable by land"
    end
    local goal = { x = gx, y = gy }
    local delta = round_delta(length)
    local margin = math.max(3000, length * 0.5)
    local direct = RETPATH.line_cost(aware, spec.start.x, spec.start.y, gx, gy, delta)
    if direct and direct <= length * 1.15 then
        return { spec.start, goal }
    end
    return RETPATH.plan({
        name = spec.name,
        start = spec.start,
        goal = goal,
        max_points = MAX_LEG_POINTS,
        attempts = {
            { profile = aware, delta = delta, margin = margin, max_nodes = 3000 },
            { profile = profile(false), delta = math.max(150, delta / 2), margin = margin * 1.5,
                max_nodes = 6000 },
            { profile = profile(false), delta = delta, margin = margin * 3, max_nodes = 8000 },
        },
    })
end

local function ground_waypoint(point, speed, prefer_roads)
    local action = "Off Road"
    if point.road or prefer_roads then
        action = "On Road"
    end
    return RETPATH.waypoint(point.x, point.y, speed, action)
end

-- Front line -------------------------------------------------------------------------------

RETPATH.front_line = {}

-- Give a Hold with a time limit only the time it has left, as the new route restarts it.
local function shorten_holds(waypoint, elapsed)
    local tasks = waypoint.task and waypoint.task.params and waypoint.task.params.tasks
    for _, task in pairs(tasks or {}) do
        local stop = task.id == "ControlledTask" and task.params and task.params.stopCondition
        if stop and tonumber(stop.duration) then
            stop.duration = math.max(0, stop.duration - elapsed)
        end
    end
end

-- The group's original waypoints with planned points between them. Every original
-- waypoint keeps its tasks (holds, attack orders, options). Returns nil if any leg of
-- the advance could not be planned, or nothing needed to change.
local function build_route(entry)
    local lead = RETPATH.group_lead(entry.name)
    if not lead then
        return nil
    end
    local template = RETPATH.copy(entry.template)
    local last_leg = #template
    if entry.retreat_index > 0 then
        -- The fallback waypoint is only used by the morale trigger.
        last_leg = entry.retreat_index - 1
    end
    local x, y = RETPATH.unit_xy(lead)
    local current = template[1]
    local moved = dist(x, y, current.x, current.y)
    current.x, current.y = x, y
    local route = { current }
    local first = entry.next_point
    if first == 2 and moved > NEAR_START and last_leg > 2 then
        first = 3 -- already past the reform waypoint
    end
    local from = { x = x, y = y }
    local changed = false
    for index = first, #template do
        local wp = template[index]
        local length = dist(from.x, from.y, wp.x, wp.y)
        if index <= last_leg and length >= MIN_LEG then
            local points, reason = RETPATH.plan_ground({
                name = entry.name,
                side = entry.side,
                start = from,
                goal = { x = wp.x, y = wp.y },
                prefer_roads = entry.prefer_roads,
            })
            if not points then
                return nil, reason
            end
            for i = 2, #points - 1 do
                changed = true
                route[#route + 1] = ground_waypoint(points[i], wp.speed or 5.5, entry.prefer_roads)
            end
            local goal = points[#points]
            if dist(goal.x, goal.y, wp.x, wp.y) > 1 then
                changed = true
                wp.x, wp.y = goal.x, goal.y
            end
        end
        if index == 2 then
            shorten_holds(wp, timer.getTime())
        end
        wp.ETA_locked = false
        route[#route + 1] = wp
        if index == last_leg then
            entry.goal = { x = wp.x, y = wp.y }
        end
        from = { x = wp.x, y = wp.y }
    end
    return route, nil, changed
end

local function submit_advance(entry)
    entry.job = RETPATH.submit(entry.name, RETPATH.PRIORITY.FRONT_LINE, function()
        local route, reason, changed = build_route(entry)
        return { route = route, reason = reason, changed = changed }
    end, function(result)
        entry.job = nil
        if entry.retreating or not result then
            return
        end
        if not result.route then
            if result.reason then
                RETPATH.warn(entry.name .. ": keeping its route: " .. tostring(result.reason))
            end
            return
        end
        if not (result.changed or entry.force) then
            return
        end
        if RETPATH.set_route(entry.name, result.route) then
            entry.routed = true
            entry.force = false
            RETPATH.draw(entry.name, result.route, entry.side)
        end
    end)
end

local function near_enemy(entry, x, y)
    for _, threat in ipairs(RETPATH.hostile_threats(entry.side, "ground")) do
        if dist(x, y, threat.x, threat.y) < 5000 then
            return true
        end
    end
    return false
end

local function watch_front_line(entry)
    RETPATH.watch(entry.name, {
        expect_moving = function()
            local lead = RETPATH.group_lead(entry.name)
            if not lead or entry.job or entry.retreating then
                return false
            end
            local x, y = RETPATH.unit_xy(lead)
            local last = entry.retreat_index > 0 and entry.retreat_index - 1 or #entry.template
            while entry.next_point < last do
                local wp = entry.template[entry.next_point]
                if dist(x, y, wp.x, wp.y) > 250 then
                    break
                end
                entry.next_point = entry.next_point + 1
            end
            local first = entry.template[1]
            local goal = entry.goal or entry.template[last]
            if dist(x, y, goal.x, goal.y) < 600 then
                entry.arrived = true
            end
            -- Holding at the start, fighting, or arrived: all legitimate reasons to stop.
            return not entry.arrived
                and dist(x, y, first.x, first.y) > 300
                and not near_enemy(entry, x, y)
        end,
        replan = function()
            entry.force = true
            submit_advance(entry)
        end,
    })
end

function RETPATH.start_front_line(items)
    for _, item in pairs(items or {}) do
        local template = RETPATH.template_route(item.group)
        if template and RETPATH.group_lead(item.group) then
            local entry = {
                name = item.group,
                side = item.side == "blue" and coalition.side.BLUE or coalition.side.RED,
                artillery = item.artillery == "true",
                prefer_roads = item.preferRoads == "true",
                retreat_index = tonumber(item.retreatIndex) or 0,
                retreat_x = tonumber(item.retreatX),
                retreat_y = tonumber(item.retreatY),
                template = template,
                next_point = 2,
            }
            RETPATH.front_line[entry.name] = entry
            if not entry.artillery and #template >= 2 then
                submit_advance(entry)
                watch_front_line(entry)
            end
        end
    end
end

-- Called by the morale and artillery fallback triggers. Returns true when the fallback
-- is taken care of, false when the trigger should run the original task.
function RETPATH.retreat(name)
    local entry = RETPATH.front_line[name]
    local lead = entry and RETPATH.group_lead(name)
    if not lead or not entry.retreat_x then
        return false
    end
    if entry.retreating then
        return true
    end
    entry.retreating = true
    if entry.job then
        entry.job.cancelled = true
    end
    local x, y = RETPATH.unit_xy(lead)
    local goal = { x = entry.retreat_x, y = entry.retreat_y }
    local speed = 8
    RETPATH.submit(name .. " retreat", RETPATH.PRIORITY.RETREAT, function()
        return RETPATH.plan_ground({
            name = name,
            side = entry.side,
            start = { x = x, y = y },
            goal = goal,
            prefer_roads = false,
            retreat = true,
        })
    end, function(points)
        local unit = RETPATH.group_lead(name)
        if not unit then
            return
        end
        local cx, cy = RETPATH.unit_xy(unit)
        local route = { RETPATH.waypoint(cx, cy, speed, "Off Road") }
        -- Without a planned path, straight back is still better than staying.
        for i = 2, #(points or {}) do
            route[#route + 1] = ground_waypoint(points[i], speed, false)
        end
        if not points then
            RETPATH.warn(name .. ": no covered way back, falling back directly")
            route[2] = RETPATH.waypoint(goal.x, goal.y, speed, "Off Road")
        end
        RETPATH.set_route(name, route)
        RETPATH.draw(name .. " retreat", route, entry.side)
    end)
    return true
end

-- Convoys ----------------------------------------------------------------------------------

local ROAD_CELL = 3000
local ROAD_SEGMENT = 10000   -- metres between waypoints, to keep DCS's own searches short
local CONVOY_DETOUR = 1.5
local CONVOY_WEIGHT = 4

-- Threat cost along a list of road points, as a multiple of its length.
local function exposure(points, threats)
    local total, length = 0, 0
    for i = 2, #points do
        local a, b = points[i - 1], points[i]
        local leg = dist(a.x, a.y, b.x, b.y)
        local mx, my = (a.x + b.x) / 2, (a.y + b.y) / 2
        total = total + leg * RETPATH.range_cost(mx, my, threats, CONVOY_WEIGHT)
        length = length + leg
    end
    return length > 0 and total / length or 0, length
end

-- A search over the road network: nodes are road points near a coarse grid, edges are
-- road distances.
local function road_profile(threats)
    local roads = {}
    local profile = {}

    local function snap(x, y)
        local key = string.format("%.0f:%.0f", x, y)
        local p = roads[key]
        if p == nil then
            p = false
            RETPATH.spend(0.5)
            local ok, rx, ry = pcall(land.getClosestPointOnRoads, "roads", x, y)
            if ok and type(rx) == "number" and dist(x, y, rx, ry) < ROAD_CELL * 0.6 then
                p = { x = rx, y = ry }
            end
            roads[key] = p
        end
        return p or nil
    end
    profile.snap = snap

    function profile.node(x, y)
        return snap(x, y) and 1 or nil
    end

    function profile.edge(ax, ay, bx, by)
        local a, b = snap(ax, ay), snap(bx, by)
        if not a or not b then
            return nil
        end
        local direct = dist(a.x, a.y, b.x, b.y)
        if direct < 1 then
            return dist(ax, ay, bx, by)
        end
        local length, points = RETPATH.road_path(a.x, a.y, b.x, b.y)
        if not length or length > direct * 2.5 + 1000 then
            return nil
        end
        local extra = exposure(points, threats)
        -- The grid distance keeps the heuristic admissible where roads cut corners.
        return math.max(length * (1 + extra), dist(ax, ay, bx, by))
    end

    return profile
end

local function thin_road(points, segment)
    local out = {}
    local since = 0
    for i = 2, #points - 1 do
        since = since + dist(points[i - 1].x, points[i - 1].y, points[i].x, points[i].y)
        if since >= segment then
            out[#out + 1] = { x = points[i].x, y = points[i].y, road = true }
            since = 0
        end
    end
    return out
end

-- Road points for one leg, or nil to leave the leg to DCS.
local function plan_convoy_leg(entry, from, to)
    local length, base = RETPATH.road_path(from.x, from.y, to.x, to.y)
    if not length then
        return nil
    end
    local threats = RETPATH.hostile_threats(entry.side, "ground", entry.name)
    local exposed = exposure(base, threats)
    if exposed > 0.05 then
        local profile = road_profile(threats)
        local astar = RETPATH_ASTAR:New({
            start = from,
            goal = to,
            profile = profile,
            delta = ROAD_CELL,
            margin = math.max(6000, length * 0.4),
            max_nodes = 600,
        })
        local path = astar:GetPath()
        if path then
            local points = {}
            for _, node in ipairs(path) do
                local p = profile.snap(node.x, node.y)
                if p then
                    points[#points + 1] = { x = p.x, y = p.y, road = true }
                end
            end
            local total = 0
            for i = 2, #points do
                local leg = RETPATH.road_path(points[i - 1].x, points[i - 1].y, points[i].x,
                    points[i].y)
                total = total + (leg or 0)
            end
            if total <= length * CONVOY_DETOUR then
                return thin_road(points, ROAD_CELL), true
            end
        end
    end
    if length > ROAD_SEGMENT * 1.5 then
        return thin_road(base, ROAD_SEGMENT), true
    end
    return nil
end

local function submit_convoy(entry)
    entry.job = RETPATH.submit(entry.name, RETPATH.PRIORITY.CONVOY, function()
        local lead = RETPATH.group_lead(entry.name)
        if not lead then
            return nil
        end
        local template = RETPATH.copy(entry.template)
        local x, y = RETPATH.unit_xy(lead)
        template[1].x, template[1].y = x, y
        local route = { template[1] }
        local from = { x = x, y = y }
        local changed = entry.force
        for index = entry.next_point, #template do
            local wp = template[index]
            local points, leg_changed = plan_convoy_leg(entry, from, wp)
            if points and leg_changed then
                for _, p in ipairs(points) do
                    changed = true
                    route[#route + 1] = RETPATH.waypoint(p.x, p.y, wp.speed or 11, "On Road")
                end
            end
            wp.ETA_locked = false
            route[#route + 1] = wp
            from = { x = wp.x, y = wp.y }
        end
        return changed and route or nil
    end, function(route)
        entry.job = nil
        entry.force = false
        if route and RETPATH.set_route(entry.name, route) then
            RETPATH.draw(entry.name, route, entry.side)
        end
    end)
end

function RETPATH.start_convoys(items)
    for _, item in pairs(items or {}) do
        local template = RETPATH.template_route(item.group)
        if template and #template >= 2 and RETPATH.group_lead(item.group) then
            local entry = {
                name = item.group,
                side = item.side == "blue" and coalition.side.BLUE or coalition.side.RED,
                template = template,
                next_point = 2,
            }
            submit_convoy(entry)
            RETPATH.watch(entry.name, {
                expect_moving = function()
                    local lead = RETPATH.group_lead(entry.name)
                    if not lead or entry.job then
                        return false
                    end
                    local x, y = RETPATH.unit_xy(lead)
                    while entry.next_point < #template do
                        local wp = template[entry.next_point]
                        if dist(x, y, wp.x, wp.y) > 500 then
                            break
                        end
                        entry.next_point = entry.next_point + 1
                    end
                    local goal = template[#template]
                    return dist(x, y, goal.x, goal.y) > 1500 and not near_enemy(entry, x, y)
                end,
                replan = function()
                    entry.force = true
                    submit_convoy(entry)
                end,
            })
        end
    end
end
