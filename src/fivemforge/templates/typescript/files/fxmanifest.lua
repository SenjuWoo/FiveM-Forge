fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

-- Built from src/ with `npm run build`. Commit dist/ too: the server does not build anything.
client_script 'dist/client.js'
server_script 'dist/server.js'

files {
    'locales/*.json',
}

dependencies {
    '/onesync',
}
