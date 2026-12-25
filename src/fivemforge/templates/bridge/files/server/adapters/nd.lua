if Bridge.framework ~= 'nd' then return end

local core = exports.ND_Core

function Adapter.charId(src)
    local player = core:getPlayer(src)
    return player and player.id
end

function Adapter.getName(src)
    local player = core:getPlayer(src)
    return player and ('%s %s'):format(player.firstname, player.lastname)
end

AddEventHandler('ND:characterLoaded', function(character) CharacterLoaded(character.source, character.id) end)
AddEventHandler('ND:characterUnloaded', function(src) CharacterUnloaded(src) end)
--@if money=yes

function Adapter.getMoney(src, account)
    local player = core:getPlayer(src)
    return player and player[account] or 0
end

function Adapter.addMoney(src, account, amount, reason) return core:getPlayer(src).addMoney(account, amount, reason) == true end

function Adapter.removeMoney(src, account, amount, reason) return core:getPlayer(src).deductMoney(account, amount, reason) == true end
--@end
--@if job=yes

---Grades start at 1. ND_Core has no duty state, so everybody with a job is on duty.
function Adapter.getJob(src)
    local player = core:getPlayer(src)
    if not player then return nil end

    local name, group = player.getJob()
    if not name then return nil end
    return { name = name, label = group.label, grade = group.rank, gradeLabel = tostring(group.rankName), duty = true, boss = group.isBoss == true }
end

function Adapter.setJob(src, name, grade)
    local group = core:getGroupData(name)
    if not group or not group.ranks[grade] and not group.ranks[tostring(grade)] then return false end
    return core:getPlayer(src).setJob(name, grade) ~= nil
end

function Adapter.setDuty() end

function Adapter.countOnDuty(name) return #core:getPlayers('job', name, true) end

AddEventHandler('ND:updateCharacter', function(character, key)
    if key ~= 'job' and key ~= 'groups' then return end -- 'groups' when a job is taken away
    SetTimeout(0, function() JobChanged(character.source) end) -- setJob removes the old job first; wait for the new one
end)
--@end
--@if licences=yes

local function find(player, licence)
    for i, entry in ipairs(player.getMetadata('licenses') or {}) do
        if entry.type == licence and entry.status == 'valid' and entry.expires > os.time() then return i, entry end
    end
end

function Adapter.hasLicence(src, licence) return find(core:getPlayer(src), licence) ~= nil end

function Adapter.giveLicence(src, licence)
    local player = core:getPlayer(src)
    if find(player, licence) then return false end
    player.createLicense(licence)
    return true
end

function Adapter.takeLicence(src, licence)
    local player = core:getPlayer(src)
    local _, entry = find(player, licence)
    if not entry then return false end
    player.updateLicense(entry.identifier, { status = 'revoked' })
    return true
end
--@end
--@if vehicles=yes

function Adapter.vehicles(charId)
    local list = {}
    for i, vehicle in ipairs(core:getVehicles(tonumber(charId))) do
        list[i] = { plate = vehicle.plate, model = vehicle.properties.model, stored = vehicle.stored == true or vehicle.stored == 1 }
    end
    return list
end

function Adapter.plateTaken(plate) return MySQL.scalar.await('SELECT 1 FROM nd_vehicles WHERE plate = ?', { plate }) ~= nil end

function Adapter.giveVehicle(_, charId, vehicle)
    vehicle.props.model = joaat(vehicle.model)
    return core:setVehicleOwned(tonumber(charId), vehicle.props, vehicle.garage ~= nil, vehicle.plate) ~= nil
end
--@end
--@if notify=yes

function Adapter.notify(src, message, kind)
    TriggerClientEvent('ox_lib:notify', src, { description = message, type = kind })
end
--@end
