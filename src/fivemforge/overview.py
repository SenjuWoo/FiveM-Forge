"""What `survey` answers: a server or a pack of resources, read once, and one function for each question about it."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import contracts, projectmap, protection, survey as sv, unknown
from .leaks import mask
from .lint import Report
from .resources import find_resources
from .server import scope
from .server.cfg import SYSTEM_RESOURCES, parse
from .simrun import beside
from .util import ForgeError, clip, dumps, fitting

SHOWN = ("sv_", "onesync", "inventory:", "ox:", "qbx:", "voice_", "gamename")  # the settings of a server.cfg that say what kind of server it is
EVERY = 1000


def cfg_of(root: Path) -> Path | None:
    for d in (root, root.parent):
        for name in ("server.cfg", "server-data/server.cfg"):
            if (d / name).is_file():
                return d / name
    return None


class Survey:
    """Everything that was read. The questions below look at it; nothing here writes, except `write_map` where it is told to."""

    def __init__(self, root: Path, found: list, cfg: Path | None):
        self.root, self.found, self.cfg = root, found, cfg
        self.by = {r.name: r for r in found}
        self.conf = (sv.config(parse(cfg.parent, cfg.name, self.by), found) if cfg
                     else {"convars": {}, "order": [], "missing_files": [], "system": set()})
        self.rep = Report(found, [])
        with ThreadPoolExecutor(12) as pool:  # a first look at thousands of files waits for the disk
            list(pool.map(self.rep.lua, found))
        self.facts = {r.name: sv.facts(self.rep, r) for r in found}
        self.reading = unknown.Reading(self.rep, found, root)
        for table, t in self.reading.tables.items():
            for name in t.users() & set(self.facts):
                self.facts[name]["tables"].add(table)
        self.provides = {p: r.name for r in found for p in r.manifest.values("provide")}
        self.used_by = self._used_by()
        self.users: dict[str, set] = {}

    def _used_by(self) -> dict:
        """provider -> user -> the exports it calls"""
        out = defaultdict(lambda: defaultdict(set))
        for name, f in self.facts.items():
            for target, calls in f["uses"].items():
                if target != name:
                    out[self.provides.get(target, target) if target not in self.by else target][name] |= calls
        return out

    # ---- one question ----------------------------------------------------------------------------------------------

    def event(self, name: str) -> dict:
        rows = [{"resource": n, "does": what, "side": side, "at": at} for n, f in self.facts.items() for what in ("sends", "listens")
                for side, at in sorted(f[what].get(name, ()))]
        close = sorted({e for f in self.facts.values() for e in (*f["sends"], *f["listens"], *f["net"]) if name.lower() in e.lower()})[:20]
        return {"event": name, "net_event_in": [n for n, f in self.facts.items() if name in f["net"]], "places": rows,
                **({"similar": close} if not rows else {})}

    def table(self, name: str) -> dict:
        return _table(name, self.reading.tables)

    def resource(self, asked: str) -> dict:
        name = next((n for n in self.by if n.lower() == asked.lower()), None)
        if not name:
            raise ForgeError(f"no resource {asked!r} here", "names on disk: " + ", ".join(sorted(self.by)[:40]))
        return _one(self.by[name], self.facts, self.used_by, self.conf)

    def clashes(self) -> dict:
        rows = sv.clashes(self.found, self.facts, self.root)
        return {"ok": not rows, "clashes": rows}

    # ---- all of it -------------------------------------------------------------------------------------------------

    def _whole(self) -> dict:
        """The core of the server and where it keeps its settings, for a framework nobody wrote down, too."""
        libraries = {r.name for r in self.found if sv.ROLE.get(r.name.lower()) in unknown.LIBRARY_ROLES}
        imports = unknown.import_users(self.found, self.provides)
        self.users = {n: set(self.used_by.get(n, {})) | {u for who in imports.get(n, {}).values() for u in who} for n in self.by}
        name = unknown.find_core(self.found, sv.ROLE, self.provides, self.users)
        return {"core": unknown.core(self.rep, self.found, name, self.facts, self.provides, imports) if name else None,
                "settings": unknown.settings(self.found, self.reading), "notes": unknown.table_notes(self.reading.tables),
                "buckets": unknown.buckets(self.reading.buckets, libraries)}

    def write_map(self, to: Path, force: bool) -> dict:
        whole = self._whole()
        rows = [{"name": r.name, "adds": sv.content(r).get("adds", []), "exports": self.facts[r.name]["exports"], "commands": self.facts[r.name]["commands"],
                 "tables": self.facts[r.name]["tables"], "users": self.users[r.name]} for r in self.found]
        parts = {**whole, "roles": sv.roles(self.found), "order": list(self.conf["order"]), "tables": self.reading.tables, "resources": rows,
                 "clashes": sv.clashes(self.found, self.facts, self.root)}
        done = projectmap.write(to, self.root.name, parts, force)
        return {**done, "resources": len(self.found), "tables": len(self.reading.tables), "next": "fivemforge guide custom-framework"}

    def overview(self, full: bool) -> dict:
        whole, roles = self._whole(), sv.roles(self.found)
        unheard = whole["core"] and sv.ROLE.get(whole["core"]["resource"].lower()) != "framework"  # no guide and no dossier knows it
        out = {"root": str(self.root), "resources": len(self.found), "roles": roles,
               **_kind_of_server(self.found, self.facts, roles, set(self.reading.tables), self.conf["convars"]),
               "content": dict(Counter(k for r in self.found for k in sv.content(r).get("adds", []))),
               **self._inside(whole, unheard, full), **self._folders(), **self._started(full), **self._dependencies(),
               **self._tables(whole["notes"], full), **self._to_know(full)}
        rows = sv.by_resources(sv.clashes(self.found, self.facts, self.root))
        out["clashes"] = clip(rows, EVERY if full else fitting(rows, None, 40, 2500), "fivemforge survey <path> --clashes")
        if full:
            out["all"] = {r.name: _facts(r, self.facts[r.name]) for r in self.found}
        out["next"] = "fivemforge guide custom-framework" if unheard else "fivemforge survey <path> --resource <name>, then fivemforge check <path>"
        return out if full else _fit(out)

    def _inside(self, whole: dict, unheard, full: bool) -> dict:
        out = {}
        if unheard or full:
            out["core"] = whole["core"] if full else _brief_core(whole["core"])
        out["settings_live_in"] = whole["settings"] if full else _brief_settings(whole["settings"])
        if whole["buckets"]["ranges"]:
            out["routing_buckets"] = whole["buckets"] if full else {
                **{k: v[:4] for k, v in whole["buckets"].items()}, "ranges": [f"{x['buckets']}: {x['resource']}" for x in whole["buckets"]["ranges"][:10]]}
        return out

    def _folders(self) -> dict:
        out = {}
        if left_out := scope.without_ignored(self.root, find_resources(self.root))[1]:
            out["left_out"] = {"count": len(left_out), "names": left_out[:8], "why": '"ignore_dirs" of .fivemforge.json; name the folder to look into it'}
        if ignored := sv.ignored_manifests(self.found, self.root):
            out["ignored_manifests"] = {"in": ignored, "note": "a folder in [brackets] only groups resources; the server ignores a manifest in it"}
        return out

    def _known(self) -> set[str]:
        return {n.lower() for n in (*self.by, *self.provides, *self.conf["system"])}

    def _started(self, full: bool) -> dict:
        """What server.cfg starts and sets."""
        if not self.cfg:
            return {}
        conf, order, known = self.conf, list(self.conf["order"]), self._known()
        out = {"cfg": str(self.cfg),
               "settings": {k: "(set, hidden)" if sv.SECRET.search(k) else mask(v) if isinstance(v, str) else v for k, v in conf["convars"].items()
                            if sv.SECRET.search(k) or k.startswith(SHOWN)},
               "starts": {"count": len(order), "order": order if full else order[:40]},
               "not_on_disk": [n for n in order if n.lower() not in known and n not in sv.GONE]}
        if old := [n for n in order if n in sv.GONE and n not in self.by]:
            out["delete_from_cfg"] = f"{', '.join(old)}: no longer part of the default resources since 2026-08-24"
        out["never_started"] = clip([n for n in self.by if n not in order], EVERY if full else 40)
        if conf["missing_files"]:
            out["missing_cfg_files"] = conf["missing_files"]
        if advice := protection.advise(conf["convars"], self.rep, [r for r in self.found if r.name in order], EVERY if full else 8):
            out["protection"] = advice
        return out

    def _dependencies(self) -> dict:
        order, known = self.conf["order"], self._known() | {n.lower() for n in SYSTEM_RESOURCES}
        needed, elsewhere = defaultdict(set), defaultdict(set)
        for r in self.found:
            if not order or r.name in order:
                for d in r.dependencies():
                    if d.lower() not in known:
                        needed[d].add(r.name)
        for d in list(needed) if not order else ():  # one [category] of a server: the others lie beside it
            if hit := beside(self.by[min(needed[d])], d):
                elsewhere[hit.path.parent.name].add(d)
                del needed[d]
        out = {"missing_dependencies": {k: sorted(v)[:6] for k, v in list(needed.items())[:30]}}
        if elsewhere:
            out["needs_from_beside"] = {k: sorted(v) for k, v in sorted(elsewhere.items())}
        counted = {k: len(v) for k, v in {**self.used_by, **self.users}.items() if v}
        out["most_used"] = dict(sorted(counted.items(), key=lambda x: (-x[1], x[0]))[:12])
        return out

    def _tables(self, notes: dict, full: bool) -> dict:
        out = {"tables": len(self.reading.tables)}
        if notes:
            out["table_notes"] = notes if full else _brief_notes(notes)
        mixed = sv.collations([r.path / f for r in self.found for f in r.files if f.endswith(".sql")])
        if len(mixed) > 1:
            out["collations_in_sql_files"] = {
                **{k: f"{len(v)} tables: " + ", ".join(v[:4]) + (", ..." if len(v) > 4 else "") for k, v in list(mixed.items())[:6]},
                "note": "a join over two of them can stop with error 1267; what the database really has: fivemforge guide existing-server"}
        return out

    def _to_know(self, full: bool) -> dict:
        """What surprises people who change such a server."""
        out = {}
        if escrowed := [n for n, f in self.facts.items() if f["escrowed"]]:
            out["escrowed"] = {"note": "encrypted by the asset escrow: usable through their config, exports and events only", **clip(escrowed, EVERY if full else 30)}
        if spaced := sorted(r.name for r in self.found if any(c.isspace() for c in r.name)):
            shown = spaced if full else spaced[:30]
            out["spaced_resources"] = {
                "names": shown, **({"total": len(spaced)} if len(shown) < len(spaced) else {}),
                "note": "FXServer runs folders with spaces as `%20`; every `refresh` counts them as new and stops the running resource "
                        "(a re-streaming map can crash nearby players)",
                "fix": "rename these folders without spaces during a server restart (and update ensure/exports/references)"}
        if warning := _ox_lib_user_system_warning(self.by):
            out["ox_lib_warning"] = warning
        ask = [f"{kind}: {' and '.join(names)} are installed; ask which one the players use" for kind, names in
               contracts.installed(list(self.conf["order"]) or self.by).items() if len(names) > 1]
        if ask:
            out["ask"] = ask
        return out


def _ox_lib_user_system_warning(by: dict) -> dict | None:
    """Warn when ox_lib >= 3.43 runs alongside a custom core that uses `provide` for a known framework."""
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
