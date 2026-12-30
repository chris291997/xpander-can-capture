import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
from hud_hub import Hub, format_sse  # noqa: E402


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class HubTest(unittest.TestCase):
    def setUp(self):
        self.fc = FakeClock()
        self.hub = Hub(clock=self.fc)
        self.c = self.hub.subscribe()

    def test_discrete_goes_out_at_once(self):
        self.hub.update({"door_driver": True})
        self.assertEqual(self.c.next_batch(0)["values"], {"door_driver": True})

    def test_bool_is_not_rate_limited(self):
        self.hub.update({"door_driver": True})
        self.c.next_batch(0)
        self.fc.t = 0.01
        self.hub.update({"door_driver": False})
        self.assertEqual(self.c.next_batch(0)["values"], {"door_driver": False})

    def test_number_first_change_immediate_then_held(self):
        self.hub.update({"speed_kmh": 10})
        self.assertEqual(self.c.next_batch(0)["values"], {"speed_kmh": 10})
        self.fc.t = 0.01
        self.hub.update({"speed_kmh": 11})
        self.fc.t = 0.02
        self.hub.update({"speed_kmh": 12})
        self.assertIsNone(self.c.next_batch(0))
        self.fc.t = 0.05
        self.assertEqual(self.c.next_batch(0)["values"], {"speed_kmh": 12})

    def test_unchanged_value_not_pushed(self):
        self.hub.update({"speed_kmh": 10})
        self.c.next_batch(0)
        self.fc.t = 1.0
        self.hub.update({"speed_kmh": 10})
        self.assertIsNone(self.c.next_batch(0))

    def test_none_is_pushed_at_once(self):
        self.hub.update({"kml_instant": 12.5})
        self.c.next_batch(0)
        self.fc.t = 0.01
        self.hub.update({"kml_instant": None})
        self.assertEqual(self.c.next_batch(0)["values"], {"kml_instant": None})

    def test_snapshot_has_values_and_ages(self):
        self.fc.t = 2.0
        self.hub.update({"speed_kmh": 10})
        self.fc.t = 2.5
        snap = self.hub.snapshot()
        self.assertEqual(snap["values"]["speed_kmh"], 10)
        self.assertAlmostEqual(snap["updated"]["speed_kmh"], 0.5)

    def test_seq_increases(self):
        self.hub.update({"a": True})
        first = self.c.next_batch(0)["seq"]
        self.hub.update({"a": False})
        self.assertEqual(self.c.next_batch(0)["seq"], first + 1)

    def test_lag_ms(self):
        self.hub.update({"door_driver": True})
        self.fc.t = 0.02
        self.assertAlmostEqual(self.c.next_batch(0)["lag_ms"], 20, places=3)

    def test_lag_ms_excludes_the_intended_hold(self):
        self.hub.update({"speed_kmh": 10})
        self.c.next_batch(0)
        self.fc.t = 0.01
        self.hub.update({"speed_kmh": 11})      # held until 0.05 on purpose
        self.fc.t = 0.06                        # read 10 ms after it was due
        self.assertAlmostEqual(self.c.next_batch(0)["lag_ms"], 10, places=3)

    def test_idle_client_is_dropped(self):
        self.hub.update({"a": True})
        self.fc.t = 11
        self.hub.update({"a": False})
        self.assertTrue(self.c.dropped)
        self.assertEqual(self.hub.clients(), 0)

    def test_quiet_waiting_client_is_not_dropped(self):
        import threading, time
        got = []
        t = threading.Thread(target=lambda: got.append(self.c.next_batch(5)))
        t.start()
        time.sleep(0.2)                         # the screen is now waiting quietly
        self.fc.t = 11                          # a quiet spell longer than idle_drop
        self.hub.update({"rpm": 800})
        self.hub.update({"speed_kmh": 0})       # lands before the screen thread wakes
        t.join(5)
        self.assertFalse(self.c.dropped)
        self.assertEqual(self.hub.clients(), 1)
        self.assertIn("rpm", got[0]["values"])

    def test_seq_is_per_screen_and_gapless(self):
        other = self.hub.subscribe()
        self.hub.update({"a": True})
        self.assertEqual(other.next_batch(0)["seq"], 1)
        self.hub.update({"a": False})
        self.assertEqual(self.c.next_batch(0)["seq"], 1)   # this screen read once, merged: no gap
        self.assertEqual(other.next_batch(0)["seq"], 2)

    def test_two_clients_independent(self):
        b = self.hub.subscribe()
        self.hub.update({"a": True})
        self.c.next_batch(0)
        self.assertEqual(b.next_batch(0)["values"], {"a": True})

    def test_unsubscribe(self):
        self.hub.unsubscribe(self.c)
        self.assertEqual(self.hub.clients(), 0)

    def test_format_sse(self):
        self.assertEqual(format_sse("change", {"a": 1}), b'event: change\ndata: {"a": 1}\n\n')
        self.assertEqual(format_sse(None, None), b": keep-alive\n\n")


if __name__ == "__main__":
    unittest.main()
