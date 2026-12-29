local sim, ann, bob
local function bag(player, side) return player:last('{{name}}:bags')[side or 1] end

---How many of a thing are in a bag as it was last shown to this player.
local function count(player, item, side)
    local sum = 0
    for _, entry in ipairs(bag(player, side).items) do
        if entry.name == item then sum = sum + entry.count end
    end
    return sum
end

local function open(player)
    player:command('{{ident}}')
    sim:advance(500)
end

---Asks for a move the way a modified client can.
local function move(player, from, a, to, b, amount)
    player:emit('{{name}}:move', { bag = from, slot = a }, { bag = to, slot = b }, amount)
    sim:advance(500)
end

before_each(function()
    sim = Sim.new{ files = { ['{{name}}/config/inventory.lua'] = function(old)
        return old .. "\nConfig.Start = { { item = 'water', count = 3 }, { item = 'bandage', count = 5 }, { item = 'toolbox', count = 2 }, { item = 'phone', count = 1 } }"
    end } }
    ann, bob = sim:join('Ann'):setCoords(0.0, 0.0, 70.0), sim:join('Bob'):setCoords(1.0, 0.0, 70.0)
    ann:nui('ready')
    bob:nui('ready')
    open(ann)
end)

describe('the bag', function()
    it('shows what the server keeps, and is still there after a restart', function()
        expect(ann:nuiFocus()):is(true)
        expect(count(ann, 'water')):is(3)
        move(ann, 'me', 1, 'me', 10, 2)
        expect(bag(ann).items):has({ slot = 10, name = 'water', count = 2 })

        sim:restart('{{name}}')
        sim:advance(500)
        ann:nui('ready')
        open(ann)
        expect(bag(ann).items):has({ slot = 10, name = 'water', count = 2 })
    end)

    it('uses what comes in stacks up, and only when it can be used', function()
        ann:nui('use', { slot = 2 })
        sim:advance(500)
        expect(count(ann, 'bandage')):is(4)
        expect(ann:last('{{name}}:used')):is('bandage')
        sim:advance(1000)
        ann:nui('use', { slot = 3 })
        sim:advance(500)
        expect(count(ann, 'toolbox')):is(2)
    end)

    it('hands things to somebody close by', function()
        ann:nui('give', { slot = 1, count = 2 })
        sim:advance(500)
        open(bob)
        expect(count(ann, 'water')):is(1)
        expect(count(bob, 'water')):is(5)

        bob:setCoords(50.0, 0.0, 70.0)
        sim:advance(1500)
        ann:emit('{{name}}:give', bob.id, 1, 1)
        sim:advance(500)
        expect(count(ann, 'water')):is(1)
    end)
end)

describe('the ground and boxes', function()
    it('keep what somebody put there for the next one', function()
        move(ann, 'me', 1, 'ground', 4, 3)
        open(bob)
        expect(count(bob, 'water', 2)):is(3)
        move(bob, bag(bob, 2).id, 4, 'me', 9, 3)
        expect(count(bob, 'water')):is(6)
        expect(count(ann, 'water')):is(0)
        expect(ann:last('{{name}}:drops')):count(0)
    end)

    it('refuse what is too heavy', function()
        sim:export('{{name}}', 'add', bob.id, 'planks', 9)
        open(bob)
        move(ann, 'me', 3, 'ground', 1, 1)
        move(bob, bag(bob, 2).id, 1, 'me', 20, 1)
        expect(count(bob, 'toolbox')):is(2)
        expect(bob:last('{{name}}:said')):is('too_heavy')
    end)
end)

describe('a modified client', function()
    it('makes nothing out of nothing', function()
        for _, amount in ipairs({ -1, 0, 4, 1.5, 0 / 0, 1e300, '2', {} }) do
            ann:emit('{{name}}:move', { bag = 'me', slot = 1 }, { bag = 'me', slot = 12 }, amount)
            sim:advance(300)
        end
        for _, slot in ipairs({ 0, 26, -3, 1.5, 0 / 0, 'x' }) do
            ann:emit('{{name}}:move', { bag = 'me', slot = slot }, { bag = 'me', slot = 12 }, 1)
            ann:emit('{{name}}:move', { bag = 'me', slot = 1 }, { bag = 'me', slot = slot }, 1)
            sim:advance(300)
        end
        ann:emit('{{name}}:move', 'me', nil, 1)
        sim:advance(500)
        expect(sim:export('{{name}}', 'count', ann.id, 'water')):is(3)
    end)

    it('reaches no box that is far away', function()
        ann:setCoords(-1605.0, -1077.7, 13.0)
        sim:advance(500)
        move(ann, 'me', 1, 'stash:crate', 1, 3)
        expect(sim:export('{{name}}', 'count', ann.id, 'water')):is(0)

        bob:emit('{{name}}:move', { bag = 'stash:crate', slot = 1 }, { bag = 'me', slot = 20 }, 3)
        sim:advance(500)
        expect(sim:export('{{name}}', 'count', bob.id, 'water')):is(3)
    end)
end)

describe('other scripts', function()
    it('count, add and remove', function()
        expect(sim:export('{{name}}', 'add', ann.id, 'coffee', 7)):is(7)
        expect(sim:export('{{name}}', 'remove', ann.id, 'coffee', 8)):is(false)
        expect(sim:export('{{name}}', 'remove', ann.id, 'coffee', 6)):is(true)
        expect(sim:export('{{name}}', 'count', ann.id, 'coffee')):is(1)
        expect(sim:export('{{name}}', 'add', ann.id, 'no_such_item', 1)):is(0)
    end)
end)
