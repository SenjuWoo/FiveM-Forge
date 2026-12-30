---
title: Radio stations on the wheel
summary: An own station on the radio wheel of every car, from a folder of songs, talk, adverts and jingles; order, titles, limits, and why a station is silent or missing
group: audio
keywords: radio station, radio wheel, own station, custom radio, car radio, native radio, radio_stations_dlc, RadioStationSettings, RadioStationTrackList, trackid, ForceMusicTrackList, SetVehRadioStation, SetRadioStationIsVisible, AddTextEntry, jingle, advert, talk show, dj, programme
runs: no
---
## Which radio

| You want | Way |
|---|---|
| a station you choose in the car like the stations of the game, no menu, no page | this guide: `fivemforge audio radio new` |
| the station in a shop, a club or from a music box | `fivemforge new speakers <name>`, `guide place-sounds#a-radio-at-a-place` |
| players type a link, or a web stream plays | a page: `fivemforge new radio <name>` |
| more than about an hour of music | a page as well: a station of the wheel is downloaded whole before the first join, 2.9 MB for each minute of stereo |
| a radio to talk to each other | `fivemforge new radio-voice <name>` |

## Make one

```
music/            songs: mp3, ogg, flac, wav, m4a
  talk/           a DJ, a show, news
  ads/            adverts
  jingles/        short station calls
```

```
fivemforge audio radio new resources/night_fm ./music --label "Night Drive FM" --genre rock
fivemforge check resources/night_fm
```

Then `ensure night_fm` in server.cfg. The forge brings every file to the loudness of the game's own stations (songs there measure about -9 LUFS, talk about -11; the default here is -10), cuts silence off the ends, writes stereo at 48 kHz, reads every bank back and follows the station from the wheel to the samples. Look once at the picture it names: a flat line is silence.

Titles and artists come from the tags of the files, else from names like `Artist - Title.mp3`. Change them in `radio.json`, then `fivemforge audio radio update resources/night_fm`.

| Do | Command |
|---|---|
| more songs | `fivemforge audio radio add resources/night_fm new.mp3` |
| a file that is no song | `fivemforge audio radio add resources/night_fm spot.wav --as advert` |
| take a song out | `fivemforge audio radio remove resources/night_fm "North Star"` |
| a second station in the same resource | `fivemforge audio radio new resources/night_fm ./jazz --label "Blue Room"` |
| a talk show, a DJ, an advert from a text | `fivemforge audio radio talk resources/night_fm show.txt` |
| a picture on the wheel | `fivemforge audio radio icon resources/night_fm logo.png` |
| only own stations on the wheel | `--only` with `radio new` |
| what a server adds and how much room is left | `fivemforge audio radio list resources` |

## A web stream on the wheel

A station of the wheel plays files only. For a stream, or for a list that changes, take a silent station as the place on the wheel, and a page that plays while a driver has it on:

```
fivemforge audio radio new resources/web_fm --silent --label "Web FM"
fivemforge new radio web_radio --set wheel=RADIO_WEB_FM
```

Then the address of the stream in `config/shared.lua` of `web_radio`. The page fades with distance and has its own volume; the radio slider of the game does not reach it.

## Order

- `--order programme` (the default): two songs, then a break with talk or adverts and a jingle, round and round. All players hear the same second, because the client script starts the list on the clock of the server.
- `--order shuffle`: the game chooses, as for its own stations. Each kind of track gets its own list, and two cars play different songs.

`wheel` in `radio.json` is the place on the wheel. The stations of the game have 1000 to 22000; a higher number stands later.

## Talk from text

One line for each thing that is said. A voice is described once, in brackets behind the name:

```
title: Good Night, Los Santos
Anna (calm young woman, late night radio): Good evening. You are awake, so am I.
Ben (grumpy old mechanic, rough voice): Is this thing on?
Anna: (laughs) It is on, Ben.
[pause 1.5]
[door_slam.wav]
Ben: That was not me.
```

`fivemforge audio radio talk resources/night_fm show.txt` speaks it with a voice model on this computer, one voice for each name, sets short gaps, writes `Good Night, Los Santos.wav` beside the text and puts it into the programme. `--as advert` or `--as jingle` for those. The same title replaces the old piece. A resource that does not exist yet becomes a new station, called like the title or `--label`; music can follow with `radio add`.

Little graphics memory? `--engine kokoro` is a small model with ready voices: it takes one for a man or a woman from the words in brackets, or the one you name (`af_heart`).

**No voice model?** Recordings do the same: a folder named like the text, `show/01.wav`, `show/02.wav`, numbered like the spoken lines. They are cut, levelled and put together. Recordings and voices can be mixed, so one bad line is replaced by your own.

Short pieces between songs are heard; ten minutes of talk in one go are not.

## The picture on the wheel

`fivemforge audio radio icon resources/night_fm logo.png` adds a picture for the station: square, shown at 128 pixels, best a simple shape with a clear edge. `--remove` takes it away.

The wheel is part of `hud.gfx`, and its pictures lie in `hud.ytd`. The forge copies both out of your own game, adds the picture and lets the resource stream them; they are files of the game and stay on your server. If another resource of the server streams a `hud.gfx` already, that one gets the picture and is kept as `hud.gfx.before-forge`: the game takes only one.

- After an update of the game run it again. `check` says when the copy is from another build (`AUDIO-WHEEL`).
- For GTA V Legacy. Read back and compared, **not seen in a game yet**. If the display is broken after it: `--remove`.

## Limits

- The game has 96 places for stations and fills most of them itself. Up to 8 added stations on a whole server are safe; more than 11 are reported to crash or to be missing. `fivemforge check resources` counts them.
- Without `radio icon` the wheel shows the name of the station and no picture.
- A change needs `ensure` and players who reconnect: a bank that is loaded stays as it was.
- A page can play what a player picks. A station cannot: its songs are files of the resource.

## How it hangs together

`radio_stations_dlc` (a RadioStationList, the only name the game looks for) names the RadioStationSettings; these name RadioStationTrackLists by category (0 adverts, 1 jingles, 2 music, 5 DJ); a track is a StreamingSound with a left and a right SimpleSound; both point into an `.awc` whose first channel carries a `trackid` marker. The wheel shows the text entry with the station's name, a song the entries `<trackid>S` and `<trackid>A`.

```lua
-- client: what data/radio.lua and client/main.lua of the resource do
AddTextEntry('RADIO_NIGHT_DRIVE_FM', 'Night Drive FM')
AddTextEntry('8929000S', 'North Star') -- title of the track with this trackid
AddTextEntry('8929000A', 'The Gate')   -- its artist
ForceMusicTrackList('RADIO_NIGHT_DRIVE_FM', 'night_fm_night_drive_fm_programme', GetNetworkTimeAccurate())
SetRadioStationIsVisible('RADIO_01_CLASS_ROCK', false) -- take one of the game's own off the wheel
SetVehRadioStation(vehicle, 'RADIO_NIGHT_DRIVE_FM')    -- tune a car
```

## Silent, missing, wrong

`fivemforge audio check <resource>` follows each station to its waves and names the missing link.

| You see | Reason |
|---|---|
| there on GTA V Legacy, not on Enhanced | reported there: sound banks of resources do not load. A page plays on both: `fivemforge new radio` |
| no station at all | the list is not called `radio_stations_dlc`; the .rel files are not in `files {}`; players did not reconnect |
| it is there, without a name or with RADIO_... as its name | no `AddTextEntry` with exactly this name |
| natives do not find it | RadioName is compared in capitals |
| it is there and silent | an empty track list, a bank that is missing, a folder name that another resource uses too |
| title of another song | two radio resources use the same numbers; make one of them again |

What only the game can show: sit in a car, choose the station, wait for the next song and its title; with a second player compare the second of the song.
