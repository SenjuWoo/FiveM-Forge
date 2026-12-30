"""Puts modules (modules.py) into a resource: files, lines of the manifest, texts, a README section and a record of it all.

`.fivemforge.json` of the resource keeps the record: {"framework", "adapter", "core", "modules": {id: {"version", "options",
"files": {path: hash}, "texts": [key]}}}. From it come the list, the upgrade that leaves a file you changed alone, and the removal.

Everything is worked out before the first file is written, so a refusal leaves the resource as it was. A shared part that the
resource has already stays when it can do all that is needed, and is replaced when it is one the forge wrote, only shorter.
"""
from __future__ import annotations

import hashlib
import json
import re
from itertools import product
from pathlib import Path

from . import modules, scaffold
from .resources import Resource, glob_regex, is_glob
from .server import quote
from .util import ForgeError, read_text, write_bytes, write_text

CORES = {"esx": "es_extended", "qbcore": "qb-core", "qbox": "qbx_core", "ox": "ox_core"}
LIBRARY = {"@ox_lib/init.lua": ("shared", r"\blib\.|\bcache\.|\blocale\(|ox_lib:notify", "ox_lib"), "@oxmysql/lib/MySQL.lua": ("server", r"\bMySQL\.", "oxmysql")}
RECORD = ".fivemforge.json"
PAGE = "web/index.html"
FUNCTION = re.compile(r"^function ([\w.]+)", re.M)


def record(folder: Path) -> dict:
    path = folder / RECORD
    try:
        data = json.loads(read_text(path)) if path.is_file() else {}
    except ValueError as e:
        raise ForgeError(f"{path.name} of {folder.name} is not valid JSON: {e}", "repair the file or delete it; the forge writes it again") from e
    return data if isinstance(data, dict) else {}


def digest(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()[:16]


def adapter_of(folder: Path, kept: dict) -> tuple[str, str] | None:
    """(framework, core) of the framework layer a resource has, or None."""
    if kept.get("adapter") in modules.ADAPTERS:
        return kept["adapter"], kept.get("core", "core")
    layer = sorted((folder / "server" / "framework").glob("*.lua"))
    if (folder / "shared" / "framework.lua").is_file():
        return "auto", "core"
    if len(layer) == 1 and layer[0].stem in modules.ADAPTERS:
        core = re.search(r"exports\[?\.?'?([\w-]+)", read_text(layer[0]))
        return layer[0].stem, core[1] if core and layer[0].stem == "own" else "core"
    return None


# ---- what is written ------------------------------------------------------------------------------------------------------

def _shorter(old: str, new: str) -> bool:
    """Every line of the old text stands in the new one, in the same order: a version of the same file with less in it."""
    rows = iter([x.strip() for x in new.split("\n")])
    return all(any(line == other for other in rows) for line in (x.strip() for x in old.split("\n")) if line)


def _ours(path: str, old: str, name: str, vals: dict) -> bool:
    """The file is one the forge can write itself with other choices, so nothing of a person is lost with it."""
    if not path.endswith("world.lua"):
        return False
    for npc, driving, ui in product(("yes", "no"), ("yes", "no"), ("ox", "nui", "none")):
        made = modules.parts(name, {**vals, "uses_npc": npc, "uses_driving": driving, "ui": ui})
        if made.get(path, b"").decode().strip() == old.strip():
            return True
    return False


def shared_parts(folder: Path | None, name: str, files: dict[str, bytes], vals: dict, written: dict, force: bool) -> tuple[dict, list[str]]:
    """The shared parts to write, and those the resource keeps because they can do everything already."""
    out, kept = {}, []
    for path, data in files.items():
        old = read_text(folder / path) if folder and (folder / path).is_file() else None
        if old is None or force or not path.endswith(".lua"):
            if old is None or force:
                out[path] = data
            else:
                kept.append(path)
            continue
        new = data.decode()
        lacks = set(FUNCTION.findall(new)) - set(FUNCTION.findall(old))
        if not lacks:
            kept.append(path)
        elif digest(old.encode()) == written.get(path) or _shorter(old, new) or _ours(path, old, name, vals):
            out[path] = data
        else:
            core = f" --set core={vals['core']}" if vals["framework"] == "own" else ""
            raise ForgeError(
                f"{path} of {folder.name} has no {', '.join(sorted(lacks))}, and somebody changed the file",
                "the recipe framework-layer has them all; --force replaces the file" if "framework" in path else "--force replaces the file; your changes in it are lost",
                next=f"fivemforge recipe framework-layer --into {quote(folder)} --set framework={vals['framework']}{core} --force" if "framework" in path else None,
            )
    return out, kept


def _names_clash(res: Resource, name: str, mine: set[str]) -> None:
    """A Lua name of the module that a script of the resource defines too: the later one would silently win."""
    wanted = modules.known()[name].get("globals") or {}
    names = {side: set(v) for side, v in wanted.items()}
    for path in res.files:
        side = modules.side_of(path)
        if not path.endswith(".lua") or path in mine or path.startswith("tests/"):
            continue
        near = set().union(*(v for s, v in names.items() if side in (None, "shared") or s in (side, "shared")))
        if near and (both := near & modules.globals_of(read_text(res.path / path))):
            word = sorted(both)[0]
            raise ForgeError(f"{word} is defined in {path} of {res.name} already, and the module {name} needs that name",
                             "rename yours, or give the module its own resource", next=f"fivemforge new script {res.name}-{name} --with {name}")


def _page_clash(res: Resource) -> None:
    page = res.manifest.first("ui_page")
    ours = (res.path / "web/app.js").is_file() and "./views/" in read_text(res.path / "web/app.js")
    if page and not (page == PAGE and ours) or not page and (res.path / PAGE).is_file():
        raise ForgeError(f"{res.name} has a page of its own ({page or PAGE}), and a resource can have only one",
                         "put the modules that show a page into their own resource; scripts reach them through exports",
                         next=f"fivemforge new script {res.name}-more --with <modules>")


def _rank(path: str) -> tuple[int, bool, str]:
    """The order in which the files of one module load."""
    first = ("config.lua", "config_server.lua", "shared.lua")
    return next((i for i, r in enumerate(first) if path.endswith("/" + r)), 9), not path.startswith("shared/"), path


def work_out(name: str, wanted: list[str], given: list[str], adapter: str, core: str, folder: Path | None = None, force: bool = False,
             kept: dict | None = None) -> dict:
    """Everything that would be written, without writing: {"added", "files" (in the order they load), "of", "kept", "texts", "options", "values"}."""
    kept = kept or {}
    have = kept.get("modules") or {}
    added = modules.order([n for n in wanted if n not in have or force], [n for n in have if n in modules.known() and not (force and n in wanted)])
    opts, _ = modules.options(added, given)
    written = {path: h for m in have.values() for path, h in (m.get("files") or {}).items()} | (kept.get("parts") or {})
    res = Resource(folder) if folder else None
    shared, stay, own, of, texts, vals = {}, [], {}, {}, {}, {}
    for n in added:
        vals[n] = modules.values(n, name, adapter, core, opts[n])
        files, same = shared_parts(folder, n, modules.parts(n, vals[n]), vals[n], written, force)
        shared.update(files)
        stay += [x for x in same if x not in stay]
        of[n] = modules.own_files(n, vals[n])
        texts[n] = modules.texts(of[n])
        of[n] = {p: d for p, d in of[n].items() if not p.startswith("locales/")}
    if res:
        everything = {p for n in added for p in of[n]} | set(shared) | set(written)
        for n in added:
            if not force:
                _names_clash(res, n, everything)
        clash = [p for n in added for p in of[n] if (folder / p).exists()]
        if clash and not force:
            raise ForgeError(f"{name} already has {', '.join(clash[:6])}", "rename them, or add --force to replace them")
        if any(modules.known()[n].get("page") for n in added):
            _page_clash(res)
    for n in added:
        clash = set(own) & set(of[n])
        if clash:
            raise ForgeError(f"two recipes write {', '.join(sorted(clash))}", "report it: a forge bug", code=3)
        own.update(of[n])
    ordered = dict(sorted(shared.items(), key=lambda x: (not x[0].startswith("shared/"), "/framework/" not in x[0], x[0])))
    for n in added:
        ordered.update(sorted(of[n].items(), key=lambda x: _rank(x[0])))
    return {"added": added, "files": ordered, "of": of, "parts": shared, "kept": stay, "texts": texts, "options": opts, "values": vals}


def languages(texts: dict[str, dict]) -> dict[str, dict]:
    out: dict = {}
    for by in texts.values():
        for lang, rows in by.items():
            out.setdefault(lang, {}).update(rows)
    return out


def as_json(rows: dict) -> bytes:
    return (json.dumps(rows, ensure_ascii=False, indent=2) + "\n").encode()


# ---- the manifest ------------------------------------------------------------------------------------------------------------

def _dependencies(code: str, vals: dict, deps: set[str]) -> list[str]:
    framework, core = vals.get("framework"), vals.get("core", "")
    out = [resource for lib, (_, pattern, resource) in LIBRARY.items() if re.search(pattern, code)]
    name = core if framework == "own" else CORES.get(framework or "")
    if name and (framework == "own" and vals.get("asks_core", True) or name in code):  # own: also when only the inventory needs it
        out.append(name)
    out += [bag for bag in ("ox_inventory", "qb-inventory") if framework != "auto" and re.search(rf"^(?!\s*--).*\bexports(\.|\['){bag}\b", code, re.M)]
    return [x for x in dict.fromkeys(out) if x not in deps]


def _code(files: dict[str, bytes]) -> str:
    """What the scripts call. A list of scripts to choose from (`builtin = true`, recipe bridge) needs none of them."""
    texts = [data.decode() for f, data in files.items() if f.endswith(".lua") and not f.startswith("tests/")]
    return "\n".join(t for t in texts if "builtin = true" not in t)


def rows(plan: dict, have: Resource | None = None, vals: dict | None = None) -> tuple[dict[str, list[str]], list[str]]:
    """({"shared", "client", "server", "config", "file", "dependency", "page", "texts"}: what the manifest lacks, scripts a glob covers already)."""
    m = have.manifest if have else None
    files, code, covered = plan["files"], _code(plan["files"]), []
    listed = {s: [v for v in m.values(f"{s}_script")] if m else [] for s in ("shared", "client", "server")}
    out: dict = {k: [] for k in ("shared", "client", "server", "config", "file", "dependency", "page", "texts")}
    for lib, (side, pattern, _) in LIBRARY.items():
        if re.search(pattern, code) and lib not in [v for x in listed.values() for v in x]:
            out[side].append(lib)
    for f in files:
        side = modules.side_of(f)
        if not side:
            continue
        if any(v == f or is_glob(v) and glob_regex(v).match(f) for v in listed["shared"] + listed[side]):
            covered.append(f)
        else:
            out["config" if side == "shared" and f.startswith("modules/") else side].append(f)
    public = m.values("file") if m else []
    if any(t for t in plan["texts"].values()):
        if not any(v == "locales/en.json" or is_glob(v) and glob_regex(v).match("locales/en.json") for v in public):
            out["file"].append("locales/*.json")
        if not (have and (have.path / "shared/locale.lua").is_file()) and "locale" not in (m.values("ox_lib") if m else []):
            out["texts"].append("locale")
    if any(f.startswith("web/") for f in files):
        if not any(is_glob(v) and glob_regex(v).match("web/views/x.js") for v in public):
            out["file"].append("web/**")
        if not (m and m.first("ui_page")):
            out["page"].append(PAGE)
    deps = set(m.values("dependency") + m.values("dependencie")) if m else set()
    first = vals or (next(iter(plan["values"].values())) if plan["values"] else {})
    out["dependency"] = (["/onesync"] if "server/guard.lua" in files and "/onesync" not in deps else []) + _dependencies(code, first, deps)
    return out, covered


SCRIPTS = re.compile(r"""^[ \t]*(?:shared|client|server)_scripts?\b\s*(?:\{[^}]*\}|\(?\s*(?:"[^"\n]*"|'[^'\n]*')\s*\)?)""", re.M)


def _early(manifest: str, needed: set[str]) -> int | None:
    """Where scripts go that others need: above the first one, but below those of `needed`, which they use themselves."""
    found = list(SCRIPTS.finditer(manifest))
    used = [m.end() for m in found for v in re.findall(r"""["']([^"'\n]+)["']""", m[0]) if any(v == f or is_glob(v) and glob_regex(v).match(f) for f in needed)]
    return max(used) if used else found[0].start() if found else None


def _take_out(text: str, files: set[str]) -> tuple[str, list[str]]:
    """The manifest without the lines of `files`, and those lines as single statements."""
    moved = []

    def line(m: re.Match) -> str:
        if m[2] not in files:
            return m[0]
        side = m[1] or re.findall(r"(\w+)_scripts?\b", text[:m.start()])[-1]
        moved.append(f"{side}_script '{m[2]}'")
        return ""

    return re.sub(r"""^[ \t]*(?:(shared|client|server)_script[ \t]*\(?[ \t]*)?["']([^"'\n]+)["'][ \t]*[,)]?[ \t]*\n""", line, text, flags=re.M), moved


def _placed(text: str, early: list[str], plan: dict, kept: dict) -> tuple[str, list[str], set[str]]:
    """(the manifest, the lines to put in, the scripts they go below). New modules load after what they use, and before the older
    ones that use them: those move down with them, for `if Skills then` is asked only once."""
    named = {x.split("'")[1] for x in early}
    new = [n for n in plan["added"] if named & set(plan["of"][n])]
    old = {n: set(m.get("files") or {}) for n, m in kept.items() if n in modules.known() and n not in new}
    everybody = [*old, *new]
    under = {n: modules.below(n, everybody) for n in everybody}
    movers = [n for n in old if under[n] & set(new)]
    again = {f for n in movers for f in old[n]} | {f for n in new for f in plan["of"][n]}  # an upgrade: the rest of a module that gets one more file
    text, moved = _take_out(text, {f for f in again if modules.side_of(f) and not f.endswith("/config.lua")})
    row: list[str] = []

    def visit(n: str) -> None:
        if n not in row:
            row.append(n)
            for other in sorted(under[n] & {*movers, *new}, key=everybody.index):
                visit(other)
            row.remove(n)
            row.append(n)

    for n in [*new, *movers]:
        visit(n)
    of = {f: row.index(n) for n in row for f in (old.get(n) or plan["of"][n])}
    lines = sorted([*early, *moved], key=lambda x: (of.get(f := x.split("'")[1], -1), *(_rank(f) if f in of else ())))
    needed = {f for n in row for other in under[n] & set(old) - set(movers) for f in old[other]}
    return text, lines, set(plan["parts"]) | set(plan["kept"]) | needed


def lines_of(r: dict[str, list[str]]) -> tuple[list[str], list[str]]:
    """(lines above the scripts of the resource, lines at the end). The settings come last: `Config = {` of the resource would wipe them."""
    early = [f"{side}_script '{f}'" for side in ("shared", "server", "client") for f in r[side]]
    late = [f"shared_script '{f}'" for f in r["config"]] + [f"ox_lib '{x}'" for x in r["texts"]] + [f"ui_page '{x}'" for x in r["page"]]
    return early, late + [f"file '{x}'" for x in r["file"]] + [f"dependency '{x}'" for x in r["dependency"]]


def into_manifest(text: str, early: list[str], late: list[str], needed: set[str]) -> str:
    text = text.rstrip("\n")
    at = _early(text, needed)
    if at is None:
        early, late = [], early + late
    if early:
        before = text[:at].rstrip("\n")
        text = before + ("\n\n" if before else "") + "\n".join(early) + "\n\n" + text[at:].lstrip("\n")
    return text.rstrip("\n") + ("\n\n" + "\n".join(late) if late else "") + "\n"


def whole_manifest(r: dict[str, list[str]], title: str, author: str) -> str:
    """The manifest of a new resource, in blocks."""
    def block(word: str, items: list[str]) -> str:
        return word + " {\n" + "".join(f"    '{x}',\n" for x in items) + "}\n" if items else ""
    head = "fx_version 'cerulean'\ngame 'gta5'\n\n" + (f"author '{author}'\n" if author else "") + f"description '{title}'\nversion '1.0.0'\n"
    texts = "ox_lib 'locale' -- texts from locales/\n" if r["texts"] else ""
    page = f"ui_page '{r['page'][0]}'\n" if r["page"] else ""
    return "\n".join(x for x in (
        head, block("shared_scripts", r["shared"] + r["config"]), texts, block("client_scripts", r["client"]), block("server_scripts", r["server"]),
        page, block("files", r["file"]), block("dependencies", r["dependency"])) if x)


# ---- words about it --------------------------------------------------------------------------------------------------------------

def use(name: str, vals: dict):
    """The line that shows the call; for an option with several choices one line for each that was taken."""
    r = modules.known()[name]
    if isinstance(r["use"], str):
        return scaffold.render(r["use"], vals)
    taken = {x for k, v in r["vars"].items() if v.get("many") for x in vals[k].split(",")}
    return {k: scaffold.render(line, vals) for k, line in r["use"].items() if k in taken}


def section(name: str, plan: dict) -> str:
    """The part of README.md about one module."""
    r, vals = modules.known()[name], plan["values"][name]
    settings = [f for f in plan["of"][name] if f.startswith("modules/") and "/config" in f]
    out = [f"## {r['title']}", "", scaffold.render(r["summary"], vals) + "."]
    if settings:
        out += ["", "Settings: " + ", ".join(f"`{f}`" + (" (only the server reads it)" if f.endswith("_server.lua") else "") for f in settings)]
    call = use(name, vals)
    if call and not str(call).startswith("nothing"):
        out += ["", "```lua", *(call.values() if isinstance(call, dict) else [call]), "```"]
    notes = [x for k in ("setup", "watch") for x in (scaffold.render(x, vals) for x in r.get(k) or []) if x]
    return "\n".join(out + ([""] + [f"- {x}" for x in notes] if notes else [])) + "\n"


def items(names) -> dict[str, list]:
    """{item: [label, grams, "usable"?]} of these modules."""
    return {k: v for n in names if n in modules.known() for k, v in (modules.known()[n].get("items") or {}).items()}


def entry(name: str, plan: dict) -> dict:
    keys = sorted({k for by in plan["texts"][name].values() for k in by})
    return {"version": modules.known()[name].get("version", 1), "options": plan["options"][name],
            "files": {p: digest(d) for p, d in plan["of"][name].items()}, **({"texts": keys} if keys else {})}


def noted(kept: dict, plan: dict, framework: str | None, adapter: str, core: str) -> dict:
    out = dict(kept)
    if framework:
        out["framework"] = framework
    if any("/framework/" in f for f in plan["parts"]):
        out["adapter"] = adapter
        if adapter == "own":
            out["core"] = core
    out["parts"] = {**(kept.get("parts") or {}), **{p: digest(d) for p, d in plan["parts"].items()}}
    out["modules"] = {**(kept.get("modules") or {}), **{n: entry(n, plan) for n in plan["added"]}}
    return out


def write(res: Resource, plan: dict, framework: str | None, adapter: str, core: str) -> dict:
    """Writes a plan into a resource. Returns {"manifest_added", "manifest_had"}."""
    folder, kept = res.path, record(res.path)
    lines = wire(res, plan)
    readme = folder / "README.md"
    if readme.is_file():
        text = read_text(readme).rstrip("\n")
        new = [section(n, plan) for n in plan["added"] if f"## {modules.known()[n]['title']}\n" not in text + "\n"]
        if new:
            write_text(readme, text + "\n\n" + "\n".join(new))
    write_bytes(folder / RECORD, as_json(noted(kept, plan, framework, adapter, core)))
    return lines


def wire(res: Resource, plan: dict) -> dict:
    """Files, the texts nobody wrote yet, and the lines the manifest lacks."""
    folder = res.path
    lacking, covered = rows(plan, res)
    early, late = lines_of(lacking)
    for f, data in plan["files"].items():
        write_bytes(folder / f, data)
    for lang, add in languages(plan["texts"]).items():
        path = folder / "locales" / f"{lang}.json"
        old = json.loads(read_text(path)) if path.is_file() else {}
        write_bytes(path, as_json({**old, **{k: v for k, v in add.items() if k not in old}}))
    if early or late:
        text, lines, needed = _placed(read_text(res.manifest_path), early, plan, record(folder).get("modules") or {})
        write_text(res.manifest_path, into_manifest(text, lines, late, needed))
    return {k: v for k, v in (("manifest_added", early + late), ("manifest_had", covered)) if v}


# ---- a new resource -------------------------------------------------------------------------------------------------------------

def speaks(plan: dict, name: str) -> bool:
    """Whether a module of the plan asks a framework for something."""
    r = modules.known()[name]
    return "framework" in (r.get("parts") or {}) or plan["values"][name].get("framework") != "standalone" and "framework" in (r.get("vars") or {})


def _main(plan: dict) -> bytes:
    """server/main.lua of a new resource: the calls of its modules as a starting point for code of one's own."""
    out = ["-- Your own code goes here. The modules are loaded before this file. What they offer:"]
    for n in plan["added"]:
        call = use(n, plan["values"][n])
        rows = call.values() if isinstance(call, dict) else [call]
        out += [f"--   {modules.known()[n]['title']}: " + " ".join(str(x).split("\n")[0] for x in rows)]
    return ("\n".join(out) + "\n").encode()


def fresh(name: str, wanted: list[str], given: list[str], adapter: str, core: str, title: str = "", preset: dict | None = None,
          vals: dict | None = None, test_on: str | None = None, author: str = "", told: dict | None = None) -> dict[str, bytes]:
    """The files of a new resource made of modules. `told` is filled with the plan, for the answer."""
    plan = work_out(name, wanted, given, adapter, core)
    vals = vals or scaffold.values_for("script", {}, name, {})
    title, author = title or vals["title"], author or vals["author"]
    lacking, _ = rows(plan)
    lacking["server"].append("server/main.lua")
    over = scaffold.folder_files(preset["dir"], preset, vals) if preset and (preset["dir"] / "files").is_dir() else {}
    files = {"fxmanifest.lua": whole_manifest(lacking, title, author).encode(), "server/main.lua": _main(plan), **plan["files"]}
    files.update({f"locales/{lang}.json": as_json(texts) for lang, texts in languages(plan["texts"]).items()})
    intro = preset["summary"] if preset else f"Made of these modules: {', '.join(plan['added'])}"
    how = ("Every module has its settings in `modules/<name>/config.lua`; change them, then restart the resource. Texts are in `locales/`, "
           f"the language follows `setr ox:locale \"de\"` in `server.cfg`.")
    framework = {"auto": "It finds ESX, QBCore, Qbox or ox_core by itself. Without a framework it keeps money, items and jobs itself: `/pockets` shows them.",
                 "standalone": "It works without a framework and keeps money, items and jobs itself: `/pockets` shows them."}.get(adapter, f"It is made for {adapter}.")
    asks = any(speaks(plan, n) for n in plan["added"])
    things = items(plan["added"])
    needed = ["", f"The inventory needs these items: {', '.join(f'`{k}`' for k in things)}. `fivemforge add items <this folder> --server <server folder>` puts them in."] if things else []
    files["README.md"] = ("\n".join([f"# {title}", "", intro + ".", "", how, *(["", framework] if asks else []), *needed, "",
                                     *(section(n, plan) for n in sorted(plan["added"], key=lambda n: modules.known()[n]["group"] == "library"))]).rstrip("\n") + "\n").encode()
    test_on = test_on or {"auto": "qbox", "own": None}.get(adapter, adapter)
    files[RECORD] = as_json(noted({}, plan, test_on if asks else None, adapter, core))
    files.update(over)
    if told is not None:
        told.update(plan)
    return files
