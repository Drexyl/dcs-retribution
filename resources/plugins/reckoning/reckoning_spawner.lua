-- Creates groups that the campaign left out of the mission file.
--
-- They are described in RECKONING_GROUPS, a list of
--   { when = "start" or "request", side =, country =, category =, group = <table> }
-- where the group has the same names and ids as it would have in the mission file.
-- Losses are matched by unit name, so the campaign can't tell the difference.
--
-- Groups with when = "start" are created before the other plugins look for them. The
-- rest waits for spawner:spawn(name).

-- created: the names of the groups that this script made
RECKONING.spawner = { waiting = {}, created = {} }

local spawner = RECKONING.spawner

local function check(name, template)
    local group = Group.getByName(name)
    if not group then
        return "DCS did not create it"
    end
    for _, unit in pairs(template.units) do
        if not Unit.getByName(unit.name) then
            return "unit " .. tostring(unit.name) .. " is missing"
        end
    end
    local id = tonumber(group:getID())
    if template.groupId and id ~= template.groupId then
        -- Orders in the mission file that name this group by its id would miss it.
        table.insert(RECKONING.results.spawned.renumbered, name)
        RECKONING.log:warn(
            "%s has the id %s instead of %s",
            name,
            tostring(id),
            tostring(template.groupId)
        )
    end
    return nil
end

local function create(entry)
    local template = entry.group
    template.CountryID = entry.country
    template.CategoryID = entry.category
    template.CoalitionID = entry.side
    -- MOOSE keeps the template, so its classes find the group like any other.
    return _DATABASE:Spawn(template)
end

--- Creates a waiting group.
-- @return the MOOSE GROUP, or nil.
function spawner:spawn(name)
    local entry = self.waiting[name]
    if not entry then
        RECKONING.log:warn("There is no waiting group called %s", tostring(name))
        return nil
    end
    self.waiting[name] = nil
    local spawned = RECKONING.results.spawned
    -- A group in a bad place is better than none, so a failure here is only logged.
    RECKONING.guard("Placing " .. name, function()
        RECKONING.placement:prepare(entry)
    end)
    local ok, group = RECKONING.guard("Creating " .. name, create, entry)
    local problem
    if ok then
        ok, problem = RECKONING.guard("Checking " .. name, check, name, entry.group)
    end
    if not ok then
        problem = "script error"
    end
    RECKONING.results:mark_changed()
    if problem then
        table.insert(spawned.failed, name)
        RECKONING.log:error("Could not create %s: %s", name, problem)
        return nil
    end
    spawned.count = spawned.count + 1
    self.created[name] = true
    return group
end

function spawner:load(entries)
    local at_start, starting = {}, {}
    for _, entry in ipairs(entries or {}) do
        self.waiting[entry.group.name] = entry
        if entry.when == "start" then
            at_start[#at_start + 1] = entry.group.name
            starting[#starting + 1] = entry
        end
    end
    if #at_start > 0 then
        RECKONING.guard("Survey", function()
            RECKONING.placement:survey(starting)
        end)
    end
    for _, name in ipairs(at_start) do
        self:spawn(name)
    end
    if #at_start > 0 then
        RECKONING.log:info(
            "Created %d of %d groups",
            RECKONING.results.spawned.count,
            #at_start
        )
    end
end
