"""Logs tab: list, rename (keeping the timestamp), delete, never the running one."""
import json, os, sys, tempfile, threading, unittest, urllib.request, urllib.error
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
import label_ui  # noqa: E402


class Rec:
    def __init__(self, path):
        self.path, self.marks, self.recording = path, [], True

    def stop_recording(self):
        self.recording = False

    def mark(self, label):
        self.marks.append(label)

    def status(self):
        return "ok"


class LogsTab(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        for n in ["capture-20261227-171201.log", "capture-20261228-090000.log.gz", "notes.txt"]:
            open(os.path.join(self.d, n), "w").write("x")

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_only_logs_newest_first(self):
        names = [l["name"] for l in label_ui.list_logs(self.d)]
        self.assertEqual(names, ["capture-20261228-090000.log.gz", "capture-20261227-171201.log"])

    def test_rename_keeps_timestamp_and_extension(self):
        new = label_ui.rename_log(self.d, "capture-20261228-090000.log.gz", "Night lights #2")
        self.assertEqual(new, "capture-20261228-090000-night-lights-2.log.gz")
        again = label_ui.rename_log(self.d, new, "")  # empty name -> back to the timestamp only
        self.assertEqual(again, "capture-20261228-090000.log.gz")

    def test_bad_names_refused(self):
        for bad in ["../etc/passwd", "notes.txt", "x/y.log", ""]:
            with self.assertRaises(ValueError):
                label_ui.delete_log(self.d, bad)

    def test_endpoints_and_running_log_is_protected(self):
        cur = os.path.join(self.d, "capture-20261228-090000.log.gz")
        rec = Rec(cur)
        server = label_ui.make_server(rec, 0, self.d)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def post(path, obj):
            req = urllib.request.Request(base + path, data=json.dumps(obj).encode())
            try:
                return json.loads(urllib.request.urlopen(req).read())
            except urllib.error.HTTPError as e:
                return json.loads(e.read())
        try:
            j = json.loads(urllib.request.urlopen(base + "/logs").read())
            self.assertEqual(j["current"], "capture-20261228-090000.log.gz")
            self.assertTrue(j["logs"][0]["current"])
            self.assertFalse(post("/logs/delete", {"name": "capture-20261228-090000.log.gz"})["ok"])
            r = post("/logs/rename", {"name": "capture-20261228-090000.log.gz", "to": "wipers"})
            self.assertFalse(r["ok"])  # no renaming while it is still recording
            self.assertTrue(post("/logs/delete", {"name": "capture-20261227-171201.log"})["ok"])
            self.assertIn("stop the recording first", post("/logs/push", {})["message"])
            urllib.request.urlopen(urllib.request.Request(base + "/rec/stop", data=b""))
            j = json.loads(urllib.request.urlopen(base + "/logs").read())
            self.assertIsNone(j["current"])  # stopped: nothing is "recording now" any more
            r = post("/logs/rename", {"name": "capture-20261228-090000.log.gz", "to": "wipers"})
            self.assertEqual(r["name"], "capture-20261228-090000-wipers.log.gz")  # fine once stopped
            self.assertEqual(sorted(os.listdir(self.d)), ["capture-20261228-090000-wipers.log.gz", "notes.txt"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
