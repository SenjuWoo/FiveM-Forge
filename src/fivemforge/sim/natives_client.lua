-- Natives of what one client sees, hears and presses, HTTP, rays and tasks.
local World, N, S, C, own = ...
local floor, ZERO, SCOPE, num, truthy, vec, signed, ent, float =
  own.floor, own.ZERO, own.SCOPE, own.num, own.truthy, own.vec, own.signed, own.ent, own.float

-- ---- HTTP ----------------------------------------------------------------------------------------------------------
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

-- ---- NUI -----------------------------------------------------------------------------------------------------------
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

-- ---- input ---------------------------------------------------------------------------------------------------------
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

-- ---- text, notifications, blips, screen ----------------------------------------------------------------------------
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

-- ---- world queries and tasks ---------------------------------------------------------------------------------------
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
