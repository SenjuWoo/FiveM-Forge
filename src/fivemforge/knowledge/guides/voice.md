---
title: Voice chat, radio and calls
summary: pma-voice on Legacy and the server's own voice on Enhanced: setup, radio channels, phone calls, talking range, muting, and why nobody hears anybody
runs: yes
group: audio
keywords: voice, voip, voice chat, pma-voice, pma, mumble, radio, walkie talkie, frequency, radio channel, phone call, proximity, whisper, shout, megaphone, mute, talk key, CreateVoiceChannel, sv_voiceChat, voice_useNativeAudio, submix
---
| | FiveM for GTA V Legacy | FiveM for GTA V Enhanced |
|---|---|---|
| Who carries the voice | Mumble inside the server; clients steer it | the server; server scripts steer it |
| Resource | `pma-voice` | none needed for the basics; no standard resource yet |
| Radio and calls | exports of pma-voice | voice channels, six natives |
| Radio effect on a voice | yes, a submix | no: reported to crash the clients |
| Volume of one player | yes | no |

`fivemforge new radio-voice <name>` makes a radio for both: channels by job and grade, a radio item, menu, animation, HUD state, calls and muting. A phone script brings its own calls. Checked against the source of pma-voice 7.0.1 and the FiveM voice page, December 2026.

## Setup on Legacy

```
setr voice_useNativeAudio true
setr voice_useSendingRangeOnly true
setr voice_enableRadioAnim 1
ensure pma-voice
```

- One audio mode only: `voice_useNativeAudio`, `voice_use3dAudio` or `voice_use2dAudio`. Native audio is the one with radio effects; with none set, pma-voice switches it on by itself.
- `setr voice_useSendingRangeOnly true`, although pma-voice prints at every start that `false` is recommended. `MumbleSetTalkerProximity` sets how far you are heard and how far you hear. With `false` or without the line the smaller of both counts: somebody who whispers hears nobody beyond a whisper, and a shout or a megaphone reaches only people who shout themselves. With `true` the range of the speaker counts alone. The price: a cheater's own game can claim a larger range. Read in the source of FiveM on 1 January 2027, not tried with two people.
- No second voice system beside it: switch the voice chat of vMenu off. No other script may call `NetworkSetTalkerProximity`, `MumbleSetTalkerProximity`, `MumbleSetAudioInputDistance`, `MumbleSetAudioOutputDistance` or `NetworkSetVoiceActive`.
- `voice_defaultRadio LMENU`, `voice_defaultCycle F11`, `voice_defaultVoiceMode 2`, `voice_defaultRadioVolume 30` and `voice_defaultCallVolume 60` are defaults for new players. Whoever has played before keeps its own keys and volumes.
- Volumes go from 1 to 100, not from 0 to 1.
- Take the default branch from GitHub. The newest release there is from 2022.

- `setr sv_stateBagStrictMode true` does not go with it: the client of pma-voice writes `proximity`, `radioActive` and the volumes into the state of the player, and the server then drops these writes. Scripts and HUDs that read them get old values. `fivemforge check <server>` says so (CFG-STRICT).

## pma-voice from your scripts

Server:

| Call | Does |
|---|---|
| `exports['pma-voice']:setPlayerRadio(src, n)` | tunes in, 0 leaves |
| `:addChannelCheck(n, function(src) return allowed end)` | the only lock a radio channel has. It must answer at once, without a `Wait` |
| `:getPlayersInRadioChannel(n)` | table with server ids as keys |
| `:setPlayerCall(src, n)` | telephone: everybody with the same number hears each other, 0 hangs up |
| `MumbleSetPlayerMuted(src, true)` | a native: this player reaches nobody. `/muteply <id> <seconds>` does it by hand, with the ACE `command.muteply` |

Client: `setRadioChannel(n)`, `setCallChannel(n)`, `setRadioVolume(1-100)`, `setCallVolume(1-100)`, `overrideProximityRange(metres, disableCycle)`, `clearProximityOverride()`, `toggleMutePlayer(serverId)` for the own ears only.

State of a player: `radioChannel`, `callChannel`, `proximity` with `index`, `distance` and `mode`, `radioActive`. Events on the client: `pma-voice:radioActive (bool)`, `pma-voice:setTalkingMode (index)`.

```lua
-- server
local POLICE <const> = 1

local function guard()
    exports['pma-voice']:addChannelCheck(POLICE, function(src)
        return IsPlayerAceAllowed(src, 'radio.police') and true or false
    end)
end

if GetResourceState('pma-voice') == 'started' then guard() end
AddEventHandler('onServerResourceStart', function(resource)
    if resource == 'pma-voice' then guard() end -- it forgets the checks when it restarts
end)
```

Three holes to know:

- A client may ask for every radio channel by itself. A channel without a check is open, whatever your radio menu shows. There is no check for "all channels": loop over the numbers you use.
- Calls have no check at all: a cheater who knows the number listens. Use large random numbers, never the phone number.
- The checks go when your resource stops, and the players stay in the channel: set them to 0 in `onResourceStop`.

## Range: whisper, shout, megaphone

On Legacy the client sets its own range:

```lua
-- client
local on = false
RegisterCommand('megaphone', function()
    on = not on
    if on then
        exports['pma-voice']:overrideProximityRange(60.0, true)
    else
        exports['pma-voice']:clearProximityOverride()
    end
end, false)
```

On Enhanced the server does: `SetPlayerVoiceProximityRange(src, 60.0)`. It cannot reach farther than the distance the channel was made with.

## Setup on Enhanced

```
set sv_voiceChat true
voice_internal
```

Then a script has to make the channels for the normal voice, for radios and for calls. `new radio-voice` does that. Leave `sv_mumble` off: it keeps old Mumble scripts alive, and with it every client can listen to every channel. All Mumble natives are deprecated there; `fivemforge check <path> --edition enhanced` names them.

| Native, all on the server | Rule |
|---|---|
| `CreateVoiceChannel(mode, distance)` | 0 flat: heard everywhere, distance must be `0.0`. 1 spatial: heard within the distance. 3 the same, and it deletes itself when empty. Returns the id, `65535` when it failed |
| `AddPlayerToVoiceChannel(id, src)` | a player can be in several. Adding again clears mute and deaf |
| `SetPlayerMutedInVoiceChannel(id, src, muted)` | hears, is not heard |
| `SetPlayerDeafInVoiceChannel(id, src, deaf)` | is heard, does not hear |
| `RemovePlayerFromVoiceChannel(id, src)`, `DeleteVoiceChannel(id)` | whoever leaves the server leaves all channels |

```lua
-- server
if not CreateVoiceChannel then return end -- Legacy

local radio = CreateVoiceChannel(0, 0.0)
if radio == 65535 then return print('no voice channel left') end

RegisterCommand('radio_join', function(src)
    if src == 0 then return end
    AddPlayerToVoiceChannel(radio, src)
    SetPlayerMutedInVoiceChannel(radio, src, true) -- after every add, or the microphone is open all the time
end, true)

RegisterNetEvent('myradio:talk', function(on)
    SetPlayerMutedInVoiceChannel(radio, source, on ~= true)
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then DeleteVoiceChannel(radio) end -- a channel outlives its script
end)
```

- Normal voice: one spatial channel for each routing bucket. Change it in `onPlayerBucketChange`, which passes the player as text.
- Adding a player in the moment it joins is reported to get lost. Let the client say that it is ready.
- A separate voice server is experimental: `voice_external_host` and `voice_external_connect`.

## Nobody hears anybody

1. The settings of the player: voice chat on, the right microphone, push to talk or voice activation. Ask two people, not one.
2. Legacy: is `pma-voice` started, without a second voice script? `fivemforge survey <server>` lists what runs.
3. Enhanced: `sv_voiceChat true`, `voice_internal`, and a script that puts players into a channel.
4. Only the radio is silent: `voice_enableRadios 1`; the item, the job and the duty; the state `disableRadio`: anything but 0 means that a script switched the radio off, for cuffs or death.
5. Shouting or a megaphone changes nothing: `voice_useSendingRangeOnly` is not `true`.
6. Heard only close up or too far: look at `LocalPlayer.state.proximity`. With native audio pma-voice sends the voice to everybody within three times that distance.
7. Some players only: they are in another routing bucket, or in a call channel nobody took them out of.

## Test it

In the simulator pma-voice is a stand-in you write (`Sim.new{ stubs = ... }`), and on Enhanced `p:hears(other)` follows the rules of the channels: `fivemforge guide test-api#voice`. The sound itself needs two people in the game.
