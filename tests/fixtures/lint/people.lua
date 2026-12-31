--@ PED-BARE bad client.lua
RegisterCommand('cop', function()
    local model = `s_m_y_cop_01`
    RequestModel(model)
    while not HasModelLoaded(model) do Wait(0) end
    SetPlayerModel(PlayerId(), model) --!
    SetModelAsNoLongerNeeded(model)
end)
--@ PED-BARE bad client.lua
local function become(model)
    RequestModel(model)
    while not HasModelLoaded(model) do Wait(0) end
    SetPlayerModel(PlayerId(), model) --!
    local ped = PlayerPedId()
    if model == `mp_m_freemode_01` then SetPedDefaultComponentVariation(ped) end
end
RegisterCommand('become', function(_, args) become(joaat(args[1] or 'a_c_cat_01')) end)
--@ PED-BARE good client.lua
RegisterCommand('cop', function()
    local model = `s_m_y_cop_01`
    RequestModel(model)
    while not HasModelLoaded(model) do Wait(0) end
    SetPlayerModel(PlayerId(), model)
    SetPedDefaultComponentVariation(PlayerPedId())
end)
--@ PED-BARE good client.lua
RegisterCommand('cop', function()
    local model = `s_m_y_cop_01`
    RequestModel(model)
    while not HasModelLoaded(model) do Wait(0) end
    SetPlayerModel(PlayerId(), model)
    pcall(SetPedDefaultComponentVariation, PlayerPedId())
end)
--@ PED-BARE good client.lua
RegisterNetEvent('shop:client:model', function()
    local model = `mp_m_freemode_01`
    RequestModel(model)
    while not HasModelLoaded(model) do Wait(0) end
    SetPlayerModel(PlayerId(), model)
    TriggerEvent('illenium-appearance:client:reloadSkin', true)
end)
--@ PED-BARE good client.lua
local function change(model)
    RequestModel(model)
    while not HasModelLoaded(model) do Wait(0) end
    SetPlayerModel(PlayerId(), model)
    return PlayerPedId()
end
RegisterCommand('me', function() SetPedDefaultComponentVariation(change(`mp_f_freemode_01`)) end)
