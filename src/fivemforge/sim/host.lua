--[[
  The simulated FiveM world: one server realm, any number of client realms, a virtual clock.
  Every resource gets its own CfxLua state per realm, exactly one FiveM runtime each. This file
  routes events, function references, state bags, commands, HTTP and players between them.
  Native behaviour is in natives.lua, the test API in api.lua.
]]
local part = ...
local World = {}
World.__index = World

local floor = math.floor

local readFile = rt.readfile
World.readFile = readFile

-- ---- function references held by the controller --------------------------------------------------------------------
-- A Lua function of the test (a mock, a deferrals callback) crosses into a resource as funcref ext 10.

local EXT_FUNCREF, EXT_ENTITY, EXT_PLAYER = 10, 41, 42
local hostRefs, hostRefId = {}, 0
local HostRef = { __ext = EXT_FUNCREF }
HostRef.__pack = function(self) return self.ref end
HostRef.__unpack = function(data) return setmetatable({ ref = data, world = HostRef.world }, HostRef) end
HostRef.__call = function(self, ...) return self.world:callRef(self.ref, ...) end
HostRef.__tostring = function(self) return 'funcref<' .. tostring(self.ref) .. '>' end
msgpack.set_string('string_compat')
msgpack.set_integer('unsigned')
msgpack.set_array('without_hole')
msgpack.setoption('empty_table_as_array', true)
json.setoption('empty_table_as_array', true)
json.setoption('with_hole', true)
msgpack.extend_clear(EXT_FUNCREF, 11, EXT_ENTITY, EXT_PLAYER)
msgpack.extend(HostRef)
local function opaque(ext, label)
  local mt = { __ext = ext }
  mt.__pack = function(self) return self.id end
  mt.__unpack = function(data) return setmetatable({ id = data, kind = label }, mt) end
  msgpack.extend(mt)
end
opaque(EXT_ENTITY, 'entity')
opaque(EXT_PLAYER, 'player')

function World.ref(fn)
  hostRefId = hostRefId + 1
  hostRefs[hostRefId] = fn
  return setmetatable({ ref = ('@host:0:%d'):format(hostRefId) }, HostRef)
end

-- Packs a value, turning functions (at any depth) into references the resources can call.
local function wrap(v, seen)
  if type(v) == 'function' then return World.ref(v) end
  if type(v) ~= 'table' or getmetatable(v) then return v end
  seen = seen or {}
  if seen[v] then return seen[v] end
  local copy = {}
  seen[v] = copy
  for k, x in pairs(v) do copy[k] = wrap(x, seen) end
  return copy
end
local function packArgs(...)
  local n, list = select('#', ...), {}
  for i = 1, n do list[i] = wrap((select(i, ...))) end
  return msgpack.pack_args(table.unpack(list, 1, n))
end
World.packArgs = packArgs
World.wrap = wrap

-- ---- world ---------------------------------------------------------------------------------------------------------
function World.new(plan)
  local w = setmetatable({
    plan = plan, clock = 0, epoch = plan.epoch or 1798761600,
    server = nil, clients = {}, realms = {}, byInstance = {}, nextInstance = 1,
    netq = {}, netseq = 0, stack = {}, log = {}, errors = {}, events = {}, http = {}, requests = {},
    mocks = { server = {}, client = {} }, stubbed = {}, calls = {}, unhandled = {}, warnings = {},
    entities = {}, nextEntity = 1, nextNet = 1, nextPlayer = 1, unowned = {}, lockdown = {}, noPopulation = {},
    convars = {}, replicated = {}, kvp = {}, aces = {}, principals = {}, overlay = {}, overlayDisk = {},
    latency = plan.latency or 40, serverTick = plan.serverTick or 50, frame = plan.frame or 16,
    natives = plan.natives.natives, alias = plan.natives.alias, watching = {}, evals = {}, evalId = 0, queries = {},
  }, World)
  HostRef.world = w
  for k, v in pairs({ onesync = 'on', onesync_enableInfinity = '1', onesync_enableBeyond = '1', onesync_population = 'true', gamename = 'gta5', sv_enforceGameBuild = '3889', sv_maxClients = '48', sv_projectName = 'fivemforge',
    mysql_connection_string = 'mysql://root@localhost/fivem', version = 'FXServer-master SERVER v1.0.0.38435 win32' }) do w.convars[k] = v end
  for k, v in pairs(plan.convars or {}) do w.convars[k] = tostring(v) end
  w.server = w:newRealm('server', 0)
  return w
end

function World:newRealm(kind, id)
  local realm = {
    kind = kind, id = id, resources = {}, byName = {}, bags = {}, bagHandlers = {}, commands = {},
    handleBase = kind == 'server' and 0x10000 or (0x100000 + id * 0x10000), nextTick = self.clock,
    period = kind == 'server' and self.serverTick or self.frame, traces = {},
  }
  self.realms[#self.realms + 1] = realm
  return realm
end

function World:note(list, row)
  row.t = floor(self.clock)
  if #self[list] < (list == 'events' and 200000 or 5000) then self[list][#self[list] + 1] = row end
  return row
end

-- Reports are about the resources under test: what the frameworks around them do is left out (plan.targets).
function World:reported(where)
  local name = self.plan.targets and tostring(where or ''):match('^(.-)@')
  return not name or self.plan.targets[name] == true
end

function World:where(res) return res and ('%s@%s'):format(res.name, res.realm.kind == 'server' and 'server' or 'client' .. res.realm.id) or 'sim' end

-- ---- resource states -----------------------------------------------------------------------------------------------
local ops = {}

function World:newState(realm, def)
  local res = {
    name = def.name, def = def, realm = realm, instance = self.nextInstance, handlers = {}, ran = {}, status = 'starting',
    nativeCount = {}, nativeCalls = 0, dirty = true, ticks = 0,
  }
  self.nextInstance = self.nextInstance + 1
  self.byInstance[res.instance] = res
  local w = self
  res.state = rt.new(function(op, ...)
    local fn = ops[op]
    if not fn then error('unknown host op ' .. tostring(op)) end
    return fn(w, res, ...)
  end)
  res.state:limit(self.plan.limit or 200000000)
  if self.plan.coverage and def.cover then res.state:cover(true) end
  local sys = self.plan.system
  self:must(res, res.state:run(self.preludeSource, '@citizen:/prelude.lua'))
  for _, name in ipairs({ 'deferred.lua', 'scheduler.lua' }) do
    self.systemSource = self.systemSource or {}
    self.systemSource[name] = self.systemSource[name] or assert(readFile(sys .. '/' .. name), 'missing ' .. sys .. '/' .. name)
    self:must(res, res.state:run(self.systemSource[name], '@citizen:/scripting/lua/' .. name))
  end
  -- A page is played several times and the pictures are compared: the dice of its scripts fall the same way each time
  if self.plan.mode == 'nui' then self:must(res, res.state:run('math.randomseed(2026)', '@citizen:/dice.lua')) end
  -- In FiveM these names are cleared after the scheduler has loaded.
  return res
end

function World:must(res, ok, err)
  if not ok then error(('%s: %s'):format(self:where(res), err), 0) end
end

-- Call an exported function of a resource state. Tracks the invoking resource and the wake time.
function World:enter(res, name, ...)
  if res.status == 'stopped' then return false, 'resource is stopped' end
  HostRef.world = self -- a test may hold two worlds: what is unpacked from here on belongs to this one
  self.stack[#self.stack + 1] = res
  res.dirty = true
  res.state:call('time', floor(self.clock))
  local out = table.pack(res.state:call(name, ...))
  self.stack[#self.stack] = nil
  if not out[1] then self:note('errors', { where = self:where(res), kind = 'host', message = tostring(out[2]) }) end
  return table.unpack(out, 1, out.n)
end

function World:loadScripts(res, files)
  for _, f in ipairs(files or {}) do
    if f.missing then
      self:note('errors', { where = self:where(res), kind = 'load', message = ('Failed to load script %s: the file is missing'):format(f.chunk) })
    elseif f.path:match('%.lua$') then
      local src = (self.files or {})[f.chunk:sub(2)] or readFile(f.path)
      if not src then
        self:note('errors', { where = self:where(res), kind = 'load', message = 'cannot read ' .. f.path })
      else
        self:enter(res, 'load', src, '@' .. f.chunk)
      end
    else
      self:note('warnings', { where = self:where(res), message = ('%s is not Lua; the simulator does not run it'):format(f.chunk) })
    end
  end
end

function World:startResource(realm, def)
  if realm.byName[def.name] then return realm.byName[def.name] end
  self:emit(realm, realm.kind == 'server' and 'onResourceStarting' or 'onClientResourceStarting', '', def.name)
  local res = self:newState(realm, def)
  realm.byName[def.name] = res
  realm.resources[#realm.resources + 1] = res
  self:loadScripts(res, realm.kind == 'server' and def.server or def.client)
  res.status = 'started'
  if realm.kind == 'server' then
    self:emit(realm, 'onResourceStart', '', def.name)
    self:emit(realm, 'onServerResourceStart', '', def.name)
  else
    self:emit(realm, 'onClientResourceStart', '', def.name)
    self:emit(realm, 'onResourceStart', '', def.name)
  end
  return res
end

function World:stopResource(realm, name)
  local res = realm.byName[name]
  if not res then return false end
  res.status = 'stopping'
  if realm.kind == 'server' then
    self:emit(realm, 'onResourceStop', '', name)
    self:emit(realm, 'onServerResourceStop', '', name)
  else
    self:emit(realm, 'onResourceStop', '', name)
    self:emit(realm, 'onClientResourceStop', '', name)
  end
  res.instructions = res.state:instructions()
  res.status = 'stopped'
  realm.byName[name] = nil
  for i, r in ipairs(realm.resources) do if r == res then table.remove(realm.resources, i) break end end
  for cmd, c in pairs(realm.commands) do if c.res == res then realm.commands[cmd] = nil end end
  for i = #realm.bagHandlers, 1, -1 do if realm.bagHandlers[i].res == res then table.remove(realm.bagHandlers, i) end end
  if realm.nuiVotes then realm.nuiVotes[name] = nil World.countFocus(realm) end
  if self.plan.coverage then self:collectCoverage(res) end
  res.leftovers = {}
  World.clearScreen(realm, name)
  for _, e in pairs(self.entities) do
    if e.createdBy == res.name and e.realmId == realm.id and not e.deleted then
      res.leftovers[#res.leftovers + 1] = { type = e.type, model = e.modelName or e.model }
    end
  end
  self.byInstance[res.instance] = nil
  if not self:active(res) then res.state:close() res.closed = true end
  return true, res
end

function World:active(res)
  for _, r in ipairs(self.stack) do if r == res then return true end end
  return false
end

function World:collectCoverage(res)
  self.coverage = self.coverage or {}
  for chunk, lines in pairs(res.state:lines()) do
    local c = self.coverage[chunk] or {}
    self.coverage[chunk] = c
    for line, hits in pairs(lines) do c[line] = (c[line] or 0) + hits end
  end
end

-- ---- events --------------------------------------------------------------------------------------------------------
-- Deliver an already packed event to every resource of a realm that listens to it.
function World:dispatch(realm, name, payload, source, only)
  local handled = false
  local frame = { cancelled = false }
  self.eventStack = self.eventStack or {}
  self.eventStack[#self.eventStack + 1] = frame
  local list = { table.unpack(realm.resources) }
  for _, res in ipairs(list) do
    if res.handlers[name] and res.status ~= 'stopped' and (not only or only == res) then
      handled = true
      res.ran[name] = true
      self:enter(res, 'event', name, payload, source)
    end
  end
  self.eventStack[#self.eventStack] = nil
  self.lastCancelled = frame.cancelled
  return handled, frame.cancelled
end

function World:emit(realm, name, source, ...)
  return self:dispatch(realm, name, packArgs(...), source or '')
end

function World:logEvent(kind, name, from, to, payload)
  self:note('events', { kind = kind, name = name, from = from, to = to, payload = payload, bytes = #payload })
end

-- Network traffic is queued and arrives after `latency` milliseconds of virtual time.
function World:send(row, latency)
  self.netseq = self.netseq + 1
  row.at, row.seq = self.clock + (latency or self.latency), self.netseq
  self.netq[#self.netq + 1] = row
end

function World:deliverNet()
  if #self.netq == 0 then return end
  local due, later = {}, {}
  for _, m in ipairs(self.netq) do if m.at <= self.clock then due[#due + 1] = m else later[#later + 1] = m end end
  if #due == 0 then return end
  self.netq = later
  table.sort(due, function(a, b) return a.at < b.at or (a.at == b.at and a.seq < b.seq) end)
  for _, m in ipairs(due) do
    if m.run then m.run()
    elseif not m.realm.gone then
      local handled = self:dispatch(m.realm, m.name, m.payload, m.source)
      local expected = m.quiet or m.realm.unloaded or m.name:find('^chat:') and not self.defs.chat -- chat runs on every server
        or m.name == 'QBCore:Client:SetDuty' -- qb-core only announces it, for job scripts
      if not handled and not expected then
        self:note('unhandled', { name = m.name, side = m.realm.kind, from = m.from })
      end
    end
  end
end

-- The server's own limiters (rate per second, burst): over netEvent an event is dropped, over the others the player is.
local LIMITS = { netEvent = { 50, 200 }, netEventFlood = { 75, 300 }, netEventSize = { 131072, 393216 } }
function World:limited(client, name, cost)
  local rate = tonumber(self.convars['rateLimiter_' .. name .. '_rate']) or LIMITS[name][1]
  local burst = tonumber(self.convars['rateLimiter_' .. name .. '_burst']) or LIMITS[name][2]
  client.buckets = client.buckets or {}
  local b = client.buckets[name] or { level = burst, at = self.clock }
  client.buckets[name] = b
  b.level = math.min(burst, b.level + (self.clock - b.at) * rate / 1000)
  b.at = self.clock
  if b.level < cost then return true end
  b.level = b.level - cost
  return false
end

function World:toServer(client, name, payload, from, latent)
  if client.gone then return end
  self:logEvent('net', name, 'client' .. client.id, 'server', payload)
  if not latent then
    local why = self:limited(client, 'netEventFlood', 1) and 'Reliable network event overflow.'
      or self:limited(client, 'netEventSize', #payload) and 'Reliable network event size overflow: ' .. name
    if why then
      self:note('warnings', { where = 'client' .. client.id, message = 'kicked by the server: ' .. why })
      self:send({ run = function() self:drop(client, why, '__cfx_internal:server', 9) end }, 0)
      return
    end
    if self:limited(client, 'netEvent', 1) then
      self:note('warnings', { where = 'client' .. client.id, message = ('%s was dropped by the server: more than 50 net events a second from one player'):format(name) })
      return
    end
  end
  self:send({ realm = self.server, name = name, payload = payload, source = 'net:' .. client.id, from = from })
end

-- The server reads the number of a player with C's atoi: 'Saved' is 0 and reaches nobody, 1.5 is player 1.
function World.netId(v)
  if v == nil then return nil end
  return tonumber(tostring(v):match('^%s*([+-]?%d+)')) or 0
end

function World:toClient(target, name, payload, from)
  local given = target
  target = World.netId(target)
  local hit = false
  for _, c in pairs(self.clients) do
    if (target == -1 or c.id == target) and not c.gone then
      hit = true
      self:logEvent('net', name, 'server', 'client' .. c.id, payload)
      self:send({ realm = c, name = name, payload = payload, source = 'net:65535', from = from })
    end
  end
  if not hit and target ~= -1 and not name:find('_cb_fivemforge_test$') then
    self:note('warnings', { where = from, message = (tonumber(given) and 'TriggerClientEvent(%q) to player %s, who is not connected'
      or 'TriggerClientEvent(%q) to %q, which is no player: the second argument is who gets the event, and nobody got it'):format(name, tonumber(given) and target or tostring(given)) })
  end
end

-- ---- function references -------------------------------------------------------------------------------------------
function World:resolveRef(ref)
  local name, instance, idx = tostring(ref):match('^(.*):(%d+):(%d+)$')
  return name, tonumber(instance), tonumber(idx)
end

function World:invokeRef(caller, ref, args)
  local name, instance, idx = self:resolveRef(ref)
  if name == '@host' then
    local fn = hostRefs[idx]
    if not fn then return false, 'unknown host reference' end
    self.calling = { res = caller, count = args:byte(1) & 0x0F } -- only the count tells done(nil) from done()
    local out = table.pack(fn(table.unpack(msgpack.unpack(args))))
    local list = {}
    for i = 1, out.n do list[i] = wrap(out[i]) end
    return true, msgpack.pack(list)
  end
  local target = self.byInstance[instance]
  if not target then return false, ('no such resource instance (%s was stopped or restarted)'):format(name or ref) end
  if caller and target.realm ~= caller.realm then
    return false, ('the function belongs to %s; functions cannot be called across the network'):format(self:where(target))
  end
  local ok, result = self:enter(target, 'callref', idx, args)
  if not ok then return false, result end
  return true, result
end

-- Call a reference from the controller and unpack what it returned. Async results come back as a pending table.
function World:callRef(ref, ...)
  local ok, blob = self:invokeRef(nil, ref, packArgs(...))
  if not ok then error(blob, 0) end
  local values = blob and msgpack.unpack(blob) or {}
  if type(values) == 'table' and type(values[1]) == 'table' and values[1].__cfx_async_retval then
    local pending = { pending = true }
    values[1].__cfx_async_retval(function(r, e) pending.pending, pending.value, pending.error = false, r, e end)
    if pending.pending then return pending end
    if pending.error then error(pending.error, 0) end
    values = pending.value or {}
  end
  if type(values) ~= 'table' then return values end
  return table.unpack(values)
end

local own = { -- what the parts below share
  floor = floor, HostRef = HostRef, packArgs = packArgs, ops = ops,
}
part('host_entities.lua', World, own)
part('host_players.lua', World, own)
part('host_clock.lua', World, own)

return World
