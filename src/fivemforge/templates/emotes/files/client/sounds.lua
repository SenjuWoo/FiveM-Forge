-- The sounds lines of config/shared.lua. In an emote for two only the first player's clip carries them, so nothing is heard twice.
for _, emote in ipairs(Config.Emotes) do
    if emote.sounds and emote.dict then Cues.add(emote.dict, emote.clip, emote.sounds) end
end
