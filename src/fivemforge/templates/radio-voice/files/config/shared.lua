-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Item = 'radio' -- what a player needs in the inventory; false: everybody has a radio
Config.Command = 'radio' -- /radio opens it too; false: only the item does

-- Only for GTA V Enhanced. On Legacy these are settings of pma-voice.
Config.Keys = { talk = 'LMENU', range = 'F11' } -- at the start; players change them in the settings of the game

---How far a voice carries. false when another resource does the normal voice on your Enhanced server.
---@type { name: string, metres: number }[]|false
Config.Ranges = {
    { name = 'Whisper', metres = 2.5 },
    { name = 'Normal', metres = 8.0 },
    { name = 'Shouting', metres = 20.0 },
}
Config.StartRange = 2 -- the second one of the list
