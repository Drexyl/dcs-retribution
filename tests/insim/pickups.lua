-- Do soldiers board an AI helicopter?
--
-- DCS doesn't say so. In DCS 2.9.34 a soldier who has boarded still exists for scripts,
-- alive, at the place where he boarded. What shows it is the helicopter: its orders are to
-- wait for HOLD seconds, and it leaves as soon as everybody is aboard. "Nobody" is the
-- control: its soldier has no orders to board, so that helicopter should wait in full.
--
-- dcs.log gets a line for everything that changes, and one every 30 seconds.

TEST:start("4-pickups", 13)

local HOLD = 300
local EARLY = HOLD - 50
local PICKUP_RANGE = 400 -- helicopters land this close to the soldier

local function away(p, q)
    return math.sqrt((p.x - q.x) ^ 2 + (p.z - q.z) ^ 2)
end

local flights, owners = {}, {}

local function say(flight, text)
    TEST.note(string.format("PICKUP %s at %d s: %s", flight.name, timer.getTime(), text))
end

-- Whether a search of the area finds him, which may tell more than his name does.
local function is_found(name, point)
    local found = false
    world.searchObjects(Object.Category.UNIT, {
        id = world.VolumeType.SPHERE,
        params = { point = point, radius = PICKUP_RANGE },
    }, function(object)
        found = found or object:getName() == name
        return true
    end)
    return found
end

local function describe_soldier(flight, name, heli)
    local soldier = Unit.getByName(name)
    if not soldier then
        return name .. " doesn't exist"
    end
    local p = soldier:getPoint()
    return string.format(
        "%s exists=%s active=%s life=%.1f found=%s, %.0f m from his start, %s from the "
            .. "helicopter",
        name,
        tostring(soldier:isExist()),
        tostring(soldier:isActive()),
        soldier:getLife(),
        tostring(is_found(name, p)),
        away(p, flight.starts[name] or p),
        heli and string.format("%.0f m", TEST.distance(heli, soldier)) or "?"
    )
end

local function describe(flight, heli)
    local parts = { "no helicopter" }
    if heli then
        local p = heli:getPoint()
        parts[1] = string.format(
            "helicopter %s, %.0f m above ground",
            heli:inAir() and "flying" or "landed",
            p.y - land.getHeight({ x = p.x, y = p.z })
        )
    end
    for _, name in ipairs(flight.soldiers) do
        parts[#parts + 1] = describe_soldier(flight, name, heli)
    end
    return table.concat(parts, "; ")
end

local function watch(flight, now)
    local heli = Unit.getByName(flight.helicopter)
    local state = { tostring(heli ~= nil), tostring(heli ~= nil and heli:inAir()) }
    for _, name in ipairs(flight.soldiers) do
        local soldier = Unit.getByName(name)
        state[#state + 1] = tostring(soldier ~= nil)
        if soldier then
            local p = soldier:getPoint()
            flight.starts[name] = flight.starts[name] or p
            if heli and flight.landed and not flight.left then
                flight.nearest[name] =
                    math.min(flight.nearest[name] or math.huge, TEST.distance(heli, soldier))
            end
        end
    end
    local start = flight.starts[flight.soldiers[1]]
    if heli and start and not flight.left then
        if not flight.landed then
            if not heli:inAir() and away(heli:getPoint(), start) < PICKUP_RANGE then
                flight.landed = now
            end
        elseif heli:inAir() then
            flight.left = now
        end
    end

    state = table.concat(state, " ")
    if state ~= flight.state or now >= flight.next_line then
        flight.state, flight.next_line = state, now + 30
        say(flight, describe(flight, heli))
    end
end

for name in pairs(PICKUPS) do
    local flight = {
        name = name,
        soldiers = { name .. " soldier-1" },
        helicopter = name .. " helicopter-1",
        starts = {},
        nearest = {},
        next_line = 0,
    }
    if name == "Cluster" or name == "Unnamed" then
        flight.soldiers[2] = name .. " mate-1"
    end
    flights[name] = flight
    owners[flight.helicopter] = flight
    for _, soldier in ipairs(flight.soldiers) do
        owners[soldier] = flight
    end
    timer.scheduleFunction(function(_, now)
        local ok, problem = pcall(watch, flight, now)
        if not ok then
            say(flight, "script error: " .. tostring(problem))
        end
        return now + 2
    end, nil, timer.getTime() + 2)
end

local event_names = {}
for event_name, id in pairs(world.event) do
    event_names[id] = event_name
end
world.addEventHandler({
    onEvent = function(_, event)
        pcall(function()
            local unit = event.initiator and event.initiator:getName()
            if unit and owners[unit] then
                say(owners[unit], (event_names[event.id] or event.id) .. " " .. unit)
            end
        end)
    end,
})

for name, description in pairs(PICKUPS) do
    local flight = flights[name]
    TEST:within(720, name .. ": " .. description, function()
        for _, soldier in ipairs(flight.soldiers) do
            if not flight.starts[soldier] then
                return false, soldier .. " was never there"
            end
            if TEST.is_lost(soldier) then
                return false, soldier .. " died"
            end
        end
        if not flight.landed then
            return false, "the helicopter never landed"
        end
        if not flight.left then
            return false, string.format("landed at %d s and never left", flight.landed)
        end
        local waited = flight.left - flight.landed
        local parts = { string.format("helicopter waited %d of %d s", waited, HOLD) }
        for _, soldier in ipairs(flight.soldiers) do
            parts[#parts + 1] = string.format(
                "%s came within %.0f m",
                soldier,
                flight.nearest[soldier] or math.huge
            )
        end
        local boarded = waited < EARLY
        if name == "Nobody" then
            boarded = not boarded
        end
        return boarded, table.concat(parts, ", ")
    end)
end
