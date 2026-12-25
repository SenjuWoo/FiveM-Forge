fx_version 'cerulean'
game 'gta5'

--@if author!=
author '{{author}}'
--@end
description '{{title}}'
version '1.0.0'

-- dist/ comes from `dotnet publish -c Release`. Ship it: the server does not build anything.
files {
    'dist/client/*.dll',
    'locales/*.txt',
}

--@if edition=legacy
client_script 'dist/client/{{Name}}.Client.net.dll'
server_script 'dist/server/{{Name}}.Server.net.dll'
--@else
client_script 'dist/client/{{Name}}.Client.dll'
server_script 'dist/server/{{Name}}.Server.dll'
--@end

dependencies {
    '/onesync',
}
