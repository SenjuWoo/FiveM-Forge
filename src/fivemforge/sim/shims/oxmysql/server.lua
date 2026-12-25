--[[
  oxmysql's server exports for the simulator, with the shapes of oxmysql 2.15 (src/index.ts, src/database, src/utils):
  what each method returns, how errors travel, and that every answer arrives on a later tick.
]]
local shim = __shim
__shim = nil

local function callable(v) return type(v) == 'function' or (type(v) == 'table' and v.__cfx_functionReference ~= nil) end

-- one statement against the database; error() with the MySQL text
local function run(resource, method, sql, params, prepared)
  if type(sql) ~= 'string' then error(('Expected query to be a string but received %s instead.'):format(type(sql)), 0) end
  local r = msgpack.unpack(shim('sql', msgpack.pack({ resource = resource, method = method, sql = sql, params = params, prepared = prepared })))
  if r.error then error(r.error, 0) end
  return r
end

local function header(r) return { affectedRows = r.changes, insertId = r.id, fieldCount = 0, info = '', serverStatus = 2, warningStatus = 0, changedRows = 0 } end
local function shape(method, r)
  if method == 'insert' then return r.id end
  if method == 'update' then return r.changes end
  if method == 'single' then return r.rows and r.rows[1] end
  if method == 'scalar' then return r.rows and r.rows[1] and r.rows[1][r.columns[1]] end
  return r.rows or header(r)
end

local function report(resource, sql, params, err, cb, isPromise)
  local text = ('%s was unable to execute a query!%s%s\n%s'):format(resource, sql and '\nQuery: ' .. tostring(sql) or '', params and '\n' .. json.encode(params) or '', err)
  TriggerEvent('oxmysql:error', { query = sql, parameters = params, message = err, resource = resource })
  if cb and isPromise then cb(nil, text) return end
  shim('sqlerror', resource, text)
  print(text)
end

local busy = false -- a startTransaction owns the connection
local function later(fn)
  CreateThread(function()
    Wait(shim('sqldelay'))
    fn()
  end)
end

local function check(sql, params)
  if type(params) == 'table' and #params > 0 then
    local n = 0
    for m in sql:gmatch('%?+') do if #m == 1 then n = n + 1 end end
    if #params > n then error(('Expected %d parameters, but received %d.'):format(n, #params), 0) end
  end
end

local function simple(method)
  return function(sql, params, cb, resource, isPromise)
    if callable(params) then cb, params = params, nil end
    resource = resource or GetInvokingResource() or 'unknown'
    local ok, r = pcall(function()
      if type(sql) == 'string' then check(sql, params) end
      return run(resource, method, sql, params)
    end)
    later(function()
      if not ok then return report(resource, sql, params, r, cb, isPromise) end
      if cb then cb(shape(method, r)) end
    end)
  end
end

local function kindOf(sql)
  local w = type(sql) == 'string' and sql:match('^%s*(%w+)%s')
  w = w and w:upper()
  return w == 'INSERT' and 'insert' or (w == 'UPDATE' or w == 'DELETE') and 'update' or nil
end

local function execute(unpackRows)
  return function(sql, params, cb, resource, isPromise)
    if callable(params) then cb, params = params, nil end
    resource = resource or GetInvokingResource() or 'unknown'
    local kind = kindOf(sql)
    local sets
    if type(params) ~= 'table' or next(params) == nil then sets = { {} }
    else
      local nested = true
      for _, v in pairs(params) do if type(v) ~= 'table' then nested = false end end
      sets = nested and params or { params }
    end
    local ok, response = pcall(function()
      local out = {}
      for _, set in ipairs(sets) do
        local r = run(resource, unpackRows and 'prepare' or 'rawExecute', sql, set, true)
        if r.rows and #r.rows > 1 then for _, row in ipairs(r.rows) do out[#out + 1] = row end
        elseif r.rows then out[#out + 1] = r.rows
        else out[#out + 1] = unpackRows and shape(kind, r) or header(r) end
        out.columns = r.columns
      end
      return out
    end)
    later(function()
      if not ok then return report(resource, sql, params, response, cb, isPromise) end
      if not cb then return end
      local columns = response.columns
      response.columns = nil
      if #response ~= 1 then return cb(response) end
      if unpackRows and not kind then
        local first = response[1][1]
        if first and columns and #columns == 1 then return cb(first[columns[1]]) end
        return cb(first)
      end
      cb(response[1])
    end)
  end
end

local function statements(queries, params)
  if type(queries) ~= 'table' or (queries[1] == nil and next(queries) ~= nil) then
    error(("Transaction queries must be array, received '%s'."):format(type(queries)), 0)
  end
  local out = {}
  local tuples = type(queries[1]) == 'table' and queries[1][1] ~= nil
  for i, q in ipairs(queries) do
    if tuples then
      if type(q[2]) ~= 'table' then error(("Transaction parameters must be array or object, received '%s'."):format(type(q[2])), 0) end
      out[i] = { q[1], q[2] }
    elseif type(q) == 'table' then out[i] = { q.query, q.parameters or q.values }
    else out[i] = { q, params } end
    if type(out[i][1]) == 'string' then check(out[i][1], out[i][2]) end
  end
  return out
end

local function transaction(queries, params, cb, resource, isPromise)
  if callable(params) then cb, params = params, nil end
  resource = resource or GetInvokingResource() or 'unknown'
  local ok, list = pcall(statements, queries, params)
  CreateThread(function()
    if not ok then Wait(0) return report(resource, nil, nil, list, cb, isPromise) end
    while busy do Wait(0) end
    shim('tx', 'SAVEPOINT ff_tx')
    local done, err = pcall(function() for _, q in ipairs(list) do run(resource, 'transaction', q[1], q[2]) end end)
    if done then local committed, why = shim('tx', 'RELEASE ff_tx') if not committed then done, err = false, why end end
    if not done then
      shim('tx', 'ROLLBACK TO ff_tx') shim('tx', 'RELEASE ff_tx')
      local rows = {}
      for i, q in ipairs(list) do rows[i] = tostring(q[1]) .. ' ' .. json.encode(q[2] or {}) end
      local text = ('%s was unable to complete a transaction!\n%s\n%s'):format(resource, table.concat(rows, '\n'), err)
      print(text)
      shim('sqlerror', resource, text)
      TriggerEvent('oxmysql:transaction-error', { query = table.concat(rows, '\n'), parameters = params, message = err, resource = resource })
    end
    Wait(0)
    if cb then cb(done) end
  end)
end

local function startTransaction(queries, resource)
  resource = resource or GetInvokingResource() or 'unknown'
  while busy do Wait(0) end
  if shim('sqldown') then -- the real one fails to get a connection, outside its own try: the caller gets the error
    Wait(0)
    error(shim('sqldown'), 0)
  end
  busy = true
  shim('tx', 'SAVEPOINT ff_tx')
  local ok, commit = pcall(queries, function(sql, params)
    Wait(shim('sqldelay'))
    local r = run(resource, 'startTransaction', sql, params)
    return r.rows or header(r)
  end)
  local good = ok and commit ~= false
  if not good then shim('tx', 'ROLLBACK TO ff_tx') end
  shim('tx', 'RELEASE ff_tx')
  busy = false
  if not ok then report(resource, nil, nil, tostring(commit)) end
  return good
end

local methods = {
  query = simple('query'), single = simple('single'), scalar = simple('scalar'), update = simple('update'), insert = simple('insert'),
  prepare = execute(true), rawExecute = execute(false), transaction = transaction,
}
methods.execute, methods.fetch = methods.query, methods.query

local function async(fn)
  return function(sql, params, resource)
    local p = promise.new()
    fn(sql, params, function(r, err) if err then p:reject(err) else p:resolve(r) end end, resource or GetInvokingResource(), true)
    return Citizen.Await(p)
  end
end

local ghmatti = { query = 'execute', scalar = 'scalar', transaction = 'transaction' }
local mysqlAsync = { update = 'mysql_execute', insert = 'mysql_insert', query = 'mysql_fetch_all', scalar = 'mysql_fetch_scalar', transaction = 'mysql_transaction' }
local function provide(resource, name, fn) AddEventHandler(('__cfx_export_%s_%s'):format(resource, name), function(set) set(fn) end) end

for name, fn in pairs(methods) do
  exports(name, fn)
  exports(name .. '_async', async(fn))
  exports(name .. 'Sync', async(fn))
  if ghmatti[name] then
    provide('ghmattimysql', ghmatti[name], fn)
    provide('ghmattimysql', ghmatti[name] .. 'Sync', async(fn))
  end
  if mysqlAsync[name] then provide('mysql-async', mysqlAsync[name], fn) end
end
exports('isReady', function() return true end)
exports('awaitConnection', function() return true end)
exports('startTransaction', startTransaction)
exports('store', function(sql, cb) if cb then cb(sql) end return sql end)
provide('mysql-async', 'mysql_store', function(sql, cb) cb(sql) end)
provide('ghmattimysql', 'store', function(sql, cb) cb(sql) end)
