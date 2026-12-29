"""Voice code that belongs to the other edition: Mumble steers the voice of Legacy, the server's own channels that of Enhanced."""
from __future__ import annotations

from .. import luaparse as lp
from . import checker, rule
from .names import asks_edition
from .scripts import once, scripts_of

rule("VOICE-MUMBLE", "warning", "Mumble natives steer the voice on FiveM for GTAV Enhanced",
     "They answer there only with `setr sv_mumble true`, a layer that lets every client listen to every channel and that Cfx.re will remove. The server's own channels replace it.")

SUBMIX = "MumbleSetSubmixForServerId"


@checker
def voice(ctx):
    if not ctx.enhanced:
        return
    report = once(ctx)
    for _, s in scripts_of(ctx):
        if asks_edition(s):
            continue
        for n in s.calls:
            name = lp.callee(n) or ""
            if name == SUBMIX:
                report("VOICE-MUMBLE", s, n.line, "a submix on a voice is reported to crash the clients of Enhanced", "play a click instead: fivemforge guide voice")
            elif name.startswith("Mumble") and name != "MumbleIsPlayerTalking":
                report("VOICE-MUMBLE", s, n.line, f"{name} belongs to the voice of Legacy", "fivemforge guide voice; for both editions ask first: if not CreateVoiceChannel then ... end")
