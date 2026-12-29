fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

shared_scripts {
    'config/shared.lua',
    'config/games.lua',
    'shared/locale.lua',
--@if framework=auto
    'shared/framework.lua',
--@end
}

client_scripts {
    'client/page.lua',
    'client/phone.lua',
    'client/games.lua',
    'client/app.lua',
}

server_scripts {
    'server/guard.lua',
    'server/npwd.lua',
--@if framework=auto
    'server/framework/*.lua',
--@else if framework!=standalone
    'server/framework/{{framework}}.lua',
--@end
    'server/games.lua',
--@if game=cards,all
    'server/cards.lua',
--@end
--@if game=quiz,all
    'config/questions.lua', -- only the server knows the answers
    'server/quiz.lua',
--@end
}

ui_page 'web/index.html'

files {
    'locales/*.json',
    'web/index.html',
    'web/icon.svg',
    'web/*.css',
    'web/*.js',
    'web/games/*.js',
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
}
