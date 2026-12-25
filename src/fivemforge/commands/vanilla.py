"""vanilla: names, archetypes, textures and models of the GTA V that is installed on this PC, and what stands at a place."""

from __future__ import annotations

import re

from .. import place, vanilla
from ..assets import quoted
from ..registry import arg, command
from ..util import ForgeError, joaat

ACTIONS = ("status", "index", "find", "at")


@command(
    "vanilla",
    "Your own GTA V, indexed once: names, hashes, archetypes and textures, or the props, doors, ground height and free room at a place",
    "look up",
    args=[
        arg("action", nargs="?", default="status", help="status, index, find or at"),
        arg("words", nargs="*", help="find: a name, words of a name, or a hash. at: x y [z], then words that the objects must have"),
        arg("--kind", help="find: only this kind, such as ytd, ydr, archetype, texture, vehicle, ped, weapon, sound"),
        arg("--limit", type=int, default=20, help="names, or objects"),
        arg("--radius", type=float, default=15.0, metavar="M", help="at: objects up to this far away"),
        arg("--square", type=float, default=10.0, metavar="M", help="at: side of the square that has to be free below the ground"),
        arg("--rebuild", action="store_true", help="index: read every archive again"),
    ],
    examples=[
        "fivemforge vanilla index",
        "fivemforge vanilla find prop bench",
        "fivemforge vanilla find 0x6BA514AC",
        "fivemforge vanilla find vehshare --kind ytd",
        "fivemforge vanilla at -52 -1294 29 door --radius 30",
    ],
    notes="Reads the archives of GTA V Legacy without changing them and keeps names, sizes and boxes in the cache of this PC. It takes about a "
    "minute, an interrupted run goes on where it stopped, and after a game update only changed archives are read. `data hash`, `check`, "
    "`map` and `clothing` use the index when it is there.",
)
def vanilla_(a) -> dict:
    if a.action == "index":
        if a.words:
            raise ForgeError("index takes no names", "it reads the whole game", next="fivemforge vanilla index")
        return {**vanilla.build_index(a.rebuild), "next": "fivemforge vanilla find <name or hash>"}
    if a.action == "status":
        return _status()
    if a.action == "at":
        return _place(a)
    if a.action == "find":
        words = a.words
    elif a.action in vanilla.kinds() or not vanilla.ready():
        raise ForgeError(f"no action {a.action!r}", f"one of {', '.join(ACTIONS)}", next="fivemforge vanilla")
    else:  # `vanilla prop_bench_01a`
        words = [a.action, *a.words]
    words = " ".join(words).replace("*", " ").split()  # prop_*bench: every part has to be in the name
    if not re.search(r"\w", "".join(words)):
        raise ForgeError("find what?", "a name, words of a name, or a hash", next="fivemforge vanilla find prop_bench_01a")
    if not vanilla.ready():
        raise ForgeError(
            "the game is not indexed yet", "about a minute, reads your GTA V Legacy without changing it", next="fivemforge vanilla index"
        )
    return _find(" ".join(words), a.kind, max(1, a.limit))


def _place(a) -> dict:
    parts = " ".join(a.words).replace(",", " ").split()
    spot = []
    while parts and len(spot) < 3 and re.fullmatch(r"-?\d+(\.\d*)?", parts[0]):
        spot.append(float(parts.pop(0)))
    if len(spot) < 2:
        raise ForgeError("at which place?", "x and y in metres, z when it is known", next="fivemforge vanilla at -52 -1294 29 door")
    if not vanilla.ready():
        raise ForgeError(
            "the game is not indexed yet", "about a minute, reads your GTA V Legacy without changing it", next="fivemforge vanilla index"
        )
    out = place.at(*spot[:2], spot[2] if len(spot) > 2 else None, a.radius, a.square, " ".join(parts), a.limit)
    return {**out, "note": "from the map files of the installed game: the ground is terrain, buildings and interiors, not single props, and what a server adds is "
            "not in it. An interior far above or below a place is another place of the game"}


def _status() -> dict:
    if not vanilla.ready():
        game = vanilla.folder()  # says what to do when there is none
        return {"indexed": False, "folder": str(game), "build": vanilla.game_build(game), "next": "fivemforge vanilla index"}
    old = vanilla.outdated()
    return {
        "indexed": True,
        **vanilla.about(),
        **({"outdated": "the game changed since"} if old else {}),
        "next": "fivemforge vanilla index" if old else "fivemforge vanilla find <name or hash>",
    }


def _find(text: str, kind: str | None, limit: int) -> dict:
    if kind and kind not in vanilla.kinds():
        raise ForgeError(f"no kind {kind!r}", f"one of {', '.join(k for k in vanilla.kinds() if len(k) > 1)}")
    number = _number(text)
    if number is not None:
        known = vanilla.names(number)
        box = vanilla.archetype(number)
        if not known and not box:
            return {
                "ok": False,
                "hash": f"0x{number:08X}",
                "note": "nothing in the installed game has a name or an archetype with this hash",
                "next": f"fivemforge data hash 0x{number:08X}",
            }
        if len(known) != 1:
            return {"hash": f"0x{number:08X}", "names": known or "an archetype without a known name", **({"archetype": _box(box)} if box else {})}
        text = known[0]["name"]
    rows, total = vanilla.search(text, kind, limit)
    exact = next((r for r in rows if r["name"].lower() == text.lower()), None)
    out: dict = {}
    if exact:
        out = _one(exact, kind)
        rows, total = [r for r in rows if r is not exact], total - 1
    elif not rows:
        near = vanilla.near(text)
        return {
            "ok": False,
            "note": f"nothing in the installed game is called {text!r}" + (f" as {kind}" if kind else ""),
            **({"close": near, "next": f"fivemforge vanilla find {near[0]}"} if near else {}),
        }
    if rows:
        out["others" if exact else "names"] = [f"{r['name']}: {', '.join(r['kinds'])}" for r in rows[: 8 if exact else limit]]
        out["total"] = total
    if not exact:
        name = rows[0]["name"]
        out["next"] = f"fivemforge vanilla find {name}" if re.fullmatch(r"[\w.-]+", name) else f'fivemforge vanilla find "{name}"'
    return out


def _number(text: str) -> int | None:
    if re.fullmatch(r"0[xX][0-9a-fA-F]{1,8}", text):
        return int(text, 16)
    if re.fullmatch(r"-?\d{6,10}", text) and -(1 << 31) <= int(text) < 1 << 32:
        return int(text) & 0xFFFFFFFF
    return None


def _box(a: dict) -> dict:
    size = [round(h - lo, 2) for lo, h in zip(a["lo"], a["hi"])]
    return {
        "kind": a["kind"],
        "lod_distance": a["lod"],
        "size_m": size,
        "from": a["lo"],
        "to": a["hi"],
        **({"txd": a["txd"]} if a["txd"] else {}),
        "ytyp": a["at"],
    }


def _one(row: dict, kind: str | None) -> dict:
    name = row["name"]
    out: dict = {"name": name, "hash": f"0x{joaat(name):08X}", "kinds": row["kinds"]}
    box = vanilla.archetype(name)
    if box:
        out["archetype"] = _box(box)
    files = [(k, vanilla.file(name, k)) for k in row["kinds"]]
    files = [(k, f) for k, f in files if f]
    if files:
        out["files"] = {k: f"{f['memory'] / 1048576:.2f} MiB, {f['at']}" if f["memory"] else f["at"] for k, f in files}
    inside = vanilla.textures(name)
    if inside:
        out["textures"] = [f"{t['name']} {t['width']}x{t['height']} {t['format']} {t['mips']} mips" for t in inside[:40]]
        if len(inside) > 40:
            out["textures_total"] = len(inside)
    if "texture" in row["kinds"]:
        out["texture_in"] = vanilla.dictionaries_with(name)[:12]
    if not files and "at" in row and not row["at"].startswith("in "):
        out["defined_in"] = row["at"]
    if files:
        k, f = next(((k, f) for k, f in files if k == kind), files[0])
        archive, _, inner = f["at"].partition(".rpf/")
        path = f"{vanilla.about()['folder']}/{archive}.rpf".replace("\\", "/")
        out["next"] = f"fivemforge asset rpf extract {quoted(path)} --match {quoted(inner)} --out <folder>"
    return out
