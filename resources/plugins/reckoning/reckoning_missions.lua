-- What the newer mission types need while they are flown.
--
-- Medevac, special forces and runway repair flights are watched, so that the campaign
-- knows whether they did it. Players get help with their task: where it is, smoke at
-- landing zones, killboxes on the F10 map, and a scramble call when a raid comes close.
-- Forward air controllers mark what they see, listening aircraft report radars, and
-- warships fire at a mark on the F10 map.
--
-- RECKONING.data.flights[group].mission, for the flights this is about:
--     id, x, y (of the landing zone or the middle of the station), name, radius (m)

RECKONING.missions = { progress = {}, marks = {}, menus = {}, scrambled = {}, heard = {}, areas = {} }

local missions = RECKONING.missions

local TITLE = "My mission"
local WATCH_INTERVAL = 5
local LOOK_INTERVAL = 60
local LISTEN_INTERVAL = 30
-- How long an aircraft stays on the ground to load or unload, in seconds.
local TIME_ON_GROUND = 30
-- Slower than this, in m/s, counts as standing.
local STANDING_SPEED = 2
-- Below this height, in meters, a transport can drop engineers with parachutes.
local AIRDROP_HEIGHT = 500
local SMOKE_RANGE, SMOKE_LASTS = 6000, 300
local HOME_RANGE = 4000
local FAC_RANGE = 12000
-- What stands closer together than this is one target.
local CLUSTER_RANGE = 1500
local ELINT_RANGE = 148000
-- So many times must a radar be heard to know where it is.
local TIMES_HEARD = 3
local SCRAMBLE_RANGE = 110000
local SCRAMBLE_AGAIN = 600
local GUN_RANGE = 20000
local GUN_ROUNDS, GUN_PAUSE = 20, 300

local LANDS = { Medevac = true, ["Special Forces"] = true, ["Runway Repair"] = true }
local HUNTS = { Killbox = true, ["Scud Hunt"] = true }

local function flights()
    return RECKONING.data.flights or {}
end

local function height_of(at)
    return at.y - land.getHeight({ x = at.x, y = at.z })
end

local function apart(at, x, y)
    return math.sqrt((at.x - x) ^ 2 + (at.z - y) ^ 2)
end

local function speed_of(unit)
    local v = unit:getVelocity()
    return math.sqrt(v.x ^ 2 + v.y ^ 2 + v.z ^ 2)
end

local function units_of(group_name)
    local group, units = Group.getByName(group_name), {}
    for _, unit in ipairs(group and group:isExist() and group:getUnits() or {}) do
        if unit:isExist() and unit:isActive() then
            units[#units + 1] = unit
        end
    end
    return units, group
end

local function player_in(group_name)
    for _, unit in ipairs(units_of(group_name)) do
        if unit:getPlayerName() then
            return unit
        end
    end
end

local function tell(group_name, text)
    local _, group = units_of(group_name)
    if group and group:isExist() then
        trigger.action.outTextForGroup(group:getID(), text, 20)
    end
end

--- Magnetic bearing and nautical miles between two places.
local function direction(at, x, y)
    local bearing = math.deg(math.atan2(y - at.z, x - at.x)) - UTILS.GetMagneticDeclination()
    return math.floor(bearing + 0.5) % 360, apart(at, x, y) / 1852
end

-- Landing missions ---------------------------------------------------------------------

function missions:is_at_home(unit)
    local at = unit:getPoint()
    for _, base in pairs(RECKONING.data.bases or {}) do
        if base.side == unit:getCoalition() then
            local ship = base.ship and Group.getByName(base.ship)
            local deck = ship and ship:isExist() and ship:getUnit(1)
            local x, y = base.x, base.y
            if deck then
                x, y = deck:getPoint().x, deck:getPoint().z
            end
            if apart(at, x, y) < HOME_RANGE then
                return true
            end
        end
    end
    return false
end

function missions:succeed(flight, progress, text)
    progress.done = true
    RECKONING.results:set_task(flight.mission.id, "success")
    RECKONING.radio:say({ side = flight.side, from = "Command", text = text })
end

--- Shows players where to land. Real landing zones are marked for them too.
function missions:smoke(flight, progress, unit)
    local mission, now = flight.mission, timer.getTime()
    if
        not unit:getPlayerName()
        or flight.task == "Runway Repair"
        or apart(unit:getPoint(), mission.x, mission.y) > SMOKE_RANGE
        or (progress.smoked and now - progress.smoked < SMOKE_LASTS)
    then
        return
    end
    progress.smoked = now
    local ground = land.getHeight({ x = mission.x, y = mission.y })
    trigger.action.smoke(
        { x = mission.x, y = ground, z = mission.y },
        trigger.smokeColor.Green
    )
    tell(unit:getGroup():getName(), "Green smoke marks the landing zone.")
end

function missions:arrived(flight, progress, group_name, unit)
    if flight.task == "Medevac" then
        progress.aboard = unit:getName()
        if unit:getPlayerName() then
            tell(group_name, "The wounded are aboard. Take them to any of our bases.")
        else
            -- An AI flight that is still on its way when the mission ends gets home.
            RECKONING.results:set_task(flight.mission.id, "success")
        end
    elseif flight.task == "Special Forces" then
        self:succeed(flight, progress, "The team is on the ground near " .. flight.mission.name .. ".")
    else
        self:succeed(flight, progress, "The engineers are at " .. flight.mission.name .. ".")
    end
end

function missions:bring_home(flight, progress)
    local unit = Unit.getByName(progress.aboard)
    if not unit or not unit:isExist() then
        progress.aboard, progress.since = nil, nil
        RECKONING.results:set_task(flight.mission.id, "failed")
    elseif not unit:inAir() and speed_of(unit) < STANDING_SPEED and self:is_at_home(unit) then
        self:succeed(flight, progress, "The wounded are in good hands.")
    end
end

function missions:watch_landing(group_name, flight)
    local progress = self.progress[group_name] or {}
    self.progress[group_name] = progress
    if progress.done then
        return
    end
    if progress.aboard then
        self:bring_home(flight, progress)
        return
    end
    local mission, now, waiting = flight.mission, timer.getTime(), nil
    for _, unit in ipairs(units_of(group_name)) do
        local at = unit:getPoint()
        self:smoke(flight, progress, unit)
        if apart(at, mission.x, mission.y) <= mission.radius then
            if not unit:inAir() and speed_of(unit) < STANDING_SPEED then
                waiting = waiting or unit
            elseif
                flight.task == "Runway Repair"
                and not flight.helicopter
                and unit:inAir()
                and not unit:getPlayerName()
                and height_of(at) < AIRDROP_HEIGHT
            then
                self:arrived(flight, progress, group_name, unit)
                return
            end
        end
    end
    if not waiting then
        progress.since = nil
    elseif not progress.since then
        progress.since = now
        if waiting:getPlayerName() then
            local wait = string.format("Stay on the ground for %d seconds.", TIME_ON_GROUND)
            tell(group_name, wait)
        end
    elseif now - progress.since >= TIME_ON_GROUND then
        self:arrived(flight, progress, group_name, waiting)
    end
end

--- For players in aeroplanes, who press the button themselves.
function missions:drop(group_name)
    local flight, unit = flights()[group_name], player_in(group_name)
    local progress = self.progress[group_name] or {}
    self.progress[group_name] = progress
    if not unit or progress.done then
        return
    end
    local at, mission = unit:getPoint(), flight.mission
    if apart(at, mission.x, mission.y) > mission.radius then
        tell(group_name, "Too far away. Drop the engineers over " .. mission.name .. ".")
    elseif height_of(at) > AIRDROP_HEIGHT then
        tell(group_name, string.format("Too high. Go below %d ft.", AIRDROP_HEIGHT / 0.3048))
    else
        self:arrived(flight, progress, group_name, unit)
    end
end

-- Forward air controllers ----------------------------------------------------------------

--- The nearest enemy vehicles that can be seen from an aircraft: the closest one and how
--- many stand around it.
function missions:nearest_target(unit)
    local at, side = unit:getPoint(), unit:getCoalition()
    local enemy = side == coalition.side.BLUE and coalition.side.RED or coalition.side.BLUE
    local seen, best, best_distance = {}, nil, FAC_RANGE
    for _, group in ipairs(coalition.getGroups(enemy, Group.Category.GROUND) or {}) do
        for _, target in ipairs(group:getUnits() or {}) do
            local there = target:isExist() and target:isActive() and target:getPoint()
            local distance = there and apart(at, there.x, there.z)
            if distance and distance < FAC_RANGE then
                local eyes = { x = there.x, y = there.y + 2, z = there.z }
                if land.isVisible(at, eyes) then
                    seen[#seen + 1] = there
                    if distance < best_distance then
                        best, best_distance = target, distance
                    end
                end
            end
        end
    end
    local count = 0
    local place = best and best:getPoint()
    for _, there in ipairs(seen) do
        if apart(there, place.x, place.z) < CLUSTER_RANGE then
            count = count + 1
        end
    end
    return best, count
end

--- Marks a target on the map of the controller's side and calls it out.
function missions:mark_target(group_name, unit)
    local target, count = self:nearest_target(unit)
    if not target then
        return false
    end
    local at, side = target:getPoint(), unit:getCoalition()
    local previous = self.marks[group_name]
    if previous and apart(at, previous.x, previous.z) < CLUSTER_RANGE / 3 then
        return true
    end
    if previous then
        trigger.action.removeMark(previous.id)
    end
    local id = UTILS.GetMarkID()
    self.marks[group_name] = { id = id, x = at.x, z = at.z }
    local grid = COORDINATE:NewFromVec3(at):ToStringMGRS()
    local text = string.format("%d enemy vehicles, %s", count, target:getTypeName())
    trigger.action.markToCoalition(id, "FAC(A): " .. text .. "\n" .. grid, at, side, true)
    RECKONING.radio:say({
        side = side,
        from = "FAC",
        frequency = flights()[group_name].package_frequency,
        text = text .. ". Position is on your map.",
    })
    return true
end

function missions:look_for_targets()
    for name, flight in pairs(flights()) do
        -- Players decide themselves what they mark.
        if flight.task == "FAC(A)" and not player_in(name) then
            for _, unit in ipairs(units_of(name)) do
                if unit:inAir() and self:mark_target(name, unit) then
                    break
                end
            end
        end
    end
end

function missions:mark_for_player(group_name)
    local unit = player_in(group_name)
    if unit and not self:mark_target(group_name, unit) then
        tell(group_name, "No enemy vehicles in sight.")
    end
end

function missions:smoke_for_player(group_name)
    local unit = player_in(group_name)
    local target = unit and self:nearest_target(unit)
    if target then
        trigger.action.smoke(target:getPoint(), trigger.smokeColor.Red)
        tell(group_name, "Red smoke on the nearest target.")
    elseif unit then
        tell(group_name, "No enemy vehicles in sight.")
    end
end

-- Listening ------------------------------------------------------------------------------

local function is_radiating(group_name)
    for _, unit in ipairs(units_of(group_name)) do
        if unit:getRadar() then
            return true
        end
    end
    return false
end

--- Reports the radars that were switched on often enough while somebody listened.
function missions:listen()
    local radiating = {}
    for name, flight in pairs(flights()) do
        local listener = flight.task == "ELINT" and units_of(name)[1]
        if listener and listener:inAir() then
            local at = listener:getPoint()
            for id, site in pairs(RECKONING.data.sites or {}) do
                if
                    site.side ~= flight.side
                    and site.side ~= 0
                    and apart(at, site.x, site.y) < ELINT_RANGE
                then
                    if radiating[id] == nil then
                        radiating[id] = false
                        for _, group in ipairs(site.groups or {}) do
                            radiating[id] = radiating[id] or is_radiating(group)
                        end
                    end
                    if radiating[id] then
                        local key = name .. id
                        self.heard[key] = (self.heard[key] or 0) + 1
                        if self.heard[key] == TIMES_HEARD then
                            RECKONING.intel:report(
                                flight.side, id, "located", "ELINT", "a listening aircraft"
                            )
                        end
                    end
                end
            end
        end
    end
end

-- Interception ---------------------------------------------------------------------------

function missions:nearest_raid(side, x, y)
    local best, best_distance
    for _, raid in ipairs(RECKONING.airpicture:raids(side)) do
        local distance = math.sqrt((raid.place.x - x) ^ 2 + (raid.place.z - y) ^ 2)
        if not best or distance < best_distance then
            best, best_distance = raid, distance
        end
    end
    return best, best_distance
end

local function describe(raid, unit)
    local bearing, miles = direction(unit:getPoint(), raid.place.x, raid.place.z)
    return string.format("%d aircraft, bearing %03d, %d miles", raid.size, bearing, miles)
end

--- Calls out raids to players who wait for one, on the ground or in the air.
function missions:scramble()
    for name, flight in pairs(flights()) do
        local unit = flight.task == "Intercept" and flight.mission and player_in(name)
        if unit then
            local last = self.scrambled[name]
            local raid, distance =
                self:nearest_raid(flight.side, flight.mission.x, flight.mission.y)
            if
                raid
                and distance < SCRAMBLE_RANGE
                and (not last or timer.getTime() - last > SCRAMBLE_AGAIN)
            then
                self.scrambled[name] = timer.getTime()
                local order = unit:inAir() and "Intercept" or "Scramble, scramble"
                tell(name, order .. ". " .. describe(raid, unit) .. ".")
                RECKONING.radio:say({
                    side = flight.side,
                    from = "Control",
                    text = order .. ". " .. describe(raid, unit) .. ".",
                    priority = 80,
                    voice_only = true,
                })
            end
        end
    end
end

function missions:picture(group_name)
    local unit, flight = player_in(group_name), flights()[group_name]
    if unit then
        local at = unit:getPoint()
        local raid = self:nearest_raid(flight.side, at.x, at.z)
        tell(group_name, raid and "Nearest raid: " .. describe(raid, unit) .. "." or "Nothing on our radars.")
    end
end

-- The map and the menus ------------------------------------------------------------------

function missions:draw_areas()
    local drawn = {}
    for _, flight in pairs(flights()) do
        local mission = flight.mission
        if mission and HUNTS[flight.task] then
            local key = string.format("%d %d %d", flight.side, mission.x, mission.y)
            if not drawn[key] then
                drawn[key] = true
                local id = UTILS.GetMarkID()
                self.areas[#self.areas + 1] = id
                trigger.action.circleToAll(
                    flight.side,
                    id,
                    { x = mission.x, y = 0, z = mission.y },
                    mission.radius,
                    { 1, 0.6, 0, 1 },
                    { 1, 0.6, 0, 0.08 },
                    2,
                    true,
                    flight.task .. " " .. mission.name
                )
            end
        end
    end
end

function missions:where(group_name)
    local unit, flight = player_in(group_name), flights()[group_name]
    if not unit then
        return
    end
    local mission = flight.mission
    local bearing, miles = direction(unit:getPoint(), mission.x, mission.y)
    local ground = land.getHeight({ x = mission.x, y = mission.y })
    local place = COORDINATE:New(mission.x, ground, mission.y)
    tell(
        group_name,
        string.format(
            "%s, %s: bearing %03d, %.1f miles, elevation %d ft\n%s\n%s",
            flight.task,
            mission.name,
            bearing,
            miles,
            ground / 0.3048,
            place:ToStringMGRS(),
            place:ToStringLLDMS()
        )
    )
end

function missions:add_menu(module, group_name, flight)
    local group = GROUP:FindByName(group_name)
    if not group then
        return
    end
    local root = MENU_GROUP:New(group, TITLE)
    local function command(text, f)
        MENU_GROUP_COMMAND:New(group, text, root, function()
            module:run(f, self, group_name)
        end)
    end
    command("Where do I have to go?", self.where)
    if flight.task == "FAC(A)" then
        command("Mark the nearest target on the map", self.mark_for_player)
        command("Smoke the nearest target", self.smoke_for_player)
    elseif flight.task == "Intercept" then
        command("Where is the nearest raid?", self.picture)
    elseif flight.task == "Runway Repair" and not flight.helicopter then
        command("Drop the engineers", self.drop)
    end
    self.menus[group_name] = root
end

function missions:check_menus(module)
    for name, flight in pairs(flights()) do
        if flight.mission and not self.menus[name] and player_in(name) then
            self:add_menu(module, name, flight)
        end
    end
end

-- Naval gunfire --------------------------------------------------------------------------

local function has_guns(unit)
    for _, item in ipairs(unit:getAmmo() or {}) do
        local description = item.desc or {}
        if description.category == Weapon.Category.SHELL and (item.count or 0) >= GUN_ROUNDS then
            return true
        end
    end
    return false
end

--- The newest mark on the map that a player of a side made.
local function newest_mark(side)
    local newest
    for _, mark in ipairs(world.getMarkPanels() or {}) do
        if mark.initiator and mark.coalition == side and (not newest or mark.idx > newest.idx) then
            newest = mark
        end
    end
    return newest
end

function missions:fire_at_mark(side)
    local function answer(text)
        RECKONING.radio:say({ side = side, from = "Navy", text = text })
    end
    local mark = newest_mark(side)
    if not mark then
        answer("Put a mark on the F10 map first.")
        return
    end
    local now = timer.getTime()
    if self.fired and self.fired[side] and now - self.fired[side] < GUN_PAUSE then
        answer("The guns are not ready yet.")
        return
    end
    local best, best_distance = nil, GUN_RANGE
    for _, group in ipairs(coalition.getGroups(side, Group.Category.SHIP) or {}) do
        for _, unit in ipairs(group:getUnits() or {}) do
            local distance = apart(unit:getPoint(), mark.pos.x, mark.pos.z)
            if unit:isActive() and distance < best_distance and has_guns(unit) then
                best, best_distance = group, distance
            end
        end
    end
    if not best then
        answer(string.format("No warship is within %d miles of your mark.", GUN_RANGE / 1852))
        return
    end
    self.fired = self.fired or {}
    self.fired[side] = now
    best:getController():pushTask({
        id = "FireAtPoint",
        params = {
            point = { x = mark.pos.x, y = mark.pos.z },
            radius = 100,
            expendQty = GUN_ROUNDS,
            expendQtyEnabled = true,
        },
    })
    answer("Firing at your mark.")
end

RECKONING.module({
    name = "missions",
    enabled = function()
        return RECKONING.option("missionHelp", true)
    end,
    start = function(self)
        self:every(WATCH_INTERVAL, function()
            for name, flight in pairs(flights()) do
                if flight.mission and LANDS[flight.task] then
                    missions:watch_landing(name, flight)
                end
            end
        end, 1)
        self:every(LOOK_INTERVAL, function()
            missions:look_for_targets()
        end)
        self:every(LISTEN_INTERVAL, function()
            missions:listen()
            missions:scramble()
        end)
        self:every(10, function()
            missions:check_menus(self)
        end, 1)
        missions:draw_areas()
        for _, side in ipairs({ coalition.side.BLUE, coalition.side.RED }) do
            local armed = false
            for _, group in ipairs(coalition.getGroups(side, Group.Category.SHIP) or {}) do
                for _, unit in ipairs(group:getUnits() or {}) do
                    armed = armed or has_guns(unit)
                end
            end
            if armed then
                RECKONING.menus:command(
                    self, side, "Naval gunfire", "Fire at the newest mark on the map",
                    missions.fire_at_mark, missions, side
                )
            end
        end
        self:on(world.event.S_EVENT_BIRTH, function(event)
            -- A new aircraft in the same slot may have lost its menu.
            local unit = event.initiator
            local group = unit and unit.getPlayerName and unit:getPlayerName() and unit:getGroup()
            local name = group and group:getName()
            if name and missions.menus[name] then
                missions.menus[name]:Remove()
                missions.menus[name] = nil
            end
        end)
    end,
    stop = function()
        for _, menu in pairs(missions.menus) do
            menu:Remove()
        end
        missions.menus = {}
        for _, id in ipairs(missions.areas) do
            trigger.action.removeMark(id)
        end
        missions.areas = {}
    end,
})
