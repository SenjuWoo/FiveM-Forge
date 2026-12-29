describe('daily tasks', function()
    local sim, p

    before_each(function()
        sim = Town.new({ config = { daily_server = [[
            Activity = Activity or nil
            Config.Daily.day, Config.Daily.week = 2, 1
            Config.Daily.tasks = {
                day = { { activity = 'any', amount = 3, label = 'Any %d', reward = { cash = 100 } }, { activity = 'playing', amount = 1, label = 'Play %d', reward = { cash = 50 } }, { activity = 'nobody', amount = 1, label = 'Never', reward = { cash = 1 } } },
                week = { { activity = 'any', amount = 5, label = 'Week %d', reward = { bank = 1000 } } },
            }
            Config.Daily.streak = { [1] = { cash = 7 } }
        ]] } })
        p = Town.person(sim, 'Ann')
        sim:advance(300)
    end)

    local function done(kind, amount) sim:eval(RESOURCE, 'Activity.done(...)', p.id, kind, amount) end
    local function look()
        p:command('daily')
        sim:advance(300)
        return Screen.menu(p)
    end

    it('count what was done, and pay once', function()
        local menu = look()
        expect(menu.rows):count(2)
        for _, row in ipairs(menu.rows) do expect(row.title).never:has('Never') end
        done('testing', 2)
        look()
        Screen.pick(p, 'day1')
        expect(Town.money(p, 'cash')):is(0)
        done('testing', 5)
        look()
        Screen.pick(p, 'day1')
        Screen.pick(p, 'day1')
        expect(Town.money(p, 'cash')):is(100)
    end)

    it('give a bonus when the whole day is done, and forget nothing at a restart', function()
        done('testing', 3)
        done('playing', 1)
        sim:restart(RESOURCE)
        sim:advance(1000)
        look()
        Screen.pick(p, 'day1')
        Screen.pick(p, 'day2')
        expect(Town.money(p, 'cash')):is(157)
        expect(Screen.menu(p).text):has('1')
    end)

    it('count for the week too', function()
        done('testing', 5)
        look()
        Screen.pick(p, 'week')
        Screen.pick(p, 'week1')
        expect(Town.money(p, 'bank')):is(1000)
    end)

    it('are new the next day, and a missed day ends the row', function()
        done('testing', 3)
        done('playing', 1)
        look()
        Screen.pick(p, 'day1')
        Screen.pick(p, 'day2')
        sim:eval(RESOURCE, 'local real, days = os.time, 1 function os.time(t) return t and real(t) or real() + days * 86400 end')
        local menu = look()
        expect(menu.text):has('1')
        expect(menu.rows[1].bar):is(0)
        sim:eval(RESOURCE, 'local real = os.time function os.time(t) return t and real(t) or real() + 86400 end')
        expect(look().text):is(nil)
    end)
end)
