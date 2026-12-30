"""prop: things that move by themselves or on a word of a script, and pictures that run."""

from __future__ import annotations

import tempfile
from pathlib import Path

from .. import blend
from ..registry import arg, command
from ..util import ForgeError

ACTIONS = {
    "spin": "a part turns for ever: fan, wheel, sign, radar",
    "open": "a lid, a door leaf, a drawer or a barrier with the clips open and close for a script",
    "animate": "the movement that is in the file (glb, blend, fbx) goes into the game",
    "scroll": "the picture on a material runs: conveyor belt, water, neon, stock ticker",
    "film": "a sheet of pictures plays on a material: screen, blinking sign, flames",
}
GIVEN = ("scale", "height", "turn", "origin", "lod", "triangles", "texture", "collision", "material")


def _numbers(text: str, how_many: int, option: str, example: str) -> tuple:
    try:
        out = tuple(float(v) for v in text.lower().replace("x", ",").split(","))
        if len(out) != how_many or any(v != v or abs(v) > 1e6 for v in out):
            raise ValueError
        return out
    except ValueError:
        raise ForgeError(f"{option} {text} is not {how_many} numbers", f"for example {option} {example}") from None


@command(
    "prop",
    "Props that move and pictures that run: " + ", ".join(ACTIONS),
    "assets",
    args=[
        arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
        arg("file", help="the model: glb, blend, fbx or obj"),
        arg("--out", metavar="PATH", help="resource folder"),
        arg("--name", metavar="NAME", help="name of the model in the game; default: the name of the file"),
        arg("--part", action="append", default=[], metavar="NAME", help="spin, open: object or material that moves; scroll, film: material whose picture runs"),
        arg("--rpm", type=float, default=30.0, metavar="N", help="spin: turns a minute; negative turns the other way (30)"),
        arg("--axis", metavar="AXIS", default="", help="spin, open: x, y or z, -x for the other way; default: the axle of a flat part, or the hinge"),
        arg("--angle", type=float, default=90.0, metavar="DEG", help="open: how far (90)"),
        arg("--hinge", metavar="SIDE", default="", help="open: left, right, front, back, top, bottom, or an edge such as back-bottom"),
        arg("--slide", metavar="X,Y,Z", help="open: moves by so many metres instead of turning: 0,-0.4,0 pulls a drawer out"),
        arg("--seconds", type=float, default=1.2, metavar="N", help="open: how long it takes (1.2)"),
        arg("--speed", metavar="RIGHT,UP", default="", help="scroll: pictures a second to the right and up, for example 0.5,0"),
        arg("--sheet", metavar="COLSxROWS", default="", help="film: how the pictures lie in the sheet, for example 4x2"),
        arg("--pictures", type=int, default=0, metavar="N", help="film: how many of them are used"),
        arg("--fps", type=float, default=12.0, metavar="N", help="film: pictures a second (12)"),
        arg("--scale", type=float, metavar="N", help="0.01 when the file is in centimetres"),
        arg("--height", type=float, metavar="M", help="make it this many metres high"),
        arg("--turn", type=float, metavar="DEG", help="turn the whole model"),
        arg("--origin", choices=["base", "centre", "keep"], help="where the model is held; base: middle of its foot"),
        arg("--lod", type=float, metavar="M", help="how far it is seen"),
        arg("--triangles", type=int, metavar="N", help="limit (15000)"),
        arg("--texture", type=int, metavar="PX", help="largest side of a texture (1024)"),
        arg("--collision", choices=["auto", "box", "convex", "mesh", "none"], help="shape one bumps into"),
        arg("--material", metavar="NAME", help="what it sounds like when hit, for example METAL_SOLID_MEDIUM"),
        arg("--edition", choices=["legacy", "enhanced", "both"], default="both", help="which game the files are for"),
        arg("--no-picture", action="store_true", help="skip the picture"),
        arg("--force", action="store_true", help="replace what this command made before"),
    ],
    examples=[
        "fivemforge prop spin fan.glb --part blades --rpm 90 --out resources/abc_fan",
        "fivemforge prop open chest.glb --part lid --angle 100 --out resources/abc_chest",
        "fivemforge prop open desk.glb --part drawer --slide 0,-0.35,0 --out resources/abc_desk",
        "fivemforge prop animate machine.glb --out resources/abc_machine",
        "fivemforge prop scroll belt.glb --part rubber --speed 0.4,0 --out resources/abc_belt",
        "fivemforge prop film sign.glb --part screen --sheet 4x2 --fps 8 --out resources/abc_sign",
    ],
    notes="A model that stands still: fivemforge map prop. More: fivemforge guide moving-props",
)
def prop(a) -> dict:
    from ..assets import moving, quoted

    source = Path(a.file)
    if not a.out:
        raise ForgeError(f"prop {a.action} needs --out", f"the folder of the resource, for example --out resources/abc_{a.action}")
    if not source.is_file():
        raise ForgeError(f"no file {source}", "a model: glb, blend, fbx or obj")
    if a.action in ("spin", "open") and not a.part:
        a.part = _choose(source, a.action)
    how: dict = {}
    if a.action == "spin":
        if not 0.5 <= abs(a.rpm) <= 1200:
            raise ForgeError(f"--rpm {a.rpm:g}", "0.5 to 1200 turns a minute, negative for the other way")
        how = {"axis": a.axis, "rpm": a.rpm}
    elif a.action == "open":
        if not 0.1 <= a.seconds <= 60 or not 1 <= abs(a.angle) <= 360:
            raise ForgeError(f"--seconds {a.seconds:g} --angle {a.angle:g}", "0.1 to 60 seconds, 1 to 360 degrees; a negative angle opens the other way")
        how = {"axis": a.axis, "angle": a.angle, "hinge": a.hinge, "seconds": a.seconds, "slide": _numbers(a.slide, 3, "--slide", "0,-0.4,0") if a.slide else None}
    elif a.action == "scroll":
        how = {"speed": _numbers(a.speed or "0.25,0", 2, "--speed", "0.5,0")}
    elif a.action == "film":
        if not a.sheet:
            raise ForgeError("prop film needs --sheet", "how the pictures lie in the texture, for example --sheet 4x2 for two rows of four")
        columns, rows = (int(v) for v in _numbers(a.sheet, 2, "--sheet", "4x2"))
        how = {"sheet": (columns, rows, a.pictures), "fps": a.fps}
    given = {k: getattr(a, k) for k in GIVEN if getattr(a, k) is not None}
    made = moving.make(source, a.name or source.stem, a.out, a.action, parts=a.part, edition=a.edition, force=a.force, picture=not a.no_picture, **how, **given)
    turns = "the wrong side turns, or the wrong way -> --axis, --hinge, a negative number, with --force"
    return {
        "ok": True,
        **made,
        "checked": "the clip was read back frame by frame" + ("" if a.no_picture else "; the picture is drawn from the pieces and the clip"),
        "not_tested": "in the game: that it starts, and how it feels",
        "try_it": f"ensure {Path(a.out).name}, then /{made['model']} in the chat puts it in front of you",
        "next": [
            *([] if a.no_picture else ["open the picture; " + (turns if a.action in ("spin", "open") else "wrong speed or direction -> other numbers, with --force")]),
            f"fivemforge check {quoted(a.out)}",
        ],
    }


def _choose(source: Path, action: str) -> list[str]:
    """Without --part: a file with one single thing means that one, else it is asked."""
    with tempfile.TemporaryDirectory(prefix="forge-moving-") as td:
        got = blend.run("moving_parts.py", {"file": str(source.resolve()), "out": td, "parts": ["\n"]})
    if action == "spin" and got["things"] == 1:
        return got["names"][:1]
    raise ForgeError(f"which part of {source.name} moves?", "--part takes one of: " + ", ".join(got["names"][:30]) + "; give it again for a second one")
