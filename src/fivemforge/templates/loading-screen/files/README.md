# {{title}}

A freeway at night, in seven looks: `fivemforge ui wear noir --into <this folder>` changes it.

The look `signs` hangs it over the road. The big sign shows your server, the message board how far it still is to the city and what the game is doing, the blue sign gives tips. Music plays, with a pause button and a volume that is remembered. When the player stands in the city, the screen fades out by itself.

## Install

1. Put the folder into `resources` and `ensure {{name}}` into `server.cfg`.
2. Remove the loading screen you have now: a player sees only one.
3. Optional: `setr sv_showBusySpinnerOnLoadingScreen false` in `server.cfg` hides the small spinner the game draws on top.

## Change it

| What | Where |
|---|---|
| Name, contact, city, a colour of your own, start volume | `web/config.js` |
| Tips and all other texts | `locales/`; a new language is one more file and its name under `languages` in `web/config.js` |
| Background | a picture or video in `web/`, its name in `web/config.js` and in `files` of `fxmanifest.lua` |
| Music | files in `web/music/`, named under `tracks` in `web/config.js`; with more than one a button for the next track appears |

Keep the folder small: a player downloads it before the first picture is on the screen. Some megabytes are fine, a video of 200 MB is not. FiveM plays mp3, ogg, m4a and wav, and videos as webm or as mp4 with H.264.

"Night Drive" and the picture were made for this resource and may be used with it freely.

## When it closes

`client.lua` closes the screen when the game or ESX, QBCore, Qbox or ox_core reports that the player is there, and in any case one minute after the session has started. A character selection that closes the screen itself keeps working.
