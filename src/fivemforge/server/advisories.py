"""Security advisories: the official feed that Legacy servers check resources against, and the same matching done here.

A server warns about an affected resource, and stops starting it 7 days after a critical and 30 days after a high advisory.
A resource without a version in its manifest cannot be judged. Range rules follow ResourceAdvisory.cpp: npm-like ranges,
up to 16 components, `x` wildcards, `||`, `a - b`, and exact text for versions that are no numbers.
"""
from __future__ import annotations

import datetime as dt
import re
import time

from ..resources import Resource
from ..util import KNOWLEDGE, ForgeError, data_dir, fetch_json, load_json, save_json, short

URL = "https://gss.cfx-services.net/v1/public/advisories"
BUNDLED = KNOWLEDGE / "data" / "advisories.json"
GRACE = {"critical": 7, "high": 30}
OPS = {"<", "<=", ">", ">=", "=", "==", "~", "~>", "^", ""}
PRE = re.compile(r"(?i)(alpha|a|beta|b|rc|pre|prerelease|preview|dev|snapshot)\d*\Z")


# ---- versions ------------------------------------------------------------------------------------------------------------

def _parse(text: str) -> tuple[list[int], list[str], bool] | None:
    """(numbers, prerelease parts, has wildcard), or None when it is no version."""
    text = re.sub(r"^[vV](?=\d)", "", text.strip())
    if text in ("x", "X", "*"):
        return [], [], True
    m = re.fullmatch(r"([0-9xX*.]+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?", text)
    if not m:
        return None
    parts, nums = m[1].split("."), []
    for i, p in enumerate(parts):
        if p in ("x", "X", "*"):
            return (nums, [], True) if all(q in ("x", "X", "*") for q in parts[i:]) and not m[2] else None
        if not p.isdigit() or len(p) > 18:
            return None
        nums.append(int(p))
    pre = m[2].split(".") if m[2] else []
    return (nums, pre, False) if len(nums) <= 16 and all(pre) else None


def _resource_version(text: str) -> tuple[list[int], list[str]] | None:
    """A manifest version, read loosely: 1.3.2b and `1.2 final` count as 1.3.2-b and 1.2-final; a commit hash is no version."""
    v = _parse(text)
    if v and not v[2] and v[0]:
        return v[0], v[1]
    t = text.strip()
    if re.fullmatch(r"(?=.*[a-fA-F])[0-9a-fA-F]{7,64}", t):
        return None
    m = re.match(r"[vV]?(\d+(?:\.\d+)*)(.*)", t, re.S)
    if not m or ("." not in m[1] and re.match(r"[0-9A-Za-z]", m[2])):
        return None
    return [int(x) for x in m[1].split(".")], [x for x in re.split(r"[^0-9A-Za-z]+", m[2]) if x]


def _compare(a: tuple[list[int], list[str]], b: tuple[list[int], list[str]]) -> int:
    n = max(len(a[0]), len(b[0]))
    x, y = a[0] + [0] * (n - len(a[0])), b[0] + [0] * (n - len(b[0]))
    if x != y:
        return -1 if x < y else 1
    if not a[1] or not b[1]:  # a release is newer than its prereleases
        return (not a[1]) - (not b[1])
    for p, q in zip(a[1], b[1]):
        if p != q:
            if p.isdigit() and q.isdigit():
                if int(p) == int(q):
                    continue
                return -1 if int(p) < int(q) else 1
            if p.isdigit() != q.isdigit():
                return -1 if p.isdigit() else 1
            return -1 if p < q else 1
    return (len(a[1]) > len(b[1])) - (len(a[1]) < len(b[1]))


def _above(nums: list[int]) -> tuple[list[int], list[str]]:
    """The first version after every version that starts with these numbers."""
    return [*nums[:-1], nums[-1] + 1], ["0"]


def _comparators(text: str) -> list[tuple]:
    """[(op, version)] that must all hold; op 'text' compares the raw string, 'any' and 'never' need no version."""
    tokens = re.findall(r"([<>=~^]*)\s*([^\s<>=~^]+)", text)
    if not tokens or "".join(a + b for a, b in tokens) != re.sub(r"\s+", "", text):
        raise ValueError(text)
    out, i = [], 0
    while i < len(tokens):
        op, raw = tokens[i]
        v = _parse(raw)
        if op not in OPS:
            raise ValueError(text)
        if i + 2 < len(tokens) and tokens[i + 1] == ("", "-"):
            hi = _parse(tokens[i + 2][1])
            if op or not v or not hi:
                raise ValueError(text)
            out.append((">=", (v[0] or [0], v[1])))
            out += [("<", _above(hi[0]))] if hi[2] and hi[0] else [] if hi[2] else [("<=", hi[:2])]
            i += 3
            continue
        i += 1
        if not v:
            if op not in ("", "=", "==") or re.search(r"[^\w.+-]", raw) or not re.search(r"[A-Za-wyzY-Z]", raw):
                raise ValueError(text)
            out.append(("text", raw))
            continue
        nums, pre, wild = v
        if op in ("", "=", "=="):
            out += [("=", (nums, pre))] if not wild else [(">=", (nums, [])), ("<", _above(nums))] if nums else [("any", None)]
        elif not nums:
            out.append(("never" if op in ("<", ">") else "any", None))
        elif op in ("~", "~>"):
            out += [(">=", (nums, pre)), ("<", _above(nums[:2]))]
        elif op == "^":
            first = next((k for k, n in enumerate(nums) if n), len(nums) - 1)
            out += [(">=", (nums, pre)), ("<", _above(nums[:first + 1]))]
        elif wild:
            out.append({">": (">=", _above(nums)), ">=": (">=", (nums, [])), "<": ("<", (nums, ["0"])), "<=": ("<", _above(nums))}[op])
        else:
            out.append((op, (nums, pre)))
    return out


def affected(version: str | None, ranges: str) -> bool | None:
    """Is this version inside the range? None: it cannot be told, because the version is missing or no number."""
    own = _resource_version(version) if version else None
    # 1.3.2-custom may be older or newer than 1.3.2; only real prerelease tags have a known place
    vague = bool(own and own[1] and not PRE.match(own[1][0]) and own[1][0] != "0")
    answers = []
    for part in ranges.split("||"):
        result: bool | None = True
        for op, v in _comparators(part):
            if op in ("any", "never"):
                one: bool | None = op == "any"
            elif op == "text" or (op == "=" and not own):
                raw = v if op == "text" else ".".join(map(str, v[0]))
                a, b = (version or "").lower(), str(raw).lower()
                hashes = all(re.fullmatch(r"(?=.*[a-f])[0-9a-f]{7,64}", x) for x in (a, b))
                one = None if not version else a == b or (hashes and (a.startswith(b) or b.startswith(a)))
            elif not own:
                one = None
            else:
                c = _compare(own, v)
                one = {"<": c < 0, "<=": c <= 0, ">": c > 0, ">=": c >= 0, "=": c == 0}[op]
                if vague and one != {"<": (k := _compare((own[0], []), v)) < 0, "<=": k <= 0, ">": k > 0, ">=": k >= 0, "=": k == 0}[op]:
                    one = None
            result = False if one is False or result is False else None if one is None or result is None else True
        answers.append(result)
    return True if True in answers else None if None in answers else False


# ---- the feed ---------------------------------------------------------------------------------------------------------------

def load() -> dict:
    """{"fetched": date, "advisories": [...]}: the refreshed copy when there is a newer one, else the bundled one."""
    bundled, p = load_json(BUNDLED), data_dir() / "advisories.json"
    try:
        own = load_json(p) if p.is_file() else None
    except (ValueError, OSError):
        own = None
    return own if own and own.get("fetched", "") >= bundled["fetched"] else bundled


def refresh() -> dict:
    rows = fetch_json(URL)
    if not isinstance(rows, dict) or not isinstance(rows.get("advisories"), list):
        raise ForgeError("the advisory feed changed its format", "the bundled copy stays in use", next="fivemforge server advisories")
    keep = [
        {k: r[k] for k in ("resource_name", "affected_versions", "summary", "severity", "created_at", "updated_at", "block_at", "link") if r.get(k)}
        for r in rows["advisories"]
        if isinstance(r, dict) and r.get("resource_name") and r.get("affected_versions")
    ]
    out = {"source": URL, "fetched": time.strftime("%Y-%m-%d"), "advisories": keep}
    save_json(data_dir() / "advisories.json", out, indent=1)
    return out


def blocks_on(row: dict) -> str | None:
    """The day servers stop starting an affected resource."""
    if row.get("block_at"):
        return row["block_at"][:10]
    days = GRACE.get(str(row.get("severity", "")).lower())
    if not days or not row.get("created_at"):
        return None
    return (dt.date.fromisoformat(row["created_at"][:10]) + dt.timedelta(days=days)).isoformat()


def _names(r: Resource) -> set[str]:
    """Folder name and manifest name, without what a GitHub download adds."""
    names = {r.name, *r.manifest.values("name")[:1]}
    return {re.sub(r"-(main|master|[vV]?\d+(\.\d+)+)$", "", n).lower() for n in names}


def matches(resources: list[Resource]) -> list[dict]:
    """[{resource, version, severity, state: affected|unknown, affected_versions, summary, blocked_from?}]"""
    rows = load()["advisories"]
    out = []
    for r in resources:
        if not r.manifest_path:
            continue
        for a in rows:
            if a["resource_name"].lower() not in _names(r):
                continue
            version = r.manifest.first("version")
            try:
                hit = affected(version, a["affected_versions"])
            except ValueError:
                hit = None
            if hit is not False:
                day = blocks_on(a)
                out.append(
                    {
                        "resource": r.name,
                        "version": version,
                        "severity": a["severity"],
                        "state": "affected" if hit else "unknown",
                        "affected_versions": a["affected_versions"],
                        "summary": short(a["summary"], 220),
                        **({"blocked_from": day} if day else {}),
                    }
                )
    return out


def report(resources: list[Resource] | None) -> dict:
    d = load()
    out: dict = {"fetched": d["fetched"], "known": len(d["advisories"])}
    if resources is None:
        out["advisories"] = [
            {
                **{k: a[k] for k in ("resource_name", "affected_versions", "severity") if k in a},
                "since": a.get("created_at", "")[:10],
                "blocked_from": blocks_on(a),
                "summary": short(a["summary"], 220),
            }
            for a in d["advisories"]
        ]
        out["next"] = "fivemforge server advisories <server folder>"
        return out
    rows = matches(resources)
    out.update(resources=len(resources), hits=rows)
    age = (dt.date.today() - dt.date.fromisoformat(d["fetched"])).days
    if age > 14:
        out["note"] = f"the list is {age} days old"
        out["next"] = "fivemforge server advisories --refresh"
    return {"ok": not any(r["state"] == "affected" for r in rows), **out}
