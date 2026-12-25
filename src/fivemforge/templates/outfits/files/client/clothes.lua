-- Clothes as collection name and index inside it. The plain drawable numbers of the game move with every clothing pack and game update; these do not.
Clothes = {}

local COMPONENTS = { 1, 3, 4, 5, 6, 7, 8, 9, 10, 11 } -- without the face (0) and the hair (2)
local PROPS = { 0, 1, 2, 6, 7 }

---@class Piece
---@field slot integer
---@field collection string empty for the clothes of the base game
---@field index integer -1 for an empty prop slot
---@field texture integer

---@class Look
---@field components Piece[]
---@field props Piece[]

---@param ped integer
---@return Look
function Clothes.read(ped)
    local look = { components = {}, props = {} }
    for _, slot in ipairs(COMPONENTS) do
        local drawable = GetPedDrawableVariation(ped, slot)
        look.components[#look.components + 1] = {
            slot = slot,
            collection = GetPedCollectionNameFromDrawable(ped, slot, drawable) or '',
            index = GetPedCollectionLocalIndexFromDrawable(ped, slot, drawable),
            texture = GetPedTextureVariation(ped, slot),
        }
    end
    for _, slot in ipairs(PROPS) do
        local prop = GetPedPropIndex(ped, slot)
        look.props[#look.props + 1] = prop < 0 and { slot = slot, collection = '', index = -1, texture = 0 } or {
            slot = slot,
            collection = GetPedCollectionNameFromProp(ped, slot, prop) or '',
            index = GetPedCollectionLocalIndexFromProp(ped, slot, prop),
            texture = GetPedPropTextureIndex(ped, slot),
        }
    end
    return look
end

---Puts on every piece the look names and leaves the other slots alone.
---@param ped integer
---@param look Look
---@return integer missing pieces whose clothing pack is not loaded on this client
function Clothes.wear(ped, look)
    local missing = 0
    for _, piece in ipairs(look.components) do
        if GetPedDrawableGlobalIndexFromCollection(ped, piece.slot, piece.collection, piece.index) >= 0 then
            SetPedCollectionComponentVariation(ped, piece.slot, piece.collection, piece.index, piece.texture, 0)
        else
            missing = missing + 1
        end
    end
    for _, piece in ipairs(look.props) do
        if piece.index < 0 then
            ClearPedProp(ped, piece.slot)
        elseif GetPedPropGlobalIndexFromCollection(ped, piece.slot, piece.collection, piece.index) >= 0 then
            SetPedCollectionPropIndex(ped, piece.slot, piece.collection, piece.index, piece.texture, true)
        else
            missing = missing + 1
        end
    end
    return missing
end
