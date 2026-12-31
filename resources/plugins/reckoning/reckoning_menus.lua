-- The F10 menu that all modules share.
--
-- DCS shows ten entries per level, so modules get one submenu each below "Reckoning"
-- instead of filling the top level. The menus appear with their first command.

RECKONING.menus = { roots = {}, modules = {} }

local menus = RECKONING.menus

local TITLE = "Reckoning"

function menus:root(side)
    if not self.roots[side] then
        self.roots[side] = MENU_COALITION:New(side, TITLE)
    end
    return self.roots[side]
end

--- Returns a module's submenu for one side.
function menus:submenu(module, side, title)
    for _, entry in ipairs(self.modules) do
        if entry.module_name == module.name and entry.side == side and entry.title == title then
            return entry.menu
        end
    end
    local menu = MENU_COALITION:New(side, title, self:root(side))
    table.insert(
        self.modules,
        { module_name = module.name, side = side, title = title, menu = menu }
    )
    return menu
end

--- Adds a command to a module's submenu.
function menus:command(module, side, title, text, f, ...)
    local arguments, count = { ... }, select("#", ...)
    return MENU_COALITION_COMMAND:New(side, text, self:submenu(module, side, title), function()
        module:run(f, unpack(arguments, 1, count))
    end)
end

--- Removes everything that a module added.
function menus:remove_all(module_name)
    local remaining = {}
    for _, entry in ipairs(self.modules) do
        if entry.module_name == module_name then
            RECKONING.guard("Removing a menu", entry.menu.Remove, entry.menu)
        else
            remaining[#remaining + 1] = entry
        end
    end
    self.modules = remaining
    for side, root in pairs(self.roots) do
        local used = false
        for _, entry in ipairs(remaining) do
            used = used or entry.side == side
        end
        if not used then
            RECKONING.guard("Removing a menu", root.Remove, root)
            self.roots[side] = nil
        end
    end
end
