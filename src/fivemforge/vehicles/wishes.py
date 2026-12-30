"""Handling in the words of a driver: "more grip, less top speed", "bremst zu schlecht", "un poco mas de agarre".

    said, targets = apply(entry, "more grip, a bit less top speed")
    said     -> [{"wish": "more grip", "means": "more grip in bends and when pulling away"}, ...]
    targets  -> {"top": 201.3, "sprint_time": None}, for handling.aim() after everything else

Every wish has a subject and a direction. "a bit" halves the step, "a lot" doubles it, "20%" sets it. What is not understood is an error that
names the subjects, never a guess.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from ..util import ForgeError


@dataclass
class Subject:
    words: str  # pattern of its names
    more: str  # what "more" of it means
    less: str
    step: float = 0.10  # the usual change, as a part of the value
    scale: tuple = ()  # fields that are multiplied by 1 + step
    against: tuple = ()  # fields that are divided by it
    shift: dict = field(default_factory=dict)  # field -> what a usual step adds
    target: str = ""  # reached through handling.aim


SUBJECTS = {
    "top speed": Subject(
        r"top ?speed|max(imum)? speed|final speed|hochstgeschwindigkeit|endgeschwindigkeit|spitze|velocidad( maxima| punta)?|speed|geschwindigkeit|tempo",
        "a higher top speed",
        "a lower top speed",
        target="top",
    ),
    "acceleration": Subject(
        r"accelerat\w*|beschleunig\w*|aceleracion|acelera\w*|power|pull|torque|leistung|kraft|motor|engine|potencia|launch|start|0 ?(-|to|auf) ?100",
        "quicker from 0 to 100",
        "slower from 0 to 100",
        0.15,
        target="sprint_time",
    ),
    "handbrake": Subject(r"hand ?brakes?|handbremse|freno de mano", "a stronger handbrake", "a weaker handbrake", 0.3, ("fHandBrakeForce",)),
    "brakes": Subject(r"brak\w*|brems\w*|fren\w*|stopping power|bremsweg", "stronger brakes", "weaker brakes", 0.25, ("fBrakeForce",)),
    "grip": Subject(
        r"grip\w*|traction|haftung|bodenhaftung|traktion|agarre|traccion|stick\w*|road ?holding|strassenlage",
        "more grip in bends and when pulling away",
        "less grip: it slides earlier",
        0.10,
        ("fTractionCurveMax", "fTractionCurveMin"),
    ),
    "sliding": Subject(
        r"slid\w*|slip\w*|skid\w*|rutsch\w*|desliz\w*|derrap\w*|spin(s|ning)?( out)?|wheel ?spin",
        "less grip: it slides earlier",
        "more grip: it slides later",
        0.10,
        against=("fTractionCurveMax", "fTractionCurveMin"),
    ),
    "understeer": Subject(
        r"understeer\w*|untersteuer\w*|subvir\w*|push\w* wide",
        "more grip at the rear than in front",
        "more grip in front: it turns in better",
        shift={"fTractionBiasFront": -0.015},
    ),
    "oversteer": Subject(
        r"oversteer\w*|ubersteuer\w*|sobrevir\w*|tail ?happy|heck bricht aus",
        "more grip in front than at the rear",
        "more grip at the rear: the tail stays behind",
        shift={"fTractionBiasFront": 0.015},
    ),
    "steering": Subject(
        r"steer\w*|turn(s|ing)?( circle| radius| in)?|lenk\w*|wendig\w*|kurven\w*|direccion|gir(a|ar|o)\w*|agil\w*|corner\w*|curvas?",
        "the wheels turn further: tighter bends",
        "the wheels turn less far: calmer steering",
        0.12,
        ("fSteeringLock",),
    ),
    "suspension": Subject(
        r"suspension|springs?|shocks?|feder\w*|fahrwerk|amortiguadores",
        "a stiffer suspension",
        "a softer suspension",
        0.25,
        ("fSuspensionForce", "fAntiRollBarForce"),
    ),
    "stiffness": Subject(
        r"stiff\w*( suspension| springs?)?|hard(er)?( suspension| springs?)?|hart(er|es|eres)?( fahrwerk)?|straff\w*|steif\w*|rigid\w*|(suspension )?(mas )?dur[ao]s?",
        "a stiffer suspension",
        "a softer suspension",
        0.25,
        ("fSuspensionForce", "fAntiRollBarForce"),
    ),
    "softness": Subject(
        r"soft\w*( suspension| springs?)?|weich\w* fahrwerk|suspension (mas )?(suave|blanda)|comfort\w*|weich\w*|komfort\w*|suaves?|blandas?|blandos?|smooth\w*",
        "a softer suspension",
        "a stiffer suspension",
        0.25,
        against=("fSuspensionForce", "fAntiRollBarForce"),
    ),
    "ride height": Subject(
        r"ride height|ground clearance|height|bodenfreiheit|hohe|altura|high(er)?|hoher\w*|alt[ao]|lift\w*|raise\w*",
        "higher on its wheels",
        "lower on its wheels",
        shift={"fSuspensionRaise": 0.03},
    ),
    "lowness": Subject(
        r"low(er|ered)?|tief(er)?\w*|baj[ao]\w*|slam\w*", "lower on its wheels", "higher on its wheels", shift={"fSuspensionRaise": -0.03}
    ),
    "tipping over": Subject(
        r"tip\w*|roll\w*( over)?|flip\w*|kipp\w*|umfall\w*|uberschlag\w*|vuelc\w*|volcar|body ?roll|lean\w*|wank\w*",
        "it leans more",
        "the weight sits lower and it leans less",
        shift={"vecCentreOfMassOffset.z": 0.08},
        against=("fAntiRollBarForce",),
        step=0.2,
    ),
    "stability": Subject(
        r"stab\w*|estab\w*|control\w*|kontrolle|safe(r|ty)?|sicher\w*|easy|easier|leicht zu fahren|planted",
        "the weight sits lower, more grip at the rear",
        "livelier: the weight sits higher",
        shift={"vecCentreOfMassOffset.z": -0.05, "fTractionBiasFront": -0.008},
    ),
    "weight": Subject(r"weight|mass|gewicht|peso", "heavier: it pushes other cars more", "lighter: other cars push it around more", 0.2, ("fMass",)),
    "heaviness": Subject(
        r"heav\w*|schwer\w*|pesad\w*", "heavier: it pushes other cars more", "lighter: other cars push it around more", 0.2, ("fMass",)
    ),
    "lightness": Subject(
        r"light(er|ness|weight)?|leicht\w*|ligero|liger\w*",
        "lighter: other cars push it around more",
        "heavier: it pushes other cars more",
        0.2,
        against=("fMass",),
    ),
    "damage": Subject(
        r"damage\w*|dent\w*|schaden|schaeden|beschadig\w*|dano\w*|fragile|weak\w*|empfindlich\w*|breaks?|broken|kaputt",
        "it is damaged sooner",
        "it takes more before it is damaged",
        0.3,
        ("fCollisionDamageMult", "fDeformationDamageMult", "fEngineDamageMult", "fWeaponDamageMult"),
    ),
    "toughness": Subject(
        r"tough\w*|strong(er)? body|armou?r\w*|robust\w*|stabiler gebaut|resisten\w*|durab\w*|indestructible",
        "it takes more before it is damaged",
        "it is damaged sooner",
        0.3,
        against=("fCollisionDamageMult", "fDeformationDamageMult", "fEngineDamageMult", "fWeaponDamageMult"),
    ),
    "shifting": Subject(
        r"shift\w*|gear ?(changes?|box|shifts?)|schalt\w*|getriebe|cambios?|transmission",
        "quicker gear changes",
        "slower gear changes",
        0.5,
        ("fClutchChangeRateScaleUpShift", "fClutchChangeRateScaleDownShift"),
    ),
    # words that are subject and direction at once
    "quick": Subject(
        r"fast(er)?|quick(er)?|schnell(er|eres)?|rapid[ao]|flott\w*",
        "a higher top speed and quicker from 0 to 100",
        "a lower top speed and slower from 0 to 100",
        target="both",
    ),
    "slow": Subject(
        r"slow(er)?|langsam\w*|lent[ao]",
        "a lower top speed and slower from 0 to 100",
        "a higher top speed and quicker from 0 to 100",
        target="neither",
    ),
}
MORE = r"more|good|strong|high|tight|better|higher|increase\w*|improve\w*|raise|add|greater|bigger|stronger|harder|quicker|faster|tighter|longer|mehr|gut\w*|stark\w*|besser\w*|hoher\w*|starker\w*|schneller\w*|erhoh\w*|mas|mejor\w*|mayor|aument\w*|subir?|\+"
LESS = r"less|worse|lower|reduce\w*|decrease\w*|weaker|fewer|no|not|dont|doesnt|shouldnt|never|without|stop|smaller|slower|cut|avoid|shorter|weniger|schlechter\w*|niedriger\w*|geringer\w*|schwacher\w*|kein\w*|nicht|ohne|menos|peor|menor|reduc\w*|bajar?|sin|-"
TOO_MUCH = r"too (much|high|strong|many|fast|quick|good|hard|stiff|soft|heavy|light|low|slow|slippery|easily)|zu (viel|hoch|stark|schnell|hart|weich|schwer|leicht|tief|langsam)|too|zu|demasiad\w*|muy"
TOO_LITTLE = r"too (little|weak|bad|poor|low)|not enough|zu (wenig|schwach|schlecht|gering|niedrig)|nicht genug|muy poc[ao]|poc[ao]|falta\w*|bad|poor|schlecht\w*|mal[ao]?|needs?|braucht|necesita"
SMALL = r"(a )?(little )?bit|slight\w*|a little|somewhat|etwas|bisschen|ein wenig|un poco|algo|un poquito"
BIG = r"much|a lot|lots|way|very|really|far|viel|deutlich|sehr|mucho|bastante|extrem\w*|insane\w*|super"
# the change itself is in the word: "faster" needs no "more"
OWN = (
    "quick",
    "slow",
    "ride height",
    "stiffness",
    "heaviness",
    "lightness",
    "softness",
    "lowness",
    "sliding",
    "understeer",
    "oversteer",
    "tipping over",
    "toughness",
)
STYLES = {
    "drift": r"drift\w*",
    "offroad": r"off ?road\w*|gelande\w*|todoterreno",
    "race": r"rac(e|ing) ?car|rennwagen|coche de carreras",
    "realistic": r"realis\w*",
}
LIMITS = {
    "fTractionCurveMax": (0.8, 3.2), "fTractionCurveMin": (0.7, 3.0), "fTractionBiasFront": (0.4, 0.6), "fBrakeForce": (0.1, 2.0), "fHandBrakeForce": (0.1, 3.0),
    "fSteeringLock": (15, 65), "fSuspensionForce": (0.8, 5.0), "fAntiRollBarForce": (0, 2.0), "fSuspensionRaise": (-0.15, 0.4), "vecCentreOfMassOffset.z": (-0.6, 0.4),
    "fClutchChangeRateScaleUpShift": (0.5, 12), "fClutchChangeRateScaleDownShift": (0.5, 12),
}  # fmt: skip


def plain(text: str) -> str:
    text = text.lower().replace("ß", "ss").replace("'", "")
    text = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"(?<!\d)[.!?]|[.!?](?!\d)", " , ", text)).strip()


def _has(pattern: str, text: str):
    return re.search(rf"(?<![\w%])(?:{pattern})(?!\w)", text)


def _subject(text: str) -> str | None:
    """The subject whose name covers most of the words, the first of them when two are as long."""
    found = [(len(m[0]), -i, name) for i, (name, s) in enumerate(SUBJECTS.items()) if (m := _has(s.words, text))]
    strong = [f for f in found if f[2] not in ("quick", "slow", "lowness", "lightness", "heaviness")]
    return max(strong or found)[2] if found else None


def _direction(text: str, name: str) -> int | None:
    rest = re.sub(rf"(?<![\w%])(?:{SUBJECTS[name].words})(?!\w)", " ", text, count=1)
    if _has(TOO_LITTLE, rest) and not _has(r"too (much|many)", rest):
        return 1
    if _has(r"(too|zu|demasiad\w*|muy)", rest):  # "too much grip", and "too slow": the word itself says what there is too much of
        return -1
    if _has(LESS, rest):
        return -1
    if _has(MORE, rest):
        return 1
    return None


def split(text: str) -> list[str]:
    return [p for x in re.split(r"[,;\n]|(?<!\w)(?:and|but|und|aber|y|pero|dafur|plus)(?!\w)", plain(text)) if (p := x.strip(" ,"))]


def read(text: str) -> list[dict]:
    """[{"wish", "subject", "way": 1 or -1, "amount": None or a part or a number}]"""
    out, last = [], None
    for part in split(text):
        style = next((s for s, words in STYLES.items() if _has(words, part)), None)
        if style:
            out.append({"wish": part, "style": style})
            continue
        name = _subject(part)
        if not name:
            if out and _has(r"please|bitte|por favor|thanks|danke|gracias|the car|it|car|auto", part) and len(part.split()) < 4:
                continue
            raise ForgeError(
                f"not understood: {part!r}",
                "say more or less of one of these: "
                + ", ".join(k for k in SUBJECTS if k not in ("quick", "slow", "lightness", "heaviness", "softness", "stiffness", "lowness")),
            )
        way = _direction(part, name)
        if way is None:
            way = 1 if name in OWN else last
        number = re.search(
            r"(\d+(?:\.\d+)?) ?(%|percent|prozent|por ciento|km/?h|kmh|kph|mph|cm|s\b|sec\w*|sekunden|segundos)?",
            part.replace("0 to 100", "").replace("0-100", "").replace("0 auf 100", ""),
        )
        unit = (number[2] or "").replace("/", "") if number else ""
        if way is None and not (number and SUBJECTS[name].target):
            raise ForgeError(f"{part!r}: more of it, or less?", f"say it with a direction: more {name}, less {name}")
        amount = 0.5 if _has(SMALL, part) else 2.0 if _has(BIG, re.sub(r"too much|zu viel", "", part)) else 1.0
        out.append({"wish": part, "subject": name, "way": way or 1, "times": amount, "number": float(number[1]) if number else None, "unit": unit})
        last = way
    if not out:
        raise ForgeError("no wish in that text", 'for example --want "more grip, less top speed"')
    return out


def apply(e, text: str, now: dict) -> tuple[list[dict], dict]:
    """Change the entry. `now` = handling.performance(entry), the targets are counted from it."""
    said, targets, top, sprint = [], {"top": None, "sprint_time": None}, 1.0, 1.0
    for w in read(text):
        if "style" in w:
            from .handling import apply_style

            apply_style(e, w["style"])
            said.append({"wish": w["wish"], "means": f"the style {w['style']}"})
            continue
        s, way = SUBJECTS[w["subject"]], w["way"]
        exact = bool(w["number"]) and w["unit"] in ("%", "percent", "prozent", "por ciento")
        step = w["number"] / 100 if exact else s.step * w["times"]
        if not 0 < step < 5:
            raise ForgeError(f"{w['wish']!r}: {step:.0%} is no sensible change", "use 1% to 400%, or words: a bit, a lot")
        if exact and way < 0 and step > 0.95:
            raise ForgeError(f"{w['wish']!r} leaves nothing of it", "up to 95% less")
        k = 1 + step if way > 0 else 1 - step if exact else 1 / (1 + step)  # 20% less is a fifth; a word less is a word more, taken back
        if s.target:
            if w["unit"] in ("kmh", "kph", "mph", "") and w["number"] and s.target in ("top", "both", "neither"):
                targets["top"] = w["number"] * (1.609344 if w["unit"] == "mph" else 1)
                said.append({"wish": w["wish"], "means": f"a top speed of {targets['top']:.0f} km/h"})
                continue
            elif w["unit"] in ("s", "sec", "secs", "seconds", "sekunden", "segundos") and w["number"]:
                targets["sprint_time"] = w["number"]
                said.append({"wish": w["wish"], "means": f"0 to 100 km/h in {w['number']:g} s"})
                continue
            else:
                k = 1 / k if s.target == "neither" else k
                top *= k if s.target != "sprint_time" else 1
                sprint *= k if s.target != "top" else 1
        for name in (*s.scale, *s.against):
            if (old := e.num(name)) is not None:
                _set(e, name, old * (k if name in s.scale else 1 / k))
        for name, by in s.shift.items():
            axis = name.partition(".")[0]
            if e.raw(axis) is not None:
                if w["unit"] == "cm" and w["number"] and name == "fSuspensionRaise":
                    by = w["number"] / 100 * (1 if by > 0 else -1)
                else:
                    by *= w["times"] if not (w["number"] and "%" in w["unit"]) else step / s.step
                _set(e, name, (e.num(name) or 0) + by * way)
        said.append({"wish": w["wish"], "means": s.more if way > 0 else s.less})
    if top != 1 and not targets["top"]:
        targets["top"] = min(max(now["top_speed"] * top, 20), 1100)
    if sprint != 1 and not targets["sprint_time"]:
        if not now["zero_to_100"]:
            raise ForgeError("this vehicle does not reach 100 km/h", "say its top speed first, for example: top speed 120")
        targets["sprint_time"] = now["zero_to_100"] / sprint
    return said, {k: round(v, 2) if v else None for k, v in targets.items()}


def _set(e, name: str, value: float) -> None:
    low, high = LIMITS.get(name, (0, float("inf")))
    old = e.num(name)
    value = max(min(value, max(high, old)), min(low, old))  # a car that is outside already is not pulled in
    e.change(name, round(value, 4 if value < 100 else 0))
