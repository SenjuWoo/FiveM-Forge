describe('hit sound', function()
    local sim, ann, ben

    -- Stands in for the resource with the sounds: writes down what it shall play.
    local BANK = [[
        Played = {}
        exports('playOn', function(sound, entity) Played[#Played + 1] = { sound, NetworkGetNetworkIdFromEntity(entity) } end)
    ]]

    before_each(function()
        sim = Sim.new({ stubs = { ['{{sounds}}'] = { server = BANK } } })
        ann, ben = sim:join('Ann'):login(), sim:join('Ben'):login()
        ann:setCoords(100.0, 100.0, 30.0)
        ben:setCoords(101.0, 100.0, 30.0)
        sim:advance(500)
    end)

    ---What the game reports when Ann hits Ben.
    local function hit(weapon, target)
        target = target or ben:entity().net
        sim:trigger('weaponDamageEvent', ann.id, { weaponType = weapon or `{{weapon}}`, hitGlobalId = target, hitGlobalIds = { target } })
        sim:advance(100)
    end

    local function played() return sim:eval('{{sounds}}', 'return Played') end

    it('plays on whoever is hit, once per blow', function()
        hit()
        hit()
        expect(played()):equals({ { '{{sound}}', ben:entity().net } })
        sim:advance(300)
        hit()
        expect(#played()):is(2)
    end)

    it('stays silent for other weapons, far targets and nonsense', function()
        hit(`WEAPON_BAT`)
        hit(nil, 65000)
        hit(nil, 0)
        ben:setCoords(300.0, 100.0, 30.0)
        sim:advance(500)
        hit()
        expect(#played()):is(0)
    end)
end)
