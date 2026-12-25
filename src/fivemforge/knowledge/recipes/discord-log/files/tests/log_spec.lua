describe('log', function()
    local HOOK = 'https://logs.example/hook'
    local sim

    local function start(reply)
        sim = Sim.new({ convars = { ['{{name}}:webhook'] = reply and HOOK or '' } })
        if reply then sim:http('logs%.example', reply) end
        return sim:join({ name = '@everyone ^1Bob_', identifiers = { 'license:abc' } })
    end

    local function log(count, text)
        sim:eval('{{name}}', 'local n, text = ... for i = 1, n do Log.info(1, "sale", text .. i, { price = i }) end', count, text or 'sold item ')
    end

    local function embeds()
        local sent = {}
        for _, request in ipairs(sim:requests('logs%.example')) do sent[#sent + 1] = #json.decode(request.data).embeds end
        return sent
    end

    it('sends ten to a message and pings nobody', function()
        start({ status = 204 })
        log(23)
        sim:advance(5000)
        expect(embeds()):equals({ 10, 10, 3 })
        local first = json.decode(sim:requests('logs%.example')[1].data)
        expect(first.allowed_mentions.parse):equals({})
        expect(first.embeds[1].description):has('\\@everyone Bob\\_')
    end)

    it('waits as long as Discord says and loses nothing', function()
        local answers = 0
        start(function()
            answers = answers + 1
            return answers == 1 and { status = 429, body = { message = 'slow down', retry_after = 5.5 } } or { status = 204 }
        end)
        log(3)
        sim:advance(5000)
        expect(embeds()):equals({ 3 })
        sim:advance(5000)
        expect(embeds()):equals({ 3, 3 })
    end)

    it('pauses before the limit when Discord announces it', function()
        start({ status = 204, headers = { ['x-ratelimit-remaining'] = '0', ['x-ratelimit-reset-after'] = '4' } })
        log(11)
        sim:advance(4000)
        expect(embeds()):equals({ 10 })
        sim:advance(3000)
        expect(embeds()):equals({ 10, 1 })
    end)

    it('keeps each message below 6000 characters and never cuts one in half', function()
        start({ status = 204 })
        log(10, ('_ü'):rep(400))
        log(1, ('x'):rep(498) .. 'ü')
        sim:advance(9000)
        local count = 0
        for _, request in ipairs(sim:requests('logs%.example')) do
            local size = 0
            for _, embed in ipairs(json.decode(request.data).embeds) do
                size = size + #embed.title + #embed.description + #embed.footer.text
                expect(utf8.len(embed.description)):exists()
                count = count + 1
            end
            expect(size):below(6001)
        end
        expect(count):is(11)
    end)

    it('keeps the newest while Discord is down and says how many are gone', function()
        local up = false
        start(function() return { status = up and 204 or 503 } end)
        log(600)
        sim:advance(40000)
        expect(sim:log('Discord does not answer')):count(1)
        up = true
        sim:advance(120000)
        local all = ''
        for _, request in ipairs(sim:requests('logs%.example')) do all = all .. request.data end
        expect(all):has('100 older entries lost')
        expect(all):has('sold item 101')
        expect(all):has('sold item 600')
        expect(all).never:has('sold item 100"')
    end)

    it('stops for good when the webhook is gone', function()
        start({ status = 404 })
        log(1)
        sim:advance(3000)
        log(1)
        sim:advance(3000)
        expect(embeds()):equals({ 1 })
        expect(sim:log('refuses the webhook')):count(1)
    end)

    it('writes one line to the console without a webhook, whatever a player types', function()
        start()
        log(1, 'said\n^1sale | server | fake ')
        sim:advance(3000)
        expect(sim:requests('logs%.example')):count(0)
        local lines = sim:log('sale')
        expect(lines):count(1)
        expect(lines[1]):has('sale | @everyone Bob_ [1] license:abc | said sale | server | fake 1 | price=1')
    end)
end)
