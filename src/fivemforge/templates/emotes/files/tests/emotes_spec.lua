local RESOURCE = '{{name}}'
local STATE = '{{ident}}'
local PLACE = vector3(200.0, 200.0, 30.0)
local sim, ann, ben

---The animation a player's character plays: dictionary and clip, or the scenario.
local function doing(player)
    local ped = player:entity()
    if ped.anim then return ped.anim.dict .. ' ' .. ped.anim.name end
    return ped.scenario
end

local function emote(id)
    return sim:eval(RESOURCE, 'for _, e in ipairs(Config.Emotes) do if e.id == ... then return e end end', id)
end

---The objects one client sees: props exist on every client for itself.
local function objects(player) return player:eval(RESOURCE, "return #GetGamePool('CObject')") end

local function play(player, line)
    player:command(line)
    sim:advance(1500)
end

before_each(function()
    sim = Sim.new()
    ann, ben = sim:join('Ann'):login(), sim:join('Ben'):login()
    ann:setCoords(PLACE)
    ben:setCoords(PLACE + vector3(1.5, 0.0, 0.0))
    sim:advance(1000)
end)

describe('an emote', function()
    it('plays by name and ends with the command, the key and a vehicle', function()
        local lean = emote('lean')
        for _, stop in ipairs({ 'e', '{{ident}}_stop' }) do
            play(ann, 'e lean')
            expect(doing(ann)):is(lean.dict .. ' ' .. lean.clip)
            play(ann, stop)
            expect(doing(ann)):is(nil)
        end

        play(ann, 'e lean')
        ann:enter(sim:spawn('vehicle', 'sultan', PLACE), -1)
        sim:advance(1000)
        expect(ann:export(RESOURCE, 'current')):is(nil)
        play(ann, 'e lean')
        expect(doing(ann)):is(nil)
        expect(#ann:notifications()):is(1)
    end)

    it('says so when the name is wrong', function()
        play(ann, 'e nonsense')
        expect(ann:notifications()[1]):has('nonsense')
        expect(doing(ann)):is(nil)
    end)

    it('can be a scenario', function()
        play(ann, 'e tools')
        expect(doing(ann)):is('WORLD_HUMAN_HAMMERING')
        play(ann, 'e')
        expect(doing(ann)):is(nil)
    end)

    it('gives way to another script and to a block', function()
        play(ann, 'e lean')
        ann:entity().anim = nil
        sim:advance(1000)
        expect(ann:export(RESOURCE, 'current')):is(nil)

        play(ann, 'e lean')
        ann:export(RESOURCE, 'block', true)
        expect(ann:export(RESOURCE, 'play', 'lean')):is(false)
        expect(doing(ann)):is(nil)
        ann:export(RESOURCE, 'block', false)
        expect(ann:export(RESOURCE, 'play', 'lean')):is(true)
    end)
end)

describe('a prop', function()
    it('is in the hand on every screen, changes with the emote and goes with it', function()
        play(ann, 'e coffee')
        expect(objects(ann)):is(1)
        expect(objects(ben)):is(1)
        play(ann, 'e burger')
        expect(objects(ben)):is(1)
        expect(ann:state(STATE)):is('burger')
        play(ann, 'e')
        expect(objects(ann)):is(0)
        expect(objects(ben)):is(0)
    end)

    it('leaves with its player and with the resource', function()
        play(ann, 'e coffee')
        play(ben, 'e coffee')
        ann:drop()
        sim:advance(1000)
        expect(objects(ben)):is(1)
        sim:stop(RESOURCE)
        sim:advance(1000)
        expect(ben:state(STATE)):is(nil)
        expect(doing(ben)):is(nil)
    end)

    it('is only taken from the list', function()
        ann:emit('{{name}}:prop', 'prop_money_bag_01')
        ann:emit('{{name}}:prop', { 'coffee' })
        ann:emit('{{name}}:prop', 'lean')
        sim:advance(1000)
        expect(ann:state(STATE)):is(nil)
        for _ = 1, 30 do ann:emit('{{name}}:prop', 'coffee') end
        sim:advance(1000)
        expect(ann:state(STATE)):is('coffee')
    end)
end)

describe('an emote for two', function()
    it('starts for both when the other one agrees', function()
        play(ann, 'e handshake')
        expect(doing(ann)):is(nil)
--@if names=account
        expect(ben:texts('help')[1]):has('Ann')
--@else
        expect(ben:texts('help')[1]).never:has('Ann') -- the name of the account
--@end

        ben:key('Y')
        sim:advance(1500)
        local shake = emote('handshake')
        expect(doing(ann)):is(shake.dict .. ' ' .. shake.clip)
        expect(doing(ben)):is(shake.partner.dict .. ' ' .. shake.partner.clip)
        expect(#(ann:coords() - PLACE)):is(0.0)
        expect(#(ben:coords() - PLACE)):near(shake.partner.front, 0.05)
        expect(math.abs(ben:entity().heading - ann:entity().heading)):near(180.0, 0.1)
    end)

    it('does not start without an answer, after the time, or from far away', function()
        ben:emit('{{name}}:yes')
        play(ann, 'e hug')
        sim:advance(sim:eval(RESOURCE, 'Config.AskSeconds') * 1000)
        ben:key('Y')
        ben:emit('{{name}}:yes')
        sim:advance(1500)
        expect(doing(ann)):is(nil)

        play(ann, 'e hug')
        ben:setCoords(PLACE + vector3(50.0, 0.0, 0.0))
        ben:key('Y')
        sim:advance(1500)
        expect(doing(ann)):is(nil)

        play(ann, 'e hug')
        expect(ann:notifications()[3]):has('close')
        expect(#ben:received('{{name}}:asked')):is(2)
    end)

    it('cannot be used to flood somebody with questions', function()
        for _ = 1, 40 do ann:emit('{{name}}:ask', 'hug') end
        ann:emit('{{name}}:ask', 'lean')
        ann:emit('{{name}}:ask', 7)
        sim:advance(500)
        expect(#ben:received('{{name}}:asked')):is(3)
    end)
end)

describe('a walking style', function()
    it('is kept for the next visit and can be taken off', function()
        local worn = ann:eval(RESOURCE, "Emotes.walk('swagger') return Emotes.walking()")
        expect(worn):is('swagger')
        sim:restart(RESOURCE)
        sim:advance(1500)
        expect(ann:eval(RESOURCE, 'return Emotes.walking()')):is('swagger')
        play(ann, 'walk')
        expect(ann:eval(RESOURCE, 'return Emotes.walking()')):is(nil)
    end)
end)

describe('the menu', function()
    it('plays what is chosen', function()
        ann:key('F5')
--@if menu=nui
        expect(ann:nuiFocus()):is(true)
        expect(ann:nui('ready').emotes):count(sim:eval(RESOURCE, '#Config.Emotes'))
        ann:nui('play', { id = 'dance' })
        expect(ann:nuiFocus()):is(false)
--@else
        ann:choose('Dancing')
        ann:choose('Dance')
--@end
        sim:advance(1500)
        expect(doing(ann)):has(emote('dance').clip)
    end)

    it('sets the walking style', function()
        ann:key('F5')
--@if menu=nui
        ann:nui('walk', { id = 'posh' })
--@else
        ann:choose('Walking')
        ann:choose('Posh')
--@end
        sim:advance(500)
        expect(ann:eval(RESOURCE, 'return Emotes.walking()')):is('posh')
    end)
end)
