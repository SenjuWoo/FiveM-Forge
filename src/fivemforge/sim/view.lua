--[[
  Cameras, particles that go on until somebody stops them, and what a ray hits. Loaded after natives.lua.
  There is no map: a ray meets peds, vehicles and objects, and anything else a spec answers with sim:ray(function(from, to) ... end).
]]
local World, natives = ...
local C = natives.client
local floor = math.floor
local ZERO = vector3(0.0, 0.0, 0.0)

local function num(v) return tonumber(v) or 0 end
local function truthy(v) return v ~= nil and v ~= false and v ~= 0 end
local function vec(x, y, z) return vector3(num(x) + 0.0, num(y) + 0.0, num(z) + 0.0) end

-- Things a script holds by a number: res.realm[kind], a removed one is false.
local function list(res, kind)
  res.realm[kind] = res.realm[kind] or {}
  return res.realm[kind]
end
local function add(res, kind, fields)
  fields.resource = res.name
  table.insert(list(res, kind), fields)
  return #list(res, kind)
end
local function get(res, kind, h) return list(res, kind)[floor(num(h))] or nil end
local function drop(res, kind, h) if get(res, kind, h) then list(res, kind)[floor(num(h))] = false end end

-- Blips, cameras and particles belong to the script thread of a resource: the game takes them away when it stops. Entities stay.
function World.clearScreen(realm, name)
  for _, kind in ipairs({ 'blips', 'cameras', 'particles' }) do
    for i, x in ipairs(realm[kind] or {}) do if x and x.resource == name then realm[kind][i] = false end end
  end
end

-- ---- cameras -------------------------------------------------------------------------------------------------------------------

local function cam(res, h) return get(res, 'cameras', h) end
local function place(c, x, y, z, rx, ry, rz, fov) c.pos, c.rot, c.fov = vec(x, y, z), vec(rx, ry, rz), num(fov) + 0.0 end
function C.CreateCam(_, res, _, active) return add(res, 'cameras', { pos = ZERO, rot = ZERO, fov = 65.0, active = truthy(active) }) end
function C.CreateCamWithParams(w, res, name, x, y, z, rx, ry, rz, fov, active)
  local h = C.CreateCam(w, res, name, active)
  place(cam(res, h), x, y, z, rx, ry, rz, fov)
  return h
end
C.CreateCamera, C.CreateCameraWithParams = C.CreateCam, C.CreateCamWithParams
function C.SetCamParams(_, res, h, ...) if cam(res, h) then place(cam(res, h), ...) end end
function C.DoesCamExist(_, res, h) return cam(res, h) ~= nil end
function C.DestroyCam(_, res, h) drop(res, 'cameras', h) end
function C.DestroyAllCams(_, res) for i in ipairs(list(res, 'cameras')) do drop(res, 'cameras', i) end end
function C.SetCamCoord(_, res, h, x, y, z) if cam(res, h) then cam(res, h).pos = vec(x, y, z) end end
function C.SetCamRot(_, res, h, x, y, z) if cam(res, h) then cam(res, h).rot = vec(x, y, z) end end
function C.SetCamFov(_, res, h, fov) if cam(res, h) then cam(res, h).fov = num(fov) + 0.0 end end
function C.SetCamActive(_, res, h, on) if cam(res, h) then cam(res, h).active = truthy(on) end end
function C.SetCamActiveWithInterp(w, res, to, from) C.SetCamActive(w, res, to, true) C.SetCamActive(w, res, from, false) end
function C.GetCamCoord(_, res, h) return cam(res, h) and cam(res, h).pos or ZERO end
function C.GetCamRot(_, res, h) return cam(res, h) and cam(res, h).rot or ZERO end
function C.GetCamFov(_, res, h) return cam(res, h) and cam(res, h).fov or 0.0 end
function C.IsCamActive(_, res, h) return cam(res, h) ~= nil and cam(res, h).active end
function C.RenderScriptCams(_, res, on) res.realm.filming = truthy(on) end
function C.GetRenderingCam(_, res)
  if res.realm.filming then for i, c in ipairs(list(res, 'cameras')) do if c and c.active then return i end end end
  return -1
end
function C.IsCamRendering(w, res, h) return cam(res, h) ~= nil and C.GetRenderingCam(w, res) == floor(num(h)) end

-- ---- particles -----------------------------------------------------------------------------------------------------------------

local function particle(_, res) return add(res, 'particles', {}) end
local function noParticle(_, res, h) drop(res, 'particles', h) end
for _, where in ipairs({ 'AtCoord', 'OnEntity', 'OnEntityBone', 'OnPedBone' }) do C['StartParticleFxLooped' .. where] = particle end
for _, where in ipairs({ 'OnEntity', 'OnEntityBone' }) do C['StartNetworkedParticleFxLooped' .. where] = particle end
function C.DoesParticleFxLoopedExist(_, res, h) return get(res, 'particles', h) ~= nil end
C.StopParticleFxLooped, C.RemoveParticleFx = noParticle, noParticle

-- ---- rays ----------------------------------------------------------------------------------------------------------------------

-- How big a thing is for a ray, and the bits of the flags that ask for it.
local SIZE = { ped = { 0.6, 4 | 8 }, vehicle = { 1.8, 2 }, object = { 0.6, 16 } }
local function meets(w, res, from, to, wide, flags, except)
  local said = w.rayAnswer and w.rayAnswer(from, to, flags, res.realm.id)
  if said then
    if type(said) ~= 'table' then said = {} end
    return { pos = said.pos or to, normal = said.normal or vector3(0.0, 0.0, 1.0), entity = said.entity, material = said.material }
  end
  local way, long, best, near = to - from, #(to - from), nil, math.huge
  if long == 0 then return nil end
  for _, e in pairs(w.entities) do
    local size, h = SIZE[e.type], w:handle(res.realm, e)
    if h ~= 0 and h ~= except and size and size[2] & flags ~= 0 and w:entity(res.realm, h) and (e.bucket or 0) == (res.realm.ped.bucket or 0) then
      local d = e.pos - from
      local t = math.max(0.0, math.min(1.0, (d.x * way.x + d.y * way.y + d.z * way.z) / (long * long)))
      if #(d - way * t) <= size[1] + wide and t * long < near then best, near = e, t * long end
    end
  end
  return best and { pos = from + way * (near / long), normal = way * (-1.0 / long), entity = best }
end
local function shoot(w, res, from, to, wide, flags, except, wait)
  local rays = list(res, 'rays')
  rays[#rays + 1] = { hit = meets(w, res, from, to, wide, floor(num(flags)), num(except)), ready = wait and w.clock + 1 or 0 }
  return #rays
end
function C.StartShapeTestLosProbe(w, res, x1, y1, z1, x2, y2, z2, flags, except)
  return shoot(w, res, vec(x1, y1, z1), vec(x2, y2, z2), 0.0, flags, except, true)
end
function C.StartExpensiveSynchronousShapeTestLosProbe(w, res, x1, y1, z1, x2, y2, z2, flags, except)
  return shoot(w, res, vec(x1, y1, z1), vec(x2, y2, z2), 0.0, flags, except)
end
function C.StartShapeTestCapsule(w, res, x1, y1, z1, x2, y2, z2, radius, flags, except)
  return shoot(w, res, vec(x1, y1, z1), vec(x2, y2, z2), num(radius), flags, except)
end
C.StartShapeTestSweptSphere = C.StartShapeTestCapsule
-- 1 is `not yet`, 2 is the answer, once. After that, and for a number that is no ray, 0.
local function answer(w, res, h)
  local ray = get(res, 'rays', h)
  if not ray then return 0 end
  if ray.ready > w.clock then return 1 end
  drop(res, 'rays', h)
  return 2, ray.hit
end
function C.GetShapeTestResult(w, res, h)
  local status, hit = answer(w, res, h)
  if not hit then return status, 0, ZERO, ZERO, 0 end
  return status, 1, hit.pos, hit.normal, hit.entity and w:handle(res.realm, hit.entity) or 0
end
function C.GetShapeTestResultIncludingMaterial(w, res, h)
  local status, hit = answer(w, res, h)
  if not hit then return status, 0, ZERO, ZERO, 0, 0 end
  return status, 1, hit.pos, hit.normal, hit.material or 0, hit.entity and w:handle(res.realm, hit.entity) or 0
end
