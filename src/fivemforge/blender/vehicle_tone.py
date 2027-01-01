"""What the game's own cars carry besides their shape: shade and damage values for each shader, the places of panes and tyres on the pictures
all cars share. The numbers come from knowledge/data/vehicle_look.json (vehicles/measure_look.py). With others a car looks dull in the game and
its windows have black bars."""

import numpy as np
from mathutils.kdtree import KDTree
from vehicle_base import LIGHTS, args, connected

LOOK = args.get("look") or {}
SHADERS = {  # class of a surface -> the shader whose numbers it gets
    "paint": "vehicle_paint1",
    "paint2": "vehicle_paint1",
    "plain": "vehicle_mesh",
    "badge": "vehicle_badges",
    "interior": "vehicle_interior2",
    "shut": "vehicle_shuts",
    "tire": "vehicle_tire",
    "rim": "vehicle_tire",
    "plate": "vehicle_licenseplate",
}
REAR, FRONT = ("boot", "bumper_r", "windscreen_r"), ("bonnet", "bumper_f")


def eased(sky, points, low, mean):
    """The share of sky each corner sees, 0 to 1, bent so that the darkest is `low` and the average over the `points` `mean`, as on the cars of
    the game. Most of a cabin sees no sky at all and would be one dark hole: there it is the average that counts."""
    sky = np.maximum(sky, 0.03)
    some = sky.ravel()[np.unique(points, return_index=True)[1]]
    a, b = 0.005, 4.0
    for _ in range(28):
        k = (a + b) / 2
        a, b = (k, b) if (low + (1 - low) * some**k).mean() > mean else (a, k)
    return low + (1 - low) * sky**k


def around(s, sky):
    """The light on wheels, the same on a whole circle: they turn, and the game shows one wheel at every corner of the car."""
    sky = sky.copy()
    for part in {p for p in s.part if p.startswith("wheel_")}:
        m = s.part == part
        p = s.P[m].reshape(-1, 3)
        p = (p - (p.min(0) + p.max(0)) / 2) / max(np.ptp(p[:, 1]) / 2, 1e-4)
        ring = np.unique(np.round(np.stack([np.hypot(p[:, 1], p[:, 2]), p[:, 0]], 1) * 12), axis=0, return_inverse=True)[1].ravel()
        sky[m] = (np.bincount(ring, weights=sky[m].ravel()) / np.bincount(ring))[ring].reshape(-1, 3)
    return sky


def even(s, sky, most=40000):
    """The light on large faces without the jumps from corner to corner: light measured at a few corners lies on a plain panel as dark triangles. Each
    corner gets the mean of its surroundings that lie in the same plane, so that a grille or a gap keeps its depth."""
    edge = np.linalg.norm(s.P - np.roll(s.P, 1, 1), axis=2).max(1)
    big = np.flatnonzero((edge > 0.04) & ~np.char.startswith(s.part.astype(str), "wheel_"))
    if not len(big):
        return sky
    _, first, inv = np.unique(s.V.ravel(), return_index=True, return_inverse=True)
    p, n, light = s.P.reshape(-1, 3)[first], s.N.reshape(-1, 3)[first], sky.ravel()[first]
    area = np.linalg.norm(np.cross(s.P[:, 1] - s.P[:, 0], s.P[:, 2] - s.P[:, 0]), axis=1)
    corner = inv.reshape(-1, 3)
    share, reach = np.bincount(inv.ravel(), weights=np.repeat(area, 3)) + 1e-9, np.zeros(len(p))
    np.maximum.at(reach, corner[big].ravel(), np.repeat(edge[big], 3))
    tree = KDTree(len(p))
    for i, x in enumerate(p):
        tree.insert(x, i)
    tree.balance()
    out = light.copy()
    for i in np.argsort(-reach)[: min(most, int((reach > 0).sum()))]:
        r = min(max(reach[i], 0.1), 0.35)
        near = np.array([(k, d) for _, k, d in tree.find_n(p[i], 64) if d < r])
        k = near[:, 0].astype(int)
        weight = (1 - near[:, 1] / r) * np.maximum(n[k] @ n[i], 0) ** 8 * np.exp(-((((p[k] - p[i]) @ n[i]) / (0.012 + 0.1 * near[:, 1])) ** 2)) * share[k]
        out[i] = (light[k] * weight).sum() / weight.sum() if weight.sum() > 0 else light[i]
    bend = np.minimum.reduce([(s.N[:, a] * s.N[:, b]).sum(1) for a, b in ((0, 1), (1, 2), (0, 2))])
    flat = corner[(edge > 0.04) & (bend > 0.95)]
    times = np.bincount(flat.ravel(), minlength=len(p))
    for _ in range(8):  # what is still uneven on a flat face runs out over its neighbours
        mean = np.bincount(flat.ravel(), weights=np.repeat(out[flat].mean(1), 3), minlength=len(p))
        out = np.where(times > 0, 0.3 * out + 0.7 * mean / np.maximum(times, 1), out)
    return out[inv].reshape(-1, 3)


def tones(s, sky, seen, body=True):
    """Shade of every corner. Paint that is seen from outside only gets lighter towards the roof: light measured at the few corners of a large
    panel lies on it as a smudge. `body` = the heights of this model are those of a whole car."""
    sky = around(s, even(s, sky))
    out = np.ones_like(sky)
    for cls, shader in SHADERS.items():
        m = s.cls == cls
        if m.any():
            low, mean = LOOK["shaders"][shader][:2]
            out[m] = eased(sky[m], s.V[m], low / 255, mean / 255)
    skin = np.isin(s.cls, ("paint", "paint2")) & seen
    if skin.any():
        steps, z = np.array(LOOK["paint_by_height"]) / 255, s.P[skin][..., 2]
        low, high = np.percentile(z, (0.5, 99.5)) if body else (0, 0)
        out[skin] = np.interp((z - low) / (high - low), (np.arange(len(steps)) + 0.5) / len(steps), steps) if high - low > 0.3 else steps.mean()
    return out


def values(shader, part):
    """(green, blue, alpha) of the vertex colour, 0 to 1: how far it dents, how it burns; alpha is a lamp number or a switch of the shader."""
    row = LOOK["shaders"].get(shader) or LOOK["shaders"]["vehicle_mesh"]
    green, blue, alpha = row[2:5]
    if "vehglass" in shader:
        if part in LIGHTS:  # the clear cover of a lamp
            green, alpha = 255, 0
        else:
            green, alpha = 255 if part == "windscreen_r" else 12, 0 if part == "windscreen" else 255
    return green / 255, blue / 255, alpha / 255


def lamp(part, x):
    """Number of the lamp a glowing surface belongs to, for each x. On the bone of a lamp it is that lamp; a strip on the boot lights up with the
    tail lamps, one on the bonnet with the head lamps. Elsewhere 0: it burns day and night, as the strips inside the doors of some cars do."""
    if part in LIGHTS:
        return np.full(len(x), LIGHTS[part])
    left = 3 if part in REAR else 1 if part in FRONT else 0
    return np.where(x < 0, left, left + 1) if left else np.zeros(len(x), int)


# ---- places on the shared pictures. Blender counts v from below, the files of the game from above ------------------------------------------


def field(box, along, up):
    u0, v0, u1, v1 = box
    return np.stack([u0 + (u1 - u0) * along, 1 - (v1 - (v1 - v0) * up)], -1)


def pane(p, part):
    """(place on the glass picture, place on the dirt picture) for the corners of one window or lamp cover."""
    a, b = p.reshape(-1, 3).min(0), p.reshape(-1, 3).max(0)
    size = b - a
    q = (p - a) / np.maximum(size, 1e-3)
    up = q[..., 2] if size[2] > 0.1 else q[..., 1]
    if part == "windscreen_r":  # half a window with its wires is drawn there; both sides use it
        half = np.abs(p[..., 0]) / max(np.abs((a[0], b[0])).max(), 1e-3)
        rows = LOOK["panes"]["windscreen_r"]
        return field(rows["glass"], 1 - half, up), field(rows["dirt"], q[..., 0], up)
    if part == "windscreen" or part in LIGHTS or size[0] > size[1]:
        rows = LOOK["panes"]["windscreen"]
        return field(rows["glass"], q[..., 0], up), field(rows["dirt"], q[..., 0], 1 - up)
    rows = LOOK["panes"]["window_r" if part in ("window_lr", "window_rr") else "window_f"]
    return field(rows["glass"], 1 - q[..., 1], up), field(rows["dirt"], 1 - q[..., 1], up)


def tyre(p, n):
    """A wheel on the game's picture of a tyre: the side wall as a ring, the tread as a strip that runs around again and again."""
    row = LOOK["tyre"]
    a, b = p.reshape(-1, 3).min(0), p.reshape(-1, 3).max(0)
    yz = p[..., 1:] - ((a + b) / 2)[1:]
    r = np.hypot(yz[..., 0], yz[..., 1])
    most = r.max()
    least = min(r.min(), 0.9 * most)
    ring = row["rim"] + (row["edge"] - row["rim"]) * (r - least) / max(most - least, 1e-4)
    wall = 0.5 + yz / np.maximum(r, 1e-6)[..., None] * ring[..., None]
    u0, v0, u1, v1 = row["tread"]
    angle = np.arctan2(yz[..., 1], yz[..., 0])
    middle = np.arctan2(np.sin(angle).mean(1), np.cos(angle).mean(1))[:, None]
    off = (angle - middle + np.pi) % (2 * np.pi) - np.pi  # from the middle of its own triangle, so none is torn where the circle closes
    step = row["metres"] / most
    turn = middle / step
    u = np.clip(0.5 + turn - np.round(turn) + off / step, 0, 1)
    across = (p[..., 0] - a[0]) / max(b[0] - a[0], 1e-4)
    strip = np.stack([u0 + (u1 - u0) * u, 1 - (v0 + (v1 - v0) * across)], -1)
    runs = (np.abs(n[..., 0].mean(1)) < 0.5) & (r.mean(1) > 0.9 * most)
    return np.where(runs[:, None, None], strip, wall)


def soiled(cls, way, p, first, dirt):
    """The three UV maps of a surface. The dirt of a wheel has a picture of its own, laid out as that of the tyre and read through the second map:
    with the map of the body, smears lie over the side wall of a car that is only a little dirty. Rims get its even patch."""
    if way == "tyre":
        dirt = first
    elif cls in ("rim", "tire"):
        a, b = p.reshape(-1, 3).min(0), p.reshape(-1, 3).max(0)
        r = np.linalg.norm((p - (a + b) / 2)[..., 1:], axis=-1)
        u0, v0, u1, v1 = LOOK["tyre"]["even_dirt"]
        across = (p[..., 0] - a[0]) / max(b[0] - a[0], 1e-4)
        dirt = np.stack([u0 + (u1 - u0) * across, 1 - (v0 + (v1 - v0) * r / max(r.max(), 1e-4))], -1)
    return first, dirt, first


# ---- which surface is what, once it is known what can be seen ------------------------------------------------------------------------------


def shuts(s, seen):
    """The shader of door frames draws seams over the colour. What of it stands outside on the closed car, an antenna or a mirror, is paint."""
    ids = np.flatnonzero(s.cls == "shut")
    if not len(ids):
        return
    piece = connected(s.V[ids])
    area = np.linalg.norm(np.cross(s.P[ids, 1] - s.P[ids, 0], s.P[ids, 2] - s.P[ids, 0]), axis=1)
    bare = np.bincount(piece, weights=area * seen[ids]) / np.maximum(np.bincount(piece, weights=area), 1e-12)
    s.cls[ids[bare[piece] > 0.5]] = "paint"


def behind_covers(s):
    """(class, material) of every triangle for the far levels: there the clear cover of a lamp takes the look of the lamp behind it, or the lamp
    would be a dark hole."""
    cls, slot = s.cls.copy(), s.M.copy()
    for part in set(s.part[s.cls == "cover"]):
        mine = (s.part == part) & (s.cls == "cover")
        lit = s.M[(s.part == part) & (s.cls == "light")]
        cls[mine] = "light" if len(lit) else "plain"
        if len(lit):
            slot[mine] = np.bincount(lit).argmax()
    return cls, slot
