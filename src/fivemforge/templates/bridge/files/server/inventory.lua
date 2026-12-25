-- ox_inventory runs on ESX, Qbox, ox_core, ND_Core and without a framework, and then it owns the items.
if GetResourceState('ox_inventory') == 'started' or GetResourceState('ox_inventory') == 'starting' then
    local inventory = exports.ox_inventory

    function Adapter.itemCount(src, item) return inventory:GetItemCount(src, item) or 0 end

    function Adapter.canCarry(src, item, count) return inventory:CanCarryItem(src, item, count) == true end

    function Adapter.addItem(src, item, count, metadata) return (inventory:AddItem(src, item, count, metadata)) == true end

    function Adapter.removeItem(src, item, count) return (inventory:RemoveItem(src, item, count)) == true end

    if not Adapter.onUse then
        local usable = {}

        function Adapter.onUse(item, fn) usable[item] = fn end

        AddEventHandler('ox_inventory:usedItem', function(src, item, slot, metadata)
            if usable[item] then usable[item](src, slot, metadata) end
        end)
    end
elseif not Adapter.itemCount then
    function Adapter.itemCount() return 0 end

    function Adapter.canCarry() return false end

    function Adapter.addItem() return false end

    function Adapter.removeItem() return false end

    function Adapter.onUse() end
end
