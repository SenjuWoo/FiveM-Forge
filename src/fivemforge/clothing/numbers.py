"""Global drawable numbers of the freemode peds: which official collection and local index a number stands for, and back.

The order is the game's: its own items, the official DLC by their setup order, then custom packs in the order they start.
"""

from __future__ import annotations

from functools import cache

from .. import vanilla
from ..util import KNOWLEDGE, ForgeError, load_json
from . import names

NEWEST = 3889


@cache  # asked once for every file of a pack
def base() -> dict:
    return load_json(KNOWLEDGE / "data" / "clothing_base.json")


def official(ped: str, collection: str) -> bool:
    """Is it a collection of the game: of the table here, or of a newer game that `fivemforge vanilla index` has read."""
    known = any(collection.lower() == c for c, _ in base()["collections"].get(ped, ()) if c)
    return known or bool(collection) and vanilla.folder_of_clothes(f"{ped}_{collection}")


def loaded(ped: str, edition: str = "legacy", build: int = NEWEST) -> list:
    """[(collection, {slot: ["4", "16r", ...]})] in game order, "" for the game's own items: textures per drawable, r = with skin."""
    d = base()
    out = []
    for name, counts in d["collections"].get(ped, ()):
        needs = next((b for end, b in d["needs_build"].items() if name.endswith(end)), 0)
        if needs <= build and (edition == "enhanced" or name not in d["enhanced_only"]):
            out.append((name, {slot: text.split() for slot, text in counts.items()}))
    return out


def totals(ped: str, edition: str = "legacy", build: int = NEWEST) -> dict:
    out: dict[str, int] = {}
    for _, counts in loaded(ped, edition, build):
        for slot, n in counts.items():
            out[slot] = out.get(slot, 0) + len(n)
    return out


def before(after_file, edition: str, build: int) -> tuple[dict, dict]:
    """The number table of an older build in the form of the clothing-migrate template, and the custom packs per ped it kept from `after`."""
    try:
        after = load_json(after_file)
    except (OSError, ValueError):
        after = None
    if not isinstance(after, dict) or not all(isinstance(after.get(ped), list) for ped in names.PEDS.values()):
        raise ForgeError(
            f"{after_file} is no number table of the clothing-migrate template", "in the game: /clothes learn after, then take its data/after.json"
        )
    table, packs = {}, {}
    for ped in names.PEDS.values():
        custom = [c for c in after[ped] if c["name"] and not official(ped, c["name"])]
        rows = [(name, {slot: len(items) for slot, items in counts.items()}) for name, counts in loaded(ped, edition, build)]
        rows += [(c["name"], {slot: run["count"] for slot, run in dict(c["slots"]).items()}) for c in custom]
        at: dict[str, int] = {}
        table[ped] = []
        for name, counts in rows:
            table[ped].append({"name": name, "slots": {slot: {"first": at.get(slot, 0), "count": n} for slot, n in counts.items() if n}})
            for slot, n in counts.items():
                at[slot] = at.get(slot, 0) + n
        packs[ped] = [c["name"] for c in custom]
    return table, packs


def item(ped: str, collection: str, slot: str, local: int, text: str) -> dict:
    raced, n = text.endswith("r"), int(text.rstrip("r"))
    owner = names.owner(ped, collection, slot)
    return {
        "collection": collection,
        "local": local,
        "model": f"{owner}^{names.model(slot, local, raced)}.ydd",
        "textures": n,
        **({"first_texture": f"{owner}^{names.texture(slot, local, 0, raced)}.ytd"} if n else {}),
        "skin": raced,
    }


def to_local(ped: str, slot: str, number: int, edition: str = "legacy", build: int = NEWEST) -> dict:
    left = number
    for name, counts in loaded(ped, edition, build):
        items = counts.get(slot, ())
        if left < len(items):
            return item(ped, name, slot, left, items[left])
        left -= len(items)
    total = number - left
    raise ForgeError(
        f"{slot} {number} is no official item: the game has {total} (0 to {total - 1}) at build {build}",
        "higher numbers belong to the packs of the server; ask there with GetPedCollectionNameFromDrawable",
    )


def to_global(ped: str, collection: str, slot: str, local: int, edition: str = "legacy", build: int = NEWEST) -> dict:
    before = 0
    for name, counts in loaded(ped, edition, build):
        if name == collection.lower():
            items = counts.get(slot, ())
            if local >= len(items):
                raise ForgeError(f"{collection or 'the base game'} has {len(items)} {slot} drawables", "local numbers start at 0")
            return {"global": before + local, **item(ped, name, slot, local, items[local])}
        before += len(counts.get(slot, ()))
    late = next((b for end, b in base()["needs_build"].items() if collection.lower().endswith(end)), 0)
    raise ForgeError(
        f"no official collection {collection!r} for {ped} at build {build}",
        f"it needs sv_enforceGameBuild {late}" if late > build else "collections look like mp_m_2023_02 (male), mp_f_2023_02 (female)",
    )
