local card ---@type table|false|nil what is shown
local ends = 0 ---@type integer

local function draw()
    if card and card.seconds then card.seconds = math.max(0, (ends - GetGameTimer()) // 1000) end
    Page.send('overlay', { view = 'objective', data = card or nil })
end

RegisterNetEvent('{{name}}:objective', function(new)
    card = new
    ends = GetGameTimer() + (new and new.seconds or 0) * 1000
    if Page.ready then draw() end
end)

local before = Page.started
function Page.started()
    if before then before() end
    if card then draw() end
end
