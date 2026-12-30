"""economy: what a server pays and charges, or a design of an economy played day by day."""
from __future__ import annotations

import json
from pathlib import Path

from ..registry import arg, command
from ..util import ForgeError, shell_word

WHOLE = 12


@command("economy", "Prices and pay of a server: hours until a car, endless money, numbers that do not fit; or a design played for months", "code",
         args=[arg("what", help="a server folder or resource to read, a design (.json) to play, or `new` to start a design"),
               arg("file", nargs="?", help="with `new`: the design to write"),
               arg("--out", metavar="DIR", help="a page with charts (economy.html); for a server also a design to go on with (design.json)"),
               arg("--minutes", type=float, metavar="N", help="for a server: minutes between two paychecks, when the files do not say it"),
               arg("--days", type=int, metavar="N", help="for a design: play this many days"),
               arg("--players", type=int, metavar="N", help="for a design: start with this many players"),
               arg("--seed", type=int, default=1, metavar="N", help="for a design: other invented players"),
               arg("--full", action="store_true", help="all jobs, cars and findings"),
               arg("--force", action="store_true", help="write over files this command did not make")],
         examples=["fivemforge economy my_server --out economy", "fivemforge economy new my_economy.json", "fivemforge economy my_economy.json --days 180 --out economy"])
def economy(a):
    if a.what == "new" and not Path("new").is_dir():
        return _new(a)
    path = Path(a.what)
    if path.suffix.lower() == ".json":
        return _play(a, path)
    if a.days or a.players:
        raise ForgeError("--days and --players belong to a design", "read the server first, then play the design it writes", next=f"fivemforge economy {shell_word(a.what)} --out economy")
    return _read(a, path)


def _new(a) -> dict:
    from ..economy import simulate

    out = Path(a.file or "my_economy.json")
    if out.suffix.lower() != ".json":
        raise ForgeError(f"{out.name} is no .json file", "a design is a small text file", next="fivemforge economy new my_economy.json")
    if out.exists() and not a.force:
        raise ForgeError(f"{out} is there already", "choose another name, or --force to start again")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(simulate.EXAMPLE, indent=2) + "\n", encoding="utf-8", newline="\n")
    return {"design": str(out), "change": "players, incomes (per hour), sinks (what costs money all the time) and goals (what people save for) in this file", "means": simulate.MEANS,
            "next": f"fivemforge economy {shell_word(str(out))} --out economy"}


def _save(folder: str, name: str, text: str, force: bool) -> str:
    """Only over a file this command wrote itself."""
    path = Path(folder) / name
    mark = path.with_name(".economy")
    if path.exists() and not force and not (mark.is_file() and name in mark.read_text(encoding="utf-8").split("\n")):
        raise ForgeError(f"{path} is there and was not made by this command", "another --out, or --force")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    had = mark.read_text(encoding="utf-8").split("\n") if mark.is_file() else []
    mark.write_text("\n".join(sorted({*had, name} - {""})), encoding="utf-8", newline="\n")
    return str(path)


def _play(a, path: Path) -> dict:
    from ..economy import simulate

    if not path.is_file():
        raise ForgeError(f"there is no file {path}", "make a design first", next=f"fivemforge economy new {shell_word(a.what)}")
    try:
        design = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise ForgeError(f"{path.name} is no valid JSON: {e}", "a comma too many or a quote too few in this line") from None
    if isinstance(design, dict):
        design = {**design, **({"days": a.days} if a.days is not None else {}), **({"players": a.players} if a.players is not None else {})}
    r = simulate.play(design, a.seed)
    v = simulate.verdict(r)
    out = {"design": r["design"]["name"], "days": len(r["days"]), "in_words": v.pop("in_words"), **v, "goals": r["goals"], "made_by": r["made"], "destroyed_by": r["destroyed"],
           "rests_on": "invented players, the same for the same --seed. A model to compare designs with, no forecast"}
    if a.out:
        from ..economy import pages
        out["page"] = _save(a.out, "economy.html", pages.design(r, simulate.verdict(r)), a.force)
        out["next"] = f"open {out['page']} in a browser; change the design and run it again"
    else:
        out["next"] = f"fivemforge economy {shell_word(a.what)} --out economy"
    return out


def _read(a, path: Path) -> dict:
    from ..economy import judge
    from ..economy.reading import Reading

    if a.minutes is not None and not 0.1 <= a.minutes <= 1440:
        raise ForgeError(f"--minutes {a.minutes:g} is no time between two paychecks", "a number from 0.1 to 1440, for example 10")
    r = Reading(path)
    notes = []
    minutes = a.minutes or (r.interval["minutes"] if r.interval else None)
    if r.jobs and not minutes:
        minutes = 10
        notes.append("no paycheck time was found, so 10 minutes were taken: --minutes says it better")
    if not r.jobs:
        notes.append("no wages were found: they may be in the database, in an escrowed file, or set in the game")
    if not r.cars:
        notes.append("no car prices were found: they may be in the database or in an escrowed file")
    jobs = judge.hourly(r, minutes) if minutes else []
    mid = judge.middle(jobs)
    cars = [{"name": c["name"], "price": c["price"], "hours": judge.hours(c["price"], r, mid)} for c in sorted(r.cars, key=lambda c: c["price"]) if c["price"] > 0] if mid else []
    odd = judge.outliers(r, jobs)
    notes += ["what missions, sales and crime pay per hour: a file shows the amount and not how often", "what was changed in the game or in the database"]
    name = r.ix.server.name
    out = {"server": name, "found": {"jobs": len(r.jobs), "cars": len(r.cars), "prices": len(r.prices), "payouts_in_code": len(r.payouts)},
           "start_money": r.start or None, "paycheck": {"minutes": minutes, "from": r.interval["at"] if r.interval and not a.minutes else "--minutes" if a.minutes else "assumed"} if minutes else None,
           "middle_job_per_hour": round(mid)}
    if jobs:
        rows = [{k: j[k] for k in ("job", "lowest", "highest")} for j in jobs]
        out["pay_per_hour"] = rows if a.full or len(rows) <= WHOLE else [*rows[:6], *rows[-6:]]
    if cars:
        out["hours_until"] = cars if a.full else [{"what": w, **cars[int(q * (len(cars) - 1))]} for w, q in (("cheapest", 0), ("cheap", 0.25), ("middle", 0.5), ("expensive", 0.75), ("dearest", 1))]
    shown = odd if a.full else odd[:12]
    out["does_not_fit"] = [{k: (v if k != "also" else f"bought at {v}") for k, v in o.items()} for o in shown]
    if len(odd) > len(shown):
        out["more"] = f"{len(odd) - len(shown)} more: --full"
    out["not_in_these_numbers"] = notes
    if not a.out:
        return {**out, "next": f"fivemforge economy {shell_word(a.what)} --out economy"}
    from ..economy import pages, simulate
    out["page"] = _save(a.out, "economy.html", pages.server(name, r, jobs, mid, cars, odd, [*notes, *(n for n in r.ix.notes if not (r.jobs and "list of jobs" in n))][:12]), a.force)
    out["design"] = _save(a.out, "design.json", json.dumps(simulate.from_reading(r, jobs, name), indent=2) + "\n", a.force)
    out["next"] = f"fivemforge economy {shell_word(out['design'])} --out {shell_word(str(Path(a.out) / 'played'))}"
    out["design_says"] = "wages, start money and cars are yours; players, hours, shares and running costs are invented: set them before you play it"
    return out
