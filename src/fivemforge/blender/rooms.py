"""Finds the rooms of a model somebody built: a house from Blender, SketchUp or a model site. maps/brought.py makes an interior of the answer.

args: file, scale, folder (null = only the plan: nothing is written there), picture (png or null)

Names win: boxes called room_<name>, planes called portal_<room>_<room> (or _outside), leaves called door_*, collision called col_*.
Without them every storey is cut at three heights. Just below the ceiling the walls are closed over the doors, so what is connected there is
one room. At 1.2 m the wall has gaps: those are the openings, a doorway when the gap reaches the floor and a window when it does not.
"""
import math
import re
from pathlib import Path

import bmesh
import bpy
import numpy as np
from forge_bl import args, done
from mathutils import Vector
from mathutils.bvhtree import BVHTree

FILE, SCALE = Path(args["file"]), float(args.get("scale") or 1.0)
SMALL = 1.2      # square metres: less than this is a shaft or the inside of a wall
NARROW = 0.38    # metres to the nearest wall in the middle of the smallest room
unsure = []


GLASS = ("glass", "glas_", "vidrio", "window_pane")


def load():
    ext = FILE.suffix.lower()
    if ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(FILE), load_ui=False, use_scripts=False)
        return
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(FILE))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(FILE))
    elif hasattr(bpy.ops.wm, "fbx_import"):
        bpy.ops.wm.fbx_import(filepath=str(FILE))
    else:
        bpy.ops.import_scene.fbx(filepath=str(FILE))


def plain(name: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", re.sub(r"\.\d+$", "", name.lower())).strip("_")


def one_mesh(objects):
    """All of them as one object in world space, triangles only."""
    graph = bpy.context.evaluated_depsgraph_get()
    whole, mats = bmesh.new(), []
    uv = whole.loops.layers.uv.new("UVMap")
    for o in objects:
        me = bpy.data.meshes.new_from_object(o.evaluated_get(graph))
        me.transform(o.matrix_world)
        if o.matrix_world.determinant() < 0:
            me.flip_normals()
        part = bmesh.new()
        part.from_mesh(me)
        bmesh.ops.triangulate(part, faces=part.faces)
        old = part.loops.layers.uv.active
        slots = []
        for m in list(me.materials) or [None]:
            if m not in mats:
                mats.append(m)
            slots.append(mats.index(m))
        new = [whole.verts.new(v.co * SCALE) for v in part.verts]
        part.verts.index_update()
        for f in part.faces:
            try:
                g = whole.faces.new([new[v.index] for v in f.verts])
            except ValueError:
                continue          # the same triangle twice
            g.material_index, g.smooth = slots[min(f.material_index, len(slots) - 1)], f.smooth
            if old:
                for a, b in zip(f.loops, g.loops):
                    b[uv].uv = a[old].uv
        part.free()
    whole.faces.index_update()
    whole.normal_update()
    return whole, mats


# ---- a floor plan from cuts --------------------------------------------------------------------------------------------------

class Grid:
    def __init__(self, tris):
        self.tris = tris
        self.lo, self.hi = tris.reshape(-1, 3).min(0) - 0.6, tris.reshape(-1, 3).max(0) + 0.6
        self.step = max(0.05, float(max(self.hi[:2] - self.lo[:2])) / 900)
        self.nx, self.ny = (int(math.ceil((self.hi[k] - self.lo[k]) / self.step)) for k in (0, 1))

    def cut(self, z: float) -> np.ndarray:
        """Cells that a wall crosses at this height."""
        out = np.zeros((self.nx, self.ny), bool)
        t = self.tris[(self.tris[:, :, 2].min(1) <= z) & (self.tris[:, :, 2].max(1) > z)]
        for tri in t:
            ends = []
            for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
                if (a[2] <= z) != (b[2] <= z):
                    ends.append(a + (b - a) * ((z - a[2]) / (b[2] - a[2])))
            if len(ends) == 2:
                n = max(2, int(math.dist(ends[0][:2], ends[1][:2]) / self.step * 2) + 2)
                line = ends[0][:2] + (ends[1][:2] - ends[0][:2]) * np.linspace(0, 1, n)[:, None]
                i = ((line - self.lo[:2]) / self.step).astype(int)
                out[np.clip(i[:, 0], 0, self.nx - 1), np.clip(i[:, 1], 0, self.ny - 1)] = True
        return out

    def at(self, i, j) -> tuple:
        return float(self.lo[0] + (i + 0.5) * self.step), float(self.lo[1] + (j + 0.5) * self.step)

    def cell(self, x, y) -> tuple:
        return min(max(int((x - self.lo[0]) / self.step), 0), self.nx - 1), min(max(int((y - self.lo[1]) / self.step), 0), self.ny - 1)


def regions(free: np.ndarray) -> list:
    """Connected areas, each a list of cells."""
    left, out = free.copy(), []
    nx, ny = free.shape
    for i, j in np.argwhere(free):
        if not left[i, j]:
            continue
        left[i, j] = False
        cells, stack = [], [(int(i), int(j))]
        while stack:
            x, y = stack.pop()
            cells.append((x, y))
            for u, v in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= u < nx and 0 <= v < ny and left[u, v]:
                    left[u, v] = False
                    stack.append((u, v))
        out.append(cells)
    return out


def shrink(mask: np.ndarray, times: int) -> np.ndarray:
    for _ in range(times):
        m = mask.copy()
        m[1:] &= mask[:-1]
        m[:-1] &= mask[1:]
        m[:, 1:] &= mask[:, :-1]
        m[:, :-1] &= mask[:, 1:]
        mask = m
    return mask


def outline(mask: np.ndarray, grid: Grid) -> list:
    """The outer edge of an area as [x, y] points, straight walls as straight lines."""
    pad = np.pad(mask, 1)
    way = {}
    for i, j in np.argwhere(pad):
        for (di, dj), a, b in (((0, -1), (0, 0), (1, 0)), ((1, 0), (1, 0), (1, 1)), ((0, 1), (1, 1), (0, 1)), ((-1, 0), (0, 1), (0, 0))):
            if not pad[i + di, j + dj]:
                way.setdefault((i + a[0], j + a[1]), []).append((i + b[0], j + b[1]))
    best = []
    while way:
        start = p = next(iter(way))
        loop = []
        while p in way:
            loop.append(p)
            q = way[p].pop()
            if not way[p]:
                del way[p]
            p = q
            if p == start:
                break
        if len(loop) > len(best):
            best = loop
    pts = [(float(grid.lo[0] + (i - 1) * grid.step), float(grid.lo[1] + (j - 1) * grid.step)) for i, j in best]

    def thin(row, keep):
        if len(row) < 3:
            return row
        (ax, ay), (bx, by) = row[0], row[-1]
        long = math.hypot(bx - ax, by - ay) or 1e-9
        far = [abs((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / long if long > 1e-6 else math.hypot(x - ax, y - ay) for x, y in row]
        k = max(range(len(row)), key=far.__getitem__)
        return [row[0], row[-1]] if far[k] < keep else thin(row[:k + 1], keep)[:-1] + thin(row[k:], keep)
    half = max(range(len(pts)), key=lambda k: math.dist(pts[0], pts[k]))
    slim = thin(pts[:half + 1], grid.step * 1.6)[:-1] + thin([*pts[half:], pts[0]], grid.step * 1.6)[:-1]
    return [[round(x, 2), round(y, 2)] for x, y in slim]


def floors(tris, normal, area, tree) -> list:
    """Heights people can stand at: much level ground with room for a head above it."""
    flat = normal[:, 2] > 0.95
    if not flat.any():
        flat = np.abs(normal[:, 2]) > 0.95
        unsure.append("no face looks up: the normals of the model are turned over. In Blender: edit mode, all faces, Shift N")
    z = tris[flat].mean(1)[:, 2]
    rows = {}
    for h, a in zip(z, area[flat]):
        rows[round(h / 0.1)] = rows.get(round(h / 0.1), 0) + a
    found = []
    mids, sizes = tris[flat].mean(1), area[flat]
    for k, a in sorted(rows.items(), key=lambda r: -r[1]):
        if a < 3 or any(abs(k * 0.1 - f[0]) < 1.5 for f in found):
            continue
        here = np.abs(z - k * 0.1) < 0.07
        points = [(Vector(m) + Vector((0, 0, 0.05)), s) for m, s in zip(mids[here], sizes[here])]
        clear = sum(s for p, s in points if (tree.ray_cast(p, Vector((0, 0, 1)))[3] or 99) > 1.8)
        if clear > 0.4 * a:
            found.append((float(np.average(z[here], weights=sizes[here])), a))
    return sorted(h for h, _ in found)


def storey(grid: Grid, floor: float, top_limit: float, tree) -> tuple:
    """(rooms, label of every cell, openings) of one storey."""
    ups = []
    for i in range(0, grid.nx, max(1, int(0.5 / grid.step))):
        for j in range(0, grid.ny, max(1, int(0.5 / grid.step))):
            hit = tree.ray_cast(Vector((*grid.at(i, j), floor + 1.2)), Vector((0, 0, 1)))
            if hit[0]:
                ups.append(hit[0].z)
    ups = [u for u in ups if floor + 1.85 < u < floor + 14]
    ceiling = float(np.median(ups)) if len(ups) > 4 else None
    walls = [z for z in np.arange(floor + 2.0, min(top_limit, (ceiling or floor + 6)) - 0.05, 0.1)]
    high = max((z for z in walls if ceiling is None or z < ceiling - 0.06), default=floor + 2.0)
    if ceiling is None:   # walls without a lid: the highest cut that still closes as much as the one at 2 m
        base = grid.cut(floor + 2.0).sum()
        high = max((z for z in walls if grid.cut(z).sum() > 0.7 * base), default=floor + 2.0)
    shut, mid = grid.cut(high), grid.cut(floor + 1.2)
    labels = np.zeros((grid.nx, grid.ny), int)    # 0 a wall, 1 outside, 2.. the rooms
    rooms = []
    for cells in regions(~shut):
        rows = np.array(cells)
        mask = np.zeros_like(shut)
        mask[rows[:, 0], rows[:, 1]] = True
        if mask[0].any() or mask[-1].any() or mask[:, 0].any() or mask[:, -1].any():
            labels[mask] = 1
            continue
        if len(cells) * grid.step ** 2 < SMALL or not shrink(mask, int(NARROW / grid.step)).any():
            continue
        some = rows[:: max(1, len(rows) // 60)]
        up, down = [], []
        for i, j in some:
            p = Vector((*grid.at(i, j), floor + 1.2))
            a, b = tree.ray_cast(p, Vector((0, 0, 1))), tree.ray_cast(p, Vector((0, 0, -1)))
            up.append(a[0].z if a[0] else None)
            down.append(b[0].z if b[0] else None)
        if sum(d is not None and d > floor - 0.6 for d in down) < 0.3 * len(some):
            continue                              # a shaft, or the air over a lower roof
        lid = [u for u in up if u is not None]
        height = float(np.median(lid)) - floor if len(lid) > 0.4 * len(some) else high + 0.1 - floor
        number = len(rooms) + 2
        labels[mask] = number
        rooms.append({"mask": mask, "z": floor, "height": round(height, 3), "area": round(len(cells) * grid.step ** 2, 1),
                      "lid": len(lid) > 0.4 * len(some), "outline": outline(mask, grid)})
    return rooms, labels, gaps(grid, labels, mid, floor, high, tree)


def gaps(grid: Grid, labels, mid, floor: float, high: float, tree) -> list:
    out = []
    # a cell of the wall that is free at 1.2 m; one more cell of wall around every room, so that thin walls have an inside too
    for cells in regions((labels == 0) & ~mid):
        touch = {}
        for i, j in cells:
            for u, v in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if 0 <= u < grid.nx and 0 <= v < grid.ny and labels[u, v]:
                    touch.setdefault(int(labels[u, v]), []).append((i, j))
        if len(touch) < 2:
            continue
        ends = sorted(touch, key=lambda k: -len(touch[k]))[:2]
        a, b = (np.array(touch[k], float).mean(0) for k in ends)
        pts = np.array(cells, float)
        if np.linalg.norm(b - a) < 1.0:           # a wall without thickness: across its longest side
            spread = pts - pts.mean(0)
            _, _, axes = np.linalg.svd(spread if len(spread) > 1 else np.array([[1.0, 0.0], [0.0, 0.0]]), full_matrices=False)
            along = axes[0]
        else:
            across = (b - a) / np.linalg.norm(b - a)
            along = np.array([-across[1], across[0]])
        turn = math.degrees(math.atan2(along[1], along[0]))
        near = round(turn / 90) * 90
        turn = near if abs(turn - near) < 9 else turn
        along = np.array([math.cos(math.radians(turn)), math.sin(math.radians(turn))])
        run = pts @ along
        wide = float(run.max() - run.min() + 3) * grid.step
        if wide < 0.35:
            continue
        centre = pts.mean(0) + along * ((run.max() + run.min()) / 2 - run.mean())
        x, y = grid.at(centre[0], centre[1])
        p = Vector((x, y, floor + 1.2))
        up, down = tree.ray_cast(p, Vector((0, 0, 1))), tree.ray_cast(p, Vector((0, 0, -1)))
        low = down[0].z if down[0] and down[0].z > floor - 0.4 else floor
        top = min(up[0].z if up[0] else high, high + 0.1)
        out.append({"rooms": [int(k) for k in ends], "at": [round(x, 3), round(y, 3)], "direction": round(turn % 180, 1), "width": round(wide, 2),
                    "sill": round(max(low - floor, 0.0), 2), "height": round(top - max(low, floor), 2), "floor": floor})
    return out


def holes(grid: Grid, room: dict, below: list, tree) -> list:
    """Where the floor of a room is missing over a room of the storey below: a stair comes up there."""
    step = max(1, int(0.15 / grid.step))
    open_ = np.zeros((grid.nx // step + 1, grid.ny // step + 1), bool)
    for i, j in np.argwhere(room["mask"][::step, ::step]):
        hit = tree.ray_cast(Vector((*grid.at(i * step, j * step), room["z"] + 0.5)), Vector((0, 0, -1)))
        open_[i, j] = hit[0] is None or hit[0].z < room["z"] - 0.35
    out = []
    for cells in regions(open_):
        rows = np.array(cells) * step
        if len(cells) * (step * grid.step) ** 2 < 0.7:
            continue
        (i0, j0), (i1, j1) = rows.min(0), rows.max(0)
        x, y = rows[len(rows) // 2]
        low = next((r for r in below if r["mask"][min(x, grid.nx - 1), min(y, grid.ny - 1)]), None)
        if low:
            a, b = grid.at(i0 - step / 2, j0 - step / 2), grid.at(i1 + step / 2, j1 + step / 2)
            out.append({"low": low["name"], "high": room["name"], "outline": [[round(c, 2) for c in p] for p in (a, (b[0], a[1]), b, (a[0], b[1]))]})
    return out


# ---- who gets which triangle -------------------------------------------------------------------------------------------------

SAMPLES = [(1 / 3, 1 / 3)] + [(a / 7, b / 7) for a in range(8) for b in range(8 - a)]


def share(tris, normal, rooms, grid) -> tuple[dict, list]:
    """Triangles of each room and of the outside. One that reaches through several rooms, like the floor of a whole storey, goes to all of
    them: the copies lie exactly in each other."""
    wide = max(2, int(0.22 / grid.step))
    own = {}
    for r in rooms:
        m = r["mask"].copy()
        for _ in range(wide):
            g = m.copy()
            g[1:] |= m[:-1]
            g[:-1] |= m[1:]
            g[:, 1:] |= m[:, :-1]
            g[:, :-1] |= m[:, 1:]
            m = g
        r["near"] = m
        own[r["name"]] = []
    outside = []

    def home(p) -> str | None:
        i, j = grid.cell(p[0], p[1])
        best = None
        for r in rooms:
            if r["z"] - 0.12 <= p[2] <= r["z"] + r["height"] + 0.12:
                if r["mask"][i, j]:
                    return r["name"]
                if r["near"][i, j]:
                    best = r["name"]
        return best
    for k, (t, n) in enumerate(zip(tris, normal)):
        long = max(math.dist(t[0], t[1]), math.dist(t[1], t[2]), math.dist(t[2], t[0]))
        spots = SAMPLES[:1] if long < 0.8 else SAMPLES
        names, free = set(), False
        for u, v in spots:
            p = t[0] + (t[1] - t[0]) * u + (t[2] - t[0]) * v
            name = home(p + n * 0.05)
            free |= name is None
            names.add(name)
        names.discard(None)
        if not names:
            name = home(t.mean(0) - n * 0.05)
            inside = name and any(r["name"] == name and r["mask"][grid.cell(*t.mean(0)[:2])] for r in rooms)
            names = {name} if inside else set()
        for name in names:
            own[name].append(k)
        if free or not names:
            outside.append(k)
    return own, outside


def write(whole, mats, keep: list, origin, path: Path):
    part = whole.copy()
    part.faces.ensure_lookup_table()
    wanted = set(keep)
    bmesh.ops.delete(part, geom=[f for f in part.faces if f.index not in wanted], context="FACES")
    bmesh.ops.translate(part, verts=part.verts, vec=-Vector(origin))
    me = bpy.data.meshes.new(path.stem)
    for m in mats:
        me.materials.append(m)
    part.to_mesh(me)
    part.free()
    o = bpy.data.objects.new(path.stem, me)
    bpy.context.scene.collection.objects.link(o)
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(path), use_selection=True, export_format="GLB", export_yup=True)
    bpy.data.objects.remove(o)


def draw(path: str, grid, stages):
    """The plan: every storey beside the next, rooms in colours, doorways green, windows blue."""
    tones = [(0.95, 0.77, 0.45), (0.56, 0.78, 0.62), (0.60, 0.72, 0.90), (0.92, 0.62, 0.58), (0.78, 0.66, 0.88), (0.85, 0.85, 0.50), (0.55, 0.82, 0.84)]
    pages = []
    for labels, rooms, openings, first in stages:
        page = np.full((grid.nx, grid.ny, 3), 0.18)
        page[labels == 1] = (0.93, 0.94, 0.95)
        for k, _ in enumerate(rooms):
            page[labels == k + 2] = tones[(first + k) % len(tones)]
        for o in openings:
            (x, y), a, h = o["at"], math.radians(o["direction"]), o["width"] / 2
            for t in np.linspace(-h, h, int(o["width"] / grid.step * 2) + 2):
                i, j = grid.cell(x + math.cos(a) * t, y + math.sin(a) * t)
                page[max(i - 2, 0):i + 3, max(j - 2, 0):j + 3] = (0.10, 0.62, 0.25) if o["sill"] < 0.3 else (0.15, 0.40, 0.95)
        pages += [page, np.full((8, grid.ny, 3), 1.0)]
    flat = np.concatenate(pages[:-1]).transpose(1, 0, 2)
    img = bpy.data.images.new("plan", flat.shape[1], flat.shape[0])
    rgba = np.ones((*flat.shape[:2], 4), np.float32)
    rgba[:, :, :3] = flat
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw, img.file_format = path, "PNG"
    img.save()


def main():
    load()
    meshes = [o for o in bpy.data.objects if o.type in ("MESH", "CURVE", "SURFACE", "FONT") and not o.hide_render]
    kinds = {k: [o for o in meshes if plain(o.name).startswith(k + "_")] for k in ("room", "portal", "door", "col")}
    named = [o for rows in kinds.values() for o in rows]
    shell = [o for o in meshes if o not in named]
    if not shell:
        done({"error": "nothing", "objects": [o.name for o in bpy.data.objects][:12]})
        return
    whole, mats = one_mesh(shell)
    whole.faces.ensure_lookup_table()
    tris = np.array([[v.co for v in f.verts] for f in whole.faces], float)
    normal = np.array([f.normal for f in whole.faces], float)
    area = np.array([f.calc_area() for f in whole.faces], float)
    size = [round(float(c), 2) for c in tris.reshape(-1, 3).max(0) - tris.reshape(-1, 3).min(0)]
    # panes let the light through: a window with glass in it is an opening like one without
    clear = [bool(m) and any(w in m.name.lower() for w in GLASS) for m in mats] or [False]
    solid = np.array([not clear[f.material_index] for f in whole.faces], bool)
    if not solid.any():
        solid[:] = True
    walls = tris[solid]
    tree = BVHTree.FromPolygons([Vector(p) for t in walls for p in t], [(i, i + 1, i + 2) for i in range(0, 3 * len(walls), 3)], all_triangles=True)
    grid = Grid(walls)
    rooms, openings, stairs, stages = [], [], [], []
    if kinds["room"]:
        boxes = []
        for o in kinds["room"]:
            c = np.array([(o.matrix_world @ Vector(p)) * SCALE for p in o.bound_box])
            boxes.append((plain(o.name)[5:] or "room", c.min(0), c.max(0)))
        for name, lo, hi in sorted(boxes, key=lambda b: b[1][2]):
            mask = np.zeros((grid.nx, grid.ny), bool)
            (i0, j0), (i1, j1) = grid.cell(*lo[:2]), grid.cell(*hi[:2])
            mask[i0:i1 + 1, j0:j1 + 1] = True
            rooms.append({"name": name, "mask": mask, "z": float(lo[2]), "height": round(float(hi[2] - lo[2]), 3), "lid": True,
                          "area": round(float((hi[0] - lo[0]) * (hi[1] - lo[1])), 1),
                          "outline": [[round(float(x), 2), round(float(y), 2)] for x, y in ((lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1]))]})
        names = sorted((r["name"] for r in rooms), key=len, reverse=True)
        for o in kinds["portal"]:
            word = plain(o.name)[7:]
            a = next((n for n in (*names, "outside") if word.startswith(n + "_")), None)
            b = next((n for n in (*names, "outside") if a and word[len(a) + 1:].startswith(n)), None)
            if not b:
                unsure.append(f"{o.name}: no two rooms in the name; portal_<room>_<room> or portal_<room>_outside, rooms: {', '.join(names)}")
                continue
            c = np.array([(o.matrix_world @ Vector(p)) * SCALE for p in o.bound_box])
            lo, hi, mid = c.min(0), c.max(0), c.mean(0)
            base = next(r for r in rooms if r["name"] in (a, b))["z"]
            if hi[2] - lo[2] < 0.3:
                low, high = sorted((r for r in rooms if r["name"] in (a, b)), key=lambda r: r["z"])[:2]
                stairs.append({"low": low["name"], "high": high["name"], "outline": [[round(float(x), 2), round(float(y), 2)] for x, y in (
                    (lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1]))]})
                continue
            turn = 0.0 if hi[0] - lo[0] > hi[1] - lo[1] else 90.0
            openings.append({"from": a, "to": b, "at": [round(float(mid[0]), 3), round(float(mid[1]), 3)], "direction": turn, "floor": base,
                             "width": round(float(max(hi[0] - lo[0], hi[1] - lo[1])), 2), "sill": round(max(float(lo[2]) - base, 0.0), 2), "height": round(float(hi[2] - lo[2]), 2)})
        if not openings:
            unsure.append("there are room_ boxes and no portal_ planes: nobody sees from one room into the next")
    else:
        levels = floors(walls, normal[solid], area[solid], tree)
        below = []
        for n, floor in enumerate(levels):
            made, labels, found = storey(grid, floor, levels[n + 1] if n + 1 < len(levels) else float(grid.hi[2]), tree)
            for k, r in enumerate(made):
                r["name"] = f"room_{len(rooms) + k + 1}"
                if not r["lid"]:
                    unsure.append(f"{r['name']} has no ceiling: it is taken as {r['height']:.1f} m high")
            keep = []
            for o in found:
                ends = [made[k - 2]["name"] if k > 1 else "outside" for k in o.pop("rooms")]
                if ends[0] == "outside":
                    ends.reverse()
                keep.append({"from": ends[0], "to": ends[1], **o})
            if made:   # not the roof
                stages.append((labels, made, keep, len(rooms)))
            for r in made:
                stairs += holes(grid, r, below, tree)
            rooms += made
            openings += keep
            if made:
                below = made
    for o in kinds["door"]:
        c = np.array([(o.matrix_world @ Vector(p)) * SCALE for p in o.bound_box]).mean(0)
        near = min((p for p in openings if p["sill"] < 0.3), key=lambda p: math.dist(p["at"], c[:2]), default=None)
        if near and math.dist(near["at"], c[:2]) < 1.2:
            near["door"] = True
        else:
            unsure.append(f"{o.name} is at no doorway; it was left out")
    materials = {}
    for f, a in zip(whole.faces, area):
        m = mats[f.material_index] if mats else None
        materials[m.name if m else ""] = materials.get(m.name if m else "", 0) + a
    answer = {"size": size, "triangles": len(tris), "rooms": [{k: r[k] for k in ("name", "z", "height", "area", "outline")} for r in rooms], "openings": openings,
              "stairs": stairs, "materials": {k: round(v, 1) for k, v in sorted(materials.items(), key=lambda m: -m[1])}, "unsure": unsure, "named": bool(kinds["room"])}
    if args.get("picture") and stages:
        draw(args["picture"], grid, stages)
    if args.get("folder") and rooms:
        folder = Path(args["folder"])
        own, outside = share(tris, normal, rooms, grid)
        hard = whole
        if kinds["col"]:
            hard, _ = one_mesh(kinds["col"])
            hard.faces.ensure_lookup_table()
        for r in answer["rooms"]:
            xs, ys = zip(*r["outline"])
            origin = (round(sum(xs) / len(xs), 1), round(sum(ys) / len(ys), 1), round(r["z"], 3))
            r["origin"], r["triangles"] = origin, len(own[r["name"]])
            if own[r["name"]]:
                write(whole, mats, own[r["name"]], origin, folder / f"{r['name']}.glb")
        if outside:
            write(whole, mats, outside, (0, 0, 0), folder / "outside.glb")
        answer["outside"] = len(outside)
        solids = {}
        for r in rooms:
            rows = own[r["name"]] if hard is whole else range(len(hard.faces))
            for k in rows:
                f = hard.faces[k]
                if hard is not whole and not (r["mask"][grid.cell(*f.calc_center_median()[:2])] and r["z"] - 0.2 < f.calc_center_median()[2] < r["z"] + r["height"] + 0.2):
                    continue
                m = mats[f.material_index] if hard is whole and mats and f.material_index < len(mats) else None
                solids.setdefault(r["name"], {}).setdefault(m.name if m else "", []).append([round(c, 4) for v in f.verts for c in v.co])
        answer["solids"] = solids
    done(answer)


main()
