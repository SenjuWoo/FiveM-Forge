"""Draws the highway and composes the music of the loading-screen template. Needs ffmpeg for the music.

    python tests/build_loading_assets.py [art] [music]
"""
import math
import random
import subprocess
import sys
from array import array
from pathlib import Path

WEB = Path(__file__).parents[1] / "src/fivemforge/templates/loading-screen/files/web"

# ---- the picture: a freeway at night, seen from an overpass ------------------------------------------------------------------
FOCUS, HEIGHT, X0, Y0 = 1100, 9, 960, 560  # focal length in pixels, camera height in metres, vanishing point


def ground(x: float, z: float, up: float = 0) -> str:
    return f"{X0 + FOCUS * x / z:.1f},{Y0 + FOCUS * (HEIGHT - up) / z:.1f}"


def strip(x: float, width: float, z0: float, z1: float, colour: str, up: float = 0) -> str:
    return f'<path fill="{colour}" d="M{ground(x, z0, up)} {ground(x + width, z0, up)} {ground(x + width, z1, up)} {ground(x, z1, up)}z"/>'


def tower(rnd: random.Random, x: float, width: float, height: float, colour: str, lit: float) -> str:
    out = [f'<path fill="{colour}" d="M{x:.0f} {Y0 + 2}v{-height:.0f}h{width:.0f}v{height:.0f}z"/>']
    windows = {"#ffc873": [], "#ffe9c4": [], "#a9c7d8": []}
    for row in range(int(height // 9) - 1):
        for col in range(int(width // 7) - 1):
            if rnd.random() < lit:
                shade = rnd.choices(list(windows), (6, 3, 1))[0]
                windows[shade].append(f"M{x + 5 + col * 7:.0f} {Y0 - height + 7 + row * 9:.0f}h3v4h-3z")
    out += [f'<path fill="{shade}" opacity="0.7" d="{"".join(d)}"/>' for shade, d in windows.items() if d]
    return "".join(out)


def art() -> str:
    rnd = random.Random(7)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" preserveAspectRatio="xMidYMid slice">',
           '<defs><linearGradient id="sky" x2="0" y2="1"><stop stop-color="#070b12"/><stop offset=".55" stop-color="#122233"/><stop offset="1" stop-color="#3d4a50"/></linearGradient>',
           '<radialGradient id="glow"><stop stop-color="#ffb45a" stop-opacity=".62"/><stop offset=".45" stop-color="#e0843c" stop-opacity=".2"/><stop offset="1" stop-color="#e0843c" stop-opacity="0"/></radialGradient>',
           '<radialGradient id="lamp"><stop stop-color="#ffe3b0"/><stop offset=".12" stop-color="#ffc36b" stop-opacity=".75"/><stop offset="1" stop-color="#ffa63d" stop-opacity="0"/></radialGradient>',
           '<radialGradient id="pool"><stop stop-color="#ffb45a" stop-opacity=".2"/><stop offset=".5" stop-color="#ffb45a" stop-opacity=".09"/><stop offset="1" stop-color="#ffb45a" stop-opacity="0"/></radialGradient>',
           '<linearGradient id="road" x2="0" y2="1"><stop stop-color="#4a4038"/><stop offset=".12" stop-color="#2b2a2b"/><stop offset="1" stop-color="#17191c"/></linearGradient></defs>',
           '<path fill="url(#sky)" d="M0 0h1920v562H0z"/>']
    out += [f'<circle cx="{rnd.randrange(1920)}" cy="{rnd.randrange(330)}" r="{rnd.choice((0.7, 0.9, 1.3))}" fill="#dfe8ee" opacity="{rnd.uniform(0.2, 0.7):.2f}"/>' for _ in range(90)]
    # the hills behind the city, with a radio mast
    ridge = [(0, 455), (150, 430), (290, 446), (430, 402), (560, 424), (700, 470), (860, 505), (1050, 512), (1230, 480), (1390, 436), (1540, 452), (1690, 410), (1810, 432), (1920, 418)]
    out.append('<path fill="#0d1822" d="M0 562L' + " ".join(f"{x} {y}" for x, y in ridge) + ' 1920 562z"/>')
    out.append('<path stroke="#0d1822" stroke-width="3" d="M430 404v-62M422 404l8-30 8 30"/><circle cx="430" cy="342" r="3" fill="#ff5a4a"/>')
    out.append('<ellipse cx="960" cy="560" rx="900" ry="230" fill="url(#glow)"/>')
    # downtown
    for i in range(34):
        x = 560 + i * 24 + rnd.randrange(-6, 6)
        middle = 1 - abs(x - 960) / 460
        out.append(tower(rnd, x, rnd.randrange(22, 40), 28 + 95 * max(middle, 0) * rnd.uniform(0.5, 1.15) + rnd.randrange(20), "#152431", 0.24))
    for x, width, height in ((742, 38, 118), (806, 46, 168), (868, 36, 140), (1012, 44, 196), (1074, 40, 150), (1132, 50, 112), (930, 34, 104)):
        out.append(tower(rnd, x, width, height, "#0e1a25", 0.34))
    out.append(f'<path fill="#0e1a25" d="M1018 {Y0 - 196}l16-26 16 26zM1033 {Y0 - 222}h2v-26h-2z"/><circle cx="1034" cy="{Y0 - 250}" r="2.5" fill="#ff5a4a"/>')
    # low houses left and right of the road
    out.append('<path fill="#0a1118" d="M0 556h1920v524H0z"/>')
    for side in (-1, 1):
        for i in range(26):
            z = 900 * 0.86 ** i
            x, width, height = side * rnd.uniform(34, 60), rnd.uniform(10, 24), rnd.uniform(3, 9)
            left, base = X0 + FOCUS * x / z, Y0 + FOCUS * HEIGHT / z
            if abs(left - X0) > 1300:
                break
            w, h = FOCUS * width / z, FOCUS * height / z
            out.append(f'<path fill="#0f1b26" d="M{left:.0f} {base:.0f}v{-h:.0f}h{w:.0f}v{h:.0f}z"/>')
            for k in range(int(width // 3)):
                if rnd.random() < 0.45 and w > 14:
                    out.append(f'<path fill="{rnd.choice(("#ffc873", "#ffe9c4", "#9fc4d6"))}" opacity="0.55" d="M{left + w * (k + 0.3) / (width // 3):.0f} {base - h * 0.62:.0f}h{w / (width // 3) * 0.4:.1f}v{h * 0.22:.1f}h{-w / (width // 3) * 0.4:.1f}z"/>')
    # the road
    far, near = 1400, 12
    out.append(f'<path fill="url(#road)" d="M{ground(-16.5, near)} {ground(16.5, near)} {ground(16.5, far)} {ground(-16.5, far)}z"/>')
    for x in (-15.9, 15.7):
        out.append(strip(x, 0.22, near, far, "#b9b6aa"))
    for x in (-1.75, 1.55):
        out.append(strip(x, 0.2, near, far, "#d79a2b"))
    for x in (-12.6, -8.9, -5.2, 5.2, 8.9, 12.6):
        z = 14.0
        while z < 330:
            out.append(strip(x - 0.09, 0.18, z, z + 3.6, "#8f8e88"))
            z += 12
    out.append(strip(-0.35, 0.7, near, far, "#3c4146", 0.9))  # the wall between the directions
    for side in (-1, 1):
        a, b = (side * 16.5, near), (side * 16.5, far)
        out.append(f'<path fill="#23282c" d="M{ground(*a)} {ground(*b)} {ground(*b, up=0.9)} {ground(*a, up=0.9)}z"/>')
    # lamps, the far ones first
    for z in [30 * 1.32 ** i for i in range(11, -1, -1)]:
        for side in (-1, 1):
            size = FOCUS / z
            foot, top, arm = ground(side * 17.4, z), ground(side * 17.4, z, 10.5), ground(side * 14.6, z, 10.8)
            out.append(f'<path fill="none" stroke="#0d1217" stroke-width="{max(size * 0.2, 1):.1f}" d="M{foot} {top} {arm}"/>')
            x, y = arm.split(",")
            out.append(f'<circle cx="{x}" cy="{y}" r="{size * 1.7:.1f}" fill="url(#lamp)"/>')
            pool = ground(side * 12.5, z).split(",")
            out.append(f'<ellipse cx="{pool[0]}" cy="{pool[1]}" rx="{size * 9:.1f}" ry="{size * 9 * HEIGHT / z:.1f}" fill="url(#pool)"/>')
    return "\n".join(out) + "\n</svg>\n"


# ---- the music: 48 seconds that begin where they end ----------------------------------------------------------------------------
RATE, BEAT, BARS = 32000, 0.75, 16  # 80 beats a minute, four to the bar
CHORDS = [(57, 60, 64, 71), (53, 57, 60, 67), (48, 55, 64, 71), (55, 59, 62, 69)]  # Am9, Fmaj9, Cmaj7, G6 as MIDI notes


def music() -> bytes:
    length = int(RATE * BEAT * 4 * BARS)
    left, right = [0.0] * length, [0.0] * length
    rnd = random.Random(3)

    def note(start: float, midi: float, seconds: float, level: float, attack: float, partials, pan: float = 0.0, detune: float = 0.0):
        first, count = int(start * RATE), int(seconds * RATE)
        gain_l, gain_r = math.cos((pan + 1) * math.pi / 4), math.sin((pan + 1) * math.pi / 4)
        for number, strength in partials:
            step = 2 * math.pi * 440 * 2 ** ((midi - 69) / 12) * number * (1 + detune) / RATE
            phase = rnd.random() * 6.28
            for i in range(count):
                t = i / RATE
                fade = min(t / attack, 1.0) * (1 - i / count) ** (1 + number * 0.6)
                value = math.sin(phase + step * i) * strength * fade * level
                at = (first + i) % length  # what rings past the end is heard at the start: no seam
                left[at] += value * gain_l
                right[at] += value * gain_r

    pad, pluck, low = ((1, 1), (2, 0.35), (3, 0.12)), ((1, 1), (2, 0.5), (4, 0.18)), ((1, 1), (2, 0.25))
    order = (0, 2, 1, 3, 2, 1, 3, 2)
    for bar in range(BARS):
        chord, start = CHORDS[bar // 2 % 4], bar * BEAT * 4
        if bar % 2 == 0:
            for i, midi in enumerate(chord):
                note(start, midi, BEAT * 11, 0.07, 1.6, pad, (-0.6, 0.6, -0.3, 0.3)[i], 0.0011)
                note(start, midi, BEAT * 11, 0.07, 1.6, pad, (0.6, -0.6, 0.3, -0.3)[i], -0.0011)
        for beat in (0, 1.5, 2.5):
            note(start + beat * BEAT, chord[0] - 12 - (12 if chord[0] > 54 else 0), BEAT * 1.6, 0.16, 0.012, low)
        if bar >= 4:
            for i in range(8):
                level = 0.055 if bar < 8 else 0.075
                for echo in range(3):
                    note(start + (i * 0.5 + echo * 0.75) * BEAT, chord[order[(i + bar) % 8]] + 12, 0.9, level * 0.45 ** echo, 0.006, pluck, 0.5 if (i + echo) % 2 else -0.5)
    top = max(max(map(abs, left)), max(map(abs, right)))
    samples = array("h", (int(v / top * 24000) for pair in zip(left, right) for v in pair))
    return samples.tobytes()


def main() -> None:
    wanted = sys.argv[1:] or ["art", "music"]
    if "art" in wanted:
        (WEB / "highway.svg").write_text(art(), encoding="utf-8", newline="\n")
    if "music" in wanted:
        (WEB / "music").mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "2", "-i", "-", "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact",
                        "-c:a", "libvorbis", "-q:a", "2", str(WEB / "music" / "night-drive.ogg")], input=music(), check=True)
    for f in ("highway.svg", "music/night-drive.ogg"):
        print(f, (WEB / f).stat().st_size)


if __name__ == "__main__":
    main()
