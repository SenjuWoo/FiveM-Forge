fx_version 'cerulean'
game 'gta5'
dependency 'oxmysql'

shared_script 'shared/config.lua'
server_scripts { '@oxmysql/lib/MySQL.lua', 'server/players.lua', 'server/settings.lua' }
files { 'shared/import.lua' }
