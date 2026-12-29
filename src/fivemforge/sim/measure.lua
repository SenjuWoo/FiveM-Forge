--[[
  What the resources do while nobody uses them, and while a player stands at one of their places. Nothing is judged here: numbers only.
  Returns { idle = rows, places = { { name, rows }, ... } }; a row is one resource on one side: what it does in one second.
]]
local _, _, sim, players, plan = ...
local w, p = sim.world, players[1]
local AWAY = vector3(-3500.0, 7500.0, 5.0) -- open sea, far from everything a script names
local COUNTED = { events = { 'TriggerServerEventInternal', 'TriggerLatentServerEventInternal', 'TriggerClientEventInternal', 'TriggerLatentClientEventInternal' }, pages = { 'SendNuiMessage' } }

local function snapshot(res)
  local now = { natives = res.nativeCalls, instructions = res.state:instructions() }
  for kind, names in pairs(COUNTED) do
    now[kind] = 0
    for _, name in ipairs(names) do now[kind] = now[kind] + (res.nativeCount[name] or 0) end
  end
  return now
end

local function during(ms)
  local mine, rows = {}, {}
  for _, realm in ipairs({ w.server, p and p.realm }) do
    for _, res in ipairs(realm.resources) do
      if plan.targets[res.name] and not res.def.system then
        res.work = {}
        mine[#mine + 1] = { res = res, side = realm.kind, before = snapshot(res) }
      end
    end
  end
  sim:advance(ms)
  local function second(n) return math.floor(n * 10000 / ms + 0.5) / 10 end
  for _, m in ipairs(mine) do
    local row, after, loops = { resource = m.res.name, side = m.side }, snapshot(m.res), {}
    for kind, n in pairs(after) do row[kind] = second(n - m.before[kind]) end
    for name, x in pairs(m.res.work) do loops[#loops + 1] = { name = name, runs = second(x.runs), natives = second(x.natives) } end
    table.sort(loops, function(x, y)
      if x.natives ~= y.natives then return x.natives > y.natives end
      if x.runs ~= y.runs then return x.runs > y.runs end
      return x.name < y.name
    end)
    m.res.work = nil
    row.loops = { table.unpack(loops, 1, 6) }
    rows[#rows + 1] = row
  end
  return rows
end

local out = { places = {} }
if p then p:setCoords(AWAY) end
sim:advance(3000)
out.idle = during(10000)
for i, spot in ipairs(p and plan.measure.spots or {}) do
  if i > 8 then break end
  local x, y, z = spot:match('([%-%d.]+), ([%-%d.]+), ([%-%d.]+)')
  p:setCoords(tonumber(x), tonumber(y), tonumber(z))
  sim:advance(1500)
  out.places[#out.places + 1] = { name = spot:gsub('vector3', ''), rows = during(2000) }
end
return out
