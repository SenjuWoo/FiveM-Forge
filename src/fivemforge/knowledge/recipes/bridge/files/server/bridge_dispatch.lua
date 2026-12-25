---@class BridgeAlert
---@field title string
---@field text string? more than the title says
---@field code string? radio code like '10-90'
---@field coords vector3
---@field urgent boolean?
---@field job 'police'|'ambulance'|nil police when left out
---@field src integer? the player it is about; qbx_police sends nothing without one

local TYPES <const> = { police = 'leo', ambulance = 'ems' } -- ps-dispatch wants the type of a job, the others its name

---@type BridgeScript[]
local scripts = {
    { 'ps-dispatch', function(alert, job)
        TriggerEvent('ps-dispatch:server:notify', {
            message = alert.title,
            information = alert.text,
            code = alert.code or '',
            codeName = 'alert',
            icon = 'fas fa-bell',
            coords = alert.coords,
            priority = alert.urgent and 1 or 2,
            jobs = { TYPES[job] },
            alert = { radius = 0, sprite = 161, color = 1, scale = 1.0, length = 3 },
        })
    end },
    { 'lb-tablet', function(alert, job)
        exports['lb-tablet']:AddDispatch({
            title = alert.title,
            description = alert.text or alert.title,
            code = alert.code or '',
            priority = alert.urgent and 'high' or 'medium',
            location = { label = '', coords = vector2(alert.coords.x, alert.coords.y) },
            time = 300,
            job = job,
        })
    end },
    { 'tk_dispatch', function(alert, job)
        exports.tk_dispatch:addCall({
            title = alert.title,
            message = alert.text,
            code = alert.code,
            priority = alert.urgent and 'Priority 1' or nil,
            jobs = job,
            coords = alert.coords,
        })
    end },
    { 'rcore_dispatch', function(alert, job)
        TriggerEvent('rcore_dispatch:server:sendAlert', {
            code = alert.code or '',
            default_priority = alert.urgent and 'high' or 'medium',
            coords = alert.coords,
            job = { job },
            text = alert.text or alert.title,
            type = 'alerts',
            blip_time = 5,
            blip = { sprite = 161, colour = 1, scale = 1.0, text = alert.title },
        })
    end },
    { 'qs-dispatch', function(alert, job)
        TriggerEvent('qs-dispatch:server:CreateDispatchCall', {
            job = job,
            callLocation = alert.coords,
            callCode = { code = alert.code or '', snippet = alert.title },
            message = alert.text or alert.title,
            flashes = alert.urgent == true,
            blip = { sprite = 161, scale = 1.0, colour = 1, text = alert.title, time = 120000 },
        })
    end },
    { 'qbx_police', builtin = true, function(alert, job)
        if not alert.src or job ~= 'police' then return false end
        TriggerEvent('police:server:policeAlert', alert.title, nil, alert.src) -- shows where this player is, not coords
    end },
}

---@param alert BridgeAlert
---@return boolean sent false when no dispatch script took it: tell the people on duty yourself
function Bridge.alert(alert)
    local job = alert.job or 'police'
    assert(TYPES[job], "job must be 'police' or 'ambulance'")

    local done, answer = Bridge.call('dispatch', scripts, alert, job)
    return done and answer ~= false
end
