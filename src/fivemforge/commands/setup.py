"""setup, doctor, install, uninstall, clean: what the forge needs on this PC, what is there, and how it goes away again."""
from __future__ import annotations

import re
import shutil
import sys
from collections.abc import Collection
from pathlib import Path

from .. import __version__, installing
from ..registry import COMPONENTS, Component, arg, command, load
from ..util import ForgeError, config, home, set_config, which

# What somebody wants to make -> the components. The first is what `setup` alone gets; the last is everything there is.
PACKS = {
    "scripts": "scripts, jobs, shops, menus and HUDs: run them and look at them on this PC, without the game",
    "assets": "also maps, interiors, vehicles, clothing, weapons and sounds",
    "everything": "also a FiveM test server with a database, and the older browser of GTA V Enhanced",
}
FRAMEWORKS = ("esx", "qbcore", "qbox", "nd", "ox")      # small, and without its framework a script cannot be tested
ASSETS = ("rage", "texconv", "blender", "ffmpeg", "stylua", "editor")


def pack(name: str) -> list[str]:
    if name == "everything":
        return list(COMPONENTS)
    return [c.id for c in COMPONENTS.values() if c.default or c.id in FRAMEWORKS or name == "assets" and c.id in ASSETS]


def _order(names: list[str]) -> list[Component]:
    """The components with everything they need, needs first."""
    out: list[Component] = []

    def add(n):
        for need in COMPONENTS[n].needs:
            add(need)
        if COMPONENTS[n] not in out:
            out.append(COMPONENTS[n])
    for n in names:
        add(n)
    return out


def _probe(c: Component) -> dict:
    try:
        return c.probe()
    except Exception as e:  # noqa: BLE001 - one broken component must not hide the others
        return {"ready": False, "fix": f"fivemforge setup {c.id} --force", "problem": f"{type(e).__name__}: {e}"}


def megabytes(size: str) -> int:
    """What a component downloads, from its own words: "about 100 MB" -> 100."""
    m = re.search(r"(\d+) MB", size)
    return int(m[1]) if m else 0


def packs(state: dict[str, dict]) -> dict:
    """{pack: {for, download_mb}}: what is missing for each on this PC."""
    return {name: {"for": text, "download_mb": sum(megabytes(c.size) for c in _order(pack(name)) if not state[c.id].get("ready")),
                   "next": f"fivemforge setup {name}"} for name, text in PACKS.items()}


@command("setup", "Bring what a task needs, compilers included: scripts (the default), assets, everything, or single components", "start",
         args=[arg("component", nargs="*", metavar="PACK", help="scripts, assets, everything, or ids from --list (default scripts)"),
               arg("--force", action="store_true", help="install again even when ready"),
               arg("--list", action="store_true", help="show the packs with what each still downloads, and every component; change nothing"),
               arg("--progress", action="store_true", help="say on stderr what is happening, for a person who waits")],
         examples=["fivemforge setup --list", "fivemforge setup", "fivemforge setup assets", "fivemforge setup sim rage"],
         notes="Downloads are pinned and checked, unpacked into the forge's own folder, and continued when the connection broke. No administrator, nothing in "
               "the system. Ask before a big one: --list says how many megabytes are missing.")
def setup(a) -> dict:
    load()
    if a.list:
        state = {c.id: _probe(c) for c in COMPONENTS.values()}
        return {"packs": packs(state), "components": [{"id": c.id, "unlocks": c.unlocks, "size": c.size, "needs": c.needs, "ready": bool(state[c.id].get("ready"))}
                                                     for c in COMPONENTS.values()]}
    asked = ["everything" if n == "all" else n for n in a.component] or ["scripts"]
    unknown = [n for n in asked if n not in COMPONENTS and n not in PACKS]
    if unknown:
        raise ForgeError(f"no pack or component {', '.join(unknown)}", f"packs: {', '.join(PACKS)}; components: {', '.join(COMPONENTS)}", next="fivemforge setup --list")
    names = list(dict.fromkeys(c for n in asked for c in (pack(n) if n in PACKS else [n])))
    return bring(names, force=set(asked) & set(COMPONENTS) if a.force else set(), progress=a.progress)


def bring(names: list[str], force: Collection[str] = (), progress: bool = False) -> dict:
    """Installs what is not ready or out of date, needs first."""
    from .. import net
    tell = (lambda text: print(text, file=sys.stderr, flush=True)) if progress else (lambda text: None)
    done, failed, todo = [], [], []
    for c in _order(names):
        state = _probe(c)
        if state.get("ready") and not state.get("fix") and c.id not in force:
            done.append({"component": c.id, "state": "ready", **{k: state[k] for k in ("version",) if k in state}})
        else:
            todo.append(c)
    _room(sum(megabytes(c.size) for c in todo))
    net.say = tell
    try:
        for n, c in enumerate(todo, 1):
            blocked = [x["component"] for x in failed if x["component"] in c.needs]
            if blocked:
                failed.append({"component": c.id, "error": f"needs {', '.join(blocked)}, which failed", "fix": f"fivemforge setup {c.id}"})
                continue
            tell(f"[{n}/{len(todo)}] {c.id}: {c.unlocks} ({c.size})")
            try:
                info = c.install() or {}
                after = _probe(c)
                if after.get("ready"):
                    done.append({"component": c.id, "state": "installed", **info})
                    continue
                error = {"error": after.get("problem") or "still not ready after the install", "fix": after.get("fix", "")}
            except ForgeError as e:
                error = {"error": str(e), "fix": e.fix, **({"next": e.next} if e.next else {}), **e.extra}
            except OSError as e:
                error = {"error": f"{type(e).__name__}: {e}", "fix": "close programs that hold the file and look at the free space, then run it again"}
            failed.append({"component": c.id, **error})
            tell(f"    did not work: {error['error']}")
    finally:
        net.say = None
    again = " ".join(["fivemforge setup", *(x["component"] for x in failed)])
    return {"ok": not failed, "done": done, "failed": failed, "next": next((x["next"] for x in failed if x.get("next")), again) if failed else 'fivemforge plan "<what you want>"'}


def _room(mb: int) -> None:
    """An archive and what comes out of it: about four times the download."""
    folder = home()
    folder.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(folder).free >> 20
    if mb and free < 4 * mb:
        raise ForgeError(f"{free} MB are free where the forge keeps its tools, {4 * mb} are needed: {folder}",
                         "make room, take a smaller pack, or move the forge's folder to another drive", next="fivemforge setup --list")


# ---- doctor ----------------------------------------------------------------------------------------------------------------

def _findings(rows: dict[str, dict]) -> list[dict]:
    """[{what, fix, bad?, do?}], the most important first. `do` repairs it without asking anybody."""
    out: list[dict] = []
    if sys.version_info < (3, 12):
        out.append({"bad": True, "what": f"Python {sys.version.split()[0]} is too old", "fix": "install Python 3.12 or newer, then run the installer again"})
    for name, path in (config().get("tools") or {}).items():
        if not Path(path).exists():
            out.append({"what": f"the configured {name} is gone: {path}", "fix": f"fivemforge config tools.{name}=", "do": lambda n=name: _forget(n)})
    for c in COMPONENTS.values():
        state = rows[c.id]
        if state.get("problem"):
            out.append({"bad": True, "what": f"component {c.id}: {state['problem']}", "fix": state["fix"], "do": lambda c=c: _again(c)})
        elif state.get("ready") and state.get("fix"):
            out.append({"what": f"{c.id} is out of date: {state.get('version', '')}", "fix": state["fix"], "do": lambda c=c: _again(c)})
    lacking = [c for c in _order(pack("scripts")) if not rows[c.id].get("ready")]
    if lacking:
        out.append({"what": f"not set up yet: {', '.join(c.id for c in lacking)}, about {sum(megabytes(c.size) for c in lacking)} MB. Without them nothing can be tested here",
                    "fix": "fivemforge setup", "do": lambda: _bring_all([c.id for c in lacking])})
    target = installing.launcher_target()
    if target and not (target / "fivemforge").is_file():
        out.append({"what": f"`fivemforge` starts a folder that is gone: {target}", "fix": "fivemforge install", "do": lambda: installing.install()})
    elif target == installing.ROOT and any(s["state"] != "match" for s in installing.skills()):
        out.append({"what": "an AI agent on this PC reads an older copy of the skill", "fix": "fivemforge install", "do": lambda: installing.install()})
    return out


def _forget(name: str) -> None:
    set_config(tools={k: v for k, v in (config().get("tools") or {}).items() if k != name} or None)


def _again(c: Component) -> None:
    c.install()
    after = c.probe()
    if not after.get("ready") or after.get("fix"):
        raise ForgeError(f"{c.id} is still not right after the install", after.get("fix") or f"fivemforge setup {c.id} --force")


def _bring_all(names: list[str]) -> None:
    got = bring(names)
    if not got["ok"]:
        raise ForgeError("; ".join(f"{x['component']}: {x['error']}" for x in got["failed"]), got["failed"][0].get("fix", ""), next=got["next"])


@command("doctor", "What works on this PC, what is missing and the command that fixes it; --fix repairs it", "start",
         args=[arg("--fix", action="store_true", help="repair what can be repaired: downloads and rebuilds what the default pack lacks"),
               arg("--full", action="store_true", help="every component and tool with paths")],
         examples=["fivemforge doctor", "fivemforge doctor --fix", "fivemforge doctor --full"],
         notes="Exit 1 only when the forge itself is broken. Components for other work are listed under not_set_up, they are no fault.")
def doctor(a) -> dict:
    load()
    rows = {c.id: _probe(c) for c in COMPONENTS.values()}
    found, fixed = _findings(rows), []
    if a.fix:
        for f in found:
            if f.get("do"):
                try:
                    f["do"]()
                    fixed.append(f["what"])
                except (ForgeError, OSError) as e:
                    f.update(what=f"{f['what']}; the repair failed: {e}", fix=getattr(e, "next", "") or getattr(e, "fix", "") or f["fix"])
        rows = {c.id: _probe(c) for c in COMPONENTS.values()}
        found = [f for f in found if f["what"] not in fixed]
    problems, warnings = ([{k: f[k] for k in ("what", "fix")} for f in found if bool(f.get("bad")) == bad] for bad in (True, False))
    from .. import net
    loading = net.running()
    out = {"ok": not problems, "forge": "FiveM-Forge", "version": __version__, "home": str(home()),
           **({"fixed": fixed} if a.fix else {}), "ready": [n for n, r in rows.items() if r.get("ready")],
           "not_set_up": {c.id: f"{c.unlocks} ({c.size})" for c in COMPONENTS.values() if not rows[c.id].get("ready")},
           "problems": problems, "warnings": warnings, **({"downloading": loading} if loading else {})}
    if a.full:
        from .core import public_config
        out.update(components=[{"component": c.id, "unlocks": c.unlocks, "size": c.size, **rows[c.id]} for c in COMPONENTS.values()],
                   launcher={"folder": str(installing.bin_dir()), "starts": str(installing.launcher_target() or "") or None}, skills=installing.skills(),
                   mcp={"mcpServers": {"fivemforge": {"command": sys.executable, "args": [str(installing.ROOT / "forge_mcp.py")]}}},
                   config=public_config(), python={"version": sys.version.split()[0], "path": sys.executable},
                   tools={t: which(t) for t in ("git", "node", "dotnet", "blender", "zig", "stylua", "ffmpeg", "magick")})
    out["next"] = 'fivemforge plan "<what you want>"'
    if problems or warnings:
        out["next"] = (problems + warnings)[0]["fix"] if a.fix else "fivemforge setup" if any(f["fix"] == "fivemforge setup" for f in warnings) else "fivemforge doctor --fix"
    return out


# ---- coming and going ------------------------------------------------------------------------------------------------------

LINKS = [arg("--no-path", action="store_true", help="leave the PATH of the user alone"),
         arg("--no-skill", action="store_true", help="leave the AI agents on this PC alone")]


@command("install", "Make `fivemforge` a command of this PC and give its skill to the AI agents here; again after moving the folder", "forge",
         args=[*LINKS, arg("--dry-run", action="store_true", help="only say what would be written")],
         examples=["fivemforge install", "fivemforge install --dry-run"],
         notes="Writes a launcher, one entry in the PATH of this user and the skill copies; `fivemforge uninstall` takes the same away.")
def install(a) -> dict:
    if a.dry_run:
        return {"would_write": installing.plan(not a.no_path, not a.no_skill), "next": "fivemforge install"}
    return {**installing.install(not a.no_path, not a.no_skill), "next": "fivemforge doctor"}


@command("uninstall", "Take away the launcher, its PATH entry and the skill copies; the forge's own folder stays", "forge",
         args=LINKS, examples=["fivemforge uninstall"], notes="To free the space first: fivemforge clean everything --yes")
def uninstall(a) -> dict:
    got = installing.uninstall(not a.no_path, not a.no_skill)
    return {**got, "note": f"delete the folder {got['left']} to remove the rest: the forge has nothing anywhere else"}


# What can go, by how it comes back.
KEPT = {
    "cache": ("downloads, sources and pictures; made again when needed", ("cache", "tmp", "ui", "listen", "minimap", "search.db")),
    "tools": ("built and downloaded programs, frameworks and tables; `fivemforge setup` brings them back", ("tools", "frameworks", "data")),
}


def _size(path: Path) -> int:
    if not path.is_dir():
        return path.stat().st_size if path.is_file() else 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


@command("clean", "How much space the forge takes, and what of it can go", "forge",
         args=[arg("what", nargs="?", choices=[*KEPT, "everything"], help="cache, tools or everything; nothing: only say how big each is"),
               arg("--yes", action="store_true", help="delete it; without, it only says what would go")],
         examples=["fivemforge clean", "fivemforge clean cache --yes"],
         notes="Test servers, their databases and your settings are never touched.")
def clean(a) -> dict:
    names = list(KEPT) if a.what in (None, "everything") else [a.what]
    paths = {n: [p for x in KEPT[n][1] if (p := home() / x).exists()] for n in names}
    mb = {n: round(sum(map(_size, ps)) / 1e6) for n, ps in paths.items()}
    if not a.what or not a.yes:
        other = sorted(p.name for p in home().iterdir() if not any(p.name in x for _, x in KEPT.values())) if home().is_dir() else []
        return {"home": str(home()), "can_go": {n: {"mb": mb[n], "what": KEPT[n][0]} for n in names}, "stays": other,
                "next": f"fivemforge clean {a.what or 'cache'} --yes"}
    left = []
    for p in (p for ps in paths.values() for p in ps):
        if not (p.is_symlink() or p.is_junction()):     # somebody put it elsewhere on purpose
            _delete(p, left)
    freed = sum(mb.values()) - round(sum(_size(p) for ps in paths.values() for p in ps) / 1e6)
    return {"ok": not left, "freed_mb": freed, **({"in_use": left[:10], "note": "a program holds these; close it and run this again"} if left else {}),
            "next": "fivemforge setup" if "tools" in names else "fivemforge doctor"}


def _delete(path: Path, left: list[str]) -> None:
    """Deletes what it can. The Python the forge runs on stays: a program cannot delete itself on Windows."""
    keep = Path(sys.executable).resolve()
    if path.is_dir() and not path.is_symlink() and not path.is_junction():
        if keep.is_relative_to(path.resolve()) and keep.parent == path.resolve():
            return
        for p in list(path.iterdir()):
            _delete(p, left)
        try:
            path.rmdir()
        except OSError:
            pass        # something in it stayed
        return
    try:
        path.unlink()       # a link goes, what it points to stays
    except OSError:
        try:
            path.chmod(0o666)
            path.unlink()
        except OSError:
            left.append(str(path))
