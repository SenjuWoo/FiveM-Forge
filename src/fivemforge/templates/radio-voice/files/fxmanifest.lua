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
    '@ox_lib/init.lua',
    'config/shared.lua',
--@if framework=auto
    'shared/framework.lua',
--@end
}

ox_lib 'locale' -- texts from locales/

client_scripts {
    'client/voice.lua',
    'client/main.lua',
}

server_scripts {
    'config/server.lua',
    'server/guard.lua',
--@if framework=auto
    'server/framework/*.lua',
--@else
    'server/framework/{{framework}}.lua',
--@end
    'server/rules.lua',
    'server/voice/*.lua',
    'server/main.lua',
--@if repository!=none
    'server/version.lua',
--@end
}

files {
    'locales/*.json',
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
--@if framework=own&uses_usable=yes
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
    'ox_lib',
}
