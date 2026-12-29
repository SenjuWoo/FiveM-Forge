"""What `audit` looks for in JavaScript: text from the network or from a player that is executed, and files of others that are written.

    javascript(text, own, hit)      hit(rule, line, detail)

Read by patterns, never run. Names put together from pieces ('ev' + 'al') and byte escapes are put back first, so that they are found like the
plain word; a name that only shows up after that is a finding of its own.
"""
from __future__ import annotations

import re

from .jslite import TOKEN, closing, line_of, strip, strip_comments

LARGEST = 1_500_000  # a bundled page; the simple patterns of audit.py still read it
NETWORK = r"https?|node-fetch|axios|got|request|undici|phin|needle"
REQUIRED = re.compile(rf"\b(?:const|let|var)\s+(\w+)\s*=\s*(?:await\s+)?(?:require|import)\s*\(\s*['\"](?:node:)?(?:{NETWORK})['\"]\s*\)")
IMPORTED = re.compile(rf"\bimport\s+(?:\*\s+as\s+)?(\w+)\s+from\s+['\"](?:node:)?(?:{NETWORK})['\"]")
RUNS = re.compile(r"(?<![\w$.])(?:eval|(?:new\s+)?Function)\s*\(\s*(?!['\"`)])|\b(?:runInThisContext|runInNewContext|runInContext|_compile)\s*\(|\bnew\s+(?:vm\s*\.\s*)?Script\s*\(")
WRITES = re.compile(r"(?<![\w$])(?:appendFile|writeFile)(?:Sync)?\s*\(|\bcreateWriteStream\s*\(|(?<![\w$])SaveResourceFile\s*\(")
CODE_FILE = re.compile(r"\.(?:lua|js|cjs|mjs|html?|cfg)\b", re.I)
PATH_OF = re.compile(r"GetResourcePath\s*\(\s*['\"]([\w\-]+)['\"]\s*\)")
FROM_PLAYER = re.compile(r"(?<![\w$])(?:onNet|addNetEventListener)\s*\(\s*['\"][^'\"\n]+['\"]\s*,\s*(?:async\s+)?(?:function\s*[\w$]*\s*)?\(?\s*([\w$]+(?:\s*,\s*[\w$]+)*)?")
DECLARED = re.compile(r"\b(?:const|let|var)\s+(\w+)\s*=\s*([^;\n]+)")
JOINT = re.compile(r"[ \t]*\+[ \t]*")
ESCAPES = re.compile(r"(?:\\x[0-9a-fA-F]{2}|\\u00[0-9a-fA-F]{2}){3,}")
HIDDEN = re.compile(r"\[\s*['\"](eval|Function|require|execSync|exec|spawn|runInThisContext|appendFileSync|writeFileSync)['\"]\s*\]|\brequire\s*\(\s*['\"](?:node:)?(child_process|vm|https?|fs)['\"]\s*\)")


def plain(text: str) -> str:
    """The text with pieces of strings put together and byte escapes read, on the same lines."""
    text = ESCAPES.sub(lambda m: re.sub(r"\\(?:x|u00)([0-9a-fA-F]{2})", _letter, m[0]), text)
    out, end, last = [], 0, None  # last: where the content of the string before ends in `out`
    for m in TOKEN.finditer(text):
        word = m[0]
        if word[0] not in "'\"":
            last = None
            continue
        between = text[end:m.start()]
        if last == word[0] and JOINT.fullmatch(between):
            out[-1] = out[-1][:-1] + word[1:]
        else:
            out += [between, word]
        end, last = m.end(), word[0]
    return "".join([*out, text[end:]])


def _letter(m) -> str:
    c = chr(int(m[1], 16))
    return c if " " <= c < "\x7f" and c not in "'\"\\`" else m[0]


def _regions(code: str, text: str):
    """(start, end) of every call into the network with its callback, and of what follows an awaited one in the same block."""
    names = {m[1] for rx in (REQUIRED, IMPORTED) for m in rx.finditer(text)}
    call = re.compile(r"(?<![\w$.])(?:(?:" + "|".join([*map(re.escape, names), r"require\s*\([^)]*\)"]) + r")(?:\s*\.\s*(?:get|request|post))?|fetch|PerformHttpRequest)\s*\(")
    for m in call.finditer(code):
        if m[0].startswith("require") and not re.match(rf"require\s*\(\s*['\"](?:node:)?(?:{NETWORK})['\"]\s*\)\s*\.", text[m.start():m.start() + 80]):
            continue
        end = closing(code, m.end() - 1)
        while follow := re.compile(r"\s*\.\s*(?:then|catch|on|finally|json|text)\s*\(").match(code, end + 1):  # fetch(...).then(...)
            end = closing(code, follow.end() - 1)
        if re.search(r"\bawait\s*\(?\s*$", code[max(0, m.start() - 12):m.start()]):
            end = min(end + 800, _block_end(code, end))
        yield m.start(), end


def _block_end(code: str, at: int) -> int:
    depth = 0
    for i in range(at, len(code)):
        depth += (code[i] in "([{") - (code[i] in ")]}")
        if depth < 0:
            return i
    return len(code)


def javascript(source: str, own: str, hit) -> None:
    if len(source) > LARGEST:
        return
    bare = strip_comments(source)
    text = plain(bare)
    code = strip(text)
    if text != bare:
        before = {m[1] or m[2] for m in HIDDEN.finditer(bare)}
        for m in HIDDEN.finditer(text):
            if (m[1] or m[2]) not in before:
                hit("HIDDEN-NAME", line_of(text, m.start()), m[1] or m[2])
                break
    for a, b in _regions(code, text):
        if m := RUNS.search(code, a, b):
            hit("REMOTE-CODE", line_of(text, m.start()), "from an HTTP answer")
        for w in WRITES.finditer(code, a, b):
            target = _target(text, code, w)
            if CODE_FILE.search(target):
                hit("NET-WRITES-CODE", line_of(text, w.start()), target[:80])
                break
    for w in WRITES.finditer(code):
        target = _target(text, code, w)
        others = [n for n in PATH_OF.findall(target) if n != own]
        if w[0].startswith("SaveResourceFile") and (first := re.match(r"\s*['\"]([\w\-]+)['\"]", target)) and first[1] != own:
            others.append(first[1])
        if others and CODE_FILE.search(target):
            hit("WRITES-OTHERS", line_of(text, w.start()), others[0])
            break
    for m in FROM_PLAYER.finditer(code):
        params = [re.escape(p.strip()) for p in (m[1] or "").split(",") if p.strip()]
        if not params:
            continue
        end = closing(code, code.index("(", m.start()))
        one = "(?:" + "|".join(params) + ")"
        if x := re.compile(rf"(?<![\w$.])(?:eval|(?:new\s+)?Function|(?:\w+\.)?runInThisContext)\s*\(\s*{one}\s*\)").search(code, m.end(), end):
            hit("REMOTE-CODE", line_of(text, x.start()), "from an event")
        elif x := re.compile(rf"(?<![\w$.])ExecuteCommand\s*\(\s*{one}\s*\)").search(code, m.end(), end):
            hit("REMOTE-COMMAND", line_of(text, x.start()), "from an event")


def _target(text: str, code: str, call) -> str:
    """The arguments that name the file of a write, with names of this file replaced by what they stand for."""
    end = closing(code, call.end() - 1)
    args, depth, commas = "", 0, 0
    for i in range(call.end(), end):
        depth += (code[i] in "([{") - (code[i] in ")]}")
        if code[i] == "," and depth == 0:
            commas += 1
            if commas == (2 if call[0].startswith("SaveResourceFile") else 1):
                break
        args += text[i]
    known = dict(DECLARED.findall(text))
    for _ in range(3):
        args = re.sub(r"(?<![\w$.'\"/])([A-Za-z_$][\w$]*)(?![\w$'\"(])", lambda m: known.get(m[1], m[1]), args)[:2000]
    return args
