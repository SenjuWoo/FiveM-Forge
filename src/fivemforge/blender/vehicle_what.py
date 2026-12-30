"""What an object and a material of somebody's model are: from --parts and --paint, from their names, from their look."""

import re

import numpy as np
from vehicle_base import BONES, DOORS, EXACT, KIND, LIGHTS, OPTIONAL, SOLID, WINDOWS, args, decided, match, words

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
        ("dials", r"dials?|gauges?|speedo\w*|tacho\w*|instrument ?(?:cluster|panel)|instruments"),
        ("interior", r"interior|cockpit|dash(?:board)?|cabin|carpets?|console|pedals?|gear ?(?:stick|shift|lever)|shifter|roll ?cage|armaturen"),
    )
]
# parts only some kinds of vehicles have; they are asked before the table above
MORE = {
    "bike": [
        ("handlebars", r"handle ?bars?|lenker|steering|grips?|levers?|triple ?(?:tree|clamp)|front (?:fairing|mask)"),
        ("forks_l", r"(?:front |lower )?(?:forks?|suspension)|gabel|front (?:fender|mud ?guard)"),
        ("swingarm", r"swing ?arms?|schwinge|chain ?guard|rear (?:fender|mud ?guard)"),
    ],
    "trailer": [("legs", r"legs?|landing ?(?:gear|legs?)|stands?"), ("attach_male", r"king ?pin|hitch|coupling|drawbar|tow ?bar")],
    "boat": [("rudder", r"rudders?"), ("static_prop", r"prop(?:eller)?s?|screws?")],
}
MORE = [(k, re.compile(rf"\b(?:{p})\b")) for k, p in MORE.get(KIND, ())]
FRONT_WORDS, REAR_WORDS = re.compile(r"\b(front|fl|fr|lf|rf|vorne)\b"), re.compile(r"\b(rear|back|rl|rr|lr|hinten)\b")
FRONT_KINDS, REAR_KINDS = {"bonnet", "headlight", "steeringwheel"}, {"boot", "taillight", "brakelight", "reversinglight", "exhaust"}
FRONT_KINDS |= {"handlebars", "forks_l", "forks_u", "attach_male"}
REAR_KINDS |= {"swingarm", "rudder", "static_prop"}
MATERIAL = [
    (k, re.compile(rf"\b(?:{p})\b"))
    for k, p in (
        ("glass", r"glass|windows?|wind ?(?:shield|screen)s?|glas|vidrio|verre"),
        ("tire", r"t[iy]res?|rubber|reifen|gummi"),
        ("rim", r"rims?|alloys?|felgen?|wheels?"),
        ("dials", r"dials?|gauges?|speedo\w*|tacho\w*|instrument ?(?:cluster|panel)|instruments"),
        ("badge", r"badges?|emblems?|logos?|decals?|stickers?"),
        ("light", r"(?:head|tail|brake|fog|rear|front)? ?(?:lights?|lamps?|led)|indicators?|emissi(?:ve|on)"),
        ("plate", r"(?:licen[cs]e|number)? ?plates?"),
        ("interior", r"interior|leather|seats?|carpet|fabric|dash(?:board)?|alcantara|upholstery"),
        ("shut", r"(?:door )?(?:shuts?|jambs?|sills?)"),
        ("paint2", r"(?:paint|colou?r) ?(?:secondary|two|b)|(?:secondary|second|accent|trim) (?:paint|colou?r)|secondary|zweitfarbe"),
        ("paint", r"(?:car|body)? ?(?:paint|colou?r|lack)|car ?body|body(?:work)?|karosserie|carrosserie|primary|exterior"),
    )
]


class Look:
    """What a material looks like: colour, the pictures `base`, `normal` and `shine` (roughness and metalness), `clear` = see-through, `glow`,
    `rough` and `metal` from 0 to 1."""

    def __init__(self, m, tint=None):
        self.colour, self.base, self.normal, self.shine = (0.5, 0.5, 0.5), None, None, None
        self.clear, self.glow, self.rough, self.metal = False, False, 0.6, 0.0
        if m is None:
            return
        self.colour, self.clear = tuple(m.diffuse_color[:3]), m.diffuse_color[3] < 0.6
        if not m.node_tree:
            return
        n = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if n is None:
            self.base, self.clear = next((x.image for x in m.node_tree.nodes if x.type == "TEX_IMAGE" and x.image), None), False
            return
        at = n.inputs
        self.colour = tuple(float(x) for x in np.clip(constant(at["Base Color"]) * (1 if tint is None else tint), 0, 1))
        self.base, self.normal, self.shine = (image(at[k]) for k in ("Base Color", "Normal", "Roughness"))
        self.clear = constant(at["Alpha"])[0] < 0.6 or constant(at["Transmission Weight"])[0] > 0.4
        self.glow = constant(at["Emission Strength"])[0] > 0 and (
            at["Emission Color"].is_linked or max(at["Emission Color"].default_value[:3]) > 0.05
        )
        self.rough, self.metal = float(constant(at["Roughness"])[0]), float(constant(at["Metallic"])[0])


def constant(socket, depth=8):
    """The fixed factor that reaches a socket. Importers multiply it with a picture or with the vertex colours; both count as white here."""

    def plain(s):
        v = s.default_value
        return np.array(v[:3], float) if hasattr(v, "__len__") else np.array([v] * 3, float)

    if not socket.is_linked:
        return plain(socket)
    link = socket.links[0]
    node = link.from_node
    if depth == 0 or node.type in ("TEX_IMAGE", "VERTEX_COLOR", "ATTRIBUTE"):
        return np.ones(3)
    if node.type in ("RGB", "VALUE"):
        return plain(link.from_socket)
    if node.type == "MATH" and node.operation == "MULTIPLY":
        return constant(node.inputs[0], depth - 1) * constant(node.inputs[1], depth - 1)
    if node.type == "MIX" and node.data_type == "RGBA" and node.blend_type == "MULTIPLY":
        a, b = (s for s in node.inputs if s.type == "RGBA")
        k = constant(node.inputs[0], depth - 1)[0]
        return constant(a, depth - 1) * (1 - k + k * constant(b, depth - 1))
    if node.type == "MATH" and node.operation == "SUBTRACT":  # 1 - x
        return np.clip(constant(node.inputs[0], depth - 1) - constant(node.inputs[1], depth - 1), 0, 1)
    return np.ones(3)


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


def looks(s):
    """The Look of every material of the model."""
    if not hasattr(s, "looks"):
        s.looks = [Look(m, s.tint.get(i)) for i, m in enumerate(s.materials)]
    return s.looks


def kinds(s):
    """Kind per object. An entry of --parts wins, then the object's own name, then its parents' names."""
    given = {k.lower(): v.lower() for k, v in args.get("parts", {}).items()}
    known = set(BONES) | ({*DOORS, *WINDOWS} if KIND == "car" else set()) | set(LIGHTS)
    allowed = {k for k, _ in (*KINDS, *MORE)} | {"body", "bodyshell"}

    def bone(v):
        return v in known or any(r.fullmatch(v) for r in (OPTIONAL, EXACT, SOLID))

    wrong = sorted({v for v in given.values() if v not in allowed and not bone(v) and not re.fullmatch(r"siren[_ -]?\d+", v)})
    if wrong:
        raise ValueError(
            f"--parts: {wrong[0]!r} is no part of a {KIND}. Use {', '.join(sorted(allowed))}, extra_1 to extra_9, extra_ten, extra_11, extra_12, "
            "siren1 to siren20, or a bone such as door_dside_f, wheel_lf, window_lf, misc_a"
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
            kind = f"siren{lamp[1]}" if lamp else said or (stem if bone(stem) else match(MORE, words(name)) or match(KINDS, words(name)))
            if kind:
                break
        out.append(kind or "body")
    if unknown:
        raise ValueError(
            f"--parts names objects that are not in the file: {', '.join(sorted(unknown))}. Objects: {', '.join(c[0] for c in s.objects[:30])}"
        )
    return out


def classes(s, kind):
    """Class per material: paint, paint2, glass, tire, rim, light, plate, interior, dials, badge, shut or plain."""
    wanted, second = ({p.lower() for p in args.get(k) or []} for k in ("paint", "paint2"))
    names = [(m.name if m else "") for m in s.materials]
    missing = (wanted | second) - {n.lower() for n in names}
    if missing:
        raise ValueError(
            f"--{'paint' if missing & wanted else 'paint2'} names materials that are not in the file: {', '.join(sorted(missing))}. "
            f"Materials: {', '.join(n or 'none' for n in names[:30])}"
        )
    kd = np.array(kind)[s.O]
    area = np.linalg.norm(np.cross(s.P[:, 1] - s.P[:, 0], s.P[:, 2] - s.P[:, 0]), axis=1) / 2
    out = []
    for name, look in zip(names, looks(s)):
        c = match(MATERIAL, words(name))
        if look.clear and c not in ("light", "badge"):
            c = "glass"
        if c is None and look.glow:
            c = "light"
        if c in ("paint", "paint2") and look.base or c == "badge" and not look.base:
            c = None  # its colours are in a texture: painting over them would lose them
        out.append("paint" if name.lower() in wanted else "paint2" if name.lower() in second else c or "plain")
    if "paint" not in out:
        body = np.isin(kd, ("body", "bodyshell", "door", "bonnet", "boot", "wing", "bumper", *DOORS))
        share = [area[body & (s.M == i)].sum() / max(area[body].sum(), 1e-9) for i in range(len(out))]
        i = max(range(len(out)), key=lambda i: share[i])
        if out[i] == "plain" and share[i] > 0.25 and not any(k.base and x > 0.15 for k, x in zip(looks(s), share)):
            out[i] = "paint"
            decided["paint"] = f"material {names[i] or 'none'!r}: it covers most of the body"
        else:
            textured = [names[i] for i in range(len(out)) if looks(s)[i].base and (body & (s.M == i)).any()]
            decided["paint"] = "none: the body's colours are in a texture, so colours set in the game do nothing" + (
                f'. Paintable instead: --paint "{textured[0]}"' if textured else ""
            )
    else:
        decided["paint"] = "material " + ", ".join(repr(n) for n, c in zip(names, out) if c == "paint")
    if "paint2" in out:
        decided["second paint"] = "material " + ", ".join(repr(n) for n, c in zip(names, out) if c == "paint2")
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
