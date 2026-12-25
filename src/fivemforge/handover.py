"""What a pack of resources needs from the server it moves to. `package` puts it into the zip of a folder as INSTALL.md.

    text, files, about = document("kanjo-pack", pack, report, resources_folder)
    # the text; {path in the zip: Path or text} of what goes into files of other resources; the short form for the answer

Everything comes from files: names from the metadata, the order from the manifests, settings from the server.cfg next to `resources`, and entries
from the lists of ox_inventory, qbx_core and qb-core. An entry is the pack's when it carries the name of its car or weapon, or when it is not in the
copy that the forge kept (.bak) and the pack uses its name.
"""
from __future__ import annotations

import re
import textwrap
from pathlib import Path

from . import content, luaparse, packing, reload, survey
from .resources import Resource, find_resources, load_order
from .server import cfg as config
from .util import ForgeError, read_text
from .vehicles import data as vehicle_data
from .vehicles import metas
from .vehicles.fleet import Fleet
from .weapons import table
from .weapons.pack import Pack, data_files

# resource, file, its table, the field with the name, where the pictures lie
LISTS = [("ox_inventory", "data/items.lua", None, None, "ox_inventory/web/images"),
         ("ox_inventory", "data/weapons.lua", (None, "Weapons"), None, "ox_inventory/web/images"),
         ("qbx_core", "shared/vehicles.lua", None, None, ""), ("qbx_core", "shared/weapons.lua", None, None, ""),
         ("qb-core", "shared/vehicles.lua", "Vehicles", "model", ""), ("qb-core", "shared/weapons.lua", "Weapons", None, ""),
         ("qb-core", "shared/items.lua", "Items", None, "qb-inventory/html/images")]
_ADDED = re.compile(r"-- \w+ (\S+), made by fivemforge")  # first line of the SQL that `add` writes
_CONVAR = re.compile(r"GetConvar(?:Int|Bool|Float)?\s*\(\s*['\"]([^'\"]+)")


def _in(name: str, words: str) -> bool:
    return bool(re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", words))


def names(pack: list[Resource]) -> dict[str, list[str]]:
    """Per resource: what people type or see of it, cars and weapons first."""
    out = {r.name: [] for r in pack}
    for car in Fleet(pack).cars:
        out[car.res.name].append(f"car `{metas.obj(car.item)[1]['modelName'].lower()}`")
    for r in pack:
        if data_files(r):
            try:
                out[r.name] += [f"weapon `{n}`" for n in Pack.open(r.path).weapons()]
            except ForgeError:
                pass  # `check` reports broken metadata
        for e in r.manifest.meta.get("data_file", []):
            if e.value.upper() == "SHOP_PED_APPAREL_META_FILE" and isinstance(e.extra, str):
                out[r.name].append(f"clothing `{re.sub('^mp_[mf]_freemode_01_', '', Path(e.extra).stem)}`")
    return out


def entries(path: Path, name, field: str | None) -> dict[str, str]:
    """{key: its source} of a table in a Lua file, {} when the file is not there or cannot be read."""
    if not path.is_file():
        return {}
    text = read_text(path)
    try:
        tree = content.find_table(luaparse.parse(text), name)
    except luaparse.LuaSyntaxError:
        return {}
    rows = text.split("\n")
    return {k: textwrap.dedent("\n".join(rows[a - 1:b])) for k, (a, b) in (content.spans(tree, field) if tree else {}).items()}


def additions(own: set[str], words: str, near: dict[str, Resource]) -> list[dict]:
    """[{file, name, text, picture}] of the pack in the lists of other resources."""
    out = []
    for res, file, name, field, pictures in LISTS:
        if res not in near:
            continue
        path, holder = near[res].path / file, near.get(pictures.partition("/")[0])
        now = entries(path, name, field)
        kept = path.with_name(path.name + ".bak")
        before = entries(kept, name, field) if kept.is_file() else now
        for key, text in now.items():
            if key.lower() in own or key not in before and _in(key, words):
                picture = holder.path / pictures.partition("/")[2] / f"{key}.png" if holder else None
                out.append({"file": f"{res}/{file}", "name": key, "text": text, "picture": picture if picture and picture.is_file() else None,
                            "pictures": pictures})
    return out


def settings(server: Path, pack: list[Resource], commands: set[str], words: str) -> list[str]:
    """Lines of the server's own configuration that the pack reads or needs, without secrets and without players."""
    if not (server / "server.cfg").is_file():
        return []
    read, out = set(_CONVAR.findall(words)), []
    rights = {f"command.{c}" for c in commands} | {f"resource.{r.name}" for r in pack}
    for x in config.parse(server).lines:
        if x.name.lower() in ("ensure", "start", "stop", "restart", "exec"):
            continue
        if x.convar and x.convar[0] in read:
            secret = survey.SECRET.search(x.convar[0]) or list(packing.find(x.convar[1]))
            args = [*x.args[:-1], "<your value>"] if secret else x.args
        elif x.name.lower() in ("add_ace", "add_principal") and rights & set(x.args):
            args = ["<identifier of the player>" if a.startswith("identifier.") else a for a in x.args]
        else:
            continue
        out.append(" ".join([x.name, *(f'"{a}"' if re.search(r"\s", a) or not a else a for a in args)]))
    return out


def document(title: str, pack: list[Resource], report, resources: Path | None) -> tuple[str, dict[str, Path | str], dict]:
    near = {r.name: r for r in find_resources(resources)} if resources else {}
    words = "\n".join(lf.text for r in pack for lf in report.lua(r) if not lf.escrowed)
    facts = {r.name: survey.facts(report, r) for r in pack}
    called = names(pack)
    own = {n.partition("`")[2].rstrip("`").lower() for rows in called.values() for n in rows if not n.startswith("clothing")}
    own -= {*vehicle_data.models(), *(w.lower() for w in table.known_names())}  # the game's own, changed by the pack
    mine = {r.name for r in pack}
    needs = {n for r in pack for n in (*r.dependencies(), *(u for u in facts[r.name]["uses"] if u in near))} - mine - config.SYSTEM_RESOURCES
    first = [r.name for r in load_order(list(near.values())) if r.name in needs] + sorted(needs - set(near))
    extra = additions(own, words, near)
    sql = [f"{r.name}/{f}" for r in pack for f in r.files if f.endswith(".sql") and not f.startswith("tests/")]
    files: dict[str, Path | str] = {}
    for f in sorted((resources.parent / "sql").glob("*.sql")) if resources else ():
        made = _ADDED.match(read_text(f))
        if made and (made[1].lower() in own or _in(made[1], words)):
            files[f"add-to-your-server/sql/{f.name}"] = f
    sql += list(files)
    for file in dict.fromkeys(x["file"] for x in extra):
        files[f"add-to-your-server/{file}"] = "\n".join(x["text"] for x in extra if x["file"] == file) + "\n"
    files.update({f"add-to-your-server/{x['pictures']}/{x['picture'].name}": x["picture"] for x in extra if x["picture"]})
    lines = settings(resources.parent, pack, {c for f in facts.values() for c in f["commands"]}, words) if resources else []

    order = load_order(sorted(pack, key=lambda r: not reload.kinds(r)))  # what the game loads first, then the scripts that use it
    out = [f"# {title}: what goes where", "", "## Resources", "", "Unpack them into `resources/[local]` or another folder of `resources`.", "",
           "| Resource | What it is | Names | After a change |", "|---|---|---|---|"]
    for r in order:
        shown = called[r.name] + [f"command `/{c}`" for c in sorted(facts[r.name]["commands"])]
        after = reload.data()["needs"][max((reload.ORDER[reload.weight(k)[0]] for k in reload.kinds(r)), key=reload.ORDER.index, default="ensure")]
        what = (r.manifest.first("description") or "").replace("|", "/")
        out.append(f"| `{r.name}` | {what} | {', '.join(shown[:12])}{', ...' if len(shown) > 12 else ''} | {after} |")
    out += ["", "## server.cfg", "", "```cfg", *([f"# needed before: {', '.join(first)}"] if first else []),
            *(f"ensure {r.name}" for r in order), *lines, "```"]
    if extra:
        out += ["", "## Entries in files of other resources", "",
                "Their text lies in `add-to-your-server/`. Add it to the file you have, never copy it over that file. "
                "An update of the resource takes it away again.", "",
                "| File | Entries | Picture |", "|---|---|---|"]
        for file in dict.fromkeys(x["file"] for x in extra):
            rows = [x for x in extra if x["file"] == file]
            images = [f"`{x['pictures']}/{x['picture'].name}`" for x in rows if x["picture"]]
            out.append(f"| `{file}` | {', '.join('`' + x['name'] + '`' for x in rows)} | {', '.join(images)} |")
        out += ["", "Restart the server afterwards."]
    if sql:
        out += ["", "## Database", "", *(f"- import `{f}`" for f in sql)]
    out += ["", "## Then", "", "- `fivemforge check <server folder>` finds names, siren ids, commands and models that another resource has already.",
            "- What only the game shows has to be looked at once: drive it, wear it, hold it, hear it.", ""]
    adds = {f: [x["name"] for x in extra if x["file"] == f] for f in dict.fromkeys(x["file"] for x in extra)}
    about = {"file": "INSTALL.md", "needed_before": first, "server_cfg": lines, "adds_to": adds, "sql": sql}
    return "\n".join(out), files, {k: v for k, v in about.items() if v}
