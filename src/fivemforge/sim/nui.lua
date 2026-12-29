--[[
  Live mode for `fivemforge ui`: the simulated server and clients stay up while a real page is open. One JSON request per
  line on stdin, one JSON answer per line on stdout. Every answer carries what the page has to know since the last one:
    { t, messages = { json text .. }, loading = { json text .. }, loadingDone, focus = { keyboard, cursor }, holder, keep, blur,
      answers = { { id, value | empty = true } }, errors = { .. }, result?, fail? }
  Requests: { op = 'start', players, lua, world = options of Sim.new }  { op = 'advance', ms }  { op = 'command', line }  { op = 'lua', code }
            { op = 'callback', id, resource, name, data }  { op = 'quit' }
]]
local World, api, plan = ...
local read, write = io.read, io.write
local sim, player
local sent, loaded, errorsSeen, answers = 0, 0, 0, {}

local function state(extra)
  local realm, out = player and player.realm, extra or {}
  out.t = sim and sim:time() or 0
  out.messages, out.loading, out.errors = json.array({}), json.array({}), json.array({})
  if realm then
    for i = sent + 1, #realm.nuiMessages do
      local m = realm.nuiMessages[i]
      if m.resource == plan.page then out.messages[#out.messages + 1] = m.text end
    end
    sent = #realm.nuiMessages
    for i = loaded + 1, #(realm.loadingMessages or {}) do out.loading[#out.loading + 1] = realm.loadingMessages[i].text end
    loaded = #(realm.loadingMessages or {})
    local mine = realm.nuiVotes[plan.page] or {}
    out.focus = { mine[1] or false, mine[2] or false }
    out.keep = mine.keep or false
    out.loadingDone = realm.loadingDone or false
    out.blur = #sim:watch('TriggerScreenblurFadeIn') > #sim:watch('TriggerScreenblurFadeOut')
  end
  if sim then
    for i = errorsSeen + 1, #sim.world.errors do
      local e = sim.world.errors[i]
      out.errors[#out.errors + 1] = e.where .. ': ' .. e.message
    end
    errorsSeen = #sim.world.errors
  end
  out.answers = json.array(answers)
  answers = {}
  return out
end

local ops = {}

local function chunk(code)
  local env = setmetatable({ sim = sim, player = player, Sim = api.Sim }, { __index = _G })
  local fn = load('return ' .. code, '=scenario', 't', env)
  local err
  if not fn then fn, err = load(code, '=scenario', 't', env) end
  if not fn then error(err, 0) end
  return fn()
end

function ops.start(q)
  local world = q.world or {}
  world.settle = 1000
  sim = api.Sim.new(world)
  if q.setup then chunk(q.setup) end
  for i = 1, q.players or 1 do
    local p = sim:join({ name = 'Player' .. i })
    player = player or p
    if p.refused then error('the player was refused: ' .. tostring(p.refused), 0) end
  end
  sim:watch('TriggerScreenblurFadeIn') sim:watch('TriggerScreenblurFadeOut')
  if q.lua then chunk(q.lua) end
end
function ops.advance(q) sim:advance(q.ms) end
function ops.command(q)
  local name = (q.line:gsub('^/', ''):match('^%S+') or ''):lower()
  local mine, known = next(plan.targets or {}) or plan.page, {} -- the page can belong to another resource
  for _, realm in ipairs({ player.realm, sim.world.server }) do
    if realm.commands[name] then return player:command(q.line) and nil end
    for n, c in pairs(realm.commands) do if c.res.name == mine then known[#known + 1] = n end end
  end
  table.sort(known)
  error(('no script registers the command %q; %s has %s'):format(name, mine, #known > 0 and table.concat(known, ', ') or 'none'), 0)
end
function ops.lua(q)
  local v = chunk(q.code)
  return { result = type(v) ~= 'table' and type(v) ~= 'userdata' and v or tostring(v) }
end

function ops.callback(q)
  local realm = player.realm
  local cb = realm.nuiCallbacks[q.resource .. '/' .. q.name]
  if not cb or cb.res.status == 'stopped' then return { missing = true } end
  local reply = World.ref(function(...)
    local empty = select('#', ...) ~= 1
    answers[#answers + 1] = { id = q.id, empty = empty, value = not empty and json.encode((...)) or nil }
  end)
  if cb.ref then
    local ok, err = sim.world:invokeRef(nil, cb.ref, msgpack.pack({ q.data, reply }))
    if not ok then error(err, 0) end
  else
    sim.world:dispatch(realm, '__cfx_nui:' .. q.name, msgpack.pack_args(q.data, reply), '', realm.byName[q.resource])
  end
end

for line in function() return read('l') end do
  local q = json.decode(line)
  if q.op == 'quit' then break end
  local ok, extra = pcall(ops[q.op], q)
  write(json.encode(state(ok and extra or not ok and { fail = type(extra) == 'table' and (extra.expectation or json.encode(extra)) or tostring(extra) } or nil)), '\n')
  io.stdout:flush()
end
return 0
