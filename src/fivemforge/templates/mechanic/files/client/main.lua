local MAIN <const>, SUB <const> = '{{ident}}', '{{ident}}_items'

---@class Visit
---@field shopId string
---@field shop Workshop
---@field vehicle integer
---@field props table what the vehicle has and what is paid
---@field stance table<string, number>
---@field shown table<string, any> what the driver looks at now
local visit ---@type Visit?

---What the driver only looked at goes back to what is paid. Nothing else is set: an extra that is set again repairs the bodywork.
local function restore()
    if not visit or not next(visit.shown) then return end

    local back = {}
    for key, value in pairs(visit.shown) do
        back[key] = visit.props[key]
        if key == 'extras' then
            back.extras = {}
            for number in pairs(value) do back.extras[number] = visit.props.extras[tonumber(number)] end
        end
    end
    if visit.shown.stance then Stance.set(visit.vehicle, visit.stance) end
    visit.shown = {}
    if next(back) then lib.setVehicleProperties(visit.vehicle, back) end
end

local function leave()
    if not visit then return end

    if DoesEntityExist(visit.vehicle) then
        restore()
        FreezeEntityPosition(visit.vehicle, false)
    end
    visit = nil
end

---@param change Change
local function preview(change)
    if not visit then return end

    for key, value in pairs(change.props) do visit.shown[key] = value end
    lib.setVehicleProperties(visit.vehicle, change.props)
    if change.stance then
        visit.shown.stance = true
        Stance.set(visit.vehicle, lib.table.merge(lib.table.deepclone(visit.stance), change.stance))
    end
end

---The choice is paid: from now on it is what the vehicle has.
---@param change Change
local function keep(change)
    if not visit then return end

    for key, value in pairs(change.props) do
        if key == 'extras' then
            for number, off in pairs(value) do visit.props.extras[tonumber(number)] = off end
        else
            visit.props[key] = value
        end
    end
    for key, value in pairs(change.stance or {}) do visit.stance[key] = value end
end

---The name of a part in the language of the player.
---@param item Item
---@param vehicle integer
---@param part integer
---@return string
local function partName(item, vehicle, part)
    local key = GetModTextLabel(vehicle, item.mod, part)
    local text = key and GetLabelText(key)
    return text and text ~= '' and text ~= 'NULL' and text or ('%s %d'):format(item.label, part + 1)
end

---What this vehicle offers for an item: names in the order of the choices, and the one it has now.
---@param item Item
---@param vehicle integer
---@return string[]? names nil when it offers nothing
---@return integer? now
local function choices(item, vehicle)
    if not visit then return nil end

    local names, now = {}, nil
    if item.kind == 'mod' or item.kind == 'level' then
        local parts = GetNumVehicleMods(vehicle, item.mod)
        if parts < 1 then return nil end
        names[1] = locale('original')
        for part = 0, parts - 1 do names[part + 2] = item.kind == 'level' and locale('level', part + 1) or partName(item, vehicle, part) end
        now = (visit.props[item.key] or -1) + 2
    elseif item.kind == 'livery' then
        for i = 1, GetVehicleLiveryCount(vehicle) do names[i] = ('%s %d'):format(item.label, i) end
        if #names < 2 then return nil end
        now = (visit.props.livery or 0) + 1
    elseif item.kind == 'extra' then
        if not DoesExtraExist(vehicle, item.extra) then return nil end
        names, now = { locale('there'), locale('off') }, visit.props.extras[item.extra] == 1 and 2 or 1
    elseif item.kind == 'switch' then
        names, now = { locale('off'), locale('on') }, visit.props[item.key] and 2 or 1
    elseif item.kind == 'stance' then
        local paid = visit.stance[item.key] or 0.0
        for choice = 1, Items.count(item) do
            local value = Items.change(item, choice).stance[item.key]
            names[choice] = item.key:find('camber') and ('%.0f°'):format(math.deg(value)) or ('%.0f cm'):format(value * 100)
            if math.abs(value - paid) < item.step / 2 then now = choice end
        end
    else
        for choice, entry in ipairs(Config[item.list]) do
            names[choice] = entry.label
            if visit.props[item.key] == entry.value then now = choice end
        end
        if item.key == 'headlights' then
            now = 1
            for choice, entry in ipairs(Config.Headlights) do
                if visit.props.modXenon and entry.value == visit.props.xenonColor then now = choice end
            end
        end
    end
    return names, now
end

---@param result string a key in locales/
local function tell(result)
    if not visit then return end
    lib.notify({ title = visit.shop.label, description = locale(result), type = result == 'fitted' and 'success' or 'error' })
end

local openMain

---@param menu Menu
---@param at integer?
local function openItems(menu, at)
    local here = visit
    if not here then return end

    local options, items = {}, {}
    local function offer(item)
        local names, now = choices(item, here.vehicle)
        if not names then return end

        local values = {}
        for choice, name in ipairs(names) do
            values[choice] = { label = name, description = locale('price', Items.price(here.shop, item, choice)) }
        end
        items[#items + 1] = item
        options[#options + 1] = { label = item.label, values = values, defaultIndex = now or 1, close = true }
    end
    for _, item in ipairs(menu.items) do
        if item.kind == 'extra' then
            for number = 1, 14 do offer(Items.get(('%s_%d'):format(item.key, number))) end
        else
            offer(item)
        end
    end
    if #options == 0 then
        tell('nothing')
        return openMain()
    end

    lib.registerMenu({
        id = SUB, title = menu.label, position = 'top-right', options = options,
        onSelected = restore, -- another line: what was only looked at goes back
        onSideScroll = function(selected, choice) preview(Items.change(items[selected], choice)) end,
        onClose = function()
            restore()
            openMain()
        end,
    }, function(selected, choice)
        local item = items[selected]
        local result = lib.callback.await('{{name}}:fit', false, here.shopId, item.key, choice)
        if visit ~= here then return end

        if result == 'fitted' then
            local change = Items.change(item, choice)
            preview(change)
            keep(change)
            visit.shown = {}
        else
            restore()
        end
        tell(result)
        openItems(menu, selected)
    end)
    lib.showMenu(SUB, at)
end

function openMain()
    local here = visit
    if not here then return end

    local options, menus = {}, {}
    for _, menu in ipairs(Config.Menus) do
        if Items.offered(here.shop, menu.id) then
            menus[#menus + 1] = menu
            options[#options + 1] = { label = menu.label, icon = menu.icon }
        end
    end
    lib.registerMenu({ id = MAIN, title = here.shop.label, position = 'top-right', options = options, onClose = leave }, function(selected)
        openItems(menus[selected])
    end)
    lib.showMenu(MAIN)
end

---@param shopId string
---@param shop Workshop
local function enter(shopId, shop)
    if visit then return end

    local why = lib.callback.await('{{name}}:open', false, shopId)
    local vehicle = cache.vehicle
    if why or not vehicle then
        return lib.notify({ title = shop.label, description = locale(why or 'refused'), type = 'error' })
    end
    SetVehicleModKit(vehicle, 0)
    local props = lib.getVehicleProperties(vehicle)
    if not props or visit then return end

    -- Damage and fuel are none of our business: setting them again would repair the vehicle for nothing.
    for _, key in ipairs({ 'bodyHealth', 'engineHealth', 'tankHealth', 'fuelLevel', 'oilLevel', 'dirtLevel', 'windows', 'doors', 'tyres', 'lockState' }) do
        props[key] = nil
    end
    visit = { shopId = shopId, shop = shop, vehicle = vehicle, props = props, stance = lib.table.deepclone(Stance.of(vehicle) or {}), shown = {} }
    FreezeEntityPosition(vehicle, true)
    openMain()
end

for shopId, shop in pairs(Config.Workshops) do
    World.action({
        coords = shop.place,
        radius = Config.Radius,
        label = locale('open', shop.label),
        icon = 'fa-solid fa-wrench',
        driving = true,
        onSelect = function() enter(shopId, shop) end,
    })
    if shop.blip then
        World.blip({ coords = shop.place, sprite = shop.blip.sprite, colour = shop.blip.colour, scale = shop.blip.scale, label = shop.label })
    end
end

lib.onCache('seat', function(seat)
    if seat == -1 then
        TriggerServerEvent('{{name}}:gotIn')
    elseif visit then -- pulled out, or dead
        lib.hideMenu(false)
        leave()
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == cache.resource then leave() end
end)
