local MENU <const>, CHOICE <const>, CATEGORIES <const> = '{{ident}}', '{{ident}}_choice', '{{ident}}_categories'

-- ---- the showroom: one vehicle and a camera that only this client has -------------------------------------------

---@class Showroom
---@field place vector4
---@field model string?
---@field vehicle integer?
---@field camera integer?
local showroom ---@type Showroom?

local function closeShowroom()
    if not showroom then return end

    if showroom.vehicle then DeleteEntity(showroom.vehicle) end
    if showroom.camera then
        RenderScriptCams(false, true, 500, true, true)
        DestroyCam(showroom.camera, false)
    end
    FreezeEntityPosition(cache.ped, false)
    showroom = nil
end

---@param place vector4
local function openShowroom(place)
    local mine = { place = place }
    showroom = mine
    FreezeEntityPosition(cache.ped, true)

    CreateThread(function()
        local heading = place.w
        while showroom == mine do
            heading = (heading + 12.0 * GetFrameTime()) % 360.0
            if mine.vehicle then SetEntityHeading(mine.vehicle, heading) end
            if IsEntityDead(cache.ped) then
                lib.hideMenu()
                lib.hideContext()
                closeShowroom()
            end
            Wait(0)
        end
    end)
end

---@param model string
---@param paint integer
local function show(model, paint)
    local room = showroom
    if not room then return end

    if room.model ~= model then
        room.model = model
        lib.requestModel(model)
        if room ~= showroom or room.model ~= model then -- scrolled on, or left, while the model loaded
            SetModelAsNoLongerNeeded(model)
            return
        end

        if room.vehicle then DeleteEntity(room.vehicle) end
        room.vehicle = CreateVehicle(model, room.place.x, room.place.y, room.place.z, room.place.w, false, false)
        SetModelAsNoLongerNeeded(model)
        SetVehicleOnGroundProperly(room.vehicle)
        FreezeEntityPosition(room.vehicle, true)
        SetVehicleDirtLevel(room.vehicle, 0.0)
        if not room.camera then
            local at = GetOffsetFromEntityInWorldCoords(room.vehicle, Config.Camera.x, Config.Camera.y, Config.Camera.z)
            room.camera = CreateCamWithParams('DEFAULT_SCRIPTED_CAMERA', at.x, at.y, at.z, 0.0, 0.0, 0.0, 50.0, true, 2)
            PointCamAtCoord(room.camera, room.place.x, room.place.y, room.place.z + 0.5)
            RenderScriptCams(true, true, 500, true, true)
        end
    end
    if room.vehicle then SetVehicleColours(room.vehicle, paint, paint) end
end

-- ---- the list ----------------------------------------------------------------------------------------------------

---@param model string
---@return string
local function nameOf(model)
    local name = GetLabelText(GetDisplayNameFromVehicleModel(joaat(model)))
    return name ~= 'NULL' and name or model
end

---@param result string
---@param kind 'success'|'error'
---@param ... any for the text
local function tell(shop, result, kind, ...)
    lib.notify({ title = shop.label, description = locale(result, ...), type = kind })
end

---@param shopId string
---@param shop Shop
---@param vehicle ShopVehicle
---@param colour integer
local function buy(shopId, shop, vehicle, colour)
    closeShowroom()
    local result = lib.callback.await('{{name}}:buy', false, shopId, vehicle.model, colour)
    tell(shop, result, (result == 'bought' or result == 'bought_garage') and 'success' or 'error', nameOf(vehicle.model))
end

---@param shopId string
---@param shop Shop
---@param vehicle ShopVehicle
---@param colour integer
---@param seconds integer
local function testDrive(shopId, shop, vehicle, colour, seconds)
    closeShowroom()
    local result = lib.callback.await('{{name}}:testDrive', false, shopId, vehicle.model, colour)
    if result ~= 'test_drive' then return tell(shop, result, 'error') end

    -- The bar only shows the time, the server ends the drive. X ends it earlier.
    if not lib.progressBar({ duration = seconds * 1000, label = locale('test_drive'), canCancel = true, useWhileDead = true }) then
        TriggerServerEvent('{{name}}:endTestDrive')
    end
end

RegisterNetEvent('{{name}}:testDriveOver', function()
    if lib.progressActive() then lib.cancelProgress() end
end)

---@param shopId string
---@param shop Shop
---@param offer { left: table<string, integer>, seconds: integer }
---@param category string
local function browse(shopId, shop, offer, category)
    local vehicles, options, colours = {}, {}, {}
    for i, colour in ipairs(Config.Colours) do colours[i] = colour.label end
    for _, vehicle in ipairs(shop.vehicles) do
        if vehicle.category == category and IsModelInCdimage(joaat(vehicle.model)) then
            local left = offer.left[vehicle.model]
            local price = locale('price', lib.math.groupdigits(vehicle.price, '.'))
            vehicles[#vehicles + 1] = vehicle
            options[#options + 1] = {
                label = nameOf(vehicle.model),
                description = left and ('%s, %s'):format(price, locale('left', left)) or price,
                icon = 'car',
                values = colours,
            }
        end
    end
    if #options == 0 then return tell(shop, 'nothing', 'error') end

    local function preview(selected, colour) show(vehicles[selected].model, Config.Colours[colour or 1].id) end
    lib.registerMenu({
        id = MENU, title = category, position = 'top-right', options = options,
        onSelected = preview, onSideScroll = preview, onClose = closeShowroom,
    }, function(selected, colour)
        local vehicle = vehicles[selected]
        local choices = {
            { title = locale('buy'), icon = 'key', disabled = offer.left[vehicle.model] == 0, onSelect = function() buy(shopId, shop, vehicle, colour) end },
            { title = locale('back'), icon = 'arrow-left', onSelect = function() lib.showMenu(MENU, selected) end },
        }
        if shop.testDrive then
            table.insert(choices, 2, {
                title = locale('test_drive'), description = locale('seconds', offer.seconds), icon = 'road',
                onSelect = function() testDrive(shopId, shop, vehicle, colour, offer.seconds) end,
            })
        end
        lib.registerContext({ id = CHOICE, title = options[selected].label, options = choices, onExit = closeShowroom })
        lib.showContext(CHOICE)
    end)
    openShowroom(shop.preview)
    lib.showMenu(MENU)
    preview(1)
end

---@param shopId string
---@param shop Shop
local function openShop(shopId, shop)
    local offer = lib.callback.await('{{name}}:open', false, shopId)
    if not offer then return end

    local options, seen = {}, {}
    for _, vehicle in ipairs(shop.vehicles) do
        local category = vehicle.category
        if not seen[category] then
            seen[category] = true
            options[#options + 1] = { title = category, arrow = true, onSelect = function() browse(shopId, shop, offer, category) end }
        end
    end
    if #options == 1 then return browse(shopId, shop, offer, options[1].title) end

    lib.registerContext({ id = CATEGORIES, title = shop.label, options = options })
    lib.showContext(CATEGORIES)
end

for shopId, shop in pairs(Config.Shops) do
    World.action({
        coords = shop.counter,
        radius = Config.Distance,
        label = locale('open', shop.label),
        icon = 'fa-solid fa-car',
        onSelect = function() openShop(shopId, shop) end,
    })
    if shop.blip then
        World.blip({ coords = shop.counter, sprite = shop.blip.sprite, colour = shop.blip.colour, scale = shop.blip.scale, label = shop.label })
    end
end

AddEventHandler('onResourceStop', function(resource)
    if resource == cache.resource then closeShowroom() end
end)
