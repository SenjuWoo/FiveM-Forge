"""Rebuild knowledge/data/vehicle_look.json: what the near models of the game's own cars carry besides their shape.

    python -m fivemforge.vehicles.measure_look <folder> "<game version>"

<folder> holds the <car>_hi.yft files of an installed game, as many kinds and ages as possible (fivemforge asset rpf). For each shader the shade
(red of the vertex colour) and the three damage values beside it, how the paint gets lighter towards the roof, and where panes lie on the shared
dirt picture. Medians over the cars only: nothing of a single vehicle can be read back from it. About a second for each car.
"""

from __future__ import annotations

import json
import re
import statistics
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .. import rage
from ..util import KNOWLEDGE, load_json

NUMBERS = {"Position": 3, "Normal": 3, "Tangent": 4} | dict.fromkeys(("BlendWeights", "BlendIndices", "Colour0", "Colour1"), 4)  # a UV map has 2
BANDS = 8
PANES = (("windscreen_r", "windscreen_r"), ("windscreen", "windscreen"), ("window_[lr]f", "window_f"), ("window_[lr]r", "window_r"))


def shader_of(geometry: ET.Element) -> int:
    at = geometry.find("ShaderIndex")
    return int(at.get("value", "0")) if at is not None else 0


def rows(geometry: ET.Element, bones: list[str]):
    """({field: numbers}, bone) for every vertex."""
    buffer, layout = geometry.find("VertexBuffer"), geometry.find("VertexBuffer/Layout")
    if buffer is None or layout is None:
        return
    fields, at = {}, 0
    for column in layout:
        size = NUMBERS.get(column.tag, 2)
        fields[column.tag] = (at, at + size)
        at += size
    ids = [int(x) for x in re.findall(r"\d+", geometry.findtext("BoneIDs") or "")]
    data = list(map(float, (buffer.findtext("Data") or buffer.findtext("Data2") or "").split()))
    for i in range(0, len(data), at):
        v = {k: data[i + a : i + b] for k, (a, b) in fields.items()}
        bone = ""
        if "BlendIndices" in v and ids:
            n = int(v["BlendIndices"][max(range(4), key=v["BlendWeights"].__getitem__)])
            bone = bones[ids[n]] if n < len(ids) and ids[n] < len(bones) else ""
        yield v, bone


def one(file: Path) -> dict:
    """The numbers of one car: {"shaders": {shader: [darkest, mean, green, blue, alpha]}, "paint": [shade per band], "panes": {pane: box}}."""
    with tempfile.TemporaryDirectory(prefix="forge-look-") as td:
        rage.to_xml(file, xml := Path(td) / f"{file.name}.xml")
        root = ET.parse(xml).getroot()
    drawable = root if (own := root.find("Drawable")) is None else own
    bones = [(b.findtext("Name") or "").lower() for b in drawable.findall("Skeleton/Bones/Item")]
    shaders = [(s.findtext("Name") or "").lower() for s in drawable.findall("ShaderGroup/Shaders/Item")]
    colours, paint, panes = defaultdict(list), [], defaultdict(list)
    for geometry in root.iterfind(".//DrawableModelsHigh/Item/Geometries/Item"):
        shader = shaders[shader_of(geometry)]
        for v, bone in rows(geometry, bones):
            if "Colour0" not in v:
                break
            colours[shader].append(v["Colour0"])
            if "paint" in shader:
                paint.append((v["Position"][2], v["Colour0"][0]))
            elif shader == "vehicle_vehglass" and "TexCoord1" in v:
                pane = next((name for pattern, name in PANES if re.fullmatch(pattern, bone)), None)
                if pane:
                    panes[pane].append(v["TexCoord1"])
    out = {"shaders": {}, "paint": [], "panes": {}}
    for shader, c in colours.items():
        red = sorted(x[0] for x in c)
        out["shaders"][shader] = [red[len(red) // 100], statistics.fmean(red), *(statistics.median(x[k] for x in c) for k in (1, 2, 3))]
    if len(paint) > 200:
        heights = sorted(z for z, _ in paint)
        low, high = heights[len(heights) // 200], heights[-len(heights) // 200]
        bands = defaultdict(list)
        for z, red in paint:
            bands[min(BANDS - 1, max(0, int((z - low) / (high - low) * BANDS)))].append(red)
        out["paint"] = [statistics.fmean(bands[i]) if bands[i] else None for i in range(BANDS)]
    for pane, uv in panes.items():
        out["panes"][pane] = [f(x[k] for x in uv) for f in (min, max) for k in (0, 1)]
    return out


def build(files: list[Path], game: str) -> dict:
    with ProcessPoolExecutor(8) as pool:
        cars = list(pool.map(one, files))

    def middle(lists) -> list[float]:
        return [round(statistics.median(x), 3) for x in zip(*lists)]

    shaders = defaultdict(list)
    for car in cars:
        for name, row in car["shaders"].items():
            shaders[name].append(row)
    old = load_json(KNOWLEDGE / "data" / "vehicle_look.json") if (KNOWLEDGE / "data" / "vehicle_look.json").is_file() else {}
    return {
        "source": f"medians over the near models of {len(cars)} cars of an installed GTA V Legacy {game}",
        "columns": ["shade of the darkest hundredth", "shade on average", "green", "blue", "alpha", "cars"],
        "shaders": {k: [round(x) for x in middle(v)] + [len(v)] for k, v in sorted(shaders.items()) if len(v) * 8 >= len(cars)},
        "paint_by_height": [round(statistics.median(x for x in band if x is not None)) for band in zip(*(c["paint"] for c in cars if c["paint"]))],
        "panes": {
            pane: {**old.get("panes", {}).get(pane, {}), "dirt": middle([c["panes"][pane] for c in cars if pane in c["panes"]])}
            for pane in dict.fromkeys(name for _, name in PANES)
        },
        **{k: old[k] for k in ("glass_from", "tyre") if k in old},  # chosen by looking at the shared pictures, not counted
    }


def main() -> None:
    files = sorted(Path(sys.argv[1]).rglob("*_hi.yft"))
    out = KNOWLEDGE / "data" / "vehicle_look.json"
    out.write_text(json.dumps(build(files, sys.argv[2]), separators=(",", ":")) + "\n", "utf-8")
    print(out.read_text("utf-8"))


if __name__ == "__main__":
    main()
