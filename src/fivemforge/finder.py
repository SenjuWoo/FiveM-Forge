"""Things of the game by what somebody calls them: "a big red neon sign", "sound of a cash register", "mann der an der wand lehnt".

    finder.find("cash register")        # {"kind": "props", "hits": [{"name": "prop_till_01", "size": "0.4 x 0.6 x 0.4 m"}, ...], ...}

The game's lists hold names, not meanings. `knowledge/words.json` has the bridge: `same` leads from what people say to the words the names
use, `kinds` says which list a word means, `picks` are answers chosen by hand. Everything else is names: rare words weigh more, colours and
sizes less, one hit for a family of variants. Nobody looked at a prop because its name fits, so an answer says that too.
"""
from __future__ import annotations

import difflib
import math
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache

from . import data
from .maps import models
from .util import KNOWLEDGE, ForgeError, joaat, load_json

# kind: ((table, columns that name a row, columns that describe it), ...)
SOURCES = {
    "props": (("props", ("name",), ()),),
    "people": (("peds", ("name", "label"), ("group",)),),
    "vehicles": (("vehicles", ("label", "make", "name"), ("class",)),),
    "weapons": (("weapons", ("label", "name"), ("group",)),),
    "animations": (("scenarios", ("name",), ("use",)), ("anims", ("dict",), ())),
    "sounds": (("sounds", ("name", "set"), ()),),
    "effects": (("particles", ("effect", "dict"), ()),),
    "screens": (("screen-effects", ("name",), ("use",)), ("timecycles", ("name",), ("use",))),
    "icons": (("blips", ("name",), ()),),
    "markers": (("markers", ("name",), ()),),
    "colours": (("vehicle-colours", ("name",), ()),),
    "bones": (("bones", ("name",), ()),),
    "controls": (("controls", ("key", "name"), ()),),
    "weathers": (("weather-types", ("name",), ("looks", "wet")),),
    "interiors": (("interiors", ("place",), ("ipls",)),),
    "zones": (("zones", ("name", "code"), ()),),
    "flags": (("ped-config-flags", ("name",), ("effect",)), ("combat-attributes", ("name",), ("effect",)), ("vehicle-flags", ("name",), ())),
    "walks": (("walk-styles", ("name",), ()),),
    "moods": (("ped-moods", ("name",), ("looks",)),),
    "shakes": (("camera-shakes", ("name",), ("use",)),),
    "scenes": (("cutscenes", ("name",), ()),),
    "radio": (("radio-stations", ("label", "name"), ()),),
    "tattoos": (("tattoos", ("name",), ("zone", "type")),),
    "speech": (("speeches", ("voice",), ()),),
}
TABLE = {kind: tables[0][0] for kind, tables in SOURCES.items()}
# Without a word for the kind, a hit there counts this much: most people look for a thing to put somewhere.
PRIOR = {"props": 1.0, "vehicles": 0.95, "weapons": 0.95, "people": 0.9, "animations": 0.6, "sounds": 0.8, "interiors": 0.85, "icons": 0.7, "effects": 0.75, "zones": 0.82, "moods": 0.8,
         "walks": 0.8, "weathers": 0.8, "colours": 0.7, "screens": 0.7}
PLACES = {"zones", "interiors", "weathers"}
SOMEBODY = set("someone somebody person people man woman guy girl lady men women boy jemand person mann frau mensch leute alguien persona hombre mujer chico chica".split())
FEMALE, OLD, YOUNG = set("woman women girl lady female frau madchen mujer chica".split()), set("old elderly alt alte alter viejo vieja anciano".split()), set("young teenager jung junge junger joven".split())
FAST, SLOW = set("fast quick speed schnell schnelle schnelles rapido rapida".split()), set("slow langsam lento".split())
ALWAYS = {"moods": {"face", "gesicht", "cara"}}      # words that fit every row of a kind
BIG, SMALL = {"big", "large", "huge", "giant", "gross", "grosse", "grosser", "grosses", "riesig", "grande", "enorme"}, {"small", "little", "tiny", "mini", "klein", "kleine", "kleiner", "pequeno", "pequena"}
FEEL = BIG | SMALL | set("red blue green yellow black white pink purple orange brown grey gray gold silver dark light old new modern cheap expensive broken dirty clean tall short "
                         "long round rot blau grun gelb schwarz weiss alt neu kaputt rojo azul verde amarillo negro blanco viejo nuevo roto glowing nice cool".split())
FILLER = set(
    "a an the of for with from some someone somebody something one that is are was be to in on at my your his her their it its this these those and or i we you need want looking look like where what "
    "which who whose name names called id number code find get give me show there any can could does do how use put place placed in-game game gta fivem model models list please thing stuff has have when while they she he being out around so not no stop player players doing using "
    "ein eine einen einem einer der die das den dem des mit fur von zum zur im am auf an und oder ich brauche suche will welche welcher welches wo wie heisst gibt es fur wer jemand etwas nummer steht "
    "fast quick slow schnell langsam rapido lento un una unos unas el la los las de del con para por en y o que quiero busco necesito donde como cual se llama alguien algo numero sound noise animation prop effect person man woman".split())
_BAD = re.compile(r"(_lod\d*|_slod\d*|_l\d|_dam\d*|_shadow|_reflproxy|_col|_milo_?|_fr\d*)$|proxy|^cs\d?_|^(ap|bh|cs|ch|dt|fwy|hw|id|kt|lr|po|sc|sm|sp|ss|vb)\d")
_TAIL = re.compile(r"(?:[_ ][a-z]|[_ ]?\d+[a-z]?)$")        # one piece of what tells variants apart: _01a, 02, _s


def plain(text: str) -> str:
    """Small letters without accents, everything else a space: 'Café-Tür' -> 'cafe tur'."""
    text = unicodedata.normalize("NFKD", text.replace("ß", "ss")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _tokens(name: str) -> list[str]:
    """The words in a name: `Prop_NeonSign_02a` -> prop neon sign 02a."""
    return [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+\w*", name.replace("_", " "))]


def _stem(word: str) -> str:
    return next((word[: -len(end)] for end in ("ing", "nde", "en", "er", "es", "ed", "te", "st", "s", "t", "e", "n", "a", "o", "r") if word.endswith(end) and len(word) - len(end) > 3), word)


@lru_cache(None)
def _words() -> dict:
    w = load_json(KNOWLEDGE / "words.json")
    same = {plain(s): use.split() for say, use in w["same"].items() for s in say.split(",")}
    kinds = {plain(s): kind for kind, say in w["kinds"].items() for s in say.split(",")}
    return {"same": same, "kinds": kinds,
            "nouns": {plain(s): kind for kind, say in w["nouns"].items() for s in say.split(",")}, "stems": {_stem(p): p for p in reversed(same) if " " not in p}, "picks": [(k, [plain(s) for s in say.split(",")], name, sees) for k, say, name, sees in w["picks"]]}


@dataclass
class _Index:
    """Names of one kind, found by their words."""
    rows: list = field(default_factory=list)         # (table, name, words that only describe it)
    has: dict = field(default_factory=lambda: defaultdict(set))
    ends: dict = field(default_factory=dict)

    def rare(self, token: str) -> float:
        return math.log(1 + len(self.rows) / (1 + len(self.has.get(token, ()))))


_away: dict[str, ForgeError] = {}        # lists that are not on this PC and cannot be fetched now: the others answer without them


def _table(name: str):
    try:
        return data.table(name)
    except ForgeError as e:
        _away[name] = e
        return None


@lru_cache(None)
def _index(kind: str) -> _Index:
    ix = _Index()
    for table, names, more in SOURCES[kind]:
        t = _table(table)
        if not t:
            continue
        at, also = [t.columns.index(c) for c in names if c in t.columns], [t.columns.index(c) for c in more if c in t.columns]
        for row in t.rows:
            said = [str(row[i]) for i in at if row[i] not in (None, "")]
            if not said or kind == "props" and _BAD.search(said[0]):
                continue
            n = len(ix.rows)
            ix.rows.append((table, row, said))
            for word in ALWAYS.get(kind, set()) | {w for s in said for w in _tokens(s)} | {w for i in also for w in plain(str(row[i] or "")).split()}:
                ix.has[word].add(n)
    return ix


def _matches(ix: _Index, token: str) -> dict[int, float]:
    """Rows with the word: whole 1.0, as the beginning of a longer one 0.75, at its end 0.55."""
    out = {n: 1.0 for n in ix.has.get(token, ())}
    if len(token) > 3 and not token.isdigit():
        for word, rows in ix.has.items():
            if word != token and (part := 0.75 if word.startswith(token) else 0.55 if len(token) > 4 and word.endswith(token) else 0):
                for n in rows:
                    out[n] = max(out.get(n, 0), part)
    return out


@dataclass
class Wish:
    text: str
    kind: str | None = None
    asks: list = field(default_factory=list)      # (what was said, words the names use, weight)
    size: int = 0                                 # 1 big, -1 small
    said: set = field(default_factory=set)
    picks: list = field(default_factory=list)


def _kind(left: str, said: set) -> tuple[str | None, str]:
    """(the list the wish means, the wish without the word that named it). `sound of`, `... animation` and `icon for` say it outright; else
    the last word is the thing: a garbage truck is a vehicle, a truck stop is not."""
    w, named = _words(), []
    for phrase, kind in w["kinds"].items():
        for m in re.finditer(f" {phrase}(?= )", left):
            outright = kind not in ("vehicles", "people", "weapons", "controls")
            named.append((outright, bool(re.match(r" (of|for|to|that|when|from|von|fur|de|para) ", left[m.end():])), len(phrase) if outright else 0, m.end(), phrase, kind))
    head = _head(left)
    noun = max((n for n in w["nouns"] if f" {head}".endswith(f" {n}")), key=len, default="")
    for outright, *_, phrase, kind in sorted(named, reverse=True):
        rest = left.replace(f" {phrase} ", " ", 1)
        if noun and not outright and w["nouns"][noun] != kind or kind == "people" and said & SOMEBODY and phrase not in head.split()[-1:] and set(rest.split()) - FILLER - FEEL:
            continue            # "a man who smokes" may be the man or what he does; a "beach girl" is one
        return kind, rest if set(rest.split()) - FILLER else left
    return (w["nouns"][noun] if noun else None), left


def _head(text: str) -> str:
    """The part that says what it is: "a bench in the park" -> "a bench"."""
    first = re.split(r" (?:in|on|at|for|with|of|from|fur|im|am|an|mit|von|en|con|de|para) ", f" {text.strip()} ")[0].strip()
    return first if set(first.split()) - FILLER else text.strip()


def understand(text: str, kind: str | None = None) -> Wish:
    w, said = _words(), plain(text)
    if not said:
        raise ForgeError("nothing to look for", "say in plain words what it is", next='fivemforge find "cash register"')
    wish, left = Wish(text, kind, said=set(said.split())), f" {said} "
    if not kind:
        wish.kind, left = _kind(left, wish.said)
    small = SOMEBODY | FAST | SLOW          # they choose among the rows, no name has them
    left = " ".join(x for x in left.split() if x not in small) if set(left.split()) - FILLER - small else left.strip()
    left = f" {left} "
    content = len(" ".join(x for x in left.split() if x not in FILLER | FEEL))
    for n, (k, phrases, name, sees) in enumerate(w["picks"]):
        best = max((len(p) for p in phrases if f" {p} " in f" {said} "), default=0)
        if best and best >= 0.75 * content and wish.kind in (None, k):     # it has to be the wish, not a word in it
            wish.picks.append((best, -n, k, name, sees))
    wish.size = bool(BIG & set(left.split())) - bool(SMALL & set(left.split()))
    head = f" {_head(left)} "
    for phrase in sorted(w["same"], key=lambda p: (-p.count(" "), -len(p))):
        if f" {phrase} " in left:
            left = left.replace(f" {phrase} ", " | ", 1)
            wish.asks.append((phrase, w["same"][phrase], (0.4 if phrase in FEEL else 1.0) * (1 if f" {phrase} " in head else 0.5)))
    for word in left.split():
        if known := word not in FILLER | FEEL and word != "|" and w["stems"].get(_stem(word)):     # lehnt -> lehnen, smokes -> smoke
            wish.asks.append((word, w["same"][known], 1.0 if f" {word} " in head else 0.5))
        elif word not in FILLER and word != "|":
            forms = [word] + [word[:-n] for n, end in ((2, "es"), (1, "s")) if word.endswith(end) and len(word) - n > 2]
            wish.asks.append((word, forms, (0.3 if word in FEEL else 1.0) * (1 if f" {word} " in head else 0.5)))
    if not wish.asks:      # every word was a small one or named the kind: then it is what is meant
        wish.asks = [(x, [x], 1.0) for x in said.split() if x not in FILLER] or [(said, said.split(), 1.0)]
    return wish


def _rank(wish: Wish, kind: str) -> tuple[float, list, set]:
    """(share of the wish the best row covers, rows best first, what was said and found nowhere)."""
    ix = _index(kind)
    score, cover, lost = defaultdict(float), defaultdict(float), set()
    total = sum(weight for *_, weight in wish.asks)
    for phrase, tokens, weight in wish.asks:
        best: dict[int, float] = {}
        for i, token in enumerate(tokens):     # the first word fits best, the others are ways out; a+b needs both
            parts = [_matches(ix, x) for x in token.split("+")]
            for n in set(parts[0]).intersection(*parts[1:]):
                best[n] = max(best.get(n, 0), min(p[n] for p in parts) * (1 - 0.1 * min(i, 5)))
        if not best:
            lost.add(phrase)
        rare = min(1.6, 0.8 + math.log(1 + len(ix.rows) / (1 + len(best))) / 10)
        for n, s in best.items():
            score[n] += weight * s * rare
            cover[n] += weight * s
    if not score:
        return 0.0, [], lost

    def order(n: int) -> tuple:
        table, row, said = ix.rows[n]
        name = said[0].lower()
        s = score[n] - 0.004 * len(name)
        if kind == "props":
            s += 0.25 * bool(re.search(r"(^|_)prop", name))
            box = models.props().get(joaat(name))
            size = max(b - a for a, b in zip(box[3][:3], box[3][3:], strict=True)) if box else 0
            s += 0.25 * (min(size, 12) / 12 if wish.size > 0 else 1 - min(size, 12) / 12) if wish.size and 0 < size <= 15 else -0.3 * (size > 15)
        elif kind == "animations":
            s += 0.6 + 0.1 * ("human" in name) if table == "scenarios" else 0.15 if re.match(r"amb@|mp_|anim@mp_|mini@|gestures@", name) else -0.3 if re.match(r"weapons@|cut|reaction@|facials@|veh@|anim@heists", name) else 0
        elif kind == "people":
            if m := re.match(r"[a-z]+_([fm])_([moy])_", name):
                s += 0.3 * ((m[1] == "f") == bool(wish.said & FEMALE)) + 0.5 * (m[2] == ("o" if wish.said & OLD else "y" if wish.said & YOUNG else m[2]))
        elif kind == "vehicles":
            fast = row[columns["vehicles"].index("est_top_speed_kmh")] or 0
            s += (0.5 if wish.said & {"car", "cars", "auto", "autos", "wagen", "coche", "carro"} else 0.1) * (row[columns["vehicles"].index("type")] == "car") + (0.6 if wish.said & FAST else -0.6 if wish.said & SLOW else 0) * fast / 400
        return -s, name

    columns = {"vehicles": data.table("vehicles").columns} if kind == "vehicles" else {}
    rows = sorted(score, key=order)
    return cover[rows[0]] / total, [ix.rows[n] for n in rows], lost


def _size(name: str) -> tuple | None:
    row = models.props().get(joaat(name.lower()))
    return tuple(round(b - a, 1) for a, b in zip(row[3][:3], row[3][3:], strict=True)) if row else None


def _hit(kind: str, table: str, row: list, said: list, columns: list) -> dict:
    """One answer: the name a script needs first, then what helps to choose."""
    cell = dict(zip(columns, row, strict=True))
    if table == "anims":
        clips = list(cell["clips"])
        return {"dict": cell["dict"], "clip": next((c for c in clips if re.search(r"base|loop|idle", c)), clips[0]), **({"clips": len(clips)} if len(clips) > 1 else {})}
    if table == "sounds":
        return {"name": cell["name"], "set": cell["set"]}
    if table == "particles":
        return {"dict": cell["dict"], "effect": cell["effect"]}
    if table == "interiors":
        return {"place": cell["place"], "at": [cell["x"], cell["y"], cell["z"]], **({"ipl": cell["ipls"][0]} if cell["ipls"] else {})}
    if table == "zones":
        return {"name": cell["name"], "code": cell["code"], "at": [cell["x"], cell["y"]]}
    if table == "speeches":
        return {"voice": cell["voice"], "lines": list(cell["lines"])[:4]}
    if table == "peds":
        return {"name": cell["name"], **{k: cell[k] for k in ("label", "group") if cell[k]}}
    if table == "vehicles":
        return {"name": cell["name"], "is": " ".join(x for x in (cell["make"], cell["label"]) if x), "class": cell["class"]}
    if table == "props" and (size := _size(said[0])):
        return {"name": said[0], "size": "{} x {} x {} m".format(*size)}
    if table == "controls":
        return {"id": cell["id"], "name": cell["name"], "key": cell["key"]}
    keep = {k: v for k, v in cell.items() if k in ("id", "value", "name", "label", "group", "hex", "use", "effect", "looks", "collection", "zone") and v not in (None, "")}
    return {"table": table, **keep} if len(SOURCES[kind]) > 1 else keep


def _family(hit: dict) -> str:
    text = str(hit.get("name") or hit.get("dict") or hit.get("place") or hit.get("voice") or hit)
    name = whole = text.lower()
    while piece := _TAIL.search(name):
        name = name[:piece.start()]
    return name or whole


def _picked(kind: str, name: str, sees: str) -> dict:
    """A hand-picked answer in the shape of the others: `name`, `dict / clip`, `sound / set`, `dict / effect` or the id of an icon."""
    a, _, b = name.partition(" / ")
    if kind in ("animations", "effects") and b:
        return {"dict": a, "clip" if kind == "animations" else "effect": b, "looks": sees}
    if b:
        return {"name": a, "set": b, "looks": sees}
    for table, names, _ in SOURCES[kind]:
        t = _table(table)
        if not t:
            continue
        at = [t.columns.index(c) for c in (*names, "id") if c in t.columns]
        if row := next((r for r in t.rows if any(str(r[i]).lower() == a.lower() for i in at)), None):
            return {**_hit(kind, table, row, [str(row[at[0]])], t.columns), "looks": sees}
    return {"name": a, "looks": sees}


def _ranked(wish: Wish) -> list[tuple]:
    """[(how well it fits, kind, rows, words that were lost)], best kind first."""
    kinds = [wish.kind] if wish.kind else ["people", "animations"] if wish.said & SOMEBODY else list(PRIOR)
    does, out = wish.said & SOMEBODY and any(w.endswith("ing") for w in wish.said), []
    for kind in kinds:
        share, rows, lost = _rank(wish, kind)
        if not wish.kind:
            called = plain(wish.text) in {plain(s) for s in rows[0][2]} if rows else False      # "Sandy Shores" is a name, not a description
            share = (share + 0.3 * bool(does and kind == "animations") + 0.4 * called * (kind in PLACES)) * PRIOR[kind]
        out.append((share, kind, rows, lost))
    return sorted(out, key=lambda r: -r[0])


def find(text: str, kind: str | None = None, limit: int = 5, size: tuple[float, float] | None = None) -> dict:
    """{"kind", "hits", "table", "dropped", "also"}: best first, never empty unless no list knows any of the words."""
    if _away:
        _away.clear()
        _index.cache_clear()
    wish = understand(text, kind)
    ranked = _ranked(wish)
    if not kind and ranked[0][0] < 0.3 and not wish.picks:       # the list it named knows nothing like it: another one may
        wider = Wish(text, None, [(w, [w], 1.0) for w in plain(text).split() if w not in FILLER], wish.size, set())
        other = _ranked(wider)
        if other[0][0] > ranked[0][0] + 0.2:
            wish, ranked = wider, other
    share, best, rows, lost = ranked[0]
    picks = sorted((p for p in wish.picks if wish.kind in (None, p[2])), key=lambda p: (p[0], p[2] == "props", p[1]), reverse=True)
    if picks and not wish.kind and (share < 0.9 or best != "props"):
        best = picks[0][2]
        share, rows, lost = next(((s, r, x) for s, k, r, x in ranked if k == best), (0, [], set()))
    columns = {table: data.table(table).columns for table in {r[0] for r in rows[:4000]}}
    hits, families = [], {}
    for _, _, k, name, sees in picks:
        if k == best and len(hits) < 2 and not size:
            hits.append(_picked(k, name, sees))
            families[_family(hits[-1])] = hits[-1]
    chosen = len(hits)
    for table, row, said in rows[:4000]:
        if size and not (box := _size(said[0])) or size and not size[0] <= max(box) <= size[1]:
            continue
        hit = _hit(best, table, row, said, columns[table])
        if (known := families.get(_family(hit))) is not None:
            known["variants"] = known.get("variants", 1) + 1
        elif len(hits) < limit:
            hits.append(hit)
            families[_family(hit)] = hit
    if _away and not _index(best).rows:
        raise next(iter(_away.values()))
    also = {} if wish.kind else {k: _name(_hit(k, *r[0], data.table(r[0][0]).columns)) for s, k, r, _ in ranked if k != best and r and s >= 0.6}
    return {"kind": best, "table": "anims" if hits and "clip" in hits[0] else hits[0].get("table") or TABLE[best] if hits else TABLE[best], "hits": hits, "chosen": chosen, "dropped": sorted(lost) if not chosen else [],
            "weak": share < 0.5 and not chosen, "also": dict(list(also.items())[:3]), "away": sorted(_away)}


def _name(hit: dict) -> str:
    return str(hit.get("name") or hit.get("place") or " ".join(str(hit[k]) for k in ("dict", "clip", "effect") if k in hit))


def nearest(text: str, n: int = 3) -> list[str]:
    """Words people say that look like these: the way on when nothing fits."""
    return [w for word in plain(text).split() if word not in FILLER for w in difflib.get_close_matches(word, _words()["same"], n, 0.75) if w != word][:n]
