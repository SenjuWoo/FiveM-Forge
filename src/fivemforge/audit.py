"""Read-only search for backdoors in code of others, and a SHA-256 baseline that shows what changed later.

    scan(folder)                -> Scan: .findings, .files, .unreadable
    fingerprint(folder)         -> {relative path: sha256}

Nothing that is scanned runs. A finding is a suspect with file and line, not a verdict. The patterns describe how droppers
work, so they do not depend on file names, keys or domains, which change; those are in knowledge/audit.json as a bonus.
"""
from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cache, lru_cache
from pathlib import Path

from .auditjs import javascript
from .auditlua import CDN, lua
from .jslite import line_of
from .leaks import WEBHOOK
from .resources import Resource
from .util import KNOWLEDGE, load_json, read_text, sha256

LEVELS = ["critical", "high", "medium"]

RULES = {  # id -> (level, what it is, what to do)
    "KNOWN-MARKER": ("critical", "a name only a known FiveM backdoor uses", "treat the server as taken over: `fivemforge guide security#After a backdoor`"),
    "KNOWN-HOST": ("critical", "the address of a known backdoor panel", "treat the server as taken over: `fivemforge guide security#After a backdoor`"),
    "TXADMIN-TAMPERED": ("critical", "txAdmin's own monitor resource was changed", "install a fresh server build; do not repair the file by hand"),
    "REMOTE-CODE": ("high", "text from the network is executed as code", "remove the resource; who controls that address controls the server"),
    "XOR-STRINGS": ("high", "strings are hidden with XOR and rebuilt at run time, the usual dropper", "remove the file, then look for the same pattern in every other resource"),
    "HIDDEN-SCRIPT": ("high", "the manifest loads a script that is meant not to be seen", "remove the entry and the file it names"),
    "BYTECODE": ("high", "compiled Lua where source is expected", "ask for the source; nobody can review this"),
    "SPREADS": ("high", "writes scripts or manifests of resources", "remove it unless it is a build tool you chose"),
    "ESCAPED-STRING": ("high", "a long string written as byte escapes", "decode it without running it and read what it says"),
    "STEALS-SECRETS": ("high", "reads server secrets and talks to the network", "remove it, then change the secrets"),
    "GRANTS-ADMIN": ("high", "gives a fixed player admin rights", "remove the line"),
    "NET-WRITES-CODE": ("high", "saves text from the network as a script", "remove it; the next restart runs whatever that address sent"),
    "WRITES-OTHERS": ("high", "writes scripts into another resource", "remove it and compare that resource with its original"),
    "HIDDEN-NAME": ("high", "calls a function by a name put together from pieces, so that a search does not find it", "remove the resource; honest code writes the name"),
    "REMOTE-COMMAND": ("high", "a player's or a website's text runs as a command of the server console", "remove it; every console command can be sent that way"),
    "HIDDEN-ADMIN": ("high", "one fixed player gets more than all others", "remove it, unless the identifier is your own"),
    "BUILT-CODE": ("medium", "executes code it puts together at run time", "find out what the string holds before you start the resource"),
    "OBFUSCATED": ("medium", "obfuscated source", "paid scripts do this too, but from an unknown source it hides something: ask for readable code"),
    "OFF-SCREEN": ("medium", "code pushed out of view by a long run of blanks", "scroll right and read it"),
    "WEBHOOK": ("medium", "a Discord webhook in the code: your logs go to its owner, and it is easy to steal", "use your own from a convar in server.cfg"),
    "SYSTEM-COMMAND": ("medium", "starts programs on the machine", "read what it starts; a game script has no need for it"),
    "SUSPECT-NAME": ("medium", "a file name droppers use", "compare the file with the original release"),
    "PROGRAM-FILE": ("medium", "a program inside a resource", "delete it; resources need no programs"),
    "REMOTE-PAGE": ("medium", "a page or script loaded from somebody's own host", "copy it into the resource, so that it cannot change behind your back"),
}

TEXT = {".lua", ".js", ".ts", ".mjs", ".cjs", ".cs", ".cfg", ".json", ".html", ".htm"}
CODE = {".js", ".ts", ".mjs", ".cjs", ".html", ".htm"}
PROGRAMS = {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".scr", ".msi", ".lnk", ".com", ".jar", ".dll", ".hta", ".wsf"}
SKIP = {".git", ".forge", "cache"}
MAX = 16 * 1024 * 1024

# (rule, suffixes, text that has to be there first, pattern)
PATTERNS = [
    ("XOR-STRINGS", CODE, "fromCharCode", re.compile(r"String\s*(?:\.\s*|\[\s*['\"])fromCharCode(?:['\"]\s*\])?\s*\(\s*[\w$]+\s*\[\s*[\w$]+\s*\]\s*\^\s*[\w$]+")),
    ("REMOTE-CODE", CODE, "http", re.compile(r"\bhttps?['\"]?\)?\s*\.\s*(?:get|request)\s*\([\s\S]{0,600}?\b(?:eval|new\s+Function|runInThisContext|runInNewContext)\s*\(\s*(?!['\"`)])")),
    ("REMOTE-CODE", CODE, "fetch", re.compile(r"\bfetch\s*\([^;{}]{0,300}\)[\s\S]{0,300}?\b(?:eval|new\s+Function|runInThisContext)\s*\(\s*(?!['\"`)])")),
    ("BUILT-CODE", CODE, "", re.compile(r"\b(?:eval|new\s+Function|runInThisContext)\s*\(\s*(?:atob|unescape|decodeURIComponent|Buffer\s*\.\s*from|String\s*\.\s*fromCharCode)\s*\(")),
    ("SPREADS", {".js", ".ts", ".mjs", ".cjs"}, "write", re.compile(r"\b(?:writeFile|writeFileSync|appendFile|appendFileSync)\s*\([^;\n]{0,200}(?:fxmanifest|__resource)\.lua")),
    ("SYSTEM-COMMAND", {".js", ".ts", ".mjs", ".cjs"}, "child_process", re.compile(r"require\(\s*['\"](?:node:)?child_process['\"]\s*\)|from\s+['\"](?:node:)?child_process['\"]")),
    ("SYSTEM-COMMAND", {".cs"}, "Process", re.compile(r"\bProcess\s*\.\s*Start\s*\(|new\s+ProcessStartInfo\b")),
    ("REMOTE-CODE", {".cs"}, "Assembly", re.compile(r"\bAssembly\s*\.\s*Load\s*\([^;]*(?:Download|GetByteArray|ReadAs|FromBase64)|(?:DownloadData|GetByteArrayAsync)\s*\([\s\S]{0,600}?\bAssembly\s*\.\s*Load\s*\(")),
    ("ESCAPED-STRING", {".lua"}, "\\x", re.compile(r"(?:\\x[0-9a-fA-F]{2}){12,}")),
    ("ESCAPED-STRING", {".lua"}, "\\", re.compile(r"(?:\\\d{2,3}){16,}")),
    ("OBFUSCATED", {".lua"}, "", re.compile(r"Luraph Obfuscator|\bLPH_[A-Z_]{4,}|\bIronBrew\b|\bMoonSec\b|\bPSU\|")),
    ("WEBHOOK", {".lua"} | CODE, "/webhooks/", WEBHOOK),
    ("GRANTS-ADMIN", {".lua"} | CODE, "add_", re.compile(r"add_(?:principal|ace)\s+identifier\.(?:steam|license2?|discord|fivem|xbl|live|ip):[\w.:]{5,}")),
]
SECRET = re.compile(r"GetConvar\(\s*['\"](?:rcon_password|sv_licenseKey|sv_tebexSecret)['\"]|['\"/\\]admins\.json['\"]")
NETWORK = re.compile(r"PerformHttpRequest|\bfetch\s*\(|\bhttps?['\"]?\)?\s*\.\s*(?:get|request)\s*\(|\baxios\b")
REMOTE_PAGE = re.compile(r"<(?:script|iframe)\b[^>]*\bsrc\s*=\s*[\"'](?:https?:)?//([^/\"':]+)", re.I)
MONITOR = re.compile(r"(?:^|/)monitor/resource/[^/]+\.(?:lua|js)$")


@dataclass
class Scan:
    files: int = 0
    findings: list[dict] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)   # escrowed: nobody but the platform can read them


@cache
def indicators() -> dict:
    d = load_json(KNOWLEDGE / "audit.json")
    return {"markers": re.compile(r"\b(?:" + "|".join(map(re.escape, d["markers"])) + r")\b"), "words": d["markers"],
            "hosts": re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(x) for x in d["domains"] + d["addresses"]) + r")(?![\w-])", re.I),
            "ends": [x.lower() for x in d["domains"] + d["addresses"]], "names": set(d["dropper_names"])}


def listing(root: Path) -> list[tuple[str, Path]]:
    """Every file below root as (relative path, path), without version control and the server's cache."""
    out = []
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for n in sorted(names):
            p = Path(base, n)
            out.append((p.relative_to(root).as_posix(), p))
    return out


def scan(root: Path) -> Scan:
    root = Path(root)
    one = root.is_file()
    out = Scan()
    for rel, path in [(root.name, root)] if one else listing(root):
        low = rel.lower()
        suffix = os.path.splitext(low)[1]
        packed = "node_modules/" in low
        out.files += 1

        def hit(rule: str, line: int = 0, detail: str = "", level: str | None = None) -> None:
            if not any(f["rule"] == rule and f["file"] == rel for f in out.findings[-20:]):
                out.findings.append({"rule": rule, "level": level or RULES[rule][0], "file": rel, "line": line, **({"detail": detail} if detail else {})})

        if suffix in PROGRAMS and not packed and not low.endswith(".net.dll"):
            hit("PROGRAM-FILE", detail=path.name)
        if low.endswith(".net.dll") and not packed:
            out.unreadable.append(f"{rel}: compiled C#, only its source can be read")
        if suffix not in TEXT:
            continue
        try:
            if path.stat().st_size > MAX:
                out.unreadable.append(f"{rel}: larger than 16 MB")
                continue
            raw = path.read_bytes()
        except OSError as e:
            out.unreadable.append(f"{rel}: {e.strerror}")
            continue
        if raw[:4] == b"FXAP":
            out.unreadable.append(f"{rel}: escrowed")
            continue
        if raw[:4] == b"\x1bLua":
            hit("BYTECODE", 1)
            continue
        starts = runs(path) if suffix in STARTED else ()

        def judged(rule: str, *a, starts=starts, hit=hit, **k) -> None:
            if rule not in TOOLING or starts is None:
                hit(rule, *a, **({"level": "medium"} if rule in TOOLING else {}), **k)
            elif starts:
                hit(rule, *a, **k)
        file(rel, suffix, raw.decode("utf-8", "replace"), packed, judged, resource_of(path), starts)
    out.findings.sort(key=lambda f: (LEVELS.index(f["level"]), f["file"], f["line"]))
    return out


TOOLING = {"SPREADS", "SYSTEM-COMMAND", "WRITES-OTHERS", "NET-WRITES-CODE"}   # ordinary in a build script, which the server never starts
STARTED = {".lua", ".js", ".ts", ".mjs", ".cjs", ".cs"}


def _manifest_above(path: Path) -> Path | None:
    return next((d for d in path.parents if (d / "fxmanifest.lua").is_file() or (d / "__resource.lua").is_file()), None)


def resource_of(path: Path) -> str:
    home = _manifest_above(path)
    return home.name if home else ""


@lru_cache(8)
def _started(home: Path, stamp: float) -> dict[str, set[str]]:
    res, out = Resource(home), {}
    for side in ("server", "client"):
        for f in res.script_files(side, {}):
            out.setdefault(f["rel"], set()).add(side)
    return out


def runs(path: Path) -> set[str] | None:
    """The sides on which the manifest above the file starts it. None: no manifest says; a tool that package.json calls is started nowhere."""
    if home := _manifest_above(path):
        listed = next(home / n for n in ("fxmanifest.lua", "__resource.lua") if (home / n).is_file())
        return _started(home, listed.stat().st_mtime).get(path.relative_to(home).as_posix(), set())
    package = path.parent / "package.json"
    return set() if ".github" in path.parts or package.is_file() and path.name in read_text(package) else None


def file(rel: str, suffix: str, text: str, packed: bool, hit, own: str = "", starts=None) -> None:
    known, low = indicators(), text.lower()
    marker = known["markers"].search(text) if any(w in text for w in known["words"]) else None
    if marker:
        hit("TXADMIN-TAMPERED" if MONITOR.search(rel.lower()) else "KNOWN-MARKER", line_of(text, marker.start()), marker[0])
    host = known["hosts"].search(text) if any(x in low for x in known["ends"]) else None
    if host:
        hit("KNOWN-HOST", line_of(text, host.start()), host[0])
    for rule, where, hint, rx in PATTERNS:
        if suffix in where and hint in text and not (packed and rule in ("SYSTEM-COMMAND", "BUILT-CODE")):
            m = next((m for m in rx.finditer(text) if rule != "GRANTS-ADMIN" or not re.search(r"--|//", text[text.rfind("\n", 0, m.start()) + 1:m.start()])), None)
            if m:
                hit(rule, line_of(text, m.start()))
    if suffix in CODE and not packed and len(re.findall(r"\b_0x[0-9a-f]{4,6}\b", text[:200_000])) >= 20:
        hit("OBFUSCATED", 1)
    if suffix in (".lua", ".js") and not packed:
        off_screen(text, hit)
        m = SECRET.search(text)
        if m and "/monitor/" not in f"/{rel.lower()}" and NETWORK.search(text):
            hit("STEALS-SECRETS", line_of(text, m.start()), re.split(r"[^\w.]+", m[0].strip("'\"/\\"))[-1])
    if suffix in (".html", ".htm"):
        for m in REMOTE_PAGE.finditer(text):
            if not CDN.search(m[1]):
                hit("REMOTE-PAGE", line_of(text, m.start()), m[1])
                break
    name = rel.rsplit("/", 1)[-1]
    if name in known["names"] and not packed:
        hit("SUSPECT-NAME", detail=name)
    if name in ("fxmanifest.lua", "__resource.lua"):
        manifest(text, hit)
    if suffix == ".lua":
        lua(text, hit, own, starts)
    elif suffix in CODE and not packed:
        javascript(text, own, hit)


def off_screen(text: str, hit) -> None:
    at = text.find(" " * 150)
    if at < 0:
        at = text.find("\t" * 40)
    while at >= 0:
        end = text.find("\n", at)
        rest = text[at:end if end >= 0 else len(text)]
        start = text.rfind("\n", 0, at) + 1
        code = rest.strip()
        if code and not code.startswith(("--", "//")) and "`" not in text[start:at]:
            hit("OFF-SCREEN", line_of(text, at), code[:60])
            return
        at = text.find(" " * 150, end) if end >= 0 else -1


ENTRY = re.compile(r"""["']([^"'\n]+\.(?:js|lua|cjs|mjs))["']""")


def manifest(text: str, hit) -> None:
    """Dot files, scripts below node_modules or the cache, and an entry commented out with another one behind it."""
    decoy = re.search(r"--\[\[[^\]\n]*\]\][ \t]{20,}[\"'][^\"'\n]*\.(?:js|lua)[\"']", text)
    if decoy:
        hit("HIDDEN-SCRIPT", line_of(text, decoy.start()), decoy[0].split()[-1].strip("\"'"))
        return
    for m in ENTRY.finditer(text):
        parts = m[1].replace("\\", "/").split("/")
        if any(p.startswith(".") and p.strip(".") for p in parts):
            hit("HIDDEN-SCRIPT", line_of(text, m.start()), m[1])
            return
    page = re.search(r"\b(?:ui_page|loadscreen)\s*\(?\s*[\"']https?://([^/\"':]+)", text)
    if page and page[1] not in ("localhost", "127.0.0.1"):
        hit("REMOTE-PAGE", line_of(text, page.start()), page[1])


# ---- baseline ------------------------------------------------------------------------------------------------------------------------------------------

def fingerprint(root: Path, skip: Path | None = None) -> dict[str, str]:
    files = [(rel, p) for rel, p in listing(root) if p != skip]
    with ThreadPoolExecutor(8) as pool:
        return dict(zip((rel for rel, _ in files), pool.map(lambda f: sha256(f[1]), files)))


def compare(old: dict[str, str], new: dict[str, str]) -> dict[str, list[str]]:
    return {"added": sorted(new.keys() - old.keys()), "removed": sorted(old.keys() - new.keys()), "changed": sorted(k for k in new.keys() & old.keys() if new[k] != old[k])}
