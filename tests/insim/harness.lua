-- Collects the results of a test mission.

TEST = { results = {}, open = 0 }

local function note(text)
    env.info("RECKONING-TEST|" .. text)
end
TEST.note = note

function TEST:start(name, minutes)
    self.name = name
    self.deadline = minutes * 60
    note("START " .. name)
    trigger.action.outText(
        string.format(
            "Test %s is running. It needs no flying and takes about %d minutes. "
                .. "Time acceleration up to 4x is fine.",
            name,
            minutes
        ),
        30
    )
    timer.scheduleFunction(function()
        self:finish()
        return nil
    end, nil, timer.getTime() + self.deadline)
end

function TEST:result(name, passed, detail)
    for _, result in ipairs(self.results) do
        if result.name == name then
            return
        end
    end
    local line = string.format(
        "%s %s%s",
        passed and "PASS" or "FAIL",
        name,
        detail and detail ~= "" and " (" .. tostring(detail) .. ")" or ""
    )
    self.results[#self.results + 1] = { name = name, line = line, passed = passed }
    note(string.format("%s at %d s", line, timer.getTime()))
    trigger.action.outText(line, 15)
end

local function try(f)
    local ok, answer, detail = pcall(f)
    if not ok then
        return false, "script error: " .. tostring(answer)
    end
    return answer, detail
end

--- Checks something once, after a delay.
function TEST:at(seconds, name, f)
    timer.scheduleFunction(function()
        local passed, detail = try(f)
        self:result(name, passed and true or false, detail)
        return nil
    end, nil, timer.getTime() + seconds)
end

--- Passes as soon as f returns true, or fails when the time is up.
function TEST:within(seconds, name, f)
    local limit = timer.getTime() + seconds
    timer.scheduleFunction(function()
        local passed, detail = try(f)
        if passed then
            self:result(name, true, detail)
            return nil
        end
        if timer.getTime() >= limit then
            self:result(name, false, detail or "time is up")
            return nil
        end
        return timer.getTime() + 5
    end, nil, timer.getTime() + 5)
end

function TEST:finish()
    local lines, passed = {}, 0
    for _, result in ipairs(self.results) do
        lines[#lines + 1] = result.line
        passed = passed + (result.passed and 1 or 0)
    end
    table.sort(lines)
    table.insert(
        lines,
        1,
        string.format("%s: %d of %d passed", self.name, passed, #self.results)
    )
    local text = table.concat(lines, "\n")
    note("RESULT\n" .. text)
    local saved = false
    if lfs and io then
        saved = pcall(function()
            local path = lfs.writedir() .. "Logs/reckoning-test-" .. self.name .. ".txt"
            local file = assert(io.open(path, "w"))
            file:write(tostring(_APP_VERSION or "DCS"), "\n", text, "\n")
            file:close()
        end)
    end
    trigger.action.outText(
        "FINISHED. You can leave the mission.\n\n" .. text .. "\n\n"
            .. (saved and "Saved to Logs\\reckoning-test-" .. self.name .. ".txt in your "
                .. "DCS folder in Saved Games."
                or "Please send Logs\\dcs.log from your DCS folder in Saved Games."),
        3600
    )
end

function TEST.distance(a, b)
    local p, q = a:getPoint(), b:getPoint()
    return math.sqrt((p.x - q.x) ^ 2 + (p.z - q.z) ^ 2)
end

function TEST.explode(unit)
    trigger.action.explosion(unit:getPoint(), 1000)
end

local releases = {}
world.addEventHandler({
    onEvent = function(_, event)
        -- Bombs and missiles, or the gun.
        local fired = event.id == world.event.S_EVENT_SHOT
            or event.id == world.event.S_EVENT_SHOOTING_START
        if not fired or not event.initiator then
            return
        end
        pcall(function()
            local group = event.initiator:getGroup():getName()
            releases[group] = releases[group] or {}
            table.insert(releases[group], event.initiator:getPoint())
        end)
    end,
})

--- Whether a unit was reported as lost in any way.
function TEST.is_lost(unit_name)
    for _, list in ipairs({ dead_events, unit_lost_events, kill_events }) do
        for _, name in ipairs(list) do
            if name == unit_name then
                return true
            end
        end
    end
    return false
end

--- For TEST:within: passes when the attackers fired near the target.
-- Whether an AI pilot hits with plain bombs is luck, and not what is tested.
function TEST.attacked(attackers, target, expected)
    local at_start, position
    return function()
        local group = Group.getByName(target)
        local size = group and group:getSize() or 0
        at_start = at_start or size
        if at_start ~= expected then
            return false, string.format("only %d of %d at the start", at_start, expected)
        end
        if size > 0 then
            position = group:getUnit(1):getPoint()
        end
        local nearest
        for _, point in ipairs(releases[attackers] or {}) do
            local away = math.sqrt((point.x - position.x) ^ 2 + (point.z - position.z) ^ 2)
            nearest = math.min(nearest or away, away)
        end
        return nearest ~= nil and nearest < 10000,
            string.format(
                "fired %d times, nearest %s, %d of %d left",
                #(releases[attackers] or {}),
                nearest and string.format("%.1f km away", nearest / 1000) or "none",
                size,
                expected
            )
    end
end
