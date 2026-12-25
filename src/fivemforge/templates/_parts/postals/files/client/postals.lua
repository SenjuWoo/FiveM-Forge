local TEXT <const> = {
    help = 'Set the waypoint to a postal code',
    here = 'Postal code here: %s',
    set = 'Waypoint: postal code %s, %.1f km away',
    unknown = 'There is no postal code %s',
}

---@type { code: string, x: number, y: number }[]
local postals = json.decode(LoadResourceFile(GetCurrentResourceName(), 'postals.json'))
local byCode = {}
for _, postal in ipairs(postals) do byCode[postal.code:lower()] = postal end

---@param coords vector3
---@return string code, number metres
local function nearest(coords)
    local best, distance = postals[1], math.huge
    for _, postal in ipairs(postals) do
        local d = (postal.x - coords.x) ^ 2 + (postal.y - coords.y) ^ 2
        if d < distance then best, distance = postal, d end
    end
    return best.code, distance ^ 0.5
end

---@param code string|number
---@return vector2?
local function find(code)
    local postal = byCode[tostring(code):lower()]
    return postal and vec2(postal.x, postal.y)
end

exports('nearest', nearest)
exports('find', find)

local function say(text)
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandThefeedPostTicker(false, true)
end

RegisterCommand('postal', function(_, args)
    local here = GetEntityCoords(PlayerPedId())
    if not args[1] then return say(TEXT.here:format((nearest(here)))) end
    local at = find(args[1])
    if not at then return say(TEXT.unknown:format(args[1])) end
    SetNewWaypoint(at.x, at.y)
    say(TEXT.set:format(args[1], #(here.xy - at) / 1000))
end, false)

TriggerEvent('chat:addSuggestion', '/postal', TEXT.help, { { name = 'code' } })

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then TriggerEvent('chat:removeSuggestion', '/postal') end
end)
