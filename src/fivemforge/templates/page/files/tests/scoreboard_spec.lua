local sim, ann, bob

before_each(function()
--@if framework=standalone
    sim = Sim.new{ convars = { sv_maxclients = '64' } }
--@else
    sim = Sim.new{ convars = { sv_maxclients = '64' }, jobs = { police = { 'Cadet', 'Officer', 'Chief' } } }
--@end
--@if framework=standalone
    ann, bob = sim:join('Ann'), sim:join('Bob')
--@else
    ann = sim:join('Ann'):login{ first = 'Ann', last = 'Archer', job = 'police', grade = 1, duty = true }
    bob = sim:join('Bob'):login{ first = 'Bob', last = 'Baxter' }
--@end
    ann:nui('ready')
    sim:advance(500)
end)

local function board()
    ann:command('+{{ident}}')
    sim:advance(1500)
    return ann:last('{{name}}:board')
end

describe('the board', function()
    it('is there while the key is held, without taking the controls', function()
        local shown = board()
        expect(ann:nuiMessages('open', '{{name}}')):count(1)
        expect(ann:nuiFocus()):is(false)
        expect(shown.slots):is(64)
        expect(shown.players):count(2)
--@if framework=standalone
        expect(shown.players):has({ id = bob.id, name = 'Bob' })
--@else
        expect(shown.players):has({ id = bob.id, name = 'Bob Baxter' })
        expect(shown.tiles.police):is(1)
--@end
        ann:command('-{{ident}}')
        sim:advance(200)
        expect(ann:nuiMessages('close', '{{name}}')):count(1)
        local asked = #ann:sent('{{name}}:look')
        sim:advance(20000)
        expect(#ann:sent('{{name}}:look')):is(asked)
    end)

    it('shows what other scripts set, until the player leaves', function()
        sim:export('{{name}}', 'set', bob.id, 'kills', 12)
        sim:export('{{name}}', 'tile', 'medics', 3)
        sim:export('{{name}}', 'title', 'Round 3')
        local shown = board()
        expect(shown.players):has({ id = bob.id, kills = 12 })
        expect(shown.tiles.medics):is(3)
        expect(shown.title):is('Round 3')
        bob:drop('left')
        sim:advance(6000)
        expect(ann:last('{{name}}:board').players):count(1)
    end)
end)
