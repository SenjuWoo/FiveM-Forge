if Bridge.framework ~= 'esx' then return end

-- forge: ignore DEPENDENCY
local ESX = exports.es_extended:getSharedObject()

function Adapter.charId(src)
    local player = ESX.GetPlayerFromId(src)
    return player and player.identifier
end

function Adapter.getName(src)
    local player = ESX.GetPlayerFromId(src)
    return player and player.getName()
end

AddEventHandler('esx:playerLoaded', function(src, player) CharacterLoaded(src, player.identifier) end)
AddEventHandler('esx:playerLogout', function(src) CharacterUnloaded(src) end)
--@if money=yes

local ACCOUNTS = { cash = 'money', bank = 'bank' }

function Adapter.getMoney(src, account)
    local player = ESX.GetPlayerFromId(src)
    return player and player.getAccount(ACCOUNTS[account]).money or 0
end

function Adapter.addMoney(src, account, amount, reason)
    return ESX.GetPlayerFromId(src).addAccountMoney(ACCOUNTS[account], amount, reason) ~= false -- nil before ESX 1.15
end

function Adapter.removeMoney(src, account, amount, reason)
    return ESX.GetPlayerFromId(src).removeAccountMoney(ACCOUNTS[account], amount, reason) ~= false
end
--@end
--@if items=yes

function Adapter.itemCount(src, item)
    local player = ESX.GetPlayerFromId(src)
    local entry = player and player.getInventoryItem(item)
    return entry and entry.count or 0
end

function Adapter.canCarry(src, item, count) return ESX.GetPlayerFromId(src).canCarryItem(item, count) == true end

function Adapter.addItem(src, item, count) return ESX.GetPlayerFromId(src).addInventoryItem(item, count) ~= false end

function Adapter.removeItem(src, item, count) return ESX.GetPlayerFromId(src).removeInventoryItem(item, count) ~= false end

function Adapter.onUse(item, fn)
    ESX.RegisterUsableItem(item, function(src, _, data)
        data = type(data) == 'table' and data or {} -- filled in by ox_inventory only
        fn(src, data.slot, data.metadata)
    end)
end
--@end
--@if job=yes

function Adapter.getJob(src)
    local player = ESX.GetPlayerFromId(src)
    local job = player and player.getJob()
    if not job then return nil end

    return {
        name = job.name,
        label = job.label,
        grade = job.grade,
        gradeLabel = job.grade_label,
        duty = job.onDuty ~= false, -- without a duty system everybody is on duty
        boss = job.grade_name == 'boss',
    }
end

function Adapter.setJob(src, name, grade)
    if not ESX.DoesJobExist(name, grade) then return false end
    ESX.GetPlayerFromId(src).setJob(name, grade)
    return true
end

function Adapter.setDuty(src, onDuty)
    local player = ESX.GetPlayerFromId(src)
    local job = player.getJob()
    player.setJob(job.name, job.grade, onDuty)
end

function Adapter.countOnDuty(name)
    local count = 0
    for _, player in ipairs(ESX.GetExtendedPlayers('job', name)) do
        if player.job.onDuty ~= false then count = count + 1 end
    end
    return count
end

AddEventHandler('esx:setJob', function(src) JobChanged(src) end)
--@end
--@if licences=yes

function Adapter.hasLicence(src, licence)
    return MySQL.scalar.await('SELECT 1 FROM user_licenses WHERE type = ? AND owner = ?', { licence, Adapter.charId(src) }) ~= nil
end

function Adapter.giveLicence(src, licence)
    return MySQL.update.await('INSERT IGNORE INTO user_licenses (type, owner) VALUES (?, ?)', { licence, Adapter.charId(src) }) == 1
end

function Adapter.takeLicence(src, licence)
    return MySQL.update.await('DELETE FROM user_licenses WHERE type = ? AND owner = ?', { licence, Adapter.charId(src) }) == 1
end
--@end
--@if vehicles=yes

function Adapter.vehicles(charId)
    local rows = MySQL.query.await('SELECT plate, vehicle, stored FROM owned_vehicles WHERE owner = ?', { charId })
    for i, row in ipairs(rows) do
        rows[i] = { plate = row.plate, model = json.decode(row.vehicle).model, stored = row.stored == true or row.stored == 1 }
    end
    return rows
end

function Adapter.plateTaken(plate) return MySQL.scalar.await('SELECT 1 FROM owned_vehicles WHERE plate = ?', { plate }) ~= nil end

function Adapter.giveVehicle(_, charId, vehicle)
    vehicle.props.model, vehicle.props.plate = joaat(vehicle.model), vehicle.plate
    return MySQL.update.await('INSERT INTO owned_vehicles (owner, plate, vehicle, type, stored, parking) VALUES (?, ?, ?, ?, ?, ?)',
        { charId, vehicle.plate, json.encode(vehicle.props), vehicle.type, vehicle.garage and 1 or 0, vehicle.garage }) == 1
end
--@end
--@if notify=yes

function Adapter.notify(src, message, kind)
    local player = ESX.GetPlayerFromId(src)
    if player then player.showNotification(message, kind) end
end
--@end
