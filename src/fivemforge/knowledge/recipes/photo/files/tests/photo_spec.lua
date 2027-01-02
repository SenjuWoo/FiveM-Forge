describe('the photo mode', function()
    local sim, p, camera, frozen, pressed, held, blocked, looks

    before_each(function()
        sim = Town.new()
        camera, frozen, pressed, held, blocked, looks = nil, false, {}, {}, false, {}
        sim:mock('GetDisabledControlNormal', 0.0, 'client')
        sim:mock('GetFrameTime', 0.05, 'client')
        sim:mock('GetGameplayCamCoord', function() return vector3(100.0, 97.0, 31.0) end, 'client')
        sim:mock('GetGameplayCamRot', function() return vector3(0.0, 0.0, 0.0) end, 'client')
        sim:mock('SetCamCoord', function(_, x, y, z) camera = vector3(x, y, z) end, 'client')
        sim:mock('FreezeEntityPosition', function(_, state) frozen = state end, 'client')
        sim:mock('IsDisabledControlPressed', function(_, control) return held[control] == true end, 'client')
        sim:mock('IsDisabledControlJustPressed', function(_, control)
            local is = pressed[control] == true
            pressed[control] = nil
            return is
        end, 'client')
        sim:mock('StartExpensiveSynchronousShapeTestLosProbe', 1, 'client')
        sim:mock('GetShapeTestResult', function() return 2, blocked, vector3(0.0, 0.0, 0.0), vector3(0.0, 0.0, 0.0), 0 end, 'client')
        sim:mock('GetTimecycleModifierIndexByName', -1, 'client')
        sim:mock('CreateTimecycleModifier', 1, 'client')
        sim:mock('SetTimecycleModifierVar', function(_, key, value) looks[key] = value end, 'client')
        p = Town.person(sim, 'Ann')
        p:setCoords(100.0, 100.0, 30.0)
        sim:advance(500)
        p:command('photo')
        sim:advance(500)
    end)

    it('holds the player still and gives everything back', function()
        expect(frozen):is(true)
        pressed[177] = true
        sim:advance(300)
        expect(frozen):is(false)
        p:command('photo')
        sim:advance(1500)
        expect(frozen):is(true)
        p:command('photo') -- the command ends it too
        sim:advance(500)
        expect(frozen):is(false)
    end)

    it('stays near the player and out of walls', function()
        held[22], held[21] = true, true -- up, fast
        sim:advance(20000)
        expect(#(camera - vector3(100.0, 100.0, 30.0)) <= 12.5):is(true)
        expect(camera.z > 35.0):is(true)
        held[22], held[36], blocked = nil, true, true
        local before = camera
        sim:advance(2000)
        expect(#(camera - before) < 0.01):is(true)
    end)

    it('empties a look that is left from before a restart', function()
        local old = { 'sky_hdr', 'fog_density' }
        sim:mock('GetTimecycleModifierIndexByName', 7, 'client')
        sim:mock('CreateTimecycleModifier', -1, 'client')
        sim:mock('GetTimecycleModifierVarCount', function() return #old end, 'client')
        sim:mock('GetTimecycleModifierVarNameByIndex', function(_, i) return old[i + 1] end, 'client')
        sim:mock('RemoveTimecycleModifierVar', function(_, key) for i = #old, 1, -1 do if old[i] == key then table.remove(old, i) end end end, 'client')
        pressed[47] = true
        sim:advance(300)
        expect(#old):is(0)
        expect(looks.postfx_desaturation):is(0.0)
    end)

    it('changes the look', function()
        pressed[47] = true
        sim:advance(300)
        expect(looks.postfx_desaturation):is(0.0)
    end)

    it('is only for those who may', function()
        sim = Town.new({ config = { photo_server = "Config.Photo.needs = { job = 'reporter' }" } })
        local bo = Town.person(sim, 'Bo')
        bo:command('photo')
        sim:advance(300)
        expect(bo:last('{{name}}:photo')):is(nil)
    end)
end)
