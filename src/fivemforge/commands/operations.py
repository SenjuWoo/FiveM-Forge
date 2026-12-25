"""migrate, txrecipe: what a script and a server need to reach other machines: numbered .sql files and recipes of txAdmin."""

from __future__ import annotations

from pathlib import Path

from ..registry import arg, command
from ..server import locate_server, quote
from ..server import migrate as migrations
from ..util import ForgeError, clip


@command(
    "migrate",
    "The numbered .sql files of a script: check them on a database, add the next one, see what a server ran",
    "server",
    args=[
        arg("action", choices=["check", "new", "status"]),
        arg("resource", nargs="?", default=".", help="folder of the resource (default: this one)"),
        arg("words", nargs="*", metavar="what it does", help="new: a few words, they become the name of the file"),
        arg("--sql", metavar="TEXT", help="new: the statements"),
        arg("--schema", action="append", default=[], metavar="FILE", help="check: tables of a framework that must be there first; repeat it"),
        arg("--server", metavar="DIR", help="status: the server folder"),
        arg("--full", action="store_true", help="check: every finding"),
    ],
    examples=[
        "fivemforge migrate check resources/[local]/shop",
        'fivemforge migrate new resources/[local]/shop add fuel --sql "ALTER TABLE shop_cars ADD COLUMN fuel INT NOT NULL DEFAULT 100"',
        "fivemforge migrate status resources/[local]/shop --server myserver",
    ],
    notes="The runner itself comes from: fivemforge recipe migrations --into <resource>",
)
def migrate(a) -> dict:
    if a.words and a.action != "new":
        raise ForgeError(f"what does `{' '.join(a.words)}` mean here?", f"migrate {a.action} takes one folder; quote a path with spaces")
    if a.action == "new":
        return migrations.new(Path(a.resource), a.words, a.sql)
    if a.action == "status":
        return migrations.status(Path(a.resource), locate_server(a.server))
    gone = [f for f in a.schema if not Path(f).is_file()]
    if gone:
        raise ForgeError(f"no such file: {gone[0]}", "--schema <file.sql>")
    return migrations.check(Path(a.resource), [Path(f) for f in a.schema], 10**6 if a.full else 30)


@command(
    "txrecipe",
    "Recipes of the txAdmin deployer: make one from a server or a framework, check it, run it without the network",
    "server",
    args=[
        arg("action", choices=["make", "check", "run"]),
        arg(
            "source",
            metavar="recipe.yaml | server folder | framework",
            help="make: a server folder, or none, ox, esx, qbcore, qbox; otherwise the recipe",
        ),
        arg("--out", metavar="PATH", help="make: the .yaml to write; run: a new folder that keeps the server"),
        arg("--repo", metavar="OWNER/NAME@COMMIT", help="make: public repository that holds this server folder, for its own resources"),
        arg("--use", action="append", default=[], metavar="OWNER/NAME=DIR", help="run: take this folder for that repository; repeat it"),
        arg("--name", metavar="TEXT", help="make: the name of the recipe"),
        arg("--edition", choices=["legacy", "enhanced"], default="legacy", help="make from a framework (default legacy)"),
        arg("--full", action="store_true", help="check: every finding"),
        arg("--force", action="store_true", help="make: overwrite the file"),
    ],
    examples=[
        "fivemforge txrecipe make qbox --out recipe.yaml",
        "fivemforge txrecipe check recipe.yaml",
        "fivemforge txrecipe run recipe.yaml --out trial",
    ],
    notes="For small tested parts of a script see: fivemforge recipe",
)
def txrecipe(a) -> dict:
    from ..server import txmake, txrun
    from ..server import txrecipe as recipes

    if a.action == "make":
        if not a.out:
            raise ForgeError("no file to write to", "--out <name>.yaml", next=f"fivemforge txrecipe make {quote(a.source)} --out recipe.yaml")
        return txmake.make(a.source, Path(a.out), a.repo, a.name, a.edition, a.force)
    path = Path(a.source)
    if a.action == "check":
        r = recipes.read(path)
        found = recipes.check(r)
        good = not any(f["level"] == "error" for f in found)
        return {
            "ok": good,
            "recipe": str(path),
            "steps": len(r.tasks),
            "findings": clip(found, 10**6 if a.full else 25, "--full"),
            "next": f"fivemforge txrecipe {'run' if good else 'check'} {quote(path)}",
        }
    own = {}
    for x in a.use:
        repo, _, folder = x.partition("=")
        if repo.count("/") != 1 or not Path(folder or "?").is_dir():
            raise ForgeError(f"--use {x} does not name a repository and a folder", "--use owner/name=<folder>")
        own[repo.lower()] = Path(folder).resolve()
    return txrun.run(path, Path(a.out).resolve() if a.out else None, own)
