"""The map picture of the pause menu: joined from the game's tiles, cut back into tiles, with postal codes painted on it.

The game draws two sets of 2 x 3 tiles, each 4500 m wide, from x -4140 and y 8400 on (minimap.ymt): minimap_sea_<row>_<column> in the
pause menu, 1024 pixels with a transparent sea, and minimap_<row>_<column> in the small map, 512 pixels. minimap_lod_128 is the whole
map squeezed into one square.
"""
from __future__ import annotations

import html
import json
import tempfile
from pathlib import Path

from . import scaffold, uishot
from .clothing import images
from .util import TEMPLATES, ForgeError, read_text, save_json, write_bytes, write_text

WEST, NORTH, TILE = -4140, 8400, 4500
COLUMNS, ROWS = 2, 3
EAST, SOUTH = WEST + COLUMNS * TILE, NORTH - ROWS * TILE
SEA = (61, 75, 80, 255)
SIZES = (1024, 2048, 4096)
TILES = [(r, c) for r in range(ROWS) for c in range(COLUMNS)]


def join(folder: Path) -> images.Image:
    """The six pause menu tiles of a folder as one picture."""
    found = {}
    for r, c in TILES:
        name = f"minimap_sea_{r}_{c}"
        file = next((f for ending in (".ytd", ".dds", ".png") for f in sorted(folder.rglob(name + ending))), None)
        if not file:
            raise ForgeError(f"{folder} has no {name}.ytd", "the game keeps the tiles in x64b.rpf, data/cdimages/scaleform_generic.rpf; take all six minimap_sea_ files out of it",
                             next="fivemforge asset rpf --help")
        found[r, c] = images.load(file)
    size = max(i.width for i in found.values())
    whole = images.blank(COLUMNS * size, ROWS * size)
    for (r, c), img in found.items():
        if (img.width, img.height) != (size, size):
            raise ForgeError(f"the tiles have different sizes: minimap_sea_{r}_{c} is {img.width} x {img.height}, another is {size} wide", "take all six from one map")
        whole.paste(img, c * size, r * size)
    return whole


def postals(path: Path) -> list[dict]:
    """[{"code": "8021", "x": 215.1, "y": -810.3}, ...], the keys in any case."""
    try:
        rows = json.loads(read_text(path))
        out = [{"code": str(row["code"]), "x": float(row["x"]), "y": float(row["y"])} for row in ({k.lower(): v for k, v in r.items()} for r in rows)]
    except FileNotFoundError:
        raise ForgeError(f"no such file: {path}", 'a JSON list: [{"code": "8021", "x": 215.1, "y": -810.3}, ...]') from None
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise ForgeError(f"{path.name} is no list of postals: {type(e).__name__} {e}", 'it is a JSON list: [{"code": "8021", "x": 215.1, "y": -810.3}, ...]') from None
    if not out:
        raise ForgeError(f"{path.name} is empty", 'it is a JSON list: [{"code": "8021", "x": 215.1, "y": -810.3}, ...]')
    return out


def _text_height(rows: list[dict]) -> float:
    """Metres: about as high as the space between most neighbours allows, for four digits side by side or one above the other."""
    near = sorted(min((max(abs(a["x"] - b["x"]) / 2.2, abs(a["y"] - b["y"])) for b in rows if b is not a), default=300) for a in rows[:: max(1, len(rows) // 300)])
    return min(90.0, max(32.0, near[len(near) // 4] * 0.8))


def _paint(files: dict[tuple, Path], size: int, rows: list[dict]) -> float:
    """Writes the codes onto the tile pictures; returns the height of the text in metres."""
    metres, scale = _text_height(rows), size / TILE
    style = f"""body{{margin:0;background:transparent;overflow:hidden}} img{{position:absolute;left:0;top:0;width:{size}px;height:{size}px}}
        b{{position:absolute;transform:translate(-50%,-50%);font:700 {metres * scale:.1f}px/1 Arial,sans-serif;color:#fff;white-space:nowrap;
        paint-order:stroke fill;-webkit-text-stroke:{metres * scale * 0.16:.1f}px #10161c}}"""
    pages: dict[str, uishot.Reply] = {}
    with uishot.start() as browser:
        tab = browser.tab(size, size, lambda request: pages.get(request["url"], uishot.Reply(404)))
        tab.call("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
        for (r, c), file in files.items():
            left, top = WEST + c * TILE, NORTH - r * TILE
            # Labels of the neighbours belong here too: a code on the border is half on each tile.
            here = [(p["code"], (p["x"] - left) * scale, (top - p["y"]) * scale) for p in rows]
            labels = "".join(f'<b style="left:{x:.1f}px;top:{y:.1f}px">{html.escape(code)}</b>' for code, x, y in here if -200 < x < size + 200 and -100 < y < size + 100)
            pages["http://map/tile.png"] = uishot.Reply(body=file.read_bytes(), type="image/png")
            pages["http://map/"] = uishot.Reply(body=f"<!doctype html><meta charset=utf-8><style>{style}</style><img src=tile.png>{labels}".encode(), type="text/html")
            tab.goto("http://map/")
            tab.eval("document.images[0].decode().then(() => document.fonts.ready).then(() => true)")
            file.write_bytes(tab.shot())
    return metres


def _canvas(picture: Path, size: int, shows: list[float]) -> images.Image:
    """The picture where it belongs on the whole map, with tiles of this many pixels."""
    west, north, east, south = shows
    w, h = round((east - west) / TILE * size), round((north - south) / TILE * size)
    if not 0 < w <= 16384 or not 0 < h <= 16384:
        raise ForgeError("--shows is far larger or smaller than the map", f"the map goes from {WEST} {NORTH} to {EAST} {SOUTH}")
    whole = images.blank(COLUMNS * size, ROWS * size)
    _paste(whole, images.load(picture, (w, h)), round((west - WEST) / TILE * size), round((NORTH - north) / TILE * size))
    return whole


def build(picture: Path, out: Path, size: int, shows: list[float] | None, codes: list[dict] | None, force: bool, preview: Path) -> dict:
    if shows:
        west, north, east, south = shows
        if west >= east or south >= north:
            raise ForgeError("--shows needs west north east south", f"for example --shows {WEST} {NORTH} {EAST} {SOUTH}: x grows to the east, y to the north")
    else:
        shows = [WEST, NORTH, EAST, SOUTH]
        img = images.load(picture)
        if abs(img.width / img.height - COLUMNS / ROWS) > 0.01:
            raise ForgeError(f"{picture.name} is {img.width} x {img.height}; the map of the game is 2 wide and 3 high",
                             f"use a picture of the area x {WEST} to {EAST}, y {NORTH} to {SOUTH}, or say what it shows: --shows <west> <north> <east> <south>")
    solid = _canvas(picture, 512, shows)
    empty = solid.channel(3).count(0) / (solid.width * solid.height)
    if empty == 1:
        raise ForgeError("nothing of the picture lies on the map", f"the map goes from {WEST} {NORTH} to {EAST} {SOUTH}")

    target = out / "stream"
    with tempfile.TemporaryDirectory(prefix="forge-map-") as td:
        tmp = Path(td)
        solid = _over_sea(solid)
        far = images.load(solid.save(tmp / "solid.png"), (128, 128)).save(tmp / "far.png")
        jobs = [(far, target / "minimap_lod_128.ytd", "minimap_lod_128", "BC1")]
        for r, c in TILES:
            jobs.append((_cut(solid, c * 512, r * 512, 512).save(tmp / f"small_{r}_{c}.png"), target / f"minimap_{r}_{c}.ytd", f"minimap_{r}_{c}", "BC1"))
        whole = _canvas(picture, size, shows)
        files = {(r, c): _cut(whole, c * size, r * size, size).save(tmp / f"sea_{r}_{c}.png") for r, c in TILES}
        metres = _paint(files, size, codes) if codes else None
        jobs += [(files[r, c], target / f"minimap_sea_{r}_{c}.ytd", f"minimap_sea_{r}_{c}", "BC3") for r, c in TILES]
        images.ytds(jobs, max_size=size)

    _script(out, codes, force)
    small = images.blank(COLUMNS * 300, ROWS * 300)
    for r, c in TILES:
        small.paste(images.load(target / f"minimap_sea_{r}_{c}.ytd", (300, 300)), c * 300, r * 300)
    preview.mkdir(parents=True, exist_ok=True)
    pictures = [_over_sea(small).save(preview / "map.png")]
    if codes:
        pictures.append(_busiest(target, codes, size).save(preview / "codes.png"))
    return {"files": len(jobs), "metres": metres, "empty": empty, "pictures": pictures}


def _script(out: Path, codes: list[dict] | None, force: bool) -> None:
    parts = scaffold.folder_files(TEMPLATES / "_parts" / "postals", {}, {"name": out.name})
    for rel, data in parts.items():
        if (codes or not rel.startswith(("client/postals", "tests/"))) and (force or not (out / rel).is_file()):
            write_bytes(out / rel, data)
    if codes:
        save_json(out / "postals.json", codes)
    if force or not (out / "fxmanifest.lua").is_file():
        extra = "client_script 'client/postals.lua'\n\nfile 'postals.json'\n" if codes else ""
        write_text(out / "fxmanifest.lua", f"fx_version 'cerulean'\ngame 'gta5'\n\ndescription 'Map of the pause menu'\nversion '1.0.0'\n\nclient_script 'client/zoom.lua'\n{extra}")


def _busiest(target: Path, codes: list[dict], size: int) -> images.Image:
    """600 pixels of the finished tile where most codes are, as they are in the file."""
    span = 600 / size * TILE
    boxes: dict[tuple, int] = {}
    for p in codes:
        key = (int((p["x"] - WEST) // span), int((NORTH - p["y"]) // span))
        boxes[key] = boxes.get(key, 0) + 1
    x, y = (int(k * 600) for k in max(boxes, key=lambda k: boxes[k]))
    c, r = min(max(x // size, 0), COLUMNS - 1), min(max(y // size, 0), ROWS - 1)
    tile = images.load(target / f"minimap_sea_{r}_{c}.ytd")
    return _over_sea(_cut(tile, min(max(x - c * size, 0), size - 600), min(max(y - r * size, 0), size - 600), 600))


def _cut(img: images.Image, x: int, y: int, size: int) -> images.Image:
    row = size * 4
    return images.Image(size, size, bytearray(b"".join(img.data[((y + k) * img.width + x) * 4:((y + k) * img.width + x) * 4 + row] for k in range(size))))


def _paste(on: images.Image, img: images.Image, x: int, y: int) -> None:
    """Like Image.paste, but parts outside are left away."""
    left, right = max(x, 0), min(x + img.width, on.width)
    for k in range(max(y, 0), min(y + img.height, on.height)):
        if left < right:
            i, j = (k * on.width + left) * 4, ((k - y) * img.width + left - x) * 4
            on.data[i:i + (right - left) * 4] = img.data[j:j + (right - left) * 4]


def _over_sea(img: images.Image) -> images.Image:
    """The picture on the plain blue-grey of the game's own small map tiles."""
    alpha = img.channel(3)
    if min(alpha) == 255:
        return img
    out = images.Image(img.width, img.height, bytearray(img.data))
    for i, a in enumerate(alpha):
        if a < 255:
            for k in range(3):
                out.data[i * 4 + k] = (img.data[i * 4 + k] * a + SEA[k] * (255 - a)) // 255
            out.data[i * 4 + 3] = 255
    return out
