"""Read-only triage for short sounds. Never mistake the start of a long track for a whole loop."""
from __future__ import annotations

import array
import hashlib
import re
import stat
import struct
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from statistics import median
from xml.etree.ElementTree import ParseError

from ..resources import SKIP_DIRS
from ..util import NO_WINDOW, ForgeError, dumps, shell_word, short
from . import bank, wave

MAX_BYTES = 8 * 1024 * 1024
MAX_SECONDS = 30
MAX_SAMPLES = 1_500_000
SKIP = SKIP_DIRS | {"__pycache__", ".venv", ".cache", ".svn", ".hg", "coverage"}
ORDER = ("unreadable", "silent", "clipped", "loop_seam", "level_outlier", "hot_peak", "duplicate", "converter", "too_large", "no_samples")


def _link(s) -> bool:
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _files(root, skipped, problem):
    pending = [root]
    while pending:
        p = pending.pop()
        try:
            entry = p.lstat()
            if _link(entry):
                skipped["links"] += 1
            elif stat.S_ISDIR(entry.st_mode):
                if p != root and p.name.lower() in SKIP:
                    skipped["directories"] += 1
                else:
                    pending.extend(sorted(p.iterdir(), reverse=True, key=lambda q: (q.name.lower(), q.name)))
            elif p.suffix.lower() in (*wave.FORMATS, ".awc") and stat.S_ISREG(entry.st_mode):
                yield p, entry.st_size
            else:
                skipped["other"] += 1
        except OSError:
            problem({"file": p.relative_to(root).as_posix()}, "unreadable", "Check access to this path.")


def _compressed(raw: bytes, exe: str) -> wave.Sound:
    # Only the bytes supplied here are available to the demuxer. Never follow a URL from a playlist.
    r = subprocess.run([exe, "-nostdin", "-v", "quiet", "-xerror", "-protocol_whitelist", "pipe",
                        "-i", "pipe:0", "-map", "0:a:0", "-t", str(MAX_SECONDS + 1), "-ac", "1",
                        "-ar", str(wave.RATE), "-f", "s16le", "pipe:1"],
                       input=raw, capture_output=True, creationflags=NO_WINDOW, timeout=12, check=False)
    if r.returncode or not r.stdout:
        raise ValueError("ffmpeg could not decode this sound")
    return wave.Sound(wave.RATE, array.array("h", r.stdout))


def _wav(raw: bytes, name: str) -> tuple[list[wave.Sound], bool]:
    if raw[:4] == b"RIFF" and int.from_bytes(raw[4:8], "little") + 8 > len(raw):
        raise ValueError("truncated WAV")
    # The common PCM16 case needs no float conversion or resampling.
    if raw[:4] == b"RIFF" and raw[8:16] == b"WAVEfmt " and raw[16:22] == b"\x10\0\0\0\x01\0" and raw[34:40] == b"\x10\0data":
        channels, rate = struct.unpack_from("<HI", raw, 22)
        size = struct.unpack_from("<I", raw, 40)[0]
        if size > len(raw) - 44:
            raise ValueError("truncated PCM")
        data = array.array("h", raw[44:44 + size])
    else:
        rate, channels, values = wave._wav(raw, name)
        if len(values) > MAX_SAMPLES:
            raise OverflowError
        data = array.array("h", (max(-32768, min(32767, round(v * wave.FULL))) for v in values))
    if not data or not 1 <= channels <= 32 or len(data) % channels:
        raise ValueError("empty or incomplete WAV frames")
    if len(data) > MAX_SAMPLES:
        raise OverflowError
    return [wave.Sound(rate, data[c::channels]) for c in range(channels)], wave._whole_loop(raw, len(data) // channels)


def _stats(sounds: list[wave.Sound], loop: int) -> dict:
    s = sounds[0]
    if not s.data or not 4000 <= s.rate <= 384000 or loop >= len(s.data):
        raise ValueError("empty samples, bad sample rate or bad loop point")
    if s.seconds > MAX_SECONDS or len(s.data) > MAX_SAMPLES:
        raise OverflowError
    stats = [wave.stats(sound) for sound in sounds]
    row = {"length_s": round(s.seconds, 3), "rate": s.rate, "channels": len(sounds),
           "peak_db": max(x["peak_db"] for x in stats), "lufs": max(x["lufs"] for x in stats),
           "clipped": sum(x["clipped"] for x in stats)}
    if loop >= 0:
        row["loop_start"] = loop
        if len(s.data) - loop >= 1000:
            row["loop_step"] = max(wave.seam(wave.Sound(sound.rate, sound.data[loop:])) for sound in sounds)
    return row


def scan(root: Path, full: bool = False) -> dict:
    if not root.exists() or _link(root.lstat()):
        raise ForgeError(f"missing or linked audio path: {short(str(root))}", "give the actual folder or sound file", next="fivemforge audio --help")
    base = root if root.is_dir() else root.parent
    findings, rows, seen, cache = [], [], {}, {}
    skipped = Counter()
    files = 0
    exe = wave.which("ffmpeg")

    def problem(where, issue, fix):
        skipped[issue] += 1
        findings.append({**where, "issue": issue, "fix": fix})

    def measure(where, sounds, loop, fingerprint, key=None):
        try:
            row = {**where, **_stats(sounds, loop)}
        except OverflowError:
            problem(where, "too_large", "Export a shorter excerpt for inspection.")
            return
        except ValueError as e:
            problem(where, "unreadable", str(e) + ". Check the source and export it again.")
            return
        if fingerprint in seen:
            row["same_as"] = seen[fingerprint]
        else:
            seen[fingerprint] = where
        if loop >= 0 and "loop_step" not in row:
            skipped["short_seams"] += 1
        rows.append(row)
        if key:
            cache[key] = row

    for p, size in _files(root, skipped, problem):
        files += 1
        where = {"file": p.relative_to(base).as_posix()}
        suffix = p.suffix.lower()
        try:
            if size > MAX_BYTES:
                raise OverflowError
            if suffix == ".awc":
                if Path(tempfile.gettempdir()).resolve().is_relative_to(root.resolve()):
                    problem(where, "no_samples", "Set TEMP outside the scan folder before extracting bank samples.")
                    continue
                with tempfile.TemporaryDirectory(prefix="forge-scan-") as td:
                    streams = bank.read_awc(p, Path(td))
                if not streams:
                    problem(where, "no_samples", "No streams found. Check the original bank.")
                for item in streams.values():
                    stream = {**where, "stream": item["name"]}
                    s = item["sound"]
                    if s is None:
                        problem(stream, "no_samples", "No separate samples. Inspect the source of this bank.")
                    else:
                        measure(stream, [s], item["loop"], (s.rate, hashlib.sha256(s.data).digest()))
                continue
            with p.open("rb") as f:
                raw = f.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise OverflowError
            fingerprint = hashlib.sha256(raw).digest()
            named = bool(re.search(r"(?:^|[._ -])loop(?:$|[._ -])", p.stem, re.IGNORECASE))
            # A rename can turn a one-shot into a loop, even with exactly the same bytes.
            key = (fingerprint, suffix, named)
            if key in cache:
                row = {**cache[key], **where, "same_as": seen[fingerprint]}
                if "loop_start" in row and "loop_step" not in row:
                    skipped["short_seams"] += 1
                rows.append(row)
                continue
            if suffix == ".wav":
                try:
                    sounds, marked = _wav(raw, p.name)
                except ForgeError as e:
                    if not exe or e.next != "fivemforge setup ffmpeg":
                        raise
                    sounds, marked = [_compressed(raw, exe)], False
            elif not exe:
                problem(where, "converter", "fivemforge setup ffmpeg")
                continue
            else:
                sounds, marked = [_compressed(raw, exe)], False
            measure(where, sounds, 0 if marked or named else -1, fingerprint, key)
        except OverflowError:
            problem(where, "too_large", "Split the bank or export a shorter excerpt.")
        except ForgeError as e:
            if e.next and e.next.startswith("fivemforge setup"):
                problem(where, "converter", e.next)
            else:
                problem(where, "unreadable", short(f"{e}. {e.fix}", 180))
        except (OSError, ValueError, TypeError, AttributeError, struct.error, ParseError, subprocess.TimeoutExpired) as e:
            problem(where, "unreadable", short(f"{e}. Check permissions and re-export the original sound.", 180))

    if not files and not findings:
        raise ForgeError("no sound files found", "give a folder or one of " + ", ".join((*wave.FORMATS, ".awc")),
                         next="fivemforge audio --help", skipped=dict(skipped))
    return _report(root, base, files, rows, findings, skipped, full)


def _report(root, base, files, rows, findings, skipped, full):
    levels = [r for r in rows if "same_as" not in r and r["peak_db"] > -70]
    centre = {k: round(median(r[k] for r in levels), 1) for k in ("peak_db", "lufs")} if levels else {}
    for r in rows:
        if r["peak_db"] <= -70:
            findings.append({**r, "issue": "silent", "fix": "Check the recording and channel routing."})
        elif r["clipped"]:
            findings.append({**r, "issue": "clipped", "fix": "Full-scale samples. Check the source for distortion and export with headroom."})
        elif r["peak_db"] > -1:
            findings.append({**r, "issue": "hot_peak", "fix": "Leave about 2 dB of headroom."})
        if r.get("loop_step", 0) > 3:
            findings.append({**r, "issue": "loop_seam", "fix": "Listen across the join and crossfade the source."})
        if "same_as" in r:
            findings.append({**r, "issue": "duplicate", "fix": "Check script references before merging copies."})
        elif len(levels) >= 3 and r["peak_db"] > -70 and any(abs(r[k] - centre[k]) >= 12 for k in centre):
            findings.append({**r, "issue": "level_outlier", "fix": "Compare with the median of similar effects before adjusting gain."})

    for f in findings:
        path = shell_word(base / f["file"])
        if f["issue"] == "converter":
            f["next"] = f["fix"]
        elif f["issue"] == "loop_seam" and "stream" not in f:
            f["next"] = f'fivemforge audio edit {path} --do "loop" --out repaired_loop.wav'
        elif f["issue"] not in ("too_large", "unreadable"):
            f["next"] = f"fivemforge audio info {path}"
    findings.sort(key=lambda f: (ORDER.index(f["issue"]), f["file"], f.get("stream", "")))
    more = f"fivemforge audio scan {shell_word(root)} --full"
    result = {"ok": bool(rows) and not findings, "files": files, "measured": len(rows), "skipped": dict(skipped),
              "seams_checked": sum("loop_step" in r for r in rows),
              "median": centre, "counts": dict(Counter(f["issue"] for f in findings)), "findings": [],
              "checked": "Peak and LUFS per loudest WAV channel, mono decode otherwise. Exact loose file bytes or bank PCM at the same rate. Outliers: 12 dB from median of 3+ distinct audible sounds.",
              "not_checked": "Playback, game mix, partial WAV loops, seams under 1000 samples. Limits: 8 MiB/file, 30 s and 1.5M samples/sound.",
              "next": more if not full else "fivemforge guide audio#when-it-is-silent"}
    if full:
        return {**result, "findings": findings, "sounds": rows}
    if len(dumps(result, 2).encode()) > 3000:
        result["next"] = "fivemforge audio --help"
    for f in findings:
        result["findings"].append(f)
        if len(dumps(result, 2).encode()) > 7800:
            result["findings"].pop()
            break
    if len(findings) > len(result["findings"]):
        result["more"] = len(findings) - len(result["findings"])
    return result
