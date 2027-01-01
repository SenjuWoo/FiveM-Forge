"""The skeleton in the head of a ped. Each of the 466 heads of the game that were read has one, the same as in the .yft, and no other part needs
it; each packed ped has a head. A ped without that ends in an exception on the clients around it (seen in the logs of two sessions of a server)."""
from __future__ import annotations

import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import place, rage, vanilla
from ..util import ForgeError, joaat
from . import images, names, rsc, skeleton, ydd

HEADS = {joaat(f"head_{n:03d}_{r}"): r for n in range(128) for r in "ru"}
BARE = "the head has no skeleton: every head of the game has the one of its .yft, and clients near such a ped get an exception"
PLAYER = "the head is called _u: people of the game have head_000_r with the texture head_diff_000_a_whi, texId 1 and the bit 16 in propMask"
NONE = "it has no head: each ped of the game has the component head, with the skeleton in it"
FIX = "make it again with fivemforge ped from or ped compose --bake; by hand: fivemforge guide peds#something-is-wrong"


def of(yft) -> str:
    """The skeleton of a .yft as the text that belongs into the head."""
    with tempfile.TemporaryDirectory(prefix="forge-rig-") as td:
        xml = Path(td) / "ped.yft.xml"
        rage.to_xml(yft, xml)
        found = ET.parse(xml).getroot().find("Drawable/Skeleton")
    if found is None:
        raise ForgeError(f"{Path(yft).name} has no skeleton", "take the .yft of a ped")
    return ET.tostring(found, encoding="unicode").strip()


def freemode(sex: str) -> str:
    """That of the freemode ped, or nothing when the game is not indexed."""
    row = vanilla.file(names.PEDS[sex], "yft") if vanilla.ready() else None
    path = place.fetch([row["at"]]).get(row["at"]) if row else None
    return of(path) if path else ""


def with_head(body: Path, out: Path, bones: str, folder: Path) -> Path:
    """A .ydd with a whole character in one part gets a head beside it: a speck inside the neck that carries the skeleton. The body stays where
    it is, because in first person the game hides the head. Returns the picture for the texture of that head."""
    name, at = names.model("head", 0, True), (0.0, 0.02, 0.58)
    points = [at, (at[0] + 0.001, at[1], at[2]), (at[0], at[1], at[2] + 0.001)]
    bone = skeleton.index()["SKEL_Head"]
    speck = ydd.Geometry("cloth", points, [(0.0, -1.0, 0.0)] * 3, [(0.5, 0.5), (0.6, 0.5), (0.5, 0.4)], [0, 1, 2], weights=[[(bone, 1.0)]] * 3)
    src = folder / f"{out.stem}.ydd.xml"
    rage.to_xml(body, src)
    # the pictures lie in a folder named like the file they came from; the way back looks in the one named like the new file
    if body.stem != out.stem and (folder / body.stem).is_dir():
        (folder / body.stem).rename(folder / out.stem)
    tex = ydd.texture_names(name)
    embedded = "".join(images.texture_xml(tex[k], ydd.flat(k, name, folder / out.stem), k) for k in ydd.FLAT)
    head = ET.fromstring(ydd.xml(name, {lod: [speck] for lod in ("high", "medium", "low")}, tex, embedded, bones).encode())
    root = ET.parse(src).getroot()
    root.extend(head)
    ET.ElementTree(root).write(src, encoding="utf-8", xml_declaration=True)
    got = rage.to_bin(src, out)
    if got.get("not_imported"):
        raise ForgeError(f"{out.name}: the converter dropped {got['not_imported'][:3]}", "report this: the forge wrote a field the format does not have")
    return images.blank(4, 4, (128, 110, 100, 255)).save(folder / "head.png")


def faults(path, piece: str = "", animal: bool = False) -> list[tuple[str, str]]:
    """(level, what is wrong) for the heads in a .ydd with all parts of a ped, or in one streamed part with its name. Chimps and whales have a head_000_u."""
    try:
        found = rsc.drawables(path)
    except (ForgeError, ValueError, IndexError):
        return []  # what is wrong with the file itself is told elsewhere
    heads = [(d, piece.rsplit("_", 1)[-1] if piece else HEADS[d.hash]) for d in found if piece.startswith("head_") or not piece and d.hash in HEADS]
    if not heads:
        return [] if piece else [("warning", NONE)]
    return [("error", BARE)] * any(not d.skeleton for d, _ in heads) + [("warning", PLAYER)] * (not animal and all(r == "u" for _, r in heads))
