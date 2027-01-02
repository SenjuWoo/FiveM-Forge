"""Is a new thing everywhere this server needs it?

Each server has its own places for a car, an item or a job: the shop, the staff menu, the picture list, the app on the phone. Nobody has to know
them: they are where the others of its kind stand. A file or a folder of pictures that holds most of them and not the new one is where it was
forgotten. One that holds only some of them is a choice, and is named as one.
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from . import catalog
from .util import ForgeError, read_text, shell_word

KINDS = ("vehicles", "weapons", "items", "jobs", "gangs", "emotes")      # weapons first: ox_inventory lists them among the items, too
TEXT = {".lua", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte", ".json", ".html", ".sql", ".cfg", ".yml", ".yaml", ".toml", ".csv"}
MEDIA = {".png", ".webp", ".jpg", ".jpeg", ".svg", ".gif", ".avif", ".ogg", ".mp3", ".wav"}
# Written by a program, or about the server instead of a part of it.
ASIDE = re.compile(r"(?i)(?:^|/)(?:node_modules|\.\w+|tests?|spec|docs?|cache|stream|generated)/|_spec\.lua$|example|\.min\.|\.d\.ts$")
BUILT = re.compile(r"(?i)(?:^|/)(?:dist|build|assets|yarn)/|[-.][\w-]{8}\.js$|_cli\.js$")
MOST = 0.7          # of its kind: then the new one belongs there, too
SOME = 5            # as many, as names and not as words in a text: worth a look
BIGGEST = 8_000_000


def _name(row: dict) -> str:
    return str(row.get("model") or row.get("name") or "").lower()


def _rows(ix: catalog.Index, kind: str) -> list[dict]:
    return ix.roles(kind) if kind in ("jobs", "gangs") else getattr(ix, kind)


def _meant(ix: catalog.Index, name: str, kind: str | None) -> tuple[str, str, list[dict]]:
    """(name, kind, rows of its kind). A resource that brings one car means that car."""
    low = name.lower()
    cars = [m for m, res in ix.addon_cars.items() if res.lower() == low] if kind in (None, "vehicles") and any(r.name.lower() == low for r in ix.resources) else []
    if low in cars:
        cars = [low]
    if len(cars) > 1:
        raise ForgeError(f"{name} brings {len(cars)} cars", "take one: " + ", ".join(cars[:12]), next=f"fivemforge missing {cars[0]} {shell_word(ix.server)}")
    if cars:
        return cars[0], "vehicles", ix.vehicles
    for k in (kind,) if kind else KINDS:
        rows = _rows(ix, k)
        if kind or low in map(_name, rows):
            return low, k, rows
    raise ForgeError(f"{name} stands in no list of this server yet", "say what it is, then every place for it is named: --kind " + ", ".join(KINDS) + "; or name three others of its kind: --like a,b,c")


def _groups(rows: list[dict], name: str) -> list[set[str]]:
    """Whom to compare it with: all of its kind, and for an added car the other added ones, because often only those need a picture of their own."""
    groups = [{_name(r) for r in rows}]
    if any(_name(r) == name and r.get("source") == "addon" for r in rows):
        groups.append({_name(r) for r in rows if r.get("source") == "addon"})
    return [g for g in ({n for n in g if n and n != name} for g in groups) if len(g) >= 3]


def _said(low: str, names: set[str]) -> set[str]:
    """Which of these names stand in a text in small letters. One of several words is looked for as it is."""
    return set(re.findall(r"[\w-]{2,}", low)) & names | {n for n in names if not re.fullmatch(r"[\w-]{2,}", n) and re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", low)}


def _as_names(text: str) -> set[str]:
    """Words that stand there as a name: in quotes, or as the key of a table."""
    return {a or b for a, b in re.findall(r"""["'`]([\w-]{2,})["'`]|\b(\w{2,})["'\]]*\s*[=:]\s*[{\[]""", text.lower())}


def _line(path: Path, names: set[str]) -> str:
    """How one of the others stands there, to write the new one the same way."""
    lines = read_text(path).splitlines()
    for word in (r"(?<=[\"'`])[\w-]{2,}(?=[\"'`])", r"[\w-]{2,}"):       # as a name first, then as a word
        for n, line in enumerate(lines, 1):
            if hit := next((m for m in re.finditer(word, line.lower()) if m[0] in names), None):
                start = max(0, hit.start() - 50) if len(line) > 160 else 0
                return f"line {n}: {line[start:start + 160].strip()}"
    return next((f"line {n}: {line.strip()[:160]}" for n, line in enumerate(lines, 1) if any(x in line.lower() for x in names)), "")


def _files(ix: catalog.Index, name: str, kind: str):
    """(path, relative name, names that do not count there) of what may hold a list. A pack lists its own cars, which says nothing about a car of another one."""
    packs: dict[str, set[str]] = defaultdict(set)
    for car, res in ix.addon_cars.items() if kind == "vehicles" else ():
        packs[res].add(car)
    for res in ix.resources:
        own = packs.get(res.name, set())
        own = set() if name in own else own
        for f in sorted(res.files):
            path = res.path / f
            rel = path.relative_to(ix.server).as_posix() if path.is_relative_to(ix.server) else f"{res.name}/{f}"
            if not ASIDE.search(f"{res.name}/{f}"):
                yield path, rel, own


def _picture(folder: str, suffix: str, stems: dict[str, str], hits: set[str], name: str, share: tuple[int, int] | None, kind: str) -> tuple[str, dict]:
    """Is there a picture of the new one in a folder with those of the others? ("there" or "missing" or nothing, the row)."""
    capitals = bool(hits) and all(Path(stems[h]).stem.isupper() for h in hits)
    if name in stems and not (share and capitals and not Path(stems[name]).stem.isupper()):       # a page may ask for it in capitals, like the others
        return "there", {"place": f"{folder}/{stems[name]}"}
    if not share:
        return "", {}
    return "missing", {"place": f"{folder}/{name.upper() if capitals else name}{suffix}", "has": f"{share[0]} of {share[1]} {kind}", "like": f"{stems[min(hits)]}: the same size and style"}


def places(ix: catalog.Index, name: str, kind: str, rows: list[dict]) -> dict:
    """{"missing", "there", "look"}: where most of its kind stand without it, where it stands, and where only some stand."""
    groups = _groups(rows, name)
    if not groups:
        raise ForgeError(f"this server has too few {kind} to compare with", "some frameworks keep them in the database: name three others that work, --like bread,water,phone")
    everybody = set().union(*groups)
    out: dict[str, list] = {"missing": [], "there": [], "look": []}
    folders: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    not_here: dict[tuple[str, str], set[str]] = {}
    seen: set[str] = set()
    some = SOME if len(everybody) > 8 else 3

    def most(hits: set[str], own: set[str]) -> tuple[int, int] | None:
        """Of a handful all have to stand there: three of four jobs are as well those with a uniform."""
        for g in (g - own for g in groups):
            if len(g) >= 3 and len(hits & g) >= (len(g) if len(g) < 5 else max(3, MOST * len(g))):
                return len(hits & g), len(g)
        return None

    for path, rel, own in _files(ix, name, kind):
        suffix = path.suffix.lower()
        if suffix in MEDIA:
            key = rel.rpartition("/")[0], suffix
            folders[key][path.stem.lower()], not_here[key] = path.name, own
        elif suffix in TEXT and path.stat().st_size < BIGGEST and not catalog.locked(path):
            text = read_text(path)
            words = _said(text.lower(), everybody | {name})
            hits = words & everybody - own
            seen |= hits
            if len(hits) < 3:
                continue
            if name in words:
                out["there"].append((len(hits), {"place": rel}))
            elif share := most(hits, own):
                out["missing"].append((share[0], {"place": rel, "has": f"{share[0]} of {share[1]} {kind}", "like": _line(path, hits)}))
            elif not BUILT.search(rel) and len(named := (_as_names(text) | {h for h in hits if " " in h}) & hits) >= some:
                out["look"].append((len(named), {"place": rel, "has": len(named), "like": _line(path, named)}))
    for (folder, suffix), stems in folders.items():
        hits = set(stems) & everybody - not_here[folder, suffix]
        seen |= hits
        where, row = _picture(folder, suffix, stems, hits, name, most(hits, not_here[folder, suffix]), kind)
        if where:
            out[where].append((len(hits), row))
    if len(seen) < 3:
        raise ForgeError(f"{', '.join(sorted(everybody - seen)[:6])}: in no file of this server", "nothing to compare with; check the names, or they stand in the database only")
    return {k: [row for _, row in sorted(v, key=lambda x: -x[0])] for k, v in out.items()}


def run(server, name: str, kind: str | None = None, full: bool = False, like: str = "") -> dict:
    ix = catalog.Index(server)
    if others := list(dict.fromkeys(x.strip().lower() for x in like.split(",") if x.strip())):
        if len(others) < 3:
            raise ForgeError("--like needs three names or more", "others of its kind that work on this server: --like bread,water,phone")
        name, kind, rows = name.lower(), kind or "like it", [{"name": x} for x in others]
    else:
        name, kind, rows = _meant(ix, name, kind)
    found = places(ix, name, kind, rows)
    gone, look, there = found["missing"], found["look"], [r["place"] for r in found["there"]]
    return {
        "ok": not gone, "name": name, "kind": kind, **({"missing": gone} if gone else {}), "there": there if full else there[:12],
        **({"decide": look if full else look[:8], "about_decide": "lists of some of them, for example what a robbery or a job uses: put it in where it fits the idea",
            **({"not_shown": f"{len(look) - 8} more: --full"} if len(look) > 8 and not full else {})} if look else {}),
        "not_seen": "what only the database holds, and protected files",
        **({"next": f"fivemforge missing {shell_word(name)} {shell_word(ix.server)} {f'--like {shell_word(",".join(others))}' if others else f'--kind {kind}'}"} if gone else {}),
    }
