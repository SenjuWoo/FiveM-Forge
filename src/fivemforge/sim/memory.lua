--[[
  What a script sets with one native and reads back with another: clothes and faces, cars, the clock, screen effects, doors.
  Loaded after natives.lua; a native that has behaviour there keeps it. Cameras, particles and rays: view.lua.
  What the game itself would say before a script set anything is not known: the answer is neutral and stands in the report under `defaulted`.
]]
local World, natives = ...
local S, C = natives.server, natives.client
local floor = math.floor

local function num(v) return tonumber(v) or 0 end
local function truthy(v) return v ~= nil and v ~= false and v ~= 0 end
local function vec(x, y, z) return vector3(num(x) + 0.0, num(y) + 0.0, num(z) + 0.0) end
local function hash(v) v = floor(num(v)) & 0xFFFFFFFF return v >= 0x80000000 and v - 0x100000000 or v end
-- A value in the type of its default, as the native would take it.
local function like(default, v)
  if type(default) == 'boolean' then return truthy(v) end
  if math.type(default) == 'float' then return num(v) + 0.0 end
  return floor(num(v))
end

-- What was kept about an entity; every client that knows the entity sees it.
local function shelf(w, res, h)
  local e = w:entity(res.realm, h)
  if not e then return nil end
  e.kept = e.kept or {}
  return e.kept
end
local function row(place, key)
  place[key] = place[key] or {}
  return place[key]
end

-- kept('clothes', 1, { drawable = 0 }, { Setter = 'drawable texture' }, { Getter = 'drawable' })
-- `keys` is how many arguments behind the entity choose the slot. A setter names the fields that follow, a getter the field it gives.
-- A field without a default is unknown until a script set it.
local function kept(group, keys, defaults, setters, getters)
  local function slot(args)
    local key = { group }
    for i = 1, keys do key[#key + 1] = tostring(floor(num(args[i]))) end
    return table.concat(key, ' ')
  end
  for name, fields in pairs(setters) do
    C[name] = C[name] or function(w, res, h, ...)
      local place, args, i = shelf(w, res, h), { ... }, keys
      if not place then return end
      local r = row(place, slot(args))
      for field in fields:gmatch('%S+') do
        i = i + 1
        r[field] = args[i] == nil and 0 or args[i]
      end
    end
  end
  for name, field in pairs(getters) do
    C[name] = C[name] or function(w, res, h, ...)
      local place = shelf(w, res, h)
      local v = place and (place[slot({ ... })] or {})[field]
      local default = defaults[field]
      if v == nil then
        if default == nil then w:unknown(res, name) return 0.0 end
        return default
      end
      return like(default == nil and 0.0 or default, v)
    end
  end
end

-- ---- people --------------------------------------------------------------------------------------------------------------------

kept('clothes', 1, { drawable = 0, texture = 0, palette = 0 }, { SetPedComponentVariation = 'drawable texture palette' },
  { GetPedDrawableVariation = 'drawable', GetPedTextureVariation = 'texture', GetPedPaletteVariation = 'palette' })
kept('prop', 1, { drawable = -1, texture = -1 }, { SetPedPropIndex = 'drawable texture' }, { GetPedPropIndex = 'drawable', GetPedPropTextureIndex = 'texture' })
kept('overlay', 1, { index = 255 }, { SetPedHeadOverlay = 'index opacity', SetPedHeadOverlayColor = 'kind first second' }, { GetPedHeadOverlayValue = 'index' })
kept('face', 1, { scale = 0.0 }, { SetPedFaceFeature = 'scale' }, { GetPedFaceFeature = 'scale' })
kept('hair', 0, { colour = 0, highlight = 0 }, { SetPedHairTint = 'colour highlight' }, { GetPedHairColor = 'colour', GetPedHairHighlightColor = 'highlight' })
kept('eyes', 0, { colour = 0 }, { SetPedEyeColor = 'colour' }, { GetPedEyeColor = 'colour' })
kept('flag', 1, { on = false }, { SetPedConfigFlag = 'on' }, { GetPedConfigFlag = 'on' })

local function forget(w, res, h, group)
  local place = shelf(w, res, h) or {}
  for key in pairs(place) do if key:match('^%S+') == group then place[key] = nil end end
end
function C.SetPedDefaultComponentVariation(w, res, ped) forget(w, res, ped, 'clothes') end
function C.ClearAllPedProps(w, res, ped) forget(w, res, ped, 'prop') end
function C.ClearPedProp(w, res, ped, slot)
  local place = shelf(w, res, ped)
  if place then place['prop ' .. floor(num(slot))] = nil end
end
function C.GetPedHeadOverlayData(w, res, ped, slot)
  local place = shelf(w, res, ped)
  if not place then return false, 0, 0, 0, 0, 0.0 end
  local r = place['overlay ' .. floor(num(slot))] or {}
  return true, floor(num(r.index or 255)), floor(num(r.kind)), floor(num(r.first)), floor(num(r.second)), num(r.opacity) + 0.0
end
function C.HasPedHeadBlendFinished(w, res, ped) return w:entity(res.realm, ped) ~= nil end

-- What a ped is doing just now: a script does it to him (cuffs, ragdoll), or a spec says so with player:doing('swimming').
World.DOING = {
  swimming = { 'IsPedSwimming' }, diving = { 'IsPedSwimmingUnderWater', 'IsPedSwimming' }, falling = { 'IsPedFalling' }, climbing = { 'IsPedClimbing' },
  jumping = { 'IsPedJumping' }, ragdoll = { 'IsPedRagdoll' }, cuffed = { 'IsPedCuffed' }, shooting = { 'IsPedShooting' }, reloading = { 'IsPedReloading' },
  parachuting = { 'IsPedInParachuteFreeFall' }, sprinting = { 'IsPedSprinting' }, running = { 'IsPedRunning' }, walking = { 'IsPedWalking' },
  fighting = { 'IsPedInMeleeCombat' }, covering = { 'IsPedInCover' },
}
local asks = {}
for state, names in pairs(World.DOING) do
  for _, name in ipairs(names) do
    asks[name] = asks[name] or {}
    table.insert(asks[name], state)
  end
end
for name, states in pairs(asks) do
  local function is(w, res, ped)
    local e = w:entity(res.realm, ped)
    for _, state in ipairs(states) do
      if e and e.doing and (e.doing[state] or 0) > w.clock then return true end
    end
    return false
  end
  C[name] = C[name] or is
  if name == 'IsPedRagdoll' then S[name] = S[name] or is end
end
local function doing(w, res, ped, state, till)
  local e = w:entity(res.realm, ped)
  if not e then return false end
  e.doing = e.doing or {}
  e.doing[state] = till
  return true
end
function S.IsPedHandcuffed(w, res, ped)
  local e = w:entity(res.realm, ped)
  return e ~= nil and e.doing ~= nil and e.doing.cuffed ~= nil
end
function C.SetEnableHandcuffs(w, res, ped, on) doing(w, res, ped, 'cuffed', truthy(on) and math.huge or nil) end
function C.UncuffPed(w, res, ped) doing(w, res, ped, 'cuffed', nil) end
function C.SetPedCanRagdoll(w, res, ped, on)
  local e = w:entity(res.realm, ped)
  if e then e.stiff = not truthy(on) end
end
function C.CanPedRagdoll(w, res, ped)
  local e = w:entity(res.realm, ped)
  return e ~= nil and not e.stiff
end
-- Kind 1 is made not to work in a networked game.
function C.SetPedToRagdoll(w, res, ped, ms, _, kind)
  local e = w:entity(res.realm, ped)
  if not e or e.stiff or floor(num(kind)) == 1 then return false end
  return doing(w, res, ped, 'ragdoll', w.clock + math.max(num(ms), 1))
end

-- ---- vehicles ------------------------------------------------------------------------------------------------------------------

kept('door', 1, { open = 0.0, broken = false }, {}, { GetVehicleDoorAngleRatio = 'open', IsVehicleDoorDamaged = 'broken' })
kept('extra', 1, { on = false }, {}, { IsVehicleExtraTurnedOn = 'on' })
kept('tyre', 1, { burst = false }, {}, { IsVehicleTyreBurst = 'burst' })
kept('neon', 1, { on = false }, { SetVehicleNeonLightEnabled = 'on' }, { IsVehicleNeonLightEnabled = 'on' })
kept('xenon', 0, { colour = 255 }, { SetVehicleXenonLightsColor = 'colour' }, { GetVehicleXenonLightsColor = 'colour' })
kept('gears', 0, {}, { SetVehicleHighGear = 'top', SetVehicleCheatPowerIncrease = 'power', SetVehicleGravityAmount = 'gravity' },
  { GetVehicleCheatPowerIncrease = 'power', GetVehicleGravityAmount = 'gravity' })

local function put(group, field, value) return function(w, res, vehicle, index, more)
  local place = shelf(w, res, vehicle)
  if not place then return end
  if type(value) == 'function' then more = value(more) else more = value end
  row(place, group .. ' ' .. floor(num(index)))[field] = more
end end
C.SetVehicleDoorOpen, C.SetVehicleDoorShut = put('door', 'open', 1.0), put('door', 'open', 0.0)
C.SetVehicleDoorBroken = put('door', 'broken', true)
C.SetVehicleTyreBurst, C.SetVehicleTyreFixed = put('tyre', 'burst', true), put('tyre', 'burst', false)
C.SetVehicleExtra = put('extra', 'on', function(off) return not truthy(off) end) -- its switch says `off`
function C.SetVehicleDoorsShut(w, res, vehicle) for i = 0, 7 do C.SetVehicleDoorShut(w, res, vehicle, i) end end
function C.IsVehicleDoorFullyOpen(w, res, vehicle, index) return C.GetVehicleDoorAngleRatio(w, res, vehicle, index) >= 1.0 end

-- Handling by class and field, for one vehicle. What the files of the car say is not known here.
for kind, none in pairs({ Float = 0.0, Int = 0, Vector = vector3(0.0, 0.0, 0.0) }) do
  local function key(class, field) return ('handling %s %s'):format(class, field) end
  C['SetVehicleHandling' .. kind] = function(w, res, vehicle, class, field, value)
    local place = shelf(w, res, vehicle)
    if place then row(place, key(class, field)).value = value end
  end
  C['GetVehicleHandling' .. kind] = function(w, res, vehicle, class, field)
    local v = ((shelf(w, res, vehicle) or {})[key(class, field)] or {}).value
    if v == nil then w:unknown(res, 'GetVehicleHandling' .. kind) return none end
    return kind == 'Vector' and v or like(none, v)
  end
end

-- ---- time and the look of the screen -------------------------------------------------------------------------------------------

-- A minute of the game lasts two seconds. A client's clock starts at noon and goes on from where a script put it.
local function clock(w, res)
  local c = res.realm.gameClock
  if not c then
    c = { base = 12 * 3600, at = 0, perMinute = 2000 }
    res.realm.gameClock = c
  end
  return c, floor(c.base + (c.stopped and 0 or (w.clock - c.at) * 60 / c.perMinute)) % 86400
end
local function setClock(w, res, h, m, s)
  local c = clock(w, res)
  c.base, c.at = num(h) * 3600 + num(m) * 60 + num(s), w.clock
end
C.NetworkOverrideClockTime, C.SetClockTime = setClock, setClock
function C.PauseClock(w, res, on)
  local c, now = clock(w, res)
  c.base, c.at, c.stopped = now, w.clock, truthy(on)
end
function C.NetworkOverrideClockMillisecondsPerGameMinute(w, res, ms)
  local c, now = clock(w, res)
  c.base, c.at, c.perMinute = now, w.clock, math.max(num(ms), 1)
end
function C.NetworkClearClockTimeOverride(_, res) res.realm.gameClock = nil end
function C.GetClockHours(w, res) return select(2, clock(w, res)) // 3600 end
function C.GetClockMinutes(w, res) return select(2, clock(w, res)) // 60 % 60 end
function C.GetClockSeconds(w, res) return select(2, clock(w, res)) % 60 end

for _, slot in ipairs({ 'Timecycle', 'ExtraTimecycle' }) do
  C['Set' .. slot .. 'Modifier'] = function(_, res, name) res.realm[slot] = tostring(name) end
  C['Clear' .. slot .. 'Modifier'] = function(_, res) res.realm[slot] = nil end
  C['Get' .. slot .. 'ModifierIndex'] = function(_, res) return res.realm[slot] and 1 or -1 end -- the true number depends on the files of the game
end
C.SetTransitionTimecycleModifier = C.SetTimecycleModifier

-- ---- doors of the map ----------------------------------------------------------------------------------------------------------

local function doorOf(res, id) return (res.realm.doors or {})[hash(id)] end
function C.AddDoorToSystem(_, res, id, model, x, y, z)
  res.realm.doors = res.realm.doors or {}
  res.realm.doors[hash(id)] = { model = hash(model), pos = vec(x, y, z), state = 0, open = 0.0 }
end
function C.RemoveDoorFromSystem(_, res, id) if doorOf(res, id) then res.realm.doors[hash(id)] = nil end end
function C.IsDoorRegisteredWithSystem(_, res, id) return doorOf(res, id) ~= nil end
function C.DoorSystemSetDoorState(_, res, id, state) if doorOf(res, id) then doorOf(res, id).state = floor(num(state)) end end
function C.DoorSystemGetDoorState(_, res, id) return doorOf(res, id) and doorOf(res, id).state or -1 end
C.DoorSystemGetDoorPendingState = C.DoorSystemGetDoorState
function C.DoorSystemSetOpenRatio(_, res, id, open) if doorOf(res, id) then doorOf(res, id).open = num(open) + 0.0 end end
function C.DoorSystemGetOpenRatio(_, res, id) return doorOf(res, id) and doorOf(res, id).open or 0.0 end
function C.DoorSystemFindExistingDoor(_, res, x, y, z, model)
  for id, d in pairs(res.realm.doors or {}) do
    if d.model == hash(model) and #(d.pos - vec(x, y, z)) < 1.0 then return true, id end
  end
  return false, 0
end

-- ---- who killed whom -------------------------------------------------------------------------------------------------

-- p:damage remembers it; whoever stands up again was killed by nobody.
local function death(w, res, h)
  local e = w:entity(res.realm, h)
  if not e or e.health > 100 or not e.killer or e.killer.gone then return 0, 0 end
  return w:handle(res.realm, e.killer), e.killedWith
end
for _, side in ipairs({ S, C }) do
  side.GetPedSourceOfDeath = function(w, res, h) return (death(w, res, h)) end
  side.GetPedCauseOfDeath = function(w, res, h) return (select(2, death(w, res, h))) end
end
C.NetworkGetEntityKillerOfPlayer = function(w, res, player)
  local killer, weapon = death(w, res, C.GetPlayerPed(w, res, player))
  return killer ~= 0 and killer or -1, weapon
end
