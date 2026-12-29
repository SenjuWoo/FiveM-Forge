"""One look at a resource, a resources folder or a server: the findings of all rules, ranked, each with the edit that repairs it."""
from __future__ import annotations

from pathlib import Path

from . import frameworks, leaks, lint, natives, repair, simrun, survey
from .flow import Code
from .lint import rank
from .resources import MANIFESTS, locate
from .util import ForgeError, read_text


class Look:
    def __init__(self, target: str, edition: str = "legacy"):
        self.path, self.only, self.edition = Path(target), "", edition
        if self.path.is_file():
            home = next((d for d in self.path.resolve().parents if any((d / m).is_file() for m in MANIFESTS)), None)
            if not home:
                raise ForgeError(f"{self.path.name} belongs to no resource: there is no fxmanifest.lua above it", "give a resource folder",
                                 next="fivemforge new --list")
            self.path, self.only = home, self.path.resolve().relative_to(home).as_posix()
        self._read()

    def _read(self) -> None:
        self.root, self.found = locate(str(self.path))
        search = [d for d in (self.root, *self.root.parents) if d.name == "resources"][:1]
        self.everything, self.missing = simrun.with_dependencies(self.found, search + frameworks.library_dirs(None), [])
        self.folders = {r.name: r.path for r in self.found}
        self.report: lint.Report | None = None
        self._edits: dict[int, dict | None] = {}
        self._names: dict[tuple[str, str], set[str]] = {}

    def run(self) -> list[dict]:
        """The findings of the files as they are now, the first to repair first."""
        if self.report:
            self._read()
        self.report = lint.run(self.found, self.everything, self.edition, self.root)
        self.redm = survey.redm(self.found)
        return self.again()

    def again(self) -> list[dict]:
        """The findings of the report as it is now: `check --run` adds what it saw."""
        rows = [f for f in self.report.findings if f["resource"] not in self.redm or not survey.GTA_ONLY.match(f["rule"])]
        repair.identify(rows, self.folders)
        return rank.judge(rows)

    def inside(self, finding: dict) -> bool:
        return not self.only or (finding["file"] or "fxmanifest.lua") == self.only

    def known(self, resource: str, rel: str):
        """known(name): Lua, FiveM or this resource define it on every side that loads the file."""
        key = resource, rel
        if key not in self._names:
            code, res = Code.of(self.report), self.report.others[resource]
            sides = [side for name in ("client", "server") for side in [code.side(res, name)] if any(s.rel == rel and s.res is res for s in side.scripts)]
            self._names[key] = set.intersection(*(side.globals for side in sides)) if sides else set()
        names, listed = self._names[key], natives.index()["by_lua"]
        return lambda name: name in names or name in listed

    def edit(self, finding: dict) -> dict | None:
        if id(finding) not in self._edits:
            folder = self.folders.get(finding["resource"])
            self._edits[id(finding)] = repair.ready(finding, folder, self._knows(finding)) if folder and finding.get("edit") else None
        return self._edits[id(finding)]

    def _knows(self, finding: dict):
        return self.known(finding["resource"], next((e["file"] for e in finding["edit"] if e["file"].endswith(".lua") and e["file"] not in MANIFESTS), ""))


def foreign(finding: dict) -> bool:
    """In a resource that everybody downloads from its authors."""
    return finding["resource"] in _public()


def _public() -> set[str]:
    return {name for s in frameworks.SETS.values() for name in s["parts"]} | set(frameworks.CORES) | {c for s in frameworks.SETS.values() for c in s["core"]}


def place(f: dict, many: bool) -> str:
    if not f["file"] and f["rule"].startswith("RUN-"):  # seen on the screen, not in a line
        return f["resource"]
    return (f"{f['resource']}/" if many else "") + (f["file"] or "fxmanifest.lua") + (f":{f['line']}" if f["line"] else "")


def row(f: dict, many: bool) -> dict:
    """One finding in one line."""
    return {"id": f["id"], "rule": f["rule"], "level": f["level"], "why": f["why"], "at": place(f, many), **({"also": f["also"][:6]} if f.get("also") else {}),
            "sure": f["sure"], "message": f["message"], **({"ran": f["ran"]} if f.get("ran") else {}), **({"fix": f["fix"]} if f.get("fix") else {})}


def card(look: Look, f: dict, lines: bool = False) -> dict:
    """What a finding says besides its line: the edit, or the code it is about."""
    edit = look.edit(f)
    out = {"edit": edit, "safe": bool(f.get("safe"))} if edit else {}
    if edit and any(leaks.hidden(op["old"]) != op["old"] for op in edit["ops"]):
        out = {"edit": "exact, but the line holds a key and is not shown", "safe": bool(f.get("safe"))}
    if f.get("choose"):
        out["choose"] = {f"{f['id']}:{i}": c["is"] for i, c in enumerate(f["choose"], 1)}
    if (lines or not edit) and (code := _code(look, f, 2 if lines else 0)):
        out["code"] = code
    return out


def _code(look: Look, f: dict, around: int) -> list[str]:
    path = look.folders.get(f["resource"], Path(".")) / (f["file"] or "fxmanifest.lua")
    if not f["line"] or path.suffix.lower() not in repair.TEXT or not path.is_file() or path.stat().st_size > 2_000_000:
        return []
    text = read_text(path).split("\n")
    first, last = max(1, f["line"] - around), min(len(text), f["line"] + around)
    return [f"{n}  {leaks.hidden(text[n - 1]).rstrip()[:160]}" for n in range(first, last + 1) if around or text[n - 1].strip()]
