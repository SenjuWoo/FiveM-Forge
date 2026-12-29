"""recipe: small tested building blocks, shown or put into an existing resource.

    knowledge/recipes/<id>/recipe.json   {"title", "group", "summary", "words", "use", "vars"?, "only"?, "setup"?, "watch"?, "finds"?}
    knowledge/recipes/<id>/files/**      client/*.lua, server/*.lua, shared/*.lua and tests/*_spec.lua, rendered like a template

"parts" are shared parts of the templates, "set" fixed values for them; a part the resource already has stays. "first": its scripts stand
before the resource's own, which call it while they load.
"use" is one line of code that shows the call, or one for each choice of an option with "many"; "setup" are the steps outside the resource
(server.cfg, item files). "finds" names the option whose choices are kinds of contracts.json: what the server has of them is reported.
The spec also runs inside the resource the recipe is put into. tests/test_recipes.py puts every recipe, with every choice of its
options, into an empty resource and runs `check` and the spec.
"""
from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

from .. import contracts, scaffold
from ..registry import arg, command
from ..resources import Resource, glob_regex, is_glob
from ..server import quote
from ..staging import framework_of
from ..util import KNOWLEDGE, ForgeError, read_text, write_bytes, write_text
from .making import for_server

SHOWN = 6500  # characters of code in one answer without --full
CORES = {"esx": "es_extended", "qbcore": "qb-core", "qbox": "qbx_core", "ox": "ox_core"}
LIBRARY = {"@ox_lib/init.lua": ("shared", r"\blib\.|\bcache\.", "ox_lib"), "@oxmysql/lib/MySQL.lua": ("server", r"\bMySQL\.", "oxmysql")}


def recipes() -> dict[str, dict]:
    out = {}
    for f in sorted((KNOWLEDGE / "recipes").glob("*/recipe.json")):
        out[f.parent.name] = {**json.loads(read_text(f)), "dir": f.parent}
    return out


def _find(name: str, known: dict) -> str:
    if name in known:
        return name
    words = set(re.findall(r"\w+", name.lower()))
    scored = sorted(((len(words & set(re.findall(r"\w+", f"{k} {r['title']} {' '.join(r['words'])}".lower()))), k) for k, r in known.items()), reverse=True)
    close = [k for n, k in scored if n][:4] or difflib.get_close_matches(name, known, 3, 0.5)
    raise ForgeError(f"no recipe {name!r}", f"did you mean: {', '.join(close)}" if close else "`fivemforge recipe` lists them",
                     next=f"fivemforge recipe {close[0]}" if close else "fivemforge recipe")


def _values(name: str, r: dict, given: list[str], resource: str, framework: str | None, folder: Path | None = None) -> tuple[dict, str | None]:
    """(the values for the files, a note about the framework of the server)."""
    options = r.get("vars") or {}
    chosen, note = {}, None
    for pair in given:
        k, sep, v = pair.partition("=")
        if not sep:
            raise ForgeError(f"expected key=value, got {pair!r}", f"options: {', '.join(options) or 'none'}")
        chosen[k] = v
    if "framework" in options and "framework" not in chosen and framework in options["framework"]["choices"]:
        chosen["framework"] = framework
    elif folder:
        chosen, note = for_server(options, chosen, folder)
    return scaffold.values_for(f"recipe {name}", r, resource, chosen), note


def _use(r: dict, values: dict):
    """The line that shows the call; for an option with several choices one line for each that was taken."""
    if isinstance(r["use"], str):
        return scaffold.render(r["use"], values)
    taken = {x for k, v in r["vars"].items() if v.get("many") for x in values[k].split(",")}
    return {k: scaffold.render(line, values) for k, line in r["use"].items() if k in taken}


def _present(res: Resource, r: dict, given: list[str], force: bool) -> list[str]:
    """Options that a file of the resource has settled already: "in" names the file and the pattern that finds the value."""
    out = []
    for k, v in (r.get("vars") or {}).items():
        file, pattern = v.get("in") or ("", "")
        m = re.search(pattern, read_text(res.path / file)) if file and (res.path / file).is_file() else None
        if not m:
            continue
        other = next((g.partition("=")[2] for g in given if g.partition("=")[0] == k), m[1])
        if other != m[1] and not force:
            raise ForgeError(f"{file} of {res.name} already has {k}={m[1]}", f"leave out --set {k}, change it in {file}, or --force to replace that file")
        out.append(f"{k}={m[1]}")
    return out


def _kept(res: Resource, r: dict, made: dict[str, bytes], values: dict) -> list[str]:
    """Files of shared parts that the resource already has: they stay when they have every function this recipe needs."""
    own, name = scaffold.folder_files(r["dir"], r, values), re.compile(r"^function ([\w.]+)", re.M)
    kept = []
    for f in sorted(set(made) - set(own)):
        if (res.path / f).is_file():
            lacks = set(name.findall(made[f].decode())) - set(name.findall(read_text(res.path / f)))
            if lacks:
                fw = values.get("framework", "auto")
                core = f" --set core={values['core']}" if fw == "own" else ""
                raise ForgeError(
                    f"{f} of {res.name} has no {', '.join(sorted(lacks))}",
                    "the recipe framework-layer has them all; --force replaces the file",
                    next=f"fivemforge recipe framework-layer --into {quote(res.path)} --set framework={fw}{core} --force",
                )
            kept.append(f)
    return kept


def _place(res: Resource, made: dict[str, bytes], framework: str | None, own: str = "") -> tuple[list[str], list[str]]:
    """Manifest lines the new files need and the resource does not have yet, plus the scripts already covered by a glob."""
    m = res.manifest
    lines, covered, code = [], [], b"\n".join(data for f, data in made.items() if not f.startswith("tests/")).decode()
    present = {v for side in ("shared", "client", "server") for v in m.values(f"{side}_script")}
    deps = set(m.values("dependency") + m.values("dependencie"))
    for lib, (side, pattern, resource) in LIBRARY.items():
        if re.search(pattern, code):
            if lib not in present:
                lines.append(f"{side}_script '{lib}'")
            if resource not in deps:
                lines.append(f"dependency '{resource}'")
    core = own if framework == "own" else CORES.get(framework or "")
    if core and (framework == "own" or core in code) and core not in deps:  # own: also when only the inventory needs it
        lines.append(f"dependency '{core}'")
    for bag in ("ox_inventory", "qb-inventory"):
        if framework != "auto" and re.search(rf"^(?!\s*--).*\bexports(\.|\['){bag}\b", code, re.M) and bag not in deps:
            lines.append(f"dependency '{bag}'")
    for f in sorted(made, key=lambda f: (not f.startswith("shared/"), f)):
        side = f.split("/")[0]
        if side not in ("shared", "client", "server"):
            continue
        listed = any(v == f or is_glob(v) and glob_regex(v).match(f) for s in {"shared", side} for v in m.values(f"{s}_script"))
        covered.append(f) if listed else lines.append(f"{side}_script '{f}'")
    return lines, covered


SCRIPTS = re.compile(r"""^[ \t]*(?:shared|client|server)_scripts?\b\s*(?:\{[^}]*\}|\(?\s*(?:"[^"\n]*"|'[^'\n]*')\s*\)?)""", re.M)


def _early(manifest: str, needed: set[str]) -> int | None:
    """Where scripts go that others need: above the first one, but below those of `needed`, which they use themselves."""
    rows = list(SCRIPTS.finditer(manifest))
    used = [m.end() for m in rows for v in re.findall(r"""["']([^"'\n]+)["']""", m[0]) if any(v == f or is_glob(v) and glob_regex(v).match(f) for f in needed)]
    return max(used) if used else rows[0].start() if rows else None


@command("recipe", "Small tested building blocks: show one, or put it with its spec into a resource", "code",
         args=[arg("name", nargs="?", help="recipe; left out: the list"),
               arg("--into", metavar="DIR", help="write it into this resource and add what its fxmanifest.lua lacks"),
               arg("--set", action="append", default=[], metavar="K=V", help="an option of the recipe; repeat it"),
               arg("--full", action="store_true", help="show all code and the spec"),
               arg("--force", action="store_true", help="overwrite files of the same name")],
         examples=["fivemforge recipe", "fivemforge recipe scheduler", "fivemforge recipe doorlock --into resources/[local]/police --set framework=qbox"],
         notes="A recipe is a part of a script. For a whole one: fivemforge new")
def recipe(a) -> dict:
    known = recipes()
    if not a.name:
        groups: dict = {}
        for k, r in known.items():
            groups.setdefault(r["group"], {})[k] = r["summary"]
        return {"recipes": groups, "next": "fivemforge recipe <name>"}
    name = _find(a.name, known)
    r = known[name]
    if not a.into:
        return _show(name, r, a)
    folder = Path(a.into)
    if not (folder / "fxmanifest.lua").is_file():
        raise ForgeError(f"{folder} is not a resource: no fxmanifest.lua", "pass a resource folder, or make one first", next="fivemforge new script <name>")
    res = Resource(folder)
    values, note = _values(name, r, [*_present(res, r, a.set, a.force), *a.set], res.name, framework_of([res]), res.path)
    made = scaffold.with_parts(r, values)
    shared = set(made) - set(scaffold.folder_files(r["dir"], r, values))
    kept = [] if a.force else _kept(res, r, made, values)
    made = {f: data for f, data in made.items() if f not in kept}
    clash = [f for f in made if (res.path / f).exists()]
    if clash and not a.force:
        raise ForgeError(f"{res.name} already has {', '.join(clash)}", "rename them, or add --force to replace them")
    lines, covered = _place(res, made, values.get("framework"), values.get("core", ""))
    for f, data in made.items():
        write_bytes(res.path / f, data)
    if lines:
        text = read_text(res.manifest_path).rstrip("\n")
        at = _early(text, shared) if r.get("first") else None
        early = [x for x in lines if "_script" in x] if at is not None else []
        if early:
            before = text[:at].rstrip("\n")
            text = before + ("\n\n" if before else "") + "\n".join(early) + "\n\n" + text[at:].lstrip("\n")
        late = [x for x in lines if x not in early]
        write_text(res.manifest_path, text + ("\n\n" + "\n".join(late) if late else "") + "\n")
    path = f'"{folder.as_posix()}"' if " " in str(folder) else folder.as_posix()
    fw = (
        {"auto": "qbox", "own": None, "standalone": None}.get(values["framework"], values["framework"])
        if "framework" in (r.get("vars") or {})
        else None
    )
    out = {"recipe": name, "into": res.path.as_posix(), "files": sorted(made)}
    if lines:
        out["manifest_added"] = lines
    if covered:
        out["manifest_had"] = covered
    if kept:
        out["kept"] = kept
    if r.get("vars"):
        out["options"] = {k: values[k] for k in r["vars"]}
    if note:
        out["note"] = note
    out["use"] = _use(r, values)
    if r.get("finds"):
        called = {}
        for rel, code in made.items():
            called.setdefault(Path(rel).stem.removeprefix(f"{name}_"), []).extend(re.findall(r"\{ '([\w-]+)', ", code.decode()))
        out.update(contracts.around(res.path, values[r["finds"]].split(","), values["ident"], called))
    for k in ("setup", "watch"):
        if r.get(k):
            out[k] = [x for x in (scaffold.render(x, values) for x in r[k]) if x]
    out["next"] = [f"fivemforge check {path}", f"fivemforge test {path}" + (f" --framework {fw}" if fw and framework_of([res]) != fw else "")]
    return out


def _show(name: str, r: dict, a) -> dict:
    values, _ = _values(name, r, a.set, "my-resource", None)
    made = {f: d.decode() for f, d in scaffold.with_parts(r, values).items()}
    out = {"recipe": name, "title": r["title"], "summary": r["summary"], "use": _use(r, values)}
    if r.get("vars"):
        out["options"] = r["vars"]
    for k in ("setup", "watch"):
        if r.get(k):
            out[k] = [scaffold.render(x, values) for x in r[k]]
    code, left = {}, SHOWN
    for f in sorted(made, key=lambda f: (f.startswith("tests/"), f)):
        if a.full or (len(made[f]) <= left and not f.startswith("tests/")):
            code[f] = made[f]
            left -= len(made[f])
    out["code"] = code
    if len(code) < len(made):
        out["more"] = [f for f in made if f not in code]
        out["note"] = "--full shows these too"
    fw = f" --set framework={values['framework']}" if "framework" in (r.get("vars") or {}) else ""
    out["next"] = f"fivemforge recipe {name} --into <resource>{fw}"
    return out
