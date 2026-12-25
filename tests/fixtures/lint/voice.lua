--@ VOICE-MUMBLE bad client.lua enhanced
RegisterCommand('tune', function(_, args)
  MumbleSetVoiceTarget(1) --!
  MumbleSetSubmixForServerId(tonumber(args[1]), 0) --!
end, false)
--@ VOICE-MUMBLE good client.lua enhanced
RegisterCommand('talking', function() print(MumbleIsPlayerTalking(PlayerId()), NetworkIsPlayerTalking(PlayerId())) end, false)
--@ VOICE-MUMBLE good client.lua
RegisterCommand('tune', function() MumbleSetVoiceTarget(1) end, false)
--@ VOICE-MUMBLE good server.lua enhanced
if CreateVoiceChannel then return end
RegisterCommand('mute', function(_, args) MumbleSetPlayerMuted(tonumber(args[1]), true) end, true)

--@ NATIVE-ENHANCED bad server.lua
RegisterCommand('open', function() print(CreateVoiceChannel(0, 0.0)) end, true) --!
--@ NATIVE-ENHANCED good server.lua
if not CreateVoiceChannel then return end
RegisterCommand('close', function(_, args) DeleteVoiceChannel(tonumber(args[1])) end, true)
