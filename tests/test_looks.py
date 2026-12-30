"""The seven looks of the page kit: every colour can be read, every look fits every page, and a finished page can change it."""

import json
import re
import sys
import unittest

from support import ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import scaffold, uihost, uiicons

PARTS = scaffold.TEMPLATES / "_parts"
KIT = PARTS / "kit/files/web/kit"
LOOKS = uihost.looks()
SMALL = ("--size", "1280x720")
# (letters, what they stand on): text of the size of a sentence needs 4.5
READ = [("text", "bg"), ("text", "up"), ("text", "up2"), ("text", "solid"), ("muted", "bg"), ("muted", "up"), ("on-accent", "accent"), ("on-accent", "accent-up"),
        ("on-danger", "danger"), ("good", "bg"), ("bad", "bg"), ("warn", "bg"), ("good", "good-bg"), ("bad", "bad-bg"), ("warn", "warn-bg"), ("text", "plate"), ("muted", "plate")]


def css(look: str, name: str = "look.css") -> str:
    return re.sub(r"/\*.*?\*/", "", (PARTS / "looks" / look / "files/web/kit" / name).read_text(encoding="utf-8"), flags=re.S)


def tokens(look: str) -> dict[str, str]:
    return {k: v.strip() for k, v in re.findall(r"--([\w-]+):\s*([^;]+);", css(look)[: css(look).index("}")])}


def colour(value: str) -> tuple[float, float, float, float]:
    if value.startswith("#"):
        digits = value[1:] if len(value) == 7 else "".join(c * 2 for c in value[1:])
        return (*(int(digits[i : i + 2], 16) for i in (0, 2, 4)), 1.0)
    r, g, b, a = re.fullmatch(r"rgb\((\d+) (\d+) (\d+)(?: / ([\d.]+))?\)", value).groups()
    return float(r), float(g), float(b), float(a or 1)


def over(top: tuple, below: tuple) -> tuple:
    return (*(t * top[3] + b * (1 - top[3]) for t, b in zip(top[:3], below[:3])), 1.0)


def light(c: tuple) -> float:
    r, g, b = ((v / 255 / 12.92) if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: tuple, b: tuple) -> float:
    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class Looks(Temp):
    def test_every_colour_can_be_read(self):
        """Also where the game shines through: over a snow field and over a night."""
        wrong = []
        for look in LOOKS:
            t = tokens(look)
            for letters, ground in READ:
                for name, game in (("white", (255, 255, 255, 1.0)), ("black", (0, 0, 0, 1.0))):
                    base = game if ground in ("bg", "solid", "plate") else over(colour(t["bg"]), game)
                    under = over(colour(t[ground]), base)
                    ratio = contrast(over(colour(t.get(letters, "#fff")), under), under)
                    if ratio < 4.5:
                        wrong.append(f"{look}: {letters} on {ground} over {name}: {ratio:.2f}")
        self.assertEqual(wrong, [])

    def test_a_look_says_all_the_kit_asks_for(self):
        text = re.sub(r"/\*.*?\*/", "", (KIT / "kit.css").read_text(encoding="utf-8"), flags=re.S)
        own = set(re.findall(r"--([\w-]+):", text))
        needed = set(re.findall(r"var\(--([\w-]+)\)", text)) - own - {"hue"}  # a face gets its colour from its script
        for look in LOOKS:
            self.assertEqual(needed - set(tokens(look)), set(), look)

    def test_looks_differ_in_more_than_colours(self):
        def shape(look):
            return tuple(tokens(look).get(k) for k in ("display", "r2", "head", "edge", "h1", "case", "btn"))
        def rules(look):
            return css(look)[css(look).index("}") + 1 :].strip()
        self.assertEqual(len({shape(x) for x in LOOKS}), 7)
        self.assertEqual(len({rules(x) for x in LOOKS}), 7)
        self.assertTrue(all(len(rules(x)) > 100 for x in LOOKS))
        for name in ("hud.css", "loading.css"):
            self.assertEqual(len({css(x, name) for x in LOOKS}), 7, name)

    def test_fonts_are_there(self):
        for look in LOOKS:
            folder = PARTS / "looks" / look / "files/web/kit"
            named = set(re.findall(r"url\([\"']?(?:\./)?fonts/([\w.-]+)", (folder / "fonts.css").read_text(encoding="utf-8")))
            self.assertEqual(named, {f.name for f in (folder / "fonts").glob("*.woff2")}, look)
            self.assertTrue((folder / "fonts/OFL.txt").is_file(), look)

    def test_what_chromium_103_does_not_know_is_not_used(self):
        new = re.compile(r":has\(|color-mix\(|@container|linear\(\s*\d|^\s*(?:translate|rotate|scale):|&:|@layer\s+\w+\s*\{[^}]*&", re.M)
        for f in [*PARTS.glob("kit/files/web/kit/*.css"), *PARTS.glob("looks/*/files/web/kit/*.css"), *scaffold.TEMPLATES.glob("*/files/web/*.css")]:
            self.assertIsNone(new.search(re.sub(r"/\*.*?\*/", "", f.read_text(encoding="utf-8"), flags=re.S)), f)

    def test_a_finished_page_changes_its_look(self):
        run("new", "page", "shop", "--in", self.dir, "--set", "kind=shop", "--look", "paper", code=0)
        page = self.dir / "shop"
        before = {f.relative_to(page).as_posix(): f.read_bytes() for f in page.rglob("*") if f.is_file()}
        r = run("ui", "wear", "arcade", "--into", page, code=0)
        self.assertEqual(r["look"], "arcade")
        after = {f.relative_to(page).as_posix(): f.read_bytes() for f in page.rglob("*") if f.is_file()}
        self.assertEqual({f for f in before | after if before.get(f) != after.get(f) and "/fonts" not in f}, {"web/kit/look.css"})
        self.assertNotIn("web/kit/hud.css", after)
        self.assertEqual((page / "web/kit/look.css").read_bytes(), (PARTS / "looks/arcade/files/web/kit/look.css").read_bytes())
        self.assertIn("no look 'neon'", run("ui", "wear", "neon", "--into", page, code=2)["error"])
        run("new", "hud", "bars", "--in", self.dir, code=0)
        self.assertIn("web/kit/hud.css", run("ui", "wear", "noir", "--into", self.dir / "bars", code=0)["wrote"])
        self.resource("old", {"web/index.html": "<p>x</p>"}, "ui_page 'web/index.html'")
        self.assertIn("no kit/look.css", run("ui", "wear", "noir", "--into", self.dir / "old", code=2)["error"])
        self.resource("plain", {"client.lua": ""})
        self.assertIn("no folder web", run("ui", "map", "--into", self.dir / "plain", code=2)["error"])


class Icons(Temp):
    def test_words_of_people_find_icons(self):
        for word, icon in (("money", "cash"), ("polizei", "shield-star"), ("coche", "car"), ("fuel", "gas-station"), ("heart", "heart")):
            self.assertIn(icon, run("ui", "icons", word, code=0)["icons"], word)
        self.assertIn("closest names", run("ui", "icons", "qqzzy", code=1)["fix"])

    def test_a_page_gets_the_icons_its_files_name(self):
        text = uiicons.used({"web/a.js": b'icon("heart"); h("div", { icon: "nonsense-name" })', "config/shared.lua": b"icon = 'car',\nname = 'fish',"})
        self.assertIn('"heart": "M', text)
        self.assertIn('"car": "M', text)
        self.assertNotIn("nonsense", text)
        self.assertNotIn('"fish"', text)

    def test_icons_are_added_beside_own_ones(self):
        run("new", "page", "mine", "--in", self.dir, code=0)
        file = self.dir / "mine/web/kit/icons.js"
        file.write_text(file.read_text(encoding="utf-8").replace("};", '  "my-own": "M0 0h9",\n};'), encoding="utf-8")
        r = run("ui", "icons", "add", "fish", "--into", self.dir / "mine", code=0)
        self.assertEqual(r["added"], ["fish"])
        self.assertEqual(uiicons.held(file)["my-own"], "M0 0h9")
        self.assertIn("no icon 'fissh'", run("ui", "icons", "add", "fissh", "--into", self.dir / "mine", code=2)["error"])

    def test_every_icon_a_page_names_exists(self):
        """icon("x") in a script, icon = 'x' in Lua; pages without the modules of the kit use the icons of ox_lib."""
        wrong = []
        folders = [t["dir"] for t in scaffold.kinds().values() if "look" in t and not t.get("look_for")] + [PARTS / "kit", PARTS / "games", PARTS / "phone"]
        for f in (f for folder in folders for f in folder.rglob("files/**/*")):
            if f.suffix in (".js", ".lua", ".tsx") and "framework" not in f.parts:
                for name in re.findall(r"""(?<![\w.])icon(?:\(|:\s*|\s*=\s*)["']([a-z][\w-]*)["']""", f.read_text(encoding="utf-8")):
                    if name not in uiicons.table():
                        wrong.append(f"{f.relative_to(scaffold.TEMPLATES).as_posix()}: {name}")
        self.assertEqual(wrong, [])


@needs("browser", "sim")
class Shown(Temp):
    def ui(self, path, *argv, code=0):
        return run("ui", path, "--out", self.dir / "out", *argv, code=code)

    def test_one_page_in_all_looks(self):
        run("new", "page", "ask", "--in", self.dir, "--set", "kind=dialog", code=0)
        r = self.ui(self.dir / "ask", "--look", "all", *SMALL)
        self.assertEqual(r["findings"], [])
        self.assertEqual({x for x in LOOKS if list((self.dir / "out").glob(f"{x}/*.png"))}, set(LOOKS))
        self.assertIn("no look", run("ui", self.dir / "ask", "--look", "neon", code=2)["error"])

    def test_an_app_inside_a_phone_and_another_place(self):
        run("new", "phone-app", "talk", "--in", self.dir, "--set", "content=chat", code=0)
        self.assertEqual({f["rule"] for f in self.ui(self.dir / "talk", "chat", "--host", "lb", "--scene", "beach", *SMALL)["findings"]} - {"ellipsis"}, set())
        self.assertEqual({f["rule"] for f in self.ui(self.dir / "talk", "chat", "--host", "npwd", *SMALL)["findings"]} - {"ellipsis"}, set())
        self.assertIn("no scene", run("ui", self.dir / "talk", "--scene", "moon", code=2)["error"])
        (self.dir / "talk/dist/web/app.js").unlink()
        self.assertIn("the file npwd runs", run("ui", self.dir / "talk", "--host", "npwd", code=2)["error"])

    def test_a_page_that_counts_frames_is_found_at_240_hz(self):
        body = """<!doctype html><title>t</title><style>html, body { margin: 0; overflow: hidden } main { background: #111 } #n { height: 80px; background: #eee }</style>
            <main><p id="n"></p></main><script>let x = 0, last = 0; const out = document.getElementById('n');
            function frame(now) { x += %s; last = now; out.style.width = `${x}px`; requestAnimationFrame(frame); } requestAnimationFrame(frame);
            fetch(`https://${GetParentResourceName()}/hi`, { method: 'POST', body: '{}' });</script>"""
        for step, same in (("1", False), ("(now - last) * 0.06", True)):
            page = self.resource(f"p{same}", {"web/index.html": body % step, "tests/ui/a.json": json.dumps({"callbacks": {"hi": {"reply": 1}}, "steps": [{"called": "hi"}, {"wait": 1000}, {"shot": "a"}]})},
                                 "ui_page 'web/index.html'\nfiles { 'web/index.html' }")
            r = self.ui(page, "--hz", "60,240", *SMALL, code=None)
            self.assertEqual("speed" not in {f["rule"] for f in r["findings"]}, same, r["findings"])


if __name__ == "__main__":
    unittest.main()
