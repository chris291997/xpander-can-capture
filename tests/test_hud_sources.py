import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
import hud_sources as hs  # noqa: E402

RADIO_OK = "radio paired=40:2B:D6:43:E0:34 pkts=9 lost=0 dup=0 restarts=0 qdrop=0 foreign=0 rssi=-34 key=free last=0s"
STATS = "stats fps=0 missed=0 buserr=0 rxerr=0 state=RUNNING kbps=500 key=on radio=paired sent=4 fail=0 drop=0 ids=hud"


class FieldTest(unittest.TestCase):
    def test_radio_ok_lost_unpaired(self):
        self.assertEqual(hs.status_fields(RADIO_OK), {"health.radio": "ok"})
        self.assertEqual(hs.status_fields(RADIO_OK.replace("last=0s", "last=5s")), {"health.radio": "lost"})
        self.assertEqual(hs.status_fields("radio paired=- pkts=0 lost=0 key=free last=0s"), {"health.radio": "unpaired"})

    def test_key_from_esp32a_stats(self):
        self.assertEqual(hs.status_fields(STATS), {"health.key": "on"})
        self.assertEqual(hs.status_fields(STATS.replace("key=on", "key=off")), {"health.key": "off"})
        self.assertNotIn("health.key", hs.status_fields(RADIO_OK))
        self.assertEqual(hs.status_fields("listening kbps=500"), {})

    def test_can_health(self):
        self.assertEqual(hs.can_health(1.0), {"health.can": "ok"})
        self.assertEqual(hs.can_health(2.5), {"health.can": "stale"})
        self.assertEqual(hs.can_health(None), {"health.can": "stale"})

    def test_key_unknown_when_esp32a_silent(self):
        self.assertEqual(hs.key_health(1.0), {})
        self.assertEqual(hs.key_health(6.0), {"health.key": "unknown"})
        self.assertEqual(hs.key_health(None), {"health.key": "unknown"})

    def test_gps_no_fix_and_fix(self):
        s = {"valid": False, "age": 0.5, "lat": None, "lon": None, "sats_used": 0, "hdop": 99.99}
        f = hs.gps_fields(s)
        self.assertEqual((f["health.gps"], f["gps.lat"], f["gps.valid"]), ("searching", None, False))
        s = {"valid": True, "age": 0.5, "lat": 13.31, "lon": 123.77, "speed_kmh": 0.1, "course": None,
             "sats_used": 12, "hdop": 0.7, "alt_m": 9.0, "utc": "173327"}
        f = hs.gps_fields(s)
        self.assertEqual((f["health.gps"], f["gps.lat"], f["gps.sats_used"], f["gps.hdop"]), ("fix", 13.31, 12, 0.7))
        self.assertEqual(hs.gps_fields({"age": 4})["health.gps"], "no data")
        self.assertEqual(hs.gps_fields({"age": None})["health.gps"], "no data")

    def test_gps_position_hidden_when_stale(self):
        f = hs.gps_fields({"valid": True, "age": 4, "lat": 13.31, "lon": 123.77})
        self.assertEqual((f["gps.lat"], f["gps.valid"]), (None, False))

    def test_compass_calibrated_threshold(self):
        f = hs.compass_fields({"xyz": (1, 2, 3), "heading": 143.4, "cal_span": [1600, 1600]})
        self.assertEqual((f["compass.heading"], f["compass.ok"], f["compass.calibrated"], f["health.compass"]),
                         (143, True, True, "ok"))
        self.assertFalse(hs.compass_fields({"xyz": (1, 2, 3), "heading": 1.0, "cal_span": [1600, 900]})["compass.calibrated"])
        f = hs.compass_fields({"xyz": None, "error": "no chip"})
        self.assertEqual((f["compass.heading"], f["compass.ok"], f["health.compass"]), (None, False, "missing"))

    def test_compass_heading_wraps_to_0(self):
        self.assertEqual(hs.compass_fields({"xyz": (1, 2, 3), "heading": 359.7, "cal_span": [0, 0]})["compass.heading"], 0)

    def test_cabin_stale(self):
        self.assertEqual(hs.cabin_fields({"temp_c": 21.1, "humidity": 57.6, "age": 3}),
                         {"cabin.temp_c": 21.1, "cabin.humidity": 57.6, "health.cabin": "ok"})
        self.assertEqual(hs.cabin_fields({"temp_c": 21.1, "humidity": 57.6, "age": 20})["health.cabin"], "stale")
        self.assertEqual(hs.cabin_fields({"temp_c": None, "humidity": None, "age": None})["health.cabin"], "stale")

    def test_pi_fields(self):
        h = {"temp": 51.2, "throttled": {"now": False, "since_boot": True, "low_volt_now": True, "low_volt_earlier": True}}
        self.assertEqual(hs.pi_fields(h), {"pi.temp_c": 51.2, "pi.throttled_now": False, "pi.low_volt_now": True})
        self.assertEqual(hs.pi_fields({"temp": None, "throttled": None}),
                         {"pi.temp_c": None, "pi.throttled_now": None, "pi.low_volt_now": None})


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def cal(span):
    return {"xmin": 0, "xmax": span, "ymin": 0, "ymax": span}


class CalStoreTest(unittest.TestCase):
    def test_calstore_saves_only_on_growth_and_interval(self):
        with tempfile.TemporaryDirectory() as d:
            fc = FakeClock()
            st = hs.CalStore(os.path.join(d, "cal.json"), clock=fc)
            self.assertIsNone(st.load())
            self.assertTrue(st.maybe_save(cal(1000)))
            self.assertFalse(st.maybe_save(cal(1000)))     # no growth
            fc.t = 10
            self.assertFalse(st.maybe_save(cal(2000)))     # grew, but within 60 s
            fc.t = 61
            self.assertTrue(st.maybe_save(cal(2000)))
            self.assertEqual(st.load(), cal(2000))
            st.clear()
            self.assertIsNone(st.load())

    def test_forced_save_ignores_the_one_minute_wait(self):
        with tempfile.TemporaryDirectory() as d:
            fc = FakeClock()
            st = hs.CalStore(os.path.join(d, "cal.json"), clock=fc)
            self.assertTrue(st.maybe_save(cal(1000)))
            fc.t = 10
            self.assertTrue(st.maybe_save(cal(2000), force=True))   # shutdown save
            self.assertEqual(st.load(), cal(2000))
            self.assertFalse(st.maybe_save(cal(2000), force=True))  # still only when it grew

    def test_save_calibration_now_writes_the_compass_turns(self):
        with tempfile.TemporaryDirectory() as d:
            st = hs.CalStore(os.path.join(d, "cal.json"), clock=FakeClock())
            st.maybe_save(cal(1000))
            compass = type("C", (), {})()
            compass.lock, compass.cal = threading.Lock(), cal(2000)
            hs.save_calibration_now(compass, st)
            self.assertEqual(st.load(), cal(2000))

    def test_empty_calibration_is_not_saved(self):
        with tempfile.TemporaryDirectory() as d:
            st = hs.CalStore(os.path.join(d, "cal.json"))
            self.assertFalse(st.maybe_save({"xmin": 1e9, "xmax": -1e9, "ymin": 1e9, "ymax": -1e9}))

    def test_unreadable_file_loads_as_none(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "cal.json")
            open(p, "w").write("{broken")
            self.assertIsNone(hs.CalStore(p).load())


import threading  # noqa: E402
import signals  # noqa: E402


def frame(*b):
    return bytes(b) + bytes(8 - len(b))


class RecHub:
    """Records every hub.update and keeps the merged values."""
    def __init__(self):
        self.calls, self.values = [], {}

    def update(self, values):
        self.calls.append(dict(values))
        self.values.update(values)

    def clients(self):
        return 0


class Fake:
    def __init__(self, state):
        self._state = state
        self.lock = threading.Lock()
        self.cal = {"xmin": 1e9, "xmax": -1e9, "ymin": 1e9, "ymax": -1e9}

    def state(self):
        return self._state

    def reset_cal(self):
        self.cal = {"xmin": 1e9, "xmax": -1e9, "ymin": 1e9, "ymax": -1e9}


class CarFeedTest(unittest.TestCase):
    FRAMES = [(0.0, 0x215, frame(0x2A, 0x44)), (0.1, 0x425, frame(0, 0b011, 0x01)),
              (0.2, 0x425, frame(0, 0, 0x02)), (0.3, 0x425, frame(0, 0, 0x02)), (0.4, 0x215, frame(0x10, 0x00))]

    def test_carfeed_door_change_reaches_hub(self):
        hub = RecHub()
        feed = hs.CarFeed(hub)
        feed.on_frame(0.0, 0x425, frame(0, 0b011, 0x01))
        self.assertTrue(hub.values["door_driver"])

    def test_carfeed_matches_plain_decoder(self):
        hub, plain = RecHub(), signals.Decoder()
        feed = hs.CarFeed(hub)
        for t, i, d in self.FRAMES:
            feed.on_frame(t, i, d)
            plain.feed(t, i, d)
        for k, v in plain.values.items():
            self.assertEqual(hub.values.get(k), v, k)

    def test_carfeed_status_line(self):
        hub, fc = RecHub(), FakeClock()
        feed = hs.CarFeed(hub, clock=fc)
        feed.on_status("radio paired=- pkts=0 key=free last=0s")
        self.assertEqual(hub.values["health.radio"], "unpaired")
        self.assertIsNone(feed.last_stats)
        fc.t = 7.0
        feed.on_status(STATS)
        self.assertEqual((hub.values["health.key"], feed.last_stats), ("on", 7.0))


class PollerTest(unittest.TestCase):
    def make(self, tmp, cal_saved=None):
        self.hub = RecHub()
        self.rec = type("R", (), {"last_frame": None})()
        self.feed = hs.CarFeed(self.hub)
        self.gps = Fake({"valid": False, "age": 0.5})
        self.compass = Fake({"xyz": (1, 2, 3), "heading": 10.0, "cal_span": [0, 0]})
        self.dht = Fake({"temp_c": 21.0, "humidity": 50.0, "age": 1})
        self.store = hs.CalStore(os.path.join(tmp, "cal.json"))
        if cal_saved:
            self.store.maybe_save(cal_saved)
            self.store = hs.CalStore(os.path.join(tmp, "cal.json"))
        self.health_calls = 0

        def health():
            self.health_calls += 1
            return {"temp": 50.0, "throttled": None}
        return hs.Poller(self.hub, self.rec, self.feed, self.gps, self.compass, self.dht, self.store, health_fn=health)

    def test_poller_round(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.make(d)
            p.poll_once(100.0)
            for k in ("health.can", "health.gps", "compass.heading", "cabin.temp_c", "pi.temp_c"):
                self.assertIn(k, self.hub.values)
            p.poll_once(101.0)
            self.assertEqual(self.health_calls, 1)          # Pi health only every 3 s
            p.poll_once(103.1)
            self.assertEqual(self.health_calls, 2)

    def test_poller_can_age_from_recorder(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.make(d)
            self.rec.last_frame = 99.5
            p.poll_once(100.0)
            self.assertEqual(self.hub.values["health.can"], "ok")

    def test_poller_key_unknown_after_silence(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.make(d)
            self.feed.last_stats = 94.0
            p.poll_once(100.0)
            self.assertEqual(self.hub.values["health.key"], "unknown")
            self.feed.last_stats = 99.0
            self.hub.values.pop("health.key")
            p.poll_once(100.1)
            self.assertNotIn("health.key", self.hub.values)

    def test_poller_saves_calibration(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.make(d)
            self.compass.cal = cal(2000)
            p.poll_once(100.0)
            self.assertEqual(self.store.load(), cal(2000))

    def test_poller_loads_saved_calibration(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.make(d, cal_saved=cal(1800))
            p.load_calibration()
            self.assertEqual(self.compass.cal, cal(1800))

    def test_reset_compass_clears_file(self):
        with tempfile.TemporaryDirectory() as d:
            self.make(d, cal_saved=cal(1800))
            self.compass.cal = cal(1800)
            hs.reset_compass(self.compass, self.store)
            self.assertEqual(self.compass.cal["xmax"], -1e9)
            self.assertIsNone(self.store.load())


class PollerErrorTest(unittest.TestCase):
    def test_repeated_error_printed_once(self):
        import contextlib, io
        with tempfile.TemporaryDirectory() as d:
            t = PollerTest()
            p = t.make(d)
            t.compass.state = lambda: 1 / 0
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                for i in range(20):
                    p.poll_safely(100.0 + i)
            self.assertEqual(out.getvalue().count("poller error"), 1)

class MinorFixTest(unittest.TestCase):
    def test_radio_health_from_silence_and_port(self):
        self.assertEqual(hs.radio_health(False, 0.5), {"health.radio": "no port"})
        self.assertEqual(hs.radio_health(True, None), {"health.radio": "lost"})
        self.assertEqual(hs.radio_health(True, 4.0), {"health.radio": "lost"})
        self.assertEqual(hs.radio_health(True, 1.0), {})       # fresh: the status line decides

    def test_poller_marks_radio_lost_when_esp32b_goes_quiet(self):
        with tempfile.TemporaryDirectory() as d:
            t = PollerTest(); p = t.make(d)
            t.rec.connected = True
            fc = FakeClock(); t.feed.clock = fc
            fc.t = 90.0; t.feed.on_status(RADIO_OK)
            self.assertEqual(t.hub.values["health.radio"], "ok")
            p.poll_once(100.0)
            self.assertEqual(t.hub.values["health.radio"], "lost")

    def test_key_status_and_key_check_do_not_interleave(self):
        gate, entered = threading.Event(), threading.Event()
        class SlowHub(RecHub):
            def update(self, values):
                if values.get("health.key") == "on":
                    entered.set(); gate.wait(2)
                super().update(values)
        hub = SlowHub()
        feed = hs.CarFeed(hub)
        a = threading.Thread(target=feed.on_status, args=(STATS,)); a.start()
        entered.wait(2)
        b = threading.Thread(target=lambda: feed.key_check(feed.clock())); b.start()
        b.join(0.3)
        self.assertTrue(b.is_alive())          # waits for the status line to finish
        gate.set(); a.join(2); b.join(2)
        self.assertEqual(hub.values["health.key"], "on")   # fresh stats: no 'unknown' after it

    def test_calibration_saved_under_compass_lock(self):
        with tempfile.TemporaryDirectory() as d:
            t = PollerTest(); p = t.make(d)
            seen = []
            real = t.store.maybe_save
            t.store.maybe_save = lambda cal: (seen.append(t.compass.lock.locked()), real(cal))[1]
            p.poll_once(100.0)
            self.assertEqual(seen, [True])

    def test_negative_age_is_stale(self):
        self.assertEqual(hs.gps_fields({"valid": True, "age": -5, "lat": 1.0})["health.gps"], "no data")
        self.assertEqual(hs.cabin_fields({"temp_c": 20, "humidity": 50, "age": -5})["health.cabin"], "stale")
        self.assertEqual(hs.can_health(-1.0), {"health.can": "stale"})

if __name__ == "__main__":
    unittest.main()


class TripLogTest(unittest.TestCase):
    """One health line a minute in the service log, so a drive can be read back afterwards."""

    def make(self):
        self.lines, self.cpu = [], [0.0]
        self.feed = type("F", (), {"frames": 0})()
        return hs.TripLog(self.feed, cpu=lambda: self.cpu[0], out=self.lines.append)

    def test_first_tick_only_starts_the_minute(self):
        t = self.make()
        t.tick(0.0, clients=1)
        self.assertEqual(self.lines, [])

    def test_line_after_a_minute(self):
        t = self.make()
        t.tick(0.0, clients=1)
        t.note_pi({"temp": 48.0, "throttled": {"now": False, "low_volt_now": False}})
        t.note_pi({"temp": 52.5, "throttled": {"now": False, "low_volt_now": False}})
        self.feed.frames = 6000
        self.cpu[0] = 1.8
        t.tick(30.0, clients=1)
        self.assertEqual(self.lines, [])
        t.tick(60.0, clients=2)
        self.assertEqual(self.lines, ["trip: pi max 52.5C, cpu 3.0%, car 100 frames/s, screens 2, power ok"])

    def test_problems_in_the_minute_are_named_then_cleared(self):
        t = self.make()
        t.tick(0.0, clients=0)
        t.note_pi({"temp": 70.0, "throttled": {"now": True, "low_volt_now": True}})
        t.note_pi({"temp": 60.0, "throttled": {"now": False, "low_volt_now": False}})
        t.tick(60.0, clients=0)
        t.note_pi({"temp": 55.0, "throttled": None})
        t.tick(120.0, clients=0)
        self.assertEqual(self.lines, [
            "trip: pi max 70.0C, cpu 0.0%, car 0 frames/s, screens 0, LOW POWER, SLOWED DOWN",
            "trip: pi max 55.0C, cpu 0.0%, car 0 frames/s, screens 0, power ok"])

    def test_no_temperature_reading(self):
        t = self.make()
        t.tick(0.0, clients=0)
        t.tick(60.0, clients=0)
        self.assertIn("pi max ?C", self.lines[0])

    def test_carfeed_counts_frames(self):
        feed = hs.CarFeed(RecHub())
        feed.on_frame(0.0, 0x425, frame(0, 0b011, 0x01))
        feed.on_frame(0.1, 0x999, b"\0" * 8)
        self.assertEqual(feed.frames, 2)

    def test_poller_feeds_the_trip_log(self):
        with tempfile.TemporaryDirectory() as d:
            pt = PollerTest()
            p = pt.make(d)
            lines = []
            p.trip = hs.TripLog(pt.feed, cpu=lambda: 0.0, out=lines.append)
            p.poll_once(0.0)
            p.poll_once(61.0)
            self.assertEqual(len(lines), 1)
            self.assertIn("pi max 50.0C", lines[0])
