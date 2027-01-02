-- Lets DCS:Reckoning start, stop and restart missions on this DCS server.
--
-- The app copies this file to Saved Games\<DCS>\Scripts\Hooks. Delete it there to switch
-- this off. They talk through two files in Saved Games\<DCS>\Retribution\Server: the app
-- writes orders to command.json, and this writes what the server does to status.json.
-- No port is opened, and only the mission that the app itself writes can be started.

local VERSION = 3
local INTERVAL = 1 -- seconds

local FOLDER = lfs.writedir() .. "Retribution\\Server\\"
local MISSION = "retribution_nextturn.miz"

-- Newer versions of DCS call it Sim.
local sim = Sim or DCS

-- "Resume mode" in the server's settings: 0 waits for somebody to start the clock by hand.
-- Otherwise it starts on load, or while there are players.
local MANUAL = 0

local state = "stopped"
local beat = 0
local looked = 0
local last -- the latest order, and what came of it
-- Start the clock of the mission that loads next. DCS pauses it at some point after it has
-- loaded, so that is undone until this time.
local unpause_next, unpause_until = false, 0
local saved_at -- when our mission was written, as of the latest load
local UNPAUSE_SECONDS = 10

local function report(message)
    log.write("RECKONING", log.INFO, message)
end

local function base_name(path)
    return path and string.match(path, "([^\\/]+)$") or nil
end

local function our_mission()
    return lfs.writedir() .. "Missions\\" .. MISSION
end

local function written_at()
    local attributes = lfs.attributes(our_mission())
    return attributes and attributes.modification
end

local function players()
    local count, host = 0, net.get_server_id and net.get_server_id() or 1
    for _, id in pairs(net.get_player_list() or {}) do
        if id ~= host then
            count = count + 1
        end
    end
    return count
end

local function write_status()
    beat = beat + 1
    local status = { version = VERSION, beat = os.time() .. "-" .. beat, state = state, last = last }
    if state == "running" then
        if sim.getPause() then
            status.state = os.time() < unpause_until and "loading" or "paused"
        end
        -- Any of these may fail while a mission comes or goes.
        pcall(function()
            status.mission = base_name(sim.getMissionFilename())
            status.replaced = saved_at ~= nil and written_at() ~= saved_at
            status.seconds = math.floor(sim.getModelTime())
        end)
        pcall(function()
            status.players = players()
        end)
    end
    -- Written in place, because Windows refuses to replace a file that the app is just
    -- reading. If the app catches half of it, it looks again.
    local file = io.open(FOLDER .. "status.json", "w")
    if not file then
        return
    end
    file:write(net.lua2json(status))
    file:close()
end

local function merge(into, from)
    for key, value in pairs(from) do
        if type(value) == "table" and type(into[key]) == "table" then
            merge(into[key], value)
        else
            into[key] = value
        end
    end
    return into
end

--- The settings of this server. They hold its password, so they never leave this script.
local function server_settings()
    local settings = net.get_default_server_settings and net.get_default_server_settings() or {}
    local chunk, problem = loadfile(lfs.writedir() .. "Config\\serverSettings.lua")
    if not chunk then
        error("serverSettings.lua can't be read: " .. tostring(problem), 0)
    end
    local env = {}
    setfenv(chunk, env)()
    return merge(settings, env.cfg or {})
end

--- Whoever presses Start wants it to run, even if the server waits to be started by hand.
local function starts_by_hand()
    local read, settings = pcall(server_settings)
    return read and type(settings.advanced) == "table"
        and tonumber(settings.advanced.resume_mode) == MANUAL
end

local orders = {}

function orders.start()
    local path = our_mission()
    if not lfs.attributes(path) then
        error("The server has no " .. MISSION .. " in its Missions folder.", 0)
    end
    unpause_next = starts_by_hand()
    if state == "stopped" then
        local settings = server_settings()
        settings.missionList = { path }
        settings.current = 1
        settings.listStartIndex = 1
        if net.start_server(settings) == false then
            error("DCS refused to start the server.", 0)
        end
    elseif net.load_mission(path) == false then
        error("DCS refused to load the mission.", 0)
    end
end

function orders.restart()
    if state == "stopped" then
        error("No mission is running.", 0)
    end
    unpause_next = starts_by_hand()
    if net.load_mission(sim.getMissionFilename()) == false then
        error("DCS refused to load the mission.", 0)
    end
end

function orders.resume()
    if state ~= "running" then
        error("No mission is running.", 0)
    end
    sim.setPause(false)
end

function orders.stop()
    unpause_next = false
    local failed = state == "loading"
    net.stop_game()
    if failed then
        -- DCS may not say that anything stopped, because nothing ever ran.
        state = "stopped"
    end
end

local function take_order()
    local path = FOLDER .. "command.json"
    local file = io.open(path, "r")
    if not file then
        return
    end
    local text = file:read("*a")
    file:close()
    -- Before anything else, so that nothing is ever done twice.
    if not os.remove(path) then
        return
    end
    local understood, order = pcall(net.json2lua, text)
    if not understood or type(order) ~= "table" or not orders[order.action] then
        report("Ignored an order that makes no sense")
        return
    end
    report("Order: " .. order.action)
    -- Loading a mission may keep DCS busy for minutes, so say that the order arrived.
    last = { id = order.id, ok = true }
    write_status()
    local done, problem = pcall(orders[order.action])
    if not done then
        report("Failed: " .. tostring(problem))
        unpause_next = false
        last = { id = order.id, ok = false, problem = tostring(problem) }
        write_status()
    end
end

local callbacks = {}

function callbacks.onMissionLoadBegin()
    state = "loading"
    saved_at = written_at()
    pcall(write_status)
end

function callbacks.onSimulationStart()
    state = "running"
    unpause_until = unpause_next and math.huge or 0
    unpause_next = false
    pcall(write_status)
end

function callbacks.onSimulationStop()
    state = "stopped"
    unpause_until = 0
    pcall(write_status)
end

-- DCS also calls this while the server is paused or stopped.
function callbacks.onSimulationFrame()
    local now = os.time()
    if now - looked < INTERVAL and now >= looked then
        return
    end
    looked = now
    local fine, problem = pcall(take_order)
    if not fine then
        report("Error: " .. tostring(problem))
    end
    now = os.time() -- an order may have loaded a mission meanwhile
    if state == "running" and unpause_until == math.huge then
        unpause_until = now + UNPAUSE_SECONDS
    end
    if state == "running" and now < unpause_until and sim.getPause() then
        sim.setPause(false)
    end
    pcall(write_status)
end

lfs.mkdir(lfs.writedir() .. "Retribution")
lfs.mkdir(lfs.writedir() .. "Retribution\\Server")
-- Whatever was ordered before DCS started is out of date.
os.remove(FOLDER .. "command.json")
sim.setUserCallbacks(callbacks)
pcall(write_status)
report("Server control is ready")
