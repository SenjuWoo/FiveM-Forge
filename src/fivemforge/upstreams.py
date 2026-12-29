"""How far the pins of upstreams.json are behind their sources. Reports only: raising a pin is an edit with its test run.

GitHub's public feeds come first. If daily builds crowd out matching tags, ask for one page of releases.
A question that fails is `unknown`, never "up to date".
"""
from __future__ import annotations

import html
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from .util import ROOT, ForgeError, fetch_bytes, load_json

FILE = ROOT / "upstreams.json"
OLD = 365   # days a release may lag behind the code before `latest release` means nothing


def _feed(repo: str, what: str) -> tuple[str, list[tuple[str, str]]]:
    """(name of the repository today, [(tag or commit, date)] newest first)."""
    text = fetch_bytes(f"https://github.com/{repo}/{what}.atom").decode("utf-8", "replace")
    now = re.search(r'<link type="text/html" rel="alternate" href="https://github\.com/([\w.-]+/[\w.-]+)/', text)
    rows = []
    for entry in re.findall(r"<entry>(.*?)</entry>", text, re.S):
        name, date = re.search(r"<id>tag:github\.com,2008:[^<]*/([^</]+)</id>", entry), re.search(r"<updated>(\d{4}-\d\d-\d\d)", entry)
        if name and date:
            rows.append((html.unescape(name[1]), date[1]))
    if not rows:
        raise ForgeError(f"{repo} has no {what} in its feed", "look at the page")
    return now[1] if now else repo, rows


def _shape(tag: str) -> re.Pattern:
    """Tags of the same kind as this one: v3.43.2 fits v4.0, not enhanced-v1.0 or v4.0-beta."""
    word = re.sub(r"\d+(?:\\?\.\d+)*", "#", re.escape(tag.removeprefix("v")))
    return re.compile("v?" + "".join(r"\d+(?:\.\d+)*" if c == "#" else "[a-z]" if c.isalpha() else c for c in word) + "$")


def _history(repo: str, shape: re.Pattern) -> list[tuple[str, str]]:
    """One page only. GitHub's publication order can differ from its listing order."""
    releases = json.loads(fetch_bytes(f"https://api.github.com/repos/{repo}/releases?per_page=100"))
    if not isinstance(releases, list):
        raise ForgeError(f"invalid release list for {repo}", "look at the page")
    rows = []
    for release in releases:
        if not isinstance(release, dict) or release.get("draft") is not False or release.get("prerelease") is not False:
            continue
        tag, date = release.get("tag_name"), release.get("published_at")
        if not isinstance(tag, str) or not shape.fullmatch(tag) or not isinstance(date, str):
            continue
        try:
            published = datetime.strptime(date, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            continue
        rows.append((published, tag))
    return [(tag, published.date().isoformat()) for published, tag in sorted(rows, reverse=True)]


def _days(date: str) -> int:
    y, m, d = map(int, date.split("-"))
    return y * 365 + m * 30 + d


def _numbers(version: str) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", version)]


def _page(pin: dict) -> dict:
    """A page that names versions: `ask` says which page and what a version looks like there. The highest one counts; a commit is compared as it is."""
    found = re.findall(pin["ask"]["find"], fetch_bytes(pin["ask"]["url"]).decode("utf-8", "replace"))
    if not found:
        raise ForgeError(f"no version on {pin['ask']['url']}", "look at the page")
    tested = str(pin["tested"])
    latest = found[0] if len(tested) == 40 else max(found, key=_numbers)
    return {} if latest == tested else {"id": pin["id"], "tested": tested[:12], "latest": latest[:12]}


def look(pin: dict) -> dict:
    """{id, tested, latest, date} for a pin that is behind, {} for a current one."""
    kind, source, tested = pin["kind"], pin["source"], str(pin["tested"])
    if kind == "page":
        return _page(pin)
    if kind == "pypi":
        info = json.loads(fetch_bytes(f"https://pypi.org/pypi/{source.rstrip('/').split('/')[-1]}/json"))
        latest, files = info["info"]["version"], info.get("urls") or []
        return (
            {} if latest == tested else {"id": pin["id"], "tested": tested, "latest": latest, "date": (files[0]["upload_time"][:10] if files else "")}
        )
    now, commits = _feed(source, "commits")
    out: dict = {}
    if kind == "github-commit":
        if not commits[0][0].startswith(tested) and not tested.startswith(commits[0][0]):
            here = next((i for i, (sha, _) in enumerate(commits) if sha.startswith(tested)), None)
            out = {
                "tested": tested[:12],
                "latest": commits[0][0][:12],
                "date": commits[0][1],
                "behind": here if here is not None else f"more than {len(commits)}, or pinned on another branch",
            }
    else:
        _, tags = _feed(source, "releases")
        shape = _shape(tested)
        same = [t for t in tags if shape.match(t[0])] or _history(now, shape)
        if not same:
            raise ForgeError(f"no release of {source} is named like {tested}", "look at the page")
        if same[0][0].removeprefix("v") != tested.removeprefix("v"):
            out = {"tested": tested, "latest": same[0][0], "date": same[0][1]}
        if _days(commits[0][1]) - _days(same[0][1]) > OLD:
            out.update({"tested": tested, "release_is_old": f"newest release {same[0][1]}, newest commit {commits[0][1]}: judge by the code"})
    if now.lower() != source.lower():
        out.update({"tested": tested[:12], "moved_to": now})
    return {"id": pin["id"], **out} if out else {}


def drift() -> dict:
    if not FILE.is_file():
        raise ForgeError("this copy of the forge has no upstreams.json", "pins are compared from a checkout of the source")
    pins = load_json(FILE)["upstreams"]
    asked = [p for p in pins if p["kind"] != "manual"]

    def one(p: dict):
        try:
            return look(p)
        except (ForgeError, ValueError, KeyError) as e:
            return {"id": p["id"], "unknown": str(e)[:120]}
    with ThreadPoolExecutor(6) as pool:
        rows = [r for r in pool.map(one, asked) if r]
    behind, unknown = [r for r in rows if "unknown" not in r], {r["id"]: r["unknown"] for r in rows if "unknown" in r}
    return {
        **({"ok": False} if len(unknown) == len(asked) else {}),
        "pins": len(pins),
        "current": len(asked) - len(rows),
        "changed": behind,
        **({"unknown": unknown} if unknown else {}),
        "by_hand": {p["id"]: p["source"] for p in pins if p["kind"] == "manual"},
        "then": "a pin changes together with its code, THIRD-PARTY.md and the tests its note names",
    }
