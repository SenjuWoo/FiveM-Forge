fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'
--@if repository!=none
repository 'https://github.com/{{repository}}'
--@end

shared_scripts {
--@if ui=ox
    '@ox_lib/init.lua',
--@end
    'config/shared.lua',
--@if ui!=ox
    'shared/locale.lua',
--@end
--@if framework=auto
    'shared/framework.lua',
--@end
}
--@if ui=ox

ox_lib 'locale' -- texts from locales/
--@end

client_scripts {
    'config/client.lua',
    'client/main.lua',
}

server_scripts {
--@if database=yes
    '@oxmysql/lib/MySQL.lua',
--@end
    'config/server.lua',
    'server/guard.lua',
--@if framework=auto
    'server/framework/*.lua',
--@else if framework!=standalone
    'server/framework/{{framework}}.lua',
--@end
    'server/store.lua',
    'server/main.lua',
--@if repository!=none
    'server/version.lua',
--@end
}
--@if ui=nui

ui_page 'web/index.html'
--@end

files {
    'locales/*.json',
--@if ui=nui
    'web/index.html',
    'web/style.css',
    'web/kit/*.css',
    'web/kit/fonts/*.woff2',
    'web/app.js',
--@end
}

dependencies {
    '/onesync',
--@if framework=ox
    'ox_core',
    'ox_inventory',
--@end
--@if framework=own
    '{{core}}',
--@end
--@if framework=own&uses_items=yes
    'ox_inventory',
--@end
--@if framework=esx
    'es_extended',
--@end
--@if framework=qbcore
    'qb-core',
    'qb-inventory',
--@end
--@if framework=qbox
    'qbx_core',
    'ox_inventory',
--@end
--@if ui=ox
    'ox_lib',
--@end
--@if database=yes
    'oxmysql',
--@end
}
