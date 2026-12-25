fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description 'Example job: everything it does goes through the public API of {{name}}'
version '1.0.0'

ox_lib 'locale'

shared_scripts {
    '@ox_lib/init.lua',
    '@{{name}}/lib/init.lua',
    'config.lua',
}

client_script 'client/main.lua'
server_script 'server/main.lua'

files {
    'locales/*.json',
}

dependencies {
    '/onesync',
    'ox_lib',
    '{{name}}',
}
