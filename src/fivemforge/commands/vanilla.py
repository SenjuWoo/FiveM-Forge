"""vanilla: names, archetypes, textures and models of the GTA V that is installed on this PC, and what stands at a place."""

from __future__ import annotations

import re

from .. import place, place_view, vanilla
from ..assets import quoted
from ..registry import arg, command
from ..util import ForgeError, joaat

ACTIONS = ("status", "index", "find", "at", "building", "view", "preview", "icons")


@command(
    "vanilla",
    "GTA V index: names, hashes, textures, props at a place, building shell fit, world renders, prop sheets, pictures of props for a shop or an inventory",
    "look up",
    args=[
        arg("action", nargs="?", default="status", help="status, index, find, at, building, view, preview or icons"),
        arg("words", nargs="*", help="find: name/hash; at/building/view: x y [z] [words]; preview: model names (max 16); icons: model names, or item=model (max 64)"),
        arg("--kind", help="find: only this kind (ytd, ydr, archetype, texture, vehicle, ped, weapon, sound)"),
        arg("--limit", type=int, default=20, help="names, or objects"),
        arg("--radius", type=float, metavar="M", help="at (15), building/view (35): search radius in metres"),
        arg("--square", type=float, default=10.0, metavar="M", help="at: side of the square free below the ground"),
        arg("--server", metavar="DIR", help="building/view/preview/icons: include custom maps, interiors or assets from this server"),
        arg("--out", metavar="PATH", help="view: output folder; preview: output .png path; icons: output folder"),
        arg("--size", type=int, metavar="PX", help="view: picture width (960); preview: tile size (384); icons: 256"),
        arg("--full", action="store_true", help="building: show every candidate"),
        arg("--force", action="store_true", help="view/preview/icons: write over pictures the forge did not make"),
        arg("--rebuild", action="store_true", help="index: read every archive again"),
    ],
    examples=[
        "fivemforge vanilla index",
        "fivemforge vanilla find prop bench",
        "fivemforge vanilla at -52 -1294 29 door --radius 30",
        "fivemforge vanilla building 86.4 -227.1 56.6 --server .",
        "fivemforge vanilla view 86.4 -227.1 56.6 --out views --server .",
        "fivemforge vanilla preview prop_office_desk_01 prop_off_chair_01 --out sheet.png",
        "fivemforge vanilla icons water=prop_ld_flow_bottle burger=prop_cs_burger_01 --out my_shop/web/images",
    ],
    notes="Reads GTA V Legacy without changing it (names, sizes, boxes cached locally). `data hash`, `check`, `map` and `clothing` use it.",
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
    if a.action == "building":
        return _building(a)
    if a.action == "view":
        return _view(a)
    if a.action == "preview":
        return _preview(a)
    if a.action == "icons":
        if not a.words or not a.out:
            raise ForgeError("icons of what, and where to?", "model names, or <item>=<model>, and --out <folder>", next="fivemforge vanilla icons water=prop_ld_flow_bottle --out icons")
        return place_view.icon_models(a.words, a.out, size=a.size, server=a.server, force=a.force)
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


def _coords(words: list[str], example: str) -> tuple[list[float], list[str]]:
    parts = " ".join(words).replace(",", " ").split()
    spot = []
    while parts and len(spot) < 3 and re.fullmatch(r"-?\d+(\.\d*)?", parts[0]):
        spot.append(float(parts.pop(0)))
    if len(spot) < 2:
        raise ForgeError("at which place?", "x and y in metres, z when it is known", next=example)
    if not vanilla.ready():
        raise ForgeError(
            "the game is not indexed yet", "about a minute, reads your GTA V Legacy without changing it", next="fivemforge vanilla index"
        )
    return spot, parts


def _place(a) -> dict:
    spot, parts = _coords(a.words, "fivemforge vanilla at -52 -1294 29 door")
    out = place.at(*spot[:2], spot[2] if len(spot) > 2 else None, 15.0 if a.radius is None else a.radius, a.square, " ".join(parts), a.limit)
    return {**out, "note": "from the map files of the installed game: the ground is terrain, buildings and interiors, not single props, and what a server adds is "
            "not in it. An interior far above or below a place is another place of the game"}


def _building(a) -> dict:
    spot, _ = _coords(a.words, "fivemforge vanilla building 86.4 -227.1 56.6")
    out = place.building(*spot[:2], spot[2] if len(spot) > 2 else None, a.radius, server=a.server, full=a.full)
    return {**out, "next": f"fivemforge vanilla view {_words(spot, out, a)} --out views"}


def _words(spot, out: dict, a) -> str:
    """The same place again, with the height that was found."""
    x, y, z = [*spot, out["place"][2]][:3]
    return f"{x:g} {y:g} {z:g}" + (f" --radius {a.radius:g}" if a.radius is not None else "") + (f" --server {quoted(a.server)}" if a.server else "")


def _view(a) -> dict:
    spot, _ = _coords(a.words, "fivemforge vanilla view 86.4 -227.1 56.6 --out views")
    if not a.out:
        raise ForgeError("vanilla view needs --out <folder>", "where to save site_plan.png and the street-level renders",
                         next=f"fivemforge vanilla view {' '.join(f'{c:g}' for c in spot)} --out views")
    return place_view.view_place(*spot[:2], spot[2] if len(spot) > 2 else None, out=a.out, radius=a.radius, server=a.server, size=a.size, force=a.force)


def _preview(a) -> dict:
    if not a.words:
        raise ForgeError("preview which models?", "give 1 to 16 model names or hashes",
                         next="fivemforge vanilla preview prop_office_desk_01 prop_off_chair_01 --out sheet.png")
    if not a.out:
        raise ForgeError("vanilla preview needs --out <file.png>", "where to save the contact sheet",
                         next="fivemforge vanilla preview " + " ".join(a.words[:3]) + " --out sheet.png")
    return place_view.preview_models(a.words, a.out, size=a.size, server=a.server, force=a.force)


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
