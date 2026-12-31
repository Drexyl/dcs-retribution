-- Which form of DCS's troop transport orders makes a soldier board an AI helicopter?
--
-- In the first tests the helicopter landed 150 m away and the soldier stayed where he
-- was, with the same orders that CSAR flights use. PICKUPS lists the variants.

TEST:start("4-pickups", 13)

for name, description in pairs(PICKUPS) do
    local infantry, helicopter = name .. " soldier-1", name .. " helicopter-1"
    local flight = { closest = math.huge, walked = 0 }
    local start
    timer.scheduleFunction(function(_, now)
        local heli, soldier = Unit.getByName(helicopter), Unit.getByName(infantry)
        if heli and soldier then
            local position = soldier:getPoint()
            start = start or position
            flight.walked = math.max(
                flight.walked,
                math.sqrt((position.x - start.x) ^ 2 + (position.z - start.z) ^ 2)
            )
            local distance = TEST.distance(heli, soldier)
            flight.closest = math.min(flight.closest, distance)
            if not flight.landed and not heli:inAir() then
                flight.landed = string.format("landed at %d s, %.0f m away", now, distance)
            end
        end
        return now + 2
    end, nil, timer.getTime() + 2)

    TEST:within(720, name .. ": " .. description, function()
        local how = string.format(
            "helicopter %s, soldier walked %.0f m",
            flight.landed or string.format("never landed, closest %.0f m", flight.closest),
            flight.walked
        )
        if Unit.getByName(infantry) then
            local state = Unit.getByName(helicopter) and "still on the ground"
                or "the helicopter is gone"
            return false, state .. "; " .. how
        end
        if TEST.is_lost(infantry) then
            return false, "the soldier died"
        end
        return start ~= nil, start and how or "the soldier was never there"
    end)
end
