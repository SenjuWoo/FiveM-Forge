fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

shared_scripts {
    'config/shared.lua',
--@if kind=tablet
    'config/tablet.lua',
--@else if kind=shop
    'config/shop.lua',
--@end
    'shared/locale.lua',
--@if kind=shop&framework=auto
    'shared/framework.lua',
--@end
}

client_scripts {
    'client/page.lua',
    'client/{{kind}}.lua',
}
--@if kind=panel,shop

server_scripts {
    'server/guard.lua',
--@if kind=shop&framework=standalone
    'server/wallet.lua',
--@else if kind=shop&framework=auto
    'server/framework/*.lua',
--@else if kind=shop
    'server/framework/{{framework}}.lua',
--@end
    'server/{{kind}}.lua',
}
--@end

--@if stack=react
ui_page 'web/built/index.html'

files {
    'locales/*.json',
    'web/built/index.html',
    'web/built/assets/*',
}
--@else
ui_page 'web/index.html'

files {
    'locales/*.json',
    'web/index.html',
    'web/*.css',
    'web/*.js',
    'web/fonts/*.woff2',
}
--@end
--@if kind=shop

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
}
--@end
