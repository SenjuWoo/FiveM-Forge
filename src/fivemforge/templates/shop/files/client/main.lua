---@param title string
---@param done boolean?
---@param message string? a key in locales/
local function show(title, done, message)
    if message then lib.notify({ title = title, description = locale(message), type = done and 'success' or 'error' }) end
end

---@param shopId string
---@param shop Shop
---@param item ShopItem
---@param left integer?
local function buy(shopId, shop, item, left)
    local most = math.min(left or Config.MaxPerPurchase, Config.MaxPerPurchase)
    local input = lib.inputDialog(item.label, {
        { type = 'number', label = locale('amount'), default = 1, min = 1, max = most, required = true },
        { type = 'select', label = locale('pay_with'), default = 'cash', required = true, options = {
            { value = 'cash', label = locale('cash') },
            { value = 'bank', label = locale('bank') },
        } },
    })
    if input then show(shop.label, lib.callback.await('{{name}}:buy', false, shopId, item.name, input[1], input[2])) end
end

---@param shopId string
---@param shop Shop
---@param item ShopItem
local function sell(shopId, shop, item)
    local input = lib.inputDialog(item.label, {
        { type = 'number', label = locale('amount'), default = 1, min = 1, max = Config.MaxPerPurchase, required = true },
    })
    if input then show(shop.label, lib.callback.await('{{name}}:sell', false, shopId, item.name, input[1])) end
end

---@param shopId string
---@param shop Shop
local function open(shopId, shop)
    local stock = lib.callback.await('{{name}}:open', false, shopId)
    if not stock then return show(shop.label, false, 'refused') end

    local options = {}
    for _, item in ipairs(shop.sells or {}) do
        local left = stock[item.name]
        options[#options + 1] = {
            title = item.label,
            description = left and locale('price_stock', item.price, left) or locale('price', item.price),
            icon = 'cart-shopping',
            disabled = left == 0,
            onSelect = function() buy(shopId, shop, item, left) end,
        }
    end
    for _, item in ipairs(shop.buys or {}) do
        options[#options + 1] = {
            title = locale('sell', item.label),
            description = locale('price', item.price),
            icon = 'hand-holding-dollar',
            onSelect = function() sell(shopId, shop, item) end,
        }
    end

    lib.registerContext({ id = '{{ident}}', title = shop.label, options = options })
    lib.showContext('{{ident}}')
end

for shopId, shop in pairs(Config.Shops) do
    for _, location in ipairs(shop.locations) do
        World.npc({ model = shop.ped, coords = location, scenario = 'WORLD_HUMAN_STAND_MOBILE' })
        World.action({
            coords = location.xyz,
            radius = Config.Distance,
            label = locale('open', shop.label),
            icon = 'fa-solid fa-cart-shopping',
            onSelect = function() open(shopId, shop) end,
        })
        if shop.blip then
            World.blip({ coords = location.xyz, sprite = shop.blip.sprite, colour = shop.blip.colour, scale = shop.blip.scale, label = shop.label })
        end
    end
end
