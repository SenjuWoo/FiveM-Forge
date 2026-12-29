local SUNK <const> = { 0.55, 0.35, 0.18, 0.0 } -- metres in the ground: a small plant is a big one that looks out only a little

local props = {} ---@type table<integer, integer>
local near = {} ---@type table<integer, boolean>

---@param index integer
---@param state { seed: string, size: integer }?
local function draw(index, state)
    if props[index] then DeleteEntity(props[index]) end
    props[index] = nil
    local plant = state and near[index] and Config.Farming.plants[state.seed]
    if not state or not plant then return end

    local at, model = Config.Farming.beds[index], lib.requestModel(plant.prop)
    if props[index] or not near[index] then return SetModelAsNoLongerNeeded(model) end
    local prop = CreateObject(model, at.x, at.y, at.z, false, false, false)
    SetModelAsNoLongerNeeded(model)
    PlaceObjectOnGroundProperly(prop)
    local ground = GetEntityCoords(prop)
    SetEntityCoords(prop, ground.x, ground.y, ground.z - SUNK[state.size], false, false, false, false)
    FreezeEntityPosition(prop, true)
    SetEntityCollision(prop, false, false)
    props[index] = prop
end

for index, at in ipairs(Config.Farming.beds) do
    local key = ('{{ident}}_bed:%d'):format(index)
    World.action({
        coords = at, radius = Config.Farming.radius, label = locale('farming_use'), icon = 'fa-solid fa-seedling',
        onSelect = function() TriggerServerEvent('{{name}}:bed', index) end,
    })
    AddStateBagChangeHandler(key, 'global', function(_, _, state) draw(index, state) end)
    lib.points.new({
        coords = at,
        distance = 80.0,
        onEnter = function()
            near[index] = true
            draw(index, GlobalState[key])
        end,
        onExit = function()
            near[index] = false
            draw(index, nil)
        end,
    })
end
World.blip({ coords = Config.Farming.beds[1], sprite = Config.Farming.blip.sprite, colour = Config.Farming.blip.colour, scale = 0.8, label = locale('farming_blip') })

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for _, prop in pairs(props) do DeleteEntity(prop) end
end)
