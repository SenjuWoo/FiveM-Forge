-- Natives that work without players: resources, convars, commands, rights, storage, files, hashes.
local me = GetCurrentResourceName()
local function each(prefix, rows)
    for _, row in ipairs(rows) do case(prefix .. ': ' .. row, function() return try(load(('local me = ... local out = table.pack(%s) return table.unpack(out, 1, out.n)'):format(row), '=row', 't'), me) end) end
end

each('resource', {
    'IsDuplicityVersion(), GetCurrentResourceName() == me, GetInvokingResource()', 'GetResourceState(me), GetResourceState("no-such-resource"), GetResourceState("")', 'GetNumResourceMetadata(me, "parity_single"), GetResourceMetadata(me, "parity_single", 0), GetResourceMetadata(me, "parity_single", 1), GetResourceMetadata(me, "nothing", 0)',
    'GetNumResourceMetadata(me, "nothing"), GetNumResourceMetadata("no-such-resource", "x"), GetResourceMetadata("no-such-resource", "x", 0)', 'GetNumResourceMetadata(me, "parity_list"), GetNumResourceMetadata(me, "parity_lists")', 'GetResourceMetadata(me, "parity_list", 0), GetResourceMetadata(me, "parity_list", 2), GetResourceMetadata(me, "parity_list", 3), GetResourceMetadata(me, "parity_list", -1)',
    'GetResourceMetadata(me, "parity_number", 0), GetResourceMetadata(me, "parity_float", 0)', 'GetResourceMetadata(me, "parity_extra", 0), json.decode(GetResourceMetadata(me, "parity_extra_extra", 0))', 'GetResourceMetadata(me, "server_script", 0), GetResourceMetadata(me, "fx_version", 0), GetResourceMetadata(me, "game", 0)',
    'GetResourceMetadata(me, "parity_single")', 'type(GetResourcePath(me)), GetResourcePath("no-such-resource")', 'math.type(GetNumResources()), type(GetResourceByFindIndex(0)), GetResourceByFindIndex(5000), GetResourceByFindIndex(-1)', 'StartResource("no-such-resource"), StopResource("no-such-resource")', 'math.type(GetInstanceId()), GetGameName()',
    'GetPlayers(), GetNumPlayerIndices(), GetPlayerFromIndex(0), GetPlayerName(1), GetPlayerIdentifiers(1), GetPlayerPed(1)', 'GetPlayerName("x"), GetPlayerName(nil)', 'GetPlayerEndpoint(1), GetPlayerPing(1), GetPlayerIdentifierByType(1, "license")', 'DoesEntityExist(5), DoesEntityExist(0)', 'GetNumPlayerIdentifiers(1), DoesPlayerExist(1)',
})

each('file', {
    'LoadResourceFile(me, "nothing.txt")', 'type(LoadResourceFile(me, "fxmanifest.lua")), #LoadResourceFile(me, "cases/toplevel_1.lua") > 20', 'LoadResourceFile("no-such-resource", "x")', 'LoadResourceFile(me, "")', 'SaveResourceFile(me, "made.txt", "a\\0b\\n", -1), LoadResourceFile(me, "made.txt")',
    'SaveResourceFile(me, "cut.txt", "abcdef", 3), LoadResourceFile(me, "cut.txt")', 'SaveResourceFile(me, "zero.txt", "abcdef", 0), LoadResourceFile(me, "zero.txt")', 'SaveResourceFile(me, "long.txt", "abc", 50) and #LoadResourceFile(me, "long.txt")', 'SaveResourceFile(me, "no/such/folder/x.txt", "x", -1), LoadResourceFile(me, "no/such/folder/x.txt")',
    'SaveResourceFile("no-such-resource", "x.txt", "x", -1)', 'SaveResourceFile(me, "empty.txt", "", -1), LoadResourceFile(me, "empty.txt")', 'SaveResourceFile(me, "table.txt", {}, -1)', 'SaveResourceFile(me, "number.txt", 5, -1), LoadResourceFile(me, "number.txt")', 'SaveResourceFile(me, "nil.txt", nil, -1), LoadResourceFile(me, "nil.txt")',
    'io.open("no/such/file.txt", "r")', 'io.open("no/such/file.txt", "q")', 'io.type(5), io.type(io.stdout)', 'io.lines("no/such/file.txt")', 'io.lines("no/such/file.txt")()', 'os.execute("echo x")', 'io.popen("dir")', 'os.createdir("no/such/folder/x")', 'io.readdir("no/such/folder")', 'type(io.tmpfile)', 'SaveResourceFile(me, "binary.txt", "a\\0b", 3), LoadResourceFile(me, "binary.txt")', 'os.remove("no/such/file.txt")', 'os.rename("no/such/a", "no/such/b")', 'os.getenv("PATH")', 'os.execute()', 'io.popen("echo x")', 'os.exit and type(os.exit)', 'type(os.tmpname)',
    'require("json")', 'require("os") == os', 'dofile, loadfile, package, loadstring, module, setfenv, getfenv', 'require("glm") ~= nil, type(glm)', 'require("no.such.module")', 'require("harness")', 'require("@monitor/harness")', 'require(nil)', 'type(require), type(collectgarbage), type(debug.sethook), type(debug.getregistry), type(string.dump)', 'math.type(collectgarbage("count")), collectgarbage()', 'collectgarbage("nothing")',
})

case('file: written and read with io', function()
    local base = GetResourcePath(me)
    local f, err = io.open(base .. '/by_io.txt', 'w')
    if not f then return 'refused', type(err) end
    f:write('line 1\nline 2\n', 5, ' ', 1.5)
    f:close()
    local r = io.open(base .. '/by_io.txt', 'r')
    local first, rest = r:read('l', 'a')
    r:close()
    return first, rest, LoadResourceFile(me, 'by_io.txt'), io.type(r), try(function() r:read() end)
end)

each('convar', {
    'SetConvar("parity:q", "true"), GetConvarFloat("parity:q", 2.5)', 'SetConvar("parity:r", ""), GetConvarFloat("parity:r", 2.5)', 'GetConvarFloat("parity:none")', 'GetConvarBool("parity:none")', 'SetConvar("parity:s", "99999999999"), GetConvarInt("parity:s", 5)',
    'SetConvar("parity:t", "1e3"), GetConvarInt("parity:t", 5), GetConvarFloat("parity:t", 5.0)', 'SetConvar("parity:u", "+5"), GetConvarInt("parity:u", 0)', 'SetConvar("parity:v", "TRUE"), GetConvarInt("parity:v", 5), GetConvarBool("parity:v", false)', 'SetConvar("parity:w", "a\\0b"), GetConvar("parity:w", "")',
    'GetConvar("parity:none", "default"), GetConvarInt("parity:none", 5), GetConvarFloat("parity:none", 1.5), GetConvarBool("parity:none", true), GetConvarBool("parity:none", false)', 'GetConvar("parity:none")', 'GetConvar("parity:none", nil)', 'GetConvar("parity:none", 5)', 'GetConvarInt("parity:none")',
    'SetConvar("parity:a", "text"), GetConvar("parity:a", ""), GetConvarInt("parity:a", 5), GetConvarFloat("parity:a", 1.5), GetConvarBool("parity:a", true)', 'SetConvar("parity:b", 12), GetConvar("parity:b", ""), GetConvarInt("parity:b", 0), GetConvarFloat("parity:b", 0.0), GetConvarBool("parity:b", false)',
    'SetConvar("parity:c", "true"), GetConvarInt("parity:c", 0), GetConvarBool("parity:c", false), GetConvarFloat("parity:c", 0.0)', 'SetConvar("parity:d", "false"), GetConvarInt("parity:d", 5), GetConvarBool("parity:d", true)', 'SetConvar("parity:e", "1.9"), GetConvarInt("parity:e", 0), GetConvarFloat("parity:e", 0.0), GetConvarBool("parity:e", false)',
    'SetConvar("parity:f", "0"), GetConvarBool("parity:f", true), GetConvarInt("parity:f", 5)', 'SetConvar("parity:g", "0x10"), GetConvarInt("parity:g", 5)', 'SetConvar("parity:h", ""), GetConvar("parity:h", "default"), GetConvarInt("parity:h", 5), GetConvarBool("parity:h", true)', 'SetConvar("parity:i", "12abc"), GetConvarInt("parity:i", 5)', 'SetConvar("parity:j", " 7 "), GetConvar("parity:j", ""), GetConvarInt("parity:j", 5)',
    'SetConvar("Parity:Case", "x"), GetConvar("parity:case", "default")', 'SetConvar("parity:k", true), GetConvar("parity:k", "")', 'SetConvar("parity:l", "yes"), GetConvarBool("parity:l", false)', 'SetConvar("parity:m", "-3"), GetConvarInt("parity:m", 0), GetConvarBool("parity:m", false)', 'SetConvarReplicated("parity:n", "r"), GetConvar("parity:n", "")', 'SetConvarServerInfo("parity:o", "s"), GetConvar("parity:o", "")',
    'type(GetConvar("version", "")), GetConvar("version", ""):match("^FXServer") ~= nil', 'SetConvar("parity:p", "a \\"quoted\\" text; with ^1colours"), GetConvar("parity:p", "")',
})

case('convar: a listener', function()
    local seen = {}
    AddConvarChangeListener('parity:l*', function(...) seen[#seen + 1] = shown(...) end)
    SetConvar('parity:listened', '1')
    SetConvar('parity:listened', '1')
    SetConvar('parity:listened', '2')
    SetConvar('parity:other', '2')
    Wait(100)
    return seen
end)
case('convar: set by the console', function()
    ExecuteCommand('set parity:console "two words"')
    ExecuteCommand('set parity:bare one two')
    ExecuteCommand('setr parity:setr 5')
    Wait(50)
    return GetConvar('parity:console', ''), GetConvar('parity:bare', ''), GetConvar('parity:setr', '')
end)

local function command(line, name)
    local got = 'not called'
    RegisterCommand(name or line:match('^[^%s]+'), function(...) got = shown(...) end, false)
    ExecuteCommand(line)
    Wait(50)
    return got
end
for _, line in ipairs({ 'parity_a', 'parity_b one two', 'parity_c "two words" x', 'parity_d   many    spaces ', 'parity_e "open quote x', "parity_f 'single quotes' x", 'parity_g a\\"b', 'parity_h grüße 5 1.5', 'parity_i ""', 'parity_j a;b', 'parity_k a=b --flag', 'parity_l //x', 'parity_m # x', 'parity_n a//b', 'parity_o "//x" y', 'parity_p a #b', 'parity_q a#b', 'parity_r a\\\\b', 'parity_s "a\\"b" c', 'parity_t a\tb', 'parity_u a"b c"d', 'parity_v x // y', 'parity_w "a b', 'parity_x ^1red', 'parity_y "a\\\\b"', 'parity_z "" x' }) do
    case('command: ' .. line, function() return command(line) end)
end
case('command: names ignore case', function() return command('PARITY_CASE x', 'parity_case'), command('parity_upper x', 'PARITY_UPPER') end)
case('command: with a slash', function() return command('/parity_slash x', 'parity_slash') end)
case('command: registered twice', function()
    local seen = {}
    RegisterCommand('parity_twice', function() seen[#seen + 1] = 'first' end, false)
    RegisterCommand('parity_twice', function() seen[#seen + 1] = 'second' end, false)
    ExecuteCommand('parity_twice')
    Wait(50)
    return seen
end)
case('command: runs at once or later', function()
    local order = 'before'
    RegisterCommand('parity_when', function() order = order .. ' command' end, false)
    ExecuteCommand('parity_when')
    order = order .. ' after'
    Wait(100)
    return order
end)
case('command: that waits', function()
    local order = {}
    RegisterCommand('parity_waits', function() order[1] = 'in' Wait(50) order[2] = 'later' end, false)
    ExecuteCommand('parity_waits')
    Wait(300)
    return order
end)
case('command: unknown', function() return try(ExecuteCommand, 'parity_not_there x') end)
case('command: in the list', function()
    RegisterCommand('Parity_Listed', function() end, true)
    for _, c in ipairs(GetRegisteredCommands()) do if c.name:lower() == 'parity_listed' then return c.name, c.resource == me, math.type(c.arity) end end
end)
case('command: wrong arguments', function() return try(RegisterCommand, 'parity_wrong'), try(RegisterCommand, nil, function() end), try(RegisterCommand, 'parity_wrong', 'x', false), try(ExecuteCommand, nil) end)
case('command: a restricted one from the console', function()
    local got = 'not called'
    RegisterCommand('parity_restricted', function(source) got = shown(source) end, true)
    ExecuteCommand('parity_restricted')
    Wait(50)
    return got
end)

case('rights: given and taken', function()
    local function ask() return IsPrincipalAceAllowed('group.parity', 'parity.open'), IsPrincipalAceAllowed('group.parity', 'parity.open.door'), IsPrincipalAceAllowed('group.parity', 'parity') end
    local rows = { shown(ask()) }
    for _, line in ipairs({ 'add_ace group.parity parity.open allow', 'add_ace group.parity parity.open.door deny', 'remove_ace group.parity parity.open.door deny', 'remove_ace group.parity parity.open allow' }) do
        ExecuteCommand(line)
        rows[#rows + 1] = shown(ask())
    end
    return rows
end)
case('rights: through groups', function()
    ExecuteCommand('add_ace group.parent parity.inherit allow')
    ExecuteCommand('add_principal group.child group.parent')
    ExecuteCommand('add_principal group.grandchild group.child')
    local before = IsPrincipalAceAllowed('group.grandchild', 'parity.inherit')
    ExecuteCommand('remove_principal group.child group.parent')
    return before, IsPrincipalAceAllowed('group.grandchild', 'parity.inherit'), IsPrincipalAceAllowed('group.parent', 'parity.inherit')
end)
case('rights: for everybody', function()
    ExecuteCommand('add_ace builtin.everyone parity.all allow')
    return IsPrincipalAceAllowed('group.whoever', 'parity.all'), IsPlayerAceAllowed(1, 'parity.all'), IsPlayerAceAllowed(0, 'parity.all'), IsAceAllowed('parity.all'), IsAceAllowed('parity.nothing')
end)
case('rights: all of something', function()
    ExecuteCommand('add_ace group.star command allow')
    return IsPrincipalAceAllowed('group.star', 'command.kick'), IsPrincipalAceAllowed('group.star', 'command'), IsPrincipalAceAllowed('group.star', 'commander'), IsPrincipalAceAllowed('group.star', '')
end)
case('rights: small and large letters', function()
    ExecuteCommand('add_ace group.Case Parity.Case allow')
    return IsPrincipalAceAllowed('group.case', 'parity.case'), IsPrincipalAceAllowed('group.Case', 'Parity.Case')
end)

each('storage', {
    'GetResourceKvpString("parity:none"), GetResourceKvpInt("parity:none"), GetResourceKvpFloat("parity:none")', 'SetResourceKvp("parity:text", "a\\0b"), GetResourceKvpString("parity:text")', 'SetResourceKvpInt("parity:int", 12), GetResourceKvpInt("parity:int")', 'SetResourceKvpFloat("parity:float", 1.5), GetResourceKvpFloat("parity:float")',
    'SetResourceKvp("parity:empty", ""), GetResourceKvpString("parity:empty")', 'SetResourceKvp("parity:number", 5), GetResourceKvpString("parity:number")', 'SetResourceKvp("parity:nil", nil), GetResourceKvpString("parity:nil")', 'SetResourceKvp("parity:gone", "x"), DeleteResourceKvp("parity:gone"), GetResourceKvpString("parity:gone")',
    'SetResourceKvpInt("parity:cross", 5), GetResourceKvpString("parity:cross")', 'SetResourceKvpInt("parity:big", 3000000000), GetResourceKvpInt("parity:big")', 'SetResourceKvpInt("parity:cut", 1.9), GetResourceKvpInt("parity:cut")', 'SetResourceKvpInt("parity:whole", 5.0), GetResourceKvpInt("parity:whole")',
    'SetResourceKvpFloat("parity:from_int", 5), GetResourceKvpFloat("parity:from_int")', 'SetResourceKvp("parity:t1", "5"), GetResourceKvpInt("parity:t1")', 'SetResourceKvp("parity:t2", "5"), GetResourceKvpFloat("parity:t2")', 'SetResourceKvpInt("parity:t3", 5), GetResourceKvpFloat("parity:t3")', 'SetResourceKvpFloat("parity:t4", 5.0), GetResourceKvpInt("parity:t4")', 'SetResourceKvpInt("parity:t5", nil), GetResourceKvpInt("parity:t5")',
    'SetResourceKvpInt("parity:t6", "7"), GetResourceKvpInt("parity:t6")', 'SetResourceKvpInt("parity:t7", true), GetResourceKvpInt("parity:t7")',
})
case('storage: found by the start of the key', function()
    for _, k in ipairs({ 'b', 'a', 'c' }) do SetResourceKvp('parityfind:' .. k, k) end
    local h, rows = StartFindKvp('parityfind:'), {}
    while true do
        local k = FindKvp(h)
        if not k then break end
        rows[#rows + 1] = k
    end
    EndFindKvp(h)
    return math.type(h), rows
end)

case('password: hash and check', function()
    local h = GetPasswordHash('secret')
    return type(h), h == GetPasswordHash('secret'), VerifyPasswordHash('secret', h), VerifyPasswordHash('wrong', h)
end)
case('native: results of a yes or no question', function() return type(IsDuplicityVersion()), type(IsPrincipalAceAllowed('group.nobody', 'x')), type(StopResource('no-such-resource')) end)
case('native: called by hash', function() return Citizen.InvokeNative(`GET_CONVAR_INT` & 0xFFFFFFFF, 'parity:none', 7, Citizen.ResultAsInteger()), type(Citizen.InvokeNative) end)
case('native: wrong arguments', function() return try(GetResourceState, nil), try(GetResourceState, {}), try(GetResourceState, function() end), try(GetNumResourceMetadata, nil, nil), try(GetResourceMetadata, me, nil, 0), try(GetPlayerName), try(IsPrincipalAceAllowed, nil, nil), try(DeleteResourceKvp, nil), try(GetResourceKvpString, nil) end)
case('native: a float where a whole number belongs', function() return type(GetResourceByFindIndex(0)), type(GetResourceByFindIndex(0.0)), GetResourceMetadata(me, 'parity_list', 1), GetResourceMetadata(me, 'parity_list', 1.0) end)
case('native: a number as text', function() return GetResourceMetadata(me, 'parity_list', '1') end)
case('native: a client one on the server', function() return type(PlayerPedId), try(function() return PlayerPedId() end) end)
case('native: names are looked up once', function() return rawget(_G, 'GetPlayerLastMsg') == nil, type(GetPlayerLastMsg), rawget(_G, 'GetPlayerLastMsg') ~= nil end)
