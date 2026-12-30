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

    def test_empty_calibration_is_not_saved(self):
        with tempfile.TemporaryDirectory() as d:
            st = hs.CalStore(os.path.join(d, "cal.json"))
            self.assertFalse(st.maybe_save({"xmin": 1e9, "xmax": -1e9, "ymin": 1e9, "ymax": -1e9}))

    def test_unreadable_file_loads_as_none(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "cal.json")
            open(p, "w").write("{broken")
            self.assertIsNone(hs.CalStore(p).load())


if __name__ == "__main__":
    unittest.main()
