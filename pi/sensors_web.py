#!/usr/bin/env python3
"""Live page for the BN-880 (GPS + compass) and the DHT11, to check they work.

    python3 sensors_web.py            # then open http://<pi-ip>:8082

Only reads: GPS on /dev/serial0, compass on I2C bus 6, DHT11 through the kernel driver.
Standard library + pyserial only.
"""
import argparse
import fcntl
import glob
import json
import math
import os
import threading
import time

now = time.monotonic  # ages must not jump when NTP sets the clock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---------- GPS (NMEA) ----------

def nmea_ok(line):
    """True if the line is $...*HH with a correct checksum."""
    if not line.startswith("$") or "*" not in line:
        return False
    body, _, cs = line[1:].partition("*")
    x = 0
    for c in body:
        x ^= ord(c)
    try:
        return x == int(cs[:2], 16)
    except ValueError:
        return False


def _deg(v, hemi):
    if not v:
        return None
    d = int(float(v) / 100)
    val = d + (float(v) - d * 100) / 60
    return round(-val if hemi in ("S", "W") else val, 6)


def _f(v):
    try:
        return float(v)
    except ValueError:
        return None


def parse_nmea(line, gps):
    """Update the gps dict from one NMEA sentence. Returns the sentence type or None."""
    line = line.strip()
    if not nmea_ok(line):
        return None
    f = line[1:line.index("*")].split(",")
    kind = f[0][2:]
    if kind == "RMC" and len(f) >= 10:
        gps["utc"] = f[1][:6]
        gps["date"] = f[9]
        gps["valid"] = f[2] == "A"
        gps["lat"] = _deg(f[3], f[4])
        gps["lon"] = _deg(f[5], f[6])
        kn = _f(f[7])
        gps["speed_kmh"] = None if kn is None else round(kn * 1.852, 1)
        gps["course"] = _f(f[8])
    elif kind == "GGA" and len(f) >= 10:
        gps["fix_quality"] = int(f[6] or 0)
        gps["sats_used"] = int(f[7] or 0)
        gps["hdop"] = _f(f[8])
        gps["alt_m"] = _f(f[9])
    elif kind == "GSV" and len(f) >= 4:
        gps.setdefault("in_view", {})[f[0][:2]] = int(f[3] or 0)
    return kind


GNSS_NAMES = {"GP": "GPS", "GL": "GLONASS", "GA": "Galileo", "GB": "BeiDou", "BD": "BeiDou", "GQ": "QZSS"}


class GpsReader(threading.Thread):
    def __init__(self, port):
        super().__init__(daemon=True)
        self.port, self.lock = port, threading.Lock()
        self.gps, self.raw, self.last, self.baud, self.error = {}, [], 0.0, None, None

    def run(self):
        import serial
        while True:
            for baud in (9600, 38400, 115200, 57600):
                try:
                    with serial.Serial(self.port, baud, timeout=1) as s:
                        good, start = 0, now()
                        while True:
                            line = s.readline().decode("ascii", "replace").strip()
                            kind = parse_nmea(line, self.gps) if line else None
                            if kind:
                                good += 1
                                with self.lock:
                                    self.baud, self.last, self.error = baud, now(), None
                                    self.raw = (self.raw + [line])[-8:]
                            elif not good and now() - start > 3:
                                break  # nothing readable at this speed: try the next one
                            elif good and now() - self.last > 5:
                                break  # went quiet: start the search again
                except Exception as e:  # port missing, permission, ...
                    with self.lock:
                        self.error = str(e)
                    time.sleep(2)

    def state(self):
        with self.lock:
            g = dict(self.gps)
            g["in_view"] = {GNSS_NAMES.get(k, k): v for k, v in self.gps.get("in_view", {}).items()}
            return {"port": self.port, "baud": self.baud, "age": round(now() - self.last, 1) if self.last else None,
                    "error": self.error, "raw": list(self.raw), **g}

# ---------- compass (I2C bus 6) ----------

I2C_SLAVE = 0x0703
CHIPS = {0x0D: "QMC5883L", 0x1E: "HMC5883L"}


def decode_qmc(b):
    x, y, z = (int.from_bytes(b[i:i + 2], "little", signed=True) for i in (0, 2, 4))
    return x, y, z


def decode_hmc(b):
    x, z, y = (int.from_bytes(b[i:i + 2], "big", signed=True) for i in (0, 2, 4))
    return x, y, z


def heading(x, y, cal):
    """Degrees 0–360 from the X/Y field, after taking off the calibration centre."""
    cx = (cal["xmin"] + cal["xmax"]) / 2 if cal["xmax"] > cal["xmin"] else 0
    cy = (cal["ymin"] + cal["ymax"]) / 2 if cal["ymax"] > cal["ymin"] else 0
    return round(math.degrees(math.atan2(y - cy, x - cx)) % 360, 1)


class Compass(threading.Thread):
    def __init__(self, bus):
        super().__init__(daemon=True)
        self.bus, self.lock = bus, threading.Lock()
        self.chip = self.addr = self.xyz = self.error = None
        self.found = []
        self.reset_cal()

    def reset_cal(self):
        self.cal = {"xmin": 1e9, "xmax": -1e9, "ymin": 1e9, "ymax": -1e9}

    def _open(self):
        fd = os.open(f"/dev/i2c-{self.bus}", os.O_RDWR)
        found = []
        for a in range(0x08, 0x78):
            try:
                fcntl.ioctl(fd, I2C_SLAVE, a)
                os.read(fd, 1)
                found.append(a)
            except OSError:
                pass
        self.found = [hex(a) for a in found]
        for a in found:
            if a in CHIPS:
                self.addr, self.chip = a, CHIPS[a]
                fcntl.ioctl(fd, I2C_SLAVE, a)
                if a == 0x0D:
                    os.write(fd, bytes([0x0B, 0x01]))
                    os.write(fd, bytes([0x09, 0x1D]))  # continuous, 200 Hz, 8 G, oversample 512
                else:
                    os.write(fd, bytes([0x00, 0x70]))
                    os.write(fd, bytes([0x01, 0xA0]))
                    os.write(fd, bytes([0x02, 0x00]))  # continuous
                return fd
        os.close(fd)
        raise OSError(f"no compass chip at 0x0d or 0x1e on bus {self.bus} (found: {', '.join(self.found) or 'nothing'})")

    def run(self):
        fd = None
        while True:
            try:
                if fd is None:
                    fd = self._open()
                os.write(fd, bytes([0x00 if self.addr == 0x0D else 0x03]))
                b = os.read(fd, 6)
                x, y, z = decode_qmc(b) if self.addr == 0x0D else decode_hmc(b)
                with self.lock:
                    self.xyz, self.error = (x, y, z), None
                    c = self.cal
                    c["xmin"], c["xmax"] = min(c["xmin"], x), max(c["xmax"], x)
                    c["ymin"], c["ymax"] = min(c["ymin"], y), max(c["ymax"], y)
                time.sleep(0.2)
            except OSError as e:
                with self.lock:
                    self.error = str(e)
                if fd is not None:
                    os.close(fd)
                fd = None
                time.sleep(2)

    def state(self):
        with self.lock:
            s = {"bus": self.bus, "chip": self.chip, "addr": hex(self.addr) if self.addr else None,
                 "found": self.found, "error": self.error, "xyz": self.xyz}
            if self.xyz:
                s["heading"] = heading(self.xyz[0], self.xyz[1], self.cal)
                s["cal_span"] = [round(self.cal["xmax"] - self.cal["xmin"]), round(self.cal["ymax"] - self.cal["ymin"])]
            return s

# ---------- DHT11 (kernel driver) ----------

def find_dht():
    for d in glob.glob("/sys/bus/iio/devices/iio:device*"):
        try:
            if open(os.path.join(d, "name")).read().strip().startswith("dht11"):
                return d
        except OSError:
            pass
    return None


class Dht(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.lock = threading.Lock()
        self.temp = self.hum = self.error = None
        self.last, self.ok, self.fail = 0.0, 0, 0

    def run(self):
        while True:
            d = find_dht()
            try:
                if not d:
                    raise OSError("no dht11 device: is dtoverlay=dht11,gpiopin=4 in config.txt (and rebooted)?")
                t = int(open(os.path.join(d, "in_temp_input")).read()) / 1000
                h = int(open(os.path.join(d, "in_humidityrelative_input")).read()) / 1000
                with self.lock:
                    self.temp, self.hum, self.last, self.error = t, h, now(), None
                    self.ok += 1
            except (OSError, ValueError) as e:
                with self.lock:
                    self.fail += 1
                    self.error = str(e)
            time.sleep(3)  # the DHT11 can't be read faster than about every 2 s

    def state(self):
        with self.lock:
            return {"temp_c": self.temp, "humidity": self.hum, "ok": self.ok, "fail": self.fail,
                    "age": round(now() - self.last, 1) if self.last else None, "error": self.error}

# ---------- web ----------

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sensors_page.html")


def make_handler(gps, comp, dht):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, body, ctype):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.startswith("/api/state"):
                st = {"gps": gps.state(), "compass": comp.state(), "dht": dht.state(), "now": time.time()}
                self._send(json.dumps(st).encode(), "application/json")
            elif self.path == "/":
                self._send(open(PAGE, "rb").read(), "text/html; charset=utf-8")
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path == "/api/reset_cal":
                with comp.lock:
                    comp.reset_cal()
                self._send(b"{}", "application/json")
            else:
                self.send_error(404)
    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--web-port", type=int, default=8082)
    ap.add_argument("--gps", default="/dev/serial0")
    ap.add_argument("--i2c-bus", type=int, default=6)
    a = ap.parse_args()
    gps, comp, dht = GpsReader(a.gps), Compass(a.i2c_bus), Dht()
    for t in (gps, comp, dht):
        t.start()
    print(f"Sensor page on http://0.0.0.0:{a.web_port}  (Ctrl+C to stop)")
    try:
        ThreadingHTTPServer(("0.0.0.0", a.web_port), make_handler(gps, comp, dht)).serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
