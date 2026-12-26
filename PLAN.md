# Plan

Open work only. What is done stands in `CHANGELOG.md` and in git.

## Now: 0.7.0, sounds and animations for roleplay

Branch `wip/0.7.0-sounds-motions` (local only). Working notes and helper scripts for this machine: `.forge/handoff-0.7.0/HANDOFF.md` (not in git).

**The request.** "Can you make sure the forge also help ai to make any type of sounds for roleplay scenes or like animations like intergrade sounds or time them right or also make animations to make custom emotes ect. Like anything to help out any ideas". Added on 2026-12-26: "As for audio gen I also want more of my local audio gen models rather than synthesize."

**What that means for the sounds.** Local models make the sound, the synthesizer in `audio/synth.py` is what is used when no model is there (the forge is public and has no dependencies, so the fallback stays). This is not built yet: today `audio make` only synthesizes.

### Written, runs, has no tests

| File | What it does | Seen so far |
|---|---|---|
| `audio/synth.py`, `knowledge/data/sound_recipes.json` | 143 ready sounds from layers, own descriptions as .json | all 143 render in about 4 s; the seam check over every loop printed nothing above 1.2; nobody has listened to one |
| `audio/effects.py` | 21 steps: cut, pitch, stretch, room, radio, phone, echo, loop and so on, and mixing | 14 of them run once through `audio edit` |
| `audio/look.py` | picture (waveform, frequencies over time), strike times, kind of sound | 18 pictures looked at |
| `audio/wave.py`, `audio/packs.py` | WAV files say who made them and whether they loop; a finished loop is not crossfaded again | run once |
| `commands/audio.py` | new actions `presets`, `make`, `edit`; `info` tells strikes and draws. `length_s` is the length of a sound: `seconds` in an answer is the run time of the command, which used to overwrite it | run by hand |
| `anims/compose.py`, `knowledge/data/ped_motions.json` | poses in words at moments of time become a motion: 12 poses, 30 motions, partner, cues, list of problems | all 30 solve in about 2 s; strips looked at; no command yet, no .ycd written yet |

### Known to be wrong in the motions (seen in the strips or reported by the solver)

- `push_up`, pose `plank`: hips and knees sag, the body is not one line, hands go a little below the ground.
- pose `lie` (`sleep`, partner of `cpr`): the knees stand up instead of lying flat.
- pose `sit_ground`: the knees fall outwards and below the ground instead of standing up; hands 8 cm short.
- `surrender`: the feet slide and go below the ground on the way down. A channel moves from the key that named it last, so feet and hips start at second 0: name them again at 1.0.
- `arms_folded`, `lean_wall`: right wrist and hand up to 9 cm inside the body.
- `hug`: arms stick out instead of going around the partner, up to 9 cm short.
- `cpr`: hands 7 to 10 cm short, the push is hardly visible; wrists of the partner bent by 101 degrees.
- `handshake`: 10 cm short at 1.1 s. `handshake_2` and `high_five_2` report 19 and 13 cm on the way back, when the hand has let go already: probably the target of the partner is still followed; check before changing the solver.
- `point` 9, `hammer` 5 to 7, `search_ground` 16, `knock_door` 2 cm short.
- The strips are small: fingers, palms and the hold on a prop were not judged. The prop models named in the data were not looked up.

### Next steps, in this order

1. **Local models.** AssetForge is the way to them: `assetforge recipes show audio-sfx --json` (MOSS-SoundEffect v2, up to 30 s, several takes, CLAP ranks them) and `audio-voice` (qwen3-tts designs or clones a voice, dia speaks (laughs) (gasps) (screams), kokoro is fast). Both were listed as installed and ready on 2026-12-26; none was run for this work. Jobs need a project: `assetforge init <folder>`, then `assetforge run audio-sfx --json --set prompt="..." --set seconds=1.5 --set format=wav`. Music: `comfy-music` or AssetForge's `music-edit`.
   Proposal: an engine choice on `audio make` with auto, local and synth; auto takes the model when AssetForge answers and says in the result which one made the sound; every ready sound gets a `prompt` and a length; voice-like ones (breath, cough, laugh, scream, moan and so on) go to dia; free text works without a ready sound; loops go through `wave.looped`; every result passes the same `look` (strikes, picture) and loudness step, so timing works alike. Find AssetForge by a probe, never by a path. One job on the graphics card at a time. Make three sounds first and let the person listen before the whole library is made.
2. Repair the motions above, look at each strip again, larger.
3. `anim make <file.json or ready name> --dict --out`: write the .ycd, read it back, print problems and cues; `--show` prints a description to start from.
4. `anim edit` (cut, speed, mirror, reverse, join, upper and lower body from two clips, loop; own files or clips of the game), `anim timing` (footfalls, hands that meet or touch, sudden stops, in seconds and as a share of the clip, with sounds that fit) and `anim preview` (strip over waveform with the cues; mp4 with sound when ffmpeg is there).
5. Play in step: `sounds = {{ at = 0..1, name = '...' }}` in an emote; each client watches near players with `IsEntityPlayingAnim` and `GetEntityAnimCurrentTime` and calls the client export `play(name, ped)` of the sounds resource; no network events. As a shared part for the `emotes` template (both formats) and as a recipe. The simulator lacks `GetEntityAnimCurrentTime` and `GetAnimDuration`: add them in `sim/natives.lua`.
6. Template `roleplay-scene`: one timeline for several players and NPCs with props, sounds, subtitles and camera; the server starts and stops it.
7. Tests for all of it, sections in the guides `audio` and `animations` (the list of `fivemforge guide` must stay below 8 KB, about 8,159 bytes now), routes in `knowledge/intents/` for every new action, `docs/ARCHITECTURE.md`, README, skill.
8. The two lessons in `lesson-inbox/`: "MapDataLoadedNode pool full" in `explain` and `plan`; a `check` rule for a resource that restarts itself.
9. An independent check, the full gate on the committed tree, then push, CI and release 0.7.0 by `docs/RELEASE.md`.

## Other open work

| # | Package | Files | State |
|---|---|---|---|
| N | Test on a real server with a licence key and two game clients | `server`, `live`, `probe` | pending: needs a person with key and game |
| P | `plan` on short requests it was not tuned on: about six of ten of 30 new ones found the right route first (2026-12-26, then added to the tests; measure with new ones) | `knowledge/intents/`, `plan` | pending |

Done means: `python tests/run_tests.py` green on the final tree, `fivemforge doctor` without problems from the installed launcher, every template passing `check` and its specs, every guide command in the docs existing (tested), `QUALITY.md` scored from things that were run.
