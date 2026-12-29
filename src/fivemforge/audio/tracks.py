"""Music and talk in full length: any sound file as 48 kHz stereo at one loudness. Works through ffmpeg, a song has twenty million samples.

    t = read(path)            Track: channels [left, right], seconds, loudness before and after
    tags(path)                (title, artist) from the file, else from its name

Loudness is measured over the whole file and changed by one step for all of it, so quiet passages stay quiet. Only the few peaks that would
clip are held down by a limiter. The level is that of the game's own radio, measured on build 3889: songs at -8.9 to -9.5 LUFS, jingles,
adverts and news at -9 to -11.
"""
from __future__ import annotations

import array
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..util import ForgeError, run_proc, tail, which
from .wave import FORMATS, Sound

RATE = 48000            # every radio track of the game
LOUDNESS = -10.0
CEILING = -1.5          # dB true peak; the 4-bit coding of the game adds a little on top
HOLD = 6.0              # dB a limiter may take off the peaks before a song would sound squeezed
SILENT = 33             # -60 dB: below this the beginning and the end of a file count as empty
LONGEST = 3600.0        # seconds of one track


@dataclass
class Track:
    channels: list                  # Sound objects, left and right or one
    lufs: list                      # before, after
    peak_db: float                  # after
    was: str                        # what the file was
    cut: list = field(default_factory=list)       # seconds of silence taken from both ends
    warnings: list = field(default_factory=list)

    @property
    def seconds(self) -> float:
        return self.channels[0].seconds


def need(name: str) -> str:
    exe = which("ffmpeg")
    if not exe:
        raise ForgeError(f"{name} needs ffmpeg", "it reads mp3, ogg and all the others, and brings them to 48 kHz stereo", next="fivemforge setup ffmpeg")
    return exe


def _measured(text: str) -> tuple[float, float]:
    """(loudness in LUFS, true peak in dB) out of the summary of ffmpeg's ebur128 filter."""
    end = text[text.rfind("Summary:"):]
    loud, peak = re.search(r"I:\s+(-?[\d.]+|-inf|nan) LUFS", end), re.search(r"Peak:\s+(-?[\d.]+|-inf|nan) dBFS", end)
    if not loud or not peak:
        raise ForgeError("ffmpeg gave no loudness", "it is broken or very old", next="fivemforge setup ffmpeg --force")
    return tuple(float(m[1]) if m[1][-1].isdigit() else -120.0 for m in (loud, peak))


def _run(path: Path, *args) -> str:
    """The messages of ffmpeg. A playlist cannot make it open an address of the internet."""
    r = run_proc([need(path.name), "-hide_banner", "-nostats", "-nostdin", "-y", "-protocol_whitelist", "file,pipe,crypto,data", "-i", path, "-map", "0:a:0", *args], timeout=1800)
    if r["code"]:
        raise ForgeError(f"{path.name} could not be read: {' '.join(tail(r['stderr'], 2))}", "check it in a player; a file from a streaming service is locked and stays so")
    return r["stderr"]


def _source(text: str) -> str:
    m = re.search(r"Stream #\S+.*?Audio: ([^,\s]+).*?, (\d+) Hz, ([^,]+)", text)
    return f"{m[1]}, {m[2]} Hz, {m[3]}" if m else "?"


def _ends(data: array.array, count: int) -> tuple[int, int]:
    """First and last frame that is heard."""
    step = 480 * count
    parts = range(0, len(data), step)

    def heard(i: int) -> bool:
        part = data[i:i + step]
        return max(part) > SILENT or min(part) < -SILENT
    first = next((i for i in parts if heard(i)), None)
    if first is None:
        return 0, 0
    last = next(i for i in reversed(parts) if heard(i))
    return first // count, min(len(data), last + step) // count


def read(path: Path, lufs: float = LOUDNESS, channels: int = 2) -> Track:
    path = Path(path)
    if not path.is_file():
        raise ForgeError(f"no sound file {path}", "check the path")
    if path.suffix.lower() not in FORMATS:
        raise ForgeError(f"{path.name} is not a sound file the forge knows", f"use {', '.join(FORMATS)}")
    # As floats from the start in both passes: ffmpeg mixes two channels into one with another factor for whole numbers, 3 dB louder.
    layout = f"aformat=sample_fmts=fltp:channel_layouts={'stereo' if channels == 2 else 'mono'}"
    # One channel that both sides play is as loud as stereo; the meter has to be told.
    meter = "ebur128=peak=true" + ("" if channels == 2 else ":dualmono=true")
    said = _run(path, "-af", f"{layout},{meter}", "-f", "null", "-")
    loud, peak = _measured(said)
    if loud < -65:
        raise ForgeError(f"{path.name} is silent", "check the recording")
    want = lufs - loud
    hold = max(0.0, peak + want - CEILING)
    gain = want - max(0.0, hold - HOLD)
    limit = f",alimiter=limit={10 ** ((CEILING - 0.3) / 20):.4f}:attack=5:release=60:level=disabled" if hold else ""
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
        out = Path(td) / "o.raw"
        after, top = _measured(_run(path, "-af", f"{layout},aresample={RATE},volume={gain:.2f}dB{limit},{meter}", "-ar", str(RATE), "-ac", str(channels), "-f", "s16le", out))
        data = array.array("h")
        data.frombytes(out.read_bytes())
    a, b = _ends(data, channels)
    if b - a < RATE // 10:
        raise ForgeError(f"{path.name} is shorter than a tenth of a second", "check the file")
    cut = [round(a / RATE, 2), round((len(data) // channels - b) / RATE, 2)]
    data = data[a * channels:b * channels]
    track = Track([Sound(RATE, data[c::channels]) for c in range(channels)], [round(loud, 1), round(after, 1)], round(top, 1), _source(said), cut if max(cut) >= 0.05 else [])
    if track.seconds > LONGEST:
        raise ForgeError(f"{path.name} lasts {track.seconds / 60:.0f} minutes", f"one track can have {LONGEST / 60:.0f}: cut it, or stream it from a page", next="fivemforge new radio <name>")
    if after < lufs - 1.5:
        track.warnings.append(f"stays {lufs - after:.0f} dB quieter than the others: single loud peaks leave no room")
    if peak > 0.5 and loud > -8:
        track.warnings.append(f"the source is distorted already: {loud:.0f} LUFS with peaks above 0 dB")
    return track


def silence(seconds: float = 20.0) -> Track:
    return Track([Sound(RATE, array.array("h", bytes(2 * int(seconds * RATE))))], [-120.0, -120.0], -120.0, "nothing")


def tags(path: Path) -> tuple[str, str]:
    """(title, artist). A name such as `03 Artist - Title.mp3` says both when the file has no tags."""
    exe, found = which("ffmpeg"), {}
    if exe:
        r = run_proc([exe, "-v", "error", "-nostdin", "-i", path, "-f", "ffmetadata", "-"], timeout=60)
        for line in r["stdout"].splitlines():
            key, eq, value = line.partition("=")
            if eq and key.lower() in ("title", "artist") and value.strip():
                found.setdefault(key.lower(), re.sub(r"\\(.)", r"\1", value).strip())
    stem = re.sub(r"^(?:\d{2,3}[ ._-]+|\d(?:[._-]+ *| - ))(?=\S)", "", Path(path).stem.replace("_", " ")).strip() or Path(path).stem
    artist, dash, title = stem.partition(" - ")
    return found.get("title") or (title if dash else stem).strip(), found.get("artist") or (artist.strip() if dash else "")
