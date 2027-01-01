"""Add-on peds: finding the files of a ped, writing its peds.meta entry and resource, checking any ped resource.

Two kinds. A packed ped has all models in name.ydd and all textures in name.ytd. A streamed ped has one file per item (name^uppr_000_u.ydd,
or a folder `name` with uppr_000_u.ydd, as extracted from the game) and can take extra clothing. Both need name.yft and name.ymt.
"""

from __future__ import annotations

import copy
import re
import shutil
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .. import rage
from ..assets import order, quoted
from ..util import ForgeError, joaat, plain_comments, save_json, write_text
from . import names, pack, rig, rsc, strands, ymt
from .check import declared
from .rules import RULES

RECORD = "peds.json"
PARTS = (".yft", ".ymt", ".ydd", ".ytd", ".yld")
ROOT = "CPedModelInfo__InitDataList"

# One entry of peds.meta: the values nearly all of the 421 human peds of the game's update packs share (measured on game build 3889)
FIELDS = """
    ClipDictionaryName=move_{g}@generic BlendShapeFileName=null ExpressionSetName=expr_set_ambient_{sex} ExpressionDictionaryName=null
    ExpressionName=null Pedtype=CIV{SEX} MovementClipSet=move_{g}@generic StrafeClipSet=move_ped_strafing
    MovementToStrafeClipSet=move_ped_to_strafe InjuredStrafeClipSet=move_strafe_injured FullBodyDamageClipSet=dam_ko
    AdditiveDamageClipSet=dam_ad DefaultGestureClipSet=ANIM_GROUP_GESTURE_{G}_GENERIC FacialClipsetGroupName=facial_clipset_group_gen_{sex}
    DefaultVisemeClipSet=ANIM_GROUP_VISEMES_{G}_LO SidestepClipSet=CLIP_SET_ID_INVALID PoseMatcherName=Male PoseMatcherProneName=Male_prone
    GetupSetHash=NMBS_SLOW_GETUPS CreatureMetadataName=null DecisionMakerName=DEFAULT MotionTaskDataSetName=STANDARD_PED
    DefaultTaskDataSetName=STANDARD_PED PedCapsuleName=STANDARD_{SEX} PedLayoutName= PedComponentSetName= PedComponentClothName=
    PedIKSettingsName= TaskDataName= IsStreamedGfx:{streamed} AmbulanceShouldRespondTo:true CanRideBikeWithNoHelmet:false CanSpawnInCar:true
    IsHeadBlendPed:false bOnlyBulkyItemVariations:false RelationshipGroup=CIV{SEX} NavCapabilitiesName=STANDARD_PED
    PerceptionInfo=DEFAULT_PERCEPTION DefaultBrawlingStyle=BS_AI DefaultUnarmedWeapon=WEAPON_UNARMED Personality=Streamed_{Sex}
    CombatInfo=DEFAULT VfxInfoName=VFXPEDINFO_HUMAN_GENERIC AmbientClipsForFlee=FLEE Radio1=RADIO_GENRE_UNSPECIFIED
    Radio2=RADIO_GENRE_UNSPECIFIED FUpOffset:0.000000 RUpOffset:0.000000 FFrontOffset:0.000000 RFrontOffset:0.147000
    MinActivationImpulse:20.000000 Stubble:0.000000 HDDist:3.000000 TargetingThreatModifier:1.000000 KilledPerceptionRangeModifer:-1.000000
    Sexiness= Age:0 MaxPassengersInCar:0 ExternallyDrivenDOFs= PedVoiceGroup=SILENT_PVG AnimalAudioObject= AbilityType=SAT_NONE
    ThermalBehaviour=TB_WARM SuperlodType=SLOD_HUMAN ScenarioPopStreamingSlot=SCENARIO_POP_STREAMING_NORMAL
    DefaultSpawningPreference=DSP_NORMAL DefaultRemoveRangeMultiplier:1.000000 AllowCloseSpawning:false
""".split()


@dataclass
class Ped:
    name: str
    files: dict = field(default_factory=dict)  # ".yft", ".ymt", ".ydd", ".ytd", ".yld", and "_p.ydd", "_p.ytd"
    pieces: dict = field(default_factory=dict)  # streamed items: name after ^ -> file; props as "p/<name>"

    @property
    def streamed(self) -> bool:
        return bool(self.pieces)

    @property
    def props(self) -> bool:
        return "_p.ydd" in self.files or any(k.startswith("p/") for k in self.pieces)


def find(files: list[Path]) -> list[Ped]:
    """The peds among the files: every .yft with a .ymt of the same name, or with models named after it."""
    by_stem: dict[str, dict] = {}
    for f in files:
        if f.suffix.lower() in PARTS and "^" not in f.stem and names.parse(f.stem) is None:
            by_stem.setdefault(f.stem.lower(), {})[f.suffix.lower()] = f
    out = {s: Ped(s, dict(parts)) for s, parts in by_stem.items() if ".yft" in parts and (".ymt" in parts or ".ydd" in parts)}
    for s, p in out.items():
        for ext in (".ydd", ".ytd"):
            if ext in by_stem.get(s + "_p", {}):
                p.files["_p" + ext] = by_stem[s + "_p"][ext]
    for f in files:
        if f.suffix.lower() not in (".ydd", ".ytd", ".yld"):
            continue
        owner, _, item = f.stem.lower().rpartition("^")
        if not re.match(rf"({'|'.join(names.SLOTS)})_", item):
            continue
        owner = owner or next((p.lower() for p in reversed(f.parts[:-1]) if p.lower() in out or p.lower().removesuffix("_p") in out), "")
        owner = owner or (next(iter(out)) if len(out) == 1 else "")
        ped = out.get(owner) or out.get(owner.removesuffix("_p"))
        if ped:
            ped.pieces[("p/" if item.startswith(("p_", "ph_")) else "") + item + f.suffix.lower()] = f
    return list(out.values())


def entries(path: Path) -> tuple[ET.Element, dict]:
    """Root of a peds.meta and its entries by lower case name. Raises ValueError."""
    try:
        root = ET.fromstring(plain_comments(Path(path).read_bytes().lstrip(b"\xef\xbb\xbf \r\n\t")))
    except ET.ParseError as e:
        raise ValueError(f"not readable as XML: {e}") from None
    if root.tag != ROOT:
        raise ValueError(f"the root is <{root.tag}>, not <{ROOT}>")
    return root, {(i.findtext("Name") or "").strip().lower(): i for i in root.iterfind("InitDatas/Item")}


def is_meta(path: Path) -> bool:
    with open(path, "rb") as f:
        return ROOT.encode() in f.read(4000)


def entry(name: str, sex: str, props: bool, streamed: bool) -> ET.Element:
    item = ET.Element("Item")
    ET.SubElement(item, "Name").text = name
    ET.SubElement(item, "PropsName").text = f"{name}_p" if props else "null"
    words = {"g": sex[0], "G": sex[0].upper(), "sex": sex, "SEX": sex.upper(), "Sex": sex.title(), "streamed": str(streamed).lower()}
    for f in FIELDS:
        key, kind, value = re.fullmatch(r"(\w+)([=:])(.*)", f).groups()
        e = ET.SubElement(item, key)
        value = value.format(**words)
        if kind == ":":
            e.set("value", value)
        else:
            e.text = value or None
    return item


def adapt(item: ET.Element, name: str, props: bool, streamed: bool) -> ET.Element:
    """The entry a ped came with, for its new name and files."""
    item = copy.deepcopy(item)
    for key, value in (("Name", name), ("PropsName", f"{name}_p" if props else "null")):
        e = item.find(key)
        if e is None:
            e = ET.SubElement(item, key)
        e.text = value
    e = item.find("IsStreamedGfx")
    if e is None:
        e = ET.SubElement(item, "IsStreamedGfx")
    e.set("value", str(streamed).lower())
    return item


def meta_xml(items: list[ET.Element]) -> str:
    root = ET.Element(ROOT)
    ET.SubElement(root, "residentTxd").text = "comp_peds_generic"
    ET.SubElement(root, "residentAnims")
    data = ET.SubElement(root, "InitDatas")
    for i in items:
        i.tail = None
        data.append(i)
    ET.SubElement(root, "txdRelationships")
    ET.SubElement(root, "multiTxdRelationships")
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


# ---- new resource -------------------------------------------------------------------------------------------------------------


def gender(name: str) -> str:
    m = re.search(r"(?:^|_)([mf])(?:_|$)", name)
    return {"m": "male", "f": "female"}[m[1]] if m else ""


def new(folder: Path, out: Path, name: str | None = None, sex: str | None = None, edition: str = "legacy") -> dict:
    files = [f for f in sorted(Path(folder).rglob("*")) if f.is_file() and "stream_enhanced" not in f.parts]
    peds = find(files)
    if not peds:
        loose = [f.name for f in files if f.suffix.lower() in (".ydd", ".yft")]
        raise ForgeError(
            f"no ped in {folder}" + (f" (found {', '.join(loose[:4])})" if loose else ""),
            "a ped is name.yft + name.ymt with name.ydd and name.ytd, or with a folder of its items; clothing alone goes through "
            "fivemforge clothing build",
        )
    if name and len(peds) > 1:
        raise ForgeError(f"--name with {len(peds)} peds: {', '.join(p.name for p in peds[:5])}", "leave --name out, or put one ped in the folder")
    given: dict[str, ET.Element] = {}
    for f in files:
        if f.suffix.lower() == ".meta" and is_meta(f):
            try:
                given.update(entries(f)[1])
            except ValueError as e:
                raise ForgeError(f"{f.name}: {e}", "repair or remove the file; without it a new entry is written") from None
    rows, items, copies, notes = [], [], [], []
    for p in peds:
        new_name = (name or p.name).lower()
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", new_name) or new_name.endswith("_p"):
            raise ForgeError(
                f"{new_name!r} cannot be a model name", "lower case letters, digits and underscores, not ending in _p; choose one with --name"
            )
        lack = [e for e in (".ymt", *(() if p.streamed else (".ydd", ".ytd"))) if e not in p.files]
        if lack:
            raise ForgeError(f"{p.name} has no {' and no '.join(p.name + e for e in lack)}", "copy the missing files beside the .yft")
        _readable(p)
        own = given.get(p.name)
        which = sex or ("" if own is not None else gender(p.name) or gender(new_name))
        if own is None and p.name.startswith("a_c_"):
            raise ForgeError(
                f"{p.name} is an animal, and its peds.meta is missing",
                "animals need the entry they came with (walk, capsule, sounds of the species): put that peds.meta in the folder",
            )
        if own is None and not which:
            raise ForgeError(f"is {p.name} male or female?", "add --gender male or --gender female: it picks walk, gestures and voice")
        items.append(adapt(own, new_name, p.props, p.streamed) if own is not None else entry(new_name, which, p.props, p.streamed))
        if own is not None:
            notes.append(f"{new_name}: walk, voice and behaviour from the peds.meta in the folder")
        copies += [(f, new_name + key) for key, f in p.files.items() if not (p.streamed and key in (".ydd", ".ytd"))]
        copies += [(f, f"{new_name}_p^{key[2:]}" if key.startswith("p/") else f"{new_name}^{key}") for key, f in p.pieces.items()]
        rows.append(
            {
                "model": new_name,
                **({"was": p.name} if p.name != new_name else {}),
                "kind": "streamed" if p.streamed else "packed",
                "gender": which or "from its peds.meta",
                "props": p.props,
            }
        )
        if p.name != new_name:
            v = ymt.read_variation(p.files[".ymt"])
            if v.selection_sets:
                notes.append(f"{new_name}: its {v.selection_sets} preset outfits stay in the .ymt")
    with pack.staged(out) as td:
        (td / "stream").mkdir()
        for f, target in copies:
            shutil.copyfile(f, td / "stream" / target)
        write_text(td / "peds.meta", meta_xml(items))
        write_text(td / "fxmanifest.lua", manifest(rows, edition))
        save_json(td / RECORD, {"peds": rows}, indent=1)
        if edition != "legacy":
            pack.enhance(td / "stream", td / "stream_enhanced")
    return {"peds": rows, "files": len(copies), "notes": notes}


def _readable(p: Ped) -> None:
    for f in [*p.files.values(), *p.pieces.values()]:
        h = rage.header(f)
        if h.get("edition") == "enhanced":
            raise ForgeError(
                f"{f.name} is a GTA V Enhanced file", "convert the folder first: fivemforge asset convert <folder> --to legacy --out <folder>"
            )
        if "version" not in h and f.suffix.lower() != ".ymt":
            raise ForgeError(
                f"{f.name} is no game file but: {h['kind']}",
                "copy it again from the download; files under protection stay in their own resource" if "escrow" in h["kind"] else "copy it again",
            )


def manifest(rows: list[dict], edition: str) -> str:
    text = (
        f"fx_version 'cerulean'\ngame 'gta5'\n\ndescription 'Peds: {', '.join(r['model'] for r in rows[:6])}'\nversion '1.0.0'\n\nfiles "
        f"{{\n    'peds.meta',\n}}\n\ndata_file 'PED_METADATA_FILE' 'peds.meta'\n"
    )
    if edition != "legacy":
        text += '\n-- GTA V Enhanced crashes from the sixth add-on ped on without this line in server.cfg:'
        text += '\n-- increase_pool_size "MaxExtraPedModelInfos" 100\n'
    return text


# ---- checking -----------------------------------------------------------------------------------------------------------------


def variation(p: Ped) -> tuple[dict, dict, list[str]]:
    """Items per component and prop, and what the .ymt promises but the files do not have."""
    v = ymt.read_variation(p.files[".ymt"])
    models, textures, count, props = {}, [], Counter(), Counter()
    for i, rows in v.components.items():
        slot = names.COMPONENTS[i]
        for n, r in enumerate(rows):
            count[slot] += 1
            stem = f"{slot}_{n:03d}_{'r' if r.raced else 'u'}"
            models[joaat(stem)] = stem
            for a in range(r.alternates):
                models[joaat(f"{stem}_{a + 1}")] = f"{stem}_{a + 1}"
            textures += [f"{slot}_diff_{n:03d}_{names.LETTERS[t]}" for t in range(min(len(r.textures), 26))]
    prop_models, prop_textures = {}, []
    for i, rows in v.props.items():
        slot = names.PROPS[i]
        for n, r in enumerate(rows):
            props[slot] += 1
            prop_models[joaat(f"{slot}_{n:03d}")] = f"{slot}_{n:03d}"
            prop_textures += [f"{slot}_diff_{n:03d}_{names.LETTERS[t]}" for t in range(min(len(r.textures), 26))]
    missing = []
    if p.streamed:
        have = {k.removeprefix("p/").rsplit(".", 1)[0] for k in p.pieces if k.endswith(".ydd")}
        tex = [k.removeprefix("p/").rsplit(".", 1)[0] for k in p.pieces if k.endswith(".ytd")]
        missing += [f"model {m}" for m in [*models.values(), *prop_models.values()] if m not in have]
        missing += [f"texture {t}" for t in textures + prop_textures if not any(x == t or x.startswith(t + "_") for x in tex)]
    else:
        pairs = [(p.files.get(".ydd"), p.files.get(".ytd"), models, textures)]
        if prop_models:
            pairs.append((p.files.get("_p.ydd"), p.files.get("_p.ytd"), prop_models, prop_textures))
        for ydd, ytd, want, wanted in pairs:
            if ydd:
                have = {d.hash for d in rsc.drawables(ydd)}
                missing += [f"model {m}" for h, m in want.items() if h not in have]
            if ytd:
                tex = [t.name.lower() for t in rsc.textures(ytd)]
                missing += [f"texture {t}" for t in wanted if not any(x == t or x.startswith(t + "_") for x in tex)]
    return dict(count), dict(props), missing


def check(res, enhanced: bool = False, deep: bool = False) -> tuple[list[dict], list[str]]:
    """Findings of one resource and the model names it adds. deep opens models and textures."""
    found: list[dict] = []

    def report(rule: str, file: str, message: str, fix: str = "", level: str | None = None) -> None:
        found.append({"rule": rule, "level": level or RULES[rule][0], "file": file, "message": message, **({"fix": fix} if fix else {})})

    top = "stream_enhanced/" if enhanced and any(f.startswith("stream_enhanced/") for f in res.files) else "stream/"
    peds = {p.name: p for p in find([res.path / f for f in res.files if f.startswith(top)])}
    metas = [f for f in res.files if f.lower().endswith(".meta") and is_meta(res.path / f)]
    if not metas and not any(".ymt" in p.files for p in peds.values()):
        return found, []
    known: dict[str, tuple[str, ET.Element]] = {}
    sent = {f.lower() for f in declared(res).get("PED_METADATA_FILE", ())}
    for f in metas:
        try:
            rows = entries(res.path / f)[1]
        except ValueError as e:
            report("PED-FILE", f, str(e), "one broken character takes every ped of the file with it")
            continue
        if f.lower() not in sent:
            report("PED-REGISTER", f, "this peds.meta is not registered", f"files {{ '{f}' }} and data_file 'PED_METADATA_FILE' '{f}'")
        known.update({n: (f, e) for n, e in rows.items()})
    for name, (f, e) in known.items():
        p = peds.get(name)
        if p is None:
            report(
                "PED-MISSING",
                f,
                f"{name}: no {name}.yft in {top}",
                "stream the model, or remove the entry; right only when it changes a ped of the game",
                "warning",
            )
            continue
        flag = e.find("IsStreamedGfx")
        says = flag is not None and flag.get("value") == "true"
        lack = [name + x for x in (".ymt", *(() if says else (".ydd", ".ytd"))) if x not in p.files]
        if says and not p.streamed and ".ydd" in p.files:
            report("PED-KIND", f, f"{name}: IsStreamedGfx is true, but all models are in {name}.ydd", "set it to false, or the ped is invisible")
        elif not says and p.streamed and ".ydd" not in p.files:
            report(
                "PED-KIND",
                f,
                f"{name}: IsStreamedGfx is false, but the models are single files ({name}^...)",
                "set it to true, or the ped is invisible",
            )
        elif lack:
            report("PED-MISSING", f, f"{name}: {', '.join(lack)} missing", "add the files to stream/")
        props = (e.findtext("PropsName") or "null").strip().lower()
        if props != "null" and not p.props:
            report("PED-PROPS", f, f"{name}: PropsName is {props}, but there are no {props} files", "set it to null, or add the files", "warning")
        elif props in ("null", "") and p.props:
            report(
                "PED-PROPS", f, f"{name}: has prop files, but PropsName is null", f"<PropsName>{name}_p</PropsName>, or hats and glasses never show"
            )
    for name, p in peds.items():
        if name not in known and ".ymt" in p.files:
            report(
                "PED-REGISTER",
                top + p.files[".yft"].name,
                f"{name} has no entry in a peds.meta: it only works when the game has a ped of this name, which it then replaces",
                f"for a new ped: fivemforge ped new <folder> --name {name} --out <resource>",
                "info",
            )
        if deep and ".ymt" in p.files:
            _deep(p, top, report)
    if enhanced and len(known) > 5:
        report("PED-POOL", metas[0], f"{len(known)} add-on peds", 'server.cfg: increase_pool_size "MaxExtraPedModelInfos" 100')
    return found, sorted(known)


def _deep(p: Ped, top: str, report) -> None:
    damaged = False
    for f in [*p.files.values(), *p.pieces.values()]:
        h = rage.header(f)
        if "version" not in h and f.suffix.lower() != ".ymt":
            report("CLOTH-ESCROW" if "escrow" in h["kind"] else "PED-FILE", top + f.name, f"no readable game file: {h['kind']}")
            return
        if f.suffix.lower() != ".ymt" and h.get("edition") == ("legacy" if top == "stream_enhanced/" else "enhanced"):
            report(
                "PED-FILE",
                top + f.name,
                f"a file for GTA V {h['edition'].title()} in {top}",
                f"fivemforge asset convert {f.name} --to {'enhanced' if h['edition'] == 'legacy' else 'legacy'}",
            )
            return
        try:
            if wrong := order.unsorted(f):
                report("PED-FILE", top + f.name, order.says(f, wrong), f"fivemforge asset repack {quoted(f)} --force")
        except ForgeError as e:
            report("PED-FILE", top + f.name, str(e), e.fix)
            damaged = True
            continue
        piece = next((k for k, v in p.pieces.items() if v == f), "").removesuffix(".ydd")
        if f.suffix.lower() == ".ydd" and not piece.startswith("p/") and p.files.get("_p.ydd") != f:
            for level, said in rig.faults(f, piece, p.name.startswith("a_c_")):
                report("PED-HEAD", top + f.name, f"{p.name}: {said}", rig.FIX, level)
        if f.suffix.lower() == ".ydd" and strands.in_ped(f, piece):
            report("CLOTH-HAIR", top + f.name, f"{p.name}: {strands.SAYS}", strands.FIX)
    if damaged:
        return
    try:
        missing = variation(p)[2]
    except (ForgeError, ValueError, KeyError, IndexError) as e:
        report("PED-FILE", top + p.files[".ymt"].name, f"{p.name}: not readable: {e}")
        return
    if missing:
        report(
            "PED-VARIATION",
            top + p.files[".ymt"].name,
            f"{p.name}: the .ymt promises {len(missing)} items that are not in the files: {', '.join(missing[:4])}",
            "the ped shows holes or black parts when it picks one; use the .ymt that belongs to these models",
        )
