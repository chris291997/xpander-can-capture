"""The tap-to-label page writes marks into the recorder."""
import json
import os
import sys
import threading
import unittest
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
import label_ui  # noqa: E402


class FakeRec:
    def __init__(self):
        self.marks = []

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

    def test_buttons_mark_and_stop(self):
        rec, stop = FakeRec(), threading.Event()
        server = label_ui.make_server(rec, 0, stop)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{port}"
            html = urllib.request.urlopen(base + "/").read().decode()
            self.assertIn('data-l="speed:40"', html)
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
            urllib.request.urlopen(urllib.request.Request(base + "/stop", data=b""))
            self.assertTrue(stop.is_set())
            self.assertEqual(rec.marks, ["speed:40", "speed:40"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
