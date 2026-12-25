---@type BridgeScript[]
local menus = {
    { 'illenium-appearance', function() TriggerEvent('illenium-appearance:client:openClothingShopMenu') end },
    { 'qb-clothing', function() TriggerEvent('qb-clothing:client:openMenu') end },
    { 'esx_skin', function() TriggerEvent('esx_skin:openSaveableMenu') end },
}

---@type BridgeScript[]
local skins = {
    { 'illenium-appearance', function() TriggerEvent('illenium-appearance:client:reloadSkin', true) end },
    { 'qb-clothing', function() exports['qb-clothing']:reloadSkin(GetEntityHealth(PlayerPedId())) end },
    { 'esx_skin', function()
        exports.es_extended:getSharedObject().TriggerServerCallback('esx_skin:getPlayerSkin', function(skin)
            if skin then TriggerEvent('skinchanger:loadSkin', skin) end
        end)
    end },
}

---Opens the clothing menu. Who may use it, and what it costs, your server script decides before.
---@return boolean opened
function Bridge.openClothing() return (Bridge.call('clothing', menus)) end

---Puts the saved look back on, for example after a uniform or a new model.
---@return boolean asked
function Bridge.reloadSkin() return (Bridge.call('clothing', skins)) end
