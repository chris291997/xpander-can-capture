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
