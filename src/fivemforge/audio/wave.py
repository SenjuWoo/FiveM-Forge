"""Samples: read any sound file as mono 16-bit, measure it, normalise it, draw it. ffmpeg is only needed for formats other than WAV and to resample."""
from __future__ import annotations

import array
import math
import struct
import sys
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path

from ..registry import component
from ..util import ForgeError, download, extract, run_proc, tail, tools_dir, which, write_bytes

FORMATS = (".wav", ".ogg", ".mp3", ".flac", ".m4a", ".aac", ".opus", ".aif", ".aiff", ".wma")
RATE = 32000        # what the game's own effects use
FULL = 32768.0
FFMPEG = ("https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
          "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd", "9.1")


def _probe() -> dict:
    p = which("ffmpeg")
    return {"ready": True, "path": p} if p else {"ready": False, "fix": "fivemforge setup ffmpeg"}


def _install(**_) -> dict:
    if sys.platform != "win32":
        raise ForgeError("ffmpeg comes from your system's package manager here", "install the package ffmpeg")
    folder = tools_dir() / "ffmpeg"
    archive = tools_dir() / "ffmpeg.zip"
    download(FFMPEG[0], archive, FFMPEG[1])
    extract(archive, folder, strip=2)  # <build>/bin/ffmpeg.exe -> ffmpeg.exe
    archive.unlink()
    return {"ready": True, "version": FFMPEG[2], "path": str(folder / "ffmpeg.exe")}


component("ffmpeg", "audio: mp3, ogg and other formats, resampling (WAV works without it)", _probe, size="119 MB")(_install)


@dataclass
class Sound:
    rate: int
    data: array.array  # "h", mono

    @property
    def seconds(self) -> float:
        return len(self.data) / self.rate


def _wav(raw: bytes, name: str) -> tuple[int, int, array.array]:
    """(rate, channels, floats -1..1 interleaved) of PCM 8/16/24/32 and float 32/64 WAV files."""
    if raw[:4] not in (b"RIFF", b"RF64") or raw[8:12] != b"WAVE":
        raise ForgeError(f"{name} is not a WAV file inside", "rename it to its real type, or export it again as WAV")
    at, fmt, data = 12, None, None
    while at + 8 <= len(raw):
        tag, size = raw[at:at + 4], struct.unpack("<I", raw[at + 4:at + 8])[0]
        if tag == b"fmt ":
            fmt = raw[at + 8:at + 8 + size]
        elif tag == b"data":
            data = raw[at + 8:at + 8 + size]
        at += 8 + size + (size & 1)
    if not fmt or data is None:
        raise ForgeError(f"{name} has no sound data", "export it again as WAV")
    code, channels, rate, _, _, bits = struct.unpack("<HHIIHH", fmt[:16])
    if code == 0xFFFE and len(fmt) >= 26:
        code = struct.unpack("<H", fmt[24:26])[0]
    out = array.array("f")
    if code == 1 and bits == 16:
        a = array.array("h", data[:len(data) // 2 * 2])
        out.extend(x / FULL for x in a)
    elif code == 1 and bits == 24:
        out.extend(int.from_bytes(data[i:i + 3], "little", signed=True) / 8388608 for i in range(0, len(data) // 3 * 3, 3))
    elif code == 1 and bits == 32:
        out.extend(x / 2147483648 for x in array.array("i", data[:len(data) // 4 * 4]))
    elif code == 1 and bits == 8:
        out.extend((x - 128) / 128 for x in data)
    elif code == 3 and bits in (32, 64):
        out.extend(array.array("f" if bits == 32 else "d", data[:len(data) // (bits // 8) * (bits // 8)]))
    else:
        raise ForgeError(f"{name}: WAV coding {code} with {bits} bits is not plain PCM", "export it as 16-bit PCM, or install ffmpeg", next="fivemforge setup ffmpeg")
    return rate, max(1, channels), out


def read(path: Path, rate: int = RATE) -> tuple[Sound, dict]:
    """The file as mono 16-bit at `rate`, and what was done to it. Without ffmpeg a WAV keeps its own rate."""
    path = Path(path)
    if not path.is_file():
        raise ForgeError(f"no sound file {path}", "check the path")
    if path.suffix.lower() not in FORMATS:
        raise ForgeError(f"{path.name} is not a sound file the forge knows", f"use {', '.join(FORMATS)}")
    exe = which("ffmpeg")
    plain = path.suffix.lower() == ".wav"
    said: dict = {}
    if plain:
        raw = path.read_bytes()
        own, channels, f = _wav(raw, path.name)
        said = {"rate": own, "channels": channels, **({"loops": True} if _whole_loop(raw, len(f) // channels) else {})}
        if channels == 1 and own == rate or not exe:
            if own > 48000:
                raise ForgeError(f"{path.name} has {own} Hz", "48000 is the most a game sound holds; export it with 32000 or install ffmpeg", next="fivemforge setup ffmpeg")
            if channels > 1:
                n = len(f) // channels
                f = array.array("f", (sum(f[i * channels:(i + 1) * channels]) / channels for i in range(n)))
            s = Sound(own, array.array("h", (max(-32768, min(32767, round(x * FULL))) for x in f)))
            if not s.data:
                raise ForgeError(f"{path.name} is empty", "export it again")
            return s, said
    elif not exe:
        raise ForgeError(f"{path.name} needs ffmpeg", "WAV files work without it", next="fivemforge setup ffmpeg")
    r = _ffmpeg(exe, path, rate)
    a = array.array("h", r[:len(r) // 2 * 2])
    if not a:
        raise ForgeError(f"{path.name} holds no sound", "check it in a player")
    return Sound(rate, a), said


def plain(path: Path) -> Sound:
    """A 16-bit WAV with one channel as it is, fast: a song has ten million samples."""
    raw = Path(path).read_bytes()
    at, rate, data = 12, RATE, b""
    while at + 8 <= len(raw):
        tag, size = raw[at:at + 4], struct.unpack("<I", raw[at + 4:at + 8])[0]
        if tag == b"fmt ":
            rate = struct.unpack("<I", raw[at + 12:at + 16])[0]
        elif tag == b"data":
            data = raw[at + 8:at + 8 + size]
        at += 8 + size + (size & 1)
    return Sound(rate, array.array("h", data[:len(data) // 2 * 2]))


def _ffmpeg(exe: str, path: Path, rate: int) -> bytes:
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
        out = Path(td) / "o.raw"
        r = run_proc([exe, "-v", "error", "-nostdin", "-y", "-i", path, "-map", "0:a:0", "-ac", "1", "-ar", rate, "-f", "s16le", out], timeout=300)
        if r["code"] or not out.is_file():
            raise ForgeError(f"{path.name} could not be read: {' '.join(tail(r['stderr'], 2))}", "check it in a player")
        return out.read_bytes()


_NOTE = b"INFOISFT" + struct.pack("<I", 12) + b"FiveM-Forge\0"


def write(path: Path, s: Sound, loop: bool = False) -> None:
    """A WAV file that says who made it, and, for a loop, that its end runs into its start. The notes stand behind the samples: simple
    readers, the one that packs the sounds for the game among them, take the samples from byte 44 on."""
    raw = s.data.tobytes()
    chunks = [(b"fmt ", struct.pack("<HHIIHH", 1, 1, s.rate, s.rate * 2, 2, 16)), (b"data", raw)]
    if loop:
        chunks.append((b"smpl", struct.pack("<9I", 0, 0, 1000000000 // s.rate, 60, 0, 0, 0, 1, 0) + struct.pack("<6I", 0, 0, 0, len(s.data) - 1, 0, 0)))
    body = b"WAVE" + b"".join(tag + struct.pack("<I", len(b)) + b for tag, b in [*chunks, (b"LIST", _NOTE)])
    write_bytes(path, b"RIFF" + struct.pack("<I", len(body)) + body)


def ours(path: Path) -> bool:
    """Whether the forge wrote this file, so that it may write it again."""
    try:
        with open(path, "rb") as f:
            f.seek(max(0, path.stat().st_size - 200))
            return _NOTE in f.read()
    except OSError:
        return False


def _whole_loop(raw: bytes, frames: int) -> bool:
    """A sampler loop over the whole file: made to run into itself."""
    at = 12
    while at + 8 <= len(raw):
        tag, size = raw[at:at + 4], struct.unpack("<I", raw[at + 4:at + 8])[0]
        if tag == b"smpl" and size >= 60 and at + 60 <= len(raw):
            count, start, end = (struct.unpack("<I", raw[at + 8 + k:at + 12 + k])[0] for k in (28, 44, 48))
            return count > 0 and start == 0 and end >= frames - 2
        at += 8 + size + (size & 1)
    return False


# ---- measuring --------------------------------------------------------------------------------------------------------------

def _db(x: float) -> float:
    return round(20 * math.log10(x), 1) if x > 0 else -120.0


def _weight(s: Sound) -> list[float]:
    """The two K-weighting filters of ITU-R BS.1770, computed for this sample rate."""
    x = [v / FULL for v in s.data]
    f0, g, q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    k = math.tan(math.pi * f0 / s.rate)
    vh, vb = 10 ** (g / 20), 10 ** (g / 20 * 0.4996667741545416)
    a0 = 1 + k / q + k * k
    first = ((vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0)
    f0, q = 38.13547087602444, 0.5003270373238773
    k = math.tan(math.pi * f0 / s.rate)
    a0 = 1 + k / q + k * k
    second = (1.0, -2.0, 1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0)
    for b0, b1, b2, a1, a2 in (first, second):
        z1 = z2 = 0.0
        out = []
        for v in x:
            y = b0 * v + z1
            z1 = b1 * v - a1 * y + z2
            z2 = b2 * v - a2 * y
            out.append(y)
        x = out
    return x


def loudness(s: Sound) -> float:
    """Integrated loudness in LUFS with both gates. A sound shorter than one 400 ms block is measured as a whole."""
    x = _weight(s)
    size, step = int(s.rate * 0.4), int(s.rate * 0.1)
    total, acc = [0.0], 0.0
    for v in x:
        acc += v * v
        total.append(acc)
    spans = [(i, i + size) for i in range(0, len(x) - size + 1, step)] or [(0, len(x))]
    power = [(total[b] - total[a]) / (b - a) for a, b in spans]

    def lufs(p):
        return -0.691 + 10 * math.log10(p) if p > 0 else -120.0
    loud = [p for p in power if lufs(p) > -70]
    if not loud:
        return -120.0
    gate = lufs(sum(loud) / len(loud)) - 10
    loud = [p for p in loud if lufs(p) > gate]
    return round(lufs(sum(loud) / len(loud)), 1)


def stats(s: Sound) -> dict:
    d = s.data
    peak = max(max(d), -min(d)) / FULL
    rms = math.sqrt(sum(v * v for v in d) / len(d)) / FULL
    floor = max(33, peak * FULL * 0.003)   # -50 dB below the peak counts as silence
    first = next((i for i, v in enumerate(d) if abs(v) > floor), len(d))
    last = next((i for i in range(len(d) - 1, -1, -1) if abs(d[i]) > floor), 0)
    clipped = sum(1 for v in d if v >= 32767 or v <= -32768)
    return {"seconds": round(s.seconds, 3), "rate": s.rate, "peak_db": _db(peak), "rms_db": _db(rms), "lufs": loudness(s), "clipped": clipped,
            "silence_start_ms": round(first / s.rate * 1000), "silence_end_ms": round((len(d) - 1 - last) / s.rate * 1000)}


def seam(s: Sound) -> float:
    """How hard the jump from the last to the first sample is, against the steps inside the sound (1 = like any other step)."""
    d = s.data
    if len(d) < 1000:
        return 0.0
    steps = sorted(abs(d[i + 1] - d[i]) for i in range(0, len(d) - 1, max(1, len(d) // 20000)))
    return round(abs(d[0] - d[-1]) / max(8, steps[int(len(steps) * 0.99)]), 2)


# ---- changing ---------------------------------------------------------------------------------------------------------------

def gain(s: Sound, db: float) -> Sound:
    k = 10 ** (db / 20)
    return Sound(s.rate, array.array("h", (max(-32768, min(32767, round(v * k))) for v in s.data)))


def trimmed(s: Sound, now: dict) -> Sound:
    """Without the silence around it; 5 ms stay in front, 30 ms behind."""
    a = max(0, int((now["silence_start_ms"] - 5) * s.rate / 1000))
    b = min(len(s.data), len(s.data) - int((now["silence_end_ms"] - 30) * s.rate / 1000)) if now["silence_end_ms"] > 30 else len(s.data)
    return Sound(s.rate, s.data[a:b]) if b - a > s.rate // 100 else s


def looped(s: Sound, fade: float = 0.05) -> Sound:
    """A seamless loop: the end is blended over the start, at even level whether the two are alike (a tone) or not (noise)."""
    n = min(int(s.rate * fade), len(s.data) // 4)
    if n < 8:
        return s
    d = s.data
    head, tail_ = d[:n], d[len(d) - n:]
    power = math.sqrt(sum(v * v for v in head) * sum(v * v for v in tail_))
    alike = max(-0.5, sum(a * b for a, b in zip(head, tail_)) / power) if power else 0.0
    body = array.array("h", d[:len(d) - n])
    for i in range(n):
        t = (i + 0.5) / n * math.pi / 2
        x, y = math.sin(t), math.cos(t)
        body[i] = max(-32768, min(32767, round((head[i] * x + tail_[i] * y) / math.sqrt(1 + 2 * x * y * alike))))
    return Sound(s.rate, body)


def normalise(s: Sound, lufs: float, now: dict, ceiling: float = -2.0) -> tuple[Sound, float]:
    """To the loudness asked for, but never over the peak ceiling (the game's own samples peak at -2 dB). (sound, gain in dB)."""
    if now["lufs"] <= -70:
        raise ForgeError("the file is silent", "check the recording")
    db = min(lufs - now["lufs"], ceiling - now["peak_db"])
    return (gain(s, db), round(db, 1)) if abs(db) >= 0.1 else (s, 0.0)


# ---- a picture of the waveform -----------------------------------------------------------------------------------------------

def picture(path: Path, sounds: list[tuple[str, Sound]], width: int = 900, row: int = 90) -> Path:
    """One row per sound: peak in light, RMS in full colour, red where it clips. Rows are in the order given."""
    h = row * len(sounds)
    px = bytearray(b"\x1c\x1f\x24" * (width * h))

    def dot(x, y, c):
        i = (y * width + x) * 3
        px[i:i + 3] = bytes(c)
    for n, (_, s) in enumerate(sounds):
        mid, half, per = n * row + row // 2, row // 2 - 4, len(s.data) / width
        for x in range(width):
            part = s.data[int(x * per):max(int(x * per) + 1, int((x + 1) * per))]
            if not part:
                continue
            hi, lo = max(part) / FULL, min(part) / FULL
            rms = math.sqrt(sum(v * v for v in part) / len(part)) / FULL
            hot = max(part) >= 32767 or min(part) <= -32768
            for y in range(round(lo * half), round(hi * half) + 1):
                dot(x, mid - y, (230, 70, 60) if hot else (80, 200, 255) if abs(y) <= rms * half else (50, 105, 135))
            dot(x, n * row, (60, 64, 72))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    raw = b"".join(b"\0" + bytes(px[y * width * 3:(y + 1) * width * 3]) for y in range(h))
    write_bytes(path, b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    return path
