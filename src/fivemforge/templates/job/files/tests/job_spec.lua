local JOB = 'forgecompany' -- added below, so the test does not depend on the jobs of a framework
local sim, boss, worker, customer, low

---@param p table
---@param point string
local function standAt(p, point) p:setCoords(sim:eval('{{name}}', 'Config[...]', point)) end

local function balance() return sim:export('{{name}}', 'getBalance') end

before_each(function()
    sim = Sim.new({
        jobs = { [JOB] = { 'Apprentice', 'Worker', 'Foreman', 'Boss' } },
        files = { ['{{name}}/config/shared.lua'] = function(text) return text .. ("\nConfig.Job = '%s'"):format(JOB) end },
    })
    low = (sim:framework() == 'ox' or sim:framework() == 'own') and 1 or 0 -- where the grades start
    boss = sim:join('Boss'):login({ first = 'Bea', last = 'Boss', job = JOB, grade = low + 3, bank = 5000 })
    worker = sim:join('Worker'):login({ first = 'Will', last = 'Worker', job = JOB, grade = low + 1, bank = 0 })
    customer = sim:join('Customer'):login({ first = 'Cora', last = 'Customer', bank = 1000 })
    for _, p in ipairs({ boss, worker, customer }) do standAt(p, 'BossPoint') end
    sim:advance(1000)
end)

---The customer clicks on the dialog while the callback of somebody else waits for it.
---@param p table who answers
---@param yes boolean
local function answerNext(p, yes)
    sim:after(300, function() p:confirm(yes) end)
end

it('switches duty at the duty point only, and for employees only', function()
    worker:emit('{{name}}:duty')
    expect(worker:job().duty):is(true)
    standAt(worker, 'DutyPoint')
    worker:emit('{{name}}:duty')
    sim:advance(500)
    expect(worker:job().duty):is(false)
    expect(worker:last('{{name}}:job')):equals({ duty = false, boss = false })

    standAt(customer, 'DutyPoint')
    customer:emit('{{name}}:duty')
    expect(customer:job()).never:has({ name = JOB })
end)

it('splits a paid invoice between the employee and the company', function()
    answerNext(customer, true)
    expect(worker:callback('{{name}}:invoice', customer.id, 500, 'New tyres')):is('invoice_paid')
    expect(customer:money('bank')):is(500)
    expect(worker:money('bank')):is(100)
    expect(balance()):is(400)
end)

it('gives the money back when the company account cannot be written', function()
    sim:eval('{{name}}', 'function Account.add() error("database is away") end')
    answerNext(customer, true)
    expect(worker:callback('{{name}}:invoice', customer.id, 500, 'New tyres')):is('refused')
    expect(customer:money('bank')):is(1000)
    expect(worker:money('bank')):is(0)
end)

it('takes nothing without consent, without money or from far away', function()
    answerNext(customer, false)
    expect(worker:callback('{{name}}:invoice', customer.id, 500, 'New tyres')):is('declined')

    sim:advance(10000)
    answerNext(customer, true)
    expect(worker:callback('{{name}}:invoice', customer.id, 5000, 'New engine')):is('customer_no_money')

    sim:advance(10000)
    customer:setCoords(0.0, 0.0, 70.0)
    expect(worker:callback('{{name}}:invoice', customer.id, 500, 'New tyres')):is('nobody_near')
    expect(customer:money('bank')):is(1000)
    expect(balance()):is(0)
end)

it('refuses invoices that make no sense', function()
    for _, call in ipairs({
        { customer.id, -5, 'x' }, { customer.id, 0 / 0, 'x' }, { customer.id, 1.5, 'x' }, { customer.id, 1e9, 'x' }, { customer.id, '5', 'x' },
        { customer.id, 5, '' }, { customer.id, 5, ('x'):rep(101) }, { customer.id, 5 }, { worker.id, 5, 'x' }, { 'x', 5, 'x' }, {},
    }) do
        expect(worker:callback('{{name}}:invoice', table.unpack(call, 1, 3))):is('refused')
        sim:advance(6000)
    end
    expect(customer:callback('{{name}}:invoice', worker.id, 5, 'x')):is('refused')
end)

it('moves money between the boss and the company', function()
    expect(boss:callback('{{name}}:transfer', 'deposit', 2000)):is('transferred')
    expect(boss:money('bank')):is(3000)
    expect(boss:callback('{{name}}:transfer', 'withdraw', 2001)):is('account_empty')
    sim:advance(3000)
    boss:flood(3, '{{name}}:transfer', 'withdraw', 1500)
    expect(boss:money('bank')):is(4500)
    expect(balance()):is(500)
end)

it('keeps the boss menu to the boss at the desk', function()
    expect(worker:callback('{{name}}:boss')):falsy()
    expect(worker:callback('{{name}}:transfer', 'withdraw', 1)):is('refused')
    expect(worker:callback('{{name}}:fire', boss:character())):is('refused')
    standAt(boss, 'DutyPoint')
    expect(boss:callback('{{name}}:boss')):falsy()
end)

it('hires, promotes and fires', function()
    answerNext(customer, true)
    expect(boss:callback('{{name}}:hire', customer.id)):is('hired')
    expect(customer:job()):has({ name = JOB, grade = low })

    local id = tostring(customer:character())
    expect(boss:callback('{{name}}:setGrade', id, low + 2)):is('grade_set')
    expect(customer:job().grade):is(low + 2)
    sim:advance(3000)
    expect(boss:callback('{{name}}:setGrade', id, low + 3)):is('refused')
    expect(boss:callback('{{name}}:setGrade', id, 99)):is('refused')

    sim:advance(3000)
    expect(boss:callback('{{name}}:fire', id)):is('fired')
    expect(customer:job()).never:has({ name = JOB })
end)

it('manages people who are not in the city', function()
    local id = tostring(worker:character())
    worker:drop('Exiting')
    sim:advance(2000)
    local menu = boss:callback('{{name}}:boss')
    expect(menu.staff):count(2)
    expect(menu.staff):has({ id = id, name = 'Will Worker', below = true })
    expect(boss:callback('{{name}}:fire', id)):is('fired')
    expect(boss:callback('{{name}}:boss').staff):count(1)
end)

it('shows the boss menu to the boss', function()
    if sim.world.server.byName.ox_target then boss:target('Manage the company') else boss:key('E') end
    sim:advance(1000)
    expect(boss:menu().options[1].title):is('Account: $0')
    boss:choose('Pay in')
    boss:answer({ 100 })
    sim:advance(500)
    expect(balance()):is(100)
    expect(boss:notices()[1].type):is('success')
end)
