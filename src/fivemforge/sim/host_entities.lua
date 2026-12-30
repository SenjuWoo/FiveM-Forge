-- State bags, entities and what clients may do with them.
local World, own = ...
local HostRef = own.HostRef

-- ---- state bags ----------------------------------------------------------------------------------------------------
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

-- ---- entities ------------------------------------------------------------------------------------------------------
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
  for _, e in pairs(self.entities) do if e.net == net and not e.deleted and not e.finalizing then return e end end
end

function World:removeEntity(e)
  if e.deleted or e.finalizing then return end
  -- FXServer (ServerGameState.cpp, OnCloneRemove): first the event, then the entity goes. Meanwhile natives still answer for it,
  -- only DoesEntityExist, NetworkGetEntityFromNetworkId and the lists say no (ServerGameState_Scripting.cpp, IsEntityValid)
  e.finalizing = true
  if e.net then self:emit(self.server, 'entityRemoved', '', self.server.handleBase + e.id) end
  e.deleted = true
  for seat, ped in pairs(e.seats) do ped.vehicle = nil e.seats[seat] = nil end
  if e.vehicle then for s, p in pairs(e.vehicle.seats) do if p == e then e.vehicle.seats[s] = nil end end end
end

-- ---- what clients may do with entities (ServerGameState.cpp) -------------------------------------------------------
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
