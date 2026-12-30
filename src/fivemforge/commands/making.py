"""new: start something from a tested template."""
from __future__ import annotations

from pathlib import Path

from .. import merge, modules, scaffold
from ..server import libraries
from ..registry import arg, command
from ..util import ForgeError, shell_word
from . import recipes


@command("new", "Create a resource, framework, map, vehicle, weapon, interface or server from a tested template", "code",
         args=[arg("kind", nargs="?", help="template; without a name it shows that template's options"),
               arg("name", nargs="?", help="folder and resource name, lower case"),
               arg("--in", dest="parent", default=".", metavar="DIR", help="where to create the folder (default: here)"),
               arg("--with", dest="modules", action="append", default=[], metavar="A,B,C",
                   help="script: make it of these modules, which fit together: fishing,skills,daily (`fivemforge recipe` lists them)"),
               arg("--look", help="pages: what it looks like: signs, glass, noir, terminal, paper, street, arcade"),
               arg("--kind", dest="kind_of", help="page: what kind: panel, shop, inventory, records, wheel, lock, ... (`fivemforge new page` lists them)"),
               arg("--game", help="phone-game, arcade-game: which game"),
               arg("--content", help="phone-app: chat, shop or dating"),
               arg("--set", action="append", default=[], metavar="K=V", help="a template option; repeat it"),
               arg("--force", action="store_true", help="write into an existing folder"),
               arg("--list", action="store_true", help="show the templates, as without arguments")],
         examples=["fivemforge new", "fivemforge new script", "fivemforge new script garage --set framework=qbox --in resources/[local]",
                   "fivemforge new script town --with fishing,skills,daily --in resources/[local]",
                   "fivemforge new page pawnshop --kind shop --look paper"])
def new(a) -> dict:
    known = scaffold.kinds()
    if not a.kind or a.list:
        groups = {g: {k: t["summary"] for k, t in known.items() if t["group"] == g} for g in scaffold.GROUPS}
        return {"templates": {g: v for g, v in groups.items() if v}, "next": "fivemforge new <template>"}
    a.kind = scaffold.real(a.kind)
    if a.kind not in known:
        raise ForgeError(f"no template {a.kind!r}", f"kinds: {', '.join(known)}; `plan` also knows what is made out of parts",
                         next=f"fivemforge plan {shell_word(f'make {a.kind} script')}")
    t = known[a.kind]
    options = t.get("vars") or {}
    if a.modules or "modules" in t and a.name:
        return _of_modules(a, t)
    if "modules" in t:
        return {"template": a.kind, "title": t["title"], "summary": t["summary"], "modules": t["modules"], "options": {"framework": modules.ADAPTER_HELP},
                "next": f"fivemforge new {a.kind} <name> --set framework=<{'|'.join(modules.ADAPTERS)}>"}
    if not a.name:
        return {"template": a.kind, "title": t["title"], "summary": t["summary"], "options": options,
                "next": f"fivemforge new {a.kind} <name>" + "".join(f" --set {k}={v.get('default', '')}" for k, v in options.items())}
    given = {}
    for k, v in (("look", a.look), ("kind", a.kind_of), ("game", a.game), ("content", a.content)):
        if v and k not in options:
            raise ForgeError(f"{a.kind} has no option {k!r}", f"options: {', '.join(options) or 'none'}", next=f"fivemforge new {a.kind}")
        if v:
            given[k] = v
    for pair in a.set:
        k, sep, v = pair.partition("=")
        if not sep:
            raise ForgeError(f"expected key=value, got {pair!r}", f"fivemforge new {a.kind} {a.name} --set key=value")
        given[k] = v
    given, note = for_server(options, given, Path(a.parent))
    out = scaffold.create(a.kind, a.name, Path(a.parent), given, a.force)
    return {**out, "note": note} if note else out


def _of_modules(a, t: dict) -> dict:
    """A resource made of modules: `new script <name> --with ...`, and templates that are a choice of modules."""
    asked = [n for x in a.modules for n in modules.split_names(x)]
    if a.kind != "script" and "modules" not in t:
        raise ForgeError(f"the template {a.kind} is not made of modules", "make a script of them, or put them into it afterwards",
                         next=f"fivemforge new script {a.name or '<name>'} --with {','.join(asked)}")
    names = list(dict.fromkeys([*t.get("modules", []), *asked]))
    if not a.name:
        raise ForgeError("the resource needs a name", "lower case, for example town", next=f"fivemforge new {a.kind} <name> --with {','.join(names)}")
    general = [x for x in a.set if x.partition("=")[0] in ("framework", "core")]
    words = dict(x.split("=", 1) for x in a.set if x.startswith(("title=", "author=")))
    rest = [x for x in a.set if x not in general and x.partition("=")[0] not in words]
    vals = scaffold.values_for(a.kind, {}, a.name, words)
    added = modules.order(names)
    adapter, core, chosen, test_on = recipes.frameworks_for(added, modules.options(added, general)[1], folder=Path(a.parent))
    plan: dict = {}
    files = merge.fresh(a.name, names, [*chosen, *rest], adapter, core, title=vals["title"], author=vals["author"], test_on=test_on, told=plan,
                        preset=t if "modules" in t else None, vals={**vals, "framework": adapter, "core": core})
    dest = scaffold.place(files, Path(a.parent) / a.name, a.force)
    head = {"kind": a.kind, "path": dest.as_posix(), "modules": plan["added"], "framework": adapter,
            "files": len(files)}
    out = recipes.told(plan, dest, head, {})
    del out["recipe"]
    return {**out, "guide": f"fivemforge guide {t['guide'] if 'modules' in t and t.get('guide') else 'modules'}"}


def for_server(options: dict, given: dict, folder: Path) -> tuple[dict, str | None]:
    """The options with the framework of the server the folder lies in, when nobody chose one."""
    choices = (options.get("framework") or {}).get("choices")
    core = libraries.core_of(folder) if choices and "framework" not in given else None
    if not core or options["framework"]["default"] == "auto" and core[0] != "own":  # `auto` finds each of the known ones by itself
        return given, None
    if core[0] not in choices:
        note = f"this server runs {core[1]}, and there is no version for it: written for {options['framework']['default']}. "
        return given, note + f"Choices: {', '.join(choices)}"
    mine = {"framework": core[0], **({"core": core[1]} if core[0] == "own" and "core" in options else {})}
    return {**mine, **given}, f"framework={core[0]}, because this server runs {core[1]}; --set framework=<other> for another"
