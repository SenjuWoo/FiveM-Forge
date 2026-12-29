"""The real server binary as a manifest and server.cfg checker. No licence key is needed: both editions read everything first.

They run on a skeleton in a temporary folder: the real manifests and .cfg files, every other file empty. The licence key,
passwords and endpoints are taken out of the copy, so nothing registers anywhere and nothing is written into the project. The program
listens on 127.0.0.1 alone.

Enhanced ends by itself and names wrong files, unknown commands and bad values. Legacy stays open on the fatal licence
message and is killed there; it adds outdated manifests.
"""
from __future__ import annotations

import re
import shutil
import tempfile
import time
from pathlib import Path

from ..resources import MANIFESTS, SKIP_DIRS, Resource, find_resources, is_resource
from ..util import ForgeError, read_text
from . import artifacts, cfg, is_server, logs, quote
from .process import LOOPBACK, argv_for, run_until

BASE = 'set sv_registerMulticastDns false\nsv_master1 ""\n'  # the endpoints stand on the command line
LEFT_OUT = {"endpoint_add_tcp", "endpoint_add_udp", "ensure", "start", "sv_master1", "generate_handshake_key", "load_handshake_key"}


def _skeleton(src: Path, dest: Path) -> int:
    """Folders and names of a tree; manifests with content, everything else empty. Returns the number of files."""
    n, stack = 0, [(src, dest)]
    while stack:
        a, b = stack.pop()
        b.mkdir(parents=True, exist_ok=True)
        for p in a.iterdir():
            if p.is_dir():
                if p.name not in SKIP_DIRS:
                    stack.append((p, b / p.name))
            elif p.name in MANIFESTS:
                shutil.copyfile(p, b / p.name)
                n += 1
            else:
                (b / p.name).touch()
                n += 1
    return n


def _clean_cfg(server: Path, dest: Path) -> dict[tuple, cfg.Line]:
    """Copies server.cfg and what it executes with the same line numbers; returns {command text: line} to find findings again."""
    parsed = cfg.parse(server)
    where: dict[tuple, cfg.Line] = {}
    for x in parsed.lines:
        where.setdefault((x.name, *x.args), x)
    for name in parsed.files:
        if name.startswith("@"):
            continue
        out = []
        for raw in read_text(server / name).split("\n"):
            if re.search(r"(?i)licen[cs]ekey|password|token|secret|webhook|api_?key|connection_string", raw) or cfg.SECRET.search(raw):
                out.append("")
                continue
            parts = [(((cfg.tokenize(part) or [""])[0]).lower(), part) for _, part, _ in cfg.commands(raw)]  # `a; b` are two commands
            out.append("; ".join(part for word, part in parts if word not in LEFT_OUT) if LEFT_OUT & {word for word, _ in parts} else raw)
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(out), encoding="utf-8")
    first = dest / "server.cfg"
    first.write_text(read_text(first).rstrip("\n") + "\n" + BASE, encoding="utf-8")
    return where


# message of the server -> (rule, what to do); groups: r resource, f file, c command text
KNOWN = [
    (
        r"(?P<r>\S+) failed to load: Could not parse resource metadata file .*?: (?P<m>\S+/(?:fxmanifest|__resource)\.lua:(?P<l>\d+): .*)",
        "MANIFEST",
        "fix the syntax of the manifest",
    ),
    (
        r"Failed to (?:preload manifest for|load) resource (?P<r>\S+?)\. Error: File \"fxmanifest\.lua\" not found",
        "NO-MANIFEST",
        "add an fxmanifest.lua, or move the folder out of resources",
    ),
    (
        r"Failed to (?:preload manifest for|load) resource (?P<r>\S+?)\. Error: (?P<m>.*?\]:(?P<l>\d+): .*|.*)",
        "MANIFEST",
        "fix the syntax of the manifest",
    ),
    (r"Unknown file in resource (?P<r>\S+): (?P<f>.+)", "FILE", "fix the path, or remove the line"),
    (r"(?P<r>\S+) does not have a resource manifest", "NO-MANIFEST", "add an fxmanifest.lua, or move the folder out of resources; specs of the whole server belong in <server>/tests"),
    (r"(?P<r>\S+) has an outdated manifest", "OLD-MANIFEST", "rename __resource.lua to fxmanifest.lua and use fx_version 'cerulean'"),
    (r"(?P<r>\S+) exists in more than one place \((?P<m>.*)\)", "DUPLICATE", "delete one of the folders"),
    (r"Resource with name '(?P<r>[^']+)' already exists", "DUPLICATE", "delete one of the folders"),
    (r"\[(?P<r>[^\]]+)\] is a category, but has a resource manifest", "CATEGORY", "a folder in [brackets] only groups resources; move the manifest"),
    (r"Resource '[^']*/\[(?P<r>[^\]]+)\]' is in a category folder", "CATEGORY", "a folder in [brackets] only groups resources; move the manifest"),
    (r"Error while executing a command from the config, Line: (?P<c>.*), Error: (?P<m>.*)", "CFG", ""),
    (r"The config variable (?P<v>\S+) could not be set to (?P<m>.*)", "CFG", ""),
    (r"(?:No such config file: |Server config not found at )(?P<e>.+)", "CFG-FILE", "add the file or remove the exec line"),
    (r"Increasing size of pool \"(?P<p>[^\"]+)\" is not allowed", "CFG", "remove the line"),
    (r"Size increase for pool \"(?P<p>[^\"]+)\" exceeds limit", "CFG", "use a smaller number"),
    (r"(?P<v>sv_enforceGameBuild) is used with an invalid value", "CFG", "remove the line; Enhanced runs the newest build"),
    (r"(?P<v>sv_maxClients) is set to \d+, but your license only allows", "", ""),  # the scan has no key, so this says nothing
]
LEVELS = {"OLD-MANIFEST": "warning", "NO-MANIFEST": "warning", "DUPLICATE": "error", "CATEGORY": "warning"}
# The last one speaks about this PC while it is busy, not about the files.
EXPECTED = re.compile(r"license|sv_licenseKey|Server shutdown|(errors?|warnings?) (was|were) encountered|thread hitch warning", re.I)


def _finding(row: dict, by: dict[str, Resource], where: dict[tuple, cfg.Line], root: Path) -> dict | None:
    text = row["text"]
    for rx, rule, fix in KNOWN:
        m = re.search(rx, text)
        if not m:
            continue
        if not rule:
            return None
        g = m.groupdict()
        out = {"rule": rule, "level": LEVELS.get(rule, row["level"])}
        res = by.get(g.get("r") or "")
        if res:
            place = res.path.relative_to(root).as_posix() if res.path != root else res.name
            line = int(g["l"]) if g.get("l") else 0
            if g.get("f") and res.manifest_path:
                line = next((e.line for rows in res.manifest.meta.values() for e in rows if e.value == g["f"]), 0)
            out["at"] = f"{place}/{res.manifest_path.name if res.manifest_path else ''}" + (f":{line}" if line else "")
        hit = None
        if g.get("c"):
            words = cfg.tokenize(g["c"])
            hit = where.get(tuple(words)) or next((x for k, x in where.items() if words and k[0] == words[0]), None)
        elif g.get("v"):
            hit = next((x for x in reversed(where.values()) if x.convar and x.convar[0].lower() == g["v"].lower()), None)
        elif g.get("p"):
            hit = next((x for k, x in where.items() if k[0] == "increase_pool_size" and k[1:2] == (g["p"],)), None)
        elif g.get("e"):
            hit = where.get(("exec", g["e"].strip()))
        if hit:
            out["at"] = f"{hit.file}:{hit.line}"
        if g.get("e") and "secrets" in g["e"]:
            out["level"], fix = "info", "copy secrets.example.cfg to secrets.cfg and fill it in"
        out["message"] = (
            f"{g['f']} is listed but not there"
            if g.get("f")
            else f"{g['c']}: {g['m']}"
            if g.get("c")
            else g["m"]
            if rule == "MANIFEST"
            else f"{g['r']} has no fxmanifest.lua, so the server skips it"
            if rule == "NO-MANIFEST"
            else text
        )
        return {**out, **({"fix": fix} if fix else {})}
    return (
        None
        if EXPECTED.search(text)
        else {"rule": "SERVER", "level": row["level"], "message": text, **{k: v for k, v in logs.explain(text).items() if k == "fix"}}
    )


def _complete(lines: list[str]) -> bool:
    return any("anning resources" in x for x in lines)


def scan(target: Path, edition: str, build: int | None = None, timeout: float = 180, exe: Path | None = None) -> dict:
    """Findings of the real server for a server folder, a resources folder or one resource. It takes a second; the first start of the
    program on a busy PC, with a virus scanner reading it, took 20 and once more than 60."""
    root = Path(target).resolve()
    if not root.is_dir():
        raise ForgeError(f"no such folder: {target}", "give a server folder, a resources folder or a resource")
    if not exe:  # else a build that is not among the installed ones yet
        build, exe = artifacts.require(edition, build)
    server = is_server(root)
    source = root / "resources" if server or (root / "resources").is_dir() and not is_resource(root) else root
    found = find_resources(source) if source.is_dir() else []
    with tempfile.TemporaryDirectory(prefix="forge-scan-", ignore_cleanup_errors=True) as td:
        copy = Path(td)
        if source.is_dir():
            _skeleton(source, copy / "resources" / (root.name if is_resource(root) else ""))
        where = {}
        if server:
            where = _clean_cfg(root, copy)
        else:
            (copy / "server.cfg").write_text(BASE, encoding="utf-8")
        argv = argv_for(edition, exe, *LOOPBACK)
        for n in range(8):  # one start in about ten of Legacy loses all it printed but its last line, and more on a PC under load
            time.sleep(0.3 * n)
            r = run_until(argv, copy, logs.FATAL, timeout)
            if r["ended"] == "timeout" or _complete(r["lines"]):
                break
    if r["ended"] == "timeout":
        raise ForgeError(f"the {edition} server gave no result within {timeout:.0f} s",
                         "the first start after an install takes longest, because the virus scanner reads the program: run it again",
                         next=f"fivemforge server scan {quote(root)}", last_lines=r["lines"][-8:])
    by = {x.name: x for x in found}
    small = server and cfg.slots(cfg.parse(root)) <= 8
    seen, rows = set(), []
    for raw in r["lines"]:
        p = logs.parse(re.sub(rf"(?i){re.escape(copy.as_posix())}/?", "", raw.replace("\\", "/")))
        if p["level"] == "info" or small and "sv_maxClients was adjusted to 8" in p["text"]:  # said with every sv_devMode true
            continue
        f = _finding(p, by, where, root)
        key = f and (f["rule"], f.get("at"), "" if f["rule"] == "MANIFEST" and f.get("at") else f["message"])
        if f and key not in seen:
            seen.add(key)
            rows.append(f)
    if not _complete(r["lines"]):
        raise ForgeError(f"the {edition} server stopped before it read the resources", "last_lines says what it printed; run it again when that is empty",
                         exit_code=r["code"], last_lines=r["lines"][-8:])
    if server:  # the server ends at the missing licence key, before it starts a resource and looks for what that one needs
        rows += [
            {"rule": f["rule"], "level": f["level"], "at": f"{f['file']}:{f['line']}", "message": f["message"], "fix": f["fix"]}
            for f in cfg.check(root, edition, found)
            if f["rule"] == "CFG-DEPENDENCY"
        ]
    rows.sort(key=lambda f: ("error", "warning", "info").index(f["level"]))
    return {"edition": edition, "build": build, "resources": len(found), "findings": rows, "scan_seconds": r["seconds"]}
