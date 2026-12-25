local RESOURCE = '{{name}}'

---Stands in for rpemotes: remembers what it is given.
local LISTEN = [[
    AddEventHandler('__cfx_export_rpemotes-reborn_AddEmotes', function(set) set(function(emotes) Given = emotes return 1 end) end)
]]

---@return table<string, table>
local function given(on, trigger)
    on:mock('GetResourceState', 'started')
    on:eval(RESOURCE, LISTEN)
    trigger()
    return on:eval(RESOURCE, 'return Given')
end

describe('the pack', function()
    it('reaches rpemotes on the server and on every client, in its own format', function()
        local sim = Sim.new()
        local player = sim:join('Ann'):login()
        local sides = {
            given(sim, function() sim:trigger('onResourceStart', 'rpemotes-reborn') end),
            given(player, function() player:trigger('onClientResourceStart', 'rpemotes-reborn') end),
        }
        expect(sides[1]):equals(sides[2])

        local pack = sides[1]
        expect(pack.Emotes.my_kneel.AnimationOptions.onFootFlag):is(1)
        expect(pack.Emotes.my_tools):equals({ 'Scenario', 'WORLD_HUMAN_HAMMERING', 'Work with a hammer' })
        expect(pack.PropEmotes.my_box.AnimationOptions):has({ PropBone = 28422, PropPlacement = { 0.0, 0.0, 0.0, 0.0, 0.0, 0.0 } })
        expect(pack.Shared.my_highfive[4]):is('my_highfive_2')
        expect(pack.Shared.my_highfive_2[4]):is('my_highfive')
        expect(pack.Shared.my_highfive.AnimationOptions.SyncOffsetFront):near(1.17)
        expect(pack.Walks.My_swagger[1]):is('move_m@swagger@b')
    end)
end)
