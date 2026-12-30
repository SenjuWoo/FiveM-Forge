"""Why a pattern or a file name in a manifest finds nothing, and what to write instead."""
from __future__ import annotations

import re
from difflib import get_close_matches
from pathlib import PurePosixPath

from ..repair import on_line
from ..resources import is_glob

PATH_KEYS = ("client_script", "server_script", "shared_script", "file", "ui_page", "loadscreen")
PLACEHOLDER = re.compile(r"(^|/)(readme[^/]*|license[^/]*|\.[^/]*|placeholder[^/]*|put[^/]*here[^/]*|thumbs\.db|desktop\.ini)$", re.I)


def near(word: str, known, cutoff: float = 0.8) -> str:
    hit = get_close_matches(word, list(known), 1, cutoff)
    return hit[0] if hit else ""


def finds_nothing(ctx, key: str, e, value: str, where: str, lost: dict, waiting: list) -> None:
    if in_a_folder(ctx, key, e, value, where):
        return
    why, fix = no_match(ctx.res, ctx.manifest, value)
    if why:
        lost.setdefault(built(ctx.res, value) or why, []).append((key, e, fix))
    else:
        waiting.append(e)


def in_a_folder(ctx, key: str, e, value: str, where: str) -> bool:
    """`apps/*/a.lua` finds nothing, `apps/**/a.lua` would."""
    *folders, name = value.split("/")
    deep = "/".join(["**" if "*" in part or "?" in part else part for part in folders] + [name])
    if deep == value or not ctx.res.expand(deep):
        return False
    ctx.report("MANIFEST-STAR", where, e.line, f"{key} '{value}' finds nothing: a star works in the name of a file, not of a folder",
               f"{key} '{deep}'", edit=[on_line(where, e.line, value, deep)])
    return True


def no_match(res, m, value: str) -> tuple[str, str]:
    """(what is wrong, a better pattern) for a pattern without a file; ('', '') when its folder only waits for files."""
    folder = re.split(r"[*?\[]", value, maxsplit=1)[0].rpartition("/")[0]
    if not folder:
        return "", ""
    rest, folders = value[len(folder):], {str(p) for f in res.files for p in PurePosixPath(f).parents} - {"."}
    if folder not in folders:
        hit = next((f for f in folders if f.lower() == folder.lower()), "") or near(folder, folders, 0.75)
        if (res.path / folder).is_dir() and hit.lower() != folder.lower():
            return "", ""
        return f": there is no folder {folder}" + (f", only {hit}" if hit else ""), f"{hit}{rest}" if hit else ""
    inside = [f for f in res.files if f.startswith(folder + "/") and not PLACEHOLDER.search(f)]
    taken = {f for key in PATH_KEYS for e in m.meta.get(key, []) if is_glob(e.value) or e.value in inside for f in res.expand(e.value)}
    left = [f for f in inside if f not in taken]
    if not left:
        return "", ""
    return f": {folder} holds {', '.join(f.rpartition('/')[2] for f in left[:3])}{', ...' if len(left) > 3 else ''}", ""


def built(res, value: str) -> str:
    """Why a UI file is missing: it has not been built."""
    folder = value.split("/")[0]
    if folder and (res.path / folder / "package.json").is_file():
        return f"; the page is not built yet: run its build in {folder}/"
    return "; the page is not built yet: run its build" if re.search(r"(^|/)(dist|build)/", value) and (res.path / "package.json").is_file() else ""


def how_built(res, value: str) -> str:
    """The commands that make a page out of its sources."""
    if not built(res, value):
        return ""
    folder = value.split("/")[0] if (res.path / value.split("/")[0] / "package.json").is_file() else ""
    root = res.path / folder
    tool = "pnpm" if (root / "pnpm-lock.yaml").is_file() else "bun" if (root / "bun.lock").is_file() or (root / "bun.lockb").is_file() else "npm"
    return f"in {folder or 'the resource folder'}: {tool} install, then {tool} run build"
