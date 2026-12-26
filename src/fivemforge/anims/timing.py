"""When something in an animation makes a sound: steps, hands that meet or touch, sudden stops, a body that lands. And a preview of both together."""
from __future__ import annotations

import math
import re
import subprocess
import tempfile
from pathlib import Path

from ..audio import effects, look, synth, wave
from ..clothing.skeleton import chain, index, inverse, rotate
from ..util import ForgeError, tail, which
from . import compose, picture, pose
from .ycd import FPS, Clip

NEAR = 0.075  # metres from the skin at which a hand touches
FITS = {
    "step": ["step-hard", "step-wood", "step-gravel"], "hands meet": ["clap", "cloth"], "mouth": ["sip", "bite", "inhale-smoke", "cough"], "ear": ["phone-vibrate", "radio-click"],
    "face": ["slap", "cloth"], "body": ["cloth", "zipper", "keys"], "stop": ["door-knock", "hammer", "punch"], "knee": ["cloth", "bag-drop"], "body lands": ["body-fall"], "hand on the ground": ["slap", "cloth"],
}
FACE = ("nose", "chin", "eyes", "forehead", "cheek", "temple", "top_of_head", "behind_head")
TOUCHED = ("mouth", "ear", *FACE, "neck", "chest", "heart", "belly", "hip", "pocket", "back", "butt", "thigh", "knee")


def _seen(tracks: dict) -> list[dict]:
    """Per frame: hands, feet, knees, hips and head, and the places on the body a hand can touch."""
    names = index()
    n = max(len(v) for v in tracks.values())
    out = []
    for f in range(n):
        world = pose.world({k: v[f] if len(v) > 1 else v[0] for k, v in tracks.items()})

        def fixed(bone: str, rest: tuple) -> tuple:
            i = names[bone]
            at, spin = world[i]
            return compose._add(at, rotate(chain(spin, inverse(pose.BIND[i][1])), pose._minus(rest, pose.BIND[i][0])))
        row: dict = {}
        for side, (letter, sign) in compose.SIDES.items():
            along, flat = compose._palm(sign)
            hand = compose._rest(f"SKEL_{letter}_Hand")
            row[f"{side} palm"] = fixed(f"SKEL_{letter}_Hand", compose._add(hand, compose._add(compose._by(along, 0.085), compose._by(flat, 0.02))))
            row[f"{side} fingers"] = fixed(f"SKEL_{letter}_Hand", compose._add(hand, compose._by(along, 0.16)))
            row[f"{side} foot"] = world[names[f"SKEL_{letter}_Toe0"]][0]
            row[f"{side} knee"] = world[names[f"SKEL_{letter}_Calf"]][0]
        row["hips"], row["head"] = world[names["SKEL_Pelvis"]][0], world[names["SKEL_Head"]][0]
        for place in TOUCHED:
            bone, p, _ = compose.PLACES[place]
            row[f"at {place}"] = [fixed(bone, p)]
            if p[0]:
                other = bone.replace("_L_", "_?_").replace("_R_", "_L_").replace("_?_", "_R_")
                row[f"at {place}"].append(fixed(other, (-p[0], p[1], p[2])))
        out.append(row)
    return out


def moments(tracks: dict) -> list[dict]:
    """[{at, phase, what, strength 0..1, sounds}] in the order of time."""
    rows = _seen(tracks)
    n = len(rows)
    long = (n - 1) / FPS
    found: list[tuple[int, str, str, float]] = []  # frame, kind, text, how strong

    def speed(key: str, i: int) -> float:
        return math.dist(rows[i][key], rows[i - 1][key]) * FPS if 0 < i < n else 0.0

    for side in compose.SIDES:
        foot = f"{side} foot"
        high = [r[foot][2] - pose.GROUND for r in rows]
        low = min(high)
        up = 0.0
        for i in range(1, n):
            up = max(up, high[i] - low)
            if high[i] - low < 0.025 and up > 0.045 and low < 0.12 and max(high[i:i + 5]) - low < 0.03:  # it stays down: a foot that swings past is low for a moment too
                found.append((i, "step", f"the {side} foot comes down", min(1.0, up / 0.25)))
                up = 0.0
        palm = f"{side} palm"
        fast = [speed(palm, i) for i in range(n)]
        for i in range(3, n - 2):
            before = max(fast[i - 3:i + 1])
            if before > 1.5 and before == fast[i] and min(fast[i + 1:i + 4]) < before * 0.3:
                found.append((i, "stop", f"the {side} hand stops hard", min(1.0, before / 5)))
        for low_at, key, kind, text in ((0.06, palm, "hand on the ground", f"the {side} hand meets the ground"), (0.12, f"{side} knee", "knee", f"the {side} knee meets the ground")):
            z = [r[key][2] - pose.GROUND for r in rows]
            for i in range(1, n):
                if z[i] < low_at <= z[i - 1] and max(z[max(0, i - 12):i]) > low_at + 0.08:
                    found.append((i, kind, text, min(1.0, (z[max(0, i - 4)] - z[i]) * 3)))
        # Touching: the frame in which hand and place are together for the first time.
        best: dict[int, tuple[float, str]] = {}
        for place in TOUCHED:
            gap = [min(math.dist(r[palm], p) for p in r[f"at {place}"]) if place not in ("mouth", "nose", "ear", "temple", "forehead", "eyes") else
                   min(min(math.dist(r[palm], p), math.dist(r[f"{side} fingers"], p)) for p in r[f"at {place}"]) for r in rows]
            for i in range(1, n):
                if gap[i] < NEAR <= gap[i - 1] and max(gap[max(0, i - 15):i]) > NEAR + 0.08:
                    end = min(range(i, min(n, i + 8)), key=lambda k: gap[k])
                    if end not in best or gap[end] < best[end][0]:
                        best[end] = (gap[end], place)
        last = -99
        for i, (gap_, place) in sorted(best.items()):
            if i - last > 5:
                kind = place if place in ("mouth", "ear") else "face" if place in FACE else "body"
                found.append((i, kind, f"the {side} hand reaches the {place.replace('_', ' ')}", 0.6))
                last = i
    together = [math.dist(r["left palm"], r["right palm"]) for r in rows]
    for i in range(1, n):
        if together[i] < 0.11 <= together[i - 1]:
            end = min(range(i, min(n, i + 6)), key=lambda k: together[k])
            closing = max(together[max(0, i - 4):i]) - together[end]
            found.append((end, "hands meet", "the hands meet", min(1.0, closing * 3)))
    height = [r["hips"][2] - pose.GROUND for r in rows]
    for i in range(1, n):
        if height[i] < 0.24 <= height[i - 1] and max(height[:i]) > 0.5:
            found.append((i, "body lands", "the body reaches the ground", 1.0))
    # One event has one sound: what is told by a touch is not told again by the stop of the same hand.
    order = {"hands meet": 0, "body lands": 0, "mouth": 1, "ear": 1, "face": 1, "hand on the ground": 1, "step": 1, "knee": 2, "body": 2, "stop": 3}
    kept: list = []
    for row in sorted(found, key=lambda r: (order[r[1]], r[0])):
        if all(abs(row[0] - k[0]) > 4 or {row[1], k[1]} == {"step"} and row[2] != k[2] for k in kept):
            kept.append(row)
    return [{"at": round(i / FPS, 2), "phase": round(i / max(n - 1, 1), 3), "what": text, "strength": round(max(strength, 0.1), 2), "sounds": FITS[kind]}
            for i, kind, text, strength in sorted(kept)] if long else []


def line(cues: list[dict], seconds: float) -> str:
    """Cues as an entry of an emote: the moment is a share of the clip, so it stays right when the clip repeats or runs slower."""
    rows = []
    for c in cues:
        phase = c.get("phase", c["at"] / seconds if seconds else 0)
        name = c.get("sound") or c["sounds"][0]
        rows.append(f"{{ at = {min(phase, 0.999):.3f}, name = '{re.sub(r'[^a-z0-9_]+', '_', name.lower())}' }}")
    return "sounds = { " + ", ".join(rows) + " }" if rows else ""


# ---- preview ----------------------------------------------------------------------------------------------------------------

def sound(name: str, folder: Path | None) -> wave.Sound:
    """A file of the folder (door_knock.wav, door_knock_1.wav, door_knock_loop.wav), a file by its path, or a ready sound."""
    stem = re.sub(r"[^a-z0-9_]+", "_", name.lower())
    if folder:
        hit = next((p for t in (stem, f"{stem}_1", f"{stem}_loop") for p in (folder / f"{t}.wav", folder / f"{t}.ogg", folder / f"{t}.mp3") if p.is_file()), None)
        if hit:
            return wave.read(hit)[0]
    if Path(name).is_file():
        return wave.read(Path(name))[0]
    ready = synth.library()
    known = ready.get(name) or ready.get(name.replace("_", "-"))
    if not known:
        raise ForgeError(f"no sound {name!r}", "a ready sound, a file, or a name in the folder given with --sounds", next=f"fivemforge audio presets {name}")
    return synth.render(known, where=name)


def mixed(cues: list[dict], seconds: float, times: int, folder: Path | None) -> wave.Sound:
    """The sounds of a clip that plays so many times."""
    parts, seen = [(([0.0] * int(seconds * times * wave.RATE)), 0.0, 0.0)], {}
    for c in cues:
        name = c.get("sound") or c["sounds"][0]
        s = seen.setdefault(name, None) or sound(name, folder)
        seen[name] = s
        x = effects.opened(s).x
        x = x if s.rate == wave.RATE else effects.resampled(x, s.rate / wave.RATE)
        parts += [(x, c["at"] + seconds * k, float(c.get("level", 0))) for k in range(times)]
    x = effects.mixed(parts, wave.RATE)[:int((seconds * times) * wave.RATE)]
    top = max((abs(v) for v in x), default=0)
    return effects.closed(effects.Clip(wave.RATE, [v * 0.9 / top for v in x] if top > 0.9 else x))


def sheet(clip: Clip, cues: list[dict], heard: wave.Sound, path: Path, partner: tuple | None = None) -> dict:
    """The poses at the moments of the sounds, and the sound with the same moments marked."""
    seconds = clip.seconds
    at = sorted({round(min(c["at"], seconds), 3) for c in cues})[:6]
    at = sorted({0.0, *at, *([seconds / 2, seconds] if len(at) < 6 else [])})
    strip = picture.strip(clip, path, partner=partner, times=at)
    under = look.picture(path.with_name(path.stem + "-sound.png"), [(f"{clip.name}, sounds at " + " ".join(f"{c['at']:g}" for c in cues[:10]), heard)], marks=[[c["at"] for c in cues]])
    return {"poses": strip["picture"], "at_seconds": strip["seconds"], "sound": str(under)}


def film(clip: Clip, heard: wave.Sound, path: Path, times: int, partner: tuple | None = None, fps: int = 15) -> Path:
    """An .mp4 of the figure from the front and from its side, with the sound."""
    exe = which("ffmpeg")
    if not exe:
        raise ForgeError("an .mp4 needs ffmpeg", "without --out the preview is a picture", next="fivemforge setup ffmpeg")
    n = max(2, round(clip.seconds * fps))
    images = picture.frames(clip, [clip.seconds * i / n for i in range(n)], partner)
    w, h = images[0].width, images[0].height
    raw = b"".join(bytes(i.data) for i in images) * times
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="forge-") as tmp:
        wav = Path(tmp) / "sound.wav"
        wave.write(wav, heard)
        r = subprocess.run([exe, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-i", str(wav), "-vf", "scale=iw*2:ih*2:flags=lanczos",
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-shortest", str(path)], input=raw, capture_output=True, timeout=300)
    if r.returncode or not path.is_file():
        raise ForgeError("ffmpeg could not write the film: " + " ".join(tail(r.stderr.decode("utf-8", "replace"), 3)), "another name that ends in .mp4")
    return path


def spoken(text: str, seconds: float) -> dict:
    """clap@0.27 or door-knock@0.6:-4 (4 dB quieter)."""
    m = re.fullmatch(r"(.+?)@(\d+(?:\.\d+)?)(?::(-?\d+(?:\.\d+)?))?", text)
    if not m or float(m[2]) > seconds + 0.05:
        raise ForgeError(f"--sound {text}", f"write it as name@second, for example clap@0.27; the clip lasts {seconds:.2f} s")
    return {"at": float(m[2]), "sound": m[1], **({"level": float(m[3])} if m[3] else {})}

