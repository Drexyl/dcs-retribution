-- Loads the campaign's data, creates the groups that aren't in the mission file and
-- starts the modules. Runs after the settings were set.

-- A module that shows what the framework is doing. Useful in bug reports.
RECKONING.module({
    name = "diagnostics",
    enabled = function()
        return RECKONING.option("diagnostics")
    end,
    start = function(self)
        local function report()
            local lines = {}
            for _, name in ipairs(RECKONING.module_names) do
                local module = RECKONING.modules[name]
                lines[#lines + 1] =
                    string.format("%s: %s, %d errors", name, module.state, module.errors)
            end
            local spawned = RECKONING.results.spawned
            lines[#lines + 1] = string.format(
                "Groups created: %d, failed: %d, other id: %d",
                spawned.count,
                #spawned.failed,
                #spawned.renumbered
            )
            local placement = RECKONING.placement
            lines[#lines + 1] = string.format(
                "Units moved to clear ground: %d, groups without any: %d",
                #placement.moved,
                #placement.stuck
            )
            if RECKONING.sleepers.tiresias then
                lines[#lines + 1] =
                    string.format("Ground groups asleep: %d of %d", RECKONING.sleepers:count())
            end
            lines[#lines + 1] =
                "Voice: " .. (RECKONING.radio:has_voice() and "SRS" or "text only")
            return table.concat(lines, "\n")
        end
        for _, side in ipairs({ coalition.side.BLUE, coalition.side.RED }) do
            RECKONING.menus:command(self, side, "Diagnostics", "Status", function()
                trigger.action.outTextForCoalition(side, report(), 20)
                RECKONING.log:info("Status\n%s", report())
            end)
            RECKONING.menus:command(self, side, "Diagnostics", "Radio check", function()
                RECKONING.radio:say({
                    side = side,
                    from = "Reckoning",
                    text = "Radio check. Reckoning is on the air.",
                })
            end)
        end
    end,
})

-- Shows what reckoning_profiler.lua has measured.
RECKONING.module({
    name = "profiler",
    enabled = function()
        return RECKONING_PROFILER ~= nil
    end,
    start = function(self)
        for _, side in ipairs({ coalition.side.BLUE, coalition.side.RED }) do
            RECKONING.menus:command(self, side, "Performance", "Script load", function()
                local lines = RECKONING_PROFILER:report(10)
                trigger.action.outTextForCoalition(side, table.concat(lines, "\n"), 30)
            end)
        end
        local function write()
            RECKONING_PROFILER:write()
        end
        self:every(RECKONING_PROFILER.INTERVAL, write)
        self:on(world.event.S_EVENT_MISSION_END, write)
    end,
})

RECKONING.data = dcsRetribution and dcsRetribution.Reckoning or {}
RECKONING.guard("Loading the sites", function()
    RECKONING.intel:load(RECKONING.data.sites)
end)
RECKONING.guard("Loading the reserves", function()
    RECKONING.reserves:load(RECKONING.data.pools)
end)
RECKONING.guard("Creating groups", function()
    RECKONING.spawner:load(RECKONING_GROUPS)
end)
RECKONING_GROUPS = nil
-- Now, because the plugins that load after this one remember the units they find.
RECKONING.guard("Checking positions", function()
    -- The mission's own clock stands still while a script runs.
    local clock = os and os.clock
    local start = clock and clock()
    RECKONING.placement:sweep()
    RECKONING.placement.seconds = clock and clock() - start
    RECKONING.placement:report()
end)

timer.scheduleFunction(function()
    RECKONING.started = true
    for _, name in ipairs(RECKONING.module_names) do
        RECKONING.start_module(RECKONING.modules[name])
    end
    RECKONING.log:info("Ready")
    return nil
end, nil, timer.getTime() + RECKONING.START_DELAY)
