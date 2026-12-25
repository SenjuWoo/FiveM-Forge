local MODELS = { 'mp_m_freemode_01', 'mp_f_freemode_01' }
local COMPONENTS = { [0] = 'head', 'berd', 'hair', 'uppr', 'lowr', 'hand', 'feet', 'teef', 'accs', 'task', 'decl', 'jbib' }
local PROPS = { [0] = 'p_head', [1] = 'p_eyes', [2] = 'p_ears', [6] = 'p_lwrist', [7] = 'p_rwrist' }

---@param ped integer
---@return { name: string, slots: table<string, { first: integer, count: integer }> }[]
local function collections(ped)
    local list = {}
    for i = 0, GetPedCollectionsCount(ped) - 1 do
        local name = GetPedCollectionName(ped, i) or ''
        local slots = {}
        for id, slot in pairs(COMPONENTS) do
            local count = GetNumberOfPedCollectionDrawableVariations(ped, id, name)
            if count > 0 then slots[slot] = { first = GetPedDrawableGlobalIndexFromCollection(ped, id, name, 0), count = count } end
        end
        for id, slot in pairs(PROPS) do
            local count = GetNumberOfPedCollectionPropDrawableVariations(ped, id, name)
            if count > 0 then slots[slot] = { first = GetPedPropGlobalIndexFromCollection(ped, id, name, 0), count = count } end
        end
        list[#list + 1] = { name = name, slots = slots }
    end
    return list
end

---Which numbers every clothing collection has on this client right now, for both online characters.
lib.callback.register('{{name}}:numbers', function()
    local out = {}
    for _, name in ipairs(MODELS) do
        local model = lib.requestModel(name)
        local at = GetEntityCoords(cache.ped)
        -- Only on this client, below the ground, and gone again a few lines down. forge: ignore CLEANUP
        local ped = CreatePed(4, model, at.x, at.y, at.z - 50.0, 0.0, false, false)
        FreezeEntityPosition(ped, true)
        out[name] = collections(ped)
        DeleteEntity(ped)
        SetModelAsNoLongerNeeded(model)
    end
    return out
end)
