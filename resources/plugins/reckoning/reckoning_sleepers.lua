-- Ground groups sleep while no enemy is near, with MOOSE's TIRESIAS.
--
-- Asleep means that DCS doesn't compute the AI of a group, and that the AI of the other
-- side doesn't see it. TIRESIAS does that to every ground group that it isn't told to
-- spare, and only aircraft wake them. This module gives it a list instead, which
-- game/missiongenerator/sleepers.py makes. Nothing that isn't on it is ever touched:
--
--   * the air defence network and everything else with a radar or missiles. Others rely
--     on those, and AI pilots fire at them from farther away than a group wakes up.
--   * the targets of planned attacks, missile launchers, coastal defences and ships
--   * the front line, and everything that is created during the mission
--
-- It also wakes groups when enemy vehicles, troops or ships come near, and when they are
-- hit. A group that a player drives is left alone for good. MOOSE itself isn't changed,
-- only the one object that is created here.

RECKONING.sleepers = { records = {}, cells = {} }

local sleepers = RECKONING.sleepers

-- Metres.
local CELL = 20000
local GROUND_REACH = 16000 -- farther than tanks and troops shoot
local CLOSE = 1000 -- vehicles this close to the last one needn't be looked at
-- Seconds.
local AFTER_HIT = 600

local function place_of(name)
    local group = Group.getByName(name)
    local unit = group and group:isExist() and group:getUnit(1)
    return unit and unit:getPoint() or nil
end

local function cell(x, z)
    return math.floor(x / CELL) .. "/" .. math.floor(z / CELL)
end

--- Calls f with every sleeper of another side within a radius.
function sleepers:each_near(point, radius, side, f)
    for cx = math.floor((point.x - radius) / CELL), math.floor((point.x + radius) / CELL) do
        for cz = math.floor((point.z - radius) / CELL), math.floor((point.z + radius) / CELL) do
            for _, record in pairs(self.cells[cx .. "/" .. cz] or {}) do
                if
                    record.side ~= side
                    and (record.x - point.x) ^ 2 + (record.z - point.z) ^ 2 <= radius ^ 2
                then
                    f(record)
                end
            end
        end
    end
end

--- Wakes a group, and keeps it awake until TIRESIAS looks the next time.
function sleepers:wake(record)
    local group, cycle = record.group, self.tiresias._cycle
    local data = group.Tiresias
    if not data then
        data = TIRESIAS._NewData(record.guns and "AAA" or "Vehicle", false)
        data.invisible = false
        group.Tiresias = data
    end
    if data.cycle == cycle and not data.invisible then
        return
    end
    data.cycle = cycle
    if data.invisible then
        group:SetCommandInvisible(false)
        data.invisible = false
    end
    if data.AIOff then
        group:SetAIOn()
        if record.guns then
            group:EnableEmission(true)
        end
        data.AIOff = false
    end
end

--- Leaves a group alone from now on.
function sleepers:remove(name)
    local record = self.records[name]
    if not record then
        return
    end
    TIRESIAS._RestoreGroup(record.group)
    record.group.Tiresias = nil
    self.tiresias.VehicleSet:Remove(name, true)
    self.tiresias.AAASet:Remove(name, true)
    self.cells[record.cell][name] = nil
    self.records[name] = nil
    RECKONING.claims:release(name, "sleepers")
end

--- Files a group under the place where it is. Those that are awake may move a little.
function sleepers:put(record, point)
    if record.cell then
        self.cells[record.cell][record.name] = nil
    end
    record.x, record.z, record.cell = point.x, point.z, cell(point.x, point.z)
    self.cells[record.cell] = self.cells[record.cell] or {}
    self.cells[record.cell][record.name] = record
end

--- Lets a group sleep from now on, if nobody else controls it. It has to stay in place.
function sleepers:add(name, guns)
    if not self.tiresias or self.records[name] then
        return false
    end
    local group, place = GROUP:FindByName(name), place_of(name)
    if not group or not place then
        return false
    end
    local function on_lost()
        self:remove(name)
    end
    if not RECKONING.claims:claim(name, "sleepers", 0, on_lost) then
        return false
    end
    local record = {
        name = name,
        group = group,
        guns = guns,
        side = Group.getByName(name):getCoalition(),
    }
    self.records[name] = record
    self:put(record, place)
    local set = guns and self.tiresias.AAASet or self.tiresias.VehicleSet
    set:Add(name, group)
    return true
end

--- Returns how many groups are asleep, and how many there are.
function sleepers:count()
    local asleep, all = 0, 0
    for _, record in pairs(self.records) do
        if record.group:IsAlive() then
            all = all + 1
            local data = record.group.Tiresias
            if data and data.AIOff then
                asleep = asleep + 1
            end
        end
    end
    return asleep, all
end

--- Wakes the groups that TIRESIAS wouldn't, because no aircraft is near them.
function sleepers:watch_the_ground()
    local function wake(record)
        self:wake(record)
    end
    for _, side in ipairs({ coalition.side.RED, coalition.side.BLUE }) do
        local last
        for _, category in ipairs({ Group.Category.GROUND, Group.Category.SHIP }) do
            for _, group in ipairs(coalition.getGroups(side, category) or {}) do
                local record = self.records[group:getName()]
                for i, unit in ipairs(group:isExist() and group:getUnits() or {}) do
                    if record and unit:getPlayerName() then
                        self:remove(record.name)
                        record = nil
                    elseif record and i == 1 then
                        self:put(record, unit:getPoint())
                    end
                    local point = unit:isActive() and unit:getPoint()
                    if
                        point
                        and not (
                            last
                            and math.abs(last.x - point.x) + math.abs(last.z - point.z) < CLOSE
                        )
                    then
                        last = point
                        self:each_near(point, GROUND_REACH, side, wake)
                    end
                end
            end
        end
    end
    local now = timer.getTime()
    for _, record in pairs(self.records) do
        if record.awake_until then
            if record.awake_until > now then
                self:wake(record)
            else
                record.awake_until = nil
            end
        end
    end
end

--- Changes this one TIRESIAS so that it only knows the groups on the list.
function sleepers:adapt(tiresias, module)
    tiresias.onafterStart = function(self)
        self.FlightSet = SET_GROUP:New()
            :FilterCategories({ "plane", "helicopter" })
            :FilterStart()
        self:HandleEvent(EVENTS.PlayerEnterAircraft, self._EventHandler)
        self:_InitGroups()
        self:__Status(1)
        return self
    end

    -- MOOSE asks DCS for everything around each aircraft. The places of the groups are
    -- known here, which takes far less time.
    tiresias._SwitchOnGroups = function(self, flight, miles)
        module:run(function()
            local group = flight:GetDCSObject()
            if not group or not group:isExist() then
                return
            end
            local radius, side = UTILS.NMToMeters(miles), group:getCoalition()
            -- Each on its own, because players in one flight may be anywhere.
            for _, unit in ipairs(group:getUnits() or {}) do
                -- Aeroplanes on the ground are no threat. Helicopters may bring troops.
                if unit:isExist() and (unit:inAir() or flight:IsHelicopter()) then
                    sleepers:each_near(unit:getPoint(), radius, side, function(record)
                        sleepers:wake(record)
                    end)
                end
            end
        end)
        return self
    end

    tiresias._InitGroups = function(self)
        module:run(sleepers.watch_the_ground, sleepers)
        -- Errors may just have stopped the module. Nobody would wake the groups anymore.
        if sleepers.tiresias ~= self then
            return self
        end
        return TIRESIAS._InitGroups(self)
    end
end

--- Reads the distances from the setting, in nautical miles.
local function wake_distances()
    local text = tostring(RECKONING.option("sleepers", "Off"))
    local aircraft, helicopters =
        string.match(text, "(%d+) NM from aircraft and (%d+) NM from helicopters")
    return tonumber(aircraft), tonumber(helicopters)
end

RECKONING.module({
    name = "sleepers",
    enabled = function()
        return wake_distances() ~= nil
    end,
    start = function(self)
        local aircraft, helicopters = wake_distances()
        local tiresias = TIRESIAS:New()
        sleepers.tiresias = tiresias
        tiresias:SetActivationRanges(helicopters, aircraft)
        -- Guns keep their full range.
        tiresias:SetAAARanges(100, true)
        tiresias.VehicleSet = SET_GROUP:New()
        tiresias.AAASet = SET_GROUP:New()
        tiresias.SAMSet = SET_GROUP:New()
        sleepers:adapt(tiresias, self)
        for _, entry in ipairs(RECKONING.data.sleepers or {}) do
            sleepers:add(entry.group, entry.guns)
        end
        self:on(world.event.S_EVENT_HIT, function(event)
            local target = event.target
            if not target or not target.getGroup then
                return
            end
            local group = target:getGroup()
            local record = group and sleepers.records[group:getName()]
            if record then
                record.awake_until = timer.getTime() + AFTER_HIT
                sleepers:wake(record)
            end
        end)
        self:on(world.event.S_EVENT_PLAYER_ENTER_UNIT, function(event)
            local unit = event.initiator
            local group = unit and unit.getGroup and unit:getGroup()
            if group then
                sleepers:remove(group:getName())
            end
        end)
        local _, all = sleepers:count()
        RECKONING.log:info("%d ground groups may sleep", all)
        self:every(300, function()
            RECKONING.log:detail("Ground groups asleep: %d of %d", sleepers:count())
        end)
    end,
    stop = function()
        if sleepers.tiresias then
            sleepers.tiresias:Stop()
            sleepers.tiresias = nil
        end
        sleepers.records, sleepers.cells = {}, {}
    end,
})
