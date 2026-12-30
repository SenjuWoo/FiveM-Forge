"""The files of a resource that belong in a release, and the zip made from them."""
from __future__ import annotations

import fnmatch
import json
import zipfile
from pathlib import Path

from .leaks import find
from .resources import MANIFESTS, Resource
from .util import read_text, sha256

# Files a buyer or a server never needs. Everything else ships: a server script may read any file of its resource.
DEV_FILES = ("*_spec.lua", "*.test.*", ".fivemforge*.json", ".luarc.json", "stylua.toml", ".stylua.toml", "selene.toml", ".editorconfig",
             "*.blend", "*.blend1", "*.psd", "*.xcf", "*.max", "*.log", "*.tmp", "*.bak", "*.orig", "Thumbs.db", ".DS_Store", "desktop.ini")
DEV_DIRS = {"tests", "test", "spec", "node_modules", "__pycache__"}
NODE_FILES = ("package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb", "tsconfig*.json", "jsconfig.json",
              "vite.config.*", "*.config.js", "*.config.ts", "*.config.mjs", "*.config.cjs", "components.json", "*.tsbuildinfo", "*.map")
TEXT = {".lua", ".js", ".mjs", ".cjs", ".ts", ".json", ".cfg", ".html", ".css", ".md", ".txt", ".yml", ".yaml", ".toml", ".sql", ".xml", ".meta", ".env", ""}


def _match(name: str, patterns) -> bool:
    return any(fnmatch.fnmatchcase(name, p) for p in patterns)


def select(res: Resource, keep: list[str] = ()) -> tuple[list[str], dict[str, str]]:
    """(files that ship, {file or folder left out: reason})."""
    files, out, left = res.files, [], {}
    named = res.client_files()
    for side in ("server", "client"):
        named.update(f["rel"] for f in res.script_files(side) if f["owner"] == res.name)
    node_dirs = sorted({f.rpartition("/")[0] for f in files if f.rpartition("/")[2] == "package.json"}, key=len, reverse=True)
    built = {}  # a folder with package.json -> the manifest uses files below it that are not its sources
    for d in node_dirs:
        below = [f for f in named if f.startswith(d + "/") or not d]
        built[d] = any("/src/" not in "/" + f for f in below) if d else True

    for f in files:
        folder, _, name = f.rpartition("/")
        why = ""
        if _match(f, keep) or f in named or name in MANIFESTS:
            out.append(f)
            continue
        parts = folder.split("/") if folder else []
        dev = next((i for i, p in enumerate(parts) if p in DEV_DIRS), None)
        web = next((d for d in node_dirs if built[d] and (not d or f.startswith(d + "/"))), None)
        if dev is not None:
            left["/".join(parts[:dev + 1]) + "/"] = "development folder"
        elif _match(name, DEV_FILES):
            why = "development file"
        elif web and not name.lower().startswith(("readme", "license", "licence")):
            left[web + "/ (sources)"] = "the manifest uses the built files"
        elif web == "" and (_match(name, NODE_FILES) or (parts and parts[0] == "src" and Path(name).suffix in (".ts", ".tsx", ".jsx"))):
            why = "build input"
        else:
            out.append(f)
            continue
        if why:
            left[f] = why
    return out, left


def open_maps(files: list[str]) -> list[str]:
    """What escrow_ignore has to name for the map files among `files`. They are never encrypted, yet clients crashed at random without it."""
    return [f"stream/**/*{ext}" for ext in (".ymap", ".ybn") if any(f.startswith("stream/") and f.lower().endswith(ext) for f in files)]


def outside_sources(res: Resource, files: list[str]) -> list[str]:
    """Models that a map.json or interior.json among `files` is built from and that are not among them."""
    out, root = [], res.path.resolve()
    for f in files:
        if not f.endswith(("map.json", "interior.json")):
            continue
        try:
            models = json.loads(read_text(res.path / f)).get("models") or {}
            names = [m if isinstance(m, str) else m["file"] for m in models.values()]
        except (ValueError, AttributeError, KeyError, TypeError):
            continue  # somebody else's json with that name
        for n in names:
            path = (res.path / f).parent.joinpath(n).resolve()
            if not path.is_relative_to(root) or path.relative_to(root).as_posix() not in files:
                out.append(n)
    return out


def problems(res: Resource, files: list[str]) -> list[dict]:
    """What must not leave the building: secrets, LFS pointers, empty scripts."""
    rows = []
    for f in files:
        p = res.path / f
        size = p.stat().st_size
        if size < 300 and p.read_bytes()[:40].startswith(b"version https://git-lfs"):
            rows.append({"file": f, "message": "a Git LFS pointer, not the file itself", "fix": "git lfs pull"})
        elif p.suffix.lower() in TEXT and size < 4_000_000:
            text = read_text(p)
            for what, at in find(text):
                rows.append({"file": f, "line": text.count("\n", 0, at) + 1, "message": f"holds {what}",
                             "fix": "move it to a server convar (`set` in secrets.cfg, GetConvar in a server script) and revoke this one"})
    return rows


def write_zip(resources: list[tuple[Resource, list[str]]], dest: Path, extra: dict[str, Path | str] = {}) -> dict:
    """Same input, same bytes: sorted names, fixed dates. extra: {name in the zip: a file, or its text}."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp, n, raw = dest.with_name(dest.name + ".part"), 0, 0
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        rows = [(f"{r.name}/{f}", r.path / f) for r, files in resources for f in files] + list(extra.items())
        for name, path in sorted(rows, key=lambda r: r[0]):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            data = path.encode() if isinstance(path, str) else path.read_bytes()
            z.writestr(info, data)
            n, raw = n + 1, raw + len(data)
    tmp.replace(dest)
    return {"zip": str(dest), "files": n, "bytes": dest.stat().st_size, "unpacked_bytes": raw, "sha256": sha256(dest)}
