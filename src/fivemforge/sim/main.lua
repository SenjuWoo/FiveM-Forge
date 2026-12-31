--[[
  Entry point: cfxhost run main.lua <plan.json>. Prints one JSON document.
  modes: `test` runs spec files, `boot` starts the resources, joins players, lets time pass and reports.
]]
local planFile = arg[1]
local readFile = rt.readfile
local plan = json.decode((assert(readFile(planFile), 'cannot read the plan ' .. tostring(planFile))))
local dir = plan.dir

local function part(name, ...)
  local src = assert(readFile(dir .. '/' .. name), 'missing ' .. name)
  return assert(load(src, '@fivemforge/' .. name, 't'))(...)
end

function joaat(s) -- the runtime's own literal hash, so the results cannot differ
  return load('return `' .. tostring(s):gsub('[`\\\n]', '') .. '`')()
end

local World = part('host.lua', part)
local natives = part('natives.lua', World, part)
part('memory.lua', World, natives)
part('view.lua', World, natives)
part('entities.lua', World)
local api = part('api.lua', World)
plan.natives = json.decode((assert(readFile(plan.nativesFile), 'cannot read the native table')))
api.Sim.plan = plan
api.part = part
part('incidents.lua', World, api)
api.Sim.prelude = assert(readFile(dir .. '/prelude.lua'))
api.Sim.shims = {}
for _, name in ipairs(plan.shims or {}) do
  local shim = part('shims/' .. name .. '.lua', World, api)
  if shim then api.Sim.shims[#api.Sim.shims + 1] = shim end
end

local function keys(t, limit)
  local list = {}
  for k in pairs(t) do list[#list + 1] = k end
  table.sort(list)
  local out = { table.unpack(list, 1, limit) }
  return #out > 0 and out or nil, #list
end

-- { events = { name = ran }, callbacks, nui, commands } of the checked resources in these realms: what was registered, and what was ever entered.
local function entered(realms)
  local out = { events = {}, callbacks = {}, nui = {}, commands = {} }
  local function add(kind, name, res, ran)
    local key = plan.targets[res.name] and not res.def.system and name .. ' (' .. res.name .. ')'
    if key then out[kind][key] = out[kind][key] or ran or false end
  end
  for _, realm in ipairs(realms) do
    for _, res in ipairs(realm.resources) do
      for name in pairs(res.handlers) do
        local ran, callback = res.ran[name], name:match('^__ox_cb_(.+)')
        if callback then
          if callback ~= res.name then add('callbacks', callback, res, ran) end -- ox_lib receives its answers under the resource's name
        elseif name:find('^__cfx_nui:') then add('nui', name:sub(11), res, ran)
        elseif not name:find('^__') and not name:find('^ox_lib:') and not name:find('ResourceStop$') then add('events', name, res, ran) end
      end
    end
    for name, c in pairs(realm.commands) do add('commands', name, c.res, c.ran) end
  end
  return out
end

if plan.mode == 'nui' then return part('nui.lua', World, api, plan) end

local out = { ok = true }

if plan.mode == 'test' then
  out.tests, out.load = {}, {}
  for _, f in ipairs(plan.specs) do
    local err = api.loadSpec(f.path, f.name, f.helpers)
    if err then out.load[#out.load + 1] = { file = f.name, message = err } out.ok = false end
  end
  local total = { defaulted = {}, warnings = {}, unhandled = {} }
  local passed, failed, skipped = 0, 0, 0
  for _, t in ipairs(api.tests) do
    if not plan.filter or t.name:lower():find(plan.filter:lower(), 1, true) then
      local row = api.runTest(t)
      for k in pairs(total) do for x in pairs(row.extra and row.extra[k] or {}) do total[k][x] = true end end
      row.extra = nil
      if row.status == 'passed' then passed = passed + 1 elseif row.status == 'skipped' then skipped = skipped + 1 else failed = failed + 1 out.ok = false end
      out.tests[#out.tests + 1] = row
    end
  end
  out.passed, out.failed, out.skipped = passed, failed, skipped
  out.defaulted, out.warnings, out.unhandled = keys(total.defaulted, 40), keys(total.warnings, 25), keys(total.unhandled, 25)
  if plan.coverage then
    out.coverage = {}
    for chunk, lines in pairs(api.coverage or {}) do
      local list = {}
      for l in pairs(lines) do list[#list + 1] = l end
      table.sort(list)
      out.coverage[chunk] = list
    end
    out.active = {}
    for _, def in ipairs(plan.resources) do
      if def.cover then
        for _, set in ipairs({ def.server or {}, def.client or {} }) do
          for _, f in ipairs(set) do
            local src = f.path:match('%.lua$') and readFile(f.path)
            if src and not out.active[f.chunk] then
              local ok, lines = pcall(rt.activelines, src)
              if ok and lines then
                local list = {}
                for l in pairs(lines) do list[#list + 1] = l end
                table.sort(list)
                out.active[f.chunk] = list
              end
            end
          end
        end
      end
    end
  end
else
  local sim = api.Sim.new({ settle = plan.settle or 4000, items = plan.drive and plan.drive.items })
  local w, players, hasCharacter = sim.world, {}, nil
  local function failed(where, message) w:note('errors', { where = where, kind = 'setup', message = message, trace = '' }) end
  local waiting = {}
  local function join(i, last)
    local p = sim:join({ name = 'Player' .. i, identifiers = waiting[i] and waiting[i].ids })
    if not p.refused then players[#players + 1] = p return end
    waiting[i] = { ids = p.realm.identifiers }
    if last then
      w:note('warnings', { where = 'player ' .. i, message = 'was refused: ' .. tostring(p.refused) })
      out.refused = out.refused or { says = tostring(p.refused), identifiers = p.realm.identifiers }
    end
  end
  for i = 1, plan.players or 1 do join(i, #(plan.commands or {}) == 0) end
  if next(waiting) and #(plan.commands or {}) > 0 then -- a whitelist: the console lets them in, then they try once more
    for _, line in ipairs(plan.commands) do sim:console(line) end
    for i = 1, plan.players or 1 do if waiting[i] then join(i, true) end end
    plan.commands = {}
  end
  local framework = sim.framework and sim:framework() -- the method comes with the shims, and `real --compare` runs without them
  if framework then
    hasCharacter = function(p) return p:character() end
    for _, p in ipairs(plan.login and players or {}) do
      local ok, err = pcall(p.login, p)
      if not ok then failed('player ' .. p.id, 'login: ' .. tostring(err)) end
    end
  end
  if plan.setup then
    local check, err = api.runSetup(plan.setup.path, plan.setup.name, { sim = sim, players = players, player = players[1] })
    if err then failed(plan.setup.name, err) elseif type(check) == 'function' then hasCharacter = check end
  end
  for _, line in ipairs(plan.commands or {}) do sim:console(line) end
  for _, line in ipairs(plan.typed or {}) do if players[1] then players[1]:command(line) end end
  sim:advance(plan.run or 5000)
  if plan.measure then out.measured = part('measure.lua', World, api, sim, players, plan) end
  if plan.drive then out.drive = part('drive.lua', World, api, sim, players, plan) end
  if plan.have then out.have = part('have.lua', sim, plan) end
  if hasCharacter then
    out.characters = 0
    for _, p in ipairs(players) do
      local ok, has = pcall(hasCharacter, p)
      if not ok then failed(plan.setup and plan.setup.name or 'character', tostring(has)) elseif has then out.characters = out.characters + 1 end
    end
  end
  out.joined, out.framework = #players, framework
  out.server, out.client = entered({ w.server }), entered(w.clients)
  if plan.bodies then -- functions given to a callback registry of the framework's own: entered when one of their lines ran
    for _, res in ipairs(w.server.resources) do if res.def.cover then w:collectCoverage(res) end end
    out.bodies = {}
    for i, b in ipairs(plan.bodies) do
      local lines = (w.coverage or {})[b.chunk]
      out.bodies[i] = false
      for l = b.first, b.last do if lines and lines[l] then out.bodies[i] = true break end end
    end
  end
  out.virtual_ms = sim:time()
  out.errors, out.warnings, out.log = {}, {}, {}
  local seen = {}
  for _, e in ipairs(w.errors) do
    local key = e.where .. e.message
    if seen[key] then seen[key].times = (seen[key].times or 1) + 1
    else
      seen[key] = { where = e.where, kind = e.kind, message = e.message, trace = e.trace ~= '' and e.trace or nil, t = e.t }
      if #out.errors < 40 then out.errors[#out.errors + 1] = seen[key] end
    end
  end
  local warned = {}
  for _, e in ipairs(w.warnings) do if w:reported(e.where) then warned[(e.where or '') .. ': ' .. e.message] = true end end
  out.warnings = keys(warned, 40)
  for i = math.max(1, #w.log - (plan.logLines or 30) + 1), #w.log do out.log[#out.log + 1] = w.log[i].where .. ': ' .. w.log[i].text end
  local un = {}
  for _, x in ipairs(w.unhandled) do if w:reported(x.from) then un[x.name .. ' (' .. x.side .. ')'] = true end end
  out.unhandled = keys(un, 40)
  out.defaulted = keys(w.stubbed, 60)
  out.resources = {}
  for _, realm in ipairs(w.realms) do
    for _, res in ipairs(realm.resources) do
      if not res.def.system then
        local per = plan.run and plan.run > 0 and res.ticks > 0 and res.state:instructions() // res.ticks or 0
        out.resources[#out.resources + 1] = {
          resource = res.name, side = realm.kind == 'server' and 'server' or 'client' .. realm.id, status = res.status,
          ticks = res.ticks, instructions_per_tick = per, native_calls = res.nativeCalls,
        }
      end
    end
  end
  local cmds = {}
  for _, realm in ipairs({ w.server, w.clients[1] }) do for n, c in pairs(realm.commands) do cmds['/' .. n .. ' (' .. c.res.name .. ', ' .. realm.kind .. ')'] = true end end
  out.commands = keys(cmds, 60)
  out.ok = #out.errors == 0
end

io.write(json.encode(out), '\n')
return out.ok and 0 or 1
