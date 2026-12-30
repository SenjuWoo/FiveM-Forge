"""The prices and the pay of a server, as its files give them. Nothing is guessed: what is not found is missing in the answer."""
from __future__ import annotations

import re
from pathlib import Path

from .. import luaparse as lp
from ..catalog import Index, fields, tables, text
from ..catalog import number as plain
from ..util import read_text

INTERVAL = re.compile(r"(?i)^(?:pay_?check|salary|payments?)_?(?:interval|time_?out|timer|minutes|time)$")
START = re.compile(r"(?i)^(?:money_?types|starting_?(?:account_?)?money|start_?money)$")
SELLS = re.compile(r"(?i)sell|pawn|fence|buyer|scrap_?yard|payout|reward")          # the player gets the money
PRICE = ("price", "cost", "buyPrice", "buyprice")
GIVEN = ("sellPrice", "sellprice", "sell_price", "sell")
GOODS = ("name", "item", "itemName", "itemname")
ADD = re.compile(r"(?:^|[.:])(?:[aA]dd(?:Account)?Money)$")
TAKE = re.compile(r"(?:^|[.:])(?:[rR]emove(?:Account)?Money|[cC]hargeMoney)$")
OTHER = re.compile(r"(?i)/(tests?|examples?|locales?|node_modules)/")
INSERT = re.compile(r"(?is)insert\s+(?:ignore\s+)?into\s+[`\"]?(\w+)[`\"]?\s*(?:\(([^)]*)\))?\s*values\s*(.+?);")
ROW = re.compile(r"\(((?:'(?:[^'\\]|\\.)*'|[^()'])*)\)")     # a doubled quote inside a text reads as two texts side by side
CELL = re.compile(r"\s*'((?:[^'\\]|\\.|'')*)'|([^,]+)")
TABLES = {"job_grades": ["id", "job_name", "grade", "name", "label", "salary"], "vehicles": ["name", "model", "price", "category"]}


def number(node, known: dict | None = None) -> int | float | None:
    """The value of `7 * 60000`, and of `Config.Reward` when a file of the resource sets it to a number."""
    if node is None:
        return None
    if node.k == "Paren":
        return number(node.e, known)
    if node.k == "Bin" and node.op in "*+-/":
        a, b = number(node.l, known), number(node.r, known)
        if a is None or b is None or node.op == "/" and not b:
            return None
        v = {"*": a * b, "+": a + b, "-": a - b, "/": a / b if b else 0}[node.op]
        return int(v) if v == int(v) else v
    v = plain(node)
    return (known or {}).get(lp.dotted(node)) if v is None and node.k == "Index" else v


def _key(node) -> str:
    """The last word of `Config.Money.MoneyTypes` or of a field."""
    if node is None:
        return ""
    return str(node.value) if node.k == "Str" else (lp.dotted(node) or "").rsplit(".", 1)[-1]


def _pairs(tree):
    """(name, value, line) of every assignment and field of a file."""
    for n in lp.walk(tree):
        if n.k == "Assign":
            for t, v in zip(n.targets, n.values):
                yield _key(t.key) if t.k == "Index" and t.key is not None and t.key.k == "Str" else _key(t), v, n.line
        elif n.k == "Local":
            for d, v in zip(n.decls, n.values):
                yield d.name, v, n.line
        elif n.k == "Table":
            for k, v in n.items:
                if k is not None and k.k == "Str":
                    yield k.value, v, k.line


def minutes(value: float) -> float:
    return value / 60000 if value >= 1000 else value


class Reading:
    """Everything below is a list of plain rows with the place in the files, so that an answer can name it."""

    def __init__(self, path):
        self.ix = Index(path)
        self.interval: dict | None = None
        self.start: dict[str, float] = {}
        self.start_at = ""
        self.prices: list[dict] = []        # {item, price, way: buy|sell, at}
        self.recipes: list[dict] = []       # {item, amount, needs: {item: n}, at}
        self.payouts: list[dict] = []       # {low, high, way: in|out, at}
        self.sql = self._sql()
        self.jobs = self._jobs()
        self.cars = self._cars()
        self.known = {i["name"] for i in self.ix.items}
        self._files()

    # ---- lists the catalog knows, and the tables of ESX ----------------------------------------------------------------------

    def _sql(self) -> dict[str, list[dict]]:
        """What a .sql file fills the tables of ESX with: of the resources, and of a folder for them beside the resources."""
        files = {r.path / f for r in self.ix.resources for f in r.files if f.lower().endswith(".sql")}
        for depth in ("*.sql", "*/*.sql", "*/*/*.sql"):
            files.update(self.ix.root.glob(depth))
        out: dict[str, list[dict]] = {}
        for p in sorted(files):
            for table, columns, body in INSERT.findall(read_text(p)):
                if table not in TABLES:
                    continue
                names = [c.strip(" `\"\n\r\t") for c in columns.split(",")] if columns else TABLES[table]
                for row in ROW.findall(body):
                    cells = [(a or b).strip() for a, b in CELL.findall(row)]
                    out.setdefault(table, []).append({**dict(zip(names, cells)), "at": self.ix.at(p)})
        return out

    def _jobs(self) -> list[dict]:
        jobs = [{"name": j["name"], "at": j["defined_in"], "grades": [{"grade": g["grade"], "name": g["name"], "pay": g["payment"]} for g in j["grades"] if "payment" in g]}
                for j in self.ix.roles("jobs")]
        rows: dict[str, dict] = {}
        for g in self.sql.get("job_grades", []):
            if g.get("salary", "").isdigit():
                job = rows.setdefault(g["job_name"], {"name": g["job_name"], "at": g["at"], "grades": []})
                job["grades"].append({"grade": g.get("grade", ""), "name": g.get("label") or g.get("name", ""), "pay": int(g["salary"])})
        known = {j["name"] for j in jobs}
        return [j for j in [*jobs, *(r for n, r in rows.items() if n not in known)] if j["grades"]]

    def _cars(self) -> list[dict]:
        cars = [{"name": v["model"], "price": v["price"], "class": v.get("category") or v.get("class") or v.get("shop") or "", "at": v["defined_in"]}
                for v in self.ix.vehicles if v.get("price") is not None]
        known = {c["name"] for c in cars}
        for v in self.sql.get("vehicles", []):
            if v.get("model") and v["model"] not in known and v.get("price", "").isdigit():
                cars.append({"name": v["model"], "price": int(v["price"]), "class": v.get("category", ""), "at": v["at"]})
        return cars

    # ---- everything else -------------------------------------------------------------------------------------------------------

    def _files(self) -> None:
        skip = {p for key in ("vehicles", "jobs", "items", "weapons") for p in self.ix.listed(key)}
        calls, known = [], {}
        for r, f, path in self.ix.scripts():
            if path.suffix.lower() != ".lua" or OTHER.search("/" + f) or path.stat().st_size > 1_500_000:
                continue
            if not re.search(r"(?i)price|money|cost|pay_?check|salary|ingredients", read_text(path)):
                continue
            tree = self.ix.tree(path)
            if tree is None:
                continue
            self._settings(tree, path)
            if path not in skip:
                self._goods(tree, path, f)
            own = known.setdefault(r.name, {})
            own.update({name: n for name, v, _ in _named(tree) if (n := number(v)) is not None})
            calls += [(own, path, n) for n in lp.walk(tree) if n.k in ("Call", "Method")]
        for own, path, n in calls:                      # a config file may come after the script that uses it
            self._move(own, path, n)

    def _settings(self, tree, path: Path) -> None:
        for name, value, line in _pairs(tree):
            if INTERVAL.match(name) and not self.interval and (n := number(value)):
                self.interval = {"minutes": round(minutes(n), 2), "at": self.ix.at(path, line)}
            elif START.match(name) and not self.start:
                rows = {k: number(v) for k, v in fields(value).items()} if value.k == "Table" else {"cash": number(value)}
                self.start = {k: v for k, v in rows.items() if v and "crypto" not in k.lower()}
                self.start_at = self.ix.at(path, line) if self.start else ""

    def _goods(self, tree, path: Path, rel: str) -> None:
        names = {id(v): name for name, v, _ in _pairs(tree) if v.k == "Table"}
        above: dict[int, str] = {}
        for t in tables(tree):                          # a table comes before the tables inside it
            mine = above.get(id(t), rel) + "/" + names.get(id(t), "")
            above.update({id(v): mine for _, v in t.items if v.k == "Table"})
            f = fields(t)
            item = next((x for k in GOODS if (x := text(f.get(k)))), None) or (names.get(id(t)) if names.get(id(t)) in self.known else None)
            if item:
                self._good(item, f, "sell" if SELLS.search(mine) else "buy", self.ix.at(path, t.line))

    def _good(self, item: str, f: dict, way: str, at: str) -> None:
        for keys, kind in ((PRICE, way), (GIVEN, "sell")):
            n = next((n for k in keys if (n := number(f.get(k))) is not None), None)
            if n is not None:
                self.prices.append({"item": item, "price": n, "way": kind, "at": at})
        if "ingredients" in f and f["ingredients"].k == "Table":
            needs = {k: number(v) for k, v in fields(f["ingredients"]).items()}
            if needs and all(needs.values()):
                self.recipes.append({"item": item, "amount": number(f.get("count")) or 1, "needs": needs, "at": at})

    def _move(self, known: dict, path: Path, n) -> None:
        name = lp.callee(n) or ""
        way = "in" if ADD.search(name) else "out" if TAKE.search(name) else ""
        sizes = [s for a in n.args if (s := _range(a, known))] if way else []
        if sizes:
            low, high = max(sizes, key=lambda s: s[1])
            self.payouts.append({"low": low, "high": high, "way": way, "at": self.ix.at(path, n.line)})


def _named(tree):
    """(Config.Fish.Reward, value, line) of assignments and of the tables in them."""
    stack = [(lp.dotted(t), v, n.line) for n in lp.walk(tree) if n.k == "Assign" for t, v in zip(n.targets, n.values)]
    stack += [(d.name, v, n.line) for n in lp.walk(tree) if n.k == "Local" for d, v in zip(n.decls, n.values)]
    while stack:
        name, value, line = stack.pop()
        if name and value.k == "Table":
            stack += [(f"{name}.{k.value}", v, line) for k, v in value.items if k is not None and k.k == "Str"]
        elif name:
            yield name, value, line


def _range(node, known: dict) -> tuple[float, float] | None:
    """500, a local that never changes, a number of the config, or math.random(200, 800)."""
    if node.k == "Name" and node.decl is not None and not node.decl.writes and node.decl.value is not None:
        node = node.decl.value
    n = number(node, known)
    if n is not None and n > 1:
        return n, n
    if node.k == "Call" and lp.callee(node) == "math.random" and len(node.args) == 2:
        low, high = (number(a, known) for a in node.args)
        if low is not None and high is not None:
            return low, high
    return None
