"""The answer of `boot` when it would be longer than 8 KB."""
from __future__ import annotations

from .util import dumps, fitting


def shorten(out: dict, log: bool) -> None:
    """Only an answer above 8 KB changes: the costly resources, the first messages and the last log lines stay, with the count of the rest."""
    if len(dumps(out).encode()) < 8000:
        return
    rest = {}
    if out.get("not_run", {}).pop("names", None):
        rest["names of what did not run"] = "all"
    out["resources"] = sorted(out["resources"], key=lambda r: (r.get("status") == "started", -(r.get("instructions_per_tick") or 0)))
    sizes = {"resources": 2000, "errors": 1800, "warnings": 900, "unhandled": 500, "defaulted": 500, "commands": 700, "log": 1200}
    for k, size in sizes.items():
        rows = out.get(k)
        if not isinstance(rows, list) or k == "log" and not log:
            continue
        n = fitting(rows[::-1] if k == "log" else rows, None, len(rows), size)
        if n < len(rows):
            if k == "resources" and (up := [r["resource"] for r in rows if r.get("status") == "started"]):
                out["started"] = ", ".join(dict.fromkeys(up))      # whoever tried one resource wants to see its name
            out[k], rest[k] = rows[-n:] if k == "log" else rows[:n], len(rows) - n
    if rest:
        out["not_shown"] = {**rest, "all": "--full"}
