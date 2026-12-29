local RESOURCE = '{{name}}'
local PLACE = vector3(200.0, 200.0, 30.0)
local sim, ann, ben, cid

-- Stands in for the resource with the sounds.
local BANK = [[
    Played, Stopped = {}, {}
    exports('play', function(sound) Played[#Played + 1] = sound return #Played end)
    exports('stop', function(id) Stopped[#Stopped + 1] = id end)
]]

local function doing(player)
    local anim = player:entity().anim
    return anim and anim.name
end

local function peds(player) return player:eval(RESOURCE, "return #GetGamePool('CPed')") end
local function played(player) return player:eval('{{sounds}}', 'return Played') end
local function running(player) return player:export(RESOURCE, 'running') end

before_each(function()
    sim = Sim.new({ stubs = { ['{{sounds}}'] = { client = BANK } } })
--@if who=ace
    sim:allow('builtin.everyone', 'command.scene')
--@end
    ann, ben, cid = sim:join('Ann'):login(), sim:join('Ben'):login(), sim:join('Cid'):login()
    ann:setCoords(PLACE)
    ben:setCoords(PLACE + vector3(1.5, 0.0, 0.0))
    cid:setCoords(PLACE + vector3(20.0, 0.0, 0.0))
    sim:advance(1000)
end)

---Ann starts, Ben agrees.
local function together(scene)
    ann:command('scene ' .. scene)
    sim:advance(500)
    ben:key('Y')
    sim:advance(2000)
end

describe('a scene', function()
    it('runs for both when the other one agrees, and is seen and heard by those near', function()
        ann:command('scene cuffing')
        sim:advance(500)
--@if names=account
        expect(ben:texts('help')[1]):has('Ann')
--@else
        expect(ben:texts('help')[1]).never:has('Ann') -- the name of the account
--@end
        expect(#cid:received('{{name}}:asked')):is(0)
        expect(running(ann)):is(false)

        ben:key('Y')
        sim:advance(2000)
        expect(doing(ann)):is('cop_p2_back_right')
        expect(doing(ben)):is('crook_p2_back_right')
        expect(#(ben:coords() - ann:coords())):near(1.131, 0.02)
        expect(ann:export(RESOURCE, 'role')):is('officer')
        expect(cid:export(RESOURCE, 'role')):is(nil)
        expect(cid:texts('subtitle')):count(1)

        sim:advance(5300)
        expect(doing(ben)):is('idle')
        expect(played(cid)):equals({ 'handcuffs', 'handcuffs' })
        sim:advance(12000)
        for _, player in ipairs({ ann, ben, cid }) do expect(running(player)):is(false) end
        expect(doing(ann)):is(nil)
        expect(doing(ben)):is(nil)
        expect(played(cid)):equals({ 'handcuffs', 'handcuffs', 'radio_click', 'radio_click' })
    end)

    it('gives the role to an NPC that only the clients know, and takes it away again', function()
        local before = peds(cid)
        ann:command('scene cuffing alone')
        sim:advance(2500)
        expect(#ben:received('{{name}}:asked')):is(0)
        expect(doing(ben)):is(nil)
        for _, player in ipairs({ ann, cid }) do expect(peds(player)):is(before + 1) end
        ann:command('scene stop')
        sim:advance(500)
        for _, player in ipairs({ ann, cid }) do expect(peds(player)):is(before) end
    end)

    it('starts with the NPC when nobody answers', function()
        ann:command('scene cuffing')
        sim:advance(9000)
        expect(running(ann)):is(false)
        sim:advance(3500)
        expect(doing(ann)):is('cop_p2_back_right')
        expect(doing(ben)):is(nil)
        ben:emit('{{name}}:yes')
        sim:advance(500)
        expect(doing(ben)):is(nil)
    end)

    it('gives camera, sounds and animations back when somebody leaves, in the middle of it', function()
        local made, gone = sim:watch('CreateCamWithParams'), sim:watch('DestroyCam')
        for _, way in ipairs({ 'key', 'drop', 'resource' }) do
            local before, ended = #made, #gone
            together('cpr')
            expect(doing(ann)):is('cpr_pumpchest')
            expect(#made - before):is(4) -- two for each of them
            if way == 'key' then ben:key('X') elseif way == 'drop' then ben:drop() else sim:stop(RESOURCE) end
            sim:advance(500)
            expect(doing(ann)):is(nil)
            expect(#gone - ended):is(way == 'drop' and 2 or 4) -- those of a player who left are gone with the game
            if way == 'drop' then
                ben = sim:join('Ben'):login()
                ben:setCoords(PLACE + vector3(1.5, 0.0, 0.0))
                sim:advance(1000)
            elseif way == 'key' then
                expect(running(cid)):is(false)
                ann:setCoords(PLACE)
                ben:setCoords(PLACE + vector3(1.5, 0.0, 0.0))
                sim:advance(6000)
            end
        end
    end)

    it('ends a loop after its seconds', function()
        together('cpr')
        sim:advance(18500)
        expect(played(cid)):equals({ 'gasp', 'heartbeat' })
        expect(cid:eval('{{sounds}}', 'return Stopped')):count(0)
        sim:advance(2300)
        expect(cid:eval('{{sounds}}', 'return Stopped')):equals({ 2 })
    end)
end)

describe('two scenes near each other', function()
    it('leave each other alone', function()
        together('cuffing')
        cid:command('scene cpr alone')
        sim:advance(2500)
        expect(doing(cid)):is('cpr_pumpchest')
        expect(ann:export(RESOURCE, 'role')):is('officer')
        expect(doing(ann)):is('cop_p2_back_right')
        expect(doing(ben)):is('crook_p2_back_right')

        local before = peds(ann)
        ben:key('X')
        sim:advance(500)
        expect(doing(ann)):is(nil)
        expect(doing(cid)):is('cpr_pumpchest')
        expect(peds(ann)):is(before) -- the patient of the other scene is still there
        cid:command('scene stop')
        sim:advance(500)
        expect(peds(ann)):is(before - 1)
        expect(running(ann)):is(false)
    end)

    it('do not take away a question', function()
        ann:command('scene cuffing')
        cid:command('scene cpr alone')
        sim:advance(3000)
        ben:key('Y')
        sim:advance(2000)
        expect(doing(ben)):is('crook_p2_back_right')
    end)
end)

describe('nobody', function()
    it('is pulled into a scene without agreeing, or from far away', function()
        ben:emit('{{name}}:yes')
        ben:emit('{{name}}:leave')
        ann:command('scene cuffing')
        sim:advance(500)
        cid:emit('{{name}}:yes')
        ben:setCoords(PLACE + vector3(40.0, 0.0, 0.0))
        ben:emit('{{name}}:yes')
        sim:advance(2500)
        expect(doing(ann)):is('cop_p2_back_right')
        expect(doing(ben)):is(nil)
        expect(doing(cid)):is(nil)
        expect(#(ben:coords() - PLACE)):near(40.0, 0.1)
    end)

    it('is asked again and again', function()
        for _ = 1, 20 do
            ann:command('scene cuffing')
            ann:command('scene stop')
        end
        sim:advance(500)
        expect(#ben:received('{{name}}:asked') <= 3):is(true)
    end)
end)

describe('the list of scenes', function()
    it('names only roles that exist, steps in order, and texts that are there', function()
        local texts = sim:eval(RESOURCE, "return json.decode(LoadResourceFile(GetCurrentResourceName(), 'locales/en.json'))")
        for name, scene in pairs(sim:eval(RESOURCE, 'return Config.Scenes')) do
            local roles, last = {}, 0
            expect(texts['scene_' .. name]):truthy()
            for _, role in ipairs(scene.roles) do
                roles[role.id] = true
                expect(texts['role_' .. role.id]):truthy()
            end
            for _, step in ipairs(scene.steps) do
                expect(step.at >= last and step.at < scene.seconds):is(true)
                last = step.at
                if step.who then expect(roles[step.who]):is(true) end
                if step.say then expect(texts[step.say]):truthy() end
                if step.camera and type(step.camera.look) == 'string' then expect(roles[step.camera.look]):is(true) end
            end
        end
    end)
end)
