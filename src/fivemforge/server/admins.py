"""Who is an admin of a server: the lines `add_principal identifier.<id> <group>` in its settings, and at once in the running server.

What each framework asks for, read in the pinned sources of `fivemforge setup`:
  ESX       IsPlayerAceAllowed(player, "command") makes a new character an admin (es_extended, server/modules/player); characters that exist
            keep the group in their row until `setgroup`
  QBCore    IsPlayerAceAllowed(player, "god" | "admin" | "mod"), and those rights belong to qbcore.<name> (qb-core, server/commands.lua)
  Qbox, ox  group.admin
"""
from __future__ import annotations

import re
from pathlib import Path

from ..util import ForgeError
from . import cfg, live, process, quote, settings

IDS = {"fivem": r"\d{1,12}", "discord": r"\d{15,21}", "steam": r"[0-9a-f]{15}", "license": r"[0-9a-f]{40}", "license2": r"[0-9a-f]{40}"}
GROUPS = {"qbcore": {"admin": "qbcore.god", "god": "qbcore.god", "mod": "qbcore.mod"}}
WHO = "# admin: "     # the note `--name` leaves above the line; it goes with the line
SEPARATE = "rights in txAdmin are separate: they are given there, under Settings, Admins"


def identifier(text: str, server: Path) -> str:
    """fivem:1234567; the number of a player who is on the server now works, too."""
    text = text.strip().removeprefix("identifier.").lower()
    if text.isdigit():
        return _of_player(int(text), server)
    kind, _, value = text.partition(":")
    if kind == "ip":
        raise ForgeError("an address is no person: it changes, and everybody in that house has it", "use fivem:<number>", next=f"fivemforge live players {quote(server)}")
    if kind not in IDS or not re.fullmatch(IDS[kind], value):
        raise ForgeError(f"{text!r} is no identifier of a player", "fivem:1234567 or discord:123456789012345678. Whoever has joined once stands with them in "
                         "`fivemforge live players`; or give the number the player has on the server now", next=f"fivemforge live players {quote(server)}")
    return f"{kind}:{value}"


def _of_player(number: int, server: Path) -> str:
    try:
        rows = live.call(server, "players", timeout=10)["players"]
    except ForgeError as e:
        first = "server start" if live.installed(server) else "live install"
        raise ForgeError(f"player {number} can only be looked up while the server runs with forge-live", "give the identifier instead, for example fivem:1234567",
                         next=f"fivemforge {first} {quote(server)}") from e
    row = next((r for r in rows if r.get("id") == number), None)
    if not row:
        raise ForgeError(f"nobody with the number {number} is on the server", "there are: " + (", ".join(f"{r.get('id')} {r.get('name')}" for r in rows[:10]) or "no players"))
    if not row.get("fivem"):
        raise ForgeError(f"{row.get('name')} has no fivem identifier", "he has to sign in to FiveM with his Cfx.re account and join again")
    return str(row["fivem"])


def _file(server: Path) -> Path:
    """Where such lines belong: permissions.cfg when the server reads one, else server.cfg."""
    parsed = cfg.parse(server)
    return server / next((f for f in parsed.files if f.replace("\\", "/").rsplit("/", 1)[-1] == "permissions.cfg"), "server.cfg")


def _members(server: Path) -> list[dict]:
    rows = []
    for x in cfg.parse(server).lines:
        if x.name.lower() == "add_principal" and len(x.args) >= 2 and x.args[0].lower().startswith("identifier."):
            rows.append({"id": x.args[0][len("identifier."):], "group": x.args[1], "at": f"{x.file}:{x.line}"})
    return rows


def _group(server: Path, wanted: str) -> str:
    if not re.fullmatch(r"[A-Za-z][\w.-]{0,40}", wanted):
        raise ForgeError(f"{wanted!r} is no name of a group", "admin, mod or a group of your own: letters, digits, _ and -")
    named = GROUPS.get(settings(server).get("framework") or "", {})
    return named.get(wanted, wanted if "." in wanted else f"group.{wanted}")


def listed(server: Path) -> dict:
    rows = _members(server)
    out: dict = {"server": str(server), "admins": rows, "file": str(_file(server))}
    if again := _seen_twice(rows):
        out["twice"] = again
    return {**out, "note": SEPARATE, **({} if rows else {"next": f"fivemforge server admin add fivem:<number> --server {quote(server)}"})}


def _seen_twice(rows: list[dict]) -> list[str]:
    seen, out = set(), []
    for r in rows:
        key = (r["id"].lower(), r["group"].lower())
        if key in seen:
            out.append(f"{r['id']} in {r['group']} at {r['at']}")
        seen.add(key)
    return out


def add(server: Path, who: str, group: str = "admin", name: str = "") -> dict:
    who, target = identifier(who, server), _group(server, group)
    out: dict = {"id": who, "group": target}
    if any(r["id"].lower() == who and r["group"].lower() == target.lower() for r in _members(server)):
        out["note"] = "was there already"
    else:
        path, comment = _file(server), re.sub(r"[^\w .-]", "", name).strip()
        # a comment on a line of its own: one behind the command is read as an argument by old servers
        _insert(path, [*([f"{WHO}{comment}"] if comment else []), f"add_principal identifier.{who} {target}"])
        out["file"] = str(path)
    out |= _at_once(server, f"add_principal identifier.{who} {target}")
    allowed = [x for x in cfg.parse(server).lines if x.name.lower() == "add_ace" and x.args and x.args[0].lower() == target.lower()]
    if not allowed and not target.startswith("qbcore."):
        out["still_missing"] = f"nothing is allowed to {target} yet, for example: add_ace {target} command.kick allow"
    if settings(server).get("framework") == "esx":
        out["esx"] = "a new character becomes an admin by itself; one that exists already needs `setgroup <number> admin` in the server console once"
    return {**out, "note": f"{out['note']}; {SEPARATE}" if "note" in out else SEPARATE, "next": f"fivemforge server admin list {quote(server)}"}


def remove(server: Path, who: str, group: str = "") -> dict:
    who = identifier(who, server)
    target = _group(server, group) if group else ""
    rows = [r for r in _members(server) if r["id"].lower() == who and (not target or r["group"].lower() == target.lower())]
    if not rows:
        raise ForgeError(f"{who} stands in no group" if not target else f"{who} is not in {target}", "who does: `fivemforge server admin list`",
                         next=f"fivemforge server admin list {quote(server)}")
    for file in {r["at"].rpartition(":")[0] for r in rows}:
        _delete(server / file, [int(r["at"].rpartition(":")[2]) for r in rows if r["at"].rpartition(":")[0] == file], who)
    out: dict = {"id": who, "removed_from": sorted({r["group"] for r in rows})}
    for g in out["removed_from"]:
        out |= _at_once(server, f"remove_principal identifier.{who} {g}")
    if settings(server).get("framework") == "esx":
        out["esx"] = "the group stands in the row of the character, too: `setgroup <number> user` in the server console"
    return {**out, "note": SEPARATE}


def _insert(path: Path, new: list[str]) -> None:
    """Below the last line of its kind, else at the end; the file keeps its line ends."""
    raw = path.read_bytes().decode("utf-8", "surrogateescape")
    end = "\r\n" if raw.count("\r\n") * 2 > raw.count("\n") else "\n"
    lines = raw.split(end)
    at = max((i for i, x in enumerate(lines) if re.match(r"\s*#?\s*add_principal\s+identifier\.", x)), default=None)
    if at is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += [*new, ""]
    else:
        lines[at + 1:at + 1] = new
    path.write_bytes(end.join(lines).encode("utf-8", "surrogateescape"))


def _delete(path: Path, numbers: list[int], who: str) -> None:
    raw = path.read_bytes().decode("utf-8", "surrogateescape")
    lines = raw.splitlines(keepends=True)
    for n in sorted(set(numbers), reverse=True):
        words = lines[n - 1].split("#")[0].split()
        if len(words) != 3 or ";" in lines[n - 1] or who not in lines[n - 1].lower():
            raise ForgeError(f"line {n} of {path.name} holds more than this one command", f"take the part with {who} out by hand")
        del lines[n - 1]
        if n > 1 and lines[n - 2].startswith(WHO):
            del lines[n - 2]
    path.write_bytes("".join(lines).encode("utf-8", "surrogateescape"))


def _at_once(server: Path, line: str) -> dict:
    """The same in the running server, so that nobody has to restart it."""
    if process.state(server).get("phase") != "ready":
        return {"counts": "from the next start of the server"}
    try:
        process.run(server, line, 1)
    except ForgeError as e:
        return {"counts": f"from the next start of the server; the running one did not take it: {e}"}
    return {"counts": "at once, and after every start. Who is in the game may have to join again"}
