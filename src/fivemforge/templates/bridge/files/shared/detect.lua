-- Which framework runs. setr {{ident}}:framework "esx" picks one by hand.
local PROBES = { -- the order matters: Qbox answers for qb-core, ND_Core ships shims for ESX and QBCore
    { 'qbx', 'qbx_core' },
    { 'nd', 'ND_Core' },
    { 'ox', 'ox_core' },
    { 'esx', 'es_extended' },
    { 'qb', 'qb-core' },
--@if vrp=yes
    { 'vrp', 'vrp' },
--@end
}

local function detect()
    local chosen = GetConvar('{{ident}}:framework', 'auto')
    if chosen ~= 'auto' then return chosen end

    for _, probe in ipairs(PROBES) do
        local state = GetResourceState(probe[2])
        if state == 'started' or state == 'starting' then return probe[1] end
        if state == 'stopped' then print(('^3%s does not run yet. Ensure it before {{name}} in server.cfg.^7'):format(probe[2])) end
    end

    return 'standalone'
end

Bridge = { framework = detect() }
