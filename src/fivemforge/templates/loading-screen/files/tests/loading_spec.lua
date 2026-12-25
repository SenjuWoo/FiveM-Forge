local sim, ann

before_each(function()
    sim = Sim.new()
    ann = sim:join('Ann')
end)

local function gone() return ann.realm.loadingDone == true end

it('goes away when the player has spawned, after the page has faded', function()
    expect(gone()):is(false)
    ann:trigger('playerSpawned')
    sim:advance(300)
    expect(gone()):is(false)
    sim:advance(500)
    expect(gone()):is(true)
end)

it('goes away after a minute even if nothing ever spawns the player', function()
    sim:advance(50000)
    expect(gone()):is(false)
    sim:advance(15000)
    expect(gone()):is(true)
end)

it('says goodbye only once', function()
    ann:trigger('playerSpawned')
    ann:trigger('QBCore:Client:OnPlayerLoaded')
    sim:advance(1000)
    expect(#ann.realm.loadingMessages):is(1)
end)
