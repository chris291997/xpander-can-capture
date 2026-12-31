"""The CAN decoder (signals.py) and the log replay (replay.py)."""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
import replay  # noqa: E402
import signals  # noqa: E402


def frame(*b):
    return bytes(b) + bytes(8 - len(b))


class DecodeTest(unittest.TestCase):
    def test_speed(self):
        d = signals.Decoder()
        self.assertEqual(d.feed(0, 0x215, frame(0x2A, 0x44))["speed_kmh"], 84.53)

    def test_doors_and_lock(self):
        d = signals.Decoder()
        ch = d.feed(0, 0x425, frame(0, 0b011, 0x01))
        self.assertTrue(ch["door_driver"])
        self.assertTrue(ch["door_any"])
        self.assertFalse(ch["door_passenger"])
        self.assertEqual(ch["lock"], "locked")
        self.assertNotIn("lock", d.feed(1, 0x425, frame(0, 0, 0x02)))     # one frame isn't enough
        self.assertEqual(d.feed(1.1, 0x425, frame(0, 0, 0x02))["lock"], "unlocked")

    def test_one_frame_glitch_is_ignored(self):
        d = signals.Decoder()
        d.feed(0, 0x418, frame(ord("D")))
        d.feed(0.1, 0x418, frame(0x1F))                 # not a gear at all
        d.feed(0.2, 0x418, frame(ord("R")))             # one stray R
        d.feed(0.3, 0x418, frame(ord("D")))
        self.assertEqual(d.values["gear"], "D")
        d.feed(0.35, 0x315, frame(0, 0, 0))
        d.feed(0.4, 0x315, frame(0, 0, 0x10))           # 70 ms right-stalk blip, as in the capture
        d.feed(0.5, 0x315, frame(0, 0, 0))
        self.assertFalse(d.values["turn_right"])

    def test_sim_lamps_blink_with_the_stalk(self):
        import replay_web
        car = replay_web.SimCar()
        car.set("turn_left", True)
        seen = set()
        for k in range(10):                             # 1 s at 10 frames a second
            car.tick(k / 10)
            seen.add(bool(car.frames[0x315][4] & 0x02))
            self.assertFalse(car.frames[0x315][4] & 0x04)
        self.assertEqual(seen, {True, False})

    def test_fuel_pct_and_coasting(self):
        d = signals.Decoder()
        d.feed(0, 0x154, frame(102, 102))
        self.assertEqual(d.values["fuel_pct"], 42)
        d.feed(0, 0x215, frame(0x19, 0x00))             # 50 km/h
        d.feed(0, 0x210, frame(0, 0, 0))                # foot off
        d.feed(0, 0x608, frame(0, 0, 0, 0, 0, 0, 5))    # fuel cut
        self.assertTrue(d.values["coasting"])
        d.feed(1, 0x608, frame(0, 0, 0, 0, 0, 0x01, 0x80))  # 3.84 L/h
        self.assertFalse(d.values["coasting"])

    def test_front_door_is_not_a_rear_door(self):
        d = signals.Decoder()
        ch = d.feed(0, 0x425, frame(0, 0b101))          # passenger + shared bit
        self.assertTrue(ch["door_passenger"])
        self.assertFalse(ch["door_rear"])
        out = io.StringIO()
        p = replay.Printer(out=out)
        for n, v in ch.items():
            p.change(0, n, v)
        self.assertNotIn("Some door", out.getvalue())   # the raw shared bit is not printed

    def test_only_changes_are_returned(self):
        d = signals.Decoder()
        d.feed(0, 0x608, frame(129))
        self.assertNotIn("coolant_c", d.feed(1, 0x608, frame(129)))
        self.assertEqual(d.values["coolant_c"], 89)

    def test_gear_rpm_at(self):
        d = signals.Decoder()
        d.feed(0, 0x418, frame(ord("D"), 0, 120))
        d.feed(0, 0x308, frame(0, 0x02, 0xD0))
        self.assertEqual((d.values["gear"], d.values["at_c"], d.values["rpm"]), ("D", 80, 720))

    def test_short_frames_are_ignored(self):
        d = signals.Decoder()
        self.assertEqual(d.feed(0, 0x215, b"\x2A"), {})

    def test_trip_distance_fuel_and_kml(self):
        d = signals.Decoder()
        speed, flow = frame(0x19, 0x00), frame(0, 0, 0, 0, 0, 0x01, 0xF4)   # 50 km/h, 5.00 L/h
        for k in range(36001):                                               # one hour at 10 Hz
            d.feed(k / 10, 0x215, speed)
            d.feed(k / 10, 0x608, flow)
        self.assertAlmostEqual(d.values["trip_km"], 50, delta=0.1)
        self.assertAlmostEqual(d.values["trip_l"], 5, delta=0.01)
        self.assertEqual(d.values["kml_trip"], 10.0)
        self.assertEqual(d.values["kml_instant"], 10.0)

    def test_dash_speed_matches_the_cars_own_dash(self):
        # measured 2026-12-28: dash 90 at a true 84.5 km/h, dash 50 at a true 47.6 km/h
        for raw, dash in ((0x2A40, 90), (0x17CD, 50), (0, 0)):
            d = signals.Decoder()
            d.feed(0, 0x215, frame(raw >> 8, raw & 0xFF))
            self.assertEqual(d.values["speed_dash_kmh"], dash)

    def test_gaps_dont_count(self):
        d = signals.Decoder()
        d.feed(0, 0x215, frame(0x19, 0x00))
        d.feed(60, 0x215, frame(0x19, 0x00))        # a minute of lost data
        self.assertEqual(d.trip_km, 0)

    def test_coasting_kml_is_none(self):
        d = signals.Decoder()
        d.feed(0, 0x215, frame(0x19, 0x00))
        d.feed(0, 0x608, frame(0, 0, 0, 0, 0, 0, 5))   # 0.05 L/h: fuel cut
        self.assertIsNone(d.values["kml_instant"])

    def test_parse_frame_line(self):
        self.assertEqual(signals.parse_frame_line("F 1.5 9 3AC 8 0000800000000000"), (1.5, 0x3AC, bytes.fromhex("0000800000000000")))
        self.assertIsNone(signals.parse_frame_line("M 1.5 door:open"))
        self.assertIsNone(signals.parse_frame_line("F 1.5 9 3AC 8 zz"))


class ReplayTest(unittest.TestCase):
    LOG = ["I 0.0 stats fps=1\n",
           "F 10.0 1 425 8 0000000000000000\n",
           "M 11.0 door_fl:open\n",
           "F 11.2 2 425 8 0003000000000000\n",
           "F 11.3 2 425 8 0003000000000000\n",
           "F 12.0 3 215 8 0A00000000000000\n",
           "F 12.1 4 215 8 0A20000000000000\n"]

    def test_prints_changes_and_marks(self):
        out = io.StringIO()
        dec, stats = replay.replay(self.LOG, replay.Printer({"door_driver", "speed_kmh"}, out))
        text = out.getvalue()
        self.assertIn("── mark: door_fl:open", text)
        self.assertIn("Driver door open", text)
        self.assertIn("ON", text)
        self.assertEqual(text.count("Speed"), 1)     # 20.0 -> 20.25 km/h is under the 1 km/h step
        self.assertEqual((stats["frames"], stats["marks"]), (5, 1))

    def test_summary(self):
        dec, stats = replay.replay(self.LOG)
        out = io.StringIO()
        replay.print_summary(dec, stats, out)
        self.assertIn("turned on 1×", out.getvalue())
        self.assertIn("not seen", out.getvalue())



class SimulatorTest(unittest.TestCase):
    """Every simulated value must come back out of the decoder unchanged."""

    def decode(self, car):
        d = signals.Decoder()
        for can_id, f in car.frames.items():
            d.feed(0, can_id, bytes(f))
        return d.values

    def test_round_trip(self):
        import replay_web
        car = replay_web.SimCar()
        for name, kind in [(n, e[1]) for n, e in replay_web.ENCODE.items() if n not in ("door_rear", "lamp_left", "lamp_right")]:
            want = True if kind == "bit" else {"speed_kmh": 72.5, "rpm": 2400, "pedal_pct": 40, "coolant_c": 92,
                                               "fuel_lph": 6.3, "at_c": 75, "fuel_level_raw": 140, "range_km": 270,
                                       "odometer_km": 40692.3, "kml_dash": 9.8}[name]
            car.set(name, want)
            self.assertEqual(self.decode(car)[name], want, name)
        for g in "PRND2L":
            car.set("gear", g)
            self.assertEqual(self.decode(car)["gear"], g)
        car.set("lock", "locked")
        self.assertEqual(self.decode(car)["lock"], "locked")

    def test_rear_door_only_sets_the_shared_bit(self):
        import replay_web
        car = replay_web.SimCar()
        car.set("door_rear", True)
        v = self.decode(car)
        self.assertEqual((v["door_any"], v["door_driver"], v["door_passenger"], v["door_rear"]), (True, False, False, True))
        car.set("door_rear", False)
        self.assertFalse(self.decode(car)["door_any"])



class NewSignalsTest(unittest.TestCase):
    """Bytes copied from the 2026-12-29 drive: dash showed 40,668 km, 8.4 km/L, parking brake on."""

    def test_real_frames(self):
        d = signals.Decoder()
        for t in (0.0, 0.1):                       # on/off signals need 2 frames in a row
            d.feed(t, 0x154, bytes.fromhex("878700000e06349a"))
            d.feed(t, 0x152, bytes.fromhex("0054006b000d0017"))
            d.feed(t, 0x34A, bytes.fromhex("1100010000000000"))
        v = d.values
        self.assertEqual(v["odometer_km"], 40668.2)
        self.assertEqual(v["kml_dash"], 8.4)
        self.assertTrue(v["parking_brake"])

if __name__ == "__main__":
    unittest.main()


class FuelScaleTest(unittest.TestCase):
    # refuel 2026-12-31: dash at 1/4 read 84, a full tank (pump clicked off) read 164
    def test_full_tank_is_100(self):
        self.assertEqual(signals.fuel_pct(164), 100)

    def test_quarter_tank_is_25(self):
        self.assertEqual(signals.fuel_pct(84), 25)

    def test_clamped_to_0_100(self):
        self.assertEqual(signals.fuel_pct(40), 0)
        self.assertEqual(signals.fuel_pct(200), 100)


class AcTest(unittest.TestCase):
    """349 byte 0 is the A/C compressor: 0x02 parked, 0x01 while driving, and it cycles off for ~7 s
    at a time with the A/C still on (capture 2026-12-29 'avg'). The A/C light must stay on through that."""

    def feed(self, d, t, b0):
        d.feed(t, 0x349, frame(b0, 0, 0, 0, 0, 0, 0, 0))

    def test_driving_bit_counts_as_on(self):
        d = signals.Decoder()
        for i in range(5):
            self.feed(d, i * 0.2, 0x01)
        self.assertIs(d.values.get("ac"), True)

    def test_stays_on_through_compressor_cycling(self):
        d = signals.Decoder()
        t = 0.0
        for _ in range(5):
            self.feed(d, t, 0x01); t += 0.2
        while t < 8.0:                       # compressor off for ~7 s
            self.feed(d, t, 0x00); t += 0.2
        self.assertIs(d.values.get("ac"), True)

    def test_stays_on_through_the_longest_pause_seen(self):
        # longest compressor pause on the 2026-12-29 drive: 10 s
        d = signals.Decoder()
        t = 0.0
        for _ in range(5):
            self.feed(d, t, 0x01); t += 0.2
        end = t + 10.0
        while t < end:
            self.feed(d, t, 0x00); t += 0.2
        self.assertIs(d.values.get("ac"), True)

    def test_off_within_12_s_of_switching_off(self):
        d = signals.Decoder()
        t = 0.0
        for _ in range(5):
            self.feed(d, t, 0x02); t += 0.2
        end = t + 12.0
        while t < end:
            self.feed(d, t, 0x00); t += 0.2
        self.assertIs(d.values.get("ac"), False)

    def test_off_after_a_long_quiet_spell(self):
        d = signals.Decoder()
        t = 0.0
        for _ in range(5):
            self.feed(d, t, 0x02); t += 0.2
        while t < 25.0:
            self.feed(d, t, 0x00); t += 0.2
        self.assertIs(d.values.get("ac"), False)
