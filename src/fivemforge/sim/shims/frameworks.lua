--[[
  Framework helpers for specs. They drive the genuine ESX, QBCore or Qbox code that runs in the simulation, so a
  spec can say `p:login{ job = 'police', cash = 500 }` and stay the same on every framework.

  Sim.new{ items = { 'iron', { name = 'gold', label = 'Gold', weight = 50 } }, jobs = { miner = { 'Recruit', 'Boss' } } }
    adds items and jobs the framework does not ship; the last grade of a new job is the boss. A job that exists stays as it is.
    An item may have `ox = "server = { export = 'myres.use' }"`: more fields for its line in ox_inventory/data/items.lua.
]]
local World, api = ...
local Sim, Player = api.Sim, api.Player

local CORES = { { 'qbx_core', 'qbox' }, { 'es_extended', 'esx' }, { 'qb-core', 'qbcore' } }
local MONEY = { esx = { cash = 'money', bank = 'bank', black = 'black_money' } }
local QB, ESX = 'QBCore.Functions.GetPlayer(...)', 'ESX.GetPlayerFromId(...)'

local function running(sim, name) return sim.world.server.byName[name] ~= nil end

-- 'esx', 'qbcore', 'qbox' or nil: the framework core that is started right now.
function Sim:framework()
  for _, c in ipairs(CORES) do if running(self, c[1]) then return c[2] end end
end

local function need(sim, what)
  local fw = sim:framework()
  if not fw then error(what .. ' needs a framework: run `fivemforge test <path> --framework esx|qbcore|qbox|ox`; a script for a core of your own needs its server: `fivemforge test <server>/resources/<script>`', 3) end
  return fw
end

-- ---- characters ------------------------------------------------------------------------------------------------

local function loadedId(p)
  local fw, sim = p.sim:framework(), p.sim
  if fw == 'esx' then return sim:eval('es_extended', 'local x = ESX.GetPlayerFromId(...) return x and x.identifier', p.id) end
  if fw == 'qbcore' then return sim:eval('qb-core', ('local x = %s return x and x.PlayerData.citizenid'):format(QB), p.id) end
  if fw == 'qbox' then return sim:eval('qbx_core', 'QBX.Players[...] and QBX.Players[...].PlayerData.citizenid', p.id) end
end

-- The id the framework saves this character under (identifier or citizenid), or nil while none is loaded.
function Player:character() return loadedId(self) end

local GRANTS = { 'job', 'cash', 'bank', 'black', 'items' }

local OPTIONS = { first = true, last = true, job = true, grade = true, duty = true, cash = true, bank = true, black = true, items = true }

-- A misspelt option would leave the player poor and the test green for the wrong reason.
function Sim.loginOptions(opts)
  for k in pairs(opts) do
    if not OPTIONS[k] then
      error(('p:login does not know %q: first, last, job, grade, duty, cash, bank, black, items%s'):format(tostring(k),
        k == 'money' and '. Money is cash = 500, bank = 1000' or ''), 3)
    end
  end
end

-- Load a new character the way the multicharacter screen does, then give it a job, money and items:
-- p:login{ first = 'Ann', last = 'Lee', job = 'police', grade = 2, duty = true, cash = 500, bank = 0, items = { bread = 2 } }
-- Without a framework it does nothing, so a spec for a bridge can call it always.
function Player:login(opts)
  opts = opts or {}
  Sim.loginOptions(opts)
  local sim, fw = self.sim, self.sim:framework()
  if self.refused then error(('player %d was refused by the server: %s'):format(self.id, tostring(self.refused)), 2) end
  if not fw then
    for _, k in ipairs(GRANTS) do if opts[k] ~= nil then need(sim, ('p:login{ %s = ... }'):format(k)) end end
    return self
  end
  if not loadedId(self) then
    local char = { cid = 1, charinfo = { firstname = opts.first or 'Test', lastname = opts.last or ('Player%d'):format(self.id),
      birthdate = '1990-01-01', gender = 0, nationality = 'USA' } }
    if fw == 'qbcore' then
      sim:eval('qb-core', 'QBCore.Player.Login(...)', self.id, false, char)
      self:emit('QBCore:Server:OnPlayerLoaded')
    elseif fw == 'qbox' then
      for _ = 1, 100 do if self:menu() then break end sim:advance(50) end -- its character screen moves the ped until the menu is up
      if self:menu() then self:closeMenu():eval('qbx_core', 'NetworkEndTutorialSession() FreezeEntityPosition(cache.ped, false) DoScreenFadeIn(0)') end
      sim:eval('qbx_core', 'Login(...)', self.id, nil, char)
      self:emit('QBCore:Server:OnPlayerLoaded')
      self:trigger('QBCore:Client:OnPlayerLoaded')
    end
    sim:waitFor(function() return loadedId(self) end, 10000)
    if running(sim, 'ox_inventory') then
      sim:waitFor(function() return sim:export('ox_inventory', 'GetInventory', self.id) end, 10000)
    end
    if fw == 'esx' then -- what esx_identity and the spawn on the client do; ESX saves nobody who has not spawned
      sim:eval('es_extended', ESX .. '.setName(select(2, ...))', self.id, ('%s %s'):format(char.charinfo.firstname, char.charinfo.lastname))
      sim:sql('UPDATE users SET firstname = ?, lastname = ? WHERE identifier = ?', { char.charinfo.firstname, char.charinfo.lastname, loadedId(self) })
      self:emit('esx:onPlayerSpawn')
    end
    sim:advance(500)
  end
  if opts.job then self:setJob(opts.job, opts.grade or 0, opts.duty) end
  for _, account in ipairs({ 'cash', 'bank', 'black' }) do if opts[account] then self:setMoney(account, opts[account]) end end
  for item, count in pairs(opts.items or {}) do self:give(item, count) end
  return self
end

function Player:logout()
  local fw = need(self.sim, 'p:logout()')
  if fw == 'esx' then self.sim:trigger('esx:playerLogout', self.id)
  elseif fw == 'qbcore' then self.sim:eval('qb-core', 'QBCore.Player.Logout(...)', self.id)
  else self.sim:eval('qbx_core', 'Logout(...)', self.id) end
  self.sim:advance(500)
  return self
end

-- ---- money, jobs, items --------------------------------------------------------------------------------------------

-- p:money('cash' | 'bank' | 'black') as the framework stores it.
function Player:money(account)
  local fw = need(self.sim, 'p:money()')
  account = account or 'cash'
  if fw == 'esx' then return self.sim:eval('es_extended', ESX .. '.getAccount(select(2, ...)).money', self.id, MONEY.esx[account] or account) end
  if account == 'black' then return self:items(fw == 'qbox' and 'black_money' or 'markedbills') end
  if fw == 'qbcore' then return self.sim:eval('qb-core', QB .. '.Functions.GetMoney(select(2, ...))', self.id, account) end
  return self.sim:export('qbx_core', 'GetMoney', self.id, account)
end

function Player:setMoney(account, amount)
  local fw = need(self.sim, 'p:setMoney()')
  if fw == 'esx' then self.sim:eval('es_extended', ESX .. '.setAccountMoney(select(2, ...))', self.id, MONEY.esx[account] or account, amount, 'test')
  elseif account == 'black' then self:give(fw == 'qbox' and 'black_money' or 'markedbills', amount)
  elseif fw == 'qbcore' then self.sim:eval('qb-core', QB .. '.Functions.SetMoney(select(2, ...))', self.id, account, amount, 'test')
  else self.sim:export('qbx_core', 'SetMoney', self.id, account, amount, 'test') end
  self.sim:advance(self.sim.world.latency)
  return self
end

-- { name, grade, duty, boss }
function Player:job()
  local fw = need(self.sim, 'p:job()')
  if fw == 'esx' then
    local j = self.sim:eval('es_extended', ESX .. '.getJob()', self.id)
    return { name = j.name, grade = j.grade, duty = j.onDuty ~= false, boss = j.grade_name == 'boss' }
  end
  local j = fw == 'qbcore' and self.sim:eval('qb-core', QB .. '.PlayerData.job', self.id) or self.sim:eval('qbx_core', 'QBX.Players[...].PlayerData.job', self.id)
  return { name = j.name, grade = tonumber(j.grade.level), duty = j.onduty == true, boss = j.isboss == true }
end

function Player:setJob(name, grade, duty)
  local fw, sim = need(self.sim, 'p:setJob()'), self.sim
  if duty == nil then duty = true end
  if fw == 'esx' then sim:eval('es_extended', ESX .. '.setJob(select(2, ...))', self.id, name, grade or 0, duty)
  elseif fw == 'qbcore' then
    sim:eval('qb-core', QB .. '.Functions.SetJob(select(2, ...))', self.id, name, grade or 0)
    sim:eval('qb-core', QB .. '.Functions.SetJobDuty(select(2, ...))', self.id, duty)
  else
    sim:export('qbx_core', 'SetJob', self.id, name, grade or 0)
    sim:export('qbx_core', 'SetJobDuty', self.id, duty)
  end
  sim:advance(sim.world.latency)
  local now = self:job()
  if now.name ~= name or now.grade ~= (grade or 0) then error(('the framework has no job %s with grade %s; add one under a new name with Sim.new{ jobs = ... }'):format(name, grade or 0), 2) end
  return self
end

-- p:items('bread') is the number of that item the character carries.
function Player:items(name)
  local fw, sim = need(self.sim, 'p:items()'), self.sim
  if running(sim, 'ox_inventory') then return sim:export('ox_inventory', 'GetItemCount', self.id, name) or 0 end
  if fw == 'esx' then return sim:eval('es_extended', ('local i = %s.getInventoryItem(select(2, ...)) return i and i.count or 0'):format(ESX), self.id, name) end
  return sim:export('qb-inventory', 'GetItemCount', self.id, name) or 0
end

function Player:give(name, count, metadata)
  local fw, sim = need(self.sim, 'p:give()'), self.sim
  local before = self:items(name)
  if running(sim, 'ox_inventory') then sim:export('ox_inventory', 'AddItem', self.id, name, count or 1, metadata)
  elseif fw == 'esx' then sim:eval('es_extended', ESX .. '.addInventoryItem(select(2, ...))', self.id, name, count or 1)
  else sim:export('qb-inventory', 'AddItem', self.id, name, count or 1, false, metadata, 'test') end
  sim:advance(sim.world.latency)
  if self:items(name) <= before then error(('%s was not added: unknown item or no room; add unknown items with Sim.new{ items = { %q } }'):format(name, name), 2) end
  return self
end

-- ---- server callbacks -------------------------------------------------------------------------------------------------

local function registered(w, event)
  for _, res in ipairs(w.server.resources) do if res.handlers[event] then return true end end
end

-- Send the same net event, or the same ox_lib or ESX callback, `count` times within one tick. 50 a second is the server's limit.
function Player:flood(count, name, ...)
  local w, event, args = self.sim.world, name, table.pack(...)
  for _, prefix in ipairs({ '__ox_cb_', '__xLib_cb_' }) do
    if registered(w, prefix .. name) then event, args = prefix .. name, table.pack('fivemforge_test', 'flood', ...) end
  end
  if not registered(w, event) then error(('no net event or callback %q is registered'):format(name), 2) end
  local payload = World.packArgs(table.unpack(args, 1, args.n))
  for _ = 1, count do w:toServer(self.realm, event, payload, 'raw') end
  self.sim:advance(w.latency * 2 + 500)
  for u = #w.unhandled, 1, -1 do if w.unhandled[u].name:find('_cb_fivemforge_test$') then table.remove(w.unhandled, u) end end
  return self
end

-- Asks a server callback of ox_lib, ESX or QBCore the way a modified client would, with exactly these arguments, and does not wait for the
-- answer. Returns the event that brings it and its first value.
function Player:ask(name, ...)
  local sim, w = self.sim, self.sim.world
  local reply, first, args
  for _, prefix in ipairs({ '__ox_cb_', '__xLib_cb_' }) do
    if registered(w, prefix .. name) then
      w.callbackKey = (w.callbackKey or 0) + 1
      first = ('%s:%d'):format(name, w.callbackKey)
      reply, args = prefix .. 'fivemforge_test', table.pack('fivemforge_test', first, ...)
      self:emit(prefix .. name, table.unpack(args, 1, args.n))
    end
  end
  if not reply and running(sim, 'qb-core') and sim:eval('qb-core', 'QBCore.ServerCallbacks[...] ~= nil', name) then
    reply, first = 'QBCore:Client:TriggerCallback', name
    self:emit('QBCore:Server:TriggerCallback', name, ...)
  end
  if not reply then error(('no server callback %q is registered'):format(name), 2) end
  return reply, first
end

-- The same, and returns what the server answers.
function Player:callback(name, ...)
  local sim, w = self.sim, self.sim.world
  local reply, first = self:ask(name, ...)
  local seen = #self:received(reply)
  for _ = 1, 400 do
    local list = self:received(reply)
    for i = #list, 1, -1 do
      if list[i][1] == first and (reply ~= 'QBCore:Client:TriggerCallback' or i >= seen) then
        sim:advance(w.latency)
        for u = #w.unhandled, 1, -1 do if w.unhandled[u].name == reply then table.remove(w.unhandled, u) end end
        return table.unpack(list[i], 2, 12)
      end
    end
    if self.realm.gone then return nil end
    sim:advance(50)
  end
  error(('the server callback %q did not answer within 20 s of virtual time'):format(name), 2)
end

-- ---- items and jobs for one test ------------------------------------------------------------------------------------------

local function itemRow(k, v)
  if type(v) == 'string' then v = { name = v } end
  local name = v.name or k
  return { name = name, label = v.label or name:sub(1, 1):upper() .. name:sub(2), weight = v.weight or 1, ox = v.ox }
end

local HAS_JOB = {
  esx = function(sim, name) return sim:eval('es_extended', 'ESX.Jobs[...] ~= nil', name) end,
  qbcore = function(sim, name) return sim:eval('qb-core', 'QBCore.Shared.Jobs[...] ~= nil', name) end,
  qbox = function(sim, name) return sim:eval('qbx_core', 'GetJob(...) ~= nil', name) end,
  ox = function(sim, name) return sim:global('group.' .. name) ~= nil end,
}

local function addJob(sim, name, grades)
  local fw = sim:framework()
  if HAS_JOB[fw] and HAS_JOB[fw](sim, name) then return end
  local more = Sim.addJob and Sim.addJob[fw] -- frameworks_nd_ox.lua
  if more then return more(sim, name, grades) end
  local label = name:sub(1, 1):upper() .. name:sub(2)
  if fw == 'esx' then
    local list = {}
    for i, g in ipairs(grades) do list[i] = { grade = i - 1, name = i == #grades and 'boss' or g:lower(), label = g, salary = 0 } end
    sim:eval('es_extended', 'ESX.CreateJob(...)', name, label, list)
    sim:eval('es_extended', 'ESX.RefreshJobs()')
    return
  end
  local map = {}
  for i, g in ipairs(grades) do map[fw == 'qbox' and i - 1 or tostring(i - 1)] = { name = g, payment = 0, isboss = i == #grades or nil } end
  local job = { label = label, defaultDuty = true, offDutyPay = false, grades = map }
  if fw == 'qbox' then sim:export('qbx_core', 'CreateJob', name, job) else sim:export('qb-core', 'AddJob', name, job) end
end

return function(w, opts)
  local items = {}
  for k, v in pairs(opts.items or {}) do items[#items + 1] = itemRow(k, v) end
  table.sort(items, function(a, b) return a.name < b.name end)
  if #items > 0 and w.defs.ox_inventory then
    local rows = {}
    for _, i in ipairs(items) do rows[#rows + 1] = ('[%q] = { label = %q, weight = %d%s },'):format(i.name, i.label, i.weight, i.ox and ', ' .. i.ox or '') end
    local text = World.readFile(w.defs.ox_inventory.path .. '/data/items.lua')
    w.files = w.files or {}
    w.files['ox_inventory/data/items.lua'] = text:gsub('}%s*$', function() return table.concat(rows, '\n') .. '\n}' end)
  end
  w.onReady = w.onReady or {}
  w.onReady[#w.onReady + 1] = function(sim)
    local fw = sim:framework()
    if fw == 'esx' then
      sim:waitFor(function() return sim:eval('es_extended', 'Core.DatabaseConnected and Core.JobsLoaded') end, 30000)
    end
    if #items > 0 and not w.defs.ox_inventory then
      if fw == 'esx' then sim:eval('es_extended', 'ESX.AddItems(...)', items)
      elseif fw == 'qbcore' then
        for _, i in ipairs(items) do
          sim:export('qb-core', 'AddItem', i.name, { name = i.name, label = i.label, weight = i.weight, type = 'item', image = i.name .. '.png', unique = false, useable = false, shouldClose = true, description = '' })
        end
      end
    end
    if fw then for name, grades in pairs(opts.jobs or {}) do addJob(sim, name, grades) end end
  end
end
