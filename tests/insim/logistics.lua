-- Are fuel, weapons and supplies counted, and does a site without missiles hold fire?

TEST:start("8-logistics", 25)

local supply = RECKONING.supply
local DELIVERY = 720
local shots = {}

world.addEventHandler({
    onEvent = function(_, event)
        if event.id == world.event.S_EVENT_SHOT and event.initiator then
            pcall(function()
                local name = event.initiator:getGroup():getName()
                shots[name] = shots[name] or timer.getTime()
            end)
        end
    end,
})

local function fuel_at(name)
    return Airbase.getByName(name):getWarehouse():getLiquidAmount(0)
end

local function runs_to(base)
    for _, run in ipairs(RECKONING.results.supply_runs) do
        if run.destination == base then
            return true, string.format("%.1f t of %s from %s", run.tonnes, run.kind, run.origin)
        end
    end
    return false, "nothing arrived"
end

TEST:at(20, "module runs", function()
    return RECKONING.modules.supply.state == "running", RECKONING.modules.supply.state
end)

-- The warehouse. Only measured, because the campaign has its own count ---------------

local fuel_at_start
TEST:at(15, "measured: jet fuel at Kutaisi, where the mission file has 200 t", function()
    fuel_at_start = fuel_at("Kutaisi")
    return true, string.format("%.0f in DCS's units", fuel_at_start)
end)
TEST:at(1470, "measured: jet fuel at Kutaisi at the end", function()
    local now = fuel_at("Kutaisi")
    return true, string.format("%.0f, a change of %.0f", now, now - (fuel_at_start or now))
end)

-- What aircraft use -------------------------------------------------------------------

TEST:within(1450, "fuel of a flight that landed is counted", function()
    local sortie = supply.sorties["Circuit-1"]
    if not sortie then
        return false, "never took off"
    end
    return sortie.start == nil and sortie.fuel > 100 and sortie.fuel < 6200,
        string.format("%.0f kg, %s", sortie.fuel, sortie.start and "flying" or "landed")
end)
TEST:within(1200, "bombs are counted", function()
    for _, sortie in ipairs(supply:export_sorties()) do
        if sortie.fired.other and sortie.unit:find("bombers") then
            return sortie.fired.other > 0 and sortie.fired.other <= 1,
                string.format("%.0f%% of what %s carried", sortie.fired.other * 100, sortie.unit)
        end
    end
    return false, "nothing dropped"
end)

-- Missile sites -----------------------------------------------------------------------

TEST:within(600, "control: a supplied site fires", function()
    return shots["Supplied site"] ~= nil,
        shots["Supplied site"] and string.format("first at %d s", shots["Supplied site"])
end)
TEST:at(DELIVERY - 1, "a site without missiles holds its fire", function()
    return shots["Empty site"] == nil,
        shots["Empty site"] and string.format("fired at %d s", shots["Empty site"])
end)
timer.scheduleFunction(function()
    supply:arrive("Sochi-Adler", "Gudauta", "munitions", 20)
end, nil, timer.getTime() + DELIVERY)
TEST:within(1400, "it fires after a delivery", function()
    local first = shots["Empty site"]
    return first ~= nil and first > DELIVERY, first and string.format("first at %d s", first)
end)
TEST:at(1440, "missiles fired are counted", function()
    local count = supply.site_shots["Sochi-Adler"] or 0
    return count > 0, count .. " from Sochi"
end)

-- Crates ------------------------------------------------------------------------------

local function add_crate(name, kind, at, dx)
    coalition.addStaticObject(country.id.USA, {
        name = name, type = kind, shape_name = kind == "ammo_cargo" and "ammo_box_cargo" or kind,
        category = "Cargos", x = at.x + dx, y = at.z, heading = 0, mass = 900, canCargo = true,
    })
end

TEST:at(30, "crates for slinging can be created", function()
    local at = Airbase.getByName("Kutaisi"):getPoint()
    add_crate("Test fuel", "fueltank_cargo", at, 120)
    add_crate("Test ammo", "ammo_cargo", at, 140)
    local missing = {}
    for _, name in ipairs({ "Test fuel", "Test ammo" }) do
        local crate = StaticObject.getByName(name)
        if not crate or not crate:isExist() then
            missing[#missing + 1] = name
        end
    end
    return #missing == 0, #missing > 0 and "missing: " .. table.concat(missing, ", ") or ""
end)
TEST:at(40, "a crate stands at Senaki", function()
    -- As if somebody had carried it there.
    supply.crates["Supplies test"] = {
        origin = "Kutaisi",
        kind = { id = "fuel", name = "fuel" },
        tonnes = 5,
        side = coalition.side.BLUE,
    }
    add_crate("Supplies test", "fueltank_cargo", Airbase.getByName("Senaki-Kolkhi"):getPoint(), 120)
    return StaticObject.getByName("Supplies test") ~= nil
end)
TEST:within(120, "it counts as delivered", function()
    return runs_to("Senaki-Kolkhi")
end)

-- With a player ------------------------------------------------------------------------

local flown = 0
timer.scheduleFunction(function()
    if #RECKONING.results.supply_runs > flown then
        for i = flown + 1, #RECKONING.results.supply_runs do
            local run = RECKONING.results.supply_runs[i]
            TEST.note(string.format("RUN %.1f t %s to %s", run.tonnes, run.kind, run.destination))
        end
        flown = #RECKONING.results.supply_runs
    end
    return timer.getTime() + 5
end, nil, timer.getTime() + 5)
