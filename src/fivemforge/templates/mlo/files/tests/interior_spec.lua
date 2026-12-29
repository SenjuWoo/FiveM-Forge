local COMMAND <const> = '{{ident}}'
local sim, player, doorStates, activated, deactivated

before_each(function()
    sim = Sim.new()
    sim:mock('GetInteriorAtCoords', 1234)
    sim:mock('IsInteriorReady', true)
    doorStates = sim:watch('DoorSystemSetDoorState')
    activated = sim:watch('ActivateInteriorEntitySet')
    deactivated = sim:watch('DeactivateInteriorEntitySet')
    player = sim:join('Ann'):login()
    sim:advance(1500)
end)

local function leaves() return sim:eval('{{name}}', [[
    local n = 0
    for _, door in ipairs(Interior.doors) do n = n + #door.leaves end
    return n
]]) end

it('starts every door and entity set as the interior describes it', function()
    local doors, sets = sim:eval('{{name}}', 'return Interior.doors, Interior.sets')
    for i, door in ipairs(doors) do expect(sim:global(COMMAND .. ':doors')[i]):is(door.locked) end
    for i, set in ipairs(sets) do expect(sim:global(COMMAND .. ':sets')[i]):is(set.on) end
    expect(#doorStates):is(leaves())
    expect(#activated + #deactivated):is(#sets)
end)

-- An interior may have no door or no entity set: these tests follow what shared/interior.lua says.
local function has(list) return sim:eval('{{name}}', ('return #Interior.%s > 0'):format(list)) end
local function firstDoor() return sim:eval('{{name}}', 'return Interior.doors[1].locked') end

it('locks and unlocks a door for everybody through the export', function()
    if not has('doors') then return end
    sim:export('{{name}}', 'setDoorLocked', 1, false)
    sim:advance(200)
    local before = #doorStates
    expect(sim:export('{{name}}', 'setDoorLocked', 1, true)):is(true)
    sim:advance(200)
    expect(sim:export('{{name}}', 'isDoorLocked', 1)):is(true)
    expect(#doorStates):is(before + leaves())

    expect(sim:export('{{name}}', 'setDoorLocked', 99, true)):is(false)
    expect(sim:export('{{name}}', 'setDoorLocked', 1, 'yes')):is(false)
end)

it('gives the current state to somebody who joins later', function()
    if not has('sets') then return end
    local count = sim:eval('{{name}}', 'return #Interior.sets')
    for i = 1, count do
        sim:export('{{name}}', 'setEntitySet', sim:eval('{{name}}', ('return Interior.sets[%d].name'):format(i)), true)
    end
    sim:advance(200)
    local before = #activated
    sim:join('Bob'):login()
    sim:advance(1500)
    expect(#activated):is(before + count)
    expect(sim:export('{{name}}', 'setEntitySet', 'nothing', true)):is(false)
end)

it('lets nobody use the test command without the right', function()
    player:command(COMMAND .. ' in')
    expect(#player:received(COMMAND .. ':go')):is(0)
    if has('doors') then
        local locked = firstDoor()
        player:command(COMMAND .. (locked and ' door 1 unlock' or ' door 1 lock'))
        expect(sim:export('{{name}}', 'isDoorLocked', 1)):is(locked)
    end

    player:allow('command.' .. COMMAND)
    player:command(COMMAND .. ' in')
    expect(#player:received(COMMAND .. ':go')):is(1)
    if has('doors') then
        player:command(COMMAND .. ' door 1 lock')
        expect(sim:export('{{name}}', 'isDoorLocked', 1)):is(true)
        player:command(COMMAND .. ' door 1 unlock')
        expect(sim:export('{{name}}', 'isDoorLocked', 1)):is(false)
    end
end)

it('brings a player back when the floor of the interior never loads', function()
    sim:mock('IsInteriorReady', false)
    player:setCoords(10.0, 20.0, 30.0)
    player:allow('command.' .. COMMAND)
    player:command(COMMAND .. ' in')
    sim:advance(12000)
    expect(#(player:coords() - vector3(10.0, 20.0, 30.0))):below(3.0)
end)

it('lets players in and out only where the door is', function()
    if not sim:eval('{{name}}', 'return Interior.teleport == true') then return end
    local entrance, coords = sim:eval('{{name}}', 'return Interior.entrance, Interior.coords')
    player:setCoords(entrance.x + 50.0, entrance.y, entrance.z)
    player:emit(COMMAND .. ':use')
    expect(#player:received(COMMAND .. ':go')):is(0)

    player:setCoords(entrance.x, entrance.y, entrance.z)
    sim:advance(1000)
    player:press(38)
    sim:advance(1000)
    expect(#(player:coords() - coords)):below(3.0)
    player:press(38)
    sim:advance(1000)
    expect(#(player:coords() - vector3(entrance.x, entrance.y, entrance.z))):below(3.0)
end)

it('gives everybody the interior alone when it is private', function()
    if not sim:eval('{{name}}', 'return Interior.private == true') then return end
    local entrance = sim:eval('{{name}}', 'return Interior.entrance')
    local function bucket() return player:entity().bucket end
    local function enter()
        player:setCoords(entrance.x, entrance.y, entrance.z)
        sim:advance(1000)
        player:press(38)
        sim:advance(1000)
        expect(bucket()).never:is(0)
    end

    enter()
    player:press(38)
    sim:advance(1000)
    expect(bucket()):is(0)

    enter() -- a respawn at the hospital
    player:setCoords(entrance.x + 500.0, entrance.y, entrance.z)
    sim:advance(20000)
    expect(bucket()):is(0)

    enter()
    sim:stop('{{name}}')
    expect(bucket()):is(0)
end)

it('takes its doors out of the game when it stops', function()
    local removed = sim:watch('RemoveDoorFromSystem')
    local count = leaves()
    sim:stop('{{name}}')
    expect(#removed):is(count)
    expect(#sim:errors()):is(0)
end)
