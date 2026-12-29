-- Stand-ins for two phones, written after their documentation: they keep what the app hands over.
local LB = [[
    apps, sent = {}, {}
    exports('AddCustomApp', function(app) apps[app.identifier] = app return true end)
    exports('SendCustomAppMessage', function(id, message) sent[#sent + 1] = { id = id, action = message.action } end)
    exports('RemoveCustomApp', function(id) apps[id] = nil return true end)
    exports('names', function() local list = {} for id, app in pairs(apps) do list[#list + 1] = { id = id, name = app.name, ui = app.ui } end return list end)
    exports('open', function(id) apps[id].onOpen() end)
    exports('heard', function() return sent end)
]]
local YSERIES = [[
    local ready, apps = false, {}
    SetTimeout(3000, function() ready = true end)
    exports('GetDataLoaded', function() return ready end)
    exports('AddCustomApp', function(app) assert(ready, 'too early') apps[#apps + 1] = app.key end)
    exports('count', function() return #apps end)
]]

it('puts itself into lb-phone, speaks to its page there, and comes back when the phone restarts', function()
    local sim = Sim.new({ stubs = { ['lb-phone'] = { client = LB } } })
    local ann = sim:join('Ann')
    sim:advance(2000)
    local apps = ann:export('lb-phone', 'names')
    expect(apps):count(1)
    expect(apps[1].ui):is('{{name}}/web/index.html')

    ann:export('lb-phone', 'open', apps[1].id)
    ann:nui('ready', { inside = true })
    sim:advance(200)
    local heard = ann:export('lb-phone', 'heard')
    expect(heard[1]):equals({ id = apps[1].id, action = 'open' })

    sim:restart('lb-phone')
    sim:advance(2000)
    expect(ann:export('lb-phone', 'names')):count(1)
end)

it('waits until a phone has loaded its data', function()
    local sim = Sim.new({ stubs = { yseries = { client = YSERIES } } })
    local ann = sim:join('Ann')
    sim:advance(2000)
    expect(ann:export('yseries', 'count')):is(0)
    sim:advance(3000)
    expect(ann:export('yseries', 'count')):is(1)
end)
