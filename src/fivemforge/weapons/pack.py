"""A weapon resource on disk: its metadata files as trees, its names, its models. Reading, merging into it, writing it.

    p = Pack.open(folder)                  # an existing resource, whatever its files are called
    p.merge(new["trees"], new["texts"])    # into weapons.meta and its sisters
    p.save()
"""
from __future__ import annotations

import re
from pathlib import Path

from ..resources import Resource, is_resource
from ..util import ForgeError, load_json, read_text, save_json, write_text
from . import schema

# root element -> (data_file type, file the forge writes). The order is the order in the manifest.
FILES = {"CWeaponComponentInfoBlob": ("WEAPONCOMPONENTSINFO_FILE", "data/weaponcomponents.meta"),
         "CWeaponModelInfo__InitDataList": ("WEAPON_METADATA_FILE", "data/weaponarchetypes.meta"),
         "CWeaponAnimationsSets": ("WEAPON_ANIMATIONS_FILE", "data/weaponanimations.meta"),
         "CPedModelInfo__PersonalityDataList": ("PED_PERSONALITY_FILE", "data/pedpersonality.meta"),
         "CPickupDataManager": ("DLC_WEAPON_PICKUPS", "data/pickups.meta"),
         "CPedInventoryLoadOutManager": ("LOADOUTS_FILE", "data/loadouts.meta"),
         "WeaponShopItemArray": ("WEAPON_SHOP_INFO_METADATA_FILE", "data/shop_weapon.meta"),
         "CWeaponInfoBlob": ("WEAPONINFO_FILE", "data/weapons.meta")}
TYPES = {ty: root for root, (ty, _) in FILES.items()}
TYPES["WEAPONINFO_FILE_PATCH"] = "CWeaponInfoBlob"
NAMES = "client/names.lua"


def data_files(res: Resource) -> list[dict]:
    """[{type, pattern, line, files}] for every data_file line that carries weapon metadata."""
    m, out = res.manifest, []
    for e in m.meta.get("data_file", []):
        if e.value in TYPES and isinstance(e.extra, str):
            out.append({"type": e.value, "pattern": e.extra, "line": e.line, "files": res.expand(e.extra)})
    return out


class Pack:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.name = self.path.resolve().name
        self.trees: dict[str, dict] = {}      # root -> the tree changes go into
        self.files: dict[str, str] = {}       # root -> its file
        self.others: list[tuple[str, dict]] = []   # further files of the same kind: read, never written
        self.texts: dict[str, str] = {}
        self.written: list[str] = []

    @classmethod
    def open(cls, path: Path) -> "Pack":
        path = Path(path)
        if not is_resource(path):
            raise ForgeError(f"{path} is not a resource", "a weapon resource is a folder with fxmanifest.lua; create one with fivemforge weapon new",
                             next="fivemforge weapon new --help")
        p, res = cls(path), Resource(path)
        for row in data_files(res):
            for rel in row["files"]:
                tree, problems = schema.read(read_text(path / rel))
                if tree is None:
                    raise ForgeError(f"{rel}: {problems[0][2]}", f"line {problems[0][0]}: fix the file first", next=f'fivemforge weapon check "{path}"')
                root = tree["_root"]
                if root in p.trees:
                    p.others.append((rel, tree))
                else:
                    p.trees[root], p.files[root] = tree, rel
        if (path / NAMES).is_file():
            p.texts = dict(re.findall(r"^AddTextEntry\('([^']+)', '((?:[^'\\]|\\.)*)'\)", read_text(path / NAMES), re.M))
            p.texts = {k: v.replace("\\'", "'").replace("\\\\", "\\") for k, v in p.texts.items()}
        return p

    def all(self, root: str) -> list[dict]:
        return [t for r, t in self.trees.items() if r == root] + [t for _, t in self.others if t["_root"] == root]

    def weapons(self) -> dict[str, dict]:
        """{WEAPON_X: its CWeaponInfo tree}"""
        return {i["Name"].upper(): i for t in self.all("CWeaponInfoBlob") for g in t.get("Infos", []) for i in g.get("Infos", [])
                if i["_type"] == "CWeaponInfo" and i.get("Name")}

    def ammo(self) -> dict[str, dict]:
        return {i["Name"].upper(): i for t in self.all("CWeaponInfoBlob") for g in t.get("Infos", []) for i in g.get("Infos", []) if i["_type"] != "CWeaponInfo" and i.get("Name")}

    def components(self) -> dict[str, dict]:
        return {c["Name"].upper(): c for t in self.all("CWeaponComponentInfoBlob") for c in t.get("Infos", []) if c.get("Name")}

    def owner(self, weapon: str) -> str:
        """The file a weapon is written in."""
        for root, rel in self.files.items():
            if root == "CWeaponInfoBlob" and any(i.get("Name", "").upper() == weapon for g in self.trees[root].get("Infos", []) for i in g.get("Infos", [])):
                return rel
        return next((rel for rel, t in self.others if t["_root"] == "CWeaponInfoBlob"
                     and any(i.get("Name", "").upper() == weapon for g in t.get("Infos", []) for i in g.get("Infos", []))), "")

    def pick(self, weapon: str | None) -> str:
        """The weapon a command is about: the only one, or the one named."""
        have = self.weapons()
        if not have:
            raise ForgeError(f"{self.name} defines no weapon", "its manifest needs data_file 'WEAPONINFO_FILE' 'data/weapons.meta'", next=f'fivemforge weapon check "{self.path}"')
        if weapon:
            key = weapon.upper() if weapon.upper().startswith("WEAPON_") else "WEAPON_" + weapon.upper()
            if key not in have:
                raise ForgeError(f"{self.name} has no {key}", f"it has {', '.join(sorted(have))}")
            return key
        if len(have) > 1:
            raise ForgeError(f"{self.name} has {len(have)} weapons", f"add --weapon with one of {', '.join(sorted(have)[:20])}")
        return next(iter(have))

    # ---- changing ----------------------------------------------------------------------------------------------------

    def merge(self, trees: dict[str, dict], texts: dict[str, str] | None = None) -> None:
        for root, new in trees.items():
            tree = self.trees.setdefault(root, {"_root": root})
            self.files.setdefault(root, FILES[root][1])
            MERGE[root](tree, new)
        self.texts.update(texts or {})

    def save(self, roots=None) -> list[str]:
        for root in roots or self.trees:
            write_text(self.path / self.files[root], schema.write(self.trees[root], full=True))
            self.written.append(self.files[root])
        return self.written

    def rewrite(self, weapon: str) -> None:
        """Write the one file a changed weapon is in."""
        rel = self.owner(weapon)
        for tree in [t for r, t in self.trees.items() if self.files[r] == rel] + [t for r, t in self.others if r == rel]:
            write_text(self.path / rel, schema.write(tree, full=True))
            self.written.append(rel)

    def save_names(self) -> None:
        write_text(self.path / NAMES, names_lua(self.texts))
        self.written.append(NAMES)

    def note(self, **values) -> None:
        """What the forge remembers about its own output: the base weapon of each weapon, for `weapon tune`."""
        p = self.path / ".fivemforge.json"
        try:
            own = load_json(p) if p.is_file() else {}
        except ValueError:
            own = {}
        own.setdefault("weapon_base", {}).update(values)
        save_json(p, own, indent=2)

    def bases(self) -> dict:
        try:
            return load_json(self.path / ".fivemforge.json").get("weapon_base", {})
        except (OSError, ValueError, AttributeError):
            return {}


def lua_string(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ") + "'"


def names_lua(texts: dict[str, str]) -> str:
    return "-- Names in the weapon wheel and the kill feed.\n" + "\n".join(f"AddTextEntry({lua_string(k)}, {lua_string(v)})" for k, v in texts.items()) + "\n"


def manifest(title: str, roots, client: list[str], server: list[str] = (), description: str = "") -> str:
    """fxmanifest.lua for a weapon resource: every metadata file listed for download and declared once."""
    used = [r for r in FILES if r in roots]
    lines = ["fx_version 'cerulean'", "game 'gta5'", "", f"name {lua_string(title)}", f"description {lua_string(description or title)}", "version '1.0.0'", "",
             "files {", "    'data/*.meta',", "}", ""]
    lines += [f"data_file '{FILES[r][0]}' '{FILES[r][1]}'" for r in used]
    lines += ["", "client_scripts {", *(f"    '{c}'," for c in client), "}"]
    if server:
        lines += ["", "server_scripts {", *(f"    '{c}'," for c in server), "}"]
    return "\n".join(lines) + "\n"


def declare(text: str, roots) -> str:
    """A manifest with the missing data_file lines for these roots added."""
    missing = [r for r in FILES if r in roots and not re.search(rf"data_file\s*\(?\s*['\"]{FILES[r][0]}['\"]", text)]
    if not missing:
        return text
    add = "\n".join(f"data_file '{FILES[r][0]}' '{FILES[r][1]}'" for r in missing)
    if not re.search(r"['\"]data/(\*\*/)?\*(\.meta)?['\"]", text):
        add = "files {\n" + "\n".join(f"    '{FILES[r][1]}'," for r in missing) + "\n}\n" + add
    return text.rstrip("\n") + "\n\n" + add + "\n"


# ---- merging trees -------------------------------------------------------------------------------------------------------

def _named(rows: list, new: list, key: str = "Name") -> None:
    """Append items; one with a known name replaces the old one."""
    index = {r.get(key, "").upper(): i for i, r in enumerate(rows)}
    for r in new:
        at = index.get(r.get(key, "").upper())
        if at is None or not r.get(key):
            rows.append(r)
        else:
            rows[at] = r


def _blob(tree: dict, new: dict) -> None:
    nav = tree.setdefault("SlotNavigateOrder", [])
    while len(nav) < 2:
        nav.append({})
    for mine, his in [*zip(nav, new.get("SlotNavigateOrder", [])), (tree.setdefault("SlotBestOrder", {}), new.get("SlotBestOrder", {}))]:
        _named(mine.setdefault("WeaponSlots", []), his.get("WeaponSlots", []), "Entry")
    for f in ("TintSpecValues", "FiringPatternAliases", "UpperBodyFixupExpressionData", "AimingInfos", "VehicleWeaponInfos"):
        if new.get(f):
            _named(tree.setdefault(f, []), new[f])
    groups = tree.setdefault("Infos", [])
    while len(groups) < 4:
        groups.append({})
    for mine, his in zip(groups, new.get("Infos", [])):
        if his.get("Infos"):
            _named(mine.setdefault("Infos", []), his["Infos"])
    tree.setdefault("Name", new.get("Name", ""))


def _components(tree: dict, new: dict) -> None:
    for f in ("Data", "Infos"):
        if new.get(f):
            _named(tree.setdefault(f, []), new[f])
    tree.setdefault("InfoBlobName", new.get("InfoBlobName", ""))


def _anims(tree: dict, new: dict) -> None:
    sets = tree.setdefault("WeaponAnimationsSets", {})
    for key, s in new["WeaponAnimationsSets"].items():
        mine = sets.setdefault(key, {k: v for k, v in s.items() if k != "WeaponAnimations"})
        mine.setdefault("WeaponAnimations", {}).update(s.get("WeaponAnimations", {}))


def _people(tree: dict, new: dict) -> None:
    states = tree.setdefault("MovementModeUnholsterData", [])
    for s in new.get("MovementModeUnholsterData", []):
        mine = next((x for x in states if x.get("Name", "").upper() == s["Name"].upper()), None)
        if mine is None:
            mine = {"Name": s["Name"], "UnholsterClips": []}
            states.append(mine)
        for c in s.get("UnholsterClips", []):
            same = next((x for x in mine["UnholsterClips"] if x.get("Clip", "").lower() == c.get("Clip", "").lower()), None)
            if same:
                same["Weapons"] = list(dict.fromkeys([*same.get("Weapons", []), *c.get("Weapons", [])]))
            else:
                mine["UnholsterClips"].append(c)
    modes = tree.setdefault("MovementModes", [])
    for m in new.get("MovementModes", []):
        mine = next((x for x in modes if x.get("Name", "").upper() == m["Name"].upper()), None)
        if mine is None:
            modes.append(m)
            continue
        pairs = mine.setdefault("MovementModes", [])
        while len(pairs) < 2:
            pairs.append([])
        for have, add in zip(pairs, m.get("MovementModes", [])):
            names = {w.upper() for r in add for w in r.get("Weapons", [])}
            for r in have:  # an entry of the same weapon is replaced, not doubled
                r["Weapons"] = [w for w in r.get("Weapons", []) if w.upper() not in names]
            have[:] = [r for r in have if r["Weapons"]] + add


def _rows(*keys: tuple[str, str]):
    def merge(tree: dict, new: dict) -> None:
        for field, key in keys:
            if new.get(field):
                _named(tree.setdefault(field, []), new[field], key)
        if new.get("nameHash"):
            tree.setdefault("nameHash", new["nameHash"])
    return merge


MERGE = {"CWeaponInfoBlob": _blob, "CWeaponComponentInfoBlob": _components, "CWeaponAnimationsSets": _anims, "CPedModelInfo__PersonalityDataList": _people,
         "CWeaponModelInfo__InitDataList": _rows(("InitDatas", "modelName")),
         "CPickupDataManager": _rows(("pickupData", "Name"), ("actionData", "Name"), ("rewardData", "Name")),
         "CPedInventoryLoadOutManager": _rows(("LoadOuts", "Name")), "WeaponShopItemArray": _rows(("weaponShopItems", "nameHash"))}
