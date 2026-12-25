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

for _, core in ipairs(CORES) do
    local state = GetResourceState(core.resource)
    if state == 'started' or state == 'starting' then
        Framework.name = core.name
        break
    end
end

if not Framework.name and IsDuplicityVersion() then
    local resource = GetCurrentResourceName()
    print(('^1%s needs qbx_core, ox_core, es_extended or qb-core. Start one of them before this resource.^7'):format(resource))
    SetTimeout(0, function() StopResource(resource) end)
end
