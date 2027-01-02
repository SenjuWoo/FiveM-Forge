# Decisions

Newest first. One entry per choice that a later agent might want to undo.

## 2027-01-02, nothing forgotten

- **`missing` knows no framework and no script.** A list of known places would be right for three servers and wrong for all others. Where the others of its kind stand is right everywhere, also for a framework of its own.
- **Most of them (70 %) is "missing", some of them is "decide".** A list for one robbery is no mistake, and a check that cries there is switched off.
- **No test menu of the forge for the game.** How staff test is up to each server; the instructions say to use what is there, and to write one plain command where nothing is.

## 2027-01-01, before the upload

- **`preflight` informs, it does not block.** `host push` works without it. A gate would be switched off the first time it is wrong; a line in `host plan` that says what nobody has seen is read.
- **A result belongs to bytes, not to a version or a date.** The mark is made of everything the game can load and of the resources it depends on. Notes and tests are left out, or nobody would write them.
- **The test server is a small `server devcopy`, not a new server.** So it has the settings of the project, and only the resources the change needs. Nothing but the bytes of the project lies in the tested resource: the questions come from a resource of their own, which exists in the test server alone.
- **The file decides the level, a line of it where the name does not.** Too high costs a person two minutes, too low a fault on the live server; a person can say otherwise for these files.

## 2027-01-01, how cars look

- **Numbers from many cars, not from two.** `vehicle_look.json` holds medians of 75 cars (build 3889); `python -m fivemforge.vehicles.measure_look` makes it again for a later build. Values taken from two cars were wrong for the sill and too strict for the limits.
- **Paint stays `vehicle_paint1`.** 29 of 75 cars have it, 32 `vehicle_paint4`, 14 `vehicle_paint3`. The later ones read the dirt from the first UV map, where `vehicle_paint1` has its tiling: whoever changes only the shader gets stripes of mud over the whole car.
- **Limits of `vehicle view` are those the cars of the game keep.** The first ones flagged 36 of 75. Now a single one crosses them (`faction2`, with a real tiling in the dirt).
- **One licence key for all test servers of a PC**, in `test-server-key.cfg` of the forge's home folder. The forge copies it into the `secrets.cfg` of servers it made itself for a test, and into no other. Without a key FXServer 38435 ends at once, also with `sv_lan 1`, although the documentation says that one skips the check.
- **`set onesync on` is not written any more.** FXServer 38435 answers "'onesync' is an internal ConVar and cannot be changed" and has it on by default. An empty `[folder]` is called missing by the server; the forge leaves that line out when the folder is there.
- **`preflight done` takes off only what was tested, and nothing another resource there needs.** Dependencies stay: they are the same as on the live server, and the next test needs them again. Only files that change the whole picture count as "for the look"; scripts that set the weather are too many to tell apart.
- **Dirt on tyres is judged by whether it runs around the wheel, not by whether both UV maps are equal.** A lesson found them equal on seven cars; of 57 tyres on 47 cars 12 differ, and the dirt follows the circle on all of them. What stays inside the ring in another order, or lies on a single spot, is even dirt, too: a fault is what leaves the ring. Of all 936 models of the game that is one motorbike and one helicopter, and no car. What a shader reads can be looked up: `common.rpf`, `shaders/win32_40_final/<shader>.fxc` holds DXBC programs, and `D3DDisassemble` of `d3dcompiler_47.dll` turns them into text with the names of samplers and constants.
- **The glow of a lamp may stand 0.12 m from its lens before `vehicle view` names it.** The cars of the game reach 0.09; a limit of 0.02 would flag most of them. Pictures of chrome mix in a mirror, or a black hole would stand where the game shows the sky.

## 2026-12-26, sounds and animations

- **Local models make the sounds, the synthesizer is the fallback.** AssetForge owns models, graphics card and the ranking of takes; it is found by a probe and never required. Without it the ready sounds still come, from layers written by hand.
- **Words and noises come from different models.** A voice model asked to gasp often gave a hum; the effect model gives the gasp, and the parts are joined at one loudness.
- **Sounds follow the animation on each client.** Every client reads how far the clip of a near player is and plays the sound itself. No event per sound, and nothing drifts when the clip starts late.
- **A motion is solved from targets, not from bone angles.** People and models can say where a hand goes; angles they get wrong. What does not reach or bends too far is an answer, not a silent compromise.

## 2026-12-25

- **A rule is judged on code the forge has never seen.** The first trial on a large unknown framework gave 124 errors, 12 of them right. Since then every rule change is held against foreign code, not only against the forge's own examples: a wrong error costs an agent more than a missing one, because it sends it to repair what works. `tests/test_judge.py` keeps the cases with invented code.
- **One cause, one finding.** Equal findings share a line with a count. When many ways lead to one function that books money, the finding stands at that function.
- **What static reading cannot know is not guessed.** Holes that need the meaning of a game rule or a config value are left to `surface` (the way is listed with its checks) and to the guides, not to a rule that fires on every normal script.
- **`EXPORT-NIL` is a warning when no caller in the folder reads more than the first value; a ytyp whose inner name differs is an info.** Neither was seen to break anything in the game.
- **`real` holds one resource.** Without a licence key the genuine server starts in monitor mode only, and that mode runs exactly one resource. Loading a dependency beside it would need a key; copying its files into the resource would no longer be the genuine thing. With several resources: the simulator, or `live` on a server with the person's own key.
- **A server is tested from its own `server.cfg`.** Four of five strangers lost their time because `boot` and `test` chose the framework and the order themselves. A setting of one resource never changes the start of the whole server.
- **The forge's own framework is a target like the others.** Templates that knew only foreign frameworks made its owners write jobs, bank and radio again.
- **What stands outside a room is a note of the builder, no rule.** In the 366 interiors of the game measured for this (its files name 390) 22,329 of 49,919 objects lie more than a metre outside the box of their room.
- **Test servers listen on 127.0.0.1.** `server start` refuses a server.cfg that listens beyond this PC unless `--public` is given: no surprise in the firewall, nothing open by accident.

## 2026-12-24

- **Own simulator instead of mocks.** Resources run in FiveM's own Lua VM and scheduler (built from the pinned sources) with simulated server, players, network, state bags and database. Reason: without a licence key FXServer runs one server script at most (monitor mode, `fivemforge real`), never players or clients, and mocks written per test repeat the author's misunderstanding. Limits are stated in results (`defaulted`, `unhandled`), never hidden.
- **SQLite behind a MySQL dialect.** A real MariaDB would be exact but needs a 200 MB server and a process per test. The translation layer reproduces oxmysql's result shapes and MySQL's strict errors; unknown SQL fails loudly.
- **Framework sources are downloaded, pinned, never bundled.** Licences differ (GPL, LGPL) and versions move; tests run against the genuine code.
- **CodeWalker.Core is cloned and built on the user's PC.** Its repository grants no licence, so neither source nor DLL ships.
- **Sollumz lives in a Blender profile of the forge's own.** The user's add-ons and settings stay untouched. PyMateria is never installed automatically: its licence needs a person's agreement.
- **Assets are authored as CodeWalker XML, converted, read back and compared.** The converter drops unknown fields silently; the read-back is the only proof.
- **Everything heavy lives in `.forge/` inside the checkout.** One folder to delete, and no app-private folder redirection on Windows.
- **Own rules in `check`, external linters optional.** qbx-lint (GPL-3.0) and cfx-lua-ls (MIT) are weeks old; they can be called as separate programs but nothing depends on them. selene and luacheck do not parse CfxLua.
- **Five MCP tools, one skill.** Large tool lists cost every agent context before it starts; the CLI carries the surface and `plan` routes to it.
- **Legacy is the default edition, Enhanced a flag.** Enhanced is in early access; most servers run Legacy.
