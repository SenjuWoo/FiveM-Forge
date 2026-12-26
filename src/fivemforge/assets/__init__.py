"""Game files as the `asset` and `texture` commands see them.

    show.py       what is in a file or folder, short
    check.py      the deep rules: what loads but looks wrong, falls through or crashes
    editions.py   Legacy <-> Enhanced for whole resources
    images.py     which format, size and mip count a texture gets; psd, png, tga, jpg, dds in
    slim.py       textures of a resource made smaller, in a copy
    view.py       renders without the game

Everything here works on the converter's `inspect` answers and never on raw offsets.
"""

from __future__ import annotations

import tempfile
from functools import lru_cache
from pathlib import Path

from .. import rage
from ..maps import models
from ..resources import SKIP_DIRS, Resource, is_resource
from ..util import KNOWLEDGE, ForgeError, load_json, write_text

KNOWN = {
    ".ytd",
    ".ydr",
    ".ydd",
    ".yft",
    ".ybn",
    ".ypt",
    ".ytyp",
    ".ymap",
    ".ymt",
    ".ymf",
    ".ycd",
    ".awc",
    ".ynv",
    ".ynd",
    ".yld",
    ".yed",
    ".ywr",
    ".yvr",
    ".yfd",
    ".rel",
    ".gxt2",
    ".cut",
    ".rpf",
}
TEXTURED = {".ytd", ".ydr", ".ydd", ".yft", ".ypt"}  # the types that differ between Legacy and Enhanced


def mib(n) -> float:
    return round((n or 0) / 1048576, 2)


def quoted(p) -> str:
    """A path as it goes into a command line."""
    return f'"{p}"' if " " in str(p) else str(p)


def file_out(out, src: Path) -> Path:
    """Where one changed file goes: `out` when it ends like the file, else the folder `out` with the file's own name."""
    path = Path(out).resolve()
    return path if path.suffix.lower() == src.suffix.lower() and not path.is_dir() else path / src.name


def game_files(target, kinds=KNOWN) -> tuple[Path, list[Path]]:
    """(root, files) for a file or folder. Below a folder: every game file, dot folders and node_modules left out."""
    p = Path(target).resolve()
    if p.is_file():
        return p.parent, [p]
    if not p.is_dir():
        raise ForgeError(f"no such file or folder: {target}", "check the path")
    if is_resource(p):
        return p, [p / f for f in Resource(p).files if Path(f).suffix.lower() in kinds]
    out = []
    for f in p.rglob("*"):
        parts = f.relative_to(p).parts
        if f.suffix.lower() in kinds and not any(x.startswith(".") or x in SKIP_DIRS for x in parts[:-1]) and f.is_file():
            out.append(f)
    return p, sorted(out)


def names_file(folder, files) -> Path:
    """Every name we know, one per line. A game file holds hashes only, and this is what makes them readable again."""
    path = Path(folder) / "names.txt"
    write_text(path, "\n".join({Path(f).name.split(".")[0] for f in files} | {r[0] for r in models.props().values()}))
    return path


def inspect(files, around=()) -> list[dict]:
    """rage.inspect with the names of the files, of others around them, and of the game's props."""
    with tempfile.TemporaryDirectory(prefix="forge-names-") as td:
        return rage.inspect(files, names_file(td, [*files, *around]))


def is_twin(path: Path) -> bool:
    """In stream_enhanced/, the folder that FiveM for GTAV Enhanced loads instead of stream/."""
    return "stream_enhanced" in path.parts


@lru_cache(1)
def material_names() -> dict[str, str]:
    """Collision material number in a ybn -> its name."""
    return {str(i): name for i, name, *_ in load_json(KNOWLEDGE / "data" / "collision-materials.json")["rows"]}
