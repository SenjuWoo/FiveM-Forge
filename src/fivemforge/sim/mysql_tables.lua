-- The model of the tables: columns, keys, checks, and the way of a CREATE or ALTER into SQLite.
local M, own = ...
local set, fail, syntax, word, punct, ident, isP, isW, isName =
  own.set, own.fail, own.syntax, own.word, own.punct, own.ident, own.isP, own.isW, own.isName
local quote, qi, render, close, slice, append, split, expr =
  own.quote, own.qi, own.render, own.close, own.slice, own.append, own.split, own.expr

-- ---- table model ---------------------------------------------------------------------------------------------------
local INTS = { TINYINT = 8, SMALLINT = 16, MEDIUMINT = 24, INT = 32, INTEGER = 32, BIGINT = 64 }
local TIMES = set 'DATETIME TIMESTAMP DATE'
local TEXTS = set 'CHAR VARCHAR TINYTEXT TEXT MEDIUMTEXT LONGTEXT ENUM SET JSON'
local TEXT_MAX = { TINYTEXT = 255, TEXT = 65535, MEDIUMTEXT = 16777215 }

-- the words MariaDB 11.8 takes as a name only in backticks: every word of information_schema.KEYWORDS was tried
local RESERVED = set [[
  ACCESSIBLE ADD ALL ALTER ANALYZE AND AS ASC ASENSITIVE BEFORE BETWEEN BIGINT BINARY BLOB BOTH BY CALL CASCADE CASE CHANGE CHAR CHARACTER CHECK
  COLLATE COLUMN CONDITION CONSTRAINT CONTINUE CONVERT CREATE CROSS CURRENT_DATE CURRENT_ROLE CURRENT_TIME CURRENT_TIMESTAMP CURRENT_USER CURSOR
  DATABASES DAY_HOUR DAY_MICROSECOND DAY_MINUTE DAY_SECOND DEC DECIMAL DECLARE DEFAULT DELAYED DELETE DELETE_DOMAIN_ID DESC DESCRIBE DETERMINISTIC
  DISTINCT DISTINCTROW DIV DOUBLE DO_DOMAIN_IDS DROP DUAL EACH ELSE ELSEIF ENCLOSED ESCAPED EXCEPT EXISTS EXIT EXPLAIN FALSE FETCH FLOAT FLOAT4
  FLOAT8 FOR FORCE FOREIGN FROM FULLTEXT GRANT GROUP HAVING HIGH_PRIORITY HOUR_MICROSECOND HOUR_MINUTE HOUR_SECOND IF IGNORE IGNORE_DOMAIN_IDS IN
  INDEX INFILE INNER INOUT INSENSITIVE INSERT INT INT1 INT2 INT3 INT4 INT8 INTEGER INTERSECT INTERVAL INTO IS ITERATE JOIN KEY KEYS KILL LEADING
  LEAVE LEFT LIKE LIMIT LINEAR LINES LOAD LOCALTIME LOCALTIMESTAMP LOCK LONG LONGBLOB LONGTEXT LOOP LOW_PRIORITY MASTER_DEMOTE_TO_REPLICA
  MASTER_DEMOTE_TO_SLAVE MATCH MAXVALUE MEDIUMBLOB MEDIUMINT MEDIUMTEXT MIDDLEINT MINUTE_MICROSECOND MINUTE_SECOND MOD MODIFIES NATURAL NOT
  NO_WRITE_TO_BINLOG NULL NUMERIC OFFSET ON OPTIMIZE OPTIONALLY OR ORDER OUT OUTER OUTFILE OVER PAGE_CHECKSUM PARSE_VCOL_EXPR PARTITION PORTION
  PRECISION PRIMARY PROCEDURE PURGE RANGE READ READS READ_WRITE REAL RECURSIVE REFERENCES REF_SYSTEM_ID REGEXP RELEASE RENAME REPEAT REPLACE
  REQUIRE RESIGNAL RESTRICT RETURN RETURNING REVOKE RIGHT RLIKE ROWS SCHEMAS SECOND_MICROSECOND SELECT SENSITIVE SEPARATOR SET SHOW SIGNAL SMALLINT
  SPATIAL SPECIFIC SQL SQLEXCEPTION SQLSTATE SQLWARNING SQL_AFTER_GTIDS SQL_BEFORE_GTIDS SQL_BIG_RESULT SQL_CALC_FOUND_ROWS SQL_SMALL_RESULT SSL
  STARTING STATS_AUTO_RECALC STATS_PERSISTENT STATS_SAMPLE_PAGES STRAIGHT_JOIN TABLE TERMINATED THEN TINYBLOB TINYINT TINYTEXT TO TRAILING TRIGGER
  TRUE UNDO UNION UNIQUE UNLOCK UNSIGNED UPDATE USAGE USE USING UTC_DATE UTC_TIME UTC_TIMESTAMP VALUES VARBINARY VARCHAR VARCHARACTER VARYING
  VECTOR WHEN WHERE WHILE WITH WRITE XOR YEAR_MONTH ZEROFILL]]

local TYPES = set [[TINYINT SMALLINT MEDIUMINT INT INTEGER BIGINT INT1 INT2 INT3 INT4 INT8 MIDDLEINT DECIMAL FIXED FLOAT FLOAT4 FLOAT8 DOUBLE REAL BIT SERIAL DATE TIME
  DATETIME TIMESTAMP YEAR CHAR CHARACTER VARCHAR VARCHARACTER VARCHAR2 NCHAR NVARCHAR NATIONAL BINARY VARBINARY TINYTEXT TEXT MEDIUMTEXT LONGTEXT LONG CLOB TINYBLOB BLOB
  MEDIUMBLOB LONGBLOB RAW ENUM SET JSON UUID INET4 INET6 VECTOR XMLTYPE GEOMETRY POINT LINESTRING POLYGON MULTIPOINT MULTILINESTRING MULTIPOLYGON GEOMETRYCOLLECTION]]
local SIZED = set 'VARCHAR VARBINARY ENUM SET' -- a syntax error without (...)

local function name(tok)
  if not isName(tok) then syntax('a name is expected near ' .. (tok and tostring(tok.v) or 'the end')) end
  if tok.t == 'w' and RESERVED[tok.u] then syntax(("'%s' is a reserved word, as a name it needs backticks"):format(tok.v)) end
  return tok.v
end

-- a table name, with or without a schema in front; returns it and the next index
local function tableName(list, i)
  local n = name(list[i])
  if isP(list[i + 1], '.') then return isName(list[i + 2]) and list[i + 2].v or name(list[i + 2]), i + 3, n end
  return n, i + 1
end

local function names(list) -- inside (...): column names, prefix lengths and order dropped
  local out = {}
  for _, part in ipairs(split(list, ',')) do out[#out + 1] = name(part[1]) end
  return out
end

local function parseColumn(list, i, db)
  local c = { name = name(list[i]) }
  local ty = list[i + 1]
  if not ty or ty.t ~= 'w' then syntax('column ' .. c.name .. ' has no type') end
  c.type = ty.u
  i = i + 2
  if c.type == 'DOUBLE' and isW(list[i], 'PRECISION') then i = i + 1 end
  if c.type == 'BOOL' or c.type == 'BOOLEAN' then c.type, c.args = 'TINYINT', { { t = 'n', v = '1' } } end
  if c.type == 'NUMERIC' or c.type == 'DEC' then c.type = 'DECIMAL' end
  if not TYPES[c.type] then fail(("Unknown data type: '%s'"):format(ty.v)) end
  if SIZED[c.type] and not isP(list[i], '(') then syntax(("%s needs a length or values in parentheses"):format(c.type)) end
  if isP(list[i], '(') then
    local e = close(list, i)
    c.args = {}
    for _, p in ipairs(split(slice(list, i + 1, e - 1), ',')) do c.args[#c.args + 1] = p[1] end
    i = e + 1
  end
  while list[i] do
    local u, nxt = list[i].u, list[i + 1]
    if u == 'UNSIGNED' then c.unsigned = true i = i + 1
    elseif u == 'ZEROFILL' or u == 'SIGNED' or u == 'INVISIBLE' or u == 'VISIBLE' or u == 'BINARY' then i = i + 1
    elseif u == 'CHARACTER' then c.charset = list[i + 2].v i = i + 3
    elseif u == 'CHARSET' then c.charset = nxt.v i = i + 2
    elseif u == 'COLLATE' then
      c.collate = nxt.v
      i = i + 2
      if isP(list[i], '=') then c.collate = list[i + 1].v i = i + 2 end
    elseif u == 'NOT' then c.notnull = true i = i + 2
    elseif u == 'NULL' then c.null = true i = i + 1
    elseif u == 'AUTO_INCREMENT' then c.auto = true i = i + 1
    elseif u == 'PRIMARY' then c.pk = true i = i + 2
    elseif u == 'UNIQUE' then c.unique = true i = i + 1 if isW(list[i], 'KEY') then i = i + 1 end
    elseif u == 'KEY' then c.pk = true i = i + 1
    elseif u == 'COMMENT' then i = i + 2
    elseif u == 'DEFAULT' then
      local k = i + 1
      if isP(list[k], '(') then k = close(list, k)
      elseif isP(list[k], '-') or isP(list[k], '+') then k = k + 1
      elseif isP(list[k + 1], '(') then k = close(list, k + 1) end
      c.default = slice(list, i + 1, k)
      i = k + 1
    elseif u == 'ON' and isW(nxt, 'UPDATE') then
      c.onupdate = true
      i = i + 3
      if isP(list[i], '(') then i = close(list, i) + 1 end
    elseif u == 'GENERATED' or u == 'AS' then
      while not isP(list[i], '(') do i = i + 1 end
      local e = close(list, i)
      c.generated = slice(list, i, e)
      i = e + 1
      if isW(list[i], 'VIRTUAL') or isW(list[i], 'STORED') or isW(list[i], 'PERSISTENT') then c.stored = not isW(list[i], 'VIRTUAL') i = i + 1 end
    elseif u == 'CHECK' then
      local e = close(list, i + 1)
      c.check = slice(list, i + 1, e)
      i = e + 1
    elseif u == 'REFERENCES' then
      c.refs = slice(list, i)
      i = #list + 1
    elseif u == 'FIRST' then c.first = true i = i + 1
    elseif u == 'AFTER' then c.after = name(nxt) i = i + 2
    elseif u == 'CONSTRAINT' then i = i + 2
    else syntax(("column %s: '%s' is not understood, is a comma missing in front of it?"):format(c.name, tostring(list[i].v))) end
  end
  return c
end

local KEYWORDS = set 'PRIMARY UNIQUE KEY INDEX CONSTRAINT FOREIGN FULLTEXT SPATIAL CHECK'

-- a key without a name gets the one of its first column, with _2, _3 behind it when that is taken
local function addKey(t, key, label)
  local function taken(n) for _, k in ipairs(t.keys) do if k.name:lower() == n:lower() then return true end end end
  if label and taken(label) then fail(("Duplicate key name '%s'"):format(label)) end
  key.name = label or key.cols[1]
  local n = 2
  while not label and taken(key.name) do key.name = key.cols[1] .. '_' .. n n = n + 1 end
  t.keys[#t.keys + 1] = key
end

local function uniqueColumn(t, c) -- UNIQUE behind a column
  if c.unique then addKey(t, { cols = { c.name }, unique = true }) end
  c.unique = nil
end

local function primary(t, cols, sub)
  if t.pk then fail('Multiple primary key defined') end
  t.pk, t.pkSub = cols, sub
end

-- one element of CREATE TABLE (...) or the part after ALTER TABLE ... ADD that is a key or constraint
local function parseKey(list, t)
  local i, cname = 1, nil
  if isW(list[1], 'CONSTRAINT') then
    i = 2
    if not (list[2].t == 'w' and KEYWORDS[list[2].u]) then cname = list[2].v i = 3 end
  end
  local u = list[i].u
  local open = i
  while list[open] and not isP(list[open], '(') do open = open + 1 end
  if not list[open] then fail('a key has no column list') end
  local e = close(list, open)
  local inner = slice(list, open + 1, e - 1)
  local sub = {} -- prefix lengths, as in KEY (`text`(20))
  for k, p in ipairs(split(inner, ',')) do sub[k] = isP(p[2], '(') and p[3].t == 'n' and tonumber(p[3].v) or nil end
  local label = cname
  if not label and u ~= 'PRIMARY' and u ~= 'FOREIGN' and u ~= 'CHECK' then
    for k = i + 1, open - 1 do if not (list[k].t == 'w' and set('KEY INDEX IF NOT EXISTS USING BTREE HASH')[list[k].u]) then label = list[k].v end end
  end
  if u == 'PRIMARY' then primary(t, names(inner), sub)
  elseif u == 'UNIQUE' then addKey(t, { cols = names(inner), unique = true, sub = sub }, label)
  elseif u == 'KEY' or u == 'INDEX' or u == 'FULLTEXT' or u == 'SPATIAL' then
    local cols = {}
    for _, p in ipairs(split(inner, ',')) do cols[#cols + 1] = isP(p[1], '(') and '(expression)' or name(p[1]) end
    addKey(t, { cols = cols, sub = sub, words = u == 'FULLTEXT' or u == 'SPATIAL' or nil }, label)
  elseif u == 'CHECK' then t.checks[#t.checks + 1] = { name = cname, expr = inner }
  elseif u == 'FOREIGN' then
    local r = slice(list, e + 1)
    local ref, at = tableName(r, 2)
    local re = close(r, at)
    local actions, tail = {}, slice(r, re + 1)
    for k = 1, #tail do
      if isW(tail[k], 'ON') then
        local act = tail[k + 2].u
        if act == 'SET' or act == 'NO' then act = act .. ' ' .. tail[k + 3].u end
        actions[tail[k + 1].u] = act
      end
    end
    t.fks[#t.fks + 1] = { name = cname, cols = names(inner), ref = ref, refCols = names(slice(r, at + 1, re - 1)), del = actions.DELETE, upd = actions.UPDATE }
  end
end

local function column(t, n) for k, c in ipairs(t.cols) do if c.name:lower() == n:lower() then return c, k end end end

local function typeText(c)
  if #(c.args or {}) == 0 then return c.type end
  local a = {}
  for _, x in ipairs(c.args) do a[#a + 1] = x.t == 's' and quote(x.v) or x.v end
  return c.type .. '(' .. table.concat(a, ',') .. ')'
end

local function implicit(c) -- the value MySQL fills in for a NOT NULL column added to rows that exist
  if INTS[c.type] or set('FLOAT DOUBLE DECIMAL BIT')[c.type] then return '0' end
  if TIMES[c.type] then return "'0000-00-00 00:00:00'" end
  if c.type == 'ENUM' and c.args then return quote(c.args[1].v) end
  return "''"
end

function M:columnSql(t, c)
  local id = qi(c.name)
  if c.auto then return id .. ' INTEGER PRIMARY KEY AUTOINCREMENT' end
  local isPk = false
  for _, n in ipairs(t.pk or {}) do if n:lower() == c.name:lower() then isPk = true end end
  local ty = c.type
  if ty == 'ENUM' or ty == 'SET' or ty == 'JSON' then ty = ty .. '_TEXT'
  elseif c.args and c.args[1] and c.args[1].t == 'n' then ty = typeText(c) end
  local out = { id, ty }
  if c.generated then
    out[#out + 1] = 'GENERATED ALWAYS AS ' .. render(expr(self, c.generated, true), {}) .. (c.stored and ' STORED' or ' VIRTUAL')
    return table.concat(out, ' ')
  end
  if TEXTS[c.type] and not (c.collate or t.collate or ''):lower():find('_bin$') then out[#out + 1] = 'COLLATE NOCASE' end
  if c.notnull or isPk then out[#out + 1] = 'NOT NULL' end
  if c.default and not (isW(c.default[1], 'NULL')) then
    local d = render(expr(self, c.default), {})
    out[#out + 1] = 'DEFAULT ' .. ((c.default[1].t == 's' or c.default[1].t == 'n') and #c.default == 1 and d or '(' .. d .. ')')
  end
  local function check(kind, cond) out[#out + 1] = ('CONSTRAINT %s CHECK (%s IS NULL OR %s)'):format(qi('ff:' .. kind .. ':' .. c.name), id, cond) end
  local n = c.args and c.args[1] and c.args[1].t == 'n' and tonumber(c.args[1].v)
  if c.type == 'VARCHAR' or c.type == 'CHAR' then check('long', ('length(%s) <= %d'):format(id, n or 1))
  elseif TEXT_MAX[c.type] then check('long', ('length(CAST(%s AS BLOB)) <= %d'):format(id, TEXT_MAX[c.type]))
  elseif INTS[c.type] then
    check('int', ("typeof(%s) <> 'text'"):format(id))
    local bits = INTS[c.type]
    if bits < 64 then
      local lo, hi = c.unsigned and 0 or -(1 << (bits - 1)), c.unsigned and (1 << bits) - 1 or (1 << (bits - 1)) - 1
      check('range', ('%s BETWEEN %d AND %d'):format(id, lo, hi))
    elseif c.unsigned then check('range', id .. ' >= 0') end
  elseif c.type == 'DECIMAL' or c.type == 'FLOAT' or c.type == 'DOUBLE' then
    check('num', ("typeof(%s) <> 'text'"):format(id))
    if c.unsigned then check('range', id .. ' >= 0') end
  elseif TIMES[c.type] then check('date', ("typeof(%s) IN ('text', 'integer') AND ff_isdate(%s)"):format(id, id)) -- SQLite stores '20240101' as a number
  elseif c.type == 'ENUM' then
    local v = {}
    for _, a in ipairs(c.args or {}) do v[#v + 1] = quote(a.v) end
    check('enum', id .. ' IN (' .. table.concat(v, ', ') .. ')')
  elseif c.type == 'JSON' then check('json', 'json_valid(' .. id .. ')') end
  if c.check then out[#out + 1] = 'CHECK ' .. render(expr(self, c.check), {}) end
  return table.concat(out, ' ')
end

function M:tableSql(t, as)
  local parts, auto = {}, nil
  for _, c in ipairs(t.cols) do
    if c.pk then primary(t, { c.name }) c.pk = nil end
    uniqueColumn(t, c)
    if c.refs then parseKey(append({ word('FOREIGN'), word('KEY'), punct('('), ident(c.name), punct(')') }, c.refs), t) c.refs = nil end
    if c.auto then auto = c end
  end
  self:judge(t)
  for _, c in ipairs(t.cols) do parts[#parts + 1] = self:columnSql(t, c) end
  local function list(cols)
    local o = {}
    for _, n in ipairs(cols) do
      if not column(t, n) then fail(("Key column '%s' doesn't exist in table"):format(n)) end
      o[#o + 1] = qi(n)
    end
    return '(' .. table.concat(o, ', ') .. ')'
  end
  if t.pk then
    if not auto then parts[#parts + 1] = 'PRIMARY KEY ' .. list(t.pk)
    elseif not (#t.pk == 1 and t.pk[1]:lower() == auto.name:lower()) then parts[#parts + 1] = 'UNIQUE ' .. list(t.pk) end
  end
  for _, k in ipairs(t.keys) do if k.unique then parts[#parts + 1] = 'UNIQUE ' .. list(k.cols) end end
  for _, c in ipairs(t.checks) do parts[#parts + 1] = 'CHECK (' .. render(expr(self, c.expr), {}) .. ')' end
  for _, f in ipairs(t.fks) do
    local refs = {}
    for _, n in ipairs(f.refCols) do refs[#refs + 1] = qi(n) end
    parts[#parts + 1] = ('FOREIGN KEY %s REFERENCES %s (%s)%s%s'):format(list(f.cols), qi(f.ref), table.concat(refs, ', '),
      f.del and ' ON DELETE ' .. f.del or '', f.upd and ' ON UPDATE ' .. f.upd or '')
  end
  return ('CREATE TABLE %s (%s)'):format(qi(as or t.name), table.concat(parts, ', '))
end

function M:triggers(t)
  for _, c in ipairs(t.cols) do
    if c.onupdate then
      self:sql(('CREATE TRIGGER IF NOT EXISTS %s AFTER UPDATE ON %s FOR EACH ROW WHEN NEW.%s IS OLD.%s BEGIN UPDATE %s SET %s = ff_now() WHERE rowid = NEW.rowid; END'):format(
        qi('ff_touch_' .. t.name .. '_' .. c.name), qi(t.name), qi(c.name), qi(c.name), qi(t.name), qi(c.name)))
    end
  end
end

function M:table(n, missing)
  local t = self.tables[n:lower()]
  if not t and self.onMissingTable and self.onMissingTable(n) then t = self.tables[n:lower()] end
  if not t and not missing then fail(("Table 'fivem.%s' doesn't exist"):format(n)) end
  return t
end

local function hasAuto(t) for _, c in ipairs(t and t.cols or {}) do if c.auto then return c end end end

function M:rebuild(t, old, map)
  self:sql('PRAGMA foreign_keys = OFF; PRAGMA legacy_alter_table = ON')
  local tmp = 'ff_rebuild_' .. t.name
  self:sql(self:tableSql(t, tmp))
  local to, from = {}, {}
  for _, c in ipairs(t.cols) do
    local src = map[c.name:lower()]
    if not c.generated then
      if src then to[#to + 1], from[#from + 1] = qi(c.name), c.notnull and not c.auto and ('coalesce(%s, %s)'):format(qi(src), implicit(c)) or qi(src)
      elseif c.notnull and not c.default and not c.auto then to[#to + 1], from[#from + 1] = qi(c.name), implicit(c) end
    end
  end
  if #to > 0 then self:sql(('INSERT INTO %s (%s) SELECT %s FROM %s'):format(qi(tmp), table.concat(to, ', '), table.concat(from, ', '), qi(old))) end
  if hasAuto(t) then -- the next number survives, also in an empty table made with AUTO_INCREMENT=100
    self:sql(('DELETE FROM sqlite_sequence WHERE name = %s; INSERT INTO sqlite_sequence (name, seq) SELECT %s, seq FROM sqlite_sequence WHERE name = %s'):format(quote(tmp), quote(tmp), quote(old)))
  end
  self:sql(('DROP TABLE %s; ALTER TABLE %s RENAME TO %s'):format(qi(old), qi(tmp), qi(t.name)))
  self:sql('PRAGMA legacy_alter_table = OFF')
  self:setLoose(self.loose)
  self:triggers(t)
  self.schemaDirty = true
end

function M:createTable(list, i, temp)
  local soft = false
  if isW(list[i], 'IF') then soft = true i = i + 3 end
  local n
  n, i = tableName(list, i)
  if self.tables[n:lower()] then
    if soft then return end
    fail(("Table '%s' already exists"):format(n))
  end
  if isW(list[i], 'LIKE') then
    local src = self:table((tableName(list, i + 1)))
    local t = { name = n, cols = src.cols, pk = src.pk, pkSub = src.pkSub, keys = src.keys, fks = {}, checks = src.checks, collate = src.collate, charset = src.charset }
    self:sql(self:tableSql(t))
    self.tables[n:lower()] = t
    return
  end
  if not isP(list[i], '(') then fail('CREATE TABLE ... AS SELECT is not simulated') end
  local e = close(list, i)
  local t = { name = n, cols = {}, keys = {}, fks = {}, checks = {} }
  for _, part in ipairs(split(slice(list, i + 1, e - 1), ',')) do
    if #part == 0 then syntax("there is a comma without a column behind it") end
    if part[1].t == 'w' and KEYWORDS[part[1].u] then parseKey(part, t)
    else
      local c = parseColumn(part, 1)
      t.cols[#t.cols + 1] = c
      uniqueColumn(t, c)
    end
  end
  for k = e + 1, #list do
    if isW(list[k], 'CHARSET') or isW(list[k], 'SET') then t.charset = isP(list[k + 1], '=') and list[k + 2].v or list[k + 1].v end
    if isW(list[k], 'ENGINE') then t.engine = (isP(list[k + 1], '=') and list[k + 2].v or list[k + 1].v):upper() end
    if isW(list[k], 'COLLATE') then t.collate = isP(list[k + 1], '=') and list[k + 2].v or list[k + 1].v end
    if isW(list[k], 'AUTO_INCREMENT') then t.start = tonumber(isP(list[k + 1], '=') and list[k + 2].v or list[k + 1].v) end
  end
  self:sql(self:tableSql(t))
  if t.start and t.start > 1 then
    for _, c in ipairs(t.cols) do if c.auto then self:sql(('INSERT INTO sqlite_sequence (name, seq) VALUES (%s, %d)'):format(quote(t.name), t.start - 1)) end end
  end
  self.tables[n:lower()] = t
  self:triggers(t)
  self.schemaDirty = true
end

function M:alterTable(list)
  local i = 3
  if isW(list[i], 'IF') then i = i + 2 end
  local n
  n, i = tableName(list, i)
  local src = self:table(n)
  local t = { name = src.name, cols = {}, pk = src.pk, pkSub = src.pkSub, keys = {}, fks = {}, checks = src.checks, collate = src.collate, charset = src.charset, engine = src.engine }
  append(t.keys, src.keys) append(t.fks, src.fks)
  local map, changed = {}, false
  for _, c in ipairs(src.cols) do
    local copy = {}
    for k, v in pairs(c) do copy[k] = v end
    copy.first, copy.after = nil, nil
    t.cols[#t.cols + 1] = copy
    map[c.name:lower()] = c.name
  end
  local function place(c, at)
    if c.first then at = 1 elseif c.after then
      local _, k = column(t, c.after)
      if not k then fail(("Unknown column '%s' in '%s'"):format(c.after, t.name)) end
      at = k + 1
    end
    table.insert(t.cols, at or #t.cols + 1, c)
    if c.pk then primary(t, { c.name }) c.pk = nil end
  end
  local function drop(kind, label, soft)
    for k = #t[kind], 1, -1 do if (t[kind][k].name or ''):lower() == label:lower() then table.remove(t[kind], k) return end end
    if not soft then fail(("Can't DROP '%s'; check that column/key exists"):format(label)) end
  end
  for _, p in ipairs(split(slice(list, i), ',')) do
    local u, k = p[1] and p[1].u, 2
    if u == 'ADD' then
      changed = true
      if isW(p[k], 'COLUMN') then k = k + 1 end
      local soft = isW(p[k], 'IF')
      if soft then k = k + 3 end
      if isP(p[k], '(') then
        for _, d in ipairs(split(slice(p, k + 1, close(p, k) - 1), ',')) do place(parseColumn(d, 1)) end
      elseif p[k].t == 'w' and KEYWORDS[p[k].u] then
        local key = slice(p, k)
        if isW(key[2], 'IF') then key = append({ key[1] }, slice(key, 5)) elseif isW(key[3], 'IF') then key = append({ key[1], key[2] }, slice(key, 6)) end
        parseKey(key, t)
      else
        local c = parseColumn(p, k)
        if column(t, c.name) then
          if not soft then fail(("Duplicate column name '%s'"):format(c.name)) end
        else place(c) end
      end
    elseif u == 'DROP' then
      changed = true
      if isW(p[2], 'PRIMARY') then t.pk, t.pkSub = nil, nil
      elseif isW(p[2], 'INDEX') or isW(p[2], 'KEY') then local soft = isW(p[3], 'IF') drop('keys', name(p[soft and 5 or 3]), soft)
      elseif isW(p[2], 'FOREIGN') then local soft = isW(p[4], 'IF') drop('fks', name(p[soft and 6 or 4]), true)
      elseif isW(p[2], 'CONSTRAINT') then local label = name(p[isW(p[3], 'IF') and 5 or 3]) drop('fks', label, true) drop('keys', label, true)
      else
        if isW(p[k], 'COLUMN') then k = k + 1 end
        local soft = isW(p[k], 'IF')
        if soft then k = k + 2 end
        local _, at = column(t, name(p[k]))
        if at then table.remove(t.cols, at) elseif not soft then fail(("Can't DROP COLUMN `%s`; check that it exists"):format(p[k].v)) end
      end
    elseif u == 'MODIFY' or u == 'CHANGE' then
      changed = true
      if isW(p[k], 'COLUMN') then k = k + 1 end
      if isW(p[k], 'IF') then k = k + 2 end
      local old, at = column(t, name(p[k]))
      if not old then fail(("Unknown column '%s' in '%s'"):format(p[k].v, t.name)) end
      local c = parseColumn(p, u == 'CHANGE' and k + 1 or k)
      local origin = map[old.name:lower()]
      table.remove(t.cols, at)
      place(c, at)
      map[old.name:lower()] = nil
      map[c.name:lower()] = origin
      if c.name ~= old.name then
        for _, group in ipairs({ t.pk and { { cols = t.pk } } or {}, t.keys, t.fks }) do
          for _, g in ipairs(group) do for x, cn in ipairs(g.cols) do if cn:lower() == old.name:lower() then g.cols[x] = c.name end end end
        end
      end
    elseif u == 'RENAME' then
      if isW(p[2], 'COLUMN') then
        changed = true
        local c = column(t, name(p[3])) or fail(("Unknown column '%s' in '%s'"):format(p[3].v, t.name))
        map[p[5].v:lower()], map[c.name:lower()] = map[c.name:lower()], nil
        c.name = p[5].v
      elseif not isW(p[2], 'INDEX') and not isW(p[2], 'KEY') then
        local new = name(p[(isW(p[2], 'TO') or isW(p[2], 'AS')) and 3 or 2])
        changed = true
        self.tables[t.name:lower()] = nil
        t.name = new
      end
    elseif u == 'ALTER' then
      changed = true
      if isW(p[k], 'COLUMN') then k = k + 1 end
      local c = column(t, name(p[k])) or fail(("Unknown column '%s' in '%s'"):format(p[k].v, t.name))
      if isW(p[k + 1], 'SET') then c.default = slice(p, k + 3) else c.default = nil end
    elseif u == 'AUTO_INCREMENT' then
      local v = tonumber(isP(p[2], '=') and p[3].v or p[2].v)
      self:sql(('DELETE FROM sqlite_sequence WHERE name = %s; INSERT INTO sqlite_sequence (name, seq) VALUES (%s, %d)'):format(quote(t.name), quote(t.name), v - 1))
    elseif not set('ENGINE CONVERT DEFAULT CHARACTER CHARSET COLLATE COMMENT ORDER ROW_FORMAT FORCE ENABLE DISABLE')[u or ''] then
      fail(("ALTER TABLE ... %s is not simulated"):format(tostring(u)))
    end
  end
  if changed then
    self:keepLinks(src, t)
    self:rebuild(t, src.name, map)
    self.tables[t.name:lower()] = t
  end
end

-- ---- information_schema, SHOW, DESCRIBE ----------------------------------------------------------------------------
local WIDTH = { TINYINT = { 4, 3 }, SMALLINT = { 6, 5 }, MEDIUMINT = { 9, 8 }, INT = { 11, 10 }, BIGINT = { 20, 20 } }
local PRECISION = { TINYINT = 3, SMALLINT = 5, MEDIUMINT = 7, INT = 10, BIGINT = 19, FLOAT = 12, DOUBLE = 22 }
local TEXTSIZE = { TINYTEXT = 255, TEXT = 65535, MEDIUMTEXT = 16777215, LONGTEXT = 4294967295, TINYBLOB = 255, BLOB = 65535, MEDIUMBLOB = 16777215, LONGBLOB = 4294967295 }

own.INTS = INTS
own.TIMES = TIMES
own.RESERVED = RESERVED
own.name = name
own.tableName = tableName
own.column = column
own.hasAuto = hasAuto
own.WIDTH = WIDTH
own.PRECISION = PRECISION
own.TEXTSIZE = TEXTSIZE
