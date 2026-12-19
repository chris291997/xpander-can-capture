"""Checks capture.py only counts real frame lines from the firmware."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
try:
    import capture  # needs pyserial
except SystemExit:
    capture = None


@unittest.skipIf(capture is None, "pyserial not installed")
class IsFrame(unittest.TestCase):
    def ok(self, line):
        return capture.is_frame(line.split())

    def test_real_frames(self):
        self.assertTrue(self.ok("123456 2A0 8 0011223344556677"))
        self.assertTrue(self.ok("5 18DAF110 3 0A0B0C"))   # extended ID
        self.assertTrue(self.ok("77 7DF 0 -"))             # no data
        self.assertTrue(self.ok("77 7DF 2 R"))             # remote frame

    def test_junk(self):
        self.assertFalse(self.ok("c\\x06cusa\\xfaVu x x"))  # boot garbage, 4 words
        self.assertFalse(self.ok("ets Jun 8 2016"))
        self.assertFalse(self.ok("123 2A0 8 0011"))        # data shorter than DLC
        self.assertFalse(self.ok("123 2A 1 00"))           # 2-digit ID
        self.assertFalse(self.ok("12x 2A0 1 00"))
        self.assertFalse(self.ok("123 2A0 1 -"))           # '-' only when DLC is 0
        self.assertFalse(self.ok("123 2A0 1"))


if __name__ == "__main__":
    unittest.main()
