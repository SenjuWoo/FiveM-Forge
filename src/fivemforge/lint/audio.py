"""Native sound: data_file lines against the files, bank names in scripts, sound ids. The logic is in audio/check.py."""
from __future__ import annotations

from ..audio import check
from . import checker, rule, server_checker

rule("AUDIO-DATA", "error", "a sound file is not declared the way the game looks for it",
     "AUDIO_SOUNDDATA and its sisters take the name with .dat while the disk has .dat54.rel or .dat151.rel, and AUDIO_WAVEPACK takes a folder; a wrong line fails without a message")
rule("AUDIO-BANK", "error", "a script asks for a sound bank that does not exist", "RequestScriptAudioBank returns false forever, so a loop that waits for it never ends")
rule("AUDIO-ID", "warning", "sound ids are never released", "GetSoundId hands out about a hundred ids; when they are used up, no script sound plays any more")
rule("AUDIO-DOUBLE", "error", "two resources have a sound bank the game cannot tell apart", "folders are compared by their first eight letters; the bank mounted last is the one both play")
rule("AUDIO-FILE", "error", "a sound file does not hold what is asked of it", "`fivemforge audio check` converts the files back and follows every sound to its sample")
rule("AUDIO-SAMPLE", "warning", "a sample is clipped or nearly silent", "clipping cannot be repaired later; levels are set before the bank is built")
RULES = ("AUDIO-DATA", "AUDIO-BANK", "AUDIO-ID", "AUDIO-DOUBLE", "AUDIO-FILE", "AUDIO-SAMPLE")


@checker
def audio(ctx):
    for id, *row in [*check.wiring(ctx.res), *check.scripts(ctx)]:
        ctx.report(id, *row)


@server_checker
def clashes(run):
    from . import Ctx
    ctx = {r.name: Ctx(run, r) for r in run.resources}
    for name, id, *row in check.across(run.resources):
        ctx[name].report(id, *row)
