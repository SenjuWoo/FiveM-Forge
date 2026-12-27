describe('doorlock sync', function()
    local sim, staff, player
    local saved

    local function store()
        local seq = 0
        return {
            list = function() return saved end,
            add = function(row)
                seq = seq + 1
                local id = row.id or ('s_' .. seq)
                local copy = {}
                for k, v in pairs(row) do copy[k] = v end
                copy.id = id
                saved[#saved + 1] = copy
                return id
            end,
            remove = function(id)
                for i, row in ipairs(saved) do
                    if row.id == id then
                        table.remove(saved, i)
                        return true
                    end
                end
                return false
            end,
        }
    end

    before_each(function()
        sim = Sim.new()
        staff = sim:join({ name = 'Staff' })
        player = sim:join({ name = 'Player' })
        staff:allow('command.doorsync')
        saved = {}
        sim:export('{{name}}', 'setDoorSyncStore', store())
    end)

    it('detects matched, missing, half, doubled and stray with unsigned hashes and shutter tolerance', function()
        -- Negative signed 32-bit equivalent of 2130672747 stays matched, shutter within 2.5 m matches.
        local catalog = {
            interior = 'test_mlo',
            doors = {
                { id = 'single_ok', label = 'a', kind = 'swing', model = 320433149, coords = vector3(10.0, 20.0, 30.0) },
                { id = 'single_miss', label = 'b', kind = 'swing', model = 320433149, coords = vector3(100.0, 20.0, 30.0) },
                {
                    id = 'double_half',
                    label = 'c',
                    kind = 'swing',
                    double = true,
                    doors = {
                        { model = 159994461, coords = vector3(20.0, 20.0, 30.0) },
                        { model = 159994461, coords = vector3(21.4, 20.0, 30.0) },
                    },
                },
                { id = 'single_dup', label = 'd', kind = 'swing', model = 320433149, coords = vector3(30.0, 20.0, 30.0) },
                { id = 'shutter_ok', label = 'e', kind = 'shutter', model = 2130672747, coords = vector3(40.0, 20.0, 30.0) },
                { id = 'inactive_set', label = 'f', kind = 'swing', entitySet = 'alt', model = 320433149, coords = vector3(50.0, 20.0, 30.0) },
            },
        }
        saved = {
            { id = 'k1', model = 320433149, coords = vector3(10.4, 20.0, 30.0), groups = { police = 1 }, maxDistance = 2.5, locked = true },
            { id = 'k2', model = 159994461, coords = vector3(20.1, 20.0, 30.0), groups = { police = 1 }, maxDistance = 2.5, locked = true },
            { id = 'k3', model = 320433149, coords = vector3(30.0, 20.0, 30.0), groups = { police = 1 }, maxDistance = 2.5, locked = true },
            { id = 'k4', model = 320433149, coords = vector3(30.5, 20.0, 30.0), groups = { police = 1 }, maxDistance = 2.5, locked = true },
            { id = 'k5', model = 2130672747 - 4294967296, coords = vector3(42.2, 20.0, 30.0), groups = { police = 1 }, maxDistance = 4.0, locked = true },
            { id = 'k6', model = 999999, coords = vector3(999.0, 999.0, 30.0) },
        }
        local p = sim:export('{{name}}', 'previewDoorSync', catalog, saved, nil)
        expect(#p.matched):is(2)
        expect(#p.missing):is(1)
        expect(p.missing[1].id):is('single_miss')
        expect(#p.half):is(1)
        expect(p.half[1].entry.id):is('double_half')
        expect(#p.doubled):is(1)
        expect(p.doubled[1].entry.id):is('single_dup')
        expect(#p.stray):is(1)
        expect(p.stray[1].id):is('k6')
        expect(p.dominant.groups.police):is(1)
        expect(p.dominant.maxDistance):is(2.5)
        expect(p.dominant.locked):is(true)
    end)

    it('applies missing locks with dominant settings and undoes cleanly', function()
        saved = {
            { id = 'existing', model = 320433149, coords = vector3(440.1, -985.2, 30.7), groups = { sheriff = 2 }, maxDistance = 3.0, locked = false },
        }
        local applied = sim:export('{{name}}', 'applyDoorSync', DoorCatalog, nil)
        expect(#applied.created):is(2)
        expect(#saved):is(3)
        expect(saved[2].groups.sheriff):is(2)
        expect(saved[2].maxDistance):is(3.0)
        expect(saved[2].locked):is(false)

        local undone = sim:export('{{name}}', 'undoDoorSync')
        expect(#undone.removed):is(2)
        expect(#saved):is(1)
        expect(saved[1].id):is('existing')
    end)

    it('matches lowered bollards within 2.5 m, reports dominantSummary, keeps separate half-locks and preserves category spaces', function()
        local catalog = {
            interior = 'field_mlo',
            doors = {
                { id = 'bollard_1', label = 'gate', kind = 'moving', model = 555111, coords = vector3(0.0, 0.0, 30.0) },
                { id = 'leaf_pair', label = 'entry', kind = 'swing', model = 159994461, coords = vector3(20.0, 0.0, 30.0) },
                { id = 'missing_one', label = 'vault', kind = 'swing', model = 320433149, coords = vector3(50.0, 0.0, 30.0) },
            },
        }
        saved = {
            -- Lowered bollard 1.0 m below map height
            { id = 'b1', model = 555111, coords = vector3(0.0, 0.0, 29.0), category = 'Police ', groups = { police = 1 }, maxDistance = 2.5, locked = true },
            -- Two single-leaf locks 0.4 m apart with opposite headings -> half, not doubled
            { id = 'h1', model = 159994461, coords = vector3(19.8, 0.0, 30.0), heading = 90.0, category = 'Police', groups = { police = 1 }, maxDistance = 2.5, locked = true },
            { id = 'h2', model = 159994461, coords = vector3(20.2, 0.0, 30.0), heading = 270.0, category = 'Police', groups = { police = 1 }, maxDistance = 2.5, locked = true },
        }
        local p = sim:export('{{name}}', 'previewDoorSync', catalog, saved, nil)
        expect(#p.matched):is(1)
        expect(#p.half):is(1)
        expect(#p.doubled):is(0)
        expect(p.stray_note):has('never deleted')
        expect(p.dominantSummary):has('police=1')
        local applied = sim:export('{{name}}', 'applyDoorSync', catalog, nil)
        expect(#applied.created):is(1)
        expect(saved[4].category):is('Police ')
    end)

    it('refuses non-staff on the doorsync command', function()
        player:command('{{name}}_doorsync apply')
        expect(#saved):is(0)
        staff:command('{{name}}_doorsync apply')
        expect(#saved):is(3)
    end)
end)
