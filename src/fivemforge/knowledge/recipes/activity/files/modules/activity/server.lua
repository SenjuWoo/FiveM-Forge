-- Tells other modules that a player did something. What gives points for it, such as skills or daily tasks, listens here.
--   Activity.offer('fishing')               once, at the start: this resource has that activity
--   Activity.done(src, 'fishing', 3)        a player did it three times
--   Activity.on(function(src, kind, amount) end)
-- Other resources hear the server event {{name}}:activity with the same values, and may send it to report something of theirs. No client can.
Activity = {}

local listeners = {} ---@type fun(src: integer, kind: string, amount: integer)[]
local offered = {} ---@type table<string, true>

---@param kind string
function Activity.offer(kind) offered[kind] = true end

---Whether something in this resource can lead to that activity; 'any' stands for all of them.
---@param kind string
---@return boolean
function Activity.exists(kind) return kind == 'any' or offered[kind] == true end

---@param fn fun(src: integer, kind: string, amount: integer)
function Activity.on(fn) listeners[#listeners + 1] = fn end

---@param src integer
---@param kind string
---@param amount integer?
function Activity.done(src, kind, amount)
    TriggerEvent('{{name}}:activity', src, kind, amount or 1)
end

AddEventHandler('{{name}}:activity', function(src, kind, amount)
    for _, fn in ipairs(listeners) do fn(src, kind, amount) end
end)
