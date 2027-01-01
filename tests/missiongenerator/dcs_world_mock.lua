-- A small stand-in for the DCS scripting engine, complete enough to load the bundled,
-- unmodified Moose.lua and to spawn, find and destroy groups.
--
-- The host sets `DCS_MOCK_MISSION` (the mission table) first, or leaves it nil for an
-- empty mission. The `mock` table controls the simulation:
--   mock.advance(seconds)       runs scheduled functions up to the new time
--   mock.destroy(unit_name)     kills a unit and fires S_EVENT_DEAD
--   mock.messages, mock.log     what was shown to players and written to dcs.log
--   mock.renumber_groups        true: addGroup ignores the ids in its table
--   mock.refuse_groups[name]    true: addGroup returns nil for this group
--   mock.obstacles              trees and buildings: { { x =, y =, r = }, ... }
--   mock.surface                function(x, y) returning a land.SurfaceType
--   mock.detected[group_name]   names of the units that a group's sensors pick up
--   mock.hidden                 function(from, to) returning true if terrain is between
--
-- A test can set these fields of a unit: x, y, alt, heading, speed (m/s), player_name,
-- ammo and on_ground (aircraft fly otherwise). A group's field emitting says whether its
-- radars were switched on or off, and its field ai_on whether its AI was.
--
-- It proves that scripts run and call DCS in the right way. It can't prove how DCS
-- behaves: that needs a mission in the simulator.

mock = {
    log = {},
    messages = {},
    renumber_groups = false,
    refuse_groups = {},
    add_group_calls = {},
    commands = {},
    detected = {},
}

local function noop() end

-- Any constant that is not listed is created on first use, so that MOOSE's many enum
-- lookups never fail. Values are stable within a run.
local next_enum = 1000
local function enums(known)
    return setmetatable(known or {}, {
        __index = function(t, key)
            next_enum = next_enum + 1
            rawset(t, key, next_enum)
            return next_enum
        end,
    })
end

---------------------------------------------------------------------------
-- env, timer
---------------------------------------------------------------------------
local function log(level)
    return function(text)
        mock.log[#mock.log + 1] = { level = level, text = tostring(text) }
    end
end

env = {
    info = log("info"),
    warning = log("warning"),
    error = log("error"),
    getValueDictByKey = function(value) return value end,
    setErrorMessageBoxEnabled = noop,
    mission = DCS_MOCK_MISSION or {
        theatre = "Caucasus",
        date = { Year = 2020, Month = 6, Day = 1 },
        start_time = 28800,
        coalition = { red = {}, blue = {}, neutrals = {} },
        triggers = { zones = {} },
        weather = {},
        drawings = { layers = {} },
    },
}

local now = 0
local scheduled = {}
local next_function_id = 0
timer = {
    getTime = function() return now end,
    getTime0 = function() return env.mission.start_time end,
    getAbsTime = function() return env.mission.start_time + now end,
    scheduleFunction = function(f, argument, at)
        next_function_id = next_function_id + 1
        scheduled[next_function_id] = { f = f, argument = argument, at = at }
        return next_function_id
    end,
    setFunctionTime = function(id, at)
        if scheduled[id] then scheduled[id].at = at end
    end,
    removeFunction = function(id) scheduled[id] = nil end,
}

function mock.advance(seconds)
    local finish = now + seconds
    while true do
        local due_id, due
        for id, entry in pairs(scheduled) do
            if entry.at <= finish then
                if due == nil or entry.at < due.at or (entry.at == due.at and id < due_id) then
                    due_id, due = id, entry
                end
            end
        end
        if not due then break end
        now = math.max(now, due.at)
        local ok, again = pcall(due.f, due.argument, now)
        if not ok then
            env.error("Mission script error: " .. tostring(again))
            again = nil
        end
        if scheduled[due_id] == due then
            if type(again) == "number" then
                due.at = math.max(again, now + 0.001)
            else
                scheduled[due_id] = nil
            end
        end
    end
    now = finish
end

---------------------------------------------------------------------------
-- world and events
---------------------------------------------------------------------------
local event_handlers = {}
world = {
    event = enums({
        S_EVENT_INVALID = 0, S_EVENT_SHOT = 1, S_EVENT_HIT = 2, S_EVENT_TAKEOFF = 3,
        S_EVENT_LAND = 4, S_EVENT_CRASH = 5, S_EVENT_EJECTION = 6,
        S_EVENT_REFUELING = 7, S_EVENT_DEAD = 8, S_EVENT_PILOT_DEAD = 9,
        S_EVENT_BASE_CAPTURED = 10, S_EVENT_MISSION_START = 11,
        S_EVENT_MISSION_END = 12, S_EVENT_BIRTH = 15, S_EVENT_KILL = 28,
        S_EVENT_UNIT_LOST = 30, S_EVENT_LANDING_AFTER_EJECTION = 31,
    }),
    BirthPlace = enums({ wsBirthPlace_Air = 1 }),
    VolumeType = enums(),
    weather = enums({
        getFogVisibilityDistance = function() return 0 end,
        getFogThickness = function() return 0 end,
    }),
    addEventHandler = function(handler) event_handlers[#event_handlers + 1] = handler end,
    removeEventHandler = function(handler)
        for i = #event_handlers, 1, -1 do
            if event_handlers[i] == handler then table.remove(event_handlers, i) end
        end
    end,
    getAirbases = function() return mock.airbases or {} end,
    getMarkPanels = function() return {} end,
    getPlayer = noop,
    -- Knows spheres only.
    searchObjects = function(categories, volume, found)
        local center, count = volume.params.point, 0
        if volume.id ~= world.VolumeType.SPHERE then return 0 end
        if type(categories) ~= "table" then categories = { categories } end
        local lists = { [Object.Category.UNIT] = mock.units, [Object.Category.STATIC] = mock.statics }
        for _, category in ipairs(categories) do
            for _, object in pairs(lists[category] or {}) do
                local dx, dy = object.x - center.x, object.y - center.z
                if dx * dx + dy * dy <= volume.params.radius ^ 2 then
                    count = count + 1
                    found(object)
                end
            end
        end
        return count
    end,
    onEvent = noop,
}

function mock.event(event)
    event.time = event.time or now
    local handlers = {}
    for i, handler in ipairs(event_handlers) do handlers[i] = handler end
    for _, handler in ipairs(handlers) do
        local ok, message = pcall(handler.onEvent, handler, event)
        if not ok then env.error("Mission script error: " .. tostring(message)) end
    end
end

---------------------------------------------------------------------------
-- Objects
---------------------------------------------------------------------------
Object = { Category = { UNIT = 1, WEAPON = 2, STATIC = 3, BASE = 4, SCENERY = 5, Cargo = 6, CARGO = 6 } }
Unit = {
    Category = { AIRPLANE = 0, HELICOPTER = 1, GROUND_UNIT = 2, SHIP = 3, STRUCTURE = 4 },
    RefuelingSystem = { BOOM_AND_RECEPTACLE = 0, PROBE_AND_DROGUE = 1 },
    SensorType = { OPTIC = 0, RADAR = 1, IRST = 2, RWR = 3 },
    OpticType = { TV = 0, LLTV = 1, IR = 2 },
    RadarType = { AS = 0, SS = 1 },
}
Group = { Category = { AIRPLANE = 0, HELICOPTER = 1, GROUND = 2, SHIP = 3, TRAIN = 4 } }
Controller = { Detection = { VISUAL = 1, OPTIC = 2, RADAR = 4, IRST = 8, RWR = 16, DLINK = 32 } }
StaticObject = { Category = enums() }
Weapon = { Category = { SHELL = 0, MISSILE = 1, ROCKET = 2, BOMB = 3, TORPEDO = 4 }, flag = enums(), GuidanceType = enums(), MissileCategory = enums(), WarheadType = enums() }
Airbase = { Category = { AIRDROME = 0, HELIPAD = 1, SHIP = 2 } }
Spot = { Category = enums(), createLaser = noop, createInfraRed = noop }
SceneryObject, CoalitionObject, Warehouse = {}, {}, { getByName = noop, getCargoAsWarehouse = noop }

local units, groups, statics = {}, {}, {}
local highest_group_id, highest_unit_id, next_object_id = 0, 0, 16000000
mock.units, mock.groups, mock.statics = units, groups, statics

local COUNTRY_SIDE = {}

local controller_mt = {}
controller_mt.__index = function(_, _) return noop end

local function new_controller(group)
    return setmetatable({
        setOption = function(_, id, value) group.options[id] = value end,
        setOnOff = function(_, on) group.ai_on = on end,
        setTask = function(_, task) group.current_task = task end,
        pushTask = function(_, task) group.current_task = task end,
        setCommand = function(_, command)
            group.commands[#group.commands + 1] = command
        end,
        hasTask = function() return group.current_task ~= nil end,
        getDetectedTargets = function()
            local targets = {}
            for _, name in ipairs(mock.detected[group.name] or {}) do
                if units[name] then
                    targets[#targets + 1] =
                        { object = units[name], visible = true, type = true, distance = true }
                end
            end
            return targets
        end,
        isTargetDetected = function() return false end,
    }, controller_mt)
end

local TYPE_ATTRIBUTES = {
    [0] = { Air = true, Planes = true, ["Battle airplanes"] = true, Fighters = true },
    [1] = { Air = true, Helicopters = true },
    [2] = { ["Ground Units"] = true, Vehicles = true, ["Armed vehicles"] = true },
    [3] = { Ships = true },
}

Unit.__index = Unit
function Unit.getByName(name) return units[name] end
function Unit.getDescByName() return { attributes = {} } end
function Unit:isExist() return units[self.name] == self end
function Unit:getName() return self.name end
function Unit:getID() return tostring(self.unit_id) end
function Unit:getObjectID() return self.id_ end
function Unit:getNumber() return self.number end
function Unit:getTypeName() return self.type_name end
function Unit:getCategory() return Object.Category.UNIT, self.group.category end
function Unit:getCategoryEx() return self.group.category end
function Unit:getCoalition() return self.group.side end
function Unit:getCountry() return self.group.country end
function Unit:getGroup() return self.group end
function Unit:getCallsign() return self.name end
function Unit:getController() return self.group:getController() end
function Unit:isActive() return self.group.active end
function Unit:inAir() return self.group.category <= 1 and not self.on_ground end
function Unit:getLife() return self.life end
function Unit:getLife0() return 10 end
function Unit:getFuel() return self.fuel or 1 end
function Unit:getAmmo() return self.ammo end
function Unit:getPlayerName() return self.player_name end
function Unit:getPoint() return { x = self.x, y = self.alt, z = self.y } end
function Unit:getVelocity()
    local speed = self.speed or 0
    return { x = speed * math.cos(self.heading), y = 0, z = speed * math.sin(self.heading) }
end
function Unit:getPosition()
    local c, s = math.cos(self.heading), math.sin(self.heading)
    return {
        p = self:getPoint(),
        x = { x = c, y = 0, z = s },
        y = { x = 0, y = 1, z = 0 },
        z = { x = -s, y = 0, z = c },
    }
end
function Unit:getDesc()
    local category = self.group.category
    return {
        attributes = mock.type_attributes and mock.type_attributes[self.type_name]
            or TYPE_ATTRIBUTES[category] or {},
        category = category, massMax = 20000, massEmpty = 10000, life = 10,
        fuelMassMax = 5000, speedMax = 300, speedMax10K = 300, speedMaxOffRoad = 15,
        range = 1500, Hmax = 15000, typeName = self.type_name, displayName = self.type_name,
        tankerType = nil,
        box = { min = { x = -3, y = 0, z = -2 }, max = { x = 3, y = 3, z = 2 } },
    }
end
function Unit:hasAttribute(attribute) return self:getDesc().attributes[attribute] == true end
function Unit:getSensors() return {} end
function Unit:hasSensors() return false end
function Unit:getRadar() return false, nil end
function Unit:enableEmission(on) self.emitting = on end
function Unit:getNearestCargos() return {} end
function Unit:getNearestCargosForAircraft() return {} end
function Unit:getDescentCapacity() return 0 end
function Unit:getCargosOnBoard() return {} end
function Unit:getDrawArgumentValue() return 0 end
function Unit:getSkill() return self.skill end
function Unit:getAttributes() return {} end
function Unit:destroy()
    units[self.name] = nil
    self.life = 0
    for i, unit in ipairs(self.group.units) do
        if unit == self then table.remove(self.group.units, i) break end
    end
    if #self.group.units == 0 and groups[self.group.name] == self.group then
        groups[self.group.name] = nil
    end
end

Group.__index = Group
function Group.getByName(name) return groups[name] end
function Group:isExist() return groups[self.name] == self end
function Group:getName() return self.name end
function Group:getID() return self.id_ end
function Group:getSize() return #self.units end
function Group:getInitialSize() return self.initial_size end
function Group:getUnits()
    local copy = {}
    for i, unit in ipairs(self.units) do copy[i] = unit end
    return copy
end
function Group:getUnit(index) return self.units[index] end
function Group:getCategory() return self.category end
function Group:getCategoryEx() return self.category end
function Group:getCoalition() return self.side end
function Group:getController()
    self.controller = self.controller or new_controller(self)
    return self.controller
end
function Group:enableEmission(on) self.emitting = on end
function Group:activate()
    if not self.active then
        self.active = true
        for _, unit in ipairs(self.units) do
            mock.event({ id = world.event.S_EVENT_BIRTH, initiator = unit })
        end
    end
end
function Group:destroy()
    for _, unit in ipairs(self:getUnits()) do unit:destroy() end
end

StaticObject.__index = StaticObject
function StaticObject.getByName(name) return statics[name] end
function StaticObject.getDescByName() return { attributes = {} } end
function StaticObject:isExist() return statics[self.name] == self end
function StaticObject:getName() return self.name end
function StaticObject:getID() return self.unit_id end
function StaticObject:getTypeName() return self.type_name end
function StaticObject:getCategory() return Object.Category.STATIC end
function StaticObject:getCoalition() return self.side end
function StaticObject:getCountry() return self.country end
function StaticObject:getLife() return 10 end
function StaticObject:getPoint() return { x = self.x, y = 0, z = self.y } end
function StaticObject:getPosition()
    return { p = self:getPoint(), x = { x = 1, y = 0, z = 0 }, y = { x = 0, y = 1, z = 0 }, z = { x = 0, y = 0, z = 1 } }
end
function StaticObject:getDesc() return { attributes = {}, life = 10, box = { min = { x = -1, y = 0, z = -1 }, max = { x = 1, y = 1, z = 1 } } } end
function StaticObject:destroy() statics[self.name] = nil end

-- There are no airfields unless a test adds them.
Airbase.__index = Airbase
function Airbase.getByName(name)
    for _, airbase in ipairs(mock.airbases or {}) do
        if airbase.name == name then
            return airbase
        end
    end
end
function Airbase:isExist() return true end
function Airbase:getName() return self.name end
function Airbase:getCallsign() return self.name end
function Airbase:getID() return self.id end
function Airbase:getTypeName() return self.name end
function Airbase:getCategory() return Object.Category.BASE, Airbase.Category.AIRDROME end
function Airbase:getCategoryEx() return Airbase.Category.AIRDROME end
function Airbase:getCoalition() return self.side end
function Airbase:getCountry() return self.country end
function Airbase:getUnit() return nil end
function Airbase:getPoint() return { x = self.x, y = 10, z = self.y } end
function Airbase:getPosition()
    return {
        p = self:getPoint(),
        x = { x = 1, y = 0, z = 0 },
        y = { x = 0, y = 1, z = 0 },
        z = { x = 0, y = 0, z = 1 },
    }
end
function Airbase:getDesc()
    return { category = Airbase.Category.AIRDROME, attributes = {}, life = 3600 }
end
function Airbase:getRunways()
    return { { Name = "09", course = 1.57, length = 2500, width = 50, position = self:getPoint() } }
end
function Airbase:getParking()
    local spots = {}
    for i = 1, 10 do
        spots[i] = {
            Term_Index = i,
            Term_Index_0 = i,
            Term_Type = 104,
            TO_AC = false,
            fDistToRW = 500 + i,
            vTerminalPos = { x = self.x + 60 * i, y = 10, z = self.y + 300 },
        }
    end
    return spots
end
function Airbase:getWarehouse()
    self.stock = self.stock or setmetatable({}, { __index = function() return 100 end })
    local stock = self.stock
    return {
        getItemCount = function(_, name) return stock[name] end,
        addItem = function(_, name, count) stock[name] = stock[name] + count end,
        removeItem = function(_, name, count) stock[name] = stock[name] - count end,
        setItem = function(_, name, count) stock[name] = count end,
        getLiquidAmount = function(_, kind) return stock[kind] end,
        addLiquid = function(_, kind, amount) stock[kind] = stock[kind] + amount end,
        removeLiquid = function(_, kind, amount) stock[kind] = stock[kind] - amount end,
        setLiquidAmount = function(_, kind, amount) stock[kind] = amount end,
        getInventory = function() return { aircraft = {}, weapon = {}, liquids = {} } end,
    }
end
function mock.add_airbase(name, id, x, y, side, country)
    mock.airbases = mock.airbases or {}
    table.insert(
        mock.airbases,
        setmetatable(
            { name = name, id = id, x = x, y = y, side = side, country = country },
            Airbase
        )
    )
end
function Object.isExist(object) return object:isExist() end
function Object.getName(object) return object:getName() end
function Object.getCategory(object) return object:getCategory() end
function Object.getPoint(object) return object:getPoint() end

---------------------------------------------------------------------------
-- coalition
---------------------------------------------------------------------------
local function remove_quietly(group)
    for _, unit in ipairs(group.units) do units[unit.name] = nil end
    groups[group.name] = nil
end

local function create_group(country_id, category, template, side)
    -- DCS replaces a group of the same name without any loss event.
    if groups[template.name] then remove_quietly(groups[template.name]) end
    local id = template.groupId
    if not id or mock.renumber_groups then id = highest_group_id + 1 end
    highest_group_id = math.max(highest_group_id, id)
    local group = setmetatable({
        name = template.name, id_ = id, category = category, side = side,
        country = country_id, units = {}, options = {}, commands = {},
        active = not template.lateActivation, template = template,
    }, Group)
    for index, data in ipairs(template.units) do
        local unit_id = data.unitId
        if not unit_id or mock.renumber_groups then unit_id = highest_unit_id + 1 end
        highest_unit_id = math.max(highest_unit_id, unit_id)
        next_object_id = next_object_id + 1
        if units[data.name] then units[data.name]:destroy() end
        local unit = setmetatable({
            name = data.name, unit_id = unit_id, id_ = next_object_id, number = index,
            type_name = data.type, x = data.x, y = data.y, alt = data.alt or 0,
            heading = data.heading or 0, skill = data.skill, life = 10, group = group,
        }, Unit)
        group.units[index] = unit
        units[data.name] = unit
    end
    group.initial_size = #group.units
    groups[group.name] = group
    return group
end

local function of_side(objects, side, category)
    local found = {}
    for _, object in pairs(objects) do
        if object.side == side and (category == nil or object.category == category) then
            found[#found + 1] = object
        end
    end
    table.sort(found, function(a, b) return a.name < b.name end)
    return found
end

coalition = {
    side = { NEUTRAL = 0, RED = 1, BLUE = 2 },
    service = { ATC = 0, AWACS = 1, TANKER = 2, FAC = 3 },
    getGroups = function(side, category) return of_side(groups, side, category) end,
    getStaticObjects = function(side) return of_side(statics, side) end,
    getAirbases = function(side)
        local found = {}
        for _, airbase in ipairs(mock.airbases or {}) do
            if airbase.side == side then
                found[#found + 1] = airbase
            end
        end
        return found
    end,
    getPlayers = function(side)
        local players = {}
        for _, unit in pairs(units) do
            if unit.player_name and unit.group.side == side then
                players[#players + 1] = unit
            end
        end
        return players
    end,
    getServiceProviders = function() return {} end,
    getMainRefPoint = function() return { x = 0, y = 0, z = 0 } end,
    getRefPoints = function() return {} end,
    addRefPoint = noop,
    getCountryCoalition = function(id) return COUNTRY_SIDE[id] or 0 end,
    checkChooseCargo = noop,
    checkDescent = noop,
    addGroup = function(country_id, category, template)
        assert(type(country_id) == "number", "addGroup needs a country id")
        assert(type(category) == "number", "addGroup needs a category")
        assert(type(template) == "table" and template.name, "addGroup needs a named table")
        mock.add_group_calls[#mock.add_group_calls + 1] = template.name
        if mock.refuse_groups[template.name] then return nil end
        local group = create_group(country_id, category, template, COUNTRY_SIDE[country_id] or 0)
        if group.active then
            for _, unit in ipairs(group:getUnits()) do
                mock.event({ id = world.event.S_EVENT_BIRTH, initiator = unit })
            end
        end
        return group
    end,
    addStaticObject = function(country_id, data)
        local static = setmetatable({
            name = data.name, type_name = data.type, x = data.x, y = data.y,
            unit_id = data.unitId or 0, country = country_id, side = COUNTRY_SIDE[country_id] or 0,
        }, StaticObject)
        statics[data.name] = static
        return static
    end,
}

function mock.destroy(unit_name)
    local unit = assert(units[unit_name], "No unit " .. tostring(unit_name))
    unit.life = 0
    mock.event({ id = world.event.S_EVENT_DEAD, initiator = unit })
    mock.event({ id = world.event.S_EVENT_UNIT_LOST, initiator = unit })
    unit:destroy()
end

---------------------------------------------------------------------------
-- Everything else
---------------------------------------------------------------------------
local function message(target_index, text_index, target_kind)
    return function(...)
        local arguments = { ... }
        mock.messages[#mock.messages + 1] = {
            kind = target_kind,
            target = target_index and arguments[target_index],
            text = arguments[text_index],
        }
    end
end

local flags = {}
trigger = {
    action = setmetatable({
        outText = message(nil, 1, "all"),
        outTextForCoalition = message(1, 2, "coalition"),
        outTextForGroup = message(1, 2, "group"),
        outTextForUnit = message(1, 2, "unit"),
        outTextForCountry = message(1, 2, "country"),
        setUserFlag = function(name, value) flags[name] = value end,
        activateGroup = function(group) group:activate() end,
        deactivateGroup = function(group) remove_quietly(group) end,
        explosion = function(point)
            for _, unit in pairs(units) do
                if math.abs(unit.x - point.x) + math.abs(unit.y - point.z) < 5 then
                    mock.destroy(unit.name)
                    return
                end
            end
        end,
    }, { __index = function() return noop end }),
    misc = {
        getUserFlag = function(name) return flags[name] or 0 end,
        getZone = noop,
        addZone = noop,
    },
    smokeColor = { Green = 0, Red = 1, White = 2, Orange = 3, Blue = 4 },
    flareColor = { Green = 0, Red = 1, White = 2, Yellow = 3 },
}

-- Menu paths are lists of the texts above and including the entry, as in DCS.
-- mock.commands maps "<scope or target>/<text>/<text>" to a function, or to false for a
-- submenu.
local function menu_key(target, path)
    return tostring(target) .. "/" .. table.concat(path, "/")
end
local function add_menu(target, text, parent, handler, argument)
    local path = {}
    for i, part in ipairs(parent or {}) do path[i] = part end
    path[#path + 1] = text
    mock.commands[menu_key(target, path)] = handler
        and function() return handler(argument) end or false
    return path
end
local function remove_menu(target, path)
    local key = menu_key(target, path or {})
    for other in pairs(mock.commands) do
        if other == key or other:sub(1, #key + 1) == key .. "/" then
            mock.commands[other] = nil
        end
    end
end
local function add_for_all(...) return add_menu("all", ...) end
local function remove_for_all(path) remove_menu("all", path) end
missionCommands = {
    addSubMenu = add_for_all,
    addCommand = add_for_all,
    removeItem = remove_for_all,
    addSubMenuForCoalition = add_menu,
    addCommandForCoalition = add_menu,
    removeItemForCoalition = remove_menu,
    addSubMenuForGroup = add_menu,
    addCommandForGroup = add_menu,
    removeItemForGroup = remove_menu,
}

land = {
    SurfaceType = { LAND = 1, SHALLOW_WATER = 2, WATER = 3, ROAD = 4, RUNWAY = 5 },
    getHeight = function() return 0 end,
    getSurfaceType = function(point)
        return mock.surface and mock.surface(point.x, point.y) or 1
    end,
    getSurfaceHeightWithSeabed = function() return 0, 0 end,
    isVisible = function(from, to)
        return not (mock.hidden and mock.hidden(from, to))
    end,
    getIP = noop,
    profile = function() return {} end,
    getClosestPointOnRoads = function(_, x, y) return x, y end,
    findPathOnRoads = function(_, x1, y1, x2, y2)
        return { { x = x1, y = y1 }, { x = x2, y = y2 } }
    end,
}

-- Trees and buildings are circles: mock.obstacles = { { x =, y =, r = }, ... }.
-- Places come from a grid, like units in open country that never stand exactly on one.
-- As measured in DCS, ground units are obstacles too, and the free ground around a place
-- lies within the circle that is searched.
mock.obstacles = {}
local UNIT_BLOCKS = 10
Disposition = {
    getSimpleZones = function(center, search_radius, clear_radius, count)
        local places = {}
        local step = math.max(clear_radius, 5)
        local obstacles = {}
        for _, o in ipairs(mock.obstacles) do obstacles[#obstacles + 1] = o end
        for _, unit in pairs(units) do
            if unit.group.category == Group.Category.GROUND then
                obstacles[#obstacles + 1] = { x = unit.x, y = unit.y, r = UNIT_BLOCKS }
            end
        end
        for x = center.x - search_radius, center.x + search_radius, step do
            for y = center.z - search_radius, center.z + search_radius, step do
                local free = #places < count
                    and (x - center.x) ^ 2 + (y - center.z) ^ 2 <= (search_radius - clear_radius) ^ 2
                for _, o in ipairs(free and obstacles or {}) do
                    if (x - o.x) ^ 2 + (y - o.y) ^ 2 < (o.r + clear_radius) ^ 2 then
                        free = false
                        break
                    end
                end
                if free then places[#places + 1] = { x = x, y = y } end
            end
        end
        return places
    end,
}
atmosphere = {
    getWind = function() return { x = 0, y = 0, z = 0 } end,
    getWindWithTurbulence = function() return { x = 0, y = 0, z = 0 } end,
    getTemperatureAndPressure = function() return 288, 101325 end,
}
coord = {
    LLtoLO = function(lat, lon) return { x = lat * 111000, y = 0, z = lon * 111000 } end,
    LOtoLL = function(point) return point.x / 111000, point.z / 111000, 0 end,
    LLtoMGRS = function() return { UTMZone = "37T", MGRSDigraph = "GG", Easting = 1, Northing = 1 } end,
    MGRStoLL = function() return 0, 0, 0 end,
}
country = { id = { RUSSIA = 0, UKRAINE = 1, USA = 2 }, name = { [0] = "RUSSIA", [1] = "UKRAINE", [2] = "USA" }, by_country = {} }
-- DCS lists every country here, and MOOSE looks many of them up by name.
setmetatable(country.id, getmetatable(enums()))

local function options()
    return {
        id = enums({ ROE = 0, REACTION_ON_THREAT = 1, ALARM_STATE = 9 }),
        val = setmetatable({
            ROE = enums({ WEAPON_FREE = 0, OPEN_FIRE_WEAPON_FREE = 1, OPEN_FIRE = 2, RETURN_FIRE = 3, WEAPON_HOLD = 4 }),
            ALARM_STATE = { AUTO = 0, GREEN = 1, RED = 2 },
        }, { __index = function(t, key) local v = enums() rawset(t, key, v) return v end }),
    }
end
AI = {
    Skill = { PLAYER = "Player", CLIENT = "Client", AVERAGE = "Average", GOOD = "Good", HIGH = "High", EXCELLENT = "Excellent" },
    Option = { Air = options(), Ground = options(), Naval = options() },
    Task = setmetatable({}, { __index = function(t, key) local v = enums() rawset(t, key, v) return v end }),
}
radio = { modulation = { AM = 0, FM = 1 } }
net = setmetatable({
    get_player_list = function() return {} end,
}, { __index = function() return noop end })
VoiceChat = setmetatable({ Side = enums(), RoomType = enums() }, { __index = function() return noop end })

---------------------------------------------------------------------------
-- Put the groups of the mission table into the world
---------------------------------------------------------------------------
local CATEGORIES = { plane = 0, helicopter = 1, vehicle = 2, ship = 3 }
local SIDES = { neutrals = 0, red = 1, blue = 2 }
for side_name, side_data in pairs(env.mission.coalition) do
    for _, country_data in pairs(side_data.country or {}) do
        COUNTRY_SIDE[country_data.id] = SIDES[side_name]
        for kind, category in pairs(CATEGORIES) do
            for _, template in pairs((country_data[kind] or {}).group or {}) do
                create_group(country_data.id, category, template, SIDES[side_name])
            end
        end
        for _, template in pairs((country_data.static or {}).group or {}) do
            coalition.addStaticObject(country_data.id, template.units[1])
        end
    end
end
mock.country_side = COUNTRY_SIDE
