import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))
import sensors_web as sw  # noqa: E402


def with_cs(body):
    x = 0
    for c in body:
        x ^= ord(c)
    return f"${body}*{x:02X}"


class NmeaTest(unittest.TestCase):
    def test_checksum(self):
        good = with_cs("GNRMC,123519,A,1435.000,N,12100.000,E,10.0,90.0,301226,,,A")
        self.assertTrue(sw.nmea_ok(good))
        self.assertFalse(sw.nmea_ok(good[:-2] + "00"))
        self.assertFalse(sw.nmea_ok("garbage"))

    def test_rmc_gga_gsv(self):
        g = {}
        self.assertEqual(sw.parse_nmea(with_cs("GNRMC,123519,A,1435.000,N,12100.000,E,10.0,90.0,301226,,,A"), g), "RMC")
        self.assertTrue(g["valid"])
        self.assertAlmostEqual(g["lat"], 14.583333, places=5)
        self.assertAlmostEqual(g["lon"], 121.0, places=5)
        self.assertEqual(g["speed_kmh"], 18.5)
        sw.parse_nmea(with_cs("GNGGA,123519,1435.000,N,12100.000,E,1,08,0.9,45.0,M,46.9,M,,"), g)
        self.assertEqual((g["fix_quality"], g["sats_used"], g["hdop"], g["alt_m"]), (1, 8, 0.9, 45.0))
        sw.parse_nmea(with_cs("GPGSV,3,1,11,01,40,083,46"), g)
        self.assertEqual(g["in_view"], {"GP": 11})

    def test_no_fix_yet(self):
        g = {}
        sw.parse_nmea(with_cs("GNRMC,,V,,,,,,,,,,N"), g)
        self.assertFalse(g["valid"])
        self.assertIsNone(g["lat"])
        sw.parse_nmea(with_cs("GNGGA,,,,,,0,00,99.99,,,,,,"), g)
        self.assertEqual(g["sats_used"], 0)

    def test_south_west(self):
        g = {}
        sw.parse_nmea(with_cs("GPRMC,000000,A,3000.000,S,04500.000,W,0,0,010126,,,A"), g)
        self.assertEqual((g["lat"], g["lon"]), (-30.0, -45.0))


class CompassTest(unittest.TestCase):
    def test_decode(self):
        self.assertEqual(sw.decode_qmc(bytes([0x10, 0x00, 0xFF, 0xFF, 0x00, 0x01])), (16, -1, 256))
        # HMC order is X, Z, Y, big-endian
        self.assertEqual(sw.decode_hmc(bytes([0x00, 0x10, 0x01, 0x00, 0xFF, 0xFF])), (16, -1, 256))

    def test_heading_uses_calibration_centre(self):
        none = {"xmin": 1e9, "xmax": -1e9, "ymin": 1e9, "ymax": -1e9}
        self.assertEqual(sw.heading(100, 0, none), 0.0)
        self.assertEqual(sw.heading(0, 100, none), 90.0)
        cal = {"xmin": 0, "xmax": 200, "ymin": -100, "ymax": 100}  # centre (100, 0)
        self.assertEqual(sw.heading(100, -50, cal), 270.0)


class ClockTest(unittest.TestCase):
    def test_reader_ages_ignore_wall_clock_jumps(self):
        import unittest.mock as m
        g = sw.GpsReader("/dev/none")
        g.last = sw.now()
        with m.patch("time.time", return_value=0):
            self.assertGreaterEqual(g.state()["age"], 0)

if __name__ == "__main__":
    unittest.main()
