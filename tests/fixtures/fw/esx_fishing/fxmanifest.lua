fx_version 'cerulean'
game 'gta5'
lua54 'yes'

author 'SenjuWoo'
description 'Fish at the pond'
version '1.0.0'

shared_scripts {
    '@es_extended/imports.lua',
    'config.lua',
}
client_script 'client/main.lua'
server_script 'server/main.lua'

dependency 'es_extended'
