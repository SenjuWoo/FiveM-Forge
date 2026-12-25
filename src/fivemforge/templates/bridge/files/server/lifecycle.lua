--[[
    Every adapter reports to these functions, so that {{name}}:loaded and {{name}}:unloaded fire exactly once per
    character on every framework, also after a restart of this resource.
]]
Adapter = {}

local loaded = {} ---@type table<integer, string>
--@if job=yes
local jobs = {} ---@type table<integer, string> what was announced last

local function describe(job) return job and ('%s:%s:%s'):format(job.name, job.grade, job.duty) or 'none' end
--@end

---@param src integer
---@param charId string|integer|nil
function CharacterLoaded(src, charId)
    charId = charId and tostring(charId)
    if not charId or loaded[src] == charId then return end

    loaded[src] = charId
--@if items=yes
    -- With ox_inventory the character is there before its items are.
    if GetResourceState('ox_inventory') == 'started' then
        local deadline = GetGameTimer() + 10000
        while not exports.ox_inventory:GetInventory(src) and GetGameTimer() < deadline do Wait(50) end
        if loaded[src] ~= charId then return end
    end

--@end
--@if job=yes
    jobs[src] = describe(Adapter.getJob(src))
--@end
    TriggerEvent('{{name}}:loaded', src, charId)
    TriggerClientEvent('{{name}}:client:loaded', src, charId)
end

---@param src integer
function CharacterUnloaded(src)
    local charId = loaded[src]
    if not charId then return end

    loaded[src] = nil
    TriggerEvent('{{name}}:unloaded', src, charId)
    TriggerClientEvent('{{name}}:client:unloaded', src)
end
--@if job=yes

---Frameworks report a change once, twice or together with others; scripts hear of it once.
---@param src integer
function JobChanged(src)
    if not loaded[src] then return end

    local job = Adapter.getJob(src)
    if jobs[src] == describe(job) then return end
    jobs[src] = describe(job)

    TriggerEvent('{{name}}:job', src, job)
    TriggerClientEvent('{{name}}:client:job', src, job) -- for your scripts. forge: ignore EVENT-UNHANDLED
end
--@end

---@param src integer
---@return boolean
function Bridge.isLoaded(src) return loaded[src] ~= nil end

AddEventHandler('playerDropped', function() CharacterUnloaded(source) end)

CreateThread(function() -- players who were here before this resource started
    for _, id in ipairs(GetPlayers()) do
        local src = tonumber(id) --[[@as integer]]
        CharacterLoaded(src, Adapter.charId(src))
    end
end)
