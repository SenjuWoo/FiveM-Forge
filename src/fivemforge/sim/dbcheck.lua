--[[
  cfxhost run dbcheck.lua <plan.json>: a schema, statement by statement, through the MySQL dialect. Prints one JSON document.
  plan: { sim = this folder, statements = { { line, sql } }, columns = query, indexes = query, links = query }
]]
local plan = json.decode((assert(rt.readfile(arg[1]), 'cannot read the plan')))
local function part(name, ...)
  return assert(load(assert(rt.readfile(plan.sim .. '/' .. name)), '@fivemforge/' .. name, 't'))(...)
end
local MySQL = part('mysql.lua', part)
local db = MySQL.open({ now = os.time, strict = true })

local function pass()
  local errors = {}
  for _, s in ipairs(plan.statements) do
    local ok, err = true, nil
    db:foreignKeys(s.sql)
    if #MySQL.tokenize(s.sql) > 0 then ok, err = pcall(db.exec, db, s.sql) end -- /*!40101 SET ... */ holds nothing for the dialect
    if not ok then errors[#errors + 1] = { line = s.line, message = type(err) == 'table' and err.sql or tostring(err) } end
  end
  return errors
end

local function rows(sql)
  local r = db:exec(sql)
  local out = {}
  for i, row in ipairs(r.rows) do
    local t = {}
    for _, name in ipairs(r.columns) do
      local v = row[name]
      t[name] = v == nil and json.null or v
    end
    out[i] = t
  end
  return out
end

local out = { errors = pass() }
out.columns, out.indexes, out.links = rows(plan.columns), rows(plan.indexes), rows(plan.links)
out.skipped = db.skipped
db.skipped = {}
out.twice = pass()
for _, k in ipairs({ 'errors', 'twice', 'columns', 'indexes', 'links', 'skipped' }) do
  if #out[k] == 0 then out[k] = json.decode('[]') end
end
print(json.encode(out))
