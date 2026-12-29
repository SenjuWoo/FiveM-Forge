--[[
    The server keeps the state of the doors and entity sets, and every client follows it, players who join later too.
    Other resources change it through the exports, after their own permission check. A client can ask for nothing here.
]]
local DOORS <const>, SETS <const> = Interior.name .. ':doors', Interior.name .. ':sets'
local locked, active = {}, {}

for i = 1, #Interior.doors do locked[i] = Interior.doors[i].locked end
for i = 1, #Interior.sets do active[i] = Interior.sets[i].on end
GlobalState:set(DOORS, locked, true)
GlobalState:set(SETS, active, true)

---@param door integer number of the door in shared/interior.lua
---@param state boolean true locks it
---@return boolean changed
local function setDoorLocked(door, state)
    if type(state) ~= 'boolean' or locked[door] == nil then return false end
    locked[door] = state
    GlobalState:set(DOORS, locked, true)
    return true
end

---@param name string
---@param state boolean true shows it
---@return boolean changed
local function setEntitySet(name, state)
    if type(state) ~= 'boolean' then return false end
    for i = 1, #Interior.sets do
        if Interior.sets[i].name == name then
            active[i] = state
            GlobalState:set(SETS, active, true)
            return true
        end
    end
    return false
end

exports('setDoorLocked', setDoorLocked)
exports('setEntitySet', setEntitySet)
exports('isDoorLocked', function(door) return locked[door] end)

local letIn, letOut
do
    local ALONE <const> = 45000    -- plus the server id: the routing bucket of a player who has the interior alone
    local LEFT <const> = 80.0      -- metres: who is further away left in another way, by a respawn or an admin
    local before, since = {}, {}   -- where a player was, and when he went in

    ---@param player integer
    function letIn(player)
        if Interior.private and not before[player] then
            before[player], since[player] = GetPlayerRoutingBucket(player), GetGameTimer()
            SetRoutingBucketPopulationEnabled(ALONE + player, false)
            SetPlayerRoutingBucket(player, ALONE + player)
        end
        TriggerClientEvent(Interior.name .. ':go', player, true)
    end

    local function back(player)
        -- a script that moved him to another bucket in the meantime knows better
        if GetPlayerRoutingBucket(player) == ALONE + player then SetPlayerRoutingBucket(player, before[player]) end
        before[player], since[player] = nil, nil
    end

    ---@param player integer
    function letOut(player)
        if before[player] then back(player) end
        TriggerClientEvent(Interior.name .. ':go', player, false)
    end

    if Interior.private then
        AddEventHandler('playerDropped', function() before[source], since[source] = nil, nil end)
        AddEventHandler('onResourceStop', function(resource)
            if resource ~= GetCurrentResourceName() then return end
            for player in pairs(before) do back(player) end
        end)
        CreateThread(function()
            while true do
                Wait(3000)
                for player in pairs(before) do
                    local away = #(GetEntityCoords(GetPlayerPed(player)) - Interior.coords)
                    if away > LEFT and GetGameTimer() - since[player] > 15000 then back(player) end -- loading takes up to 10 seconds
                end
            end
        end)
    end
end

if Interior.teleport then
    local REACH <const> = 3.0
    local open = true

    -- For a closing time or a password: exports['{{name}}']:setEntranceOpen(false)
    exports('setEntranceOpen', function(state) open = state == true end)

    RegisterNetEvent(Interior.name .. ':use', function()
        local here = GetEntityCoords(GetPlayerPed(source))
        if #(here - Interior.coords) < REACH then
            letOut(source)
        elseif open and #(here - Interior.entrance.xyz) < REACH then
            letIn(source)
        end
    end)
end

-- For building and testing. Restricted: allow it with  add_ace group.admin command.<name of the interior> allow
RegisterCommand(Interior.name, function(source, args)
    local action, target, value = args[1], args[2], args[3]
    local done = false
    if action == 'door' then
        done = (value == 'lock' or value == 'unlock') and setDoorLocked(math.tointeger(tonumber(target)), value == 'lock')
    elseif action == 'set' then
        done = (value == 'on' or value == 'off') and setEntitySet(target, value == 'on')
    elseif (action == 'in' or action == 'out') and source > 0 then
        done = action == 'in' or Interior.entrance ~= nil
        if done and action == 'in' then letIn(source) elseif done then letOut(source) end
    end
    if done then return end

    if action == 'out' and not Interior.entrance then print(Interior.name .. ': no entrance, set `entrance` in interior.json') end
    local usage = ('%s in | out | door <1-%d> lock|unlock | set <name> on|off'):format(Interior.name, #Interior.doors)
    if source > 0 then
        TriggerClientEvent('chat:addMessage', source, { args = { usage } })
    else
        print(usage)
    end
end, true)
