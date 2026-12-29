local sim, ann

---What the page knows: every message on top of the ones before.
---@return table
local function page()
    local all = {}
    for _, message in ipairs(ann:nuiMessages('hud')) do
        for key, value in pairs(message.data) do all[key] = value end
    end
    return all
end

local function count() return #ann:nuiMessages('hud') end

before_each(function()
    sim = Sim.new()
    ann = sim:join('Ann')
    ann:nui('ready')
    sim:advance(1500)
end)

describe('the loop', function()
    it('shows a player on foot', function()
        ann:mock('GetPedArmour', 40)
        sim:advance(1000)
        expect(page()):has({ visible = true, health = 100, armour = 40, speed = false, air = false })
    end)

    it('sends nothing while nothing changes', function()
        local before = count()
        sim:advance(10000)
        expect(count()):is(before)
    end)

    it('sends only what changed', function()
        ann:mock('GetPedArmour', 55)
        sim:advance(1000)
        local messages = ann:nuiMessages('hud')
        expect(messages[#messages].data):equals({ armour = 55 })
    end)

    it('sends nothing before the page listens, and everything to a page that was loaded again', function()
        local late = sim:join('Cem')
        sim:advance(2000)
        expect(late:nuiMessages()):count(0)

        local before = count()
        ann:nui('ready')
        sim:advance(1200)
        local health
        for i = before + 1, count() do health = ann:nuiMessages('hud')[i].data.health or health end
        expect(health):is(100)
    end)

    it('steps aside for the pause menu, a black screen and other scripts', function()
        for _, native in ipairs({ 'IsPauseMenuActive', 'IsScreenFadedOut', 'IsHudHidden' }) do
            ann:mock(native, true)
            sim:advance(600)
            expect(page().visible):is(false)
            ann:mock(native, false)
            sim:advance(600)
            expect(page().visible):is(true)
        end
        ann:export('{{name}}', 'show', false)
        sim:advance(600)
        expect(page().visible):is(false)
        ann:export('{{name}}', 'show', true)
        sim:advance(600)
        expect(page().visible):is(true)
    end)
end)

describe('the speedometer', function()
    local car

    before_each(function()
        car = sim:spawn('vehicle', 'sultan', ann:coords())
        ann:mock('GetEntitySpeed', 20.0):mock('GetVehicleCurrentGear', 2):mock('ShouldUseMetricMeasurements', true)
        ann:enter(car)
        sim:advance(1200)
    end)

    it('reads speed, gear and fuel', function()
        ann:mock('GetVehicleFuelLevel', 43.4)
        sim:advance(1200)
        expect(page()):has({ speed = 72, unit = 'km/h', gear = '2', fuel = 43 })
        ann:mock('GetVehicleCurrentGear', 0)
        sim:advance(200)
        expect(page().gear):is('R')
    end)

    it('follows the unit the player chose', function()
        ann:nui('settings', { unit = 'mph' })
        sim:advance(200)
        expect(page()):has({ speed = 45, unit = 'mph' })
    end)

    it('has no gear and no fuel on a bicycle', function()
        ann:mock('GetVehicleClass', 13)
        sim:advance(1200)
        expect(page()):has({ gear = false, fuel = false, broken = false })
    end)

    it('goes away when the player gets out', function()
        ann:leave()
        sim:advance(200)
        expect(page().speed):is(false)
    end)
end)

describe('the needs', function()
    local function shows(hunger, thirst, stress)
        sim:advance(600)
        expect(page()):has({ hunger = hunger, thirst = thirst, stress = stress })
    end

    it('stay away without a framework', function() shows(false, false, false) end)

    it('come from ESX', function()
        ann:trigger('esx_status:onTick', { { name = 'hunger', percent = 61.4 }, { name = 'thirst', percent = 20 }, { name = 'drunk', percent = 5 } })
        shows(61, 20, false)
    end)

    it('come from ox_core, which counts up', function()
        ann:trigger('ox:statusTick', { hunger = 30, thirst = 85, stress = 12 })
        shows(70, 15, 12)
    end)

    it('come from QBCore, old and new', function()
        ann:trigger('QBCore:Player:SetPlayerData', { metadata = { hunger = 90, thirst = 80, stress = 7 } })
        shows(90, 80, 7)
        ann:trigger('QBCore:Client:OnPlayerUpdated', 'metadata', { hunger = 50, thirst = 40, stress = 9 })
        shows(50, 40, 9)
        ann:trigger('hud:client:UpdateNeeds', 33, 22)
        shows(33, 22, 9)
    end)

    it('come from any other script', function()
        ann:export('{{name}}', 'set', 'hunger', 12.6)
        shows(13, false, false)
        ann:export('{{name}}', 'set', 'hunger', nil)
        shows(false, false, false)
        ann:export('{{name}}', 'set', 'mana', 5)
        expect(sim:errors('cannot show mana')):count(1)
    end)
end)

describe('job and money', function()
    local function shows(wanted)
        sim:advance(600)
        expect(page()):has(wanted)
    end

    it('stay away without a framework, the number of the player does not', function()
        shows({ cash = false, bank = false, job = false, id = ann.source })
    end)

    it('come from ESX', function()
        ann:trigger('esx:playerLoaded', { accounts = { { name = 'money', money = 250 }, { name = 'bank', money = 9000 } }, job = { label = 'Mechanic', grade_label = 'Recruit' } })
        shows({ cash = 250, bank = 9000, job = 'Mechanic', grade = 'Recruit' })
        ann:trigger('esx:setAccountMoney', { name = 'money', money = 199 })
        shows({ cash = 199, bank = 9000 })
    end)

    it('come from QBCore, old and new', function()
        ann:trigger('QBCore:Player:SetPlayerData', { metadata = {}, money = { cash = 500, bank = 12 }, job = { label = 'Taxi', grade = { name = 'Driver', level = 1 } } })
        shows({ cash = 500, bank = 12, job = 'Taxi', grade = 'Driver' })
        ann:trigger('QBCore:Client:OnPlayerUpdated', 'money', { cash = 480, bank = 12 })
        shows({ cash = 480, job = 'Taxi' })
    end)

    it('come from any other script', function()
        ann:export('{{name}}', 'set', 'cash', 77)
        ann:export('{{name}}', 'set', 'job', 'Baker')
        shows({ cash = 77, job = 'Baker' })
        ann:export('{{name}}', 'set', 'cash', nil)
        shows({ cash = false })
        ann:export('{{name}}', 'set', 'cash', 'a lot')
        expect(sim:errors('cannot show cash')):count(1)
    end)

    it('warns about the belt only when a belt script says so', function()
        ann:enter(sim:spawn('vehicle', 'sultan', ann:coords()))
        sim:advance(1200)
        expect(page().unbelted):is(false)
        ann:export('{{name}}', 'set', 'belt', false)
        sim:advance(1200)
        expect(page().unbelted):is(true)
        ann:export('{{name}}', 'set', 'belt', true)
        sim:advance(1200)
        expect(page().unbelted):is(false)
    end)
end)

describe('the settings', function()
    it('open with a command, close with the same one, and are kept', function()
        ann:command('{{ident}}')
        expect(ann:nuiFocus()):is(true)
        ann:command('{{ident}}')
        expect(ann:nuiFocus()):is(false)

        ann:nui('settings', { scale = 1.1, places = { vehicle = { x = 0.5, y = 0.9 } } })
        sim:restart('{{name}}')
        sim:advance(500)
        expect(ann:nui('ready').settings.places):equals({ vehicle = { x = 0.5, y = 0.9 } })
    end)

    it('tell the page where the minimap is', function()
        local map = page().map
        expect(map.w > 0 and map.h > 0):is(true)
        ann:mock('IsBigmapActive', true)
        sim:advance(1100)
        expect(page().map):is(false)
    end)
end)

it('gives the game its own signs back when it stops', function()
    local watch = sim:watch('ResetHudComponentValues')
    sim:stop('{{name}}')
    expect(#watch):is(2)
end)
