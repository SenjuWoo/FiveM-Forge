"""Checking sound resources. `wiring` reads manifest and scripts only (for the linter), `contents` converts the binaries back.

Findings are tuples (rule, file, line, message, fix[, level]).
"""
from __future__ import annotations

import re
import tempfile
from collections import defaultdict
from pathlib import Path, PurePosixPath

from .. import luaparse as lp
from ..resources import Resource, is_glob
from ..util import ForgeError, read_text
from . import bank, wave
from .base import key

SUFFIX = {"AUDIO_SOUNDDATA": ".dat54.rel", "AUDIO_GAMEDATA": ".dat151.rel", "AUDIO_DYNAMIXDATA": ".dat15.rel", "AUDIO_SYNTHDATA": ".dat10.rel",
          "AUDIO_SPEECHDATA": ".dat4.rel", "AUDIO_CURVEDATA": ".dat16.rel"}


def declared(res: Resource) -> list[dict]:
    """[{type, value, line, files}] of the audio lines in a manifest, resolved to files on disk."""
    out, files = [], set(res.files)
    for e in res.manifest.meta.get("data_file", []):
        if not e.value.startswith("AUDIO_") or not isinstance(e.extra, str):
            continue
        path = e.extra.strip("/")
        if e.value == "AUDIO_WAVEPACK":
            hit = sorted(f for f in files if f.startswith(path + "/") and f.endswith(".awc"))
        elif is_glob(path):
            hit = res.expand(path)
        else:
            stem = path[:-4] if path.endswith(".dat") else path
            hit = [f for f in (stem + SUFFIX.get(e.value, ""),) if f in files and f.endswith(".rel")]
        out.append({"type": e.value, "value": e.extra, "line": e.line, "files": hit})
    return out


def wiring(res: Resource) -> list[tuple]:
    """One finding per kind of mistake, however many files share it: a pack with 36 missing files has one cause."""
    rows, sent = declared(res), res.client_files()
    found = defaultdict(list)  # (what several of them are called, level) -> [(line, name, message, fix)]
    manifest = res.manifest_path.name
    on_disk, crash = [f for f in res.files if f.endswith((".awc", ".rel")) and not f.startswith("stream/")], []
    for r in rows:
        value = r["value"]
        suffix = SUFFIX.get(r["type"])
        if suffix and (value.endswith(".rel") or not value.endswith(".dat")):
            base = re.sub(r"\.dat\d*(\.rel)?$|\.rel$", "", value)
            found["data_file lines name what is on disk; the game wants the name with .dat", None].append(
                (r["line"], value, f"{r['type']} '{value}' is not found by the game: the name ends in .dat, the file on disk in {suffix}",
                 f"data_file '{r['type']}' '{base}.dat'"))
        elif not r["files"]:
            want = f"a folder with .awc files called {value}" if r["type"] == "AUDIO_WAVEPACK" else f"{value[:-4]}{suffix or '.rel'}"
            several = "data_file lines have no file"
            other = next((f for f in on_disk if r["type"] == "AUDIO_SOUNDDATA" and re.fullmatch(re.escape(value.strip("/")) + r"15[01]\.rel", f)), None)
            if other:
                crash.append(("AUDIO-CRASH", manifest, r["line"], f"AUDIO_SOUNDDATA '{value}' leads to {other}, which holds game settings; this is reported to crash the game", f"data_file 'AUDIO_GAMEDATA' '{value}'"))
                continue
            if value.endswith(".awc"):
                want, several = "the folder, not the file: " + value.rpartition("/")[0], "AUDIO_WAVEPACK lines name a file instead of its folder"
            found[several, None].append(
                (r["line"], value, f"{r['type']} '{value}' has no file: it needs {want}", "correct the path or add the file"))
        for f in r["files"]:
            if f not in sent:
                found["files are declared but clients never download them", None].append(
                    (r["line"], f, f"{f} is declared but clients never download it", f"files {{ '{f}' }}"))
    loaded = {f for r in rows for f in r["files"]}
    for f in on_disk:
        if f not in loaded:
            kind = "AUDIO_WAVEPACK" if f.endswith(".awc") else next((t for t, s in SUFFIX.items() if f.endswith(s)), None)
            if kind:
                value = str(PurePosixPath(f).parent) if kind == "AUDIO_WAVEPACK" else f[:-len(SUFFIX[kind])] + ".dat"
                found["files are not loaded: no data_file line names them", "warning"].append(
                    (1, f, f"{f} is not loaded: no data_file line names it", f"data_file '{kind}' '{value}'"))
    out = crash
    for (several, level), hits in found.items():
        line, _, message, fix = hits[0]
        if len(hits) > 1:
            names = list(dict.fromkeys(h[1] for h in hits))
            message = f"{len(hits)} {several}: {', '.join(names[:3])}" + (f" and {len(names) - 3} more" if len(names) > 3 else "")
            fix = f"the first one: {fix}"
        out.append(("AUDIO-DATA", manifest, line, message, fix, level))
    return out


def banks(res: Resource) -> dict[str, str]:
    """{'folder/bank' as scripts name it: file} for every bank of a resource."""
    out = {}
    for r in declared(res):
        if r["type"] == "AUDIO_WAVEPACK":
            for f in r["files"]:
                out[f"{PurePosixPath(r['value'].strip('/')).name}/{PurePosixPath(f).stem}".lower()] = f
    return out


def _text(call, i: int) -> str | None:
    """The argument when it is a literal text."""
    try:
        value = lp.constant(call.args[i]) if i < len(call.args) else None
    except ValueError:
        return None
    return value if isinstance(value, str) else None


def scripts(ctx) -> list[tuple]:
    """What the scripts of one resource do with sounds."""
    found, have = [], banks(ctx.res)
    packs = {b.split("/")[0] for b in have}
    takes = releases = None
    for f in ctx.lua:
        for call in f.calls("RequestScriptAudioBank", "GetSoundId", "ReleaseSoundId"):
            name = lp.callee(call)
            if name == "RequestScriptAudioBank":
                path = _text(call, 0)
                if path and have:
                    p = path.lower().replace("\\", "/")
                    if p.split("/")[0] in packs and p not in have:
                        found.append(("AUDIO-BANK", f.rel, call.line, f"there is no bank '{path}' in this resource", f"it has {', '.join(sorted(have)[:4])}"))
            elif name == "GetSoundId":
                takes = takes or (f.rel, call.line)
            elif name == "ReleaseSoundId":
                releases = True
    if takes and not releases:
        found.append(("AUDIO-ID", takes[0], takes[1], "sound ids are taken and never given back; the game has about a hundred", "ReleaseSoundId(id) after the sound, or -1 instead of an id"))
    return found


def across(resources: list[Resource]) -> list[tuple]:
    """(resource, *finding) for banks of two resources the game cannot tell apart."""
    seen, out = {}, []
    for res in resources:
        for b, f in banks(res).items():
            pack, _, name = b.partition("/")
            k = (pack[:8], name)
            other = seen.setdefault(k, (res.name, b))
            if other[0] != res.name:
                out.append((res.name, "AUDIO-DOUBLE", f, 1, f"the bank {b} exists in {other[0]} too ({other[1]}); one replaces the other", "give the .awc file a name of its own"))
    return out


def words(res: Resource) -> set[str]:
    """Names the binaries may hold as hashes only: words of the scripts, file names, and what the forge makes of them."""
    out = {PurePosixPath(f).stem.split(".")[0].lower() for f in res.files if f.endswith((".awc", ".rel"))}
    for f in res.files:
        if f.endswith((".lua", ".meta")) and (res.path / f).stat().st_size < 1_000_000:
            out |= set(re.findall(r"[a-z][a-z0-9_]{2,47}", read_text(res.path / f).lower()))
    said = set(sorted(out)[:20000])
    out = set(said)
    # the forge names things after the resource, and after a rename or a merge the .rel file still has the old name
    for name in {res.name, *[PurePosixPath(f).stem.split(".")[0].lower() for f in res.files if f.endswith(".rel")][:4]}:
        out |= {f"{name}_{w}" for w in said} | {f"{name}_{w}_take{i}" for w in said for i in range(1, 5)} | {f"{name}_sounds"}
    from . import places, sirens
    out |= places.names(res) | sirens.names(res)
    return out | {f"{w}_{i}" for w in said for i in range(1, 5)}


def contents(res: Resource) -> tuple[dict, list[tuple]]:
    """(what is inside, findings) of the binaries: banks decoded, sounds followed to their samples."""
    found, samples, stream_ids, sounds, sets, info = [], {}, {}, {}, {}, {"banks": {}, "sets": {}}
    known = words(res)
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
        for i, (b, f) in enumerate(banks(res).items()):
            try:
                rows = bank.read_awc(res.path / f)
                if any(r["channel"] for r in rows.values()):  # a song: millions of samples, its level was set when it was made
                    info["tracks"] = info.get("tracks", 0) + 1
                else:
                    rows = bank.read_awc(res.path / f, Path(td) / str(i))
            except ForgeError as e:
                found.append(("AUDIO-FILE", f, 1, f"cannot be read: {e}", "export it again", "warning"))
                continue
            stream_ids[key(b)] = (b, set(rows))
            size = (res.path / f).stat().st_size
            info["banks"][b] = {"streams": len(rows), "bytes": size}
            samples.update({(b, r["name"]): r["sound"] for r in rows.values() if r["sound"]})
    for r in declared(res):
        for f in r["files"]:
            try:
                if r["type"] == "AUDIO_SOUNDDATA":
                    d = bank.read_dat54(res.path / f, known)
                    if not d["sounds"] and not d["sets"]:
                        found.append(("AUDIO-FILE", f, 1, "defines no sound: it was built with names the converter does not know", "build it again with fivemforge audio"))
                    sounds.update({key(n): (n, s, f) for n, s in d["sounds"].items()})
                    sets.update({key(n): (n, s, f) for n, s in d["sets"].items()})
                elif r["type"] == "AUDIO_GAMEDATA":
                    d = bank.read_dat151(res.path / f, known)
                    if not d:
                        found.append(("AUDIO-FILE", f, 1, "defines nothing: old element names (WeaponAudioItem, Weapon) are dropped without a message",
                                      "use ItemAudioSettings and WeaponSettings, or build it with fivemforge audio gun"))
                    info.setdefault("settings", {})[f] = sorted({v["type"] for v in d.values()})
            except ForgeError as e:
                found.append(("AUDIO-FILE", f, 1, f"cannot be read: {e}", "export it again"))
    for name, s, f in sounds.values():
        own = stream_ids.get(key(s["container"]))
        if s["type"] == "SimpleSound" and own and bank.stream_id(s["file"]) not in own[1]:
            found.append(("AUDIO-FILE", f, 1, f"the sound {name} plays {s['file']}, which is not in the bank {own[0]}", "names of sample and sound have to match"))
    from .sirens import SHARED
    of_the_game = {key(s) for s in SHARED.values()}
    for name, rows, f in sets.values():
        info["sets"][name] = {"sounds": len(rows), "names": list(rows)[:20]}
        for script, child in rows.items():
            if key(child) not in sounds and key(child) not in of_the_game:
                found.append(("AUDIO-FILE", f, 1, f"{script} in the set {name} leads to {child}, which no file of this resource defines", "define the sound, or point it to one that exists", "warning"))
    from . import places, stations
    heard, broken = stations.follow(res, sounds, stream_ids)
    if heard:
        info["stations"] = heard
    found += broken
    found += places.follow(res, set(sounds))
    for (b, n), s in samples.items():
        now = wave.stats(s)
        if now["clipped"] > 50:
            found.append(("AUDIO-SAMPLE", banks(res)[b], 1, f"{n}: {now['clipped']} samples are clipped", "make the source quieter and build again"))
        elif now["lufs"] < -40:
            found.append(("AUDIO-SAMPLE", banks(res)[b], 1, f"{n} is very quiet ({now['lufs']} LUFS)", "normalise it: fivemforge audio sounds does"))
    info["samples"] = len(samples)
    info["known"] = {k: set(map(key, v[1])) for k, v in sets.items()}
    return info, found


PLAYS = {"PlaySoundFrontend": (1, 2), "PlaySound": (1, 2), "PlaySoundFromEntity": (1, 3), "PlaySoundFromCoord": (1, 5)}


def names(ctx, known: dict[int, set[int]]) -> list[tuple]:
    """Sounds a script plays from a set of this resource that the set does not have."""
    found = []
    for f in ctx.lua:
        for call in f.calls(*PLAYS):
            sound, group = (_text(call, i) for i in PLAYS[lp.callee(call)])
            if sound and group and key(group) in known and key(sound) not in known[key(group)]:
                found.append(("AUDIO-FILE", f.rel, call.line, f"the set {group} has no sound {sound}", "check the spelling"))
    return found
