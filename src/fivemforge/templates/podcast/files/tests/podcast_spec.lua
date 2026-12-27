local RESOURCE = '{{name}}'
local sim, player

local function shows() return player:nui('ready').config.shows end

local function ep(showId, episodeId)
    for _, show in ipairs(shows()) do
        if show.id == showId then
            for _, episode in ipairs(show.episodes) do
                if episode.id == episodeId then return episode end
            end
        end
    end
end

before_each(function()
    sim = Sim.new()
    player = sim:join('Ann')
    player:nui('ready')
    sim:advance(600)
end)

describe('the page', function()
    it('gets the shows and episodes, each file ready to play', function()
        local list = shows()
        expect(#list):is(1)
        expect(list[1].title):is('Morning Drive')
        expect(list[1].author):is('Los Santos Local')
        expect(list[1].episodes[1].url):is('audio/episode.ogg')
        expect(list[1].episodes[2].saved):is(nil)
        expect(player:nui('ready').config.last):is(nil)
    end)

    it('opens with the command, takes the focus, and closes again', function()
        expect(player:nuiFocus()):is(false)
        player:command('{{ident}}')
        sim:advance(600)
        expect(player:nuiFocus()):is(true)
        expect(#player:nuiMessages('open')):is(1)
        player:nui('close')
        sim:advance(600)
        expect(player:nuiFocus()):is(false)
        expect(#player:nuiMessages('close')):is(1)
    end)

    it('opens on a chosen episode from a script and refuses one that does not exist', function()
        expect(player:export(RESOURCE, 'open', 'mornings', 'ep2')):is(true)
        local messages = player:nuiMessages('open')
        expect(messages[#messages].data.play):equals({ show = 'mornings', episode = 'ep2' })
        player:nui('close')
        sim:advance(600)

        expect(player:export(RESOURCE, 'open', 'mornings', 'gone')):is(false)
        expect(player:export(RESOURCE, 'open', 'nothing', 'ep2')):is(false)
        expect(player:export(RESOURCE, 'open')):is(true)
        player:export(RESOURCE, 'close')
        sim:advance(600)
        expect(player:nuiFocus()):is(false)
    end)

    it('remembers where each episode stopped, its speed, and the last episode played', function()
        player:nui('save', { show = 'mornings', episode = 'ep2', position = 95.5, speed = 1.5, duration = 2520 })
        sim:advance(600)
        local episodes = shows()[1].episodes
        expect(episodes[1].saved):is(nil)
        expect(episodes[2].saved):equals({ position = 95.5, speed = 1.5, duration = 2520 })
        expect(player:nui('ready').config.last):equals({ show = 'mornings', episode = 'ep2' })
    end)

    it('keeps the place when the resource starts again', function()
        player:nui('save', { show = 'mornings', episode = 'ep1', position = 41.25, speed = 1.25, duration = 1820 })
        sim:advance(600)
        sim:restart(RESOURCE)
        sim:advance(1500)
        player:nui('ready')
        local saved = ep('mornings', 'ep1').saved
        expect(saved.position):is(41.25)
        expect(saved.speed):is(1.25)
        expect(player:nui('ready').config.last):equals({ show = 'mornings', episode = 'ep1' })
    end)

    it('takes only real episodes and sane numbers, and keeps a strange speed within bounds', function()
        for _, junk in ipairs({ {}, { show = 'mornings', episode = 'ep1', position = 'soon' }, { show = 'mornings', episode = 'ep1', position = -5 },
            { show = 'mornings', episode = 'ep1', position = 0 / 0 }, { show = 'mornings', episode = 'gone', position = 1 }, 'x' }) do
            player:nui('save', junk)
        end
        sim:advance(600)
        expect(ep('mornings', 'ep1').saved):is(nil)
        expect(player:nui('ready').config.last):is(nil)

        player:nui('save', { show = 'mornings', episode = 'ep1', position = 12, speed = 9, duration = 'long' })
        sim:advance(600)
        expect(ep('mornings', 'ep1').saved):equals({ position = 12, speed = 2.0, duration = 0.0 })
        expect(sim:errors()):count(0)
    end)

    it('lets the page go when the resource stops', function()
        player:command('{{ident}}')
        sim:advance(600)
        expect(player:nuiFocus()):is(true)
        sim:stop(RESOURCE)
        sim:advance(600)
        expect(player:nuiFocus()):is(false)
    end)
end)
