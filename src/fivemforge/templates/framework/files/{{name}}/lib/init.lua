--[[
    For other resources: shared_script '@{{name}}/lib/init.lua' gives them the global Core.

    Core.onLoaded(function(...) end)    server: (src, charId), client: (character). Also runs for characters who are
                                        already there, so the script may restart at any time.
    Core.onUnloaded(function(...) end)  the same for leaving

    Everything else is a call into {{name}}. Refusals return false and a reason, see server/api.lua.
]]
---@alias CoreAccount 'cash'|'bank'
---@alias CoreOwner { charId: integer? } | { group: string? }
---@alias CoreSide { player: integer?, charId: integer?, account: CoreAccount? } | { group: string? }

---@class CoreGroup
---@field label string
---@field type string
---@field grade integer
---@field gradeLabel string
---@field active boolean on duty

---@class CoreCharacter
---@field publicId string the id other players may see
---@field charId integer? server only: the id for your own tables
---@field source integer? server only
---@field name string
---@field firstName string
---@field lastName string
---@field birthDate string
---@field gender 'male'|'female'
---@field groups table<string, CoreGroup>
---@field accounts table<CoreAccount, integer>
---@field statuses table<string, number>
---@field metadata table<string, any> the public part

---@class CoreVehicle
---@field id integer
---@field plate string
---@field charId integer?
---@field group string?
---@field model string
---@field type string
---@field garage string
---@field props table
---@field entity integer? while it is out in the world
---@field lost boolean it was out and vanished, and has not come out again

---@class Core
---@field getCharacter fun(src: integer?): CoreCharacter? on the client without an argument
---@field getCharId fun(src: integer): integer?
---@field getPlayer fun(charId: integer): integer? src
---@field getPlayers fun(): integer[]
---@field logout fun(src: integer): boolean, string?
---@field getMoney fun(src: integer, account: CoreAccount): integer
---@field addMoney fun(src: integer, account: CoreAccount, amount: integer, reason: string, requestId: string?): boolean, string?
---@field removeMoney fun(src: integer, account: CoreAccount, amount: integer, reason: string, requestId: string?): boolean, string?
---@field transfer fun(from: CoreSide?, to: CoreSide?, amount: integer, reason: string, requestId: string?): boolean, string?
---@field getGroupMoney fun(group: string): integer?
---@field registerGroup fun(name: string, definition: { label: string, type: string, account: boolean?, grades: { label: string, permissions: string[]? }[] })
---@field getGroup fun(src: integer, name: string): CoreGroup?
---@field getGroups fun(src: integer): table<string, CoreGroup>
---@field getGroupInfo fun(name: string): { label: string, type: string, account: boolean, grades: { label: string, permissions: table<string, boolean> }[] }?
---@field getGroupMembers fun(name: string): { charId: integer, name: string, grade: integer }[] also who is away
---@field setGroup fun(target: integer | { charId: integer }, name: string, grade: integer): boolean, string?
---@field setDuty fun(src: integer, name: string, onDuty: boolean): boolean, string?
---@field hasPermission fun(src: integer, name: string, permission: string): boolean
---@field countOnDuty fun(name: string): integer
---@field getMetadata fun(src: integer, key: string): any
---@field setMetadata fun(src: integer, key: string, value: any): boolean, string?
---@field getStatus fun(src: integer, name: string): number?
---@field setStatus fun(src: integer, name: string, value: number): boolean, string?
---@field addStatus fun(src: integer, name: string, change: number): boolean, string?
---@field createVehicle fun(owner: CoreOwner, model: string, options: { garage: string, plate: string?, type: string?, props: table? }): integer | false, string
---@field getVehicle fun(id: integer): CoreVehicle?
---@field getVehicles fun(owner: CoreOwner): CoreVehicle[]
---@field getVehicleId fun(entity: integer): integer?
---@field spawnVehicle fun(id: integer, coords: vector4): integer | false, string?
---@field storeVehicle fun(id: integer, garage: string, props: table?): boolean, string?
---@field setVehicleOwner fun(id: integer, owner: CoreOwner): boolean, string?
---@field setVehicleGarage fun(id: integer, garage: string): boolean, string?
---@field deleteVehicle fun(id: integer): boolean, string?
---@field onLoaded fun(fn: function)
---@field onUnloaded fun(fn: function)
local core = exports['{{name}}']

Core = setmetatable({}, {
    __index = function(self, name)
        local function call(...) return core[name](core, ...) end
        rawset(self, name, call)
        return call
    end,
})

if IsDuplicityVersion() then
    function Core.onLoaded(fn)
        AddEventHandler('{{name}}:characterLoaded', fn)
        CreateThread(function()
            for _, src in ipairs(Core.getPlayers()) do fn(src, Core.getCharId(src)) end
        end)
    end

    function Core.onUnloaded(fn) AddEventHandler('{{name}}:characterUnloading', fn) end
else
    function Core.onLoaded(fn)
        AddEventHandler('{{name}}:client:loaded', fn)
        CreateThread(function()
            local character = Core.getCharacter()
            if character then fn(character) end
        end)
    end

    function Core.onUnloaded(fn) RegisterNetEvent('{{name}}:client:unloaded', fn) end
end
