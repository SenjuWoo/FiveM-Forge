-- For the specs of modules that show a menu: what a player sees in it, and pressing its buttons.
Screen = {}

---What the menu shows now, or nil while none is open.
---@param p table
function Screen.menu(p)
    local _, data = p:last('{{name}}:menu')
    return data or nil
end

---@param p table
---@param id string|integer
function Screen.row(p, id)
    for _, row in ipairs((Screen.menu(p) or {}).rows or {}) do
        if row.id == id then return row end
    end
end

---Presses a button the way the page does, also one that was never offered.
---@param p table
---@param id any
---@param value any
function Screen.pick(p, id, value)
    p:emit('{{name}}:menuPick', (p:last('{{name}}:menu')), id, value)
    p.sim:advance(700)
end
