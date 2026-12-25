--[[
  Stand-in for ox_core's TypeScript server (1.5.14): the same exports, events, return values and rules, kept in memory.
  The Lua library in ox_core/lib is the genuine one and runs on top of it. Not modelled: statuses, invoices, the
  account cache, the respawn of a deleted vehicle.
]]
local players, byChar, groups, accounts = {}, {}, {}, {}
local licences = { driver = true, weapon = true }
local nextUser, nextAccount = 0, 0

GlobalState.groups = {}

local function sql(method, query, params)
  local p = promise.new()
  exports.oxmysql[method](nil, query, params, function(result, err)
    if err then p:reject(err) else p:resolve(result) end
  end, 'ox_core', true)
  return Citizen.Await(p)
end
local function store(query, params) exports.oxmysql.update(nil, query, params, nil, 'ox_core', true) end

-- ---- accounts --------------------------------------------------------------------------------------------------

local Account = {}

local function balanceChange(id, change, overdraw)
  local acc, amount = accounts[id], math.tointeger(tonumber(change.amount))
  if not amount then return { success = false, message = 'amount_not_number' } end
  if amount <= 0 then return { success = false, message = 'invalid_amount' } end
  if not acc then return { success = false, message = 'no_balance' } end
  if change.remove then
    if acc.balance < amount and not overdraw then return { success = false, message = 'insufficient_balance' } end
    acc.balance = acc.balance - amount
  else
    acc.balance = acc.balance + amount
  end
  TriggerEvent('ox:updatedBalance', { accountId = id, amount = amount, action = change.remove and 'remove' or 'add' })
  return { success = true }
end

function Account.get(acc, key)
  if type(key) ~= 'table' then return acc[key] end
  local out = {}
  for _, k in ipairs(key) do out[k] = acc[k] end
  return out
end
function Account.addBalance(acc, data) return balanceChange(acc.id, { amount = data.amount }) end
function Account.removeBalance(acc, data) return balanceChange(acc.id, { amount = data.amount, remove = true }, data.overdraw) end
function Account.transferBalance(acc, data)
  if not accounts[data.toId] then return { success = false, message = 'no_balance' } end
  local taken = balanceChange(acc.id, { amount = data.amount, remove = true }, data.overdraw)
  return taken.success and balanceChange(data.toId, { amount = data.amount }) or taken
end

local function newAccount(owner, label, isDefault)
  nextAccount = nextAccount + 1
  local id = 100000 + nextAccount
  accounts[id] = { id = id, balance = 0, label = label, isDefault = isDefault or false, type = type(owner) == 'string' and 'group' or 'personal',
    owner = type(owner) == 'number' and owner or nil, group = type(owner) == 'string' and owner or nil }
  return accounts[id]
end

local function defaultAccount(field, value)
  for _, a in pairs(accounts) do if a.isDefault and a[field] == value then return { accountId = a.id } end end
end

exports('GetAccount', function(id)
  if not accounts[id] then error(('No account exists with accountId %s.'):format(id)) end
  return { accountId = id }
end)
exports('GetAccountCalls', function()
  local out = {}
  for name in pairs(Account) do out[name] = true end
  return out
end)
exports('CallAccount', function(id, method, ...)
  Wait(0)
  return Account[method](accounts[id], ...)
end)
exports('GetCharacterAccount', function(charId) return defaultAccount('owner', charId) end)
exports('GetGroupAccount', function(name) return defaultAccount('group', name) end)
exports('CreateAccount', function(owner, label) return { accountId = newAccount(owner, label).id } end)

-- ---- groups ------------------------------------------------------------------------------------------------------

exports('CreateGroup', function(data)
  if groups[data.name] then error(('Cannot create OxGroup<%s> (group already exists with that name)'):format(data.name)) end
  local g = { name = data.name, label = data.label, type = data.type, grades = {}, accountRoles = {}, hasAccount = data.hasAccount or false, principal = 'group.' .. data.name }
  for i, grade in ipairs(data.grades) do
    g.grades[i] = grade.label
    g.accountRoles[tostring(i)] = grade.accountRole
  end
  groups[data.name] = g
  store('INSERT IGNORE INTO ox_groups (name, label, type, hasAccount) VALUES (?, ?, ?, ?)', { g.name, g.label, g.type, g.hasAccount })
  GlobalState['group.' .. data.name] = g
  GlobalState[data.name .. ':count'], GlobalState[data.name .. ':activeCount'] = 0, 0
  local names = {}
  for name in pairs(groups) do names[#names + 1] = name end
  table.sort(names)
  GlobalState.groups = names
  if data.hasAccount then newAccount(data.name, data.label, true) end
end)

local function groupsByType(kind)
  local out = {}
  for name, g in pairs(groups) do if g.type == kind then out[#out + 1] = name end end
  table.sort(out)
  return out
end
exports('GetGroupsByType', groupsByType)
exports('GetGroupActivePlayers', function(name)
  local out = {}
  for src, p in pairs(players) do if p.meta.activeGroup == name then out[#out + 1] = src end end
  return out
end)

-- ---- players -----------------------------------------------------------------------------------------------------

local Methods = {}

local function count(name, by) GlobalState[name] = (GlobalState[name] or 0) + by end

function Methods.emit(p, event, ...) TriggerClientEvent(event, p.source, ...) end
function Methods.set(p, key, value, replicated)
  p.meta[key] = value
  if replicated then TriggerClientEvent('ox:setPlayerData', p.source, key, value) end
end
function Methods.get(p, key) return p.meta[key] end
function Methods.getGroups(p) return p.groups end
function Methods.getGroup(p, filter)
  if type(filter) == 'string' then return p.groups[filter] end
  if type(filter) ~= 'table' then return end
  if filter[1] then
    for _, name in ipairs(filter) do if p.groups[name] then return { name, p.groups[name] } end end
  else
    for name, grade in pairs(filter) do if p.groups[name] and p.groups[name] >= grade then return { name, p.groups[name] } end end
  end
end
function Methods.getGroupByType(p, kind) return Methods.getGroup(p, groupsByType(kind)) end
function Methods.setActiveGroup(p, name)
  if not p.charId or name and not p.groups[name] then return false end
  local current = p.meta.activeGroup
  if current then count(current .. ':activeCount', -1) end
  if name then count(name .. ':activeCount', 1) end
  Methods.set(p, 'activeGroup', name, true)
  TriggerEvent('ox:setActiveGroup', p.source, name, current)
  return true
end
function Methods.setGroup(p, name, grade)
  if not p.charId then return false end
  local g, now = groups[name], p.groups[name]
  grade = grade or 0
  if not g or now == grade then return end
  if grade == 0 then
    if not now then return end
    p.groups[name] = nil
    count(name .. ':count', -1)
    if p.meta.activeGroup == name then
      count(name .. ':activeCount', -1)
      Methods.set(p, 'activeGroup', nil, true)
    end
  else
    if not g.grades[grade] then return end
    if not now then
      for _, other in ipairs(g.type and groupsByType(g.type) or {}) do if p.groups[other] then return end end
      count(name .. ':count', 1)
    end
    p.groups[name] = grade
  end
  if grade == 0 then store('DELETE FROM character_groups WHERE charId = ? AND name = ?', { p.charId, name })
  elseif now then store('UPDATE character_groups SET grade = ? WHERE charId = ? AND name = ?', { grade, p.charId, name })
  else store('INSERT INTO character_groups (charId, name, grade) VALUES (?, ?, ?)', { p.charId, name, grade }) end
  TriggerEvent('ox:setGroup', p.source, name, grade ~= 0 and grade or nil)
  TriggerClientEvent('ox:setGroup', p.source, name, grade ~= 0 and grade or nil)
  return true
end
function Methods.getLicense(p, name) return p.licences[name] end
function Methods.getLicenses(p) return p.licences end
function Methods.addLicense(p, name)
  if not p.charId or p.licences[name] or not licences[name] then return false end
  p.licences[name] = { issued = os.time() * 1000 }
  TriggerEvent('ox:licenseAdded', p.source, name)
  TriggerClientEvent('ox:licenseAdded', p.source, name)
  return true
end
function Methods.removeLicense(p, name)
  if not p.charId or not p.licences[name] then return false end
  p.licences[name] = nil
  TriggerEvent('ox:licenseRemoved', p.source, name)
  TriggerClientEvent('ox:licenseRemoved', p.source, name)
  return true
end
function Methods.save() return true end
function Methods.logout(p, _, dropped)
  if not p.charId then return end
  local charId = p.charId
  for name in pairs(p.groups) do count(name .. ':count', -1) end
  if p.meta.activeGroup then count(p.meta.activeGroup .. ':activeCount', -1) end
  p.stored[charId] = { groups = p.groups, licences = p.licences, meta = p.meta }
  p.groups, p.licences = {}, {}
  TriggerEvent('ox:playerLogout', p.source, p.userId, charId)
  if dropped then return end
  byChar[charId], p.charId, p.meta = nil, nil, {}
  TriggerClientEvent('ox:startCharacterSelect', p.source, p.userId, {})
end

local function view(p)
  return p and { source = p.source, userId = p.userId, charId = p.charId, stateId = p.stateId, username = p.username, identifier = p.identifier, ped = p.ped }
end

local function join(src)
  if players[src] then return end
  nextUser = nextUser + 1
  local licence = GetPlayerIdentifierByType(src, 'license2') or GetPlayerIdentifierByType(src, 'license') or ''
  players[src] = { source = src, userId = nextUser, username = GetPlayerName(src), identifier = licence:gsub('^.-:', ''), groups = {}, licences = {}, meta = {}, stored = {} }
  sql('insert', 'INSERT INTO users (userId, username, license2) VALUES (?, ?, ?)', { nextUser, GetPlayerName(src), licence })
  Player(src).state:set('userId', nextUser, true)
  TriggerClientEvent('ox:startCharacterSelect', src, nextUser, {})
end

RegisterNetEvent('ox:playerJoined', function() join(source) end)

RegisterNetEvent('ox:setActiveCharacter', function(data)
  local p = players[source]
  if not p or p.charId then return end
  local charId, isNew = data, type(data) == 'table'
  if isNew then
    repeat p.stateId = ('AB%04d'):format(math.random(0, 9999)) until not sql('scalar', 'SELECT 1 FROM characters WHERE stateId = ?', { p.stateId })
    charId = sql('insert', 'INSERT INTO characters (userId, stateId, firstName, lastName, gender, dateOfBirth) VALUES (?, ?, ?, ?, ?, ?)',
      { p.userId, p.stateId, data.firstName, data.lastName, data.gender, '1990-01-01' })
    TriggerEvent('ox:createdCharacter', p.source, p.userId, charId)
    sql('insert', 'INSERT INTO character_inventory (charId) VALUES (?)', { charId })
    newAccount(charId, 'Personal', true)
    p.stored[charId] = { groups = {}, licences = {}, meta = { firstName = data.firstName, lastName = data.lastName, name = ('%s %s'):format(data.firstName, data.lastName), gender = data.gender } }
  end
  local stored = p.stored[charId]
  if not stored then return end
  stored.groups = {}
  for _, row in ipairs(sql('query', 'SELECT name, grade FROM character_groups WHERE charId = ?', { charId })) do stored.groups[row.name] = row.grade end
  p.charId, p.ped, p.groups, p.licences = charId, GetPlayerPed(p.source), stored.groups, stored.licences
  byChar[charId] = p
  for name in pairs(p.groups) do count(name .. ':count', 1) end
  TriggerClientEvent('ox:setActiveCharacter', p.source, { charId = charId, stateId = p.stateId, isNew = isNew, firstName = stored.meta.firstName, lastName = stored.meta.lastName }, p.groups)
  for key, value in pairs(stored.meta) do Methods.set(p, key, value, true) end
  if p.meta.activeGroup then count(p.meta.activeGroup .. ':activeCount', 1) end
  Player(p.source).state:set('isDead', false, true)
  TriggerEvent('ox:playerLoaded', p.source, p.userId, charId)
end)

-- server/bridge/ox_inventory.ts
AddEventHandler('ox:playerLoaded', function(src)
  if GetResourceState('ox_inventory') ~= 'started' then return end
  local p = players[src]
  exports.ox_inventory:setPlayerInventory({ source = src, identifier = p.charId, name = p.meta.name, sex = p.meta.gender, dateofbirth = p.meta.dateOfBirth, groups = {} })
end)

AddEventHandler('playerDropped', function()
  local p = players[source]
  if not p then return end
  Methods.logout(p, true, true)
  if p.charId then byChar[p.charId] = nil end
  players[source] = nil
end)

local function each(filter)
  local out = {}
  for _, p in pairs(players) do
    local ok = true
    for key, want in pairs(filter or {}) do
      if key == 'groups' then ok = ok and Methods.getGroup(p, want) ~= nil else ok = ok and (p[key] == want or p.meta[key] == want) end
    end
    if ok then out[#out + 1] = view(p) end
  end
  table.sort(out, function(a, b) return a.source < b.source end)
  return out
end

exports('GetPlayer', function(src) return view(players[tonumber(src)]) end)
exports('GetPlayers', each)
exports('GetPlayerFromFilter', function(filter) return each(filter)[1] end)
exports('GetPlayerFromCharId', function(id) return view(byChar[id]) end)
exports('GetPlayerFromUserId', function(id) return each({ userId = id })[1] end)
exports('GetPlayerCalls', function()
  local out = {}
  for name in pairs(Methods) do out[name] = true end
  return out
end)
exports('CallPlayer', function(src, method, ...)
  local p = players[tonumber(src)]
  if not p then return print(('cannot call method %s on OxPlayer<%s> (invalid id)'):format(method, src)) end
  if not Methods[method] then return print(('cannot call method %s on OxPlayer<%s> (method does not exist)'):format(method, src)) end
  return Methods[method](p, ...)
end)

-- ---- vehicles ------------------------------------------------------------------------------------------------------

local vehicles, byEntity, byId = {}, {}, {}
local models = json.decode(LoadResourceFile(GetCurrentResourceName(), 'common/data/vehicles.json') or '{}')
local letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
local SHARED_TYPES = { bicycle = 'bike', blimp = 'heli', quadbike = 'automobile', amphibious_quadbike = 'automobile',
  amphibious_automobile = 'automobile', submarinecar = 'automobile' }

local function random(n)
  local out = {}
  for i = 1, n do
    local at = math.random(#letters)
    out[i] = letters:sub(at, at)
  end
  return table.concat(out)
end
local function unused(column, make)
  local value
  repeat value = make() until not sql('scalar', ('SELECT 1 FROM vehicles WHERE %s = ?'):format(column), { value })
  return value
end
local function networkType(model) local kind = models[model] and models[model].type return SHARED_TYPES[kind] or kind end

local function register(v)
  if vehicles[v.vin] then return end
  vehicles[v.vin] = v
  if v.id then byId[v.id] = v end
  if v.entity then byEntity[v.entity] = v end
end
local function unregister(v)
  local mine = vehicles[v.vin]
  if not mine then return end
  vehicles[v.vin] = nil
  if mine.id then byId[mine.id] = nil end
  if mine.entity then byEntity[mine.entity] = nil end
end
local function save(v) -- like every change below: ox_core does not wait for the database
  if not v.id then return end
  local data = json.decode(json.encode(v.metadata))
  data.properties = v.properties
  store("UPDATE vehicles SET stored = NULLIF(?, ''), data = ? WHERE id = ?", { v.stored or '', json.encode(data), v.id })
end

local Vehicle = {} -- what CallVehicle can call
function Vehicle.get(v, key) return v.metadata[key] end
function Vehicle.set(v, key, value) v.metadata[key] = value end
function Vehicle.getState(v) return v.entity and Entity(v.entity).state end
function Vehicle.getStored(v) return v.stored end
function Vehicle.getProperties(v) return v.properties end
function Vehicle.setProperties(v, props, apply)
  if not v.entity then return end
  v.properties = type(props) == 'string' and json.decode(props) or props
  if apply then Entity(v.entity).state:set('ox_lib:setVehicleProperties', v.properties, true) end
end
Vehicle.save = save
function Vehicle.despawn(v, keep)
  if not v.entity then return end
  TriggerEvent('ox:despawnVehicle', v.entity, v.id)
  if keep then save(v) end
  if DoesEntityExist(v.entity) then DeleteEntity(v.entity) end
end
function Vehicle.remove(v) Vehicle.despawn(v, true) unregister(v) end
function Vehicle.delete(v)
  if v.id then store('DELETE FROM vehicles WHERE id = ?', { v.id }) end
  Vehicle.despawn(v, false)
  unregister(v)
end
function Vehicle.setStored(v, value, gone)
  v.stored = value
  if gone then return Vehicle.remove(v) end
  if v.id then store("UPDATE vehicles SET stored = NULLIF(?, '') WHERE id = ?", { value or '', v.id }) end
end
function Vehicle.setOwner(v, charId)
  v.owner = charId
  store('UPDATE vehicles SET owner = NULLIF(?, 0) WHERE id = ?', { charId or 0, v.id })
end
function Vehicle.setPlate(v, plate)
  v.plate = ('%-8s'):format(plate:sub(1, 8))
  store('UPDATE vehicles SET plate = ? WHERE id = ?', { v.plate, v.id })
end

-- What crosses an export: the public fields of the class. Where a vehicle is stored, its properties and its metadata stay inside.
local function shown(v)
  return v and { script = v.script, plate = v.plate, model = v.model, make = v.make, id = v.id, vin = v.vin, owner = v.owner, group = v.group,
    entity = v.entity, netId = v.netId }
end

local function create(data, coords, heading, script)
  if type(data) == 'string' then data = { model = data } end
  local info = type(data.model) == 'string' and models[data.model]
  if not info then
    error(("Failed to create vehicle '%s' (model is invalid).\nEnsure vehicle exists in '@ox_core/common/data/vehicles.json'"):format(data.model), 0)
  end
  local here = data.id and byId[data.id]
  if here and here.entity and DoesEntityExist(here.entity) then return here end

  local owned = data.owner or data.group
  if not data.vin then
    local make = info.make and info.make ~= '' and info.make or 'OX'
    data.vin = unused('vin', function()
      return ('%d%s%s%s%d'):format(math.random(0, 9), make:sub(1, 2):upper(), info.name:sub(1, 2):upper(), random(2), os.time())
    end)
    if not owned then data.vin = 'T' .. data.vin end
    if not data.plate or sql('scalar', 'SELECT 1 FROM vehicles WHERE plate = ?', { data.plate }) then
      data.plate = unused('plate', function() return random(8) end)
    end
  end
  local metadata = data.data or {}
  local v = { script = script, vin = data.vin, plate = data.plate, model = data.model, make = info.make, owner = data.owner, group = data.group,
    stored = data.stored, properties = data.properties or metadata.properties or {}, id = data.id }
  metadata.properties = nil
  v.metadata = metadata
  if not v.id and owned then
    v.id = sql('insert', 'INSERT INTO vehicles (plate, vin, owner, `group`, model, class, data, stored) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
      { v.plate, v.vin, v.owner, v.group, v.model, info.class, json.encode({ properties = v.properties }), v.stored })
  end
  if coords then
    unregister(v)
    v.entity = CreateVehicleServerSetter(joaat(v.model), networkType(v.model), coords.x, coords.y, coords.z, heading or 0.0)
    while not DoesEntityExist(v.entity) do Wait(0) end
    v.netId = NetworkGetNetworkIdFromEntity(v.entity)
    SetVehicleNumberPlateText(v.entity, v.properties.plate or v.plate)
    Entity(v.entity).state:set('ox_lib:setVehicleProperties', v.properties, true)
    TriggerEvent('ox:spawnedVehicle', v.entity, v.id)
    Vehicle.setStored(v, nil)
  end
  register(v)
  return v
end

local function spawnStored(id, coords, heading, script)
  local row = sql('single', ('SELECT id, owner, `group`, plate, vin, model, data FROM vehicles WHERE %s = ? AND stored IS NOT NULL')
    :format(type(id) == 'string' and 'vin' or 'id'), { id })
  if not row then return end
  if type(row.data) == 'string' then row.data = json.decode(row.data) end
  return create(row, coords, heading, script)
end

exports('CreateVehicle', function(data, coords, heading) return shown(create(data, coords, heading, GetInvokingResource())) end)
exports('SpawnVehicle', function(id, coords, heading) return shown(spawnStored(id, coords, heading, GetInvokingResource())) end)
exports('GetVehicle', function(vin) return shown(vehicles[vin] or spawnStored(vin)) end)
exports('GetVehicleFromVin', function(vin) return shown(vehicles[vin] or spawnStored(vin)) end)
exports('GetVehicleFromEntity', function(entity) return shown(byEntity[entity]) end)
exports('GetVehicleNetworkType', networkType)
exports('GetVehicleData', function(name) if name then return models[name] end return models end)
exports('GetVehicleCalls', function()
  local out = {}
  for name in pairs(Vehicle) do out[name] = true end
  return out
end)
exports('CallVehicle', function(id, method, ...)
  local v
  if type(id) == 'number' then v = byEntity[id] else v = vehicles[id] or spawnStored(id) end
  if not v then return print(('cannot call method %s on OxVehicle<%s> (invalid id)'):format(method, id)) end
  if not Vehicle[method] then return print(('cannot call method %s on OxVehicle<%s> (method does not exist)'):format(method, id)) end
  return Vehicle[method](v, ...)
end)

-- A script that stops takes the vehicles it brought out with it: the owned ones wait in the impound.
AddEventHandler('onResourceStop', function(resource)
  local gone = {}
  for _, v in pairs(vehicles) do if v.script == resource then gone[#gone + 1] = v end end
  for _, v in ipairs(gone) do
    if v.owner or v.group then v.stored = 'impound' save(v) end
    Vehicle.remove(v)
  end
end)
