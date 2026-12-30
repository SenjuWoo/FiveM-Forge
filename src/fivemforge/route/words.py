"""The words of a request, before anybody asks what they mean: language, translation, slang.

knowledge/route/german.json, spanish.json     {"stop": "words that say nothing", "glue": {"with": "mit"}, "phrases": {"geht nicht auf": "does not open"},
                                               "words": {"door": "tür, türen, tor"}}: English on the left, what people type on the right;
                                               glue is what keeps the shape of a sentence
knowledge/route/english.json                  {"ideas", "texts", "phrases", "filler"}, explained in the file

A language is a file: name it in LANGUAGES. Words are found with and without accents, in other forms (`Türen`, `cerraduras`), and in German
inside a compound (`Polizeiauto`). A request may mix languages; what no language knows stays as it was typed.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from functools import lru_cache

from ..prepared import prepared
from ..util import KNOWLEDGE, load_json

FOLDER = KNOWLEDGE / "route"
LANGUAGES = {"german": "de", "spanish": "es"}
UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "’": "'", "`": "'", "´": "'", "¿": " ", "¡": " "})
WORD = re.compile(r"[a-z][a-z'-]*")
ENGLISH = set("""the a an of in on for with is are was my i it this that and or not how do does what where which can want make add when who
from there they you your be have has its at so but if then than to get into them too some will would should need new only every""".split())


def flat(text: str) -> str:
    """Lower case without accents; umlauts as people type them: `Tür` is tuer."""
    return bare(unicodedata.normalize("NFC", text).lower().translate(UMLAUTS))


def bare(text: str) -> str:
    """Without the dots only: `tur`, as it is typed on a foreign keyboard."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def stem(word: str, lang: str) -> str:
    """What the forms of a word share. Rough on purpose: both sides go through it."""
    if lang == "es":
        word = re.sub(r"(?<=[aei]r)(?:se)?(?:me|te|le|les|lo|la|los|las|nos)$", "", word)
        word = re.sub(r"z(?=[aeo]|$)", "c", word.replace("qu", "c").replace("gue", "ge").replace("gui", "gi"))
        cut = re.sub(r"(?:aciones|acion|iendo|ando|adas|ados|idas|idos|ada|ado|ida|ido|ar|er|ir|an|en|as|os|es|a|o|e|s)$", "", word)
    else:
        word = word.replace("ae", "a").replace("oe", "o").replace("ue", "u")
        cut = re.sub(r"^ge(?=\w{4,}t$)", "", word)
        cut = re.sub(r"(?:ungen|ung|ern|sten|ten|test|te|en|er|es|em|et|st|e|n|s|t)$", "", cut)
    return cut if len(cut) > 2 else word


@lru_cache(maxsize=1)
def tables() -> dict:
    return prepared("route-words", [FOLDER, __file__], _tables)


def _tables() -> dict:
    out: dict = {"langs": {}}
    for name, lang in LANGUAGES.items():
        raw = load_json(FOLDER / f"{name}.json")
        words, stems, phrases = {}, {}, {}
        rows = [(k.strip(), english) for part in ("glue", "words") for english, typed in raw[part].items() for k in typed.split(",")]
        rows += list(raw["phrases"].items())
        for key, english in rows:
            for k in dict.fromkeys((flat(key), bare(key))):
                if re.search(r"[ -]", k):
                    phrases.setdefault(k, english)
                else:
                    words.setdefault(k, english)
        for k, english in words.items():
            if len(k) > 3:
                stems.setdefault(stem(k, lang), english)
        out["langs"][lang] = {"words": words, "stems": stems, "stop": {f(w) for w in raw["stop"].split() for f in (flat, bare)}, "phrases": _by_first(phrases),
                              "long": sorted((k for k in words if len(k) > 3 and words[k] not in raw["glue"]), key=len, reverse=True) if lang == "de" else []}
    out["slang"] = _by_first({flat(k): v for k, v in load_json(FOLDER / "english.json")["phrases"].items()})
    return out


def _by_first(phrases: dict[str, str]) -> dict[str, list[tuple[str, str]]]:
    """{first word: [(phrase, English)]}, the longest phrase first."""
    out: dict[str, list[tuple[str, str]]] = {}
    for k in sorted(phrases, key=len, reverse=True):
        out.setdefault(re.split(r"[ '-]", k)[0], []).append((k, phrases[k]))
    return out


def _swap(text: str, table: dict[str, list[tuple[str, str]]]) -> str:
    """Fixed expressions put into English; the marks around what was swapped keep it from being read again."""
    for first in dict.fromkeys(re.findall(r"[a-z0-9]+", text)):
        for k, english in table.get(first, ()):
            if k in text:
                text = re.sub(rf"(?<![\w'<]){re.escape(k)}(?![\w'])", " " + " ".join(f"<{w}>" for w in english.split()) + " ", text)
    return text


def language(words: list[str], known=frozenset()) -> str:
    """en, or the language more of the words speak for. A word counts less when English has it too (`bar`, `was`)."""
    best, most = "en", 0.0
    english = sum(w in ENGLISH for w in words)
    for lang, t in tables()["langs"].items():
        n = sum((1.0 if w in t["stop"] else 0.8 if len(w) > 2 and w in t["words"] else 0) * (0.3 if w in ENGLISH or w in known else 1) for w in words)
        if n > most:
            best, most = lang, n
    return best if most >= 0.75 and most > english * 1.05 else "en"


def _compound(word: str, t: dict) -> str | None:
    """`polizeiauto` -> police vehicle; None when less than two thirds of it are known words."""
    found, rest = [], word
    for k in t["long"]:
        if k in rest:
            found.append((rest.index(k), t["words"][k]))
            rest = rest.replace(k, " " * len(k), 1)
    if len(rest.replace(" ", "")) * 3 > len(word):
        return None
    return " ".join(e for _, e in sorted(found))


def _word(w: str, lang: str, t: dict) -> str | None:
    """The English of one word, "" when it says nothing, None when it is not known."""
    if w in t["words"]:
        return t["words"][w]
    if w in t["stop"]:
        return ""
    if len(w) > 3 and (hit := t["stems"].get(stem(w, lang))):
        return hit
    if lang == "de" and len(w) > 7 and (hit := _compound(w, t)):
        return hit
    if len(w) > 5 and (near := difflib.get_close_matches(w, [k for k in t["words"] if k[0] == w[0] and abs(len(k) - len(w)) < 3], 1, 0.87)):
        return t["words"][near[0]]
    return None


def _foreign(w: str, lang: str, t: dict, known) -> str:
    if lang != "en":
        hit = _word(w, lang, t["langs"][lang])
        if hit is None and "-" in w:
            hit = " ".join(p if (e := _word(p, lang, t["langs"][lang])) is None else e for p in w.split("-") if p)
        return w if hit is None else hit
    if len(w) > 3 and w not in known and w not in ENGLISH:         # one German word in an English request, or a request of one word
        for foreign in t["langs"].values():
            if w in foreign["words"]:
                return foreign["words"][w]
    return w


def english(text: str, known=frozenset(), lang: str = "") -> tuple[str, str]:
    """(language, the request in English words). `known`: words that English requests are made of; they are never taken for foreign ones."""
    t, text = tables(), flat(text)
    lang = lang or language(re.findall(r"[a-z][a-z']*", text), known)
    if lang != "en":
        text = _swap(text, t["langs"][lang]["phrases"])
    text = _swap(text, t["slang"])
    out = [_foreign(w, lang, t, known) if WORD.fullmatch(w) else w for w in re.split(r"(\s+|[,;:!?()\"]+|\.(?=\s|$))", text)]
    return lang, re.sub(r"\s+", " ", re.sub(r"<([^<>\s]+)>", r"\1", "".join(out))).strip()
