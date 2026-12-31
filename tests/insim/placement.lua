-- Are ground units moved out of trees, buildings and water?

TEST:start("3-placement", 15)

local TOLERANCE = 20

-- What DCS says about a place: how much free ground it finds around it.
local function describe(point)
    local ok, near = pcall(RECKONING.placement.clear_places, RECKONING.placement, point, 50, 6)
    if not ok then
        return "Disposition failed: " .. tostring(near)
    end
    local scenery = 0
    world.searchObjects(Object.Category.SCENERY, {
        id = world.VolumeType.SPHERE,
        params = {
            point = { x = point.x, y = land.getHeight(point), z = point.y },
            radius = 50,
        },
    }, function()
        scenery = scenery + 1
        return true
    end)
    return string.format(
        "surface %d, %d clear places within 50 m, nearest %s, %d map objects",
        land.getSurfaceType(point),
        #near,
        near[1] and string.format("%.0f m away", near[1].away) or "none",
        scenery
    )
end

local function where(unit_name)
    local unit = assert(Unit.getByName(unit_name), unit_name .. " does not exist")
    local position = unit:getPoint()
    return { x = position.x, y = position.z }
end

local function from_start(name)
    local start, now = STARTS[name], where(name)
    return math.sqrt((start.x - now.x) ^ 2 + (start.y - now.y) ^ 2)
end

for name, point in pairs(STARTS) do
    TEST:at(5, "measured: " .. name, function()
        return true, describe(point)
    end)
end

-- How long the mission stood still.
TEST:at(5, "measured: the check of all units", function()
    local placement = RECKONING.placement
    return true,
        string.format(
            "%d units, %d queries, %.2f s, %d moved, %d groups stuck",
            placement.checked,
            placement.queries,
            placement.seconds or -1,
            #placement.moved,
            #placement.stuck
        )
end)

-- Of the places in a square around a point: how many are bad for a new unit?
-- @return the bad and the good ones, those in the middle first
local function survey_square(middle, size, step)
    local placement = RECKONING.placement
    local bad, good = {}, {}
    for dx = -size, size, step do
        for dy = -size, size, step do
            local point = { x = middle.x + dx, y = middle.y + dy }
            point.away = math.sqrt(dx * dx + dy * dy)
            local near_unit = false
            for _, other in pairs(placement.standing) do
                near_unit = near_unit
                    or math.sqrt((point.x - other.x) ^ 2 + (point.y - other.y) ^ 2) < 60
            end
            if not near_unit and land.getSurfaceType(point) == land.SurfaceType.LAND then
                local list = placement:is_good(point, false) and good or bad
                list[#list + 1] = point
            end
        end
    end
    local function by_distance(p, q)
        return p.away < q.away
    end
    table.sort(bad, by_distance)
    table.sort(good, by_distance)
    return bad, good
end

local function put_truck(name)
    return function(point)
        coalition.addGroup(country.id.RUSSIA, Group.Category.GROUND, {
            name = name,
            task = "Ground Nothing",
            units = {
                { name = name .. "-1", type = "Ural-375", x = point.x, y = point.y, heading = 0 },
            },
        })
    end
end

-- Open ground, found by script because the airfield's own ground counts as runway. What
-- DCS says about a wood means nothing if it says the same here.
local spot
TEST:at(10, "open ground is good for a new unit", function()
    local placement = RECKONING.placement
    local point = STARTS["Truck in the open-1"]
    local most = 0
    for _, place in ipairs(placement:clear_places(point, 1000, 40)) do
        local count = #placement:clear_places(place, 50, 6)
        if count > most and land.getSurfaceType(place) == land.SurfaceType.LAND then
            spot, most = place, count
        end
        if most >= 70 then
            break
        end
    end
    assert(spot, "no open ground near Kobuleti")
    placement:survey()
    local bad, good = survey_square(spot, 24, 8)
    local text = string.format("%d of %d places are bad; ", #bad, #bad + #good)
    local passed = #bad == 0 and #good > 0
    text = text .. describe(spot)
    put_truck("Probe")(spot)
    return passed, text
end)

-- Does a unit block the place it stands on, and does it still when it is gone? The
-- check of units that already exist depends on that.
TEST:at(25, "open ground is good for a unit that is there", function()
    assert(Unit.getByName("Probe-1"), "the unit was not created")
    return RECKONING.placement:is_good(spot, true), describe(spot)
end)
TEST:at(30, "measured: the same place, unit just removed", function()
    Group.getByName("Probe"):destroy()
    return true, describe(spot)
end)
TEST:at(32, "measured: the same place, unit gone for 2 s", function()
    return true, describe(spot)
end)
TEST:at(35, "removing a unit is not a loss", function()
    return not TEST.is_lost("Probe-1")
end)

local function moved(prefix, count)
    return function()
        local details, far = {}, 0
        for i = 1, count do
            local distance = from_start(prefix .. "-" .. i)
            details[i] = string.format("%.0f m", distance)
            far = far + (distance > 5 and 1 or 0)
        end
        -- They may stand in gaps between the trees, so this can't fail.
        return true, far .. " moved: " .. table.concat(details, ", ")
    end
end

local function clear(prefix, count)
    return function()
        for i = 1, count do
            local point = where(prefix .. "-" .. i)
            if not RECKONING.placement:is_good(point, true) then
                return false, prefix .. "-" .. i .. ": " .. describe(point)
            end
        end
        return true
    end
end

for _, name in ipairs({ "Trucks in the wood", "Scripted trucks in the wood" }) do
    TEST:at(15, "measured: moves of " .. name, moved(name, 4))
    TEST:at(15, "on clear ground: " .. name, clear(name, 4))
end
TEST:at(15, "on clear ground: Truck in the city", clear("Truck in the city", 1))
TEST:at(20, "on land: Scripted truck in the sea", function()
    assert(RECKONING.spawner:spawn("Scripted truck in the sea"), "not created")
    return clear("Scripted truck in the sea", 1)()
end)

for _, name in ipairs({
    "Truck in the open",
    "Truck on the runway",
    "Truck on the apron",
    "Soldier in the wood",
}) do
    TEST:at(15, "left alone: " .. name, function()
        local distance = from_start(name .. "-1")
        return distance < 5, string.format("%.0f m from its start", distance)
    end)
end

TEST:at(15, "ids survive the move", function()
    local group = assert(Group.getByName("Trucks in the wood"), "no group")
    local expected = EXPECTED_IDS["Trucks in the wood"]
    return tonumber(group:getID()) == expected,
        string.format("%s, expected %d", tostring(group:getID()), expected)
end)

TEST:at(15, "a move is not a loss", function()
    for name in pairs(STARTS) do
        if TEST.is_lost(name) then
            return false, name .. " was reported as lost"
        end
    end
    return true
end)

-- Does DCS see trees at all? This looks for the place with the least clear ground in the
-- hills around Kobuleti, which should be a dense wood, and puts blue cars where DCS
-- reports clear ground there and red trucks where it doesn't. Only somebody who looks can
-- tell whether that is right.
local SAMPLES, PER_STEP = 1500, 50
local densest, fewest, sampled = nil, math.huge, 0

local function mark(name, country_id, kind, points)
    local chosen = {}
    for _, point in ipairs(points) do
        local free = #chosen < 10
        for _, other in ipairs(chosen) do
            free = free
                and math.sqrt((point.x - other.x) ^ 2 + (point.y - other.y) ^ 2) > 50
        end
        if free then
            chosen[#chosen + 1] = point
            local label = name .. " " .. #chosen
            coalition.addGroup(country_id, Group.Category.GROUND, {
                name = label,
                task = "Ground Nothing",
                units = {
                    { name = label .. "-1", type = kind, x = point.x, y = point.y, heading = 0 },
                },
            })
        end
    end
end

timer.scheduleFunction(function()
    local placement, middle = RECKONING.placement, STARTS["Truck in the open-1"]
    for _ = 1, PER_STEP do
        sampled = sampled + 1
        local point = {
            x = middle.x + math.random(-25000, 25000),
            y = middle.y + math.random(0, 40000),
        }
        if land.getSurfaceType(point) == land.SurfaceType.LAND then
            local count = #placement:clear_places(point, 100, 6)
            if count < fewest then
                densest, fewest = point, count
            end
        end
    end
    return sampled < SAMPLES and timer.getTime() + 1 or nil
end, nil, timer.getTime() + 40)

TEST:at(90, "measured: the densest wood, now marked with cars and trucks", function()
    assert(densest, "no land was sampled")
    local placement = RECKONING.placement
    placement:survey()
    local bad, good = survey_square(densest, 300, 30)
    mark("Under trees", country.id.RUSSIA, "Ural-375", bad)
    mark("In a gap", country.id.USA, "Hummer", good)
    local position = { x = densest.x, y = land.getHeight(densest), z = densest.y }
    trigger.action.markToAll(9001, "Look here", position, true)
    trigger.action.outText(
        "Please take a screenshot of the F10 map at the mark 'Look here', and one with F7 "
            .. "from close by. Are the blue cars in gaps and the red trucks under trees?",
        600
    )
    local latitude, longitude = coord.LOtoLL(position)
    return true,
        string.format(
            "%d of %d places are bad, %d clear places within 100 m, at %.4f %.4f",
            #bad,
            #bad + #good,
            fewest,
            latitude,
            longitude
        )
end)

TEST:within(
    840,
    "attack on the moved trucks",
    TEST.attacked("Attackers of hidden", "Trucks in the wood", 4)
)
