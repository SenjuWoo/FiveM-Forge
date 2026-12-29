local sim, ann

before_each(function()
    sim = Sim.new()
    ann = sim:join('Ann')
    ann:nui('ready')
end)

local function open()
    ann:command('{{ident}}')
    sim:advance(500)
end

describe('the tablet', function()
    it('opens with places from near to far, and closes again', function()
        ann:setCoords(-1000.0, -2700.0, 20.0)
        open()
        local data = ann:nuiMessages('open')[1].data
        expect(data.places[1].label):is('Los Santos Airport')
        for i = 2, #data.places do expect(data.places[i].metres >= data.places[i - 1].metres):is(true) end
        expect(ann:nuiFocus()):is(true)

        ann:nui('close')
        expect(ann:nuiFocus()):is(false)
    end)

    it('sets a waypoint only for places it knows', function()
        local set = sim:watch('SetNewWaypoint')
        open()
        expect(ann:nui('waypoint', { id = 1 }).ok):is(true)
        expect(ann:nui('waypoint', { id = 99 }).ok):is(false)
        expect(#set):is(1)
    end)

    it('keeps the notes', function()
        ann:nui('notes', { { title = 'Codes', text = '10-4' } })
        sim:restart('{{name}}')
        sim:advance(500)
        ann:nui('ready')
        open()
        local opened = ann:nuiMessages('open')
        expect(opened[#opened].data.notes):equals({ { title = 'Codes', text = '10-4' } })
    end)

    it('leaves no prop behind, however it closes', function()
        open()
        expect(sim:entities('object')):count(1)
        ann:nui('close')
        expect(sim:entities('object')):count(0)

        open()
        sim:stop('{{name}}')
        expect(sim:entities('object')):count(0)
        expect(ann:nuiFocus()):is(false)
    end)

    it('costs nothing while it is closed', function()
        open()
        ann:nui('close')
        sim:advance(1000)
        expect(sim:threads('{{name}}', ann)):count(0)
    end)
end)
