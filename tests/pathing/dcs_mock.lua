-- A small simulated DCS scripting environment, used to run the real Moose.lua and
-- the real astarpathing plugin outside DCS. Positions use the DCS ground plane:
-- x = north, y = east (vec3: x, y = altitude, z = east).

MOCK = {
    now = 0,
    start_abs = 12 * 3600,
    timers = {},
    timer_id = 0,
    group_id = 0,
    groups = {},
    log = {},
    errors = {},
    pushed = {},
    messages = {},
    menu = {},
    -- Terrain hooks, replaced by tests.
    surface = function(_x, _y)
        return 1
    end,
    height = function(_x, _y)
        return 0
    end,
    depth = function(_x, _y)
        return 200
    end,
    visible = function(_a, _b)
        return true
    end,
    road = function(_x, _y)
        return nil
    end, -- nearest road point: x, y
    road_path = function(_x1, _y1, _x2, _y2)
        return nil
    end,
    -- Wind as DCS reports it: the vector the air moves along.
    wind = { x = 0, y = 0, z = 0 },
    road_calls = 0,
    los_calls = 0,
    surface_calls = 0,
}

local function auto(name)
    local t = {}
    return setmetatable(t, {
        __index = function(s, k)
            local v = auto(name .. "." .. tostring(k))
            rawset(s, k, v)
            return v
        end,
        __call = function()
            return nil
        end,
        __tostring = function()
            return name
        end,
        __concat = function(a, b)
            return tostring(a) .. tostring(b)
        end,
    })
end

for _, n in ipairs({
    "coalition", "world", "trigger", "missionCommands", "Unit", "Group",
    "StaticObject", "Airbase", "Object", "Weapon", "country", "AI", "coord",
    "radio", "Controller", "Spot", "Warehouse", "net", "Coalition",
    "SceneryObject", "db", "Disposition",
}) do
    _G[n] = auto(n)
end

env = {
    info = function(s)
        MOCK.log[#MOCK.log + 1] = tostring(s)
    end,
    warning = function(s)
        MOCK.log[#MOCK.log + 1] = "W " .. tostring(s)
    end,
    error = function(s)
        MOCK.errors[#MOCK.errors + 1] = tostring(s)
    end,
    setErrorMessageBoxEnabled = function() end,
    getValueDictByKey = function(k)
        return k
    end,
    mission = {
        theatre = "Caucasus",
        version = 22,
        coalition = {},
        triggers = { zones = {} },
        date = { Year = 2000, Month = 6, Day = 1 },
        start_time = 0,
        weather = {},
    },
}

timer = {
    getTime = function()
        return MOCK.now
    end,
    getAbsTime = function()
        return MOCK.start_abs + MOCK.now
    end,
    getTime0 = function()
        return MOCK.start_abs
    end,
    scheduleFunction = function(fn, arg, t)
        MOCK.timer_id = MOCK.timer_id + 1
        MOCK.timers[MOCK.timer_id] = { fn = fn, arg = arg, t = t, id = MOCK.timer_id }
        return MOCK.timer_id
    end,
    removeFunction = function(id)
        MOCK.timers[id] = nil
    end,
    setFunctionTime = function(id, t)
        if MOCK.timers[id] then
            MOCK.timers[id].t = t
        end
    end,
}

land = {
    SurfaceType = { LAND = 1, SHALLOW_WATER = 2, WATER = 3, ROAD = 4, RUNWAY = 5 },
    getSurfaceType = function(p)
        MOCK.surface_calls = MOCK.surface_calls + 1
        return MOCK.surface(p.x, p.y)
    end,
    getHeight = function(p)
        return MOCK.height(p.x, p.y)
    end,
    getSurfaceHeightWithSeabed = function(p)
        return MOCK.height(p.x, p.y), MOCK.depth(p.x, p.y)
    end,
    isVisible = function(a, b)
        MOCK.los_calls = MOCK.los_calls + 1
        return MOCK.visible(a, b)
    end,
    getClosestPointOnRoads = function(_kind, x, y)
        return MOCK.road(x, y)
    end,
    findPathOnRoads = function(_kind, x1, y1, x2, y2)
        MOCK.road_calls = MOCK.road_calls + 1
        return MOCK.road_path(x1, y1, x2, y2)
    end,
    getIP = function()
        return nil
    end,
    profile = function()
        return {}
    end,
}

atmosphere = {
    getWind = function()
        return MOCK.wind
    end,
    getWindWithTurbulence = function()
        return MOCK.wind
    end,
    getTemperatureAndPressure = function()
        return 288, 101325
    end,
}

coalition.side = { NEUTRAL = 0, RED = 1, BLUE = 2 }
country.id = { USA = 2, RUSSIA = 0 }
country.name = { [0] = "RUSSIA", [2] = "USA" }
Group.Category = { AIRPLANE = 0, HELICOPTER = 1, GROUND = 2, SHIP = 3, TRAIN = 4 }
Unit.Category = { AIRPLANE = 0, HELICOPTER = 1, GROUND_UNIT = 2, SHIP = 3, STRUCTURE = 4 }
local event_number = 100
world.event = setmetatable({ S_EVENT_MAX = 99 }, {
    __index = function(s, k)
        event_number = event_number + 1
        rawset(s, k, event_number)
        return event_number
    end,
})

trigger.action = setmetatable({
    pushAITask = function(group, index)
        MOCK.pushed[#MOCK.pushed + 1] = { group = group and group:getName(), index = index }
    end,
    outTextForCoalition = function(side, text)
        MOCK.messages[#MOCK.messages + 1] = { side = side, text = text }
    end,
}, {
    __index = function()
        return function() end
    end,
})

missionCommands.addSubMenuForCoalition = function(side, name, parent)
    return { side = side, name = name, parent = parent }
end
missionCommands.addCommandForCoalition = function(side, name, parent, fn, arg)
    MOCK.menu[name .. "|" .. (parent and parent.name or "")] = function()
        fn(arg)
    end
    return {}
end

-- Simulated units -------------------------------------------------------------

local UnitMT = {}
UnitMT.__index = UnitMT
function UnitMT:isExist()
    return self.alive
end
function UnitMT:isActive()
    return true
end
function UnitMT:getName()
    return self.name
end
function UnitMT:getTypeName()
    return self.type
end
function UnitMT:getPoint()
    return { x = self.x, y = self.alt or 0, z = self.y }
end
function UnitMT:getPosition()
    local h = self.heading
    return {
        p = self:getPoint(),
        x = { x = math.cos(h), y = 0, z = math.sin(h) },
        y = { x = 0, y = 1, z = 0 },
        z = { x = -math.sin(h), y = 0, z = math.cos(h) },
    }
end
function UnitMT:getVelocity()
    return { x = self.vx or 0, y = self.vy or 0, z = self.vz or 0 }
end
function UnitMT:getPlayerName()
    return self.player
end
function UnitMT:inAir()
    return self.in_air or false
end
function UnitMT:getGroup()
    return self.group
end
function UnitMT:getCoalition()
    return self.group.side
end
function UnitMT:getLife()
    return 100
end
function UnitMT:getDesc()
    return { speedMax = self.speed_max or 15 }
end

local GroupMT = {}
GroupMT.__index = GroupMT
function GroupMT:isExist()
    for _, u in ipairs(self.units) do
        if u.alive then
            return true
        end
    end
    return false
end
function GroupMT:getName()
    return self.name
end
function GroupMT:getID()
    return self.id
end
function GroupMT:getCoalition()
    return self.side
end
function GroupMT:getCategory()
    return self.category
end
function GroupMT:getUnits()
    local out = {}
    for _, u in ipairs(self.units) do
        if u.alive then
            out[#out + 1] = u
        end
    end
    return out
end
function GroupMT:getUnit(i)
    return self:getUnits()[i]
end
function GroupMT:getSize()
    return #self:getUnits()
end
function GroupMT:getController()
    local g = self
    return {
        setTask = function(_, task)
            if task.id == "Mission" then
                g.task = task
                g.route = task.params.route.points
                g.leg = 2
                g.set_count = (g.set_count or 0) + 1
            end
        end,
        setCommand = function() end,
        setOption = function() end,
        resetTask = function()
            g.route = nil
        end,
    }
end

Group.getByName = function(name)
    local g = MOCK.groups[name]
    if g and g:isExist() then
        return g
    end
    return nil
end
Unit.getByName = function(name)
    for _, g in pairs(MOCK.groups) do
        for _, u in ipairs(g.units) do
            if u.name == name and u.alive then
                return u
            end
        end
    end
    return nil
end
coalition.getGroups = function(side, category)
    local out = {}
    for _, g in pairs(MOCK.groups) do
        if g.side == side and (category == nil or g.category == category) and g:isExist() then
            out[#out + 1] = g
        end
    end
    return out
end
coalition.getPlayers = function(side)
    local out = {}
    for _, g in pairs(MOCK.groups) do
        for _, u in ipairs(g.units) do
            if g.side == side and u.alive and u.player then
                out[#out + 1] = u
            end
        end
    end
    return out
end
coalition.getStaticObjects = function()
    return {}
end
coalition.getAirbases = function()
    return {}
end
coalition.getServiceProviders = function()
    return {}
end
world.getPlayer = function()
    return nil
end
world.getAirbases = function()
    return {}
end
world.addEventHandler = function() end

-- spec: {name, side, category, units={{name,type,x,y,heading,...}}, route={points}}
function MOCK.add_group(spec)
    MOCK.group_id = MOCK.group_id + 1
    local g = setmetatable({
        name = spec.name,
        side = spec.side,
        category = spec.category,
        units = {},
        id = MOCK.group_id,
        turn_rate = spec.turn_rate or math.rad(1),
    }, GroupMT)
    for i, u in ipairs(spec.units) do
        local unit = setmetatable({}, UnitMT)
        for k, v in pairs(u) do
            unit[k] = v
        end
        unit.name = u.name or (spec.name .. "-" .. i)
        unit.type = u.type or "generic"
        unit.heading = u.heading or 0
        unit.alive = true
        unit.group = g
        g.units[i] = unit
    end
    MOCK.groups[spec.name] = g
    if spec.route then
        g.route = spec.route
        g.leg = 2
        local side = spec.side == 2 and "blue" or "red"
        local coa = env.mission.coalition[side] or { country = { { name = side } } }
        env.mission.coalition[side] = coa
        local key = spec.category == 3 and "ship" or "vehicle"
        coa.country[1][key] = coa.country[1][key] or { group = {} }
        table.insert(coa.country[1][key].group, {
            name = spec.name,
            groupId = g.id,
            route = { points = spec.route },
            units = {},
        })
    end
    return g
end

-- Move a routed group along its route for dt seconds.
local function move_group(g, dt)
    local lead = g:getUnits()[1]
    if not lead or g.category == 0 or g.category == 1 then
        return -- aircraft are placed by the tests
    end
    local wp = g.route and g.route[g.leg]
    if not wp or g.holding then
        for _, u in ipairs(g.units) do
            u.vx, u.vz = 0, 0
        end
        return
    end
    local dx, dy = wp.x - lead.x, wp.y - lead.y
    local dist = math.sqrt(dx * dx + dy * dy)
    local speed = wp.speed or 5
    if dist < math.max(speed * dt, 60) then
        g.leg = g.leg + 1
        for _, task in ipairs((((wp.task or {}).params or {}).tasks) or {}) do
            local action = task.params and task.params.action
            local script = action and action.params and action.params.command
            if script then
                assert(loadstring(script))()
            end
        end
        return
    end
    local want = math.atan2(dy, dx)
    local diff = (want - lead.heading + math.pi) % (2 * math.pi) - math.pi
    local limit = g.turn_rate * dt
    if diff > limit then
        diff = limit
    elseif diff < -limit then
        diff = -limit
    end
    local heading = lead.heading + diff
    local mx, my = math.cos(heading) * speed * dt, math.sin(heading) * speed * dt
    for _, u in ipairs(g.units) do
        u.heading = heading
        u.x, u.y = u.x + mx, u.y + my
        u.vx, u.vz = mx / dt, my / dt
    end
end

MOCK.on_step = nil

-- Advance the simulation, running due timers in order.
function MOCK.run(seconds, dt)
    dt = dt or 1
    local stop = MOCK.now + seconds
    while MOCK.now < stop - 1e-9 do
        local step_end = math.min(MOCK.now + dt, stop)
        local guard = 0
        while true do
            local best
            for _, tm in pairs(MOCK.timers) do
                if tm.t <= step_end then
                    if not best or tm.t < best.t or (tm.t == best.t and tm.id < best.id) then
                        best = tm
                    end
                end
            end
            if not best then
                break
            end
            guard = guard + 1
            assert(guard < 200000, "timer storm")
            if best.t > MOCK.now then
                MOCK.now = best.t
            end
            local ok, again = xpcall(function()
                return best.fn(best.arg, MOCK.now)
            end, debug.traceback)
            if not ok then
                MOCK.errors[#MOCK.errors + 1] = tostring(again)
                MOCK.timers[best.id] = nil
            elseif MOCK.timers[best.id] == best then
                if type(again) == "number" then
                    best.t = math.max(again, MOCK.now + 1e-6)
                else
                    MOCK.timers[best.id] = nil
                end
            end
        end
        MOCK.now = step_end
        for _, g in pairs(MOCK.groups) do
            move_group(g, dt)
        end
        if MOCK.on_step then
            MOCK.on_step()
        end
    end
end
