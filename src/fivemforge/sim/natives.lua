--[[
  What natives do in the simulated world. `N` holds behaviour for both sides, `S` server only, `C` client only.
  Each entry gets (world, resource, ...) with the arguments the Lua wrapper would pass to the game and
  returns the main result followed by the out-parameters.

  A native without an entry here still exists on the sides where the game has it: it returns the neutral
  value of its type and is listed in the report under `defaulted`, so a test can mock it.

  Param codes used by prelude.lua: s string, h hash, o object, f function, x anything else.
  Return codes: b BOOL, o object, v void, - void with out-parameters, x anything else.
]]
local World, part = ...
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

-- ---- resource and runtime ------------------------------------------------------------------------------------------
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

-- ---- convars, commands, permissions --------------------------------------------------------------------------------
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

-- ---- state bags ----------------------------------------------------------------------------------------------------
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

-- ---- key-value storage ---------------------------------------------------------------------------------------------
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

local own = { -- what the parts below share
  floor = floor, ZERO = ZERO, SCOPE = SCOPE, num = num, truthy = truthy, vec = vec, unsigned = unsigned, signed = signed, isServer = isServer,
  ent = ent, visible = visible, getter = getter, setter = setter, prop = prop, setProp = setProp, float = float, player = player,
  indexOf = indexOf, byIndex = byIndex,
}
part('natives_beings.lua', World, N, S, C, own)
part('natives_client.lua', World, N, S, C, own)

return { shared = N, server = S, client = C }
