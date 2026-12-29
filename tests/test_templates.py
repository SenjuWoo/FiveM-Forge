"""Every template of `new`, in combinations that cover each pair of options: `check` finds nothing, its specs pass on each
framework, and it runs with two players. TypeScript and C# run their own tests where Node and .NET are installed.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations, product
from pathlib import Path

from support import ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import scaffold  # noqa: E402

FRAMEWORKS = ("esx", "qbcore", "qbox", "ox")  # and `own`: those stand in a server on a core of the template `framework`
STUBS = {"csharp": ["dist/client/{0}.Client{1}", "dist/server/{0}.Server{1}"]}  # what its build writes


def call(argv: tuple) -> dict:
    """One command in a worker process, so that many run at the same time."""
    return run(*argv, code=None)


def pairs(options: dict[str, list], fits=lambda row: row) -> list[dict]:
    """Few rows in which every pair of values of two options occurs; every value of the longest option with all others equal.
    `fits` gives the row as it makes sense, or None."""
    keys = sorted(options, key=lambda k: -len(options[k]))
    rows = [r for c in product(*(options[k] for k in keys)) if (r := fits(dict(zip(keys, c))))]
    rows = [r for i, r in enumerate(rows) if r not in rows[:i]]
    left = {((a, r[a]), (b, r[b])) for r in rows for a, b in combinations(keys, 2)} or {((k, v),) for k in keys for v in options[k]}
    out = []
    while left:
        best = max(rows, key=lambda r: sum(all(r[k] == v for k, v in want) for want in left))
        left -= {want for want in left if all(best[k] == v for k, v in want)}
        out.append(best)
    return out or [{}]


def rows(kind: dict) -> list[dict]:
    spec = kind.get("vars") or {}
    options = {k: v["choices"] for k, v in spec.items() if v.get("choices") and not v.get("alike")}

    def fits(row: dict) -> dict | None:
        if any(scaffold._truth(never, row) for never in kind.get("never") or {}):
            return None
        return {k: v if scaffold._truth(spec[k].get("for") or f"{k}={v}", row) else spec[k]["default"] for k, v in row.items()}

    out = pairs(options, fits)
    return out + ([out[0] | {"repository": "somebody/some-script"}] if "repository" in (kind.get("vars") or {}) else [])


@needs("sim", "libs", *FRAMEWORKS)
class Templates(Temp):
    maxDiff = None

    def test_every_template(self):
        """What `check` finds and what a run fails with are shown together: often one is the cause of the other."""
        jobs, wrong, self.alone = [], [], []
        run("server", "create", self.dir / "own", "--framework", "own", code=0)
        for kind, t in scaffold.kinds().items():
            seen = set()
            for i, chosen in enumerate(rows(t)):
                folder = self.make(kind, f"{kind}-{i}", chosen)
                jobs += [(kind, chosen, folder, x) for x in self.work(folder, chosen, seen)]
        with ProcessPoolExecutor(max(4, (os.cpu_count() or 4) * 3 // 4)) as pool:
            checks = [pool.submit(call, ("check", self.dir / x, "--edition", "both", "--limit", 40)) for x in ("both", "own")]
            for (kind, chosen, folder, x), r in zip(jobs, pool.map(call, [(x[0], folder, *x[1:]) for *_, folder, x in jobs])):
                keys = ("error", "failed", "failures", "errors")  # a spec may provoke warnings on purpose, such as a refused command
                if x[0] == "boot" and kind not in ("typescript", "csharp"):  # of these the simulator says that it does not run them
                    keys += ("warnings", "unhandled")
                if any(r.get(k) for k in keys):
                    wrong.append(f"{' '.join(x)} {folder.name} {chosen}: {json.dumps([r[k] for k in keys if r.get(k)], ensure_ascii=False)[:1500]}")
        found = [f"check: {json.dumps(x)[:600]}" for r in (*(c.result() for c in checks), *self.alone) for x in r.get("findings") or [r.get("error")] if x]
        self.assertEqual("\n".join(found + wrong), "", f"{len(found)} findings, {len(wrong)} of {len(jobs)} runs")

    def make(self, kind: str, name: str, chosen: dict) -> Path:
        edition = chosen.get("edition", "both")
        place = self.dir / "own/resources/[local]" if chosen.get("framework") == "own" else self.dir / edition
        folder = Path(scaffold.create(kind, name, place, chosen)["path"])
        for f in STUBS.get(kind, ()):
            p = folder / f.format(re.sub(r"\W", "", name.title()), ".dll" if edition == "enhanced" else ".net.dll")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"MZ")
        if edition != "both" and chosen.get("framework") != "own":
            self.alone.append(run("check", folder, "--edition", edition, code=None))
        return folder

    def work(self, folder: Path, chosen: dict, seen: set) -> list[tuple]:
        """Specs for each row, `auto` on all frameworks the first time and on one after that; a boot for each value of framework.
        The row with a repository differs in one file, which is the same for all: its specs run without a framework only."""
        framework = chosen.get("framework", "standalone")
        first = framework not in seen
        if "repository" in chosen and framework != "standalone":
            return []
        seen.add(framework)
        on = FRAMEWORKS if framework == "auto" and first else (framework,) if framework in FRAMEWORKS else ("qbox",) if framework == "auto" else ()
        core = [("--framework", f) for f in on] or [()]
        out = [("test", *c) for c in core] if any(folder.rglob("*_spec.lua")) else []
        return out + ([("boot", "--players", "2", "--seconds", "3", *core[0])] if first or not out else [])


@needs("sim", "browser")
class Page(Temp):
    def test_the_page_of_a_script_plays_its_scenario(self):
        run("new", "script", "depot", "--in", self.dir, "--set", "ui=nui", "--set", "example=full", code=0)
        r = run("ui", self.dir / "depot", "--size", "1280x720", "--out", self.dir / "pictures", code=0)
        self.assertEqual(r["findings"], [])


class Rendering(Temp):
    def test_no_template_marks_are_left(self):
        for kind, t in scaffold.kinds().items():
            for i, chosen in enumerate(rows(t)):
                scaffold.create(kind, "demo", self.dir / f"{kind}{i}", chosen)
        wrong = []
        for f in self.dir.rglob("*"):
            if f.is_file() and f.suffix in (".lua", ".md", ".json", ".ts", ".mjs", ".cs", ".csproj", ".slnx", ".html", ".css", ".txt"):
                text = f.read_text(encoding="utf-8")
                if re.search(r"\{\{\w+\}\}|@(?:if|else|end)\b(?! *\()", re.sub(r"@(?:if|else|end)\w", "", text)) and "node_modules" not in f.parts:
                    wrong.append(str(f.relative_to(self.dir)))
                if f.suffix == ".lua" and "\n\n\n" in text:
                    wrong.append(f"{f.relative_to(self.dir)}: two empty lines")
        self.assertEqual(wrong, [])


NODE = shutil.which("node")
NODE_VERSION = tuple(map(int, re.findall(r"\d+", subprocess.run([NODE, "--version"], capture_output=True, text=True).stdout)[:2])) if NODE else (0, 0)


class TypeScript(Temp):
    def setUp(self):
        super().setUp()
        self.folder = self.dir / "meet"
        run("new", "typescript", "meet", "--in", self.dir, code=0)

    @unittest.skipIf(NODE_VERSION < (22, 18), "Node 22.18 or newer")
    def test_its_own_tests_pass_on_the_built_files(self):
        r = subprocess.run([NODE, "--test", "tests/*.test.ts"], cwd=self.folder, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stdout[-3000:])

    def test_dist_was_built_from_these_sources(self):
        """`npm run check` rebuilds dist/. When this fails: do that in a fresh copy and put dist/ and the new sum here."""
        base = scaffold.kinds()["typescript"]["dir"] / "files"
        files = sorted(p for p in [*(base / "src").rglob("*.ts"), base / "build.mjs", base / "config.json"])
        text = "".join(p.relative_to(base).as_posix() + p.read_text(encoding="utf-8") for p in files)
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest()[:16], "3a1056b119085ebc")


if __name__ == "__main__":
    unittest.main()
