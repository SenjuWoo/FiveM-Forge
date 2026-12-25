"""The metadata beside clothing models: the ped variation file and its companions.

    v = read_variation(ymt)              # -> Variation; plain Python, a few milliseconds
    write(variation_xml(v), out.ymt)     # through rage
    creature_xml, shop_xml, first_person_xml, switches_xml, and a reader for each

Every field of a drawable or prop that the forge does not set is carried through, so an existing pack can be taken apart
and put together again without losing anything. Checked against all freemode variation files of the game.
"""

from __future__ import annotations

import re
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from .. import rage
from ..util import KNOWLEDGE, ForgeError, joaat, load_json, plain_comments, read_text, signed32
from .names import ANCHORS
from .rsc import Resource

HEEL, HAIR = 4, 0  # indexes into expressionMods: heel height of a shoe, hair scale of a hat
VARIATION = 376833625  # structure name CPedVariationInfo; these hashes keep upper case
SOUND_NAMES = {joaat(s): s for s in ("none", *(s for row in load_json(KNOWLEDGE / "data" / "clothing_base.json")["sounds"].values() for s in row))}


@dataclass
class Row:
    """One component drawable: its entry in aDrawblData3 and in compInfos."""

    textures: list = field(default_factory=lambda: [(0, 255)])  # (texId, distribution) per texture
    mask: int = 1  # 1 = _u, 17 = _r; bits 1 to 3 exist on Rockstar items and are kept
    alternates: int = 0
    cloth: bool = False
    audio: str = "none"
    audio2: str = "none"
    mods: tuple = (0.0,) * 5
    flags: int = 0
    inclusions: int = 0
    exclusions: int = 0
    vfx: int = 0
    xml_flags: int = 0

    @property
    def raced(self) -> bool:
        return bool(self.mask >> 4 & 3)


@dataclass
class Prop:
    textures: list = field(default_factory=lambda: [(0, 0, 0, 0, 0, 255)])  # inclusions, exclusions, texId, inclusionId, exclusionId, distribution
    audio: str = "none"
    mods: tuple = (0.0,) * 5
    render_flags: int = 0
    prop_flags: int = 0
    flags: int = 0
    stickyness: int = 0


@dataclass
class Variation:
    collection: str  # "" for a ped's own base file
    components: dict = field(default_factory=dict)  # component id -> [Row]
    props: dict = field(default_factory=dict)  # anchor id -> [Prop]
    flags: tuple = (True, True, False, False)  # bHasTexVariations, bHasDrawblVariations, bHasLowLODs, bIsSuperLOD
    dlc_hash: int = 0
    selection_sets: int = 0  # presets of story peds; not carried over


# ---- reading ----------------------------------------------------------------------------------------------------------


def _hash_name(value: int) -> str:
    return SOUND_NAMES.get(value) or f"hash_{value:08X}"


def read_variation(path) -> Variation:
    path = Path(path)
    r = Resource(path)
    if r.version != 2:
        raise ForgeError(f"{path.name} is not a ped variation file", "pass the .ymt named <ped>_<collection>.ymt")
    root, blocks_at, name_at, count = r.unpack("I", 0x1C)[0], r.unpack("Q", 0x30)[0], r.unpack("Q", 0x38)[0], r.unpack("H", 0x4C)[0]
    blocks = []
    for i in range(count):
        kind, _, pointer = r.unpack("IIQ", r.at(blocks_at) + 16 * i)
        blocks.append((kind, r.at(pointer)))
    if not 0 < root <= len(blocks) or blocks[root - 1][0] != VARIATION:
        raise ForgeError(f"{path.name} is another kind of metadata, not a ped variation file", "fivemforge asset info <file>")

    def array(offset: int, size: int) -> list[int]:
        pointer, n = r.unpack("QH", offset)
        if not n:
            return []
        block, start = pointer & 0xFFF, pointer >> 12 & 0xFFFFF
        if not 0 < block <= len(blocks):
            raise ForgeError(f"{path.name} holds a broken list", "build the file again")
        return [blocks[block - 1][1] + start + i * size for i in range(n)]

    base = blocks[root - 1][1]
    available, rows = r.unpack("12B", base + 4), array(base + 16, 24)
    v = Variation(r.text(name_at), flags=r.unpack("4?", base), dlc_hash=r.unpack("I", base + 104)[0], selection_sets=len(array(base + 32, 48)))
    for comp, index in enumerate(available):
        if index < len(rows):  # 255 = the collection has nothing in this slot
            v.components[comp] = [
                Row([r.unpack("BB", t) for t in array(d + 8, 3)], *r.unpack("BB", d), r.unpack("?", d + 24)[0]) for d in array(rows[index] + 8, 48)
            ]
    for c in array(base + 48, 48):
        flags, inclusions, exclusions, vfx, xml_flags, comp, drawable = r.unpack("IIIHHBB", c + 28)
        if drawable < len(v.components.get(comp, ())):
            row = v.components[comp][drawable]
            row.audio, row.audio2 = map(_hash_name, r.unpack("II", c))
            row.mods = r.unpack("5f", c + 8)
            row.flags, row.inclusions, row.exclusions, row.vfx, row.xml_flags = flags, inclusions, exclusions, vfx, xml_flags
    for p in array(base + 72, 56):
        render, prop_flags, flags, anchor, _, sticky = r.unpack("IIHBBB", p + 40)
        textures = [r.unpack("IIBBBB", t) for t in array(p + 24, 12)]
        v.props.setdefault(anchor, []).append(
            Prop(textures, _hash_name(r.unpack("I", p)[0]), r.unpack("5f", p + 4), render, prop_flags, flags, sticky)
        )
    return v


# ---- writing ----------------------------------------------------------------------------------------------------------


def _v(tag: str, value) -> str:
    return f'<{tag} value="{str(value).lower() if isinstance(value, bool) else value}" />'


def _t(tag: str, value) -> str:
    return f"<{tag}>{escape(str(value))}</{tag}>"


def _name(tag: str, value: str) -> str:
    """A name the file stores as a hash. The game hashes in lower case, the converter hashes what it is given."""
    return _t(tag, value.lower())


def _floats(values) -> str:
    return " ".join(f"{x:.9g}" for x in values)


def _list(tag: str, kind: str, items: list[str]) -> str:
    return f'<{tag} itemType="{kind}">{"".join(items)}</{tag}>' if items else f'<{tag} itemType="{kind}" />'


def variation_xml(v: Variation) -> str:
    comps = sorted(c for c, rows in v.components.items() if rows)
    data, infos, metas, anchors = [], [], [], []
    for c in comps:
        items = []
        for i, d in enumerate(v.components[c]):
            textures = _list("aTexData", "CPVTextureData", [f"<Item>{_v('texId', t)}{_v('distribution', n)}</Item>" for t, n in d.textures])
            items.append(
                f"<Item>{_v('propMask', d.mask)}{_v('numAlternatives', d.alternates)}{textures}<clothData>{_v('ownsCloth', d.cloth)}"
                f"</clothData></Item>"
            )
            infos.append(
                "<Item>"
                + _name("pedXml_audioID", d.audio)
                + _name("pedXml_audioID2", d.audio2)
                + _t("pedXml_expressionMods", _floats(d.mods))
                + _v("flags", d.flags)
                + _t("inclusions", signed32(d.inclusions))
                + _t("exclusions", signed32(d.exclusions))
                + _t("pedXml_vfxComps", d.vfx or "PV_COMP_HEAD")
                + _v("pedXml_flags", d.xml_flags)
                + _v("pedXml_compIdx", c)
                + _v("pedXml_drawblIdx", i)
                + "</Item>"
            )
        # numAvailTex is one byte; other pack tools ship the sum modulo 256 as well
        data.append(
            f"<Item>{_v('numAvailTex', sum(len(d.textures) for d in v.components[c]) % 256)}{_list('aDrawblData3', 'CPVDrawblData', items)}</Item>"
        )
    for a in sorted(a for a, rows in v.props.items() if rows):
        for i, p in enumerate(v.props[a]):
            textures = [
                "<Item>"
                + _t("inclusions", signed32(x[0]))
                + _t("exclusions", signed32(x[1]))
                + _v("texId", x[2])
                + _v("inclusionId", x[3])
                + _v("exclusionId", x[4])
                + _v("distribution", x[5])
                + "</Item>"
                for x in p.textures
            ]
            metas.append(
                "<Item>"
                + _name("audioId", p.audio)
                + _t("expressionMods", _floats(p.mods))
                + _list("texData", "CPedPropTexData", textures)
                + _t("renderFlags", p.render_flags or "")
                + _v("propFlags", p.prop_flags)
                + _v("flags", p.flags)
                + _v("anchorId", a)
                + _v("propId", i)
                + _v("stickyness", p.stickyness)
                + "</Item>"
            )
        anchors.append("<Item>" + _t("props", " ".join(str(len(p.textures)) for p in v.props[a])) + _t("anchor", f"ANCHOR_{ANCHORS[a]}") + "</Item>")
    flags = "".join(_v(n, bool(b)) for n, b in zip(("bHasTexVariations", "bHasDrawblVariations", "bHasLowLODs", "bIsSuperLOD"), v.flags))
    available = _t("availComp", " ".join(str(comps.index(c)) if c in comps else "255" for c in range(12)))
    return "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<CPedVariationInfo name="{escape(v.collection)}">',
            flags + available,
            _list("aComponentData3", "CPVComponentData", data),
            '<aSelectionSets itemType="CPedSelectionSet" />',
            _list("compInfos", "CComponentInfo", infos),
            f"<propInfo>{_v('numAvailProps', len(metas))}{_list('aPropMetaData', 'CPedPropMetaData', metas)}"
            f"{_list('aAnchors', 'CAnchorProps', anchors)}</propInfo>",
            _name("dlcName", v.collection),
            "</CPedVariationInfo>",
            "",
        ]
    )


def write(xml: str, out: Path) -> None:
    """XML text to the binary file the game loads. The converter reports any field it did not take."""
    out = Path(out)
    with tempfile.TemporaryDirectory(prefix="forge-ymt-") as td:
        src = Path(td) / (out.name + (".rbf.xml" if "<CCreatureMetaData" in xml else ".xml"))
        src.write_text(xml, encoding="utf-8")
        got = rage.to_bin(src, out)
    if got.get("not_imported"):
        raise ForgeError(
            f"{out.name}: the converter dropped {got['not_imported'][:3]}", "report this: the forge wrote a field the format does not have"
        )


# ---- creature metadata: heels, and hats that press hair down -------------------------------------------------------------


def creature_xml(shoes: int, hats: int) -> str:
    """Rockstar lists every shoe and every hat of the collection; expressionMods of each item says how much, 0 for none."""

    def item(kind: str, slot: int, index: int, expression: int, bone: int) -> str:
        return (
            f'<Item><ped{kind}ID value="0x{slot:X}" /><ped{kind}VarIndex value="0x{index & 0xFFFFFFFF:X}" />'
            f'<ped{kind}ExpressionIndex value="0x{expression & 0xFFFFFFFF:X}" /><tracks content="char_array">33</tracks><ids '
            f'content="short_array">{bone}</ids>'
            '<types content="char_array">2</types><components content="char_array">1</components></Item>'
        )

    comps = "".join(item("Comp", 6, i, HEEL, 28462) for i in range(shoes))
    props = item("Prop", 0, -1, -1, 13201) + "".join(item("Prop", 0, i, HAIR, 13201) for i in range(hats))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<CCreatureMetaData>\n'
        + (f"<pedCompExpressions>{comps}</pedCompExpressions>" if comps else "<pedCompExpressions />")
        + f"\n<pedPropExpressions>{props}</pedPropExpressions>\n</CCreatureMetaData>\n"
    )


# ---- shop metadata: registers the collection -----------------------------------------------------------------------------


def shop_xml(ped: str, collection: str, creature: str = "") -> str:
    who = {"mp_m_freemode_01": "SCR_CHAR_MULTIPLAYER", "mp_f_freemode_01": "SCR_CHAR_MULTIPLAYER_F"}.get(ped, "SCR_CHAR_ANY")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<ShopPedApparel>
  <pedName>{escape(ped)}</pedName>
  <dlcName>{escape(collection)}</dlcName>
  <fullDlcName>{escape(ped)}_{escape(collection)}</fullDlcName>
  <eCharacter>{who}</eCharacter>
  {_t("creatureMetaData", creature) if creature else "<creatureMetaData />"}
  <pedOutfits />
  <pedComponents />
  <pedProps />
</ShopPedApparel>
"""


@dataclass
class Shop:
    ped: str
    collection: str
    full: str
    creature: str
    entries: int  # shop items: prices, labels and forced pieces that a script can look up


def parse_xml(path) -> ET.Element:
    text = re.sub(r"^\s*<\?xml.*?\?>", "", read_text(Path(path)), count=1, flags=re.DOTALL).strip()
    try:
        return ET.fromstring(plain_comments(text.encode("utf-8")))
    except ET.ParseError as e:
        raise ForgeError(f"{Path(path).name} is not valid XML: {e}", "fix the file; the line and column are in the message") from None


def read_shop(path) -> Shop:
    r = parse_xml(path)
    text = [(r.findtext(k) or "").strip() for k in ("pedName", "dlcName", "fullDlcName", "creatureMetaData")]
    return Shop(*text, sum(len(r.findall(f"{k}/Item")) for k in ("pedOutfits", "pedComponents", "pedProps")))


# ---- alternate models ----------------------------------------------------------------------------------------------------


def first_person_xml(models: list[str]) -> str:
    """models: '<ped>_<collection>/jbib_000_u' whose _1 file is worn in first person."""
    rows = "\n".join(f'    <Item>\n      {_t("assetName", m)}\n      <alternate value="1" />\n    </Item>' for m in models)
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<FirstPersonAlternateData>\n  <alternates>\n{rows}\n  </alternates>\n</FirstPersonAlternateData>\n'
    )


def read_first_person(path) -> list[str]:
    return [(i.findtext("assetName") or "").strip().lower() for i in parse_xml(path).iterfind("alternates/Item")]


@dataclass(frozen=True)
class Switch:
    """Drawable `index` of `component` shows its model _<alternate> while one of `when` is worn."""

    ped: str
    collection: str
    component: int
    index: int
    alternate: int
    when: tuple  # (collection or "", component or 255, anchor or 255, index)


def switches_xml(switches: list[Switch]) -> str:
    peds: dict[str, list[str]] = {}
    for s in switches:

        def dlc(name: str) -> str:
            return _t("dlcNameHash", name) if name else ""

        rows = "\n".join(
            f'            <Item>{dlc(c)}<component value="{comp}" /><anchor value="{anchor}" /><index value="{i}" /></Item>'
            for c, comp, anchor, i in s.when
        )
        peds.setdefault(s.ped, []).append(
            f'        <Item>{dlc(s.collection)}<component value="{s.component}" /><index value="{s.index}" /><alt value="{s.alternate}" />\n'
            f"          <sourceAssets>\n{rows}\n          </sourceAssets>\n        </Item>"
        )
    body = "\n".join(
        f"    <Item>\n      {_t('name', p)}\n      <switches>\n" + "\n".join(x) + "\n      </switches>\n    </Item>" for p, x in peds.items()
    )
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<CAlternateVariations>\n  <peds>\n{body}\n  </peds>\n</CAlternateVariations>\n'


def read_switches(path) -> list[Switch]:
    def num(node, tag: str) -> int:
        e = node.find(tag)
        return int(e.get("value", "255"), 0) if e is not None else 255

    out = []
    for ped in parse_xml(path).iterfind("peds/Item"):
        for s in ped.iterfind("switches/Item"):
            when = tuple(
                ((w.findtext("dlcNameHash") or "").strip(), num(w, "component"), num(w, "anchor"), num(w, "index"))
                for w in s.iterfind("sourceAssets/Item")
            )
            out.append(
                Switch(
                    (ped.findtext("name") or "").strip().lower(),
                    (s.findtext("dlcNameHash") or "").strip(),
                    num(s, "component"),
                    num(s, "index"),
                    num(s, "alt"),
                    when,
                )
            )
    return out
