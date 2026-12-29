"""Templates for `fivemforge new`: one folder per kind, no code.

    templates/<kind>/template.json     {"title", "group", "summary", "guide"?, "vars"?, "only"?, "parts"?, "next"?}
    templates/<kind>/files/**          copied; {{var}} is replaced in paths and text; dot_x becomes .x
    templates/_parts/<part>/files/**   files several templates share (part.json holds their "only"); a template's own file wins

    "vars": {"framework": {"help": "...", "default": "standalone", "choices": ["standalone", "esx"]}}
             with "many": true the value is one or several of the choices: a,b. The condition name=a then means that a is among them
    "only": {"server/esx.lua": "framework=esx", "web/": "ui!=none"}       a file or folder/ that depends on a variable
    "parts": {"guard": "", "framework": "framework!=standalone"}          shared parts and when to include them ("" = always)
    "folder": "[{{name}}]"                                                the folder to make (default {{name}}): a category with several resources
    "modules": ["fishing", "skills"]                                      made of recipes that fit together (modules.py); files/ lies on top
    "look": "signs"                                                       a page of the kit: adds the option `look`, _parts/kit, the files of
                                                                          that look and an icons.js with the icons the files name;
                                                                          {"kind=records": "terminal", "": "signs"} for a default that depends
    "look_for": "ui=nui"                                                  when there is a page to dress at all
    "aka": ["ui"]                                                         other names `new` takes for it
    "never": {"stack=react&kind=map": "why"}                              what does not go together
    in "vars", "for": "kind=shop" says when an option matters: the tests try it only then
    "set": {"uses_job": "yes", "uses_pay": "kind=shop"}                   fixed values, so a part leaves out what this template does not use;
                                                                          a condition becomes yes or no
    in text files, whole lines:   --@if framework=esx,qb   ...   --@else   ...   --@end     (also //@if, #@if, <!--@if x=y-->)
    a condition is name=a,b (one of) or name!=a,b (none of); join several with & (all) or with | (any), not with both

Always available: {{name}} (resource name), {{Name}} (CamelCase), {{NAME}}, {{ident}} (usable in code), {{title}}, {{author}}, {{year}}.
A template must pass `check` and its own specs in every combination of its choices; tests/test_templates.py does that.
"""
from __future__ import annotations

import datetime
import json
import re
from functools import lru_cache
from pathlib import Path

from . import uiicons
from .util import TEMPLATES, ForgeError, config, read_text, write_bytes

GROUPS = ["script", "framework", "ui", "vehicle", "map", "people", "weapon", "audio", "server", "test"]


@lru_cache(maxsize=1)
def kinds() -> dict[str, dict]:
    out = {}
    for f in sorted(TEMPLATES.glob("*/template.json")):
        t = json.loads(read_text(f))
        t["dir"] = f.parent
        if "look" in t:
            dressed(t)
        out[f.parent.name] = t
    return out


def dressed(t: dict) -> dict:
    """What a template or recipe with `"look"` gets on top: the option, the kit and the files of the chosen look."""
    looks = sorted(p.name for p in (TEMPLATES / "_parts/looks").iterdir() if p.is_dir())
    help_ = "what the page looks like: signs = road signs, glass = new phone, noir = club and casino, terminal = police computer, paper = printed, street = poster, arcade = game"
    t["vars"] = {**(t.get("vars") or {}), "look": {"help": help_, "default": t["look"] if isinstance(t["look"], str) else t["look"][""], "choices": looks, "alike": True}}
    cond = t.get("look_for", "")
    if cond:
        t["vars"]["look"]["for"] = cond
    t["parts"] = {"kit": cond, "looks/{{look}}": cond, **(t.get("parts") or {})}
    return t


def real(kind: str) -> str:
    """The template a name stands for: `ui` is `page` since 2.0."""
    known = kinds()
    return kind if kind in known else next((k for k, t in known.items() if kind in t.get("aka", ())), kind)


def _truth(expr: str, values: dict) -> bool:
    if "&" in expr:
        return all(_truth(x, values) for x in expr.split("&"))
    if "|" in expr:
        return any(_truth(x, values) for x in expr.split("|"))
    m = re.fullmatch(r"\s*(\w+)\s*(!?=)\s*([\w.,-]*)\s*", expr)
    if not m:
        raise ForgeError(f"bad template condition {expr!r}", "report it: a forge bug", code=3)
    mine = {x for x in str(values.get(m[1], "")).split(",") if x} or {""}
    return bool(mine & set(m[3].split(","))) == (m[2] == "=")


_MARK = re.compile(r"^\s*(?:--|//|#|<!--|/\*|;)\s?@(if|else|end)\b\s*(.*?)\s*(?:-->|\*/)?\s*$")


def render(text: str, values: dict) -> str:
    out, stack = [], []  # stack of [this branch is active, some branch was taken]
    for line in text.split("\n"):
        m = _MARK.match(line)
        if m:
            if m[1] == "if":
                yes = _truth(m[2], values)
                stack.append([yes, yes])
            elif m[1] == "else":
                yes = _truth(m[2][3:], values) if m[2].startswith("if ") else True
                stack[-1] = [yes and not stack[-1][1], stack[-1][1] or yes]
            else:
                stack.pop()
            continue
        if all(s[0] for s in stack):
            out.append(line)
    if stack:
        raise ForgeError("a template block is not closed", "report it: a forge bug", code=3)
    return re.sub(r"\{\{(\w+)\}\}", lambda m: str(values[m[1]]) if m[1] in values else m[0], "\n".join(out))


def values_for(kind: str, t: dict, name: str, given: dict) -> dict:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,47}", name):
        raise ForgeError(f"{name!r} is not a good resource name", "use 2 to 48 lower-case letters, digits, _ or -")
    words = [w[:1].upper() + w[1:] for w in re.split(r"[_-]+", name) if w]
    ident = re.sub(r"\W", "_", name)
    values = {"name": name, "Name": "".join(words), "NAME": ident.upper(), "ident": ident, "title": " ".join(words),
              "author": config().get("author") or "", "year": datetime.date.today().year}
    values.update(t.get("set") or {})
    spec = t.get("vars") or {}
    listing = f"fivemforge {kind}" if kind.startswith("recipe ") else f"fivemforge new {kind}"
    for k, v in spec.items():
        values[k] = v.get("default", "")
    for k, v in given.items():
        if k not in spec and k not in ("title", "author"):
            raise ForgeError(f"{kind} has no option {k!r}", f"options: {', '.join(spec) or 'none'}", next=listing)
        own = spec.get(k) or {}
        choices, many = own.get("choices"), own.get("many")
        picked = {x.strip() for x in v.split(",") if x.strip()} if many else {v}
        if choices and (not picked or picked - set(choices)):
            raise ForgeError(f"{k}={v!r} is not possible", f"{'one or several of' if many else 'choose from'} {', '.join(choices)}", next=listing)
        if many:
            v = ",".join(c for c in choices if c in picked)
        if not choices and re.search(r"['\"\\\r\n`]", v):  # it ends up between quotes in Lua, JSON and HTML
            raise ForgeError(f"{k}={v!r} is not possible", "leave out quotes, backslashes and line breaks", next=listing)
        values[k] = v
    if "look" not in given and isinstance(t.get("look"), dict):
        values["look"] = next(look for cond, look in t["look"].items() if not cond or _truth(cond, values))
    for k, v in (t.get("set") or {}).items():
        if re.fullmatch(r"\w+=[\w,]+", v):
            values[k] = "yes" if _truth(v, values) else "no"
    for never, why in (t.get("never") or {}).items():
        if _truth(never, values):
            raise ForgeError(f"{' and '.join(f'{k}={v}' for k, v in given.items() if k in never) or never} do not go together", why, next=listing)
    return values


def files(kind: str, name: str, given: dict | None = None) -> tuple[dict[str, bytes], dict]:
    """({relative path: content}, values) without touching the disk."""
    known, kind = kinds(), real(kind)
    if kind not in known:
        raise ForgeError(f"no template {kind!r}", f"kinds: {', '.join(known)}", next="fivemforge new")
    t = known[kind]
    values = values_for(kind, t, name, given or {})
    if "modules" in t:
        from . import merge  # it renders with this module
        return merge.fresh(name, t["modules"], [], values.get("framework", "auto"), values.get("core", "core"), title=values["title"], preset=t, vals=values), values
    return with_parts(t, values, f"{name}/" if "folder" in t else ""), values  # a category with several resources: parts go into the main one


def with_parts(t: dict, values: dict, at: str = "") -> dict[str, bytes]:
    """The files of a template or a recipe on top of those of the shared parts it names; `at` is the resource the parts go into."""
    out: dict[str, bytes] = {}
    for part, cond in (t.get("parts") or {}).items():
        if not cond or _truth(cond, values):
            folder = TEMPLATES / "_parts" / render(part, values)
            made = folder_files(folder, json.loads(read_text(folder / "part.json")) if (folder / "part.json").is_file() else {}, values)
            out.update({at + rel: data for rel, data in made.items()})
    out.update(folder_files(t["dir"], t, values))
    if at + "web/kit/dom.js" in out or at + "web/kit/nui.js" in out:
        out.setdefault(at + uiicons.FILE, uiicons.used(out).encode("utf-8"))
    return out


def folder_files(folder: Path, t: dict, values: dict) -> dict[str, bytes]:
    """The rendered content of <folder>/files, without what `only` leaves out."""
    base, out = folder / "files", {}
    for p in sorted(base.rglob("*")):
        if not p.is_file() or "__pycache__" in p.parts:
            continue
        rel = p.relative_to(base).as_posix()
        if any(not _truth(cond, values) for path, cond in (t.get("only") or {}).items()
               if rel == path or path.endswith("/") and rel.startswith(path)):
            continue
        dest = "/".join("." + part[4:] if part.startswith("dot_") else part for part in render(rel, values).split("/"))
        data = p.read_bytes()
        if b"\0" not in data[:4096]:
            data = render(data.decode("utf-8").replace("\r\n", "\n"), values).encode("utf-8")
        out[dest] = data
    return out


def place(made: dict[str, bytes], dest: Path, force: bool = False) -> Path:
    """Writes the files of a new resource, never into a folder that holds something already."""
    if dest.exists() and any(dest.iterdir()) and not force:
        clash = [f for f in made if (dest / f).exists()]
        raise ForgeError(f"{dest} already exists" + (f"; {len(clash)} files would be overwritten" if clash else ""),
                         "choose another name, or add --force to write into it")
    for rel, data in made.items():
        write_bytes(dest / rel, data)
    return dest


def create(kind: str, name: str, parent: Path, given: dict | None = None, force: bool = False) -> dict:
    kind = real(kind)
    made, values = files(kind, name, given)
    dest = place(made, Path(parent) / render(kinds()[kind].get("folder", "{{name}}"), values), force)
    t = kinds()[kind]
    shown = dest.as_posix()  # backslashes get lost when the next step is pasted into a POSIX shell
    path = f'"{shown}"' if " " in shown else shown
    steps = t.get("next") or ["fivemforge check {path}", "fivemforge test {path}"]
    for key in t.get("vars", {}):
        steps = [x.replace("{%s}" % key, values[key]) for x in steps]
    return {"kind": kind, "path": shown, "files": sorted(made), "options": {k: values[k] for k in t.get("vars") or {}},
            **({"guide": f"fivemforge guide {t['guide']}"} if t.get("guide") else {}),
            "next": [x.replace("{path}", path).replace("{name}", name) for x in steps]}
