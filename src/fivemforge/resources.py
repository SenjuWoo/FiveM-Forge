"""Resources on disk: finding them, reading fxmanifest.lua the way the server does, expanding its globs.

Manifest rules (citizen-resources-metadata-lua, checked against source):
  * every global call `foo 'x'` or `foo { 'a', 'b' }` adds metadata; for a table the trailing `s` of the name goes;
  * `foo 'x' { ... }` (or a second argument) stores JSON under foo_extra;
  * globs: `*` and `?` inside one folder, `**` through any number of folders; `@other/file` points at another resource.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import luaparse as lp
from .util import ForgeError, read_text

MANIFESTS = ("fxmanifest.lua", "__resource.lua")
SKIP_DIRS = {".git", "node_modules", ".forge", "cache"}  # while looking for resources, never inside one

# Every directive the platform reads. Anything else in a manifest is legal metadata that does nothing.
KNOWN_KEYS = {
    "fx_version", "game", "rdr3_warning", "author", "description", "version", "name", "repository", "client_script", "server_script",
    "shared_script", "file", "file_set", "ui_page", "ui_page_preload", "nui_callback_strict_mode", "loadscreen", "loadscreen_manual_shutdown",
    "loadscreen_cursor", "data_file", "this_is_a_map", "init_meta", "before_level_meta", "after_level_meta", "replace_level_meta",
    "replace_traintrack_file", "dependency", "dependencie", "provide", "export", "server_export", "server_only", "use_experimental_fxv2_oal", "lua54",
    "node_version", "mono_rt2", "clr_disable_task_scheduler", "clr_experimental_2021_12_31_use_sync_context", "convar_category",
    "escrow_ignore", "webpack_config", "resource_manifest_version", "map", "resource_type", "disable_lazy_natives",
}
# Metadata other projects read, so a manifest may carry it on purpose.
COMMON_KEYS = {"ox_lib", "ox_libs", "license", "discord", "url", "website", "contact", "credits", "title", "documentation", "maintainer",
               "original_author", "support", "docs", "legacyversion", "bridge", "esx", "qbcore", "locale", "is_cfxv2", "chat_theme", "spawnpoint",
               "tebex", "download", "build", "release", "github", "icon", "carlock", "game_build", "supported_interface", "dui_mode"}


@dataclass
class Entry:
    value: str
    line: int
    extra: object = None


@dataclass
class Manifest:
    path: Path
    meta: dict = field(default_factory=dict)       # key -> [Entry]
    problems: list = field(default_factory=list)   # {line, message}
    odd: list = field(default_factory=list)        # {line, name, value}: neither text nor number; the Legacy server stops reading there

    def values(self, key: str) -> list[str]:
        return [e.value for e in self.meta.get(key, [])]

    def first(self, key: str, default=None):
        v = self.meta.get(key)
        return v[0].value if v else default

    def add(self, key: str, value, line: int, extra=None) -> None:
        self.meta.setdefault(key, []).append(Entry(value if isinstance(value, str) else _text(value), line, extra))


def _text(v) -> str:
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, float):
        text = f"{v:.14g}"  # as Lua writes it: 2.0, 1e+20
        return text if re.search(r"[.en]", text) else text + ".0"
    return str(v)


def _json(v) -> str:
    return json.dumps(v, separators=(",", ":"), ensure_ascii=False)


def read_manifest(path: Path) -> Manifest:
    """Evaluate a manifest without running it. Constant code covers real manifests; anything dynamic is reported."""
    m = Manifest(Path(path))
    try:
        tree = lp.parse(read_text(path))
    except lp.LuaSyntaxError as e:
        m.problems.append({"line": e.line, "message": f"syntax error: {e.message}"})
        return m
    env: dict[str, object] = {}

    def value(node):
        if node.k == "Name":
            if node.name in env:
                return env[node.name]
            raise ValueError(node.name)
        if node.k == "Table":
            arr, obj = [], {}
            for key, v in node.items:
                if key is None:
                    arr.append(value(v))
                else:
                    obj[value(key)] = value(v)
            return {**obj, **{i + 1: x for i, x in enumerate(arr)}} if obj else arr
        return lp.constant(node)

    def add(name: str, node: lp.Node, extra=None):
        line = node.line
        try:
            v = value(node)
        except ValueError:
            m.problems.append({"line": line, "message": f"{name}: the value is computed; the forge reads constants only"})
            return
        if isinstance(v, (list, dict)):  # the server walks it with ipairs: keys do not count, and the first hole ends it
            key = name[:-1] if name.endswith("s") else name
            items = [x for k, x in node.items if k is None] if node.k == "Table" else []
            v = dict(enumerate(v, 1)) if isinstance(v, list) else v
            i = 1
            while (x := v.get(i)) is not None:
                at = items[i - 1].line if i <= len(items) else line
                if isinstance(x, (bool, list, dict)):
                    m.odd.append({"line": at, "name": name, "value": _text(x) if isinstance(x, bool) else "a table"})
                m.add(key, _json(x) if isinstance(x, (list, dict)) else x, at)
                i += 1
        elif v is None or isinstance(v, bool):
            m.odd.append({"line": line, "name": name, "value": "nil" if v is None else _text(v)})
            if v is not None:
                m.add(name, v, line, extra)
        else:
            m.add(name, v, line, extra)

    def call(node: lp.Node):
        fn, args = node.fn, node.args
        if fn.k == "Call" and fn.fn.k == "Name" and args:  # foo 'x' 'y' / foo 'x' { ... }
            try:
                extra = value(args[0])
            except ValueError:
                extra = None
                m.problems.append({"line": node.line, "message": f"{fn.fn.name}: the second value is computed"})
            if fn.args:
                add(fn.fn.name, fn.args[0], extra)
                name = fn.fn.name[:-1] if fn.fn.name.endswith("s") and fn.args[0].k == "Table" else fn.fn.name
                m.add(name + "_extra", _json(extra), node.line)
            return
        if fn.k == "Name" and args:
            if fn.name in ("print",):
                return
            add(fn.name, args[0])
            if len(args) > 1:
                try:
                    m.add(fn.name + "_extra", _json(value(args[1])), node.line)
                except ValueError:
                    pass
        elif fn.k != "Name":
            m.problems.append({"line": node.line, "message": "this statement is not a manifest directive"})

    def block(body):
        for s in body:
            if s.k == "CallStat" and s.call.k == "Call":
                call(s.call)
            elif s.k == "Local" and not s.table:
                for i, d in enumerate(s.decls):
                    try:
                        env[d.name] = value(s.values[i]) if i < len(s.values) else None
                    except ValueError:
                        env.pop(d.name, None)
            elif s.k == "Assign" and s.targets[0].k == "Name" and s.values:
                name = s.targets[0].name
                m.problems.append({"line": s.line, "message": f"`{name} = ...` assigns a variable; a directive is written `{name} ...` without ="})
            elif s.k == "GenFor" and s.values and s.values[0].k == "Call" and lp.callee(s.values[0]) in ("ipairs", "pairs"):
                try:
                    seq = value(s.values[0].args[0])
                except ValueError:
                    m.problems.append({"line": s.line, "message": "a computed loop; its directives are not read"})
                    continue
                pairs = list(enumerate(seq, 1)) if isinstance(seq, list) else list(seq.items())
                for k, v in pairs[:2000]:
                    for d, x in zip(s.decls, (k, v)):
                        env[d.name] = x
                    block(s.body)
            elif s.k == "Do":
                block(s.body)
            elif s.k in ("If", "While", "Repeat", "NumFor", "Function", "LocalFunction", "GenFor"):
                m.problems.append({"line": s.line, "message": "conditional or computed manifest code; its directives are not read"})

    block(tree.body)
    return m


# ---- globs ---------------------------------------------------------------------------------------------------------------

def glob_regex(pattern: str) -> re.Pattern:
    """How FXServer reads a pattern (ResourceMetaDataComponent.cpp, MatchFiles): `**/` is any number of folders, `*` and `?` belong into the
    name of the file. In the name of a folder the last sign before the slash is cut off, so `apps/*/a.lua` finds nothing, without a word."""
    def words(text: str) -> str:
        return "".join("[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c) for c in text)

    *folders, name = pattern.split("/")
    out = []
    for folder in folders:
        if folder.startswith("**"):
            out.append("(?:[^/]+/)*")
            if folder == "**":
                continue
            folder = folder[1:]
        if "*" in folder:
            folder = folder[:-1]
            out.append(words(folder) + "/" if folder else "(?!)")
        else:
            out.append("(?!)" if "?" in folder else re.escape(folder) + "/")
    if name.startswith("**"):
        out.append("(?:[^/]+/)*")
    return re.compile("".join(out) + words(name) + r"\Z")


def is_glob(p: str) -> bool:
    return "*" in p or "?" in p


class Resource:
    """One resource folder. Files are listed once and cached."""

    def __init__(self, path: Path, name: str | None = None):
        self.path = Path(path).resolve()
        self.name = name or self.path.name
        found = [self.path / m for m in MANIFESTS if (self.path / m).is_file()]
        self.manifest_path = found[0] if found else None
        self._manifest = None
        self._files = None

    @property
    def manifest(self) -> Manifest:
        if self._manifest is None:
            if not self.manifest_path:
                raise ForgeError(f"{self.name} has no fxmanifest.lua", "a resource is a folder with an fxmanifest.lua", next="fivemforge guide manifest")
            self._manifest = read_manifest(self.manifest_path)
        return self._manifest

    @property
    def files(self) -> list[str]:
        """Every file, relative with forward slashes, dot folders and node_modules left out."""
        if self._files is None:
            out, stack = [], [(str(self.path), "")]
            while stack:
                folder, start = stack.pop()
                try:
                    with os.scandir(folder) as entries:
                        for e in entries:
                            if not e.is_dir():
                                out.append(start + e.name)
                            elif e.name != "node_modules" and not e.name.startswith("."):
                                stack.append((e.path, f"{start}{e.name}/"))
                except OSError:
                    continue
            self._files = sorted(out)
        return self._files

    def expand(self, pattern: str) -> list[str]:
        pattern = pattern.replace("\\", "/").lstrip("/")
        if pattern.startswith("./"):
            pattern = pattern[2:]
        if not is_glob(pattern):
            if not (self.path / pattern).is_file():
                return []
            # Windows also finds a name in another case: the listing knows how it is really spelled.
            return [pattern if pattern in self.files else next((f for f in self.files if f.lower() == pattern.lower()), pattern)]
        rx = glob_regex(pattern)
        # node_modules is skipped by the listing, yet a manifest may name it; that is a mistake `check` reports.
        return [f for f in self.files if rx.match(f)]

    def scripts(self, side: str) -> list[Entry]:
        """Script entries for 'server' or 'client' in load order: shared scripts first, as the server mounts them."""
        m = self.manifest
        return m.meta.get("shared_script", []) + m.meta.get(f"{side}_script", [])

    def script_files(self, side: str, others: dict[str, "Resource"] | None = None, repeats: bool = False) -> list[dict]:
        """[{chunk, path, line, missing?, owner}] in load order, globs expanded. A file two entries match runs twice on the server;
        here it is listed once, or as often as it runs with `repeats`."""
        out, seen = [], set()

        def put(res: "Resource", rel: str, line: int, missing=False, alias: str = ""):
            chunk = f"@{alias or res.name}/{rel}"  # FiveM names every script this way; libraries look for it
            if repeats or chunk not in seen:
                seen.add(chunk)
                row = {"chunk": chunk, "path": str(res.path / rel), "line": line, "owner": res.name, "rel": rel}
                if missing:
                    row["missing"] = True
                out.append(row)

        for e in self.scripts(side):
            pattern, res, name = e.value, self, ""
            if pattern.startswith("@"):
                name, _, pattern = pattern[1:].partition("/")
                res = (others or {}).get(name)
                if res is None:
                    out.append({"chunk": f"@{name}/{pattern}", "path": "", "line": e.line, "owner": name, "rel": pattern, "missing": True, "external": True})
                    continue
            hits = res.expand(pattern)
            given = res.client_files() if name and side == "client" and res is not self else None  # players get only what the other one hands out
            for f in hits:
                put(res, f, e.line, missing=given is not None and f not in given, alias=name)
            if not hits and not is_glob(pattern):
                put(res, pattern, e.line, missing=True, alias=name)
        return out

    def client_files(self) -> set[str]:
        """Files a client can read: files{}, client and shared scripts, ui_page, loadscreen and map entries."""
        out = set()
        m = self.manifest
        for key in ("file", "client_script", "shared_script", "map"):
            for v in m.values(key):
                if not v.startswith("@"):
                    out.update(self.expand(v))
        return out

    def dependencies(self) -> list[str]:
        out = []
        for key in ("dependency", "dependencie"):
            out += [v for v in self.manifest.values(key) if not v.startswith("/")]
        for side in ("server", "client"):
            for e in self.scripts(side):
                if e.value.startswith("@"):
                    out.append(e.value[1:].split("/")[0])
        return list(dict.fromkeys(out))


def is_resource(path: Path) -> bool:
    return any((Path(path) / m).is_file() for m in MANIFESTS)


def is_category(path: Path) -> bool:
    return path.name.startswith("[") and path.name.endswith("]")


def find_resources(root: Path, depth: int = 6) -> list[Resource]:
    """Resources below a folder, as the server scans: categories in [brackets], no search inside a resource. Both servers go on inside a
    category that has a manifest of its own, and only warn about the manifest."""
    root = Path(root).resolve()
    if is_resource(root) and not is_category(root):
        return [Resource(root)]
    out, stack = [], [(root, 0)]
    while stack:
        d, n = stack.pop()
        try:
            entries = sorted((p for p in d.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True)
        except OSError:
            continue
        for p in entries:
            if p.name.startswith(".") or p.name in SKIP_DIRS:
                continue
            if is_resource(p) and not is_category(p):
                out.append(Resource(p))
            elif n < depth:
                stack.append((p, n + 1))
    if not out and is_resource(root):  # somebody works on a single resource that lies in such a folder
        return [Resource(root)]
    return sorted(out, key=lambda r: r.path.as_posix())


def locate(target: str | Path) -> tuple[Path, list[Resource]]:
    """(root, resources) for a path given on the command line: a resource, a resources folder or a server folder."""
    p = Path(target).resolve()
    if p.is_file() and p.name in MANIFESTS:
        p = p.parent
    if not p.is_dir():
        raise ForgeError(f"no such folder: {target}", "give a resource folder, a resources folder or a server folder")
    if not is_resource(p) and (p / "resources").is_dir():
        found = find_resources(p / "resources")
    else:
        found = find_resources(p)
    if not found:
        raise ForgeError(f"no resource in {p}", "a resource is a folder with an fxmanifest.lua; `fivemforge new --list` shows templates",
                         next="fivemforge new --list")
    from .server.scope import without_ignored  # it builds on this module
    counted, _ = without_ignored(p, found)
    if not counted:
        raise ForgeError(f"every resource in {p} lies in a folder that .fivemforge.json leaves out", 'name the folder itself, or shorten "ignore_dirs"')
    return p, counted


def load_order(resources: list[Resource]) -> list[Resource]:
    """Dependencies before dependants, otherwise the given order. Cycles keep the given order."""
    by = {r.name: r for r in resources}
    for r in resources:
        if r.manifest_path:
            for p in r.manifest.values("provide"):
                by.setdefault(p, r)
    out, state = [], {}

    def visit(r):
        if state.get(r.name):
            return
        state[r.name] = 1
        if r.manifest_path:
            for d in r.dependencies():
                if d in by and by[d] is not r:
                    visit(by[d])
        out.append(r)
    for r in resources:
        visit(r)
    return out
