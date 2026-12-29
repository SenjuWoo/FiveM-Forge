--[[
  A MySQL/MariaDB dialect on top of SQLite, for tests that must not need a database server.

  Schema changes go through a small model of every table (columns, keys, checks), so ALTER TABLE works in full and
  strict-mode errors keep their MySQL wording: too long, out of range, wrong type, duplicate entry, unknown column.
  Queries are rewritten token by token. What cannot be expressed raises an error that says so; nothing is guessed.
]]
local part = ...
local M = {}
M.__index = M

local floor = math.floor
local function up(s) return s and s:upper() end
local function set(s) local t = {} for w in s:gmatch('%S+') do t[w] = true end return t end

local function fail(msg) error({ sql = msg }, 0) end
local function syntax(msg) fail('You have an error in your SQL syntax; ' .. msg) end

-- ---- tokens --------------------------------------------------------------------------------------------------------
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

-- ---- dates ---------------------------------------------------------------------------------------------------------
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

local own = { -- what the parts below share
  floor = floor, up = up, set = set, fail = fail, syntax = syntax, tokenize = tokenize, word = word, punct = punct, str = str, ident = ident,
  raw = raw, isP = isP, isW = isW, isName = isName, quote = quote, qi = qi, render = render, close = close, slice = slice, append = append,
  split = split, findWord = findWord, days = days, civil = civil, toEpoch = toEpoch, fromEpoch = fromEpoch, UNIT = UNIT, dateAdd = dateAdd,
  dateFormat = dateFormat,
}
part('mysql_functions.lua', M, own)
part('mysql_tables.lua', M, own)
part('mysql_refusals.lua', M, own)
part('mysql_statements.lua', M, own)
part('mysql_results.lua', M, own)

M.tokenize = tokenize
return M
