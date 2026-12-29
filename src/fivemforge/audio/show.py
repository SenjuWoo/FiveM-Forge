"""A talk show, a DJ or an advert from a text file, spoken by a voice model on this computer or from recordings.

    # lines with a hash are notes
    title: Good Night, Los Santos
    Anna (calm young woman): Good evening. You are awake, so am I.
    Ben (grumpy old mechanic): Is this thing on?
    Anna: (laughs) It is on, Ben.
    [pause 1.5]
    [door_slam.wav]

A speaker is described once, behind the name. `(laughs)` alone or inside a line is a noise, `[file.wav]` a sound from beside the text.
Recordings take the place of a voice: 01.wav, 02.wav ... in a folder named like the text, numbered like its spoken lines.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..util import ForgeError, joaat, read_text, shell_word, short
from . import effects, local, wave

RATE = wave.RATE
PAUSE, TURN = 0.18, 0.4  # seconds between two lines of one person, and before another one answers
LEVEL = -18.0
MOST = 400               # spoken lines of one text
WORDS_A_MINUTE = 150


@dataclass
class Line:
    who: str
    text: str
    number: int
    at: int                      # line of the file, for messages
    file: Path | None = None     # a recording


@dataclass
class Script:
    title: str
    voices: dict[str, str]
    parts: list = field(default_factory=list)  # Line, float (seconds of silence) or Path (a sound)

    @property
    def lines(self) -> list[Line]:
        return [p for p in self.parts if isinstance(p, Line)]

    def seconds(self) -> float:
        """How long it will be, before anybody has spoken."""
        words = sum(len(re.findall(r"\w+", p.text)) for p in self.lines)
        return words / WORDS_A_MINUTE * 60 + sum(p for p in self.parts if isinstance(p, float)) + PAUSE * len(self.lines)


def read(path: Path) -> Script:
    if not path.is_file():
        raise ForgeError(f"no file {path}", "a text file with one line for each thing that is said: Anna (calm young woman): Good evening.")
    out, who = Script(path.stem.replace("_", " ").strip().capitalize(), {}), ""
    for at, raw in enumerate(read_text(path).splitlines(), 1):
        line = raw.strip().lstrip("\ufeff")
        if not line or line.startswith("#"):
            continue
        if m := re.fullmatch(r"title\s*:\s*(.+)", line, re.I):
            out.title = m[1].strip()[:60]
        elif m := re.fullmatch(r"\[\s*pause\s+(\d+(?:[.,]\d+)?)\s*(?:s|seconds?)?\s*\]", line, re.I):
            seconds = float(m[1].replace(",", "."))
            if seconds > 20:
                raise ForgeError(f"{path.name}, line {at}: a pause of {seconds:g} seconds", "20 at most: listeners think the radio is broken")
            out.parts.append(seconds)
        elif m := re.fullmatch(r"\[(.+)\]", line):
            sound = path.parent / m[1].strip()
            if not sound.is_file():
                raise ForgeError(f"{path.name}, line {at}: no file {m[1].strip()} beside the text", "[pause 1.5], or the name of a sound file in the same folder")
            out.parts.append(sound)
        else:
            m = re.fullmatch(r"([^\W\d_][^:()]{0,30}?)\s*(?:\(([^)]*)\))?\s*:\s*(.+)", line)
            if m:
                who = m[1].strip()
                if m[2]:
                    out.voices[who.lower()] = " ".join(m[2].replace('"', "'").split())
                line = m[3]
            if not re.search(r"\w", line):
                raise ForgeError(f"{path.name}, line {at}: nothing to say in {short(raw, 60)!r}", "Name: words")
            out.parts.append(Line(who, line, len(out.lines) + 1, at))
    if not out.lines:
        raise ForgeError(f"{path.name} has nothing to say", "one line for each thing that is said: Anna (calm young woman): Good evening.")
    if len(out.lines) > MOST:
        raise ForgeError(f"{len(out.lines)} lines", f"at most {MOST} in one text: several short pieces are heard between the songs, one long one stops the music")
    folder = path.with_suffix("")
    for one in out.lines:
        one.file = next((p for p in sorted(folder.glob(f"{one.number:02d}*")) if p.suffix.lower() in wave.FORMATS), None) if folder.is_dir() else None
    return out


def speak(script: Script, path: Path, language: str = "English", seed: int = 0, engine: str = "auto") -> tuple[wave.Sound, list[dict]]:
    """The whole piece, and for each line how it was made."""
    missing = [p for p in script.lines if p.file is None]
    wishes, asked = [], {}
    for p in missing:
        voice = script.voices.get(p.who.lower(), "")
        asked[p.number] = []
        for part in filter(re.compile(r"\w").search, re.split(r"(\([a-z ]+\))", p.text)):
            name, noise = f"{p.number} {len(asked[p.number])}", re.fullmatch(r"\(([a-z ]+)\)", part)
            asked[p.number].append(name)
            if noise:  # a voice model reads words; the effect model laughs, coughs and sighs
                wishes.append(local.Wish(name, f"{voice or 'a person'} {noise[1]}, close, dry recording", 2, seed=seed, once=True))
            else:
                # each speaker gets a seed of the name, so that two without a description do not sound the same
                wishes.append(local.Wish(name, part.strip(), seed=seed + joaat(p.who.lower()) % 1000, speaker="qwen3-tts" if engine == "auto" else engine, voice=voice, language=language))
    if wishes and not local.ready().get("sfx" if all(not w.speaker for w in wishes) else "kokoro" if engine == "kokoro" else "speech"):
        first = missing[0]
        raise ForgeError(f"no voice model on this computer for {len(missing)} of {len(script.lines)} lines",
                         f"record them, with a telephone if need be, and put them beside the text: {path.stem}/{first.number:02d}.wav is \"{short(first.text, 50)}\", and so on by number; then run this again. "
                         "Recordings and voices can be mixed", next=f"fivemforge audio radio talk <radio resource> {shell_word(path)}")
    made = local.make(wishes) if wishes else {}
    x: list[float] = []
    said, before = [], None
    for part in script.parts:
        if isinstance(part, float):
            x += [0.0] * int(part * RATE)
            continue
        if isinstance(part, Path):
            x += _level(wave.read(part)[0])
            before = None
            continue
        if part.file:
            s, by = wave.read(part.file)[0], f"recording {part.file.name}"
            voice = _level(wave.trimmed(s, wave.stats(s)))
        else:
            rows = [made[n][0] for n in asked[part.number]]
            by, voice = " + ".join(dict.fromkeys(r["made_by"] for _, r in rows)), []
            for s, _ in rows:
                voice += [0.0] * (int(0.12 * RATE) if voice else 0) + _level(s)
            if any(r.get("judged") not in (None, "PASS") for _, r in rows):
                by += "; its words were not recognised, listen to it"
        x += [0.0] * int((PAUSE if before == part.who else TURN if before is not None else 0) * RATE)
        said.append({"line": part.number, "who": part.who or "speaker", "says": short(part.text, 60), "at_s": round(len(x) / RATE, 1), "made_by": by})
        x += voice
        before = part.who
    return effects.closed(effects.Clip(RATE, x)), said


def _level(s: wave.Sound) -> list[float]:
    s = wave.normalise(s, LEVEL, wave.stats(s), -1.0)[0]
    c = effects.opened(s)
    return c.x if c.rate == RATE else effects.resampled(c.x, c.rate / RATE)


def file_name(title: str) -> str:
    """The station takes titles from file names."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w ,.!'&-]", " ", title)).strip(" .-")[:60] or "Talk"
