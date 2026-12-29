fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

shared_scripts {
    'config/shared.lua',
    'config/scenes.lua',
    'shared/locale.lua',
}

client_scripts {
    'client/stage.lua',
    'client/main.lua',
}

server_scripts {
    'server/guard.lua',
    'server/names.lua',
    'server/main.lua',
}

files { 'locales/*.json' }

dependency '/onesync'
