"""A car model (glb, gltf, fbx, obj, blend, or the generated one) -> CodeWalker XML of <name>.yft and <name>_hi.yft, for vehicles/convert.py.

args: file (null = vehicle_car.py), name, out, skeleton, inspect, forward, up, length, parts {object: part}, paint [materials], triangles, texture
Parts come from object names, then from materials, then from shape; left/right and front/rear always come from the position.
Everything is worked out on one triangle list (class Soup) and only then split into bones, so no model needs to be prepared for this script.
"""

import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import bmesh
import bpy
import numpy as np
from forge_bl import args, done
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

NAME, OUT, SK = args["name"], Path(args["out"]), args["skeleton"]
BONES = SK["bones"]
GROUND_GAP = 0.15  # the body collision stays this far above the road
LODS = ("very_high", "high", "medium", "low", "very_low")
LIGHTS = {
    "headlight_l": 1,
    "headlight_r": 2,
    "taillight_l": 3,
    "taillight_r": 4,
    "indicator_lf": 5,
    "indicator_rf": 6,
    "indicator_lr": 7,
    "indicator_rr": 8,
    "brakelight_l": 9,
    "brakelight_r": 10,
    "brakelight_m": 11,
    "reversinglight_l": 12,
    "reversinglight_r": 13,
}
DOORS = ("door_dside_f", "door_pside_f", "door_dside_r", "door_pside_r")
OPTIONAL = re.compile(r"extra_(\d|ten|1[12])|siren\d+|siren_glass\d+")  # parts only some cars have; they get a bone where the mesh is
WINDOWS = {"window_lf": "door_dside_f", "window_rf": "door_pside_f", "window_lr": "door_dside_r", "window_rr": "door_pside_r"}
MASS = {
    "chassis": 1800,
    "chassis_lowlod": 1800,
    "chassis_dummy": 2900,
    "bonnet": 21,
    "boot": 12,
    "bumper_f": 30,
    "bumper_r": 24,
    "wing": 12,
    "window": 1,
    "windscreen": 1,
    "wheel": 29,
    "extra": 5,
    "door": 30,
}
# words of an object's name (split at capitals, digits and signs) -> kind of part; the first hit wins
KINDS = [
    (k, re.compile(rf"\b(?:{p})\b"))
    for k, p in (
        ("skip", r"ucx|collision|collider|shadow|ground|backdrop|studio|environment|skybox|camera|light source"),
        ("steeringwheel", r"steering(?: ?wheel)?|lenkrad|volant"),
        ("mirror", r"(?:side |wing |door |rearview )?mirrors?|spiegel"),
        ("handle", r"(?:door ?)?handles?|t(?:ue|u)rgriff"),
        ("wheel", r"wheels?|t[iy]res?|rims?|felgen?|reifen|hub ?caps?|(?:brake|break) ?discs?|rotors?|roue|rueda"),
        ("plate", r"(?:licen[cs]e|number|reg)(?: ?plates?)?|plates?|kennzeichen"),
        ("windscreen", r"wind ?(?:screen|shield)s?|front (?:glass|window)|(?:rear|back) (?:glass|window|windscreen|windshield)|windscreen r"),
        ("window", r"windows?|(?:side|door) glass"),
        ("headlight", r"head ?(?:lights?|lamps?)|front (?:lights?|lamps?)|scheinwerfer"),
        ("brakelight", r"(?:brake|stop) ?(?:lights?|lamps?)"),
        ("reversinglight", r"(?:reversing|reverse|backup|back up) ?(?:lights?|lamps?)"),
        ("indicator", r"indicators?|blinkers?|turn ?(?:signals?|lights?)|flashers?"),
        ("taillight", r"tail ?(?:lights?|lamps?)|(?:rear|back) (?:lights?|lamps?)"),
        ("door", r"doors?|t(?:ue|u)r(?:en)?"),
        ("bonnet", r"bonnet|hood|motorhaube"),
        ("boot", r"boot|trunk|tail ?gate|hatch|deck ?lid|kofferraum"),
        ("bumper", r"bumpers?"),
        ("wing", r"fenders?|wing [lr]f"),
        ("seat", r"seats?|chairs?|sitz"),
        ("exhaust", r"exhausts?|mufflers?|tail ?pipes?"),
        ("engine", r"engine|motor|radiator"),
        (
            "interior",
            r"interior|cockpit|dash(?:board)?|cabin|carpets?|console|pedals?|gauges?|"
            r"speedo\w*|gear ?(?:stick|shift|lever)|shifter|roll ?cage|armaturen",
        ),
    )
]
FRONT_WORDS, REAR_WORDS = re.compile(r"\b(front|fl|fr|lf|rf|vorne)\b"), re.compile(r"\b(rear|back|rl|rr|lr|hinten)\b")
FRONT_KINDS, REAR_KINDS = {"bonnet", "headlight", "steeringwheel"}, {"boot", "taillight", "brakelight", "reversinglight", "exhaust"}
MATERIAL = [
    (k, re.compile(rf"\b(?:{p})\b"))
    for k, p in (
        ("glass", r"glass|windows?|wind ?(?:shield|screen)s?|glas|vidrio|verre"),
        ("tire", r"t[iy]res?|rubber|reifen|gummi"),
        ("rim", r"rims?|alloys?|felgen?|wheels?"),
        ("light", r"(?:head|tail|brake|fog|rear|front)? ?(?:lights?|lamps?|led)|indicators?|emissi(?:ve|on)"),
        ("plate", r"(?:licen[cs]e|number)? ?plates?"),
        ("interior", r"interior|leather|seats?|carpet|fabric|dash(?:board)?|alcantara|upholstery"),
        ("paint", r"(?:car|body)? ?(?:paint|colou?r|lack)|car ?body|body(?:work)?|karosserie|carrosserie|primary|exterior"),
    )
]
AXES = {"+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0), "+z": (0, 0, 1), "-z": (0, 0, -1)}
notes, decided = [], {}


def words(name):
    s = re.sub(r"\.\d+$", "", name)
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    return re.sub(r"[^a-z]+", " ", s.lower()).strip()


def match(table, text):
    return next((k for k, r in table if r.search(text)), None)


# ---- reading ---------------------------------------------------------------------------------------------------------------


def load(path):
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    if path is None:
        import sys

        sys.path.insert(0, str(Path(__file__).parent))
        import vehicle_car

        vehicle_car.build(args.get("lightbar"))
        return
    path = Path(path)
    ext = path.suffix.lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=str(path))
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=str(path))
    elif ext == ".blend":
        with bpy.data.libraries.load(str(path)) as (src, dst):
            dst.objects = src.objects
        for o in dst.objects:
            if o:
                bpy.context.scene.collection.objects.link(o)
    else:
        raise ValueError(f"{ext} files cannot be read; use glb, gltf, fbx, obj, ply, stl or blend")
    bpy.context.view_layer.update()


class Soup:
    """All triangles: P corner positions, N corner normals, T texture coordinates, M material, O object; `part` = the bone each one ends up on."""

    def __init__(self):
        self.objects, self.materials = [], []
        slots = {}
        P, N, T, M, O = [], [], [], [], []
        deps = bpy.context.evaluated_depsgraph_get()
        for o in bpy.data.objects:
            if o.type not in ("MESH", "CURVE", "SURFACE", "FONT") or o.hide_render:
                continue
            e = o.evaluated_get(deps)
            me = e.to_mesh()
            if not me or not len(me.polygons):
                e.to_mesh_clear()
                continue
            me.calc_loop_triangles()
            n = len(me.loop_triangles)
            loops, verts, mat = np.empty(n * 3, np.int64), np.empty(n * 3, np.int64), np.empty(n, np.int64)
            me.loop_triangles.foreach_get("loops", loops)
            me.loop_triangles.foreach_get("vertices", verts)
            me.loop_triangles.foreach_get("material_index", mat)
            co, no = np.empty(len(me.vertices) * 3, np.float32), np.empty(len(me.loops) * 3, np.float32)
            me.vertices.foreach_get("co", co)
            me.corner_normals.foreach_get("vector", no)
            uv = np.zeros(len(me.loops) * 2, np.float32)
            layer = next((x for x in me.uv_layers if x.active_render), None)
            if layer:
                layer.uv.foreach_get("vector", uv)
            w = np.array(o.matrix_world)
            p = (co.reshape(-1, 3) @ w[:3, :3].T + w[:3, 3])[verts].reshape(-1, 3, 3)
            nn = (no.reshape(-1, 3) @ np.linalg.inv(w[:3, :3] + np.eye(3) * 1e-12))[loops].reshape(-1, 3, 3)
            nn /= np.maximum(np.linalg.norm(nn, axis=2, keepdims=True), 1e-9)
            t = uv.reshape(-1, 2)[loops].reshape(-1, 3, 2)
            if o.matrix_world.determinant() < 0:
                p, nn, t = p[:, ::-1], nn[:, ::-1], t[:, ::-1]
            used = [s.material for s in o.material_slots] or [None]
            ids = []
            for m in used:
                key = m.name if m else ""
                if key not in slots:
                    slots[key] = len(self.materials)
                    self.materials.append(m)
                ids.append(slots[key])
            P.append(p), N.append(nn), T.append(t), M.append(np.array(ids)[np.minimum(mat, len(ids) - 1)]), O.append(np.full(n, len(self.objects)))
            chain, up = [], o
            while up:
                chain.append(up.name)
                up = up.parent
            self.objects.append(chain)
            e.to_mesh_clear()
        if not P:
            raise ValueError("the file has no mesh")
        self.P, self.N, self.T, self.M, self.O = (
            np.concatenate(P).astype(np.float64),
            np.concatenate(N),
            np.concatenate(T),
            np.concatenate(M),
            np.concatenate(O),
        )
        size = float((self.P.reshape(-1, 3).max(0) - self.P.reshape(-1, 3).min(0)).max())
        cross = np.cross(self.P[:, 1] - self.P[:, 0], self.P[:, 2] - self.P[:, 0])
        flat = np.linalg.norm(cross, axis=1) < (size * 1e-6) ** 2
        if flat.any():
            self.keep(~flat)

    def keep(self, mask):
        for k in ("P", "N", "T", "M", "O", "V", "C", "part", "cls"):
            if hasattr(self, k):
                setattr(self, k, getattr(self, k)[mask])

    def weld(self):
        """V: vertex numbers by position; C: connected piece of its object."""
        size = float((self.P.reshape(-1, 3).max(0) - self.P.reshape(-1, 3).min(0)).max())
        q = np.round(self.P.reshape(-1, 3) / (size * 2e-5)).astype(np.int64)
        q = np.hstack([q, np.repeat(self.O, 3)[:, None]])
        _, inv = np.unique(q, axis=0, return_inverse=True)
        self.V = inv.reshape(-1, 3)
        self.C = connected(self.V)

    def transform(self, m):
        r = np.array(m)[:3, :3]
        self.P = self.P @ r.T + np.array(m)[:3, 3]
        n = self.N @ np.linalg.inv(r)
        self.N = n / np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-9)

    @property
    def centre(self):
        return self.P.mean(1)

    def box(self, mask=None):
        p = self.P if mask is None else self.P[mask]
        p = p.reshape(-1, 3)
        return p.min(0), p.max(0)


def connected(v):
    """Number of the connected piece per triangle."""
    label = np.arange(v.max() + 1)
    while True:
        new = label.copy()
        np.minimum.at(new, v.ravel(), np.repeat(label[v].min(1), 3))
        new = new[new]
        if (new == label).all():
            return np.unique(label[v[:, 0]], return_inverse=True)[1]
        label = new


# ---- what is what -----------------------------------------------------------------------------------------------------------


def looks(m):
    """(colour, base image, normal image, see-through, glowing) of a material."""
    if m is None or not m.node_tree:
        c = tuple(m.diffuse_color[:3]) if m else (0.5, 0.5, 0.5)
        return c, None, None, bool(m and m.diffuse_color[3] < 0.6), False
    n = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if n is None:
        return tuple(m.diffuse_color[:3]), next((x.image for x in m.node_tree.nodes if x.type == "TEX_IMAGE" and x.image), None), None, False, False
    alpha, trans = n.inputs["Alpha"], n.inputs["Transmission Weight"]
    glow = n.inputs["Emission Color"]
    strong = n.inputs["Emission Strength"].default_value > 0 and (glow.is_linked or max(glow.default_value[:3]) > 0.05)
    return (
        tuple(n.inputs["Base Color"].default_value[:3]),
        image(n.inputs["Base Color"]),
        image(n.inputs["Normal"]),
        (not alpha.is_linked and alpha.default_value < 0.6) or trans.default_value > 0.4,
        bool(strong),
    )


def image(socket):
    for _ in range(12):
        if not socket.is_linked:
            return None
        node = socket.links[0].from_node
        if node.type == "TEX_IMAGE":
            return node.image
        socket = next((s for s in node.inputs if s.is_linked and s.type in ("RGBA", "VECTOR", "VALUE")), None)
        if socket is None:
            return None
    return None


def kinds(s):
    """Kind per object. An entry of --parts wins, then the object's own name, then its parents' names."""
    given = {k.lower(): v.lower() for k, v in args.get("parts", {}).items()}
    known = set(BONES) | set(DOORS) | set(WINDOWS) | set(LIGHTS)
    allowed = {k for k, _ in KINDS} | {"body", "bodyshell"}
    wrong = sorted({v for v in given.values() if v not in allowed | known and not OPTIONAL.fullmatch(v) and not re.fullmatch(r"siren[_ -]?\d+", v)})
    if wrong:
        raise ValueError(
            f"--parts: {wrong[0]!r} is no part of a car. Use {', '.join(sorted(allowed))}, extra_1 to extra_9, extra_ten, extra_11, extra_12, siren1 to siren20, "
            "or a bone such as door_dside_f, wheel_lf, window_lf"
        )
    out, unknown = [], set(given)
    for chain in s.objects:
        kind = None
        for name in chain:
            low = re.sub(r"\.\d+$", "", name.lower())
            said = given.get(name.lower()) or given.get(low)
            if said:
                unknown -= {name.lower(), low}
            stem = low.split(".")[0]
            # the shared Sketchfab-like group names say nothing about a part
            lamp = re.fullmatch(r"siren[_ -]?0*([1-9]|1\d|20)", said or stem)
            kind = f"siren{lamp[1]}" if lamp else said or (stem if stem in known or OPTIONAL.fullmatch(stem) else match(KINDS, words(name)))
            if kind:
                break
        out.append(kind or "body")
    if unknown:
        raise ValueError(
            f"--parts names objects that are not in the file: {', '.join(sorted(unknown))}. Objects: {', '.join(c[0] for c in s.objects[:30])}"
        )
    return out


def classes(s, kind):
    """Class per material: paint, glass, tire, rim, light, plate, interior, or plain."""
    wanted = {p.lower() for p in args.get("paint", [])}
    names = [(m.name if m else "") for m in s.materials]
    missing = wanted - {n.lower() for n in names}
    if missing:
        raise ValueError(
            f"--paint names materials that are not in the file: {', '.join(sorted(missing))}. Materials: {', '.join(n or 'none' for n in names[:30])}"
        )
    kd = np.array(kind)[s.O]
    area = np.linalg.norm(np.cross(s.P[:, 1] - s.P[:, 0], s.P[:, 2] - s.P[:, 0]), axis=1) / 2
    out = []
    for i, m in enumerate(s.materials):
        _, base, _, clear, glow = looks(m)
        c = match(MATERIAL, words(names[i]))
        if clear and c != "light":
            c = "glass"
        if c is None and glow:
            c = "light"
        if c == "paint" and base:
            c = None  # its colours are in a texture: painting over them would lose them
        out.append("paint" if names[i].lower() in wanted else c or "plain")
    if "paint" not in out:
        body = np.isin(kd, ("body", "bodyshell", "door", "bonnet", "boot", "wing", "bumper", *DOORS))
        share = [area[body & (s.M == i)].sum() / max(area[body].sum(), 1e-9) for i in range(len(out))]
        i = max(range(len(out)), key=lambda i: share[i])
        if out[i] == "plain" and share[i] > 0.25 and not any(looks(m)[1] and x > 0.15 for m, x in zip(s.materials, share)):
            out[i] = "paint"
            decided["paint"] = f"material {names[i] or 'none'!r}: it covers most of the body"
        else:
            textured = [names[i] for i in range(len(out)) if looks(s.materials[i])[1] and (body & (s.M == i)).any()]
            decided["paint"] = "none: the body's colours are in a texture, so colours set in the game do nothing" + (
                f'. Paintable instead: --paint "{textured[0]}"' if textured else ""
            )
    else:
        decided["paint"] = "material " + ", ".join(repr(n) for n, c in zip(names, out) if c == "paint")
    return out


def items(s, mask):
    """Index lists that belong together: one per object when it lies on one side of the car, else one per connected piece."""
    ids = np.flatnonzero(mask)
    out = []
    for o in np.unique(s.O[ids]):
        i = ids[s.O[ids] == o]
        x = s.P[i][:, :, 0]
        if x.min() > -0.05 or x.max() < 0.05 or len(np.unique(s.C[i])) == 1:
            out.append(i)
        else:
            out += [i[s.C[i] == c] for c in np.unique(s.C[i])]
    return out


# ---- orientation, size, wheels ---------------------------------------------------------------------------------------------------


def turn(s, kind):
    """Front to +Y, up to +Z."""
    c = s.centre
    lo, hi = s.box()
    up = Vector(AXES[args.get("up") or "+z"])
    forward = args.get("forward")
    if forward:
        said = "as given"
    else:
        front, rear = [], []
        for i, (k, chain) in enumerate(zip(kind, s.objects)):
            w = words(chain[0])
            f, r = (
                bool(FRONT_WORDS.search(w)) or k in FRONT_KINDS or k in ("window_lf", "door_dside_f"),
                bool(REAR_WORDS.search(w)) or k in REAR_KINDS,
            )
            if f != r:
                (front if f else rear).append(c[s.O == i].mean(0))
        mid = (lo + hi) / 2
        d = Vector((np.mean(front, 0) if front else mid) - (np.mean(rear, 0) if rear else mid))
        d -= up * d.dot(up)
        if (front or rear) and d.length > 0.08 * float((hi - lo).max()):
            k = max(range(3), key=lambda i: abs(d[i]))
            forward, said = ("+" if d[k] > 0 else "-") + "xyz"[k], "from the names of the parts"
        else:
            flat = [i for i in range(3) if abs(up[i]) < 0.5]
            k = max(flat, key=lambda i: hi[i] - lo[i])
            z = max(range(3), key=lambda i: abs(up[i]))
            h = (c[:, z] - lo[z]) / (hi[z] - lo[z])
            top = c[(h if up[z] > 0 else 1 - h) > 0.85][:, k].mean()
            forward = ("+" if top < mid[k] else "-") + "xyz"[k]
            said = "a guess: the roof of most cars sits behind the middle. Check the picture; --forward turns it"
    f = Vector(AXES[forward])
    if abs(f.dot(up)) > 0.1:
        raise ValueError(f"forward {forward} and up are the same axis")
    s.transform(Matrix((f.cross(up), f, up)).to_4x4())
    decided["front"] = f"{forward} ({said})"


def scale(s):
    lo, hi = s.box()
    length = float(hi[1] - lo[1])
    if args.get("length"):
        k, said = args["length"] / length, "as given"
    elif 2.3 <= length <= 7.5:
        k, said = 1.0, "kept"
    else:
        k = next((u for u in (0.01, 0.0254, 0.001, 0.3048, 100) if 2.8 <= length * u <= 6.8), 4.74 / length)
        said = f"times {k:g}" + (": the usual length of a car, no unit fitted. --length sets it" if k == 4.74 / length else "")
    s.transform(Matrix.Scale(k, 4))
    lo, hi = s.box()
    decided["size"] = f"{hi[1] - lo[1]:.2f} m long, {hi[0] - lo[0]:.2f} wide, {hi[2] - lo[2]:.2f} high ({said})"


def round_pieces(s):
    """Wheels among unnamed pieces: as high as long, narrow, standing on the ground, one in each corner."""
    lo, hi = s.box()
    mid = (lo + hi) / 2
    order = np.argsort(s.C, kind="stable")
    cuts = np.flatnonzero(np.diff(s.C[order])) + 1
    found = {}
    for i in np.split(order, cuts):
        a, b = s.box(i)
        d = b - a
        if 0.4 < d[2] < 1.2 and 0.85 < d[1] / d[2] < 1.18 and 0.08 < d[0] < d[2] * 0.7 and a[2] < lo[2] + 0.08 and len(i) > 30:
            m = (a + b) / 2
            key = (bool(m[0] > mid[0]), bool(m[1] > mid[1]))
            if key not in found or d[2] > found[key][1][2] - found[key][0][2]:
                found[key] = (a, b)
    if len(found) < 4:
        return None
    mask = np.zeros(len(s.C), bool)
    c = s.centre
    for a, b in found.values():  # the rim and the hub inside the tyre go with it
        m, r = (a + b) / 2, (b[2] - a[2]) / 2
        near = np.unique(s.C[(np.hypot(c[:, 1] - m[1], c[:, 2] - m[2]) < r * 0.9) & (c[:, 0] > a[0] - 0.02) & (c[:, 0] < b[0] + 0.02)])
        for p in near:
            i = np.flatnonzero(s.C == p)
            u, v = s.box(i)
            if (np.hypot(*np.maximum(np.abs(u[1:] - m[1:]), np.abs(v[1:] - m[1:]))) < r * 1.5) and u[0] > a[0] - 0.06 and v[0] < b[0] + 0.06:
                mask[i] = True
    return mask


def fused_wheels(s):
    """Wheels of a model that is one welded piece: their circles are measured in two cuts just above the ground."""
    lo, hi = s.box()
    mid = (lo + hi) / 2
    circles = {}
    for h in (0.05, 0.09):
        z = lo[2] + h
        d = s.P[:, :, 2] - z
        hit = (d.min(1) < 0) & (d.max(1) > 0)
        p, d = s.P[hit], d[hit]
        pts = []
        for i, j in ((0, 1), (1, 2), (2, 0)):
            x = d[:, i] * d[:, j] < 0
            t = (d[x, i] / (d[x, i] - d[x, j]))[:, None]
            pts.append(p[x, i] + (p[x, j] - p[x, i]) * t)
        pts = np.concatenate(pts) if pts else np.empty((0, 3))
        for right in (False, True):
            for front in (False, True):
                q = pts[((pts[:, 0] > mid[0]) == right) & ((pts[:, 1] > mid[1]) == front)]
                if len(q) < 6:
                    return None
                a, b = q.min(0), q.max(0)
                half = (b[1] - a[1]) / 2
                circles.setdefault((right, front), []).append(((a[1] + b[1]) / 2, (half * half + h * h) / (2 * h), a[0], b[0]))
    c = s.centre
    mask = np.zeros(len(c), bool)
    for rows in circles.values():
        y, r, x0, x1 = np.mean(rows, 0)
        if not 0.2 < r < 0.6 or abs(rows[0][1] - rows[1][1]) > 0.25 * r or not 0.08 < x1 - x0 < 0.6:
            return None
        inside = (
            (np.hypot(s.P[:, :, 1] - y, s.P[:, :, 2] - (lo[2] + r)) < r * 1.03).all(1)
            & (s.P[:, :, 0] > x0 - 0.02).all(1)
            & (s.P[:, :, 0] < x1 + 0.02).all(1)
        )
        mask |= inside
    notes.append(
        "the wheels are part of one welded body: they were cut out where their circles are. "
        "Look at the picture; for a clean wheel, separate it in the model"
    )
    return mask


def wheels(s, kind):
    mask = np.array([k == "wheel" or k.startswith("wheel_") for k in kind])[s.O]
    said = "from the names"
    if mask.any():
        lo, hi = s.box(mask)
        a, b = s.box()
        if hi[1] - lo[1] < 0.3 * (b[1] - a[1]) or hi[0] - lo[0] < 0.3 * (b[0] - a[0]):
            mask[:] = False
    if not mask.any():
        mask, said = round_pieces(s), "from the shape: four round pieces on the ground"
        if mask is None:
            mask, said = fused_wheels(s), "cut out of the body"
        if mask is None:
            raise ValueError(
                "four wheels could not be found. Name the wheel objects wheel_lf, wheel_rf, wheel_lr, wheel_rr, or say which they are: "
                '--parts "Object=wheel,Other=wheel". Objects: ' + ", ".join(c[0] for c in s.objects[:25])
            )
    lo, hi = s.box(mask)
    mid = (lo + hi) / 2
    c = s.centre
    out = {}
    for right in (False, True):
        for front in (False, True):
            i = mask & ((c[:, 0] > mid[0]) == right) & ((c[:, 1] > mid[1]) == front)
            if not i.any():
                raise ValueError(
                    f"no wheel was found at the {'front' if front else 'rear'} {'right' if right else 'left'}; name the parts with --parts"
                )
            a, b = s.box(i)
            out[f"wheel_{'r' if right else 'l'}{'f' if front else 'r'}"] = {
                "mask": i,
                "centre": (a + b) / 2,
                "radius": float(b[2] - a[2]) / 2,
                "width": float(b[0] - a[0]),
            }
    decided["wheels"] = f"{said}; radius {out['wheel_lf']['radius']:.3f} m, width {out['wheel_lf']['width']:.3f} m"
    return out


# ---- parts ------------------------------------------------------------------------------------------------------------------------


def ends(ys):
    """Front or rear for doors: two groups on one side are front and rear, a single one is the front."""
    if len(ys) > 1 and max(ys) - min(ys) > 0.45:
        cut = (max(ys) + min(ys)) / 2
        return ["f" if y > cut else "r" for y in ys]
    return ["f"] * len(ys)


def assign(s, kind, cls, wheel):
    """Fill s.part (bone) and s.cls (material class) for every triangle."""
    c = s.centre
    kd = np.array(kind, dtype=object)[s.O]
    s.cls = np.array(cls, dtype=object)[s.M]
    s.part = np.full(len(c), "bodyshell", dtype=object)
    lo, hi = s.box()
    length, height = hi[1] - lo[1], hi[2] - lo[2]
    exact = set(BONES) | set(DOORS) | set(WINDOWS) | set(LIGHTS)
    for k in set(kind):
        if k in exact or OPTIONAL.fullmatch(k):
            s.part[kd == k] = k
        if k in LIGHTS or re.fullmatch(r"siren\d+", k):
            s.cls[kd == k] = "light"
    own = (
        *DOORS,
        *WINDOWS,
        *LIGHTS,
        *wheel,
        "windscreen",
        "windscreen_r",
        "bonnet",
        "boot",
        "bumper_f",
        "bumper_r",
        "wing_lf",
        "wing_rf",
        "steeringwheel",
    )
    s.part[[p not in own and not OPTIONAL.fullmatch(p) for p in s.part]] = (
        "bodyshell"  # a seat or an exhaust is drawn with the body; its bone only marks a place
    )
    side = lambda x: "dside" if x < 0 else "pside"  # noqa: E731

    doors = items(s, kd == "door")
    for sd in ("dside", "pside"):
        mine = [i for i in doors if side(c[i, 0].mean()) == sd and abs(c[i, 0].mean()) > 0.2 * hi[0]]
        for i, e in zip(mine, ends([c[i, 1].mean() for i in mine])):
            s.part[i] = f"door_{sd}_{e}"
    have = [d for d in DOORS if (s.part == d).any()]
    span = {d: s.box(s.part == d) for d in have}

    def door_at(x, y):
        near = [d for d in have if ("dside" in d) == (x < 0) and span[d][0][1] - 0.15 < y < span[d][1][1] + 0.25]
        return min(near, key=lambda d: abs((span[d][0][1] + span[d][1][1]) / 2 - y), default=None)

    for i in items(s, np.isin(kd, ("mirror", "handle"))):
        x, y, _ = c[i].mean(0)
        s.part[i] = (door_at(x, y) if abs(x) > 0.35 * hi[0] else None) or "bodyshell"
    for k in ("bonnet", "boot"):
        s.part[kd == k] = k
    for k in ("bumper", "wing"):
        for i in items(s, kd == k):
            x, y, _ = c[i].mean(0)
            s.part[i] = f"bumper_{'f' if y > 0 else 'r'}" if k == "bumper" else f"wing_{'l' if x < 0 else 'r'}f" if y > 0 else "bodyshell"
    for k in ("headlight", "taillight", "brakelight", "reversinglight", "indicator"):
        for i in items(s, kd == k):
            for right in (False, True):
                j = i[(c[i, 0] > 0) == right]
                if len(j):
                    middle = k == "brakelight" and abs(c[i, 0].mean()) < 0.12 * hi[0] and np.ptp(c[i, 0]) < 0.8
                    lamp = ("l", "r")[right]
                    s.part[j] = (
                        "brakelight_m" if middle else f"indicator_{lamp}{'f' if c[j, 1].mean() > 0 else 'r'}" if k == "indicator" else f"{k}_{lamp}"
                    )
                    s.cls[j] = np.where(s.cls[j] == "paint", "plain", "light")
    # lamps that only their material gives away
    for i in items(s, (s.cls == "light") & (s.part == "bodyshell")):
        x, y, z = c[i].mean(0)
        if abs(y) > 0.33 * length and z > lo[2] + 0.15 * height:
            for right in (False, True):
                s.part[i[(c[i, 0] > 0) == right]] = ("headlight_" if y > 0 else "taillight_") + ("l", "r")[right]
        else:
            s.cls[i] = "plain"
    s.part[(kd == "windscreen") & (c[:, 1] < 0)] = "windscreen_r"
    glass_parts(s, c, kd, door_at)
    for k in ("interior", "seat", "steeringwheel"):
        m = kd == k
        s.cls[m & (s.cls != "glass")] = "interior"
        s.part[m] = "steeringwheel" if k == "steeringwheel" else "bodyshell"
    s.cls[kd == "plate"] = "plate"
    s.cls[(kd == "engine") & (s.cls == "paint")] = "plain"
    for n, w in wheel.items():
        s.part[w["mask"]] = n
        m = w["mask"]
        flat_rim = m & ~np.isin(s.cls, ("tire", "rim"))
        r = np.hypot(c[:, 1] - w["centre"][1], c[:, 2] - w["centre"][2])
        s.cls[flat_rim] = np.where(r[flat_rim] > 0.74 * w["radius"], "tire", "rim")
    outside = ~np.isin(s.part, list(wheel))
    s.cls[outside & np.isin(s.cls, ("tire", "rim"))] = "plain"
    return have


def glass_parts(s, c, kd, door_at):
    """Panes to window bones. A piece that wraps around the car is split by the direction its faces look."""
    named = np.isin(kd, ("window", "windscreen"))
    s.cls[named & np.isin(kd, ("windscreen",)) & (s.cls == "plain")] = "glass"
    free = (s.cls == "glass") & np.isin(s.part, ("bodyshell", *DOORS, "boot"))
    if not free.any():
        if not np.isin(s.part, (*WINDOWS, "windscreen")).any():
            notes.append("no glass material: the car gets no breakable windows. Call the material glass, or give it alpha below 0.6")
        return
    lo, hi = s.box()
    length, height = hi[1] - lo[1], hi[2] - lo[2]
    face = np.cross(s.P[:, 1] - s.P[:, 0], s.P[:, 2] - s.P[:, 0])
    area = np.linalg.norm(face, axis=1) / 2
    unit = np.abs(face) / np.maximum(area * 2, 1e-12)[:, None]
    ids = np.flatnonzero(free)
    piece = connected(s.V[ids])  # among the glass alone: in a welded body everything hangs together
    for p in range(piece.max() + 1):
        i = ids[piece == p]
        a, b = s.box(i)
        y, z = (a[1] + b[1]) / 2, (a[2] + b[2]) / 2
        if area[i].sum() < 0.03 or z < lo[2] + 0.4 * height or abs(y) > 0.43 * length:
            continue  # lamp covers and small panes stay on the body
        wraps = b[0] - a[0] > 0.55 * (hi[0] - lo[0]) and b[1] - a[1] > 0.3 * length
        groups = [(i[unit[i, 0] > 0.55], None), (i[unit[i, 0] <= 0.55], None)] if wraps else [(i, None)]
        for j, _ in groups:
            if not len(j):
                continue
            n = (unit[j] * area[j][:, None]).sum(0) / area[j].sum()
            if n[0] > 0.55:
                for right in (False, True):
                    k = j[(c[j, 0] > 0) == right]
                    if not len(k):
                        continue
                    if wraps:  # one strip over both doors
                        mid = np.array([door_at(1 if right else -1, y) or "" for y in c[k, 1]], dtype=object)
                        for d in set(mid):
                            s.part[k[mid == d]] = next(
                                (w for w, o in WINDOWS.items() if o == d),
                                f"window_{'r' if right else 'l'}{'f' if c[k[mid == d], 1].mean() > 0 else 'r'}",
                            )
                        continue
                    d = door_at(c[k, 0].mean(), c[k, 1].mean())
                    s.part[k] = (
                        next((w for w, o in WINDOWS.items() if o == d), None) or f"window_{'r' if right else 'l'}{'f' if c[k, 1].mean() > 0 else 'r'}"
                    )
            elif n[2] < 0.93:
                front = c[j, 1] > 0
                s.part[j[front]], s.part[j[~front]] = "windscreen", "windscreen_r"
    for w in (*WINDOWS, "windscreen", "windscreen_r"):  # a sliver is no window
        m = s.part == w
        if m.any() and area[m].sum() < 0.04:
            s.part[m] = "bodyshell"
        s.cls[s.part == w] = np.where(s.cls[s.part == w] == "plain", "glass", s.cls[s.part == w])


# ---- skeleton ------------------------------------------------------------------------------------------------------------------------


def skeleton(s, wheel, have):
    """{bone: (parent, position, limits or None)}: detected parts give their own place, the rest sits where the game's cars have it."""
    bar = [i for i, chain in enumerate(s.objects) if re.search(r"light ?bar", words(chain[0]))]  # lamps on the roof do not make the cabin higher
    lo, hi = s.box(~np.isin(s.part, list(wheel)) & ~np.isin(s.O, bar) & ~np.char.startswith(s.part.astype(str), "siren"))
    yf, yr = wheel["wheel_lf"]["centre"][1], wheel["wheel_lr"]["centre"][1]
    present = {p for p in set(s.part) if p != "bodyshell"}
    optional = re.compile(r"(door_|window_|windscreen|bonnet|boot|bumper_|wing_|extra_|misc_|doorlight|handle_|seat_\wside_r|headlight|chassis_l)")

    def usual(name):
        _, x, axis, y, z, _ = BONES[name]
        return np.array([x * (hi[0] - lo[0]) / 2, yr + (yf - yr) * y if axis == "axle" else lo[1] + (hi[1] - lo[1]) * y, lo[2] + (hi[2] - lo[2]) * z])

    pos = {n: usual(n) for n, row in BONES.items() if row[0] >= 55 and not optional.match(n)}
    for n in ("headlight_l", "headlight_r", "chassis_lowlod", *(("seat_dside_r", "seat_pside_r") if len(have) == 4 else ())):
        if n in BONES:
            pos[n] = usual(n)
    pos.setdefault("chassis_lowlod", pos["chassis"])
    pos["chassis"] = np.array([0.0, 0.0, 0.0])
    for n in ("bodyshell", "chassis_dummy", "chassis_lowlod"):
        pos[n] = pos["chassis"].copy()
    limits, parent = {}, {}
    for p in present:
        a, b = s.box(s.part == p)
        m = (a + b) / 2
        if p.startswith("door_"):
            left = "dside" in p
            panel = s.P[(s.part == p) & (s.cls != "glass")].reshape(-1, 3)
            edge = panel[panel[:, 1] > panel[:, 1].max() - 0.12]
            low = edge[edge[:, 2] < np.quantile(edge[:, 2], 0.6)]
            pos[p] = np.array([np.quantile(low[:, 0], 0.15 if left else 0.85) + (0.03 if left else -0.03), b[1] - 0.01, m[2]])
            limits[p] = ((0, 0, -1.2), (0, 0, 0)) if left else ((0, 0, 0), (0, 0, 1.2))
        elif p == "bonnet":
            edge = s.P[s.part == p].reshape(-1, 3)
            pos[p] = np.array([0, a[1] + 0.02, edge[edge[:, 1] < a[1] + 0.1][:, 2].mean()])
            limits[p] = ((0, 0, 0), (1.1, 0, 0))
        elif p == "boot":
            edge = s.P[s.part == p].reshape(-1, 3)
            pos[p] = np.array([0, b[1] - 0.02, edge[edge[:, 1] > b[1] - 0.1][:, 2].mean()])
            limits[p] = ((-1.1, 0, 0), (0, 0, 0))
        elif p in wheel:
            pos[p] = wheel[p]["centre"]
        else:
            pos[p] = m
            if p in ("windscreen", "windscreen_r", "bumper_f", "bumper_r"):
                pos[p][0] = 0
        if p in WINDOWS and WINDOWS[p] in present:
            parent[p] = WINDOWS[p]
    for d in have:
        h = "handle_" + d[5:]
        a, b = s.box(s.part == d)
        names = [i for i, chain in enumerate(s.objects) if re.search(r"handle", words(chain[0]))]
        m = (s.part == d) & np.isin(s.O, names)
        pos[h] = (
            s.P[m].reshape(-1, 3).mean(0)
            if m.any()
            else np.array([a[0] if "dside" in d else b[0], a[1] + 0.15 * (b[1] - a[1]), a[2] + 0.62 * (b[2] - a[2])])
        )
        parent[h] = d
    for n, w in wheel.items():
        pos[n] = w["centre"]
        if f"hub_{n[6:]}" in pos:
            pos[f"hub_{n[6:]}"] = w["centre"]
        if f"suspension_{n[6:]}" in pos:
            pos[f"suspension_{n[6:]}"][1:] = w["centre"][1:]
    if "steeringwheel" in present:  # the driver sits where the wheel is: median distance of the game's cars
        st = pos["steeringwheel"]
        seat = np.array([st[0], st[1] - 0.30, st[2] - 0.345])
        pos["seat_dside_f"], pos["seat_pside_f"] = seat, seat * (-1, 1, 1)
    for n in ("exhaust", "exhaust_2"):
        ids = [i for i, chain in enumerate(s.objects) if re.search(r"exhaust|muffler|tail ?pipe", words(chain[0]))]
        q = s.P[np.isin(s.O, ids)].reshape(-1, 3)
        q = q[(q[:, 0] < 0) == (n == "exhaust")] if len(q) and np.ptp(q[:, 0]) > 0.5 else q if n == "exhaust" else q[:0]
        if len(q):
            pos[n] = np.array([q[:, 0].mean(), q[:, 1].min(), q[:, 2].mean()])
    out = {"chassis": (None, pos["chassis"], None)}
    for n, p in pos.items():
        if n != "chassis":
            out[n] = (parent.get(n, "chassis"), np.asarray(p, float), limits.get(n))
    decided["driver"] = (
        "seated behind the steering wheel"
        if "steeringwheel" in present
        else "seated where the game's cars have the driver: no steering wheel was found in the model"
    )
    return dict(sorted(out.items(), key=lambda kv: (kv[1][0] is not None, kv[1][0] not in (None, "chassis"))))


# ---- Blender side of the fragment ------------------------------------------------------------------------------------------------------


def link(name, data):
    o = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(o)
    return o


def select(*objects):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]


def index(collection, name):
    return next(i.index for i in collection if i.name == name)


class Fragment:
    def __init__(self, bones, physics):
        self.bones = bones
        arm = bpy.data.armatures.new(NAME)
        self.root = link(NAME, arm)
        self.root.sollum_type = "sollumz_fragment"
        select(self.root)
        bpy.ops.object.mode_set(mode="EDIT")
        for n, (p, at, _) in bones.items():
            e = arm.edit_bones.new(n)
            e.head, e.tail = at, (at[0], at[1] + 0.05, at[2])
            if p:
                e.parent = arm.edit_bones[p]
        bpy.ops.object.mode_set(mode="OBJECT")
        turnable, movable = ("RotX", "RotY", "RotZ"), ("TransX", "TransY", "TransZ")
        for n, (_, _, limit) in bones.items():
            b = arm.bones[n]
            for f in turnable + (movable if n == "chassis" or n.startswith("wheel_") else ()) + (("LimitRotation",) if limit else ()):
                b.bone_properties.flags.add().name = f
            b.sollumz_use_physics = n in physics
            if limit:
                k = self.root.pose.bones[n].constraints.new("LIMIT_ROTATION")
                k.owner_space = "LOCAL"
                for i, ax in enumerate("xyz"):
                    setattr(k, "use_limit_" + ax, True)
                    setattr(k, "min_" + ax, limit[0][i])
                    setattr(k, "max_" + ax, limit[1][i])
        self.drawable = self.empty("sollumz_drawable", NAME + ".mesh")
        for k in ("high", "med", "low", "vlow"):
            setattr(self.drawable.drawable_properties, "lod_dist_" + k, 9998)
        self.bounds = self.empty("sollumz_bound_composite", NAME + ".col")

    def empty(self, kind, name):
        o = link(name, None)
        o.sollum_type, o.parent = kind, self.root
        return o

    def follow(self, o, bone):
        k = o.constraints.new("COPY_TRANSFORMS")
        k.target, k.subtarget, k.mix_mode, k.target_space, k.owner_space = self.root, bone, "BEFORE_FULL", "POSE", "LOCAL"

    def model(self, name, bone, meshes, wheel=False):
        """meshes: {lod: mesh}. Weights and group names live on every mesh, or only the active level is skinned."""
        o = link(name, meshes["high"])
        o.sollum_type, o.parent = "sollumz_drawable_model", self.drawable
        for lod, me in meshes.items():
            getattr(o.sz_lods, lod).mesh = me
        if wheel:
            o.sollumz_is_physics_child_mesh = True
            self.follow(o, bone)
            return
        for me in meshes.values():
            bm = bmesh.new()
            bm.from_mesh(me)
            layer = bm.verts.layers.deform.verify()
            for v in bm.verts:
                v[layer][0] = 1.0
            bm.to_mesh(me)
            bm.free()
            o.data = me
            if not o.vertex_groups:
                o.vertex_groups.new(name=bone)
        o.data = meshes["high"]
        o.modifiers.new("skel", "ARMATURE").object = self.root

    def bound(self, bone, kind, verts, faces, material, mass):
        """Collision in the bone's own space."""
        me = bpy.data.meshes.new(bone + ".col")
        me.from_pydata([tuple(map(float, v)) for v in verts], [], [tuple(map(int, f)) for f in faces])
        o = link(bone + ".col", me)
        o.sollum_type = kind
        select(o)
        w = bpy.context.window_manager
        w.sz_collision_material_index = index(w.sz_collision_materials, material)
        bpy.ops.sollumz.clearandcreatecollisionmaterial()
        o.parent = self.bounds
        self.follow(o, bone)
        o.child_properties.mass = mass
        if material.startswith("CAR_GLASS"):
            o.child_properties.shattermap_mode = "MANUAL_NO_SHATTERMAP"


# ---- materials ----------------------------------------------------------------------------------------------------------------------------


class Materials:
    """Game materials on demand. Flat colours share one small texture; own images are written as PNG and encoded later."""

    def __init__(self, s):
        self.s, self.made, self.cells, self.files, self.images = s, {}, {}, {}, {}
        self.cell((0.012, 0.015, 0.018))  # 0: dark glass of the far levels

    def cell(self, colour):
        key = tuple(round(float(c), 3) for c in colour)
        if key not in self.cells:
            if len(self.cells) == 64:
                key = min(self.cells, key=lambda k: sum((a - b) ** 2 for a, b in zip(k, key)))
            else:
                self.cells[key] = len(self.cells)
        return self.cells[key]

    def named(self, name):
        img = bpy.data.images.get(name)
        if img is None:
            img = bpy.data.images.new(name, 4, 4)
            img.source, img.filepath = "FILE", f"//{name}.dds"  # Sollumz takes the texture name from the file name, not from the image name
        return img

    def own(self, img, normal=False):
        if img.name not in self.images:
            stem = re.sub(r"[^a-z0-9]+", "_", re.sub(r"\.\w{2,4}$", "", img.name.lower())).strip("_")[:24] or "texture"
            name = f"{NAME}_{stem}" + ("_n" if normal and not stem.endswith("_n") else "")
            while name in self.files:
                name += "x"
            w, h = img.size
            if not w:
                notes.append(f"image {img.name} is missing next to the model: its surface is grey")
                return None
            size = tuple(max(4, min(args["texture"], 2 ** round(math.log2(max(x, 4))))) for x in (w, h))
            c = img.copy()
            if tuple(c.size) != size:
                c.scale(*size)
            a = np.empty(size[0] * size[1] * 4, np.float32)
            c.pixels.foreach_get(a)
            bpy.data.images.remove(c)
            a = a.reshape(-1, 4)
            if normal:
                a[:, 3] = 1
                if not args.get("directx"):
                    a[:, 1] = 1 - a[:, 1]  # model files have green up, the game has it down
            save(name, a.reshape(size[1], size[0], 4))
            self.files[name] = {"file": f"{name}.png", "size": size, "normal": normal, "alpha": bool(a[:, 3].min() < 0.9)}
            self.images[img.name] = name
        return self.images[img.name]

    def get(self, cls, slot, far=False):
        """(material, how its first UV map is made: 'own', a palette cell number, 'metres' or 'plate')."""
        if far and cls == "glass":
            return self.shader("plain", 0, "VEHICLE_MESH", "DEFAULT", {"DiffuseSampler": self.palette(), "BumpSampler": self.flat()}), 0
        key = (cls, slot)
        if key in self.made:
            return self.made[key]
        colour, base, normal, _, _ = looks(self.s.materials[slot])
        tex = self.own(base) if base and cls not in ("glass", "plate") else None
        cell = None if tex else self.cell(colour)
        diffuse = tex or self.palette()
        bump = self.own(normal, True) if normal and tex else None
        way = "own" if tex else cell
        if cls == "paint":
            grey = tex and self.greyish(base)
            m = self.shader(
                cls,
                slot,
                "VEHICLE_PAINT1",
                "PRIMARY",
                {"DiffuseSampler": tex if grey else SPECMAP, "SpecSampler": "vehicle_generic_alloy_silver_spec"},
            )
            way = "own" if grey else "metres"
            if tex and not grey:
                self.files.pop(tex, None)
                notes.append(f"the picture of material {self.s.materials[slot].name!r} was left out: the paint colour replaces it")
        elif cls == "glass":
            m, way = self.shader(cls, slot, "VEHICLE_VEHGLASS", None, {"DiffuseSampler": "vehicle_generic_glasswindows2"}), "pane"
        elif cls == "inner":
            m, way = self.shader(cls, slot, "VEHICLE_VEHGLASS_INNER", None, {"DiffuseSampler": "vehicle_generic_glasswindows2"}), "pane"
        elif cls == "plate":
            m, way = (
                self.shader(
                    cls,
                    slot,
                    "VEHICLE_LICENSEPLATE",
                    None,
                    {
                        "PlateBgSampler": "plate01",
                        "PlateBgBumpSampler": "plate01_n",
                        "FontSampler": "vehicle_generic_plate_font",
                        "FontNormalSampler": "vehicle_generic_plate_font_n",
                    },
                ),
                "plate",
            )
        elif cls == "light":
            m = self.shader(cls, slot, "VEHICLE_LIGHTSEMISSIVE", None, {"DiffuseSampler": diffuse})
        elif cls == "interior":
            m = self.shader(cls, slot, "VEHICLE_INTERIOR2", "DEFAULT", {"DiffuseSampler": diffuse})
        elif cls in ("tire", "rim"):
            m = self.shader(
                cls, slot, "VEHICLE_TIRE", "WHEEL" if cls == "rim" else "DEFAULT", {"DiffuseSampler": diffuse, "BumpSampler": bump or self.flat()}
            )
        else:
            m = self.shader(cls, slot, "VEHICLE_MESH", "DEFAULT", {"DiffuseSampler": diffuse, "BumpSampler": bump or self.flat()})
        self.made[key] = m, way
        return self.made[key]

    def greyish(self, img):
        a = np.empty(img.size[0] * img.size[1] * 4, np.float32)
        img.pixels.foreach_get(a)
        a = a.reshape(-1, 4)[::97, :3]
        return a.mean() > 0.55 and np.ptp(a, axis=1).mean() < 0.08

    def palette(self):
        return f"{NAME}_colours"

    def flat(self):
        self.files.setdefault(f"{NAME}_flat_n", {"file": f"{NAME}_flat_n.png", "size": (16, 16), "normal": True, "alpha": False})
        return f"{NAME}_flat_n"

    def shader(self, cls, slot, shader, layer, textures):
        key = (shader, layer, tuple(sorted(textures.items())))
        if key in self.made:
            return self.made[key]
        me = bpy.data.meshes.new("t")
        me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        o = link("t", me)
        select(o)
        bpy.ops.sollumz.createshadermaterial(shader_index=index(bpy.context.window_manager.sz_shader_materials, shader))
        m = me.materials[0]
        m.name = f"{cls}_{slot}"
        if layer:
            m.sz_paint_layer = layer
        shared = {
            "SpecSampler": SPECMAP,
            "DirtSampler": "vehicle_generic_glassdirt"
            if "GLASS" in shader or "LIGHTS" in shader
            else "vehicle_generic_tyrewall_dirt"
            if "TIRE" in shader
            else "vehicle_genericmud_car",
        }
        for n in m.node_tree.nodes:
            if n.type == "TEX_IMAGE":
                name = textures.get(n.name) or shared.get(n.name)
                if name:
                    n.image = self.named(name)
                    n.texture_properties.embedded = False
        bpy.data.objects.remove(o)
        self.made[key] = m
        return m

    def finish(self):
        a = np.zeros((128, 128, 4), np.float32)
        a[..., 3] = 1
        for c, i in self.cells.items():
            rgb = [x * 12.92 if x < 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055 for x in c]
            a[(i // 8) * 16 : (i // 8) * 16 + 16, (i % 8) * 16 : (i % 8) * 16 + 16, :3] = rgb
        save(self.palette(), a)
        self.files[self.palette()] = {"file": self.palette() + ".png", "size": (128, 128), "normal": False, "alpha": False}
        if f"{NAME}_flat_n" in self.files:
            save(f"{NAME}_flat_n", np.tile(np.array([0.5, 0.5, 1, 1], np.float32), (16, 16, 1)))
        return self.files


SPECMAP = "vehicle_generic_smallspecmap"


def save(name, data):
    h, w = data.shape[:2]
    img = bpy.data.images.new("out_" + name, w, h, alpha=True, is_data=True)
    img.pixels.foreach_set(np.ascontiguousarray(np.clip(data, 0, 1), np.float32).ravel())
    img.filepath_raw, img.file_format = str(OUT / f"{name}.png"), "PNG"
    img.save()
    bpy.data.images.remove(img)


# ---- meshes ---------------------------------------------------------------------------------------------------------------------------------


class Mesher:
    def __init__(self, s, materials):
        self.s, self.mats = s, materials
        self.lo, self.hi = s.box()

    def dirt(self, p, n):
        """Where the game's shared mud texture expects a car: front at u 0, the roof in the upper two thirds, the sides below."""
        u = 0.5 - 0.95 * p[..., 1] / (self.hi[1] - self.lo[1])
        side = np.abs(n[..., 0]) > 0.6
        v = np.where(side, np.maximum(0.97 - 0.33 * (p[..., 2] - self.lo[2]), 0.68), 0.45 - 0.2 * p[..., 0])
        return np.stack([u, 1 - v], -1)

    def first_map(self, way, ids):
        s = self.s
        p, n = s.P[ids], s.N[ids]
        axis = np.abs(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])).argmax(1)
        other = np.array([(1, 2), (0, 2), (0, 1)])[axis]
        flat = np.stack([np.take_along_axis(p, other[:, None, [k]].repeat(3, 1), 2)[..., 0] for k in (0, 1)], -1)
        if way == "own":
            return s.T[ids]
        if way == "metres":
            return flat * 13.0
        if way == "pane":
            a, b = p.reshape(-1, 3).min(0), p.reshape(-1, 3).max(0)
            size = np.maximum(b - a, 1e-3)
            q = (p - a) / size
            k = int((b - a).argmin())
            u, v = q[..., 0 if k != 0 else 1], q[..., 2 if size[2] > 0.1 else 1]
            return np.stack([0.05 + 0.85 * u, 0.15 + 0.8 * v], -1)
        if way == "plate":
            out = np.empty((len(ids), 3, 2))
            for front in (True, False):
                m = (n[:, :, 1].mean(1) > 0) == front
                if m.any():
                    q = p[m]
                    a, b = q.reshape(-1, 3).min(0), q.reshape(-1, 3).max(0)
                    u = (q[..., 0] - a[0]) / max(b[0] - a[0], 1e-3)
                    out[m] = np.stack([1 - u if front else u, (q[..., 2] - a[2]) / max(b[2] - a[2], 1e-3)], -1)
            return out
        x, y = way % 8, way // 8  # a palette cell: a small patch of it, so tangents exist
        span = np.maximum(self.hi - self.lo, 1e-3).max()
        return (np.array([x + 0.5, y + 0.5]) + np.clip(flat / span, -0.5, 0.5) * 0.4) / 8

    def build(self, name, ids, part, origin, share, far=False):
        """One part at one level: triangle numbers -> mesh with `share` of its triangles."""
        s = self.s
        ids = np.asarray(ids)
        cls, slot = s.cls[ids], s.M[ids]
        flip = np.zeros(len(ids), bool)
        if not far and (cls == "glass").any():  # the inside of a pane is a second surface
            g = ids[cls == "glass"]
            ids, cls, slot, flip = (
                np.concatenate([ids, g]),
                np.concatenate([cls, np.full(len(g), "inner", object)]),
                np.concatenate([slot, s.M[g]]),
                np.concatenate([flip, np.ones(len(g), bool)]),
            )
        P, N, V = s.P[ids] - origin, s.N[ids].astype(np.float64), s.V[ids]
        uv0, uv1, mat, mats = np.empty((len(ids), 3, 2)), self.dirt(s.P[ids], s.N[ids]), np.empty(len(ids), np.int64), []
        for c, m in {(a, int(b)) for a, b in zip(cls, slot)}:
            k = (cls == c) & (slot == m)
            material, way = self.mats.get(c, m, far)
            if material not in mats:
                mats.append(material)
            mat[k] = mats.index(material)
            uv0[k] = self.first_map(way, ids[k])
        if flip.any():
            P[flip] -= N[flip] * 0.004
            P[flip], N[flip], uv0[flip], uv1[flip] = P[flip][:, ::-1], -N[flip][:, ::-1], uv0[flip][:, ::-1], uv1[flip][:, ::-1]
            V = np.where(flip[:, None], V[:, ::-1] + s.V.max() + 1, V)
        _, first, inv = np.unique(V.ravel(), return_index=True, return_inverse=True)
        faces = inv.reshape(-1, 3)
        good = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
        _, once = np.unique(np.sort(faces, 1), axis=0, return_index=True)
        single = np.zeros(len(faces), bool)
        single[once] = True
        good &= single
        faces, uv0, uv1, N, mat = faces[good], uv0[good], uv1[good], N[good], mat[good]
        me = bpy.data.meshes.new(name)
        me.vertices.add(len(first))
        me.vertices.foreach_set("co", P.reshape(-1, 3)[first].astype(np.float32).ravel())
        me.loops.add(len(faces) * 3)
        me.loops.foreach_set("vertex_index", faces.ravel().astype(np.int32))
        me.polygons.add(len(faces))
        me.polygons.foreach_set("loop_start", np.arange(0, len(faces) * 3, 3, dtype=np.int32))
        me.polygons.foreach_set("material_index", mat.astype(np.int32))
        for m in mats:
            me.materials.append(m)
        for i, uv in enumerate((uv0, uv1, uv0)):
            me.uv_layers.new(name=f"UVMap {i}").uv.foreach_set("vector", uv.astype(np.float32).ravel())
        me.update(calc_edges=True)
        me.validate(clean_customdata=False)
        me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), bool))
        want = max(4, round(len(me.polygons) * share))
        if want < len(me.polygons):
            me = self.less(me, want)
        elif len(me.polygons) == len(faces):
            me.normals_split_custom_set(N.reshape(-1, 3).astype(np.float32))
        self.colour(me, part)
        return me

    def less(self, me, want):
        o = link("less", me)
        mod = o.modifiers.new("less", "DECIMATE")
        mod.ratio, mod.use_collapse_triangulate = want / len(me.polygons), True
        bpy.context.view_layer.update()
        out = bpy.data.meshes.new_from_object(
            o.evaluated_get(bpy.context.evaluated_depsgraph_get()), preserve_all_data_layers=True, depsgraph=bpy.context.evaluated_depsgraph_get()
        )
        out.name = me.name
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(me)
        out.set_sharp_from_angle(angle=0.75)
        return out

    def colour(self, me, part):
        """Occlusion, how far it dents, burn level, and in alpha the lamp number."""
        n = len(me.loops)
        slot = np.empty(len(me.polygons), np.int32)
        me.polygons.foreach_get("material_index", slot)
        slot = np.repeat(slot, 3)
        c = np.tile(np.array([1, 1, 0.36, 1], np.float32), (n, 1))
        for i, m in enumerate(me.materials):
            f = m.shader_properties.filename
            if "vehglass" in f:
                c[slot == i] = (1, 0.3, 1, 0)
            elif "lightsemissive" in f:
                c[slot == i] = (1, 1, 0, LIGHTS.get(part, 0) / 255)
        layer = me.color_attributes.new("Color 1", "BYTE_COLOR", "CORNER")
        layer.data.foreach_set("color_srgb", c.ravel())


def tree(p):
    return BVHTree.FromPolygons(p.reshape(-1, 3).tolist(), np.arange(len(p) * 3).reshape(-1, 3).tolist())


def outside(s, pick):
    """Which of these triangles can be seen from around the car, windows counted as closed."""
    bvh = tree(s.P)
    d = [
        Vector((x, y, z)).normalized()
        for z, ring in ((0.05, 12), (0.6, 8), (1.6, 4))
        for x, y in ((math.cos(a), math.sin(a)) for a in np.arange(ring) * 2 * math.pi / ring)
    ]
    out = np.zeros(len(s.P), bool)
    face = np.cross(s.P[:, 1] - s.P[:, 0], s.P[:, 2] - s.P[:, 0])
    face /= np.maximum(np.linalg.norm(face, axis=1, keepdims=True), 1e-12)
    for i, c, n in zip(pick, s.centre[pick], face[pick]):
        at, n = Vector(c), Vector(n)
        start = at + n * 0.002
        out[i] = any(v.dot(n) > 0.02 and bvh.ray_cast(start, v)[0] is None for v in d)
    return out


def far_shape(s, seen, count, large):
    """The whole car as one closed shape of about `count` triangles, for the farthest level: reducing single parts that far tears them apart.
    Only `large` pieces give it their colour: a handle or a headlight on a single triangle is a bright spike."""
    me = bpy.data.meshes.new("far")
    p = s.P[seen]
    me.from_pydata(p.reshape(-1, 3).tolist(), [], np.arange(len(p) * 3).reshape(-1, 3).tolist())
    o = link("far", me)
    for kind, values in (
        ("WELD", {"merge_threshold": 0.001}),
        ("SOLIDIFY", {"thickness": 0.11, "offset": -1}),
        ("REMESH", {"mode": "VOXEL", "voxel_size": 0.05}),
        ("TRIANGULATE", {}),
    ):
        m = o.modifiers.new(kind, kind)
        for k, v in values.items():
            setattr(m, k, v)
    f = Soup.__new__(Soup)

    def read():
        me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        co, vi = np.empty(len(me.vertices) * 3, np.float32), np.empty(len(me.loops), np.int64)
        me.vertices.foreach_get("co", co)
        me.loops.foreach_get("vertex_index", vi)
        f.V = vi.reshape(-1, 3)
        f.P = co.reshape(-1, 3)[f.V].astype(np.float64)
        return me

    bpy.context.view_layer.update()
    shape = read()
    skin = outside(f, np.arange(len(f.P)))
    bm = bmesh.new()
    bm.from_mesh(shape)
    bmesh.ops.delete(bm, geom=[x for x, k in zip(bm.faces[:], skin) if not k], context="FACES")
    o.modifiers.clear()
    bm.to_mesh(me)
    bm.free()
    m = o.modifiers.new("less", "DECIMATE")
    m.ratio, m.use_collapse_triangulate = min(1, count / max(1, len(me.polygons))), True
    bpy.context.view_layer.update()
    small = read()
    small.set_sharp_from_angle(angle=0.9)
    no = np.empty(len(small.loops) * 3, np.float32)
    small.corner_normals.foreach_get("vector", no)
    f.N = no.reshape(-1, 3, 3)
    ids = np.flatnonzero(seen & large & (s.cls != "rim"))
    ids = ids if len(ids) else np.flatnonzero(seen)
    near = tree(s.P[ids])
    src = ids[[near.find_nearest(Vector(c))[2] for c in f.centre]]
    f.M, f.cls, f.T = s.M[src], s.cls[src].copy(), np.repeat(s.T[src].mean(1, keepdims=True), 3, 1)
    f.cls[np.isin(f.cls, ("light", "plate", "interior", "tire", "rim"))] = "plain"
    bpy.data.objects.remove(o)
    return f


def simple(s, shapes):
    """A soup of plain shapes for the far levels. shapes = [(triangles as points, numbers of the triangles whose look they take)]."""
    f = Soup.__new__(Soup)
    area = np.linalg.norm(np.cross(s.P[:, 1] - s.P[:, 0], s.P[:, 2] - s.P[:, 0]), axis=1)
    rows = []
    for points, ids in shapes:
        keys = list(zip(s.cls[ids], s.M[ids].tolist()))
        most = max(set(keys), key=lambda k: area[ids[[x == k for x in keys]]].sum())
        mine = ids[[x == most for x in keys]]
        at = s.T[mine[area[mine].argmax()]].mean(0)  # one spot of its picture
        rows.append((points, np.full(len(points), most[0], object), np.full(len(points), most[1]), np.tile(at, (len(points), 3, 1))))
    f.P, f.cls, f.M, f.T = (np.concatenate(x) for x in zip(*rows))
    f.V = np.arange(len(f.P) * 3).reshape(-1, 3)
    n = np.cross(f.P[:, 1] - f.P[:, 0], f.P[:, 2] - f.P[:, 0])
    f.N = np.repeat((n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12))[:, None], 3, 1)
    return f


def box_around(points):
    """Twelve triangles around a small part, turned about the upright axis so that they fit it best."""

    def turned(a):
        q = points @ np.array([[math.cos(a), math.sin(a), 0], [-math.sin(a), math.cos(a), 0], [0, 0, 1]])
        return q.min(0), q.max(0)

    angle = min(np.arange(0, 90, 5) * math.pi / 180, key=lambda a: np.prod((np.subtract(*turned(a)[::-1]))[:2]))
    ends = np.array(turned(angle))
    corner = np.array([[ends[x][0], ends[y][1], ends[z][2]] for x in (0, 1) for y in (0, 1) for z in (0, 1)])
    corner = corner @ np.array([[math.cos(angle), -math.sin(angle), 0], [math.sin(angle), math.cos(angle), 0], [0, 0, 1]])
    quads = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    return corner[[t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))]]


def drum(s, ids, w, n=14):
    """A wheel for the far level: a tyre and a disc. Reducing the spokes that far leaves a star."""
    r, half, (cx, cy, cz) = w["radius"], w["width"] / 2, w["centre"]
    a = np.arange(n) * 2 * math.pi / n
    ring = lambda x, q: np.stack([np.full(n, cx + x), cy + q * np.cos(a), cz + q * np.sin(a)], 1)  # noqa: E731

    def band(p, q):
        p1, q1 = np.roll(p, -1, 0), np.roll(q, -1, 0)
        return np.concatenate([np.stack([p, p1, q1], 1), np.stack([p, q1, q], 1)])

    left, right = (ring(x, r) for x in (-half, half))
    inner = [ring(x, 0.68 * r) for x in (-half, half)]
    middle = [np.tile([[cx + x, cy, cz]], (n, 1)) for x in (-half * 0.7, half * 0.7)]
    tyre = np.concatenate([band(right, left), band(left, inner[0]), band(inner[1], right)])
    discs = np.concatenate([np.stack([p, np.roll(p, -1, 0), m], 1) for p, m in zip(inner, middle)])
    for shape in (tyre, discs):  # everything looks away from the middle
        up = np.cross(shape[:, 1] - shape[:, 0], shape[:, 2] - shape[:, 0])
        wrong = (up * (shape.mean(1) - (cx, cy, cz))).sum(1) < 0
        shape[wrong] = shape[wrong][:, ::-1]
    far = np.hypot(*(s.centre[ids] - (cx, cy, cz))[:, 1:].T) > 0.72 * r
    return simple(s, [(tyre, ids[far] if far.any() else ids), (discs, ids[~far] if (~far).any() else ids)])


def joined(meshes):
    objects = [link(m.name, m) for m in meshes]
    select(*objects)
    if len(objects) > 1:
        bpy.ops.object.join()
    me = objects[0].data
    bpy.data.objects.remove(objects[0])
    return me


# ---- collision ----------------------------------------------------------------------------------------------------------------------------------


def hull(points, directions):
    """Convex shape around the points, made of the outermost point in each direction."""
    golden = math.pi * (3 - math.sqrt(5))
    k = np.arange(directions)
    z = 1 - 2 * (k + 0.5) / directions
    r = np.sqrt(1 - z * z)
    d = np.stack([r * np.cos(golden * k), r * np.sin(golden * k), z], 1)
    d = np.concatenate([d, [(a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]])
    pts = points[np.unique((points @ d.T).argmax(0))]
    bm = bmesh.new()
    for p in pts:
        bm.verts.new(p)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.01)
    res = bmesh.ops.convex_hull(bm, input=bm.verts[:])
    bmesh.ops.delete(bm, geom=list({v for v in (*res["geom_interior"], *res["geom_unused"]) if isinstance(v, bmesh.types.BMVert)}), context="VERTS")
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.verts.index_update()
    out = np.array([v.co[:] for v in bm.verts]), np.array([[v.index for v in f.verts] for f in bm.faces]).reshape(-1, 3)
    bm.free()
    return out


def merged(shapes):
    verts, faces, n = [], [], 0
    for v, f in shapes:
        if len(f) >= 4:
            verts.append(v), faces.append(f + n)
            n += len(v)
    return np.concatenate(verts), np.concatenate(faces)


def pane(points):
    """Four triangles over a window: its corners and the middles of the long edges."""
    a, b = points.min(0), points.max(0)
    flat = 0 if (b - a)[0] == (b - a).min() else 1
    u, v = (1, 2) if flat == 0 else (0, 2) if (b - a)[2] > 0.12 else (0, 1)
    q = (points[:, [u, v]] - a[[u, v]]) / np.maximum((b - a)[[u, v]], 1e-3)
    pick = lambda x, y: points[np.hypot(q[:, 0] - x, q[:, 1] - y).argmin()]  # noqa: E731
    return np.array([pick(0, 0), pick(0.5, 0), pick(1, 0), pick(0, 1), pick(0.5, 1), pick(1, 1)]), np.array(
        [(0, 1, 4), (0, 4, 3), (1, 2, 5), (1, 5, 4)]
    )


def shell_shapes(s, wheel):
    """The body as a few convex pieces: below the windows, the roof, and the posts between, so shots pass through open windows."""
    floor = wheel["wheel_lf"]["centre"][2] - wheel["wheel_lf"]["radius"] + GROUND_GAP
    solid = ~np.isin(s.part, list(wheel)) & (s.part != "steeringwheel") & (s.cls != "interior")
    pts = s.P[solid & (s.cls != "glass")].reshape(-1, 3).copy()
    top = float(np.quantile(pts[:, 2], 0.995)) + 0.01  # an aerial is not a roof
    pts[:, 2] = np.clip(pts[:, 2], floor, top)
    panes = [s.P[s.part == w].reshape(-1, 3) for w in (*WINDOWS, "windscreen", "windscreen_r") if (s.part == w).any()]
    if not panes:
        return [hull(pts, 64)]
    belt = float(np.median([p[:, 2].min() for p in panes]))
    out = [hull(pts[pts[:, 2] < belt + 0.05], 44)]
    roof = pts[pts[:, 2] > top - 0.16 * (top - floor)]
    out.append(hull(roof, 16))
    posts = pts[(pts[:, 2] > belt) & (np.abs(pts[:, 0]) > 0.3)]
    rows = np.sort(posts[:, 1])
    gaps = np.flatnonzero(np.diff(rows) > 0.12)
    for right in (False, True):
        side = posts[(posts[:, 0] > 0) == right]
        for part in np.split(side[side[:, 1].argsort()], np.searchsorted(np.sort(side[:, 1]), rows[gaps] + 1e-6)):
            if len(part) > 8 and np.ptp(part[:, 1]) < 0.75 and np.ptp(part[:, 2]) > 0.1:
                out.append(hull(part, 10))
    return out


def collisions(frag, s, wheel, bones):
    body = merged(shell_shapes(s, wheel))
    for n in ("chassis", "chassis_lowlod"):
        frag.bound(n, "sollumz_bound_geometry", *body, "CAR_METAL", MASS[n])
    lo, hi = body[0].min(0), body[0].max(0)
    corners = np.array([(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    frag.bound(
        "chassis_dummy",
        "sollumz_bound_box",
        corners * (0.95, 0.95, 1),
        [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)],
        "CAR_METAL",
        MASS["chassis_dummy"],
    )
    for p in sorted(set(s.part)):
        at = bones[p][1] if p in bones else None
        pts = s.P[s.part == p].reshape(-1, 3)
        if p in WINDOWS or p.startswith("windscreen"):
            v, f = pane(pts)
            frag.bound(p, "sollumz_bound_geometry", v - at, f, "CAR_GLASS_MEDIUM", MASS["window"])
        elif p in DOORS or p in ("bonnet", "boot", "bumper_f", "bumper_r") or p.startswith(("wing_", "extra_")):
            if p in DOORS:  # the frame around the window stays open
                panes = [w for w, d in WINDOWS.items() if d == p and (s.part == w).any()]
                if panes:
                    low = s.P[s.part == panes[0]].reshape(-1, 3)[:, 2].min()
                    pts = pts[pts[:, 2] < low + 0.04]
            frag.bound(p, "sollumz_bound_geometry", *_moved(hull(pts, 14), at), "CAR_METAL", MASS.get(p) or MASS[p.split("_")[0]])
    for n, w in wheel.items():
        frag.bound(n, "sollumz_bound_disc", *cylinder(w["radius"], w["width"]), "RUBBER", MASS["wheel"])


def _moved(shape, at):
    return shape[0] - at, shape[1]


def cylinder(r, w, n=24):
    a = np.arange(n) * 2 * math.pi / n
    ring = np.stack([np.zeros(n), r * np.cos(a), r * np.sin(a)], 1)
    verts = np.concatenate([ring + (-w / 2, 0, 0), ring + (w / 2, 0, 0)])
    faces = [f for i in range(n) for f in ((i, (i + 1) % n, n + (i + 1) % n), (i, n + (i + 1) % n, n + i))]
    faces += [(0, i + 1, i) for i in range(1, n - 1)] + [(n, n + i, n + i + 1) for i in range(1, n - 1)]
    return verts, faces


# ---- all of it ------------------------------------------------------------------------------------------------------------------------------------


def budgets(total):
    hi = min(total, args["triangles"])
    high = max(0.35 * hi, min(0.7 * hi, 12000))
    return {"very_high": hi, "high": high, "medium": 0.35 * high, "low": 0.12 * high, "very_low": min(0.07 * high, 900)}


def main():
    load(args.get("file"))
    s = Soup()
    kind = kinds(s)
    skip = np.array([k == "skip" for k in kind])[s.O]
    if skip.all():
        raise ValueError("every object of the file is left out by its name")
    if skip.any():
        notes.append("left out: " + ", ".join(c[0] for c, k in zip(s.objects, kind) if k == "skip"))
        s.keep(~skip)
    turn(s, kind)
    scale(s)
    s.weld()
    cls = classes(s, kind)
    wheel = wheels(s, kind)
    mid = np.mean([w["centre"] for w in wheel.values()], 0)
    move = np.array([-mid[0], -mid[1], SK["car"]["wheel_z"] - mid[2]])
    s.P += move
    for w in wheel.values():
        w["centre"] = w["centre"] + move
    have = assign(s, kind, cls, wheel)
    counts = Counter(s.part)
    names = defaultdict(set)
    for p, o in {(a, int(b)) for a, b in zip(s.part, s.O)}:
        names[p].add(s.objects[o][0])
    report = {
        "decided": decided,
        "notes": notes,
        "triangles": len(s.part),
        "parts": dict(sorted(counts.items())),
        "objects": len(s.objects),
        "materials": {(m.name if m else "none"): c for m, c in zip(s.materials, cls)},
        "wheel": {
            "radius": round(wheel["wheel_lf"]["radius"], 4),
            "width": round(wheel["wheel_lf"]["width"], 4),
            "rear_radius": round(wheel["wheel_lr"]["radius"], 4),
        },
    }
    if args.get("inspect"):
        done({**report, "from": {p: sorted(v)[:6] for p, v in sorted(names.items())}})
        return
    OUT.mkdir(parents=True, exist_ok=True)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    bones = skeleton(s, wheel, have)
    parts = [p for p in sorted(counts) if p not in wheel]
    solid = {
        p
        for p in parts
        if p in DOORS
        or p in WINDOWS
        or p in ("bonnet", "boot", "windscreen", "windscreen_r", "bumper_f", "bumper_r")
        or p.startswith(("wing_", "extra_"))
    }
    frag = Fragment(bones, solid | {"chassis", "chassis_dummy", "chassis_lowlod", *wheel})
    mats = Materials(s)
    mesher = Mesher(s, mats)
    wanted = budgets(sum(counts[p] for p in parts))
    total = sum(counts[p] for p in parts)
    made = Counter()
    piece = connected(s.V)
    lows, highs = np.full((piece.max() + 1, 3), np.inf), np.full((piece.max() + 1, 3), -np.inf)
    np.minimum.at(lows, piece, s.P.min(1))
    np.maximum.at(highs, piece, s.P.max(1))
    reach = np.linalg.norm(highs - lows, axis=1)[piece]
    body = ~np.isin(s.part, list(wheel))
    seen = outside(s, np.arange(len(s.P)))

    def tiny(ids, most):
        """{piece: triangles} of the small parts with fewer than `most` triangles: reduced any further they would be spikes."""
        near = np.unique(piece[ids[(reach[ids] < 0.6) & (s.cls[ids] != "glass")]])
        return {k: i for k in near if 12 < len(i := ids[piece[ids] == k]) < most}

    def around(pieces, part, far):
        """The mesh of boxes that stands for them."""
        if not pieces:
            return []
        soup = simple(s, [(box_around(s.P[i].reshape(-1, 3)), i) for i in pieces.values()])
        m = Mesher(soup, mats)
        m.lo, m.hi = mesher.lo, mesher.hi
        return [m.build(f"{part}_boxes", np.arange(len(soup.P)), part, 0, 1, far)]

    for p in parts:
        ids = np.flatnonzero(s.part == p)
        meshes = {}
        for lod in LODS[:3]:
            share = max(4, len(ids) * wanted[lod] / total) / len(ids)
            boxed = tiny(ids, 24 / share) if lod == "medium" else {}
            rest = ids[~np.isin(piece[ids], list(boxed))]
            found = [mesher.build(f"{p}_{lod}", rest, p, 0, min(1, share))] if len(rest) else []
            meshes[lod] = joined(found + around(boxed, p, False))
        small, use = 0.12, ids[seen[ids]]
        want = max(4, len(use) * wanted["low"] / max(1, seen[body].sum()))
        boxed = tiny(use, 9999)
        use = use[~np.isin(piece[use], list(boxed))]
        low = around({k: i for k, i in boxed.items() if reach[i[0]] > 0.14}, p, True)
        while small < 2:  # only what is seen from outside, and small loose pieces go first: reducing never removes a piece
            use = use[reach[use] > small]
            if not len(use):
                break
            me = mesher.build(f"{p}_low", use, p, 0, min(1, want / len(use)), True)
            if len(me.polygons) < 1.4 * want + 12:
                break
            small *= 1.6
        if len(use) or low:
            meshes["low"] = joined(([me] if len(use) else []) + low)
        if p == "bodyshell":
            far = far_shape(s, seen, wanted["very_low"], reach > 0.6)
            meshes["very_low"] = Mesher(far, mats).build("far", np.arange(len(far.P)), p, 0, 1, True)
        for lod, me in meshes.items():
            made[lod] += len(me.polygons)
        frag.model(p + ".mesh", p, meshes)
    rear = not decided["wheels"].startswith("cut") and (
        abs(wheel["wheel_lr"]["radius"] / wheel["wheel_lf"]["radius"] - 1) > 0.03
        or abs(wheel["wheel_lr"]["width"] / wheel["wheel_lf"]["width"] - 1) > 0.06
    )
    for n in ("wheel_lf", "wheel_lr") if rear else ("wheel_lf",):
        ids = np.flatnonzero(s.part == n)
        caps = {"very_high": 9000, "high": 2500, "medium": 700}
        meshes = {k: mesher.build(f"{n}_{k}", ids, n, wheel[n]["centre"], min(1, c / len(ids))) for k, c in caps.items()}
        soup = drum(s, ids, wheel[n])
        meshes["low"] = Mesher(soup, mats).build(f"{n}_low", np.arange(len(soup.P)), n, wheel[n]["centre"], 1, True)
        frag.model(n + ".mesh", n, meshes, wheel=True)
    collisions(frag, s, wheel, bones)
    files = mats.finish()
    bpy.context.view_layer.update()
    select(frag.root)
    bpy.ops.sollumz.export_assets(
        directory=str(OUT), direct_export=True, use_custom_settings=True, target_formats={"CWXML"}, target_versions={"GEN8"}, limit_to_selected=True
    )
    done(
        {
            **report,
            "bones": len(bones),
            "lods": {("hi" if k == "very_high" else k): v for k, v in made.items()},
            "textures": files,
            "files": sorted(p.name for p in OUT.glob("*.xml")),
        }
    )


main()
