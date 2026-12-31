-- Logistics during the mission.
--
-- Counts the fuel and weapons that aircraft and missile sites use, for the campaign to
-- take from the stock of their bases. Missile sites of bases that have run out hold
-- their fire. Players of helicopters and transport aircraft can carry supplies between
-- bases: in the hold, as a crate that they sling or load themselves, or dropped from
-- low level.
--
-- What is moved here is reported as a supply run. The campaign moves its own convoys,
-- ships and airlifts.

RECKONING.supply = {
    -- By unit name: carried and fired (counts by kind), fuel (kg used in flights that
    -- are over), start (kg at takeoff, while it flies), last (kg when last seen).
    sorties = {},
    -- By base id.
    site_shots = {},
    -- By unit name: origin, kind, tonnes (as they count for the campaign).
    holds = {},
    crates = {},
    menus = {},
    crate_count = 0,
}

local supply = RECKONING.supply

local CHECK_INTERVAL = 30
local CRATE_INTERVAL = 10
-- In meters.
local BASE_RADIUS, DROP_HEIGHT = 4000, 300
local CRATE_AHEAD = 30
-- What survives a drop.
local DROPPED_SHARE = 0.8
-- Of the weight that an aircraft can lift. The rest is fuel and crew.
local PAYLOAD_SHARE = 0.35
local MOST_PAYLOAD = 25
local CRATE_SHARE = 0.6
-- Skynet also gives free fire to mobile sites that have moved.
local HOLD_FIRE_INTERVAL = 30
-- Tonnes that a base out of missiles needs for its sites to fire again.
local ENOUGH_TO_FIRE = 5
local TITLE = "Supplies"
local WORTH = { ["One load"] = 1, ["Five loads"] = 5, ["Ten loads"] = 10 }
local KINDS = {
    { id = "fuel", name = "fuel", static = "fueltank_cargo", shape = "fueltank_cargo" },
    { id = "munitions", name = "munitions", static = "ammo_cargo", shape = "ammo_box_cargo" },
    { id = "weapons", name = "guided weapons", static = "ammo_cargo", shape = "ammo_box_cargo" },
}

local function data()
    return RECKONING.data.supply
end

-- What is used up -------------------------------------------------------------------

--- "aa", "rocket" or "other", or nothing for shells.
local function kind_of(description)
    if not description or description.category == Weapon.Category.SHELL then
        return nil
    elseif description.category == Weapon.Category.ROCKET then
        return "rocket"
    elseif
        description.category == Weapon.Category.MISSILE
        and description.missileCategory == Weapon.MissileCategory.AAM
    then
        return "aa"
    end
    return "other"
end

local function fuel_of(unit)
    local description = unit:getDesc() or {}
    return (unit:getFuel() or 0) * (description.fuelMassMax or 0)
end

local function ammunition_of(unit)
    local carried = {}
    for _, item in ipairs(unit:getAmmo() or {}) do
        local kind = kind_of(item.desc)
        if kind then
            carried[kind] = (carried[kind] or 0) + (item.count or 0)
        end
    end
    return carried
end

local function is_aircraft(unit)
    local category = unit and unit.getDesc and unit:isExist() and (unit:getDesc() or {}).category
    return category == Unit.Category.AIRPLANE or category == Unit.Category.HELICOPTER
end

function supply:sortie(unit)
    local name = unit:getName()
    if not self.sorties[name] then
        self.sorties[name] = { carried = ammunition_of(unit), fired = {}, fuel = 0 }
    end
    return self.sorties[name]
end

function supply:took_off(unit)
    local sortie = self:sortie(unit)
    if not sortie.start then
        sortie.start = fuel_of(unit)
        sortie.last = sortie.start
    end
end

function supply:landed(unit)
    local sortie = self.sorties[unit:getName()]
    if sortie and sortie.start then
        sortie.fuel = sortie.fuel + math.max(0, sortie.start - fuel_of(unit))
        sortie.start = nil
    end
end

--- A new aircraft with the name of one that is gone.
function supply:replaced(unit)
    local sortie = self.sorties[unit:getName()]
    if sortie and sortie.start then
        sortie.fuel = sortie.fuel + math.max(0, sortie.start - sortie.last)
        sortie.start = nil
    end
end

function supply:watch_aircraft()
    for _, side in ipairs({ coalition.side.BLUE, coalition.side.RED }) do
        for _, category in ipairs({ Group.Category.AIRPLANE, Group.Category.HELICOPTER }) do
            for _, group in ipairs(coalition.getGroups(side, category)) do
                for _, unit in ipairs(group:getUnits() or {}) do
                    if unit:isExist() and unit:isActive() and unit:inAir() then
                        self:took_off(unit)
                        self.sorties[unit:getName()].last = fuel_of(unit)
                    end
                end
            end
        end
    end
    RECKONING.results:mark_changed()
end

function supply:shot(event)
    local unit, weapon = event.initiator, event.weapon
    if
        not unit
        or not weapon
        or not unit.getGroup
        or not weapon.getDesc
        or not unit:isExist()
    then
        return
    end
    local kind = kind_of(weapon:getDesc())
    if not kind then
        return
    end
    if is_aircraft(unit) then
        local sortie = self:sortie(unit)
        sortie.fired[kind] = (sortie.fired[kind] or 0) + 1
    -- Ships have their missiles aboard.
    elseif (unit:getDesc() or {}).category ~= Unit.Category.SHIP then
        local group = unit:getGroup()
        local site = group and RECKONING.intel.by_group[group:getName()]
        local base = site and (RECKONING.data.sites[site] or {}).base
        if base then
            self.site_shots[base] = (self.site_shots[base] or 0) + 1
        end
    end
end

function supply:export_sorties()
    local list = {}
    for name, sortie in pairs(self.sorties) do
        local fired, fuel = {}, sortie.fuel
        for kind, count in pairs(sortie.fired) do
            -- An aircraft that shot more than it was seen to carry was rearmed.
            fired[kind] = count / math.max(1, sortie.carried[kind] or count)
        end
        if sortie.start then
            fuel = fuel + math.max(0, sortie.start - sortie.last)
        end
        list[#list + 1] = { unit = name, fuel = fuel, fired = fired }
    end
    return list
end

function supply:export_site_shots()
    local list = {}
    for base, count in pairs(self.site_shots) do
        list[#list + 1] = { base = base, count = count }
    end
    return list
end

-- Bases -----------------------------------------------------------------------------

local function position_of(base)
    local group = base.ship and Group.getByName(base.ship)
    local ship = group and group:isExist() and group:getUnit(1)
    if ship then
        local at = ship:getPoint()
        return at.x, at.z
    end
    return base.x, base.y
end

--- The base of a side that a point is at.
function supply:base_at(side, point)
    local nearest, best = nil, BASE_RADIUS
    for id in pairs(data().bases) do
        local base = RECKONING.data.bases[id]
        if base and base.side == side then
            local x, y = position_of(base)
            local distance = math.sqrt((x - point.x) ^ 2 + (y - point.z) ^ 2)
            if distance <= best then
                nearest, best = id, distance
            end
        end
    end
    return nearest
end

local function name_of(id)
    return RECKONING.data.bases[id].name
end

function supply:arrive(origin, destination, kind, tonnes)
    local stock = data().bases[destination]
    stock[kind] = stock[kind] + tonnes
    if kind == "munitions" then
        stock.delivered = (stock.delivered or 0) + tonnes
    end
    RECKONING.results:add_supply_run(origin, destination, kind, tonnes)
    RECKONING.log:info(
        "%.1f t of %s from %s to %s",
        tonnes,
        kind,
        name_of(origin),
        name_of(destination)
    )
end

--- Skynet gives a site free fire each time that it switches its radar on.
function supply:hold_skynet()
    local element = SkynetIADSAbstractRadarElement
    if not element or self.go_live then
        return
    end
    self.go_live = element.goLive
    local silent = {}
    for _, site in ipairs(data().silent or {}) do
        silent[site.group] = site
    end
    element.goLive = function(site, ...)
        self.go_live(site, ...)
        local entry = silent[site:getDCSName()]
        if entry and not entry.released then
            RECKONING.guard("Holding fire", self.set_fire, self, entry.group, false)
        end
    end
end

function supply:set_fire(group_name, free)
    local group = Group.getByName(group_name)
    if group and group:isExist() then
        local ground = AI.Option.Ground
        group:getController():setOption(
            ground.id.ROE,
            free and ground.val.ROE.OPEN_FIRE or ground.val.ROE.WEAPON_HOLD
        )
    end
end

--- Missile sites without missiles.
function supply:hold_fire()
    for _, site in ipairs(data().silent or {}) do
        local stock = data().bases[site.base] or {}
        local supplied = (stock.delivered or 0) >= ENOUGH_TO_FIRE
        if not supplied or not site.released then
            self:set_fire(site.group, supplied)
            site.released = supplied
        end
    end
end

-- Flying supplies -------------------------------------------------------------------

function supply:payload(unit)
    local description = unit:getDesc() or {}
    local lift = (description.massMax or 0) - (description.massEmpty or 0)
    return math.min(MOST_PAYLOAD, math.max(0.2, lift * PAYLOAD_SHARE / 1000))
end

local function can_carry(unit)
    local description = unit:getDesc() or {}
    return description.category == Unit.Category.HELICOPTER or unit:hasAttribute("Transports")
end

--- The players in a group whose aircraft can carry something.
function supply:carriers(group_name)
    local group, units = Group.getByName(group_name), {}
    for _, unit in ipairs(group and group:isExist() and group:getUnits() or {}) do
        if unit:getPlayerName() and can_carry(unit) then
            units[#units + 1] = unit
        end
    end
    return units, group
end

local function set_weight(unit, tonnes)
    if trigger.action.setUnitInternalCargo then
        trigger.action.setUnitInternalCargo(unit:getName(), tonnes * 1000)
    end
end

function supply:worth()
    return WORTH[RECKONING.option("supplyWorth", "Five loads")] or 5
end

--- Takes something from the stock of the base that a unit stands at.
-- @return the base and the amount as it counts for the campaign, or nil and a reason.
function supply:take(unit, kind, real)
    if unit:inAir() then
        return nil, "Land at a base first."
    end
    local base = self:base_at(unit:getCoalition(), unit:getPoint())
    if not base then
        return nil, "There is no base of ours here."
    end
    local stock = data().bases[base]
    -- What planned flights need stays.
    local spare = stock[kind.id] - ((stock.reserved or {})[kind.id] or 0)
    local amount = math.min(real * self:worth(), spare)
    if amount < 0.1 then
        return nil, string.format("%s has no %s to spare.", name_of(base), kind.name)
    end
    stock[kind.id] = stock[kind.id] - amount
    return base, amount
end

function supply:load(unit, kind)
    local name = unit:getName()
    if self.holds[name] then
        return "The hold is full. Unload it first."
    end
    local real = self:payload(unit)
    local base, amount = self:take(unit, kind, real)
    if not base then
        return amount
    end
    -- Less than a full load if the base can't spare that much.
    real = math.min(real, amount / self:worth())
    self.holds[name] = { origin = base, kind = kind, tonnes = amount }
    set_weight(unit, real)
    return string.format(
        "%.1f t of %s loaded at %s. Land at another of our bases to unload, or drop it "
            .. "there from below %d ft.",
        real,
        kind.name,
        name_of(base),
        DROP_HEIGHT / 0.3048
    )
end

function supply:unload(unit)
    local name = unit:getName()
    local hold = self.holds[name]
    if not hold then
        return "There is nothing in the hold."
    end
    local at = unit:getPoint()
    local base = self:base_at(unit:getCoalition(), at)
    if not base then
        return "There is no base of ours here."
    end
    local share = 1
    if unit:inAir() then
        if at.y - land.getHeight({ x = at.x, y = at.z }) > DROP_HEIGHT then
            return string.format("Too high to drop it. Go below %d ft.", DROP_HEIGHT / 0.3048)
        end
        share = DROPPED_SHARE
    end
    self.holds[name] = nil
    set_weight(unit, 0)
    if base == hold.origin then
        local stock = data().bases[base]
        stock[hold.kind.id] = stock[hold.kind.id] + hold.tonnes
        return "Returned to the stock of " .. name_of(base) .. "."
    end
    self:arrive(hold.origin, base, hold.kind.id, hold.tonnes * share)
    return string.format(
        "%s %s at %s. It counts as %.0f t for the campaign.",
        hold.kind.name:gsub("^%l", string.upper),
        share < 1 and "dropped" or "unloaded",
        name_of(base),
        hold.tonnes * share
    )
end

--- A crate for a sling, or for the aircraft's own cargo system.
function supply:crate(unit, kind)
    local real = math.max(0.4, self:payload(unit) * CRATE_SHARE)
    local base, amount = self:take(unit, kind, real)
    if not base then
        return amount
    end
    self.crate_count = self.crate_count + 1
    local position = unit:getPosition()
    local heading = math.atan2(position.x.z, position.x.x)
    local name = string.format("Supplies #%d", self.crate_count)
    coalition.addStaticObject(unit:getCountry(), {
        name = name,
        type = kind.static,
        shape_name = kind.shape,
        category = "Cargos",
        x = position.p.x + CRATE_AHEAD * math.cos(heading),
        y = position.p.z + CRATE_AHEAD * math.sin(heading),
        heading = heading,
        mass = math.floor(real * 1000),
        canCargo = true,
    })
    self.crates[name] =
        { origin = base, kind = kind, tonnes = amount, side = unit:getCoalition() }
    return string.format(
        "A crate with %.1f t of %s is ahead of you. Take it to another of our bases.",
        real,
        kind.name
    )
end

function supply:check_crates()
    for name, crate in pairs(self.crates) do
        local static = StaticObject.getByName(name)
        if not static or not static:isExist() then
            -- Aboard an aircraft, a crate may not exist. It is lost if it never returns.
            crate.gone = true
        else
            crate.gone = false
            local at = static:getPoint()
            local on_ground = at.y - land.getHeight({ x = at.x, y = at.z }) < 5
            local resting = crate.last
                and (crate.last.x - at.x) ^ 2 + (crate.last.z - at.z) ^ 2 < 1
            crate.last = at
            local base = on_ground and resting and self:base_at(crate.side, at)
            if base and base ~= crate.origin then
                self.crates[name] = nil
                self:arrive(crate.origin, base, crate.kind.id, crate.tonnes)
                static:destroy()
                trigger.action.outTextForCoalition(
                    crate.side,
                    string.format(
                        "A crate of %s has arrived at %s. It counts as %.0f t.",
                        crate.kind.name,
                        name_of(base),
                        crate.tonnes
                    ),
                    15
                )
            end
        end
    end
end

function supply:status(side)
    local lines = {}
    for id, stock in pairs(data().bases) do
        local base = RECKONING.data.bases[id]
        if base and base.side == side then
            local line =
                string.format("%s: %.0f t fuel, %.0f t munitions", base.name, stock.fuel, stock.munitions)
            if data().level == "full" then
                line = line .. string.format(", %.0f t guided weapons", stock.weapons)
            end
            lines[#lines + 1] = line
        end
    end
    table.sort(lines)
    return "In stock when the mission began, and what was flown since:\n"
        .. table.concat(lines, "\n")
end

local function tell(group, text)
    trigger.action.outTextForGroup(group:getID(), text, 20)
end

--- Runs something for every player of a group and shows the answers.
function supply:for_group(group_name, f, ...)
    local units, group = self:carriers(group_name)
    local answers = {}
    for _, unit in ipairs(units) do
        answers[#answers + 1] = f(self, unit, ...)
    end
    if group and #answers > 0 then
        tell(group, table.concat(answers, "\n"))
    end
end

function supply:add_menu(module, group_name)
    local group = GROUP:FindByName(group_name)
    if not group then
        return
    end
    local root = MENU_GROUP:New(group, TITLE)
    local function command(text, parent, f, ...)
        local arguments = { ... }
        MENU_GROUP_COMMAND:New(group, text, parent, function()
            module:run(self.for_group, self, group_name, f, unpack(arguments))
        end)
    end
    for _, kind in ipairs(KINDS) do
        if kind.id ~= "weapons" or data().level == "full" then
            command("Load " .. kind.name, root, self.load, kind)
        end
    end
    command("Unload or drop here", root, self.unload)
    local crates = MENU_GROUP:New(group, "Crate for a sling or the cargo bay", root)
    for _, kind in ipairs(KINDS) do
        if kind.id ~= "weapons" or data().level == "full" then
            command("With " .. kind.name, crates, self.crate, kind)
        end
    end
    command("What our bases have", root, function(_, unit)
        return self:status(unit:getCoalition())
    end)
    self.menus[group_name] = root
end

function supply:check_menus(module)
    for _, side in ipairs({ coalition.side.BLUE, coalition.side.RED }) do
        for _, unit in ipairs(coalition.getPlayers(side)) do
            local group = unit:getGroup()
            local name = group and group:getName()
            if name and not self.menus[name] and can_carry(unit) then
                self:add_menu(module, name)
            end
        end
    end
end

function supply:forget(unit)
    if unit and unit.getName then
        self.holds[unit:getName()] = nil
    end
end

RECKONING.module({
    name = "supply",
    enabled = function()
        return data() ~= nil
    end,
    start = function(self)
        self:every(CHECK_INTERVAL, function()
            supply:watch_aircraft()
        end, 1)
        supply:hold_skynet()
        self:every(HOLD_FIRE_INTERVAL, function()
            supply:hold_fire()
        end, 1)
        self:on(world.event.S_EVENT_TAKEOFF, function(event)
            if is_aircraft(event.initiator) then
                supply:took_off(event.initiator)
            end
        end)
        self:on(world.event.S_EVENT_LAND, function(event)
            if is_aircraft(event.initiator) then
                supply:landed(event.initiator)
            end
        end)
        self:on(world.event.S_EVENT_BIRTH, function(event)
            if is_aircraft(event.initiator) then
                supply:replaced(event.initiator)
            end
        end)
        self:on(world.event.S_EVENT_SHOT, function(event)
            supply:shot(event)
        end)
        if not RECKONING.option("supplyRuns", true) then
            return
        end
        self:every(10, function()
            supply:check_menus(self)
        end, 1)
        self:every(CRATE_INTERVAL, function()
            supply:check_crates()
        end)
        for _, event_id in ipairs({
            world.event.S_EVENT_CRASH,
            world.event.S_EVENT_DEAD,
            world.event.S_EVENT_PLAYER_LEAVE_UNIT,
        }) do
            self:on(event_id, function(event)
                supply:forget(event.initiator)
            end)
        end
        self:on(world.event.S_EVENT_BIRTH, function(event)
            -- A new aircraft in the same slot is empty, and may have lost its menu.
            local unit = event.initiator
            if unit and unit.getPlayerName and unit:getPlayerName() and unit:getGroup() then
                supply:forget(unit)
                local name = unit:getGroup():getName()
                if supply.menus[name] then
                    supply.menus[name]:Remove()
                    supply.menus[name] = nil
                end
            end
        end)
    end,
    stop = function()
        for _, menu in pairs(supply.menus) do
            menu:Remove()
        end
        supply.menus = {}
    end,
})
