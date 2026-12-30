"""Sounds and voices from the models on this computer, through AssetForge: MOSS-SoundEffect for effects, Qwen3-TTS, Dia and Kokoro for voices.

AssetForge owns the models, the graphics card and the checks of a take. The forge asks for the sounds, keeps the best takes, and brings
them into the same shape as everything else here. What was made once is kept under a key of its request and is there at once the next time.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..util import KNOWLEDGE, ForgeError, home, load_json, run_proc, tail, which, write_text
from . import effects, wave

RUNTIMES = {"audio-sfx": "sfx", "audio-voice": "speech"}
# Kokoro has ready voices instead of descriptions: language -> (women, men), the best rated ones of its own list. The first letter is the language.
KOKORO = {"english": ("af_heart af_bella bf_emma", "am_michael am_fenrir am_puck"), "american english": ("af_heart af_bella", "am_michael am_fenrir am_puck"),
          "british english": ("bf_emma bf_isabella", "bm_george bm_fable"), "spanish": ("ef_dora", "em_alex"), "french": ("ff_siwis", "ff_siwis"),
          "hindi": ("hf_alpha hf_beta", "hm_omega hm_psi"), "italian": ("if_sara", "im_nicola"), "portuguese": ("pf_dora", "pm_alex"),
          "japanese": ("jf_alpha jf_gongitsune", "jm_kumo"), "chinese": ("zf_xiaobei zf_xiaoni", "zm_yunjian zm_yunxi")}
WOMAN = re.compile(r"woman\b|\b(?:female|girl|lady|frau|weiblich\w*|mujer|chica)\b", re.I)
MAN = re.compile(r"man\b|\b(?:male|guy|boy|mann|m(?:ä|ae)nnlich\w*|hombre|chico)\b", re.I)
SPEAKERS = {"qwen3-tts": "Qwen3-TTS", "dia": "Dia", "kokoro": "Kokoro"}
LONGEST = 30  # seconds the effect model can do
TAKES = 8  # of one sound in one run


@dataclass(frozen=True)
class Wish:
    """One sound: a prompt for an effect, or words to be spoken. `single`: only its first event is wanted."""
    name: str
    text: str
    seconds: float = 3
    takes: int = 1
    seed: int = 0
    speaker: str = ""  # empty: an effect
    voice: str = ""
    language: str = "English"
    single: bool = False
    deep: bool = False  # what lies below 70 Hz belongs to it
    once: bool = False  # it happens one time: what comes after a silence is the model doing it again

    def asked(self) -> int:
        """Lengths are rounded up, so that sounds share a run: starting the model takes longer than making a sound."""
        return next(q for q in (2, 4, 8, 15, 30) if q >= self.seconds)

    def key(self) -> str:
        parts = [self.text, self.seed, self.speaker, self.voice, self.language] + ([] if self.speaker else [self.asked()])
        return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:20]


def ready_voice(said: str, language: str, seed: int) -> str:
    """A voice of Kokoro for a description. Without a hint the seed chooses, so that two speakers differ."""
    if re.fullmatch(r"[a-z][fm]_[a-z]+", said):
        return said
    women, men = (row.split() for row in KOKORO.get(language.lower(), ("", "")))
    if not women:
        raise ForgeError(f"kokoro does not speak {language}", "it speaks " + ", ".join(k.title() for k in KOKORO))
    fits = women if WOMAN.search(said) else men if MAN.search(said) else women + men
    return fits[seed % len(fits)]


@lru_cache(None)
def prompts() -> dict:
    return load_json(KNOWLEDGE / "data" / "sound_prompts.json")["sounds"]


def _json(out: str) -> dict:
    try:
        return json.loads(out)
    except ValueError:
        return {}


@lru_cache(None)
def ready() -> dict[str, bool]:
    """{"sfx": …, "speech": …}: which models are installed. Empty without AssetForge."""
    exe = which("assetforge")
    if not exe:
        return {}
    r = run_proc([exe, "audio-setup", "--list", "--json"], timeout=60)
    rows = _json(r["stdout"]).get("runtimes") or []
    return {str(x.get("details", {}).get("runtime") or x.get("id", "").removeprefix("audio-")): bool(x.get("available")) for x in rows if isinstance(x, dict)}


def need(kind: str) -> None:
    if ready().get(kind):
        return
    if not which("assetforge"):
        raise ForgeError("no local sound model: AssetForge is not on this computer", "the ready sounds also come from the built-in synthesizer; own words and voices need a model", next="fivemforge audio presets")
    raise ForgeError(f"AssetForge has no {kind} model yet", f"install it with: assetforge audio-setup {kind} (several GB); the ready sounds also come from the built-in synthesizer", next="fivemforge audio presets")


def _folder() -> Path:
    return home() / "audio" / "models"


def _kept(w: Wish) -> list[Path]:
    return sorted((_folder() / "takes").glob(f"{w.key()}_*.wav"))[:w.takes]


def _ask(exe: str, recipe: str, wishes: list[Wish]) -> None:
    """One run of AssetForge for wishes with the same settings; the takes land in the store, the best first."""
    project = _folder()
    project.mkdir(parents=True, exist_ok=True)
    if not (project / "assetforge.json").is_file():
        r = run_proc([exe, "init", str(project), "--json"], timeout=60)
        if r["code"]:
            raise ForgeError("AssetForge could not start a project: " + " ".join(tail(r["stderr"] or r["stdout"], 3)), "assetforge doctor names the fault")
    names = {f"s{i:02}_{w.key()[:8]}": w for i, w in enumerate(wishes)}
    listed = project / "wishes.txt"
    write_text(listed, "".join(f"{n}: {' '.join(w.text.split())}\n" for n, w in names.items()))
    first, takes = wishes[0], max(w.takes for w in wishes)
    argv = [exe, "run", recipe, "--json", "--set", f"takes={min(TAKES, takes + 1)}", "--set", f"seed={first.seed}", "--set", "format=wav", "--set", "channels=1"]
    if recipe == "audio-sfx":
        argv += ["--input", f"prompts={listed}", "--set", f"seconds={first.asked()}"]
    else:
        voice = ready_voice(first.voice, first.language, first.seed) if first.speaker == "kokoro" else first.voice
        argv += ["--input", f"lines={listed}", "--set", f"engine={first.speaker}", "--set", f"language={first.language}"]
        argv += ["--set", f"voice={voice}"] if voice else []
        argv += ["--set", "check=false"] if not any(c.isalpha() for w in wishes for c in re.sub(r"\([^)]*\)", "", w.text)) else []  # a cough has no words to check
    r = run_proc(argv, cwd=project, timeout=1800)
    got = _json(r["stdout"])
    report = next((project / a["path"] for a in (got.get("asset") or {}).get("artifacts") or [] if str(a.get("path", "")).endswith("audio-generation.json")), None)
    if report is None or not report.is_file():
        said = (got.get("error") or {}).get("message") if isinstance(got.get("error"), dict) else ""
        raise ForgeError("the local model made nothing: " + (said or " ".join(tail(r["stderr"] or r["stdout"], 4)) or f"exit {r['code']}"), "another program may fill the graphics card; --engine synth makes the ready sounds without a model")
    store = project / "takes"
    store.mkdir(exist_ok=True)
    for item in load_json(report).get("items") or []:
        w = names.get(item.get("name"))
        if not w:
            continue
        ranked = sorted((t for t in item.get("takes") or [] if Path(t["path"]).is_file()), key=lambda t: (t.get("usable") is False, -float(t.get("score") or 0)))
        for i, t in enumerate(ranked[:max(w.takes, 1)], 1):
            (store / f"{w.key()}_{i}.wav").write_bytes(Path(t["path"]).read_bytes())
            judged = t.get("judged") or {}
            write_text(store / f"{w.key()}_{i}.json", json.dumps({"text": w.text, "judged": judged.get("status") or ("PASS" if t.get("usable") else ""), "detail": judged.get("detail", "")}, ensure_ascii=False))


def clean(s: wave.Sound, deep: bool) -> wave.Sound | None:
    """Without the rumble the models put under everything; None when little else was in it."""
    c = effects.opened(s)
    before = sum(v * v for v in c.x)
    low = 35 if deep else 70
    x = effects.filtered(effects.filtered(c.x, "high", low, c.rate), "high", low, c.rate)
    if not before or sum(v * v for v in x) < before * 0.01:
        return None
    return effects.closed(effects.Clip(c.rate, x))


def once(s: wave.Sound, pause: float = 0.9) -> wave.Sound:
    """The models like to do it again after a silence, or to begin with a breath of nothing: one of them stays, from where it is heard."""
    n = max(1, s.rate // 50)
    level = [sum(v * v for v in s.data[i:i + n]) / n for i in range(0, len(s.data), n)]
    top = max(level, default=0)
    loud = [i for i, v in enumerate(level) if v > top * 0.0016]  # 28 dB below the loudest moment
    if not loud:
        return s
    parts, begin = [], loud[0]
    for a, b in zip(loud, [*loud[1:], len(level) + 10**6]):
        if b - a > pause * 50:
            parts.append((begin, a))
            begin = b
    strong = [sum(level[a:b + 1]) for a, b in parts]
    i = next(i for i, v in enumerate(strong) if v > max(strong) * 0.4)
    after = parts[i + 1][0] if i + 1 < len(parts) else len(level)
    end = next((k for k in range(parts[i][1], after) if level[k] < top * 1e-5), after)
    return wave.Sound(s.rate, s.data[max(0, parts[i][0] - 1) * n:end * n])


def first_event(s: wave.Sound) -> wave.Sound:
    """Only the first blow of a sound: it begins with the blow, so that it can be timed, and ends where it has died away."""
    n = max(1, s.rate // 200)
    level = [max(map(abs, s.data[i:i + n])) for i in range(0, len(s.data), n)]
    top = max(level, default=0)
    start = next((i for i, v in enumerate(level) if v > top * 0.18), 0)
    peak = max(level[start:start + 30] or [top])
    quiet, first = 0, max(0, start - 2) * n
    for i in range(start, len(level)):
        quiet = quiet + 1 if level[i] < peak * 0.035 else 0
        if quiet >= 12:  # 60 ms of silence
            return wave.Sound(s.rate, s.data[first:(i + 1) * n])
    return wave.Sound(s.rate, s.data[first:])


def make(wishes: list[Wish]) -> dict[str, list[tuple[wave.Sound, dict]]]:
    """{name of the wish: [(sound, what is known about it)]}, the best take first."""
    for w in wishes:
        if not w.speaker and not 0.5 <= w.seconds <= LONGEST:
            raise ForgeError(f"{w.name}: {w.seconds:g} seconds", f"the model makes 0.5 to {LONGEST} seconds; a longer background is a loop")
    waiting: dict[tuple, list[Wish]] = {}
    for w in wishes:
        if len(_kept(w)) < w.takes:
            recipe = "audio-voice" if w.speaker else "audio-sfx"
            waiting.setdefault((recipe, w.speaker, w.voice, w.language, 0 if w.speaker else w.asked(), w.seed), []).append(w)
    for (recipe, *_), group in waiting.items():
        need("kokoro" if group[0].speaker == "kokoro" else RUNTIMES[recipe])
        _ask(which("assetforge") or "assetforge", recipe, group)
    out = {}
    for w in wishes:
        rows = []
        for path in _kept(w):
            s = clean(wave.read(path)[0], w.deep)
            if s is None:
                continue
            s = wave.trimmed(s, wave.stats(s))
            long = s.seconds
            s = first_event(s) if w.single else once(s) if w.once else s
            cut = {"cut": f"{long - s.seconds:.1f} s after a silence or before the start, taken for a repeat; --seconds {max(1, round(w.seconds))} keeps them"} if w.once and long - s.seconds > 0.25 else {}
            note = path.with_suffix(".json")
            known = load_json(note) if note.is_file() else {}
            rows.append((s, {"made_by": SPEAKERS.get(w.speaker, "MOSS-SoundEffect") + " on this computer", **({"judged": known["judged"]} if known.get("judged") else {}), **cut}))
        if not rows:
            raise ForgeError(f"the local model made nothing usable for {w.name}", "another --seed, more --takes, other words, or --engine synth for a ready sound")
        out[w.name] = rows
    return out
