"""Pictures of peds: a labelled sheet to look at, or one cut-out picture each for a menu."""
from __future__ import annotations

import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import blend, pictures, place, rage, vanilla
from ..util import ForgeError
from .ped_catalog import _SLOT_PART_RX, _SLOT_TEX_RX, _SLOTS, _vanilla_rows, describe_ped, scan_addon_peds


def _outfit(parts: list[tuple[str, str, object]], variant: int) -> tuple[list, list]:
    """One drawable and its first texture per slot out of [(item, "ydd" or "ytd", where it is)]."""
    models: dict[str, dict[int, tuple]] = {}
    textures: dict[tuple[str, int], list] = {}
    for item, kind, at in sorted(parts, key=lambda p: p[0]):
        m = (_SLOT_PART_RX if kind == "ydd" else _SLOT_TEX_RX).match(item)
        if m and kind == "ydd":
            models.setdefault(m[1].lower(), {}).setdefault(int(m[2]), (item, at))
        elif m:
            textures.setdefault((m[1].lower(), int(m[2])), []).append((item, at))
    ydds, ytds = [], []
    for slot in _SLOTS:
        if slot in models:
            i = variant if variant in models[slot] else min(models[slot])
            ydds.append(models[slot][i])
            ytds += textures.get((slot, i), [])[:1]
    return ydds, ytds


def _files(raw: str, rows: dict, addons: dict, variant: int):
    """(name, what is known of it, [(stem, .ydd)], [(stem, .ytd)]) of one ped, from a server or from the game."""
    info, ydds, ytds = {}, [], []
    name = raw.lower()
    if name.startswith("0x"):
        try:
            name = next((n["name"].lower() for n in (vanilla.names(int(name, 16)) if vanilla.ready() else ())), name)
        except ValueError:
            raise ForgeError(f"{raw} is no hash", "0x and up to eight digits 0-9, a-f") from None
    if name in addons:
        info = addons[name]
        files, pieces = info.get("files") or {}, info.get("pieces") or {}
        if ".ydd" in files:
            ydds = [(name, Path(files[".ydd"]))]
            ytds = [(name, Path(files[".ytd"]))] if ".ytd" in files else []
        else:
            ydds, ytds = _outfit([(Path(p).stem.lower(), Path(p).suffix.lower()[1:], Path(p)) for k, p in pieces.items() if not k.startswith("p/")], variant)
    elif vanilla.ready():
        info = describe_ped(name, rows.get(name))
        pack, book = vanilla.file(name, "ydd"), vanilla.file(name, "ytd")
        if pack:
            info["kind"], ydds, ytds = "packed", [(name, pack["at"])], [(name, book["at"])] if book else []
        else:
            info["kind"] = "streamed"
            found_parts = vanilla._ask("SELECT name, kind, at FROM files WHERE name LIKE ? AND kind IN ('ydd', 'ytd')", f"{name}^%")
            ydds, ytds = _outfit([(n.lower().rpartition("^")[2], kind, at) for n, kind, at in found_parts], variant)
    return name, info, ydds, ytds


def view_peds(model_names: list[str], out_file, *, server=None, variant: int = 0, closeup: bool = False, size: int | None = None,
              icons: bool = False, force: bool = False) -> dict:
    """A labelled contact sheet of up to 16 peds, one outfit each; with icons a cut-out picture of each one in the folder `out_file`."""
    asked = list(dict.fromkeys(m.strip() for m in model_names if m.strip()))
    if not asked:
        raise ForgeError("no ped names given", "fivemforge ped view s_m_y_cop_01 ig_bankman --out peds.png")
    if variant < 0:
        raise ForgeError(f"--variant {variant}", "variants count from 0")
    target = Path(out_file).resolve() if icons else pictures.place(out_file, "peds_sheet.png", force)
    if icons and (target.is_file() or target.suffix):
        raise ForgeError(f"{target.name} is no folder", "--icons writes one picture for each ped: --out <folder>")
    chosen, rows, addons = asked[:16], _vanilla_rows(), scan_addon_peds(server) if server else {}
    found, missing = [], []
    for raw in chosen:
        name, info, ydds, ytds = _files(raw, rows, addons, variant)
        if ydds:
            found.append({"name": name, "info": info, "ydds": ydds, "ytds": ytds})
        else:
            missing.append(raw)
    if not found:
        if not vanilla.ready():
            raise ForgeError("the game is not indexed yet", "about a minute, reads your GTA V Legacy without changing it", next="fivemforge vanilla index")
        raise ForgeError(f"no ped is called {', '.join(missing)}", "check the name", next="fivemforge ped find <words>")

    game = list(dict.fromkeys(at for e in found for _, at in (*e["ydds"], *e["ytds"]) if not isinstance(at, Path)))
    got = place.fetch(game) if game else {}
    with tempfile.TemporaryDirectory(prefix="forge-pedsheet-") as td:
        tmp, jobs, scene = Path(td), [], []
        for i, e in enumerate(found):
            folder = tmp / f"ped{i:02d}"
            textures = folder / "textures"
            textures.mkdir(parents=True)
            files = []
            for ext, items, where in (("ydd", e["ydds"], folder), ("ytd", e["ytds"], textures)):
                for stem, at in items:
                    path = at if isinstance(at, Path) else got.get(at)
                    if path:
                        jobs.append((path, where / f"{stem}.{ext}.xml"))
                        if ext == "ydd":
                            files.append(f"{stem}.ydd.xml")
            if not files:
                missing.append(e["name"])
                continue
            scene.append({"name": e["name"], "who": e["info"]["who"], "dir": str(folder), "textures": str(textures), "files": files,
                          "variant": variant, "kind": e["info"]["kind"], "closeup": closeup and e["info"]["gender"] != "animal"})
        if not scene:
            raise ForgeError("the files of these peds could not be taken out of the game", "fivemforge vanilla index reads it again")
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda j: rage.to_xml(*j), jobs))
        for item in scene:
            home = Path(item["textures"])
            for d in sorted(Path(item["dir"]).rglob("*.dds"), key=lambda x: "game" in x.parts):
                if not (home / d.name).exists():
                    shutil.copyfile(d, home / d.name)
        if icons:
            for it in scene:
                pictures.fresh(target / f"{it['name']}.webp", force)
            target.mkdir(parents=True, exist_ok=True)
        res = blend.run("ped_sheet.py", {"folder": str(tmp), "models": scene, "out": str(target), "size": max(192, min(int(size or (460 if icons else 384)), 768)),
                                         **({"icons": str(target)} if icons else {})})
    if not icons:
        pictures.sign(target)
    has = res.get("variants") or {}
    same = [it["name"] for it in scene if variant and it["kind"] == "packed" and variant >= has.get(it["name"], 0)] if variant else []
    return {
        "ok": True,
        "folder" if icons else "sheet": str(target),
        "count": res.get("count", len(scene)),
        "peds": [{"name": it["name"], "who": it["who"], "kind": it["kind"], "size_m": res.get("sizes", {}).get(it["name"]),
                  **({"variants": has[it["name"]]} if it["name"] in has else {})} for it in scene],
        **({"missing": missing} if missing else {}),
        **({"without_this_variant": same} if same else {}),
        **({"not_shown": asked[16:]} if len(asked) > 16 else {}),
        "note": "one outfit from the front; the light differs in the game"
                + ("; animals are shown whole" if closeup and any(not it["closeup"] for it in scene) else ""),
    }
