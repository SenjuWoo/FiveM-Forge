fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

shared_scripts {
    '@ox_lib/init.lua',
    'config/shared.lua',
}

client_scripts {
    'client/page.lua',
    'client/core.lua',
    'client/look.lua',
    'client/scene.lua',
    'client/main.lua',
}

server_scripts {
    '@oxmysql/lib/MySQL.lua',
    'config/server.lua',
--@if framework!=qbox
    'server/guard.lua',
    'server/input.lua',
--@end
    'server/{{framework}}.lua',
    'server/entry.lua',
--@if framework!=qbox
    'server/selection.lua',
--@end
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

dependencies {
    '/onesync',
    'ox_lib',
    'oxmysql',
--@if framework=qbcore
    'qb-core',
--@else if framework=qbox
    'qbx_core',
--@end
}
