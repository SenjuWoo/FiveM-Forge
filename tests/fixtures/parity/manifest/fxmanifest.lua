fx_version 'cerulean'
game 'gta5'
games { 'gta5', 'rdr3' }

-- text in every spelling
p_single 'one'
p_double "two"
p_parens('three')
p_long [[four
lines]]
p_escapes 'a\tb\'c\\d\65'
p_umlaut 'grüße'
p_empty ''
p_spaces '  x  '

-- numbers
p_int(5)
p_negative(-5)
p_float(1.5)
p_whole_float(2.0)
p_big(1e20)
p_hex(0x10)
p_exponent(1e3)
p_math(2 + 3)
p_concat('a' .. 'b')

-- tables: a last s goes, only the list part counts
p_list { 'a', 'b', 'c' }
p_items { 'd', 'e' }
p_mixed { 'f', key = 'g', 'h' }
p_gap { 'i', nil, 'j' }
p_keys { key = 'k' }
p_nothing {}
p_semicolons { 'l'; 'm', }
p_index { [1] = 'n', [2] = 'o' }
p_from2 { [2] = 'p' }
p_numbers { 1, 2.5, -3 }
p_class 's at the end stays without a table'
p_ss { 'q' }
p_twice 'r'
p_twice 's'
p_twice { 't' }

-- the second value goes to <name>_extra as json
p_extra 'u' { key = 'v', list = { 1, 2 }, yes = true }
p_extra_text 'w' 'x'
p_extra_number 'y' (5)
p_table_extra { 'z' } { a = 1 }
p_tables_extra_s { 'z' } { a = 1 }

local name = 'from a local'
p_local(name)
p_locals { name, 'after' }

server_scripts {
    'first.lua',
    'scripts/*.lua',
    'scripts/**/*.lua',
    'scripts/z.lua',
    'missing.lua',
    'last.lua',
}

p_end 'the last line'
