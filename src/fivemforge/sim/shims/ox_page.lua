--[[
  Plays the part of the player in front of ox_lib's and ox_target's page: menus, dialogs, progress bars, skill checks,
  notifications and target options. The Lua side of both resources is the genuine one; only the browser is replaced.
  A progress bar ends by itself after its duration.
]]
local _, api = ...
local Player = api.Player

local function page(p)
  local realm = p.realm
  realm.oxPage = realm.oxPage or { notices = {} }
  return realm.oxPage
end

local on = {
  showContext = function(s, d) s.menu = d end,
  hideContext = function(s) s.menu = nil end,
  setMenu = function(s, d) s.list = d end,
  closeMenu = function(s) s.list = nil end,
  openDialog = function(s, d) s.dialog = d end,
  closeInputDialog = function(s) s.dialog = nil end,
  sendAlert = function(s, d) s.alert = d end,
  closeAlertDialog = function(s) s.alert = nil end,
  startSkillCheck = function(s, d) s.skill = d end,
  skillCheckCancel = function(s) s.skill = nil end,
  textUi = function(s, d) s.textUI = d.text end,
  textUiHide = function(s) s.textUI = nil end,
  notify = function(s, d) s.notices[#s.notices + 1] = { title = d.title, text = d.description, type = d.type } end,
  progressCancel = function(s) s.progress = nil end,
}

local function post(p, name, data) p:nui(name, data, 'ox_lib') p.sim:advance(p.sim.world.latency * 2) return p end

-- ox_lib notifications this player saw: { { title, text, type } .. }
function Player:notices() return page(self).notices end
-- The [E] text on the screen, or nil.
function Player:textUI() return page(self).textUI end
-- The open context menu { title, options }, or nil.
function Player:menu() return page(self).menu end
-- The open input dialog { heading, rows } or alert dialog { header, content }, or nil.
function Player:dialog() local s = page(self) return s.dialog or s.alert end
-- The label of the running progress bar, or nil.
function Player:progress() return page(self).progress end

-- Click the option of the open menu whose title is, or contains, `title`.
function Player:choose(title)
  local menu = page(self).menu
  if not menu then error('no ox_lib menu is open', 2) end
  local hit, titles = nil, {}
  for k, o in pairs(menu.options) do
    titles[#titles + 1] = tostring(o.title or k)
    if o.title == title then hit = k break end
    if not hit and tostring(o.title or k):find(title, 1, true) then hit = k end
  end
  local option = hit and menu.options[hit]
  if not option then table.sort(titles) error(('the menu %q has no option %q: %s'):format(menu.title or '', title, table.concat(titles, ', ')), 2) end
  if option.disabled or option.readOnly then error(('the option %q is disabled'):format(option.title or hit), 2) end
  if option.menu then return post(self, 'openContext', { id = option.menu }) end
  return post(self, 'clickContext', type(hit) == 'number' and tostring(hit - 1) or hit)
end
-- Close the open menu with Escape.
function Player:closeMenu() page(self).menu = nil return post(self, 'closeContext') end

-- The open list menu of lib.showMenu { title, items }, or nil. p:pick('Sultan') presses Enter on an entry, p:pick(nil) closes it.
function Player:list() return page(self).list end
function Player:pick(label)
  local list = page(self).list
  if not list then error('no ox_lib list menu is open', 2) end
  local labels = {}
  for i, o in ipairs(list.items) do
    labels[i] = tostring(o.label)
    if label and labels[i]:find(label, 1, true) then
      if o.close ~= false then page(self).list = nil end
      return post(self, 'confirmSelected', { i - 1, o.values and (o.defaultIndex or 1) - 1 or nil })
    end
  end
  if label then error(('the menu %q has no entry %q: %s'):format(list.title or '', label, table.concat(labels, ', ')), 2) end
  page(self).list = nil
  return post(self, 'closeMenu')
end

-- Fill in the open input dialog: p:answer({ 5, 'text' }); without values it is cancelled.
function Player:answer(values)
  local s = page(self)
  if not s.dialog then error('no ox_lib input dialog is open', 2) end
  s.dialog = nil
  if values then return post(self, 'inputData', values) end
  self:eval('ox_lib', 'lib.closeInputDialog()')
  self.sim:advance(self.sim.world.latency * 2)
  return self
end
-- Press Confirm (or Cancel with false) in the open alert dialog.
function Player:confirm(yes)
  local s = page(self)
  if not s.alert then error('no ox_lib alert dialog is open', 2) end
  s.alert = nil
  return post(self, 'closeAlert', yes == false and 'cancel' or 'confirm')
end
-- End the running skill check, won unless `won` is false.
function Player:skillCheck(won)
  local s = page(self)
  if not s.skill then error('no ox_lib skill check is running', 2) end
  s.skill = nil
  return post(self, 'skillCheckOver', won ~= false)
end

-- Hold the key of ox_target or qb-target while looking at `entity`, or at what stands in front of the player. Returns the options the page
-- shows as { { label, pick } }, and a function that lets the key go.
local function aim(self, entity)
  local sim, w, realm = self.sim, self.sim.world, self.realm
  local ox = realm.byName.ox_target ~= nil
  if not ox and not realm.byName['qb-target'] then error('neither ox_target nor qb-target is running', 3) end
  local mocks, before = w.mocks.client, {}
  local function reply()
    local at = entity and entity.pos or realm.ped.pos
    local hit = entity and w:handle(realm, entity) or 0
    return at, hit
  end
  local function put(native, fn) before[native] = mocks[native] or false mocks[native] = fn end
  put('GetShapeTestResultIncludingMaterial', function() local at, hit = reply() return 2, true, vector3(at.x, at.y, at.z), vector3(0, 0, 1), 0, hit end)
  if not ox then put('GetShapeTestResult', function() local at, hit = reply() return 2, true, vector3(at.x, at.y, at.z), vector3(0, 0, 1), hit end) end
  local command = ox and 'ox_target' or 'playerTarget'
  local first = #realm.nuiMessages + 1
  w:command(realm, self.id, '+' .. command)
  sim:advance(400)
  local shown, rows = nil, {}
  for i = first, #realm.nuiMessages do
    local d = realm.nuiMessages[i].data
    if d.event == 'setTarget' then shown = d elseif d.event == 'leftTarget' then shown = nil
    elseif d.response == 'foundTarget' then shown = { qb = d.options } elseif d.response == 'leftTarget' or d.response == 'closeTarget' then shown = nil end
  end
  local function look(list, group, zone)
    for i, o in ipairs(list or {}) do if not o.hide then rows[#rows + 1] = { label = tostring(o.label), pick = { group, i, zone } } end end
  end
  for group, list in pairs(shown and shown.options or {}) do if type(list) == 'table' then look(list, group) end end
  for zone, list in ipairs(shown and shown.zones or {}) do look(list, '', zone) end
  for slot, o in pairs(shown and shown.qb or {}) do rows[#rows + 1] = { label = tostring(o.label), pick = tonumber(slot) } end
  return rows, function(pick)
    if ox then
      if pick then self:nui('select', pick, 'ox_target') end
      w:command(realm, self.id, '-ox_target')
    else
      w:command(realm, self.id, '-playerTarget')
      if pick then self:nui('selectTarget', pick, 'qb-target') end
    end
    sim:advance(w.latency * 2 + 100)
    for native, fn in pairs(before) do mocks[native] = fn or nil end
  end
end

-- Hold the target key while looking at what stands in front of the player (or at `entity`) and click the option `label`.
function Player:target(label, entity)
  local rows, let = aim(self, entity)
  local hit, labels = nil, {}
  for _, r in ipairs(rows) do
    labels[#labels + 1] = r.label
    if r.label == label or not hit and r.label:find(label, 1, true) then hit = r end
  end
  let(hit and hit.pick)
  if not hit then error(('the target offers no option %q here%s'):format(label, #labels > 0 and ': ' .. table.concat(labels, ', ') or ''), 2) end
  return self
end
-- The labels of the target options at this place, or on `entity`.
function Player:targets(entity)
  local rows, let = aim(self, entity)
  let()
  local labels = {}
  for i, r in ipairs(rows) do labels[i] = r.label end
  table.sort(labels)
  return labels
end

return function(w)
  w.onNuiMessage = function(res, message)
    if type(message) ~= 'table' or res.name ~= 'ox_lib' then return end
    local s, d = page({ realm = res.realm }), message.data or {}
    if on[message.action] then on[message.action](s, d) end
    if (message.action == 'progress' or message.action == 'circleProgress') and w.plan.page ~= 'ox_lib' then
      local run = {}
      s.progress, s.run = d.label or true, run
      w:send({ run = function()
        if s.run ~= run or not s.progress or res.status == 'stopped' then return end
        s.progress = nil
        local cb = res.realm.nuiCallbacks['ox_lib/progressComplete']
        if cb then w:dispatch(res.realm, '__cfx_nui:progressComplete', msgpack.pack_args({}, api.World.ref(function() end)), '', res) end
      end }, d.duration + 200)
    end
  end
end
