-- astar_naval.lua
--
-- Route planning for ships: cargo ships, warships ordered to move, and the formations
-- that follow a carrier.

if not RETPATH then
    return
end

local dist = RETPATH.dist
local NM = RETPATH.NM

local KIND = {
    cargo = { min_depth = 12, clearance = 500, threat_weight = 6, detour = 2.0 },
    warship = { min_depth = 10, clearance = 500, threat_weight = 2, detour = 1.5 },
    CV = { min_depth = 18, clearance = 1200, threat_weight = 6, detour = 2.5 },
    LHA = { min_depth = 14, clearance = 1000, threat_weight = 6, detour = 2.5 },
}
RETPATH.SHIP_KIND = KIND

local MAX_WAYPOINTS = 25
local MAX_SPEED = 16 -- m/s, what escorts may use to keep up
local TURN_MARGIN = 1500 -- metres a ship may run wide of its track after a turn

-- The depth a ship of this kind needs. If DCS reports less than that where the ship is
-- already floating, depth data is not usable here and is ignored.
function RETPATH.ship_min_depth(kind, x, y)
    local need = KIND[kind].min_depth
    local here = RETPATH.depth(x, y)
    if here == nil or here < need then
        return nil
    end
    return need
end

-- Largest distance from the lead to any other ship of the group.
function RETPATH.group_radius(name)
    local lead, group = RETPATH.group_lead(name)
    if not lead then
        return 0
    end
    local x, y = RETPATH.unit_xy(lead)
    local radius = 0
    for _, unit in ipairs(group:getUnits()) do
        local ux, uy = RETPATH.unit_xy(unit)
        radius = math.max(radius, dist(x, y, ux, uy))
    end
    return radius
end

-- Offsets from the lead to four points around every other ship of the group.
function RETPATH.group_members(name)
    local lead, group = RETPATH.group_lead(name)
    local members = {}
    if not lead then
        return members
    end
    local x, y = RETPATH.unit_xy(lead)
    for _, unit in ipairs(group:getUnits()) do
        local ux, uy = RETPATH.unit_xy(unit)
        if dist(x, y, ux, uy) > 1 then
            for k = 0, 3 do
                members[#members + 1] = {
                    x = ux - x + 500 * math.cos(k * math.pi / 2),
                    y = uy - y + 500 * math.sin(k * math.pi / 2),
                }
            end
        end
    end
    return members
end

-- Plan a sea route. Must run inside a job.
-- spec: name, side, kind, start, goal, clearance (optional), max_points (optional)
-- Returns a list of points from start to goal, or nil and the reason.
function RETPATH.plan_ship(spec)
    local kind = KIND[spec.kind]
    local clearance = spec.clearance or kind.clearance
    local min_depth = RETPATH.ship_min_depth(spec.kind, spec.start.x, spec.start.y)
    local threats = RETPATH.hostile_threats(spec.side, "naval", spec.name)
    local direct = dist(spec.start.x, spec.start.y, spec.goal.x, spec.goal.y)

    local function attempt(delta, margin, safe, weight, max_nodes)
        local profile = RETPATH.naval_profile({
            clearance = safe,
            min_depth = min_depth,
            threats = threats,
            threat_weight = weight,
            start = spec.start,
        })
        local gx, gy = RETPATH.nearest_valid(profile, spec.goal.x, spec.goal.y, 8000, 500)
        if not gx then
            return nil, "goal not reachable by water"
        end
        return RETPATH.search({
            start = spec.start,
            goal = { x = gx, y = gy },
            profile = profile,
            delta = delta,
            margin = margin,
            max_nodes = max_nodes,
            max_points = spec.max_points or MAX_WAYPOINTS,
            smooth_step = math.min(delta, 1000),
        })
    end

    local function plan(weight)
        local base = math.max(500, math.min(3000, direct / 25))
        local margin = math.max(20000, direct * 0.6)
        local points, reason = attempt(base, margin, clearance, weight, 8000)
        if not points then
            points, reason = attempt(math.max(400, base / 2), margin * 1.5,
                math.max(300, clearance / 2), weight, 12000)
        end
        if not points then
            -- Straits, canals and fjords.
            points, reason = attempt(math.max(200, base / 4), margin, 150, weight, 20000)
        end
        return points, reason
    end

    local points, reason = plan(#threats > 0 and kind.threat_weight or 0)
    if points and #threats > 0 then
        local safe_length = RETPATH.path_length(points)
        if safe_length > math.max(direct * kind.detour, direct + 10000) then
            -- Only worth it if the land, not the threat, makes it this long.
            local plain = plan(0)
            if plain and safe_length > RETPATH.path_length(plain) * kind.detour then
                points = plan(kind.threat_weight / 4) or plain
                if RETPATH.path_length(points) > RETPATH.path_length(plain) * kind.detour then
                    points = plain
                end
            end
        end
    end
    return points, reason
end

-- Send a ship group along points, starting from where it is now. Each point may carry
-- its own speed (m/s) and an original waypoint table to keep.
function RETPATH.sail(name, points, speed)
    local lead = RETPATH.group_lead(name)
    if not lead then
        return false
    end
    local x, y = RETPATH.unit_xy(lead)
    local route = { RETPATH.waypoint(x, y, speed) }
    for _, p in ipairs(points) do
        if p.original then
            local wp = RETPATH.copy(p.original)
            wp.x, wp.y = p.x, p.y
            wp.ETA_locked = false
            wp.speed_locked = true
            route[#route + 1] = wp
        else
            route[#route + 1] = RETPATH.waypoint(p.x, p.y, p.speed or speed)
        end
    end
    return RETPATH.set_route(name, route)
end

-- Cargo ships and warships on the move ------------------------------------------------

local function plan_group(entry)
    local lead = RETPATH.group_lead(entry.name)
    if not lead then
        return nil
    end
    local x, y = RETPATH.unit_xy(lead)
    local from = { x = x, y = y }
    local kind = KIND[entry.kind]
    local clearance = math.min(3000, math.max(kind.clearance, RETPATH.group_radius(entry.name) + 200))
    local threats = RETPATH.hostile_threats(entry.side, "naval", entry.name)
    local route, changed = {}, false
    for index = entry.next_point, #entry.template do
        local original = entry.template[index]
        local goal = { x = original.x, y = original.y }
        local check = RETPATH.naval_profile({
            clearance = math.min(clearance, 500),
            min_depth = RETPATH.ship_min_depth(entry.kind, from.x, from.y),
            threats = threats,
            threat_weight = kind.threat_weight,
            start = from,
        })
        local length = dist(from.x, from.y, goal.x, goal.y)
        local cost = RETPATH.line_cost(check, from.x, from.y, goal.x, goal.y, 1000)
        local speed = original.speed
        if length < 1000 or (cost and cost <= length * 1.25) then
            route[#route + 1] = { x = goal.x, y = goal.y, original = original, leg = index }
        else
            local points, reason = RETPATH.plan_ship({
                name = entry.name,
                side = entry.side,
                kind = entry.kind,
                start = from,
                goal = goal,
                clearance = clearance,
            })
            if not points then
                RETPATH.warn(string.format("%s: keeping its route, leg %d: %s", entry.name,
                    index, tostring(reason)))
                return nil
            end
            changed = true
            for i = 2, #points - 1 do
                route[#route + 1] = { x = points[i].x, y = points[i].y, speed = speed }
            end
            local last = points[#points]
            route[#route + 1] = { x = last.x, y = last.y, original = original, leg = index }
        end
        from = { x = route[#route].x, y = route[#route].y }
    end
    return route, changed
end

local function submit_ship(entry)
    entry.job = RETPATH.submit(entry.name, RETPATH.PRIORITY.SHIP, function()
        local route, changed = plan_group(entry)
        return { route = route, changed = changed }
    end, function(result)
        entry.job = nil
        local route = result and result.route
        if not route or #route == 0 or not (result.changed or entry.force) then
            return
        end
        local speed = route[1].speed or (route[1].original and route[1].original.speed) or 6
        if RETPATH.sail(entry.name, route, speed) then
            entry.route = route
            entry.force = false
            RETPATH.draw(entry.name, route, entry.side)
        end
    end)
end

function RETPATH.start_ships(items)
    RETPATH.ships = {}
    for _, item in pairs(items or {}) do
        local template = RETPATH.template_route(item.group)
        if RETPATH.group_lead(item.group) and template and #template >= 2 then
            local entry = {
                name = item.group,
                kind = KIND[item.kind] and item.kind or "warship",
                side = item.side == "blue" and coalition.side.BLUE or coalition.side.RED,
                template = template,
                next_point = 2,
            }
            RETPATH.ships[entry.name] = entry
            submit_ship(entry)
            RETPATH.watch(entry.name, {
                expect_moving = function()
                    local lead = RETPATH.group_lead(entry.name)
                    if not lead or entry.job then
                        return false
                    end
                    local x, y = RETPATH.unit_xy(lead)
                    -- Drop the legs already sailed, so that a new plan goes forward.
                    while entry.next_point < #entry.template do
                        local wp = entry.template[entry.next_point]
                        if dist(x, y, wp.x, wp.y) > 1500 then
                            break
                        end
                        entry.next_point = entry.next_point + 1
                    end
                    local last = entry.template[#entry.template]
                    if entry.route then
                        last = entry.route[#entry.route]
                    end
                    return dist(x, y, last.x, last.y) > 3000
                end,
                replan = function()
                    entry.force = true
                    submit_ship(entry)
                end,
            })
        end
    end
end

-- Formations ------------------------------------------------------------------------------

-- Where a group is relative to a lead: metres forward and to the right.
function RETPATH.formation_offset(lead_unit, heading, name)
    local unit = RETPATH.group_lead(name)
    if not unit then
        return nil
    end
    local lx, ly = RETPATH.unit_xy(lead_unit)
    local x, y = RETPATH.unit_xy(unit)
    local dx, dy = x - lx, y - ly
    local c, s = math.cos(heading), math.sin(heading)
    return { forward = dx * c + dy * s, right = -dx * s + dy * c }
end

local function offset_point(p, heading, offset, scale)
    local c, s = math.cos(heading), math.sin(heading)
    local f, r = offset.forward * scale, offset.right * scale
    return p.x + f * c - r * s, p.y + f * s + r * c
end

local function mean_heading(a, b)
    return math.atan2(math.sin(a) + math.sin(b), math.cos(a) + math.cos(b))
end

local SCALES = { 1, 0.6, 0.3 }
local RINGS = { 2000, 5000, 8000 }

-- Where an escort could be, best first: its station, closed up, then anywhere around the
-- lead, as close to its own side as possible.
local function places_near(p, heading, offset)
    local places = {}
    for _, scale in ipairs(SCALES) do
        local x, y = offset_point(p, heading, offset, scale)
        places[#places + 1] = { x = x, y = y, d = -scale }
    end
    local sx, sy = offset_point(p, heading, offset, 0.6)
    for _, ring in ipairs(RINGS) do
        for k = 0, 11 do
            local x = p.x + math.cos(k * math.pi / 6) * ring
            local y = p.y + math.sin(k * math.pi / 6) * ring
            places[#places + 1] = { x = x, y = y, d = dist(x, y, sx, sy) }
        end
    end
    table.sort(places, function(a, b)
        return a.d < b.d
    end)
    return places
end

-- Points from previous (exclusive) to a safe place near the lead (inclusive), or nil.
-- A straight leg if there is one, otherwise a search round whatever is in the way.
local function escort_leg(profile, previous, p, heading, offset)
    local first
    for _, place in ipairs(places_near(p, heading, offset)) do
        RETPATH.spend(1)
        if profile.node(place.x, place.y) then
            first = first or place
            if RETPATH.line_cost(profile, previous.x, previous.y, place.x, place.y, 500) then
                return { place }
            end
        end
    end
    if not first then
        return nil
    end
    local points = RETPATH.search({
        start = previous,
        goal = first,
        profile = profile,
        delta = 1000,
        margin = 20000,
        max_nodes = 3000,
        max_points = 8,
        smooth_step = 500,
    })
    if not points then
        return nil
    end
    table.remove(points, 1)
    return points
end

-- The route that keeps an escort in its place in the formation along a lead's route.
-- points: the lead's route, starting at its current position. Where the escort's place
-- is not safe water the formation closes up, then takes any safe place near the lead,
-- and finally falls into trail, opening out again as soon as there is room. With an axis
-- (a heading) the formation keeps pointing that way instead of swinging round at every
-- turn. profiles are tried in order, widest clearance first. Must run inside a job.
function RETPATH.formation_route(points, from, offset, rank, profiles, speed, axis)
    local route = {}
    local previous = from
    for k = 2, #points do
        local before, p, after = points[k - 1], points[k], points[k + 1]
        local incoming = RETPATH.heading(before.x, before.y, p.x, p.y)
        local heading = axis or incoming
        if after and not axis then
            heading = mean_heading(incoming, RETPATH.heading(p.x, p.y, after.x, after.y))
        end
        local leg
        for _, profile in ipairs(profiles) do
            leg = escort_leg(profile, previous, p, heading, offset)
            if leg then
                break
            end
        end
        if not leg then
            local x, y = p.x, p.y
            if not after then
                -- Stop short of the lead instead of on top of it.
                local back = math.min(1000 * rank, dist(before.x, before.y, p.x, p.y) * 0.8)
                x = p.x - math.cos(incoming) * back
                y = p.y - math.sin(incoming) * back
            end
            leg = { { x = x, y = y } }
        end
        local lead_leg = dist(before.x, before.y, p.x, p.y)
        local own_leg = dist(previous.x, previous.y, leg[1].x, leg[1].y) + RETPATH.path_length(leg)
        local ratio = lead_leg > 100 and own_leg / lead_leg or 1
        local leg_speed = (p.speed or speed) * math.max(0.7, math.min(1.35, ratio))
        for _, place in ipairs(leg) do
            route[#route + 1] = { x = place.x, y = place.y, speed = math.min(MAX_SPEED, leg_speed) }
        end
        previous = { x = leg[#leg].x, y = leg[#leg].y }
    end
    return route
end

-- Send every escort along with the lead. escorts: list of { name, offset }.
function RETPATH.sail_formation(escorts, points, speed, kind, axis)
    for rank, escort in ipairs(escorts) do
        local unit = RETPATH.group_lead(escort.name)
        if unit and escort.offset then
            local x, y = RETPATH.unit_xy(unit)
            if escort.job then
                escort.job.cancelled = true
            end
            escort.job = RETPATH.submit(escort.name, RETPATH.PRIORITY.CARRIER, function()
                local radius = RETPATH.group_radius(escort.name)
                local members = RETPATH.group_members(escort.name)
                local depth = RETPATH.ship_min_depth(kind, x, y) and KIND.warship.min_depth
                local function profile(clearance, with_members)
                    return RETPATH.naval_profile({
                        clearance = clearance,
                        min_depth = depth,
                        start = { x = x, y = y },
                        members = with_members and members or nil,
                    })
                end
                -- Room for the whole group whichever way it turns, then room for every
                -- ship where it is now, then room for the lead.
                local profiles = { profile(math.min(8000, radius + TURN_MARGIN)) }
                if #members > 0 then
                    profiles[2] = profile(800, true)
                    profiles[3] = profile(800)
                end
                profiles[#profiles + 1] = profile(400)
                return RETPATH.formation_route(points, { x = x, y = y }, escort.offset, rank,
                    profiles, speed, axis)
            end, function(route)
                escort.job = nil
                if route and #route > 0 then
                    RETPATH.sail(escort.name, route, speed)
                end
            end)
        end
    end
end
