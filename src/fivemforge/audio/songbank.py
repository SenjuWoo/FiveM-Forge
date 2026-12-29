"""The bank of one long track, which the game plays while it loads it: a song in stereo, talk as one channel that both sides play.

    noise = write(track, "north_star", folder / "north_star.awc", text_id=90001)
    picture(path, [("north_star", track.seconds, track.lufs[1], curve(track))])

A nameless stream holds the data in blocks, one named stream per channel says what it is, and a marker on the first one leads to title and artist.
"""
from __future__ import annotations

import math
import tempfile
from pathlib import Path

from ..maps.canvas import Canvas
from ..pictures import sign
from ..util import ForgeError, write_text
from . import bank, wave
from .tracks import Track
from .wave import Sound

BLOCK = 524288          # bytes the game loads at once


def sides(channels: int, name: str) -> list[str]:
    """What the channels are called inside the bank."""
    return [f"{name}_left", f"{name}_right"] if channels == 2 else [f"{name}_mono"]


def _xml(track: Track, name: str, text_id: int | None) -> str:
    mark = "" if text_id is None else ('<Chunks><Item><Type>markers</Type><Markers><Item><Name>trackid</Name>'
                                       f'<Value value="{text_id}"/><SampleOffset value="0"/></Item></Markers></Item></Chunks>')
    # The stream with the data has no name. The converter lists it as 0x00000000, after 02_song and before a_song, and the comparison goes by that order.
    out = [("0x00000000", '<Item><Name/><Chunks>'
           f'<Item><Type>streamformat</Type><BlockSize value="{BLOCK}"/></Item><Item><Type>data</Type></Item><Item><Type>seektable</Type></Item></Chunks></Item>\n')]
    for n, (side, s) in enumerate(zip(sides(len(track.channels), name), track.channels)):
        out.append((side.replace("_", " "), f"<Item><Name>{side}</Name><FileName>{side}.wav</FileName><StreamFormat><Codec>ADPCM</Codec>"
                   f'<Samples value="{len(s.data)}"/><SampleRate value="{s.rate}"/><Headroom value="0"/></StreamFormat>{"" if n else mark}</Item>\n'))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<AudioWaveContainer><Version value="1"/><ChunkIndices value="True"/><MultiChannel value="True"/><Streams>'
            + "".join(x for _, x in sorted(out)) + "</Streams></AudioWaveContainer>\n")


def write(track: Track, name: str, out: Path, text_id: int | None = None) -> float:
    """Write the bank, read it back and compare. Gives the signal over the coding noise in dB."""
    names = sides(len(track.channels), name)
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as t:
        td = Path(t)
        for side, s in zip(names, track.channels):
            wave.write(td / out.stem / f"{side}.wav", s)
        write_text(td / f"{out.stem}.awc.xml", _xml(track, name, text_id))
        bank.convert(td / f"{out.stem}.awc.xml", out)
        back = bank.read_awc(out, td / "back")
    worst = 99.0
    for side, s in zip(names, track.channels):
        b = back.get(bank.stream_id(side))
        if not b or b["samples"] != len(s.data) or b["rate"] != s.rate or not b["sound"] or len(b["sound"].data) < len(s.data):
            raise ForgeError(f"{out.name}: {side} did not arrive in the bank as it was written", "report it: a forge bug", code=3)
        worst = min(worst, _noise(s, b["sound"]))
    if text_id is not None and [float(v) for _, v, _ in back[bank.stream_id(names[0])]["markers"]] != [text_id]:
        raise ForgeError(f"{out.name}: the number of its title did not arrive", "report it: a forge bug", code=3)
    if worst < 6:
        raise ForgeError(f"{out.name} does not sound like its source after reading it back ({worst} dB over the noise)", "report it: a forge bug", code=3)
    return worst


def _noise(a: Sound, b: Sound) -> float:
    """Twenty windows over the whole length: every sample of a song would take a minute."""
    wide, count, sig, err = 4096, 20, 0, 0
    for i in range(count):
        at = max(0, (len(a.data) - wide) * i // (count - 1))
        x, y = a.data[at:at + wide], b.data[at:at + wide]
        sig += sum(v * v for v in x)
        err += sum((v - w) ** 2 for v, w in zip(x, y))
    return round(10 * math.log10(sig / err), 1) if err and sig else 99.0


def curve(track: Track, width: int = 860) -> list[tuple[float, float, float]]:
    """(highest, lowest, loudness in dB) of `width` pieces: all a picture needs, so the samples need not stay in memory."""
    data, out = track.channels[0].data, []
    for x in range(width):
        part = data[len(data) * x // width:max(len(data) * x // width + 1, len(data) * (x + 1) // width)]
        few = part[::max(1, len(part) // 400)]
        out.append((max(part) / wave.FULL, min(part) / wave.FULL, 10 * math.log10(sum(v * v for v in few) / len(few) / wave.FULL ** 2 + 1e-9)))
    return out


def picture(path: Path, rows: list[tuple[str, float, float, list]], width: int = 860) -> Path:
    """Rows of (name, seconds, LUFS, curve): the waveform and over it the loudness, to one scale. What is too quiet or stops halfway stands out."""
    high, row, left = 56, 88, 10
    c = Canvas(width + 2 * left, row * len(rows) + 8, (18, 20, 24))
    px, w3, longest = c.pixels, c.width * 3, max(r[1] for r in rows)

    def dot(x: int, y: int, colour) -> None:
        at = y * w3 + (left + x) * 3
        px[at:at + 3] = bytes(colour)
    for n, (name, seconds, lufs, points) in enumerate(rows):
        y0 = n * row + 6
        c.text(left, y0, f"{name}  {int(seconds // 60)}:{int(seconds % 60):02d}  {lufs:g} LUFS", (225, 228, 232))
        y0 += 16
        wide = max(2, round(width * seconds / longest))
        for x in range(wide):
            few = points[len(points) * x // wide:max(len(points) * x // wide + 1, len(points) * (x + 1) // wide)]
            hi, lo, db = max(p[0] for p in few), min(p[1] for p in few), max(p[2] for p in few)
            for y in range(round((1 - hi) * high / 2), min(high - 1, round((1 - lo) * high / 2)) + 1):
                dot(x, y0 + y, (74, 122, 150))
            for y in (0, 1):
                dot(x, y0 + min(high - 1, round(-db / 48 * high) + y), (250, 190, 80))
    c.save(path)
    sign(path)
    return path
