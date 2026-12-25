--[[
  The framework helpers of frameworks.lua (p:login, p:money, p:setJob, p:give, jobs = ...) for ND_Core and ox_core.
  Loaded after frameworks.lua; every other framework goes on to the function found there.
]]
local _, api = ...
local Sim, Player = api.Sim, api.Player

local ND, OX = 'NDCore.getPlayer(...)', 'exports.ox_core:CallPlayer(...)'

local base = Sim.framework
function Sim:framework()
  local running = self.world.server.byName
  return base(self) or running.ND_Core and 'nd' or running.ox_core and 'ox' or nil
end

local function on(name, nd, ox)
  local other = Player[name]
  Player[name] = function(self, ...)
    local fw = self.sim:framework()
    if fw == 'nd' then return nd(self, ...) elseif fw == 'ox' then return ox(self, ...) end
    return other(self, ...)
  end
end

local function nd(self, code, ...) return self.sim:eval('ND_Core', ND .. code, self.id, ...) end
local function ox(self, ...) return self.sim:export('ox_core', 'CallPlayer', self.id, ...) end
local function settle(self) self.sim:advance(self.sim.world.latency) return self end

on('character', function(self) return self.sim:eval('ND_Core', 'local p = NDCore.getPlayer(...) return p and p.id', self.id) end,
  function(self)
    local p = self.sim:export('ox_core', 'GetPlayer', self.id)
    return p and p.charId
  end)

local function grants(self, opts)
  local sim = self.sim
  sim:waitFor(function() return self:character() end, 10000)
  if sim.world.server.byName.ox_inventory then
    sim:waitFor(function() return sim:export('ox_inventory', 'GetInventory', self.id) end, 10000)
  end
  sim:advance(500)
  if opts.job then self:setJob(opts.job, opts.grade, opts.duty) end
  for _, account in ipairs({ 'cash', 'bank' }) do if opts[account] then self:setMoney(account, opts[account]) end end
  for item, count in pairs(opts.items or {}) do self:give(item, count) end
  return self
end

on('login', function(self, opts)
  opts = opts or {}
  if self.refused then error(('player %d was refused by the server: %s'):format(self.id, tostring(self.refused)), 3) end
  if not self:character() then
    self.sim:waitFor(function() return self.sim:eval('ND_Core', 'PlayersInfo[...] and PlayersInfo[...].userId', self.id) end, 10000)
    self.sim:eval('ND_Core', [[local src, first, last = ...
      local c = NDCore.newCharacter(src, { firstname = first, lastname = last, dob = '1990-01-01', gender = 'Male' })
      NDCore.setActiveCharacter(src, c.id)]], self.id, opts.first or 'Test', opts.last or ('Player%d'):format(self.id))
  end
  return grants(self, opts)
end, function(self, opts)
  opts = opts or {}
  if self.refused then error(('player %d was refused by the server: %s'):format(self.id, tostring(self.refused)), 3) end
  if not self:character() then
    self.sim:waitFor(function() return self.sim:export('ox_core', 'GetPlayer', self.id) end, 10000)
    self:emit('ox:setActiveCharacter', { firstName = opts.first or 'Test', lastName = opts.last or ('Player%d'):format(self.id), gender = 'male', date = 631152000000 })
  end
  return grants(self, opts)
end)

on('logout', function(self) nd(self, '.unload()') self.sim:advance(500) return self end,
  function(self) ox(self, 'logout', true) self.sim:advance(500) return self end)

local function bank(self)
  local account = self.sim:export('ox_core', 'GetCharacterAccount', self:character())
  return account.accountId
end

on('money', function(self, account) return nd(self, '.getData(select(2, ...))', account or 'cash') end,
  function(self, account)
    if account ~= 'bank' then return self:items('money') end
    return self.sim:export('ox_core', 'CallAccount', bank(self), 'get', 'balance')
  end)

on('setMoney', function(self, account, amount) nd(self, '.setData(select(2, ...))', account, amount, 'test') return settle(self) end,
  function(self, account, amount)
    local now = self:money(account)
    if account ~= 'bank' then
      if amount ~= now then self.sim:export('ox_inventory', amount > now and 'AddItem' or 'RemoveItem', self.id, 'money', math.abs(amount - now)) end
    elseif amount ~= now then
      self.sim:export('ox_core', 'CallAccount', bank(self), amount > now and 'addBalance' or 'removeBalance', { amount = math.abs(amount - now), message = 'test' })
    end
    return settle(self)
  end)

on('job', function(self)
  local name, g = self.sim:eval('ND_Core', ND .. '.getJob()', self.id)
  return name and { name = name, grade = g.rank, duty = true, boss = g.isBoss == true }
end, function(self)
  local got = ox(self, 'getGroupByType', 'job')
  if not got then return nil end
  local group = self.sim:global('group.' .. got[1]) or {}
  return { name = got[1], grade = got[2], duty = ox(self, 'get', 'activeGroup') == got[1], boss = (group.accountRoles or {})[tostring(got[2])] == 'owner' }
end)

local function checked(self, name, grade)
  settle(self)
  local now = self:job()
  if not now or now.name ~= name or now.grade ~= grade then error(('the framework has no job %s with grade %s; add one under a new name with Sim.new{ jobs = ... }'):format(name, grade), 3) end
  return self
end
-- Grades start at 1 here, at 0 on the other frameworks.
on('setJob', function(self, name, grade) nd(self, '.setJob(select(2, ...))', name, grade or 1) return checked(self, name, grade or 1) end,
  function(self, name, grade, duty)
    ox(self, 'setGroup', name, grade or 1)
    ox(self, 'setActiveGroup', duty ~= false and name or nil)
    return checked(self, name, grade or 1)
  end)

local function count(self, name) return self.sim:export('ox_inventory', 'GetItemCount', self.id, name) or 0 end
on('items', count, count)
local function give(self, name, n, metadata)
  local before = count(self, name)
  self.sim:export('ox_inventory', 'AddItem', self.id, name, n or 1, metadata)
  settle(self)
  if count(self, name) <= before then error(('%s was not added: unknown item or no room; add unknown items with Sim.new{ items = { %q } }'):format(name, name), 2) end
  return self
end
on('give', give, give)

Sim.addJob = {
  nd = function(sim, name, grades)
    local ranks = {}
    for i, g in ipairs(grades) do ranks[i] = { label = g, weight = i, isBoss = i == #grades } end
    sim:eval('ND_Core', 'NDCore.createNewGroup(...)', name, name:sub(1, 1):upper() .. name:sub(2), true, ranks)
  end,
  ox = function(sim, name, grades)
    local list = {}
    for i, g in ipairs(grades) do list[i] = { label = g, accountRole = i == #grades and 'owner' or nil } end
    sim:export('ox_core', 'CreateGroup', { name = name, label = name:sub(1, 1):upper() .. name:sub(2), type = 'job', grades = list, hasAccount = true })
  end,
}

-- Using an item that nobody handles does nothing in the game, without a word. A spec should hear why.
local function nobody(self, name, running)
  local function say(why) self.sim.world:note('warnings', { where = 'client' .. self.id, message = ('p:use(%q) did nothing: %s'):format(name, why) }) end
  if not (running.ox_inventory or running['qb-inventory'] or running.es_extended) then return end
  if (running.ox_inventory and count(self, name) or self:items(name)) == 0 then return say('the player has none, p:give() first') end
  if not running.ox_inventory or running.es_extended or running.qbx_core then return end -- these cores keep their own list of usable items
  local row = self.sim:eval('ox_inventory', [[local i = exports.ox_inventory:Items(...)
    return i and (i.cb or i.weapon or i.ammo or i.component or i.tint or i.export or i.event or i.client and (i.client.export or i.client.event or i.client.status)) and true or false]], name)
  local mine = self:eval('ox_inventory', [[local i = exports.ox_inventory:Items(...)
    return i and (i.export or i.client and (i.client.export or i.client.event or i.client.status)) and true or false]], name)
  if row or mine then return end
  say(('its line in ox_inventory/data/items.lua names no script. In a test: Sim.new({ items = { { name = %q, ox = "server = { export = \'<resource>.<export>\' }" } } })'):format(name))
end

-- The player uses an item from the inventory, the way the inventory's own client script does it.
function Player:use(name)
  local running = self.sim.world.server.byName
  nobody(self, name, running)
  if running.ox_inventory then
    local slot = self.sim:export('ox_inventory', 'GetSlotIdWithItem', self.id, name)
    if not self:eval('ox_inventory', 'PlayerData.loaded') then self:nui('uiLoaded', {}, 'ox_inventory') self.sim:advance(200) end -- its page says so
    if slot then self:trigger('ox_inventory:item', { name = name, slot = slot }, nil, true) end
  elseif running['qb-inventory'] then
    local item = self.sim:export('qb-inventory', 'GetItemByName', self.id, name)
    if item then self:emit('qb-inventory:server:useItem', { slot = item.slot, name = name, type = item.type }) end
  elseif running.es_extended then
    self:emit('esx:useItem', name)
  end
  self.sim:advance(1000)
  return self
end

return function(w)
  w.files = w.files or {}
  -- With an empty nd_groups table ND_Core reads _config/groups.json and raises an error without it. It asks inside MySQL.ready, so ox_lib looks in oxmysql.
  w.files['oxmysql/_config/groups.json'] = '{}'
  w.onReady = w.onReady or {}
  table.insert(w.onReady, 1, function(sim) -- before jobs are added: ND_Core creates its tables 300 ms after the start
    if sim:framework() == 'nd' then sim:waitFor(function() return sim:eval('ND_Core', 'next(Config.groups) ~= nil or #MySQL.query.await("SELECT name FROM nd_groups") >= 0') end, 10000) end
  end)
end
