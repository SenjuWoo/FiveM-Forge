"""The map of a server in one Markdown file, so that the next person or agent does not start again: `fivemforge survey <path> --map FILE`.

The command writes everything above the notes, again and again. The notes belong to whoever read the code, and stay.
"""
from __future__ import annotations

import re
from pathlib import Path

from .util import ForgeError, read_text

MARK = "<!-- written by `fivemforge survey --map`; a new run replaces everything above the notes and keeps the notes -->"
NOTES = "## Notes"
QUESTIONS = """
What no reader of files can tell. Answer from the code, each with file and line, and delete the question.

- How does a player get a character: which event or callback creates it, which one loads it, which event says it is loaded?
- What does a player object hold, and which of its methods change money, items and jobs? Do they save at once or later?
- Which function takes money, and what does it answer when there is not enough?
- Where are items and jobs defined, and who may change them while the server runs?
- Which rules has the owner given: names, languages, folders nobody touches?
- What was tried here and did not work?
"""


def _cell(x) -> str:
    return re.sub(r"\s+", " ", str(x)).replace("|", "\\|") or " "


def _table(head: list[str], rows: list[list]) -> list[str]:
    lines = ["| " + " | ".join(map(_cell, r)) + " |" for r in rows]
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *lines, ""] if rows else []


def _names(rows, most: int = 12) -> str:
    rows = sorted(rows)
    return ", ".join(rows[:most]) + (f" and {len(rows) - most} more" if len(rows) > most else "")


def text(title: str, d: dict) -> str:
    """d: {roles, order, core, settings, tables, notes, buckets, resources, clashes}, as the survey has them."""
    roles = "; ".join(f"{role}: {v if isinstance(v, str) else ', '.join(v)}" for role, v in d["roles"].items())
    out = [f"# Map of {title}", "", MARK, "", f"{len(d['resources'])} resources." + (f" {roles}." if roles else ""), ""]
    core = d.get("core")
    if core:
        ways = core["ways_in"]
        out += ["## The core", "", f"`{core['resource']}`, used by {core['used_by']} of the other resources. Ways in:", ""]
        for x in ways.get("import_file", []):
            gives = f"; it defines {x['gives_the_global']}" if x.get("gives_the_global") else ""
            out.append(f"- `{x['line']}` in the manifest, {x['used_by']} resources{gives}")
        for x in ways.get("core_object", []):
            call, _, users = x.partition(", ")
            out.append(f"- `{call}`" + (f", {users}" if users else ""))
        out += [f"- it also answers as `{n}`: {k} resources call it by that name" for n, k in ways.get("answers_as", {}).items()]
        out += [f"- by the event `{e}`" for e in ways.get("by_event", [])]
        out += ["", "Used by: " + ", ".join(core["users"]) + "."] if core["users"] else []
        player = core["player_object"]
        read = f" Read {', '.join(player['read'])}." if player.get("read") else ""
        out += ["", f"A player object outside of the core is {player['outside_the_core']}.{read}", ""]
        out += _table(["Export of the core", "Resources that call it"], [[f"`{k}`", v] for k, v in ways.get("exports", {}).items()])
    s = d["settings"]
    out += ["## Settings", "", f"Config files in {s['config_files_in']} resources.", ""]
    rows = [[f"`{x['table']}`", x["resource"], x["read_at"], x["wins"]] for x in s.get("database", [])]
    out += _table(["Table", "Resource", "Read at", "Who wins"], rows)
    if s.get("database"):
        out += ["\"database, as it looks\": the same file reads the table and writes it, so a config file only gives the first values. "
                "Read the line first.", ""]
    if s.get("files_the_server_writes"):
        out += ["The server writes into its own folders. Copy these files back when a folder is replaced:", ""]
        out += [f"- {name}: {', '.join(f'`{x}`' for x in files)}" for name, files in s["files_the_server_writes"].items()] + [""]
    if s.get("key_value_store"):
        out += ["Values kept with SetResourceKvp: " + ", ".join(s["key_value_store"]) + ".", ""]
    out += ["## Database", ""]
    rows = [[f"`{n}`", _names({x.rpartition(":")[0] for v in t.created.values() for x in v}, 3), _names(t.written, 6), _names(t.read, 6)]
            for n, t in sorted(d["tables"].items())]
    out += _table(["Table", "Created in", "Written by", "Read by"], rows) or ["No SQL in readable code.", ""]
    notes = d["notes"]
    if notes.get("defined_differently"):
        out += ["Created with different columns; the resource that starts first decides:", ""]
        out += [f"- `{t}`: " + "; ".join(f"{o} has {', '.join(c) or 'nothing of its own'}" for o, c in v.items())
                for t, v in notes["defined_differently"].items() if t != "note"] + [""]
    if notes.get("used_but_created_nowhere_here"):
        lost = ", ".join(f"`{t}` ({at})" for t, at in notes["used_but_created_nowhere_here"].items())
        out += [f"Used, but created nowhere in these files: {lost}.", ""]
    if d["buckets"].get("ranges"):
        out += ["## Routing buckets", "", "0 is the world everybody shares.", ""]
        out += _table(["Buckets", "Resource", "Set at"], [[x["buckets"], x["resource"], x["at"]] for x in d["buckets"]["ranges"]])
        out += [f"- {x}" for x in d["buckets"].get("overlaps", [])] + ([""] if d["buckets"].get("overlaps") else [])
    out += ["## Resources", ""]
    rows = [[f"`{x['name']}`", _names(x["adds"]), *(_names(x[k], 6) for k in ("exports", "commands", "tables", "users"))] for x in d["resources"]]
    out += _table(["Resource", "Adds", "Exports", "Commands", "Tables", "Used by"], rows)
    if d["order"]:
        out += ["Start order: " + ", ".join(d["order"]) + ".", ""]
    if d["clashes"]:
        out += ["## Clashes", ""]
        for x in d["clashes"]:
            more = f" and {len(x['also'])} more" if x.get("also") else ""
            out.append(f"- {x['kind']} {x['name']}{more} in {', '.join(x['in'])}: {x['effect']}")
        out.append("")
    return "\n".join(out)


def write(path: Path, title: str, d: dict, force: bool) -> dict:
    """Writes the file, keeps the notes of one it wrote before, and refuses to touch any other file."""
    if path.suffix.lower() != ".md":
        raise ForgeError(f"{path.name} is no Markdown file", "give a name that ends in .md")
    if not path.parent.is_dir():
        raise ForgeError(f"no such folder: {path.parent}", "make it first, or write the map somewhere else")
    old = read_text(path) if path.is_file() else ""
    if old and MARK not in old and not force:
        raise ForgeError(f"{path.name} exists and was not written by this command", "give another name; --force overwrites it")
    at = old.find("\n" + NOTES) if MARK in old else -1
    notes = old[at + 1 :] if at >= 0 else NOTES + "\n" + QUESTIONS
    path.write_text(text(title, d) + "\n" + notes, encoding="utf-8", newline="\n")
    return {"map": str(path), "notes": "kept" if at >= 0 else "open questions at the end of the file"}
