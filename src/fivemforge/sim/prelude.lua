--[[
  Runs first in every simulated resource state. It supplies what FiveM's C++ host supplies: the
  Citizen library, lazy natives, print, and the limited io/os/require. FiveM's own deferred.lua and
  scheduler.lua are loaded on top of it unmodified, so events, exports, promises, state bags,
  funcrefs and NUI callbacks run the real code.

  Behaviour was read from code/components/citizen-scripting-lua and citizen-scripting-core
  (LuaScriptRuntime.cpp, LuaScriptNatives.cpp, ScriptInvoker.h) and ext/natives/codegen_out_lua.lua.
]]
local host, export = __host, __export
__host, __export = nil, nil

local realm, resource, instance, shimmed = host('boot')
if shimmed then __shim = function(op, ...) return host('shim', op, ...) end end -- for sim/shims/<resource>/*.lua only
local isServer = realm == 'server'

local coroutine, debug, table, string, math = coroutine, debug, table, string, math
local type, tostring, tonumber, select, pairs, ipairs = type, tostring, tonumber, select, pairs, ipairs
local rawget, rawset, setmetatable, getmetatable, error, pcall, load = rawget, rawset, setmetatable, getmetatable, error, pcall, load
local resume, yield, create, status = coroutine.resume, coroutine.yield, coroutine.create, coroutine.status
local pack, unpack = table.pack, table.unpack
local traceback = debug.traceback
local realIo, realOs = io, os

-- ---- threads ---------------------------------------------------------------------------------------

Citizen = {}
local Citizen = Citizen
local now = host('now')
local waiting, seq = {}, 0
local ids = {}
local boundaryRoutine
local sentinel = setmetatable({}, { __name = 'AwaitSentinel', __tostring = function() return 'AwaitSentinel' end })

local function schedule(t, ms)
  ms = tonumber(ms) or 0
  seq = seq + 1
  t.wake, t.seq = now + (ms > 0 and ms or 0), seq
  waiting[#waiting + 1] = t
end

local function fail(t, err)
  if type(err) ~= 'string' then
    err = type(err) == 'table' and getmetatable(err) and getmetatable(err).__tostring and tostring(err)
      or ('error object is not a string (%s)'):format(type(err))
  end
  host('scripterror', err, (traceback(t.co) or '') .. (t.made or ''), t.name)
end

-- One resume of a scheduler thread. Returns true while the thread is still alive. Only a number or nil brings it back:
-- after coroutine.yield() with nothing, or Wait('100'), it sleeps for good, as on the genuine server.
local function run(t, ...)
  local co = t.co
  if status(co) == 'dead' then return false end
  host('enter', t.name)
  local out = pack(resume(co, ...))
  local ok, value = out[1], out[2]
  if ok and status(co) ~= 'dead' then
    if value == sentinel then
      -- Citizen.Await: hand the thread a function that continues it, it then yields once more and waits.
      local ok2, err2 = resume(co, function() run(t) end)
      if not ok2 then fail(t, err2) ok = false end
    elseif out.n > 1 and value == nil or type(value) == 'number' then
      schedule(t, value)
    end
  elseif not ok then
    fail(t, value)
  end
  host('leave')
  return ok and status(co) ~= 'dead'
end

local function newThread(fn, name)
  local t = { name = name }
  if type(fn) == 'function' then
    local di = debug.getinfo(fn, 'S')
    t.name = name or ('thread %s[%d..%d]'):format(di.short_src, di.linedefined, di.lastlinedefined)
  else -- the runtime takes anything and fails when the thread starts, without a word about where it was made
    local di = debug.getinfo(3, 'Sl')
    t.made = ('\n%s:%d: made the thread'):format(di.short_src, di.currentline)
  end
  local body = fn
  if boundaryRoutine then
    local _, wrapped = boundaryRoutine(fn)
    body = wrapped
  end
  t.co = create(body)
  ids[#ids + 1] = t
  t.id = #ids
  return t
end

function Citizen.CreateThread(fn) local t = newThread(fn) schedule(t, 0) return t.id end
function Citizen.CreateThreadNow(fn, name) return run(newThread(fn, name)) end
function Citizen.Wait(ms) yield(ms) end
function Citizen.SetTimeout(...)
  local ms, fn = ...
  if not tonumber(ms) then
    error(("bad argument #1 to 'SetTimeout' (number expected, got %s)"):format(select('#', ...) == 0 and 'no value' or type(ms)), 2)
  end
  local t = newThread(fn)
  schedule(t, ms)
  return t.id
end
function Citizen.ClearTimeout(id)
  for i, t in ipairs(waiting) do
    if t.id == id then table.remove(waiting, i) return true end
  end
  return false
end
function Citizen.AwaitSentinel() return sentinel end

export('tick', function(time)
  now = time
  local due, later = {}, {}
  for _, t in ipairs(waiting) do
    if t.wake <= now then due[#due + 1] = t else later[#later + 1] = t end
  end
  waiting = later
  table.sort(due, function(a, b) return a.seq < b.seq end) -- within one tick the oldest goes first, whatever its time was
  for _, t in ipairs(due) do run(t) end
  local nextWake
  for _, t in ipairs(waiting) do if not nextWake or t.wake < nextWake then nextWake = t.wake end end
  return nextWake, #due
end)

export('nextwake', function()
  local w
  for _, t in ipairs(waiting) do if not w or t.wake < w then w = t.wake end end
  return w
end)

export('time', function(time) now = time end)

-- ---- host routines the scheduler registers ------------------------------------------------------------

local routines = {}
local function routine(name) return function(fn) routines[name] = fn end end
function Citizen.SetBoundaryRoutine(fn) boundaryRoutine = fn end
Citizen.SetEventRoutine = routine('event')
Citizen.SetCallRefRoutine = routine('callref')
Citizen.SetDeleteRefRoutine = routine('delref')
Citizen.SetDuplicateRefRoutine = routine('dupref')
Citizen.SetStackTraceRoutine = routine('stack')
Citizen.SetTickRoutine = function() end
Citizen.SubmitBoundaryStart = function() end
Citizen.SubmitBoundaryEnd = function() end

export('event', function(name, payload, source) routines.event(name, payload, source) end)
export('callref', function(idx, args) return routines.callref(idx, args) end)
export('delref', function(idx) routines.delref(idx) end)
export('dupref', function(idx) return routines.dupref(idx) end)

function Citizen.Trace(s)
  if type(s) ~= 'string' and type(s) ~= 'number' then error(("bad argument #1 to 'RconPrint' (string expected, got %s)"):format(type(s)), 0) end
  host('trace', tostring(s))
end
function Citizen.CanonicalizeRef(idx) return ('%s:%d:%d'):format(resource, instance, idx) end
function Citizen.InvokeFunctionReference(ref, args)
  local ok, result = host('invokeref', ref, args)
  if not ok then error('Execution of function reference in script host failed: ' .. tostring(result), 0) end
  return result
end

-- ---- natives ---------------------------------------------------------------------------------------------

local marker, ptrDefault = {}, {}
local function mark(kind, def)
  local t = { [marker] = kind }
  if def ~= nil then t[ptrDefault] = def end
  return setmetatable(t, { __name = kind })
end
local markers = {
  PointerValueInt = mark('int*', 0), PointerValueFloat = mark('float*', 0.0), PointerValueVector = mark('Vector3*', vector3(0.0, 0.0, 0.0)),
  ReturnResultAnyway = mark('any'), ResultAsInteger = mark('int'), ResultAsLong = mark('long'),
  ResultAsFloat = mark('float'), ResultAsString = mark('char*'), ResultAsVector = mark('Vector3'),
}
for name, m in pairs(markers) do Citizen[name] = function() return m end end
Citizen.PointerValueIntInitialized = function(v) return mark('int*', v ~= nil and v or 0) end
Citizen.PointerValueFloatInitialized = function(v) return mark('float*', v ~= nil and v or 0.0) end
Citizen.ResultAsObject = function() end
local asObject = mark('object')
Citizen.ResultAsObject2 = function() return asObject end

local msgpack = msgpack

-- What the argument conversion of a generated wrapper does, per parameter code (see natives.lua):
--   s string, h hash, o object, f function, n float (warns on an integer), i whole number (warns on a float), anything else is passed as is.
local convert = {
  s = function(v) if v == 0 or not v then return nil end return tostring(v) end,
  h = function(v) if type(v) == 'string' then return GetHashKey(v) end return v end,
  o = function(v) return msgpack.pack(v) end,
  f = function(v) return Citizen.GetFunctionReference(v) end,
}

local function plain(v, i, name)
  local t = type(v)
  if t == 'table' then
    local data = rawget(v, '__data')
    if data == nil then
      local mt = getmetatable(v)
      data = mt and mt.__data
      if type(data) == 'function' then data = data(v) end
    end
    if data == nil then error(('invalid table argument (argument %d of %s)'):format(i, name), 3) end
    return data
  elseif t == 'function' or t == 'thread' or t == 'userdata' then
    error(('invalid lua type: %s (argument %d of %s)'):format(t, i, name), 3)
  end
  return v
end

-- What a native of natives.lua returns to raise an error, followed by the text.
local FAIL = '\0fail'
local function refuse(hash, text) error(('native %016x: %s'):format(tonumber(hash, 16) or 0, text), 0) end

-- BOOL results reach Lua as `false` or the integer 1, never `true` (ScriptInvoker.h ProcessResult).
-- BOOL out-parameters are plain integers: 0 or 1, and 0 is truthy.
local function outs(...)
  local n = select('#', ...)
  if n == 0 then return end
  local list = { ... }
  for i = 1, n do if type(list[i]) == 'boolean' then list[i] = list[i] and 1 or 0 end end
  return unpack(list, 1, n)
end
local function results(ret, hash, first, ...)
  if first == FAIL then refuse(hash, (...)) end
  if ret == 'v' then return false end -- also a native without a result leaves one
  if ret == 'b' then
    if first == nil or first == false or first == 0 then first = false else first = first == true and 1 or first end
  elseif ret == 'o' then
    if first ~= nil then first = msgpack.unpack(first) end
  end
  return first, outs(...)
end

local function makeNative(name, params, ret, hash, notNull)
  local warned
  return function(...)
    local given = pack(...)
    local args, n = {}, 0
    for i = 1, math.max(given.n, #params) do
      local code, v = params:sub(i, i), given[i]
      local conv = convert[code]
      if conv then v = conv(v) else v = plain(v, i, name) end
      local t = type(v)
      -- A vector takes the place of its components, exactly as the runtime pushes it.
      if t == 'vector3' then args[n + 1], args[n + 2], args[n + 3] = v.x, v.y, v.z n = n + 3
      elseif t == 'vector2' then args[n + 1], args[n + 2] = v.x, v.y n = n + 2
      elseif t == 'vector4' or t == 'quat' then args[n + 1], args[n + 2], args[n + 3], args[n + 4] = v.x, v.y, v.z, v.w n = n + 4
      else
        if code == 'n' and math.type(v) == 'integer' and v ~= 0 and n == i - 1 then
          if not warned then warned = true host('intasfloat', name, i, v) end
          v = v + 0.0
        elseif code == 'i' and math.type(v) == 'float' and v ~= 0 and n == i - 1 and not warned then
          warned = true
          host('floatasint', name, i, v)
        end
        n = n + 1
        args[n] = v
      end
    end
    for i in notNull:gmatch('%d') do if args[i + 1] == nil then refuse(hash, ('Argument at index %s was null.'):format(i)) end end
    if ret == '-' then return outs(select(2, host('native', name, unpack(args, 1, n)))) end
    return results(ret, hash, host('native', name, unpack(args, 1, n)))
  end
end

local missing = {}
local function lookup(name)
  if missing[name] or type(name) ~= 'string' then return nil end
  local params, ret, canonical, hash, notNull = host('nativespec', name)
  if not params then missing[name] = true return nil end
  return makeNative(canonical, params, ret, hash, notNull)
end

setmetatable(_G, {
  __index = function(t, name)
    local fn = lookup(name)
    if fn then rawset(t, name, fn) end
    return fn
  end,
})

local stackTraceHash = `FORMAT_STACK_TRACE` & 0xFFFFFFFF
function Citizen.InvokeNative(hash, ...)
  if hash == stackTraceHash then
    local rows, level = {}, 2
    while true do
      local at = debug.getinfo(level, 'nSl')
      if not at then return table.concat(rows) end
      if at.what ~= 'C' and not at.short_src:find('citizen:/', 1, true) then
        rows[#rows + 1] = ('^3> %s^7 (^5%s^7:%d)\n'):format(at.name or '[global chunk]', at.short_src, at.currentline)
      end
      level = level + 1
    end
  end
  local name = host('nativebyhash', hash)
  if not name then
    host('rawnative', hash)
    return nil
  end
  local args, n, ptrs, asked = {}, 0, {}, false
  for i = 1, select('#', ...) do
    local v = select(i, ...)
    if type(v) == 'table' and rawget(v, marker) then
      local dv = rawget(v, ptrDefault)
      if dv ~= nil then ptrs[#ptrs + 1] = dv else asked = true end
    else
      n = n + 1
      args[n] = v
    end
  end
  local fn = lookup(name)
  if not fn then error(('native %s does not exist on the %s'):format(name, realm), 2) end
  local out = pack(fn(unpack(args, 1, n)))
  if #ptrs == 0 then return unpack(out, 1, out.n) end
  -- With pointers the result itself only comes when a marker asks for it (ScriptInvoker.h ProcessResults).
  local _, ret = host('nativespec', name)
  local before = ret == '-' and 0 or 1
  local vals, m = {}, 0
  if asked then vals[1], m = before == 1 and out[1] or false, 1 end
  for k, dv in ipairs(ptrs) do
    local v = out[before + k]
    if v == nil then v = dv end
    vals[m + k] = v
  end
  return unpack(vals, 1, m + #ptrs)
end
function Citizen.LoadNative(name) return lookup(name) end

-- ---- standard library limits --------------------------------------------------------------------------------

function print(...)
  local parts = {}
  for i = 1, select('#', ...) do parts[i] = tostring((select(i, ...))) end
  host('print', table.concat(parts, '\t'))
end

dofile, loadfile, package = nil, nil, nil
local glmLib = glm
glm = nil
local KNOWS = { _G = 1, coroutine = 1, debug = 1, io = 1, json = 1, lmprof = 1, math = 1, msgpack = 1, os = 1, string = 1, table = 1, utf8 = 1 }
function require(name) -- only what is loaded already; never a file of the resource
  if name == 'glm' then _G.glm = glmLib return glmLib end
  if type(name) ~= 'string' then error(("bad argument #1 to 'require' (string expected, got %s)"):format(type(name)), 2) end
  local lib = KNOWS[name] and rawget(_G, name)
  if not lib then error(("module '%s' not found"):format(name), 2) end
  return lib
end

local LuaFile = {}
LuaFile.__index = LuaFile

if isServer then
  -- io and os exist on the server only. Writes go to an overlay owned by the test run.
  local function directory(path)
    local names = host('readdir', path) or '' -- a missing folder looks like an empty one
    return setmetatable({ lines = function() return names:gmatch('[^\n]+') end, read = function() return names end, close = function() return true end },
      { __tostring = function() return names end })
  end
  io = {
    open = function(path, mode)
      local real, err = host('iopen', tostring(path), mode or 'r')
      if not real then return nil, ('%s: %s'):format(path, err), 2 end
      return realIo.open(real, mode or 'r')
    end,
    lines = function(path)
      local f = io.open(path, 'r') -- a missing file is no error, only no lines
      return function()
        if not f then return end
        local l = f:read('l')
        if not l then f:close() f = nil end
        return l
      end
    end,
    readdir = directory,
    popen = function(cmd) -- the sandbox answers `dir "path"` and `ls "path"` itself and refuses everything else
      local path = (cmd:match('^dir') or cmd:match('^ls')) and cmd:match('"([^"]*)"')
      if path then return directory(path) end
      return nil, cmd .. ': No such file or directory', 2
    end,
    tmpfile = realIo.tmpfile, type = realIo.type,
    write = function(...) local s = '' for i = 1, select('#', ...) do s = s .. tostring((select(i, ...))) end host('trace', s) return io end,
    close = function(f) if f then return f:close() end end, flush = function() end,
  }
  local function plainly(fn, ...) -- the error of a library function, with the line that called it
    local out = pack(pcall(fn, ...))
    if not out[1] then error((out[2]:gsub("to 'os%.", "to '")), 3) end
    return unpack(out, 2, out.n)
  end
  local function denied(what, path) -- in its own folder a resource may do this, which is not simulated
    host('unsupported', 'os.' .. what)
    return nil, path .. ': Permission denied', 13
  end
  os = {
    clock = function() return host('now') / 1000 end,
    date = function(fmt, t) return (plainly(realOs.date, fmt or '%c', t or host('epoch'))) end,
    difftime = realOs.difftime,
    time = function(t) if t then return (plainly(realOs.time, t)) end return host('epoch') end,
    microtime = function() return host('epoch') * 1000000 end,
    nanotime = function() return host('now') * 1000000 end,
    deltatime = function(a, b) return b and (a - b) or a end,
    getenv = function() return nil end,
    execute = function(cmd) if cmd then return nil, 'Permission denied', 13 end return true end,
    remove = function(path) return denied('remove', tostring(path)) end,
    rename = function(a, b) return denied('rename', ('%s -> %s'):format(a, b)) end,
    createdir = function(path)
      if host('readdir', tostring(path):match('^(.*)[/\\]') or '.') then return true end
      return nil, path .. ': Failed to create directory', 1
    end,
    setlocale = function() return 'C' end,
    tmpname = realOs.tmpname,
  }
else
  io, os = nil, nil
end

-- ---- script loading ---------------------------------------------------------------------------------------------

-- FiveM compiles each script file and runs it through CreateThreadNow, so a file may Wait at top level.
export('load', function(source, chunk)
  local fn, err = load(source, chunk, 't')
  if not fn then
    host('parseerror', err)
    return false
  end
  Citizen.CreateThreadNow(fn)
  return true
end)

-- Test hooks: read or call something inside the resource, with msgpack payloads across the border.
-- The code may wait (await a query, call an export that yields); the answer goes to the host when it is done.
export('eval', function(source, args, id)
  local fn, err = load('return ' .. source, '=eval', 't')
  if not fn then fn, err = load(source, '=eval', 't') end
  if not fn then error(err, 0) end
  Citizen.CreateThreadNow(function()
    local out = pack(pcall(fn, unpack(msgpack.unpack(args))))
    if not out[1] then return host('evaldone', id, false, tostring(out[2])) end
    local list = {}
    for i = 2, out.n do list[i - 1] = out[i] end
    host('evaldone', id, true, msgpack.pack({ n = out.n - 1, v = list }))
  end)
end)

export('threads', function()
  local rows = {}
  for _, t in ipairs(waiting) do rows[#rows + 1] = { name = t.name, wake = t.wake } end
  return msgpack.pack(rows)
end)
