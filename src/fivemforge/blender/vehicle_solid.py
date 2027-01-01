"""Collision of a vehicle: a few convex pieces, panes, panels, wheels, and the bodies of riders."""

import math

import bmesh
import numpy as np
from mathutils import Vector
from vehicle_base import DOORS, GROUND_GAP, KIND, MASS, SOLID, WINDOWS, connected, tree

BOX = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
PANELS = ("bonnet", "boot", "bumper_f", "bumper_r", "legs")  # doors, wings and extras, too: parts that have a collision of their own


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
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=min(0.01, 0.1 * float(np.ptp(points, axis=0).max())))
    if len(bm.verts) < 4:
        bm.free()
        return np.empty((0, 3)), np.empty((0, 3), int)
    res = bmesh.ops.convex_hull(bm, input=bm.verts[:])
    bmesh.ops.delete(bm, geom=list({v for v in (*res["geom_interior"], *res["geom_unused"]) if isinstance(v, bmesh.types.BMVert)}), context="VERTS")
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.verts.index_update()
    out = np.array([v.co[:] for v in bm.verts]).reshape(-1, 3), np.array([[v.index for v in f.verts] for f in bm.faces], int).reshape(-1, 3)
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
    def pick(x, y):
        return points[np.hypot(q[:, 0] - x, q[:, 1] - y).argmin()]
    return np.array([pick(0, 0), pick(0.5, 0), pick(1, 0), pick(0, 1), pick(0.5, 1), pick(1, 1)]), np.array(
        [(0, 1, 4), (0, 4, 3), (1, 2, 5), (1, 5, 4)]
    )


def body_points(s, wheel):
    """Corners of everything solid that hangs on the body, cut off just above the road; the height of the roof; the triangles themselves."""
    solid = ~np.isin(s.part, (*wheel, "steeringwheel", "handlebars", "static_prop", "static_prop2", "rudder", "rudder2")) & (s.cls != "interior")
    tris = s.P[solid & ~np.isin(s.cls, ("glass", "cover")) & ~np.char.startswith(s.part.astype(str), "mod_col")]
    pts = tris.reshape(-1, 3).copy()
    if wheel:
        first = wheel.get("wheel_lf") or wheel["wheel_lr"]
        floor = first["centre"][2] - first["radius"] + GROUND_GAP
        pts[:, 2] = np.maximum(pts[:, 2], floor)
    area = np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1)
    order = tris[:, :, 2].max(1).argsort()  # an aerial has next to no surface, so it is not a roof
    top = float(tris[order[np.searchsorted(area[order].cumsum(), 0.997 * area.sum())], :, 2].max()) + 0.01
    pts[:, 2] = np.minimum(pts[:, 2], top)
    return pts, top, tris


def shell_shapes(s, wheel):
    """The body of a car as a few convex pieces: below the windows, the roof, and the posts between, so shots pass through open windows."""
    pts, top, tris = body_points(s, wheel)
    floor = float(pts[:, 2].min())
    panes = [s.P[s.part == w].reshape(-1, 3) for w in (*WINDOWS, "windscreen", "windscreen_r") if (s.part == w).any()]
    if KIND == "trailer":
        return blocks(s, wheel) or sliced(pts)
    if not panes:
        return sliced(pts, 1) if KIND == "car" else sliced(pts)
    belt = float(np.median([p[:, 2].min() for p in panes]))
    pts, out = cargo(tris, pts, float(min(p[:, 1].min() for p in panes)), belt)
    top = min(top, float(pts[:, 2].max()))
    out.append(hull(pts[pts[:, 2] < belt + 0.05], 44))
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


def cargo(tris, pts, back, belt):
    """(points of the cabin, shapes of what is behind its last window): a bed with sides to stand in, or a closed box."""
    behind = pts[:, 1] < back - 0.06
    p = pts[behind]
    if not len(p) or np.ptp(p[:, 1]) < 0.7:
        return pts, []
    half, rear = np.abs(p[:, 0]).max(), p[:, 1].min()
    rail, bvh = p[np.abs(p[:, 0]) > 0.85 * half][:, 2].max(), tree(tris)
    drops = [
        bvh.ray_cast(Vector((x * half, y, 9)), Vector((0, 0, -1)))[0] for x in (-0.5, -0.2, 0.1, 0.4) for y in np.linspace(rear + 0.3, back - 0.4, 6)
    ]
    middle = [d.z for d in drops if d]  # what rain would hit: the floor of a bed, the roof of a box
    if middle and max(middle) < rail - 0.25:
        floor = max(middle) + 0.01
        walls = [p[:, 0] < -0.8 * half, p[:, 0] > 0.8 * half, p[:, 1] < rear + 0.15]
        return pts[~behind], [hull(p[p[:, 2] <= floor], 44), *(hull(p[w & (p[:, 2] > floor - 0.1)], 20) for w in walls)]
    if p[:, 2].max() > belt + 0.35:
        return pts[~behind], [hull(p, 44)]
    return pts, []


def blocks(s, wheel, most=16):
    """One convex shape per solid piece of a trailer: its floor, its sides, its drawbar. None for a model that is a single piece."""
    solid = np.flatnonzero(~np.isin(s.part, list(wheel)) & ~np.isin(s.cls, ("glass", "cover")))
    piece = connected(s.V[solid])
    found = []
    for k in np.unique(piece):
        p = s.P[solid[piece == k]].reshape(-1, 3)
        size = np.ptp(p, axis=0)
        if size.max() > 0.3:
            found.append((float(np.prod(np.maximum(size, 0.02))), p.min(0), p.max(0), p))
    kept = []
    for _, lo, hi, p in sorted(found, key=lambda x: -x[0]):
        if len(kept) < most and not any((lo > a - 0.02).all() and (hi < b + 0.02).all() for a, b, _ in kept):
            kept.append((lo, hi, p))
    return [h for *_, p in kept if len((h := hull(p, 20))[1]) >= 4] if len(kept) > 2 else []


def sliced(pts, count=0):
    """A long body as convex slices from rear to front that share their cuts: a flatbed keeps its bed, a bike its seat."""
    lo, hi = pts[:, 1].min(), pts[:, 1].max()
    count = count or max(3, min(8, round((hi - lo) / 1.6)))
    cuts = np.linspace(lo, hi, count + 1)
    out = []
    for a, b in zip(cuts, cuts[1:]):
        part = pts[(pts[:, 1] >= a - 0.03) & (pts[:, 1] <= b + 0.03)]
        if len(part) > 8:
            out.append(hull(part, 44 if count == 1 else 20))
    return [x for x in out if len(x[1]) >= 4] or [hull(pts, 44)]


def corners(lo, hi):
    return np.array([(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])


def collisions(frag, s, wheel, bones, deck=None):
    """deck: (corners, triangles) of a boat's own shape, so that people can stand in it."""
    body = deck or merged(shell_shapes(s, wheel))
    lo, hi = body[0].min(0), body[0].max(0)
    if deck:
        frag.bound("chassis", "sollumz_bound_geometrybvh", *body, "CAR_METAL", MASS["chassis"] / 2)
    frag.bound("chassis", "sollumz_bound_geometry", *body, "CAR_METAL", MASS["chassis"] / (2 if deck else 1))
    if "chassis_lowlod" in frag.solid:
        frag.bound("chassis_lowlod", "sollumz_bound_geometry", *body, "CAR_METAL", MASS["chassis_lowlod"])
    frag.bound("chassis_dummy", "sollumz_bound_box", corners(lo, hi) * (0.95, 0.95, 1), BOX, "CAR_METAL", MASS["chassis_dummy"])
    for p in sorted(set(s.part)):
        at = bones[p][1] if p in bones else None
        pts = s.P[s.part == p].reshape(-1, 3)
        if p not in frag.solid or p in wheel:
            continue
        if p in WINDOWS or p.startswith("windscreen"):
            v, f = pane(pts)
            frag.bound(p, "sollumz_bound_geometry", v - at, f, "CAR_GLASS_MEDIUM", MASS["window"])
            continue
        if p in DOORS:  # the frame around the window stays open
            panes = [w for w, d in WINDOWS.items() if d == p and (s.part == w).any()]
            if panes:
                low = s.P[s.part == panes[0]].reshape(-1, 3)[:, 2].min()
                pts = pts[pts[:, 2] < low + 0.04]
        v, f = hull(pts, 14)
        if len(f) < 4:  # a flat piece still needs a body
            v, f = corners(pts.min(0) - 0.01, pts.max(0) + 0.01), np.array([t for a, b, c, d in BOX for t in ((a, b, c), (a, c, d))])
        frag.bound(p, "sollumz_bound_geometry", v - at, f, "CAR_METAL", MASS.get(p) or MASS[p.split("_")[0]])
    for n, w in wheel.items():
        frag.bound(n, "sollumz_bound_disc", *cylinder(w["radius"], w["width"]), "RUBBER", MASS["wheel"])
    for n in sorted(frag.solid):
        if n.startswith("seat_"):  # riders in the open can be hit
            tall = 1.0 if KIND == "bike" else 1.3
            frag.bound(n, "sollumz_bound_capsule", *capsule(0.25, tall, 0.12 if KIND == "bike" else 0), "CAR_METAL", 49 if KIND == "bike" else 67)


def riders(kind_solid):
    """Seats whose riders have a body of their own in the game's vehicles of this kind."""
    return {n for n in kind_solid if n.startswith("seat_")}


def is_panel(p):
    return p in DOORS or p in WINDOWS or p in PANELS or p.startswith(("wing_", "extra_", "windscreen")) or bool(SOLID.fullmatch(p))


def capsule(r, tall, up=0.0, n=12):
    """Upright capsule around the hips of a seated person: corner points only, Sollumz takes radius and length from them."""
    a = np.arange(n) * 2 * math.pi / n
    rows = [
        np.stack([r * math.cos(t) * np.cos(a), np.full(n, side * (tall / 2 - r) + r * math.sin(t)), r * math.cos(t) * np.sin(a)], 1)
        for side, ts in ((-1, (-1.5, -0.8, 0)), (1, (0, 0.8, 1.5)))
        for t in ts
    ]
    verts = np.concatenate(rows) + (0, up, 0)
    faces = [
        f
        for k in range(5)
        for i in range(n)
        for f in ((k * n + i, k * n + (i + 1) % n, (k + 1) * n + (i + 1) % n), (k * n + i, (k + 1) * n + (i + 1) % n, (k + 1) * n + i))
    ]
    faces += [(0, i, i + 1) for i in range(1, n - 1)] + [(5 * n, 5 * n + i + 1, 5 * n + i) for i in range(1, n - 1)]
    return verts, faces


def cylinder(r, w, n=24):
    a = np.arange(n) * 2 * math.pi / n
    ring = np.stack([np.zeros(n), r * np.cos(a), r * np.sin(a)], 1)
    verts = np.concatenate([ring + (-w / 2, 0, 0), ring + (w / 2, 0, 0)])
    faces = [f for i in range(n) for f in ((i, (i + 1) % n, n + (i + 1) % n), (i, n + (i + 1) % n, n + i))]
    faces += [(0, i + 1, i) for i in range(1, n - 1)] + [(n, n + i, n + i + 1) for i in range(1, n - 1)]
    return verts, faces
