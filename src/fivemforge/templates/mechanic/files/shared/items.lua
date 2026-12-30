-- What a choice in a menu means for the vehicle. The server and the clients ask the same functions, so what a driver sees is what is kept.
Items = {}

local EXTRAS <const> = 14
local known = {} ---@type table<string, Item>
local menuOf = {} ---@type table<string, string>

for _, menu in ipairs(Config.Menus) do
    for _, item in ipairs(menu.items) do
        if item.kind == 'extra' then
            for number = 1, EXTRAS do
                local key = ('%s_%d'):format(item.key, number)
                known[key] = { key = key, label = ('%s %d'):format(item.label, number), kind = 'extra', extra = number, price = item.price }
                menuOf[key] = menu.id
            end
        else
            known[item.key] = item
            menuOf[item.key] = menu.id
        end
    end
end

---@param key any
---@return Item?
---@return string? menu
function Items.get(key)
    if type(key) ~= 'string' then return nil end
    return known[key], menuOf[key]
end

---How many choices an item has at most. Which of them a vehicle really has, only its driver's game knows.
---@param item Item
---@return integer
function Items.count(item)
    if item.kind == 'list' then return #Config[item.list] end
    if item.kind == 'stance' then return math.floor((item.to - item.from) / item.step + 0.5) + 1 end
    if item.kind == 'switch' or item.kind == 'extra' then return 2 end
    return 256 -- the original and up to 255 parts
end

---Which choice is the original, where that is known.
---@param item Item
---@return integer?
function Items.original(item)
    if item.kind == 'stance' then return math.floor(-item.from / item.step + 0.5) + 1 end
    if item.kind == 'list' then return Config[item.list][1].value == false and 1 or nil end
    if item.kind == 'extra' or item.kind == 'livery' then return nil end
    return 1
end

---@class Change
---@field props table<string, any> for lib.setVehicleProperties
---@field stance table<string, number>?

---@param item Item
---@param choice integer from 1 to Items.count(item)
---@return Change
function Items.change(item, choice)
    if item.kind == 'stance' then
        return { props = {}, stance = { [item.key] = math.floor((item.from + (choice - 1) * item.step) * 1000 + 0.5) / 1000 } }
    elseif item.kind == 'extra' then
        return { props = { extras = { [tostring(item.extra)] = choice == 1 and 0 or 1 } } } -- 0 is there, 1 is off
    elseif item.kind == 'switch' then
        return { props = { [item.key] = choice == 2 } }
    elseif item.kind == 'livery' then
        return { props = { livery = choice - 1 } }
    elseif item.kind ~= 'list' then
        local part = choice - 2 -- -1 is the original
        return { props = { [item.key] = part, modBackWheels = item.key == 'modFrontWheels' and part or nil } } -- a bike has a rim for each end
    end

    local value = Config[item.list][choice].value
    if item.key == 'neon' then
        local on = value ~= false
        return { props = { neonEnabled = { on, on, on, on }, neonColor = value or nil } }
    elseif item.key == 'headlights' then
        return { props = { modXenon = value ~= false, xenonColor = value or nil } }
    elseif item.key == 'wheels' then
        return { props = { wheels = value, modFrontWheels = 0, modBackWheels = 0 } } -- the numbers of the rims start again in every kind
    end
    return { props = { [item.key] = value } }
end

---@param shop Workshop
---@param item Item
---@param choice integer
---@return integer
function Items.price(shop, item, choice)
    local price = item.price * (shop.factor or 1)
    if choice == Items.original(item) then
        price = price * Config.StockFactor
    elseif item.kind == 'level' then
        price = price * (choice - 1)
    end
    return math.floor(price + 0.5)
end

---@param shop Workshop
---@param menu string
---@return boolean
function Items.offered(shop, menu) return not shop.menus or lib.table.contains(shop.menus, menu) end
