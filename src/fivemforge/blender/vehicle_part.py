"""Makes tuning parts for a finished vehicle: each one a small fragment with a single bone, placed on the car it is made for. For vehicles/parts.py.

args: folder, name (the car, as for vehicle_edit.py), out, texture, slot, bone (of the car the parts hang on), hide [bones the parts switch off],
items [{"name": "viper_spoiler_1", "file": "ducktail.glb" or null, "make": "wing" or null, "at": [x, y, z] or null, "paint": [...], ...}]
Writes <item>.yft.xml and PNG textures into `out`.
"""

import bpy
import numpy as np
from forge_bl import args, done
from mathutils import Vector
from vehicle_base import OUT, notes, select, tree
from vehicle_brought import Brought, options
from vehicle_frame import Fragment
from vehicle_open import Car
from vehicle_shapes import add, join, rod, rounded

INSIDE = ("trim", "ornaments", "dashboard", "dials", "seats", "steering_wheel", "shifter", "rollcage")
WHOLE = {  # slots whose part takes the place of another one: where that is
    "bumper_f": "bumper_f",
    "bumper_r": "bumper_r",
    "bonnet": "bonnet",
    "wing_l": "wing_lf",
    "wing_r": "wing_rf",
    "seats": "seat_dside_f",
    "steering_wheel": "steeringwheel",
    "door_l": "door_dside_f",
    "door_r": "door_pside_f",
    "trunk": "boot",
    "engine_block": "engineblock",
}
AT_BONE = {
    "exhaust": "exhaust",
    "plate_holder": "platelight",
    "dials": "dials",
    "speakers": "boot",
    "hydraulics": "boot",
    "air_filter": "engine",
    "struts": "engine",
}


class Skin:
    """Where the outside of the car is."""

    def __init__(self, car):
        self.car = car
        self.tris = car.triangles(None, r"^(wheel_|hub_|suspension_|transmission_|seat_|steering|extra_|misc_[a-z]$)")
        self.bvh = tree(self.tris)
        self.lo, self.hi = self.tris.reshape(-1, 3).min(0), self.tris.reshape(-1, 3).max(0)
        self.half = (self.hi[0] - self.lo[0]) / 2

    def ray(self, start, way):
        return self.bvh.ray_cast(Vector(start), Vector(way))[0]

    def top(self, x, y):
        hit = self.ray((x, y, self.hi[2] + 1), (0, 0, -1))
        return hit.z if hit else None

    def end(self, x, z, front):
        s = 1 if front else -1
        hit = self.ray((x, s * 20, z), (0, -s, 0))
        return hit.y if hit else None

    def side(self, y, z, s):
        hit = self.ray((s * 10, y, z), (-s, 0, 0))
        return hit.x if hit else None

    def deck(self):
        """(y, z) of the rear edge of the boot lid at the middle of the car: the first high point seen from behind."""
        rows = [(y, z) for y in np.arange(self.lo[1] + 0.01, self.lo[1] + 0.9, 0.02) if (z := self.top(0.12, y)) is not None]
        best = max(z for y, z in rows if y < self.lo[1] + 0.45)
        return next((y, z) for y, z in rows if z > best - 0.05)

    def roof(self):
        """(rear, front, height) of the roof."""
        rows = [(y, z) for y in np.arange(self.lo[1], self.hi[1], 0.05) if (z := self.top(0.12, y)) is not None]
        high = max(z for _, z in rows)
        flat = [y for y, z in rows if z > high - 0.10]
        return min(flat), max(flat), high


# ---- where a brought model goes ------------------------------------------------------------------------------------------------------


def spot(skin, slot, size, bone):
    """(middle, sentence) for a model that was not made on this car."""
    x, y, z = size / 2
    car = skin.car
    if slot == "spoiler":
        ey, _ = skin.deck()
        ground = max(t for a in (-0.5, -0.2, 0.2, 0.5) if (t := skin.top(a * skin.half, ey + 0.08)) is not None)
        return (0, ey + y - 0.04, ground + z - 0.01), "on the rear edge of the boot"
    if slot == "roof":
        a, b, _ = skin.roof()
        ground = max(t for k in (-0.6, 0, 0.6) if (t := skin.top(min(x, 0.6) * k, (a + b) / 2)) is not None)
        return (0, (a + b) / 2, ground + z - 0.01), "on the middle of the roof"
    if slot in ("bumper_f", "grille", "vanity_plate") or slot == "bumper_r":
        front = slot != "bumper_r"
        low = skin.lo[2] + (z + 0.01 if slot.startswith("bumper") else 0.45 * (skin.hi[2] - skin.lo[2]))
        ey = skin.end(0.05, low, front) or (skin.hi[1] if front else skin.lo[1])
        return (0, ey + (0.02 - y if front else y - 0.02), low), "at the " + ("front" if front else "rear")
    if slot == "skirts":
        return (0, 0, skin.lo[2] + z), "along the lower edge of the doors"
    if slot in AT_BONE and car.bone(AT_BONE[slot]):
        return tuple(car.at(AT_BONE[slot])), f"at the bone {AT_BONE[slot]}"
    if slot in INSIDE and car.bone("seat_dside_f"):
        at = car.at("seat_dside_f")
        return (0, at.y + 0.6, at.z + 0.35), "in front of the seats"
    return tuple(car.at(bone)), f"at the bone {bone}"


def place(skin, b, slot, bone, at):
    """Leave a part that was modelled on this car, move any other to its slot. -> what was done"""
    a, z = b.s.box()
    units = b.units(8)
    if at is not None:
        if at[2] == "top":
            height = skin.top(at[0], at[1])
            if height is None:
                raise ValueError(
                    f"there is nothing of the car at {at[0]:g},{at[1]:g}. It reaches from {skin.lo.astype(float).round(2).tolist()} to {skin.hi.astype(float).round(2).tolist()}"
                )
            at = [at[0], at[1], height + float(b.size[2]) / 2 - 0.01]
        return "; ".join(x for x in (units, b.fit(a, z, at=at)) if x)
    a, z = b.s.box()
    size, middle = z - a, (a + z) / 2
    old = skin.car.box(rf"^{WHOLE[slot]}$") if slot in WHOLE else None
    if old:
        said = b.fit(*old, grow=True)
        return "; ".join(x for x in (units, said) if x)
    to, words = spot(skin, slot, size, bone)
    if np.linalg.norm(middle) > 0.25 and (np.abs(middle - np.array(to)) < (0.6, 0.7, 0.5)).all():
        return "; ".join(x for x in (units, "it stays where it was modelled") if x)
    b.s.move(np.array(to) - middle)
    return "; ".join(x for x in (units, f"put {words}: {', '.join(f'{v:.2f}' for v in to)}") if x)


# ---- parts the forge draws itself --------------------------------------------------------------------------------------------------------


def sweep(name, rows, *mats):
    """A band through equal rings of points, closed at both ends."""
    import bmesh

    bm = bmesh.new()
    rings = [[bm.verts.new(p) for p in row] for row in rows]
    n = len(rings[0])
    for a, b in zip(rings, rings[1:]):
        for i in range(n):
            bm.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
    bm.faces.new(rings[0])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return add(name, bm, *mats)


def lip(skin):
    """A small edge that follows the boot."""
    ey, _ = skin.deck()
    rows = []
    for x in np.linspace(-0.8, 0.8, 13) * skin.half:
        k = 1 - (x / skin.half) ** 2 * 0.25
        tops = [(y, z) for y in np.arange(ey - 0.06, ey + 0.35, 0.01) if (z := skin.top(x, y)) is not None]
        if not tops:
            continue
        level = max(z for _, z in tops[:14])
        y, z = next((y, z) for y, z in tops if z > level - 0.04)
        rows.append(
            [(x, y + 0.13, skin.top(x, y + 0.13) or z), (x, y - 0.015, z + 0.05 * k), (x, y - 0.025, z + 0.045 * k), (x, y + 0.005, z - 0.01)]
        )
    return [sweep("lip", rows, "paint")]


def wing(skin, high=0.17, chord=0.24, share=0.86, plates=False):
    ey, _ = skin.deck()
    y, w = ey + 0.06, share * skin.half
    ground = max(t for a in (-0.45, 0, 0.45) if (t := skin.top(a * skin.half, y + 0.05)) is not None)
    profile = [(-0.5, 0.030), (-0.44, 0.036), (0, 0.022), (0.42, 0.0), (0.5, -0.004), (0.42, -0.012), (0, -0.004), (-0.44, 0.018)]
    out = [sweep("wing", [[(x, y + p * chord, ground + high + q * chord / 0.24) for p, q in profile] for x in np.linspace(-w, w, 9)], "paint")]
    for s in (-1, 1):
        x = s * 0.5 * skin.half
        foot = skin.top(x, y + 0.04) or ground
        leg = rounded((0.018, 0.13, ground + high - foot + 0.02), (x, y + 0.03, (foot + ground + high) / 2), 0.006, 2)
        out.append(add("leg", leg, "trim"))
        if plates:
            out.append(add("plate", rounded((0.012, chord * 1.15, 0.17), (s * (w + 0.006), y, ground + high - 0.005), 0.005, 2), "paint"))
    return out


def splitter(skin):
    """A board below the front bumper, in the outline of the front."""
    z, inner, outer = skin.lo[2], [], []
    for x in np.linspace(-0.93, 0.93, 17) * skin.half:
        ys = [y for h in (0.03, 0.07, 0.12) if (y := skin.end(x, z + h, True)) is not None]
        if ys:
            outer.append((x, max(ys) + 0.05))
    if len(outer) < 5:
        raise ValueError("the front of this car could not be followed")
    outer = [(x, max(y, skin.hi[1] - 0.75)) for x, y in outer]
    inner = [(x, y - 0.30) for x, y in outer]
    rows = [[(x, y, z - 0.012), (x, y, z + 0.004), (x, b, z + 0.004), (x, b, z - 0.012)] for (x, y), (_, b) in zip(outer, inner)]
    return [sweep("splitter", rows, "trim")]


def skirts(skin):
    car, out = skin.car, []
    f, r = (car.at(n).y for n in ("wheel_lf", "wheel_lr"))
    tyre = car.triangles(r"^wheel_")
    radius = float(np.ptp(tyre[..., 2])) / 2 if len(tyre) else 0.33
    for s in (-1, 1):
        rows = []
        for y in np.linspace(r + radius + 0.10, f - radius - 0.10, 9):
            xs = [x for h in (0.03, 0.06, 0.10, 0.14) if (x := skin.side(y, skin.lo[2] + h, s)) is not None]
            if not xs:
                continue
            x, z = max(xs, key=abs), skin.lo[2]
            rows.append(
                [
                    (x - s * 0.06, y, z + 0.06),
                    (x + s * 0.03, y, z + 0.045),
                    (x + s * 0.055, y, z + 0.005),
                    (x + s * 0.05, y, z - 0.02),
                    (x - s * 0.06, y, z - 0.02),
                ]
            )
        if len(rows) < 3:
            raise ValueError("the sides of this car could not be followed")
        out.append(sweep(f"skirt{s}", rows, "paint"))
    return out


def rollcage(skin):
    """Bars behind the front seats, along the roof and to the rear, a hand's width inside the panels."""
    car = skin.car
    if not car.bone("seat_dside_f"):
        raise ValueError("a roll cage needs a cabin with a driver's seat")
    seat = car.at("seat_dside_f")
    y, floor = seat.y - 0.38, seat.z - 0.25

    def above(x, yy):
        hit = skin.ray((x, yy, seat.z + 0.35), (0, 0, 1))
        return (hit.z if hit else skin.hi[2]) - 0.055

    def across(yy, z):
        hits = [abs(h.x) for s in (-1, 1) if (h := skin.ray((0, yy, z), (s, 0, 0)))]
        return (min(hits) if hits else skin.half) - 0.07

    front = seat.y + 0.42
    w, up = across(y, seat.z + 0.35), {k: above(0, k) for k in (y, front)}
    n = min(across(y, up[y] - 0.12), w * 0.85)
    m = min(across(front, up[front] - 0.10), n)
    hoop = [
        (-w, y, floor),
        (-w, y, seat.z + 0.35),
        (-n, y, up[y] - 0.08),
        (-n + 0.09, y, up[y]),
        (n - 0.09, y, up[y]),
        (n, y, up[y] - 0.08),
        (w, y, seat.z + 0.35),
        (w, y, floor),
    ]
    bars = list(zip(hoop, hoop[1:])) + [((-w, y, seat.z + 0.30), (w, y, seat.z + 0.30)), ((-n + 0.05, y, up[y]), (w, y, floor + 0.1))]
    for s in (-1, 1):
        bars.append(((s * (n - 0.05), y, up[y] - 0.02), (s * (m - 0.05), front, up[front])))
        back = y - 0.75
        bars.append(((s * (n - 0.03), y, up[y] - 0.05), (s * n * 0.9, back, floor + 0.20)))
    bars.append(((-m + 0.05, front, up[front]), (m - 0.05, front, up[front])))
    bm = rod(*bars[0], 0.019)
    for a, b in bars[1:]:
        join(bm, rod(a, b, 0.019))
    return [add("cage", bm, "steel")]


def roofrack(skin):
    a, b, _ = skin.roof()
    a, b = a + 0.12, b - 0.12
    w = 0.62 * skin.half
    out, bars = [], np.linspace(a, b, max(3, round((b - a) / 0.32)))
    level = {y: max(t for x in (-w, 0, w) if (t := skin.top(x, y)) is not None) + 0.07 for y in bars}
    for s in (-1, 1):
        rail = rod((s * w, a - 0.05, level[bars[0]]), (s * w, b + 0.05, level[bars[-1]]), 0.014)
        for y in (bars[0], bars[len(bars) // 2], bars[-1]):
            join(rail, rod((s * w, y, (skin.top(s * w, y) or level[y] - 0.07) - 0.01), (s * w, y, level[y]), 0.016))
        out.append(add(f"rail{s}", rail, "trim"))
    for y in bars:
        out.append(add("bar", rounded((2 * w, 0.045, 0.016), (0, y, level[y] + 0.012), 0.006, 2), "steel"))
    return out


MAKE = {
    "lip": lip,
    "wing": wing,
    "race_wing": lambda s: wing(s, 0.30, 0.30, 0.97, True),
    "splitter": splitter,
    "skirts": skirts,
    "rollcage": rollcage,
    "roofrack": roofrack,
}


# ---- the files ---------------------------------------------------------------------------------------------------------------------------------


def fragment(name, meshes, solid):
    frag = Fragment({name: (None, (0, 0, 0), None, None)}, {name}, name)
    for k, far in (("high", 5), ("med", 15), ("low", 9998), ("vlow", 9998)):
        setattr(frag.drawable.drawable_properties, "lod_dist_" + k, far)
    frag.model(name + ".model", name, meshes)
    v, f = solid
    frag.bound(name, "sollumz_bound_geometry", v, f, "CAR_METAL", 5)
    bpy.context.view_layer.update()
    select(frag.root)
    bpy.ops.sollumz.export_assets(
        directory=str(OUT), direct_export=True, use_custom_settings=True, target_formats={"CWXML"}, target_versions={"GEN8"}, limit_to_selected=True
    )
    for o in (*frag.root.children_recursive, frag.root):
        bpy.data.objects.remove(o)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    car = Car(args["folder"], args["name"])
    bone = car.need(args["bone"])
    for n in args.get("hide") or []:
        car.need(n)
    skin, slot = Skin(car), args["slot"]
    inverse = bone.matrix_local.inverted()
    rows, textures = [], {}
    for item in args["items"]:
        options(item)
        name = item["name"]
        drawn = MAKE[item["make"]](skin) if item.get("make") else None
        b = Brought(item.get("file"), name, car, bone.name, drawn)
        where = "drawn on this car" if drawn else place(skin, b, slot, bone.name, item.get("at"))
        a, z = b.s.box()
        old = skin.car.box(rf"^{WHOLE[slot]}$") if slot in WHOLE else None
        replaces = item.get("make") is None
        if old:  # a scoop on the bonnet leaves the bonnet where it is
            there = old[1] - old[0]
            replaces = replaces and bool(((z - a) >= 0.55 * there)[np.argsort(there)[1:]].all())
        reach = max(float(np.linalg.norm(np.maximum(0, np.maximum(skin.lo - a, z - skin.hi)))), 0)
        if (a > skin.hi + 0.3).any() or (z < skin.lo - 0.3).any():
            notes.append(f"{name} does not touch the car: it reaches from {a.astype(float).round(2).tolist()} to {z.astype(float).round(2).tolist()}")
        elif reach > 0.8:
            notes.append(f"{name} stands out {reach:.1f} m from the car")
        meshes = b.meshes(very_high=False)
        for me in meshes.values():
            me.transform(inverse)
        v, f = b.hull(24)
        if len(f) < 4:
            raise ValueError(f"{name} is flat. A part needs some thickness")
        fragment(name, meshes, ([(inverse @ Vector(p))[:] for p in v], f))
        textures.update(b.finish())
        rows.append(
            {
                "name": name,
                "where": where,
                "size": (z - a).round(3).tolist(),
                "triangles": {k: len(me.polygons) for k, me in meshes.items()},
                "paint": b.paint,
                "replaces": replaces,
            }
        )
    done({"parts": rows, "notes": notes, "textures": textures, "files": sorted(p.name for p in OUT.glob("*.xml")), "bone_at": bone.head_local[:]})


main()
