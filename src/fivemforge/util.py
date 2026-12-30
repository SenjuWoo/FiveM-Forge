"""Shared helpers: errors, JSON output, paths, hashing, processes. Downloads and archives stand in net.py and are reachable from here."""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from pathlib import Path

PKG = Path(__file__).resolve().parent
KNOWLEDGE = PKG / "knowledge"
TEMPLATES = PKG / "templates"
ROOT = PKG / "_root" if (PKG / "_root").is_dir() else PKG.parent.parent  # the checkout; in a wheel the few files of it that setup.py brings along
UA = "fivemforge (offline toolkit)"

# Windows gives accounts with long names a shortened temporary folder (six letters and ~1), macOS one behind a link. Files found in there
# have the real name, and the two would not compare. The tempfile module reads these variables.
for _name in ("TMPDIR", "TEMP", "TMP"):
    if os.environ.get(_name) and os.path.isdir(os.environ[_name]):
        os.environ[_name] = os.path.realpath(os.environ[_name])


class ForgeError(Exception):
    """An expected failure with a named cause and a fix. `next` is the exact command to run next."""

    def __init__(self, message: str, fix: str = "", next: str | None = None, code: int = 2, **extra):
        super().__init__(message)
        self.fix, self.next, self.code, self.extra = fix, next, code, extra


# ---- where things live -------------------------------------------------------------------------

def is_checkout() -> bool:
    return (ROOT / "pyproject.toml").is_file() and (ROOT / "src" / "fivemforge").is_dir()


def is_plugin() -> bool:
    """An AI agent installed the forge as a plugin (Claude Code and Codex: .../plugins/cache/<shop>/<name>/<version>). The next version comes
    into a folder of its own and this one is deleted: nothing may be kept in it."""
    parts = ROOT.parts
    return any(parts[i:i + 2] == ("plugins", "cache") for i in range(len(parts) - 1))


def home() -> Path:
    """Tools, caches, fetched data and test servers. FIVEM_FORGE_HOME wins; a checkout keeps them in .forge/, everything else in the
    folder of the user."""
    env = os.environ.get("FIVEM_FORGE_HOME")
    if env:
        return Path(env)
    if is_checkout() and not is_plugin():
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
            if os.name != "nt" or time.monotonic() > end or missing > 2 and not _replacing(path):
                raise
            time.sleep(0.01)
        except PermissionError:  # and refused before that
            if path.is_dir():
                raise
            if time.monotonic() > end:
                _patience[0] = 0.2  # a file that stays locked: the next ones do not cost as much
                raise
            _moment()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def write_text(path: Path, text: str, private: bool = False) -> None:
    """Write through a temporary file in the same folder, then rename: a crash never leaves half a file. private: only this account may read it."""
    write_bytes(path, text.encode("utf-8"), private)


def write_bytes(path: Path, data: bytes, private: bool = False) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid():x}-{os.urandom(4).hex()}.tmp")
    try:
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600 if private else 0o666), "wb") as f:
            f.write(data)
        replace_retry(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _replacing(path: Path) -> bool:
    """Another command is writing this file right now."""
    return any(n.startswith(path.name + ".") and n.endswith(".tmp") for n in os.listdir(path.parent))


def _moment() -> None:
    """Wait 2 to 30 ms, never the same: two commands that block each other fall out of step."""
    time.sleep(0.002 + os.urandom(1)[0] / 9000)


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
            _moment()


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
    import hashlib
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


# ---- processes --------------------------------------------------------------------------------------

NO_WINDOW = 0x08000000 if os.name == "nt" else 0    # subprocess.CREATE_NO_WINDOW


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
    import subprocess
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
    try:
        line = _for_batch(argv) if os.name == "nt" and argv[0].lower().endswith((".cmd", ".bat")) else argv
        r = subprocess.run(line, cwd=str(cwd) if cwd else None, capture_output=True, timeout=timeout, env=e, input=input,
                           stdin=subprocess.DEVNULL if input is None else None, creationflags=NO_WINDOW)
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


# These five stand in net.py. It is imported when one of them runs: a command that downloads nothing does not wait for Python's network code.

def fetch_json(url: str, timeout: float = 40):
    from . import net
    return net.fetch_json(url, timeout)


def fetch_bytes(url: str, timeout: float = 60) -> bytes:
    from . import net
    return net.fetch_bytes(url, timeout)


def download(url: str, dest: Path, sha: str | None = None, timeout: float = 60) -> dict:
    from . import net
    return net.download(url, dest, sha, timeout)


def extract(archive: Path, dest: Path, strip: int = 0) -> int:
    from . import net
    return net.extract(archive, dest, strip)


def github_tar(repo: str, commit: str, dest: Path) -> Path:
    from . import net
    return net.github_tar(repo, commit, dest)
