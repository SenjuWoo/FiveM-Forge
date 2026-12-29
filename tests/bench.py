"""The benchmark of `check`, and of `audit` in backdoors.txt: small resources with one planted bug each, and the same resources without it.

    python tests/bench.py              what is found, what is missed, what is said about correct code
    python tests/bench.py -k NAME      only the cases whose name contains this, with every finding
    python tests/bench.py --write      write the score down (fixtures/bench/score.json)

fixtures/bench/*.txt hold the cases. A case begins with `=== name | kind | what is wrong`, a file of it with `--- path tag ...`.
The tags qb, ox and esx add the usual first line and dependencies, shared and page only tell the reader what a file is. A line
behind `-<<` stands only in the wrong version, one behind `+>>` only in the right one. A case without such lines is correct code.

A bug counts as found when a rule speaks about the wrong version and is silent about the right one.
"""
import argparse
import json
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = HERE / "fixtures" / "bench"
SCORE = CASES / "score.json"
sys.path.insert(0, str(HERE.parent / "src"))

FIRST = {"qb": "local QBCore = exports['qb-core']:GetCoreObject()", "esx": "ESX = exports.es_extended:getSharedObject()"}
NEEDS = {
    "qb": ["dependency 'qb-core'"],
    "esx": ["dependency 'es_extended'"],
    "ox": ["shared_script '@ox_lib/init.lua'", "dependencies { 'ox_lib', 'ox_inventory', 'oxmysql', 'qbx_core' }", "server_script '@oxmysql/lib/MySQL.lua'"],
}
ENTRY = {
    "config.lua": "shared_script 'config.lua'",
    "client.lua": "client_script 'client.lua'",
    "server.lua": "server_script 'server.lua'",
    "server.js": "server_script 'server.js'",
    "web/index.html": "ui_page 'web/index.html'\nfiles { 'web/index.html' }",
    "web/app.js": "file 'web/app.js'",
}


@dataclass
class Case:
    name: str
    kind: str
    what: str
    files: list[tuple[str, set[str], list[str]]]

    @property
    def planted(self) -> bool:
        return any(line[:3] in ("-<<", "+>>") for _, _, lines in self.files for line in lines)

    def build(self, root: Path, wrong: bool) -> Path:
        """Writes the wrong or the right version as resource root/<name>."""
        skip, keep = ("+>>", "-<<") if wrong else ("-<<", "+>>")
        tags = set().union(*(t for _, t, _ in self.files))
        texts = {}
        for rel, own, lines in self.files:
            first = [FIRST[t] for t in FIRST if t in own]
            texts[rel] = "\n".join([*first, *(x[3:] if x.startswith(keep) else x for x in lines if not x.startswith(skip)), ""])
        if "fxmanifest.lua" not in texts:
            head = ["fx_version 'cerulean'", "game 'gta5'", "version '1.0.0'"]
            texts["fxmanifest.lua"] = "\n".join([*head, *(x for t in NEEDS if t in tags for x in NEEDS[t]), *(ENTRY[f] for f in ENTRY if f in texts), ""])
        for rel, text in texts.items():
            path = root / self.name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        return root / self.name


def cases(file: str = "*") -> list[Case]:
    out = []
    for path in sorted(CASES.glob(f"{file}.txt")):
        for block in re.split(r"^=== ", path.read_text(encoding="utf-8"), flags=re.M)[1:]:
            head, *files = re.split(r"^--- ", block, flags=re.M)
            name, kind, what = (x.strip() for x in head.split("|", 2))
            parsed = [f.rstrip("\n").split("\n") for f in files]
            out.append(Case(name, kind, what, [(h[0].split()[0], set(h[0].split()[1:]), h[1:]) for h in parsed]))
    names = [c.name for c in out]
    if len(set(names)) != len(names):
        raise SystemExit(f"two cases with one name: {sorted({n for n in names if names.count(n) > 1})}")
    return out


def judge(chosen: list[Case], folder: Path) -> dict[str, dict[str, list[dict]]]:
    """{'wrong' or 'right': {case: findings of check}}. All resources of a version are read in one run, as on a server."""
    from fivemforge import audit, frameworks, lint, simrun
    from fivemforge.resources import locate

    out = {}
    for version in ("wrong", "right"):
        for case in chosen:
            case.build(folder / version / "resources", version == "wrong")
        root, found = locate(str(folder / version / "resources"))
        others, _ = simrun.with_dependencies(found, frameworks.library_dirs(None), [])
        out[version] = {case.name: [] for case in chosen}
        foreign = {c.name for c in chosen if c.kind == "backdoor"}  # what `audit` is for
        for f in lint.run([r for r in found if r.name not in foreign], others, "legacy", root).findings:
            out[version][f["resource"]].append(f)
        for name in foreign:
            out[version][name] = [{**f, "level": "warning" if f["level"] == "medium" else "error", "message": f.get("detail", "")} for f in audit.scan(root / name).findings]
    return out


def score(chosen: list[Case], said: dict) -> dict:
    """What a score file holds: the rules that found a case, and the rules that spoke about correct code (infos do not count)."""
    found, false = {}, {}
    for case in chosen:
        wrong, right = ({f["rule"] for f in said[v][case.name]} for v in ("wrong", "right"))
        if case.planted and wrong - right:
            found[case.name] = sorted(wrong - right)
        if loud := sorted({f["rule"] for f in said["right"][case.name] if f["level"] != "info"}):
            false[case.name] = loud
    return {"found": found, "false": false}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("-k", default="", help="only cases whose name contains this, with every finding")
    p.add_argument("--write", action="store_true", help="write the score down")
    a = p.parse_args()
    chosen = [c for c in cases() if a.k in c.name]
    folder = Path(tempfile.mkdtemp(prefix="forge-bench-"))
    try:
        said = judge(chosen, folder)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    got = score(chosen, said)
    planted = [c for c in chosen if c.planted]
    for case in chosen:
        if a.k:
            for version in ("wrong", "right") if case.planted else ("right",):
                for f in said[version][case.name]:
                    print(f"{case.name} {version}: {f['level']} {f['rule']} {f['file']}:{f['line']} {f['message']} | {f.get('fix', '')}")
        elif case.planted and case.name not in got["found"]:
            print(f"missed  {case.name}: {case.what}")
    for name, rules in got["false"].items():
        print(f"false   {name}: {', '.join(rules)}")
    print(f"found {len(got['found'])} of {len(planted)} bugs, {len(got['false'])} of {len(chosen)} correct versions with an error or a warning")
    if a.write and not a.k:
        SCORE.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
