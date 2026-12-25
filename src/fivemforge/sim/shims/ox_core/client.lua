-- Stand-in for ox_core's TypeScript client (1.5.14): the player object, its exports and events. No character screen.
local player = {}
local groups, meta = {}, {}
local loaded = false

RegisterNetEvent('ox:startCharacterSelect', function(userId)
  player.userId = userId
  groups, meta = {}, {}
  if loaded then
    loaded = false
    TriggerEvent('ox:playerLogout')
  end
end)

RegisterNetEvent('ox:setActiveCharacter', function(character, list)
  player.charId, player.stateId = character.charId, character.stateId
  for name, grade in pairs(list) do groups[name] = grade end
  loaded = true
  TriggerEvent('ox:playerLoaded', player, character.isNew)
end)

RegisterNetEvent('ox:setPlayerData', function(key, value)
  if not player.charId then return end
  meta[key] = value
  TriggerEvent('ox:player:' .. key, value)
end)

RegisterNetEvent('ox:setGroup', function(name, grade) groups[name] = grade end)

local Methods = {}
function Methods.get(key) return meta[key] end
function Methods.getGroups() return groups end
function Methods.getGroup(filter)
  if type(filter) == 'string' then return groups[filter] end
  if type(filter) ~= 'table' then return end
  if filter[1] then
    for _, name in ipairs(filter) do if groups[name] then return { name, groups[name] } end end
  else
    for name, grade in pairs(filter) do if groups[name] and groups[name] >= grade then return { name, groups[name] } end end
  end
end
function Methods.getGroupByType(kind)
  local names = {}
  for _, name in ipairs(GlobalState.groups or {}) do
    if GlobalState['group.' .. name].type == kind then names[#names + 1] = name end
  end
  return Methods.getGroup(names)
end

exports('GetPlayer', function() return player end)
exports('GetPlayerCalls', function()
  local out = {}
  for name in pairs(Methods) do out[name] = true end
  return out
end)
exports('CallPlayer', function(method, ...) return Methods[method](...) end)

CreateThread(function() TriggerServerEvent('ox:playerJoined') end)
