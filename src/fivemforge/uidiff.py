"""Compare only full-size scenario shots, in an isolated tab of the same Chromium."""

from __future__ import annotations

import base64
import json
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from . import pictures, uishot
from .util import ForgeError, write_bytes

SHOT = re.compile(r"[\w-]+-[\w-]+-\d+x\d+\.png")
TOLERANCE = 8


def prepare(a, out: Path) -> Baseline | None:
    if a.baseline is None:
        if a.max_change is not None:
            raise ForgeError("--max-change needs --baseline", "give the previous --out folder with --baseline")
        return None
    if a.max_change is not None and not 0 <= a.max_change <= 100:
        raise ForgeError("--max-change is a percentage", "use a finite value from 0 to 100")
    if a.new:
        raise ForgeError("--new does not take screenshots", "run the scenario without --new to compare it")
    if a.limit < 0:
        raise ForgeError("--limit cannot be negative", "give a non-negative row count")
    root, out = Path(a.baseline).resolve(), out.resolve()
    if not a.baseline or not root.is_dir():
        raise ForgeError(f"--baseline is not a folder: {root}", "give a previous ui --out folder")
    if root.is_relative_to(out) or out.is_relative_to(root) or (a.record and Path(a.record).resolve().is_relative_to(root)):
        raise ForgeError("--baseline overlaps an output", "keep --baseline, --out and the recording separate, even with --force")
    if out.exists() and not out.is_dir():
        raise ForgeError(f"--out is not a folder: {out}", "use a separate output folder")
    files = {p.name for p in root.glob("*.png") if SHOT.fullmatch(p.name) and not p.name.startswith("sheet-") and p.is_file()}
    if not files:
        raise ForgeError("no screenshots in --baseline", "use a previous ui --out folder with scenario-shot-WxH.png files")
    for name in sorted(files):
        with (root / name).open("rb") as f:
            head = f.read(33)
        if len(head) != 33 or not head.startswith(pictures.HEAD + b"\x00\x00\x00\rIHDR"):
            raise ForgeError(f"invalid baseline PNG: {name}", "capture the baseline again")
        w, h = struct.unpack(">II", head[16:24])
        if not (0 < w <= 7680 and 0 < h <= 4320):
            raise ForgeError(f"invalid baseline dimensions for {name}", "use a ui screenshot up to 7680x4320")
    return Baseline(root, files, a.max_change)


def _pairs(old: set[str], new: set[str]):
    """An unambiguous resolution replacement belongs to the same scenario and shot."""
    for name in sorted(old & new):
        yield name, name
    left, right = old - new, new - old
    groups = {}
    for index, names in enumerate((left, right)):
        for name in sorted(names):
            groups.setdefault(name.rsplit("-", 1)[0], ([], []))[index].append(name)
    for before, after in groups.values():
        if len(before) == len(after) == 1:
            yield before[0], after[0]
        else:
            for name in before:
                yield name, None
            for name in after:
                yield None, name


@dataclass
class Baseline:
    root: Path
    files: set[str]
    maximum: float | None

    def compare(self, browser, out, captured, force):
        rows = []
        for old, new in _pairs(self.files, captured):
            if not old or not new:
                rows.append({"file": old or new, "status": "missing_current" if old else "missing_baseline"})
                continue
            row = _measure(browser, self.root / old, out / new, force)
            if old != new:
                row["baseline_file"] = old
                row["status"] = "resized"
            rows.append(row)
        for r in rows:
            r["failed"] = self.maximum is not None and (
                r["status"] not in ("same", "changed") or r["changed_percent"] > self.maximum
            )
        rows.sort(key=lambda r: (not r["failed"], r["status"] == "same", -r.get("changed_percent", 101), r["file"]))
        counts = {key: sum(r["status"] == key for r in rows) for key in ("same", "changed", "resized", "missing_baseline", "missing_current")}
        return {
            "ok": not any(r["failed"] for r in rows),
            "pairs": counts["same"] + counts["changed"] + counts["resized"],
            **counts,
            "max_change": self.maximum,
            "tolerance": TOLERANCE,
            "rows": rows,
            "check": "Open .diff.png in folder. Red marks changes. For missing shots check scenario names and --size.",
        }


def compact(report, limit):
    """Keep failures first and leave the complete comparison available with --limit."""
    comparison = report["comparison"]
    for obj, key in ((comparison, "rows"), (report, "scenarios"), (report, "look_at")):
        if len(obj[key]) > limit:
            obj[key + "_total"] = len(obj[key])
            obj[key] = obj[key][:limit]
    if limit == 20:
        lists = [(report, "scenarios"), (report, "look_at"), (report, "findings"), (comparison, "rows")]
        while len(json.dumps(report, ensure_ascii=False).encode()) > 7600:
            obj, key = max(lists, key=lambda pair: len(json.dumps(pair[0][pair[1]])))
            if not obj[key]:
                break
            obj.setdefault(key + "_total", len(obj[key]))
            obj[key].pop()
    if any(k.endswith("_total") for obj in (report, comparison) for k in obj):
        report["more"] = "increase --limit above 20 to see more rows"


def _measure(browser, old, new, force):
    def answer(request):
        name = request["url"].rsplit("/", 1)[-1]
        if name in ("old", "new"):
            return uishot.Reply(200, (old if name == "old" else new).read_bytes(), "image/png")
        return uishot.Reply(200, b"<!doctype html>", "text/html")

    tab = browser.tab(640, 360, answer)
    try:
        tab.goto("https://nui-game-internal/compare")
        result = tab.eval(f"({_COMPARE})({TOLERANCE})")
    except RuntimeError as e:
        raise ForgeError(f"cannot compare {old.name}: {e}", "capture the baseline again", next="fivemforge guide ui") from e
    finally:
        tab.close()
    data = result.pop("image")
    if data:
        diff = pictures.claim(new.with_suffix(".diff.png"), force)
        write_bytes(diff, pictures.signed(base64.b64decode(data)))
        result["diff"] = diff.name
    return {"file": new.name, **result}


_COMPARE = """
async tolerance => {
  const load = async src => {
    const img = new Image();
    img.src = src;
    await img.decode();
    return img;
  };
  const [a, b] = await Promise.all([load('old'), load('new')]);
  const canvas = document.createElement('canvas');
  const w = canvas.width = Math.max(a.width, b.width), h = canvas.height = Math.max(a.height, b.height);
  const ctx = canvas.getContext('2d', {willReadFrequently: true});
  const pixels = img => {
    ctx.clearRect(0, 0, w, h);
    ctx.drawImage(img, 0, 0);
    return ctx.getImageData(0, 0, w, h);
  };
  const old = pixels(a).data, frame = pixels(b), now = frame.data;
  const resized = a.width !== b.width || a.height !== b.height;
  let left = w, top = h, right = 0, bottom = 0, count = 0;
  for (let y = 0, i = 0; y < h; y++) {
    for (let x = 0; x < w; x++, i += 4) {
      let changed = resized && (x < a.width && y < a.height) !== (x < b.width && y < b.height);
      for (let k = i; k < i + 4; k++) if (Math.abs(old[k] - now[k]) > tolerance) changed = true;
      if (changed) {
        count++;
        left = Math.min(left, x); top = Math.min(top, y);
        right = Math.max(right, x + 1); bottom = Math.max(bottom, y + 1);
      }
      const gray = 24 + (now[i] + now[i+1] + now[i+2]) / 6;
      now[i] = changed ? 255 : gray; now[i+1] = changed ? 35 : gray;
      now[i+2] = changed ? 62 : gray; now[i+3] = 255;
    }
  }
  if (count) ctx.putImageData(frame, 0, 0);
  return {
    status: resized ? 'resized' : count ? 'changed' : 'same',
    ...(resized ? {before: [a.width, a.height], after: [b.width, b.height]} : {}),
    changed_pixels: count, changed_percent: count * 100 / (w * h),
    bbox: count ? [left, top, right, bottom] : null,
    image: count ? canvas.toDataURL().split(',')[1] : null
  };
}
"""
