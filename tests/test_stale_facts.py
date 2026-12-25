"""Statements that were once believed and are wrong must not come back into what the forge ships: guides, answers, templates, code.

Each row: a pattern for the wrong statement, what is true instead.
"""
import re
import unittest

from support import ROOT

SHIPPED = ("src/fivemforge", "docs", "skills")
KINDS = (".md", ".json", ".lua", ".py", ".cfg", ".js", ".ts", ".tsx")

STALE = (
    (r"type\s*=\s*'inform'", "ox_lib knows info, warning, success and error; only its old name lib.defaultNotify still turns inform into info"),
    (r"qbcore-framework/", "the organisation is qbcore-fivem since August 2026"),
    (r"steam_webApiKey (?:in|on) (?:the )?server", "steam_webApiKey does nothing since November 2026; steam: comes from the linked account"),
    (r"(?:native|runtime) \w* ?clamps? (?:gears )?to 7", "the integer branch with that clamp is never reached"),
    (r"Element Club", "the plans have other names now; the page of the plans is linked instead"),
    (r"plain number fields of CHandlingData only", "the handling natives reach every sub handling class the vehicle has"),
    (r"needed when several interiors do not load", "INTERIOR_PROXY_ORDER_FILE is not needed and a wrong list crashes clients"),
    (r"sets tags\b.*shown in the server list", "the listing is filled in at portal.cfx.re, not by convars"),
    (r"Since 1\.15 the money methods return true or false", "only ESX 1.16 answers false and refuses; 1.15 always answers true"),
    (r"63 server natives", "the count was taken with the collision shape natives, which Legacy has too"),
)


class StaleFacts(unittest.TestCase):
    def test_none_of_them_came_back(self):
        files = [ROOT / n for n in ("README.md", "AGENTS.md")]
        for base in SHIPPED:
            files += [p for p in (ROOT / base).rglob("*") if p.suffix in KINDS and "built" not in p.parts]
        self.assertGreater(len(files), 500)
        found = []
        for p in files:
            rel, text = p.relative_to(ROOT).as_posix(), p.read_text(encoding="utf-8", errors="replace")
            for pattern, truth in STALE:
                found += [f"{rel}:{text.count(chr(10), 0, m.start()) + 1}: {m[0]!r}: {truth}" for m in re.finditer(pattern, text)]
        self.assertEqual([], found)


if __name__ == "__main__":
    unittest.main()
