-- Client module for the appearance.json written by ped compose. Call from a thread on an existing ped.
local features = {
    'noseWidth', 'nosePeakHigh', 'nosePeakSize', 'noseBoneHigh', 'nosePeakLowering', 'noseBoneTwist',
    'eyeBrownHigh', 'eyeBrownForward', 'cheeksBoneHigh', 'cheeksBoneWidth', 'cheeksWidth', 'eyesOpening',
    'lipsThickness', 'jawBoneWidth', 'jawBoneBackSize', 'chinBoneLowering', 'chinBoneLenght', 'chinBoneSize',
    'chinHole', 'neckThickness',
}

local function index(n, limit)
    return type(n) == 'number' and n >= 0 and n < limit and n % 1 == 0
end

-- Check every named piece before changing anything. The collection may be missing on this client.
local function check(ped, item, slot, prop)
    if not index(slot, prop and 13 or 12) then return 'invalid clothing slot' end
    local collection, id, texture = item.collection, item.localIndex, item.texture
    if prop and id == -1 then return end
    if type(collection) ~= 'string' then return 'missing collection for slot ' .. slot end
    local count = prop and GetNumberOfPedCollectionPropDrawableVariations or GetNumberOfPedCollectionDrawableVariations
    local textures = prop and GetNumberOfPedCollectionPropTextureVariations or GetNumberOfPedCollectionTextureVariations
    if not index(id, count(ped, slot, collection)) or not index(texture, textures(ped, slot, collection, id)) then
        return ('missing %s %d in %s, local index %s, texture %s'):format(prop and 'prop' or 'component',
            slot, collection == '' and 'base game' or collection, tostring(id), tostring(texture))
    end
end

local function put(ped, slot, item)
    SetPedCollectionComponentVariation(ped, slot, item.collection, item.localIndex, item.texture, 0)
end

return function(ped, look)
    if type(look) ~= 'table' or (look.model ~= 'mp_m_freemode_01' and look.model ~= 'mp_f_freemode_01') then
        return false, 'expected a freemode appearance'
    end
    if not ped or ped == 0 or not DoesEntityExist(ped) or GetEntityModel(ped) ~= joaat(look.model) then
        return false, 'expected a spawned ' .. look.model
    end

    local components, props, hair = look.components or {}, look.props or {}, look.hair
    for _, item in ipairs(components) do
        local why = check(ped, item, item.component_id, false)
        if why then return false, why end
    end
    for _, item in ipairs(props) do
        local why = check(ped, item, item.prop_id, true)
        if why then return false, why end
    end
    if hair then
        local why = check(ped, hair, 2, false)
        if why then return false, why end
    end

    -- Blend the base head first. A custom head goes on after the blend, or the game replaces it.
    for _, item in ipairs(components) do
        if item.component_id == 0 and item.collection == '' then put(ped, 0, item) end
    end
    local b = look.headBlend
    if b then
        SetPedHeadBlendData(ped, b.shapeFirst, b.shapeSecond, b.shapeThird, b.skinFirst, b.skinSecond,
            b.skinThird, b.shapeMix + 0.0, b.skinMix + 0.0, b.thirdMix + 0.0, false)
        local start = GetGameTimer()
        while not HasPedHeadBlendFinished(ped) do
            if GetGameTimer() - start >= 5000 then return false, 'head blend timed out' end
            Wait(0)
            if not DoesEntityExist(ped) or GetEntityModel(ped) ~= joaat(look.model) then
                return false, 'ped changed during head blend'
            end
        end
    end
    for _, item in ipairs(components) do
        local slot = item.component_id
        if (slot ~= 0 or item.collection ~= '') and (slot ~= 2 or not hair) then put(ped, slot, item) end
    end
    for i, name in ipairs(features) do
        local value = look.faceFeatures and look.faceFeatures[name]
        if value ~= nil then SetPedFaceFeature(ped, i - 1, value + 0.0) end
    end
    if hair then
        put(ped, 2, hair)
        SetPedHairTint(ped, hair.color, hair.highlight)
    end
    for _, item in ipairs(props) do
        if item.localIndex == -1 then
            ClearPedProp(ped, item.prop_id)
        else
            SetPedCollectionPropIndex(ped, item.prop_id, item.collection, item.localIndex, item.texture, true)
        end
    end
    if look.tattoos then
        ClearPedDecorations(ped)
        for _, tattoo in ipairs(look.tattoos) do
            AddPedDecorationFromHashes(ped, joaat(tattoo.collection), joaat(tattoo.overlay))
        end
    end
    return true
end
