"""Sounds as .wav files: of a resource, of a bank, or what a script name of the game plays, from the person's own copy of the game.

    bank_of(path, out)                                       every sound of an .awc
    game_bank("ptl_pistol", out)                             a bank of the game by its name
    script_sound("CHECKPOINT_PERFECT", "HUD_MINI_GAME_SOUNDSET", out)

A script names a sound and a set; the set leads to a sound, that to others (loops, choices, layers), and at the end stand simple sounds with a
bank and a sample. The definitions are read from the .rel files directly: 57,000 of them in a second.
"""
from __future__ import annotations

import re
import struct
import tempfile
from pathlib import Path

from .. import rage, vanilla
from ..util import ForgeError, home, shell_word
from . import bank, rel, wave
from .base import key

SIMPLE = 12         # type number of a SimpleSound: its last nine bytes are bank, sample and slot
MAIN = "sounds"
DEEP, WIDE = 12, 200
MOST = 200          # sounds of one call


class Definitions:
    """The sounds of one .dat54.rel. `base`: the main file of the game, whose sounds those of an update use by name."""

    def __init__(self, path: Path, base: Definitions | None = None):
        rows = rel.items(path)
        self.base = base
        self.items = {name: (kind, body) for name, kind, body in rows}
        self.banks = {key(b.replace("\\", "/")): b.replace("\\", "/") for b in rel.texts(path)}

    def get(self, name: int) -> tuple[int, bytes]:
        return self.items.get(name) or (self.base.get(name) if self.base else (0, b""))

    def bank(self, h: int) -> str | None:
        return self.banks.get(h) or (self.base.bank(h) if self.base else None)

    def children(self, name: int) -> list[int]:
        """Sounds a definition leads to. Every type lays its fields out differently; a hash of a sound is one by no accident."""
        kind, body = self.get(name)
        seen = (struct.unpack_from("<I", body, i)[0] for i in range(1, len(body) - 3))
        return [h for h in dict.fromkeys(seen) if h != name and self.get(h)[0]]

    def set_of(self, group: int) -> dict[int, int]:
        """{script name: sound} of a sound set; empty for anything else."""
        kind, body = self.items.get(group, (0, b""))
        count = struct.unpack_from("<I", body, 1)[0] if kind == rel.SOUND_SET and len(body) >= 5 else 0
        return dict(struct.iter_unpack("<II", body[5:5 + 8 * count])) if 5 + 8 * count <= len(body) else {}

    def samples(self, start: int) -> list[tuple[int, int]]:
        """[(bank, sample)] at the ends of all ways from a sound."""
        out, seen, now = [], {start}, [start]
        for _ in range(DEEP):
            following = []
            for name in now:
                kind, body = self.get(name)
                if kind == SIMPLE and len(body) >= 9:
                    out.append(struct.unpack_from("<II", body, len(body) - 9))
                elif kind:
                    following += [c for c in self.children(name) if c not in seen]
                    seen.update(following)
            now = following[:WIDE]
        return list(dict.fromkeys(out))


def _split(at: str) -> tuple[Path, str]:
    """Path of the archive on disk, path inside it."""
    head, _, inner = at.partition(".rpf/")
    return vanilla.folder() / f"{head}.rpf", inner


def _fetch(name: str, kind: str, folder: Path) -> Path:
    """One file of the game, kept in `folder`."""
    file = f"{name}.awc" if kind == "awc" else f"{name}.{kind}.rel"
    have = next(folder.rglob(file), None) if folder.is_dir() else None
    if have:
        return have
    row = vanilla.file(name, kind)
    if not row:
        raise ForgeError(f"the game has no {file}", "near it: " + (", ".join(vanilla.near(name)) or "nothing"), next=f"fivemforge vanilla find {shell_word(name)} --kind {kind}")
    archive, _ = _split(row["at"])
    folder.mkdir(parents=True, exist_ok=True)
    rage.extract_archive(archive, folder, file)
    got = next((p for p in folder.rglob("*") if p.name.lower() == file.lower()), None)
    if not got:
        raise ForgeError(f"{file} did not come out of {archive.name}", "report it: a forge bug", code=3)
    return got


def _index() -> None:
    if not vanilla.ready():
        raise ForgeError("the forge has not looked through your game yet", "once, a few minutes", next="fivemforge vanilla index")


def _write(rows: list[tuple[str, wave.Sound, bool]], out: Path, force: bool) -> list[dict]:
    said, used = [], set()
    for name, s, loop in rows[:MOST]:
        stem = base = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_") or "sound"
        n = 1
        while stem in used:
            n, stem = n + 1, f"{base}_b{n}"
        used.add(stem)
        path = out / f"{stem}{'_loop' if loop and not stem.endswith('_loop') else ''}.wav"
        if path.exists() and not force and not wave.ours(path):
            raise ForgeError(f"{path} is there and was not made by the forge", "another --out, or --force to write over it")
        wave.write(path, s, loop)
        now = wave.stats(s)
        said.append({"file": path.name, "length_s": round(s.seconds, 2), "rate": s.rate, "lufs": now["lufs"], **({"loop": True} if loop else {})})
    return said


def _decoded(path: Path, only: set[int] | None = None, words: set[str] = frozenset()) -> list[tuple[str, wave.Sound, bool]]:
    """`words`: names that may be meant; a bank holds only their hashes."""
    known = {bank.stream_id(w): w for w in words}
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
        rows = bank.read_awc(path, Path(td))
        return [(known.get(i, r["name"]), r["sound"], r["loop"] >= 0) for i, r in rows.items() if r["sound"] and (only is None or i in only)]


def bank_of(path: Path, out: Path, force: bool = False, words: set[str] = frozenset()) -> dict:
    rows = _decoded(path, words=words)
    if not rows:
        raise ForgeError(f"{path.name} gives no sounds", "it is empty, encrypted, or has a coding the converter does not read", next=f"fivemforge audio info {shell_word(path)}")
    return {"bank": path.stem, "count": len(rows), "sounds": _write(rows, out, force)}


def game_bank(name: str, out: Path, force: bool = False) -> dict:
    _index()
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
        got = bank_of(_fetch(name.lower().removesuffix(".awc"), "awc", Path(td)), out, force)
    return {**got, "from": vanilla.file(got["bank"], "awc")["at"]}


def script_sound(sound: str, group: str, out: Path, force: bool = False) -> dict:
    """What PlaySoundFrontend(-1, sound, group) plays."""
    _index()
    where, found = _definition(key(group))
    if not found:
        raise ForgeError(f"no file of the game defines the set {group}", "the set is the second name: sound first, then its set", next=f"fivemforge data sounds {shell_word(sound)}")
    start = found.set_of(key(group)).get(key(sound))
    if start is None:
        names = [_said(h) for h in found.set_of(key(group))]
        raise ForgeError(f"the set {group} has no sound {sound}", f"it has {', '.join(names[:30])}", next=f"fivemforge data sounds {shell_word(group)}")
    ends = found.samples(start)
    if not ends:
        raise ForgeError(f"{sound} plays no sample of a bank", "it is made by the synthesizer of the game or is silent")
    rows, banks, lost = [], [], []
    with tempfile.TemporaryDirectory(prefix="forge-audio-") as td:
        for b in dict.fromkeys(b for b, _ in ends):
            path = found.bank(b)
            if not path:
                lost.append(f"hash_{b:08X}")
                continue
            want = {s & 0x1FFFFFFF for c, s in ends if c == b}
            rows += _decoded(_fetch(path.rsplit("/", 1)[-1].lower(), "awc", Path(td) / f"{b:08x}"), want)
            banks.append(path)
    if not rows:
        raise ForgeError(f"the samples of {sound} were not found", f"banks {', '.join([*banks, *lost])}")
    base = re.sub(r"[^a-z0-9]+", "_", sound.lower()).strip("_")
    named = [(base if len(rows) == 1 else f"{base}_{n + 1}", s, loop) for n, (_, s, loop) in enumerate(rows)]
    return {"sound": sound, "set": group, "count": len(named), "sounds": _write(named, out, force), "from": banks, "defined_in": f"{where}.dat54.rel",
            **({"not_found": lost} if lost else {}), **({"means": "the game picks one of them, or plays several together: pitch, layers and echo are added while it plays"} if len(named) > 1 else {})}


def _said(h: int) -> str:
    return next((n["name"] for n in vanilla.names(h) if n["kind"] == "sound"), f"hash_{h:08X}")


def _main(folder: Path) -> Path:
    """The main definitions, as the last update left them."""
    name = f"{MAIN}.dat54.rel"
    have = next((p for p in folder.rglob(name)), None) if folder.is_dir() else None
    if not have:
        folder.mkdir(parents=True, exist_ok=True)
        rage.extract_archive(vanilla.folder() / "update" / "update.rpf", folder, f"x64/audio/config/{name}")
        have = next((p for p in folder.rglob(name)), None)
    if not have:
        raise ForgeError("your game has no sound definitions where they belong", "let the launcher repair the game", next="fivemforge doctor")
    return have


def _definition(group: int) -> tuple[str, Definitions | None]:
    """The file that defines a set. Every file is copied out of the archives once for a build of the game."""
    keep = home() / "audio" / f"game-{vanilla.about().get('build', 0)}"
    base = Definitions(_main(keep))
    if group in base.items:
        return MAIN, base
    names = [r["name"] for r in vanilla.search("", "dat54", 500)[0] if r["name"] != MAIN]
    names.sort(key=lambda n: (next(keep.rglob(f"{n}.dat54.rel"), None) is None, n))
    for n in names:
        d = Definitions(_fetch(n, "dat54", keep), base)
        if group in d.items:
            return n, d
    return "", None

