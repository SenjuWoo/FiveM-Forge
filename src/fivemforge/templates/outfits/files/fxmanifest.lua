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
    'client/world.lua',
    'client/clothes.lua',
    'client/main.lua',
}

server_scripts {
    'server/guard.lua',
--@if framework=auto
    'server/framework/*.lua',
--@else
    'server/framework/{{framework}}.lua',
--@end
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
--@end
--@if framework=own
    '{{core}}',
--@end
--@if framework=esx
    'es_extended',
--@end
--@if framework=qbcore
    'qb-core',
--@end
--@if framework=qbox
    'qbx_core',
--@end
    'ox_lib',
}
