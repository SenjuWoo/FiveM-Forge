"""Simple bodies the generated vehicles are made of, and the generated vehicles that are no car: motorbike, trailer, boat."""

from math import cos, pi, sin

import bmesh
import bpy
from mathutils import Matrix, Vector

PALETTE = {
    "paint": (0.55, 0.02, 0.02),
    "white": (0.75, 0.75, 0.73),
    "trim": (0.02, 0.02, 0.022),
    "interior": (0.045, 0.045, 0.05),
    "seat": (0.09, 0.085, 0.08),
    "glass": (0.05, 0.07, 0.08),
    "tire": (0.02, 0.02, 0.02),
    "rim": (0.55, 0.56, 0.58),
    "chrome": (0.6, 0.6, 0.62),
    "steel": (0.25, 0.26, 0.27),
    "wood": (0.20, 0.10, 0.04),
    "headlight": (0.9, 0.92, 1),
    "taillight": (0.6, 0.02, 0.02),
    "brakelight": (0.7, 0.01, 0.01),
    "indicator": (0.9, 0.35, 0.02),
    "reversinglight": (0.8, 0.8, 0.8),
    "plate": (0.8, 0.8, 0.75),
    "grille": (0.015, 0.015, 0.015),
    "dials": (0.02, 0.02, 0.02),
    "lamp_red": (0.5, 0.01, 0.01),
    "lamp_blue": (0.01, 0.03, 0.5),
}
SHINY = {"paint": (0.35, 0), "chrome": (0.2, 1), "rim": (0.35, 1), "steel": (0.45, 1), "white": (0.45, 0)}


def material(name):
    m = bpy.data.materials.get(name)
    if not m:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        node = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        node.inputs["Base Color"].default_value = (*PALETTE[name], 1)
        node.inputs["Roughness"].default_value, node.inputs["Metallic"].default_value = SHINY.get(name, (0.7, 0))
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


def join(bm, other, mat=0):
    for f in other.faces:
        f.material_index = mat
    me = bpy.data.meshes.new("t")
    other.to_mesh(me)
    other.free()
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)


def disc(r, w, x, n=24):
    bm = bmesh.new()
    turn = Matrix.Translation((x, 0, 0)) @ Matrix.Rotation(pi / 2, 4, "Y")
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=n, radius1=r, radius2=r, depth=w, matrix=turn)
    return bm


def tube(at, r, length):
    """An open pipe along Y."""
    bm = bmesh.new()
    turn = Matrix.Translation(at) @ Matrix.Rotation(pi / 2, 4, "X")
    bmesh.ops.create_cone(bm, cap_ends=False, segments=16, radius1=r, radius2=r, depth=length, matrix=turn)
    bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=0.005)
    return bm


def rod(a, b, r, n=12):
    """A round bar from one point to another."""
    a, b = Vector(a), Vector(b)
    bm = bmesh.new()
    turn = Matrix.Translation((a + b) / 2) @ (b - a).to_track_quat("Z", "Y").to_matrix().to_4x4()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=n, radius1=r, radius2=r, depth=(b - a).length, matrix=turn)
    return bm


def rods(points, r):
    bm = bmesh.new()
    for a, b in zip(points, points[1:]):
        join(bm, rod(a, b, r))
    return bm


def quad(name, mat, centre, width, height, front):
    """An upright rectangle facing the front or the back."""
    x, y, z = centre
    s = 1 if front else -1
    bm = bmesh.new()
    bm.faces.new([bm.verts.new((x + s * dx * width / 2, y, z + dz * height / 2)) for dx, dz in ((1, -1), (-1, -1), (-1, 1), (1, 1))])
    return add(name, bm, mat)


def wheel(name, at, radius, width, spokes=5, open_rim=False):
    """Tyre as a lathe, rim with double spokes, turned to the outside; `open_rim`: spokes in the middle, seen from both sides."""
    r, h = radius / 0.335, width / 0.225
    profile = [(0.215, -0.10), (0.235, -0.112), (0.30, -0.1125), (0.325, -0.095), (0.335, -0.06)]
    profile += [(q, -w) for q, w in reversed(profile)]
    bm = bmesh.new()
    n = 40

    def lathe(points, mat):
        rows = []
        for i in range(n):
            a = 2 * pi * i / n
            rows.append([bm.verts.new((w * h, q * r * cos(a), q * r * sin(a))) for q, w in points])
        for i in range(n):
            for k in range(len(points) - 1):
                bm.faces.new((rows[i][k], rows[(i + 1) % n][k], rows[(i + 1) % n][k + 1], rows[i][k + 1])).material_index = mat

    lathe(profile, 0)
    if open_rim:
        lathe([(0.218, 0.105), (0.200, 0.07), (0.200, -0.07), (0.218, -0.105)], 1)
        for i in range(2 * spokes):
            a = 2 * pi * (i // 2) / spokes + (0.16 if i % 2 else -0.16)
            s = rounded((0.030, 0.18 * r, 0.022), (0, 0, 0), 0.007, 1)
            s.transform(Matrix.Rotation(a, 4, "X") @ Matrix.Translation((0, 0.12 * r, 0)))
            join(bm, s, 1)
        join(bm, disc(0.05 * r, 0.16 * h, 0), 1)
        for x in (-0.06, 0.06):
            join(bm, disc(0.115 * r, 0.006, x * h), 2)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.transform(Matrix.Translation(at))
        return add(name, bm, "tire", "rim", "chrome")
    lathe([(0.218, 0.105), (0.226, 0.098), (0.212, 0.085), (0.200, 0.03), (0.200, -0.09), (0.05, -0.09), (0.0001, -0.09)], 1)
    for i in range(2 * spokes):
        a = 2 * pi * (i // 2) / spokes + (0.13 if i % 2 else -0.13)
        s = rounded((0.028, 0.17 * r, 0.030), (0.062 * h, 0, 0), 0.008, 1)
        s.transform(Matrix.Rotation(a, 4, "X") @ Matrix.Translation((0, 0.125 * r, 0)))
        join(bm, s, 1)
    join(bm, disc(0.062 * r, 0.05 * h, 0.055 * h), 1)
    join(bm, disc(0.155 * r, 0.012, -0.02 * h), 2)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.transform(Matrix.Translation(at) @ (Matrix() if at[0] >= 0 else Matrix.Rotation(pi, 4, "Z")))
    return add(name, bm, "tire", "rim", "chrome")


# ---- a motorbike ---------------------------------------------------------------------------------------------------------------


def bike():
    """Naked roadster, 2.1 m long, ground at z = 0."""
    rear, front, head = (0, -0.72, 0.32), (0, 0.74, 0.31), (0, 0.44, 0.92)
    wheel("wheel_lr", rear, 0.32, 0.18, 5, True)
    wheel("wheel_lf", front, 0.31, 0.12, 5, True)
    lean = Vector(front) - Vector(head)
    for part, a, b, r, mat in (("forks_l.leg", 0.35, 1.0, 0.027, "steel"), ("forks_u.leg", -0.02, 0.55, 0.021, "chrome")):
        bm = bmesh.new()
        for x in (-0.115, 0.115):
            side = Vector((x, 0, 0))
            join(bm, rod(Vector(head) + lean * a + side, Vector(head) + lean * b + side, r))
        add(part, bm, mat)
    add("forks_l.axle", rod((-0.13, *front[1:]), (0.13, *front[1:]), 0.014), "steel")
    arch = [(0, front[1] + 0.37 * sin(a), front[2] + 0.37 * cos(a)) for a in (-0.9, -0.6, -0.3, 0, 0.3, 0.6)]
    bm = bmesh.new()
    rows = [[bm.verts.new((x, y, z - abs(x) * 0.4)) for x in (-0.07, -0.035, 0, 0.035, 0.07)] for _, y, z in arch]
    for a, b in zip(rows, rows[1:]):
        for k in range(4):
            bm.faces.new((a[k], a[k + 1], b[k + 1], b[k]))
    bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=0.006)
    add("forks_l.guard", bm, "paint")
    add("forks_u.clamp", rounded((0.29, 0.09, 0.035), head, 0.012, 2, Matrix.Rotation(0.42, 4, "X")), "steel")
    grip = [(-0.38, 0.28, 1.03), (-0.20, 0.33, 1.05), (-0.09, 0.42, 0.98), (0.09, 0.42, 0.98), (0.20, 0.33, 1.05), (0.38, 0.28, 1.03)]
    add("handlebars", rods(grip, 0.013), "steel")
    for s in (-1, 1):
        add(f"handlebars.grip{s}", rod((s * 0.27, 0.31, 1.037), (s * 0.40, 0.275, 1.029), 0.018), "trim")
        add(f"handlebars.mirror_stem{s}", rod((s * 0.25, 0.32, 1.05), (s * 0.31, 0.36, 1.17), 0.006), "trim")
        add(f"handlebars.mirror{s}", rounded((0.12, 0.03, 0.075), (s * 0.33, 0.365, 1.20), 0.014, 2), "trim")
        lamp = "l" if s < 0 else "r"
        add(f"indicator_{lamp}f", rounded((0.07, 0.04, 0.035), (s * 0.20, 0.50, 0.80), 0.012, 2), "indicator")
        add(f"indicator_{lamp}r", rounded((0.07, 0.04, 0.035), (s * 0.15, -0.93, 0.74), 0.012, 2), "indicator")
        add(f"bodyshell.peg{s}", rod((s * 0.14, -0.16, 0.33), (s * 0.27, -0.16, 0.34), 0.012), "steel")
    add("handlebars.dials", rounded((0.15, 0.03, 0.08), (0, 0.44, 1.02), 0.01, 2, Matrix.Rotation(-0.7, 4, "X")), "dials")
    add("headlight_l", rounded((0.17, 0.12, 0.15), (0, 0.585, 0.86), 0.05, 4), "headlight")
    add("taillight_l", rounded((0.13, 0.04, 0.045), (0, -0.965, 0.80), 0.015, 2), "taillight")
    tank = rounded((0.31, 0.50, 0.24), (0, 0.17, 0.80), 0.09, 4, Matrix.Rotation(-0.10, 4, "X"))
    add("bodyshell.tank", tank, "paint")
    add("bodyshell.seat", rounded((0.27, 0.42, 0.09), (0, -0.28, 0.765), 0.04, 3), "seat")
    add("bodyshell.seat_rear", rounded((0.22, 0.32, 0.08), (0, -0.62, 0.825), 0.035, 3), "seat")
    add("bodyshell.tail", rounded((0.20, 0.56, 0.10), (0, -0.67, 0.745), 0.045, 3, Matrix.Rotation(-0.16, 4, "X")), "paint")
    add("bodyshell.engine", rounded((0.34, 0.40, 0.30), (0, 0.10, 0.40), 0.05, 3), "steel")
    for i in range(6):
        add(f"bodyshell.fin{i}", rounded((0.30, 0.24, 0.012), (0, 0.17, 0.565 + i * 0.022), 0.004, 1), "steel")
    frame = bmesh.new()
    for s in (-1, 1):
        join(
            frame,
            rods([(s * 0.03, 0.42, 0.88), (s * 0.13, 0.18, 0.66), (s * 0.15, -0.14, 0.55), (s * 0.13, -0.20, 0.32), (s * 0.12, 0.20, 0.24)], 0.019),
        )
        join(frame, rods([(s * 0.13, -0.14, 0.62), (s * 0.08, -0.82, 0.74)], 0.013))
    add("bodyshell.frame", frame, "trim")
    arm = bmesh.new()
    for s in (-1, 1):
        join(arm, rounded((0.035, 0.60, 0.07), (s * 0.135, -0.45, 0.34), 0.014, 2, Matrix.Rotation(0.05, 4, "X")))
    join(arm, rod((-0.15, *rear[1:]), (0.15, *rear[1:]), 0.013))
    add("swingarm", arm, "steel")
    pipe = rods([(0.14, 0.28, 0.42), (0.15, 0.22, 0.22), (0.16, -0.25, 0.22), (0.19, -0.42, 0.30)], 0.026)
    join(pipe, rod((0.19, -0.42, 0.30), (0.20, -0.86, 0.44), 0.05, 16))
    add("bodyshell.exhaust", pipe, "chrome")
    quad("bodyshell.plate", "plate", (0, -0.99, 0.66), 0.18, 0.12, False)


# ---- a trailer and a boat ----------------------------------------------------------------------------------------------------


def trailer():
    """Flatbed with two axles and wooden floor, 7.5 m with its drawbar."""
    add("bodyshell.floor", rounded((2.30, 6.0, 0.05), (0, 0, 0.80), 0.01, 1), "wood")
    for x in (-0.45, 0.45):
        add(f"bodyshell.beam{x}", rounded((0.12, 6.0, 0.18), (x, 0, 0.68), 0.01, 1), "steel")
    for s in (-1, 1):
        add(f"bodyshell.side{s}", rounded((0.05, 6.0, 0.22), (s * 1.17, 0, 0.90), 0.01, 1), "paint")
        add(f"bodyshell.guard{s}", rounded((0.30, 1.95, 0.03), (s * 1.02, -0.65, 0.745), 0.01, 1), "trim")
        d = "l" if s < 0 else "r"
        add(f"taillight_{d}", rounded((0.24, 0.05, 0.09), (s * 0.95, -3.02, 0.70), 0.012, 2), "taillight")
        add(f"indicator_{d}r", rounded((0.10, 0.05, 0.09), (s * 0.76, -3.02, 0.70), 0.012, 2), "indicator")
        for y, end in ((-0.20, "m1"), (-1.10, "r")):
            wheel(f"wheel_{d}{end}", (s * 1.02, y, 0.36), 0.36, 0.22)
    add("bodyshell.front", rounded((2.30, 0.05, 0.40), (0, 3.0, 0.99), 0.01, 1), "paint")
    add("bodyshell.rear", rounded((2.30, 0.05, 0.16), (0, -2.99, 0.72), 0.01, 1), "trim")
    bar = rods([(-0.45, 2.95, 0.62), (0, 4.45, 0.55)], 0.05)
    join(bar, rods([(0.45, 2.95, 0.62), (0, 4.45, 0.55)], 0.05))
    join(bar, rounded((0.14, 0.24, 0.12), (0, 4.50, 0.55), 0.03, 2))
    add("drawbar", bar, "steel")
    leg = rod((0, 3.75, 0.60), (0, 3.75, 0.12), 0.035)
    join(leg, rounded((0.22, 0.22, 0.03), (0, 3.75, 0.10), 0.01, 1))
    add("legs", leg, "steel")
    quad("bodyshell.plate", "plate", (0.0, -3.02, 0.72), 0.42, 0.105, False)


def boat():
    """Open motor boat with an outboard engine, 6 m."""
    stations = [
        (-2.9, 1.05, 0.02, 0.86),
        (-1.5, 1.12, 0.0, 0.88),
        (0.0, 1.12, 0.02, 0.93),
        (1.3, 0.95, 0.10, 1.02),
        (2.3, 0.58, 0.32, 1.13),
        (3.05, 0.02, 0.78, 1.22),
    ]
    bm = bmesh.new()

    def rows(shrink, floor):
        out = []
        for y, w, keel, rim in stations:
            w, y = max(w - shrink, 0.02), y - (shrink if y > 0 else -shrink) * 1.0
            low = max(keel + 0.34, floor) if floor else keel
            half = [(0, low), (w * 0.55, low + (0.10 if not floor else 0)), (w * 0.92, low + (0.30 if not floor else 0.02)), (w, rim)]
            out.append([bm.verts.new((x, y, z)) for x, z in [(-x, z) for x, z in half[:0:-1]] + half])
        return out

    def skin(r, mat, flip):
        for a, b in zip(r, r[1:]):
            for k in range(len(a) - 1):
                v = (a[k], a[k + 1], b[k + 1], b[k])
                bm.faces.new(v[::-1] if flip else v).material_index = mat

    out, inn = rows(0, 0), rows(0.10, 0.42)
    skin(out, 0, True), skin(inn, 1, False)
    for a, b, c, d in zip(out, out[1:], inn, inn[1:]):
        for k in (0, -1):
            bm.faces.new((a[k], b[k], d[k], c[k])).material_index = 1
    bm.faces.new(out[0]).material_index = 0
    bm.faces.new(inn[0]).material_index = 1
    for k in range(len(out[0]) - 1):
        bm.faces.new((out[-1][k], out[-1][k + 1], inn[-1][k + 1], inn[-1][k])).material_index = 0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    add("bodyshell", bm, "paint", "white")
    add("bodyshell.dash", rounded((1.5, 0.45, 0.42), (0, 0.72, 0.68), 0.05, 2), "white")
    glass = bmesh.new()
    corner = [(-0.78, 0.55, 0.90), (-0.62, 0.95, 0.90), (0.62, 0.95, 0.90), (0.78, 0.55, 0.90)]
    low = [glass.verts.new(c) for c in corner]
    high = [glass.verts.new((x * 0.93, y - 0.16, 1.26)) for x, y, _ in corner]
    for a in range(3):
        glass.faces.new((low[a], low[a + 1], high[a + 1], high[a]))
    add("windscreen", glass, "glass")
    turn = Matrix.Translation((-0.40, 0.40, 0.92)) @ Matrix.Rotation(1.1, 4, "X")
    ring = bmesh.new()
    spots = [turn @ Vector((0.16 * cos(2 * pi * i / 20), 0.16 * sin(2 * pi * i / 20), 0)) for i in range(21)]
    join(ring, rods(spots, 0.014))
    join(ring, rod(turn @ Vector((-0.16, 0, 0)), turn @ Vector((0.16, 0, 0)), 0.01))
    add("steeringwheel", ring, "trim")
    for s, side in ((-1, "dside"), (1, "pside")):
        for y, end in ((-0.15, "f"), (-1.25, "r")):
            add(f"seat_{side}_{end}.cushion", rounded((0.48, 0.46, 0.14), (s * 0.40, y, 0.62), 0.04, 3), "seat")
            add(f"seat_{side}_{end}.back", rounded((0.46, 0.10, 0.44), (s * 0.40, y - 0.24, 0.86), 0.04, 3, Matrix.Rotation(-0.15, 4, "X")), "seat")
    motor = rounded((0.36, 0.52, 0.44), (0, -3.18, 1.02), 0.09, 3)
    join(motor, rounded((0.14, 0.24, 0.95), (0, -3.14, 0.40), 0.05, 2))
    join(motor, rounded((0.10, 0.42, 0.12), (0, -3.18, -0.02), 0.04, 2))
    add("rudder", motor, "trim")
    prop = disc(0.045, 0.10, 0)
    prop.transform(Matrix.Rotation(pi / 2, 4, "Z"))
    for i in range(3):
        blade = rounded((0.09, 0.012, 0.17), (0, 0, 0.12), 0.005, 1, Matrix.Rotation(0.5, 4, "Z"))
        blade.transform(Matrix.Rotation(2 * pi * i / 3, 4, "Y"))
        join(prop, blade)
    prop.transform(Matrix.Translation((0, -3.44, -0.02)))
    add("static_prop", prop, "chrome")
    for s in (-1, 1):
        add(f"headlight_{'l' if s < 0 else 'r'}", rounded((0.12, 0.08, 0.06), (s * 0.20, 2.55, 1.13), 0.02, 2), "headlight")
