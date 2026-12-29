-- Parameters, results and the way in: open, query, script.
local M, own = ...
local floor, up, set, fail, syntax, tokenize, punct, ident, isP =
  own.floor, own.up, own.set, own.fail, own.syntax, own.tokenize, own.punct, own.ident, own.isP
local isW, append, split, findWord, toEpoch, functions =
  own.isW, own.append, own.split, own.findWord, own.toEpoch, own.functions

-- ---- parameters ----------------------------------------------------------------------------------------------------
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

-- ---- results -------------------------------------------------------------------------------------------------------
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
