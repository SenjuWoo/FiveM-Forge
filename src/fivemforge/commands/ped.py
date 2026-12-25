"""ped: files of a ped to an add-on resource, and checks of ped resources."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from .. import reload
from ..registry import arg, command
from ..util import ForgeError, clip

ACTIONS = {
    "new": "a folder with name.yft, name.ymt and the models (packed or streamed) -> add-on resource with peds.meta",
    "info": "components, textures, props and triangles of the peds in a folder or resource",
    "check": "peds.meta, files, props and .ymt of a resource or a whole server",
}
UNPROVEN = "whether the ped loads, moves and animates in the game"


@command(
    "ped",
    "Make and check add-on peds: " + ", ".join(ACTIONS),
    "assets",
    args=[
        arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
        arg("what", nargs="*", help="folder or resource"),
        arg("--out", metavar="DIR", help="new: resource folder to write"),
        arg("--name", metavar="NAME", help="new: model name; a replacement for a ped of the game becomes a ped of its own this way"),
        arg("--gender", choices=["male", "female"], help="new: walk, gestures and voice; not needed when the folder has the ped's own peds.meta"),
        arg("--edition", choices=["legacy", "enhanced", "both"], default="legacy", help="which game the files are for"),
        arg("--full", action="store_true", help="every row"),
        arg("--force", action="store_true", help="replace existing output"),
    ],
    examples=[
        "fivemforge ped new downloads/hipster --name street_dancer --gender male --out resources/street_dancer",
        "fivemforge ped check resources",
        "fivemforge ped info resources/street_dancer",
    ],
    notes="Spawning, menus and saving a ped model: fivemforge guide peds",
)
def ped(a) -> dict:
    return {"new": _new, "info": _info, "check": _check}[a.action](a)


def _one(a) -> Path:
    if len(a.what) != 1:
        raise ForgeError(f"ped {a.action} needs one folder", ACTIONS[a.action], next="fivemforge ped --help")
    p = Path(a.what[0])
    if not p.is_dir():
        raise ForgeError(f"no folder {p}", "pass the folder that holds the files of the ped")
    return p


def _new(a) -> dict:
    from ..clothing import pack, peds
    from ..resources import Resource

    source = _one(a)
    if not a.out:
        raise ForgeError("where should the resource go?", "add --out resources/<name>")
    out = Path(a.out)
    pack.check_out(out, [source], a.force, peds.RECORD)
    got = peds.new(source, out, a.name, a.gender, a.edition)
    rows = [
        f for e in (("legacy", "enhanced") if a.edition == "both" else (a.edition,)) for f in peds.check(Resource(out), e == "enhanced", deep=True)[0]
    ]
    model = got["peds"][0]["model"]
    watch = (
        [
            "a streamed ped has ^ in its file names: above 10 slots that needs a paid plan on the server key (policy subdir_file_mapping), "
            "or the ped stays invisible"
        ]
        if any(p["kind"] == "streamed" for p in got["peds"])
        else []
    )
    if a.edition != "legacy":
        watch.append('Enhanced: server.cfg needs increase_pool_size "MaxExtraPedModelInfos" 100 from the sixth add-on ped on, or clients crash')
    return {
        "ok": not any(f["level"] == "error" for f in rows),
        "resource": str(out),
        **{k: v for k, v in got.items() if v},
        **({"findings": clip(rows, 500 if a.full else 12)} if rows else {}),
        "spawn": f"RequestModel(`{model}`), wait for HasModelLoaded, SetPlayerModel(PlayerId(), `{model}`), "
        f"SetPedDefaultComponentVariation(PlayerPedId()), SetModelAsNoLongerNeeded(`{model}`)",
        "menu": 'illenium-appearance: add the name to a pedConfig entry in shared/peds.lua; vMenu: to "peds" in config/addons.json',
        "checked": "peds.meta and manifest read back; every item the .ymt promises looked up in models and textures",
        "not_checked": UNPROVEN,
        "next": [
            f"fivemforge asset view {out / 'stream' / (model + '.ydd')} (shows all its variants at once)"
            if got["peds"][0]["kind"] == "packed"
            else f"fivemforge ped info {out}",
            f"ensure {out.name} in server.cfg",
        ],
        **reload.note("ped", edition=a.edition),
        **({"watch": watch} if watch else {}),
    }


def _info(a) -> dict:
    from ..clothing import peds, rsc

    path = _one(a)
    found = peds.find([f for f in path.rglob("*") if f.is_file() and "stream_enhanced" not in f.parts])
    if not found:
        raise ForgeError(f"no ped in {path}", "a ped is name.yft + name.ymt with models")
    out = []
    for p in found:
        row = {"model": p.name, "kind": "streamed" if p.streamed else "packed"}
        if ".ymt" in p.files:
            count, props, missing = peds.variation(p)
            row |= {
                "components": count,
                **({"props": props} if props else {}),
                **({"missing": clip(missing, 500 if a.full else 10)} if missing else {}),
            }
        if ".ydd" in p.files:
            row["triangles"] = sum(g.triangles for d in rsc.drawables(p.files[".ydd"]) for g in d.lods.get("high", ()))
        row["megabytes"] = round(sum(f.stat().st_size for f in [*p.files.values(), *p.pieces.values()]) / 1048576, 2)
        out.append(row)
    return {"peds": clip(out, 200 if a.full else 10, "--full shows all"), "next": f"fivemforge ped check {path}"}


def _check(a) -> dict:
    from ..clothing import peds
    from ..resources import find_resources

    if not a.what:
        raise ForgeError("ped check needs a resource or the server's resources folder", ACTIONS["check"])
    rows, seen, owner, total = [], [], {}, 0
    for w in a.what:
        if not Path(w).is_dir():
            raise ForgeError(f"no folder {w}", "check the path")
        for r in find_resources(Path(w)):
            found, models = peds.check(r, a.edition != "legacy", deep=True)
            if not models and not found:
                continue
            seen.append({"resource": r.name, "peds": models[:10]})
            total += len(models)
            rows += [{**f, "resource": r.name} for f in found]
            for m in models:
                if owner.setdefault(m, r.name) != r.name:
                    rows.append(
                        {
                            "rule": "PED-TWICE",
                            "level": "error",
                            "resource": r.name,
                            "file": "",
                            "message": f"{owner[m]} has a ped {m} too",
                            "fix": "remove one, or give it another name with fivemforge ped new --name",
                        }
                    )
    if not seen:
        raise ForgeError("no ped resource found", "a ped resource has a peds.meta, or a .yft and .ymt in stream/")
    if a.edition != "legacy" and total > 5 and not any(f["rule"] == "PED-POOL" for f in rows):
        rows.append(
            {
                "rule": "PED-POOL",
                "level": "warning",
                "resource": "",
                "file": "server.cfg",
                "message": f"{total} add-on peds in all",
                "fix": 'increase_pool_size "MaxExtraPedModelInfos" 100',
            }
        )
    order = {"error": 0, "warning": 1, "info": 2}
    rows.sort(key=lambda f: order[f["level"]])
    return {
        "ok": not any(f["level"] == "error" for f in rows),
        "resources": clip(seen, 500 if a.full else 12),
        "counts": dict(Counter(f["level"] for f in rows)),
        "findings": clip(rows, 500 if a.full else 15, "--full shows all"),
        "not_checked": UNPROVEN,
    }
