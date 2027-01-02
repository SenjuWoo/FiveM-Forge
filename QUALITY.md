# Quality assessment

How good the current version is, scored from things that were run or looked at. Only what holds now stands here; earlier rounds are in git.

Version: 2.6.0
Commit: the one tag `v2.6.0` points to
Date: 2027-01-02
Assessor: the whole suite; 75 cars of the game measured and converted cars held against them; `preflight` from the change to the answer with a stand-in for the server
Verdict: usable-with-gaps
Bar: the best result known today for each row, whoever or whatever makes it. It is no limit: when something better exists, the row is measured against that and its score falls

| Dimension | Score | Evidence |
|---|---|---|
| Look-ups and facts | 4 | compare: 14 guides held against the live official pages; what did not agree was corrected. The voice setting of this version was read in the source of the client |
| Finding the way (`plan`) | 3 | run: 367 of 384 requests find their route first; fresh, unseen short ones about six of ten |
| Scripts, templates, simulator | 4 | run: small models built and repaired jobs with it, all specs green; rules for what a real server does and the simulator did not came out of a live run |
| Finding holes in foreign code | 3 | compare: 217 errors on a large unknown framework, all right; careful readers find about as many again that need the meaning of a game rule |
| Own framework and whole servers | 3 | run: a server with characters, jobs, bank and garage built, checked, backed up and restored; read by the genuine FXServer, without players |
| Maps and interiors | 4 | seen: shops, rooms and doors as pictures, read back; not walked through |
| Vehicles | 4 | compare: glass, lamps and shade of converted cars against 75 cars of the game, pictures of both side by side; not driven in the game |
| Clothing, peds, weapons | 4 | seen: pictures of finished files for both bodies, packed and streamed peds; not seen in motion |
| Sounds and animations | 3 | run: measured for blows, length and hum, drawings of 30 animations looked at; nobody has listened to or played them in the game |
| Test before the upload | 3 | run: `preflight` with a stand-in for FXServer and the questions in the simulator; the whole way with a person is open |
| Agent contract | 4 | run: contract and schema tests over all commands |
| Graphics and optimization | 3 | run: presets and grades checked against the files of the game; the look was computed, never seen |
| Server uploads | 3 | run: uploads on a rented host; merges, deletions and ways back against a local SFTP server; the panel answers are simulated |
| Tests | 4 | run: 2457 tests on Windows with every component, 0 failed, 0 skipped; on GitHub with Python 3.12 to 3.15 on Windows and Ubuntu |

Scores: 1 broken, 2 works in part, 3 works with clear gaps, 4 good with small gaps, 5 matches the bar.

## Weakest points

- Nothing has been seen in a real game client: how clothes fit in motion, glow, sirens, how a car feels, how a generated ped deforms when it walks.
- `plan` picks the wrong first route for about four of ten short requests it was not tuned on. `also_fits` and `search` are the way out.
- No rule names a hole that needs the meaning of a job, a place or a role. `surface` lists the way, a person or an agent has to judge it.

## Not checked

- The game client, a server with a licence key and real players.
- `host push` on a rented host where several people upload at once; the feed, lists and downloads of a live Pterodactyl or Pelican panel.
- The optional engine sound parts and the `podcast` page in the game; interiors changed with `map edit`, and whether a changed ytyp runs beside escrowed models.
- The editor typings of `setup editor` in an editor.

## Next to raise the score

- One evening with a licence key and two game clients: `preflight` with a car and a script, then `probe golden`.
