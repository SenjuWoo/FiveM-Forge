describe('audit log', function()
    local sim, seller, buyer

    before_each(function()
        sim = Sim.new()
        seller = sim:join({ name = '^1Sell\ner', identifiers = { 'license:a', 'license2:aa' } })
        buyer = sim:join({ name = 'Buyer', identifiers = { 'license:b' } })
        sim:advance(500)
    end)

    local function add(...) sim:eval('{{name}}', 'Audit.add(...)', ...) end
    local function rows(where) return sim:sql('SELECT * FROM {{ident}}_audit ' .. (where or 'ORDER BY id')) end

    it('writes many events of one moment with one query', function()
        sim:eval('{{name}}', [[
            local seller, buyer = ...
            for i = 1, 60 do Audit.add(seller, 'sale', { amount = i, target = buyer, data = { plate = 'ABC' } }) end
        ]], seller.id, buyer.id)
        sim:advance(3000)
        expect(rows()):count(60)
        expect(sim:queries('INSERT INTO {{ident}}_audit')):count(1)
        expect(rows()[60]):has({ action = 'sale', who = 'license2:aa', who_name = 'Sell er', target = 'license:b', amount = 60, data = '{"plate":"ABC"}' })
    end)

    it('takes the server, people who are offline and a player who just left', function()
        local id = buyer.id
        buyer:drop()
        add(0, 'restart')
        add('char:42', 'refund', { amount = 99.7 })
        add(id, 'late')
        sim:advance(3000)
        expect(rows()[1].who):is('server')
        expect(rows()[2]):has({ who = 'char:42', amount = 99 })
        expect(rows()[3].who_name):is('gone')
    end)

    it('keeps everything while the database is away', function()
        sim:database(false)
        add(seller.id, 'sale', { amount = 1 })
        sim:advance(5000)
        add(seller.id, 'sale', { amount = 2 })
        sim:database(true)
        sim:advance(15000)
        sim:errors('')
        expect(rows()):count(2)
        expect(rows()[1].amount):is(1)
    end)

    it('prints a row the table refuses and goes on with the others', function()
        sim:sql('ALTER TABLE {{ident}}_audit MODIFY amount TINYINT NOT NULL')
        add(seller.id, 'odd', { amount = 1000 })
        sim:advance(3000)
        sim:errors('')
        expect(sim:log('a value does not fit')):count(1)
        add(seller.id, 'fine')
        sim:advance(3000)
        expect(rows()):count(1)
    end)

    it('saves what is left when the resource stops', function()
        add(seller.id, 'last')
        sim:stop('{{name}}')
        sim:advance(500)
        expect(rows("WHERE action = 'last'")):count(1)
    end)

    it('deletes rows that are too old', function()
        for _, days in ipairs({ 91, 89 }) do
            sim:sql([[
                INSERT INTO {{ident}}_audit (happened_at, action, who, who_name, target, amount, data)
                VALUES (NOW() - INTERVAL ? DAY, 'sale', 'x', '', '', ?, '{}')
            ]], { days, days })
        end
        sim:restart('{{name}}')
        sim:advance(1000)
        expect(rows()):count(1)
        expect(rows()[1].amount):is(89)
    end)

    it('shows staff what a player did, and nobody else', function()
        add(seller.id, 'sale', { amount = 5, target = buyer.id })
        sim:advance(3000)
        buyer:command('{{ident}}_audit sale')
        sim:advance(500)
        expect(sim:warnings('may not use')):count(1)
        expect(buyer:received('chat:addMessage')):count(0)

        seller:allow('command.{{ident}}_audit')
        seller:command(('{{ident}}_audit %d'):format(buyer.id))
        sim:advance(500)
        expect(seller:last('chat:addMessage').args[2]):has('sale | Sell er license2:aa | license:b | 5 | ')
        sim:console("{{ident}}_audit x' OR '1'='1")
        sim:advance(500)
        expect(sim:log('Nothing about')):count(1)
    end)
end)
