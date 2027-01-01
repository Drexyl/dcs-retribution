-- Measures how much time the scripts of a mission take, and which of them.
--
-- DCS runs scripts between two steps of the simulation, so a script that takes long makes
-- everybody's picture stutter. This times what DCS calls: scheduled functions and event
-- handlers. It counts them for the plugin that set them up, or for the MOOSE class or the
-- Reckoning module that they belong to. What a call causes inside another one is only
-- counted once.
--
-- The mission loads this file before every other script, and only if the setting is on.
-- It doesn't change any script or MOOSE, but it replaces these functions of DCS by ones
-- that call them: timer.scheduleFunction, world.addEventHandler and
-- world.removeEventHandler.
--
-- Not measured: the commands of the F10 menu, and what DCS itself does because of a
-- script. A single call is measured to about a millisecond, sums are more exact.

RECKONING_PROFILER = {
    -- Seconds between two reports in dcs.log.
    INTERVAL = 600,
    entries = {},
    loaded = {},
    total = 0,
    rates = {},
}

local profiler = RECKONING_PROFILER

-- Seconds, and steps of the simulation.
local SAMPLE_INTERVAL = 60
local SAMPLE_STEPS = 200

local clock = os and os.clock
local schedule = timer.scheduleFunction
local add_handler, remove_handler = world.addEventHandler, world.removeEventHandler

-- What runs at the moment: whose it is, and how long the calls inside it took.
local names, inside, depth = {}, {}, 0
-- The plugin that is being loaded.
local current

local function finish(name, start, ok, ...)
    local elapsed = clock() - start
    local own = elapsed - inside[depth]
    depth = depth - 1
    if depth > 0 then
        inside[depth] = inside[depth] + elapsed
    else
        profiler.total = profiler.total + elapsed
    end
    local entry = profiler.entries[name]
    if not entry then
        entry = { name = name, calls = 0, seconds = 0, longest = 0 }
        profiler.entries[name] = entry
    end
    entry.calls = entry.calls + 1
    entry.seconds = entry.seconds + own
    entry.longest = math.max(entry.longest, own)
    if not ok then
        -- As if nobody had been in between.
        error((...), 0)
    end
    return ...
end

--- Calls f and counts the time it takes for a name.
function profiler:measure(name, f, ...)
    if not clock then
        return f(...)
    end
    depth = depth + 1
    names[depth], inside[depth] = name, 0
    return finish(name, clock(), pcall(f, ...))
end

--- Whoever sets something up now is its owner.
local function owner()
    return depth > 0 and names[depth] or current or "mission file"
end

--- MOOSE's scheduler says which object each call is for.
local function moose_class(argument)
    local id = type(argument) == "table" and argument.CallID
    local class = type(id) == "string" and string.match(id, "^%d+#([%w_]+)#")
    return class and "MOOSE " .. class or nil
end

--- Called before the scripts of each plugin are loaded, and with nil after the last.
function profiler:loading(plugin)
    if not clock then
        return
    end
    local now = clock()
    if current then
        self.loaded[#self.loaded + 1] = { name = current, seconds = now - self.since }
    end
    self.since = now
    current = plugin
end

-- Watching DCS -------------------------------------------------------------------------

local proxies = setmetatable({}, { __mode = "k" })

local function watch()
    timer.scheduleFunction = function(f, argument, at, ...)
        if type(f) ~= "function" then
            return schedule(f, argument, at, ...)
        end
        local name = moose_class(argument) or owner()
        return schedule(function(...)
            return profiler:measure(name, f, ...)
        end, argument, at, ...)
    end

    world.addEventHandler = function(handler, ...)
        if type(handler) ~= "table" then
            return add_handler(handler, ...)
        end
        if not proxies[handler] then
            local name = owner()
            if handler.ClassName then
                name = "MOOSE " .. tostring(handler.ClassName)
            end
            proxies[handler] = {
                onEvent = function(_, event)
                    if handler.onEvent then
                        profiler:measure(name, handler.onEvent, handler, event)
                    end
                end,
            }
        end
        return add_handler(proxies[handler], ...)
    end

    world.removeEventHandler = function(handler, ...)
        local proxy = handler and proxies[handler]
        if proxy then
            proxies[handler] = nil
        end
        return remove_handler(proxy or handler, ...)
    end
end

--- Counts how many steps the simulation makes in a second, for a moment once a minute.
local function sample()
    local start, steps = clock(), 0
    schedule(function(_, now)
        steps = steps + 1
        if steps < SAMPLE_STEPS then
            return now + 0.001
        end
        local elapsed = clock() - start
        if elapsed > 0 then
            profiler.rates[#profiler.rates + 1] = steps / elapsed
        end
        return nil
    end, nil, timer.getTime() + 0.001)
end

-- Reports ------------------------------------------------------------------------------

local function by_time(a, b)
    if a.seconds ~= b.seconds then
        return a.seconds > b.seconds
    end
    return a.name < b.name
end

--- Describes what was measured, the slowest first.
-- @param limit how many names; all if omitted
function profiler:report(limit)
    if not clock then
        return {
            "The scripts can't be timed, because this DCS doesn't let missions use 'os' "
                .. "(see MissionScripting.lua).",
        }
    end
    local elapsed = math.max(clock() - self.started, 0.001)
    local lines = {
        string.format(
            "Scripts took %.2f%% of %.0f minutes (%.1f s).",
            self.total / elapsed * 100,
            elapsed / 60,
            self.total
        ),
    }
    if #self.rates > 0 then
        local rates = {}
        for i, rate in ipairs(self.rates) do
            rates[i] = rate
        end
        table.sort(rates)
        lines[#lines + 1] = string.format(
            "Steps of the simulation per second: usually %.0f, at least %.0f.",
            rates[math.ceil(#rates / 2)],
            rates[1]
        )
    end
    local entries = {}
    for _, entry in pairs(self.entries) do
        entries[#entries + 1] = entry
    end
    table.sort(entries, by_time)
    for i = 1, math.min(#entries, limit or #entries) do
        local entry = entries[i]
        lines[#lines + 1] = string.format(
            "%s: %.3f%%, %.0f ms in %d calls, longest %.0f ms",
            entry.name,
            entry.seconds / elapsed * 100,
            entry.seconds * 1000,
            entry.calls,
            entry.longest * 1000
        )
    end
    return lines
end

--- How long the scripts of each plugin took to load.
function profiler:load_report()
    local loaded = {}
    for i, entry in ipairs(self.loaded) do
        loaded[i] = entry
    end
    table.sort(loaded, by_time)
    local parts = {}
    for i, entry in ipairs(loaded) do
        parts[i] = string.format("%s %.0f ms", entry.name, entry.seconds * 1000)
    end
    return "Loading: " .. table.concat(parts, ", ")
end

--- Writes everything to dcs.log.
function profiler:write()
    for _, line in ipairs(self:report()) do
        env.info("RECKONING|PROFILE|" .. line)
    end
    if clock then
        env.info("RECKONING|PROFILE|" .. self:load_report())
    end
end

if clock then
    profiler.started = clock()
    watch()
    schedule(function(_, now)
        sample()
        return now + SAMPLE_INTERVAL
    end, nil, timer.getTime() + SAMPLE_INTERVAL)
end
