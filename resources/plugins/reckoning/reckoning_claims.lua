-- Who controls which group.
--
-- Several Moose classes do the same job and would fight over a group. A module must
-- claim a group before it gives it orders. The campaign's own flights, and groups that
-- other plugins control, are claimed from the start (RECKONING.data.owners).

RECKONING.claims = { owners = {} }

local claims = RECKONING.claims

--- Returns the name of the owner of a group, or nil.
function claims:owner(group_name)
    local claim = self.owners[group_name]
    if claim then
        return claim.owner
    end
    local owners = RECKONING.data.owners
    return owners and owners[group_name] or nil
end

--- Asks for control of a group.
-- @param on_lost optional; called with the group name when a claim with a higher
--        priority takes the group away.
-- @param priority optional, 0 if omitted. Can't take a group from the campaign or from
--        another plugin.
-- @return true if the owner now controls the group.
function claims:claim(group_name, owner, priority, on_lost)
    priority = priority or 0
    local current = self.owners[group_name]
    if current == nil then
        local reserved = self:owner(group_name)
        if reserved and reserved ~= owner then
            RECKONING.log:detail("%s wanted %s, but %s has it", owner, group_name, reserved)
            return false
        end
    elseif current.owner ~= owner then
        if priority <= current.priority then
            RECKONING.log:detail(
                "%s wanted %s, but %s has it",
                owner,
                group_name,
                current.owner
            )
            return false
        end
        if current.on_lost then
            RECKONING.guard(
                "Handing over " .. group_name,
                current.on_lost,
                group_name
            )
        end
    end
    self.owners[group_name] = { owner = owner, priority = priority, on_lost = on_lost }
    return true
end

--- Gives up control. Ignored unless the owner has the group.
function claims:release(group_name, owner)
    local current = self.owners[group_name]
    if current and current.owner == owner then
        self.owners[group_name] = nil
        return true
    end
    return false
end

function claims:release_all(owner)
    for group_name, claim in pairs(self.owners) do
        if claim.owner == owner then
            self.owners[group_name] = nil
        end
    end
end

function claims:groups_of(owner)
    local names = {}
    for group_name, claim in pairs(self.owners) do
        if claim.owner == owner then
            names[#names + 1] = group_name
        end
    end
    table.sort(names)
    return names
end
