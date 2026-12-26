Config = {
    Locale = 'en',
    Command = 'scene', -- /scene cuffing starts with players near, /scene cuffing alone with NPCs, /scene stop ends
--@if who=ace
    Restricted = true, -- add_ace group.admin command.scene allow
--@else
    Restricted = false, -- true: only who has the ace command.scene
--@end
    CancelKey = 'X', -- first setting only: players change keys in the game's own key settings
    AcceptKey = 'Y',
    AskSeconds = 10, -- how long somebody can agree to take a role
    Reach = 4.0, -- metres from the one who starts within which players are asked
    Range = 60.0, -- metres within which others see the props and NPCs and hear the sounds
    LoadMs = 1500, -- time for everybody to load the animations before the first second
    Sounds = '{{sounds}}', -- the resource with the sounds
}
