"""Short requests labelled from intent titles before running plan. Keep this set out of route tuning.

Run python -X utf8 tests/test_agent_requests.py for the scores and each miss.
"""
import json
import unittest
from types import SimpleNamespace

from support import FIXTURES

from fivemforge import guides
from fivemforge.commands.guiding import plan


def measure():
    rows = json.loads((FIXTURES / "agent_requests.json").read_text(encoding="utf-8"))
    known = {it["id"] for it in guides.intents()}
    first_misses, four_misses, confident_misses = [], [], []
    confident = 0
    for text, *acceptable in rows:
        if not acceptable or set(acceptable) - known:
            raise ValueError(f"Missing or unknown label for {text!r}: {acceptable}")
        answer = plan(SimpleNamespace(request=[text], all=False))
        # Default output order, without the unshown tail of the ranking or search results.
        top = answer.get("route")
        shown = ([top] if top else []) + [it["route"] for it in answer.get("also_needs", [])]
        shown.extend(answer.get("also_fits", {}))
        sure = bool(top and not answer.get("note"))
        confident += sure
        if top not in acceptable:
            miss = f"{text!r}: expected {acceptable}, shown {shown[:4]}"
            first_misses.append(miss)
            if not set(acceptable).intersection(shown[:4]):
                four_misses.append(miss)
            if sure:
                confident_misses.append(miss)
    return len(rows), confident, first_misses, four_misses, confident_misses


class AgentRequests(unittest.TestCase):
    def test_default_recommendations(self):
        total, confident, first, four, wrong = measure()
        self.assertEqual(total, 100)
        # 0.10.0 baseline. Count confident hits too so warning on every route cannot win.
        for metric, misses, limit in (("first", first, 37), ("first four", four, 26),
                                      ("wrong without warning", wrong, 2)):
            with self.subTest(metric=metric):
                self.assertLessEqual(len(misses), limit, "\n".join(misses[:5]))
        self.assertGreaterEqual(confident - len(wrong), 39)


if __name__ == "__main__":
    total, confident, first, four, wrong = measure()
    print(f"First {total - len(first)}/{total}, first four {total - len(four)}/{total}, "
          f"confident wrong {len(wrong)}/{confident}")
    for miss in first:
        print("confident" if miss in wrong else "uncertain", "miss" if miss in four else "near", miss)
