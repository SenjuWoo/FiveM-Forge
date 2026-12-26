"""A portable list of exact local prop transforms, in GTA units and degrees."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..util import ForgeError

FORMAT = "forge-place-v1"
EXAMPLE = "fivemforge live place prop_roadcone02a --at 215 -820 31 --heading 90"
MODES = {"edit", "set", "snap", "undo", "confirm", "cancel", "remove", "clear", "list", "load", "status"}


def _require(ok, message):
    if not ok:
        raise ForgeError(message, "see fivemforge guide live-testing for placement controls and file format", next=EXAMPLE)


def _vector(v, limit):
    _require(isinstance(v, list) and len(v) == 3 and all(type(x) in (int, float) and -limit <= x <= limit for x in v),
             f"expected three finite numbers between -{limit} and {limit}")
    return v


def _model(name):
    _require(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name), "give one prop model name, up to 64 characters")
    return name


def _row(row):
    _require(isinstance(row, dict), "expected a placement object")
    return {"model": _model(row.get("model")), "at": _vector(row.get("at"), 50000), "rot": _vector(row.get("rot"), 360)}


def _load(path):
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(32769)
        _require(len(raw) <= 32768, "placement file exceeds 32 KiB")
        doc = json.loads(raw)
    except (OSError, ValueError, RecursionError) as e:
        raise ForgeError(f"cannot read placements: {e}", "give a JSON file written by live place list --out") from None
    _require(isinstance(doc, dict) and doc.get("format") == FORMAT, f"expected {FORMAT} JSON")
    rows = doc.get("items")
    _require(isinstance(rows, list) and 1 <= len(rows) <= 32, "load 1 to 32 confirmed placements")
    return [_row(row) for row in rows]


def _lua(row):
    at, rot = (", ".join(map(str, row[key])) for key in ("at", "rot"))
    return f"{{ model = '{row['model']}', coords = vector3({at}), rotation = vector3({rot}) }}"


def place(link, folder, a, words):
    _require(a.player is None or 1 <= a.player <= 65535, "choose a connected player ID from live players")
    _require(a.model is None and a.pos is None, "give the model as a word and the world position as --at X Y Z")
    mode = words[0] if words else "list"
    if a.clear:
        _require(not words, "use clear by itself")
        mode = "clear"
    _require(len(words) == 2 if mode in ("load", "edit") else len(words) <= 1, "give a model, an operation, edit NUMBER or load FILE")
    args = {"player": a.player, "mode": mode}
    if mode not in MODES:
        args.update(mode="start", model=_model(mode))
    if mode == "edit":
        _require(re.fullmatch(r"[0-9]{1,2}", words[1]) and 1 <= int(words[1]) <= 32, "edit needs a row number from 1 to 32")
        args["index"] = int(words[1])
    if mode == "load":
        args["items"] = _load(words[1])
    if a.at is not None or a.rot is not None or a.heading is not None:
        _require(args["mode"] in ("start", "set"), "transforms apply only to a new preview or set")
        _require(a.rot is None or a.heading is None, "use --heading or --rot separately")
        if a.at is not None:
            args["at"] = _vector(a.at, 50000)
        if a.rot is not None or a.heading is not None:
            args["rot"] = _vector(a.rot if a.rot is not None else [0, 0, a.heading], 360)
    else:
        _require(mode != "set", "set needs --at, --rot or --heading")
    if a.out:
        _require(mode in ("list", "status"), "use live place list --out FILE.json to export confirmed props")
        _require(not Path(a.out).exists(), "choose a new output path")
    result = link.call(folder, "place", args)
    _require(isinstance(result, dict), "no placement response, update forge-live with live install")
    items = result.get("items")
    if items == {}:  # some JSON encoders send an empty Lua sequence as an object
        items = []
    _require(isinstance(items, list) and len(items) <= 32, "invalid placement list from game")
    rows = [_row(r) for r in items]
    preview = _row(result["preview"]) if result.get("preview") is not None else None
    limit = max(1, min(32, a.limit if a.limit is not None else 8))
    reply = {"total": len(rows), "items": rows[:limit], "preview": preview, "local_only": True}
    if result.get("editing") is not None:
        _require(type(result["editing"]) is int and 1 <= result["editing"] <= len(rows), "invalid selected row")
        reply["editing"] = result["editing"]
    if preview or rows:
        reply["lua"] = _lua(preview or rows[-1])
    if len(rows) > limit:
        reply["more"] = "fivemforge live place list --limit 32"
    if a.out:
        _require(rows, "confirm a preview before exporting")
        try:
            with Path(a.out).open("x", encoding="utf-8") as f:
                json.dump({"format": FORMAT, "items": rows}, f, indent=2)
                f.write("\n")
        except OSError as e:
            raise ForgeError(f"cannot save placements: {e}", "give an unused file in a writable directory") from None
        reply["saved"] = str(a.out)
    target = f" --player {a.player}" if a.player else ""
    if a.server:
        target += f" --server {link.quote(folder)}"
    reply["next"] = ("fivemforge live place confirm" if preview else
                     "fivemforge live place list --out scene.json" if rows and not a.out else EXAMPLE) + target
    if "more" in reply:
        reply["more"] += target
    return reply
