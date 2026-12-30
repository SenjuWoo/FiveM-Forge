"""check: static rules over resources, as a list or one finding at a time, and the repairs that go with them."""
from __future__ import annotations

import re
from argparse import Namespace
from collections import Counter
from pathlib import Path

from .. import lint, reload, simbuild, survey
from ..assets import quoted
from ..lint import rank
from ..observed import driven
from ..registry import arg, command
from ..repair import Session, Undo
from ..util import ForgeError, fitting
from ..verdict import Look, card, foreign, place, row

SCRIPT = re.compile(r"\.(?:lua|[cm]?[jt]sx?|html?|css|vue|svelte|cs|py|sql)(?::\d+)?$", re.I)
MANIFEST = re.compile(r"(?:^|/)(?:fxmanifest|__resource)\.lua(?::\d+)?$")
NAMES = re.compile(r"'[^']*'|\S*[\w)\]]\.\w{2,5}\b(?!\()|\d[\d.,]*")


def together(lines: list[dict], many: bool) -> list[dict]:
    """Three or more findings that say the same become one, with their number and the next places. Addresses count as the same when the host is;
    for files that are no scripts, and for lines of a manifest, findings of one resource that differ in names and numbers only do too."""
    def text(f):
        return re.sub(r"(?:https?:)?//([\w.-]+)\S*", r"\1", f["message"])

    alike = Counter((f["rule"], f["level"], text(f)) for f in lines)

    def says(f):
        exact = f["rule"], f["level"], text(f)
        if alike[exact] > 2 or SCRIPT.search(f["at"]) and not MANIFEST.search(f["at"]):
            return exact
        return *exact[:2], NAMES.sub("*", exact[2]), NAMES.sub("*", f.get("fix", "")), f["at"].split("/", 1)[0] if many else ""

    def place(x, first):
        """Where, and in a manifest which name, because the line says less than the file."""
        names = [n for n in NAMES.findall(x["message"]) if n not in first["message"]]
        return f"{x['at']} {names[0]}" if names and MANIFEST.search(x["at"]) else x["at"]
    groups: dict[tuple, list[dict]] = {}
    for f in lines:
        groups.setdefault(says(f), []).append(f)
    out = []
    for f in lines:
        same = groups[says(f)]
        if len(same) < 3:
            out.append(f)
        elif f is same[0]:
            resources = len({x["at"].split("/", 1)[0] for x in same}) if many else 1
            out.append(
                {
                    "rule": f["rule"],
                    "level": f["level"],
                    "count": len(same),
                    **({"resources": resources} if resources > 1 else {}),
                    "at": f["at"],
                    "also": [place(x, f) for x in same[1:4]] + ([f"{len(same) - 4} more"] if len(same) > 4 else []),
                    "message": says(f)[2] if len(says(f)) == 3 else f["message"],
                    **({"fix": f["fix"]} if "fix" in f else {}),
                }
            )
    return out


FIRST = 5  # findings of the default answer: enough to start, few enough to be read


LEFT_OUT = {"path": ".", "next": False, "run": False, "apply": None, "dry": False, "undo": False, "edition": "legacy", "level": None, "rule": [], "explain": None,
            "rules": False, "limit": None, "full": False, "strict": False, "third_party": False, "force": False, "policy": False, "pictures": None}


@command("check", "Find what will not work, is exploitable or will bite later: scripts, manifest, streamed files, metas. Repairs it too", "code",
         args=[arg("path", nargs="?", default=".", help="resource, resources folder or server folder; a file shows only its own findings"),
               arg("--next", action="store_true", help="only the one finding to repair now, complete with the lines to change"),
               arg("--run", action="store_true", help="also run it without the game: every event, callback, command, key, menu and place is used, by a player and by a cheater"),
               arg("--apply", nargs="*", metavar="ID", help="put repairs into the files: without an id all safe ones, with ids exactly those, ID:2 takes the second of the ways in `choose`; checked again afterwards, and taken back when they break something"),
               arg("--dry", action="store_true", help="with --apply: show what would change and write nothing"),
               arg("--undo", action="store_true", help="bring back the files as they were before the last --apply"),
               arg("--edition", choices=["legacy", "enhanced", "both"], default="legacy", help="which FiveM the resource must run on (default legacy)"),
               arg("--level", choices=list(lint.LEVELS), help="hide findings below this level (default info; warning for --next)"),
               arg("--rule", action="append", default=[], metavar="ID", help="only this rule; repeat it"),
               arg("--policy", action="store_true", help="what the rules of the platform say about it: paid chance, selling money, music, brands, names, escrow; advice with clause, date and link"),
               arg("--pictures", metavar="DIR", help="with --policy: all pictures and textures on sheets, to look for logos"),
               arg("--explain", metavar="ID", help="what a rule means and why it matters; STATE lists all rules that begin with STATE-"),
               arg("--rules", action="store_true", help="list every rule"),
               arg("--limit", type=int, metavar="N", help=f"findings to print (default: the first {FIRST}, the rest is counted)"),
               arg("--full", action="store_true", help="every finding on a line of its own, all of them; else equal ones share a line with a count"),
               arg("--strict", action="store_true", help="warnings fail too"),
               arg("--third-party", action="store_true", help="with --apply: also known resources of others (their next update removes the repair)"),
               arg("--force", action="store_true", help="with --undo: also files that were changed since the repair")],
         examples=["fivemforge check resources/[local]/shop", "fivemforge check shop --next", "fivemforge check shop --run", "fivemforge check shop --apply", "fivemforge check shop --undo",
                   "fivemforge check . --edition both", "fivemforge check --explain SYNTAX"],
         notes='Exit 1 on errors. The first finding is the one to repair first. Silence one place with `-- forge: ignore RULE`, a resource with '
               '.fivemforge.json {"ignore": ["RULE"]}. In a server, .fivemforge.json {"server": {"third_party": ["[ox]"]}} names folders with code of others.')
def check(a) -> dict:
    a = Namespace(**{**LEFT_OUT, **vars(a)})  # `port` and others call this from code, with only the options they know
    lint.load()
    if a.rules:
        return {"rules": {level: [r for r in sorted(lint.RULES) if lint.RULES[r].level == level] for level in lint.LEVELS}, "next": "fivemforge check --explain <rule, or its first word>"}
    if a.explain:
        return _explain(a.explain)
    if getattr(a, "policy", False):
        from .. import policy
        return policy.look(a.path, a.full, a.rule, a.pictures)
    wanted = {x.upper() for x in a.rule}
    if wanted - set(lint.RULES):
        raise ForgeError(f"no rule {', '.join(sorted(wanted - set(lint.RULES)))}", "fivemforge check --rules", next="fivemforge check --rules")
    if a.limit is not None and a.limit < 0:
        raise ForgeError(f"--limit {a.limit}: a number of lines is needed", "--limit 0 prints the counts only, --full everything")
    if a.apply and a.path == "." and len(a.apply) == 1 and Path(a.apply[0]).exists():  # `check --apply shop`
        a.path, a.apply = a.apply[0], []
    if a.undo:
        return _undo(a)
    if a.dry and a.apply is None:
        a.apply = []
    look = Look(a.path, a.edition)
    ran: dict = {}
    level = lint.LEVELS.index(a.level or ("warning" if a.next else "info"))

    def rows():
        found = look.run()
        if a.run and not a.dry:
            ran.update(driven(a, look.report, look.found))
            found = look.again()
        return [f for f in found if lint.LEVELS.index(f["level"]) <= level and (not wanted or f["rule"] in wanted) and look.inside(f)]
    if a.apply is not None:
        return _apply(a, look, rows)
    found = rows()
    out = _one(a, look, found) if a.next else _list(a, look, found)
    return {**out, "ran": ran} if a.run else out


def _explain(name: str) -> dict:
    r = lint.RULES.get(name.upper())
    family = {k: f"{v.level}: {v.summary}" for k, v in sorted(lint.RULES.items()) if k.startswith(name.upper() + "-")}
    if family and not r:
        return {"rules": family}
    if not r:
        raise ForgeError(f"no rule {name!r}", "fivemforge check --rules", next="fivemforge check --rules")
    return {"rule": r.id, "level": r.level, "summary": r.summary, "why": r.why}


def _list(a, look: Look, rows: list[dict]) -> dict:
    rep, found = look.report, look.found
    n = Counter(f["level"] for f in rows)
    out = {"ok": not n["error"] and not (a.strict and n["warning"]), "says": rank.in_words(rows), **({"file": look.only} if look.only else {}), "resources": len(found),
           "errors": n["error"], "warnings": n["warning"], "infos": n["info"]}
    many = len(found) > 1
    lines = [{**row(f, many), "_": f} for f in rows]
    if not a.full:
        lines = together(lines, many)
    count = len(lines) if a.full and a.limit is None else min(len(lines), FIRST if a.limit is None else a.limit)
    for x in lines:
        f = x.pop("_", None)
        if f and not a.full:
            x.update(card(look, f) if x in lines[:count] else {})
    if not a.full:
        count = min(count, fitting(lines[:count], a.limit, count, 5500))
    out["findings"] = lines[:count]
    if len(lines) > count:
        rest = Counter()
        for f in lines[count:]:
            rest[f["rule"]] += f.get("count", 1)
        out["not_shown"] = dict(rest.most_common())
        out["more"] = "--rule ID, --level error, --limit N or --full"
    if rep.suppressed:
        out["suppressed"] = rep.suppressed
    if rep.third_party:
        faulty = [r.path for r in found if r.name in rep.third_party_errors]
        see = f"fivemforge check {quoted(str(faulty[0]))} --level error" if faulty else "fivemforge check <its folder>"
        out["third_party"] = {**{f"{k}s": n for k, n in sorted(rep.third_party.items())}, **({"errors_in": [p.name for p in faulty[:8]]} if faulty else {}),
                              "note": f"found in code of others and not listed: `{see}` shows it"}
    if look.missing:
        out["dependencies_not_found"] = look.missing
    if look.redm:
        out["redm"] = survey.REDM if len(found) == 1 else {"resources": look.redm[:20], "note": survey.REDM}
    needs = reload.of(found[0], a.edition) if len(found) == 1 else reload.of_many(found, a.edition)
    if needs:
        out["after_a_change"] = needs
    if not simbuild.probe().get("ready"):
        out["note"] = "syntax was checked by the built-in parser; `fivemforge setup sim` adds FiveM's own compiler"
    out["next"] = _next(a, look, rows)
    return out


def _next(a, look: Look, rows: list[dict]) -> str:
    """The one command to run now."""
    where = quoted(a.path)
    if any(f.get("safe") and look.edit(f) and (a.third_party or not foreign(f)) for f in rows):
        return f"fivemforge check {where} --apply"
    if any(f["level"] != "info" for f in rows):
        return f"fivemforge check {where} --next"
    specs = any(f.endswith("_spec.lua") for r in look.found for f in r.files)
    code = any(r.scripts(side) for r in look.found for side in ("server", "client"))
    target = quoted(str(look.path) if look.only else a.path)
    if not code:
        return f"fivemforge asset check {target}"
    if not a.run:
        return f"fivemforge check {target} --run"
    return f"fivemforge {'test' if specs else 'package'} {target}"


def _one(a, look: Look, rows: list[dict]) -> dict:
    where = quoted(a.path)
    errors = sum(f["level"] == "error" for f in rows)
    if not rows:
        return {"ok": True, "done": True, "says": "nothing left to repair" + ("" if a.level else "; --level info shows remarks"), "next": _next(a, look, rows)}
    f = rows[0]
    out = {"ok": not errors, "done": False, "left": len(rows), "finding": {**row(f, len(look.found) > 1), **card(look, f, lines=True)}}
    if look.edit(f):
        out["do"] = "the edit is exact: `next` puts it into the file and checks again" if f.get("safe") else "read the edit: when it is what you want, `next` puts it into the file"
        out["next"] = f"fivemforge check {where} --apply {f['id']}"
    elif f.get("choose"):
        out["do"] = "somebody has to decide: `choose` lists the ways, `next` takes the first one; or change the file as `fix` says"
        out["next"] = f"fivemforge check {where} --apply {f['id']}:1"
    else:
        out["do"] = "change the file as `fix` says, then run `next`"
        out["next"] = f"fivemforge check {where} --next"
    out["not_a_mistake"] = _silence(f)
    return out


COMMENT = {".lua": "-- {}", ".sql": "-- {}", ".js": "// {}", ".ts": "// {}", ".html": "<!-- {} -->", ".meta": "<!-- {} -->", ".xml": "<!-- {} -->", ".css": "/* {} */",
           ".cfg": "# {}"}


def _silence(f: dict) -> str:
    """How a person says that this one is right as it is, in the language of the file."""
    form = COMMENT.get(Path(f["file"] or "fxmanifest.lua").suffix.lower())
    if form and f["line"]:
        return f"then put  {form.format('forge: ignore ' + f['rule'])}  on the line above it"
    return f"then write  {{\"ignore\": [\"{f['rule']}\"]}}  into the file .fivemforge.json of the resource"


def _apply(a, look: Look, rows) -> dict:
    where = quoted(a.path)
    picked = dict(x.lower().partition(":")[::2] for x in a.apply)
    ids = set(picked)

    def as_picked() -> list[dict]:
        """The findings as they are now, each with the edit of the way that was picked for it."""
        now = rows()
        for f in now:
            n = picked.get(f["id"])
            if n and f.get("choose"):
                if not (n.isdigit() and 0 < int(n) <= len(f["choose"])):
                    raise ForgeError(f"{f['id']} has {len(f['choose'])} ways, and {n!r} is none of them", _ways(f), next=f"fivemforge check {where} --apply {f['id']}:1")
                f["edit"] = f["choose"][int(n) - 1]["edit"]
        return now
    found = as_picked()
    unknown = sorted(ids - {f["id"] for f in found})
    if unknown:
        raise ForgeError(f"no finding {', '.join(unknown)} here now", "the ids are in the answer of `check` and `check --next`; a repaired finding is gone",
                         next=f"fivemforge check {where} --next")
    others = {f["resource"] for f in found if foreign(f)} if not a.third_party else set()

    def wanted(f):
        return (f["id"] in ids if ids else bool(f.get("safe"))) and f["resource"] not in others and look.edit(f) is not None
    chosen = [f for f in found if wanted(f)]
    if len(chosen) < len(ids):
        f = next(f for f in found if f["id"] in ids and f not in chosen)
        if f["resource"] in others:
            raise ForgeError(f"{f['resource']} is code of others: its next update removes the repair", "tell its authors, or repair it here with --third-party",
                             next=f"fivemforge check {where} --apply {f['id']} --third-party")
        if f.get("choose"):
            raise ForgeError(f"{f['id']} ({f['rule']}) can be repaired in {len(f['choose'])} ways: pick one", _ways(f), next=f"fivemforge check {where} --apply {f['id']}:1")
        raise ForgeError(f"{f['id']} ({f['rule']}) has no exact edit: somebody has to decide something", f"change the file yourself: {f.get('fix') or f['message']}",
                         next=f"fivemforge check {where} --next")
    many = len(look.found) > 1
    if a.dry:
        shown = [{**_said(f, many), "edit": look.edit(f)} for f in chosen]
        count = min(len(shown), len(shown) if a.full else fitting(shown, a.limit, 20))
        return {"ok": True, "written": False, "would_repair": len(chosen), "edits": shown[:count], **({"more": f"{len(shown) - count} more: --full"} if len(shown) > count else {}),
                "next": f"fivemforge check {where} --apply{''.join(' ' + x.lower() for x in a.apply)}" if chosen else f"fivemforge check {where} --next"}
    done = Session(look.folders, as_picked, look.known, Undo(look.root))
    left = done.run(found, wanted)
    out = {"ok": not any(f["level"] == "error" for f in left), "applied": len(done.applied), "repairs": [_said(f, many) for f in done.applied[:12]]}
    if len(done.applied) > 12:
        out["more_repairs"] = dict(Counter(f["rule"] for f in done.applied[12:]).most_common())
    if done.taken_back:
        out["taken_back"] = [{**_said(f, many), "because": f"it brought {f['because']['rule']}: {f['because']['message']}"} for f in done.taken_back[:5]]
    if any(f.get("safe") for f in left if f["resource"] in others):
        out["not_touched"] = {"resources": sorted(others)[:10], "why": "code of others: their next update removes a repair; --third-party does it anyway"}
    out["left"] = rank.in_words(left)
    if done.applied:
        out["checked"] = "it was checked and run again without a new error" if a.run else \
            f"the check ran again and found no new error; `fivemforge check {where} --run` also uses it"
        out["undo"] = f"fivemforge check {where} --undo"
    out["next"] = f"fivemforge check {where} --next" if any(f["level"] != "info" for f in left) else _next(a, look, [])
    return out


def _ways(f: dict) -> str:
    return "; ".join(f"{f['id']}:{i} = {c['is']}" for i, c in enumerate(f["choose"], 1))


def _said(f: dict, many: bool) -> dict:
    return {"id": f["id"], "rule": f["rule"], "at": place(f, many), "message": f["message"]}


def _undo(a) -> dict:
    where = quoted(a.path)
    out = Undo(Look(a.path, a.edition).root).back(a.force)
    if out.get("changed_since"):
        return {"ok": False, **out, "why": "these files were changed after the repair and stay as they are; --force brings the old ones back all the same",
                "next": f"fivemforge check {where} --undo --force"}
    return {"ok": True, **out, "next": f"fivemforge check {where}"}
