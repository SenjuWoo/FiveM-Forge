"""add: jobs, gangs, items, shops, stashes, shop vehicles and cars of a character, written where the server's framework keeps them;
and modules (fishing, skills, housing ...) into a script."""
from __future__ import annotations

import copy
import difflib
import re
import shutil
from pathlib import Path

from .. import content as ct
from .. import merge, modules
from ..registry import arg, command
from ..resources import locate
from ..util import ForgeError, read_text, write_text, shell_word
from ..vehicles import owned
from . import recipes

KINDS = ("job", "gang", "item", "vehicle", "owned-vehicle", "shop", "stash")


@command("add", "Add a job, gang, item, shop, stash, shop vehicle or a character's car to a server, or a module such as fishing to a script",
         "server",
         args=[arg("action", metavar="KIND", help=f"{', '.join(KINDS)}, items; items: all that the modules of a script need; another word: modules for a script, "
                                                  "with a comma between them (`fivemforge recipe` lists them)"),
               arg("name", help="the key scripts use: lower case, no spaces (the model name for a vehicle); for modules the folder of the script"),
               arg("--server", metavar="DIR", help="server or resources folder"),
               arg("--for", dest="ship", metavar="RESOURCE",
                   help="item, instead of --server: install/ files for ox_inventory, QBCore and ESX in a resource that others will install"),
               arg("--framework", choices=["esx", "qbcore", "qbox", "ox", "nd"], help="default: what the folder holds"),
               arg("--label", help="the name players see"),
               arg("--grades", metavar="LIST", help='job, gang: "Recruit:50,Officer:75,Chief:150:boss", lowest first'),
               arg("--type", help="job: leo, ems, mechanic ...; vehicle: automobile, bike, boat, heli, plane (default: what the model is); "
                                   "owned-vehicle on ESX: car, boat, or the word your aircraft garage uses"),
               arg("--off-duty-pay", action="store_true", help="job: pay the salary off duty too"),
               arg("--boss-at", metavar="XYZ", help="job, gang on QBCore and Qbox: where the boss menu opens"),
               arg("--society", action="store_true", help="job on ESX: also a shared account, storage and datastore"),
               arg("--weight", type=int, metavar="G", help="item, stash: grams"), arg("--description", help="item: tooltip text"),
               arg("--image", metavar="PNG", help="item: picture, copied under the item's name"),
               arg("--unique", action="store_true", help="item: does not stack"), arg("--usable", action="store_true", help="item: can be used"),
               arg("--price", type=int, help="vehicle: price"), arg("--brand", default="", help="vehicle: maker"),
               arg("--category", help="vehicle: compacts, sedans, suvs, coupes, muscle, sports, super, motorcycles ..."),
               arg("--shop", help="vehicle on QBCore and Qbox: dealer id (default: the server's default dealer)"),
               arg("--sells", metavar="LIST", help='shop: "water:10,bread:5"'), arg("--at", action="append", default=[], metavar="XYZ", help="shop, stash: position; repeat it"),
               arg("--slots", type=int, default=50, help="stash: slots (default 50)"), arg("--group", metavar="LIST", help='shop, stash: who may open it, "police:2,ambulance"'),
               arg("--owner", action="store_true", help="stash: one per player"),
               arg("--character", metavar="ID",
                   help="owned-vehicle: who gets it: identifier (ESX), citizenid (QBCore, Qbox), character id (ox_core, ND_Core)"),
               arg("--plate", help="owned-vehicle: 1 to 8 letters, digits and spaces (default: a random one)"),
               arg("--garage", metavar="NAME", help="owned-vehicle: where it stands"),
               arg("--props", metavar="JSON", help="owned-vehicle: file with colours and tuning, saved by any framework"),
               arg("--set", action="append", default=[], metavar="K=V", help="modules: an option, as in `fivemforge recipe <name>`; repeat it"),
               arg("--force", action="store_true", help="modules: overwrite files of the same name"),
               arg("--dry-run", action="store_true", help="show the entry, write nothing")],
         examples=["fivemforge add fishing,skills resources/[local]/town",
                   "fivemforge add items resources/[local]/town --server C:/server",
                   'fivemforge add job tuner --server C:/server --label "LS Tuners" --type mechanic --grades "Trainee:50,Mechanic:80,Boss:150:boss"',
                   'fivemforge add item lockpick --server C:/server --label Lockpick --weight 160 --image lockpick.png --usable',
                   'fivemforge add item bass --for resources/[local]/fishing --label Bass --weight 900 --image bass.png',
                   'fivemforge add shop Bakery --server C:/server --sells "bread:5,water:3" --at "25.7,-1347.3,29.5"',
                   "fivemforge add owned-vehicle sultan --server C:/server --character ABC12345 --garage pillboxgarage"],
         notes="Lua files keep everything else as it is and get a .bak copy. SQL goes to <server>/sql/ and may run more than once.")
def add(a) -> dict:
    a.kind = a.action
    if a.kind == "items":
        return _items(a)
    if a.kind not in KINDS:
        return _modules(a)
    if not a.server and not (a.ship and a.kind == "item"):
        raise ForgeError(
            "--server is missing",
            "the server or its resources folder" + ("; --for <resource> for a script that others install" if a.kind == "item" else ""),
        )
    pattern = r"[A-Za-z][A-Za-z0-9_]*" if a.kind == "shop" else r"[a-z0-9][a-z0-9_-]*"
    if not re.fullmatch(pattern, a.name):
        raise ForgeError(f"{a.name!r} is not a usable key", "lower case letters, digits, _ and -; the players see --label" if a.kind != "shop" else "letters, digits and _")
    label = a.label or a.name.replace("_", " ").replace("-", " ").title()
    if a.ship:
        return _shipped_item(a, label)
    root, found = locate(a.server)
    fw, by = ct.server_of(found, a.framework)
    out = {"kind": a.kind, "name": a.name, "framework": fw, **globals()["_" + a.kind.replace("-", "_")](a, fw, by, root, label)}
    out["not_checked"] = "nothing was run on a server"
    if kind := {"item": "items", "vehicle": "vehicles", "job": "jobs", "gang": "gangs"}.get(a.kind) if not a.dry_run and "sql" not in out else None:
        out.setdefault("next", f"fivemforge missing {a.name} {shell_word(a.server)} --kind {kind}")      # the staff menu, the pictures, the phone
    return out


def _modules(a) -> dict:
    """`add <module>,<module> <script folder>`: the same as `recipe <module> --into <script folder>`."""
    close = difflib.get_close_matches(a.kind, KINDS, 1, 0.7)
    if close and a.kind not in modules.known():
        raise ForgeError(f"{a.kind!r} is no kind of thing", f"did you mean {close[0]}?", next=f"fivemforge add {close[0]} {a.name} --server <folder>")
    names = modules.split_names(a.kind)
    if a.server or a.dry_run:
        raise ForgeError("--server and --dry-run are for things of a server", "a module goes into the folder of a script", next=f"fivemforge add {a.kind} <script folder>")
    given = [*a.set, *([f"framework={a.framework}"] if a.framework else [])]
    return recipes.put_into(recipes.resource_at(a.name), names, given, a.force)


def _items(a) -> dict:
    """`add items <script folder> --server <folder>`: every item that the modules of the script use and the inventory lacks."""
    res = recipes.resource_at(a.name)
    wanted = merge.items(merge.record(res.path).get("modules") or {})
    if not wanted:
        raise ForgeError(f"no module of {res.name} brings items", "one item: fivemforge add item <name> --server <folder>", next=f"fivemforge recipe --in {res.path.as_posix()}")
    if not a.server:
        raise ForgeError("--server is missing", "the server or its resources folder", next=f"fivemforge add items {a.name} --server <folder>")
    root, found = locate(a.server)
    fw, by = ct.server_of(found, a.framework)
    done, had, last = {}, [], {}
    for name, (label, weight, *more) in wanted.items():
        one = copy.copy(a)
        one.kind, one.name, one.weight, one.usable = "item", name, weight, "usable" in more
        try:
            last = _item(one, fw, by, root, label)
        except ForgeError as e:
            if "already" not in str(e):
                raise
            had.append(name)
            continue
        done[name] = last.get("file")
    out = {"kind": "items", "resource": res.path.as_posix(), "framework": fw, "added": done, **({"dry_run": True} if a.dry_run else {})}
    if had:
        out["there_already"] = had
    if done:
        out["then"] = last["then"]
        out["notes"] = [f"the items have no pictures yet: <item>.png, square; `fivemforge add item <name> --server {a.server} --image <png>` copies one for a new item"]
    out["not_checked"] = "nothing was run on a server"
    return out


def _sql_file(a, root: Path, statements: list[str], after: str) -> dict:
    text = f"-- {a.kind} {a.name}, made by fivemforge. Safe to run again.\n" + "\n".join(statements) + "\n"
    path = root / "sql" / f"{a.kind}-{a.name}.sql"
    if not a.dry_run:
        write_text(path, text)
    return {"sql": text, **({"dry_run": True} if a.dry_run else {"file": str(path)}), "then": after}


def _both(a, first, second) -> tuple[dict, dict]:
    """Two edits that belong together: both are tried without writing before the first one is written."""
    if not a.dry_run:
        a.dry_run = True
        try:
            first(), second()
        finally:
            a.dry_run = False
    return first(), second()


def _entry(a, path: Path, table, value, style: str = "['{}']", field=None) -> dict:
    if not path.is_file():
        raise ForgeError(f"{path} does not exist", "this version of the framework keeps its data elsewhere; `fivemforge survey` shows what is there")
    lead, step = ct.indent_of(path, table)
    body = ct.lua(value, 0, step, key="x" if not isinstance(value, dict) or len(value) < 5 else "")
    entry = lead + ((f"{style.format(a.name)} = " if field is None else "") + body).replace("\n", "\n" + lead)
    return {**ct.insert(path, table, a.name, entry, field, a.dry_run), "entry": entry}


def _groups(text: str | None) -> dict | None:
    if not text:
        return None
    out = {}
    for part in text.split(","):
        name, _, grade = part.strip().partition(":")
        if not name or (grade and not grade.isdigit()):
            raise ForgeError(f"cannot read the group {part!r}", 'write "police:2,ambulance" (name:lowest grade)')
        out[name] = int(grade or 0)
    return out


def _known_groups(fw, by, groups) -> list[str]:
    """Groups named by the caller that this server's Lua files do not define."""
    res = {"qbox": "qbx_core", "qbcore": "qb-core"}.get(fw)
    if not res or not groups:
        return []
    known = set()
    for f, t in (("jobs", "Jobs"), ("gangs", "Gangs")):
        known |= set(ct.table_keys(by[res].path / "shared" / f"{f}.lua", t if fw == "qbcore" else None))
    return [g for g in groups if g not in known]


# ---- jobs and gangs ------------------------------------------------------------------------------------------------------

def _job(a, fw, by, root, label) -> dict:
    rows = ct.grades(a.grades or "")
    gang = a.kind == "gang"
    if a.name in ("admin", "mod", "god") and fw in ("ox", "nd"):
        raise ForgeError(f"a group called {a.name!r} becomes an admin group on this framework", "choose another key; ox_core and ND_Core turn groups into group.<name> principals")
    note = [] if any(r["boss"] for r in rows) else ["no grade is marked boss: nobody can hire or manage; add :boss to the top grade"]
    if fw == "esx":
        if gang:
            raise ForgeError("ESX has no gangs", "make a job, or use a second-job resource", next="fivemforge add job --help")
        st = [ct.upsert("jobs", {"name": a.name, "label": label, **({"type": a.type} if a.type else {})}, ["name"]),
              f"DELETE FROM `job_grades` WHERE `job_name` = {ct.sql(a.name)};",
              "INSERT INTO `job_grades` (`job_name`, `grade`, `name`, `label`, `salary`, `skin_male`, `skin_female`) VALUES\n  " + ",\n  ".join(
                  f"({ct.sql(a.name)}, {r['grade']}, {ct.sql('boss' if r['boss'] else re.sub(r'[^a-z0-9]+', '_', r['name'].lower()))}, {ct.sql(r['name'])}, "
                  f"{r['payment']}, '{{}}', '{{}}')" for r in rows) + ";"]
        if a.society:
            st += [ct.upsert(t, {"name": f"society_{a.name}", "label": label, "shared": 1}, ["name"]) for t in ("addon_account", "addon_inventory", "datastore")]
            note.append(f"register it on every start of the job's resource: TriggerEvent('esx_society:registerSociety', '{a.name}', '{a.name}', "
                        f"'society_{a.name}', 'society_{a.name}', 'society_{a.name}', {{ type = 'private' }})")
        if a.type:
            note.append("the column jobs.type exists since ESX 1.13.5; on an older database leave --type out")
        return {**_sql_file(a, root, st, "import the file, then `refreshjobs` in the server console (or restart the server)"),
                "notes": note + ["ESX calls the managing grade `boss`; esx_society checks that name", "running the file again resets the job's grades to these"]}
    if fw == "nd":
        st = [ct.upsert("nd_groups", {"name": a.name, "label": label, "isJob": 0 if gang else 1}, ["name"]),
              f"DELETE FROM `nd_group_ranks` WHERE `group_name` = {ct.sql(a.name)};",
              "INSERT INTO `nd_group_ranks` (`group_name`, `label`, `weight`, `isBoss`) VALUES\n  " + ",\n  ".join(
                  f"({ct.sql(a.name)}, {ct.sql(r['name'])}, {r['grade'] + 1}, {int(r['boss'])})" for r in rows) + ";"]
        return {**_sql_file(a, root, st, "import the file and restart the server"), "notes": note + ["ND_Core pays no salaries by itself"]}
    if fw == "ox":
        if len(a.name) > 20:
            raise ForgeError("ox_core group names have at most 20 characters", "choose a shorter key")
        st = [ct.upsert("ox_groups", {"name": a.name, "label": label, "type": "gang" if gang else a.type or "job", "hasAccount": 1}, ["name"]),
              f"DELETE FROM `ox_group_grades` WHERE `group` = {ct.sql(a.name)};",
              "INSERT INTO `ox_group_grades` (`group`, `grade`, `label`, `accountRole`) VALUES\n  " + ",\n  ".join(
                  f"({ct.sql(a.name)}, {r['grade'] + 1}, {ct.sql(r['name'])}, {ct.sql('owner' if r['boss'] else None)})" for r in rows) + ";"]
        return {**_sql_file(a, root, st, "import the file and restart the server"),
                "notes": note + ["ox_core grades start at 1", "ox_core pays no salaries by grade; a paycheck is a script's job"]}
    value = {"label": label}
    if not gang:
        value.update(type=a.type, defaultDuty=True, offDutyPay=a.off_duty_pay)
    g = {}
    for r in rows:
        row = {"name": r["name"]}
        if r["boss"]:
            row["isboss"] = True
            if fw == "qbox":
                row["bankAuth"] = True
        if not gang:
            row["payment"] = r["payment"]
        g[r["grade"] if fw == "qbox" else str(r["grade"])] = row
    value["grades"] = g
    file, table = ("gangs", "Gangs") if gang else ("jobs", "Jobs")
    core = by["qbx_core" if fw == "qbox" else "qb-core"]
    other = ct.table_keys(core.path / "shared" / f"{'jobs' if gang else 'gangs'}.lua", None if fw == "qbox" else ("Jobs" if gang else "Gangs"))
    if a.name in other:
        note.append(f"a {'job' if gang else 'gang'} has the same name; permission checks by group name then match both")
    def entry():
        return _entry(a, core.path / "shared" / f"{file}.lua", None if fw == "qbox" else table, value)
    if a.boss_at:
        done, menu = _both(a, entry, lambda: _boss_menu(a, fw, by, gang))
        done["boss_menu"] = menu
    else:
        done = entry()
    if not a.boss_at and any(r["boss"] for r in rows):
        note.append('the boss has no menu yet: --boss-at "x, y, z" when adding, or ' + (
            "exports.qbx_management:RegisterBossMenu in a script" if fw == "qbox" else "a line in qb-management/config.lua"))
    return {**done,
            "then": f"restart the server (restarting {core.name} alone logs players out), then /set{a.kind} <id> {a.name} {len(rows) - 1}", "notes": note}


def _boss_menu(a, fw, by, gang: bool) -> dict:
    name = "qbx_management" if fw == "qbox" else "qb-management"
    if name not in by:
        raise ForgeError(f"--boss-at needs {name}", "it is not in this folder; leave --boss-at out")
    c = ct.coords(a.boss_at)
    if fw == "qbcore":
        return _entry(a, by[name].path / "config.lua", "GangMenus" if gang else "BossMenus", [ct.vec(c[:3], "vector3")])
    return _entry(a, by[name].path / "config/server.lua", (None, "menus"),
                  {"coords": ct.vec(c[:3]), "size": ct.Raw("vec3(1.5, 1.5, 1.5)"), "rotation": c[3] if len(c) > 3 else 0.0, "type": "gang" if gang else "job"})


_gang = _job


# ---- items ----------------------------------------------------------------------------------------------------------------

def _item_rows(a, label) -> tuple[dict, dict, str]:
    """The item as ox_inventory, qb-core and ESX keep it."""
    weight = a.weight if a.weight is not None else 100
    ox = {"label": label, "weight": weight, "stack": False if a.unique else None, "close": True if a.usable else None, "description": a.description}
    qb = {"name": a.name, "label": label, "weight": weight, "type": "item", "image": f"{a.name}.png", "unique": a.unique, "useable": a.usable,
          "shouldClose": True, "description": a.description or ""}
    kilos = max(1, round(weight / 1000)) if weight >= 1000 else 1
    return ox, qb, ct.upsert("items", {"name": a.name, "label": label, "weight": kilos, "rare": 0, "can_remove": 1}, ["name"])


SHIPPED = """# Items

| Inventory | Entries | Pictures |
|---|---|---|
| ox_inventory, on any framework | `ox_inventory-items.lua` into `ox_inventory/data/items.lua` | `images/` into `ox_inventory/web/images` |
| QBCore with qb-inventory | `qb-core-items.lua` into the table in `qb-core/shared/items.lua` | `images/` into `qb-inventory/html/images` |
| ESX without ox_inventory | import `esx-items.sql`, then type `refreshitems` in the server console | the folder of your inventory |

Restart the server after that.
"""


def _shipped_item(a, label) -> dict:
    """The item as files of a resource that others install: they copy what their inventory needs."""
    res = Path(a.ship).resolve()
    if not (res / "fxmanifest.lua").is_file():
        raise ForgeError(f"no fxmanifest.lua in {res.name}", "--for takes the folder of one resource")
    if a.image and not Path(a.image).is_file():
        raise ForgeError(f"no such file: {a.image}", "give a PNG file")
    ox, qb, esx = _item_rows(a, label)
    folder, sql = res / "install", res / "install/esx-items.sql"
    entries = {
        name: f"    ['{a.name}'] = " + ct.lua(row, key="x").replace("\n", "\n    ")
        for name, row in (("ox_inventory-items.lua", ox), ("qb-core-items.lua", qb))
    }
    for write in (False, True)[: 1 if a.dry_run else 2]:  # a name that is there already stops the first round, before anything is written
        for name, entry in entries.items():
            if write and not (folder / name).is_file():
                write_text(folder / name, "return {\n}\n")
            if (folder / name).is_file():
                ct.insert(folder / name, None, a.name, entry, dry=not write)
                (folder / f"{name}.bak").unlink(missing_ok=True)
    if not a.dry_run:
        if not (folder / "README.md").is_file():
            write_text(folder / "README.md", SHIPPED)
        write_text(sql, (read_text(sql) if sql.is_file() else "") + esx + "\n")
        if a.image:
            (folder / "images").mkdir(exist_ok=True)
            shutil.copyfile(a.image, folder / "images" / f"{a.name}.png")
    return {
        "kind": "item", "name": a.name, "entries": {**entries, sql.name: esx}, **({"dry_run": True} if a.dry_run else {"folder": str(folder)}),
        "then": "install/README.md says what goes where; link it in the README of the resource",
        **({} if a.image else {"notes": [f"no picture yet: --image <square png>, or {a.name}.png in install/images/"]}),
        "not_checked": "nothing was run on a server",
    }


def _item(a, fw, by, root, label) -> dict:
    ox, notes = by.get("ox_inventory"), []
    if a.name != a.name.lower():
        raise ForgeError("item names are lower case", a.name.lower())
    ox_row, qb_row, esx_row = _item_rows(a, label)
    if ox:
        if a.usable:
            notes.append(f"make it do something, on every framework: `server = {{ export = 'myresource.{a.name}' }}` in the entry; the export gets (event, item, inventory, slot), "
                         "one is used up unless `consume = 0`, and with `consume` set a framework's own usable-item callback is no longer called")
        out = _entry(a, ox.path / "data" / "items.lua", None, ox_row)
        images, then = ox.path / "web" / "images", "restart ox_inventory (items are read at start)"
        if a.name in {k.lower() for k in ct.table_keys(ox.path / "data" / "weapons.lua", None)}:
            notes.append("a weapon has the same name")
    elif fw == "qbcore":
        out = _entry(a, by["qb-core"].path / "shared" / "items.lua", "Items", qb_row)
        inv = by.get("qb-inventory")
        images, then = inv.path / "html" / "images" if inv else None, "restart the server (qb-core holds the item list)"
        if a.usable:
            notes.append(f"make it do something: QBCore.Functions.CreateUseableItem('{a.name}', function(source, item) ... end) on the server")
    elif fw == "esx":
        out = _sql_file(a, root, [esx_row],
                        "import the file, then `refreshitems` in the server console")
        notes.append("ESX without ox_inventory counts weight in its own units (Config.MaxWeight), not grams")
        if a.usable:
            notes.append(f"make it do something: ESX.RegisterUsableItem('{a.name}', function(source) ... end) on the server")
        then, images = out["then"], by["esx_inventory"].path / "web" / "images" if "esx_inventory" in by else None
    else:
        raise ForgeError("no inventory with a known item list here", "ox_core and ND_Core use ox_inventory; put it into the server's resources folder")
    if a.image:
        src = Path(a.image)
        if not src.is_file():
            raise ForgeError(f"no such file: {a.image}", "give a PNG file")
        w, h = ct.picture(src)
        if w != h or w > 512:
            notes.append(f"the picture is {w}x{h}; square and at most 256 pixels looks right and loads fast")
        if images and not a.dry_run:
            images.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, images / f"{a.name}.png")
            out["image"] = str(images / f"{a.name}.png")
        elif not images:
            notes.append("the inventory's picture folder was not found; copy the picture there yourself")
    elif images and not (images / f"{a.name}.png").is_file():
        notes.append(f"no picture yet: {a.name}.png goes into {images.relative_to(root) if images.is_relative_to(root) else images}")
    return {**out, "then": then, "notes": notes}


# ---- vehicles in the dealership ------------------------------------------------------------------------------------------------

def _vehicle(a, fw, by, root, label) -> dict:
    if a.price is None or a.price < 0:
        raise ForgeError("a shop vehicle needs --price", "a whole number, 0 or more")
    longest = {"esx": 60, "qbcore": 50, "qbox": 50}.get(fw, 60)
    if len(a.name) > longest:
        raise ForgeError(f"the model name has {len(a.name)} characters, the owned-vehicle table holds {longest}", "rename the model")
    dealer = {"esx": "esx_vehicleshop", "qbcore": "qb-vehicleshop", "qbox": "qbx_vehicleshop"}.get(fw, "")
    kind, notes = owned.for_sale(a.name, by, dealer, root)
    kind, category = a.type or kind, a.category or "sports"
    other = owned.other_shop(dealer, by, f"{{ model = '{a.name}', price = {a.price}, category = {ct.sql(category.title())} }}") if dealer else None
    notes += [other] if other else []
    if not a.category:
        notes.append("no --category given: sports")
    if fw == "qbcore":
        value = {"model": a.name, "name": label, "brand": a.brand, "price": a.price, "category": category, "type": kind, "shop": a.shop or "pdm"}
        return {**_entry(a, by["qb-core"].path / "shared" / "vehicles.lua", "Vehicles", value, field="model"),
                "then": "restart the server; the dealer resource reads the list at start", "notes": notes, "done_when": owned.SOLD}
    if fw == "qbox":
        value = {"name": label, "brand": a.brand, "model": a.name, "price": a.price, "category": category, "type": kind, "hash": ct.Raw(f"`{a.name}`")}
        style = "{}" if re.fullmatch(r"[a-z_]\w*", a.name) else "['{}']"
        def entry():
            return _entry(a, by["qbx_core"].path / "shared" / "vehicles.lua", None, value, style)
        if a.shop and "qbx_vehicleshop" not in by:
            raise ForgeError("--shop needs qbx_vehicleshop", "it is not in this folder; leave --shop out")
        if a.shop:
            done, done["dealer"] = _both(a, entry, lambda: _entry(a, by["qbx_vehicleshop"].path / "config" / "shared.lua", (None, "vehicles", "models"), a.shop, style))
        else:
            done = entry()
            notes += [] if other else ["sold where its category is sold, else at the default dealer (qbx_vehicleshop/config/shared.lua); "
                                       "--shop <dealer> sets one"]
        return {**done, "then": "restart the server", "notes": notes, "done_when": owned.SOLD}
    if fw == "esx":
        if kind not in ("automobile", "bike"):
            notes.append("esx_vehicleshop saves all it sells with type car, and garages for boats or aircraft do not list those: sell it with "
                         "`fivemforge new vehicle-shop`")
        return {**_sql_file(a, root, [f"INSERT IGNORE INTO `vehicle_categories` (`name`, `label`) VALUES ({ct.sql(category)}, {ct.sql(category.title())});",
                                      ct.upsert("vehicles", {"name": label, "model": a.name, "price": a.price, "category": category}, ["model"])],
                            "import the file and restart esx_vehicleshop"), "notes": notes, "done_when": owned.SOLD}
    raise ForgeError(f"{'ox_core' if fw == 'ox' else 'ND_Core'} ships no dealership", "sell cars from a shop script" + (
        "; ox_core must know the model first: an admin runs /parsevehicles in the game with debug on" if fw == "ox" else ""),
            next="fivemforge new vehicle-shop myshop")


# ---- a car that belongs to somebody -----------------------------------------------------------------------------------------------

def _owned_vehicle(a, fw, by, root, label) -> dict:
    got = owned.give(a.name, fw, by, a.character, a.plate, a.garage, a.props, a.type, a.server)
    if "statements" in got:
        a.name += "-" + got["plate"].replace(" ", "")  # a file per car
        done = _sql_file(a, root, got.pop("statements"),
                         "import the file and look at the row it shows; a garage lists the car the next time it is opened")
    else:
        done = {"lua": got.pop("lua"), "then": "run it once on the server: in a server script, or on a test server with the next command"}
        done["next"] = f'fivemforge live lua "{done["lua"]}"'
    return {"character": a.character, **got, **done, "done_when": owned.OWNED}


# ---- shops and stashes (ox_inventory) --------------------------------------------------------------------------------------------

def _ox(by) -> Path:
    if "ox_inventory" not in by:
        raise ForgeError("shops and stashes from data files need ox_inventory", "with qb-inventory a script opens them: exports['qb-inventory']:CreateShop / :OpenInventory",
                         next='fivemforge api "open stash"')
    return by["ox_inventory"].path / "data"


def _shop(a, fw, by, root, label) -> dict:
    data = _ox(by)
    if not a.sells or not a.at:
        raise ForgeError("a shop needs --sells and --at", 'for example --sells "water:10,bread:5" --at "25.7,-1347.3,29.5"')
    stock, known = [], {k.lower() for f in ("items", "weapons") for k in ct.table_keys(data / f"{f}.lua", None)}
    for t in ("Weapons", "Components", "Ammo"):
        known |= _nested(data / "weapons.lua", t)
    for part in a.sells.split(","):
        name, _, price = part.strip().partition(":")
        if not name or not price.isdigit():
            raise ForgeError(f"cannot read {part.strip()!r}", 'write "item:price", separated by commas')
        stock.append({"name": name, "price": int(price)})
    missing = [s["name"] for s in stock if s["name"].lower() not in known]
    if missing:
        raise ForgeError(f"ox_inventory has no item {', '.join(missing)}", "add it first",
                         next=f"fivemforge add item {missing[0]} --server {a.server}")
    groups = _groups(a.group)
    places = [ct.vec(ct.coords(x)[:3]) for x in a.at]
    value = {"name": label, "groups": groups, "blip": None if groups else {"id": 59, "colour": 69, "scale": 0.8}, "inventory": stock, "locations": places,
             "targets": [{"loc": p, "length": 1.0, "width": 1.0, "heading": 0.0, "minZ": round(ct.coords(x)[2] - 1, 2), "maxZ": round(ct.coords(x)[2] + 1, 2),
                          "distance": 1.5} for p, x in zip(places, a.at)]}
    unknown = _known_groups(fw, by, groups)
    return {**_entry(a, data / "shops.lua", None, value, "{}"), "then": "restart ox_inventory",
            "notes": ["`locations` serves servers without ox_target, `targets` those with it"] + [f"no job or gang {g!r} here" for g in unknown]}


def _nested(path: Path, name: str) -> set[str]:
    """Keys of one inner table, for data files that return { Weapons = { ... } }."""
    from .. import luaparse as lp
    from ..util import read_text
    t = ct.find_table(lp.parse(read_text(path)), None) if path.is_file() else None
    inner = next((v for k, v in t.items if k is not None and k.k == "Str" and k.value == name and v.k == "Table"), None) if t else None
    return {k.lower() for k in ct.keys(inner)} if inner else set()


def _stash(a, fw, by, root, label) -> dict:
    data = _ox(by)
    if len(a.at) != 1:
        raise ForgeError("a stash needs one --at", 'for example --at "452.3,-991.4,30.7"')
    c, groups = ct.coords(a.at[0]), _groups(a.group)
    value = {"coords": ct.vec(c[:3]), "target": {"loc": ct.vec(c[:3]), "length": 1.2, "width": 1.2, "heading": int(c[3]) if len(c) > 3 else 0,
                                                 "minZ": round(c[2] - 1, 2), "maxZ": round(c[2] + 1, 2), "label": f"Open {label}"},
             "name": a.name, "label": label, "owner": a.owner, "slots": a.slots, "weight": a.weight or 100000, "groups": groups}
    notes = [f"no job or gang {g!r} here" for g in _known_groups(fw, by, groups)]
    if not groups and not a.owner:
        notes.append("everyone can open this stash: give --group or --owner")
    if a.owner:
        notes.append("per player means a slot of its own, not a lock: a modified client can ask ox_inventory for somebody else's. For valuables open it from the server "
                     "(forceOpenInventory) after your own check")
    return {**_entry(a, data / "stashes.lua", None, value, field="name"), "then": "restart ox_inventory", "notes": notes}
