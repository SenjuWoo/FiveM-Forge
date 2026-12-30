"""draw: signs, posters, logos, graffiti, camouflage and wear out of words, as a picture or as a finished prop."""

from __future__ import annotations

import tempfile
from pathlib import Path

from ..registry import arg, command
from ..util import ForgeError

ACTIONS = {"sign": "words as a sign, poster, logo or graffiti", "camo": "a camouflage or colour pattern without a seam", "wear": "make a picture dirty, scratched and old"}
STANDS = {"wall": "a board that hangs on a wall", "posts": "a board on two posts", "sticker": "a flat picture on a wall, transparent where the picture is"}


def _size(text: str) -> tuple[int, int]:
    try:
        w, h = (int(v) for v in text.lower().split("x"))
        return w, h
    except ValueError:
        raise ForgeError(f"--size {text}", "width x height in pixels, for example --size 1024x512") from None


@command(
    "draw",
    "Signs, posters, logos, graffiti and camouflage out of words, as a picture or a finished prop: " + ", ".join(ACTIONS),
    "assets",
    args=[
        arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
        arg("what", nargs="?", help='sign: the words in quotes, | begins a new line; wear: the picture'),
        arg("--style", default="shop", choices=["shop", "neon", "street", "warning", "poster", "graffiti", "logo", "stencil"], help="sign: how it looks (shop)"),
        arg("--small", metavar="WORDS", help="sign: a second line in small letters"),
        arg("--colours", "--colors", metavar="LIST", help='sign: ground, letters, extra; camo: 2 to 6 of them, for example "#4b5320,#2f3a1c,#8a7f5c"'),
        arg("--font", metavar="NAME", help="sign: a font of this PC by name, or a .ttf file"),
        arg("--picture", metavar="FILE", help="sign: a picture or logo beside, above or inside the words"),
        arg("--size", metavar="WxH", help="pixels, for example 1024x512"),
        arg("--wear", type=float, default=0.0, metavar="N", help="0 to 1: 0.2 used, 0.5 old, 0.9 a wreck"),
        arg("--patches", type=float, default=1.0, metavar="N", help="camo: size of the patches (1)"),
        arg("--digital", action="store_true", help="camo: made of squares"),
        arg("--seed", type=int, default=1, metavar="N", help="another number is another accident: drips, patches, scratches"),
        arg("--out", metavar="FILE", help="the .png"),
        arg("--prop", metavar="FOLDER", help="sign: also make a resource with it as a prop"),
        arg("--name", metavar="NAME", help="sign: name of the prop in the game"),
        arg("--wide", type=float, default=0.0, metavar="M", help="sign: how wide the prop is in metres"),
        arg("--stand", choices=list(STANDS), help="sign: " + "; ".join(f"{k}: {v}" for k, v in STANDS.items())),
        arg("--force", action="store_true", help="replace what exists"),
    ],
    examples=[
        'fivemforge draw sign "Rosa\'s Bakery" --small "since 1984" --out bakery.png',
        'fivemforge draw sign "OPEN" --style neon --colours "#ff2d6f" --prop resources/abc_open --wide 1.2',
        'fivemforge draw sign "NORTHSIDE" --style graffiti --prop resources/abc_tag --wide 3',
        'fivemforge draw sign "HARBOR KINGS" --style logo --small "since 09" --out logo.png',
        'fivemforge draw camo --colours "#4b5320,#2f3a1c,#8a7f5c,#1d1d18" --out camo.png',
        "fivemforge draw wear logo.png --wear 0.5 --out old.png",
    ],
    notes="Into a model: fivemforge texture set <model or .ytd> <picture>. More: fivemforge guide textures#draw",
)
def draw(a) -> dict:
    from ..assets import file_out, paint, quoted
    from ..clothing import images
    from ..maps.package import clean_name

    if not a.out and not a.prop:
        raise ForgeError(f"draw {a.action} needs --out", "the picture to write, for example --out sign.png" + ("; or --prop <folder> for a prop" if a.action == "sign" else ""))
    if a.prop and a.action != "sign":
        raise ForgeError("--prop belongs to draw sign", "give --out camo.png, then fivemforge texture set <model> camo.png")
    out = file_out(a.out, Path(a.out)) if a.out else Path(a.prop) / ".forge" / "sign.png"
    if out.suffix.lower() != ".png":
        raise ForgeError(f"{out.name} is no .png", "for example --out sign.png")
    if out.exists() and not a.force and a.out:
        raise ForgeError(f"{out} exists", "another --out, or --force replaces it")
    if not 0 <= a.wear <= 1:
        raise ForgeError(f"--wear {a.wear:g}", "0 to 1: 0.2 is used, 0.5 is old, 0.9 is a wreck")
    if a.prop:
        clean_name(a.name or Path(a.prop).name)  # before anything is written
    colours = [c.strip() for c in (a.colours or "").split(",") if c.strip()]
    said: dict = {}
    if a.action == "wear":
        if not a.what:
            raise ForgeError("which picture?", "fivemforge draw wear logo.png --wear 0.5 --out old.png")
        img = paint.wear(images.load(a.what), a.wear or 0.4, a.seed)
    elif a.action == "camo":
        img = paint.camo(_size(a.size or "512x512"), colours or ["#4b5320", "#2f3a1c", "#8a7f5c", "#1d1d18"], a.patches, a.seed, a.digital)
        said = {"repeats": "without a seam in both directions"}
    else:
        high = {"street": "1024x256", "poster": "512x1024", "logo": "512x512"}.get(a.style, "1024x512")
        img, said = paint.sign(a.what or "", a.small or "", a.style, _size(a.size or high), colours, a.font or "", images.load(a.picture) if a.picture else None, a.seed)
    if a.wear and a.action != "wear":
        img = paint.wear(img, a.wear, a.seed)
    img.save(out)
    result = {"ok": True, "picture": str(out), "size": f"{img.width}x{img.height}", **said}
    if any(v & (v - 1) for v in (img.width, img.height)):
        result["note"] = "the sides are no powers of two (256, 512, 1024): the picture is scaled when it goes into a model"
    if not a.prop:
        return {**result, "next": ["open the picture; another --seed, --style or --colours changes it",
                                   f"into a model: fivemforge texture set <file.ytd or model> {quoted(out)}",
                                   *(['as a prop: the same command with --prop resources/<name>'] if a.action == "sign" else [])]}
    return {**result, **_prop(a, out, img, said)}


def _prop(a, png: Path, img, said: dict) -> dict:
    from ..assets import board, quoted
    from ..maps import props

    stand = a.stand or ("sticker" if said["transparent"] else "wall")
    wide = a.wide or (2.0 if img.width >= img.height else 1.0)
    if not 0.05 <= wide <= 40:
        raise ForgeError(f"--wide {wide:g}", "metres, 0.05 to 40")
    folder = Path(a.prop)
    name = a.name or folder.name
    with tempfile.TemporaryDirectory(prefix="forge-sign-") as td:
        model = board.build(Path(td) / "sign.glb", png, wide, wide * img.height / img.width, stand, glow=a.style == "neon", clear=said["transparent"])
        made = props.generate(model, name, folder, force=a.force, origin="keep", collision="none" if stand == "sticker" else "auto", texture=min(2048, max(img.width, img.height)))
    return {
        "prop": made["model"],
        "resource": made["resource"],
        "metres": made["size"],
        "stand": STANDS[stand],
        "files": made["files"],
        **({"notes": made["notes"]} if made.get("notes") else {}),
        "place_it": "its back lies on the wall: put it there with a map editor or fivemforge map build; it faces south at heading 0",
        "not_tested": "loading in the game",
        "next": [f"fivemforge asset view {quoted(folder / 'stream' / (made['model'] + '.ydr'))} --out pictures", f"fivemforge check {quoted(folder)}",
                 "it stands in the world with: fivemforge guide props"],
    }
