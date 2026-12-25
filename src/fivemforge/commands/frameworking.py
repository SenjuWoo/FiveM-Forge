"""api and port: what a framework calls things, and moving a resource from one framework to another."""

from __future__ import annotations

import difflib
import json
import shutil
from argparse import Namespace
from pathlib import Path

from .. import frameworks, fwapi, fwindex, fwport, simrun
from ..registry import arg, command
from ..resources import Resource, locate
from ..server import startup
from ..util import ForgeError, read_text, write_bytes, write_text
from .checking import check
from .testing import boot, test


@command(
    "api",
    "The exact framework call, event or export for a job, with signature and source line",
    "look up",
    args=[
        arg("words", nargs="*", help="what you want to do, or a name such as ox_inventory AddItem"),
        arg(
            "--fw",
            action="append",
            type=lambda v: fwapi.ALIASES.get(v.lower(), v),
            choices=fwapi.FW,
            help="only this framework, qbcore and qbox too (repeatable)",
        ),
        arg("--side", choices=["client", "server"], help="only this side"),
        arg("--kind", choices=["export", "function", "method", "event", "callback", "hook", "convar"], help="only this kind"),
        arg("--limit", type=int, default=8, help="rows of a name search"),
        arg("--rebuild", action="store_true", help="read the installed framework sources again and write the index"),
    ],
    examples=[
        'fivemforge api "remove money on qbox"',
        "fivemforge api ox_inventory AddItem",
        'fivemforge api "what replaces QBCore.Functions.GetPlayer on qbox"',
        'fivemforge api "which event means the player is loaded"',
    ],
    notes="esx, qb, qbx (Qbox), ox (ox_core), nd (ND_Core). A resource name alone lists what it offers.",
)
def api(a) -> dict:
    if a.rebuild:
        data = fwindex.build()
        fwindex.save(data)
        return {
            "written": "knowledge/frameworks/index.json",
            "resources": {n: f"{r['version']} @ {r['pin']}: {len(r['rows'])} rows" for n, r in data["resources"].items()},
        }
    return fwapi.answer(" ".join(a.words), a.fw, a.side, a.kind, a.limit)


ITEMS = {
    "esx": "the items table of the database, or ox_inventory/data/items.lua when that runs",
    "qb": "qb-core/shared/items.lua",
    "qbx": "ox_inventory/data/items.lua",
    "ox": "ox_inventory/data/items.lua",
    "own": "ox_inventory/data/items.lua",
}


def _calls(path: Path | None, name: str, old: Resource, source: str) -> tuple[dict | None, dict | None]:
    """(the map of --map, the answer when the file was just written). A map holds what the script uses, each as a call of the forge's own core."""
    if not path:
        return None, None
    if path.is_file():
        try:
            given = {k: v for k, v in json.loads(read_text(path)).items() if not k.startswith("_")}
        except (ValueError, AttributeError) as e:
            raise ForgeError(f"{path.name} is not a JSON object: {e}", "delete it and run the command again: it is written anew")
        known = {o["id"] for o in fwport.data()["ops"]} | {f"event.{e['id']}.{e['side']}" for e in fwport.data()["events"]}
        if odd := sorted(set(given) - known):
            near = difflib.get_close_matches(odd[0], known, 3) or sorted(known)[:12]
            raise ForgeError(f"{path.name}: the forge has no operation {', '.join(odd[:6])}", f"meant was perhaps: {', '.join(near)}")
        return given, None
    to, rows = fwport.data()["frameworks"]["own"], {}
    for x in sorted(fwport.port(old, source, "own").used):
        out = to["heard"].get(x[6:]) if x.startswith("event.") else fwport.call_of(x, "own")
        if out is None or "<core>" in str(out) or x.startswith(("player.", "data.", "job.", "item.")):
            rows[x] = json.loads(json.dumps(out).replace("<core>", name))
    rows = {"_": "the calls of your core: fivemforge guide custom-framework#moving-scripts-to-it", **rows}
    write_text(path, "{\n" + ",\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in rows.items()) + "\n}\n")
    return None, {
        "map": path.as_posix(),
        "operations": len(rows),
        "note": "every line shows the call of a core made with `new framework`. Write the calls of your core "
        "in their place; null leaves a place to you, with its line",
        "next": "edit the map, then run the same command again",
    }


@command(
    "port",
    "Move a resource to another framework: rewrites calls with an exact equivalent, lists the rest, then checks and starts it",
    "code",
    args=[
        arg("path", help="the resource; it is not changed"),
        arg("--to", required=True, choices=list(fwport.NAMES), help="framework to move to"),
        arg("--from", dest="source", choices=["esx", "qbcore", "qbox"], help="framework it uses now (default: found out from the code)"),
        arg("--out", metavar="DIR", help="folder that gets the new resource (default port-<framework>)"),
        arg("--core", metavar="NAME", default="core", help="--to own: the resource of the core made with `new framework` (default core)"),
        arg(
            "--map",
            metavar="FILE",
            help="--to own: JSON with the calls of a core the forge did not make; a file that is not there is written, to be filled in",
        ),
        arg("--force", action="store_true", help="write over an earlier port"),
        arg("--limit", type=int, default=15, metavar="N", help="kinds of leftover to print (default 15)"),
    ],
    examples=[
        "fivemforge port resources/[qb]/qb-bakery --to qbox",
        "fivemforge port esx_fishing --to qbox --out resources/[local]",
        "fivemforge port esx_fishing --to own --core mycore --out resources/[local]",
        "fivemforge port esx_fishing --to own --map calls.json",
    ],
    notes="Places left by hand are listed with their line in the new files and what to write there. SQL is never rewritten. "
    "Exit 1 while something is left. A resource for several frameworks at once: fivemforge new bridge.",
)
def port(a) -> dict:
    root, found = locate(a.path)
    if len(found) != 1:
        raise ForgeError(
            f"{len(found)} resources under {a.path}", "port one resource at a time", next=f'fivemforge port "{found[0].path.as_posix()}" --to {a.to}'
        )
    old, to = found[0], fwport.NAMES[a.to]
    source = fwport.NAMES[a.source] if a.source else fwport.detect(old, to)
    if source == to:
        raise ForgeError(
            f"{old.name} is already written for {a.to}",
            "choose another --to, or --from when it mixes frameworks",
            next=f'fivemforge check "{a.path}"',
        )
    dest = (Path(a.out) if a.out else Path(f"port-{a.to}")) / old.name
    if dest.resolve().is_relative_to(old.path.resolve()):
        raise ForgeError(f"{dest.as_posix()} lies inside the resource itself", "choose a folder outside of it with --out")
    if dest.exists() and any(dest.iterdir()) and not a.force:
        raise ForgeError(
            f"{dest.as_posix()} exists",
            "--force writes over it; what you changed there by hand is lost",
            next=f'fivemforge port "{a.path}" --to {a.to} --out <other folder>',
        )
    if a.map and to != "own":
        raise ForgeError("--map belongs to --to own", f"for {a.to} the forge has the calls itself")
    calls, answer = _calls(Path(a.map) if a.map else None, a.core, old, source)
    if answer:
        return answer
    result = fwport.port(old, source, to, a.core, calls)
    shutil.copytree(old.path, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "node_modules"))
    for rel, content in result.files.items():
        write_bytes(dest / rel, content)
    cli = {v: k for k, v in fwport.NAMES.items()}
    rows: dict = {}  # the same advice once, with all its places
    for h in result.by_hand:
        rows.setdefault((h["what"], h["do"]), []).append(h["at"])
    shown = list(rows.items())[: a.limit]
    out = {
        "ok": not result.by_hand,
        "from": cli[source],
        "to": a.to,
        "written": dest.as_posix(),
        "files_changed": sorted(result.files),
        "converted": sum(result.converted.values()),
        "left": len(result.by_hand),
        "by_hand": [
            {"at": at[0] if len(at) == 1 else at[:6] + [f"+{len(at) - 6}"] * (len(at) > 6), "what": what, "do": do} for (what, do), at in shown
        ],
    }
    if len(rows) > a.limit:
        out["not_shown"] = f"{len(rows) - a.limit} more kinds of call: --limit {len(rows)}"
    if any("listed under `tables`" in h["do"] for h in result.by_hand):
        out["tables"] = fwport.data()["frameworks"][to]["sql"]
    if result.notes:
        out["read"] = [{"at": at[:6], "note": note} for note, at in result.notes.items()]
    if any(k.startswith("item.") for k in result.converted):
        out["items"] = {"names": sorted(result.items)[:20], "note": f"every item the script uses must exist in {ITEMS[to]}"}
    if result.kept:
        out["kept"] = {
            "calls": dict(result.kept.most_common(12)),
            "note": "Qbox answers these through its QBCore bridge; they work, new code should not use them",
        }
    out.update(_prove(dest, a.to))
    out["ok"] = out["ok"] and out["check"].get("ok", False) and out.get("boot", {}).get("ok", True) and out.get("test", {}).get("ok", True)
    if result.by_hand:
        out["next"] = f'edit the places under by_hand, then: fivemforge check "{dest.as_posix()}"'
    elif not out["ok"]:
        out["next"] = f'fivemforge check "{dest.as_posix()}"'
    return out


def _prove(dest: Path, framework: str) -> dict:
    """check, boot and the resource's own specs on the new framework."""
    path, out = dest.as_posix(), {}
    rep = check(Namespace(path=path, edition="legacy", level="warning", rule=[], explain=None, rules=False, limit=8, full=False, strict=False))
    out["check"] = {k: rep[k] for k in ("ok", "errors", "warnings", "findings") if rep.get(k) or k == "ok"}
    if framework == "own":
        if not startup.server_of(dest):
            out["boot"] = {
                "ok": True,
                "skipped": "the core is not here: with --out inside resources/ of its server the copy is started and tested too",
            }
            return out
        framework = None
    elif not frameworks.probe(framework).get("ready"):
        out["boot"] = {"ok": True, "skipped": f"{framework} is not installed here", "next": f"fivemforge setup {framework}"}
        return out
    run = {"path": path, "framework": framework, "lib": [], "timeout": 300}
    rep = boot(Namespace(players=1, seconds=10, run=[], log=0, **run))
    out["boot"] = {k: rep[k] for k in ("ok", "dependencies_not_found", "next") if rep.get(k) or k == "ok"}
    if rep.get("errors"):
        out["boot"]["errors"] = [e["message"][:200] for e in rep["errors"][:4]]
    if simrun.spec_files([dest]):
        rep = test(Namespace(filter=None, coverage=False, all=False, **run))
        out["test"] = {k: rep[k] for k in ("ok", "passed", "failed", "load_errors") if rep.get(k) or k in ("ok", "passed")}
        if rep.get("failures"):
            out["test"]["failures"] = [
                {"name": f["name"], "at": ":".join(str(f[k]) for k in ("file", "line") if f.get(k)), "message": f["message"][:160]} for f in rep["failures"][:4]
            ]
            if framework is None:
                out["test"]["note"] = "p:setJob counts the grades of this core, from 1: a spec written for ESX, QBCore or Qbox needs one more"
    return out
