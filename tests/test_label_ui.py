"""The tap-to-label page writes marks into the recorder."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
import label_ui  # noqa: E402


class FakeRec:
    def __init__(self):
        self.marks = []
        self.recording = True
        self.path = "/tmp/capture-x.log.gz"

    def stop_recording(self):
        self.recording = False

    def start_recording(self, path):
        self.recording, self.path = True, path

    def mark(self, label):
        self.marks.append(label)

    def status(self):
        return "frames=1 ids=1"


class LabelUi(unittest.TestCase):
    def test_clean_label(self):
        self.assertEqual(label_ui.clean_label(" KmL:14.5 "), "kml:14.5")
        self.assertEqual(label_ui.clean_label("fuel: 3 bars"), "fuel:_3_bars")
        self.assertEqual(label_ui.clean_label("a<b>c;rm"), "abcrm")
        self.assertEqual(label_ui.clean_label("::"), "")

    def test_pi_health_reads_temperature(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "temp")
            open(p, "w").write("67250\n")
            self.assertEqual(label_ui.pi_health(p)["temp"], 67.2)
            self.assertIsNone(label_ui.pi_health(os.path.join(d, "missing"))["temp"])

    def test_pi_health_reads_throttled_from_the_kernel_file(self):
        # no vcgencmd program per check: the firmware's own sysfs file, hex like "50005"
        with tempfile.TemporaryDirectory() as d:
            t = os.path.join(d, "temp"); open(t, "w").write("50000\n")
            th = os.path.join(d, "get_throttled"); open(th, "w").write("50005\n")
            h = label_ui.pi_health(t, throttled_file=th)
            self.assertEqual(h["throttled"], {"now": True, "since_boot": True,
                                              "low_volt_now": True, "low_volt_earlier": True})

    def test_buttons_mark_and_stop(self):
        rec = FakeRec()
        server = label_ui.make_server(rec, 0, new_path=lambda: "/tmp/capture-new.log.gz")
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{port}"
            html = urllib.request.urlopen(base + "/").read().decode()
            self.assertIn('data-l="fuel:full"', html)
            r = json.loads(urllib.request.urlopen(urllib.request.Request(base + "/mark", data=b"speed:40")).read())
            self.assertEqual(r, {"ok": True, "label": "speed:40"})
            st = json.loads(urllib.request.urlopen(base + "/status").read())
            self.assertEqual(st["marks"], 1)
            self.assertIn("temp", st["pi"])
            self.assertEqual(st["counts"], {"speed:40": 1})
            urllib.request.urlopen(urllib.request.Request(base + "/mark", data=b"speed:40"))
            st = json.loads(urllib.request.urlopen(base + "/status").read())
            self.assertEqual(st["counts"], {"speed:40": 2})
            self.assertIn('data-g="3"', html)  # Lights buttons aim for 3 taps
            self.assertTrue(st["recording"])
            post = lambda path, data=b"": urllib.request.urlopen(urllib.request.Request(base + path, data=data))
            post("/rec/stop")
            self.assertFalse(rec.recording)
            self.assertFalse(json.loads(urllib.request.urlopen(base + "/status").read())["recording"])
            with self.assertRaises(urllib.error.HTTPError):  # no marks while stopped
                post("/mark", b"speed:50")
            r = json.loads(post("/rec/start").read())
            self.assertEqual(r["name"], "capture-new.log.gz")
            st = json.loads(urllib.request.urlopen(base + "/status").read())
            self.assertEqual((st["recording"], st["marks"], st["counts"]), (True, 0, {}))  # fresh counters
            self.assertEqual(rec.marks, ["speed:40", "speed:40"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()


class CanIndicatorTest(unittest.TestCase):
    """The page's live CAN chip: red when no frames arrive (the 2026-12-28 drive had none)."""

    def _status(self, srv):
        port = srv.server_address[1]
        return json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/status").read())["can"]

    def test_no_frames_then_frames(self):
        import time
        rec = FakeRec()
        rec.total, rec.last_frame = 0, None
        srv = label_ui.make_server(rec, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            self.assertIsNone(self._status(srv)["age"])  # nothing yet → page shows NO CAN DATA
            time.sleep(1.0)
            rec.total, rec.last_frame = 1900, time.monotonic()
            can = self._status(srv)
            self.assertLess(can["age"], 1)
            self.assertGreater(can["fps"], 1000)
        finally:
            srv.shutdown(); srv.server_close()
