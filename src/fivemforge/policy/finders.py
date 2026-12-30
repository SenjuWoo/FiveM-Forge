"""What the files of a resource say about a rule of the platform. One function per subject; each gets a `Texts` and yields findings.

A finding is (topic of the table platform-rules, sure, file, line, what was found, note). sure: "likely" = the words and the code around
them fit the rule, "look" = only a person can tell. Nothing here is certain, and nothing here blocks.
"""
from __future__ import annotations

import re
import time
from collections import Counter
from collections.abc import Iterator
from functools import cached_property, lru_cache
from pathlib import Path

from ..resources import Resource
from ..util import PKG, load_json, read_text

CODE = {".lua", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte", ".cs"}
PROSE = {".md", ".txt"}
MARKUP = {".html", ".htm", ".meta", ".xml"}
DATA = {".json", ".sql", ".cfg", ".yml", ".yaml"}
SKIP = re.compile(r"(^|/)(node_modules|\.git|tests?|locales?/(?!en)|types)/|\.min\.|(^|/)(package-lock|pnpm-lock|yarn\.lock|license|changelog)", re.I)
MOST = 700_000                                  # bytes; what is larger is a bundle or a table of numbers
QUOTED = re.compile(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'|`([^`\n]*)`')
BETWEEN = re.compile(r">([^<>{}]{2,})<")
SOUND = {".mp3", ".ogg", ".wav", ".m4a", ".flac", ".opus", ".aac"}

Finding = tuple[str, str, str, int, str, str]


@lru_cache(1)
def words() -> dict:
    return load_json(PKG / "knowledge" / "policy_words.json")


def _names(rows: list[str]) -> str:
    return "|".join(re.escape(w).replace(r"\ ", r"[ _-]?") for w in sorted(rows, key=len, reverse=True))


@lru_cache(None)
def named(group: str, cased: bool = True) -> re.Pattern:
    return re.compile(rf"(?<![\w.@/-])(?:{_names(words()[group])})(?![\w/])", 0 if cased else re.I)


class Texts:
    """The readable files of one resource, cut into what a person would see or what the code calls."""

    def __init__(self, res: Resource, until: float = 0):
        self.res = res
        self.locked: list[str] = []
        self.until = until                      # texture files are opened up to this moment of time.monotonic(); 0 = all of them
        self.unread = 0

    @cached_property
    def files(self) -> dict[str, str]:
        out = {}
        for f in self.res.files:
            p = self.res.path / f
            if p.suffix.lower() not in CODE | PROSE | MARKUP | DATA or SKIP.search(f):
                continue
            with open(p, "rb") as h:
                if h.read(4) == b"FXAP":
                    self.locked.append(f)
                    continue
            if p.stat().st_size <= MOST:
                out[f] = read_text(p)
        return out

    @cached_property
    def said(self) -> list[tuple[str, int, str]]:
        """(file, line, text) of everything in quotes, between tags or in a readme."""
        out = []
        for f, text in self.files.items():
            kind = Path(f).suffix.lower()
            for i, line in enumerate(text.split("\n"), 1):
                if len(line) > 20_000:
                    continue
                if kind in PROSE:
                    if line.strip():
                        out.append((f, i, line.strip()))
                    continue
                if kind == ".lua" and line.lstrip().startswith("--"):
                    continue
                out += [(f, i, next(g for g in m.groups() if g is not None)) for m in QUOTED.finditer(line)]
                if kind in MARKUP:
                    out += [(f, i, m[1].strip()) for m in BETWEEN.finditer(line)]
        return [x for x in out if x[2]]

    @cached_property
    def code(self) -> list[tuple[str, int, str]]:
        """(file, line, line without its comment) of the scripts."""
        out = []
        for f, text in self.files.items():
            if Path(f).suffix.lower() in CODE and not f.startswith("stream/"):
                out += [(f, i, re.sub(r"(?<!:)//.*$|--.*$", "", line)[:2000]) for i, line in enumerate(text.split("\n"), 1)]
        return out

    def any(self, pattern: re.Pattern) -> bool:
        return any(pattern.search(t) for f, t in self.files.items() if Path(f).suffix.lower() in CODE)


# ---- money ------------------------------------------------------------------------------------------------------------------

BOX = re.compile(r"(?i)loot[ _-]?(?:box|crate|case)|mystery[ _-]?(?:box|crate)|gacha|lucky[ _-]?(?:wheel|box|crate|spin)|case[ _-]?opening"
                 r"|(?:weapon|skin|car|vehicle|vip)[ _-]?(?:case|crate)s?\b.{0,25}(?:open|spin|unbox)|unbox(?:ing)?\b|scratch[ _-]?(?:card|ticket|off)"
                 r"|\b(?:lottery|lotto|raffle|sweepstakes?)|wheel[ _-]?of[ _-]?(?:fortune|luck)")
CASINO = re.compile(r"(?i)\b(?:slot[ _-]?machines?|roulette|blackjack|baccarat|video[ _-]?poker|casino[ _-]?(?:chips?|games?))")
TAKES = re.compile(r"(?i)remove(?:Account)?Money|remove(?:Inventory)?Item|\.Remove\(|chargeMoney|Functions\.RemoveMoney")
GIVES = re.compile(r"(?i)\badd(?:Account)?Money|Functions\.AddMoney|AddMoney\(|SetMoney\(")
STORE = re.compile(r"(?i)tebex|buycraft|donat(?:ion|e|or)|purchase_?id|transaction_?id|\bvip[ _-]?(?:pack|shop|coins?)")
SOLD = re.compile(r"(?i)(?:[$€£]\s?\d[\d.,]*\s?(?:k|m|mio|million)?|\b\d[\d.,]*\s?(?:k|m|mio|million))\s*(?:of\s+)?(?:in[ -]?game|ig|ingame|bank|dirty|clean)\s*(?:cash|money|dollars?|currency)"
                  r"|(?:buy|purchase|kaufen|comprar)\s+(?:in[ -]?game\s+)(?:cash|money|currency|geld|dinero)")
PAY = re.compile(r"(?i)\b(?:paypal\.(?:me|com)/|ko-fi\.com/|buymeacoffee\.com/|patreon\.com/|boosty\.to/|cash\.app/|donationalerts\.com/|streamlabs\.com/\S*tip|checkout\.stripe\.com|buy\.stripe\.com|sellix\.io|shoppy\.gg|selly\.\w+/|gumroad\.com)")
COIN = re.compile(r"(?i)\b(?:bitcoins?|btc|ethereum|litecoin|dogecoin|solana|memecoins?|nfts?|crypto[ _-]?(?:currency|currencies|coins?|wallet|mining|miner)?)\b")
SPONSOR = re.compile(r"(?i)\bsponsor(?:ed|s)?\s+by\b|\bour\s+sponsors?\b|\b(?:use|with)\s+(?:the\s+)?(?:code|coupon)\s+[\"'“]?\w+[\"'”]?\s+(?:for|to\s+get|at)\b.{0,20}(?:%|off|discount)|\baffiliate\s+link")


def money(t: Texts) -> Iterator[Finding]:
    takes, draws = t.any(TAKES), t.any(re.compile(r"math\.random|Math\.random|lib\.math\.random"))
    for topic, pattern in (("chance", BOX), ("chance", CASINO)):
        for f, i, line in [*t.code, *((f, i, s) for f, i, s in t.said if Path(f).suffix.lower() not in CODE)]:
            m = pattern.search(line)
            if not m or pattern is CASINO and (f.endswith(".meta") or "tattoo" in f.lower()):
                continue
            if pattern is BOX:
                sure = "likely" if takes and draws else "look"
                note = "it costs something and the result is drawn" if sure == "likely" else "is it paid for, and is the result drawn?"
            else:
                sure, note = "look", "played for the money of the game the wording fits as well; the author of such a slot machine reported a refused release (forum.cfx.re/t/5435929)"
            yield topic, sure, f, i, m[0], note
    gives = {f for f, _, line in t.code if GIVES.search(line)}
    for f, i, line in t.code:
        m = STORE.search(line)
        if m and f in gives and f.endswith((".lua", ".js", ".ts")):
            yield "currency", "likely", f, i, m[0], "the file takes orders of a shop and hands out money"
    for f, i, text in t.said:
        for topic, pattern, sure, note in (("currency", SOLD, "likely", "reads like an offer of money of the game"),
                                           ("shop", PAY, "look", "a way to pay that is not the approved shop; fine for the author of a free script, not for selling"),
                                           ("crypto", COIN, "look", "an invented coin inside the game is another thing than a real one: rename it so that nobody mixes them up"),
                                           ("adverts", SPONSOR, "look", "outside promotion")):
            m = pattern.search(text)
            if m and not (text in ("crypto", "node:crypto") and f.endswith((".js", ".ts", ".mjs"))):
                yield topic, sure, f, i, m[0], note


# ---- names of others --------------------------------------------------------------------------------------------------------

TITLES = re.compile(r"(?i)\bgta[ _-]?(?:vi|6|iv|4|sa)\b|\bgta[ _-]?san[ _-]?andreas|\bred[ _-]?dead|\brdr[ _-]?2|\bleonida\b|\bmax[ _-]?payne|\bl\.?a\.?[ _-]noire")
ADULT = re.compile(r"(?i)\bporn(?:o|ography|hub)?\b|\bnsfw\b|\bonlyfans\b|\bhentai\b|\bnude(?:s|[ _-]?mod)?\b")
AI = re.compile(r"(?i)api\.openai\.com|api\.anthropic\.com|generativelanguage\.googleapis\.com|api\.mistral\.ai|api\.groq\.com|openrouter\.ai|api\.elevenlabs\.io|api\.x\.ai|api\.deepseek\.com|api\.together\.xyz|api\.replicate\.com")
LEAK = re.compile(r"(?i)\b(?:leaked|cracked|nulled|decrypted|deobfuscated|de-?escrowed)\s+(?:by|from)\b|\bde-?escrow(?:ed)?\b|\bescrow\s+(?:removed|bypass)")
GROUPS = (("cars", "a real maker of cars"), ("clothes", "a real fashion or watch brand"), ("goods", "a real brand"), ("guns", "a real maker of weapons"),
          ("agencies", "a real authority; the game has its own (LSPD, FIB, SAHP)"))


def names(t: Texts) -> Iterator[Finding]:
    listed = re.compile(r"(?i)vehicles?\.lua|(?:vehicles|carvariations|carcols)\.meta|names?\.lua|vehicle_names|items?\.lua|shops?\.lua|config[\w-]*\.lua")
    bans = Counter((f, i) for f, i, text in t.said if ADULT.search(text))  # a line full of such words is a list of what is forbidden
    for f, i, text in t.said:
        if len(text) > 400 and not f.lower().endswith((".md", ".txt")) or re.match(r"(?:https?:)?//", text):
            continue
        for group, note in GROUPS:
            m = named(group).search(text)
            if m:
                yield "brands", "likely" if listed.search(f) else "look", f, i, m[0], note
        for topic, pattern, note in (("armed", named("armed"), "a real armed organisation: the rule is about conflict roleplay and military simulation"),
                                     ("titles", TITLES, "another game of Rockstar: a name alone is fine, its assets are not"),
                                     ("adult", ADULT, "what is shown there?")):
            m = pattern.search(text)
            if m and not (topic == "adult" and bans[f, i] > 2):
                yield topic, "look", f, i, m[0], note
        m = AI.search(text)
        if m:
            yield "ai", "look", f, i, m[0], "sends text to a generative AI service; not settled by Cfx.re"
        m = LEAK.search(text)
        if m:
            yield "escrow", "likely", f, i, m[0], "says itself that its protection was taken off"


def _car(stem: str) -> str | None:
    plain = re.sub(r"[^a-z]", "", stem.lower())
    return next((w for w in words()["car_prefix"] if plain.startswith(w)), None)


def streamed(t: Texts) -> Iterator[Finding]:
    """Names of models, and of the pictures inside texture files."""
    from ..clothing import rsc

    for f in t.res.files:
        low = f.lower()
        if not low.endswith((".yft", ".ydr", ".ydd", ".ytd")):
            continue
        stem = Path(f).stem
        spaced = re.sub(r"[_\W]+", " ", stem)
        hit = next((m[0] for g in ("clothes", "goods") if (m := named(g, False).search(spaced))), None) or low.endswith(".yft") and _car(stem)
        if hit:
            yield "brands", "likely", f, 0, stem, "the name of the file is a real brand; look at badges, lettering and logos too"
        if TITLES.search(spaced):
            yield "titles", "look", f, 0, stem, "the name of the file is another game"
        if low.endswith(".ytd"):
            if t.until and time.monotonic() > t.until:
                t.unread += 1
                continue
            try:
                inside = [x.name for x in rsc.textures(t.res.path / f)]
            except Exception:  # noqa: BLE001 - escrowed, of the other edition or broken: `asset check` is there for that
                continue
            for n in inside:
                m = next((m for g in ("cars", "clothes", "goods", "agencies") if (m := named(g, False).search(re.sub(r"[_\W\d]+", " ", n)))), None)
                if m:
                    yield "brands", "likely", f, 0, n, "a picture in this texture file is named after a real brand"


# ---- sound -------------------------------------------------------------------------------------------------------------------

WEB = re.compile(r"(?i)(?:youtube\.com/(?:watch\?v=\w|embed/\w|live)|youtu\.be/\w|soundcloud\.com/(?!oembed)\w|open\.spotify\.com|deezer\.com|https?://\S+\.(?:pls|m3u8?|aac|mp3|ogg)(?:\?|$)|streamtheworld|ilovemusic\.de|icecast|shoutcast)")
SPEECH = re.compile(r"(?i)^(?:[asgu]_[mf]_[ymo]_\w+|(?:michael|franklin|trevor|lamar|lester)_\w+|\w+_(?:full|mini)_\d\d)\.awc$")


def _tag(raw: bytes) -> str:
    """Artist and title of an .mp3, .ogg or .m4a, as far as they stand in its head."""
    def text(b: bytes) -> str:
        if b[:1] == b"\x01":
            return b[1:].decode("utf-16", "ignore")
        return b[1:].decode("utf-8" if b[:1] == b"\x03" else "latin-1", "ignore")
    found = {}
    if raw[:3] == b"ID3":
        for key, name in ((b"TPE1", "artist"), (b"TIT2", "title")):
            i = raw.find(key)
            if i > 0:
                size = int.from_bytes(raw[i + 4:i + 8], "big")
                found[name] = text(raw[i + 10:i + 10 + min(size, 200)])
    for name in ("artist", "title"):
        m = re.search(rb"(?i)" + name.encode() + rb"=([^\x00-\x1f]{1,120})", raw)
        if m and name not in found:
            found[name] = m[1].decode("utf-8", "ignore")
    return " - ".join(re.sub(r"[\x00-\x1f]+", "", found[k]).strip() for k in ("artist", "title") if found.get(k)).strip(" -")


def sound(t: Texts) -> Iterator[Finding]:
    for f in t.res.files:
        p = Path(f)
        if p.suffix.lower() in SOUND:
            path = t.res.path / f
            with open(path, "rb") as h:
                tag = _tag(h.read(65536))
            if " - " in tag:
                yield "music", "likely", f, 0, tag[:90], "the file names an artist: is there a permission for it?"
            elif re.search(r"\w[\w .']+ - \w", p.stem):
                yield "music", "likely", f, 0, p.stem[:90], "named like a song with its artist"
            elif path.stat().st_size > 900_000 and p.suffix.lower() != ".wav" or path.stat().st_size > 8_000_000:
                yield "music", "look", f, 0, f"{path.stat().st_size / 1e6:.1f} MB", "long enough for a song: who made it?"
        elif SPEECH.match(p.name):
            yield "voices", "likely", f, 0, p.name, "has the name of a voice of the game"
    for f, i, text in t.said:
        m = WEB.search(text)
        if m:
            yield "music", "look", f, i, text[:90], "plays from the web: the rule asks for the rights, whoever sends it"


ALL = (money, names, streamed, sound)
