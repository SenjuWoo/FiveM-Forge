local points = {}
local blip

local function tell(text, kind) lib.notify({ title = locale('office'), description = text, type = kind }) end

---@return any ... false after a refusal, which the player has read then
local function ask(action, ...)
    local result, extra = lib.callback.await('{{name}}_miner:' .. action, false, ...)
    if not result then tell(locale(extra or 'failed'), 'error') end
    return result, extra
end

local function mine(index)
    if not ask('start', index) then return end

    local done = lib.progressBar({
        duration = Config.MineSeconds * 1000,
        label = locale('mining'),
        canCancel = true,
        disable = { move = true, combat = true },
        anim = { dict = 'melee@large_wpn@streamed_core', clip = 'ground_attack_on_spot' },
    })
    if not done then return end

    local stones = ask('finish')
    if stones then tell(locale('loaded', stones, Config.Load), 'success') end
end

local function openOffice()
    local group = Core.getCharacter().groups[Config.Group]
    local options = { {
        title = locale(not group and 'join' or group.active and 'duty_off' or 'duty_on'),
        icon = 'clock',
        onSelect = function() ask('duty') end,
    } }
    if group and group.active then
        options[2] = {
            title = locale('sell'),
            icon = 'gem',
            onSelect = function()
                local stones, pay = ask('sell')
                if stones then tell(locale('sold', stones, pay), 'success') end
            end,
        }
    end
    lib.registerContext({ id = '{{name}}_miner', title = locale('office'), options = options })
    lib.showContext('{{name}}_miner')
end

local function addPoint(coords, label, action)
    points[#points + 1] = lib.points.new({
        coords = coords,
        distance = Config.Radius,
        onEnter = function() lib.showTextUI(('[E] %s'):format(label)) end,
        onExit = function() lib.hideTextUI() end,
        nearby = function()
            if IsControlJustReleased(0, 38) then action() end
        end,
    })
end

Core.onLoaded(function()
    if blip then return end

    blip = AddBlipForCoord(Config.Office.x, Config.Office.y, Config.Office.z)
    SetBlipSprite(blip, 618)
    SetBlipAsShortRange(blip, true)
    BeginTextCommandSetBlipName('STRING')
    AddTextComponentSubstringPlayerName(locale('office'))
    EndTextCommandSetBlipName(blip)

    addPoint(Config.Office, locale('office'), openOffice)
    for index, coords in ipairs(Config.Rocks) do
        addPoint(coords, locale('mine'), function() mine(index) end)
    end
end)

local function clear()
    if not blip then return end

    RemoveBlip(blip)
    blip = nil
    for _, point in ipairs(points) do point:remove() end
    points = {}
    lib.hideTextUI()
end

Core.onUnloaded(clear)
AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then clear() end
end)
