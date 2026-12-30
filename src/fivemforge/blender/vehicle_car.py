"""Cars made from numbers: the source model `vehicle new` uses when there is no model, one body plan per class (knowledge/data/vehicle_plans.json).

build(plan) fills the scene with objects named after the game's bones (door_dside_f, door_dside_f.mirror, wheel_lf ...), front towards +Y, metres.
One closed shell is modelled as a grid, the wheel arches are cut out of it and the panels are taken from the same surface, so all seams meet.
"""

from math import cos, pi, sin

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from vehicle_shapes import add, join, quad, rod, rounded, tube, wheel

GAP = 0.018  # no grid line closer than this to a seam
WHEEL_Z = -0.105


class Plan:
    """One row of vehicle_plans.json with its curves as functions of y; heights become heights over the wheel centres."""

    def __init__(self, row):
        self.row, self.ground = row, WHEEL_Z - row["radius"]
        self.top, self.belt, self.bottom = (curve([(y, h + self.ground) for y, h in row[k]], row.get("soft", 1)) for k in ("top", "belt", "bottom"))
        self.width = curve(row["width"], row.get("soft", 1))
        self.rear, self.front = row["top"][0][0], row["top"][-1][0]
        self.half = self.width(sum(row["doors"]["f"]) / 2)
        self.doors, self.windows, self.axles = row["doors"], row["windows"], row["axles"]

    def get(self, name):
        return self.row.get(name)

    def z(self, height):
        return height + self.ground

    def seams(self):
        """Every y where one panel ends and the next begins."""
        ys = {self.front - 0.26, self.rear + 0.29}
        for k in ("windscreen", "rear_window", "side_window", "bonnet", "boot"):
            ys |= set(self.get(k) or ())
        for spans in (self.doors, self.windows):
            for a, b in spans.values():
                ys |= {a, b}
        return sorted(round(y, 3) for y in ys)


def curve(points, soft=1.0):
    """Piecewise linear, rounded over about 12 cm times `soft`."""
    x, y = zip(*sorted(map(tuple, points)))
    step = 0.0047
    fine = np.arange(x[0] - 0.5, x[-1] + 0.5, step)
    v = np.interp(fine, x, y)
    n = max(1, round(50 * soft))
    k = np.exp(-(np.linspace(-2, 2, 2 * n + 1) ** 2))
    v = np.convolve(np.pad(v, n, "edge"), k / k.sum(), "valid")
    return lambda t: float(np.interp(t, fine, v))


# ---- the shell -------------------------------------------------------------------------------------------------------


def ring(y, p):
    """Half a cross-section from the middle of the floor to the middle of the roof."""
    w, zt, zf = p.width(y), p.top(y), p.bottom(y)
    zs = min(p.belt(y), zt - 0.012)
    out = [(0, zf), (w * 0.55, zf), (w * 0.90, zf + 0.012), (w * 0.975, zf + 0.07)]
    for i in range(1, 6):  # the side, slightly curved
        t = i / 5
        out.append((w * (0.975 + 0.025 * sin(pi * min(1, t * 1.25)) - 0.012 * t * t), zf + 0.07 + (zs - zf - 0.07) * t))
    glass = max(0.0, zt - zs)
    lean = (0.40 if p.row.get("soft", 1) == 1 else 0.12) * glass  # vans and lorries have upright sides
    edge, sill = w * 0.935 - lean, zs + min(0.02, glass * 0.3)
    out.append((w * 0.945, sill))
    crown = min(0.05, glass * 0.35)
    for i in range(1, 5):
        t = i / 4
        out.append((w * 0.935 - lean * t, sill + (zt - crown - sill) * t))
    for i in range(1, 6):
        x = edge * (1 - i / 5)
        out.append((x, zt - crown * (x / edge) ** 2.2))
    return out


def panel(y, k, p):
    """Which part the face between ring points k and k + 1 belongs to."""

    def within(name):
        span = p.get(name)
        return span is not None and span[0] < y < span[1]

    if k < 3 or p.get("load") and y < p.get("load")[1] + 0.12:  # the bare frame of a lorry
        return "under"
    if k <= 12:
        for end, (a, b) in p.doors.items():
            if a < y < b:
                w = p.windows[end]
                return ("window_" if 10 <= k <= 11 and w[0] < y < w[1] else "door_") + end
        if 10 <= k <= 11 and within("side_window"):
            return "window_m"
    if k >= 14 and within("windscreen"):
        return "windscreen"
    if k >= 14 and within("rear_window"):
        return "windscreen_r"
    if y > p.front - 0.26 and k <= 8:
        return "bumper_f"
    if y < p.rear + 0.29 and k <= 7:
        return "bumper_r"
    if k >= 13 and within("bonnet"):
        return "bonnet"
    if k >= 13 and within("boot"):
        return "boot"
    return "body"


def shell(p):
    """(closed bmesh with one material index per panel, names of the panels)."""
    seams = p.seams()
    ys = sorted({*seams, *np.round(np.linspace(p.rear, p.front, round((p.front - p.rear) / 0.074)), 3).tolist()})
    ys = [y for i, y in enumerate(ys) if i in (0, len(ys) - 1) or y in seams or min(abs(y - s) for s in seams) > GAP]
    bm = bmesh.new()
    names, rows = [], []
    for y in ys:
        half = ring(y, p)
        full = half + [(-x, z) for x, z in half[-2:0:-1]]
        rows.append([bm.verts.new((x, y, z)) for x, z in full])
    n, h = len(rows[0]), len(rows[0]) // 2

    def index(name):
        if name not in names:
            names.append(name)
        return names.index(name)

    for a, b, y0, y1 in zip(rows, rows[1:], ys, ys[1:]):
        for k in range(n):
            j = (k + 1) % n
            face = bm.faces.new((a[k], a[j], b[j], b[k]))
            name = panel((y0 + y1) / 2, k if k < h else n - 1 - k, p)
            side = "_p" if k < h else "_d"
            face.material_index = index(name + (side if name.startswith(("door", "window_")) else ""))
    for row, name in ((rows[0], "bumper_r"), (rows[-1], "bumper_f")):
        bm.faces.new(row).material_index = index(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm, names


def cut(bm, names, p):
    """Wheel arches, and the open bed of a pick-up."""
    names += ["arch", "bed"]
    me = bpy.data.meshes.new("shell")
    bm.to_mesh(me)
    bm.free()
    for _ in names:
        me.materials.append(bpy.data.materials.new("panel"))
    o = bpy.data.objects.new("shell", me)
    bpy.context.scene.collection.objects.link(o)
    arches, room = bmesh.new(), p.get("radius") * 1.194
    for y in p.axles:
        for s in (-1, 1):
            m = Matrix.Translation((s * (p.get("track") + 0.03), y, WHEEL_Z + 0.015)) @ Matrix.Rotation(pi / 2, 4, "Y")
            bmesh.ops.create_cone(
                arches, cap_ends=True, cap_tris=False, segments=36, radius1=room, radius2=room, depth=0.24 + p.get("tyre") * 0.8, matrix=m
            )
    cutters = [(arches, "arch")]
    if p.get("bed"):
        a, b, floor = p.get("bed")
        half = p.width((a + b) / 2) - 0.17
        cutters.append((rounded((2 * half, b - a, 2.0), (0, (a + b) / 2, p.z(floor) + 1.0), 0.03, 2), "bed"))
    for tool, name in cutters:
        cm = bpy.data.meshes.new("cut")
        tool.to_mesh(cm)
        tool.free()
        for _ in names:
            cm.materials.append(None)
        cm.polygons.foreach_set("material_index", [names.index(name)] * len(cm.polygons))
        c = bpy.data.objects.new("cut", cm)
        bpy.context.scene.collection.objects.link(c)
        mod = o.modifiers.new(name, "BOOLEAN")
        mod.operation, mod.object, mod.solver, mod.material_mode = "DIFFERENCE", c, "EXACT", "INDEX"
        bpy.context.view_layer.update()
        out = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        o.modifiers.clear()
        o.data = out
        bpy.data.objects.remove(c)
    bpy.data.objects.remove(o)
    return out


def panels(me, names):
    """Panels as separate bmeshes."""
    out = {}
    for i, name in enumerate(names):
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index != i], context="FACES")
        if bm.faces:
            for f in bm.faces:
                f.material_index = 0
            out[name] = bm
        else:
            bm.free()
    return out


def thick(o, amount=0.022):
    """Give a panel an inner side, so it can be seen from the seats and when it stands open."""
    m = o.modifiers.new("inner", "SOLIDIFY")
    m.thickness, m.offset, m.material_offset, m.material_offset_rim = amount, -1, 1, 0
    m.use_even_offset = False


TITLE = {
    "body": "bodyshell",
    "under": "bodyshell.floor",
    "arch": "bodyshell.arches",
    "bed": "bodyshell.bed",
    "door_f_d": "door_dside_f",
    "door_f_p": "door_pside_f",
    "door_r_d": "door_dside_r",
    "door_r_p": "door_pside_r",
    "window_f_d": "window_lf",
    "window_f_p": "window_rf",
    "window_r_d": "window_lr",
    "window_r_p": "window_rr",
    "window_m_d": "window_lm",
    "window_m_p": "window_rm",
}


# ---- the car ----------------------------------------------------------------------------------------------------------------


def build(row, lightbar=False):
    p = Plan(row)
    bm, names = shell(p)
    me = cut(bm, names, p)
    whole = bmesh.new()
    whole.from_mesh(me)
    skin = BVHTree.FromBMesh(whole)
    whole.free()
    for name, bm in panels(me, names).items():
        glass = name.startswith("wind")
        dark = name in ("under", "arch", "bed")
        inner = "interior" if name.startswith("door") or name == "body" else "trim"
        o = add(TITLE.get(name, name), bm, *(("glass",) if glass else ("trim", "trim") if dark else ("paint", inner)))
        if not glass:
            thick(o)

    def surface(x, z, front):
        """How far the nose or tail reaches at this place."""
        hit = skin.ray_cast(Vector((x, 6 if front else -6, z)), Vector((0, -1 if front else 1, 0)))
        return hit[0].y if hit[0] else (p.front if front else p.rear) * 0.95

    lamps(p, surface)
    outside(p, surface)
    inside(p)
    if p.get("load"):
        load_box(p)
        for i, y in enumerate(p.axles[1:]):
            r, x = p.get("radius"), p.get("track")
            add(f"bodyshell.axle{i}", rod((-x, y, WHEEL_Z), (x, y, WHEEL_Z), 0.07), "steel")
            add(f"bodyshell.spring{i}", rounded((1.0, 0.75 * r, 0.10), (0, y, WHEEL_Z + 0.12), 0.02, 1), "trim")
    if lightbar:
        sirens(p, surface)
    for i, y in enumerate(p.axles):
        end = "f" if i == 0 else "r" if i == len(p.axles) - 1 else f"m{i}"
        for d, s in (("l", -1), ("r", 1)):
            wheel(f"wheel_{d}{end}", (s * p.get("track"), y, WHEEL_Z), p.get("radius"), p.get("tyre"))
    bpy.context.view_layer.update()


def lamps(p, surface):
    r = p.half / 0.91
    front, back = (p.z(h) for h in p.get("lamps"))
    narrow = 0.62 if p.get("load") else 1  # a lorry carries its rear lamps on the frame
    for s, d in ((-1, "l"), (1, "r")):
        turn = Matrix.Rotation(-s * 0.38, 4, "Z")
        x = s * 0.53 * r
        add(f"headlight_{d}", rounded((0.30, 0.20, 0.085), (x, surface(x, front, True) - 0.072, front), 0.03, 3, turn), "headlight")
        x, z = s * 0.56 * r, front - 0.095
        add(f"indicator_{d}f", rounded((0.12, 0.12, 0.035), (x, surface(x, z, True) - 0.045, z), 0.012, 2, turn), "indicator")
        turn = Matrix.Rotation(s * 0.22, 4, "Z")
        x = s * 0.68 * r * narrow
        add(f"taillight_{d}", rounded((0.20 * narrow, 0.10, 0.10), (x, surface(x, back - 0.01, False) + 0.035, back), 0.02, 3, turn), "taillight")
        x = s * 0.48 * r * narrow
        add(f"brakelight_{d}", rounded((0.16 * narrow, 0.08, 0.10), (x, surface(x, back - 0.01, False) + 0.028, back), 0.02, 2), "brakelight")
        x, z = s * 0.66 * r * narrow, back - 0.085
        add(f"indicator_{d}r", rounded((0.13 * narrow, 0.07, 0.035), (x, surface(x, z, False) + 0.024, z), 0.012, 2, turn), "indicator")
        x = s * 0.48 * r * narrow
        add(f"reversinglight_{d}", rounded((0.13 * narrow, 0.06, 0.035), (x, surface(x, z, False) + 0.02, z), 0.012, 2), "reversinglight")


def outside(p, surface):
    y = p.windows["f"][1] + 0.06
    z, tall = p.belt(y) + 0.06, 0.26 if p.get("load") else 0.12
    for s, side in ((-1, "dside"), (1, "pside")):
        w = s * p.width(y)
        add(f"door_{side}_f.mirror", rounded((0.17, 0.10, tall), (w + s * 0.09, y, z + tall / 2 - 0.06), 0.035, 3), "paint")
        add(f"door_{side}_f.mirror_arm", rounded((0.10, 0.05, 0.035), (w - s * 0.01, y, z - 0.05), 0.01, 1), "trim")
        for end, (a, _) in p.doors.items():
            at = (s * (p.width(a + 0.16) + 0.012), a + 0.16, p.belt(a + 0.16) - 0.085)
            add(f"door_{side}_{end}.handle", rounded((0.022, 0.15, 0.026), at, 0.008, 1), "chrome")
        x = s * (0.35 if p.get("load") else 0.55)
        add(f"exhaust.{'l' if s < 0 else 'r'}", tube((x, p.rear + 0.11, p.bottom(p.rear + 0.25) + 0.03), 0.035, 0.18), "chrome")
    nose, tail = p.bottom(p.front - 0.2), p.bottom(p.rear + 0.2)
    lift = p.z(p.get("lamps")[0]) - nose  # between the lower edge and the lamps
    for name, wide, high, part in (("grille", 0.86, 0.11, 0.60), ("intake", 1.0, 0.07, 0.24)):
        at = nose + part * lift
        add(f"bumper_f.{name}", rounded((wide, 0.10, high), (0, surface(0, at, True) - 0.035, at), 0.02, 2), "grille")
    at = nose + 0.42 * lift
    quad("bumper_f.plate", "plate", (0, surface(0, at, True) + 0.022, at), 0.42, 0.105, True)
    at = tail + (0.45 if p.get("load") else 0.66) * (p.z(p.get("lamps")[1]) - tail)
    quad("bumper_r.plate", "plate", (0, surface(0, at, False) - 0.012, at), 0.42, 0.105, False)


def inside(p):
    r, hip = p.half / 0.91, p.z(p.get("hip"))
    y, x = p.doors["f"][0] + 0.29, 0.37 * r
    for s, side in ((-1, "dside"), (1, "pside")):
        for name, size, at, tilt in (
            ("cushion", (0.50, 0.50, 0.16), (s * x, y, hip), 0.08),
            ("back", (0.48, 0.14, 0.60), (s * x, y - 0.29, hip + 0.32), -0.20),
            ("rest", (0.26, 0.09, 0.17), (s * x, y - 0.37, hip + 0.69), -0.12),
        ):
            add(f"seat_{side}_f.{name}", rounded(size, at, 0.05, 3, Matrix.Rotation(tilt, 4, "X")), "seat")
    end, floor = p.get("windscreen")[1], hip - 0.17
    window, cargo = p.get("rear_window"), p.get("load") or p.get("bed")
    if "r" in p.doors:
        rear = p.doors["r"][0] + 0.16
        add("bodyshell.bench", rounded((1.24 * r, 0.48, 0.16), (0, rear, hip + 0.01), 0.05, 2), "seat")
        add("bodyshell.bench_back", rounded((1.24 * r, 0.14, 0.52), (0, rear - 0.26, hip + 0.28), 0.05, 2, Matrix.Rotation(-0.25, 4, "X")), "seat")
        rear -= 0.35
    elif cargo or not window:  # a wall behind the seats
        rear = max(y - 0.56, cargo[1] + 0.16) if cargo else y - 0.56
        height = (p.belt(rear) if window else p.top(rear) - 0.12) - floor
        add("bodyshell.wall", rounded((1.66 * p.half, 0.03, height), (0, rear, floor + height / 2), 0.005, 1), "interior")
    else:
        rear = y - 0.62
    span = end + 0.02 - rear
    add("bodyshell.carpet", rounded((1.72 * p.half, span, 0.03), (0, rear + span / 2, floor), 0.005, 1), "interior")
    dash = end - 0.15
    top = min(p.belt(dash) - 0.02, hip + 0.42)
    add("bodyshell.dash", rounded((1.64 * p.half, 0.34, 0.26), (0, dash, top - 0.13), 0.05, 3), "interior")
    add("bodyshell.console", rounded((0.22, max(0.3, dash - y + 0.4), 0.18), (0, (dash + y - 0.1) / 2, floor + 0.12), 0.03, 2), "interior")
    if window and not cargo:
        shelf = max(0.12, min(0.5, rear - window[0] - 0.05))
        add(
            "bodyshell.shelf",
            rounded((1.44 * p.half, shelf, 0.03), (0, window[0] + shelf / 2 + 0.03, p.belt(sum(window) / 2) - 0.01), 0.005, 1),
            "interior",
        )
    wall = end + 0.06
    add("bodyshell.firewall", rounded((1.75 * p.half, 0.04, 0.5), (0, wall, p.belt(wall) - 0.28), 0.005, 1), "trim")
    steering(-x, y + 0.35, hip + 0.40, dash, top)


def steering(x, y, z, dash, top):
    """Wheel, column and the panel with the gauges behind it."""
    turn = Matrix.Translation((x, y, z)) @ Matrix.Rotation(1.18, 4, "X")
    big, small, ns, nt = 0.175, 0.016, 28, 8
    spots = [(big + small * cos(2 * pi * j / nt), small * sin(2 * pi * j / nt)) for j in range(nt)]
    bm, rows = bmesh.new(), []
    for i in range(ns):
        a = 2 * pi * i / ns
        rows.append([bm.verts.new(turn @ Vector((q * cos(a), q * sin(a), h))) for q, h in spots])
    for i in range(ns):
        for j in range(nt):
            bm.faces.new((rows[i][j], rows[(i + 1) % ns][j], rows[(i + 1) % ns][(j + 1) % nt], rows[i][(j + 1) % nt]))
    for a in (0, pi, -pi / 2):
        s = rounded((0.17, 0.03, 0.012), (0, 0, 0), 0.004, 1)
        s.transform(turn @ Matrix.Rotation(a, 4, "Z") @ Matrix.Translation((0.085, 0, 0)))
        join(bm, s)
    add("steeringwheel", bm, "trim")
    length = max(0.1, dash - 0.1 - y)
    add("bodyshell.column", rounded((0.05, length, 0.05), (x, y + length / 2, z - 0.05), 0.015, 1, Matrix.Rotation(-0.38, 4, "X")), "interior")
    w, h, lean, face, low = 0.36, 0.17, 0.05, dash - 0.18, top - 0.15  # just in front of the dashboard, leaning back like a real panel
    add("bodyshell.hood", rounded((w + 0.06, 0.16, 0.03), (x, face + 0.06, low + h + 0.018), 0.012, 2), "interior")
    bm = bmesh.new()
    corners = ((x - w / 2, face, low), (x + w / 2, face, low), (x + w / 2, face + lean, low + h), (x - w / 2, face + lean, low + h))
    bm.faces.new([bm.verts.new(v) for v in corners])
    add("bodyshell.dials", bm, "dials")


def load_box(p):
    """The box body of a lorry."""
    a, b, floor, height = p.get("load")
    half, z, mid = p.half + 0.04, p.z(floor), (a + b) / 2
    add("bodyshell.box", rounded((2 * half, b - a, height), (0, mid, z + height / 2), 0.03, 2), "white")
    for i, y in enumerate((a + 0.01, b - 0.01)):
        add(f"bodyshell.box_frame{i}", rounded((2 * half + 0.03, 0.07, height + 0.03), (0, y, z + height / 2), 0.012, 1), "trim")
    for s in (-1, 1):  # side guards, the bars that lock the rear doors
        add(f"bodyshell.guard{s}", rounded((0.04, 2.2, 0.32), (s * (half - 0.05), 0.55, z - 0.3), 0.01, 1), "trim")
        add(f"bodyshell.box_bar{s}", rounded((0.03, 0.03, height * 0.9), (s * 0.12, a - 0.03, z + height / 2), 0.008, 1), "chrome")


def sirens(p, surface):
    """A light bar on the roof, two lamps in the grille and two behind the rear window."""
    y = sum(p.windows["f"]) / 2 - 0.32
    z = p.top(y)
    add("bodyshell.lightbar", rounded((1.20, 0.26, 0.030), (0, y, z + 0.045), 0.012, 2), "trim")
    for s in (-1, 1):
        add(f"bodyshell.lightbar_foot_{s}", rounded((0.05, 0.20, 0.07), (s * 0.45, y, z + 0.010), 0.01, 1), "trim")
    add("bodyshell.lightbar_middle", rounded((0.10, 0.22, 0.075), (0, y, z + 0.090), 0.012, 2), "trim")
    rows = [((0.165, 0.22, 0.085), (x, y, z + 0.095)) for x in (-0.50, -0.325, -0.15, 0.15, 0.325, 0.50)]
    front, window = p.z(p.get("lamps")[0]) + 0.045, p.get("rear_window")
    rows += [((0.16, 0.04, 0.04), (x, surface(x, front, True) + 0.012, front)) for x in (-0.16, 0.16)]
    if window:
        at = window[0] + 0.06
        rows += [((0.20, 0.05, 0.05), (x, at, p.belt(at) + 0.03)) for x in (-0.30, 0.30)]
    else:
        at = p.z(p.get("lamps")[1]) + 0.12
        rows += [((0.20, 0.05, 0.05), (x, surface(x, at, False) - 0.01, at)) for x in (-0.30, 0.30)]
    for i, (size, at) in enumerate(rows, 1):
        add(f"siren{i}", rounded(size, at, 0.012, 2), "lamp_red" if at[0] < 0 else "lamp_blue")
