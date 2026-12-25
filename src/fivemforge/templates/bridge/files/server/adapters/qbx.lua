if Bridge.framework ~= 'qbx' then return end

local core = exports.qbx_core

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

function Adapter.getMoney(src, account) return core:GetMoney(src, account) or 0 end

function Adapter.addMoney(src, account, amount, reason) return core:AddMoney(src, account, amount, reason) == true end

function Adapter.removeMoney(src, account, amount, reason) return core:RemoveMoney(src, account, amount, reason) == true end
--@end
--@if items=yes

function Adapter.onUse(item, fn)
    core:CreateUseableItem(item, function(src, used) fn(src, used.slot, used.metadata) end)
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
        grade = job.grade.level,
        gradeLabel = job.grade.name,
        duty = job.onduty == true,
        boss = job.isboss == true,
    }
end

function Adapter.setJob(src, name, grade) return (core:SetJob(src, name, grade)) == true end

function Adapter.setDuty(src, onDuty) core:SetJobDuty(src, onDuty) end

function Adapter.countOnDuty(name) return (core:GetDutyCountJob(name)) or 0 end

AddEventHandler('QBCore:Server:OnJobUpdate', function(src) JobChanged(src) end)
AddEventHandler('QBCore:Server:SetDuty', function(src) JobChanged(src) end)
--@end
--@if licences=yes

local function setLicence(src, licence, value)
    local licences = core:GetMetadata(src, 'licences') or {}
    if (licences[licence] == true) == value then return false end

    licences[licence] = value
    core:SetMetadata(src, 'licences', licences)
    return true
end

function Adapter.hasLicence(src, licence) return (core:GetMetadata(src, 'licences') or {})[licence] == true end

function Adapter.giveLicence(src, licence) return setLicence(src, licence, true) end

function Adapter.takeLicence(src, licence) return setLicence(src, licence, false) end
--@end
--@if vehicles=yes

local garaged = 1

function Adapter.vehicles(charId)
    local list = {}
    for i, vehicle in ipairs(exports.qbx_vehicles:GetPlayerVehicles({ citizenid = charId })) do
        list[i] = { plate = vehicle.props.plate, model = joaat(vehicle.modelName), stored = vehicle.state == garaged }
    end
    return list
end

function Adapter.plateTaken(plate) return exports.qbx_vehicles:DoesPlayerVehiclePlateExist(plate) end

function Adapter.giveVehicle(_, charId, vehicle)
    vehicle.props.plate = vehicle.plate
    return exports.qbx_vehicles:CreatePlayerVehicle({ model = vehicle.model, citizenid = charId, garage = vehicle.garage, props = vehicle.props }) ~= nil
end
--@end
--@if notify=yes

function Adapter.notify(src, message, kind) core:Notify(src, message, kind) end
--@end
