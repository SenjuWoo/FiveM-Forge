-- What a running version has, for `fivemforge compare`: commands, keys, exports, events, callbacks, page callbacks, blips, and the
-- tables with settings of every checked resource. versions.py runs it in the old and in the new version and compares.
local sim, plan = ...
local w = sim.world
local out = { rows = {}, values = {} }

-- An expression, run inside a resource: its global tables and the modules it has loaded, as plain data
local WALK = [[(function()
  local skip = {}
  for name in ('_G package string table math os io debug coroutine utf8 json msgpack Citizen exports GlobalState LocalPlayer promise lib cache MySQL oxmysql'
    .. ' _ENV Player Entity State glm vector2 vector3 vector4 quat vec2 vec3 vec4 vec QBCore ESX QBX Ox require bit32'):gmatch('%S+') do skip[name] = true end
  local left = 60000
  local function plain(v, seen, depth)
    left = left - 1
    if left < 0 or depth > 10 then return nil end
    local kind = type(v)
    if kind == 'number' then return (v ~= v or v == math.huge or v == -math.huge) and tostring(v) or tonumber(('%.6g'):format(v)) end
    if kind == 'string' then return #v < 400 and v or v:sub(1, 400) end
    if kind == 'boolean' then return v end
    if kind:find('^vec') then
      local t = { ('%.2f'):format(v.x), ('%.2f'):format(v.y) }
      if kind ~= 'vector2' then t[3] = ('%.2f'):format(v.z) end
      if kind == 'vector4' then t[4] = ('%.2f'):format(v.w) end
      return kind .. '(' .. table.concat(t, ', ') .. ')'
    end
    if kind ~= 'table' or seen[v] or rawget(v, '__cfx_functionReference') then return nil end
    seen[v] = true
    local t = {}
    for k, x in pairs(v) do t[tostring(k)] = plain(x, seen, depth + 1) end
    seen[v] = nil
    return t
  end
  local found = {}
  local function look(name, v)
    if type(name) ~= 'string' or type(v) ~= 'table' or skip[name] then return end
    local ok, t = pcall(plain, v, {}, 0)
    if ok and type(t) == 'table' and next(t) then found[name] = t end
  end
  for name, v in pairs(_G) do look(name, v) end
  if type(package) == 'table' and type(package.loaded) == 'table' then
    pcall(function() for name, v in pairs(package.loaded) do if not tostring(name):find('^@') then look(name, v) end end end)
  end
  return json.encode(found)
end)()]]

local function add(kind, name, res, side) out.rows[#out.rows + 1] = { kind, name, res.name, side } end

local function handlers(res, side)
  for name in pairs(res.handlers) do
    local export, callback, page = name:match('^__cfx_export_(.+)'), name:match('^__ox_cb_(.+)'), name:match('^__cfx_nui:(.+)')
    if export then add('export', export:sub(1, #res.name + 1) == res.name .. '_' and export:sub(#res.name + 2) or export, res, side)
    elseif callback then if callback ~= res.name then add('callback', callback, res, side) end
    elseif page then add('page callback', page, res, side)
    elseif not name:find('^__') and not name:find('^ox_lib:') and not name:find('ResourceSt[oa]') then add('event', name, res, side) end
  end
end

for _, realm in ipairs({ w.server, w.clients[1] }) do
  local side = realm.kind == 'server' and 'server' or 'client'
  for _, res in ipairs(realm.resources) do
    if plan.targets[res.name] and not res.def.system and res.status == 'started' then
      handlers(res, side)
      local ok, text = pcall(sim.evalIn, sim, realm, res.name, WALK)
      if ok and type(text) == 'string' then out.values[#out.values + 1] = { res.name, side, text } end
    end
  end
  for name, c in pairs(realm.commands) do if plan.targets[c.res.name] then add('command', name, c.res, side) end end
  for _, m in ipairs(realm.keymaps or {}) do
    local owner = type(m.resource) == 'table' and m.resource or { name = tostring(m.resource) }
    if plan.targets[owner.name] then add('key', m.command, owner, tostring(m.key)) end
  end
  for _, b in pairs(realm.blips or {}) do
    if b and plan.targets[b.resource] and b.pos then
      add('blip', ('sprite %s at %.0f, %.0f'):format(tostring(b.sprite), b.pos.x, b.pos.y), { name = b.resource }, side)
    end
  end
end
return out
