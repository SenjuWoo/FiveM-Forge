-- What can be made at which bench. Only the server reads this file.
--   needs: who may (modules/conditions), for example { skill = { crafting = 3 } } or { job = 'mechanic' }
Config.Crafting.recipes = {
    workbench = {
        { id = 'iron_bar', label = 'Iron bar', from = { iron_ore = 2, coal = 1 }, gives = { items = { iron_bar = 1 } }, seconds = 5 },
        { id = 'lockpick', label = 'Lockpick', from = { iron_bar = 1 }, gives = { items = { lockpick = 2 } }, seconds = 4 },
        { id = 'axe', label = 'Axe', from = { iron_bar = 2, wood_log = 1 }, gives = { items = { axe = 1 } }, seconds = 8 },
    },
}
Config.Crafting.most = 10 -- pieces in one go
Config.Crafting.anim = { dict = 'mini@repair', clip = 'fixing_a_ped', flag = 1 }
