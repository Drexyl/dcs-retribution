-- astar_core.lua
--
-- A* search for AI ground and naval groups, built on Moose's Core.Astar.
--
-- Moose's ASTAR (0.4.0, also on its develop branch) cannot be used as is for live
-- route planning: its cost function only feeds the heuristic, never the path cost,
-- so threats and slopes are ignored; neighbours and the best open node are found by
-- scanning everything; and GetPath blocks the simulation until it is done.
--
-- RETPATH_ASTAR inherits from ASTAR and keeps its nodes, its validity cache, its
-- heuristic hook and its path unwinding, but overrides the search itself with an
-- indexed grid, a binary heap, real edge costs and time slicing.
--
-- All positions are on the DCS ground plane: x = north, y = east.

if not ASTAR or not (dcsRetribution and dcsRetribution.Pathing) then
    -- Pretense missions have no Moose, and nothing is exported when the plugin is off.
    return
end

RETPATH = RETPATH or {}

RETPATH.TICK = 0.05         -- seconds between search slices
RETPATH.TICK_SECONDS = 0.006 -- wall clock limit per slice, when os.clock is available
RETPATH.budget = 60         -- work units per slice (one node expansion = one unit)
RETPATH.debug = false

function RETPATH.log(text)
    env.info("RETPATH: " .. text)
end

function RETPATH.warn(text)
    env.warning("RETPATH: " .. text)
end

function RETPATH.dist(ax, ay, bx, by)
    local dx, dy = bx - ax, by - ay
    return math.sqrt(dx * dx + dy * dy)
end

-- Heading in radians from a to b (0 = north, pi/2 = east).
function RETPATH.heading(ax, ay, bx, by)
    return math.atan2(by - ay, bx - ax)
end

function RETPATH.angle_diff(a, b)
    return math.abs((a - b + math.pi) % (2 * math.pi) - math.pi)
end

function RETPATH.path_length(points)
    local total = 0
    for i = 2, #points do
        total = total + RETPATH.dist(points[i - 1].x, points[i - 1].y, points[i].x, points[i].y)
    end
    return total
end

local dist = RETPATH.dist

-- Job scheduler ---------------------------------------------------------------
--
-- Searches run as coroutines sharing a fixed amount of work per tick, so that a large
-- search is spread over many frames instead of freezing the simulation.

RETPATH.PRIORITY = { CARRIER = 1, RETREAT = 2, SHIP = 3, FRONT_LINE = 4, CONVOY = 5 }

local jobs = {}
local job_order = 0
local running = false
local spent = 0
local slice_start = nil

local function clock()
    if os and os.clock then
        return os.clock()
    end
    return nil
end

local function slice_over()
    if spent >= RETPATH.budget then
        return true
    end
    if slice_start then
        return clock() - slice_start >= RETPATH.TICK_SECONDS
    end
    return false
end

-- Account for work done inside a job, yielding when this slice is used up.
function RETPATH.spend(units)
    spent = spent + units
    if RETPATH.in_job and slice_over() then
        coroutine.yield()
    end
end

local function next_job()
    local best
    for _, job in pairs(jobs) do
        if not best or job.priority < best.priority
            or (job.priority == best.priority and job.order < best.order) then
            best = job
        end
    end
    return best
end

local function finish(job, ok, result)
    jobs[job.order] = nil
    if not ok then
        env.error("RETPATH: job " .. job.name .. " failed: " .. tostring(result))
        result = nil
    end
    if job.done and not job.cancelled then
        local done_ok, err = pcall(job.done, result)
        if not done_ok then
            env.error("RETPATH: job " .. job.name .. " callback failed: " .. tostring(err))
        end
    end
end

local function tick(_, now)
    spent = 0
    slice_start = clock()
    repeat
        local job = next_job()
        if not job then
            running = false
            return nil
        end
        if job.cancelled then
            finish(job, true, nil)
        else
            RETPATH.in_job = true
            local ok, result = coroutine.resume(job.thread)
            RETPATH.in_job = false
            if not ok or coroutine.status(job.thread) == "dead" then
                finish(job, ok, result)
            end
        end
    until slice_over()
    return now + RETPATH.TICK
end

-- Queue fn to run as a time-sliced job. done(result) is called with fn's return value,
-- or nil when fn failed. Returns the job, which can be cancelled with job.cancelled.
function RETPATH.submit(name, priority, fn, done)
    job_order = job_order + 1
    local job = {
        name = name,
        priority = priority,
        order = job_order,
        thread = coroutine.create(fn),
        done = done,
    }
    jobs[job_order] = job
    if not running then
        running = true
        timer.scheduleFunction(tick, nil, timer.getTime() + RETPATH.TICK)
    end
    return job
end

function RETPATH.pending_jobs()
    local n = 0
    for _ in pairs(jobs) do
        n = n + 1
    end
    return n
end

-- Binary heap -------------------------------------------------------------------

local Heap = {}
Heap.__index = Heap

function Heap.new()
    return setmetatable({ n = 0, score = {}, item = {} }, Heap)
end

function Heap:push(score, item)
    local s, t = self.score, self.item
    local i = self.n + 1
    self.n = i
    while i > 1 do
        local parent = math.floor(i / 2)
        if s[parent] <= score then
            break
        end
        s[i], t[i] = s[parent], t[parent]
        i = parent
    end
    s[i], t[i] = score, item
end

function Heap:pop()
    local n = self.n
    if n == 0 then
        return nil
    end
    local s, t = self.score, self.item
    local top, top_score = t[1], s[1]
    local score, item = s[n], t[n]
    s[n], t[n] = nil, nil
    n = n - 1
    self.n = n
    if n > 0 then
        local i = 1
        while true do
            local child = i * 2
            if child > n then
                break
            end
            if child < n and s[child + 1] < s[child] then
                child = child + 1
            end
            if s[child] >= score then
                break
            end
            s[i], t[i] = s[child], t[child]
            i = child
        end
        s[i], t[i] = score, item
    end
    return top, top_score
end

RETPATH.Heap = Heap

-- Search --------------------------------------------------------------------------
--
-- A profile says where a kind of unit can go and what it costs:
--
--   profile.node(x, y)                  -> multiplier >= 1, or nil when impassable
--   profile.edge(ax, ay, bx, by, ma, mb) -> cost, or nil when impassable
--   profile.links(search, node)         -> optional list of { node, cost, via }
--
-- Edge cost must be at least the straight distance, which keeps the heuristic
-- admissible and the result optimal on the grid.

-- Nodes carry a COORDINATE so that stock ASTAR methods work on them. Creating one
-- through COORDINATE:New deep-copies the whole class, which is far too slow for
-- thousands of nodes, so they share the class through their metatable instead.
local coordinate_mt = { __index = COORDINATE }

RETPATH_ASTAR = { ClassName = "RETPATH_ASTAR" }

local function euclid(a, b)
    return dist(a.x, a.y, b.x, b.y)
end

-- spec: start, goal ({x, y}), profile, delta, margin, max_nodes
function RETPATH_ASTAR:New(spec)
    local self = BASE:Inherit(self, ASTAR:New()) -- #RETPATH_ASTAR
    self.lid = "RETPATH_ASTAR | "
    self.profile = spec.profile
    self.delta = spec.delta
    self.margin = spec.margin
    self.max_nodes = spec.max_nodes or 6000
    self.start = spec.start
    self.goal = spec.goal
    self.grid = {}
    self.nodes = {}
    self.expanded = 0
    self:SetCostFunction(euclid)
    self:SetValidNeighbourFunction(function(a, b)
        return self:_EdgeCost(a, b) ~= nil
    end)
    return self
end

function RETPATH_ASTAR:_MakeNode(x, y, mult)
    local coordinate = setmetatable({ x = x, y = 0, z = y }, coordinate_mt)
    local node = ASTAR.GetNodeFromCoordinate(self, coordinate)
    node.x, node.y, node.mult = x, y, mult
    node.edge = {}
    self:AddNode(node)
    return node
end

-- Distance from the start-goal line, used to bound the searched area.
function RETPATH_ASTAR:_InBounds(x, y)
    local ax, ay, bx, by = self.start.x, self.start.y, self.goal.x, self.goal.y
    local dx, dy = bx - ax, by - ay
    local len2 = dx * dx + dy * dy
    local t = 0
    if len2 > 0 then
        t = math.max(0, math.min(1, ((x - ax) * dx + (y - ay) * dy) / len2))
    end
    return dist(x, y, ax + t * dx, ay + t * dy) <= self.margin
end

-- Grid cells are aligned to the map rather than to the search, so that searches of the
-- same resolution share cached terrain. Returns nil for blocked or out-of-area cells.
function RETPATH_ASTAR:_Cell(i, j)
    local row = self.grid[i]
    if not row then
        row = {}
        self.grid[i] = row
    end
    local node = row[j]
    if node == nil then
        local x, y = i * self.delta, j * self.delta
        node = false
        if self:_InBounds(x, y) then
            local mult = self.profile.node(x, y)
            if mult then
                node = self:_MakeNode(x, y, mult)
                node.i, node.j = i, j
            end
        end
        row[j] = node
    end
    return node or nil
end

-- Symmetric, cached. nil means impassable.
function RETPATH_ASTAR:_EdgeCost(a, b)
    local cost = a.edge[b.id]
    if cost == nil then
        cost = self.profile.edge(a.x, a.y, b.x, b.y, a.mult, b.mult) or false
        a.edge[b.id] = cost
        b.edge[a.id] = cost
    end
    return cost or nil
end

function RETPATH_ASTAR:_DistNodes(a, b)
    return self:_EdgeCost(a, b) or ASTAR.INF
end

local STEPS = { { 1, 0 }, { -1, 0 }, { 0, 1 }, { 0, -1 }, { 1, 1 }, { 1, -1 }, { -1, 1 }, { -1, -1 } }
RETPATH.STEPS = STEPS

function RETPATH_ASTAR:_AddIfValid(list, node, neighbour)
    if neighbour and neighbour ~= node and self:_IsValidNeighbour(node, neighbour) then
        list[#list + 1] = neighbour
    end
end

function RETPATH_ASTAR:_NeighbourNodes(node)
    local list = {}
    if node.i then
        for k = 1, 8 do
            self:_AddIfValid(list, node, self:_Cell(node.i + STEPS[k][1], node.j + STEPS[k][2]))
        end
    else
        -- The start (and a goal that is expanded) lies between grid cells.
        local ci = math.floor(node.x / self.delta + 0.5)
        local cj = math.floor(node.y / self.delta + 0.5)
        for di = -1, 1 do
            for dj = -1, 1 do
                self:_AddIfValid(list, node, self:_Cell(ci + di, cj + dj))
            end
        end
    end
    local goal = self.goalNode
    if node ~= goal and dist(node.x, node.y, goal.x, goal.y) <= 1.6 * self.delta then
        self:_AddIfValid(list, node, goal)
    end
    return list
end

-- Returns the list of nodes from start to goal and its cost, or nil and the reason.
function RETPATH_ASTAR:GetPath()
    self.startNode = self:_MakeNode(self.start.x, self.start.y, self.start.mult or 1)
    self.goalNode = self:_MakeNode(self.goal.x, self.goal.y, self.goal.mult or 1)

    local start, goal = self.startNode, self.goalNode
    local open = Heap.new()
    local closed, came_from, g_score = {}, {}, {}
    g_score[start.id] = 0
    open:push(self:_HeuristicCost(start, goal), start)

    local function relax(current, neighbour, cost, via)
        if closed[neighbour.id] then
            return
        end
        local g = g_score[current.id] + cost
        local known = g_score[neighbour.id]
        if known == nil or g < known then
            g_score[neighbour.id] = g
            came_from[neighbour] = current
            neighbour.via = via
            open:push(g + self:_HeuristicCost(neighbour, goal), neighbour)
        end
    end

    while true do
        local current = open:pop()
        if not current then
            return nil, "no path"
        end
        if current == goal then
            local path = self:_UnwindPath({}, came_from, goal)
            table.insert(path, goal)
            return path, g_score[goal.id]
        end
        if not closed[current.id] then
            closed[current.id] = true
            self.expanded = self.expanded + 1
            if self.expanded > self.max_nodes then
                return nil, "node limit"
            end
            RETPATH.spend(1)
            for _, neighbour in ipairs(self:_NeighbourNodes(current)) do
                relax(current, neighbour, self:_DistNodes(current, neighbour), nil)
            end
            if self.profile.links then
                for _, link in ipairs(self.profile.links(self, current)) do
                    relax(current, link.node, link.cost, link.via)
                end
            end
        end
    end
end

-- Smoothing -----------------------------------------------------------------------

-- Cost of the straight line a-b under a profile, or nil when it is impassable.
function RETPATH.line_cost(profile, ax, ay, bx, by, step)
    local length = dist(ax, ay, bx, by)
    local n = math.max(1, math.ceil(length / step))
    RETPATH.spend(n / 8)
    local px, py, pm = ax, ay, nil
    local total = 0
    for k = 1, n do
        local x, y = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
        local m = profile.node(x, y)
        if not m then
            if k < n then
                return nil
            end
            m = 1 -- the end point itself is a given, not a choice
        end
        local cost = profile.edge(px, py, x, y, pm or m, m)
        if not cost then
            return nil
        end
        total = total + cost
        px, py, pm = x, y, m
    end
    return total
end

local LOOKAHEAD = 30

-- String pulling: replace runs of grid steps with straight legs wherever the straight
-- leg is passable and no more expensive than the steps it replaces.
function RETPATH.smooth(path, profile, step)
    local n = #path
    if n <= 2 then
        return path
    end
    local running_cost = { 0 }
    for i = 2, n do
        local a, b = path[i - 1], path[i]
        local cost
        if b.via then
            cost = dist(a.x, a.y, b.x, b.y)
        else
            cost = RETPATH.line_cost(profile, a.x, a.y, b.x, b.y, step)
                or dist(a.x, a.y, b.x, b.y) * 4
        end
        running_cost[i] = running_cost[i - 1] + cost
    end
    local out = { path[1] }
    local i = 1
    while i < n do
        -- A link (bridge) is a fixed leg, never part of a straight line.
        local last = i + 1
        if not path[last].via then
            while last < n and last - i < LOOKAHEAD and not path[last + 1].via do
                last = last + 1
            end
        end
        local chosen = i + 1
        for j = last, i + 2, -1 do
            local a, b = path[i], path[j]
            local cost = RETPATH.line_cost(profile, a.x, a.y, b.x, b.y, step)
            if cost and cost <= (running_cost[j] - running_cost[i]) * 1.001 + 1 then
                chosen = j
                break
            end
        end
        out[#out + 1] = path[chosen]
        i = chosen
    end
    return out
end

-- Flatten nodes into plain points, expanding links into their own points.
local function to_points(nodes)
    local points = {}
    for index, node in ipairs(nodes) do
        if index > 1 and node.via then
            for _, p in ipairs(node.via) do
                points[#points + 1] = { x = p.x, y = p.y, road = p.road }
            end
        end
        points[#points + 1] = { x = node.x, y = node.y }
    end
    return points
end

-- Drop the least significant points until the route is short enough for DCS.
function RETPATH.limit_points(points, limit, profile, step)
    while #points > limit do
        local best, best_gain
        for i = 2, #points - 1 do
            local a, b, c = points[i - 1], points[i], points[i + 1]
            if not (a.road or b.road or c.road) then
                local gain = dist(a.x, a.y, b.x, b.y) + dist(b.x, b.y, c.x, c.y)
                    - dist(a.x, a.y, c.x, c.y)
                if not best or gain < best_gain then
                    if RETPATH.line_cost(profile, a.x, a.y, c.x, c.y, step) then
                        best, best_gain = i, gain
                    end
                end
            end
        end
        if not best then
            break -- every remaining point is needed to stay clear of an obstacle
        end
        table.remove(points, best)
    end
    return points
end

-- One search at one resolution. Returns points, cost or nil, reason.
function RETPATH.search(spec)
    local astar = RETPATH_ASTAR:New(spec)
    local path, cost = astar:GetPath()
    RETPATH.last_expanded = astar.expanded
    if not path then
        return nil, cost
    end
    local step = spec.smooth_step or spec.delta
    local points = to_points(RETPATH.smooth(path, spec.profile, step))
    if spec.max_points then
        points = RETPATH.limit_points(points, spec.max_points, spec.profile, step)
    end
    return points, cost
end

-- Plan from start to goal, retrying with finer or wider searches until one works.
-- spec: name, start, goal, attempts = { { delta, margin, max_nodes, profile }, ... }
function RETPATH.plan(spec)
    local reason = "no attempts"
    for index, attempt in ipairs(spec.attempts) do
        local profile = attempt.profile or spec.profile
        local points, cost = RETPATH.search({
            start = spec.start,
            goal = spec.goal,
            profile = profile,
            delta = attempt.delta,
            margin = attempt.margin,
            max_nodes = attempt.max_nodes,
            max_points = spec.max_points,
            smooth_step = attempt.smooth_step,
        })
        if points then
            if RETPATH.debug then
                RETPATH.log(string.format("%s: attempt %d, %d points, %d nodes expanded",
                    spec.name, index, #points, RETPATH.last_expanded))
            end
            return points, cost
        end
        reason = cost
    end
    return nil, reason
end
