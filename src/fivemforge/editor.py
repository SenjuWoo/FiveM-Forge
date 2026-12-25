"""Editor settings for a resource or server: Lua language server with FiveM's syntax and natives, StyLua, VS Code, JS/TS typings.

The definitions live in <home>/tools (component `editor`): overextended/fivem-lls-addon at a pinned commit and the @citizenfx
typings from npm. The files point there by path, or through CFX_LUALS_ADDON when that variable is set, so that a team can share them.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .frameworks import library_dirs
from .resources import Resource, locate
from .util import ForgeError, download, extract, github_tar, home, rel, tools_dir, write_text

ADDON = ("overextended/fivem-lls-addon", "407f24a4621334f8a683245cce746cd128f86b23")
TYPINGS = {"client": ("2.0.38784-1", "5e701b606d7fbcf72675ca758c93432f08d7e8a809e08d1e87ae3a6f073e534d"),
           "server": ("2.0.38789-1", "6abc9e1f626afed1e59c1d00191e69317aa68f136162edb2d58aea146d77ffab")}
ENV = "CFX_LUALS_ADDON"

STYLUA = '''syntax = "CfxLua"
column_width = 120
line_endings = "Unix"
indent_type = "Spaces"
indent_width = 4
quote_style = "AutoPreferSingle"
call_parentheses = "Always"
'''
IGNORED = [".git", ".vscode", "node_modules", "web", "dist", "build", "cache"]


def addon() -> Path:
    return tools_dir() / "fivem-lls-addon"


def typings(side: str) -> Path:
    return tools_dir() / "citizenfx-types" / side / "index.d.ts"


def probe() -> dict:
    ready = (addon() / "plugin.lua").is_file() and all(typings(s).is_file() for s in TYPINGS)
    return {"ready": ready, "version": ADDON[1][:12], "path": str(addon())} if ready else {"ready": False, "fix": "fivemforge setup editor"}


def install() -> dict:
    github_tar(*ADDON, addon())
    for side, (version, sha) in TYPINGS.items():
        arc = home() / "cache" / f"citizenfx-{side}-{version}.tgz"
        download(f"https://registry.npmjs.org/@citizenfx/{side}/-/{side}-{version}.tgz", arc, sha)
        extract(arc, typings(side).parent, strip=1)
        arc.unlink()
    return {"addon": str(addon()), "typings": {s: v[0] for s, v in TYPINGS.items()}}


def _ox_lib(root: Path, resources: list[Resource]) -> str | None:
    """Where ox_lib is, for its types: in this server, next to the resource, or the forge's own copy."""
    for r in resources:
        if r.name == "ox_lib":
            return rel(r.path, root)
    if not any("ox_lib" in r.dependencies() or any("@ox_lib/" in e.value for e in r.scripts("client") + r.scripts("server")) for r in resources):
        return None
    if (root.parent / "ox_lib" / "fxmanifest.lua").is_file():
        return "../ox_lib"
    mine = next((d / "ox_lib" for d in library_dirs() if (d / "ox_lib" / "fxmanifest.lua").is_file()), None)
    return mine.as_posix() if mine else None


def luarc(root: Path, resources: list[Resource], edition: str) -> dict:
    base = "${env:" + ENV + "}" if os.environ.get(ENV) else addon().as_posix()
    library = [f"{base}/library/runtime", f"{base}/library/natives/CFX-NATIVE", f"{base}/library/natives/GTAV"]
    lib = _ox_lib(root, resources)
    return {"$schema": "https://raw.githubusercontent.com/LuaLS/vscode-lua/master/setting/schema.json",
            "runtime.version": "Lua 5.5" if edition == "enhanced" else "Lua 5.4",
            "runtime.nonstandardSymbol": ["/**/", "`", "+=", "-=", "*=", "/=", "<<=", ">>=", "&=", "|=", "^="],
            "runtime.plugin": f"{base}/plugin.lua",
            "workspace.library": library + ([lib] if lib else []),
            "workspace.checkThirdParty": False,
            "workspace.ignoreDir": IGNORED}


def _code(files) -> list[str]:
    return [f for f in files if f.endswith((".js", ".ts")) and not f.endswith((".d.ts", ".min.js")) and "node_modules/" not in f]


def _js_sides(r: Resource) -> dict[str, list[str]]:
    """Hand-written JS or TS per side. Sources of a build are found by their folder: src/client, src/server, client, server."""
    out: dict[str, list[str]] = {}
    for f in _code(r.files):
        parts = f.lower().split("/")
        if parts[0] in ("web", "ui", "html", "nui", "dist", "build"):
            continue
        side = next((s for s in ("client", "server") if s in parts[:-1] or parts[-1].split(".")[0] == s), None)
        if side is None:
            side = next((s for s in ("client", "server") if f in {x["rel"] for x in r.script_files(s) if not x.get("missing") and "rel" in x}), None)
        if side:
            out.setdefault(side, []).append(f)
    return out


def js_configs(r: Resource) -> dict[str, dict]:
    """{path in the resource: config}. One per side where the sides have their own folders, so a client file cannot see server natives."""
    sides = _js_sides(r)
    if not sides:
        return {}
    kind = "tsconfig.json" if any(f.endswith(".ts") for fs in sides.values() for f in fs) else "jsconfig.json"
    folders = {s: os.path.commonpath([os.path.dirname(f) for f in fs]).replace("\\", "/") for s, fs in sides.items()}
    split = (
        len(sides) > 1
        and all(folders.values())
        and len(set(folders.values())) == 2
        and not any(a != b and (a + "/").startswith(b + "/") for a in folders.values() for b in folders.values())
    )
    local = (r.path / "node_modules" / "@citizenfx").is_dir()

    def config(use: list[str], include: list[str]) -> dict:
        types = [f"@citizenfx/{s}" for s in use]
        options = {
            "target": "ES2023",
            "module": "ESNext",
            "moduleResolution": "bundler",
            "lib": ["ES2023"],
            "checkJs": True,
            "noEmit": True,
            "skipLibCheck": True,
            "types": types if local else [],
        }
        if kind == "tsconfig.json":
            del options["checkJs"]
            options["strict"] = True
        return {
            "compilerOptions": options,
            "include": include + ([] if local else [typings(s).as_posix() for s in use]),
            "exclude": ["node_modules", "dist", "web"],
        }

    if split:
        return {f"{folders[s]}/{kind}": config([s], ["**/*"]) for s in sorted(sides)}
    return {kind: config(sorted(sides), sorted(f for fs in sides.values() for f in fs))}


def write(target: str, edition: str = "legacy", force: bool = False) -> dict:
    if not probe()["ready"]:
        raise ForgeError("the Lua definitions are not on this PC", "about 5 MB, pinned", next="fivemforge setup editor")
    root, resources = locate(target)
    if not resources:
        raise ForgeError(f"no resource in {target}", "give a folder with an fxmanifest.lua, or a server's resources folder")
    lua = any(f.endswith(".lua") for r in resources for f in r.files)
    files: dict[str, str] = {}
    if lua:
        files[".luarc.json"] = json.dumps(luarc(root, resources, edition), indent=2) + "\n"
        files["stylua.toml"] = STYLUA
    settings: dict = {"files.associations": {"*.meta": "xml"}, "search.exclude": {"**/node_modules": True, "**/dist": True, "**/web/build": True}}
    wanted = []
    if lua:
        settings["[lua]"] = {"editor.defaultFormatter": "JohnnyMorganz.stylua"}
        wanted += ["sumneko.lua", "JohnnyMorganz.stylua"]
    files[".vscode/settings.json"] = json.dumps(settings, indent=2) + "\n"
    if wanted:
        files[".vscode/extensions.json"] = json.dumps({"recommendations": wanted}, indent=2) + "\n"
    for r in resources:
        for path, config in js_configs(r).items():
            files[f"{rel(r.path, root)}/{path}".removeprefix("./")] = json.dumps(config, indent=2) + "\n"
    written, kept = [], []
    for path, text in files.items():
        p = root / path
        other = p.with_name("." + p.name) if p.name == "stylua.toml" else p.with_name("tsconfig.json") if p.name == "jsconfig.json" else p
        if (p.is_file() or other.is_file()) and not force:
            kept.append(path)
            continue
        write_text(p, text)
        written.append(path)
    out: dict = {"folder": str(root), "written": written}
    if kept:
        out["kept"] = kept
        out["note"] = "files that exist were left alone; --force replaces them"
    if ".luarc.json" in written and not os.environ.get(ENV):
        out["share"] = f"the paths in .luarc.json are of this PC; to commit it, set {ENV} to {addon()} and run this again with --force"
    if lua:
        out["check_all"] = (
            "lua-language-server --trust_all_plugins --check=<folder> reads the same .luarc.json; stylua --check <folder> the same stylua.toml"
        )
    return out
