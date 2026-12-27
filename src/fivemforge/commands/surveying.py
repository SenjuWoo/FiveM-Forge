"""survey: get to know a server or a pack of resources before changing it."""
from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import contracts, projectmap, protection, survey as sv, unknown
from ..lint import Report
from ..leaks import mask
from ..registry import arg, command
from ..resources import locate
from ..server.cfg import SYSTEM_RESOURCES, parse
from ..simrun import beside
from ..util import ForgeError, clip, dumps, fitting


def _cfg(root: Path) -> Path | None:
    for d in (root, root.parent):
        for name in ("server.cfg", "server-data/server.cfg"):
            if (d / name).is_file():
                return d / name
    return None


@command("survey", "Get to know an existing server or an unknown framework: core, start order, tables, settings, routing buckets, clashes", "server",
         args=[arg("path", nargs="?", default=".", help="server folder, resources folder or one resource"),
               arg("--resource", metavar="NAME", help="everything about one resource and its neighbours"),
               arg("--event", metavar="NAME", help="who sends and who handles an event"),
               arg("--table", metavar="NAME", help="who creates, writes and reads a database table, and its columns"),
               arg("--clashes", action="store_true", help="only the clashes, all of them"),
               arg("--cfg", metavar="FILE", help="the server.cfg, when it is somewhere else"),
               arg("--map", metavar="FILE", help="write all of it as a Markdown file for whoever works here next; its notes stay on the next run"),
               arg("--force", action="store_true", help="--map: overwrite a file this command did not write"),
               arg("--full", action="store_true", help="every resource with its facts, every table, export and range")],
         examples=["fivemforge survey C:/server", "fivemforge survey C:/server --resource qb-shops", "fivemforge survey . --event esx:playerLoaded",
                   "fivemforge survey C:/server --map C:/server/MAP.md"],
         notes="Reads files only. Names built at runtime (event names in variables, computed exports) are not seen. A framework nobody documented: "
               "fivemforge guide custom-framework")
def survey(a) -> dict:
    root, found = locate(a.path)
    cfg = Path(a.cfg) if a.cfg else _cfg(root)
    if a.cfg and not cfg.is_file():
        raise ForgeError(f"no such file: {a.cfg}", "give the path of the server.cfg")
    by = {r.name: r for r in found}
    conf = sv.config(parse(cfg.parent, cfg.name, by), found) if cfg else {"convars": {}, "order": [], "missing_files": [], "system": set()}
    rep = Report(found, [])
    with ThreadPoolExecutor(12) as pool:  # a first look at thousands of files waits for the disk
        list(pool.map(rep.lua, found))
    facts = {r.name: sv.facts(rep, r) for r in found}
    reading = unknown.Reading(rep, found, root)
    for table, t in reading.tables.items():
        for name in t.users() & set(facts):
            facts[name]["tables"].add(table)
    used_by = defaultdict(lambda: defaultdict(set))  # provider -> user -> exports called
    provides = {p: r.name for r in found for p in r.manifest.values("provide")}
    for name, f in facts.items():
        for target, calls in f["uses"].items():
            if target != name:
                used_by[provides.get(target, target) if target not in by else target][name] |= calls

    if a.event:
        rows = [{"resource": n, "does": what, "side": side, "at": at} for n, f in facts.items() for what in ("sends", "listens")
                for side, at in sorted(f[what].get(a.event, ()))]
        close = sorted({e for f in facts.values() for e in (*f["sends"], *f["listens"], *f["net"]) if a.event.lower() in e.lower()})[:20]
        return {"event": a.event, "net_event_in": [n for n, f in facts.items() if a.event in f["net"]], "places": rows,
                **({"similar": close} if not rows else {})}
    if a.table:
        return _table(a.table, reading.tables)
    if a.resource:
        name = next((n for n in by if n.lower() == a.resource.lower()), None)
        if not name:
            raise ForgeError(f"no resource {a.resource!r} here", "names on disk: " + ", ".join(sorted(by)[:40]))
        return _one(by[name], facts, used_by, conf)
    clashes = sv.clashes(found, facts, root)
    if a.clashes:
        return {"ok": not clashes, "clashes": clashes}

    started = [n for n in conf["order"]]
    lower = {n.lower() for n in (*by, *provides, *conf["system"])}
    needed, elsewhere = defaultdict(set), defaultdict(set)
    for r in found:
        if not started or r.name in started:
            for d in r.dependencies():
                if d.lower() not in lower and d.lower() not in SYSTEM_RESOURCES:
                    needed[d].add(r.name)
    for d in list(needed) if not started else ():  # one [category] of a server: the others lie beside it
        if hit := beside(by[min(needed[d])], d):
            elsewhere[hit.path.parent.name].add(d)
            del needed[d]
    escrowed = [n for n, f in facts.items() if f["escrowed"]]
    adds = Counter(k for r in found for k in sv.content(r).get("adds", []))
    tables = set(reading.tables)
    roles = sv.roles(found)
    known = {n for r in found if (n := r.name) and sv.ROLE.get(n.lower()) in unknown.LIBRARY_ROLES}
    imports = unknown.import_users(found, provides)
    users = {n: set(used_by.get(n, {})) | {u for who in imports.get(n, {}).values() for u in who} for n in by}
    name = unknown.find_core(found, sv.ROLE, provides, users)
    whole = {"core": unknown.core(rep, found, name, facts, provides, imports) if name else None, "settings": unknown.settings(found, reading),
             "notes": unknown.table_notes(reading.tables), "buckets": unknown.buckets(reading.buckets, known)}
    if a.map:
        rows = [{"name": r.name, "adds": sv.content(r).get("adds", []), "exports": facts[r.name]["exports"], "commands": facts[r.name]["commands"],
                 "tables": facts[r.name]["tables"], "users": users[r.name]} for r in found]
        parts = {**whole, "roles": roles, "order": started, "tables": reading.tables, "resources": rows, "clashes": clashes}
        done = projectmap.write(Path(a.map), root.name, parts, a.force)
        return {**done, "resources": len(found), "tables": len(tables), "next": "fivemforge guide custom-framework"}
    out = {"root": str(root), "resources": len(found), "roles": roles, **_kind_of_server(found, facts, roles, tables, conf["convars"]), "content": dict(adds)}
    unheard = whole["core"] and sv.ROLE.get(whole["core"]["resource"].lower()) != "framework"  # no guide and no dossier knows it
    if unheard or a.full:
        out["core"] = whole["core"] if a.full else _brief_core(whole["core"])
    out["settings_live_in"] = whole["settings"] if a.full else _brief_settings(whole["settings"])
    if whole["buckets"]["ranges"]:
        out["routing_buckets"] = whole["buckets"] if a.full else {
            **{k: v[:4] for k, v in whole["buckets"].items()}, "ranges": [f"{x['buckets']}: {x['resource']}" for x in whole["buckets"]["ranges"][:10]]}
    if ignored := sv.ignored_manifests(found, root):
        out["ignored_manifests"] = {"in": ignored, "note": "a folder in [brackets] only groups resources; the server ignores a manifest in it"}
    if cfg:
        out["cfg"] = str(cfg)
        out["settings"] = {k: "(set, hidden)" if sv.SECRET.search(k) else mask(v) if isinstance(v, str) else v for k, v in conf["convars"].items()
                           if sv.SECRET.search(k) or k.startswith(("sv_", "onesync", "inventory:", "ox:", "qbx:", "voice_", "gamename"))}
        out["starts"] = {"count": len(started), "order": started if a.full else started[:40]}
        out["not_on_disk"] = [n for n in started if n.lower() not in lower and n not in sv.GONE]
        old = [n for n in started if n in sv.GONE and n not in by]
        if old:
            out["delete_from_cfg"] = f"{', '.join(old)}: no longer part of the default resources since 2026-08-24"
        out["never_started"] = clip([n for n in by if n not in started], 1000 if a.full else 40)
        if conf["missing_files"]:
            out["missing_cfg_files"] = conf["missing_files"]
        if advice := protection.advise(conf["convars"], rep, [r for r in found if r.name in started], 1000 if a.full else 8):
            out["protection"] = advice
    out["missing_dependencies"] = {k: sorted(v)[:6] for k, v in list(needed.items())[:30]}
    if elsewhere:
        out["needs_from_beside"] = {k: sorted(v) for k, v in sorted(elsewhere.items())}
    counted = {k: len(v) for k, v in {**used_by, **users}.items() if v}
    out["most_used"] = dict(sorted(counted.items(), key=lambda x: (-x[1], x[0]))[:12])
    out["tables"] = len(tables)
    if whole["notes"]:
        out["table_notes"] = whole["notes"] if a.full else _brief_notes(whole["notes"])
    mixed = sv.collations([r.path / f for r in found for f in r.files if f.endswith(".sql")])
    if len(mixed) > 1:
        out["collations_in_sql_files"] = {**{k: f"{len(v)} tables: " + ", ".join(v[:4]) + (", ..." if len(v) > 4 else "") for k, v in list(mixed.items())[:6]},
                                          "note": "a join over two of them can stop with error 1267; what the database really has: fivemforge guide existing-server"}
    if escrowed:
        out["escrowed"] = {"note": "encrypted by the asset escrow: usable through their config, exports and events only", **clip(escrowed, 1000 if a.full else 30)}
    if spaced := sorted(r.name for r in found if any(c.isspace() for c in r.name)):
        out["spaced_resources"] = {
            "names": spaced if a.full or len(spaced) <= 30 else spaced[:30],
            **({"total": len(spaced)} if not a.full and len(spaced) > 30 else {}),
            "note": "FXServer runs folders with spaces as `%20`; every `refresh` counts them as new and stops the running resource (a re-streaming map can crash nearby players)",
            "fix": "rename these folders without spaces during a server restart (and update ensure/exports/references)",
        }
    if ox_warn := _ox_lib_user_system_warning(by):
        out["ox_lib_warning"] = ox_warn
    ask = [f"{kind}: {' and '.join(names)} are installed; ask which one the players use" for kind, names in
           contracts.installed(started or by).items() if len(names) > 1]
    if ask:
        out["ask"] = ask
    meet = sv.by_resources(clashes)
    out["clashes"] = clip(meet, 1000 if a.full else fitting(meet, None, 40, 2500), "fivemforge survey <path> --clashes")
    if a.full:
        out["all"] = {r.name: _facts(r, facts[r.name]) for r in found}
    out["next"] = "fivemforge guide custom-framework" if unheard else "fivemforge survey <path> --resource <name>, then fivemforge check <path>"
    return out if a.full else _fit(out)


def _ox_lib_user_system_warning(by: dict) -> dict | None:
    """Warn when ox_lib >= 3.43 runs alongside a custom core that uses `provide` for a known framework."""
    import re

    ox = by.get("ox_lib")
    if not ox:
        return None
    ver = str(ox.manifest.first("version") or "")
    m = re.search(r"(\d+)\.(\d+)", ver)
    if not m or (int(m[1]), int(m[2])) < (3, 43):
        return None
    cores = sorted(
        r.name
        for r in by.values()
        if r.name.lower() not in sv.ROLE
        and any(sv.ROLE.get(p.lower()) == "framework" for p in r.manifest.values("provide"))
    )
    if not cores:
        return None
    return {
        "ox_lib": ver,
        "custom_cores": cores,
        "message": (
            f"ox_lib {ver} turns on its own user/ban system when a custom core ({', '.join(cores)}) provides a known framework: "
            "it holds joins, writes ox.db and alters `players`. `ox_enableUserSystem false` does not stop it."
        ),
        "fix": "stay on ox_lib 3.42.2 or test player joins on a copy first; fivemforge guide ox#what-changed-in-2026",
    }


def _table(name: str, tables: dict) -> dict:
    t = next((x for n, x in tables.items() if n.lower() == name.lower()), None)
    if not t:
        close = [n for n in sorted(tables) if name.lower() in n.lower() or n.lower() in name.lower()]
        return {"ok": False, "table": name, "note": "no SQL in these files names it",
                "similar" if close else "all_tables": (close or sorted(tables))[:150]}
    out = {"table": name, "used_by": sorted(t.users()), "columns": next(iter(t.columns.values()), ()),
           "created": dict(t.created), "written_by": {k: v[:6] for k, v in sorted(t.written.items())},
           "read_by": {k: v[:6] for k, v in sorted(t.read.items())}}
    if name.lower() in {n.lower() for n in unknown.table_notes({name: t}).get("defined_differently", {})}:
        out["defined_differently"] = unknown.table_notes({name: t})["defined_differently"][name]
    return {k: v for k, v in out.items() if v}


def _brief_core(core: dict) -> dict:
    ways = dict(core["ways_in"])
    if len(ways.get("exports", {})) > 8:
        ways["exports"] = {**dict(list(ways["exports"].items())[:8]), "more": len(ways["exports"]) - 8}
    return {k: v for k, v in {**core, "ways_in": ways}.items() if k != "users"}


def _brief_settings(s: dict) -> dict:
    out = {"config_files_in": s["config_files_in"]}
    if s.get("database"):
        out["database"] = [f"{x['table']} ({x['read_at']})" for x in s["database"]][:8]
        out["who_wins"] = "the rows of the database where a resource reads and writes such a table, as it looks; read the lines"
    if s.get("files_the_server_writes"):
        out["files_the_server_writes"] = {k: len(v) for k, v in s["files_the_server_writes"].items()}
        out["on_an_update"] = "copy those files back when a folder is replaced"
    if s.get("key_value_store"):
        out["key_value_store"] = s["key_value_store"][:10]
    return out


def _brief_notes(notes: dict) -> dict:
    out = dict(notes)
    rows = out.get("written_by_several", {})
    out["written_by_several"] = {k: v if len(v) < 4 else f"{len(v)} resources" for k, v in list(rows.items())[:6]}
    if len(rows) > 6:
        out["written_by_several"]["more"] = len(rows) - 6
    for k in ("used_but_created_nowhere_here", "defined_differently"):
        if len(out.get(k, {})) > 9:
            out[k] = {**dict(list(out[k].items())[:9]), "more": len(out[k]) - 9}
    for k in ("only_in_code_for_other_frameworks", "names_put_together_at_runtime"):
        out[k] = out.get(k, [])[:8]
    return {k: v for k, v in out.items() if v}


def _fit(out: dict) -> dict:
    """Below 8 KB: what a person asks for later goes first."""
    cut = []
    for key in ("never_started", "settings", "content", "missing_dependencies", "most_used", "clashes", "protection", "table_notes", "starts"):
        if len(dumps(out).encode()) < 7800:
            break
        if out.pop(key, None):
            cut.append(key)
    return {**out, "not_shown": f"{', '.join(cut)}: --full"} if cut else out


def _kind_of_server(found, facts, roles, tables, convars) -> dict:
    """RedM, vRP, and what is known about the framework that runs here."""
    out, core = {}, roles.get("framework", "")
    core = (core if isinstance(core, str) else core[0]).split(" ")[0]
    redm = sv.redm(found)
    if redm or convars.get("gamename") == "rdr3":
        out["redm"] = {"resources": len(redm), "names": redm[:8], "note": sv.REDM}
    vrp = sv.vrp(found, facts)
    if vrp:
        out["vrp"] = vrp
    known = sv.fingerprints()["frameworks"].get(core)
    if known:
        out["framework"] = {k: known[k] for k in ("title", "character", "tables", "inventory", "sql_not_run", "version_note") if known.get(k)}
    elif not core and sv.likely_framework(tables):
        out["framework_not_here"] = sv.likely_framework(tables)
    return out


def _facts(r, f) -> dict:
    row = {"version": r.manifest.first("version"), **sv.content(r), "depends_on": r.dependencies(), "net_events": sorted(f["net"]),
           "exports": sorted(f["exports"]), "callbacks": sorted(f["callbacks"]), "commands": sorted(f["commands"]), "tables": sorted(f["tables"])}
    return {k: v for k, v in row.items() if v}


def _one(r, facts, used_by, conf) -> dict:
    f = facts[r.name]
    out = {"resource": r.name, "path": str(r.path), "started": r.name in conf["order"] if conf["order"] else None, **_facts(r, f)}
    if f["escrowed"]:
        out["escrowed_files"] = f["escrowed"]
    if contracts.known(r.name):
        out["how_to_call_it"] = f"fivemforge api {r.name}"
    out["calls_exports_of"] = {k: sorted(v) for k, v in f["uses"].items() if k != r.name}
    out["its_exports_are_used_by"] = {k: sorted(v) for k, v in used_by.get(r.name, {}).items()}
    out["events_from_others"] = {e: sorted({n for n, g in facts.items() if n != r.name and e in g["sends"]}) for e in f["listens"]}
    out["events_from_others"] = {e: v for e, v in out["events_from_others"].items() if v}
    out["events_others_handle"] = {e: v for e in f["sends"] if (v := sorted({n for n, g in facts.items() if n != r.name and e in g["listens"]}))}
    silent = [e for e, to in f["sends"].items() if e not in sv.PLATFORM_EVENTS and not e.startswith("__cfx")
              and not any(e in g["listens"] or e in g["net"] for g in facts.values())]
    if silent:
        out["events_nobody_handles"] = sorted(silent)[:40]
    return {k: v for k, v in out.items() if v not in ({}, [], None)}
