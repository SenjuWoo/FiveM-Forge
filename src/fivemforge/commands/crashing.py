"""crash: what a dump or a log says about a crash."""
from __future__ import annotations

from pathlib import Path

from ..registry import arg, command
from ..util import ForgeError


@command(
    "crash",
    "Why the game or the server crashed, in words: reads the crash dump, the log of that time and the place where the player stood",
    "server",
    args=[
        arg("file", nargs="?", metavar="file | server folder", help="a .dmp, the CfxCrashDump_*.zip a player sends, a client or server log, or a server folder (default: the newest crash of FiveM on this PC)"),
        arg("--log", metavar="FILE", help="the client log of that time, when it does not lie in the logs folder beside the crashes folder"),
        arg("--server", metavar="DIR", help="the server the player was on: names its maps at the place of the crash"),
        arg("--list", action="store_true", help="every crash of FiveM on this PC in one line"),
    ],
    examples=["fivemforge crash", "fivemforge crash crash.dmp --server myserver", "fivemforge crash CitizenFX_log_2026-05-01T180000.log", "fivemforge crash --list"],
    notes="Nothing is uploaded, nothing is changed. A dump names a place in a program, seldom the file that caused it; what the log says just before counts more.",
)
def crash(a) -> dict:
    from .. import crash as reading

    if a.list:
        if a.file or a.log:
            raise ForgeError("--list shows the crashes of this PC and takes no file", "fivemforge crash --list")
        return reading.listed()
    server, log = _there(a.server), _there(a.log)
    path = _there(a.file) or reading.newest()
    if path.is_dir():
        from ..server import is_server
        if not is_server(path):
            found = reading.dumps(path)
            if not found:
                raise ForgeError(f"no .dmp file and no server.cfg in {path}", "give a crash dump, a log or a server folder")
            path = found[0]
        else:
            return reading.of_server(path)
    if path.suffix.lower() == ".gamelog":
        path = path.with_suffix("")
        if not path.is_file():
            raise ForgeError(f"{path.name} does not lie beside its .gamelog", "take both files")
    with open(path, "rb") as f:
        head = f.read(4)
    if head == b"PK\x03\x04":
        return reading.of_zip(path, server)
    if head == b"MDMP":
        return reading.of_dump(path, server, log)
    if path.suffix.lower() == ".dmp" or b"\0" in head:
        raise ForgeError(f"{path.name} is no crash dump of Windows and no text", "give a .dmp, the zip of the crash window, a client log or a server log")
    return reading.of_log(path, server)


def _there(name: str | None) -> Path | None:
    if not name:
        return None
    p = Path(name).resolve()
    if not p.exists():
        raise ForgeError(f"no such file: {name}", "the crash dumps of FiveM lie in %LOCALAPPDATA%\\FiveM\\FiveM.app\\crashes, its logs in the folder logs beside it",
                         next="fivemforge crash --list")
    return p
