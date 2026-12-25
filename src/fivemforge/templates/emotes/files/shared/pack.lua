-- Hands the emotes of config/shared.lua to rpemotes, on both sides: the client plays them, the server checks permissions.
-- rpemotes takes them out again when this resource stops. Own .ycd files belong into stream/ of this resource.
local MENU = 'rpemotes-reborn'

---@return table<string, table<string, table>>
local function pack()
    local out = { Emotes = {}, PropEmotes = {}, Shared = {}, Walks = {} }
    for _, emote in ipairs(Config.Emotes) do
        local options = { onFootFlag = emote.flag }
        if emote.scenario then
            out.Emotes[emote.id] = { 'Scenario', emote.scenario, emote.label }
        elseif emote.partner then
            local partner, other = emote.partner, emote.id .. '_2'
            options.SyncOffsetFront, options.SyncOffsetSide, options.SyncOffsetHeading = partner.front, partner.right, partner.heading
            out.Shared[emote.id] = { emote.dict, emote.clip, emote.label, other, AnimationOptions = options }
            out.Shared[other] = { partner.dict, partner.clip, emote.label .. ' 2', emote.id, AnimationOptions = { onFootFlag = emote.flag } }
        elseif emote.prop then
            local at, turn = emote.prop.offset or vector3(0.0, 0.0, 0.0), emote.prop.rotation or vector3(0.0, 0.0, 0.0)
            options.Prop, options.PropBone = emote.prop.model, emote.prop.bone
            options.PropPlacement = { at.x, at.y, at.z, turn.x, turn.y, turn.z }
            out.PropEmotes[emote.id] = { emote.dict, emote.clip, emote.label, AnimationOptions = options }
        else
            out.Emotes[emote.id] = { emote.dict, emote.clip, emote.label, AnimationOptions = options }
        end
    end
    for _, walk in ipairs(Config.Walks) do
        out.Walks[walk.id:sub(1, 1):upper() .. walk.id:sub(2)] = { walk.set, walk.label }
    end
    return out
end

local function add()
    if GetResourceState(MENU) == 'started' then exports[MENU]:AddEmotes(pack()) end
end

AddEventHandler(IsDuplicityVersion() and 'onResourceStart' or 'onClientResourceStart', function(resource)
    if resource == MENU then add() end
end)
add()
