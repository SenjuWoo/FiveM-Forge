"""What modules a resource holds: the list, the upgrade that leaves changed files alone, and taking one out again.

It rests on the record that merge.py keeps in .fivemforge.json. A resource without one, made before there was a record, is compared with
the recipes as they are now: a recipe whose scripts all stand there is listed as found, and `--upgrade <name>` writes the record for it.
"""
from __future__ import annotations

import difflib
import json
import re

from . import merge, modules
from .resources import Resource
from .server import quote
from .util import ForgeError, read_text, write_bytes, write_text


def _state(res: Resource, path: str, noted: str) -> str:
    file = res.path / path
    if not file.is_file():
        return "missing"
    return "as made" if merge.digest(file.read_bytes()) == noted else "changed"


def _values(res: Resource, kept: dict, name: str, row: dict) -> dict:
    return modules.values(name, res.name, kept.get("adapter", "auto"), kept.get("core", "core"), row.get("options") or {})


def _now(res: Resource, kept: dict, name: str, row: dict) -> dict[str, bytes]:
    """The files of a module as this forge would write them today, with the options it was made with."""
    return {p: d for p, d in modules.own_files(name, _values(res, kept, name, row)).items() if not p.startswith("locales/")}


def _inside(res: Resource, paths) -> None:
    """The record is a file like any other: a path in it must not lead out of the resource."""
    root = res.path.resolve()
    if wrong := [p for p in paths if not (root / p).resolve().is_relative_to(root)]:
        raise ForgeError(f"{merge.RECORD} of {res.name} names a file outside the resource: {wrong[0]}", "somebody wrote that by hand: take the row out of the file")


def _found(res: Resource, have: dict) -> list[str]:
    """Recipes without a record whose own scripts all stand in the resource."""
    out = []
    for name in modules.known():
        files = [f for f in modules.own_files(name, modules.values(name, res.name, "auto", "core", {})) if modules.side_of(f)] if name not in have else []
        if files and all((res.path / f).is_file() for f in files):
            out.append(name)
    return out


def look(res: Resource) -> dict:
    kept = merge.record(res.path)
    have, rows, old = kept.get("modules") or {}, {}, False
    for name, row in have.items():
        if name not in modules.known():
            rows[name] = {"version": row.get("version"), "note": "this forge does not know the recipe any more"}
            continue
        noted = row.get("files") or {}
        states = {p: _state(res, p, h) for p, h in noted.items()}
        newer = [p for p, d in _now(res, kept, name, row).items() if noted.get(p) != merge.digest(d)]
        more = {"options": row.get("options"), "changed": [p for p, s in states.items() if s == "changed"],
                "missing": [p for p, s in states.items() if s == "missing"], "newer": newer}
        rows[name] = {"version": row.get("version"), **{k: v for k, v in more.items() if v}}
        old = old or bool(newer)
    out = {"resource": res.path.as_posix(), "modules": rows}
    if kept.get("adapter"):
        out["framework"] = kept["adapter"]
    if found := _found(res, have):
        out["found_without_record"] = found
    if not rows and not found:
        out["note"] = "no recipe of the forge is in it"
    at = quote(res.path)
    out["next"] = f"fivemforge recipe --in {at} --upgrade" if old else f"fivemforge add <recipe> {at}"
    return out


def upgrade(res: Resource, names: list[str], force: bool = False) -> dict:
    kept = merge.record(res.path)
    have = dict(kept.get("modules") or {})
    for name in names:
        if name in have:
            continue
        if name not in _found(res, have):
            raise ForgeError(f"{res.name} does not hold {name}", "put it in first", next=f"fivemforge add {name} {quote(res.path)}")
        have[name] = {"version": 0, "options": {}, "files": {}}
    _inside(res, [p for row in have.values() for p in row.get("files") or {}])
    looked = [n for n in names or have if n in modules.known()]
    for name in looked:
        offered = {x for n in have for x in (n, *modules.known().get(n, {}).get("provides", []))}
        lacks = [x for x in modules.known()[name].get("needs") or [] if not x.endswith("?") and x not in offered]
        if lacks and (have[name].get("files") or {}):
            raise ForgeError(f"the new version of {name} needs {', '.join(lacks)}", "put that in first", next=f"fivemforge add {','.join(lacks)} {quote(res.path)}")
    written, left, mine_before = [], {}, dict(kept.get("parts") or {})
    plan: dict = {"added": looked, "files": {}, "parts": {}, "kept": [], "texts": {}, "values": {}}
    for name in looked:
        row, vals = have[name], _values(res, kept, name, have[name])
        plan["values"][name], plan["texts"][name] = vals, modules.texts(modules.own_files(name, vals))
        need, same = merge.shared_parts(res.path, name, modules.parts(name, vals), vals, mine_before, force)
        plan["parts"].update(need)
        fresh, noted = _now(res, kept, name, row), dict(row.get("files") or {})
        plan["kept"] += [*same, *noted]  # a file that is new goes below these in the manifest
        for path, data in fresh.items():
            file, mark = res.path / path, merge.digest(data)
            mine = merge.digest(file.read_bytes()) if file.is_file() else None
            if mine == mark:
                noted[path] = mark
            elif noted.get(path) == mark and mine and not force:
                continue  # nothing new from the forge: what differs is theirs
            elif force or mine is None or mine == noted.get(path):
                plan["files"][path] = data
                noted[path] = mark
                written.append(path)
            else:
                diff = difflib.unified_diff(read_text(file).splitlines(), data.decode().splitlines(), "yours", "new", lineterm="", n=1)
                left[path] = "\n".join(diff)[:1500]
        done = not any(p in left for p in fresh)
        have[name] = {**row, "version": modules.known()[name].get("version", 1) if done else row.get("version"), "files": noted}
        if words := sorted({k for by in plan["texts"][name].values() for k in by}):
            have[name]["texts"] = words
    plan["files"] = {**plan["parts"], **plan["files"]}
    lines = merge.wire(res, plan)
    parts = {**mine_before, **{p: merge.digest(d) for p, d in plan["parts"].items()}}
    write_bytes(res.path / merge.RECORD, merge.as_json({**kept, **({"parts": parts} if parts else {}), "modules": have}))
    out = {"resource": res.path.as_posix(), "looked_at": looked, "written": [*plan["parts"], *written]}
    if lines.get("manifest_added"):
        out["manifest_added"] = lines["manifest_added"]
    if left:
        out["yours_kept"] = left
        out["note"] = "you changed these files, so they stay; lines with + are what is new. --force takes the new ones"
    elif not written:
        out["note"] = "everything is as new as this forge"
    out["next"] = [f"fivemforge check {quote(res.path)}", f"fivemforge test {quote(res.path)}"]
    return out


def _without(text: str, paths: set[str]) -> tuple[str, list[str]]:
    """The manifest without the lines that name these files."""
    gone, out = [], []
    for line in text.split("\n"):
        m = re.match(r"""^\s*(?:(?:shared|client|server)_script\s*\(?\s*)?["']([^"']+)["']\s*\)?\s*,?\s*(?:--.*)?$""", line)
        (gone if m and m[1] in paths else out).append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)), [x.strip() for x in gone]


def remove(res: Resource, names: list[str], force: bool = False) -> dict:
    kept = merge.record(res.path)
    have = dict(kept.get("modules") or {})
    if missing := [n for n in names if n not in have]:
        raise ForgeError(f"{res.name} has no record of {', '.join(missing)}", f"it holds {', '.join(have) or 'none'}", next=f"fivemforge recipe --in {quote(res.path)}")
    for other in have:
        used = {x for x in modules.known().get(other, {}).get("needs", []) if not x.endswith("?")} & set(names)
        if other not in names and used:
            raise ForgeError(f"{other} needs {', '.join(sorted(used))}", "take both out",
                             next=f"fivemforge recipe {','.join([other, *names])} --in {quote(res.path)} --remove")
    files = {p: h for n in names for p, h in (have[n].get("files") or {}).items()}
    _inside(res, files)
    changed = [p for p, h in files.items() if _state(res, p, h) == "changed"]
    if changed and not force:
        raise ForgeError(f"you changed {', '.join(changed[:5])}", "keep a copy, then add --force: these files are deleted")
    text, lines = _without(read_text(res.manifest_path), set(files))
    write_text(res.manifest_path, text)
    for path in files:
        file = res.path / path
        file.unlink(missing_ok=True)
        for folder in list(file.parents)[: path.count("/")]:
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
    _forget_words(res, names, have)
    write_bytes(res.path / merge.RECORD, merge.as_json({**kept, "modules": {n: row for n, row in have.items() if n not in names}}))
    return {"resource": res.path.as_posix(), "removed": names, "files": sorted(files), "manifest_lines": lines,
            "note": "shared parts such as server/guard.lua stay: other scripts may use them. Saved data stays too",
            "next": [f"fivemforge check {quote(res.path)}", f"fivemforge test {quote(res.path)}"]}


def _forget_words(res: Resource, names: list[str], have: dict) -> None:
    """Takes the texts of these modules out of locales/ and their sections out of README.md."""
    rest = {k for n, row in have.items() if n not in names for k in row.get("texts") or []}
    keys = {k for n in names for k in have[n].get("texts") or []} - rest
    for path in (res.path / "locales").glob("*.json") if keys else ():
        write_bytes(path, merge.as_json({k: v for k, v in json.loads(read_text(path)).items() if k not in keys}))
    readme = res.path / "README.md"
    if readme.is_file():
        titles = {f"## {modules.known()[n]['title']}" for n in names if n in modules.known()}
        parts = re.split(r"(?m)^(?=## )", read_text(readme))
        write_text(readme, "".join(p for p in parts if p.split("\n")[0].strip() not in titles))
