"""A design of an economy played day by day: who earns what, what is taken away again, when the first car is there, how the money grows.

The players are invented and differ: how long they play, how well they earn. The same seed gives the same people, so two designs can be compared.
"""
from __future__ import annotations

import json
import random
from statistics import median

from ..util import ForgeError

EXAMPLE = {
    "name": "my server",
    "players": 60, "new_players_per_day": 2, "leaving_percent_per_day": 1.5, "hours_per_day": 2.5, "days": 90, "start_money": 5500,
    "incomes": [
        {"name": "public job", "per_hour": 1500, "share": 45},
        {"name": "company", "per_hour": 2400, "share": 35},
        {"name": "crime", "per_hour": 4000, "share": 20, "lost_percent": 25},
    ],
    "sinks": [
        {"name": "food, fuel, repairs", "per_hour": 260},
        {"name": "rent and insurance", "per_day": 350},
        {"name": "tax", "percent_of_income": 8},
    ],
    "goals": [
        {"name": "first car", "price": 18000},
        {"name": "flat", "price": 90000},
        {"name": "good car", "price": 160000},
        {"name": "house", "price": 600000},
    ],
}
NUMBERS = {"players": (1, 2000), "new_players_per_day": (0, 500), "leaving_percent_per_day": (0, 50), "hours_per_day": (0.1, 24), "days": (1, 1000), "start_money": (0, 1e12)}
ROWS = {"incomes": ({"name", "per_hour"}, {"share", "lost_percent"}), "sinks": ({"name"}, {"per_hour", "per_day", "percent_of_income"}), "goals": ({"name", "price"}, {"back_percent"})}
MEANS = {
    "share": "how many of 100 players do it", "lost_percent": "what is lost to police, failed runs and buying tools", "back_percent": "what comes back when it is sold later",
    "percent_of_income": "a tax", "leaving_percent_per_day": "who stops playing; their money leaves with them",
}


def _no(what: str, fix: str):
    raise ForgeError(f"the design is not complete: {what}", fix, next="fivemforge economy new my_economy.json")


def _amount(v, low: float, high: float) -> bool:
    return not isinstance(v, bool) and isinstance(v, (int, float)) and low <= v <= high


def _row(key: str, r) -> dict:
    need, may = ROWS[key]
    if not isinstance(r, dict) or not need <= r.keys():
        _no(f"a row of {key} lacks {', '.join(sorted(need - set(r if isinstance(r, dict) else ())))}", f"like this: {json.dumps(EXAMPLE[key][0])}")
    strange = r.keys() - need - may - {"note"}
    if strange:
        _no(f"{key} `{r['name']}` has the unknown field {', '.join(sorted(strange))}", f"known are {', '.join(sorted(need | may))}")
    for f in (need | may) - {"name"}:
        top = 100 if "percent" in f else 1e12
        if not _amount(r.get(f, 0), 0, top):
            _no(f"{f} of `{r['name']}` is {r.get(f)!r}", f"a number from 0 to {top:g}")
    return r


def checked(d) -> dict:
    """The design with its missing fields filled, or the first thing that is wrong with it in words."""
    if not isinstance(d, dict):
        _no("it is no { ... } with fields", "start from the example")
    out = {"name": str(d.get("name", "economy"))}
    for k, (low, high) in NUMBERS.items():
        out[k] = d.get(k, EXAMPLE[k])
        if not _amount(out[k], low, high):
            _no(f"{k} is {out[k]!r}", f"a number from {low:g} to {high:g}")
    for key in ROWS:
        rows = d.get(key, [])
        if not isinstance(rows, list) or key == "incomes" and not rows:
            _no(f"{key} is no list" if rows else "there are no incomes", f'"{key}": [{json.dumps(EXAMPLE[key][0])}]')
        out[key] = [_row(key, r) for r in rows]
    out["days"], out["players"] = int(out["days"]), int(out["players"])
    return out


class Player:
    __slots__ = ("money", "hours", "skill", "job", "bought", "played", "at")

    def __init__(self, d: dict, rng: random.Random):
        self.money = float(d["start_money"])
        self.hours = min(16.0, d["hours_per_day"] * rng.lognormvariate(-0.18, 0.6))     # a few play a lot, most less than the average
        self.skill = rng.lognormvariate(-0.045, 0.3)
        self.job = rng.choices(d["incomes"], [i.get("share", 1) or 1e-9 for i in d["incomes"]])[0]
        self.bought, self.played, self.at = 0, 0.0, {}


def _add(book: dict, name: str, amount: float) -> None:
    book[name] = book.get(name, 0) + amount


def _day(p: Player, d: dict, rng: random.Random, made: dict, spent: dict) -> None:
    hours = p.hours * rng.uniform(0.4, 1.6)
    p.played += hours
    pay = p.job["per_hour"] * p.skill * hours * (1 - p.job.get("lost_percent", 0) / 100)
    p.money += pay
    _add(made, p.job["name"], pay)
    for s in d["sinks"]:
        cost = min(p.money, s.get("per_hour", 0) * hours + s.get("per_day", 0) + pay * s.get("percent_of_income", 0) / 100)
        p.money -= cost
        _add(spent, s["name"], cost)
    while p.bought < len(d["goals"]) and p.money >= d["goals"][p.bought]["price"] * 1.1:           # nobody spends the last note
        g = d["goals"][p.bought]
        cost = g["price"] * (1 - g.get("back_percent", 0) / 100)
        p.money -= cost
        _add(spent, g["name"], cost)
        p.at[g["name"]] = p.played
        p.bought += 1


def play(design: dict, seed: int = 1) -> dict:
    d, rng = checked(design), random.Random(seed)
    people = [Player(d, rng) for _ in range(d["players"])]
    made, spent = {"start money": len(people) * d["start_money"]}, {}
    days, everybody, gone, waiting, before = [], list(people), 0.0, 0.0, (0.0, 0.0)
    for day in range(1, d["days"] + 1):
        waiting += d["new_players_per_day"]
        new = [Player(d, rng) for _ in range(int(waiting))]
        waiting %= 1
        made["start money"] += len(new) * d["start_money"]
        people += new
        everybody += new
        for p in people:
            _day(p, d, rng, made, spent)
        left = [p for p in people if rng.random() < d["leaving_percent_per_day"] / 100][: len(people) - 1]
        gone += sum(p.money for p in left)
        away = {id(p) for p in left}
        people = [p for p in people if id(p) not in away]
        rich = sorted((p.money for p in people), reverse=True)
        total, now = sum(rich), (sum(made.values()), sum(spent.values()))
        days.append({"day": day, "players": len(people), "money": round(total), "average": round(total / len(people)), "middle": round(median(rich)),
                     "made": round(now[0] - before[0]), "destroyed": round(now[1] - before[1]), "top10": round(100 * sum(rich[: max(1, len(rich) // 10)]) / total) if total else 0})
        before = now
    goals = []
    for g in d["goals"]:
        at = [p.at[g["name"]] for p in everybody if g["name"] in p.at]
        goals.append({"name": g["name"], "price": g["price"], "hours": round(median(at), 1) if at else None, "reached_percent": round(100 * len(at) / len(everybody))})
    return {"design": d, "days": days, "made": {k: round(v) for k, v in made.items()}, "destroyed": {k: round(v) for k, v in spent.items()}, "left_with": round(gone), "goals": goals, "people": len(everybody)}


def verdict(r: dict) -> dict:
    """In words: does the money grow without end, how much would have to go, what is out of reach."""
    days, d = r["days"], r["design"]
    made, spent = sum(r["made"].values()), sum(r["destroyed"].values())
    week, last = days[min(6, len(days) - 1)], days[-1]
    grew = last["average"] / week["average"] if week["average"] else 1.0
    tail = days[-max(1, len(days) // 4):]
    over = sum(x["made"] - x["destroyed"] for x in tail) / sum(x["players"] for x in tail) / d["hours_per_day"]
    notes = []
    if grew > 3 and over > 0:
        notes.append(f"money piles up: at the end a player has {grew:.1f} times what it was after a week, and prices between players will follow. "
                     f"Every hour of play leaves a player about {over:,.0f} too much: higher running costs, a higher tax, or goals people keep spending on")
    elif grew < 0.7 or last["middle"] < d["start_money"] * 0.2:
        notes.append("money runs dry: running costs take more than most earn. Lower them or raise the pay")
    else:
        notes.append("money stays in balance over this time")
    if last["top10"] > 50:
        notes.append(f"the richest tenth owns {last['top10']}% of all money")
    notes += [f"nobody reached `{g['name']}` ({g['price']:,}) in {last['day']} days" for g in r["goals"] if g["hours"] is None]
    if r["goals"] and r["goals"][-1]["reached_percent"] > 50:
        notes.append("more than half of all players reached the last goal: after it there is nothing left to buy")
    return {"made": made, "destroyed": spent, "destroyed_percent": round(100 * spent / made) if made else 0, "money_per_player": {"after_a_week": week["average"], "at_the_end": last["average"], "times": round(grew, 1)},
            "richest_tenth_owns_percent": last["top10"], "in_words": notes}


def from_reading(r, jobs: list[dict], name: str) -> dict:
    """A design to start from, with the numbers that were read; what files cannot tell stays as in the example."""
    paid = [j for j in jobs if j["highest"] > 0]
    incomes = [{"name": j["job"], "per_hour": round((j["lowest"] + j["highest"]) / 2), "share": 10} for j in paid[:12]] or EXAMPLE["incomes"]
    prices = sorted(c["price"] for c in r.cars if c["price"] > 0)
    steps = (("cheap car", 0.05), ("middle car", 0.5), ("dream car", 0.95))
    goals = [{"name": n, "price": prices[int(q * (len(prices) - 1))]} for n, q in steps] if len(prices) > 5 else EXAMPLE["goals"]
    return {**EXAMPLE, "name": name, "start_money": sum(r.start.values()) or EXAMPLE["start_money"], "incomes": incomes, "goals": goals}
