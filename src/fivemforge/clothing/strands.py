"""Hair in the head of a ped. None of the game's own heads has ped_hair_spiked; there its strands are drawn as solid blocks."""
from __future__ import annotations

from ..util import ForgeError, joaat
from . import rsc

SAYS = "the head has strands with ped_hair_spiked: they are solid blocks in the game"
FIX = "paint brows and stubble into the texture of the face, give hair and a long beard their own component (fivemforge guide ped-create)"
HEADS = {joaat(f"head_{n:03d}_{r}") for n in range(128) for r in "ur"}


def within(d: rsc.Drawable) -> bool:
    return any(s.name == joaat("ped_hair_spiked") for s in d.shaders)


def in_ped(path, piece: str = "") -> bool:
    """A .ydd with all parts of a ped, or one streamed part with its name."""
    try:
        return any(within(d) and (piece.startswith("head_") or d.hash in HEADS) for d in rsc.drawables(path))
    except (ForgeError, ValueError, IndexError):
        return False  # what is wrong with the file itself is told elsewhere


def note(slot: str, kinds: list) -> list[str]:
    """What `clothing model` and `ped head` say when they are asked for it."""
    return [f"{SAYS}. {FIX}"] if slot == "head" and "hair" in kinds else []
