if Bridge.framework ~= 'qb' then return end

local core = exports['qb-core']

---The live character data; the exports of qb-core hand out copies, so it is read again for every call.
local function data(src)
    local player = core:GetPlayer(src)
    return player and player.PlayerData
end

function Adapter.charId(src)
    local d = data(src)
    return d and d.citizenid
end

function Adapter.getName(src)
    local d = data(src)
    return d and ('%s %s'):format(d.charinfo.firstname, d.charinfo.lastname)
end

AddEventHandler('QBCore:Server:PlayerLoaded', function(player) CharacterLoaded(player.PlayerData.source, player.PlayerData.citizenid) end)
AddEventHandler('QBCore:Server:OnPlayerUnload', function(src) CharacterUnloaded(src) end)
--@if money=yes

function Adapter.getMoney(src, account)
    local d = data(src)
    return d and d.money[account] or 0
end

function Adapter.addMoney(src, account, amount, reason) return core:GetPlayer(src).Functions.AddMoney(account, amount, reason) == true end

function Adapter.removeMoney(src, account, amount, reason) return core:GetPlayer(src).Functions.RemoveMoney(account, amount, reason) == true end
--@end
--@if items=yes

local inventory = exports['qb-inventory']

function Adapter.itemCount(src, item) return inventory:GetItemCount(src, item) or 0 end

function Adapter.canCarry(src, item, count) return (inventory:CanAddItem(src, item, count)) == true end

function Adapter.addItem(src, item, count, metadata) return inventory:AddItem(src, item, count, false, metadata, '{{name}}') == true end

---qb-inventory takes from one stack only, so this walks the stacks and gives everything back when one step fails.
function Adapter.removeItem(src, item, count)
    local left = count
    while left > 0 do
        local stack = inventory:GetItemByName(src, item)
        local take = stack and math.min(left, stack.amount)
        if not take or not inventory:RemoveItem(src, item, take, stack.slot, '{{name}}') then
            if left < count then inventory:AddItem(src, item, count - left, false, nil, '{{name}} rollback') end
            return false
        end
        left = left - take
    end
    return true
end

function Adapter.onUse(item, fn)
    core:CreateUseableItem(item, function(src, used) fn(src, used.slot, used.info) end)
end
--@end
--@if job=yes

function Adapter.getJob(src)
    local d = data(src)
    local job = d and d.job
    if not job then return nil end

    return {
        name = job.name,
        label = job.label,
        grade = tonumber(job.grade.level),
        gradeLabel = job.grade.name,
        duty = job.onduty == true,
        boss = job.isboss == true,
    }
end

function Adapter.setJob(src, name, grade)
    local job = core:GetShared('Jobs')[name]
    if not job or not job.grades[tostring(grade)] then return false end -- SetJob takes a wrong grade and makes it 'No Grades'
    return core:GetPlayer(src).Functions.SetJob(name, grade) == true
end

function Adapter.setDuty(src, onDuty) core:GetPlayer(src).Functions.SetJobDuty(onDuty) end

function Adapter.countOnDuty(name) return core:GetDutyCount(name) or 0 end

AddEventHandler('QBCore:Server:OnJobUpdate', function(src) JobChanged(src) end)
AddEventHandler('QBCore:Server:SetDuty', function(src) JobChanged(src) end)
--@end
--@if licences=yes

local function setLicence(src, licence, value)
    local licences = data(src).metadata.licences or {}
    if (licences[licence] == true) == value then return false end

    licences[licence] = value
    core:GetPlayer(src).Functions.SetMetaData('licences', licences)
    return true
end

function Adapter.hasLicence(src, licence) return (data(src).metadata.licences or {})[licence] == true end

function Adapter.giveLicence(src, licence) return setLicence(src, licence, true) end

function Adapter.takeLicence(src, licence) return setLicence(src, licence, false) end
--@end
--@if vehicles=yes

function Adapter.vehicles(charId)
    local rows = MySQL.query.await('SELECT plate, vehicle, state FROM player_vehicles WHERE citizenid = ?', { charId })
    for i, row in ipairs(rows) do
        rows[i] = { plate = row.plate, model = joaat(row.vehicle), stored = row.state == 1 }
    end
    return rows
end

function Adapter.plateTaken(plate) return MySQL.scalar.await('SELECT 1 FROM player_vehicles WHERE plate = ?', { plate }) ~= nil end

function Adapter.giveVehicle(src, charId, vehicle)
    vehicle.props.model, vehicle.props.plate = joaat(vehicle.model), vehicle.plate
    return MySQL.insert.await('INSERT INTO player_vehicles (license, citizenid, vehicle, hash, mods, plate, garage, state) VALUES (?, ?, ?, ?, ?, ?, ?, ?)', {
        data(src).license, charId, vehicle.model, tostring(joaat(vehicle.model)), json.encode(vehicle.props), vehicle.plate, vehicle.garage, vehicle.garage and 1 or 0,
    }) ~= nil
end
--@end
--@if notify=yes

function Adapter.notify(src, message, kind)
    TriggerClientEvent('QBCore:Notify', src, message, kind == 'info' and 'primary' or kind)
end
--@end
