fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

shared_script '@ox_lib/init.lua'

client_script 'client/main.lua'

server_scripts {
    '@oxmysql/lib/MySQL.lua',
    'config/server.lua',
    'server/numbers.lua',
    'server/looks.lua',
    'server/main.lua',
}

dependencies {
    'ox_lib',
    'oxmysql',
}
