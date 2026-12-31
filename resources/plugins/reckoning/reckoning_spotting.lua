-- Players report what they see.
--
-- Everybody has "Report what I see" in the F10 menu. Crews of scout helicopters also
-- get MOOSE's PLAYERRECCE, which looks through their sight and calls, marks and lases
-- targets. What it finds is reported by itself.

RECKONING.spotting = { menus = {} }

local spotting = RECKONING.spotting

local MENU_INTERVAL = 10
-- In meters: about 5 and 3 nautical miles.
local SEEN_RANGE, RECOGNIZED_RANGE = 9260, 5556
local EYE_LEVEL = 5
local TITLE = "Report what I see"

--- The enemy sites that can be seen from a unit, with how well.
function spotting:in_sight(side, unit)
    local at, seen = unit:getPoint(), {}
    for id, site in pairs(RECKONING.data.sites or {}) do
        local distance = math.sqrt((site.x - at.x) ^ 2 + (site.y - at.z) ^ 2)
        if site.side ~= side and site.side ~= 0 and distance <= SEEN_RANGE then
            local ground = land.getHeight({ x = site.x, y = site.y })
            if land.isVisible(at, { x = site.x, y = ground + EYE_LEVEL, z = site.y }) then
                local level = distance <= RECOGNIZED_RANGE and "identified" or "located"
                seen[#seen + 1] = { id = id, level = level, distance = distance }
            end
        end
    end
    table.sort(seen, function(a, b)
        return a.distance < b.distance
    end)
    return seen
end

function spotting:report(group_name)
    local group = Group.getByName(group_name)
    if not group or not group:isExist() then
        return
    end
    local side, lines, listed = group:getCoalition(), {}, {}
    for _, unit in ipairs(group:getUnits()) do
        local player = unit:getPlayerName()
        for _, item in ipairs(player and self:in_sight(side, unit) or {}) do
            RECKONING.intel:report(side, item.id, item.level, "PILOT", player)
            if not listed[item.id] then
                listed[item.id] = true
                lines[#lines + 1] = string.format(
                    "%s, %.0f NM",
                    RECKONING.intel:name(item.id, item.level),
                    item.distance / 1852
                )
            end
        end
    end
    local text = #lines == 0 and "Nothing of interest in sight."
        or "Reported:\n" .. table.concat(lines, "\n")
    trigger.action.outTextForGroup(group:getID(), text, 15)
end

--- Gives every group with a player the menu entry.
function spotting:add_menus(module)
    for _, side in ipairs({ coalition.side.BLUE, coalition.side.RED }) do
        for _, unit in ipairs(coalition.getPlayers(side)) do
            local dcs_group = unit:getGroup()
            local name = dcs_group and dcs_group:getName()
            local group = name and not self.menus[name] and GROUP:FindByName(name)
            if group then
                self.menus[name] = MENU_GROUP_COMMAND:New(group, TITLE, nil, function()
                    module:run(self.report, self, name)
                end)
            end
        end
    end
end

--- Creates MOOSE's PLAYERRECCE for one side's scout helicopters.
function spotting:watch(module, side)
    local types = {}
    for type_name in pairs(PLAYERRECCE.MaxViewDistance) do
        types[#types + 1] = type_name
    end
    local crews = SET_CLIENT:New()
        :FilterCoalitions(side == coalition.side.BLUE and "blue" or "red")
        :FilterTypes(types)
        :FilterStart()
    local scouts = PLAYERRECCE:New("Scout", side, crews)
    function scouts:OnAfterTargetDetected(_, _, _, targets_by_clock, _, player)
        module:run(function()
            for _, targets in pairs(targets_by_clock or {}) do
                for _, target in pairs(targets) do
                    local group = target:GetGroup()
                    local id = group and RECKONING.intel.by_group[group:GetName()]
                    if id then
                        RECKONING.intel:report(side, id, "identified", "PILOT", player)
                    end
                end
            end
        end)
    end
    return scouts
end

RECKONING.module({
    name = "spotting",
    enabled = function()
        return RECKONING.intel:has_fog() and RECKONING.option("pilotReports", true)
    end,
    start = function(self)
        self.scouts = {}
        for _, side in ipairs({ coalition.side.BLUE, coalition.side.RED }) do
            table.insert(self.scouts, spotting:watch(self, side))
        end
        self:every(MENU_INTERVAL, function()
            spotting:add_menus(self)
        end, 1)
        self:on(world.event.S_EVENT_BIRTH, function(event)
            -- A new aircraft in the same slot may have lost its menu.
            local unit = event.initiator
            if unit and unit.getPlayerName and unit:getPlayerName() and unit:getGroup() then
                local name = unit:getGroup():getName()
                if spotting.menus[name] then
                    spotting.menus[name]:Remove()
                    spotting.menus[name] = nil
                end
            end
        end)
    end,
    stop = function(self)
        for _, scouts in ipairs(self.scouts or {}) do
            scouts:Stop()
        end
        for _, menu in pairs(spotting.menus) do
            menu:Remove()
        end
        spotting.menus = {}
    end,
})
