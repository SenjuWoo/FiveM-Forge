---
title: Make an animation, give it sound, build a scene
summary: An animation of your own from words, from Blender, Mixamo or a capture; sounds that fit the movement; scenes with several people
group: people
keywords: make an animation, custom emote, own emote, own animation, mixamo, fbx, bvh, glb, blender animation, motion capture, t-pose, retarget, sound in step, cue, roleplay scene, timeline, cutscene of my own, clip edit, mirror animation, shorten animation
---
## Start

1. Look first whether the game has it: `fivemforge anim play drink coffee`. It has more than 100,000 clips.
2. Nearly right? Change it: `fivemforge anim edit "dictionary:clip" --do "cut 0 1.5; mirror" --dict me@emotes_01 --out resources/my_emotes`.
3. Not there? From words (below), or from a file of another program (below).
4. Look at the strip of pictures the command writes, then at the film: `fivemforge anim preview <name> --out look.mp4`.
5. Into the menu: `fivemforge guide animations#emote-menus`.

## An animation from words

`fivemforge anim make` lists 30 ready motions (drink, salute, surrender, cpr, hug ...). Take one, or change it; `--show` prints its description with every word you can use:

```
fivemforge anim make drink --show > drink.json
fivemforge anim make drink.json --dict me@emotes_01 --out resources/my_emotes
```

A motion is a list of keys: `at` a second, the ped has a pose. A key names only what changes: `right_hand` and `left_hand` (`to` a place such as `mouth`, `hip`, `other.right_hand`, or metres to the right, in front and up; `palm`, `fingers`, `elbow` say where they look), `right_fingers` (`fist`, `grip`, `point` ...), `bend`, `lean`, `turn`, `hips`, `head`, `left_foot`, or a whole `pose` such as `kneel`. `partner` is a second ped with keys of its own. `cues` are the sounds with their second. The command solves arms and legs within human joints, names what it could not reach, writes the .ycd, reads it back, draws a strip and prints the line for the emote menu.

What makes it look alive: a small move the other way before a big one (0.15 s), the body goes before the hand, nothing stops everywhere at once, holds breathe. Under 0.25 s between far poses looks like a jump. **Look at the strip**, then at `anim preview <name> --out look.mp4`.

`anim edit` works on clips of the game too: `cut`, `speed`, `length`, `reverse`, `mirror`, `hold`, `repeat`, `loop`; several clips are joined; `--upper` puts one clip's upper body on another's legs, such as waving while walking.

## Sounds in step

```
fivemforge anim timing "anim@mp_player_intcelebrationmale@slow_clap:slow_clap"
fivemforge anim preview "anim@mp_player_intcelebrationmale@slow_clap:slow_clap" --sound clap@1.27 --out look.mp4
```

`timing` finds the moments in the motion itself: feet that land, hands that meet or touch the body, blows that stop. It prints them as a line, `sounds = { { at = 0.160, name = 'clap' } }`: `at` is the share of the clip, so it stays right when the clip repeats, runs slower, or somebody arrives in the middle.

- `fivemforge recipe emote-sounds --into <resource>` plays them beside any emote menu; `new emotes <name> --set sounds=<resource>` has them in its own list.
- Every client reads `GetEntityAnimCurrentTime` of the peds near it and plays the sound itself. Nothing goes over the network, and each player hears it when that player sees it.
- `Wait(800)` after `TaskPlayAnim` is the wrong way: blending, loading and lag move the clip, the wait does not move with it.
- The sounds: `fivemforge guide audio#sounds-that-do-not-exist-yet`.

## Own animations from other programs

`anim convert` takes fbx, bvh, glb and blend files: Mixamo, Unreal, Biped, VRM, Rigify, SMPL and CMU skeletons are recognised by bone names, others get `--map L.hand=wrist_02`. It moves the poses onto the ped's skeleton, sets the feet on the ground, writes the .ycd, reads it back and draws a strip of pictures. **Look at the strip**: arms through the body come from a very different build of the source figure.

| Option | When |
|---|---|
| `--loop` | dances, idles: the end runs into the beginning |
| `--move` | the figure really goes somewhere; without it the ped stays on its spot |
| `--from 2 --to 9` | cut |
| `--turn 90`, `--floor` | it looks the wrong way; it jumps or climbs |

For Mixamo download "FBX Binary", "Without Skin", 30 frames.

- The file name is the dictionary name, on the whole server: `me@dances_01`, never `dance.ycd`. The same name as a dictionary of the game replaces it for all.
- Fingers move only when the source has fingers. Faces are not converted.
- A changed .ycd is loaded again only when nobody has the old one: join again if you see the old one.
- GTA V Enhanced reads the same .ycd files.

## A scene on one timeline

`fivemforge new roleplay-scene <name>` plays `config/scenes.lua`: each scene has roles with their places and steps with their second. A step can start an animation, hang a prop into a hand, play a sound, show a line, move the camera. The server asks the players near and gives the roles nobody takes to NPCs; death, leaving or a key ends it for all and gives everything back. Build one like this: `anim play` or `anim make` for each role, `anim timing` for the seconds of the sounds, `audio make` and `audio say`, then the steps.
