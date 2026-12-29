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
| only own stations on the wheel | `--only` with `radio new` |
| what a server adds and how much room is left | `fivemforge audio radio list resources` |

## Order

- `--order programme` (the default): two songs, then a break with talk or adverts and a jingle, round and round. All players hear the same second, because the client script starts the list on the clock of the server.
- `--order shuffle`: the game chooses, as for its own stations. Each kind of track gets its own list, and two cars play different songs.

`wheel` in `radio.json` is the place on the wheel. The stations of the game have 1000 to 22000; a higher number stands later.

## Limits

- The game has 96 places for stations and fills most of them itself. Up to 8 added stations on a whole server are safe; more than 11 are reported to crash or to be missing. `fivemforge check resources` counts them.
- The wheel shows the name of the station without a picture.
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
| no station at all | the list is not called `radio_stations_dlc`; the .rel files are not in `files {}`; players did not reconnect |
| it is there, without a name or with RADIO_... as its name | no `AddTextEntry` with exactly this name |
| natives do not find it | RadioName is compared in capitals |
| it is there and silent | an empty track list, a bank that is missing, a folder name that another resource uses too |
| title of another song | two radio resources use the same numbers; make one of them again |

What only the game can show: sit in a car, choose the station, wait for the next song and its title; with a second player compare the second of the song.
