"""surface, audit and format: what clients can reach, what foreign code hides, and one code style."""
from __future__ import annotations

import time
from collections import Counter
from pathlib import Path

from .. import frameworks, lint, luaformat, simrun
from ..registry import arg, command, component
from ..lint import economy, network, trades, values
from ..resources import find_resources, locate
from ..surface import KINDS
from ..util import ForgeError, fitting, load_json, save_json, write_text

component("stylua", "format: one style for every Lua file", luaformat.probe, size="3 MB")(luaformat.install)


def _others(root: Path, found: list) -> list:
    search = [d for d in (root, *root.parents) if d.name == "resources"][:1]
    return simrun.with_dependencies(found, search + frameworks.library_dirs(None), [])[0]


def _show(row: dict, prefix: str, full: bool, resource: str = "") -> dict:
    """One way in, as short as it stays exact."""
    out = {**({"resource": resource} if resource else {}), "at": prefix + row["at"], "way": f"{row['kind']} {row['name']}({', '.join(row['args'])})"}
    if row["side"] == "client":
        out["way"] = "client " + out["way"]
    for k in ("via", "who", "when", "note", "reaches", "sends", "guards", "try"):
        if row.get(k):
            out[k] = row[k] if full or not isinstance(row[k], list) else _some(row[k], 8)
    if row["problems"]:
        here = row["at"].rpartition(":")[0]
        said = [f"{p['level']} {p['rule']} {'line ' if p['file'] == here else p['file'] + ':'}{p['line']}: {p['message']}" for p in row["problems"]]
        out["problems"] = said if full else _some(said, 4)
    return out


def _some(rows: list, most: int, size: int = 1500) -> list:
    """The first texts of a list, and how many more there are."""
    n = min(most, fitting(rows, None, most, size))
    return rows if len(rows) <= n else [*rows[:n], f"... {len(rows) - n} more, --full shows them"]


@command("surface", "Every way a client gets into a resource: arguments, what it reaches, which checks are there, what to try", "code",
         args=[arg("path", nargs="?", default=".", help="resource, or a resources folder"),
               arg("--only", choices=KINDS, help="only this kind; item: a usable item, action: a function that a client picks by name"),
               arg("--name", metavar="TEXT", help="only ways whose name contains TEXT"),
               arg("--limit", type=int, metavar="N", help="ways to show in detail, the riskiest first (default: up to 12, as many as fit into 8 KB)"),
               arg("--full", action="store_true", help="every way in detail, no list cut short"),
               arg("--spec", action="store_true", help="write tests/surface_spec.lua, which sends the hostile calls in the simulator"),
               arg("--force", action="store_true", help="overwrite an existing tests/surface_spec.lua")],
         examples=["fivemforge surface resources/[local]/shop", "fivemforge surface resources/[local]/shop --spec", "fivemforge surface resources --only event"],
         notes="Read from the source, nothing runs. Functions of the project that register callbacks, commands, items or actions are "
               "followed to every name they are given, also across resources: `via` says how a way is reached, `not_followed` what could not be "
               "read. `who` is who gets as far as something that matters, `guards` maps a check to its line and an argument to what is proven, "
               "`problems` are those of `fivemforge check`. "
               "In JavaScript values are followed inside one handler only, in minified files not at all. Background: fivemforge guide security")
@lint.quick()
def surface(a) -> dict:
    from .. import surface as sf
    from ..flow import Code
    lint.load()
    root, found = locate(a.path)
    code = Code(found, _others(root, found))
    rows, names = [], {}
    twice = Counter(r.name for r in found)
    label = {r.path: (r.path.relative_to(root).as_posix() if twice[r.name] > 1 else r.name) + "/" if len(found) > 1 else "" for r in found}
    for res in found:
        if not res.manifest_path:
            continue
        mine = [r for r in sf.ways(code, res) if (not a.only or r["kind"] == a.only) and (not a.name or a.name.lower() in r["name"].lower())]
        rows += [(res, r) for r in mine]
        names[res.name] = {side: sorted(code.exports(res, side).exact) for side in ("server", "client")}
    if a.spec:
        return _spec(a, code, found, [r for _, r in rows], sf)
    rows.sort(key=lambda x: -sf.weight(x[1]))
    many = len(found) > 1
    levels = Counter(level for *_, level in {(res.path, p["file"], p["line"], p["rule"], p["level"]) for res, r in rows for p in r["problems"]})
    out = {"ok": True, "ways": len(rows), "open": sum(r["open"] for _, r in rows if r["side"] == "server"),
           "kinds": dict(Counter(r["kind"] for _, r in rows).most_common()), "problems": {f"{k}s": levels[k] for k in lint.LEVELS if levels[k]}}
    if helpers := Counter(r["helper"] for _, r in rows if r.get("helper")):
        out["registered_with"] = dict(helpers.most_common(None if a.full else 10))
    lost = [f"{label[res.path]}{rel}:{line} {why}" for res in found if res.manifest_path for rel, line, why in code.registry.unread(res)]
    if lost:
        out["not_followed"] = {"count": len(lost), "at": lost if a.full else _some(lost, 5, 700)}
    whole = a.full and a.limit is None
    detail = [
        _show(r, label[res.path], a.full, res.name if many else "")
        for res, r in (rows if whole else rows[: 12 if a.limit is None else max(0, a.limit)])
    ]
    out["detail"] = detail if whole else detail[:fitting(detail, a.limit, 12, 4600)]
    if not rows and (a.only or a.name):
        out["note"] = " and ".join(filter(None, [a.only and f"no {a.only} is registered", a.name and f"no name contains '{a.name}'"])) + \
            "; without --only and --name every way is listed"
    rest = rows[len(out["detail"]):]
    if rest and many:
        out["not_shown"] = dict(Counter(label[res.path][:-1] for res, _ in rest).most_common(None if a.full else 25))
    elif rest:
        names_only = [f"{r['kind']} {r['name']}" for _, r in rest]
        out["not_shown"] = names_only if a.full else _some(names_only, 60, 1100)
    if not many:
        exports = {side: v for side, v in names.get(found[0].name, {}).items() if v}
        if exports:
            out["exports"] = {side: v if a.full else _some(v, 40, 450) for side, v in exports.items()}
        client = sorted(n for n in code.names(found[0], "client", "net").exact)
        if client and not a.only and not a.name:
            out["client_events"] = client if a.full else _some(client, 40, 450)
        if out["open"]:
            spec = any(sf.testable(code, r) for _, r in rows)
            out["next"] = f"fivemforge surface {_quote(a.path)} --spec" if spec else f"fivemforge check {_quote(a.path)}"
    elif rest:
        out["next"] = f"fivemforge surface {_quote(rows[0][0].path.as_posix())}"  # the resource with the worst way in
    return out


def _quote(path: str) -> str:
    return f'"{path}"' if " " in path else path


def _spec(a, code, found: list, rows: list[dict], sf) -> dict:
    if len(found) != 1:
        raise ForgeError("--spec needs one resource", f"{len(found)} are in {a.path}: pass the folder of one", next=f"fivemforge surface {_quote(a.path)}")
    res = found[0]
    text, n = sf.spec(code, res, rows)
    if not n:
        raise ForgeError(f"{res.name} has no server event, callback or command in Lua that a client can use", "there is nothing to test here; the simulator runs Lua only")
    target = res.path / "tests" / "surface_spec.lua"
    if target.exists() and not a.force:
        raise ForgeError("tests/surface_spec.lua exists", "--force writes it anew; your changes in it would be lost")
    write_text(target, text)
    return {"ok": True, "written": str(target), "tests": n, "guesses": text.count("-- guessed:"), "note": "guessed arguments are marked in the file; replace them with values the handler accepts" if "-- guessed:" in text else "every call uses values the client scripts send",
            "next": f"fivemforge test {_quote(str(target))}" + (f" --framework {fw}" if (fw := sf.framework(code, res)) else "")}


# ---- audit ---------------------------------------------------------------------------------------------------------------------------------

@command("audit", "Search foreign code for backdoors, droppers and hidden loaders; compare a folder with a saved baseline", "code",
         args=[arg("path", nargs="?", default=".", help="resource, resources folder, server folder or one file"),
               arg("--baseline", metavar="FILE", help="SHA-256 list of every file: written when FILE is missing, compared when it exists"),
               arg("--accept", action="store_true", help="with --baseline: save the present state, including suspects you have looked at"),
               arg("--rules", action="store_true", help="list what is searched for"),
               arg("--limit", type=int, metavar="N", help="suspects to print (default: up to 30, as many as fit into 8 KB)"),
               arg("--full", action="store_true", help="every suspect, file name and open event")],
         examples=["fivemforge audit downloads/leaked_garage", "fivemforge audit resources --baseline audit.json"],
         notes="Reads only, runs nothing. Exit 1 on critical or high suspects and on differences to the baseline. "
               "open_events names events that trust the client: a fault, not a backdoor. "
               "No pattern finds everything: keep the baseline, and read what you did not get from its author.")
@lint.quick()
def audit(a) -> dict:
    from .. import audit as au
    if a.rules:
        return {"rules": {k: f"{level}: {what}" for k, (level, what, _) in au.RULES.items()}}
    root = Path(a.path).resolve()
    if not root.exists():
        raise ForgeError(f"no such file or folder: {a.path}", "give the folder you want searched")
    if a.accept and not a.baseline:
        raise ForgeError("--accept needs --baseline FILE", "name the file that keeps the state")
    if a.baseline and root.is_file():
        raise ForgeError("a baseline covers a folder", "pass the folder that holds the file")
    done = au.scan(root)
    if not done.files:
        raise ForgeError(f"no file in {a.path}", "give the folder of a resource, all resources or a server")
    out = {"ok": True, "files": done.files}
    accepted: dict[str, str] = {}
    if a.baseline:
        target = Path(a.baseline).resolve()
        now = au.fingerprint(root, target)
        saved = _baseline(target)
        if saved and not a.accept:
            diff = {k: v for k, v in au.compare(saved["files"], now).items() if v}
            accepted = {k: v for k, v in saved["files"].items() if k in saved.get("accepted", []) and now.get(k) == v}
            changes = {k: v if a.full else _some(v, 40) for k, v in diff.items()} or {"same": len(now)}
            out["baseline"] = {"file": a.baseline, "from": saved["date"], **changes}
            out["ok"] = not diff
    rows = [f for f in done.findings if f["file"] not in accepted]
    levels = Counter(f["level"] for f in rows)
    out["ok"] = out["ok"] and not (levels["critical"] or levels["high"])
    out["suspects"] = {k: levels[k] for k in au.LEVELS if levels[k]}
    if a.baseline and (a.accept or not saved):
        if out["ok"] or a.accept:
            save_json(target, {"tool": "fivemforge audit", "date": time.strftime("%Y-%m-%d"), "accepted": sorted({f["file"] for f in done.findings}), "files": now}, indent=1)
            out["baseline"] = {"written": a.baseline, "files": len(now)}
            out["ok"] = True
        else:
            out["baseline"] = {"written": False, "why": "there are suspects; look at them, then add --accept"}
    if len(accepted):
        out["accepted"] = len(accepted)
    listed = [{"rule": f["rule"], "level": f["level"], "at": f["file"] + (f":{f['line']}" if f["line"] else ""),
               **({"detail": f["detail"]} if f.get("detail") else {})} for f in rows]
    out["findings"] = listed if a.full and a.limit is None else listed[:fitting(listed, a.limit, 30, 3500)]
    shown = rows[:len(out["findings"])]
    if len(rows) > len(shown):
        out["not_shown"] = dict(Counter(f["rule"] for f in rows[len(shown):]).most_common())
    if shown:
        out["meaning"] = {f["rule"]: f"{au.RULES[f['rule']][1]}. Do: {au.RULES[f['rule']][2]}" for f in shown}
    if doors := _open_events(root):
        n = len(doors) if a.full else fitting(doors, None, 12, 2000)
        out["open_events"] = {"note": "no backdoor, but any client can use these: the server pays, gives or places what it is asked for", "count": len(doors),
                              "worst": doors[:n], "next": f'fivemforge check "{a.path}"'}
    if done.unreadable:
        out["cannot_read"] = done.unreadable if a.full else _some(done.unreadable, 20, 800)
    return out


def _open_events(root: Path) -> list[dict]:
    """What the check rules about trusting clients say about the scripts in this folder, errors first."""
    found = find_resources(root) if root.is_dir() else []
    rep = lint.Report(found, _others(root, found))
    for r in found:
        ctx = lint.Ctx(rep, r)
        network.trust(ctx)
        trades.half_taken(ctx)
        economy.stashes(ctx)
    told = len(rep.findings)
    values.believed(rep)
    rows = [f for i, f in enumerate(rep.findings) if f["level"] == "error" or i < told and f["level"] != "info"]
    rows = sorted({(f["rule"], f["resource"], f["file"], f["line"]): f for f in rows}.values(), key=lambda f: lint.LEVELS.index(f["level"]))
    return [{"rule": f["rule"], "level": f["level"], "at": f"{f['resource']}/{f['file']}:{f['line']}", "message": f["message"]} for f in rows]


def _baseline(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        d = load_json(path)
    except (OSError, ValueError):
        d = None
    if not isinstance(d, dict) or d.get("tool") != "fivemforge audit" or not isinstance(d.get("files"), dict):
        raise ForgeError(f"{path.name} is not a baseline of this command", "name a file that does not exist yet")
    return d


# ---- format --------------------------------------------------------------------------------------------------------------------------------

@command("format", "Give Lua files one style with StyLua; a file changes only when the result is provably the same program", "code",
         args=[arg("path", nargs="?", default=".", help="file, resource or folder"),
               arg("--check", action="store_true", help="change nothing, exit 1 when a file would change"),
               arg("--limit", type=int, default=40, metavar="N", help="file names to print (default 40)")],
         examples=["fivemforge format resources/[local]/shop", "fivemforge format . --check"],
         notes="Uses the nearest stylua.toml, else 4 spaces, 120 columns, single quotes; `fivemforge editor` writes that file. Files StyLua cannot read stay untouched and are listed.")
def format_(a) -> dict:
    target = Path(a.path).resolve()
    if not target.exists():
        raise ForgeError(f"no such file or folder: {a.path}", "give a .lua file, a resource or a folder")
    if not luaformat.probe()["ready"]:
        raise ForgeError("StyLua is not installed", "fivemforge setup stylua", next="fivemforge setup stylua")
    files = luaformat.lua_files(target)
    if not files or target.is_file() and target.suffix != ".lua":
        raise ForgeError(f"no .lua file in {a.path}", "format works on Lua; prettier or the build of the page does JS, CSS and HTML")
    done = luaformat.run(files, a.check)
    base = target if target.is_dir() else target.parent

    def names(paths):
        return [p.relative_to(base).as_posix() for p in paths[:max(0, a.limit)]] + ([f"... {len(paths) - a.limit} more"] if len(paths) > a.limit else [])
    out = {"ok": not (a.check and done["changed"]), "files": len(files), "already_formatted": done["same"],
           "would_change" if a.check else "changed": names(done["changed"])}
    if done["left"]:
        out["left_untouched"] = {p.relative_to(base).as_posix(): why for p, why in done["left"][:max(0, a.limit)]}
        if len(done["left"]) > a.limit:
            out["left_untouched"]["..."] = f"{len(done['left']) - a.limit} more"
    if a.check and done["changed"]:
        out["next"] = f"fivemforge format {_quote(a.path)}"
    return out
