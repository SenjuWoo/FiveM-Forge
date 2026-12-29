"""What a call does with a value: money, items, SQL, events, files."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache

from . import luaparse as lp
from .flow_scripts import Script
from .taint_values import NONE, _key, last_of, leaf_name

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
