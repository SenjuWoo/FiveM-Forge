describe('migrations', function()
    local TABLE <const> = 'CREATE TABLE {{ident}}_test (id INT NOT NULL PRIMARY KEY, name VARCHAR(20) NULL) ENGINE = InnoDB;'

    ---Starts the resource with these files instead of its own.
    ---@param files string[] the content of 0001, 0002 and so on
    local function start(files)
        local content, list = {}, {}
        for i, text in ipairs(files) do
            list[i] = ("'000%d'"):format(i)
            content[('{{name}}/migrations/000%d.sql'):format(i)] = text
        end
        content['{{name}}/server/migrations.lua'] = ('Migrate.up({ %s })'):format(table.concat(list, ', '))
        local sim = Sim.new({ files = content })
        sim:advance(3000)
        return sim
    end

    local function again(sim)
        sim:restart('{{name}}')
        sim:advance(3000)
    end

    ---An edit of a file, seen at the next start.
    local function edit(sim, file, text)
        sim:eval('{{name}}', "return SaveResourceFile(GetCurrentResourceName(), ('migrations/%s.sql'):format(...), select(2, ...), -1)", file, text)
        again(sim)
    end

    local function ready(sim)
        sim:eval('{{name}}', 'Ready = false CreateThread(function() Migrate.await() Ready = true end)')
        sim:advance(500)
        return sim:eval('{{name}}', 'return Ready')
    end

    local function names(sim)
        local list = {}
        for i, row in ipairs(sim:sql('SELECT name FROM {{ident}}_test ORDER BY id')) do list[i] = row.name end
        return list
    end

    it('creates the tables of this resource, and does nothing at the second start', function()
        local sim = Sim.new()
        sim:advance(3000)
        expect(ready(sim)):is(true)
        local lines = 'SELECT file, step, checksum FROM {{ident}}_migrations ORDER BY file, step'
        local first = sim:sql(lines)
        expect(first[1]):has({ file = '0001_init', step = 0 })
        again(sim)
        expect(ready(sim)):is(true)
        expect(sim:sql(lines)):equals(first)
        expect(sim:log('database updated: 0001_init', '{{name}}')):count(1)
    end)

    it('runs every statement once and in order, whatever stands in quotes and comments', function()
        local sim = start({ TABLE, table.concat({
            "INSERT INTO {{ident}}_test VALUES (1, 'a;b'); -- first; not a statement",
            "/* neither; is this */ INSERT INTO {{ident}}_test VALUES (2, 'it''s'), (3, 'it\\'s; -- 3');",
            '# nor this;',
            "UPDATE {{ident}}_test SET name = CONCAT(name, '!')",
        }, '\r\n') })
        expect(names(sim)):equals({ 'a;b!', "it's!", "it's; -- 3!" })
        again(sim)
        expect(names(sim)):equals({ 'a;b!', "it's!", "it's; -- 3!" })
    end)

    it('stops at a broken statement, keeps everything else waiting, and goes on there once the file is right', function()
        local sim = start({ TABLE, "INSERT INTO {{ident}}_test VALUES (1, 'a'); NONSENSE;" })
        expect(sim:errors('statement 2 of 0002 failed')):count(1)
        sim:errors()
        expect(ready(sim)):is(false)
        edit(sim, '0002', "INSERT INTO {{ident}}_test VALUES (1, 'a'); INSERT INTO {{ident}}_test VALUES (2, 'b');")
        expect(ready(sim)):is(true)
        expect(names(sim)):equals({ 'a', 'b' })
    end)

    it('goes on after a crash in the middle of a change that cannot be taken back', function()
        local sim = start({ TABLE, 'ALTER TABLE {{ident}}_test ADD COLUMN age INT NULL; ALTER TABLE {{ident}}_test RENAME COLUMN age TO years;' })
        for _, step in ipairs({ 1, 2 }) do
            -- the database did it, and the server died before that was written down
            sim:sql("DELETE FROM {{ident}}_migrations WHERE file = '0002' AND step = 0")
            if step == 1 then sim:sql('ALTER TABLE {{ident}}_test RENAME COLUMN years TO age') end
            sim:sql("UPDATE {{ident}}_migrations SET done_at = NULL WHERE file = '0002' AND step >= ?", { step })
            again(sim)
            expect(ready(sim)):is(true)
            expect(sim:sql('SELECT years FROM {{ident}}_test')):equals({})
        end
    end)

    it('does not take a table of somebody else for its own', function()
        local sim = start({ TABLE .. TABLE })
        expect(sim:errors('statement 2 of 0001 failed: .*already exists')):count(1)
        again(sim)
        expect(sim:errors('statement 2 of 0001 failed: .*already exists')):count(2)
        expect(ready(sim)):is(false)
    end)

    it('saves nothing of a change of rows that fails', function()
        local sim = start({ TABLE, "INSERT INTO {{ident}}_test VALUES (1, 'a'), (1, 'b')" })
        expect(sim:errors('statement 1 of 0002 failed, nothing of it was saved')):count(1)
        sim:errors()
        expect(names(sim)):equals({})
        expect(sim:sql("SELECT step FROM {{ident}}_migrations WHERE file = '0002'")):equals({})
    end)

    it('refuses a file that was edited after it ran, but not new comments', function()
        local sim = start({ TABLE })
        edit(sim, '0001', '-- a remark\n' .. TABLE:gsub(' ', '\n'))
        expect(ready(sim)):is(true)
        edit(sim, '0001', TABLE .. 'DROP TABLE {{ident}}_test;')
        expect(sim:errors('0001 ran here and was changed since')):count(1)
        expect(names(sim)):equals({})
    end)

    it('asks a database that is away at the start again', function()
        if Sim.new():framework() then return end -- without its database a framework does not start at all
        local sim = Sim.new({ setup = function(sim) sim:database(false) end })
        sim:advance(3000)
        expect(ready(sim)):is(false)
        sim:errors() -- other resources of the server miss their database too
        sim:database(true)
        sim:advance(11000)
        expect(ready(sim)):is(true)
    end)

    it('says what is wrong with a file it cannot run', function()
        for text, why in pairs({
            ['-- nothing'] = 'holds no statement',
            ["INSERT INTO x VALUES ('open);"] = 'never closed',
            ["INSERT INTO x VALUES ('why?')"] = 'question mark',
        }) do
            expect(start({ text }):errors(why)):count(1)
        end
    end)
end)
