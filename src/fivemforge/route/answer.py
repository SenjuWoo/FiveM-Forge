"""What `plan` prints: the steps when it is sure, three to five ways to choose from when it is not, a question when no thing was named, and
the truth with the nearest thing that works when the forge has no tool for a wish.

    kind    do       route, title, steps, watch, done, next
            choose   choose: [{if, next}]; `route` is only the likeliest
            ask      question, choose: [{if, next}]
            gap      note, choose: [{if, next}], by_hand
"""
from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

from ..server import is_server
from ..util import ForgeError, config, shell_word
from . import cards, names
from .decide import decide
from .jobs import jobs, several, stage
from .lookups import lookups
from .ranking import meant

ALSO = 4        # titles of other routes behind an answer
WEAK = 0.60     # a best route below this is a guess
# What stands in a command for something only the person knows.
SLOTS = {"<server>": "the folder of the server, the one that holds resources/; no server yet: leave this step out",
         "<resource>": "the folder of the script or pack this is about; after `new` it is the `path` of its answer",
         "<name>": "a name of your own: small letters, digits, _"}
# (when, the command) for a request that names no thing.
BROKEN = [("a line is red in the console or in F8", 'fivemforge explain "<the line>"'),
          ("a script does not do what it should, without an error", "fivemforge plan --route does-nothing"),
          ("the game or the server closes", "fivemforge plan --route game-crash"),
          ("a car, a map or a piece of clothing is missing or looks wrong", "fivemforge plan --route asset-fix"),
          ("nobody can join, or loading never ends", "fivemforge plan --route stuck-joining")]
PUTS = {"add-shop-vehicle", "add-item", "add-job", "vehicle-new"}
# "the admin menu", "the garage app with a picture"; not "the crafting recipe for it" or "the shop that sells it", which have to be made
PLACE = re.compile(r"(?i)^(?:(?:and|also|in|into|to|on|for)\s+)*(?:the|our|my)\s+(?!.*\b(?:new|(?<!our )own|custom|another|second|extra)\b)(?:[\w-]+\s+){0,3}"
                   r"(?:menu|panel|app|list|dealer|dealership|phone|tablet|catalogue?)(?:\s+with\s+(?:an?|its|the)\s+(?:[\w-]+\s+)?(?:picture|image|photo|preview|icon))?\W*$")
WANTED = [("something people do: a job, a shop, a robbery, a mission", "fivemforge plan --menu scripts"),
          ("a building or a room", "fivemforge plan --menu interiors"),
          ("a car", "fivemforge plan --menu vehicles"),
          ("a menu, a HUD or another page", "fivemforge plan --menu screens"),
          ("a whole server", "fivemforge plan --menu start")]


def answer(text: str, every: bool = False) -> dict:
    d = decide(text)
    ranked, u = d["ranked"], d["understood"]
    out = {"request": text, **_understood(u, bool(ranked and ranked[0][0] >= WEAK)), "kind": d["kind"]}
    if facts := lookups(text):
        out["lookup"] = facts
    if d["kind"] == "ask":
        return out | _question(u)
    top = ranked[0][1]
    if d["kind"] == "gap":
        return out | gap(top, u)
    out |= steps(top, u) if d["kind"] == "do" else _choice(d)
    offered = d["offered"] if d["kind"] == "choose" else [top["id"]]
    if every:
        others = [it for _, it in ranked if it["id"] not in offered]
    else:
        near = 0.55 * ranked[0][0] if d["kind"] == "do" else 9
        others = _several(text, top, u, out, [it for s, it in ranked[1:] if s > near][:ALSO])
    if others := {it["id"]: it["title"] for it in others if not it.get("gap")}:
        out["also_fits"] = others
    return out


def _choice(d: dict) -> dict:
    lines = [_line(_route(i), d["understood"]) for i in d["offered"]]
    likely = next((i for i in d["offered"] if not _route(i).get("gap")), "")
    return {"note": "several ways fit: take the line that says what is wanted; when none does, ask the person or say it in other words",
            "route": likely, "choose": lines, "next": lines[0]["next"], "weak": d["ranked"][0][0] < WEAK}


def _several(text: str, top: dict, u: dict, out: dict, others: list[dict]) -> list[dict]:
    """The other jobs of a request that asks for more than one thing."""
    more = several(text, top)
    if top["id"] in PUTS:       # "into the admin menu and the garage app": places this server has, no wish for new ones
        ours = [part for part, _ in more if PLACE.match(part)]
        more = [m for m in more if m[0] not in ours]
        if ours:
            out["also_there"] = {"for": ours, "how": "use what the server has: `fivemforge missing` among the steps names the files"}
            others = []
    if more:
        ids = [top["id"], *(it["id"] for _, it in more)]
        out["also_needs"] = [{"for": part, "route": it["id"], "title": it["title"], "next": command(it, u)} for part, it in more]
        out["order_of_work"] = sorted(ids, key=lambda i: stage(i, ids))
        others = [it for it in others if it["id"] not in ids]
    if lost := jobs(text)[1]:
        out["no_route_for"] = lost[:4]
    return others


def steps(route: dict, u: dict) -> dict:
    """One route with all it says, the names of the request in the places its commands keep for them."""
    out = {"route": route["id"], "title": route["title"]}
    out |= {k: _fill(route[k], u) for k in ("ask", "steps", "guides", "watch", "done") if route.get(k)}
    runs = [s["run"] for s in out["steps"] if s.get("run")]
    if places := {k: v for k, v in SLOTS.items() if any(k in r for r in runs)}:
        out["fill_in"] = places
    out["next"] = runs[0] if runs else f"fivemforge guide {out['guides'][0]}" if out.get("guides") else "fivemforge plan --menu"
    return out


def gap(row: dict, u: dict) -> dict:
    near = [_line(it, u) for i in row["nearest"] if (it := _route(i))]
    return {"gap": row["title"], "note": row["say"], "choose": near, **({"by_hand": row["by_hand"]} if row["by_hand"] else {}),
            "next": near[0]["next"] if near else "fivemforge plan --menu"}


def by_id(route: str, text: str) -> dict:
    """`plan --route <id> [words of the request]`."""
    it, u = _route(route), meant(text)
    if not it:
        near = difflib.get_close_matches(route, [x["id"] for x in cards.wishes()], 3, 0.5)
        raise ForgeError(f"no route {route!r}", f"closest: {', '.join(near)}" if near else "the menu lists them",
                         next=f"fivemforge plan --route {near[0]}" if near else "fivemforge plan --menu")
    return {**_understood(u, True), "kind": "gap" if it.get("gap") else "do", **(gap(it, u) if it.get("gap") else steps(it, u))}


def menu(area: str) -> dict:
    """All there is, in two steps: the areas, then the routes of one."""
    known = cards.areas()
    if not area:
        return {"areas": {k: a["title"] for k, a in known.items()}, "next": "fivemforge plan --menu <area>"}
    word = area.lower().strip()
    key = word if word in known else next(iter(difflib.get_close_matches(word, known, 1, 0.7)), "")
    key = key or next((k for k, a in known.items() if word.rstrip("s") in a["title"].lower()), "")
    if not key:
        raise ForgeError(f"no area {area!r}", f"areas: {', '.join(known)}", next=f"fivemforge plan {shell_word(area)}")
    return {"area": key, "title": known[key]["title"], "routes": {i: cards.cards()[i]["if"] for i in known[key]["routes"]},
            "next": "fivemforge plan --route <one of them>"}


def command(route: dict, u: dict) -> str:
    """The command that opens a route, with what of the request its steps need: the framework, a car, a weapon."""
    keep = [f for f in u["framework"] if f != "standalone"][:1] + list(u["names"].values())
    return " ".join(["fivemforge plan --route", route["id"], *keep])


def _line(route: dict, u: dict) -> dict:
    return {"if": cards.cards()[route["id"]]["if"], "next": command(route, u)}


def _route(name: str) -> dict:
    return next((it for it in cards.wishes() if it["id"] == name), {})


def _understood(u: dict, sure: bool) -> dict:
    said = {"framework": " and ".join(u["framework"]), "edition": u["edition"], "read_as": u["corrected"], "names": u["names"],
            "language": u["language"] if u["language"] != "en" else "", "unknown_words": [] if sure else u["unknown"][:6]}
    return {"understood": said} if (said := {k: v for k, v in said.items() if v}) else {}


def _question(u: dict) -> dict:
    if u["fix"]:
        return {"question": "What exactly is wrong, and where?", "choose": [{"if": a, "next": b} for a, b in BROKEN], "next": BROKEN[0][1]}
    out = {"question": "What is it about, and what should happen?", "note": "name the thing (car, interior, script, menu) and what should happen, one wish per call",
           "choose": [{"if": a, "next": b} for a, b in WANTED], "next": "fivemforge plan --menu"}
    return out if u["words"] or not u["unknown"] else {"ok": False, **out, "note": f"none of these words is known here; {out['note']}"}


def _here() -> str:
    """The server one works in: this folder or one above it, which may be a resources folder alone. Else the one started last, unless it is a test server."""
    here = Path.cwd().resolve()
    up = (here, *here.parents[:-1])
    if found := next((d for d in up if is_server(d)), None) or next((d for d in up if next(d.glob("[[]*[]]/*/fxmanifest.lua"), None)), None):
        return str(found)
    last = config().get("server") or ""
    return "" if last and (Path(last) / ".forge-devcopy").is_file() else last


def _fill(value, u: dict):
    """What the request names, in place of `<framework>`, `<model>` and `<WEAPON_X>`, and the server that is set in the config."""
    fw = [f for f in u["framework"] if f != "standalone"]
    text = json.dumps(value, ensure_ascii=False)
    if len(fw) == 1:
        text = text.replace("<framework>", fw[0])
    if server := _here():
        text = text.replace("<server>", json.dumps(shell_word(server), ensure_ascii=False)[1:-1])
    return json.loads(names.fill(text, u["names"]))
