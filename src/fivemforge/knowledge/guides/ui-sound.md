---
title: Sound in a page
summary: Clicks and signals without files, volume, and when to use the sounds of the game instead
group: ui
keywords: ui sound, click sound, notification sound, sound effect, web audio, AudioContext, PlaySoundFrontend, volume, mute, autoplay, music in a page
---
```js
import { sound, SOUNDS } from "./kit/sound.js";
sound("success");
SOUNDS.stamp = [[140, 60, 0.08, 0, "square", 0.05]];   // your own: from, to, seconds, begins after, wave, loudness
```

The kit has `click`, `tick`, `open`, `close`, `success`, `error`, `notify`, `coin`, `lock`. The browser makes them out of tones: no files, no licence, no wait. The player's switch for sound in the settings makes a page silent.

- A sound confirms what the player did, or calls when they look away. Not every hover, not every message.
- Quiet: 0.03 to 0.06 of full loudness. The game, voices and radio go on.
- Three of the same kind in a second are one too many.

## Files

`new Audio("sounds/bell.ogg")` works for ogg, mp3, wav, opus and flac. List them in `files`, set `volume`, and stop them when the page closes: a hidden page goes on playing. Give music a volume in your own settings.

## Sounds of the game

`PlaySoundFrontend(-1, 'SELECT', 'HUD_FRONTEND_DEFAULT_SOUNDSET', true)` in the client script plays what the menus of the game play and needs no page. For a sound that others hear, at a place in the world: `fivemforge guide audio`.

`fivemforge ui` proves which sound a step plays (`{"sound": "success"}` in a scenario), not how it sounds.
