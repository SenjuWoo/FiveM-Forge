"""Panel path matching with synthetic inventory and activity events."""
import random
import unittest

from fivemforge.server import panel


def scan(paths, candidates):
    """Small exhaustive oracle for the original suffix and directory rules."""
    variants = [(panel._norm_path(name), key) for key, options in candidates.items()
                for name in options if panel._norm_path(name) not in ("", "/")]
    found, downloads, hits = {}, {}, set()
    for raw in paths:
        path = panel._norm_path(raw)
        if path in ("", "/"):
            continue
        files = [(len(v), key) for v, key in variants if path.endswith(v)]
        longest = max((n for n, _ in files), default=0)
        for n, key in files:
            if n == longest:
                hits.add(path)
                found[key] = None
                if key not in downloads or len(path) - 1 > len(downloads[key]):
                    downloads[key] = path
        for v, key in variants:
            if path + "/" in v:
                hits.add(path)
                found[key] = None
    return list(found), downloads, hits


class PanelMatching(unittest.TestCase):
    def test_relative_filenames_keep_directory_for_panel_and_sftp(self):
        for source in ("server:file.", "server:sftp."):
            entries = [
                {"event": source + "delete", "properties": {"directory": "/resources/shop", "file": "old.lua"}},
                {"event": source + "rename", "properties": {"root": "/resources/shop",
                 "files": [{"from": "one.lua", "to": "sub/two.lua"}, {"from": "three.lua", "to": "/elsewhere/four.lua"}]}},
            ]
            self.assertEqual(panel.extract_paths(entries), [
                "/elsewhere/four.lua", "/resources/shop/old.lua", "/resources/shop/one.lua",
                "/resources/shop/sub/two.lua", "/resources/shop/three.lua",
            ])

    def test_directory_then_exact_and_alias_inputs_keep_their_own_hits(self):
        choices = {
            "other": ["resources/other/main.lua"],
            "short": ["main.lua"],
            "first": ["shop/main.lua", "resources/shop/main.lua"],
            "second": ["shop/main.lua", "shop/main.lua"],
            "nested": ["shop/main.lua/content.js"],
        }
        events = ["shop", "shop//main.lua", "/host/resources/shop/main.lua", "/shop/main", "other", "/"]
        hits = set()
        found, downloads = panel._match_paths(iter(events), choices, matched_paths=hits)
        self.assertEqual(found, ["first", "second", "nested", "other"])
        self.assertEqual(downloads, {"first": "/host/resources/shop/main.lua", "second": "/shop/main.lua"})
        self.assertEqual(hits, {"/shop", "/shop/main.lua", "/host/resources/shop/main.lua", "/other"})

    def test_order_and_download_choice_match_exhaustive_scan(self):
        rng = random.Random(7)
        pool = ["", "/", "main.lua", "a/main.lua", "b/main.lua", "x/a/main.lua",
                "a", "x/a", "sub", "a/sub", "sub/main.lua", "a/sub/main.lua",
                "a/a/main.lua", "a/b/main.lua", "a//main.lua/", r"x\a\sub\main.lua", "a b", "a b/app.js"]
        for _ in range(80):
            choices = {str(i): rng.choices(pool, k=rng.randrange(5)) for i in range(12)}
            events = rng.choices(pool + ["/prefix/" + p for p in pool], k=15)
            hits = set()
            found, downloads = panel._match_paths(events, choices, matched_paths=hits)
            self.assertEqual((found, downloads, hits), scan(events, choices))

    def test_inventory_needs_one_candidate_pass(self):
        class Inventory(dict):
            walks = 0

            def __iter__(self):
                self.walks += 1
                return super().__iter__()

        names = [f"pack/{i}/model.ydr" for i in range(1000)]
        choices = Inventory({name: [name, "resources/" + name] for name in names})
        paths = ["/host/resources/" + name for name in reversed(names)]
        self.assertEqual(panel.match_paths(paths, choices), names[::-1])
        self.assertLessEqual(choices.walks, 1)
