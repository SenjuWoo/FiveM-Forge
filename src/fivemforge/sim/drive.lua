--[[
  Uses a resource the way its players do, and the way a cheater does, while the simulator watches: `boot --drive`, `check --run`.

  plan.drive = { seconds, spots = { "vector3(..)" }, ways = { { kind, side, name, resource, at, good = "Lua text of the arguments", guessed = { names },
                 args = { names }, spot = "vector3(..)", job, items = { names }, closed } } }
  Three people: `me` has rights, money and the job a way asks for; `other` stands beside; `stranger` has nothing and sends what he likes.
  The answer: { calls, ways = { kind = { total, called } }, left, findings = { { what, where, message, trace, way, with, who, guessed, times } } }.
  what: error, sql, endless, silent, empty, money, free, theirs, broke, focus, stuck, loops, entities, stop, restart
]]
local World, api, sim, players, plan = ...
local w, drive, targets = sim.world, plan.drive, plan.targets
local pages = api.part('drive_pages.lua', sim)
local FAR = vector3(-3000.0, -3000.0, 50.0)
local BAD = { -1, 0 / 0, 2 ^ 53, 1.5, '', "x' OR 1=1 -- ", {}, false, 1 / 0, 1 << 62 }
local HOSTILE, MENU, CONTROLS, PER_FRAME = 60, 12, 8, 60

local ENDLESS = 'it runs and runs without a Wait: the server or the game stands still until it is over'

local started = os.clock()
local out = { calls = 0, ways = {}, findings = {}, lacks = {}, left = {} }
local seen, step = {}, nil

local function late() return os.clock() - started > drive.seconds end

local function note(what, where, message, trace)
  local export, lacks = message:match('No such export (%S+) in resource ([%w_%-]+)')
  if lacks and not w.defs[lacks] then -- not on this PC: nobody can say whether the call is right
    out.lacks[lacks] = out.lacks[lacks] or {}
    out.lacks[lacks][export] = true
    return
  end
  local key = what .. '|' .. tostring(where) .. '|' .. message:gsub('%d%d+', '#') .. '|' .. ((what == 'error' or what == 'warn') and '' or step.way)
  local old = seen[key]
  if old then old.times = old.times + 1 return end
  seen[key] = { what = what, where = where, message = message, trace = trace, last = step.of.last, at = step.of.at, way = step.way, with = step.with, who = step.who, guessed = step.guessed, times = 1 }
  out.findings[#out.findings + 1] = seen[key]
end

-- An error of a library or framework counts when the resource under test called it: its line stands in the trace.
local function ours(e)
  if w:reported(e.where) then return true end
  for name in ('\n' .. tostring(e.trace or '') .. '\n' .. e.message):gmatch('@([%w_%-]+)/') do if targets[name] then return true end end
  return false
end

local read, heard = #w.errors, 0
local OWN = { 'kicked by the server', 'was dropped by the server', 'who is not connected', 'is not Lua; the simulator', 'is not simulated', 'has no mock' } -- the drive's own doing, or known
local function warnings()
  for i = heard + 1, #w.warnings do
    local e, own = w.warnings[i], false
    for _, text in ipairs(OWN) do own = own or e.message:find(text, 1, true) ~= nil end
    if not own and e.where and w:reported(e.where) and targets[e.where:match('^(.-)@') or ''] and step.who ~= 'a cheater' then note('warn', e.where, e.message) end
  end
  heard = #w.warnings
end
local function errors()
  warnings()
  local cause
  for i = read + 1, #w.errors do
    local e = w.errors[i]
    -- an error inside a function of another resource arrives at the caller without its text
    if e.message:find('%S') then cause = e.message else e.message = cause or 'the function it called raised an error' end
    if e.kind ~= 'setup' and ours(e) then
      local endless = e.message:find('RUNAWAY', 1, true)
      if endless then step.of.endless = true end
      note(e.kind == 'sql' and 'sql' or endless and 'endless' or 'error', e.where, endless and ENDLESS or e.message, e.trace)
    end
  end
  read = #w.errors
end

-- ---- people -------------------------------------------------------------------------------------------------------------------

local framework = sim.framework and sim:framework()
local HERE = FAR
local function newcomer(name, opts)
  local p = sim:join(name)
  if p.refused then return nil end
  if framework then pcall(p.login, p, opts) end
  return p
end

local me, other = players[1], players[2] or newcomer('Other', { cash = 1000, bank = 1000 })
if not me then return out end
other = other or me
w.principals[#w.principals + 1] = { child = 'player.' .. me.id, parent = 'group.admin' }
for _, object in ipairs({ 'command', 'admin' }) do sim:allow('group.admin', object) end
if framework == 'esx' then pcall(sim.eval, sim, 'es_extended', "ESX.GetPlayerFromId(...).setGroup('admin')", me.id)
elseif framework == 'qbcore' then pcall(sim.eval, sim, 'qb-core', "QBCore.Functions.AddPermission(..., 'god')", me.id) end
for _, account in ipairs(framework and { 'cash', 'bank' } or {}) do pcall(me.setMoney, me, account, 100000) end

local car = sim:spawn('vehicle', 'adder', vector3(FAR.x + 3.0, FAR.y, FAR.z), { plate = 'FORGE 01', bucket = 0 })
local env = setmetatable({ me = me, other = other, car = car }, { __index = function(_, k) if k == 'HERE' then return HERE end return _G[k] end })
local function values(text)
  local fn = load('return ' .. text, '=arguments', 't', env)
  return table.pack(fn())
end

local function stand(p, spot)
  HERE = spot and values(spot)[1] or FAR
  if p:connected() then p:setCoords(HERE.x, HERE.y, HERE.z) end
  if other:connected() then other:setCoords(HERE.x + 1.0, HERE.y, HERE.z) end
  car.pos = vector3(HERE.x + 3.0, HERE.y, HERE.z)
end

local stranger
local function anybody()
  if not (stranger and stranger:connected()) then stranger = newcomer('Stranger', framework and { cash = 1000, bank = 1000 }) end
  return stranger
end

-- ---- what somebody owns -----------------------------------------------------------------------------------------------------------

local ITEMS = {
  esx = { 'es_extended', 'local o = {} for _, i in pairs(ESX.GetPlayerFromId(...).getInventory()) do o[i.name] = (o[i.name] or 0) + i.count end return o' },
  qbcore = { 'qb-core', 'local o = {} for _, i in pairs(QBCore.Functions.GetPlayer(...).PlayerData.items) do o[i.name] = (o[i.name] or 0) + i.amount end return o' },
}
local function owns(p)
  if not framework or not p:connected() then return nil end
  local has = { money = {}, items = {} }
  for _, account in ipairs({ 'cash', 'bank', 'black' }) do
    local ok, n = pcall(p.money, p, account)
    has.money[account] = ok and tonumber(n) or 0
  end
  local list = ITEMS[framework]
  if sim.world.server.byName.ox_inventory then
    local ok, rows = pcall(sim.export, sim, 'ox_inventory', 'GetInventoryItems', p.id)
    for _, i in pairs(ok and type(rows) == 'table' and rows or {}) do has.items[i.name] = (has.items[i.name] or 0) + i.count end
  elseif list then
    local ok, rows = pcall(sim.eval, sim, list[1], list[2], p.id)
    has.items = ok and type(rows) == 'table' and rows or {}
  end
  if sim.world.server.byName.ox_inventory or framework ~= 'esx' then has.items.money, has.items.cash, has.items.black_money = nil, nil, nil end -- counted above
  return has
end

local function shown(n) return n % 1 == 0 and ('%d'):format(n) or tostring(n) end

-- What came in and what went out between two looks: { money, items, lost, text, nan, below }
local function change(a, b)
  local d = { money = 0, items = 0, lost = false }
  if not a or not b then return d end
  local came = {}
  for account, n in pairs(b.money) do
    local before = a.money[account] or 0
    if n ~= n then d.nan = account
    elseif n < 0 and before >= 0 then d.below = account end
    if n > before then d.money = d.money + n - before came[#came + 1] = ('%s %s money'):format(shown(n - before), account) elseif n < before then d.lost = true end
  end
  for item, n in pairs(b.items) do
    local before = a.items[item] or 0
    if n > before then d.items = d.items + n - before came[#came + 1] = ('%s x %s'):format(shown(n - before), item) end
  end
  for item, n in pairs(a.items) do if n > (b.items[item] or 0) then d.lost = true end end
  table.sort(came)
  d.text = table.concat(came, ', ')
  return d
end

-- ---- one call -----------------------------------------------------------------------------------------------------------------------

local function count(way, called)
  local kind = out.ways[way.kind] or { total = 0, called = 0 }
  out.ways[way.kind] = kind
  if called then kind.called = kind.called + 1 else kind.total = kind.total + 1 end
end

-- How the resources under test left the player after a call, and the call it began with: { frozen = { step, resource } }.
local held, forced = {}, {}
local function watch()
  local ped, fade = me.realm.ped, me.realm.fade
  local by = ped.by or {}
  for state, from in pairs({
    frozen = ped.frozen and by.frozen or false, invisible = ped.visible == false and by.visible or false,
    ['in front of a black screen'] = fade and fade.to == 'out' and fade.by or false,
  }) do held[state] = targets[from] and (held[state] or { step = step, by = from }) or nil end
end

local SAY = { nui = 'page callback', received = 'client event', statebag = 'state' }
-- `with` says in words what was sent; fn does it.
local function call(way, who, with, guessed, fn, pause)
  step = { of = way, way = way.kind == 'place' and way.name or ('%s %s'):format(SAY[way.kind] or way.kind, way.name), with = with, who = who, guessed = guessed }
  out.calls = out.calls + 1
  local ok, err = pcall(fn)
  sim:advance(pause or 250)
  errors()
  watch()
  if not ok then
    local text = type(err) == 'table' and tostring(err.expectation or err.message) or tostring(err)
    if text:find('never called cb', 1, true) then note('silent', way.at, 'cb is never called, so the page waits for ever')
    elseif text:find('did not answer', 1, true) then note('silent', way.at, 'no answer comes: who asked waits until the time runs out')
    elseif text:find('called cb() without a value', 1, true) then note('silent', way.at, 'cb() without a value sends nothing, so the page waits for ever')
    elseif text:find('RUNAWAY', 1, true) then note('endless', way.at, ENDLESS) end
  end
  return ok
end

local function printed(v, depth)
  if v ~= v then return 'NaN' end
  if type(v) == 'table' then
    if (depth or 0) > 1 then return '{...}' end
    local rows, n = {}, 0
    for k, x in pairs(v) do n = n + 1 if n <= 4 then rows[n] = (type(k) == 'number' and '' or tostring(k) .. ' = ') .. printed(x, (depth or 0) + 1) end end
    return '{ ' .. table.concat(rows, ', ') .. (n > 4 and ', ...' or '') .. ' }'
  end
  if type(v) == 'string' then return ("'%s'"):format(#v > 40 and v:sub(1, 40) .. '...' or v) end
  if math.type(v) == 'float' and v % 1 == 0 and math.abs(v) < 9e18 then return ('%.0f'):format(v) end
  return tostring(v)
end
local function list(args)
  local rows = {}
  for i = 1, args.n do rows[i] = printed(args[i]) end
  return args.n == 0 and 'no arguments' or table.concat(rows, ', ')
end

-- Every hostile version of the good arguments: { words, args }.
local function spoiled(way, good)
  local all = { { list(good), good }, { 'no arguments', table.pack() } }
  local function put(words, args) if #all < HOSTILE then all[#all + 1] = { words, args } end end
  local function spoil(value, name, set, depth)
    for _, bad in ipairs(BAD) do if type(bad) ~= type(value) or bad ~= value then put(('%s = %s'):format(name, printed(bad)), set(bad)) end end
    if type(value) ~= 'table' or depth > 2 then return end
    put(('%s without its fields'):format(name), set({}))
    if value[1] ~= nil then put(('the same entry twice in %s'):format(name), set({ value[1], value[1] })) end
    local keys = {}
    for k in pairs(value) do keys[#keys + 1] = k end
    table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
    for _, key in ipairs(keys) do
      spoil(value[key], type(key) == 'number' and ('%s[%d]'):format(name, key) or ('%s.%s'):format(name, key), function(bad)
        local copy = {}
        for k, v in pairs(value) do copy[k] = v end
        copy[key] = bad
        return set(copy)
      end, depth + 1)
    end
  end
  for at = 1, good.n do
    spoil(good[at], way.args[at] or 'argument ' .. at, function(bad)
      local args = table.move(good, 1, good.n, 1, { n = good.n })
      args[at] = bad
      return args
    end, 1)
  end
  return all
end

local SEND = {
  event = function(p, way, args) p:emit(way.name, table.unpack(args, 1, args.n)) end,
  callback = function(p, way, args) p:ask(way.name, table.unpack(args, 1, args.n)) end,
}

local function give(p, way)
  for _, item in ipairs(framework and way.items or {}) do pcall(p.give, p, item, 5) end
end

-- ---- events and callbacks of the server ----------------------------------------------------------------------------------------------

local function once(way, args, spot)
  local p = newcomer('Newcomer', { cash = 1000, bank = 1000 })
  if not p then return nil end
  stand(p, spot)
  give(p, way)
  local before = owns(p)
  pcall(SEND[way.kind], p, way, args)
  sim:advance(600)
  local d = change(before, owns(p))
  read = #w.errors -- the same call was judged a moment ago
  if p:connected() then p:drop('done') end
  return d
end

local function server(way)
  local good, send = values(way.good), SEND[way.kind]
  local guessed = #way.guessed > 0 and way.guessed or nil
  if way.job then pcall(me.setJob, me, way.job, way.grade or 0) end
  stand(me, way.spot)
  give(me, way)
  call(way, 'a player', list(good), guessed, function()
    if way.kind == 'callback' then me:callback(way.name, table.unpack(good, 1, good.n)) else send(me, way, good) end
  end)
  sim:advance(300)
  errors()
  local fair, tried = nil, 0
  for _, bad in ipairs(spoiled(way, good)) do
    local p = not late() and anybody()
    if not p or way.endless then return end
    stand(p, way.spot)
    local before, theirs = owns(p), owns(other)
    call(way, 'a cheater', bad[1], guessed, function() send(p, way, bad[2]) end, 100)
    local d, o = change(before, owns(p)), change(theirs, owns(other))
    if d.nan then note('broke', way.at, ('the %s money of the player is no number any more'):format(d.nan)) stranger = nil
    elseif d.below then note('broke', way.at, ('the %s money of the player falls below zero'):format(d.below)) stranger = nil end
    if o.lost and other ~= p then note('theirs', way.at, 'another player loses money or items') end
    if tried < 4 and not d.nan and (d.money > 0 or d.items > 0) and not d.lost then
      tried = tried + 1
      fair = fair or once(way, good, way.spot) or { money = 0, items = 0, text = '' }
      if d.money > fair.money or d.items > fair.items then
        local again = once(way, bad[2], way.spot)
        if again and not again.lost and (again.money > fair.money or again.items > fair.items) then
          note('money', way.at, ('the player gets %s%s'):format(again.text, fair.text ~= '' and ', the proper call gives ' .. fair.text or ''))
        end
      end
    end
  end
  if framework and not way.closed then
    local p = newcomer('Newcomer', { cash = 1000, bank = 1000 })
    if not p then return end
    stand(p)
    local gains, text = 0, nil
    for _ = 1, 3 do
      local before = owns(p)
      call(way, 'a player far away', list(good), guessed, function() send(p, way, good) end)
      local d = change(before, owns(p))
      if (d.money > 0 or d.items > 0) and not d.lost then gains, text = gains + 1, d.text end
    end
    if gains == 3 then note('free', way.at, ('three calls in a row gave %s each time, and nothing was taken for it'):format(text)) end
    if p:connected() then p:drop('done') end
  end
end

-- ---- what the player sees and types ---------------------------------------------------------------------------------------------------

local function mine(res) return res and targets[res.name] and not res.def.system end

local function loops()
  local n = 0
  for name in pairs(targets) do
    local res = me.realm.byName[name]
    if res then for _, t in ipairs(sim:threads(name, me)) do if t.wake <= w.clock + 1 then n = n + 1 end end end
  end
  return n
end

local function holder() local f = me.realm.nuiFocus return (f[1] or f[2]) and targets[f[3]] and f[3] or nil end

local focus -- the resource whose page has the mouse, and the way that opened it
-- A page that took the mouse is closed by its own callbacks: first those named like it, then the rest.
local function release()
  local name = holder()
  if not name then focus = nil return end
  focus = focus and focus.name == name and focus or { name = name, way = step }
  local names = {}
  for key in pairs(me.realm.nuiCallbacks) do local res, cb = key:match('^(.-)/(.*)$') if res == name then names[#names + 1] = cb end end
  local function early(cb) cb = cb:lower() return cb:find('close') or cb:find('exit') or cb:find('hide') or 99 end
  table.sort(names, function(a, b)
    if early(a) ~= early(b) then return early(a) < early(b) end
    return a < b
  end)
  for _, cb in ipairs(names) do
    local ok = pcall(me.nui, me, cb, {}, name)
    if ok and not holder() then focus = nil break end
  end
  errors()
  if holder() then
    local was = step
    step = focus.way
    -- A callback that wanted a value the forge can only guess is no proof; one that is there for closing is.
    if not drive.closes[name] or #names > 0 and early(names[1]) < 99 then note('focus', me:where(name), 'the page keeps the mouse and the keyboard: none of its callbacks gives them back') end
    forced[name] = drive.closes[name]
    step = was
    me:eval(name, 'SetNuiFocus(false, false)')
    focus = nil
  end
end
function api.Player:where(name) return ('%s@client%d'):format(name, self.id) end

-- Does something as `me` and goes through every entry of the menu that opens.
local function through(way, with, fn)
  local since, before = #me.realm.nuiMessages, loops()
  local entries
  call(way, 'a player', with, way.guessed and #way.guessed > 0 and way.guessed or nil, function() fn() sim:advance(150) entries = pages(me, since) end)
  if not holder() then
    for i = 2, math.min(entries or 0, MENU) do
      if late() then break end
      since = #me.realm.nuiMessages
      call(way, 'a player', ('%s, entry %d of its menu'):format(with, i), nil, function() fn() sim:advance(150) pages(me, since, i) end)
    end
  end
  since = #me.realm.nuiMessages
  if entries == nil then
    call(way, 'a player', with .. ', and Cancel on what opens', nil, function() fn() sim:advance(150) pages(me, since, 1, true) end)
  end
  if holder() then return end
  local two = loops()
  if two > before + 1 then
    call(way, 'a player', with .. ', a third time', nil, function() fn() sim:advance(150) pages(me, since, 1, true) end, 3000)
    if loops() > two then note('loops', way.at, ('each use starts one more loop that runs in every frame and never ends: %d of them after three times'):format(loops() - before)) end
  end
end

local WORDS = { '', 'x', '-1 -1 -1', 'x x x x', '1e999 1e999', '999999999999 999999999999' }
local function typed(way)
  local console = way.side == 'server'
  local good = values(way.good)
  local words = {}
  for i = 1, good.n do words[i] = type(good[i]) == 'table' and '1' or tostring(good[i]) end
  local line = way.name .. (#words > 0 and ' ' .. table.concat(words, ' ') or '')
  if way.job then pcall(me.setJob, me, way.job, way.grade or 0) end
  stand(me, way.spot)
  through(way, '/' .. line, function() me:command(line) end)
  release()
  if console then call(way, 'the console', line, #way.guessed > 0 and way.guessed or nil, function() sim:console(line) end) end
  for _, bad in ipairs(WORDS) do
    if late() then return end
    call(way, 'a player who mistypes', ('/%s %s'):format(way.name, bad), nil, function() me:command(('%s %s'):format(way.name, bad)) pages(me, #me.realm.nuiMessages, 1, true) end, 100)
    if console and not way.closed then
      local p = anybody()
      local before = p and owns(p)
      if p then
        call(way, 'a cheater', ('/%s %s'):format(way.name, bad), nil, function() p:command(('%s %s'):format(way.name, bad)) end, 100)
        local d = change(before, owns(p))
        if d.nan or d.below then note('broke', way.at, 'the money of the player is below zero or no number any more') stranger = nil end
      end
    end
    release()
  end
end

local function page(way)
  local good = values(way.good)
  call(way, 'the page', list(good), #way.guessed > 0 and way.guessed or nil, function() me:nui(way.name, good[1], way.resource) pages(me, #me.realm.nuiMessages) end)
  release()
  call(way, 'the page', '{}', nil, function() me:nui(way.name, {}, way.resource) end)
  release()
end

local function received(way)
  local good = values(way.good)
  through(way, 'from the server with ' .. list(good), function() w:toClient(me.id, way.name, World.packArgs(table.unpack(good, 1, good.n)), 'drive') sim:advance(w.latency) end)
  release()
end

local function item(way)
  if not framework then return end
  if not pcall(me.give, me, way.name, 2) then return false end
  through(way, 'used from the inventory', function() me:use(way.name) end)
  release()
end

local function http(way)
  for _, r in ipairs({ { path = '/' }, { path = '/nothing-here' }, { path = '/', body = '{}' }, { path = '/', body = 'no json' } }) do
    call(way, 'the internet', ('%s %s%s'):format(r.body and 'POST' or 'GET', r.path, r.body and ' ' .. r.body or ''), nil, function() sim:request(way.resource, r) end)
  end
end

-- Sets the state the handler waits for, and takes it away again; one that is set already the other way round, because the same value twice is no change.
local function state(way)
  local good = values(way.good)[1]
  local car = way.bag ~= 'global' and way.bag ~= 'player' and sim:spawn('vehicle', 'sultan', me:coords() + vector3(3.0, 0.0, 0.0)) or nil
  local bags = { global = way.bag == 'global' and 'global', player = (way.bag == 'player' or way.bag == '') and 'player:' .. me.id, entity = car and 'entity:' .. car.net }
  local set, gone = { good, printed(good) }, { nil, 'nil' }
  for _, kind in ipairs({ 'global', 'player', 'entity' }) do
    local bag = bags[kind] and (w.server.bags[bags[kind]] or {})
    for _, value in ipairs(not bag and {} or bag[way.name] ~= nil and { gone, set } or { set, gone }) do
      call(way, 'the server', ('%s on %s'):format(value[2], kind == 'global' and 'GlobalState' or kind == 'player' and 'a player' or 'a vehicle'), value[1] ~= nil and #way.guessed > 0 and way.guessed or nil,
        function() w:setBag(w.server, bags[kind], way.name, msgpack.pack(value[1]), true) end)
    end
  end
  if car then w:removeEntity(car) sim:advance(w.latency) end
  release()
end

local DO = { statebag = state, event = server, callback = server, command = typed, nui = page, item = item, http = http, received = received }

-- ---- places, keys and target options ---------------------------------------------------------------------------------------------------

local function press(way)
  local keys = {}
  for c in pairs(me.realm.asked or {}) do keys[#keys + 1] = c end
  table.sort(keys)
  for i = 1, math.min(#keys, CONTROLS) do
    if late() then return end
    through(way, 'key ' .. (({ [38] = 'E', [47] = 'G', [74] = 'H', [23] = 'F', [177] = 'Backspace', [200] = 'Escape', [191] = 'Enter', [73] = 'X' })[keys[i]] or 'control ' .. keys[i]),
      function() me:press(keys[i]) end)
    release()
  end
end

local function options(way, entity)
  local ok, labels = pcall(me.targets, me, entity)
  for _, label in ipairs(ok and labels or {}) do
    if late() then return end
    count({ kind = 'option', name = label })
    through(way, ('target option "%s"'):format(label), function() me:target(label, entity) end)
    count({ kind = 'option', name = label }, true)
    release()
  end
end

local function visit(spot, name)
  local way = { kind = 'place', name = name, at = nil }
  count(way)
  stand(me, spot)
  me.realm.asked = {}
  call(way, 'a player', 'standing there', nil, function() sim:advance(1600) end)
  press(way)
  options(way)
  count(way, true)
end

local function entities()
  local done, n = {}, 0
  for _, e in ipairs(sim:entities()) do
    local key = tostring(e.modelName or e.model)
    if targets[e.createdBy or ''] and not done[key] and n < 12 and not e.deleted then
      done[key], n = true, n + 1
      visit(('vector3(%f, %f, %f)'):format(e.pos.x, e.pos.y, e.pos.z), ('at the %s %s'):format(e.type, key))
      options({ kind = 'place', name = ('at the %s %s'):format(e.type, key) }, e)
    end
  end
end

local function keys()
  for _, m in ipairs({ table.unpack(me.realm.keymaps) }) do
    if targets[m.resource] and not late() then
      local way = { kind = 'key', name = tostring(m.key) }
      count(way)
      through(way, m.command, function() me:key(tostring(m.key)) end)
      release()
      count(way, true)
    end
  end
end

-- ---- the end: nothing may stay behind ------------------------------------------------------------------------------------------------

local function tidy()
  step = { of = {}, way = 'everything was used once', with = 'afterwards', who = 'a player' }
  stand(me)
  sim:advance(5000)
  errors()
  watch()
  if next(held) then sim:advance(30000) errors() watch() end -- a script may give up by itself
  local now = step
  for _, state in ipairs({ 'frozen', 'invisible', 'in front of a black screen' }) do
    local x = held[state]
    local own = x and (x.step.with == 'standing there' or x.step.with == 'nothing was done yet') -- a character selection, say: it waits for a choice
    if x and not own and not forced[x.by] then step = x.step note('stuck', x.by .. '@client', ('the player is left %s, also after everything was closed'):format(state)) end
  end
  step = now
  local n = 0
  for _ in pairs(targets) do n = n + 1 end
  if n > PER_FRAME then return end
  local names = {}
  for _, res in ipairs(w.server.resources) do if mine(res) then names[#names + 1] = res.name end end
  for _, name in ipairs(names) do
    if late() then out.left[#out.left + 1] = 'restart ' .. name break end
    local entity = {}
    step = { of = {}, way = 'stop ' .. name, with = 'while players are in the game', who = 'the server' }
    local before = {}
    for _, realm in ipairs(w.realms) do before[#before + 1] = realm.byName[name] end
    local ok = pcall(sim.stop, sim, name)
    sim:advance(500)
    errors()
    for _, res in ipairs(before) do for _, e in ipairs(res.leftovers or {}) do entity[('%s %s'):format(e.type, e.model)] = true end end
    local rows = {}
    for k in pairs(entity) do rows[#rows + 1] = k end
    table.sort(rows)
    if #rows > 0 then note('entities', name .. '@server', ('after a stop these stay in the world: %s'):format(table.concat(rows, ', ', 1, math.min(#rows, 6)))) end
    step = { of = {}, way = ('start %s again'):format(name), with = 'while players are in the game', who = 'the server' }
    if ok then pcall(sim.start, sim, name) end
    sim:advance(3000)
    errors()
  end
end

-- ---- the round ------------------------------------------------------------------------------------------------------------------------

for _, way in ipairs(drive.ways) do count(way) end
step = { of = {}, way = 'the first seconds', with = 'nothing was done yet', who = 'nobody' }
errors()
for i, spot in ipairs(drive.spots) do
  if late() then out.left[#out.left + 1] = 'places' break end
  visit(spot, 'place ' .. spot:gsub('vector3', ''))
end
if not late() then entities() end
keys()
for _, order in ipairs({ 'command', 'item', 'nui', 'received', 'statebag', 'event', 'callback', 'http' }) do
  for _, way in ipairs(drive.ways) do
    if way.kind == order then
      if late() then out.left[#out.left + 1] = way.kind .. ' ' .. way.name
      elseif DO[order](way) ~= false then count(way, true)
      else out.left[#out.left + 1] = way.kind .. ' ' .. way.name end
    end
  end
end
tidy()
out.seconds = os.clock() - started
return out
