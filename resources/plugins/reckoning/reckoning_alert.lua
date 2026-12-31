-- Fighters on alert, for both sides.
--
-- The campaign arms some of the idle aircraft of each airfield and leaves them parked
-- with their engines off (RECKONING.data.alert). When a side's radars see a raid close
-- to one of these airfields, a pair of them starts. They are the campaign's own
-- aircraft, so nothing is spawned and none is replaced during the mission.
--
-- Blue's pairs are flown by MOOSE's FLIGHTGROUP with an intercept AUFTRAG for the groups
-- that were seen. Red's are handed to reckoning_redgci.lua once they are in the air.
--
-- RECKONING.airpicture:get(side) is what the radars of a side see. It is MOOSE's INTEL
-- with the exact radars that the campaign lists.

RECKONING.airpicture = { sides = {} }
RECKONING.alert = { ready = {}, sorties = {} }

local airpicture = RECKONING.airpicture
local alert = RECKONING.alert

local LOOK_INTERVAL = 30
-- How close a raid must come to an airfield, in meters.
local SCRAMBLE_RANGE = 110000
-- A raid that defeated a pair doesn't get the next one at once.
local WAVE_INTERVAL = 600
-- Until then a pair waits for its second aircraft.
local JOIN_TIME = 600
local AIRBORNE_HEIGHT = 100
local SIDES = { [1] = "red", [2] = "blue" }

-- What the radars see -------------------------------------------------------------------

function airpicture:sources(side)
    local names = {}
    local network = (RECKONING.data.air_defence or {})[side] or {}
    for _, radar in ipairs(network.radars or {}) do
        names[radar.group] = true
    end
    for _, site in ipairs(network.sites or {}) do
        if site.early_warning then
            names[site.group] = true
        end
    end
    for _, awacs in ipairs(RECKONING.data.awacs or {}) do
        if awacs.side == side then
            names[awacs.group] = true
        end
    end
    return names
end

--- Returns the running INTEL of a side.
function airpicture:get(side)
    if not self.sides[side] then
        local names = self:sources(side)
        local radars = SET_GROUP:New()
            :FilterCoalitions(SIDES[side])
            :FilterFunction(function(group)
                return names[group:GetName()] ~= nil
            end)
            :FilterOnce()
        local intel = INTEL:New(radars, SIDES[side], "Reckoning air picture " .. SIDES[side])
        intel:SetFilterCategory({ Unit.Category.AIRPLANE })
        intel:SetClusterAnalysis(true)
        intel:SetStatusInterval(LOOK_INTERVAL)
        intel:Start()
        self.sides[side] = intel
    end
    return self.sides[side]
end

--- The raids that a side sees: list of place, size (aircraft) and groups (by name).
function airpicture:raids(side)
    local raids = {}
    for _, cluster in pairs(self:get(side):GetClusterTable() or {}) do
        local raid = { size = 0, groups = {}, place = cluster.coordinate }
        for _, contact in pairs(cluster.Contacts or {}) do
            local group = Group.getByName(contact.groupname)
            local unit = group and group:isExist() and group:getUnit(1)
            if unit and unit:inAir() then
                raid.size = raid.size + group:getSize()
                raid.groups[contact.groupname] = true
            end
        end
        if raid.size > 0 then
            raids[#raids + 1] = raid
        end
    end
    return raids
end

-- The aircraft on alert ----------------------------------------------------------------

local function unit_of(name)
    local group = Group.getByName(name)
    local unit = group and group:isExist() and group:getUnit(1)
    return unit and unit:isExist() and unit or nil
end

local function is_airborne(name)
    local unit = unit_of(name)
    if not unit or not unit:inAir() then
        return false
    end
    local place = unit:getPoint()
    return place.y - land.getHeight({ x = place.x, y = place.z }) > AIRBORNE_HEIGHT
end

function alert:has_players(side)
    return #(coalition.getPlayers(side) or {}) > 0
end

--- Takes the best placed pair from the aircraft that are still parked.
function alert:take_pair(side, raid)
    local best, best_distance
    for _, jet in ipairs(self.ready[side]) do
        local base = RECKONING.data.bases[jet.base]
        local distance = math.sqrt((base.x - raid.place.x) ^ 2 + (base.y - raid.place.z) ^ 2)
        if distance <= SCRAMBLE_RANGE and (not best or distance < best_distance) then
            best, best_distance = jet, distance
        end
    end
    if not best then
        return nil
    end
    local pair, others = {}, {}
    for _, jet in ipairs(self.ready[side]) do
        if #pair < 2 and jet.pool == best.pool then
            pair[#pair + 1] = jet
        else
            others[#others + 1] = jet
        end
    end
    self.ready[side] = others
    -- Another module may have used up the squadron's reserve. These aircraft are in the
    -- mission file, so the campaign counts their loss by itself and the draw stays open.
    if not RECKONING.reserves:draw(best.pool, #pair, "alert") then
        return self:take_pair(side, raid)
    end
    return pair
end

--- Whether anything that a sortie was sent against is in the raid.
local function is_against(sortie, raid)
    for name in pairs(sortie.targets) do
        if raid.groups[name] then
            return true
        end
    end
    return false
end

function alert:count_jets(sortie)
    local count = 0
    for _, jet in ipairs(sortie.jets) do
        if unit_of(jet.group) and not sortie.finished then
            count = count + 1
        end
    end
    return count
end

--- Sends pairs until there is one for every two aircraft of a raid.
function alert:answer(side, raid)
    local pairs_sent = 0
    for _, sortie in ipairs(self.sorties[side]) do
        if
            is_against(sortie, raid)
            and (self:count_jets(sortie) > 0 or timer.getTime() - sortie.time < WAVE_INTERVAL)
        then
            pairs_sent = pairs_sent + 1
        end
    end
    while pairs_sent < math.ceil(raid.size / 2) do
        local jets = self:take_pair(side, raid)
        if not jets then
            return
        end
        self:scramble(side, jets, raid)
        pairs_sent = pairs_sent + 1
    end
end

function alert:scramble(side, jets, raid)
    local sortie = { side = side, jets = jets, targets = raid.groups, time = timer.getTime() }
    table.insert(self.sorties[side], sortie)
    local base = RECKONING.data.bases[jets[1].base]
    RECKONING.log:info(
        "%d x %s scramble from %s against %d aircraft",
        #jets,
        jets[1].type,
        base.name,
        raid.size
    )
    if side == coalition.side.BLUE then
        self:start_blue(sortie)
    else
        for _, jet in ipairs(jets) do
            GROUP:FindByName(jet.group):StartUncontrolled()
        end
    end
    if self:has_players(side) then
        local dx, dy = raid.place.x - base.x, raid.place.z - base.y
        local bearing = math.floor(math.deg(math.atan2(dy, dx)) % 360 + 0.5)
        RECKONING.radio:say({
            side = side,
            from = "Air defence command",
            text = string.format(
                "Raid, %d aircraft, bearing %03d from %s, %d miles. Alert fighters are scrambling.",
                raid.size,
                bearing,
                base.name,
                math.floor(math.sqrt(dx * dx + dy * dy) / 1852 + 0.5)
            ),
            priority = 70,
        })
    end
end

function alert:start_blue(sortie)
    local targets = SET_GROUP:New()
    for name in pairs(sortie.targets) do
        targets:AddGroup(GROUP:FindByName(name), true)
    end
    for _, jet in ipairs(sortie.jets) do
        local flight = FLIGHTGROUP:New(GROUP:FindByName(jet.group))
        -- MOOSE would replace the aircraft with a new one after it has landed.
        flight.onafterArrived = function() end
        local base = RECKONING.data.bases[jet.base]
        local home = base.airbase and AIRBASE:FindByName(base.airbase)
        if home then
            flight:SetHomebase(home)
            flight:SetDestinationbase(home)
        end
        -- This starts the engines.
        flight:AddMission(AUFTRAG:NewINTERCEPT(targets))
        jet.flight = flight
    end
end

--- Hands Red's aircraft over once both are in the air, or one if the other is late.
function alert:hand_over()
    for _, sortie in ipairs(self.sorties[coalition.side.RED]) do
        if not sortie.handed_over then
            local airborne, expected = {}, 0
            for _, jet in ipairs(sortie.jets) do
                if is_airborne(jet.group) then
                    airborne[#airborne + 1] = jet
                elseif unit_of(jet.group) then
                    expected = expected + 1
                end
            end
            local late = timer.getTime() - sortie.time > JOIN_TIME
            if #airborne > 0 and (expected == 0 or late) then
                sortie.handed_over = true
                for _, jet in ipairs(airborne) do
                    RECKONING.redgci:take(jet)
                end
            end
        end
    end
end

function alert:look(side)
    if side == coalition.side.RED and not RECKONING.redgci.dispatcher then
        return
    end
    for _, raid in ipairs(airpicture:raids(side)) do
        self:answer(side, raid)
    end
    if side == coalition.side.RED then
        self:hand_over()
    end
end

RECKONING.module({
    name = "alert",
    enabled = function()
        return #(RECKONING.data.alert or {}) > 0
    end,
    start = function(self)
        for side = 1, 2 do
            alert.ready[side] = {}
            alert.sorties[side] = {}
        end
        for _, jet in ipairs(RECKONING.data.alert) do
            if unit_of(jet.group) and RECKONING.claims:claim(jet.group, "alert") then
                table.insert(alert.ready[jet.side], jet)
            end
        end
        for side = 1, 2 do
            if #alert.ready[side] > 0 then
                airpicture:get(side)
                self:every(LOOK_INTERVAL, function()
                    alert:look(side)
                end)
            end
        end
    end,
})
