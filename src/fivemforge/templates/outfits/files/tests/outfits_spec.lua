local JOB = 'forgecompany' -- added below, so the test does not depend on the jobs of a framework
local sim, officer, chief, stranger, low

-- A client with the base game (collection '') and one pack: drawable numbers from 100 on belong to the pack.
local function mockClothes()
    sim:mock('GetPedCollectionNameFromDrawable', function(_, _, drawable) return drawable >= 100 and 'forge_m' or '' end, 'client')
    sim:mock('GetPedCollectionLocalIndexFromDrawable', function(_, _, drawable) return drawable % 100 end, 'client')
    sim:mock('GetPedDrawableGlobalIndexFromCollection', function(_, _, name, index) return name == 'gone_m' and -1 or index end, 'client')
    sim:mock('GetPedPropGlobalIndexFromCollection', function(_, _, _, index) return index end, 'client')
    sim:mock('GetPedDrawableVariation', function(_, slot) return slot == 11 and 103 or 1 end, 'client')
    sim:mock('GetPedTextureVariation', 2, 'client')
    sim:mock('GetPedPropIndex', -1, 'client')
end

---@param id string
---@param grade integer above the lowest one
---@param collection string?
local function outfit(id, grade, collection)
    return {
        id = id,
        label = id,
        grade = grade,
        male = {
            components = { { slot = 11, collection = collection or 'forge_m', index = 7, texture = 2 } },
            props = { { slot = 0, collection = '', index = -1, texture = 0 }, { slot = 1, collection = 'forge_m', index = 4, texture = 1 } },
        },
    }
end

before_each(function()
    sim = Sim.new({
        jobs = { [JOB] = { 'Officer', 'Sergeant', 'Chief' } },
        files = {
            ['{{name}}/config/shared.lua'] = function(text) return text .. ("\nConfig.Lockers[1].job = '%s'"):format(JOB) end,
            ['{{name}}/data/outfits.json'] = function()
                return json.encode({ [JOB] = { outfit('patrol', 0), outfit('winter', 0, 'gone_m'), outfit('chief', 3) } })
            end,
        },
    })
    low = (sim:framework() == 'ox' or sim:framework() == 'own') and 1 or 0 -- where the grades start
    mockClothes()
    sim:mock('GetEntityModel', joaat('mp_m_freemode_01'), 'server') -- the character screens pick one at random
    officer = sim:join('Officer'):login({ first = 'Olga', last = 'Officer', job = JOB, grade = low })
    chief = sim:join('Chief'):login({ first = 'Carl', last = 'Chief', job = JOB, grade = low + 2 })
    stranger = sim:join('Stranger'):login({ first = 'Sam', last = 'Stranger' })
    for _, p in ipairs({ officer, chief, stranger }) do p:setCoords(sim:eval('{{name}}', 'Config.Lockers[1].coords')) end
    sim:advance(1000)
end)

---@param list table?
---@return string[]
local function ids(list)
    local out = {}
    for i, row in ipairs(list or {}) do out[i] = row.id end
    return out
end

local function open(player)
    if sim.world.server.byName.ox_target then player:target('Open the locker') else player:key('E') end
    sim:advance(500)
end

it('offers only what the job and the grade allow', function()
    expect(ids(officer:callback('{{name}}:list', 1))):equals({ 'patrol', 'winter' })
    local list, reason = stranger:callback('{{name}}:list', 1)
    expect(list):is(nil)
    expect(reason):is('wrong_job')

    local look, refused = officer:callback('{{name}}:wear', 1, 'chief')
    expect(look):is(nil)
    expect(refused):is('refused')
end)

it('gives nothing to people who are not at the locker or send nonsense', function()
    for _, index in ipairs({ 0, 2, 1.5, 'x' }) do
        expect((officer:callback('{{name}}:wear', index, 'patrol'))):is(nil)
        sim:advance(1100)
    end
    officer:setCoords(0.0, 0.0, 70.0)
    sim:advance(500)
    local look, reason = officer:callback('{{name}}:wear', 1, 'patrol')
    expect(look):is(nil)
    expect(reason):is('too_far')
end)

it('puts the uniform on by collection and gives the own clothes back', function()
    local clothes, props = sim:watch('SetPedCollectionComponentVariation'), sim:watch('SetPedCollectionPropIndex')
    open(officer)
    officer:choose('patrol')
    sim:advance(500)
    expect(#clothes):is(1)
    expect({ table.unpack(clothes[1].args, 2) }):equals({ 11, 'forge_m', 7, 2, 0 })
    expect({ table.unpack(props[1].args, 2) }):equals({ 1, 'forge_m', 4, 1, true })
    expect(officer:export('{{name}}', 'reapply')):is(true)
    expect(#clothes):is(2)
    officer:trigger('illenium-appearance:client:appearanceApplied', {}, 'reloadSkin')
    expect(#clothes):is(3)

    open(officer)
    officer:choose('Own clothes')
    sim:advance(500)
    expect({ table.unpack(clothes[#clothes].args, 2) }):equals({ 11, 'forge_m', 3, 2, 0 })
    expect(officer:export('{{name}}', 'reapply')):is(false)
end)

it('has nothing for the other gender or another ped when the outfit has no version for it', function()
    sim:mock('GetEntityModel', joaat('mp_f_freemode_01'), 'server')
    expect(officer:callback('{{name}}:list', 1)):equals({})
    sim:mock('GetEntityModel', joaat('s_m_y_cop_01'), 'server')
    local list, reason = officer:callback('{{name}}:list', 1)
    expect(list):is(nil)
    expect(reason):is('wrong_ped')
    expect((officer:callback('{{name}}:wear', 1, 'patrol'))):is(nil)
end)

it('says when the clothing pack of an outfit is missing', function()
    local clothes = sim:watch('SetPedCollectionComponentVariation')
    open(officer)
    officer:choose('winter')
    sim:advance(500)
    expect(#clothes):is(0)
    expect(officer:notices()):count(1)
end)

it('takes the uniform off when the job is lost', function()
    expect(officer:callback('{{name}}:wear', 1, 'patrol')):has({ components = { { slot = 11 } } })
    officer:setJob(JOB, low + 1)
    sim:advance(500)
    expect(#officer:received('{{name}}:undress')):is(0)
    if sim:framework() == 'ox' then
        sim:export('ox_core', 'CallPlayer', officer.id, 'setGroup', JOB, 0) -- a second job would not end the first one there
    else
        officer:setJob('unemployed', 0)
    end
    sim:advance(500)
    expect(#officer:received('{{name}}:undress')):is(1)
end)

it('lets staff save what they wear, and nobody else', function()
    officer:command('saveoutfit forgecompany mine 0 My uniform')
    sim:advance(1000)
    expect(#json.decode(sim:file('{{name}}', 'data/outfits.json'))[JOB]):is(3)

    chief:allow('command.saveoutfit')
    chief:command('saveoutfit forgecompany mine 1 My uniform')
    sim:advance(1000)
    local saved = json.decode(sim:file('{{name}}', 'data/outfits.json'))[JOB][4]
    expect(saved):has({ id = 'mine', grade = 1, label = 'My uniform' })
    expect(saved.male.components[10]):equals({ slot = 11, collection = 'forge_m', index = 3, texture = 2 })
    expect(#saved.male.props):is(5)
end)
