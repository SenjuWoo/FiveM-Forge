"""Friendly names for the fields people tune, and what a weapon's numbers mean in a fight."""
from __future__ import annotations

import math

from ..util import ForgeError
from . import schema

HEALTH = 100  # a freemode ped has 200 and dies at 100
# health per hit of a standing attack, from the game's common/data/action/damages.meta: Damage in weapons.meta is 0 for every melee weapon
BLADE_OR_CLUB, FIST = 75, 20
MELEE = ("a melee hit takes what the attack says, not the weapon: 75 with every blade and club, 20 with fists (the game's action/damages.meta). "
         "The weapon file only multiplies it: --set melee=0.5. Calculated, not tried in the game")
# short name -> (field, what it does)
KNOBS = {
    "damage": ("Damage", "health per bullet; a ped has 100 to lose, plus up to 100 armour"),
    "melee": ("MeleeDamageMultiplier", "melee weapons: times 75 (blades, clubs) or 20 (fists) per hit; -1 is 1, the stone hatchet has 3"),
    "rpm": ("TimeBetweenShots", "rounds per minute; the file holds seconds between shots"),
    "clip": ("ClipSize", "rounds per magazine; a clip component overrides it, so both are written"),
    "range": ("WeaponRange", "metres a bullet travels"),
    "falloff_start": ("DamageFallOffRangeMin", "metres until damage starts to drop"),
    "falloff_end": ("DamageFallOffRangeMax", "metres where the drop is complete"),
    "falloff": ("DamageFallOffModifier", "share of damage left after the drop: 0.3 = 30%"),
    "headshot": ("NetworkHeadShotPlayerDamageModifier", "multiplier for a player shot in the head by a player"),
    "headshot_npc": ("HeadShotDamageModifierPlayer", "multiplier for an NPC shot in the head by a player"),
    "limbs": ("NetworkHitLimbsDamageModifier", "multiplier for arms and legs in multiplayer"),
    "vehicle": ("VehicleDamageModifier", "multiplier against vehicles"),
    "pellets": ("BulletsInBatch", "bullets per shot (shotguns)"),
    "pellet_spread": ("BatchSpread", "how far the pellets of one shot spread"),
    "spread": ("AccuracySpread", "cone of fire; lower is more accurate"),
    "bloom": ("RecoilAccuracyMax", "how much sustained fire widens the cone"),
    "recoil": ("RecoilShakeAmplitude", "camera shake per shot; the game has no climb, see guide weapons#recoil"),
    "penetration": ("Penetration", "how much a bullet goes through material"),
    "force": ("Force", "push on what it hits"),
    "reload": ("AnimReloadRate", "speed of the reload animation: 1.2 = 20% faster"),
    "speed": ("Speed", "bullet speed in metres per second"),
    "lockon": ("LockOnRange", "metres for aim lock with a controller"),
}
MORE = ("melee", "limbs", "vehicle", "pellet_spread", "bloom", "penetration", "force", "speed", "lockon", "headshot_npc")


def parse(pairs: list[str]) -> dict:
    """["damage=34,rpm=600", "Fx.FlashFx=muz_pistol"] -> {"damage": 34.0, ...}; checked against the weapon structure."""
    out: dict = {}
    for text in pairs:
        for pair in [text] if text.startswith("flags") else text.split(","):
            key, sep, raw = pair.partition("=")
            key, raw = key.strip(), raw.strip()
            if not sep or not raw:
                raise ForgeError(f"expected name=value, got {pair!r}", f"for example --set damage=34,rpm=600; names: {', '.join(KNOBS)}, flags, or a field of the file")
            field, value = resolve(key, raw)
            out[field] = value
    return out


def resolve(key: str, raw: str) -> tuple[str, object]:
    if key == "flags":
        known = set(schema.enum("CWeaponInfoFlags__Flags"))
        for w in raw.split():
            if w.lstrip("+-") not in known:
                raise ForgeError(f"no weapon flag {w.lstrip('+-')!r}", 'flags="+Silenced -Automatic"; names: ' + ", ".join(sorted(known)[:40]) + " ...")
        return "WeaponFlags", raw
    path = (KNOBS[key][0] if key in KNOBS else key).split(".")
    struct = "CWeaponInfo"
    for i, part in enumerate(path):
        known = schema.fields(struct)
        name = next((k for k in known if k.lower() == part.lower()), None)
        if not name:
            near = [k for k in known if part.lower() in k.lower()][:8]
            raise ForgeError(f"a weapon has no field {key!r}", f"did you mean {', '.join(near)}" if near else f"names: {', '.join(KNOBS)}")
        path[i], kind = name, known[name][0]
        if kind[0] == "S":
            struct = kind[2:]
    value = _typed(key, kind, raw)
    if key == "rpm":
        if value <= 0:
            raise ForgeError("rpm must be above 0", "for example rpm=600")
        value = round(60 / value, 4)
    if key in ("damage", "clip", "range", "pellets", "falloff_start", "falloff_end", "falloff", "spread") and value < 0:
        raise ForgeError(f"{key} cannot be negative", f"for example --set {key}=10")
    return ".".join(path), value


def _typed(key: str, kind: str, raw: str):
    try:
        if kind[0] == "f":
            v = float(raw)
            if not math.isfinite(v):
                raise ValueError
            return v
        if kind[0] == "i":
            return int(float(raw))
    except ValueError:
        raise ForgeError(f"{key} needs a number, got {raw!r}", f"for example --set {key}=10") from None
    if kind[0] == "b":
        if raw.lower() not in ("true", "false"):
            raise ForgeError(f"{key} is true or false, got {raw!r}", f"for example --set {key}=true")
        return raw.lower() == "true"
    if kind[0] == "e" and raw not in schema.enum(kind[2:]):
        raise ForgeError(f"{key} cannot be {raw!r}", f"possible: {', '.join(schema.enum(kind[2:])[:60])}")
    if kind[0] in "serB":
        return raw
    raise ForgeError(f"{key} is a structure, not a single value", "edit the file, then fivemforge weapon check")


def get(info: dict, field: str):
    struct, node = "CWeaponInfo", info
    *path, last = field.split(".")
    for p in path:
        struct, node = schema.fields(struct)[p][0][2:], node.get(p) or {}
    return node.get(last, schema.default(struct, last))


def apply(info: dict, changes: dict) -> dict:
    """{field: [old, new]} of what really changed."""
    done = {}
    for field, value in changes.items():
        old = get(info, field)
        if field == "WeaponFlags":
            words = old.split()
            if any(w[0] in "+-" for w in value.split()):
                for w in value.split():
                    if w[0] == "-":
                        words = [x for x in words if x != w[1:]]
                    elif w.lstrip("+") not in words:
                        words.append(w.lstrip("+"))
                value = " ".join(words)
        if old == value:
            continue
        *path, last = field.split(".")
        node = info
        for p in path:
            node = node.setdefault(p, {})
        node[last] = value
        done[field] = [old, value]
    hud = {"Damage": "HudDamage", "ClipSize": "HudCapacity", "WeaponRange": "HudRange", "TimeBetweenShots": "HudSpeed", "AccuracySpread": "HudAccuracy"}
    for field, bar in hud.items():  # the bars of the weapon wheel follow the numbers
        if field in done and bar not in changes and all(isinstance(x, (int, float)) and x > 0 for x in done[field]):
            old, new = done[field]
            ratio = old / new if field in ("TimeBetweenShots", "AccuracySpread") else new / old
            info[bar] = max(1, min(100, round(get(info, bar) * ratio)))
    return done


def summary(info: dict) -> dict:
    """The numbers a person compares, read from the metadata."""
    kind = get(info, "FireType")
    if kind == "MELEE":
        return {"damage": hit(info)}
    out = {"damage": get(info, "Damage")}
    flags = get(info, "WeaponFlags").split()
    if get(info, "BulletsInBatch") > 1:
        out["pellets"] = get(info, "BulletsInBatch")
    if get(info, "TimeBetweenShots") > 0:
        out["rpm"] = round(60 / get(info, "TimeBetweenShots"))
        out["automatic"] = "Automatic" in flags
    out.update(clip=get(info, "ClipSize"), range=get(info, "WeaponRange"))
    return out


def damage_at(info: dict, metres: float) -> float:
    """Damage of one bullet: full until the start of the falloff, then linear to the modifier at its end."""
    if metres > get(info, "WeaponRange"):
        return 0.0
    near, far, rest = get(info, "DamageFallOffRangeMin"), get(info, "DamageFallOffRangeMax"), get(info, "DamageFallOffModifier")
    share = 1.0 if metres <= near or far <= near else max(rest, 1 - (1 - rest) * (metres - near) / (far - near)) if metres < far else rest
    return get(info, "Damage") * share


def hit(info: dict) -> float:
    """Health one melee hit takes."""
    times = get(info, "MeleeDamageMultiplier")
    return round((FIST if "MeleeFist" in get(info, "WeaponFlags").split() else BLADE_OR_CLUB) * (times if times >= 0 else 1), 1)


def fight(info: dict) -> dict:
    """Shots and time to kill, calculated from the file. What server scripts change on top is not in it."""
    if get(info, "FireType") == "MELEE":
        one = hit(info)
        return {"without armour": {"damage": one, "hits": math.ceil(HEALTH / one - 1e-9)}} if one > 0 else {}
    if get(info, "FireType") != "INSTANT_HIT" or get(info, "Damage") <= 0:
        return {}
    pellets, gap = max(1, get(info, "BulletsInBatch")), get(info, "TimeBetweenShots")
    rows = {}
    for m in (5, 25, 50, 100):
        d = damage_at(info, m) * pellets
        if d <= 0:
            continue
        body, armour = math.ceil(HEALTH / d - 1e-9), math.ceil((HEALTH + 100) / d - 1e-9)
        rows[f"{m} m"] = {"damage": round(d, 1), "shots": body, "shots_with_100_armour": armour, "seconds": round((body - 1) * gap, 2)}
    return rows


def explain(info: dict, full: bool = False) -> dict:
    if get(info, "FireType") == "MELEE" and not full:
        return {k: {"value": get(info, f), "field": f, "does": text} for k, (f, text) in KNOBS.items() if k in ("melee", "force", "lockon")}
    return {k: {"value": round(60 / get(info, f), 1) if k == "rpm" and get(info, f) > 0 else get(info, f), "field": f, "does": text}
            for k, (f, text) in KNOBS.items() if full or k not in MORE}
