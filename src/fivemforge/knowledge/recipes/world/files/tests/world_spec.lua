describe('places', function()
    it('offer an action near them, and nowhere else', function()
        local sim = Town.new({ files = { ['{{name}}/client/world.lua'] = function(text)
            return text .. [[

                CreateThread(function()
                    World.action({ coords = vector3(900.0, 900.0, 30.0), radius = 2.0, label = 'Test', icon = 'x', onSelect = function() Pressed = (Pressed or 0) + 1 end })
                    World.blip({ coords = vector3(900.0, 900.0, 30.0), sprite = 1, colour = 1, scale = 1.0, label = 'Test place' })
                end)
            ]]
        end } })
        local p = Town.person(sim, 'Ann')
        p:setCoords(950.0, 900.0, 30.0)
        sim:advance(1500)
        expect(p:eval('{{name}}', 'return Pressed')):is(nil)
        p:setCoords(900.0, 901.0, 30.0)
        sim:advance(1500)
        Town.act(p, 'Test')
        expect(p:eval('{{name}}', 'return Pressed')):is(1)
        local names = {}
        for _, blip in ipairs(p:blips('{{name}}')) do names[blip.name] = true end
        expect(names['Test place']):is(true)
    end)
end)
