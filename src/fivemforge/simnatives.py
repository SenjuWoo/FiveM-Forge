"""The natives as the test engine reads them: what goes in, what comes out, on which side."""
from __future__ import annotations

import contextlib
import time
import zlib
from pathlib import Path

from . import natives
from .util import data_dir, save_json

_CODE = {"char*": "s", "Hash": "h", "object": "o", "func": "f", "float": "n",
         **dict.fromkeys(("int", "long", "Entity", "Ped", "Vehicle", "Object", "Player"), "i")}


def sim_table() -> dict:
    """The compact table sim/host.lua reads: name -> sides with parameter codes, hashes, return types; plus aliases."""
    out: dict = {}
    for r in natives.load():
        args, outs = natives.split(r)
        codes = "".join(_CODE.get(p[1], "x") for p in args)
        if r["r"] == "void":
            ret = "-" if outs else "v"
        else:
            ret = {"BOOL": "b", "bool": "b", "object": "o"}.get(r["r"], "x")
        e = out.setdefault(r["l"], {"h": [], "r": [r["r"]] + [p[1][:-1] for p in outs], "e": "sc"})
        if not r.get("e"):
            e["e"] = "".join(side for side in e["e"] if side not in r["s"])  # the sides on which only Enhanced has it
        for side in r["s"]:
            # The game's own client native wins over a shared CFX one of the same name.
            if side not in e or r["ns"] != "CFX":
                e[side] = [codes, ret]
        if natives.asks_owner(r):
            e["q"] = natives.asks_owner(r)
        e["h"] += [h[2:].upper() for h in r["h"]]
    # Also those that are the name of another native on the other side: GetVehicleDashboardColour is the server's own and the client's alias.
    alias = {a: r["l"] for r in natives.load() for a in r.get("a", ())} | natives.index()["alias"]
    return {"natives": out, "alias": alias}


def sim_file() -> Path:
    """The table as a JSON file for the engine. Its name says from what it was made: two forges that share this folder never write over each other's."""
    src = natives.source_file()
    made_of = f"{src.stat().st_size}-{int(src.stat().st_mtime)}-9".encode() + natives.EXTRA.read_bytes()
    out = data_dir() / f"sim-natives-{zlib.crc32(made_of):08x}.json"
    if not out.is_file():
        save_json(out, sim_table())
        for old in data_dir().glob("sim-natives*"):
            with contextlib.suppress(OSError):
                if old != out and time.time() - old.stat().st_mtime > 86400:
                    old.unlink()
    return out
