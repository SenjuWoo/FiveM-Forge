local function hex(s) return (s:gsub('.', function(c) return ('%02x'):format(c:byte()) end)) end

local NAN, INF = 0 / 0, math.huge
local values = {
    ['nil'] = { nil }, ['true'] = { true }, ['false'] = { false }, zero = { 0 }, one = { 1 }, [127] = { 127 }, [128] = { 128 }, [255] = { 255 }, [256] = { 256 },
    [65535] = { 65535 }, [65536] = { 65536 }, ['2^32-1'] = { 4294967295 }, ['2^32'] = { 4294967296 }, maxinteger = { math.maxinteger }, mininteger = { math.mininteger },
    [-1] = { -1 }, [-32] = { -32 }, [-33] = { -33 }, [-128] = { -128 }, [-129] = { -129 }, [-32769] = { -32769 },
    ['1.0'] = { 1.0 }, ['1.5'] = { 1.5 }, ['0.1'] = { 0.1 }, ['1e300'] = { 1e300 }, ['-0.0'] = { -0.0 }, nan = { NAN }, inf = { INF }, ['-inf'] = { -INF },
    empty_text = { '' }, text = { 'a' }, text31 = { ('a'):rep(31) }, text32 = { ('a'):rep(32) }, binary = { '\0\1\255' }, utf8 = { 'grüße' },
    empty = { {} }, list = { { 1, 2 } }, map = { { a = 1 } }, gap = { { 1, nil, 3 } }, gaps = { { 1, nil, nil, nil, 5 } }, from2 = { { [2] = 2 } }, from0 = { { [0] = 0 } },
    text_key = { { ['1'] = 1 } }, nested = { { { {} } } }, list16 = { { 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16 } },
    float_key = { { [1.5] = 1 } }, whole_float_key = { { [1.0] = 1 } }, sparse = { { [100] = 1 } },
    vector2 = { vector2(1, 2) }, vector3 = { vector3(1, 2, 3) }, vector4 = { vector4(1, 2, 3, 4) }, quat = { quat(1, 0, 0, 0) },
}
for name, box in pairs(values) do
    case('msgpack: ' .. name, function()
        local blob = msgpack.pack(box[1])
        return hex(blob), msgpack.unpack(blob)
    end)
end

case('msgpack: a function', function() return hex(msgpack.pack(function() end)):sub(1, 2), type(msgpack.unpack(msgpack.pack(function() end))) end)
case('msgpack: a thread', function() return msgpack.pack(coroutine.create(function() end)) end)
case('msgpack: pack_args', function() return hex(msgpack.pack_args()), hex(msgpack.pack_args(nil)), hex(msgpack.pack_args(1, nil, 3)), hex(msgpack.pack_args(1, nil)) end)
case('msgpack: several at once', function() return hex(msgpack.pack(1, 2)), msgpack.unpack('\1\2') end)
for name, blob in pairs({ nothing = '', reserved = '\xc1', cut = '\x92\1', ext = '\xd4\x7f\1' }) do
    case('msgpack: broken input, ' .. name, function() return msgpack.unpack(blob) end)
end
case('msgpack: wrong argument', function() return try(msgpack.unpack, nil), try(msgpack.unpack, 5) end)

local function encode(name, value, options)
    case('json: ' .. name, function() return json.encode(value, options) end)
end
encode('null', nil)
encode('true', true)
encode('integer', 5)
encode('large integers', { math.maxinteger, math.mininteger, 2 ^ 53, 1 << 53 })
encode('floats', { 1.0, 0.1, 1.5, 1e20, 1e21, 1e-7, 1 / 3, 100.0, -0.0, 3.14159265358979, 0.1 + 0.2 })
encode('text', 'x')
encode('escapes', '"\\/\b\f\n\r\t\1\127')
encode('umlauts and emoji', 'grüße 😀')
encode('not utf-8', '\xff\xfe')
encode('zero byte', 'a\0b')
encode('html', '</script>&')
encode('empty', {})
encode('empty inside', { a = {} })
encode('list', { 1, 2, 3 })
encode('gap', { 1, nil, 3 })
encode('wide gap', { 1, nil, nil, nil, nil, nil, nil, nil, 9 })
encode('from 0', { [0] = 1 })
encode('from 2', { [2] = 'b' })
encode('sparse', { [100] = 1 })
encode('n = 3', { n = 3 })
encode('text number key', { ['1'] = 'a' })
encode('negative key', { [-1] = 'a' })
encode('float key', { [1.5] = 'a' })
encode('boolean key', { [true] = 'a' })
encode('false inside', { false, true })
encode('vector2', vector2(1, 2.5))
encode('vector3', vector3(1, 2.5, 3))
encode('vector4', vector4(1, 2.5, 3, 4))
encode('quat', quat(1, 0, 0, 0))
encode('vector inside', { pos = vector3(0.1, 2, 3) })
encode('nan', NAN)
encode('infinity', INF)
encode('nan inside', { NAN })
encode('function', function() end)
encode('function inside', { f = function() end })
encode('thread', coroutine.create(function() end))
encode('json.null', { json.null })
encode('indent', { 1, { a = 2 }, {} }, { indent = true })
encode('sorted keys', { b = 1, a = 2, c = { z = 1, y = 2 } }, { sort_keys = true })
encode('sorted and indented', { b = 1, a = { 1, 2 } }, { sort_keys = true, indent = true })

case('json: mixed table', function() return #json.encode({ 1, 2, x = 3 }), json.decode(json.encode({ 1, 2, x = 3 })) end)
case('json: a table that holds itself', function() local t = {} t.me = t return try(json.encode, t):sub(1, 60) end)
case('json: __tojson and __jsontype', function()
    return try(json.encode, setmetatable({ 1 }, { __tojson = function() return '"own"' end })), json.encode(setmetatable({}, { __jsontype = 'object' })),
        json.encode(setmetatable({}, { __jsontype = 'array' }))
end)
case('json: deep nesting', function()
    local t = {}
    for _ = 1, 200 do t = { t } end
    return try(json.encode, t):sub(1, 60)
end)

local texts = {
    'null', 'true', '1', '1.0', '1e2', '-0', '-0.0', '"x"', '""', '[]', '{}', '[1,null,3]', '[null]', '{"a":null}', '{"1":2}', '{"a":1,"a":2}', '9223372036854775807', '9223372036854775808',
    '9007199254740993', '1.7976931348623157e309', '"\\u00fc\\ud83d\\ude00"', '"\\ud83d"', ' [ 1 , 2 ] ', '', ' ', '{', '[1,]', '{"a":1,}', "{'a':1}", '{a:1}', 'nope', 'nul', '[1] x', '[1][2]',
    '"open', '01', '+1', '.5', 'NaN', 'Infinity', '// c\n1', '\xef\xbb\xbf1', '"a\nb"', '[1 2]',
}
for _, s in ipairs(texts) do case('json: decode ' .. s, function() return try(json.decode, s) end) end
case('json: decode, wrong argument', function() return try(json.decode, nil), try(json.decode, 5), try(json.decode, {}), try(json.decode) end)
case('json: decode gives a type mark', function()
    local a, o = getmetatable(json.decode('[]')), getmetatable(json.decode('{}'))
    return a and a.__jsontype, o and o.__jsontype, json.encode(json.decode('{"a":[],"b":{}}'), { sort_keys = true })
end)
case('json: decode with null value', function() return json.decode('[1,null]', 1, false), json.decode('{"a":null}', nil, 'gone') end)
case('json: null', function() return type(json.null), json.null == nil, tostring(json.null):sub(1, 8) end)
case('json: names', function()
    local names = {}
    for k, v in pairs(json) do names[#names + 1] = k .. ' ' .. type(v) end
    table.sort(names)
    return names
end)
case('msgpack: names', function()
    local names = {}
    for k, v in pairs(msgpack) do names[#names + 1] = k .. ' ' .. type(v) end
    table.sort(names)
    return names
end)
