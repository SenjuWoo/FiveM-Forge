"""convert-props: saved cars from one framework's format and table to another's."""
from __future__ import annotations

import csv
import io
import json
from collections import Counter
from pathlib import Path

from ..registry import arg, command
from ..resources import locate
from ..util import ForgeError, read_text, write_text
from ..vehicles import props as vp
from ..vehicles.fleet import Fleet

FRAMEWORKS = list(vp.FORMAT)
SHOWN = 12  # rows named one by one


def _load(path: str) -> dict | list:
    p = Path(path)
    if not p.is_file():
        raise ForgeError(f"no such file: {path}", "give a .json with the properties of one car, or a table exported as .json or .csv")
    text = read_text(p).lstrip("\ufeff")
    if p.suffix.lower() == ".csv":
        try:
            dialect = csv.Sniffer().sniff(text.split("\n", 1)[0], ",;\t")
        except csv.Error:
            dialect = csv.excel
        csv.field_size_limit(1 << 24)
        return [dict(r) for r in csv.DictReader(io.StringIO(text), delimiter=dialect.delimiter)]
    if p.suffix.lower() == ".sql":
        raise ForgeError("an SQL dump is not read", "export the table as JSON or CSV: phpMyAdmin and HeidiSQL both offer it")
    try:
        got = json.loads(text)
    except ValueError as e:
        raise ForgeError(f"{p.name} is not JSON: {e}", "export the table as JSON or CSV, or save the text of the vehicle column alone")
    if isinstance(got, list) and any(isinstance(x, dict) and x.get("type") == "table" for x in got):  # phpMyAdmin
        got = next((x["data"] for x in got if x.get("type") == "table" and x.get("name") in vp.TABLES.values()), [])
    if isinstance(got, dict) and not vp.table_of(got):
        lists = [v for v in got.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
        got = lists[0] if len(lists) == 1 and vp.table_of(lists[0][0]) else got
    return [got] if isinstance(got, dict) and vp.table_of(got) else got


@command("convert-props", "Convert saved vehicle properties, or a whole owned-vehicle table, between ESX, QBCore and ox_lib formats", "server",
         args=[arg("file", help="JSON of one car (what the vehicle or mods column holds), or the table exported as .json or .csv"),
               arg("--to", required=True, choices=FRAMEWORKS, help="framework that will read them; Qbox, ox_core and ND_Core use the ox_lib format"),
               arg("--from", dest="source", choices=FRAMEWORKS, help="framework that saved them (default: found out from the fields)"),
               arg("--out", metavar="FILE", help="where the result goes; for a table .json or .csv"),
               arg("--garage", metavar="NAME", help="table: the garage all stored cars go to (default: the old names)"),
               arg("--owners", metavar="JSON", help='table: {"old owner": "new owner"}; rows of others are left out'),
               arg("--server", metavar="DIR", help="table: server folder whose vehicle resources give the names of added cars"),
               arg("--models", metavar="LIST", help="table: names of added cars, separated by commas")],
         examples=["fivemforge convert-props car.json --to qbox",
                   "fivemforge convert-props owned_vehicles.json --to qbox --garage pillboxgarage --server C:/server --out player_vehicles.json"],
         notes="Extras, tyres, windows and liveries mean something else in each format: copied without conversion, cars lose their look. "
               "No database is opened. "
               "Exit 1 when rows were left out.")
def convert_props(a) -> dict:
    got = _load(a.file)
    if isinstance(got, dict):
        return _one(a, got)
    if not isinstance(got, list) or not got or not all(isinstance(r, dict) for r in got):
        raise ForgeError("no rows in this file", "export owned_vehicles, player_vehicles, vehicles (ox_core) or nd_vehicles with its column names")
    if not vp.table_of(got[0]):
        raise ForgeError(f"these are not the columns of an owned-vehicle table: {', '.join(list(got[0])[:8])}",
                         "known: owned_vehicles (ESX), player_vehicles (QBCore, Qbox), vehicles (ox_core), nd_vehicles; export all columns")
    return _table(a, got)


def _one(a, props: dict) -> dict:
    fmt = vp.detect(props)
    told = vp.FORMAT.get(a.source, "")
    if fmt and told and fmt != told:
        raise ForgeError(f"these properties were saved by {_name(fmt)}, not {a.source}", "leave --from out")
    fmt = fmt or told
    if not fmt and vp.unclear(props):
        raise ForgeError(f"{' and '.join(vp.unclear(props))} mean something else in each format, and nothing here shows which one it is",
                         "say --from")
    if not fmt and "model" not in props:
        raise ForgeError("these are no vehicle properties", "expected fields such as model, plate, color1 and modEngine")
    new = vp.FORMAT[a.to]
    if fmt == new:
        raise ForgeError(f"{a.to} reads this format as it is", "nothing to convert")
    out, lost = vp.convert(props, fmt or new, new)
    if a.out:
        write_text(Path(a.out), json.dumps(out, indent=2) + "\n")
    return {"from": _name(fmt) if fmt else "fields that are the same everywhere", "to": _name(new), "lost": lost, "props": out,
            **({"file": str(Path(a.out))} if a.out else {})}


def _name(fmt: str) -> str:
    return {"ox": "ox_lib (Qbox, ox_core, ND_Core)", "esx": "ESX", "qbcore": "QBCore"}[fmt]


def _table(a, rows: list[dict]) -> dict:
    old = vp.table_of(rows[0])
    if a.source and vp.TABLES[a.source] != vp.TABLES[old]:
        raise ForgeError(f"these are rows of {vp.TABLES[old]}, not of {vp.TABLES[a.source]}", "leave --from out")
    if a.out and Path(a.out).suffix.lower() not in (".json", ".csv"):
        raise ForgeError("--out for a table is a .json or .csv file", "phpMyAdmin and HeidiSQL import both")
    extra = [m.strip() for m in (a.models or "").split(",") if m.strip()]
    if a.server:
        extra += [c.name for c in Fleet(locate(a.server)[1]).cars]
    owners = _load(a.owners) if a.owners else None
    if owners is not None and not isinstance(owners, dict):
        raise ForgeError("--owners is a JSON object", 'for example {"char1:0a1b": "ABC12345"}')
    # player_vehicles belongs to QBCore and Qbox: only the properties themselves, or --from, tell which
    assume = vp.FORMAT[a.source] if a.source else "" if old == "qbcore" else vp.FORMAT[old]
    names, done, left, formats, lost = vp.names_of(extra), [], [], Counter(), Counter()
    for i, row in enumerate(rows, 1):
        try:
            new, fmt, gone = vp.convert_row(row, old, a.to, names, assume, a.garage or "", i)
            column = "citizenid" if a.to in ("qbcore", "qbox") else "owner"
            if owners is not None:
                if str(new[column]) not in owners:
                    raise ForgeError(f"no new owner for {new[column]}")
                new[column] = owners[str(new[column])]
        except ForgeError as e:
            left.append({"row": i, "plate": str(row.get("plate") or "").strip(), "why": str(e), "fix": e.fix})
            continue
        done.append(new)
        formats[_name(fmt)] += 1
        lost.update(gone.keys())
    plates = Counter(r["plate"] for r in done)
    twice = [p for p, n in plates.items() if n > 1]
    empty = (None, "", "NULL", "[]", "{}", "0", 0)
    dropped = sorted({c for r in rows for c, v in r.items() if c not in vp.SEEN[old] and v not in empty}) if old != a.to else []
    out = {"ok": not left and not twice, "from": vp.TABLES[old], "to": f"{vp.TABLES[a.to]} ({a.to})", "rows": len(rows), "converted": len(done),
           "saved_as": dict(formats), "lost_in_cars": dict(lost)}
    if left:
        out["left_out"] = left[:SHOWN]
        out["left_out_total"] = len(left)
    if twice:
        out["same_plate"] = twice[:SHOWN]
    if vp.TABLES[old] != vp.TABLES[a.to]:
        if dropped:
            out["columns_without_a_place"] = dropped
        out["notes"] = ([] if owners is not None else [f"owners are still those of the old framework: map them to {_owner(a.to)} with --owners"]) + (
            [] if a.garage or a.to == "nd" else [
                "garage names are the old ones: --garage NAME, or the same names in the new garage's config"]) + _notes(a.to)
    if a.out and done:
        write_text(Path(a.out), _text(done, Path(a.out).suffix.lower()))
        out["file"] = str(Path(a.out))
        out["then"] = f"import it into {vp.TABLES[a.to]} of a copy of the database, after the characters: the owner has to exist first"
    elif done:
        out["first_row"] = done[0]
        out["next"] = f"fivemforge convert-props {a.file} --to {a.to} --out {vp.TABLES[a.to]}.json"
    return out


def _owner(fw: str) -> str:
    return {"esx": "users.identifier", "ox": "characters.charId", "nd": "nd_characters.charid"}.get(fw, "players.citizenid")


def _notes(fw: str) -> list[str]:
    if fw in ("qbcore", "qbox"):
        return ["`license` is empty: UPDATE player_vehicles v JOIN players p ON p.citizenid = v.citizenid SET v.license = p.license"]
    if fw == "ox":
        return ["ox_core drives only models listed in its common/data/vehicles.json; an admin adds others with /parsevehicles"]
    if fw == "esx":
        return ["an impounded car without the name of the impound counts as out; esx_garage moves those to its first impound",
                "`type` is boat for boats and car for all others: put in what your aircraft garage asks for"]
    return []


def _text(rows: list[dict], suffix: str) -> str:
    if suffix == ".json":
        return json.dumps(rows, indent=1) + "\n"
    buffer = io.StringIO()
    w = csv.DictWriter(buffer, list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows({k: "NULL" if v is None else v for k, v in r.items()} for r in rows)
    return buffer.getvalue()
