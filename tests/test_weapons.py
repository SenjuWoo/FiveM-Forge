"""weapon: new, show, tune, patch, part, merge, check and the WEAPON-* rules."""
import json
import re
import struct
import unittest
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

from support import FIXTURES, Temp, needs, run

from fivemforge import luaparse, rage
from fivemforge.util import ForgeError
from fivemforge.weapons import build, model, register, schema, stats, table
from fivemforge.weapons.pack import Pack

OX = """return {
\tWeapons = {
\t\t['WEAPON_CARBINERIFLE'] = {
\t\t\tlabel = 'Carbine Rifle',
\t\t\tweight = 3100,
\t\t\tdurability = 0.05,
\t\t\tammoname = 'ammo-custom',
\t\t},
\t},

\tComponents = {
\t},

\tAmmo = {
\t},
}
"""


def png(width: int, height: int, pixel) -> bytes:
    raw = b"".join(b"\0" + b"".join(bytes(pixel(x, y)) for x in range(width)) for y in range(height))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def box(lo, hi):
    """24 vertices with normals and UVs, 12 triangles, counter-clockwise from outside."""
    pos, nor, uv, idx = [], [], [], []
    for axis in range(3):
        for side in (0, 1):
            a, b = (axis + 1) % 3, (axis + 2) % 3
            base = len(pos)
            for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                p = [0.0] * 3
                p[axis], p[a], p[b] = (hi if side else lo)[axis], (hi if u else lo)[a], (hi if v else lo)[b]
                n = [0.0] * 3
                n[axis] = 1.0 if side else -1.0
                pos.append(p)
                nor.append(n)
                uv.append((u, v))
            idx += [base + i for i in ((0, 1, 2, 0, 2, 3) if side else (0, 2, 1, 0, 3, 2))]
    return pos, nor, uv, idx


def glb(path: Path, parts: dict, points: dict | None = None, textured: bool = True, bump: tuple | None = None) -> Path:
    """A small model file: {node name: [(lo, hi), ...]} boxes in glTF axes (Y up), empties from `points`, a normal map of one colour from `bump`."""
    blob, views, accessors, meshes, nodes = b"", [], [], [], []

    def add(data: bytes, **extra):
        nonlocal blob
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)})
        blob += data + b"\0" * (-len(data) % 4)
        if extra:
            accessors.append({"bufferView": len(views) - 1, **extra})
            return len(accessors) - 1
        return len(views) - 1
    for name, boxes in parts.items():
        pos, nor, uv, idx = [], [], [], []
        for lo, hi in boxes:
            p, n, t, i = box(lo, hi)
            idx += [k + len(pos) for k in i]
            pos, nor, uv = pos + p, nor + n, uv + t
        attrs = {
            "POSITION": add(b"".join(struct.pack("<3f", *p) for p in pos), componentType=5126, count=len(pos), type="VEC3",
                            min=[min(p[k] for p in pos) for k in range(3)], max=[max(p[k] for p in pos) for k in range(3)]),
            "NORMAL": add(b"".join(struct.pack("<3f", *p) for p in nor), componentType=5126, count=len(nor), type="VEC3"),
            "TEXCOORD_0": add(b"".join(struct.pack("<2f", *p) for p in uv), componentType=5126, count=len(uv), type="VEC2")}
        meshes.append({"name": name, "primitives": [{"attributes": attrs, "indices": add(struct.pack(f"<{len(idx)}H", *idx), componentType=5123, count=len(idx), type="SCALAR"),
                                                     "material": 0}]})
        nodes.append({"name": name, "mesh": len(meshes) - 1})
    for name, at in (points or {}).items():
        nodes.append({"name": name, "translation": at})
    material = {"name": "steel", "pbrMetallicRoughness": {"metallicFactor": 0.8, "roughnessFactor": 0.4}}
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes, "materials": [material]}
    if textured:
        image = add(png(64, 64, lambda x, y: (200, 40, 40) if (x // 8 + y // 8) % 2 else (60, 60, 70)))
        doc.update(images=[{"bufferView": image, "mimeType": "image/png", "name": "paint"}], textures=[{"source": 0}])
        material["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
    if bump:
        doc["images"].append({"bufferView": add(png(64, 64, lambda x, y: bump)), "mimeType": "image/png", "name": "bump"})
        doc["textures"].append({"source": 1})
        material["normalTexture"] = {"index": 1}
    doc.update(bufferViews=views, accessors=accessors, buffers=[{"byteLength": len(blob)}])
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(blob)) + struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(blob), b"BIN\0") + blob)
    return path


# a pistol that points along -Z in glTF, which is +Y in Blender: thin barrel in front, grip below the back, separate magazine
GUN = {"slide": [((-0.012, 0.0, -0.12), (0.012, 0.03, 0.02)), ((-0.014, -0.01, 0.02), (0.014, 0.032, 0.09))],
       "grip": [((-0.012, -0.10, 0.04), (0.012, 0.0, 0.085))], "magazine_01": [((-0.008, -0.12, 0.045), (0.008, -0.02, 0.08))]}


class Facts(unittest.TestCase):
    def test_every_base_weapon_makes_a_clean_resource(self):
        t = table.bundled()
        made = 0
        for name, w in t["weapons"].items():
            if not table.usable(w) or not w["anims"]:
                continue
            new = build.make(t, name, "WEAPON_FORGETEST", "Test")
            for root, tree in new["trees"].items():
                text = schema.write({"_root": root, **tree}, full=True)
                back, problems = schema.read(text)
                self.assertEqual(problems, [], f"{name} {root}")
                self.assertEqual(schema.write(back, full=True), text, f"{name} {root}")
            made += 1
        self.assertGreater(made, 90)

    def test_names(self):
        self.assertEqual(build.weapon_name("my gun-2"), "WEAPON_MY_GUN_2")
        self.assertEqual(build.weapon_name("weapon_x1"), "WEAPON_X1")
        for bad in ("", "!!", "a" * 60):
            with self.assertRaises(ForgeError):
                build.weapon_name(bad)

    def test_find(self):
        t = table.bundled()
        self.assertEqual(table.find("carbine rifle", t), "WEAPON_CARBINERIFLE")
        with self.assertRaises(ForgeError) as e:
            table.find("sniper", t)
        self.assertIn("SNIPER", str(e.exception) + str(e.exception.fix))

    def test_fight_numbers(self):
        info = {"FireType": "INSTANT_HIT", "Damage": 34, "TimeBetweenShots": 0.1, "WeaponRange": 100, "DamageFallOffRangeMin": 20, "DamageFallOffRangeMax": 60, "DamageFallOffModifier": 0.5}
        rows = stats.fight(info)
        self.assertEqual(rows["5 m"], {"damage": 34, "shots": 3, "shots_with_100_armour": 6, "seconds": 0.2})
        self.assertAlmostEqual(stats.damage_at(info, 40), 25.5)
        self.assertEqual(stats.damage_at(info, 101), 0)

    def test_moved_bones(self):
        bones = table.bundled()["skeletons"]["w_ar_carbinerifle"]["bones"]
        before = model.world(bones)
        after = model.world(model.moved(bones, {"gun_muzzle": [0.5, 0.01, 0.03]}))
        for a, b in zip(after["Gun_Muzzle"][0], (0.5, 0.01, 0.03)):
            self.assertAlmostEqual(a, b, places=4)
        for a, b in zip(after["WAPSupp"][0], before["WAPSupp"][0]):
            self.assertAlmostEqual(a, b, places=4)


class Weapon(Temp):
    def make(self, *extra, name="WEAPON_VIPER", like="WEAPON_CARBINERIFLE", code=0):
        return run("weapon", "new", name, "--like", like, "--out", self.dir, *extra, code=code)


class New(Weapon):
    def test_full_set_passes_check(self):
        d = self.make("--label", "Viper's AR", "--set", "damage=36,rpm=600,clip=25", "--climb", "0.3", "--extra", "pickup,loadout,shop")
        self.assertEqual((d["damage"], d["rpm"], d["clip"]), (36, 600, 25))
        folder = self.dir / "weapon_viper"
        self.assertEqual(run("check", folder, code=0)["findings"], [])
        self.assertEqual(run("weapon", "check", folder, code=0)["findings"], [])
        for lua in folder.rglob("*.lua"):
            luaparse.parse(lua.read_text(encoding="utf-8"))
        for entry in d["register"].values():
            luaparse.parse("return {" + entry + "}")
        t = ET.parse(folder / "data/weapons.meta").getroot()
        self.assertEqual(len(t.findall("Infos/Item")), 4)
        info = t.find("Infos/Item[2]/Infos/Item")
        self.assertEqual((info.findtext("Name"), float(info.find("Damage").get("value")), info.findtext("HumanNameHash")), ("WEAPON_VIPER", 36, "WT_VIPER"))
        self.assertAlmostEqual(float(info.find("TimeBetweenShots").get("value")), 0.1)
        clip = ET.parse(folder / "data/weaponcomponents.meta").getroot().find("Infos/Item")
        self.assertEqual((clip.findtext("Name"), clip.find("ClipSize").get("value")), ("COMPONENT_VIPER_CLIP_01", "25"))
        names = (folder / "client/names.lua").read_text(encoding="utf-8")
        self.assertIn("AddTextEntry('WT_VIPER', 'Viper\\'s AR')", names)
        keys = {x.get("key") for x in ET.parse(folder / "data/weaponanimations.meta").getroot().findall("WeaponAnimationsSets/Item")}
        self.assertTrue({"Default", "FirstPerson"} <= keys and not any("Michael" in k for k in keys), keys)

    def test_melee_throwable_and_launcher(self):
        for name, like in (("WEAPON_KATANA", "WEAPON_MACHETE"), ("WEAPON_ROCK", "WEAPON_GRENADE"), ("WEAPON_TUBE", "WEAPON_RPG")):
            d = self.make("--ammo", "own" if like != "WEAPON_MACHETE" else "shared", name=name, like=like)
            self.assertEqual(run("weapon", "check", d["path"], code=0)["findings"], [], name)
        own = Pack.open(self.dir / "weapon_rock")
        self.assertEqual(own.weapons()["WEAPON_ROCK"]["AmmoInfo"], "AMMO_ROCK")
        self.assertIn("AMMO_ROCK", own.ammo())
        self.assertIn("throwable = true", next(iter(d["register"].values())) if "ROCK" in d["weapon"] else register.ox_weapon("WEAPON_ROCK", "Rock", own.weapons()["WEAPON_ROCK"]))

    def test_where_melee_damage_comes_from(self):
        """Every melee weapon was listed with 0.0 health per hit, and --set damage was taken without a word."""
        rows = {r["weapon"]: r["damage"] for r in run("weapon", "list", "melee", "--full", code=0)["weapons"]}
        self.assertEqual((rows["WEAPON_BAT"], rows["WEAPON_STONE_HATCHET"]), (75, 225))
        self.assertEqual(run("weapon", "show", "WEAPON_KNUCKLE", code=0)["damage"], 20)
        d = run("weapon", "show", "WEAPON_BAT", code=0)
        self.assertEqual(d["to_kill"], {"without armour": {"damage": 75, "hits": 2}})
        self.assertIn("damages.meta", d["note"])
        self.assertNotIn("rpm", d["values"])
        d = self.make("--set", "damage=40", name="WEAPON_MACE", like="WEAPON_BAT")
        self.assertIn("--set melee=0.5", " ".join(d["notes"]))
        d = run("weapon", "tune", d["path"], "--set", "melee=0.4", code=0)
        self.assertEqual(d["to_kill"]["after"], {"without armour": {"damage": 30, "hits": 4}})
        self.assertNotIn("note", d)

    def test_check_takes_a_folder_with_several(self):
        """The guide sends people to `weapon check <resources folder>`, which answered: not a resource."""
        for name in ("WEAPON_ONE", "WEAPON_TWO"):
            self.make("--name", name.lower(), name=name)
        self.resource("other", {"client.lua": "print('no weapon')\n"})
        r = run("weapon", "check", self.dir, code=0)
        self.assertEqual((r["resources"], set(r["weapons"])), (["weapon_one", "weapon_two"], {"WEAPON_ONE", "WEAPON_TWO"}))
        meta = self.dir / "weapon_two/data/weapons.meta"
        meta.write_text(meta.read_text("utf-8").replace("WEAPON_TWO", "WEAPON_ONE"), "utf-8")
        found = run("weapon", "check", self.dir, code=1)["findings"]
        self.assertTrue(any("WEAPON_ONE" in f["message"] and f["resource"] == "weapon_two" for f in found), found)
        self.assertIn("no weapon", run("weapon", "check", self.dir / "other", code=2)["error"])

    def test_second_weapon_in_the_same_resource(self):
        self.make("--name", "guns")
        d = self.make("--into", self.dir / "guns", name="WEAPON_ADDER", like="WEAPON_PISTOL")
        self.assertEqual(run("check", self.dir / "guns", code=0)["findings"], [])
        p = Pack.open(self.dir / "guns")
        self.assertEqual(set(p.weapons()), {"WEAPON_VIPER", "WEAPON_ADDER"})
        orders = [e["OrderNumber"] for e in p.trees["CWeaponInfoBlob"]["SlotNavigateOrder"][0]["WeaponSlots"]]
        self.assertEqual(len(orders), 2)
        self.assertIn("WT_VIPER", (self.dir / "guns/client/names.lua").read_text(encoding="utf-8"))
        self.assertEqual(run("weapon", "show", self.dir / "guns", code=2)["fix"].count("WEAPON_"), 2)
        self.assertEqual(run("weapon", "show", self.dir / "guns", "--weapon", "adder", code=0)["like"], "WEAPON_PISTOL")
        self.assertEqual(d["weapon"], "WEAPON_ADDER")

    def test_ox_inventory(self):
        path = self.write("ox_inventory/data/weapons.lua", OX.replace("\n", "\r\n"))
        path.write_bytes(OX.replace("\n", "\r\n").encode())
        d = self.make("--ox", self.dir / "ox_inventory")
        text = path.read_bytes().decode()
        self.assertTrue(d["register"]["ox_inventory"]["changed"])
        self.assertIn("['WEAPON_VIPER'] = {\r\n\t\t\tlabel = 'Viper',\r\n\t\t\tweight = 3100,\r\n\t\t\tdurability = 0.05,\r\n\t\t\tammoname = 'ammo-custom',", text)
        self.assertNotRegex(text, r"[^\r]\n")
        luaparse.parse(text)
        again = register.ox_insert(path, "Weapons", "WEAPON_VIPER", "['WEAPON_VIPER'] = {},")
        self.assertFalse(again["changed"])
        self.assertIn("--icon", d["register"]["image"])

    def test_the_item_gets_its_picture(self):
        self.write("ox_inventory/data/weapons.lua", OX)
        icon = self.write("icon.png", "")
        icon.write_bytes(png(128, 128, lambda x, y: (200, 40, 40)))
        self.make("--ox", self.dir / "ox_inventory", "--icon", icon)
        self.assertEqual((self.dir / "ox_inventory/web/images/WEAPON_VIPER.png").read_bytes(), icon.read_bytes())
        self.assertIn("--ox", run("weapon", "new", "WEAPON_BAZ", "--like", "pistol", "--icon", icon, "--out", self.dir, code=2)["error"])
        text = self.write("no.png", "text")
        new = ("weapon", "new", "WEAPON_BAZ", "--like", "pistol", "--ox", self.dir / "ox_inventory", "--out", self.dir)
        self.assertIn("not a PNG", run(*new, "--icon", text, code=2)["error"])
        self.assertFalse((self.dir / "weapon_baz").exists())

    def test_bad_input(self):
        self.make(like="WEAPON_CARBINERIFLE")
        for argv, needle in (
                (["new", "WEAPON_VIPER", "--like", "pistol", "--out", self.dir], "already exists"),
                (["new", "WEAPON_PISTOL", "--like", "smg", "--out", self.dir], "already exists"),
                (["new", "WEAPON_NEW", "--out", self.dir], "--like"),
                (["new", "WEAPON_NEW", "--like", "ak99", "--out", self.dir], "ak99"),
                (["new", "WEAPON_NEW", "--like", "carbinrifle", "--out", self.dir], "WEAPON_CARBINERIFLE"),
                (["new", "WEAPON_NEW", "--like", "pistol", "--set", "dmg=3", "--out", self.dir], "dmg"),
                (["new", "WEAPON_NEW", "--like", "pistol", "--set", "damage=lots", "--out", self.dir], "number"),
                (["new", "WEAPON_NEW", "--like", "pistol", "--set", "rpm=0", "--out", self.dir], "above 0"),
                (["new", "WEAPON_NEW", "--like", "pistol", "--set", "flags=Zoom", "--out", self.dir], "flag"),
                (["new", "WEAPON_NEW", "--like", "pistol", "--extra", "gift", "--out", self.dir], "gift"),
                (["new", "WEAPON_NEW", "--like", "pistol", "--model", self.dir / "no.glb", "--out", self.dir], "no.glb"),
                (["new", "WEAPON_NEW", "--like", "pistol", "--ox", self.dir, "--out", self.dir / "o"], "weapons.lua"),
                (["tune", self.dir / "weapon_viper"], "nothing to change"), (["tune", self.dir, "--set", "damage=1"], "not a resource"),
                (["show"], "needs"), (["list", "banana"], "banana"), (["merge", self.dir / "weapon_viper"], "two"), (["part", self.dir / "weapon_viper"], "kind"),
                (["bake"], "bake")):
            d = run("weapon", *argv, code=2)
            self.assertIn(needle, d["error"] + d.get("fix", ""), argv)
        self.assertFalse((self.dir / "weapon_new").exists(), "a refused command must not leave files")


class Change(Weapon):
    def test_tune(self):
        self.make("--set", "clip=30")
        folder = self.dir / "weapon_viper"
        d = run("weapon", "tune", folder, "--set", "damage=50", "--set", "rpm=300,clip=10,flags=+Silenced", "--climb", "0.5", "--label", "Viper Two", code=0)
        self.assertIn("before", d["to_kill"])
        info = Pack.open(folder).weapons()["WEAPON_VIPER"]
        self.assertEqual((info["Damage"], info["ClipSize"], round(info["TimeBetweenShots"], 3)), (50, 10, 0.2))
        self.assertIn("Silenced", info["WeaponFlags"].split())
        self.assertEqual(Pack.open(folder).components()["COMPONENT_VIPER_CLIP_01"]["ClipSize"], 10)
        self.assertIn("[`WEAPON_VIPER`] = { 0.5, 0.2 }", (folder / "client/recoil.lua").read_text(encoding="utf-8"))
        self.assertIn("client/recoil.lua", (folder / "fxmanifest.lua").read_text(encoding="utf-8"))
        self.assertIn("Viper Two", (folder / "client/names.lua").read_text(encoding="utf-8"))
        self.assertEqual(run("check", folder, code=0)["findings"], [])
        self.assertIn("already", run("weapon", "tune", folder, "--set", "damage=50", code=0)["changed"])

    def test_patch_holds_the_whole_weapon(self):
        run("weapon", "patch", "pistol", "--set", "damage=15", "--out", self.dir, code=0)
        run("weapon", "patch", "WEAPON_KNIFE", "--set", "damage=20", "--out", self.dir, code=0)
        folder = self.dir / "weapon_balance"
        self.assertEqual(run("check", folder, code=0)["findings"], [])
        mine = Pack.open(folder).weapons()
        self.assertEqual(set(mine), {"WEAPON_PISTOL", "WEAPON_KNIFE"})
        vanilla = table.bundled()["weapons"]["WEAPON_PISTOL"]["info"]
        got = schema.trim(mine["WEAPON_PISTOL"], "CWeaponInfo")
        self.assertEqual({k for k in {*got, *vanilla} if got.get(k) != vanilla.get(k)} - {"HudDamage"}, {"Damage"})
        self.assertIn("WEAPONINFO_FILE_PATCH", (folder / "fxmanifest.lua").read_text(encoding="utf-8"))

    def test_recoil_for_vanilla_guns(self):
        folder = self.dir / "weapon_recoil"
        got = run("weapon", "patch", "guns", "--climb", "0.4", "--out", self.dir, code=0)
        self.assertGreater(got["weapons"], 50)
        run("weapon", "patch", "snipers", "--climb", "1.2", "--out", self.dir, code=0)
        run("weapon", "patch", "minismg", "--climb", "0", "--out", self.dir, code=0)
        lua = (folder / "client/recoil.lua").read_text(encoding="utf-8")
        for row, there in (("[`WEAPON_PISTOL`] = { 0.4, 0.16 }", True), ("[`WEAPON_HEAVYSNIPER`] = { 1.2, 0.48 }", True), ("MINISMG", False), ("GRENADE", False)):
            self.assertEqual(row in lua, there, row)
        self.assertEqual(run("check", folder, code=0)["findings"], [])
        (folder / "tests").mkdir()
        (folder / "tests/recoil_spec.lua").write_text("""
describe('recoil', function()
  it('lifts the view only while such a gun fires', function()
    local sim = Sim.new()
    sim:join('Ann')
    local lift = sim:watch('SetGameplayCamRelativePitch')
    sim:mock('IsPedShooting', true)
    sim:mock('GetSelectedPedWeapon', joaat('WEAPON_UNARMED'))
    sim:advance(2000)
    expect(#lift):is(0)
    sim:mock('GetSelectedPedWeapon', joaat('WEAPON_PISTOL'))
    sim:advance(1000)
    expect(#lift):above(0)
  end)
end)
""", encoding="utf-8")
        self.assertEqual(run("test", folder, code=0)["passed"], 1)
        both = run("weapon", "patch", "WEAPON_PISTOL", "--set", "damage=20", "--climb", "0.3", "--out", self.dir, code=0)
        self.assertIn("climb", both["changed"])
        self.assertEqual(run("check", self.dir / "weapon_balance", code=0)["findings"], [])
        self.assertIn("degrees", run("weapon", "patch", "guns", "--climb", "40", "--out", self.dir, code=2)["error"])

    def test_part_and_merge(self):
        self.make()
        self.make(name="WEAPON_COBRA", like="WEAPON_PISTOL")
        a, b = self.dir / "weapon_viper", self.dir / "weapon_cobra"
        d = run("weapon", "part", a, "clip", "viper_drum", "--set", "clip=75", "--label", "Drum", code=0)
        self.assertEqual((d["component"], d["bone"]), ("COMPONENT_VIPER_DRUM", "WAPClip"))
        luaparse.parse("return {" + next(iter(d["register"].values())) + "}")
        self.assertEqual(run("weapon", "check", a, code=0)["findings"], [])
        self.assertIn("size", run("weapon", "part", a, "clip", "viper_box", code=2)["error"])
        d = run("weapon", "merge", a, b, "--name", "guns", "--out", self.dir, code=0)
        self.assertEqual(d["weapons"], ["WEAPON_COBRA", "WEAPON_VIPER"])
        self.assertEqual(run("check", self.dir / "guns", code=0)["findings"], [])
        merged = Pack.open(self.dir / "guns")
        self.assertIn("COMPONENT_VIPER_DRUM", merged.components())
        self.assertIn("WEAPON_COBRA", merged.trees["CWeaponAnimationsSets"]["WeaponAnimationsSets"]["Default"]["WeaponAnimations"])
        self.assertIn("is in", run("weapon", "merge", a, self.dir / "guns", "--name", "x", "--out", self.dir, code=2)["error"])


class Rules(Weapon):
    def rules(self, folder, *extra):
        return {(f["rule"], f["level"]) for f in run("check", folder, *extra)["findings"]}

    def edit(self, rel, old, new):
        p = self.dir / "weapon_viper" / rel
        text = p.read_text(encoding="utf-8")
        self.assertIn(old, text)
        p.write_text(text.replace(old, new), encoding="utf-8")

    def test_broken_links(self):
        cases = [("data/weapons.meta", "AMMO_RIFLE", "AMMO_NOPE", ("WEAPON-LINK", "error")), ("data/weapons.meta", "COMPONENT_AT_AR_SUPP", "COMPONENT_NOPE", ("WEAPON-LINK", "error")),
                 ("data/weapons.meta", "<Model>W_AR_CARBINERIFLE", "<Model>w_ar_nope", ("WEAPON-MODEL", "error")),
                 ("data/weapons.meta", "<Damage ", "<Dammage ", ("WEAPON-META", "warning")),
                 ("data/weaponanimations.meta", "WEAPON_VIPER", "WEAPON_OTHER", ("WEAPON-ANIM", "error")), ("fxmanifest.lua", "WEAPON_ANIMATIONS_FILE", "WEAPONINFO_FILE", ("WEAPON-FILE", "error")),
                 ("fxmanifest.lua", "    'data/*.meta',\n", "", ("WEAPON-FILE", "error")), ("fxmanifest.lua", "data_file 'WEAPONCOMPONENTSINFO_FILE' 'data/weaponcomponents.meta'\n", "", ("WEAPON-FILE", "error"))]
        for rel, old, new, want in cases:
            self.make("--force", "--set", "clip=20")
            text = (self.dir / "weapon_viper" / rel).read_text(encoding="utf-8")
            old = next((x for x in (old, old.lower(), old.replace("W_AR_CARBINERIFLE", "w_ar_carbinerifle"), old.replace("W_AR_CARBINERIFLE", "W_AR_CarbineRifle")) if x in text), old)
            self.edit(rel, old, new)
            self.assertIn(want, self.rules(self.dir / "weapon_viper"), (rel, old))

    def test_clashes_and_vanilla(self):
        self.make("--name", "a/one")
        self.make("--name", "a/two")
        got = self.rules(self.dir / "a")
        self.assertIn(("WEAPON-DOUBLE", "error"), got)
        run("weapon", "patch", "pistol", "--set", "damage=15", "--out", self.dir / "b", code=0)
        p = self.dir / "b/weapon_balance/fxmanifest.lua"
        p.write_text(p.read_text(encoding="utf-8").replace("WEAPONINFO_FILE_PATCH", "WEAPONINFO_FILE"), encoding="utf-8")
        self.assertIn(("WEAPON-VANILLA", "warning"), self.rules(self.dir / "b"))

    def test_enhanced_component_limit(self):
        self.make("--set", "clip=20")
        for i in range(6):
            run("weapon", "part", self.dir / "weapon_viper", "clip", f"c{i}", "--set", f"clip={40 + i}", code=0)
        self.assertNotIn(("WEAPON-LIMIT", "warning"), self.rules(self.dir / "weapon_viper"))
        self.assertIn(("WEAPON-LIMIT", "warning"), self.rules(self.dir / "weapon_viper", "--edition", "enhanced"))

    def test_hand_written_files_are_read(self):
        folder = self.resource("old", {"client.lua": "AddTextEntry('WT_OLD', 'Old')\n"}, "files { 'w.meta' }\ndata_file 'WEAPONINFO_FILE' 'w.meta'")
        (folder / "w.meta").write_text((FIXTURES / "weapons" / "broken.meta").read_text(encoding="utf-8"), encoding="utf-8")
        d = run("weapon", "check", folder, code=1)
        text = json.dumps(d["findings"])
        self.assertIn("WEAPON-META", text)
        self.assertTrue(all(f["line"] for f in d["findings"] if f["rule"] == "WEAPON-META"))
        (folder / "w.meta").write_text("<CWeaponInfoBlob><Infos>", encoding="utf-8")
        self.assertEqual(run("weapon", "check", folder, code=1)["findings"][0]["rule"], "WEAPON-META")


@needs("rage", "texconv", "blender")
class Model(Weapon):
    def test_glb_to_game_files(self):
        src = glb(self.dir / "gun.glb", GUN)
        d = self.make("--model", src, like="WEAPON_PISTOL")
        folder = self.dir / "weapon_viper"
        self.assertEqual(d["model"]["placed"]["forward"], "+y")
        self.assertTrue({"w_pi_viper", "w_pi_viper_hi", "w_pi_viper_mag1"} <= set(d["model"]["models"]))
        base = table.bundled()["skeletons"]["w_pi_pistol"]
        got = d["model"]["models"]["w_pi_viper"]
        self.assertAlmostEqual(got["max"][0] - got["min"][0], base["max"][0] - base["min"][0], places=2)
        self.assertGreater(Path(d["model"]["picture"]).stat().st_size, 2000)
        facts = model.facts(folder / "stream/w_pi_viper.ydr")
        self.assertEqual(facts["bones"], [b[0] for b in base["bones"]])
        self.assertEqual(facts["textures"], ["w_pi_viper", "w_pi_viper_n", "w_pi_viper_s"])
        self.assertEqual(rage.header(folder / "stream/w_pi_viper.ydr")["edition"], "legacy")
        check = run("weapon", "check", folder, code=0)
        self.assertEqual(check["findings"], [])
        self.assertEqual({m["model"] for m in check["models"]}, {"w_pi_viper", "w_pi_viper_mag1"})
        arche = (folder / "data/weaponarchetypes.meta").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"<modelName>(\w+)<", arche)), {"w_pi_viper", "w_pi_viper_mag1"})

    def test_points_move_bones_and_finished_files_are_taken(self):
        src = glb(self.dir / "blade.glb", {"blade": [((-0.02, 0.0, -0.003), (0.02, 0.7, 0.003))], "handle": [((-0.03, -0.2, -0.02), (0.03, 0.0, 0.02))]}, textured=False)
        d = self.make("--model", src, "--length", "0.9", name="WEAPON_KATANA", like="WEAPON_MACHETE")
        self.assertIn("plain colours", " ".join(d["model"]["notes"]))
        size = d["model"]["models"]["w_me_katana"]
        self.assertAlmostEqual(size["max"][2] - size["min"][2], 0.9, places=2)
        again = self.make("--model", self.dir / "weapon_katana/stream/w_me_katana.ydr", name="WEAPON_TANTO", like="WEAPON_MACHETE")
        self.assertTrue((self.dir / "weapon_tanto/stream/w_me_tanto.ytd").is_file())
        self.assertIn("w_me_tanto", again["model"]["models"])
        src = glb(self.dir / "m.glb", GUN, points={"Gun_Muzzle": [0, 0.015, -0.2], "WAPNope": [0, 0, 0]})
        d = self.make("--model", src, name="WEAPON_LONG", like="WEAPON_PISTOL")
        self.assertEqual(d["model"]["bones_moved"], ["Gun_Muzzle"])
        self.assertIn("WAPNope", " ".join(d["model"]["notes"]))

    def test_own_scope_model(self):
        self.make()
        src = glb(self.dir / "s.glb", {"tube": [((-0.02, 0.0, -0.08), (0.02, 0.04, 0.08))]})
        d = run("weapon", "part", self.dir / "weapon_viper", "scope", "viper_scope", "--model", src, code=0)
        self.assertIn("stream/w_at_viper_scope.ydr", d["files"])
        self.assertEqual(run("weapon", "check", self.dir / "weapon_viper", code=0)["findings"], [])
        self.assertEqual(model.facts(self.dir / "weapon_viper/stream/w_at_viper_scope.ydr")["bones"], ["AAPScop"])


if __name__ == "__main__":
    unittest.main()
