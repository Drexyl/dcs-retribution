-- Red's ground controlled interception, with MOOSE's REDGCIDISPATCHER.
--
-- The dispatcher sends fighters in pairs against what Red's radars see, and guides each
-- with a REDGCI2v2 or REDGCI: a course to fly with the radar off, when to switch it on,
-- and when to shoot. Players in Red fighters are guided by radio.
--
-- MOOSE's dispatcher creates its own fighters and replaces them. Here it gets the alert
-- fighters of the campaign (see reckoning_alert.lua) and players, and creates nothing.
-- MOOSE itself isn't changed, only the objects that are created here.

RECKONING.redgci = {}

local redgci = RECKONING.redgci

local RED = coalition.side.RED
-- MOOSE looks for players up to 50 km from these zones, and sends those that are inside.
local ZONE_RADIUS_METERS = 50000
-- Raids that are farther than this from all of Red's airfields are left alone. It is more
-- than the range for scrambles, so that a raid on the edge doesn't come and go.
local GUIDE_RANGE = 150000
-- A fighter that nothing was found for goes home.
local IDLE_TIME = 600
local AIR_TO_AIR = {
    BARCAP = true,
    TARCAP = true,
    Escort = true,
    Intercept = true,
    ["Fighter sweep"] = true,
}

local function is_flying(name)
    local group = Group.getByName(name)
    local unit = group and group:isExist() and group:getUnit(1)
    return unit ~= nil and unit ~= false and unit:inAir()
end

local function base_name(name)
    local jet = redgci.jets[name]
    local base = jet and RECKONING.data.bases[jet.base]
    if base and base.airbase then
        return base.airbase
    end
    -- A player goes to the nearest one.
    local group = GROUP:FindByName(name)
    local place = group and group:GetCoordinate()
    local best, best_distance
    for _, candidate in ipairs(redgci.bases) do
        local distance = place
                and (place.x - candidate.x) ^ 2 + (place.z - candidate.y) ^ 2
            or 0
        if not best or distance < best_distance then
            best, best_distance = candidate, distance
        end
    end
    return best.airbase
end

--- Calls a function of the dispatcher as if a fighter's own airfield were its only one.
local function from_home(dispatcher, fighter, f, ...)
    local name, base = dispatcher.HomeBaseName, dispatcher.HomeBase
    dispatcher:SetHomeBase(base_name(fighter))
    f(dispatcher, ...)
    dispatcher.HomeBaseName, dispatcher.HomeBase = name, base
end

-- Takes the place of MOOSE's own voice and queue. Only players need to hear their
-- controller. All of it goes out on Red's command frequency.
local radio_queue = {
    NewTransmission = function(_, _, _, _, _, _, listeners, text)
        for _, group in pairs(listeners or {}) do
            if group:IsAlive() and group:GetPlayerName() then
                RECKONING.radio:say({ side = RED, from = "GCI", text = text, priority = 60 })
                return
            end
        end
    end,
}

local function use_our_radio(object)
    object._InitSRS = function(self)
        self._msrs = {}
        self._srs_queue = radio_queue
    end
end

--- Adapts the object that guides a pair or a single fighter, before it starts.
local function adapt_guidance(guidance)
    guidance.ReturnChannel = nil
    if guidance.ClassName ~= "REDGCI2v2" then
        use_our_radio(guidance)
        return
    end
    guidance._MakeGCI = function(self, ...)
        local single = REDGCI2v2._MakeGCI(self, ...)
        use_our_radio(single)
        return single
    end
end

--- The groups that a player leads in the air, by name, with the player's unit. MOOSE takes
--- a flight without a player in the lead for AI, and would steer it away from its plan.
local function led_by_players()
    local groups = {}
    for _, unit in pairs(coalition.getPlayers(RED) or {}) do
        local group = unit:getGroup()
        local flight = group and RECKONING.data.flights[group:getName()]
        local lead = group and group:getUnit(1)
        if
            unit:inAir()
            and flight
            and AIR_TO_AIR[flight.task]
            and lead
            and lead:getName() == unit:getName()
        then
            groups[group:getName()] = unit:getName()
        end
    end
    return groups
end

-- MOOSE asks this for the players that it may send.
local players = {
    ForEachClient = function(_, f)
        for _, name in pairs(led_by_players()) do
            -- MOOSE forgets an aircraft that is falling before DCS does.
            local client = UNIT:FindByName(name)
            if client then
                f(client)
            end
        end
    end,
}

--- Ends the guidance of one fighter. Its partner carries on.
local function release(dispatcher, entry)
    local engagement = dispatcher._engagements[entry.engagement]
    local guidance = engagement and engagement.gci2v2
    if guidance and guidance.ClassName == "REDGCI2v2" then
        if guidance._gci2 then
            -- It isn't allowed to shoot past its leader, wherever the leader is parked now.
            guidance._gci2._wf_gate = nil
        end
        guidance = engagement.f1Name == entry.groupName and guidance._gci1 or guidance._gci2
    end
    if guidance and not guidance:Is("Stopped") then
        guidance:Stop()
    end
end

--- Forgets flights whose player has landed or left. MOOSE would still send them, or wait
--- for them to deal with a raid.
local function drop_absent_players(dispatcher)
    local present = led_by_players()
    for name, entry in pairs(dispatcher._pool) do
        if entry.isHuman and not present[name] then
            if entry.state == REDGCIDISPATCHER.STATE_ENGAGED then
                release(dispatcher, entry)
            elseif entry.state ~= REDGCIDISPATCHER.STATE_RTB then
                dispatcher._pool[name] = nil
            end
        end
    end
end

-- MOOSE asks this for raids, and sends fighters to the first one in the list.
local raids = {
    GetClusterTable = function()
        local near = {}
        for _, cluster in pairs(RECKONING.airpicture:get(RED):GetClusterTable() or {}) do
            local place, distance = cluster.coordinate, nil
            for _, base in ipairs(place and redgci.bases or {}) do
                local from_base = math.sqrt((place.x - base.x) ^ 2 + (place.z - base.y) ^ 2)
                distance = math.min(distance or from_base, from_base)
            end
            if distance and distance < GUIDE_RANGE then
                near[#near + 1] = { cluster = cluster, distance = distance }
            end
        end
        table.sort(near, function(a, b)
            return a.distance < b.distance
        end)
        local clusters = {}
        for i, entry in ipairs(near) do
            clusters[i] = entry.cluster
        end
        return clusters
    end,
}

--- How many fighters are after a raid.
local function count_engaged(dispatcher, prefix)
    local count = 0
    for key, engagement in pairs(dispatcher._engagements) do
        if string.sub(key, 1, #prefix) == prefix then
            for _, name in pairs({ engagement.f1Name, engagement.f2Name }) do
                count = count + (is_flying(name) and 1 or 0)
            end
        end
    end
    return count
end

--- MOOSE sends pairs, and a single fighter only against a single aircraft. One that has
--- lost its partner, or comes later, would wait over its airfield with its radar off and
--- unable to shoot. It is sent if the raid has more aircraft than there are fighters after
--- it. Players are only sent the way that MOOSE does it.
local function send_lone_fighters(dispatcher)
    for _, cluster in ipairs(raids:GetClusterTable()) do
        local prefix = dispatcher:_ClusterKey(cluster) .. "_P"
        local missing = dispatcher:_ClusterSize(cluster) - count_engaged(dispatcher, prefix)
        for _, entry in ipairs(dispatcher:_AvailableFighters(cluster.coordinate)) do
            if missing > 0 and not entry.isHuman then
                dispatcher._engagement_counter = dispatcher._engagement_counter + 1
                local key = prefix .. dispatcher._engagement_counter
                dispatcher:_DispatchPair(entry, nil, cluster, key)
                missing = missing - 1
            end
        end
    end
end

function redgci:create()
    local zones = SET_ZONE:New()
    for _, base in ipairs(self.bases) do
        local place = { x = base.x, y = base.y }
        local zone = ZONE_RADIUS:New("Reckoning GCI " .. base.name, place, ZONE_RADIUS_METERS)
        zones:AddZone(zone)
        self.zones[base.airbase] = zone
    end
    local dispatcher =
        REDGCIDISPATCHER:New("Nothing is spawned", zones, RECKONING.airpicture:get(RED), RED)
    dispatcher:SetHomeBase(self.bases[1].airbase)
    dispatcher:SetClientSet(players)
    dispatcher:SetAiPerZone(0)
    dispatcher:SetRespawn(false)
    dispatcher:SetLocale("en")

    dispatcher.Intel = raids
    use_our_radio(dispatcher)

    dispatcher.onafterStatus = function(this, ...)
        -- An error must not keep MOOSE from asking for its next status.
        RECKONING.guard("Red players", drop_absent_players, this)
        REDGCIDISPATCHER.onafterStatus(this, ...)
        RECKONING.guard("Lone fighters", send_lone_fighters, this)
    end

    dispatcher._InitLocalization = function(this)
        REDGCIDISPATCHER._InitLocalization(this)
        -- Everything is on one frequency.
        this._gettext:AddEntry("en", "CHANNEL_CALL", "")
    end
    dispatcher._ChannelForFreq = function()
        return 1
    end

    -- Aircraft that a radar sees on the ground are no raid.
    dispatcher._ClusterSize = function(this, cluster)
        for _, contact in pairs(cluster.Contacts or {}) do
            if is_flying(contact.groupname) then
                return REDGCIDISPATCHER._ClusterSize(this, cluster)
            end
        end
        return 0
    end

    dispatcher._GetCallsign = function(this, group)
        if group and group:GetPlayerName() then
            return REDGCIDISPATCHER._GetCallsign(this, group)
        end
        return tostring(this:_NextCallsign())
    end

    dispatcher._DispatchPair = function(this, first, second, cluster, key)
        from_home(this, first.groupName, REDGCIDISPATCHER._DispatchPair, first, second, cluster, key)
        local engagement = this._engagements[key]
        if engagement then
            adapt_guidance(engagement.gci2v2)
        end
    end

    dispatcher._RTBAircraft = function(this, name)
        from_home(this, name, REDGCIDISPATCHER._RTBAircraft, name)
    end

    self.dispatcher = dispatcher
    dispatcher:Start()
end

--- Gives a fighter that has taken off to the dispatcher.
function redgci:take(jet)
    local base = RECKONING.data.bases[jet.base]
    local group = GROUP:FindByName(jet.group)
    local zone = self.zones[base.airbase]
    self.jets[jet.group] = jet
    self.waiting[jet.group] = timer.getTime()
    self.dispatcher:_RegisterFighter(group, zone, false)
    self.dispatcher:_AssignOrbit(group, zone)
end

--- Whether a fighter that it was given is on its way home or gone.
function redgci:is_released(jet)
    local entry = self.dispatcher and self.dispatcher._pool[jet.group]
    return not entry or entry.state == REDGCIDISPATCHER.STATE_RTB
end

function redgci:send_idle_home()
    for name, since in pairs(self.waiting) do
        local entry = self.dispatcher._pool[name]
        if not entry or entry.state ~= REDGCIDISPATCHER.STATE_CAP then
            self.waiting[name] = nil
        elseif timer.getTime() - since > IDLE_TIME then
            self.waiting[name] = nil
            self.dispatcher._pool[name] = nil
            self.dispatcher:_RTBAircraft(name)
        end
    end
end

RECKONING.module({
    name = "redgci",
    enabled = function()
        return RECKONING.option("redGci") == true
    end,
    start = function(self)
        redgci.jets, redgci.waiting = {}, {}
        redgci.bases, redgci.zones = {}, {}
        for _, base in pairs(RECKONING.data.bases or {}) do
            if base.side == RED and base.airbase and AIRBASE:FindByName(base.airbase) then
                table.insert(redgci.bases, base)
            end
        end
        if #redgci.bases == 0 then
            RECKONING.log:info("Red has no airfield for ground controlled interception")
            return
        end
        table.sort(redgci.bases, function(a, b)
            return a.name < b.name
        end)
        redgci:create()
        self:every(30, function()
            redgci:send_idle_home()
        end)
    end,
    stop = function()
        if redgci.dispatcher then
            redgci.dispatcher:Stop()
            redgci.dispatcher = nil
        end
    end,
})
