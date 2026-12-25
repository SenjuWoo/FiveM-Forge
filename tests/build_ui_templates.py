"""Builds the React pages of the `ui` template again: python tests/build_ui_templates.py [kind ...]

The built pages are part of the template (templates/_parts/ui-built-<kind>), so `new ui --set stack=react` works without Node.
Run this after a change to anything below web/; tests/test_ui.py fails while a page is older than its sources. Needs Node 22
and the npm registry. `--update-lock` writes package-lock.json again after a version in package.json changed.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from fivemforge import scaffold  # noqa: E402

KINDS = ("panel", "tablet", "shop", "dialog")
NAME, TITLE = "page", "{{title}}"
LOCK = scaffold.TEMPLATES / "ui/files/web/package-lock.json"


def part(kind: str) -> Path:
    return scaffold.TEMPLATES / "_parts" / f"ui-built-{kind}"


def sources(kind: str) -> dict[str, bytes]:
    """What the page is built from. dev.ts reads the scenario and the texts, which are not in the build."""
    made, _ = scaffold.files("ui", NAME, {"kind": kind, "stack": "react", "title": TITLE})
    return {f: data for f, data in made.items() if f.startswith("web/") and not f.startswith("web/built/")}


def digest(kind: str) -> str:
    h = hashlib.sha256()
    for f, data in sorted(sources(kind).items()):
        h.update(f.encode() + b"\0" + data + b"\0")
    return h.hexdigest()


def main() -> None:
    npm = shutil.which("npm")
    if not npm:
        sys.exit("npm is not installed")
    wanted = [a for a in sys.argv[1:] if not a.startswith("-")] or KINDS
    with tempfile.TemporaryDirectory(prefix="forge-ui-") as tmp:
        for n, kind in enumerate(wanted):
            made, _ = scaffold.files("ui", NAME, {"kind": kind, "stack": "react", "title": TITLE})
            work = Path(tmp) / kind
            for f, data in made.items():
                if not f.startswith("web/built/"):
                    (work / f).parent.mkdir(parents=True, exist_ok=True)
                    (work / f).write_bytes(data)
            web = work / "web"
            if n == 0 and "--update-lock" in sys.argv:
                subprocess.run([npm, "install", "--package-lock-only", "--ignore-scripts", "--no-audit", "--no-fund"], cwd=web, check=True)
                LOCK.write_text((web / "package-lock.json").read_text(encoding="utf-8").replace(f'"{NAME}-ui"', '"{{name}}-ui"'), encoding="utf-8", newline="\n")
            (web / "package-lock.json").write_text(LOCK.read_text(encoding="utf-8").replace("{{name}}", NAME), encoding="utf-8", newline="\n")
            subprocess.run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"], cwd=web, check=True)
            subprocess.run([npm, "run", "build"], cwd=web, check=True)
            dest = part(kind)
            shutil.rmtree(dest, ignore_errors=True)
            shutil.copytree(web / "built", dest / "files/web/built")
            fonts = scaffold.TEMPLATES / "_parts/ui-built/files/web/built/assets"  # the same for every kind
            fonts.mkdir(parents=True, exist_ok=True)
            for f in (dest / "files/web/built/assets").glob("*.woff2"):
                f.replace(fonts / f.name)
            (dest / "part.json").write_text(json.dumps({"built_from": digest(kind)}, indent=2) + "\n", encoding="utf-8", newline="\n")
            print(kind, sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) // 1024, "KB")


if __name__ == "__main__":
    main()
