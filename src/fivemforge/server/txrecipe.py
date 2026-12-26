"""Recipes of the txAdmin deployer: one YAML file that builds a server folder. Read them, and say what txAdmin would refuse.

txrecipe.read() -> Recipe, check() -> findings. txmake.py writes a recipe, txrun.py runs one into a folder.
The rules are those of the deployer that ships with the server: system_resources/monitor/core/index.js and docs/recipe.md, build 38435.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import leaks
from ..util import ForgeError

# action -> (needed, optional, path parameters, seconds until txAdmin gives up)
ACTIONS = {
    "download_github": (("src", "dest"), ("ref", "subpath"), ("dest",), 180),
    "download_file": (("url", "path"), (), ("path",), 180),
    "unzip": (("src", "dest"), (), ("src", "dest"), 180),
    "move_path": (("src", "dest"), ("overwrite",), ("src", "dest"), 180),
    "copy_path": (("src", "dest"), ("overwrite",), ("src", "dest"), 180),
    "remove_path": (("path",), (), ("path",), 15),
    "ensure_dir": (("path",), (), ("path",), 15),
    "write_file": (("file", "data"), ("append",), ("file",), 15),
    "replace_string": (("file",), ("mode", "search", "replace"), ("file",), 15),
    "connect_database": ((), (), (), 30),
    "query_database": ((), ("file", "query"), ("file",), 90),
    "load_vars": (("src",), (), ("src",), 5),
    "waste_time": (("seconds",), (), (), 300),
    "fail_test": ((), (), (), 300),
    "dump_vars": ((), (), (), 5),
}
ROOT_ALLOWED = {("unzip", "dest"), ("copy_path", "src"), ("copy_path", "dest")}
RESERVED = ("licenseKey", "dbHost", "dbUsername", "dbPassword", "dbName", "dbConnection", "dbPort")
HEAD = ("$engine", "$minFxVersion", "$onesync", "$steamRequired", "name", "version", "author", "description", "variables", "tasks")
# What txAdmin fills in for {{...}}. The names with db only exist in a recipe that has a task for the database.
KNOWN = {
    "serverName",
    "recipeName",
    "recipeAuthor",
    "recipeDescription",
    "deploymentID",
    "svLicense",
    "serverEndpoints",
    "maxClients",
    "addPrincipalsMaster",
}
DATABASE = {"dbHost", "dbPort", "dbUsername", "dbPassword", "dbName", "dbDelete", "dbConnectionString"}
VARIABLE = re.compile(r"\{\{([^{}\n]*)\}\}")
GITHUB = re.compile(r"(?:https?://github\.com/)?([\w-]+)/([\w.-]+?)(?:\.git)?/?$")
COMMIT = re.compile(r"[0-9a-f]{40}")


# ---- YAML ---------------------------------------------------------------------------------------------------------------------------


class Map(dict):
    """A mapping that knows the line of each key."""

    def __init__(self, line: int):
        super().__init__()
        self.line, self.lines = line, {}


class _Yaml:
    """The part of YAML recipes are written in: block mappings and lists, plain, quoted and block text, one-line lists, comments.
    Values follow the JSON schema of txAdmin's reader: `on` is text, true, null and 3 are not."""

    KEY = re.compile(r"""(?P<key>"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s#\-?:,\[\]{}&*!|>'"%@`][^#]*?|\$?[\w.-]+)\s*:(?=\s|$)""")

    def __init__(self, text: str):
        self.rows = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff").split("\n")
        self.i = 0

    def fail(self, message: str, line: int | None = None):
        raise ForgeError(f"line {(self.i if line is None else line) + 1}: {message}", "correct the YAML; two spaces for each level, no tabs")

    def peek(self) -> tuple[int, str] | None:
        """(indent, text) of the next row that holds something."""
        while self.i < len(self.rows):
            row = self.rows[self.i]
            text = row.lstrip(" ")
            if text and not text.startswith("#") and text.strip() not in ("---", ""):
                if text.startswith("\t"):
                    self.fail("a tab at the start of a line")
                return len(row) - len(text), text.rstrip()
            self.i += 1
        return None

    def node(self, indent: int):
        """Everything at this indent or deeper: a mapping, a list or a text over several lines."""
        at = self.peek()
        if at is None or at[0] < indent:
            return None
        indent, text = at
        if text == "-" or text.startswith("- "):
            return self.sequence(indent)
        if self.KEY.match(text):
            return self.mapping(indent)
        return self.scalar(text, indent - 1)

    def sequence(self, indent: int) -> list:
        out = []
        while (at := self.peek()) and at[0] == indent and (at[1] == "-" or at[1].startswith("- ")):
            rest = at[1][1:].lstrip(" ")
            if not rest or rest.startswith("#"):
                self.i += 1
                out.append(self.node(indent + 1))
            else:  # what follows the dash stands at its own column
                column = indent + len(at[1]) - len(rest)
                self.rows[self.i] = " " * column + rest
                out.append(self.node(column))
        if at and at[0] > indent:
            self.fail("this line stands too far to the right")
        return out

    def mapping(self, indent: int) -> Map:
        out = Map(self.i + 1)
        while (at := self.peek()) and at[0] == indent:
            m = self.KEY.match(at[1])
            if not m:
                self.fail(f"expected `name: value`, found {at[1][:50]!r}")
            key = m["key"]
            key = json.loads(key) if key[0] == '"' else key[1:-1].replace("''", "'") if key[0] == "'" else key
            if key in out:
                self.fail(f"{key} stands here twice")
            out.lines[key] = self.i + 1
            rest = at[1][m.end() :].strip()
            if rest.startswith("#"):
                rest = ""
            if rest:
                out[key] = self.scalar(rest, indent)
                continue
            self.i += 1
            below = self.peek()
            dash = below and below[0] == indent and (below[1] == "-" or below[1].startswith("- "))
            out[key] = self.node(indent if dash else indent + 1)
        if at and at[0] > indent:
            self.fail("this line stands too far to the right")
        return out

    def scalar(self, text: str, indent: int):
        """The value that starts with `text` on the current row; its other rows stand deeper than `indent`."""
        if text[0] in "|>":
            return self.block(text, indent)
        if text[0] in "&*!%@`":
            self.fail(f"{text[0]} at the start of a value; put it in quotes")
        if text[0] in "[{":
            return self.flow(text)
        if text[0] in "\"'":
            quote, start = text[0], self.i
            whole = r'"(?:[^"\\]|\\.)*"' if quote == '"' else r"'(?:[^']|'')*'"
            while not re.match(whole + r"\s*(#.*)?$", text, re.S):
                self.i += 1
                if self.i >= len(self.rows):
                    self.fail("a quote is never closed, or text follows it", start)
                text += " " + self.rows[self.i].strip()
            self.i += 1
            body = re.match(whole, text, re.S)[0]
            if quote == "'":
                return body[1:-1].replace("''", "'")
            try:
                return json.loads(re.sub(r"\\x([0-9a-fA-F]{2})", r"\\u00\1", body))
            except ValueError:
                self.fail("an escape in double quotes that YAML does not know; single quotes take a backslash as it is", start)
        parts = [re.split(r"\s#", text, maxsplit=1)[0].rstrip()]
        if re.search(r":\s", parts[0]) or parts[0].endswith(":"):
            self.fail("a colon inside of a text; put the text in quotes")
        self.i += 1
        while (at := self.peek()) and at[0] > indent and not self.KEY.match(at[1]):
            parts.append(re.split(r"\s#", at[1], maxsplit=1)[0].rstrip())
            self.i += 1
        return self.plain(" ".join(parts))

    @staticmethod
    def plain(text: str):
        if text in ("true", "True", "TRUE", "false", "False", "FALSE"):
            return text.lower() == "true"
        if text in ("~", "null", "Null", "NULL"):
            return None
        if re.fullmatch(r"[-+]?\d+", text):
            return int(text)
        if re.fullmatch(r"[-+]?(\d+\.\d*|\.\d+)([eE][-+]?\d+)?", text):
            return float(text)
        return text

    def flow(self, text: str):
        """[a, 'b'] on one line; anything more has no use in a recipe."""
        m = re.fullmatch(r"\[(.*)\]\s*(#.*)?", text)
        if not m and not re.fullmatch(r"\{\s*\}\s*(#.*)?", text):
            self.fail("only a list on one line can stand in brackets")
        items = re.findall(r"""\s*("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^,]+)\s*(?:,|$)""", m[1]) if m else []
        if any(x.strip()[:1] in ("[", "{") for x in items):
            self.fail("only plain and quoted values can stand in this list; write one item on each line")
        self.i += 1
        if not m:
            return Map(self.i)
        return [
            json.loads(x) if x[0] == '"' else x.strip()[1:-1].replace("''", "'") if x[0] == "'" else self.plain(x.strip()) for x in items if x.strip()
        ]

    def block(self, head: str, indent: int) -> str:
        """| keeps the lines, > folds them; - drops the last line end, + keeps all."""
        m = re.fullmatch(r"([|>])([-+]?)(\d?)([-+]?)\s*(#.*)?", head)
        if not m:
            self.fail(f"{head[:20]!r} is no start of a text block")
        self.i += 1
        width, rows = indent + int(m[3]) if m[3] else None, []
        if width is not None and indent < 0:
            width = int(m[3])
        while self.i < len(self.rows):
            row = self.rows[self.i]
            if row.strip(" "):
                depth = len(row) - len(row.lstrip(" "))
                if width is None:
                    width = depth
                if depth < width or width <= indent:
                    break
            rows.append(row[width:] if width is not None else "")
            self.i += 1
        end = len(rows)
        while end and not rows[end - 1]:
            end -= 1
        body, blank = rows[:end], rows[end:]
        if m[1] == "|":
            text = "\n".join(body)
        else:
            text = ""
            for n, row in enumerate(body):
                before = body[n - 1] if n else ""
                text += ("" if not n else "\n" if not row or row[0] == " " or before[:1] == " " else "" if not before else " ") + row
        chomp = m[2] or m[4]
        return text + ("" if chomp == "-" or not body and chomp != "+" else "\n" * (len(blank) + 1) if chomp == "+" else "\n")


def load(text: str):
    y = _Yaml(text)
    out = y.node(0)
    if y.peek():
        y.fail("this line belongs to nothing above it")
    return out


ODD = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029\ufeff]")  # YAML takes them for line ends or refuses them


def _text(value: str, indent: int) -> str:
    """A text as YAML: a block when it has lines, plain when nothing in it means anything, else in quotes."""
    if "\n" in value and value.strip("\n") and not ODD.search(value) and not value.endswith("\n\n"):
        lead = "2" if value[0] in " \n\t" else ""  # else the reader takes the indent of the first line for that of the block
        pad = " " * indent
        return f"|{lead}{'' if value.endswith(chr(10)) else '-'}\n" + "\n".join(pad + x if x else "" for x in value.removesuffix("\n").split("\n"))
    if re.fullmatch(r"[A-Za-z./$][\w./$@()+-]*( [\w./$@()+,;-]+)*|https?://[\w./@%+~-]+", value, re.A) and isinstance(_Yaml.plain(value), str):
        return value
    if re.search(r"['\\\n\t]", value) or ODD.search(value):
        return ODD.sub(lambda m: f"\\u{ord(m[0]):04x}", json.dumps(value, ensure_ascii=False))
    return f"'{value}'"


def dump(head: dict, tasks: list[dict]) -> str:
    """A recipe as text. A task with the key `#` gets that remark above it."""

    def value(v, indent):
        return _text(v, indent) if isinstance(v, str) else json.dumps(v)

    out = [f"{k}: {value(v, 2)}" for k, v in head.items()] + ["", "tasks:"]
    for task in tasks:
        if "#" in task:
            out.append(f"\n  # {task['#']}")
        rows = [(k, v) for k, v in task.items() if k != "#"]
        out += [f"  {'-' if i == 0 else ' '} {k}: {value(v, 6)}" for i, (k, v) in enumerate(rows)]
    return "\n".join(out) + "\n"


# ---- reading a recipe -------------------------------------------------------------------------------------------------------------


@dataclass
class Recipe:
    text: str
    data: Map
    tasks: list[Map]
    findings: list[dict] = field(default_factory=list)

    def add(self, rule: str, level: str, line: int, message: str, fix: str) -> None:
        self.findings.append({"rule": rule, "level": level, "line": line, "message": message, "fix": fix})


def read(path: Path) -> Recipe:
    path = Path(path)
    if not path.is_file():
        raise ForgeError(
            f"no such file: {path}", "give the .yaml of a recipe", next="fivemforge txrecipe make <server folder or framework> --out recipe.yaml"
        )
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ForgeError(f"{path.name} is not UTF-8 text", "a recipe is one YAML file") from None
    data = load(text)
    if not isinstance(data, Map) or not isinstance(data.get("tasks"), list):
        raise ForgeError(
            f"{path.name} has no list of tasks",
            "a recipe is a YAML file with $engine, name and tasks",
            next="fivemforge guide txadmin#write-a-recipe",
        )
    return Recipe(text, data, [t for t in data["tasks"] if isinstance(t, Map)])


def is_root(p: str) -> bool:
    return p.replace("\\", "/").strip("/") in ("", ".")


def _path_problem(p) -> str | None:
    if not isinstance(p, str) or not p:
        return "is not a path"
    parts = p.replace("\\", "/").split("/")
    if ".." in parts:
        return "goes up with `..`, which txAdmin refuses"
    if p[0] in "/~\\" or re.match(r"[A-Za-z]:", p):
        return "is not below the new server folder; start it with ./"
    return None


def check(r: Recipe) -> list[dict]:
    """What is wrong with it, before anything runs."""
    d, at = r.data, r.data.lines
    if "$engine" in d and (not isinstance(d["$engine"], int) or d["$engine"] < 3):
        r.add("TX-HEAD", "error", at["$engine"], f"$engine is {json.dumps(d['$engine'])}; txAdmin runs 3", "$engine: 3")
    if "$minFxVersion" in d and not isinstance(d["$minFxVersion"], int):
        r.add("TX-HEAD", "error", at["$minFxVersion"], "$minFxVersion is not a number, so nothing is checked", "$minFxVersion: 12913")
    if "$onesync" in d and d["$onesync"] not in ("on", "legacy", "off"):
        r.add("TX-HEAD", "error", at["$onesync"], f"$onesync is {json.dumps(d['$onesync'])}", "$onesync: on (or legacy, off), without true or false")
    for k in ("name", "author", "description"):
        if d.get(k) is not None and not isinstance(d[k], str):
            r.add("TX-HEAD", "error", at[k], f"{k} is not text, and txAdmin stops at it", f'{k}: "{d[k]}"')
        elif not (d.get(k) or "").strip():
            r.add("TX-HEAD", "warning", at.get(k, 1), f"no {k}; the person who picks the recipe sees it", f"{k}: ...")
    for k in d:
        if k not in HEAD:
            r.add("TX-HEAD", "warning", at[k], f"txAdmin does not know {k}", "remove it")
    own = d.get("variables")
    if own is not None and not isinstance(own, Map):
        r.add("TX-VARS", "error", at["variables"], "variables is not a list of `name: value`", "variables:, and each below it with two spaces")
        own = None
    for k in own or {}:
        if k in RESERVED:
            r.add("TX-VARS", "error", own.lines[k], f"{k} belongs to txAdmin, which refuses the recipe", "choose another name")
    if not d["tasks"]:
        r.add("TX-TASK", "error", at["tasks"], "no task", "see the example in the guide")
    if len(r.tasks) != len(d["tasks"]):
        r.add("TX-TASK", "error", at["tasks"], "a task that is not a list of `name: value`", "- action: ...")

    connected, loads = False, any(t.get("action") == "load_vars" for t in r.tasks)
    names = KNOWN | set(own or {}) | ({"steam_webApiKey"} if d.get("$steamRequired") is True else set())
    if any("database" in str(t.get("action")) for t in r.tasks):
        names |= DATABASE
    filled = {"server.cfg"} | {
        _plain(p)
        for t in r.tasks
        if t.get("action") == "replace_string" and t.get("mode") == "all_vars"
        for p in (t["file"] if isinstance(t.get("file"), list) else [t.get("file")])
    }
    moving: list[tuple[int, str]] = []
    unnamed = 0
    for t in r.tasks:
        action, line = t.get("action"), t.line
        if action not in ACTIONS:
            r.add("TX-TASK", "error", t.lines.get("action", line), f"txAdmin has no action {action!r}" if action else "no action", ", ".join(ACTIONS))
            continue
        needed, optional, paths, _ = ACTIONS[action]
        for k in needed:
            if t.get(k) is None or t[k] == "":
                r.add("TX-TASK", "error", line, f"{action} needs {k}", f"{k}: ...")
        for k in t:
            if k not in (*needed, *optional, "action", "timeoutSeconds"):
                r.add("TX-TASK", "warning", t.lines[k], f"{action} does not know {k}", "one of " + ", ".join((*needed, *optional, "timeoutSeconds")))
        for k in paths:
            for p in t[k] if isinstance(t.get(k), list) else [t[k]] if t.get(k) is not None else []:
                problem = _path_problem(p) or ("is the server folder itself" if is_root(p) and (action, k) not in ROOT_ALLOWED else None)
                if problem:
                    r.add("TX-PATH", "error", t.lines[k], f"{k} {problem}", "./resources/[category]/name")
        for k in ("timeoutSeconds", "seconds"):
            if k in t and not (isinstance(t[k], int) and t[k] > 0):
                r.add("TX-TASK", "error", t.lines[k], f"{k} is not a number of seconds", f"{k}: 60")
        connected |= action == "connect_database"
        if action == "query_database":
            if not connected:
                r.add("TX-DATABASE", "error", line, "asks the database before connect_database", "- action: connect_database above it")
            if ("file" in t) == ("query" in t):
                r.add("TX-DATABASE", "error", line, "takes either file or query", "file: ./tmp/schema.sql")
        if action == "download_github" and isinstance(t.get("src"), str):
            if not GITHUB.match(t["src"]):
                r.add("TX-DOWNLOAD", "error", t.lines["src"], "is not a repository on GitHub", "https://github.com/<owner>/<repository>")
            elif not COMMIT.fullmatch(str(t.get("ref", ""))):
                unnamed += "ref" not in t
                moving.append((line, f"{GITHUB.match(t['src'])[2]} ({t.get('ref') or 'its main branch'})"))
        if action == "download_file" and isinstance(t.get("url"), str):
            if not re.match(r"https?://", t["url"]):
                r.add("TX-DOWNLOAD", "error", t.lines["url"], "is not an address", "https://...")
            elif t["url"].startswith("http://"):
                r.add("TX-DOWNLOAD", "warning", t.lines["url"], "comes without encryption; anybody on the way can change it", "https://")
            if re.search(r"/releases/latest/|/(main|master)/", t["url"]):
                moving.append((line, t["url"].rsplit("/", 1)[-1] + " (latest)"))
            if isinstance(t.get("path"), str) and t["path"].endswith("/"):
                r.add("TX-PATH", "error", t.lines["path"], "path names a folder", "path: ./tmp/name.zip")
        if action == "replace_string":
            mode = t.get("mode", "template")
            if mode not in ("template", "all_vars", "literal"):
                r.add("TX-TASK", "error", t.lines["mode"], f"no mode {mode!r}", "template, all_vars or literal")
            elif mode != "all_vars":
                for k in ("search", "replace"):
                    if not isinstance(t.get(k), str):
                        r.add("TX-TASK", "error", line, f"replace_string needs {k}", f"{k}: ...")
                if isinstance(t.get("search"), str):
                    _search(r, t)
        _variables(r, t, names, filled, loads)
    if moving:
        r.add(
            "TX-MOVING",
            "info",
            moving[0][0],
            f"{len(moving)} downloads change under your users: {', '.join(x for _, x in moving[:12])}",
            "ref: <commit with 40 characters>, or the address of one release",
        )
    if unnamed > 30:
        r.add(
            "TX-DOWNLOAD",
            "warning",
            moving[0][0],
            f"{unnamed} downloads without ref; txAdmin asks GitHub for each branch name and is turned away after a while",
            "ref: <commit>",
        )
    for what, pos in leaks.find(r.text):
        r.add("TX-SECRET", "error", r.text.count("\n", 0, pos) + 1, f"{what} in a file that everybody reads", "take it out, and make a new one")
    order = {"error": 0, "warning": 1, "info": 2}
    r.findings.sort(key=lambda f: (order[f["level"]], f["line"]))
    return r.findings


def _variables(r: Recipe, t: Map, names: set[str], filled: set[str], loads: bool) -> None:
    """{{...}} in what a task writes. txAdmin replaces the exact name without spaces, and leaves what it does not know as it is."""
    if t.get("action") == "write_file" and isinstance(t.get("data"), str):
        key, text, live = "data", t["data"], _plain(t.get("file")) in filled
    elif t.get("action") == "replace_string" and t.get("mode", "template") == "template" and isinstance(t.get("replace"), str):
        key, text, live = "replace", t["replace"], True
    else:
        return
    for x in dict.fromkeys(VARIABLE.findall(text)):
        line = t.lines[key]
        if not live:
            if x.strip() in names:
                r.add(
                    "TX-VARS",
                    "warning",
                    line,
                    f"{{{{{x}}}}} stays as it is; only server.cfg is filled in by itself",
                    f"a replace_string with mode: all_vars for {t['file']} after it",
                )
        elif x not in names and not loads:
            known = x.strip() in names
            why = (
                "no task for the database, so txAdmin never asks for its login"
                if x in DATABASE
                else "txAdmin fills in the exact name only, without spaces"
                if known
                else "nobody fills this in"
            )
            fix = (
                "- action: connect_database"
                if x in DATABASE
                else f"{{{{{x.strip()}}}}}"
                if known
                else "a name below `variables`, or one of: " + ", ".join(sorted(names))
            )
            r.add("TX-VARS", "error", line, f"{{{{{x}}}}}: {why}", fix)


def _plain(p) -> str:
    return re.sub(r"^(\./+)+", "", str(p).replace("\\", "/")).rstrip("/")


def _search(r: Recipe, t: Map) -> None:
    """`search` is a regular expression in both modes."""
    s, line = t["search"], t.lines["search"]
    try:
        re.compile(s)
    except re.error as e:
        r.add(
            "TX-REGEX",
            "error",
            line,
            f"search is a regular expression, and this one is broken: {e}",
            "a backslash before each of . * + ? ( ) [ ] { } | ^ $",
        )
        return
    # Braces that count nothing (`{ name = 'x' }`) and a lone closing bracket are plain text in JavaScript.
    if re.search(r"(?<!\\)(?:[.*+?()\[|^$]|\{\d+(?:,\d*)?\})", s):
        r.add(
            "TX-REGEX",
            "warning",
            line,
            "search is a regular expression, also with mode: literal; it holds characters with a meaning of their own",
            "a backslash before them, unless you mean it",
        )
