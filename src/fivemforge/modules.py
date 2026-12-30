"""Modules: recipes that know what they need, so that several of them make one script.

    knowledge/recipes/<id>/recipe.json, besides the fields named in commands/recipes.py:
      "version": 1                       counts up when files change, so that `recipe --in` can say what is old
      "needs": ["work", "skills?"]       other recipes that come along; with ? only the order matters when both are there
      "provides": ["police-alert"]       a need may name this word instead of one recipe; two recipes that provide the same clash
      "conflicts": ["spawner"]           recipes that cannot live beside this one
      "globals": {"server": ["Work"]}    the Lua names it defines, compared with the code of the resource; a test compares them with its files
      "tables": ["{{ident}}_homes"]      database tables it makes
      "page": true                       it shows something through web/ (part `pages`)
      "wish": "words of a person"        one line for the list

Files of a module lie in modules/<id>/: config.lua (every player gets it), config_server.lua, server.lua, client.lua, shared.lua. No glob of
the resource covers that folder, so the order below holds. Older recipes put server/<id>.lua and client/<id>.lua beside the others.
locales/*.json of all modules become one file for each language; web/views/<id>.js is loaded by the page when it is asked for.

The order of loading: shared parts, then modules in the order of their needs, then the scripts of the resource.
`merge.py` writes the result into a resource; this file touches no disk except to read recipes.
"""
from __future__ import annotations

import difflib
import json
import re
from functools import lru_cache
from pathlib import Path

from . import scaffold
from .util import KNOWLEDGE, TEMPLATES, ForgeError, read_text

ADAPTERS = ("auto", "ox", "esx", "qbcore", "qbox", "own", "standalone")
ADAPTER_HELP = "auto finds ESX, QBCore, Qbox or ox_core when it starts and works without one too; own: a core made with `new framework`; standalone: without a framework"
# What a shared part contains when a module brings it: everything, because the next module may need another half of it.
WHOLE = {**{f"uses_{x}": "yes" for x in ("name", "session", "job", "duty", "count", "money", "balance", "pay", "items", "take", "known", "return", "usable", "driving", "npc")},
         "ui": "ox"}


@lru_cache(maxsize=1)
def known() -> dict[str, dict]:
    out = {}
    for f in sorted((KNOWLEDGE / "recipes").glob("*/recipe.json")):
        out[f.parent.name] = {**json.loads(read_text(f)), "dir": f.parent}
    return out


def find(name: str) -> str:
    """The recipe of this name, or an error that names those which come close."""
    have = known()
    if name in have:
        return name
    words = set(re.findall(r"\w+", name.lower()))
    scored = sorted(((len(words & set(re.findall(r"\w+", f"{k} {r['title']} {' '.join(r['words'])}".lower()))), k) for k, r in have.items()), reverse=True)
    close = [k for n, k in scored if n][:4] or difflib.get_close_matches(name, have, 3, 0.5)
    raise ForgeError(f"no recipe {name!r}", f"did you mean: {', '.join(close)}" if close else "`fivemforge recipe` lists them",
                     next=f"fivemforge recipe {close[0]}" if close else "fivemforge recipe")


def split_names(text: str) -> list[str]:
    names = [x.strip() for x in text.split(",") if x.strip()]
    if not names:
        raise ForgeError("no module is named", "names with a comma between them: fishing,skills", next="fivemforge recipe")
    return list(dict.fromkeys(find(x) for x in names))


def _needs(name: str) -> list[tuple[str, bool]]:
    return [(x.rstrip("?"), x.endswith("?")) for x in known()[name].get("needs") or []]


def order(names: list[str], have: tuple | list = ()) -> list[str]:
    """`names` and what they need, each after its needs, without those the resource has. Conflicts end here."""
    recipes, wanted = known(), {*names, *have}
    out = _walk(names, have, wanted)
    while not wanted.issuperset(out):  # an optional need counts as soon as anything else brings it along
        wanted.update(out)
        out = _walk(names, have, wanted)
    everything = [*have, *out]
    for a in everything:
        r = recipes.get(a) or {}
        for b in everything:
            if a == b:
                continue
            both = set(r.get("provides", [])) & set((recipes.get(b) or {}).get("provides", []))
            if b in r.get("conflicts", []) or both:
                raise ForgeError(f"{a} and {b} cannot be in one resource" + (f": both are the {', '.join(sorted(both))}" if both else ""),
                                 "take one of them, or give one its own resource", next=f"fivemforge recipe {a}")
    return out


def _walk(names: list[str], have, wanted: set[str]) -> list[str]:
    recipes, out, seen = known(), [], set()

    def giver(need: str) -> str | None:
        gives = [k for k in recipes if k == need or need in recipes[k].get("provides", [])]
        return next((k for k in gives if k in wanted), need if need in recipes else next(iter(gives), None))

    def visit(name: str, trail: tuple) -> None:
        if name in seen:
            return
        if name in trail:
            raise ForgeError(f"the recipes {' -> '.join((*trail, name))} need each other", "report it: a forge bug", code=3)
        for need, optional in _needs(name):
            other = giver(need)
            if other is None:
                raise ForgeError(f"the recipe {name} needs {need}, which nobody provides", "report it: a forge bug", code=3)
            if not optional or other in wanted:
                visit(other, (*trail, name))
        seen.add(name)
        if name not in have:
            out.append(name)

    for name in names:
        visit(name, ())
    return out


def below(name: str, among) -> set[str]:
    """The modules of `among` that have to load before `name`: what it needs, also what it only uses when it is there, and what those need."""
    recipes, out, look = known(), set(), [name]
    while look:
        for need, _ in _needs(look.pop()):
            fresh = {k for k in among if k in recipes and k != name and (k == need or need in recipes[k].get("provides", []))} - out
            out |= fresh
            look += fresh
    return out


def options(names: list[str], given: list[str], general: tuple = ("framework", "core")) -> tuple[dict[str, dict], dict]:
    """({module: its options}, the general ones). `key=value` goes to every module that has the key, `module.key=value` to one."""
    recipes, out, common = known(), {n: {} for n in names}, {}
    for pair in given:
        key, sep, value = pair.partition("=")
        if not sep:
            raise ForgeError(f"expected key=value, got {pair!r}", "--set framework=qbox")
        name, dot, own = key.partition(".")
        targets = [name] if dot and name in out else [n for n in names if key in (recipes[n].get("vars") or {})]
        own = own if dot and name in out else key
        if own in general:
            common[own] = value
        elif not targets or any(own not in (recipes[n].get("vars") or {}) for n in targets):
            rows = [f"{n}.{k}" for n in names for k in recipes[n].get("vars") or {} if k not in general]
            raise ForgeError(f"none of these modules has an option {key!r}", f"options: {', '.join([*general, *rows])}. Numbers, prices and places are in modules/<name>/config.lua",
                             next=f"fivemforge recipe {names[0]}")
        else:
            for n in targets:
                out[n][own] = value
    return out, common


def values(name: str, resource: str, adapter: str, core: str, given: dict) -> dict:
    """What the files of one module are rendered with."""
    r = known()[name]
    chosen = dict(given)
    spec = r.get("vars") or {}
    choices = (spec.get("framework") or {}).get("choices")
    if choices and "framework" not in chosen and adapter in choices:
        chosen["framework"] = adapter
    if "core" in spec and "core" not in chosen:
        chosen["core"] = core
    out = {**scaffold.values_for(f"recipe {name}", r, resource, chosen)}
    if not choices:
        out |= {"framework": adapter, "core": core}
    out = {**WHOLE, **out}
    return out | {"fallback": "yes" if out["framework"] == "auto" else "no"}


def parts(name: str, vals: dict) -> dict[str, bytes]:
    """The files of the shared parts a module names."""
    out = {}
    for part, cond in (known()[name].get("parts") or {}).items():
        if not cond or scaffold._truth(cond, vals):
            folder = TEMPLATES / "_parts" / part
            about = json.loads(read_text(folder / "part.json")) if (folder / "part.json").is_file() else {}
            out.update(scaffold.folder_files(folder, about, vals))
    return out


def own_files(name: str, vals: dict) -> dict[str, bytes]:
    return scaffold.folder_files(known()[name]["dir"], known()[name], vals)


# ---- what belongs where --------------------------------------------------------------------------------------------------

def side_of(path: str) -> str | None:
    """'shared', 'client', 'server', or None for what the manifest does not run."""
    if not path.endswith(".lua"):
        return None
    first, *rest = path.split("/")
    if first in ("shared", "client", "server"):
        return first
    if first == "config":
        return "server" if rest[-1].endswith("_server.lua") or rest[-1] == "server.lua" else "shared"
    if first == "modules" and len(rest) == 2:
        stem = rest[1][:-4]
        if stem.endswith("server"):
            return "server"
        return "client" if stem.startswith("client") else "shared"
    return None


DEFINED = re.compile(r"^(?:function[ \t]+([A-Z]\w*)|([A-Z]\w*)[ \t]*=[^=])", re.M)


def globals_of(code: str) -> set[str]:
    """Names with a capital letter that a file defines at its left edge: the tables other files call."""
    return {a or b for a, b in DEFINED.findall(code)} - {"Config"}


def texts(files: dict[str, bytes]) -> dict[str, dict]:
    """{language: {key: text}} of the locales among these files."""
    return {Path(f).stem: json.loads(data) for f, data in files.items() if f.startswith("locales/") and f.endswith(".json")}
