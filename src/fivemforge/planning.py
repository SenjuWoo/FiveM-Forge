"""Routing for `plan`: which intent of knowledge/intents/*.json a plain request means.

A request becomes known words (typos corrected, slang and synonyms folded into one word), each weighted by how few routes use
it. A route scores by its best phrase and by how much of the request all its phrases cover. Framework names are context, not
topic, and one that is named to be left out (`not qb or esx`) counts for nothing; a request about something broken prefers routes about
broken things, and one that asks for names, ids or natives prefers the routes marked `"lookup": true`. A request for several things is
taken apart (`jobs`): what comes first in the order of work leads, and `several` gives the others.
"""
from __future__ import annotations

import difflib
import math
import re
from collections import Counter
from functools import lru_cache

from . import guides
from .prepared import prepared
from .util import KNOWLEDGE

# One word per idea. Left: what routes and requests are reduced to; right: what people type.
IDEAS = {
    "vehicle": "car auto veh whip ride truck motorbike motorcycle bike vehicles cars supercar suv van fahrzeug fahrzeuge wagen bmw audi mercedes "
               "porsche ferrari lamborghini lambo toyota supra nissan skyline honda ford dodge mustang tesla",
    "clothing": "clothes eup drip outfit cloth uniform apparel wear jacket shirt pants hoodie shoes vest tshirt jeans dress sneakers trousers kleidung klamotten jacke",
    "interior": "mlo mlos ymlo",
    "weapon": "gun guns rifle pistol firearm weapons ak ak47 m4 shotgun smg sniper "
              "sword katana knife machete dagger bat taser glock deagle uzi revolver waffe waffen",
    "npc": "npcs ped peds pedestrian civilian bot",
    "script": "resource plugin addon scripts resources mod",
    "money": "cash bank dollars economy geld",
    "animation": "anim dance anims",
    "emote": "emotes dpemotes rpemotes emots",
    "texture": "ytd skin retexture",
    "livery": "liveries decal decals",
    "image": "png jpg jpeg picture",
    "salary": "pay wage wages paycheck paychecks payroll",
    "model": "ydr yft yddr mesh 3d",
    "sound": "audio noise sfx ogg wav mp3 awc",
    "music": "song songs",
    "error": "errors exception stacktrace traceback fehler",
    "crash": "crashes crashing crashed ctd",
    "slow": "lag laggy lagging fps resmon performance hitch hitches optimize optimise stutter freezes frametime ms",
    "cheater": "cheat cheats hacker hackers exploit exploits exploiter anticheat dupe duping abuse modder moders executor",
    "leak": "leaked backdoor malware virus infected obfuscated cipher",
    "ui": "nui interface menu html page react vue svelte frontend oberflaeche",
    "hud": "carhud speedo speedometer tacho",
    "health": "hp leben",
    "database": "sql mysql db oxmysql mariadb query queries",
    "server": "fxserver",
    "map": "ymap ymaps mapping karte",
    "prop": "object props objects furniture",
    "key": "keybind keybinds hotkey button keymapping",
    "job": "jobs occupation",
    "whitelist": "whitelisted allowlist allowlisted",
    "inventory": "inv",
    "garage": "garages impound",
    "shop": "store shops market dealer vendor",
    "robbery": "heist rob robbing burglary holdup raub bankraub ueberfall",
    "drug": "drugs weed coke meth cocaine",
    "permission": "ace permissions admin rights staff",
    "convert": "port migrate migration conversion translate switch porting converting",
    "publish": "release sell upload ship tebex cfx",
    "escrow": "fxap encrypt encrypted obfuscate",
    "handling": "drift grip topspeed acceleration drivetrain faster brakes suspension",
    "siren": "els sirens lights lightbar",
    "plate": "plates licenseplate numberplate",
    "tattoo": "tattoos",
    "hair": "hairs haircut hairstyle",
    "id": "ids identifier number",
    "coordinate": "coords coord coordinates position positions location locations",
    "blip": "blips",
    "marker": "markers",
    "collision": "collisions ybn col hitbox",
    "occlusion": "occluders occluder",
    "loading": "loadscreen loadingscreen",
    "phone": "phones smartphone",
    "bridge": "both multiframework",
    "radio": "radios walkie walkies talkie",
    "voice": "voip voices pma mumble mic microphone",
    "language": "locale locales translation translations",
    "test": "tests testing unittest spec verify",
    "check": "lint validate review scan audit inspect",
    "event": "events netevent",
    "native": "natives",
    "color": "colour colours colors",
    "hash": "hashes joaat",
    "typescript": "ts javascript js node",
    "csharp": "c# dotnet csproj",
    "drift": "",
    "weather": "",
    "town": "",
    "prison": "jail jailed",
    "ambulance": "ems medic medics doctor hospital krankenhaus",
    "police": "cop cops lspd pd leo officer officers patrol polizei",
    "mechanic": "",
    "gang": "gangs mafia ballas crew biker bikers",
    "item": "items",
    "stash": "locker storage stashes",
    "minimap": "radar gta5map",
    "scoreboard": "",
    "notification": "notify notifications toast",
    "target": "targeting eye qtarget",
    "door": "doors doorlock doorlocks tuer tueren",
    "log": "logs logging webhook discord",
    "backup": "backups sicherung",
    "edition": "enhanced gen9",
    "stream": "streamed streaming",
    "invisible": "untextured",
    "oversized": "huge oversize heavy",
    "death": "dead died dies respawn revive",
    "spawn": "spawns spawning spawned",
    "delete": "deletes deleted deleting remove despawn",
    "seat": "sit sitting chairs",
    "wanted": "stars",
    "food": "burger cola bread drink drinks sandwich snack hunger thirst hungry thirsty durst",
    "carry": "",
    "hat": "cap caps hats beanie",
    "taxi": "",
    "delivery": "courier trucker trucking mailman",
    "fishing": "fish fishes rod rods bait baits angling angler fisherman",
    "hunting": "hunt hunter meat deer",
    "elevator": "lift lifts elevators",
    "scratch": "",
    "ownframework": "",
    "local": "lokal lokale lokalen lokaler",
    "linux": "debian ubuntu",
    "licence": "license licenses licences lizenz lizenzkey",
}
SAME = {w: idea for idea, words in IDEAS.items() for w in [idea, *words.split()]}
FRAMEWORKS = {
    "esx": "esx",
    "esxlegacy": "esx",
    "extended": "esx",
    "qb": "qbcore",
    "qbcore": "qbcore",
    "qbus": "qbcore",
    "qbx": "qbox",
    "qbox": "qbox",
    "ox_core": "ox",
    "oxcore": "ox",
    "nd": "nd",
    "ndcore": "nd",
    "standalone": "standalone",
}
FW = "(?:%s)" % "|".join(map(re.escape, sorted(FRAMEWORKS, key=len, reverse=True)))
EDITIONS = {"enhanced": "enhanced", "legacy": "legacy"}
FILLER = guides.STOP | set("""
    can could would should you your we our us they them he she his her its there here how what which who where when why does do did doing done
    has have had having get gets got getting use using used like just also so if then than but not no yes any some all every each other more
    most very really too only same own way thing things stuff something someone somebody anyone players player people fivem five gta gta5 gtav v
    game server's im i'm dont don't doesnt doesn't wont won't cant can't isnt isn't isn wasn tell show give let help pls plz please thanks best
    good nice cool custom simple small big whole one two up out off over by at as when while after before because about without work works
    working go goes put see look looks find fine still set empty blank via per fix fixes fixing fixed anymore their last since today yesterday
    ive id's thats that's these those want wants wanna gonna trying try male female
""".split())
# Words of a chat, of German, and plain words that say nothing about the subject.
FILLER |= set("""
    yo hey bro dude lol lmao af btw idk tbh ngl pls plox thx ur u ppl peeps n bc cuz coz smth sth whatever kinda sorta ok okay hello hi guys buddy
    whats wheres hows whos theres shouldnt didnt hasnt havent wouldnt couldnt youre theyre im ima lemme gimme gotta myself couple bunch few lot lots
    proper usual main added able later rest sometimes everything nobody each serious worst outside need needs will plus done
    ich du wir ihr mir mich dir uns mein meine meinen meinem meiner dein unser unsere unseren ein eine einen einem einer der das den dem und oder mit
    ohne fuer auf im am bei von vom zu zum zur aus ist sind haben habe hab kann koennen wollen soll sollen sollte brauche brauch braucht bitte
    nicht kein keine aber auch noch nur wie wo wenn dann dass weil sehr mal alle alles jeder jede etwas gibt geht gehen spieler neue neuen neues mach mache machen bau baue erstell erstelle
    kannst schon themself themselves yesterdays haette gern moechte
""".split())
GERMAN = {"ich", "und", "mit", "mein", "meine", "meinen", "meinem", "fuer", "nicht", "ein", "eine", "einen", "der", "das", "mir", "wie", "kann"}
UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "’": "'"})
UNWANTED = re.compile(r"\b(?:not|no|without|instead of|rather than|kein|ohne)\s+(?:(?:for|on|with|use|using|an?|the|any)\s+)*"
                      rf"({FW}\b(?:\s*(?:,|/|\bor\b|\band\b|\bnor\b)\s*{FW}\b)*)"
                      # what it shall not be like is no subject either: `a hud that does not look like every other qbcore server`
                      r"|\b(?:not|nicht|n'?t)\s+(?:\w+\s+){0,2}(?:like|wie|usual)\b[^,.;:]*", re.I)
FIX = set("""
    fix fixes fixing broken break breaks bug bugs bugged error crash fail fails failed failing missing invisible stuck wrong nil issue issues
    problem problems repair solve debug troubleshoot disappear disappears disappeared flicker flickering falling fall falls undefined nothing
    never stopped slow leak unknown couldnt denied black pink purple white floating hole holes gone dark flickers clips kaputt fehler haengt
""".split())
NOT = re.compile(
    r"\b(?:not|n't|no longer|doesn'?t|don'?t|won'?t|can'?t|cannot|isn'?t|aren'?t|stopped|never)\b.{0,24}\b(?:see|find|do|get|hear|use|"
    r"(?:work|load|show|open|start|spawn|appear|save|play|connect|join|render|fire|respond|stream|move|enter)\w*)\b"
    r"|\b(?:startet|geht|funktioniert|laeuft|laedt|oeffnet)\w* nicht\b", re.I)
MAKE = set("make create build add write generate new put set setup design model want replace change convert open show play".split())
ASK = set("""
    id ids name names list code codes hash hashes numbers spawncode value values coordinate coordinates coords parameters params arguments
    signature native natives meaning means mean index flag flags
""".split())


def fold(w: str) -> str:
    """The one word that stands for this one."""
    if w in SAME:
        return SAME[w]
    for cut, end in (("s", ""), ("ing", ""), ("ing", "e"), ("ed", ""), ("ed", "e"), ("es", ""), ("er", "")):
        if len(w) > len(cut) + 2 and w.endswith(cut) and w[: -len(cut)] + end in SAME:
            return SAME[w[: -len(cut)] + end]
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")) else w


# Where a thing goes says nothing about what it is: `a ban list for my server`.
PLACE = re.compile(r"\b((?:on|for|in|to|into|onto|auf|fuer) (?:my|our|the|a|an|mein\w*|den|einen) (?:\w+ ){0,2})server\b"
                   r"(?! (?:side|console|log|logs|list|name|cfg|build|script|settings)\b)")
OWN_CORE = re.compile(r"\b(?:own|homemade|selfmade|custom|private|eigene\w*) (?:\w+ )?(?:framework|framwork|core)\b|\b(?:homemade|selfmade) (?:system|base)\b")


def split(text: str) -> list[str]:
    text = re.sub(r"\b\d+ ?(?:km/?h|kph|mph)\b|\btop speed\b", "topspeed", re.sub(r"\blos santos\b(?! customs)", " ", text.lower().translate(UMLAUTS)))
    text = PLACE.sub(r"\1", re.sub(r"\b(test|dev|local|live|game)server\b", r"\1 server", re.sub(r"\b(home|self) (made)\b", r"\1\2", text)))
    text = re.sub(r"\bfrom (?:nothing|zero|the ground up)\b", "from scratch", re.sub(r"\b0\.0\d*\s?ms\b", " ", re.sub(r"\b\d+\.[1-9]\d*\s?ms\b", " ms ", text), flags=re.I), flags=re.I)
    text = re.sub(r"\b(?:(?:too|so|very) (?:big|large|heavy)|(?:over|above|more than) \d+ ?(?:mb|mib))\b", "oversized", text.replace("24/7", "supermarket"))
    text = re.sub(r"\b(?:see|sees|seeing) (?:each|one an) ?other\b", "bucket", text)
    text = re.sub(r"\bmap (?:it|everything)\b|\bmap of (?:what'?s|what is|how|everything)\b", "survey", text.replace("player object", "playerdata"))
    words = re.findall(r"c#|ox_\w+|[a-z0-9]+(?:'[a-z]+)?", re.sub(r"\b(back|set) (up)\b", r"\1\2", OWN_CORE.sub("ownframework", text)))
    words = [w for w in words if not (w.isdigit() and len(w) < 3)]
    return [w for w in words if w not in ("die", "hat", "war")] if len(GERMAN & set(words)) > 1 else words


VERBS = {
    v: kind
    for kind, vs in {
        "make": "add make create new build put install setup write generate",
        "read": "get read find show list see trace inspect search lookup locate",
        "give": "give take remove",
        "change": "change replace edit tune convert restyle redesign tidy polish improve refactor rename clean",
    }.items()
    for v in vs.split()
}


def verb(text: str) -> str | None:
    """What kind of act a phrase names first; it settles a tie such as `add a job` and `get the job`."""
    return next((VERBS[w] for w in split(text) if w in VERBS), None)


SURE = 0.50     # a route below this is a guess; 0.62 when words of the request are unknown
FIXES = 0.3    # what a request to repair adds to a route that is all about repairs
# Which job a request is about says little about the kind of work it asks for.
OCCUPATIONS = {"police", "ambulance", "mechanic", "taxi", "farmer"}
# What follows only describes the thing in front: `a robbery with a minigame`.
DETAIL = re.compile(r"\b(?:with|that|which|where|mit)\b", re.I)
NATIVE = re.compile(r"\b(?:[A-Z][a-z0-9]+[A-Z][A-Za-z0-9_]*|N_0x\w+)\b")
HASH = re.compile(r"(?<![\w.])(?:-?\d{8,10}|0x[0-9a-f]{8})(?![\w.])", re.I)
QUESTION = re.compile(
    r"^\s*(?:what|which|where|who|trace)\b|\bwho\s+(?:calls|fires|triggers|emits|handles|listens|uses|owns)\b",
    re.I,
)
READ_ONLY_ROUTES = frozenset({
    "survey", "change-impact", "framework-call", "find-native", "find-data",
    "find-hash", "read-error", "ped-who", "server-catalog", "map-refs-atlas",
    "game-names", "ui-look", "ways-in", "audit-download",
})


def tokens(text: str) -> list[str]:
    """Folded words of a phrase without filler and framework names."""
    return [fold(w) for w in split(text) if w not in FILLER and w not in FRAMEWORKS] + several_frameworks(text)


MOVE = re.compile(rf"\b{FW}(?: \S+){{0,5}}? (?:to|into|but|now|nach|auf|zu)(?: \S+){{0,5}}? {FW}\b")


def several_frameworks(text: str) -> list[str]:
    """`esx to qbox` is a conversion, `esx and qbox` a script for both, `esx or qbox` a choice."""
    words = split(re.sub(r"\s2\s|->", " to ", text))
    found = {FRAMEWORKS[w] for w in words if w in FRAMEWORKS}
    if (found or "framework" in words) and (re.search(r"\b(?:vs|versus|better|difference|should (?:i|we))\b", text, re.I)
                                            or "or" in words and not any(w not in FRAMEWORKS and w not in FILLER for w in words)
                                            or re.match(rf"\W*{FW}\W+or\W+{FW}\b", text, re.I)):
        return ["choose"]
    return [] if len(found) < 2 else ["convert"] if MOVE.search(" ".join(words)) else ["bridge"]


LACKS = re.compile(r"\bno (?:textures?|sounds?|collisions?|wheels|lights?|icon|name)\b", re.I)


def is_fix(text: str) -> bool:
    return bool(NOT.search(text) or LACKS.search(text)) or any(w in FIX or fold(w) in FIX for w in split(text))


@lru_cache(maxsize=1)
def routes() -> tuple[list[dict], dict[str, float]]:
    """(routes with their phrases as word sets, weight per word)."""
    return _prepared("routes", _routes)


def _prepared(name: str, make):
    """A table made of the words of all routes and guides."""
    return prepared(name, [KNOWLEDGE / "intents", KNOWLEDGE / "guides", guides.__file__, __file__], make)


def _routes() -> tuple[list[dict], dict[str, float]]:
    rows = []
    for it in guides.intents():
        phrases = [(p, v, said) for p, v, said in ((frozenset(tokens(p)), verb(p), frozenset(split(p))) for p in (it["title"], *it["match"])) if p]
        fix = sum(is_fix(p) for p in it["match"]) / max(1, len(it["match"]))
        vcount = Counter(v for _, v, _ in phrases if v)
        total_v = sum(vcount.values())
        dom_verb = vcount.most_common(1)[0][0] if total_v and vcount.most_common(1)[0][1] >= 0.4 * total_v else None
        rows.append({"it": it, "phrases": phrases, "words": frozenset().union(*(p for p, _, _ in phrases)), "fix": fix, "verb": dom_verb})
    seen = Counter(w for r in rows for w in r["words"])
    return rows, {w: min(2.0 if w in OCCUPATIONS else 9.0, 1 + math.log((len(rows) + 1) / n)) for w, n in seen.items()}


@lru_cache(maxsize=1)
def _spelled() -> set[str]:
    """Words the guides use: spelled right, even when no route knows them."""
    return _prepared("spelled", lambda: {w for g in guides.guides().values() for w in re.findall(r"[a-z]{4,}", g["body"].lower())})


@lru_cache(maxsize=1)
def _vocabulary() -> dict[str, str]:
    """Every spelling that may be meant by a typo -> its folded word."""
    return _prepared("vocabulary", _spellings)


def _spellings() -> dict[str, str]:
    out = {w: SAME[w] for w in SAME if len(w) > 3}
    out.update({w: fold(w) for it in guides.intents() for p in (it["title"], *it["match"]) for w in split(p) if len(w) > 3 and w not in FILLER})
    return out


def _is_native(name: str) -> bool:
    from . import natives
    return name in natives.index()["by_lua"]


def understand(text: str) -> dict:
    """{words, unknown, framework, edition, fix, ask, corrected} of a request."""
    _, weight = routes()
    words, unknown, corrected, fw, edition = [], [], {}, [], None
    text = UNWANTED.sub(" ", text)
    named = [m for m in NATIVE.findall(text) if m.lower() not in weight and _is_native(m)]
    text = NATIVE.sub(lambda m: "native" if m[0] in named else m[0], text)
    for w in split(HASH.sub(" hash ", text)):
        if w in FRAMEWORKS:
            fw.append(FRAMEWORKS[w])
            continue
        if w in EDITIONS:
            edition = EDITIONS[w]
        f = fold(w)
        if w in FILLER or f not in weight and w.isdigit():
            continue
        if f not in weight and len(w) > 3 and w not in _spelled():
            near = [x for x in _vocabulary() if x[0] == w[0] and sorted(x) == sorted(w)] or difflib.get_close_matches(
                w, [x for x in _vocabulary() if x[0] == w[0] or x[1:2] == w[:1]], 1, 0.83)
            if near and _vocabulary()[near[0]] in weight:
                corrected[w] = near[0]
                f = _vocabulary()[near[0]]
        (words if f in weight else unknown).append(f)
    words += [w for w in several_frameworks(text) if w in weight]
    return {"words": list(dict.fromkeys(words)), "unknown": list(dict.fromkeys(unknown)), "framework": list(dict.fromkeys(fw)), "edition": edition,
            "fix": is_fix(text), "ask": bool(ASK & set(split(text)) or HASH.search(text) or QUESTION.match(text)), "corrected": corrected}


def _rank(text: str) -> tuple[list[tuple[float, dict]], dict]:
    text = UNWANTED.sub(" ", text)
    rows, weight = routes()
    u = understand(text)
    want = set(u["words"])
    main = set(understand(DETAIL.split(text)[0])["words"])
    weight = {w: n * 0.6 if main and w in want - main else n for w, n in weight.items()}
    total = sum(weight[w] for w in want)
    if not total:
        return [], u
    noise = 1.6 * min(4, len(u["unknown"]))
    out, act, words = [], verb(text), set(split(text))
    for r in rows:
        best = 0.0
        for p, does, said in r["phrases"]:
            hit = sum(weight[w] for w in want & p)
            if hit:
                size = sum(weight[w] for w in p)
                best = max(best, 2 * hit / (size + total) * 0.55 + hit / total * 0.45 + (0.06 if act and act == does else 0)
                           + 0.06 * len(words & said) / len(words | said))  # the words as they were written settle a tie
        if any(words == said for _, _, said in r["phrases"]):
            best = 1.5     # a phrase of the route, word for word
        if best:
            covered = sum(weight[w] for w in want & r["words"]) / total
            score = (0.6 * best + 0.4 * covered) * total / (total + noise)
            score += FIXES * r["fix"] - 0.1 if u["fix"] else -0.12 * r["fix"]
            if r["it"].get("lookup"):
                score += 0.12 if u["ask"] else -0.12
            if act in ("read", "change") and r["verb"] == "make":
                score -= 0.08
            if u["ask"] and u["framework"] and r["it"]["id"] == "framework-call":
                score += 0.10
            out.append((score, r["it"]))
    out.sort(key=lambda x: (-x[0], x[1]["id"]))
    return out, u


SPLIT = re.compile(r"\s*(?:[,;:+&()\n]|(?<!\bincl)(?<!\betc)(?<!\bvs)[.!?](?=\s|$)|(?:^|(?<=[.:;\n]\s))(?:\d{1,2}\b[.)]?|[-*])\s"
                   r"|\b(?:and(?! (?:fe)?males?\b| (?:wo)?men\b)|then|also|plus|as well as|und|dann|ausserdem)\b)\s*", re.I)
# Words that ask for something without saying what.
EMPTY = set("""
    add make create new build put install setup get give take show see find load start stop run use open write move ship keep want replace
    change version system script file real old different stand place city
""".split())
# A condition on the thing that is asked for, what somebody has or did already, and what shall not be there: none is a job.
CONDITION = re.compile(r"\bhere(?:'?s| is| are)\b|\b(?:should(?:n'?t| not)|must(?:n'?t| not)|(?:darf|soll|sollte) nicht)\b", re.I)
GIVEN = re.compile(r"\W*(?:(?:i|we|ich|wir|somebody|someone) (?:already |only |just )?(?:have|got|don'?t have|habe?|haben|put|made|bought|(?!need)\w{3,}ed)"
                   r"|(?:they|it|he|she|es|sie) (?:are|is|was|were|ist|sind))\b", re.I)
WITHOUT = re.compile(r"\W*(?:no|not|without|kein\w*|ohne)\b", re.I)
ITS_OWN = re.compile(r"\b(?:an?|the|my|our|one|ein\w*|mein\w*)\s", re.I)
PRONOUN = re.compile(r"\b(?:it|them|es)\b", re.I)
A_SCRIPT = re.compile(r"\b(?:an?|ein\w*|need|want|make|create|build|write|code) .*\b(?:script|skript|scrip|system|minigame|where (?:u|you|players|people|ppl))\b", re.I)


def parts(text: str) -> list[str]:
    """The pieces of a request that asks for several things: `a car dealer and a loading screen`."""
    out = [re.sub(r"\s+(?:that|thats|which|but|is)$", "", p) for p in SPLIT.split(UNWANTED.sub(" ", text)) if p and tokens(p)]
    return out if len(out) > 1 else []


# What comes before the rest of the work, and what after it.
STAGE = {"survey": 0, "make-server": 1, "own-framework": 1, "choose-framework": 1, "server-database": 3, "custom-framework": 3,
         "vehicle-new": 4, "vehicle-model": 4, "mlo-build": 4, "secure-script": 6, "protect-server": 6, "server-update": 7, "server-config": 7,
         "server-production": 7, "finish-script": 8, "hand-over": 8, "escrow": 8, "publish-server": 9}
# Routes whose steps hold the work of others already.
HOLDS = {"own-framework": {"make-server", "script-for-own-core", "custom-framework", "choose-framework"},
         "clothing-model": {"clothing-pack", "clothing-merge", "clothing-texture"}}


def stage(route: str, others) -> int:
    """A backup comes before the work on a server that exists, and after a new one is made."""
    if route == "server-backup":
        return 8 if {"make-server", "own-framework", "server-production"} & set(others) else 2
    return STAGE.get(route, 5)


@lru_cache(maxsize=64)
def _subject(word: str, server: bool) -> frozenset[str]:
    """The routes one word stands for: it is their name, or four in ten of their phrases are about it: `mugshot`, `radio`; `room` stands
    for none. For a whole server also the word that only one route knows: `dangerous`."""
    know = [r for r in routes()[0] if word in r["words"]]
    return frozenset(r["it"]["id"] for r in know if server and len(know) == 1 or word == r["it"]["id"].removesuffix("s")
                     or sum(word in p for p, _, _ in r["phrases"]) >= 0.4 * len(r["phrases"]))


HEAD = re.compile(r"\s(?:with|that|which|where|mit|for|on|from|fuer)\s", re.I)


def _one(part: str, area: str, server: bool) -> tuple[list[tuple[float, dict]], set[str]]:
    """(routes that surely fit one piece, its subject)."""
    ranked, u = _rank(part)
    topic = {w for w in u["words"] if w not in EMPTY}
    if len(topic) == 1 and not u["fix"] and (len(u["words"]) == 1 or ranked[0][0] < 0.97):
        ranked = [x for x in ranked if x[1]["id"] in _subject(*topic, server)] if not u["unknown"] else []
        ranked.sort(key=lambda x: x[1]["id"].split("-")[0] != area)
    elif len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 0.03 and len(u["words"]) < 2:
        ranked = []
    return ranked if ranked and ranked[0][0] > 0.55 else [], topic


@lru_cache(maxsize=16)
def jobs(text: str) -> tuple[list[tuple[str, dict, float]], list[str]]:
    """([(part, route, score)], [parts without a route]): the pieces that are a job of their own, one per route, as they were written."""
    text = UNWANTED.sub(" ", text)
    out, lost, whole, before = [], [], _rank(text)[0][:1], ""
    server = bool(whole) and STAGE.get(whole[0][1]["id"], 5) < 3
    pieces = parts(text)
    for p in pieces or [text]:
        inside, before = "where" in split(before), p     # `a gym where you train and get faster`: one thing
        if server and len(split(p)) < 4:
            p = PRONOUN.sub("the server", p)     # `take over a server: map it, update it`
        if CONDITION.search(p) or WITHOUT.match(p) or GIVEN.match(p) and (out or len(pieces) == 2 and is_fix(text)):
            continue
        area = (out[-1][1] if out else whole[0][1] if whole else {"id": ""})["id"].split("-")[0]
        ranked, topic = _one(p, area, server)
        if not ranked and (head := HEAD.split(p)[0]) != p:
            ranked, topic = _one(head, area, server)
        if not topic or topic <= OCCUPATIONS:
            continue
        # A bare word in a list describes the thing in front of it, unless a whole server is described: `a police car (siren, livery)`.
        bare = DETAIL.match(p) or not ITS_OWN.search(p) and (inside or PRONOUN.search(p) or not verb(p))
        if not ranked:
            if pieces and (verb(p) or re.match(r"(?:an?|the|my|our)\s", p, re.I)):
                lost.append(p)
            continue
        score, it = ranked[0]
        if bare and pieces and STAGE.get(it["id"], 5) < 3 and not (OWN_CORE.search(p) and not re.search(r"\b(?:its|their|this|that)\b", p)):
            continue
        server = server or STAGE.get(it["id"], 5) < 3
        if bare and not server and not (len(topic) > 1 and score > 0.9) and area != it["id"].split("-")[0]:
            continue
        if it["id"] not in [x["id"] for _, x, _ in out]:
            out.append((p, it, score))
        kind = it["id"].split("-")[0]
        for more in _one(DETAIL.split(p, 1)[-1], kind, server)[0][:1]:     # `a car with 3 liveries`
            if more[1]["id"].split("-")[0] == kind and more[1]["id"] not in [x["id"] for _, x, _ in out]:
                out.append((DETAIL.split(p, 1)[-1].strip(), more[1], more[0]))
    held = set().union(*(HOLDS.get(it["id"], ()) for _, it, _ in out))
    out = [x for x in out if x[1]["id"] not in held]
    if several_frameworks(text) == ["bridge"] and len(pieces) > 2 and not any("framework" in it["id"] for _, it, _ in out):
        named = [p for p in pieces if any(w in FRAMEWORKS for w in split(p))]
        out.append((named[-1] if named else text, next(r["it"] for r in routes()[0] if r["it"]["id"] == "multi-framework"), 1.0))
        lost = [p for p in lost if p not in named[-1:]]
    return out, lost


def rank(text: str) -> tuple[list[tuple[float, dict]], dict]:
    """Routes by score (0 to about 1), best first, and what was understood. Of several jobs in one request the one to begin with leads."""
    out, u = _rank(text)
    found = jobs(text)[0] if out else []
    if found:
        ids = [it["id"] for _, it, _ in found]
        _, it, score = min(found, key=lambda x: min(5, stage(x[1]["id"], ids)) if x[1]["id"] != "server-backup" else 5)
        if len(ids) > 1 and out[0][1]["id"] in ids or score > (max(0.8, out[0][0] + 0.05) if len(parts(text)) < 3 else max(0.55, out[0][0])):
            out = [(max(score, out[0][0]), it)] + [x for x in out if x[1] is not it]
    if out and out[0][0] < 0.5 and not u["fix"] and not u["ask"]:
        main = _rank(DETAIL.split(text)[0])[0][:1]     # the thing itself, without what describes it
        if main and main[0][0] > 0.8:
            out = main + [x for x in out if x[1] is not main[0][1]]
        elif A_SCRIPT.search(text):
            new = next(r["it"] for r in routes()[0] if r["it"]["id"] == "new-script")    # an idea no route knows is still a script to write
            out = [(max(SURE, out[0][0]), new)] + [x for x in out if x[1] is not new]
    if (
        len(out) >= 2
        and len(u["words"]) <= 5
        and verb(text) != "make"
        and out[0][0] < 0.85
        and out[0][1]["id"] not in READ_ONLY_ROUTES
    ):
        for i, (s, it) in enumerate(out[1:4], 1):
            if it["id"] in READ_ONLY_ROUTES and out[0][0] - s <= 0.025:
                out.insert(0, out.pop(i))
                break
    return out, u


def several(text: str, first: dict) -> list[tuple[str, dict]]:
    """[(part, route)] for the jobs in a mixed request that go another way than the first route, in the order of work."""
    known = next((r["words"] for r in routes()[0] if r["it"] is first), frozenset())
    out = [(p, it) for p, it, _ in jobs(text)[0] if it is not first and it["id"] not in HOLDS.get(first["id"], ())
           and not (len(t := set(_rank(p)[1]["words"]) - EMPTY) == 1 and t <= known and STAGE.get(first["id"], 5) > 0)]
    return sorted(out, key=lambda x: stage(x[1]["id"], [first["id"]]))


def lookups(text: str) -> list[str]:
    """Lookup commands a request answers by itself: a native it names, a table it asks about."""
    from . import data, natives
    out = []
    for w in dict.fromkeys(re.findall(r"\b(?:[A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9_]*)|N_0x\w+|0x[0-9A-Fa-f]{6,}|[A-Z]+(?:_[A-Z0-9]+)+)\b", text)):
        rows, _ = natives.find(w)
        if rows:
            out.append(f"fivemforge native {rows[0]['l']}")
        elif w.startswith("0x") and len(w) <= 10:
            out.append(f"fivemforge data hash {w}")
    out += [f"fivemforge data hash {h}" for h in HASH.findall(text) if not any(h in o for o in out)]
    for part in parts(text) or [text]:
        fixed = understand(part)["corrected"]
        words = [fixed.get(w, w) for w in split(part)]
        spare = FILLER | ASK | MAKE | FRAMEWORKS.keys() | {"spawn", "server", "map", "model", "models", "called"}
        for n, i in [(n, i) for n in (2, 1) for i in range(len(words) - n + 1)]:
            pair = words[i:i + n]
            tab = (
                data.known("-".join(pair))
                if not all(w in FILLER or w in ASK and n == 1 for w in pair) and (len(words) < 4 or ASK & set(words))
                else None
            )
            if tab:
                kind = [fold(pair[0])] if tab == "places" and n == 1 else []
                out.append(" ".join(["fivemforge data", tab, *kind, *[w for j, w in enumerate(words) if not i <= j < i + n and w not in spare][:3]]))
                break
    return list(dict.fromkeys(out))[:3]
