"""From an error in a console to the line of code it means."""
from __future__ import annotations

import re
from pathlib import Path

from ..resources import find_resources
from ..util import read_text, short

PLACE = re.compile(r"@?@?([\w.\- \[\]]+?)/([\w./\-\[\]]+\.(?:lua|js|mjs|ts|cs|html)):(\d+)")


def of(item: dict) -> tuple[str, str, int] | None:
    """(resource, file, line) of a problem out of logs.problems."""
    m = PLACE.search(" ".join([item["text"], *item.get("stack", ())]))
    return (m[1], m[2], int(m[3])) if m else None


def source(root: Path, resource: str, file: str, line: int) -> list[str]:
    home = next((r for r in find_resources(root) if r.name == resource), None)
    return around(home.path / file, line) if home and (home.path / file).is_file() else []


def around(path: Path, line: int) -> list[str]:
    text = read_text(path).splitlines()
    return [f"{n}: {short(text[n - 1], 160)}" for n in range(max(1, line - 1), min(len(text), line + 1) + 1)] if 0 < line <= len(text) else []
