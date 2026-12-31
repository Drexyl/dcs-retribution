-- What each side finds out during the mission.
--
-- MOOSE's INTEL collects what the sensors of a side's aircraft pick up. A site that a
-- side finds is called on the radio, marked on its F10 map and reported to the campaign.
-- Other modules report what they find with RECKONING.intel:report().
--
-- Only with fog of war. Without it both sides know everything anyway.

RECKONING.intel = { found = {}, news = {}, by_group = {}, by_static = {} }

local intel = RECKONING.intel

local LEVELS = { suspected = 1, located = 2, identified = 3, assessed = 4 }
local LOOK_INTERVAL = 60
-- Finds are collected for this long, so that one flight over a base isn't ten calls.
local NEWS_INTERVAL = 30
local NAMES_PER_CALL = 3
local LINES_IN_PICTURE = 12
-- Their crews are trained to tell what they are looking at.
local SCOUTING_TASKS = {
    ["Recon"] = true, ["Armed Recon"] = true, ["BDA"] = true, ["Surveillance"] = true,
    ["Killbox"] = true, ["Scud Hunt"] = true, ["FAC(A)"] = true,
}

--- Lists which site each group and static object belongs to.
function intel:load(sites)
    self.by_group, self.by_static = {}, {}
    for id, site in pairs(sites or {}) do
        for _, name in ipairs(site.groups or {}) do
            self.by_group[name] = id
        end
        for _, name in ipairs(site.statics or {}) do
            self.by_static[name] = id
        end
    end
end

function intel:has_fog()
    return RECKONING.data.intel ~= nil
end

--- How many units of a site are left. Buildings of the map itself can't be counted.
function intel:count(id)
    local site, count = RECKONING.data.sites[id], 0
    for _, name in ipairs(site and site.groups or {}) do
        local group = Group.getByName(name)
        if group and group:isExist() then
            count = count + group:getSize()
        end
    end
    for _, name in ipairs(site and site.statics or {}) do
        local static = StaticObject.getByName(name)
        if static and static:isExist() then
            count = count + 1
        end
    end
    return count
end

--- What a side calls a site. The kind of ship isn't clear from far away.
function intel:name(id, level)
    local site = RECKONING.data.sites[id]
    if site.kind == "ships" and LEVELS[level] < LEVELS.identified then
        return "Unidentified ships"
    end
    return string.format("%s (%s)", site.name, site.kind)
end

--- Where a site is, as a magnetic bearing and nautical miles from the bullseye.
function intel:where(id, side)
    local site, bullseye = RECKONING.data.sites[id], coalition.getMainRefPoint(side)
    local north, east = site.x - bullseye.x, site.y - bullseye.z
    local bearing = math.deg(math.atan2(east, north)) - UTILS.GetMagneticDeclination()
    return string.format(
        "bullseye %03d for %d",
        math.floor(bearing + 0.5) % 360,
        math.floor(math.sqrt(north * north + east * east) / 1852 + 0.5)
    )
end

local function known_level(id, side)
    local known = ((RECKONING.data.intel or {})[side] or {})[id]
    return known and LEVELS[known.level] or 0
end

function intel:mark(id, side, found)
    if found.mark then
        trigger.action.removeMark(found.mark)
    end
    local site = RECKONING.data.sites[id]
    found.mark = UTILS.GetMarkID()
    trigger.action.markToCoalition(
        found.mark,
        string.format("%s\n%s by %s", self:name(id, found.level), found.level, found.who),
        { x = site.x, y = land.getHeight({ x = site.x, y = site.y }), z = site.y },
        side,
        true
    )
end

--- Shows a side a site that it now knows better.
-- @return true if it is news to them
function intel:show(side, id, level, who)
    local site = (RECKONING.data.sites or {})[id]
    if not self:has_fog() or not site or site.side == side then
        return false
    end
    self.found[side] = self.found[side] or {}
    local found = self.found[side][id]
    if found and LEVELS[found.level] >= LEVELS[level] then
        return false
    end
    found = found or { number = 0 }
    found.level, found.who, found.time = level, who, timer.getAbsTime()
    self.found[side][id] = found
    self:mark(id, side, found)
    if LEVELS[level] <= known_level(id, side) then
        -- They knew, and now know that it's still there.
        return false
    end
    self.news[side] = self.news[side] or {}
    table.insert(self.news[side], { id = id, who = who })
    return true
end

--- A side found an enemy site, or recognized it.
-- @param level "located", "identified" or "assessed"
-- @param source the name of an IntelSource, such as "PILOT"
-- @param who who saw it, for the radio call
-- @return true if the side didn't know as much before
function intel:report(side, id, level, source, who)
    local found = (self.found[side] or {})[id]
    if found and LEVELS[found.level] >= LEVELS[level] then
        return false
    end
    local site = (RECKONING.data.sites or {})[id]
    if not self:has_fog() or not site or site.side == side then
        return false
    end
    RECKONING.results:add_intel(side, id, level, source)
    return self:show(side, id, level, who)
end

--- Calls out what was found since the last time.
function intel:announce()
    for side, news in pairs(self.news) do
        local places, seen, who = {}, {}, news[1] and news[1].who
        for _, item in ipairs(news) do
            if not seen[item.id] then
                seen[item.id] = true
                places[#places + 1] = item.id
            end
        end
        local lines = {}
        for i = 1, math.min(#places, NAMES_PER_CALL) do
            local level = self.found[side][places[i]].level
            lines[i] = self:name(places[i], level) .. ", " .. self:where(places[i], side)
        end
        if #places > NAMES_PER_CALL then
            lines[#lines + 1] = string.format("and %d more", #places - NAMES_PER_CALL)
        end
        if #lines > 0 then
            RECKONING.radio:say({
                side = side,
                from = "Intelligence",
                text = string.format("New contact from %s: %s.", who, table.concat(lines, "; ")),
            })
        end
    end
    self.news = {}
end

--- What a side found in this mission, newest first.
function intel:picture(side)
    local ids = {}
    for id in pairs(self.found[side] or {}) do
        ids[#ids + 1] = id
    end
    if #ids == 0 then
        return "Nothing was found yet in this mission."
    end
    local found = self.found[side]
    table.sort(ids, function(a, b)
        if found[a].time ~= found[b].time then
            return found[a].time > found[b].time
        end
        return a < b
    end)
    local lines = { string.format("Found in this mission: %d", #ids) }
    for i = 1, math.min(#ids, LINES_IN_PICTURE) do
        local id = ids[i]
        lines[#lines + 1] = string.format(
            "%s: %s, %s", self:name(id, found[id].level), found[id].level, self:where(id, side)
        )
    end
    return table.concat(lines, "\n")
end

--- Works out how well something was seen, from who saw it.
function intel:quality(unit_name)
    local unit = unit_name and Unit.getByName(unit_name)
    local group = unit and unit:getGroup()
    local flight = group and (RECKONING.data.flights or {})[group:getName()] or {}
    if flight.drone then
        return "identified", "DRONE", "a drone"
    elseif flight.task == "AEW&C" then
        return "located", "RADAR", "AWACS"
    elseif SCOUTING_TASKS[flight.task] then
        return "identified", "PILOT", "a reconnaissance flight"
    end
    return "located", "PILOT", "a pilot"
end

local function is_scout(group_name)
    local flight = (RECKONING.data.flights or {})[group_name] or {}
    return flight.drone == true or SCOUTING_TASKS[flight.task] == true
end

--- Creates MOOSE's INTEL for one side's scouts, or for all of its other aircraft.
-- INTEL only tells who saw something first. Apart, a scout still gets to recognize what
-- somebody else saw before.
function intel:watch(module, side, scouts)
    local name = side == coalition.side.BLUE and "blue" or "red"
    local aircraft = SET_GROUP:New()
        :FilterCoalitions(name)
        :FilterCategories({ "plane", "helicopter" })
        :FilterActive(true)
        :FilterFunction(function(group)
            return is_scout(group:GetName()) == scouts
        end)
        :FilterStart()
    local watcher = INTEL:New(aircraft, side, "Reckoning " .. name .. (scouts and " scouts" or ""))
    -- Eyes, cameras and radar. A warning receiver doesn't show where something is.
    watcher:SetDetectionTypes(true, true, true, false, false, false)
    watcher:SetFilterCategory({ Unit.Category.GROUND_UNIT, Unit.Category.SHIP })
    watcher:SetClusterAnalysis(false)
    watcher:SetStatusInterval(LOOK_INTERVAL)
    -- A few aircraft at a time, so that the mission never stands still for long.
    watcher:SetDetectionBatching(3, 1)
    function watcher:OnAfterNewContact(_, _, _, contact)
        module:run(function()
            local id = contact and intel.by_group[contact.groupname]
            if id then
                intel:report(side, id, intel:quality(contact.recce))
            end
        end)
    end
    watcher:Start()
    return watcher
end

RECKONING.module({
    name = "intel",
    enabled = function()
        return intel:has_fog()
    end,
    start = function(self)
        self.watchers = {}
        for _, side in ipairs({ coalition.side.BLUE, coalition.side.RED }) do
            if RECKONING.option("liveIntel", true) then
                table.insert(self.watchers, intel:watch(self, side, true))
                table.insert(self.watchers, intel:watch(self, side, false))
            end
            RECKONING.menus:command(self, side, "Intelligence", "What was found", function()
                trigger.action.outTextForCoalition(side, intel:picture(side), 30)
            end)
        end
        self:every(NEWS_INTERVAL, function()
            intel:announce()
        end)
    end,
    stop = function(self)
        for _, watcher in ipairs(self.watchers or {}) do
            watcher:Stop()
        end
    end,
})
