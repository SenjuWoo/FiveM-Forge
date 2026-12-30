"""fxmanifest.lua: what the server refuses, what it silently ignores, what is missing on disk."""
from __future__ import annotations

import re
from difflib import get_close_matches
from pathlib import PurePosixPath

from .. import luaparse as lp
from ..flow import Code
from ..repair import above, at_end, below, close, gone, on_line
from ..resources import COMMON_KEYS, KNOWN_KEYS, is_glob
from ..util import read_text
from . import checker, rule
from .names import lost_names

FX_VERSIONS = ("cerulean", "bodacious", "adamant")
GAMES = ("gta5", "gta5enhanced", "rdr3", "common")  # gta5enhanced: Cfx.re's own maps name it next to gta5
DATA_FILES = set("""ACTION_TABLE_DEFINITIONS ALTERNATE_VARIATIONS_FILE AMBIENT_PED_MODEL_SET_FILE AMBIENT_PROP_MODEL_SET_FILE
AMBIENT_VEHICLE_MODEL_SET_FILE AMB_PROCEDURAL_BLOOD_FILE AUDIO_CURVEDATA AUDIO_DYNAMIXDATA AUDIO_GAMEDATA AUDIO_SOUNDDATA AUDIO_SPEECHDATA
AUDIO_SYNTHDATA AUDIO_WAVEPACK CARCOLS_FILE CARCOLS_GEN9_FILE CARMODCOLS_GEN9_FILE CFX_PSEUDO_CACHE CFX_PSEUDO_ENTRY CLIP_SETS_FILE COMBAT_BEHAVIOUR_OVERRIDE_FILE CONDITIONAL_ANIMS_FILE
CONTENT_UNLOCKING_META_FILE DLC_ITYP_REQUEST DLC_POP_GROUPS DLC_SCRIPT_METAFILE DLC_WEAPON_PICKUPS DRIVER_RULES_STD_FILE EVENTS_OVERRIDE_FILE
EXPLOSIONFX_FILE EXPLOSION_INFO_FILE EXPRESSION_SETS_FILE EXTRA_FOLDER_MOUNT_DATA EXTRA_TITLE_UPDATE_DATA FACIAL_CLIPSET_GROUPS_FILE
GEN9_EXCLUSIVE_ASSETS_VEHICLES_FILE GTXD_PARENTING_DATA HANDLING_FILE INTERIOR_PROXY_ORDER_FILE LEVEL_STREAMING_FILE LOADOUTS_FILE MOVE_NETWORK_DEFS MP_STATS_DISPLAY_LIST_FILE
MP_STATS_UI_LIST_FILE NM_TUNING_FILE OVERLAY_INFO_FILE PEDSTREAM_FILE PED_BOUNDS_FILE PED_BRAWLING_STYLE_FILE PED_COMPONENT_SETS_FILE
PED_DAMAGE_APPEND_FILE PED_DAMAGE_OVERRIDE_FILE PED_FIRST_PERSON_ALTERNATE_DATA PED_FIRST_PERSON_ASSET_DATA PED_METADATA_FILE PED_OVERLAY_FILE
PED_PERCEPTION_FILE PED_PERSONALITY_FILE PED_TASK_DATA_FILE POPSCHED_FILE PTFXASSETINFO_FILE PTXCLIPREGIONS_FILE SCALEFORM_DLC_FILE
SCALEFORM_PREALLOC_FILE SCENARIO_INFO_FILE SCENARIO_POINTS_FILE SCENARIO_POINTS_OVERRIDE_FILE SCENARIO_POINTS_OVERRIDE_PSO_FILE
SCENARIO_POINTS_PSO_FILE SCRIPTFX_FILE SCRIPT_BRAIN_FILE SHOP_PED_APPAREL_META_FILE SP_STATS_DISPLAY_LIST_FILE SP_STATS_UI_LIST_FILE
STREAMING_REQUEST_LISTS_FILE TATTOO_SHOP_DLC_FILE TEXTFILE_METAFILE TIMECYCLEMOD_FILE TRAINCONFIGS_FILE TRAINTRACK_FILE VEHICLEEXTRAS_FILE
VEHICLE_CAMERA_OFFSETS_FILE VEHICLE_LAYOUTS_FILE VEHICLE_METADATA_FILE VEHICLE_POPULATION_FILE VEHICLE_SHOP_DLC_FILE VEHICLE_VARIATION_FILE VFXVEHICLEINFO_FILE WEAPONCOMPONENTSINFO_FILE
WEAPONINFO_FILE WEAPONINFO_FILE_PATCH WEAPON_ANIMATIONS_FILE WEAPON_METADATA_FILE WEAPON_SHOP_INFO_METADATA_FILE ZONEBIND_FILE""".split())
# Names whose hash equals that of a real type. They work, but nobody can tell what they do.
TWINS = {f"FIVEM_LOVES_YOU_{h}": real for h, real in {
    "341B23A2F0E0F131": "DLC_POP_GROUPS", "9605D14551590909": "POPGRP_FILE_PATCH", "4B38E96CC036038F": "EVENTS_OVERRIDE_FILE", "1F764C843460150": "IPLCULLBOX_METAFILE",
    "399915A5EEB45A2B": "SCENARIO_POINTS_OVERRIDE_FILE", "A9E8B9F6EEB35186": "SCENARIO_POINTS_OVERRIDE_PSO_FILE", "DB4D236636684A3F": "SCENARIO_POINTS_FILE",
    "A01627E3E5FC490A": "DRIVER_RULES_STD_FILE", "447B37BE29496FA0": ""}.items()}
DATA_FILES |= {"POPGRP_FILE_PATCH", "IPLCULLBOX_METAFILE", *TWINS}
PLURALS = {f"{k}s" for k in KNOWN_KEYS} | {"dependencies"}
PATH_KEYS = ("client_script", "server_script", "shared_script", "file", "ui_page", "loadscreen")
SERVER_FILE = re.compile(r"(^|/)(server|sv)(/|[_.-]|$)|(^|/)[^/]*[_.-](server|sv)\.(lua|js)$", re.I)
PRIVATE = re.compile(r"(^|/)(\.env[^/]*|\.git/.*|[^/]*\.sql|[^/]*\.cfg|secrets?\.[a-z]+|credentials?\.[a-z]+|[^/]*\.pem|[^/]*\.key)$", re.I)

rule("MANIFEST-BROKEN", "error", "fxmanifest.lua does not run or contains something that is no directive",
     "The server runs the manifest as Lua. A syntax error keeps the resource from being found at all; `name = value` sets a variable and adds nothing.")
rule("MANIFEST-VERSION", "error", "fx_version or game is missing or not a value the server accepts",
     "Without a known fx_version, or with a game that is not this one, the server refuses to start the resource.")
rule("MANIFEST-PLURAL", "error", "A plural directive with a single string is ignored",
     "The trailing s is only removed when the value is a table: client_scripts 'a.lua' is stored as client_scripts, which nothing reads.")
rule("MANIFEST-FILE", "error", "The manifest names a file that does not exist",
     "The server prints `could not find client_script `x``, goes on without it, and everything the file defines is nil.")
rule("MANIFEST-CASE", "error", "The manifest spells a file name in another case than the disk",
     "Windows finds it, a Linux server does not. Most hosts run Linux.")
rule("MANIFEST-GLOB", "warning", "A pattern in the manifest matches no file",
     "Patterns that match nothing give no message at all. A folder that waits for its files is fine; a misspelled one or another file ending is not.")
rule("MANIFEST-STAR", "error", "A `*` in the name of a folder finds nothing",
     "FXServer cuts off the last sign before the slash: `apps/*/server.lua` matches no file, and nothing says so. `**/` goes into the folders.")
rule("MANIFEST-VALUE", "error", "A manifest value that is neither text nor a number",
     "The Legacy server stops reading the manifest at true, false, nil or a table inside a table, starts the resource with what came before, and prints nothing.")
rule("MANIFEST-TWICE", "warning", "A script that two entries match runs twice",
     "The server does not notice that 'config.lua' is also in '*.lua'. Every event handler, command and thread in the file then exists twice.")
rule("MANIFEST-KEY", "warning", "A directive nothing reads, usually a typo", "Unknown names are stored as metadata without a message.")
rule("MANIFEST-STALE", "info", "A directive the platform no longer reads",
     "Legacy has had only Lua 5.4 since June 2025 and only Node 22 since February 2026; Enhanced has one of each too, newer ones. mono_rt2 scripts have been skipped since 30 June 2026.")
rule("MANIFEST-NO-VERSION", "info", "No version directive", "Update checks and security advisories compare it.")
rule("MANIFEST-SCRIPT-TYPE", "error", "A script entry no runtime loads",
     "Only .lua, .js and .net.dll files are run. TypeScript and other sources have to be built first.")
rule("MANIFEST-DATA-FILE", "error", "A data_file line the game ignores",
     "data_file needs a type the game knows, in capitals, and a path. Only the log of the client says so: `Could not add data_file`, on Enhanced `Unknown data file type`.")
rule("MANIFEST-DATA-UNPACKED", "error", "A data_file that clients never download",
     "data_file only says how to load a file. The file itself has to be in files {} as well, except a .ytyp in stream/.")
rule("SERVER-FILE-SHIPPED", "warning", "Server code or private data is sent to every player",
     "Everything in client_scripts, shared_scripts and files is downloaded and can be read. Secrets, prices and checks in it are public.")
rule("CLIENT-FILE", "error", "A client script reads a file that is not sent to clients",
     "LoadResourceFile and require on the client only see files listed in files {} or a client or shared script entry. They return nil otherwise.")
rule("DEPENDENCY", "warning", "Another resource is used but not declared as a dependency",
     "Resources start in config order. Without the declaration this one can start first, and a restart of the other one does not restart this one.")
rule("SCRIPT-UNUSED", "info", "A Lua file that nothing loads", "It is in no script entry and no code mentions it.")


def _near(word: str, known, cutoff: float = 0.8) -> str:
    hit = get_close_matches(word, list(known), 1, cutoff)
    return hit[0] if hit else ""


@checker
def manifest(ctx):
    res, m = ctx.res, ctx.manifest
    where = res.manifest_path.name
    for p in m.problems:
        text = p["message"]
        if "syntax error" in text or "not a manifest directive" in text or "assigns a variable" in text:
            ctx.report("MANIFEST-BROKEN", where, p["line"], text, "directives look like: name 'value'  or  name { 'a', 'b' }")
    if any("syntax error" in p["message"] for p in m.problems):
        return
    computed = {p["message"].split(":")[0] for p in m.problems}
    conditional = any("not read" in p["message"] for p in m.problems)
    if where == "__resource.lua":
        ctx.report("MANIFEST-STALE", where, 1, "__resource.lua is the old manifest; new features need fxmanifest.lua",
                   "rename it to fxmanifest.lua, replace resource_manifest_version with: fx_version 'cerulean' and game 'gta5'",
                   "warning" if res.scripts("client") or res.scripts("server") else "info")  # a map works with either
    else:
        version(ctx, m, where, computed, conditional)
    if ctx.legacy:
        for x in m.odd:
            fix = f"{x['name']} '{x['value']}'" if x["value"] in ("true", "false") else "text or a number, or no line at all"
            ctx.report("MANIFEST-VALUE", where, x["line"], f"`{x['name']}` gets {x['value']}: everything below this line is not read", fix, safe=True,
                       edit=[on_line(where, x["line"], x["value"], f"'{x['value']}'")] if x["value"] in ("true", "false") else None)
    keys(ctx, m, where)
    missing: dict[str, list] = {}  # path -> (who names it, line, what else is known, fix): one missing file is one finding
    paths(ctx, res, m, where, missing)
    twice(ctx, res, where)
    data_files(ctx, res, m, where, missing)
    for path, rows in missing.items():
        named = list(dict.fromkeys(r[0] for r in rows))
        ctx.report("MANIFEST-FILE", where, rows[0][1], f"{' and '.join(named)} '{path}' does not exist{rows[0][2]}", rows[0][3] or "add the file, or remove the line")


def version(ctx, m, where, computed, conditional):
    fx = m.first("fx_version")
    if fx is None and "fx_version" not in computed and not conditional:
        ctx.report("MANIFEST-VERSION", where, 1, "no fx_version: the server refuses to start this resource", "fx_version 'cerulean'",
                   edit=[above(where, 1, "fx_version 'cerulean'")], safe=True)
    elif fx is not None and fx not in FX_VERSIONS:
        ctx.report("MANIFEST-VERSION", where, m.meta["fx_version"][0].line, f"unknown fx_version {fx!r}", "fx_version 'cerulean'",
                   edit=[on_line(where, m.meta["fx_version"][0].line, fx, "cerulean")], safe=True)
    games = m.meta.get("game", [])
    names = [g.value for g in games]
    if not games and "game" not in computed and "games" not in computed and not conditional and "games" not in m.meta:
        ctx.report("MANIFEST-VERSION", where, 1, "no game: the server refuses to start this resource", "game 'gta5'", safe=True,
                   edit=[below(where, m.meta["fx_version"][0].line, "game 'gta5'") if "fx_version" in m.meta else above(where, 1, "game 'gta5'")])
    for g in games:
        if g.value not in GAMES and not (g.value == "gta4" and "gta5" in names):  # the first resources of Cfx.re name both
            ctx.report("MANIFEST-VERSION", where, g.line, f"unknown game {g.value!r}", "game 'gta5'")
    if "common" in names and len(set(names)) > 1:
        ctx.report("MANIFEST-VERSION", where, games[0].line, "`common` together with a specific game is refused", "game 'common'")
    elif names and not {"gta5", "common"} & set(names) and set(names) <= set(GAMES) and (ctx.legacy or "rdr3" in names):
        ctx.report("MANIFEST-VERSION", where, games[0].line, f"game '{names[0]}' only: a FiveM server refuses to start it", "games { 'gta5', ... }", "warning")
    if "version" not in m.meta and "version" not in computed:
        last = max((e.line for k in ("fx_version", "game", "author", "description", "name") for e in m.meta.get(k, [])), default=0)
        ctx.report("MANIFEST-NO-VERSION", where, 1, "no version", "version '1.0.0'", edit=[below(where, last, "version '1.0.0'")] if last else None, safe=True)


def keys(ctx, m, where):
    for key, entries in m.meta.items():
        base, line = key.removesuffix("_extra"), entries[0].line
        if base in PLURALS and base not in KNOWN_KEYS:
            one = "dependency" if base == "dependencies" else base[:-1]
            ctx.report("MANIFEST-PLURAL", where, line, f"`{base} '{entries[0].value}'` is ignored: the plural form needs a table", f"{one} '{entries[0].value}'",
                       edit=[on_line(where, line, base, one)], safe=True)
        elif key == "mono_rt2":
            ctx.report("MANIFEST-STALE", where, line, "mono_rt2 ended on 2026-06-30: the server skips these C# scripts",
                       "remove mono_rt2 and build the .net.dll against CitizenFX.Core (Mono v1)", "error")
        elif key == "lua54" and any(k.startswith("escrow_ignore") for k in m.meta):
            pass  # a resource made for escrow: a support page of Cfx.re still lists it, see `guide escrow`
        elif key in ("lua54", "node_version", "resource_manifest_version") and where == "fxmanifest.lua":
            ctx.report("MANIFEST-STALE", where, line, f"`{key}` does nothing any more", f"remove the {key} line",
                       edit=[gone(where, x) for x in _directives(ctx.res, key, whole=True)], safe=True)
        elif base not in KNOWN_KEYS and base not in COMMON_KEYS and not base.startswith("fx_"):
            hit = _near(base, KNOWN_KEYS | PLURALS, 0.82)
            if hit and base not in Code.of(ctx.run).metadata_read:
                ctx.report("MANIFEST-KEY", where, line, f"unknown directive `{base}`, did you mean `{hit}`?", f"{hit} '{entries[0].value}'",
                           edit=[on_line(where, x, base, hit) for x in _directives(ctx.res, base)], safe=close(base, hit))
    pages = m.meta.get("ui_page", [])
    if len(pages) > 1:
        ctx.report("MANIFEST-KEY", where, pages[1].line, f"two ui_page lines; only `{pages[0].value}` is used", "keep one ui_page and switch views inside the page")


def _directives(res, key: str, whole: bool = False) -> list[int]:
    """The lines that begin with this word; whole: and hold nothing but it and its value."""
    rest = r"\s*\(?\s*(?:'[^']*'|\"[^\"]*\")\s*\)?\s*;?\s*(?:--.*)?$" if whole else r"\b"
    return [i for i, line in enumerate(read_text(res.manifest_path).split("\n"), 1) if re.match(rf"\s*{key}{rest}", line)]


def paths(ctx, res, m, where, missing):
    names = set(res.files)
    lower = {f.lower(): f for f in res.files}
    waiting: list = []  # patterns of folders that are still empty
    lost: dict[str, list] = {}  # reason -> patterns without a file
    for key in PATH_KEYS:
        for e in m.meta.get(key, []):
            value = e.value.replace("\\", "/").removeprefix("./").lstrip("/")
            if "://" in value or e.value.startswith("@") or not value:
                if e.value.startswith("@"):
                    external(ctx, e, key, where)
                continue
            if key.endswith("_script") and not re.search(r"(\.lua|\.js|\.net\.dll|\*|\})$" if ctx.legacy else r"(\.lua|\.js|\.dll|\*|\})$", value, re.I):
                what = ("TypeScript has to be compiled" if value.endswith((".ts", ".tsx")) else
                        "Legacy only loads assemblies that end in .net.dll; one built for Enhanced is checked with --edition enhanced"
                        if value.lower().endswith(".dll") else "no runtime loads this file type")
                ctx.report("MANIFEST-SCRIPT-TYPE", where, e.line, f"{key} '{value}': {what}", "list the built .js file" if ".ts" in value else "")
                continue
            if is_glob(value):
                *folders, name = value.split("/")
                deep = "/".join(["**" if "*" in part or "?" in part else part for part in folders] + [name])
                if deep != value and res.expand(deep) and not res.expand(value):
                    ctx.report("MANIFEST-STAR", where, e.line, f"{key} '{value}' finds nothing: a star works in the name of a file, not of a folder",
                               f"{key} '{deep}'", edit=[on_line(where, e.line, value, deep)])
                elif not res.expand(value):
                    why, fix = no_match(res, m, value)
                    if why:
                        lost.setdefault(built(res, value) or why, []).append((key, e, fix))
                    else:
                        waiting.append(e)
                elif key in ("client_script", "shared_script", "file"):
                    shipped(ctx, res, key, e, where, res.expand(value))
                continue
            path = value.split("?")[0].split("#")[0] if key in ("ui_page", "loadscreen") else value
            if path in names or path.startswith("node_modules/") or "/." in f"/{path}" and (res.path / path).is_file():
                if key in ("client_script", "shared_script", "file"):
                    shipped(ctx, res, key, e, where, [path])
            elif path.lower() in lower:
                ctx.report("MANIFEST-CASE", where, e.line, f"{key} '{path}' is `{lower[path.lower()]}` on disk; Linux servers do not find it", f"{key} '{lower[path.lower()]}'",
                           edit=[on_line(where, e.line, path, lower[path.lower()])], safe=True)
            elif not (res.path / path).is_file():
                hit = _near(path, names, 0.75)
                names_of = (
                    lost_names(ctx).get(key.removesuffix("_script"), [])
                    if key != "shared_script"
                    else list(dict.fromkeys(x for v in lost_names(ctx).values() for x in v))
                )
                gone = ""
                if names_of and path.endswith(".lua"):
                    some = ", ".join(names_of[:6]) + (", ..." if len(names_of) > 6 else "")
                    gone = f"; {len(names_of)} name{'s' if len(names_of) > 1 else ''} the other scripts use may come from it: {some}"
                missing.setdefault(path, []).append((key, e.line, f"{built(res, path)}{gone}", how_built(res, path) or (f"{key} '{hit}'" if hit else "")))
    for why, rows in lost.items():
        key, e, fix = rows[0]
        which = f"'{e.value}' matches" if len(rows) == 1 else f"'{e.value}' and {len(rows) - 1} more match"
        sent = key == "file" and all(r[1].value.startswith("stream/") for r in rows)
        ctx.report("MANIFEST-GLOB", where, e.line, f"{key} {which} no file{why}",
                   f"{key} '{fix}'" if fix else "remove the line: stream/ is sent without it" if sent else "correct the pattern, or remove the line",
                   "info" if sent else None)
    if waiting:
        some = ", ".join(f"'{e.value}'" for e in waiting[:4]) + (", ..." if len(waiting) > 4 else "")
        ctx.report(
            "MANIFEST-GLOB",
            where,
            waiting[0].line,
            f"{'patterns' if len(waiting) > 1 else 'a pattern'} without a file yet: {some}",
            "put the files there, or remove the line",
            "info",
        )
    for key in ("ui_page", "loadscreen"):
        for e in m.meta.get(key, [])[:1]:
            page = e.value.split("?")[0].removeprefix("./")
            if "://" not in page and page in names and page not in res.client_files():
                folder = PurePosixPath(page).parent.as_posix()  # its whole folder too, unless scripts of the server or sources lie there
                clean = folder != "." and f"{folder}/package.json" not in names and not any(f.startswith(folder + "/") and f.endswith(".lua") for f in names)
                with_page = [page, f"{folder}/**/*"] if clean else [page]
                ctx.report("CLIENT-FILE", where, e.line, f"{key} '{page}' is not in files, so clients get an empty page", f"files {{ {', '.join(repr(x) for x in with_page)} }}",
                           edit=[at_end(where, *(f"file '{x}'" for x in with_page))], safe=True)


PLACEHOLDER = re.compile(r"(^|/)(readme[^/]*|license[^/]*|\.[^/]*|placeholder[^/]*|put[^/]*here[^/]*|thumbs\.db|desktop\.ini)$", re.I)


def no_match(res, m, value: str) -> tuple[str, str]:
    """(what is wrong, a better pattern) for a pattern without a file; ('', '') when its folder only waits for files."""
    folder = re.split(r"[*?\[]", value, maxsplit=1)[0].rpartition("/")[0]
    if not folder:
        return "", ""
    rest, folders = value[len(folder):], {str(p) for f in res.files for p in PurePosixPath(f).parents} - {"."}
    if folder not in folders:
        hit = next((f for f in folders if f.lower() == folder.lower()), "") or _near(folder, folders, 0.75)
        if (res.path / folder).is_dir() and hit.lower() != folder.lower():
            return "", ""
        return f": there is no folder {folder}" + (f", only {hit}" if hit else ""), f"{hit}{rest}" if hit else ""
    inside = [f for f in res.files if f.startswith(folder + "/") and not PLACEHOLDER.search(f)]
    taken = {f for key in PATH_KEYS for e in m.meta.get(key, []) if is_glob(e.value) or e.value in inside for f in res.expand(e.value)}
    left = [f for f in inside if f not in taken]
    if not left:
        return "", ""
    return f": {folder} holds {', '.join(f.rpartition('/')[2] for f in left[:3])}{', ...' if len(left) > 3 else ''}", ""


def twice(ctx, res, where):
    said = set()
    for side in ("server", "client"):
        first: dict[str, int] = {}
        for f in res.script_files(side, ctx.others, repeats=True):
            chunk = f["chunk"]
            if chunk in first and chunk not in said and not f.get("missing"):
                said.add(chunk)
                ctx.report("MANIFEST-TWICE", where, f["line"], f"{f['rel']} runs twice on the {side}: line {first[chunk]} already loads it",
                           "one entry per file: a name of its own, or the pattern",
                           "info" if re.search(r"(^|/)(locales?|lang\w*|i18n)/", f["rel"]) else None)  # it only fills the same table again
            first.setdefault(chunk, f["line"])


def built(res, value: str) -> str:
    """Why a UI file is missing: it has not been built."""
    folder = value.split("/")[0]
    if folder and (res.path / folder / "package.json").is_file():
        return f"; the page is not built yet: run its build in {folder}/"
    return "; the page is not built yet: run its build" if re.search(r"(^|/)(dist|build)/", value) and (res.path / "package.json").is_file() else ""


def how_built(res, value: str) -> str:
    """The commands that make a page out of its sources."""
    if not built(res, value):
        return ""
    folder = value.split("/")[0] if (res.path / value.split("/")[0] / "package.json").is_file() else ""
    root = res.path / folder
    tool = "pnpm" if (root / "pnpm-lock.yaml").is_file() else "bun" if (root / "bun.lock").is_file() or (root / "bun.lockb").is_file() else "npm"
    return f"in {folder or 'the resource folder'}: {tool} install, then {tool} run build"


def external(ctx, e, key, where):
    owner, _, rel = e.value[1:].partition("/")
    other = ctx.others.get(owner)
    if other and rel and not other.expand(rel):
        ctx.report("MANIFEST-FILE", where, e.line, f"{key} '{e.value}': `{owner}` has no file {rel}", f"look into {owner} for its name now, or remove the line")
    elif other and rel and key in ("client_script", "shared_script") and other.manifest_path:
        given = other.client_files()
        if kept := [f for f in other.expand(rel) if f not in given]:
            ctx.report("MANIFEST-FILE", where, e.line, f"{key} '{e.value}': `{owner}` does not give {kept[0]} to players, so the script is missing in their game",
                       f"add '{kept[0]}' to files {{}} of {owner}")


def shipped(ctx, res, key, e, where, hits):
    if "server_only" in ctx.manifest.meta:
        return
    code = Code.of(ctx.run)
    private = [f for f in hits if PRIVATE.search(f)]
    if private:
        ctx.report("SERVER-FILE-SHIPPED", where, e.line, f"{key} '{e.value}' sends {', '.join(private[:3])} to every player", "name the folders the client needs")
        return
    server = {f["rel"] for f in code.rows(res, "server")} - {f["rel"] for f in code.rows(res, "client")} if key == "file" else set()
    leaked = [f for f in hits if (f in server or key == "client_script" and SERVER_FILE.search(f) and f.endswith((".lua", ".js")))
            and not re.search(r"client|shared|config|locale|lang", f, re.I)]
    if leaked:
        ctx.report("SERVER-FILE-SHIPPED", where, e.line, f"{key} '{e.value}' sends server code to every player: {', '.join(sorted(leaked)[:3])}",
                   "list client files only; server code belongs in server_scripts")


def asked_by_name(ctx, path: str) -> bool:
    """The client takes only the name out of a DLC_ITYP_REQUEST: the ytyp may lie in any folder of stream/, in another resource or in the game."""
    from ..maps import models
    name = path.rsplit("/", 1)[-1].lower()
    return models.vanilla("ytyp", name.removesuffix(".ytyp")) or any(
        f.startswith("stream/") and f.lower().endswith("/" + name) for r in {ctx.name: ctx.res, **ctx.others}.values() for f in r.files)


def data_files(ctx, res, m, where, missing):
    sent = None
    for i, e in enumerate(m.meta.get("data_file", [])):
        kind = e.value.upper()
        if kind not in DATA_FILES:
            hit = _near(kind, DATA_FILES, 0.85)
            ctx.report("MANIFEST-DATA-FILE", where, e.line, f"unknown data_file type `{e.value}`" + (f", did you mean `{hit}`?" if hit else ""),
                       f"data_file '{hit}' '{e.extra or '...'}'" if hit else "", "error" if hit else "warning")
            continue
        if TWINS.get(kind):
            ctx.report("MANIFEST-DATA-FILE", where, e.line, f"`{kind}` is only a second spelling of {TWINS[kind]}", f"data_file '{TWINS[kind]}' '{e.extra or '...'}'", "info")
        elif kind != e.value and ctx.enhanced:
            ctx.report("MANIFEST-DATA-FILE", where, e.line, f"Enhanced skips `{e.value}`: the type has to be in capitals", f"data_file '{kind}' '{e.extra or '...'}'")
        if kind == "TEXTFILE_METAFILE":
            ctx.report("MANIFEST-DATA-FILE", where, e.line, "TEXTFILE_METAFILE is refused by the client", "add texts with AddTextEntry('LABEL', 'text')")
            continue
        if not isinstance(e.extra, (str, list)):
            if not any("second value" in p["message"] and p["line"] == e.line for p in m.problems):
                ctx.report("MANIFEST-DATA-FILE", where, e.line, f"data_file '{e.value}' has no path", f"data_file '{e.value}' 'data/file.meta'")
            continue
        for path in [e.extra] if isinstance(e.extra, str) else [x for x in e.extra if isinstance(x, str)]:
            path = path.replace("\\", "/").removeprefix("./")
            if kind.startswith("AUDIO_") and not is_glob(path):  # audio names leave out .dat151.rel or name a folder of .awc files
                continue
            hits = res.expand(path)
            if not hits:
                asks = kind == "DLC_ITYP_REQUEST"
                if path.startswith("@") or kind in ("EXTRA_FOLDER_MOUNT_DATA", "DLC_WEAPON_PICKUPS") or asks and not is_glob(path) and asked_by_name(ctx, path):
                    continue
                if is_glob(path):
                    ctx.report("MANIFEST-GLOB", where, e.line, f"data_file '{e.value}' '{path}' matches no file", "remove the line, or add the file",
                               "info" if asks else None)
                else:
                    missing.setdefault(path, []).append((f"data_file '{e.value}'", e.line, "", ""))
                continue
            if sent is None:
                sent = res.client_files()
            loose = [h for h in hits if h not in sent and not (h.startswith("stream/") and h.endswith(".ytyp"))]
            if loose:
                ctx.report("MANIFEST-DATA-UNPACKED", where, e.line, f"{', '.join(loose[:2])} is not in files, so clients never get it", f"files {{ '{path}' }}")


# ---- manifest against code ------------------------------------------------------------------------------------------------------

LOADERS = {"LoadResourceFile": 1, "require": 0, "lib.require": 0, "lib.load": 0, "lib.loadJson": 0}


@checker
def files_read(ctx):
    code = Code.of(ctx.run)
    side = code.side(ctx.res, "client")
    sent = None
    lower = {f.lower(): f for f in ctx.res.files}
    for s in side.scripts:
        if s.sides != {"client"}:
            continue
        for c in s.calls:
            at = LOADERS.get(lp.callee(c) or "")
            if at is None or len(c.args) <= at:
                continue
            if at == 1 and side.text(c.args[0], s) != ctx.name:
                continue
            path = side.text(c.args[at], s)
            if not path or "\0" in path or path.startswith("@") or at == 0 and lp.callee(c) == "require" and _defines(side, "require"):
                continue
            path = path.replace("\\", "/").lstrip("/")
            if at == 0:
                path = path.replace(".", "/") + (".json" if lp.callee(c) == "lib.loadJson" else ".lua")
            if sent is None:
                sent = ctx.res.client_files()
            if path in sent:
                continue
            if path in ctx.res.files:
                ctx.report("CLIENT-FILE", s.rel, c.line, f"{path} is not sent to clients, so this returns nil", f"files {{ '{path}' }}  -- in fxmanifest.lua")
            elif path.lower() in lower:
                ctx.report("MANIFEST-CASE", s.rel, c.line, f"'{path}' is `{lower[path.lower()]}` on disk; names are case-sensitive for clients", f"'{lower[path.lower()]}'",
                           edit=[on_line(s.rel, c.line, path, lower[path.lower()])], safe=True)


def _defines(side, name: str) -> bool:
    return any(name in s.globals for s in side.scripts)


@checker
def dependencies(ctx):
    """exports.other:fn() and @other/file.lua need other to be started first."""
    declared = {d.lstrip("@") for d in ctx.res.dependencies()} | {ctx.name} | set(ctx.manifest.values("provide"))
    declared |= {p for d in list(declared) if d in ctx.others and ctx.others[d].manifest_path for p in ctx.others[d].manifest.values("provide")}
    if "ox_lib" in ctx.manifest.meta or "ox_libs" in ctx.manifest.meta:
        declared.add("ox_lib")
    named = {v for k in ("dependency", "dependencie") for v in ctx.manifest.values(k)}
    for d in (queue := [d for d in named if d in ctx.others]):  # what a dependency depends on runs before it, so before this one too
        brings = [v for k in ("dependency", "dependencie") if ctx.others[d].manifest_path for v in ctx.others[d].manifest.values(k)]
        queue += [v for v in brings if v in ctx.others and v not in named]
        named |= set(brings)
    declared |= named
    where = ctx.res.manifest_path.name
    for side in ("shared", "server", "client"):
        for e in ctx.manifest.meta.get(f"{side}_script", []):
            owner = e.value[1:].split("/")[0] if e.value.startswith("@") else ""
            if owner and owner not in named and owner != ctx.name:
                named.add(owner)
                ctx.report("DEPENDENCY", where, e.line, f"'{e.value}' is loaded from `{owner}`, which is not a dependency", f"dependency '{owner}'", "info",
                           edit=[at_end(where, f"dependency '{owner}'")], safe=owner in ctx.others)
    code = Code.of(ctx.run)
    seen = set()
    for name in ("server", "client"):
        side = code.side(ctx.res, name)
        text = "\n".join(s.f.text for s in side.scripts)
        for s in side.listed:
            for c in s.calls:
                m = re.match(r"exports\.([^.:]+)[:.]\w", lp.callee(c) or "")
                if not m or m[1] in declared or m[1] in seen or c.owner.k == "Func":
                    continue  # inside a function the other resource may be optional or started by then
                seen.add(m[1])
                if not re.search(rf"GetResourceState\(\s*['\"]{re.escape(m[1])}['\"]", text) and not _guarded(c):
                    ctx.report("DEPENDENCY", s.rel, c.line, f"this runs while the file loads and needs `{m[1]}`, which is not a dependency", f"dependency '{m[1]}'  -- in fxmanifest.lua",
                               edit=[at_end(where, f"dependency '{m[1]}'")], safe=m[1] in ctx.others)


def _guarded(n) -> bool:
    while n.up is not None:
        if n.up.k == "If" or n.up.k == "Call" and lp.callee(n.up) in ("pcall", "xpcall") or n.up.k == "Bin" and n.up.op in ("and", "or"):
            return True
        if n.up.k in ("Chunk", "Block") and any(x.k == "If" and x.clauses[0][1][-1:] and x.clauses[0][1][-1].k == "Return" for x in n.up.body if x.line < n.line):
            return True  # `if not wanted then return end` stands above it
        n = n.up
    return False


@checker
def unused(ctx):
    code = Code.of(ctx.run)
    started = {f["rel"] for side in ("client", "server") for f in code.rows(ctx.res, side) if f["owner"] == ctx.name}
    files = [f for f in ctx.lua if f.rel not in started and not META.match(f.text)]
    if not files:
        return
    text = "\n".join(f.text for f in ctx.lua) + "\n".join(e.value for entries in ctx.manifest.meta.values() for e in entries)
    listed = {h for key in ("file", "escrow_ignore") for v in ctx.manifest.values(key) for h in ctx.res.expand(v)}
    readme = "\n".join(read_text(ctx.res.path / n) for n in ctx.res.files if re.match(r"(?:docs/|install/)?[\w .-]+\.(?:md|txt)\Z", n, re.I))
    for f in files:
        stem = PurePosixPath(f.rel).stem
        folder = PurePosixPath(f.rel).parent.name
        if (
            f.rel in listed
            or f"{stem}.lua" in readme
            or stem in ("init", "types", "server", "client", "shared")
            or re.match(r"(lib|libs|imports)/", f.rel)
            or re.search(rf"\b{re.escape(stem)}\b", text.replace(f.text, "", 1))
            or folder
            and re.search(rf"['\"/.]{re.escape(folder)}['\"/.]", text)
        ):
            continue
        ctx.report("SCRIPT-UNUSED", f.rel, 1, f"{f.rel} is in no script entry and nothing mentions it", "add it to the manifest or delete it")


META = re.compile(r"\A(?:\s*--[^\n]*\n)*?\s*---\s*@meta\b")


@checker
def type_files(ctx):
    """`---@meta` files describe functions for the editor; running one replaces the real functions with empty ones."""
    where = ctx.res.manifest_path.name
    for side in ("server", "client"):
        for row in Code.of(ctx.run).rows(ctx.res, side):
            f = next((f for f in ctx.lua if f.rel == row["rel"]), None) if row["owner"] == ctx.name else None
            if f and META.match(f.text):
                ctx.report(
                    "MANIFEST-SCRIPT-TYPE",
                    where,
                    row["line"],
                    f"{f.rel} starts with ---@meta: it holds type definitions for the editor, not code to run",
                    "take it out of the script entries",
                    "warning",
                )
