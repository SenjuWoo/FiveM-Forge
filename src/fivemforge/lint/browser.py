"""What the browser of the game cannot do."""
from __future__ import annotations

import posixpath
import re

from ..util import read_text
from . import checker, rule
from .nui import _COMMENT, LIBRARY, PageFile, _pages, _web

rule(
    "NUI-OLD-CHROME",
    "warning",
    "The page uses something the browser of the Enhanced client does not know",
    "FiveM for GTAV Enhanced runs Chromium 103 (June 2022), Legacy runs Chromium 144.",
)


# ---- Chromium 103 ----------------------------------------------------------------------------------------------------------------------

CSS_NEW = {  # what 103 ignores, and what a page loses with it
    ":has()": r":has\(",
    "@container": r"@container\b",
    "container units (cqw)": r"\d(cqw|cqh|cqi|cqb|cqmin|cqmax)\b",
    "dvh, svh and lvh": r"\d(dvh|svh|lvh|dvw|svw|lvw)\b",
    "color-mix()": r"\bcolor-mix\(",
    "oklch()": r"\b(oklch|oklab)\(",
    "light-dark()": r"\blight-dark\(",
    "subgrid": r"\bsubgrid\b",
    "@scope": r"@scope\b",
    "@starting-style": r"@starting-style\b",
    "anchor positioning": r"\b(anchor-name|position-anchor)\s*:",
    "field-sizing": r"\bfield-sizing\s*:",
    "translate:, rotate: and scale: as properties": r"[;{\s](translate|rotate|scale)\s*:(?!\s*(?:none|1)\s*[;}])",
    "mask-image without -webkit-": r"[;{\s]mask(-image)?\s*:",
}
JS_NEW = {
    "toSorted, toReversed, toSpliced": r"\.(toSorted|toReversed|toSpliced)\(",
    "Object.groupBy": r"\b(Object|Map)\.groupBy\(",
    "Promise.withResolvers": r"\bPromise\.withResolvers\(",
    "Array.fromAsync": r"\bArray\.fromAsync\(",
    "startViewTransition": r"\bstartViewTransition\(",
    "checkVisibility": r"\.checkVisibility\(",
    "showPopover": r"\.showPopover\(",
}


def _guards(f: PageFile, m: re.Match) -> bool:
    """The page has another way for older browsers: @supports, a line before with the same property, a test in the script."""
    text, at = f.text, m.start()
    if f.kind != ".css":
        name = re.search(r"\w+(?=\($)", m[0])
        if name and re.search(rf"\b{name[0]}\([\w$,]*\)\s*\{{\s*return\b[^{{}}]*$", text[max(0, at - 80) : at]):
            return True  # a library that wraps the method for those who use it
        return bool(
            name
            and re.search(rf"(\?\.\(|[!?(&|]\s*[\w.]*\.{name[0]}\b(?!\()|{name[0]}\s*\?\.|\b{name[0]}['\"]?\s+in\b|typeof [\w.]*{name[0]})", text)
        )
    head = text[:at]
    block = head.rfind("{") + 1
    prop = re.search(r"([\w-]+)\s*:[^;{}]*$", text[block : at + 1])
    if m[0].lstrip("; \n\t{").startswith("mask"):
        return "-webkit-mask" in text[max(0, block) : text.find("}", at)]
    if prop and re.search(rf"(^|[;\s]){re.escape(prop[1])}\s*:", text[block : block + prop.start()]):
        return True
    if re.search(r"@supports[^{]*$", head):
        return True
    opened = [x for x in re.finditer(r"@supports[^{]*\{", head) if text.count("{", x.start(), at) > text.count("}", x.start(), at)]
    return bool(opened)


@checker
def old_browser(ctx):
    if not ctx.enhanced or not _pages(ctx):
        return
    for f in _web(ctx):
        if f.kind not in (".css", ".js", ".mjs", ".html") or LIBRARY.search(f.rel):
            continue
        first, names = 0, []
        for table, kinds in ((CSS_NEW, (".css",)), (JS_NEW, (".js", ".mjs", ".html"))):
            for name, pattern in table.items() if f.kind in kinds else ():
                m = next((m for m in re.finditer(pattern, f.text) if not _guards(f, m)), None)
                if m:
                    names.append(name)
                    first = first or f.line(m.start() + (m[0][0] in ";{\n "))
        if names:
            ctx.report(
                "NUI-OLD-CHROME",
                f.rel,
                first,
                f"Chromium 103 does not know {', '.join(names[:4])}" + (f" and {len(names) - 4} more" if len(names) > 4 else ""),
                "write it the older way, [...list].sort() for toSorted; fivemforge ui <resource> --edition enhanced shows the page in that browser",
            )
    for f in ctx.res.files:
        if re.search(r"(^|/)vite\.config\.[mc]?[jt]s$", f):
            text = _COMMENT.sub(lambda m: m[1] or "", read_text(ctx.res.path / f))
            package = ctx.res.path / posixpath.dirname(f) / "package.json"
            vite = re.search(r'"vite"\s*:\s*"\D*(\d+)', read_text(package)) if package.is_file() else None
            target = re.search(r"target\s*:\s*\[?\s*[\"'](?:chrome(\d+)|es(\d+))", text)
            if target[1] and int(target[1]) > 103 if target else vite and int(vite[1]) >= 7:  # older ones build for Chrome 87
                ctx.report("NUI-OLD-CHROME", f, 1, "the build writes for newer browsers than Chromium 103", "build: { target: 'chrome103' }")


@checker
def build_base(ctx):
    """Before the first build there is no page to look at, only the settings."""
    if not ctx.res.manifest_path or not ctx.manifest.values("ui_page"):
        return
    for f in ctx.res.files:
        if re.search(r"(^|/)vite\.config\.[mc]?[jt]s$", f):
            text = _COMMENT.sub(lambda m: m[1] or "", read_text(ctx.res.path / f))
            folder = posixpath.dirname(f)
            page = ctx.manifest.first("ui_page") or ""
            if (
                not re.search(r"\bbase\s*:", text)
                and "://" not in page
                and page.startswith(f"{folder}/" if folder else "")
                and page not in ctx.res.files
            ):
                ctx.report("NUI-BASE", f, 1, "without `base` the built page asks for /assets/..., which is the top of the resource", "base: './'")
