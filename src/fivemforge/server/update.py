"""Another server build, with a way back.

A build folder (it holds FXServer.exe, cfx-server.exe or run.sh) is replaced as a whole, never merged: the new build is made ready
next to it, started once without a key, and then two renames put it in place. The old build stays as <folder>.old.

A server folder (it holds server.cfg) has no program in it. `server start` runs one of the forge's own builds, and the number in
.fivemforge.json says which. That number changes after the new build has read the folder without errors the old one does not have.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from ..util import ForgeError, load_json, offline, replace_retry, save_json, sha256
from . import artifacts, is_server, process, quote, save_settings, scan, settings

MARK = ".artifact.json"
STAMPS = {  # the build number stands in the program itself
    "legacy": (("FXServer.exe", "alpine/opt/cfx-server/FXServer"), re.compile(rb"v1\.0\.0\.(\d{4,6})\b")),
    "enhanced": (("cfx-server.exe", "cfx-server"), re.compile(rb"\0b(\d{2,5})\0")),
}


def edition_of(folder: Path, wanted: str | None = None) -> str | None:
    """The edition of a build folder, or None when no server program is in it."""
    if (folder / "FXServer.exe").is_file() or (folder / "alpine/opt/cfx-server/FXServer").is_file():
        return "legacy"
    if any((folder / n).is_file() for n in ("cfx-server.exe", "cfx-server")):
        return "enhanced"
    if (folder / "run.sh").is_file():
        try:
            return load_json(folder / MARK)["edition"]
        except (OSError, ValueError, KeyError):
            return wanted or "legacy"
    return None


def build_of(folder: Path, edition: str) -> int | None:
    try:
        return int(load_json(folder / MARK)["build"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    names, rx = STAMPS[edition]
    for name in names:
        if (folder / name).is_file() and (m := rx.search((folder / name).read_bytes())):
            return int(m[1])
    return None


def _kind(folder: Path, edition: str | None) -> tuple[str, str]:
    """('build' | 'server', edition)"""
    if found := edition_of(folder, edition):
        return "build", found
    if is_server(folder):
        return "server", settings(folder)["edition"]
    inner = [p for p in sorted(folder.iterdir()) if p.is_dir() and (edition_of(p) or is_server(p))] if folder.is_dir() else []
    where = quote(inner[0]) if inner else "<folder>"
    raise ForgeError(
        f"{folder} holds neither a server program nor a server.cfg" if folder.is_dir() else f"no such folder: {folder}",
        "give the build folder (FXServer.exe, cfx-server.exe or run.sh in it), or the server folder for a server the forge starts",
        next=f"fivemforge server update {where} --dry-run",
    )


def _data_inside(live: Path) -> list[str]:
    """What must not move away with the old program: server data and txData."""
    out = [p.name for p in live.iterdir() if p.suffix == ".cfg" or p.name.lower() in ("resources", "txdata")]
    for p in live.iterdir():
        if p.is_dir() and p.name not in ("alpine", "citizen") and any((p / n).exists() for n in ("server.cfg", "admins.json", "resources")):
            out.append(p.name)
    return sorted(set(out))


def _choose(edition: str, to: str | None) -> tuple[int | None, Path | None]:
    """--to is a build number, a word for one, or an archive somebody downloaded: (build, archive)."""
    if to and re.search(r"\.(zip|xz|7z|gz)$", to, re.I):
        archive = Path(to)
        if not archive.is_file():
            raise ForgeError(f"no such file: {to}", "the archive from the official download page, or a build number")
        want = ".zip" if artifacts.WINDOWS else ".tar.xz"
        if not archive.name.lower().endswith(want):
            raise ForgeError(f"{archive.name} is not the build for this system", f"on {artifacts.OS} the archive ends in {want}")
        return None, archive
    build = artifacts.resolve(edition, (to or "recommended").lower())
    if offline() and build not in artifacts.installed(edition):
        have = ", ".join(map(str, artifacts.installed(edition))) or "none"
        raise ForgeError(
            f"build {build} is not on this PC, and offline mode is on",
            f"--to <number> of a build the forge has ({have}), or --to <archive you downloaded>",
        )
    return build, None


def _refuse_running(live: Path) -> None:
    """A running program cannot be opened for writing. Its folder can be renamed all the same, on Windows too, so nothing else would tell."""
    for p in [*live.glob("*.exe"), live / "cfx-server", *live.glob("alpine/opt/cfx-server/ld-*")]:
        try:
            if p.is_file():
                open(p, "r+b").close()
        except OSError as e:
            raise ForgeError(
                f"{p.name} is running or write protected ({e.strerror}), nothing was changed",
                "stop the server and txAdmin, then run it again",
            ) from e


def _swap(live: Path, new: Path, old: Path, aside: Path) -> None:
    """new becomes live, live becomes old, an older `old` goes to `aside`. All or nothing."""
    done: list[tuple[Path, Path]] = []
    try:
        for a, b in ((old, aside), (live, old), (new, live)):
            if a.exists():
                replace_retry(a, b)
                done.append((a, b))
    except OSError as e:
        for a, b in reversed(done):
            replace_retry(b, a)
        if isinstance(e, PermissionError):
            raise ForgeError(
                f"{live} is in use, nothing was changed", "stop the server and txAdmin, close windows that show this folder, and run it again"
            ) from e
        raise


def _tried(edition: str, build: int | None, exe: Path | None, server: Path | None) -> dict:
    """Start the build without a key on the server folder, or on an empty one."""
    if server:
        return scan.scan(server, edition, build, exe=exe)
    with tempfile.TemporaryDirectory(prefix="forge-empty-", ignore_cleanup_errors=True) as td:
        return scan.scan(Path(td), edition, build, exe=exe)


def _program(folder: Path, edition: str) -> Path:
    return next(folder / n for n in artifacts.PROGRAMS[edition] if (folder / n).is_file())


def _errors(found: dict) -> dict[tuple, dict]:
    return {(f["rule"], f.get("at"), f["message"]): f for f in found["findings"] if f["level"] == "error"}


AFTER = [
    "start the server; http://127.0.0.1:<port>/info.json answers",
    "one person joins, walks around and leaves",
    "the log shows no SCRIPT ERROR that was not there before: fivemforge server logs --file <log>",
]


def update(folder: Path, to: str | None = None, edition: str | None = None, server: Path | None = None, dry: bool = False) -> dict:
    folder = Path(folder).resolve()
    kind, edition = _kind(folder, edition)
    if kind == "server":
        return _repin(folder, edition, to, dry)
    now = build_of(folder, edition)
    build, archive = _choose(edition, to)
    old = folder.with_name(folder.name + ".old")
    out = {"folder": str(folder), "edition": edition, "from": now, "to": build or archive.name}
    if build and build == now:
        return {**out, "changed": False, "note": "that build is in place already"}
    data = _data_inside(folder)
    if data:
        raise ForgeError(
            f"{', '.join(data)} in the build folder would move away with the old build",
            "stop the server, move that next to the build folder, and give txAdmin the new place of txData with TXHOST_DATA_PATH",
            next="fivemforge guide production#keep-four-things-apart",
        )
    have = bool(archive) or build in artifacts.installed(edition)
    if dry:
        return {
            **out,
            "changed": False,
            "dry_run": True,
            "would": [
                *([] if have else [f"download build {build} from the official service"]),
                "make the new build ready next to the old one and start it once without a key" + (f", on {server}" if server else ""),
                f"rename {folder.name} to {old.name}"
                + (f"; the {old.name} of today, build {build_of(old, edition)}, is deleted" if old.exists() else ""),
                f"rename the new one to {folder.name}",
            ],
            "first": "stop the server, and back it up: fivemforge server backup <server folder>",
        }
    _refuse_running(folder)
    if not have:
        artifacts.install(edition, build)
    with tempfile.TemporaryDirectory(prefix=".forge-update-", dir=folder.parent, ignore_cleanup_errors=True) as td:
        new = Path(td) / "new"
        if archive:
            sha = sha256(archive)
            pins = {pin[artifacts.OS][1]: pin["build"] for pin in artifacts.PINS.values()}
            checked = artifacts.unpack(archive, new, edition, sha in pins)
            build = pins.get(sha) or build_of(new, edition)
            out["to"] = build or archive.name
            save_json(new / MARK, {"edition": edition, "build": build, "from": archive.name, "sha256": sha, "checked": checked}, indent=2)
        else:
            shutil.copytree(artifacts.folder(edition, build), new, symlinks=True, ignore=shutil.ignore_patterns("crashes"))
            checked = load_json(new / MARK).get("checked")
        errors = _errors(_tried(edition, build, _program(new, edition), server))
        before = _errors(_tried(edition, now, _program(folder, edition), server)) if errors and server else {}
        fresh = [f for k, f in errors.items() if k not in before]
        if fresh:
            return {
                **out,
                "ok": False,
                "changed": False,
                "errors": fresh[:10],
                "note": "the new build does not accept what the old one does; nothing was changed",
            }
        own = sorted(p.name for p in folder.iterdir() if p.suffix.lower() in (".bat", ".cmd", ".ps1", ".sh") and not (new / p.name).exists())
        _swap(folder, new, old, Path(td) / "older")
    return {
        **out,
        "changed": True,
        "checked": checked,
        "started": f"the new build read {server or 'an empty server folder'} without a licence key, "
        + (f"with errors the old one has too ({len(errors)}): fivemforge server scan {quote(server)}" if errors else "no errors"),
        "old_build": str(old),
        "undo": f"fivemforge server update {quote(folder)} --undo",
        **({"left_in_old_build": own} if own else {}),
        "then": AFTER,
    }


def _repin(folder: Path, edition: str, to: str | None, dry: bool) -> dict:
    """A server the forge starts: change the build number it is started with."""
    now, _ = artifacts.require(edition, settings(folder).get("build"))
    build, archive = _choose(edition, to)
    if archive:
        raise ForgeError(
            "an archive replaces a build folder, and this is a server folder",
            "--to <number>; the forge gets the build itself",
            next=f"fivemforge server update {quote(folder)} --to recommended",
        )
    out = {"server": str(folder), "edition": edition, "from": now, "to": build}
    if build == now:
        return {**out, "changed": False, "note": "the server starts with that build already"}
    have = build in artifacts.installed(edition)
    if dry:
        get = [] if have else [f"download build {build} from the official service into the forge"]
        return {
            **out,
            "changed": False,
            "dry_run": True,
            "would": [*get, "let both builds read the folder without a key and compare", f"write build {build} into .fivemforge.json"],
        }
    if not have:
        artifacts.install(edition, build)
    before, after = (_tried(edition, b, None, folder) for b in (now, build))
    fresh = [f for k, f in _errors(after).items() if k not in _errors(before)]
    if fresh:
        return {
            **out,
            "ok": False,
            "changed": False,
            "errors": fresh[:10],
            "note": f"build {now} accepts what build {build} refuses; nothing was changed",
            "next": f"fivemforge server scan {quote(folder)} --build {build}",
        }
    save_settings(folder, build=build, previous_build=now)
    running = process.state(folder)["running"]
    return {
        **out,
        "changed": True,
        "started": "both builds read the folder without a licence key; the new one has no error the old one lacks",
        "undo": f"fivemforge server update {quote(folder)} --undo",
        "next": f"fivemforge server {'restart' if running else 'start'} {quote(folder)}",
        "then": AFTER[1:],
    }


def undo(folder: Path, edition: str | None = None, dry: bool = False) -> dict:
    """The build from before. A second undo goes forward again."""
    folder = Path(folder).resolve()
    old = folder.with_name(folder.name + ".old")
    if not folder.exists() and edition_of(old):  # somebody deleted or moved the new one
        kind, edition = "build", edition_of(old)
    else:
        kind, edition = _kind(folder, edition)
    if kind == "server":
        own = settings(folder)
        back = own.get("previous_build")
        if not back:
            raise ForgeError(
                "this server has no earlier build on record", "fivemforge server artifacts shows the installed builds; fivemforge server update --to <number> changes to one"
            )
        now, _ = artifacts.require(edition, own.get("build"))
        artifacts.require(edition, back)
        out = {"server": str(folder), "edition": edition, "from": now, "to": back, "changed": not dry}
        if dry:
            return {**out, "dry_run": True, "would": [f"write build {back} into .fivemforge.json"]}
        save_settings(folder, build=back, previous_build=now)
        return {**out, "next": f"fivemforge server {'restart' if process.state(folder)['running'] else 'start'} {quote(folder)}"}
    if not edition_of(old):
        raise ForgeError(
            f"no earlier build: {old} is not there",
            "an update keeps the old build under that name",
            next=f"fivemforge server artifacts --edition {edition}",
        )
    out = {
        "folder": str(folder),
        "edition": edition,
        "from": build_of(folder, edition) if folder.exists() else None,
        "to": build_of(old, edition),
        "changed": not dry,
    }
    if dry:
        return {**out, "dry_run": True, "would": [f"rename {old.name} to {folder.name}, and today's build to {old.name}"], "first": "stop the server"}
    if folder.exists():
        _refuse_running(folder)
    with tempfile.TemporaryDirectory(prefix=".forge-update-", dir=folder.parent, ignore_cleanup_errors=True) as td:
        back = Path(td) / "back"
        replace_retry(old, back)
        try:
            _swap(folder, back, old, Path(td) / "none")
        except BaseException:
            replace_retry(back, old)
            raise
    return {**out, "old_build": str(old), "then": AFTER}
