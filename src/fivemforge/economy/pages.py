"""The economy of a server, or a design played through, as one page."""
from __future__ import annotations

from ..sheet import bars, lines, page, section, table, tiles, words

BANDS = [("at once", 0, 0.1), ("up to 5 hours", 0.1, 5), ("5 to 20 hours", 5, 20), ("20 to 50 hours", 20, 50), ("50 to 100 hours", 50, 100), ("100 to 300 hours", 100, 300),
         ("more than 300 hours", 300, float("inf"))]
OUTLIERS = ["what", "found", "where", "do"]


def _short(v) -> str:
    return f"{v:,.0f}" if isinstance(v, (int, float)) else "not found"


def server(name: str, r, jobs: list[dict], mid: float, cars: list[dict], odd: list[dict], notes: list[str]) -> str:
    minutes = r.interval["minutes"] if r.interval else None
    cheap = cars[0]["hours"] if cars else None
    parts = [tiles([
        (_short(sum(r.start.values())) if r.start else "not found", "money at the start"),
        (f"{minutes:g} min" if minutes else "not found", "from paycheck to paycheck"),
        (_short(mid) if mid else "not found", "an hour in the middle job"),
        (f"{cheap:g} h" if cheap is not None else "not found", "until the cheapest car"),
    ])]
    parts.append(bars("Pay per hour", "From the lowest to the highest rank, paychecks only. What scripts pay on top (missions, sales, crime) is not in here.",
                      [(j["job"], j["lowest"], j["highest"], f"{j['lowest']:,} to {j['highest']:,}" if j["lowest"] != j["highest"] else f"{j['highest']:,}") for j in jobs if j["highest"] > 0]))
    if cars and mid:
        found = [(name, sum(low <= c["hours"] < high for c in cars)) for name, low, high in BANDS]
        parts.append(bars("How many cars after how many hours", "In the middle job, start money used first.", [(name, 0, n, f"{n} cars") for name, n in found]).replace(
            "</section>", "<details><summary>every car</summary>" + table(["car", "price", "hours"], [[c["name"], c["price"], c["hours"]] for c in cars], 1000) + "</details></section>"))
    if odd:
        parts.append(section("Does not fit", table(OUTLIERS, [[o["what"], o["found"], o["at"], o["do"]] for o in odd])))
    out = [p for p in r.payouts if p["way"] == "in"]
    if out:
        parts.append(section("What scripts pay out", '<p class="soft">Amounts written in the code. How often somebody gets them, the files do not say.</p>',
                             table(["at least", "at most", "where"], [[p["low"], p["high"], p["at"]] for p in sorted(out, key=lambda p: -p["high"])], 60)))
    if r.prices:
        parts.append(section("Prices of goods", f"<details><summary>{len(r.prices)} prices</summary>" + table(["item", "price", "the player", "where"], [
            [p["item"], p["price"], "pays" if p["way"] == "buy" else "gets", p["at"]] for p in sorted(r.prices, key=lambda p: p["item"])]) + "</details>"))
    if notes:
        parts.append(section("Not in these numbers", words(notes)))
    return page(f"Economy of {name}", "Read from the files of the server. What was set in the game or in the database is not in them.", parts)


def design(r: dict, v: dict) -> str:
    days, x = r["days"], [d["day"] for d in r["days"]]
    first = next((g for g in r["goals"] if g["hours"] is not None), None)
    parts = [tiles([
        (f"{days[-1]['average']:,}", f"money per player on day {x[-1]}"),
        (f"{v['money_per_player']['times']:g} times", "what it was after a week"),
        (f"{v['destroyed_percent']}%", "of all money made was taken out again"),
        (f"{first['hours']:g} h" if first else "never", f"until the goal \"{first['name']}\"" if first else "the first goal is reached"),
    ]), section("In words", words(v["in_words"]))]
    parts.append(lines("Money of a player", "The average is pulled up by the rich, the middle is what an ordinary player has.", "day", x,
                       [("average", [d["average"] for d in days]), ("middle", [d["middle"] for d in days])]))
    parts.append(lines("Made and destroyed each day", "Where the two lines meet, the amount of money stays the same.", "day", x,
                       [("made", [d["made"] for d in days]), ("destroyed", [d["destroyed"] for d in days])]))
    parts.append(lines("What the richest tenth owns", "Of all money on the server.", "day", x, [("richest tenth", [d["top10"] for d in days])], "%"))
    parts.append(section("Goals", table(["goal", "price", "hours of play until it", "players who got it, %"], [[g["name"], g["price"], g["hours"], g["reached_percent"]] for g in r["goals"]])))
    for title, book in (("Where money comes from", r["made"]), ("Where it goes", r["destroyed"])):
        total = sum(book.values()) or 1
        parts.append(bars(title, "Over the whole time.", [(k, 0, n, f"{n:,} ({100 * n / total:.0f}%)") for k, n in sorted(book.items(), key=lambda kv: -kv[1])]))
    d = r["design"]
    parts.append(section("What this rests on", words([
        f"{d['players']} players at the start, {d['new_players_per_day']:g} new ones a day, {d['leaving_percent_per_day']:g}% stop each day and take their money out of the city",
        f"{d['hours_per_day']:g} hours a day on average: a few play a lot, most play less",
        "players buy the goals in the order of the list as soon as they can pay for them, each one once",
        "trade between players moves money and makes none, so it is left out",
    ])))
    return page(f"Economy: {d['name']}", f"A design played for {x[-1]} days with invented players. A model, no forecast: use it to compare two designs.", parts)
