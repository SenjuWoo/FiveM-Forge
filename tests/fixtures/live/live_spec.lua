-- The server and client half of forge-live, over the same HTTP calls the forge makes. The test puts this file and a token.txt
-- into a copy of the resource.
local TOKEN = ('ab12'):rep(16)

local function world(convars, players)
  return Sim.new { resources = { 'forge-live' }, convars = convars or { sv_maxClients = '8', sv_master1 = '' }, players = players or 0 }
end

local function post(sim, op, args, extra)
  local request = { path = '/' .. op, method = 'POST', headers = { ['X-Forge-Token'] = TOKEN }, body = json.encode(args or { none = true }) }
  for k, v in pairs(extra or {}) do request[k] = v end
  return sim:request('forge-live', request)
end

describe('who may use it', function()
  it('refuses a wrong or missing token', function()
    local sim = world()
    for _, token in ipairs({ '', 'x', ('ab12'):rep(15) .. 'ab13', TOKEN .. '0' }) do
      expect(post(sim, 'lua', { code = '1' }, { headers = { ['X-Forge-Token'] = token } }).status):is(401)
    end
    expect(post(sim, 'lua', { code = '1' }, { headers = {} }).status):is(401)
  end)

  it('refuses every address but this PC, and proxies on it', function()
    local sim = world()
    for _, address in ipairs({ '192.168.1.20:50000', '8.8.8.8:1', '127.0.0.1.evil.example:80', '1127.0.0.1:5', '::2', '' }) do
      expect(post(sim, 'lua', { code = '1' }, { address = address }).status):is(403)
    end
    for _, name in ipairs({ 'X-Forwarded-For', 'x-forwarded-for', 'Forwarded', 'CF-Connecting-IP' }) do
      expect(post(sim, 'lua', { code = '1' }, { headers = { ['X-Forge-Token'] = TOKEN, [name] = '1.2.3.4' } }).status):is(403)
    end
    for _, address in ipairs({ '127.0.0.1:50000', '127.0.0.1', '::1', '[::1]:50000', '::ffff:127.0.0.1:50000' }) do
      expect(post(sim, 'lua', { code = '1' }, { address = address }).status):is(200)
    end
  end)

  it('does nothing on a server that is large, listed or without a token', function()
    for _, convars in ipairs({ { sv_maxClients = '11', sv_master1 = '' }, { sv_maxClients = '8', sv_master1 = 'https://example.com' } }) do
      local sim = world(convars)
      expect(post(sim, 'lua', { code = '1' }).status):is(404)
      expect(#sim:log('does nothing')):is(1)
    end
  end)

  it('stops answering when the server grows while it runs', function()
    local sim = world()
    sim:convar('sv_maxClients', '32')
    expect(post(sim, 'lua', { code = '1' }).status):is(403)
  end)

  it('takes only POST, known operations and JSON objects', function()
    local sim = world()
    expect(sim:request('forge-live', { path = '/status', headers = { ['X-Forge-Token'] = TOKEN } }).status):is(405)
    expect(post(sim, 'nothing').status):is(404)
    expect(post(sim, 'status', nil, { body = 'not json' }).status):is(400)
    expect(post(sim, 'status', nil, { body = '7' }).status):is(400)
  end)
end)

describe('the server', function()
  it('runs expressions, statements and waits', function()
    local sim = world()
    expect(post(sim, 'lua', { code = '1 + 1' }).json.result.values):equals({ 2 })
    expect(post(sim, 'lua', { code = 'local t = GetGameTimer() Wait(500) return GetGameTimer() - t >= 500, { a = vector3(1, 2, 3) }' }).json.result.values)
      :equals({ true, { a = { x = 1.0, y = 2.0, z = 3.0 } } })
    expect(post(sim, 'lua', { code = 'print("hi", 3)' }).json.result.printed):equals({ 'hi 3' })
  end)

  it('returns errors as text', function()
    local sim = world()
    expect(post(sim, 'lua', { code = 'error("boom")' }).json.result.error):has('boom')
    expect(post(sim, 'lua', { code = 'local = 3' }).json.result.error):has('live')
    expect(post(sim, 'lua', { code = '' }).json):has({ ok = false })
  end)

  it('survives values that are no JSON', function()
    local sim = world()
    local r = post(sim, 'lua', { code = 'local t = { f = print, n = 0/0 } t.self = t return t' }).json.result.values[1]
    expect(r.f):is('<function>')
    expect(type(r.n)):is('string')
  end)

  it('lists players and says when there is none', function()
    local sim = world(nil, 2)
    local r = post(sim, 'players').json.result.players
    expect(#r):is(2)
    expect(r[1].license):has('license:')
    expect(post(world(), 'where').json):has({ ok = false, error = 'no player is connected' })
    expect(post(sim, 'where', { player = 99 }).json.error):has('no player 99')
  end)

  it('runs console commands and returns what the console printed', function()
    local sim = world()
    local listener
    sim:mock('RegisterConsoleListener', function(ref) listener = function(...) sim.world:callRef(ref, ...) end end, 'server')
    sim:restart('forge-live')
    sim:after(100, function() listener('script:shop', 'SCRIPT ERROR: @shop/server.lua:3: ') listener('script:shop', 'nope\nnext line\nopen end') end)
    local r = post(sim, 'command', { line = 'refresh', seconds = 1 }).json.result
    expect(r.lines):equals({ '[script:shop] SCRIPT ERROR: @shop/server.lua:3: nope', '[script:shop] next line' })
    local log = post(sim, 'log', { cursor = 1 }).json.result
    expect(log.cursor):is(2)
    expect(log.lines):equals({ '[script:shop] next line' })
  end)
end)

describe('a player\'s game', function()
  it('runs Lua there', function()
    local sim = world(nil, 1)
    expect(post(sim, 'lua', { side = 'client', code = 'IsDuplicityVersion()' }).json.result.values):equals({ false })
  end)

  it('answers only what the server asked, and only from the player that was asked', function()
    local sim = world(nil, 2)
    local other = sim.players[2]
    local id
    sim.players[1]:eval('forge-live', 'RegisterNetEvent("forge-live:ask", function(i) seen = i end)')
    sim:after(5, function() end)
    sim:mock('GetEntityHeading', function() return 0.0 end, 'client')
    sim:after(300, function()
      id = sim.players[1]:eval('forge-live', 'seen')
      other:emit('forge-live:answer', id or 'x', { pos = 'forged' })
    end)
    local r = post(sim, 'lua', { side = 'client', player = sim.players[1].id, code = 'Wait(1000) return "real"' }).json.result
    expect(r.values):equals({ 'real' })
  end)

  it('ignores questions from other scripts on the client', function()
    local sim = world(nil, 1)
    local before = #sim:events('forge-live:answer')
    sim.players[1]:eval('forge-live', 'TriggerEvent("forge-live:ask", "1", "lua", { code = "1" })')
    sim:advance(500)
    expect(#sim:events('forge-live:answer')):is(before)
  end)

  it('gives up on a game that does not answer', function()
    local sim = world(nil, 1)
    sim.players[1]:eval('forge-live', 'pcall = function() Wait(60000) end')
    local r = post(sim, 'where').json
    expect(r.ok):is(false)
    expect(r.error):has('did not answer')
  end)

  it('moves the player', function()
    local sim = world(nil, 1)
    sim:mock('HasCollisionLoadedAroundEntity', true, 'client')
    expect(post(sim, 'tp', { x = 215.5, y = -810.25, z = 30.5 }).json.ok):is(true)
    expect(post(sim, 'tp', { waypoint = true }).json.error):has('no waypoint')
    expect(post(sim, 'tp', {}).json.error):has('no coordinates')
  end)

  it('changes handling and reads it back', function()
    local sim = world(nil, 1)
    local values = {
      ['CHandlingData.fMass'] = 1500.0, ['CHandlingData.nInitialDriveGears'] = 5,
      ['CCarHandlingData.fCamberFront'] = 0.0, ['CSubmarineHandlingData.vTurnRes'] = vector3(1.0, 1.0, 1.0),
    }
    local read = function(_, class, f) return values[class .. '.' .. f] end
    local write = function(_, class, f, x, y, z) values[class .. '.' .. f] = y and vector3(x, y, z) or x end
    sim:mock('GetVehiclePedIsIn', 77, 'client')
    for _, kind in ipairs({ 'Float', 'Int', 'Vector' }) do
      sim:mock('GetVehicleHandling' .. kind, read, 'client')
      sim:mock('SetVehicleHandling' .. kind, kind == 'Int' and function() end or write, 'client')
    end
    local fields = {
      fMass = { class = 'CHandlingData', kind = 'float' }, nInitialDriveGears = { class = 'CHandlingData', kind = 'int' },
      fCamberFront = { class = 'CCarHandlingData', kind = 'float' }, ['CSubmarineHandlingData.vTurnRes'] = { class = 'CSubmarineHandlingData', kind = 'vector' },
    }
    local set = { fMass = 1200, nInitialDriveGears = 6, fCamberFront = -0.1, ['CSubmarineHandlingData.vTurnRes'] = { x = 1, y = 2, z = 3 } }
    local r = post(sim, 'handling', { get = { 'fMass' }, set = set, fields = fields }).json.result
    expect(r.changed.fMass):equals({ was = 1500.0, now = 1200.0, taken = true })
    expect(r.changed.nInitialDriveGears.taken):is(false)
    expect(r.changed.fCamberFront):equals({ was = 0.0, now = -0.1, taken = true })
    expect(r.changed['CSubmarineHandlingData.vTurnRes'].taken):is(true)
    expect(r.fields.fMass):is(1200.0)
  end)

  it('spawns on the server with the type the client found, and clears it again', function()
    local sim = world(nil, 1)
    for _, native in ipairs({ 'IsModelInCdimage', 'IsModelValid', 'HasModelLoaded', 'IsModelAVehicle' }) do sim:mock(native, true, 'client') end
    sim:mock('GetVehicleType', 'bike', 'client')
    local made = sim:watch('CreateVehicleServerSetter')
    local r = post(sim, 'spawn', { model = 'bati', x = 10, y = 20, z = 30 }).json
    expect(r.ok, r.error):is(true)
    expect(#made):is(1)
    expect(post(sim, 'entities', { kind = 'vehicle', script = false }).json.result.count.vehicle):is(1)
    expect(post(sim, 'entity', { net = r.result.net }).json.result.kind):is('vehicle')
    expect(post(sim, 'clear').json.result.deleted):is(1)
    expect(post(sim, 'entity', { net = r.result.net }).json.ok):is(false)
  end)

  it('hands a picture from the page to the caller, slowly enough for the server', function()
    local sim = world(nil, 1)
    local p = sim.players[1]
    local image = 'data:image/jpeg;base64,' .. ('A'):rep(300000)
    local function page(answer)
      sim:after(400, function()
        local all = p:nuiMessages()
        answer.id = all[#all].shot
        p:nui('shot', answer)
      end)
    end
    page({ image = image, width = 1600, height = 900 })
    local r = post(sim, 'shot', { width = 1600 }).json
    expect(r.ok, r.error):is(true)
    expect(r.result.image):is(image)
    expect(r.result.height):is(900)
    expect(#sim:log('latent event')):is(0)

    page({ error = 'no view of the game' })
    expect(post(sim, 'shot').json.error):is('no view of the game')
    page({ image = ('A'):rep(9000000), width = 1, height = 1 })
    expect(post(sim, 'shot').json.error):has('too much to send')
    expect(post(sim, 'shot').json.error):has('did not take the picture')
  end)

  it('raycasts look, shoots with scripted camera, and saves/clears pins', function()
    local sim = world(nil, 1)
    local p = sim.players[1]
    local camCreated, camDestroyed = 0, 0
    sim:mock('GetGameplayCamCoord', vector3(10.0, 20.0, 30.0), 'client')
    sim:mock('GetGameplayCamRot', vector3(0.0, 0.0, 0.0), 'client')
    sim:mock('StartExpensiveSynchronousShapeTestLosProbe', 7, 'client')
    sim:mock('GetShapeTestResult', function() return 2, 1, vector3(10.0, 25.0, 30.0), vector3(0.0, -1.0, 0.0), 0 end, 'client')
    sim:mock('GetInteriorAtCoords', 0, 'client')
    sim:mock('GetRoomKeyFromEntity', 0, 'client')
    sim:mock('GetNameOfZone', 'DOWNT', 'client')
    sim:mock('GetStreetNameAtCoord', 0, 'client')
    sim:mock('GetStreetNameFromHashKey', 'Test St', 'client')
    sim:mock('CreateCam', function() camCreated = camCreated + 1 return 42 end, 'client')
    sim:mock('SetCamCoord', true, 'client')
    sim:mock('PointCamAtCoord', true, 'client')
    sim:mock('SetCamFov', true, 'client')
    sim:mock('RenderScriptCams', true, 'client')
    sim:mock('DestroyCam', function() camDestroyed = camDestroyed + 1 end, 'client')

    local lk = post(sim, 'look').json
    expect(lk.ok, lk.error):is(true)
    expect(lk.result.hit):is(true)
    expect(lk.result.pos.y):is(25.0)
    expect(lk.result.zone):is('DOWNT')

    sim:after(700, function()
      local all = p:nuiMessages()
      p:nui('shot', { id = all[#all].shot, image = 'data:image/jpeg;base64,AAAA', width = 640, height = 360 })
    end)
    local sc = post(sim, 'shot', { at = { 0, 0, 5 }, look = { 10, 20, 30 }, width = 640 }).json
    expect(sc.ok, sc.error):is(true)
    expect(camCreated):is(1)
    expect(camDestroyed):is(1)

    sim:after(200, function()
      local all = p:nuiMessages()
      p:nui('shot', { id = all[#all].shot, image = 'data:image/jpeg;base64,BBBB', width = 640, height = 360 })
    end)
    p:command('pin move door left')
    sim:advance(600)
    p:command('pin later')
    sim:advance(13000)
    local ps = post(sim, 'pins').json
    expect(ps.ok, ps.error):is(true)
    expect(#ps.result.pins):is(2)
    expect(ps.result.pins[1].note):is('move door left')
    expect(post(sim, 'pins', { drop = { ps.result.pins[1].id } }).json.result.left):is(1)
    expect(post(sim, 'pins').json.result.pins[1].note):is('later')
  end)

  it('closes the game after the answer has left', function()
    local sim = world(nil, 1)
    local quits = 0
    sim:mock('QuitGame', function() quits = quits + 1 end, 'client')
    expect(post(sim, 'quit').json.ok):is(true)
    sim:advance(1000)
    expect(quits):is(1)
  end)

  it('puts the player into a ped and gives the old one back', function()
    local sim = world(nil, 1)
    local function model() return post(sim, 'lua', { code = 'GetEntityModel(GetPlayerPed(GetPlayers()[1]))' }).json.result.values[1] end
    local before = model()
    for _, name in ipairs({ 's_m_y_cop_01', 'a_m_y_hipster_01' }) do
      local d = post(sim, 'ped', { model = name, wear = true }).json
      expect(d.ok, d.error):is(true)
      expect(d.result.worn):is(true)
      expect(model()):is(joaat(name))
    end
    expect(post(sim, 'ped', { clear = true }).json.result.player_model_back):is(true)
    expect(model()):is(before)
    expect(post(sim, 'ped', { clear = true }).json.result.player_model_back):is(false)
  end)

  it('attaches a prop and places a ped, and says what did not work', function()
    local sim = world(nil, 1)
    sim:mock('IsModelInCdimage', true, 'client')
    sim:mock('IsModelAPed', true, 'client')
    sim:mock('HasModelLoaded', true, 'client')
    local attached = 0
    sim:mock('AttachEntityToEntity', function() attached = attached + 1 end, 'client')
    local at = post(sim, 'attach', { model = 'prop_ld_flow_bottle', bone = 28422, pos = { 0.1, 0, 0 } }).json
    expect(at.ok, at.error):is(true)
    expect(attached):is(1)
    expect(post(sim, 'attach', { clear = true }).json.result.cleared):is(true)

    local ped = post(sim, 'ped', { model = 's_m_y_cop_01', scenario = 'WORLD_HUMAN_COP_IDLES', dict = '', anim = '' }).json
    expect(ped.ok, ped.error):is(true)
    expect(ped.result.scenario):is('WORLD_HUMAN_COP_IDLES')
    sim:mock('DoesAnimDictExist', false, 'client')
    sim:mock('HasAnimDictLoaded', false, 'client')
    expect(post(sim, 'ped', { model = 's_m_y_cop_01', scenario = '', dict = 'no_dict', anim = 'x' }).json.error):has('no_dict')
  end)
end)
