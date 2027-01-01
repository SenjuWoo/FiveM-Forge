"""Can a player read it? The letters of a page against what is behind them, measured in pictures, not in colour values of the CSS."""
from __future__ import annotations

import base64
import json
from collections import Counter


def measure(play, shot: str) -> None:
    """Adds what nobody can read to play.findings, over the scene of the scenario and over a bright and a dark street."""
    for scene in dict.fromkeys((play.scene, "street-day.webp", "street-night.webp")):
        play.tab.eval(f"nui.game('{scene}')")
        play.tab.sleep(0.1, play.tick)
        # a text that is just fading in is not what players read
        play.tab.eval(
            "document.getAnimations().forEach(a => { if (a.playState === 'running' && a.playbackRate && a.effect?.getComputedTiming().endTime < 1500)"
            " a.finish() })",
            play.frame,
        )
        faint = weak(play)
        if faint:    # what still loaded between the two pictures counts as a letter: only what is weak twice is a finding
            again = weak(play)
            faint = {k: max(row, again[k], key=lambda x: x[1]["ratio"]) for k, row in faint.items() if k in again}
        for r, c, need in faint.values():
            play.findings.append(
                {
                    "rule": "contrast",
                    "el": r["el"],
                    "text": r["text"],
                    "ratio": c["ratio"],
                    "shot": shot,
                    "at": [round(r[k]) for k in "xywh"],
                    "message": f"contrast {c['ratio']}:1, needs {need}:1"
                    + (" over a dark scene" if "night" in scene else " over a bright scene" if "day" in scene else " over this scene"),
                }
            )
    play.tab.eval(f"nui.game('{play.scene}')")


def weak(play) -> dict:
    """(element, text, which of them) -> (the text, its contrast, what it needs), from a picture with the letters and one without."""
    runs = [{**r, "x": r["x"] + play.corner[0], "y": r["y"] + play.corner[1]} for r in play.ask("runs")]
    shown = base64.b64encode(play.tab.shot()).decode()
    play.ask("bare", True)
    bare = base64.b64encode(play.tab.shot()).decode()
    play.ask("bare", False)
    out, same = {}, Counter()
    for r, c in zip(runs, play.tab.eval(f"contrast({json.dumps(runs)}, '{shown}', '{bare}')", timeout=60)):
        same[r["el"], r["text"]] += 1
        need = 3.0 if r["size"] >= 24 * play.size[1] / 1080 or r["bold"] and r["size"] >= 18.6 * play.size[1] / 1080 else 4.5
        if c["ratio"] < need and not r["disabled"] and c["ink"] >= 8:
            out[r["el"], r["text"], same[r["el"], r["text"]]] = (r, c, need)
    return out
