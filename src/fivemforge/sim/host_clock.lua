-- The virtual clock, and what a resource state asks the host for.
local World, own = ...
local floor, ops = own.floor, own.ops

-- ---- time ----------------------------------------------------------------------------------------------------------
function World:realmWake(realm)
  local wake
  for _, res in ipairs(realm.resources) do
    if res.dirty then
      local ok, n = res.state:call('nextwake')
      res.wake, res.dirty = ok and n or nil, false
    end
    if res.wake and (not wake or res.wake < wake) then wake = res.wake end
  end
  return wake
end

-- Move virtual time forward. Realms tick on their own period; idle stretches are skipped, so minutes cost nothing.
function World:advance(ms)
  local stop = self.clock + (ms or 0)
  while true do
    if next(self.unowned) then self:tellOwners() end
    local nextAt = stop + 1
    for _, m in ipairs(self.netq) do if m.at < nextAt then nextAt = math.max(m.at, self.clock) end end
    for _, realm in ipairs(self.realms) do
      local wake = self:realmWake(realm)
      if wake then
        local at = math.max(wake, realm.nextTick)
        if at > realm.nextTick then at = realm.nextTick + math.ceil((at - realm.nextTick) / realm.period) * realm.period end
        realm.due = math.max(at, self.clock)
        if realm.due < nextAt then nextAt = realm.due end
      else
        realm.due = nil
      end
    end
    if nextAt > stop then break end
    self.clock = nextAt
    self:deliverNet()
    for _, realm in ipairs({ table.unpack(self.realms) }) do
      if realm.due and realm.due <= self.clock and not realm.gone then
        realm.nextTick = self.clock + realm.period
        realm.frames = (realm.frames or 0) + 1
        if realm.onFrame then realm.onFrame(realm) end
        for _, res in ipairs({ table.unpack(realm.resources) }) do
          if res.status ~= 'stopped' then
            if res.dirty then self:realmWake(realm) end
            if res.wake and res.wake <= self.clock then
              self.stack[#self.stack + 1] = res
              local ok, wake = res.state:call('tick', floor(self.clock))
              self.stack[#self.stack] = nil
              res.ticks = res.ticks + 1
              if ok then res.wake = wake else self:note('errors', { where = self:where(res), kind = 'tick', message = tostring(wake) }) end
              res.dirty = true
            end
          end
        end
        if realm.afterFrame then realm.afterFrame(realm) end
      end
    end
  end
  self.clock = stop
end

-- ---- operations a resource state asks the host for -----------------------------------------------------------------
function ops.boot(_, res) return res.realm.kind, res.name, res.instance, res.def.shimmed == true end
function ops.now(w) return floor(w.clock) end
function ops.epoch(w) return w.epoch + floor(w.clock / 1000) end
function ops.enter(_, res, name)
  res.thread = name
  if res.work then -- measure.lua counts what each loop does
    res.work[name] = res.work[name] or { runs = 0, natives = 0 }
    res.work[name].runs = res.work[name].runs + 1
  end
end
function ops.leave(_, res) res.thread = nil end

local function notifyConsole(w, res, text)
  if not w.consoleListeners or w._inConsole then return end
  w._inConsole = true
  local channel = ('script:%s'):format(res and res.name or 'console')
  for _, item in ipairs(w.consoleListeners) do
    if item.res and w:active(item.res) then
      pcall(w.callRef, w, item.ref, channel, text)
    end
  end
  w._inConsole = false
end

local function say(w, res, text, kind)
  res.line = (res.line or '') .. text
  while true do
    local a, b = res.line:find('\n', 1, true)
    if not a then break end
    local line = res.line:sub(1, a - 1)
    w:note('log', { where = w:where(res), text = line, kind = kind })
    if res and res.realm.kind == 'server' then notifyConsole(w, res, line .. '\n') end
    res.line = res.line:sub(b + 1)
  end
  if text:find('^event .* was not safe for net') then
    w:note('errors', { where = w:where(res), kind = 'event', message = text:gsub('%s+$', '') })
  elseif text:find('^%^?%d?SCRIPT ERROR') or text:find('^error during NUI callback') or text:find('^Invalid ref call') then
    local message, trace = {}, {} -- the scheduler puts colours and the stack into the text
    for line in text:gsub('%^%d', ''):gsub('SCRIPT ERROR: ', '', 1):gmatch('[^\n]+') do
      local fn, at = line:match('^%s*> (.-) %((.*)%)$')
      if fn then trace[#trace + 1] = ('%s: in %s'):format(at, fn) elseif line:find('%S') then message[#message + 1] = line end
    end
    w:note('errors', { where = w:where(res), kind = 'script', message = table.concat(message, '\n'), trace = trace[1] and table.concat(trace, '\n') or nil })
  end
end
function ops.print(w, res, text) say(w, res, text .. '\n', 'print') end
function ops.trace(w, res, text) say(w, res, text, 'trace') end

local function cleanTrace(tb)
  local rows = {}
  for line in tostring(tb):gmatch('[^\n]+') do
    line = line:gsub('^%s+', '')
    if not line:find('citizen:/', 1, true) and not line:find('^stack traceback') and not line:find('^%[C%]') and line ~= '(...tail calls...)' then rows[#rows + 1] = line end
  end
  return table.concat(rows, '\n', 1, math.min(#rows, 8))
end
-- A failed export: the scheduler wraps the cause in colours, a frame of dashes and its own stack. `nil` means that the cause was printed before.
local function failedExport(err)
  local text = err:gsub('%^%d', '')
  local at, what, cause = text:match('^(@%S+:%d+:)%s*(An error occurred while calling export `[^`]+` in resource `[^`]+`):%s*(.-)%s*%-%-%-$')
  if not at then return nil end
  local first, trace = nil, {}
  for line in cause:gmatch('[^\n]+') do
    local fn, from = line:match('^%s*> (.-) %((.*)%)$')
    if fn then trace[#trace + 1] = ('%s: in %s'):format(from, fn) else first = first or line:gsub('^%s*citizen:/%S+ ', ''):gsub('^%s*SCRIPT ERROR: ', '') end
  end
  return ('%s %s%s'):format(at, what, (first or 'nil') == 'nil' and '' or ': ' .. first), trace[1] and table.concat(trace, '\n')
end
function ops.scripterror(w, res, err, tb, thread)
  local message, trace = failedExport(err)
  w:note('errors', { where = w:where(res), kind = 'script', message = message or err, trace = trace or cleanTrace(tb), thread = thread })
  w:note('log', { where = w:where(res), text = 'SCRIPT ERROR: ' .. err, kind = 'error' })
  if res and res.realm.kind == 'server' then notifyConsole(w, res, 'SCRIPT ERROR: ' .. tostring(err) .. '\n') end
end
function ops.parseerror(w, res, err) w:note('errors', { where = w:where(res), kind = 'syntax', message = err }) end
function ops.rawnative(w, res, hash)
  w:note('warnings', { where = w:where(res), message = ('Citizen.InvokeNative(0x%X) is not a known native'):format(hash) })
end
function ops.intasfloat(w, res, name, i, v)
  w:note('warnings', { where = w:where(res), message = ('%s argument %d is a float and got the integer %s; the game reads the raw bits, write %s.0'):format(name, i, v, v) })
end
function ops.floatasint(w, res, name, i, v)
  w:note('warnings', { where = w:where(res), message = ('%s argument %d is a whole number and got the float %s; the game reads the raw bits (%d), use math.floor or //'):format(
    name, i, v, (string.unpack('<i4', string.pack('<f', v)))) })
end
function ops.unsupported(w, res, what)
  w:note('warnings', { where = w:where(res), message = what .. ' is not simulated' })
end
function ops.invokeref(w, res, ref, args) return w:invokeRef(res, ref, args) end

function ops.nativespec(w, res, name)
  local letter = res.realm.kind == 'server' and 's' or 'c'
  if w.mocks[res.realm.kind][name] and not w.natives[name] and not w.alias[name] then return '', 'x', name, 0, '' end -- known only to the spec
  local n = w.natives[name]
  if not (n and n[letter]) and w.alias[name] then name, n = w.alias[name], w.natives[w.alias[name]] end
  local side = n and n[letter]
  if not side or n.e:find(letter, 1, true) and w.convars.gamename ~= 'gta5enhanced' then return nil end -- the name is nil on Legacy
  return side[1], side[2], name, n.h[1], World.notNull[name] or ''
end
function ops.nativebyhash(w, _, hash)
  if not w.nativeHashes then
    w.nativeHashes = {}
    for name, n in pairs(w.natives) do for _, h in ipairs(n.h or {}) do w.nativeHashes[h] = name end end
  end
  return w.nativeHashes[('%X'):format(hash)] or w.nativeHashes[('%X'):format(hash & 0xFFFFFFFF)]
end
function ops.native(w, res, name, ...) return w:native(res, name, ...) end

function ops.iopen(w, _, path, mode)
  local writes = mode:find('[wa+]')
  if w.overlayDisk[path] then return w.overlayDisk[path] end
  if not writes then
    local real = (w.plan.serverRoot and not path:match('^%a:[/\\]') and not path:match('^/')) and (w.plan.serverRoot .. '/' .. path) or path
    local f = io.open(real, 'rb')
    if not f then return nil, 'No such file or directory' end
    f:close()
    return real
  end
  local tmp = w.plan.temp .. '/overlay_' .. (#w.overlay + 1)
  w.overlay[#w.overlay + 1] = { path = path, tmp = tmp }
  w.overlayDisk[path] = tmp
  return tmp
end

function ops.readdir(w, _, path)
  path = tostring(path):gsub('[/\\]+$', '')
  local real = (w.plan.serverRoot and not path:match('^%a:[/\\]') and not path:match('^/')) and (w.plan.serverRoot .. '/' .. path) or path
  return rt.readdir(real)
end

function ops.evaldone(w, _, id, ok, blob)
  w.evals[id] = { ok = ok, blob = blob }
end
function ops.shim(w, res, op, ...)
  local fn = w.shims and w.shims[op]
  if not fn then error('no shim operation ' .. tostring(op)) end
  return fn(w, res, ...)
end
