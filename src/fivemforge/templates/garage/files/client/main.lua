---@param garageId string
---@param garage Garage
local function openList(garageId, garage)
    local data = lib.callback.await('{{name}}:list', false, garageId)
    if not data then return end

    local options = {}
    for _, vehicle in ipairs(data.list) do
        local name = GetLabelText(GetDisplayNameFromVehicleModel(vehicle.model))
        options[#options + 1] = {
            title = ('%s [%s]'):format(name ~= 'NULL' and name or locale('vehicle'), vehicle.plate),
            description = locale('state_' .. vehicle.state, data.recoverPrice),
            icon = 'car',
            progress = vehicle.engine,
            colorScheme = vehicle.engine > 50 and 'green' or 'orange',
            disabled = vehicle.state == 'out' or vehicle.state == 'impounded',
            onSelect = function()
                local result = lib.callback.await('{{name}}:take', false, garageId, vehicle.plate)
                lib.notify({ title = garage.label, description = locale(result), type = result == 'taken' and 'success' or 'error' })
            end,
        }
    end
    if #options == 0 then options[1] = { title = locale('no_vehicles'), readOnly = true } end

    lib.registerContext({ id = '{{ident}}', title = garage.label, options = options })
    lib.showContext('{{ident}}')
end

---@param garageId string
---@param garage Garage
local function store(garageId, garage)
    local result = lib.callback.await('{{name}}:store', false, garageId)
    lib.notify({ title = garage.label, description = locale(result), type = result == 'stored' and 'success' or 'error' })
end

for garageId, garage in pairs(Config.Garages) do
    World.action({
        coords = garage.take,
        radius = Config.Distance,
        label = locale('open', garage.label),
        icon = 'fa-solid fa-warehouse',
        onSelect = function() openList(garageId, garage) end,
    })
    World.action({
        coords = garage.store,
        radius = Config.StoreRadius,
        label = locale('store'),
        icon = 'fa-solid fa-square-parking',
        driving = true,
        onSelect = function() store(garageId, garage) end,
    })
    World.blip({ coords = garage.take, sprite = Config.Blip.sprite, colour = Config.Blip.colour, scale = Config.Blip.scale, label = garage.label })
end
