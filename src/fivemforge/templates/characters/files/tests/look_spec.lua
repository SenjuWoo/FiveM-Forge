-- The appearance resource is a stand-in: it takes the calls that the real one documents and remembers them.
local NAME <const> = '{{name}}'
local ANN <const> = { firstName = 'Ann', lastName = 'Lee', birthDate = '1990-05-17', gender = 'female', nationality = 'Irish' }
--@if framework=qbcore
local EDITOR <const> = 'qb-clothing'
--@else
local EDITOR <const> = 'illenium-appearance'
--@end

local STAND_IN <const> = [[
worn, opened = {}, 0

function open()
    opened = opened + 1
    RenderScriptCams(false, false, 0, true, true)
end

--@if framework=standalone
exports('startPlayerCustomization', function(cb, config)
    options, finish = config, cb
    open()
end)
--@else
RegisterNetEvent('qb-clothes:client:CreateFirstCharacter', open)
--@end
--@if framework=qbcore
RegisterNetEvent('qb-clothing:client:loadPlayerClothing', function(look) worn[#worn + 1] = look end)
--@else
exports('setPedAppearance', function(_, look) worn[#worn + 1] = look end)
--@end
]]

local sim, p

local function join(name)
    local player = sim:join({ name = name or 'Ann', identifiers = { ('license:%040x'):format(1), ('license2:%040x'):format(1) } })
    player:nui('ready')
    sim:advance(6000)
    return player
end

local function view(player)
    local messages = player:nuiMessages('open')
    return messages[#messages].data
end

local function press(name, data)
    local answer = p:nui(name, data)
    sim:advance(8000)
--@if framework=qbox
    if name == 'create' then sim:errors('qbx_idcard') end -- a starter item of the core that is not in this test
--@end
    return answer.error
end

local function editor(code, ...) return p:eval(EDITOR, code, ...) end

before_each(function()
    sim = Sim.new({
        settle = 1500,
        stubs = { [EDITOR] = { client = STAND_IN } },
--@if framework=qbox
        files = {
            ['qbx_core/config/client.lua'] = function(text) return (text:gsub('useExternalCharacters = false', 'useExternalCharacters = true')) end,
        },
--@end
    })
    p = join()
end)
--@if framework=standalone

describe('the look of a new character', function()
    before_each(function() press('create', ANN) end)

    it('comes from the editor and is there next time', function()
        expect(editor('opened')):is(1)
        expect(editor('options.enableExit')):is(false)
        expect(p:eval(NAME, 'IsScreenFadedOut()')):falsy()
        editor('finish(...)', { hair = { style = 3 }, eyeColor = 2, model = 'a_c_cow' })
        sim:advance(2000)
        expect(view(p).view):is('place')
        press('place', { key = 'square' })

        p:drop('Exiting')
        sim:advance(1000)
        p = join()
        press('play', { id = view(p).characters[1].id })
        expect(editor('opened')):is(0)
        expect(editor('worn[#worn]')):equals({ hair = { style = 3 }, eyeColor = 2 })
        expect(view(p).view):is('place')
    end)

    it('is asked again when the player left before it was done', function()
        p:drop('Exiting')
        sim:advance(1000)
        p = join()
        press('play', { id = view(p).characters[1].id })
        expect(editor('opened')):is(1)
    end)

    it('does not hold the player when the editor stops', function()
        sim:stop(EDITOR)
        sim:advance(2000)
        expect(view(p).view):is('place')
        expect(press('place', { key = 'square' })):is(nil)
        expect((p:nuiFocus())):is(false)
    end)

    it('is taken once, with a limit, and never in the world', function()
        local function saved() return sim:sql('SELECT look FROM {{ident}}_people')[1].look end
        for _, bad in ipairs({ 'text', 5, { tattoos = ('x'):rep(70000) } }) do
            p:emit(NAME .. ':dress', bad)
            sim:advance(500)
            expect(saved()):is(nil)
        end
        p:emit(NAME .. ':dress', { eyeColor = 1 })
        p:emit(NAME .. ':dress', { eyeColor = 2 })
        sim:advance(500)
        expect(saved()):is('{"eyeColor":1}')
        editor('finish(...)', { eyeColor = 3 })
        sim:advance(2000)
        press('place', { key = 'square' })
        p:emit(NAME .. ':dress', { eyeColor = 4 })
        sim:advance(500)
        expect(saved()):is('{"eyeColor":1}')
    end)
end)

it('does not play or delete a character twice, on a second client', function()
    press('create', ANN)
    local other = join('Second')
    local id = view(other).characters[1].id
    for _, name in ipairs({ 'play', 'delete' }) do
        expect(other:nui(name, { id = id }).error):is('error_in_use')
        sim:advance(1000)
    end
    expect(p:connected()):is(true)
end)
--@else

it('opens the editor for a new character, in the world', function()
    press('create', ANN)
    expect(editor('opened')):is(0)
    press('place', { key = 'square' })
    expect(editor('opened')):is(1)
    expect(p:eval(NAME, 'Scene.isOpen()')):is(false)
end)

it('shows a character with the look that the appearance resource saved', function()
    press('create', ANN)
    press('place', { key = 'square' })
    local id = sim:sql('SELECT citizenid FROM players')[1].citizenid
    sim:sql('INSERT INTO playerskins (citizenid, model, skin, active) VALUES (?, ?, ?, 1)', { id, tostring(`mp_f_freemode_01`), '{"hair":7}' })
    p:drop('Exiting')
    sim:advance(3000)

    p = join()
    expect(editor('worn[#worn]')):equals({ hair = 7 })
    press('play', { id = id })
    press('place', { key = 'last' })
    expect(editor('opened')):is(0)
end)
--@end
