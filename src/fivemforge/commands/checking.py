"""check: static rules over resources."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .. import frameworks, lint, reload, simbuild, simrun, survey
from ..assets import quoted
from ..registry import arg, command
from ..resources import locate
from ..util import ForgeError, fitting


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


@command("check", "Find what will not work, is exploitable or will bite later: scripts, manifest, streamed files, metas", "code",
         args=[arg("path", nargs="?", default=".", help="resource, resources folder or server folder; a file shows only its own findings"),
               arg("--edition", choices=["legacy", "enhanced", "both"], default="legacy", help="which FiveM the resource must run on (default legacy)"),
               arg("--level", choices=list(lint.LEVELS), default="info", help="hide findings below this level"),
               arg("--rule", action="append", default=[], metavar="ID", help="only this rule; repeat it"),
               arg("--explain", metavar="ID", help="what a rule means and why it matters; STATE lists all rules that begin with STATE-"),
               arg("--rules", action="store_true", help="list every rule"),
               arg("--limit", type=int, metavar="N", help="lines to print (default: up to 40, as many as fit into 8 KB)"),
               arg("--full", action="store_true", help="every finding on a line of its own, all of them; else equal ones share a line with a count"),
               arg("--strict", action="store_true", help="warnings fail too")],
         examples=["fivemforge check resources/[local]/shop", "fivemforge check . --edition both", "fivemforge check --explain SYNTAX"],
         notes='Exit 1 on errors. Silence one place with `-- forge: ignore RULE`, a resource with .fivemforge.json {"ignore": ["RULE"]}. '
               'In a server, .fivemforge.json {"server": {"third_party": ["[ox]"]}} names folders with code of others.')
def check(a) -> dict:
    lint.load()
    if a.rules:
        return {"rules": {level: [r for r in sorted(lint.RULES) if lint.RULES[r].level == level] for level in lint.LEVELS}, "next": "fivemforge check --explain <rule, or its first word>"}
    if a.explain:
        r = lint.RULES.get(a.explain.upper())
        family = {k: f"{v.level}: {v.summary}" for k, v in sorted(lint.RULES.items()) if k.startswith(a.explain.upper() + "-")}
        if family and not r:
            return {"rules": family}
        if not r:
            raise ForgeError(f"no rule {a.explain!r}", "fivemforge check --rules", next="fivemforge check --rules")
        return {"rule": r.id, "level": r.level, "summary": r.summary, "why": r.why}
    wanted = {x.upper() for x in a.rule}
    if wanted - set(lint.RULES):
        raise ForgeError(f"no rule {', '.join(sorted(wanted - set(lint.RULES)))}", "fivemforge check --rules", next="fivemforge check --rules")
    if a.limit is not None and a.limit < 0:
        raise ForgeError(f"--limit {a.limit}: a number of lines is needed", "--limit 0 prints the counts only, --full everything")
    path, only = Path(a.path), ""
    if path.is_file():
        home = next((d for d in path.resolve().parents if (d / "fxmanifest.lua").is_file() or (d / "__resource.lua").is_file()), None)
        if not home:
            raise ForgeError(f"{path.name} belongs to no resource: there is no fxmanifest.lua above it", "give a resource folder",
                             next="fivemforge new --list")
        path, only = home, path.resolve().relative_to(home).as_posix()
    root, found = locate(str(path))
    search = [d for d in (root, *root.parents) if d.name == "resources"][:1]
    everything, missing = simrun.with_dependencies(found, search + frameworks.library_dirs(None), [])
    rep = lint.run(found, everything, a.edition, root)
    redm = survey.redm(found)
    rep.findings = [f for f in rep.findings if f["resource"] not in redm or not survey.GTA_ONLY.match(f["rule"])]
    rows = [f for f in rep.findings if lint.LEVELS.index(f["level"]) <= lint.LEVELS.index(a.level) and (not wanted or f["rule"] in wanted)
            and (not only or (f["file"] or "fxmanifest.lua") == only)]
    n = Counter(f["level"] for f in rows)
    out = {"ok": not n["error"] and not (a.strict and n["warning"]), **({"file": only} if only else {}), "resources": len(found),
           "errors": n["error"], "warnings": n["warning"], "infos": n["info"]}
    lines = [{"rule": f["rule"], "level": f["level"],
              "at": (f"{f['resource']}/" if len(found) > 1 else "") + (f["file"] or "fxmanifest.lua") + (f":{f['line']}" if f["line"] else ""),
              "message": f["message"], **({"fix": f["fix"]} if f.get("fix") else {})} for f in rows]
    if not a.full:
        lines = together(lines, len(found) > 1)
    count = len(lines) if a.full and a.limit is None else fitting(lines, a.limit, 40)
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
        look = f"fivemforge check {quoted(str(faulty[0]))} --level error" if faulty else "fivemforge check <its folder>"
        out["third_party"] = {**{f"{k}s": n for k, n in sorted(rep.third_party.items())}, **({"errors_in": [p.name for p in faulty[:8]]} if faulty else {}),
                              "note": f"found in code of others and not listed: `{look}` shows it"}
    if missing:
        out["dependencies_not_found"] = missing
    if redm:
        out["redm"] = survey.REDM if len(found) == 1 else {"resources": redm[:20], "note": survey.REDM}
    needs = reload.of(found[0], a.edition) if len(found) == 1 else reload.of_many(found, a.edition)
    if needs:
        out["after_a_change"] = needs
    if not simbuild.probe().get("ready"):
        out["note"] = "syntax was checked by the built-in parser; `fivemforge setup sim` adds FiveM's own compiler"
    if out["ok"]:
        specs = any(f.endswith("_spec.lua") for r in found for f in r.files)
        code = any(r.scripts(side) for r in found for side in ("server", "client"))
        out["next"] = f"fivemforge {'test' if specs else 'boot' if code else 'asset check'} {quoted(str(path) if only else a.path)}"
    return out
