"""recipe: small tested building blocks, shown or put into an existing resource.

    knowledge/recipes/<id>/recipe.json   {"title", "group", "summary", "words", "use", "vars"?, "only"?, "setup"?, "watch"?, "finds"?}
    knowledge/recipes/<id>/files/**      modules/<id>/*.lua (or server/, client/, shared/) and tests/*_spec.lua, rendered like a template

What a recipe needs, provides and cannot stand beside is in modules.py; how it gets into a resource is in merge.py.
"parts" are shared parts of the templates; a part the resource already has stays.
"use" is one line of code that shows the call, or one for each choice of an option with "many"; "setup" are the steps outside the resource
(server.cfg, item files). "finds" names the option whose choices are kinds of contracts.json: what the server has of them is reported.
The spec also runs inside the resource the recipe is put into. tests/test_recipes.py puts every recipe, with every choice of its
options, into an empty resource and runs `check` and the spec; tests/test_modules.py does that with several at once.
"""
from __future__ import annotations

import re
from pathlib import Path

from .. import contracts, inside, merge, modules, scaffold
from ..registry import arg, command
from ..resources import Resource
from ..server import libraries, quote, startup
from ..staging import framework_of
from ..util import ForgeError, read_text

SHOWN = 6500  # characters of code in one answer without --full
KNOWN_CORES = ("esx", "qbcore", "qbox", "ox")
recipes = modules.known


def resource_at(where: str) -> Resource:
    folder = Path(where)
    if not (folder / "fxmanifest.lua").is_file():
        raise ForgeError(f"{folder} is not a resource: no fxmanifest.lua", "pass a resource folder, or make one first", next="fivemforge new script <name>")
    return Resource(folder)


def _settled(res: Resource, names: list[str], given: list[str], force: bool) -> list[str]:
    """Options that a file of the resource has settled already: "in" names the file and the pattern that finds the value."""
    out = []
    for name in names:
        for k, v in (recipes()[name].get("vars") or {}).items():
            file, pattern = v.get("in") or ("", "")
            m = re.search(pattern, read_text(res.path / file)) if file and (res.path / file).is_file() else None
            if not m:
                continue
            other = next((g.partition("=")[2] for g in given if g.partition("=")[0] == k), m[1])
            if other != m[1] and not force:
                raise ForgeError(f"{file} of {res.name} already has {k}={m[1]}", f"leave out --set {k}, change it in {file}, or --force to replace that file")
            out.append(f"{name}.{k}={m[1]}")
    return out


def frameworks_for(names: list[str], general: dict, res: Resource | None = None, folder: Path | None = None, kept: dict | None = None) -> tuple[str, str, list[str], str | None]:
    """(the framework layer, the name of an own core, options for recipes with a version for each framework, what tests start).

    Asked for, else what the resource has, else what it depends on, else a core of its own in the server around it, else `auto`."""
    asked, core = general.get("framework"), general.get("core", "core")
    if asked and asked not in modules.ADAPTERS:
        raise ForgeError(f"framework={asked!r} is not possible", f"choose from {', '.join(modules.ADAPTERS)}")
    runs = framework_of([res]) if res else None
    around = libraries.core_of(res.path if res else folder) if res or folder else None
    layer = merge.adapter_of(res.path, kept or {}) if res else None
    depends = next((k for k, v in merge.CORES.items() if res and v in res.manifest.values("dependency") + res.manifest.values("dependencie")), None)
    if asked:
        adapter = asked
    elif layer:
        adapter, core = layer[0], general.get("core", layer[1])
    elif around and around[0] == "own":
        adapter, core = "own", general.get("core", around[1])
    else:
        adapter = depends or "auto"
    runs = asked if asked in KNOWN_CORES else runs or (around[0] if around and around[0] in KNOWN_CORES else None)
    chosen = []
    for n in names:
        spec = (recipes()[n].get("vars") or {}).get("framework")
        if not spec:
            continue
        if asked and asked not in spec["choices"]:
            raise ForgeError(f"framework={asked!r} is not possible for {n}", f"choose from {', '.join(spec['choices'])}", next=f"fivemforge recipe {n}")
        pick = next((x for x in (adapter, runs) if x in spec["choices"]), spec["default"])
        chosen.append(f"{n}.framework={pick}")
        if adapter == "auto":
            runs = runs or (pick if pick in KNOWN_CORES else None)
    test_on = {"auto": runs or "qbox", "own": None}.get(adapter, adapter)
    return adapter, core, chosen, test_on


def put_into(res: Resource, names: list[str], given: list[str], force: bool = False) -> dict:
    """Modules into a resource that exists: what `recipe --into` and `add <module> <resource>` answer."""
    kept = merge.record(res.path)
    # a module whose files somebody deleted is not in the resource any more, whatever the record says
    kept["modules"] = {n: m for n, m in (kept.get("modules") or {}).items() if any((res.path / f).is_file() for f in m.get("files") or {})}
    have = list(kept["modules"])
    if not force and all(n in have for n in names):
        raise ForgeError(f"{res.name} already has {', '.join(names)}: {', '.join(list(kept['modules'][names[0]]['files'])[:3])}",
                         "change its settings, or --force to write it again", next=f"fivemforge recipe --in {quote(res.path)}")
    general = [g for g in given if g.partition("=")[0] in ("framework", "core")]
    added = modules.order([n for n in names if force or n not in have], have if not force else [x for x in have if x not in names])
    _, common = modules.options(added, general)
    adapter, core, chosen, test_on = frameworks_for(added, common, res, kept=kept)
    options = [*chosen, *_settled(res, added, given, force), *(g for g in given if g not in general)]
    plan = merge.work_out(res.name, names, options, adapter, core, res.path, force, kept)
    asks = any(merge.speaks(plan, n) for n in plan["added"])
    done = merge.write(res, plan, test_on if asks else None, adapter, core)
    return told(plan, res.path, {"into": res.path.as_posix(), "files": sorted(plan["files"])}, done)


def told(plan: dict, folder: Path, head: dict, done: dict) -> dict:
    """The answer after modules were written: what came along, where the settings are, how to call it, what is left to a person."""
    path, added = quote(folder), plan["added"]
    out = {"recipe": added[-1] if len(added) == 1 else added, **head, **done}
    if plan["kept"]:
        out["kept"] = plan["kept"]
    settings = [f for f in plan["files"] if f.startswith("modules/") and "/config" in f]
    if settings:
        out["settings"] = settings
    chosen = {n: {k: plan["values"][n][k] for k in recipes()[n].get("vars") or {}} for n in added if recipes()[n].get("vars")}
    if chosen:
        out["options"] = next(iter(chosen.values())) if len(added) == 1 else chosen
    calls = {n: merge.use(n, plan["values"][n]) for n in added}
    out["use"] = calls[added[0]] if len(added) == 1 else calls
    for n in added:
        r, vals = recipes()[n], plan["values"][n]
        if r.get("finds"):
            called: dict = {}
            for rel, code in plan["of"][n].items():
                called.setdefault(Path(rel).stem.removeprefix(f"{n}_"), []).extend(re.findall(r"\{ '([\w-]+)', ", code.decode()))
            out.update(contracts.around(folder, vals[r["finds"]].split(","), vals["ident"], called))
        for k in ("setup", "watch"):
            for x in (scaffold.render(x, vals) for x in r.get(k) or []):
                if x and x not in out.get(k, []):
                    out.setdefault(k, []).append(x)
    if wanted := merge.items(added):
        out["items"] = {k: v[0] for k, v in wanted.items()}
        root = startup.server_of(folder)
        out.setdefault("setup", []).append(f"the inventory needs these items: fivemforge add items {path} --server {quote(root) if root else '<server folder>'}")
    out["not_checked"] = "nothing was run yet: the two commands in next do that"
    out["next"] = [f"fivemforge check {path}", f"fivemforge test {path}"]
    return out


@command("recipe", "Tested building blocks for scripts, also called modules: show one, or put one or several into a resource", "code",
         args=[arg("name", nargs="?", help="recipe; several with a comma between them; left out: the list"),
               arg("--into", metavar="DIR", help="write it with everything it needs into this resource, and add what its fxmanifest.lua lacks"),
               arg("--in", dest="inside", metavar="DIR", help="what this resource holds: version, options, which files you changed, what is newer"),
               arg("--upgrade", action="store_true", help="with --in: write the newer files, except those you changed"),
               arg("--remove", action="store_true", help="with --in: take the named recipe out again"),
               arg("--set", action="append", default=[], metavar="K=V", help="an option of the recipe, or <recipe>.<option>=value; repeat it"),
               arg("--full", action="store_true", help="show all code and the spec"),
               arg("--force", action="store_true", help="overwrite files of the same name")],
         examples=["fivemforge recipe", "fivemforge recipe scheduler", "fivemforge recipe doorlock --into resources/[local]/police --set framework=qbox",
                   "fivemforge recipe fishing,skills --into resources/[local]/town", "fivemforge recipe --in resources/[local]/town"],
         notes="A recipe is a part of a script. For a whole one: fivemforge new script <name> --with fishing,skills")
def recipe(a) -> dict:
    known = recipes()
    if a.inside:
        res = resource_at(a.inside)
        if a.remove:
            return inside.remove(res, modules.split_names(a.name or ""), a.force)
        return inside.upgrade(res, modules.split_names(a.name) if a.name else [], a.force) if a.upgrade else inside.look(res)
    if a.upgrade or a.remove:
        raise ForgeError("--upgrade and --remove need the resource", "--in <resource>", next="fivemforge recipe --in <resource>")
    if not a.name:
        groups: dict = {}
        for k, r in known.items():
            groups.setdefault(r["group"], {})[k] = r["wish"] if r.get("wish") else r["summary"]
        return {"recipes": groups, "next": ["fivemforge recipe <name>", "fivemforge new script <name> --with <recipe>,<recipe>"]}
    names = modules.split_names(a.name)
    if a.into:
        return put_into(resource_at(a.into), names, a.set, a.force)
    if len(names) > 1:
        raise ForgeError("several recipes at once are written, not shown", "--into <resource>, or show one of them",
                         next=f"fivemforge new script <name> --with {','.join(names)}")
    return _show(names[0], a)


def _show(name: str, a) -> dict:
    r = recipes()[name]
    needs = modules.order([name])[:-1]
    opts, common = modules.options([name], a.set)
    values = modules.values(name, "my-resource", common.get("framework", "auto"), common.get("core", "core"),
                            {**opts[name], **{k: v for k, v in common.items() if k in (r.get("vars") or {})}})
    parts = modules.parts(name, values)
    made = {f: d.decode() for f, d in modules.own_files(name, values).items()}
    if not r.get("needs"):
        made = {**{f: d.decode() for f, d in parts.items() if b"\0" not in d[:4096]}, **made}
        parts = {}
    out = {"recipe": name, "title": r["title"], "summary": r["summary"], "use": merge.use(name, values)}
    if needs:
        out["brings"] = needs
    if r.get("conflicts"):
        out["not_beside"] = r["conflicts"]
    if r.get("vars"):
        out["options"] = {k: {x: y for x, y in v.items() if x != "in"} for k, v in r["vars"].items()}
    for k in ("setup", "watch"):
        if r.get(k):
            out[k] = [x for x in (scaffold.render(x, values) for x in r[k]) if x]
    code, left = {}, SHOWN
    rank = lambda f: (f.startswith(("tests/", "locales/", "web/")), "/config" not in f, f)  # noqa: E731
    for f in sorted(made, key=rank):
        if a.full or (len(made[f]) <= left and not f.startswith(("tests/", "locales/", "web/"))):
            code[f] = made[f]
            left -= len(made[f])
    out["code"] = code
    if parts:
        out["shared_parts"] = sorted(f for f in parts if not f.startswith("web/"))
    if len(code) < len(made):
        out["more"] = [f for f in made if f not in code]
        out["note"] = "--full shows these too"
    fw = f" --set framework={values['framework']}" if "framework" in (r.get("vars") or {}) else ""
    out["next"] = f"fivemforge recipe {name} --into <resource>{fw}"
    return out
