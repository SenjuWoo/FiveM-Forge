-- Natives about players, entities, spawning, vehicles and weapons.
local World, N, S, C, own = ...
local floor, ZERO, num, truthy, vec, unsigned, signed, isServer =
  own.floor, own.ZERO, own.num, own.truthy, own.vec, own.unsigned, own.signed, own.isServer
local ent, visible, getter, setter, prop, setProp, float, player =
  own.ent, own.visible, own.getter, own.setter, own.prop, own.setProp, own.float, own.player
local indexOf, byIndex = own.indexOf, own.byIndex

-- ---- players -------------------------------------------------------------------------------------------------------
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

-- ---- entities ------------------------------------------------------------------------------------------------------
local TYPES = { ped = 1, vehicle = 2, object = 3 }
function N.DoesEntityExist(w, res, h) local e = ent(w, res, h) return e ~= nil and not e.finalizing end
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
    if e.type == kind and not e.deleted and not e.finalizing and (e.net or e.realmId == res.realm.id) and (not only or visible(w, res.realm, e)) and (e.existsAt or 0) <= w.clock then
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

-- ---- spawning ------------------------------------------------------------------------------------------------------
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

-- ---- vehicles ------------------------------------------------------------------------------------------------------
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

-- ---- weapons -------------------------------------------------------------------------------------------------------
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
