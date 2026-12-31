-- What the live battlefield reports back to the campaign.
--
-- Written to state.json under "reckoning" by dcs_retribution.lua and read by
-- game/debriefing.py (see game/reckoningresults.py for the fields). Every list is
-- optional, so a campaign accepts a state file without them.

RECKONING.results = {
    intel = {},
    photos = {},
    stock = {},
    deliveries = {},
    tasks = {},
    supply_runs = {},
    modules = {},
    spawned = { count = 0, failed = {}, renumbered = {} },
}

local results = RECKONING.results

local function changed()
    -- Asks dcs_retribution.lua to write the file on its next pass.
    dirty_state = true
end

--- A side learned something about an enemy site.
-- @param side coalition.side
-- @param site the id of the site in RECKONING.data.sites
-- @param level "suspected", "located", "identified" or "assessed"
-- @param source the name of an IntelSource, such as "PILOT" or "DRONE"
function results:add_intel(side, site, level, source)
    self.intel[#self.intel + 1] =
        { side = side, site = site, level = level, source = source }
    changed()
end

--- A side has a picture of an enemy site or base.
-- @param count how many units were left when it was taken
function results:add_photo(side, id, count)
    self.photos[side] = self.photos[side] or {}
    self.photos[side][id] = math.min(count, self.photos[side][id] or count)
    changed()
end

--- Adds the pictures to what is reported. The campaign knows the damage at the end of
-- the mission, but a picture only shows what had happened when it was taken.
local function export_photos(photos, intel)
    for side, pictures in pairs(photos) do
        for id, count in pairs(pictures) do
            local level = RECKONING.intel:count(id) == count and "assessed" or "identified"
            intel[#intel + 1] = { side = side, site = id, level = level, source = "PHOTO" }
        end
    end
end

--- What a base has in stock at this moment. Only the last report counts.
function results:set_stock(base, item, amount)
    self.stock[base] = self.stock[base] or {}
    self.stock[base][item] = amount
    changed()
end

--- A transfer arrived.
function results:add_delivery(transfer, base, amount)
    self.deliveries[#self.deliveries + 1] =
        { transfer = transfer, base = base, amount = amount }
    changed()
end

--- A player carried supplies from one base to another.
-- @param kind "fuel", "munitions" or "weapons"
function results:add_supply_run(origin, destination, kind, tonnes)
    self.supply_runs[#self.supply_runs + 1] =
        { origin = origin, destination = destination, kind = kind, tonnes = tonnes }
    changed()
end

--- How a task went.
-- @param result "success", "partial" or "failed"
function results:set_task(id, result, detail)
    self.tasks[id] = { result = result, detail = detail }
    changed()
end

--- A base changed hands. Goes into the same list as the captures DCS reports, where
-- the last entry for a base decides.
function results:add_capture(base, side)
    local data = RECKONING.data.bases and RECKONING.data.bases[base]
    local name = data and data.name or "unknown"
    base_capture_events[#base_capture_events + 1] =
        string.format("%s||%d||%s", base, side, name)
    changed()
end

function results:module_state(module)
    self.modules[module.name] = { state = module.state, errors = module.errors }
    changed()
end

function results:mark_changed()
    changed()
end

--- The table that goes into state.json.
function results:export()
    local intel, stock, deliveries, tasks, modules = {}, {}, {}, {}, {}
    for _, entry in ipairs(self.intel) do
        intel[#intel + 1] = entry
    end
    export_photos(self.photos, intel)
    for _, film in ipairs(RECKONING.recon:on_the_way()) do
        export_photos({ [film.side] = film.pictures }, intel)
    end
    for base, items in pairs(self.stock) do
        for item, amount in pairs(items) do
            stock[#stock + 1] = { base = base, item = item, amount = amount }
        end
    end
    for _, entry in ipairs(self.deliveries) do
        deliveries[#deliveries + 1] = entry
    end
    for id, task in pairs(self.tasks) do
        tasks[#tasks + 1] = { id = id, result = task.result, detail = task.detail }
    end
    for name, module in pairs(self.modules) do
        modules[#modules + 1] =
            { name = name, state = module.state, errors = module.errors }
    end
    return {
        version = RECKONING.VERSION,
        intel = intel,
        stock = stock,
        deliveries = deliveries,
        tasks = tasks,
        sorties = RECKONING.supply:export_sorties(),
        site_shots = RECKONING.supply:export_site_shots(),
        supply_runs = self.supply_runs,
        reserves = RECKONING.reserves:export(),
        modules = modules,
        spawned = self.spawned,
    }
end
