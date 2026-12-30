# audio

- **An own station on the radio wheel of every car:** `audio radio new resources/night_fm ./music --label "Night FM"`, then `add`, `remove`, `update`, `list`. Songs, and folders called talk, ads and jingles; titles and artists; one programme for all players or shuffled by the game; the loudness of the game's own stations; read back and followed from the wheel to the samples. Guide `radio-stations`.
- **A talk show, a DJ or an advert from a text:** `audio radio talk resources/night_fm show.txt`. One line for each thing that is said, a voice described behind each name; spoken by a voice model on the computer or put together from recordings.
- **A picture on the radio wheel:** `audio radio icon resources/night_fm logo.png`, made in a copy of the person's own game files, and taken away with `--remove`. Not seen in a game yet.
- **Interiors that sound like one:** `audio room resources/my_mlo` gives each room its echo and writes the file that says which way sound takes through the doors.
- **Sounds that belong to a place:** `audio zone` (an area) and `audio emitter` (a point): always, now and then, or only at night, played by the game without a script. List, replace, `--remove`.
- **Own siren tones for a car:** `audio siren resources/patrol slow.wav fast.wav horn.wav`; engine, doors and the tones that were not given stay.
- **A radio in a shop, a club with a DJ, a music box:** `new speakers`, with stations of the game or own ones.
- **A web stream on the wheel:** `audio radio new resources/web_fm --silent --label "Web FM"` is a place on the wheel, `new radio <name> --set wheel=RADIO_WEB_FM` the page that plays there. The radio player also sounds dull through walls and car doors now.
- `audio play <anything>` prints the lines a script needs; `audio extract` gives sounds of a resource or of the own game as .wav.
- `audio check` follows zones, rooms and sirens as it does stations; `check` finds an interior that was moved or got other rooms after its sound was made.
- Bright sounds that suffer from the game's 4-bit coding are named with a remedy: `--pcm` stores them without it.
- Guide `place-sounds`; siren sound in `sirens-liveries`.
- `check` knows radio stations: a link that is missing, names the game does not find, no text for the wheel, too many stations on one server, very large downloads, and a settings file mounted as sounds, which is reported to crash.
- `audio info` reads banks with two channels, and takes a resource or a folder.
- Banks of the game that say they were encrypted can be written again; names of stations keep their capitals.
- A search for names of the game that looks for one kind is three times as fast; an empty search in an archive says what is near.
