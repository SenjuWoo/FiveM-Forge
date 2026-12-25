"""A four-door car made from numbers: the source model `vehicle new` uses when there is no model, and the test object for vehicle_build.py.

build() fills the scene with objects named after the game's bones (door_dside_f, door_dside_f.mirror, wheel_lf ...), front towards +Y, metres.
One closed shell is modelled as a grid, the wheel arches are cut out of it and the panels are taken from the same surface, so all seams meet.
"""

from math import cos, pi, sin

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

GROUND, RADIUS, TYRE = -0.44, 0.335, 0.225
AXLES, TRACK = (1.39, -1.38), 0.80
WHEEL_Z = GROUND + RADIUS

TOP = [
    (-2.32, 0.05),
    (-2.27, 0.36),
    (-2.15, 0.485),
    (-1.60, 0.52),
    (-1.02, 0.85),
    (-0.55, 0.925),
    (0.10, 0.905),
    (0.90, 0.47),
    (1.45, 0.425),
    (2.00, 0.33),
    (2.20, 0.22),
    (2.32, 0.02),
]
BELT = [(-2.32, 0.03), (-2.27, 0.30), (-2.10, 0.42), (-1.40, 0.445), (0, 0.415), (0.95, 0.405), (1.60, 0.36), (2.05, 0.25), (2.20, 0.15), (2.32, 0.0)]
BOTTOM = [(-2.32, -0.08), (-2.10, -0.24), (-1.9, -0.27), (1.9, -0.28), (2.12, -0.26), (2.32, -0.14)]
WIDTH = [(-2.32, 0.70), (-2.22, 0.82), (-1.95, 0.90), (-1.35, 0.925), (0, 0.91), (1.35, 0.925), (1.90, 0.885), (2.16, 0.77), (2.32, 0.56)]
DOORS = {"f": (-0.27, 0.80), "r": (-0.96, -0.29)}
SEAMS = (-1.62, -1.50, -1.02, -0.96, -0.90, -0.36, -0.29, -0.27, -0.20, 0.20, 0.56, 0.64, 0.80, 0.87, 0.98, 1.99, 2.06, -2.20, -2.03)
PALETTE = {
    "paint": (0.55, 0.02, 0.02),
    "trim": (0.02, 0.02, 0.022),
    "interior": (0.045, 0.045, 0.05),
    "seat": (0.09, 0.085, 0.08),
    "glass": (0.05, 0.07, 0.08),
    "tire": (0.02, 0.02, 0.02),
    "rim": (0.55, 0.56, 0.58),
    "chrome": (0.6, 0.6, 0.62),
    "headlight": (0.9, 0.92, 1),
    "taillight": (0.6, 0.02, 0.02),
    "brakelight": (0.7, 0.01, 0.01),
    "indicator": (0.9, 0.35, 0.02),
    "reversinglight": (0.8, 0.8, 0.8),
    "plate": (0.8, 0.8, 0.75),
    "grille": (0.015, 0.015, 0.015),
    "lamp_red": (0.5, 0.01, 0.01),
    "lamp_blue": (0.01, 0.03, 0.5),
}


def curve(points):
    """Piecewise linear, rounded over about 12 cm."""
    x, y = zip(*sorted(points))
    fine = np.linspace(x[0] - 0.5, x[-1] + 0.5, 1200)
    v = np.interp(fine, x, y)
    k = np.exp(-(np.linspace(-2, 2, 101) ** 2))
    v = np.convolve(np.pad(v, 50, "edge"), k / k.sum(), "valid")
    return lambda t: float(np.interp(t, fine, v))


def material(name):
    m = bpy.data.materials.get(name)
    if not m:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        node = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        node.inputs["Base Color"].default_value = (*PALETTE[name], 1)
        node.inputs["Roughness"].default_value = 0.35 if name in ("paint", "chrome", "rim") else 0.6
    return m


def add(name, bm, *materials):
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(me)
    bm.free()
    for m in materials:
        me.materials.append(material(m))
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    me.set_sharp_from_angle(angle=0.7)
    return o


def rounded(size, at, bevel=0.02, segments=2, turn=None):
    """A box with rounded edges as a bmesh."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector(v.co[i] * size[i] for i in range(3))
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(bevel, min(size) * 0.45), segments=segments, affect="EDGES", profile=0.6)
    bm.transform(Matrix.Translation(at) @ (turn or Matrix()))
    return bm


# ---- the shell -------------------------------------------------------------------------------------------------------


def ring(y, top, belt, bottom, width):
    """Half a cross-section from the middle of the floor to the middle of the roof."""
    w, zt, zs, zf = width(y), top(y), min(belt(y), top(y) - 0.012), bottom(y)
    out = [(0, zf), (w * 0.55, zf), (w * 0.90, zf + 0.012), (w * 0.975, zf + 0.07)]
    for i in range(1, 6):  # the side, slightly curved
        t = i / 5
        out.append((w * (0.975 + 0.025 * sin(pi * min(1, t * 1.25)) - 0.012 * t * t), zf + 0.07 + (zs - zf - 0.07) * t))
    glass = max(0.0, zt - zs)
    lean = 0.40 * glass
    edge = w * 0.935 - lean
    out.append((w * 0.945, zs + min(0.02, glass * 0.3)))
    crown = min(0.05, glass * 0.35)
    for i in range(1, 5):
        t = i / 4
        out.append((w * 0.935 - lean * t, zs + min(0.02, glass * 0.3) + (zt - crown - zs - min(0.02, glass * 0.3)) * t))
    for i in range(1, 6):
        t = i / 5
        x = edge * (1 - t)
        out.append((x, zt - crown * (x / edge) ** 2.2))
    return out


def panel(y, k):
    """Which part the face between ring points k and k + 1 belongs to."""
    if k < 3:
        return "under"
    if k <= 8 or 9 <= k <= 13:
        for end, (a, b) in DOORS.items():
            if a < y < b and k <= 12:
                if 10 <= k <= 11 and {"f": -0.20 < y < 0.56, "r": -0.90 < y < -0.36}[end]:
                    return "window_" + end
                return "door_" + end
    if y > 2.06:
        return "bumper_f" if k <= 8 else "body"
    if y < -2.03:
        return "bumper_r" if k <= 7 else "boot" if k >= 13 and y > -2.20 else "body"
    if k >= 14 and 0.20 < y < 0.87:
        return "windscreen"
    if k >= 14 and -1.50 < y < -1.02:
        return "windscreen_r"
    if k >= 13 and 0.98 < y < 1.99:
        return "bonnet"
    if k >= 13 and y < -1.62:
        return "boot"
    return "body"


def shell():
    """({panel: [faces as lists of points]}, closed bmesh with one material index per panel)."""
    f = [curve(c) for c in (TOP, BELT, BOTTOM, WIDTH)]
    ys = sorted({*SEAMS, *np.round(np.linspace(-2.32, 2.32, 63), 3).tolist()})
    ys = [y for i, y in enumerate(ys) if i == 0 or y in SEAMS or min(abs(y - s) for s in SEAMS) > 0.018]
    bm = bmesh.new()
    names, rows = [], []
    for y in ys:
        half = ring(y, *f)
        full = [(x, z) for x, z in half] + [(-x, z) for x, z in half[-2:0:-1]]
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
            half_k = k if k < h else n - 1 - k
            name = panel((y0 + y1) / 2, half_k)
            side = "_p" if k < h else "_d"
            face.material_index = index(name + (side if name.startswith(("door", "window")) else ""))
    for row, name in ((rows[0], "bumper_r"), (rows[-1], "bumper_f")):
        bm.faces.new(row).material_index = index(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm, names


def cut_arches(bm, names):
    me = bpy.data.meshes.new("shell")
    bm.to_mesh(me)
    bm.free()
    names.append("arch")
    for _ in names:
        me.materials.append(bpy.data.materials.new("panel"))
    o = bpy.data.objects.new("shell", me)
    bpy.context.scene.collection.objects.link(o)
    cutter = bmesh.new()
    for y in AXLES:
        for s in (-1, 1):
            m = Matrix.Translation((s * (TRACK + 0.03), y, WHEEL_Z + 0.015)) @ Matrix.Rotation(pi / 2, 4, "Y")
            bmesh.ops.create_cone(cutter, cap_ends=True, cap_tris=False, segments=36, radius1=0.40, radius2=0.40, depth=0.42, matrix=m)
    cm = bpy.data.meshes.new("cut")
    cutter.to_mesh(cm)
    cutter.free()
    for _ in names:
        cm.materials.append(None)
    cm.polygons.foreach_set("material_index", [len(names) - 1] * len(cm.polygons))
    c = bpy.data.objects.new("cut", cm)
    bpy.context.scene.collection.objects.link(c)
    mod = o.modifiers.new("arch", "BOOLEAN")
    mod.operation, mod.object, mod.solver, mod.material_mode = "DIFFERENCE", c, "EXACT", "INDEX"
    bpy.context.view_layer.update()
    out = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    for x in (o, c):
        bpy.data.objects.remove(x)
    return out


def pieces(me, names):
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


# ---- everything else --------------------------------------------------------------------------------------------------------


def wheel(name, x, y):
    """Tyre as a lathe, rim with five double spokes."""
    side = 1 if x > 0 else -1
    profile = [
        (0.215, -0.10),
        (0.235, -0.112),
        (0.30, -0.1125),
        (0.325, -0.095),
        (0.335, -0.06),
        (0.335, 0.06),
        (0.325, 0.095),
        (0.30, 0.1125),
        (0.235, 0.112),
        (0.215, 0.10),
    ]
    bm = bmesh.new()
    n = 40

    def lathe(points, mat):
        rows = [[bm.verts.new((w, r * cos(2 * pi * i / n), r * sin(2 * pi * i / n))) for r, w in points] for i in range(n)]
        for i in range(n):
            for k in range(len(points) - 1):
                bm.faces.new((rows[i][k], rows[(i + 1) % n][k], rows[(i + 1) % n][k + 1], rows[i][k + 1])).material_index = mat

    lathe(profile, 0)
    lathe([(0.218, 0.105), (0.226, 0.098), (0.212, 0.085), (0.200, 0.03), (0.200, -0.09), (0.05, -0.09), (0.0001, -0.09)], 1)
    for i in range(10):
        a = 2 * pi * (i // 2) / 5 + (0.13 if i % 2 else -0.13)
        s = rounded((0.028, 0.17, 0.030), (0.062, 0, 0), 0.008, 1)
        s.transform(Matrix.Rotation(a, 4, "X") @ Matrix.Translation((0, 0.125, 0)))
        _join(bm, s, 1)
    _join(bm, _disc(0.062, 0.05, 0.055), 1)
    _join(bm, _disc(0.155, 0.012, -0.02), 2)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.transform(Matrix.Translation((x, y, WHEEL_Z)) @ (Matrix() if side > 0 else Matrix.Rotation(pi, 4, "Z")))
    return add(name, bm, "tire", "rim", "chrome")


def _disc(r, w, x):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=24,
        radius1=r,
        radius2=r,
        depth=w,
        matrix=Matrix.Translation((x, 0, 0)) @ Matrix.Rotation(pi / 2, 4, "Y"),
    )
    return bm


def _join(bm, other, mat):
    for f in other.faces:
        f.material_index = mat
    me = bpy.data.meshes.new("t")
    other.to_mesh(me)
    other.free()
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)


def quad(name, mat, centre, width, height, front):
    """An upright rectangle facing the front or the back."""
    x, y, z = centre
    s = 1 if front else -1
    bm = bmesh.new()
    bm.faces.new([bm.verts.new((x + s * dx * width / 2, y, z + dz * height / 2)) for dx, dz in ((1, -1), (-1, -1), (-1, 1), (1, 1))])
    return add(name, bm, mat)


def build(lightbar=False):
    bm, names = shell()
    me = cut_arches(bm, names)
    whole = bmesh.new()
    whole.from_mesh(me)
    skin = BVHTree.FromBMesh(whole)
    whole.free()
    parts = pieces(me, names)
    title = {
        "body": "bodyshell",
        "under": "bodyshell.floor",
        "arch": "bodyshell.arches",
        "door_f_d": "door_dside_f",
        "door_f_p": "door_pside_f",
        "door_r_d": "door_dside_r",
        "door_r_p": "door_pside_r",
        "window_f_d": "window_lf",
        "window_f_p": "window_rf",
        "window_r_d": "window_lr",
        "window_r_p": "window_rr",
    }
    for name, bm in parts.items():
        glass = name.startswith("wind")
        o = add(
            title.get(name, name),
            bm,
            *(
                ("glass",)
                if glass
                else ("trim", "trim")
                if name in ("under", "arch")
                else ("paint", "interior" if name.startswith("door") or name == "body" else "trim")
            ),
        )
        if not glass:
            thick(o)

    def surface(x, z, front):
        """How far the nose or tail reaches at this place."""
        hit = skin.ray_cast(Vector((x, 4 if front else -4, z)), Vector((0, -1 if front else 1, 0)))
        return hit[0].y if hit[0] else 2.2 * (1 if front else -1)

    for s, d in ((-1, "l"), (1, "r")):
        side = "dside" if s < 0 else "pside"
        turn = Matrix.Rotation(-s * 0.38, 4, "Z")
        add(f"headlight_{d}", rounded((0.30, 0.20, 0.085), (s * 0.53, surface(s * 0.53, 0.15, True) - 0.072, 0.155), 0.03, 3, turn), "headlight")
        add(f"indicator_{d}f", rounded((0.12, 0.12, 0.035), (s * 0.56, surface(s * 0.56, 0.06, True) - 0.045, 0.06), 0.012, 2, turn), "indicator")
        turn = Matrix.Rotation(s * 0.22, 4, "Z")
        add(f"taillight_{d}", rounded((0.20, 0.10, 0.10), (s * 0.68, surface(s * 0.68, 0.27, False) + 0.035, 0.28), 0.02, 3, turn), "taillight")
        add(f"brakelight_{d}", rounded((0.16, 0.08, 0.10), (s * 0.48, surface(s * 0.48, 0.27, False) + 0.028, 0.28), 0.02, 2), "brakelight")
        add(f"indicator_{d}r", rounded((0.13, 0.07, 0.035), (s * 0.66, surface(s * 0.66, 0.19, False) + 0.024, 0.195), 0.012, 2, turn), "indicator")
        add(f"reversinglight_{d}", rounded((0.13, 0.06, 0.035), (s * 0.48, surface(s * 0.48, 0.19, False) + 0.02, 0.195), 0.012, 2), "reversinglight")
        add(f"door_{side}_f.mirror", rounded((0.17, 0.10, 0.12), (s * 1.00, 0.62, 0.475), 0.035, 3), "paint")
        add(f"door_{side}_f.mirror_arm", rounded((0.10, 0.05, 0.035), (s * 0.90, 0.62, 0.425), 0.01, 1), "trim")
        for end, (a, b) in DOORS.items():
            add(f"door_{side}_{end}.handle", rounded((0.022, 0.15, 0.026), (s * 0.925, a + 0.16, 0.33), 0.008, 1), "chrome")
        seat = s * 0.37
        for n, size, at, tilt in (
            ("cushion", (0.50, 0.50, 0.16), (seat, 0.02, -0.02), 0.08),
            ("back", (0.48, 0.14, 0.60), (seat, -0.27, 0.30), -0.20),
            ("rest", (0.26, 0.09, 0.17), (seat, -0.35, 0.67), -0.12),
        ):
            add(f"seat_{side}_f.{n}", rounded(size, at, 0.05, 3, Matrix.Rotation(tilt, 4, "X")), "seat")
        add(f"exhaust.{d}", _pipe((s * 0.55, -2.29, -0.17)), "chrome")
    add("bodyshell.bench", rounded((1.24, 0.48, 0.16), (0, -0.80, -0.01), 0.05, 2), "seat")
    add("bodyshell.bench_back", rounded((1.24, 0.14, 0.52), (0, -1.06, 0.26), 0.05, 2, Matrix.Rotation(-0.25, 4, "X")), "seat")
    add("bodyshell.carpet", rounded((1.56, 2.2, 0.03), (0, -0.15, -0.19), 0.005, 1), "interior")
    add("bodyshell.dash", rounded((1.50, 0.34, 0.26), (0, 0.72, 0.27), 0.05, 3), "interior")
    add("bodyshell.console", rounded((0.22, 1.0, 0.18), (0, 0.28, -0.05), 0.03, 2), "interior")
    add("bodyshell.shelf", rounded((1.30, 0.50, 0.03), (0, -1.36, 0.425), 0.005, 1), "interior")
    add("bodyshell.firewall", rounded((1.60, 0.04, 0.55), (0, 0.93, 0.08), 0.005, 1), "trim")
    wheel_bm = bmesh.new()
    turn = Matrix.Translation((-0.37, 0.37, 0.38)) @ Matrix.Rotation(1.18, 4, "X")
    big, small, ns, nt = 0.175, 0.016, 28, 8
    rows = [
        [
            wheel_bm.verts.new(
                turn
                @ Vector(
                    (
                        (big + small * cos(2 * pi * j / nt)) * cos(2 * pi * i / ns),
                        (big + small * cos(2 * pi * j / nt)) * sin(2 * pi * i / ns),
                        small * sin(2 * pi * j / nt),
                    )
                )
            )
            for j in range(nt)
        ]
        for i in range(ns)
    ]
    for i in range(ns):
        for j in range(nt):
            wheel_bm.faces.new((rows[i][j], rows[(i + 1) % ns][j], rows[(i + 1) % ns][(j + 1) % nt], rows[i][(j + 1) % nt]))
    for a in (0, pi, -pi / 2):
        s = rounded((0.17, 0.03, 0.012), (0, 0, 0), 0.004, 1)
        s.transform(turn @ Matrix.Rotation(a, 4, "Z") @ Matrix.Translation((0.085, 0, 0)))
        _join(wheel_bm, s, 0)
    add("steeringwheel", wheel_bm, "trim")
    add("bodyshell.column", rounded((0.05, 0.22, 0.05), (-0.37, 0.50, 0.33), 0.015, 1, Matrix.Rotation(-0.38, 4, "X")), "interior")
    add("bumper_f.grille", rounded((0.86, 0.10, 0.11), (0, surface(0, -0.02, True) - 0.035, -0.02), 0.02, 2), "grille")
    add("bumper_f.intake", rounded((1.0, 0.10, 0.07), (0, surface(0, -0.17, True) - 0.035, -0.17), 0.02, 2), "grille")
    quad("bumper_f.plate", "plate", (0, surface(0, -0.10, True) + 0.022, -0.095), 0.42, 0.105, True)
    quad("bumper_r.plate", "plate", (0, surface(0, 0.10, False) - 0.012, 0.10), 0.42, 0.105, False)
    if lightbar:
        add("bodyshell.lightbar", rounded((1.20, 0.26, 0.030), (0, -0.14, 0.950), 0.012, 2), "trim")
        for s in (-1, 1):
            add(f"bodyshell.lightbar_foot_{s}", rounded((0.05, 0.20, 0.07), (s * 0.45, -0.14, 0.915), 0.01, 1), "trim")
        add("bodyshell.lightbar_middle", rounded((0.10, 0.22, 0.075), (0, -0.14, 0.995), 0.012, 2), "trim")
        lamps = [((0.165, 0.22, 0.085), (x, -0.14, 1.000)) for x in (-0.50, -0.325, -0.15, 0.15, 0.325, 0.50)]  # the bar, then grille and rear shelf
        lamps += [((0.16, 0.04, 0.04), (x, surface(x, 0.20, True) + 0.012, 0.20)) for x in (-0.16, 0.16)]
        lamps += [((0.20, 0.05, 0.05), (x, -1.44, 0.475)) for x in (-0.30, 0.30)]
        for i, (size, at) in enumerate(lamps, 1):
            add(f"siren{i}", rounded(size, at, 0.012, 2), "lamp_red" if at[0] < 0 else "lamp_blue")
    for end, y in zip("fr", AXLES):
        for d, x in (("l", -TRACK), ("r", TRACK)):
            wheel(f"wheel_{d}{end}", x, y)
    bpy.context.view_layer.update()


def _pipe(at):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm, cap_ends=False, segments=16, radius1=0.035, radius2=0.035, depth=0.18, matrix=Matrix.Translation(at) @ Matrix.Rotation(pi / 2, 4, "X")
    )
    bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=0.005)
    return bm
