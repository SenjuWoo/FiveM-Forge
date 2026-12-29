"""The exact edits that findings carry: made ready to show, put into the files, taken back.

A rule hands over what to change as a list of these, all of one resource (`file` is relative to it):

    swap(s, node, "math.floor(x)")                      a piece of a parsed script
    on_line(rel, 12, "client_scipt", "client_script")   a word that stands once in a line
    above(rel, 12, "Wait(0)")                           a new line before line 12, indented like it
    at_end(rel, "AddEventHandler(...)")                 new lines behind everything

`ready` puts them into the text in memory. An edit that does not fit any more, that leaves a file which does not parse, or that uses a
name nothing defines is no edit: the finding then keeps its sentence only.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
import time
from pathlib import Path

from . import luaparse as lp
from . import util

TEXT = (".lua", ".js", ".ts", ".html", ".css", ".json", ".cfg", ".sql", ".jsx", ".tsx", ".vue", ".svelte")
MANIFESTS = ("fxmanifest.lua", "__resource.lua")


def swap(s, node: lp.Node, new: str) -> dict:
    return {"file": s.rel, "a": node.a, "b": node.b, "new": new}


def before(s, node: lp.Node, new: str) -> dict:
    return {"file": s.rel, "a": node.a, "b": node.a, "new": new}


def after(s, node: lp.Node, new: str) -> dict:
    return {"file": s.rel, "a": node.b, "b": node.b, "new": new}


def said(s, node: lp.Node) -> str:
    """The whole text of a node."""
    return s.f.text[node.a:node.b]


def respelled(s, node: lp.Node, new: str) -> dict:
    """Another text in the quotes this one stands in."""
    mark = s.f.text[node.a] if s.f.text[node.a] in "'\"" else "'"
    return swap(s, node, f"{mark}{new}{mark}")


def indent(s, node: lp.Node) -> str:
    """The blanks in front of the line a node begins in."""
    start = s.f.text.rfind("\n", 0, node.a) + 1
    return re.match(r"[ \t]*", s.f.text[start:node.a])[0]


def first(s, body: list, line: str) -> list[dict]:
    """A new first line of a function or loop."""
    if not body:
        return []
    own = s.f.text[s.f.text.rfind("\n", 0, body[0].a) + 1:body[0].a].strip() == ""
    return [before(s, body[0], line + ("\n" + indent(s, body[0]) if own else " "))]


def under(s, node: lp.Node, line: str) -> dict:
    """A new line below a statement, indented like it."""
    return after(s, node, "\n" + indent(s, node) + line)


def close(a: str, b: str) -> bool:
    """One slip of the finger apart: a letter too much, too few, wrong or swapped with its neighbour, or only capitals."""
    if a.lower() == b.lower():
        return True
    if min(len(a), len(b)) < 5 or abs(len(a) - len(b)) > 1:
        return False
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return a[i + 1:] == b[i + 1:] or a[i + 1:] == b[i:] or a[i:] == b[i + 1:] or a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:]


def on_line(rel: str, line: int, old: str, new: str) -> dict:
    return {"file": rel, "line": line, "old": old, "new": new}


def above(rel: str, line: int, *lines: str) -> dict:
    return {"file": rel, "line": line, "above": list(lines)}


def below(rel: str, line: int, *lines: str, deeper: bool = False) -> dict:
    """New lines under a line; deeper: one step further in, for the first line of a function or loop."""
    return {"file": rel, "line": line, "below": list(lines), "deeper": deeper}


def gone(rel: str, line: int) -> dict:
    return {"file": rel, "line": line, "gone": True}


def at_end(rel: str, *lines: str) -> dict:
    return {"file": rel, "end": list(lines)}


# ---- into the text -----------------------------------------------------------------------------------------------------------------------

def spans(edit: list[dict], texts: dict[str, str]) -> dict[str, list[tuple[int, int, str]]] | None:
    """Every edit as (from, to, new) in its file; None when one of them does not fit."""
    out: dict[str, list[tuple[int, int, str]]] = {}
    for e in edit:
        text = texts.get(e["file"])
        if text is None:
            return None
        if "a" in e:
            hit = (e["a"], e["b"], e["new"]) if e["b"] <= len(text) else None
        elif "end" in e:
            lines = "".join(x.replace("    ", step(text)) + "\n" for x in e["end"])
            hit = len(text), len(text), ("" if text.endswith("\n") or not text else "\n") + ("\n" if len(e["end"]) > 1 else "") + lines
        else:
            hit = _on_line(e, text)
        if hit is None:
            return None
        out.setdefault(e["file"], []).append(hit)
    for rows in out.values():
        rows.sort(key=lambda r: (r[0], r[1]))
        if any(x[1] > y[0] for x, y in zip(rows, rows[1:])):
            return None
    return out


def _on_line(e: dict, text: str) -> tuple[int, int, str] | None:
    lines = text.split("\n")
    n = e["line"] - 1
    if not 0 <= n < len(lines):
        return None
    start = sum(len(x) + 1 for x in lines[:n])
    end = start + len(lines[n])
    indent = re.match(r"\s*", lines[n])[0]
    if "old" in e:
        word = (r"(?<!\w)" if e["old"][:1].isalnum() else "") + re.escape(e["old"]) + (r"(?!\w)" if e["old"][-1:].isalnum() else "")
        places = [m.start() for m in re.finditer(word, lines[n])]
        return (start + places[0], start + places[0] + len(e["old"]), e["new"]) if len(places) == 1 else None
    if e.get("gone"):
        return start, min(end + 1, len(text)), ""
    if "above" in e:
        return start, start, "".join(f"{indent}{x}\n" for x in e["above"])
    return end, end, "".join(f"\n{indent}{step(text) if e['deeper'] else ''}{x}" for x in e["below"])


def step(text: str) -> str:
    """One step of indentation, as this file does it."""
    if re.search(r"^\t", text, re.M):
        return "\t"
    return "  " if re.search(r"^  \S", text, re.M) else "    "


def put(text: str, rows: list[tuple[int, int, str]]) -> str:
    for a, b, new in reversed(rows):
        text = text[:a] + new + text[b:]
    return text


def ops(old: str, new: str) -> list[dict]:
    """What changes, as lines to find and lines to put there. `old` stands word for word at that line."""
    a, b = old.split("\n"), new.split("\n")
    out = []
    for tag, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if i == j:  # only new lines: they hang on the line above, or on the one below at the top of the file
            back = next((x for x in range(i - 1, -1, -1) if a[x].strip()), None)
            if back is not None:
                k, i = k - (i - back), back
            elif j < len(a):
                j, m = j + 1, m + 1
        out.append({"line": i + 1, "old": "\n".join(a[i:j]), "new": "\n".join(b[k:m])})
    return out


def _free(tree: lp.Node) -> set[str]:
    return {n.name for n in lp.walk(tree) if n.k == "Name" and not n.decl}


def sound(rel: str, old: str, new: str, known) -> bool:
    """The file still parses, and the edit brings no name that nothing defines."""
    if rel.endswith(".json"):
        try:
            json.loads(new)
        except ValueError:
            return False
    if not rel.endswith(".lua"):
        return True
    try:
        tree = lp.parse(new)
    except lp.LuaSyntaxError:
        return False
    if Path(rel).name in MANIFESTS:
        return True
    try:
        had = _free(lp.parse(old))
    except lp.LuaSyntaxError:
        had = set()
    return all(known(x) for x in _free(tree) - had)


def ready(finding: dict, folder: Path, known) -> dict | None:
    """{file, ops} for one finding, or None. Several files give {files: [{file, ops}]}."""
    edit = finding.get("edit")
    if not edit:
        return None
    try:
        texts = {rel: util.read_text(folder / rel) for rel in {e["file"] for e in edit}}
    except OSError:
        return None
    rows = spans(edit, texts)
    if rows is None:
        return None
    out = []
    for rel in sorted(rows):
        new = put(texts[rel], rows[rel])
        if new == texts[rel] or not sound(rel, texts[rel], new, known):
            return None
        out.append({"file": rel, "ops": ops(texts[rel], new)})
    return out[0] if len(out) == 1 else {"files": out}


def identify(findings: list[dict], folders: dict[str, Path]) -> None:
    """A short name for every finding that stays the same while lines move: from the rule, the file and what stands in the line."""
    lines: dict[Path, list[str]] = {}
    count: dict[str, int] = {}
    for f in findings:
        path = folders[f["resource"]] / (f["file"] or "fxmanifest.lua") if f["resource"] in folders else Path(f["file"] or ".")
        if path not in lines:
            try:
                lines[path] = util.read_text(path).split("\n") if path.suffix.lower() in TEXT and path.is_file() else []
            except OSError:
                lines[path] = []
        here = lines[path][f["line"] - 1].strip() if 0 < f["line"] <= len(lines[path]) else ""
        what = "|".join((f["rule"], f["resource"], f["file"], here, "" if here else re.sub(r"\d+", "", f["message"])))
        count[what] = count.get(what, 0) + 1
        f["id"] = hashlib.sha256(f"{what}|{count[what]}".encode()).hexdigest()[:6]


# ---- into the files ----------------------------------------------------------------------------------------------------------------------

def write(path: Path, new: str) -> None:
    """The new text with the line ends, the byte order mark and the character set the file had."""
    raw = path.read_bytes()
    mark = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    try:
        text, coding = raw[len(mark):].decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        text, coding = raw.decode("cp1252", "replace"), "cp1252"
    usual = "\r" if text.count("\r\n") * 2 > text.count("\n") else ""
    had = text.split("\n")
    had[-1] += usual  # it has no line end of its own; when something follows now it gets one
    want = new.split("\n")
    out = []
    for tag, i, j, k, m in difflib.SequenceMatcher(None, [x.removesuffix("\r") for x in had], want, autojunk=False).get_opcodes():
        out += had[i:j] if tag == "equal" else [x + usual for x in want[k:m]]
    out[-1] = out[-1].removesuffix("\r")
    util.write_bytes(path, mark + "\n".join(out).encode(coding, "replace"))


class Undo:
    """The files as they were before a repair, kept in the forge's own folder: nothing of it is loaded or packed with the resource. A file is
    put aside before the first change to it, so `back` also helps after a repair that was cut off."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.folder = util.home() / "undo" / hashlib.sha256(str(self.root).lower().encode()).hexdigest()[:12]
        self.place: Path | None = None
        self.rows: list[dict] = []

    def times(self) -> list[Path]:
        return sorted(p for p in self.folder.glob("*") if (p / "files.json").is_file()) if self.folder.is_dir() else []

    def _name(self, path: Path) -> str:
        """The path below the root, or the whole one: a resource can be a link to a folder somewhere else."""
        path = path.resolve()
        return (path.relative_to(self.root) if path.is_relative_to(self.root) else path).as_posix()

    def before(self, path: Path, old: bytes) -> None:
        if not self.place:
            stamp = time.strftime("%Y%m%d-%H%M%S")
            self.place = next(p for n in range(100) if not (p := self.folder / f"{stamp}-{n:02}").exists())
            self.place.mkdir(parents=True)
        kept = f"{len(self.rows)}{path.suffix}"
        util.write_bytes(self.place / kept, old)
        self.rows.append({"path": self._name(path), "kept": kept, "now": ""})
        self._save()

    def _save(self) -> None:
        util.save_json(self.place / "files.json", {"root": str(self.root), "files": self.rows})

    def finish(self) -> None:
        """The repair is through: what the files hold now is what `back` expects. Nothing changed: nothing to keep."""
        if not self.place:
            return
        for r in self.rows:
            r["now"] = util.sha256(self.root / r["path"])
        self.rows = [r for r in self.rows if r["now"] != util.sha256(self.place / r["kept"])]
        if not self.rows:
            shutil.rmtree(self.place, ignore_errors=True)
            return
        self._save()
        for old_one in self.times()[:-20]:
            shutil.rmtree(old_one, ignore_errors=True)

    def back(self, force: bool = False) -> dict:
        """The last repair undone. A file somebody changed since then stays as it is, unless force."""
        times = self.times()
        if not times:
            raise util.ForgeError(f"no repair of {self.root.name} is kept", "give the same folder as for `check --apply`; only what it changed can be undone")
        rows = util.load_json(times[-1] / "files.json")["files"]
        changed = [r["path"] for r in rows if r["now"] and (not (self.root / r["path"]).is_file() or util.sha256(self.root / r["path"]) != r["now"])]
        done = []
        for r in rows:
            if r["path"] not in changed or force:
                (self.root / r["path"]).parent.mkdir(parents=True, exist_ok=True)
                util.write_bytes(self.root / r["path"], (times[-1] / r["kept"]).read_bytes())
                done.append(r["path"])
        if len(done) == len(rows):
            shutil.rmtree(times[-1], ignore_errors=True)
        return {"brought_back": done, **({"changed_since": changed} if changed and not force else {}), "older_repairs": len(self.times()) - (len(done) < len(rows))}


class Session:
    """One `check --apply`: edits go in together, the check runs again, and whatever brings a new error goes out."""

    def __init__(self, folders: dict[str, Path], examine, known, undo: Undo | None = None):
        self.folders, self.examine = folders, examine   # examine() -> the findings of the files as they are now
        self.known = known                              # known(resource, file)(name): something defines that name there
        self.undo = undo
        self.old: dict[Path, bytes] = {}
        self.applied: list[dict] = []
        self.taken_back: list[dict] = []

    def run(self, findings: list[dict], wanted) -> list[dict]:
        """Applies what wanted(finding) allows, round after round until nothing is left; returns the findings of the last look."""
        refused: set[str] = set()
        try:
            for _ in range(8):
                chosen = [f for f in findings if f.get("edit") and f["id"] not in refused and wanted(f)]
                findings, went = self._try(chosen, findings, refused) if chosen else (findings, False)
                if not went:
                    break
        except BaseException:  # Ctrl+C as well: half a repair is worse than none
            for path, raw in self.old.items():
                util.write_bytes(path, raw)
            raise
        finally:
            if self.undo:
                self.undo.finish()
        return findings

    def _try(self, chosen: list[dict], now: list[dict], refused: set[str]) -> tuple[list[dict], bool]:
        was = {p: p.read_bytes() for p in {self.folders[f["resource"]] / e["file"] for f in chosen for e in f["edit"]}}
        went = self._put(chosen)
        if not went:
            return now, False
        after = self.examine()
        worse = _new_errors(now, after)
        if not worse:
            self.applied += went
            return after, True
        for path, raw in was.items():
            util.write_bytes(path, raw)
        if len(went) == 1:
            refused.add(went[0]["id"])
            self.taken_back.append({**went[0], "because": worse[0]})
            return now, True
        half = len(went) // 2
        now, first = self._try(went[:half], now, refused)
        alive = {f["id"]: f for f in now}  # their places have moved
        rest = [alive[f["id"]] for f in went[half:] if alive.get(f["id"], {}).get("edit")]
        now, second = self._try(rest, now, refused) if rest else (now, False)
        return now, first or second

    def _put(self, chosen: list[dict]) -> list[dict]:
        """The findings whose edits went into the files. Two edits at one place: the second waits for the next round."""
        texts: dict[tuple[str, str], str] = {}
        rows: dict[tuple[str, str], list] = {}
        went = []
        for f in chosen:
            for e in f["edit"]:
                at = f["resource"], e["file"]
                if at not in texts:
                    texts[at] = util.read_text(self.folders[at[0]] / at[1])
            new = spans(f["edit"], {rel: t for (res, rel), t in texts.items() if res == f["resource"]})
            joined = {(f["resource"], rel): _join(rows.get((f["resource"], rel), []), v) for rel, v in (new or {}).items()}
            if not joined or any(v is None or not sound(k[1], texts[k], put(texts[k], v), self.known(*k)) for k, v in joined.items()):
                continue
            rows.update(joined)
            went.append(f)
        for (res, rel), v in rows.items():
            path = self.folders[res] / rel
            if path not in self.old:
                self.old[path] = path.read_bytes()
                if self.undo:
                    self.undo.before(path, self.old[path])
            write(path, put(texts[res, rel], v))
        return went


def _join(have: list, more: list) -> list | None:
    """Both lists of changes in one file, or None when they touch each other. The same change twice counts once."""
    rows = sorted({*have, *more}, key=lambda r: (r[0], r[1]))
    def lines(r):
        return r[0] == r[1] and "\n" in (r[2][:1], r[2][-1:])  # new lines of their own stand under each other
    return None if any(x[1] > y[0] or x[:2] == y[:2] and not (lines(x) and lines(y)) for x, y in zip(rows, rows[1:])) else rows


def _new_errors(before: list[dict], after: list[dict]) -> list[dict]:
    def name(f):
        return f["rule"], f["resource"], f["file"], re.sub(r"\d+", "", f["message"])
    had = [name(f) for f in before if f["level"] == "error"]
    out = []
    for f in after:
        if f["level"] == "error":
            if name(f) in had:
                had.remove(name(f))
            else:
                out.append(f)
    return out
