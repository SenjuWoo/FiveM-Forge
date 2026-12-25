-- The core of `new framework mycore` together with the genuine ox_inventory and the bridge folder of the template.
local sim, ann

local function core(name, ...) return sim:export('mycore', name, ...) end
local function count(src, item) return sim:export('ox_inventory', 'GetItemCount', src, item) end
local function waiting() return sim:sql("SELECT balance FROM mycore_accounts WHERE character_id = 1 AND kind = 'cash'")[1].balance end

local function enter(name)
    local p = sim:join{ name = name, identifiers = { 'license:' .. name } }
    p:nui('ready', nil, 'mycore')
    sim:advance(2000)
    local list = p:nuiMessages('open')[1].characters
    local id = list[1] and list[1].id
        or p:nui('create', { firstName = name, lastName = 'Lee', birthDate = '1990-05-17', gender = 'female' }, 'mycore').selected
    p:nui('play', id, 'mycore')
    sim:advance(8000)
    return p
end

before_each(function()
    sim = Sim.new{ setup = function(s) s:replicated('inventory:framework', 'mycore') end }
    ann = enter('Ann')
end)

describe('the core with ox_inventory', function()
    it('keeps the cash as an item', function()
        expect(count(ann.id, 'money')):is(500)
        expect(waiting()):is(0)
        expect(core('getMoney', ann.id, 'cash')):is(500)
        expect(core('removeMoney', ann.id, 'cash', 120, 'bread')):is(true)
        expect(count(ann.id, 'money')):is(380)
        expect({ ann:last('mycore:client:money') }):equals({ 'cash', 380, -120, 'bread' })
        expect((select(2, core('removeMoney', ann.id, 'cash', 381, 'car')))):is('insufficient_balance')
        expect(core('transfer', { player = ann.id, account = 'bank' }, { player = ann.id, account = 'cash' }, 1000, 'atm')):is(true)
        expect(count(ann.id, 'money')):is(1380)
    end)

    it('hears about cash that moves in the inventory', function()
        sim:export('ox_inventory', 'RemoveItem', ann.id, 'money', 100)
        sim:advance(100)
        expect({ ann:last('mycore:client:money') }):equals({ 'cash', 400, -100, 'inventory' })
        expect(ann:export('mycore', 'getCharacter').accounts.cash):is(400)
    end)

    it('keeps the inventory over a new login and gives cash that arrived meanwhile', function()
        local charId = core('getCharId', ann.id)
        sim:export('ox_inventory', 'AddItem', ann.id, 'water', 2)
        ann:drop('quit')
        sim:advance(1000)
        expect(core('transfer', nil, { charId = charId, account = 'cash' }, 50, 'gift')):is(true)
        expect(waiting()):is(50)
        ann = enter('Ann')
        expect(count(ann.id, 'water')):is(2)
        expect(count(ann.id, 'money')):is(550)
        expect(waiting()):is(0)
    end)

    it('knows groups, bosses and licences', function()
        local function player() return sim:export('ox_inventory', 'GetInventory', ann.id).player end
        core('setGroup', ann.id, 'police', 3)
        sim:advance(200)
        expect(player().groups):equals({ police = 3 })
        core('setGroup', ann.id, 'police', 0)
        sim:advance(200)
        expect(player().groups):count(0)

        local licence = { name = 'weapon', price = 200 }
        local function buy() return sim:eval('ox_inventory', 'return server.buyLicense(...)', { id = ann.id }, licence) end
        expect(buy()):is(true)
        expect((select(2, buy()))):is('already_have')
        expect(count(ann.id, 'money')):is(300)
    end)

    it('feeds a player who eats', function()
        core('setStatus', ann.id, 'thirst', 40)
        sim:export('ox_inventory', 'AddItem', ann.id, 'water', 1)
        ann:use('water')
        sim:advance(6000)
        expect(count(ann.id, 'water')):is(0)
        expect(core('getStatus', ann.id, 'thirst')):near(60, 0.2)
    end)

    it('survives restarts on both sides', function()
        sim:restart('ox_inventory')
        sim:advance(3000)
        sim:errors('no such resource instance') -- ox_inventory saves while it stops, and oxmysql answers nobody
        expect(count(ann.id, 'money')):is(500)
        expect(core('getMoney', ann.id, 'cash')):is(500)
        sim:restart('mycore')
        sim:advance(3000)
        expect(count(ann.id, 'money')):is(500)
        expect(core('removeMoney', ann.id, 'cash', 10, 'x')):is(true)
        expect(count(ann.id, 'money')):is(490)
    end)

    it('takes the inventory away with the character', function()
        core('logout', ann.id)
        sim:advance(500)
        expect(sim:export('ox_inventory', 'GetInventory', ann.id)):falsy()
        expect(sim:sql('SELECT inventory FROM mycore_characters WHERE id = 1')[1].inventory):matches('money')
    end)
end)
