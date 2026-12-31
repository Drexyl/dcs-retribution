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

-- Does a unit block the place it stands on? The tolerances depend on that.
local spot, before
TEST:at(10, "measured: a place without a unit", function()
    local point = STARTS["Truck in the open-1"]
    local near = { x = point.x + 200, y = point.y }
    spot = assert(
        RECKONING.placement:clear_places(near, 100, 6)[1],
        "no clear ground near the open field"
    )
    before = describe(spot)
    coalition.addGroup(country.id.RUSSIA, Group.Category.GROUND, {
        name = "Probe",
        task = "Ground Nothing",
        units = {
            { name = "Probe-1", type = "Ural-375", x = spot.x, y = spot.y, heading = 0 },
        },
    })
    return true, before
end)
TEST:at(25, "measured: the same place with a unit", function()
    assert(Unit.getByName("Probe-1"), "the unit was not created")
    return true, describe(spot)
end)

local function moved(prefix, count)
    return function()
        local details, far = {}, 0
        for i = 1, count do
            local distance = from_start(prefix .. "-" .. i)
            details[i] = string.format("%.0f m", distance)
            far = far + (distance > 5 and 1 or 0)
        end
        -- One of them may have been in a gap between the trees.
        return far >= count - 1, "moved " .. table.concat(details, ", ")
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
    TEST:at(15, "moved: " .. name, moved(name, 4))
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
    for _, list in ipairs({ dead_events, unit_lost_events, kill_events }) do
        for _, name in ipairs(list) do
            if STARTS[name] then
                return false, name .. " was reported as lost"
            end
        end
    end
    return true
end)

-- The attack that failed in test 1, on trucks in the same wood.
TEST:within(840, "attack on the moved trucks", TEST.losses("Trucks in the wood", 4))
