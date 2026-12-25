describe('bridge to other scripts', function()
    local sim, p, running

    -- Stands in for the exports of a script: writes down every call and gives a fixed answer.
    local FAKE = [[
        local resource, answers = ...
        Calls = Calls or {}
        for name, answer in pairs(answers) do
            AddEventHandler(('__cfx_export_%s_%s'):format(resource, name), function(give)
                give(function(...)
                    Calls[#Calls + 1] = { name, ... }
                    return answer
                end)
            end)
        end
    ]]

    -- For the bridge only the scripts of `running` run, whatever the server around it has. Other files of the resource see the real ones.
    local STATES = "Running = {} local function GetResourceState(name) return Running[name] and 'started' or 'missing' end\n"

    local function world(convars)
        sim = Sim.new({ convars = convars, files = { ['{{name}}/shared/bridge.lua'] = function(text) return STATES .. text end } })
        p = sim:join('Ann')
        sim:advance(500)
        running = setmetatable({}, { __newindex = function(_, resource, on)
            for _, side in ipairs({ sim, p }) do side:eval('{{name}}', 'local name, on = ... Running[name] = on', resource, on) end
        end })
    end

    local function run(resource, answers)
        running[resource] = true
        sim:eval('{{name}}', FAKE, resource, answers or {})
    end

    local function call(name, ...) return sim:eval('{{name}}', ('return Bridge.%s(...)'):format(name), ...) end

    before_each(function() world() end)

    it('answers false when no script runs, one fails or the function is missing', function()
        local script = [[return Bridge.call('test', { { 'other', function() %s end } })]]
        expect(sim:eval('{{name}}', script:format('return 5'))):is(false)
        run('other')
        expect({ sim:eval('{{name}}', script:format('return 5')) }):equals({ true, 5 })
        expect(sim:eval('{{name}}', script:format([[error('broken')]]))):is(false)
        expect(sim:eval('{{name}}', script:format('return exports.other:Nothing()'))):is(false)
        expect(sim:log('other failed')):count(2)
    end)

    it('says once that two scripts do the same job, and takes the one the convar names', function()
        local script = [[return select(2, Bridge.call('test', {
            { 'one', function() return 1 end }, { 'two', function() return 2 end }, { 'core', builtin = true, function() return 3 end },
        }))]]
        run('core')
        expect(sim:eval('{{name}}', script)):is(3)
        run('two')
        expect(sim:eval('{{name}}', script)):is(2)
        expect(sim:log('both do')):count(0)
        run('one')
        expect(sim:eval('{{name}}', script)):is(1)
        expect(sim:eval('{{name}}', script)):is(1)
        expect(sim:log('both do')):count(1)

        for wanted, answer in pairs({ two = 2, core = 3, missing = 1 }) do
            world({ ['{{ident}}:test'] = wanted })
            for _, name in ipairs({ 'one', 'two', 'core' }) do run(name) end
            expect(sim:eval('{{name}}', script)):is(answer)
        end
        world({ ['{{ident}}:test'] = 'none' })
        run('one')
        expect(sim:eval('{{name}}', script)):is(nil)
    end)
--@if contracts=dispatch

    it('sends an alert to the dispatch script', function()
        local alert = { title = 'Shop robbery', code = '10-90', coords = vec3(1.0, 2.0, 3.0), urgent = true }
        expect(call('alert', alert)):is(false)

        run('ps-dispatch')
        sim:eval('{{name}}', [[AddEventHandler('ps-dispatch:server:notify', function(data) Got = data end)]])
        expect(call('alert', alert)):is(true)
        local got = sim:eval('{{name}}', 'Got')
        expect(got):has({ message = 'Shop robbery', code = '10-90', priority = 1 })
        expect(got.jobs):equals({ 'leo' })

        world()
        run('lb-tablet', { AddDispatch = 7 })
        alert.job = 'ambulance'
        expect(call('alert', alert)):is(true)
        expect(sim:eval('{{name}}', 'Calls[1][2]')):has({ title = 'Shop robbery', priority = 'high', job = 'ambulance' })

        alert.job = 'mayor'
        expect(function() call('alert', alert) end):fails('police')
    end)

    it('leaves the alert to you when the Qbox police has no player to show', function()
        run('qbx_police')
        sim:eval('{{name}}', [[AddEventHandler('police:server:policeAlert', function(text, _, src) Got = { text, src } end)]])
        expect(call('alert', { title = 'Fight', coords = vec3(1.0, 2.0, 3.0) })):is(false)
        expect(call('alert', { title = 'Fight', coords = vec3(1.0, 2.0, 3.0), src = p.id })):is(true)
        expect(sim:eval('{{name}}', 'Got')):equals({ 'Fight', p.id })
    end)
--@end
--@if contracts=phone

    it('reads the number, sends mails and notifications', function()
        local mail = { sender = 'Bank', subject = 'Loan', message = 'Paid out.' }
        expect(call('phoneNumber', p.id)):is(nil)
        expect(call('phoneMail', p.id, mail)):is(false)
        expect(call('phoneNotify', p.id, 'Bank', 'Paid out.')):is(false)

        run('lb-phone', { GetEquippedPhoneNumber = 5551234, GetEmailAddress = 'ann@town', SendMail = true, SendNotification = true })
        expect(call('phoneNumber', p.id)):is('5551234')
        expect(call('phoneMail', p.id, mail)):is(true)
        expect(call('phoneNotify', p.id, 'Bank', 'Paid out.')):is(true)
        expect(sim:eval('{{name}}', 'Calls[4][2]')):equals({ to = 'ann@town', sender = 'Bank', subject = 'Loan', message = 'Paid out.' })
    end)

    it('says so when the phone has no call for it', function()
        run('npwd', { getPlayerData = { phoneNumber = '5550000' } })
        expect(call('phoneNumber', p.id)):is('5550000')
        expect(call('phoneMail', p.id, { sender = 'a', subject = 'b', message = 'c' })):is(false)
    end)
--@end
--@if contracts=banking

    it('takes from a job account only what is there', function()
        expect(call('societyTake', 'police', 10, 'test')):is(false)

        run('qb-banking', { GetAccount = { account_name = 'police' }, GetAccountBalance = 500, AddMoney = true, RemoveMoney = true })
        expect(call('societyBalance', 'police')):is(500)
        expect(call('societyTake', 'police', 501, 'test')):is(false)
        for _, amount in ipairs({ -5, 0, 1.5, 0 / 0, 1 / 0, '10', 2 ^ 40 }) do
            expect(call('societyTake', 'police', amount, 'test')):is(false)
            expect(call('societyAdd', 'police', amount, 'test')):is(false)
        end
        expect(sim:eval('{{name}}', [[local n = 0 for _, c in ipairs(Calls) do if c[1] == 'RemoveMoney' or c[1] == 'AddMoney' then n = n + 1 end end return n]])):is(0)
        expect(call('societyTake', 'police', 500, 'test')):is(true)
        expect(call('societyAdd', 'police', 20, 'test')):is(true)
    end)

    it('works with the shared accounts of ESX, whose old versions answer nothing', function()
        run('esx_addonaccount')
        sim:eval('{{name}}', [[
            Money = 100
            AddEventHandler('esx_addonaccount:getSharedAccount', function(name, cb)
                if name ~= 'society_police' then return cb(nil) end
                cb({ money = Money, addMoney = function(n) Money = Money + n end, removeMoney = function(n) Money = Money - n end })
            end)
        ]])
        expect(call('societyBalance', 'nobody')):is(nil)
        expect(call('societyAdd', 'nobody', 5, 'test')):is(false)
        expect(call('societyAdd', 'police', 50, 'test')):is(true)
        expect(call('societyTake', 'police', 151, 'test')):is(false)
        expect(call('societyTake', 'police', 150, 'test')):is(true)
        expect(call('societyBalance', 'police')):is(0)
    end)
--@end
--@if contracts=fuel

    it('sets the fuel through the player who controls the vehicle', function()
        local car = sim:spawn('vehicle', 'sultan', p:coords())
        p:enter(car, -1)
        sim:advance(500)
        local server = 'return Bridge.setFuel(NetworkGetEntityFromNetworkId(...), 40)'
        local client = 'return Bridge.getFuel(NetworkGetEntityFromNetworkId(...))'

        expect(sim:eval('{{name}}', server, car.net)):is(true)
        sim:advance(200)
        expect(p:eval('{{name}}', client, car.net)):is(40.0)

        running.ox_fuel = true
        expect(sim:eval('{{name}}', server:gsub('40', '250'), car.net)):is(true)
        sim:advance(200)
        expect(p:eval('{{name}}', 'return Entity(NetworkGetEntityFromNetworkId(...)).state.fuel', car.net)):is(100.0)
        expect(call('setFuel', 987654, 40)):is(false)
    end)

    it('asks the fuel script', function()
        local car = sim:spawn('vehicle', 'sultan', p:coords())
        p:enter(car, -1)
        sim:advance(500)
        running.LegacyFuel = true
        p:eval('{{name}}', FAKE, 'LegacyFuel', { GetFuel = 12.5, SetFuel = true })
        expect(p:eval('{{name}}', 'return Bridge.getFuel(NetworkGetEntityFromNetworkId(...))', car.net)):is(12.5)
        sim:eval('{{name}}', 'Bridge.setFuel(NetworkGetEntityFromNetworkId(...), 30)', car.net)
        sim:advance(200)
        expect(p:eval('{{name}}', 'return Calls[#Calls][3], Calls[#Calls][4]')):is(30.0)
    end)
--@end
--@if contracts=keys

    it('gives keys by plate or by vehicle, as the script wants it', function()
        local car = sim:spawn('vehicle', 'sultan', p:coords())
        local code = [[
            local net, src, plate = ...
            Vehicle = NetworkGetEntityFromNetworkId(net)
            return Bridge.giveKeys(src, Vehicle, plate), Bridge.removeKeys(src, Vehicle, plate)
        ]]
        expect({ sim:eval('{{name}}', code, car.net, p.id, 'AB 1') }):equals({ false, false })

        run('qb-vehiclekeys', { GiveKeys = true, RemoveKeys = true })
        expect({ sim:eval('{{name}}', code, car.net, p.id) }):equals({ false, false }) -- no plate yet
        expect({ sim:eval('{{name}}', code, car.net, p.id, 'NEW 1') }):equals({ true, true })
        p:eval('{{name}}', "SetVehicleNumberPlateText(NetworkGetEntityFromNetworkId(...), 'AB 1')", car.net)
        sim:advance(500)
        expect({ sim:eval('{{name}}', code, car.net, p.id) }):equals({ true, true })
        expect(sim:eval('{{name}}', 'return Calls[1][3], Calls[3][3]')):is('NEW 1')
        expect(sim:eval('{{name}}', 'Calls[3][3]')):is('AB 1')

        run('qbx_vehiclekeys', { GiveKeys = true, RemoveKeys = true })
        sim:eval('{{name}}', code, car.net, p.id)
        expect(sim:eval('{{name}}', 'return Calls[5][3] == Vehicle')):is(true)
        expect(call('giveKeys', p.id, 987654)):is(false)
    end)
--@end
--@if contracts=clothing

    it('opens the clothing menu and puts the look back on', function()
        expect(p:eval('{{name}}', 'return Bridge.openClothing()')):is(false)
        expect(p:eval('{{name}}', 'return Bridge.reloadSkin()')):is(false)

        running['illenium-appearance'] = true
        p:eval('{{name}}', [[
            Seen = {}
            for _, name in ipairs({ 'openClothingShopMenu', 'reloadSkin' }) do
                AddEventHandler('illenium-appearance:client:' .. name, function() Seen[#Seen + 1] = name end)
            end
        ]])
        expect(p:eval('{{name}}', 'return Bridge.openClothing()')):is(true)
        expect(p:eval('{{name}}', 'return Bridge.reloadSkin()')):is(true)
        expect(p:eval('{{name}}', 'Seen')):equals({ 'openClothingShopMenu', 'reloadSkin' })
    end)
--@end
--@if contracts=notify

    it('notifies with the script that runs, else with the game itself', function()
        call('notify', p.id, 'Saved', 'success')
        sim:advance(200)
        expect(p:notifications()):has('Saved')

        running.ox_lib = true
        running['qb-core'] = true
        p:eval('{{name}}', [[RegisterNetEvent('ox_lib:notify', function(data) Got = data end)]])
        call('notify', p.id, 'Again', 'error')
        sim:advance(200)
        expect(p:eval('{{name}}', 'Got')):equals({ description = 'Again', type = 'error' })

        running.okokNotify = true
        p:eval('{{name}}', [[RegisterNetEvent('okokNotify:Alert', function(...) Got = { ... } end)]])
        call('notify', p.id, 'Third')
        sim:advance(200)
        expect(p:eval('{{name}}', 'Got')):equals({ '', 'Third', 5000, 'info', false })
        expect(sim:log('both do')):count(0)
    end)
--@end
--@if contracts=clock

    it('reads the time and the weather of the script that keeps them', function()
        run('qb-weathersync', { getTime = 22, getWeatherState = 'RAIN' })
        expect({ call('time') }):equals({ 22, 0 })
        expect(call('weather')):is('RAIN')

        running['qb-weathersync'], running['Renewed-Weathersync'] = nil, true
        sim:eval('{{name}}', "GlobalState.currentTime = { hour = 6, minute = 30 }; GlobalState.weather = { weather = 'SNOW', time = 5 }")
        expect({ call('time') }):equals({ 6, 30 })
        expect(call('weather')):is('SNOW')
    end)

    it('goes by the real clock when nothing keeps the time', function()
        local hour, minute = call('time')
        expect(hour >= 0 and hour < 24 and minute >= 0 and minute < 60):is(true)
        expect(call('weather')):is(nil)
    end)
--@end
end)
