"""plan, guide and explain: which way to go, how it is done, what an error means."""
from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

from .. import guides
from ..registry import arg, command
from ..util import ForgeError, clip, dumps, read_text, short

BIG = 9000   # characters of a guide printed without --full


@command("plan", "Turn a plain-language request into the steps, templates, guides and checks for it", "start",
         args=[arg("request", nargs="+", help="what you want to make, fix or know"),
               arg("--all", action="store_true", help="every route that could fit")],
         examples=['fivemforge plan "a drug selling script for qbox"', 'fivemforge plan "my car has no collision"'])
def plan(a) -> dict:
    from .. import planning     # here and below: a start loads only what the command at hand needs
    text = " ".join(a.request).strip()
    if not re.search(r"\w", text):
        raise ForgeError("the request is empty", "say in plain words what you want to make, fix or know", next='fivemforge plan "add a police job"')
    if guides.REDM_WORDS.search(text):
        return {"request": text, "note": guides.REDM, "next": "fivemforge check <resource>"}
    ranked, u = planning.rank(text)
    out: dict = {"request": text}
    about = {k: v for k, v in (("framework", " and ".join(u["framework"])), ("edition", u["edition"]), ("read_as", u["corrected"])) if v}
    if u["unknown"] and (not ranked or ranked[0][0] < 0.6):
        about["unknown_words"] = u["unknown"][:6]
    if about:
        out["understood"] = about
    known = _known_errors([text])
    if known:
        out["explains"] = known[:3]
    facts = planning.lookups(text)
    if not ranked or ranked[0][0] < 0.2:
        hits = _hits(text)
        if not (known or facts or hits):
            return {"ok": False, **out, "note": "no route and nothing in the index fits", "next": "fivemforge guide",
                    "areas": sorted({it["title"] for it in guides.intents()})[:40]}
        return {**out, **({"lookup": facts} if facts else {}), "note": "no ready route; these come closest", "search": hits,
                "next": (facts or [h["open"] for h in hits] or ["fivemforge guide"])[0]}
    score, top = ranked[0]
    out.update({"route": top["id"], "title": top["title"]})
    out.update({k: _fill(top[k], u) for k in ("ask", "steps", "guides", "watch", "done") if top.get(k)})
    if facts:
        out["lookup"] = facts
    others = [it for s, it in ranked[1:] if a.all or s > 0.55 * score][:None if a.all else 4]
    more = [] if a.all else planning.several(text, top)
    if more:
        out["also_needs"] = [{"for": part, "route": it["id"], "title": it["title"], "next": _ask(part, it, u)} for part, it in more]
        others = [it for it in others if it["id"] not in {m["id"] for _, m in more}]
        order = sorted([top["id"], *(it["id"] for _, it in more)], key=lambda x: planning.STAGE.get(x, 5))
        out["order_of_work"] = order
    if others:
        out["also_fits"] = {it["id"]: it["title"] for it in others}
    lost = [] if a.all else planning.jobs(text)[1]
    if lost:
        out["no_route_for"] = lost[:4]
    if score < (0.62 if u["unknown"] else planning.SURE):
        hits = _hits(text, 4)
        look = " and ".join(["also_fits"] * bool(others) + ["search"] * bool(hits))
        out["note"] = "a weak match: " + (f"check {look} before following it" if look else "say it in other words, or ask what is meant, before following it")
        if hits:
            out["search"] = hits
    elif others and score < 1.15:
        second_score = next((s for s, it in ranked[1:] if it in others), 0.0)
        if second_score >= score - 0.08 or second_score >= 0.92 * score:
            out["note"] = "close match: check also_fits before following this route"
    return out


def _ask(part: str, route: dict, u: dict) -> str:
    """The command that opens the route of one part, with the framework the whole request names."""
    from .. import planning
    text = part.replace('"', "'") if planning.rank(part)[0][0][1] is route else route["title"]
    fw = u["framework"][0] if len(u["framework"]) == 1 and not planning.understand(part)["framework"] else ""
    return f'fivemforge plan "{text}{f" for {fw}" * bool(fw)}"'


def _fill(value, u: dict):
    """The framework the request names, in place of `<framework>`."""
    fw = [f for f in u["framework"] if f != "standalone"]
    return json.loads(json.dumps(value).replace("<framework>", fw[0])) if len(fw) == 1 else value


def _hits(text: str, n: int = 6) -> list[dict]:
    from .. import planning, search
    words = " ".join(w for w in re.findall(r"[\w#']+", text) if w.lower() not in planning.FILLER)
    try:
        return search.find(words, n)["hits"]
    except ForgeError:
        return []


@command("guide", "How something is done in FiveM today: short, tested, with the traps", "look up",
         args=[arg("topic", nargs="?", help="a topic, or topic#section"),
               arg("section", nargs="*", help="only the section with these words"),
               arg("--full", action="store_true", help="the whole guide even when it is long")],
         examples=["fivemforge guide", "fivemforge guide manifest", "fivemforge guide vehicles#handling"])
def guide(a) -> dict:
    known = guides.guides()
    if not a.topic:
        for wide in (56, 44, 34, 24):     # one line each, and all of them in one answer
            groups = {g: {t: (m["summary"] if a.full else short(m["summary"], wide)) for t, m in known.items() if m["group"] == g} for g in guides.GUIDE_GROUPS}
            if a.full or len(dumps(groups).encode()) < 7600:
                break
        return {"guides": {g: v for g, v in groups.items() if v}, "next": "fivemforge guide <topic>"}
    topic, _, sec = a.topic.partition("#")
    sec = sec or " ".join(a.section)
    meant = {}
    if topic not in known:
        hit, sure = _topic(topic.lower(), known)
        if len(hit) != 1 or not sure:
            from .. import atlas

            if atlas.exact(topic):
                entry = atlas.find(topic)[0]
                raise ForgeError(f"no guide {topic!r}, but the atlas explains the word", short(entry["plain"], 160), next=f"fivemforge atlas {entry['id']}")
            raise ForgeError(f"no guide {topic!r}", "closest: " + "; ".join(f"{t} ({short(known[t]['summary'], 70)})" for t in hit[:4]) if hit
                             else "`fivemforge guide` lists them", next=f'fivemforge search "{topic}"')
        meant = {"meant": f"{topic!r} is explained in the guide {hit[0]}"} if hit[0] not in _forms(topic.lower()) else {}
        topic = hit[0]
    if sec:
        return {**meant, **guides.section(topic, sec)}
    g = known[topic]
    if len(g["body"]) <= BIG or a.full:
        return {**meant, "topic": topic, "title": g["title"], "text": g["body"]}
    parts = guides.sections(g["body"])
    return {**meant, "topic": topic, "title": g["title"], "text": parts[0][1], "sections": [guides.slug(n) for n, _ in parts[1:]],
            "next": f"fivemforge guide {topic}#<section>"}


def _forms(word: str) -> set[str]:
    return {word, word + "s", word.removesuffix("s"), word.replace("_", "-"), word.replace(" ", "-")}


def _topic(word: str, known: dict) -> tuple[list[str], bool]:
    """(guides, sure). Sure: the word is the name or a keyword of the guide. A part of a word or a likely typo is a guess, and a guess is
    only offered: somebody who asks for `bucket` and gets the guide about something else believes it."""
    forms = _forms(word)
    for hits in ([k for k in known if k in forms],
                 [k for k, m in known.items() if forms & {w.lower() for w in m["keywords"]}]):
        if hits:
            return hits, True
    swapped = [k for k in known if len(k) > 4 and sorted(k) == sorted(word)]
    if typo := swapped or difflib.get_close_matches(word, known, 1, 0.9 if len(word) < 8 else 0.86):
        return typo, True
    part = re.compile(rf"(?<![a-z]){re.escape(word)}(?![a-z])")
    return ([k for k in known if part.search(k)] or [k for k, m in known.items() if part.search(" ".join([m["title"], m["summary"], *m["keywords"]]).lower())]
            or difflib.get_close_matches(word, known, 3, 0.75)), False


@command("explain", "What an error or warning means and how to fix it; takes text or a log file", "look up",
         args=[arg("text", nargs="+", help="the message, or a path to a log"), arg("--full", action="store_true", help="every error of a long log")],
         examples=['fivemforge explain "Reliable network event overflow"', "fivemforge explain server.log"])
def explain(a) -> dict:
    text = " ".join(a.text)
    if not re.search(r"\w", text):
        raise ForgeError(
            "no message given", "paste the line from the console or F8 in quotes, or name a log file", next="fivemforge capabilities explain"
        )
    is_file = len(text) < 500 and "\n" not in text and Path(text).is_file()
    if not is_file and " " not in text and re.search(r"(?i)\.(log|txt)$", text):
        raise ForgeError(f"no such file: {text}", "give the path of a log, or the message itself in quotes")
    lines = (read_text(Path(text)) if is_file else text).splitlines()
    found = _known_errors(lines, is_file)
    if found:
        return {"matches": len(found), **clip(found, 10**6 if a.full else 15, "--full, or pass a shorter log")}
    if is_file:
        return {"ok": False, "note": f"nothing in these {len(lines)} lines is in the error table", "next": "fivemforge check <resource>"}
    plain = re.sub(r"@\S+|0x\w+|\d+|[^\w\s]", " ", text)[:200]
    return {
        "ok": False,
        "note": "not in the error table; these come closest",
        "search": _hits(plain, 5),
        "next": f'fivemforge search "{short(plain, 80)}"',
    }


_AT = re.compile(r"@?([\w\-\[\]]+)/([\w\-./]+\.(?:lua|js|ts|cs)):(\d+)")
_NIL = re.compile(r"attempt to call a nil value \(global '(\w+)'\)")


def _exact(pattern: str) -> int:
    """How many characters of a message the pattern spells out itself: groups, classes and wildcards do not count."""
    return len(re.sub(r"\(\?:[^()]*\)[*+?]?|\[[^\]]*\][*+?]?|\\[wdsbWDSB][*+?]?|\.[*+?]+|[\\()?*+|]", "", pattern))


def _known_errors(lines: list[str], numbered: bool = False) -> list[dict]:
    """Rows of the error table that fit, each once with its count, its place, and what is special about this one."""
    found: dict[tuple, dict] = {}
    for n, line in enumerate(lines, 1):
        name, here = _nil_call(line)
        fits = [(i, row, m.start()) for i, row in enumerate(guides.errors()) if (m := row["rx"].search(line))]
        for i, row, start in fits:
            if any(s == start and _exact(r["match"]) > _exact(row["match"]) for _, r, s in fits):
                continue    # `AnimStore Pool Full` says more than `\w+ Pool Full`
            mine = here if row.get("guide") == "natives#a-native-is-nil" else ""
            f = found.get((i, mine and name))
            if not f:
                at = _AT.search(line)
                f = found[i, mine and name] = {
                    "text": short(line.strip(), 240),
                    "count": 0,
                    **({"line": n} if numbered else {}),
                    **({"at": f"{at[1]}/{at[2]}:{at[3]}"} if at else {}),
                    **{k: row[k] for k in ("means", "fix", "where", "guide") if row.get(k)},
                    **({"here": mine} if mine else {}),
                    **(_reload(row["reload"]) if row.get("reload") else {}),
                }
            f["count"] += 1
    return list(found.values())


def _reload(what: str) -> dict:
    from .. import reload
    return reload.note(what)


def _nil_call(line: str) -> tuple[str, str]:
    """For `attempt to call a nil value (global 'X')`: X, and why it is nil here."""
    m = _NIL.search(line)
    if not m:
        return "", ""
    from .. import data, natives
    name = m[1]
    rows = natives.index()["by_lua"].get(name)
    if rows:
        sides = {s for r in rows for s in r["s"]}
        if any(r.get("e") for r in rows):
            return name, f"{name} exists only on FiveM for GTAV Enhanced"
        if len(sides) == 1:
            return name, f"{name} exists only on the {natives.SIDES[sides.pop()]}; this script runs on the other side"
        return name, f"{name} is a native on both sides: a variable of the same name hides it, or the server is older than the native"
    own = next((r for r in data.table("runtime-functions").rows if str(r[0]) == name), None)
    if own:
        return name, f"{name} is one of FiveM's own functions ({own[1]}); this script runs on the other side"
    near = natives.nearest(name, 3) if re.search(r"[a-z][A-Z]", name) else []
    return name, (f"nothing in FiveM is called {name}" + (f"; the nearest natives are {', '.join(near)}" if near else "")
                  + ". If it is yours, the file that defines it is not loaded before this one, or defines it as local")
