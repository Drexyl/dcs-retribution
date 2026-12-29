-- Standalone unit tests for the Ops.CSAR behaviour OpsCSAR.lua overrides on its
-- CSAR instances. base/Moose.lua ships unmodified, so the plugin is loaded on
-- top of the real stock CSAR functions, extracted from Moose.lua (loading the
-- whole framework needs DCS). A MOOSE update that changes what the overrides
-- rely on therefore fails here rather than in a mission.
--
-- Covers: the per-aircraft F10 menu, the readable "requests SAR" call, the
-- active-rescue list's names and ranges, the parked-aircraft exit, and the move
-- to the parachute's touchdown.
--
-- Run from the repository root by test_opscsar_lua.py, or directly:
--   lua tests/missiongenerator/opscsar_moose_overrides_test.lua

local function read(path)
    local file = assert(io.open(path, "rb"))
    local text = file:read("*a"):gsub("\r\n", "\n")
    file:close()
    return text
end

local moose = read("resources/plugins/base/Moose.lua")
local plugin = read("resources/plugins/opscsar/OpsCSAR.lua")

local STOCK_FUNCTIONS = {
    "_AddBeaconToGroup",
    "_AddCsar",
    "_AddMedevacMenuItem",
    "_CreateDownedPilotTrack",
    "_DisplayActiveSAR",
    "_DisplayToAllSAR",
    "_EventHandler",
    "_GetPositionOfWounded",
    "_InitSARForPilot",
    "_RemoveNameFromDownedPilots",
}

-- Builds since December 2026 track survivors in a FIFO queue, not a table.
local QUEUED_PILOTS = moose:find("self.downedPilots=FIFO:New()", 1, true) ~= nil
local QUEUE_FUNCTIONS = {
    "New", "Push", "PullByPointer", "PullByID", "ReadByID", "GetDataTable", "Flatten",
}
if QUEUED_PILOTS then
    STOCK_FUNCTIONS[#STOCK_FUNCTIONS + 1] = "GetDownedPilots"
    STOCK_FUNCTIONS[#STOCK_FUNCTIONS + 1] = "_StopPilotBeacon"
end

local function load_stock(class, names)
    for _, name in ipairs(names) do
        local full = class .. ":" .. name
        local first = moose:find("\nfunction " .. full .. "(", 1, true)
        assert(first, "Moose.lua no longer defines " .. full)
        local last = assert(moose:find("\nfunction ", first + 1, true))
        assert(loadstring(moose:sub(first, last), "=" .. full))()
    end
end

local function tracked(csar, index)
    return (QUEUED_PILOTS and csar:GetDownedPilots() or csar.downedPilots)[index]
end

local passed = 0
local function check(ok, message)
    if not ok then
        error("FAILED: " .. message, 2)
    end
    passed = passed + 1
end

local function check_equal(actual, expected, message)
    check(
        actual == expected,
        message .. ": expected [" .. tostring(expected) .. "], got [" .. tostring(actual) .. "]"
    )
end

local next_channel -- the last beacon frequency handed out, in Hz
local event_handlers -- raw DCS event handlers the plugin registered
local commands -- MENU_GROUP_COMMAND registry: "menu path/text" -> command
local messages -- text shown to helicopter crews
local units, groups, players_use_br

local function noop() end

local function make_unit(name, callsign, crewed)
    local unit = { name = name, crewed = crewed }
    function unit:IsAlive() return true end
    function unit:IsPlayer() return self.crewed end
    function unit:GetName() return self.name end
    function unit:GetCallsign() return callsign end
    function unit:GetPlayerName() return self.crewed and "Player of " .. self.name or nil end
    function unit:GetGroup() return self.group end
    function unit:GetCoordinate() return COORDINATE:NewFromVec3({ x = 0, y = 0, z = 0 }) end
    function unit:GetTypeName() return self.type or "F-15C" end
    function unit:InAir() return false end
    function unit:IsHelicopter() return true end
    function unit:GetCountry() return 2 end
    function unit:GetVec3() return { x = 0, y = 0, z = 0 } end
    units[name] = unit
    return unit
end

local function make_group(name, members)
    local group = { name = name, members = members }
    function group:GetName() return self.name end
    function group:GetUnits() return self.members end
    function group:GetUnit(index) return self.members[index] end
    function group:GetFirstUnitAlive() return self.members[1] end
    function group:IsAlive()
        if self.lead_missing then
            return nil
        end
        return true
    end
    function group:GetCoalition() return coalition.side.BLUE end
    function group:IsAirborne() return false end
    for _, unit in ipairs(members) do
        unit.group = group
    end
    groups[name] = group
    return group
end

local function setup(ai_pilots)
    commands, messages, units, groups = {}, {}, {}, {}
    event_handlers = {}
    next_channel = 332000
    players_use_br = false

    Unit = { getByName = noop, Category = { HELICOPTER = 1 } }
    Group = { Category = { HELICOPTER = 1 } }
    UNIT = { FindByName = function(_, name) return units[name] end }
    GROUP = { FindByName = function(_, name) return groups[name] or { name = name } end }
    coalition = { side = { RED = 1, BLUE = 2 }, getGroups = function() return {} end }
    world = {
        event = { S_EVENT_EJECTION = 101, S_EVENT_LANDING_AFTER_EJECTION = 102 },
        addEventHandler = function(handler)
            event_handlers[#event_handlers + 1] = handler
        end,
    }
    timer = { getTime = function() return 0 end, scheduleFunction = noop }
    land = { getHeight = function() return 0 end, SurfaceType = { WATER = 3 } }
    env = { info = noop, warning = noop, error = noop }
    trigger = {
        action = { outText = noop, smoke = noop, stopRadioTransmission = noop,
            radioTransmission = noop },
        smokeColor = {},
    }
    EVENTS = {
        Takeoff = 1, Land = 2, Ejection = 3, LandingAfterEjection = 4,
        PlayerEnterAircraft = 5, PlayerEnterUnit = 6, PilotDead = 7,
    }
    UTILS = {
        GetCoalitionName = tostring,
        MetersToNM = function(meters) return meters / 1852 end,
    }
    local settings = {
        IsA2G_MGRS = function() return false end,
        IsA2G_LL_DMS = function() return false end,
        IsA2G_LL_DDM = function() return not players_use_br end,
        IsA2G_BR = function() return players_use_br end,
        IsImperial = function() return true end,
    }
    _SETTINGS = settings
    _DATABASE = { GetPlayerSettings = function() return settings end }
    COORDINATE = {
        NewFromVec3 = function(_, vec3)
            return {
                x = vec3.x,
                GetSurfaceType = function() return 1 end,
                ToStringLLDDM = function() return "LL DDM, N 36" end,
                ToStringBR = function() return "BR, 090 10 NM" end,
            }
        end,
    }
    -- As in MOOSE, a menu entry whose text already exists in the group is
    -- handed back re-pointed instead of being created again.
    MENU_GROUP = {
        New = function(_, group, name, parent)
            if group:IsAlive() == nil then
                return nil -- as newer MOOSE builds do
            end
            local menu = { path = (parent and parent.path or group:GetName()) .. "/" .. name }
            function menu:Remove()
                for key in pairs(commands) do
                    if key:sub(1, #self.path + 1) == self.path .. "/" then
                        commands[key] = nil
                    end
                end
            end
            return menu
        end,
    }
    MENU_GROUP_COMMAND = {
        New = function(_, _, text, parent, handler, _, unit_name)
            local key = parent.path .. "/" .. text
            local command = commands[key] or { created = 0 }
            command.created = command.created + 1
            command.handler, command.unit = handler, unit_name
            command.Refresh = noop
            commands[key] = command
            return command
        end,
    }

    CSAR = {}
    load_stock("CSAR", STOCK_FUNCTIONS)
    CSAR.AircraftType = {}
    for name, capacity in moose:gmatch('CSAR%.AircraftType%["([^"]+)"%]=(%d+)') do
        CSAR.AircraftType[name] = tonumber(capacity)
    end
    if QUEUED_PILOTS then
        BASE = {
            New = function() return {} end,
            Inherit = function(_, class)
                return setmetatable({}, { __index = class })
            end,
        }
        FIFO = { version = "", T = noop }
        load_stock("FIFO", QUEUE_FUNCTIONS)
    end
    function CSAR:_GetSARHeli(name) return units[name] end
    function CSAR:_DisplayMessageToSAR(_, text) messages[#messages + 1] = text end
    function CSAR:_GetDistance() return 18520 end
    function CSAR:_GenerateADFFrequency()
        next_channel = next_channel + 1000
        table.insert(self.UsedVHFFrequencies, next_channel)
        return next_channel
    end
    function CSAR:_SpawnPilotInField(_, point)
        self.spawned_at = point
        local alias = "Survivor " .. self.downedpilotcounter
        local group = make_group(alias, { make_unit(alias .. "-1", "", false) })
        group.members[1].GetCoordinate = function() return point end
        function group:GetCoordinate() return point end
        function group:IsAlive() return not self.destroyed end
        function group:Destroy() self.destroyed = true end
        return group, alias
    end
    CSAR._CheckOnboard, CSAR._SignalFlare = noop, noop
    CSAR._Reqsmoke, CSAR._ReqIRStrobe, CSAR._ReqsmokeMash = noop, noop, noop
    CSAR.T, CSAR.__Start, CSAR.__PilotDown = noop, noop, noop
    CSAR._CheckWoundedGroupStatus = noop
    CSAR._AddSpecialOptions = noop
    CSAR.radioSound = "beacon.ogg"
    CSAR.I = noop
    CSAR._DoubleEjection = noop
    function CSAR:New(side)
        CSAR.instance = setmetatable({
            -- Newer MOOSE builds look their texts up here.
            gettext = { GetEntry = function(_, key)
                return assert(moose:match("\n" .. key .. '="([^"]*)"'), key)
            end },
            lid = "", coalition = side, template = "Template", topmenuname = "CSAR",
            coordtype = 0, messageTime = 15, enableForAI = true, csarOncrash = false,
            csarUsePara = false, CreateRadioBeacons = true, EnableMenuSmokeMASH = true,
            downedPilots = QUEUED_PILOTS and FIFO:New() or {}, downedpilotcounter = 1, csarUnits = {}, addedTo = {},
            takenOff = {}, UsedVHFFrequencies = {}, FreeVHFFrequencies = {},
            allheligroupset = { GetSetObjects = function() return { groups["Flight"] } end },
        }, { __index = CSAR })
        return CSAR.instance
    end

    dcsRetribution = { CSAR = {
        blueEnabled = "true", blueTemplate = "Template", rescueAI = "true",
        downedPilots = {}, aiPilots = ai_pilots or {},
    } }
    csar_rescued, csar_rescued_details, ejectees_by_unit = {}, {}, {}
    dirty_state = false
    assert(loadstring(plugin, "=OpsCSAR.lua"))()
    return assert(CSAR.instance, "the plugin started no Ops.CSAR instance")
end

local function commands_of(unit_name)
    local texts = {}
    for key, command in pairs(commands) do
        if command.unit == unit_name then
            texts[#texts + 1] = key
        end
    end
    return texts
end

-- Puts one crewed helicopter in the air to receive the calls.
local function crew_helicopter(csar)
    make_group("Flight", { make_unit("Huey 1", "Enfield11", true) })
    csar:_AddMedevacMenuItem()
end

local function eject(csar, unit_name, player_name, opts)
    opts = opts or {}
    local unit = make_unit(unit_name, "", false)
    local group = make_group("Group of " .. unit_name, { unit })
    local event = {
        id = EVENTS.Ejection,
        initiator = {},
        IniUnit = unit, IniUnitName = unit_name, IniGroup = group,
        IniPlayerName = player_name,
        IniDCSUnit = {
            isExist = function() return true end,
            inAir = function() return not opts.parked end,
            getPoint = function() return { x = 100, y = 0, z = 0 } end,
        },
        TgtDCSUnit = { getPoint = function() return { x = 125000, y = 0, z = 0 } end },
    }
    csar:_EventHandler(event)
    return event
end

local function last_message()
    return messages[#messages]
end

local function test_every_crewed_helicopter_gets_its_own_commands()
    local csar = setup()
    local one = make_unit("Huey 1", "Enfield11", false)
    local two = make_unit("Huey 2", "Enfield12", true)
    make_group("Flight", { one, two })

    csar:_AddMedevacMenuItem()
    check_equal(csar.csarUnits["Huey 2"], "Huey 2", "a crewed #2 is a rescue helicopter")
    check_equal(csar.csarUnits["Huey 1"], nil, "an uncrewed #1 is not")
    check_equal(#commands_of("Huey 2"), 4, "#2 has its commands")
    check_equal(#commands_of("Huey 1"), 0, "#1 has none yet")

    one.crewed = true
    csar:_AddMedevacMenuItem()
    check_equal(csar.csarUnits["Huey 1"], "Huey 1", "a late joiner is a rescue helicopter")
    check_equal(#commands_of("Huey 1"), 4, "the late joiner has its own commands")
    check_equal(#commands_of("Huey 2"), 4, "#2 kept its commands")
    for _, command in ipairs({
        "List Active CSAR", "Check Onboard", "Request Signal Flare", "Request Smoke",
    }) do
        local first = commands["Flight/CSAR/Enfield11/" .. command]
        local second = commands["Flight/CSAR/Enfield12/" .. command]
        check(first and first.unit == "Huey 1", command .. " of #1 drives #1")
        check(second and second.unit == "Huey 2", command .. " of #2 drives #2")
        check_equal(second.created, 1, command .. " of #2 is created once")
    end
end

local function test_shared_callsign_still_gives_separate_commands()
    local csar = setup()
    make_group("Flight", {
        make_unit("Huey 1", "Enfield11", true),
        make_unit("Huey 2", "Enfield11", true),
    })
    csar:_AddMedevacMenuItem()
    check_equal(#commands_of("Huey 1"), 4, "#1 has its commands")
    check_equal(#commands_of("Huey 2"), 4, "#2 has its commands")
end

local function test_aircraft_without_room_get_no_commands()
    local csar = setup()
    CSAR.AircraftType["Ka-50"] = 0 -- as newer MOOSE builds list it
    local shark = make_unit("Shark 1", "Enfield11", true)
    shark.type = "Ka-50"
    make_group("Flight", { shark, make_unit("Huey 2", "Enfield12", true) })
    csar:_AddMedevacMenuItem()
    check_equal(#commands_of("Shark 1"), 0, "a Ka-50 has no CSAR commands")
    check_equal(csar.csarUnits["Shark 1"], nil, "a Ka-50 is not a rescue helicopter")
    check_equal(#commands_of("Huey 2"), 4, "its wingman still is")
end

local function test_flight_without_its_lead_still_gets_commands()
    local csar = setup()
    local group = make_group("Flight", { make_unit("Huey 2", "Enfield12", true) })
    group.lead_missing = true -- GROUP:IsAlive only looks at DCS unit #1
    csar:_AddMedevacMenuItem()
    check_equal(#commands_of("Huey 2"), 4, "#2 has its commands without a #1")
end

local function test_taking_a_slot_keeps_every_menu_right()
    local csar = setup()
    local one = make_unit("Huey 1", "Enfield11", true)
    local two = make_unit("Huey 2", "Enfield11", true)
    local group = make_group("Flight", { one, two })
    csar:_AddMedevacMenuItem()

    -- #1's player leaves and somebody takes #2. The shared callsign is the
    -- awkward case: #2 inherits the submenu name that was #1's.
    one.crewed = false
    csar:_EventHandler({
        id = EVENTS.PlayerEnterUnit, initiator = {}, IniCoalition = coalition.side.BLUE,
        IniUnit = two, IniUnitName = "Huey 2", IniGroup = group, IniPlayerName = "Goose",
    })
    check_equal(#commands_of("Huey 2"), 4, "#2 has one set of commands")
    if QUEUED_PILOTS then
        check_equal(#commands_of("Huey 1"), 0, "the empty aircraft's are gone")
    end
end

local function test_optional_commands_follow_the_moose_settings()
    local csar = setup()
    check_equal(csar.EnableMenuSmokeMASH, false, "the MASH command is off by default")
    csar.AllowIRStrobe, csar.EnableMenuSmokeMASH = true, true
    crew_helicopter(csar)
    check(commands["Flight/CSAR/Enfield11/Request IR Strobe"], "the strobe command is offered")
    check(commands["Flight/CSAR/Enfield11/Smoke Closest MASH"], "the MASH command is offered")
end

local function test_sar_call_uses_the_readable_identity()
    local unit_name = "Downed pilot: Randy Campbell (F-16C)|F-15C| Pilot #2"
    local csar = setup({ { unitName = unit_name, pilot = "Frank O'Brien" } })
    crew_helicopter(csar)
    eject(csar, unit_name)
    -- Newer MOOSE builds end the call with an exclamation mark.
    check_equal(
        (last_message():gsub("!$", "")),
        "Frank O'Brien requests SAR at LL DDM, N 36, beacon at 333.00 KHz",
        "the SAR call"
    )
    check_equal(tracked(csar, 1).originalUnit, unit_name, "tracking keeps the unit name")
end

local function test_unknown_ai_is_listed_by_aircraft_and_slot()
    local csar = setup()
    crew_helicopter(csar)
    eject(csar, "Downed pilot: Randy Campbell (F-16C)|F-15C| Pilot #2")
    check_equal(tracked(csar, 1).desc, "AI Pilot of F-15C Pilot #2", "the escort")
    eject(csar, "Downed pilot: Randy Campbell (F-16C)|F-15C|")
    check_equal(tracked(csar, 2).desc, "AI Pilot of F-15C", "no slot suffix")
    eject(csar, "Bandit 1-1")
    check_equal(tracked(csar, 3).desc, "AI Pilot of Bandit 1-1", "an ordinary unit")
end

local function test_human_ejectee_keeps_the_player_name()
    local csar = setup({ { unitName = "Viper 1-1", pilot = "Some AI Pilot" } })
    crew_helicopter(csar)
    eject(csar, "Viper 1-1", "Maverick")
    check_equal(tracked(csar, 1).desc, "Pilot Maverick", "the list entry")
    check_equal(tracked(csar, 1).player, "Maverick", "the tracked player")
end

local function test_ai_identity_survives_re_registration()
    -- Newer MOOSE builds store "AI MIA" as an AI survivor's player, and the touchdown move
    -- hands that back to _AddCsar.
    local csar = setup({ { unitName = "Viper 1-1", pilot = "Frank O'Brien" } })
    crew_helicopter(csar)
    eject(csar, "Viper 1-1")
    csar:_AddCsar(
        2, 2, COORDINATE:NewFromVec3({ x = 1 }), "F-16C", "Viper 1-1",
        tracked(csar, 1).player, 333000, false, "none"
    )
    check_equal(tracked(csar, 2).desc, "Frank O'Brien", "the moved survivor")
end

local function test_range_is_shown_once()
    local csar = setup({ { unitName = "Viper 1-1", pilot = "Frank O'Brien" } })
    crew_helicopter(csar)
    eject(csar, "Viper 1-1")
    eject(csar, "Bandit 1-1")

    csar:_DisplayActiveSAR("Huey 1")
    local _, ranges = last_message():gsub(" %- 10%.0nm ", "")
    check_equal(ranges, 2, "coordinates are followed by the range")

    players_use_br = true
    csar:_DisplayActiveSAR("Huey 1")
    _, ranges = last_message():gsub("10%.0nm", "")
    check_equal(ranges, 0, "bearing/range is not followed by a second range")
    local _, lines = last_message():gsub("BR, 090 10 NM %- 33%d%.00 KHz ADF", "")
    check_equal(lines, 2, "the rest of each line is intact")
end

local function test_parked_exit_spawns_at_the_aircraft()
    local csar = setup()
    local event = eject(csar, "Huey 9", "Maverick", { parked = true })
    check_equal(csar.spawned_at.x, 100, "a parked exit uses the aircraft's position")
    check(event.TgtDCSUnit, "the shared event table is left alone")
    eject(csar, "Viper 1-1", "Goose")
    check_equal(csar.spawned_at.x, 125000, "an airborne ejection keeps the target")
end

local function test_survivor_moves_to_the_parachute_touchdown()
    local csar = setup({ { unitName = "Viper 1-1", pilot = "Frank O'Brien" } })
    crew_helicopter(csar)
    eject(csar, "Bandit 1-1")
    eject(csar, "Viper 1-1")
    local before = tracked(csar, 2)

    local function fire(id, initiator)
        for _, handler in ipairs(event_handlers) do
            handler:onEvent({ id = id, initiator = initiator })
        end
    end
    fire(world.event.S_EVENT_EJECTION, {
        inAir = function() return true end,
        getName = function() return "Viper 1-1" end,
        getGroup = function()
            return { getCoalition = function() return coalition.side.BLUE end }
        end,
        getTypeName = function() return "F-16C" end,
        getCountry = function() return 2 end,
        getPoint = function() return { x = 1000, y = 0, z = 0 } end,
    })
    fire(world.event.S_EVENT_LANDING_AFTER_EJECTION, {
        getCoalition = function() return coalition.side.BLUE end,
        getPoint = function() return { x = 3000, y = 0, z = 0 } end,
    })

    local alive = {}
    for _, pilot in pairs(QUEUED_PILOTS and csar:GetDownedPilots() or csar.downedPilots) do
        if pilot.alive then
            alive[pilot.originalUnit] = (alive[pilot.originalUnit] or 0) + 1
            if pilot.originalUnit == "Viper 1-1" then
                check(pilot ~= before, "the survivor was replaced")
                check_equal(pilot.desc, "Frank O'Brien", "the moved survivor's name")
            end
        end
    end
    check_equal(csar.spawned_at.x, 3000, "the survivor stands at the touchdown")
    check_equal(before.group.destroyed, true, "nobody is left at the ejection point")
    check_equal(alive["Viper 1-1"], 1, "the survivor is tracked once")
    check_equal(alive["Bandit 1-1"], 1, "the other survivor is untouched")
    check_equal(#csar.UsedVHFFrequencies, 2, "the old beacon channel was handed back")
end

test_every_crewed_helicopter_gets_its_own_commands()
test_aircraft_without_room_get_no_commands()
test_flight_without_its_lead_still_gets_commands()
test_taking_a_slot_keeps_every_menu_right()
test_survivor_moves_to_the_parachute_touchdown()
test_shared_callsign_still_gives_separate_commands()
test_optional_commands_follow_the_moose_settings()
test_sar_call_uses_the_readable_identity()
test_unknown_ai_is_listed_by_aircraft_and_slot()
test_human_ejectee_keeps_the_player_name()
test_ai_identity_survives_re_registration()
test_range_is_shown_once()
test_parked_exit_spawns_at_the_aircraft()
print("opscsar_moose_overrides_test: " .. passed .. " checks passed")
