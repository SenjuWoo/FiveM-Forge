-- Manifests that are fine, next to the mistake they look like. Read by tests/test_lint.py, format as in fixtures/lint.

--@ MANIFEST-GLOB bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
files {
    'web/img/*.png', --!
}
--@ + web/img/logo.webp
x
--@ MANIFEST-GLOB good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
files { 'web/img/*.png' }
--@ + web/img/logo.png
x

--@ MANIFEST-SCRIPT-TYPE bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
shared_script 'types.lua' --!
--@ + types.lua
---@meta

---@class Crate
local Crate = {}
function Crate.open() end
--@ MANIFEST-SCRIPT-TYPE good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
shared_script 'crate.lua'
--@ + crate.lua
print(1)
--@ + definitions/crate_api.lua
---@meta
Crate = {}

--@ SCRIPT-UNUSED good fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
version '1.0.0'
shared_script 'crate.lua'
--@ + crate.lua
print(1)
--@ + definitions/bakery.lua
---@meta
Bakery = {}

--@ MANIFEST-VERSION good fxmanifest.lua
fx_version 'cerulean'
games { 'gta4', 'gta5' }
version '1.0.0'
server_script 'server.lua'
--@ + server.lua
print(1)
--@ MANIFEST-VERSION bad fxmanifest.lua
fx_version 'cerulean'
game 'gta4' --!
version '1.0.0'
server_script 'server.lua'
--@ + server.lua
print(1)
