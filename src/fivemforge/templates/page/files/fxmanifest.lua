fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

shared_scripts {
    'config/shared.lua',
--@if kind!=panel,dialog
    'config/{{kind}}.lua',
--@end
    'shared/locale.lua',
--@if kind=lock
    'shared/puzzles.lua',
--@end
--@if kind=shop,records,scoreboard&framework=auto
    'shared/framework.lua',
--@end
}

client_scripts {
    'client/page.lua',
    'client/{{kind}}.lua',
}
--@if kind=panel,shop,inventory,records,scoreboard,lock,sign

server_scripts {
--@if kind!=sign
    'server/guard.lua',
--@end
--@if kind=shop&framework=standalone
    'server/wallet.lua',
--@else if kind=shop,records,scoreboard&framework=auto
    'server/framework/*.lua',
--@else if kind=shop,records,scoreboard&framework!=standalone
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
    'web/kit/*.css',
    'web/kit/fonts/*.woff2',
}
--@else
ui_page 'web/index.html'

files {
    'locales/*.json',
    'web/index.html',
    'web/*.css',
    'web/*.js',
    'web/kit/*.css',
    'web/kit/*.js',
    'web/kit/fonts/*.woff2',
--@if kind=sign
    'web/pictures/*',
--@end
}
--@end
--@if kind=shop,inventory,records,scoreboard

dependencies {
    '/onesync',
--@if framework=ox
    'ox_core',
--@end
--@if framework=ox&uses_items=yes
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
--@end
--@if framework=qbcore&uses_items=yes
    'qb-inventory',
--@end
--@if framework=qbox
    'qbx_core',
--@end
--@if framework=qbox&uses_items=yes
    'ox_inventory',
--@end
}
--@end
