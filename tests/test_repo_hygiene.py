"""Repository rules no single module owns: public text, agent documents, pins, installer."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import ROOT

BINARY = {".png", ".bin", ".jpg", ".webp", ".gz", ".ico", ".ttf", ".woff", ".woff2", ".ogg", ".wav", ".mp3", ".dds", ".ytd", ".ydr", ".ydd", ".yft", ".ybn", ".ycd",
          ".ymt", ".ymap", ".ytyp", ".awc", ".rel", ".glb", ".blend", ".zip", ".ymf", ".ypt"}
# A home folder or a private drive path. Placeholders such as C:/Users/<you> or %USERPROFILE% are fine.
MACHINE_PATH = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+(?![<%$\{]|you\b|name\b|USER|Public\b)[A-Za-z0-9._-]+|\b[A-Z]:[\\/]+Backup\b", re.I)
GUARD = "test_repo_hygiene.py"
GENERIC_USERS = {"runner", "runneradmin", "root", "user", "admin", "administrator", "vssadministrator"}


def tracked() -> list[Path]:
    """Files Git knows or would add, so a mistake shows before the commit."""
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [p for n in out.stdout.decode("utf-8").split("\0") if n and (p := ROOT / n).is_file()] if out.returncode == 0 else []


def local_words() -> list[str]:
    """.forge/private-words.txt, which git ignores: names of projects and people this PC also works for, one on a line."""
    file = ROOT / ".forge" / "private-words.txt"
    return [w for x in file.read_text(encoding="utf-8").splitlines() if (w := x.strip()) and not w.startswith("#")] if file.is_file() else []


def names(words: list[str], text: str) -> bool:
    """Is one of these names in the text, as a word of its own or as a part of nova_core."""
    return any(re.search(rf"(?<![^\W_]){re.escape(w)}(?![^\W_])", text, re.I) for w in words)


class PublicText(unittest.TestCase):
    def test_no_private_words(self):
        files = [p for p in tracked() if p.suffix.lower() not in BINARY and p.name != GUARD]
        if not files:
            self.skipTest("not a Git checkout")
        home = Path.home()
        private = home / ".uabs" / "profile" / "PRIVATE-WORDS.txt"
        words = [w for w in (x.strip() for x in private.read_text(encoding="utf-8").splitlines()) if w and not w.startswith("#")] if private.is_file() else []
        words += local_words()
        user = re.compile(rf"\b{re.escape(home.name)}\b", re.I) if len(home.name) >= 4 and home.name.lower() not in GENERIC_USERS else None
        for path in files:
            text = path.read_text(encoding="utf-8", errors="replace")
            low = text.lower()
            with self.subTest(file=path.relative_to(ROOT).as_posix()):
                hit = MACHINE_PATH.search(text)
                self.assertIsNone(hit, hit and hit.group(0))
                self.assertFalse(user and user.search(text), "the Windows user name")
                self.assertFalse(names(words, low), "a word from the private list")
                self.assertFalse(names(words, path.relative_to(ROOT).as_posix()), "a file name from the private list")

    def test_no_private_words_in_what_was_committed_since_the_last_release(self):
        """A message and a removed line stay readable in the history for good."""
        words = local_words()
        if not words:
            self.skipTest("no .forge/private-words.txt on this PC")
        tag = subprocess.run(["git", "-C", str(ROOT), "describe", "--tags", "--abbrev=0"], capture_output=True, text=True).stdout.strip()
        said = subprocess.run(["git", "-C", str(ROOT), "log", "-p", "--format=%an %ae %B", f"{tag}..HEAD" if tag else "HEAD"], capture_output=True).stdout
        self.assertFalse(names(words, said.decode("utf-8", "replace")), "a word from the private list")

    def test_the_guard_finds_a_name_and_not_a_word_that_begins_like_it(self):
        self.assertTrue(names(["nova"], "exports.nova_core:Get()"))
        self.assertTrue(names(["Nova City"], "made for NOVA CITY."))
        self.assertFalse(names(["nova"], "innovation, novation"))

    def test_panel_addresses_are_invented(self):
        """A panel's short id names somebody's real server. Examples use the one below."""
        short = re.compile(r"(?i)(?:/server/|panel[_-]server\W{1,5}|short id\W[^\n]{0,60}example |\"server\": \")([0-9a-f]{8})\b")
        for path in tracked():
            if path.suffix.lower() in BINARY or path.name == GUARD:
                continue
            found = set(short.findall(path.read_text(encoding="utf-8", errors="replace")))
            with self.subTest(file=path.relative_to(ROOT).as_posix()):
                self.assertLessEqual(found, {"1a2b3c4d", "abc12345"}, "the id of a real server")

    def test_no_secret_and_no_third_party_source(self):
        files = tracked()
        self.assertFalse([p for p in files if p.suffix.lower() in (".dll", ".exe", ".rpf", ".pdb")], "built or third-party binaries are fetched, not shipped")
        self.assertFalse([p for p in files if p.stat().st_size > 6_000_000], "large files belong in a component")

    def test_nothing_of_the_product_is_ignored(self):
        """What .gitignore hides is in no release: a template would arrive without its built files."""
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-o", "-i", "--exclude-standard", "--", "src", "tests", "docs", "skills", "native"],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual([], [f for f in out.stdout.splitlines() if "__pycache__" not in f])

    def test_text_has_unix_line_ends_and_no_placeholders(self):
        for path in tracked():
            if path.suffix.lower() in BINARY | {".cmd", ".bat"} or path.name == GUARD:
                continue
            raw = path.read_bytes()
            with self.subTest(file=path.relative_to(ROOT).as_posix()):
                self.assertFalse(b"\r\n" in raw, "CRLF line ends")
                if path.suffix in (".py", ".lua", ".md"):
                    self.assertIsNone(re.search(rb"\b(TODO|FIXME|XXX|lorem ipsum)\b", raw))


class Records(unittest.TestCase):
    def test_agents_md_is_the_one_contract(self):
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertLess(len(agents.encode()), 6 * 1024)
        self.assertEqual((ROOT / "CLAUDE.md").read_text(encoding="utf-8").strip(), "@AGENTS.md")
        skill = (ROOT / "skills/fivem-forge/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("fivemforge capabilities", skill)
        self.assertLess(len(skill), 3000)
        self.assertLessEqual(len(re.search(r"^description: (.*)$", skill, re.M)[1]), 1024)

    def test_files_the_documents_name_exist(self):
        for doc in ("AGENTS.md", "README.md", "docs/RELEASE.md", "docs/ARCHITECTURE.md", "STATE.md"):
            text = (ROOT / doc).read_text(encoding="utf-8")
            for ref in re.findall(r"`([\w./-]+\.(?:py|md|ps1|cmd|json|yml|bat))`", text):
                if any(c in ref for c in "<*") or ref in ("template.json", "secrets.cfg"):
                    continue
                with self.subTest(doc=doc, ref=ref):
                    self.assertTrue(any((ROOT / base / ref).exists() for base in ("", "src/fivemforge", "tests", "docs")), ref)

    def test_versions_agree(self):
        from fivemforge import __version__ as v
        self.assertRegex((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), rf"(?m)^## {re.escape(v)}\b")
        self.assertEqual(v, json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["version"])
        self.assertIn(v, (ROOT / "STATE.md").read_text(encoding="utf-8")[:400])
        self.assertIn(v, (ROOT / "QUALITY.md").read_text(encoding="utf-8").split("\n## ")[0])

    def test_upstreams_cover_every_pin(self):
        data = json.loads((ROOT / "upstreams.json").read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], 1)
        ids = [u["id"] for u in data["upstreams"]]
        self.assertEqual(len(ids), len(set(ids)))
        for u in data["upstreams"]:
            self.assertLessEqual({"id", "kind", "source", "tested", "adopt", "note"}, set(u))
            self.assertIn(u["kind"], ("github-commit", "github-release", "pypi", "page", "manual"))
            if u["kind"] == "page":
                self.assertTrue(u["ask"]["url"].startswith("https://"))
                self.assertEqual(1, re.compile(u["ask"]["find"]).groups, u["id"])
        tested = " ".join(str(u["tested"]) for u in data["upstreams"])
        from fivemforge import frameworks, rage, simbuild, toolchain
        for repo, commit in simbuild.SOURCES.values():
            self.assertIn(commit[:7], tested, repo)
        for parts in frameworks.SETS.values():
            for name, pin in parts["parts"].items():
                self.assertIn(pin[2][:7] if pin[0] == "git" else re.search(r"/v?([\d.]+)/", pin[1])[1], tested, name)
        self.assertIn(rage.CODEWALKER[1][:7], tested)
        by_id = {u["id"]: u["tested"] for u in data["upstreams"]}
        for name, id in (("zig", "zig"), ("dotnet", "dotnet-sdk"), ("blender", "blender")):
            for url, _ in toolchain.PINS[name].values():
                self.assertIn(by_id[id], url)
        self.assertIn(f"$pyVersion = '{by_id['python-nuget']}'", (ROOT / "Install.ps1").read_text(encoding="utf-8"))

    def test_records_have_the_fleet_shape(self):
        self.assertFalse((ROOT / "ROADMAP.md").exists())
        steps = re.findall(r"^\d+\. .*$", (ROOT / "docs/RELEASE.md").read_text(encoding="utf-8"), re.M)
        self.assertIn("Install.ps1", steps[-1], "a release ends with the install on this PC")


class Knowledge(unittest.TestCase):
    """Every guide, intent and error entry loads and points at things that exist."""

    def test_guides_and_plans(self):
        from fivemforge import guides
        topics = guides.guides()
        self.assertTrue(topics)
        for name, g in topics.items():
            with self.subTest(guide=name):
                self.assertTrue(g["title"] and g["summary"])
                self.assertIn(g["group"], guides.GUIDE_GROUPS)
        for i in guides.intents():
            with self.subTest(intent=i["id"]):
                self.assertFalse([g for g in i.get("guides", []) if g.split("#")[0] not in topics], "unknown guide")

    def test_error_patterns_compile(self):
        from fivemforge import guides
        for e in guides.errors():
            re.compile(e["match"])
            self.assertTrue(e["means"] and e["fix"])


class Installer(unittest.TestCase):
    def test_python_c_in_ps1_survives_powershell_5(self):
        for path in ROOT.glob("*.ps1"):
            self.assertIsNone(re.search(r"""\s-c\s+'[^'\n]*"[^'\n]*'""", path.read_text(encoding="utf-8")), path.name)

    @unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe") and shutil.which("python"), "Windows PowerShell 5.1")
    def test_dry_run(self):
        env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
        r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "Install.ps1"), "-DryRun"],
                           capture_output=True, text=True, timeout=120, env=env, cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("nothing will be changed", r.stdout)
        self.assertTrue(Path(re.search(r"^base python: (.+)$", r.stdout, re.M)[1].strip()).is_file())

    @unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe") and shutil.which("python"), "Windows PowerShell 5.1")
    def test_a_hermes_only_pc_gets_the_skill_and_a_bare_pc_is_told_where_it_is(self):
        """No Claude or agents folder: Hermes still gets its copy, and a PC with no agent at all is told how to add it."""
        with tempfile.TemporaryDirectory(prefix="forge test ") as d:
            base = Path(d)
            home, local, user = base / "home", base / "local", base / "user"
            for folder in (home, local / "hermes", user):
                folder.mkdir(parents=True)
            for name in ("src", "skills"):
                shutil.copytree(ROOT / name, home / name, ignore=shutil.ignore_patterns("__pycache__"))
            for name in ("Install.ps1", "Uninstall.ps1", "fivemforge.cmd", "fivemforge", "pyproject.toml"):
                shutil.copy2(ROOT / name, home)
            env = {k: v for k, v in os.environ.items() if k.upper() not in ("PSMODULEPATH", "PYTHONPATH", "PYTHONSAFEPATH")}
            env.update(LOCALAPPDATA=str(local), USERPROFILE=str(user))

            def install(env):
                return subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(home / "Install.ps1"), "-NoPath"],
                                      capture_output=True, text=True, errors="replace", timeout=300, env=env, cwd=base)

            r = install(env)
            self.assertEqual(0, r.returncode, r.stdout + r.stderr)
            self.assertTrue((local / "hermes/skills/fivem-forge/SKILL.md").is_file(), r.stdout)
            self.assertFalse((user / ".claude").exists() or (user / ".agents").exists())
            bare = base / "bare"
            bare.mkdir()
            r = install({**env, "LOCALAPPDATA": str(bare / "local"), "USERPROFILE": str(bare / "user")})
            self.assertEqual(0, r.returncode, r.stdout + r.stderr)
            self.assertIn("skills\\fivem-forge", r.stdout)
            self.assertIn("forge_mcp.py", r.stdout)

    @unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe") and shutil.which("python"), "Windows PowerShell 5.1")
    def test_install_use_uninstall(self):
        """The whole way of a new user, in folders of its own; only the user PATH stays out of it."""
        with tempfile.TemporaryDirectory(prefix="forge test ") as d:
            base = Path(d)
            home, local, user = base / "FiveM Forge \u00fc", base / "local", base / "user"
            for folder in (home, local, user / ".claude/skills", base / "elsewhere"):
                folder.mkdir(parents=True)
            for name in ("src", "skills"):
                shutil.copytree(ROOT / name, home / name, ignore=shutil.ignore_patterns("__pycache__"))
            for name in ("Install.ps1", "Uninstall.ps1", "fivemforge.cmd", "fivemforge", "pyproject.toml"):
                shutil.copy2(ROOT / name, home)
            env = {k: v for k, v in os.environ.items() if k.upper() not in ("PSMODULEPATH", "PYTHONPATH", "PYTHONSAFEPATH")}
            env.update(LOCALAPPDATA=str(local), USERPROFILE=str(user))

            def ps(script):
                return subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(home / script), "-NoPath"],
                                      capture_output=True, text=True, errors="replace", timeout=300, env=env, cwd=base)

            launcher, skill = local / "FiveMForge/bin/fivemforge.cmd", user / ".claude/skills/fivem-forge/SKILL.md"
            for _ in range(2):  # a second run is an update
                r = ps("Install.ps1")
                self.assertEqual(0, r.returncode, r.stdout + r.stderr)
                r = subprocess.run([os.environ.get("COMSPEC", "cmd.exe"), "/c", str(launcher), "--version"], capture_output=True, text=True, timeout=60,
                                   env=env, cwd=base / "elsewhere")
                self.assertRegex(r.stdout, r"^\d+\.\d+\.\d+\s*$", r.stderr)
                self.assertTrue(skill.is_file())
            self.assertFalse((user / ".agents").exists())
            good = (home / "fivemforge.cmd").read_bytes()
            (home / "fivemforge.cmd").write_bytes(b"@exit /b 3\r\n")
            r = ps("Install.ps1")
            self.assertNotEqual(0, r.returncode)  # an install that does not work says so
            self.assertIn("does not work", " ".join((r.stdout + r.stderr).split()))
            (home / "fivemforge.cmd").write_bytes(good)
            r = ps("Uninstall.ps1")
            self.assertEqual(0, r.returncode, r.stdout + r.stderr)
            self.assertFalse(launcher.parent.exists() or skill.parent.exists())
            self.assertTrue((home / "src").is_dir())


class PackageData(unittest.TestCase):
    """A data file left out of the wheel is missing only once someone installs the package."""

    def test_every_data_file_ships(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        block = text.split("[tool.setuptools.package-data]", 1)[1].split("\n[", 1)[0]
        patterns = ast.literal_eval(re.search(r"^fivemforge\s*=\s*(\[.*\])$", block, re.M)[1])
        ships = [re.compile(re.escape(p).replace(r"\*\*/", "(?:.*/)?").replace(r"\*", "[^/]*")) for p in patterns]
        src = ROOT / "src/fivemforge"
        loose = sorted(p.relative_to(src).as_posix() for p in src.rglob("*")
                       if p.is_file() and p.suffix != ".py" and "__pycache__" not in p.parts)
        self.assertTrue(loose)
        self.assertEqual([], [f for f in loose if not any(rx.fullmatch(f) for rx in ships)])


if __name__ == "__main__":
    sys.exit(unittest.main())


class OldestPython(unittest.TestCase):
    """pyproject.toml promises 3.12; most development happens on newer versions that accept more."""

    def test_every_file_parses(self):
        for path in sorted(p for p in ROOT.rglob("*.py") if not {".forge", ".git", "research", "__pycache__"} & set(p.relative_to(ROOT).parts)):
            with self.subTest(path.relative_to(ROOT).as_posix()):
                ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 12))

    def test_one_floor_everywhere(self):
        """The version the package asks for is the one the installer, doctor and the documents name."""
        floor = re.search(r'requires-python = ">=(3\.\d+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))[1]
        for name in ("README.md", "Install.ps1", "src/fivemforge/server/host.py"):
            named = set(re.findall(r"Python (3\.\d+) or newer", (ROOT / name).read_text(encoding="utf-8")))
            self.assertEqual({floor}, named, name)
