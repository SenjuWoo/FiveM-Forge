--[[
  The pages of ox_lib, qb-menu and qb-input answered like a player: part of drive.lua.
  Returns pages(player, since, pick, refuse), which goes through whatever is open.
]]
local sim = ...

local function filled(rows)
  local list = {}
  for i, r in ipairs(rows or {}) do
    if type(r) == 'string' then list[i] = 'test'
    elseif r.default ~= nil and r.type ~= 'date' then list[i] = r.default
    elseif r.type == 'number' or r.type == 'slider' then list[i] = r.min or 1
    elseif r.type == 'checkbox' then list[i] = true
    elseif r.type == 'select' then list[i] = r.options and r.options[1] and r.options[1].value
    elseif r.type == 'multi-select' then list[i] = { r.options and r.options[1] and r.options[1].value }
    elseif r.type == 'date' or r.type == 'time' then list[i] = 1735689600000
    elseif r.type == 'color' then list[i] = '#ff0000'
    else list[i] = ('test'):rep(math.max(1, math.ceil((r.min or 1) / 4))) end
  end
  return list
end

local function qbPage(p, name, since)
  if not p.realm.byName[name] then return nil end
  for i = #p.realm.nuiMessages, since + 1, -1 do
    local m = p.realm.nuiMessages[i]
    if m.resource == name then return type(m.data) == 'table' and (m.data.action == 'OPEN_MENU' or m.data.action == 'SHOW_HEADER') and m.data.data or nil end
  end
end

-- Goes through whatever is open. `pick` is the number of the menu entry to take on the first menu; returns how many entries that one had.
local function pages(p, since, pick, refuse)
  local first
  for level = 1, 5 do
    local menu, dialog = p:menu(), p:dialog()
    if menu then
      local titles = {}
      for k, o in pairs(menu.options) do if not (o.disabled or o.readOnly) then titles[#titles + 1] = tostring(o.title or k) end end
      table.sort(titles)
      if level == 1 then first = #titles end
      local title = titles[level == 1 and pick or 1]
      if title then p:choose(title) else p:closeMenu() break end
    elseif p:list() then
      local items = p:list().items
      if level == 1 then first = #items end
      local item = items[level == 1 and pick or 1]
      if item and not (refuse and level > 1) then p:pick(tostring(item.label)) else p:pick(nil) break end
      if item.close == false and p:list() then p:pick(nil) end
    elseif dialog and dialog.rows then p:answer(not refuse and filled(dialog.rows) or nil)
    elseif dialog then p:confirm(not refuse)
    elseif qbPage(p, 'qb-menu', since) then
      local rows, open = {}, qbPage(p, 'qb-menu', since)
      for i, r in ipairs(open) do if not (r.isMenuHeader or r.disabled) then rows[#rows + 1] = i end end
      if level == 1 then first = #rows end
      since = #p.realm.nuiMessages
      local n = rows[level == 1 and pick or 1]
      if n then p:nui('clickedButton', n, 'qb-menu') else p:nui('closeMenu', {}, 'qb-menu') break end
    elseif qbPage(p, 'qb-input', since) then
      local form, open = {}, qbPage(p, 'qb-input', since)
      since = #p.realm.nuiMessages
      for _, r in ipairs(open.inputs or {}) do form[r.name or '?'] = r.type == 'number' and '1' or r.options and r.options[1] and r.options[1].value or 'test' end
      if refuse then p:nui('closeMenu', {}, 'qb-input') else p:nui('buttonSubmit', { data = form }, 'qb-input') end
    elseif p:progress() then
      for _ = 1, 120 do if not p:progress() then break end sim:advance(500) end
      if p:progress() then break end
    elseif p.realm.oxPage and p.realm.oxPage.skill then p:skillCheck(not refuse)
    else break end
    sim:advance(150)
  end
  for _ = 1, 3 do -- Escape on what is still open
    local dialog = p:dialog()
    if p:menu() then p:closeMenu() elseif p:list() then p:pick(nil) elseif dialog and dialog.rows then p:answer(nil) elseif dialog then p:confirm(false) else break end
    sim:advance(150)
  end
  return first
end

return pages
