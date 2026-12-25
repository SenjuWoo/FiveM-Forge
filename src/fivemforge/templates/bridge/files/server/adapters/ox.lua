if Bridge.framework ~= 'ox' then return end

local core = exports.ox_core -- the exports that @ox_core/lib/init.lua calls

function Adapter.charId(src)
    local player = core:GetPlayer(src)
    return player and player.charId
end

function Adapter.getName(src) return Adapter.charId(src) and core:CallPlayer(src, 'get', 'name') end

AddEventHandler('ox:playerLoaded', function(src, _, charId) CharacterLoaded(src, charId) end)
AddEventHandler('ox:playerLogout', function(src) CharacterUnloaded(src) end)
--@if money=yes

-- Cash is the item `money`, the bank is the account of the character.
local function account(src) return core:GetCharacterAccount(Adapter.charId(src)).accountId end

function Adapter.getMoney(src, kind)
    if not Adapter.charId(src) then return 0 end
    if kind == 'cash' then return exports.ox_inventory:GetItemCount(src, 'money') or 0 end
    return core:CallAccount(account(src), 'get', 'balance') or 0
end

function Adapter.addMoney(src, kind, amount, reason)
    if kind == 'cash' then return (exports.ox_inventory:AddItem(src, 'money', amount)) == true end
    return core:CallAccount(account(src), 'addBalance', { amount = amount, message = reason }).success == true
end

function Adapter.removeMoney(src, kind, amount, reason)
    if kind == 'cash' then return (exports.ox_inventory:RemoveItem(src, 'money', amount)) == true end
    return core:CallAccount(account(src), 'removeBalance', { amount = amount, message = reason }).success == true
end
--@end
--@if job=yes

---The group of the type job. Its grades start at 1.
function Adapter.getJob(src)
    local found = Adapter.charId(src) and core:CallPlayer(src, 'getGroupByType', 'job')
    if not found or not found[1] then return nil end

    local name, grade = found[1], found[2]
    local group = GlobalState['group.' .. name]
    local roles = group.accountRoles or {}
    return {
        name = name,
        label = group.label,
        grade = grade,
        gradeLabel = group.grades[grade] or group.grades[tostring(grade)],
        duty = core:CallPlayer(src, 'get', 'activeGroup') == name,
        boss = (roles[grade] or roles[tostring(grade)]) == 'owner',
    }
end

function Adapter.setJob(src, name, grade)
    local current = core:CallPlayer(src, 'getGroupByType', 'job')
    local previous = current and current[1] ~= name and current or nil
    if previous then core:CallPlayer(src, 'setGroup', previous[1], 0) end -- one job at a time
    if core:CallPlayer(src, 'setGroup', name, grade) == true then return true end

    if previous then core:CallPlayer(src, 'setGroup', previous[1], previous[2]) end
    return false
end

function Adapter.setDuty(src, onDuty)
    local job = Adapter.getJob(src)
    if job then core:CallPlayer(src, 'setActiveGroup', onDuty and job.name or nil) end
end

function Adapter.countOnDuty(name) return GlobalState[name .. ':activeCount'] or 0 end

AddEventHandler('ox:setGroup', function(src) JobChanged(src) end)
AddEventHandler('ox:setActiveGroup', function(src) JobChanged(src) end)
--@end
--@if licences=yes

function Adapter.hasLicence(src, licence) return core:CallPlayer(src, 'getLicense', licence) ~= nil end

function Adapter.giveLicence(src, licence) return core:CallPlayer(src, 'addLicense', licence) == true end

function Adapter.takeLicence(src, licence) return Adapter.hasLicence(src, licence) and core:CallPlayer(src, 'removeLicense', licence) == true end
--@end
--@if vehicles=yes

function Adapter.vehicles(charId)
    local rows = MySQL.query.await('SELECT plate, model, stored FROM vehicles WHERE owner = ?', { tonumber(charId) })
    for i, row in ipairs(rows) do
        rows[i] = { plate = row.plate, model = joaat(row.model), stored = row.stored ~= nil and row.stored ~= 'impound' }
    end
    return rows
end

function Adapter.plateTaken(plate) return MySQL.scalar.await('SELECT 1 FROM vehicles WHERE plate = ?', { plate }) ~= nil end

function Adapter.giveVehicle(_, charId, vehicle)
    return core:CreateVehicle({
        model = vehicle.model,
        owner = tonumber(charId),
        plate = vehicle.plate,
        stored = vehicle.garage,
        properties = vehicle.props,
    }) ~= nil
end
--@end
--@if notify=yes

function Adapter.notify(src, message, kind)
    TriggerClientEvent('ox_lib:notify', src, { description = message, type = kind })
end
--@end
