"""Whatever the forge starts listens on this PC only, unless a person opens the own server with --public.

A server program that listens on all addresses, if only for a second, makes Windows ask the person about the firewall. The first class reads
the source and the start arguments, the last one looks at the sockets of the genuine programs while they run.
"""

import ctypes
import os
import re
import socket
import struct
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from support import FIXTURES, ROOT, Temp, needs, run
from test_server import free_port

from fivemforge import realrun
from fivemforge.resources import Resource
from fivemforge.server import artifacts, cfg, hidden, process, scan
from fivemforge.util import ForgeError

FAKE = FIXTURES / "live" / "fake_server.py"
LOCAL = ("127.0.0.1", "::1")
TRICKY = """sv_maxClients 8; endpoint_add_tcp "0.0.0.0:30120"
Endpoint_Add_Udp "0.0.0.0:30120"
# note; endpoint_add_tcp "[::]:30121"
EXEC more.cfg
set shop_open "a;b"
"""


class Starts(Temp):
    def test_every_start_of_a_server_program_is_known(self):
        """A new place that runs a server program belongs into this list, with a proof that it listens on 127.0.0.1."""
        starters = re.compile(r"\b(?:run_until|Child|hidden\.Program)\(")
        places = {
            p.relative_to(ROOT).as_posix()
            for base in ("src", "tests")
            for p in (ROOT / base).rglob("*.py")
            if any(starters.search(x) and not re.match(r"\s*(def|class) ", x) for x in p.read_text(encoding="utf-8").splitlines())
        }
        self.assertEqual(
            {
                "src/fivemforge/realrun.py",  # monitor mode opens no game port, and BENCH_JS moves what a script opens
                "src/fivemforge/server/keeper.py",  # the person's own server: need_consent
                "src/fivemforge/server/process.py",
                "src/fivemforge/server/scan.py",  # LOOPBACK
                "tests/test_loopback.py",
                "tests/test_real.py",  # LOOPBACK, and Python programs that open nothing
            },
            places,
        )

    def test_the_scan_takes_every_endpoint_out_of_the_copy(self):
        self.write("srv/server.cfg", TRICKY)
        self.write("srv/more.cfg", 'endpoint_add_tcp "0.0.0.0:30122"\nset shop_tax 5\n')
        self.write("srv/resources/shop/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        seen = {}

        def fake(argv, cwd, *_):
            seen["argv"] = [str(a) for a in argv]
            seen["cfg"] = {p.name: p.read_text(encoding="utf-8") for p in Path(cwd).glob("*.cfg")}
            return {
                "lines": ["[resources] Scanning resources.", "server thread hitch warning: timer interval of 900 milliseconds"],
                "ended": "match",
                "code": 0,
                "seconds": 1.0,
            }

        for edition, exe in (("legacy", "FXServer.exe"), ("enhanced", "cfx-server.exe")):
            with self.subTest(edition), mock.patch.object(scan, "run_until", side_effect=fake):
                got = scan.scan(self.dir / "srv", edition, 1, exe=Path(exe))
            self.assertEqual([], got["findings"])  # a busy PC is no fault of the files
            argv = " ".join(seen["argv"])
            self.assertLess(argv.index("+endpoint_add_tcp 127.0.0.1:0"), argv.index("+exec server.cfg"))
            self.assertLess(argv.index("+endpoint_add_udp 127.0.0.1:0"), argv.index("+exec server.cfg"))
            self.assertEqual({"server.cfg", "more.cfg"}, set(seen["cfg"]))
            self.assertNotRegex("".join(seen["cfg"].values()), r"(?i)endpoint_add")
            self.assertIn('set shop_open "a;b"', seen["cfg"]["server.cfg"])
            self.assertEqual("sv_maxClients 8", seen["cfg"]["server.cfg"].splitlines()[0])
            self.assertEqual("set shop_tax 5", seen["cfg"]["more.cfg"].splitlines()[1])  # the line numbers stay


class Start(Temp):
    """`server start` with a stand-in for the program, which itself listens on 127.0.0.1."""

    def setUp(self):
        super().setUp()
        self.port = free_port()
        for p in (
            mock.patch.object(artifacts, "require", return_value=(1, Path(sys.executable))),
            mock.patch.object(process, "set_config"),
            mock.patch.object(process, "argv_for", return_value=[sys.executable, str(FAKE), "+exec", "server.cfg"]),
            mock.patch.object(process, "_busy", return_value=None),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(process.stop, self.dir, 0)
        self.write("secrets.cfg", 'sv_licenseKey "not-a-real-key"\n')

    def config(self, udp: str) -> None:
        self.write("server.cfg", f'endpoint_add_tcp "127.0.0.1:{self.port}"\nendpoint_add_udp "{udp}:{self.port}"\nexec secrets.cfg\nensure shop\n')

    def test_a_local_server_says_so(self):
        self.config("127.0.0.1")
        self.assertEqual(f"127.0.0.1:{self.port}, this PC only", run("server", "start", self.dir, code=0)["listens_on"])

    def test_a_public_server_needs_the_word_of_a_person(self):
        self.config("0.0.0.0")
        d = run("server", "start", self.dir, code=2)
        self.assertIn(f"0.0.0.0:{self.port}", d["error"])
        self.assertEqual("server.cfg:2", d["at"])
        self.assertIn("--public only when the person", d["fix"])
        self.assertNotIn("--public", d["next"])  # what an agent may run next without asking
        self.assertFalse(process.state(self.dir)["running"])

        d = run("server", "start", self.dir, "--public", code=0)
        self.assertIn("open to other computers", d["listens_on"])
        first = d["pid"]
        d = run("server", "restart", self.dir, code=0)  # it is open already, by that word
        self.assertNotEqual(first, d["pid"])
        self.assertIn("open to other computers", run("server", "status", self.dir, code=0)["listens_on"])

    def test_opening_a_running_server_is_asked_before_it_stops(self):
        self.config("127.0.0.1")
        pid = run("server", "start", self.dir, code=0)["pid"]
        self.config("0.0.0.0")
        run("server", "restart", self.dir, code=2)
        self.assertIsNotNone(process.born(pid))

    def test_a_server_that_ends_at_once_is_no_success(self):
        self.config("127.0.0.1")
        with mock.patch.object(process, "argv_for", return_value=[sys.executable, "-c", "print('port taken'); raise SystemExit(3)"]):
            d = run("server", "start", self.dir, code=1)
        self.assertEqual("ended", d["phase"])
        self.assertIn("exit code 3", d["reason"])
        self.assertIn("server logs", d["next"])

    def test_no_endpoint_at_all_is_public(self):
        self.write("server.cfg", "ensure shop\n")
        with self.assertRaisesRegex(ForgeError, "0.0.0.0:30120, the default"):
            process.start(self.dir)

    def test_which_addresses_are_this_pc(self):
        for address, local in (
            ("127.0.0.1:30120", True),
            ("[::1]:30120", True),
            ("localhost:30120", True),
            ("0.0.0.0:30120", False),
            ("[::]:30120", False),
            ("192.168.0.2:30120", False),
            ("127.0.0.1.example.com:30120", False),
        ):
            self.assertEqual(local, cfg.is_local(address), address)


def listening(pid: int) -> set[tuple[str, str]]:
    """{(tcp or udp, address)} this one process listens on, from the socket tables of Windows."""
    ip, out = ctypes.WinDLL("iphlpapi"), set()
    for kind, call, table in (("tcp", ip.GetExtendedTcpTable, 3), ("udp", ip.GetExtendedUdpTable, 1)):  # listeners with their process
        for family, row, at, owner in (
            (socket.AF_INET, 24 if kind == "tcp" else 12, 4 if kind == "tcp" else 0, 20 if kind == "tcp" else 8),
            (socket.AF_INET6, 56 if kind == "tcp" else 28, 0, 52 if kind == "tcp" else 24),
        ):
            for _ in range(20):  # the table can grow between the size query and the read when other programs open sockets
                size = ctypes.c_ulong(0)
                call(None, ctypes.byref(size), False, 2 if family == socket.AF_INET else 23, table, 0)
                buf = ctypes.create_string_buffer(size.value + 65536)
                size = ctypes.c_ulong(len(buf))
                rc = call(buf, ctypes.byref(size), False, 2 if family == socket.AF_INET else 23, table, 0)
                if not rc:
                    break
                time.sleep(0.005)
            else:
                continue
            for i in range(struct.unpack_from("<I", buf)[0]):
                entry = buf.raw[4 + row * i : 4 + row * (i + 1)]
                if struct.unpack_from("<I", entry, owner)[0] == pid:
                    out.add((kind, socket.inet_ntop(family, entry[at : at + (4 if family == socket.AF_INET else 16)])))
    return out


@unittest.skipUnless(os.name == "nt", "reads the socket tables of Windows")
class Sockets(Temp):
    """The genuine programs, watched from their start to their end."""

    def watch(self, job) -> set[tuple[str, str]]:
        started, seen, over = [], set(), threading.Event()
        begin = hidden.Program.__init__

        def program(this, *a, **kw):
            begin(this, *a, **kw)
            started.append(this.pid)

        def look():
            while not over.is_set():
                for pid in started:
                    seen.update(listening(pid))
                time.sleep(0.01)

        t = threading.Thread(target=look)
        t.start()
        try:
            with mock.patch.object(hidden.Program, "__init__", program):
                job()
        finally:
            over.set()
            t.join()
        self.assertTrue(started)
        return seen

    def test_the_watch_sees_a_program_that_listens(self):
        code = "import os, socket, time; s = socket.create_server(('127.0.0.1', 0)); print('up', os.getpid(), flush=True); time.sleep(60)"
        seen, started, said = set(), [], []
        begin = hidden.Program.__init__

        def program(this, *a, **kw):
            begin(this, *a, **kw)
            started.append(this.pid)

        with mock.patch.object(hidden.Program, "__init__", program):
            c = process.Child([sys.executable, "-c", code], self.dir, False)
            try:
                deadline = time.time() + 30
                while time.time() < deadline and not seen:
                    for line in list(c.lines):
                        if line.startswith("up "):
                            said.append(int(line.split()[1]))
                    pids = said or started
                    for pid in pids:
                        seen |= listening(pid)
                    time.sleep(0.05)
            finally:
                c.kill()
        self.assertTrue(started)
        self.assertEqual({("tcp", "127.0.0.1")}, seen, {"lines": list(c.lines), "started": started, "said": said, "child": c.proc.pid})

    def scan(self, edition: str):
        self.write("srv/server.cfg", TRICKY)
        self.write("srv/more.cfg", "set shop_tax 5\n")
        self.write("srv/resources/shop/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        seen = self.watch(lambda: scan.scan(self.dir / "srv", edition))
        self.assertEqual(set(), {x for x in seen if x[1] not in LOCAL})
        return seen

    @needs("fxserver")
    def test_scan_legacy(self):
        self.scan("legacy")

    @needs("fxserver-enhanced")
    def test_scan_enhanced(self):
        self.assertIn(("udp", "127.0.0.1"), self.scan("enhanced"))

    @needs("fxserver")
    def test_real_moves_what_a_script_opens(self):
        self.write("shop/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nserver_script 's.js'\n")
        self.write(
            "shop/s.js",
            """const http = require('http'), net = require('net'), dgram = require('dgram');
const say = (name, s) => s.on('listening', () => console.log(name, s.address().address));
say('port', http.createServer(() => {})).listen(0, () => console.log('called back'));
say('host', net.createServer()).listen(0, '0.0.0.0');
say('object', net.createServer()).listen({ port: 0, host: '::' });
say('bare', net.createServer()).listen();
say('udp', dgram.createSocket('udp4')).bind(0);
say('udp6', dgram.createSocket('udp6')).bind({ port: 0 });
""",
        )
        got = {}
        seen = self.watch(lambda: got.update(realrun.read(realrun.run(Resource(self.dir / "shop"), 1), "shop")))
        self.assertEqual([], got["errors"])
        self.assertEqual(
            sorted(["port 127.0.0.1", "called back", "host 127.0.0.1", "object 127.0.0.1", "bare 127.0.0.1", "udp 127.0.0.1", "udp6 ::1"]),
            sorted(got["log"]),
        )
        self.assertEqual(set(), {x for x in seen if x[1] not in LOCAL})


if __name__ == "__main__":
    unittest.main()
