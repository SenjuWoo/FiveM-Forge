"""One code style for Lua files, with StyLua, and proof that the program did not change.

StyLua works on copies. A result replaces the original only when it compiles and means the same: same syntax tree, same
comments. What StyLua cannot read (t?[k], t?:m(), f?()) stays as it is and is named.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import tempfile
from pathlib import Path

from . import luaparse as lp
from . import simbuild
from .editor import STYLUA
from .resources import MANIFESTS
from .util import ForgeError, download, extract, home, run_proc, tools_dir, which, write_bytes

VERSION = "2.7.0"
PINS = {  # SHA-256 of the release files
    "windows-x86_64": "137708771affeb81cafae6f16fdc34c8c180a9948f7fb1782379bc46edc43c50",
    "windows-aarch64": "6fa69e78cbb7780d16f9f25da8aad5b9e72db821475c29f5dee24fe4e02e788f",
    "linux-x86_64": "0614b17b21f02f8ac6f39723c5a2f1920c3421ecefa4e5a79e0e7a871d821849",
    "linux-aarch64": "c5e4b625c4b2c64ba12b43e3ad762c379c8d61610e144500c29a35547eb83c32",
    "macos-x86_64": "c09647cf6c73b12f943b9423503663e5dc993ba9962fb844e515616aaa595e6d",
    "macos-aarch64": "34490cc709eecb943296cd4604580a723d875d456a61cf7403875bfd49e486dc",
}
SKIP = {"node_modules", ".git", ".forge", "cache"}


def probe() -> dict:
    path = which("stylua")
    version = re.search(r"\d+(?:\.\d+)+", run_proc([path, "--version"], timeout=30)["stdout"]) if path else None
    if not version or tuple(map(int, version[0].split(".")[:2])) < (2, 1):  # CfxLua came with 2.1
        return {"ready": False, "fix": "fivemforge setup stylua"}
    return {"ready": True, "path": path, "version": version[0]}


def install() -> dict:
    cpu = {"amd64": "x86_64", "arm64": "aarch64"}.get(platform.machine().lower(), platform.machine().lower())
    target = f"{'windows' if os.name == 'nt' else 'macos' if platform.system() == 'Darwin' else 'linux'}-{cpu}"
    if target not in PINS:
        raise ForgeError(f"no StyLua download for {target}", "install stylua from your system's packages")
    arc = home() / "cache" / f"stylua-{target}-{VERSION}.zip"
    download(f"https://github.com/JohnnyMorganz/StyLua/releases/download/v{VERSION}/stylua-{target}.zip", arc, PINS[target])
    dest = tools_dir() / "stylua"
    extract(arc, dest)
    arc.unlink()
    exe = dest / ("stylua.exe" if os.name == "nt" else "stylua")
    exe.chmod(0o755)
    r = run_proc([exe, "--version"], timeout=60)
    if VERSION not in r["stdout"]:
        raise ForgeError(f"StyLua does not start: {(r['stderr'] or r['stdout'])[:300]}", f"delete {dest.name} in the tools folder and run the setup again")
    return {"path": str(exe), "version": VERSION}


def lua_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    out = []
    for base, dirs, names in os.walk(target):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        out += [Path(base, n) for n in sorted(names) if n.endswith(".lua")]
    return out


def config_for(path: Path) -> Path | None:
    """The project's own stylua.toml, searched upwards like StyLua does."""
    for d in path.parents:
        for name in ("stylua.toml", ".stylua.toml"):
            if (d / name).is_file():
                return d / name
    return None


WHERE = {"k", "line", "end", "a", "b", "dot", "decl", "comments"}  # attributes of a node that say where or how it is written


def shape(n):
    """What the program is, without how it is written: lines, quotes, needless parentheses, t['a'] or t.a."""
    if isinstance(n, lp.Node):
        if n.k == "Paren" and n.e.k not in ("Call", "Method", "Vararg"):
            return shape(n.e)
        return (n.k, *((key, shape(v)) for key, v in sorted(n.__dict__.items()) if key not in WHERE))
    if isinstance(n, lp.Decl):
        return (n.name, n.attrib)
    if isinstance(n, (list, tuple)):
        return tuple(shape(x) for x in n)
    return (type(n).__name__, n)


def meaning(text: str):
    """(syntax tree, comments) of a source text. Raises LuaSyntaxError."""
    return shape(lp.parse(text)), [re.sub(r"\s+", " ", c).strip() for _, c in lp.tokenize(text)[1]]


def run(files: list[Path], check: bool) -> dict:
    """{changed, same, left: [(path, reason)]}; files are written unless `check`."""
    exe = which("stylua")
    out: dict = {"changed": [], "same": 0, "left": []}
    groups: dict[tuple, list[Path]] = {}
    for f in files:
        groups.setdefault((config_for(f), f.name in MANIFESTS), []).append(f)
    tmp = Path(tempfile.mkdtemp(prefix="fivemforge-format-"))
    try:
        default = tmp / "default.toml"
        default.write_text(STYLUA, encoding="utf-8")
        for i, ((config, _), members) in enumerate(groups.items()):
            _group(exe, config or default, members, tmp / str(i), check, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def _group(exe: str, config: Path, members: list[Path], work: Path, check: bool, out: dict) -> None:
    work.mkdir()
    copies: dict[Path, tuple[Path, bytes]] = {}
    for i, f in enumerate(members):
        raw = f.read_bytes()
        if raw[:4] == b"FXAP":
            out["left"].append((f, "escrowed"))
            continue
        copy = work / f"{i}.lua"
        copy.write_bytes(raw)
        copies[copy] = (f, raw)
    options = ["--call-parentheses", "Input"] if members[0].name in MANIFESTS else []  # fx_version 'cerulean' is how a manifest is written
    for _ in range(2):  # a call that gets its parentheses in the first pass may need a line break in the second
        r = run_proc([exe, "--config-path", config, "--syntax", "CfxLua", "--no-editorconfig", "--color", "never", *options, work], timeout=600)
    failed = {int(m[1]): m[2] for m in re.finditer(r"(\d+)\.lua:\s*([^\n]+(?:\n(?!error)[^\n]+)*)", r["stderr"])}
    if r["timed_out"] or r["code"] and not failed:
        raise ForgeError(f"StyLua failed: {(r['stderr'] or r['stdout'])[:300]}", f"check {config.name}")
    changed = []
    for copy, (f, raw) in copies.items():
        new = copy.read_bytes()
        if int(copy.stem) in failed:
            out["left"].append((f, _reason(failed[int(copy.stem)], raw)))
        elif new == raw:
            out["same"] += 1
        else:
            changed.append((copy, f, raw, new))
    broken = compiles([c for c, *_ in changed])
    for copy, f, raw, new in changed:
        try:
            old_text, new_text = raw.decode("utf-8"), new.decode("utf-8")
            if copy in broken:
                out["left"].append((f, f"the result does not compile: {broken[copy]}"))
            elif meaning(old_text) != meaning(new_text):
                out["left"].append((f, "the result is a different program"))
            else:
                if not check:
                    write_bytes(f, new)
                out["changed"].append(f)
        except (lp.LuaSyntaxError, UnicodeDecodeError) as e:
            out["left"].append((f, f"cannot be compared: {e}"))


def _reason(text: str, raw: bytes) -> str:
    """StyLua's message in one line, with what is at that place."""
    at = re.search(r"\((\d+):(\d+)", text)
    if not at:
        return " ".join(text.split())[:160]
    lines = raw.decode("utf-8", "replace").splitlines()
    line = lines[int(at[1]) - 1].strip() if int(at[1]) <= len(lines) else ""
    return f"line {at[1]}: StyLua cannot read " + (f"`{line[:80]}`" if line else "it")


def compiles(paths: list[Path]) -> dict[Path, str]:
    """Files FiveM's own compiler refuses; without the test engine the built-in parser answers through meaning()."""
    if not paths or not simbuild.probe().get("ready"):
        return {}
    r = run_proc([simbuild.exe(), "syntax"], input="\n".join(p.as_posix() for p in paths) + "\n", timeout=120)
    rows = [json.loads(x) for x in r["stdout"].splitlines() if x.startswith("{")]
    return {p: x["error"] for p, x in zip(paths, rows) if x.get("error")} if len(rows) == len(paths) else {}
