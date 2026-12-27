import gzip, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
import analyze, capture

LINES = "".join(f"F {i * 0.01:.4f} {i} 425 8 00000210000000{i % 10:02d}\n" for i in range(2000))


class GzipLogTest(unittest.TestCase):
    def test_writer_and_reader_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.log.gz")
            f = capture.open_log_for_writing(p)
            f.write(LINES)
            f.close()
            self.assertEqual("".join(analyze.read_log_lines(p)), LINES)
            self.assertLess(os.path.getsize(p), len(LINES) / 5)  # really compressed

    def test_plain_log_still_reads(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.log")
            open(p, "w").write(LINES)
            self.assertEqual("".join(analyze.read_log_lines(p)), LINES)

    def test_cut_short_gz_keeps_what_was_flushed(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.log.gz")
            f = capture.open_log_for_writing(p)
            f.write(LINES[:len(LINES) // 2])
            f.flush()  # the recorder does this every ~5 s
            f.write(LINES[len(LINES) // 2:])  # still in memory, not flushed
            at_cut = open(p, "rb").read()  # what is on the SD card if power dies now
            f.close()
            open(p, "wb").write(at_cut)
            got = "".join(analyze.read_log_lines(p))
            flushed = LINES[:len(LINES) // 2]
            whole_lines = flushed[:flushed.rindex("\n") + 1]
            self.assertEqual(got, whole_lines)  # everything flushed, minus the half-written line

if __name__ == "__main__":
    unittest.main()
