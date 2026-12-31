#!/usr/bin/env python3
"""Replay a capture log as a live dashboard in the browser.

    python3 replay_web.py --logs ~/xpander-can-logs        # then open http://localhost:8090

Pick a log, a speed (1x = as recorded) and press Play. The decoder (signals.py)
runs on the frames exactly as it would in the car; the page shows the values and
this terminal prints every change the decoder reports, with your marks.
"""
import argparse
import glob
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import replay
import signals

HERE = os.path.dirname(os.path.abspath(__file__))


# Simulator: how to write each signal back into a CAN frame (the reverse of signals.py).
# kind: bit (byte, bit) | u8 / be16 / be24 (byte, scale, offset)
ENCODE = {
    "door_driver": (0x425, "bit", 1, 1), "door_passenger": (0x425, "bit", 1, 2), "door_rear": (0x425, "bit", 1, 0),
    "hazard": (0x425, "bit", 6, 0),
    "turn_left": (0x315, "bit", 2, 3), "turn_right": (0x315, "bit", 2, 4), "brake": (0x315, "bit", 0, 0),
    "lights": (0x424, "bit", 6, 1), "high_beam": (0x424, "bit", 6, 2), "flash": (0x424, "bit", 6, 0),
    "fog": (0x424, "bit", 6, 3), "wipers_front": (0x424, "bit", 3, 6), "wiper_rear": (0x424, "bit", 3, 7),
    "asc_off": (0x200, "bit", 0, 4),
    "belt_driver_off": (0x347, "bit", 0, 0), "belt_passenger_off": (0x347, "bit", 0, 4),
    "ac_compressor": (0x349, "bit", 0, 1),
    "speed_kmh": (0x215, "be16", 0, 1 / 128, 0), "rpm": (0x308, "be16", 1, 1, 0),
    "pedal_pct": (0x210, "u8", 2, 1 / 2.5, 0), "coolant_c": (0x608, "u8", 0, 1, -40),
    "fuel_lph": (0x608, "be16", 5, 0.01, 0), "at_c": (0x418, "u8", 2, 1, -40),
    "fuel_level_raw": (0x154, "u8", 1, 1, 0), "range_km": (0x151, "be16", 1, 1, 0),
    "parking_brake": (0x34A, "bit", 0, 4), "odometer_km": (0x154, "be24", 5, 0.1, 0), "kml_dash": (0x152, "u8", 1, 0.1, 0),
    "lamp_left": (0x315, "bit", 4, 1), "lamp_right": (0x315, "bit", 4, 2),
}
SIM_START = {"gear": "P", "lock": "unlocked", "speed_kmh": 0, "rpm": 750, "pedal_pct": 0, "coolant_c": 85,
             "at_c": 60, "fuel_lph": 0.8, "fuel_level_raw": 120, "range_km": 220,
             "parking_brake": 1, "odometer_km": 40692, "kml_dash": 9.8}


class SimCar:
    """Holds 8 bytes per CAN ID and changes them like the real car would."""

    def __init__(self):
        self.frames = {i: bytearray(8) for i in {e[0] for e in ENCODE.values()} | {0x418}}
        self.doors = {"door_driver": False, "door_passenger": False, "door_rear": False}
        for k, v in SIM_START.items():
            self.set(k, v)

    def set(self, name, value):
        if name == "gear":
            if value not in "PRND2L" or len(value) != 1:
                raise ValueError("gear must be one of P R N D 2 L")
            self.frames[0x418][0] = ord(value)
            return
        if name == "lock":
            f = self.frames[0x425]
            f[2] = (f[2] & ~0x03) | (0x01 if value == "locked" else 0x02)
            return
        if name in ("lamp_left", "lamp_right"):
            raise ValueError("the indicator lamps follow the stalk and hazard switch: set turn_left / turn_right / hazard")
        if name not in ENCODE:
            raise ValueError(f"unknown signal {name}")
        can_id, kind, byte, *rest = ENCODE[name]
        f = self.frames[can_id]
        if kind == "bit":
            on = value in (True, 1, "1", "true", "on")
            if name in self.doors:                      # any door open also sets the shared door bit
                self.doors[name] = on
                f[1] = (f[1] & ~0x07) | (0x02 if self.doors["door_driver"] else 0) | \
                    (0x04 if self.doors["door_passenger"] else 0) | (0x01 if any(self.doors.values()) else 0)
            else:
                f[byte] = (f[byte] | (1 << rest[0])) if on else (f[byte] & ~(1 << rest[0]))
            return
        scale, offset = rest
        raw = max(0, round((float(value) - offset) / scale))
        if kind == "u8":
            f[byte] = min(255, raw)
        elif kind == "be24":
            raw = min(0xFFFFFF, raw)
            f[byte], f[byte + 1], f[byte + 2] = raw >> 16, raw >> 8 & 0xFF, raw & 0xFF
        else:
            raw = min(0xFFFF, raw)
            f[byte], f[byte + 1] = raw >> 8, raw & 0xFF


    def tick(self, t):
        """Blink the indicator lamps like the car: 0.4 s on, 0.4 s off, while the stalk or hazard is on."""
        f315, f425 = self.frames[0x315], self.frames[0x425]
        lit = int(t / 0.4) % 2 == 0
        hazard = bool(f425[6] & 0x01)
        left = (hazard or f315[2] & 0x08) and lit
        right = (hazard or f315[2] & 0x10) and lit
        f315[4] = (f315[4] & ~0x06) | (0x02 if left else 0) | (0x04 if right else 0)


class Session:
    """One replay at a time, in a background thread."""

    def __init__(self, logs_dir):
        self.logs_dir = logs_dir
        self.lock = threading.Lock()
        self.thread = None
        self.stop_flag = threading.Event()
        self.speed = 1.0
        self.state = {"log": None, "running": False, "done": False, "t": 0, "values": {}, "marks": [], "frames": 0}

    def logs(self):
        files = glob.glob(os.path.join(self.logs_dir, "capture-*.log")) + glob.glob(os.path.join(self.logs_dir, "capture-*.log.gz"))
        return sorted((os.path.basename(f) for f in files), reverse=True)

    def start_sim(self):
        """Live simulator: the page's clicks change a fake car; frames go through the decoder 10x a second."""
        self.stop()
        self.sim = SimCar()
        self.stop_flag = threading.Event()
        with self.lock:
            self.state = {"log": None, "sim": True, "running": True, "done": False, "t": 0, "values": {}, "marks": [], "frames": 0}
        self.thread = threading.Thread(target=self._run_sim, args=(self.stop_flag,), daemon=True)
        self.thread.start()

    def sim_set(self, name, value):
        if not (self.state.get("sim") and self.state.get("running")):
            raise ValueError("press Simulate first")
        with self.lock:
            self.sim.set(name, value)
            self.state["marks"] = (self.state["marks"] + [[self.state["t"], f"you set {name} = {value}"]])[-12:]

    def _run_sim(self, stop):
        dec = signals.Decoder()
        printer = replay.Printer()
        print("\n▶ simulator: click things on the page; the decoder's answers appear here\n", flush=True)
        t0 = time.monotonic()
        while not stop.is_set():
            t = time.monotonic() - t0
            with self.lock:
                self.sim.tick(t)
                frames = {i: bytes(f) for i, f in self.sim.frames.items()}
            changed = {}
            for can_id, data in frames.items():
                changed.update(dec.feed(t, can_id, data))
            for name, v in changed.items():
                printer.change(t, name, v)
            with self.lock:
                self.state["t"] = round(t, 1)
                self.state["frames"] += len(frames)
                self.state["values"].update(changed)
            stop.wait(0.1)
        with self.lock:
            self.state["running"] = False
        print("\n■ simulator stopped", flush=True)

    def start(self, log, speed, start_min):
        self.stop()
        path = os.path.join(self.logs_dir, os.path.basename(log))
        if not os.path.exists(path):
            raise FileNotFoundError(log)
        self.speed = max(0.1, float(speed))
        self.stop_flag = threading.Event()
        with self.lock:
            self.state = {"log": os.path.basename(path), "running": True, "done": False, "t": 0,
                          "values": {}, "marks": [], "frames": 0}
        self.thread = threading.Thread(target=self._run, args=(path, float(start_min) * 60, self.stop_flag), daemon=True)
        self.thread.start()

    def stop(self):
        if self.thread and self.thread.is_alive():
            self.stop_flag.set()
            self.thread.join(timeout=5)
        with self.lock:
            self.state["running"] = False

    def snapshot(self):
        with self.lock:
            s = dict(self.state)
            s["values"] = dict(s["values"])
            s["marks"] = list(s["marks"])
            s["speed"] = self.speed
            return s

    def _run(self, path, start_at, stop):
        dec = signals.Decoder()
        printer = replay.Printer()
        print(f"\n▶ {os.path.basename(path)}  from {start_at / 60:.1f} min at {self.speed:g}x\n", flush=True)
        t0 = None
        vt = None            # the replay clock, in log seconds
        last = time.monotonic()
        for line in replay.read_lines(path):
            if stop.is_set():
                break
            if line.startswith("M "):
                p = line.split(None, 2)
                if t0 is None or len(p) < 3:
                    continue
                rel = float(p[1]) - t0
                if rel >= start_at:
                    printer.mark(rel, p[2].strip())
                    with self.lock:
                        self.state["marks"] = (self.state["marks"] + [[round(rel, 1), p[2].strip()]])[-12:]
                continue
            f = signals.parse_frame_line(line)
            if f is None:
                continue
            t, can_id, data = f
            if t0 is None:
                t0 = t
            rel = t - t0
            changes = dec.feed(t, can_id, data)
            if rel < start_at:          # fast-forward: decode silently up to the start point
                continue
            if vt is None:              # start point reached: show everything known so far
                vt, last = rel, time.monotonic()
                changes = dict(dec.values)
            while True:                 # pace to the replay clock (speed can change while playing)
                now = time.monotonic()
                vt += (now - last) * self.speed
                last = now
                if rel <= vt or stop.is_set():
                    break
                time.sleep(min(0.05, (rel - vt) / self.speed))
            for name, v in changes.items():
                printer.change(rel, name, v)
            with self.lock:
                self.state["t"] = round(rel, 1)
                self.state["frames"] += 1
                if changes:
                    self.state["values"].update(changes)
        with self.lock:
            self.state["running"] = False
            self.state["done"] = not stop.is_set()
            self.state["values"] = dict(dec.values)
        print("\n■ stopped" if stop.is_set() else "\n■ end of log", flush=True)


def make_handler(session):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            b = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                with open(os.path.join(HERE, "replay_dashboard.html"), "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            elif self.path == "/api/logs":
                self._send(200, json.dumps(session.logs()))
            elif self.path == "/api/state":
                self._send(200, json.dumps(session.snapshot()))
            elif self.path == "/api/signals":
                self._send(200, json.dumps({n: {"unit": s.unit, "sure": s.sure, "label": s.label} for n, s in signals.BY_NAME.items()}))
            else:
                self._send(404, "{}")

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
                if self.path == "/api/start":
                    session.start(body["log"], body.get("speed", 1), body.get("from_min", 0))
                elif self.path == "/api/stop":
                    session.stop()
                elif self.path == "/api/sim/start":
                    session.start_sim()
                elif self.path == "/api/sim/set":
                    session.sim_set(str(body["name"]), body["value"])
                elif self.path == "/api/speed":
                    session.speed = max(0.1, float(body["speed"]))
                    print(f"  (speed {session.speed:g}x)", flush=True)
                else:
                    return self._send(404, "{}")
                self._send(200, json.dumps({"ok": True}))
            except (KeyError, ValueError, FileNotFoundError) as e:
                self._send(400, json.dumps({"ok": False, "error": str(e)}))
    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--logs", default=os.path.expanduser("~/xpander-can-logs"), help="folder with capture logs")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to open it from the phone too")
    a = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    if not os.path.isdir(a.logs):
        sys.exit(f"no such folder: {a.logs}")
    session = Session(a.logs)
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(session))
    print(f"Replay dashboard: http://localhost:{a.port}   (logs: {a.logs})")
    print("The decoder's changes are printed here while a log plays. Ctrl+C to quit.", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        session.stop()


if __name__ == "__main__":
    main()
