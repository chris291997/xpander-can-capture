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


if __name__ == "__main__":
    unittest.main()
