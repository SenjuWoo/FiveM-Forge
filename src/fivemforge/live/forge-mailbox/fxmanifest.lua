fx_version 'cerulean'
game 'gta5'
lua54 'yes'

description 'FiveM-Forge SFTP file-mailbox bridge for hosted servers (no open port)'
version '1.1.0'

ui_page 'ui/index.html'
files {
    'ui/index.html',
    'ui/shot.js',
}

server_script 'server.lua'
client_script 'client.lua'
