"""Natives by what somebody wants to do: `push a player` finds ApplyForceToEntity, although no word of the wish is in its name.

knowledge/native-wishes.txt holds wishes and the natives for them. A question is compared with every wish by the words both have;
rare words count more. A question that no wish covers well enough gets nothing, and `native` goes on with comparing names.
"""
import functools
import math
import re

from .util import KNOWLEDGE, read_text

ENOUGH = 0.62  # share of the words that must be the same, between the question and a wish
CLOSE = 0.88  # a second wish counts when it is nearly as good as the first one

FILLER = set(
    "a an the of to for in on at is are be do does did how can could i my me we you it its this that with and or if when what which some any there "
    "want need let make get set use using native natives function way so from by into onto as somebody somebody's someone someone's his her their "
    "fivem gta game lua script please check whether has have was will would should again back much".split()
)
# Different words for one thing. The first one stands for all of them.
SAME = {
    word: group.split()[0]
    for group in (
        "car vehicle vehicles cars truck automobile", "ped npc npcs peds pedestrian character", "player players person people guy",
        "weapon gun guns weapons pistol rifle", "push shove knock shoving pushing kick-back", "teleport tp warp", "show display render draw create spawn add",
        "delete remove despawn destroy", "stop cancel end", "near nearest closest nearby", "health hp life", "heal medic",
        "invisible invisibility vanish", "transparent see-through translucent", "picture image photo sprite", "texture txd", "sound audio noise",
        "colour color colours colors rgb", "tyre tire tyres tires wheel-rubber", "plate plates licence-plate", "bonnet hood", "boot trunk", "driver chauffeur",
        "key button press pressed keybind", "website web html url page", "television tv screen", "explosion explode bomb detonate", "fire burn burning flames",
        "camera cam cameras", "zoom fov", "prop object objects props", "rope cable", "place point spot somewhere position coords coordinates location",
        "drive drives driving", "walk walks walking", "follow follows following", "attack fight fights attacks", "look looks looking stare",
        "hand hands", "attach glue stick fasten", "handcuffs handcuff cuffs cuff cuffed handcuffed", "animation anim emote dance animations", "freeze frozen immobilise",
        "invincible invincibility godmode immortal", "fast faster speed quick quickly", "jump jumping", "swim swimming", "lock locked", "unlock unlocked", "engine motor",
        "fuel petrol gas gasoline", "repair fix mend", "damage damaged broken", "ammo ammunition bullets bullet", "minimap radar", "blip blips", "waypoint",
        "street road", "ground floor", "height z", "weather", "snow snowy", "time clock hour", "clothes clothing outfit", "hair hairstyle", "model skin", "revive resurrect",
        "dead died dies death", "shoot shooting shoots fire-gun", "text words", "marker", "smoke", "wall walls", "window windows", "door doors", "seat seats",
        "traffic", "police cops cop", "siren sirens", "helicopter heli chopper", "plane aircraft airplane", "boat ship", "trailer", "name names called",
        "notification notify message toast", "ragdoll collapse", "drunk", "voice talk talking speak", "permission admin allowed ace", "save store remember",
        "endless infinite unlimited", "less reduce lower decrease weaker", "forbid disable block prevent forbidden", "burst pop puncture slash", "choose rebind bind change-key", "live playing runtime",
        "hat helmet cap", "neon neons underglow", "flip flipped turn-over upside", "moving moves move", "identifier licence license identifiers", "sit sitting", "run running sprint sprinting", "area zone region",
    )
    for word in group.split()
}


def _stem(word: str) -> str:
    if word in SAME:
        return SAME[word]
    for end in ("ing", "es", "ed", "s"):
        if word.endswith(end) and len(word) - len(end) > 3:
            short = word[: -len(end)]
            return SAME.get(short, SAME.get(short + "e", short))
    return word


def words(text: str) -> list[str]:
    found = re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower().replace("see-through", "transparent"))
    return list(dict.fromkeys(_stem(w) for w in found if w not in FILLER))


@functools.lru_cache(maxsize=1)
def entries() -> list[tuple[list[list[str]], list[str]]]:
    """(the wishes of a line as words, the natives for them)."""
    out = []
    for line in read_text(KNOWLEDGE / "native-wishes.txt").splitlines():
        if line.strip() and not line.startswith("#"):
            wishes, names = line.split(" | ")
            out.append(([words(w) for w in wishes.split(";")], names.split()))
    return out


@functools.lru_cache(maxsize=1)
def _weight() -> dict[str, float]:
    count: dict[str, int] = {}
    for wishes, _ in entries():
        for word in {w for wish in wishes for w in wish}:
            count[word] = count.get(word, 0) + 1
    return {w: math.log(1 + len(entries()) / n) for w, n in count.items()}


def find(text: str) -> list[str]:
    """Names of natives for this wish, best first; nothing when no wish of the list fits."""
    asked = words(text)
    weight = _weight()
    strange = 0.6 * max(weight.values(), default=1.0)  # a word no wish has: it may be the point of the question, or only decoration

    def worth(some) -> float:
        return sum(weight.get(w, strange) for w in some)

    if not asked:
        return []
    scored = []
    for wishes, names in entries():
        line = {w for wish in wishes for w in wish}
        best = 0.0
        for wish in wishes:
            both = worth(w for w in asked if w in wish)
            best = max(best, 2 * both / (worth(asked) + worth(wish)))
        best += 0.08 * worth(w for w in asked if w in line) / worth(asked)  # other words of the same line speak for it too
        scored.append((best, names))
    scored.sort(key=lambda x: -x[0])
    top = scored[0][0]
    if top < ENOUGH:
        return []
    return list(dict.fromkeys(n for score, names in scored if score >= ENOUGH and score >= CLOSE * top for n in names))
