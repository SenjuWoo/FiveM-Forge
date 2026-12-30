"""Changes a finished vehicle: opens its files, does the jobs in order, writes them again. For vehicles/reshape.py.

args: folder (<name>.yft.xml, maybe <name>_hi.yft.xml, folders of the same names with the textures), name, out, texture (largest side), jobs:
  {"do": "scale", "by": [1.05, 1.05, 1.05]}   or  "to": [length or null, width, height]
  {"do": "lower", "by": 0.05}                 {"do": "track", "front": 0.03, "rear": 0.03}
  {"do": "wheels", "file": "rim.glb", "radius": null, "flip": false}    or  "folder" and "name" of another opened vehicle
  {"do": "remove", "parts": ["boot"]}         {"do": "bone", "name": "siren1", "at": [0, 0, 1.4]}
  {"do": "part", "name": "wing_lf", "file": "x.glb", "at": null}        a new mesh for a part, or a new part such as extra_3
  {"do": "paint", "what": "bonnet", "layer": "SECONDARY"}               a part, a layer, a texture or `all`
  {"do": "glass", "material": "CAR_GLASS_BULLETPROOF"}
  {"do": "script", "file": "change.py"}
Files made on the way are PNG in `out`; the answer lists them under `textures`.
"""

import re
from pathlib import Path

import bmesh
import bpy
import numpy as np
from forge_bl import args, done
from mathutils import Vector
from vehicle_base import OUT, link, notes, tree
from vehicle_brought import Brought, options
from vehicle_open import Car

LEFT = re.compile(r"_l[fmr]\d?$")
WHEELS = re.compile(r"(wheel|hub|suspension|transmission)_")
BODY = r"^(?!wheel_)"
PAINTABLE = re.compile(r"paint|mesh|interior|detail|shuts|badges|tire")
textures, said = {}, []


def scale(car, job):
    k = job.get("by")
    if not k:
        a, b = car.box(BODY)
        now, want = (b - a)[[1, 0, 2]], job["to"]
        first = next(w / n for w, n in zip(want, now) if w)
        length, width, height = (w / n if w else first for w, n in zip(want, now))
        k = (width, length, height)
    if min(k) < 0.3 or max(k) > 3:
        raise ValueError(f"a factor of {min(k):.2f} to {max(k):.2f}. Sizes are in metres, factors around 1: 1.05 is five per cent larger")
    car.scale(k)
    said.append(f"width x{k[0]:.3f}, length x{k[1]:.3f}, height x{k[2]:.3f}; seats and steering wheel keep their size")


def lower(car, job):
    by, names = float(job["by"]), [b.name for b in car.root.data.bones if WHEELS.match(b.name.lower())]
    if not any(n.lower().startswith("wheel_") for n in names):
        raise ValueError("this model has no wheels to move")
    roof = wheel_room(car)
    car.shift({n: (0, 0, by) for n in names})
    said.append(f"body {abs(by) * 100:.0f} cm {'lower' if by > 0 else 'higher'} on its wheels")
    if by > 0 and roof is not None and 0 < roof < by:  # 0 and less: something else hangs in the arch, and nothing can be said
        notes.append(f"the tyres may touch the body: there were about {roof * 100:.0f} cm above them; look at the wheels in the picture")


def wheel_room(car):
    """How far the front wheel can go up until the tyre meets the wheel arch, in metres."""
    wheel = next((car.at(n) for n in ("wheel_lf", "wheel_lr") if car.bone(n)), None)
    tyre = car.triangles(r"^wheel_")
    if wheel is None or not len(tyre):
        return None
    r = float(np.ptp(tyre[..., 2])) / 2
    body = car.triangles(BODY, r"^(hub|suspension|transmission|seat|steering)")
    c = body.mean(1)
    y, z = c[:, 1] - wheel.y, c[:, 2] - wheel.z
    near = (np.abs(c[:, 0] - wheel.x) < 0.1) & (np.abs(y) < 0.9 * r) & (z > 0) & (np.hypot(y, z) > 0.95 * r)  # nearer is brake, not arch
    return float((z[near] - np.sqrt(r * r - y[near] ** 2)).min()) if near.any() else None


def track(car, job):
    front, rear = float(job.get("front") or 0), float(job.get("rear") or 0)
    moves = {}
    for b in car.root.data.bones:
        low = b.name.lower()
        if re.match(r"(wheel|hub)_[lr]", low):
            by = front if re.search(r"_[lr]f$", low) else rear
            moves[b.name] = (-by if LEFT.search(low) else by, 0, 0)
    if len(moves) < 2:
        raise ValueError("this model has no wheels on two sides")
    car.shift(moves)
    said.append(f"wheels {front * 100:.0f} cm further out in front, {rear * 100:.0f} cm at the rear, on each side")


def wheels(car, job):
    old = {n: o for o in car.models() if o.sollumz_is_physics_child_mesh and (n := (car.holder(o) or "").lower()).startswith("wheel_")}
    if not old:
        raise ValueError("this model has no wheels")
    def flat(o):
        return np.array([v.co[:] for v in o.data.vertices])
    size = {n: np.ptp(flat(o), axis=0) for n, o in old.items()}
    where = {n: car.holder(o) for n, o in old.items()}
    for n, o in old.items():
        want = float(job.get("radius") or size[n][2] / 2)
        if job.get("folder"):  # wheels of another vehicle, with all of their levels
            meshes = other_wheel(job, n)
            r = np.ptp(np.array([v.co[:] for v in meshes["high"].vertices]), axis=0)[2] / 2
            for me in meshes.values():
                for v in me.vertices:
                    v.co *= want / r
            text = f"{n}: those of {job['name']}, radius {want:.3f} m"
        else:
            options(job)
            b = Brought(job["file"], f"{args['name']}_{n}"[:40], car, n)
            text = f"{n}: {b.as_wheel(want, job.get('flip'))}"
            meshes = b.wheel_meshes()
            textures.update(b.finish())
        bpy.data.objects.remove(o)
        car.hang(where[n], meshes, wheel=True)
        said.append(text)
        fit_tyres(car, n, want, first=n == next(iter(old)))
    job["radius_is"] = {n: float(job.get("radius") or size[n][2] / 2) for n in old}


def fit_tyres(car, name, radius, first):
    """The collision of the wheels that show this mesh follows its radius."""
    for o in car.solids():
        n = (car.holder(o) or "").lower()
        if n.startswith("wheel_") and (
            n == name or first and n not in ("wheel_lr", "wheel_rr") or name == "wheel_lr" and n == "wheel_rr" or first and name != "wheel_lr"
        ):
            pts = np.array([v.co[:] for x in (o, *o.children_recursive) if x.type == "MESH" for v in x.data.vertices])
            now = np.sort(np.ptp(pts, axis=0))[1:].mean() / 2
            if abs(radius / now - 1) > 0.02:
                for x in (o, *o.children_recursive):
                    if x.type == "MESH":
                        for v in x.data.vertices:
                            v.co *= radius / now


def other_wheel(job, name):
    """Meshes of the wheel of another vehicle. It is opened beside this one and taken away again."""
    before = set(bpy.data.objects)
    bpy.ops.sollumz.import_assets(
        directory=job["folder"] + "/", files=[{"name": f"{job['name']}.yft.xml"}], use_custom_settings=True, split_by_group=True
    )
    fresh = [o for o in bpy.data.objects if o not in before]
    found = {(Car.holder(o) or "").lower(): o for o in fresh if o.sollum_type == "sollumz_drawable_model" and o.sollumz_is_physics_child_mesh}
    found = {n: o for n, o in found.items() if n.startswith("wheel_")}
    if not found:
        raise ValueError(f"{job['name']} has no wheel to take")
    o = found.get(name) or next(iter(found.values()))
    meshes = {k: me.copy() for k, me in Car.levels(o).items()}
    used = {
        n.image.name
        for me in meshes.values()
        for m in me.materials
        if m and m.node_tree
        for n in m.node_tree.nodes
        if n.type == "TEX_IMAGE" and n.image
    }
    job.setdefault("uses", sorted(re.sub(r"\.(dds|png)$", "", n) for n in used))
    for x in fresh:
        bpy.data.objects.remove(x)
    return meshes


def spot(car, at, half=0.0):
    """A place with the word `top` in numbers: on the highest point of the car there, `half` = half the height of what stands on it."""
    if at[2] != "top":
        return at
    body = car.triangles(BODY, r"^(seat|steering|extra_|misc_|hub|suspension|transmission)")
    hit = tree(body).ray_cast(Vector((at[0], at[1], float(body[..., 2].max()) + 1)), Vector((0, 0, -1)))[0]
    if hit is None:
        a, b = car.box(BODY)
        raise ValueError(
            f"there is nothing of the car at {at[0]:g},{at[1]:g}. It reaches from {a.astype(float).round(2).tolist()} to {b.astype(float).round(2).tolist()}"
        )
    return [at[0], at[1], hit.z + half]


def away(car, name, at):
    """Say it when something was put into the air: the height of the roof is another one on every car."""
    a, b = car.box(BODY, r"^(extra_|misc_)")
    gap = float(np.maximum(a - np.array(at), np.array(at) - b).max())
    if gap > 0.25:
        notes.append(
            f"{name} stands {gap:.1f} m away from the car, which reaches from {a.astype(float).round(2).tolist()} to {b.astype(float).round(2).tolist()}"
        )


def remove(car, job):
    for n in job["parts"]:
        car.need(n)
    empty = car.remove(job["parts"])
    said.append("taken away: " + ", ".join(job["parts"]))
    if empty:
        notes.append(f"{', '.join(empty)} had no mesh of their own")


def part(car, job):
    """A new mesh on a bone. An existing part gives its place and, when the new one was not modelled on this car, its size."""
    name = job["name"].lower()
    options(job)
    fresh = car.bone(name) is None
    old = car.box(rf"^{re.escape(name)}$") if not fresh else None
    b = Brought(job["file"], f"{args['name']}_{name}"[:40], car, name)
    if fresh and job.get("at") is None:
        a, z = b.s.box()
        low, high = car.box(BODY)
        if ((a + z) / 2 < low - 0.3).any() or ((a + z) / 2 > high + 0.3).any() or (z - a).max() < 0.5 and np.abs((a + z) / 2).max() < 0.05:
            raise ValueError(
                f"where does {name} go. Its model was not made on this car: --extra 1={Path(job['file']).name}@0,-0.3,top puts it on the car there; or x,y,z in metres right, forward and up from the middle"
            )
    box, at = old or car.box(BODY), job.get("at")
    units = b.units(12) if at else ""
    if at:
        at = spot(car, at, float(b.size[2]) / 2 - 0.01)
        away(car, name, at)
    where = "; ".join(x for x in (units, b.fit(*box, at=at, grow=old is not None and at is None)) if x)
    middle = b.s.P.reshape(-1, 3).mean(0)
    if fresh:
        car.add_bone(name, middle)
    bone = car.need(name).name
    if not fresh:
        car.drop_meshes(bone)
    b.bone = bone
    b.s.part[:] = bone
    car.hang(bone, b.meshes())
    if (fresh or not car.solids(bone)) and re.match(r"extra_|misc_", name):
        v, f = b.hull()
        if len(f) >= 4:
            car.solid(bone, v, f, "CAR_METAL", 5)
    textures.update(b.finish())
    said.append(f"{name}: {'new, ' if fresh else ''}{len(b.s.P)} triangles, {where}")
    if b.paint and b.paint.startswith("none"):
        notes.append(f"{name}: paint {b.paint}")


def bone(car, job):
    at = spot(car, job["at"], 0.03)
    away(car, job["name"], at)
    fresh = car.add_bone(job["name"].lower(), at, job.get("parent") or "chassis")
    said.append(f"{job['name']} {'is new' if fresh else 'was moved'}: {', '.join(f'{x:.2f}' for x in at)}")


def paint(car, job):
    """Another paint layer for a part, for everything of one layer, or for what has a certain texture."""
    what, layer = job["what"].lower(), job["layer"]
    names = {b.name.lower() for b in car.root.data.bones}
    def pick(m):
        return m and PAINTABLE.search(m.shader_properties.filename)
    count = 0
    if what in names:
        copies = {}
        for o, _, me in car.part(what):
            for i, m in enumerate(me.materials):
                if pick(m) and ("paint" in m.shader_properties.filename or job.get("everything")) and m.sz_paint_layer != layer:
                    if m.name not in copies:
                        copies[m.name] = m.copy()
                        copies[m.name].sz_paint_layer = layer
                    me.materials[i], count = copies[m.name], count + 1
        if not count:
            raise ValueError(f"{what} has no paint to change, or it is in that layer already")
    else:
        for m in bpy.data.materials:
            if not m.node_tree or not pick(m):
                continue
            images = {re.sub(r"\.\w+$", "", n.image.name.lower()) for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image}
            if (
                what == "all" and "paint" in m.shader_properties.filename or m.sz_paint_layer.lower() == what or what in images
            ) and m.sz_paint_layer != layer:
                m.sz_paint_layer, count = layer, count + 1
        if not count:
            layers = sorted({m.sz_paint_layer.lower() for m in bpy.data.materials if m.node_tree and pick(m)})
            raise ValueError(
                f"nothing here is called {what}. Use a part ({', '.join(sorted(n for n in names if re.match(r'door|bonnet|boot|wing|bumper|chassis', n)))}), a layer ({', '.join(layers)}), a texture, or all"
            )
    said.append(f"{what} takes the {layer.lower().replace('_', ' ')} colour now")


def glass(car, job):
    w, n = bpy.context.window_manager, 0
    index = next(i.index for i in w.sz_collision_materials if i.name == job["material"])
    for o in car.solids():
        for x in (o, *o.children_recursive):
            if x.type != "MESH" or not x.sollum_type.startswith("sollumz_bound"):
                continue
            for m in x.data.materials:
                if m and w.sz_collision_materials[m.collision_properties.collision_index].name.startswith("CAR_GLASS"):
                    m.collision_properties.collision_index, n = index, n + 1
    if not n:
        raise ValueError("no pane of this model has a collision")
    said.append(f"{n} panes are {job['material'].lower().replace('_', ' ')} now")


def script(car, job):
    """Somebody's own Python with the open vehicle."""

    def box(low, high, bone="chassis", layer="PRIMARY"):
        me = bpy.data.meshes.new("box")
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1)
        for v in bm.verts:
            v.co = Vector(a + (b - a) * (c + 0.5) for a, b, c in zip(low, high, v.co))
        bm.to_mesh(me)
        bm.free()
        m = bpy.data.materials.new("paint")
        me.materials.append(m)
        options({"paint": None if layer != "PRIMARY" else [m.name], "paint2": [m.name] if layer != "PRIMARY" else None})
        b = Brought(None, f"{args['name']}_box{len(textures)}", car, car.need(bone).name, [link("box", me)])
        car.hang(b.bone, b.meshes())
        textures.update(b.finish())

    def cut(low, high, only=None):
        """Takes every face away whose middle lies in the box. A part that lies in it as a whole stays: that is what --remove is for."""
        n, whole = 0, set()
        for o in car.models():
            if o.sollumz_is_physics_child_mesh:
                continue
            for me in car.levels(o).values():
                if only and (car.group(o, me) or "").lower() not in only:
                    continue
                bm = bmesh.new()
                bm.from_mesh(me)
                dead = [f for f in bm.faces if all(a <= c <= b for a, c, b in zip(low, f.calc_center_median(), high))]
                if dead and len(dead) < len(bm.faces):
                    bmesh.ops.delete(bm, geom=dead, context="FACES")
                    bm.to_mesh(me)
                    n += len(dead)
                elif dead:
                    whole.add((car.group(o, me) or "").lower())
                bm.free()
        whole.discard("")
        if whole:
            text = f"{', '.join(sorted(whole))} lies in the box as a whole and stayed: --remove takes it away"
            if not n:
                raise ValueError(text)
            if text not in notes:
                notes.append(text)
        if not n:
            raise ValueError(
                f"nothing lies in the box {list(low)} to {list(high)}. This car reaches from {car.box()[0].round(2)} to {car.box()[1].round(2)}"
            )
        return n

    path = Path(job["file"])
    names = {
        "bpy": bpy,
        "Vector": Vector,
        "np": np,
        "car": car,
        "files": {args["name"] + ".yft": car.root},
        "meshes": lambda top=None: [o for o in car.models()],
    }
    names |= {"cut": cut, "box": box, "say": lambda t: said.append(str(t)[:300])}
    exec(compile(path.read_text(encoding="utf-8-sig"), str(path), "exec"), {"__name__": "__vehicle__", **names})


def main():
    car = Car(args["folder"], args["name"])
    for job in args["jobs"]:
        globals()[job["do"]](car, job)
    wheel = {
        n: round(float(np.ptp(np.array([v.co[2] for v in o.data.vertices]))) / 2, 4)
        for o in car.models()
        if o.sollumz_is_physics_child_mesh and (n := (car.holder(o) or "").lower()).startswith("wheel_")
    }
    files = car.export(OUT)
    done(
        {
            "said": said,
            "notes": notes,
            "files": files,
            "textures": textures,
            "wheel": wheel,
            "uses": sorted({u for j in args["jobs"] for u in j.get("uses", [])}),
        }
    )


main()
