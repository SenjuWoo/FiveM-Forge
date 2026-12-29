"""Shared helpers: errors, JSON output, paths, hashing, processes. Downloads and archives stand in net.py and are reachable from here."""
from __future__ import annotations

import glob
import hashlib
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PKG = Path(__file__).resolve().parent
KNOWLEDGE = PKG / "knowledge"
TEMPLATES = PKG / "templates"
ROOT = PKG.parent.parent  # the checkout; only meaningful when is_checkout()
UA = "fivemforge (offline toolkit)"

# Windows gives accounts with long names a shortened temporary folder (six letters and ~1), macOS one behind a link. Files found in there
# have the real name, and the two would not compare.
tempfile.tempdir = os.path.realpath(tempfile.gettempdir())


class ForgeError(Exception):
    """An expected failure with a named cause and a fix. `next` is the exact command to run next."""

    def __init__(self, message: str, fix: str = "", next: str | None = None, code: int = 2, **extra):
        super().__init__(message)
        self.fix, self.next, self.code, self.extra = fix, next, code, extra


# ---- where things live -------------------------------------------------------------------------

def is_checkout() -> bool:
    return (ROOT / "pyproject.toml").is_file() and (ROOT / "src" / "fivemforge").is_dir()


def home() -> Path:
    """Tools, caches, fetched data and test servers. FIVEM_FORGE_HOME wins; a checkout keeps them in .forge/."""
    env = os.environ.get("FIVEM_FORGE_HOME")
    if env:
        return Path(env)
    if is_checkout():
        return ROOT / ".forge"
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "FiveMForge"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "fivemforge"


def tools_dir() -> Path:
    return home() / "tools"


def data_dir() -> Path:
    return home() / "data"


def config() -> dict:
    """Personal settings (never in the repo): <home>/config.json."""
    p = home() / "config.json"
    try:
        return load_json(p) if p.is_file() else {}
    except (OSError, ValueError):
        return {}


def set_config(**values) -> dict:
    cfg = config()
    for k, v in values.items():
        if v is None:
            cfg.pop(k, None)
        else:
            cfg[k] = v
    save_json(home() / "config.json", cfg, indent=2)
    return cfg


# ---- JSON and text -------------------------------------------------------------------------------

def dumps(value, indent=None) -> str:
    return json.dumps(value, indent=indent, separators=None if indent else (",", ":"), ensure_ascii=False, default=str)


def emit(value) -> None:
    """One JSON document on stdout: indented for a person at a terminal, compact when piped."""
    try:
        indent = 2 if sys.stdout.isatty() else None
    except (AttributeError, ValueError):
        indent = None
    data = (dumps(value, indent) + "\n").encode("utf-8", "replace")
    out = getattr(sys.stdout, "buffer", None)
    if out is None:
        sys.stdout.write(data.decode("utf-8"))
    else:
        out.write(data)
    sys.stdout.flush()


def load_json(path: Path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def save_json(path: Path, value, indent=None) -> None:
    write_text(path, dumps(value, indent) + "\n")


_patience = [3.0]


def read_text(path: Path) -> str:
    """Text of a user file: UTF-8 (with or without BOM), else cp1252. Newlines become \\n."""
    path = Path(path)
    end, missing = time.monotonic() + _patience[0], 0
    while True:
        try:
            raw = path.read_bytes()
            break
        except FileNotFoundError:  # on Windows a file is gone for an instant while another command replaces it: write_bytes has its .tmp beside it
            missing += 1
            if os.name != "nt" or time.monotonic() > end or missing > 2 and not any(path.parent.glob(glob.escape(path.name) + ".*.tmp")):
                raise
            time.sleep(0.01)
        except PermissionError:  # and refused before that
            if path.is_dir():
                raise
            if time.monotonic() > end:
                _patience[0] = 0.2  # a file that stays locked: the next ones do not cost as much
                raise
            time.sleep(random.uniform(0.002, 0.03))
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def write_text(path: Path, text: str) -> None:
    """Write through a temporary file in the same folder, then rename: a crash never leaves half a file."""
    write_bytes(path, text.encode("utf-8"))


def write_bytes(path: Path, data: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        replace_retry(Path(tmp), path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def replace_retry(src: Path, dst: Path, seconds: float = 3.0) -> None:
    """os.replace that waits out whoever has the file open: an indexer, an antivirus, another command. Short uneven waits find the gap."""
    end = time.monotonic() + seconds
    while True:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(random.uniform(0.002, 0.03))


def clip(items, limit: int, how: str = "") -> dict:
    """A bounded list: {items, total} plus how to see the rest. Every listing goes through this."""
    items = list(items)
    out = {"items": items[:limit], "total": len(items)}
    if len(items) > limit:
        out["more"] = how or f"{len(items) - limit} more: raise --limit or narrow the query"
    return out


def fitting(rows: list, limit: int | None, most: int, size: int = 6500) -> int:
    """How many rows to print: `limit` when somebody asked for a number, else up to `most` that stay below `size` bytes."""
    if limit is not None:
        return max(0, limit)
    used = 0
    for i, row in enumerate(rows[:most]):
        used += len(dumps(row).encode()) + 1
        if used > size and i:
            return i
    return most


def short(text: str, n: int = 160) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def rel(path, base) -> str:
    try:
        return Path(path).resolve().relative_to(Path(base).resolve()).as_posix()
    except (ValueError, OSError):
        return str(path)


# ---- hashes ---------------------------------------------------------------------------------------

def plain_comments(raw: bytes) -> bytes:
    """The game reads a comment up to the next -->, XML forbids -- inside it (<!---name--->): the same bytes with these dashes blanked."""
    return re.sub(rb"(?<=<!--).*?(?=-->)", lambda m: m[0].replace(b"-", b" "), raw, flags=re.S)


def joaat(text: str, lower: bool = True) -> int:
    """RAGE's name hash (Jenkins one-at-a-time over the lowercased bytes), unsigned."""
    h = 0
    for b in (text.lower() if lower else text).encode("utf-8"):
        h = (h + b) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF


def signed32(h: int) -> int:
    return h - 0x100000000 if h & 0x80000000 else h


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---- processes --------------------------------------------------------------------------------------

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def shell_word(text) -> str:
    """Something as one word of a command that is printed."""
    text = str(text)
    return '"' + text.replace('"', "'") + '"' if re.search(r"[\s&;|<>()$`'\"*?#]", text) or not text else text


def empty_value(data, at: str = "") -> str:
    """Where in a description somebody wrote null, NaN or Infinity; empty when nowhere."""
    if data is None or isinstance(data, float) and not math.isfinite(data):
        return at or "the whole"
    rows = data.items() if isinstance(data, dict) else enumerate(data, 1) if isinstance(data, list) else ()
    return next((found for k, v in rows if (found := empty_value(v, f"{at}.{k}" if at else str(k)))), "")


def _for_batch(argv: list[str]) -> str:
    """cmd.exe reads the arguments of a .cmd file as commands: they stand in quotes, and what quotes cannot hold is refused."""
    for a in argv:
        if re.search(r'["\r\n\0]|%[^%]+%', a):
            raise ForgeError(f"{a[:80]!r} cannot be handed to {os.path.basename(argv[0])}", 'leave out ", % and line breaks')
    return " ".join('"' + a + "\\" * (len(a) - len(a.rstrip("\\"))) + '"' if not a or re.search(r"[\s&|<>^()]", a) else a for a in argv)


def run_proc(argv, cwd=None, timeout: float = 600, env: dict | None = None, input: str | bytes | None = None) -> dict:
    """Run a program with argv (never a shell string): {code, stdout, stderr, timed_out, seconds}."""
    e = dict(os.environ)
    if env:
        e.update({k: str(v) for k, v in env.items()})
    if isinstance(input, str):
        input = input.encode("utf-8")
    argv = [str(a) for a in argv]
    if not os.path.dirname(argv[0]):  # Windows would take one from the current folder
        found = which(argv[0])
        if not found:
            raise ForgeError(f"{argv[0]} is not installed", "fivemforge doctor lists what is missing and how to get it", next="fivemforge doctor")
        argv[0] = found
    t = time.time()
    kw = {"input": input} if input is not None else {"stdin": subprocess.DEVNULL}
    try:
        line = _for_batch(argv) if os.name == "nt" and argv[0].lower().endswith((".cmd", ".bat")) else argv
        r = subprocess.run(line, cwd=str(cwd) if cwd else None, capture_output=True, timeout=timeout, env=e,
                           creationflags=NO_WINDOW, **kw)
        code, out, err, late = r.returncode, r.stdout, r.stderr, False
    except subprocess.TimeoutExpired as x:
        code, out, err, late = None, x.stdout or b"", x.stderr or b"", True
    except OSError as x:
        raise ForgeError(f"cannot run {argv[0]}: {x}", "fivemforge doctor lists what is missing and how to get it",
                         next="fivemforge doctor") from x
    return {"code": code, "stdout": out.decode("utf-8", "replace"), "stderr": err.decode("utf-8", "replace"),
            "timed_out": late, "seconds": round(time.time() - t, 2)}


def tail(text: str, lines: int = 12, width: int = 400) -> list[str]:
    rows = [x.rstrip()[:width] for x in (text or "").splitlines() if x.strip()]
    return rows[-lines:]


def which(name: str) -> str | None:
    """A program from config.json tools.<name>, the forge's own tools folder, or PATH."""
    cfg = (config().get("tools") or {}).get(name)
    if cfg and Path(cfg).exists():
        return str(cfg)
    suffixes = [".exe", ".cmd", ".bat", ""] if os.name == "nt" else [""]
    for s in suffixes:
        for p in (tools_dir() / name / (name + s), tools_dir() / "bin" / (name + s)):
            if p.is_file():
                return str(p)
    return on_path(name)


def on_path(name: str) -> str | None:
    """A program from the absolute folders of PATH. shutil.which and Windows itself look into the current folder first, and that is often a
    resource somebody downloaded."""
    folders, endings = [f.strip('"') for f in os.environ.get("PATH", os.defpath).split(os.pathsep)], [""]
    if os.name == "nt":
        folders.append(os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32"))
        known = [e for e in os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if e]
        if not name.lower().endswith(tuple(e.lower() for e in known)):
            endings = known
    for f in folders:
        for e in endings if os.path.isabs(f) else ():
            p = os.path.join(f, name + e)
            if os.path.isfile(p) and os.access(p, os.X_OK):
                return p
    return None


# ---- downloads and archives --------------------------------------------------------------------------

def offline() -> bool:
    """Downloads are allowed unless FIVEM_FORGE_OFFLINE=1 (one run) or `config offline=true` (until removed) says otherwise."""
    return str(os.environ.get("FIVEM_FORGE_OFFLINE") or config().get("offline", "")).lower() in ("1", "true", "yes", "on")


_NET = ("fetch_json", "fetch_bytes", "download", "extract", "github_tar")


def __getattr__(name: str):
    """net.py on first use: `from .util import download` works, and a command that downloads nothing does not wait for Python's network code."""
    if name in _NET:
        from . import net
        return getattr(net, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
