import http.client
import json
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
import hud_service  # noqa: E402
import hud_sources  # noqa: E402
import sensors_web  # noqa: E402
import signals  # noqa: E402
from hud_hub import Hub  # noqa: E402


class ServerCase(unittest.TestCase):
    def setUp(self):
        self.hub = Hub()
        self.resets = []
        self.server = hud_service.make_api_server(self.hub, lambda: self.resets.append(1), 0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def get(self, path, method="GET", headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path, headers=headers or {})
        r = c.getresponse()
        return r, r.read()

    def open_events(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", "/api/events")
        return c, c.getresponse()


def read_event(resp):
    """Next SSE event as (name, data); skips keep-alive comments."""
    name, data = None, None
    while True:
        line = resp.fp.readline().decode().rstrip("\n")
        if line.startswith("event: "):
            name = line[7:]
        elif line.startswith("data: "):
            data = json.loads(line[6:])
        elif line == "" and name:
            return name, data


class ApiTest(ServerCase):
    def test_state_endpoint(self):
        self.hub.update({"speed_kmh": 10})
        r, body = self.get("/api/state")
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("Access-Control-Allow-Origin"), "*")
        self.assertEqual(json.loads(body)["values"]["speed_kmh"], 10)

    def test_events_snapshot_then_change(self):
        self.hub.update({"speed_kmh": 10})
        conn, resp = self.open_events()
        self.assertEqual(resp.getheader("Content-Type"), "text/event-stream")
        name, data = read_event(resp)
        self.assertEqual((name, data["values"]["speed_kmh"]), ("snapshot", 10))
        for _ in range(50):          # the stream subscribes right after sending the snapshot
            if self.hub.clients():
                break
            time.sleep(0.02)
        self.hub.update({"door_driver": True})
        name, data = read_event(resp)
        self.assertEqual((name, data["values"]), ("change", {"door_driver": True}))
        self.assertIn("lag_ms", data)
        conn.close()

    def test_disconnect_unsubscribes(self):
        conn, resp = self.open_events()
        read_event(resp)
        resp.close()   # the response holds the socket; both must close, as a browser tab does
        conn.close()
        deadline = time.time() + 3
        while self.hub.clients() and time.time() < deadline:
            self.hub.update({"n": time.time()})
            time.sleep(0.05)
        self.assertEqual(self.hub.clients(), 0)

    def test_fields_cover_signals_and_sensors(self):
        r, body = self.get("/api/fields")
        f = json.loads(body)
        for s in signals.SIGNALS:
            self.assertIn(s.name, f)
        for k in ("kml_instant", "gps.lat", "compass.calibrated", "cabin.temp_c", "pi.temp_c", "health.can", "health.key"):
            self.assertIn(k, f)
        self.assertEqual(f["speed_kmh"]["unit"], "km/h")

    def test_compass_reset_calls_back(self):
        r, body = self.get("/api/compass/reset", "POST")
        self.assertEqual((r.status, self.resets), (200, [1]))

    def test_test_page(self):
        r, body = self.get("/test")
        self.assertEqual(r.status, 200)
        self.assertIn(b"EventSource", body)

    def test_dashboard_is_the_home_page(self):
        r, body = self.get("/")
        self.assertEqual(r.status, 200)
        self.assertIn(b'id="hud-dashboard"', body)

    def test_web_files_have_their_types(self):
        for path, ctype in (("/web/vendor/three/three.module.min.js", "text/javascript"),
                            ("/web/vendor/three/jsm/loaders/GLTFLoader.js", "text/javascript"),
                            ("/web/xpander.glb", "model/gltf-binary")):
            r, body = self.get(path)
            self.assertEqual((path, r.status), (path, 200))
            self.assertTrue(r.getheader("Content-Type").startswith(ctype), path)
            self.assertGreater(len(body), 1000)
            self.assertEqual(r.getheader("Cache-Control"), "no-cache")   # always ask, so a pull shows at once
            self.assertTrue(r.getheader("Last-Modified"))

    def test_unchanged_web_file_is_not_sent_again(self):
        r, _ = self.get("/web/xpander.glb")
        stamp = r.getheader("Last-Modified")
        r, body = self.get("/web/xpander.glb", headers={"If-Modified-Since": stamp})
        self.assertEqual((r.status, body), (304, b""))
        r, body = self.get("/web/xpander.glb", headers={"If-Modified-Since": "Mon, 01 Jan 2001 00:00:00 GMT"})
        self.assertEqual(r.status, 200)
        self.assertGreater(len(body), 1000)
        r, _ = self.get("/web/xpander.glb", headers={"If-Modified-Since": "rubbish"})
        self.assertEqual(r.status, 200)

    def test_web_files_cannot_escape_the_folder(self):
        for path in ("/web/../hud_service.py", "/web/%2e%2e/hud_service.py", "/web/..%2Fhud_service.py",
                     "/web/vendor/../../hud_service.py", "/web/", "/web/nope.js"):
            self.assertEqual(self.get(path)[0].status, 404, path)

    def test_unknown_path_404(self):
        self.assertEqual(self.get("/nope")[0].status, 404)

    def test_starts_with_nothing_attached(self):
        rec = type("R", (), {"last_frame": None})()
        p = hud_sources.Poller(self.hub, rec, hud_sources.CarFeed(self.hub), sensors_web.GpsReader("/dev/none"),
                               sensors_web.Compass(99), sensors_web.Dht(),
                               hud_sources.CalStore("/nonexistent-dir/cal.json"),
                               health_fn=lambda: {"temp": None, "throttled": None})
        p.poll_once(time.monotonic())
        v = json.loads(self.get("/api/state")[1])["values"]
        self.assertEqual((v["health.gps"], v["health.compass"], v["health.can"], v["health.cabin"]),
                         ("no data", "missing", "stale", "stale"))


class CapturePortBusyTest(unittest.TestCase):
    def test_busy_capture_port_does_not_stop_the_service(self):
        import capture
        import socket
        busy = socket.socket()
        busy.bind(("0.0.0.0", 0))
        busy.listen()
        rec = capture.Recorder("/dev/does-not-exist", None, retry_open=True)
        try:
            self.assertIsNone(hud_service.start_capture_server(rec, busy.getsockname()[1], "/nonexistent"))
        finally:
            rec.close()
            busy.close()

class SocketTuneTest(unittest.TestCase):
    def test_stream_socket_gives_up_on_a_vanished_phone(self):
        import socket
        s = socket.socket()
        try:
            hud_service.tune_stream_socket(s)
            if hasattr(socket, "TCP_USER_TIMEOUT"):
                self.assertEqual(s.getsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT), 30000)
            self.assertEqual(s.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE), 1)
        finally:
            s.close()

class ShutdownTest(unittest.TestCase):
    def test_shutdown_closes_recording(self):
        import capture
        import gzip
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            rec = capture.Recorder("/dev/does-not-exist", None, retry_open=True)
            path = os.path.join(d, "x.log.gz")
            rec.start_recording(path)
            for i in range(3):
                rec._line(f"{i} 425 8 0000021000000000".encode(), float(i))
            hud_service.shutdown(rec, [])
            self.assertFalse(rec.recording)
            lines = gzip.open(path, "rt").read().splitlines()
            self.assertEqual([l.split()[0] for l in lines], ["F", "F", "F"])

    def test_shutdown_stops_servers(self):
        import capture
        hub = Hub()
        srv = hud_service.make_api_server(hub, lambda: None, 0)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        rec = capture.Recorder("/dev/does-not-exist", None, retry_open=True)
        hud_service.shutdown(rec, [srv])
        t.join(timeout=3)
        self.assertFalse(t.is_alive())




class HangUpTest(ServerCase):
    def test_phone_leaving_mid_download_logs_nothing(self):
        # a page reload while the 2.4 MB model is downloading must not print a traceback to the journal
        import io, socket, struct
        seen = []
        self.server.handle_error = lambda req, addr: seen.append(sys.exc_info()[0].__name__)
        for _ in range(3):
            s = socket.create_connection(("127.0.0.1", self.port))
            s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            s.sendall(b"GET /web/xpander.glb HTTP/1.1\r\nHost: x\r\n\r\n")
            s.recv(1024)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # hang up hard (RST)
            s.close()
        time.sleep(0.5)
        self.assertEqual(seen, [])


class LogDirTest(unittest.TestCase):
    def test_recordings_go_to_the_logs_repo_by_default(self):
        # the capture page's Push button commits this folder, so it must be the git repo
        a = hud_service.build_parser().parse_args([])
        self.assertEqual(a.log_dir, os.path.expanduser("~/xpander-can-logs"))


if __name__ == "__main__":
    unittest.main()
