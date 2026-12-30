"""One page for a report: plain HTML in one file, light and dark, with charts drawn as SVG and a table under every chart.

    page("Economy", [tiles([...]), lines("Money", ...), bars("Pay", ...), table([...], rows)])
"""
from __future__ import annotations

import html
import json
import mimetypes
from pathlib import Path
from urllib.parse import unquote

from .util import ForgeError

COLOURS = 3                                 # more lines than this on one chart cannot be told apart by everybody
CSS = """
:root{color-scheme:light;--page:#f6f6f4;--card:#fff;--ink:#191919;--soft:#666;--line:#e4e4e0;--c1:#257de0;--c2:#f47230;--c3:#00b894;--bad:#c5221f;--good:#0a7d24}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--page:#111;--card:#191919;--ink:#efefef;--soft:#9c9c9c;--line:#2f2f2f;--c1:#338ced;--c2:#e76624;--c3:#00a888;--bad:#ff8a80;--good:#6bd685}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 system-ui,"Segoe UI",sans-serif}
main{max-width:1040px;margin:0 auto;padding:32px 20px 64px}h1{font-size:26px;margin:0 0 4px}h2{font-size:17px;margin:0 0 12px}p{margin:0 0 10px;max-width:75ch}
.sub,.soft{color:var(--soft)}section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px 20px;margin-top:16px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-top:20px}.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.tile b{display:block;font-size:24px;font-weight:600;line-height:1.25}.tile span{color:var(--soft);font-size:13px}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px}th{text-align:left;color:var(--soft);font-weight:500}th,td{padding:6px 12px 6px 0;border-bottom:1px solid var(--line);vertical-align:top}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}td code{font-size:12.5px;overflow-wrap:anywhere}details{margin-top:10px}summary{cursor:pointer;color:var(--soft);font-size:13px}
svg{display:block;width:100%;height:auto;overflow:visible}svg text{fill:var(--soft);font:12px system-ui,"Segoe UI",sans-serif}svg .v{fill:var(--ink)}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:13px;color:var(--soft);margin-bottom:6px}.legend i{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
.plot{position:relative}.tip{position:absolute;pointer-events:none;background:var(--card);border:1px solid var(--line);border-radius:6px;padding:6px 9px;font-size:12.5px;box-shadow:0 2px 8px #0003;white-space:nowrap;display:none}
.shots{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:12px}.shots figure{margin:0}.shots img{width:100%;border-radius:6px;display:block}.shots figcaption{font-size:13px;color:var(--soft);margin-top:4px}
.good{color:var(--good)}.bad{color:var(--bad)}ul{margin:0;padding-left:20px}li{margin:3px 0}
"""
HOVER = """
for (const plot of document.querySelectorAll('[data-lines]')) {
  const d = JSON.parse(plot.dataset.lines), svg = plot.querySelector('svg'), tip = plot.querySelector('.tip'), rule = plot.querySelector('.rule');
  const hide = () => { tip.style.display = 'none'; rule.style.opacity = 0; };
  svg.addEventListener('pointerleave', hide);
  svg.addEventListener('pointermove', e => {
    const box = svg.getBoundingClientRect(), k = box.width / d.w, at = (e.clientX - box.left) / k;
    const i = Math.max(0, Math.min(d.x.length - 1, Math.round((at - d.left) / (d.right - d.left) * (d.x.length - 1))));
    const x = d.left + (d.right - d.left) * (d.x.length > 1 ? i / (d.x.length - 1) : 0);
    rule.setAttribute('x1', x); rule.setAttribute('x2', x); rule.style.opacity = 1;
    tip.textContent = ''; const head = document.createElement('b'); head.textContent = d.label + ' ' + d.x[i]; tip.append(head);
    d.rows.forEach((r, n) => { const line = document.createElement('div'), dot = document.createElement('i');
      dot.style.cssText = `display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;background:var(--c${n + 1})`;
      line.append(dot, r.name + ': ' + Number(r.y[i]).toLocaleString('en-US') + d.unit); tip.append(line); });
    tip.style.display = 'block'; const px = x * k; tip.style.top = '8px';
    tip.style.left = (px > box.width / 2 ? px - tip.offsetWidth - 12 : px + 12) + 'px';
  });
}
"""


def esc(x) -> str:
    return html.escape(str(x), quote=True)


def number(v) -> str:
    return f"{v:,}" if isinstance(v, int) else f"{v:,.1f}" if isinstance(v, float) else esc("" if v is None else v)


def compact(v: float) -> str:
    for size, name in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if abs(v) >= size:
            return f"{v / size:.3g}{name}"
    return f"{v:.3g}"


def tiles(rows: list[tuple]) -> str:
    """(number, what it is) in big letters."""
    return '<div class="tiles">' + "".join(f'<div class="tile"><b>{esc(v)}</b><span>{esc(name)}</span></div>' for v, name in rows) + "</div>"


def table(head: list[str], rows: list[list], most: int = 400) -> str:
    if not rows:
        return ""
    nums = [all(isinstance(r[i], (int, float)) or r[i] is None for r in rows) for i in range(len(head))]
    cls = [' class="n"' if n else "" for n in nums]
    out = "".join(f"<th{c}>{esc(h)}</th>" for h, c in zip(head, cls))
    body = "".join("<tr>" + "".join(f"<td{c}>{number(v)}</td>" for v, c in zip(r, cls)) + "</tr>" for r in rows[:most])
    more = f'<p class="soft">and {len(rows) - most} more</p>' if len(rows) > most else ""
    return f'<div class="scroll"><table><thead><tr>{out}</tr></thead><tbody>{body}</tbody></table></div>{more}'


def section(title: str, *parts: str) -> str:
    return f"<section><h2>{esc(title)}</h2>{''.join(parts)}</section>"


def words(rows: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{esc(r)}</li>" for r in rows) + "</ul>"


def _steps(top: float) -> list[float]:
    """0 and up to five round numbers up to `top`."""
    if top <= 0:
        return [0, 1]
    raw = top / 4
    size = 10 ** len(str(int(raw))) / 10 if raw >= 1 else 1
    step = next(size * k for k in (1, 2, 2.5, 5, 10) if size * k >= raw)
    return [step * i for i in range(int(top / step + 0.999) + 1)]


def lines(title: str, note: str, label: str, x: list, rows: list[tuple[str, list]], unit: str = "") -> str:
    """Up to three lines over the same axis, with a rule and a box that follow the pointer, and the numbers in a table below."""
    rows = rows[:COLOURS]
    w, h, left, right, up, down = 980, 300, 56, 860, 12, 268
    marks = _steps(max((max(y) for _, y in rows if y), default=1))
    top = marks[-1]
    px = [left + (right - left) * (i / (len(x) - 1) if len(x) > 1 else 0) for i in range(len(x))]
    grid = "".join(f'<line x1="{left}" x2="{right}" y1="{(y := down - (down - up) * m / top):.1f}" y2="{y:.1f}" stroke="var(--line)"/><text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end">{compact(m)}{esc(unit)}</text>' for m in marks)
    every = max(1, len(x) // 6)
    grid += "".join(f'<text x="{px[i]:.1f}" y="{down + 20}" text-anchor="middle">{esc(x[i])}</text>' for i in range(0, len(x), every))
    ends, used = "", []
    for n, (name, y) in enumerate(sorted(enumerate(rows), key=lambda r: -r[1][1][-1])):
        at = down - (down - up) * y[1][-1] / top
        at = max(at, used[-1] + 15) if used else at
        used.append(at)
        ends += f'<text class="v" x="{right + 10}" y="{at + 4:.1f}">{esc(y[0])}</text>'
    paths = "".join(f'<polyline fill="none" stroke="var(--c{n + 1})" stroke-width="2" stroke-linejoin="round" points="{" ".join(f"{a:.1f},{down - (down - up) * v / top:.1f}" for a, v in zip(px, y))}"/>'
                    for n, (_, y) in enumerate(rows))
    data = esc(json.dumps({"w": w, "left": left, "right": right, "x": x, "label": label, "unit": unit, "rows": [{"name": n, "y": y} for n, y in rows]}))
    legend = '<div class="legend">' + "".join(f'<span><i style="background:var(--c{n + 1})"></i>{esc(name)}</span>' for n, (name, _) in enumerate(rows)) + "</div>" if len(rows) > 1 else ""
    chart = (f'<div class="plot" data-lines="{data}"><svg viewBox="0 0 {w} {h}" role="img" aria-label="{esc(title)}">{grid}{paths}{ends}'
             f'<line class="rule" y1="{up}" y2="{down}" stroke="var(--soft)" style="opacity:0"/></svg><div class="tip"></div></div>')
    step = max(1, len(x) // 30)
    numbers = table([label, *(n for n, _ in rows)], [[x[i], *(y[i] for _, y in rows)] for i in range(0, len(x), step)])
    return section(title, f"<p class='soft'>{esc(note)}</p>", legend, chart, f"<details><summary>the numbers</summary>{numbers}</details>")


def bars(title: str, note: str, rows: list[tuple[str, float, float, str]], unit: str = "", most: int = 25) -> str:
    """(name, from, to, text): a bar from the lowest to the highest, or from 0 when `from` is 0."""
    shown = rows[:most]
    top = max((r[2] for r in shown), default=1) or 1
    w, step, left, right = 980, 26, 210, 800
    out = ""
    for i, (name, low, high, text) in enumerate(shown):
        y, a, b = i * step + 6, left + (right - left) * low / top, left + (right - left) * high / top
        name = name if len(name) < 28 else name[:26] + "…"
        out += (f'<g><title>{esc(name)}: {esc(text)}{esc(unit)}</title><rect x="0" y="{y - 4}" width="{w}" height="{step}" fill="transparent"/>'
                f'<text class="v" x="{left - 12}" y="{y + 11}" text-anchor="end">{esc(name)}</text><rect x="{a:.1f}" y="{y}" width="{max(3, b - a):.1f}" height="14" rx="4" fill="var(--c1)"/>'
                f'<text x="{max(b, a + 3) + 8:.1f}" y="{y + 11}">{esc(text)}{esc(unit)}</text></g>')
    more = f'<p class="soft">and {len(rows) - most} more</p>' if len(rows) > most else ""
    return section(title, f"<p class='soft'>{esc(note)}</p>", f'<svg viewBox="0 0 {w} {len(shown) * step + 4}" role="img" aria-label="{esc(title)}">{out}</svg>', more) if shown else ""


def shots(rows: list[tuple[str, str]]) -> str:
    """(picture, relative to the page, and what is on it)."""
    return '<div class="shots">' + "".join(f'<figure><img src="{esc(src)}" alt="{esc(text)}" loading="lazy"><figcaption>{esc(text)}</figcaption></figure>' for src, text in rows) + "</div>"


def page(title: str, sub: str, parts: list[str]) -> str:
    return (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)}</title><style>{CSS}</style></head>'
            f'<body><main><h1>{esc(title)}</h1><p class="sub">{esc(sub)}</p>{"".join(parts)}</main><script>{HOVER}</script></body></html>\n')


MARK = ".sheets"                             # the names of the files this module wrote into a folder


def mine(folder, name: str, force: bool = False) -> Path:
    """The folder for a page; refused before the work when a file of that name is somebody else's."""
    folder = Path(folder)
    listed = (folder / MARK).read_text(encoding="utf-8").split("\n") if (folder / MARK).is_file() else []
    if (folder / name).exists() and name not in listed and not force:
        raise ForgeError(f"{folder / name} is there and was not made by this command", "another --out, or --force")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def save(path: Path, text: str) -> str:
    path.write_text(text, encoding="utf-8", newline="\n")
    mark = path.with_name(MARK)
    had = mark.read_text(encoding="utf-8").split("\n") if mark.is_file() else []
    mark.write_text("\n".join(sorted({*had, path.name} - {""})), encoding="utf-8", newline="\n")
    return str(path)


def picture(text: str, folder: Path, out: Path, width: int = 1080, height: int | None = None, dark: bool = False, scale: float = 1) -> Path:
    """A page as a picture; what it names (pictures beside it) is read from `folder`. Without a height the whole page."""
    from . import uishot

    here = "http://page.local/"

    def answer(request: dict):
        name = unquote(request["url"].removeprefix(here).partition("?")[0])
        if not name:
            return uishot.Reply(200, text.encode(), "text/html; charset=utf-8")
        file = (folder / name).resolve()
        if folder.resolve() not in file.parents or not file.is_file():
            return uishot.Reply(404)
        return uishot.Reply(200, file.read_bytes(), mimetypes.guess_type(file.name)[0] or "application/octet-stream")

    with uishot.start() as browser:
        tab = browser.tab(width, height or 800, answer)
        tab.call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})
        tab.goto(here)
        if height is None:
            for lazy in ("document.querySelectorAll('img').forEach(i => i.loading = 'eager')", "Promise.all([...document.images].map(i => i.decode().catch(() => 0))).then(() => 1)"):
                tab.eval(lazy)
            height = min(12000, int(tab.eval("document.documentElement.scrollHeight")))
        tab.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": scale, "mobile": False})
        tab.sleep(0.3)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(tab.shot())
    return out
