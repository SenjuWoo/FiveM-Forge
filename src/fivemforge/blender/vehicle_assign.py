"""Gives every triangle the bone it moves with (s.part) and the class of its material (s.cls)."""

import re

import numpy as np
from vehicle_base import BONES, DOORS, EXACT, KIND, LIGHTS, OPTIONAL, SOLID, WINDOWS, connected, notes
from vehicle_what import items, looks

# parts that are drawn on their own bone; everything else is part of the body and its bone only marks a place
DRAWN = {
    "car": (*DOORS, *WINDOWS, "windscreen", "windscreen_r", "bonnet", "boot", "bumper_f", "bumper_r", "wing_lf", "wing_rf", "steeringwheel"),
    "bike": ("handlebars", "forks_u", "forks_l", "swingarm"),
    "trailer": ("door_dside_r", "door_pside_r", "boot", "bumper_r", "legs"),
    "boat": ("rudder", "rudder2", "static_prop", "static_prop2", "windscreen", "steeringwheel"),
}[KIND]


def ends(ys):
    """Front or rear for doors: two groups on one side are front and rear, a single one is the front."""
    if KIND == "trailer":
        return ["r"] * len(ys)
    if len(ys) > 1 and max(ys) - min(ys) > 0.45:
        cut = (max(ys) + min(ys)) / 2
        return ["f" if y > cut else "r" for y in ys]
    return ["f"] * len(ys)


def assign(s, kind, cls, wheel):
    """Fill s.part and s.cls for every triangle. -> names of the doors"""
    c = s.centre
    kd = np.array(kind, dtype=object)[s.O]
    s.cls = np.array(cls, dtype=object)[s.M]
    s.part = np.full(len(c), "bodyshell", dtype=object)
    lo, hi = s.box()
    for k in set(kind):
        if k in BONES or k in DRAWN or k in LIGHTS or any(r.fullmatch(k) for r in (OPTIONAL, EXACT, SOLID)):
            s.part[kd == k] = k
        if k in LIGHTS or re.fullmatch(r"siren\d+", k):
            burning(s, np.flatnonzero(kd == k))
    s.part[[p not in DRAWN and p not in LIGHTS and p not in wheel and not any(r.fullmatch(p) for r in (OPTIONAL, EXACT, SOLID)) for p in s.part]] = (
        "bodyshell"
    )
    def side(x):
        return "dside" if x < 0 else "pside"
    if KIND in ("car", "trailer"):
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
        s.part[i] = (door_at(x, y) if abs(x) > 0.35 * hi[0] else None) or ("handlebars" if KIND == "bike" and "handlebars" in kind else "bodyshell")
    if KIND in ("car", "trailer"):
        for k in ("bonnet", "boot"):
            s.part[kd == k] = k if k in DRAWN else "bodyshell"
        for k in ("bumper", "wing"):
            for i in items(s, kd == k):
                x, y, _ = c[i].mean(0)
                name = f"bumper_{'f' if y > 0 else 'r'}" if k == "bumper" else f"wing_{'l' if x < 0 else 'r'}f" if y > 0 else "bodyshell"
                s.part[i] = name if name in DRAWN else "bodyshell"
    lamps(s, c, kd, lo, hi)
    if KIND in ("car", "boat"):
        s.part[(kd == "windscreen") & ((c[:, 1] >= 0) | (KIND == "boat"))] = "windscreen"
        s.cls[(kd == "windscreen") & (s.cls == "plain")] = "glass"
    if KIND == "car":
        s.part[(kd == "windscreen") & (c[:, 1] < 0)] = "windscreen_r"
        glass_parts(s, c, kd, door_at)
    for k in ("interior", "seat", "steeringwheel", "dials"):
        m = kd == k
        s.cls[m & ~np.isin(s.cls, ("glass", "dials", "light"))] = "dials" if k == "dials" else "interior"
        s.part[m] = (
            "steeringwheel"
            if k == "steeringwheel" and k in DRAWN
            else "handlebars"
            if KIND == "bike" and k == "dials" and k in DRAWN
            else "bodyshell"
        )
    s.cls[kd == "plate"] = "plate"
    s.cls[(kd == "engine") & np.isin(s.cls, ("paint", "paint2"))] = "plain"
    for n, w in wheel.items():
        m = w["mask"]
        s.part[m] = n
        flat_rim = m & ~np.isin(s.cls, ("tire", "rim"))
        r = np.hypot(c[:, 1] - w["centre"][1], c[:, 2] - w["centre"][2])
        s.cls[flat_rim] = np.where(r[flat_rim] > 0.74 * w["radius"], "tire", "rim")
    outside = ~np.isin(s.part, list(wheel))
    s.cls[outside & np.isin(s.cls, ("tire", "rim"))] = "plain"
    if KIND == "bike":
        front_end(s, kind)
    return have


def front_end(s, kind):
    """A bike whose handlebars or fork are one piece with the frame steers its wheel only; say so instead of guessing where to cut."""
    lost = [w for w, names in (("handlebars", ("handlebars",)), ("fork", ("forks_u", "forks_l"))) if not any(k in names for k in kind)]
    if lost:
        notes.append(
            f"no {' and no '.join(lost)} found by name: {'they do' if len(lost) > 1 else 'it does'} not turn with the front wheel. "
            'Name the objects, or say which they are: --parts "Object=handlebars,Other=forks_l"'
        )


def burning(s, ids):
    """Which surfaces of a lamp light up. Bulbs, reflectors and coloured glass with a picture or a glow do; a black frame or bowl is plastic, and
    a clear cover is glass: as a lamp of its own it would be a white plate in front of everything."""
    slots = [int(m) for m in np.unique(s.M[ids])]
    look, cls = looks(s), {m: s.cls[ids[s.M[ids] == m][0]] for m in slots}
    clear = [m for m in slots if look[m].clear or cls[m] == "glass"]
    solid = [m for m in slots if m not in clear]
    lit = (
        [m for m in solid if look[m].glow or cls[m] == "light"]
        or [m for m in clear if look[m].glow]
        or [m for m in solid if look[m].base or max(look[m].colour) >= 0.08]
        or clear
        or slots
    )
    for m in slots:
        mine = ids[s.M[ids] == m]
        if m in lit:
            s.cls[mine] = "light"
        elif m in clear:
            s.cls[mine] = "cover"
        elif cls[m] in ("paint", "paint2", "light"):
            s.cls[mine] = "plain"


def lamps(s, c, kd, lo, hi):
    length, height = hi[1] - lo[1], hi[2] - lo[2]
    for k in ("headlight", "taillight", "brakelight", "reversinglight", "indicator"):
        for i in items(s, kd == k):
            one = KIND == "bike" and np.ptp(s.P[i][:, :, 0]) < 0.3 and abs(c[i, 0].mean()) < 0.06  # a single lamp in the middle is the left one
            for right in (False, True):
                j = i[(c[i, 0] > 0) == right] if not one else i if not right else i[:0]
                if len(j):
                    middle = k == "brakelight" and KIND == "car" and abs(c[i, 0].mean()) < 0.12 * hi[0] and np.ptp(c[i, 0]) < 0.8
                    lamp = ("l", "r")[right]
                    s.part[j] = (
                        "brakelight_m" if middle else f"indicator_{lamp}{'f' if c[j, 1].mean() > 0 else 'r'}" if k == "indicator" else f"{k}_{lamp}"
                    )
                    burning(s, j)
    # lamps that only their material gives away
    for i in items(s, (s.cls == "light") & (s.part == "bodyshell")):
        _, y, z = c[i].mean(0)
        if abs(y - (lo[1] + hi[1]) / 2) > 0.33 * length and (z > lo[2] + 0.15 * height or KIND != "car"):
            for right in (False, True):
                s.part[i[(c[i, 0] > 0) == right]] = ("headlight_" if y > 0 and KIND != "trailer" else "taillight_") + ("l", "r")[right]
        else:
            s.cls[i] = "plain"


def glass_parts(s, c, kd, door_at):
    """Panes to window bones. A piece that wraps around the car is split by the direction its faces look."""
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
        for j in (i[unit[i, 0] > 0.55], i[unit[i, 0] <= 0.55]) if wraps else (i,):
            if not len(j):
                continue
            n = (unit[j] * area[j][:, None]).sum(0) / area[j].sum()
            if n[0] > 0.55:
                for right in (False, True):
                    k = j[(c[j, 0] > 0) == right]
                    if len(k):
                        side_pane(s, c, k, right, door_at, y if wraps else None)
            elif n[2] < 0.93:
                front = c[j, 1] > 0
                s.part[j[front]], s.part[j[~front]] = "windscreen", "windscreen_r"
    for w in (*WINDOWS, "windscreen", "windscreen_r"):  # a sliver is no window
        m = s.part == w
        if m.any() and area[m].sum() < 0.04:
            s.part[m] = "bodyshell"
        s.cls[s.part == w] = np.where(s.cls[s.part == w] == "plain", "glass", s.cls[s.part == w])


def side_pane(s, c, k, right, door_at, strip):
    """One pane belongs to the door it lies in. A strip over both doors is cut between them."""
    lamp = "r" if right else "l"
    of_door = {d: w for w, d in WINDOWS.items()}
    if strip is None:
        d = door_at(c[k, 0].mean(), c[k, 1].mean())
        s.part[k] = of_door.get(d) or f"window_{lamp}{'f' if c[k, 1].mean() > 0 else 'r'}"
        return
    mid = np.array([door_at(1 if right else -1, y) or "" for y in c[k, 1]], dtype=object)
    for d in set(mid):
        s.part[k[mid == d]] = of_door.get(d) or f"window_{lamp}{'f' if c[k[mid == d], 1].mean() > 0 else 'r'}"
