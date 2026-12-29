#!/usr/bin/env python3
"""Limits for the code itself: ruff's rules, functions that branch too much, long files, who imports whom, and with --types pyright.

What was above a limit when the limit came stands in tests/quality.json. That list only gets shorter: new code keeps the limits, and
what was made better cannot get worse again.

    python tests/quality.py             what is above the list
    python tests/quality.py --types     the same with pyright (half a minute)
    python tests/quality.py --update    writes what got better into the list; it never lets anything in
"""
from __future__ import annotations

import ast
import json
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "tests" / "quality.json"
LINES = 500
CODE = ["src", "tests", "forge_mcp.py"]
PYRIGHT = {"include": ["src/fivemforge", "forge_mcp.py"], "exclude": ["**/templates/**", "**/blender/**"], "extraPaths": ["src"], "typeCheckingMode": "basic",
           "pythonVersion": "3.12"}


def _json(argv: list[str]) -> object:
    r = subprocess.run([shutil.which(argv[0]) or argv[0], *argv[1:]], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL)
    try:
        return json.loads(r.stdout)
    except ValueError:
        raise SystemExit(f"{argv[0]} did not answer: {(r.stderr or r.stdout)[-800:]}") from None


def _file(path: str) -> str:
    p = Path(path)
    return (p.relative_to(ROOT) if p.is_absolute() else p).as_posix()


def imports() -> list[str]:
    """What is not meant to be: a module of commands/ holds arguments and dispatch, so nobody imports one, not even another command."""
    found = set()
    package = ROOT / "src" / "fivemforge"
    commands = {p.stem for p in (package / "commands").glob("*.py")}
    for p in package.rglob("*.py"):
        if "templates" in p.parts or p.name in ("registry.py", "__init__.py"):
            continue
        folder = p.relative_to(package).parts[:-1]
        for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ImportFrom) or not node.level:
                continue
            at = [*folder[:len(folder) - node.level + 1], *(node.module or "").split(".")]
            at = [x for x in at if x]
            if at[:1] == ["commands"]:
                found |= {f"{_file(str(p))} -> commands.{n}" for n in (at[1:2] or [a.name for a in node.names]) if n in commands}
    return sorted(found)


def measure(types: bool = False) -> dict:
    """{"functions": {name: [branches, ...]}, "files": {file: lines}, "imports": [...], "rules": {rule: {file: findings}}, "types": {file: errors}}.
    Functions go by their name alone, so that one can move to another file."""
    functions, rules = defaultdict(list), defaultdict(Counter)
    for f in _json(["ruff", "check", "--output-format", "json", "--no-cache", "--exit-zero", *CODE]):
        if f["code"] == "C901":                     # `name` is too complex (18 > 15)
            functions[f["message"].split("`")[1]].append(int(f["message"].split("(")[1].split()[0]))
        else:
            rules[f["code"] or "syntax"][_file(f["filename"])] += 1
    files = {}
    for p in sorted((ROOT / "src" / "fivemforge").rglob("*.py")):
        n = len(p.read_text(encoding="utf-8").splitlines())
        if n > LINES and "templates" not in p.parts:
            files[_file(str(p))] = n
    out = {"functions": {n: sorted(v, reverse=True) for n, v in sorted(functions.items())}, "files": files, "imports": imports(),
           "rules": {r: dict(sorted(v.items())) for r, v in sorted(rules.items())}}
    if types:
        config = ROOT / "pyrightconfig.json"        # pyright takes its folders from a file only
        config.write_text(json.dumps(PYRIGHT), encoding="utf-8")
        try:
            found = Counter(_file(d["file"]) for d in _json(["pyright", "-p", str(config), "--outputjson"])["generalDiagnostics"] if d["severity"] == "error")
        finally:
            config.unlink()
        out["types"] = dict(sorted(found.items()))
    return out


def worse(now: dict, known: dict) -> list[str]:
    out = []
    for name, got in now["functions"].items():
        allowed = known["functions"].get(name, [])
        for i, n in enumerate(got):
            if i >= len(allowed) or n > allowed[i]:
                out.append(f"{name}() branches {n} times, the limit is {allowed[i] if i < len(allowed) else 15}: split it")
    for file, n in now["files"].items():
        if n > known["files"].get(file, LINES):
            out.append(f"{file} has {n} lines, the limit is {known['files'].get(file, LINES)}: move a part that stands for itself into a file of its own")
    out += [f"{x}: move what both need out of commands/" for x in now["imports"] if x not in known["imports"]]
    sums = [(f"ruff {rule}", files, known["rules"].get(rule, {})) for rule, files in now["rules"].items()]
    if "types" in now:
        sums.append(("pyright", now["types"], known["types"]))
    for what, files, allowed in sums:       # the sum counts: code that moves takes its findings along
        if sum(files.values()) > sum(allowed.values()):
            grown = [f"{f} ({n}, was {allowed.get(f, 0)})" for f, n in files.items() if n > allowed.get(f, 0)]
            out.append(f"{what}: {sum(files.values())} findings, {sum(allowed.values())} are allowed; more than before in {', '.join(grown[:8])}")
    return out


def better(now: dict, known: dict) -> dict:
    """The list without what is no longer above a limit."""
    out = {"functions": {}, "files": {f: min(n, known["files"][f]) for f, n in now["files"].items() if f in known["files"]},
           "imports": [x for x in known["imports"] if x in now["imports"]], "rules": {}, "types": known["types"]}
    for name, allowed in known["functions"].items():
        left = [min(a, b) for a, b in zip(allowed, now["functions"].get(name, []))]
        if left:
            out["functions"][name] = left
    for rule, allowed in known["rules"].items():
        found = now["rules"].get(rule, {})
        out["rules"][rule] = found if sum(found.values()) <= sum(allowed.values()) else allowed
    if "types" in now and sum(now["types"].values()) <= sum(known["types"].values()):
        out["types"] = now["types"]
    return {**out, "rules": {r: v for r, v in out["rules"].items() if v}}


def write(known: dict) -> None:
    FILE.write_text(json.dumps(known, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def main(argv: list[str]) -> int:
    known, now = json.loads(FILE.read_text(encoding="utf-8")), measure("--types" in argv)
    bad = worse(now, known)
    if "--update" in argv:
        known = better(now, known)
        write(known)
    print("\n".join(bad) or f"within the limits; the list still holds {sum(map(len, known['functions'].values()))} functions, {len(known['files'])} files, {len(known['imports'])} imports, "
                            f"{sum(sum(v.values()) for v in known['rules'].values())} findings of ruff and {sum(known['types'].values())} of pyright")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
