"""`live place`: things placed in the game by hand, as a portable list in GTA units and degrees, and `live event`."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..util import ForgeError, short
from . import quote, writeback

FORMAT = "forge-place-v1"
EXAMPLE = "fivemforge live place prop_roadcone02a --at 215 -820 31 --heading 90"
LIMIT, CHUNK = 200, 40
MODES = {"edit", "set", "snap", "undo", "redo", "confirm", "cancel", "remove", "clear", "list", "load", "status", "hide", "apply", "resume"}
SHAPES = {"zone": 3, "sphere": 1, "spot": 0}     # drawn only: how many numbers their size has
KINDS = {"prop": 0, "ped": 0, "vehicle": 0, "hide": 0, **SHAPES}
NAME = r"[\w -]{1,40}"


def _require(ok, message, fix="see fivemforge guide placing for the controls and the file format"):
    if not ok:
        raise ForgeError(message, fix, next=EXAMPLE)


def _vector(v, limit, count=3, low=None):
    low = -limit if low is None else low
    _require(isinstance(v, list) and len(v) == count and all(type(x) in (int, float) and low <= x <= limit for x in v),
             f"expected {'three finite numbers' if count == 3 else 'one number'} between {low} and {limit}")
    return v


def _model(name):
    _require(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name), "give one model name, up to 64 characters")
    return name


def _row(row):
    _require(isinstance(row, dict), "expected a placement object")
    kind = row.get("kind", "prop")
    _require(kind in KINDS, f"unknown kind {kind!r}", ", ".join(KINDS))
    out = {"kind": kind, "at": _vector(row.get("at"), 50000), "rot": _vector(row.get("rot"), 360)}
    if kind not in SHAPES:
        out["model"] = _model(row.get("model"))
    if KINDS[kind]:
        out["size"] = _vector(row.get("size"), 1000, KINDS[kind], 0.01)
    if row.get("name") is not None:
        _require(isinstance(row["name"], str) and re.fullmatch(NAME, row["name"], re.ASCII), "a name has letters, digits, blanks, _ and -, up to 40")
        out["name"] = row["name"]
    return out


def _load(path) -> list[dict]:
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(65537)
        _require(len(raw) <= 65536, "placement file exceeds 64 KiB")
        doc = json.loads(raw)
    except (OSError, ValueError, RecursionError) as e:
        raise ForgeError(f"cannot read placements: {e}", "give a JSON file written by live place list --out") from None
    _require(isinstance(doc, dict) and doc.get("format") == FORMAT, f"expected {FORMAT} JSON")
    rows = doc.get("items")
    _require(isinstance(rows, list) and 1 <= len(rows) <= LIMIT, f"load 1 to {LIMIT} confirmed placements")
    return [_row(row) for row in rows]


def kept(server: Path) -> list[Path]:
    """The lists the companion saved by itself: one for each player, newest first."""
    from .live import folder
    return sorted((p for p in folder(server).glob("placed-*.json") if not p.name.endswith(".before.json")), key=lambda p: -p.stat().st_mtime)


# ---- the request -------------------------------------------------------------------------------------------------------------------


def _new(mode: str, words: list[str], a, args: dict) -> None:
    """A word that is no operation: a model, or a shape with a name."""
    if mode in SHAPES:
        args.update(mode="start", kind=mode, name=words[1] if len(words) > 1 else None)
        _require(args["name"] is None or re.fullmatch(NAME, args["name"], re.ASCII), "a name has letters, digits, blanks, _ and -, up to 40")
        if KINDS[mode]:
            size = a.size or [2.0] * KINDS[mode]
            args["size"] = _vector(size, 1000, KINDS[mode], 0.01)
    else:
        args.update(mode="start", model=_model(mode))


def _operation(mode: str, words: list[str], args: dict) -> None:
    if mode in ("edit", "remove") and len(words) > 1:
        _require(re.fullmatch(r"[0-9]{1,3}", words[1]) and 1 <= int(words[1]) <= LIMIT, f"{mode} needs a row number from 1 to {LIMIT}")
        args["index"] = int(words[1])
    if mode == "hide" and len(words) > 1:
        args["model"] = _model(words[1])


def _transform(a, args: dict) -> None:
    mode = args["mode"]
    if a.at is not None or a.rot is not None or a.heading is not None:
        _require(mode in ("start", "set") or mode == "hide" and a.rot is None and a.heading is None, "transforms apply only to a new preview or set")
        _require(a.rot is None or a.heading is None, "use --heading or --rot separately")
        if a.at is not None:
            args["at"] = _vector(a.at, 50000)
        if a.rot is not None or a.heading is not None:
            args["rot"] = _vector(a.rot if a.rot is not None else [0, 0, a.heading], 360)
    if a.size and mode == "set":
        args["size"] = _vector(a.size, 1000, len(a.size), 0.01)
    _require(not a.size or "size" in args, "--size belongs to a zone (three numbers) or a sphere (one)")
    _require(mode != "set" or {"at", "rot", "size"} & set(args), "set needs --at, --rot, --heading or --size")
    _require(mode != "hide" or ("model" in args) == ("at" in args), "hide what you aim at, or name both: hide <model> --at X Y Z")


def _ask(link, folder, args: dict) -> dict:
    """One request; a long list goes in parts, and the last part says so."""
    items = args.pop("items", None)
    if items is None:
        return link.call(folder, "place", args)
    result = {}
    for i in range(0, len(items), CHUNK):
        result = link.call(folder, "place", {**args, "items": items[i:i + CHUNK], "more": i > 0, "last": i + CHUNK >= len(items)})
    return result


def place(link, folder, a, words):
    _require(a.player is None or 1 <= a.player <= 65535, "choose a connected player ID from live players")
    _require(a.model is None and a.pos is None, "give the model as a word and the world position as --at X Y Z")
    mode = words[0] if words else "list"
    if a.clear:
        _require(not words, "use clear by itself")
        mode = "clear"
    if mode == "apply":
        return _apply(folder, a, words[1:])
    _require(not a.to and not a.dry_run and not a.kind, "--to, --kind and --dry-run belong to live place apply")
    exact = {"load": (2, 2), "edit": (2, 2), "remove": (0, 2), "hide": (0, 2), **{k: (0, 2) for k in SHAPES}}
    low, high = exact.get(mode, (0, 1))
    _require(low <= len(words) <= high, "give a model, an operation, edit NUMBER or load FILE")
    args = {"player": a.player, "mode": mode}
    if mode in MODES:
        _operation(mode, words, args)
    else:
        _new(mode, words, a, args)
    if mode == "load":
        args["items"] = _load(words[1])
    _transform(a, args)
    if a.out:
        _require(mode in ("list", "status"), "use live place list --out FILE.json to export what is confirmed")
        _require(not Path(a.out).exists(), "choose a new output path")
    if mode == "resume":
        found = link.call(folder, "placed", {"player": a.player}).get("items") or []
        _require(found, "nothing was placed before the last restart")
        args.update(mode="load", items=[_row(r) for r in found], again=True)
    return _reply(folder, a, _ask(link, folder, args))


# ---- the answer --------------------------------------------------------------------------------------------------------------------


def _reply(folder, a, result) -> dict:
    _require(isinstance(result, dict), "no placement response, update forge-live with live install")
    items = result.get("items")
    if items == {}:  # some JSON encoders send an empty Lua sequence as an object
        items = []
    _require(isinstance(items, list) and len(items) <= LIMIT, "invalid placement list from game")
    rows = [_row(r) for r in items]
    preview = _row(result["preview"]) if result.get("preview") is not None else None
    limit = max(1, min(32, a.limit if a.limit is not None else 8))
    reply = {"total": len(rows), "items": rows[:limit], "preview": preview, "local_only": True}
    if result.get("editing") is not None:
        _require(type(result["editing"]) is int and 1 <= result["editing"] <= len(rows), "invalid selected row")
        reply["editing"] = result["editing"]
    if preview or rows:
        reply["lua"] = writeback.lua_row(preview or rows[-1])
    if a.out:
        _require(rows, "confirm a preview before exporting")
        try:
            with Path(a.out).open("x", encoding="utf-8") as f:
                json.dump({"format": FORMAT, "items": rows}, f, indent=2)
                f.write("\n")
        except OSError as e:
            raise ForgeError(f"cannot save placements: {e}", "give an unused file in a writable directory") from None
        reply["saved"] = str(a.out)
    server = f" --server {quote(folder)}" if a.server else ""
    target = (f" --player {a.player}" if a.player else "") + server
    reply["next"] = ("fivemforge live place confirm" + target if preview else
                     f"fivemforge live place apply{f' {quote(Path(a.out))}' if a.out else ''} --to <file.lua or map.json> --dry-run{server}" if rows else EXAMPLE + target)
    if len(rows) > limit:
        reply["more"] = "fivemforge live place list --out scene.json" + target if len(rows) > 32 else "fivemforge live place list --limit 32" + target
    return reply


def _apply(folder, a, words) -> dict:
    _require(a.to, "apply needs the file: --to config.lua or --to map.json", "fivemforge live place apply --to resources/[local]/shop/config.lua --name props --dry-run")
    _require(len(words) <= 1, "one list, or none for what was placed last")
    if words:
        source = Path(words[0])
    else:
        found = kept(folder)
        _require(found, "nothing was placed on this server yet")
        if len(found) > 1:
            raise ForgeError(f"{len(found)} players have placed something", "name the list you mean, newest first: " + ", ".join(p.name for p in found[:5]),
                             next=f"fivemforge live place apply {quote(found[0])} --to {quote(Path(a.to))} --dry-run")
        source = found[0]
    out = writeback.apply(_load(source), Path(a.to), a.name or "", a.dry_run, a.kind or "")
    if a.dry_run:
        out["next"] = f"the same line without --dry-run writes it into {a.to}"
    elif "next" not in out:
        out["next"] = f"fivemforge check {quote(Path(a.to).resolve().parent)}"
    return {"from": str(source), **out}


# ---- one event, as a player sends it --------------------------------------------------------------------------------------------------

HOSTILE = [("nothing", None), ("not a number", {"$": "nan"}), ("endless", {"$": "inf"}), ("minus one", -1), ("a half", 0.5), ("far too much", {"$": "big"}),
           ("a table", {}), ("a very long text", {"$": "long"})]


def _call(values: list) -> dict:
    return {"n": len(values), **{str(i): v for i, v in enumerate(values, 1) if v is not None}}


def event(link, folder, a, words) -> dict:
    """Send it, and say what the server printed. With --hostile once for every value nobody expects, one place after the other."""
    if len(words) != 1:
        raise ForgeError("which event?", "fivemforge surface <resource> lists them; the values go into --args", next="fivemforge live event shop:server:buy --args '[\"bread\", 1]'")
    try:
        values = json.loads(a.args or "[]")
    except ValueError as e:
        raise ForgeError(f"--args is no JSON: {e}", "a list in quotes: --args '[\"bread\", 1]'") from None
    if not isinstance(values, list) or len(values) > 12:
        raise ForgeError("--args has to be a list with up to 12 values", "--args '[\"bread\", 1]'")
    tries = [("as you gave it", values)]
    if a.hostile:
        tries += [(f"value {i + 1}: {what}", [*values[:i], bad, *values[i + 1:]]) for i in range(len(values)) for what, bad in HOSTILE]
        tries += [("no values", []), ("twice at once", values), ("twice at once", values)]
    if len(tries) > 60:
        tries = tries[:60]
    rows, seconds = [], min(10.0, a.seconds or 1.0)
    for what, given in tries:
        got = link.call(folder, "event", {"player": a.player, "name": words[0], "calls": [_call(given)], "seconds": seconds if what == "as you gave it" else 0.3})
        errors = [x for x in got.get("lines") or [] if "SCRIPT ERROR" in x or "error" in x.lower()]
        rows.append({"sent": what, "printed": [short(x, 200) for x in (got.get("lines") or [])[:6]], "errors": len(errors)})
        if got.get("left"):
            rows[-1]["the_player_left"] = True
            break
    broken = [r for r in rows if r["errors"]]
    quiet = [r["sent"] for r in rows[1:] if not r["printed"]]
    return {"ok": not broken, "event": words[0], "calls": len(rows), "first": rows[0], **({"script_errors": broken[:8]} if broken else {}),
            **({"nothing_printed": quiet[:30]} if quiet else {}),
            "means": "a script error on a wrong value is a check that is missing. No line says nothing: look at money, items and the database before and after",
            "next": f"fivemforge surface {quote(folder)}"}
