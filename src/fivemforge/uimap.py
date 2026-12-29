"""The picture of the city for a page: `ui map --into <resource>` takes the six tiles of the pause menu out of the person's own game.

It is the game's picture, so the forge ships none: without it the kind `map` draws the coast itself (web/kit/coast.js).
"""

from __future__ import annotations

import base64
import re
import shutil
import tempfile
from pathlib import Path

from . import minimap, place, uishot, vanilla
from .clothing import images
from .util import ForgeError, write_bytes

FILE = "web/map.webp"
WIDE = 2048  # pixels: 4.4 m each, sharp at four times the size of the window; a page keeps it as 25 MB of memory

PAGE = """<canvas id=c></canvas><script>
async function make(data, width, height) {
  const img = new Image();
  img.src = "data:image/png;base64," + data;
  await img.decode();
  c.width = width; c.height = height;
  c.getContext("2d").drawImage(img, 0, 0, width, height);
  return c.toDataURL("image/webp", 0.86).split(",")[1];
}
</script>"""


def tiles(folder: Path) -> None:
    """The six map tiles of the installed game as files in `folder`."""
    if not vanilla.ready():
        raise ForgeError("the game is not indexed yet", "about a minute, reads your GTA V Legacy without changing it", next="fivemforge vanilla index")
    names = [f"minimap_sea_{r}_{c}" for r, c in minimap.TILES]
    found = {n: vanilla.file(n, "ytd") for n in names}
    missing = [n for n, f in found.items() if not f]
    if missing:
        raise ForgeError(f"the installed game has no {missing[0]}.ytd", "read the game again", next="fivemforge vanilla index --rebuild")
    got = place.fetch([f["at"] for f in found.values()])
    for name, f in found.items():
        if not got.get(f["at"]):
            raise ForgeError(f"cannot take {name}.ytd out of the game", "read the game again", next="fivemforge vanilla index --rebuild")
        shutil.copyfile(got[f["at"]], folder / f"{name}.ytd")


def picture() -> images.Image:
    with tempfile.TemporaryDirectory(prefix="forge-map-") as tmp:
        tiles(Path(tmp))
        return minimap.join(Path(tmp))


def webp(img: images.Image, width: int = WIDE) -> bytes:
    with tempfile.TemporaryDirectory(prefix="forge-map-") as tmp:
        data = img.save(Path(tmp) / "map.png").read_bytes()
    with uishot.start() as browser:
        tab = browser.tab(400, 300, lambda request: uishot.Reply(200, PAGE.encode(), "text/html"))
        tab.goto("https://map/")
        return base64.b64decode(tab.eval(f"make('{base64.b64encode(data).decode()}', {width}, {width * img.height // img.width})", timeout=60))


def put(into: Path) -> dict:
    if not (into / "web").is_dir():
        raise ForgeError(f"{into} has no folder web/", "name a resource with a page, such as one made with `fivemforge new page my_map --kind map`")
    data = webp(picture())
    write_bytes(into / FILE, data)
    manifest = into / "fxmanifest.lua"
    if manifest.is_file() and "web/*.webp" not in (text := manifest.read_text(encoding="utf-8")) and FILE not in text:
        listed = re.sub(r"(?m)^(\s*)'web/\*\.css',", r"\g<0>\n\1'web/*.webp',", text, count=1)
        if listed == text:
            raise ForgeError(f"the picture is made, but {manifest.as_posix()} does not send it to players", f"add '{FILE}' to files {{ }}")
        manifest.write_text(listed, encoding="utf-8", newline="\n")
    return {"ok": True, "wrote": f"{into.as_posix()}/{FILE}", "kb": len(data) // 1024,
            "pixel_of_a_place": f"x: (gameX + {-minimap.WEST}) / {minimap.TILE * minimap.COLUMNS} of the width, y: ({minimap.NORTH} - gameY) / {minimap.TILE * minimap.ROWS} of the height",
            "watch": "this picture belongs to the game: keep it on your server, never publish it with the resource",
            "next": f"fivemforge ui {into.as_posix()}"}
