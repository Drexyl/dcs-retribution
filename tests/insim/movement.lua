-- Do convoys, ships and front line groups get where they should?

TEST:start("5-movement", 25)

local function point_of(name)
    local group = Group.getByName(name)
    local unit = group and group:getUnit(1)
    return unit and unit:getPoint()
end

local starts = {}
for _, name in ipairs(WATCHED) do
    starts[name] = point_of(name)
end

local function moved(name)
    local now, start = point_of(name), starts[name]
    if not now or not start then
        return 0
    end
    return math.sqrt((now.x - start.x) ^ 2 + (now.z - start.z) ^ 2)
end

-- Those that have arrived are taken off the list, so remember them.
local known = {}
local function mover_of(name)
    for _, mover in ipairs(RECKONING.movement.movers) do
        known[mover.name] = mover
    end
    return known[name]
end
timer.scheduleFunction(mover_of, nil, timer.getTime() + 3)

local function has_moved(name, metres, rerouted)
    return function()
        local mover = mover_of(name)
        local times = mover and mover.rerouted or 0
        return moved(name) > metres and (rerouted == nil or (times > 0) == rerouted),
            string.format("moved %d m, %d new routes", moved(name), times)
    end
end

-- Roads ---------------------------------------------------------------------------

TEST:at(840, "convoy drives on without help", has_moved("Convoy", 1500, false))
-- It has orders to stay where it is, which is as good as stuck.
TEST:within(840, "held convoy is set going", has_moved("Held convoy", 300, true))

-- At sea --------------------------------------------------------------------------

local function on_land(points)
    for i = 2, #points do
        local a, b = points[i - 1], points[i]
        for step = 0, 200 do
            local place = {
                x = a.x + (b.x - a.x) * step / 200,
                y = a.y + (b.y - a.y) * step / 200,
            }
            if land.getSurfaceType(place) == land.SurfaceType.LAND then
                return true
            end
        end
    end
    return false
end

local function route_is_clear(name, rerouted)
    return function()
        local mover = mover_of(name)
        if not mover or not mover.start or mover.sounded < #mover.points then
            return false, "not checked"
        end
        local points = { mover.start }
        for _, point in ipairs(mover.points) do
            points[#points + 1] = point
        end
        return not on_land(points) and (mover.rerouted > 0) == rerouted,
            string.format("%d legs, %d new routes", #mover.points, mover.rerouted)
    end
end

TEST:within(180, "ship on a bad route goes around", route_is_clear("Lost freighter", true))
TEST:within(180, "planned route needs no change", route_is_clear("Freighter", false))
TEST:within(180, "patrol box is in deep water", route_is_clear("Fleet", false))
TEST:at(1380, "lost freighter sails", has_moved("Lost freighter", 3000))
TEST:at(1380, "freighter sails", has_moved("Freighter", 3000))
-- The first turn is after 6 km.
TEST:at(1380, "fleet turns", function()
    local position = Group.getByName("Fleet"):getUnit(1):getPosition()
    local start = FLEET_HEADING
    local heading = math.deg(math.atan2(position.x.z, position.x.x)) % 360
    local turn = math.abs((heading - start + 180) % 360 - 180)
    return turn > 45, string.format("turned %d degrees, moved %d m", turn, moved("Fleet"))
end)

-- What DCS knows about depth, which decides where ships may go.
TEST:at(20, "measured: depth", function()
    local texts = {}
    for _, name in ipairs({ "Fleet", "Freighter", "Lost freighter" }) do
        local point = point_of(name)
        local surface, depth = land.getSurfaceHeightWithSeabed({ x = point.x, y = point.z })
        texts[#texts + 1] =
            string.format("%s %.0f/%.0f m", name, surface or -1, depth or -1)
    end
    return true, table.concat(texts, ", ")
end)

-- Front line ----------------------------------------------------------------------

for _, name in ipairs(FORMATIONS) do
    TEST:at(600, name .. " advance", function()
        if RECKONING.frontline.held[name] then
            return true, string.format("holds at the water, moved %d m", moved(name))
        end
        return has_moved(name, 300)()
    end)
end

-- There is a lake in the way of some of them.
local swimmers = {}
local function look_for_swimmers()
    for _, name in ipairs(FORMATIONS) do
        local group = Group.getByName(name)
        for _, unit in ipairs(group and group:getUnits() or {}) do
            local point = unit:getPoint()
            local kind = land.getSurfaceType({ x = point.x, y = point.z })
            if kind == land.SurfaceType.WATER or kind == land.SurfaceType.SHALLOW_WATER then
                local id = unit:getName()
                swimmers[id] = swimmers[id]
                    or string.format("%s at %d s, x %d y %d", id, timer.getTime(), point.x, point.z)
            end
        end
    end
    return timer.getTime() + 5
end
timer.scheduleFunction(look_for_swimmers, nil, timer.getTime() + 5)
TEST:at(60, "routes around the lake", function()
    local frontline = RECKONING.frontline
    return frontline.checked == #FORMATIONS and frontline.detours + frontline.stopped > 0,
        string.format(
            "%d checked, %d detours, %d stop at the shore",
            frontline.checked,
            frontline.detours,
            frontline.stopped
        )
end)
TEST:at(1380, "no front line group in the water", function()
    local names = {}
    for _, text in pairs(swimmers) do
        names[#names + 1] = text
    end
    return #names == 0, table.concat(names, ", ")
end)
local first = point_of(FORMATIONS[1])
trigger.action.markToAll(9001, "Front line groups. Do they look right?", first, true)
