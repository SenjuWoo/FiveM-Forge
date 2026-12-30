local seen = {} ---@type table<integer, string> vehicles whose work was looked up, with their plate

---The vehicle a player drives, as the server sees it.
---@param src integer
---@return integer?
local function drives(src)
    local ped = GetPlayerPed(src)
    local vehicle = ped ~= 0 and GetVehiclePedIsIn(ped, false) or 0
    return vehicle ~= 0 and GetPedInVehicleSeat(vehicle, -1) == ped and vehicle or nil
end

---The workshop and the vehicle when the player stands in it at the wheel and may work there.
---@param src integer
---@param shopId any
---@return Workshop?
---@return integer? vehicle
---@return string? why a key in locales/ when it is not possible
local function shopAt(src, shopId)
    local shop = type(shopId) == 'string' and Config.Workshops[shopId]
    local vehicle = shop and Guard.near(src, shop.place, Config.Radius + 4.0) and drives(src)
    if not shop or not vehicle then return nil, nil, 'refused' end

    if shop.job then
        local job = Framework.job(src)
        if not job or job.name ~= shop.job or job.grade < (shop.grade or 0) or shop.duty and not job.duty then return nil, nil, 'staff_only' end
    end
    return shop, vehicle
end

---@return string? why nil when the menu may open, else a key in locales/
lib.callback.register('{{name}}:open', function(src, shopId)
    if not Guard.allow(src, 'open', 1, 3) then return 'slow_down' end
    local shop, vehicle, why = shopAt(src, shopId)
    if not shop or not vehicle then return why end
    return not Garage.owned(vehicle, Garage.plate(vehicle)) and 'not_owned' or nil
end)

---First the money, then the part. When the part cannot be kept, the money goes back.
---@param src integer
---@param vehicle integer
---@param plate string
---@param change Change
---@param price integer
---@return string result a key in locales/
local function fit(src, vehicle, plate, change, price)
    if not Garage.owned(vehicle, plate) then return 'not_owned' end
    local work = Garage.work(plate)
    if not Garage.merge(work, change) then return 'already' end
    if price > 0 and not Framework.removeMoney(src, Config.Account, price, '{{name}}') then return 'no_money' end

    local fine, problem = pcall(Garage.save, plate, work)
    if not fine then
        print(('^1The work on %s was not kept: %s^7'):format(plate, problem))
        if price > 0 then Framework.addMoney(src, Config.Account, price, '{{name}}') end
        return 'refused'
    end
    if DoesEntityExist(vehicle) then Garage.show(vehicle, { props = change.props, stance = change.stance and work.stance }) end
    return 'fitted'
end

---@return string result a key in locales/
lib.callback.register('{{name}}:fit', function(src, shopId, key, choice)
    if not Guard.allow(src, 'fit', 2, 5) then return 'slow_down' end

    local shop, vehicle, why = shopAt(src, shopId)
    if not shop or not vehicle then return why end
    local item, menu = Items.get(key)
    local number = item and Guard.int(choice, 1, Items.count(item))
    if not item or not menu or not number or not Items.offered(shop, menu) then return 'refused' end

    local plate, price = Garage.plate(vehicle), Items.price(shop, item, number)
    local ran, result = Guard.exclusive('vehicle:' .. plate, function() return fit(src, vehicle, plate, Items.change(item, number), price) end)
    if ran and result == 'fitted' then TriggerEvent('{{name}}:fitted', src, shopId, plate, item.key, number, price) end
    return ran and result or 'slow_down'
end)

---Somebody got in: a vehicle that came out of a garage gets back what was done to it. The server looks itself which vehicle that is.
RegisterNetEvent('{{name}}:gotIn', function()
    local src = source
    if not Guard.allow(src, 'gotIn', 0.5, 4) then return end

    local vehicle = drives(src)
    if not vehicle then return end
    local plate = Garage.plate(vehicle)
    if seen[vehicle] == plate then return end

    seen[vehicle] = plate
    local fine, work = pcall(Garage.work, plate)
    if not fine then
        seen[vehicle] = nil
        return
    end
    if DoesEntityExist(vehicle) and Garage.plate(vehicle) == plate then Garage.show(vehicle, work) end
end)

AddEventHandler('entityRemoved', function(entity) seen[entity] = nil end)
