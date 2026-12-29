--[[
  What natives do in the simulated world. `N` holds behaviour for both sides, `S` server only, `C` client only.
  Each entry gets (world, resource, ...) with the arguments the Lua wrapper would pass to the game and
  returns the main result followed by the out-parameters.

  A native without an entry here still exists on the sides where the game has it: it returns the neutral
  value of its type and is listed in the report under `defaulted`, so a test can mock it.

  Param codes used by prelude.lua: s string, h hash, o object, f function, x anything else.
  Return codes: b BOOL, o object, v void, - void with out-parameters, x anything else.
]]
local World = ...
local N, S, C = {}, {}, {}
local floor = math.floor
local ZERO = vector3(0.0, 0.0, 0.0)
local FAIL = '\0fail' -- returned with a message: the native raises it, see prelude.lua
local SCOPE = 424.0 -- OneSync culling radius around a player; height does not count

local function num(v) return tonumber(v) or 0 end
local function truthy(v) return v ~= nil and v ~= false and v ~= 0 end
local function vec(x, y, z)
  if type(x) == 'vector3' or type(x) == 'vector4' then return vector3(x.x, x.y, x.z) end
  return vector3(num(x) + 0.0, num(y) + 0.0, num(z) + 0.0)
end
local function unsigned(h) return num(h) & 0xFFFFFFFF end
local function signed(h) h = unsigned(h) return h >= 0x80000000 and h - 0x100000000 or h end
local function isServer(res) return res.realm.kind == 'server' end

local neutral = {
  int = 0, float = 0.0, BOOL = false, bool = false, Hash = 0, Vector3 = ZERO, long = 0, Any = 0,
}
local function neutralOf(t)
  local v = neutral[t]
  if v ~= nil then return v end
  if t == 'char*' or t == 'object' or t == 'void' or t == nil or t == 'func' then return nil end
  return 0 -- handles: Ped, Vehicle, Blip, ...
end

-- A native without a result gives its out-parameters only, so a mock of GetModelDimensions returns low, high.
local function outsOnly(first, ...)
  if first == nil then return nil, ... end
  return nil, first, ...
end

-- An answer the simulator does not know, for the report.
function World:unknown(res, name) if self:reported(res.name .. '@') then self.stubbed[name] = (self.stubbed[name] or 0) + 1 end end

function World:native(res, name, ...)
  local side = res.realm.kind
  res.nativeCalls = res.nativeCalls + 1
  res.nativeCount[name] = (res.nativeCount[name] or 0) + 1
  local loop = res.work and res.work[res.thread or '']
  if loop then loop.natives = loop.natives + 1 end
  local watch = self.watching[name]
  if watch then watch[#watch + 1] = { side = side, id = res.realm.id, resource = res.name, t = floor(self.clock), args = { ... } } end
  local mock = self.mocks[side][name]
  local spec = self.natives[name]
  if mock then
    self.mockRealm = res.realm
    local got = table.pack(mock(...))
    -- an object result never crosses the host border as a Lua table: pack it here, the wrapper unpacks it again (prelude.lua results)
    if spec and spec.r[1] == 'object' and type(got[1]) == 'table' then got[1] = msgpack.pack(got[1]) end
    if spec and spec.r[1] == 'void' and #spec.r > 1 then return outsOnly(table.unpack(got, 1, got.n)) end
    return table.unpack(got, 1, got.n)
  end
  if side == 'server' and spec and spec.q then return self:askOwner(res, name, spec.q, ...) end
  if side == 'server' and World.needsEntity[name] then
    local h = num((...))
    if h ~= 0 and not self:entity(self.server, h) then return FAIL, ('Tried to access invalid entity: %d'):format(floor(h)) end
  end
  local fn = (side == 'server' and S or C)[name] or N[name]
  if fn then return fn(self, res, ...) end
  local r = spec and spec.r or {}
  if r[1] ~= 'void' or #r > 1 then self:unknown(res, name) end
  local out = {}
  for i = 2, #r do out[i - 1] = neutralOf(r[i]) end
  return neutralOf(r[1]), table.unpack(out, 1, math.max(#r - 1, 0))
end

local function ent(w, res, h)
  local e = w:entity(res.realm, h)
  if e and e.existsAt and e.existsAt > w.clock then return nil end
  return e
end

local function visible(w, realm, e)
  if realm.kind == 'server' or not realm.ped then return true end
  if (e.bucket or 0) ~= (realm.ped.bucket or 0) then return false end
  return #(e.pos.xy - realm.ped.pos.xy) <= SCOPE
end

-- Tasks, clothes, weapons, positions: the server cannot do these itself. It sends the call to the client that owns the entity,
-- where it runs once; the next owner does not hear of it. Without an owner it waits for the first one (ServerRPC.cpp).
function World:askOwner(res, name, kinds, ...)
  local args, things = table.pack(...), {}
  for i = 1, #kinds do
    local kind, v = kinds:sub(i, i), args[i]
    if i == 1 or kind == 'E' and num(v) ~= 0 then
      things[i] = kind == 'P' and self.clients[num(v)] or kind == 'E' and self:entity(self.server, v) or nil
      if not things[i] then
        self:note('warnings', { where = self:where(res), message = ('%s got %s, which is no %s; the server drops the call without a message'):format(name, tostring(v), kind == 'P' and 'player' or 'entity') })
        return
      end
    end
  end
  local first = things[1]
  local function send(client)
    self:send({ run = function()
      if client.gone or first ~= client and (first.deleted or self:ownerOf(first) ~= client.id) then return end
      for i, thing in pairs(things) do
        args[i] = kinds:sub(i, i) == 'P' and World.playerIndex(client, thing.id) or visible(self, client, thing) and self:handle(client, thing) or 0
      end
      local mock = self.mocks.client[name]
      self.mockRealm = client
      if mock then return mock(table.unpack(args, 1, args.n)) end
      local fn = C[name] or N[name]
      if fn then fn(self, { name = res.name, def = res.def, realm = client }, table.unpack(args, 1, args.n)) end
    end })
  end
  if first.kind == 'client' then return send(first) end
  local making = (first.existsAt or 0) > self.clock -- a client was asked to create it: the call follows to the same client
  local owner = self.clients[making and first.owner or self:ownerOf(first)]
  if owner then return send(owner) end
  first.forOwner = first.forOwner or {}
  table.insert(first.forOwner, send)
  self.unowned[first] = true
end

-- Reads or writes a plain field of an entity.
local function getter(field, default)
  return function(w, res, h) local e = ent(w, res, h) if e and e[field] ~= nil then return e[field] end return default end
end
local function setter(field, conv)
  return function(w, res, h, v) local e = ent(w, res, h) if e then e[field] = conv and conv(v) or v end end
end
local function prop(field, default)
  return function(w, res, h) local e = ent(w, res, h) if e and e.props[field] ~= nil then return e.props[field] end return default end
end
local function setProp(field, conv)
  return function(w, res, h, v) local e = ent(w, res, h) if e then if conv then v = conv(v) end e.props[field] = v end end
end
local float = function(v) return num(v) + 0.0 end

-- Arguments (counted from 0, in the order they are looked at) for which nil raises an error. Asked one by one on the genuine
-- server 38435; natives about a player take nil and answer as for a player who is not there.
World.notNull = {
  AddConvarChangeListener = '1', AddStateBagChangeHandler = '2', DeleteResourceKvp = '0', DeleteResourceKvpNoSync = '0', ExecuteCommand = '0',
  GetConvar = '0', GetConvarBool = '0', GetConvarFloat = '0', GetConvarInt = '0', GetNumResourceMetadata = '0', GetPasswordHash = '0',
  GetResourceCommands = '0', GetResourceKvpFloat = '0', GetResourceKvpInt = '0', GetResourceKvpString = '0', GetResourceMetadata = '0',
  GetResourcePath = '0', GetResourceState = '0', GetStateBagKeys = '0', GetStateBagValue = '01', IsAceAllowed = '0', IsPrincipalAceAllowed = '01',
  LoadResourceFile = '10', RegisterCommand = '01', RegisterConsoleListener = '0', RegisterResourceAsEventHandler = '0', SaveResourceFile = '0', SetConvar = '01',
  SetConvarReplicated = '01', SetConvarServerInfo = '01', SetGameType = '0', SetMapName = '0', SetResourceKvp = '01', SetResourceKvpNoSync = '01',
  SetResourceKvpFloat = '0', SetResourceKvpFloatNoSync = '0', SetResourceKvpInt = '0', SetResourceKvpIntNoSync = '0', SetStateBagValue = '012',
  StartFindKvp = '0', StateBagHasKey = '01', TriggerEventInternal = '0', VerifyPasswordHash = '01',
}
local function untilZero(s) return s:match('^%Z*') end -- the game sees a text up to its first zero byte

-- ---- resource and runtime ----------------------------------------------------------------------------------------

function N.IsDuplicityVersion(_, res) return isServer(res) end
function N.GetCurrentResourceName(_, res) return res.name end
function N.GetInvokingResource(w) -- also the resource itself, when it called its own event or export
  local caller = w.stack[#w.stack - 1]
  return caller and caller.name
end
function N.GetInstanceId(_, res) return res.instance end
function N.GetGameTimer(w) return floor(w.clock) + 1000 end
function N.GetGameName(_, res) return isServer(res) and 'fxserver' or 'fivem' end
function C.GetGameBuildNumber(w) return num(w.convars.sv_enforceGameBuild or 3889) end
function S.GetGameBuildNumber(w) return num(w.convars.sv_enforceGameBuild) end -- what the server enforces, 0 where server.cfg does not say
function N.GetHashKey(_, _, s) return s and signed(joaat(tostring(s))) or 0 end
-- The end is not part of the range: the platform's own spawnmanager asks for (1, #spawnPoints + 1).
function C.GetRandomIntInRange(_, _, from, to) from, to = num(from), num(to) return to > from and math.random(from, to - 1) or from end
function C.GetRandomFloatInRange(_, _, from, to) return from + math.random() * (to - from) end
function N.GetResourceState(w, res, name)
  local d = w.defs[name]
  local running = d and res.realm.byName[d.name]
  return running and running.status or d and 'stopped' or 'missing'
end
function N.GetNumResources(w) return #w.order end
function N.GetResourceByFindIndex(w, _, i) return w.order[num(i) + 1] end
function S.GetResourcePath(w, _, name) return w.defs[name] and w.defs[name].path end
function N.GetNumResourceMetadata(w, _, name, key)
  local d = w.defs[name]
  if d and not key then return FAIL, 'Argument at index 1 was null.' end
  return d and #(d.meta[key] or {}) or 0
end
function N.GetResourceMetadata(w, _, name, key, i)
  local d = w.defs[name]
  if d and not key then return FAIL, 'Argument at index 1 was null.' end
  return d and (d.meta[key] or {})[num(i) + 1]
end
local function inside(path) return not tostring(path):find('..', 1, true) and not tostring(path):match('^[/\\]') and not tostring(path):match('^%a:') end
function N.LoadResourceFile(w, res, name, file)
  local d = w.defs[name]
  if not d or not file or not inside(file) then return nil end
  local over = w.files and w.files[d.name .. '/' .. file]
  if over then return over end
  if res.realm.kind == 'client' and d.clientFiles and not d.clientFiles[file] then return nil end
  return World.readFile(d.path .. '/' .. file)
end
function S.SaveResourceFile(w, res, name, file, data, length)
  if not w.defs[name] then return false end
  if not file or not data then return FAIL, ('Argument at index %d was null.'):format(file and 2 or 1) end
  if not inside(file) then return false end
  if name ~= res.name and not (w.fsAllowed or {})[res.name .. '>' .. name] then
    w:note('warnings', { where = w:where(res), message = ('writing into %s needs `add_filesystem_permission %s write %s` in server.cfg'):format(name, res.name, name) })
    return false
  end
  local folder = file:match('^(.*)[/\\]')
  if folder and not rt.readdir(w.defs[name].path .. '/' .. folder) then return false end -- it makes files, never folders
  w.files = w.files or {}
  length = num(length)
  if length < 0 then data = untilZero(data) end
  w.files[name .. '/' .. file] = (length > 0 and length < #data) and data:sub(1, length) or data
  return true
end
function S.StartResource(w, _, name) return w:startByName(name) end
function S.StopResource(w, res, name) return name ~= res.name and w:stopByName(name) and true or false end -- the server refuses its own caller
function S.EnsureResource(w, _, name) return w:restart(name) end
function N.ScheduleResourceTick() end
function N.RegisterResourceAsEventHandler(_, res, name) res.handlers[name] = true end
function N.CancelEvent(w) local f = w.eventStack and w.eventStack[#w.eventStack] if f then f.cancelled = true end end
function N.WasEventCanceled(w) return w.lastCancelled and true or false end
function N.TriggerEventInternal(w, res, name, payload)
  w:logEvent('local', name, w:where(res), w:where(res), payload)
  local _, cancelled = w:dispatch(res.realm, name, payload, '')
  return not cancelled
end
local function big(w, res, name, payload)
  if #payload > 131072 then
    w:note('warnings', { where = w:where(res), message = ('%s carries %d KB in one net event; send it with a latent event'):format(name, #payload // 1024) })
  end
end
function C.TriggerServerEventInternal(w, res, name, payload) big(w, res, name, payload) w:toServer(res.realm, name, payload, w:where(res)) end
function C.TriggerLatentServerEventInternal(w, res, name, payload) w:toServer(res.realm, name, payload, w:where(res), true) end
function S.TriggerClientEventInternal(w, res, name, target, payload)
  if target == nil then return FAIL, 'Argument at index 1 was null.' end
  big(w, res, name, payload)
  w:toClient(target, name, payload, w:where(res))
end
S.TriggerLatentClientEventInternal = function(w, res, name, target, payload)
  if target == nil then return FAIL, 'Argument at index 1 was null.' end
  w:toClient(target, name, payload, w:where(res))
end
function N.DuplicateFunctionReference(w, _, ref)
  local _, instance, idx = w:resolveRef(ref)
  local target = w.byInstance[instance]
  if target then target.state:call('dupref', idx) end
  return ref
end
function N.DeleteFunctionReference(w, _, ref)
  local name, instance, idx = w:resolveRef(ref)
  local target = name ~= '@host' and w.byInstance[instance]
  if target and not target.closed then target.state:call('delref', idx) end
end
N.ProfilerEnterScope, N.ProfilerExitScope = function() end, function() end
function N.ProfilerIsRecording() return false end
function S.PrintStructuredTrace(w, res, s) w:note('log', { where = w:where(res), text = tostring(s), kind = 'json' }) end
S.SetGameType, S.SetMapName = function(w, _, v) w.gameType = v end, function(w, _, v) w.mapName = v end
local function hashed(p, salt) return ('$sim$%s$%08x%08x'):format(salt, unsigned(joaat(p .. salt)), unsigned(joaat(p .. 'x' .. salt))) end
function S.GetPasswordHash(w, _, p) -- never the same twice, so comparing two hashes says nothing
  w.salt = (w.salt or 0) + 1
  return hashed(p, ('%04x'):format(w.salt))
end
function S.VerifyPasswordHash(_, _, p, h) return h == hashed(p, h:match('^%$sim%$(%x+)%$') or '') end

local function player(w, src)
  src = World.netId(src) or 0
  local p = w.clients[src > 65535 and src - 65535 or src]
  if p and (src > 65535) == (p.connecting or false) then return p end
end

-- ---- convars, commands, permissions ----------------------------------------------------------------------------------------

local function convar(w, res, name)
  name = w:convarName(name)
  if isServer(res) or w.replicated[name] then return w.convars[name] end
end
-- A value counts as far as it reads as a number ('12abc' is 12, '1e3' is 1 as an integer); one that does not gives the default.
local function whole(v)
  local word = v:lower()
  if word == 'true' or word == 'false' then return word == 'true' and 1 or 0 end
  local n = math.tointeger(tonumber(v:match('^%s*([+-]?%d+)') or ''))
  return n and n == signed(n) and n or nil
end
function N.GetConvar(w, res, name, default) return convar(w, res, name) or default end
function N.GetConvarInt(w, res, name, default) local v = convar(w, res, name) return v and whole(v) or default or 0 end
function N.GetConvarFloat(w, res, name, default)
  local v = convar(w, res, name)
  local n = v and tonumber(v:match('^%s*[+-]?%d*%.?%d*[eE]?[+-]?%d*') or '') or tonumber(v and v:match('^%s*[+-]?%d*%.?%d*') or '')
  return (string.unpack('<f', string.pack('<f', n or default or 0))) -- single precision: 1.9 comes back as 1.8999999761581
end
function N.GetConvarBool(w, res, name, default)
  local v = convar(w, res, name)
  local n = v and whole(v)
  if n then return n ~= 0 end
  return default
end
local function setConvar(w, name, value, rep)
  name, value = w:convarName(name), untilZero(value)
  if rep then w.replicated[name] = true end
  if w.convars[name] == value then return end
  w.convars[name] = value
  for _, l in ipairs(w.convarListeners or {}) do
    if l.filter == nil or l.filter == name or (l.filter:sub(-1) == '*' and name:sub(1, #l.filter - 1) == l.filter:sub(1, -2)) then
      w:invokeRef(nil, l.ref, World.packArgs(name, ''))
    end
  end
end
function S.SetConvar(w, _, name, value) setConvar(w, name, value) end
function S.SetConvarReplicated(w, _, name, value) setConvar(w, name, value, true) end
function S.SetConvarServerInfo(w, _, name, value) setConvar(w, name, value) end
function N.AddConvarChangeListener(w, _, filter, ref)
  w.convarListeners = w.convarListeners or {}
  w.convarListeners[#w.convarListeners + 1] = { filter = filter, ref = ref }
  return #w.convarListeners
end
function N.RegisterCommand(w, res, name, ref, restricted)
  local cmds = res.realm.commands
  local old = cmds[name:lower()]
  if old and old.res ~= res then
    w:note('warnings', { where = w:where(res), message = ('command /%s was already registered by %s'):format(name, old.res.name) })
  end
  cmds[name:lower()] = { name = name, ref = ref, restricted = truthy(restricted), res = res }
end
function N.ExecuteCommand(w, res, line)
  if isServer(res) and line:find('^%s*/') then -- the slash belongs to the chat; the server's console does not know it
    w:note('unhandled', { name = line:match('%S+'), side = 'server' })
    return
  end
  w:command(res.realm, isServer(res) and 0 or res.realm.id, line)
end
local function commandList(realm, only)
  local list = {}
  for _, c in pairs(realm.commands) do
    if not only or c.res.name == only then list[#list + 1] = { name = c.name, resource = c.res.name, arity = -1 } end
  end
  table.sort(list, function(a, b) return a.name < b.name end)
  return msgpack.pack(list)
end
function N.GetRegisteredCommands(_, res) return commandList(res.realm) end
function N.GetResourceCommands(_, res, name) return commandList(res.realm, name) end
function S.RegisterConsoleListener(w, res, ref)
  if not ref then return end
  w.consoleListeners = w.consoleListeners or {}
  w.consoleListeners[#w.consoleListeners + 1] = { res = res, ref = ref }
end
function S.IsPlayerAceAllowed(w, _, id, object) return player(w, id) and object and w:allowed(id, object) or false end -- the console, 0, is no player
function N.IsAceAllowed(w, res, object)
  if isServer(res) then return w:aceFor({ 'resource.' .. res.name, 'builtin.everyone' }, object) end
  return w:allowed(res.realm.id, object)
end
function N.IsPrincipalAceAllowed(w, _, principal, object)
  local list, i = { principal, 'builtin.everyone' }, 1
  while list[i] do
    for _, l in ipairs(w.principals) do if l.child:lower() == list[i]:lower() and #list < 200 then list[#list + 1] = l.parent end end
    i = i + 1
  end
  return w:aceFor(list, object)
end

-- ---- state bags -------------------------------------------------------------------------------------------------------------------

function N.SetStateBagValue(w, res, bag, key, payload, _, replicated) w:setBag(res.realm, bag, key, payload, truthy(replicated)) end
function N.GetStateBagValue(_, res, bag, key) return (res.realm.bags[bag] or {})[key] end
function N.StateBagHasKey(_, res, bag, key) return (res.realm.bags[bag] or {})[key] ~= nil end
function N.GetStateBagKeys(_, res, bag)
  local keys = {}
  for k in pairs(res.realm.bags[bag] or {}) do keys[#keys + 1] = k end
  table.sort(keys)
  return msgpack.pack(keys)
end
function N.EnsureEntityStateBag() end
function N.AddStateBagChangeHandler(w, res, key, bag, ref)
  local list = res.realm.bagHandlers
  w.bagCookie = (w.bagCookie or 0) + 1
  list[#list + 1] = { key = key, bag = bag, ref = ref, res = res, cookie = w.bagCookie }
  return w.bagCookie
end
function N.RemoveStateBagChangeHandler(_, res, cookie)
  for i, h in ipairs(res.realm.bagHandlers) do if h.cookie == cookie then table.remove(res.realm.bagHandlers, i) return end end
end
function N.GetEntityFromStateBagName(w, res, bag)
  local net = tonumber((bag or ''):match('^entity:(%d+)$'))
  if net then
    local e = w:entityByNet(net)
    return e and visible(w, res.realm, e) and w:handle(res.realm, e) or 0
  end
  return tonumber((bag or ''):match('^localEntity:(%d+)$')) or 0
end
local function indexOf(realm, id) return id == realm.id and 128 or 10 + id end
World.playerIndex = indexOf
local function byIndex(w, realm, idx)
  idx = num(idx)
  if idx == 128 or idx == -1 then return realm end
  return w.clients[idx - 10]
end
function N.GetPlayerFromStateBagName(w, res, bag)
  local id = tonumber((bag or ''):match('^player:(%d+)$'))
  if not id then return 0 end
  if isServer(res) then return w.clients[id] and id or 0 end
  return indexOf(res.realm, id)
end

-- ---- key-value storage --------------------------------------------------------------------------------------------------------------

local function store(w, res)
  local side = isServer(res) and 'server' or 'client' .. res.realm.id
  local k = side .. ':' .. res.name
  w.kvp[k] = w.kvp[k] or {}
  return w.kvp[k]
end
local function int(v) return signed(floor(v == true and 1 or num(v))) end
for suffix, conv in pairs({ [''] = untilZero, Int = int, Float = float }) do
  local set = function(w, res, key, v) store(w, res)[key] = conv(v) end
  N['SetResourceKvp' .. suffix], N['SetResourceKvp' .. suffix .. 'NoSync'] = set, set
end
-- A text read as a number, or the other way round, is an error.
function N.GetResourceKvpString(w, res, key)
  local v = store(w, res)[key]
  if type(v) == 'number' then return FAIL, 'bad cast' end
  return v
end
for suffix, conv in pairs({ Int = int, Float = float }) do
  N['GetResourceKvp' .. suffix] = function(w, res, key)
    local v = store(w, res)[key]
    if type(v) == 'string' then return FAIL, 'bad cast' end
    return conv(v)
  end
end
function N.DeleteResourceKvp(w, res, key) store(w, res)[key] = nil end
N.DeleteResourceKvpNoSync = N.DeleteResourceKvp
function N.FlushResourceKvp() end
function N.StartFindKvp(w, res, prefix)
  local keys = {}
  for k in pairs(store(w, res)) do if k:sub(1, #(prefix or '')) == (prefix or '') then keys[#keys + 1] = k end end
  table.sort(keys)
  w.kvpFinds = w.kvpFinds or {}
  w.kvpFinds[#w.kvpFinds + 1] = { keys = keys, i = 0 }
  return #w.kvpFinds
end
function N.FindKvp(w, _, handle)
  local f = (w.kvpFinds or {})[handle]
  if not f then return nil end
  f.i = f.i + 1
  return f.keys[f.i]
end
function N.EndFindKvp(w, _, handle) if w.kvpFinds then w.kvpFinds[handle] = false end end

-- ---- players ------------------------------------------------------------------------------------------------------------------------------

local function onlineIds(w)
  local ids = {}
  for id, c in pairs(w.clients) do if not c.connecting then ids[#ids + 1] = id end end
  table.sort(ids)
  return ids
end
function S.GetPlayerName(w, _, src) local p = player(w, src) return p and p.name end
function S.GetNumPlayerIdentifiers(w, _, src) local p = player(w, src) return p and #p.identifiers or 0 end
function S.GetPlayerIdentifier(w, _, src, i) local p = player(w, src) return p and p.identifiers[num(i) + 1] end
function S.GetPlayerIdentifierByType(w, _, src, kind)
  local p = player(w, src)
  for _, id in ipairs(p and p.identifiers or {}) do if id:match('^([^:]+):') == kind then return id end end
end
function S.GetNumPlayerTokens(w, _, src) local p = player(w, src) return p and #p.tokens or 0 end
function S.GetPlayerToken(w, _, src, i) local p = player(w, src) return p and p.tokens[num(i) + 1] end
function S.GetNumPlayerIndices(w) return #onlineIds(w) end
function S.GetPlayerFromIndex(w, _, i) local id = onlineIds(w)[num(i) + 1] return id and tostring(id) end
function S.DoesPlayerExist(w, _, src) return player(w, src) ~= nil end
function S.GetPlayerPed(w, res, src) local p = player(w, src) return p and w:handle(res.realm, p.ped) or 0 end
function S.GetPlayerPing(w, _, src) return player(w, src) and w.latency * 2 or 0 end
function S.SetPlayerName(w, res, src, name)
  local p = player(w, src)
  local new = tostring(name or ''):sub(1, 200)
  if not p or new == '' or new == p.name then return false end
  local old = p.name
  p.name = new
  w:emit(w.server, 'onPlayerNameChanged', 'internal-net:' .. p.id, old, new, res.name)
  return true
end
function S.GetPlayerEndpoint(w, _, src) local p = player(w, src) return p and p.endpoint end
function S.GetPlayerGuid(w, _, src) local p = player(w, src) return p and tostring(148618792000000000 + p.id) end
function S.GetPlayerLastMsg() return 0 end
function S.GetPlayerRoutingBucket(w, _, src) local p = player(w, src) return p and p.ped and p.ped.bucket or 0 end
function S.SetPlayerRoutingBucket(w, _, src, b)
  local p, new = player(w, src), num(b)
  if not p or not p.ped or new < 0 then return end
  local old = p.ped.bucket or 0
  p.ped.bucket = new
  w:emit(w.server, 'onPlayerBucketChange', '', tostring(src), new, old) -- also when it stays the same
  w:syncScopes()
end
function S.DropPlayer(w, res, src, reason)
  local p = player(w, src)
  if not p then return end
  p.dropReason = reason
  w:send({ run = function() w:drop(p, reason, res.name, 1) end }, 0)
end
function S.GetHostId(w) return tostring(onlineIds(w)[1] or '') end

function C.PlayerId() return 128 end
function C.GetControlInstructionalButton(_, _, _, control) return 't_' .. tostring(control) end -- the game answers 't_E'
function C.GetControlInstructionalButtonsString(_, _, _, control) return 't_' .. tostring(control) end
function N.IsGameEnhancedVersion(w) return w.convars.gamename == 'gta5enhanced' end
function C.PlayerPedId(w, res) return w:handle(res.realm, res.realm.ped) end
C.GetPlayerPed = function(w, res, idx) local p = byIndex(w, res.realm, idx) return p and p.ped and visible(w, res.realm, p.ped) and w:handle(res.realm, p.ped) or 0 end
C.GetPlayerPedScriptIndex = C.GetPlayerPed
function C.GetPlayerServerId(w, res, idx) local p = byIndex(w, res.realm, idx) return p and p.id or 0 end
function C.GetPlayerFromServerId(w, res, id)
  local p = w.clients[num(id)]
  if not p or not p.ped or not visible(w, res.realm, p.ped) then return -1 end
  return indexOf(res.realm, p.id)
end
function C.GetPlayerName(w, res, idx) local p = byIndex(w, res.realm, idx) return p and p.name or '**Invalid**' end
function C.GetActivePlayers(w, res)
  local list = {}
  for _, id in ipairs(onlineIds(w)) do
    if visible(w, res.realm, w.clients[id].ped) then list[#list + 1] = indexOf(res.realm, id) end
  end
  return msgpack.pack(list)
end
function C.NetworkIsPlayerActive(w, res, idx) return byIndex(w, res.realm, idx) ~= nil end
C.NetworkIsSessionStarted, C.NetworkIsSessionActive = function() return true end, function() return true end
-- A session of its own, which character screens put the player in and wait for.
function C.NetworkStartSoloTutorialSession(_, res) res.realm.soloSession = true end
function C.NetworkEndTutorialSession(_, res) res.realm.soloSession = false end
function C.NetworkIsInTutorialSession(_, res) return res.realm.soloSession or false end
function C.NetworkPlayerGetName(w, res, idx) return C.GetPlayerName(w, res, idx) end
function C.NetworkGetPlayerIndexFromPed(w, res, h)
  local e = ent(w, res, h)
  return e and e.player and indexOf(res.realm, e.player) or -1
end
function C.IsPlayerDead(w, res, idx) local p = byIndex(w, res.realm, idx) return p and p.ped and p.ped.health <= 100 or false end
C.IsPlayerPlaying = function(w, res, idx) return not C.IsPlayerDead(w, res, idx) end
function C.SetPlayerModel(w, res, idx, model)
  local p = byIndex(w, res.realm, idx)
  if p and p.ped then w:newPed(p, signed(model)) end
end
-- The game gives the player a new ped: every handle and network id of the old one is dead; weapons, clothes and flags are gone.
function World:newPed(player, model)
  local old = player.ped
  local new = self:addEntity({ type = 'ped', model = model, pos = old.pos, heading = old.heading, bucket = old.bucket, owner = old.owner, player = old.player })
  local car, at = old.vehicle, nil
  for seat, ped in pairs(car and car.seats or {}) do if ped == old then at = seat end end
  player.ped = new
  self:removeEntity(old)
  if car then World.seat(new, car, at) end
end
function C.SetPlayerControl() end
function C.SetPlayerInvincible(w, res, idx, on) local p = byIndex(w, res.realm, idx) if p and p.ped then p.ped.invincible = truthy(on) end end
function C.GetPlayerInvincible(w, res, idx) local p = byIndex(w, res.realm, idx) return p and p.ped and p.ped.invincible or false end
function S.GetPlayerInvincible(w, _, src) local p = w.clients[num(src)] return p and p.ped and p.ped.invincible or false end
function N.IsPedAPlayer(w, res, h) local e = ent(w, res, h) return e and e.player ~= nil or false end

-- ---- entities ----------------------------------------------------------------------------------------------------------------------------------

local TYPES = { ped = 1, vehicle = 2, object = 3 }
function N.DoesEntityExist(w, res, h) return ent(w, res, h) ~= nil end
function S.GetEntityScript(w, res, h) local e = ent(w, res, h) return e and e.script and e.createdBy or nil end
function N.GetEntityType(w, res, h) local e = ent(w, res, h) return e and TYPES[e.type] or 0 end
function N.GetEntityModel(w, res, h) local e = ent(w, res, h) return e and signed(e.model) or 0 end
function N.GetEntityCoords(w, res, h) local e = ent(w, res, h) return e and e.pos or ZERO end
local function moveTo(w, e, p)
  e.pos = p
  if e.type == 'vehicle' then for _, ped in pairs(e.seats) do ped.pos = p end end
  if e.player or e.type == 'vehicle' then w:syncScopes() end
end
function N.SetEntityCoords(w, res, h, x, y, z) local e = ent(w, res, h) if e then moveTo(w, e, vec(x, y, z)) end end
N.SetEntityCoordsNoOffset = N.SetEntityCoords
C.SetEntityCoordsWithoutPlantsReset = N.SetEntityCoords
function C.SetPedCoordsKeepVehicle(w, res, h, x, y, z) local e = ent(w, res, h) if e then moveTo(w, e.vehicle or e, vec(x, y, z)) end end
N.GetEntityHeading, N.SetEntityHeading = getter('heading', 0.0), setter('heading', float)
function N.GetEntityRotation(w, res, h) local e = ent(w, res, h) return e and vector3(e.rot.x, e.rot.y, e.heading) or ZERO end
function N.SetEntityRotation(w, res, h, x, y, z) local e = ent(w, res, h) if e then e.rot = vec(x, y, z) e.heading = float(z) end end
N.GetEntityVelocity = getter('velocity', ZERO)
function N.SetEntityVelocity(w, res, h, x, y, z) local e = ent(w, res, h) if e then e.velocity = vec(x, y, z) end end
function N.GetEntitySpeed(w, res, h) local e = ent(w, res, h) return e and #e.velocity or 0.0 end
N.GetEntityHealth, N.GetEntityMaxHealth = getter('health', 0), getter('maxHealth', 0)
-- The server knows it for peds only.
function S.GetEntityMaxHealth(w, res, h) local e = ent(w, res, h) return e and e.type == 'ped' and e.maxHealth or 0 end
function C.SetEntityHealth(w, res, h, v)
  local e = ent(w, res, h)
  if not e then return end
  e.health = math.max(0, math.min(num(v), e.maxHealth))
  if e.type == 'ped' and e.health < 100 then e.health = 0 end
end
C.SetEntityMaxHealth, C.SetPedMaxHealth = setter('maxHealth', num), setter('maxHealth', num)
function C.IsEntityDead(w, res, h) local e = ent(w, res, h) return e == nil or e.health <= 0 end
C.IsPedDeadOrDying, C.IsPedFatallyInjured = C.IsEntityDead, C.IsEntityDead
N.GetPedArmour, N.SetPedArmour = getter('armour', 0), setter('armour', num)
local function by(state, set) return function(w, res, h, v) local e = ent(w, res, h) if e then e.by = e.by or {} e.by[state] = res.name end set(w, res, h, v) end end
N.FreezeEntityPosition = by('frozen', setter('frozen', truthy))
S.IsEntityPositionFrozen, C.IsEntityPositionFrozen = getter('frozen', false), getter('frozen', false)
C.SetEntityInvincible, C.SetEntityVisible = setter('invincible', truthy), by('visible', setter('visible', truthy))
function C.IsEntityVisible(w, res, h) local e = ent(w, res, h) return e and e.visible ~= false or false end
C.SetEntityAlpha, C.GetEntityAlpha = setter('alpha', num), getter('alpha', 255)
C.ResetEntityAlpha = function(w, res, h) local e = ent(w, res, h) if e then e.alpha = 255 end end
C.SetEntityCollision, C.SetBlockingOfNonTemporaryEvents, C.PlaceObjectOnGroundProperly, C.SetVehicleOnGroundProperly =
  function() end, function() end, function() return true end, function() return true end
function C.SetEntityAsMissionEntity(w, res, h) local e = ent(w, res, h) if e then e.mission = true end end
function C.IsEntityAMissionEntity(w, res, h) local e = ent(w, res, h) return e and e.mission or false end
function C.AddRelationshipGroup(w, res, name) return true, joaat(name) end
function C.IsPedHuman(w, res, h) local e = ent(w, res, h) return e ~= nil and e.type == 'ped' and not (e.modelName or ''):find('^a_c_') end
C.SetEntityAsNoLongerNeeded, C.SetVehicleAsNoLongerNeeded, C.SetPedAsNoLongerNeeded, C.SetObjectAsNoLongerNeeded =
  function(_, _, h) return nil, h end, function(_, _, h) return nil, h end, function(_, _, h) return nil, h end, function(_, _, h) return nil, h end
local function delete(w, res, h)
  local e = ent(w, res, h)
  if not e then return end
  if e.player then
    w:note('warnings', { where = w:where(res), message = 'tried to delete a player ped' })
    return
  end
  if not isServer(res) and e.byServer and w:protects() and w:ownerOf(e) == res.realm.id then
    w:note('warnings', { where = w:where(res), message = 'the server ignored the delete of its own entity: sv_protectServerEntities is on' })
  elseif isServer(res) or w:ownerOf(e) == res.realm.id or not e.net then w:removeEntity(e)
  else w:note('warnings', { where = w:where(res), message = 'deleted an entity this client does not own; request control first' }) end
end
N.DeleteEntity = delete
C.DeleteVehicle, C.DeletePed, C.DeleteObject = delete, delete, delete
function N.NetworkGetNetworkIdFromEntity(w, res, h) local e = ent(w, res, h) return e and e.net or 0 end
function N.NetworkGetEntityFromNetworkId(w, res, net)
  local e = w:entityByNet(num(net))
  if not e or not visible(w, res.realm, e) or (e.existsAt or 0) > w.clock then return 0 end
  return w:handle(res.realm, e)
end
C.NetToVeh, C.NetToPed, C.NetToObj, C.NetToEnt =
  N.NetworkGetEntityFromNetworkId, N.NetworkGetEntityFromNetworkId, N.NetworkGetEntityFromNetworkId, N.NetworkGetEntityFromNetworkId
C.VehToNet, C.PedToNet, C.ObjToNet = N.NetworkGetNetworkIdFromEntity, N.NetworkGetNetworkIdFromEntity, N.NetworkGetNetworkIdFromEntity
function C.NetworkDoesNetworkIdExist(w, res, net) local e = w:entityByNet(num(net)) return e ~= nil and visible(w, res.realm, e) end
C.NetworkDoesEntityExistWithNetworkId = C.NetworkDoesNetworkIdExist
function C.NetworkGetEntityIsNetworked(w, res, h) local e = ent(w, res, h) return e and e.net ~= nil or false end
function S.NetworkGetEntityOwner(w, res, h) local e = ent(w, res, h) return e and w:ownerOf(e) ~= 0 and e.owner or -1 end
function S.NetworkGetFirstEntityOwner(w, res, h) local e = ent(w, res, h) if e then w:ownerOf(e) end return e and e.firstOwner or -1 end
function C.NetworkGetEntityOwner(w, res, h) local e = ent(w, res, h) return e and w:ownerOf(e) ~= 0 and indexOf(res.realm, e.owner) or -1 end
function C.NetworkHasControlOfEntity(w, res, h) local e = ent(w, res, h) return e and (not e.net or w:ownerOf(e) == res.realm.id) or false end
function C.NetworkRequestControlOfEntity(w, res, h)
  local e = ent(w, res, h)
  if not e then return false end
  if not e.net or w:ownerOf(e) == res.realm.id then return true end
  w:send({ run = function()
    if e.deleted or res.realm.gone then return end
    local why = w:refusesControl(res.realm, e)
    if why then w:note('warnings', { where = w:where(res), message = 'the server refused NetworkRequestControlOfEntity: ' .. why }) return end
    e.owner = res.realm.id
  end })
  return false
end
function C.NetworkHasControlOfNetworkId(w, res, net) local e = w:entityByNet(num(net)) return e and w:ownerOf(e) == res.realm.id or false end
function C.NetworkRequestControlOfNetworkId(w, res, net)
  local e = w:entityByNet(num(net))
  return e and C.NetworkRequestControlOfEntity(w, res, w:handle(res.realm, e)) or false
end
C.SetNetworkIdExistsOnAllMachines, C.SetNetworkIdCanMigrate, C.NetworkRegisterEntityAsNetworked =
  function() end, function() end, function(w, res, h) local e = ent(w, res, h) if e and not e.net then e.net = w.nextNet w.nextNet = w.nextNet + 1 end end
function S.GetEntityRoutingBucket(w, res, h) local e = ent(w, res, h) return e and e.bucket or 0 end
function S.SetEntityRoutingBucket(w, res, h, b) local e = ent(w, res, h) if e then e.bucket = num(b) w:syncScopes() end end
function S.SetRoutingBucketPopulationEnabled(w, _, b, on) w.noPopulation[num(b)] = not truthy(on) or nil end
function S.SetRoutingBucketEntityLockdownMode(w, res, b, mode)
  if not w:lockdownMode(mode) then
    w:note('warnings', { where = w:where(res), message = ('%s is no entity lockdown mode here; the server ignores the call without a message'):format(tostring(mode)) })
    return
  end
  w.lockdown[num(b)] = mode
end
function S.GetEntityPopulationType(w, res, h) local e = ent(w, res, h) return e and e.type ~= 'object' and (e.population or 7) or 0 end -- sim:spawn(..., { population = 5 }) is a pedestrian of the game
S.SetEntityOrphanMode, S.GetEntityOrphanMode = setter('orphan', num), getter('orphan', 0)
S.SetEntityIgnoreRequestControlFilter = setter('freeControl', truthy)
S.SetEntityDistanceCullingRadius, S.SetPlayerCullingRadius = function() end, function() end

local function pool(w, res, kind, only)
  local list = {}
  for _, e in pairs(w.entities) do
    if e.type == kind and not e.deleted and (e.net or e.realmId == res.realm.id) and (not only or visible(w, res.realm, e)) and (e.existsAt or 0) <= w.clock then
      list[#list + 1] = w:handle(res.realm, e)
    end
  end
  table.sort(list)
  return msgpack.pack(list)
end
function S.GetAllPeds(w, res) return pool(w, res, 'ped') end
function S.GetAllVehicles(w, res) return pool(w, res, 'vehicle') end
function S.GetAllObjects(w, res) return pool(w, res, 'object') end
local POOLS = { CPed = 'ped', CVehicle = 'vehicle', CObject = 'object', CNetObject = 'object' }
function N.GetGamePool(w, res, name) return pool(w, res, POOLS[name] or 'none', not isServer(res)) end
function N.GetEntitiesInRadius(w, res, x, y, z, radius, kind, sorted, models)
  local at, list, far, want = vec(x, y, z), {}, {}, nil
  models = type(models) == 'string' and msgpack.unpack(models) or models
  if type(models) == 'table' and #models > 0 then want = {} for _, m in ipairs(models) do want[num(m) & 0xffffffff] = true end end
  for _, h in ipairs(msgpack.unpack(pool(w, res, ({ 'ped', 'vehicle', 'object' })[num(kind)] or 'none', not isServer(res)))) do
    local e = ent(w, res, h)
    far[h] = #(e.pos - at)
    if far[h] < num(radius) and (not want or want[e.model & 0xffffffff]) then list[#list + 1] = h end
  end
  if sorted and sorted ~= 0 then table.sort(list, function(a, b) return far[a] < far[b] end) end
  return msgpack.pack(list)
end

function C.GetOffsetFromEntityInWorldCoords(w, res, h, x, y, z)
  local e = ent(w, res, h)
  if not e then return ZERO end
  local a, o = math.rad(e.heading), vec(x, y, z)
  return vector3(e.pos.x + o.x * math.cos(a) - o.y * math.sin(a), e.pos.y + o.x * math.sin(a) + o.y * math.cos(a), e.pos.z + o.z)
end
function C.GetEntityForwardVector(w, res, h) local e = ent(w, res, h) local a = math.rad(e and e.heading or 0) return vector3(-math.sin(a), math.cos(a), 0.0) end
function C.GetEntityForwardX(w, res, h) return C.GetEntityForwardVector(w, res, h).x end
function C.GetEntityForwardY(w, res, h) return C.GetEntityForwardVector(w, res, h).y end
function C.IsEntityAVehicle(w, res, h) local e = ent(w, res, h) return e and e.type == 'vehicle' or false end
function C.IsEntityAPed(w, res, h) local e = ent(w, res, h) return e and e.type == 'ped' or false end
function C.IsEntityAnObject(w, res, h) local e = ent(w, res, h) return e and e.type == 'object' or false end
function C.AttachEntityToEntity(w, res, h, to) local e = ent(w, res, h) if e then e.attached = ent(w, res, to) end end
function N.DetachEntity(w, res, h) local e = ent(w, res, h) if e then e.attached = nil end end
function N.GetEntityAttachedTo(w, res, h) local e = ent(w, res, h) return e and e.attached and w:handle(res.realm, e.attached) or 0 end
function C.IsEntityAttached(w, res, h) local e = ent(w, res, h) return e and e.attached ~= nil or false end

-- ---- spawning --------------------------------------------------------------------------------------------------------------------------------------

local function assets(realm) realm.assets = realm.assets or {} return realm.assets end
local function request(kind) return function(w, res, name) local k = kind .. tostring(name) local a = assets(res.realm) a[k] = a[k] or w.clock + 30 end end
local function loaded(kind) return function(w, res, name) local at = assets(res.realm)[kind .. tostring(name)] return at ~= nil and at <= w.clock end end
local function release(kind) return function(_, res, name) assets(res.realm)[kind .. tostring(name)] = nil end end
C.RequestModel = function(w, res, m) request('m')(w, res, signed(m)) end
C.HasModelLoaded = function(w, res, m) return loaded('m')(w, res, signed(m)) end
C.SetModelAsNoLongerNeeded = function(w, res, m) release('m')(w, res, signed(m)) end
C.RequestAnimDict, C.HasAnimDictLoaded, C.RemoveAnimDict = request('d'), loaded('d'), release('d')
C.RequestAnimSet, C.HasAnimSetLoaded, C.RemoveAnimSet = request('s'), loaded('s'), release('s')
C.RequestStreamedTextureDict, C.HasStreamedTextureDictLoaded, C.SetStreamedTextureDictAsNoLongerNeeded = request('t'), loaded('t'), release('t')
C.RequestNamedPtfxAsset, C.HasNamedPtfxAssetLoaded, C.RemoveNamedPtfxAsset = request('p'), loaded('p'), release('p')
C.RequestWeaponAsset, C.HasWeaponAssetLoaded, C.RemoveWeaponAsset = request('w'), loaded('w'), release('w')
C.RequestScriptAudioBank = function() return true end
function C.DoesAnimDictExist() return true end
for _, n in ipairs({ 'RequestScaleformMovie', 'RequestScaleformMovieInstance', 'RequestScaleformMovieInteractive' }) do
  C[n] = function(w, res) res.realm.scaleforms = (res.realm.scaleforms or 0) + 1 return res.realm.scaleforms end
end
function C.HasScaleformMovieLoaded(_, _, h) return num(h) > 0 end
local function knownModel(w, _, m) return not w.plan.models or w.plan.models[tostring(unsigned(m))] ~= nil end
C.IsModelInCdimage, C.IsModelValid = knownModel, knownModel
function C.IsModelAVehicle(w, _, m) return not w.plan.models or w.plan.models[tostring(unsigned(m))] == 'vehicle' end
function C.IsModelAPed(w, _, m) return not w.plan.models or w.plan.models[tostring(unsigned(m))] == 'ped' end

local function spawn(w, res, kind, model, pos, heading, networked, viaClient)
  if not isServer(res) and not C.HasModelLoaded(w, res, model) then
    w:note('warnings', { where = w:where(res), message = ('created %s %s with model %d before the model was loaded; the game returns 0'):format(kind == 'object' and 'an' or 'a', kind, signed(model)) })
    return 0
  end
  local maker = viaClient or not isServer(res) and res.realm or nil
  local e = w:addEntity({
    type = kind, model = signed(model), pos = pos, heading = float(heading), networked = isServer(res) or truthy(networked),
    owner = maker and maker.id or 0, firstOwner = maker and maker.id, createdBy = res.name, realmId = res.realm.id,
    maxHealth = kind == 'vehicle' and 1000 or 200, health = kind == 'vehicle' and 1000 or 200, bucket = maker and maker.ped and maker.ped.bucket or 0,
    script = true, byServer = isServer(res), byClient = not isServer(res),
  })
  if kind == 'vehicle' then e.props.plate = ('%02d%s%03d'):format(e.id % 100, 'SIM', e.id % 1000) end
  if e.net then
    local own = isServer(res) and not viaClient
    w:send({ run = function()
      if e.deleted then return end
      if own then w:emit(w.server, 'serverEntityCreated', '', w.server.handleBase + e.id) else w:arrive(e, w:where(res)) end
    end }, own and 0 or nil)
  end
  return w:handle(res.realm, e), e
end
-- On the server CreateVehicle and CreateObject ask the nearest client to do it, in whatever bucket that one is: nobody online
-- means 0, and the entity exists a moment later.
local function spawnAnywhere(w, res, ...)
  if not isServer(res) then return (spawn(w, res, ...)) end
  local kind, model, pos, heading, networked = ...
  local maker, near = nil, math.huge
  for _, id in ipairs(onlineIds(w)) do
    local d = #(w.clients[id].ped.pos - pos)
    if d < near then maker, near = w.clients[id], d end
  end
  if not maker then return 0 end
  local h, e = spawn(w, res, kind, model, pos, heading, networked, maker)
  e.existsAt = w.clock + w.latency
  return h
end
function N.CreateVehicle(w, res, model, x, y, z, heading, networked)
  return spawnAnywhere(w, res, 'vehicle', model, vec(x, y, z), heading, networked)
end
function S.CreateVehicleServerSetter(w, res, model, kind, x, y, z, heading)
  local h, e = spawn(w, res, 'vehicle', model, vec(x, y, z), heading, true)
  e.props.kind = kind
  return h
end
function N.CreatePed(w, res, _, model, x, y, z, heading, networked)
  return (spawn(w, res, 'ped', model, vec(x, y, z), heading, networked))
end
function N.CreateObjectNoOffset(w, res, model, x, y, z, networked)
  local h = spawn(w, res, 'object', model, vec(x, y, z), 0.0, networked)
  return h
end
function N.CreateObject(w, res, model, x, y, z, networked) return spawnAnywhere(w, res, 'object', model, vec(x, y, z), 0.0, networked) end
function C.CreatePedInsideVehicle(w, res, veh, _, model, seat, networked)
  local v = ent(w, res, veh)
  local h, e = spawn(w, res, 'ped', model, v and v.pos or ZERO, 0.0, networked)
  if e and v then e.vehicle = v v.seats[num(seat)] = e end
  return h
end
function S.CreatePedInsideVehicle(w, res, veh, _, model, seat)
  local v, maker = ent(w, res, veh), w.clients[onlineIds(w)[1]]
  if not v or not maker or not visible(w, maker, v) then return 0 end -- goes to the first client, near or not
  local h, e = spawn(w, res, 'ped', model, v.pos, 0.0, true, maker)
  e.existsAt = w.clock + w.latency
  w:send({ run = function() if not v.deleted and not e.deleted then e.vehicle = v v.seats[num(seat)] = e end end })
  return h
end

-- ---- vehicles --------------------------------------------------------------------------------------------------------------------------------------------

function N.GetVehiclePedIsIn(w, res, ped, last)
  local e = ent(w, res, ped)
  if not e then return 0 end
  local v = e.vehicle or (truthy(last) and e.lastVehicle)
  return v and w:handle(res.realm, v) or 0
end
function C.IsPedInAnyVehicle(w, res, ped) local e = ent(w, res, ped) return e and e.vehicle ~= nil or false end
function C.IsPedInVehicle(w, res, ped, veh) local e = ent(w, res, ped) return e and e.vehicle ~= nil and e.vehicle == ent(w, res, veh) end
C.IsPedSittingInAnyVehicle, C.IsPedSittingInVehicle = C.IsPedInAnyVehicle, C.IsPedInVehicle
function C.IsPedOnFoot(w, res, ped) local e = ent(w, res, ped) return e and not e.vehicle or false end
function N.GetPedInVehicleSeat(w, res, veh, seat) local v = ent(w, res, veh) return v and w:handle(res.realm, v.seats[num(seat)]) or 0 end
function C.IsVehicleSeatFree(w, res, veh, seat) local v = ent(w, res, veh) return v and v.seats[num(seat)] == nil or false end
function World.seat(ped, vehicle, seat)
  if ped.vehicle then for s, p in pairs(ped.vehicle.seats) do if p == ped then ped.vehicle.seats[s] = nil end end end
  ped.lastVehicle = ped.vehicle or ped.lastVehicle
  ped.vehicle = vehicle
  if vehicle then
    vehicle.seats[seat or -1] = ped
    ped.pos = vehicle.pos
    if (seat or -1) == -1 and ped.player and vehicle.net then vehicle.owner = ped.player end
  end
end
function N.SetPedIntoVehicle(w, res, ped, veh, seat)
  local e, v = ent(w, res, ped), ent(w, res, veh)
  if e and v then World.seat(e, v, num(seat)) end
end
N.TaskWarpPedIntoVehicle = N.SetPedIntoVehicle
function N.TaskEnterVehicle(w, res, ped, veh, _, seat)
  local e, v = ent(w, res, ped), ent(w, res, veh)
  if e and v then w:send({ run = function() if not v.deleted then World.seat(e, v, num(seat)) end end }, 1500) end
end
function N.TaskLeaveVehicle(w, res, ped) local e = ent(w, res, ped) if e then World.seat(e, nil) end end
N.TaskLeaveAnyVehicle = N.TaskLeaveVehicle
local function plate(v) return ('%-8s'):format(tostring(v or ''):sub(1, 8)):upper() end
N.GetVehicleNumberPlateText, N.SetVehicleNumberPlateText = prop('plate', nil), setProp('plate', plate)
N.GetVehicleDoorLockStatus, N.SetVehicleDoorsLocked = prop('locked', 1), setProp('locked', num)
N.GetVehicleEngineHealth, C.SetVehicleEngineHealth = prop('engineHealth', 1000.0), setProp('engineHealth', float)
function N.GetVehicleType(w, res, h) local e = ent(w, res, h) return e and e.type == 'vehicle' and (e.props.kind or 'automobile') or nil end -- the kind it was created with
N.GetVehicleBodyHealth, N.SetVehicleBodyHealth = prop('bodyHealth', 1000.0), setProp('bodyHealth', float)
N.GetVehiclePetrolTankHealth, C.SetVehiclePetrolTankHealth = prop('tankHealth', 1000.0), setProp('tankHealth', float)
N.GetVehicleDirtLevel, N.SetVehicleDirtLevel = prop('dirt', 0.0), setProp('dirt', float)
C.GetVehicleFuelLevel, C.SetVehicleFuelLevel = prop('fuel', 65.0), setProp('fuel', float)
function C.SetVehicleEngineOn(w, res, h, on) local e = ent(w, res, h) if e then e.props.engine = truthy(on) end end
N.GetIsVehicleEngineRunning = prop('engine', false)
function N.SetVehicleColours(w, res, h, a, b) local e = ent(w, res, h) if e then e.props.color1, e.props.color2 = num(a), num(b) end end
function N.GetVehicleColours(w, res, h) local e = ent(w, res, h) return nil, e and e.props.color1 or 0, e and e.props.color2 or 0 end
function C.SetVehicleExtraColours(w, res, h, a, b) local e = ent(w, res, h) if e then e.props.pearl, e.props.wheel = num(a), num(b) end end
function N.GetVehicleExtraColours(w, res, h) local e = ent(w, res, h) return nil, e and e.props.pearl or 0, e and e.props.wheel or 0 end
function C.SetVehicleMod(w, res, h, slot, i) local e = ent(w, res, h) if e then e.props['mod' .. num(slot)] = num(i) end end
function C.GetVehicleMod(w, res, h, slot) local e = ent(w, res, h) return e and e.props['mod' .. num(slot)] or -1 end
function C.ToggleVehicleMod(w, res, h, slot, on) local e = ent(w, res, h) if e then e.props['toggle' .. num(slot)] = truthy(on) end end
function C.IsToggleModOn(w, res, h, slot) local e = ent(w, res, h) return e and e.props['toggle' .. num(slot)] or false end
function C.SetVehicleFixed(w, res, h)
  local e = ent(w, res, h)
  if e then e.props.engineHealth, e.props.bodyHealth, e.props.tankHealth, e.health = 1000.0, 1000.0, 1000.0, 1000 end
end
C.SetVehicleDeformationFixed, C.SetVehicleModKit = function() end, function() end
C.GetVehicleClass = prop('class', 0)
C.GetDisplayNameFromVehicleModel = function(w, _, m) return w.plan.modelNames and w.plan.modelNames[tostring(unsigned(m))] or 'CARNOTFOUND' end
C.GetVehicleModelNumberOfSeats, C.GetVehicleMaxNumberOfPassengers = function() return 4 end, function() return 3 end

-- ---- weapons ------------------------------------------------------------------------------------------------------------------------------------------------

local function guns(e) e.weapons = e.weapons or {} return e.weapons end
function N.GiveWeaponToPed(w, res, h, weapon, ammo, _, equip)
  local e = ent(w, res, h)
  if not e then return end
  local list, key = guns(e), signed(weapon)
  list[key] = (list[key] or 0) + num(ammo)
  if truthy(equip) then e.weapon = key end
end
function C.HasPedGotWeapon(w, res, h, weapon) local e = ent(w, res, h) return e and guns(e)[signed(weapon)] ~= nil or false end
function N.RemoveWeaponFromPed(w, res, h, weapon) local e = ent(w, res, h) if e then guns(e)[signed(weapon)] = nil if e.weapon == signed(weapon) then e.weapon = nil end end end
function N.RemoveAllPedWeapons(w, res, h) local e = ent(w, res, h) if e then e.weapons, e.weapon = {}, nil end end
function N.SetPedAmmo(w, res, h, weapon, ammo) local e = ent(w, res, h) if e and guns(e)[signed(weapon)] then e.weapons[signed(weapon)] = num(ammo) end end
function C.GetAmmoInPedWeapon(w, res, h, weapon) local e = ent(w, res, h) return e and guns(e)[signed(weapon)] or 0 end
function C.AddAmmoToPed(w, res, h, weapon, ammo) local e = ent(w, res, h) if e and guns(e)[signed(weapon)] then e.weapons[signed(weapon)] = e.weapons[signed(weapon)] + num(ammo) end end
local UNARMED = signed(joaat('WEAPON_UNARMED'))
function N.SetCurrentPedWeapon(w, res, h, weapon) local e = ent(w, res, h) if e and (guns(e)[signed(weapon)] or signed(weapon) == UNARMED) then e.weapon = signed(weapon) end end
function N.GetSelectedPedWeapon(w, res, h) local e = ent(w, res, h) return e and e.weapon or UNARMED end
S.GetCurrentPedWeapon = N.GetSelectedPedWeapon
function C.GetCurrentPedWeapon(w, res, h) local g = N.GetSelectedPedWeapon(w, res, h) return g ~= UNARMED, g end
-- What IsPedArmed asks for: 1 melee, 2 explosives, 4 all others. Without a bit the answer is always false.
local KIND = {}
for kind, names in pairs({
  [1] = 'unarmed dagger bat bottle crowbar flashlight golfclub hammer hatchet knuckle knife machete switchblade nightstick wrench battleaxe poolcue stone_hatchet candycane',
  [2] = 'grenade bzgas molotov stickybomb proxmine snowball pipebomb ball smokegrenade flare',
}) do for name in names:gmatch('%S+') do KIND[signed(joaat('WEAPON_' .. name:upper()))] = kind end end
function C.IsPedArmed(w, res, h, kinds)
  local gun = N.GetSelectedPedWeapon(w, res, h)
  return gun ~= UNARMED and floor(num(kinds)) & (KIND[gun] or 4) ~= 0
end

-- ---- HTTP -----------------------------------------------------------------------------------------------------------------------------------------------------

function S.PerformHttpRequestInternalEx(w, res, blob)
  local req = msgpack.unpack(blob)
  w.httpToken = (w.httpToken or 0) + 1
  local token = w.httpToken
  w.requests[#w.requests + 1] = { url = req.url, method = req.method, data = req.data, headers = req.headers, resource = res.name }
  local reply
  for _, h in ipairs(w.http) do
    if req.url:find(h.pattern) then reply = type(h.reply) == 'function' and h.reply(req) or h.reply break end
  end
  if not reply then
    w:note('warnings', { where = w:where(res), message = ('HTTP %s %s has no mock; it fails with status 0'):format(req.method, req.url) })
    reply = { status = 0 }
  end
  if type(reply) == 'string' then reply = { body = reply } end
  local body = reply.body
  if type(body) == 'table' then body = json.encode(body) end
  local status = reply.status or 200
  w:send({ run = function()
    if res.status == 'stopped' then return end
    -- From 400 on the server hands over no body and no headers: the answer is only in the text of the error.
    local good = status > 0 and status < 400
    w:dispatch(res.realm, '__cfx_internal:httpResponse',
      World.packArgs(token, status, good and body or nil, good and reply.headers or {}, not good and ('HTTP %d: %s'):format(status, body or '') or nil), '', res)
  end }, reply.delay or 60)
  return token
end
function S.SetHttpHandler(_, res, ref) res.httpHandler = ref end

-- ---- NUI --------------------------------------------------------------------------------------------------------------------------------------------------------

function C.SendNuiMessage(w, res, text)
  local ok, data = pcall(json.decode, text)
  if not ok then w:note('errors', { where = w:where(res), kind = 'script', message = 'SendNUIMessage got invalid JSON' }) end
  if text:gsub('\\.', ''):gsub('"[^"]*"', ''):find('[NI]') then -- only NaN and Infinity have capitals outside strings
    w:note('errors', { where = w:where(res), kind = 'script', message = 'SendNUIMessage got NaN or infinity; FiveM drops the whole message: ' .. text:sub(1, 160) })
    return false
  end
  if not res.def.uiPage then w:note('warnings', { where = w:where(res), message = 'SendNUIMessage in a resource without ui_page' }) end
  local list = res.realm.nuiMessages
  list[#list + 1] = { resource = res.name, data = data, text = text, t = floor(w.clock) }
  if w.onNuiMessage then w.onNuiMessage(res, data) end
  return true
end
function C.SendLoadingScreenMessage(w, res, text)
  local realm = res.realm
  if realm.loadingDone then return false end
  realm.loadingMessages = realm.loadingMessages or {}
  realm.loadingMessages[#realm.loadingMessages + 1] = { resource = res.name, data = json.decode(text), text = text, t = floor(w.clock) }
  return true
end
-- Focus is a vote per resource: the game gets its input back when nobody holds one (ResourceUIScripting.cpp).
function World.countFocus(realm)
  realm.nuiFocus, realm.nuiKeepInput = { false, false }, false
  for name, v in pairs(realm.nuiVotes) do
    if v[1] or v[2] then
      realm.nuiFocus = { realm.nuiFocus[1] or v[1], realm.nuiFocus[2] or v[2], name }
      realm.nuiKeepInput = realm.nuiKeepInput or v.keep or false
    end
  end
end
local function votes(res)
  local v = res.realm.nuiVotes[res.name] or {}
  res.realm.nuiVotes[res.name] = v
  return v
end
function C.SetNuiFocus(w, res, focus, cursor)
  if not res.def.uiPage then
    w:note('warnings', { where = w:where(res), message = 'SetNuiFocus does nothing in a resource without ui_page' })
    return
  end
  local v = votes(res)
  v[1], v[2] = truthy(focus), truthy(cursor)
  World.countFocus(res.realm)
end
function C.SetNuiFocusKeepInput(_, res, keep) votes(res).keep = truthy(keep) World.countFocus(res.realm) end
function C.IsNuiFocused(_, res) return res.realm.nuiFocus[1] end
function C.IsNuiFocusKeepingInput(_, res) return res.realm.nuiKeepInput or false end
function C.RegisterNuiCallbackType(_, res, name) res.realm.nuiCallbacks[res.name .. '/' .. name] = { res = res } end
function C.RegisterNuiCallback(_, res, name, ref) res.realm.nuiCallbacks[res.name .. '/' .. name] = { res = res, ref = ref } end
C.RegisterRawNuiCallback = C.RegisterNuiCallback

-- ---- input ------------------------------------------------------------------------------------------------------------------------------------------------------

local function blocked(realm, c) return realm.nuiFocus[1] and not realm.nuiKeepInput or realm.disabled and realm.disabled[num(c)] == realm.frames end
local function ctl(realm, c)
  if realm.asked then realm.asked[num(c)] = true end -- drive.lua: the keys the scripts look at here
  return realm.controls[num(c)] or {}
end
function C.IsControlPressed(_, res, _, c) return not blocked(res.realm, c) and ctl(res.realm, c).down or false end
function C.IsControlJustPressed(_, res, _, c) return not blocked(res.realm, c) and ctl(res.realm, c).pressedFrame == res.realm.frames end
function C.IsControlJustReleased(_, res, _, c) return not blocked(res.realm, c) and ctl(res.realm, c).releasedFrame == res.realm.frames end
function C.IsControlReleased(w, res, p, c) return not C.IsControlPressed(w, res, p, c) end
function C.IsDisabledControlPressed(_, res, _, c) return ctl(res.realm, c).down or false end
function C.IsDisabledControlJustPressed(_, res, _, c) return ctl(res.realm, c).pressedFrame == res.realm.frames end
function C.IsDisabledControlJustReleased(_, res, _, c) return ctl(res.realm, c).releasedFrame == res.realm.frames end
function C.DisableControlAction(_, res, _, c, off) res.realm.disabled = res.realm.disabled or {} if truthy(off) then res.realm.disabled[num(c)] = res.realm.frames end end
function C.EnableControlAction(_, res, _, c) if res.realm.disabled then res.realm.disabled[num(c)] = nil end end
C.DisableAllControlActions = function(_, res) res.realm.disabled = setmetatable({}, { __index = function() return res.realm.frames end }) end
function C.IsControlEnabled(_, res, _, c) return not blocked(res.realm, c) end
C.IsUsingKeyboard, C.IsInputDisabled = function() return true end, function() return true end
function C.RegisterKeyMapping(_, res, command, description, mapper, key)
  res.realm.keymaps[#res.realm.keymaps + 1] = { command = command, description = description, mapper = mapper, key = key, resource = res.name }
end

-- ---- text, notifications, blips, screen --------------------------------------------------------------------------------------------------------------------------

local function begin(_, res, entry) res.realm.text = { entry = entry, parts = {} } end
local function finish(kind)
  return function(w, res)
    local t = res.realm.text or { parts = {} }
    local text, custom = table.concat(t.parts), w.textEntries and w.textEntries[t.entry]
    if custom then
      local i = 0
      text = custom:gsub('~[a1]~', function() i = i + 1 return t.parts[i] or '' end)
    end
    res.realm.texts = res.realm.texts or {}
    local last = res.realm.texts[#res.realm.texts]
    if not (last and last.kind == kind and last.text == text and w.clock - last.last < 200) then
      last = { kind = kind, text = text, entry = t.entry, t = floor(w.clock) }
      res.realm.texts[#res.realm.texts + 1] = last
    end
    last.last = w.clock
    return kind == 'notification' and #res.realm.texts or nil
  end
end
C.BeginTextCommandThefeedPost, C.SetNotificationTextEntry = begin, begin
C.BeginTextCommandDisplayHelp, C.SetTextComponentFormat = begin, begin
C.BeginTextCommandDisplayText, C.SetTextEntry = begin, begin
C.BeginTextCommandPrint = begin
C.AddTextComponentSubstringPlayerName = function(_, res, s) if res.realm.text then table.insert(res.realm.text.parts, tostring(s or '')) end end
C.AddTextComponentString, C.AddTextComponentSubstringKeyboardDisplay = C.AddTextComponentSubstringPlayerName, C.AddTextComponentSubstringPlayerName
C.AddTextComponentInteger = C.AddTextComponentSubstringPlayerName
C.EndTextCommandThefeedPostTicker, C.DrawNotification = finish('notification'), finish('notification')
C.EndTextCommandThefeedPostMessagetext = finish('notification')
C.EndTextCommandDisplayHelp, C.DisplayHelpTextFromStringLabel = finish('help'), finish('help')
function C.DisplayHelpTextThisFrame(w, res, entry) begin(w, res, entry) C.EndTextCommandDisplayHelp(w, res) end
C.EndTextCommandDisplayText, C.DrawText = finish('text'), finish('text')
C.EndTextCommandPrint = finish('subtitle')
function N.AddTextEntry(w, res, key, text) w.textEntries = w.textEntries or {} w.textEntries[key] = text end
-- GetLabelText is an alias of this name. The texts of the game are not here: without AddTextEntry the answer is 'NULL', as for a missing text.
function C.GetStreetNameAtCoord() return nil, 1, 0 end -- every place lies on the same street, without a crossing
function C.GetStreetNameFromHashKey(_, _, hash) return hash == 0 and '' or 'Test Street' end
function C.GetFilenameForAudioConversation(w, _, key) return (w.textEntries or {})[key] or 'NULL' end

local function blip(kind) return function(w, res, a, b, c)
  local list = res.realm.blips or {}
  res.realm.blips = list
  list[#list + 1] = { kind = kind, pos = kind == 'coord' and vec(a, b, c) or nil, target = kind ~= 'coord' and a or nil, resource = res.name, sprite = 1 }
  return #list
end end
C.AddBlipForCoord, C.AddBlipForEntity, C.AddBlipForRadius, C.AddBlipForArea = blip('coord'), blip('entity'), blip('coord'), blip('coord')
local function blipOf(res, h) return (res.realm.blips or {})[num(h)] or nil end
function C.DoesBlipExist(_, res, h) return blipOf(res, h) ~= nil end
function C.RemoveBlip(_, res, h) if blipOf(res, h) then res.realm.blips[num(h)] = false end return nil, 0 end
for name, field in pairs({ SetBlipSprite = 'sprite', SetBlipColour = 'colour', SetBlipScale = 'scale', SetBlipDisplay = 'display', SetBlipAsShortRange = 'short', SetBlipRoute = 'route' }) do
  C[name] = function(_, res, h, v) local b = blipOf(res, h) if b then b[field] = v end end
end
function C.GetBlipSprite(_, res, h) local b = blipOf(res, h) return b and b.sprite or 0 end
function C.SetBlipCoords(_, res, h, x, y, z) local b = blipOf(res, h) if b then b.pos = vec(x, y, z) end end
function C.GetBlipCoords(_, res, h) local b = blipOf(res, h) return b and b.pos or ZERO end
C.BeginTextCommandSetBlipName = begin
function C.EndTextCommandSetBlipName(_, res, h) local b = blipOf(res, h) if b and res.realm.text then b.name = table.concat(res.realm.text.parts) end end
function C.SetNewWaypoint(_, res, x, y) res.realm.waypoint = vector3(float(x), float(y), 0.0) end

function C.DoScreenFadeOut(w, res, ms) res.realm.fade = { to = 'out', at = w.clock + num(ms), by = res.name } end
function C.DoScreenFadeIn(w, res, ms) res.realm.fade = { to = 'in', at = w.clock + num(ms) } end
function C.IsScreenFadedOut(w, res) local f = res.realm.fade return f ~= nil and f.to == 'out' and f.at <= w.clock end
function C.IsScreenFadedIn(w, res) local f = res.realm.fade return f == nil or (f.to == 'in' and f.at <= w.clock) end
function C.IsScreenFadingOut(w, res) local f = res.realm.fade return f ~= nil and f.to == 'out' and f.at > w.clock end
function C.IsScreenFadingIn(w, res) local f = res.realm.fade return f ~= nil and f.to == 'in' and f.at > w.clock end
function C.GetFrameTime(w) return w.frame / 1000 end
function C.GetFrameCount(_, res) return res.realm.frames or 0 end
function C.GetNetworkTime(w) return floor(w.clock) + 100000 end
C.GetNetworkTimeAccurate = C.GetNetworkTime
C.GetActiveScreenResolution, C.GetScreenResolution = function() return nil, 1920, 1080 end, function() return nil, 1280, 720 end
C.GetAspectRatio, C.GetSafeZoneSize = function() return 1.7777778 end, function() return 1.0 end
C.IsPauseMenuActive, C.IsHudHidden, C.IsRadarHidden = function() return false end, function() return false end, function() return false end
C.GetVehiclePedIsUsing = N.GetVehiclePedIsIn
function C.GetCloudTimeAsInt(w) return w.epoch + floor(w.clock / 1000) end

-- ---- world queries and tasks -----------------------------------------------------------------------------------------------------------------------------------------

function C.GetDistanceBetweenCoords(_, _, x1, y1, z1, x2, y2, z2, useZ)
  local a, b = vec(x1, y1, z1), vec(x2, y2, z2)
  if not truthy(useZ) then a, b = vector3(a.x, a.y, 0.0), vector3(b.x, b.y, 0.0) end
  return #(a - b)
end
function C.Vdist(_, _, x1, y1, z1, x2, y2, z2) return #(vec(x1, y1, z1) - vec(x2, y2, z2)) end
function C.Vdist2(w, res, ...) local d = C.Vdist(w, res, ...) return d * d end
-- The ground is known only where the map is loaded: around the player, or where a script asked for the collision a moment ago.
function C.GetGroundZFor_3dCoord(w, res, x, y, z)
  local ped, asked = res.realm.ped, res.realm.ground
  local at = vec(x, y, 0.0)
  local there = ped and #(at.xy - ped.pos.xy) <= SCOPE or asked and asked.at < w.clock and #(at.xy - asked.pos.xy) <= SCOPE
  return there or false, there and float(z) - 1.0 or 0.0
end
function C.RequestCollisionAtCoord(w, res, x, y, z)
  local ground = res.realm.ground
  if not ground or #(ground.pos - vec(x, y, z)) > 50.0 then res.realm.ground = { pos = vec(x, y, z), at = w.clock + 200 } end
  return true
end
C.HasCollisionLoadedAroundEntity = function() return true end
-- How long clips last: two seconds, or what the spec said with sim:clip().
local function clipSeconds(w, dict, name) return (w.clips or {})[tostring(dict) .. ' ' .. tostring(name)] or 2.0 end
function C.TaskPlayAnim(w, res, h, dict, name, _, _, duration, flag, from)
  local e = ent(w, res, h)
  if not e then return end
  if not C.HasAnimDictLoaded(w, res, dict) then
    w:note('warnings', { where = w:where(res), message = ('TaskPlayAnim before the dictionary %s was loaded'):format(tostring(dict)) })
    return
  end
  e.anim = { dict = dict, name = name, stop = num(duration) > 0 and w.clock + num(duration) or math.huge, start = w.clock - num(from) * clipSeconds(w, dict, name) * 1000, loop = floor(num(flag)) % 2 == 1 }
end
function C.IsEntityPlayingAnim(w, res, h, dict, name)
  local e = ent(w, res, h)
  return e and e.anim ~= nil and e.anim.dict == dict and e.anim.name == name and e.anim.stop > w.clock or false
end
function C.GetEntityAnimCurrentTime(w, res, h, dict, name)
  if not C.IsEntityPlayingAnim(w, res, h, dict, name) then return 0.0 end
  local anim = ent(w, res, h).anim
  local phase = (w.clock - (anim.start or 0)) / (clipSeconds(w, dict, name) * 1000)
  return float(anim.loop and phase % 1.0 or math.min(phase, 1.0))
end
function C.GetEntityAnimTotalTime(w, res, h, dict, name)
  return C.IsEntityPlayingAnim(w, res, h, dict, name) and clipSeconds(w, dict, name) * 1000.0 or 0.0
end
function C.GetAnimDuration(w, _, dict, name) return float(clipSeconds(w, dict, name)) end
local function clearTasks(w, res, h) local e = ent(w, res, h) if e then e.anim, e.scenario = nil, nil end end
N.ClearPedTasks, N.ClearPedTasksImmediately, C.ClearPedSecondaryTask = clearTasks, clearTasks, clearTasks
C.StopAnimTask = clearTasks
function C.TaskStartScenarioInPlace(w, res, h, name) local e = ent(w, res, h) if e then e.scenario = name end end
function C.IsPedUsingScenario(w, res, h, name) local e = ent(w, res, h) return e and e.scenario == name or false end
function C.NetworkResurrectLocalPlayer(w, res, x, y, z, heading)
  local p = res.realm.ped
  p.pos, p.heading, p.health = vec(x, y, z), float(heading), p.maxHealth
end
function C.ShutdownLoadingScreen(w, res) -- ends the page too, unless a loadscreen asked for a manual shutdown
  for _, def in pairs(w.defs) do if (def.meta or {}).loadscreen_manual_shutdown then return end end
  res.realm.loadingDone = true
end
function C.ShutdownLoadingScreenNui(_, res) res.realm.loadingDone = true end
C.GetSoundId = function(_, res) res.realm.sounds = (res.realm.sounds or 0) + 1 return res.realm.sounds end
C.IsPedMale = function(w, res, h) local e = ent(w, res, h) return e == nil or signed(e.model) ~= signed(joaat('mp_f_freemode_01')) end

return { shared = N, server = S, client = C }
