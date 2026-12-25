-- Loaded on the server only: players never see these values.
Config.Cooldown = 30 -- minutes before the same character can use the same point again
--@if example=full
Config.SearchTime = 8 -- seconds a search takes
--@end

--@if framework=standalone
Config.Reward = {
    weapon = 'WEAPON_FLASHLIGHT',
    armour = 50, -- 0 to 100
}
--@else
Config.Reward = {
    cash = 250,
    items = {
        { name = 'bandage', count = 2 },
    },
}
--@end
