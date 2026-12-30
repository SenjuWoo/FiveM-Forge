-- SELECT, INSERT, UPDATE, DELETE and the rest, rewritten token by token.
local M, own = ...
local set, fail, syntax, word, punct, ident, raw, isP, isW, isName =
  own.set, own.fail, own.syntax, own.word, own.punct, own.ident, own.raw, own.isP, own.isW, own.isName
local quote, qi, render, close, slice, append, split, findWord =
  own.quote, own.qi, own.render, own.close, own.slice, own.append, own.split, own.findWord
local SAME, expr, name, tableName, column, hasAuto =
  own.SAME, own.expr, own.name, own.tableName, own.column, own.hasAuto

local CLAUSES = set 'WHERE ORDER LIMIT GROUP HAVING RETURNING'


function M:insert(list)
  local out, i = {}, 2
  local replace = isW(list[1], 'REPLACE')
  local ignore = false
  while list[i] and list[i].t == 'w' and set('LOW_PRIORITY HIGH_PRIORITY DELAYED IGNORE INTO')[list[i].u] do
    if list[i].u == 'IGNORE' then ignore = true end
    i = i + 1
  end
  local n
  n, i = tableName(list, i)
  local t = self:table(n)
  append(out, { word(replace and 'REPLACE' or ignore and 'INSERT OR IGNORE' or 'INSERT'), word('INTO'), ident(t.name) })
  local cols
  if isP(list[i], '(') and not isW(list[i + 1], 'SELECT') then
    local e = close(list, i)
    cols = {}
    local seen = {}
    for _, p in ipairs(split(slice(list, i + 1, e - 1), ',')) do
      if #p ~= 1 and not isP(p[2], '.') then syntax(("one column name is expected near '%s'"):format(p[1] and tostring(p[1].v) or ',')) end
      local n = #p == 1 and name(p[1]) or p[#p].v
      if seen[n:lower()] then fail(("Column '%s' specified twice"):format(n)) end
      seen[n:lower()] = true
      cols[#cols + 1] = n
    end
    i = e + 1
  end
  local dup = findWord(list, { DUPLICATE = true }, i)
  local bodyEnd = dup and dup - 2 or #list
  local ret = findWord(list, { RETURNING = true }, i)
  if ret and not dup then bodyEnd = ret - 1 end
  local alias
  if isW(list[i], 'SET') then
    cols = {}
    local vals = {}
    for _, p in ipairs(split(slice(list, i + 1, bodyEnd), ',')) do
      local eq = 1
      while not isP(p[eq], '=') do eq = eq + 1 end
      cols[#cols + 1] = p[eq - 1].v
      if #vals > 0 then vals[#vals + 1] = punct(',') end
      append(vals, slice(p, eq + 1))
    end
    list = append(append({ word('VALUES'), punct('(') }, vals), append({ punct(')') }, slice(list, bodyEnd + 1)))
    i, bodyEnd = 1, #vals + 3
    dup = findWord(list, { DUPLICATE = true })
  end
  if cols then
    out[#out + 1] = punct('(', true)
    for k, c in ipairs(cols) do
      if not column(t, c) then fail(("Unknown column '%s' in 'INSERT INTO'"):format(c)) end
      if k > 1 then out[#out + 1] = punct(',') end
      out[#out + 1] = ident(c)
    end
    out[#out + 1] = punct(')')
  end
  if isW(list[i], 'VALUES') or isW(list[i], 'VALUE') then
    out[#out + 1] = word('VALUES')
    i = i + 1
    local first, number = true, 0
    while isP(list[i], '(') or isW(list[i], 'ROW') do
      number = number + 1
      if isW(list[i], 'ROW') then i = i + 1 end
      local e = close(list, i)
      local row = split(slice(list, i + 1, e - 1), ',')
      local want = cols and #cols or #t.cols
      if #row ~= want and #row > 0 then fail(("Column count doesn't match value count at row %d"):format(number)) end
      if not first then out[#out + 1] = punct(',') end
      first = false
      out[#out + 1] = punct('(', true)
      if #row == 0 then
        for k, c in ipairs(t.cols) do row[k] = c.default or { word('NULL') } end
      end
      for k, v in ipairs(row) do
        if k > 1 then out[#out + 1] = punct(',') end
        if #v == 1 and isW(v[1], 'DEFAULT') then
          local c = cols and column(t, cols[k]) or t.cols[k]
          v = c.default or { word('NULL') }
        end
        append(out, expr(self, v))
      end
      out[#out + 1] = punct(')')
      i = e + 1
      if isP(list[i], '(') then syntax('a comma is missing between two rows of VALUES') end
      if not isP(list[i], ',') then break end
      i = i + 1
      if not isP(list[i], '(') and not isW(list[i], 'ROW') then syntax('there is a comma behind the last row of VALUES') end
    end
    if isW(list[i], 'AS') then alias = name(list[i + 1]) end
  else
    local body = slice(list, i, bodyEnd)
    append(out, expr(self, body))
    if dup and findWord(body, { FROM = true }) and not findWord(body, CLAUSES) then out[#out + 1] = raw('WHERE true') end
  end
  if dup then
    local sets = slice(list, dup + 3)
    local conv, k = {}, 1
    while k <= #sets do
      if isW(sets[k], 'VALUES') and isP(sets[k + 1], '(') then
        append(conv, { word('excluded'), punct('.'), { t = 'i', v = sets[k + 2].v } })
        k = k + 4
      elseif alias and isName(sets[k]) and sets[k].v == alias and isP(sets[k + 1], '.') then
        conv[#conv + 1] = word('excluded')
        k = k + 1
      else conv[#conv + 1] = sets[k] k = k + 1 end
    end
    local clean = {}
    for s, p in ipairs(split(conv, ',')) do
      if s > 1 then clean[#clean + 1] = punct(',') end
      while isP(p[2], '.') do p = slice(p, 3) end
      append(clean, p)
    end
    append(out, { raw('ON CONFLICT DO UPDATE SET') })
    append(out, expr(self, clean))
  elseif ret then append(out, expr(self, slice(list, ret))) end
  return out, t, dup and 'upsert' or replace and 'replace' or 'insert', ret and not dup
end

-- FROM/JOIN part of a multi-table UPDATE or DELETE: {table, alias, on, left}
local function joins(self, list)
  local parts, i = {}, 1
  while i <= #list do
    local left = false
    while list[i] and list[i].t == 'w' and set('INNER LEFT RIGHT CROSS OUTER JOIN')[list[i].u] do
      if list[i].u == 'LEFT' then left = true elseif list[i].u == 'RIGHT' then fail('RIGHT JOIN in UPDATE is not simulated') end
      i = i + 1
    end
    if isP(list[i], ',') then i = i + 1 end
    local p = { left = left }
    if isP(list[i], '(') then
      local e = close(list, i)
      p.sub = slice(list, i, e)
      i = e + 1
    else p.table, i = tableName(list, i) end
    if isW(list[i], 'AS') then i = i + 1 end
    if isName(list[i]) and not (list[i].t == 'w' and set('INNER LEFT RIGHT CROSS OUTER JOIN ON USING')[list[i].u]) then p.alias = list[i].v i = i + 1 end
    if isW(list[i], 'ON') then
      local e = (findWord(list, set('INNER LEFT RIGHT CROSS JOIN'), i) or #list + 1) - 1
      p.on = slice(list, i + 1, e)
      i = e + 1
    elseif isW(list[i], 'USING') then fail('JOIN ... USING in UPDATE is not simulated') end
    parts[#parts + 1] = p
  end
  return parts
end

local function source(p)
  local out = p.sub and { table.unpack(p.sub) } or { ident(p.table) }
  if p.alias then append(out, { word('AS'), ident(p.alias) }) end
  return out
end

-- ORDER BY / LIMIT on UPDATE and DELETE go through a rowid subquery
local function limited(self, t, tail)
  local cut = findWord(tail, { ORDER = true, LIMIT = true })
  if not cut then return expr(self, tail) end
  return append(append({ raw('WHERE rowid IN (SELECT rowid FROM ' .. qi(t) .. ' ') }, expr(self, tail)), { punct(')') })
end

function M:update(list)
  local i = 2
  while isW(list[i], 'IGNORE') or isW(list[i], 'LOW_PRIORITY') do i = i + 1 end
  local setAt = findWord(list, { SET = true }, i) or syntax("UPDATE needs SET")
  local parts = joins(self, slice(list, i, setAt - 1))
  local whereAt = findWord(list, set('WHERE ORDER LIMIT'), setAt + 1)
  local sets = split(slice(list, setAt + 1, whereAt and whereAt - 1), ',')
  local tail = whereAt and slice(list, whereAt) or {}
  local target = parts[1]
  -- the table that is written to is the one named in SET
  if #parts > 1 and isP(sets[1][2], '.') then
    for k, p in ipairs(parts) do if (p.alias or p.table or ''):lower() == sets[1][1].v:lower() then target = p table.remove(parts, k) table.insert(parts, 1, p) break end end
  end
  local t = self:table(target.table)
  local out = { word('UPDATE'), ident(t.name) }
  if target.alias then append(out, { word('AS'), ident(target.alias) }) end
  out[#out + 1] = word('SET')
  for k, p in ipairs(sets) do
    if k > 1 then out[#out + 1] = punct(',') end
    while isP(p[2], '.') do
      p = slice(p, 3)
      p[1] = ident(p[1].v) -- behind a dot every word is a name
    end
    if not column(t, name(p[1])) then fail(("Unknown column '%s' in 'SET'"):format(p[1].v)) end
    append(out, expr(self, p))
  end
  if #parts == 1 then
    if target.alias and findWord(tail, { ORDER = true, LIMIT = true }) then fail('UPDATE with an alias and LIMIT is not simulated') end
    append(out, limited(self, t.name, tail))
    return out, t, 'update'
  end
  out[#out + 1] = word('FROM')
  local on = {}
  for k = 2, #parts do
    local p = parts[k]
    if p.left then fail('UPDATE ... LEFT JOIN is not simulated; use an inner join or a subquery') end
    if k > 2 then out[#out + 1] = punct(',') end
    append(out, expr(self, source(p)))
    if p.on then
      if #on > 0 then on[#on + 1] = word('AND') end
      append(append(on, { punct('(', true) }), append(p.on, { punct(')') }))
    end
  end
  if target.on then
    if #on > 0 then on[#on + 1] = word('AND') end
    append(append(on, { punct('(', true) }), append(target.on, { punct(')') }))
  end
  if #tail > 0 then
    if not isW(tail[1], 'WHERE') then fail('ORDER BY or LIMIT on a multi-table UPDATE is not valid') end
    if #on > 0 then on[#on + 1] = word('AND') end
    append(append(on, { punct('(', true) }), append(slice(tail, 2), { punct(')') }))
  end
  if #on > 0 then append(append(out, { word('WHERE') }), expr(self, on)) end
  return out, t, 'update'
end

function M:delete(list)
  local i = 2
  while isW(list[i], 'IGNORE') or isW(list[i], 'QUICK') do i = i + 1 end
  if isW(list[i], 'FROM') then
    local n, k = tableName(list, i + 1)
    local using = findWord(list, { USING = true }, k)
    if using then fail('DELETE ... USING is not simulated') end
    local t = self:table(n)
    local out = { word('DELETE FROM'), ident(t.name) }
    if isW(list[k], 'AS') then k = k + 1 end
    if isName(list[k]) and not CLAUSES[list[k].u or ''] then append(out, { word('AS'), ident(list[k].v) }) k = k + 1 end
    append(out, limited(self, t.name, slice(list, k)))
    return out, t, 'delete'
  end
  -- DELETE a FROM a JOIN b ON ... WHERE ...
  local target = name(list[i])
  if not isW(list[i + 1], 'FROM') then fail('DELETE from several tables at once is not simulated') end
  local whereAt = findWord(list, CLAUSES, i + 2)
  local body = slice(list, i + 2, whereAt and whereAt - 1)
  local t
  for _, p in ipairs(joins(self, body)) do if (p.alias or p.table or ''):lower() == target:lower() or (p.table or ''):lower() == target:lower() then t = self:table(p.table) end end
  if not t then fail(("Unknown table '%s' in MULTI DELETE"):format(target)) end
  return append({ raw(('DELETE FROM %s WHERE rowid IN (SELECT %s.rowid FROM'):format(qi(t.name), qi(target))) },
    append(expr(self, slice(list, i + 2)), { punct(')') })), t, 'delete'
end

-- SUM and AVG of exact numbers are DECIMAL, which oxmysql hands over as text
function M:select(list)
  for i, tok in ipairs(list) do -- a new name is a name too: `AS undo` is a syntax error
    local after = list[i + 2]
    if isW(tok, 'AS') and isName(list[i + 1]) and not isW(list[i + 1], 'SELECT') and (not after or isP(after, ',') or isW(after, 'FROM')) then name(list[i + 1]) end
  end
  local from = findWord(list, { FROM = true }) or #list + 1
  self.cte = nil
  local start = findWord(list, { SELECT = true })
  if start == 1 and from > 2 then
    local out, first = { list[1] }, true
    local items = slice(list, 2, from - 1)
    if isW(items[1], 'DISTINCT') or isW(items[1], 'ALL') then out[#out + 1] = table.remove(items, 1) end
    for _, item in ipairs(split(items, ',')) do
      if not first then out[#out + 1] = punct(',') end
      first = false
      local fn = item[1] and item[1].u
      if (fn == 'SUM' or fn == 'AVG') and isP(item[2], '(') then
        local e = close(item, 2)
        local arg = item[e - 1]
        local real = false
        for _, t in pairs(self.tables) do local c = arg and isName(arg) and column(t, arg.v) if c and (c.type == 'FLOAT' or c.type == 'DOUBLE') then real = true end end
        local nxt = item[e + 1]
        if not real and (not nxt or isW(nxt, 'AS') or isName(nxt)) then
          append(out, { raw(fn == 'SUM' and 'ff_dec(' or 'ff_avg4(') })
          append(out, expr(self, slice(item, 1, e)))
          out[#out + 1] = punct(')')
          if nxt then append(out, slice(item, e + 1)) else append(out, { word('AS'), ident(render(slice(item, 1, e), {}):gsub('"', '`')) }) end
        else append(out, expr(self, item)) end
      else
        append(out, expr(self, item))
        -- keep the column name MySQL would report for a call that was renamed
        if isP(item[2], '(') and close(item, 2) == #item and not SAME[fn or ''] then append(out, { word('AS'), ident((render(item, {}):gsub('"', '`'))) }) end
      end
    end
    return append(out, expr(self, slice(list, from)))
  end
  if isW(list[1], 'WITH') then
    self.cte = {}
    for k, tok in ipairs(list) do if isName(tok) and (isW(list[k + 1], 'AS') and isP(list[k + 2], '(')) then self.cte[tok.v:upper()] = true end end
  end
  return expr(self, list)
end

local MESSAGES = {
  long = "Data too long for column '%s' at row 1", int = "Incorrect integer value for column '%s' at row 1", num = "Incorrect decimal value for column '%s' at row 1",
  range = "Out of range value for column '%s' at row 1", date = "Incorrect datetime value for column '%s' at row 1", enum = "Data truncated for column '%s' at row 1",
  json = "Invalid JSON text for column '%s' (CONSTRAINT failed)",
}
local function mysqlError(msg)
  local kind, col = msg:match('CHECK constraint failed: ff:(%a+):(.+)$')
  if kind then return MESSAGES[kind]:format(col) end
  local what = msg:match('^UNIQUE constraint failed: (.+)$')
  if what then return ("Duplicate entry for key '%s'"):format(what) end
  local nn = msg:match('^NOT NULL constraint failed: [^%.]+%.(.+)$')
  if nn then return ("Column '%s' cannot be null (no value and no default)"):format(nn) end
  if msg:find('^FOREIGN KEY constraint failed') then return 'Cannot add, update or delete a row: a foreign key constraint fails' end
  local tbl = msg:match('^no such table: (.+)$')
  if tbl then return ("Table 'fivem.%s' doesn't exist"):format((tbl:gsub('^main%.', ''))), tbl end
  local c = msg:match('^no such column: (.+)$')
  if c then return ("Unknown column '%s' in 'field list'"):format(c) end
  local near = msg:match('^near "(.-)": syntax error')
  if near then return ("You have an error in your SQL syntax; check the manual for the right syntax to use near '%s'"):format(near) end
end

function M:sql(sql, params)
  local p = params
  if p then
    p = {}
    for i, v in ipairs(params) do p[i] = v ~= M.null and v or nil end
  end
  local r, err = self.db:run(sql, p)
  if not r then
    local msg, missing = mysqlError(err)
    error({ sql = msg or err, sqlite = err, translated = sql, missing = missing }, 0)
  end
  return r
end

local UNQUOTED = set 'KEY KEYS CONDITION USAGE RELEASE READ WRITE LOAD TRIGGER PROCEDURE'

-- the statement that starts at list; returns { kind = rows|write|ok, ... }
function M:statement(list)
  local u = list[1].u
  if isP(list[1], '(') then u = 'SELECT' end
  if u == 'CREATE' then
    local i = 2
    if isW(list[i], 'OR') then i = i + 2 end
    if isW(list[i], 'TEMPORARY') then i = i + 1 end
    local w = list[i].u
    if w == 'TABLE' then self:createTable(list, i + 1)
    elseif w == 'INDEX' or w == 'UNIQUE' or w == 'FULLTEXT' then
      local on = findWord(list, { ON = true }, i)
      local n, k = tableName(list, on + 1)
      local label = list[on - 1].v
      local spec = append({ word(w == 'UNIQUE' and 'UNIQUE' or 'INDEX'), ident(label) }, slice(list, k))
      self:alterTable(append({ word('ALTER'), word('TABLE'), ident(n), word('ADD') }, spec))
    elseif w == 'DATABASE' or w == 'SCHEMA' or w == 'USER' then return { kind = 'ok' }
    elseif w == 'VIEW' or list[i + 1] and findWord(list, { VIEW = true }) then
      local v = findWord(list, { VIEW = true })
      self:sql('CREATE VIEW ' .. render(expr(self, slice(list, v + 1)), {}))
    else
      self.skipped[#self.skipped + 1] = 'CREATE ' .. tostring(w)
    end
    return { kind = 'ok' }
  elseif u == 'ALTER' then
    if isW(list[2], 'TABLE') then self:alterTable(list) end
    return { kind = 'ok' }
  elseif u == 'DROP' then
    if isW(list[2], 'TABLE') then
      local soft = isW(list[3], 'IF')
      for _, p in ipairs(split(slice(list, soft and 5 or 3), ',')) do
        local n = tableName(p, 1)
        if self.tables[n:lower()] then
          local used = not self.loose and self:linksTo(self.tables[n:lower()])[1]
          if used then fail('Cannot delete or update a parent row: a foreign key constraint fails') end
          self:sql('PRAGMA foreign_keys = OFF; DROP TABLE ' .. qi(n))
          self:setLoose(self.loose)
          self.tables[n:lower()] = nil
          self.schemaDirty = true
        elseif not soft then fail(("Unknown table 'fivem.%s'"):format(n)) end
      end
    elseif isW(list[2], 'INDEX') then
      local on = findWord(list, { ON = true })
      self:alterTable({ word('ALTER'), word('TABLE'), list[on + 1], word('DROP'), word('INDEX'), list[on - 1] })
    elseif isW(list[2], 'VIEW') then self:sql(render(list, {})) end
    return { kind = 'ok' }
  elseif u == 'RENAME' then
    for _, p in ipairs(split(slice(list, 3), ',')) do self:alterTable(append({ word('ALTER'), word('TABLE'), p[1], word('RENAME') }, slice(p, 2))) end
    return { kind = 'ok' }
  elseif u == 'TRUNCATE' then
    local t = self:table((tableName(list, isW(list[2], 'TABLE') and 3 or 2)))
    local link = not self.loose and self:linksTo(t)[1]
    if link then fail(("Cannot truncate a table referenced in a foreign key constraint (`fivem`.`%s`)"):format(link[1].name)) end
    self:sql('DELETE FROM ' .. qi(t.name))
    if hasAuto(t) then self:sql('DELETE FROM sqlite_sequence WHERE name = ' .. quote(t.name)) end
    return { kind = 'write', changes = 0, id = 0 }
  elseif u == 'SHOW' or u == 'DESCRIBE' or u == 'DESC' or u == 'EXPLAIN' then return self:show(list)
  elseif u == 'START' or u == 'BEGIN' then self:sql('BEGIN') return { kind = 'ok' }
  elseif u == 'COMMIT' then if self.db:run('COMMIT') then end return { kind = 'ok' }
  elseif u == 'ROLLBACK' then self.db:run('ROLLBACK') return { kind = 'ok' }
  elseif u == 'PREPARE' or u == 'EXECUTE' or u == 'DEALLOCATE' then
    self.skipped[#self.skipped + 1] = render(list, {}):sub(1, 80)
    return { kind = 'ok' }
  elseif set('SET USE LOCK UNLOCK ANALYZE OPTIMIZE FLUSH GRANT DO CALL DELIMITER')[u or ''] then
    if u == 'CALL' then fail('stored procedures are not simulated') end
    return { kind = 'ok' }
  end
  for k, tok in ipairs(list) do -- SQLite takes these as names
    local known = isP(list[k - 1], '.') or isP(list[k + 1], '(') or tok.u == 'KEY' and isW(list[k - 1], 'DUPLICATE')
    if tok.t == 'w' and UNQUOTED[tok.u] and not known then name(tok) end
  end
  local toks, t, kind, returning
  if u == 'INSERT' or u == 'REPLACE' then toks, t, kind, returning = self:insert(list)
  elseif u == 'UPDATE' then toks, t, kind = self:update(list)
  elseif u == 'DELETE' then toks, t, kind = self:delete(list)
  elseif u == 'SELECT' or u == 'WITH' or u == 'VALUES' then
    local about = false
    for _, tok in ipairs(list) do about = about or isName(tok) and tok.v:upper() == 'INFORMATION_SCHEMA' end
    if about then
      for _, tok in ipairs(list) do -- "does table x exist?" should see a schema that is loaded on demand
        local v = tok.t == 's' and tok.v or tok.t == '?' and tok.value
        if type(v) == 'string' and v:find('^[%w_]+$') then self:table(v, true) end
      end
      self.schemaDirty = self.schemaDirty ~= false
      self:refreshSchema()
    end
    -- name the tables first, so that a schema can be loaded for the ones that are not there yet
    local at = findWord(list, { FROM = true })
    if at and isName(list[at + 1]) and not isP(list[at + 2], '.') and not (isW(list[1], 'WITH')) then self:table(list[at + 1].v, true) end
    toks, kind = self:select(list), 'select'
  else
    syntax(("'%s' does not start a statement"):format(tostring(list[1].v)))
  end
  local binds = {}
  local sql = render(toks, binds)
  if kind == 'select' then return { kind = 'rows', data = self:sql(sql, binds), sql = sql } end
  local before = kind == 'upsert' and self:sql('SELECT count(*) AS n FROM ' .. qi(t.name)).rows[1].n
  local r = self:sql(sql, binds)
  local changes, id = r.changes, 0
  if kind == 'upsert' then
    local inserted = self:sql('SELECT count(*) AS n FROM ' .. qi(t.name)).rows[1].n - before
    changes = inserted + 2 * (changes - inserted)
  end
  if kind ~= 'update' and kind ~= 'delete' and hasAuto(t) and r.changes > 0 then id = r.id end
  if id > 0 then self.lastId = id end
  self.lastChanges = changes
  self.writes = (self.writes or 0) + 1
  if returning then return { kind = 'rows', data = r } end
  return { kind = 'write', changes = changes, id = id }
end
