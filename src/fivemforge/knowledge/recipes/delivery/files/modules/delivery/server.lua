-- A round is a mission of the module missions, made up of doors that are chosen anew each time.
local config <const> = Config.Delivery
local rounds = {} ---@type table<string, table> the round a character was offered: opening the window again does not change it

Missions.add('delivery', function(src)
    local id = Framework.charId(src)
    if not id then return nil end
    if rounds[id] then return rounds[id] end

    local doors = table.clone(config.doors)
    local count = math.min(#doors, math.random(config.parcels[1], config.parcels[2]))
    local steps = { { vehicle = config.model, at = config.van, text = 'delivery_van' } }
    for _ = 1, count do
        local door = table.remove(doors, math.random(#doors))
        steps[#steps + 1] = {
            work = door, label = 'delivery_do', text = 'delivery_go', seconds = 3, drive = true, reward = config.parcel,
            anim = { dict = 'anim@heists@box_carry@', clip = 'idle', flag = 49 },
            prop = { model = 'prop_cs_cardbox_01', bone = 60309, pos = vector3(0.025, 0.08, 0.255), rot = vector3(-145.0, 290.0, 0.0) },
        }
    end
    steps[#steps + 1] = { go = config.van.xyz, radius = 10.0, drive = true, text = 'delivery_back' }
    rounds[id] = {
        title = 'delivery_title', text = locale('delivery_text', count), seconds = config.seconds, deposit = config.deposit, reward = config.bonus,
        activity = 'delivery', steps = steps,
    }
    return rounds[id]
end)

Missions.onEnd(function(run)
    if run.plan.activity == 'delivery' then rounds[run.payer] = nil end
end)

Framework.onLeave(function(src)
    local id = Framework.charId(src)
    if id then rounds[id] = nil end
end)

Activity.offer('delivery')
Reward.expect('delivery', { config.parcel, config.bonus, config.deposit })
