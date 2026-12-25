-- Several resources may hold a connecting player at the same time: the server waits for all of them, and the first refusal wins.
-- Two queues or two whitelists are still a mistake, because each decides without the other. This says so in the console.

---@param text string
local function warn(text) print(('^3%s: %s^7'):format(GetCurrentResourceName(), text)) end

CreateThread(function()
    Wait(15000) -- until the resources below this one have started
--@if queue=yes
    if Queue.elsewhere() then
        warn('qbx_core runs its own queue, so the one here stays off. To use this one: set qbx:enablequeue "false" above `ensure qbx_core`.')
    end
    if GetResourceState('hardcap') == 'started' then
        warn('hardcap refuses people when the server is full, before they reach the queue. Remove `ensure hardcap` from server.cfg.')
    end
--@end
--@if access!=open
    if GetResourceState('esx_whitelist') == 'started' then
        warn('esx_whitelist runs here too. Switch on only one of the two whitelists; the one of ESX has its switch in its config/main.lua.')
    end
--@end
end)
