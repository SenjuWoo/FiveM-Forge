"""One call of the forge: the words behind `fivemforge`, read by what the command says it takes.

    call = read(command, words)          the values for the handler, as attributes; raises Wrong when something does not fit
    corrected(command, words, wrong)     the same call with the mistake repaired, as an error whose `next` can be run as it stands

argparse is not used: it reads `ui shop --out pics live` in another way on every second version of Python, knows no options of one
action, and its errors name what was wrong, not what is right. Here options stand anywhere, `--out=x` and `--out x` are the same, a
beginning of a long option is enough when only one fits, and -0.5 or -z behind an option is a value.
"""
from __future__ import annotations

import difflib
import re
from pathlib import Path
from types import SimpleNamespace

from .registry import Arg, Command
from .util import ForgeError, shell_word

PROG = "fivemforge"
VALUE = re.compile(r"-(?:[xyz]$|\.?\d)|-$|-.*\s", re.S)     # `--up -y`, `--offset -0.1,0,0`, and text that begins with a dash
# Words people use for an option that is called something else here. Only used when the action has the right one and not the wrong one.
SAME = [("--out", "--output", "--dest", "--destination", "--target", "--dir", "--folder", "--save", "--into", "--in"),
        ("--name", "--model-name", "--title", "--label"), ("--force", "--overwrite", "--replace", "--yes"), ("--limit", "--max", "--count", "--top", "--rows"),
        ("--full", "--all", "--verbose", "--details"), ("--dry-run", "--dryrun", "--simulate", "--check"), ("--filter", "--only", "--grep", "--name"),
        ("--players", "--clients"), ("--seconds", "--time", "--duration"), ("--server", "--path", "--root"), ("--edition", "--game", "--version"),
        ("--size", "--width", "--resolution"), ("--colour", "--color"), ("--framework", "--fw")]
SAME_ACTION = [("new", "create", "make", "build", "add", "generate"), ("info", "show", "inspect", "list", "status", "describe"), ("view", "preview", "picture", "render", "look"),
               ("check", "validate", "verify", "lint", "test"), ("remove", "delete", "uninstall", "clear"), ("edit", "change", "modify", "set", "tune"),
               ("find", "search", "lookup"), ("start", "run", "launch")]
CAREFUL = {"--dry-run", "--check", "--list", "--live", "--test"}    # to leave one of these out would write where only a look was asked for


class Wrong(Exception):
    """What does not fit: `at` is the place in the words, `kind` one of action, foreign, unknown, value, empty, missing, many."""

    def __init__(self, kind: str, message: str, at: int = -1, arg: Arg | None = None, text: str = ""):
        super().__init__(message)
        self.kind, self.at, self.arg, self.text = kind, at, arg, text


def _is_option(word: str) -> bool:
    return word.startswith("-") and not VALUE.match(word)


def _find(args: list[Arg], name: str) -> Arg | None:
    """The option with this name, or the only one that begins like it."""
    exact = next((x for x in args if name in x.names), None)
    if exact or len(name) < 4 or not name.startswith("--"):
        return exact
    near = [x for x in args if x.option and any(n.startswith(name) for n in x.names)]
    return near[0] if len(near) == 1 else None


def action_of(c: Command, words: list[str]) -> tuple[int, str]:
    """(place, word) of the action; (-1, "") when the call names none."""
    i = 0
    while i < len(words):
        if words[i] == "--":
            break
        if not _is_option(words[i]):
            return i, words[i]
        name, eq, _ = words[i].partition("=")
        x = _find(c.args, name)
        i += 1
        if x and not eq and not x.flag:
            while i < len(words) and x.nargs == "+" and not _is_option(words[i]) and words[i] not in c.actions:
                i += 1
            i += 0 if x.nargs == "+" else x.nargs if isinstance(x.nargs, int) else 1
    return -1, ""


def _convert(x: Arg, text: str, at: int):
    kind = x.options.get("type")
    name = x.names[0] if x.option else x.value
    try:
        value = kind(text) if kind else text
    except (TypeError, ValueError):
        what = {int: "a whole number", float: "a number"}.get(kind, x.value)
        raise Wrong("value", f"{name} needs {what}, not {text!r}", at, x, text) from None
    choices = x.options.get("choices")
    if choices and value not in choices:
        raise Wrong("value", f"{name} knows no {text!r}: choose from {', '.join(map(str, choices))}", at, x, text)
    return value


def _spread(args: list[Arg], count: int) -> list[int]:
    """How many of `count` words each positional gets: from left to right as many as it can take while the others keep what they need."""
    low = [0 if x.nargs in ("?", "*") else 1 if x.nargs == "+" else x.nargs for x in args]
    out = []
    for i, x in enumerate(args):
        rest = count - sum(out) - sum(low[i + 1:])
        out.append(max(low[i], rest if x.nargs in ("*", "+") else min(rest, 1 if x.nargs == "?" else x.nargs)))
    return out


def read(c: Command, words: list[str]) -> SimpleNamespace:
    """The values of a call. Every argument of the command is there: one that belongs to another action has its default."""
    got = SimpleNamespace(**{x.dest: x.default for x in c.args})
    loose: list[tuple[int, str]] = []
    where, action = action_of(c, words) if c.lead else (-1, "")
    if c.lead:
        if where >= 0 and action not in c.actions and not c.open:
            raise Wrong("action", f"{c.name} has no action {action!r}: choose from {', '.join(c.actions)}", where, c.lead, action)
        if where < 0 and c.lead.required:
            raise Wrong("missing", f"{c.name} needs an action: {', '.join(c.actions)}", arg=c.lead)
        action = action if action in c.actions else ""
    mine = c.scoped(action or None)
    seen, i, plain = set(), 0, False
    while i < len(words):
        word, at = words[i], i
        i += 1
        if word == "--" and not plain:
            plain = True
            continue
        if plain or not _is_option(word):
            loose.append((at, word))
            continue
        name, eq, given = word.partition("=")
        x = _find(mine, name)
        if not x or name not in x.names and any(name in other.names for other in c.args):     # an option of another action is no short form
            raise _no_option(c, action, name, at)
        seen.add(x.dest)
        if x.flag:
            if eq:
                raise Wrong("value", f"{x.names[0]} takes no value", at, x, given)
            setattr(got, x.dest, True)
            continue
        value, i = _values(x, [(at, given)] if eq else [], words, i, at)
        setattr(got, x.dest, [*getattr(got, x.dest), value] if x.repeats and getattr(got, x.dest) else [value] if x.repeats else value)
    if where >= 0 and c.lead:      # first of all words
        loose.pop(0)
        setattr(got, c.lead.dest, words[where])
    _loose(c, action, [x for x in mine if not x.option], loose, got)
    for x in mine:
        if x.option and x.required and x.dest not in seen:
            raise Wrong("missing", f"{c.name}{f' {action}' if action else ''} needs {x.names[0]} {x.value}: {c.about(x, action)}", arg=x)
        _refuse_empty(x, getattr(got, x.dest))
    return got


def _no_option(c: Command, action: str, name: str, at: int) -> Wrong:
    other = _find(c.args, name)
    if other:
        return Wrong("foreign", f"{other.names[0]} does nothing with `{c.name} {action}`, it belongs to {', '.join(c.belongs(other))}", at, other, name)
    return Wrong("unknown", f"{c.name}{f' {action}' if action else ''} has no option {name}", at, text=name)


def _values(x: Arg, values: list[tuple[int, str]], words: list[str], i: int, at: int) -> tuple[object, int]:
    """(what the option at `at` was given, where the words go on)."""
    most = 1 if x.nargs == "?" else 10 ** 6 if x.nargs in ("+", "*") else x.nargs
    while len(values) < most and i < len(words) and words[i] != "--" and not _is_option(words[i]):
        values.append((i, words[i]))
        i += 1
    if not values and x.nargs != "*" or isinstance(x.nargs, int) and len(values) < x.nargs:
        raise Wrong("missing", f"{x.names[0]} needs {x.value}" + (f": {x.nargs} values" if x.nargs not in (1, "+") else ""), at, x)
    done = [_convert(x, text, k) for k, text in values]
    return (done[0] if x.nargs in (1, "?") else done), i


def _loose(c: Command, action: str, args: list[Arg], words: list[tuple[int, str]], got: SimpleNamespace) -> None:
    """The words that belong to no option go to the positionals."""
    name = f"{c.name} {action}".strip()
    spread = _spread(args, len(words))
    for x, n in zip(args, spread, strict=True):
        part, words = words[:n], words[n:]
        if len(part) < n:
            raise Wrong("missing", f"{name} needs {x.value}: {c.about(x, action)}", arg=x)
        done = [_convert(x, text, at) for at, text in part]
        if x.nargs in ("*", "+") or isinstance(x.nargs, int) and x.nargs > 1:
            setattr(got, x.dest, done or x.default)
        elif done:
            setattr(got, x.dest, done[0])
    if words:
        raise Wrong("many", f"{name} does not know what to do with {' '.join(w for _, w in words)[:200]!r}", words[0][0])


def _refuse_empty(x: Arg, value) -> None:
    """An empty path would silently mean the current folder, and a variable that is not set must not read or write there."""
    if x.option and x.options.get("metavar") not in ("PATH", "DIR", "FILE", "FOLDER"):
        return
    if any(isinstance(v, str) and not v.strip() for v in (value if isinstance(value, list) else [value])) and value != x.default:
        raise Wrong("empty", f"{x.names[0]} is empty: a variable that is not set? The current folder is .", arg=x)


# ---- the closest right call -----------------------------------------------------------------------------

def line(c: Command, words: list[str]) -> str:
    return " ".join([PROG, c.name, *(shell_word(w) for w in words)])


def page(c: Command | None, action: str = "") -> str:
    return " ".join(w for w in (PROG, "capabilities", c.name if c else "", action) if w)


def usage(c: Command, action: str = "") -> str:
    """fivemforge minimap tiles PATH --out PATH [options]"""
    words, more = [PROG, c.name, *([action] if action else ["<action>"] if c.lead and c.lead.required else [])], False
    for x in c.scoped(action or None):
        if not x.option:
            many = " ..." if x.nargs in ("*", "+") else ""
            words.append(f"<{x.value}{many}>" if x.required else f"[{x.value}{many}]")
        elif x.required:
            words.append(f"{x.names[0]} <{x.value}>")
        else:
            more = True
    return " ".join([*words, *(["[options]"] if more else [])])


def _same(groups: list[tuple], word: str, known: list[str]) -> str | None:
    """A word of `known` that means the same."""
    return next((w for g in groups if word in g for w in g if w != word and w in known), None)


def _nearest(word: str, known: list[str], groups: list[tuple]) -> str | None:
    low = word.lower().replace("_", "-")
    if low in known:
        return low
    swapped = next((w for w in known if len(w) > 2 and w != low and sorted(w) == sorted(low)), None)   # nwe
    close = difflib.get_close_matches(low, known, 1, 0.75 if len(low) < 6 else 0.7)
    return swapped or (close[0] if close else _same(groups, low, known))


def _length(x: Arg | None, words: list[str], at: int) -> int:
    """How many words an option takes away with it: itself and its value."""
    if "=" in words[at] or x and x.flag:
        return 1
    n = 1 if not x or not isinstance(x.nargs, int) else x.nargs
    k = at + 1
    while k < len(words) and k <= at + n and not _is_option(words[k]):
        k += 1
    return k - at


def _repair(c: Command, words: list[str], wrong: Wrong) -> tuple[list[str], str] | None:
    """The words with one mistake repaired, and what was changed. None when it would be a guess."""
    at, x = wrong.at, wrong.arg
    if wrong.kind == "action":
        close = _nearest(wrong.text, c.actions, SAME_ACTION)
        return ([*words[:at], close, *words[at + 1:]], f"{wrong.text} -> {close}") if close else None
    if wrong.kind in ("foreign", "unknown"):
        mine = c.scoped(action_of(c, words)[1] if c.lead else None)
        names = [n for a in mine if a.option for n in a.names]
        close = _nearest(wrong.text, names, SAME)
        _, eq, given = words[at].partition("=")
        takes = _length(x, words, at)
        if close and (new := _find(mine, close)) and not (wrong.kind == "foreign" and x and x.flag != new.flag):
            behind = words[at + 1:]
            if new.flag and (eq or takes > 1 and given.lower() not in ("", "true")):
                return None
            return [*words[:at], close + eq + given, *behind], f"{wrong.text} -> {close}"
        if wrong.kind == "foreign" and x and x.names[0] not in CAREFUL:
            return [*words[:at], *words[at + takes:]], f"{x.names[0]} left out"
        return None
    if wrong.kind == "value" and x:
        choices = [str(v) for v in x.options.get("choices") or ()]
        new = _nearest(wrong.text, choices, []) if choices else None
        if not choices and x.options.get("type") in (int, float) and (m := re.fullmatch(r"(-?\d+(?:[.,]\d+)?)\s*(?:px|k?m|cm|s|sec|seconds|km/?h|deg|°|%|x)?", wrong.text)):
            new = m[1].replace(",", ".")
        if x.flag and wrong.text.lower() in ("true", "1", "yes"):
            return [*words[:at], x.names[0], *words[at + 1:]], f"{x.names[0]} takes no value"
        if new is None or new == wrong.text:
            return None
        head = words[at].partition("=")[0] + "=" if _is_option(words[at]) else ""
        return [*words[:at], head + new, *words[at + 1:]], f"{wrong.text} -> {new}"
    if wrong.kind == "many":    # a path with a space that lost its quotes
        for start in range(max(0, at - 8), at):
            for end in range(len(words), at, -1):
                whole = " ".join(words[start:end])
                if not any(_is_option(w) for w in words[start:end]) and Path(whole).exists():
                    return [*words[:start], whole, *words[end:]], "quotes around the path"
    return None


def corrected(c: Command, words: list[str], wrong: Wrong) -> ForgeError:
    """The error for a call that does not fit. `next` is the call as it was probably meant, when every mistake in it can be repaired
    without a guess; otherwise the page that shows what the action takes."""
    now, changed, problem = list(words), [], wrong
    for _ in range(6):
        better = _repair(c, now, problem)
        if not better:
            break
        now, what = better
        changed.append(what)
        try:
            read(c, now)
        except Wrong as e:
            problem = e
            continue
        return ForgeError(f"usage: {wrong}", f"meant: {line(c, now)}", next=line(c, now), changed=changed)
    word = action_of(c, words)[1] if c.lead else ""
    action = word if word in c.actions else ""
    extra = {}
    if wrong.kind == "unknown":
        extra["options"] = [x.names[0] for x in c.scoped(action or None) if x.option]
    return ForgeError(f"usage: {wrong}", usage(c, action), next=page(c, action), **extra)


def unknown_command(name: str, words: list[str], index: dict[str, dict]) -> ForgeError:
    """There is no such command. The closest one with the same words, the commands that have an action of this name, or the way through plan."""
    if name.startswith("-"):    # `fivemforge --full doctor`
        first = next((i for i, w in enumerate(words) if w in index), None)
        call = " ".join([PROG, *([words[first], *words[:first], name, *words[first + 1:]] if first is not None else ["capabilities"])])
        return ForgeError(f"usage: the command comes first, then {name}", call, next=call)
    low = name.lower().replace("_", "-")
    behind = " ".join(shell_word(w) for w in words)
    if words and words[0] in index and low in {row["group"] for row in index.values()}:     # `code check lottery`: the heading of the list, read as a word
        call = f"{PROG} {behind}"
        return ForgeError(f"usage: {low!r} is only the heading over some commands", f"meant: {call}", next=call, changed=[f"{name} -> nothing"])
    from .route import cards
    if any(it["id"] == low for it in cards.wishes()):
        call = f"{PROG} plan --route {low} {behind}".strip()
        return ForgeError(f"usage: {low} is a way of plan, not a command", f"its steps: {call}", next=call)
    close = next((n for n in index if n == low), None) or next(iter(difflib.get_close_matches(low, list(index), 1, 0.7)), None)
    if close:
        call = f"{PROG} {close} {behind}".strip()
        return ForgeError(f"usage: there is no command {name!r}", f"meant: {call}", next=call, changed=[f"{name} -> {close}"])
    owners = [n for n, row in index.items() if low in row["actions"]]
    if len(owners) == 1 and len(words) < 3:
        call = f"{PROG} {owners[0]} {low} {behind}".strip()
        return ForgeError(f"usage: {low} is an action of {owners[0]}", f"meant: {call}", next=call, changed=[f"{name} -> {owners[0]} {low}"])
    wish = f"{PROG} plan {shell_word(' '.join([name, *words]))}"
    if owners and len(words) < 3:   # more words are a wish, and that is what plan is for
        return ForgeError(f"usage: {low} is an action of {len(owners)} commands: {', '.join(owners)}", "say which one", next=wish,
                          choose=[f"{PROG} {n} {low} {behind}".strip() for n in owners[:6]])
    return ForgeError(f"usage: there is no command {name!r}", "plan finds the command for what you want, in your own words", next=wish)
