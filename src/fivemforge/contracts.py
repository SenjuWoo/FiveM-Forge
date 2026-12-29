"""Calls of scripts that are not a framework: dispatch, phone, police computer, housing, banking, fuel, keys, clothing, notifications, time and weather.

knowledge/frameworks/contracts.json holds them. `fivemforge api` answers from it, the recipe `bridge` is written after it, and `installed`
tells which of these scripts stand next to a resource.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .resources import find_resources
from .server.cfg import parse
from .util import KNOWLEDGE, load_json

# A question is about one of these scripts only when it names one or uses a word no framework function answers to.
OURS = re.compile(
    r"\b(dispatch\w*|(police|cops?|ems|ambulance|911)\W+(alert|call)s?|alert (the )?(police|cops|ems)|911|call (the )?(police|cops|ems)|phones?|sms|e-?mails?|mails?"
    r"|mdt|police (computer|tablet)|hous(e|es|ing)|apartments?|fuel|gas tank|refuel|clothing|clothes|wardrobe|outfits?|appearance|skin"
    r"|weather|clock|time of (the )?day|(game|server) time|time (on|of) the server|hour)\b", re.I)
ALSO = {"vehicle.keys": ["keys.give", "keys.remove", "keys.has"], "society.add_money": ["banking.add"], "society.remove_money": ["banking.take", "banking.balance"],
        "notify.server": ["notify.send"], "notify.client": ["notify.send"]}  # framework operation -> the same job in other scripts
RULE = "one of them runs: use its call. Several: ask the owner which one the players use. None: keep a fallback, not an error"


@lru_cache(maxsize=1)
def data() -> dict:
    return load_json(KNOWLEDGE / "frameworks" / "contracts.json")


@lru_cache(maxsize=1)
def _names() -> dict[str, tuple[str, str]]:
    """Every known script: lower-case name -> (real name, kind)."""
    d = data()
    out = {n.lower(): (n, kind) for kind, names in d["not_read"].items() for n in names}
    out.update({n.lower(): (n, r["kind"]) for n, r in d["resources"].items()})
    return out


def known(name: str) -> tuple[str, str] | None:
    """(name as it is written, kind) of a script in the data, else None."""
    return _names().get(name.lower())


def installed(names) -> dict[str, list[str]]:
    """{kind: [scripts of that kind]} among resource names. What a framework brings along counts only when nothing else is there."""
    out: dict[str, list[str]] = {}
    for n in names:
        hit = known(n)
        for kind in {hit[1], *data()["resources"].get(hit[0], {}).get("also", [])} if hit else ():
            out.setdefault(kind, []).append(hit[0])
    for kind, found in out.items():
        own = [n for n in found if not data()["resources"].get(n, {}).get("builtin")]
        out[kind] = sorted(own or found, key=str.lower)
    return dict(sorted(out.items()))


def around(folder: Path, kinds: list[str], ident: str, called: dict[str, list[str]]) -> dict:
    """{found, ask} for a resource that got the recipe `bridge`: which scripts of these kinds its server starts, and what only the owner knows.
    `called` holds the scripts that the recipe calls, by kind, those of a framework or library included."""
    from .survey import config
    root = next((d for d in folder.parents if d.name == "resources"), None)
    if not root:
        return {"found": "this folder is not inside a server's resources/; on the server the code looks by itself"}
    resources = find_resources(root)
    cfg = root.parent / "server.cfg"
    started = config(parse(cfg.parent, cfg.name, {r.name: r for r in resources}), resources)["order"] if cfg.is_file() else []
    running = started or [r.name for r in resources]
    here, found, ask = installed(running), {}, []
    for kind in kinds:
        names = here.get(kind) or [n for n in called[kind] if n in running][:1]
        found[kind] = names or "none, the fallback is used"
        usable = [n for n in names if n in called[kind]]
        for n in names:
            if n not in usable:
                ask.append(f"{kind}: {n} is installed and this recipe does not call it. `fivemforge api {n}` tells what is known; ask the owner for its documentation")
        if len(usable) > 1:
            ask.append(f"{kind}: {' and '.join(usable)} are installed. Ask which one the players use, then put it into server.cfg: "
                       f'setr {ident}:{kind} "{usable[0]}"')
    return {"found": found, **({"ask": ask} if ask else {})}


def is_read(name: str) -> bool:
    return name in data()["resources"]


def _row(name: str, r: dict, c: dict, long: bool) -> dict:
    out = {"resource": name, "side": c["side"], "call": c["call"]}
    for k in ("fields", "returns", "note") if long else ("returns",):
        if c.get(k):
            out[k] = c[k]
    if (c.get("trust") or r["trust"]) == "ask":
        out["trust"] = "ask the owner first: incomplete, or different between versions"
    return out


def _in_text(text: str) -> list[str]:
    """Scripts named in the text; `lb phone` means lb-phone. esx_notify has to be spelled out: `esx notify` asks for the framework's own."""
    found = []
    for low, (name, _) in _names().items():
        loose = re.escape(low) if name in ("esx_notify", "esx_skin", "esx_banking") else r"[ _-]?".join(map(re.escape, re.split(r"[_-]", low)))
        if re.search(rf"(?<![\w-]){loose}(?![\w-])", text, re.I):
            found.append(name)
    return found


def _best_jobs(question: str, kind: str | None = None, own: set[str] | None = None) -> list[str]:
    """Jobs that fit the words, the best ones only."""
    from .fwapi import words
    want = set(words(question))
    rows = []
    for job, j in data()["jobs"].items():
        if kind and not job.startswith(kind + ".") or own is not None and job not in own:
            continue
        bag, title = set(words(j["words"])), set(words(j["title"]))
        hit = len(want & bag) + 0.5 * len(want & title)
        if hit:
            rows.append((hit, job))
    rows.sort(key=lambda r: -r[0])
    return [job for score, job in rows if score == rows[0][0]]


def _kind_of(text: str) -> str | None:
    low = text.lower()
    for kind, rx in (("mdt", r"\bmdt\b|police (computer|tablet)"), ("housing", r"\b(hous|apartment)"), ("fuel", r"fuel|gas tank"),
                     ("phone", r"\b(phone|sms|e-?mail|mail)"), ("clothing", r"cloth|wardrobe|outfit|appearance|\bskin\b"),
                     ("dispatch", r"dispatch|911|alert|police|cops?\b|\bems\b"), ("clock", r"weather|clock|\btime\b|\bhour")):
        if re.search(rx, low):
            return kind
    return None


def answer(text: str, side: str | None = None) -> dict | None:
    """What `api` prints when the question is about such a script, about vRP or about RedM, else None."""
    from . import guides, survey
    from .fwapi import index
    if survey.REDM_WORDS.search(text):
        return {"ok": False, "note": survey.REDM}
    if re.search(r"\bvrp(ex)?\b", text, re.I):
        return {"note": "every vRP base differs: these are the names of the two families, the truth is the vrp folder of that server",
                **guides.section("vrp", "Two families"), "next": "fivemforge survey <server>"}
    named = [n for n in _in_text(text) if n not in index()]
    if named:
        return _of_named(named, text, side)
    if not OURS.search(text) or any(re.search(rf"(?<![\w-]){re.escape(r)}(?![\w-])", text, re.I) for r in index()):
        return None
    kind = _kind_of(text)
    jobs = _best_jobs(text, kind) if kind else []
    if not jobs:
        return None
    job, d = jobs[0], data()
    rows = [_row(n, r, c, long=False) for n, r in d["resources"].items() for c in r["calls"] if c["job"] == job and (not side or side in c["side"])]
    out = {"what": d["jobs"][job]["title"], "answer": rows, "rule": RULE}
    if kind in d["not_read"]:
        out["not_read"] = f"{', '.join(d['not_read'][kind])}: open the vendor's documentation of the installed version"
    others = [j for j in d["jobs"] if j.startswith(kind + ".") and j != job]
    if others:
        out["related"] = [d["jobs"][j]["title"] for j in others]
    out["fields"] = f"fivemforge api {rows[0]['resource'] if rows else kind}"
    if d["jobs"][job].get("module"):  # a finished recipe does it for every script of the kind
        out["next"] = f"fivemforge add {d['jobs'][job]['module']} <resource>"
    elif d["kinds"][kind]["bridge"]:
        out["next"] = f"fivemforge recipe bridge --set contracts={kind} --into <resource>"
    return out


def _of_named(names: list[str], text: str, side: str | None) -> dict:
    d, out = data(), {}
    question = text
    for n in names:
        question = re.sub(r"[ _-]?".join(map(re.escape, re.split(r"[_-]", n))), " ", question, flags=re.I)
    unread = [n for n in names if not is_read(n)]
    rows = []
    for n in names:
        if n in unread:
            continue
        r = d["resources"][n]
        calls = [c for c in r["calls"] if not side or side in c["side"]] or r["calls"]
        best = _best_jobs(question, own={c["job"] for c in calls})
        rows += [_row(n, r, c, long=True) for c in calls if not best or c["job"] in best]
        out.setdefault("source", {})[n] = f"{r['source']}, {r['date']}" + (", paid script" if r.get("paid") else "")
        if r.get("note"):
            out.setdefault("note", {})[n] = r["note"]
    if rows:
        out = {"answer": rows, **out}
    if unread:
        kind = known(unread[0])[1]
        out.update({**({} if rows else {"ok": False}), "not_read": f"the calls of {', '.join(unread)} are not recorded: read the documentation of the installed "
                    "version or the exports in its folder, and ask the owner; do not guess"})
        if not rows:
            out["next"] = f'fivemforge survey <server> --resource {unread[0]}'
            out["same_kind"] = [n for n, r in d["resources"].items() if r["kind"] == kind]
    return out


def also(op_ids: list[str]) -> dict[str, str]:
    """{script: "side: call"} of the scripts that do the same job as these framework operations."""
    want = {j for i in op_ids for j in ALSO.get(i, [])[:1]}
    from .fwapi import index
    return {n: f"{c['side']}: {c['call']}" for n, r in data()["resources"].items() if n not in index() for c in r["calls"] if c["job"] in want}
