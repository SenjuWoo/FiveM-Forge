fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

shared_scripts {
    'config/shared.lua',
    'config/{{content}}.lua',
    'shared/locale.lua',
--@if framework=auto
    'shared/framework.lua',
--@end
}

client_scripts {
    'client/page.lua',
    'client/phone.lua',
    'client/app.lua',
}

server_scripts {
    'server/guard.lua',
    'server/npwd.lua',
--@if content=shop&framework=standalone
    'server/wallet.lua',
--@else if framework=auto
    'server/framework/*.lua',
--@else if framework!=standalone
    'server/framework/{{framework}}.lua',
--@end
    'server/app.lua',
    'server/{{content}}.lua',
}

ui_page 'web/index.html'

files {
    'locales/*.json',
    'web/index.html',
    'web/icon.svg',
    'web/*.css',
    'web/*.js',
    'web/kit/*.css',
    'web/kit/*.js',
    'web/kit/fonts/*.woff2',
    'dist/web/app.js', -- for npwd
}

dependencies {
    '/onesync',
--@if framework=ox
    'ox_core',
--@else if framework=own
    '{{core}}',
--@else if framework=esx
    'es_extended',
--@else if framework=qbcore
    'qb-core',
--@else if framework=qbox
    'qbx_core',
--@end
--@if content=shop&framework=ox,qbox,own
    'ox_inventory',
--@else if content=shop&framework=qbcore
    'qb-inventory',
--@end
}
