describe('the app in the phone', function()
    local sim, ann, bo

    local STORE <const> = [[
        Apps = {}
        exports('AddCustomApp', function(app) Apps[app.identifier] = app return true end)
        exports('RemoveCustomApp', function(id) Apps[id] = nil end)
    ]]

    local function town(options)
        sim = Town.new(options)
        ann, bo = Town.person(sim, 'Ann'), Town.person(sim, 'Bo')
        sim:advance(3000)
    end
    local function ask(p, what, ...) return p:eval(RESOURCE, 'return lib.callback.await(...)', '{{name}}:' .. what, false, ...) end
    local function texts(screen)
        local list = {}
        for _, row in ipairs(screen.rows) do list[#list + 1] = row.text end
        return table.concat(list, '|')
    end

    it('is told to the phone of the server', function()
        town({ stubs = { ['lb-phone'] = { client = STORE } } })
        local app = ann:eval('lb-phone', 'for _, app in pairs(Apps) do return app end')
        expect(app.ui):is(RESOURCE .. '/web/phone/index.html')
        expect(app.icon):has('https://cfx-nui-' .. RESOURCE)
    end)

    it('shows small ads, and lets only the owner take one down', function()
        town()
        ask(ann, 'phone', 'ads')
        expect(ask(ann, 'phonePick', 'new', 'Selling a red bicycle').good):is(true)
        local seen = ask(bo, 'phone', 'ads')
        expect(texts(seen)):has('red bicycle')
        expect(seen.rows[2].button):is(false)
        expect(ask(bo, 'phonePick', 'drop:1')):is(nil)
        expect(texts(ask(bo, 'phone', 'ads'))):has('red bicycle')
        sim:advance(3000)
        ask(ann, 'phone', 'ads')
        ask(ann, 'phonePick', 'drop:1')
        sim:advance(3000)
        expect(texts(ask(bo, 'phone', 'ads'))).never:has('red bicycle')
    end)

    it('refuses what was not offered', function()
        town()
        expect(ask(ann, 'phonePick', 'new', 'No page was opened before')):is(nil)
        ask(ann, 'phone', 'ads')
        expect(ask(ann, 'phonePick', 'new', 'abc')):is(nil)
        expect(ask(ann, 'phonePick', 'new', ('x'):rep(5000))):is(nil)
        expect(ask(ann, 'phonePick', { 1 }, 5)):is(nil)
        expect(#ask(bo, 'phone', 'ads').rows):is(1)
    end)

    it('can ask for a phone', function()
        town({ config = { ['phone-app_server'] = "Config.PhoneApp.needs = { ace = 'phone.use' }" } })
        expect(#ask(ann, 'phone', 'ads').rows):is(0)
        ann:allow('phone.use')
        sim:advance(3000)
        expect(#ask(ann, 'phone', 'ads').rows):is(1)
    end)
end)
