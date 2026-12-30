"""Small change-impact maps. Index literal interfaces in memory, never bodies or argument values.

Scanning full ASTs for every resource is expensive. Recognise a narrow set of calls outside comments
and strings, retaining locations, provider names and destination sides for candidate matching.
"""
from __future__ import annotations

import fnmatch
import os
import re
import shlex
import stat
from collections import Counter, defaultdict
from pathlib import Path

from . import jslite, leaks, luaparse
from .resources import MANIFESTS, find_resources, glob_regex, is_glob, locate
from .util import ForgeError, clip, fitting, read_text

KINDS = ("event", "callback", "export", "nui", "command", "dependency")
_APIS = {
    ("event", "define"): "RegisterNetEvent RegisterServerEvent AddEventHandler AddDirectEventHandler onNet on",
    ("event", "call"): "TriggerEvent TriggerServerEvent TriggerClientEvent TriggerLatentServerEvent TriggerLatentClientEvent emit emitNet",
    ("callback", "define"): "lib.callback.register RegisterServerCallback RegisterClientCallback CreateCallback CreateClientCallback "
                            "Callback.Register onServerCallback onClientCallback",
    ("callback", "call"): "lib.callback.await lib.callback TriggerServerCallback TriggerClientCallback TriggerCallback "
                          "Callback.Await Callback.Trigger triggerServerCallback triggerClientCallback AwaitServerCallback AwaitClientCallback",
    ("command", "define"): "RegisterCommand lib.addCommand Commands.Add",
    ("command", "call"): "ExecuteCommand",
    ("export", "define"): "exports",
    ("nui", "define"): "RegisterNUICallback RegisterNuiCallback RegisterNuiCallbackType",
}
_API = {name: pair for pair, names in _APIS.items() for name in names.split()}
_NAME = r"[\w.:+/-]{1,160}"
_CALL = re.compile(
    rf"""\b(?:(?P<api>{'|'.join(map(re.escape, _API))})(?:\s*(?P<paren>\()\s*|\s*(?=['"]))(?P<q>['"`])(?P<name>{_NAME})(?P<args>[ ][^'"`\n]*)?(?P=q)(?(paren)\s*(?=[,)]))
        |exports\s*(?:\.\s*(?P<dot>[\w]+)|\[\s*['"](?P<bracket>[\w.-]+)['"]\s*\])\s*
            (?:[.:]\s*(?P<method>[\w]+)|\[\s*['"](?P<key>[\w.-]+)['"]\s*\])\s*(?=[({{'"]))""", re.VERBOSE,
)
_LUA = re.compile(r"""--\[(=*)\[.*?\]\1\]|--[^\n]*|\[(=*)\[.*?\]\2\]|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`[^`\n]*`""", re.DOTALL)
_HINT = re.compile(r"\b(?:exports|Register\w*|Add\w*Handler|Trigger\w*|ExecuteCommand|Callback|lib|Commands|Create\w*Callback|"
                   r"Await\w*Callback|emitNet|onNet|on|emit|fetch(?:Nui|NUI)?|post(?:Nui|NUI)?|(?:on|trigger)(?:Client|Server)Callback)\b")
_ALIAS_DECL = re.compile(r"\blocal\s+[A-Za-z_][\w]*(?:\s*<[^>\n]*>)?\s*=\s*([A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*)*)")


_WRAPPER = re.compile(r"\b(?:function\s+([\w$]+)|(?:const|let|var)\s+([\w$]+)\s*=\s*(?:async\s+)?(?:function\s*)?)"
                      r"\s*\(\s*([\w$]+)\s*(?::\s*string\s*)?(?=[,)])")
_HOST = re.compile(
    r"""\b(?:const|let|var)\s+([\w$]+)\s*(?::\s*string\s*)?=\s*
        (?:(typeof\s+(?:window\.)?GetParentResourceName\s*===?\s*(['"])function\3\s*\?\s*))?
        (?:window\.)?GetParentResourceName\s*\(\s*\)(?(2)\s*:\s*(['"\x60])[\w.-]+\4)[ \t]*(?=;|\r?$)""", re.MULTILINE | re.VERBOSE)
_PARENT = r"GetParentResourceName\s*\(\s*\)|[\w$]+"
_FORWARD = re.compile(
    rf"""(?<![\w$.])(?:window\.)?fetch\s*\(\s*
        (?:`https://\$\{{\s*({_PARENT})\s*\}}/\$\{{\s*([\w$]+)\s*\}}`
          |["']https://["']\s*\+\s*({_PARENT})\s*\+\s*['"]/['"]\s*\+\s*([\w$]+))\s*(?=[,)])""", re.VERBOSE)
_FETCH = re.compile(r"(?<![\w$.])(?:(?:window\s*\.\s*)?fetch|\$\.post)\s*\(")
_HELPER_CALL = re.compile(r"(?<![\w$.])([\w$]+)\s*\(\s*(['\"`])([\w.:-]{1,160})\2\s*(?=[,)])")
_HOST_MARK = "\x00NUI_HOST\x00"
_JS_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0",
               "\\": "\\", "'": "'", '"': '"', "`": "`"}


def _unquote_js(body: str) -> str:
    out, i = [], 0
    while i < len(body):
        if body[i] == "\\" and i + 1 < len(body):
            out.append(_JS_ESCAPES.get(body[i + 1], body[i + 1]))
            i += 2
        else:
            out.append(body[i])
            i += 1
    return "".join(out)


def _fold_js(expr: str, hosts: set[str]) -> str | None:
    """Fold a JS URL expression of literals, NUI host names and + into a string with a host marker; None if dynamic."""
    pieces, i, n, want = [], 0, len(expr), True
    while True:
        while i < n and expr[i].isspace():
            i += 1
        if i >= n:
            break
        if not want:
            if expr[i] != "+":
                return None
            i += 1
            want = True
            continue
        if expr[i] in ("'", '"'):
            q, j = expr[i], i + 1
            while j < n and expr[j] != q:
                j += 2 if expr[j] == "\\" else 1
            if j >= n:
                return None
            pieces.append(_unquote_js(expr[i + 1:j]))
            i = j + 1
        elif expr[i] == "`":
            j, buf = i + 1, []
            while j < n:
                c = expr[j]
                if c == "\\":
                    buf.append(_unquote_js(expr[j:j + 2]))
                    j += 2
                elif c == "`":
                    break
                elif c == "$" and j + 1 < n and expr[j + 1] == "{":
                    k, depth, quote = j + 2, 1, None
                    while k < n and depth:
                        ch = expr[k]
                        if quote:
                            if ch == "\\":
                                k += 2
                                continue
                            if ch == quote:
                                quote = None
                        elif ch in "'\"`":
                            quote = ch
                        elif ch == "{":
                            depth += 1
                        elif ch == "}":
                            depth -= 1
                        k += 1
                    if depth:
                        return None
                    inner = _fold_js(expr[j + 2:k - 1], hosts)
                    if inner is None:
                        return None
                    buf.append(inner)
                    j = k
                else:
                    buf.append(c)
                    j += 1
            if j >= n:
                return None
            pieces.append("".join(buf))
            i = j + 1
        elif m := re.match(r"(?:window\s*\.\s*)?GetParentResourceName\s*\(\s*\)", expr[i:]):
            pieces.append(_HOST_MARK)
            i += m.end()
        elif m := re.match(r"[\w$]+", expr[i:]):
            if m.group(0) not in hosts:
                return None
            pieces.append(_HOST_MARK)
            i += m.end()
        elif expr[i] == "(":
            depth, j, quote = 1, i + 1, None
            while j < n and depth:
                ch = expr[j]
                if quote:
                    if ch == "\\":
                        j += 2
                        continue
                    if ch == quote:
                        quote = None
                elif ch in "'\"`":
                    quote = ch
                elif ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                j += 1
            if depth:
                return None
            inner = _fold_js(expr[i + 1:j - 1], hosts)
            if inner is None:
                return None
            pieces.append(inner)
            i = j
        else:
            return None
        want = False
    return "".join(pieces) if pieces else None


def _nui_path(value: str | None) -> str | None:
    if not value or not value.startswith("https://"):
        return None
    rest = value[8:]
    if _HOST_MARK in rest:
        if rest.count(_HOST_MARK) != 1:
            return None
        before, after = rest.split(_HOST_MARK)
        if before or not after.startswith("/"):
            return None
        path = after[1:]
    else:
        if "/" not in rest:
            return None
        host, path = rest.split("/", 1)
        if not host or "." in host:
            return None
    return path if re.fullmatch(r"[\w./:-]{1,160}", path) else None


def _web_calls(text):
    """Accept direct fetch/$.post URLs (folding NUI hosts and static fragments) and local helper calls."""
    if "fetch" not in text and "$.post" not in text:
        return
    code = jslite.strip(text)
    plain = jslite.strip_comments(text)
    wrappers = set()
    hosts = set()
    if "GetParentResourceName" in text:
        for m in _HOST.finditer(plain):
            if code[m.start()].isspace():
                continue
            name, tail = m[1], code[m.end():]
            if re.search(rf"(?<![\w$.]){re.escape(name)}\s*(?:=(?!=)|[+\-*/]=|\+\+|--)"
                         rf"|(?:const|let|var)\s+{re.escape(name)}\s*=", tail):
                continue
            hosts.add(name)
        forwards = {}
        for m in _FORWARD.finditer(text):
            if not code[m.start()].isspace() and ((m[1] or m[3]) in hosts or "(" in (m[1] or m[3])):
                forwards[m.start()] = m[2] or m[4]
        if forwards:
            for fn in _WRAPPER.finditer(code):
                end = jslite.closing(code, code.index("(", fn.start())) + 1
                body = re.compile(r"\s*(?:=>\s*)?(\{|(?:await\s+)?(?:window\.)?fetch\b)").match(code, end)
                if not body:
                    continue
                start = body.start(1)
                if body[1] == "{":
                    stop = jslite.closing(code, start)
                    if stop == len(code):
                        continue
                else:
                    stop = body.end()
                if any(start <= pos < stop and param == fn[3] for pos, param in forwards.items()):
                    wrappers.add(fn[1] or fn[2])
    for m in _FETCH.finditer(code):
        if code[m.start()].isspace():
            continue
        open_i = m.end() - 1
        close_i = jslite.closing(code, open_i)
        if close_i >= len(code):
            continue
        arg_end, depth = close_i, 0
        for j in range(m.end(), close_i):
            if code[j] in "([{":
                depth += 1
            elif code[j] in ")]}":
                depth -= 1
            elif code[j] == "," and depth == 0:
                arg_end = j
                break
        path = _nui_path(_fold_js(plain[m.end():arg_end].strip(), hosts))
        if path:
            yield "nui", "call", path, 1 + text.count("\n", 0, m.start()), None, "client"
    for m in _HELPER_CALL.finditer(text):
        if code[m.start()].isspace() or m[1] not in wrappers:
            continue
        yield "nui", "call", m[3], 1 + text.count("\n", 0, m.start()), None, "client"


def _lua_alias_calls(text, side):
    """Calls through immutable local aliases of known APIs, plus alias calls that could not be resolved."""
    if "local" not in text:
        return [], 0
    declared = _ALIAS_DECL.findall(text)
    if "lib.callback" not in text and not any(x in _API for x in declared):
        return [], 0
    out, unresolved = [], 0
    try:
        tree = luaparse.parse(text)
    except luaparse.LuaSyntaxError:
        return [], 1 if declared else 0
    aliases = set()
    for node in luaparse.walk(tree):
        if node.k != "Local":
            continue
        for decl in node.decls:
            if decl.value is not None and luaparse.dotted(decl.value) in _API:
                aliases.add(decl.name)
    for node in luaparse.walk(tree):
        if node.k != "Call" or node.fn.k != "Name":
            continue
        decl = getattr(node.fn, "decl", None)
        api = None
        if decl is not None and decl.kind == "local" and decl.writes == 0 and decl.value is not None:
            dotted = luaparse.dotted(decl.value)
            if dotted in _API:
                api = dotted
        if api is None:
            if node.fn.name in aliases:
                unresolved += 1
            continue
        if not node.args:
            unresolved += 1
            continue
        try:
            literal = luaparse.constant(node.args[0])
        except ValueError:
            unresolved += 1
            continue
        if not isinstance(literal, str) or not (name := re.match(_NAME, literal)):
            unresolved += 1
            continue
        kind, role = _API[api]
        name = name.group(0)
        dest = side
        if api in ("TriggerServerEvent", "TriggerLatentServerEvent"):
            dest = "server"
        elif api in ("TriggerClientEvent", "TriggerLatentClientEvent"):
            dest = "client"
        elif (kind == "callback" and role == "call") or api == "emitNet":
            dest = {"server": "client", "client": "server"}.get(side, "shared")
        if api == "on" and name.startswith("__cfx_nui:"):
            kind, name = "nui", name[10:]
        out.append((kind, role, name, node.line, None, dest))
    return out, unresolved


def _calls(text, lua, side, skipped=None):
    if side == "web":
        yield from _web_calls(text)
        return
    if not _HINT.search(text):
        return
    # Only the call head must be code. Its literal argument comes from the original text.
    if lua:
        spans = iter(_LUA.finditer(text))
        span = next(spans, None)
    else:
        code = jslite.strip(text)
    line, pos = 1, 0
    for m in _CALL.finditer(text):
        if lua:
            while span and span.end() <= m.start():
                span = next(spans, None)
            if span and span.start() <= m.start():
                continue
        elif code[m.start()].isspace():
            continue
        before = text[max(0, m.start() - 16):m.start()].rstrip()
        if before.endswith(".") and (m["api"] in ("on", "emit", "onNet", "emitNet") or (not m["api"] and not before.endswith(("global.", "globalThis.")))):
            continue  # req.on('end'), stream.emit('end') and module.exports are not the game's
        if lua and m["api"] and not m["paren"] and m["api"] in ("on", "emit"):
            continue
        line += text.count("\n", pos, m.start())
        pos = m.start()
        if not m["api"]:
            yield "export", "call", m["method"] or m["key"], line, m["dot"] or m["bracket"], side
        else:
            api = m["api"]
            if (m["args"] and api != "ExecuteCommand") or (lua and (m["q"] == "`" or api in ("on", "emit"))):
                continue
            kind, role = _API[api]
            name = m["name"]
            dest = side
            if api in ("TriggerServerEvent", "TriggerLatentServerEvent"):
                dest = "server"
            elif api in ("TriggerClientEvent", "TriggerLatentClientEvent"):
                dest = "client"
            elif (kind == "callback" and role == "call") or api == "emitNet":
                dest = {"server": "client", "client": "server"}.get(side, "shared")
            elif api == "on" and name.startswith("__cfx_nui:"):
                kind, name = "nui", name[10:]
            yield kind, role, name, line, None, dest
    if lua:
        aliased, unresolved = _lua_alias_calls(text, side)
        if unresolved and skipped is not None:
            skipped["unresolved_calls"] += unresolved
        yield from aliased


def _where(res, root):
    """The folder as it is named below `root`. A linked folder (junction, symlink) lies elsewhere on disk."""
    for top in (root, (root / "resources").resolve()):
        if res.path.is_relative_to(top):
            return res.path.relative_to(top) if top == root else Path("resources") / res.path.relative_to(top)
    return Path(res.name)


def _ignored(path, base, profile):
    rel = path.relative_to(base).as_posix() if base in path.parents else path.name
    for key in ("ignore_dirs", "skip"):
        for entry in profile.get(key, []) if isinstance(profile.get(key), list) else []:
            pat = str(entry).replace("\\", "/").strip("/")
            if pat and any(s == pat or s.startswith(pat + "/") for s in (rel, rel.removeprefix("resources/"))):
                return True
            # Category names like [jobs] have literal brackets, unlike fnmatch character classes.
            if key == "skip" and any(fnmatch.fnmatch(s, pat.replace("[", "[[]")) for s in (path.name, rel, rel.removeprefix("resources/"))):
                return True
    return False


_WEB = (".js", ".mjs", ".cjs", ".ts", ".tsx")


def _listing(res, base, profile, skipped):
    """Only regular files. Do not walk through linked directories, nested resources or escrow."""
    files, stack = set(), [res.path]
    while stack:
        folder = stack.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name.startswith(".") or entry.name == "node_modules":
                        continue
                    path = Path(entry.path)
                    if entry.is_symlink() or (os.name == "nt" and entry.stat(follow_symlinks=False).st_file_attributes
                                              & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                        skipped["links"] += 1
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if not _ignored(path, base, profile) and not any((path / f).is_file() for f in (*MANIFESTS, ".fxap")):
                            stack.append(path)
                    elif entry.is_file(follow_symlinks=False):
                        files.add(path.relative_to(res.path).as_posix())
        except OSError:
            skipped["unreadable"] += 1
    return files


def _files(res, skipped, providers, listing):
    sources = defaultdict(set)
    for side in ("shared", "server", "client", "web"):
        for pattern in res.manifest.values("file" if side == "web" else side + "_script"):
            owner = res
            if side == "web" and (pattern.startswith("@") or not pattern.lower().endswith((*_WEB, "*", "?"))):
                continue
            if pattern.startswith("@"):
                name, _, pattern = pattern[1:].partition("/")
                owner = providers.get(name)
                if owner is None:
                    skipped["unresolved_imports"] += 1
                    continue
            pattern = pattern.replace("\\", "/").removeprefix("./")
            if ":" in pattern or "\0" in pattern or any(part in ("", ".", "..") for part in pattern.split("/")):
                skipped["outside"] += 1
                continue
            files = listing(owner)
            if is_glob(pattern):
                matches = list(filter(glob_regex(pattern).match, files))
            else:
                matches = [pattern] if pattern in files else []
            if not matches and side != "web" and (owner is not res or not is_glob(pattern)):
                skipped["missing"] += 1
            for file in matches:
                key = (owner, file)
                if side != "web" or (file.lower().endswith(_WEB) and key not in sources):
                    sources[key].add(side)
    for (owner, file), sides in sorted(sources.items(), key=lambda pair: (pair[0][0].path, pair[0][1])):
        if not file.lower().endswith((".lua", *_WEB)):
            skipped["other_language"] += 1
            continue
        path = owner.path / file
        try:
            if not path.resolve().is_relative_to(owner.path):
                skipped["outside"] += 1
                continue
            if path.stat().st_size > 2 * 1024 * 1024:
                skipped["over_2MiB"] += 1
                continue
            yield owner, file, "shared" if len(sides) > 1 else next(iter(sides)), read_text(path)
        except (OSError, RuntimeError):
            skipped["unreadable"] += 1


def _sites(res, root, scanned, skipped, needle, providers, listing):
    folder = _where(res, root)
    manifest = res.manifest
    if manifest.problems or manifest.odd:
        skipped["partial_manifest"] += 1
    for key in ("dependency", "dependencie", "shared_script", "server_script", "client_script", "export", "server_export"):
        for entry in manifest.meta.get(key, ()):
            name = entry.value
            side = key.partition("_")[0] if key.endswith("_script") else "shared"
            kind, role = "dependency", "call"
            if key.endswith("export"):
                kind, role = "export", "define"
                side = "server" if key == "server_export" else "client"
            elif key.endswith("_script"):
                if not name.startswith("@"):
                    continue
                name = name[1:].partition("/")[0]
            elif name.startswith("/"):
                continue
            if re.fullmatch(_NAME, name):
                yield kind, role, name, side, f"{(folder / res.manifest_path.name).as_posix()}:{entry.line}", None, side
    for owner, file, side, text in _files(res, skipped, providers, listing):
        scanned["files"] += 1
        if needle and needle not in text.casefold():
            continue
        for kind, role, name, line, target, dest in _calls(text, file.lower().endswith(".lua"), side, skipped):
            yield kind, role, name, side, f"{(_where(owner, root) / file).as_posix()}:{line}", target, dest


def _links(row, dest, aliases):
    """A call points to a provider and side. A shared script can run on either side."""
    kind, name, owner = row["kind"], row["name"], row["resource"]
    if kind == "dependency":
        return
    if kind in ("export", "nui"):
        providers = aliases[owner] if row["role"] == "define" else (row.get("target", owner),)
    else:
        providers = ("",)
    for provider in providers:
        for side in ("server", "client") if dest == "shared" else (dest,):
            yield kind, name, provider, side


def inspect(path, query=None, *, resource=None, kind=None, exact=False, limit=None, full=False, offset=0):
    from .server.scope import without_ignored
    from .staging import profile_of

    if limit is not None and (limit <= 0 or full):
        raise ForgeError("choose a positive --limit or --full", "use --limit 10 for a short answer")
    if offset < 0:
        raise ForgeError("negative --offset", "use --offset 0 for the first page")
    root, found = locate(path)
    left_out = without_ignored(root, find_resources(root))[1]
    profile, base = profile_of(root)
    scanned = {"resources": 0, "files": 0}
    skipped = Counter({"excluded_resources": len(left_out)} if left_out else {})
    needle = (query or "").casefold()
    prefilter = "" if not exact and any(r.name == query for r in found) else needle
    rows, aliases = [], {}
    eligible, listings, provided = [], {}, defaultdict(set)
    names = Counter(r.name for r in found)

    def listing(owner):
        if owner not in listings:
            listings[owner] = _listing(owner, base or root, profile, skipped)
        return listings[owner]

    for res in found:
        if resource and res.name != resource:
            continue
        if _ignored(res.path, base or root, profile) or (res.path / ".fxap").is_file():
            skipped["excluded_resources"] += 1
            continue
        if not res.manifest_path or not res.manifest_path.resolve().is_relative_to(res.path):
            skipped["outside"] += 1
            continue
        if profile.get("scripts_only") and not (res.scripts("server") or res.scripts("client")):
            skipped["no_scripts"] += 1
            continue
        scanned["resources"] += 1
        if res.name in aliases:
            skipped["duplicate_names"] += 1
        aliases.setdefault(res.name, {res.name}).update(res.manifest.values("provide"))
        for alias in res.manifest.values("provide"):
            provided[alias].add(res.name)
        eligible.append(res)

    # A mounted resource may itself be linked. Never use a link outside the project to resolve an import.
    providers = {r.name: r for r in eligible if names[r.name] == 1 and r.path.is_relative_to(root)}
    focus, ambiguous = None, {}
    if not exact:
        if query in aliases:
            focus = query
        elif query in provided:
            owners = sorted(provided[query])
            if len(owners) == 1:
                focus = owners[0]
                prefilter = ""
            elif owners:
                ambiguous[query] = owners
    for res in eligible:
        for category, role, name, side, at, target, dest in _sites(res, root, scanned, skipped, prefilter, providers, listing):
            if kind and category != kind:
                continue
            row = {"kind": category, "role": role, "name": name, "resource": res.name, "side": side, "at": at}
            if target:
                row["target"] = target
            if any(leaks.mask(x) != x for x in (name, at, target or "", res.name)):
                skipped["redacted"] += 1
                continue
            rows.append((row, dest))
    if resource and not scanned["resources"]:
        raise ForgeError("resource missing or excluded", "check spelling, .fivemforge.json and escrow status", next="fivemforge survey .")

    if focus:
        # Cross only one edge. A consumer's other references do not belong to this change.
        links = {"define": set(), "call": set()}
        for row, dest in rows:
            if row["resource"] == focus:
                links[row["role"]].update(_links(row, dest, aliases))

        def touches(row, dest):
            if row["resource"] == focus or row.get("target") in aliases[focus]:
                return True
            if row["kind"] == "dependency":
                return row["name"] in aliases[focus]
            opposite = "call" if row["role"] == "define" else "define"
            return not links[opposite].isdisjoint(_links(row, dest, aliases))

        hits = [r for r, d in rows if touches(r, d)]
    else:
        hits = [r for r, _ in rows if not needle or r["name"].casefold() == needle or (not exact and needle in r["name"].casefold())]
    hits.sort(key=lambda r: (r["name"].casefold() != needle, r["resource"] == focus, r["role"] != "define", r["name"], r["resource"],
                             r["at"].rpartition(":")[0], int(r["at"].rpartition(":")[2]), r["side"], r["kind"], r.get("target", "")))
    related = {r["resource"] for r in hits} - {focus}
    if focus:
        for r in hits:
            if r["resource"] == focus and "target" in r:
                related.add(r["target"])
            elif r["resource"] == focus and r["kind"] == "dependency":
                related.add(r["name"])
        related.difference_update(aliases[focus])
    related = sorted(related)
    size = len(hits) if full else fitting(hits[offset:offset + 32], limit, 32, 4500)
    matches = {"items": hits[offset:offset + size], "total": len(hits), "offset": offset}
    if offset + size < len(hits):
        args = ["fivemforge", "context", str(path)]
        if query:
            args.append(query)
        if exact:
            args.append("--exact")
        for option, value in (("--resource", resource), ("--kind", kind), ("--limit", limit), ("--offset", offset + size)):
            if value is not None:
                args.extend([option, str(value)])
        matches["next"] = leaks.mask(shlex.join(args))
        matches["more"] = f"{len(hits) - offset - size} more: use matches.next"
    out = {
        "mode": "impact" if focus else "symbols",
        "scanned": scanned, "skipped": dict(skipped),
        "counts": dict(Counter(r["kind"] for r in hits)),
        "related": clip(related, len(related) if full else fitting(related, limit, 24, 900)),
        "matches": matches,
        "checked": "Literal Lua, JS and TS/TSX in declared scripts, local imports and page files; followed local Lua aliases and folded constant NUI URL fragments. Direct candidates only.",
        "not_checked": "Runtime flow, dynamic names, unknown wrappers, unresolved imports, C#, inline HTML, escrow and files over 2 MiB.",
        "next": ["fivemforge check <affected resource>", "fivemforge test <affected resource>"],
    }
    if ambiguous:
        out["ambiguous"] = ambiguous
    return out
