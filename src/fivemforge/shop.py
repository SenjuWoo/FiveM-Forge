"""`package --shop`: everything a store page and a buyer need, made from the resource itself.

The zip a buyer gets, its texts, pictures of what it shows, a cover, a clip where one can be made, the proof of the checks and the list of
steps for the person who sells it. Nothing here is uploaded, and nothing is claimed that was not run.
"""
from __future__ import annotations

import datetime
import re
import shutil
import subprocess
import tempfile
from html import escape
from pathlib import Path

from . import policy, sheet, survey
from .registry import COMPONENTS
from .resources import Resource
from .util import NO_WINDOW, ForgeError, read_text, short, which

SETTING = re.compile(r"^(?:    |\t)?(?:local\s+)?(?:Config|config|cfg|Settings)?\.?([A-Za-z_]\w*(?:\.\w+)*)\s*=\s*([^\n]*?),?\s*(?:--\s*(.*))?$")
KEY = re.compile(r"RegisterKeyMapping\(\s*(['\"])([^'\"]+)\1\s*,\s*(['\"])((?:(?!\3).)*)\3\s*,\s*['\"][^'\"]*['\"]\s*,\s*['\"]([^'\"]*)['\"]")
LICENCES = {
    "personal": "One licence for one server.\n\nYou may use and change {name} on the servers you run yourself. You may not sell it, give it away or publish it, changed or not.\n",
}
NOTICE = '"{store}" is not approved, sponsored, or endorsed by Rockstar Games.'


def _asked(argv: list[str]) -> dict:
    """The answer of another command of the forge; a refusal is an answer too."""
    from .cli import answer
    try:
        return answer(argv)
    except ForgeError as e:
        return {"ok": False, "refused": str(e)}


def settings(res: Resource, files: list[str]) -> list[tuple[str, str, str, str]]:
    """(file, name, value, comment) of the simple values in the config files: what a buyer changes first."""
    out = []
    for f in files:
        if not f.endswith(".lua") or not re.search(r"(^|/)(config|settings)[^/]*(/|\.lua$)", f, re.I):
            continue
        text, above = read_text(res.path / f), ""
        whole = re.search(r"^return\s*\{", text, re.M)              # one table; its first level is indented
        for line in text.splitlines():
            m = SETTING.match(line) if whole or line[:1].strip() else None
            if m and (m[2] and not m[2].startswith(("{", "function", "[")) or re.fullmatch(r"\{[^{}]+\}", m[2])):
                out.append((f, m[1], m[2].rstrip(",").strip(), (m[3] or above).strip()))
            above = line.strip()[2:].strip(" -") if line.strip().startswith("--") and "@" not in line else ""
    return out


def about(res: Resource, files: list[str], report, install: dict) -> dict:
    """What the texts say, read from the files."""
    f = survey.facts(report, res)
    lua = "\n".join(lf.text for lf in report.lua(res) if not lf.escrowed)
    keys = {m[2]: (m[4], m[5]) for m in KEY.finditer(lua)}
    commands = sorted(c for c in f["commands"] if c not in keys and not c.startswith(("+", "-")))
    kinds = {"model": (".ydr", ".yft", ".ydd"), "texture": (".ytd",), "map": (".ymap",), "sound": (".awc", ".ogg", ".mp3", ".wav"), "animation": (".ycd",)}
    own = read_text(res.path / next((x for x in res.files if x.lower() == "readme.md"), "none")) if any(x.lower() == "readme.md" for x in res.files) else ""
    streamed = {k: n for k, ends in kinds.items() if (n := sum(x.lower().endswith(ends) for x in files))}
    title = _title(own) or res.name
    says = res.manifest.first("description") or ""
    if not says or says.lower().replace("_", " ") == title.lower().replace("_", " "):
        says = next((p.replace("\n", " ").strip() for p in own.split("\n\n")[1:] if p.strip() and not re.match(r"\s*[#|>!`<\[*-]", p)), says)
    return {"name": res.name, "title": _title(own) or res.name.replace("_", " ").replace("-", " ").title(), "description": says,
            "version": res.manifest.first("version") or "1.0.0", "readme": own, "commands": commands, "keys": keys, "settings": settings(res, files),
            "needs": install.get("needed_before", []) or sorted(set(res.dependencies())), "sql": install.get("sql", []), "streamed": streamed,
            "languages": sorted(Path(x).stem for x in files if re.search(r"(^|/)locales?/[\w-]+\.(json|lua)$", x)), "adds_to": install.get("adds_to", {})}


def _title(readme: str) -> str:
    m = re.match(r"\s*#\s+(.+)", readme)
    return m[1].strip() if m else ""


def readme(a: dict) -> str:
    out = [f"# {a['title']}", "", a["description"] or "[one sentence: what a player can do with it]", "", "## Needs", ""]
    out += [f"- `{n}`, started before this resource" for n in a["needs"]] or ["Nothing but the server."]
    out += ["", "## Install", "", *[f"{i}. {s}" for i, s in enumerate(install(a), 1)], ""]
    if a["keys"] or a["commands"]:
        out += ["## In the game", "", *(f"- key **{k}**: {what or c} (players change it in the settings of FiveM)" for c, (what, k) in a["keys"].items()),
                *(f"- `/{c}`" for c in a["commands"]), ""]
    if a["settings"]:
        out += ["## Settings", "", "| File | Name | Now | What it is |", "|---|---|---|---|",
                *(f"| `{f}` | `{n}` | `{short(v, 60).replace('|', '/')}` | {c.replace('|', '/')} |" for f, n, v, c in a["settings"][:40]), ""]
    if a["languages"]:
        out += [f"Languages: {', '.join(a['languages'])}.", ""]
    return "\n".join(out)


def install(a: dict) -> list[str]:
    return [f"Unpack the zip and copy the folder `{a['name']}` into `resources`. The folder keeps its name.",
            *(f"Import `{f}` into the database once." for f in a["sql"]),
            *(f"Add the entries for `{f}`: {', '.join(names[:6])}." for f, names in a["adds_to"].items()),
            f"Add `ensure {a['name']}` to server.cfg" + (f", below {', '.join('`ensure ' + n + '`' for n in a['needs'])}." if a["needs"] else "."),
            "Restart the server and look into its console: no red line may name this resource."]


def support(a: dict, contact: str) -> str:
    return "\n".join([f"# Help with {a['title']}", "", f"Write to: {contact}", "", "Send these four things, then an answer needs no questions back:", "",
                      f"1. the version in `fxmanifest.lua` (this is {a['version']}) and the version line of your server (`version` in its console)",
                      "2. the red lines of the server console from the start of the resource on", "3. the red lines of the F8 console of a player",
                      "4. what you did, what happened, and what should have happened", "", "Before that:", "",
                      f"- `restart {a['name']}` in the console, then try again", "- does it happen with the settings the resource came with?",
                      *([f"- are {', '.join('`' + n + '`' for n in a['needs'])} started before it?"] if a["needs"] else []), "",
                      "Never send your server.cfg: it holds the licence key and passwords.", ""])


def store_page(a: dict, store: str, contact: str, proof: dict) -> str:
    """The text of the listing. What the seller has to decide stands in square brackets."""
    has = [f"{n} {k}{'s' if n > 1 else ''}" for k, n in a["streamed"].items()]
    does = [*(f"`/{c}`" for c in a["commands"][:6]), *(f"key {k}: {w}" for w, k in a["keys"].values())]
    out = [f"# {a['title']}", "", a["description"] or "[one sentence: what a player can do with it]", "", "[the picture that shows it best, then two or three sentences from the view of a player]", "",
           "## What you get", "", *(["- " + ", ".join(has)] if has else []), *(["- in the game: " + ", ".join(does)] if does else []),
           *([f"- {len(a['settings'])} settings in {len({s[0] for s in a['settings']})} files"] if a["settings"] else []), *([f"- languages: {', '.join(a['languages'])}"] if a["languages"] else []), "",
           "## What it needs", "", *([f"- `{n}`" for n in a["needs"]] or ["- nothing but the server"]), "- tried on: [FiveM for GTA V Legacy, Enhanced, or both]", "",
           "## What was checked", "", *(f"- {k}: {v}" for k, v in proof.items()), "",
           "## Before you buy", "", "- which files are open and which are protected by escrow: [name them]", f"- support: {contact}", "- updates and refunds: [your rules]", "", "---", "", NOTICE.format(store=store), ""]
    return "\n".join(out)


def steps(a: dict, advice: list[dict], contact: str, licence: bool) -> str:
    return "\n".join([
        f"# Before {a['title']} goes on sale", "", "- [ ] try it in the game once, as a player and with a second one",
        "- [ ] fill the square brackets in STORE.md" + (" and put your contact into SUPPORT.md" if contact.startswith("[") else ""),
        *([] if licence else ["- [ ] choose a licence: `--license personal` writes a short one, `--license <file>` takes yours"]),
        "- [ ] look at every picture in `pictures/`; replace what does not show the thing itself in the game",
        *(f"- [ ] rule of the platform, {r['rule']}: {r['do']} ({r.get('link', '')})" for r in advice), "",
        "## Upload it as an asset (Cfx.re Portal)", "",
        f"1. https://portal.cfx.re, Assets, Created Assets: upload the zip. The server needs `ensure {a['name']}` and the licence key of the account that bought it.",
        "2. Escrow protects .lua, .yft, .ydd and .ydr files. Files in `escrow_ignore` of the manifest stay open: settings, languages, and all maps. Pages (`ui_page`) are not protected: `fivemforge guide escrow`",
        "3. A new version goes to the same asset, so buyers find it where the old one was. Mark it as a release candidate until somebody has tried it",
        "4. Write down what the asset is, with its pictures, in the listing of the Portal too", "",
        "## In the shop", "", "1. STORE.md is the text, `pictures/cover.png` the first picture", "2. Buyers pay through the shop system that Cfx.re names for assets. Money for chances (boxes, spins) is not allowed: `fivemforge check <resource> --policy`",
        "3. The sentence about Rockstar Games at the end of STORE.md stays, and the website of the shop shows an e-mail address", ""])


def _pictures(res: Resource, folder: Path, name: str) -> tuple[list[dict], list[str]]:
    """Pictures of its page and of its models, made by the forge. -> (pictures, why some are missing)"""
    out, notes = [], []
    with tempfile.TemporaryDirectory(prefix="forge-shop-") as td:
        shots: list[tuple[Path, str]] = []
        if res.manifest.first("ui_page"):
            d = _asked(["ui", str(res.path), "--out", f"{td}/ui", "--size", "1920x1080"])
            seen = _moments(sorted(Path(td, "ui").rglob("*.png")))
            shots += [(p, "its page: " + text) for text, p in seen[:6]]
            if not seen:
                notes.append(f"no picture of the page: {d.get('refused') or 'no scenario in tests/ui; `fivemforge ui <resource> --new` writes the first one'}")
        models = [f for f in res.files if f.lower().endswith((".ydr", ".yft")) and not f.lower().endswith("_hi.yft")]
        for i, f in enumerate(sorted(models, key=lambda f: -(res.path / f).stat().st_size)[:4]):
            d = _asked(["asset", "view", str(res.path / f), "--out", f"{td}/m{i}"])
            seen = [Path(p) for p in _files(d, (".png", ".jpg"))] or sorted(Path(td, f"m{i}").rglob("*.png"))
            shots += [(p, f"model {Path(f).stem}") for p in seen[:1]]
            if not seen:
                notes.append(f"no picture of {f}: {d.get('refused') or 'the view gave none'}")
        folder.mkdir(parents=True, exist_ok=True)
        mark = folder / sheet.MARK
        for old in mark.read_text(encoding="utf-8").split() if mark.is_file() else ():      # pictures of an earlier run
            (folder / old).unlink(missing_ok=True)
        for i, (p, text) in enumerate(shots, 1):
            to = folder / f"{i:02d}_{re.sub(r'[^a-z0-9]+', '_', text.lower()).strip('_')[:50]}{p.suffix}"
            shutil.copy2(p, to)
            out.append({"file": str(to), "shows": text})
        mark.write_text("\n".join(Path(s["file"]).name for s in out), encoding="utf-8")
    if not out and not notes:
        notes.append(f"{name} has no page and no model, so nothing of it can be drawn on a PC: take pictures in the game (`fivemforge probe make` or `fivemforge live shot`)")
    return out, notes


def _moments(files: list[Path]) -> list[tuple[str, Path]]:
    """One picture of every moment: no overview sheets, and a moment that a live scenario shows again counts once."""
    out: dict[str, Path] = {}
    for f in files:
        name = re.sub(r"[_-]?\d+x\d+$", "", f.stem)
        if name.startswith("sheet"):
            continue
        scenario, _, moment = name.replace("_", "-").partition("-")
        text = (moment or scenario).replace("-", " ")
        if text not in out or not scenario.startswith("live"):
            out[text] = f
    return list(out.items())


def _files(d: object, ends: tuple) -> list[str]:
    """Every existing file with one of these endings that an answer names."""
    if isinstance(d, dict):
        return [f for v in d.values() for f in _files(v, ends)]
    if isinstance(d, list):
        return [f for v in d for f in _files(v, ends)]
    return [d] if isinstance(d, str) and d.lower().endswith(ends) and Path(d).is_file() else []


COVER = """<!doctype html><html><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0}} body{{width:1280px;height:720px;background:#101418;color:#f3f4f6;font-family:"Segoe UI",system-ui,sans-serif;position:relative;overflow:hidden}}
.shot{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}}
.veil{{position:absolute;inset:auto 0 0 0;height:300px;background:linear-gradient(transparent,rgba(8,10,12,.94) 62%)}}
.words{{position:absolute;left:56px;right:56px;bottom:44px}}
h1{{font-size:60px;line-height:1.05;font-weight:700;letter-spacing:-.01em;text-wrap:balance}} p{{margin-top:14px;font-size:24px;line-height:1.35;color:#cfd5dc;max-width:1050px}}
.bare .words{{bottom:auto;top:250px}} .bare h1{{font-size:88px}}
</style></head><body class="{bare}">{shot}<div class="veil"></div><div class="words"><h1>{title}</h1><p>{text}</p></div></body></html>"""


def _cover(a: dict, folder: Path, shots: list[dict]) -> str | None:
    shot = f'<img class="shot" src="{escape(Path(shots[0]["file"]).name)}">' if shots else ""
    try:
        return str(sheet.picture(COVER.format(bare="" if shot else "bare", shot=shot, title=escape(a["title"]), text=escape(short(re.split(r"(?<=[.!?])\s", a["description"])[0], 130))), folder, folder / "cover.png", 1280, 720))
    except ForgeError:
        return None


def _clip(res: Resource, folder: Path, shots: list[dict]) -> tuple[str | None, str]:
    """A film of its own animation, or a slow move through the pictures. -> (file, what it is or why there is none)"""
    if not COMPONENTS["ffmpeg"].probe()["ready"]:
        return None, "a clip needs ffmpeg: fivemforge setup ffmpeg"
    film = folder / "clip.mp4"
    clip = next((f for f in res.files if f.lower().endswith(".ycd")), None)
    if clip:
        d = _asked(["anim", "preview", str(res.path / clip), "--out", str(film)])
        if film.is_file():
            return str(film), "its animation, drawn on a PC"
        why = d.get("refused", "")
    else:
        why = ""
    if len(shots) < 2:
        return None, why or "a clip needs two pictures or an animation; film it in the game: that sells better than any drawing"
    each, fade, args = 3.0, 0.5, []
    for s in shots[:6]:
        args += ["-loop", "1", "-t", str(each), "-i", s["file"]]
    n = min(len(shots), 6)
    parts = [f"[{i}:v]scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2:color=0x101418,setsar=1,fps=30,format=yuv420p[p{i}]" for i in range(n)]
    last = "p0"
    for i in range(1, n):
        parts.append(f"[{last}][p{i}]xfade=transition=fade:duration={fade}:offset={i * (each - fade):.2f}[x{i}]")
        last = f"x{i}"
    r = subprocess.run([str(which("ffmpeg")), "-y", "-v", "error", *args, "-filter_complex", ";".join(parts), "-map", f"[{last}]", "-c:v", "libx264", "-crf", "20", "-movflags", "+faststart", str(film)],
                       capture_output=True, creationflags=NO_WINDOW)
    if r.returncode or not film.is_file():
        return None, f"ffmpeg made no clip: {short(r.stderr.decode('utf-8', 'replace'), 160)}"
    return str(film), "a slow change between the pictures; a film from the game sells better"


def prove(res: Resource, report) -> tuple[dict, dict]:
    """(what was run, in words, for the listing; the answers behind it)."""
    errors = sum(f["level"] == "error" for f in report.findings)
    warnings = sum(f["level"] == "warning" for f in report.findings)
    out = {"files": f"checked with the rules of FiveM-Forge: {errors} errors, {warnings} warnings"}
    full = {}
    if any(f.endswith("_spec.lua") for f in res.files):
        full["test"] = d = _asked(["test", str(res.path)])
        out["tests"] = f"{d['passed']} tests of its own passed, {d['failed']} failed" if "passed" in d else f"did not run: {d.get('refused')}"
    if any(res.script_files(side) for side in ("server", "client")):
        full["boot"] = d = _asked(["boot", str(res.path), "--drive"])
        told = d.get("says") or d.get("refused") or ("ran without an error" if d.get("ok") else "errors")
        out["started offline"] = f"every event, command and place was used once like a player and once like a cheater: {told}"
    out["in the game"] = "[say who tried it, on which build, and with how many players]"
    return out, full


def _licence(want: str | None, res: Resource, name: str) -> tuple[str | None, str]:
    """(text, where it comes from). The seller decides; without a choice there is none."""
    has = next((f for f in res.files if re.match(r"licen[sc]e", f, re.I)), None)
    if want is None:
        return (read_text(res.path / has), has) if has else (None, "")
    if want.lower() == "personal":
        return LICENCES["personal"].format(name=name), "personal"
    if want.lower() == "mit":
        return ("MIT License\n\nCopyright (c) {year} [your public name]\n\nPermission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation "
                "files (the \"Software\"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, "
                "and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:\n\nThe above copyright notice and this "
                "permission notice shall be included in all copies or substantial portions of the Software.\n\nTHE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, "
                "INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE "
                "FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER "
                "DEALINGS IN THE SOFTWARE.\n").format(year=datetime.date.today().year), "mit"
    file = Path(want)
    if not file.is_file():
        raise ForgeError(f"--license {want}: no such file", "personal, mit, or a file with your own text")
    return read_text(file), str(file)


def build(res: Resource, files: list[str], report, install_facts: dict, dest: Path, *, contact: str | None, store: str | None, licence: str | None, force: bool, pack) -> dict:
    """The whole folder. `pack(extra)` writes the zip with these texts inside."""
    folder = sheet.mine(dest, "STORE.md", force)
    a = about(res, files, report, install_facts)
    contact, store = contact or "[your Discord or e-mail]", store or "[NAME OF YOUR STORE]"
    text, origin = _licence(licence, res, a["title"])
    texts = {"README.md": a["readme"] or readme(a), "INSTALL.md": f"# Install {a['title']}\n\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(install(a), 1)) + "\n", "SUPPORT.md": support(a, contact),
             **({"LICENSE": text} if text else {})}
    have = {f.lower() for f in files}
    packed = pack({f"{res.name}/{k}": v for k, v in texts.items() if k.lower() not in have})
    said, _ = prove(res, report)
    rules = policy.look(res.path, full=False, only=[], pictures_to=None, force=False)
    advice = [{"rule": r["says"], "do": r["do"], "link": r["link"]} for r in rules.get("rules", {}).values()]
    shots, missing = _pictures(res, folder / "pictures", a["title"])
    cover = _cover(a, folder / "pictures", shots)
    clip, about_clip = _clip(res, folder / "pictures", shots)
    for k, v in {**texts, "STORE.md": store_page(a, store, contact, said), "BEFORE-YOU-SELL.md": steps(a, advice, contact, bool(text))}.items():
        sheet.save(folder / k, v)
    parts = [sheet.section("What was run", sheet.table(["what", "result"], [[k, v if not v.startswith("[") else "not written down here"] for k, v in said.items()])),
             sheet.section("Rules of the platform that it touches", sheet.table(["rule", "do", "read it"], [[r["rule"], r["do"], r["link"]] for r in advice]) if advice else sheet.words(["None of the rules the forge knows is touched by what stands in the files."])),
             sheet.section("Findings of the check", sheet.table(["level", "where", "what"], [[f["level"], f"{f['file']}:{f['line']}", f["message"]] for f in report.findings][:60]) if report.findings else sheet.words(["None."])),
             *([sheet.section("Pictures", sheet.shots([("pictures/" + Path(s["file"]).name, s["shows"]) for s in shots]))] if shots else [])]
    sheet.save(folder / "proof.html", sheet.page(f"{a['title']} {a['version']}: what was checked", "Made by FiveM-Forge from the files of this version. What only the game shows is not in here.", parts))
    todo = [f"{f}: {', '.join(sorted(set(re.findall(r'\[[^\]\n]{4,}\](?!\()', (folder / f).read_text(encoding='utf-8')))))}" for f in ("README.md", "STORE.md", "SUPPORT.md", "LICENSE") if (folder / f).is_file()]
    return {"folder": str(folder), **packed, "look_at": [*([cover] if cover else []), *(s["file"] for s in shots)], **({"clip": clip} if clip else {}), "clip_is": about_clip,
            "checked": said, **({"rules": advice} if advice else {}), **({"no_picture": missing} if missing else {}), "licence": origin or "none: choose one with --license personal, mit, or a file",
            "fill_in": [t for t in todo if not t.endswith(": ")], "not_checked": "the game itself; try it there before you sell it",
            "next": f"read {folder / 'BEFORE-YOU-SELL.md'}"}

