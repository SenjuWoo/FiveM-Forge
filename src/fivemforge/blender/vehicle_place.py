"""Turns a model the right way, gives it its size and finds its wheels."""

import re

import numpy as np
from mathutils import Matrix, Vector
from vehicle_base import KIND, args, decided, notes, words
from vehicle_what import FRONT_KINDS, FRONT_WORDS, REAR_KINDS, REAR_WORDS

AXES = {"+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0), "+z": (0, 0, 1), "-z": (0, 0, -1)}
# (shortest, longest) a model may be to be taken as metres, and what a unit has to make of it; then the usual length when no unit fits
SIZES = {
    "car": (2.3, 14.0, 2.8, 12.5, 4.74),
    "bike": (1.4, 3.2, 1.6, 2.9, 2.2),
    "trailer": (1.8, 17.0, 2.5, 16.0, 12.0),
    "boat": (2.0, 30.0, 2.4, 25.0, 6.5),
}
UNITS = (0.01, 0.0254, 0.001, 0.3048, 100)
ENDS = re.compile(r"(?:_[lr]|side_|bumper_|windscreen_)([fr])$")
NEEDED = {"car": "four or more wheels", "bike": "two wheels, one behind the other", "trailer": "at least one pair of wheels"}


def end_of(kind):
    """Which end of the vehicle a part says it belongs to, f or r: headlight, headlight_r (r is the right one), indicator_lr, door_dside_f."""
    base = re.sub(r"_[lrm]$", "", kind or "")
    return "f" if base in FRONT_KINDS else "r" if base in REAR_KINDS else m[1] if (m := ENDS.search(kind or "")) else ""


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
            w, mine = words(chain[0]), s.O == i
            if not mine.any():
                continue
            f = bool(FRONT_WORDS.search(w)) or end_of(k) == "f"
            r = bool(REAR_WORDS.search(w)) or end_of(k) == "r"
            if f != r:
                (front if f else rear).append(c[mine].mean(0))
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
    short, long, least, most, usual = SIZES[KIND]
    if args.get("length"):
        k, said = args["length"] / length, "as given"
    elif short <= length <= long:
        k, said = 1.0, "kept"
    else:
        k = next((u for u in UNITS if least <= length * u <= most), usual / length)
        said = f"times {k:g}" + (f": the usual length of a {KIND}, no unit fitted. --length sets it" if k == usual / length else "")
    s.transform(Matrix.Scale(k, 4))
    lo, hi = s.box()
    decided["size"] = f"{hi[1] - lo[1]:.2f} m long, {hi[0] - lo[0]:.2f} wide, {hi[2] - lo[2]:.2f} high ({said})"


# ---- wheels --------------------------------------------------------------------------------------------------------------------------


def round_pieces(s):
    """Wheels among unnamed pieces: as high as long, narrow, standing on the ground, in every corner the kind of vehicle needs."""
    lo, hi = s.box()
    mid = (lo + hi) / 2
    order = np.argsort(s.C, kind="stable")
    found = []
    for i in np.split(order, np.flatnonzero(np.diff(s.C[order])) + 1):
        a, b = s.box(i)
        d = b - a
        if 0.4 < d[2] < 1.4 and 0.85 < d[1] / d[2] < 1.18 and 0.08 < d[0] < d[2] * 0.8 and a[2] < lo[2] + 0.08 and len(i) > 30:
            if not any(np.linalg.norm((a + b) / 2 - (u + v) / 2) < 0.1 for u, v in found):
                found.append((a, b))
    at = [((a + b) / 2) for a, b in found]
    corners = {(bool(m[0] > mid[0]), bool(m[1] > mid[1])) for m in at}
    enough = {
        "car": len(corners) == 4,
        "trailer": len({right for right, _ in corners}) == 2,
        "bike": len({front for _, front in corners}) == 2,
    }
    if not enough[KIND]:
        return None
    mask = np.zeros(len(s.C), bool)
    c = s.centre
    for a, b in found:  # the rim and the hub inside the tyre go with it
        m, r = (a + b) / 2, (b[2] - a[2]) / 2
        near = np.unique(s.C[(np.hypot(c[:, 1] - m[1], c[:, 2] - m[2]) < r * 0.9) & (c[:, 0] > a[0] - 0.02) & (c[:, 0] < b[0] + 0.02)])
        for p in near:
            i = np.flatnonzero(s.C == p)
            u, v = s.box(i)
            if (np.hypot(*np.maximum(np.abs(u[1:] - m[1:]), np.abs(v[1:] - m[1:]))) < r * 1.5) and u[0] > a[0] - 0.06 and v[0] < b[0] + 0.06:
                mask[i] = True
    return mask


def fused_wheels(s):
    """Wheels of a car that is one welded piece: their circles are measured in two cuts just above the ground."""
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
    mask = np.zeros(len(s.P), bool)
    for rows in circles.values():
        y, r, x0, x1 = np.mean(rows, 0)
        if not 0.2 < r < 0.6 or abs(rows[0][1] - rows[1][1]) > 0.25 * r or not 0.08 < x1 - x0 < 0.6:
            return None
        mask |= (
            (np.hypot(s.P[:, :, 1] - y, s.P[:, :, 2] - (lo[2] + r)) < r * 1.03).all(1)
            & (s.P[:, :, 0] > x0 - 0.02).all(1)
            & (s.P[:, :, 0] < x1 + 0.02).all(1)
        )
    notes.append(
        "the wheels are part of one welded body: they were cut out where their circles are. "
        "Look at the picture; for a clean wheel, separate it in the model"
    )
    return mask


def axles(s, mask):
    """Groups of wheel triangles that turn together, front to rear: [(y, [left], [right])], on a bike both sides are one."""
    ids = np.flatnonzero(mask)
    piece = s.C[ids]
    rows = []  # one per loose piece: middle in y, reach, triangles
    for p in np.unique(piece):
        i = ids[piece == p]
        a, b = s.box(i)
        rows.append([(a[1] + b[1]) / 2, (b[1] - a[1]) / 2, i])
    rows.sort(key=lambda r: -r[1])
    out = []
    for y, reach, i in rows:  # small pieces join the large one they lie in
        home = min(out, key=lambda g: abs(g[0] - y), default=None)
        if home and abs(home[0] - y) < max(home[1], reach) * 1.02:
            home[2].append(i)
        else:
            out.append([y, reach, [i]])
    c = s.centre
    out = [(y, np.concatenate(i)) for y, _, i in sorted(out, key=lambda g: -g[0])]
    return [(i, i) if KIND == "bike" else (i[c[i, 0] < 0], i[c[i, 0] >= 0]) for _, i in out]


def axle_names(count):
    """The game calls the axles f, m1, m2, m3, r from front to rear. A trailer has no front axle: its last one is r, those before it m1, m2."""
    if KIND == "trailer":
        return [*(f"m{i}" for i in range(1, count)), "r"]
    return ["f", *(f"m{i}" for i in range(1, count - 1)), "r"]


def wheels(s, kind):
    """{bone: {mask, centre, radius, width}} of every wheel."""
    if KIND == "boat":
        return {}
    mask = np.array([k == "wheel" or k.startswith("wheel_") for k in kind])[s.O]
    said = "from the names"
    if mask.any() and KIND == "car":
        lo, hi = s.box(mask)
        a, b = s.box()
        if hi[1] - lo[1] < 0.3 * (b[1] - a[1]) or hi[0] - lo[0] < 0.3 * (b[0] - a[0]):
            mask[:] = False
    if not mask.any():
        mask, said = round_pieces(s), "from the shape: round pieces on the ground"
        if mask is None and KIND == "car":
            mask, said = fused_wheels(s), "cut out of the body"
    if mask is None or not mask.any():
        raise ValueError(
            f"{NEEDED[KIND]} could not be found. Name the wheel objects wheel_lf, wheel_rf, wheel_lr, wheel_rr, or say which they are: "
            '--parts "Object=wheel,Other=wheel". Objects: ' + ", ".join(c[0] for c in s.objects[:25])
        )
    lo, hi = s.box(mask)
    if KIND != "bike":
        s.move([-(lo[0] + hi[0]) / 2, 0, 0])
    groups = [g for g in axles(s, mask) if len(g[0]) and len(g[1])]
    least = {"car": 2, "bike": 2, "trailer": 1}[KIND]
    if len(groups) < least or KIND == "bike" and len(groups) != 2 or len(groups) > 5:
        raise ValueError(f"{len(groups)} axles were found; a {KIND} needs {NEEDED[KIND]}. Name the parts with --parts")
    out = {}
    for name, sides in zip(axle_names(len(groups)), groups):
        for side, i in zip("lr", sides[:1] if KIND == "bike" else sides):
            a, b = s.box(i)
            m = np.zeros(len(s.P), bool)
            m[i] = True
            out[f"wheel_{side}{name}"] = {"mask": m, "centre": (a + b) / 2, "radius": float(b[2] - a[2]) / 2, "width": float(b[0] - a[0])}
    main = out.get("wheel_lf") or out["wheel_lr"]
    decided["wheels"] = f"{len(out)}, {said}; radius {main['radius']:.3f} m, width {main['width']:.3f} m"
    return out
