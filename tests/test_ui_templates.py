"""The templates ui, hud and loading-screen: every combination passes check and its specs, and its page plays its scenarios."""

import importlib.util
import json
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor

from support import ROOT, Temp, needs, ready, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import scaffold  # noqa: E402

UI = [("ui", kind, stack) for kind in ("panel", "tablet", "shop", "dialog") for stack in ("vanilla", "react")]
ALL = [*UI, ("hud",), ("loading-screen",)]


def builder():
    spec = importlib.util.spec_from_file_location("build_ui_templates", ROOT / "tests/build_ui_templates.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Templates(Temp):
    def make(self, template, kind=None, stack=None, *more):
        options = [f"--set=kind={kind}", f"--set=stack={stack}"] if kind else []
        name = "_".join(x.replace("-", "_") for x in (template, kind, stack) if x)
        run("new", template, name, "--in", self.dir, *options, *more, code=0)
        return self.dir / name

    def test_check_finds_nothing(self):
        for t in ALL:
            with self.subTest(t):
                self.assertEqual(run("check", self.make(*t), "--edition", "both", code=0)["findings"], [])

    @needs("sim")
    def test_specs_pass(self):
        for t in ALL:
            with self.subTest(t):
                r = run("test", self.make(*t), code=0)
                self.assertGreaterEqual(r["passed"], 3)

    @needs("sim", "libs", "esx", "qbcore", "qbox", "ox")
    def test_the_shop_takes_money_of_each_framework(self):
        for framework in ("esx", "qbcore", "qbox", "ox"):
            with self.subTest(framework):
                run("test", self.make("ui", "shop", "vanilla", f"--set=framework={framework}", "--force"), "--framework", framework, code=0)
        run("test", self.make("ui", "shop", "vanilla", "--set=framework=auto", "--force"), "--framework", "qbox", code=0)

    @needs("browser", "sim")
    def test_pages_play_their_scenarios(self):
        jobs = [(self.make(*t), "legacy") for t in ALL]
        if ready("browser-enhanced"):
            jobs += [(path, "enhanced") for path, _ in jobs if path.name in ("ui_panel_vanilla", "ui_shop_react", "hud")]
        sizes = ["1920x1080", "3440x1440", "1280x720", "2560x1440"]

        def play(i, path, edition):
            argv = [
                sys.executable,
                "-m",
                "fivemforge",
                "ui",
                str(path),
                "--out",
                str(self.dir / f"out{i}"),
                "--size",
                sizes[i % 4],
                "--edition",
                edition,
            ]
            return json.loads(subprocess.run(argv, capture_output=True, env=dict(os.environ, PYTHONPATH=str(ROOT / "src")), timeout=240).stdout)

        with ThreadPoolExecutor(3) as pool:
            for (path, edition), r in zip(jobs, pool.map(play, range(len(jobs)), *zip(*jobs))):
                with self.subTest(path.name, edition=edition):
                    self.assertEqual((r["ok"], r["findings"], [s["name"] for s in r["scenarios"] if not s["ok"]]), (True, [], []), r)

    def test_react_pages_are_built_from_these_sources(self):
        build = builder()
        for kind in build.KINDS:
            with self.subTest(kind):
                part = build.part(kind)
                self.assertEqual(
                    json.loads((part / "part.json").read_text(encoding="utf-8"))["built_from"],
                    build.digest(kind),
                    "run python tests/build_ui_templates.py",
                )
                made, _ = scaffold.files("ui", "my-page", {"kind": kind, "stack": "react", "title": "Mine"})
                for f in (part / "files/web/built").rglob("*.js"):
                    self.assertEqual(made["web/built/" + f.relative_to(part / "files/web/built").as_posix()], f.read_bytes(), f.name)

    def test_only_react_brings_node_files(self):
        for _, kind, stack in UI:
            files = {str(f.relative_to(self.dir).as_posix()) for f in self.make("ui", kind, stack).rglob("*") if f.is_file()}
            self.assertEqual(any(f.endswith("package.json") for f in files), stack == "react")
            self.assertFalse([f for f in files if "node_modules" in f])


if __name__ == "__main__":
    unittest.main()
