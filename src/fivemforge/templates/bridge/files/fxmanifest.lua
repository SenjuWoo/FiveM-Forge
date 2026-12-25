fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description 'One set of functions for ESX, QBCore, Qbox, ox_core, ND_Core and servers without a framework'
version '1.0.0'

shared_script 'shared/detect.lua'

client_script 'client/main.lua'

server_scripts {
--@if vehicles=yes
    '@oxmysql/lib/MySQL.lua',
--@else if licences=yes
    '@oxmysql/lib/MySQL.lua',
--@end
    'server/lifecycle.lua',
    'server/adapters/*.lua',
--@if items=yes
    'server/inventory.lua',
--@end
    'server/main.lua',
}

files {
    'init.lua',
}

dependencies {
    '/onesync',
--@if vehicles=yes
    'oxmysql',
--@else if licences=yes
    'oxmysql',
--@end
}
