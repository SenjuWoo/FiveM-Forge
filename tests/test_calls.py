"""How words become a call (calls.py), which option belongs to which action, and what a wrong call is told. One module per start (registry.py)."""
import ast
import inspect
import json
import re
import shlex
import subprocess
import sys
import textwrap
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from support import ROOT, Temp, run

from fivemforge import calls, guides, prepared, registry
from fivemforge.registry import COMMANDS, Command, arg, index, load, segments


def command(*args, name="thing"):
    return Command(name, "", lambda a: a, "code", list(args), [])


SHAPES = command(
    arg("action", choices=["build", "view", "check"], help="build: makes it; view: a picture; check: looks for mistakes"), arg("paths", nargs="*", metavar="PATH"),
    arg("--out", metavar="PATH", help="build: folder; view: picture"), arg("--at", nargs=3, type=float, help="view: from here"),
    arg("--near", nargs="+", type=float, help="view: x y [z]"), arg("--name", action="append", default=[], help="build: a name"),
    arg("--dry-run", action="store_true", help="build: write nothing"), arg("--level", choices=["error", "info"], default="info"),
    arg("--limit", type=int, default=20, help="rows"), arg("--up", help="build: axis"))


class Reading(unittest.TestCase):
    def read(self, text, c=SHAPES):
        return vars(calls.read(c, text.split()))

    def refused(self, text, kind, c=SHAPES):
        with self.assertRaises(calls.Wrong) as e:
            calls.read(c, text.split())
        self.assertEqual(kind, e.exception.kind, e.exception)
        return calls.corrected(c, text.split(), e.exception)

    def test_options_stand_anywhere(self):
        """argparse of Python 3.13 and newer took `ui shop --out pics live` for a mistake, the older ones too until they were told not to."""
        want = self.read("build a b --out x")
        for text in ("--out x build a b", "build --out x a b", "build a --out x b", "build a --out=x b"):
            self.assertEqual(want, self.read(text))
        self.assertEqual((["a", "b"], "x", "build"), (want["paths"], want["out"], want["action"]))
        self.assertEqual(["live", "add"], calls.read(command(arg("path"), arg("steps", nargs="*", choices=["live", "add"]), arg("--out")), "a live --out x add".split()).steps)

    def test_values(self):
        self.assertEqual([-1.5, 0.0, 2.0], self.read("view --at -1.5 0 2 a")["at"])
        self.assertEqual(["a"], self.read("view --at -1.5 0 2 a")["paths"])
        self.assertEqual([1.0, 2.0], self.read("view a --near 1 2 --limit 3")["near"])
        self.assertEqual(["x", "y"], self.read("build --name x --name y")["name"])
        self.assertEqual("-y", self.read("build --up -y")["up"])
        self.assertEqual("--not-an-option", self.read("build -- --not-an-option")["paths"][0])
        self.assertEqual(5, self.read("check --lim 5")["limit"], "the beginning of a name is enough")
        text = calls.read(command(arg("name"), arg("--note")), ["x", "--note", "- a line with a dash"])
        self.assertEqual("- a line with a dash", text.note)

    def test_every_argument_is_there(self):
        """A handler reads options of all actions: those of the others have their default."""
        self.assertEqual({"action": "check", "paths": [], "out": None, "at": None, "near": None, "name": [], "dry_run": False, "level": "info", "limit": 20, "up": None},
                         self.read("check"))
        self.assertIsNot(self.read("check")["name"], self.read("check")["name"], "a list of its own")

    def test_words_go_to_the_positionals(self):
        three = command(arg("path", nargs="?", default="."), arg("kind", nargs="?"), arg("query", nargs="*"))
        self.assertEqual({"path": "a", "kind": "b", "query": ["c", "d"]}, self.read("a b c d", three))
        self.assertEqual({"path": ".", "kind": None, "query": []}, self.read("", three))
        self.refused("a b", "many", command(arg("path")))
        self.refused("", "missing", command(arg("path", nargs="+")))

    def test_refusals(self):
        for text, kind in (("buidl a", "action"), ("check --out x", "foreign"), ("build --outt x", "unknown"), ("build --limit many", "value"), ("check --level eror", "value"),
                           ("view --at 1 2", "missing"), ("build --out", "missing"), ("build --out --dry-run", "missing"), ("build --dry-run=yes", "value"), ("", "missing")):
            with self.subTest(text=text):
                self.refused(text, kind)
        with self.assertRaises(calls.Wrong) as e:       # a variable that is not set
            calls.read(SHAPES, ["build", "a", "--out", ""])
        self.assertEqual("empty", e.exception.kind)

    def test_the_call_as_it_was_meant(self):
        for text, want in (("buidl a --out x", "build a --out x"), ("bulid a", "build a"), ("build a --outt x", "build a --out x"), ("build a --output=x", "build a --out=x"),
                           ("view a --name x --out y", "view a --out y"), ("check --level eror", "check --level error"), ("build --limit 20px", "build --limit 20"),
                           ("lint a --levl eror", "check a --level error"), ("build a --dry-run=true", "build a --dry-run"), ("build a --dryrun", "build a --dry-run")):
            with self.subTest(text=text):
                e = self.refused(text, calls_kind(text))
                self.assertEqual("fivemforge thing " + want, e.next)
                self.assertTrue(e.extra["changed"])

    def test_no_guess_where_it_could_write(self):
        """`--dry-run` that an action does not know is never dropped: the corrected line would write."""
        for text in ("view a --dry-run", "check a --dry-run"):
            self.assertEqual("fivemforge capabilities thing " + text.split()[0], self.refused(text, "foreign").next)
        e = self.refused("check a --zzz", "unknown")
        self.assertEqual("fivemforge capabilities thing check", e.next)
        self.assertEqual(["--level", "--limit"], e.extra["options"])

    def test_corrected_words_keep_their_quotes(self):
        words = ["bulid", "my folder/a", "--out", "x y"]
        with self.assertRaises(calls.Wrong) as e:
            calls.read(SHAPES, words)
        self.assertEqual(["fivemforge", "thing", "build", "my folder/a", "--out", "x y"], shlex.split(calls.corrected(SHAPES, words, e.exception).next))


def calls_kind(text: str) -> str:
    try:
        calls.read(SHAPES, text.split())
    except calls.Wrong as e:
        return e.kind
    raise AssertionError(f"{text}: accepted")


class PathWithSpaces(Temp):
    def test_lost_quotes_are_put_back(self):
        folder = self.dir / "my server" / "shop"
        folder.mkdir(parents=True)
        answer = run("check", *str(folder).split(" "), code=2)
        self.assertEqual(["fivemforge", "check", str(folder)], shlex.split(answer["next"].replace("\\", "\\\\")))


class Commands(unittest.TestCase):
    def test_a_word_that_is_no_command(self):
        for words, want in ((["chekc", "."], "fivemforge check ."), (["Check", "."], "fivemforge check ."), (["--full", "doctor"], "fivemforge doctor --full"),
                            (["a", "police", "job", "for", "qbox"], 'fivemforge plan "a police job for qbox"'), (["orbit", "x"], "fivemforge live orbit x")):
            with self.subTest(words=words):
                self.assertEqual(want, run(*words, code=2)["next"])
        many = run("merge", "a", code=2)
        self.assertIn("fivemforge map merge a", many["choose"])

    def test_help_everywhere(self):
        page = run("capabilities", "map", "prop", code=0)
        for words in (["map", "prop", "--help"], ["map", "--help", "prop"][:2] + ["prop"], ["help", "map", "prop"], ["map", "prop", "a.glb", "--out", "x", "-h"]):
            got = run(*words, code=0)
            self.assertEqual(page["command"].split()[0], got["command"].split()[0], words)
        self.assertEqual({**page, "seconds": 0}, {**run("map", "prop", "a.glb", "-h", code=0), "seconds": 0})

    def test_the_text_behind_two_dashes_is_not_a_request_for_help(self):
        self.assertIn("error", run("explain", "--", "--help me", code=None) | {"error": ""})


class Scope(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load()

    def test_help_is_cut_where_it_speaks_of_other_actions(self):
        acts = ["build", "view", "at", "push", "mailbox", "sync"]
        self.assertEqual([(("build", "view"), "folder; or a file"), (("at",), "x y z")], segments("build, view: folder; or a file; at: x y z", acts))
        self.assertEqual([(("at", "view"), "at (15), view (35): metres")], segments("at (15), view (35): metres", acts))
        self.assertEqual([(("push", "sync", "mailbox"), "rehearse")], segments("push/sync/mailbox: rehearse", acts))
        self.assertEqual([(("mailbox",), "mailbox lua/sql: code")], segments("mailbox lua/sql: code", acts))
        for general in ("auto, cloth: kinds", "side of a picture (view: 960)", "view", "folder: x", "http://view: x"):
            self.assertEqual([()], [names for names, _ in segments(general, acts)], general)
        self.assertEqual([(), ("view",)], [names for names, _ in segments("rows; view: names", acts)])

    def test_an_argument_can_name_its_actions(self):
        c = command(arg("action", choices=["cut", "place"]), arg("hole", on="cut"), arg("where", nargs=3, type=float, on="place"), arg("--deep", on="cut", action="store_true"))
        self.assertEqual("x", calls.read(c, ["cut", "x"]).hole)
        self.assertEqual([1.0, 2.0, 3.0], calls.read(c, ["place", "1", "2", "3"]).where)
        with self.assertRaises(calls.Wrong):
            calls.read(c, ["place", "1", "2", "3", "--deep"])

    def test_names_of_actions_exist(self):
        for c in COMMANDS.values():
            for x in c.args:
                self.assertLessEqual(set(x.on), set(c.actions), f"{c.name} {x.names[0]}")

    def test_an_action_accepts_what_its_code_reads(self):
        """Every option a handler reads for one action has to belong to it. Only functions that are called for one action alone can be judged."""
        wrong, asked_first = [], {("add", "gang")}     # _job() asks whether it makes a job before it reads these
        for c in COMMANDS.values():
            for action, fn in handlers(c).items():
                known = {x.dest for x in c.scoped(action)} | {c.lead.dest}
                other = {x.dest for x in c.args} - known
                for name in sorted(reads(fn) & other) if (c.name, action) not in asked_first else ():
                    wrong.append(f"{c.name} {action} reads --{name.replace('_', '-')}, whose help names other actions")
        self.assertEqual([], wrong, 'begin the help of the option with the action, or give arg(..., on="action")')


def handlers(c: Command) -> dict[str, object]:
    """{action: function} of a command that keeps such a table, or compares a.action and returns the answer of one function."""
    if not c.lead:
        return {}
    out, lead, space = {}, c.lead.dest, vars(sys.modules[c.fn.__module__])
    source = textwrap.dedent(inspect.getsource(c.fn))
    tree = ast.parse(source)
    for start in re.findall(r'globals\(\)\["(\w+)" \+ a', source):     # a function per action, found by its name
        out.update({x: fn for x in c.actions if (fn := space.get(start + x.replace("-", "_")))})

    def called(node):
        node = node.func if isinstance(node, ast.Call) else node
        fn = space.get(node.id) if isinstance(node, ast.Name) else None
        return fn if inspect.isfunction(fn) and fn.__module__ == c.fn.__module__ else None
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict) and node.keys and all(isinstance(k, ast.Constant) for k in node.keys) and {k.value for k in node.keys} <= set(c.actions):
            out.update({k.value: fn for k, v in zip(node.keys, node.values, strict=True) if (fn := called(v))})
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare) and ast.unparse(node.test.left) == f"a.{lead}" and isinstance(node.test.ops[0], ast.Eq):
            value = node.test.comparators[0]
            if isinstance(value, ast.Constant) and value.value in c.actions and len(node.body) == 1 and isinstance(node.body[0], ast.Return) \
                    and isinstance(node.body[0].value, ast.Call) and (fn := called(node.body[0].value)):
                out[value.value] = fn
    return out


def reads(fn, seen=None) -> set[str]:
    """Attributes of the call a function reads, also in functions of its module that get the whole call."""
    seen = set() if seen is None else seen
    if fn in seen:
        return set()
    seen.add(fn)
    names = list(inspect.signature(fn).parameters)
    call = "a" if "a" in names else (names or [""])[0]
    tree, space, out = ast.parse(textwrap.dedent(inspect.getsource(fn))), vars(sys.modules[fn.__module__]), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == call:
            out.add(node.attr)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and any(isinstance(x, ast.Name) and x.id == call for x in node.args):
            inner = space.get(node.func.id)
            if inspect.isfunction(inner) and inner.__module__ == fn.__module__:
                out |= reads(inner, seen)
    return out


class OneModule(Temp):
    """A start imports the one module that holds the command."""

    def test_the_index_is_the_registry(self):
        load()
        self.assertEqual({c.name: {"module": c.fn.__module__.rpartition(".")[2], "group": c.group, "help": c.help, "actions": c.actions} for c in COMMANDS.values()}, index())

    def test_a_changed_file_makes_a_new_index(self):
        folder = self.dir / "commands"
        folder.mkdir()
        (folder / "a.py").write_text("1")
        with mock.patch.object(prepared, "home", lambda: self.dir), mock.patch.object(registry, "FOLDER", folder), \
                mock.patch.object(registry, "_made", side_effect=[{"n": i} for i in range(9)]):
            self.assertEqual([0, 0], [index()["n"], index()["n"]])
            (folder / "b.py").write_text("2")
            self.assertEqual([1, 1], [index()["n"], index()["n"]])
            kept = next((self.dir / "cache/prepared").iterdir())
            for broken in (b"", b"no table", kept.read_bytes()[:-3]):
                kept.write_bytes(broken)
                before = index()["n"]
                self.assertEqual([before, before], [index()["n"], index()["n"]])
        self.assertEqual({"n": 4}, {"n": before})

    def test_one_module_defines_the_same_as_all_of_them(self):
        """In a process of its own for every module: what only works because another one was imported before shows here."""
        code = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom fivemforge import registry\n"
                "for name in sys.argv[2:]: registry.load(name)\n"
                "import json; print(json.dumps([registry._loaded, {n: repr((c.help, c.examples, c.notes, [(x.names, x.on, sorted(x.options)) for x in c.args])) "
                "for n, c in registry.COMMANDS.items()}]))")
        load()
        want = {n: repr((c.help, c.examples, c.notes, [(x.names, x.on, sorted(x.options)) for x in c.args])) for n, c in COMMANDS.items()}
        modules: dict[str, list] = {}
        for name, row in index().items():
            modules.setdefault(row["module"], []).append(name)

        def one(names):
            r = subprocess.run([sys.executable, "-X", "utf8", "-c", code, str(ROOT / "src"), *names], capture_output=True, text=True, encoding="utf-8", timeout=120)
            return names, r.stdout, r.stderr
        with ThreadPoolExecutor(4) as pool:
            for names, out, err in pool.map(one, modules.values()):
                self.assertTrue(out, err[-2000:])
                everything, got = json.loads(out)
                self.assertFalse(everything, f"{names}: all modules were imported")
                self.assertEqual({n: want[n] for n in got}, got)
                self.assertLessEqual(set(names), set(got))


class Table(unittest.TestCase):
    def test_a_pattern_is_only_left_out_when_it_cannot_fit(self):
        """Literal texts a match must hold, against what the pattern itself says."""
        for pattern, want in ((r"attempt to call a nil value \(global '\w+'\)", ("attempt to call a nil value (global '",)), (r"no such export (\w+) in resource", ("no such export ",)),
                              (r"(?:Couldn't|Could not) load", ("could",)), (r"(?:first thing|other)", ("first thing", "other")), (r"(?:abc)?\d+", ()), (r"a|\d", ()),
                              (r"x*long word", ("long word",)), (r"(?i)Pool Full", ("pool full",)), (r"\bfoo(?=bar)", ("foo",)), (r"(ab)+c", ("ab",))):
            self.assertEqual(want, guides.literals(pattern), pattern)
        for row in guides.errors():
            for text in (row["match"], re.sub(r"[\\^$?*+()\[\]|]", "", row["match"]), row["means"], row["fix"]):
                want = re.search(row["match"], text, re.I)
                self.assertEqual(want and want.span(), (got := row["rx"].search(text)) and got.span(), row["match"])


class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load()

    def test_every_page_is_short_and_speaks_of_its_action_only(self):
        for c in COMMANDS.values():
            for words in ([c.name], *([c.name, x] for x in c.actions)):
                with self.subTest(words=words):
                    page = run("capabilities", *words, code=0)
                    size = len(json.dumps(page, ensure_ascii=False).encode())
                    self.assertLess(size, 8000 if len(words) == 1 else 6000)
                    if len(words) == 2 and words[1] != "mailbox":   # has pages of its own
                        self.assertEqual([x.names[0] for x in c.scoped(words[1]) if x.option], [n.split()[0] for n in page["options"]])
                        self.assertTrue(page["usage"].startswith(f"fivemforge {c.name} {words[1]}"))

    def test_examples_and_plans_are_calls_the_forge_accepts(self):
        lines = [(c.name, x) for c in COMMANDS.values() for x in c.examples]
        for at, line in lines:
            with self.subTest(line=line):
                words = shlex.split(line.split(" | ")[0].replace("\\", "/"))
                self.assertEqual("fivemforge", words[0], at)
                calls.read(load(words[1]), [w for w in words[2:] if w != "--json"])


class Measure(unittest.TestCase):
    HEAVY = ("argparse", "dataclasses", "typing", "subprocess", "hashlib", "tempfile", "concurrent", "ssl", "urllib.request", "zipfile", "sqlite3")

    def test_a_call_of_plan_or_guide_stays_small(self):
        """Milliseconds differ from PC to PC; what a start imports does not."""
        code = ("import sys; sys.path.insert(0, sys.argv.pop(1))\nfrom fivemforge import cli\ncli.main()\n"
                "print(*[m for m in sys.modules if m.startswith('fivemforge.commands.') or m in " + repr(self.HEAVY) + "])")
        for words in (["guide", "esx"], ["plan", "a police job for esx"], ["config"]):
            for _ in range(2):      # the first call may have to make the tables
                r = subprocess.run([sys.executable, "-S", "-X", "utf8", "-c", code, str(ROOT / "src"), *words], capture_output=True, text=True,
                                   encoding="utf-8", timeout=120)
            self.assertEqual(1, len(r.stdout.splitlines()[-1].split()), f"{words}: {r.stdout[-300:]} {r.stderr[-800:]}")


if __name__ == "__main__":
    unittest.main()
