fx_version 'cerulean'
game 'gta5'

version '1.0.0'
description 'The same questions to the simulator and to the genuine server; see tests/test_real.py'

server_scripts {
    'harness.lua',
    'cases/*.lua',
}

parity_single 'one'
parity_list { 'a', 'b', 'c' }
parity_lists { 'd', 'e' }
parity_number(5)
parity_float(1.5)
parity_extra 'name' { key = 'value', list = { 1, 2 } }
