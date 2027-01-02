-- Writes where everything is and what was lost, for the app's live map.
--
-- The file is live.json, beside state.json. It is overwritten every few seconds, and
-- game/livemission/picture.py reads it. Everything is in it, also what a side can't see:
-- the app decides who is shown what.
--
--   units    list of: name, type, side, category (Unit.Category), x, y, altitude (m),
--            heading (degrees from the map's north), speed (m/s), whether it is in the
--            air, whether a player flies it, and what the other side knows about it:
--            0 nothing, 1 that something is there, 2 also what it is
--   losses   list of: seconds since the start, name, type, side, category (or -1 for
--            buildings), x, y, the name and side of who did it, if anyone did, and
--            what the other side knew about it
--
-- Each unit becomes text by itself, because writing everything as JSON at once would
-- make the mission stutter.

RECKONING.live = { passes = 0, looks = 0, units = {}, known = {}, spotted = {},
                   losses = {}, gone = {}, dead = {}, killers = {} }

local live = RECKONING.live

local INTERVAL = 5
-- Vehicles are slow and many, and looking for what is detected takes long.
local PASSES_PER_GROUND = 3
local PASSES_PER_LOOK = 2
-- Seconds between a unit's loss and the report of who did it, whichever comes first.
local SAME_KILL = 30
local SIDES = { 0, 1, 2 }

local function quote(text)
    return json:encode(tostring(text))
end

--- Asks an object something. DCS raises an error if it is gone, which is normal for
-- those in an event.
local function ask(object, method)
    local ok, answer = pcall(function()
        return object[method](object)
    end)
    return ok and answer or nil
end

local function opponent(side)
    return side == 1 and 2 or side == 2 and 1 or 0
end

function live:path()
    local state = debriefing_file_location
    return state and state ~= "" and (string.gsub(state, "[^\\/]*$", "")) .. "live.json" or nil
end

--- Remembers what the sensors of a group pick up.
function live:look(group)
    local controller = group:getController()
    if not controller then
        return
    end
    local kinds = Controller.Detection
    -- Not the warning receiver, which doesn't tell where something is.
    local found = controller:getDetectedTargets(
        kinds.VISUAL, kinds.OPTIC, kinds.RADAR, kinds.IRST
    )
    for _, contact in ipairs(found or {}) do
        local target = contact.object
        if
            target
            and target:isExist()
            and Object.getCategory(target) == Object.Category.UNIT
            and target:getCoalition() == opponent(group:getCoalition())
            -- A wreck's name may soon be that of a player's next aircraft.
            and not self:loss_of(target)
        then
            local name = target:getName()
            local spotted = self.spotted[name]
            if not spotted then
                spotted = {}
                self.spotted[name] = spotted
            end
            spotted.look = self.looks
            if contact.type then
                spotted.recognized = self.looks
            end
        end
    end
end

--- What the other side knows about a unit: 0, 1 or 2. Only the latest look counts,
-- because a unit that is out of sight would be followed otherwise.
-- @param since the number of the oldest look that counts, or the latest if omitted
function live:knowledge(name, since)
    local spotted = self.spotted[name]
    since = since or self.looks
    if not spotted or spotted.look < since then
        return 0
    end
    return spotted.recognized and spotted.recognized >= since and 2 or 1
end

--- One unit that DCS can't describe must not keep the others from being reported.
local function try(f, ...)
    local ok, result = pcall(f, ...)
    if ok then
        return result
    end
    if not live.complained then
        live.complained = true
        RECKONING.log:warn("Left something out of the live data: %s", tostring(result))
    end
end

local function describe(unit, side, category)
    local name = unit:getName()
    local known = live.known[name]
    if not known or known.object ~= unit.id_ then
        if known then
            -- Another unit took the name, such as a player's next aircraft.
            live.spotted[name] = nil
        end
        known = { type = unit:getTypeName(), object = unit.id_ }
        known.start = string.format("[%s,%s,", quote(name), quote(known.type))
        live.known[name] = known
    end
    local position, velocity = unit:getPosition(), unit:getVelocity()
    local p, ahead = position.p, position.x
    local speed = math.sqrt(velocity.x ^ 2 + velocity.y ^ 2 + velocity.z ^ 2)
    local heading = math.deg(math.atan2(ahead.z, ahead.x)) % 360
    local check = p.x + p.y + p.z + speed + heading
    if check ~= check or math.abs(check) == math.huge then
        -- Not numbers, which would make the whole file unreadable.
        return nil
    end
    known.side, known.category, known.x, known.y = side, category, p.x, p.z
    return string.format(
        "%s%d,%d,%.0f,%.0f,%.0f,%.0f,%.1f,%s,%s,%d]",
        known.start,
        side,
        category,
        p.x,
        p.z,
        p.y,
        heading,
        speed,
        tostring(unit:inAir() == true),
        tostring(unit:getPlayerName() ~= nil),
        live:knowledge(name)
    )
end

--- The loss of this very object, and not of another one that had its name.
function live:loss_of(object)
    return object.id_ and self.dead[object.id_]
end

--- Describes the units of one category.
function live:gather(category)
    local found = {}
    for _, side in ipairs(SIDES) do
        for _, group in ipairs(coalition.getGroups(side, category) or {}) do
            -- Others may have removed it since the list was made.
            if group:isExist() then
                for _, unit in ipairs(group:getUnits() or {}) do
                    -- A wreck may still exist for a while.
                    if unit:isExist() and unit:isActive() and not self:loss_of(unit) then
                        local line = try(describe, unit, side, category)
                        if line then
                            found[#found + 1] =
                                { name = unit:getName(), line = line, time = timer.getTime() }
                        end
                        RECKONING.breathe()
                    end
                end
            end
        end
    end
    self.units[category] = found
end

function live:look_around()
    self.looks = self.looks + 1
    for _, side in ipairs({ 1, 2 }) do
        for _, group in ipairs(coalition.getGroups(side) or {}) do
            if group:isExist() then
                for _, unit in ipairs(group:getUnits() or {}) do
                    if unit:isExist() and unit:isActive() then
                        try(self.look, self, group)
                        break
                    end
                end
                RECKONING.breathe()
            end
        end
    end
end

function live:refresh()
    if self.passes % PASSES_PER_LOOK == 0 then
        self:look_around()
    end
    self:gather(Unit.Category.AIRPLANE)
    self:gather(Unit.Category.HELICOPTER)
    self:gather(Unit.Category.SHIP)
    if self.passes % PASSES_PER_GROUND == 0 then
        self:gather(Unit.Category.GROUND_UNIT)
    end
    self.passes = self.passes + 1
end

function live:as_json(ended)
    local units, losses = {}, {}
    for _, found in pairs(self.units) do
        for _, unit in ipairs(found) do
            local loss = self.gone[unit.name]
            if not loss or loss.time < unit.time then
                units[#units + 1] = unit.line
            end
        end
    end
    for i, loss in ipairs(self.losses) do
        local killer = loss.killer
        losses[i] = string.format(
            "%s%s,%s,%d]",
            loss.start,
            killer and quote(killer.name) or "null",
            killer and tostring(killer.side) or "null",
            loss.known
        )
    end
    return string.format(
        '{"version":1,"mission":%s,"time":%.0f,"clock":%.0f,"ended":%s,"units":[',
        quote(RECKONING.data.mission_id or ""),
        timer.getTime(),
        timer.getAbsTime(),
        tostring(ended == true)
    ) .. table.concat(units, ",\n") .. '],"losses":[' .. table.concat(losses, ",\n") .. "]}"
end

function live:write(ended)
    -- Before the file is opened, which empties it.
    local text = self:as_json(ended)
    local path = self:path()
    local file, problem
    if path then
        file, problem = io.open(path, "w")
    else
        problem = "no folder to write to"
    end
    if not file then
        -- Another program may be using it, so the next time may work.
        if not self.warned then
            RECKONING.log:warn("Could not write live data: %s", tostring(problem))
            self.warned = true
        end
        return
    end
    self.warned = false
    file:write(text)
    file:close()
end

--- Notes who destroyed something. DCS may tell this before or after the loss.
function live:killed(event)
    local target = event.target and ask(event.target, "getName")
    local killer = event.initiator and ask(event.initiator, "getName")
    if target and killer then
        target = tostring(target)
        local now = timer.getTime()
        killer = {
            name = killer,
            side = ask(event.initiator, "getCoalition") or 0,
            time = now,
            target = event.target.id_,
        }
        local loss = self:loss_of(event.target)
        if loss then
            if now - loss.time <= SAME_KILL then
                loss.killer = loss.killer or killer
            end
            return
        end
        self.killers[target] = killer
    end
end

function live:lost(object)
    local name, now = object and ask(object, "getName"), timer.getTime()
    if not name then
        return
    end
    name = tostring(name)
    -- One loss causes several events, some of them much later.
    if self:loss_of(object) then
        return
    end
    local unit, loss, kind = self.known[name], self.gone[name], ask(object, "getCategory")
    -- The name was lost before, so this must be another unit for sure, and not a wreck
    -- that DCS put in the place of the first.
    if loss and (kind ~= Object.Category.UNIT or unit and unit.object ~= object.id_) then
        return
    end
    if not unit or not unit.x then
        -- Buildings. Not trees and houses of the map, or pilots on parachutes.
        local point = ask(object, "getPoint")
        local category = -1
        if kind == Object.Category.UNIT and ask(object, "getGroup") then
            -- It was lost before it was described for the first time.
            category = ask(object, "getCategoryEx") or (ask(object, "getDesc") or {}).category
        elseif kind ~= Object.Category.STATIC then
            return
        end
        if not point or not category or point.x - point.x ~= 0 or point.z - point.z ~= 0 then
            return
        end
        if category > Unit.Category.SHIP then
            -- Bunkers and the like.
            category = Unit.Category.GROUND_UNIT
        end
        unit = {
            type = ask(object, "getTypeName") or "",
            side = ask(object, "getCoalition") or 0,
            category = category,
            x = point.x,
            y = point.z,
        }
    end
    local killer = self.killers[name]
    loss = {
        time = now,
        killer = killer
            and (killer.target == object.id_ or killer.target == unit.object)
            and now - killer.time <= SAME_KILL
            and killer
            or nil,
        -- The latest look may not have finished.
        known = self:knowledge(name, self.looks - 1),
        start = string.format(
            "[%.0f,%s,%s,%d,%d,%.0f,%.0f,",
            now,
            quote(name),
            quote(unit.type),
            unit.side,
            unit.category,
            unit.x,
            unit.y
        ),
    }
    self.losses[#self.losses + 1], self.gone[name] = loss, loss
    for _, id in pairs({ object.id_, unit.object }) do
        self.dead[id] = loss
    end
    -- A player can come back under the same name, somewhere else and unseen.
    self.killers[name], self.spotted[name], self.known[name] = nil, nil, nil
end

RECKONING.module({
    name = "live",
    enabled = function()
        return RECKONING.option("liveData", true) and json ~= nil and io ~= nil
    end,
    start = function(self)
        local busy = false
        self:every(INTERVAL, function()
            if busy then
                return
            end
            busy = true
            self:in_steps(function()
                live:refresh()
            end, function()
                busy = false
                live:write()
            end)
        end, 1)
        self:on(world.event.S_EVENT_KILL, function(event)
            live:killed(event)
        end)
        for _, id in ipairs({
            world.event.S_EVENT_UNIT_LOST,
            world.event.S_EVENT_CRASH,
            world.event.S_EVENT_DEAD,
        }) do
            self:on(id, function(event)
                live:lost(event.initiator)
            end)
        end
        self:on(world.event.S_EVENT_MISSION_END, function()
            live:write(true)
        end)
    end,
})
