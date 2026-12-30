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

    def get(self, path, method="GET"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path)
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
        r, body = self.get("/")
        self.assertEqual(r.status, 200)
        self.assertIn(b"EventSource", body)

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


if __name__ == "__main__":
    unittest.main()
