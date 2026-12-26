"""Tests for FiveM-Forge 0.3.0: server clothing ID mapper/sheets, unified catalog/doctor, live ui CDP, server devcopy and deploy-plan."""
import base64
import hashlib
import json
import socket
import struct
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from support import ROOT, Temp, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import catalog  # noqa: E402
from fivemforge.clothing import catalog as cloth_cat, images, numbers  # noqa: E402
from fivemforge.maps.canvas import Canvas  # noqa: E402
from fivemforge.server import devcopy, live  # noqa: E402


def _write_png(path: Path, colour=(60, 140, 220)) -> Path:
    c = Canvas(32, 32, colour)
    c.save(path)
    return path


class ClothingServerCatalog(Temp):
    def _build_split_server(self):
        self.write("server.cfg", "ensure cloth_assets\nensure cloth_ui\n")
        self.write(".fivemforge.json", json.dumps({"build": 3717}))
        # Split-meta style: stream resource with filenames only (no .ymt required for inference)
        self.resource("resources/cloth_assets", {}, "description 'test pack'")
        sdir = self.dir / "resources/cloth_assets/stream/mp_m_freemode_01_mycustom"
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "mp_m_freemode_01_mycustom^jbib_000_u.ydd").write_bytes(b"FXAPtest")
        (sdir / "mp_m_freemode_01_mycustom^jbib_diff_000_a_uni.ytd").write_bytes(b"RSC7test")
        (sdir / "mp_m_freemode_01_mycustom^jbib_001_u.ydd").write_bytes(b"FXAPtest")
        (self.dir / "resources/cloth_assets/.fxap").write_bytes(b"FXAP")
        # Separate UI thumbnail pack
        self.resource("resources/cloth_ui", {})
        tdir = self.dir / "resources/cloth_ui/web/thumbs"
        tdir.mkdir(parents=True, exist_ok=True)
        _write_png(tdir / "m_c11_mycustom_0.png", (210, 60, 60))
        _write_png(tdir / "m_c11_mycustom_1.png", (60, 190, 90))

    def test_resolve_global_and_local_with_thumbs(self):
        self._build_split_server()
        base_total = numbers.totals("mp_m_freemode_01", "legacy", 3717)["jbib"]
        r = run("clothing", "id", f"m/jbib {base_total + 1}", "--server", self.dir, "--build", 3717, code=0)
        self.assertEqual(r["collection"], "mycustom")
        self.assertEqual(r["local"], 1)
        self.assertEqual(r["global"], base_total + 1)
        self.assertTrue(r["encrypted"])
        self.assertIn("m_c11_mycustom_1.png", r["thumbnail"])
        # Reverse lookup
        r2 = run("clothing", "id", "m/mycustom/jbib_000", "--server", self.dir, "--build", 3717, code=0)
        self.assertEqual(r2["global"], base_total)
        self.assertEqual(r2["local"], 0)
        self.assertEqual(r2["textures"], 1)

    def test_catalog_summary_and_sheet_png(self):
        self._build_split_server()
        summary = run("clothing", "catalog", self.dir, "--ped", "male", "--slot", "jbib", code=0)
        self.assertEqual(summary["custom_collections"], 1)
        self.assertEqual(summary["thumbnails_indexed"], 2)
        sheet = self.dir / "tops.png"
        made = run("clothing", "catalog", self.dir, "--ped", "male", "--slot", "jbib", "--pack", "mycustom", "--range", "0-1", "--out", sheet, code=0)
        self.assertTrue(sheet.is_file())
        self.assertEqual(made["shown"], 2)
        self.assertEqual(made["with_preview"], 2)


class UnifiedCatalog(Temp):
    def _build_server(self):
        self.write(
            ".fivemforge.json",
            json.dumps({
                "mirrors": [["resources/job_a/shared.lua", "resources/job_b/shared.lua"]],
                "server_owned": ["resources/inv/data/*.json"],
                "full_restart_resources": ["core"],
            }),
        )
        self.resource("resources/inv", {
            "shared/items.lua": (
                "InvItems = {\n"
                "  water = { label = 'Water', weight = 500, stack = true },\n"
                "  badge = { label = 'Badge', weight = 50, stack = false },\n"
                "}\n"
            ),
        })
        img_dir = self.dir / "resources/inv/web/images"
        img_dir.mkdir(parents=True, exist_ok=True)
        _write_png(img_dir / "water.png", (50, 120, 230))
        self.resource("resources/core", {
            "shared/jobs.lua": (
                "Jobs = {\n"
                "  police = { label = 'Police', type = 'leo', grades = { ['0'] = { name = 'Cadet', payment = 50 }, ['1'] = { name = 'Chief', payment = 150, isboss = true } } },\n"
                "}\n"
            ),
            "shared/gangs.lua": (
                "Gangs = {\n"
                "  vagos = { label = 'Vagos', grades = { ['0'] = { name = 'Member' } } },\n"
                "}\n"
            ),
            "shared/weapons.lua": "Weapons = { 'WEAPON_PISTOL', 'WEAPON_CUSTOM_TEST' }\n",
            "server.lua": "exports.inv:AddItem(src, 'ghost_item', 1)\n",
        })
        self.resource("resources/dealer", {
            "vehicles.lua": (
                "DealerVehicles = {\n"
                "  { model = 'sultan', category = 'sports', price = 50000, class = 'B' },\n"
                "  { model = 'myaddoncar', category = 'sports', price = 90000, class = 'A' },\n"
                "  { model = 'missingcar99', category = 'sports', price = 10000, class = 'C' },\n"
                "}\n"
            ),
            "data/vehicles.meta": "<CVehicleModelInfo__InitDataList><InitDatas><Item><modelName>myaddoncar</modelName></Item></InitDatas>"
                                  "</CVehicleModelInfo__InitDataList>\n",
        }, "files { 'data/vehicles.meta' }\ndata_file 'VEHICLE_METADATA_FILE' 'data/vehicles.meta'\n")
        # Duplicate resource names across category folders
        self.resource("resources/[a]/dup_res", {})
        self.resource("resources/[b]/dup_res", {})
        # Corrupt stream .ycd
        self.resource("resources/emotes", {"AnimationList.lua": "['wave'] = { 'a', 'b', 'Wave' }\n"})
        (self.dir / "resources/emotes/stream").mkdir(parents=True, exist_ok=True)
        (self.dir / "resources/emotes/stream/broken.ycd").write_bytes(b"BAD!")
        # Mirror drift
        self.resource("resources/job_a", {"shared.lua": "return 1\n"})
        self.resource("resources/job_b", {"shared.lua": "return 2\n"})

    def test_catalog_queries_and_item_sheet(self):
        self._build_server()
        summary = run("catalog", self.dir, code=0)
        self.assertEqual(summary["counts"]["items"], 2)
        self.assertEqual(summary["counts"]["items_with_image"], 1)
        self.assertEqual(summary["counts"]["vehicles_missing"], 1)
        self.assertEqual(summary["counts"]["jobs"], 1)
        self.assertEqual(summary["counts"]["gangs"], 1)
        self.assertEqual(summary["counts"]["corrupt_ycds"], 1)
        items_png = self.dir / "items.png"
        run("catalog", self.dir, "items", "--out", items_png, code=0)
        self.assertTrue(items_png.is_file())
        vehs = run("catalog", self.dir, "vehicles", "missing", code=0)
        self.assertEqual([v["model"] for v in vehs["vehicles"]], ["missingcar99"])

    def test_consistency_doctor_all_six_rules(self):
        self._build_server()
        r = run("catalog", self.dir, "--check", "--full", code=1)
        rules = {f["rule"] for f in r["findings"]}
        for expected in ("ITEM-NO-IMAGE", "ITEM-UNKNOWN", "VEH-UNKNOWN", "RES-DUPLICATE", "STREAM-FILE", "MIRROR-DRIFT"):
            self.assertIn(expected, rules, f"missing {expected} in {rules}")


class MockCdpServer:
    """Tiny loopback HTTP + RFC 6455 WebSocket server mimicking FiveM CEF DevTools."""

    def __init__(self):
        self.png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
        self.ws_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.ws_sock.bind(("127.0.0.1", 0))
        self.ws_port = self.ws_sock.getsockname()[1]
        self.ws_sock.listen(4)
        self.ws_thread = threading.Thread(target=self._ws_loop, daemon=True)
        self.stop_evt = threading.Event()

        ws_port = self.ws_port

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/json/list":
                    body = json.dumps([{
                        "id": "t1",
                        "title": "Test NUI",
                        "type": "page",
                        "url": "https://cfx-nui-shop/web/index.html",
                        "webSocketDebuggerUrl": f"ws://127.0.0.1:{ws_port}/devtools/page/t1",
                    }]).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, *args):
                pass

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        self.http_port = self.http.server_address[1]
        self.http_thread = threading.Thread(target=self.http.serve_forever, daemon=True)

    def start(self):
        self.http_thread.start()
        self.ws_thread.start()

    def close(self):
        self.stop_evt.set()
        self.http.shutdown()
        self.http.server_close()
        self.ws_sock.close()

    def _send_ws(self, conn, obj):
        data = json.dumps(obj).encode("utf-8")
        n = len(data)
        if n < 126:
            head = bytes([0x81, n])
        elif n < 65536:
            head = bytes([0x81, 126]) + struct.pack(">H", n)
        else:
            head = bytes([0x81, 127]) + struct.pack(">Q", n)
        conn.sendall(head + data)

    def _recv_ws(self, conn):
        hdr = conn.recv(2)
        if len(hdr) < 2:
            return None
        masked = hdr[1] & 0x80
        length = hdr[1] & 0x7F
        if length == 126:
            length = struct.unpack(">H", conn.recv(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", conn.recv(8))[0]
        mask = conn.recv(4) if masked else b""
        data = bytearray()
        while len(data) < length:
            chunk = conn.recv(length - len(data))
            if not chunk:
                return None
            data.extend(chunk)
        if masked:
            data = bytearray(b ^ mask[i % 4] for i, b in enumerate(data))
        return json.loads(data.decode("utf-8"))

    def _ws_loop(self):
        self.ws_sock.settimeout(0.2)
        while not self.stop_evt.is_set():
            try:
                conn, _ = self.ws_sock.accept()
            except OSError:
                continue
            try:
                req = conn.recv(4096).decode("utf-8", "replace")
                key = ""
                for line in req.splitlines():
                    if line.lower().startswith("sec-websocket-key:"):
                        key = line.split(":", 1)[1].strip()
                accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
                conn.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n".encode())
                conn.settimeout(2.0)
                while not self.stop_evt.is_set():
                    try:
                        msg = self._recv_ws(conn)
                    except OSError:
                        break
                    if not msg:
                        break
                    mid, method = msg.get("id"), msg.get("method")
                    if method == "Page.captureScreenshot":
                        self._send_ws(conn, {"id": mid, "result": {"data": base64.b64encode(self.png).decode()}})
                    elif method == "Runtime.evaluate":
                        self._send_ws(conn, {"id": mid, "result": {"result": {"value": "Test NUI"}}})
                    elif method in ("Log.enable", "Runtime.enable"):
                        if method == "Runtime.enable":  # what happened before comes ahead of the answer
                            self._send_ws(conn, {"method": "Runtime.exceptionThrown", "params": {"exceptionDetails": {
                                "text": "Uncaught", "url": "nui://shop/app.js", "lineNumber": 11, "exception": {"description": "TypeError: x is null"}}}})
                        self._send_ws(conn, {"id": mid, "result": {}})
                        if method == "Runtime.enable":
                            self._send_ws(conn, {"method": "Runtime.consoleAPICalled", "params": {"type": "error", "args": [{"value": "boom"}]}})
            finally:
                conn.close()


class LiveUiCdp(Temp):
    def test_list_shot_eval_errors(self):
        srv = MockCdpServer()
        srv.start()
        try:
            listed = run("live", "ui", "list", "--port", srv.http_port, code=0)
            self.assertEqual(len(listed["targets"]), 1)
            shot_p = self.dir / "nui.png"
            s = run("live", "ui", "shot", "--port", srv.http_port, "--page", "shop", "--out", shot_p, code=0)
            self.assertTrue(shot_p.is_file())
            self.assertEqual(s["bytes"], len(srv.png))
            ev = run("live", "ui", "eval", "document.title", "--port", srv.http_port, code=0)
            self.assertEqual(ev["value"], "Test NUI")
            err = run("live", "ui", "errors", "--port", srv.http_port, "--seconds", 0.6, code=1)
            self.assertEqual([e["text"] for e in err["events"]], ["TypeError: x is null (nui://shop/app.js:12)", "boom"])
        finally:
            srv.close()


class DevCopyAndDeployPlan(Temp):
    def test_devcopy_skips_encrypted_and_installs_live(self):
        src = self.dir / "src_server"
        self.resource("src_server/resources/open_res", {"server.lua": "print('hi')\n", "sql/init.sql": "SELECT 1;\n"})
        self.resource("src_server/resources/locked_res", {"server.lua": "FXAP\n"})
        (self.dir / "src_server/resources/locked_res/.fxap").write_bytes(b"FXAP")
        dest = self.dir / "local_dev"
        r = run("server", "devcopy", src, "--out", dest, code=0)
        self.assertEqual(r["copied"], 1)
        self.assertEqual(r["skipped_encrypted"], ["locked_res"])
        self.assertTrue((dest / "server.cfg").is_file())
        self.assertTrue((dest / "secrets.cfg").is_file())
        self.assertTrue((dest / "resources/[dev]/forge-live/token.txt").is_file())
        cfg = (dest / "server.cfg").read_text(encoding="utf-8")
        self.assertIn("127.0.0.1:", cfg)
        self.assertIn("ensure open_res", cfg)
        self.assertNotIn("ensure locked_res", cfg)

    def test_deploy_plan_blocks_server_owned_and_stages(self):
        repo = self.dir / "repo"
        self.write("repo/.fivemforge.json", json.dumps({
            "server_owned": ["resources/wh/data/*.json"],
            "full_restart_resources": ["core"],
        }))
        self.resource("repo/resources/core", {"server.lua": "return 1\n"})
        self.resource("repo/resources/wh", {"data/edits.json": "{}\n", "client.lua": "return 1\n"})
        subprocess.run(["git", "-C", str(repo), "init"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@t.local"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "t"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True)
        # Modify both safe file and server-owned file + core
        (repo / "resources/core/server.lua").write_text("return 2\n", encoding="utf-8")
        (repo / "resources/wh/data/edits.json").write_text('{"x":1}\n', encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "change"], check=True, capture_output=True)
        stage = self.dir / "stage"
        r = run("server", "deploy-plan", repo, "--since", "HEAD~1", "--out", stage, code=0)
        self.assertTrue(r["full_restart_required"])
        self.assertIn("resources/wh/data/edits.json", r["blocked_server_owned"])
        self.assertIn("resources/core/server.lua", r["safe_files"])
        self.assertTrue((stage / "resources/core/server.lua").is_file())
        self.assertFalse((stage / "resources/wh/data/edits.json").exists())
        self.assertTrue((stage / "DEPLOY.json").is_file())


if __name__ == "__main__":
    unittest.main()
