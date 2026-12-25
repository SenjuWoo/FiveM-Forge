"""What a change needs before players see it: ensure, leave the area, reconnect or restart. The table is knowledge/data/reload.json.

reload.line("weapon")            # "after a change: `ensure` it, then players reconnect (weapon data is read when a client joins ...)"
reload.note("weapon")            # {"after_a_change": that line}, to put into the answer of a command
reload.note_of("stream/a.ydr")   # the same from the files just written, one or a folder
reload.of(resource)              # the line for all files of a resource, or None when it holds only scripts
reload.table()                   # the rows as markdown: guide reload.md shows exactly these
"""

from __future__ import annotations

from fnmatch import fnmatch
from functools import lru_cache
from pathlib import Path

from .resources import Resource
from .util import KNOWLEDGE, load_json

ORDER = ["ensure", "leave", "reconnect", "restart"]


@lru_cache(maxsize=1)
def data() -> dict:
    return load_json(KNOWLEDGE / "data" / "reload.json")


@lru_cache(maxsize=1)
def rows() -> dict[str, dict]:
    return {r["id"]: r for r in data()["rows"]}


def line(id: str, edition: str = "legacy") -> str:
    r, needs = rows()[id], data()["needs"]
    asset = id not in ("script", "manifest", "server")
    if edition != "legacy" and asset and ORDER.index(r["try"]) < 2:
        return f"{needs['reconnect']}: on Enhanced no asset is known to survive less ({r['why']})"
    live = f"; on a live server {needs[r['live']]}" if r["live"] != r["try"] else ""
    return f"{needs[r['try']]}{live} ({r['why']})"


def note(*ids: str, edition: str = "legacy") -> dict:
    """The line of the row that needs most."""
    return {"after_a_change": line(max(ids, key=weight), edition)} if ids else {}


def weight(id: str) -> tuple:
    r = rows()[id]
    return ORDER.index(r["try"]), ORDER.index(r["live"])


def kind(file: str, type: str = "") -> str | None:
    """The row of one file: by its data_file type, else by its name."""
    name = file.rsplit("/", 1)[-1].lower()
    if type:
        return next((i for i, r in rows().items() if type.upper() in r.get("types", ())), "world")
    return next((i for i, r in rows().items() if any(fnmatch(name, p) for p in r.get("files", ()))), None)


def note_of(*paths, edition: str = "legacy") -> dict:
    files = [f for p in map(Path, paths) for f in (p.rglob("*") if p.is_dir() else [p])]
    return note(*sorted({k for f in files if (k := kind(f.name))} - {"script", "manifest"}), edition=edition)


def kinds(res: Resource) -> set[str]:
    out = {k for f in res.files if f.startswith(("stream/", "stream_enhanced/")) and (k := kind(f))}
    for e in res.manifest.meta.get("data_file", []):
        out.add(kind("", e.value))
    if "vehicle" in out:
        out.discard("model")  # the .yft of the car
    if res.manifest.values("loadscreen"):
        out.add("loadscreen")
    return out


def of(res: Resource, edition: str = "legacy") -> str | None:
    found = kinds(res)
    if not found:
        return None
    top = max(sorted(found), key=weight)
    others = sorted(rows()[k]["title"] for k in found if k != top and weight(k) >= (2, 2))
    return f"{rows()[top]['title']}: {line(top, edition)}" + (f". The same for: {'; '.join(others)}" if others else "")


def of_many(resources: list[Resource], edition: str = "legacy") -> str | None:
    """One line for a server: how many resources need more than `ensure`."""
    needs: dict[str, list] = {}
    for res in resources:
        found = kinds(res)
        if found:
            need = max(weight(k) for k in found)[0]
            if edition != "legacy":
                need = max(need, 2)
            if need:
                needs.setdefault(ORDER[need], []).append(res.name)
    if not needs:
        return None
    parts = [
        f"{len(names)} need `{need}`" + f" ({', '.join(sorted(names)[:3])}{', ...' if len(names) > 3 else ''})"
        for need, names in sorted(needs.items(), key=lambda n: -ORDER.index(n[0]))
    ]
    return f"{', '.join(parts)}; the others only `ensure`. fivemforge guide reload"


def table() -> str:
    short = {"ensure": "`ensure`", "leave": "leave, `ensure`", "reconnect": "reconnect", "restart": "restart"}
    lines = ["| Changed | While you build | On a live server | Why |", "|---|---|---|---|"]
    lines += [
        f"| {r['title']} | {short[r['try']]} | {short[r['live']]} | {r['why']}{' (reported)' if r.get('reported') else ''} |" for r in rows().values()
    ]
    return "\n".join(lines)
