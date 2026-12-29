"""Where a client's values end up, and what was proven about them on the way.

    t = code.trace(entry)       # flow.Entry -> Trace, made once per run
    t.sinks                     # [Sink]: money, items, jobs, vehicles, SQL, files, commands, events ... in the order they are reached
    t.uses                      # [Sink]: places that hand nothing out but go wrong with a bad value, kinds in USES below
    for sink in [*t.sinks, *t.uses]:
        for v in sink.values:   # one Value per client value and role
            v.name, v.role, v.facts, v.path
    t.checks                    # guard -> line, only guards that stand before something
    t.stale, t.tainted_loops    # `source` read after a wait; loops whose end a client chooses
    t.kept, t.asks              # what this way leaves in the sender's entry of a table, and what it looks for there. Trace(side, entry, memory)
                                # reads the entry again with what the other ways left: `jobs[src] = { spot = spot }`, then `jobs[src].spot`

A handler runs on abstract values. Conditions refine both branches, calls to functions in view are followed, also through the
exports and the core object of another checked resource. What cannot be followed counts as checked, so a finding means that
the code in view does not check. `t.cut` says that the handler was too long to be read to its end.

FACTS a value can have (Value.facts, a frozenset of words):
    number     it is a number (tonumber, math.type); a sum or product of such values is one as well
    int        it has no fraction (floor, % 1 == 0, math.type == 'integer'). floor alone lets NaN and infinity through
    finite     it is not NaN: it passed `n <= max` as a condition that lets through, `n == n`, math.type, `% 1 == 0` or a clamp with
               the fixed bound first. `if n > max then return end` does not prove it, every comparison with NaN is false
    min, max   not negative; not above a bound the server chose
    positive   zero is refused too
    string     type(v) == 'string'
    plain      only letters, digits, _ and - (an anchored pattern, or gsub that removes the rest), with fixed text between: it can
               neither leave a folder nor add a command or a quote
    flat       a pattern refused slashes and dots: it cannot leave a folder
    known      a key that exists in a table of the server, or equal to a value of the server
    exists     the entity, player or row it names exists. That proves nothing about who may use it
    owner      what it names belongs to the sender: compared with a value that comes from `source`, or looked up below it
    short      its length has an upper bound (`#v <= 40`)
    checked    handed to a function that cannot be read here and that decided about it, or free to choose only for those with the right
    typed      type(v) or math.type(v) said number, so the value itself is one and not a text like '01' that tonumber would take
    limit      with `max`: the value itself was compared. `wraps`: only a product of it was, and that can wrap around to a small number
    row        a row of the database was found with it, which does not say whose row that is

Value.leaf is the path inside the arguments (`('data', 'count')`), Value.raw says that it is that argument itself and not something
computed from it, Value.path lists the calls between the entry and the sink as (resource, file, line, function).

USES (Trace.uses, same form as sinks; `node` and `script` give the syntax tree):
    times      `price * count`, role `factor`. A 64-bit integer wraps around without a max: then the factor has the tag `times`
    loop       the end of a numeric loop, role `count`
    each       a loop over a list, role `list`: the client's own, or one put together from it
    key        `t[v]` read (role `key`), `what` names the table
    keep       `t[k] = v` in a table that outlives the call, roles `key` and `value`
    stock      `row.count = row.count - n`, role `amount`
    fallback   `t[v] or t[#t]`, role `key`: a wrong key gives the last entry
    free       `if price <= 0 then return true end`, role `price`
    filter     `list[k] = nil`: something is taken out of the client's table, role `table`
    range      a distance to a place the client names is compared, role `place`
    whose      it, or what was looked up with it, is compared with something of the sender, role `value`
    text       a name put together from the plate or a state of an entity, role `id`; `what` is the text, \\0 for what is not known
    param      a value bound to a ? of a statement, role = column name or `value`; `what` is the SQL text. `owner` is proven when the same
               condition holds a value of the server as well, the sender's key for example

TAGS (third part of Sink.facts[role]) say where a value comes from, not what is proven about it. For rules: `times` a product of a client
value without a max, `cast` it went through tonumber, `whole` json.encode of a client's table as it came, `clientdist` a distance to a
place the client names, `plate` and `bag` the plate or a state of an entity.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from functools import cache

from . import luaparse as lp
from . import nanguard
from .flow import ENTRY_CALLS, STRING_METHODS, SYNC_CALLERS, Entry, Script, Side, function_of, key_of, names_called, natives_named, params_of

# ---- values -------------------------------------------------------------------------------------------------------------------------

NONE: frozenset = frozenset()


class V:
    """An abstract value. leaves: parts of the client's arguments in it. t / f: what holds when it is truthy / falsy.
    of: client values it was looked up with. among: (call, {first result: this value}) when a function in view gives another value with each of
    its first results, `return 'pay', whole(p.amount)` and `return 'pin', code(p.pin)`: after `action == 'pay'` it is the one of that line. store: (table, path, names, raw) when it came out of a table under a key only known at run time,
    see Dispatch."""
    __slots__ = ("leaves", "facts", "tags", "t", "f", "fn", "const", "direct", "node", "text", "fields", "of", "store", "among")

    def __init__(self, leaves=NONE, facts=NONE, tags=NONE, t=NONE, f=NONE, fn=None, const=None, direct=False, node=None, text=None, fields=None,
                 of=NONE, store=None, among=None):
        self.leaves, self.facts, self.tags, self.t, self.f = leaves, facts, tags, t, f
        self.fn, self.const, self.direct, self.node = fn, const, direct, node
        self.text, self.fields, self.of, self.store, self.among = text, fields, of, store, among

    def but(self, **changes) -> "V":
        out = V(self.leaves, self.facts, self.tags, self.t, self.f, self.fn, self.const, self.direct, self.node, self.text, self.fields, self.of,
                self.store, self.among)
        for k, v in changes.items():
            setattr(out, k, v)
        return out


UNKNOWN = V()
NIL = V(const=(None,))
_MISSING = object()


def holds(v: V) -> bool | None:
    """Whether a value is true, when that is certain."""
    if v.const:
        return v.const[0] is not None and v.const[0] is not False
    return True if (v.fields is not None or v.fn and v.fn[0] != "g") and "maybe" not in v.tags else None


@cache
def last_of(name: str) -> str:
    return re.split(r"[.:]", name)[-1]


class Mark(tuple):
    """("fact", leaf, word), ("flag", guard) or ("failed", guard): what a condition proves. label: the check in the author's words."""
    label = ""

    def __new__(cls, items, label=""):
        out = super().__new__(cls, items)
        out.label = label
        return out


CONSOLE = "the console"


def passed(guard: str, label: str = "") -> frozenset:
    return frozenset([Mark(("flag", guard), label)])


def refused(guard: str, label: str = "") -> frozenset:
    """The sender was asked and lacks it: a branch for strangers."""
    return frozenset([Mark(("failed", guard), label)])


def common(sets: list[frozenset]) -> frozenset:
    """What holds in every case, with the best words for it."""
    if not sets:
        return NONE
    out = frozenset.intersection(*sets)
    if len(sets) == 1 or not out:
        return out
    said = {x: x for s in sets for x in s if isinstance(x, Mark) and x.label and x.label != CONSOLE}
    return frozenset(said.get(x, x) for x in out)


def join(a: V, b: V) -> V:
    if a is b:
        return a
    tags = a.tags | b.tags
    if holds(a) is not holds(b):  # a table or nil
        tags |= {"maybe"}
    return V(a.leaves | b.leaves, a.facts & b.facts if a.leaves and b.leaves else (a.facts if a.leaves else b.facts), tags,
             a.t & b.t, a.f & b.f, a.fn or b.fn, a.const if a.const == b.const else None, a.direct and b.direct or (a.direct and not b.leaves)
             or (b.direct and not a.leaves),
             fields=_shared(a, b) if a.direct and a.leaves or b.direct and b.leaves else _both(a.fields, b.fields), of=a.of | b.of,
             store=a.store or b.store)


def _both(a: dict | None, b: dict | None) -> dict | None:
    if not a or not b or a is b:
        return a or b
    return {k: join(a[k], b[k]) if k in a and k in b else a.get(k) or b[k] for k in {**a, **b}}


def _shared(a: V, b: V) -> dict | None:
    """Fields the code wrote into the client's table on both ways."""
    return {k: join(a.fields[k], b.fields[k]) for k in a.fields.keys() & b.fields.keys()} if a.fields and b.fields else None


class Env:
    """Names in view. up: the caller's names, alt: those a function took along from where it was made."""
    __slots__ = ("own", "up", "alt")

    def __init__(self, own: dict, up: "Env | None" = None, alt: "Env | None" = None):
        self.own, self.up, self.alt = own, up, alt

    def get(self, key):
        e = self
        while e is not None:
            v = e.own.get(key)
            if v is not None:
                return v
            e = e.up
        e = self
        while e is not None:
            if e.alt is not None and (v := e.alt.get(key)) is not None:
                return v
            e = e.up
        return None

    def forget(self, prefix: tuple) -> None:
        """Fields of a table that gets a new value."""
        n, e = len(prefix), self
        while e is not None:
            for k in [k for k in e.own if len(k) > n and k[:n] == prefix]:
                if e is self:
                    del e.own[k]
                else:
                    self.own[k] = UNKNOWN
            e = e.up


class At(int):
    """The line of a guard, with its file and what it asks: `HasRight(src, 'bans')`."""
    rel = said = ""


def at(line: int, rel: str, said: str = "") -> At:
    out = At(line)
    out.rel, out.said = rel, said
    return out


class State:
    __slots__ = ("env", "facts", "flags", "yielded", "yields", "funds", "failed", "done", "given", "dead")

    def __init__(self):
        self.env = Env({})
        self.facts: dict[tuple, frozenset] = {}
        self.flags: dict[str, int] = {}
        self.yielded = 0       # line of the first yield, 0 before it
        self.yields = 0
        self.funds = None      # (line, yields at that point) of the last balance check
        self.done = NONE       # numbers of the sinks that ran on the way here
        self.failed = None     # (guard, what was asked, line, guards passed before) inside the branch of those who fail it
        self.given: dict[str, frozenset] = {}  # text of a condition -> what else holds when it does
        self.dead = False

    def copy(self) -> "State":
        s = State.__new__(State)
        e = self.env
        s.env, s.facts, s.flags = Env(dict(e.own), e.up, e.alt), dict(self.facts), dict(self.flags)
        s.yielded, s.yields, s.funds, s.failed = self.yielded, self.yields, self.funds, self.failed
        s.done, s.given, s.dead = self.done, self.given, self.dead
        return s

    def below(self, alt: Env | None = None) -> "State":
        """The state a called function starts with."""
        s = self.copy()
        s.env = Env({}, self.env, alt)
        return s

    def assume(self, items: frozenset, line: int, rel: str = "") -> None:
        for it in items:
            if it[0] == "fact":
                self.facts[it[1]] = self.facts.get(it[1], NONE) | {it[2]}
            elif it[0] == "flag":
                if it[1] not in self.flags:
                    self.flags[it[1]] = at(line, rel, it.label)
                if it[1] == "funds":
                    self.funds = (line, self.yields)
            elif self.failed is None:
                self.failed = (it[1], it.label, line, frozenset(self.flags))

    def items(self) -> frozenset:
        out: list = [("fact", leaf, x) for leaf, xs in self.facts.items() for x in xs]
        out += [Mark(("flag", k), getattr(v, "said", "")) for k, v in self.flags.items()]
        return frozenset(out + ([Mark(("failed", self.failed[0]), self.failed[1])] if self.failed else []))


def proven(v: V, st: State) -> frozenset:
    """What holds for every client part of a value."""
    sets = []
    for leaf in v.leaves:
        have = st.facts.get(leaf, NONE)
        for i in range(1, len(leaf)):
            have |= st.facts.get(leaf[:i], NONE) & SURE
        sets.append(have)
    common = frozenset.intersection(*sets) if sets else NONE
    out = v.facts | (common if v.direct else common - {"string", "exists"})
    return out - {"min", "positive"} | {"max"} if "below" in out else out


def decided(v: V, st: State):
    """The one value this can have here: a constant, or what `p.action == 'pay'` proved. _MISSING when it can be several."""
    if v.const:
        return v.const[0]
    sure = [st.facts.get(("case", leaf), NONE) for leaf in v.leaves] if v.direct else []
    return next(iter(sure[0]))[1] if len(sure) == 1 and len(sure[0]) == 1 else _MISSING


def settled(a: V, s: State, b: V, r: State) -> V:
    """One value for two ways that meet. A yes or no set on the way keeps what held there: `ok = true` behind a check is that check."""
    out = join(a.but(facts=a.facts | proven(a, s)) if a.leaves else a, b.but(facts=b.facts | proven(b, r)) if b.leaves else b)
    if "unset" in a.tags ^ b.tags:
        out = out.but(tags=out.tags - {"unset"})
    if not (a.const or b.const or a.t or b.t or a.f or b.f):
        return out
    ways = [(v, x.items(), False if "unset" in v.tags else holds(v)) for v, x in ((a, s), (b, r))]
    return out.but(t=common([v.t | items for v, items, sure in ways if sure is not False]),
                   f=common([v.f | items for v, items, sure in ways if sure is not True]))


def merge(states: list[State]) -> State:
    live = [s for s in states if not s.dead]
    if not live:
        return states[0]
    if len(live) == 1:
        return live[0]
    out = live[0].copy()
    own = out.env.own
    for s in live[1:]:
        for k in {*own, *s.env.own}:
            a, b = own.get(k) or out.env.get(k), s.env.own.get(k) or s.env.get(k)
            if a is None or b is None:
                own.pop(k, None)
            elif a is not b:
                own[k] = settled(a, out, b, s)
        right = {}  # `if not IsAdmin(src) then if target ~= src then return end end`: their own, or they may
        for one, other in ((out, s), (s, out)):
            if other.flags.keys() & {"perm", "job"}:
                right.update({k: {"checked"} for k, v in one.facts.items() if v & {"owner", "known", "checked"}})
        out.facts = {k: out.facts.get(k, NONE) & s.facts.get(k, NONE) | right.get(k, NONE)
                     for k in {*(out.facts.keys() & s.facts.keys()), *right}}
        out.flags = {k: v for k, v in out.flags.items() if k in s.flags}
        out.yielded = out.yielded or s.yielded
        out.yields = max(out.yields, s.yields)
        out.funds = min(out.funds, s.funds) if out.funds and s.funds else None
        out.failed = out.failed if out.failed == s.failed else None
        out.done |= s.done
        if out.given is not s.given:
            out.given = {k: v for k, v in out.given.items() if s.given.get(k) == v}
    return out


# ---- what a call does ------------------------------------------------------------------------------------------------------------------

ASYNC_CALLERS = re.compile(r"^(Citizen\.)?(SetTimeout|CreateThread)$|^MySQL\.|oxmysql|ghmattimysql|^PerformHttpRequest$|Callback|SetInterval|:next$")
PASS = {"tostring", "string.lower", "string.upper", "string.sub", "string.gsub", "string.format", "string.trim", "string.strtrim", "string.match", "json.decode",
        "json.encode", "table.unpack", "joaat", "GetHashKey", "math.fmod", "lib.math.groupdigits", "ESX.Math.Trim", "QBCore.Shared.Trim", "string.strsplit", "vec2", "vec3", "vec4", "vector2", "vector3", "vector4",
        "table.concat", "utf8.char", "string.rep", "lib.table.deepclone", "table.clone", "msgpack.unpack", "select", "next"}
PURE = {"print", "type", "pairs", "ipairs", "next", "error", "assert", "Wait", "Citizen.Wait", "CreateThread", "Citizen.CreateThread", "SetTimeout", "Citizen.SetTimeout",
        "TriggerClientEvent", "TriggerEvent", "table.insert", "table.remove", "rawset", "rawget", "setmetatable", "DoesPlayerExist", "GetPlayerName"}
PLAYER_OF = re.compile(r"^(?:get)?(?:x)?player(?:from|by)?(?:id|source|data|object)?$|^getplayerfromid$|^getplayer$|^getplayerbysource$|^getchar(?:acter)?$|^getuser$", re.I)
MONEY = re.compile(r"money|cash|\bbank|balance|funds|wallet|account(?!s?$)|getaccount", re.I)
PERM = re.compile(r"perm(?!anent)|admin|isgod|ismod|moderator|staff|hasgroup|getgroup|\bgroup$|^group$|allowed|hasace|authori[sz]ed|\bace\b|"
                  r"whitelist|(?:has|get|may|need)_?rights?|(?:^|[._])(?:get)?_?(?:player|user|staff)?_?(?:rank|role)(?:s|of|level)?$|^can$|^may$", re.I)
JOB = re.compile(r"^(?:is|has|get|check)?_?(?:job|gang|onduty|isboss|boss|grade|duty)(?:name)?$|^(?:is|has)(?:police|cop|ambulance|ems|mechanic)",
                 re.I)
RIGHT = re.compile(r"^(?:is_?)?(?:(?:player|user|staff)?_?(?:role|rank|perm(?:ission)?s?|group)|(?:super)?_?admin|staff|mod(?:erator)?|god)$", re.I)
LIMIT = re.compile(r"cooldown|rate_?limit|throttl|debounce|spam|busy|limiter", re.I)
NEAR = re.compile(r"near|distance|inrange|within|closeto|dist$|isat", re.I)
HAS = re.compile(r"has(item|weapon|money|enough)|itemcount|get(inventory)?item|getweapon|^search$|canafford", re.I)
NOUN = re.compile(r"^(?:get)?_?(?:player|user)?_?(?:job|gang|grade|group|rank|role|perm(?:ission)?s?)(?:s|of|name|level|label)?$",
                  re.I)  # names something every player has: that it is there checks nothing
DUTY = re.compile(r"duty|boss|^(?:is|has)", re.I)
# it does something, it checks nothing
DOES = re.compile(r"^(?:add|insert|create|save|store|log|send|notify|write|push|register|new|make|spawn|emit|trigger|print|debug|set|update|open|"
                  r"close|give|show)(?![a-z])", re.I)
OWNER = re.compile(r"(?:^|_)(?:owner|leader|boss|founder|creator|author|host|holder|citizenid|identifier|license)(?:_?(?:id|identifier|citizenid))?$",
                   re.I)
PLAYERS = re.compile(r"^(?:all|online|loaded|active|x)?_?(?:players?|users?|characters?|chars?)(?:data|objects?|list|cache|by\w+)?$", re.I)
OPPOSITE = {"==": "~=", "~=": "==", "<": ">=", ">=": "<", ">": "<=", "<=": ">"}
ORDINARY = {"user", "unemployed", "none", "civilian", "civ", "player", "default"}  # groups and jobs of everybody
SURE = frozenset(["known", "checked"])
ROUND = re.compile(r"(?:^|\.)[Mm]ath\.(?:[Rr]ound|floor|ceil)$|Shared\.Round$")
CLOCK = {"GetGameTimer", "os.time", "os.clock", "os.nanotime", "os.microtime", "GetTickCount64"}
PLACED = {"CreateShop": 0, "RegisterShop": 1, "RegisterStash": 6}  # shops and stashes of the inventories -> argument with the place, or with the table that has it
OPENS = {"OpenInventory": 1, "OpenInventoryById": 1, "forceOpenInventory": 2}  # they open an inventory without asking who and where -> argument that says which
COUNT = re.compile(r"(?:^|[._])(?:count|amount|stock|qty|quantity|uses|charges|left|available)$", re.I)
LOOSE = "a comparison that NaN passes"
STAYS = frozenset(["clientcoords", "clientdist", "times", "cast", "floored", "whole", "sum", "plate", "bag"])  # what is still true of a value later
MONEY_COLUMN = re.compile(r"^\w*(?:money|cash|bank|balance|credit|coins?)\w*$", re.I)


@cache
def meaning(last: str) -> frozenset:
    """What a function of this name decides when its result is tested: perm, job, distance, cooldown, funds."""
    out = {"funds"} if HAS.search(last) else set()
    if not DOES.match(last):
        if not NOUN.match(last):
            out |= {what for what, rx in (("perm", PERM), ("job", JOB)) if rx.search(last)}
        out |= {what for what, rx in (("distance", NEAR), ("cooldown", LIMIT)) if rx.search(last)}
    return frozenset(out)


@dataclass
class Sink:
    kind: str        # money+ money- item+ item- job right vehicle place open sql exec ban teleport broadcast send file http weapon state entity log
    what: str        # the call as written
    rel: str
    line: int
    facts: dict = field(default_factory=dict)   # role (amount, item, target ...) -> (leaves, facts)
    flags: dict = field(default_factory=dict)
    used: bool = False   # its result is looked at
    race: tuple | None = None
    constant: dict = field(default_factory=dict)
    failed: tuple | None = None   # (guard, what it asks, line) when only those get here who fail it
    done: frozenset | None = None  # which sinks of the trace ran before it, by number; None when unknown
    weighed: bool = False         # the stock or the balance was looked at before, if not on every way here
    raw: frozenset = NONE         # roles whose value is the argument itself
    picked: dict = field(default_factory=dict)   # role -> client values it was looked up with
    path: tuple = ()              # (resource, file, line, call) from the handler to here
    node: lp.Node | None = None
    script: Script | None = None

    @property
    def values(self) -> list["Value"]:
        return [Value(leaf_name(leaf), leaf, role, facts, role in self.raw, self.path) for role, (leaves, facts, *_) in self.facts.items()
                for leaf in sorted(leaves)]


@dataclass(frozen=True)
class Value:
    """A client value at a sink."""
    name: str            # data.items[].count
    leaf: tuple
    role: str
    facts: frozenset
    raw: bool
    path: tuple


def classify(call: lp.Node, name: str) -> tuple[str, dict[str, int]] | None:
    """(kind, role -> argument index) for calls that hand something out or act on the server."""
    known = getattr(call, "sink", 0)
    if known == 0:
        known = call.sink = _classify(call, name)
    return known


def _classify(call: lp.Node, name: str) -> tuple[str, dict[str, int]] | None:
    last = last_of(name)
    low = last.lower()
    n = len(call.args)
    export = name.startswith("exports.") or call.k == "Method" and not name.startswith("?")
    sign = "+" if low.startswith(("add", "give")) else "-" if low.startswith("remove") else "+" if low.startswith("set") else ""
    if low in ("addmoney", "removemoney", "setmoney"):
        if export:
            return f"money{sign}", {"target": 0, "account": 1, "amount": 2} if n >= 3 else {"account": 0, "amount": 1} if n == 2 else {"amount": 0}
        # RemoveMoney('bank', 5, why), but removeMoney(5, why)
        if ".Functions." in f".{name}" or n >= 2 and (call.args[0].k == "Str" or last[0].isupper()):
            return f"money{sign}", {"account": 0, "amount": 1}
        return f"money{sign}", {"amount": 0}
    if low in ("addaccountmoney", "removeaccountmoney", "setaccountmoney"):
        return f"money{sign}", {"account": 0, "amount": 1}
    if low in ("addinventoryitem", "removeinventoryitem", "setinventoryitem", "addweapon", "addweaponammo"):
        return f"item{sign}", {"item": 0, "amount": 1}
    if low in ("additem", "removeitem", "giveitem"):
        if ".Functions." in f".{name}":
            return f"item{sign}", {"item": 0, "amount": 1}
        if export or n >= 3:
            return f"item{sign}", {"target": 0, "item": 1, "amount": 2}
        return f"item{sign}", {"item": 0, "amount": 1}
    if last in PLACED:
        return "place", {"coords": PLACED[last]}
    if last in OPENS and n > OPENS[last]:
        return "open", {"id": OPENS[last]}
    if low in ("setjob", "setgang", "setplayerjob"):
        return "job", {"target": 0, "job": 1} if export else {"job": 0}
    if low in ("setmetadata", "setplayermetadata", "setplayerdata") or low == "set" and call.k == "Method" and _key(call.obj) == "state":
        at = next((i for i, a in enumerate(call.args[:2]) if a.k == "Str"), None)
        if at is not None and RIGHT.search(call.args[at].value):
            return "right", {"value": at + 1} | ({"target": 0} if at else {})
    if low in ("setgroup", "addpermission"):
        return "job", {"job": n - 1} if low == "setgroup" else {"target": 0, "job": 1}
    fixed = {
        "ExecuteCommand": ("exec", {"command": 0}), "load": ("exec", {"command": 0}), "SetConvar": ("exec", {"command": 0}), "SetConvarReplicated": ("exec", {"command": 0}),
        "StartResource": ("exec", {"command": 0}), "StopResource": ("exec", {"command": 0}),
        "DropPlayer": ("kick", {"target": 0}), "SetEntityCoords": ("teleport", {"target": 0, "coords": 1}), "DeleteEntity": ("entity", {"entity": 0}),
        "CreateVehicle": ("vehicle", {"model": 0, "coords": 1}), "CreateVehicleServerSetter": ("vehicle", {"model": 0, "coords": 2}),
        "CreateObject": ("vehicle", {"model": 0, "coords": 1}), "CreateObjectNoOffset": ("vehicle", {"model": 0, "coords": 1}), "CreatePed": ("vehicle", {"model": 1, "coords": 2}),
        "SaveResourceFile": ("file", {"path": 1}), "os.remove": ("file", {"path": 0}), "io.open": ("file", {"path": 0}), "os.rename": ("file", {"path": 0}),
        "PerformHttpRequest": ("http", {"url": 0}), "PerformHttpRequestAwait": ("http", {"url": 0}),
        "GiveWeaponToPed": ("item+", {"target": 0, "item": 1, "amount": 2}), "SetPlayerRoutingBucket": ("teleport", {"target": 0}),
        "TriggerServerEvent": ("server", {}), "TriggerLatentServerEvent": ("server", {}), "lib.callback.await": ("server", {}), "lib.callback": ("server", {}),
    }
    if name in fixed:
        return fixed[name]
    if name in ("TriggerClientEvent", "TriggerLatentClientEvent", "lib.triggerClientEvent"):
        return "send", {"event": 0, "target": 1}
    if is_sql(name):
        return "sql", {"query": 0, "params": 1}
    return None


def is_sql(name: str) -> bool:
    return bool(re.match(r"(?:MySQL(?:\.(?:Async|Sync))?\.(?!ready|createStore|Async$|Sync$)\w+(?:\.await)?$)|exports\.(?:oxmysql|ghmattimysql)[:.]\w+$", name))


# ---- the interpreter -------------------------------------------------------------------------------------------------------------------------

class Args(list):
    """Values of a call. tail: what every further argument is when the last one can be several; from place `open` on nobody knows how many."""
    tail: V | None = None
    open: int = 1 << 30

    def after(self, n: int) -> "Args":
        out = Args(self[n:])
        out.tail, out.open = self.tail, max(0, self.open - n)
        return out

    def before(self, v: V) -> "Args":
        out = Args([v, *self])
        out.tail, out.open = self.tail, self.open + 1
        return out


@dataclass
class Dispatch:
    """A function out of a table is called: `handlers[name](source, ...)`."""
    table: tuple             # (side, key) of the table, `*` for the part only known at run time
    path: tuple              # fields below it: ("handler",) for handlers[name].handler(...)
    names: frozenset         # client values that picked it
    raw: bool                # the name is that value as it came, not something looked up or put together with it
    rel: str
    line: int
    whole: frozenset = NONE  # client tables handed on whole, though the server read the name out of them
    flags: frozenset = NONE  # guards passed before


FINITE = frozenset(["finite"])
NUMERIC = frozenset(["number"])


class Trace:
    BUDGET = 30000
    DEPTH = 6

    def __init__(self, side: Side, entry: Entry, memory: dict | None = None):
        self.side, self.entry, self.script = side, entry, entry.script
        self.memory = memory or {}                    # (table, path) -> what the sender left there with an earlier request
        self.asks: set[tuple] = set()                 # places like that this way looks at
        self.kept: dict[tuple, V] = {}                # and what it leaves there itself
        self.home = (entry.home or side).res
        self.sinks: list[Sink] = []
        self.uses: list[Sink] = []
        self.stale: list[tuple[str, int, int]] = []   # (file, line of the read, line of the yield) for `source`
        self.uses_source = False
        self.checks: dict[str, int] = {}              # guards that stand before something -> line
        self.tainted_loops: list[tuple[str, int, tuple]] = []
        self.dispatches: list[Dispatch] = []
        self.read: set[tuple] = set()                 # client values the code looks at
        self.args: list[str] = entry.params[entry.first:]
        self.cut = False                              # too long, or the way to the handler could not be followed
        self.steps, self.stack, self.path, self.floor = 0, [], [], 0
        self.arrived = False
        self.weighed = False                          # the stock or the balance was looked at so far
        self.scope = entry.fn                         # the function whose parameters the leaves are named after
        self.scopes = {k[0] for k in entry.bound if isinstance(k[0], int)}
        self.inside = not entry.start                 # False while the project's own code runs before the handler
        self.halves: dict[int, frozenset] = {}        # `a and b` -> what holds when b is false
        self.returns: list = []
        self.breaks: list = []

    def run(self) -> "Trace":
        e = self.entry
        if not e.fn:
            return self
        st = State()
        if not e.open:
            st.flags["perm"] = at(e.line, e.rel, e.note)
        fn, first, kind = e.fn, e.first, e.kind
        if e.start:
            fn, self.script, self.side, env, first, kind = e.start
            st.env = Env({}, None, env)
        self.stack.append(fn)
        self.scope = fn
        for i, d in enumerate(fn.params):
            if i < first:
                known = {"src", "mine"} | ({"player"} if PLAYER_OF.match(d.name) else set())
                v = V(tags=frozenset(known)) if i == 0 and kind in ("callback", "command", "item") else UNKNOWN
            elif kind == "statebag" and i == 3:
                v = V(tags=frozenset(["src", "mine"]))
            else:
                v = self.client((d.name,))
            st.env.own[("d", id(d))] = v
        if fn.vararg:
            st.env.own["..."] = self.client(("...",))
        end = self.block(fn.body, st)
        if e.start and not self.arrived:  # what the handler does still counts
            self.__init__(self.side.code.side(e.script.res, e.side), _alone(e), self.memory)
            self.run()
            self.cut = True
        elif not e.start:
            for vals, s in [*self.returns, ([UNKNOWN], end)]:
                if vals and holds(vals[0]) is not False and not (s is end and end.dead):
                    self.note(s)
        return self

    def client(self, leaf: tuple) -> V:
        """A value the client sent, or the name this case is about."""
        fixed = self.entry.bound.get((id(self.scope), leaf))
        return fixed if fixed is not None else V(frozenset([leaf]), direct=True)

    # -- statements
    def block(self, body: list, st: State) -> State:
        for s in body:
            if st.dead:
                break
            if self.steps > self.BUDGET:
                self.cut = True
                break
            self.steps += 1
            st = self.statement(s, st)
        return st

    def statement(self, s: lp.Node, st: State) -> State:
        k = s.k
        if k == "CallStat":
            self.eval(s.call, st, used=False)
        elif k == "Local":
            if s.table is not None:
                base = self.eval(s.table, st)
                for d in s.decls:
                    st.env.own[("d", id(d))] = self.member(base, d.name, st)
            else:
                for d, v in zip(s.decls, self.values(s.values, st, [d.name for d in s.decls])):
                    st.env.own[("d", id(d))] = v
        elif k == "Assign":
            vals = self.values(s.values, st, [getattr(t, "name", "#") for t in s.targets]) if s.table is None else [UNKNOWN] * len(s.targets)
            for t, v in zip(s.targets, vals):
                self.assign(t, v, st)
        elif k == "Compound":
            old, v = self.eval(s.target, st), self.eval(s.value, st)
            new = self.arith(s.op, old, v, st, s)
            self.ledger(s.target, s.op, v, st, s.line)
            self.assign(s.target, new, st, quiet=True)
        elif k == "If":
            return self.if_(s, st)
        elif k in ("While", "Repeat", "NumFor", "GenFor"):
            return self.loop(s, st)
        elif k == "Do":
            return self.block(s.body, st)
        elif k == "Return":
            self.returns.append((self.arguments(s.values, st), st.copy()))
            st.dead = True
        elif k in ("Break", "Goto"):
            self.breaks.append(st.copy())
            st.dead = True
        elif k in ("Function", "LocalFunction"):
            key = key_of(s.target) if k == "Function" else ("d", id(s.decl))
            if key:
                st.env.own[key] = V(fn=(s.fn, self.script, self.side, st.env))
        return st

    def if_(self, s: lp.Node, st: State) -> State:
        ends, weak = [], set()
        before = set(st.flags)
        for cond, body in s.clauses:
            v = self.eval(cond, st)
            certain = holds(v)
            if certain is False:
                continue
            for price in given_away(cond, body):
                self.use("free", self.words(cond), cond, {"price": self.eval(price, st)}, st)
            yes, st = st, st.copy()
            yes.assume(v.t | st.given.get(self.words(cond), NONE), cond.line, self.file())
            st.assume(v.f, cond.line, self.file())
            st.dead = certain is True
            weak |= yes.flags.keys() & st.flags.keys() - before
            ends.append(self.block(body, yes))
            if ends[-1].dead and id(cond) in self.halves:  # `if remote and not IsAdmin(src) then return end`: where remote holds, so does the rest
                st.given = {**st.given, self.words(cond.l): self.halves[id(cond)]}
            if certain:
                break
        ends.append(self.block(s.orelse, st) if s.orelse and not st.dead else st)
        out = merge(ends)
        if weak and not any(x.dead for x in ends):  # `if not seen[id] then seen[id] = {} end` stops nobody
            for x in weak:
                out.flags.pop(x, None)
        return out

    def words(self, n: lp.Node) -> str:
        while n.k == "Paren":
            n = n.e
        return self.script.f.text[n.a:n.b]

    def note(self, st: State) -> None:
        for k, line in st.flags.items():
            self.checks.setdefault(k, line)

    def loop(self, s: lp.Node, st: State) -> State:
        outer, self.breaks, first = self.breaks, [], {}
        for key in written(s):  # a later round starts with what the earlier one left
            v = st.env.get(key)
            if v is not None and (v.const or v.fields or v.text):
                st.env.own[key] = v.but(const=None, fields=None, text=None, tags=v.tags | {"unset"} if holds(v) is False else v.tags)
                if v.const and v.const[0] in (None, False, True):
                    first[key] = v
        before = st.copy()
        before.env.own.update(first)
        if s.k == "While":
            v = self.eval(s.cond, st)
            st.assume(v.t, s.line, self.file())
        elif s.k == "NumFor":
            stop = self.eval(s.stop, st)
            self.eval(s.start, st)
            if stop.leaves:
                self.use("loop", "for", s, {"count": stop}, st)
                if not proven(stop, st) & {"max", *SURE} and "size" not in stop.tags and self.inside and not any(n.k in ("Break", "Return")
                        for n in lp.walk(s)):
                    self.tainted_loops.append((*self.where(s.line), next(iter(sorted(stop.leaves)))))
            st.env.own[("d", id(s.decl))] = V(tags=frozenset(["index"]))
        elif s.k == "GenFor":
            src, counted = UNKNOWN, False
            for x in s.values:
                inner = x.args[0] if x.k == "Call" and lp.callee(x) in ("pairs", "ipairs") and x.args else x
                counted = inner is not x and lp.callee(x) == "ipairs"
                v = self.eval(inner, st)
                src = v if src is UNKNOWN else join(src, v)
            listed = src if src.leaves else (src.fields or {}).get("*", UNKNOWN)
            for i, d in enumerate(s.decls):
                if listed.leaves or listed.fields:
                    self.use("each", "for", s, {"list": listed}, st)
                    v = self.member(src, "*", st) if i else V(tags=frozenset(["index"])) if counted else self.member(src, "#", st)
                elif "players" in src.tags:
                    v = V(tags=frozenset(["other", "player"] if i else ["other"]))
                else:
                    v = V(tags=src.tags & {"mine", "other", "row", "server", "record"}, of=src.of)
                st.env.own[("d", id(d))] = v
        st = self.block(s.body, st)
        if s.k == "Repeat" and not st.dead:
            v = self.eval(s.cond, st)
            st.assume(v.t, s.line, self.file())
        ends = [x for x in [st, *self.breaks] if not x.dead]
        self.breaks = outer
        if s.k in ("NumFor", "GenFor") and ends:  # `for _, need in ipairs(recipe) do if not Has(need) then return end end`: who fails is out
            for k in frozenset.intersection(*[frozenset(x.flags) for x in ends]) - before.flags.keys():
                before.flags[k] = ends[0].flags[k]
            before.funds = before.funds or ends[0].funds
            for k, v in first.items():
                if v.const[0]:  # `local ok = true  for ... do if not Has(need) then ok = false end end`
                    before.env.own[k] = v.but(const=None, t=common([(x.env.get(k) or UNKNOWN).t for x in ends]))
        if not (s.k == "While" and s.cond.k == "True"):
            before.yielded = before.yielded or st.yielded
            before.yields = max(before.yields, st.yields)
            ends.append(before)
        if not ends:
            st.dead = True
            return st
        return merge(ends)

    # -- values
    def arguments(self, nodes: list, st: State) -> Args:
        out = Args()
        for i, n in enumerate(nodes):
            v = self.eval(n, st)
            if i < len(nodes) - 1 or n.k not in ("Call", "Method", "Vararg"):
                out.append(v)
            elif n.k == "Vararg" and isinstance(v.node, Args):
                out.open = len(out) + v.node.open
                out += v.node
                out.tail = v.node.tail
            else:
                if n.k == "Vararg" or names_called(n) in ("table.unpack", "unpack"):
                    out.open = len(out)
                out.append(v)
                if n.k != "Vararg" and v.node:
                    out += v.node
                out.tail = V(v.leaves, v.facts, v.tags, direct=v.direct)
        return out

    def values(self, nodes: list, st: State, names: list[str]) -> list[V]:
        """One value for each of these variables."""
        out = self.arguments(nodes, st)
        rest = out.tail.but(direct=False) if out.tail is not None else NIL
        return [self.nth(out, i, name) if i >= out.open else out[i] if i < len(out) else rest for i, name in enumerate(names)]

    def assign(self, t: lp.Node, v: V, st: State, quiet: bool = False) -> None:
        key = key_of(t)
        if key:
            st.env.forget(key)
            for gap in [x for x in st.facts if x[:1] == ("-",) and key in x]:
                del st.facts[gap]
            st.env.own[key] = v.but(const=None, text=None) if key[0] == "g" and v.const and v.const[0] is not None else v
            whole = st.env.get(key[:-1]) if len(key) > 2 else None
            if whole is not None and whole.leaves and whole.direct:  # `data.count = math.max(1, data.count)` goes along with data
                st.env.own[key[:-1]] = whole.but(fields={**(whole.fields or {}), key[-1]: self.settle(v, st)})
        if t.k == "Index":
            base = self.eval(t.obj, st)
            idx = self.eval(t.key, st)
            if (idx.leaves or v.leaves) and (key_of(t.obj) in self.side.state or base.tags & {"record", "player", "mine"}):
                self.use("keep", lp.dotted(t.obj) or "table", t, {"key": idx, "value": v}, st)
            if (v.leaves or v.fields and any(x.leaves for x in v.fields.values())) and not idx.leaves and self.inside \
                    and not st.flags.keys() & {"perm", "job"}:
                self.remember(t, base, v, st)
            if not quiet and v.leaves:
                self.ledger(t, "", v, st, t.line)
            if not key:
                self.put(t.obj, base, v, st)

    def remember(self, t: lp.Node, base: V, v: V, st: State) -> None:
        """`jobs[src] = { spot = spot }`: a later request of the same player finds it there."""
        to = self.pick(t, base, st)
        if not (to.store and to.store[0] and "mine" in to.tags):
            return

        def note(path: tuple, x: V) -> None:
            if x.fields is not None and not x.direct:
                for k, y in x.fields.items():
                    note((*path, str(k)), y)
            elif x.leaves and not {"record", "sum"} <= x.tags:  # not a balance that goes up and down
                old, spot = self.kept.get((to.store[0], (*to.store[1], *path))), (to.store[0], (*to.store[1], *path))
                x = x.but(node=t, tags=x.tags & STAYS, text=".".join((self.words(t), *path)), store=None, fn=None, t=NONE, f=NONE)
                self.kept[spot] = x if old is None else join(old, x).but(node=t, text=old.text)
        note((), self.settle(v, st))

    def recall(self, v: V) -> V:
        if not (v.store and v.store[0] and "mine" in v.tags and self.inside):
            return v
        spot = v.store[0], v.store[1]
        self.asks.add(spot)
        old = self.memory.get(spot)
        if old is None:
            return v
        gone = NONE if "owner" in old.facts else {"mine"}  # what the client chose is not the sender's, unless it was proven to be
        return old.but(tags=old.tags | v.tags - gone, store=v.store, t=v.t, f=v.f)

    def put(self, target: lp.Node, base: V, v: V, st: State) -> None:
        """`lines[#lines + 1] = { item = item, count = n }`: what a loop over the list will see, with what is proven now."""
        if base.leaves:
            if base.direct and holds(v) is False:
                self.use("filter", lp.dotted(target) or "table", target, {"table": base}, st)
            return
        key = key_of(target)
        if key and base.fields is not None and st.env.get(key) is not None:
            v, old = self.settle(v, st), base.fields.get("*")
            st.env.own[key] = base.but(fields={**base.fields, "*": v if old is None else join(old, v)})

    def settle(self, v: V, st: State) -> V:
        """The value with what is proven about it here."""
        if v.fields:
            v = v.but(fields={k: self.settle(x, st) for k, x in v.fields.items()})
        return v.but(facts=v.facts | proven(v, st)) if v.leaves else v

    def ledger(self, t: lp.Node, op: str, v: V, st: State, line: int) -> None:
        """`balances[src] = balances[src] + amount`: money the resource keeps itself."""
        if t.k != "Index" or not v.leaves:
            return
        name = lp.dotted(t) or lp.dotted(t.obj) or (str(t.key.value) if t.key.k == "Str" else "")
        if MONEY.search(name) and (op or "sum" in v.tags):
            kind = "money-" if op == "-" or "minus" in v.tags else "money+"
            self.sink(kind, name, t, {"amount": v}, st)
        elif COUNT.search(name) and (op or "sum" in v.tags) and self.eval(t.obj, st).fields is None:
            self.use("stock", name, t, {"amount": v}, st)

    def member(self, base: V, key, st: State) -> V:
        if base.fields and key in base.fields:
            v = base.fields[key]
            if v.fields is not None and "perm" in self.field_tags(str(key)):  # ctx.can.sell, where the server filled in `can`
                v = v.but(tags=v.tags | {"perm"})
            return v.but(tags=v.tags | {"record"}) if "record" in base.tags and "record" not in v.tags else v
        if base.fields and not base.direct and base.leaves and "player" not in base.tags:  # a table of the server with client values in it
            listed = [x for k, x in base.fields.items() if key == "*" and not isinstance(k, str)]
            if listed:
                v = listed[0]
                for x in listed[1:]:
                    v = join(v, x)
                return v
            if base.leaves <= frozenset().union(*[x.leaves for x in base.fields.values()]):
                return UNKNOWN  # the client's part is in the other fields
        name = str(key)
        if base.leaves and "player" not in base.tags:
            if "clientcoords" in base.tags and not base.direct:
                return V(base.leaves, base.facts, base.tags & {"clientcoords", "cast"})
            deep = len(max(base.leaves, key=len)) < 5
            leaves = frozenset((*leaf, name) for leaf in base.leaves) if deep else base.leaves
            if base.direct and self.inside:
                self.read |= leaves
            if deep and self.entry.bound and len(leaves) == 1 and (fixed := self.entry.bound.get((id(self.scope), next(iter(leaves))))) is not None:
                return fixed
            return V(leaves, base.facts & {"known", "checked"}, base.tags & {"clientcoords"}, direct=base.direct)
        tags = self.field_tags(name)
        keep = base.tags & {"player", "money", "job", "coords", "server", "mine", "other", "row", "record", "bag"}
        yes = no = NONE
        if sender(base):
            if "perm" in tags | base.tags and not NOUN.match(name) or "job" in tags and DUTY.search(name):
                what = "perm" if "perm" in tags | base.tags else "job"
                yes, no = passed(what, name), refused(what, name)
            if LIMIT.search(name):
                yes = no = yes | passed("cooldown")
        store = (*base.store[:1], (*base.store[1], name), *base.store[2:]) if base.store else None
        return self.recall(V(tags=tags | keep, t=yes, f=no, of=base.of | (base.leaves if "player" in base.tags else NONE), store=store))

    @staticmethod
    @cache
    def field_tags(name: str) -> frozenset:
        tags = set()
        if MONEY.search(name):
            tags.add("money")
        if JOB.search(name):
            tags.add("job")
        if PERM.search(name):
            tags.add("perm")
        return frozenset(tags)

    def eval(self, n: lp.Node, st: State, used: bool = True) -> V:
        self.steps += 1
        k = n.k
        if k == "Name":
            return self.name(n, st)
        if k in ("Str", "Num"):
            v = getattr(n, "constant", None)
            if v is None:
                v = n.constant = V(const=(n.value,))
            return v
        if k == "Index":
            return self.index(n, st)
        if k in ("Call", "Method"):
            return self.call(n, st, used)
        if k == "Bin":
            return self.binary(n, st)
        if k == "Un":
            v = self.eval(n.e, st)
            if n.op == "not":
                certain = holds(v)
                return V(t=v.f, f=v.t, tags=v.tags & {"mine", "other"}, const=None if certain is None else (not certain,))
            if n.op == "#":
                if "coords" in v.tags or "clientcoords" in v.tags or _difference(n.e):
                    whose = "clientdist" if v.leaves or "clientcoords" in v.tags else "dist"
                    return V(v.leaves, frozenset(["min"]), v.tags & {"mine", "other"} | {whose})
                return V(v.leaves, frozenset(["int", "min", "finite"]), v.tags | {"size"}, direct=v.direct)
            have = proven(v, st)
            turned = {"min"} if "below" in have else {"below"} if "min" in have else set()  # `change(ref, -amount)` after `amount <= 0`
            return V(v.leaves, v.facts - {"min", "max", "positive", "below"} | turned, v.tags, const=(-v.const[0],) if v.const
                     and _number(v.const[0]) else None)
        if k == "Paren":
            return self.eval(n.e, st).but(node=None)
        if k == "Func":
            return V(fn=(n, self.script, self.side, st.env))
        if k == "Table":
            return self.table(n, st)
        if k == "Vararg":
            return st.env.get("...") or UNKNOWN
        if k in ("Nil", "True", "False"):
            return V(const=({"Nil": None, "True": True, "False": False}[k],))
        return V(const=(getattr(n, "value", None),)) if k == "Hash" else UNKNOWN

    def table(self, n: lp.Node, st: State) -> V:
        leaves, tags, fields, place = set(), {"table"}, {}, 0
        for key, x in n.items:
            v = self.eval(x, st)
            if key is None:
                place += 1
                fields[place] = v
                if x.k == "Vararg" and x is n.items[-1][1] and v.leaves and v.direct:
                    return v.but(tags=v.tags | {"table"})  # { ... }
            elif key.k in ("Str", "Num"):
                fields[key.value] = v
            else:
                self.eval(key, st)
            leaves |= {leaf for leaf in v.leaves if not proven(V(frozenset([leaf]), v.facts, direct=v.direct), st) & SURE}
            tags |= v.tags & {"sum", "coords"}
        return V(frozenset(leaves), tags=frozenset(tags), fields=fields if len(fields) < 60 else None)

    def name(self, n: lp.Node, st: State) -> V:
        d = n.decl
        if d is None:
            v = st.env.get(("g", n.name))
            if v is not None:
                return v
            if n.name == "source":
                if self.inside:
                    self.uses_source = True
                    if st.yielded and self.side.name == "server" and self.side.res is self.home:
                        self.stale.append((self.script.rel, n.line, st.yielded))
                return V(tags=frozenset(["src", "mine"]))
            return self.latch(n, V(tags=self.field_tags(n.name) | {"server"}, fn=("g", n, self.script, self.side)))
        v = st.env.get("self" if d.kind == "self" else ("d", id(d)))
        if v is not None and v.among and (sure := st.facts.get(("case", v.among[0]))):
            return v.among[1][next(iter(sure))[1]]
        if v is not None:
            return v.but(const=None, fields=None, text=None) if d.writes and (v.const or v.fields) and id(d) in self.script.shared else v
        if d.kind == "local" and d.value is not None and not d.writes and d.value.k in ("Str", "Num", "True", "False"):  # an upvalue
            return self.eval(d.value, st)
        return self.latch(n, V(tags=self.field_tags(d.name) | {"server"}, fn=("g", n, self.script, self.side)))

    def latch(self, n: lp.Node, v: V) -> V:
        """`if robbed then return end ... robbed = true`: one name for all, turned round by the function that asks for it."""
        turned = {x.up.values[i].k for x in self.script.nodes if x.k == "Name" and x.write and x.name == n.name and x.decl is n.decl and x.up.k == "Assign"
                  and x.owner in self.stack and (i := x.up.targets.index(x)) < len(x.up.values)} if self.inside and (n.decl is None or n.decl.writes) else ()
        return v.but(t=passed("lock")) if "False" in turned else v.but(f=passed("lock")) if "True" in turned else v

    def reached(self, base: V, n: lp.Node, st: State) -> None:
        """Items[name].price raises when name is unknown, so past it the lookup succeeded."""
        if base.t and not base.leaves and not n.safe:
            st.assume(base.t, n.line, self.file())

    def index(self, n: lp.Node, st: State) -> V:
        key = key_of(n)
        if key and (v := st.env.get(key)) is not None:
            return v
        return self.pick(n, self.eval(n.obj, st), st)

    def pick(self, n: lp.Node, base: V, st: State) -> V:
        """base[key]"""
        self.reached(base, n, st)
        if n.key.k in ("Str", "Num"):
            return self.member(base, n.key.value, st)
        idx = self.eval(n.key, st)
        if idx.const and base.fields and idx.const[0] in base.fields:
            return base.fields[idx.const[0]]
        if not idx.leaves and base.fields and "*" in base.fields:
            return base.fields["*"]
        if idx.const and self.entry.bound and (fixed := self.entry.bound.get((self.side.place(n, self.script), idx.const[0]))) is not None:
            return fixed
        place = None
        if not (base.leaves and "player" not in base.tags):
            place = self.side.place(n, self.script)
            if place is None and base.fn and base.fn[0] == "g":
                held = base.fn[3].place(base.fn[1], base.fn[2])
                place = held and (held[0], (*held[1], "*"))
            if place in self.entry.bound:
                return self.entry.bound[place]
        if base.leaves and "player" not in base.tags:
            if "index" in idx.tags:  # `for i = 1, #lines do lines[i]` is the same as ipairs(lines)
                return self.member(base, "*", st)
            return V(base.leaves, tags=base.tags & {"clientcoords"})
        name = lp.dotted(n.obj) or ""
        last = name.rpartition(".")[2]
        tags = base.tags & {"money", "job", "perm", "player", "server", "mine", "other"} | (idx.tags & {"other"})
        if idx.const and str(idx.const[0]).lower() in ORDINARY:  # level[need] with need = 'user'
            tags |= {"ordinary"}
        store = (place, (), idx.leaves, idx.direct) if place else None
        if PLAYERS.match(last) and not base.leaves and not idx.const:  # Players[src]: the player's own data, as if a function had returned it
            whose = idx.tags & {"mine", "other"} or ({"other"} if idx.leaves else set())
            return V(idx.leaves, tags=frozenset({"player"} | whose), t=frozenset(("fact", x, "exists") for x in idx.leaves),
                     direct=idx.direct)
        limit = passed("cooldown") if LIMIT.search(name) else NONE
        # filled while the server runs, or part of what the player has: an entry is something that happened
        kept = key_of(n.obj) in self.side.state or "player" in base.tags
        if idx.leaves:
            self.use("key", name or "table", n, {"key": idx}, st)
            known = frozenset(("fact", leaf, "known") for leaf in idx.leaves) if idx.direct else NONE
            if not idx.direct and "number" in idx.facts:
                known = frozenset(("fact", leaf, x) for leaf in idx.leaves for x in ("max", "finite", "int"))
            return V(tags=tags | {"lookup"}, t=known | limit | (passed("state") if kept else NONE), f=(passed("lock") | limit) if kept else NONE,
                     of=idx.leaves, store=store)
        if "other" in idx.tags:
            return V(tags=tags, store=store)
        if idx.tags & {"src", "mine"}:
            tags |= {"mine"}
            if PERM.search(name) and not limit:
                return V(tags=tags, t=passed("perm", f"{name}[...]"), f=refused("perm", f"{name}[...]"), store=store)
            if not kept and not limit and "job" in idx.tags | base.tags:
                return V(tags=tags | {"job"}, t=passed("job", f"{name}[...]"), f=refused("job", f"{name}[...]"), store=store)
            if "perm" in idx.tags and not limit:  # level[me.group] is the sender's rank as well
                tags |= {"perm"}
                if not kept and not self.for_all(n.obj):
                    return V(tags=tags, t=passed("perm", f"{name}[...]"), f=refused("perm", f"{name}[...]"), store=store)
        if idx.const is None and (base.fn and kept or "record" in base.tags):  # a table of the resource, by player or by record
            return self.recall(V(tags=tags | {"record"}, t=passed("state") | limit, f=passed("lock") | limit, store=store))
        return self.recall(V(tags=tags, t=limit, f=limit, store=store))

    def for_all(self, table: lp.Node) -> bool:
        """`{ user = 0, admin = 2 }`: a list of all ranks. To be in it is no right."""
        spot = self.side.place(table, self.script)
        return spot is not None and any(spot[0].kept((*spot[1], x)) for x in ORDINARY)

    def arith(self, op: str, a: V, b: V, st: State, n: lp.Node) -> V:
        leaves = a.leaves | b.leaves
        tags = (a.tags | b.tags) & {"money", "coords", "clientcoords", "time", "dist", "clientdist", "mine", "other", "record", "times", "cast"}
        facts = NONE
        both = [x for x in (a, b) if x.leaves]
        if both:
            facts = frozenset.intersection(*[proven(x, st) for x in both])  # what holds here goes with the sum, out of a loop too
            if op == "*":
                for x in both:
                    have = proven(x, st)
                    if not have & SURE and ("max" not in have or "wraps" in have and "limit" not in have and "max" not in x.facts):
                        tags |= {"times"}
                        x = x.but(tags=x.tags | {"times"})
                    self.use("times", "*", n, {"factor": x}, st)
            if op == "-" and not a.leaves and "min" in facts:
                tags |= {"less"}  # what is left of the server's number after the client's
        elif a.const and b.const and _number(a.const[0]) and _number(b.const[0]) and op in ("+", "-", "*"):
            x, y = a.const[0], b.const[0]
            return V(const=(x + y if op == "+" else x - y if op == "-" else x * y,))
        if op in ("+", "-"):
            tags |= {"sum"} | ({"minus"} if op == "-" else set())
            if op == "-":
                facts = facts - {"min", "positive", "below"} | (st.facts.get(self.gap(n.l, n.r), NONE) if n.k == "Bin" else NONE)
        if op == "-" and ("coords" in tags or "clientcoords" in tags):
            tags -= {"sum", "minus"}
        if op == "%" and a.leaves and not b.leaves:
            if b.const and b.const[0] == 1:
                return V(a.leaves, tags=frozenset(["mod"]), direct=a.direct)
            return V(a.leaves, facts | {"max", "min", "finite"})
        return V(leaves, facts, frozenset(tags))

    def binary(self, n: lp.Node, st: State) -> V:
        op = n.op
        if op in ("and", "or"):
            a = self.eval(n.l, st)
            certain = holds(a)
            if op == "or" and last_as_fallback(n):
                self.use("fallback", lp.dotted(n.l.obj) or "table", n, {"key": self.eval(n.l.key, st)}, st)
            if certain is (op == "or"):
                return a
            if op == "or" and "chosen" in a.tags and certain is None:  # `up and add(n) or take(-n)` when up is sure
                return a.but(tags=a.tags - {"chosen"})
            rest = st.copy()
            rest.assume(a.t if op == "and" else a.f, n.line, self.file())
            b = self.eval(n.r, rest)
            st.yielded, st.yields = rest.yielded, rest.yields
            if rest.dead and certain is None:  # `local n = tonumber(n) or error('a number, please')`
                st.assume(a.f if op == "and" else a.t, n.line, self.file())
                return a
            if certain is not None:
                return b.but(tags=b.tags | {"chosen"}) if op == "and" and n.up.k == "Bin" and n.up.op == "or" else b
            if op == "and":
                self.halves[id(n)] = b.f
                # facts found while reading the right side, `stock.count` in `n > 0 and stock.count >= n`, hold as well
                more = frozenset(("fact", leaf, x) for leaf, xs in rest.facts.items() for x in xs - st.facts.get(leaf, NONE)) if rest.facts != st.facts else NONE
                missing = a.f  # `n and n % 1 ~= 0`: where n is nil it is no fraction either
                if a.direct and n.l.k in ("Name", "Index"):
                    missing = a.f | {x for x in b.f if x[0] == "fact" and x[1] in a.leaves and x[2] in ("int", "finite")}
                may = b.leaves and any(x[0] == "flag" and x[1] in ("perm", "job") for x in a.t)  # `IsAdmin(src) and target or src`
                held = b.facts | (proven(b, rest) & FINITE if b.leaves else NONE)  # `n == n and floor(n) or 0`
                return V(b.leaves, held | {"checked"} if may else held, b.tags | a.tags & {"mine", "other", "money", "job", "perm"},
                         a.t | b.t | more,
                         common([missing, a.t | b.f]) | _either(missing, a.t | b.f) if holds(b) is None else a.f, b.fn,
                         (False,) if holds(b) is False else None, b.direct, fields=b.fields, of=b.of, store=b.store)
            v = join(a, b).but(t=common([a.t, a.f | b.t]) | _either(a.t, a.f | b.t), f=a.f | b.f)
            if a.const is None and b.const and a.direct:
                return v.but(direct=True, facts=a.facts)
            return v
        a, b = self.eval(n.l, st), self.eval(n.r, st)
        if op in ("==", "~=", "<", "<=", ">", ">="):
            same = _same(a, b) if op in ("==", "~=") else None
            t, f = self.compare(op, a, b, n)
            for x, y in ((a, b), (b, a)) if op in ("==", "~=") else ():
                if (y.tags & {"src", "mine"} or "row" in x.tags and not y.const) and not y.leaves and x.leaves | x.of and not x.const:
                    self.use("whose", "==", n, {"value": V(x.leaves | x.of)}, st)
            if "clientdist" in a.tags | b.tags and op not in ("==", "~="):
                self.use("range", "#", n, {"place": a if "clientdist" in a.tags else b}, st)
            if op in ("<", ">") and same is None:  # amount > 0 for something below zero
                low, high = (a, b) if op == "<" else (b, a)
                if low.const and _number(low.const[0]) and high.leaves:
                    have = proven(high, st)
                    if "below" in have and low.const[0] >= 0 or "positive" in have and low.const[0] == 0:
                        return V(const=("positive" in have and "below" not in have,))
            return V(tags=frozenset(["bool"]), t=t, f=f, const=None if same is None else (same == (op == "=="),))
        if op == "..":
            leaves = a.leaves | b.leaves
            safe = [proven(x, st) & {"number", "int", "known", "checked", "plain", "flat"} for x in (a, b) if x.leaves]
            text = known_text(a) + known_text(b) if a.const or a.text or b.const or b.text else None
            facts = frozenset.intersection(*safe) or (frozenset(["number"]) if all(x - {"flat"} for x in safe) else NONE) if safe else NONE
            out = V(leaves, facts, (a.tags | b.tags) & {"mine", "other", "plate", "bag"} | {"text"} | converted([a, b]), const=(text,)
                    if text is not None and not leaves and "\0" not in text else None, text=text)
            return self.labelled(out, n, st)
        return self.arith(op, a, b, st, n)

    def labelled(self, v: V, n: lp.Node, st: State) -> V:
        """`'boot_' .. plate`: a name made of something the client of the driver can change."""
        if v.tags & {"plate", "bag"} and v.text and v.text.strip("\0") and self.inside and n.up.k != "Bin":
            self.uses.append(self.spot("text", v.text, n, {"id": v}, st))
        return v

    @staticmethod
    def gap(a: lp.Node, b: lp.Node) -> tuple:
        """The place in State.facts for what is known about a - b of two variables."""
        return ("-", key_of(a), key_of(b)) if a.k == b.k == "Name" else ()

    def compare(self, op: str, a: V, b: V, n: lp.Node) -> tuple[frozenset, frozenset]:
        tags = a.tags | b.tags
        ordered = op in ("<", "<=", ">", ">=")
        both, yes, no = NONE, NONE, NONE
        if ordered:
            if "dist" in tags and ("mine" in tags or "other" not in tags):
                both |= passed("distance")
            if "clientdist" in tags:
                loose = "clientdist" in (a if op in (">", ">=") else b).tags  # `if #(a - b) > 5 then return end`
                yes, no = passed("clientdistance"), passed("clientdistance", LOOSE if loose else "")
            if "time" in tags:
                both |= passed("cooldown")
        if "money" in tags and (ordered or b.const or a.const):
            both |= passed("funds")
        nil = a.const and a.const[0] is None or b.const and b.const[0] is None
        for what in ("job", "perm"):
            theirs = any("other" in x.tags and "mine" not in x.tags for x in (a, b))
            if any(what in x.tags and sender(x) for x in (a, b)) and not theirs and not nil and not (a.leaves or b.leaves):
                const = b.const or a.const
                common = bool(const and str(const[0]).lower() in ORDINARY or "ordinary" in tags)
                turned = bool(op == "~=" or ordered and (op in ("<", "<=")) == (what in a.tags and sender(a)))  # `rank < 3`, `3 > rank`
                text = self.source(n)  # `if role ~= 'boss' then return end`: those who pass are the ones with role == 'boss'
                lets_in = text if common == turned else f"{self.source(n.l)} {OPPOSITE[op]} {self.source(n.r)}"
                good, bad = passed(what, lets_in), refused(what, text)
                yes, no = yes | (bad if common else good), no | (good if common else bad)
                if turned:
                    yes, no = no, yes
        zero = any(x.const and x.const[0] == 0 for x in (a, b))
        kept = "record" in tags and (zero if ordered else not yes)  # what the server wrote down about the sender
        field = {"player", "mine"} <= tags and not (nil or ordered or yes)
        if kept or field or {"row", "mine"} <= tags and not nil or "size" in tags and tags & {"about", "mine"}:
            both |= passed("state")
        t, f = set(both | yes), set(both | no)
        if ordered and n.l.k == n.r.k == "Name":  # `if left < count then give(count - left) end`
            t.add(("fact", self.gap(*((n.r, n.l) if op in ("<", "<=") else (n.l, n.r))), "min"))
            f.add(("fact", self.gap(*((n.l, n.r) if op in ("<", "<=") else (n.r, n.l))), "min"))
        if "affected" in tags and a.tags and b.const and _number(b.const[0]):  # `changed == 0`: the statement found no row
            x = b.const[0]
            (f if {"==": x == 0, "~=": x != 0, "<": 0 < x, "<=": 0 <= x, ">": 0 > x, ">=": 0 >= x}[op] else t).update(a.t)
        if op in (">", ">="):
            a, b, op = b, a, "<" if op == ">" else "<="
        if op in ("<", "<=") and "size" in (a if a.leaves else b).tags:  # the length of a text or a list, not the value
            if a.leaves and not b.leaves:
                t |= {("fact", x, "short") for x in a.leaves}
            elif b.leaves and not a.leaves:
                f |= {("fact", x, "short") for x in b.leaves}
            return frozenset(t), frozenset(f)
        if op in ("<", "<="):  # a < b
            top = "max", "wraps" if "times" in (a if a.leaves else b).tags else "limit"  # `price * n < cash` does not limit n
            if a.leaves and not b.leaves and ("below" in a.facts or "less" in a.tags):  # `balance - n < 0`: what is left bounds n from the other side
                f |= {("fact", x, y) for x in a.leaves for y in top}
            elif a.leaves and not b.leaves:
                t |= {("fact", x, y) for x in a.leaves for y in ("finite", *top)}
                if a.direct and not _negative(b):
                    f |= {("fact", x, y) for x in a.leaves for y in (("min", "positive") if _above(b, op == "<") else ("min",))}
            elif b.leaves and not a.leaves:
                if b.direct and not _negative(a):
                    t |= {("fact", x, y) for x in b.leaves for y in (("min", "finite", "positive") if _above(a, op == "<=") else ("min", "finite"))}
                f |= {("fact", x, y) for x in b.leaves for y in top}
            return frozenset(t), frozenset(f)
        eq, ne = self.equal(a, b)
        for x, y, thing in ((a, b, n.l), (b, a, n.r)):  # `gangs[id].leader == me`: whoever owns a thing decides about it
            if y.tags & {"src", "mine"} and not y.leaves and x.of and not x.leaves and "player" not in x.tags and OWNER.search(_key(thing)):
                eq |= passed("owns", self.source(n).replace("~=", "=="))
        if op == "~=":
            eq, ne = ne, eq
        return frozenset(t | eq), frozenset(f | ne)

    @staticmethod
    def equal(a: V, b: V) -> tuple[set, set]:
        """What a == b proves, and what a ~= b does."""
        t, f = set(), set()
        for x, y in ((a, b), (b, a)):  # it is the sender's own, or belongs to them
            if y.tags & {"src", "mine"} and not y.leaves and not (x.const and x.const[0] is None):
                t |= {("fact", leaf, "owner") for leaf in x.leaves | x.of}
            if "src" in y.tags and x.const and x.const[0] in (0, "", None):  # the console, not a player
                t |= passed("perm", CONSOLE)
        if b.leaves and not a.leaves:
            a, b = b, a
        if a.leaves and b.leaves:
            if a.leaves == b.leaves:
                t |= {("fact", x, y) for x in a.leaves for y in (("finite", "int") if "floored" in a.tags | b.tags else ("finite",))}
        elif a.leaves:
            const = b.const[0] if b.const else _MISSING
            if "type" in a.tags:
                got = {"number": ("number", "typed"), "integer": ("int", "finite", "number", "typed"), "float": ("number", "typed"),
                       "string": ("string",)}.get(const, ()) if isinstance(const, str) else ()
                t |= {("fact", x, y) for x in a.leaves for y in got}
            elif "mod" in a.tags and const == 0:
                t |= {("fact", x, y) for x in a.leaves for y in ("int", "finite", "number")}
            elif const is not None and not isinstance(const, bool) and a.direct and "size" not in a.tags and "other" not in b.tags:
                t |= {("fact", x, "known") for x in a.leaves}
        for x, y in ((a, b), (b, a)):
            if x.among and y.const and y.const[0] in x.among[1]:
                t.add(("fact", ("case", x.among[0]), ("=", y.const[0])))
            if y.const and y.const[0] is not None and x.direct and len(x.leaves) == 1:
                t |= {("fact", ("case", leaf), ("=", y.const[0])) for leaf in x.leaves}
        for x, y in ((a, b), (b, a)):  # lookup == nil and friends
            if y.const and (y.const[0] is None or y.const[0] is False and not (x.leaves and "player" not in x.tags)):
                t |= x.f
                f |= x.t
            elif x.t and not x.leaves and not (y.const and y.const[0] is not True):
                t |= x.t
        return t, f

    def source(self, n: lp.Node) -> str:
        """The text of an expression, for people."""
        text = " ".join(self.script.f.text[n.a:n.b].split()) if n.b else names_called(n) if n.k in ("Call", "Method") else ""
        return text if len(text) <= 70 else text[:67] + "..."

    # -- calls
    def call(self, n: lp.Node, st: State, used: bool = True) -> V:
        name = names_called(n)
        base, callee = UNKNOWN, None
        last = last_of(name)
        if "funds" in meaning(last):
            self.weighed = True
        if n.k == "Method":
            base = self.eval(n.obj, st)
        elif n.fn.k == "Index":
            base = self.eval(n.fn.obj, st)
            key = key_of(n.fn)
            callee = st.env.get(key) if key else None
            if callee is None:
                callee = self.pick(n.fn, base, st)
        elif n.fn.k == "Name":
            callee = st.env.get(("d", id(n.fn.decl)) if n.fn.decl else ("g", name))
        else:
            callee = self.eval(n.fn, st)
        args = self.arguments(n.args, st)
        if name == "exports" or name.startswith("exports.") and n.k == "Call":
            return UNKNOWN
        if name == "table.insert" and len(args) == 2:
            self.put(n.args[0], args[0], args[1], st)
        if name == "assert" and args:
            st.assume(args[0].t, n.line, self.file())
            return args[0].but(node=None)
        if name == "error":
            st.dead = True
            return UNKNOWN
        if name in SYNC_CALLERS and args:
            rest = args.after(2 if name == "xpcall" else 1)
            hits = [h for h in self.bodies(args[0]) if h[0] not in self.stack]
            if args[0].store and not hits:
                self.dispatch(args[0].store, n, rest, st)
            return V(node=[self.inline(n, hits, rest, st) if hits and self.room() else self.unseen(rest)])
        row = classify(n, name)
        hits = self.targets(n, callee, row, name)
        if hits and self.room():
            v = self.inline(n, hits, args, st, base)
            if v.fields and PLAYER_OF.match(last) and args and _mine(args[0]):  # an object the project builds around the sender's data
                own = {"player", "mine"}
                v = v.but(fields={k: x if x.leaves or x.const or x.fn else x.but(tags=x.tags | own) for k, x in v.fields.items()})
            return v
        if callee is not None and callee.store and not row:  # `people[src].RemoveMoney()` says by its name what it does
            self.dispatch(callee.store, n, args, st)
            return UNKNOWN
        if row:
            self.record(row, n, name, base, args, st, used)
        self.closures(n, name, args, st)
        if self.side.call_yields(n, self.script) == 2:
            st.yielded = st.yielded or (self.path[0][2] if self.path else n.line)  # the line in the handler
            st.yields += 1
        return self.result(n, name, last, base, args, row, st)

    def room(self) -> bool:
        return len(self.stack) - self.floor <= self.DEPTH and self.steps < self.BUDGET

    @staticmethod
    def bodies(v: V) -> list[tuple]:
        """[(function, script, side, names it took along)] behind a value."""
        if not v.fn:
            return []
        return [(*hit, None) for hit in v.fn[3].reach(v.fn[1], v.fn[2])] if v.fn[0] == "g" else [v.fn]

    def targets(self, n: lp.Node, callee: V | None, row: tuple | None, name: str) -> list[tuple]:
        """The functions in view that this call runs. A name the rules know says more than code of another resource."""
        if row and row[0] == "place":
            return []
        hits = self.bodies(callee) if callee is not None and callee.fn else [(*hit, None) for hit in self.side.reach(function_of(n), self.script)]
        if row or name in PASS or name in PURE or name in ENTRY_CALLS:
            hits = [h for h in hits if h[2].res is self.side.res]
        return [h for h in hits if h[0] not in self.stack][:3]

    def dispatch(self, store: tuple, n: lp.Node, args: Args, st: State) -> None:
        table, path, names, raw = store
        if self.inside and table:
            whole = frozenset(leaf for v in args if v.direct for leaf in v.leaves if any(len(x) > len(leaf) and x[:len(leaf)] == leaf for x in names))
            self.dispatches.append(Dispatch(table, path, names, raw, *self.where(n.line), whole, frozenset(st.flags)))

    def nth(self, args: Args, i: int, name: str) -> V:
        """What parameter i of a called function gets."""
        if i < min(len(args), args.open):
            return args[i]
        t = args.tail
        if t is None:
            return NIL
        if i < args.open:
            return UNKNOWN
        if t.direct and len(t.leaves) == 1:
            leaf = next(iter(t.leaves))
            if any(d.name == name for d in self.scope.params):  # another value than the parameter of that name
                name = f"...{name}"
            v = self.client((name,) if leaf == ("...",) else (*leaf, name))
            return v if v.const else v.but(facts=v.facts | t.facts)
        return t

    def arrive(self, fn: lp.Node, args: Args, st: State) -> Args:
        """A registered function is reached: from here on its own parameters name what the client sent."""
        given = [self.nth(args, i, d.name) for i, d in enumerate(fn.params)]
        checked, rest = NONE, False
        if self.entry.start:  # the project's own code in front of the handler may turn NaN away
            w_fn, w_script, _, _, first, _ = self.entry.start
            checked, rest = nanguard.finite(w_fn, w_script, self.entry.picked, first, len(fn.params))
        out, self.args, self.scope = Args(), [], fn

        def renamed(v: V, leaf: tuple, more: frozenset = NONE) -> V:
            if not v.leaves or "player" in v.tags:
                return v
            if v.fields and not v.direct:
                fields = {k: renamed(x, (*leaf, str(k)), more) for k, x in v.fields.items()}
                return v.but(leaves=frozenset().union(*[x.leaves for x in fields.values()]), fields=fields)
            v = V(frozenset([leaf]), proven(v, st) | more, direct=True)
            fixed = self.client(leaf)
            return fixed if fixed.const else v
        for i, (d, v) in enumerate(zip(fn.params, given)):
            if v.leaves and "player" not in v.tags:
                self.args.append(d.name)
            out.append(renamed(v, (d.name,), FINITE if i in checked else NONE))
        if fn.vararg and (args.tail is not None and args.tail.leaves or any(v.leaves for v in args[len(fn.params):])):
            self.args.append("...")
            out.open, out.tail = len(out), V(frozenset([("...",)]), FINITE if rest else NONE, direct=True)
        return out

    def inline(self, n: lp.Node, hits: list, args: Args, st: State, base: V = UNKNOWN) -> V:
        """Runs a function in view with these arguments. Its checks count for the caller when they decide the result."""
        results = []
        method = n.k == "Method" and not names_called(n).startswith("exports.")
        step = (self.side.res.name, self.script.rel, n.line, names_called(n))
        arrived = False
        for fn, script, side, env in hits:
            sub, given = st.below(env), args
            colon = fn.up.k == "Function" and fn.up.method
            if colon and (method or args):
                sub.env.own["self"] = base if method else args[0]
                given = args if method else args.after(1)
            elif method:
                given = args.before(base)
            keep = self.script, self.side, self.returns, self.breaks, self.path, self.inside, self.floor, self.scope
            if not self.inside and (fn is self.entry.fn or id(fn) in self.scopes):
                given = self.arrive(fn, given, st)
                sub.facts = {}
            if fn is self.entry.fn and not self.inside:
                self.path, self.inside, self.floor = [], True, len(self.stack)
                arrived = self.arrived = True
            else:
                self.path = [*self.path, step]
            for i, d in enumerate(fn.params):
                sub.env.own[("d", id(d))] = self.nth(given, i, d.name)
            if fn.vararg:
                rest = given.after(len(fn.params))
                v = rest.tail if rest.tail is not None and rest.open == 0 else UNKNOWN
                for x in rest[:rest.open]:
                    v = x if v is UNKNOWN else join(v, x)
                sub.env.own["..."] = v.but(node=rest)
            self.script, self.side, self.returns, self.breaks = script, side, [], []
            self.stack.append(fn)
            end = self.block(fn.body, sub)
            self.stack.pop()
            if not end.dead:
                self.returns.append((Args(), end))
            if arrived:
                for vals, s in self.returns:
                    if s is end or vals and holds(vals[0]) is not False:
                        self.note(s)
            results += self.returns
            self.script, self.side, self.returns, self.breaks, self.path, self.inside, self.floor, self.scope = keep
        if not results:  # it always raises or never returns
            return UNKNOWN
        before = st.items()
        yes, no, value = [], [], None
        extra: list[V] = []
        for vals, s in results:
            s.dead = False
            v = vals[0] if vals else NIL
            kept, certain = s.items() - before, holds(v)
            if certain is not False:
                yes.append(kept | v.t)
            if certain is not True:
                no.append(kept | v.f)
            if not (v.const and v.const[0] is None):
                w = v.but(facts=v.facts | (proven(v, s) if v.leaves else NONE), t=NONE, f=NONE, node=None)
                value = w if value is None else join(value, w)
            for i, x in enumerate(vals[1:]):
                if i < len(extra):
                    extra[i] = join(extra[i], x)
                else:
                    extra.append(x)
        firsts = [decided(vals[0], s) if vals else None for vals, s in results]
        if len(set(firsts)) > 1 and _MISSING not in firsts and extra:
            value, extra = self.sorted_by_first(firsts, results, value, extra)
        end = merge([s for _, s in results])
        if any(side.res is not self.side.res and not side.waits(fn, script) for fn, script, side, _ in hits):
            end.yielded, end.yields = st.yielded, st.yields  # another resource waits only now and then, as when it loads something
        for k, v in end.env.own.items():  # the callee's locals are gone, what it did to shared names stays
            if isinstance(k, tuple) and (k[0] == "g" or st.env.get(k) is not None):
                st.env.own[k] = v
        st.facts, st.flags, st.failed, st.done = end.facts, end.flags, end.failed, end.done
        st.yielded, st.yields, st.funds = end.yielded, end.yields, end.funds
        out = value or NIL
        if no and holds(out):
            out = out.but(tags=out.tags | {"maybe"})
        t, f = common(yes), common(no)
        const = out.const if len(results) == 1 or value is None else None
        if not arrived and const is None:
            t, f = self.said(t, n, args), self.said(f, n, args)
            if not any(x[1] in ("perm", "job") for x in t | f if x[0] != "fact"):
                sure, unsure = self.named(n, base, args)
                t, f = t | sure, f | unsure
        f |= frozenset(Mark(("failed", x[1]), x.label) for x in t if x[0] == "flag" and x[1] in ("perm", "job"))
        last, mine = last_of(names_called(n)), any(map(_mine, args))
        if "funds" in meaning(last):
            t, f = t | passed("funds") | {("fact", leaf, "known") for x in args for leaf in x.leaves}, f | passed("funds")
            out = out.but(tags=out.tags | {"money"})
        elif PLAYER_OF.match(last) and not out.leaves and not out.const:
            out = out.but(tags=out.tags | {"player"} | ({"mine"} if mine else set()))
        if mine and "mine" not in out.tags:
            out = out.but(tags=out.tags | {"about"})  # looked up for the sender: `#characters(license) >= 3`
        return out.but(t=t, f=f, const=const, node=extra or None)

    @staticmethod
    def sorted_by_first(firsts: list, results: list, value: V | None, extra: list[V]) -> tuple[V | None, list[V]]:
        """The results of a function that stand together, for `local action, amount = parse(data)`."""
        rows: dict = {}
        for first, (vals, s) in zip(firsts, results):
            row = [x.but(facts=x.facts | proven(x, s), t=NONE, f=NONE) if x.leaves else x for x in vals[1:]]
            row += [NIL] * (len(extra) - len(row))
            rows[first] = [join(a, b) for a, b in zip(rows[first], row)] if first in rows else row
        group = object()
        extra = [x.but(among=(group, {k: row[i] for k, row in rows.items()})) for i, x in enumerate(extra)]
        return value and value.but(among=(group, {k: V(const=(k,)) for k in rows})), extra

    def asked(self, n: lp.Node, args: list[V]) -> str:
        """A call in the author's words, with the values that names have in this case: HasRight(src, 'bans')."""
        fixed = [repr(v.const[0]) if a.k in ("Name", "Index", "Bin") and v.const and isinstance(v.const[0], (str, int, float)) else None
                 for a, v in zip(n.args, args)]
        if not any(fixed):
            return self.source(n)
        return f"{names_called(n)}({', '.join(x or self.source(a) for a, x in zip(n.args, fixed))})"

    def said(self, items: frozenset, n: lp.Node, args: list[V]) -> frozenset:
        """The caller's own words for a permission that a function checked."""
        words = self.asked(n, args) if items else ""
        return frozenset(Mark(x, words) if x[0] != "fact" and x[1] in ("perm", "job") else x for x in items)

    def named(self, n: lp.Node, base: V, args: list[V]) -> tuple[frozenset, frozenset]:
        """What a function of this name decides about the sender when its result is tested."""
        name = names_called(n)
        means = meaning(last_of(name)) - {"funds"} | ({"perm"} if {name, last_of(name)} & self.side.code.guards else set())
        if not means or not _about_sender(base, args):
            return NONE, NONE
        yes = no = NONE
        for what in means & {"perm", "job"}:
            yes, no = yes | passed(what, self.asked(n, args)), no | refused(what, self.asked(n, args))
        both = frozenset().union(*[passed(x) for x in means & {"distance", "cooldown"}])
        return yes | both, no | both

    def closures(self, n: lp.Node, name: str, args: Args, st: State) -> None:
        """Functions passed along run with what is known here; behind an async call `source` is gone."""
        for v in args:
            if not v.fn or v.fn[0] == "g" or v.fn[0] in self.stack or not self.room():
                continue
            fn, script, side, env = v.fn
            sub = st.below(env)
            if ASYNC_CALLERS.search(name):
                sub.yielded = sub.yielded or (self.path[0][2] if self.path else n.line)
                sub.yields += 1
            others = [x for x in args if x is not v]
            row = self.database(args) if is_sql(name) else None
            tags = {"mine"} if any(_mine(x) for x in others) else set()
            for i, d in enumerate(fn.params):
                about = frozenset().union(*[x.leaves for x in others])
                sub.env.own[("d", id(d))] = row if row and i == 0 else V(tags=self.field_tags(d.name) | tags, of=about)
            keep = self.script, self.side, self.returns, self.breaks
            self.script, self.side, self.returns, self.breaks = script, side, [], []
            self.stack.append(fn)
            self.block(fn.body, sub)
            self.stack.pop()
            self.script, self.side, self.returns, self.breaks = keep

    def result(self, n: lp.Node, name: str, last: str, base: V, args: Args, row: tuple | None, st: State) -> V:
        a = args[0] if args else UNKNOWN
        leaves = frozenset().union(*[x.leaves for x in args]) if args else NONE
        if name == "tonumber" or name == "math.tointeger":
            if a.const:
                return a if _number(a.const[0]) else UNKNOWN
            got = {"number"} | ({"int", "finite"} if name == "math.tointeger" else set())
            return a.but(facts=a.facts | got, tags=a.tags | {"cast"}, t=frozenset(("fact", x, y) for x in a.leaves for y in got), f=NONE,
                         node=None, fn=None)
        if name in ("type", "math.type"):
            t = frozenset(("fact", x, "number") for x in a.leaves) if name == "math.type" else NONE
            kind = "function" if self.bodies(a) else "table" if a.fields is not None else _type(a.const[0]) if a.const else ""
            return V(a.leaves, tags=frozenset(["type"]), t=t, direct=a.direct, const=(kind,) if kind and name == "type" and not a.leaves else None)
        if ROUND.search(name) and args:
            return a.but(facts=a.facts | {"int"}, tags=a.tags | {"floored"}, t=NONE, f=NONE, node=None, const=None)
        if name in ("math.min", "math.max") and len(args) > 1:
            fact, fixed = "max" if name == "math.min" else "min", any(not x.leaves for x in args)
            facts = set(a.facts if a.leaves else args[1].facts) | ({fact} if fixed else set())
            if fixed and not a.leaves:  # math.max(1, n) gives 1 for NaN, math.max(n, 1) gives NaN
                facts.add("finite")
            return V(leaves, frozenset(facts), a.tags | args[1].tags)
        if name in ("math.clamp", "lib.math.clamp"):
            return V(leaves, a.facts | {"min", "max", "finite"})
        if name == "math.abs":
            return V(leaves, a.facts | {"min"}, a.tags)
        if name == "GetCurrentResourceName" or name == "GetInvokingResource" and self.path:
            return V(const=(self.side.res.name if name == "GetCurrentResourceName" else self.home.name,))
        text = name in PASS or n.k == "Method" and n.name in STRING_METHODS
        if text and last in ("match", "find", "gsub", "rep"):
            return self.pattern(last, [base, *args] if n.k == "Method" else [*args])
        if text:
            return self.passed_on(n, name, last, base, args, leaves, st)
        if name in CLOCK:
            return V(tags=frozenset(["time"]))
        about = {"mine"} if _mine(base) or any(_mine(x) for x in args) else {"other"} if leaves or "other" in base.tags or any("other" in x.tags
                for x in args) else set()
        if last == "GetEntityCoords":
            return V(tags=frozenset({"coords"} | about))
        if last == "GetVehicleNumberPlateText":
            exists = frozenset(("fact", x, "exists") for x in leaves)
            return V(tags=frozenset({"plate"} | about), t=exists, f=exists, of=leaves)
        if last == "Entity":
            v = self.unseen(args)
            return v.but(tags=v.tags | {"bag"} | about)
        if last == "GetPlayerPed":
            return V(a.leaves, tags=frozenset({"ped"} | about), direct=a.direct)
        if name in ("NetworkGetEntityFromNetworkId", "NetToVeh", "NetToEnt", "NetToPed", "NetToObj", "GetVehiclePedIsIn"):
            self.use("key", name, n, {"key": a}, st)
            return V(a.leaves, tags=frozenset({"entity"} | about), direct=a.direct)
        if last in ("GetPlayers", "GetActivePlayers", "GetExtendedPlayers", "GetQBPlayers"):
            return V(tags=frozenset(["players"]))
        if name == "setmetatable":
            return a
        if name in PURE:
            return UNKNOWN
        if is_sql(name):
            return self.database(args)
        tags = set(self.field_tags(last)) | about
        if "funds" in meaning(last):
            return V(tags=frozenset({"money"} | about), t=passed("funds") | {("fact", x, "known") for x in leaves}, f=passed("funds"), of=leaves)
        if row and row[0] in ("money-", "item-"):
            return V(tags=frozenset(["bool"]), t=passed("paid") | {("fact", x, y) for x in leaves for y in ("known", "max", "finite")})
        if PLAYER_OF.match(last) or last in ("Player", "GetPlayerIdentifier", "GetPlayerIdentifierByType", "GetPlayerIdentifiers"):
            what = {"player"} if PLAYER_OF.match(last) else set()
            if a.leaves:
                return V(a.leaves, a.facts, frozenset(what | about), t=frozenset(("fact", x, "exists") for x in a.leaves), direct=a.direct)
            return V(tags=frozenset(what | about))
        yes, no = self.named(n, base, args)
        if natives_named(name):
            exists = frozenset(("fact", x, "exists") for x in leaves)
            return V(tags=frozenset(tags), t=yes | exists, f=no | exists, of=leaves)
        if "money" in tags or "player" in base.tags:
            return V(tags=frozenset(tags | (base.tags & {"player"})), t=yes, f=no, of=leaves)
        if DOES.match(last):  # `local id = db.add(data)`: that it worked says nothing about the data
            return V(tags=frozenset(tags), of=leaves)
        v = self.unseen(args)
        return v.but(tags=v.tags | tags, t=yes | v.t, f=no | v.f)

    @staticmethod
    def unseen(args: list[V]) -> V:
        """The answer of code out of view: whatever it was given may have been checked there."""
        leaves = frozenset().union(*[x.leaves for x in args])
        checked = frozenset(("fact", x, "checked") for x in leaves) | (passed("check") if args else NONE)
        return V(tags=frozenset({"mine"} if any(map(_mine, args)) else {"other"} if leaves else ()), t=checked, f=checked, of=leaves)

    @staticmethod
    def passed_on(n: lp.Node, name: str, last: str, base: V, args: Args, leaves: frozenset, st: State) -> V:
        """Text functions, vectors, tables taken apart: the client's part stays in the result."""
        a = args[0] if args else UNKNOWN
        src = base.leaves | leaves
        if last in ("vec3", "vector3", "vec2", "vector2", "vec4", "vector4"):
            facts = frozenset.intersection(*[proven(x, st) for x in args if x.leaves]) & {"finite", "number", *SURE} if leaves else NONE
            return V(src, facts, frozenset(["clientcoords" if src else "coords"]))
        if last == "format":
            parts = [base, *args] if n.k == "Method" else [*args]
            specs = re.findall(r"%[-+ #0]*\d*(?:\.\d+)?([a-zA-Z])", known_text(parts[0])) if parts else []
            safe = [proven(x, st) & {"number", "int", "known", "checked", "plain"} or (NUMERIC if 0 < i <= len(specs) and specs[i - 1] in "dixXfgeu" else NONE)
                    for i, x in enumerate(parts) if x.leaves]  # %d raises for anything but a number
            values = iter(parts[1:])
            text = re.sub(r"%[-+ #0]*\d*(?:\.\d+)?[a-zA-Z]", lambda m: known_text(next(values, UNKNOWN)), known_text(parts[0])) if parts else "\0"
            whole = [spec in "di" for spec in specs]
            tags = frozenset().union(*[x.tags for x in parts]) & {"mine", "other", "plate", "bag"} | {"text"} | converted(
                [x for i, x in enumerate(parts[1:]) if not (i < len(whole) and whole[i])])  # %d makes 1 of '01'
            return V(src, frozenset(["number"]) if safe and all(safe) else NONE, tags, const=(text,) if "\0" not in text and not src else None,
                     text=text)
        one = base if base.leaves or base.tags & {"plate", "bag"} else a
        if last == "encode" and a.leaves and a.direct:
            return V(src, tags=a.tags & {"mine", "other"} | {"whole"})
        if name in ("table.unpack", "select"):
            return V(src, tags=one.tags & {"mine", "other"}, direct=one.direct)
        if last == "tostring" and a.const:
            return V(const=(known_text(a),)) if known_text(a) != "\0" else UNKNOWN
        if last in ("clone", "deepclone"):
            return a.but(node=None)
        return V(src, one.facts & {"plain", "flat"}, one.tags & {"mine", "other", "plate", "bag"} | ({"text"} if last == "tostring" else NONE),
                 direct=one.direct and len(src) == 1
                 and last in ("tostring", "lower", "upper", "strtrim", "trim"))

    @staticmethod
    def pattern(last: str, args: list[V]) -> V:
        """match, find, gsub and rep with a fixed pattern prove which characters are left."""
        v = args[0] if args else UNKNOWN
        if last == "rep":  # ('?, '):rep(#list): the client chooses how often, not what
            return V(v.leaves, v.facts, frozenset(["text"]), text="" if v.const or v.text == "" else None)
        pat = args[1].const[0] if len(args) > 1 and args[1].const and isinstance(args[1].const[0], str) else None
        literal = last == "find" and len(args) > 3 and holds(args[3])
        if not v.leaves or pat is None or literal and pat not in ("/", "\\", ".."):
            return V(v.leaves | frozenset().union(*[x.leaves for x in args[1:]]), tags=v.tags & {"mine", "other", "plate", "bag"})
        if last == "gsub":
            to = args[2].const[0] if len(args) > 2 and args[2].const else None
            left = without(pat) if to in ("", "_", "-") else NONE
            return V(v.leaves, left | (v.facts & {"plain", "flat"}))
        whole, inside, absent = shape("%.%." if literal and pat == ".." else pat)
        t = {("fact", x, y) for x in v.leaves for y in (*whole, "string")} if v.direct else set()
        f = {("fact", x, y) for x in v.leaves for y in absent} if v.direct else set()
        if last == "find":
            return V(tags=frozenset(["bool"]), t=frozenset(t), f=frozenset(f))
        return V(v.leaves, frozenset(inside), t=frozenset(t), f=frozenset(f))

    @staticmethod
    def database(args: Args) -> V:
        """The answer of a statement. A row that came back says that it exists; with the sender in the condition, that it is theirs."""
        text = known_text(args[0]).lower() if args else ""
        bound = [x for v in args[1:] for x in (v.fields.values() if v.fields else [v])]
        leaves = frozenset().union(*[x.leaves for x in bound])
        mine = any(_mine(x) for x in bound)
        tags = frozenset({"row"} | ({"mine"} if mine else set()))
        verb = re.match(r"\s*(\w*)", text)[1]
        if verb in ("insert", "replace"):
            return V(tags=tags)
        where = mine and re.search(r"\bwhere\b", text)
        also = any(not x.leaves and not x.const for x in bound)  # another condition of the server's own: `WHERE id = ? AND number = ?`
        told = ("exists", "known", "owner") if where else ("exists", "known", "row", "checked") if also else ("exists", "known", "row")
        t = frozenset(("fact", x, y) for x in leaves for y in told)
        if verb in ("update", "delete"):
            t |= passed("check") if where else NONE
            t |= passed("paid") if re.search(r"`?(\w*(?:money|cash|bank|balance|amount|count)\w*)`?\s*=\s*`?\1`?\s*-", text) else NONE
            tags |= {"affected"}
        elif where and not re.search(r"\bfrom\s+`?(?:users|players|characters|accounts)\b", text):  # what the server wrote down about the sender
            return V(tags=tags, t=t | passed("state") | (passed("owns") if leaves else NONE), f=passed("state"), of=leaves)
        return V(tags=tags, t=t, of=leaves)

    # -- sinks
    def record(self, row: tuple, n: lp.Node, name: str, base: V, args: Args, st: State, used: bool) -> None:
        kind, roles = row
        got = {role: args[i] for role, i in roles.items() if i < len(args)}
        coords = roles.get("coords")
        if coords is not None and coords < len(args):
            for v in args[coords:coords + 3]:
                if v.leaves:
                    got["coords"] = v
            if kind == "place" and n.args[coords].k == "Table":
                fields = args[coords].fields or {}
                got["coords"] = fields.get("coords") or fields.get("locations") or UNKNOWN
        if kind in ("money+", "money-", "item+", "item-", "job", "right") and "target" not in got:
            if base.leaves:
                got["target"] = base
            elif "player" in base.tags and base.of:  # other.Functions.RemoveMoney(...)
                got["target"] = V(base.of, tags=base.tags)
        if kind == "send":
            to = got.get("target")
            if to and to.const and to.const[0] == -1:
                kind = "broadcast"
                got = {"event": got["event"], "payload": V(frozenset().union(*[a.leaves for a in args[2:]]))}
        if kind == "sql":
            self.sql(n, name, args, st, used)
            return
        if kind == "http" and re.match(r"https?://[^/\0]+/", known_text(got.get("url", UNKNOWN))):  # the host is the server's choice
            got = {}
        self.sink(kind, short_call(n, name), n, got, st, used, {r: v.const[0] for r, v in got.items() if v.const})

    def sql(self, n: lp.Node, name: str, args: Args, st: State, used: bool) -> None:
        listed = args[0].fields if len(args) == 1 and args and args[0].fields else None
        if listed and any(x.fields and "query" in x.fields for x in listed.values()):
            for x in listed.values():  # MySQL.transaction.await({ { query = '... ?', values = { ... } }, ... })
                if x.fields and "query" in x.fields:
                    self.sql_statement(x.fields["query"], x.fields.get("values", UNKNOWN), n, name, st, used)
                else:
                    self.sql_statement(x, UNKNOWN, n, name, st, used)
            return
        self.sql_statement(args[0] if args else UNKNOWN, args[1] if len(args) > 1 else UNKNOWN, n, name, st, used)

    def sql_statement(self, query: V, params: V, n: lp.Node, name: str, st: State, used: bool) -> None:
        text = known_text(query)
        fields = params.fields
        if fields and text:
            spots = [(m[1] or "", m[2], m.end()) for m in PARAMETER.finditer(text)]
            where = re.search(r"\bwhere\b", text, re.I)
            theirs = where and any(not x.leaves and not x.const or "owner" in x.facts and "mine" in x.tags for i, x in fields.items()
                                   if not isinstance(i, int) or 0 < i <= len(spots) and spots[i - 1][2] > where.end())
            for i, x in fields.items():
                col, op, end = spots[i - 1] if isinstance(i, int) and 0 < i <= len(spots) else (i.lstrip("@:") if isinstance(i, str) else "", "", 0)
                if not x.leaves:
                    continue
                self.use("param", " ".join(text.split()), n, {col or "value": x.but(facts=x.facts | {"owner"}) if theirs else x}, st)
                if MONEY_COLUMN.match(col) and re.match(r"\s*(update|insert)\b", text, re.I) and not re.search(r"\bwhere\b", text[:end], re.I):
                    self.sink("money-" if op == "-" or "minus" in x.tags else "money+", f"UPDATE {col}", n, {"amount": x}, st, used)
        self.sink("sql", short_call(n, name), n, {"query": query}, st, used)

    def file(self) -> str:
        """The file being read, with its resource in front when that is another one."""
        return self.script.rel if self.script.res is self.home else f"{self.script.res.name}/{self.script.rel}"

    def where(self, line: int) -> tuple[str, int]:
        """The place in the resource of the entry: for code of another resource, the line that calls into it."""
        if self.script.res is self.home:
            return self.script.rel, line
        return next(((rel, at) for res, rel, at, _ in reversed(self.path) if res == self.home.name), (self.entry.rel, self.entry.line))

    def use(self, kind: str, what: str, n: lp.Node, roles: dict[str, V], st: State) -> None:
        if self.inside:
            self.uses.append(self.spot(kind, what, n, {r: v for r, v in roles.items() if v.leaves}, st))

    def spot(self, kind: str, what: str, n: lp.Node, roles: dict[str, V], st: State) -> Sink:
        return Sink(kind, what, *self.where(n.line), {r: (v.leaves, proven(v, st), v.tags) for r, v in roles.items()}, dict(st.flags),
                    raw=frozenset(r for r, v in roles.items() if v.direct), picked={r: v.of for r, v in roles.items() if v.of},
                    path=(*self.path, (self.side.res.name, self.script.rel, n.line, what)), node=n, script=self.script)

    def sink(self, kind: str, what: str, n: lp.Node, roles: dict[str, V], st: State, used: bool = False, consts: dict | None = None) -> None:
        if not self.inside:
            return
        amount = roles.get("amount")
        if amount and kind[-1] in "+-" and amount.leaves:  # taking -5 is giving 5
            if "below" in proven(amount, st):  # `take(-n)` stands where n is below zero
                kind = kind[:-1] + "-"
                roles = {**roles, "amount": V(amount.leaves, amount.facts - {"below"} | {"min"}, amount.tags)}
            elif "less" in amount.tags and kind[-1] == "-":
                roles = {**roles, "amount": amount.but(facts=amount.facts | {"min"})}
        s = self.spot(kind, what, n, roles, st)
        s.used, s.constant, s.weighed = used, consts or {}, self.weighed
        if kind in ("money-", "item-") and st.funds and st.yields > st.funds[1] and not used and "lock" not in st.flags:
            s.race = (st.funds[0], st.yielded)
        if st.failed and not st.flags.keys() - st.failed[3]:
            s.failed = st.failed[:3]
        s.done = st.done
        st.done |= {len(self.sinks)}
        self.sinks.append(s)
        if kind not in ("send", "server"):
            self.note(st)


# ---- patterns ---------------------------------------------------------------------------------------------------------------------------------

PARAMETER = re.compile(r"(\w+)`?\s*=\s*(?:`?\w+`?\s*([+-])\s*)?(?:\?|[@:]\w+)|\?()")
BAD = frozenset("/\\.;\"' \t\n")
_ASCII = frozenset(map(chr, range(128)))
_CLASSES = {"a": str.isalpha, "d": str.isdigit, "l": str.islower, "u": str.isupper, "w": str.isalnum, "s": str.isspace,
            "x": lambda c: c in "0123456789abcdefABCDEF",
            "p": lambda c: c.isprintable() and not c.isalnum() and c != " ", "c": lambda c: not c.isprintable(),
            "g": lambda c: c.isprintable() and c != " "}


def _class(c: str) -> frozenset:
    test = _CLASSES.get(c.lower())
    if not test:
        return frozenset(c)
    hits = frozenset(x for x in _ASCII if test(x))
    return _ASCII - hits if c.isupper() else hits


@cache
def _items(pat: str) -> tuple[bool, bool, tuple]:
    """(anchored at the start, at the end, ((characters, may repeat), ...)) of a Lua pattern."""
    start = pat.startswith("^")
    i, out, end = int(start), [], False
    while i < len(pat):
        c = pat[i]
        i += 1
        if c in "()":
            continue
        if c == "$" and i == len(pat):
            end = True
            break
        if c == "%" and i < len(pat):
            if pat[i] in "bf123456789":
                return False, False, ((_ASCII, True),)
            chars = _class(pat[i])
            i += 1
        elif c == "[":
            no = pat[i:i + 1] == "^"
            i += no
            got: set = set()
            first = True
            while i < len(pat) and (pat[i] != "]" or first):
                first = False
                if pat[i] == "%" and i + 1 < len(pat):
                    got |= _class(pat[i + 1])
                    i += 2
                elif pat[i + 1:i + 2] == "-" and pat[i + 2:i + 3] not in ("", "]"):
                    got |= {x for x in _ASCII if pat[i] <= x <= pat[i + 2]}
                    i += 3
                else:
                    got.add(pat[i])
                    i += 1
            i += 1
            chars = _ASCII - got if no else frozenset(got)
        else:
            chars = _ASCII if c == "." else frozenset(c)
        repeat = pat[i:i + 1] in ("*", "+", "-") and i < len(pat)
        i += pat[i:i + 1] in ("*", "+", "-", "?") and i < len(pat)
        out.append((chars, repeat))
    return start, end, tuple(out)


def _clean(items: tuple) -> frozenset:
    """plain and flat for text made of these parts only. A single fixed dot, as in `%.png`, does no harm."""
    free = [chars for chars, repeat in items if repeat or len(chars) > 1]
    fixed = [chars if not repeat and len(chars) == 1 else None for chars, repeat in items]
    if any(chars & {"/", "\\", "."} for chars in free) or any(a and a == b == {"."} for a, b in zip(fixed, fixed[1:])):
        return NONE
    loose = any(chars & BAD for chars in free) or any(c and c & (BAD - {".", "/"}) for c in fixed)
    return frozenset(["flat"] if loose else ["plain", "flat"])


def _refused(chars: frozenset) -> frozenset:
    """What holds for text without any of these characters."""
    return frozenset(["plain", "flat"]) if BAD <= chars else frozenset(["flat"]) if {"/", "\\"} <= chars else NONE


@cache
def shape(pat: str) -> tuple[frozenset, frozenset, frozenset]:
    """(facts when the whole text matches, facts of the part that matched, facts when nothing matches)"""
    start, end, items = _items(pat)
    clean = _clean(items)
    absent = NONE
    if not start and not end:
        absent = _refused(items[0][0]) if len(items) == 1 else frozenset(["flat"]) if [c for c, _ in items] == [{"."}, {"."}] else NONE
    return clean if start and end else NONE, clean, absent


def without(pat: str) -> frozenset:
    """Facts of a text after gsub(pat, '')."""
    start, end, items = _items(pat)
    return _refused(items[0][0]) if len(items) == 1 and not start and not end else NONE


# ---- small questions ------------------------------------------------------------------------------------------------------------------------------

def sender(v: V) -> bool:
    """Whether a value can tell something about who sent the request. Settings of the server and other players cannot."""
    return "mine" in v.tags or not v.tags & {"other", "server"}


def _mine(v: V) -> bool:
    return "mine" in v.tags or bool(v.fields) and any("mine" in x.tags for x in v.fields.values())


def _about_sender(base: V, args: list[V]) -> bool:
    if _mine(base) or any(_mine(v) for v in args):
        return True
    return "other" not in base.tags and not any("other" in v.tags or v.leaves for v in args)


def _key(n: lp.Node) -> str:
    """`leader` of gangs[id].leader"""
    return n.key.value if n.k == "Index" and n.key.k == "Str" else ""


def _difference(n: lp.Node) -> bool:
    """`#(a - b)` is a distance, whatever a and b came from."""
    while n.k == "Paren":
        n = n.e
    return n.k == "Bin" and n.op == "-"


def converted(parts: list[V]) -> set:
    """Whether every client value in a text went through tonumber: '1' and '01' then give the same text."""
    return {"cast"} if all(x.tags & {"cast", "floored"} for x in parts if x.leaves) else set()


def last_as_fallback(n: lp.Node) -> bool:
    """`ranks[level] or ranks[#ranks]`"""
    known = n.__dict__.get("fallback")
    if known is None:
        a, b = n.l, n.r
        known = n.fallback = a.k == b.k == "Index" and a.key.k not in ("Str", "Num") and b.key.k == "Un" and b.key.op == "#" and bool(
            name := lp.dotted(a.obj)) and name == lp.dotted(b.obj) == lp.dotted(b.key.e)
    return known


def given_away(cond: lp.Node, body: list) -> list[lp.Node]:
    """[price] for `if price <= 0 then return true end`, also behind `or`."""
    known = cond.__dict__.get("free")
    if known is None:
        known, todo = [], [cond] if len(body) == 1 and body[0].k == "Return" and body[0].values and body[0].values[0].k == "True" else []
        while todo:
            n = todo.pop()
            while n.k == "Paren":
                n = n.e
            if n.k == "Bin" and n.op == "or":
                todo += [n.l, n.r]
            elif n.k == "Bin" and n.r.k == "Num" and (n.op in ("<=", "==") and n.r.value == 0 or n.op == "<" and n.r.value in (0, 1)):
                known.append(n.l)
        cond.free = known
    return known


def _either(a: frozenset, b: frozenset) -> frozenset:
    """`if target ~= src and not IsAdmin(src) then return end`: past it, the value is the sender's own or the sender has the right to it."""
    out = set()
    for x, y in ((a, b), (b, a)):
        if any(m[0] == "flag" and m[1] in ("perm", "job") for m in y):
            out |= {("fact", m[1], "checked") for m in x if m[0] == "fact" and m[2] in ("owner", "known", "checked")}
        if ("flag", "lock") in x:  # `if last[src] and now - last[src] < 10 then return end`: never yet, or long ago
            out |= {m for m in y if m == ("flag", "cooldown")}
    return frozenset(out)


def _number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _negative(v: V) -> bool:
    return bool(v.const) and _number(v.const[0]) and v.const[0] < 0


def _above(v: V, strict: bool) -> bool:
    """n >= v (strict: n > v is not needed, `n < v` was refused) means n > 0."""
    return bool(v.const) and _number(v.const[0]) and (v.const[0] > 0 if strict else v.const[0] >= 0)


def _type(x) -> str:
    return "nil" if x is None else "boolean" if isinstance(x, bool) else "string" if isinstance(x, str) else "number"


def _same(a: V, b: V) -> bool | None:
    if a.const and b.const:
        return _type(a.const[0]) == _type(b.const[0]) and a.const[0] == b.const[0]
    for x, y in ((a, b), (b, a)):
        if x.const and x.const[0] is None and holds(y):
            return False
    return None


def known_text(v: V) -> str:
    """The text of a value, \\0 for what is not known."""
    if v.const:
        return str(v.const[0]) if isinstance(v.const[0], str) or _number(v.const[0]) else "\0"
    return v.text if v.text is not None else "\0"


def written(n: lp.Node) -> set:
    """Names that something below a node assigns to."""
    known = n.__dict__.get("written")
    if known is None:
        known = n.written = {key_of(t) for x in lp.walk(n) if x.k in ("Assign", "Compound") for t in (x.targets if x.k == "Assign"
                else [x.target])} - {None}
    return known


def _alone(e: Entry) -> Entry:
    """The entry without the project's own code before it."""
    asks = bool(e.fn.params) and re.match(r"(?:_?src|_?source|player\w*|xplayer|ply|sender)$", e.fn.params[0].name, re.I)
    return replace(e, start=None, bound={}, first=1 if asks else 0, params=params_of(e.fn))


def short_call(n: lp.Node, name: str) -> str:
    return name.replace("?.", "").replace("?:", "")


def trace(side: Side, entry: Entry) -> Trace:
    return side.code.trace(entry)


def leaf_name(leaf: tuple) -> str:
    return re.sub(r"\.(\d+)(?![\w])", r"[\1]", ".".join(leaf).replace(".#", "[]").replace(".*", "[]"))
