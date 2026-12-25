"""Numbered .sql files that a runner of the forge applies on servers with data: what can be said without a database."""

from __future__ import annotations

from ..server import migrate
from ..util import ForgeError
from . import checker, rule

for _id, _level, _, _message, _fix in migrate.RULES:
    rule(_id, _level, f"a statement in migrations/ {_message}", _fix)
rule(
    "MIGRATION-LIST",
    "error",
    "the list of the migrations and the files in migrations/ do not match",
    "Only what is in the list runs, and in its order.",
)
rule("MIGRATION-NAME", "warning", "the name of a migration has no number", "0002_add_fuel.sql")
rule("MIGRATION-FILE", "error", "a migration cannot be read", "The runner stops there, and the scripts that wait for it never start.")
rule("MIGRATION-QUESTION", "error", "a migration holds a question mark", "oxmysql takes it for a parameter, in quotes too, and puts NULL there.")


@checker
def migrations(ctx):
    if not any(f.startswith("migrations/") and f.endswith(".sql") for f in ctx.res.files):
        return
    try:
        found, _ = migrate.static(migrate.Plan(ctx.res.path))
    except ForgeError:  # another runner, with rules of its own
        return
    for f in found:
        if f["level"] != "info":  # what a released file dropped stays dropped; `migrate check` says it before the release
            ctx.report(f["rule"], f["file"], f["line"], f["message"], f["fix"], f["level"])
