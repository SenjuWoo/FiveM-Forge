local sim, ann, bob

---@param player table
---@param what string
---@param data table?
local function ask(player, what, data)
    player:emit('{{name}}:ask', 1, what, data)
    sim:advance(400)
    local _, answer = player:last('{{name}}:answer')
    return answer
end

before_each(function()
    sim = Sim.new()
    ann, bob = sim:join('Ann'), sim:join('Bob')
    for _, player in ipairs({ ann, bob }) do
--@if framework!=standalone
        player:login():setMoney('bank', 1000)
--@end
        player:nui('ready')
    end
    sim:advance(500)
end)


---@param player table
---@param name string
---@return integer number of the profile
local function join(player, name)
    return ask(player, 'profile', { name = name, age = 28, about = 'Drives too fast.', interests = { 'cars', 'cars', 'nothing', 'pets' }, look = { skin = 2, hair = 99 } }).me.number
end

---Both like each other.
---@return integer ann_
---@return integer bob_
local function pair()
    local a, b = join(ann, 'Ann'), join(bob, 'Bob')
    ask(ann, 'choose', { number = b, like = true })
    ask(bob, 'choose', { number = a, like = true })
    return a, b
end

describe('a profile', function()
    it('is checked and cleaned', function()
        expect(ask(ann, 'start').me):is(nil)
        for _, age in ipairs({ 17, 91, 20.5, '25', 0 / 0 }) do expect(ask(ann, 'profile', { name = 'Ann', age = age, about = '' }).problem):is('bad_age') end
        expect(ask(ann, 'profile', { name = '', age = 25, about = '' }).problem):is('bad_profile')
        join(ann, 'Ann')
        local me = ask(ann, 'start').me
        expect(me.interests):equals({ 'cars', 'pets' })
        expect(me.look):has({ skin = 2, hair = 0 })
    end)

    it('is not shown while it is hidden', function()
        join(ann, 'Ann')
        ask(bob, 'profile', { name = 'Bob', age = 30, about = '', hidden = true })
        expect(ask(ann, 'start').deck):count(0)
    end)
end)

describe('two players', function()
    it('match when both say yes, and only then learn of it', function()
        local a, b = join(ann, 'Ann'), join(bob, 'Bob')
        expect(ask(ann, 'choose', { number = b, like = true }).match):is(nil)
        expect(bob:last('{{name}}:push')):is(nil)
        expect(ask(bob, 'choose', { number = a, like = true }).match):is(true)
        expect((ann:last('{{name}}:push'))):is('match')
        expect(ask(ann, 'start').matches):count(1)
        expect(ask(ann, 'choose', { number = b, like = true }).problem):is('not_now')
    end)

    it('can write once they match', function()
        local a, b = join(ann, 'Ann'), join(bob, 'Bob')
        expect(ask(ann, 'write', { number = b, text = 'Hi' }).problem):is('not_sent')
        ask(ann, 'choose', { number = b, like = true })
        ask(bob, 'choose', { number = a, like = true })
        expect(ask(ann, 'write', { number = b, text = 'Hi' })):has({ ok = true })
        local action, data = bob:last('{{name}}:push')
        expect(action):is('message')
        expect(data.message.text):is('Hi')
        expect(ask(bob, 'read', { number = a }).messages[1]):has({ text = 'Hi' })
    end)

    it('part for good', function()
        local a, b = pair()
        expect(ask(ann, 'part', { number = b }).matches):count(0)
        expect((bob:last('{{name}}:push'))):is('parted')
        expect(ask(bob, 'read', { number = a }).problem):is('not_now')
        expect(ask(bob, 'again').deck):count(0)
    end)

    it('see who was passed over once more, when they ask for it', function()
        join(ann, 'Ann')
        local b = join(bob, 'Bob')
        ask(ann, 'choose', { number = b, like = false })
        expect(ask(ann, 'start').deck):count(0)
        expect(ask(ann, 'again').deck):count(1)
    end)
end)

describe('a modified client', function()
    it('asks for nothing that does not exist', function()
        for _, what in ipairs({ 'id', 'load', 5, {} }) do ann:emit('{{name}}:ask', 1, what, {}) end
        ann:emit('{{name}}:ask', 'x', 'start')
        sim:advance(300)
        expect(ann:last('{{name}}:answer')):is(nil)
    end)
end)
