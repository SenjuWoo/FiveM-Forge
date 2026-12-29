local sim, ann

before_each(function()
    sim = Sim.new()
    ann = sim:join('Ann')
    ann:nui('ready')
end)

---@return table[] fields of the wheel on screen
local function open()
    ann:command('{{ident}}')
    sim:advance(100)
    local messages = ann:nuiMessages('open')
    return messages[#messages].data.items
end

local function field(items, label)
    for _, item in ipairs(items) do
        if item.label == label then return item end
    end
end

describe('the wheel', function()
    it('leaves out what makes no sense right now', function()
        expect(field(open(), 'Vehicle')):is(nil)
        ann:nui('close')
        ann:enter(sim:spawn('vehicle', 'blista', vec3(0.0, 0.0, 70.0)), -1)
        sim:advance(300)
        expect(field(open(), 'Vehicle').items):count(4)
    end)

    it('does what was picked and closes', function()
        local calls = sim:watch('TaskPlayAnim')
        local wave = field(field(open(), 'Gestures').items, 'Wave')
        ann:nui('pick', { id = wave.id })
        sim:advance(500)
        expect(ann:nuiFocus()):is(false)
        expect(calls):count(1)
    end)

    it('gives other scripts the value of the picked field', function()
        ann:eval('{{name}}', "CreateThread(function() Answer = { exports['{{name}}']:open({ { label = 'A', icon = 'car', value = 'a' }, { label = 'B', icon = 'car', value = 'b' } }) } end)")
        sim:advance(100)
        ann:nui('pick', { id = 2 })
        sim:advance(100)
        expect(ann:eval('{{name}}', 'return Answer[1]')):is('b')

        ann:eval('{{name}}', "Answer = nil CreateThread(function() Answer = { value = exports['{{name}}']:open({ { label = 'A', icon = 'car' } }), done = true } end)")
        sim:advance(100)
        ann:nui('close')
        sim:advance(100)
        expect(ann:eval('{{name}}', 'return Answer')):equals({ done = true })
    end)

    it('ignores a field that does not exist', function()
        open()
        ann:nui('pick', { id = 99 })
        ann:nui('pick', { id = 'x' })
        sim:advance(100)
        expect(ann:nuiFocus()):is(true)
    end)
end)
