"""Small change-impact maps. Index literal interfaces in memory, never bodies or argument values.

Scanning full ASTs for every resource is expensive. Recognise a narrow set of calls outside comments
and strings, retaining locations, provider names and destination sides for candidate matching.
"""
from __future__ import annotations

import fnmatch
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import jslite, leaks
from .resources import locate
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


_WRAPPER = re.compile(r"\b(?:function\s+([\w$]+)|(?:const|let|var)\s+([\w$]+)\s*=\s*(?:async\s+)?(?:function\s*)?)"
                      r"\s*\(\s*([\w$]+)\s*(?=[,)])")
_PARENT = r"GetParentResourceName\s*\(\s*\)|[\w$]+"
_FORWARD = re.compile(
    rf"""(?<![\w$.])(?:window\.)?fetch\s*\(\s*
        (?:`https://\$\{{\s*({_PARENT})\s*\}}/\$\{{\s*([\w$]+)\s*\}}`
          |["']https://["']\s*\+\s*({_PARENT})\s*\+\s*['"]/['"]\s*\+\s*([\w$]+))\s*(?=[,)])""", re.VERBOSE)
_WEB_CALL = re.compile(
    r"""(?<![\w$.])(?:(?:(?:window\.)?fetch|\$\.post)\s*\(\s*(?:`https://\$\{GetParentResourceName\(\)\}/([\w.-]+)`
         |["'`]https://([\w-]+)/([\w.-]+)["'`])|([\w$]+)\s*\(\s*(['"`])([\w.:-]{1,160})\5)\s*(?=[,)])""", re.VERBOSE)


def _web_calls(text):
    """Accept local helpers only when their first parameter is the NUI URL path in a real fetch."""
    if "fetch" not in text and "$.post" not in text:
        return
    code = jslite.strip(text)
    wrappers = set()
    if "GetParentResourceName" in text:
        hosts = set(re.findall(r"\bconst\s+([\w$]+)\s*=\s*GetParentResourceName\s*\(\s*\)\s*(?=;|$)", code, re.MULTILINE))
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
    line, pos = 1, 0
    for m in _WEB_CALL.finditer(text):
        if code[m.start()].isspace() or (m[4] and (m[4] not in wrappers or code[max(0, m.start() - 32):m.start()].rstrip().endswith("."))):
            continue
        line += text.count("\n", pos, m.start())
        pos = m.start()
        yield "nui", "call", m[1] or m[3] or m[6], line, m[2], "client"


def _calls(text, lua, side):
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


def _where(res, root):
    """The folder as it is named below `root`. A linked folder (junction, symlink) lies elsewhere on disk."""
    for top in (root, (root / "resources").resolve()):
        if res.path.is_relative_to(top):
            return res.path.relative_to(top) if top == root else Path("resources") / res.path.relative_to(top)
    return Path(res.name)


def _ignored(res, base, profile):
    rel = res.path.relative_to(base).as_posix() if base in res.path.parents else res.name
    for key in ("ignore_dirs", "skip"):
        for entry in profile.get(key, []) if isinstance(profile.get(key), list) else []:
            pat = str(entry).replace("\\", "/").strip("/")
            if pat and any(s == pat or s.startswith(pat + "/") for s in (rel, rel.removeprefix("resources/"))):
                return True
            # Category names like [jobs] have literal brackets, unlike fnmatch character classes.
            if key == "skip" and any(fnmatch.fnmatch(s, pat.replace("[", "[[]")) for s in (res.name, rel, rel.removeprefix("resources/"))):
                return True
    return False


def _files(res, skipped):
    sources = defaultdict(set)
    for side in ("server", "client"):
        for entry in res.script_files(side):
            if entry.get("external"):
                continue  # the import itself is indexed on the manifest
            if entry.get("missing"):
                skipped["missing"] += 1
            else:
                sources[entry["rel"]].add(side)
    for pattern in res.manifest.values("file"):
        if pattern.startswith("@") or not pattern.lower().endswith((".js", ".mjs", "*")):
            continue
        for file in res.expand(pattern):
            if file.lower().endswith((".js", ".mjs")) and file not in sources:
                sources[file].add("web")
    for file, sides in sorted(sources.items()):
        if not file.lower().endswith((".lua", ".js", ".mjs", ".cjs")):
            skipped["other_language"] += 1
            continue
        path = res.path / file
        try:
            if not path.resolve().is_relative_to(res.path):
                skipped["outside"] += 1
                continue
            if path.stat().st_size > 2 * 1024 * 1024:
                skipped["over_2MiB"] += 1
                continue
            yield file, "shared" if len(sides) > 1 else next(iter(sides)), read_text(path)
        except OSError:
            skipped["unreadable"] += 1


def _sites(res, root, scanned, skipped, needle):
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
    for file, side, text in _files(res, skipped):
        scanned["files"] += 1
        if needle and needle not in text.casefold():
            continue
        for kind, role, name, line, target, dest in _calls(text, file.lower().endswith(".lua"), side):
            yield kind, role, name, side, f"{(folder / file).as_posix()}:{line}", target, dest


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


def inspect(path, query=None, *, resource=None, kind=None, exact=False, limit=None, full=False):
    from .commands.testing import _profile

    if limit is not None and (limit <= 0 or full):
        raise ForgeError("choose a positive --limit or --full", "use --limit 10 for a short answer")
    root, found = locate(path)
    profile, base = _profile(root)
    scanned = {"resources": 0, "files": 0}
    skipped = Counter()
    needle = (query or "").casefold()
    prefilter = "" if not exact and any(r.name == query for r in found) else needle
    rows, aliases = [], {}
    for res in found:
        if resource and res.name != resource:
            continue
        if _ignored(res, base or root, profile) or (res.path / ".fxap").is_file():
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
        for category, role, name, side, at, target, dest in _sites(res, root, scanned, skipped, prefilter):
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

    focus = query if query in aliases and not exact else None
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
    hits.sort(key=lambda r: (r["name"].casefold() != needle, r["resource"] == focus, r["role"] != "define", r["name"], r["resource"]))
    related = {r["resource"] for r in hits} - {focus}
    if focus:
        for r in hits:
            if r["resource"] == focus and "target" in r:
                related.add(r["target"])
            elif r["resource"] == focus and r["kind"] == "dependency":
                related.add(r["name"])
        related.difference_update(aliases[focus])
    related = sorted(related)
    return {
        "mode": "impact" if focus else "symbols",
        "scanned": scanned, "skipped": dict(skipped),
        "counts": dict(Counter(r["kind"] for r in hits)),
        "related": clip(related, len(related) if full else fitting(related, limit, 24, 900)),
        "matches": clip(hits, len(hits) if full else fitting(hits, limit, 32, 4900)),
        "checked": "Literal Lua and JS sites in manifest scripts and JS page files. Related resources are direct candidates.",
        "not_checked": "Runtime flow, dynamic names, unknown wrappers, external script bodies, inline HTML, escrow and files over 2 MiB.",
        "next": ["fivemforge check <affected resource>", "fivemforge test <affected resource>"],
    }
