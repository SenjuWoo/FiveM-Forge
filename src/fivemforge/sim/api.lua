--[[
  What a *_spec.lua file can use: describe / it / before_each / after_each, expect, Sim and players.
  Documented for spec authors in the guide topic `testing`. Values cross into resources as msgpack, exactly as
  events and exports do, so functions become callable references and entity wrappers keep their identity.
]]
local World = ...
local floor = math.floor

-- ---- formatting and comparing ----------------------------------------------------------------------------

local function show(v, depth)
  depth = depth or 0
  if type(v) == 'string' then return ('%q'):format(v) end
  if type(v) ~= 'table' then return tostring(v) end
  if getmetatable(v) and getmetatable(v).__tostring then return tostring(v) end
  if depth > 4 then return '{...}' end
  local parts, n = {}, #v
  for i = 1, math.min(n, 20) do parts[#parts + 1] = show(v[i], depth + 1) end
  local keys = {}
  for k in pairs(v) do if not (math.type(k) == 'integer' and k >= 1 and k <= n) then keys[#keys + 1] = k end end
  table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
  for i = 1, math.min(#keys, 20) do
    local k = keys[i]
    parts[#parts + 1] = (type(k) == 'string' and k or '[' .. tostring(k) .. ']') .. ' = ' .. show(v[k], depth + 1)
  end
  if n > 20 or #keys > 20 then parts[#parts + 1] = '...' end
  return '{ ' .. table.concat(parts, ', ') .. ' }'
end

local function same(a, b)
  if a == b then return true end
  if type(a) ~= 'table' or type(b) ~= 'table' then return false end
  for k, v in pairs(a) do if not same(v, b[k]) then return false end end
  for k in pairs(b) do if a[k] == nil then return false end end
  return true
end

local function subset(a, part)
  if type(a) ~= 'table' or type(part) ~= 'table' then return same(a, part) end
  for k, v in pairs(part) do if not subset(a[k], v) then return false end end
  return true
end

local Expect = {}
Expect.__index = Expect
local function check(self, ok, text)
  if self.negate then ok = not ok end
  if not ok then
    local value = show(self.value)
    if #value > 500 then value = value:sub(1, 500) .. '...' end
    error({ expectation = ('expected %s %s%s%s'):format(value, self.negate and 'not ' or '', text, self.label and ' (' .. self.label .. ')' or '') }, 3)
  end
  return self
end
function Expect:is(v) return check(self, self.value == v, 'to be ' .. show(v)) end
function Expect:equals(v) return check(self, same(self.value, v), 'to equal ' .. show(v)) end
function Expect:has(v)
  local hit = false
  if type(self.value) == 'string' then hit = self.value:find(tostring(v), 1, true) ~= nil
  elseif type(self.value) == 'table' then
    if type(v) == 'table' then hit = subset(self.value, v) end
    for _, x in pairs(self.value) do
      if hit then break end
      hit = subset(x, v) or type(v) == 'string' and type(x) == 'string' and x:find(v, 1, true) ~= nil
    end
  end
  return check(self, hit, 'to contain ' .. show(v))
end
function Expect:matches(p) return check(self, type(self.value) == 'string' and self.value:find(p) ~= nil, 'to match ' .. show(p)) end
function Expect:truthy() return check(self, self.value and true or false, 'to be truthy') end
function Expect:falsy() return check(self, not self.value, 'to be falsy') end
function Expect:exists() return check(self, self.value ~= nil, 'to exist') end
function Expect:near(v, eps)
  local d = type(self.value) == 'number' and math.abs(self.value - v) or #(self.value - v)
  return check(self, d <= (eps or 0.01), ('to be within %s of %s'):format(eps or 0.01, show(v)))
end
function Expect:above(v) return check(self, self.value > v, 'to be above ' .. show(v)) end
function Expect:below(v) return check(self, self.value < v, 'to be below ' .. show(v)) end
function Expect:count(n)
  local c = 0
  for _ in pairs(self.value) do c = c + 1 end
  return check(self, c == n, ('to have %d entries, it has %d'):format(n, c))
end
function Expect:type(t) return check(self, type(self.value) == t, 'to be a ' .. t) end
function Expect:fails(pattern)
  local ok, err = pcall(self.value)
  if type(err) == 'table' then err = err.expectation or show(err) end
  return check(self, not ok and (not pattern or tostring(err):find(pattern) ~= nil), 'to fail' .. (pattern and ' with ' .. show(pattern) or '') .. (ok and '' or ', it said ' .. tostring(err)))
end
-- Familiar names from other test libraries.
Expect.toBe, Expect.toEqual, Expect.toContain, Expect.toMatch = Expect.is, Expect.equals, Expect.has, Expect.matches
Expect.toBeTruthy, Expect.toBeFalsy, Expect.toBeCloseTo = Expect.truthy, Expect.falsy, Expect.near

-- expect(x):is(1) and expect(x).is(1) mean the same: with a dot the first argument would become `self`, and a check could pass by accident.
local Bound = { __index = function(e, name)
  if name == 'value' or name == 'label' or name == 'negate' then return nil end
  local method = Expect[name]
  if type(method) ~= 'function' then
    local names = {}
    for k in pairs(Expect) do if not k:find('^_') then names[#names + 1] = k end end
    table.sort(names)
    error(('expect() has no %q; it has never, %s'):format(tostring(name), table.concat(names, ', ')), 2)
  end
  return function(first, ...)
    if rawequal(first, e) then return method(e, ...) end
    return method(e, first, ...)
  end
end }

local function expect(value, label)
  local e = setmetatable({ value = value, label = label }, Bound)
  e.never = setmetatable({ value = value, label = label, negate = true }, Bound)
  return e
end

-- ---- payload helpers ------------------------------------------------------------------------------------------

local function decode(payload)
  local v = msgpack.unpack(payload)
  return type(v) == 'table' and v or {}
end

-- ---- players ----------------------------------------------------------------------------------------------------

local Player = {}
function Player.__index(p, key) if key == 'refused' then return p.realm.refused end return Player[key] end
Player.__tostring = function(p) return ('player %d'):format(p.id) end

local function wrapPlayer(sim, realm)
  return setmetatable({ sim = sim, realm = realm, id = realm.id, source = realm.id, name = realm.name }, Player)
end

-- Send a net event straight to the server, the way a modified client would. Client scripts are not involved.
function Player:emit(name, ...)
  self.sim.world:toServer(self.realm, name, World.packArgs(...), 'raw')
  self.sim:advance(self.sim.world.latency)
  return self
end
-- An entity this client creates, by a cheat menu or by its game (population 1 to 5): lockdown and entityCreating decide.
-- Returns the entity, or nil when the server removed it.
function Player:create(kind, model, pos, fields)
  local f = { owner = self.id, firstOwner = self.id, byClient = true, script = true, bucket = self.realm.ped.bucket }
  for k, v in pairs(fields or {}) do f[k] = v end
  local e, w = self.sim:spawn(kind, model, pos or self.realm.ped.pos, f), self.sim.world
  e.existsAt = w.clock + w.latency
  w:send({ run = function() w:arrive(e, 'client' .. self.id) end })
  self.sim:advance(w.latency)
  return not e.deleted and e or nil
end
-- Trigger a local event on this client, as another client script would.
function Player:trigger(name, ...) self.sim.world:emit(self.realm, name, '', ...) return self end

local function eventsOf(self, name, kind, to)
  local list = {}
  for _, e in ipairs(self.sim.world.events) do
    if e.kind == 'net' and e.name == name and e[kind] == to then list[#list + 1] = decode(e.payload) end
  end
  return list
end
-- Argument lists of every net event `name` the server sent to this player.
function Player:received(name) return eventsOf(self, name, 'to', 'client' .. self.id) end
function Player:sent(name) return eventsOf(self, name, 'from', 'client' .. self.id) end
function Player:last(name)
  local l = self:received(name)
  if #l == 0 then return nil end
  return table.unpack(l[#l])
end

function Player:command(...) self.sim.world:command(self.realm, self.id, table.concat({ ... }, ' ')) self.sim:advance(self.sim.world.latency * 2) return self end
-- Types into the chat: a line with / is a command, anything else reaches the scripts that listen to chatMessage.
function Player:say(text)
  if text:sub(1, 1) == '/' then return self:command(text) end
  local w = self.sim.world
  local chat = w.server.byName.chat
  if chat and chat.handlers['_chat:messageEntered'] then return self:emit('_chat:messageEntered', self.name, { 255, 255, 255 }, text) end
  w:emit(w.server, 'chatMessage', '', self.id, self.name, text)
  self.sim:advance(w.latency)
  return self
end
-- What the ped is doing: player:doing('swimming'), and player:doing('swimming', false) when it is over.
function Player:doing(state, on)
  if not World.DOING[state] then
    local known = {}
    for name in pairs(World.DOING) do known[#known + 1] = name end
    table.sort(known)
    error(('player:doing knows no %q, only %s'):format(tostring(state), table.concat(known, ', ')), 2)
  end
  local ped = self.realm.ped
  ped.doing = ped.doing or {}
  ped.doing[state] = on ~= false and math.huge or nil
  return self
end
function Player:key(key)
  local hit = false
  for _, m in ipairs(self.realm.keymaps) do
    if tostring(m.key):lower() == key:lower() then
      hit = true
      local name = m.command:gsub('^%+', '')
      self.sim.world:command(self.realm, self.id, m.command)
      self.sim:advance(self.sim.world.frame)
      if m.command:sub(1, 1) == '+' then self.sim.world:command(self.realm, self.id, '-' .. name) end
    end
  end
  if not hit then error(('no RegisterKeyMapping uses the key %s'):format(key), 2) end
  self.sim:advance(self.sim.world.latency * 2)
  return self
end
-- Tap a control (GTA control id) for one frame, or hold it with :hold / :release.
function Player:press(control)
  self:hold(control)
  self.sim:advance(self.sim.world.frame * 2)
  return self:release(control)
end
function Player:hold(control)
  local realm = self.realm
  local c = realm.controls[control] or {}
  realm.controls[control] = c
  if not c.down then c.down = true c.arm = 'pressedFrame' end
  realm.onFrame = function()
    for _, x in pairs(realm.controls) do if x.arm then x[x.arm] = realm.frames x.arm = nil end end
  end
  return self
end
function Player:release(control)
  local c = self.realm.controls[control]
  if c and c.down then c.down = false c.arm = 'releasedFrame' end
  self.sim:advance(self.sim.world.frame * 2)
  return self
end

-- POST to an NUI callback and return what the script answered. `resource` defaults to the only one that registered it.
function Player:nui(name, data, resource)
  local owners, mine, targets = {}, {}, self.sim.world.plan.targets or {}
  for key, cb in pairs(self.realm.nuiCallbacks) do
    local res, cbName = key:match('^(.-)/(.*)$')
    if cbName == name and (not resource or res == resource) and cb.res.status ~= 'stopped' then
      owners[#owners + 1] = res
      if targets[res] then mine[#mine + 1] = res end
    end
  end
  if #owners > 1 and #mine == 1 then owners = mine end -- the resource under test before its dependencies
  table.sort(owners)
  if #owners > 1 then error(('%s registered the NUI callback %q: name one as the third argument'):format(table.concat(owners, ', '), name), 2) end
  local owner = owners[1]
  if not owner then error(('no resource registered the NUI callback %q'):format(name), 2) end
  local entry = self.realm.nuiCallbacks[owner .. '/' .. name]
  local w, answer = self.sim.world, {}
  -- The game converts exactly one argument; for cb() without one it sends no answer at all (ResourceUICallbacks.cpp).
  local reply = World.ref(function(...) if select('#', ...) == 1 then answer.done, answer.value = true, (...) else answer.empty = true end end)
  local body = json.decode(json.encode(data == nil and {} or data))
  if entry.ref then
    local ok, err = w:invokeRef(nil, entry.ref, msgpack.pack({ body, reply }))
    if not ok then error(err, 2) end
  else
    w:dispatch(self.realm, '__cfx_nui:' .. name, msgpack.pack_args(body, reply), '', self.realm.byName[owner])
  end
  for _ = 1, 100 do if answer.done then break end self.sim:advance(50) end
  if answer.empty and not answer.done then error(('the NUI callback %q called cb() without a value; FiveM sends nothing for that and the page waits forever'):format(name), 2) end
  if not answer.done then error(('the NUI callback %q never called cb(); the page would wait forever'):format(name), 2) end
  return answer.value
end
-- Messages sent to the pages, optionally only those whose `action` or `type` is `kind`, and only those of this resource.
function Player:nuiMessages(kind, resource)
  local out = {}
  for _, m in ipairs(self.realm.nuiMessages) do
    local d = m.data
    local wanted = not kind or type(d) == 'table' and (d.action == kind or d.type == kind)
    if wanted and (not resource or m.resource == resource) then out[#out + 1] = d end
  end
  return out
end
function Player:nuiFocus() return self.realm.nuiFocus[1], self.realm.nuiFocus[2] end

function Player:coords() return self.realm.ped.pos end
function Player:setCoords(x, y, z)
  local p = type(x) == 'number' and vector3(x + 0.0, y + 0.0, z + 0.0) or vector3(x.x, x.y, x.z)
  self.realm.ped.pos = p
  if self.realm.ped.vehicle then self.realm.ped.vehicle.pos = p end
  self.sim.world:syncScopes()
  self.sim:advance(self.sim.world.frame)
  return self
end
function Player:entity() return self.realm.ped end
function Player:enter(vehicle, seat) World.seat(self.realm.ped, vehicle, seat) return self end
function Player:leave() World.seat(self.realm.ped, nil) return self end
function Player:notifications() return self:texts('notification') end
function Player:texts(kind)
  local out = {}
  for _, t in ipairs(self.realm.texts or {}) do if not kind or t.kind == kind then out[#out + 1] = t.text end end
  return out
end
function Player:blips(resource)
  local out = {}
  for _, b in ipairs(self.realm.blips or {}) do if b and (not resource or b.resource == resource) then out[#out + 1] = b end end
  return out
end
function Player:state(key, value)
  local bag = 'player:' .. self.id
  if value ~= nil then self.sim.world:setBag(self.sim.world.server, bag, key, msgpack.pack(value), true) return self end
  local blob = (self.sim.world.server.bags[bag] or {})[key]
  if blob then return msgpack.unpack(blob) end
end
function Player:allow(ace) self.sim:allow('player.' .. self.id, ace) return self end
-- This client no longer runs the scripts of `resource`; what the spec emits is all it sends, as with a modified client.
function Player:unload(resource)
  self.sim.world:stopResource(self.realm, resource)
  self.realm.unloaded = true
  return self
end
-- Leaves the server, or closes the window while still connecting.
function Player:drop(reason) self.sim.world:drop(self.realm, reason) return self end
function Player:connected() return not self.realm.gone and not self.realm.connecting end
-- What the connecting screen shows: { state, text, card, reason, handover }. state: deferred, accepted, refused or left.
function Player:connection() return self.realm.connection end
-- Presses the button of the card on the connecting screen with these inputs.
function Player:submit(data)
  local screen = self.realm.connection
  local answer = screen.answer
  if not answer then error('no card with a button is on the connecting screen', 2) end
  screen.card, screen.answer = nil, nil
  answer(data or {}, json.encode(data or {}))
  self.sim:advance(self.sim.world.serverTick)
  return self
end
function Player:eval(resource, code, ...) return self.sim:evalIn(self.realm, resource, code, ...) end
function Player:export(resource, name, ...) return self.sim:exportIn(self.realm, resource, name, ...) end
function Player:mock(native, reply) self.sim:mock(native, reply, 'client') return self end

-- ---- simulation ------------------------------------------------------------------------------------------------------

local Sim = {}
Sim.__index = Sim
local current = {}

-- Sim.new{ resources = {'a','b'}, convars = {...}, start = false, players = 1, latency = 40 }
local OPTIONS = { players = 1, resources = 1, convars = 1, files = 1, items = 1, jobs = 1, sql = 1, setup = 1, stubs = 1, start = 1, latency = 1, settle = 1 }

function Sim.new(opts)
  opts = opts or {}
  for k in pairs(opts) do
    if not OPTIONS[k] then
      local known = {}
      for name in pairs(OPTIONS) do known[#known + 1] = name end
      table.sort(known)
      error(('Sim.new has no option %q; it knows %s'):format(tostring(k), table.concat(known, ', ')), 2)
    end
  end
  local base = Sim.plan
  local plan = setmetatable({}, { __index = base })
  plan.convars = {}
  for k, v in pairs(base.convars or {}) do plan.convars[k] = v end
  for k, v in pairs(opts.convars or {}) do plan.convars[k] = v end
  for k, v in pairs(base.replicated or {}) do if plan.convars[k] == nil then plan.convars[k] = v end end
  plan.latency = opts.latency or base.latency
  local w = World.new(plan)
  for k in pairs(base.replicated or {}) do w.replicated[k] = true end
  w.preludeSource = Sim.prelude
  w.defs, w.order = {}, {}
  local wanted = opts.resources
  for _, def in ipairs(base.resources) do
    local use = not wanted
    for _, n in ipairs(wanted or {}) do if n == def.name then use = true end end
    w.defs[def.name] = def
    for _, alias in ipairs(def.provides or {}) do w.defs[alias] = w.defs[alias] or def end
    if use or def.system then w.order[#w.order + 1] = def.name end
  end
  for _, n in ipairs(wanted or {}) do if not w.defs[n] then error(('unknown resource %q; the plan has %s'):format(n, table.concat(w.order, ', ')), 2) end end
  for _, shim in ipairs(Sim.shims) do shim(w, opts) end
  local sim = setmetatable({ world = w, players = {} }, Sim)
  current[#current + 1] = sim
  for path, change in pairs(opts.files or {}) do
    local name, file = path:match('^([^/]+)/(.+)$')
    local def = w.defs[name] or error(('files: %q does not start with the name of a resource'):format(path), 2)
    w.files = w.files or {}
    if type(change) == 'function' then change = change(World.readFile(def.path .. '/' .. file) or error(('files: there is no %s'):format(path), 2)) end
    w.files[path] = change
  end
  if opts.setup then opts.setup(sim) end
  if opts.start ~= false then
    if base.startup then w:startup(base.startup, plan.convars, wanted)
    else for _, name in ipairs(w.order) do w:startResource(w.server, w.defs[name]) end end
    sim:advance(opts.settle or 100)
    for _, ready in ipairs(w.onReady or {}) do ready(sim) end
  end
  for _ = 1, opts.players or 0 do sim:join() end
  return sim
end

-- Presses Connect and returns at once: the player stays on the connecting screen while the spec lets time pass.
-- `download` is the time in ms between being let in and entering the game.
function Sim:connect(opts)
  if type(opts) == 'string' then opts = { name = opts } end
  local p = wrapPlayer(self, self.world:connect(opts or {}))
  self.players[#self.players + 1] = p
  return p
end

-- Connects and waits until the player is in the game or was turned away.
function Sim:join(opts)
  local p = self:connect(opts)
  local w, realm = self.world, p.realm
  local stop = w.clock + 200000
  while realm.connecting and not realm.gone do
    if w.clock >= stop then w:turnAway(realm, 'refused', 'deferral never finished') break end
    self:advance(realm.connection.state == 'accepted' and 1 or w.serverTick)
  end
  if not realm.gone then self:advance(w.latency) end
  return p
end

function Sim:advance(ms)
  local w, stop = self.world, self.world.clock + (ms or 0)
  while true do
    local first
    for i, t in ipairs(self.later or {}) do if t.at <= stop and (not first or t.at < self.later[first].at) then first = i end end
    if not first then break end
    local t = table.remove(self.later, first)
    w:advance(math.max(0, t.at - w.clock))
    t.fn()
  end
  w:advance(math.max(0, stop - w.clock))
  return self
end
-- Runs fn after that much virtual time, while something else waits: a second player answers during a callback.
function Sim:after(ms, fn)
  self.later = self.later or {}
  self.later[#self.later + 1] = { at = self.world.clock + ms, fn = fn }
  return self
end
Sim.wait = Sim.advance
-- Advance until fn returns something truthy; errors after `timeout` virtual milliseconds.
function Sim:waitFor(fn, timeout)
  for _ = 0, (timeout or 10000), 50 do
    local v = fn()
    if v then return v end
    self:advance(50)
  end
  error(('waitFor gave up after %d ms of virtual time'):format(timeout or 10000), 2)
end
function Sim:time() return floor(self.world.clock) end

function Sim:start(name) return self.world:startByName(name) end
function Sim:stop(name)
  local ok, res = self.world:stopByName(name)
  return ok, res and res.leftovers
end
function Sim:restart(name) return self.world:restart(name) end

function Sim:console(...) return self.world:command(self.world.server, 0, table.concat({ ... }, ' ')) end
Sim.command = Sim.console
function Sim:trigger(name, ...) self.world:emit(self.world.server, name, '', ...) return self end
function Sim:broadcast(name, ...) self.world:toClient(-1, name, World.packArgs(...), 'test') return self:advance(self.world.latency) end
function Sim:allow(principal, object) self.world.aces[#self.world.aces + 1] = { principal = principal, object = object, allow = true } return self end

local function resourceIn(self, realm, name)
  local res = realm.byName[name]
  if not res and realm.refused then error(('player %d is not on the server: %s'):format(realm.id, tostring(realm.refused)), 3) end
  if not res then error(('%s is not started on the %s'):format(name, realm.kind), 3) end
  return res
end
function Sim:evalIn(realm, name, code, ...)
  local res = resourceIn(self, realm, name)
  local w = self.world
  w.evalId = w.evalId + 1
  local id = w.evalId
  local ok, err = w:enter(res, 'eval', code, World.packArgs(...), id)
  if not ok then
    table.remove(w.errors) -- the spec gets the error itself
    error(err, 3)
  end
  for _ = 1, 400 do if w.evals[id] then break end self:advance(50) end
  local done = w.evals[id]
  if not done then error(('%s did not finish within 20 s of virtual time'):format(code), 3) end
  w.evals[id] = nil
  if not done.ok then error(done.blob, 3) end
  local out = msgpack.unpack(done.blob)
  return table.unpack(out.v, 1, out.n)
end
-- Run Lua inside a resource: sim:eval('shop', 'Config.Prices.bread')  or with `...` for arguments.
function Sim:eval(name, code, ...) return self:evalIn(self.world.server, name, code, ...) end
function Sim:exportIn(realm, name, export, ...)
  local w = self.world
  resourceIn(self, realm, name)
  local fn
  w:dispatch(realm, ('__cfx_export_%s_%s'):format(name, export), World.packArgs(function(f) fn = f end), '')
  if not fn then error(('%s has no export %s'):format(name, export), 2) end
  local out = table.pack(fn(...))
  if type(out[1]) == 'table' and out[1].pending ~= nil then
    local p = out[1]
    for _ = 1, 400 do if not p.pending then break end self:advance(50) end
    if p.pending then error(('export %s:%s did not return within 20 s of virtual time'):format(name, export), 2) end
    if p.error then error(p.error, 2) end
    return table.unpack(p.value or {})
  end
  return table.unpack(out, 1, out.n)
end
function Sim:export(name, export, ...) return self:exportIn(self.world.server, name, export, ...) end

-- Replace a native: a fixed value or a function(...) that gets the native's arguments. side: 'server', 'client' or both.
function Sim:mock(native, reply, side)
  local w = self.world
  local letter = side == 'server' and 's' or side == 'client' and 'c' or nil
  local known = w.natives[native]
  if w.alias[native] and not (known and (not letter or known[letter])) then native, known = w.alias[native], true end
  if not known then -- newer than the table, or a typing mistake: the spec decides, the report says it
    w:note('warnings', { where = 'spec', message = ('%s is no native the forge knows: only sim:mock answers it here'):format(native) })
  end
  local fn = type(reply) == 'function' and reply or function() return reply end
  if side ~= 'client' then self.world.mocks.server[native] = fn end
  if side ~= 'server' then self.world.mocks.client[native] = fn end
  return self
end
-- What a ray hits: sim:ray(function(from, to, flags, player) return { pos = to, entity = e } end). nil leaves it to the entities on the way.
function Sim:ray(fn) self.world.rayAnswer = fn return self end
function Sim:watch(native)
  local list = self.world.watching[native] or {}
  self.world.watching[native] = list
  return list
end
-- Answer HTTP: sim:http('api%.example%.com', { status = 200, body = {...} }) or function(request) ... end
-- How long a clip lasts, for GetAnimDuration and GetEntityAnimCurrentTime; two seconds otherwise.
function Sim:clip(dict, name, seconds)
  self.world.clips = self.world.clips or {}
  self.world.clips[dict .. ' ' .. name] = seconds
  return self
end
function Sim:http(pattern, reply) table.insert(self.world.http, 1, { pattern = pattern, reply = reply }) return self end
-- Requests so far: { url, method, data, headers, resource }. A pattern picks those whose address matches.
function Sim:requests(pattern)
  local out = {}
  for _, r in ipairs(self.world.requests) do if not pattern or r.url:find(pattern) then out[#out + 1] = r end end
  return out
end
-- Call a resource's SetHttpHandler as the server does: sim:request('shop', { path = '/buy', method = 'POST', headers = {}, body = '{}' }).
-- Returns { status, headers, body, json } once the handler has sent its answer.
function Sim:request(name, opts)
  opts = type(opts) == 'string' and { path = opts } or opts or {}
  local w, res = self.world, resourceIn(self, self.world.server, name)
  local out, sent, onData = { status = 200, headers = {}, body = '' }, false, nil
  if not res.httpHandler then return { status = 404, headers = {}, body = 'Not found.' } end
  local request = { headers = opts.headers or {}, method = opts.method or (opts.body and 'POST' or 'GET'), path = opts.path or '/', address = opts.address or '127.0.0.1:50000',
    setDataHandler = function(fn) onData = fn end, setCancelHandler = function() end }
  local response = { write = function(text) out.body = out.body .. text end,
    writeHead = function(status, headers) out.status = status for k, v in pairs(headers or {}) do out.headers[k] = v end end,
    send = function(text) out.body, sent = out.body .. (text or ''), true end }
  local ok, err = w:invokeRef(nil, res.httpHandler, World.packArgs(request, response))
  if not ok then error(err, 2) end
  if opts.body and onData then onData(opts.body) end
  for _ = 1, 1200 do if sent then break end self:advance(50) end
  if not sent then error(('%s did not answer %s within a minute of virtual time'):format(name, request.path), 2) end
  local good, data = pcall(json.decode, out.body)
  out.json = good and data or nil
  return out
end
function Sim:convar(name, value) if value == nil then return self.world.convars[name] end self.world.convars[name] = tostring(value) return self end
function Sim:replicated(name, value) self.world.convars[name] = tostring(value) self.world.replicated[name] = true return self end
function Sim:kvp(resource, side) return self.world.kvp[(side or 'server') .. ':' .. resource] or {} end
function Sim:file(resource, path) return (self.world.files or {})[resource .. '/' .. path] end
function Sim:global(key, value)
  if value ~= nil then self.world:setBag(self.world.server, 'global', key, msgpack.pack(value), true) return self end
  local blob = (self.world.server.bags.global or {})[key]
  if blob then return msgpack.unpack(blob) end
end

-- Entities as plain tables: { type, model, pos, heading, props, owner, bucket, net }. Filter by type.
function Sim:entities(kind)
  local out = {}
  for _, e in pairs(self.world.entities) do
    if not e.deleted and not e.player and (not kind or e.type == kind) then out[#out + 1] = e end
  end
  table.sort(out, function(a, b) return a.id < b.id end)
  return out
end
function Sim:spawn(kind, model, pos, fields)
  local f = { type = kind, model = joaat(model), modelName = model, pos = pos, maxHealth = kind == 'vehicle' and 1000 or 200, health = kind == 'vehicle' and 1000 or 200 }
  for k, v in pairs(fields or {}) do f[k] = v end
  return self.world:addEntity(f)
end

-- What a test looks for in a text: the words as they stand first, so that `my-script` finds itself, then a Lua pattern.
local function found(text, wanted)
  if not wanted or text:find(wanted, 1, true) then return true end
  local ok, at = pcall(string.find, text, wanted)
  return ok and at ~= nil
end

-- Every script error so far. Reading them marks them as expected; otherwise they fail the test.
function Sim:errors(pattern)
  local out = {}
  for _, e in ipairs(self.world.errors) do
    if found(e.message, pattern) then e.seen = true out[#out + 1] = e.message end
  end
  return out
end
-- Reading warnings marks them as expected too: they are not reported any more.
function Sim:warnings(pattern)
  local out = {}
  for _, e in ipairs(self.world.warnings) do if found(e.message, pattern) then e.seen = true out[#out + 1] = e.message end end
  return out
end
-- Names of events and commands that nothing answers to; what a test asks for here is not reported as a surprise.
function Sim:unhandled(pattern)
  local out = {}
  for _, e in ipairs(self.world.unhandled) do if found(e.name, pattern) then e.seen = true out[#out + 1] = e.name end end
  return out
end
-- Printed lines that match; with a resource only its own.
function Sim:log(pattern, resource)
  local out = {}
  for _, l in ipairs(self.world.log) do
    if found(l.text, pattern) and (not resource or l.where:match('^[^@]+') == resource) then out[#out + 1] = l.text end
  end
  return out
end
function Sim:events(name)
  local out = {}
  for _, e in ipairs(self.world.events) do
    if not name or e.name == name then out[#out + 1] = { kind = e.kind, name = e.name, from = e.from, to = e.to, t = e.t, args = decode(e.payload) } end
  end
  return out
end

-- Average instructions a resource spends per tick over the next `ms`: a budget that does not depend on this PC.
function Sim:cost(resource, ms, player)
  local realm = player and player.realm or self.world.server
  local res = resourceIn(self, realm, resource)
  local i, t, n = res.state:instructions(), res.ticks, res.nativeCalls
  self:advance(ms or 1000)
  local ticks = math.max(res.ticks - t, 0)
  return { instructions = res.state:instructions() - i, ticks = ticks, natives = res.nativeCalls - n,
    perTick = ticks > 0 and (res.state:instructions() - i) // ticks or 0, perSecond = (res.state:instructions() - i) * 1000 // (ms or 1000) }
end
function Sim:threads(resource, player)
  local realm = player and player.realm or self.world.server
  local ok, blob = self.world:enter(resourceIn(self, realm, resource), 'threads')
  return ok and msgpack.unpack(blob) or {}
end

-- ---- spec tree --------------------------------------------------------------------------------------------------------------

local tree = { name = '', tests = {}, before = {}, after = {} }
local node = tree
local tests = {}
local file

local function describe(name, fn)
  local n = { name = name, parent = node, before = {}, after = {} }
  node = n
  fn()
  node = n.parent
end
local function title(n)
  local parts = {}
  while n and n.name ~= '' do table.insert(parts, 1, n.name) n = n.parent end
  return table.concat(parts, ' / ')
end
local function it(name, fn, skip)
  local g = title(node)
  tests[#tests + 1] = { name = (g ~= '' and g .. ' / ' or '') .. name, fn = fn, node = node, skip = skip, file = file }
end

local function hooks(n, key, out)
  if not n then return out end
  if key == 'before' then hooks(n.parent, key, out) for _, f in ipairs(n.before) do out[#out + 1] = f end
  else for _, f in ipairs(n.after) do out[#out + 1] = f end hooks(n.parent, key, out) end
  return out
end

local function describeError(err)
  if type(err) == 'table' then return err.expectation or show(err) end
  return tostring(err)
end

local function newEnv()
  local env = { describe = describe, context = describe, it = it, expect = expect, Sim = Sim, show = show,
    before_each = function(f) table.insert(node.before, f) end, after_each = function(f) table.insert(node.after, f) end,
    xit = function(n, f) it(n, f, true) end }
  env.beforeEach, env.afterEach, env.test, env.it_skip = env.before_each, env.after_each, env.it, env.xit
  return setmetatable(env, { __index = _G })
end

local M = { World = World, Sim = Sim, Player = Player, tests = tests }

function M.loadSpec(path, name, helpers)
  file = name
  node = { name = '', parent = tree, before = {}, after = {} } -- before_each at the top of a file is for that file only
  local src = World.readFile(path)
  if not src then return 'cannot read ' .. path end
  local env, files = newEnv(), {}
  for _, h in ipairs(helpers or {}) do files[#files + 1] = { h.name, World.readFile(h.path) } end -- _*.lua beside the spec: what several share
  files[#files + 1] = { name, src }
  for _, f in ipairs(files) do
    local fn, err = load(f[2], '@' .. f[1], 't', env)
    if not fn then return err end
    local ok, e = xpcall(fn, function(x) return type(x) == 'table' and x or debug.traceback(tostring(x), 2) end)
    if not ok then return describeError(e) end
  end
end

-- Runs a setup file of `boot`: the names a spec has, plus those in `vars`. Returns what the file returns, or nil and the message.
function M.runSetup(path, name, vars)
  local src = World.readFile(path)
  if not src then return nil, 'cannot read ' .. path end
  local env = newEnv()
  for k, v in pairs(vars) do env[k] = v end
  local fn, err = load(src, '@' .. name, 't', env)
  if not fn then return nil, err end
  local trace
  local ok, out = xpcall(fn, function(x) trace = debug.traceback('', 2) return x end)
  if ok then return out end
  local message = describeError(out)
  local at = message:find(name .. ':', 1, true) and '' or (trace:match('(' .. name:gsub('%p', '%%%0') .. ':%d+:)') or '')
  return nil, at == '' and message or at .. ' ' .. message
end

local function specLine(trace, name)
  for line in tostring(trace):gmatch('[^\n]+') do
    local n = line:match(name:gsub('%p', '%%%0') .. ':(%d+)')
    if n then return tonumber(n) end
  end
end

function M.runTest(t)
  local row = { name = t.name, file = t.file }
  if t.skip then row.status = 'skipped' return row end
  current = {}
  local started, trace = os.clock(), nil
  local function catch(e) trace = debug.traceback('', 2) return e end
  local ok, err = true, nil
  for _, f in ipairs(hooks(t.node, 'before', {})) do if ok then ok, err = xpcall(f, catch) end end
  if ok then ok, err = xpcall(t.fn, catch) end
  for _, f in ipairs(hooks(t.node, 'after', {})) do local ok2, e2 = xpcall(f, catch) if ok and not ok2 then ok, err = false, e2 end end
  row.status = ok and 'passed' or 'failed'
  if not ok then row.message, row.line = describeError(err), specLine(tostring(type(err) == 'string' and err or '') .. '\n' .. tostring(trace), t.file) end
  local scriptErrors, extra = {}, { defaulted = {}, warnings = {}, unhandled = {}, resources = {} }
  for _, sim in ipairs(current) do
    local w = sim.world
    for _, e in ipairs(w.errors) do
      if not e.seen then scriptErrors[#scriptErrors + 1] = { where = e.where, message = e.message, trace = e.trace ~= '' and e.trace or nil, kind = e.kind, t = e.t } end
    end
    for k, n in pairs(w.stubbed) do extra.defaulted[k] = (extra.defaulted[k] or 0) + n end
    for _, x in ipairs(w.warnings) do if not x.seen and w:reported(x.where) then extra.warnings[(x.where or '') .. ': ' .. x.message] = true end end
    for _, x in ipairs(w.unhandled) do if not x.seen and w:reported(x.from) then extra.unhandled[x.name .. ' (' .. x.side .. ')'] = true end end
    for _, realm in ipairs(w.realms) do
      for _, res in ipairs(realm.resources) do
        if w.plan.coverage and not res.closed then w:collectCoverage(res) end
      end
    end
    M.coverage = M.coverage or {}
    for chunk, lines in pairs(w.coverage or {}) do
      M.coverage[chunk] = M.coverage[chunk] or {}
      for l, h in pairs(lines) do M.coverage[chunk][l] = (M.coverage[chunk][l] or 0) + h end
    end
    if row.status == 'failed' then
      row.log = row.log or {}
      for i = #w.log, 1, -1 do
        if #row.log < 15 and w:reported(w.log[i].where) then table.insert(row.log, 1, w.log[i].where .. ': ' .. w.log[i].text) end
      end
    end
    for _, realm in ipairs(w.realms) do for _, res in ipairs(realm.resources) do if not res.closed then res.state:close() res.closed = true end end end
  end
  if #scriptErrors > 0 then
    row.errors = { table.unpack(scriptErrors, 1, 5) }
    if ok then
      row.status = 'failed'
      row.message = ('%d script error(s) nobody expected; read them with sim:errors() if they are intended'):format(#scriptErrors)
    end
  end
  current = {}
  row.ms = floor((os.clock() - started) * 1000)
  row.extra = extra
  return row
end

return M
