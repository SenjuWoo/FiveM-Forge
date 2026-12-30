"""Guides, planning intents and the error table: plain data files under knowledge/, read here.

    knowledge/guides/<topic>.md     ---\\ntitle: ..\\nsummary: one line\\ngroup: code\\nkeywords: a, b\\n---\\n intro ... ## Section ...
    knowledge/intents/<area>.json   [{"id", "title", "match": ["phrases a person types"], "steps": [{"run"|"do", "why"?}],
                                      "guides": ["topic" or "topic#section"], "ask"?: [..], "watch"?: [..], "done"?: [..]}]
    knowledge/errors/<area>.json    [{"match": "regex", "means", "fix", "where"?: "server|client|nui|build|asset", "guide"?,
                                      "reload"?: a row of data/reload.json, "general"?: true}]
A general row speaks for a whole family of messages: it counts only when no exact row fits, the first one wins, and {1} in its texts is what
the first group of its pattern found.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

from .prepared import prepared
from .util import KNOWLEDGE, ForgeError, read_text

REDM = "RedM (rdr3): the forge covers FiveM only. Its Lua, NUI and server checks still hold; natives, models and frameworks do not."
REDM_WORDS = re.compile(r"\b(redm|rdr ?[23]|red dead|vorp\w*|rsg[-_ ]?core)\b", re.I)  # in a question; VORP and RSG are its frameworks
INTENTS = KNOWLEDGE / "intents"
GUIDE_GROUPS = ["start", "platform", "code", "frameworks", "ui", "vehicles", "maps", "people", "weapons", "audio", "assets", "server"]
STOP = set("a an the to of for in on and or with my i me it is be do make made create add new want need please that this from into some".split())


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


@lru_cache(maxsize=1)
def guides() -> dict[str, dict]:
    return prepared("guides", [KNOWLEDGE / "guides", __file__], _guides)


def _guides() -> dict[str, dict]:
    out = {}
    for f in sorted((KNOWLEDGE / "guides").glob("*.md")):
        text = read_text(f).replace("\r\n", "\n")
        m = re.match(r"---\n(.*?)\n---\n", text, re.S)
        meta = dict(re.findall(r"^(\w+):\s*(.*)$", m[1], re.M)) if m else {}
        body = text[m.end():] if m else text
        out[f.stem] = {"topic": f.stem, "title": meta.get("title", f.stem), "summary": meta.get("summary", ""), "group": meta.get("group", "code"),
                       "keywords": [k.strip() for k in meta.get("keywords", "").split(",") if k.strip()], "body": body.strip() + "\n"}
    return out


def sections(body: str) -> list[tuple[str, str]]:
    """[(heading, text)] for every ## section; the part above the first one has the heading ''."""
    parts = re.split(r"^## +(.+)$", body, flags=re.M)
    return [("", parts[0].strip())] + [(parts[i].strip(), parts[i + 1].strip()) for i in range(1, len(parts), 2)]


def section(topic: str, want: str) -> dict:
    rows = [s for s in sections(guides()[topic]["body"]) if s[0]]
    key = slug(want)
    hit = next((s for s in rows if slug(s[0]) == key), None) or next((s for s in rows if key in slug(s[0])), None)
    if not hit:
        ask = set(key.split("-"))
        best = max(rows, key=lambda s: len(ask & set(slug(s[0]).split("-"))), default=None)
        hit = best if best and ask & set(slug(best[0]).split("-")) else None
    if not hit:
        raise ForgeError(f"{topic} has no section {want!r}", "sections: " + "; ".join(slug(s[0]) for s in rows), next=f"fivemforge guide {topic}")
    return {"topic": topic, "section": hit[0], "text": hit[1]}


@lru_cache(maxsize=1)
def intents() -> list[dict]:
    """The routes, each with the name of its file."""
    return prepared("intents", [INTENTS, __file__], _intents)


def _intents() -> list[dict]:
    return [{"file": f.stem, **row} for f in sorted(INTENTS.glob("*.json")) for row in json.loads(read_text(f))]


@lru_cache(maxsize=1)
def errors() -> list[dict]:
    """The error table; `rx` of a row is its pattern."""
    rows, needs = prepared("errors", [KNOWLEDGE / "errors", __file__], _errors)
    return [{**row, "rx": Pattern(row["match"], need)} for row, need in zip(rows, needs, strict=True)]


def _errors() -> tuple[list[dict], list[tuple]]:
    rows = [row for f in sorted((KNOWLEDGE / "errors").glob("*.json")) for row in json.loads(read_text(f))]
    return rows, [literals(row["match"]) for row in rows]


class Pattern:
    """A pattern of the error table. To compile all of them takes longer than everything else a start does, and nearly none can fit: one of
    `need` has to stand in the text, or the pattern is not even compiled."""

    def __init__(self, pattern: str, need: tuple[str, ...]):
        self.pattern, self.need, self._made = pattern, need, None

    def search(self, text: str) -> re.Match | None:
        low = text.lower()
        if self.need and not any(n in low for n in self.need):
            return None
        self._made = self._made or re.compile(self.pattern, re.I)
        return self._made.search(text)


def literals(pattern: str) -> tuple[str, ...]:
    """Texts of which every match of the pattern holds one, in lower case; () when that cannot be said."""
    from re import _parser as parser    # how the re module reads a pattern; only used when the table is prepared

    def best(node) -> tuple[str, ...]:
        found: list[tuple[str, ...]] = []
        run = ""
        for op, value in [*node, (None, None)]:
            if op is parser.LITERAL and value < 128:     # beyond, lower() and re.I do not agree on every letter
                run += chr(value).lower()
                continue
            found.append((run,) if run else ())
            run = ""
            if op is parser.SUBPATTERN:
                found.append(best(value[3]))
            elif op in (parser.MAX_REPEAT, parser.MIN_REPEAT) and value[0] > 0:
                found.append(best(value[2]))
            elif op is parser.BRANCH:
                each = [best(x) for x in value[1]]
                found.append(tuple(t for x in each for t in x) if all(each) else ())
        return max(found, key=lambda t: min(map(len, t), default=0))
    got = best(parser.parse(pattern, re.I))
    return got if min(map(len, got), default=0) > 1 else ()


def words(text: str) -> list[str]:
    """Search words: lower case, plural s cut, common words left out."""
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w not in STOP:
            out.append(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out
