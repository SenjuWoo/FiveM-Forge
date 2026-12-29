--[[
  The framework helpers of frameworks.lua (p:login, p:money, p:setJob, p:give, jobs = ...) for a core made with
  `fivemforge new framework`, whatever it is called. Items are those of ox_inventory with the bridge of that core.
]]
local _, api = ...
local Sim, Player = api.Sim, api.Player

-- The resource with the public API of the template.
local function core(sim)
  for _, res in ipairs(sim.world.server.resources) do
    local mark = '__cfx_export_' .. res.name .. '_'
    if res.handlers[mark .. 'registerGroup'] and res.handlers[mark .. 'getCharId'] then return res.name end
  end
end

local base = Sim.framework
function Sim:framework() return base(self) or core(self) and 'own' or nil end

local function call(self, name, ...) return self.sim:export(core(self.sim), name, self.id, ...) end
local function settle(self) self.sim:advance(self.sim.world.latency) return self end

local own = {}

function own:character() return call(self, 'getCharId') end

function own:login(opts)
  opts = opts or {}
  Sim.loginOptions(opts)
  local sim, name = self.sim, core(self.sim)
  if self.refused then error(('player %d was refused by the server: %s'):format(self.id, tostring(self.refused)), 3) end
  if not self:character() then
    self:callback(name .. ':enter')
    local letter = string.char(64 + (self.id - 1) % 26 + 1)
    local _, id = self:callback(name .. ':create', { firstName = opts.first or 'Test', lastName = opts.last or 'Player ' .. letter, birthDate = '1990-01-01', gender = 'male' })
    if self:eval(name, 'Selection ~= nil') then -- through its page, so that the character screen closes
      self:nui('ready', nil, name)
      self:nui('play', id, name)
    else
      self:callback(name .. ':select', id)
    end
    sim:waitFor(function() return self:character() end, 10000)
    if sim.world.server.byName.ox_inventory then
      sim:waitFor(function() return sim:export('ox_inventory', 'GetInventory', self.id) end, 10000)
    end
    sim:advance(3000)
  end
  if opts.job then self:setJob(opts.job, opts.grade, opts.duty) end
  for _, account in ipairs({ 'cash', 'bank' }) do if opts[account] then self:setMoney(account, opts[account]) end end
  for item, count in pairs(opts.items or {}) do self:give(item, count) end
  return self
end

function own:logout() call(self, 'logout') self.sim:advance(500) return self end

function own:money(account) return account == 'black' and self:items('black_money') or call(self, 'getMoney', account or 'cash') end

function own:setMoney(account, amount)
  local change = amount - self:money(account)
  if change ~= 0 then call(self, change > 0 and 'addMoney' or 'removeMoney', account, math.abs(change), 'test') end
  return settle(self)
end

-- The job of the type `job`, the one on duty first. Grades start at 1.
function own:job()
  local name, job
  for key, group in pairs(call(self, 'getGroups')) do
    if group.type == 'job' and (not job or group.active) then name, job = key, group end
  end
  return job and { name = name, grade = job.grade, duty = job.active, boss = call(self, 'hasPermission', name, 'withdraw') } or nil
end

-- One job at a time, as on the other frameworks; 'unemployed' is none here.
function own:setJob(name, grade, duty)
  local now = self:job()
  if now and now.name ~= name then call(self, 'setGroup', now.name, 0) end
  if name == 'unemployed' then return settle(self) end
  local ok, why = call(self, 'setGroup', name, grade or 1)
  if not ok then error(('the framework has no job %s with grade %s (%s); add one under a new name with Sim.new{ jobs = ... }'):format(name, grade or 1, why), 3) end
  call(self, 'setDuty', name, duty ~= false)
  return settle(self)
end

for name, fn in pairs(own) do
  local other = Player[name]
  Player[name] = function(self, ...)
    if self.sim:framework() == 'own' then return fn(self, ...) end
    return other(self, ...)
  end
end

Sim.addJob.own = function(sim, name, grades)
  local list = {}
  for i, g in ipairs(grades) do list[i] = { label = g, permissions = i == #grades and { 'withdraw' } or nil } end
  sim:export(core(sim), 'registerGroup', name, { label = name:sub(1, 1):upper() .. name:sub(2), type = 'job', grades = list })
end
