"""Plants known door and signal bits in a fake capture and checks analyze.py finds them."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
import analyze  # noqa: E402


def fake_capture():
    rnd = random.Random(1)
    marks, t = [], 0.0
    plan = [("baseline", "rest")]
    for _ in range(3):
        plan += [("door_fl", "open"), ("door_fl", "closed")]
    for _ in range(3):
        plan += [("door_fr", "open"), ("door_fr", "closed")]
    for _ in range(2):
        plan += [("turn_left", "on"), ("turn_left", "off")]
    for group, state in plan:
        t += 20 if group == "baseline" else 6
        marks.append((t, group, state))
    end = t + 6

    def state_at(group, when):
        s = None
        for mt, g, st in marks:
            # the action happens ~1 s before the user presses Enter
            if g == group and mt - 1.0 <= when:
                s = st
        return s

    lines = [f"M {mt:.4f} {g}:{s}" for mt, g, s in marks]
    counter = 0
    step = 0.05
    for i in range(int(end / step)):
        now = i * step
        counter = (counter + 1) & 0xFF
        # 0x100: rolling counter + checksum-ish noise (should never be picked)
        lines.append(f"F {now:.4f} 0 100 8 {counter:02X}0000000000{rnd.randrange(256):02X}00")
        # 0x2A0 byte 1: bit 3 = front left open, bit 4 = front right open
        b1 = (8 if state_at("door_fl", now) == "open" else 0) | (16 if state_at("door_fr", now) == "open" else 0)
        lines.append(f"F {now:.4f} 0 2A0 8 00{b1:02X}000000000000")
        # 0x3C0 byte 0 bit 0 = left lamp, blinking at 1.25 Hz while the signal is on
        lamp = 1 if state_at("turn_left", now) == "on" and int(now / 0.4) % 2 == 0 else 0
        lines.append(f"F {now:.4f} 0 3C0 4 {lamp:02X}000000")
    return lines


class AnalyzeTest(unittest.TestCase):
    def setUp(self):
        self.results = analyze.analyse(analyze.parse(fake_capture()))

    def best_steady(self, group):
        score, ident, k, values, _ = self.results[group]["steady"][0]
        return score, ident, analyze.bit_name(k), values

    def test_front_left_door_bit_is_found(self):
        score, ident, (byte, bit), values = self.best_steady("door_fl")
        self.assertEqual((ident, byte, bit), ("2A0", 1, 3))
        self.assertEqual(values, {"open": 1, "closed": 0})
        self.assertEqual(score, 0)

    def test_front_right_door_bit_is_found(self):
        _, ident, (byte, bit), _ = self.best_steady("door_fr")
        self.assertEqual((ident, byte, bit), ("2A0", 1, 4))

    def test_counter_is_not_a_door(self):
        for group in ("door_fl", "door_fr"):
            for score, ident, *_ in self.results[group]["steady"]:
                if ident == "100":
                    self.assertGreater(score, 0)

    def test_turn_signal_is_found_as_blinking(self):
        noisy, ident, k, on_state = self.results["turn_left"]["blinking"][0]
        self.assertEqual((ident, analyze.bit_name(k), on_state, noisy), ("3C0", (0, 0), "on", 0))


if __name__ == "__main__":
    unittest.main()
