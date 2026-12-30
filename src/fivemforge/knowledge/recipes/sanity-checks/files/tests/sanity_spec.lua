describe('checks of what can be true', function()
    local FILE <const> = '{{name}}/server/sanity.lua'
    local sim, p

    local function world(change)
        sim = Sim.new({ files = change and { [FILE] = change } })
        p = sim:join('Ann'):login()
        sim:trigger('{{name}}:exempt', p.id, 'teleport', true, 2000)
        p:setCoords(0.0, 0.0, 70.0)
        sim:advance(4100)
        sim:restart('{{name}}') -- what the framework announced is forgotten
        sim:eval('{{name}}', [[
            Suspects = {}
            AddEventHandler('{{name}}:suspect', function(src, what, detail) Suspects[#Suspects + 1] = what end)
        ]])
        sim:advance(4100)
    end
    local function suspects() return sim:eval('{{name}}', 'return Suspects') end
    local function exempt(what, ms) sim:trigger('{{name}}:exempt', p.id, what, true, ms) end

    before_each(function() world() end)

    it('leave an honest player alone', function()
        for i = 1, 20 do
            p:setCoords(i * 14.0, 0.0, 70.0) -- a sprint
            sim:advance(2000)
        end
        expect(suspects()):equals({})
        expect(sim:log('suspect')):count(0)
    end)

    it('know that joining and loading a character moves a player', function()
        local new = sim:join('New')
        sim:advance(2000)
        new:setCoords(-3000.0, 0.0, 70.0)
        sim:advance(2000)
        new:drop()
        for i, event in ipairs({ 'esx:playerLoaded', 'QBCore:Server:PlayerLoaded', 'ox:playerLoaded' }) do
            if event:match('^%a+') ~= sim:framework() then -- the framework itself wants to know more about a player than his number
                sim:trigger(event, i == 2 and { PlayerData = { source = p.id } } or p.id)
                p:setCoords(i % 2 * 3000.0, 0.0, 70.0)
                sim:advance(2000)
            end
        end
        expect(suspects()):equals({})
        sim:advance(120000)
        p:setCoords(-3000.0, 0.0, 70.0)
        sim:advance(2000)
        expect(suspects()):equals({ 'teleport' })
    end)

    it('report a jump across the map, once a minute', function()
        for i = 1, 5 do
            p:setCoords(i % 2 * 3000.0, 0.0, 70.0)
            sim:advance(2000)
        end
        expect(suspects()):equals({ 'teleport' })
        expect(sim:log('3000 metres')[1]):has('Ann')
        sim:advance(60000)
        p:setCoords(-3000.0, 0.0, 70.0)
        sim:advance(2000)
        expect(suspects()):count(2)
    end)

    it('accept what was announced, a death and another world', function()
        exempt('teleport', 1000)
        p:setCoords(3000.0, 0.0, 70.0)
        sim:advance(6000)
        p:entity().health = 0
        sim:advance(2000)
        p:setCoords(0.0, 0.0, 70.0)
        p:entity().health = 200
        sim:advance(6000)
        sim:eval('{{name}}', 'SetPlayerRoutingBucket(..., 5)', p.id)
        p:setCoords(3000.0, 0.0, 70.0)
        sim:advance(6000)
        expect(suspects()):equals({})
        exempt('health', 1000)
        p:setCoords(0.0, 0.0, 70.0)
        sim:advance(6000)
        expect(suspects()):equals({ 'teleport' })
    end)

    it('report fast running only when it lasts', function()
        for i = 1, 2 do p:setCoords(i * 80.0, 0.0, 70.0) sim:advance(2000) end
        sim:advance(4000)
        expect(suspects()):equals({})
        for i = 3, 7 do p:setCoords(i * 80.0, 0.0, 70.0) sim:advance(2000) end
        expect(suspects()):equals({ 'speed' })
    end)

    it('see health, armour, god mode and forbidden weapons', function()
        p:entity().health = 5000
        sim:advance(6000)
        p:entity().health, p:entity().weapon = 200, `WEAPON_MINIGUN`
        sim:advance(6000)
        p:entity().weapon, p:entity().invincible = `WEAPON_PISTOL`, true
        sim:advance(12000)
        expect(suspects()):equals({ 'health', 'weapon', 'godmode' })
    end)

    it('remove nobody until a number is set', function()
        p:entity().weapon = `WEAPON_MINIGUN`
        sim:advance(600000)
        expect(p:connected()):is(true)
        world(function(text) return (text:gsub('KICK_AFTER <const> = 0', 'KICK_AFTER <const> = 2')) end)
        p:entity().weapon = `WEAPON_MINIGUN`
        sim:advance(30000)
        expect(p:connected()):is(true)
        sim:advance(60000)
        expect(p:connected()):is(false)
    end)

    it('cannot be switched off or fed by a client', function()
        p:emit('{{name}}:exempt', p.id, 'teleport', true, 30000)
        p:emit('{{name}}:suspect', p.id, 'teleport', 'made up')
        p:setCoords(3000.0, 0.0, 70.0)
        sim:advance(2000)
        expect(suspects()):equals({ 'teleport' })
        expect(sim:errors('not safe for net')):count(2)
    end)
end)
