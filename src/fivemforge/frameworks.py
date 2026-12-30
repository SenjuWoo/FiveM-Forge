"""Real framework code for tests and lookups: ox_lib, oxmysql, ESX, QBCore, Qbox and the Cfx default resources.

Every set is pinned, downloaded once into <home>/frameworks/<set>/<resource> and never copied into a project.
Bump a pin here and in upstreams.json together, then run `fivemforge setup <set>` and the framework tests.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .util import ForgeError, download, extract, github_tar, home, replace_retry

GH = "https://github.com/"

# resource folder -> ("zip", url, sha256) or ("git", repo, commit[, subfolder])
SETS: dict[str, dict] = {
    "libs": {
        "unlocks": "ox_lib, oxmysql, chat and spawnmanager in test and boot",
        "size": "about 5 MB", "default": True, "core": [],
        "parts": {
            "ox_lib": ("zip", GH + "overextended/ox/releases/download/v3.43.2/ox_lib.zip", "3c5cd9642fd94c2783591781251ca5c9e579b9cc952b7572b00fcce1345a1008"),
            "oxmysql": ("zip", GH + "overextended/oxmysql/releases/download/v2.15.0/oxmysql.zip", "6208551bbc5fd9e907ea35324ada7da77a8f70a316942e5bf77019cf95f1a4c4"),
            "ox_target": ("zip", GH + "overextended/ox_target/releases/download/v1.18.1/ox_target.zip", "c404463199f5563399ff681b5e18641d8c9292d988c9c90b8e7e505b8e0768a7"),
            "ox_inventory": ("zip", GH + "overextended/ox_inventory/releases/download/v2.48.3/ox_inventory.zip", "514ee0eb4e666424bae73c5e6fc64dc696fa3b613fae7d36aa091c5210ebaef6"),
            "cfx": ("git", "citizenfx/cfx-server-data", "bb4991a608977650e59c647961dcf39d7ea98599", "resources"),
        },
    },
    "esx": {
        "unlocks": "tests against ESX Legacy (es_extended and its core resources)", "size": "about 11 MB", "core": ["es_extended", "esx_notify", "esx_textui"], "schema": ["esx_core/[SQL]/legacy.sql"], "convars": {"inventory:framework": "esx"},
        "parts": {"esx_core": ("git", "esx-framework/esx_core", "03c3fc7cf41c91663d24b55b7989bc12e39ebc98")},
    },
    "qbcore": {
        "unlocks": "tests against QBCore (qb-core, qb-inventory, qb-menu, qb-input, qb-target)", "size": "about 6 MB", "core": ["qb-core", "qb-target", "qb-inventory"], "schema": ["recipe/qbcore.sql"], "convars": {"inventory:framework": "qb"},
        "parts": {
            "qb-core": ("git", "qbcore-fivem/qb-core", "9b3cddcce93e5e12cbcf6b47b866b687d32ac7bf"),
            "qb-inventory": ("git", "qbcore-fivem/qb-inventory", "dc3d07fc60139de569df38c5ac178ed4cada4577"),
            "qb-menu": ("git", "qbcore-fivem/qb-menu", "d82abeeb758a0c7b48622dc5b6831dcd0ecd82c8"),
            "qb-input": ("git", "qbcore-fivem/qb-input", "379f8b7467709ea8a5dac3c800063e8118900297"),
            "qb-target": ("git", "qbcore-fivem/qb-target", "a3ea78b283421336e28198fb6f2142119f1b8f0a"),
            "qb-weapons": ("git", "qbcore-fivem/qb-weapons", "95be25450eef743bac1e97482bf6fedec8dfafc3"),
            "PolyZone": ("git", "mkafrin/PolyZone", "0f9003080706d61ff29b9b3db5332d407632d4df"),
            "recipe": ("git", "qbcore-fivem/txAdminRecipe", "578898ca7a4273e15bc7515b2f653dd3d7bcd5ce"),
        },
    },
    "qbox": {
        "unlocks": "tests against Qbox (qbx_core with its qb-core bridge, qbx_vehicles, qbx_vehiclekeys, qbx_garages)", "size": "about 3 MB", "core": ["qbx_core", "ox_target", "ox_inventory", "qbx_vehicles"], "schema": ["recipe/qbox.sql"], "convars": {"inventory:framework": "qbx"},
        "parts": {
            "qbx_core": ("zip", GH + "Qbox-project/qbx_core/releases/download/v1.25.0/qbx_core.zip", "09a81e43aba1315687d18ca646b5086d208fda2963bd1c76719749140422e856"),
            "qbx_vehicles": ("git", "Qbox-project/qbx_vehicles", "53aca143103cd1b505aacd9b66f8ac5d100d0a88"),
            "qbx_garages": ("git", "Qbox-project/qbx_garages", "5215769ebfbefe218f9ada46a8e0c69d2ace2959"),
            "qbx_vehiclekeys": ("git", "Qbox-project/qbx_vehiclekeys", "c756e1b24f86e747890af0d9d4ab14d5b0665253"),
            "recipe": ("git", "Qbox-project/txAdminRecipe", "49475039662d3177c96c520bfd0b37e049493399"),
        },
    },
    "nd": {
        "unlocks": "tests against ND_Core", "size": "about 1 MB", "core": ["spawnmanager", "ND_Core", "ox_inventory"], "schema": ["ND_Core/database/users.sql", "ND_Core/database/characters.sql", "ND_Core/database/vehicles.sql", "ND_Core/database/groups.sql", "ND_Core/database/group_ranks.sql", "ND_Core/database/moneylogs.sql"], "convars": {"inventory:framework": "nd"},
        "parts": {"ND_Core": ("git", "ND-Framework/ND_Core", "0e6caf7996fbf7a1d01f2d8f4eec2f4920f3343c")},
    },
    "ox": {  # the server half is TypeScript: test and boot run sim/shims/ox_core on top of its real Lua library
        "unlocks": "tests against ox_core's Lua library", "size": "about 2 MB", "core": ["ox_lib", "oxmysql", "ox_core", "ox_inventory"], "schema": ["ox_core/sql/install.sql"], "convars": {"inventory:framework": "ox"},
        "parts": {
            "ox_core": ("zip", GH + "overextended/ox_core/releases/download/v1.5.14/ox_core.zip", "ad343b943b6a9f0491d72712ed0013aaab9c3c967f8a4852f340ae18e3021fed"),
            "source": ("git", "overextended/ox_core", "09a02dd58eb2b962a9fe44b8532bebe21894567e"),  # for `api`: signatures of the TypeScript half
        },
    },
}
FRAMEWORKS = [k for k in SETS if k != "libs"]
CORES = {"es_extended": "esx", "qb-core": "qbcore", "qbx_core": "qbox", "ox_core": "ox", "ND_Core": "nd"}


def root() -> Path:
    return home() / "frameworks"


def _want(name: str) -> dict:
    return {k: v[2] for k, v in SETS[name]["parts"].items()}


def probe(name: str) -> dict:
    mark = root() / name / ".pins"
    if not mark.is_file():
        return {"ready": False, "fix": f"fivemforge setup {name}"}
    if json.loads(mark.read_text(encoding="utf-8")) != _want(name):
        return {"ready": True, "path": str(mark.parent), "version": "older pins", "fix": f"fivemforge setup {name}"}
    return {"ready": True, "path": str(mark.parent)}


def install(name: str) -> dict:
    spec, dest = SETS[name], root() / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".new.", dir=dest.parent) as td:
        new = Path(td) / name

        def one(item):
            part, src = item
            out = new / part
            if src[0] == "zip":
                arc = Path(td) / f"{part}.zip"
                download(src[1], arc, src[2])
                extract(arc, new)  # these archives hold the resource folder itself
            else:
                github_tar(src[1], src[2], out)
                if len(src) > 3:
                    tmp = Path(td) / f"{part}.sub"
                    replace_retry(out / src[3], tmp, 20)
                    shutil.rmtree(out)
                    replace_retry(tmp, out, 20)
        with ThreadPoolExecutor(6) as pool:
            list(pool.map(one, spec["parts"].items()))
        (new / ".pins").write_text(json.dumps(_want(name)), encoding="utf-8")
        old = Path(td) / "old"
        if dest.exists():
            replace_retry(dest, old)
        replace_retry(new, dest)
    return {"path": str(dest), "resources": sorted(spec["parts"])}


def library_dirs(framework: str | None = None) -> list[Path]:
    """Folders searched for dependencies after the project's own resources, the chosen framework first."""
    framework = None if framework == "none" else framework
    if framework and framework not in FRAMEWORKS:
        raise ForgeError(f"unknown framework {framework!r}", "one of: " + ", ".join(FRAMEWORKS))
    if framework and not probe(framework)["ready"]:
        raise ForgeError(f"{framework} is not downloaded", next=f"fivemforge setup {framework}")
    names = ([framework] if framework else []) + ["libs"] + ([] if framework else FRAMEWORKS)
    return [root() / n for n in names if (root() / n / ".pins").is_file()]


def core(framework: str) -> list[str]:
    return SETS[framework]["core"]


def schema(framework: str | None) -> list[str]:
    """The .sql files an owner imports before the first start."""
    return [(root() / framework / f).as_posix() for f in SETS[framework]["schema"]] if framework else []


def convars(framework: str | None) -> dict:
    """What the framework's own server.cfg sets with setr."""
    return SETS[framework].get("convars", {}) if framework else {}


def missing_hint(names: list[str]) -> str | None:
    """Which set to install for dependencies that were not found."""
    owner = {"es_extended": "esx", "esx_": "esx", "qb-": "qbcore", "qbx_": "qbox", "ox_": "libs", "oxmysql": "libs", "chat": "libs", "spawnmanager": "libs", "ND_Core": "nd", "ox_core": "ox"}
    want = sorted({s for n in names for k, s in owner.items() if n.startswith(k) and not (n == "ox_core" and s == "libs") and not probe(s)["ready"]})
    return "fivemforge setup " + " ".join(want) if want else None
