"""What secrets look like. One list for `check`, `package`, `audit` and for everything that prints a server's settings.

`find` knows secrets by their own shape. `named` knows the others: a value that looks random under a name such as key, token or
Authorization. Neither gives the value back, so nobody prints it by accident.
"""
import re

WEBHOOK = re.compile(r"https://(?:\w+\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]{20,}")
SHAPES = [  # what it is, text that has to be there for the pattern to be worth running, pattern
    ("a Discord webhook", "/webhooks/", WEBHOOK),
    ("a Discord bot token", ".", re.compile(r"\b[MNO][A-Za-z\d_-]{23,27}\.[\w-]{6}\.[\w-]{27,}")),
    ("a GitHub token", "gh", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("a GitHub token", "github_pat_", re.compile(r"\bgithub_pat_\w{50,}")),
    ("a Stripe key", "k_live_", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}")),
    ("a database login", "mysql://", re.compile(r"\bmysql://(?!user(?:name)?:pass(?:word)?@)[^\s:'\"/@]+:[^\s@'\"]+@")),
    ("a Cfx.re licence key", "cfxk_", re.compile(r"\bcfxk_[A-Za-z0-9]{10,}_[A-Za-z0-9]+")),
    ("a private key", "PRIVATE KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]
MASKS = [  # looser than the shapes: what is hidden by mistake does no harm
    (re.compile(r"cfxk_[A-Za-z0-9]+_[A-Za-z0-9]+"), "cfxk_***"),
    (re.compile(r"(mysql://[^\s:@/]+:)[^\s\"']+@"), r"\1***@"),  # a password may hold an @ itself
    (re.compile(r"""(?i)(password|pwd)=("[^"\n]*"|'[^'\n]*'|[^;\s"']+)"""), r"\1=***"),
    (re.compile(r"""(?i)((["'])[\w.-]*(?:password|secret|token|api_?key)\2\s*:\s*)(["'])[^"'\n]+\3"""), r"\1\3***\3"),
    (re.compile(r"(?i)\b((?:rcon_password|steam_webapikey|sv_licensekey|sv_tebexsecret)\"?\s+)(?:\"[^\"\n]*\"|[^\s\"]+)"), r"\1***"),
    (re.compile(r"(?i)\b(set[ras]?\s+\"?[\w.:-]*(?:key|passw(?:or)?d|pwd|(?<![A-Za-z\d])pass|token|secret|salt|webhook)\"?\s+)(?:\"[^\"\n]*\"|[^\s\"]+)"), r"\1***"),
    (re.compile(r"""(?i)(authori[sz]ation["']?\s*[:=]\s*["']?(?:(?:bearer|basic|bot|token)\s+)?)[^\s"',}]+"""), r"\1***"),
    (re.compile(r"(?i)(discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/)[\w-]+"), r"\1***"),
    (re.compile(r"\b(gh[pousr]_|github_pat_|[sr]k_live_)\w+"), r"\1***"),
    (re.compile(r"\b[MNO][A-Za-z\d_-]{23,27}\.[\w-]{6}\.[\w-]{27,}"), "***"),
]

ANY = re.compile(r"cfxk_[A-Za-z0-9]+_[A-Za-z0-9]+|mysql://[^\s:@/]+:[^\s@]+@|discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]+|"
                 r"\bgh[pousr]_\w{30,}|\bgithub_pat_\w{50,}|\b[sr]k_live_\w{16,}", re.I)


PERSON = re.compile(r"(?i)\b(?:steam|license2?|discord|fivem|xbl|live|ip):[\da-f][\w.]{5,}")  # identifiers of a player
KEY_NAME = re.compile(r"(?i)api_?key|secret|token|passw(?:or)?d|webhook|authori[sz]ation|credential|"
                      r"(?:private|access|auth|upload|licen[sc]e|signing)_?key")
_KEY = re.compile(r"(?:^|[_\-.:])keys?$|[a-z\d]Keys?$", re.I)  # `key`, `x_key`, `mapKey`: only for values that look random
_MEANT_TO_BE_SEEN = re.compile(r"(?i)public|publish|site_?key|integrity|checksum|hash|locale|label")
_QUOTED = re.compile(r"""(["'`])((?:(?:Bearer|Basic|Token|Key)\s+)?[\w\-/+:.=~|]{16,600})\1""")
_BEFORE = re.compile(r"""([\w-]+)(?:["'`]\s*\]?)?\s*[=:]\s*\(?$""")
_IN_URL = re.compile(r"(?i)[?&]([\w-]*(?:key|token|secret|password))=([\w\-.~]{16,})")
_INVENTED = re.compile(r"(?i)example|your|xxx|change|placeholder|dummy|sample|insert|replace|^https?://|"
                       r"^(?:pk[_.]|AIza)")  # and keys that are made for browsers
_UUID = re.compile(r"(?i)[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}\Z")


def looks_random(value: str) -> bool:
    """32 characters out of a generator, but not a model name, a path, an alphabet or `your_key_here`."""
    value = re.sub(r"^\w+\s+", "", value)
    if _INVENTED.search(value):
        return False
    if _UUID.match(value):
        return True
    for part in re.split(r"[^A-Za-z0-9]+", value):
        kinds = "".join("d" if c.isdigit() else "u" if c.isupper() else "l" for c in part)
        turns, digits = sum(a != b for a, b in zip(kinds, kinds[1:])), kinds.count("d")
        if len(part) < 16 or len(set(part)) < 8 or len(part) - digits < 3:
            continue
        if digits > 2 and turns * 5 >= len(part):
            return True
        lone, runs = len(re.findall("(?<!l)l(?!l)", kinds)), len(re.findall("uu+", kinds))  # words in camelCase have neither
        if len(part) >= 20 and turns * 3 >= len(part) and lone > 1 and runs > 1:
            return True
    return False


def is_key(name: str, value: str) -> bool:
    return bool((KEY_NAME.search(name) or _KEY.search(name)) and not _MEANT_TO_BE_SEEN.search(name) and looks_random(value))


def named(text: str):
    """(name, position) of every value that looks like a key and is called one, in Lua, JavaScript, JSON or a URL."""
    for m in _QUOTED.finditer(text):
        name = _BEFORE.search(text, max(0, m.start() - 90), m.start())
        if name and is_key(name[1], m[2]):
            yield name[1], m.start()
    for m in _IN_URL.finditer(text):
        if is_key(m[1], m[2]):
            yield m[1], m.start(2)


def find(text: str):
    """(what it is, position) of the first secret of each shape."""
    for what, hint, rx in SHAPES:
        if hint in text and (m := rx.search(text)):
            yield what, m.start()


def mask(text: str) -> str:
    """Text safe to print: keys, tokens, database passwords and webhooks removed."""
    for rx, instead in MASKS:
        text = rx.sub(instead, text)
    return text


def hidden(line: str) -> str:
    """A line of a file as it may be printed: as mask(), and without the values that are called a key."""
    line = _QUOTED.sub(lambda m: f"{m[1]}...{m[1]}" if (name := _BEFORE.search(line, max(0, m.start() - 90), m.start())) and is_key(name[1], m[2]) else m[0], line)
    return mask(_IN_URL.sub(lambda m: m[0].replace(m[2], "...") if is_key(m[1], m[2]) else m[0], line))
