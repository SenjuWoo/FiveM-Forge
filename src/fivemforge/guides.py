"""Guides, planning intents and the error table: plain data files under knowledge/, read here.

    knowledge/guides/<topic>.md     ---\\ntitle: ..\\nsummary: one line\\ngroup: code\\nkeywords: a, b\\n---\\n intro ... ## Section ...
    knowledge/intents/<area>.json   [{"id", "title", "match": ["phrases a person types"], "steps": [{"run"|"do", "why"?}],
                                      "guides": ["topic" or "topic#section"], "ask"?: [..], "watch"?: [..], "done"?: [..]}]
    knowledge/errors/<area>.json    [{"match": "regex", "means", "fix", "where"?: "server|client|nui|build|asset", "guide"?,
                                      "reload"?: a row of data/reload.json}]
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

from .util import KNOWLEDGE, ForgeError, read_text

GUIDE_GROUPS = ["start", "platform", "code", "frameworks", "ui", "vehicles", "maps", "people", "weapons", "audio", "assets", "server"]
STOP = set("a an the to of for in on and or with my i me it is be do make made create add new want need please that this from into some".split())


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


@lru_cache(maxsize=1)
def guides() -> dict[str, dict]:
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
    return [row for f in sorted((KNOWLEDGE / "intents").glob("*.json")) for row in json.loads(read_text(f))]


@lru_cache(maxsize=1)
def errors() -> list[dict]:
    rows = [row for f in sorted((KNOWLEDGE / "errors").glob("*.json")) for row in json.loads(read_text(f))]
    for r in rows:
        r["rx"] = re.compile(r["match"], re.I)
    return rows


def words(text: str) -> list[str]:
    """Search words: lower case, plural s cut, common words left out."""
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w not in STOP:
            out.append(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out
