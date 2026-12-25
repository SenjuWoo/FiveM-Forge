"""anim: finds animations of the game and writes the code to play them, looks into clip dictionaries, makes own ones."""
from __future__ import annotations

import math
import re
from pathlib import Path

from .. import reload
from ..anims import code, convert, picture, pose, ycd
from ..clothing.skeleton import index
from ..registry import arg, command
from ..util import ForgeError, clip as cut, home, write_text

ACTIONS = {
    "play": "the animation for some words, and the client code that plays and ends it: play drink coffee",
    "list": "common actions that are known to work, with length and flag; words filter",
    "info": "what is inside a .ycd: clips, length, flag, prop hand, a strip of pictures",
    "convert": "an own animation on the ped: convert dance.fbx --dict me@dances_01 --out resources/my_emotes",
}


@command("anim", "Animations: " + ", ".join(ACTIONS), "assets",
         args=[arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
               arg("what", nargs="*", metavar="WORDS|FILE", help="play: words, or a dictionary (of the game, or an own .ycd) and a clip; info: a .ycd; convert: fbx, bvh, glb or blend files"),
               arg("--walk", action="store_true", help="play: upper body only, so the player can walk"),
               arg("--once", action="store_true", help="play: do not repeat it"),
               arg("--hold", action="store_true", help="play: stay in the last pose"),
               arg("--prop", metavar="MODEL[:left|right]", help="play: put a prop into the hand"),
               arg("--as", dest="format", choices=["code", *code.MENUS], default="code", help="play: client code, or an entry for the list of an emote menu"),
               arg("--clip", action="append", metavar="NAME", help="info, convert: only this clip; repeat it"),
               arg("--dict", metavar="NAME", help="convert: name of the dictionary; must be unique on the server, so begin with your name: me@dances_01"),
               arg("--out", metavar="DIR", help="convert: the resource; the file goes to its stream folder"),
               arg("--loop", action="store_true", help="convert: make the end run into the beginning"),
               arg("--move", action="store_true", help="convert: the ped goes along with the animation instead of staying on the spot"),
               arg("--from", type=float, metavar="S", dest="start", help="convert: cut away everything before this second"),
               arg("--to", type=float, metavar="S", help="convert: cut away everything after this second"),
               arg("--turn", type=float, metavar="DEG", help="convert: turn it to the left by this much; by default it is turned to face forward"),
               arg("--floor", action="store_true", help="convert: the floor is z = 0 of the file; by default the lowest moment touches the ground (use it for jumps and climbing)"),
               arg("--map", action="append", default=[], metavar="PART=BONE", help="convert: a bone the names do not give away, for example L.hand=wrist_02 or hips=root"),
               arg("--armature", metavar="NAME", help="convert: which skeleton of a file with several"),
               arg("--force", action="store_true", help="convert: replace a dictionary the resource already has"),
               arg("--limit", type=int, default=20, metavar="N", help="rows to print (20)")],
         examples=["fivemforge anim play lean wall", "fivemforge anim play carry box --walk", "fivemforge anim play mp_common givetake1_a --once",
                   "fivemforge anim list sit", "fivemforge anim info stream/me@dances_01.ycd", "fivemforge anim convert dance.fbx --dict me@dances_01 --out resources/my_emotes --loop"],
         notes="A whole emote resource with a menu, props and emotes for two: fivemforge new emotes. Names of the game without code: fivemforge data anims WORDS")
def anim(a) -> dict:
    if a.action == "list":
        return _list(a)
    if not a.what:
        raise ForgeError(f"anim {a.action} needs {'words' if a.action == 'play' else 'a file'}", ACTIONS[a.action], next="fivemforge anim --help")
    return {"play": _play, "info": _info, "convert": _convert}[a.action](a)


def _list(a) -> dict:
    words = [w.lower() for w in a.what]
    rows = [{"for": x["for"], "play": f"{x['dict']} {x['clip']}", "seconds": x["seconds"], "flag": x["flag"],
             **{k: x[k] for k in ("prop", "scenario") if k in x}, **({"for_two": True} if "partner" in x else {})}
            for x in code.actions() if all(any(w in f for f in x["for"].split()) for w in words)]
    if not rows:
        raise ForgeError(f"no common action for {' '.join(a.what)!r}", "search all animations of the game", next=f"fivemforge data anims {' '.join(a.what)}")
    out = cut(rows, a.limit, "add a word, or --limit 100")
    return {"ok": True, "actions": out.pop("items"), **out, "next": "fivemforge anim play <words>"}


# ---- play ------------------------------------------------------------------------------------------------------------------

def _play(a) -> dict:
    if sum((a.walk, a.once, a.hold)) > 1 and not (a.walk and a.once != a.hold):
        raise ForgeError("--once and --hold exclude each other", "--once ends with the clip, --hold stays in its last pose")
    found = code.find(a.what)
    others, scenario, partner = found.pop("others"), found.pop("scenario", None), found.pop("partner", None)
    lasts = found.pop("seconds", None)
    flag = found["flag"]
    if a.once or a.hold:
        flag = flag & ~(code.LOOP | code.HOLD) | (code.HOLD if a.hold else 0)
    if a.walk:
        flag |= code.UPPER | code.WALK
    found["flag"] = flag
    if a.prop:
        model, _, hand = a.prop.partition(":")
        if hand and hand not in code.BONES:
            raise ForgeError(f"--prop {a.prop}: unknown hand {hand}", "write --prop model:left or model:right")
        found["prop"] = model
        found["bone"] = code.BONES[hand] if hand else found.get("bone", code.BONES["right"])
    out = {"ok": True, **found, "means": code.flag_text(flag), **({"clip_seconds": lasts} if lasts else {})}
    if a.format == "code":
        out["code"] = code.lua(found)
    else:
        out.update(entry=code.entry(found, a.format, partner), put_it=code.MENUS[a.format])
    if scenario:
        out["or_scenario"] = code.scenario_lua(scenario)
    if partner:
        out["partner"] = {**partner, "note": "where the second ped stands, seen from the first: metres to its right, in front, and degrees; fivemforge new emotes does this with consent"}
    if others:
        out["others"] = others
    out["next"] = "fivemforge anim play <dictionary> <clip> for one of the others" if others else "fivemforge guide animations"
    return out


# ---- info ------------------------------------------------------------------------------------------------------------------

def _hand(clip: ycd.Clip) -> str | None:
    """The hand whose prop bone the clip moves away from its rest: the prop is meant to hang there without an offset."""
    middle = clip.pose(clip.seconds / 2)
    away = {side: math.dist(middle[(tag, ycd.POSITION)], pose.LOCAL[index()[bone]][0])
            for side, bone in (("right", "PH_R_Hand"), ("left", "PH_L_Hand")) for tag in (code.BONES[side],) if (tag, ycd.POSITION) in middle}
    side = max(away, key=away.get, default=None)
    return side if side and away[side] > 0.06 else None


def describe(clip: ycd.Clip) -> dict:
    first, last = clip.pose(0), clip.pose(clip.seconds)
    turning = clip.tracks(ycd.ROTATION)
    body = "whole" if turning & {58271, 51826} else "upper" if turning else "face only" if clip.parts else "none"
    apart = max((ycd.error(q, last[k]) for k, q in first.items() if k[1] == ycd.ROTATION and k in last), default=0.0)
    loops = apart < 8
    out: dict = {"clip": clip.name, "seconds": round(clip.seconds, 2), "body": body, "loops": loops, "flag": (1 if loops else 0) | (48 if body == "upper" else 0)}
    hand = _hand(clip) if body != "face only" else None
    if hand:
        out["prop_bone"] = f"{code.BONES[hand]} ({hand} hand, no offset)"
    here, there = first.get((0, ycd.MOVER)), last.get((0, ycd.MOVER))
    if here and math.dist(here[:2], there[:2]) > 0.1:
        out["travels_m"] = round(math.dist(here[:2], there[:2]), 2)
    return out


def _picture(name: str, clip: ycd.Clip) -> dict:
    return picture.strip(clip, home() / "anims" / f"{name}-{clip.name}.png".replace("^", "_"))


def _info(a) -> dict:
    path = Path(a.what[0])
    if not path.is_file():
        raise ForgeError(f"no such file: {path}", "give a .ycd; for a dictionary of the game by name use anim play", next=f"fivemforge anim play {path.name}")
    clips = ycd.read(path)
    if a.clip:
        unknown = [c for c in a.clip if c.lower() not in {x.name.lower() for x in clips}]
        if unknown:
            raise ForgeError(f"{path.name} has no clip {unknown[0]}", f"clips: {', '.join(x.name for x in clips[:20])}")
        clips = [x for x in clips if x.name.lower() in {c.lower() for c in a.clip}]
    clips.sort(key=lambda c: c.name)
    name = path.name.split(".")[0]
    out = cut([describe(c) for c in clips], a.limit, f"--clip NAME, or --limit {len(clips)}")
    bodies = [c for c in clips if c.tracks(ycd.ROTATION)]
    shown = [_picture(name, c) for c in bodies[:4]]
    result = {"ok": True, "dict": name, "clips": out.pop("items"), **out}
    if shown:
        result.update(look_at=[s["picture"] for s in shown], picture_shows=f"8 moments from the start to the end; rows: {'; '.join(shown[0]['rows'])}; blue is the left arm and leg")
        if len(bodies) > 4:
            result["pictures"] = f"of the first 4 of {len(bodies)} clips; --clip NAME shows another"
    return result


# ---- convert ---------------------------------------------------------------------------------------------------------------

def _target(a) -> tuple[Path, str]:
    if not a.dict:
        raise ForgeError("convert needs --dict", "the dictionary is what scripts ask for; begin it with your name, for example --dict me@dances_01")
    if not re.fullmatch(r"[a-z0-9_@]{3,60}", a.dict):
        raise ForgeError(f"{a.dict!r} is no good name for a dictionary", "use lower-case letters, digits, _ and @, for example me@dances_01")
    if a.dict in {x["dict"] for x in code.actions()} or a.dict in code._game():
        raise ForgeError(f"the game has a dictionary {a.dict} itself; yours would replace it for every player", "begin the name with your own: me@" + a.dict.rsplit("@", 1)[-1])
    if not a.out:
        raise ForgeError("convert needs --out", "the folder of the resource it belongs to, for example --out resources/my_emotes")
    root = Path(a.out)
    target = root / "stream" / f"{a.dict}.ycd"
    if target.exists() and not a.force:
        raise ForgeError(f"{a.dict}.ycd is there already", "--force replaces it; give all clips of the dictionary in one call")
    return target, a.dict


def _convert(a) -> dict:
    target, name = _target(a)
    if a.start is not None and a.start < 0 or a.to is not None and a.to <= (a.start or 0):
        raise ForgeError("--from and --to do not fit together", "both are seconds of the source, --to is the later one")
    given = {}
    for m in a.map:
        part, eq, bone = m.partition("=")
        if not eq:
            raise ForgeError(f"--map {m}: no =", "write it as part=bone, for example --map L.hand=wrist_02")
        given[part.strip()] = bone.strip()
    motions, notes = {}, {}
    for file in map(Path, a.what):
        source = convert.load(file, a.armature, a.clip if len(a.what) == 1 else None)
        for clip, called in zip(source["clips"], convert.names(source, file)):
            if called in motions:
                raise ForgeError(f"two clips would be called {called}", "rename one of the files")
            motions[called], notes[called] = convert.convert(source, clip, given, a.loop, a.move, a.start or 0.0, a.to, a.turn, a.floor)
    check = ycd.write(name, motions, target)

    manifest = Path(a.out) / "fxmanifest.lua"
    if not manifest.exists():
        write_text(manifest, "fx_version 'cerulean'\ngame 'gta5'\n\ndescription 'Animations'\nversion '1.0.0'\n")
    back = {c.name: c for c in ycd.read(target)}
    pictures = [_picture(name, back[n])["picture"] for n in list(motions)[:6]]
    first = next(iter(motions))
    return {"ok": True, "file": str(target), "dict": name, "clips": [{**describe(back[n]), **notes[n]} for n in motions], "read_back": f"differs by {check['degrees']} degrees and {check['mm']} mm at most",
            "look_at": pictures, "picture_shows": "8 moments from the start to the end, front and right side, as the game will read them; blue is the left arm and leg",
            "not_tested": "how it looks in the game; the pictures show the skeleton, not skin and clothes", **reload.note("animation"),
            "next": f"fivemforge anim play \"{target.as_posix()}\" {first}"}
