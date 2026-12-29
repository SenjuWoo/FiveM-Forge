"""A town of two streets, drawn here, that stands in for the installed game: models, far models, collision in two levels of detail, maps with a
newer copy, something that hides what lies behind it, and the index that names all of it.

    class Doors(Town): ...      # self.at(x, y, z) is a place in front of the row of houses, which stands at an angle
"""
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, Temp

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import place, rage, vanilla
from fivemforge.maps import bounds, drawable, geo, meta, occluders, site
from fivemforge.util import joaat, write_text

BRICK = drawable.Shader.of("default", {"DiffuseSampler": "abc_brick"})
DIRT = drawable.Shader.of("alpha", {"DiffuseSampler": "abc_dirt"})
STONE = bounds.Surface("BRICK")
TURN = 33.0
ROW = (100.0, -200.0, 30.0)          # the corner of the first house; its front looks along -y of the model
HOUSES = (((0, 0, 0), (12, 9, 5)), ((20, 0, 0), (30, 9, 6)))
FAR = 0x1234ABCD                      # far models of the city have only a number for a name
HD, LOD, ALONE = "LODTYPES_DEPTH_HD", "LODTYPES_DEPTH_LOD", "LODTYPES_DEPTH_ORPHANHD"
UV = [(0, 1), (1, 1), (1, 0), (0, 0)]


def sides(lo, hi) -> list:
    """The walls and the roof of a box, seen from outside."""
    (a, b, c), (x, y, z) = lo, hi
    return [[(a, b, c), (x, b, c), (x, b, z), (a, b, z)], [(x, b, c), (x, y, c), (x, y, z), (x, b, z)], [(x, y, c), (a, y, c), (a, y, z), (x, y, z)],
            [(a, y, c), (a, b, c), (a, b, z), (a, y, z)], [(a, b, z), (x, b, z), (x, y, z), (a, y, z)]]


def model(name: str, faces: list, levels=("High",), more: list = ()) -> drawable.Drawable:
    d = drawable.Drawable(name)
    for level in levels:
        mesh = d.mesh(level)
        for f in faces:
            mesh.polygon(f, UV, BRICK)
        for f in more:
            mesh.polygon(f, UV, DIRT)
    return d


def ground(size: float = 90.0, holes: list = ()) -> list:
    """A street without the spots under the houses, in squares of two metres. Before the second house it rises towards the wall."""
    out, n = [], int(size / 2)
    for i in range(-n // 2, n // 2):
        for k in range(-n // 2, n // 2):
            x, y = i * 2.0, k * 2.0
            if not any(lo[0] <= x and x + 2 <= hi[0] and lo[1] <= y and y + 2 <= hi[1] for lo, hi in holes):
                out.append([(a, b, 0.1 if b == 0 and 20 <= a <= 30 else 0.0) for a, b in ((x, y), (x + 2, y), (x + 2, y + 2), (x, y + 2))])
    return out


def world(p) -> tuple:
    return geo.add(ROW, geo.rotate(geo.from_euler(0, 0, TURN), p))


def spot(name: str, p, *, turn: float = TURN, **more) -> dict:
    q = geo.from_euler(0, 0, turn)
    return meta.new("CEntityDef", archetypeName=name, position=world(p), rotation=geo.stored(q), **{"lodDist": 120.0, "lodLevel": HD, "parentIndex": -1} | more)


def files() -> dict[str, str]:
    """{file name: XML} of the town. The first house and the second are one model, as in the game."""
    faces = [f for box in HOUSES for f in sides(*box)]
    dirt = [[(1, -0.01, 0), (11, -0.01, 0), (11, -0.01, 3), (1, -0.01, 3)]]
    out = {"ab1_02_row.ydr": model("ab1_02_row", faces, ("High", "Medium"), dirt).to_xml(),
           "ab1_02_ground.ydr": model("ab1_02_ground", ground(holes=HOUSES)).to_xml(),
           "prop_ab_bin.ydr": model("prop_ab_bin", sides((-0.3, -0.3, 0), (0.3, 0.3, 1.0))).to_xml()}
    far = model(f"hash_{FAR:08X}", faces).to_xml().split("?>", 1)[1].replace("<Drawable>", "<Item>").replace("</Drawable>", "</Item>")
    out["ab1_02_far.ydd"] = f'<?xml version="1.0" encoding="UTF-8"?>\n<DrawableDictionary>{far}</DrawableDictionary>'
    for level in ("", "hi@"):
        street, walls = bounds.Mesh(), bounds.Mesh()
        for f in ground(holes=HOUSES):
            street.polygon([world(p) for p in f], bounds.Surface("TARMAC"))
        for f in faces:
            walls.polygon([world(p) for p in f], STONE)
        out[f"{level}ab1_02_0.ybn"] = bounds.to_xml([street, walls])
    for copy in ("", "hei_"):
        lo, hi = tuple(c - 400 for c in ROW), tuple(c + 400 for c in ROW)
        size = {"entitiesExtentsMin": lo, "entitiesExtentsMax": hi, "streamingExtentsMin": lo, "streamingExtentsMax": hi}
        rows = [spot("ab1_02_row", (0, 0, 0), parentIndex=0, flags=8), spot("ab1_02_ground", (0, 0, 0), lodLevel=ALONE), spot("prop_ab_bin", (6.0, -0.5, 0.0), lodDist=60.0, lodLevel=ALONE)]
        out[f"{copy}ab1_02_strm_0.ymap"] = meta.to_xml(meta.new("CMapData", name=f"{copy}ab1_02_strm_0", parent=f"{copy}ab1_02", entities=rows, contentFlags=1, **size))
        far_row = spot(f"hash_{FAR:08X}", (0, 0, 0), lodLevel=LOD, lodDist=400.0, childLodDist=120.0, numChildren=1)
        out[f"{copy}ab1_02.ymap"] = meta.to_xml(meta.new("CMapData", name=f"{copy}ab1_02", entities=[far_row], contentFlags=2, flags=2, **size))
    block = occluders.box(world((6, 4.5, 2)), (10, 7, 4), TURN)
    out["ab1_occl_00.ymap"] = meta.to_xml(meta.new("CMapData", name="ab1_occl_00", contentFlags=32, boxOccluders=[block], **size))
    return out


ARCHETYPES = {"ab1_02_row": ((0, -0.01, 0), (30, 9, 6), 120.0), "ab1_02_ground": ((-46, -46, 0), (46, 46, 0), 300.0),
              "prop_ab_bin": ((-0.3, -0.3, 0), (0.3, 0.3, 1.0), 60.0), f"hash_{FAR:08X}": ((0, 0, 0), (30, 9, 6), 400.0)}


def write(folder: Path) -> None:
    """The files as the game keeps them, and the list of its archetypes."""
    made = files()
    made["ab1.ytyp"] = meta.to_xml(meta.new("CMapTypes", name="ab1", archetypes=[
        meta.new("CBaseArchetypeDef", name=n, assetName=n, bbMin=lo, bbMax=hi, lodDist=far, assetType="ASSET_TYPE_DRAWABLEDICTIONARY" if n.startswith("hash_") else
                 "ASSET_TYPE_DRAWABLE", drawableDictionary="ab1_02_far" if n.startswith("hash_") else "") for n, (lo, hi, far) in ARCHETYPES.items()]))
    for name, xml in made.items():
        src = folder / "xml" / f"{name}.xml"
        write_text(src, xml)
        rage.to_bin(src, folder / name)


def index(folder: Path) -> sqlite3.Connection:
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.executescript("""CREATE TABLE files(name TEXT, kind TEXT, hash INTEGER, at TEXT, memory INTEGER);
        CREATE TABLE words(name TEXT, kind TEXT, hash INTEGER, at TEXT); CREATE TABLE about(facts TEXT);
        CREATE TABLE archetypes(hash INTEGER, name TEXT, kind TEXT, flags INTEGER, lod REAL, txd TEXT, box TEXT, at TEXT);
        CREATE TABLE textures(dictionary TEXT, name TEXT, hash INTEGER, width INTEGER, height INTEGER, format TEXT, mips INTEGER);""")
    for f in folder.iterdir():
        if f.is_file():
            db.execute("INSERT INTO files VALUES (?,?,?,?,?)", (f.stem, f.suffix[1:], joaat(f.stem), f.name, 1000))
    for n, (lo, hi, far) in ARCHETYPES.items():
        db.execute("INSERT INTO archetypes VALUES (?,?,?,?,?,?,?,?)", (meta.name_hash(n), None if n.startswith("hash_") else n, "base", 32, far, "", json.dumps([*lo, *hi]), "ab1.ytyp"))
    return db


class Town(Temp):
    """Test cases that play in the town. It is built once for the whole run of tests."""
    built: Path | None = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if Town.built is None:
            Town.built = Path(tempfile.mkdtemp(prefix="forge-town-"))
            unittest.addModuleCleanup(_down)
            write(Town.built)

    def setUp(self):
        super().setUp()
        self.game = self.dir / "game"
        shutil.copytree(Town.built, self.game)
        db = index(self.game)
        self.addCleanup(db.close)
        boxes = {"ymap": {}, "ybn": {}, "interiors": []}
        for f in self.game.glob("*.y*"):
            if f.suffix == ".ymap":
                boxes["ymap"][f.stem] = [*(c - 200 for c in ROW), *(c + 200 for c in ROW)]
            elif f.suffix == ".ybn":
                boxes["ybn"][f.stem] = [c for p in geo.bounds(p for t in site.skin(f) for p in t) for c in p]
        write_text(self.game / "home" / "index.json", json.dumps(boxes))
        for what in (mock.patch.object(vanilla, "ready", lambda: True), mock.patch.object(vanilla, "_ask", lambda sql, *v: db.execute(sql, v).fetchall()),
                     mock.patch.object(place, "_home", lambda: self.game / "home"),
                     mock.patch.object(place, "fetch", lambda rows: {at: self.game / at for at in rows if (self.game / at).is_file()})):
            what.start()
            self.addCleanup(what.stop)
        for kept in (place._boxes, site._types, site._books):
            clear = getattr(kept, "cache_clear", None)
            if clear:
                clear()
                self.addCleanup(clear)

    def front(self, x: float, y: float = -1.5, z: float = 0.0) -> tuple:
        """A place before the row: `x` along its front, `y` metres to the street (negative)."""
        return tuple(round(c, 2) for c in world((x, y, z)))


def _down():
    shutil.rmtree(Town.built, ignore_errors=True)
    Town.built = None
