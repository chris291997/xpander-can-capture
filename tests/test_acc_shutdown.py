"""The ignition-off shutdown decision."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
import acc_shutdown  # noqa: E402


class AccWatchTest(unittest.TestCase):
    def test_desk_pi_never_shuts_down(self):
        w = acc_shutdown.AccWatch(hold=10)
        self.assertFalse(any(w.update(t, True) for t in range(0, 120)))  # HIGH from boot, key never seen on

    def test_key_off_for_hold_seconds(self):
        w = acc_shutdown.AccWatch(hold=10)
        w.update(0, False)                       # key on
        self.assertFalse(w.update(1, True))      # key off
        self.assertFalse(w.update(10.5, True))
        self.assertTrue(w.update(11, True))

    def test_cranking_dip_is_ignored(self):
        w = acc_shutdown.AccWatch(hold=10)
        w.update(0, False)
        w.update(1, True)                        # ACC drops while cranking...
        w.update(3, False)                       # ...and comes back
        self.assertFalse(w.update(12, True))     # timer restarted at 12
        self.assertFalse(w.update(21, True))
        self.assertTrue(w.update(22, True))

    def test_unreadable_pin_does_nothing(self):
        w = acc_shutdown.AccWatch(hold=10)
        w.update(0, False)
        self.assertFalse(any(w.update(t, None) for t in range(1, 60)))


if __name__ == "__main__":
    unittest.main()
