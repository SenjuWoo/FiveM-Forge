fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description 'Core: connection, characters, accounts, groups, statuses and owned vehicles'
version '1.0.0'

ox_lib 'locale'

shared_scripts {
    '@ox_lib/init.lua',
    'config/shared.lua',
}

client_scripts {
    'client/character.lua',
    'client/selection.lua',
    'client/main.lua',
}

server_scripts {
    '@oxmysql/lib/MySQL.lua',
    'config/server.lua',
    'config/groups.lua',
    'server/lock.lua',
    'server/migrate.lua',
    'server/migrations.lua',
    'server/db.lua',
    'server/save.lua',
    'server/groups.lua',
    'server/characters.lua',
    'server/session.lua',
    'server/money.lua',
    'server/statuses.lua',
    'server/vehicles.lua',
    'server/connect.lua',
    'server/api.lua',
    'server/commands.lua',
    'server/start.lua',
}

ui_page 'web/index.html'

files {
    'lib/init.lua',
    'locales/*.json',
    'web/index.html',
    'web/style.css',
    'web/kit/*.css',
    'web/kit/fonts/*.woff2',
    'web/app.js',
}

dependencies {
    '/onesync',
    'ox_lib',
    'oxmysql',
}
