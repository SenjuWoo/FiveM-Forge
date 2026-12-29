"""A process that waits for one call: `src/start.py --one-call`, as the MCP server starts it ahead of time.

One line of JSON on stdin, {"args": [...], "cwd": "..."}; then it behaves like the command itself. Until the line is there it loads what most
calls need, so the answer costs only its own work. After the one call it ends: nothing is left over for the next."""
from __future__ import annotations

import importlib
import json
import os
import sys
import threading

FIRST = ("calls", "util", "commands.guiding", "guides", "planning", "commands.core", "commands.setup")
LATER = ("tempfile", "zipfile", "sqlite3", "concurrent.futures", "urllib.request")


def main() -> int:
    order = []
    reader = threading.Thread(target=lambda: order.append(sys.stdin.buffer.readline()), daemon=True)
    reader.start()
    for name in (*(f"{__package__}.{x}" for x in FIRST), *LATER):
        if order:
            break
        importlib.import_module(name)
    reader.join()
    if not order[0].strip():
        return 0            # the server ended without another call
    call = json.loads(order[0])
    os.chdir(call["cwd"])
    from .cli import main as run
    return run(call["args"])
