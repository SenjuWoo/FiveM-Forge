-- Helpers for the specs of all modules in this resource: the same words on every framework and without one.
RESOURCE = '{{name}}'
Town = {}

---Sim.new with the settings of modules replaced: config = { fishing = 'Config.Fishing.seconds = 1' } runs after modules/fishing/config.lua,
---config = { fishing_server = '...' } after modules/fishing/config_server.lua.
---@param options table?
function Town.new(options)
    options = options or {}
    options.files = options.files or {}
    for key, lua in pairs(options.config or {}) do
        local module, server = key:match('^(.-)(_server)$')
        local path = ('%s/modules/%s/config%s.lua'):format(RESOURCE, module or key, server or '')
        options.files[path] = function(text) return text .. '\n' .. lua .. '\n' end
    end
    options.config = nil
    options.jobs = options.jobs or { police = { 'Recruit', 'Officer', 'Sergeant', 'Chief' } } -- ox_core brings no job at all
    return Sim.new(options)
end

---Runs code with the framework layer of this resource on the server.
---@param p table
---@param code string
local function layer(p, code, ...) return p.sim:eval(RESOURCE, code, p.id, ...) end

---Joins with a character: { cash, bank, items = { water = 2 }, job, grade }. Grade 1 is the lowest one on every framework here.
---@param sim table
---@param name string
---@param opts table?
function Town.person(sim, name, opts)
    opts = opts or {}
    local p = sim:join(name)
    if sim:framework() then
        local grade = opts.job and (opts.grade or 1) or nil
        if grade and sim:framework() ~= 'ox' and sim:framework() ~= 'own' then grade = grade - 1 end -- those two count from 1
        return p:login({ first = name, last = 'Town', cash = opts.cash or 0, bank = opts.bank or 0, items = opts.items, job = opts.job, grade = grade, duty = opts.job and true or nil })
    end

    sim:advance(200)
    if not sim:eval(RESOURCE, 'return Framework ~= nil') then return p end -- modules that never touch money, items or jobs
    for _, account in ipairs({ 'cash', 'bank' }) do
        layer(p, 'local src, a, n = ... Framework.removeMoney(src, a, Framework.getMoney(src, a), "") Framework.addMoney(src, a, n, "")', account, opts[account] or 0)
    end
    for item, count in pairs(opts.items or {}) do layer(p, 'Framework.addItem(...)', item, count) end
    if opts.job then sim:console('setjob', p.id, opts.job, opts.grade or 1) end
    return p
end

---@param p table
---@param account 'cash'|'bank'
function Town.money(p, account) return layer(p, 'return Framework.getMoney(...)', account) end

---@param p table
---@param item string
function Town.has(p, item) return layer(p, 'return Framework.itemCount(...)', item) end

---The name other players read: of the character, or the number of the player when there are no characters.
---@param p table
function Town.name(p) return layer(p, "local src = ... return Framework.charName(src) or ('ID %d'):format(src)") end

---Uses an item from the inventory; without a framework with the command /use.
---@param p table
---@param item string
function Town.use(p, item)
    if p.sim:framework() then return p:use(item) end
    p:command('use', item)
end

---Uses the place a player stands at: with ox_target the option of that name, without it the key E.
---@param p table
---@param label string
function Town.act(p, label)
    if p.sim.world.server.byName.ox_target then p:target(label) else p:key('E') end
    p.sim:advance(300)
end

---Text of the newest notification of ox_lib.
---@param p table
function Town.notice(p)
    local list = p:notices()
    return list[#list] and list[#list].text or ''
end
