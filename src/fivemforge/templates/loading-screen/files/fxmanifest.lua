fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

loadscreen 'web/index.html'
loadscreen_manual_shutdown 'yes'
loadscreen_cursor 'yes'

client_script 'client.lua'
server_script 'server.lua'

files {
    'locales/*.json',
    'web/index.html',
    'web/highway.svg',
    'web/*.css',
    'web/*.js',
    'web/kit/*.css',
    'web/kit/*.js',
    'web/kit/fonts/*.woff2',
    'web/music/*',
}
