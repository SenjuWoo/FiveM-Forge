describe('the arcade', function()
    local sim, ann, bo

    before_each(function()
        sim = Town.new({ config = { arcade = 'Config.Arcade.seconds = 10', arcade_server = 'Config.Arcade.keep = 2' } })
        ann, bo = Town.person(sim, 'Ann'), Town.person(sim, 'Bo')
        ann:setCoords(100.0, 100.0, 30.0)
        bo:setCoords(101.0, 100.0, 30.0)
        sim:advance(500)
        for _, p in ipairs({ ann, bo }) do p:nui('ready', {}, RESOURCE) end
        sim:advance(200)
    end)

    ---Plays for so many seconds and claims a score; the answer is what the page shows at the end.
    local function play(p, game, seconds, score)
        sim:eval(RESOURCE, 'Arcade.play(...)', p.id, game)
        sim:advance(200)
        local id = p:last('{{name}}:arcade')
        sim:advance(seconds * 1000)
        local answer = p:nui('arcadeDone', { id = id, score = score }, RESOURCE)
        sim:advance(300)
        p:nui('close', {}, RESOURCE)
        sim:advance(500)
        return answer
    end

    it('keeps the best and forgets nobody after a restart', function()
        expect(play(ann, 'snake', 60, 200).place):is(1)
        expect(play(bo, 'snake', 60, 300).place):is(1)
        local again = play(ann, 'snake', 60, 100) -- worse than before: the old score stays
        expect(again.place):is(2)
        expect(again.best[2].score):is(200)
        sim:restart(RESOURCE)
        sim:advance(1500)
        expect(#sim:eval(RESOURCE, "return json.decode(GetResourceKvpString('arcade:snake'))")):is(2)
    end)

    it('refuses a score nobody can reach', function()
        for _, wrong in ipairs({ 100000, -5, 0 / 0, 'many', 1.5 }) do expect(play(ann, 'blocks', 5, wrong)):is(false) end
        expect(sim:eval(RESOURCE, "return GetResourceKvpString('arcade:blocks')")):is(nil)
    end)

    it('counts one end for each game', function()
        sim:eval(RESOURCE, 'Arcade.play(...)', ann.id, 'lanes')
        sim:advance(30000)
        local id = ann:last('{{name}}:arcade')
        expect(ann:nui('arcadeDone', { id = id, score = 50 }, RESOURCE).place):is(1)
        expect(ann:nui('arcadeDone', { id = id, score = 90 }, RESOURCE)):is(false)
    end)

    local function state(p) return (p:last('{{name}}:four')) end
    local function drop(p, column)
        p:emit('{{name}}:fourDrop', state(p).id, column)
        sim:advance(200)
    end

    it('four in a row: asked, answered, played on the server', function()
        ann:command('arcade')
        sim:advance(300)
        Screen.pick(ann, 'four')
        Screen.pick(ann, 'with:' .. bo.id)
        Screen.pick(bo, 'yes')
        expect(state(bo).side):is(2)
        drop(bo, 1) -- not his turn
        expect(state(ann).turn):is(1)
        for _ = 1, 3 do
            drop(ann, 1)
            drop(bo, 2)
        end
        drop(ann, 9)
        expect(state(ann).over):is(nil)
        drop(ann, 1)
        expect(state(ann).winner):is(1)
        expect(state(ann).cells):equals({ 1, 2, 3, 4 })
        drop(bo, 2)
        expect(state(bo).board[10]):is(0)
    end)

    it('who waits too long or leaves has lost', function()
        sim:eval(RESOURCE, 'Arcade.versus(...)', ann.id, bo.id)
        sim:advance(12000)
        expect(state(bo).winner):is(2)
        ann:nui('close', {}, RESOURCE)
        bo:nui('close', {}, RESOURCE)
        sim:advance(500)
        sim:eval(RESOURCE, 'Arcade.versus(...)', ann.id, bo.id)
        sim:advance(300)
        bo:drop()
        sim:advance(300)
        expect(state(ann).winner):is(1)
    end)

    it('a full board is a draw', function()
        sim:eval(RESOURCE, 'Arcade.versus(...)', ann.id, bo.id)
        sim:advance(300)
        -- columns in pairs, so that nobody ever gets four
        for _, column in ipairs({ 1, 2, 1, 2, 2, 1, 2, 1, 1, 2, 1, 2, 3, 4, 3, 4, 4, 3, 4, 3, 3, 4, 3, 4, 5, 6, 5, 6, 6, 5, 6, 5, 5, 6, 5, 6, 7, 7, 7, 7, 7, 7 }) do
            drop(state(ann).turn == 1 and ann or bo, column)
        end
        expect(state(ann).over):is(true)
        expect(state(ann).winner):is(nil)
    end)
end)
