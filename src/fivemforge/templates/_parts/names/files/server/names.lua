-- The name other players may see. The name of the FiveM account tells everybody who plays a character, so it is only shown
-- when you choose that.
Names = {}

local SHOW <const> = '{{names}}' -- character = the name of the character, id = "ID 12", account = the name of the FiveM account

---@type { [1]: string, [2]: fun(src: integer): string? }[] the first one that runs is asked; qbx_core also answers as qb-core
local CORES <const> = {
    { 'qbx_core', function(src)
        local player = exports.qbx_core:GetPlayer(src)
        local info = player and player.PlayerData.charinfo
        return info and ('%s %s'):format(info.firstname, info.lastname)
    end },
    { 'ox_core', function(src)
        local player = exports.ox_core:GetPlayer(src)
        return player and player.charId and exports.ox_core:CallPlayer(src, 'get', 'name')
    end },
    { 'es_extended', function(src)
        local player = exports.es_extended:getSharedObject().GetPlayerFromId(src)
        return player and player.getName()
    end },
    { 'qb-core', function(src)
        local player = exports['qb-core']:GetPlayer(src)
        local info = player and player.PlayerData.charinfo
        return info and ('%s %s'):format(info.firstname, info.lastname)
    end },
}

---@param src integer
---@return string never empty: without a framework or a character it is "ID 12"
function Names.of(src)
    if SHOW == 'account' then return GetPlayerName(src) or ('ID %d'):format(src) end
    if SHOW == 'character' then
        for _, core in ipairs(CORES) do
            if GetResourceState(core[1]) == 'started' then
                local answered, name = pcall(core[2], src)
                if answered and name then return name end
                break
            end
        end
    end
    return ('ID %d'):format(src)
end
