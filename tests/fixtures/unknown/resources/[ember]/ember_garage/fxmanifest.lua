fx_version 'cerulean'
game 'gta5'
dependency 'oxmysql'

dependency 'ember_core'
server_scripts { '@oxmysql/lib/MySQL.lua', 'server/market.lua', 'server/cars.lua' }
