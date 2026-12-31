-- Air defence run by MOOSE's MANTIS, with SEAD and SHORAD, instead of Skynet.
--
-- MANTIS switches a missile site's radar on when something that the network has seen
-- comes into range. SEAD makes sites go quiet when an anti-radiation missile comes in,
-- and SHORAD wakes the point defences around them.
--
-- MANTIS finds its groups by the beginning of their names and doesn't know about power
-- and communications. This module gives it the exact groups of the campaign's network,
-- and these rules, which are those of the Skynet plugin:
--   without power          a site or radar is dark
--   without communications, command or a radar that covers it
--                          a site is on its own and keeps its radar on
--   long range sites       help to look for aircraft, so their radars stay on
-- Something that the campaign doesn't list any supply for has its own.
--
-- MOOSE itself isn't changed. Only the objects that are created here are.

RECKONING.airdefence = { networks = {}, dark = {} }

local airdefence = RECKONING.airdefence

local LOOK_INTERVAL = 20
local CHECK_INTERVAL = 15
local EVERY_SITE = 1000
-- If the campaign doesn't know how far a radar sees.
local RADAR_RANGE = 100000
local AWACS_RANGE = 400000
local SIDES = { [1] = "red", [2] = "blue" }

--- Finds the building or vehicle that supplies something. nil if it isn't there.
local function find(name)
    -- The mission file adds this to the names of static objects.
    return StaticObject.getByName(name .. " object") or Unit.getByName(name)
end

local function works(object)
    return object ~= nil and object:isExist() and object:getLife() >= 1
end

local function any_works(names)
    -- An empty list means that it was never there.
    if #names == 0 then
        return true
    end
    for _, name in ipairs(names) do
        if works(find(name)) then
            return true
        end
    end
    return false
end

--- Keeps the names of what is in the mission.
local function present(names)
    local found = {}
    for _, name in ipairs(names or {}) do
        if find(name) then
            found[#found + 1] = name
        end
    end
    return found
end

local function distance_squared(a, b)
    return (a.x - b.x) ^ 2 + (a.z - b.z) ^ 2
end

--- The place of a group that still exists.
local function place_of(name)
    local group = Group.getByName(name)
    local unit = group and group:isExist() and group:getUnit(1)
    return unit and unit:isActive() and unit:getPoint() or nil
end

-- MOOSE's three classes switch radars and send groups away in many places. All of them
-- go through the object of the group.
local function rule_over(group, may_move)
    local name = group:GetName()
    group.EnableEmission = function(self, on, ...)
        return GROUP.EnableEmission(self, on and not airdefence.dark[name], ...)
    end
    if not may_move then
        group.RelocateGroundRandomInRadius = function(self)
            return self
        end
    end
end

local function set_of(side, names)
    return SET_GROUP:New()
        :FilterCoalitions(SIDES[side])
        :FilterFunction(function(group)
            return names[group:GetName()] ~= nil
        end)
        :FilterOnce()
end

-- What kind of site it is ------------------------------------------------------------

local function is_known(mantis, group)
    for _, unit in pairs(group:GetUnits() or {}) do
        local kind = string.lower(unit:GetTypeName())
        for _, data in ipairs({
            mantis.SamData,
            mantis.SamDataHDS,
            mantis.SamDataSMA,
            mantis.SamDataCH,
        }) do
            for _, entry in pairs(data) do
                if string.find(kind, string.lower(entry.Radar), 1, true) then
                    return true
                end
            end
        end
    end
    return false
end

--- Returns range, height, kind, blind spot and the number of missiles it can shoot down.
local function describe(mantis, group, site)
    if is_known(mantis, group) or group:IsAAA() then
        return MANTIS._GetSAMDataFromUnits(mantis, group:GetName(), nil, nil, nil, group)
    end
    -- A modded site, for example. MOOSE would guess 25 km.
    local range = site.range
    local kind = MANTIS.SamType.POINT
    if range > 75000 then
        kind = MANTIS.SamType.LONG
    elseif range > 25000 then
        kind = MANTIS.SamType.MEDIUM
    elseif range > 12000 then
        kind = MANTIS.SamType.SHORT
    end
    return range * MANTIS.radiusscale[kind], math.max(3000, range / 2), kind, 0, 0
end

-- The state of the network -------------------------------------------------------------

local Network = {}
Network.__index = Network

function Network:has_power(node)
    return any_works(node.power)
end

function Network:has_command()
    if #self.command == 0 then
        return true
    end
    for _, center in ipairs(self.command) do
        if
            works(find(center.name))
            and any_works(center.power)
            and any_works(center.comms)
        then
            return true
        end
    end
    return false
end

--- Where the side's radars that work and report are, and how far they see.
function Network:coverage()
    local seen_from = {}
    local function add(name, range)
        local place = place_of(name)
        if place then
            seen_from[#seen_from + 1] = { name = name, place = place, range = range }
        end
    end
    for _, radar in ipairs(self.radars) do
        if self:has_power(radar) and any_works(radar.comms) then
            add(radar.group, radar.sees)
        end
    end
    for _, site in pairs(self.sites) do
        if
            site.early_warning
            and self:has_power(site)
            and any_works(site.comms)
            and not self.mantis.SuppressedGroups[site.group]
        then
            add(site.group, site.sees)
        end
    end
    for _, name in ipairs(self.awacs) do
        local unit = Group.getByName(name)
        unit = unit and unit:getUnit(1)
        if unit and unit:inAir() then
            add(name, AWACS_RANGE)
        end
    end
    return seen_from
end

local function is_covered(site, seen_from)
    local place = place_of(site.group)
    if not place then
        return false
    end
    for _, radar in ipairs(seen_from) do
        if
            radar.name ~= site.group
            and distance_squared(place, radar.place) <= radar.range ^ 2
        then
            return true
        end
    end
    return false
end

--- Finds out which sites are dark, on their own, or part of the network.
function Network:update()
    local command, seen_from = self:has_command(), self:coverage()
    for name, site in pairs(self.sites) do
        local before = site.state
        if not self:has_power(site) then
            site.state = "dark"
        elseif not (command and any_works(site.comms)) then
            site.state = "cut off"
        elseif site.early_warning or not is_covered(site, seen_from) then
            site.state = "watching"
        else
            site.state = "linked"
        end
        airdefence.dark[name] = site.state == "dark" or nil
        -- What a site on its own sees stays with it.
        if site.state == "dark" or site.state == "cut off" then
            self.reporting:Remove(name, true)
        elseif not self.reporting:FindGroup(name) then
            self.reporting:Add(name, GROUP:FindByName(name))
        end
        if before ~= site.state then
            RECKONING.log:detail("%s is %s", name, site.state)
            if site.state == "dark" then
                self:go_dark(GROUP:FindByName(name))
            end
        end
    end
    for _, radar in ipairs(self.radars) do
        local powered = self:has_power(radar)
        if not (powered and any_works(radar.comms)) then
            self.mantis.EWR_Group:Remove(radar.group, true)
        end
        if not powered and not airdefence.dark[radar.group] then
            airdefence.dark[radar.group] = true
            RECKONING.log:detail("%s is dark", radar.group)
            self:go_dark(GROUP:FindByName(radar.group))
        end
    end
end

function Network:go_dark(group)
    if group and group:IsAlive() then
        group:EnableEmission(false)
    end
end

--- Whether a site has a working radar and isn't hiding from a missile.
function Network:can_look(name, group)
    local mantis = self.mantis
    if
        mantis.SuppressedGroups[name]
        or mantis:_IsScooting(name)
        or group:GetProperty("SHORAD_ACTIVE") == true
    then
        return false
    end
    local ammo = group:GetProperty("MANTIS_AMMO")
    return not (ammo and (ammo.trLost or (ammo.canSleep and ammo.empty)))
end

--- Switches the sites that MANTIS shouldn't decide about. Returns the others.
function Network:switch(sites)
    local others, mantis = {}, self.mantis
    for _, record in pairs(sites) do
        local name = record[1]
        local site = self.sites[name]
        local group = GROUP:FindByName(name)
        if not site or not group or not group:IsAlive() then
            others[#others + 1] = record
        elseif site.state == "dark" then
            group:EnableEmission(false)
            mantis.SamStateTracker[name] = "GREEN"
        elseif site.state ~= "linked" and self:can_look(name, group) then
            mantis:_SwitchSAMGroup(group, true)
            if mantis.SamStateTracker[name] ~= "RED" then
                mantis.SamStateTracker[name] = "RED"
                mantis:__RedState(1, group)
            end
        else
            others[#others + 1] = record
        end
    end
    return others
end

-- Setting up MOOSE ---------------------------------------------------------------------

--- Changes this one MANTIS where the campaign knows better.
function Network:adapt(mantis)
    local network = self
    local descriptions = {}

    mantis._GetSAMRange = function(self, name, group)
        if not descriptions[name] then
            group = group or GROUP:FindByName(name)
            descriptions[name] = { describe(self, group, network.sites[name]) }
        end
        return unpack(descriptions[name], 1, 5)
    end

    mantis._CheckLoop = function(self, sites, ...)
        local ok, others = RECKONING.guard("Air defence", network.switch, network, sites)
        return MANTIS._CheckLoop(self, ok and others or sites, ...)
    end

    mantis.onbeforeStatus = function(self, ...)
        RECKONING.guard("Air defence", network.update, network)
        return MANTIS.onbeforeStatus(self, ...)
    end

    -- MANTIS switches on a random site when it has no radar. See Network:update.
    mantis._CheckAnyEWRAlive = function()
        return true
    end

    mantis.SetSAMStartState = function(self)
        -- SEAD keeps its lists in the class. With two networks each would act for the
        -- sites of the other one too.
        local shared = SEAD.SEADGroupPrefixes
        SEAD.SEADGroupPrefixes = {}
        MANTIS.SetSAMStartState(self)
        self.mysead.SEADGroupPrefixes = SEAD.SEADGroupPrefixes
        self.mysead.SuppressedGroups = {}
        self.mysead.SuppressionState = {}
        self.mysead.WeaponTracks = {}
        SEAD.SEADGroupPrefixes = shared
        -- MANTIS would create a SHORAD that switches off everything called SHORAD.
        self.autoshorad = false
        return self
    end

    mantis.StartIntelDetection = function(self)
        local all = self.SAM_Group
        self.SAM_Group = network.reporting
        local detection = MANTIS.StartIntelDetection(self)
        self.SAM_Group = all
        for _, intel in ipairs(self.intelset) do
            intel:SetStatusInterval(LOOK_INTERVAL)
        end
        return detection
    end
end

function Network:start()
    local names, radar_names = {}, {}
    for name in pairs(self.sites) do
        names[name] = true
    end
    for _, radar in ipairs(self.radars) do
        radar_names[radar.group] = true
    end
    for _, name in ipairs(self.awacs) do
        radar_names[name] = true
    end
    local may_move = RECKONING.option("sitesMove") == true
    -- The names are only the beginnings that MANTIS compares the names in events with.
    local list = {}
    for name in pairs(names) do
        list[#list + 1] = name
        rule_over(GROUP:FindByName(name), may_move)
    end
    table.sort(list)
    for _, radar in ipairs(self.radars) do
        if not radar.ship then
            rule_over(GROUP:FindByName(radar.group), may_move)
        end
    end

    local title = "Reckoning " .. SIDES[self.side]
    local mantis =
        MANTIS:New(title, list, {}, nil, SIDES[self.side], false, nil, true)
    mantis.SAM_Group = set_of(self.side, names)
    mantis.EWR_Group = set_of(self.side, radar_names)
    self.reporting = set_of(self.side, names)
    self.mantis = mantis
    mantis:SetMaxActiveSAMs(EVERY_SITE, EVERY_SITE, EVERY_SITE, EVERY_SITE, EVERY_SITE)
    mantis:SetDetectInterval(CHECK_INTERVAL)
    -- Ships look after themselves.
    mantis:SetNavalMissileDefense(false)
    if may_move then
        mantis:SetSAMShootAndScoot(true)
    end
    self:adapt(mantis)
    mantis:Start()

    local shorad = SHORAD:New(
        title .. " SHORAD",
        "No group is called this",
        mantis.SAM_Group,
        mantis.ShoradActDistance,
        mantis.ShoradTime,
        SIDES[self.side],
        true
    )
    shorad:SetDefenseLimits(80, 95)
    shorad.Groupset = mantis.ShoradGroupSet
    shorad:AddCallBack(mantis)
    mantis.Shorad = shorad
    mantis.ShoradLink = true
    mantis.autoshorad = true
    self:update()
end

--- Leaves the sites to DCS, which keeps their radars on.
function Network:stop()
    if self.mantis then
        self.mantis:Stop()
    end
    for name, site in pairs(self.sites) do
        local group = Group.getByName(name)
        if group and site.state ~= "dark" then
            group:enableEmission(true)
        end
    end
end

--- Reads what the campaign knows, without the groups that aren't in the mission.
function airdefence:network(side, data)
    local network = setmetatable({
        side = side,
        sites = {},
        radars = {},
        command = {},
        awacs = {},
    }, Network)
    local function node(entry)
        if not Group.getByName(entry.group) or not GROUP:FindByName(entry.group) then
            return nil
        end
        return {
            group = entry.group,
            power = present(entry.power),
            comms = present(entry.comms),
            range = entry.range or 0,
            sees = (entry.sees or 0) > 0 and entry.sees or RADAR_RANGE,
            early_warning = entry.early_warning,
            ship = entry.ship,
        }
    end
    for _, entry in ipairs(data.sites or {}) do
        local site = node(entry)
        if site and RECKONING.claims:claim(entry.group, "airdefence") then
            network.sites[entry.group] = site
        end
    end
    for _, entry in ipairs(data.radars or {}) do
        local radar = node(entry)
        if
            radar
            and (entry.ship or RECKONING.claims:claim(entry.group, "airdefence"))
        then
            table.insert(network.radars, radar)
        end
    end
    for _, entry in ipairs(data.command or {}) do
        if find(entry.name) then
            table.insert(network.command, {
                name = entry.name,
                power = present(entry.power),
                comms = present(entry.comms),
            })
        end
    end
    for _, awacs in ipairs(RECKONING.data.awacs or {}) do
        if awacs.side == side then
            table.insert(network.awacs, awacs.group)
        end
    end
    return network
end

RECKONING.module({
    name = "airdefence",
    enabled = function()
        return (RECKONING.data.air_defence or {}).engine == "moose"
    end,
    start = function()
        for side = 1, 2 do
            local network =
                airdefence:network(side, RECKONING.data.air_defence[side] or {})
            if next(network.sites) then
                airdefence.networks[side] = network
                network:start()
            end
        end
    end,
    stop = function()
        for _, network in pairs(airdefence.networks) do
            RECKONING.guard("Stopping air defence", network.stop, network)
        end
        airdefence.dark = {}
    end,
})
