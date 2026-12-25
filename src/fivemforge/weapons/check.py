"""What is wrong with a weapon resource, from its metadata and file names. lint/weapons.py and `weapon check` report it."""
from __future__ import annotations

import re
from pathlib import Path

from .. import budgets, rage
from ..clothing import rsc
from ..ownreads import OwnReads
from ..resources import Resource
from ..util import ForgeError, read_text
from . import schema, stats, table
from .pack import FILES, TYPES, data_files

EXPECT = {root: ty for root, (ty, _) in FILES.items()}
ENHANCED_FREE_COMPONENTS, ENHANCED_FILES, LEGACY_BLOBS = 5, 10, 512


def _base() -> dict:
    return table.bundled()


def look(res: Resource) -> dict:
    """{"trees": [(file, line in the manifest, type, tree)], "found": [(rule, file, line, message, fix, level?)]}: everything read once."""
    out: dict = {"trees": [], "found": []}
    say = out["found"].append
    rows = data_files(res)
    if not rows and not any(re.search(r"(?i)weapon\w*\.meta$", f) for f in res.files):
        return out
    shipped, declared = res.client_files(), {}
    lost: dict[tuple, list[str]] = {}  # equal mistakes of one manifest line or folder are told once
    for row in rows:
        for rel in row["files"]:
            if rel in declared:
                continue
            declared[rel] = row["type"]
            if rel not in shipped:
                lost.setdefault(("sent", row["line"], row["pattern"]), []).append(rel)
            tree, problems = schema.read(read_text(res.path / rel))
            for line, level, message in problems:
                say(("WEAPON-META", rel, line, message, "", level if level != "note" else "info"))
            if tree is None:
                continue
            root = tree["_root"]
            if TYPES[row["type"]] != root:
                lost.setdefault(("type", row["line"], root, row["type"]), []).append(rel)
                continue
            out["trees"].append((rel, row["line"], row["type"], tree))
        if not row["files"]:
            say(("WEAPON-FILE", "fxmanifest.lua", row["line"], f"data_file '{row['type']}' names {row['pattern']}, which does not exist", "correct the path"))
    reads = OwnReads(res)
    for rel in res.files:
        if rel in declared or not rel.endswith(".meta") or reads(rel):
            continue
        head = re.search(r"<(CWeapon\w+|CPedModelInfo__PersonalityDataList|CPickupDataManager|WeaponShopItemArray)\b", read_text(res.path / rel)[:3000])
        if head and head[1] in EXPECT:
            lost.setdefault(("load", 0, rel.rpartition("/")[0], EXPECT[head[1]]), []).append(rel)
    for (what, line, *more), files in lost.items():
        one = len(files) == 1
        if what == "sent":
            message, fix = (
                f"{_several(files)} declared but not in files, so clients never get {'it' if one else 'them'}",
                f"files {{ '{files[0] if one else more[0]}' }}",
            )
        elif what == "type":
            want = EXPECT.get(more[0])
            message = f"{_several(files, 'hold')} {more[0]} but {'is' if one else 'are'} declared as {more[1]}"
            fix = f"data_file '{want}' '{files[0]}'" + ("" if one else "  -- one line for each") if want else ""
        else:
            message = (
                f"{_several(files)} never loaded: no data_file line names {'it' if one else 'them'} and no script reads {'it' if one else 'them'}"
            )
            folder = f"{more[0]}/*.meta".lstrip("/")
            alone = set(files) == {f for f in res.files if f.endswith(".meta") and f.rpartition("/")[0] == more[0]}
            fix = (
                f"data_file '{more[1]}' '{files[0] if one else folder}'"
                if one or alone
                else f"data_file '{more[1]}' '{files[0]}'  -- one line for each"
            )
        say(("WEAPON-FILE", "fxmanifest.lua", line, message, fix))
    return out


def _several(files: list[str], verb: str = "are") -> str:
    if len(files) == 1:
        return f"{files[0]} {'is' if verb == 'are' else verb + 's'}"
    folder = files[0].rpartition("/")[0]
    names = ", ".join(f.rpartition("/")[2] for f in files[:3])
    return f"{len(files)} files{f' in {folder}' if folder else ''} ({names}{', ...' if len(files) > 3 else ''}) {verb}"


def _line(res: Resource, rel: str, name: str) -> int:
    for n, text in enumerate(read_text(res.path / rel).splitlines(), 1):
        if name.lower() in text.lower():
            return n
    return 0


def judge(res: Resource, seen: dict, others: list[Resource]) -> list[tuple]:
    """Findings across the files of one resource: (rule, file, line, message, fix)."""
    out, base = [], _base()
    by = {}
    for rel, line, ty, tree in seen["trees"]:
        by.setdefault(tree["_root"], []).append((rel, ty, tree))

    def at(rel, name):
        return rel, _line(res, rel, f">{name}<") or _line(res, rel, name)
    models, streamed = {}, {}
    for rel, _, tree in by.get("CWeaponModelInfo__InitDataList", []):
        for m in tree.get("InitDatas", []):
            if m.get("modelName"):
                models[m["modelName"].lower()] = (rel, m)
    for r in [res, *others]:
        for f in r.files:
            if f.startswith("stream/") and f.rsplit(".", 1)[-1].lower() in ("ydr", "yft", "ytd", "ydd"):
                streamed.setdefault(f.rsplit("/", 1)[-1].lower(), r.name)
    for name, (rel, m) in models.items():
        if name in base["models"]:
            continue
        if f"{name}.ydr" not in streamed and f"{name}.yft" not in streamed:
            out.append(("WEAPON-MODEL", *at(rel, m["modelName"]), f"no {name}.ydr is streamed, so this model is invisible", f"add stream/{name}.ydr"))
        txd = (m.get("txdName") or "").lower()
        if txd and f"{txd}.ytd" not in streamed and txd not in base["models"] and txd != name:
            out.append(("WEAPON-MODEL", *at(rel, m["modelName"]), f"its texture dictionary {txd}.ytd is not streamed", f"add stream/{txd}.ytd", "warning"))

    comps = {c["Name"].upper(): (rel, c) for rel, _, t in by.get("CWeaponComponentInfoBlob", []) for c in t.get("Infos", []) if c.get("Name")}
    items = [(rel, ty, i) for rel, ty, t in by.get("CWeaponInfoBlob", []) for g in t.get("Infos", []) for i in g.get("Infos", []) if i.get("Name")]
    ammo = {i["Name"].upper() for _, _, i in items if i["_type"] != "CWeaponInfo"}
    weapons = {i["Name"].upper(): (rel, ty, i) for rel, ty, i in items if i["_type"] == "CWeaponInfo"}
    slots = {}
    for rel, _, t in by.get("CWeaponInfoBlob", []):
        for s in [*t.get("SlotNavigateOrder", []), t.get("SlotBestOrder", {})]:
            for e in s.get("WeaponSlots", []):
                slots.setdefault(e.get("Entry", ""), []).append(e.get("OrderNumber", 0))
    anims: dict[str, set] = {}
    for _, _, t in by.get("CWeaponAnimationsSets", []):
        for key, s in t.get("WeaponAnimationsSets", {}).items():
            for w in s.get("WeaponAnimations", {}):
                anims.setdefault(w.upper(), set()).add(key)
    drawn = {w.upper() for _, _, t in by.get("CPedModelInfo__PersonalityDataList", []) for s in t.get("MovementModeUnholsterData", [])
             for c in s.get("UnholsterClips", []) for w in c.get("Weapons", [])}
    names = _texts(res)
    attached = set()
    for name, (rel, ty, info) in weapons.items():
        where = at(rel, info["Name"])
        vanilla = base["weapons"].get(name)
        if vanilla and ty == "WEAPONINFO_FILE":
            out.append(("WEAPON-VANILLA", *where, f"{name} is the game's own weapon", "use a name of your own, or change the vanilla weapon with `fivemforge weapon patch`: a WEAPONINFO_FILE_PATCH with the whole item", "warning"))
        if not name.startswith("WEAPON_") and not name.startswith("VEHICLE_WEAPON_"):
            out.append(("WEAPON-NAME", *where, f"{info['Name']} does not start with WEAPON_, so inventories and frameworks do not treat it as a weapon", f"WEAPON_{name}", "warning"))
        carried = "CarriedInHand" in info.get("WeaponFlags", "").split()
        model = info.get("Model", "").lower()
        if carried and model and model not in models and model not in base["models"]:
            out.append(("WEAPON-MODEL", *where, f"model {info['Model']} has no entry in weaponarchetypes.meta", "add it to the InitDatas, declared as WEAPON_METADATA_FILE"))
        a = info.get("AmmoInfo", "").upper()
        if a and a not in ammo and a not in base["ammo"]:
            out.append(("WEAPON-LINK", *where, f"{name} uses the ammo type {info['AmmoInfo']}, which nothing defines", "use a vanilla one such as AMMO_RIFLE, or define it in the first Infos item"))
        slot = info.get("Slot", "")
        if carried and not vanilla and slot not in slots and slot not in base["names"]["slots"]:
            out.append(("WEAPON-LINK", *where, f"slot {slot or '(none)'} is missing from SlotNavigateOrder and SlotBestOrder, so the weapon cannot be selected", "add the slot to all three lists"))
        if carried and not vanilla and name not in anims:
            out.append(("WEAPON-ANIM", *where, f"{name} is in no weaponanimations.meta: the ped holds and fires it without animation", "fivemforge weapon new writes all sets of a base weapon"))
        elif carried and not vanilla:
            if "Default" not in anims[name]:
                out.append(("WEAPON-ANIM", *where, f"{name} has no Default animation set", "copy the set of the weapon it is based on"))
            if not any(k.startswith("FirstPerson") for k in anims[name]):
                out.append(("WEAPON-ANIM", *where, f"{name} has no FirstPerson animation sets: the first person view is broken", "copy the FirstPerson sets of the base weapon", "warning"))
        if carried and not vanilla and name not in drawn and "Thrown" not in info.get("WeaponFlags", "").split() and info.get("Group") in ("GROUP_PISTOL", "GROUP_RIFLE", "GROUP_SMG", "GROUP_SHOTGUN"):
            out.append(("WEAPON-ANIM", *where, f"{name} is in no pedpersonality.meta: it is drawn without animation", "add it to the unholster groups of its base weapon", "info"))
        label = info.get("HumanNameHash", "")
        if carried and not vanilla and label and label.upper() not in names and not label.upper().startswith("WT_INVALID") and names is not None and label not in _vanilla_labels():
            out.append(("WEAPON-NAME", *where, f"{label} has no text, so the weapon wheel shows NULL", f"AddTextEntry('{label}', 'Name') in a client script", "info"))
        points = info.get("AttachPoints", [])
        if len(points) > 7:
            out.append(("WEAPON-LIMIT", *where, f"{name} has {len(points)} attach points; the game reads 7", "remove some"))
        for p in points:
            rows = p.get("Components", [])
            if len(rows) > 12:
                out.append(("WEAPON-LIMIT", *where, f"{p.get('AttachBone')} of {name} has {len(rows)} components; the game reads 12", "remove some"))
            for c in rows:
                key = c.get("Name", "").upper()
                attached.add(key)
                if key not in comps and key not in base["components"]:
                    out.append(("WEAPON-LINK", *at(rel, c.get("Name", "")), f"component {c.get('Name')} is not defined", "define it in weaponcomponents.meta, declared as WEAPONCOMPONENTSINFO_FILE"))
        if stats.get(info, "Damage") > 0 and stats.get(info, "FireType") == "INSTANT_HIT" and stats.get(info, "TimeBetweenShots") <= 0:
            out.append(("WEAPON-LINK", *where, f"{name} has no TimeBetweenShots", "seconds between two shots, for example 0.1", "warning"))
    for key, (rel, c) in comps.items():
        m = c.get("Model", "").lower()
        if m and m not in models and m not in base["models"]:
            out.append(("WEAPON-MODEL", *at(rel, c["Model"]), f"component model {c['Model']} has no entry in weaponarchetypes.meta", "add it to the InitDatas"))
        if weapons and key not in attached and key not in base["components"]:
            out.append(("WEAPON-LINK", *at(rel, c["Name"]), f"{c['Name']} is on no weapon", "list it in the weapon's AttachPoints", "info"))
    return out


def _texts(res: Resource) -> set[str]:
    out = set()
    for f in res.files:
        if f.endswith(".lua"):
            text = read_text(res.path / f)
            if "AddTextEntry" in text:
                out |= {x.upper() for x in re.findall(r"['\"`]([A-Za-z]\w+)['\"`]", text)}
    return out


def _vanilla_labels() -> set[str]:
    return {w["info"].get("HumanNameHash") for w in _base()["weapons"].values()}


def across(resources: list[Resource], seen: dict[str, dict], enhanced: bool) -> list[tuple]:
    """Clashes between resources: (resource, rule, file, line, message, fix)."""
    out, first, blobs = [], {}, {}
    files = parts = 0
    for r in resources:
        for rel, _, ty, tree in seen.get(r.name, {"trees": []})["trees"]:
            if tree["_root"] == "CWeaponInfoBlob":
                files += 1
                blob = tree.get("Name", "")
                if blob in blobs and blobs[blob] != (r.name, rel):
                    out.append((r.name, "WEAPON-DOUBLE", rel, _line(r, rel, f"<Name>{blob}</Name>"), f"the blob name {blob!r} is also used by {blobs[blob][0]}/{blobs[blob][1]}",
                                "give every weapons.meta its own <Name> at the end of the file"))
                blobs.setdefault(blob, (r.name, rel))
                rows = [(i.get("Name", "").upper(), "weapon") for g in tree.get("Infos", []) for i in g.get("Infos", []) if ty == "WEAPONINFO_FILE"]
            elif tree["_root"] == "CWeaponComponentInfoBlob":
                rows = [(c.get("Name", "").upper(), "component") for c in tree.get("Infos", [])]
                parts += len(rows)
            else:
                continue
            for name, kind in rows:
                if name and name in first and first[name] != (r.name, rel):
                    out.append((r.name, "WEAPON-DOUBLE", rel, _line(r, rel, name), f"{kind} {name} is also defined by {first[name][0]}/{first[name][1]}", "keep one of them"))
                first.setdefault(name, (r.name, rel))
    last = resources[-1].name if resources else ""
    if enhanced and parts > ENHANCED_FREE_COMPONENTS:
        out.append((last, "WEAPON-LIMIT", "", 0, f"the server adds {parts} weapon components; FiveM Enhanced crashed above {ENHANCED_FREE_COMPONENTS} added ones in reports",
                    "reuse vanilla components where possible and test on Enhanced"))
    if enhanced and files > ENHANCED_FILES:
        out.append((last, "WEAPON-LIMIT", "", 0, f"{files} separate weapons.meta files; FiveM Enhanced crashed at about 11 in reports", "merge them: fivemforge weapon merge"))
    if not enhanced and len(blobs) > LEGACY_BLOBS // 2:
        out.append((last, "WEAPON-LIMIT", "", 0, f"{len(blobs)} weapon info files; the game holds {LEGACY_BLOBS} with its own", "merge them: fivemforge weapon merge"))
    return out


def weight(ydr: Path, rel: str, files: dict[str, Path], model: str, triangles: int) -> list[tuple]:
    """A weapon model and its dictionaries against the game's own."""
    def mib(f: Path) -> float:
        head = rage.header(f)
        return (head.get("virtual", 0) + head.get("physical", 0)) / 1048576
    found = [(rel, budgets.judge("weapon", "triangles", triangles) or budgets.judge("weapon", "mib", mib(ydr)), "fewer triangles, or lower levels of detail")]
    for name, kind in ((f"{model}.ytd", "weapon_textures"), (f"{model}+hi.ytd", "weapon_close_textures")):
        if name in files:
            f = files[name]
            try:
                side = max((max(t.width, t.height) for t in rsc.textures(f)), default=0)
            except ForgeError:                               # escrowed or damaged: other rules say so
                continue
            found.append((f"{rel.rsplit('/', 1)[0]}/{f.name}", budgets.judge(kind, "side", side) or budgets.judge(kind, "mib", mib(f)),
                          "fivemforge asset optimize <resource> --max 1024"))
    return [("WEAPON-HEAVY", file, 0, over[1], fix, over[0]) for file, over, fix in found if over]


def models(path: Path) -> tuple[list[dict], list[tuple]]:
    """The streamed models against the metadata; needs the converter. ([facts per model], findings)."""
    from .model import ATTACH, facts
    from .pack import Pack
    p, rows, out = Pack.open(path), [], []
    base, files = _base(), {f.name.lower(): f for f in (path / "stream").rglob("*") if f.is_file()} if (path / "stream").is_dir() else {}
    comps = {**base["components"], **p.components()}

    def read(model: str) -> dict | None:
        f = files.get(f"{model}.ydr")
        if not f:
            return None
        d = facts(f)
        rel = f.relative_to(path).as_posix()
        out.extend(weight(f, rel, files, model, d["triangles"]))
        rows.append({"model": model, "size": [round(b - a, 3) for a, b in zip(d["min"], d["max"])], "triangles": d["triangles"], "bones": len(d["bones"])})
        if d["textures"]:
            ytd = files.get(f"{model}.ytd")
            if not ytd:
                out.append(("WEAPON-MODEL", rel, 0, f"it uses {', '.join(d['textures'][:4])} but there is no {model}.ytd", f"add stream/{model}.ytd or embed the textures", "warning"))
            else:
                have = _dictionary(ytd)
                lost = [t for t in d["textures"] if t not in have]
                if lost:
                    out.append(("WEAPON-MODEL", rel, 0, f"textures missing from {ytd.name}: {', '.join(lost[:6])}", "add them; vanilla detail and decal textures may live elsewhere", "warning"))
        return d
    for name, info in p.weapons().items():
        d = read(info.get("Model", "").lower())
        if not d:
            continue
        bones = {b.lower() for b in d["bones"]}
        rel = f"stream/{info['Model'].lower()}.ydr"
        if "gun_gripr" not in bones:
            out.append(("WEAPON-BONE", rel, 0, "no Gun_GripR bone: the hand does not find the weapon", "convert it with fivemforge weapon new --model, which adds the base weapon's skeleton"))
        if stats.get(info, "FireType") != "MELEE" and info.get("Group") != "GROUP_THROWN" and "gun_muzzle" not in bones:
            out.append(("WEAPON-BONE", rel, 0, "no Gun_Muzzle bone: muzzle flash and tracers start at the wrong place", "add the bone at the end of the barrel"))
        for pt in info.get("AttachPoints", []):
            if pt.get("AttachBone", "").lower() not in bones and any(comps.get(c["Name"].upper(), {}).get("Model") for c in pt.get("Components", [])):
                out.append(("WEAPON-BONE", rel, 0, f"attach point {pt.get('AttachBone')} is no bone of the model", "add the bone or remove the attach point"))
    for c in p.components().values():
        d = read(c.get("Model", "").lower()) if c.get("Model") else None
        if d and c.get("AttachBone") and c["AttachBone"].lower() not in {b.lower() for b in d["bones"]}:
            out.append(("WEAPON-BONE", f"stream/{c['Model'].lower()}.ydr", 0, f"the component attaches by {c['AttachBone']}, which its model does not have",
                        f"attachments have one root bone: {', '.join(ATTACH.values())}"))
    return rows, out


def _dictionary(ytd: Path) -> set[str]:
    import tempfile
    from .. import rage
    with tempfile.TemporaryDirectory(prefix="forge-weapon-") as td:
        x = Path(td) / f"{ytd.stem}.ytd.xml"
        rage.to_xml(ytd, x)
        return {n.lower() for n in re.findall(r"<Item>\s*<Name>([^<]+)</Name>", read_text(x))}
