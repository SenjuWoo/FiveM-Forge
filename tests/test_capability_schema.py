"""The discovery answers must let an agent construct argv without running an action."""
import json
import subprocess
import sys
import unittest

from support import ROOT, run

from fivemforge import calls
from fivemforge.registry import COMMANDS, load


def options(*args) -> dict[str, str]:
    """{"--rot": "X Y Z"} of a page."""
    return {k.split()[0]: k.partition(" ")[2] for k in run("capabilities", *args, code=0)["options"]}


def bridge(**args):
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
           "params": {"name": "fivemforge_capabilities", "arguments": args}}
    p = subprocess.run([sys.executable, str(ROOT / "forge_mcp.py")], input=json.dumps(msg).encode() + b"\n",
                       cwd=ROOT, capture_output=True, check=True, timeout=45)
    result = json.loads(p.stdout)["result"]
    if json.loads(result["content"][0]["text"]) != result["structuredContent"]:
        raise AssertionError("MCP text and structured replies differ")
    return result["structuredContent"]


class Discovery(unittest.TestCase):
    def test_mandatory_flags_and_aliases(self):
        for command, args, flag in (("port", ["missing"], "--to"), ("convert-props", ["missing.json"], "--to"),
                                    ("minimap", ["picture", "missing"], "--out")):
            with self.subTest(command=command):
                self.assertIn(flag, run(command, *args, code=2)["error"])
                self.assertIn(f"{flag} <", run("capabilities", command, code=0)["usage"])
        rows = {c["command"]: {o["name"]: o for o in c["options"]} for c in run("capabilities", "--full", code=0)["commands"]}
        self.assertIn("--in", rows["minimap"]["--out"]["aliases"])
        self.assertIn("--color", rows["clothing"]["--colour"]["aliases"])

    def test_shapes_match_the_parser(self):
        catalog = {c["command"]: c for c in run("capabilities", "--full", code=0)["commands"]}
        load()
        self.assertEqual(catalog.keys(), COMMANDS.keys())
        for c in COMMANDS.values():
            for row in catalog[c.name]["options"]:
                if not row["name"].startswith("-"):
                    continue
                with self.subTest(command=c.name, option=row["name"]):     # the row alone is enough to build a call that is accepted
                    action = [(row.get("on") or c.actions)[0]] if c.lead else []
                    value = str((row.get("choices") or [{"int": 7, "float": 0.5}.get(row["type"], "x")])[0])
                    words = [*action, row["name"], *([] if row["type"] == "bool" else [value] * (row["nargs"] if isinstance(row["nargs"], int) else 1))]
                    needs = [w for x in c.scoped(action[0] if action else None) if x.required and x.names[0] != row["name"]
                             for w in ([x.names[0]] if x.option else []) + [str((x.options.get("choices") or ["x"])[0])]]
                    self.assertIsNotNone(calls.read(c, [*words, *(["--"] if not needs or needs[0].startswith("-") else ["--", *needs])]) if not any(n.startswith("--") for n in needs)
                                         else calls.read(c, [*words, *needs]))

    def test_valid_path_stays_scoped(self):
        for words in (("live", "place"), ("live place",), ("vehicle", "new"), ("add", "job"),
                      ("vanilla", "preview"), ("population", "build")):
            with self.subTest(words=words):
                reply = run("capabilities", *words, code=0)
                self.assertEqual(reply["command"], " ".join(words))
                self.assertEqual(reply["action"], " ".join(words).split()[1])
                self.assertLess(len(json.dumps(reply)), 8192)
        page = run("capabilities", "live", "place", code=0)
        self.assertTrue(page["examples"])
        self.assertTrue(all(x.startswith("fivemforge live place ") for x in page["examples"]))
        self.assertEqual(options("live place")["--rot"], "X Y Z")
        self.assertEqual(options("live place")["--force"], "")
        self.assertNotIn("--radius", options("live place"))

    def test_bad_requests_offer_a_read_only_next_step(self):
        for args in [("live", "typo"), ("check", "missing"), ("live", "place extra"),
                     ("--offset", "-1"), ("--limit", "0"), ("live", "--limit", "1")]:
            with self.subTest(args=args):
                d = run("capabilities", *args, code=2)
                self.assertTrue(d["next"].startswith("fivemforge capabilities"))
                run(*d["next"].split()[1:], code=0)

    def test_nested_mailbox_actions_show_only_relevant_options(self):
        menu = run("capabilities", "server", "mailbox", code=0)
        self.assertLess(len(json.dumps(menu)), 8192)
        self.assertIn("compare", menu["operations"])
        push = run("capabilities", "server mailbox push", code=0)
        flags = {k.split()[0] for k in push["options"]}
        self.assertTrue({"--if-head", "--dry-run", "--queue", "--since", "--base"} <= flags)
        self.assertTrue({"--framework", "--code", "--out"}.isdisjoint(flags))
        self.assertIn("--dry-run", push["examples"][0])
        self.assertNotIn("--force", options("server mailbox compare"))
        self.assertEqual(bridge(command="server mailbox push")["data"]["options"], push["options"])
        fail = run("capabilities", "server", "mailbox", "no-such-op", code=2)
        self.assertEqual(fail["next"], "fivemforge capabilities server mailbox")

    def test_small_cli_pages(self):
        all_rows = run("capabilities", "--full", code=0)["commands"]
        page = run("capabilities", "--full", "--offset", "1", "--limit", "2", code=0)
        self.assertEqual(page["commands"], all_rows[1:3])
        self.assertEqual(page["total"], len(all_rows))
        self.assertEqual(page["next_offset"], 3)
        self.assertEqual(run(*page["next"].split()[1:], code=0)["commands"], all_rows[3:5])
        end = run("capabilities", "--full", "--offset", len(all_rows), code=0)
        self.assertEqual(end["commands"], [])
        self.assertNotIn("next_offset", end)

    def test_mcp_continuation_delivers_the_cli_catalog(self):
        expected = run("capabilities", "--full", code=0)["commands"]
        seen, args = [], {"full": True}
        for _ in range(len(expected) + 1):
            reply = bridge(**args)
            self.assertTrue(reply["ok"])
            self.assertNotIn("truncated", reply)
            page = reply["data"]
            self.assertEqual(page["offset"], len(seen))
            self.assertEqual(page["total"], len(expected))
            self.assertTrue(page["commands"])
            seen.extend(page["commands"])
            if "next_arguments" not in reply:
                break
            args = reply["next_arguments"]
            self.assertEqual(args["offset"], len(seen))
        self.assertEqual(seen, expected)

    def test_mcp_never_discards_words_or_invalid_pagination(self):
        reply = bridge(command="live place")
        self.assertEqual(reply["data"]["command"], "live place")
        self.assertEqual(reply["data"]["options"], run("capabilities", "live", "place", code=0)["options"])
        self.assertFalse(bridge(command="live typo")["ok"])
        self.assertFalse(bridge(command="live place extra")["ok"])
        self.assertFalse(bridge(limit=0)["ok"])
        self.assertFalse(bridge(offset=True)["ok"])
        self.assertEqual(len(bridge(full=True, limit=2)["data"]["commands"]), 2)
