"""minimap: the picture of the pause menu map, with or without postal codes."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from .. import minimap
from ..registry import arg, command
from ..util import ForgeError, home

ACTIONS = {
    "picture": "the six map tiles of the game as one PNG to paint on: picture <folder with minimap_sea_*.ytd> --out map.png",
    "tiles": "a resource with your picture as the map of the pause menu: tiles map.png --out resources/my_map --postals postals.json",
}


@command("minimap", "The map picture of the pause menu and postal codes: " + ", ".join(ACTIONS), "assets",
         args=[arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
               arg("what", metavar="PATH", help="picture: the folder with the tiles; tiles: your picture"),
               arg("--out", metavar="PATH", required=True, help="picture: the PNG; tiles: the resource"),
               arg("--postals", metavar="JSON", help='tiles: codes to paint on it, [{"code": "8021", "x": 215.1, "y": -810.3}, ...]; adds /postal and exports'),
               arg("--shows", nargs=4, type=float, metavar=("WEST", "NORTH", "EAST", "SOUTH"),
                   help=f"tiles: the game coordinates of the borders of your picture ({minimap.WEST} {minimap.NORTH} {minimap.EAST} {minimap.SOUTH})"),
               arg("--size", type=int, default=2048, choices=minimap.SIZES, help="tiles: pixels of one of the six tiles (2048); the game has 1024"),
               arg("--force", action="store_true", help="replace the files that are there")],
         examples=["fivemforge minimap picture ./tiles --out map.png", "fivemforge minimap tiles map.png --out resources/my_map",
                   "fivemforge minimap tiles map.png --out resources/postal_map --postals postals.json"],
         notes=f"The map shows x {minimap.WEST} to {minimap.EAST} and y {minimap.NORTH} to {minimap.SOUTH}: a picture 2 wide and 3 high. "
               "Shape and place of the small map on the screen: fivemforge guide minimap-scaleform")
def run(a) -> dict:
    return _picture(a) if a.action == "picture" else _tiles(a)


def _picture(a) -> dict:
    folder, out = Path(a.what), Path(a.out)
    if not folder.is_dir():
        raise ForgeError(f"{folder} is no folder", "the folder with minimap_sea_0_0.ytd to minimap_sea_2_1.ytd, taken out of your game", next="fivemforge asset rpf --help")
    if out.suffix.lower() != ".png":
        raise ForgeError(f"--out {out.name} should end with .png", "for example --out map.png")
    if out.exists() and not a.force:
        raise ForgeError(f"{out} is there already", "--force replaces it")
    img = minimap.join(folder)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return {"ok": True, "picture": str(out), "size": [img.width, img.height], "metres_per_pixel": round(minimap.TILE * minimap.COLUMNS / img.width, 2),
            "pixel_of_a_place": f"x: (gameX + {-minimap.WEST}) / {minimap.TILE * minimap.COLUMNS / img.width:.4g}, y: ({minimap.NORTH} - gameY) / {minimap.TILE * minimap.COLUMNS / img.width:.4g}",
            "next": f"paint on it, then: fivemforge minimap tiles {out} --out resources/my_map"}


def _tiles(a) -> dict:
    picture, out = Path(a.what), Path(a.out)
    if (out / "stream" / "minimap_sea_0_0.ytd").exists() and not a.force:
        raise ForgeError(f"{out} has a map already", "--force replaces it")
    codes = minimap.postals(Path(a.postals)) if a.postals else None
    made = minimap.build(picture, out, a.size, a.shows, codes, a.force, home() / "minimap" / out.name)
    result = {"ok": True, "resource": str(out), "tiles": made["files"], "memory_mib": round(6 * a.size * a.size / 1048576 * 4 / 3 + 1),
              "look_at": [str(p) for p in made["pictures"]]}
    if made["empty"] > 0.02:
        result["empty"] = f"{made['empty']:.0%} of the map is transparent: the game shows its plain sea there"
    if codes:
        outside = [p["code"] for p in codes if not (minimap.WEST < p["x"] < minimap.EAST and minimap.SOUTH < p["y"] < minimap.NORTH)]
        double = sorted(code for code, n in Counter(p["code"].lower() for p in codes).items() if n > 1)[:10]
        result["postals"] = {"count": len(codes), "text_height_m": round(made["metres"]), **({"outside_of_the_map": outside[:10]} if outside else {}), **({"used_twice": double} if double else {}),
                             "script": "/postal <code> sets the waypoint; exports nearest(coords) and find(code)"}
    result["watch"] = ["other resources with files of these names replace the same tiles: only one map can win", "a client that already showed the old map may keep it until it joins again"]
    result["not_tested"] = "in the game: how far the picture can be read while zooming"
    result["next"] = f"fivemforge test {out}" if codes else f"fivemforge check {out}"
    return result
