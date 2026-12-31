-- Do Moose's brigades and airwings accept templates that were created by script?

TEST:start("2-moose-reserves", 18)

-- Moose forgets the groups of an order that is over, so remember their names.
local group_names = {}

local function units_of(auftrag)
    for _, group in pairs(auftrag:GetOpsGroups() or {}) do
        group_names[auftrag] = group_names[auftrag] or group:GetName()
    end
    local group = group_names[auftrag] and Group.getByName(group_names[auftrag])
    if group and group:getSize() > 0 then
        return group:getUnits()
    end
    return nil
end

local function names_of(units)
    local names = {}
    for i, unit in ipairs(units) do
        names[i] = unit:getName()
    end
    return names
end

-- Ground reserves -----------------------------------------------------------------

local first_seen = {}

local function brigade(kind)
    local platoon = PLATOON:New(kind .. " tanks", 2, kind .. " platoon")
    platoon:AddMissionCapability({ AUFTRAG.Type.ONGUARD }, 80)
    local force = BRIGADE:New(kind .. " depot", kind .. " brigade")
    force:AddPlatoon(platoon)
    force:Start()
    local goal = STATIC:FindByName(kind .. " depot"):GetCoordinate():Translate(2500, 90)
    local mission = AUFTRAG:NewONGUARD(goal)
    force:AddMission(mission)
    return function()
        local units = units_of(mission)
        if not units then
            return false, "nothing was created"
        end
        first_seen[kind] = first_seen[kind] or units[1]:getPoint()
        local from, to = first_seen[kind], units[1]:getPoint()
        local moved = math.sqrt((from.x - to.x) ^ 2 + (from.z - to.z) ^ 2)
        return moved > 300, string.format("moved %d m", moved)
    end, mission
end

local scripted_moves, scripted_mission
TEST:result("brigade starts", pcall(function()
    scripted_moves, scripted_mission = brigade("Scripted")
end))
local control_moves
TEST:result("brigade starts: control", pcall(function()
    control_moves = brigade("Control")
end))
local scripted_arrived = false
TEST:within(600, "brigade carries out an order", function()
    local moved, detail = scripted_moves()
    scripted_arrived = moved
    return moved, detail
end)
TEST:within(600, "brigade carries out an order: control", control_moves)

-- The books of the reserves
local draw = RECKONING.reserves:draw("vehicle/test", 2, "test")
TEST:within(900, "loss of a reserve is counted", function()
    -- The explosion can hit both tanks, so let them finish the other check first.
    if not scripted_arrived and timer.getTime() < 620 then
        return false, "waiting"
    end
    local units = units_of(scripted_mission)
    if units and not draw.names then
        draw.names = names_of(units)
        draw:attach(draw.names)
        TEST.explode(units[#units])
    end
    local lost = RECKONING.reserves.pools["vehicle/test"].lost
    local gone = 0
    for _, name in ipairs(draw.names or {}) do
        gone = gone + (Unit.getByName(name) and 0 or 1)
    end
    return gone > 0 and lost == gone, string.format("%d counted, %d gone", lost, gone)
end)

-- Aircraft --------------------------------------------------------------------------

local function airwing(kind)
    local squadron = SQUADRON:New(kind .. " fighters", 2, kind .. " squadron")
    squadron:SetGrouping(1)
    squadron:SetTakeoffHot()
    squadron:AddMissionCapability({ AUFTRAG.Type.ORBIT }, 80)
    local wing = AIRWING:New(kind .. " hangar", kind .. " wing")
    wing:NewPayload(GROUP:FindByName(kind .. " fighters"), 4, { AUFTRAG.Type.ORBIT }, 80)
    wing:AddSquadron(squadron)
    wing:Start()
    -- Moose only launches what the airfield has in stock.
    local stock = wing.airbase and wing.airbase.storage
    env.info(string.format(
        "RECKONING-TEST|NOTE %s wing: airfield %s, F-15C in stock %s",
        kind,
        wing.airbase and wing.airbase:GetName() or "none",
        stock and tostring(stock:GetAmount("F-15C")) or "unknown"
    ))
    local over = STATIC:FindByName(kind .. " hangar"):GetCoordinate():Translate(30000, 270)
    local mission = AUFTRAG:NewORBIT(over, 15000, 300, 0, 10)
    wing:AddMission(mission)
    return function()
        local units = units_of(mission)
        if not units then
            return false, "nothing was created"
        end
        local flying = units[1]:inAir()
        return flying, not flying and "on the ground" or nil
    end
end

local scripted_flies, control_flies
TEST:result("airwing starts", pcall(function()
    scripted_flies = airwing("Scripted")
end))
TEST:result("airwing starts: control", pcall(function()
    control_flies = airwing("Control")
end))
TEST:within(1020, "airwing takes off", scripted_flies)
TEST:within(1020, "airwing takes off: control", control_flies)

-- Voice, for those who have set up SRS for MOOSE ------------------------------------

timer.scheduleFunction(function()
    RECKONING.radio:say({
        side = coalition.side.BLUE,
        from = "Reckoning",
        text = "Reckoning radio check. This is the first call.",
    })
    RECKONING.radio:say({
        side = coalition.side.BLUE,
        from = "Reckoning",
        text = "This is the second call. It must not talk over the first.",
    })
    return nil
end, nil, timer.getTime() + 30)
