--[[
  A MySQL/MariaDB dialect on top of SQLite, for tests that must not need a database server.

  Schema changes go through a small model of every table (columns, keys, checks), so ALTER TABLE works in full and
  strict-mode errors keep their MySQL wording: too long, out of range, wrong type, duplicate entry, unknown column.
  Queries are rewritten token by token. What cannot be expressed raises an error that says so; nothing is guessed.
]]
local M = {}
M.__index = M

local floor = math.floor
local function up(s) return s and s:upper() end
local function set(s) local t = {} for w in s:gmatch('%S+') do t[w] = true end return t end

local function fail(msg) error({ sql = msg }, 0) end
local function syntax(msg) fail('You have an error in your SQL syntax; ' .. msg) end

-- ---- tokens -------------------------------------------------------------------------------------------------------------------
-- t: w word, i quoted identifier, s string, n number, p punctuation, ? placeholder; u: upper-case word; ws: space before it

local ESC = { n = '\n', r = '\r', t = '\t', ['0'] = '\0', b = '\b', Z = '\26' }
local PUNCT = { ['<=>'] = 3, ['->>'] = 3, ['<='] = 2, ['>='] = 2, ['<>'] = 2, ['!='] = 2, ['&&'] = 2, ['||'] = 2, ['->'] = 2, [':='] = 2, ['<<'] = 2, ['>>'] = 2 }

local function tokenize(sql, named)
  local out, i, n, ws = {}, 1, #sql, false
  local function add(t, v, u) out[#out + 1] = { t = t, v = v, u = u, ws = ws } ws = false end
  while i <= n do
    local c = sql:sub(i, i)
    if c:match('%s') then
      i, ws = sql:find('%S', i) or n + 1, true
    elseif c == '#' or (sql:sub(i, i + 1) == '--' and (sql:sub(i + 2, i + 2):match('^%s?$'))) then
      i, ws = (sql:find('\n', i, true) or n) + 1, true
    elseif sql:sub(i, i + 1) == '/*' then
      i, ws = (select(2, sql:find('*/', i + 2, true)) or n) + 1, true
    elseif c == "'" or c == '"' then
      local buf, j = {}, i + 1
      while true do
        local k = sql:find('[\\' .. c .. ']', j)
        if not k then syntax("a quoted string is not closed near '" .. sql:sub(i, i + 30) .. "'") end
        buf[#buf + 1] = sql:sub(j, k - 1)
        if sql:sub(k, k) == '\\' then
          local e = sql:sub(k + 1, k + 1)
          buf[#buf + 1] = ESC[e] or ((e == '%' or e == '_') and '\\' .. e) or e
          j = k + 2
        elseif sql:sub(k + 1, k + 1) == c then
          buf[#buf + 1] = c
          j = k + 2
        else
          i = k + 1
          break
        end
      end
      add('s', table.concat(buf))
    elseif c == '`' then
      local k = sql:find('`', i + 1, true) or fail('an identifier is not closed: ' .. sql:sub(i, i + 30))
      add('i', sql:sub(i + 1, k - 1))
      i = k + 1
    elseif c:match('%d') or (c == '.' and sql:sub(i + 1, i + 1):match('%d') and not (out[#out] and (out[#out].t == 'w' or out[#out].t == 'i') and not ws)) then
      local k = select(2, sql:find('^0[xX]%x+', i)) or select(2, sql:find('^%d*%.?%d*[eE][+-]?%d+', i)) or select(2, sql:find('^%d*%.?%d*', i))
      add('n', sql:sub(i, k))
      i = k + 1
    elseif c:match('[%a_\128-\255$]') then
      local k = select(2, sql:find('^[%w_\128-\255$]+', i))
      local w = sql:sub(i, k)
      i = k + 1
      if (w == 'b' or w == 'B') and sql:sub(i, i) == "'" then -- b'0101'
        local a, b, bits = sql:find("^'([01]*)'", i)
        add('n', tostring(tonumber(bits ~= '' and bits or '0', 2)))
        i = b + 1
      else
        add('w', w, w:upper())
      end
    elseif c == '?' then
      if sql:sub(i, i + 1) == '??' then add('??') i = i + 2 else add('?') i = i + 1 end
    elseif named and (c == '@' or c == ':') and sql:find('^[%w_]', i + 1) then
      local k = select(2, sql:find('^[%w_]+', i + 1))
      add('?', sql:sub(i + 1, k))
      i = k + 1
    else
      local three, two = sql:sub(i, i + 2), sql:sub(i, i + 1)
      local p = PUNCT[three] and three or PUNCT[two] and two or c
      add('p', p)
      i = i + #p
    end
  end
  return out
end

local function word(v, ws) return { t = 'w', v = v, u = v:upper(), ws = ws ~= false } end
local function punct(v, ws) return { t = 'p', v = v, ws = ws } end
local function str(v) return { t = 's', v = v, ws = true } end
local function ident(v) return { t = 'i', v = v, ws = true } end
local function raw(v) return { t = 'r', v = v, ws = true } end
local function isP(tok, v) return tok and tok.t == 'p' and tok.v == v end
local function isW(tok, u) return tok and tok.t == 'w' and tok.u == u end
local function isName(tok) return tok and (tok.t == 'w' or tok.t == 'i') end
local function quote(s) return "'" .. s:gsub("'", "''") .. "'" end
local function qi(s) return '"' .. s:gsub('"', '""') .. '"' end

local function render(list, binds)
  local out = {}
  for k, tok in ipairs(list) do
    local v
    if tok.t == 's' then v = quote(tok.v)
    elseif tok.t == 'i' then v = qi(tok.v)
    elseif tok.t == '?' then
      binds[#binds + 1] = tok.value == nil and M.null or tok.value
      v = '?' .. #binds
    else v = tok.v end
    local prev = list[k - 1]
    if k > 1 and (tok.ws or (tok.t ~= 'p' and prev.t ~= 'p')) then out[#out + 1] = ' ' end
    out[#out + 1] = v
  end
  return table.concat(out)
end
M.null = setmetatable({}, { __tostring = function() return 'NULL' end })

-- index of the parenthesis that closes list[i]
local function close(list, i)
  local depth = 0
  for k = i, #list do
    if isP(list[k], '(') then depth = depth + 1
    elseif isP(list[k], ')') then
      depth = depth - 1
      if depth == 0 then return k end
    end
  end
  syntax('a parenthesis is not closed')
end

local function slice(list, a, b)
  local out = {}
  for k = a, b or #list do out[#out + 1] = list[k] end
  return out
end
local function append(to, from) for _, x in ipairs(from) do to[#to + 1] = x end return to end

-- split by a punctuation mark at depth 0
local function split(list, mark)
  local out, cur, depth = {}, {}, 0
  for _, tok in ipairs(list) do
    if isP(tok, '(') then depth = depth + 1 elseif isP(tok, ')') then depth = depth - 1 end
    if depth == 0 and isP(tok, mark) then out[#out + 1] = cur cur = {} else cur[#cur + 1] = tok end
  end
  if #cur > 0 or #out > 0 then out[#out + 1] = cur end
  return out
end

-- first index at depth 0 whose word is one of the given ones
local function findWord(list, words, from)
  local depth = 0
  for k = from or 1, #list do
    if isP(list[k], '(') then depth = depth + 1 elseif isP(list[k], ')') then depth = depth - 1
    elseif depth == 0 and list[k].t == 'w' and words[list[k].u] then return k end
  end
end

-- ---- dates ----------------------------------------------------------------------------------------------------------------------

local function days(y, m, d)
  y = m <= 2 and y - 1 or y
  local era = y // 400
  local yoe = y - era * 400
  local doy = (153 * (m + (m > 2 and -3 or 9)) + 2) // 5 + d - 1
  return era * 146097 + yoe * 365 + yoe // 4 - yoe // 100 + doy - 719468
end
local function civil(z)
  z = z + 719468
  local era = z // 146097
  local doe = z - era * 146097
  local yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
  local doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
  local mp = (5 * doy + 2) // 153
  local m = mp + (mp < 10 and 3 or -9)
  return yoe + era * 400 + (m <= 2 and 1 or 0), m, doy - (153 * mp + 2) // 5 + 1
end
local function toEpoch(s)
  if type(s) == 'number' then s = ('%d'):format(floor(s)) end
  if type(s) ~= 'string' then return nil end
  local y, m, d, rest = s:match('^(%d%d%d%d)%-(%d%d?)%-(%d%d?)(.*)$')
  if not y then
    y, m, d, rest = s:match('^(%d%d%d%d)(%d%d)(%d%d)(%d*)$')
    if not y or #rest ~= 0 and #rest ~= 6 then return nil end -- ten digits are a Unix time, not a date
    rest = rest:gsub('^(%d%d)(%d%d)(%d%d)$', ' %1:%2:%3')
  end
  local h, mi, sec = rest:match('^[T ](%d%d?):(%d%d):?(%d*)')
  y, m, d = tonumber(y), tonumber(m), tonumber(d)
  local hour, minute, second = tonumber(h) or 0, tonumber(mi) or 0, tonumber(sec) or 0
  if m < 1 or m > 12 or d < 1 or hour > 23 or minute > 59 or second > 59 then return nil end
  local day = days(y, m, d)
  if select(3, civil(day)) ~= d then return nil end -- the 30th of February
  return day * 86400 + hour * 3600 + minute * 60 + second, h == nil
end
local function fromEpoch(t, dateOnly)
  t = floor(t)
  local y, m, d = civil(t // 86400)
  if dateOnly then return ('%04d-%02d-%02d'):format(y, m, d) end
  local r = t % 86400
  return ('%04d-%02d-%02d %02d:%02d:%02d'):format(y, m, d, r // 3600, r % 3600 // 60, r % 60)
end
M.toEpoch, M.fromEpoch = toEpoch, fromEpoch

local UNIT = { SECOND = 1, MINUTE = 60, HOUR = 3600, DAY = 86400, WEEK = 604800 }
local function dateAdd(v, n, unit)
  local t, dateOnly = toEpoch(v)
  n = tonumber(n)
  if not t or not n then return nil end
  if UNIT[unit] then return fromEpoch(t + n * UNIT[unit], dateOnly and UNIT[unit] >= 86400) end
  local y, m, d = civil(floor(t) // 86400)
  local months = (unit == 'YEAR' and 12 or unit == 'QUARTER' and 3 or 1) * floor(n) + y * 12 + m - 1
  y, m = months // 12, months % 12 + 1
  local last = days(m == 12 and y + 1 or y, m == 12 and 1 or m + 1, 1) - days(y, m, 1)
  return fromEpoch(days(y, m, math.min(d, last)) * 86400 + floor(t) % 86400, dateOnly)
end

local MONTHS = { 'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December' }
local WEEKDAYS = { [0] = 'Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday' }
local function dateFormat(v, fmt)
  local t = toEpoch(v)
  if not t or not fmt then return nil end
  local y, m, d = civil(t // 86400)
  local r = t % 86400
  local h, mi, s, wd = r // 3600, r % 3600 // 60, r % 60, (t // 86400 + 4) % 7
  local h12 = (h + 11) % 12 + 1
  local map = {
    Y = ('%04d'):format(y), y = ('%02d'):format(y % 100), m = ('%02d'):format(m), c = tostring(m), d = ('%02d'):format(d), e = tostring(d),
    H = ('%02d'):format(h), k = tostring(h), h = ('%02d'):format(h12), I = ('%02d'):format(h12), l = tostring(h12), i = ('%02d'):format(mi),
    s = ('%02d'):format(s), S = ('%02d'):format(s), p = h < 12 and 'AM' or 'PM', M = MONTHS[m], b = MONTHS[m]:sub(1, 3), W = WEEKDAYS[wd],
    a = WEEKDAYS[wd]:sub(1, 3), w = tostring(wd), j = ('%03d'):format(t // 86400 - days(y, 1, 1) + 1), f = '000000', ['%'] = '%',
    T = ('%02d:%02d:%02d'):format(h, mi, s), r = ('%02d:%02d:%02d %s'):format(h12, mi, s, h < 12 and 'AM' or 'PM'),
  }
  return (fmt:gsub('%%(.)', function(c) return map[c] or c end))
end

-- ---- SQL functions ------------------------------------------------------------------------------------------------------------------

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

-- ---- table model --------------------------------------------------------------------------------------------------------------------------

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

-- ---- information_schema, SHOW, DESCRIBE ----------------------------------------------------------------------------------------------------------

local WIDTH = { TINYINT = { 4, 3 }, SMALLINT = { 6, 5 }, MEDIUMINT = { 9, 8 }, INT = { 11, 10 }, BIGINT = { 20, 20 } }
local PRECISION = { TINYINT = 3, SMALLINT = 5, MEDIUMINT = 7, INT = 10, BIGINT = 19, FLOAT = 12, DOUBLE = 22 }
local TEXTSIZE = { TINYTEXT = 255, TEXT = 65535, MEDIUMTEXT = 16777215, LONGTEXT = 4294967295, TINYBLOB = 255, BLOB = 65535, MEDIUMBLOB = 16777215, LONGBLOB = 4294967295 }

-- ---- what MariaDB refuses in a table definition ------------------------------------------------------------------------------------------------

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

-- ---- statements ---------------------------------------------------------------------------------------------------------------------------------------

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

-- ---- parameters ---------------------------------------------------------------------------------------------------------------------------------------------

local function scalar(v)
  if type(v) == 'boolean' then return v and 1 or 0 end
  if math.type(v) == 'float' and v == floor(v) and v > -9e15 and v < 9e15 then return floor(v) end -- JavaScript has one number type
  return v
end
local function isArray(t) return t[1] ~= nil or next(t) == nil end

-- replaces placeholder tokens; text protocol (`query`) expands tables the way sqlstring does
local function bind(list, params, prepared)
  local out, i = {}, 0
  for _, tok in ipairs(list) do
    if tok.t ~= '?' and tok.t ~= '??' then out[#out + 1] = tok
    else
      local v
      if tok.v then -- named
        v = params[tok.v]
        if v == nil then v = params['@' .. tok.v] end
        if v == nil then v = params[':' .. tok.v] end
      else
        i = i + 1
        v = params[i]
      end
      if tok.t == '??' then
        for k, n in ipairs(type(v) == 'table' and v or { v }) do
          if k > 1 then out[#out + 1] = punct(',') end
          out[#out + 1] = ident(tostring(n))
        end
      elseif type(v) == 'table' then
        if prepared then fail('Bind parameters must not contain a table; use json.encode, or query() for IN (?)') end
        if isArray(v) then
          for k, x in ipairs(v) do
            if k > 1 then out[#out + 1] = punct(',') end
            if type(x) == 'table' then
              out[#out + 1] = punct('(', true)
              for q, y in ipairs(x) do
                if q > 1 then out[#out + 1] = punct(',') end
                out[#out + 1] = { t = '?', value = scalar(y), ws = true }
              end
              out[#out + 1] = punct(')')
            else out[#out + 1] = { t = '?', value = scalar(x), ws = true } end
          end
        else
          local keys, first = {}, true
          for k in pairs(v) do keys[#keys + 1] = tostring(k) end
          table.sort(keys)
          for _, k in ipairs(keys) do
            if not first then out[#out + 1] = punct(',') end
            first = false
            append(out, { ident(k), punct('='), { t = '?', value = scalar(v[k]), ws = true } })
          end
        end
      else out[#out + 1] = { t = '?', value = scalar(v), ws = true } end
    end
  end
  return out
end

function M:count(sql) local n = 0 for _, tok in ipairs(tokenize(sql)) do if tok.t == '?' then n = n + 1 end end return n end

-- ---- results --------------------------------------------------------------------------------------------------------------------------------------------------

local function convert(data, prepared)
  local rows, types = data.rows, data.types or {}
  for c, ty in pairs(types) do
    local col, base = data.columns[c], up(ty):match('^%a+')
    local fn
    if base == 'DATETIME' or base == 'TIMESTAMP' or base == 'DATE' then fn = function(v) local t = toEpoch(v) return t and t * 1000 end
    elseif not prepared and (up(ty) == 'TINYINT(1)' or base == 'BIT') then fn = function(v) return v == 1 end
    elseif base == 'DECIMAL' then
      local scale = tonumber(ty:match(',%s*(%d+)')) or 0
      fn = function(v) return ('%.' .. scale .. 'f'):format(v) end
    end
    if fn then for _, row in ipairs(rows) do if row[col] ~= nil then row[col] = fn(row[col]) end end end
  end
  return rows
end

-- run one query the way a caller of oxmysql sends it. Returns { rows, columns } or { changes, id }
function M:exec(sql, params, prepared)
  params = params or {}
  local named = false
  for k in pairs(params) do if type(k) == 'string' and not tonumber(k) then named = true end end
  if not named then
    local fixed = {}
    for k, v in pairs(params) do fixed[tonumber(k)] = v end
    params = fixed
  end
  self:foreignKeys(sql)
  local list = bind(tokenize(sql, named), params, prepared)
  if isP(list[#list], ';') then list[#list] = nil end
  if #list == 0 then fail('Query was empty') end
  local routine = isW(list[1], 'CREATE') and findWord(list, set 'TRIGGER PROCEDURE FUNCTION EVENT') -- its body has a ; of its own
  if not routine and #split(list, ';') > 1 then syntax("one query holds several statements (multipleStatements is off)") end
  local ok, r = pcall(self.statement, self, list)
  if not ok and type(r) == 'table' and r.missing and self.onMissingTable and self.onMissingTable(r.missing) then ok, r = pcall(self.statement, self, list) end
  if not ok then error(r, 0) end
  if r.kind == 'rows' then return { rows = convert(r.data, prepared), columns = r.data.columns } end
  return { changes = r.changes or 0, id = r.id or 0 }
end

-- run a .sql file: every statement, comments and DELIMITER blocks included. `lenient` goes on past statements that fail
-- (a schema loaded on demand meets tables the scripts have made already) and returns their messages.
function M:script(sql, lenient)
  sql = sql:gsub('^\239\187\191', '')
  local n, problems = 0, {}
  self:setLoose(sql:upper():find('FOREIGN_KEY_CHECKS%s*=%s*0') ~= nil)
  sql = sql:gsub('\r\n', '\n'):gsub('DELIMITER%s+(%S+)\n(.-)DELIMITER%s*;?%s*;?', function(_, body)
    self.skipped[#self.skipped + 1] = (body:match('CREATE[^\n]*') or 'a DELIMITER block'):sub(1, 80)
    return ''
  end)
  for _, list in ipairs(split(tokenize(sql), ';')) do
    if #list > 0 then
      if lenient then
        local ok, err = pcall(self.statement, self, list)
        if not ok then problems[#problems + 1] = type(err) == 'table' and err.sql or tostring(err) end
      else
        self:statement(list)
      end
      n = n + 1
    end
  end
  self:setLoose(false)
  return n, problems
end

-- opts: now() -> epoch seconds, random() -> 0..1, onMissingTable(name) -> true when it was created,
-- strict: a foreign key to a table that does not exist is an error, as in MariaDB; else it is accepted
function M.open(opts)
  local self = setmetatable({ db = rt.db(), tables = {}, skipped = {}, now = opts.now, random = opts.random or math.random }, M)
  self.F = functions(self)
  for n, fn in pairs(self.F) do self.db:func('ff_' .. n, fn) end
  self.db:func('ff_isdate', function(v) return v == '0000-00-00' or v == '0000-00-00 00:00:00' or toEpoch(v) ~= nil end)
  self:sql("PRAGMA foreign_keys = ON; ATTACH ':memory:' AS information_schema")
  self.schemaDirty = true
  self.onMissingTable = opts.onMissingTable
  self.strict = opts.strict
  return self
end

M.tokenize = tokenize
return M
