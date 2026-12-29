--[[
  The simulated FiveM world: one server realm, any number of client realms, a virtual clock.
  Every resource gets its own CfxLua state per realm, exactly one FiveM runtime each. This file
  routes events, function references, state bags, commands, HTTP and players between them.
  Native behaviour is in natives.lua, the test API in api.lua.
]]
local World = {}
World.__index = World

local floor = math.floor

local readFile = rt.readfile
World.readFile = readFile

-- ---- function references held by the controller -----------------------------------------------------------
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

-- ---- world ------------------------------------------------------------------------------------------------------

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

-- ---- resource states ------------------------------------------------------------------------------------------------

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

-- ---- events ---------------------------------------------------------------------------------------------------------------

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

-- ---- function references --------------------------------------------------------------------------------------------------------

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

-- ---- state bags -----------------------------------------------------------------------------------------------------------------

local function filterMatch(filter, value)
  if not filter or filter == '' then return true end
  return filter == value
end

function World:setBag(realm, bag, key, payload, replicated, origin)
  if realm.kind == 'client' and replicated and self.replicated.sv_stateBagStrictMode and self.convars.sv_stateBagStrictMode == 'true' then
    -- the client refuses by itself, its own copy stays as it was; with `set` instead of `setr` it does not know, and the server drops the write
    self:note('warnings', { where = 'client' .. realm.id, message = ('state bag write rejected by the client, strict mode is on: %s.%s'):format(bag, key) })
    return
  end
  realm.bags[bag] = realm.bags[bag] or {}
  if payload == '\xC0' and realm.bags[bag][key] == nil then return end -- nil on a missing key does nothing
  for _, h in ipairs({ table.unpack(realm.bagHandlers) }) do
    if filterMatch(h.key, key) and filterMatch(h.bag, bag) then
      local ok, err = self:invokeRef(nil, h.ref, msgpack.pack({ bag, key, HostRef.raw(payload), 0, replicated and true or false }))
      if not ok then self:note('errors', { where = self:where(h.res), kind = 'statebag', message = tostring(err) }) end
    end
  end
  -- Handlers run before the value is stored: a handler that reads the bag still sees the old one.
  if realm.bags[bag][key] == payload then return end -- an unchanged value is not sent again
  if payload == '\xC0' then realm.bags[bag][key] = nil else realm.bags[bag][key] = payload end
  if not replicated then return end
  if realm.kind == 'server' then
    for _, c in pairs(self.clients) do
      if c ~= origin and not c.gone and self:knows(c, bag) then
        self:send({ run = function() if not c.gone and self:knows(c, bag) then self:setBag(c, bag, key, payload, false) end end })
      end
    end
  else
    local owns = bag == 'player:' .. realm.id
    local net = tonumber(bag:match('^entity:(%d+)$'))
    if net then
      local e = self:entityByNet(net)
      owns = e and self:ownerOf(e) == realm.id
    end
    if not owns or self.convars.sv_stateBagStrictMode == 'true' then
      self:note('warnings', { where = 'client' .. realm.id, message = ('state bag write rejected by the server: %s.%s'):format(bag, key) })
      return
    end
    self:send({ run = function() self:setBag(self.server, bag, key, payload, true, realm) end })
  end
end

-- The state of a player and of an entity reaches only clients that have it in scope (ServerGameState.cpp, AddRoutingTarget).
function World:knows(client, bag)
  local kind, id = bag:match('^(%a+):(%d+)$')
  if not client.ped or kind ~= 'player' and kind ~= 'entity' then return true end
  if kind == 'player' then return tonumber(id) == client.id or (client.inScope or {})[tonumber(id)] == true end
  local e = self:entityByNet(tonumber(id))
  return not e or e == client.ped or e.owner == client.id or (e.bucket or 0) == (client.ped.bucket or 0) and #(e.pos.xy - client.ped.pos.xy) <= self.SCOPE
end
-- Bags that came into the reach of a client arrive as a whole, those that left it are gone there.
function World:syncBags(client)
  for bag, keys in pairs(self.server.bags) do
    local knows, has = self:knows(client, bag), client.bags[bag]
    if knows and not has then
      client.bags[bag] = {}
      for key, payload in pairs(keys) do
        self:send({ run = function() if not client.gone and self:knows(client, bag) then self:setBag(client, bag, key, payload, false) end end })
      end
    elseif not knows and has then client.bags[bag] = nil end
  end
end

-- msgpack value that is already encoded: decode it so nested packing keeps the same value.
function HostRef.raw(payload)
  local v = msgpack.unpack(payload)
  return v
end

-- ---- entities -------------------------------------------------------------------------------------------------------------------------

function World:addEntity(fields)
  local e = {
    id = self.nextEntity, type = 'object', model = 0, pos = vector3(0, 0, 0), rot = vector3(0, 0, 0), heading = 0.0,
    velocity = vector3(0, 0, 0), health = 200, maxHealth = 200, armour = 0, bucket = 0, owner = 0, seats = {}, props = {}, alpha = 255,
    createdAt = self.clock,
  }
  for k, v in pairs(fields) do e[k] = v end
  self.nextEntity = self.nextEntity + 1
  if e.networked ~= false then
    e.net = self.nextNet
    self.nextNet = self.nextNet + 1
  end
  self.entities[e.id] = e
  return e
end

function World:handle(realm, e) return e and not e.deleted and realm.handleBase + e.id or 0 end

-- Handles differ per realm on purpose: sending one over the network instead of a network id must fail here too.
function World:entity(realm, handle)
  local e = self.entities[(tonumber(handle) or 0) - realm.handleBase]
  if e and not e.deleted and (e.net or e.realmId == realm.id) then return e end
end

function World:entityByNet(net)
  for _, e in pairs(self.entities) do if e.net == net and not e.deleted then return e end end
end

function World:removeEntity(e)
  if e.deleted then return end
  e.deleted = true
  for seat, ped in pairs(e.seats) do ped.vehicle = nil e.seats[seat] = nil end
  if e.vehicle then for s, p in pairs(e.vehicle.seats) do if p == e then e.vehicle.seats[s] = nil end end end
  if e.net then self:emit(self.server, 'entityRemoved', '', self.server.handleBase + e.id) end
end

-- ---- what clients may do with entities (ServerGameState.cpp) ------------------------------------------------------------------------------------

function World:protects() -- a client's delete does not count for what the server made; Enhanced does not have this setting
  local v = self.convars.sv_protectServerEntities
  return (v == 'true' or v == '1') and self.convars.gamename ~= 'gta5enhanced'
end

-- The mode if this server knows it, else nil. `full` came with Enhanced, `no_dummy` is in the Legacy source only.
local MODES = { inactive = 'both', relaxed = 'both', strict = 'both', no_dummy = 'gta5', full = 'gta5enhanced' }
function World:lockdownMode(mode) return (MODES[mode] == 'both' or MODES[mode] == self.convars.gamename) and mode or nil end

-- Two answers on purpose: a bucket without population is strict for its clients and for control requests, while a new entity is
-- still measured by the configured mode.
function World:lockdownOf(bucket) return self.lockdown[bucket] or self:lockdownMode(self.convars.sv_entityLockdown) or 'inactive' end
function World:lockdownSeen(bucket) return self.noPopulation[bucket] and 'strict' or self:lockdownOf(bucket) end

-- Population types 1 to 5 are the game's own: permanent, parked, patrol, scenario, ambient.
function World:admits(e)
  local mode = self:lockdownOf(e.bucket)
  if mode == 'inactive' or e.byServer then return true, mode end
  if e.brokenProp then return e.exploded == true and mode ~= 'full', mode end
  if (e.population or 7) <= 5 and mode ~= 'strict' and mode ~= 'full' then return true, mode end
  return mode == 'no_dummy', mode
end

-- An entity a client created reaches the server. True when it may stay.
function World:arrive(e, from)
  local fine, mode = self:admits(e)
  if not fine then
    self:note('warnings', { where = from, message = ('the server deleted the %s this client created: entity lockdown is %s'):format(e.type, mode) })
    self:removeEntity(e)
    return false
  end
  local handle = self.server.handleBase + e.id
  self:emit(self.server, 'entityCreating', '', handle)
  if self.lastCancelled then self:removeEntity(e) return false end
  self:emit(self.server, 'entityCreated', '', handle)
  return true
end

-- Why the server drops a client's request for control, or nil: sv_filterRequestControl.
function World:refusesControl(client, e)
  if e.player then return 'the entity is a player' end
  if e.bucket ~= client.ped.bucket then return 'the entity is in another routing bucket' end
  local mode = math.tointeger(tonumber(self.convars.sv_filterRequestControl or 0)) or 0
  if mode == 0 or e.freeControl then return nil end
  if self:lockdownSeen(client.ped.bucket) == 'strict' then return 'entity lockdown is strict for this player' end
  if mode == 4 then return 'sv_filterRequestControl 4 refuses every request' end
  local driven = false
  for _, ped in pairs(e.type == 'vehicle' and e.seats or {}) do driven = driven or ped.player ~= nil end
  local settled = self.clock - e.createdAt >= (tonumber(self.convars.sv_filterRequestControlSettleTimer) or 30000)
  if mode == 1 then return driven and settled and 'a player sits in it, and it is older than the settle timer' or nil end
  if driven then return 'a player sits in it' end
  return mode == 3 and settled and 'it is older than the settle timer' or nil
end

-- Calls that waited for an owner go out as soon as there is one.
function World:tellOwners()
  for e in pairs(self.unowned) do
    local owner = not e.deleted and self.clients[self:ownerOf(e)]
    if owner or e.deleted then
      self.unowned[e] = nil
      local calls = e.forOwner
      e.forOwner = nil
      if owner then for _, send in ipairs(calls) do send(owner) end end
    end
  end
end

-- ---- permissions --------------------------------------------------------------------------------------------------------------------------

function World:principalsOf(id)
  local out, queue, seen = {}, { 'player.' .. id, 'builtin.everyone' }, {}
  local n = tonumber(id) or -1
  local c = self.clients[n > 65535 and n - 65535 or n] -- a connecting player already has its identifiers, so their rights count
  for _, ident in ipairs(c and c.identifiers or {}) do queue[#queue + 1] = 'identifier.' .. ident end
  if tonumber(id) == 0 then queue = { 'system.console' } end
  while #queue > 0 do
    local p = table.remove(queue, 1)
    if not seen[p] then
      seen[p] = true
      out[#out + 1] = p
      for _, link in ipairs(self.principals) do if link.child:lower() == p:lower() then queue[#queue + 1] = link.parent end end
    end
  end
  return out
end

-- Names of rights and groups do not care for small and large letters.
function World:aceFor(principals, object)
  if object == '' then return false end
  local best, allow = -1, false
  object = object:lower()
  for _, ace in ipairs(self.aces) do
    local covers = ace.object:lower() == object or object:sub(1, #ace.object + 1) == ace.object:lower() .. '.'
    if covers then
      for _, p in ipairs(principals) do
        if p:lower() == ace.principal:lower() then
          if #ace.object > best then best, allow = #ace.object, ace.allow
          elseif #ace.object == best and not ace.allow then allow = false end
        end
      end
    end
  end
  return allow
end

function World:allowed(id, object)
  if tonumber(id) == 0 then return true end
  return self:aceFor(self:principalsOf(id), object)
end

-- ---- commands and console -------------------------------------------------------------------------------------------------------------------

-- Words of a console line: a quote always starts a new word and ends it, \" inside one is a quote, a word that starts with # or //
-- makes the rest a comment.
local function splitArgs(line)
  local out, i = {}, 1
  while true do
    i = line:find('%S', i)
    if not i or line:find('^#', i) or line:find('^//', i) then return out end
    if line:sub(i, i) == '"' then
      local word, k = '', i + 1
      while k <= #line and line:sub(k, k) ~= '"' do
        if line:sub(k, k + 1) == '\\"' then k = k + 1 end
        word, k = word .. line:sub(k, k), k + 1
      end
      out[#out + 1], i = word, k + 1
    else
      out[#out + 1] = line:match('^[^%s"]+', i)
      i = i + #out[#out]
    end
  end
end
World.splitArgs = splitArgs

-- The name a convar was first set under; small and large letters are the same to the server.
function World:convarName(name)
  if self.convars[name] ~= nil then return name end
  for k in pairs(self.convars) do if #k == #name and k:lower() == name:lower() then return k end end
  return name
end

local console = {}
function console.set(w, a)
  if #a ~= 3 then
    return w:note('warnings', { where = 'command', message = ('%s: Argument count mismatch (passed %d, wanted 2); a value with spaces needs quotes'):format(a[1], #a - 1) })
  end
  local name = w:convarName(a[2])
  w.convars[name] = a[3]
  if a[1]:lower() == 'setr' then w.replicated[name] = true end
end
console.setr = console.set
console.sets = console.set
function console.add_ace(w, a) w.aces[#w.aces + 1] = { principal = a[2], object = a[3], allow = a[4] == 'allow' } end
function console.remove_ace(w, a)
  for i = #w.aces, 1, -1 do
    local x = w.aces[i]
    if x.principal == a[2] and x.object == a[3] and x.allow == (a[4] == 'allow') then table.remove(w.aces, i) end
  end
end
function console.add_principal(w, a) w.principals[#w.principals + 1] = { child = a[2], parent = a[3] } end
function console.remove_principal(w, a)
  for i = #w.principals, 1, -1 do
    if w.principals[i].child == a[2] and w.principals[i].parent == a[3] then table.remove(w.principals, i) end
  end
end
function console.ensure(w, a) w:restart(a[2]) end
function console.start(w, a) w:startByName(a[2]) end
function console.stop(w, a) w:stopByName(a[2]) end
function console.restart(w, a) w:restart(a[2]) end
function console.refresh() end

-- The server.cfg of a whole server, command by command: a resource sees only what stands above its line. `given` (--set, or a spec's own convars)
-- wins over the file, `wanted` names the resources to start when a spec does not want all of them.
function World:startup(lines, given, wanted)
  local fixed, use = {}, wanted and {}
  for name in pairs(given or {}) do fixed[name:lower()] = true end
  for _, name in ipairs(wanted or {}) do use[name] = true end
  for _, name in ipairs(self.order) do if self.defs[name].path == '' then self:startResource(self.server, self.defs[name]) end end -- stubs of a spec
  for _, a in ipairs(lines) do
    local def = a[1] == 'start' and self.defs[a[2]]
    if def then
      if not use or use[def.name] or def.system then self:startResource(self.server, def) end
    elseif a[1]:sub(1, 3) == 'set' and fixed[a[2]:lower()] then
      if a[1] == 'setr' then self.replicated[self:convarName(a[2])] = true end
    else console[a[1]](self, a) end
  end
end

function World:command(realm, source, line)
  local args = splitArgs(line:gsub('^/', ''))
  local name = args[1]
  if not name then return false, 'empty command' end
  local c = realm.commands[name:lower()]
  if c then
    if c.restricted and not self:allowed(source, 'command.' .. name:lower()) then
      self:note('warnings', { where = 'command', message = ('player %s may not use /%s (needs ace command.%s)'):format(source, name, name) })
      return false, 'access denied'
    end
    table.remove(args, 1)
    c.ran = true
    local ok, err = self:invokeRef(nil, c.ref, packArgs(source, args, (line:gsub('^/', ''))))
    if not ok then self:note('errors', { where = self:where(c.res), kind = 'command', message = tostring(err) }) end
    return ok, err
  end
  if realm.kind == 'client' then
    self:send({ run = function() self:command(self.server, realm.id, line) end })
    return true
  end
  if source == 0 and console[name:lower()] then console[name:lower()](self, args) return true end
  -- What nobody registered: rconCommand for the console, the fallback for a player. Who takes it calls CancelEvent().
  if source == 0 then self:emit(self.server, 'rconCommand', '', name, { table.unpack(args, 2) })
  else self:emit(self.server, '__cfx_internal:commandFallback', 'internal-net:' .. source, (line:gsub('^/', ''))) end
  if self.lastCancelled then return true end
  self:note('unhandled', { name = '/' .. name, side = realm.kind })
  return false, 'unknown command ' .. name
end

function World:startByName(name)
  local def = self.defs[name]
  if not def then return false end
  self:startResource(self.server, def)
  for _, c in pairs(self.clients) do if not c.gone then self:startResource(c, def) end end
  return true
end

function World:stopByName(name)
  name = self.defs[name] and self.defs[name].name or name
  for _, c in pairs(self.clients) do if not c.gone then self:stopResource(c, name) end end
  return self:stopResource(self.server, name)
end

function World:restart(name) self:stopByName(name) return self:startByName(name) end

-- ---- players -------------------------------------------------------------------------------------------------------------------------------------

-- Presses Connect. client.connection says how it stands: the state (deferred, accepted, refused, left), the text and card on screen.
-- Every resource that called defer() has to call done(); the first refusal ends the connection for all of them.
function World:connect(opts)
  local id = self.nextPlayer
  self.nextPlayer = id + 1
  local client = self:newRealm('client', id)
  client.name = opts.name or ('Player%d'):format(id)
  client.identifiers = opts.identifiers or { ('license:%040x'):format(id), ('fivem:%d'):format(1000 + id) }
  client.endpoint = opts.endpoint or ('10.0.0.%d'):format(id)
  client.tokens = opts.tokens or { ('2:%064x'):format(id) }
  client.nuiMessages, client.nuiFocus, client.nuiCallbacks, client.controls, client.keymaps = {}, { false, false }, {}, {}, {}
  client.nuiVotes = {}
  client.connecting = true
  self.clients[id] = client
  for _, g in ipairs(opts.groups or {}) do -- before the connection, as with a line in server.cfg
    self.principals[#self.principals + 1] = { child = client.identifiers[1] and 'identifier.' .. client.identifiers[1] or 'player.' .. id, parent = 'group.' .. g }
  end

  local verdict, waiting, dispatching = { state = 'open' }, {}, true
  client.connection = verdict
  local function accept(now)
    verdict.state = 'accepted'
    if now then return self:enterGame(client, opts) end
    self:send({ run = function() self:enterGame(client, opts) end }, opts.download or 0)
  end
  -- What a script still calls after the end of the connection does nothing, as on the server.
  local function deferral(fn)
    return function(...)
      if verdict.state ~= 'open' and verdict.state ~= 'deferred' then return end
      local from = self.calling.res
      return fn(from and from.name or 'sim', ...)
    end
  end
  local deferrals = {
    defer = deferral(function(name) verdict.state, waiting[name] = 'deferred', true end),
    update = deferral(function(_, text) verdict.text, verdict.card, verdict.answer = text, nil, nil end),
    presentCard = deferral(function(_, card, cb) verdict.card, verdict.answer = type(card) == 'string' and json.decode(card) or card, cb end),
    handover = deferral(function(_, data)
      verdict.handover = verdict.handover or {}
      for k, v in pairs(data) do verdict.handover[k] = v end
    end),
    done = deferral(function(name, reason)
      if self.calling.count > 0 then return self:turnAway(client, 'refused', reason == nil and 'Unknown error' or tostring(reason)) end
      waiting[name] = nil
      if verdict.state == 'deferred' and not dispatching and not next(waiting) then accept(false) end
    end),
  }
  local payload = packArgs(client.name, function(reason) verdict.reason = reason end, deferrals)
  -- While connecting a player has a temporary id above 65535; playerJoining hands over the real one.
  local _, cancelled = self:dispatch(self.server, 'playerConnecting', payload, 'internal-net:' .. 65535 + id)
  dispatching = false
  if cancelled then self:turnAway(client, 'refused', verdict.reason or 'connection cancelled') end
  if not client.gone and not next(waiting) then accept(not opts.download) end
  return client
end

-- A connecting player who does not get in. The server fires no playerDropped for them.
function World:turnAway(client, state, reason)
  client.connection.state, client.connection.reason = state, reason
  client.gone, client.refused = true, reason
  self.clients[client.id] = nil
  for i, r in ipairs(self.realms) do if r == client then table.remove(self.realms, i) break end end
end

function World:enterGame(client, opts)
  if client.gone then return end
  local id = client.id
  client.connecting = false
  client.inScope = {}
  client.ped = self:addEntity({
    type = 'ped', model = joaat and joaat(opts.model or 'mp_m_freemode_01') or `mp_m_freemode_01`, modelName = opts.model or 'mp_m_freemode_01',
    pos = opts.coords or vector3(0, 0, 72), heading = opts.heading or 0.0, owner = id, player = id,
  })
  -- A new client receives what is already replicated.
  for bag, keys in pairs(self.server.bags) do
    if self:knows(client, bag) then
      client.bags[bag] = {}
      for k, v in pairs(keys) do client.bags[bag][k] = v end
    end
  end
  self:emit(self.server, 'playerJoining', 'internal-net:' .. id, tostring(65535 + id))
  self:toOthers(client, 'onPlayerJoining')
  for _, res in ipairs(self.server.resources) do self:startResource(client, res.def) end
  self:syncScopes()
end

-- What the server itself tells every other client about a player. In the game only those near the player hear it.
function World:toOthers(client, name)
  for id, c in pairs(self.clients) do
    if id ~= client.id and c.ped and not c.gone then
      self:send({ realm = c, name = name, payload = packArgs(client.id, client.name, 128 - client.id), source = 'net:65535', quiet = true })
    end
  end
end

-- The client that controls an entity, 0 for none. Out of its owner's reach an entity goes to the nearest player who sees it. When
-- nobody does, the server keeps its own without an owner, and what a client made stays with that client.
local SCOPE = 424.0
World.SCOPE = SCOPE
function World:syncScopes()
  local active = {}
  for _, c in pairs(self.clients) do
    if not c.gone and c.ped then active[#active + 1] = c end
  end
  table.sort(active, function(a, b) return a.id < b.id end)
  for _, viewer in ipairs(active) do
    viewer.inScope = viewer.inScope or {}
    for _, target in ipairs(active) do
      if viewer.id ~= target.id then
        local sameBucket = (viewer.ped.bucket or 0) == (target.ped.bucket or 0)
        local nowIn = sameBucket and #(viewer.ped.pos.xy - target.ped.pos.xy) <= SCOPE
        local wasIn = viewer.inScope[target.id] == true
        if nowIn and not wasIn then
          viewer.inScope[target.id] = true
          self:emit(self.server, 'playerEnteredScope', '', { player = tostring(target.id), ['for'] = tostring(viewer.id) })
        elseif not nowIn and wasIn then
          viewer.inScope[target.id] = nil
          self:emit(self.server, 'playerLeftScope', '', { player = tostring(target.id), ['for'] = tostring(viewer.id) })
        end
      end
    end
  end
  for _, viewer in ipairs(active) do self:syncBags(viewer) end
end

function World:ownerOf(e)
  if not e.net or e.player then return e.owner end
  local owner = self.clients[e.owner]
  local function distance(c)
    if c.gone or not c.ped or (c.ped.bucket or 0) ~= (e.bucket or 0) then return math.huge end
    return #(c.ped.pos.xy - e.pos.xy) <= SCOPE and #(c.ped.pos - e.pos) or math.huge
  end
  if owner and distance(owner) < math.huge then return e.owner end
  local best, near = nil, math.huge
  for id, c in pairs(self.clients) do
    local d = distance(c)
    if d < near or d == near and best and id < best then best, near = id, d end
  end
  if best then e.owner, e.firstOwner = best, e.firstOwner or best
  elseif not owner or not e.byClient then e.owner = 0 end
  return e.owner
end

function World:drop(client, reason, by, code)
  if client.gone then return end
  if client.connecting then return self:turnAway(client, by and 'refused' or 'left', by and reason) end
  reason = reason or 'Exiting'
  self:emit(self.server, 'playerDropped', 'internal-net:' .. client.id, reason, by or '__cfx_internal:client', code or 2)
  if client.ped then self:removeEntity(client.ped) end
  self.server.bags['player:' .. client.id] = nil
  client.gone = true
  self.clients[client.id] = nil
  for _, other in pairs(self.clients) do
    if not other.gone and other.inScope and other.inScope[client.id] then
      other.inScope[client.id] = nil
      self:emit(self.server, 'playerLeftScope', '', { player = tostring(client.id), ['for'] = tostring(other.id) })
    end
  end
  self:toOthers(client, 'onPlayerDropped')
  local gone = {} -- a handler of entityRemoved may create entities, so remove them after the walk
  for _, e in pairs(self.entities) do
    local first = e.firstOwner == client.id
    if first then e.firstOwner = nil end
    -- What a client made ends when nobody can take it over, unless its orphan mode is 2.
    if first and e.orphan == 1 or e.byClient and (not e.net and e.realmId == client.id or e.net and e.orphan ~= 2 and self:ownerOf(e) == 0) then gone[#gone + 1] = e end
  end
  table.sort(gone, function(a, b) return a.id < b.id end)
  for _, e in ipairs(gone) do self:removeEntity(e) end
  for i, r in ipairs(self.realms) do if r == client then table.remove(self.realms, i) break end end
  for _, res in ipairs(client.resources) do
    if self.plan.coverage then self:collectCoverage(res) end
    res.instructions = res.state:instructions()
    res.status = 'stopped'
    self.byInstance[res.instance] = nil
    if not self:active(res) then res.state:close() res.closed = true end
  end
end

-- ---- time ---------------------------------------------------------------------------------------------------------------------------------------------

function World:realmWake(realm)
  local wake
  for _, res in ipairs(realm.resources) do
    if res.dirty then
      local ok, n = res.state:call('nextwake')
      res.wake, res.dirty = ok and n or nil, false
    end
    if res.wake and (not wake or res.wake < wake) then wake = res.wake end
  end
  return wake
end

-- Move virtual time forward. Realms tick on their own period; idle stretches are skipped, so minutes cost nothing.
function World:advance(ms)
  local stop = self.clock + (ms or 0)
  while true do
    if next(self.unowned) then self:tellOwners() end
    local nextAt = stop + 1
    for _, m in ipairs(self.netq) do if m.at < nextAt then nextAt = math.max(m.at, self.clock) end end
    for _, realm in ipairs(self.realms) do
      local wake = self:realmWake(realm)
      if wake then
        local at = math.max(wake, realm.nextTick)
        if at > realm.nextTick then at = realm.nextTick + math.ceil((at - realm.nextTick) / realm.period) * realm.period end
        realm.due = math.max(at, self.clock)
        if realm.due < nextAt then nextAt = realm.due end
      else
        realm.due = nil
      end
    end
    if nextAt > stop then break end
    self.clock = nextAt
    self:deliverNet()
    for _, realm in ipairs({ table.unpack(self.realms) }) do
      if realm.due and realm.due <= self.clock and not realm.gone then
        realm.nextTick = self.clock + realm.period
        realm.frames = (realm.frames or 0) + 1
        if realm.onFrame then realm.onFrame(realm) end
        for _, res in ipairs({ table.unpack(realm.resources) }) do
          if res.status ~= 'stopped' then
            if res.dirty then self:realmWake(realm) end
            if res.wake and res.wake <= self.clock then
              self.stack[#self.stack + 1] = res
              local ok, wake = res.state:call('tick', floor(self.clock))
              self.stack[#self.stack] = nil
              res.ticks = res.ticks + 1
              if ok then res.wake = wake else self:note('errors', { where = self:where(res), kind = 'tick', message = tostring(wake) }) end
              res.dirty = true
            end
          end
        end
        if realm.afterFrame then realm.afterFrame(realm) end
      end
    end
  end
  self.clock = stop
end

-- ---- operations a resource state asks the host for ----------------------------------------------------------------------------------------------------------

function ops.boot(_, res) return res.realm.kind, res.name, res.instance, res.def.shimmed == true end
function ops.now(w) return floor(w.clock) end
function ops.epoch(w) return w.epoch + floor(w.clock / 1000) end
function ops.enter(_, res, name)
  res.thread = name
  if res.work then -- measure.lua counts what each loop does
    res.work[name] = res.work[name] or { runs = 0, natives = 0 }
    res.work[name].runs = res.work[name].runs + 1
  end
end
function ops.leave(_, res) res.thread = nil end

local function notifyConsole(w, res, text)
  if not w.consoleListeners or w._inConsole then return end
  w._inConsole = true
  local channel = ('script:%s'):format(res and res.name or 'console')
  for _, item in ipairs(w.consoleListeners) do
    if item.res and w:active(item.res) then
      pcall(w.callRef, w, item.ref, channel, text)
    end
  end
  w._inConsole = false
end

local function say(w, res, text, kind)
  res.line = (res.line or '') .. text
  while true do
    local a, b = res.line:find('\n', 1, true)
    if not a then break end
    local line = res.line:sub(1, a - 1)
    w:note('log', { where = w:where(res), text = line, kind = kind })
    if res and res.realm.kind == 'server' then notifyConsole(w, res, line .. '\n') end
    res.line = res.line:sub(b + 1)
  end
  if text:find('^event .* was not safe for net') then
    w:note('errors', { where = w:where(res), kind = 'event', message = text:gsub('%s+$', '') })
  elseif text:find('^%^?%d?SCRIPT ERROR') or text:find('^error during NUI callback') or text:find('^Invalid ref call') then
    local message, trace = {}, {} -- the scheduler puts colours and the stack into the text
    for line in text:gsub('%^%d', ''):gsub('SCRIPT ERROR: ', '', 1):gmatch('[^\n]+') do
      local fn, at = line:match('^%s*> (.-) %((.*)%)$')
      if fn then trace[#trace + 1] = ('%s: in %s'):format(at, fn) elseif line:find('%S') then message[#message + 1] = line end
    end
    w:note('errors', { where = w:where(res), kind = 'script', message = table.concat(message, '\n'), trace = trace[1] and table.concat(trace, '\n') or nil })
  end
end
function ops.print(w, res, text) say(w, res, text .. '\n', 'print') end
function ops.trace(w, res, text) say(w, res, text, 'trace') end

local function cleanTrace(tb)
  local rows = {}
  for line in tostring(tb):gmatch('[^\n]+') do
    line = line:gsub('^%s+', '')
    if not line:find('citizen:/', 1, true) and not line:find('^stack traceback') and not line:find('^%[C%]') and line ~= '(...tail calls...)' then rows[#rows + 1] = line end
  end
  return table.concat(rows, '\n', 1, math.min(#rows, 8))
end
-- A failed export: the scheduler wraps the cause in colours, a frame of dashes and its own stack. `nil` means that the cause was printed before.
local function failedExport(err)
  local text = err:gsub('%^%d', '')
  local at, what, cause = text:match('^(@%S+:%d+:)%s*(An error occurred while calling export `[^`]+` in resource `[^`]+`):%s*(.-)%s*%-%-%-$')
  if not at then return nil end
  local first, trace = nil, {}
  for line in cause:gmatch('[^\n]+') do
    local fn, from = line:match('^%s*> (.-) %((.*)%)$')
    if fn then trace[#trace + 1] = ('%s: in %s'):format(from, fn) else first = first or line:gsub('^%s*citizen:/%S+ ', ''):gsub('^%s*SCRIPT ERROR: ', '') end
  end
  return ('%s %s%s'):format(at, what, (first or 'nil') == 'nil' and '' or ': ' .. first), trace[1] and table.concat(trace, '\n')
end
function ops.scripterror(w, res, err, tb, thread)
  local message, trace = failedExport(err)
  w:note('errors', { where = w:where(res), kind = 'script', message = message or err, trace = trace or cleanTrace(tb), thread = thread })
  w:note('log', { where = w:where(res), text = 'SCRIPT ERROR: ' .. err, kind = 'error' })
  if res and res.realm.kind == 'server' then notifyConsole(w, res, 'SCRIPT ERROR: ' .. tostring(err) .. '\n') end
end
function ops.parseerror(w, res, err) w:note('errors', { where = w:where(res), kind = 'syntax', message = err }) end
function ops.rawnative(w, res, hash)
  w:note('warnings', { where = w:where(res), message = ('Citizen.InvokeNative(0x%X) is not a known native'):format(hash) })
end
function ops.intasfloat(w, res, name, i, v)
  w:note('warnings', { where = w:where(res), message = ('%s argument %d is a float and got the integer %s; the game reads the raw bits, write %s.0'):format(name, i, v, v) })
end
function ops.floatasint(w, res, name, i, v)
  w:note('warnings', { where = w:where(res), message = ('%s argument %d is a whole number and got the float %s; the game reads the raw bits (%d), use math.floor or //'):format(
    name, i, v, (string.unpack('<i4', string.pack('<f', v)))) })
end
function ops.unsupported(w, res, what)
  w:note('warnings', { where = w:where(res), message = what .. ' is not simulated' })
end
function ops.invokeref(w, res, ref, args) return w:invokeRef(res, ref, args) end

function ops.nativespec(w, res, name)
  local letter = res.realm.kind == 'server' and 's' or 'c'
  if w.mocks[res.realm.kind][name] and not w.natives[name] and not w.alias[name] then return '', 'x', name, 0, '' end -- known only to the spec
  local n = w.natives[name]
  if not (n and n[letter]) and w.alias[name] then name, n = w.alias[name], w.natives[w.alias[name]] end
  local side = n and n[letter]
  if not side or n.e:find(letter, 1, true) and w.convars.gamename ~= 'gta5enhanced' then return nil end -- the name is nil on Legacy
  return side[1], side[2], name, n.h[1], World.notNull[name] or ''
end
function ops.nativebyhash(w, _, hash)
  if not w.nativeHashes then
    w.nativeHashes = {}
    for name, n in pairs(w.natives) do for _, h in ipairs(n.h or {}) do w.nativeHashes[h] = name end end
  end
  return w.nativeHashes[('%X'):format(hash)] or w.nativeHashes[('%X'):format(hash & 0xFFFFFFFF)]
end
function ops.native(w, res, name, ...) return w:native(res, name, ...) end

function ops.iopen(w, _, path, mode)
  local writes = mode:find('[wa+]')
  if w.overlayDisk[path] then return w.overlayDisk[path] end
  if not writes then
    local real = (w.plan.serverRoot and not path:match('^%a:[/\\]') and not path:match('^/')) and (w.plan.serverRoot .. '/' .. path) or path
    local f = io.open(real, 'rb')
    if not f then return nil, 'No such file or directory' end
    f:close()
    return real
  end
  local tmp = w.plan.temp .. '/overlay_' .. (#w.overlay + 1)
  w.overlay[#w.overlay + 1] = { path = path, tmp = tmp }
  w.overlayDisk[path] = tmp
  return tmp
end

function ops.readdir(w, _, path)
  path = tostring(path):gsub('[/\\]+$', '')
  local real = (w.plan.serverRoot and not path:match('^%a:[/\\]') and not path:match('^/')) and (w.plan.serverRoot .. '/' .. path) or path
  return rt.readdir(real)
end

function ops.evaldone(w, _, id, ok, blob)
  w.evals[id] = { ok = ok, blob = blob }
end
function ops.shim(w, res, op, ...)
  local fn = w.shims and w.shims[op]
  if not fn then error('no shim operation ' .. tostring(op)) end
  return fn(w, res, ...)
end

return World
