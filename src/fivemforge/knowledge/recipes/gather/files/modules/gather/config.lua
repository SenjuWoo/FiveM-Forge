Config = Config or {}

-- One entry for each thing to gather; the modules mining and forestry add theirs in their own files. An example:
--   Config.Gather.list.herbs = {
--       label = 'Pick herbs',                  what the key says
--       spots = { vector3(...), ... },
--       radius = 2.0,
--       tool = false,                          an item, or false
--       seconds = 5,
--       anim = { dict = 'amb@world_human_gardener_plant@male@base', clip = 'base', flag = 1 },
--       blip = { sprite = 469, colour = 2, label = 'Herbs' },     at the first spot; left out: no blip
--   }
Config.Gather = { list = {}, yield = {} }
