"""Tattoos and hair fades: pictures -> texture dictionaries, overlay collection, shop entries; reading and checking of any tattoo resource.

A design is a square picture that the game projects on one zone of the body. uvPos is the middle of the
picture on the zone's strip, scale is half its size.
The places come from the game's own tattoos (knowledge/data/ped_tattoo_places.json).
"""

from __future__ import annotations

import json
import math
import re
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from difflib import get_close_matches
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from xml.sax.saxutils import escape

from .. import blend, pictures
from ..util import KNOWLEDGE, ForgeError, load_json, plain_comments, save_json, write_text
from . import images, look, pack, rsc, skeleton
from .check import declared
from .names import IMAGES
from .rules import RULES

RECORD = "tattoos.json"
ZONES = ("ZONE_TORSO", "ZONE_HEAD", "ZONE_LEFT_ARM", "ZONE_RIGHT_ARM", "ZONE_LEFT_LEG", "ZONE_RIGHT_LEG")
METRES = {
    "ZONE_TORSO": 0.80,
    "ZONE_HEAD": 0.46,
    "ZONE_LEFT_ARM": 0.90,
    "ZONE_RIGHT_ARM": 0.90,
    "ZONE_LEFT_LEG": 1.01,
    "ZONE_RIGHT_LEG": 1.01,
}  # height of the strip on the body
FIRST_ID = 50000  # shop ids of the game end at 13001
FADE_GREEN = 105  # the game's own hair fades are one flat green, the shape is in the alpha
KEYS = {"image", "name", "label", "place", "size", "up", "uv", "scale", "rotation", "ped", "price", "white", "fade"}


@lru_cache(None)
def places() -> dict:
    return load_json(KNOWLEDGE / "data" / "ped_tattoo_places.json")["places"]


def place(name: str) -> dict:
    key = re.sub(r"[\s_]+", "-", str(name).strip().lower())
    if key not in places():
        near = get_close_matches(key, places(), 3, 0.5)
        raise ForgeError(
            f"no place {name!r} on the body",
            f"did you mean {', '.join(near)}?" if near else "fivemforge tattoo places lists them",
            next="fivemforge tattoo places",
        )
    return places()[key]


@dataclass
class Design:
    image: Path
    name: str
    place: str
    label: str = ""
    size: float | None = None  # centimetres of the whole picture
    up: float = 0.0  # centimetres
    uv: list | None = None
    scale: list | None = None
    rotation: float = 0.0
    ped: str = "both"
    price: int = 500
    white: bool = False
    fade: bool = False
    id: int = 0
    canvas: int = field(default=0, repr=False)

    def on(self, sex: str) -> tuple[list, list]:
        """uvPos and scale on the male (m) or female (f) ped."""
        p = place(self.place)
        u, v, half = p[sex]
        zone = METRES[p["zone"]]
        if self.size:
            half = self.size / 200 / zone
        scale = self.scale or ([0.6, 0.5] if self.fade and not self.size else [half, half])
        u, v = self.uv or (u, v)
        return [round(u, 4), round(v + self.up / 100 / zone, 4)], [round(s, 4) for s in scale]

    @property
    def sexes(self) -> str:
        return {"male": "m", "female": "f"}.get(self.ped, "mf")


# ---- reading the wishes -------------------------------------------------------------------------------------------------------


def _word(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def scan(source: Path, default: str | None = None, **common) -> tuple[list[Design], dict]:
    """Designs of a folder (skull@left-forearm.png, left-forearm/skull.png or tattoos.json), or of one image."""
    source = Path(source)
    if source.is_dir() and (source / RECORD).is_file():
        source = source / RECORD
    options: dict = {}
    if source.is_file() and source.suffix.lower() == ".json":
        try:
            options = load_json(source)
            entries = options["tattoos"]
        except (ValueError, KeyError, TypeError) as e:
            raise ForgeError(
                f"{source.name} is not readable: {e}", '{"name": "ink", "tattoos": [{"image": "skull.png", "place": "left-forearm"}]}'
            ) from None
        if "collection" in options:
            raise ForgeError(f"{source.parent} is a finished tattoo resource", "build from the folder with the pictures")
        root = source.parent
    elif source.is_file():
        root, entries = source.parent, [{"image": source.name}]
    else:
        root = source
        entries = [{"image": str(f.relative_to(source))} for f in sorted(source.rglob("*"), key=pack.natural) if f.suffix.lower() in IMAGES]
    out, homeless = [], []
    for e in entries:
        extra = set(e) - KEYS
        if extra or "image" not in e:
            raise ForgeError(
                f"{e.get('image', 'an entry without image')}: unknown field {', '.join(sorted(extra)) or '(image is missing)'}",
                "fields: " + ", ".join(sorted(KEYS)),
            )
        image = root / e["image"]
        stem, _, at = image.stem.partition("@")
        folder = next((p for p in reversed(Path(e["image"]).parts[:-1]) if p.lower() in places()), "")
        row = {**common, **{k: v for k, v in e.items() if k != "image"}}
        row["place"] = row.get("place") or at or folder or default or ("hair" if row.get("fade") else "")
        if not row["place"]:
            homeless.append(e["image"])
            continue
        d = Design(image=image, **{**row, "name": _word(str(row.get("name") or stem))})
        place(d.place)
        d.fade = d.fade or d.place == "hair"
        d.label = d.label or d.name.replace("_", " ").title()
        if d.ped not in ("male", "female", "both"):
            raise ForgeError(f"{e['image']}: ped {d.ped!r}", "male, female or both")
        if not d.name:
            raise ForgeError(f"{e['image']} has no usable name", "use letters and digits")
        out.append(d)
    if homeless:
        raise ForgeError(
            f"where on the body? {', '.join(homeless[:5])}",
            "name the file skull@left-forearm.png, put it in a folder left-forearm/, or add --place left-forearm",
            next="fivemforge tattoo places",
        )
    if not out:
        raise ForgeError(f"no picture in {source}", "png with transparency is best; jpg and black on white work with --white")
    twice = sorted({d.name for d in out if sum(x.name == d.name for x in out) > 1})
    if twice:
        raise ForgeError(
            f"two designs named {', '.join(twice[:4])}", "names become part of what is stored with a character; give every design its own"
        )
    return out, options


# ---- pictures -----------------------------------------------------------------------------------------------------------------


def canvas(d: Design, most: int) -> tuple[images.Image, list[str]]:
    """The design on a transparent square, proportions kept, and what is odd about it."""
    raw = images.load(d.image)
    side = images._power(max(raw.width, raw.height), most)
    k = side / max(raw.width, raw.height)
    img = images.load(d.image, (max(1, round(raw.width * k)), max(1, round(raw.height * k)))) if k != 1 else raw
    d.canvas, notes = side, []
    if d.white:
        _ink(img)
    alpha = img.channel(3)
    if min(alpha) > 250:
        notes.append("no transparency: the whole square will be printed on the skin; for a drawing on white paper add --white")
    if max(alpha) < 30:
        raise ForgeError(f"{d.image.name} is empty (fully transparent)", "check the picture")
    if d.fade:
        shape = alpha if min(alpha) < 250 else bytes(255 - v for v in images.luminance(img))
        img.data[:] = bytes((0, FADE_GREEN, 0, 0)) * (img.width * img.height)
        img.data[3::4] = shape
    else:  # invisible pixels take the average colour, or their black and white would shine through at a distance
        middle = [round(images.mean(img.channel(i), alpha)) for i in range(3)]
        for i in range(3):
            img.data[i::4] = bytes(c if a else middle[i] for c, a in zip(img.channel(i), alpha))
    out = images.blank(side, side, (*img.data[:3], 0) if not d.fade else (0, FADE_GREEN, 0, 0))
    out.paste(img, (side - img.width) // 2, (side - img.height) // 2)
    return out, notes


def _ink(img: images.Image) -> None:
    """Paper becomes transparent, ink keeps its colour: alpha is the distance from white."""
    r, g, b, a = (img.channel(i) for i in range(4))
    low = bytes(map(min, r, g, b))
    img.data[3::4] = bytes((255 - v) * x // 255 if v < 250 else 0 for v, x in zip(low, a))
    for i, c in enumerate((r, g, b)):
        img.data[i::4] = bytes(max(0, min(255, 255 - (255 - v) * 255 // (255 - m))) if m < 250 else 255 for v, m in zip(c, low))


# ---- writing ------------------------------------------------------------------------------------------------------------------


def presets(d: Design, prefix: str) -> dict:
    return {s: f"{prefix}_{d.name}_{s.upper()}" for s in d.sexes}


def build(designs: list[Design], out: Path, name: str, edition: str = "legacy", most: int = 512) -> dict:
    old = _last(out)
    if old and old["pack"] != name:
        raise ForgeError(
            f"{out} was built as {old['pack']}",
            f"keep --name {old['pack']}: characters store their tattoos with it; for a second pack use another --out",
        )
    ids = {t["name"]: t["id"] for t in old.get("tattoos", ())}
    following = max([FIRST_ID - 1, *(i + 1 for i in ids.values())]) + 1
    for d in designs:
        d.id = ids.get(d.name) or following
        following = max(following, d.id + 2)  # one id for male, one for female
    gone = sorted(set(ids) - {d.name for d in designs})
    notes, collection = [], f"{name}_overlays"
    with pack.staged(out) as new, tempfile.TemporaryDirectory(prefix="forge-tattoo-") as td:
        jobs = []
        for d in designs:
            img, odd = canvas(d, most)
            notes += [f"{d.name}: {n}" for n in odd]
            png = img.save(Path(td) / f"{d.name}.png")
            jobs.append((png, new / "stream" / f"{name}_{d.name}.ytd", f"{name}_{d.name}", "BC3"))
        images.ytds(jobs)
        write_text(new / f"{collection}.xml", overlay_xml(designs, name))
        write_text(new / "shop_tattoo.meta", shop_xml(designs, name))
        write_text(new / "fxmanifest.lua", manifest(name, edition))
        write_text(new / "illenium_tattoos.txt", illenium(designs, name))
        rows = [
            {
                "id": d.id,
                "name": d.name,
                "label": d.label,
                "place": d.place,
                "zone": place(d.place)["zone"],
                "price": d.price,
                **({"fade": True} if d.fade else {}),
                "male": presets(d, name).get("m"),
                "female": presets(d, name).get("f"),
            }
            for d in designs
        ]
        save_json(new / RECORD, {"pack": name, "collection": collection, "tattoos": rows}, indent=1)
        if edition != "legacy":
            pack.enhance(new / "stream", new / "stream_enhanced")
    if gone:
        notes.append(f"no longer in the pack: {', '.join(gone[:6])}; characters who wear one lose it")
    return {"collection": collection, "rows": rows, "notes": notes, "textures": len(jobs)}


def _last(out: Path) -> dict:
    try:
        d = load_json(Path(out) / RECORD)
        return d if isinstance(d, dict) and "collection" in d else {}
    except (OSError, ValueError):
        return {}


def overlay_xml(designs: list[Design], name: str) -> str:
    items = []
    for d in designs:
        for s, preset in presets(d, name).items():
            uv, scale = d.on(s)
            items.append(f"""    <Item>
      <uvPos x="{uv[0]:.6f}" y="{uv[1]:.6f}" />
      <scale x="{scale[0]:.6f}" y="{scale[1]:.6f}" />
      <rotation value="{d.rotation:.6f}" />
      <nameHash>{preset}</nameHash>
      <txdHash>{name}_{d.name}</txdHash>
      <txtHash>{name}_{d.name}</txtHash>
      <zone>{place(d.place)["zone"]}</zone>
      <type>TYPE_TATTOO</type>
      <faction>FM</faction>
      <garment>All</garment>
      <gender>{"GENDER_MALE" if s == "m" else "GENDER_FEMALE"}</gender>
      <award />
      <awardLevel />{
                '''
      <usesTintColor value="true" />'''
                if d.fade
                else ""
            }
    </Item>""")
    body = "\n".join(items)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<PedDecorationCollection>
  <bRequiredForSync value="true" />
  <presets>
{body}
  </presets>
  <nameHash>{name}_overlays</nameHash>
</PedDecorationCollection>
"""


def shop_xml(designs: list[Design], name: str) -> str:
    items = []
    for d in designs:
        p = place(d.place)
        for n, (s, preset) in enumerate(presets(d, name).items()):
            items.append(f"""    <Item>
      <id value="{d.id + n}" />
      <cost value="{d.price}" />
      <textLabel>{escape(f"{name}_{d.name}".upper()[:15])}</textLabel>
      <collection>{name}_overlays</collection>
      <preset>{preset}</preset>
      <updateGroup>{p["group"]}</updateGroup>
      <eFaction>{"TATTOO_MP_FM" if s == "m" else "TATTOO_MP_FM_F"}</eFaction>
      <eFacing>{p["facing"]}</eFacing>
      <lockHash />
      <zone>{p["zone"].replace("ZONE_", "PDZ_")}</zone>
    </Item>""")
    body = "\n".join(items)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<TattooShopItemArray>
  <TattooShopItems>
{body}
  </TattooShopItems>
</TattooShopItemArray>
"""


def manifest(name: str, edition: str) -> str:
    return f"""fx_version 'cerulean'
game 'gta5'

description '{name}: tattoos'
version '1.0.0'

files {{
    '{name}_overlays.xml',
    'shop_tattoo.meta',
}}

data_file 'PED_OVERLAY_FILE' '{name}_overlays.xml'
data_file 'TATTOO_SHOP_DLC_FILE' 'shop_tattoo.meta'
"""


def illenium(designs: list[Design], name: str) -> str:
    """Rows for shared/tattoos.lua of illenium-appearance, by zone. One row serves both peds; a design for one ped has an empty name for the other."""
    zones: dict[str, list] = {}
    for d in designs:
        p, zone = presets(d, name), "ZONE_HAIR" if d.fade else place(d.place)["zone"]
        zones.setdefault(zone, []).append(
            f'        {{ name = {json.dumps(p.get("m") or p["f"])}, label = {json.dumps(d.label, ensure_ascii=False)}, hashMale = "{p.get("m", "")}",'
            f' hashFemale = "{p.get("f", "")}", zone = "{zone}", collection = "{name}_overlays" }},'
        )
    lines = ["-- For illenium-appearance: add these rows to the same zones of Config.Tattoos in its shared/tattoos.lua.", ""]
    for zone, rows in zones.items():
        lines += [f"    {zone} = {{", *rows, "    },"]
    return "\n".join(lines) + "\n"


# ---- reading any tattoo resource ----------------------------------------------------------------------------------------------


def _text(e: ET.Element, tag: str) -> str:
    return (e.findtext(tag) or "").strip()


def _pair(e: ET.Element, tag: str) -> list:
    x = e.find(tag)
    return [float(x.get("x", 0)), float(x.get("y", 0))] if x is not None else [0.0, 0.0]


def overlays(file: Path) -> dict:
    """{collection, presets: [...]} of an overlay file. Raises ValueError when it is not one."""
    try:
        root = ET.fromstring(plain_comments(Path(file).read_bytes().lstrip(b"\xef\xbb\xbf \r\n\t")))
        if root.tag != "PedDecorationCollection":
            raise ValueError(f"the root is <{root.tag}>, not <PedDecorationCollection>")
        rows = [
            {
                "name": _text(i, "nameHash"),
                "txd": _text(i, "txdHash"),
                "texture": _text(i, "txtHash"),
                "zone": _text(i, "zone"),
                "type": _text(i, "type"),
                "gender": _text(i, "gender"),
                "uv": _pair(i, "uvPos"),
                "scale": _pair(i, "scale"),
                "rotation": float((i.find("rotation").get("value", 0)) if i.find("rotation") is not None else 0),
                "fade": i.find("usesTintColor") is not None and i.find("usesTintColor").get("value") == "true",
            }
            for i in root.iterfind("presets/Item")
        ]
    except ET.ParseError as e:
        raise ValueError(f"not readable as XML: {e}") from None
    return {"collection": _text(root, "nameHash"), "presets": rows}


def shop(file: Path) -> list[dict]:
    try:
        root = ET.fromstring(plain_comments(Path(file).read_bytes().lstrip(b"\xef\xbb\xbf \r\n\t")))
    except ET.ParseError as e:
        raise ValueError(f"not readable as XML: {e}") from None
    return [
        {
            "id": int((i.find("id").get("value", "0")) if i.find("id") is not None else 0),
            "collection": _text(i, "collection"),
            "preset": _text(i, "preset"),
            "label": _text(i, "textLabel"),
            "group": _text(i, "updateGroup"),
            "zone": _text(i, "zone"),
        }
        for i in root.iterfind("TattooShopItems/Item")
    ]


def is_overlay(path: Path) -> bool:
    with open(path, "rb") as f:
        return b"<PedDecorationCollection" in f.read(4000)


def check(res, enhanced: bool = False, deep: bool = False) -> tuple[list[dict], list[str]]:
    """Findings of one resource and the names of its collections. deep opens the textures."""
    found, collections = [], []

    def report(rule: str, file: str, message: str, fix: str = "", level: str | None = None) -> None:
        found.append({"rule": rule, "level": level or RULES[rule][0], "file": file, "message": message, **({"fix": fix} if fix else {})})

    files = [f for f in res.files if f.lower().endswith(".xml") and is_overlay(res.path / f)]
    if not files:
        return found, collections
    registered = {k: {f.lower() for f in declared(res).get(k, ())} for k in ("PED_OVERLAY_FILE", "TATTOO_SHOP_DLC_FILE")}
    tops = ["stream_enhanced/"] if enhanced and any(f.startswith("stream_enhanced/") for f in res.files) else ["stream/"]
    streamed = {Path(f).stem.lower(): f for f in res.files if f.lower().endswith(".ytd") and f.startswith(tuple(tops))}
    used, known = set(), {}
    for f in files:
        try:
            col = overlays(res.path / f)
        except ValueError as e:
            report("TATTOO-FILE", f, str(e), "fivemforge tattoo build writes a valid one")
            continue
        if f.lower() not in registered["PED_OVERLAY_FILE"]:
            report("TATTOO-REGISTER", f, "the overlay file is not registered", f"files {{ '{f}' }} and data_file 'PED_OVERLAY_FILE' '{f}'")
        if not col["collection"]:
            report("TATTOO-FILE", f, "the collection has no name", f"<nameHash>{Path(f).stem}</nameHash> after </presets>")
        collections.append(col["collection"])
        names: dict[str, int] = {}
        for p in col["presets"]:
            n = p["name"].lower()
            names[n] = names.get(n, 0) + 1
            known[(col["collection"].lower(), n)] = p
            used.add(p["txd"].lower())
            if p["zone"] not in ZONES and p["zone"] != "ZONE_MEDALS":
                report("TATTOO-ZONE", f, f"{p['name']}: there is no zone {p['zone'] or '(empty)'}", "zones: " + ", ".join(ZONES))
            if not all(0 < abs(s) <= 1.5 for s in p["scale"]) or not all(-1 <= v <= 2 for v in p["uv"]):
                report(
                    "TATTOO-PLACE",
                    f,
                    f"{p['name']}: position {p['uv']} with scale {p['scale']} is not on the body",
                    "uvPos lies between 0 and 1, scale is half the size; fivemforge tattoo places",
                )
            if p["fade"] and p["zone"] != "ZONE_HEAD":
                report("TATTOO-ZONE", f, f"{p['name']}: usesTintColor colours hair fades and works on ZONE_HEAD")
            if p["txd"].lower() not in streamed:
                report(
                    "TATTOO-TEXTURE",
                    f,
                    f"{p['name']}: no {p['txd']}.ytd in {tops[0]}",
                    "add the file; it is only right when the design uses a texture of the game",
                )
        for n in (n for n, c in names.items() if c > 1):
            report("TATTOO-TWICE", f, f"{n} is defined {names[n]} times", "one name per preset; the first one found is used")
    for f in (f for f in res.files if f.lower() in registered["TATTOO_SHOP_DLC_FILE"]):
        try:
            rows = shop(res.path / f)
        except ValueError as e:
            report("TATTOO-FILE", f, str(e))
            continue
        mine = {c.lower() for c in collections}
        for r in rows:
            if r["collection"].lower() in mine and (r["collection"].lower(), r["preset"].lower()) not in known:
                report("TATTOO-SHOP", f, f"shop item {r['id']} sells {r['preset']}, which {r['collection']} does not have")
        ids = [r["id"] for r in rows]
        for i in sorted({i for i in ids if ids.count(i) > 1})[:5]:
            report("TATTOO-SHOP", f, f"shop id {i} is used twice")
    if deep:
        for n in sorted(used & set(streamed)):
            _texture(res.path / streamed[n], streamed[n], known, n, report)
    return found, collections


def _texture(path: Path, rel: str, known: dict, name: str, report) -> None:
    try:
        textures = rsc.textures(path)
    except (ForgeError, ValueError) as e:
        report("TATTOO-TEXTURE", rel, f"not readable: {e}")
        return
    wanted = {p["texture"].lower() for p in known.values() if p["txd"].lower() == name}
    have = {t.name.lower(): t for t in textures}
    for w in sorted(wanted - set(have)):
        report(
            "TATTOO-TEXTURE",
            rel,
            f"holds {', '.join(have) or 'nothing'}, the overlay file asks for {w}",
            "the name inside the .ytd must be the txtHash",
            "error",
        )
    for w in sorted(wanted & set(have)):
        t = have[w]
        if t.width != t.height:
            report(
                "TATTOO-IMAGE",
                rel,
                f"{t.width}x{t.height} is not square: the design is stretched",
                "put it on a square canvas: fivemforge tattoo build does",
            )
        if max(t.width, t.height) > 1024:
            report("TATTOO-IMAGE", rel, f"{t.width}x{t.height}", "512 is what the game uses; the body texture it is printed on shows no more")
        if t.width & (t.width - 1) or t.height & (t.height - 1):
            report("TATTOO-IMAGE", rel, f"{t.width}x{t.height}: sides must be powers of two", "", "error")


# ---- picture ------------------------------------------------------------------------------------------------------------------
# A plain body from the measured map: (v, height above the pelvis, half width, front, back) for torso and head, (v, z, radius) for limbs.

TORSO = [
    (0.15, 0.07, 0.150, 0.113, 0.109),
    (0.2, 0.11, 0.144, 0.111, 0.110),
    (0.3, 0.185, 0.147, 0.119, 0.123),
    (0.4, 0.272, 0.164, 0.116, 0.139),
    (0.5, 0.354, 0.160, 0.113, 0.151),
    (0.6, 0.425, 0.160, 0.090, 0.145),
    (0.7, 0.500, 0.150, 0.055, 0.118),
    (0.8, 0.550, 0.110, 0.020, 0.080),
]
HEAD = [
    (0.2, 0.545, 0.062, 0.030, 0.085),
    (0.35, 0.590, 0.060, 0.060, 0.080),
    (0.45, 0.620, 0.066, 0.095, 0.080),
    (0.55, 0.660, 0.070, 0.105, 0.085),
    (0.65, 0.700, 0.074, 0.105, 0.095),
    (0.75, 0.740, 0.074, 0.100, 0.098),
    (0.85, 0.780, 0.062, 0.080, 0.085),
    (0.95, 0.810, 0.035, 0.045, 0.045),
]
ARM = [
    (0.2, -0.06, 0.036),
    (0.3, -0.005, 0.030),
    (0.35, 0.02, 0.033),
    (0.45, 0.09, 0.040),
    (0.55, 0.16, 0.050),
    (0.65, 0.23, 0.050),
    (0.75, 0.31, 0.056),
    (0.85, 0.38, 0.062),
    (0.95, 0.47, 0.060),
]
LEG = [
    (0.1, -0.93, 0.045),
    (0.25, -0.79, 0.048),
    (0.35, -0.69, 0.062),
    (0.45, -0.58, 0.063),
    (0.55, -0.49, 0.068),
    (0.65, -0.39, 0.080),
    (0.75, -0.30, 0.088),
    (0.85, -0.20, 0.098),
    (0.95, -0.10, 0.108),
]


def _between(table: list, v: float) -> list:
    v = max(table[0][0], min(table[-1][0], v))
    a, b = next((a, b) for a, b in pairwise(table) if v <= b[0])
    t = (v - a[0]) / (b[0] - a[0])
    return [x + (y - x) * t for x, y in zip(a, b)]


def _skin(zone: str, angle: float, v: float, lift: float = 0.0) -> tuple[tuple, float]:
    """Point on the body and the radius there. angle: 0 front, 90 the ped's left, in degrees."""
    s, c = math.sin(math.radians(angle)), math.cos(math.radians(angle))
    if zone in ("ZONE_TORSO", "ZONE_HEAD"):
        _, z, wide, front, back = _between(TORSO if zone == "ZONE_TORSO" else HEAD, v)
        deep = front if c > 0 else back
        return (s * (wide + lift), -c * (deep + lift), z), (wide + (front + back) / 2) / 2
    left = 1 if "LEFT" in zone else -1
    _, z, r = _between(ARM if "ARM" in zone else LEG, v)
    line = skeleton.ARM if "ARM" in zone else skeleton.LEG
    x, y = skeleton._centre(line, z)[:2]
    a, b = line[0], line[-1]
    tilt = (b[0] - a[0]) / (b[2] - a[2])  # the ring lies across the limb, not flat
    out = s * (r + lift) * left  # towards the outside of the limb
    return ((x + out) * left, y - c * (r + lift), z - tilt * out), r


def angle(zone: str, u: float) -> float:
    if zone == "ZONE_TORSO":
        return (u - 0.735) * 360
    if zone == "ZONE_HEAD":
        return (u - 0.5) * 360
    return ((0.75 if "LEFT" in zone else 0.25) - u) * 360


def _body(zone: str) -> dict:
    table = {"ZONE_TORSO": TORSO, "ZONE_HEAD": HEAD}.get(zone, ARM if "ARM" in zone else LEG)
    points, triangles, around = [], [], 28
    rows = [table[0][0] + (table[-1][0] - table[0][0]) * i / 24 for i in range(25)]
    for v in rows:
        points += [_skin(zone, 360 * i / around, v)[0] for i in range(around)]
    for r in range(len(rows) - 1):
        for i in range(around):
            a, b = r * around + i, r * around + (i + 1) % around
            triangles += [a, b, a + around, b, b + around, a + around]
    return {"positions": points, "uvs": [(0, 0)] * len(points), "triangles": triangles, "texture": "", "alpha": False}


def _patch(zone: str, uv: list, scale: list, rotation: float, texture: str) -> dict:
    n, metres, turn = 16, METRES[zone], math.radians(rotation)
    s, c = math.sin(turn), math.cos(turn)
    middle, points, uvs, triangles = angle(zone, uv[0]), [], [], []
    for j in range(n + 1):
        for i in range(n + 1):
            x, y = (i / n * 2 - 1) * abs(scale[0]) * metres, (1 - j / n * 2) * abs(scale[1]) * metres
            x, y = x * c + y * s, y * c - x * s
            v = uv[1] + y / metres
            radius = _skin(zone, middle, v)[1]
            points.append(_skin(zone, middle + math.degrees(x / radius), v, 0.004)[0])
            uvs.append((i / n, j / n))
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            triangles += [a, a + n + 1, a + 1, a + 1, a + n + 1, a + n + 2]
    return {"positions": points, "uvs": uvs, "triangles": triangles, "texture": texture, "alpha": True}


def draw(rows: list[tuple], out: Path, height: int = 900, force: bool = False) -> str:
    """rows: (zone, uvPos, scale, rotation, image or .ytd). Four sides of a plain body with the designs on it."""
    out = pictures.claim(Path(out), force)
    with tempfile.TemporaryDirectory(prefix="forge-look-") as td:
        meshes = [_body(z) for z in ZONES]
        for i, (zone, uv, scale, rotation, picture) in enumerate(rows):
            img = images.load(picture, (512, 512))
            if zone == "ZONE_HEAD" and images.is_hair_mask(img) and max(img.channel(0)) < 8:  # a hair fade: shown in brown
                for c, value in enumerate((62, 44, 32)):
                    img.data[c::4] = bytes([value]) * (img.width * img.height)
            meshes.append(_patch(zone, uv, scale, rotation, str(img.save(Path(td) / f"{i}.png"))))
        ends = [d for d, (a, *_) in zip(look._dummy({}), look.LIMBS) if a.endswith(("_Hand", "_Foot"))]
        ends += [[(x, 0.02, 0.51), (x * 1.45, 0.045, 0.47), 0.05] for x in (0.12, -0.12)] + [[(-0.07, 0, 0.02), (0.07, 0, 0.02), 0.1]]
        used = {z for z, *_ in rows}
        low, high = (-1.02, 0.86) if any("LEG" in z for z in used) else (-0.2, 0.86) if used != {"ZONE_HEAD"} else (0.4, 0.86)
        step = 1.25 if used != {"ZONE_HEAD"} else 0.5
        figures = [
            {"label": label, "turn": turn, "meshes": meshes, "dummy": ends}
            for label, turn in (("front", 0), ("left", -90), ("back", 180), ("right", 90))
        ]
        scene = Path(td) / "scene.json"
        scene.write_text(json.dumps({"height": height, "low": low, "high": high, "step": step, "figures": figures}), encoding="utf-8")
        out.parent.mkdir(parents=True, exist_ok=True)
        blend.run("clothing_render.py", {"scene": str(scene), "out": str(out.resolve())}, need=False)
    if not out.is_file():
        raise ForgeError("Blender drew no picture", "fivemforge doctor")
    return pictures.sign(out)
