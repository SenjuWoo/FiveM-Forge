"""dev: save a file, and the resource runs again; its errors come back as an answer."""
from __future__ import annotations

from ..registry import arg, command
from ..util import ForgeError


@command(
    "dev",
    "Change a script and see it at once: watches the files, restarts what changed and tells its errors",
    "server",
    args=[
        arg("action", nargs="?", metavar="folder | wait | once | status | stop",
            help="wait, once, status, stop; a server folder or a resource in it starts the watching (default: the folder you are in). "
                 "wait: what came of the last save; once: restart one resource now; status: whether it watches, and the last events; stop: end the watching, "
                 "the server goes on"),
        arg("words", nargs="*", metavar="resource", help="once: the resource; else only this resource is watched"),
        arg("--server", metavar="DIR", help="server folder (default: the one you are in, else the one started last)"),
        arg("--seconds", type=float, metavar="S", help="wait: how long at most (30)"),
        arg("--build", action="store_true", help="also build the page of a resource when its source changes"),
        arg("--host", metavar="CONNECTION", help="try it on the server at a hoster instead, over SFTP and the resource forge-mailbox; `dev stop` "
                                                     "gives the server its own files back"),
        arg("--window", action="store_true", help="--host: stay in this window, for a login with a password"),
        arg("--test", metavar="DIR", help="--host: a folder on this PC that plays the server"),
        arg("--base", metavar="DIR", help="--host: remote resources folder (default saved)"),
    ],
    examples=["fivemforge dev myserver", "fivemforge dev wait", "fivemforge dev once shop", "fivemforge dev --host main", "fivemforge dev stop"],
    notes="On this PC it starts the database and the server when they are down, and puts the resource forge-live into it. A script that "
          "does not compile is not restarted: the old version runs on. The database, the framework, ox_lib and what "
          '"full_restart_resources" in .fivemforge.json names are never restarted from here.',
)
def dev(a) -> dict:
    from ..dev import session

    hosted = a.host or a.test
    if hosted and a.action in ("wait", "status", "stop", "once"):
        raise ForgeError(f"--host and --test only begin a session; `dev {a.action}` finds it by its folder", f"fivemforge dev {a.action} --server <project>")
    if a.window and not hosted:
        raise ForgeError("--window is for a server at a hoster", "fivemforge dev --host <connection> --window")
    if a.action in ("wait", "status", "stop"):
        if len(a.words) > 1:
            raise ForgeError(f"not understood: {' '.join(a.words)}", f"fivemforge dev {a.action} --server <folder>")
        server = _folder(a.server or (a.words[0] if a.words else None))
        return session.wait(server, a.seconds or 30) if a.action == "wait" else {"status": session.status, "stop": session.stop}[a.action](server)
    if a.action == "once":
        if len(a.words) != 1:
            raise ForgeError("dev once needs the name of one resource", "fivemforge dev once <resource>", next="fivemforge dev status")
        return session.once(_folder(a.server), a.words[0])
    words = [*([a.action] if a.action else []), *a.words]
    if hosted:
        if len(words) > (1 if a.server else 2):
            raise ForgeError(f"not understood: {' '.join(words)}", "fivemforge dev <project folder> [resource] --host <connection>; quote a path with spaces")
        folder = a.server or (words.pop(0) if words else None)
        return session.start_hosted(session.project(folder), a.host or "", words[0] if words else "", a.build, a.window, a.test, a.base or "")
    if len(words) > (1 if a.server else 2):
        raise ForgeError(f"not understood: {' '.join(words)}", "fivemforge dev <server folder> [resource]; quote a path with spaces")
    if a.server:
        return session.start(*session.where(a.server, words[0] if words else ""), build=a.build)
    return session.start(*session.where(words[0] if words else None, words[1] if len(words) > 1 else ""), build=a.build)


def _folder(target: str | None):
    """The folder a session belongs to: a server on this PC, or the project of a hosted one, which needs no server.cfg."""
    from pathlib import Path

    from ..dev import session
    here = Path(target or ".").resolve()
    for d in (here, *here.parents):
        if (d / ".fivemforge" / "dev" / "state.json").is_file() or (d / ".fivemforge" / "trial.json").is_file():
            return d
    return session.where(target)[0]
