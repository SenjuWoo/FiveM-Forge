describe('places', function()
    local sim, p, blips

    ---@param change fun(text: string): string for places.lua
    local function start(change)
        sim = Sim.new({ files = change and { ['{{name}}/client/places.lua'] = change } })
        p = sim:join('Visitor'):login():setCoords(0.0, 0.0, 30.0)
        sim:advance(1000)
        blips = #p:blips('{{name}}') -- those of the rest of the resource
        p:eval('{{name}}', [[
            Used = 0
            Shop = Places.add({ coords = vector3(100.0, 0.0, 30.0), label = 'open the shop', onUse = function() Used = Used + 1 end,
                blip = { sprite = 52, colour = 2, label = 'Shop' } })
            Desk = Places.add({ coords = vector3(103.0, 0.0, 30.0), label = 'sit down', marker = false, onUse = function() end })
        ]])
    end
    before_each(function() start() end)

    local function used() return p:eval('{{name}}', 'return Used') end

    it('works at the place only', function()
        p:key('E')
        expect(used()):is(0)
        p:setCoords(100.5, 0.0, 30.0)
        sim:advance(1200)
        expect(p:texts('help')):has('open the shop')
        p:key('E')
        expect(used()):is(1)
    end)

    it('costs next to nothing far away', function()
        local function natives()
            sim:advance(2000)
            return sim:cost('{{name}}', 2000, p).natives
        end
        local with = natives()
        start(function() return 'Places = { add = function(place) return place end, remove = function() end }' end)
        expect(with - natives()):below(20) -- what this file adds to the resource; one loop that runs each frame makes hundreds
    end)

    it('takes its blip along', function()
        expect(p:blips('{{name}}')):count(blips + 1)
        p:eval('{{name}}', 'Places.remove(Shop)')
        p:setCoords(100.0, 0.0, 30.0)
        sim:advance(1200)
        p:key('E')
        expect(used()):is(0)
        expect(p:blips('{{name}}')):count(blips)
    end)
end)
