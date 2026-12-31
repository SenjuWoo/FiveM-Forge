"""plan, guide and explain: which way to go, how it is done, what an error means."""
from __future__ import annotations

import difflib
import re
from pathlib import Path
from types import SimpleNamespace

from .. import errors, guides
from ..registry import arg, command
from ..util import ForgeError, clip, dumps, read_text, shell_word, short

BIG = 9000   # characters of a guide printed without --full


@command("plan", "Turn a plain-language request into the steps, templates, guides and checks for it", "start",
         args=[arg("request", nargs="*", help="what you want to make, fix or know: one wish, the thing and what should happen; English is understood best"),
               arg("--route", metavar="ID", help="the steps of one route; words behind it fill its commands: a framework, a car, a weapon"),
               arg("--menu", action="store_true", help="everything there is by area; with the name of an area its routes"),
               arg("--start", metavar="FOLDER", help="also keep the steps as a job in this folder; `fivemforge next` then says what to do now"),
               arg("--all", action="store_true", help="every route that could fit")],
         examples=['fivemforge plan "a drug selling script for qbox"', 'fivemforge plan "my car has no collision"', "fivemforge plan --menu vehicles",
                   "fivemforge plan --route add-job qbox", 'fivemforge plan "a taxi job for esx" --start .'],
         notes="`kind` says what the answer is. do: follow the steps. choose: take the line that says what is wanted. ask: put the question to the "
               "person. gap: no tool makes this; the lines name what comes nearest.")
def plan(a) -> dict:
    from ..route import answer      # here and below: a start loads only what the command at hand needs
    a = SimpleNamespace(**{"route": None, "menu": False, "start": None, "all": False, **vars(a)})
    text = " ".join(a.request).strip()
    if a.menu:
        return answer.menu(text)
    if not a.route and not re.search(r"\w", text):
        raise ForgeError("the request is empty", "say in plain words what you want to make, fix or know", next='fivemforge plan "add a police job"')
    if guides.REDM_WORDS.search(text):
        return {"request": text, "note": guides.REDM, "next": "fivemforge check <resource>"}
    out = answer.by_id(a.route, text) if a.route else answer.answer(text, a.all)
    if known := [] if a.route else errors.known([text], pasted=True):
        out["explains"] = known[:3]
    elif out["kind"] == "ask" or out.pop("weak", False):
        out["search"] = _hits(text, 4)
    if a.start:
        return _start(out, text, a.start)
    return {k: v for k, v in out.items() if v not in ([], {}, "")}


def _start(out: dict, text: str, folder: str) -> dict:
    """The steps as a job in the folder; when it is not sure yet, the same option behind every line to choose from."""
    if out["kind"] != "do":
        for line in out.get("choose", []):
            if "--route" in line["next"]:
                line["next"] = f"fivemforge plan {shell_word(text)} --route {line['next'].split()[3]} --start {shell_word(folder)}"
        return {**out, "note": f"no job was started: {out.get('note') or 'choose first'}", "next": out["choose"][0]["next"]}
    from ..server import looked
    from ..work import job
    if got := looked.due(Path(folder)):
        steps = list(out["steps"])
        while steps and steps[0].get("run", "").startswith("fivemforge host connect"):     # a server is known here
            del steps[0]
        if not (steps and steps[0].get("run", "").startswith("fivemforge host sync")):
            steps.insert(0, {"run": got["run"].split(" --server ")[0], "why": looked.FIRST})
        out = {**out, "steps": steps}
    return job.start(Path(folder), text or out["title"], out)


HOW = ("the first red line counts, not the last one. `@shop/server.lua:12` is the resource, the file and the line: paste all of it. "
       "No line at all: `fivemforge check <resource>` finds what stops a script")


def _hits(text: str, n: int = 6) -> list[dict]:
    """What the index holds about it, without routes: `plan` names those itself."""
    from .. import search
    from ..route.reading import english
    words = " ".join(w for w in re.findall(r"[\w#']+", text) if w.lower() not in english()["filler"])
    try:
        return [h for h in search.find(words, n + 3)["hits"] if h["kind"] != "route"][:n]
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
        if not sec and (not sure or len(hit) > 1) and (inside := _inside(topic.lower(), known)):
            return _shown(topic, inside)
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
    begins = [k for k in known if any(k.startswith(f + "-") for f in forms)]      # `phone` is phone-apps
    for hits in ([k for k in known if k in forms], begins if len(begins) == 1 else [],
                 [k for k, m in known.items() if forms & {w.lower() for w in m["keywords"]}]):
        if hits:
            return hits, True
    swapped = [k for k in known if len(k) > 4 and sorted(k) == sorted(word)]
    if typo := swapped or difflib.get_close_matches(word, known, 1, 0.9 if len(word) < 8 else 0.86):
        return typo, True
    part = re.compile(rf"(?<![a-z]){re.escape(word)}(?![a-z])")
    return ([k for k in known if part.search(k)] or [k for k, m in known.items() if part.search(" ".join([m["title"], m["summary"], *m["keywords"]]).lower())]
            or difflib.get_close_matches(word, known, 3, 0.75)), False


def _inside(word: str, known: dict) -> list[str]:
    """Sections whose heading holds the word: `radio` is a part of the guide about sound."""
    forms = _forms(guides.slug(word))
    return [f"{k}#{guides.slug(head)}" for k, m in known.items() for head, _ in guides.sections(m["body"])[1:]
            if any(f"-{f}-" in f"-{guides.slug(head)}-" for f in forms)]


def _shown(word: str, inside: list[str]) -> dict:
    """The one section about a word, or the list of them to choose from."""
    if len(inside) == 1:
        topic, _, part = inside[0].partition("#")
        return {"meant": f"no guide has the name {word!r}; this section is about it", **guides.section(topic, part)}
    return {"note": f"no guide has the name {word!r}; these sections are about it", "sections": inside[:10], "next": f"fivemforge guide {inside[0]}"}


@command("explain", "What an error or warning means and how to fix it; takes text or a log file", "look up",
         args=[arg("text", nargs="+", help="the message, or a path to a log"), arg("--full", action="store_true", help="every error of a long log"),
               arg("--good", action="append", default=[], metavar="LOG", help="a log from when it worked; repeat it. Shows what stands only in the bad one, and which warnings are in both and not the cause")],
         examples=['fivemforge explain "Reliable network event overflow"', "fivemforge explain server.log", "fivemforge explain bad.log --good yesterday.log"])
def explain(a) -> dict:
    text = " ".join(a.text)
    if not re.search(r"\w", text):
        raise ForgeError(
            "no message given", "paste the line from the console or F8 in quotes, or name a log file", next="fivemforge capabilities explain"
        )
    is_file = len(text) < 500 and "\n" not in text and Path(text).is_file()
    if not is_file and " " not in text and re.search(r"(?i)\.(log|txt)$", text):
        raise ForgeError(f"no such file: {text}", "give the path of a log, or the message itself in quotes")
    if getattr(a, "good", None):
        if not is_file:
            raise ForgeError(f"no such file: {short(text, 120)}", "--good compares two logs: fivemforge explain bad.log --good good.log")
        from ..server import logcompare
        return logcompare.compare(Path(text), [Path(x) for x in a.good], a.full)
    lines = (read_text(Path(text)) if is_file else text).splitlines()
    found = errors.known(lines, is_file)
    if is_file:     # what is normal comes last
        found.sort(key=lambda r: str(r["means"]).startswith("normal"))
    if found:
        return {"matches": len(found), **clip(found, 10**6 if a.full else 15, "--full, or pass a shorter log")}
    if is_file:
        return {"ok": False, "note": f"nothing in these {len(lines)} lines is in the error table", "how_to_read": HOW, "next": "fivemforge check <resource>"}
    plain = re.sub(r"@\S+|0x\w+|\d+|[^\w\s]", " ", text)[:200]
    return {
        "ok": False,
        "note": "not in the error table; these come closest",
        "how_to_read": HOW,
        "search": _hits(plain, 5),
        "next": f'fivemforge search "{short(plain, 80)}"',
    }
