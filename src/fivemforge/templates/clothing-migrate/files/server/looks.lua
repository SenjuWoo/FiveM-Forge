-- Reads and changes the drawable numbers inside a saved look, in the way each clothing script writes them.
Looks = {}

local COMPONENTS = { [0] = 'head', 'berd', 'hair', 'uppr', 'lowr', 'hand', 'feet', 'teef', 'accs', 'task', 'decl', 'jbib' }
local PROPS = { [0] = 'p_head', [1] = 'p_eyes', [2] = 'p_ears', [6] = 'p_lwrist', [7] = 'p_rwrist' }

local SKINCHANGER = {
    hair_1 = 'hair', mask_1 = 'berd', arms = 'uppr', pants_1 = 'lowr', bags_1 = 'hand', shoes_1 = 'feet', chain_1 = 'teef', tshirt_1 = 'accs',
    bproof_1 = 'task', decals_1 = 'decl', torso_1 = 'jbib', helmet_1 = 'p_head', glasses_1 = 'p_eyes', ears_1 = 'p_ears', watches_1 = 'p_lwrist',
    bracelets_1 = 'p_rwrist',
}
local QB_CLOTHING = {
    hair = 'hair', mask = 'berd', arms = 'uppr', pants = 'lowr', bag = 'hand', shoes = 'feet', accessory = 'teef', ['t-shirt'] = 'accs',
    vest = 'task', decals = 'decl', torso2 = 'jbib', hat = 'p_head', glass = 'p_eyes', ear = 'p_ears', watch = 'p_lwrist', bracelet = 'p_rwrist',
}

local MODELS = {} -- a model is saved as name, as hash, or as hash in text
for _, name in ipairs({ 'mp_m_freemode_01', 'mp_f_freemode_01' }) do
    local hash = joaat(name)
    MODELS[name], MODELS[tostring(hash)], MODELS[tostring(hash & 0xFFFFFFFF)] = name, name, name
end

---@alias Convert fun(model: string, slot: string, number: integer, collection: string?, index: integer?): integer?, string?, integer?
---@alias Lost fun(model: string, slot: string, number: integer, collection: string?)

---Changes the number in `entry[field]`. illenium-appearance keeps collection and index beside it, which count while collectionDrawable is the number.
---@return boolean changed
local function change(entry, field, model, slot, convert, lost)
    local old = math.tointeger(tonumber(entry[field]))
    if not slot or not old or old < 0 then return false end

    local known = entry.collection and entry.localIndex and entry.collectionDrawable == old
    local new, name, index = convert(model, slot, old, known and entry.collection or nil, known and entry.localIndex or nil)
    if not new then
        lost(model, slot, old, name)
        return false
    end
    if field ~= 'drawable' and field ~= 'style' then
        if new == old then return false end
        entry[field] = new
        return true
    end
    if known and new == old and entry.collection:lower() == name and entry.localIndex == index then return false end
    entry[field], entry.collection, entry.localIndex, entry.collectionDrawable = new, name, index, new
    return true
end

---Changes every number in a decoded look.
---@param look table
---@param model any the model column of the row, when there is one
---@param convert Convert
---@param lost Lost
---@return boolean changed
function Looks.convert(look, model, convert, lost)
    local sex = look.sex and (tonumber(look.sex) == 1 and 'mp_f_freemode_01' or 'mp_m_freemode_01')
    local ped = MODELS[tostring(look.model or model or sex)]
    if not ped then return false end -- other peds have no add-on clothes

    local changed = false
    local function piece(entry, field, slot)
        if change(entry, field, ped, slot, convert, lost) then changed = true end
    end
    local function rows(list)
        for _, entry in ipairs(list or {}) do
            if entry.component_id then
                piece(entry, 'drawable', COMPONENTS[entry.component_id])
            elseif entry.prop_id then
                piece(entry, 'drawable', PROPS[entry.prop_id])
            end
        end
    end

    rows(look)
    rows(look.components)
    rows(look.props)
    if look.style then piece(look, 'style', 'hair') end
    if type(look.hair) == 'table' and look.hair.style then piece(look.hair, 'style', 'hair') end
    if look.torso_1 then
        for field, slot in pairs(SKINCHANGER) do piece(look, field, slot) end
    end
    if type(look.torso2) == 'table' then
        for name, slot in pairs(QB_CLOTHING) do
            if type(look[name]) == 'table' then piece(look[name], 'item', slot) end
        end
    end
    return changed
end
