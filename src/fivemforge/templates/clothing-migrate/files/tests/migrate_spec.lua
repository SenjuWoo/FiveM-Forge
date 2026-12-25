local MALE, FEMALE = 'mp_m_freemode_01', 'mp_f_freemode_01'
local sim, admin

-- Collections of a client: { name, shirts, hats } in the order the game loads them.
local packs

local function mockClothes()
    local function first(name, field)
        local at = 0
        for _, pack in ipairs(packs) do
            if pack.name == name then return at end
            at = at + pack[field]
        end
        return -1
    end
    local function count(name, field)
        for _, pack in ipairs(packs) do
            if pack.name == name then return pack[field] end
        end
        return 0
    end
    sim:mock('GetPedCollectionsCount', function() return #packs end, 'client')
    sim:mock('GetPedCollectionName', function(_, i) return packs[i + 1].name end, 'client')
    sim:mock('GetNumberOfPedCollectionDrawableVariations', function(_, slot, name) return slot == 11 and count(name, 'shirts') or 0 end, 'client')
    sim:mock('GetNumberOfPedCollectionPropDrawableVariations', function(_, slot, name) return slot == 0 and count(name, 'hats') or 0 end, 'client')
    sim:mock('GetPedDrawableGlobalIndexFromCollection', function(_, _, name) return first(name, 'shirts') end, 'client')
    sim:mock('GetPedPropGlobalIndexFromCollection', function(_, _, name) return first(name, 'hats') end, 'client')
end

local function join()
    admin = sim:join('Admin')
    admin:allow('command.{{command}}')
    sim:advance(500)
end

local function learn(when)
    if not admin then join() end
    admin:command('{{command}} learn ' .. when)
    sim:advance(3000)
end

local function console(line)
    if admin then admin:drop('done') end
    admin = nil
    sim:advance(500)
    sim:console('{{command}} ' .. line)
    sim:advance(3000)
end

local function skin(id) return json.decode(sim:sql('SELECT skin FROM playerskins WHERE id = ?', { id })[1].skin) end

before_each(function()
    admin = nil
    packs = { { name = '', shirts = 10, hats = 5 }, { name = 'Male_Heist', shirts = 10, hats = 5 }, { name = 'mypack', shirts = 10, hats = 5 } }
    sim = Sim.new({})
    mockClothes()
    sim:sql('CREATE TABLE playerskins (id INT AUTO_INCREMENT PRIMARY KEY, citizenid VARCHAR(50), model VARCHAR(50), skin TEXT NOT NULL)')
    sim:sql('CREATE TABLE users (identifier VARCHAR(60) PRIMARY KEY, skin LONGTEXT NULL)')
    local function add(model, look)
        sim:sql('INSERT INTO playerskins (model, skin) VALUES (?, ?)', { model, type(look) == 'string' and look or json.encode(look) })
    end
    add(MALE, {
        model = MALE,
        components = { { component_id = 11, drawable = 23, texture = 1 }, { component_id = 4, drawable = 0, texture = 0 } },
        props = { { prop_id = 0, drawable = 12, texture = 0 }, { prop_id = 1, drawable = -1, texture = -1 } },
        hair = { style = 0, color = 3 },
    })
    add(tostring(joaat(FEMALE)), { torso2 = { item = 15, texture = 2 }, hat = { item = -1, texture = 0 }, lipstick = { item = 23, texture = 1 } })
    add('a_f_y_beach_01', { model = 'a_f_y_beach_01', components = { { component_id = 11, drawable = 23, texture = 0 } }, props = {} })
    add(MALE, 'broken')
    -- as illenium-appearance v6 saves it: the reference beside the number already says where it belongs
    add(MALE, {
        model = MALE,
        components = { { component_id = 11, drawable = 99, texture = 0, collection = 'mypack', localIndex = 4, collectionDrawable = 99 } },
    })
    local esx = { sex = 0, torso_1 = 23, torso_2 = 1, helmet_1 = -1, arms = 0, beard_1 = 23 }
    sim:sql('INSERT INTO users VALUES (?, ?)', { 'char1:abc', json.encode(esx) })
end)

it('moves the numbers of every format when a collection comes in between', function()
    learn('before')
    table.insert(packs, 3, { name = 'male_new_dlc', shirts = 7, hats = 0 })
    learn('after')
    console('apply')

    local first = skin(1)
    expect(first.components[1]):equals({
        component_id = 11, drawable = 30, texture = 1, collection = 'mypack', localIndex = 3, collectionDrawable = 30,
    })
    expect(first.props[1]):has({ drawable = 12, collection = 'mypack', localIndex = 2 })
    expect(first.props[2].drawable):is(-1)
    expect(skin(2)):has({ torso2 = { item = 15, texture = 2 }, lipstick = { item = 23 } })
    expect(skin(3).components[1].drawable):is(23)
    expect(skin(5).components[1]):has({ drawable = 31, collection = 'mypack', localIndex = 4 })
    expect(json.decode(sim:sql('SELECT skin FROM users')[1].skin)):has({ torso_1 = 30, torso_2 = 1, helmet_1 = -1, beard_1 = 23 })
end)

it('changes nothing on a preview, and nothing on a second apply', function()
    learn('before')
    packs[2].shirts = 12
    learn('after')
    console('preview')
    expect(skin(1).components[1].drawable):is(23)
    console('apply')
    expect(skin(1).components[1].drawable):is(25)
    console('apply')
    expect(skin(1).components[1].drawable):is(25)
end)

it('puts everything back with undo', function()
    local before = sim:sql('SELECT * FROM playerskins ORDER BY id')
    learn('before')
    packs[2].shirts = 12
    learn('after')
    console('apply')
    local run = sim:sql('SELECT run FROM clothing_migrate_backup LIMIT 1')[1].run

    local source = sim:evalIn(sim.world.server, '{{name}}', 'table.remove(Config.Tables, 1)')
    console('undo ' .. run) -- a table left the config: nothing may be half undone
    expect(skin(1).components[1].drawable):is(25)
    sim:evalIn(sim.world.server, '{{name}}', 'table.insert(Config.Tables, 1, ...)', source)

    console('undo ' .. run)
    expect(sim:sql('SELECT * FROM playerskins ORDER BY id')):equals(before)
    console('apply') -- the numbers learned before count again
    expect(skin(1).components[1].drawable):is(25)
end)

it('follows a merge through remap.json and keeps pieces whose pack is gone', function()
    learn('before')
    packs[3] = { name = 'all_m', shirts = 30, hats = 0 }
    sim:evalIn(sim.world.server, '{{name}}', "Numbers.save('remap', ...)", {
        rows = { { ped = MALE, from = 'mypack', slot = 'jbib', first = 0, count = 10, to = 'all_m', at = 20 } },
    })
    learn('after')
    console('apply')
    expect(skin(1).components[1]):has({ drawable = 43, collection = 'all_m', localIndex = 23 })
    expect(skin(1).props[1].drawable):is(12)
    expect(#sim:log('collection "mypack" is not loaded any more')):above(0)
end)

it('refuses to write while somebody is connected, and strangers altogether', function()
    learn('before')
    packs[2].shirts = 12
    learn('after')
    sim:console('{{command}} apply')
    sim:advance(1000)
    expect(skin(1).components[1].drawable):is(23)

    local stranger = sim:join('Stranger')
    stranger:command('{{command}} learn before')
    sim:advance(1000)
    expect(json.decode(sim:file('{{name}}', 'data/before.json'))[MALE][2].slots.jbib.count):is(10)
end)
