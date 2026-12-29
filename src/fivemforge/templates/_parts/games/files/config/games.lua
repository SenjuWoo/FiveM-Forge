-- The games and what the server believes. A score above  head + perSecond * seconds of the round  is not counted:
-- nobody reaches it by playing, so make it larger only when you make a game easier.
Config.Kept = 100 -- places in a list of records

-- icon: a name from web/kit/icons.js (`fivemforge ui icons <word>` finds more). The name and the one line of help are in locales/
---@type table<string, { order: integer, icon: string, head: integer?, perSecond: integer? }> without numbers: the server decides every move
Config.Games = {
--@if game=snake,all
    snake = { order = 1, icon = 'route', head = 60, perSecond = 30 },
--@end
--@if game=runner,all
    runner = { order = 2, icon = 'run', head = 100, perSecond = 80 },
--@end
--@if game=blocks,all
    blocks = { order = 3, icon = 'stack-2', head = 1200, perSecond = 250 },
--@end
--@if game=match,all
    match = { order = 4, icon = 'diamond', head = 1000, perSecond = 250 },
--@end
--@if game=cards,all
    cards = { order = 5, icon = 'play-card' },
--@end
--@if game=racer,all
    racer = { order = 6, icon = 'car-suv', head = 200, perSecond = 100 },
--@end
--@if game=shooter,all
    shooter = { order = 7, icon = 'rocket', head = 500, perSecond = 130 },
--@end
--@if game=quiz,all
    quiz = { order = 8, icon = 'help-circle' },
--@end
}
--@if game=all
Config.First = 'snake' -- shown when the game is opened for the first time
--@else
Config.First = '{{game}}'
--@end
