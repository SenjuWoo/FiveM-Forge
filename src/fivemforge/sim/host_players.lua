-- Rights, commands and the way of a player from the queue to the drop.
local World, own = ...
local packArgs = own.packArgs

-- ---- permissions ---------------------------------------------------------------------------------------------------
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

-- ---- commands and console ------------------------------------------------------------------------------------------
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

-- ---- players -------------------------------------------------------------------------------------------------------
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
