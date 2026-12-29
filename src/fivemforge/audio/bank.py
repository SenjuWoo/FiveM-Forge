"""Native sound banks: samples -> .awc, sound definitions -> .dat54.rel, both read back and compared.

    built = build("shop", {"bell": Entry([Sound], distance=25)}, folder)     # audiodirectory/shop_1.awc, data/shop.dat54.rel

Names: bank audiodirectory/<resource>_<n>, sound set <resource>_sounds, one script name per sound. Several takes of one sound become a
RandomizedSound that does not play the same take twice in a row.
"""
from __future__ import annotations

import array
import math
import re
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .. import rage
from ..util import ForgeError, joaat, read_text, write_text
from . import wave
from .base import fields, key
from .wave import Sound

FOLDER = "audiodirectory"
VERSION = 7314721           # of a small vanilla DLC; the reader accepts any
BANK_BYTES = 1_400_000      # community rule: keep a script bank below about 1.5 MB
LONGEST = 80.0              # seconds of one sound; longer ones belong into NUI or a stream
CURVE_END = 128.0           # metres where the game's default distance curve ends at scale 100
# header field -> bit in Flags, in the order of the file
BITS = {"Volume": 2, "VolumeVariance": 3, "Pitch": 4, "PitchVariance": 5, "PreDelay": 8, "PreDelayVariance": 9, "AttackTime": 12, "ReleaseTime": 13, "DopplerFactor": 14,
        "Category": 15, "LPFCutoff": 16, "VolumeCurveScale": 21, "VolumeCurvePlateau": 22}
CATEGORIES = {"scripted": "effects a script plays; the normal choice", "scripted_louder": "stays audible over other sounds", "scripted_alarms": "alarms",
              "doors": "doors and locks", "ambience_music": "music in the world", "ambience_general": "background, machines", "frontend_game": "interface sounds without a place in the world",
              "weapons_guns": "gun shots", "vehicles_horns": "horns", "vehicles_sirens": "sirens"}


@dataclass
class Entry:
    takes: list                      # Sound objects
    distance: float = 40.0           # metres until silence
    near: float = 2.0                # metres at full volume
    volume: float = 0.0              # dB on top of the normalised sample
    pitch: float = 0.0               # random detune in semitones, both ways
    loop: bool = False
    category: str = "scripted"
    bank: str = field(default="", init=False)

    @property
    def seconds(self) -> float:
        return max(t.seconds for t in self.takes)


HISS = 15.0  # dB of signal over coding noise below which a warning is due


def ident(text: str) -> str:
    name = re.sub(r"[^a-z0-9_]+", "_", text.strip().lower()).strip("_")
    if not name or len(name) > 48:
        raise ForgeError(f"{text!r} is not usable as a sound name", "1 to 48 letters, digits or _")
    return name


def scale(distance: float) -> int:
    return max(1, min(32000, round(distance / CURVE_END * 100)))


def _header(values: dict) -> str:
    flags = sum(1 << BITS[k] for k in values)
    body = "".join(f"<{k}>{v}</{k}>" if k == "Category" else f'<{k} value="{v}"/>' for k, v in sorted(values.items(), key=lambda kv: BITS[kv[0]]))
    return f'<Header><Flags value="0x{flags:08X}"/>{body}</Header>'


def _stream(name: str, s: Sound, loop: bool, coding: str) -> str:
    peaks = "<Item><Type>peak</Type></Item>" if len(s.data) >= 8192 else ""  # one value per 4096 samples after the first
    return (f"<Item><Name>{name}</Name><FileName>{name}.wav</FileName><Chunks>{peaks}<Item><Type>data</Type></Item><Item><Type>format</Type><Codec>{coding}</Codec>"
            f'<Samples value="{len(s.data)}"/><SampleRate value="{s.rate}"/><Headroom value="-100"/><PlayBegin value="0"/><PlayEnd value="0"/><LoopBegin value="0"/>'
            f'<LoopEnd value="0"/><LoopPoint value="{0 if loop else -1}"/><Peak unk="0"/></Item></Chunks></Item>\n')


def awc_xml(streams: dict[str, tuple[Sound, bool]], coding: str = "ADPCM") -> str:
    """Streams in the order the converter lists them, so that its comparison after the import finds each one again."""
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<AudioWaveContainer><Version value="1"/><ChunkIndices value="True"/><Streams>\n'
            + "".join(_stream(n, s, loop, coding) for n, (s, loop) in sorted(streams.items(), key=lambda x: x[0].replace("_", " "))) + "</Streams></AudioWaveContainer>\n")


def simple(name: str, container: str, file: str, header: dict) -> str:
    return (f'<Item type="SimpleSound"><Name>{name}</Name>{_header(header)}<ContainerName>{container}</ContainerName><FileName>{file}</FileName>'
            '<WaveSlotIndex value="0"/></Item>\n')


def randomized(name: str, takes: list[str]) -> str:
    """One of several sounds, not the last one again."""
    return (f'<Item type="RandomizedSound"><Name>{name}</Name><Header><Flags value="0x00000000"/></Header><HistoryIndex value="0"/><HistorySpace>FF</HistorySpace><Variations>'
            + "".join(f'<Item name="{t}" value="1"/>' for t in takes) + "</Variations></Item>\n")


def sound(name: str, container: str, files: list[str], header: dict) -> str:
    """A sound with one or several takes."""
    if len(files) == 1:
        return simple(name, container, files[0], header)
    takes = [f"{name}_take{i + 1}" for i in range(len(files))]
    return "".join(simple(t, container, f, header) for t, f in zip(takes, files)) + randomized(name, takes)


def _sounds(res: str, entries: dict[str, Entry]) -> str:
    items = []
    for name, e in entries.items():
        head = {"Volume": round(e.volume * 100), "Category": e.category, "VolumeCurveScale": scale(e.distance), "VolumeCurvePlateau": max(0, min(255, round(e.near)))}
        if e.pitch:
            head["PitchVariance"] = round(e.pitch * 100)
        if e.loop:
            head.update(AttackTime=60, ReleaseTime=250)  # loops start and stop without a click
        items.append(sound(f"{res}_{name}", f"{FOLDER}/{e.bank}", streams_of(name, e.takes), head))
    items.append(f'<Item type="SoundSet"><Name>{res}_sounds</Name><Header><Flags value="0xAAAAAAAA"/></Header><SoundSets>\n'
                 + "".join(f"<Item><ScriptName>{n}</ScriptName><ChildSound>{res}_{n}</ChildSound></Item>\n" for n in sorted(entries, key=joaat)) + "</SoundSets></Item>\n")
    return "".join(items)


def streams_of(name: str, takes: list) -> list[str]:
    """Names of the takes inside the bank."""
    return [name] if len(takes) == 1 else [f"{name}_{i + 1}" for i in range(len(takes))]


def write_rel(root: str, items: str, containers: list[str], out: Path) -> None:
    """root: Dat54 (sounds) or Dat151 (game settings)."""
    paths = f"<ContainerPaths>{''.join(f'<Item>{c}</Item>' for c in containers)}</ContainerPaths>" if root == "Dat54" else ""
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
        x = Path(td) / f"{out.name}.xml"
        write_text(x, f'<?xml version="1.0" encoding="UTF-8"?>\n<{root}><Version value="{VERSION}"/>{paths}<Items>\n{items}</Items></{root}>\n')
        convert(x, out)


def convert(xml: Path, out: Path) -> None:
    """XML to the game's file; a field that is lost on the way is an error."""
    r = rage.to_bin(xml, out)
    if r.get("not_imported"):
        raise ForgeError(f"{out.name}: fields were lost: {', '.join(map(str, r['not_imported'][:6]))}", "report it: a forge bug", code=3)


def make_awc(streams: dict[str, tuple[Sound, bool]], out: Path, plain: bool = False) -> dict:
    """Write the bank, decode it again and compare. {name: signal to noise ratio in dB}. `plain`: samples as they are, four times the size."""
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as t:
        td = Path(t)
        for n, (s, _) in streams.items():
            wave.write(td / out.stem / f"{n}.wav", s)
        write_text(td / f"{out.stem}.awc.xml", awc_xml(streams, "PCM" if plain else "ADPCM"))
        convert(td / f"{out.stem}.awc.xml", out)
        back = read_awc(out, td / "back")
    lost = [n for n in streams if stream_id(n) not in back]
    if lost:
        raise ForgeError(f"{out.name}: {', '.join(lost)} did not arrive in the bank", "report it: a forge bug", code=3)
    said = {}
    for n, (s, loop) in streams.items():
        b = back[stream_id(n)]
        if b["samples"] != len(s.data) or b["rate"] != s.rate or (b["loop"] >= 0) != loop:
            raise ForgeError(f"{out.name}: {n} reads back as {b['samples']} samples at {b['rate']} Hz, written were {len(s.data)} at {s.rate}", "report it: a forge bug", code=3)
        said[n] = noise(s, b["sound"])
    return said


def hiss(quality: dict[str, float], again: str) -> list[str]:
    """Warnings for sounds that the coding of the game damages: bright ones, and those that change too fast for its four bits."""
    return [f"{n}: only {db:g} dB between the sound and the noise of the game's 4-bit coding, a faint hiss goes along with it; {again}, or take the highest tones away: --do \"muffled 0.3\" with audio edit"
            for n, db in quality.items() if db < HISS]


def noise(a: Sound, b: Sound) -> float:
    n = min(len(a.data), len(b.data))
    sig = sum(a.data[i] ** 2 for i in range(n))
    err = sum((a.data[i] - b.data[i]) ** 2 for i in range(n))
    return round(10 * math.log10(sig / err), 1) if err and sig else 99.0


def stream_id(name: str) -> int:
    """Streams are found by the lower 29 bits of their name's hash."""
    return (int(name[5:], 16) if re.fullmatch(r"hash_[0-9A-Fa-f]{8}", name) else joaat(name)) & 0x1FFFFFFF


def read_awc(path: Path, folder: Path | None = None) -> dict[int, dict]:
    """{stream id: {name, samples, rate, loop, codec, channel, markers, sound}} of an .awc. Samples are decoded only into a `folder`."""
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
        x = Path(folder or td) / f"{Path(path).stem}.awc.xml"
        x.parent.mkdir(parents=True, exist_ok=True)
        rage.to_xml(path, x, tex=folder)
        root = ET.fromstring(read_text(x))
    out, wavs = {}, {p.name: p for p in Path(folder).rglob("*.wav")} if folder else {}
    for item in root.iterfind("Streams/Item"):
        # A track of several channels has one nameless stream with the data and one per channel that says what it is.
        channel = item.find("StreamFormat")
        f = channel if channel is not None else next((c for c in item.iterfind("Chunks/Item") if c.findtext("Type") == "format"), None)
        if not item.findtext("Name"):
            continue
        name = item.findtext("Name")
        row = {"name": name, "samples": 0, "rate": 0, "loop": -1, "codec": f.findtext("Codec") if f is not None else "", "channel": channel is not None, "markers": [], "sound": None}
        if f is not None and f.find("Samples") is not None:
            row.update(samples=int(f.find("Samples").get("value")), rate=int(f.find("SampleRate").get("value")))
            row["loop"] = int(f.find("LoopPoint").get("value")) if f.find("LoopPoint") is not None else -1
        for m in item.iterfind("Chunks/Item/Markers/Item"):
            v = m.find("Value")
            row["markers"].append((m.findtext("Name"), v.get("value") if v.get("value") is not None else v.text, int(m.find("SampleOffset").get("value"))))
        if item.findtext("FileName") in wavs:
            row["sound"] = wave.plain(wavs[item.findtext("FileName")])
        out[stream_id(name)] = row
    return out


def _list(names: set[str], folder: Path) -> Path | None:
    if not names:
        return None
    write_text(folder / "names.txt", "\n".join(sorted(names)) + "\n")
    return folder / "names.txt"


def read_dat54(path: Path, names: set[str] = frozenset()) -> dict:
    """{"containers": [...], "sounds": {name: {...}}, "sets": {set: {script name: sound}}}; names that are not in `names` come as hash_XXXXXXXX."""
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
        x = Path(td) / f"{Path(path).name}.xml"
        rage.to_xml(path, x, names=_list(names, Path(td)))
        root = ET.fromstring(read_text(x))
    out = {"containers": [i.text or "" for i in root.iterfind("ContainerPaths/Item")], "sounds": {}, "sets": {}}
    for i in root.iterfind("Items/Item"):
        name = i.findtext("Name") or "?"
        if i.get("type") == "SoundSet":
            out["sets"][name] = {s.findtext("ScriptName"): s.findtext("ChildSound") for s in i.iterfind("SoundSets/Item")}
        else:
            head = {h.tag: h.get("value") or h.text for h in i.find("Header") if h.tag != "Flags"} if i.find("Header") is not None else {}
            out["sounds"][name] = {"type": i.get("type"), "container": i.findtext("ContainerName") or "", "file": i.findtext("FileName") or "", "header": head,
                                   "children": [c.get("name") for c in i.iterfind("Variations/Item")] + [c.text for c in i.iterfind("ChildSounds/Item") if c.text]
                                   + ([i.findtext("ChildSound")] if i.findtext("ChildSound") else [])}
    return out


def read_dat151(path: Path, names: set[str] = frozenset()) -> dict[int, dict]:
    """{hash of the name: {"name", "type", "fields"}} of a game settings file."""
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
        x = Path(td) / f"{Path(path).name}.xml"
        rage.to_xml(path, x, names=_list(names, Path(td)))
        root = ET.fromstring(read_text(x))
    return {key(i.findtext("Name")): {"name": i.findtext("Name"), "type": i.get("type"), "fields": fields(i)} for i in root.iterfind("Items/Item")}


def build(res: str, entries: dict[str, Entry], folder: Path, plain: bool = False) -> dict:
    """Write banks and definitions below `folder`. Sounds are spread over banks so a client loads only what it plays."""
    banks: list[dict] = []
    for name, e in sorted(entries.items()):
        if e.category not in CATEGORIES:
            raise ForgeError(f"{name}: no category {e.category!r}", f"choose from {', '.join(CATEGORIES)}")
        if e.loop and len(e.takes) > 1:
            raise ForgeError(f"{name}: a loop has one take, this one has {len(e.takes)}", "rename the files so each loop has its own name")
        if e.seconds > LONGEST:
            raise ForgeError(f"{name} lasts {e.seconds:.0f} s; a native bank takes sounds up to {LONGEST:.0f} s", "play music and long tracks through NUI: fivemforge guide audio#choose")
        size = sum(len(t.data) * 2 if plain else len(t.data) // 2 for t in e.takes)
        b = next((b for b in banks if b["bytes"] + size <= BANK_BYTES), None)
        if b is None:
            b = {"name": f"{res}_{len(banks) + 1}", "bytes": 0, "streams": {}}
            banks.append(b)
        b["bytes"] += size
        e.bank = b["name"]
        for i, t in enumerate(e.takes):
            b["streams"][streams_of(name, e.takes)[i]] = (t, e.loop)
    files, quality = [], {}
    for b in banks:
        out = folder / FOLDER / f"{b['name']}.awc"
        quality.update(make_awc(b["streams"], out, plain))
        files.append(f"{FOLDER}/{out.name}")
    rel = folder / "data" / f"{res}.dat54.rel"
    write_rel("Dat54", _sounds(res, entries), [f"{FOLDER}\\{b['name']}" for b in banks], rel)
    back = read_dat54(rel)
    made = {key(k): {key(a): key(b) for a, b in v.items()} for k, v in back["sets"].items()}.get(joaat(f"{res}_sounds"), {})
    if made != {joaat(n): joaat(f"{res}_{n}") for n in entries}:
        raise ForgeError(f"{rel.name} does not read back as it was written", "report it: a forge bug", code=3)
    return {"files": [*files, f"data/{rel.name}"], "banks": [{"bank": f"{FOLDER}/{b['name']}", "sounds": len(b["streams"]), "bytes": (folder / FOLDER / f"{b['name']}.awc").stat().st_size} for b in banks],
            "noise_db": quality}
