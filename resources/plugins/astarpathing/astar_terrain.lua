-- astar_terrain.lua
--
-- Terrain, sea room and threat sampling, and the cost profiles built from them.

if not RETPATH then
    return
end

local dist = RETPATH.dist
local NM = 1852
RETPATH.NM = NM

local SURFACE = land.SurfaceType

function RETPATH.surface(x, y)
    return land.getSurfaceType({ x = x, y = y })
end

function RETPATH.ground_height(x, y)
    return land.getHeight({ x = x, y = y })
end

-- Water depth in metres, or nil when DCS does not report one.
function RETPATH.depth(x, y)
    local ok, _, depth = pcall(land.getSurfaceHeightWithSeabed, { x = x, y = y })
    if ok and type(depth) == "number" then
        return math.abs(depth)
    end
    return nil
end

-- DCS objects ---------------------------------------------------------------------

function RETPATH.group_lead(name)
    local group = Group.getByName(name)
    if not group or not group:isExist() then
        return nil
    end
    for _, unit in ipairs(group:getUnits() or {}) do
        if unit:isExist() then
            return unit, group
        end
    end
    return nil
end

function RETPATH.unit_xy(unit)
    local p = unit:getPoint()
    return p.x, p.z
end

function RETPATH.unit_heading(unit)
    local forward = unit:getPosition().x
    return math.atan2(forward.z, forward.x)
end

function RETPATH.unit_speed(unit)
    local v = unit:getVelocity()
    return math.sqrt(v.x * v.x + v.z * v.z)
end

-- Give a group a new route. Commands and options set earlier (beacons, ROE, alarm
-- state) are not part of the mission task and survive this.
function RETPATH.set_route(name, points)
    local _, group = RETPATH.group_lead(name)
    if not group then
        return false
    end
    group:getController():setTask({
        id = "Mission",
        params = { route = { points = points } },
    })
    return true
end

function RETPATH.copy(value)
    if type(value) ~= "table" then
        return value
    end
    local out = {}
    for k, v in pairs(value) do
        out[k] = RETPATH.copy(v)
    end
    return out
end

-- speed in m/s
function RETPATH.waypoint(x, y, speed, action, tasks)
    return {
        x = x,
        y = y,
        alt = 0,
        alt_type = "BARO",
        type = "Turning Point",
        action = action or "Turning Point",
        formation_template = "",
        ETA = 0,
        ETA_locked = false,
        speed = speed,
        speed_locked = true,
        task = { id = "ComboTask", params = { tasks = tasks or {} } },
    }
end

local templates

-- The route a group was given in the mission file, by group name.
function RETPATH.template_route(name)
    if not templates then
        templates = {}
        for _, coa in pairs(env.mission.coalition or {}) do
            for _, cntry in pairs(type(coa) == "table" and coa.country or {}) do
                for _, kind in ipairs({ "vehicle", "ship" }) do
                    for _, group in pairs((cntry[kind] or {}).group or {}) do
                        local points = group.route and group.route.points
                        if group.name and points then
                            templates[group.name] = points
                        end
                    end
                end
            end
        end
    end
    return templates[name] and RETPATH.copy(templates[name]) or nil
end

-- Debug drawing -------------------------------------------------------------------

local mark_id = 7340000

function RETPATH.draw(name, points, side)
    if not RETPATH.debug then
        return
    end
    local color = side == coalition.side.RED and { 1, 0.2, 0.2, 0.9 } or { 0.2, 0.5, 1, 0.9 }
    for i = 2, #points do
        local a, b = points[i - 1], points[i]
        mark_id = mark_id + 1
        trigger.action.lineToAll(-1, mark_id, { x = a.x, y = 0, z = a.y },
            { x = b.x, y = 0, z = b.y }, color, 1, true)
    end
    RETPATH.log(string.format("%s: %d points, %.1f nm", name, #points,
        RETPATH.path_length(points) / NM))
end

-- Threats ---------------------------------------------------------------------------
--
-- Threats come from the campaign (dcsRetribution.Pathing.Threats). Their positions are
-- refreshed from the live groups, and a threat whose group is gone stops counting.

RETPATH.threats = {}

function RETPATH.load_threats(data)
    RETPATH.threats = {}
    for _, item in pairs(data or {}) do
        local range = tonumber(item.range)
        if range and range > 0 then
            table.insert(RETPATH.threats, {
                name = item.group,
                side = item.side == "blue" and coalition.side.BLUE or coalition.side.RED,
                domain = item.domain,
                x = tonumber(item.x),
                y = tonumber(item.y),
                range = range,
                alive = true,
            })
        end
    end
end

function RETPATH.refresh_threats()
    for _, threat in ipairs(RETPATH.threats) do
        local unit = threat.alive and RETPATH.group_lead(threat.name)
        if unit then
            threat.x, threat.y = RETPATH.unit_xy(unit)
            threat.height = unit:getPoint().y
        else
            threat.alive = false
        end
    end
end

function RETPATH.hostile_threats(side, domain, exclude)
    local list = {}
    for _, threat in ipairs(RETPATH.threats) do
        if threat.alive and threat.side ~= side and threat.domain == domain
            and threat.name ~= exclude then
            list[#list + 1] = threat
        end
    end
    return list
end

-- Extra cost at a point: rises from the edge of the weapon range to its centre.
local function range_cost(x, y, threats, weight)
    local cost = 0
    for i = 1, #threats do
        local t = threats[i]
        local d = dist(x, y, t.x, t.y)
        if d < t.range then
            cost = cost + weight * (0.5 + (1 - d / t.range))
        end
    end
    return cost
end
RETPATH.range_cost = range_cost

-- Naval profile -----------------------------------------------------------------------

local SPOKES = {}
for k = 0, 7 do
    SPOKES[k + 1] = { math.cos(k * math.pi / 4), math.sin(k * math.pi / 4) }
end

local DISC_SPACING = 1300

-- spec: clearance (m), min_depth (m or nil), threats, threat_weight, start ({x, y}),
-- members (offsets {x, y} of other ships sailing along, which need water as well)
--
-- Deep water only, with clearance all round. Close to where the ship already is the
-- clearance is waived, so that a ship in a tight spot can always find a way out.
function RETPATH.naval_profile(spec)
    local clearance = spec.clearance
    local soft = clearance * 3
    local threats = spec.threats or {}
    local weight = spec.threat_weight or 0
    local start = spec.start
    local grace = math.min(clearance * 1.5, 2000)

    local function water(x, y)
        return RETPATH.surface(x, y) == SURFACE.WATER
    end

    local function near_start(x, y)
        return start and dist(x, y, start.x, start.y) <= grace
    end

    local function deep(x, y)
        if not spec.min_depth then
            return true
        end
        local depth = RETPATH.depth(x, y)
        return depth == nil or depth >= spec.min_depth
    end

    -- Points covering the whole disc, not only its rim: a small island could otherwise
    -- sit inside the clearance unseen. Dense enough that nothing much over a kilometre
    -- wide falls between them.
    local disc = {}
    local rings = math.max(1, math.ceil(clearance / DISC_SPACING))
    for ring = 1, rings do
        local radius = clearance * ring / rings
        local spokes = math.max(8, math.ceil(2 * math.pi * radius / DISC_SPACING))
        for k = 0, spokes - 1 do
            local a = 2 * math.pi * k / spokes
            disc[#disc + 1] = { radius * math.cos(a), radius * math.sin(a) }
        end
    end
    local members = spec.members or {}

    local function members_clear(x, y)
        for k = 1, #members do
            if not water(x + members[k].x, y + members[k].y) then
                return false
            end
        end
        return true
    end

    local profile = {}

    function profile.node(x, y)
        local close = near_start(x, y)
        if not water(x, y) then
            if close and RETPATH.surface(x, y) == SURFACE.SHALLOW_WATER then
                return 3
            end
            return nil
        end
        if not close then
            if not deep(x, y) or not members_clear(x, y) then
                return nil
            end
            for k = 1, #disc do
                if not water(x + disc[k][1], y + disc[k][2]) then
                    return nil
                end
            end
        end
        local shore = 0
        for k = 1, 8 do
            local s = SPOKES[k]
            if not water(x + s[1] * soft, y + s[2] * soft) then
                shore = shore + 1
            end
        end
        local cost = 1 + shore * 0.1
        if #threats > 0 then
            cost = cost + range_cost(x, y, threats, weight)
        end
        return cost
    end

    function profile.edge(ax, ay, bx, by, ma, mb)
        local length = dist(ax, ay, bx, by)
        if length > 1 then
            local step = math.max(150, math.min(clearance, 500))
            local n = math.max(1, math.ceil(length / step))
            -- Out to the clearance on both sides.
            local ox = -(by - ay) / length * clearance / rings
            local oy = (bx - ax) / length * clearance / rings
            local function beam_clear(x, y)
                for r = 1, rings do
                    if not (water(x + ox * r, y + oy * r) and water(x - ox * r, y - oy * r)) then
                        return false
                    end
                end
                return true
            end
            for k = 0, n do
                local x, y = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
                if near_start(x, y) then
                    local s = RETPATH.surface(x, y)
                    if s ~= SURFACE.WATER and s ~= SURFACE.SHALLOW_WATER then
                        return nil
                    end
                elseif not (water(x, y) and deep(x, y) and beam_clear(x, y)
                    and members_clear(x, y)) then
                    return nil
                end
            end
        end
        return length * (ma + mb) / 2
    end

    return profile
end

-- How far a ship can steam on a heading (radians) before running out of safe water.
function RETPATH.sea_room(profile, x, y, heading, limit)
    local step = 500
    local dx, dy = math.cos(heading) * step, math.sin(heading) * step
    local room = 0
    local px, py = x, y
    while room < limit do
        RETPATH.spend(0.25)
        local nx, ny = px + dx, py + dy
        if not profile.node(nx, ny) or not profile.edge(px, py, nx, ny, 1, 1) then
            break
        end
        px, py = nx, ny
        room = room + step
    end
    return math.min(room, limit)
end

-- Nearest passable point to (x, y), or nil.
function RETPATH.nearest_valid(profile, x, y, max_radius, step)
    if profile.node(x, y) then
        return x, y
    end
    for r = step, max_radius, step do
        for k = 1, 8 do
            local nx, ny = x + SPOKES[k][1] * r, y + SPOKES[k][2] * r
            if profile.node(nx, ny) then
                return nx, ny
            end
        end
        RETPATH.spend(1)
    end
    return nil
end

-- Ground profile ----------------------------------------------------------------------

local SLOPE_FREE = 0.10  -- gradient that costs nothing extra
local SLOPE_LIMIT = 0.60 -- about 31 degrees: no vehicle route
local SLOPE_PROBE = 40   -- metres

local slope_cache = {}

-- Gradient (rise over run) at a point. Terrain never changes, so this is cached for
-- every search on a 40 m lattice.
function RETPATH.slope(x, y)
    local i = math.floor(x / SLOPE_PROBE + 0.5)
    local j = math.floor(y / SLOPE_PROBE + 0.5)
    local row = slope_cache[i]
    if not row then
        row = {}
        slope_cache[i] = row
    end
    local value = row[j]
    if not value then
        local cx, cy = i * SLOPE_PROBE, j * SLOPE_PROBE
        local gx = RETPATH.ground_height(cx + SLOPE_PROBE, cy)
            - RETPATH.ground_height(cx - SLOPE_PROBE, cy)
        local gy = RETPATH.ground_height(cx, cy + SLOPE_PROBE)
            - RETPATH.ground_height(cx, cy - SLOPE_PROBE)
        value = math.sqrt(gx * gx + gy * gy) / (2 * SLOPE_PROBE)
        row[j] = value
    end
    return value
end

-- nil when impassable
local function ground_cost(x, y, off_road)
    local surface = RETPATH.surface(x, y)
    if surface == SURFACE.WATER then
        return nil
    end
    if surface == SURFACE.ROAD then
        return 1
    end
    local slope = RETPATH.slope(x, y)
    if slope > SLOPE_LIMIT then
        return nil
    end
    local cost = off_road
    if slope > SLOPE_FREE then
        cost = cost + (slope - SLOPE_FREE) * 6
    end
    if surface == SURFACE.SHALLOW_WATER then
        cost = cost + 5
    elseif surface == SURFACE.RUNWAY then
        -- Passable, because objectives are often on an airfield, but a killing ground.
        cost = cost + 3
    end
    return cost
end

local MAX_LOS_THREATS = 6
local EXPOSURE_CELL = 100
local EYE = 2

-- spec:
--   off_road       cost multiplier off roads (>= 1)
--   threats        list of hostile threats
--   threat_weight  cost of being in weapon range
--   los_weight     cost of being seen by a threat in weapon range
--   ignore         { x, y, radius }: no threat cost around an attack objective
function RETPATH.ground_profile(spec)
    local off_road = spec.off_road or 1.05
    local threats = spec.threats or {}
    local ignore = spec.ignore
    local exposure = {}

    -- Threat cost, cached on a lattice because line of sight checks are expensive.
    local function exposure_at(x, y)
        local i = math.floor(x / EXPOSURE_CELL + 0.5)
        local j = math.floor(y / EXPOSURE_CELL + 0.5)
        local row = exposure[i]
        if not row then
            row = {}
            exposure[i] = row
        end
        local cost = row[j]
        if cost then
            return cost
        end
        local cx, cy = i * EXPOSURE_CELL, j * EXPOSURE_CELL
        cost = 0
        if not (ignore and dist(cx, cy, ignore.x, ignore.y) < ignore.radius) then
            local near = {}
            for k = 1, #threats do
                local t = threats[k]
                local d = dist(cx, cy, t.x, t.y)
                if d < t.range then
                    near[#near + 1] = { d = d, t = t }
                end
            end
            if #near > 0 then
                table.sort(near, function(a, b)
                    return a.d < b.d
                end)
                local eye = { x = cx, y = RETPATH.ground_height(cx, cy) + EYE, z = cy }
                for k = 1, math.min(#near, MAX_LOS_THREATS) do
                    local t = near[k].t
                    cost = cost + (spec.threat_weight or 0) * (1 - near[k].d / t.range)
                    if (spec.los_weight or 0) > 0 then
                        RETPATH.spend(0.25)
                        local seat = RETPATH.ground_height(t.x, t.y) + EYE
                        if land.isVisible(eye, { x = t.x, y = seat, z = t.y }) then
                            cost = cost + spec.los_weight
                        end
                    end
                end
            end
        end
        row[j] = cost
        return cost
    end

    local profile = { exposure = exposure_at }

    function profile.node(x, y)
        local cost = ground_cost(x, y, off_road)
        if cost and #threats > 0 then
            cost = cost + exposure_at(x, y)
        end
        return cost
    end

    function profile.edge(ax, ay, bx, by, ma, mb)
        local length = dist(ax, ay, bx, by)
        local n = math.max(1, math.ceil(length / 50))
        local worst = 1
        for k = 1, n - 1 do
            local x, y = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
            local cost = ground_cost(x, y, 1)
            if not cost then
                return nil
            end
            if cost > worst then
                worst = cost
            end
        end
        -- Terrain between the ends counts at its worst, so a ford or a steep bank
        -- cannot hide between two good points.
        return length * math.max((ma + mb) / 2, worst)
    end

    if spec.bridges ~= false then
        profile.links = RETPATH.bridge_links
    end

    return profile
end

-- Bridges -------------------------------------------------------------------------------
--
-- DCS does not reliably report a bridge as road surface, so bridges are found through
-- the road network instead: when water blocks the way and both banks are near a road,
-- and the road between them is hardly longer than the straight line, it is a crossing.

local BRIDGE_CELLS = 8
local BRIDGE_DETOUR = 1.6
local ROAD = "roads"

local function road_point(search, node)
    if node.road == nil then
        node.road = false
        local ok, x, y = pcall(land.getClosestPointOnRoads, ROAD, node.x, node.y)
        if ok and type(x) == "number" and dist(x, y, node.x, node.y) <= 1.5 * search.delta then
            node.road = { x = x, y = y }
        end
    end
    return node.road or nil
end

-- Road distance and points between two road points, or nil.
function RETPATH.road_path(ax, ay, bx, by)
    RETPATH.spend(8)
    local ok, path = pcall(land.findPathOnRoads, ROAD, ax, ay, bx, by)
    if not ok or type(path) ~= "table" or #path < 2 then
        return nil
    end
    local points = {}
    for _, p in ipairs(path) do
        points[#points + 1] = { x = p.x, y = p.y, road = true }
    end
    return RETPATH.path_length(points), points
end

function RETPATH.bridge_links(search, node)
    local links = {}
    if not node.i then
        return links
    end
    for k = 1, 8 do
        local di, dj = RETPATH.STEPS[k][1], RETPATH.STEPS[k][2]
        local x, y = node.x + di * search.delta, node.y + dj * search.delta
        local next_node = search:_Cell(node.i + di, node.j + dj)
        local blocked = not next_node or not search:_IsValidNeighbour(node, next_node)
        if blocked then
            local mx, my = (node.x + x) / 2, (node.y + y) / 2
            local wet = RETPATH.surface(x, y) == SURFACE.WATER
                or RETPATH.surface(mx, my) == SURFACE.WATER
            local from = wet and road_point(search, node)
            if from then
                for n = 1, BRIDGE_CELLS do
                    local far = search:_Cell(node.i + di * n, node.j + dj * n)
                    if far then
                        local to = road_point(search, far)
                        if to then
                            local direct = dist(from.x, from.y, to.x, to.y)
                            local length, points = RETPATH.road_path(from.x, from.y, to.x, to.y)
                            if length and length <= direct * BRIDGE_DETOUR + 200 then
                                local total = dist(node.x, node.y, from.x, from.y) + length
                                    + dist(to.x, to.y, far.x, far.y)
                                links[#links + 1] = {
                                    node = far,
                                    cost = math.max(total, dist(node.x, node.y, far.x, far.y)),
                                    via = { points[1], points[#points] },
                                }
                            end
                        end
                        break -- only the first bank on this bearing is a crossing
                    end
                end
            end
        end
    end
    return links
end
