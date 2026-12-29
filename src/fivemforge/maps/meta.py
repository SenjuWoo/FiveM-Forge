"""ymap and ytyp as plain dicts. One SCHEMA drives the XML writer, the XML reader and the reader for the game's binary files.

    m = meta.load("x.ymap")                 # binary, CodeWalker XML, or XML text inside a .ymap file
    m["entities"][0]["archetypeName"]       # names where the text is known, else hash_1234ABCD; compare with name_hash()
    meta.to_xml(m)                          # CodeWalker XML for rage.to_bin

Struct items carry their type in "_type". Everything the reader did not understand is listed in m["_problems"]: CodeWalker
drops an unknown field or enum name without a word, so those are defects of the file. Binary files are read here, without the
converter, because `check` has to look at every map of a server in a second or two.
"""
from __future__ import annotations

import math
import re
import struct
import xml.etree.ElementTree as ET
import zlib
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from ..util import ForgeError, joaat, read_text

ENUMS = {
    "asset": ["ASSET_TYPE_UNINITIALIZED", "ASSET_TYPE_FRAGMENT", "ASSET_TYPE_DRAWABLE", "ASSET_TYPE_DRAWABLEDICTIONARY", "ASSET_TYPE_ASSETLESS"],
    "lod": ["LODTYPES_DEPTH_HD", "LODTYPES_DEPTH_LOD", "LODTYPES_DEPTH_SLOD1", "LODTYPES_DEPTH_SLOD2", "LODTYPES_DEPTH_SLOD3",
            "LODTYPES_DEPTH_ORPHANHD", "LODTYPES_DEPTH_SLOD4"],
    "priority": ["PRI_REQUIRED", "PRI_OPTIONAL_HIGH", "PRI_OPTIONAL_MEDIUM", "PRI_OPTIONAL_LOW"],
}

V0 = (0.0, 0.0, 0.0)
_ENTITY = [
    ("archetypeName", "hash", ""), ("flags", "int", 0), ("guid", "int", 0), ("position", "vec3", V0), ("rotation", "vec4", (0.0, 0.0, 0.0, 1.0)),
    ("scaleXY", "float", 1.0), ("scaleZ", "float", 1.0), ("parentIndex", "int", -1), ("lodDist", "float", -1.0), ("childLodDist", "float", 0.0),
    ("lodLevel", "enum:lod", "LODTYPES_DEPTH_ORPHANHD"), ("numChildren", "int", 0), ("priorityLevel", "enum:priority", "PRI_REQUIRED"),
    ("extensions", "list", None), ("ambientOcclusionMultiplier", "int", 255), ("artificialAmbientOcclusion", "int", 255), ("tintValue", "int", 0),
]
_ARCHETYPE = [
    ("lodDist", "float", 100.0), ("flags", "int", 0), ("specialAttribute", "int", 0), ("bbMin", "vec3", V0), ("bbMax", "vec3", V0),
    ("bsCentre", "vec3", V0),
    ("bsRadius", "float", 0.0), ("hdTextureDist", "float", 5.0), ("name", "hash", ""), ("textureDictionary", "hash", ""),
    ("clipDictionary", "hash", ""),
    ("drawableDictionary", "hash", ""), ("physicsDictionary", "hash", ""), ("assetType", "enum:asset", "ASSET_TYPE_DRAWABLE"),
    ("assetName", "hash", ""),
    ("extensions", "list", None),
]
# (field, kind, default) in the order CodeWalker writes them.
SCHEMA = {
    "CMapData": [
        ("name", "hash", ""), ("parent", "hash", ""), ("flags", "int", 0), ("contentFlags", "int", 0), ("streamingExtentsMin", "vec3", V0),
        ("streamingExtentsMax", "vec3", V0), ("entitiesExtentsMin", "vec3", V0), ("entitiesExtentsMax", "vec3", V0), ("entities", "list", None),
        ("containerLods", "list", None), ("boxOccluders", "list", None), ("occludeModels", "list", None), ("physicsDictionaries", "hashes", None),
        ("instancedData", "raw", None), ("timeCycleModifiers", "list", None), ("carGenerators", "list", None), ("LODLightsSOA", "raw", None),
        ("DistantLODLightsSOA", "raw", None), ("block", "raw", None)],
    "CEntityDef": _ENTITY,
    "CMloInstanceDef": _ENTITY + [("groupId", "int", 0), ("floorId", "int", 0), ("defaultEntitySets", "hashes", None), ("numExitPortals", "int", 0),
                                  ("MLOInstflags", "int", 0)],
    "CMapTypes": [("extensions", "list", None), ("archetypes", "list", None), ("name", "hash", ""), ("dependencies", "hashes", None),
                  ("compositeEntityTypes", "list", None)],
    "CBaseArchetypeDef": _ARCHETYPE,
    "CTimeArchetypeDef": _ARCHETYPE + [("timeFlags", "int", 0)],
    "CMloArchetypeDef": _ARCHETYPE + [("mloFlags", "int", 0), ("entities", "list", None), ("rooms", "list", None), ("portals", "list", None),
                                      ("entitySets", "list", None), ("timeCycleModifiers", "list", None)],
    "CMloRoomDef": [("name", "str", ""), ("bbMin", "vec3", V0), ("bbMax", "vec3", V0), ("blend", "float", 1.0), ("timecycleName", "hash", ""),
                    ("secondaryTimecycleName", "hash", ""), ("flags", "int", 0), ("portalCount", "int", 0), ("floorId", "int", 0),
                    ("exteriorVisibiltyDepth", "int", -1), ("attachedObjects", "ints", None)],
    "CMloPortalDef": [("roomFrom", "int", 0), ("roomTo", "int", 0), ("flags", "int", 0), ("mirrorPriority", "int", 0), ("opacity", "int", 0),
                      ("audioOcclusion", "int", 0), ("corners", "corners", None), ("attachedObjects", "ints", None)],
    "CMloEntitySet": [("name", "hash", ""), ("locations", "ints", None), ("entities", "list", None)],
    "CMloTimeCycleModifier": [("name", "hash", ""), ("sphere", "vec4", (0.0, 0.0, 0.0, 0.0)), ("percentage", "float", 100.0), ("range", "float", 0.0),
                              ("startHour", "int", 0), ("endHour", "int", 0)],
    "CTimeCycleModifier": [("name", "hash", ""), ("minExtents", "vec3", V0), ("maxExtents", "vec3", V0), ("percentage", "float", 100.0),
                           ("range", "float", 0.0), ("startHour", "int", 0), ("endHour", "int", 0)],
    "CCarGen": [("position", "vec3", V0), ("orientX", "float", 0.0), ("orientY", "float", 0.0), ("perpendicularLength", "float", 2.6),
                ("carModel", "hash", ""),
                ("flags", "int", 0), ("bodyColorRemap1", "int", -1), ("bodyColorRemap2", "int", -1), ("bodyColorRemap3", "int", -1),
                ("bodyColorRemap4", "int", -1), ("popGroup", "hash", ""), ("livery", "int", -1)],
    "BoxOccluder": [(n, "int", 0) for n in ("iCenterX", "iCenterY", "iCenterZ", "iCosZ", "iLength", "iWidth", "iHeight", "iSinZ")],
}
# What the items of a list are when the XML does not say: only entities, archetypes and extensions are polymorphic.
ITEMS = {("CMapData", "timeCycleModifiers"): "CTimeCycleModifier", ("CMapData", "carGenerators"): "CCarGen",
         ("CMapData", "boxOccluders"): "BoxOccluder",
         ("CMloArchetypeDef", "rooms"): "CMloRoomDef", ("CMloArchetypeDef", "portals"): "CMloPortalDef",
         ("CMloArchetypeDef", "entitySets"): "CMloEntitySet", ("CMloArchetypeDef", "timeCycleModifiers"): "CMloTimeCycleModifier"}
POLYMORPHIC = {"entities": ("CEntityDef", "CMloInstanceDef"), "archetypes": ("CBaseArchetypeDef", "CTimeArchetypeDef", "CMloArchetypeDef")}
# Left out, these lose their structure description in the binary, which CodeWalker's own files always carry.
RAW = {
    "instancedData": '<instancedData><ImapLink/><PropInstanceList itemType="rage__fwPropInstanceListDef"/>'
                     '<GrassInstanceList itemType="rage__fwGrassInstanceListDef"/></instancedData>',
    "LODLightsSOA": '<LODLightsSOA><direction itemType="FloatXYZ"/><falloff/><falloffExponent/><timeAndStateFlags/><hash/><coneInnerAngle/>'
                    "<coneOuterAngleOrCapExt/><coronaIntensity/></LODLightsSOA>",
    "DistantLODLightsSOA": '<DistantLODLightsSOA><position itemType="FloatXYZ"/><RGBI/><numStreetLights value="0"/><category value="0"/>'
                           "</DistantLODLightsSOA>",
    "block": '<block><version value="0"/><flags value="0"/><name></name><exportedBy></exportedBy><owner></owner><time></time></block>',
}
_FIELDS = {t: {n: (k, d) for n, k, d in rows} for t, rows in SCHEMA.items()}
EXTRA_NAMES = """rage__fwInstancedMapData rage__fwContainerLodDef rage__fwPropInstanceListDef rage__fwGrassInstanceListDef CLODLight CDistantLODLight
CBlockDesc OccludeModel CCompositeEntityType CExtensionDefLightEffect CExtensionDefDoor CExtensionDefSpawnPointOverride CExtensionDefParticleEffect
CExtensionDefAudioCollisionSettings CExtensionDefAudioEmitter CExtensionDefExplosionEffect CExtensionDefLadder CExtensionDefLightShaft
CExtensionDefSpawnPoint CExtensionDefBuoyancy CExtensionDefWindDisturbance CExtensionDefExpression CExtensionDefProcObject CLightAttrDef FloatXYZ
name offsetPosition offsetRotation instances enableLimitAngle startsLocked canBreak limitAngle doorTargetRatio audioHash fxName fxType boneTag scale
probability flags color settings effectHash bottom top normal materialType template canGetOffAtTop canGetOffAtBottom version exportedBy owner time
numStreetLights category direction falloff falloffExponent timeAndStateFlags hash coneInnerAngle coneOuterAngleOrCapExt coronaIntensity position RGBI
ImapLink PropInstanceList GrassInstanceList spawnType pedType group interior requiredImap timeTillPedLeaves radius start end
posn colour flashiness intensity lightType groupId timeFlags cullingPlane shadowBlur volIntensity volSizeScale volOuterColour lightHash
volOuterIntensity coronaSize volOuterExponent lightFadeDistance shadowFadeDistance specularFadeDistance volumetricFadeDistance shadowNearClip
coronaZBias tangent coneOuterAngle extents projectedTextureKey bmin bmax dataSize verts numVertsInBytes numTris""".split()


def new(kind: str, **values) -> dict:
    """A struct with every default filled in; an unknown field name is a programming error."""
    out = {"_type": kind}
    for name, how, default in SCHEMA[kind]:
        out[name] = [] if default is None and how != "raw" else default
    for k, v in values.items():
        if k not in out:
            raise KeyError(f"{kind}.{k}")
        out[k] = v
    return out


def name_hash(name: str) -> int:
    """joaat of a name, or the number inside hash_1234ABCD and 0x1234ABCD."""
    m = re.fullmatch(r"(?:hash_|0x)([0-9a-fA-F]{1,8})", name or "")
    return int(m[1], 16) if m else joaat(name) if name else 0


def is_hash(name: str) -> bool:
    return bool(re.fullmatch(r"hash_[0-9A-Fa-f]{8}", name or ""))


# ---- writing -------------------------------------------------------------------------------------------------------

def num(v) -> str:
    """Shortest text that reads back as the same 32-bit float."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if not math.isfinite(v):
        raise ForgeError(f"{v} is not a usable number", "a position, size or rotation in the input is broken")
    for digits in (6, 7, 8, 9):
        s = f"{v:.{digits}g}"
        if struct.pack("<f", float(s)) == struct.pack("<f", v):
            break
    return s if "e" not in s else f"{float(s):.10f}".rstrip("0").rstrip(".")


def _tag(name: str, how: str, v, pad: str) -> str:
    if how in ("int", "float"):
        return f'{pad}<{name} value="{num(v)}"/>\n'
    if how in ("vec3", "vec4"):
        return f"{pad}<{name} " + " ".join(f'{a}="{num(float(c))}"' for a, c in zip("xyzw", v)) + "/>\n"
    if how in ("hash", "str") or how.startswith("enum:"):
        return f"{pad}<{name}>{escape(str(v))}</{name}>\n" if v else f"{pad}<{name}/>\n"
    if how == "ints":
        return f"{pad}<{name}>{' '.join(map(str, v))}</{name}>\n" if v else f"{pad}<{name}/>\n"
    if how == "corners":
        rows = "".join(f"{pad} <Item>{', '.join(num(float(c)) for c in p[:3])}, 0</Item>\n" for p in v)
        return f"{pad}<{name}>\n{rows}{pad}</{name}>\n"
    if how == "hashes":
        rows = "".join(f"{pad} <Item>{escape(str(x))}</Item>\n" for x in v)
        return f"{pad}<{name}>\n{rows}{pad}</{name}>\n" if v else f"{pad}<{name}/>\n"
    if how == "raw":
        if v == OPAQUE:
            raise ForgeError(f"{name} cannot be rewritten from the binary", "convert the file with `fivemforge asset` first and edit the XML")
        return pad + (v if v is not None else RAW[name]).strip() + "\n"
    if not v:
        return f"{pad}<{name}/>\n"
    return f"{pad}<{name}>\n" + "".join(_item(x, pad + " ") for x in v) + f"{pad}</{name}>\n"


def _guess(v) -> str:
    """How to write a field of a struct without a schema (extensions)."""
    if isinstance(v, (int, float)):
        return "float" if isinstance(v, float) else "int"
    if isinstance(v, tuple):
        return "vec4" if len(v) == 4 else "vec3"
    if isinstance(v, list):
        return "list" if not v or isinstance(v[0], dict) else "ints"
    return "str"


def _body(s: dict, pad: str) -> str:
    rows = SCHEMA.get(s.get("_type", ""))
    if rows:
        return "".join(_tag(n, how, s[n], pad) for n, how, _ in rows)
    return "".join(f'{pad}<color value="0x{v & 0xFFFFFFFF:08X}"/>\n' if n == "color" and isinstance(v, int) else _tag(n, _guess(v), v, pad)
                   for n, v in s.items() if not n.startswith("_"))


def _item(s: dict, pad: str) -> str:
    kind = s.get("_type", "")
    poly = any(kind in v for v in POLYMORPHIC.values()) or kind.startswith("CExtension")
    return f"{pad}<Item{f' type={chr(34)}{kind}{chr(34)}' if poly else ''}>\n{_body(s, pad + ' ')}{pad}</Item>\n"


def to_xml(m: dict) -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<{m["_type"]}>\n{_body(m, " ")}</{m["_type"]}>\n'


# ---- reading XML ---------------------------------------------------------------------------------------------------

def _number(text: str, how: str):
    text = (text or "0").strip()
    if text.lower() in ("true", "false"):
        return int(text.lower() == "true")
    if how == "int":
        try:
            v = int(text, 0)
        except ValueError:
            v = int(float(text))
        return v
    return float(text)


def _plain(e: ET.Element):
    """A field without a schema: value, vector, text, struct or list, judged by its shape."""
    if "value" in e.attrib:
        t = e.attrib["value"]
        if t.lower() in ("true", "false"):
            return t.lower() == "true"
        try:
            return int(t, 0)
        except ValueError:
            try:
                return float(t)
            except ValueError:
                return t
    if "x" in e.attrib:
        return tuple(float(e.attrib.get(c, 0)) for c in ("xyzw" if "w" in e.attrib else "xyz"))
    kids = list(e)
    if not kids:
        return (e.text or "").strip()
    if all(k.tag == "Item" for k in kids):
        return [{"_type": k.get("type", ""), **{c.tag: _plain(c) for c in k}} if len(k) else (k.text or "").strip() for k in kids]
    return {"_type": e.get("type", ""), **{k.tag: _plain(k) for k in kids}}


def _read(e: ET.Element, kind: str, problems: list, where: str) -> dict:
    fields = _FIELDS[kind]
    out = new(kind)
    for c in e:
        if c.tag not in fields:
            near = next((n for n in fields if n.lower() == c.tag.lower() or n.replace("bilty", "bility") == c.tag), "")
            problems.append({"at": f"{where}/{c.tag}", "kind": "field",
                             "message": f"<{c.tag}> is not a field of {kind}; the converter drops it silently",
                             "fix": f"write <{near}>" if near else "remove or correct the element"})
            continue
        how = fields[c.tag][0]
        at = f"{where}/{c.tag}"
        try:
            if how in ("int", "float"):
                out[c.tag] = _number(c.get("value", c.text), how)
            elif how in ("vec3", "vec4"):
                out[c.tag] = tuple(float(c.get(a, 0)) for a in "xyzw"[:int(how[3])])
            elif how in ("hash", "str"):
                out[c.tag] = (c.text or "").strip()
            elif how.startswith("enum:"):
                text, known = (c.text or "").strip(), ENUMS[how[5:]]
                if text.isdigit() and int(text) < len(known):
                    text = known[int(text)]
                if text not in known:
                    problems.append({"at": at, "kind": "enum",
                                     "message": f"{text or 'an empty value'} is not a value of {c.tag}; the converter writes {known[0]} instead",
                                     "fix": "use one of " + ", ".join(known)})
                out[c.tag] = text
            elif how == "ints":
                out[c.tag] = [int(x) for x in re.findall(r"-?\d+", " ".join(c.itertext()))]
            elif how == "hashes":
                out[c.tag] = [(k.text or "").strip() for k in c]
            elif how == "corners":
                rows = [k.text or "" for k in c] if len(c) else [r for r in (c.text or "").splitlines() if r.strip()]
                out[c.tag] = [tuple(float(x) if x.lower() != "nan" else 0.0 for x in re.split(r"[\s,]+", r.strip())[:3]) for r in rows]
            elif how == "raw":
                out[c.tag] = ET.tostring(c, encoding="unicode").strip() if len(c) or (c.text or "").strip() else None
            else:
                items = []
                for i, k in enumerate(c):
                    sub = k.get("type") or ITEMS.get((kind, c.tag)) or (POLYMORPHIC[c.tag][0] if c.tag in POLYMORPHIC else "")
                    if c.tag in POLYMORPHIC and sub not in POLYMORPHIC[c.tag]:
                        problems.append({"at": f"{at}[{i}]", "kind": "field", "message": f"{sub!r} cannot be an item of {c.tag}",
                                         "fix": "use one of " + ", ".join(POLYMORPHIC[c.tag])})
                        sub = POLYMORPHIC[c.tag][0]
                    items.append(_read(k, sub, problems, f"{at}[{i}]") if sub in SCHEMA else {"_type": sub, **{x.tag: _plain(x) for x in k}})
                out[c.tag] = items
        except ValueError as x:
            problems.append({"at": at, "kind": "field", "message": f"unreadable value: {x}", "fix": "correct the value"})
    return out


def from_xml(text: str) -> dict:
    try:
        root = ET.fromstring(text.lstrip("\ufeff \r\n\t"))
    except ET.ParseError as e:
        raise ForgeError(f"the XML does not parse: {e}", "fix the XML; every tag has to be closed") from e
    if root.tag not in ("CMapData", "CMapTypes"):
        raise ForgeError(f"<{root.tag}> is not a ymap or ytyp", "expected CMapData or CMapTypes as the root element")
    problems: list = []
    out = _read(root, root.tag, problems, "")
    out["_problems"] = problems
    return out


# ---- reading the game's binary --------------------------------------------------------------------------------------

def inflate(data: bytes) -> tuple[int, bytes, bytes]:
    """(version, system segment, graphics segment) of an RSC7 file."""
    if data[:4] == b"FXAP":
        raise ForgeError("escrowed file: encrypted, not readable", "ask the author for the unlocked file; escrowed maps cannot be edited or checked")
    if data[:4] != b"RSC7":
        raise ForgeError("not a game resource file (no RSC7 header)", "give a .ymap, .ytyp or .ybn as the game uses it, or its CodeWalker XML")
    if len(data) < 16:
        raise ForgeError("damaged file: it ends inside its header", "export or download it again")
    version, sysf, gfxf = struct.unpack("<III", data[4:16])
    from ..rage import page_bytes
    try:
        raw = zlib.decompressobj(-15).decompress(data[16:])
    except zlib.error as e:
        raise ForgeError(f"damaged file: {e}", "export or download it again") from e
    n = page_bytes(sysf)
    return version, raw[:n], raw[n:n + page_bytes(gfxf)]


@lru_cache(maxsize=1)
def _names() -> dict[int, str]:
    """Type and field names by hash. Unlike asset names these are hashed with their case."""
    from ..util import joaat as low

    def exact(s: str) -> int:
        h = 0
        for b in s.encode():
            h = (h + b) & 0xFFFFFFFF
            h = (h + (h << 10)) & 0xFFFFFFFF
            h ^= h >> 6
        h = (h + (h << 3)) & 0xFFFFFFFF
        h ^= h >> 11
        return (h + (h << 15)) & 0xFFFFFFFF
    out = {}
    for s in [*SCHEMA, *(n for rows in SCHEMA.values() for n, _, _ in rows), *EXTRA_NAMES]:
        out[exact(s)] = out[exact(s.replace("rage__", "rage::"))] = s
        out.setdefault(low(s), s)
    return out


SIMPLE = {0x01: "<?", 0x10: "<b", 0x11: "<B", 0x12: "<h", 0x13: "<H", 0x14: "<i", 0x15: "<I", 0x21: "<f", 0x60: "<B", 0x62: "<i", 0x63: "<i",
          0x64: "<H", 0x65: "<i"}
OPAQUE = "(in the binary)"


class _Binary:
    def __init__(self, data: bytes, names: dict[int, str]):
        _, self.s, _ = inflate(data)
        self.names = names
        s = self.s
        root, infos, _, blocks = struct.unpack_from("<iqqq", s, 0x1C)
        n_struct, _, n_blocks = struct.unpack_from("<hhh", s, 0x48)
        self.structs, self.layouts = {}, {}
        for i in range(n_struct):
            h, _, _, _, entries, size, _, count = struct.unpack_from("<IIIIqihh", s, self.at(infos) + 32 * i)
            rows = [struct.unpack_from("<IiBBhI", s, self.at(entries) + 16 * j) for j in range(count)]
            self.structs[h] = (size, rows)
        self.blocks = [struct.unpack_from("<Iiq", s, self.at(blocks) + 16 * i) for i in range(n_blocks)]
        self.root = root - 1

    @staticmethod
    def at(ptr: int) -> int:
        return ptr & 0xFFFFFFF

    def text(self, h: int) -> str:
        return self.names.get(h) or f"hash_{h:08X}" if h else ""

    def block(self, ptr: int) -> tuple[int, int, int]:
        """(struct hash, address, bytes) for a data pointer: block number in the low 12 bits, offset above."""
        i, off = (ptr & 0xFFF) - 1, ptr >> 12 & 0xFFFFF
        if not 0 <= i < len(self.blocks):
            raise ForgeError("damaged file: a pointer leads outside", "export it again")
        h, n, p = self.blocks[i]
        return h, self.at(p) + off, n - off

    def layout(self, h: int) -> tuple[str, list]:
        """(type name, [(field, offset, kind, key, element, schema kind)]), worked out once per file."""
        if h not in self.layouts:
            types, rows, element = _names(), [], None
            name = types.get(h, f"hash_{h:08X}")
            for fh, off, kind, _, _, key in self.structs.get(h, (0, []))[1]:
                if fh == 0x100:  # describes the elements of the array field that follows
                    element = (kind, key)
                    continue
                field = types.get(fh, f"hash_{fh:08X}")
                rows.append((field, off, kind, key, element, _FIELDS.get(name, {}).get(field, ("",))[0]))
            self.layouts[h] = name, rows
        return self.layouts[h]

    def struct(self, h: int, o: int) -> dict:
        name, rows = self.layout(h)
        out = {"_type": name}
        for field, off, kind, key, element, how in rows:
            out[field] = self.filled(key, o + off) if how == "raw" else self.value(kind, o + off, key, element, how)
            if field == "verts":  # points and corners of an occluder model, as many bytes as the field before it says
                out[field] = self.s[self.block(struct.unpack_from("<Q", self.s, o + off)[0])[1]:][:out["dataSize"]].hex(" ").upper()
        return out

    def filled(self, h: int, o: int) -> str | None:
        """Grass, LOD lights and the description block are not decoded; what matters is whether there is any."""
        for _, off, kind, key, _, _ in self.layout(h)[1]:
            if kind in (0x52, 0x44) and struct.unpack_from("<H", self.s, o + off + 8)[0] or kind == 0x05 and self.filled(key, o + off):
                return OPAQUE
        return None

    def value(self, kind, o, key, element, how):
        s = self.s
        if kind in SIMPLE:
            v = struct.unpack_from(SIMPLE[kind], s, o)[0]
            if how.startswith("enum:"):
                known = ENUMS[how[5:]]
                return known[v] if 0 <= v < len(known) else str(v)
            return v
        if kind == 0x33:
            return struct.unpack_from("<3f", s, o)
        if kind == 0x34:
            return struct.unpack_from("<4f", s, o)
        if kind == 0x4A:
            return self.text(struct.unpack_from("<I", s, o)[0])
        if kind == 0x05:
            return self.struct(key, o)
        if kind == 0x44:  # char pointer
            ptr, n = struct.unpack_from("<QH", s, o)
            return s[self.block(ptr)[1]:][:n].decode("latin-1") if ptr & 0xFFF and n else ""
        if kind == 0x40:
            return s[o:o + (key & 0xFFFF)].split(b"\0")[0].decode("latin-1")
        if kind == 0x52:
            return self.array(o, element, how)
        return None

    def array(self, o, element, how):
        ptr, n = struct.unpack_from("<QH", self.s, o)
        if not n or not ptr & 0xFFF or element is None:
            return []
        _, at, _ = self.block(ptr)
        kind, key = element
        if kind == 0x07:
            out = []
            for i in range(n):
                p = struct.unpack_from("<Q", self.s, at + 8 * i)[0]
                bh, bo, _ = self.block(p)
                out.append(self.struct(bh, bo))
            return out
        if kind == 0x05:
            size = self.structs[key][0] if key in self.structs else 0
            return [self.struct(key, at + size * i) for i in range(n)]
        step = {0x11: 1, 0x13: 2, 0x15: 4, 0x4A: 4, 0x21: 4, 0x33: 16, 0x10: 1, 0x12: 2, 0x14: 4}.get(kind)
        if not step:
            return []
        return [self.value(kind, at + step * i, key, None, "") for i in range(n)]


def from_binary(data: bytes, names: dict[int, str] | None = None) -> dict:
    """`names` maps hashes to texts (asset names of the resource): only hashes are stored in the file."""
    try:
        b = _Binary(data, names or {})
        raw = b.struct(b.blocks[b.root][0], b.at(b.blocks[b.root][2]))
    except (struct.error, IndexError, KeyError, ValueError, RecursionError) as e:
        raise ForgeError(f"damaged file: {e}", "export it again") from e
    if raw["_type"] not in ("CMapData", "CMapTypes"):
        raise ForgeError("not a ymap or ytyp", f"it holds {raw['_type']}")
    raw = _complete(raw)
    raw["_problems"] = []
    return raw


ROWS = {**POLYMORPHIC, **{field: (kind,) for (_, field), kind in ITEMS.items() if field != "timeCycleModifiers"}}


def _complete(s: dict) -> dict:
    """Fill fields an older structure version does not have, and drop the raw parts nobody here edits."""
    kind = s["_type"]
    if kind in SCHEMA:
        base = new(kind)
        for n, how, default in SCHEMA[kind]:
            v = s.get(n)
            if v is None:
                continue
            if isinstance(default, tuple) != isinstance(v, tuple) or n in ROWS and any(not isinstance(x, dict) or x["_type"] not in ROWS[n]
                                                                                       for x in v):
                raise ForgeError(f"damaged file: {kind}.{n} holds something else", "export it again")
            base[n] = v
        s = base
    for k, v in list(s.items()):
        if isinstance(v, list):
            s[k] = [_complete(x) if isinstance(x, dict) else x for x in v]
    return s


def is_xml(data: bytes) -> bool:
    return data[:200].lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"<")


def load(path, names: dict[int, str] | None = None) -> dict:
    path = Path(path)
    if not path.is_file():
        raise ForgeError(f"no file {path}", "check the path")
    data = path.read_bytes()
    try:
        out = from_xml(read_text(path)) if is_xml(data) else from_binary(data, names)
    except ForgeError as e:
        raise ForgeError(f"{path.name}: {e}", e.fix) from e
    out["_binary"] = not is_xml(data)
    return out
