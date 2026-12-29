"""Actions of `fivemforge map`, one module each. A new file is found by itself; commands/mapping.py only collects them.

    ACTIONS = {"merge": "what it does, in one line of the help"}
    ARGS = [arg("--width", type=float, help="merge: ...")]     # only what mapping.py and no other module here has already
    EXAMPLES = ["fivemforge map merge resources/maps_a resources/maps_b --out resources/maps_joined"]

    def run(a) -> dict: ...                                   # a.action says which one, a.paths holds what stood behind it

Imports of heavy modules belong into the functions: this package is loaded with every call of the command.
"""
from __future__ import annotations

import importlib
import pkgutil
from functools import lru_cache


@lru_cache(maxsize=1)
def found() -> list:
    """The modules in here, by name."""
    return [importlib.import_module(f"{__name__}.{m.name}") for m in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name)]


def actions() -> dict[str, str]:
    return {name: text for m in found() for name, text in m.ACTIONS.items()}


def args() -> list:
    return [a for m in found() for a in m.ARGS]


def examples() -> list[str]:
    return [e for m in found() for e in m.EXAMPLES]


def runner(action: str):
    return next((m.run for m in found() if action in m.ACTIONS), None)
