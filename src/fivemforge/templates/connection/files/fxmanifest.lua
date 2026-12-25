fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

shared_script '@ox_lib/init.lua'

ox_lib 'locale' -- texts from locales/

server_scripts {
    '@oxmysql/lib/MySQL.lua',
    'config/server.lua',
    'server/database.lua',
    'server/gate.lua',
    -- The checks run in the order of these files.
    'server/names.lua',
    'server/accounts.lua',
    'server/bans.lua',
--@if access=list
    'server/whitelist.lua',
--@end
--@if access=discord
    'server/discord.lua',
--@end
--@if rules=yes
    'server/rules.lua',
--@end
--@if queue=yes
    'server/queue.lua',
--@end
    'server/commands.lua',
    'server/neighbours.lua',
}

dependencies {
    'ox_lib',
    'oxmysql',
}
