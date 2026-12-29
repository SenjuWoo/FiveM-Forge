"""Server builds (artifacts): the pinned recommended ones as components, newer ones from the official lists.

Legacy    changelogs-live.fivem.net has a JSON API with recommended, latest and the end-of-support date of every build.
Enhanced  only the download page lists builds, as JSON inside the page.
Neither publishes checksums. The pinned builds carry one computed from the official download. Any other build records the
checksum of what was downloaded, and on Windows its signature must be valid and belong to Rockstar Games.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from ..util import ForgeError, download, extract, fetch_bytes, fetch_json, home, load_json, replace_retry, run_proc, save_json, sha256, tools_dir

API = "https://changelogs-live.fivem.net/api/changelog/versions/{os}/server"
PAGE = "https://docs.fivem.net/docs/server-download/?platform=enhanced&os={os}"
CDN = "https://cfx-downloads.akamaized.net/prod/"
WINDOWS = os.name == "nt"
OS = "windows" if WINDOWS else "linux"
OLDEST_JOINABLE = 35245  # clients refuse older Legacy servers

PINS = {
    "legacy": {
        "build": 38435,
        "windows": (CDN + "01a23105-88ad-70d8-a919-589b2ad13380/server.zip", "80577b18bcd8478afe4f81ea77c43a45e07412832c77ec003bd21b87c07b52b6"),
        "linux": (CDN + "01a23105-a67f-78e3-9b08-b9484342f464/fx.tar.xz", "1b58507f68086ca3578c187f31e7b4a2259b7192d76b0c80cfc1af682fdf2be9"),
    },
    "enhanced": {
        "build": 182,
        "windows": (
            CDN + "01a241fc-e1f1-7c70-9946-dd8a5dd97ba9/cfx-server_win_x64.zip",
            "73f3c40ed712a2277e911fecd242c5ad72f370a854e3d4016f31d9cd0608b9dd",
        ),
        "linux": (CDN + "01a241fc-f60a-7d1e-bf9c-09b478267a2c/cfx-server_linux_x64.tar.xz",
                  "5a5f0f7fb72bced9016cef497533d8978da940cfb2532217f534f4f1ebac0f4e"),
    },
}
# What the official lists said when the pins were made: the answer when this PC has never read them itself.
SEEN = {"on": "2026-12-24", "legacy": {"recommended": {"build": 38435}, "latest": {"build": 38790}, "support": {}}, "enhanced": [{"build": 182}]}
COMPONENT = {"legacy": "fxserver", "enhanced": "fxserver-enhanced"}
PROGRAMS = {"legacy": ("FXServer.exe", "run.sh"), "enhanced": ("cfx-server.exe", "cfx-server", "run.sh")}


def folder(edition: str, build: int | None = None) -> Path:
    d = tools_dir() / COMPONENT[edition]
    return d / str(build) if build else d


def program(edition: str, build: int) -> Path | None:
    d = folder(edition, build)
    if not (d / ".artifact.json").is_file():
        return None
    return next((d / n for n in PROGRAMS[edition] if (d / n).is_file()), None)


def installed(edition: str) -> list[int]:
    d = folder(edition)
    return sorted((int(p.name) for p in d.iterdir() if p.name.isdigit() and program(edition, int(p.name))), reverse=True) if d.is_dir() else []


def require(edition: str, build: int | None = None) -> tuple[int, Path]:
    """(build, program). Without a build: the pinned one, else the newest installed."""
    have, pinned = installed(edition), PINS[edition]["build"]
    if build is None:
        build = pinned if pinned in have or not have else have[0]
    exe = program(edition, build)
    if not exe:
        cmd = f"fivemforge setup {COMPONENT[edition]}" if build == pinned else f"fivemforge server artifacts --edition {edition} --install {build}"
        raise ForgeError(f"the {edition} server build {build} is not installed", cmd, next=cmd)
    return build, exe


def probe(edition: str) -> dict:
    have = installed(edition)
    if not have:
        return {"ready": False, "fix": f"fivemforge setup {COMPONENT[edition]}"}
    return {"ready": True, "version": ", ".join(map(str, have)), "path": str(folder(edition))}


# ---- the official lists -------------------------------------------------------------------------------------------------


def legacy_builds(os_name: str = OS) -> dict:
    """{recommended, latest: {build, url, txadmin}, support: {build: end-of-support date}}"""
    d = fetch_json(API.format(os="win32" if os_name == "windows" else "linux"))
    try:
        out: dict = {c: {"build": int(d[c]), "txadmin": d.get(f"{c}_txadmin"), "url": d[f"{c}_download"]} for c in ("recommended", "latest")}
        out["support"] = {int(b): t[:10] for b, t in d["support_policy_eol"].items()}
    except (KeyError, TypeError, ValueError) as e:
        raise ForgeError("the official build list changed its format", "use the pinned build", next="fivemforge setup fxserver") from e
    return out


def enhanced_builds(os_name: str = OS) -> list[dict]:
    page = fetch_bytes(PAGE.format(os=os_name)).decode("utf-8", "replace")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    try:
        rows = json.loads(m[1])["props"]["pageProps"]["enhanced"][os_name]
        return [{"build": int(re.search(r"\d+", r["subtitle"])[0]), "url": r["downloadURL"]} for r in rows]
    except (TypeError, KeyError, ValueError) as e:
        raise ForgeError("the official download page changed its format", "use the pinned build", next="fivemforge setup fxserver-enhanced") from e


def listed(edition: str, os_name: str = OS) -> tuple[dict | list, dict]:
    """(the official list, {} or {as_of, why}): without a connection the last one this PC read, else the one of the day the pins were made."""
    memo = home() / "cache" / f"builds-{edition}-{os_name}.json"
    try:
        rows = legacy_builds(os_name) if edition == "legacy" else enhanced_builds(os_name)
    except ForgeError as e:
        old = load_json(memo) if memo.is_file() else {"on": SEEN["on"], "rows": SEEN[edition]}
        rows = old["rows"]
        if edition == "legacy":
            rows["support"] = {int(b): day for b, day in rows["support"].items()}
        return rows, {"as_of": old["on"], "why": str(e)}
    save_json(memo, {"on": time.strftime("%Y-%m-%d"), "rows": rows})
    return rows, {}


def support_text(date: str | None) -> str:
    if not date:
        return "not listed any more"
    if date.startswith("9999"):
        return "supported, no end date yet"
    return f"{'ended' if date < time.strftime('%Y-%m-%d') else 'supported until'} {date}"


def overview(edition: str | None = None, os_name: str = OS) -> dict:
    out: dict = {"os": os_name}
    newer, old = [], {}
    if edition != "enhanced":
        (d, old), pinned = listed("legacy", os_name), PINS["legacy"]["build"]
        seen = {d["recommended"]["build"], d["latest"]["build"], pinned, *installed("legacy")}
        out["legacy"] = {
            "recommended": d["recommended"],
            "latest": d["latest"],
            "pinned": pinned,
            "installed": installed("legacy"),
            "support": {str(b): support_text(d["support"].get(b)) for b in sorted(seen, reverse=True)}
            if d["support"]
            else "stands in the official list only",
            "clients_need_at_least": OLDEST_JOINABLE,
        }
        newer += ["legacy"] if d["recommended"]["build"] > pinned else []
    if edition != "legacy":
        (rows, old), pinned = listed("enhanced", os_name), PINS["enhanced"]["build"]
        out["enhanced"] = {"available": rows, "pinned": pinned, "installed": installed("enhanced")}
        newer += ["enhanced"] if any(r["build"] > pinned for r in rows) else []
    if old:
        out["as_of"] = old["as_of"]
        out["note"] = (
            f"the official list could not be read ({old['why']}): these are the builds of {old['as_of']}. An installed build works without it"
        )
    elif newer:
        out["note"] = f"{' and '.join(newer)}: a build newer than the pinned one is offered; try it on a test server before a public one"
        out["next"] = f"fivemforge server artifacts --edition {newer[0]} --install recommended"
    return out


def resolve(edition: str, wanted: str) -> int:
    """'latest', 'recommended', 'pinned' or a number."""
    if wanted.isdigit():
        return int(wanted)
    if wanted == "pinned":
        return PINS[edition]["build"]
    if wanted not in ("latest", "recommended"):
        raise ForgeError(f"unknown build {wanted!r}", "latest, recommended, pinned or a build number", next="fivemforge server artifacts")
    rows, _ = listed(edition)
    return rows[wanted]["build"] if edition == "legacy" else max(r["build"] for r in rows)


def _find(edition: str, build: int) -> str:
    if edition == "legacy":
        d = legacy_builds()
        rows = {d[c]["build"]: d[c]["url"] for c in ("recommended", "latest")}
    else:
        rows = {r["build"]: r["url"] for r in enhanced_builds()}
    if build not in rows:
        raise ForgeError(
            f"build {build} is not offered for {edition} on {OS}",
            "offered now: " + ", ".join(map(str, sorted(rows, reverse=True))),
            next=f"fivemforge server artifacts --edition {edition}",
        )
    if not rows[build].startswith("https://cfx-downloads.akamaized.net/"):
        raise ForgeError(f"the official list points at an unknown host: {rows[build]}", "look at the download page before using it")
    return rows[build]


# ---- installing -----------------------------------------------------------------------------------------------------------


def _signature(exe: Path) -> str:
    """'valid', or what is wrong. Windows' own Authenticode check."""
    r = run_proc(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            '$s = Get-AuthenticodeSignature -LiteralPath $env:FORGE_FILE; "$($s.Status)|$($s.SignerCertificate.Subject)"',
        ],
        env={"FORGE_FILE": str(exe)},
        timeout=120,
    )
    status, _, who = r["stdout"].strip().partition("|")
    return "valid" if status == "Valid" and "Rockstar Games" in who else f"{status or 'unreadable'}, signer {who or 'unknown'}"


def unpack(archive: Path, new: Path, edition: str, pinned: bool = False) -> str:
    """Unpack a server archive into the empty folder `new` and look at what came out. Returns how it was checked."""
    if archive.suffix == ".zip":
        extract(archive, new)
    else:  # the Linux archive is a small root file system with links inside; tar keeps them
        new.mkdir(parents=True, exist_ok=True)
        r = run_proc(["tar", "-xJf", archive, "-C", new], timeout=900)
        if r["code"] != 0:
            raise ForgeError(f"tar could not unpack {archive.name}: {r['stderr'].strip()[-300:]}", "install tar and xz-utils, then run it again")
    exe = next((new / n for n in PROGRAMS[edition] if (new / n).is_file()), None)
    if not exe:
        raise ForgeError(f"the archive holds none of {', '.join(PROGRAMS[edition])}", "its layout changed; use the pinned build")
    if pinned:
        return "pinned SHA-256"
    if not WINDOWS:
        return "no official checksum exists; the SHA-256 was recorded"
    sign = _signature(exe)
    if sign != "valid":
        raise ForgeError(
            f"{exe.name} is not signed by Rockstar Games ({sign})",
            "do not run it; use the pinned build",
            next=f"fivemforge setup {COMPONENT[edition]}",
        )
    return "signature of Rockstar Games; the SHA-256 was recorded"


def install(edition: str, build: int | None = None) -> dict:
    """The pinned build, or another one the official list offers right now."""
    pin = PINS[edition]
    build = build or pin["build"]
    dest = folder(edition, build)
    if program(edition, build):
        return {"edition": edition, "build": build, "path": str(dest), "already_installed": True}
    url, want = pin[OS] if build == pin["build"] else (_find(edition, build), None)
    dest.parent.mkdir(parents=True, exist_ok=True)
    archive = home() / "cache" / f"{COMPONENT[edition]}-{build}-{OS}{'.zip' if url.endswith('.zip') else '.tar.xz'}"
    download(url, archive, want)
    got = sha256(archive)
    with tempfile.TemporaryDirectory(prefix=".new.", dir=dest.parent) as td:
        new = Path(td) / "server"
        checked = unpack(archive, new, edition, bool(want))
        save_json(new / ".artifact.json", {"edition": edition, "build": build, "url": url, "sha256": got, "checked": checked}, indent=2)
        if dest.exists():
            shutil.rmtree(dest)
        replace_retry(new, dest)
    archive.unlink(missing_ok=True)
    return {"edition": edition, "build": build, "path": str(dest), "sha256": got, "checked": checked}
