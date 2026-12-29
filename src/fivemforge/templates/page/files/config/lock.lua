-- Five small games for doors, safes, cars and machines:
--   timing    a needle runs round, press when it is in the field
--   pins      feel each pin of a lock into its place
--   code      guess the digits, the lamps say how close it was
--   wires     join each colour with its partner
--   sequence  repeat what the lamps showed
-- From a server script:  if exports['{{name}}']:start(src, 'pins', { level = 3 }) then giveLoot(src) end
-- From a client script:  if exports['{{name}}']:play('timing', { level = 1 }) then ... end     (nothing of value: a client decides)
Config.Level = 2 -- 1 is easy, 5 is hard; used when the call says nothing
Config.Demo = false -- true adds /{{ident}}_demo <game> <level>

-- Seconds a player has, by level.
---@type table<string, integer[]>
Config.Seconds = {
    timing = { 40, 35, 30, 25, 20 },
    pins = { 60, 55, 50, 45, 40 },
    code = { 120, 110, 100, 90, 80 },
    wires = { 30, 26, 22, 18, 15 },
    sequence = { 40, 40, 40, 40, 40 },
}
