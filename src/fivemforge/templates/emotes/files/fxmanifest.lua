fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

shared_scripts {
--@if format=own&menu=ox
    '@ox_lib/init.lua',
--@end
    'config/shared.lua',
--@if format=own
    'shared/locale.lua',
--@else
    'shared/pack.lua',
--@end
}
--@if format=own

client_scripts {
    'client/main.lua',
    'client/props.lua',
    'client/walk.lua',
    'client/menu.lua',
--@if sounds!=
    'client/cues.lua',
    'client/sounds.lua',
--@end
}

server_scripts {
    'server/guard.lua',
    'server/names.lua',
    'server/main.lua',
}

--@if menu=nui
ui_page 'web/index.html'

--@end
files {
    'locales/*.json',
--@if menu=nui
    'web/*',
    'web/kit/*.css',
    'web/kit/fonts/*.woff2',
--@end
}

dependency '/onesync'
--@if menu=ox
dependency 'ox_lib'
--@end
--@else
--@if sounds!=

client_scripts {
    'client/cues.lua',
    'client/sounds.lua',
}
--@end

dependency 'rpemotes-reborn'
--@end
