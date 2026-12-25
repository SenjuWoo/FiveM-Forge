fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

shared_scripts {
    'config/shared.lua',
    'shared/locale.lua',
}

client_script 'client/main.lua'

server_scripts {
    'server/guard.lua',
    'server/main.lua',
}

ui_page 'web/index.html'

files {
    'locales/*.json',
    'web/index.html',
    'web/player.js',
    'web/music/*',
}

dependency '/onesync'
