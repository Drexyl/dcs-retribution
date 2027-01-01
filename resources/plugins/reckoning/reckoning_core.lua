-- The framework that the live battlefield modules run on.
--
-- A module is a table given to RECKONING.module():
--
--   RECKONING.module({
--       name = "naval",
--       enabled = function() return RECKONING.option("naval") end,   -- optional
--       start = function(self)
--           self:every(30, function() ... end)
--           self:on(world.event.S_EVENT_DEAD, function(event) ... end)
--       end,
--       stop = function(self) ... end,                               -- optional
--   })
--
-- Work that may take long goes through self:in_steps, and calls RECKONING.breathe() again
-- and again, so that the mission doesn't stand still.
--
-- Everything a module does goes through self:every, self:after, self:on or
-- RECKONING.menus, which catch errors. A module that keeps failing is switched off,
-- and the mission and the other modules carry on.
--
-- Mission data from the campaign is in RECKONING.data. It is written by
-- game/missiongenerator/reckoningdata.py, which describes the fields.
--
-- Requires the base plugin (Moose, retribution_utils, json, dcs_retribution).

RECKONING = {
    VERSION = 1,
    -- A module is switched off after this many errors.
    MAX_ERRORS = 5,
    -- Modules start once every plugin has loaded and the units that spawned in the
    -- wrong place were moved (see water_relocate.lua).
    START_DELAY = 5,
    data = {},
    modules = {},
    -- The names of the modules in a fixed order.
    module_names = {},
    started = false,
}

RECKONING.log = {}

function RECKONING.log:info(text, ...)
    env.info("RECKONING|" .. string.format(text, ...))
end

function RECKONING.log:warn(text, ...)
    env.warning("RECKONING|" .. string.format(text, ...))
end

function RECKONING.log:error(text, ...)
    env.error("RECKONING|" .. string.format(text, ...))
end

function RECKONING.log:detail(text, ...)
    if RECKONING.option("diagnostics") then
        self:info(text, ...)
    end
end

--- Returns the value of one of the plugin's settings, or the default.
function RECKONING.option(name, default)
    local plugins = dcsRetribution and dcsRetribution.plugins
    local options = plugins and plugins.reckoning
    local value = options and options[name]
    if value == nil then
        return default
    end
    return value
end

--- Calls a function and logs its error instead of raising it.
-- @return true and the function's results, or false.
function RECKONING.guard(name, f, ...)
    local arguments, count = { ... }, select("#", ...)
    local function call()
        return f(unpack(arguments, 1, count))
    end
    local function describe(message)
        local trace = debug and debug.traceback and debug.traceback("", 2) or ""
        return tostring(message) .. trace
    end
    local results = { xpcall(call, describe) }
    if not results[1] then
        RECKONING.log:error("%s failed: %s", tostring(name), tostring(results[2]))
        return false
    end
    return unpack(results, 1, table.maxn(results))
end

-- Modules ----------------------------------------------------------------------

local Module = {}
Module.__index = Module

--- Runs a function of this module. Too many errors switch the module off.
function Module:run(f, ...)
    if self.state ~= "running" then
        return false
    end
    local results
    if RECKONING_PROFILER then
        results = {
            RECKONING_PROFILER:measure(
                "reckoning: " .. self.name,
                RECKONING.guard,
                "Module " .. self.name,
                f,
                ...
            ),
        }
    else
        results = { RECKONING.guard("Module " .. self.name, f, ...) }
    end
    if not results[1] then
        self.errors = self.errors + 1
        if self.errors >= RECKONING.MAX_ERRORS then
            self:shut_down("failed")
            RECKONING.log:error(
                "Module %s was switched off after %d errors. The mission continues "
                    .. "without it.",
                self.name,
                self.errors
            )
        end
    end
    return unpack(results, 1, table.maxn(results))
end

--- Calls f after a delay in seconds.
function Module:after(seconds, f, ...)
    local arguments, count = { ... }, select("#", ...)
    timer.scheduleFunction(function()
        self:run(f, unpack(arguments, 1, count))
        return nil
    end, nil, timer.getTime() + seconds)
end

--- Calls f again and again until it returns false or the module stops.
-- @param first seconds until the first call; the interval if omitted.
function Module:every(seconds, f, first)
    timer.scheduleFunction(function()
        local ok, again = self:run(f)
        if self.state ~= "running" or (ok and again == false) then
            return nil
        end
        return timer.getTime() + seconds
    end, nil, timer.getTime() + (first or seconds))
end

-- Seconds that long work may take at a time, and between two times.
local SLICE, PAUSE = 0.004, 0.02
-- Calls of breathe at a time, if there is no clock.
local CALLS = 300

local clock = os and os.clock
local job

--- Lets DCS go on if the work has taken long enough for now. Long work must call this
-- often, but not inside pcall or RECKONING.guard, which Lua can't interrupt. Does nothing
-- outside of in_steps.
function RECKONING.breathe()
    if not job or coroutine.running() ~= job.thread then
        return
    end
    job.calls = job.calls + 1
    if clock and clock() - job.started >= SLICE or not clock and job.calls >= CALLS then
        coroutine.yield()
    end
end

--- Calls f, with pauses in between, and then done, also if f failed.
function Module:in_steps(f, done)
    local this = { thread = coroutine.create(f) }
    local function continue()
        local outer = job
        job, this.calls, this.started = this, 0, clock and clock()
        local ok, message = coroutine.resume(this.thread)
        job = outer
        if ok and coroutine.status(this.thread) ~= "dead" then
            self:after(PAUSE, continue)
            return
        end
        self:run(done)
        if not ok then
            error(debug and debug.traceback(this.thread, tostring(message)) or message, 0)
        end
    end
    continue()
end

--- Calls f with every DCS event of one kind.
function Module:on(event_id, f)
    self.handlers[event_id] = self.handlers[event_id] or {}
    table.insert(self.handlers[event_id], f)
end

function Module:shut_down(state)
    if self.state ~= "running" then
        return
    end
    self.state = state
    if self.definition.stop then
        RECKONING.guard("Stopping module " .. self.name, self.definition.stop, self)
    end
    RECKONING.claims:release_all(self.name)
    RECKONING.menus:remove_all(self.name)
    RECKONING.results:module_state(self)
end

--- Adds a module. It starts with the others, or at once if they already run.
function RECKONING.module(definition)
    assert(type(definition.name) == "string", "A module needs a name")
    assert(type(definition.start) == "function", "A module needs a start function")
    assert(not RECKONING.modules[definition.name], "Duplicate module " .. definition.name)
    local module = setmetatable({
        name = definition.name,
        definition = definition,
        state = "waiting",
        errors = 0,
        handlers = {},
    }, Module)
    RECKONING.modules[definition.name] = module
    table.insert(RECKONING.module_names, definition.name)
    table.sort(RECKONING.module_names)
    if RECKONING.started then
        RECKONING.start_module(module)
    end
    return module
end

function RECKONING.start_module(module)
    if module.state ~= "waiting" then
        return
    end
    local enabled = true
    if module.definition.enabled then
        local ok, answer = RECKONING.guard("Module " .. module.name, module.definition.enabled)
        enabled = ok and answer
    end
    if not enabled then
        module.state = "off"
        return
    end
    module.state = "running"
    local ok = module:run(module.definition.start, module)
    if not ok then
        module:shut_down("failed")
        return
    end
    RECKONING.log:info("Module %s started", module.name)
    RECKONING.results:module_state(module)
end

world.addEventHandler({
    onEvent = function(_, event)
        if not event or not event.id then
            return
        end
        local reserves = RECKONING.reserves
        if next(reserves.unit_draws) ~= nil then
            RECKONING.guard("Reserve accounting", reserves.on_event, reserves, event)
        end
        for _, name in ipairs(RECKONING.module_names) do
            local module = RECKONING.modules[name]
            for _, handler in ipairs(module.handlers[event.id] or {}) do
                module:run(handler, event)
            end
        end
    end,
})
