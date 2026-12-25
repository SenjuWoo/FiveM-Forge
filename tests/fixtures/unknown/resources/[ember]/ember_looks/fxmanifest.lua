fx_version 'cerulean'
game 'gta5'
dependency 'oxmysql'

server_scripts { '@oxmysql/lib/MySQL.lua', 'server/database/esx.lua', 'server/looks.lua', 'server/looks.js' }
