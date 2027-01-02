"""A complete server folder for development: configuration, permissions, resources in start order, database schema, README.

Framework code comes from the pinned sets in frameworks.py, copied, never linked: a server folder stands on its own.
The defaults are for one PC (loopback, 8 slots, not listed); README.md in the new folder says what a public server changes.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from .. import frameworks, scaffold
from ..resources import find_resources
from ..util import PKG, ForgeError, read_text, replace_retry, write_text
from . import EDITIONS, cfg, database, quote, save_settings
from .process import KEY_PAGE

DEVLOGIN = PKG / "live" / "qb-devlogin"
IGNORE = shutil.ignore_patterns(".git*", ".commit", ".vscode", ".editorconfig", "node_modules")

CFX = "libs/cfx/[managers]/{0}"
OX = {"[ox]": ["libs/oxmysql", "libs/ox_lib", "libs/cfxlua-require", "libs/ox_target", "libs/ox_inventory"]}
MAP = "libs/cfx/[gamemodes]/[maps]/fivem-map-hipster"

# category -> sources below <home>/frameworks; a source ending in /* copies every folder in it
LAYOUT = {
    "none": {"[cfx]": [CFX.format("mapmanager"), CFX.format("spawnmanager"), "libs/cfx/[gamemodes]/basic-gamemode", MAP]},
    "ox": {**OX, "[core]": ["ox/ox_core"]},
    "esx": {"[cfx]": [CFX.format("spawnmanager")], "[standalone]": ["libs/oxmysql"], "[core]": ["esx/esx_core/[core]/*"]},
    "qbcore": {"[cfx]": [CFX.format("mapmanager"), CFX.format("spawnmanager"), "libs/cfx/[gamemodes]/basic-gamemode", "libs/cfx/[system]/baseevents"],
               "[standalone]": ["libs/oxmysql", "qbcore/PolyZone"],
               "[qb]": ["qbcore/qb-core", "qbcore/qb-target", "qbcore/qb-inventory", "qbcore/qb-weapons", "qbcore/qb-menu", "qbcore/qb-input"]},
    "qbox": {"[cfx]": [CFX.format("mapmanager"), CFX.format("spawnmanager"), "libs/cfx/[system]/baseevents"], **OX,
             "[qbx]": ["qbox/qbx_core", "qbox/qbx_vehicles", "qbox/qbx_vehiclekeys", "qbox/qbx_garages"]},
    "own": {"[cfx]": [CFX.format("spawnmanager")], **OX},  # the core itself comes from the template `framework`
}
START = {
    "none": ["mapmanager", "spawnmanager", "basic-gamemode", "fivem-map-hipster"],
    "ox": ["oxmysql", "ox_lib", "ox_core", "ox_target", "ox_inventory"],
    "esx": ["spawnmanager", "oxmysql", "esx_lib", "es_extended", "[core]"],
    "qbcore": ["mapmanager", "spawnmanager", "basic-gamemode", "baseevents", "oxmysql", "PolyZone", "qb-core", "qb-target", "qb-inventory", "[qb]"],
    "qbox": ["mapmanager", "spawnmanager", "baseevents", "oxmysql", "ox_lib", "qbx_core", "ox_target", "ox_inventory", "[qbx]"],
    "own": ["spawnmanager", "oxmysql", "ox_lib", "core", "ox_target", "ox_inventory", "[core]"],
}
SQL = {
    "ox": ["ox/ox_core/sql/install.sql"],
    "esx": ["esx/esx_core/[SQL]/legacy.sql"],
    "qbcore": ["qbcore/recipe/qbcore.sql"],
    "qbox": ["qbox/recipe/qbox.sql", "qbox/qbx_core/qbx_core.sql", "qbox/qbx_vehicles/vehicles.sql"],
}
TITLE = {"none": "no framework", "ox": "ox_core with ox_lib, ox_target and ox_inventory", "esx": "ESX Legacy", "qbcore": "QBCore", "qbox": "Qbox",
         "own": "a core of its own with ox_lib, ox_target and ox_inventory"}

OX_ACE = """# ox_lib creates commands with permissions
add_ace resource.ox_lib command.add_ace allow
add_ace resource.ox_lib command.remove_ace allow
add_ace resource.ox_lib command.add_principal allow
add_ace resource.ox_lib command.remove_principal allow
"""
ACE = {
    "none": "",
    "ox": OX_ACE,
    "esx": """add_principal group.admin group.user

# es_extended hands out groups and stops resources that clash with it
add_ace resource.es_extended command.add_ace allow
add_ace resource.es_extended command.add_principal allow
add_ace resource.es_extended command.remove_principal allow
add_ace resource.es_extended command.stop allow
""",
    "qbcore": """# qb-core registers its commands with permissions
add_ace resource.qb-core command allow

# QBCore groups: god contains admin, admin contains mod
add_ace qbcore.god command allow
add_principal qbcore.god group.admin
add_principal qbcore.god qbcore.admin
add_principal qbcore.admin qbcore.mod
""",
    "qbox": """add_ace group.admin admin allow
add_ace group.mod mod allow
add_principal group.admin group.mod

add_ace resource.qbx_core command allow
""" + OX_ACE,
    "own": """# the core gives characters the principals group.<job> and group.<job>:<grade>
add_ace resource.core command.add_principal allow
add_ace resource.core command.remove_principal allow

""" + OX_ACE,
}
SETTINGS = {
    "none": "",
    "ox": 'setr ox:locale "en"\nsetr inventory:framework "ox"\nsetr inventory:target true\nset ox:createDefaultAccount 1\n',
    "esx": 'setr esx:locale "en"\n',
    "qbcore": 'setr qb_locale "en"\n\n# true: interactions through qb-target instead of markers\nsetr UseTarget true\n',
    "qbox": """setr ox:locale "en"
setr qb_locale "en"
setr inventory:framework "qbx"
setr inventory:target true
setr inventory:police ["police", "bcso", "sasp"]

# resources written for QBCore run on Qbox through this bridge
setr qbx:enableBridge "true"
set qbx:enableQueue "true"
set qbx:max_jobs_per_player 1
set qbx:max_gangs_per_player 1
""",
    "own": 'setr ox:locale "en"\nsetr inventory:framework "core"\nsetr inventory:target true\n',
}
ADMIN = """# Who may do what. `fivemforge server admin add fivem:<number>` writes the line below for you.
# Join once: `fivemforge live players` or the server log shows the number.
# add_principal identifier.fivem:1234567 group.admin

add_ace group.admin command allow
add_ace group.admin command.quit deny
"""
GRANTS = """
# Only these resources can read the database login. Any other gets an empty answer without an error, so add a line for
# each resource that opens the database by itself. Those that go through oxmysql need none.
"""
CONFIG = """# {name}: {title}, {edition} server
#
# The server runs this file from top to bottom. A resource reads its settings when it starts, so settings stand above
# the ensure lines. After a change: fivemforge check . and fivemforge server scan .

# ---- Network: this PC only -------------------------------------------------------------------
# For players from outside use 0.0.0.0. README.md lists what else to change first.
endpoint_add_tcp "127.0.0.1:{port}"
endpoint_add_udp "127.0.0.1:{port}"
{lan}
# Up to 48 slots are free. 10 or fewer also stream custom clothing without a subscription, 8 or fewer allow local evaluation.
sv_maxClients 8

# An empty value keeps the server out of the public list. Name, tags and banner of a listed server are set
# at https://portal.cfx.re/servers, not here.
sv_master1 ""
sv_hostname "{name}"

# ---- Secrets: licence key, database ------------------------------------------------------------
# Git ignores this file. secrets.example.cfg shows what belongs in it.
exec secrets.cfg

# ---- Game ----------------------------------------------------------------------------------------
{game}
# OneSync, which every current framework needs, is on by default. `set onesync on` is only for old server programs. A current one
# answers it with a warning.

# ---- Protection -------------------------------------------------------------------------------------
sv_scriptHookAllowed false

{lockdown}
# ---- Permissions ------------------------------------------------------------------------------------
exec permissions.cfg
{settings}
# ---- Resources: libraries, framework, your own --------------------------------------------------
# chat is part of the server and starts by itself.
{ensures}

# your own resources
ensure [local]
"""
LOCK = {
    True: """# Clients cannot create script entities, and cannot write replicated state. Create vehicles and props on the server.
set sv_entityLockdown relaxed
setr sv_stateBagStrictMode true
""",
    False: """# Stricter settings to try once your scripts create entities on the server. {title} itself writes replicated
# state from the client, so strict state bags break parts of it.
# set sv_entityLockdown relaxed
# setr sv_stateBagStrictMode true
"""}
GAME = {
    "legacy": "# Clients get the newest game build unless this line names an older one: fivemforge guide server-cfg\n# sv_enforceGameBuild 3889\n",
    "enhanced": """# Enhanced always runs the newest game build.
# sv_devMode gives everyone who joins developer tools and limits the server to 8 players. Remove it on a public server.
sv_devMode true
""",
}
SECRETS = """# Copy to secrets.cfg, which Git ignores. Never send this file to anyone.

# Create a free key at {page}
sv_licenseKey ""
{db}"""
DB = """
# mysql://user:password@host:3306/database
# Letters and digits only in the password, or write the other characters as %40, %3A, %2F.
# `fivemforge db start` fills this in when it runs a local MariaDB for this server.
set mysql_connection_string ""
"""
GITIGNORE = """# secrets
secrets.cfg

# written by the server and the forge
.fivemforge/
.console-history
.id
*.handshake.key
cache/
crashes/
db/
local-database/
logs/
mariadb/
profiler/
"""


def _readme(name: str, framework: str, edition: str, port: int, sql: list[str]) -> str:
    into = f"; then `fivemforge db import . {' '.join(sql)}`" if sql else ""
    db = f"""
2. Database. With `fivemforge setup mariadb` installed, `fivemforge db start .` runs a MariaDB for this server on 127.0.0.1 and
   writes the connection string into `secrets.cfg`{into}.
   With a MariaDB or MySQL of your own, create a database, {"import the files from `sql/` in that order and " if sql else ""}write the
   connection string yourself.""" if framework != "none" else ""
    n = 3 if db else 2
    extra = {
        "qbcore": "\n`qb-devlogin` puts every player straight into a test character, because QBCore waits for a character resource. "
        "It is for development only.\n"
        "A real server replaces it with qb-multicharacter, qb-spawn, qb-apartments and a clothing resource from https://github.com/qbcore-fivem.\n",
        "qbox": "\nqbx_core shows its own character selection. New characters look like the default ped until a clothing resource such as "
        "illenium-appearance is added.\n",
        "esx": "\nes_extended stops resources that clash with it, mapmanager and basic-gamemode among them. Do not add those.\n",
        "ox": "\nox_core shows its own character selection.\n",
        "own": "\nThe framework is `resources/[core]/core`: its README has the API, `core_miner` beside it is an example of a job. "
        "Both are your own code. The core makes its tables at the first start. Scripts for it: "
        "`fivemforge new shop myshop --in \"resources/[local]\" --set framework=own`.\n",
    }.get(framework, "")
    return f"""# {name}

FiveM server ({edition}), {TITLE[framework]}. Made for development on one PC.

## First start

1. Licence key. A person creates a free key at {KEY_PAGE} and writes it into `secrets.cfg`.{db}
{n}. `fivemforge server start .`, then connect in the F8 console of the game: `connect 127.0.0.1:{port}`
{n + 1}. Rights for yourself: join once, then `fivemforge server admin add 1`, 1 being your number on the server.

Without a key you can still run `fivemforge check .`, `fivemforge server scan .` and `fivemforge boot .`.
{extra}
## Folders

- `server.cfg`, `permissions.cfg`: settings, committed. `secrets.cfg`: key and passwords, ignored by Git.
- `resources/[local]/`{" and `resources/[core]/`" if framework == "own" else ""}: your own resources. The other folders hold code of others; replace them as a whole when you update.
{"- `sql/`: the schema, in import order." + chr(10) if sql else ""}
## Going public

1. `endpoint_add_tcp` and `endpoint_add_udp` to `0.0.0.0:{port}`; open that port for TCP and UDP in the firewall.
   From then on: `fivemforge server start . --public`.
2. Remove what is for development only: `fivemforge live remove .`{", `qb-devlogin`" if framework == "qbcore" else ""}\
{", and the line sv_devMode" if edition == "enhanced" else ""}.
3. Raise `sv_maxClients`, remove `sv_master1 ""`, fill in name, tags and banner at https://portal.cfx.re/servers.
4. A database user that owns this one database only, never root, and a daily dump.
5. `fivemforge check . --strict` and `fivemforge server scan .` without errors, `fivemforge server advisories .` without a hit.
6. Run it under txAdmin for restarts, bans and backups: `fivemforge guide txadmin`
"""


def _copy(sources: list[str], dest: Path) -> None:
    for src in sources:
        base = frameworks.root() / src.removesuffix("/*")
        for p in sorted(base.iterdir()) if src.endswith("/*") else [base]:
            if p.is_dir():
                shutil.copytree(p, dest / p.name, ignore=IGNORE)


def create(folder: Path, framework: str = "none", edition: str = "legacy", name: str | None = None, port: int = 30120, live: str | None = None) -> dict:
    folder = Path(folder).resolve()
    if live and not (Path(live) / "server.cfg").is_file():
        raise ForgeError(f"no server.cfg in {live}", "--live takes the folder that holds the server.cfg of the live server")
    _may(folder, framework, edition, port)
    name = re.sub(r'["\r\n;]', "", name or folder.name).strip() or "FiveM server"
    # Built beside it and renamed at the end: what stands under the name is whole, also after a power cut.
    part = folder.with_name(folder.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    try:
        sql = _build(part, framework, edition, name, port)
        if folder.is_dir():
            folder.rmdir()      # it is empty
        replace_retry(part, folder, 20)      # a virus scanner looks into thousands of new files, and holds the folder meanwhile
    finally:
        shutil.rmtree(part, ignore_errors=True)
    from . import samegame

    if live:
        save_settings(folder, live=str(Path(live).resolve()))
    return {**_made(folder, framework, edition, sql), **samegame.match(folder, Path.cwd())}


def _may(folder: Path, framework: str, edition: str, port: int) -> None:
    if edition not in EDITIONS or framework not in LAYOUT:
        raise ForgeError(f"unknown edition or framework: {edition}, {framework}", "legacy or enhanced; none, own, ox, esx, qbcore or qbox")
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise ForgeError(f"{folder} is not empty", "name a new folder; the forge never writes into an existing server")
    if not 1024 <= port <= 65535:
        raise ForgeError(f"port {port} cannot be used", "1024 to 65535; 30120 is the usual one")
    if any(p.name == "resources" for p in folder.parents):
        raise ForgeError("a server cannot stand inside a resources folder", "choose a folder outside of it")
    sets = ["libs"] + ([framework] if framework not in ("none", "own") else [])
    absent = [s for s in sets if not frameworks.probe(s)["ready"]]
    if absent:
        cmd = "fivemforge setup " + " ".join(absent)
        raise ForgeError(f"not downloaded yet: {', '.join(absent)}", cmd, next=cmd)


def _build(folder: Path, framework: str, edition: str, name: str, port: int) -> list[str]:
    """Every file of the server; the names of the .sql files."""
    folder.mkdir(parents=True)
    _resources(folder, framework)
    sql = []
    for i, src in enumerate(SQL.get(framework, []), 1):
        sql.append(f"sql/{i:02d}_{Path(src).name}")
        write_text(folder / sql[-1], database.portable(read_text(frameworks.root() / src))[0].lstrip())
    write_text(folder / "server.cfg", _config(framework, edition, name, port))
    write_text(folder / "permissions.cfg", _permissions(folder, framework))
    text = SECRETS.format(page=KEY_PAGE, db=DB if framework != "none" else "")
    write_text(folder / "secrets.example.cfg", text)
    write_text(folder / "secrets.cfg", text.replace("# Copy to secrets.cfg, which Git ignores. Never send this file to anyone.",
                                                    "# Git ignores this file. Never send it to anyone."), private=True)
    write_text(folder / ".gitignore", GITIGNORE)
    write_text(folder / "README.md", _readme(name, framework, edition, port, sql))
    save_settings(folder, edition=edition, framework=framework if framework not in ("none", "own") else None, third_party=list(LAYOUT[framework]))
    return sql


def _resources(folder: Path, framework: str) -> None:
    for category, sources in LAYOUT[framework].items():
        _copy(sources, folder / "resources" / category)
    local = folder / "resources" / "[local]"
    local.mkdir(parents=True)
    (local / ".gitkeep").touch()
    if framework == "qbcore":
        shutil.copytree(DEVLOGIN, local / DEVLOGIN.name)
    if framework == "qbox":  # the recipe's item list holds the items the Qbox resources use
        shutil.copyfile(frameworks.root() / "qbox/recipe/items.lua", folder / "resources/[ox]/ox_inventory/data/items.lua")
    if framework == "own":
        scaffold.create("framework", "core", folder / "resources")
        shutil.copytree(folder / "resources/[core]/core/ox_inventory", folder / "resources/[ox]/ox_inventory/modules/bridge/core")


def _config(framework: str, edition: str, name: str, port: int) -> str:
    own = SETTINGS[framework]
    return CONFIG.format(
        name=name, title=TITLE[framework], edition="Enhanced" if edition == "enhanced" else "Legacy", port=port,
        game=GAME[edition].rstrip("\n") + "\n", lan="set sv_registerMulticastDns false\n",
        lockdown=LOCK[framework in ("none", "own")].format(title=TITLE[framework]),
        settings=f"\n# ---- Framework ----------------------------------------------------------------------------------------\n{own}" if own else "",
        ensures="\n".join(f"ensure {x}" for x in START[framework]))


def _permissions(folder: Path, framework: str) -> str:
    own = ACE[framework]
    readers = [r.name for r in find_resources(folder / "resources") if "mysql_connection_string" in cfg.script_text(r)]
    grants = GRANTS + "".join(f"add_convar_permission {r} read mysql_connection_string\n" for r in readers) if readers else ""
    return ADMIN + ("" if not own or own.startswith("add_") else "\n") + own + grants


def _made(folder: Path, framework: str, edition: str, sql: list[str]) -> dict:
    where = quote(folder)
    out = {"server": str(folder), "framework": framework, "edition": edition, "resources": len(find_resources(folder / "resources"))}
    if framework == "none":
        out["no_libraries"] = "no database and no menus. With a core of your own and both: fivemforge server create <folder> --framework own"
    if sql:
        out["sql"] = sql
    out["a_person_must"] = f"create a licence key at {KEY_PAGE} and write it into secrets.cfg; everything below works without it"
    out["next"] = [
        f"fivemforge check {where}" + (" --edition enhanced" if edition == "enhanced" else ""),
        f"fivemforge server scan {where}",
        f"fivemforge boot {where}" + (f" --framework {framework}" if framework not in ("none", "own") else ""),
        *([f"fivemforge db start {where}"] if framework != "none" else []),
        *([f"fivemforge db import {where} {' '.join(sql)}"] if sql else []),
        f"fivemforge server start {where}",
    ]
    return out
