fx_version 'cerulean'
game 'gta5'
dependency 'oxmysql'

shared_script '@ember_core/shared/import.lua'
server_scripts { '@oxmysql/lib/MySQL.lua', 'server/bank.lua' }
