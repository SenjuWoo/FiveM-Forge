"""Native sound: data_file lines against the files, bank names in scripts, sound ids. The logic is in audio/check.py."""
from __future__ import annotations

from ..audio import check, icon, rooms, sirens, stations
from . import checker, rule, server_checker

rule("AUDIO-DATA", "error", "a sound file is not declared the way the game looks for it",
     "AUDIO_SOUNDDATA and its sisters take the name with .dat while the disk has .dat54.rel or .dat151.rel, and AUDIO_WAVEPACK takes a folder; a wrong line fails without a message")
rule("AUDIO-BANK", "error", "a script asks for a sound bank that does not exist", "RequestScriptAudioBank returns false forever, so a loop that waits for it never ends")
rule("AUDIO-ID", "warning", "sound ids are never released", "GetSoundId hands out about a hundred ids; when they are used up, no script sound plays any more")
rule("AUDIO-DOUBLE", "error", "two resources have a sound bank the game cannot tell apart", "folders are compared by their first eight letters; the bank mounted last is the one both play")
rule("AUDIO-FILE", "error", "a sound file does not hold what is asked of it", "`fivemforge audio check` converts the files back and follows every sound to its sample")
rule("AUDIO-SAMPLE", "warning", "a sample is clipped or nearly silent", "clipping cannot be repaired later; levels are set before the bank is built")
rule("AUDIO-CRASH", "error", "a game settings file is mounted as another kind", "a .dat150 or .dat151 behind AUDIO_SOUNDDATA is reported to crash the game (citizenfx/fivem issue 3653)")
rule("AUDIO-RADIO", "error", "a radio station does not reach its songs", "list, station, track list, sound and bank are found by name; one that is missing makes the station silent or invisible, without a message")
rule("AUDIO-RADIO-NAME", "error", "a radio station cannot be told apart or found", "natives, the text of the wheel and the picture go by RadioName, letter by letter in capitals")
rule("AUDIO-RADIO-TEXT", "warning", "a radio station has no name on the wheel", "the wheel shows the text entry with the name of the station")
rule("AUDIO-RADIO-SLOTS", "warning", "the server adds more radio stations than the game has room for", "the game has 96 places and uses most of them itself; what happens above that is not defined")
rule("AUDIO-RADIO-SIZE", "warning", "a radio is a very large download", "every player loads the whole resource before the first join")
rule("AUDIO-ROOM", "warning", "sound settings do not fit the rooms of an interior", "settings are found by the name of the interior and its rooms; a renamed room has no echo, without a message")
rule("AUDIO-OCCLUSION", "warning", "an occlusion file belongs to no interior of this resource", "its number is made from the name and the exact place of the interior; after a move the game looks for another file")
rule("AUDIO-SIREN", "warning", "a car asks for a siren no file here defines", "SirenSounds names a sound set; when it is missing the car has no siren")
rule("AUDIO-PLACE", "error", "a sound zone does not reach its sounds", "list, zone, rule, sound and bank are found by name; one that is missing makes the place silent, without a message")
rule("AUDIO-WHEEL", "warning", "a copy of the wheel graphics belongs to another build of the game", "hud.gfx is a whole display of the game; an old copy hides what an update brought or breaks it")
RULES = ("AUDIO-WHEEL", "AUDIO-ROOM", "AUDIO-OCCLUSION", "AUDIO-SIREN", "AUDIO-PLACE", "AUDIO-DATA", "AUDIO-BANK", "AUDIO-ID", "AUDIO-DOUBLE", "AUDIO-FILE", "AUDIO-SAMPLE", "AUDIO-CRASH",
         "AUDIO-RADIO", "AUDIO-RADIO-NAME", "AUDIO-RADIO-TEXT", "AUDIO-RADIO-SLOTS", "AUDIO-RADIO-SIZE")


@checker
def audio(ctx):
    for id, *row in [*check.wiring(ctx.res), *check.scripts(ctx)]:
        ctx.report(id, *row)
    if any(r["type"] == "AUDIO_GAMEDATA" for r in check.declared(ctx.res)):
        for id, *row in stations.findings(ctx.res, "\n".join(f.text for f in ctx.lua)):
            ctx.report(id, *row)
        for id, *row in sirens.findings(ctx.res):
            ctx.report(id, *row)
    old = icon.stale(ctx.res)
    if old:
        ctx.report("AUDIO-WHEEL", ctx.manifest.path.name, 1, f"the pictures on the radio wheel were added to files of game build {old}", "fivemforge audio radio icon <resource> <picture>.png makes them from the new ones")
    for id, *row in rooms.findings(ctx.res):
        ctx.report(id, *row)


@server_checker
def clashes(run):
    from . import Ctx
    ctx = {r.name: Ctx(run, r) for r in run.resources}
    for name, id, *row in [*check.across(run.resources), *stations.across(run.resources)]:
        ctx[name].report(id, *row)
