fx_version 'cerulean'
game 'gta5'

description '{{title}}'
version '1.0.0'

shared_script 'config.lua'
client_script 'client/main.lua'

server_scripts {
    'server/guard.lua',
    'server/main.lua',
}

dependency '/onesync'
