-- The SQL functions of MariaDB that SQLite does not have.
local M, own = ...
local floor, set, fail, word, punct, str, raw, isP, isW, isName =
  own.floor, own.set, own.fail, own.word, own.punct, own.str, own.raw, own.isP, own.isW, own.isName
local close, slice, append, split, findWord, days, civil, toEpoch =
  own.close, own.slice, own.append, own.split, own.findWord, own.days, own.civil, own.toEpoch
local fromEpoch, UNIT, dateAdd, dateFormat =
  own.fromEpoch, own.UNIT, own.dateAdd, own.dateFormat

local function text(v)
  if v == nil then return nil end
  if math.type(v) == 'float' and v == floor(v) then return ('%d'):format(v) end
  return tostring(v)
end

local function functions(self)
  local F = {}
  local function now() return fromEpoch(self.now()) end
  F.now, F.sysdate, F.localtime, F.localtimestamp, F.utc_timestamp = now, now, now, now, now
  function F.curdate() return fromEpoch(self.now(), true) end
  function F.curtime() return now():sub(12) end
  function F.unix_timestamp(...) if select('#', ...) == 0 then return floor(self.now()) end return (toEpoch((...))) end
  function F.from_unixtime(t, fmt) t = tonumber(t) if not t then return nil end local s = fromEpoch(t) return fmt and dateFormat(s, fmt) or s end
  function F.date_add(v, n, unit) return dateAdd(v, n, unit) end
  function F.date_sub(v, n, unit) return dateAdd(v, n and -n, unit) end
  function F.datediff(a, b) a, b = toEpoch(a), toEpoch(b) return a and b and a // 86400 - b // 86400 end
  function F.timestampdiff(unit, a, b)
    a, b = toEpoch(a), toEpoch(b)
    if not a or not b then return nil end
    if UNIT[unit] then local s = b - a return s >= 0 and s // UNIT[unit] or -(-s // UNIT[unit]) end
    local ya, ma, da = civil(a // 86400)
    local yb, mb, db = civil(b // 86400)
    local n = (yb * 12 + mb) - (ya * 12 + ma)
    if n > 0 and (db < da or db == da and b % 86400 < a % 86400) then n = n - 1 end
    return unit == 'YEAR' and n // 12 or unit == 'QUARTER' and n // 3 or n
  end
  F.date_format = dateFormat
  function F.date(v) local t = toEpoch(v) return t and fromEpoch(t, true) end
  function F.time(v) local t = toEpoch(v) return t and fromEpoch(t):sub(12) end
  function F.year(v) local t = toEpoch(v) return t and (civil(t // 86400)) end
  function F.month(v) local t = toEpoch(v) return t and (select(2, civil(t // 86400))) end
  function F.day(v) local t = toEpoch(v) return t and (select(3, civil(t // 86400))) end
  F.dayofmonth = F.day
  function F.hour(v) local t = toEpoch(v) return t and t % 86400 // 3600 end
  function F.minute(v) local t = toEpoch(v) return t and t % 3600 // 60 end
  function F.second(v) local t = toEpoch(v) return t and t % 60 end
  function F.dayofweek(v) local t = toEpoch(v) return t and (t // 86400 + 4) % 7 + 1 end
  function F.weekday(v) local t = toEpoch(v) return t and (t // 86400 + 3) % 7 end
  function F.last_day(v)
    local t = toEpoch(v)
    if not t then return nil end
    local y, m = civil(t // 86400)
    return fromEpoch((days(m == 12 and y + 1 or y, m == 12 and 1 or m + 1, 1) - 1) * 86400, true)
  end
  function F.concat(...)
    local out = {}
    for i = 1, select('#', ...) do
      local v = text((select(i, ...)))
      if v == nil then return nil end
      out[i] = v
    end
    return table.concat(out)
  end
  function F.concat_ws(sep, ...)
    local out = {}
    for i = 1, select('#', ...) do out[#out + 1] = text((select(i, ...))) end
    return sep and table.concat(out, sep)
  end
  function F.left(s, n) return s and n and text(s):sub(1, math.max(0, n)) end
  function F.right(s, n) return s and n and (n <= 0 and '' or text(s):sub(-n)) end
  function F.lpad(s, n, p) s = text(s) if not s then return nil end if #s >= n then return s:sub(1, n) end return (text(p):rep(n):sub(1, n - #s)) .. s end
  function F.rpad(s, n, p) s = text(s) if not s then return nil end if #s >= n then return s:sub(1, n) end return s .. (text(p):rep(n):sub(1, n - #s)) end
  function F.substring_index(s, d, n)
    s = text(s)
    if not s or d == '' then return s end
    local parts, from = {}, 1
    while true do
      local a, b = s:find(d, from, true)
      parts[#parts + 1] = s:sub(from, a and a - 1)
      if not a then break end
      from = b + 1
    end
    if n >= 0 then return table.concat(parts, d, 1, math.min(n, #parts)) end
    return table.concat(parts, d, math.max(1, #parts + n + 1))
  end
  function F.find_in_set(v, list)
    local i = 0
    for x in (text(list) .. ','):gmatch('(.-),') do i = i + 1 if x == text(v) then return i end end
    return 0
  end
  function F.field(v, ...) for i = 1, select('#', ...) do if text((select(i, ...))) == text(v) then return i end end return 0 end
  function F.elt(n, ...) return (select(n, ...)) end
  function F.reverse(s) return s and text(s):reverse() end
  F['repeat'] = function(s, n) return s and text(s):rep(n) end
  function F.space(n) return (' '):rep(n) end
  function F.greatest(...) local best for i = 1, select('#', ...) do local v = select(i, ...) if v == nil then return nil end if best == nil or v > best then best = v end end return best end
  function F.least(...) local best for i = 1, select('#', ...) do local v = select(i, ...) if v == nil then return nil end if best == nil or v < best then best = v end end return best end
  function F.truncate(v, d) if not v then return nil end local k = 10.0 ^ (d or 0) return (v < 0 and math.ceil(v * k) or floor(v * k)) / k end
  function F.format(v, d)
    if not v then return nil end
    local s = ('%.' .. (d or 0) .. 'f'):format(v)
    local a, b, c = s:match('^(%-?)(%d+)(.*)$')
    return a .. b:reverse():gsub('(%d%d%d)', '%1,'):gsub(',$', ''):reverse() .. c
  end
  function F.rand() return self.random() end
  function F.uuid()
    return (('xxxxxxxx-xxxx-1xxx-8xxx-xxxxxxxxxxxx'):gsub('x', function() return ('%x'):format(floor(self.random() * 16)) end))
  end
  function F.crc32(s) return s and rt and rt.crc32 and rt.crc32(s) or nil end
  function F.database() return 'fivem' end
  F.schema = F.database
  function F.version() return '11.8.5-MariaDB' end
  function F.user() return 'root@localhost' end
  F.current_user = F.user
  function F.connection_id() return 1 end
  function F.last_insert_id() return self.lastId or 0 end
  function F.row_count() return self.lastChanges or 0 end
  function F.sleep() return 0 end
  function F.json_unquote(v)
    if type(v) == 'string' and v:match('^".*"$') then local ok, s = pcall(json.decode, v) if ok then return s end end
    return v
  end
  local function contains(doc, x)
    if type(doc) == 'table' and type(x) == 'table' then
      if x[1] ~= nil or next(x) == nil then
        for _, want in ipairs(x) do
          local hit = false
          for _, have in ipairs(doc) do if contains(have, want) then hit = true break end end
          if not hit then return false end
        end
        return true
      end
      for k, want in pairs(x) do if doc[k] == nil or not contains(doc[k], want) then return false end end
      return true
    elseif type(doc) == 'table' then
      for _, have in ipairs(doc) do if have == x then return true end end
      return false
    end
    return doc == x
  end
  function F.json_contains(doc, x, path)
    if doc == nil or x == nil then return nil end
    local d = json.decode(doc)
    for key in (path or '$'):sub(2):gmatch('[^%.%[%]"]+') do
      if type(d) ~= 'table' then return nil end
      d = d[key] == nil and tonumber(key) and d[tonumber(key) + 1] or d[key]
    end
    if d == nil then return nil end
    return contains(d, json.decode(text(x))) and 1 or 0
  end
  function F.dec(v, scale)
    if v == nil then return nil end
    if scale then return ('%.' .. scale .. 'f'):format(tonumber(v) or 0) end
    return text(v)
  end
  function F.avg4(v) return v and ('%.4f'):format(v) end
  return F
end

-- functions SQLite already has with the same meaning, and those that only change their name
local SAME = set [[COUNT SUM AVG MIN MAX TOTAL COALESCE IFNULL NULLIF ABS ROUND FLOOR CEIL CEILING SQRT POW POWER SIGN MOD EXP LN LOG LOG10 LOG2 PI
  SIN COS TAN ASIN ACOS ATAN ATAN2 RADIANS DEGREES UPPER LOWER TRIM LTRIM RTRIM REPLACE SUBSTR HEX UNHEX JSON_VALID JSON_SET JSON_INSERT JSON_REPLACE
  JSON_REMOVE JSON_OBJECT JSON_ARRAY JSON_QUOTE JSON_TYPE INSTR ROW_NUMBER RANK DENSE_RANK LAG LEAD FIRST_VALUE LAST_VALUE NTILE JSON_EXTRACT CHAR]]
local RENAME = {
  IF = 'iif', SUBSTRING = 'substr', MID = 'substr', UCASE = 'upper', LCASE = 'lower', LENGTH = 'length', CHAR_LENGTH = 'length', CHARACTER_LENGTH = 'length',
  JSON_VALUE = 'json_extract', JSON_LENGTH = 'json_array_length', JSON_ARRAYAGG = 'json_group_array', JSON_OBJECTAGG = 'json_group_object',
  JSON_ARRAY_APPEND = false, JSON_SEARCH = false, JSON_MERGE_PATCH = 'json_patch', ASCII = 'unicode', ORD = 'unicode', ANY_VALUE = 'min',
  ADDDATE = 'ff_date_add', SUBDATE = 'ff_date_sub', TIMESTAMP = 'datetime', CURRENT_DATE = 'ff_curdate', CURRENT_TIMESTAMP = 'ff_now', CURRENT_TIME = 'ff_curtime',
}
local NOT_FN = set [[IN VALUES VALUE AND OR NOT ON AS USING KEY INDEX SELECT FROM WHERE EXISTS OVER BY SET THEN ELSE WHEN CASE BETWEEN LIKE IS JOIN HAVING LIMIT
  UNION ALL ANY SOME DISTINCT INTO INTERVAL RETURNING PARTITION INNER TABLE REFERENCES UNIQUE PRIMARY CHECK DEFAULT RECURSIVE WITH CAST CONVERT GROUP_CONCAT]]

local function castType(list)
  local u = list[1] and list[1].u
  if u == 'SIGNED' or u == 'UNSIGNED' or u == 'INT' or u == 'INTEGER' then return 'INTEGER' end
  if u == 'DECIMAL' or u == 'NUMERIC' then return 'NUMERIC' end
  if u == 'DOUBLE' or u == 'FLOAT' or u == 'REAL' then return 'REAL' end
  return 'TEXT'
end

-- rewrite expressions; works on any token list, statements included
local function expr(self, list, column)
  local out, i = {}, 1
  local function push(tok) out[#out + 1] = tok end
  -- start of the operand that ends the output so far
  local function operand()
    local k = #out
    if isP(out[k], ')') then
      local depth = 0
      while k > 0 do
        if isP(out[k], ')') then depth = depth + 1 elseif isP(out[k], '(') then depth = depth - 1 end
        if depth == 0 then break end
        k = k - 1
      end
      if isName(out[k - 1]) or out[k - 1] and out[k - 1].t == 'r' then k = k - 1 end
      return k
    end
    while isP(out[k - 1], '.') do k = k - 2 end
    return k
  end
  while i <= #list do
    local tok, nxt = list[i], list[i + 1]
    if tok.t == 'w' and not isP(list[i - 1], '.') then
      local u = tok.u
      if column and u == 'CONCAT' and isP(nxt, '(') then -- SQLite allows no user function in a generated column
        local e = close(list, i + 1)
        push(punct('('))
        for n, part in ipairs(split(slice(list, i + 2, e - 1), ',')) do
          if n > 1 then push(raw('||')) end
          append(out, expr(self, part, true))
        end
        push(punct(')'))
        i = e + 1
      elseif isP(nxt, '(') and not NOT_FN[u] then
        if u == 'TIMESTAMPDIFF' or u == 'TIMESTAMPADD' or u == 'EXTRACT' then
          if u ~= 'TIMESTAMPDIFF' then fail(u .. '() is not simulated') end
          push(raw('ff_timestampdiff')) push(nxt) push(str(list[i + 2].u))
          i = i + 3
        elseif self.F[u:lower()] and not SAME[u] then
          push({ t = 'r', v = 'ff_' .. u:lower(), ws = tok.ws })
          i = i + 1
        elseif RENAME[u] then
          push({ t = 'r', v = RENAME[u], ws = tok.ws })
          i = i + 1
        elseif SAME[u] then
          push(tok)
          i = i + 1
        elseif self.cte and self.cte[u] or isW(list[i + 2], 'SELECT') then
          push(tok)
          i = i + 1
        elseif isW(list[i - 1], 'WITH') or isW(list[i - 1], 'RECURSIVE') then
          push(tok)
          i = i + 1
        else
          fail(('%s() is not simulated; answer the query with sim:mockSql'):format(tok.v))
        end
      elseif u == 'CAST' and isP(nxt, '(') then
        local e = close(list, i + 1)
        local as = findWord(slice(list, i + 2, e - 1), { AS = true })
        if not as then fail('CAST without AS') end
        push(tok) push(nxt)
        append(out, expr(self, slice(list, i + 2, i + as)))
        push(word('AS')) push(raw(castType(slice(list, i + 2 + as, e - 1)))) push(punct(')'))
        i = e + 1
      elseif u == 'CONVERT' and isP(nxt, '(') then
        local e = close(list, i + 1)
        local inner = slice(list, i + 2, e - 1)
        local using = findWord(inner, { USING = true })
        push(raw('CAST')) push(punct('('))
        if using then
          append(out, expr(self, slice(inner, 1, using - 1)))
          push(raw('AS TEXT'))
        else
          local parts = split(inner, ',')
          append(out, expr(self, parts[1]))
          push(raw('AS ' .. castType(parts[2])))
        end
        push(punct(')'))
        i = e + 1
      elseif u == 'GROUP_CONCAT' and isP(nxt, '(') then
        local e = close(list, i + 1)
        local inner = slice(list, i + 2, e - 1)
        local sep = findWord(inner, { SEPARATOR = true })
        local sepTok = sep and inner[sep + 1] or str(',')
        if sep then inner = slice(inner, 1, sep - 1) end
        local order = findWord(inner, { ORDER = true })
        push(raw('group_concat')) push(punct('('))
        append(out, expr(self, slice(inner, 1, order and order - 1)))
        if not isW(inner[1], 'DISTINCT') then push(punct(',')) push(sepTok) end
        if order then append(out, expr(self, slice(inner, order))) end
        push(punct(')'))
        i = e + 1
      elseif u == 'INTERVAL' then
        -- INTERVAL n UNIT, either as an argument of DATE_ADD or after + / -
        local k, depth = i + 1, 0
        while list[k] and not (depth == 0 and list[k].t == 'w' and (UNIT[list[k].u] or list[k].u == 'MONTH' or list[k].u == 'YEAR' or list[k].u == 'QUARTER')) do
          if isP(list[k], '(') then depth = depth + 1 elseif isP(list[k], ')') then depth = depth - 1 end
          k = k + 1
        end
        if not list[k] then fail('INTERVAL without a unit') end
        local amount = expr(self, slice(list, i + 1, k - 1))
        local op = out[#out]
        if isP(op, '+') or isP(op, '-') then
          out[#out] = nil
          local from = operand()
          table.insert(out, from, raw(op.v == '+' and 'ff_date_add' or 'ff_date_sub'))
          table.insert(out, from + 1, punct('('))
          push(punct(','))
          append(out, amount)
          push(punct(',')) push(str(list[k].u)) push(punct(')'))
        else
          append(out, amount)
          push(punct(',')) push(str(list[k].u))
        end
        i = k + 1
      elseif u == 'CURRENT_TIMESTAMP' or u == 'LOCALTIMESTAMP' or u == 'LOCALTIME' then push(raw('ff_now()')) i = i + 1
      elseif u == 'CURRENT_DATE' then push(raw('ff_curdate()')) i = i + 1
      elseif u == 'CURRENT_TIME' then push(raw('ff_curtime()')) i = i + 1
      elseif u == 'COLLATE' and nxt then push(tok) push(raw(nxt.v:lower():find('_bin$') and 'BINARY' or 'NOCASE')) i = i + 2
      elseif u == 'BINARY' and nxt and not isP(nxt, ')') and not isP(nxt, ',') then
        local k = i + 1
        while isP(list[k + 1], '.') do k = k + 2 end
        append(out, slice(list, i + 1, k))
        push(raw('COLLATE BINARY'))
        i = k + 1
      elseif u == 'DIV' then
        local from = operand()
        table.insert(out, from, raw('CAST('))
        push({ t = 'p', v = '/', ws = true, int = true })
        local k = i + 1
        if isP(list[k + 1], '(') then k = close(list, k + 1) elseif isP(list[k], '(') then k = close(list, k) else while isP(list[k + 1], '.') do k = k + 2 end end
        append(out, expr(self, slice(list, i + 1, k)))
        push(raw('AS INTEGER)'))
        i = k + 1
      elseif u == 'MOD' then push(punct('%', true)) i = i + 1
      elseif u == 'REGEXP' or u == 'RLIKE' then fail('REGEXP is not simulated; answer the query with sim:mockSql')
      elseif u == 'STRAIGHT_JOIN' then push(word('JOIN')) i = i + 1
      elseif u == 'FROM' and isW(nxt, 'DUAL') then i = i + 2
      elseif u == 'FOR' and nxt and (nxt.u == 'UPDATE' or nxt.u == 'SHARE') then
        i = i + 2
        while list[i] and list[i].t == 'w' and (list[i].u == 'NOWAIT' or list[i].u == 'SKIP' or list[i].u == 'LOCKED') do i = i + 1 end
      elseif u == 'LOCK' and isW(nxt, 'IN') then i = i + 4
      elseif (u == 'USE' or u == 'FORCE' or u == 'IGNORE') and nxt and (nxt.u == 'INDEX' or nxt.u == 'KEY') and isP(list[i + 2], '(') then i = close(list, i + 2) + 1
      elseif u == 'SQL_CALC_FOUND_ROWS' or u == 'SQL_NO_CACHE' then i = i + 1
      else push(tok) i = i + 1 end
    elseif tok.t == 'p' then
      if tok.v == '/' then push(raw('* 1.0 /')) elseif tok.v == '&&' then push(word('AND')) elseif tok.v == '||' then push(word('OR'))
      elseif tok.v == '<=>' then push(word('IS')) elseif tok.v == '!' then push(word('NOT')) else push(tok) end
      i = i + 1
    else
      push(tok)
      i = i + 1
    end
  end
  return out
end

own.functions = functions
own.SAME = SAME
own.expr = expr
