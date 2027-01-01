"""The rules that need the inside of a file: what loads but shows wrong, falls through, or crashes.

    check(root, paths, answers) -> [{level, file, message, fix}]

`answers` are the converter's inspect results for `paths`. Links between files (a ytyp naming a model, a model using a ytd) are
followed inside what was given; a name that is neither there nor in the game's prop list is reported, everything else counts as
something of the game.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from .. import budgets, rage, vanilla
from ..maps import models
from ..maps.drawable import SHADERS
from ..util import rel
from . import TEXTURED, is_twin, mib, order, quoted
from .show import size

NO_SHADER = {name: family for name, (family, _) in SHADERS.items() if name != family}  # presets, each belongs to a shader
RAW = {"RGBA", "X8R8G8B8", "A1R5G5B5"}
LEVELS = ("error", "warning", "info")
FINE = {"AWC audio", "PSO meta", "RBF meta", "GXT2 text"}  # formats of the game that are no RSC7 resource


def script_rt(name: str | None) -> bool:
    return (name or "").lower().startswith("script_rt")


def pow2(n: int) -> bool:
    return n > 0 and n & (n - 1) == 0


def faults(t: dict, in_model: bool) -> list[str]:
    """What is wrong with one texture, as far as its header tells."""
    w, h, big = t["width"], t["height"], t["width"] * t["height"]
    if t["format"] == "none":
        return ["no format"]
    if script_rt(t["name"]):
        return ["render target"] if t["format"][:2] == "BC" else []
    squeezed = t["format"][:2] == "BC"
    found = {
        "sides": (not pow2(w) or not pow2(h)) and (in_model or t["mips"] > 1) or squeezed and (w % 4 or h % 4),
        "no mips": in_model and t["mips"] == 1 and min(w, h) >= 64,
        "uncompressed": t["format"] in RAW and big >= 128 * 128,
        "huge": max(w, h) > 2048,
    }
    return [k for k, v in found.items() if v]


def some(names, n: int = 5) -> str:
    return ", ".join(names[:n]) + (f" and {len(names) - n} more" if len(names) > n else "")


class Checker:
    def __init__(self, root: Path, paths: list[Path], answers: list[dict]):
        self.root, self.rows = root, list(zip(paths, answers))
        self.found: list[dict] = []
        self.optimize = f"fivemforge asset optimize {quoted(root)}"
        self.stems = defaultdict(set)  # extension -> names in lower case
        for p in paths:
            self.stems[p.suffix.lower()].add(p.stem.lower())
        self.ytds = {
            p.stem.lower(): {t["name"].lower() for t in a["textures"] if t["name"]}
            for p, a in self.rows
            if p.suffix.lower() == ".ytd" and a.get("textures")
        }
        self.linked: dict[str, set] = defaultdict(set)  # model -> texture dictionaries its archetypes name
        self.solid: set[str] = set()  # models whose archetype names a physics dictionary
        self.second: list[Path] = []  # models with vertices in the second stream only
        self.inside = {
            e["archetype"].lower() for _, a in self.rows for x in a.get("archetypes") or [] for e in x["entities"] or []
        }  # placed in an MLO, whose .ybn is solid for them
        self.types = {}  # archetype name -> row, from every ytyp given
        for _, a in self.rows:
            for x in a.get("archetypes") or []:
                self.types[x["name"].lower()] = x
                if x["texture_dictionary"]:
                    self.linked[x["name"].lower()].add(x["texture_dictionary"].lower())

    def say(self, level: str, path: Path, message: str, fix: str) -> None:
        self.found.append({"level": level, "file": rel(path, self.root), "message": message, "fix": fix})

    def run(self) -> list[dict]:
        for path, a in self.rows:
            if not a.get("ok"):
                self.broken(path, a["error"])
            elif a.get("kind"):
                if a["kind"] not in FINE and path.suffix.lower() not in (".awc", ".rel"):
                    self.foreign(path, a["kind"])
            else:
                if a.get("stored_as") and path.suffix.lower() in TEXTURED | {".ybn", ".ycd"}:
                    self.say("error", path, "XML text under the name of a binary file: the game cannot load it", f"fivemforge asset bin {path.name}")
                self.listed(path)
                self.memory(path, a)
                if a.get("textures"):
                    self.textures(path, a)
                for m in a.get("models") or []:
                    self.model(path, a, m)
                if path.suffix.lower() == ".ybn" and a.get("collision"):
                    self.bounds(path, a["collision"])
                if a.get("archetypes"):
                    self.archetypes(path, a)
                if "mlo_instances" in a:
                    self.placement(path, a)
                for x in a.get("xml_problems") or []:
                    self.say(
                        "warning",
                        path,
                        f"the XML has a field the converter had to fill with 0: {x}",
                        "write the value as an attribute, as CodeWalker does",
                    )
        if any(x.get("rooms") for x in self.types.values()):
            total = sum(
                mib(a["virtual_bytes"] + a["physical_bytes"])
                for p, a in self.rows
                if p.suffix.lower() in TEXTURED and "virtual_bytes" in a and not is_twin(p)
            )
            over = budgets.judge("interior", "mib", total)
            if over:
                self.say(over[0], self.rows[0][0].parent, f"the models and textures here together: {over[1]}", self.optimize)
        self.weigh()
        self.replaced()
        if self.second:
            self.say(
                "info",
                self.second[0],
                f"{len(self.second)} model(s) keep vertices only in the second stream; many converters make them invisible on Enhanced: "
                f"{some([p.name for p in self.second])}",
                "convert them with `fivemforge asset convert`, which moves the vertices",
            )
        main = {(Path(f["file"]).name, f["message"]) for f in self.found if not is_twin(Path(f["file"]))}
        self.found = [f for f in self.found if not is_twin(Path(f["file"])) or (Path(f["file"]).name, f["message"]) not in main]
        self.found.sort(key=lambda f: LEVELS.index(f["level"]))
        return self.found

    # ---- one file ----------------------------------------------------------------------------------------------------

    def listed(self, path: Path) -> None:
        if wrong := order.unsorted(path):
            self.say("error", path, order.says(path, wrong), f"fivemforge asset repack {quoted(path)} --force")

    def broken(self, path: Path, error: str) -> None:
        if "encrypted retail audio" in error:
            self.say(
                "info",
                path,
                "sound copied from the game with its encryption: it could not be looked into",
                "fine when it plays; see fivemforge guide audio",
            )
        else:
            self.say("error", path, f"cannot be read: {error}", "export it again from its source; a download may be cut off")

    def foreign(self, path: Path, kind: str) -> None:
        fix = {"RSC8 (RDR2)": "it was made for Red Dead Redemption 2 and never loads in GTA V: get the GTA V version"}.get(kind)
        if kind == "unknown" and rage.header(path)["kind"] == rage.BARE:
            kind = "an unpacked resource, the header RSC7 is missing"
            fix = "fivemforge asset repack " + path.name if path.suffix.lower() in rage.SEGMENT_VERSIONS else "export it again, with its header"
        if "LFS" in kind:
            fix = "run `git lfs pull` in the repository it came from"
        elif "escrow" in kind:
            return self.say("info", path, "protected by Asset Escrow: nothing inside can be checked, converted or changed", "fivemforge guide escrow")
        self.say("error", path, f"is {kind}, not a game resource", fix or "export it as the type its name says")

    def memory(self, path: Path, a: dict) -> None:
        for part in ("physical", "virtual"):
            n = mib(a.get(part + "_bytes"))
            if n > budgets.SERVER[0]:
                what = "textures" if part == "physical" else "geometry"
                self.say(
                    "warning",
                    path,
                    f"takes {n:g} MiB of {part} memory ({what}); the server warns above {budgets.SERVER[0]} and calls anything above "
                    f"{budgets.SERVER[2]} a cause of missing models",
                    self.optimize if part == "physical" else "split the model or lower its triangle count",
                )

    def textures(self, path: Path, a: dict) -> None:
        """One finding per fault and file: a dictionary of icons can have forty textures with the same one."""
        rows = defaultdict(list)
        one = f"fivemforge texture set {path.name} <image with the same name>"
        for t in a["textures"]:
            for fault in faults(t, a["type"] != "ytd"):
                rows[fault].append(f"{t['name']} ({t['width']}x{t['height']} {t['format']})")
        texts = {
            "no format": ("error", "no format the game knows, usually from an sRGB DDS: shows black", one),
            "render target": ("error", "a render target must stay uncompressed, or the client refuses it", one + " --format RGBA"),
            "sides": (
                "warning",
                "sides that do not fit: compressed ones must be a multiple of 4, those with mips a power of two (Enhanced refuses them otherwise)",
                self.optimize,
            ),
            "no mips": ("warning", "in a model without mips: shimmers at a distance", self.optimize),
            "uncompressed": ("warning", "uncompressed: four to eight times the memory it needs", self.optimize),
            "huge": ("warning", "larger than anything the game ships", self.optimize + " --max 2048"),
        }
        for fault, names in rows.items():
            level, text, fix = texts[fault]
            self.say(level, path, f"{len(names)} texture{'s' if len(names) != 1 else ''}, {text}: {some(names)}", fix)

    def model(self, path: Path, a: dict, m: dict) -> None:
        name = (m["name"] or path.stem).lower().removesuffix(".#dr")
        broken = m["broken"]
        if not m["lods"]:
            if len(a["models"]) == 1:
                self.say("error", path, "holds no geometry at all", "export it again; look at the source for hidden or unassigned meshes")
            return
        if "high" not in m["lods"]:
            self.say("warning", path, f"{name} has no high detail level", "in Sollumz put the visible mesh on Very High or High")
        if broken["nan_vertices"] or broken["triangles_out_of_range"]:
            self.say(
                "error",
                path,
                f"{name} has {broken['nan_vertices']} vertices without a position and "
                f"{broken['triangles_out_of_range']} triangles that point past the vertex list",
                "clean the mesh (merge by distance, recalculate normals) and export again",
            )
        first = m["lods"].get("high") or next(iter(m["lods"].values()))
        many = budgets.judge(self.kind(path, name) or "prop", "triangles", first["triangles"]) if a["type"] in ("ydr", "ydd") else None
        if many and len(m["lods"]) == 1:
            self.say(
                many[0],
                path,
                f"{name} has one level of detail and draws all of it at every distance: {many[1]}",
                "add a Medium and a Low level with a half and a tenth of the triangles",
            )
        if m["second_stream_only"]:
            self.second.append(path)
        triangles = sum(x["triangles"] for x in m["lods"].values())
        if (
            triangles >= 12
            and m["triangles_against_normals"] > triangles * 0.2
            and not any("tree" in x["shader"] or "grass" in x["shader"] for x in m["materials"])
        ):
            self.say(
                "warning",
                path,
                f"{name}: {m['triangles_against_normals']} of {triangles} triangles face away from their normals: "
                "holes from outside, seen from inside",
                "recalculate the normals (Shift+N in Blender) and export again",
            )
        lost = sorted({x["shader"].lower() for x in m["materials"]} & NO_SHADER.keys())
        if lost:
            self.say(
                "error",
                path,
                f"{name} names a shader the game does not have: {', '.join(lost)} (a preset of {', '.join(sorted({NO_SHADER[x] for x in lost}))})",
                "FiveM-Forge before 0.5.1 wrote this into see-through materials: build the model again with this version",
            )
        if any("Colour0" not in x for x in m["vertex_layouts"]):
            self.say(
                "warning",
                path,
                f"{name} has parts without vertex colours; every model of the game has them and its light depends on them",
                "in Sollumz: Add Missing Color Attributes, then export again",
            )
        if m["collision"]:
            self.bounds(path, m["collision"], name)
        if a["type"] == "ydr":
            self.links(path, name, m)

    def links(self, path: Path, name: str, m: dict) -> None:
        wanted = {t for x in m["materials"] for t in x["external"] if not script_rt(t)}
        for txd in self.linked.get(name, ()):
            if txd in self.ytds:
                missing = sorted(t for t in wanted if t.lower() not in self.ytds[txd])
                if missing and len(missing) == len(wanted):
                    self.say(
                        "warning",
                        path,
                        f"none of its textures ({some(missing)}) is in {txd}.ytd, the dictionary its ytyp names",
                        "fix the names in the material or the dictionary",
                    )
                elif missing:
                    self.say(
                        "warning",
                        path,
                        f"textures {some(missing)} are neither embedded nor in {txd}.ytd",
                        f"fivemforge texture set {txd}.ytd <images>",
                    )
            elif wanted and vanilla.ready():
                lost = sorted(t for t in wanted if not vanilla.dictionaries_with(t))
                if lost and vanilla.has("ytd", txd):
                    self.say(
                        "warning",
                        path,
                        f"textures {some(lost)} are neither embedded nor in a dictionary of the game; its ytyp names {txd}.ytd",
                        "embed them, or fix the names in the material",
                    )
                elif lost:
                    self.say(
                        "warning",
                        path,
                        f"textures {some(lost)} should come from {txd}.ytd, which is neither here nor in the game",
                        f"add {txd}.ytd, or make sure another resource streams it",
                    )
        x = self.types.get(name)
        if not x:
            return
        solid = m["collision"] or x["physics_dictionary"]
        if not solid and name not in self.inside and max(size(m["box"])) > 0.5:
            self.say(
                "info",
                path,
                f"{name} has no collision: players walk through it",
                "embed a bound, or name a .ybn as physicsDictionary; leave it for decals and foliage",
            )
        outside = max([a - b for a, b in zip(x["box"][0], m["vertex_box"][0])] + [b - a for a, b in zip(x["box"][1], m["vertex_box"][1])])
        if m["vertex_box"] and outside > 0.25 and max(size(x["box"])) > 0:
            self.say(
                "warning",
                path,
                f"reaches {outside:.2f} m outside the box its ytyp gives: it disappears while still on screen",
                "recalculate the archetype extents in Sollumz",
            )

    def bounds(self, path: Path, c: dict, name: str = "") -> None:
        of = f"collision of {name}" if name else "collision"
        if c["parts_without_flags"] and c["type"] == "Composite":
            self.say(
                "warning",
                path,
                f"{of}: {c['parts_without_flags']} of {c['parts']} parts have no type flags and stop nothing",
                "set the flags, e.g. the General Collision preset of Sollumz",
            )
        if c["broken"]["zero_area_triangles"]:
            self.say(
                "info", path, f"{of}: {c['broken']['zero_area_triangles']} triangles have no area", "merge vertices by distance in the collision mesh"
            )

    def kind(self, path: Path, name: str) -> str:
        """Which row of the budgets a file belongs to; "" when the files here do not tell."""
        ext = path.suffix.lower()
        if "^" in path.name:
            return {".ydd": "clothing", ".ytd": "clothing_textures"}.get(ext, "")
        if ext == ".ytd":
            users = [n for n, dictionaries in self.linked.items() if name in dictionaries]
            return "" if not users else "interior_textures" if any(n in self.inside for n in users) else "prop_textures"
        return "interior_model" if name in self.inside else "prop" if ext == ".ydr" or ext == ".yft" and name in self.types else ""

    def weigh(self) -> None:
        """Memory of every file against the game's own ones of its kind: one finding per kind and level, the largest file first."""
        heavy = defaultdict(list)
        for path, a in self.rows:
            size = mib((a.get("virtual_bytes") or 0) + (a.get("physical_bytes") or 0))
            kind = "" if is_twin(path) else self.kind(path, path.stem.lower())
            slot = path.stem.partition("^")[2].lower().split("_")
            over = budgets.judge(kind, "mib", size, "_".join(slot[: 2 if slot[0] == "p" else 1])) if kind and size <= budgets.SERVER[0] else None
            if over:
                heavy[over[0], kind].append((size, path, over[1]))
        for (level, _), files in heavy.items():
            files.sort(key=lambda f: -f[0])
            more = f". Above it too: {some([f'{p.name} {budgets.number(n)}' for n, p, _ in files[1:]])}" if len(files) > 1 else ""
            self.say(level, files[0][1], files[0][2] + more, self.optimize)

    def replaced(self) -> None:
        """With the game indexed: files of ours that every player gets instead of the game's."""
        rows = [
            p for p, _ in self.rows if not is_twin(p) and p.suffix.lower() in TEXTURED | {".ybn", ".ycd"} and vanilla.has(p.suffix.lower()[1:], p.stem)
        ]
        if rows:
            self.say(
                "info",
                rows[0],
                f"replaces a file of the game for every player: {some([p.name for p in rows])}",
                "right for a retexture or a rework; else give it a name of its own, inside the ytyp and metas too",
            )

    # ---- links between files ---------------------------------------------------------------------------------------------

    def archetypes(self, path: Path, a: dict) -> None:
        lost = []  # (archetype, the model it needs)
        for x in a["archetypes"]:
            name = x["name"].lower()
            files = {"drawable": (".ydr",), "drawabledictionary": (".ydd",), "fragment": (".yft",)}.get(x["asset_type"].replace("_", ""), ())
            wanted = x["drawable_dictionary"].lower() if ".ydd" in files else name
            if files and not any(wanted in self.stems[e] for e in files) and wanted and not models.known(wanted):
                lost.append((x["name"], f"a model with the name hash 0x{wanted[5:].upper()}" if wanted.startswith("hash_") else wanted + files[0]))
            if x["lod_distance"] <= 0 and x["kind"] != "mlo":
                self.say(
                    "warning",
                    path,
                    f"archetype {x['name']} has lodDist {x['lod_distance']:g}: it is never drawn",
                    "set lodDist, e.g. 60 for a chair, 200 for a building",
                )
            if x["rooms"] is not None:
                self.interior(path, x)
        fix = "add the file, or remove the archetype"
        if len(lost) > 3:  # a pack can name a hundred: one line, not one each
            files = some(list(dict.fromkeys(what for _, what in lost)), 3)
            names = some([n for n, _ in lost])
            self.say("error", path, f"{len(lost)} archetypes need models that are neither here nor in the game: {names}. Missing: {files}", fix)
        else:
            for name, what in lost:
                self.say("error", path, f"archetype {name} needs {what}, which is neither here nor in the game", fix)

    def interior(self, path: Path, x: dict) -> None:
        rooms = len(x["rooms"])
        if not rooms or x["rooms"][0]["name"].lower() != "limbo":
            self.say("warning", path, f"MLO {x['name']}: room 0 must be the outside and is called limbo", "add an empty room limbo as the first one")
        for i, p in enumerate(x["portals"]):
            if max(p["from"], p["to"]) >= rooms:
                self.say(
                    "error",
                    path,
                    f"MLO {x['name']}: portal {i} leads to room {max(p['from'], p['to'])}, there are {rooms}",
                    "correct roomFrom and roomTo",
                )
        placed = sum(r["entities"] for r in x["rooms"]) + sum(p["entities"] for p in x["portals"])
        if placed < len(x["entities"]):
            self.say(
                "warning",
                path,
                f"MLO {x['name']}: {len(x['entities']) - placed} of {len(x['entities'])} entities belong to no room or portal and are never drawn",
                "attach them to a room",
            )
        if rooms > 1 and not x["portals"]:
            self.say("error", path, f"MLO {x['name']} has no portal: nobody can see into it or out of it", "add a portal for every opening")
        physics = x["physics_dictionary"].lower() or x["name"].lower()
        if self.stems[".ybn"] and physics not in self.stems[".ybn"]:
            self.say(
                "warning",
                path,
                f"MLO {x['name']} expects its collision in {physics}.ybn, which is not here",
                "name the .ybn like the MLO, or set physicsDictionary",
            )

    def placement(self, path: Path, a: dict) -> None:
        if a["mlo_instances"] and not a["content_flags"] & 8:
            self.say(
                "warning",
                path,
                f"places an interior but contentFlags {a['content_flags']} lacks the interior bit",
                "add 8 to contentFlags (FiveM repairs it while loading and says so in F8)",
            )
        low, high = a["entities_box"]
        outside = [e["archetype"] for e in a["entities"] if any(not lo - 0.5 <= v <= hi + 0.5 for v, lo, hi in zip(e["position"], low, high))]
        if outside:
            self.say(
                "warning",
                path,
                f"{len(outside)} entities lie outside entitiesExtents ({', '.join(outside[:3])}): they vanish depending on where the player stands",
                "recalculate the extents",
            )
        far = [i for i in range(3) if a["streaming_box"][0][i] > low[i] + 0.5 or a["streaming_box"][1][i] < high[i] - 0.5]
        if far and a["entities"]:
            self.say("warning", path, "streamingExtents do not enclose entitiesExtents: parts load too late or never", "recalculate the extents")
        unknown = sorted(u for u in {e["archetype"] for e in a["entities"]} if u.lower() not in self.types and not models.known(u))
        if unknown:
            self.say(
                "warning",
                path,
                f"places {some(unknown)}: in no ytyp here and not a model of the game",
                "add the ytyp and model, or make sure another resource brings them",
            )


def check(root: Path, paths: list[Path], answers: list[dict]) -> list[dict]:
    return Checker(root, paths, answers).run()
