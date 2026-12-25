local core, procs, chat = {}, {}, {}
local Proc = {}
Proc.__index = Proc
function core.hasRole(src, role) return IsPlayerAceAllowed(src, 'hub.' .. role) end
function core.proc(name)
    return setmetatable({ name = name }, Proc)
end
function Proc:handle(fn) procs[self.name] = { run = fn, name = self.name } return self end
core.commands = chat
function core.chat(def)
    chat[def.name] = def
    RegisterCommand(def.name, function(src, args, raw)
        local c = chat[def.name]
        if c.role and not core.hasRole(src, c.role) then return end
        c.run(src, args, raw)
    end)
end
local function invoke(src, name, ...)
    local p = procs[name]
    if not p then return nil end
    return p.run(src, ...)
end
RegisterNetEvent('hub:proc', function(id, name, ...)
    local src = source
    TriggerClientEvent('hub:proc:' .. id, src, invoke(src, name, ...))
end)
exports('core', function() return core end)
exports('proc', function(name, fn) procs[name] = { run = fn, name = name } end)
