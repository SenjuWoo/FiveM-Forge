---The shop when the player stands at its counter.
---@param src integer
---@param shopId any what the client sent
---@return Shop?
local function shopAt(src, shopId)
    local shop = type(shopId) == 'string' and Config.Shops[shopId]
    if not shop or TestDrive.running(src) then return nil end
    return Guard.near(src, shop.counter, Config.Distance + 3.0) and shop or nil
end

---@param shop Shop
---@param model any
---@param colour any
---@return ShopVehicle?
---@return integer? paint the number of the colour in the game
local function choice(shop, model, colour)
    local wanted = Config.Colours[Guard.int(colour, 1, #Config.Colours)]
    for _, vehicle in ipairs(shop.vehicles) do
        if wanted and vehicle.model == model then return vehicle, wanted.id end
    end
end

---@return { left: table<string, integer>, seconds: integer }? data nil when the player cannot use this shop
lib.callback.register('{{name}}:open', function(src, shopId)
    if not Guard.allow(src, 'open', 1, 3) or not shopAt(src, shopId) then return nil end
    return { left = Stock.left(shopId), seconds = Config.TestDrive.seconds }
end)

---First the vehicle, then the money: a customer who leaves or cannot pay costs one row, which is deleted again. The other
---way round, a database that fails or a server that stops would keep the money.
---@param src integer
---@param owner string
---@param shopId string
---@param vehicle ShopVehicle
---@param paint integer
---@return string result a key in locales/
local function buy(src, owner, shopId, vehicle, paint)
    local shop, price = Config.Shops[shopId], vehicle.price
    if Framework.getMoney(src, Config.Account) < price then return 'no_money' end
    if not Stock.take(shopId, vehicle) then return 'sold_out' end

    local props = { color1 = paint, color2 = paint }
    local fine, owned = pcall(Vehicles.create, owner, vehicle.model, shop.garage, props)
    if not fine or not owned then
        print(('^1No row for the %s of %s: %s^7'):format(vehicle.model, owner, owned))
        Stock.giveBack(shopId, vehicle)
        return 'refused'
    end

    local here = Framework.charId(src) == owner -- the customer may have left while the database worked, or play another character
    if not here or price > 0 and not Framework.removeMoney(src, Config.Account, price, '{{name}}') then
        Vehicles.delete(owned)
        Stock.giveBack(shopId, vehicle)
        return 'no_money'
    end

    TriggerEvent('{{name}}:bought', src, shopId, vehicle.model, price, owned.plate)
    return Vehicles.bringOut(src, owned, vehicle.model, props, shop.delivery) and 'bought' or 'bought_garage'
end

---Runs fn(owner, shop, vehicle, paint) for a customer at the counter who chose something the shop has.
---The lock is on the character, not on the player id: it holds through a reconnect.
---@param src integer
---@param shopId any
---@param model any
---@param colour any
---@param fn fun(owner: string, shop: Shop, vehicle: ShopVehicle, paint: integer): string
---@return string result a key in locales/
local function serve(src, shopId, model, colour, fn)
    if not Guard.allow(src, 'serve', 0.5, 2) then return 'slow_down' end

    local shop, owner = shopAt(src, shopId), Framework.charId(src)
    if not shop or not owner then return 'refused' end
    local vehicle, paint = choice(shop, model, colour)
    if not vehicle or not paint then return 'refused' end

    local ran, result = Guard.exclusive('customer:' .. owner, function() return fn(owner, shop, vehicle, paint) end)
    return ran and result or 'slow_down'
end

---@return string result a key in locales/
lib.callback.register('{{name}}:buy', function(src, shopId, model, colour)
    return serve(src, shopId, model, colour, function(owner, _, vehicle, paint) return buy(src, owner, shopId, vehicle, paint) end)
end)

---@return string result a key in locales/
lib.callback.register('{{name}}:testDrive', function(src, shopId, model, colour)
    return serve(src, shopId, model, colour, function(_, shop, vehicle, paint)
        return shop.testDrive and TestDrive.start(src, vehicle.model, paint, shop.testDrive, shop.counter) or 'refused'
    end)
end)
