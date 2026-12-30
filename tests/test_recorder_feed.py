import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
import capture


def bare_recorder(path):
    """A Recorder with no serial port, for feeding bytes by hand."""
    import threading
    r = capture.Recorder.__new__(capture.Recorder)
    r.out = open(path, "w")
    r.lock = threading.Lock()
    r.frames, r.ids, r.last_status, r.status_lines = 0, set(), "", 0
    r.total, r.last_frame = 0, None
    r.on_frame = r.on_status = None
    r.frame_ids = None
    r._cb_errors = set()
    return r


class FeedTest(unittest.TestCase):
    def test_lines_split_across_chunks(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.log")
            r = bare_recorder(p)
            data = b"123 425 8 0000021000000000\n# stats fps=1 kbps=500\n456 315 8 0011223344556677\n"
            buf = b""
            for i in range(0, len(data), 7):  # awkward 7-byte chunks cut lines anywhere
                buf = r._feed(buf + data[i:i + 7], 1.0)
            r.out.close()
            self.assertEqual(buf, b"")
            self.assertEqual(r.frames, 2)
            self.assertEqual(r.ids, {"425", "315"})
            self.assertEqual(r.last_status, "stats fps=1 kbps=500")
            lines = open(p).read().splitlines()
            self.assertEqual([l.split()[0] for l in lines], ["F", "I", "F"])
            self.assertTrue(lines[0].endswith("123 425 8 0000021000000000"))

    def test_unfinished_tail_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            r = bare_recorder(os.path.join(d, "x.log"))
            tail = r._feed(b"123 425 8 00000210000", 1.0)
            self.assertEqual(tail, b"123 425 8 00000210000")
            self.assertEqual(r.frames, 0)
            r.out.close()


class StopStartTest(unittest.TestCase):
    def test_stop_closes_and_start_opens_a_new_file(self):
        with tempfile.TemporaryDirectory() as d:
            r = bare_recorder(os.path.join(d, "a.log"))
            r.path = os.path.join(d, "a.log")
            r._feed(b"1 425 8 0000021000000000\n", 1.0)
            r.stop_recording()
            self.assertFalse(r.recording)
            r._feed(b"2 425 8 0000021000000000\n", 2.0)  # bus keeps arriving: not written
            r.mark("x:y")
            self.assertEqual(open(os.path.join(d, "a.log")).read().count("\n"), 1)
            b = os.path.join(d, "b.log.gz")
            self.assertTrue(r.start_recording(b))
            self.assertFalse(r.start_recording(os.path.join(d, "c.log.gz")))  # already recording
            r._feed(b"3 315 8 0011223344556677\n", 3.0)
            r.stop_recording()
            import analyze
            self.assertEqual([l.split()[3] for l in analyze.read_log_lines(b)], ["315"])
            self.assertEqual(r.path, b)


class CallbackTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.r = bare_recorder(os.path.join(self.d.name, "x.log"))

    def tearDown(self):
        self.r.out.close()
        self.d.cleanup()

    def test_on_frame_gets_id_and_bytes(self):
        got = []
        self.r.on_frame = lambda t, i, d: got.append((t, i, d))
        self.r._line(b"123456 1A3 8 0011223344556677", 5.0)
        self.assertEqual(got, [(5.0, 0x1A3, bytes.fromhex("0011223344556677"))])

    def test_on_status_gets_text(self):
        got = []
        self.r.on_status = got.append
        self.r._line(b"# radio paired=- last=0s", 1.0)
        self.assertEqual(got, ["radio paired=- last=0s"])

    def test_remote_frame_is_counted_but_not_passed_on(self):
        got = []
        self.r.on_frame = lambda *a: got.append(a)
        self.r._line(b"1 425 8 R", 1.0)
        self.assertEqual((self.r.frames, got), (1, []))

    def test_callback_error_does_not_stop_reader(self):
        def boom(*a):
            raise ValueError("bad")
        self.r.on_frame = boom
        self.r._line(b"1 425 8 0000021000000000", 1.0)
        self.r._line(b"2 425 8 0000021000000000", 2.0)
        self.assertEqual(self.r.frames, 2)


class FrameFilterTest(unittest.TestCase):
    def test_only_wanted_ids_reach_on_frame(self):
        d = tempfile.mkdtemp()
        r = bare_recorder(os.path.join(d, "x.log"))
        self.addCleanup(r.out.close)
        got = []
        r.on_frame = lambda t, i, d: got.append(i)
        r.frame_ids = {0x425}
        r._line(b"1 1A3 8 0011223344556677", 1.0)
        r._line(b"2 425 8 0011223344556677", 2.0)
        self.assertEqual((got, r.frames), ([0x425], 2))

class RetryOpenTest(unittest.TestCase):
    def test_retry_open_missing_port_does_not_raise(self):
        r = capture.Recorder("/dev/does-not-exist", None, retry_open=True)
        try:
            self.assertFalse(r.connected)
            r.send("x")  # ignored while closed
        finally:
            r.close()

    def test_missing_port_still_raises_without_retry(self):
        with self.assertRaises(Exception):
            capture.Recorder("/dev/does-not-exist", None)


if __name__ == "__main__":
    unittest.main()
