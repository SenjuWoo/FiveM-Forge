"""Downloads and archives (net.py): what comes from outside lands where it belongs, whole and unchanged, or not at all."""
import gzip
import hashlib
import http.server
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from support import ROOT, Temp

from fivemforge import net, util
from fivemforge.net import download, extract
from fivemforge.util import ForgeError


class Archives(Temp):
    def pack(self, *names: str, size: int = 5, kind: str = "zip") -> Path:
        path = self.dir / f"bad.{kind}"
        if kind == "zip":
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
                for n in names:
                    info = zipfile.ZipInfo("x")
                    info.filename = n       # the constructor would tidy the name
                    info.compress_type = zipfile.ZIP_DEFLATED
                    z.writestr(info, b"a" * size)
        else:
            with tarfile.open(path, "w:gz") as t:
                for n in names:
                    info = tarfile.TarInfo(n)
                    info.size = size
                    t.addfile(info, io.BytesIO(b"a" * size))
        return path

    def everything(self) -> set[str]:
        return {p.relative_to(self.dir).as_posix() for p in self.dir.rglob("*") if p.is_file()} - {"bad.zip", "bad.tar"}

    def test_nothing_is_written_outside_of_the_folder(self):
        """A drive letter in a later part of the name once started a new path on Windows: x/C:/planted/json.py."""
        here = Path.cwd()
        os.chdir(self.dir)  # that is where such a file landed
        self.addCleanup(os.chdir, here)
        for kind in ("zip", "tar"):
            for name in ("x/C:/planted/json.py", "C:/planted/json.py", "x/C:json.py", "../json.py", "x/../../json.py", "x\\..\\..\\json.py", "x/.. /json.py",
                         "/json.py", "x/readme.txt:hidden", "NUL", "x/con.txt", "x/Com1", "x/lpt\u00b9.log", "x/aux .c", "x/... /a"):
                with self.subTest(kind=kind, name=name):
                    with self.assertRaisesRegex(ForgeError, "unsafe path"):
                        extract(self.pack("fine.txt", name, kind=kind), self.dir / "out")
                    self.assertEqual(set(), self.everything(), "not even the good file before it stays")

    def test_ordinary_names_pass(self):
        names = ["a/b.txt", "a/.hidden", "./a/[brackets]/c.lua", "a/console.log", "a/com10.txt", "a/nullable.ts", "a/b..c", "a/auxiliary/x"]
        self.assertEqual(len(names), extract(self.pack(*names), self.dir / "out"))
        self.assertTrue((self.dir / "out/a/[brackets]/c.lua").is_file())

    def test_what_was_there_before_stays_after_a_refusal(self):
        self.write("out/mine.txt", "mine")
        with self.assertRaises(ForgeError):
            extract(self.pack("fine.txt", "../x"), self.dir / "out")
        self.assertEqual({"out/mine.txt"}, self.everything())

    def test_a_link_inside_the_folder_leads_nowhere(self):
        (self.dir / "out").mkdir()
        (self.dir / "elsewhere").mkdir()
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(self.dir / "elsewhere"), str(self.dir / "out/link"))
            self.addCleanup(lambda: (self.dir / "out/link").exists() and os.rmdir(self.dir / "out/link"))
        else:
            (self.dir / "out/link").symlink_to(self.dir / "elsewhere", target_is_directory=True)
        with self.assertRaisesRegex(ForgeError, "outside"):
            extract(self.pack("link/sub/a.txt"), self.dir / "out")
        self.assertEqual([], list((self.dir / "elsewhere").iterdir()))

    def test_a_small_archive_that_becomes_huge_is_stopped(self):
        with self.assertRaisesRegex(ForgeError, "larger than 3,000,000 bytes"):
            extract(self.pack("a", "b", size=2_000_000), self.dir / "out", biggest=3_000_000)
        with self.assertRaisesRegex(ForgeError, "more than 2 files"):
            extract(self.pack("a", "b", "c"), self.dir / "out", most=2)
        self.assertEqual(set(), self.everything())


class Server(Temp):
    """A web server on this PC that can break off, start in the middle and send packed answers."""

    def setUp(self):
        super().setUp()
        test = self
        self.files, self.asked, self.breaks = {}, [], 0

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                test.asked.append(self.headers.get("Range"))
                data, packed = test.files.get(self.path, (None, False))
                if data is None:
                    return self.send_error(404)
                start = int(re.search(r"\d+", self.headers.get("Range") or "0")[0])
                if start and start >= len(data):
                    return self.send_error(416)
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(data) - start))
                if packed:
                    self.send_header("Content-Encoding", "gzip")
                self.end_headers()
                rest = data[start:]
                if test.breaks:
                    test.breaks -= 1
                    rest = rest[:len(rest) // 2]
                self.wfile.write(rest)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        for patch in (mock.patch.dict(os.environ, {"FIVEM_FORGE_HOME": str(self.dir / "home")}), mock.patch.object(net.time, "sleep")):
            patch.start()
            self.addCleanup(patch.stop)


class Downloads(Server):
    def setUp(self):
        super().setUp()
        self.data = os.urandom(700_000)
        self.sha = hashlib.sha256(self.data).hexdigest()
        self.files["/tool.zip"] = (self.data, False)

    def test_a_broken_connection_is_continued(self):
        self.breaks = 2
        r = download(self.url + "/tool.zip", self.dir / "tool.zip", self.sha)
        self.assertEqual((self.sha, 700_000), (r["sha256"], r["bytes"]))
        self.assertEqual([None, "bytes=350000-", "bytes=525000-"], self.asked)
        self.assertEqual(["tool.zip"], [p.name for p in self.dir.iterdir() if p.is_file()])

    def test_the_next_run_continues_where_this_one_stopped(self):
        self.breaks = 4
        with self.assertRaisesRegex(ForgeError, "download failed") as e:
            download(self.url + "/tool.zip", self.dir / "tool.zip", self.sha)
        self.assertIn("continues where it stopped", e.exception.fix)
        self.assertEqual(["tool.zip.part"], [p.name for p in self.dir.iterdir() if p.is_file()])
        download(self.url + "/tool.zip", self.dir / "tool.zip", self.sha)
        self.assertRegex(self.asked[-1], r"^bytes=[1-9]")
        self.assertEqual(self.data, (self.dir / "tool.zip").read_bytes())
        self.assertFalse((self.dir / "tool.zip.part").exists())

    def test_a_beginning_that_belongs_to_another_file_is_thrown_away(self):
        for old in (b"x" * 1000, b"x" * 800_000):
            (self.dir / "tool.zip.part").write_bytes(old)
            download(self.url + "/tool.zip", self.dir / "tool.zip", self.sha)
            self.assertEqual(self.data, (self.dir / "tool.zip").read_bytes())
            (self.dir / "tool.zip").unlink()

    def test_another_content_never_arrives(self):
        with self.assertRaisesRegex(ForgeError, "does not match its pinned checksum"):
            download(self.url + "/tool.zip", self.dir / "tool.zip", "0" * 64)
        self.assertEqual([], [p.name for p in self.dir.iterdir() if p.is_file()])

    def test_without_a_checksum_nothing_is_continued(self):
        self.breaks = 1
        download(self.url + "/tool.zip", self.dir / "tool.zip")
        self.assertEqual([None, None], self.asked)
        self.assertEqual(self.data, (self.dir / "tool.zip").read_bytes())

    def test_a_packed_answer_has_a_limit(self):
        self.files["/bomb"] = (gzip.compress(b"0" * 5_000_000), True)
        self.assertEqual(5_000_000, len(net.fetch_bytes(self.url + "/bomb")))
        with self.assertRaisesRegex(ForgeError, "larger than 1,000,000 bytes"):
            net.fetch_bytes(self.url + "/bomb", limit=1_000_000)

    def test_how_far_a_download_is_can_be_read(self):
        with net.Progress("big tool.zip", 200) as p:
            p.add(50)
            self.assertEqual([{"file": "big tool.zip", "mb": 0.0, "percent": 25}], net.running())
        self.assertEqual([], net.running())
        util.save_json(net.folder() / "left.json", {"file": "x", "bytes": 1, "of": 2, "at": 1})  # its process died long ago
        self.assertEqual([], net.running())
        self.assertEqual([], list(net.folder().iterdir()))


class Repository(Temp):
    COMMIT = "1" * 40

    def tar(self, commit: str, **files: str) -> Path:
        arc = self.dir / f"{commit[:4]}-{len(files['b'])}.tar.gz"
        with tarfile.open(arc, "w:gz", format=tarfile.PAX_FORMAT, pax_headers={"comment": commit}) as t:
            for n, text in files.items():
                info = tarfile.TarInfo(f"repo-1/{n}.lua")
                info.size = len(text)
                t.addfile(info, io.BytesIO(text.encode()))
        return arc

    def get(self, arc: Path, pinned: dict) -> Path:
        table = self.write("checksums.json", json.dumps({"contents": pinned}))
        with mock.patch.object(net, "CHECKSUMS", table), mock.patch.object(net, "download", lambda url, dest, *_: dest.write_bytes(arc.read_bytes())):
            return net.github_tar("someone/thing", self.COMMIT, self.dir / "out/thing")

    def test_what_arrives_is_what_was_pinned(self):
        good = self.tar(self.COMMIT, a="return 1", b="return 2")
        pin = {f"someone/thing@{self.COMMIT}": net.content_hash(good)}
        self.write("out/thing/old.lua", "from an older commit")
        out = self.get(good, pin)
        self.assertEqual({"a.lua", "b.lua", ".commit"}, {p.name for p in out.iterdir()})
        (out / ".commit").unlink()
        for bad, why in ((self.tar(self.COMMIT, a="return 1", b="os.execute('x')"), "does not hold what it held"), (self.tar("2" * 40, a="return 1", b="return 2"), "answered with commit 2222")):
            with self.assertRaisesRegex(ForgeError, why):
                self.get(bad, pin)
            self.assertEqual("return 2", (out / "b.lua").read_text(), "the old copy is not touched")
            self.assertEqual(["thing"], [p.name for p in out.parent.iterdir()])

    def test_every_repository_the_forge_fetches_has_a_checksum(self):
        from fivemforge import editor, frameworks, rage, simbuild
        want = {f"{r}@{c}" for r, c in (*simbuild.SOURCES.values(), rage.CODEWALKER, editor.ADDON)}
        want |= {f"{p[1]}@{p[2]}" for s in frameworks.SETS.values() for p in s["parts"].values() if p[0] == "git"}
        self.assertEqual(want, set(util.load_json(net.CHECKSUMS)["contents"]), "python tools/checksums.py")


class Start(unittest.TestCase):
    def test_the_shared_helpers_need_no_network_code(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import fivemforge.util as u\n"
                "assert not {'urllib.request', 'ssl', 'zipfile', 'tarfile'} & set(sys.modules)\n"
                "try: u.download('https://example.invalid/x', sys.argv[2])\nexcept u.ForgeError: print('fivemforge.net' in sys.modules)")
        r = subprocess.run([sys.executable, "-c", code, str(ROOT / "src"), "nowhere/x"], capture_output=True, text=True, timeout=60,
                           env={**os.environ, "FIVEM_FORGE_OFFLINE": "1"})
        self.assertEqual("True", r.stdout.strip(), r.stderr)


if __name__ == "__main__":
    unittest.main()
