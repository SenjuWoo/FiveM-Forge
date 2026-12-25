-- Vehicles with a limited stock. The database counts what was sold, so a restart does not fill the shop up again.
Stock = {}

MySQL.ready(function()
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS {{ident}}_sold (
            shop VARCHAR(50) NOT NULL,
            model VARCHAR(50) NOT NULL,
            sold INT NOT NULL DEFAULT 0,
            PRIMARY KEY (shop, model)
        )
    ]])
    for shopId, shop in pairs(Config.Shops) do
        for _, vehicle in ipairs(shop.vehicles) do
            if vehicle.stock then
                MySQL.insert.await('INSERT IGNORE INTO {{ident}}_sold (shop, model) VALUES (?, ?)', { shopId, vehicle.model })
            end
        end
    end
end)

---@param shopId string
---@return table<string, integer> left by model, for the vehicles with a limited stock
function Stock.left(shopId)
    local sold, left = {}, {}
    for _, row in ipairs(MySQL.query.await('SELECT model, sold FROM {{ident}}_sold WHERE shop = ?', { shopId })) do
        sold[row.model] = row.sold
    end
    for _, vehicle in ipairs(Config.Shops[shopId].vehicles) do
        if vehicle.stock then left[vehicle.model] = math.max(0, vehicle.stock - (sold[vehicle.model] or 0)) end
    end
    return left
end

---Reserves one. The condition is part of the UPDATE, so of two customers only one gets the last vehicle.
---@param shopId string
---@param vehicle ShopVehicle
---@return boolean
function Stock.take(shopId, vehicle)
    if not vehicle.stock then return true end
    return MySQL.update.await('UPDATE {{ident}}_sold SET sold = sold + 1 WHERE shop = ? AND model = ? AND sold < ?',
        { shopId, vehicle.model, vehicle.stock }) == 1
end

---@param shopId string
---@param vehicle ShopVehicle
function Stock.giveBack(shopId, vehicle)
    if not vehicle.stock then return end
    MySQL.update.await('UPDATE {{ident}}_sold SET sold = sold - 1 WHERE shop = ? AND model = ? AND sold > 0', { shopId, vehicle.model })
end
