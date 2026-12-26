"""What a server has: items, vehicles, weapons, jobs, gangs, emotes, blips, sounds; and whether its resources agree with each other.

Lists are read from the Lua tables themselves (`luaparse`), so it does not matter how they are laid out. Where the tables are says
"catalog" in the server's .fivemforge.json, else the usual file names. What cannot be read is named in `notes`, never counted as zero.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from functools import cached_property
from pathlib import Path

from . import data, jslite, luaparse as lp, pictures, vanilla
from .clothing import catalog as cloth_cat, ped_catalog
from .server import scope
from .util import ForgeError, clip, fitting, read_text
from .vehicles.data import base as vehicle_base

USUAL = {
    "items": ("data/items.lua", "shared/items.lua", "items.lua"),
    "vehicles": ("shared/vehicles.lua", "vehicles.lua"),
    "weapons": ("data/weapons.lua", "shared/weapons.lua"),
    "jobs": ("shared/jobs.lua", "config/jobs.lua", "jobs.lua"),
    "gangs": ("shared/gangs.lua", "config/gangs.lua", "gangs.lua"),
    "emotes": ("shared/animations.lua", "animationlist.lua", "animationlistcustom.lua", "emotes.lua"),
}
MONEY = {"money", "cash", "bank", "black_money", "dirty_money", "markedbills"}
ITEM_CALLS = {"AddItem", "RemoveItem", "HasItem", "GetItemByName", "GetItemsByName", "CanCarryItem", "GetItemCount",
              "addInventoryItem", "removeInventoryItem", "getInventoryItem", "canCarryItem"}
OF_TESTS = re.compile(r"(^|/)(tests?|spec|node_modules|\.git|\.forge)/|_spec\.lua$", re.I)
SCENARIO = re.compile(r"(?:WORLD|PROP)_[A-Z0-9_]+")
SCENARIO_CALL = re.compile(r"""\bTaskStartScenario(?:InPlace|AtPosition)\s*\([^,\n]+,\s*['"]((?:WORLD|PROP)_[A-Z0-9_]+)['"]""")
WEAPON_META = re.compile(r"<Name>\s*((?:WEAPON|GADGET|VEHICLE_WEAPON)_[^<\s]+)\s*</Name>", re.I)
SPOTS = ("coords", "coord", "pos", "position", "location", "vector", "vec")


class Index:
    """One look at a server: every Lua file is read and parsed once, by whoever asks first."""

    def __init__(self, path):
        self.scope = scope.of(path)
        self.server, self.root, self.profile = self.scope.server, self.scope.root, self.scope.profile
        self.resources = self.scope.resources
        if not self.resources:
            raise ForgeError(f"no resources in {path}", "give the server folder, its resources folder or one resource", next="fivemforge survey <folder>")
        self.notes: list[str] = []
        self.idle_cars: dict[str, str] = {}  # in a vehicles.meta that no data_file line loads
        self._trees: dict[Path, lp.Node | None] = {}

    def at(self, path: Path, line: int = 0) -> str:
        rel = path.relative_to(self.server).as_posix() if self.server in path.parents else str(path)
        return f"{rel}:{line}" if line else rel

    def tree(self, path: Path) -> lp.Node | None:
        """None for an escrowed file, and with a note for one that is no valid Lua."""
        if path not in self._trees:
            self._trees[path] = None
            if path.is_file() and not locked(path):
                try:
                    self._trees[path] = lp.parse(read_text(path))
                except (lp.LuaSyntaxError, RecursionError) as e:
                    self.notes.append(f"{self.at(path)} is not read: {e}")
        return self._trees[path]

    def listed(self, key: str) -> list[Path]:
        """The files that hold a list: named in the profile, else found by their usual names."""
        named = self._named(key)
        if named is not None:
            files = named
        else:
            files = [r.path / f for r in self.resources for f in r.files
                     if not OF_TESTS.search(f) and any(f"/{f.lower()}".endswith(f"/{x}") for x in USUAL[key])]
        for f in files:
            if f.is_file() and locked(f):
                self.notes.append(f"{self.at(f)} is escrowed and cannot be read")
        return files

    def _named(self, key: str) -> list[Path] | None:
        table = self.profile.get("catalog") or {}
        value = table.get(key) if isinstance(table, dict) else None
        if value is None:
            return None
        rows = [value] if isinstance(value, str) else value
        if not isinstance(rows, list) or not all(isinstance(x, str) for x in rows):
            raise ForgeError(f'"catalog": {{"{key}": ...}} in .fivemforge.json is no path or list of paths', f'"{key}": "resources/x/shared/{key}.lua"')
        out = []
        for x in rows:
            path = self.server / x
            if path.exists():
                out.append(path)
            else:
                self.notes.append(f".fivemforge.json names {x} for {key}, and it is not there")
        return out

    def scripts(self):
        """(resource, path in it, file) of what may run: Lua, JavaScript and TypeScript, without tests and web libraries."""
        for r in self.resources:
            for f in r.files:
                p = r.path / f
                if p.suffix.lower() in (".lua", ".js", ".ts") and not OF_TESTS.search(f) and "stream" not in f.split("/")[0]:
                    yield r, f, p

    # ---- items -----------------------------------------------------------------------------------------------------------

    @cached_property
    def item_images(self) -> tuple[dict[str, Path], list[Path]]:
        dirs = self._named("item_images")
        if dirs is None:
            dirs = [d for r in self.resources for x in ("web/images", "html/images", "images") if (d := r.path / x).is_dir()]
        found: dict[str, Path] = {}
        for d in dirs:
            for p in sorted(d.iterdir()) if d.is_dir() else ():
                if p.suffix.lower() in (".png", ".webp", ".jpg", ".jpeg"):
                    found.setdefault(p.name.lower(), p)
                    found.setdefault(p.stem.lower(), p)
        return found, dirs

    @cached_property
    def items(self) -> list[dict]:
        images = self.item_images[0]
        out: dict[str, dict] = {}
        files = self.listed("items")
        for path in dict.fromkeys([*files, *(self.listed("weapons") if files else ())]):  # ox_inventory keeps weapons, ammo and parts there
            for name, node, line in entries(self.tree(path)):
                f = fields(node)
                if name in out or not ({"label", "weight"} & f.keys() or {"name", "image"} <= f.keys()):
                    continue
                client = fields(f["client"]) if "client" in f and f["client"].k == "Table" else {}
                image = text(f.get("image")) or text(client.get("image"))
                web = image and re.match(r"(https?|nui)://", image)
                shown = None if web else images.get(Path(image).name.lower() if image else name.lower())
                weight = number(f.get("weight"))
                out[name] = {
                    "name": name,
                    "label": text(f.get("label")) or name,
                    "weight": weight,
                    "stack": not (is_(f.get("stack"), False) or is_(f.get("unique"), True)),
                    **({"icon": icon} if (icon := text(f.get("icon"))) else {}),
                    "has_image": bool(web or shown),
                    **({"image": image} if image else {}),
                    **({"image_path": str(shown)} if shown else {}),
                    "defined_in": self.at(path, line),
                }
        if not out:
            self.notes.append("no item list was understood: items may be in the database (ESX), escrowed, or in a file only \"catalog\": "
                              '{"items": "<path>"} in .fivemforge.json can name')
        return list(out.values())

    # ---- vehicles and weapons ----------------------------------------------------------------------------------------------

    @cached_property
    def addon_cars(self) -> dict[str, str]:
        from .vehicles.fleet import Fleet

        out: dict[str, str] = {}
        fleet = Fleet(self.resources)
        idle = {r.path / f for r, f, _, _ in fleet.unloaded}
        for car in fleet.cars:
            if car.meta.path in idle:
                self.idle_cars[car.name.lower()] = f"{car.res.name}/{car.meta.path.name}"
            else:
                out.setdefault(car.name.lower(), car.res.name)
        for r, f, _ in fleet.broken:
            self.notes.append(f"{r.name}/{f} is no valid metadata, so its cars are not counted")
        return out

    @cached_property
    def vehicles(self) -> list[dict]:
        known = {k.lower() for part in ("vehicles", "variations") for k in vehicle_base().get(part, {})}
        out: dict[str, dict] = {}
        for path in self.listed("vehicles"):
            for node in tables(self.tree(path)):
                f = fields(node)
                model = ped_catalog._model(f.get("model")) or ""  # 'name' or `name`
                if not model or model in out:
                    continue
                addon = self.addon_cars.get(model)
                out[model] = {
                    "model": model,
                    **{k: v for k in ("category", "class", "shop") if (v := text(f.get(k)))},
                    "price": number(f.get("price")),
                    "source": "addon" if addon else "vanilla" if model in known or vanilla.ready() and vanilla.has("vehicle", model) else "missing",
                    **({"resource": addon} if addon else {}),
                    **({"not_loaded": idle} if not addon and (idle := self.idle_cars.get(model)) else {}),
                    "defined_in": self.at(path, node.line),
                }
        for model, res in sorted(self.addon_cars.items()):
            out.setdefault(model, {"model": model, "source": "addon", "resource": res, "listed": False})
        return list(out.values())

    @cached_property
    def weapons(self) -> list[dict]:
        out: dict[str, dict] = {}

        def add(name: str, **row):
            if re.match(r"(?i)(weapon|gadget)_\w+$", name):
                out.setdefault(name.upper(), {"name": name.upper(), **row})

        for path in [*self.listed("weapons"), *self.listed("items")]:
            for name, node, line in entries(self.tree(path)):
                f = fields(node)
                label = text(f.get("label"))
                add(text(f.get("name")) or name, **({"label": label} if label else {}), source="script", defined_in=self.at(path, line))
            if path in self.listed("weapons") and self.tree(path):
                for n in lp.walk(self.tree(path)):
                    if n.k in ("Str", "Hash"):
                        add(n.value, source="script", defined_in=self.at(path, n.line))
        for r in self.resources:
            for f in r.files:
                if f.lower().endswith(".meta") and "weapon" in f.lower():
                    for name in WEAPON_META.findall(read_text(r.path / f)):
                        add(name, source="meta", defined_in=f"{r.name}/{f}")
        return list(out.values())

    # ---- jobs and gangs ----------------------------------------------------------------------------------------------------

    def roles(self, key: str) -> list[dict]:
        out: dict[str, dict] = {}
        for path in self.listed(key):
            for name, node, line in entries(self.tree(path), "grades"):
                f = fields(node)
                if name in out or f.get("grades") is None:
                    continue
                grades = []
                for i, (k, v) in enumerate(f["grades"].items if f["grades"].k == "Table" else (), 1):
                    if v.k != "Table":
                        continue
                    g = fields(v)
                    grades.append({
                        "grade": str(k.value if k is not None and k.k in ("Str", "Num") else i),
                        "name": text(g.get("name")) or text(g.get("label")) or "",
                        **({"payment": pay} if (pay := number(g.get("payment") or g.get("salary"))) is not None else {}),
                        **({"isboss": True} if is_(g.get("isboss"), True) else {}),
                    })
                kind = text(f.get("type"))
                out[name] = {"name": name, "label": text(f.get("label")) or name, **({"type": kind} if kind else {}), "grades": grades,
                             "defined_in": self.at(path, line)}
        if not out:
            self.notes.append(f"no list of {key} was understood" + (": ESX keeps jobs in the database" if key == "jobs" else ""))
        return list(out.values())

    # ---- emotes ------------------------------------------------------------------------------------------------------------

    @cached_property
    def emotes(self) -> list[dict]:
        """The tables of rpemotes and dpemotes: Section = { ["name"] = { "dictionary", "clip", "Label", options } }."""
        out = []
        for path in dict.fromkeys(self.listed("emotes")):
            tree = self.tree(path)
            for section, table in sections(tree) if tree else ():
                for key, node in table.items:
                    if key is None or key.k != "Str" or node.k != "Table":
                        continue
                    words = [v.value for k, v in node.items if k is None and v.k == "Str"]
                    if not words:
                        continue
                    options = next((fields(v) for k, v in node.items if k is not None and k.k == "Str" and k.value.lower() == "animationoptions" and v.k == "Table"), {})
                    options = {k.lower(): v for k, v in {**fields(node), **options}.items()}
                    row = {"name": key.value.lower(), "category": section}
                    if words[0].lower().endswith(("scenario", "scenarioobject")):
                        row["scenario"] = words[1] if len(words) > 1 else ""
                    elif words[0] == "Expression":
                        row["clip"] = words[1] if len(words) > 1 else ""
                    else:
                        row |= {"dict": words[0], **({"clip": words[1]} if len(words) > 1 else {})}
                    row |= {k: v for k, v in (("label", words[2] if len(words) > 2 else None), ("prop", text(options.get("prop"))),
                                              ("bone", number(options.get("propbone")))) if v is not None}
                    out.append({**row, "defined_in": self.at(path, key.line)})
        return out

    @cached_property
    def broken_animations(self) -> list[str]:
        out = []
        for r in self.resources:
            for f in r.files:
                if f.lower().endswith(".ycd") and "stream" in f.lower() and first(r.path / f) not in (b"RSC7", b"RSC8", b"FXAP"):
                    out.append(f"{r.name}/{f}")
        return out

    # ---- blips -------------------------------------------------------------------------------------------------------------

    @cached_property
    def blips(self) -> list[dict]:
        sprites = {int(r[0]): r[1] for r in data.table("blips").rows}
        colours = {int(r[0]): r[1] for r in data.table("blip-colours").rows if not r[-1]}  # the others only count for friend or enemy
        out = []
        for r, f, p in self.scripts():
            if locked(p):
                continue
            src = read_text(p)
            if not re.search(r"(?i)sprite", src) or p.stat().st_size > 5_000_000:
                continue
            tree = self.tree(p) if p.suffix.lower() == ".lua" else None
            found = [*called_blips(tree), *listed_blips(tree)] if tree else js_blips(src) if p.suffix.lower() != ".lua" else []
            for b in sorted(found, key=lambda b: b["line"]):
                out.append({
                    "resource": r.name, "at": f"{r.name}/{f}:{b['line']}", "sprite": b["sprite"], "sprite_name": sprites.get(b["sprite"], ""),
                    **({"color": b["colour"], "color_name": colours.get(b["colour"], "")} if b.get("colour") is not None else {}),
                    **{k: b[k] for k in ("label", "coords") if b.get(k)},
                })
        return out

    # ---- sounds ------------------------------------------------------------------------------------------------------------

    @cached_property
    def sounds(self) -> dict:
        count, missing = Counter(), []
        for r in self.resources:
            names = [f.lower() for f in r.files]
            count.update(x for n in names for x in (".awc", ".rel") if n.endswith(x))
            try:
                lines = r.manifest.meta.get("data_file", [])
            except ForgeError:
                continue
            for e in lines:
                if not e.value.upper().startswith("AUDIO_") or not isinstance(e.extra, str):
                    continue
                target = e.extra.replace("\\", "/").removeprefix("./").strip("/")
                # audioconfig/x.dat stands for x.dat151.rel, x.dat54.rel ...; a wave pack is a folder
                ok = re.compile(re.escape(target.lower()) + r"(\d*\.rel|\.awc|/.*)?$")
                if not any(ok.match(n) for n in names) and not r.expand(target):
                    missing.append(f"{r.name}: {e.value} -> {target}")
        return {"awc_files": count[".awc"], "rel_files": count[".rel"], "missing_audio_refs": missing}


# ---- reading Lua tables ----------------------------------------------------------------------------------------------------


def first(path: Path, n: int = 4) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read(n)
    except OSError:
        return b""


def locked(path: Path) -> bool:
    return first(path) == b"FXAP"


def fields(node: lp.Node) -> dict[str, lp.Node]:
    return {k.value: v for k, v in node.items if k is not None and k.k == "Str"}


def text(node) -> str | None:
    return node.value if node is not None and node.k == "Str" else None


def number(node) -> int | float | None:
    try:
        v = lp.constant(node) if node is not None else None
    except ValueError:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return int(v) if v == int(v) else v


def is_(node, value: bool) -> bool:
    return node is not None and node.k == ("True" if value else "False")


def tables(tree):
    return (n for n in lp.walk(tree) if n.k == "Table") if tree else ()


def entries(tree, *need: str):
    """(name, table, line) of `name = {...}` and `List["name"] = {...}` whose table has one of these fields; what lies inside is part of it."""
    need = set(need or ("label", "weight", "name"))
    stack = [tree] if tree else []
    while stack:
        n = stack.pop()
        rows = n.items if n.k == "Table" else [(t.key if t.k == "Index" else None, v) for t, v in zip(n.targets, n.values)] if n.k == "Assign" else ()
        found = [(k, v) for k, v in rows if k is not None and k.k in ("Str", "Hash") and v.k == "Table" and need & fields(v).keys()]
        for k, v in found:
            yield k.value, v, k.line
        stack.extend(c for c in reversed(list(lp.children(n))) if not any(c is v for _, v in found))


def sections(tree):
    """(name, table) of `RP.Dances = {...}`, `local Emotes = {...}` and the fields of a returned table."""
    for n in lp.walk(tree):
        if n.k == "Assign":
            for t, v in zip(n.targets, n.values):
                if v.k == "Table":
                    yield (lp.dotted(t) or "?").rsplit(".", 1)[-1], v
                    yield from ((k, x) for k, x in fields(v).items() if x.k == "Table" and nested(x))
        elif n.k in ("Local", "Return"):
            names = [d.name for d in n.decls] if n.k == "Local" else [""] * len(n.values)
            for name, v in zip(names, n.values):
                if v.k == "Table":
                    yield name, v
                    yield from ((k, x) for k, x in fields(v).items() if x.k == "Table" and nested(x))


def nested(table) -> bool:
    return any(k is not None and v.k == "Table" and any(kk is None and x.k == "Str" for kk, x in v.items) for k, v in table.items)


def point(node) -> list | None:
    """[x, y, z] of vec3(...), vector4(...) or {x = , y = , z = }."""
    if node is None:
        return None
    if node.k == "Call" and re.fullmatch(r"vec(tor)?[234]?", lp.callee(node) or ""):
        values = node.args
    elif node.k == "Table":
        f = fields(node)
        values = [f[a] for a in "xyz" if a in f] if "x" in f else [v for k, v in node.items if k is None]
    else:
        return None
    out = [number(v) for v in values[:3]]
    return [round(v, 2) for v in out] if len(out) > 1 and None not in out else None


def listed_blips(tree) -> list[dict]:
    """Tables of a config: { sprite = 52, colour = 2, label = "Shop", coords = vec3(...) }; the place may stand one table further out."""
    out = []

    def go(node, outer, key):
        if node.k == "Table":
            f = {k.lower(): v for k, v in fields(node).items()}
            sprite = number(f.get("sprite"))
            if sprite is not None and ("blip" in key.lower() or {"colour", "color", "scale", "display"} & f.keys()):
                spot = [*(point(f.get(s)) for s in SPOTS), *(point(outer.get(s)) for s in SPOTS)]
                out.append({"line": node.line, "sprite": sprite, "colour": number(f.get("colour") or f.get("color")),
                            "label": text(f.get("label")) or text(f.get("name")) or text(f.get("title")) or text(f.get("text")) or text(outer.get("label")) or text(outer.get("name")),
                            "coords": next((s for s in spot if s), None)})
            for k, v in node.items:
                go(v, f, k.value if k is not None and k.k == "Str" else key)
        else:
            for child in lp.children(node):
                go(child, {}, key)

    go(tree, {}, "")
    return out


def called_blips(tree) -> list[dict]:
    """AddBlipForCoord, SetBlipSprite, SetBlipColour and the name of one blip belong together through the variable it is in."""
    out, now, said = [], {}, None
    for n in lp.walk(tree):
        if n.k in ("Assign", "Local"):
            left = [lp.dotted(t) for t in n.targets] if n.k == "Assign" else [d.name for d in n.decls]
            for name, v in zip(left, n.values):
                if v.k == "Call" and (lp.callee(v) or "").startswith("AddBlipFor"):
                    spot = point(v.args[0]) if len(v.args) == 1 else [number(a) for a in v.args[:3]]
                    now[name] = {"coords": spot if spot and None not in spot else None}
        elif n.k == "Call" and n.args:
            what, name = lp.callee(n) or "", lp.dotted(n.args[0])
            if what in ("AddTextComponentString", "AddTextComponentSubstringPlayerName"):
                said = text(n.args[0])
            elif what == "EndTextCommandSetBlipName" and name in now:
                now[name]["label"] = said
            elif what in ("SetBlipSprite", "SetBlipColour") and len(n.args) > 1 and name:
                row = now.setdefault(name, {})
                if what == "SetBlipColour":
                    row["colour"] = number(n.args[1])
                elif (sprite := number(n.args[1])) is not None:
                    row |= {"sprite": sprite, "line": n.line}
                    out.append(row)
    return [r for i, r in enumerate(out) if not any(r is x for x in out[:i])]


def js_blips(src: str) -> list[dict]:
    src = jslite.strip_comments(src)
    out = []
    for m in re.finditer(r"\bSetBlipSprite\s*\(\s*([\w.]+)\s*,\s*(\d+)\s*\)", src):
        colour = re.search(rf"\bSetBlipColour\s*\(\s*{re.escape(m[1])}\s*,\s*(\d+)", src[m.end():m.end() + 800].split("SetBlipSprite")[0])
        out.append({"line": jslite.line_of(src, m.start()), "sprite": int(m[2]), "colour": int(colour[1]) if colour else None})
    return out


# ---- do the resources agree ------------------------------------------------------------------------------------------------


def check(ix: Index) -> list[dict]:
    out: list[dict] = []

    def add(rule, level, at, message, fix):
        out.append({"rule": rule, "level": level, "at": at, "message": message, "fix": fix})

    items = ix.items
    for it in items:
        if not it["has_image"] and ix.item_images[1]:
            picture = it.get("image") or f"{it['name']}.png"
            add("ITEM-NO-IMAGE", "info", it["defined_in"], f"item {it['name']!r} has no picture {picture}", f"add {picture} to the images of the inventory")
    if items:
        unknown_items(ix, {i["name"].lower() for i in items} | {w["name"].lower() for w in ix.weapons} | MONEY, add)
    for v in ix.vehicles:
        if v["source"] == "missing":
            if "not_loaded" in v:
                add("VEH-UNKNOWN", "warning", v["defined_in"], f"vehicle {v['model']!r} is only in {v['not_loaded']}, which no data_file line loads",
                    "data_file 'VEHICLE_METADATA_FILE' '<file>' in its manifest; fivemforge vehicle check says what else it needs")
            else:
                add("VEH-UNKNOWN", "warning", v["defined_in"], f"vehicle {v['model']!r} is neither of the game nor in a vehicles.meta of this server",
                    "stream its add-on, or remove the entry")
    folders = defaultdict(list)
    for r in ix.resources:
        folders[r.name.lower()].append(ix.at(r.path))
    for name, where in sorted(folders.items()):
        if len(where) > 1:
            add("RES-DUPLICATE", "error", ", ".join(where), f"{len(where)} folders are called {name}; the server only knows one of them", "keep one")
    streamed(ix, add)
    mirrors(ix, add)
    for row in ped_catalog.used(ix.scope, tree=ix.tree)[0]:
        if row["valid"] is False:
            add("PED-UNKNOWN", "error", ", ".join(row["at"]), f"ped {row['model']!r}: {row.get('issue') or 'no such model'}",
                "check the spelling with `fivemforge ped find`, or stream the add-on ped")
    scenarios(ix, add)
    if any(f.lower().endswith(".meta") for r in ix.resources for f in r.files):
        from .vehicles import edit
        for c in edit.ids(ix.resources)["conflicts"]:
            add("VEHICLE-KIT-CLASH", "error", c["resource"], f"{c['what']} id {c['id']} of {c['name']}: {c['problem']}",
                "fivemforge vehicle ids <resources> --apply gives the clashing ones free ids")
    order = {"error": 0, "warning": 1, "info": 2}
    return sorted(out, key=lambda f: (order[f["level"]], f["rule"], f["at"]))


def unknown_items(ix: Index, known: set[str], add) -> None:
    lists = {*ix.listed("items"), *ix.listed("weapons")}
    for r, f, p in ix.scripts():
        if p.suffix.lower() != ".lua" or p in lists or locked(p) or not re.search(r"Item", read_text(p)):
            continue
        for n in lp.walk(tree) if (tree := ix.tree(p)) else ():
            if n.k not in ("Call", "Method") or not n.args:
                continue
            name = (n.name if n.k == "Method" else (lp.callee(n) or "").rsplit(".", 1)[-1])
            if name not in ITEM_CALLS:
                continue
            owner = lp.dotted(n.obj if n.k == "Method" else n.fn) or ("exports" if n.k == "Method" and n.obj.k == "Index" and lp.dotted(n.obj.obj) == "exports" else "?")
            if n.k == "Method" and not re.match(r"exports\b", owner) and not re.search(r"(?i)player|inventory", owner):
                continue  # menu:AddItem("Sell all")
            a, b = n.args[0], n.args[1] if len(n.args) > 1 else None
            wanted = b if b is not None and b.k == "Str" else a if a.k == "Str" and (b is None or b.k in ("Num", "Name", "Nil", "Bin", "Index", "Call")) else None
            if wanted is a and b is not None and re.match(r"exports\b", owner) and b.k != "Num":
                continue  # exports.ox_inventory:AddItem('stash_1', item, 1)
            if wanted is not None and wanted.value and wanted.value.lower() not in known:
                add("ITEM-UNKNOWN", "warning", f"{r.name}/{f}:{wanted.line}", f"no item is called {wanted.value!r}", "add it to the item list, or fix the name")


def streamed(ix: Index, add) -> None:
    """The findings of `fivemforge check` about files the client refuses or that are too large."""
    from . import lint

    from .lint import streams
    report = lint.Report(ix.resources, [])
    ctxs = {r.name: lint.Ctx(report, r) for r in ix.resources}
    files = {name: streams.folder(c.res, "legacy") for name, c in ctxs.items()}
    known = streams.read([ctxs[name].res.path / f for name, rows in files.items() for f in rows])
    for name, rows in files.items():
        streams.single(ctxs[name], rows, known)
    for f in report.findings:
        if f["rule"] in ("STREAM-FILE", "STREAM-SIZE"):
            add(f["rule"], f["level"], f"{f['resource']}/{f['file']}", f["message"], f.get("fix", ""))


def mirrors(ix: Index, add) -> None:
    groups = ix.profile.get("mirrors") or []
    if not isinstance(groups, list) or not all(isinstance(g, list) and all(isinstance(x, str) for x in g) for g in groups):
        raise ForgeError('"mirrors" in .fivemforge.json is no list of groups', '"mirrors": [["resources/a/shared.lua", "resources/b/shared.lua"]]')
    for group in groups:
        there = {rel: hashlib.sha256((ix.server / rel).read_bytes()).hexdigest() for rel in group if (ix.server / rel).is_file()}
        gone = [rel for rel in group if rel not in there]
        if gone:
            add("MIRROR-DRIFT", "warning", gone[0], f"a copy that should be here is missing: {', '.join(gone)}", "restore it, or take it out of \"mirrors\"")
        if len(set(there.values())) > 1:
            lead = next(iter(there))
            other = [rel for rel, h in there.items() if h != there[lead]]
            add("MIRROR-DRIFT", "warning", lead, f"copies differ from {lead}: {', '.join(other)}", "make the same change in every copy")


def scenarios(ix: Index, add) -> None:
    try:
        table = data.table("scenarios")
    except ForgeError:  # it belongs to the game data, which is not on this PC and could not be fetched
        ix.notes.append("scenario names were not checked: fivemforge setup gamedata")
        return
    known, seen = {str(r[0]).upper() for r in table.rows}, set()
    for r, f, p in ix.scripts():
        src = "" if locked(p) else read_text(p)
        if not SCENARIO.search(src) or not re.search(r"(?i)scenario", src):
            continue
        hits = []
        if p.suffix.lower() != ".lua":
            src = jslite.strip_comments(src)
            hits = [(m[1], jslite.line_of(src, m.start())) for m in SCENARIO_CALL.finditer(src)]
        elif tree := ix.tree(p):
            for n in lp.walk(tree):
                if n.k == "Call" and (lp.callee(n) or "").startswith("TaskStartScenario") and len(n.args) > 1 and text(n.args[1]):
                    hits.append((n.args[1].value, n.line))
                elif n.k == "Table":
                    hits += [(v.value, v.line) for k, v in fields(n).items() if k.lower() == "scenario" and text(v)]
        for name, line in hits:
            if SCENARIO.fullmatch(name) and name.upper() not in known and (r.name, name) not in seen:
                seen.add((r.name, name))
                add("SCENARIO-UNKNOWN", "warning", f"{r.name}/{f}:{line}", f"unknown scenario {name!r}", "fivemforge data scenarios lists the valid ones")


# ---- the command -----------------------------------------------------------------------------------------------------------


def _filter(rows: list[dict], query: str) -> list[dict]:
    words = query.lower().split()
    return [r for r in rows if all(w in json.dumps(r, ensure_ascii=False).lower() for w in words)] if words else rows


def _listing(name: str, rows: list[dict], limit: int | None, full: bool) -> dict:
    shown = rows if full else rows[:fitting(rows, limit, 30, 6000)]
    return {"ok": True, "total": len(rows), name: shown,
            **({"not_shown": f"{len(rows) - len(shown)} more: --full or --limit"} if len(rows) > len(shown) else {})}


def run_catalog(path, kind: str = "summary", query: str = "", *, check_all: bool = False, out=None, item_range: str | None = None,
                limit: int | None = None, full: bool = False, force: bool = False) -> dict:
    if out and (kind not in ("items", "peds") or check_all):
        raise ForgeError(f"there is no picture of {'the check' if check_all else kind}", "--out goes with items and peds; clothing: fivemforge clothing catalog")
    if item_range and not out:
        raise ForgeError("--range picks the items of a sheet", "add --out <picture.png>")
    if kind == "peds" and not check_all:
        return ped_catalog.scan_server_peds(path, query, out=out, item_range=item_range, limit=limit, full=full, force=force)
    if kind == "clothing" and not check_all:
        return cloth_cat.catalog_summary(path, pack=query or None, full=full)
    target = pictures.place(out, "items_sheet.png", force) if out else None
    ix = Index(path)
    if check_all:
        found = check(ix)
        count = Counter(f["level"] for f in found)
        shown = _listing("findings", found, limit, full)
        got = {**shown, "ok": not count["error"], "errors": count["error"], "warnings": count["warning"], "infos": count["info"]}
    elif kind == "maps":
        from .maps import refs
        return refs.atlas(ix.server, query, limit=limit, full=full)
    elif kind == "sounds":
        s = ix.sounds
        got = {"ok": True, **s, "missing_audio_refs": clip(_words(s["missing_audio_refs"], query), len(s["missing_audio_refs"]) if full else limit or 30)}
    elif kind in ("summary", "all"):
        got = _summary(ix)
    else:
        rows = _filter(ix.roles(kind) if kind in ("jobs", "gangs") else getattr(ix, kind), query)
        if target:
            low, high = pictures.part(item_range, len(rows))
            cells = [{"picture": r.get("image_path"), "label": r["name"]} for r in rows[low:high]]
            read = pictures.sheet(cells, target, f"Items ({low}-{high - 1} of {len(rows)})", 8, 112)
            got = {"ok": True, "sheet": str(target), "shown": high - low, "with_image": read, "total": len(rows)}
        else:
            if kind == "items" and not full:
                rows = [{k: v for k, v in r.items() if k != "image_path"} for r in rows]
            got = _listing(kind, rows, limit, full)
            if kind == "items":
                got["image_dirs"] = [str(x) for x in ix.item_images[1][:3]]
            if kind == "emotes" and ix.broken_animations:
                got["broken_animations"] = clip(ix.broken_animations, 20)
    if ix.notes:
        notes = list(dict.fromkeys(ix.notes))
        got["notes"] = notes if full else notes[:8] + ([f"{len(notes) - 8} more: --full"] if len(notes) > 8 else [])
    return got


def _words(rows: list[str], query: str) -> list[str]:
    return [r for r in rows if all(w in r.lower() for w in query.lower().split())]


def _summary(ix: Index) -> dict:
    peds = ped_catalog.used(ix.scope, tree=ix.tree)[0]
    return {
        "ok": True,
        "server": str(ix.server),
        "counts": {
            "resources": len(ix.resources),
            "items": len(ix.items),
            "items_with_image": sum(1 for i in ix.items if i["has_image"]),
            "vehicles": len(ix.vehicles),
            "vehicles_missing": sum(1 for v in ix.vehicles if v["source"] == "missing"),
            "weapons": len(ix.weapons),
            "jobs": len(ix.roles("jobs")),
            "gangs": len(ix.roles("gangs")),
            "peds_used": len(peds),
            "peds_unknown": sum(1 for p in peds if p["valid"] is False),
            "blips": len(ix.blips),
            "emotes": len(ix.emotes),
            "corrupt_ycds": len(ix.broken_animations),
            "awc_files": ix.sounds["awc_files"],
            "missing_audio_refs": len(ix.sounds["missing_audio_refs"]),
        },
        "next": f'fivemforge catalog "{ix.server}" --check',
    }

