fx_version 'cerulean'
game 'gta5'

name 'qb-devlogin'
description 'Development only: puts players into a test character on a QBCore server without a character resource'
version '1.0.0'

server_scripts {
    '@oxmysql/lib/MySQL.lua',
    'server.lua',
}
client_script 'client.lua'

dependencies {
    'oxmysql',
    'qb-core',
    'spawnmanager',
}
