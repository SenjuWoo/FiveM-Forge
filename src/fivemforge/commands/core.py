"""doctor, capabilities, setup, config: what the forge can do here and how to unlock the rest."""
from __future__ import annotations

import sys
from pathlib import Path

from .. import __version__
from ..registry import COMMANDS, COMPONENTS, GROUPS, arg, command
from ..util import ROOT, ForgeError, config, home, is_checkout, set_config, sha256, which

EXIT_CODES = {"0": "ok", "1": "findings", "2": "named failure or usage", "3": "forge bug", "130": "interrupted"}
SKILL_DIRS = (".claude/skills", ".agents/skills")


def welcome() -> dict:
    return {"forge": "FiveM-Forge", "version": __version__,
            "next": 'fivemforge plan "<what you want to make or fix>"',
            "also": ["fivemforge doctor", "fivemforge capabilities"]}


def _options(c) -> list[dict]:
    rows = []
    for a in c.args:
        o = a.options
        row = {"name": a.names[0]}
        if o.get("choices"):
            row["choices"] = list(o["choices"])
        if o.get("help"):
            row["help"] = o["help"]
        if not a.names[0].startswith("-") and o.get("nargs") not in ("?", "*"):
            row["required"] = True
        if o.get("default") not in (None, False, []):
            row["default"] = o["default"]
        rows.append(row)
    return rows


@command("capabilities", "Every command in one line; with a name, that command's options", "start",
         args=[arg("name", nargs="?", help="a command"), arg("--full", action="store_true", help="options of every command")],
         examples=["fivemforge capabilities", "fivemforge capabilities check"])
def capabilities(a) -> dict:
    head = {"forge": "FiveM-Forge", "version": __version__}
    if a.name:
        c = COMMANDS.get(a.name)
        if not c:
            raise ForgeError(f"no command {a.name!r}", "fivemforge capabilities", next="fivemforge capabilities")
        return {**head, "command": c.name, "help": c.help, "options": _options(c), "examples": c.examples,
                **({"notes": c.notes} if c.notes else {})}
    if a.full:
        return {**head, "commands": [{"command": c.name, "group": c.group, "help": c.help, "options": _options(c)}
                                     for c in COMMANDS.values()]}
    groups = {g: {c.name: c.help for c in COMMANDS.values() if c.group == g} for g in GROUPS}
    return {**head, "commands": {g: v for g, v in groups.items() if v}, "exit_codes": EXIT_CODES,
            "next": "fivemforge capabilities <command>"}


def skill_drift() -> list[dict]:
    """Installed skill copies whose content differs from this checkout (by hash, never by version stamp)."""
    src = ROOT / "skills" / "fivem-forge"
    if not is_checkout() or not src.is_dir():
        return []

    def tree(d: Path) -> dict:
        return {p.relative_to(d).as_posix(): sha256(p) for p in d.rglob("*") if p.is_file()}
    want = tree(src)
    return [{"path": str(dst), "state": "match" if tree(dst) == want else "differs"}
            for dst in (Path.home() / d / "fivem-forge" for d in SKILL_DIRS) if dst.is_dir()]


def public_config() -> dict:
    """The config without secrets."""
    return {k: ("set" if any(w in k.lower() for w in ("key", "password", "token")) else v) for k, v in config().items()}


@command("doctor", "What works on this PC, what is missing and the command that fixes it", "start",
         args=[arg("--full", action="store_true", help="every component and tool with paths")],
         examples=["fivemforge doctor", "fivemforge doctor --full"],
         notes="Exit 1 only when the forge itself is broken. Missing optional components are warnings.")
def doctor(a) -> dict:
    problems, warnings, rows = [], [], []
    if sys.version_info < (3, 10):
        problems.append({"what": f"Python {sys.version.split()[0]} is too old", "fix": "install Python 3.10 or newer"})
    for c in COMPONENTS.values():
        try:
            r = c.probe()
        except Exception as e:  # noqa: BLE001 - a probe must never take the doctor down
            r = {"ready": False, "fix": f"fivemforge setup {c.id} --force"}
            problems.append({"what": f"component {c.id}: probe failed ({type(e).__name__}: {e})", "fix": r["fix"]})
        rows.append({"component": c.id, "unlocks": c.unlocks, "size": c.size, **r})
        if not r.get("ready"):
            warnings.append({"what": f"{c.id} is not set up", "unlocks": c.unlocks, "size": c.size,
                             "fix": r.get("fix") or f"fivemforge setup {c.id}"})
    skills = skill_drift()
    warnings += [{"what": f"installed skill differs from this checkout: {s['path']}", "fix": "run Install.ps1 -SkipTests"}
                 for s in skills if s["state"] != "match"]
    for name, path in (config().get("tools") or {}).items():
        if not Path(path).exists():
            warnings.append({"what": f"configured tool is gone: {name} = {path}", "fix": f"fivemforge config tools.{name}="})
    out = {"ok": not problems, "forge": "FiveM-Forge", "version": __version__, "home": str(home()),
           "ready": [r["component"] for r in rows if r.get("ready")],
           "missing": [r["component"] for r in rows if not r.get("ready")],
           "problems": problems, "warnings": warnings if a.full else warnings[:8]}
    if a.full:
        out.update(components=rows, skills=skills, config=public_config(), python=sys.version.split()[0],
                   tools={t: which(t) for t in ("git", "node", "dotnet", "blender", "zig", "stylua", "ffmpeg", "magick")})
    out["next"] = (problems or warnings or [{"fix": 'fivemforge plan "<what you want>"'}])[0]["fix"]
    return out


@command("setup", "Download or build optional components (test engine, data, asset tools, test server)", "start",
         args=[arg("component", nargs="*", help="component ids; none = the default set; 'all' = every one"),
               arg("--force", action="store_true", help="reinstall even when ready"),
               arg("--list", action="store_true", help="only list components")],
         examples=["fivemforge setup --list", "fivemforge setup", "fivemforge setup sim rage"])
def setup(a) -> dict:
    if a.list:
        return {"components": [{"id": c.id, "unlocks": c.unlocks, "size": c.size, "default": c.default, "needs": c.needs,
                                "ready": bool(c.probe().get("ready"))} for c in COMPONENTS.values()]}
    names = a.component or [c.id for c in COMPONENTS.values() if c.default]
    if "all" in names:
        names = list(COMPONENTS)
    unknown = [n for n in names if n not in COMPONENTS]
    if unknown:
        raise ForgeError(f"no component {', '.join(unknown)}", f"choose from {', '.join(COMPONENTS)}", next="fivemforge setup --list")
    order: list[str] = []

    def add(n):
        for d in COMPONENTS[n].needs:
            add(d)
        if n not in order:
            order.append(n)
    for n in names:
        add(n)
    done, failed = [], []
    for n in order:
        c = COMPONENTS[n]
        before = c.probe()
        if before.get("ready") and not before.get("fix") and not (a.force and n in names):
            done.append({"component": n, "state": "ready", **{k: before[k] for k in ("version",) if k in before}})
            continue
        try:
            info = c.install() or {}
            after = c.probe()
            if after.get("ready"):
                done.append({"component": n, "state": "installed", **info})
            else:
                failed.append({"component": n, "error": after.get("fix") or "still not ready after the install"})
        except ForgeError as e:
            failed.append({"component": n, "error": str(e), "fix": e.fix, **e.extra})
    return {"ok": not failed, "done": done, "failed": failed}


@command("config", "Show or change personal settings (kept out of the repo)", "forge",
         args=[arg("pair", nargs="*", help="key=value to set, key= to remove")],
         examples=["fivemforge config", "fivemforge config tools.blender=C:/Blender/blender.exe"],
         notes="Known keys: server (default server folder), gta (GTA V folder), author, tools.<name>, offline=true (no downloads: commands stop and name the address). "
               "A server licence key is never stored here; it goes into that server's own secrets.cfg.")
def config_cmd(a) -> dict:
    for p in a.pair:
        k, sep, v = p.partition("=")
        if not sep:
            raise ForgeError(f"expected key=value, got {p!r}", "fivemforge config author=Name")
        if "licen" in k.lower():
            raise ForgeError("the licence key belongs in the server folder, not here",
                             "put `sv_licenseKey <key>` in that server's secrets.cfg")
        if k.startswith("tools."):
            tools = dict(config().get("tools") or {})
            tools[k[6:]] = v
            set_config(tools={t: x for t, x in tools.items() if x} or None)
        else:
            set_config(**{k: v or None})
    return {"path": str(home() / "config.json"), "config": public_config()}
