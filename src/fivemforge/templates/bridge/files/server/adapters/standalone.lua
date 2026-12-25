if Bridge.framework ~= 'standalone' then return end

-- No framework: the player is the character. What nobody keeps track of is answered with nothing.
function Adapter.charId(src) return GetPlayerIdentifierByType(src, 'license2') or GetPlayerIdentifierByType(src, 'license') end

function Adapter.getName(src) return GetPlayerName(src) end

AddEventHandler('playerJoining', function()
    local src = source
    CharacterLoaded(src, Adapter.charId(src))
end)
--@if money=yes

function Adapter.getMoney() return 0 end

function Adapter.addMoney() return false end

function Adapter.removeMoney() return false end
--@end
--@if job=yes

function Adapter.getJob() return nil end

function Adapter.setJob() return false end

function Adapter.setDuty() end

function Adapter.countOnDuty() return 0 end
--@end
--@if licences=yes

function Adapter.hasLicence() return false end

function Adapter.giveLicence() return false end

function Adapter.takeLicence() return false end
--@end
--@if vehicles=yes

function Adapter.vehicles() return {} end

function Adapter.plateTaken() return false end

function Adapter.giveVehicle() return false end
--@end
--@if notify=yes

function Adapter.notify(src, message) TriggerClientEvent('{{name}}:client:notify', src, message) end
--@end
