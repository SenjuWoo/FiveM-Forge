"""The templates with a page of the kit: every combination passes check and its specs, and its page plays its scenarios."""

import importlib.util
import json
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor

from support import ROOT, Temp, answer, needs, one_browser, ready, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import scaffold

setUpModule = one_browser
BUILT = ("panel", "tablet", "shop", "dialog")  # these come with React too
KINDS = scaffold.kinds()["page"]["vars"]["kind"]["choices"]
UI = [("page", kind, stack) for kind in KINDS for stack in ("vanilla", "react") if stack == "vanilla" or kind in BUILT]
APPS = [("phone-app", content) for content in scaffold.kinds()["phone-app"]["vars"]["content"]["choices"]]
ALL = [*UI, *APPS, ("hud",), ("loading-screen",), ("characters",), ("podcast",), ("phone-game",), ("arcade-game",)]


def builder():
    spec = importlib.util.spec_from_file_location("build_ui_templates", ROOT / "tests/build_ui_templates.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Templates(Temp):
    def make(self, template, kind=None, stack=None, *more):
        options = [f"--set=content={kind}"] if template == "phone-app" else [f"--set=kind={kind}", f"--set=stack={stack}"] if kind else []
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
                self.assertGreaterEqual(r["passed"], 2)

    @needs("sim", "libs", "esx", "qbcore", "qbox", "ox")
    def test_the_shop_takes_money_of_each_framework(self):
        for framework in ("esx", "qbcore", "qbox", "ox"):
            with self.subTest(framework):
                run("test", self.make("page", "shop", "vanilla", f"--set=framework={framework}", "--force"), "--framework", framework, code=0)
        run("test", self.make("page", "shop", "vanilla", "--set=framework=auto", "--force"), "--framework", "qbox", code=0)

    @needs("browser", "sim")
    def test_pages_play_their_scenarios(self):
        jobs = [(self.make(*t), "legacy") for t in ALL]
        if ready("browser-enhanced"):
            jobs += [(path, "enhanced") for path, _ in jobs if path.name in ("page_panel_vanilla", "page_shop_react", "page_inventory_vanilla", "phone_app_shop", "hud")]
        sizes = ["1920x1080", "3440x1440", "1280x720", "2560x1440"]

        def play(i, path, edition):
            return answer("ui", path, "--out", self.dir / f"out{i}", "--size", sizes[i % 4], "--edition", edition)

        with ThreadPoolExecutor(3) as pool:
            for (path, edition), r in zip(jobs, pool.map(play, range(len(jobs)), *zip(*jobs))):
                if not r.get("ok", True) or any(f["rule"] == "loop" for f in r["findings"]):   # a busy PC lets a page wait too long: once more, alone
                    r = play(jobs.index((path, edition)), path, edition)
                with self.subTest(path.name, edition=edition):
                    wrong = [f for f in r["findings"] if f["rule"] not in ("ellipsis", "empty")]  # those two are told, for somebody to look at
                    self.assertEqual((r.get("ok", True), wrong, [s["name"] for s in r["scenarios"] if not s["ok"]]), (True, [], []), r)

    @needs("browser", "sim")
    def test_a_page_that_measures_itself_works_without_animations(self):
        """`transition-duration: 1ms` for everything holds the old size of a letter back until the next frame: whoever measures in between is wrong."""
        r = run("ui", self.make("page", "sign", "vanilla"), "--out", self.dir / "out", "--size", "1280x720", "--reduced-motion", code=0)
        self.assertEqual([], [f for f in r["findings"] if f["rule"] not in ("ellipsis", "empty")])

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
                made, _ = scaffold.files("page", "my-page", {"kind": kind, "stack": "react", "title": "Mine"})
                for f in (part / "files/web/built").rglob("*.js"):
                    self.assertEqual(made["web/built/" + f.relative_to(part / "files/web/built").as_posix()], f.read_bytes(), f.name)

    def test_only_react_brings_node_files(self):
        for _, kind, stack in UI:
            files = {str(f.relative_to(self.dir).as_posix()) for f in self.make("page", kind, stack).rglob("*") if f.is_file()}
            self.assertEqual(any(f.endswith("package.json") for f in files), stack == "react")
            self.assertFalse([f for f in files if "node_modules" in f])


if __name__ == "__main__":
    unittest.main()
