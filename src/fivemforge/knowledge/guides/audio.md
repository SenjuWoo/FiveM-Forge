---
title: Sounds and music
summary: Which way for which sound, making sounds and voice lines, own native sounds with 3D distance, gun and engine sounds, music and radio through NUI, silent or endless sounds
group: audio
keywords: sound, audio, make a sound, generate, sound effect, foley, voice line, text to speech, music, radio, song, mp3, ogg, wav, awc, dat54, dat151, PlaySoundFromEntity, PlaySoundFrontend, xsound, interact-sound, 3d sound, sound bank, no sound, gun sound, volume, loop, boombox, car radio, submix
runs: yes
---
## Choose

| You want | Way | Why |
|---|---|---|
| a click, a beep, a success sound for one player | a sound the game has: `fivemforge data sounds pickup` | nothing to load |
| a sound or a spoken line that does not exist yet | `audio make`, `audio say`, below | the models on this computer make it from words |
| a short effect in the world: door, bell, alarm, machine | own native sound: `audio sounds` | the engine does distance, direction, walls and the player's volume settings |
| gunshot of an add-on weapon | `audio gun` | only native sounds follow the trigger, for every player |
| hit of an own blade or club | `audio sounds`, then `recipe hit-sound` | the server hears of the hit and plays it for everyone near |
| engine of a vehicle | `guide engine-sound`, own loops with `audio engine` | the engine mixes it with the revs; turbo, induction, gears, blow-off valve, exhaust pops, startup and shutdown go in the same folder |
| music, web radio, anything over 30 s, a volume slider | NUI: `fivemforge new radio <name>` | a page streams mp3 and ogg, can seek, fade and change volume |
| a station on the radio wheel of every car | `fivemforge audio radio new <resource> <folder with music>`, `guide radio-stations` | the game plays it like its own stations, no page |
| birds, waves, a machine: a sound that belongs to a place | `fivemforge audio zone`, `fivemforge audio emitter`, `guide place-sounds` | the game plays it by itself |
| a radio in a shop, a club with a DJ, a music box | `fivemforge new speakers <name>` | a station of the game or your own, with distance and walls |
| echo in an interior, walls that hold sound back | `fivemforge audio room <interior>` | `guide place-sounds#rooms` |
| siren and horn of a car | `fivemforge audio siren <car> slow.wav fast.wav` | `guide sirens-liveries#siren-sound` |
| podcasts, talk shows, audiobooks | `fivemforge new podcast <name>` | shows and episodes from files or web links; each player picks up where they stopped, speed and skipping |
| an effect inside your own menu page | `new Audio('click.ogg')` in that page | it is there already |
| voices through a radio or telephone | `fivemforge new radio-voice <name>`, `fivemforge guide voice` | pma-voice brings the effect on Legacy; an effect on a voice is reported to crash Enhanced clients |

A web address that players choose reaches every listener's PC, and its owner sees their IP addresses: allow only hosts you name.

## A sound of the game

```lua
-- client
RegisterCommand('beep', function()
    PlaySoundFrontend(-1, 'PICK_UP', 'HUD_FRONTEND_DEFAULT_SOUNDSET', true)
end, false)
```

`fivemforge audio play <name>` prints such lines for any sound, `fivemforge audio extract <sound> <set> --out wav` gives it to you as a file. `-1` means nobody needs to stop it. For a loop take an id and give it back:

```lua
-- client
local id

local function stop()
    if not id then return end
    StopSound(id)
    ReleaseSoundId(id) -- the game has a fixed number of them for all scripts
    id = nil
end

RegisterCommand('timer', function()
    if id then return stop() end
    id = GetSoundId()
    PlaySoundFrontend(id, '5s', 'MP_MISSION_COUNTDOWN_SOUNDSET', true)
    SetTimeout(5000, stop)
end, false)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then stop() end
end)
```

`PlaySoundFromEntity` and `PlaySoundFromCoord` have an argument `isNetwork`. Leave it false and let the server tell the players near by event: then a cheater cannot play sounds for everybody.

## Own native sounds

`fivemforge audio sounds ./wav --out resources/shop_sounds --distance 25` takes wav, ogg, mp3 or flac and writes the whole resource: sample bank, sound definitions, scripts, spec. It makes everything mono (a stereo sound has no place in the world), brings all files to one loudness, shows wave pictures and says what it cut or could not repair.

| File name | Meaning |
|---|---|
| `bell.wav` | the sound `bell` |
| `step_1.wav`, `step_2.wav` | takes of one sound, picked at random |
| `hum_loop.wav` | a loop `hum`; it should end as it began |

Then from any server script:

```lua
exports.shop_sounds:playAt('bell', vec3(25.7, -1347.3, 29.5)) -- everyone near hears it once
exports.shop_sounds:playOn('bell', entity)                     -- it moves along with the entity
exports.shop_sounds:playFor('bell', playerId)                  -- one player, no place
local loop = exports.shop_sounds:loopAt('hum', vec3(25.7, -1347.3, 29.5)) -- loopOn(name, entity) moves along
exports.shop_sounds:stop(loop)
```

`--set bell.distance=80,bell.volume=3` changes one sound; run the same command again after you replaced a file.

Rules the command keeps and hand-made resources break:

- `data_file 'AUDIO_WAVEPACK'` names a **folder**, `'AUDIO_SOUNDDATA'` a file called `x.dat` while the file on disk is `x.dat54.rel`.
- A bank is requested before its first sound and released afterwards. `RequestScriptAudioBank` needs several frames; ask until it answers true.
- Two resources whose bank folders begin with the same 8 letters and hold a file of the same name take each other's sounds.

The game stores sounds with 4 bits for each sample. Dark and natural sounds do not mind; whistles, cymbals and pure electronic tones get a faint hiss. The command names them under `warnings`: write the resource again with `--pcm` (no loss, four times the size), or take the highest tones away with `audio edit <file> --do "muffled 0.3"`.

## Sounds that do not exist yet

```
fivemforge audio presets door          # 143 ready names
fivemforge audio make handcuffs door-knock --takes 3 --out wav
fivemforge audio make "a rusty prison gate slides open" --out wav
fivemforge audio make rain --out wav   # a loop: rain_loop.wav
fivemforge audio say "Dispatch, one in custody." --voice "a tired male officer" --do radio --out wav
fivemforge audio edit wav/door_knock_1.wav --do "cut 0 0.8; muffled 0.6; room hall" --out wav/knock_far.wav
```

- The sound models on this computer come first, through AssetForge: MOSS-SoundEffect for effects and wordless voices, Qwen3-TTS for words. `"Hands up! (gasps) Not another step."` uses both. A model starts slowly: name everything in one call. Results are kept; `--seed 2` gives others.
- Without a model, or with `--engine synth`, a synthesizer makes the ready names (`make clap --show` prints one to change). Own words and `say` need a model.
- Single blows (`door-knock`, a step) begin with the blow, so their second in a scene is the second you give. A repeat after a silence is `cut`; `--seconds` keeps it.
- Say what is heard, how often, and how: "a heavy metal door slams shut once, short echo", not "prison". One event per sound.
- **You cannot hear it.** Read `length_s`, `strikes_at` and the picture: does it strike as often and as early as it should? Then let the person listen.

## Gunshots

`fivemforge audio gun <weapon resource> shot_1.wav shot_2.wav tail.wav` gives an add-on weapon from `weapon new` its own shot; `suppressed.wav` is used with a silencer. Reload, dry fire and shells stay those of the vanilla gun it is made from. Automatic guns repeat the shot at the weapon's own rate, so a recording of **one** shot is what you need.

## Music and radio

`fivemforge new radio car_radio` is a small player for cars, boomboxes and places: the server decides what plays where and since when, every client mixes volume by distance, late comers land in the middle of the song. Behind a wall or a car door it is dull (web streams only quieter).

`fivemforge new podcast talk_show` is a player for one listener: shows and episodes from files in `web/audio/` or web links, kept on each player's PC with where they stopped, their speed, 15 second jumps and the next episode playing when one ends. `fivemforge data radio-stations` lists the game's own station names for `SetVehRadioStation`; `fivemforge audio car <model>` shows which sounds a game car uses.

- Both editions play mp3, ogg, opus, wav, flac, aac and m4a. Only H.265 video fails.
- A file of your own resource cannot be sought in: FiveM sends it whole. Load it with `fetch` into a blob first; the radio and podcast templates do.
- Volume by distance: send the page a number a few times per second, not every frame, and let it fade there.
- `PannerNode` and other Web Audio effects need a server that allows it (CORS); without it the page plays silence. Plain volume always works.
- The game's walls, echo and radio effect do not touch the sound of a page: submixes (`SetAudioSubmixEffectParamInt`) work on voices only. What a page shall sound like, the page has to do.
- **xsound** (MIT) is the usual ready resource: `exports.xsound:PlayUrlPos(name, url, volume, coords, loop)`, `Distance`, `Destroy`. Use it when the server has it; `interact-sound` is its old, simpler sister.
- An own station on the game's radio wheel, chosen like any other, without a page: `fivemforge audio radio new`, `fivemforge guide radio-stations`.

## When it is silent

`fivemforge audio scan <folder-or-file>` ranks broken files, silence, clipping, level outliers, duplicates and loop clicks in loose sounds, NUI folders and AWC streams. Check skipped counts. Use `--full` for every measurement. Only names marked loop, whole WAV loops and bank loop points get seam checks. Listen before matching levels or removing a duplicate that scripts may need.

`fivemforge audio check <resource>` follows every sound from script to sample and names the missing link. After that:

| You see | Reason |
|---|---|
| `RequestScriptAudioBank` stays false | bank name is not `folder/file` without ending, or the `.awc` is missing in `files` |
| it works alone, not on the server | another resource has a sound set or bank of that name |
| only one player hears it | it was started on one client: let the server send it |
| everyone hears it everywhere | `PlaySoundFrontend` was used, or a stereo file |
| it never stops | a loop without `StopSound`; stop it in `onResourceStop` too |
| silent or old after a restart of the resource | join again; reported: audio data is only read then |
| fine on Legacy, not on Enhanced | reported there: warnings that `.dat` files do not exist (harmless), banks that do not load. Keep NUI as a second way |
| mp3 in the page does nothing | the path is wrong, or the file is not in `files`: F8 shows a 404 |

Loudness and distance as a player hears them are only proven in the game; the command proves the samples, the levels and the links.
