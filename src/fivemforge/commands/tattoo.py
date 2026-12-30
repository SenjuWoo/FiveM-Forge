"""tattoo: pictures to tattoo packs and hair fades, checks, and a look at where a design lands on the body."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from .. import reload
from ..registry import arg, command
from ..util import ForgeError, clip, rel

ACTIONS = {
    "build": "pictures (skull@left-forearm.png, left-forearm/skull.png or tattoos.json) -> add-on resource",
    "places": "the named places on the body with position, size and zone",
    "view": "picture of a design on the body: a tattoo resource, or one image with --place",
    "info": "what a tattoo resource holds, with the names scripts need",
    "check": "registration, names, zones, textures and shop entries of a resource or a whole server",
}
UNPROVEN = "how it looks on the skin in the game; position and proportions follow the game's own tattoos"
SORTING = (
    "setr game_enableStableOverlaySort true in server.cfg: without it players can see one another with wrong tattoos once there are add-on packs"
)


@command(
    "tattoo",
    "Make and check tattoos and hair fades: " + ", ".join(ACTIONS),
    "assets",
    args=[
        arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
        arg("what", nargs="*", help="folder, picture or resource"),
        arg("--out", metavar="PATH", help="build: resource folder; view: picture file or folder"),
        arg("--name", metavar="NAME", help="pack name, part of every tattoo name and stored with characters; default: the folder name"),
        arg(
            "--place",
            metavar="PLACE",
            help="for pictures whose name or folder does not say it: chest, back, left-forearm, right-calf ..., hair for fades",
        ),
        arg("--size", type=float, metavar="CM", help="height of the whole picture in centimetres; default: the usual size at that place"),
        arg("--up", type=float, default=0.0, metavar="CM", help="move up (or down, negative)"),
        arg("--rotation", type=float, default=0.0, metavar="DEG", help="turn the picture"),
        arg("--ped", choices=["male", "female", "both"], default="both"),
        arg("--price", type=int, default=500, metavar="N", help="cost in the shop metadata"),
        arg("--white", action="store_true", help="the drawing is on white paper: make the paper transparent"),
        arg("--canvas", type=int, choices=[256, 512, 1024], default=512, help="side of the textures (512, like the game's own)"),
        arg("--edition", choices=["legacy", "enhanced", "both"], default="legacy", help="which game the files are for"),
        arg("--no-picture", action="store_true", help="build: skip the picture"),
        arg("--full", action="store_true", help="every row"),
        arg("--force", action="store_true", help="replace existing output"),
    ],
    examples=[
        "fivemforge tattoo build ink --out resources/ink",
        "fivemforge tattoo build skull.png --place left-forearm --size 14 --out resources/ink",
        "fivemforge tattoo view skull.png --place chest",
        "fivemforge tattoo check resources",
    ],
    notes="Per design settings go into tattoos.json. Background, code to apply and store tattoos: fivemforge guide tattoos",
)
def tattoo(a) -> dict:
    return {"build": _build, "places": _places, "view": _view, "info": _info, "check": _check}[a.action](a)


def _one(a, what: str) -> Path:
    if len(a.what) != 1:
        raise ForgeError(f"tattoo {a.action} needs {what}", ACTIONS[a.action], next="fivemforge tattoo --help")
    p = Path(a.what[0])
    if not p.exists():
        raise ForgeError(f"no file or folder {p}", "check the path")
    return p


def _common(a) -> dict:
    return {"size": a.size, "up": a.up, "rotation": a.rotation, "ped": a.ped, "price": a.price, "white": a.white}


def _places(a) -> dict:
    from ..clothing import tattoo as t

    rows = {}
    for name, p in t.places().items():
        rows.setdefault(p["zone"], {})[name] = f"{round(p['m'][2] * 200 * t.METRES[p['zone']])} cm"
    return {
        "places": rows,
        "note": 'with the usual height of the whole picture there; median of the game\'s own tattoos. Other spots: "uv" and "scale" in tattoos.json',
        "next": "fivemforge tattoo view skull.png --place left-forearm",
    }


def _rows(designs, pictures: dict | None = None) -> list[tuple]:
    from ..clothing import tattoo as t

    out = []
    for d in designs:
        s = d.sexes[0]
        out.append((t.place(d.place)["zone"], *d.on(s), d.rotation, (pictures or {}).get(d.name, d.image)))
    return out


def _draw(rows: list[tuple], out: Path, ped: str, force: bool = False) -> dict:
    from ..clothing import tattoo_view

    return tattoo_view.draw(rows, out, force=force, ped=ped)


def _build(a) -> dict:
    from ..clothing import pack
    from ..clothing import tattoo as t

    source = _one(a, "one folder, picture or tattoos.json")
    if not a.out:
        raise ForgeError("where should the resource go?", "add --out resources/<name>")
    out = Path(a.out)
    pack.check_out(out, [source], a.force, t.RECORD)
    designs, options = t.scan(source, a.place, **_common(a))
    name = pack.check_name(a.name or options.get("name") or t._last(out).get("pack") or t._word(out.name))
    got = t.build(designs, out, name, a.edition, a.canvas)
    rows, count = _findings(out, a.edition)
    result = {
        "ok": not any(f["level"] == "error" for f in rows),
        "resource": str(out),
        "collection": got["collection"],
        "designs": len(designs),
        "tattoos": clip(
            [{k: r[k] for k in ("name", "place", "male", "female")} for r in got["rows"]], 200 if a.full else 8, f"all in {out / t.RECORD}"
        ),
        **({"findings": clip(rows, 500 if a.full else 12)} if rows else {}),
        **({"notes": got["notes"][:12]} if got["notes"] else {}),
    }
    if not a.no_picture:
        files = {d.name: out / "stream" / f"{name}_{d.name}.ytd" for d in designs}
        shown = designs[:12]
        result.update(_draw(_rows(shown, files), out.parent / "tattoo_views" / f"{name}.png", designs[0].sexes[0]))
        if len(shown) < len(designs):
            result["picture_shows"] = "the first 12 designs"
    return {
        **result,
        "apply": f"AddPedDecorationFromHashes(ped, joaat('{got['collection']}'), "
        f"joaat('{next(v for r in got['rows'][:1] for v in (r['male'], r['female']) if v)}'))",
        "checked": f"{count} textures and the overlay file read back",
        "not_checked": UNPROVEN,
        "next": [
            *(["look at the picture; --size, --up or another --place moves a design"] if not a.no_picture else []),
            f"ensure {out.name} in server.cfg",
            "menu: illenium_tattoos.txt has the rows for illenium-appearance; own code: fivemforge guide tattoos",
        ],
        **reload.note("clothing"),
        "watch": SORTING,
    }


def _view(a) -> dict:
    from ..clothing import look
    from ..clothing import tattoo as t

    path = _one(a, "a tattoo resource or one picture")
    if path.is_dir():
        found = [(f, t.overlays(f)) for f in path.rglob("*.xml") if t.is_overlay(f)]
        streamed = {f.stem.lower(): f for f in path.rglob("*.ytd") if "stream_enhanced" not in f.parts}
        rows, names = [], []
        for _, col in found:
            for p in col["presets"]:
                if p["gender"] != ("GENDER_FEMALE" if a.ped == "female" else "GENDER_MALE") and p["gender"] != "GENDER_DONTCARE":
                    continue
                if p["txd"].lower() in streamed and p["zone"] in t.ZONES and (not a.name or a.name.lower() in p["name"].lower()):
                    rows.append((p["zone"], p["uv"], p["scale"], p["rotation"], streamed[p["txd"].lower()]))
                    names.append(p["name"])
        if not rows:
            raise ForgeError(
                f"no tattoo with a texture found in {path}" + (f" for {a.name}" if a.name else ""), "fivemforge tattoo check " + str(path)
            )
        return {
            **_draw(rows[:12], look.target(a.out or path.parent / "tattoo_views", f"{path.name}.png"), "f" if a.ped == "female" else "m", a.force),
            "shows": names[:12],
            **({"more": len(rows) - 12, "hint": "--name <part of a name> picks others"} if len(rows) > 12 else {}),
            "not_checked": UNPROVEN,
        }
    designs, _ = t.scan(path, a.place, **_common(a))
    uv, scale = designs[0].on(designs[0].sexes[0])
    return {
        **_draw(_rows(designs[:12]), look.target(a.out or path.parent / "tattoo_views", f"{path.stem}.png"), designs[0].sexes[0], a.force),
        "place": designs[0].place,
        "uvPos": uv,
        "scale": scale,
        "not_checked": UNPROVEN,
        "next": f"fivemforge tattoo build {path} --place {designs[0].place} --out resources/<name>",
    }


def _findings(folder: Path, edition: str) -> tuple[list[dict], int]:
    from ..clothing import tattoo as t
    from ..resources import Resource

    res = Resource(folder)
    rows = [f for e in (("legacy", "enhanced") if edition == "both" else (edition,)) for f in t.check(res, e == "enhanced", deep=True)[0]]
    return list({(f["rule"], f["file"], f["message"]): f for f in rows}.values()), sum(f.endswith(".ytd") for f in res.files)


def _info(a) -> dict:
    from ..clothing import tattoo as t

    path = _one(a, "a tattoo resource or overlay file")
    files = [path] if path.is_file() else [f for f in sorted(path.rglob("*.xml")) if t.is_overlay(f)]
    if not files:
        raise ForgeError(f"no overlay file in {path}", "a tattoo resource has an .xml with <PedDecorationCollection>")
    out = []
    for f in files:
        try:
            col = t.overlays(f)
        except ValueError as e:
            raise ForgeError(f"{f.name}: {e}", "fivemforge tattoo check " + str(path)) from None
        rows = [f"{p['name']} {p['zone']} {p['gender'].replace('GENDER_', '').lower()}" + (" fade" if p["fade"] else "") for p in col["presets"]]
        out.append(
            {
                "file": rel(f, path) if path.is_dir() else f.name,
                "collection": col["collection"],
                "zones": dict(Counter(p["zone"] for p in col["presets"])),
                "tattoos": clip(rows, 1000 if a.full else 25, "--full shows all"),
            }
        )
    return {"collections": out, "apply": f"AddPedDecorationFromHashes(ped, joaat('{out[0]['collection']}'), joaat('<name>'))"}


def _check(a) -> dict:
    from ..clothing import tattoo as t
    from ..resources import find_resources

    if not a.what:
        raise ForgeError("tattoo check needs a resource or the server's resources folder", ACTIONS["check"])
    rows, seen, owner = [], [], {}
    for w in a.what:
        if not Path(w).is_dir():
            raise ForgeError(f"no folder {w}", "check the path")
        for r in find_resources(Path(w)):
            found, collections = t.check(r, a.edition != "legacy", deep=True)
            if not collections and not found:
                continue
            seen.append({"resource": r.name, "collections": collections})
            rows += [{**f, "resource": r.name} for f in found]
            for c in collections:
                if owner.setdefault(c.lower(), r.name) != r.name:
                    rows.append(
                        {
                            "rule": "TATTOO-TWICE",
                            "level": "error",
                            "resource": r.name,
                            "file": "",
                            "message": f"{owner[c.lower()]} has a collection {c} too",
                            "fix": "rename one of them, in the file and in the scripts",
                        }
                    )
    if not seen:
        raise ForgeError("no tattoo resource found", "a tattoo resource has an .xml with <PedDecorationCollection>")
    order = {"error": 0, "warning": 1, "info": 2}
    rows.sort(key=lambda f: order[f["level"]])
    return {
        "ok": not any(f["level"] == "error" for f in rows),
        "resources": clip(seen, 500 if a.full else 12),
        "counts": dict(Counter(f["level"] for f in rows)),
        "findings": clip(rows, 500 if a.full else 15, "--full shows all"),
        "not_checked": UNPROVEN,
    }
