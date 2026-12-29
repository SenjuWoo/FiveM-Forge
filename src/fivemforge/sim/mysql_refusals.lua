-- What MariaDB refuses in a table definition.
local M, own = ...
local fail, word, raw, isP, isW, quote, render, slice, append =
  own.fail, own.word, own.raw, own.isP, own.isW, own.quote, own.render, own.slice, own.append
local findWord, expr, INTS, TIMES, RESERVED, tableName, column =
  own.findWord, own.expr, own.INTS, own.TIMES, own.RESERVED, own.tableName, own.column
local WIDTH, PRECISION, TEXTSIZE = own.WIDTH, own.PRECISION, own.TEXTSIZE

local MAX_KEY = 3072 -- bytes, InnoDB
local CHAR_BYTES = { utf8mb4 = 4, utf8mb3 = 3, utf8 = 3, latin1 = 1, ascii = 1, binary = 1 }

local function charBytes(t, c)
  local from = c.collate or c.charset or t.collate or t.charset or 'utf8mb4'
  return CHAR_BYTES[from:lower():match('^[^_]+')] or 4
end

local function judgeDefault(t, c)
  local bad = ("Invalid default value for '%s'"):format(c.name)
  local d = c.default and c.default[1]
  if not d then return end
  if c.auto then fail(bad) end
  if isW(d, 'NULL') then
    for _, n in ipairs(t.pk or {}) do if n:lower() == c.name:lower() then fail(bad) end end
    if c.notnull then fail(bad) end
    return
  end
  if d.t == 'w' and #c.default == 1 and not RESERVED[d.u] and d.u ~= 'NOW' then fail(("Unknown column '%s' in 'DEFAULT'"):format(d.v)) end
  local minus = isP(d, '-')
  local v = minus and c.default[2] or d
  if v.t ~= 's' and v.t ~= 'n' then return end -- a function or an expression
  local n = tonumber(v.v)
  if INTS[c.type] then
    if not n then fail(bad) end
    local top = 2.0 ^ (INTS[c.type] - (c.unsigned and 0 or 1))
    n = minus and -n or n
    if n >= top or n < (c.unsigned and 0 or -top) then fail(bad) end
  elseif c.type == 'DECIMAL' or c.type == 'FLOAT' or c.type == 'DOUBLE' or c.type == 'REAL' then
    if not n then fail(bad) end
  elseif c.type == 'VARCHAR' or c.type == 'CHAR' then
    if (utf8.len(tostring(v.v)) or #tostring(v.v)) > (tonumber(c.args and c.args[1].v) or 1) then fail(bad) end
  elseif c.type == 'ENUM' then
    local known
    for _, x in ipairs(c.args) do if tostring(x.v):lower() == tostring(v.v):lower() then known = x end end
    c.default = { known or fail(bad) }
  elseif TIMES[c.type] and v.t == 's' and not v.v:find('%d') then fail(bad) end
end

function M:judge(t)
  local autos, row = 0, 0
  for _, c in ipairs(t.cols) do
    judgeDefault(t, c)
    if c.auto then
      autos = autos + 1
      if not INTS[c.type] and c.type ~= 'FLOAT' and c.type ~= 'DOUBLE' then fail(("Incorrect column specifier for column '%s'"):format(c.name)) end
      local first = t.pk and t.pk[1]:lower() == c.name:lower()
      for _, k in ipairs(t.keys) do first = first or k.cols[1]:lower() == c.name:lower() end
      if not first or autos > 1 then fail('Incorrect table definition; there can be only one auto column and it must be defined as a key') end
    end
    if c.type == 'VARCHAR' or c.type == 'CHAR' then
      local size, max = tonumber(c.args and c.args[1].v) or 1, c.type == 'CHAR' and 255 or 65535 // charBytes(t, c)
      if size > max then fail(("Column length too big for column '%s' (max = %d); use BLOB or TEXT instead"):format(c.name, max)) end
      row = row + size * charBytes(t, c)
    end
  end
  if row > 65535 then
    fail('Row size too large. The maximum row size for the used table type, not counting BLOBs, is 65535. '
      .. 'You have to change some columns to TEXT or BLOBs')
  end

  local function judgeKey(k, isPrimary)
    if k.words then return end
    local total = 0
    k.sub = k.sub or {}
    for i, n in ipairs(k.cols) do
      local c = column(t, n)
      if not c then
        if n == '(expression)' then return end
        fail(("Key column '%s' doesn't exist in table"):format(n))
      end
      local ty = c.type == 'JSON' and 'LONGTEXT' or c.type
      local wide = ty:find('BLOB') and 1 or charBytes(t, c)
      local bytes = 8
      if TEXTSIZE[ty] then
        if not k.sub[i] and isPrimary then fail(("BLOB/TEXT column '%s' used in key specification without a key length"):format(c.name)) end
        bytes = k.sub[i] and k.sub[i] * wide or TEXTSIZE[ty]
      elseif ty:find('CHAR$') then bytes = (k.sub[i] or tonumber(c.args and c.args[1].v) or 1) * wide end
      if bytes > MAX_KEY and not isPrimary and not k.unique then
        k.sub[i] = MAX_KEY // wide -- an ordinary key takes what fits and warns
        bytes = MAX_KEY
      elseif TEXTSIZE[ty] and not k.sub[i] and not k.unique then k.sub[i] = bytes end
      total = total + bytes
    end
    if total > MAX_KEY and not k.unique then fail('Specified key was too long; max key length is 3072 bytes') end -- a unique key becomes a hash
  end
  if t.pk then judgeKey({ cols = t.pk, sub = t.pkSub }, true) end
  for _, k in ipairs(t.keys) do judgeKey(k) end

  if t.engine == 'MYISAM' then return end
  for _, f in ipairs(t.fks) do
    if not f.judged and not self.loose then self:judgeLink(t, f) end
    f.judged = true -- a foreign key made with the checks off is never looked at again
  end
end

local function sameType(a, b)
  local x, y = a.type == 'INTEGER' and 'INT' or a.type, b.type == 'INTEGER' and 'INT' or b.type
  return x == y and not a.unsigned == not b.unsigned
end

function M:judgeLink(t, f)
  local bad = ("Can't create table `fivem`.`%s` (errno: 150 \"Foreign key constraint is incorrectly formed\")"):format(t.name)
  local ref = f.ref:lower() == t.name:lower() and t or self:table(f.ref, true)
  if not ref then return self.strict and fail(bad) end
  for i, n in ipairs(f.cols) do
    local a, b = column(t, n) or fail(("Key column '%s' doesn't exist in table"):format(n)), column(ref, f.refCols[i] or '')
    if not b then fail(bad) end
    if a.type:find('CHAR$') and b.type:find('CHAR$') then
      local x, y = a.collate or t.collate, b.collate or ref.collate
      if x and y and x:lower() ~= y:lower() then fail(bad) end
    elseif not sameType(a, b) then fail(bad) end
    if a.notnull and (f.del == 'SET NULL' or f.upd == 'SET NULL') then fail(bad) end
  end
  local function leads(cols)
    for i, n in ipairs(f.refCols) do if (cols[i] or ''):lower() ~= n:lower() then return false end end
    return true
  end
  local found = ref.pk and leads(ref.pk)
  for _, k in ipairs(ref.keys) do found = found or leads(k.cols) end
  if not found then fail(bad) end
end

-- the foreign keys of other tables that point at this one: { table, key, its number }
function M:linksTo(t)
  local out = {}
  for _, other in pairs(self.tables) do
    for n, f in ipairs(other.fks) do
      if other ~= t and f.ref:lower() == t.name:lower() then out[#out + 1] = { other, f, f.name or other.name .. '_ibfk_' .. n } end
    end
  end
  return out
end

function M:keepLinks(before, after)
  if self.loose then return end
  for _, l in ipairs(self:linksTo(before)) do
    for _, n in ipairs(l[2].refCols) do
      local a, b = column(before, n), column(after, n)
      if a and b and not sameType(a, b) then
        fail(("Cannot change column '%s': used in a foreign key constraint '%s' of table 'fivem.%s'"):format(a.name, l[3], l[1].name))
      end
    end
  end
end

function M:setLoose(loose)
  self.loose = loose
  self:sql('PRAGMA foreign_keys = ' .. (loose and 'OFF' or 'ON'))
end

-- SET FOREIGN_KEY_CHECKS, also in the /*!40014 ... */ comments of a dump. A saved value coming back means on.
function M:foreignKeys(sql)
  if not sql:find('[Cc][Hh][Ee][Cc][Kk][Ss]') then return end
  local v = (' ' .. sql:upper()):match('[^@%w_]FOREIGN_KEY_CHECKS%s*=%s*([%w@]+)')
  if v then self:setLoose(v == '0' or v == 'OFF') end
end

-- what MariaDB reports for a column: the type in full, precision, and the default as an SQL literal ('NULL' for a nullable column without one)
local function describe(c, notnull, t)
  local ty = ({ INTEGER = 'INT', JSON = 'LONGTEXT', REAL = 'DOUBLE' })[c.type] or c.type
  local args = {}
  for _, x in ipairs(c.args or {}) do args[#args + 1] = x.t == 's' and quote(x.v) or x.v end
  local width = WIDTH[ty]
  if #args == 0 then
    args = width and { width[c.unsigned and 2 or 1] } or ty == 'DECIMAL' and { '10', '0' } or (ty == 'CHAR' or ty == 'BIT') and { '1' } or ty == 'YEAR' and { '4' } or args
  end
  if ty == 'DECIMAL' and #args == 1 then args[2] = '0' end
  local d = { type = ty:lower(), full = ty:lower() .. (#args > 0 and '(' .. table.concat(args, ',') .. ')' or '') .. (c.unsigned and ' unsigned' or '') }
  d.precision = ty == 'DECIMAL' and tonumber(args[1]) or ty == 'BIGINT' and c.unsigned and 20 or PRECISION[ty]
  d.scale = ty == 'DECIMAL' and tonumber(args[2]) or width and 0 or nil
  d.length = TEXTSIZE[ty] or ty:match('CHAR$') and tonumber(args[1]) or nil
  if ty:match('CHAR$') or ty:match('TEXT$') or ty == 'ENUM' or ty == 'SET' then d.collation = c.type == 'JSON' and 'utf8mb4_bin' or c.collate or t.collate or 'utf8mb4_general_ci' end
  local def, first = c.default, c.default and c.default[1]
  if c.auto or (not def and notnull) then d.default = nil
  elseif not def or isW(first, 'NULL') then d.default = 'NULL'
  elseif first.t == 'w' and ({ CURRENT_TIMESTAMP = 1, NOW = 1, LOCALTIME = 1, LOCALTIMESTAMP = 1 })[first.u] then d.default = 'current_timestamp()'
  elseif first.t == 'w' and (first.u == 'TRUE' or first.u == 'FALSE') then d.default = first.u == 'TRUE' and '1' or '0'
  else
    local out = {}
    local parts = isP(first, '(') and slice(def, 2, #def - 1) or def
    for k, x in ipairs(parts) do
      out[#out + 1] = (x.ws and #out > 0 and ' ' or '') .. (x.t == 's' and quote(x.v) or x.t == 'w' and isP(parts[k + 1], '(') and x.v:lower() or x.v)
    end
    d.default = table.concat(out)
    if d.precision and #def == 1 then d.default = ty == 'DECIMAL' and tonumber(first.v) and ('%.' .. d.scale .. 'f'):format(tonumber(first.v)) or first.v
    elseif not d.precision and first.t == 'n' then d.default = quote(d.default) end
  end
  d.extra = c.auto and 'auto_increment' or c.onupdate and 'on update current_timestamp()' or c.generated and (c.stored and 'STORED GENERATED' or 'VIRTUAL GENERATED') or ''
  return d
end

function M:refreshSchema()
  if not self.schemaDirty then return end
  self.schemaDirty = false
  self:sql([[
    DROP TABLE IF EXISTS information_schema.TABLES; DROP TABLE IF EXISTS information_schema.COLUMNS; DROP TABLE IF EXISTS information_schema.STATISTICS;
    DROP TABLE IF EXISTS information_schema.KEY_COLUMN_USAGE; DROP TABLE IF EXISTS information_schema.TABLE_CONSTRAINTS;
    CREATE TABLE information_schema.TABLES (TABLE_SCHEMA TEXT COLLATE NOCASE, TABLE_NAME TEXT COLLATE NOCASE, TABLE_TYPE TEXT, ENGINE TEXT, TABLE_COLLATION TEXT);
    CREATE TABLE information_schema.COLUMNS (TABLE_SCHEMA TEXT COLLATE NOCASE, TABLE_NAME TEXT COLLATE NOCASE, COLUMN_NAME TEXT COLLATE NOCASE, ORDINAL_POSITION INTEGER,
      COLUMN_DEFAULT TEXT, IS_NULLABLE TEXT, DATA_TYPE TEXT COLLATE NOCASE, CHARACTER_MAXIMUM_LENGTH INTEGER, COLUMN_TYPE TEXT COLLATE NOCASE, COLUMN_KEY TEXT, EXTRA TEXT,
      NUMERIC_PRECISION INTEGER, NUMERIC_SCALE INTEGER, COLLATION_NAME TEXT, CHARACTER_SET_NAME TEXT);
    CREATE TABLE information_schema.STATISTICS (TABLE_SCHEMA TEXT COLLATE NOCASE, TABLE_NAME TEXT COLLATE NOCASE, NON_UNIQUE INTEGER, INDEX_NAME TEXT COLLATE NOCASE,
      SEQ_IN_INDEX INTEGER, COLUMN_NAME TEXT COLLATE NOCASE, SUB_PART INTEGER, INDEX_TYPE TEXT);
    CREATE TABLE information_schema.KEY_COLUMN_USAGE (CONSTRAINT_NAME TEXT COLLATE NOCASE, TABLE_SCHEMA TEXT COLLATE NOCASE, TABLE_NAME TEXT COLLATE NOCASE,
      COLUMN_NAME TEXT COLLATE NOCASE, REFERENCED_TABLE_NAME TEXT COLLATE NOCASE, REFERENCED_COLUMN_NAME TEXT COLLATE NOCASE);
    CREATE TABLE information_schema.TABLE_CONSTRAINTS (CONSTRAINT_SCHEMA TEXT COLLATE NOCASE, CONSTRAINT_NAME TEXT COLLATE NOCASE, TABLE_SCHEMA TEXT COLLATE NOCASE,
      TABLE_NAME TEXT COLLATE NOCASE, CONSTRAINT_TYPE TEXT COLLATE NOCASE)]])
  for _, t in pairs(self.tables) do
    self:sql('INSERT INTO information_schema.TABLES VALUES (?1, ?2, ?3, ?4, ?5)', { 'fivem', t.name, 'BASE TABLE', 'InnoDB', t.collate or 'utf8mb4_general_ci' })
    local key = {}
    for k, n in ipairs(t.pk or {}) do
      key[n:lower()] = 'PRI'
      self:sql("INSERT INTO information_schema.STATISTICS VALUES (?1, ?2, 0, ?3, ?4, ?5, ?6, 'BTREE')", { 'fivem', t.name, 'PRIMARY', k, n, t.pkSub and t.pkSub[k] or M.null })
    end
    if t.pk then self:sql('INSERT INTO information_schema.TABLE_CONSTRAINTS VALUES (?1, ?2, ?1, ?3, ?4)', { 'fivem', 'PRIMARY', t.name, 'PRIMARY KEY' }) end
    local keys = {} -- the unique ones first, as InnoDB sorts them
    for _, k in ipairs(t.keys) do if k.unique then keys[#keys + 1] = k end end
    for _, k in ipairs(t.keys) do if not k.unique then keys[#keys + 1] = k end end
    for _, f in ipairs(t.fks) do -- InnoDB adds an index for a foreign key that has none
      local has = t.pk and t.pk[1]:lower() == f.cols[1]:lower()
      for _, k in ipairs(keys) do has = has or k.cols[1]:lower() == f.cols[1]:lower() end
      if not has then keys[#keys + 1] = { name = f.name or f.cols[1], cols = f.cols } end
    end
    for _, k in ipairs(t.pk and {} or keys) do -- without a primary key, the first unique key that takes no NULL stands in for it
      local full = k.unique
      for _, n in ipairs(k.cols) do full = full and column(t, n).notnull end
      if full then
        for _, n in ipairs(k.cols) do key[n:lower()] = 'PRI' end
        break
      end
    end
    for _, k in ipairs(keys) do
      key[k.cols[1]:lower()] = key[k.cols[1]:lower()] or (k.unique and #k.cols == 1 and 'UNI' or 'MUL')
      for s, n in ipairs(k.cols) do
        self:sql("INSERT INTO information_schema.STATISTICS VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, 'BTREE')", { 'fivem', t.name, k.unique and 0 or 1, k.name, s, n, k.sub and k.sub[s] or M.null })
      end
      if k.unique then self:sql('INSERT INTO information_schema.TABLE_CONSTRAINTS VALUES (?1, ?2, ?1, ?3, ?4)', { 'fivem', k.name, t.name, 'UNIQUE' }) end
    end
    for number, f in ipairs(t.fks) do
      local label = f.name or t.name .. '_ibfk_' .. number
      self:sql('INSERT INTO information_schema.TABLE_CONSTRAINTS VALUES (?1, ?2, ?1, ?3, ?4)', { 'fivem', label, t.name, 'FOREIGN KEY' })
      for s, n in ipairs(f.cols) do self:sql('INSERT INTO information_schema.KEY_COLUMN_USAGE VALUES (?1, ?2, ?3, ?4, ?5, ?6)', { label, 'fivem', t.name, n, f.ref, f.refCols[s] }) end
    end
    for k, c in ipairs(t.cols) do
      local notnull = c.notnull or c.auto or key[c.name:lower()] == 'PRI'
      local d = describe(c, notnull, t)
      local function o(v) if v == nil then return M.null end return v end
      self:sql('INSERT INTO information_schema.COLUMNS VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15)', { 'fivem', t.name, c.name, k,
        o(d.default), notnull and 'NO' or 'YES', d.type, o(d.length), d.full, key[c.name:lower()] or '', d.extra,
        o(d.precision), o(d.scale), o(d.collation), o(d.collation and d.collation:match('^[^_]+')) })
    end
  end
end

function M:show(list)
  self.schemaDirty = self.schemaDirty ~= false
  self:refreshSchema()
  local i = 2
  if isW(list[1], 'DESCRIBE') or isW(list[1], 'DESC') or isW(list[1], 'EXPLAIN') then list = append({ word('SHOW'), word('COLUMNS'), word('FROM') }, slice(list, 2)) end
  if isW(list[i], 'FULL') then i = i + 1 end
  local what = list[i].u
  local like, where = findWord(list, { LIKE = true }), findWord(list, { WHERE = true })
  local from = findWord(list, { FROM = true, IN = true })
  local tail = {}
  local sel
  if what == 'TABLES' then
    sel = 'SELECT TABLE_NAME AS "Tables_in_fivem" FROM information_schema.TABLES'
    if like then tail = append({ raw('WHERE TABLE_NAME LIKE') }, slice(list, like + 1)) end
  elseif what == 'COLUMNS' or what == 'FIELDS' then
    local n = tableName(list, from + 1)
    self:table(n)
    self:refreshSchema()
    sel = [[SELECT * FROM (SELECT COLUMN_NAME AS "Field", COLUMN_TYPE AS "Type", IS_NULLABLE AS "Null", COLUMN_KEY AS "Key",
        CASE WHEN COLUMN_DEFAULT = 'NULL' THEN NULL WHEN COLUMN_DEFAULT LIKE '''%''' THEN replace(substr(COLUMN_DEFAULT, 2, length(COLUMN_DEFAULT) - 2), '''''', '''') ELSE COLUMN_DEFAULT END AS "Default", EXTRA AS "Extra"
      FROM information_schema.COLUMNS WHERE TABLE_NAME = ]] .. quote(n) .. ' ORDER BY ORDINAL_POSITION)'
    if like then tail = append({ raw('WHERE "Field" LIKE') }, slice(list, like + 1)) elseif where then tail = slice(list, where) end
  elseif what == 'INDEX' or what == 'INDEXES' or what == 'KEYS' then
    sel = [[SELECT * FROM (SELECT TABLE_NAME AS "Table", NON_UNIQUE AS "Non_unique", INDEX_NAME AS "Key_name", SEQ_IN_INDEX AS "Seq_in_index", COLUMN_NAME AS "Column_name"
      FROM information_schema.STATISTICS WHERE TABLE_NAME = ]] .. quote((tableName(list, from + 1))) .. ')'
    if where then tail = slice(list, where) end
  else
    fail('SHOW ' .. tostring(what) .. ' is not simulated')
  end
  local binds = {}
  local sql = sel .. ' ' .. render(expr(self, tail), binds)
  return { kind = 'rows', data = self:sql(sql, binds) }
end
