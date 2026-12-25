-- Copy this folder to ox_inventory/modules/bridge/{{name}} and set the convar inventory:framework to {{name}}.
local Inventory = require 'modules.inventory.server'
local db = require 'modules.mysql.server'
local core = exports['{{name}}']

db.setup({
    user = { table = '{{ident}}_characters', col = 'id' },
    vehicle = { table = '{{ident}}_vehicles', col = 'id' },
})

local function grades(groups)
    local list = {}
    for name, group in pairs(groups) do list[name] = group.grade end
    return list
end

local function open(src)
    local character = core:getCharacter(src)
    if not character then return end

    local inventory = Inventory(src)
    if inventory then -- the core restarted, the inventory did not
        inventory.player.groups = grades(character.groups)
        return
    end

    server.setPlayerInventory({
        source = src,
        identifier = character.charId,
        name = character.name,
        sex = character.gender,
        dateofbirth = character.birthDate,
        groups = grades(character.groups),
    })
    core:fillPocket(src)
end

AddEventHandler('{{name}}:characterLoaded', open)
AddEventHandler('{{name}}:characterUnloading', server.playerDropped)
AddEventHandler('{{name}}:groupChanged', function(src, name, grade)
    local inventory = Inventory(src)
    if inventory then inventory.player.groups[name] = grade > 0 and grade or nil end
end)

SetTimeout(500, function() -- after a restart of ox_inventory
    if GetResourceState('{{name}}') ~= 'started' then return end
    for _, src in ipairs(core:getPlayers()) do open(src) end
end)

-- The core shows changes of the item `money` as changes of the cash.
server.accounts = { money = 0 }

function server.syncInventory(inv)
    local counts = Inventory.GetAccountItemCounts(inv)
    if counts then TriggerEvent('{{name}}:pocketChanged', inv.id, counts.money) end
end

-- Food and drink: data/items.lua has the values in the scale of ESX, where 10000 is one per cent.
local effects = {}
for name, item in pairs(lib.load('data.items')) do effects[name] = item.client and item.client.status end

AddEventHandler('ox_inventory:usedItem', function(src, name)
    for status, value in pairs(effects[name] or {}) do core:addStatus(src, status, value / 10000) end
end)

function server.hasLicense(inv, name)
    return (core:getMetadata(inv.id, 'licences') or {})[name]
end

function server.buyLicense(inv, license)
    if server.hasLicense(inv, license.name) then return false, 'already_have' end
    if not core:removeMoney(inv.id, 'cash', license.price, 'licence ' .. license.name) then return false, 'can_not_afford' end

    local licences = core:getMetadata(inv.id, 'licences') or {}
    licences[license.name] = true
    core:setMetadata(inv.id, 'licences', licences)
    return true, 'have_purchased'
end

function server.isPlayerBoss(src, group) return core:hasPermission(src, group, 'withdraw') end

function server.getOwnedVehicleId(entity) return core:getVehicleId(entity) end
