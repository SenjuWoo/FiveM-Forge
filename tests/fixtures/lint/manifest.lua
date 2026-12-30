-- Cases for lint/manifest.py, read by tests/test_lint.py. The form is explained in scripts.lua; here fxmanifest.lua is given whole.

--@ MANIFEST-BROKEN bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version = '1.0.0' --!
--@ MANIFEST-BROKEN bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
files { 'a.txt'
version '1.0.0' --!
--@ MANIFEST-BROKEN good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'

--@ MANIFEST-VERSION bad fxmanifest.lua
version '1.0.0' --!
--@ MANIFEST-VERSION bad fxmanifest.lua
fx_version 'cerulian' --!
game 'gta6' --!
--@ MANIFEST-VERSION good fxmanifest.lua
fx_version 'cerulean'
games { 'gta5', 'rdr3' }
version '1.0.0'

--@ MANIFEST-PLURAL bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
client_scripts 'client.lua' --!
--@ + client.lua
print(1)
--@ MANIFEST-PLURAL good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
client_scripts { 'client.lua' }
--@ + client.lua
print(1)

--@ MANIFEST-FILE bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'server/man.lua' --!
--@ + server/main.lua
print(1)
--@ MANIFEST-FILE good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script './server/main.lua'
--@ + server/main.lua
print(1)

--@ MANIFEST-CASE bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'Server/Main.lua' --!
--@ + server/main.lua
print(1)
--@ MANIFEST-CASE bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
client_script 'client.lua'
file 'data/Prices.json'
--@ + data/Prices.json
{}
--@ + client.lua
print(LoadResourceFile(GetCurrentResourceName(), 'data/prices.json')) --!

--@ MANIFEST-GLOB bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'sever/*.lua' --!
--@ + server/main.lua
print(1)
--@ MANIFEST-GLOB good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'server/**/*.lua'
--@ + server/main.lua
print(1)

--@ MANIFEST-STAR bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'apps/*/main.lua' --!
--@ + apps/bank/main.lua
print(1)
--@ MANIFEST-STAR good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'apps/**/main.lua'
--@ + apps/bank/main.lua
print(1)

--@ MANIFEST-VALUE bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_only(true) --!
server_script 'main.lua'
--@ + main.lua
print(1)
--@ MANIFEST-VALUE bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
my_options {
    'a',
    { 'b' }, --!
}
--@ MANIFEST-VALUE good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_only 'yes'
my_options { 'a', 5, 1.5 }
my_table 'name' { yes = true }

--@ MANIFEST-TWICE bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_scripts {
    'config.lua',
    '*.lua', --!
}
--@ + config.lua
print(1)
--@ + main.lua
print(2)
--@ MANIFEST-TWICE good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
shared_script 'config.lua'
server_scripts { 'server/first.lua', 'server/modules/*.lua' }
client_script 'client.lua'
--@ + config.lua
print(1)
--@ + client.lua
print(1)
--@ + server/first.lua
print(1)
--@ + server/modules/a.lua
print(1)

--@ MANIFEST-KEY bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
sever_script 'main.lua' --!
--@ + main.lua
print(1)
--@ MANIFEST-KEY good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
my_own_setting 'yes'
server_script 'main.lua'
--@ + main.lua
print(1)

--@ MANIFEST-STALE bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
lua54 'yes' --!
node_version '22' --!
mono_rt2 'Prerelease expiring 2026-06-30. See https://aka.cfx.re/mono-rt2-preview for info.' --!

--@ MANIFEST-STALE good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
lua54 'yes'
escrow_ignore { 'config.lua' }

--@ MANIFEST-NO-VERSION bad fxmanifest.lua
fx_version 'cerulean' --!
game 'gta5'

--@ MANIFEST-SCRIPT-TYPE bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'src/main.ts' --!
--@ + src/main.ts
console.log(1)
--@ MANIFEST-SCRIPT-TYPE good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'dist/main.js'
--@ + dist/main.js
console.log(1)

--@ MANIFEST-DATA-FILE bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
files { 'a.meta' }
data_file 'HANDLING_FLIE' 'a.meta' --!
data_file 'HANDLING_FILE' --!
--@ + a.meta
<CHandlingDataMgr/>
--@ MANIFEST-DATA-FILE bad fxmanifest.lua enhanced
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
files { 'a.meta' }
data_file 'handling_file' 'a.meta' --!
--@ + a.meta
<CHandlingDataMgr/>
--@ MANIFEST-DATA-FILE good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
files { 'a.meta' }
data_file 'HANDLING_FILE' 'a.meta'
--@ + a.meta
<CHandlingDataMgr/>

--@ MANIFEST-DATA-UNPACKED bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
data_file 'HANDLING_FILE' 'a.meta' --!
--@ + a.meta
<CHandlingDataMgr/>
--@ MANIFEST-DATA-UNPACKED good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
data_file 'DLC_ITYP_REQUEST' 'stream/props.ytyp'
--@ + stream/props.ytyp
RSC7

--@ SERVER-FILE-SHIPPED bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'server/main.lua'
files { '**/*.lua' } --!
--@ + server/main.lua
print(1)
--@ SERVER-FILE-SHIPPED bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
files { 'install.sql' } --!
--@ + install.sql
select 1;
--@ SERVER-FILE-SHIPPED good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'server/main.lua'
files { 'locales/*.json' }
--@ + server/main.lua
print(1)
--@ + locales/en.json
{}

--@ CLIENT-FILE bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
client_script 'client.lua'
ui_page 'web/index.html' --!
--@ + web/index.html
<html></html>
--@ + data.json
{}
--@ + client.lua
print(LoadResourceFile(GetCurrentResourceName(), 'data.json')) --!
--@ CLIENT-FILE good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
client_script 'client.lua'
ui_page 'web/index.html'
files { 'web/*', 'data.json' }
--@ + web/index.html
<html></html>
--@ + data.json
{}
--@ + client.lua
print(LoadResourceFile(GetCurrentResourceName(), 'data.json'))

--@ DEPENDENCY bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'server.lua'
--@ + server.lua
print(exports.other:prices()) --!
--@ DEPENDENCY good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'server.lua'
dependency 'other'
--@ + server.lua
print(exports.other:prices())
--@ DEPENDENCY good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'server.lua'
--@ + server.lua
if GetResourceState('other') == 'started' then print(exports.other:prices()) end

--@ SCRIPT-UNUSED bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'main.lua'
--@ + main.lua
print(1)
--@ + forgotten.lua
print(2) --!
--@ SCRIPT-UNUSED good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'main.lua'
--@ + main.lua
load(LoadResourceFile(GetCurrentResourceName(), 'extra.lua'))()
--@ + extra.lua
print(2)
--@ SCRIPT-UNUSED good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'main.lua'
escrow_ignore 'examples/*.lua'
--@ + main.lua
print(1)
--@ + README.md
Copy what `install/items.lua` returns into the items of ox_inventory.
--@ + install/items.lua
return { rod = { label = 'Rod', weight = 500 } }
--@ + examples/hooks.lua
print('for the owner of the server')

--@ ENH-MONO bad fxmanifest.lua enhanced
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
client_script 'Case.net.dll' --!
--@ + Case.net.dll
MZ
--@ ENH-MONO good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
client_script 'Case.net.dll'
--@ + Case.net.dll
MZ

--@ ENH-BUILDER bad fxmanifest.lua enhanced
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
dependency 'yarn' --!
webpack_config 'webpack.config.js' --!
--@ + webpack.config.js
module.exports = {}
--@ ENH-BUILDER good fxmanifest.lua enhanced
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
server_script 'dist/main.js'
--@ + dist/main.js
console.log(1)
