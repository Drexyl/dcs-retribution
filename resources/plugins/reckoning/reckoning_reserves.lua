-- The books of the reserves.
--
-- Everything that a module spawns comes from a squadron or base of the campaign. Each
-- of them is a pool (RECKONING.data.pools). A module draws from a pool, tells which
-- groups it spawned from the draw, and hands back what came home. What is lost is
-- reported to the campaign, which takes it off the inventory.

RECKONING.reserves = { pools = {}, unit_draws = {} }

local reserves = RECKONING.reserves

function reserves:load(pools)
    for id, pool in pairs(pools or {}) do
        self.pools[id] = {
            id = id,
            side = pool.side,
            kind = pool.kind,
            unit_type = pool.type,
            base = pool.base,
            total = pool.count,
            out = 0,
            lost = 0,
            drawn = 0,
        }
    end
end

--- How many are left to draw.
function reserves:available(pool_id)
    local pool = self.pools[pool_id]
    if not pool then
        return 0
    end
    return pool.total - pool.out - pool.lost
end

--- Pools of one side and kind ("aircraft" or "vehicle") that have something left.
function reserves:find(side, kind)
    local found = {}
    for id, pool in pairs(self.pools) do
        if pool.side == side and pool.kind == kind and self:available(id) > 0 then
            found[#found + 1] = pool
        end
    end
    table.sort(found, function(a, b) return a.id < b.id end)
    return found
end

local Draw = {}
Draw.__index = Draw

--- Takes units from a pool.
-- @return a draw, or nil if the pool doesn't have that many.
function reserves:draw(pool_id, count, owner)
    if count < 1 or self:available(pool_id) < count then
        return nil
    end
    local pool = self.pools[pool_id]
    pool.out = pool.out + count
    pool.drawn = pool.drawn + count
    RECKONING.log:detail("%s drew %d from %s", tostring(owner), count, pool_id)
    RECKONING.results:mark_changed()
    return setmetatable({ pool = pool, open = count, units = {} }, Draw)
end

--- Says which units were spawned from the draw, so that their loss is counted.
function Draw:attach(unit_names)
    for _, name in ipairs(unit_names) do
        self.units[name] = true
        reserves.unit_draws[name] = self
    end
end

--- Hands units back. Without a count, everything that is still out.
function Draw:give_back(count)
    count = math.min(count or self.open, self.open)
    self.open = self.open - count
    self.pool.out = self.pool.out - count
    if self.open == 0 then
        self:forget_units()
    end
    RECKONING.results:mark_changed()
end

--- Counts a loss. Called for the attached units when they die.
function Draw:lose(count)
    count = math.min(count or 1, self.open)
    self.open = self.open - count
    self.pool.out = self.pool.out - count
    self.pool.lost = self.pool.lost + count
    if self.open == 0 then
        self:forget_units()
    end
    RECKONING.results:mark_changed()
end

function Draw:forget_units()
    for name in pairs(self.units) do
        if reserves.unit_draws[name] == self then
            reserves.unit_draws[name] = nil
        end
    end
    self.units = {}
end

local LOSS_EVENTS = {
    [world.event.S_EVENT_CRASH] = "initiator",
    [world.event.S_EVENT_DEAD] = "initiator",
    [world.event.S_EVENT_UNIT_LOST] = "initiator",
    [world.event.S_EVENT_KILL] = "target",
}

function reserves:on_event(event)
    local object = LOSS_EVENTS[event.id] and event[LOSS_EVENTS[event.id]]
    if not object or not object.getName then
        return
    end
    local ok, name = pcall(object.getName, object)
    local draw = ok and self.unit_draws[name]
    if draw then
        -- DCS reports most losses with several events. The first one counts.
        self.unit_draws[name] = nil
        draw.units[name] = nil
        draw:lose(1)
    end
end

function reserves:export()
    local list = {}
    for id, pool in pairs(self.pools) do
        if pool.drawn > 0 then
            list[#list + 1] = {
                pool = id,
                size = pool.total,
                drawn = pool.drawn,
                lost = pool.lost,
                out = pool.out,
            }
        end
    end
    return list
end
