local sim, ann

local ONE = "\nConfig.Place = true Config.Signs = { wall = { coords = vector4(0.0, 0.0, 30.0, 0.0), width = 2.0, height = 1.0, title = 'Open', note = 'Knock' } }"

before_each(function()
    sim = Sim.new{ files = { ['{{name}}/config/sign.lua'] = function(old) return old .. ONE end } }
    ann = sim:join('Ann')
    ann:mock('GetFinalRenderedCamCoord', vector3(0.0, 5.0, 30.0)) -- the sign faces north, and there she stands
end)

---Walks to the sign; answers what its page gets.
---@return table
local function read()
    ann:setCoords(0.0, 5.0, 29.0)
    sim:advance(1200)
    return ann:nui('sign', { id = 'wall' })
end

local function leave()
    ann:setCoords(500.0, 0.0, 29.0)
    sim:advance(1200)
end

describe('a sign', function()
    it('is there while somebody is near', function()
        leave()
        local made, gone = sim:watch('CreateDui'), sim:watch('DestroyDui')
        expect(read()):has({ title = 'Open', width = 2.0 })
        expect(made):count(1)
        leave()
        expect(gone):count(1)
    end)

    it('is read from the front and plain from behind', function()
        read()
        local front, back = sim:watch('DrawTexturedPoly'), sim:watch('DrawPoly')
        sim:advance(200)
        expect(#front):above(0)
        expect(back):count(0)

        ann:mock('GetFinalRenderedCamCoord', vector3(0.0, -5.0, 30.0))
        sim:advance(200)
        local before = #front
        sim:advance(200)
        expect(#back):above(0)
        expect(front):count(before)
    end)

    it('is changed by a script, for who stands there and who comes later', function()
        read()
        local told = sim:watch('SendDuiMessage')
        expect(sim:export('{{name}}', 'set', 'wall', { title = 'Closed', note = false, rows = { { 'Back at', '9:00', 'warn' } } })):is(true)
        expect(sim:export('{{name}}', 'set', 'nowhere', { title = 'x' })):is(false)
        sim:advance(300)
        expect(#told):above(0)
        expect(read()):has({ title = 'Closed', note = false, width = 2.0 })

        sim:restart('{{name}}')
        sim:advance(500)
        expect(read()):has({ title = 'Closed' })
        sim:export('{{name}}', 'reset', 'wall')
        sim:advance(300)
        expect(read()):has({ title = 'Open', note = 'Knock' })
    end)

    it('is changed by an admin and by nobody else', function()
        ann:command('{{ident}}', 'wall', 'title', 'Free', 'beer')
        expect(read().title):is('Open')
        ann:allow('command.{{ident}}')
        ann:command('{{ident}}', 'wall', 'title', 'Free', 'beer')
        expect(read().title):is('Free beer')
        ann:command('{{ident}}', 'wall', 'title', ('x'):rep(200))
        expect(#read().title):is(40)
    end)

    it('is hung where a player looks', function()
        local made = sim:watch('CreateDui')
        ann:mock('GetFinalRenderedCamRot', vector3(0.0, 0.0, 180.0))
        ann:mock('GetShapeTestResult', function() return 2, 1, vector3(300.0, -3.0, 31.0), vector3(0.0, 1.0, 0.0), 0 end)
        ann:command('{{ident}}_here', 'wall')
        ann:setCoords(300.0, 0.0, 30.0)
        sim:advance(1200)
        expect(made):count(1)
    end)
end)
