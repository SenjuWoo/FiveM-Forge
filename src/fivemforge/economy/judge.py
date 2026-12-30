"""Hours of work until a thing, and the numbers of a server that do not fit the others."""
from __future__ import annotations

from statistics import median

from .reading import Reading

FAR = 5                                     # times the middle of its class: worth a look


def hourly(r: Reading, interval: float) -> list[dict]:
    """Each job with what its lowest and highest rank earn in an hour of duty."""
    out = []
    for j in r.jobs:
        pays = [g["pay"] for g in j["grades"]]
        out.append({"job": j["name"], "lowest": round(min(pays) * 60 / interval), "highest": round(max(pays) * 60 / interval), "at": j["at"]})
    return sorted(out, key=lambda x: -x["highest"])


def middle(rows: list[dict]) -> float:
    paid = [(x["lowest"] + x["highest"]) / 2 for x in rows if x["highest"] > 0]
    return median(paid) if paid else 0


def hours(price: float, r: Reading, per_hour: float) -> float | None:
    """What the start money pays does not have to be earned."""
    return round(max(0.0, price - sum(r.start.values())) / per_hour, 1) if per_hour else None


def loops(r: Reading) -> list[dict]:
    """Bought for less than it is taken back for, directly or through a recipe: money without end."""
    buy: dict[str, dict] = {}
    for p in r.prices:
        if p["way"] == "buy" and p["price"] > 0 and (p["item"] not in buy or p["price"] < buy[p["item"]]["price"]):
            buy[p["item"]] = p
    out: dict[str, dict] = {}
    for p in r.prices:
        if p["way"] != "sell":
            continue
        b = buy.get(p["item"])
        if b and p["price"] > b["price"]:
            found = f"{p['item']} costs {b['price']:,} and is taken back for {p['price']:,}"
            out.setdefault(found, {"what": "endless money", "found": found, "at": p["at"], "also": b["at"], "do": f"pay less than {b['price']:,} for it, or stop selling it"})
        for c in r.recipes:
            if c["item"] != p["item"] or not all(n in buy for n in c["needs"]):
                continue
            cost = sum(buy[n]["price"] * k for n, k in c["needs"].items()) / c["amount"]
            if p["price"] > cost * 3:
                found = f"{p['item']}: parts from shops for {cost:,.0f}, taken back for {p['price']:,}"
                out.setdefault(found, {"what": "crafting pays a lot", "found": found, "at": p["at"], "also": c["at"],
                                       "do": "look how long one takes: without a wait or a limit this is the best job of the server"})
    return list(out.values())


def ranks(r: Reading) -> list[dict]:
    out = []
    for j in r.jobs:
        rank = sorted((g for g in j["grades"] if str(g["grade"]).isdigit()), key=lambda g: int(g["grade"]))
        for a, b in zip(rank, rank[1:]):
            if b["pay"] < a["pay"]:
                out.append({"what": "a higher rank earns less", "found": f"{j['name']}: rank {b['grade']} gets {b['pay']:,}, rank {a['grade']} gets {a['pay']:,}", "at": j["at"], "do": "raise the higher rank"})
                break
    return out


def cars(r: Reading) -> list[dict]:
    out, groups = [], {}
    for c in r.cars:
        groups.setdefault(c["class"], []).append(c)
        if c["price"] <= 0:
            out.append({"what": "for free", "found": f"the vehicle {c['name']} costs {c['price']}", "at": c["at"], "do": "give it a price or take it out of the shop"})
    for name, rows in groups.items():
        paid = [c for c in rows if c["price"] > 0]
        if len(paid) < 4:
            continue
        m = median(c["price"] for c in paid)
        far = [c for c in paid if c["price"] > m * FAR * 2 or c["price"] < m / FAR / 2]
        if far and len(far) <= max(2, len(rows) // 5):
            worst = max(far, key=lambda c: max(c["price"] / m, m / c["price"]))
            more = f" ({len(far)} like this)" if len(far) > 1 else ""
            out.append({"what": "a price far from its class", "found": f"{worst['name']} costs {worst['price']:,}, the middle of `{name or 'all'}` is {m:,.0f}{more}", "at": worst["at"], "do": "a digit too many or too few?"})
    return out


def outliers(r: Reading, jobs: list[dict]) -> list[dict]:
    mid = middle(jobs)
    out = [*loops(r), *ranks(r)]
    out += [{"what": "a job far above the others", "found": f"{j['job']} earns up to {j['highest']:,} an hour, the middle is {mid:,.0f}", "at": j["at"], "do": "everybody will want this one"}
            for j in jobs if mid and j["highest"] > mid * FAR]
    out += cars(r)
    free: dict[str, list[dict]] = {}
    for p in r.prices:
        if p["way"] == "buy" and p["price"] <= 0:
            free.setdefault(p["at"].rsplit(":", 1)[0], []).append(p)
    out += [{"what": "for free", "found": ", ".join(p["item"] for p in rows[:5]) + (f" and {len(rows) - 5} more" if len(rows) > 5 else "") + " cost nothing", "at": rows[0]["at"],
             "do": "meant? Else give it a price"} for rows in free.values()]
    if mid:
        big = sorted((p for p in r.payouts if p["way"] == "in" and p["high"] > mid * 8), key=lambda p: -p["high"])
        out += [{"what": "one payout as big as days of work", "found": f"up to {p['high']:,} at once, {p['high'] / mid:.0f} hours of the middle job", "at": p["at"], "do": "how often can one player get it?"} for p in big[:5]]
    return out
