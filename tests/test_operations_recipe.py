"""txrecipe: reading and writing the YAML of a txAdmin recipe, its rules, the run without a network, and recipes made from servers."""

import json
import random
import shutil
import unittest
import zipfile
from pathlib import Path

from support import Temp, needs, run

from fivemforge import frameworks, leaks
from fivemforge.server import txmake, txrecipe
from fivemforge.util import ForgeError

HEAD = "$engine: 3\n$onesync: on\nname: Test\nauthor: me\ndescription: text\n"
CFG = """  - action: write_file
    file: ./server.cfg
    data: |
      {{serverEndpoints}}
      sv_maxClients {{maxClients}}
      sv_licenseKey "{{svLicense}}"
"""


def tree(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


class Yaml(unittest.TestCase):
    GOOD = """# head
one: 1
two: 'it''s # no remark'   # a remark
"quoted key": "line\\nnext \\u00e4"
none:
empty: ''
word: yes
flag: true
half: 1.5
folded: >-
  folded
  text

  new
keep: |
  one
    two

  three
list:
- item
-   first: 1
    more: [1, 'two', three]
- - deep
url: https://example.com/a#b
"""

    def test_reads(self):
        got = txrecipe.load(self.GOOD)
        self.assertEqual(
            {
                "one": 1,
                "two": "it's # no remark",
                "quoted key": "line\nnext ä",
                "none": None,
                "empty": "",
                "word": "yes",
                "flag": True,
                "half": 1.5,
                "folded": "folded text\nnew",
                "keep": "one\n  two\n\nthree\n",
                "list": ["item", {"first": 1, "more": [1, "two", "three"]}, ["deep"]],
                "url": "https://example.com/a#b",
            },
            got,
        )
        self.assertEqual(4, got.lines["quoted key"], "every key knows its line")
        self.assertEqual(got, txrecipe.load(self.GOOD.replace("\n", "\r\n")))

    def test_refuses_and_names_the_line(self):
        for text, line in (
            ("one: 1\n\ttwo: 2\n", 2),
            ("one: 1\none: 2\n", 2),
            ("one: 'open\n", 1),
            ("one:\n  - 1\n two: 2\n", 3),
            ("one: [1, 2\n", 1),
            ("one: [1, {two: 3}]\n", 1),
            ("one: &name 1\ntwo: *name\n", 1),
            ("one: two: three\n", 1),
        ):
            with self.subTest(text), self.assertRaises(ForgeError) as e:
                txrecipe.load(text)
            self.assertRegex(str(e.exception), rf"line {line}\b")

    def test_what_it_writes_it_reads(self):
        r = random.Random(3)
        bits = [
            "word",
            " ",
            "\n",
            "  ",
            "#",
            ": ",
            "- ",
            "'",
            '"',
            "\\",
            "{{name}}",
            "|",
            "\t",
            "ä",
            "\U0001f600",
            "true",
            "0",
            "\u2028",
            "\r\n",
            "%",
            "\n\n",
            "---",
        ]
        for _ in range(1500):
            text = "".join(r.choice(bits) for _ in range(r.randrange(1, 14)))
            doc = txrecipe.dump({"name": text}, [{"action": "write_file", "file": "./file", "data": text}])
            got = txrecipe.load(doc)
            self.assertEqual((text, text), (got["name"], got["tasks"][0]["data"]), doc)


class Recipes(Temp):
    def recipe(self, tasks: str, head: str = HEAD) -> Path:
        return self.write("recipe.yaml", f"{head}tasks:\n{tasks}")

    def rules(self, tasks: str) -> set[tuple[str, int]]:
        """(rule, line counted from the first task)"""
        d = run("txrecipe", "check", self.recipe(tasks), code=None)
        return {(f["rule"], f["line"] - HEAD.count("\n") - 1) for f in d["findings"]["items"]}

    def test_every_finding(self):
        for tasks, wanted in (
            (CFG, set()),
            ("  - action: moove_path\n", {("TX-TASK", 1)}),
            ("  - action: move_path\n    src: ./old\n", {("TX-TASK", 1)}),
            ("  - action: ensure_dir\n    path: ../up\n", {("TX-PATH", 2)}),
            ("  - action: remove_path\n    path: ./\n", {("TX-PATH", 2)}),
            ("  - action: query_database\n    query: SELECT 1\n", {("TX-DATABASE", 1)}),
            ("  - action: connect_database\n  - action: query_database\n", {("TX-DATABASE", 2)}),
            ("  - action: download_github\n    src: https://gitlab.com/me/city\n    dest: ./city\n", {("TX-DOWNLOAD", 2)}),
            (f"  - action: download_github\n    src: https://github.com/me/city\n    ref: {'ab' * 20}\n    dest: ./city\n", set()),
            ("  - action: download_github\n    src: https://github.com/me/city\n    dest: ./city\n", {("TX-MOVING", 1)}),
            ("  - action: download_file\n    url: http://example.com/city.zip\n    path: ./tmp/\n", {("TX-DOWNLOAD", 2), ("TX-PATH", 3)}),
            ("  - action: replace_string\n    file: ./city\n    mode: literal\n    search: city.lua(\n    replace: town\n", {("TX-REGEX", 4)}),
            ("  - action: write_file\n    file: ./server.cfg\n    data: 'key {{ svLicense }}'\n", {("TX-VARS", 3)}),
            ("  - action: write_file\n    file: ./server.cfg\n    data: 'key {{dbName}}'\n", {("TX-VARS", 3)}),
            ("  - action: write_file\n    file: ./other.cfg\n    data: 'key {{serverName}}'\n", {("TX-VARS", 3)}),
        ):
            with self.subTest(tasks):
                self.assertEqual(wanted, self.rules(tasks))
        for head, line in (
            ("$engine: 2\n" + HEAD[11:], 1),
            (HEAD.replace("on\n", "true\n", 1), 2),
            (HEAD.replace("Test", "2024"), 3),
            (HEAD + "variables:\n  dbName: mine\n", 7),
        ):
            with self.subTest(head):
                d = run("txrecipe", "check", self.recipe(CFG, head), code=1)
                self.assertEqual([line], [f["line"] for f in d["findings"]["items"]])
        many = "".join(f"  - action: download_github\n    src: https://github.com/me/part{i}\n    dest: ./resources/part{i}\n" for i in range(31))
        self.assertIn("TX-DOWNLOAD", {rule for rule, _ in self.rules(many)})

    def test_secrets_are_found_and_not_repeated(self):
        r = random.Random(5)
        value = (
            "https://discord.com/api/" + f"webhooks/{r.randrange(10**18, 10**19)}/" + "".join(r.choice("abcdefXYZ0123456789_-") for _ in range(68))
        )
        p = self.recipe(CFG + f'      set log "{value}"\n')
        d = run("txrecipe", "check", p, code=1)
        self.assertEqual(["TX-SECRET"], [f["rule"] for f in d["findings"]["items"]])
        self.assertNotIn(value, json.dumps(d) + json.dumps(run("txrecipe", "run", p, code=2)))

    def test_runs_like_txadmin(self):
        for rel, text in {
            "resources/shop/fxmanifest.lua": "fx_version 'cerulean'\ngame 'gta5'\n",
            "resources/shop/note.txt": "new",
            ".git/HEAD": "x",
            "vars.json": '{"tax": 5}',
            "shop.sql": "CREATE TABLE shop (id INT);",
        }.items():
            self.write(f"city/{rel}", text)
        p = self.recipe(
            """  - action: download_github
    src: https://github.com/me/city
    ref: main
    dest: ./tmp/city
  - action: ensure_dir
    path: ./resources/shop
  - action: write_file
    file: ./resources/shop/note.txt
    data: old
  - action: copy_path
    src: ./tmp/city/resources
    dest: ./resources
  - action: load_vars
    src: ./tmp/city/vars.json
  - action: move_path
    src: ./tmp/city/vars.json
    dest: ./deep/er/vars.json
  - action: write_file
    file: ./more.cfg
    data: |
      set tax {{tax}}
      set price 1.5
  - action: write_file
    file: ./more.cfg
    append: true
    data: 'set last 1'
  - action: replace_string
    file: ./more.cfg
    search: 'price 1\\.5'
    replace: price {{maxClients}}
  - action: replace_string
    file: ./more.cfg
    mode: all_vars
  - action: connect_database
  - action: query_database
    file: ./tmp/city/shop.sql
  - action: remove_path
    path: ./tmp
  - action: waste_time
    seconds: 100
"""
            + CFG
            + '      set mysql_connection_string "{{dbConnectionString}}"\n      exec more.cfg\n      ensure shop\n'
        )
        out = self.dir / "made here"
        d = run("txrecipe", "run", p, "--use", f"Me/City={self.dir / 'city'}", "--out", out, code=0)
        self.assertEqual((d["steps"], 1, 100, 1), (d["ran"], d["resources"], d["waits_seconds"], d["database"]["tables"]))
        self.assertEqual("old", (out / "resources/shop/note.txt").read_text(), "copy_path keeps what is there")
        self.assertEqual("set tax 5\nset price 48\nset last 1", (out / "more.cfg").read_text())
        self.assertEqual(["deep", "more.cfg", "resources", "server.cfg"], sorted(x.name for x in out.iterdir()))
        self.assertNotIn("{{", (out / "server.cfg").read_text())
        self.assertIn("not empty", run("txrecipe", "run", p, "--out", out, code=2)["error"])

        d = run("txrecipe", "run", p, code=None)
        self.assertEqual(["me/city"], d["missing"])
        self.assertNotIn(
            "error", {f["level"] for f in d["findings"] if "shop" in f["message"]}, "what was not downloaded is no mistake of the recipe"
        )

    def test_stops_where_txadmin_stops(self):
        for tasks, word in (
            ("  - action: move_path\n    src: ./old\n    dest: ./new\n", "does not exist"),
            (
                "  - action: ensure_dir\n    path: ./old\n  - action: ensure_dir\n    path: ./new\n"
                "  - action: move_path\n    src: ./old\n    dest: ./new\n",
                "overwrite",
            ),
            ("  - action: write_file\n    file: ./old\n    data: text\n  - action: unzip\n    src: ./old\n    dest: ./new\n", "no zip"),
            ("  - action: write_file\n    file: ./no/old\n    append: true\n    data: text\n", "append"),
        ):
            with self.subTest(word):
                d = run("txrecipe", "run", self.recipe(tasks), code=1)
                self.assertIn(word, d["failed"]["message"])
                self.assertGreater(d["failed"]["line"], HEAD.count("\n"))
        folder = "  - action: ensure_dir\n    path: ./resources\n"
        for tasks, word in (
            (CFG, "resources"),
            (folder, "server.cfg"),
            (folder + CFG + "      ensure gone\n", "gone"),
            (folder + CFG.replace("{{serverEndpoints}}", "# none"), "endpoint_add_tcp"),
        ):
            with self.subTest(word):
                self.assertIn(word, json.dumps(run("txrecipe", "run", self.recipe(tasks), code=1)["findings"]))

    def test_nothing_leaves_the_folder(self):
        with zipfile.ZipFile(self.write("repo/readme.txt", "x").with_name("bad.zip"), "w") as z:
            z.writestr("../../escaped.txt", "x")
        p = self.recipe(
            "  - action: download_github\n    src: me/city\n    dest: ./tmp\n  - action: unzip\n    src: ./tmp/bad.zip\n    dest: ./resources\n" + CFG
        )
        run("txrecipe", "run", p, "--use", f"me/city={self.dir / 'repo'}", "--out", self.dir / "one/two", code=None)
        self.assertEqual([], [x for x in self.dir.rglob("escaped.txt") if (self.dir / "one/two/resources") not in x.parents])
        for path in ("/etc", "..", "./here/../../there", self.dir / "repo"):
            with self.subTest(path):
                run("txrecipe", "run", self.recipe(f"  - action: remove_path\n    path: '{path}'\n"), code=2)
        self.assertTrue((self.dir / "repo/readme.txt").is_file())

    def test_wrong_input(self):
        for args, word in (
            (("check", self.dir / "gone.yaml"), "no such file"),
            (("check", self.write("list.yaml", "- one\n")), "recipe"),
            (("run", self.recipe(CFG), "--use", "me/city"), "--use"),
            (("make", "qbox"), "--out"),
            (("make", "qbox", "--out", self.dir / "made.txt"), ".yaml"),
            (("make", self.dir / "gone", "--out", self.dir / "made.yaml"), "neither a server folder nor a framework"),
            (("make", "none", "--out", self.write("there.yaml", "mine")), "exists"),
        ):
            with self.subTest(args):
                d = run("txrecipe", *args, code=2)
                self.assertIn(word, d["error"] + d["fix"])
        self.assertEqual("mine", (self.dir / "there.yaml").read_text())


class Made(Temp):
    """A recipe made here builds the server it was made from."""

    def there_and_back(self, framework: str) -> dict:
        run("server", "create", self.dir / "srv", "--framework", framework, code=0)
        made = run("txrecipe", "make", self.dir / "srv", "--out", self.dir / "r.yaml", code=0)
        self.assertEqual([], made["findings"])
        got = run("txrecipe", "run", self.dir / "r.yaml", "--out", self.dir / "new", code=0)
        self.assertEqual((got["steps"], []), (got["ran"], got["findings"]))
        self.assertNotIn("missing", got)
        before, after = tree(self.dir / "srv/resources"), tree(self.dir / "new/resources")
        gone = [k for k, v in before.items() if after.get(k) != v and not k.endswith(".gitkeep") and not set(k.split("/")) & txmake.LOCAL_ONLY]
        self.assertEqual([], gone, "every file, byte for byte")
        self.assertFalse((self.dir / "new/tmp").exists())
        return {**made, **got}

    @needs("libs")
    def test_plain(self):
        self.assertNotIn("database", self.there_and_back("none"))
        run("txrecipe", "make", "none", "--out", self.dir / "same.yaml", code=0)

    @needs("libs", "ox")
    def test_ox(self):
        self.assertGreater(self.there_and_back("ox")["database"]["tables"], 10)

    @needs("libs", "esx")
    def test_esx(self):
        self.assertGreater(self.there_and_back("esx")["database"]["tables"], 10)

    @needs("libs", "qbcore")
    def test_qbcore(self):
        self.assertEqual(["qb-devlogin"], self.there_and_back("qbcore")["left_out"])

    @needs("libs", "ox", "qbox")
    def test_qbox(self):
        self.assertGreater(self.there_and_back("qbox")["database"]["tables"], 10)
        self.assertIn('sv_hostname "recipe-test"', (self.dir / "new/server.cfg").read_text(encoding="utf-8"))

    @needs("libs")
    def test_nothing_of_this_machine_goes_in(self):
        srv, out = self.dir / "srv", self.dir / "r.yaml"
        run("server", "create", srv, code=0)
        self.write(
            "srv/resources/[local]/shop/fxmanifest.lua",
            "fx_version 'cerulean'\ngame 'gta5'\ndependency '/server:15000'\nserver_script 'server.lua'\n",
        )
        self.write("srv/resources/[local]/shop/server.lua", "print(1)\n")
        mark, scheme = "of-this-machine", "mysql"
        with open(srv / "server.cfg", "a", encoding="utf-8") as f:
            f.write(
                f'set shop_api_key "{mark}"\nset bot_token "{mark}"\nrcon_password "{mark}"\nadd_principal identifier.fivem:77 group.admin\n'
                f'sv_proxyIPRanges "10.1.2.3/32"\nset mysql_connection_string "{scheme}://u:{mark}@localhost/x"\nset shop:open 1\nexec more.cfg\n'
            )
        self.write("srv/more.cfg", f'set shop_webhook "{mark}"\nset more 1\n')
        with open(srv / "secrets.cfg", "a", encoding="utf-8") as f:
            f.write(f'set bot_secret "{mark}"\n')
        refused = run("txrecipe", "make", srv, "--out", out, code=2)
        self.assertIn("shop", refused["error"])
        self.assertIn("--repo", refused["next"])
        self.assertIn("no commit", run("txrecipe", "make", srv, "--out", out, "--repo", "me/city@main", code=2)["error"])
        self.assertFalse(out.exists())

        d = run("txrecipe", "make", srv, "--out", out, "--repo", "me/city@" + "ab" * 20, code=0)
        text = out.read_text(encoding="utf-8")
        for word in (mark, "fivem:77", "10.1.2.3", "bot_secret"):
            self.assertNotIn(word, text)
        self.assertNotIn(mark, json.dumps(d))
        self.assertIn("bot_secret", json.dumps(d["notes"]), "a person hears what is missing on the new server")
        self.assertEqual(1, text.count("{{dbConnectionString}}"))
        self.assertIn("$minFxVersion: 15000", text)
        self.assertIn("set shop:open 1", text)
        self.assertEqual([], list(leaks.find(text)))
        got = run("txrecipe", "run", out, "--use", f"me/city={srv}", "--out", self.dir / "new", code=0)
        self.assertNotIn("missing", got)
        self.assertTrue((self.dir / "new/resources/[local]/shop/server.lua").is_file())

    def test_the_genuine_recipes_are_understood(self):
        found = sorted(frameworks.root().glob("qb*/recipe/*.yaml"))
        if not found:
            self.skipTest("fivemforge setup qbcore qbox")
        for p in found:
            with self.subTest(p.name):
                d = run("txrecipe", "check", p, code=0)
                self.assertEqual([], [f for f in d["findings"]["items"] if f["level"] != "info"])
                self.assertGreater(d["steps"], 50)
        copy = shutil.copy(found[0], self.dir / "copy.yaml")
        self.assertTrue(run("txrecipe", "run", copy, code=0)["missing"], "it says what this machine does not have")


if __name__ == "__main__":
    unittest.main()
