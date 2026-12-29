"""What stands around a page while `fivemforge ui` looks at it: the picture of the game behind it, and the phone an app runs in.

An app of a phone is a page inside the page of the phone. There FiveM's functions are missing, the box is small, and every phone hands
messages on in its own way; `ui --host` shows an app in that place.
"""

from __future__ import annotations

import html
import json
import shutil
from pathlib import Path

from .util import PKG, ForgeError

UI = PKG / "ui"
SCENES = {"street-day": "a bright street at noon", "street-night": "the same street at night", "beach": "white sand and sky, the brightest there is", "studio": "a quiet grey room"}
NPWD_APP = "dist/web/app.js"  # npwd shows no page: it runs this file and takes a React component from window.__npwd_ext_<id>
PICTURES = (".png", ".jpg", ".jpeg", ".webp")

# name: (the resource of the phone, what it is called, width and height of the app at 1080p, script in the page of the app, script in the page of the phone)
HOSTS = {
    "lb": ("lb-phone", "LB Phone", 372, 806, "", "app.contentWindow.postMessage('componentsLoaded', '*');"),
    "gks": ("gksphone", "GKS Phone", 362, 784, "window.gksphone = { version: 2 };", ""),
    "qs": ("qs-smartphone", "Quasar Smartphone", 366, 792, "", ""),
    "yseries": ("yseries", "YSeries", 370, 800, "", ""),
    "17mov": ("17mov_Phone", "17Movement Phone", 370, 802, "", ""),
    "npwd": ("npwd", "NPWD", 370, 800, "", ""),
    "frame": ("some_phone", "any phone", 360, 780, "", ""),
}


def scene(asked: str | None) -> tuple[str, bytes | None]:
    """File name below nui-game-internal/ui/ and, for a picture of the person, its bytes."""
    if not asked:
        return "street-day.webp", None
    if asked in SCENES:
        return f"{asked}.webp", None
    p = Path(asked)
    if not p.is_file() or p.suffix.lower() not in PICTURES:
        raise ForgeError(f"no scene {asked!r}", f"scenes: {', '.join(SCENES)}; or your own screenshot of the game as {', '.join(PICTURES)}")
    return f"own{p.suffix.lower()}", p.read_bytes()


def host_page(host: str, name: str, url: str) -> str:
    """The page of the phone, with the app in it."""
    _, title, width, height, _, after = HOSTS[host]
    frame = f"""<iframe name={json.dumps(name)} src={json.dumps(url)} sandbox="allow-forms allow-scripts allow-same-origin" allow="autoplay"></iframe>"""
    if host == "npwd":  # as that phone does it, with just enough of React for a component that is one element
        frame = f"""<script>
window.__npwd_React = {{ createElement(type, {{ style, className, ...rest }} = {{}}) {{
  const made = Object.assign(document.createElement(type), rest, {{ name: {json.dumps(name)}, className: className ?? '' }});
  Object.assign(made.style, style);
  return made;
}} }};
</script><script src={json.dumps("/".join(url.split("/")[:3]) + "/" + NPWD_APP)}></script><script>
document.querySelector('.screen').append(window[Object.keys(window).find(key => key.startsWith('__npwd_ext_'))].default());
</script>"""
    return f"""<!doctype html><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>
html, body {{ margin: 0; height: 100%; overflow: hidden }}
.body {{ position: absolute; right: 6vh; bottom: 5vh; width: {width / 10.8:.2f}vh; height: {height / 10.8:.2f}vh; padding: 1.1vh; border-radius: 5.4vh; background: #060607; box-shadow: 0 0 0 .2vh #5b5e64, 0 0 0 .45vh #1b1c1f, 0 3vh 8vh rgb(0 0 0 / .5) }}
.screen {{ width: 100%; height: 100%; border-radius: 4.4vh; overflow: hidden; background: #fff }}
iframe {{ display: block; width: 100%; height: 100%; border: 0 }}
</style>
<div class="body"><div class="screen">{frame}</div></div>
<script>
const app = document.querySelector('iframe');
addEventListener('message', e => {{
  if (e.data?.toApp !== undefined) app.contentWindow.postMessage(e.data.toApp, '*');
  if (e.data?.focusApp) app.contentWindow.focus();
}});
app.addEventListener('load', () => {{ {after} }});
</script>"""


def app_script(host: str | None) -> str:
    return HOSTS[host][4] if host else ""


def looks() -> list[str]:
    return sorted(p.name for p in (PKG / "templates/_parts/looks").iterdir() if p.is_dir())


def look_file(look: str, rel: str) -> Path | None:
    """The file another look has in the place of `rel`, a path of a page made with the kit."""
    if "/kit/" not in "/" + rel:
        return None
    f = PKG / "templates/_parts/looks" / look / "files/web/kit" / ("/" + rel).rsplit("/kit/", 1)[1]
    return f if f.is_file() else None


def wear(look: str, page: Path) -> dict:
    """Gives a finished page another look: the files that make the look are exchanged, nothing else."""
    kit = next((p.parent for p in sorted(page.rglob("kit/look.css")) if "node_modules" not in p.parts), None)
    if kit is None:
        raise ForgeError(f"{page.name} has no kit/look.css, so its look is written into its own style sheet", f"only pages the forge made can change their look: fivemforge new page <name> --look {look}")
    if look not in looks():
        raise ForgeError(f"no look {look!r}", f"looks: {', '.join(looks())}", next="fivemforge guide ui-looks")
    source = PKG / "templates/_parts/looks" / look / "files/web/kit"
    shutil.rmtree(kit / "fonts", ignore_errors=True)
    written = []
    for f in sorted(source.rglob("*")):
        to = kit / f.relative_to(source)
        if f.is_file() and (f.name not in ("hud.css", "loading.css") or to.is_file()):  # these two belong to pages of one kind
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(f.read_bytes())
            written.append(to.relative_to(page).as_posix())
    return {"look": look, "wrote": written}
