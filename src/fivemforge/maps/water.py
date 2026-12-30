"""map water: more water in the world: a pool, a pond, a flooded cellar.

The game has one list of water for the whole map, common.rpf/data/levels/gta5/water.xml. A resource can only replace that list, so it gets a copy of
the game's own with the new areas at its end. An area is a rectangle along the axes of the map with whole metres as edges: that is all the
file can say. Water behind a wall is not seen, so it may reach into the walls of a pool.
"""
from __future__ import annotations

import math
import re
import tempfile
from pathlib import Path

from .. import rage, vanilla
from ..util import ForgeError, load_json, read_text, save_json, write_text

INSIDE = "data/levels/gta5/water.xml"
NOTE = "water.json"
MOST = 500.0
EDGES = """      <minX value="{0}" />
      <maxX value="{1}" />
      <minY value="{2}" />
      <maxY value="{3}" />
"""
AREA = "    <Item>\n" + EDGES + """      <Type value="0" />
      <IsInvisible value="false" />
      <HasLimitedDepth value="false" />
      <z value="{4:g}" />
      <a1 value="26" />
      <a2 value="26" />
      <a3 value="26" />
      <a4 value="26" />
      <NoStencil value="false" />
    </Item>
"""
CALM = "    <Item>\n" + EDGES + """      <fDampening value="0.05" />
    </Item>
"""
MANIFEST = """fx_version 'cerulean'
game 'gta5'

description 'Water of the city with areas of our own'
version '1.0.0'

files { 'water.xml' }
client_script 'client.lua'
"""
CLIENT = """-- The whole list of water is replaced: only one resource of a server can do this.
if not LoadWaterFromPath(GetCurrentResourceName(), 'water.xml') then
    print('^1water.xml was not loaded: is it under files in the fxmanifest?^0')
end

AddEventHandler('onClientResourceStop', function(name)
    if name == GetCurrentResourceName() then ResetWater() end
end)
"""


def area(row: dict, where: str) -> tuple:
    """(west, east, south, north, height) in whole metres, never smaller than what was asked for."""
    def numbers(v, n: int) -> bool:
        return isinstance(v, (list, tuple)) and len(v) == n and all(isinstance(c, (int, float)) and math.isfinite(c) for c in v)
    at, size = (row.get("at"), row.get("size")) if isinstance(row, dict) else (None, None)
    if not numbers(at, 3) or not numbers(size, 2) or not all(1 <= s <= MOST for s in size):
        raise ForgeError(f"{where}: an area needs `at` [x, y, height of the surface] and `size` [east-west, north-south] from 1 to {MOST:g} m",
                         'for example {"at": [-1500, 120, 55.2], "size": [12, 6]}')
    if max(abs(at[0]), abs(at[1])) > 8000:
        raise ForgeError(f"{where}: {at[0]:g} {at[1]:g} is outside of the map", "coordinates of the game, x and y up to 8000")
    return (math.floor(at[0] - size[0] / 2), math.ceil(at[0] + size[0] / 2), math.floor(at[1] - size[1] / 2), math.ceil(at[1] + size[1] / 2), round(at[2], 3))


def of_the_game() -> str:
    with tempfile.TemporaryDirectory(prefix="forge-water-") as td:
        rage.extract_archive(vanilla.folder() / "common.rpf", td, INSIDE)
        file = next(Path(td).rglob("water.xml"), None)
        if file is None:
            raise ForgeError("the game's list of water was not found in common.rpf", "is this the folder of GTA V Legacy?", next="fivemforge doctor")
        return file.read_text(encoding="utf-8-sig")


def there(text: str, a: tuple) -> list[float]:
    """Heights of the water the game has at this place already."""
    out = set()
    for item in re.findall(r"<Item>(.*?)</Item>", text[:text.index("</WaterQuads>")], re.S):
        v = {k: float(x) for k, x in re.findall(r'<(minX|maxX|minY|maxY|z) value="([^"]+)"', item)}
        if v["minX"] < a[1] and v["maxX"] > a[0] and v["minY"] < a[3] and v["maxY"] > a[2]:
            out.add(round(v["z"], 2))
    return sorted(out)


def add(text: str, areas: list[tuple]) -> str:
    """The list with the areas at its end, and calm: without that a pool has the waves of the sea."""
    for name, item in (("WaterQuads", AREA), ("CalmingQuads", CALM)):
        end = f"  </{name}>"
        if text.count(end) != 1:
            raise ForgeError(f"the game's water.xml has no list {name}", "nothing was written: this build of the game is newer than the forge", next="fivemforge doctor")
        text = text.replace(end, "".join(item.format(*a) for a in areas) + end)
    return text


def make(out, more: list[dict], force: bool = False) -> dict:
    """Write the resource. What an earlier call put into its water.json stays; an area with the same middle is replaced."""
    out = Path(out)
    note = out / NOTE
    if out.is_dir() and any(out.iterdir()) and not note.is_file() and not force:
        raise ForgeError(f"{out.name} is a resource of something else", "water needs a resource of its own: another --out")
    rows = load_json(note).get("areas", []) if note.is_file() else []
    for m in more:
        area(m, "this area")
        rows = [r for r in rows if math.dist(r["at"][:2], m["at"][:2]) > 0.5] + [m]
    if not rows:
        raise ForgeError(f"no area in {NOTE}", "say where: x y and the height of the surface")
    areas = [area(r, f"{NOTE}, area {n}") for n, r in enumerate(rows)]
    game = of_the_game()
    notes = [f"area {n}: the game has water there at the height {', '.join(map(str, z))}" for n, a in enumerate(areas) if (z := there(game, a))]
    text = add(game, areas)
    save_json(note, {"areas": rows}, indent=2)
    write_text(out / "water.xml", text)
    for name, body in (("fxmanifest.lua", MANIFEST), ("client.lua", CLIENT)):
        if not (out / name).exists():
            write_text(out / name, body)
    count = read_text(out / "water.xml").count("<Item>")
    if count != game.count("<Item>") + 2 * len(areas):
        raise ForgeError("water.xml does not read back as it was written", "run it again")
    return {"areas": [{"west_east": list(a[:2]), "south_north": list(a[2:4]), "height": a[4], "metres": [a[1] - a[0], a[3] - a[2]]} for a in areas],
            "files": ["fxmanifest.lua", "client.lua", "water.xml", NOTE], "read_back": f"{count} entries, {2 * len(areas)} of them new",
            **({"notes": notes} if notes else {})}
