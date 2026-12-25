"""editor: settings that make a code editor understand FiveM."""
from .. import editor as ed
from ..registry import arg, command, component

component("editor", "editor support: FiveM's Lua syntax, natives and JS typings", ed.probe, size="6 MB")(ed.install)


@command("editor", "Write .luarc.json, stylua.toml, VS Code settings and JS/TS typings for a resource or server", "code",
         args=[arg("path", nargs="?", default=".", help="resource or server folder"),
               arg("--edition", choices=["legacy", "enhanced"], default="legacy", help="Lua 5.4 or 5.5"),
               arg("--force", action="store_true", help="replace files that exist")],
         examples=["fivemforge editor resources/[local]/shop"],
         notes="The Lua language server then knows ?. += backticks and every native, and stops calling FiveM globals undefined.")
def editor(a) -> dict:
    return ed.write(a.path, a.edition, a.force)
