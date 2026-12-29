local sim, ann, bob

local function open()
    ann:command('{{ident}}')
    sim:advance(300)
end

---@param action string
local function last(action)
    local found
    for _, message in ipairs(ann:nuiMessages()) do
        if message.action == action then found = message.data end
    end
    return found
end

before_each(function()
    sim = Sim.new()
    ann, bob = sim:join('Ann'), sim:join('<b>Bob</b>')
    ann:nui('ready')
end)

describe('the page', function()
    it('opens with everybody who is online', function()
        open()
        expect(ann:nuiFocus()):is(true)
        expect(last('open').me):is(ann.id)
        expect(last('players').players):has({ id = bob.id, name = '<b>Bob</b>' })
        expect(last('players').players):count(2)
    end)

    it('gives the focus back when it closes, also by death and by a restart', function()
        open()
        ann:nui('close')
        expect(ann:nuiFocus()):is(false)

        open()
        ann:mock('IsPedDeadOrDying', true)
        sim:advance(100)
        expect(ann:nuiFocus()):is(false)
        ann:mock('IsPedDeadOrDying', false)

        open()
        sim:stop('{{name}}')
        expect(ann:nuiFocus()):is(false)
    end)

    it('waits for the page when a player is faster than it loads', function()
        local late = sim:join('Cem')
        late:command('{{ident}}')
        expect(late:nuiMessages('open')):count(0)
        late:nui('ready')
        expect(late:nuiMessages('open')):count(1)
    end)

    it('remembers the settings of the player', function()
        ann:nui('settings', { scale = 1.2, calm = true, language = 'de' })
        sim:restart('{{name}}')
        sim:advance(500)
        expect(ann:nui('ready').settings):equals({ scale = 1.2, calm = true, language = 'de' })
    end)

    it('costs nothing while it is closed', function()
        open()
        ann:nui('close')
        sim:advance(1000)
        expect(sim:threads('{{name}}', ann)):count(0)
    end)
end)

describe('the server', function()
    it('answers a player who asks too often only a few times', function()
        ann:flood(50, '{{name}}:players')
        sim:advance(500)
        expect(#ann:received('{{name}}:players')):below(6)
        expect(#bob:received('{{name}}:players')):is(0)
    end)
end)
