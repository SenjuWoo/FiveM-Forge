fx_version 'cerulean'
game 'gta5'

name 'forge-live'
description 'Development only: lets `fivemforge live` on this PC drive the server and connected players. Never run it on a public server.'
version '1.0.0'

shared_script 'shared.lua'
server_script 'server.lua'
client_scripts {
    'probe.lua',
    'placement.lua',
    'client.lua',
}

ui_page 'ui/index.html'
files {
    'ui/index.html',
    'ui/shot.js',
}
