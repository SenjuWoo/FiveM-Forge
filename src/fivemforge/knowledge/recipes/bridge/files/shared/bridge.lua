--[[
    Finds the script that does a job on this server and calls it. This resource needs none of them.
        setr {{ident}}:<job> "<resource>"     use this one, when several run
        setr {{ident}}:<job> "none"           use none of them
]]
Bridge = Bridge or {}

---@class BridgeScript
---@field [1] string resource
---@field [2] fun(...): any
---@field builtin boolean? comes with a framework: only used when nothing else does the job

local told = {} ---@type table<string, boolean>

local function tell(message)
    if told[message] then return end
    told[message] = true
    print(('^3%s^7'):format(message))
end

---Another resource answers for this name (`provide`), like qb-fuel for LegacyFuel.
---@param name string
---@return boolean
local function isAlias(name)
    for i = 0, GetNumResourceMetadata(name, 'provide') - 1 do
        if GetResourceMetadata(name, 'provide', i) == name then return true end
    end
    return false
end

---@param job string
---@param scripts BridgeScript[]
---@return BridgeScript?
local function pick(job, scripts)
    local wanted = GetConvar(('{{ident}}:%s'):format(job), 'auto')
    if wanted == 'none' then return nil end

    local found, second, builtin, alias
    for _, script in ipairs(scripts) do
        local name = script[1]
        if GetResourceState(name) == 'started' then
            if name == wanted then return script end
            if script.builtin then
                builtin = builtin or script
            elseif isAlias(name) then
                alias = alias or script
            elseif found then
                second = second or script
            else
                found = script
            end
        end
    end

    if wanted ~= 'auto' then
        tell(('{{ident}}:%s is "%s", which does not run or is not known here'):format(job, wanted))
    elseif second then
        tell(('%s and %s both do %s; %s is used. setr {{ident}}:%s "<name>" picks one'):format(found[1], second[1], job, found[1], job))
    end
    return found or alias or builtin
end

---Calls the script that does this job. An error in it is printed once and counts as not done.
---@param job string
---@param scripts BridgeScript[]
---@return boolean done
---@return any ... what the script answered
function Bridge.call(job, scripts, ...)
    local script = pick(job, scripts)
    if not script then return false end

    local result = table.pack(pcall(script[2], ...))
    if result[1] then return table.unpack(result, 1, result.n) end
    tell(('%s failed: %s'):format(script[1], result[2]))
    return false
end
