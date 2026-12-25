-- Runs migrations/<name>.sql when this resource starts, statement by statement, each one once on every server.
-- MySQL and MariaDB save a CREATE or an ALTER at once and cannot take it back, so a file is never undone as a whole.
-- Every statement gets a line in {{ident}}_migrations instead, and after a crash the next start goes on where this one stopped.
Migrate = {}

local WHOLE_FILE <const> = 0 -- the step that is written when all statements of a file are done
local done = promise.new()

-- These change rows: they run in one transaction with their line, so both are saved or neither.
local CHANGES_ROWS <const> = { INSERT = true, UPDATE = true, DELETE = true, REPLACE = true }

-- What the database answers when a change is there already. Only believed for a statement that was running when the server died.
local THERE <const> = {
    'already exists', 'Duplicate column', 'Duplicate key', 'Duplicate foreign key', 'Duplicate CHECK', 'Multiple primary key',
    "Can't DROP", 'Unknown table', 'Unknown VIEW',
}
local RENAMED <const> = { "doesn't exist", 'Unknown column' }

---Waits until all files ran. It never returns when one failed: nothing may work on a half-changed table.
function Migrate.await()
    Citizen.Await(done)
end

---The end of a quoted text that starts at `from`; inside, a backslash hides the next character. A doubled quote simply starts the next text.
---@return integer?
local function quoteEnd(text, from)
    local quote = text:sub(from, from)
    local at = text:find(('[\\%s]'):format(quote), from + 1)
    while at and quote ~= '`' and text:sub(at, at) == '\\' do at = text:find(('[\\%s]'):format(quote), at + 2) end
    return at
end

---The statements of a file, without comments and with single spaces, so that neither counts as a change.
---@param text string
---@return string[]
local function statements(text)
    local list, parts, at = {}, {}, 1
    local function space() if #parts > 0 and parts[#parts] ~= ' ' then parts[#parts + 1] = ' ' end end
    text = text:gsub('^\239\187\191', ''):gsub('\r\n?', '\n') .. '\n;' -- without the mark some editors put at the start

    while at <= #text do
        local last
        if text:find('^;', at) then
            if parts[#parts] == ' ' then parts[#parts] = nil end
            if #parts > 0 then list[#list + 1] = table.concat(parts) end
            parts, last = {}, at
        elseif text:find('^%s', at) then
            _, last = text:find('^%s+', at)
            space()
        elseif text:find('^#', at) or text:find('^%-%-%s', at) then
            last = text:find('\n', at, true) - 1
        elseif text:find('^/%*[^!M+]', at) then -- /*! and /*M! hold statements for the database, /*+ hints
            _, last = text:find('*/', at + 2, true)
            space()
        elseif text:find('^[\'"`]', at) then
            last = quoteEnd(text, at)
            parts[#parts + 1] = text:sub(at, last)
        else
            last = text:find('[;%s#%-/\'"`]', at + 1) - 1
            parts[#parts + 1] = text:sub(at, last)
        end
        at = assert(last, 'a quote or a comment is never closed') + 1
    end
    return list
end

---FNV-1a with 64 bits; `fivemforge migrate` computes the same.
---@param text string
---@return string
local function checksum(text)
    local hash = 0xCBF29CE484222325
    for i = 1, #text do hash = (hash ~ text:byte(i)) * 0x100000001B3 end
    return ('%016x'):format(hash)
end

---@param problem string
---@param sql string
---@return boolean
local function isThere(problem, sql)
    local answers = { THERE, sql:upper():find('RENAME') and RENAMED or sql:upper():find('CHANGE') and RENAMED or nil }
    for _, list in ipairs(answers) do
        for _, part in ipairs(list) do
            if problem:find(part, 1, true) then return true end
        end
    end
    return false
end

---@param file string
---@param step integer
local function isDone(file, step)
    return MySQL.scalar.await('SELECT 1 FROM {{ident}}_migrations WHERE file = ? AND step = ? AND done_at IS NOT NULL', { file, step }) ~= nil
end

---@param file string
---@param step integer
---@param sql string
---@param line { checksum: string, done: integer }? what the database knows of this step
local function run(file, step, sql, line)
    local sum = checksum(sql)
    if line and line.done == 1 then
        assert(line.checksum == sum, ('statement %d of %s ran here and was changed since; put the change into a new file'):format(step, file))
        return
    end
    assert(not sql:find('?', 1, true), ('statement %d of %s: oxmysql takes a question mark for a parameter, write CHAR(63)'):format(step, file))

    if CHANGES_ROWS[(sql:match('^%a+') or ''):upper()] then
        local saved = MySQL.transaction.await({
            { query = 'INSERT INTO {{ident}}_migrations (file, step, checksum, done_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)', values = { file, step, sum } },
            { query = sql },
        })
        -- the line is there all the same when a restart of this resource left the first try running
        assert(saved or isDone(file, step), ('statement %d of %s failed, nothing of it was saved; the lines above say why'):format(step, file))
        return
    end

    if not line then MySQL.insert.await('INSERT INTO {{ident}}_migrations (file, step, checksum) VALUES (?, ?, ?)', { file, step, sum }) end
    local ok, problem = pcall(MySQL.query.await, sql)
    if not ok then
        problem = tostring(problem):match('[^\n]*$')
        if not (line and isThere(problem, sql)) then
            MySQL.update.await('DELETE FROM {{ident}}_migrations WHERE file = ? AND step = ?', { file, step })
            error(('statement %d of %s failed: %s'):format(step, file, problem), 0)
        end
    end
    MySQL.update.await('UPDATE {{ident}}_migrations SET checksum = ?, done_at = CURRENT_TIMESTAMP WHERE file = ? AND step = ?', { sum, file, step })
end

---Every statement this database has seen: { file, step, checksum, done }[]
local function whatRan()
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS {{ident}}_migrations (
            file VARCHAR(100) NOT NULL,
            step SMALLINT UNSIGNED NOT NULL,
            checksum CHAR(16) NOT NULL,
            done_at TIMESTAMP NULL,
            PRIMARY KEY (file, step)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4
    ]])
    return MySQL.query.await('SELECT file, step, checksum, done_at IS NOT NULL AS done FROM {{ident}}_migrations')
end

---@param files string[] names below migrations/, without .sql, oldest first
function Migrate.up(files)
    CreateThread(function()
        MySQL.ready.await()
        local known, open, rows = {}, pcall(whatRan)
        while not open do -- nothing was changed yet, so a database that is away at the start is simply asked again
            print(('^1the database is not ready, next try in 10 seconds: %s^7'):format(rows))
            Wait(10000)
            open, rows = pcall(whatRan)
        end
        for _, line in ipairs(rows) do
            known[line.file] = known[line.file] or {}
            known[line.file][line.step] = line
        end

        for _, file in ipairs(files) do
            local text = LoadResourceFile(GetCurrentResourceName(), ('migrations/%s.sql'):format(file))
            local list = statements(assert(text, ('migrations/%s.sql is missing'):format(file)))
            assert(#list > 0, ('migrations/%s.sql holds no statement'):format(file))
            local whole, lines = checksum(table.concat(list, ';')), known[file] or {}
            if lines[WHOLE_FILE] then
                assert(lines[WHOLE_FILE].checksum == whole, ('%s ran here and was changed since; put the change into a new file'):format(file))
            else
                for step, sql in ipairs(list) do run(file, step, sql, lines[step]) end
                MySQL.insert.await([[
                    INSERT INTO {{ident}}_migrations (file, step, checksum, done_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ]], { file, WHOLE_FILE, whole })
                print(('database updated: %s'):format(file))
            end
        end
        done:resolve(true)
    end)
end
