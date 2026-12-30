local sim, ann, bob
local asked = 0

---Asks the server directly, as any client can.
local function ask(player, what, data)
    asked = asked + 1
    player:emit('{{name}}:ask', asked, what, data)
    sim:advance(1200)
    local id, answer = player:last('{{name}}:answer')
    return id == asked and answer or nil
end

local function file(values) return { section = 'vehicles', values = values } end

before_each(function()
--@if framework=standalone
    sim = Sim.new()
--@else
    sim = Sim.new{ jobs = { police = { 'Cadet', 'Officer', 'Sergeant', 'Chief' } } }
--@end
--@if framework=standalone
    ann, bob = sim:join('Ann'), sim:join('Bob')
    ann:allow('{{name}}.open')
    ann:allow('{{name}}.delete')
--@else
    ann = sim:join('Ann'):login{ first = 'Ann', last = 'Archer', job = 'police', grade = 3, duty = true }
    bob = sim:join('Bob'):login()
--@end
    ann:nui('ready')
    bob:nui('ready')
    sim:advance(500)
end)

describe('files', function()
    it('are written, found, changed and deleted', function()
        local new = ask(ann, 'write', file({ plate = '46EEK572', model = 'Blista', status = 'stolen' }))
        expect(new):has({ id = 1, version = 1 })

        local list = ask(ann, 'list', { section = 'vehicles', query = 'eek5' })
        expect(list.found):is(1)
        expect(list.count):is(1)
        expect(ask(ann, 'list', { section = 'vehicles', query = 'nothing like this' }).found):is(0)

        local changed = ask(ann, 'write', { section = 'vehicles', id = 1, version = 1, values = { plate = '46EEK572', status = 'clear' } })
        expect(changed.version):is(2)
        expect(ask(ann, 'write', { section = 'vehicles', id = 1, version = 1, values = { plate = 'OLD' } }).problem):is('changed_meanwhile')

        expect(ask(ann, 'delete', { section = 'vehicles', id = 1 }).ok):is(true)
        expect(ask(ann, 'read', { section = 'vehicles', id = 1 }).problem):is('gone')
    end)

    it('survive a restart, and no number is given twice', function()
        ask(ann, 'write', file({ plate = 'AAA111' }))
        ask(ann, 'write', file({ plate = 'BBB222' }))
        ask(ann, 'delete', { section = 'vehicles', id = 2 })
        sim:restart('{{name}}')
        sim:advance(500)
        expect(ask(ann, 'read', { section = 'vehicles', id = 1 }).values.plate):is('AAA111')
        expect(ask(ann, 'write', file({ plate = 'CCC333' })).id):is(3)
    end)

    it('refuse what is not a field, or not of its kind', function()
        expect(ask(ann, 'write', file({ model = 'Blista' }))):has({ problem = 'missing', field = 'plate' })
        expect(ask(ann, 'write', file({ plate = ('X'):rep(9) })).problem):is('too_long')
        expect(ask(ann, 'write', file({ plate = 'A', status = 'king' })).problem):is('refused')
        expect(ask(ann, 'write', file({ plate = { 1 } })).problem):is('too_long')
        expect(ask(ann, 'write', { section = 'cases', values = { subject = 'A', fine = 0 / 0 } }).problem):is('not_a_number')
        expect(ask(ann, 'write', { section = 'people', values = { name = 'A', photo = 'javascript:alert(1)' } }).problem):is('no_picture')
        expect(ask(ann, 'write', file({ plate = 'A', admin = 'yes' })).values.admin):is(nil)
        expect(ask(ann, 'write', { section = 'nowhere', values = {} }).problem):is('refused')
    end)

    it('open for nobody else', function()
        local answer = ask(bob, 'list', { section = 'people' })
        expect(answer.problem):is('no_access')
        expect(answer.rows):is(nil)
        expect(ask(bob, 'write', file({ plate = 'A' })).problem):is('no_access')
    end)

    it('take a file from another script', function()
        local id = sim:export('{{name}}', 'add', 'vehicles', { plate = 'CAM12', status = 'stolen' }, 'Camera 12')
        expect(ask(ann, 'read', { section = 'vehicles', id = id }).changedBy):is('Camera 12')
    end)
end)
