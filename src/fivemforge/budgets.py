"""How heavy the game's own files are, and from where on the checks speak up. The numbers are in knowledge/data/budgets.json.

budgets.judge("prop", "triangles", 60000)        # ("warning", "60,000 triangles; half of the game's props stay below 616, the line is 48,000")
budgets.judge("clothing", "mib", 0.8, "jbib")    # clothes have a row per slot
budgets.judge("prop", "mib", 0.3)                # None: nothing to say
budgets.SERVER                                   # MiB at which the server itself warns about one file
"""

from __future__ import annotations

from .util import KNOWLEDGE, load_json

TABLE = load_json(KNOWLEDGE / "data" / "budgets.json")
SERVER = TABLE["server_warns_mib"]
UNITS = {
    "mib": "MiB of memory",
    "triangles": "triangles",
    "draw_calls": "draw calls",
    "side": "pixels on the longer side",
    "models": "different models",
}


def limits(kind: str, measure: str, slot: str = "") -> list:
    """[half of the game's files stay below, note above, warn above]"""
    row = TABLE["kinds"][kind]
    return row.get("slots", {}).get(slot, {}).get(measure) or row[measure]


def number(n: float) -> str:
    return f"{n:,.0f}" if n >= 100 or float(n).is_integer() else f"{n:.2g}" if n < 1 else f"{n:.1f}".removesuffix(".0")


def usual(kind: str, measure: str, slot: str = "") -> str:
    what = TABLE["kinds"][kind]["what"] + (f" of the slot {slot}" if slot in TABLE["kinds"][kind].get("slots", {}) else "")
    return f"half of the game's {what} stay below {number(limits(kind, measure, slot)[0])}"


def judge(kind: str, measure: str, value: float, slot: str = "") -> tuple[str, str] | None:
    _, note, warn = limits(kind, measure, slot)
    if value <= note:
        return None
    level, line = ("warning", warn) if value > warn else ("info", note)
    return level, f"{number(value)} {UNITS[measure]}; {usual(kind, measure, slot)}, the line is {number(line)}"
