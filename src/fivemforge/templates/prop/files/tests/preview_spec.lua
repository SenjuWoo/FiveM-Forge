local sim, player

before_each(function()
    sim = Sim.new()
    player = sim:join('Ann')
    sim:advance(1000)
end)

local function toggle()
    player:command('{{ident}}')
    sim:advance(500)
end

---@return integer props that were made and not deleted
local function left(made, deleted) return #made - #deleted end

it('puts the prop in front of the admin and takes it away again', function()
    local made, deleted = sim:watch('CreateObjectNoOffset'), sim:watch('DeleteEntity')
    player:allow('command.{{ident}}')
    toggle()
    expect(left(made, deleted)):is(1)
    toggle()
    expect(left(made, deleted)):is(0)
end)

it('does nothing for a player without the right', function()
    local made = sim:watch('CreateObjectNoOffset')
    toggle()
    expect(#made):is(0)
end)

it('leaves nothing behind when it stops', function()
    local made, deleted = sim:watch('CreateObjectNoOffset'), sim:watch('DeleteEntity')
    player:allow('command.{{ident}}')
    toggle()
    sim:stop('{{name}}')
    expect(left(made, deleted)):is(0)
    expect(#sim:errors()):is(0)
end)
