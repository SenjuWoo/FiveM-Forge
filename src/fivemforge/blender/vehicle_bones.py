"""Where the bones go: detected parts give their own place, everything else sits where the game's vehicles of that kind have it."""

import math
import re

import numpy as np
from mathutils import Matrix
from vehicle_base import KIND, LIGHTS, SK, WINDOWS, connected, decided, words
from vehicle_solid import is_panel

NEEDED_SHARE = 55  # a bone that fewer percent of the game's vehicles have is only made when the model has the part
ONLY_WHEN_THERE = re.compile(
    r"(door_|window_|windscreen|bonnet|boot|bumper_|wing_|extra_|misc_|doorlight|handle_|seat_\wside_r|seat_r|headlight|chassis_l|turret|weapon|mod_col"
    r"|indicator|brakelight|reversing|taillight_r|rudder2|static_prop2|legs|wheel_|suspension_.m|transmission_m|swingarm|bikedisc|exhaust_2)"
)
STEERING_LEAN = math.radians(-18)  # sultan, adder and police3 -18, trucks -25: the column runs forward and down
FORK_LEAN = math.radians(24)


def chassis_at(s, wheel):
    """Where the point 0, 0, 0 of the vehicle belongs in the model."""
    lo, hi = s.box()
    _, _, axis, y, z, _ = SK["bones"]["chassis"]
    if axis == "axle":
        front, rear = (wheel[b]["centre"][1] for b in ("wheel_lf", "wheel_lr"))
        y = rear + (front - rear) * y
    else:
        y = lo[1] + (hi[1] - lo[1]) * y
    if KIND == "trailer" or not wheel:
        z = lo[2] + (hi[2] - lo[2]) * z
    else:
        z = np.mean([w["centre"][2] for w in wheel.values()]) - SK["wheel_z"]
    x = np.mean([w["centre"][0] for w in wheel.values()]) if wheel else (lo[0] + hi[0]) / 2
    return np.array([x, y, z])


def pivot(s, p):
    """The origin the maker gave the object of this part, when it is one on purpose: inside the part, away from its middle."""
    mine = np.flatnonzero(s.part == p)
    objects, n = np.unique(s.O[mine], return_counts=True)
    a, b = s.box(s.O == objects[n.argmax()])
    at, size = s.pivots[objects[n.argmax()]], np.maximum(b - a, 1e-3)
    q = (at - a) / size
    if (q < -0.06).any() or (q > 1.06).any() or np.abs(q - 0.5).max() < 0.2 or np.linalg.norm(at) < 1e-6:
        return None
    return at


def lens(s, p):
    """The middle of what shines on this part, or None. The game draws the glow of a lamp at its bone: on 71 of 75 of its cars that is the middle
    of the lit faces. A thin strip beside round lamps hardly counts, or the glow would stand between the two."""
    for cls in ("light", "cover"):
        ids = np.flatnonzero((s.part == p) & (s.cls == cls))
        if len(ids):
            break
    else:
        return None
    q, piece = s.P[ids], connected(s.V[ids])
    area = np.linalg.norm(np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]), axis=1) / 2 + 1e-12
    low, high = np.full((piece.max() + 1, 3), np.inf), np.full((piece.max() + 1, 3), -np.inf)
    np.minimum.at(low, piece, q.min(1))
    np.maximum.at(high, piece, q.max(1))
    width = np.bincount(piece, weights=area) / np.maximum((high - low).max(1), 1e-4)
    weight = area * width[piece] ** 2
    return (q.mean(1) * weight[:, None]).sum(0) / weight.sum()


def place_of(s, p, middle):
    """Where a part that neither opens nor rolls has its bone."""
    shines = lens(s, p) if p in LIGHTS else None
    given = pivot(s, p) if shines is None and p not in WINDOWS else None
    return shines if shines is not None else middle if given is None else given


def usual_place(s, wheel):
    bar = [i for i, chain in enumerate(s.objects) if re.search(r"light ?bar", words(chain[0]))]  # lamps on the roof do not make the cabin higher
    lo, hi = s.box(~np.isin(s.part, list(wheel)) & ~np.isin(s.O, bar) & ~np.char.startswith(s.part.astype(str), "siren"))
    axles = [wheel[b]["centre"][1] for b in ("wheel_lf", "wheel_lr")] if "wheel_lf" in wheel else None

    def usual(name):
        _, x, axis, y, z, _ = SK["bones"][name]
        if axis == "axle" and axles:
            y = axles[1] + (axles[0] - axles[1]) * y
        else:
            y = lo[1] + (hi[1] - lo[1]) * y
        return np.array([x * (hi[0] - lo[0]) / 2, y, lo[2] + (hi[2] - lo[2]) * z])

    return usual


def hinge(s, p, pos, limits):
    """Position and reach of a part that opens."""
    a, b = s.box(s.part == p)
    m, given = (a + b) / 2, pivot(s, p)
    size = b - a
    if p.startswith("door_"):
        left = "dside" in p
        limits[p] = ((0, 0, -1.2), (0, 0, 0)) if left else ((0, 0, 0), (0, 0, 1.2))
        if KIND == "trailer":  # doors at the back swing around their outer edge
            limits[p] = ((0, 0, -1.25), (0, 0, 0)) if left else ((0, 0, 0), (0, 0, 1.25))
            pos[p] = given if given is not None else np.array([a[0] if left else b[0], m[1], m[2]])
            return
        if given is not None and given[1] > b[1] - 0.25 * size[1]:
            pos[p] = given
            return
        panel = s.P[(s.part == p) & (s.cls != "glass")].reshape(-1, 3)
        edge = panel[panel[:, 1] > panel[:, 1].max() - 0.12]
        low = edge[edge[:, 2] < np.quantile(edge[:, 2], 0.6)]
        pos[p] = np.array([np.quantile(low[:, 0], 0.15 if left else 0.85) + (0.03 if left else -0.03), b[1] - 0.01, m[2]])
        return
    edge = s.P[s.part == p].reshape(-1, 3)
    if p == "bonnet":
        front = given is not None and given[1] > b[1] - 0.25 * size[1]  # hinged at the nose
        if front or given is not None and given[1] < a[1] + 0.25 * size[1]:
            pos[p] = np.array([0, given[1], given[2]])
        else:
            pos[p] = np.array([0, a[1] + 0.02, edge[edge[:, 1] < a[1] + 0.1][:, 2].mean()])
        limits[p] = ((-1.1, 0, 0), (0, 0, 0)) if front else ((0, 0, 0), (1.1, 0, 0))
    else:  # boot: hinged at the front edge, a tailgate that folds down at its lower one
        down = given is not None and size[2] > size[1] and given[2] < a[2] + 0.2 * size[2]
        if down or given is not None and given[1] > b[1] - 0.3 * size[1]:
            pos[p] = np.array([0, given[1], given[2]])
        else:
            pos[p] = np.array([0, b[1] - 0.02, edge[edge[:, 1] > b[1] - 0.1][:, 2].mean()])
        limits[p] = ((0, 0, 0), (1.5, 0, 0)) if down else ((-1.1, 0, 0), (0, 0, 0))


def skeleton(s, wheel, have):
    """{bone: (parent, position, limits or None, rotation)}, parents first."""
    usual, bones = usual_place(s, wheel), SK["bones"]
    present = sorted({p for p in s.part if p != "bodyshell"})
    pos = {n: usual(n) for n, row in bones.items() if row[0] >= NEEDED_SHARE and not ONLY_WHEN_THERE.match(n)}
    wanted = {"car": ("headlight_l", "headlight_r", "taillight_l", "taillight_r", "chassis_lowlod"), "bike": ("headlight_l", "taillight_l")}
    wanted["trailer"] = ("taillight_l", "taillight_r", "chassis_lowlod")
    lamps = [n for n in bones if re.match(r"brakelight_[lr]|reversinglight_|indicator_", n) and KIND == "car" and len(wheel) == 4]
    rear = ("seat_dside_r", "seat_pside_r") if len(have) == 4 or KIND == "boat" else ("seat_r",) if KIND == "bike" and two_seats(s, usual) else ()
    for n in (*wanted.get(KIND, ()), *lamps, *rear):
        if n in bones:
            pos[n] = usual(n)
    for n in ("chassis", "bodyshell", "chassis_dummy", *(("chassis_lowlod",) if KIND in ("car", "trailer") else ())):
        pos[n] = np.zeros(3)
    limits, parent, turn = {}, {}, {}
    for p in present:
        a, b = s.box(s.part == p)
        if p.startswith("door_") or p in ("bonnet", "boot"):
            hinge(s, p, pos, limits)
        elif p in wheel:
            pos[p] = wheel[p]["centre"]
        else:
            pos[p] = place_of(s, p, (a + b) / 2)
            if p in ("windscreen", "windscreen_r", "bumper_f", "bumper_r"):
                pos[p] = np.array([0, *pos[p][1:]])
        if (carrier := WINDOWS.get(p, "boot" if p == "windscreen_r" else None)) in present and within(s, p, carrier):
            parent[p] = carrier
    for d in have:
        handle(s, d, pos, parent)
    for n, w in wheel.items():
        pos[n], end = w["centre"], n[6:]
        if f"hub_{end}" in bones and f"hub_{end}" not in present:
            pos[f"hub_{end}"] = w["centre"]
        if f"suspension_{end}" in bones and f"suspension_{end}" not in present:
            pos[f"suspension_{end}"] = np.array([usual(f"suspension_{end}")[0], *w["centre"][1:]])
    if "steeringwheel" in pos:
        turn["steeringwheel"] = Matrix.Rotation(steering_lean(s) if "steeringwheel" in present else STEERING_LEAN, 3, "X")
    if "steeringwheel" in present and KIND == "car":  # the driver sits where the wheel is: median distance of the game's cars
        st = pos["steeringwheel"]
        seat = np.array([st[0], st[1] - 0.30, st[2] - 0.345])
        pos["seat_dside_f"], pos["seat_pside_f"] = seat, seat * (-1, 1, 1)
    exhausts(s, pos)
    if KIND == "bike":
        bike(s, wheel, pos, parent, turn, present)
    if KIND == "boat":
        for n in ("static_prop", "static_prop2"):
            if n in pos and n.replace("static_prop", "rudder") in pos:
                parent[n] = n.replace("static_prop", "rudder")
    if KIND == "trailer":
        hitch(s, pos)
    decided["driver"] = {
        "car": "seated behind the steering wheel",
        "boat": "seated where the game's boats have the driver; name an object seat_dside_f to say where",
        "bike": "seated where the game's bikes have the rider; name an object seat_f to say where",
        "trailer": "nobody: a trailer has no seats",
    }[KIND]
    if KIND == "car" and "steeringwheel" not in present:
        decided["driver"] = "seated where the game's cars have the driver: no steering wheel was found in the model"
    seats_by_name(s, pos)
    out = {"chassis": (None, pos["chassis"], None, None)}
    todo = {n: p for n, p in pos.items() if n != "chassis"}
    while todo:  # parents before their children
        ready = [n for n in todo if parent.get(n, "chassis") in out]
        for n in ready:
            out[n] = (parent.get(n, "chassis"), np.asarray(todo.pop(n), float), limits.get(n), turn.get(n))
    return out


def within(s, pane, panel):
    """Whether the pane sits in this door or tailgate. A side window behind the last door is part of the body."""
    (a, b), (c, d) = s.box(s.part == pane), s.box(s.part == panel)
    m = (a + b) / 2
    return bool((m > c - 0.03).all() and (m < d + 0.03).all())


def handle(s, d, pos, parent):
    """The outer handle, where a hand reaches for the door."""
    if KIND == "trailer":
        return
    h = "handle_" + d[5:]
    a, b = s.box(s.part == d)
    names = [i for i, chain in enumerate(s.objects) if re.search(r"handle", words(chain[0]))]
    m = (s.part == d) & np.isin(s.O, names)
    if m.any():
        pos[h] = s.P[m].reshape(-1, 3).mean(0)
    else:
        pos[h] = np.array([a[0] if "dside" in d else b[0], a[1] + 0.15 * (b[1] - a[1]), a[2] + 0.62 * (b[2] - a[2])])
    parent[h] = d


def steering_lean(s):
    """How the steering column leans, measured on the wheel: it turns around the axis of its rim."""
    p = s.P[s.part == "steeringwheel"].reshape(-1, 3)
    p = p[np.linalg.norm(p - p.mean(0), axis=1) > 0.6 * np.linalg.norm(p - p.mean(0), axis=1).max()]
    axis = np.linalg.svd(p - p.mean(0), full_matrices=False)[2][2]
    axis = axis if axis[1] > 0 else -axis
    lean = math.atan2(axis[2], axis[1])
    return lean if -1.3 < lean < 0.1 else STEERING_LEAN


def exhausts(s, pos):
    ids = [i for i, chain in enumerate(s.objects) if re.search(r"exhaust|muffler|tail ?pipe", words(chain[0]))]
    q = s.P[np.isin(s.O, ids)].reshape(-1, 3)
    if not len(q):
        return
    both = np.ptp(q[:, 0]) > 0.5
    for n, mine in (("exhaust", q[q[:, 0] < 0] if both else q), ("exhaust_2", q[q[:, 0] >= 0] if both else q[:0])):
        if len(mine):
            pos[n] = np.array([mine[:, 0].mean(), mine[:, 1].min(), mine[:, 2].mean()])


def two_seats(s, usual):
    """Room for a passenger behind the rider: something at seat height that far back."""
    spot = usual("seat_r")
    p = s.P[~np.char.startswith(s.part.astype(str), "wheel")].reshape(-1, 3)
    return bool(((np.abs(p[:, 0]) < 0.2) & (np.abs(p[:, 1] - spot[1]) < 0.12) & (np.abs(p[:, 2] - spot[2]) < 0.14)).any())


def bike(s, wheel, pos, parent, turn, present):
    """Fork, handlebars and front wheel turn around one leaning line through the front wheel."""
    lean = Matrix.Rotation(FORK_LEAN, 3, "X")
    at = wheel["wheel_lf"]["centre"]
    head = pos["forks_u"].copy()
    pos["forks_u"] = np.array([0, at[1] - math.tan(FORK_LEAN) * (head[2] - at[2]), head[2]])
    pos["forks_l"] = pos["handlebars"] = pos["forks_u"]
    for n in ("forks_u", "forks_l", "handlebars"):
        turn[n] = lean
    parent.update({"forks_l": "forks_u", "wheel_lf": "forks_l", "hbgrip_l": "handlebars", "hbgrip_r": "handlebars"})
    parent.update({n: "forks_u" for n in ("headlight_l", "headlight_r", "indicator_lf", "indicator_rf") if n in pos})
    if "swingarm" in present:
        a, b = s.box(s.part == "swingarm")
        given = pivot(s, "swingarm")
        pos["swingarm"] = given if given is not None else np.array([0, b[1] - 0.03, (a[2] + b[2]) / 2])
    else:
        pos["swingarm"] = np.array([0, *(0.65 * wheel["wheel_lr"]["centre"] + 0.35 * at)[1:]])
    parent["wheel_lr"] = "swingarm"
    if "handlebars" in present:
        p = s.P[s.part == "handlebars"].reshape(-1, 3)
        p = p[p[:, 2] > np.quantile(p[:, 2], 0.4)]
        for n, side in (("hbgrip_l", -1), ("hbgrip_r", 1)):
            far = (p[:, 0] * side).max()
            end = p[p[:, 0] * side > far - 0.1]
            pos[n] = np.array([side * (far - 0.06), *end[:, 1:].mean(0)])


def hitch(s, pos):
    """The king pin, or the front end of a drawbar."""
    names = [i for i, chain in enumerate(s.objects) if re.search(r"king ?pin|hitch|coupling|drawbar|tow ?bar|attach", words(chain[0]))]
    m = np.isin(s.O, names)
    if not m.any():
        decided["hitch"] = "where the game's trailers have the pin; name an object hitch to say where"
        return
    a, b = s.box(m)
    long = b[1] - a[1] > 0.5
    pos["attach_male"] = np.array([0, b[1] - 0.06 if long else (a[1] + b[1]) / 2, (a[2] + b[2]) / 2])
    decided["hitch"] = "at the front end of the drawbar" if long else "at the object with that name"


def seats_by_name(s, pos):
    """An object named like a seat bone says exactly where somebody sits."""
    names = [chain[0].lower().partition(".")[0] for chain in s.objects]
    for n in sorted(set(names)):
        mine = np.isin(s.O, [i for i, x in enumerate(names) if x == n])
        if re.fullmatch(r"seat_([dp]side_[fr]\d?|[fr])", n) and mine.any():
            a, b = s.box(mine)
            marker = (b - a).max() < 0.35  # a small marker is the place itself, a whole seat has the hips low in front of its back
            pos[n] = np.array([(a[0] + b[0]) / 2, *(a + (b - a) * (0.5 if marker else (0, 0.65, 0.2)))[1:]])


def solid_bones(parts, bones, seats):
    """Bones with a collision of their own."""
    return {p for p in parts if is_panel(p)} | {n for n in seats if n in bones} | {"chassis", "chassis_dummy"} | ({"chassis_lowlod"} & bones.keys())
