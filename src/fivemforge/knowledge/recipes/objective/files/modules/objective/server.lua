-- One card for each player with what to do now.
--   Objective.show(src, { title = 'Night shift', text = 'Drive to the harbour', step = '2 / 5', seconds = 600, bar = 0.4 })
--   Objective.hide(src)
Objective = {}

---@param src integer
---@param card { title: string, text: string, step: string?, seconds: integer?, bar: number? }
function Objective.show(src, card) TriggerClientEvent('{{name}}:objective', src, card) end

---@param src integer
function Objective.hide(src) TriggerClientEvent('{{name}}:objective', src, false) end
