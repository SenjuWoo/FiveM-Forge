-- Finds the framework that runs on this server; server/framework/<name>.lua then fills in the functions.
-- The order matters: qbx_core also answers to the name qb-core.
local CORES = {
    { name = 'qbox', resource = 'qbx_core' },
    { name = 'ox', resource = 'ox_core' },
    { name = 'esx', resource = 'es_extended' },
    { name = 'qbcore', resource = 'qb-core' },
}

---@class Framework
Framework = {}

--@if fallback=yes
local missing = 0
--@end
for _, core in ipairs(CORES) do
    local state = GetResourceState(core.resource)
--@if fallback=yes
    if state == 'missing' then missing = missing + 1 end
--@end
    if state == 'started' or state == 'starting' then
        Framework.name = core.name
        break
    end
end

--@if fallback=yes
-- No framework is installed at all: server/framework/standalone.lua keeps money, items and jobs itself.
if missing == #CORES then Framework.name = 'standalone' end

--@end
if not Framework.name and IsDuplicityVersion() then
    local why = ('%s needs qbx_core, ox_core, es_extended or qb-core. Start one of them before this resource.'):format(GetCurrentResourceName())
    print(('^1%s^7'):format(why))
    -- A resource cannot stop itself. What asks for the framework says what is missing instead of "attempt to call a nil value".
    setmetatable(Framework, { __index = function(_, key) if key ~= 'name' then error(why, 2) end end })
end
