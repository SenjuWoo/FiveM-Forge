"""Cuts the fonts of the looks and the icon table of the page kit: python tests/build_kit_assets.py fonts|icons <sources>

fonts: <sources> holds the original files named in FONTS; needs `fontTools` and `brotli`. Written are WOFF2 files with the Latin,
       extended Latin and Cyrillic letters, each on its own, so a page loads only what its texts use.
       A font whose licence reserves its name gets a name of its own, as the licence asks.
icons: <sources> is the npm package @tabler/icons (MIT). Written is ui/icons.json: the names of tests/fixtures/ui/icon-names.txt.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORGE = ROOT / "src/fivemforge"
LOOKS = FORGE / "templates/_parts/looks"
RANGES = {
    "latin": "U+0-FF, U+131, U+152-153, U+2BB-2BC, U+2C6, U+2DA, U+2DC, U+304, U+308, U+329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD",
    "latin-ext": "U+100-2BA, U+2BD-2C5, U+2C7-2CC, U+2CE-2D7, U+2DD-2FF, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C0, U+2113, U+2C60-2C7F, U+A720-A7FF",
    "cyrillic": "U+301, U+400-45F, U+490-491, U+4B0-4B1, U+2116",
}
# look: [(file of the original, name of the made file, family, weight in CSS)]
FONTS = {
    "glass": [("inter-{range}-wght-normal.woff2", "inter", "Inter", "100 900")],
    "terminal": [("jetbrains-mono-{range}-wght-normal.woff2", "jetbrains-mono", "JetBrains Mono", "100 800")],
    "noir": [("Gloock-Regular.ttf", "gloock", "Gloock", "400"), ("InstrumentSans-Regular.ttf", "instrument-sans", "Instrument Sans", "400"),
             ("InstrumentSans-Bold.ttf", "instrument-sans-700", "Instrument Sans", "700")],
    "paper": [("YoungSerif-Regular.ttf", "young-serif", "Young Serif", "400"), ("Lora-Regular.ttf", "ledger", "Ledger Text", "400"),
              ("Lora-Bold.ttf", "ledger-700", "Ledger Text", "700"), ("DMMono-Regular.ttf", "dm-mono", "DM Mono", "400")],
    "arcade": [("PixelifySans-Medium.ttf", "pixelify", "Pixelify Sans", "500"), ("Rubik-Regular.ttf", "rubik", "Rubik", "400"),
               ("Rubik-SemiBold.ttf", "rubik-600", "Rubik", "600")],
}
RENAMED = {"Ledger Text"}
# What a roleplay server needs and the set does not have; drawn for the forge in the same manner, strokes on a field of 24.
OWN = {
    "seat-belt": ("M12 3a2.5 2.5 0 1 0 0 5a2.5 2.5 0 0 0 0 -5 M6 21v-5a6 6 0 0 1 12 0v5 M8.5 11.5l8 9", "belt safety car driver buckle"),
    "handcuffs": ("M3 15a4 4 0 1 0 8 0a4 4 0 1 0 -8 0 M13 15a4 4 0 1 0 8 0a4 4 0 1 0 -8 0 M7 11v-2a2 2 0 0 1 2 -2h6a2 2 0 0 1 2 2v2 M10.5 7v-2.5h3v2.5", "cuffs police arrest jail"),
    "siren": ("M6 18v-5a6 6 0 0 1 12 0v5 M4 21h16v-1a2 2 0 0 0 -2 -2h-12a2 2 0 0 0 -2 2z M12 3v1 M4.5 6l.8 .8 M19.5 6l-.8 .8 M12 10a3 3 0 0 0 -3 3", "police emergency alarm light"),
    "knife": ("M4 20l5 -5 M7.5 13.5l10 -10.5c2.5 4 1.5 8.5 -3.5 12.5z", "weapon blade melee"),
    "pistol": ("M3 7h17v4h-8.5l-1 3h-2.5l-1.5 5h-4l1.8 -8h-1.3z M13 11v1.5a1.5 1.5 0 0 1 -1.5 1.5", "gun weapon firearm"),
    "ring": ("M12 9a6 6 0 1 0 .01 0 M9 3h6l2 2.5l-5 3.5l-5 -3.5z", "jewellery diamond wedding"),
    "watch": ("M12 7a5 5 0 1 0 .01 0 M9 7.5l.7 -4.5h4.6l.7 4.5 M9 16.5l.7 4.5h4.6l.7 -4.5 M12 10v2l1.5 1", "clock time jewellery"),
    "glasses": ("M3 13a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0 -7 0 M14 13a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0 -7 0 M10 12.5c1 -1 3 -1 4 0 M3 12l2 -5 M21 12l-2 -5", "clothes eyes"),
    "hat": ("M3 17c5 2.5 13 2.5 18 0 M6 16.5v-6a4 4 0 0 1 4 -4h4a4 4 0 0 1 4 4v6 M6 13c4 1.5 8 1.5 12 0", "cap clothes head"),
}
FEATURES = ["kern", "liga", "calt", "ccmp", "locl", "mark", "mkmk", "tnum", "lnum", "case", "zero"]


def codes(text: str) -> set[int]:
    out = set()
    for a, b in re.findall(r"U\+([0-9A-F]+)(?:-([0-9A-F]+))?", text):
        out |= set(range(int(a, 16), int(b or a, 16) + 1))
    return out


def fonts(sources: Path) -> None:
    from fontTools import subset
    from fontTools.ttLib import TTFont

    for look, rows in FONTS.items():
        dest = LOOKS / look / "files/web/kit/fonts"
        dest.mkdir(parents=True, exist_ok=True)
        for old in dest.iterdir():
            old.unlink()
        (dest / "OFL.txt").write_text(licence(sources, rows), encoding="utf-8", newline="\n")
        for original, name, family, _ in rows:
            for part, span in RANGES.items():
                made = dest / f"{name}-{part}.woff2"
                if "{range}" in original:  # cut already
                    made.write_bytes((sources / original.format(range=part)).read_bytes())
                    continue
                font = TTFont(sources / original)
                have = codes(span) & set(font.getBestCmap())
                if len(have) < 20:
                    continue
                cut = subset.Subsetter(subset.Options(layout_features=FEATURES, hinting=False, name_IDs=["*"], notdef_outline=True))
                cut.populate(unicodes=have)
                cut.subset(font)
                if family in RENAMED:
                    for row in font["name"].names:
                        if row.nameID in (1, 3, 4, 6, 16):
                            row.string = family.replace(" ", "") if row.nameID in (3, 6) else family
                font.flavor = "woff2"
                font.save(made)
        (dest.parent / "fonts.css").write_text(faces(look), encoding="utf-8", newline="\n")
        print(look, sum(f.stat().st_size for f in dest.iterdir()) // 1024, "KB")


def licence(sources: Path, rows: list) -> str:
    """One text for all fonts of a look: whose they are, then the licence they share. <sources> has <Font>-OFL.txt for each."""
    texts = []
    for name in dict.fromkeys(re.split(r"[-.]", original)[0].lower() for original, *_ in rows):
        found = [f for f in sources.glob("*-OFL.txt") if f.name.lower().replace("-ofl.txt", "").replace(" ", "") == {"jetbrains": "jetbrainsmono"}.get(name, name)]
        if len(found) != 1:
            sys.exit(f"no licence text for {name} in {sources}")
        texts.append(found[0].read_text(encoding="utf-8").replace("\r\n", "\n"))
    whose = [t.split("\n\n")[0].strip() for t in texts]
    renamed = "\nCut down to the letters a page needs. Fonts with a reserved name are called after their use: Ledger Text is made from Lora.\n" if any(r[2] in RENAMED for r in rows) else ""
    return "\n".join(whose) + "\n" + renamed + "\n" + texts[0].split("\n\n", 1)[1].strip() + "\n"


def faces(look: str) -> str:
    out = ["/* The fonts of this look. A page loads only the files its letters need; the licences are in fonts/OFL.txt. */"]
    for _, name, family, weight in FONTS[look]:
        for part, span in RANGES.items():
            if (LOOKS / look / f"files/web/kit/fonts/{name}-{part}.woff2").is_file():
                out.append(f'@font-face {{ font-family: "{family}"; font-weight: {weight}; src: url(fonts/{name}-{part}.woff2) format("woff2"); unicode-range: {span}; }}')
    return "\n".join(out) + "\n"


def icons(sources: Path) -> None:
    nodes = json.loads((sources / "tabler-nodes-outline.json").read_text(encoding="utf-8"))
    tags = json.loads((sources / "icons.json").read_text(encoding="utf-8")) if (sources / "icons.json").is_file() else {}
    version = json.loads((sources / "package.json").read_text(encoding="utf-8"))["version"]
    rows, lost = [], []
    for name, (path, words) in OWN.items():
        rows.append(f"{json.dumps(name)}: {json.dumps([path, words])}")
    for name in sorted(set((ROOT / "tests/fixtures/ui/icon-names.txt").read_text(encoding="utf-8").split())):
        if name not in nodes or any(tag != "path" for tag, _ in nodes[name]):
            lost.append(name)
            continue
        path = " ".join(attrs["d"] for _, attrs in nodes[name])
        words = " ".join(str(t) for t in ((tags.get(name) or {}).get("tags") or [])[:8])
        rows.append(f"{json.dumps(name)}: {json.dumps([path, words], ensure_ascii=False)}")
    head = f'"source": "https://github.com/tabler/tabler-icons", "version": "{version}", "licence": "MIT, Copyright (c) 2020-2026 Paweł Kuna"'
    (FORGE / "ui/icons.json").write_text("{" + head + ', "icons": {\n' + ",\n".join(sorted(rows)) + "\n}}\n", encoding="utf-8", newline="\n")
    print(len(rows), "icons, not in the package:", " ".join(lost) or "none")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("fonts", "icons"):
        sys.exit(__doc__)
    {"fonts": fonts, "icons": icons}[sys.argv[1]](Path(sys.argv[2]))
