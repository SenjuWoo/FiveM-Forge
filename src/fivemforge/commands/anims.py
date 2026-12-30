"""anim: finds animations of the game and writes the code to play them, makes and changes own ones, finds the moments for their sounds."""
from __future__ import annotations

import math
import re
from pathlib import Path

from .. import reload
from ..anims import code, compose, convert, edit, picture, pose, timing, ycd
from ..clothing.skeleton import bones, index
from ..registry import arg, command
from ..util import ForgeError, clip as cut, home, load_json, shell_word, write_text

ACTIONS = {
    "play": "the animation for some words, and the client code that plays and ends it: play drink coffee",
    "list": "common actions that are known to work, with length and flag; words filter",
    "make": "a new animation from poses in words: make drink handshake, or a .json of your own (--show prints one to start from), --dict me@emotes_01 --out resources/my_emotes",
    "edit": "change or join clips, own or of the game: edit mp_common:givetake1_a --do \"cut 0 1.5; mirror\" --dict me@emotes_02 --out resources/my_emotes",
    "timing": "the moments of a clip that make a sound (steps, touches, blows), and the sounds line for an emote",
    "preview": "a clip together with its sounds: preview clap, or preview my.ycd:clip --sound clap@0.27; --out x.mp4 films it",
    "info": "what is inside a .ycd: clips, length, flag, prop hand, a strip of pictures",
    "convert": "an own animation on the ped: convert dance.fbx --dict me@dances_01 --out resources/my_emotes",
}
CLIP_NAME = re.compile(r"[a-z0-9_]{1,40}")


@command("anim", "Animations: " + ", ".join(ACTIONS), "assets",
         args=[arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
               arg("what", nargs="*", metavar="WORDS|FILE", help="play: words, or a dictionary (of the game, or an own .ycd) and a clip; make: ready motions or .json files; edit, timing, preview: those too, file.ycd:clip, or dictionary:clip of the game; info: a .ycd; convert: fbx, bvh, glb or blend files"),
               arg("--do", metavar="STEPS", help="edit: steps separated by ; : " + ", ".join(edit.STEPS)),
               arg("--upper", metavar="CLIP", help="edit: the body above the hips from this clip"),
               arg("--show", action="store_true", help="make: print the description of a ready motion, to change it in a .json file"),
               arg("--sound", action="append", default=[], metavar="NAME@S", help="preview: a ready sound or a file at this second; repeat it"),
               arg("--sounds", metavar="DIR", help="preview: your sound files, found by name"),
               arg("--walk", action="store_true", help="play: upper body only, so the player can walk"),
               arg("--once", action="store_true", help="play: do not repeat it"),
               arg("--hold", action="store_true", help="play: stay in the last pose"),
               arg("--prop", metavar="MODEL[:left|right]", help="play: put a prop into the hand"),
               arg("--as", dest="format", choices=["code", *code.MENUS], default="code", help="play: client code, or an entry for the list of an emote menu"),
               arg("--clip", action="append", metavar="NAME", help="info, convert: only this clip; repeat it. edit: name of the new clip"),
               arg("--dict", metavar="NAME", help="make, edit, convert: name of the dictionary; must be unique on the server, so begin with your name: me@dances_01"),
               arg("--out", metavar="DIR", help="make, edit, convert: the resource; the file goes to its stream folder. preview: an .mp4"),
               arg("--loop", action="store_true", help="edit, convert: make the end run into the beginning"),
               arg("--move", action="store_true", help="convert: the ped goes along with the animation instead of staying on the spot"),
               arg("--from", type=float, metavar="S", dest="start", help="convert: cut away everything before this second"),
               arg("--to", type=float, metavar="S", help="convert: cut away everything after this second"),
               arg("--turn", type=float, metavar="DEG", help="convert: turn it to the left by this much; by default it is turned to face forward"),
               arg("--floor", action="store_true", help="convert: the floor is z = 0 of the file; by default the lowest moment touches the ground (use it for jumps and climbing)"),
               arg("--map", action="append", default=[], metavar="PART=BONE", help="convert: a bone the names do not give away, for example L.hand=wrist_02 or hips=root"),
               arg("--armature", metavar="NAME", help="convert: which skeleton of a file with several"),
               arg("--force", action="store_true", help="make, edit, convert: replace a dictionary the resource already has; preview: replace the video"),
               arg("--limit", type=int, default=20, metavar="N", help="rows to print (20)")],
         examples=["fivemforge anim play lean wall", "fivemforge anim play carry box --walk", "fivemforge anim play mp_common givetake1_a --once",
                   "fivemforge anim make clap --dict me@emotes_01 --out resources/my_emotes", "fivemforge anim timing mp_common:givetake1_a", "fivemforge anim info stream/me@dances_01.ycd", "fivemforge anim convert dance.fbx --dict me@dances_01 --out resources/my_emotes --loop"],
         notes="A whole emote resource with a menu, props and emotes for two: fivemforge new emotes. Names of the game without code: fivemforge data anims WORDS")
def anim(a) -> dict:
    if a.action == "list":
        return _list(a)
    if a.action == "make" and not a.what:
        return _ready(a)
    if not a.what:
        raise ForgeError(f"anim {a.action} needs {'words' if a.action == 'play' else 'a file'}", ACTIONS[a.action], next="fivemforge anim --help")
    return {"play": _play, "make": _make, "edit": _edit, "timing": _timing, "preview": _preview, "info": _info, "convert": _convert}[a.action](a)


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


# ---- make and edit ---------------------------------------------------------------------------------------------------------

def _ready(a) -> dict:
    return {"ok": True, "ready": {n: m["about"] + (" (for two)" if "partner" in m else "") for n, m in compose.ready().items()}, "poses": {n: p["about"] for n, p in compose.library()["poses"].items()},
            "next": "fivemforge anim make drink --show"}


def _described(what: str) -> list[tuple[str, dict]]:
    if not what.lower().endswith(".json"):
        ready = compose.ready()
        if what not in ready:
            near = compose.matching([what])[:5]
            raise ForgeError(f"no ready motion {what!r}", (f"near it: {', '.join(near)}; " if near else "") + "or describe your own in a .json file; the names", next="fivemforge anim make")
        return [(what, ready[what])]
    path = Path(what)
    try:
        data = load_json(path)
    except (OSError, ValueError) as e:
        raise ForgeError(f"{path} cannot be read: {e}", "a complete one to start from: --show", next="fivemforge anim make drink --show") from None
    if isinstance(data, dict) and isinstance(data.get("description"), dict):  # the saved answer of --show
        data = data["description"]
    many = data.get("motions") if isinstance(data, dict) else None
    if isinstance(many, dict) and many:
        return list(many.items())
    if not isinstance(data, dict):
        raise ForgeError(f"{path.name} describes no motion", "an object with seconds and keys", next="fivemforge anim make drink --show")
    return [(str(data.get("name", path.stem)), data)]


def _clip(name: str, motion: ycd.Motion) -> ycd.Clip:
    return ycd.Clip(name, [(motion, 0.0, motion.seconds, 1.0)])


def _beside(data: dict, made: list) -> tuple | None:
    p = data.get("partner")
    return (_clip(made[1].name, made[1].motion), float(p.get("right", 0)), float(p.get("front", 1.1)), float(p.get("heading", 180))) if p else None


def _emote(data: dict, made: list, name: str) -> str:
    """The line for Config.Emotes of the emotes template."""
    one = made[0]
    upper = "hips" not in str(data.get("keys")) and "pose" not in str(data.get("keys")) and data.get("base", "stand") == "stand" and "partner" not in data
    flag = 2 if data.get("flag") == "hold" else 1 if data.get("loop") else 0
    flag += 48 if upper else 0
    label = " ".join(re.sub(r"['\\\\]", "", str(data.get("label") or one.name.replace("_", " ").capitalize())).split())
    rows = [f"id = '{one.name}'", f"label = '{label}'", "group = 'Own'", f"dict = '{name}'", f"clip = '{one.name}'", f"flag = {flag}"]
    if data.get("prop"):
        model, _, hand = str(data["prop"]).partition(":")
        if not re.fullmatch(r"\w+", model) or hand and hand not in code.BONES:
            raise ForgeError(f"{one.name}: prop is {data['prop']!r}", "a model, with the hand when it is the left one: prop_cs_burger_01:left")
        rows.append(f"prop = {{ model = `{model}`, bone = {code.BONES.get(hand, code.BONES['right'])} }}")
    if len(made) > 1:
        p = data["partner"]
        rows.append(f"partner = {{ dict = '{name}', clip = '{made[1].name}', right = {float(p.get('right', 0)):g}, front = {float(p.get('front', 1.1)):g}, heading = {float(p.get('heading', 180)):g} }}")
    heard = [c for c in one.cues if c.get("sound")]
    if heard:
        rows.append(timing.line(heard, one.motion.seconds))
    return "{ " + ", ".join(rows) + " },"


def _make(a) -> dict:
    wanted = [w for what in a.what for w in _described(what)]
    if a.show:
        name, data = wanted[0]
        return {"ok": True, "file": f"{name}.json", "description": data, "a_key": compose.KEY, "a_hand": compose.HAND_KEYS, "a_foot": compose.FOOT_KEYS, "head": list(compose.HEAD), "fingers": list(compose.SHAPES), "ease": list(compose.EASES),
                "poses": list(compose.library()["poses"]), "means": "metres and degrees as the ped sees them; hips is an offset; a key says only what changes, hold keeps it; partner: a second ped with keys of its own, its hands may go to other.right_hand or other.back",
                "next": f"fivemforge anim make {name}.json --dict me@emotes_01 --out resources/my_emotes"}
    target, name = _target(a)
    motions, rows, emotes, pictures, sounds = {}, [], [], [], []
    for called, data in wanted:
        if not CLIP_NAME.fullmatch(called):
            raise ForgeError(f"{called!r} is no good name for a clip", "lower-case letters, digits and _")
        made = compose.make(data, called)
        for m in made:
            if m.name in motions:
                raise ForgeError(f"two clips would be called {m.name}", "give one another name")
            motions[m.name] = m.motion
            rows.append({"clip": m.name, "seconds": round(m.motion.seconds, 2), **({"problems": m.problems[:6]} if m.problems else {})})
        emotes.append(_emote(data, made, name))
        sounds += [c["sound"] for c in made[0].cues if c.get("sound")]
        if len(pictures) < 6:
            pictures.append(picture.strip(_clip(called, made[0].motion), home() / "anims" / f"{name}-{called}.png", partner=_beside(data, made))["picture"])
    check = _written(a, target, name, motions)
    heard = " ".join(dict.fromkeys(sounds))
    return {"ok": True, "file": str(target), "dict": name, "clips": rows, "read_back": f"differs by {check['degrees']} degrees and {check['mm']} mm at most", "emotes": emotes, "put_it": "in Config.Emotes of fivemforge new emotes",
            "look_at": pictures, "picture_shows": "8 moments, front and right side; blue is the left arm and leg, darker the partner", "not_tested": "how it looks in the game", **reload.note("animation"),
            "next": [f"fivemforge anim preview {shell_word(a.what[0])} --out preview.mp4", *([f"fivemforge audio make {heard} --out wav"] if heard else [])]}


def _written(a, target: Path, name: str, motions: dict) -> dict:
    check = ycd.write(name, motions, target)
    manifest = Path(a.out) / "fxmanifest.lua"
    if not manifest.exists():
        write_text(manifest, "fx_version 'cerulean'\ngame 'gta5'\n\ndescription 'Animations'\nversion '1.0.0'\n")
    return check


def _edit(a) -> dict:
    steps = edit.parse(a.do)
    if a.loop:
        steps.append(("loop", []))
    if not steps and len(a.what) == 1 and not a.upper:
        raise ForgeError("nothing to do", "--do with steps, --upper with another clip, or several clips to join: " + "; ".join(s[3] for s in edit.STEPS.values()))
    target, name = _target(a)
    if a.clip and (len(a.clip) > 1 or not CLIP_NAME.fullmatch(a.clip[0])):
        raise ForgeError(f"{' '.join(a.clip)!r} is no good name for a clip", "one name of lower-case letters, digits and _")
    parts = [_any(w)[:2] for w in a.what]
    tracks = parts[0][1]
    for _, more in parts[1:]:
        tracks = edit.joined(tracks, more)
    if a.upper:
        tracks = edit.combined(tracks, _any(a.upper)[1])
    tracks, said = edit.apply(tracks, steps)
    called = a.clip[0] if a.clip else re.sub(r"[^a-z0-9_]+", "_", parts[0][0].lower()).strip("_") or "clip"
    motion = pose.motion(tracks)
    check = _written(a, target, name, {called: motion})
    back = next(c for c in ycd.read(target) if c.name == called)
    return {"ok": True, "file": str(target), "dict": name, "from": a.what, "clips": [{**describe(back), **said}], "read_back": f"differs by {check['degrees']} degrees and {check['mm']} mm at most",
            "look_at": [_picture(name, back)["picture"]], "picture_shows": "8 moments from the start to the end, front and right side; blue is the left arm and leg", "not_tested": "how it looks in the game", **reload.note("animation"),
            "next": [f"fivemforge anim timing \"{target.as_posix()}:{called}\"", f"fivemforge anim play \"{target.as_posix()}\" {called}"]}


# ---- timing and preview ------------------------------------------------------------------------------------------------------

def _any(what: str) -> tuple[str, dict, ycd.Clip, list, tuple | None]:
    """(name, tracks, clip, cues, partner) of a motion in words or of a clip."""
    if what.lower().endswith(".json") or what in compose.ready():
        name, data = _described(what)[0]
        made = compose.make(data, name)
        return name, made[0].motion.tracks, _clip(name, made[0].motion), [c for c in made[0].cues if c.get("sound")], _beside(data, made)
    _, clip = edit.opened(what)
    tracks = edit.frames(clip)
    return clip.name, tracks, _clip(clip.name, pose.motion(edit.full(tracks))), [], None


def _timing(a) -> dict:
    name, tracks, clip, cues, _ = _any(a.what[0])
    found = timing.moments(tracks)
    out = {"ok": True, "clip": name, "length_s": round(clip.seconds, 2), "moments": found, "sounds": timing.line(cues or found, clip.seconds),
           "means": "at: second of the clip; phase: share of it, what an emote's sounds line wants; strength: 1 is hard. sounds: ready ones that could fit, the first stands in the line: choose by what the scene is",
           "next": f"fivemforge anim preview \"{a.what[0]}\" " + " ".join(f"--sound {m['sounds'][0]}@{m['at']}" for m in found[:4])}
    if not found:
        out.update(note="nothing in it lands, touches or stops: a calm clip; set sounds by hand", next="fivemforge guide animations")
    return out


def _preview(a) -> dict:
    name, _, clip, cues, partner = _any(a.what[0])
    cues = [timing.spoken(s, clip.seconds) for s in a.sound] or cues
    folder = Path(a.sounds) if a.sounds else None
    if folder and not folder.is_dir():
        raise ForgeError(f"no folder {folder}", "the folder with your .wav files")
    times = max(1, min(8, math.ceil(4 / clip.seconds))) if a.out else 1
    heard = timing.mixed(cues, clip.seconds, times, folder)
    shown = timing.sheet(clip, cues, timing.mixed(cues, clip.seconds, 1, folder) if times > 1 else heard, home() / "anims" / f"preview-{re.sub('[^A-Za-z0-9_]+', '_', name)}.png", partner)
    out = {"ok": True, "clip": name, **({"sounds": timing.line(cues, clip.seconds)} if cues else {}), "look_at": [shown["poses"], shown["sound"]], "poses_at": shown["at_seconds"],
           "picture_shows": "the poses at the moments of the sounds (first picture), and the sound with these moments marked (second)"}
    if a.out:
        path = Path(a.out)
        if path.suffix.lower() != ".mp4":
            raise ForgeError(f"--out {a.out}", "preview writes an .mp4")
        if path.exists() and not a.force:
            raise ForgeError(f"{path} is there already", "--force replaces it")
        out.update(film=str(timing.film(clip, heard, path, times, partner)), repeats=times)
    if not cues:
        out.update(note="without a sound: --sound name@second adds one, for example --sound clap@0.27", next=f"fivemforge anim timing {shell_word(a.what[0])}")
    return {"next": "fivemforge guide animations", **out}


# ---- info ------------------------------------------------------------------------------------------------------------------

def _hand(clip: ycd.Clip) -> str | None:
    """The hand whose prop bone the clip moves away from its rest: the prop is meant to hang there without an offset."""
    middle = clip.pose(clip.seconds / 2)
    away = {side: math.dist(middle[(tag, ycd.POSITION)], pose.LOCAL[index()[bone]][0])
            for side, bone in (("right", "PH_R_Hand"), ("left", "PH_L_Hand")) for tag in (code.BONES[side],) if (tag, ycd.POSITION) in middle}
    side = max(away, key=away.get, default=None)
    return side if side and away[side] > 0.06 else None


def _of_a_ped(clip: ycd.Clip) -> bool:
    """Clips of doors, laptops and weapons lie beside those of peds, often in the same dictionary. They turn bones no ped has."""
    turned = clip.tracks(ycd.ROTATION) | clip.tracks(ycd.POSITION)
    return bool(clip.parts) and (not turned or bool((turned - {0}) & {b[1] for b in bones()}))


def _object(clip: ycd.Clip) -> dict:
    first, last = clip.pose(0), clip.pose(clip.seconds)
    loops = max((ycd.error(q, last[k]) for k, q in first.items() if k[1] == ycd.ROTATION and k in last), default=0.0) < 8
    moves = len(clip.tracks(ycd.ROTATION) | clip.tracks(ycd.POSITION))
    return {"clip": clip.name, "seconds": round(clip.seconds, 2), "body": "object", "loops": loops, "moving_bones": moves,
            "play_with": "PlayEntityAnim(entity, clip, dict, 1000.0, loop, stay, false, 0.0, 0) on the prop or weapon; together with a ped: "
                         "PlaySynchronizedEntityAnim. No flag, and not on a ped"}


def describe(clip: ycd.Clip) -> dict:
    first, last = clip.pose(0), clip.pose(clip.seconds)
    turning = clip.tracks(ycd.ROTATION)
    if not _of_a_ped(clip):
        return _object(clip)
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


def clips_of(path: Path, limit: int) -> dict:
    """For asset info: the clips without pictures."""
    out = cut([describe(c) for c in sorted(ycd.read(path), key=lambda c: c.name)], limit, "--limit 100")
    return {"clips": out.pop("items"), **out, "next": f"fivemforge anim info {shell_word(str(path))}"}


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
        raise ForgeError(f"{a.action} needs --dict", "the dictionary is what scripts ask for; begin it with your name, for example --dict me@dances_01")
    if not re.fullmatch(r"[a-z0-9_@]{3,60}", a.dict):
        raise ForgeError(f"{a.dict!r} is no good name for a dictionary", "use lower-case letters, digits, _ and @, for example me@dances_01")
    if a.dict in {x["dict"] for x in code.actions()} or a.dict in code._game():
        raise ForgeError(f"the game has a dictionary {a.dict} itself; yours would replace it for every player", "begin the name with your own: me@" + a.dict.rsplit("@", 1)[-1])
    if not a.out:
        raise ForgeError(f"{a.action} needs --out", "the folder of the resource it belongs to, for example --out resources/my_emotes")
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
