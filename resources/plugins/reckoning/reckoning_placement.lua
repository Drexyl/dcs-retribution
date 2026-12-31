-- Finds ground units that stand in trees, buildings or water, and moves them to clear
-- ground nearby.
--
-- Used for groups that are created by script, before they are created, and if the
-- setting asks for it once at mission start for the groups in the mission file.
--
-- DCS offers no "is there a tree here". MOOSE says that Disposition.getSimpleZones, which
-- it wraps as UTILS.GetSimpleZones, avoids trees and buildings: it returns places that
-- have clear ground around them. So a unit counts as badly placed if no such place is
-- close to it. DCS doesn't document the function, and in the one wood where it was tried
-- (DCS 2.9.34, see tests/insim) it called every place clear. So don't count on it for
-- trees. Water is checked separately and doesn't depend on it.
--
-- Trees don't matter to infantry, for whom they are cover, to whatever stands on a road
-- or a runway, which never count as clear ground, and to the trucks that serve a
-- helipad, which have to stay close to it.

RECKONING.placement = {
    checked = 0,
    moved = {},
    stuck = {},
    -- How often DCS was asked for clear places.
    queries = 0,
    -- Where every unit stands or is going to stand, by name and by square.
    standing = {},
    squares = {},
    helipads = {},
}

local placement = RECKONING.placement

-- Metres.
local CLEAR = 6 -- free ground that a vehicle needs around it
local OPEN = 15 -- free ground to look for first, so that it can also be seen
local SPACING = 15 -- between a unit that is moved and everything else
local SHIP_SPACING = 500
local HELIPAD_SPACING = 80 -- from the middle of a FARP, which can have several pads
local NEAR = 100 -- a unit moves this far on its own; beyond it the group moves
local FAR = 500 -- nothing is moved further than this, except out of the water
-- How far the nearest clear place may be from a unit that stands well. DCS counts units
-- as obstacles, so one that already exists has nothing clear within 16 to 18 m (measured
-- in DCS 2.9.34). In open country the nearest place is 5 to 7 m away.
--
-- The check of existing units is therefore coarse. It misses a unit under trees with a
-- gap within 20 m, and it moves units in the middle of a dense group in the open.
local TOLERANCE_NEW = 8
local TOLERANCE_EXISTING = 20
-- Vehicles this close to a helipad serve it, and moved away they couldn't.
local HELIPAD_RANGE = 150
-- Waypoints this close to where the group was move along with it. Groups at the front
-- line form up just ahead of where they start.
local ROUTE_RANGE = 200
-- The mission stands still during the check at its start, so that has to end.
local MAX_QUERIES = 5000

local SHORE_STEP = 50
local SHORE_MAX = 2000
local SEA_MAX = 13000

local OFF = "Off"
local EVERYTHING = "All ground units"

local function surface(point)
    return land.getSurfaceType({ x = point.x, y = point.y })
end

local function is_wet(point)
    local kind = surface(point)
    return kind == land.SurfaceType.WATER or kind == land.SurfaceType.SHALLOW_WATER
end

local function is_paved(point)
    local kind = surface(point)
    return kind == land.SurfaceType.ROAD or kind == land.SurfaceType.RUNWAY
end

local function distance(a, b)
    return math.sqrt((a.x - b.x) ^ 2 + (a.y - b.y) ^ 2)
end

local function is_infantry(unit)
    if not unit.type then
        return false
    end
    local ok, description = pcall(Unit.getDescByName, unit.type)
    local attributes = ok and description and description.attributes
    return attributes and attributes["Infantry"] == true or false
end

-- What stands where -----------------------------------------------------------------

local function square_of(point)
    return math.floor(point.x / SPACING), math.floor(point.y / SPACING)
end

--- Notes where something stands, instead of where it stood before.
function placement:put(name, point)
    local old = self.standing[name]
    if old then
        self.squares[old.square][name] = nil
    end
    local a, b = square_of(point)
    local square = a .. "/" .. b
    self.standing[name] = { x = point.x, y = point.y, square = square }
    self.squares[square] = self.squares[square] or {}
    self.squares[square][name] = true
end

--- Whether a place is far enough from everything.
-- @param ignored the names of units that don't count, as keys
function placement:is_free(point, ignored)
    for _, helipad in ipairs(self.helipads) do
        if distance(point, helipad) < HELIPAD_SPACING then
            return false
        end
    end
    local a, b = square_of(point)
    for i = a - 1, a + 1 do
        for j = b - 1, b + 1 do
            for name in pairs(self.squares[i .. "/" .. j] or {}) do
                if
                    not (ignored and ignored[name])
                    and distance(point, self.standing[name]) < SPACING
                then
                    return false
                end
            end
        end
    end
    return true
end

--- Finds out where everything stands.
-- @param entries groups that are about to be created
function placement:survey(entries)
    self.standing, self.squares, self.helipads = {}, {}, {}
    local function put_object(object)
        local position = object:getPoint()
        self:put(object:getName(), { x = position.x, y = position.z })
    end
    for _, side in pairs(coalition.side) do
        for _, category in ipairs({ Group.Category.GROUND, Group.Category.SHIP }) do
            for _, group in pairs(coalition.getGroups(side, category) or {}) do
                for _, unit in pairs(group:getUnits() or {}) do
                    pcall(put_object, unit)
                end
            end
        end
        for _, static in pairs(coalition.getStaticObjects(side) or {}) do
            pcall(put_object, static)
        end
    end
    for _, airbase in pairs(world.getAirbases() or {}) do
        if airbase:getDesc().category == Airbase.Category.HELIPAD then
            local position = airbase:getPoint()
            local point = { x = position.x, y = position.z }
            self.helipads[#self.helipads + 1] = point
            self:put(airbase:getName(), point)
        end
    end
    for _, entry in ipairs(entries or {}) do
        for _, unit in ipairs(entry.group.units or {}) do
            self:put(unit.name, unit)
        end
    end
end

function placement:serves_helipad(point)
    for _, helipad in ipairs(self.helipads) do
        if distance(point, helipad) < HELIPAD_RANGE then
            return true
        end
    end
    return false
end

-- Clear ground ----------------------------------------------------------------------

function placement:knows_trees()
    return Disposition ~= nil and Disposition.getSimpleZones ~= nil
end

--- Places on land around a point with free ground around them, nearest first.
-- @param radius how far to look
-- @param clear how much free ground each place needs around it
function placement:clear_places(point, radius, clear)
    local center = { x = point.x, y = land.getHeight(point), z = point.y }
    local places = {}
    self.queries = self.queries + 1
    -- The free ground around a place has to lie within the circle that DCS searches.
    local found_places = UTILS.GetSimpleZones(center, radius + clear, clear, 1000)
    for _, found in pairs(found_places or {}) do
        local place = { x = found.x, y = found.z or found.y }
        place.away = distance(place, point)
        if place.away <= radius and surface(place) == land.SurfaceType.LAND then
            places[#places + 1] = place
        end
    end
    table.sort(places, function(a, b)
        return a.away < b.away
    end)
    return places
end

--- Whether a unit can stand here.
-- @param exists true if the unit is already there
function placement:is_good(point, exists)
    if is_wet(point) then
        return false
    end
    if
        is_paved(point)
        or not self:knows_trees()
        or is_infantry(point)
        or self:serves_helipad(point)
    then
        return true
    end
    local tolerance = exists and TOLERANCE_EXISTING or TOLERANCE_NEW
    return #self:clear_places(point, tolerance, CLEAR) > 0
end

--- The nearest point that passes a test, looking in circles.
local function search(point, step, limit, test)
    for radius = step, limit, step do
        for i = 0, 15 do
            local angle = i * math.pi / 8
            local place = {
                x = point.x + radius * math.cos(angle),
                y = point.y + radius * math.sin(angle),
            }
            if test(place) then
                return place
            end
        end
    end
    return nil
end

--- A place for one unit that is no further away than the limit, or than that from
-- the shore if the unit is in the water.
function placement:place_for(unit, limit, ignored)
    local point = unit
    -- Better among the trees than in the water.
    local ashore = nil
    if is_wet(unit) then
        ashore = search(unit, SHORE_STEP, SHORE_MAX, function(place)
            return not is_wet(place) and self:is_free(place, ignored)
        end)
        if not ashore or is_infantry(unit) or not self:knows_trees() then
            return ashore
        end
        point = ashore
    end
    for _, clear in ipairs({ OPEN, CLEAR }) do
        local radius = math.min(25, limit)
        while true do
            for _, place in ipairs(self:clear_places(point, radius, clear)) do
                if self:is_free(place, ignored) then
                    return place
                end
            end
            if radius >= limit then
                break
            end
            radius = math.min(radius * 2, limit)
        end
    end
    return ashore
end

--- A new middle for a whole group, with room for its formation.
function placement:place_for_group(units, ignored)
    local middle = { x = 0, y = 0 }
    for _, unit in ipairs(units) do
        middle.x = middle.x + unit.x / #units
        middle.y = middle.y + unit.y / #units
    end
    local size = 0
    for _, unit in ipairs(units) do
        size = math.max(size, distance(unit, middle))
    end
    if size > FAR / 2 then
        return nil
    end
    for _, place in ipairs(self:clear_places(middle, FAR, size + CLEAR)) do
        local dx, dy = place.x - middle.x, place.y - middle.y
        local free = true
        for _, unit in ipairs(units) do
            local target = { x = unit.x + dx, y = unit.y + dy }
            free = free and not is_wet(target) and self:is_free(target, ignored)
        end
        if free then
            return dx, dy
        end
    end
    return nil
end

--- Moves the badly placed units in a group's table. The caller creates the group.
-- @param exists true if the group is already in the mission
-- @return whether anything was moved.
function placement:fix(template, exists)
    local units = template.units
    local bad = {}
    for _, unit in ipairs(units) do
        self.checked = self.checked + 1
        self:put(unit.name, unit)
        if not self:is_good(unit, exists) then
            bad[#bad + 1] = unit
        end
    end
    if #bad == 0 then
        return false
    end

    -- The new places are only written to the table once they are all known.
    local targets, missing = {}, false
    local leaving = {}
    for _, unit in ipairs(bad) do
        leaving[unit.name] = true
    end
    local function find(limit)
        targets, missing = {}, false
        local ignored = {}
        for name in pairs(leaving) do
            ignored[name] = true
        end
        for _, unit in ipairs(bad) do
            local place = self:place_for(unit, limit, ignored)
            targets[unit] = place
            if place then
                -- Taken from now on.
                self:put(unit.name, place)
                ignored[unit.name] = nil
            else
                missing = true
            end
        end
    end
    find(NEAR)
    if missing and self:knows_trees() then
        -- In a wood or a town. Move the group as it stands, so that it isn't
        -- scattered along the edges.
        local dx, dy
        if #bad * 2 > #units then
            local own = {}
            for _, unit in ipairs(units) do
                own[unit.name] = true
            end
            dx, dy = self:place_for_group(units, own)
        end
        if dx then
            targets, missing = {}, false
            for _, unit in ipairs(units) do
                targets[unit] = { x = unit.x + dx, y = unit.y + dy }
            end
        else
            find(FAR)
        end
    end

    local changed = false
    local first = units[1]
    local before = { x = first.x, y = first.y }
    for _, unit in ipairs(units) do
        local place = targets[unit]
        if place then
            self.moved[#self.moved + 1] = {
                name = unit.name,
                x = place.x,
                y = place.y,
                distance = distance(unit, place),
            }
            unit.x, unit.y = place.x, place.y
            changed = true
        end
        self:put(unit.name, unit)
    end
    if missing then
        self.stuck[#self.stuck + 1] = template.name
        RECKONING.log:warn(
            "%s: found no clear ground nearby for every unit",
            tostring(template.name)
        )
    end
    self:move_route(template, before)
    return changed
end

--- Moves the start of a group's route along with its first unit.
-- @param before where that unit was
function placement:move_route(template, before)
    local first = template.units[1]
    local dx, dy = first.x - before.x, first.y - before.y
    local points = { template }
    for i, point in ipairs(template.route and template.route.points or {}) do
        if i > 1 and distance(point, before) > ROUTE_RANGE then
            break
        end
        points[#points + 1] = point
    end
    for _, point in ipairs(points) do
        if point.x and point.y then
            point.x, point.y = point.x + dx, point.y + dy
        end
    end
end

--- The same for ships that would be created on land. Those that are there from the
-- start are moved by land_relocate.lua.
function placement:fix_ships(template)
    local function is_deep(point)
        return surface(point) == land.SurfaceType.WATER
    end
    -- Ships need more room than the squares are made for, but there are few of them.
    local function is_clear_of_others(unit, place)
        for name, other in pairs(self.standing) do
            if name ~= unit.name and distance(place, other) < SHIP_SPACING then
                return false
            end
        end
        return true
    end
    local function is_open_sea(place)
        for i = 0, 7 do
            local angle = i * math.pi / 4
            for _, away in ipairs({ 0, 250, 500 }) do
                local x = place.x + away * math.cos(angle)
                local y = place.y + away * math.sin(angle)
                if not is_deep({ x = x, y = y }) then
                    return false
                end
            end
        end
        return true
    end
    for _, unit in ipairs(template.units) do
        self:put(unit.name, unit)
    end
    local first = template.units[1]
    local before = { x = first.x, y = first.y }
    for _, unit in ipairs(template.units) do
        if not is_wet(unit) then
            local place = search(unit, 200, SEA_MAX, function(place)
                return is_deep(place)
                    and is_open_sea(place)
                    and is_clear_of_others(unit, place)
            end)
            if place then
                place.name, place.distance = unit.name, distance(unit, place)
                self.moved[#self.moved + 1] = place
                unit.x, unit.y = place.x, place.y
                self:put(unit.name, unit)
            else
                self.stuck[#self.stuck + 1] = template.name
            end
        end
    end
    self:move_route(template, before)
end

--- For the spawner: checks a group that is about to be created.
function placement:prepare(entry)
    if RECKONING.option("placement") == OFF then
        return
    end
    if entry.when ~= "start" then
        -- Units have moved since the start.
        self:survey()
    end
    if entry.category == Group.Category.GROUND then
        self:fix(entry.group, false)
    elseif entry.category == Group.Category.SHIP and entry.when ~= "start" then
        self:fix_ships(entry.group)
    end
end

--- Checks the ground groups in the mission file and creates those anew that have to
-- move. They keep their names and ids, and DCS reports no losses.
function placement:sweep()
    if RECKONING.option("placement") ~= EVERYTHING then
        return
    end
    if not self:knows_trees() then
        RECKONING.log:warn("This version of DCS can't tell where trees are")
        return
    end
    self:survey()
    local created = RECKONING.spawner.created
    local limit = self.queries + MAX_QUERIES
    for _, side in ipairs({ coalition.side.RED, coalition.side.BLUE }) do
        for _, group in ipairs(coalition.getGroups(side, Group.Category.GROUND)) do
            if self.queries > limit then
                RECKONING.log:warn("Too many badly placed units. The rest was not checked")
                return
            end
            local name = group:getName()
            if not created[name] then
                RECKONING.guard("Checking the position of " .. name, function()
                    local moose_group = GROUP:FindByName(name)
                    local template = moose_group and moose_group:GetTemplate()
                    if template and template.units and self:fix(template, true) then
                        assert(RetUtils.respawnFromTemplate(template), "not created")
                    end
                end)
            end
        end
    end
end

function placement:report()
    if self.checked == 0 then
        return
    end
    RECKONING.log:info(
        "Checked the positions of %d ground units: %d were moved to clear ground, and "
            .. "%d groups have units with nowhere to go",
        self.checked,
        #self.moved,
        #self.stuck
    )
    for _, moved in ipairs(self.moved) do
        RECKONING.log:detail("Moved %s by %d m", tostring(moved.name), moved.distance)
    end
end
