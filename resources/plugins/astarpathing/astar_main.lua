-- astar_main.lua
--
-- Reads the plugin options and the data exported by Retribution, and starts planning.

if not RETPATH then
    if env and env.info then
        env.info("RETPATH: Moose or mission data not available, pathing is not running")
    end
    return
end

-- water_relocate and land_relocate re-add groups one second into the mission, and
-- AIRBOSS has given its first route by then too.
local START_DELAY = 10
local THREAT_PERIOD = 60

local options = dcsRetribution.plugins and dcsRetribution.plugins.astarpathing or {}
local data = dcsRetribution.Pathing

local function enabled(name)
    return options[name] ~= false
end

RETPATH.budget = tonumber(options.budget) or RETPATH.budget
RETPATH.debug = options.debugDraw == true
RETPATH.awareness = tonumber(options.groundAwareness) or RETPATH.awareness
RETPATH.awareness = math.max(0, math.min(2, math.floor(RETPATH.awareness)))
RETPATH.carrier_options.wind_over_deck = tonumber(options.windOverDeck) or 25
RETPATH.carrier_options.inbound_range = tonumber(options.inboundRange) or 25
RETPATH.carrier_options.lead = (tonumber(options.leadTime) or 5) * 60
RETPATH.carrier_options.airboss_ato_windows = options.airbossAtoWindows == true

local function start()
    RETPATH.load_threats(data.Threats)
    RETPATH.refresh_threats()
    if enabled("carriers") then
        RETPATH.start_carriers(data.Carriers)
    end
    if enabled("ships") then
        RETPATH.start_ships(data.Ships)
    end
    if enabled("ground") then
        RETPATH.start_front_line(data.FrontLine)
    end
    if enabled("convoys") then
        RETPATH.start_convoys(data.Convoys)
    end
    timer.scheduleFunction(function(_, now)
        RETPATH.refresh_threats()
        return now + THREAT_PERIOD
    end, nil, timer.getTime() + THREAT_PERIOD)
    timer.scheduleFunction(RETPATH.run_watchdog, nil, timer.getTime() + THREAT_PERIOD)
    RETPATH.log("pathing started")
end

timer.scheduleFunction(start, nil, timer.getTime() + START_DELAY)
