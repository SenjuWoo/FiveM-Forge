--[[
  Host half of the oxmysql stand-in: one SQLite database per world, shared by every resource.
  shims/oxmysql/server.lua is the guest half; the resource's own lib/MySQL.lua runs unmodified on top of it.

  Tables come from Sim.new{ sql = {...} }, from the resource's own CREATE TABLE queries, or from the first .sql
  file next to a resource that creates a table somebody asks for (plan.sqlFiles).
]]
local World, api = ...
local MySQL = api.part('mysql.lua', api.part)
local Sim = api.Sim
local readFile = rt.readfile

local function describe(e)
  if type(e) ~= 'table' then return tostring(e) end
  if e.sqlite and e.sqlite ~= e.sql then return e.sql end
  return e.sql .. (e.translated and (' [run on SQLite as: %s]'):format(e.translated:sub(1, 300)) or '')
end

local function open(w)
  if w.mysql then return w.mysql end
  local used = {}
  w.mysql = MySQL.open({
    now = function() return w.epoch + w.clock / 1000 end,
    onMissingTable = function(name)
      for _, f in ipairs(w.plan.sqlFiles or {}) do
        if not used[f.path] then
          f.text = f.text or readFile(f.path) or ''
          f.creates = f.creates or f.text:lower():gsub('[`"]', '')
          if f.creates:find('create%s+table%s+' .. name:lower():gsub('%p', '%%%0') .. '%f[^%w_]')
            or f.creates:find('create%s+table%s+if%s+not%s+exists%s+' .. name:lower():gsub('%p', '%%%0') .. '%f[^%w_]') then
            used[f.path] = true
            local ok, err, problems = pcall(w.mysql.script, w.mysql, f.text, true)
            for _, why in ipairs(ok and problems or { describe(err) }) do
              if not why:find('already exists') and not why:find('Duplicate') then w:note('warnings', { where = f.name, message = why }) end
            end
            return w.mysql.tables[name:lower()] ~= nil
          end
        end
      end
      return false
    end,
  })
  for _, path in ipairs(w.plan.schema or {}) do
    used[path] = true
    local _, problems = w.mysql:script(assert(readFile(path), 'cannot read ' .. path), true)
    for _, why in ipairs(problems) do w:note('warnings', { where = path:match('[^/]+$'), message = why }) end
  end
  return w.mysql
end

local OFFLINE = 'connect ECONNREFUSED 127.0.0.1:3306'

local function run(w, resource, method, sql, params, prepared)
  local row = { resource = resource, method = method, sql = sql, params = params, t = math.floor(w.clock) }
  if #w.queries < 20000 then w.queries[#w.queries + 1] = row end
  if w.sqlDown then row.error = OFFLINE return { error = OFFLINE } end
  for _, m in ipairs(w.sqlMocks or {}) do
    if sql:lower():find(m.pattern:lower(), 1, true) then
      local reply = m.reply
      if type(reply) == 'function' then reply = reply(sql, params) end
      if type(reply) == 'number' then return { changes = reply, id = reply } end
      local rows, columns = reply or {}, {}
      if rows[1] == nil and next(rows) ~= nil then rows = { rows } end
      for k in pairs(rows[1] or {}) do columns[#columns + 1] = k end
      table.sort(columns)
      return { rows = rows, columns = columns }
    end
  end
  local db = open(w)
  local ok, r = pcall(db.exec, db, sql, params, prepared)
  if ok then return r end
  row.error = describe(r)
  return { error = row.error }
end

-- sim:sql(query, params): rows for a SELECT, otherwise { affectedRows, insertId }. A string that ends in .sql is a file.
function Sim:sql(sql, params)
  local db = open(self.world)
  if not params and (sql:match('%.sql$') or select(2, sql:gsub(';%s*%S', '')) > 0) then
    local text = sql
    if sql:match('%.sql$') then
      text = readFile(sql)
      for _, f in ipairs(self.world.plan.sqlFiles or {}) do if not text and (f.name == sql or f.name:sub(-#sql - 1) == '/' .. sql) then text = readFile(f.path) end end
      if not text then error('no such file: ' .. sql, 2) end
    end
    local ok, err = pcall(db.script, db, text)
    if not ok then error(describe(err), 2) end
    return err
  end
  local ok, r = pcall(db.exec, db, sql, params)
  if not ok then error(describe(r), 2) end
  if r.rows then return r.rows end
  return { affectedRows = r.changes, insertId = r.id }
end
-- sim:mockSql('text in the query', rows | number | function(query, params))
function Sim:mockSql(pattern, reply)
  self.world.sqlMocks = self.world.sqlMocks or {}
  table.insert(self.world.sqlMocks, 1, { pattern = pattern, reply = reply })
  return self
end
-- sim:database(false): every query fails until sim:database(true); sim:database(true, 200): every answer takes 200 ms longer.
function Sim:database(online, delay)
  self.world.sqlDown, self.world.sqlDelay = not online, delay or 0
  return self
end
-- every query so far: { resource, method, sql, params, t, error }
function Sim:queries(pattern)
  local out = {}
  for _, q in ipairs(self.world.queries) do if not pattern or q.sql:lower():find(pattern:lower(), 1, true) then out[#out + 1] = q end end
  return out
end

return function(w, opts)
  w.queries = {}
  w.shims = w.shims or {}
  function w.shims.sql(_, _, blob)
    local req = msgpack.unpack(blob)
    return msgpack.pack(run(w, req.resource, req.method, req.sql, req.params, req.prepared))
  end
  function w.shims.sqldelay() return w.sqlDelay or 0 end
  function w.shims.sqldown() return w.sqlDown and OFFLINE or nil end
  function w.shims.sqlerror(_, res, resource, text)
    w:note('errors', { where = resource or res.name, kind = 'sql', message = text })
  end
  function w.shims.tx(_, _, what)
    local ok, err = pcall(function() open(w):sql(what) end)
    return ok, not ok and describe(err) or nil
  end
  if opts.sql then
    local sim = setmetatable({ world = w }, Sim)
    for _, s in ipairs(type(opts.sql) == 'table' and opts.sql or { opts.sql }) do sim:sql(s) end
  end
end
