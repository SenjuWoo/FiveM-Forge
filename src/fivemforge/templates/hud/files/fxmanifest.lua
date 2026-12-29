fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

client_scripts {
    'config/client.lua',
    'shared/locale.lua',
    'client/page.lua',
    'client/minimap.lua',
    'client/needs.lua',
    'client/person.lua',
    'client/vehicle.lua',
    'client/main.lua',
}

ui_page 'web/index.html'

files {
    'locales/*.json',
    'web/index.html',
    'web/*.css',
    'web/*.js',
    'web/kit/*.css',
    'web/kit/*.js',
    'web/kit/fonts/*.woff2',
}
