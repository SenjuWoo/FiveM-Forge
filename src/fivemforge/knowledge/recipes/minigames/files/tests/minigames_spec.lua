describe('minigames', function()
    local sim, p

    before_each(function()
        sim = Town.new()
        p = Town.person(sim, 'Thief')
        sim:advance(500)
        p:nui('ready', {}, RESOURCE)
        sim:eval(RESOURCE, [[
            Results = {}
            function Play(src, name, level) CreateThread(function() Results[#Results + 1] = Minigame.play(src, name, level) end) end
        ]])
    end)

    local id, puzzle
    local function play(name, level)
        sim:eval(RESOURCE, 'Play(...)', p.id, name, level or 1)
        sim:advance(200)
        local _
        id, _, puzzle = p:last('{{name}}:game')
    end
    local function results() return sim:eval(RESOURCE, 'return Results') end
    local function answer(value, after)
        sim:advance(after or 15000)
        p:nui('gameDone', { answer = value }, RESOURCE)
        sim:advance(300)
        return results()[#results()]
    end

    it('show the page, and give the focus back at the end', function()
        play('wires')
        expect(p:nuiMessages('open', RESOURCE)[1].data.data.game):is('wires')
        expect((p:nuiFocus())):is(true)
        p:nui('close', {}, RESOURCE)
        sim:advance(500)
        expect((p:nuiFocus())):is(false)
        expect(results()):equals({ false })
    end)

    it('wires: every wire has to meet its own', function()
        play('wires', 3)
        local right = {}
        for i, wire in ipairs(puzzle.left) do
            for k, other in ipairs(puzzle.right) do if other == wire then right[i] = k end end
        end
        expect(answer(right)):is(true)
        play('wires', 3)
        expect(answer({ 1, 1, 1, 1, 1, 1 })):is(false)
    end)

    it('memory, safe and lockpick: the solution counts, not the claim', function()
        play('memory', 2)
        expect(answer(puzzle.order)):is(true)
        play('memory', 2)
        expect(answer({ 1, 2 })):is(false)
        play('safe')
        expect(answer(puzzle.numbers)):is(true)
        play('lockpick', 5)
        expect(answer(puzzle.pins)):is(true)
        play('lockpick', 5)
        expect(answer({ -1, 0 / 0, 1 })):is(false)
        play('safe')
        expect(answer(true)):is(false)
    end)

    it('timing: the marker has to be in the field at that moment', function()
        play('timing', 2)
        local presses, at = {}, 0
        for i, field in ipairs(puzzle.fields) do
            presses[i] = at + (field.from + field.width / 2) * puzzle.period
            at = at + puzzle.period * 2
        end
        expect(answer(presses)):is(true)
        play('timing', 2)
        expect(answer({ 0, 0, 0 })):is(false)
    end)

    it('rhythm: three of four have to be on time', function()
        play('rhythm')
        local hits = {}
        for i, note in ipairs(puzzle.notes) do hits[i] = i % 5 == 0 and 0 or note.at end
        expect(answer(hits)):is(true)
        play('rhythm')
        for i in ipairs(puzzle.notes) do hits[i] = 0 end
        expect(answer(hits)):is(false)
    end)

    it('slide: the moves are made again on the server', function()
        play('slide')
        expect(answer({})):is(false)
        play('slide')
        expect(answer({ 1, 1, 'x', 99 })):is(false)
        play('slide')
        -- Nearest solution by trying: the board of level 1 is ten moves away from order.
        local key = function(b) return table.concat(b) end
        local seen, queue = { [key(puzzle.board)] = true }, { { board = puzzle.board, moves = {} } }
        local solution
        while not solution do
            local now = table.remove(queue, 1)
            if key(now.board) == '123456789' then solution = now.moves break end
            local gap = key(now.board):find('9')
            for _, cell in ipairs({ gap - 3, gap + 3, gap % 3 ~= 1 and gap - 1 or 0, gap % 3 ~= 0 and gap + 1 or 0 }) do
                if cell >= 1 and cell <= 9 then
                    local board, moves = { table.unpack(now.board) }, { table.unpack(now.moves) }
                    board[gap], board[cell] = board[cell], 9
                    moves[#moves + 1] = cell
                    if not seen[key(board)] then
                        seen[key(board)] = true
                        queue[#queue + 1] = { board = board, moves = moves }
                    end
                end
            end
        end
        expect(answer(solution)):is(true)
    end)

    it('code: the digits stay on the server, and it counts the tries', function()
        play('code', 5)
        expect(puzzle.digits):is(nil)
        local found, solved
        for a = 1, 6 do
            local hint = p:callback('{{name}}:gameGuess', id, { a, a, a, a })
            expect(hint ~= nil):is(true)
            found = found or hint.right > 0
            solved = hint.right == 4 -- four times the same digit
            if solved then break end
        end
        expect(found):is(true)
        expect(p:callback('{{name}}:gameGuess', id, { 1, 1, 1, 1 })):is(nil)
        expect(answer(true)):is(solved)

        play('code')
        sim:eval(RESOURCE, 'math.randomseed(1)')
        expect(p:callback('{{name}}:gameGuess', id, { 9, 'x', 1, 1 })):is(nil)
        expect(p:callback('{{name}}:gameGuess', id + 1, { 1, 1, 1, 1 })):is(nil)
        expect(answer(true)):is(false)
    end)

    it('refuse an answer faster than a person, for another game, or a second one', function()
        play('memory')
        expect(answer(puzzle.order, 100)):is(false)
        play('safe')
        p:emit('{{name}}:gameDone', id - 1, puzzle.numbers)
        sim:advance(200)
        expect(results()):count(1)
        play('safe')
        expect(results()):equals({ false, false })
    end)

    it('are lost without an answer and when the player leaves', function()
        play('wires')
        sim:advance(40000)
        expect(results()):equals({ false })
        expect((p:nuiFocus())):is(false)
        play('wires')
        p:drop()
        sim:advance(300)
        expect(results()):equals({ false, false })
    end)
end)
