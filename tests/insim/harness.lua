-- Collects the results of a test mission.

TEST = { results = {}, open = 0 }

local function note(text)
    env.info("RECKONING-TEST|" .. text)
end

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

--- For TEST:within: passes when a group that was complete has lost a unit.
function TEST.losses(name, expected)
    local at_start
    return function()
        local group = Group.getByName(name)
        local size = group and group:getSize() or 0
        at_start = at_start or size
        if at_start ~= expected then
            return false, string.format("only %d of %d at the start", at_start, expected)
        end
        return size < expected, string.format("%d left", size)
    end
end
