#!/usr/bin/env python3
"""HUD service: car data (ESP32-B), GPS, compass, DHT11 and Pi health, pushed live to any screen.

    python3 hud_service.py        # normally started by systemd (hud-service.service)

API on :8081  GET /api/state   snapshot of every value
              GET /api/events  live stream (Server-Sent Events): 'snapshot', then 'change' batches
              GET /api/fields  every field with unit and label
              POST /api/compass/reset
              GET /            dashboard (pi/web/dashboard.html; add ?demo for a made-up drive)
              GET /test        test page: every live value
              GET /web/...     dashboard files (three.js, the 3D model)
Capture page on :8080 (record + marks), using the same serial reader.
"""
import json
import email.utils
import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import signals
from hud_hub import format_sse

HERE = os.path.dirname(os.path.abspath(__file__))
KEEPALIVE_S = 15

SENSOR_FIELDS = {
    "gps.valid": ("", "GPS has a position fix"),
    "gps.lat": ("°", "Latitude"),
    "gps.lon": ("°", "Longitude"),
    "gps.speed_kmh": ("km/h", "GPS speed"),
    "gps.course": ("°", "GPS course (only while moving)"),
    "gps.alt_m": ("m", "Altitude"),
    "gps.sats_used": ("", "Satellites used"),
    "gps.hdop": ("", "GPS accuracy (HDOP, lower is better)"),
    "gps.utc": ("", "GPS time, UTC hhmmss"),
    "compass.heading": ("°", "Compass heading (not aligned to true north)"),
    "compass.ok": ("", "Compass reading"),
    "compass.calibrated": ("", "Compass has turned enough to be trusted"),
    "cabin.temp_c": ("°C", "Cabin temperature"),
    "cabin.humidity": ("%", "Cabin humidity"),
    "pi.temp_c": ("°C", "Pi CPU temperature"),
    "pi.throttled_now": ("", "Pi slowing down (heat or power) right now"),
    "pi.low_volt_now": ("", "Pi 5 V supply too low right now"),
    "health.can": ("", "Car data: ok / stale"),
    "health.radio": ("", "Radio link: ok / lost / unpaired / no port"),
    "health.key": ("", "Key: on / off / unknown"),
    "health.gps": ("", "GPS: fix / searching / no data"),
    "health.compass": ("", "Compass: ok / missing"),
    "health.cabin": ("", "Cabin sensor: ok / stale"),
}


def fields_table():
    out = {s.name: {"unit": s.unit, "label": s.label} for s in signals.SIGNALS}
    out.update({k: {"unit": s.unit, "label": s.label} for k, s in signals.COMPUTED.items()})
    out.update({k: {"unit": u, "label": l} for k, (u, l) in SENSOR_FIELDS.items()})
    return out


def tune_stream_socket(sock):
    """A phone that vanished (Wi-Fi gone) is noticed in ~30 s instead of ~15 min."""
    import socket
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    if hasattr(socket, "TCP_USER_TIMEOUT"):  # unacknowledged data for 30 s: give up
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, 30000)
    for name, val in (("TCP_KEEPIDLE", 10), ("TCP_KEEPINTVL", 5), ("TCP_KEEPCNT", 3)):
        if hasattr(socket, name):
            sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, name), val)


WEB = os.path.join(HERE, "web")
WEB_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
             ".glb": "model/gltf-binary", ".css": "text/css; charset=utf-8", ".png": "image/png",
             ".svg": "image/svg+xml", ".json": "application/json"}


def web_file(rel):
    """Path of a file inside pi/web for a URL tail, or None if it is outside the folder or not a file."""
    rel = urllib.parse.unquote(rel)
    full = os.path.realpath(os.path.join(WEB, rel))
    if not full.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(full):
        return None
    return full


def make_api_server(hub, on_compass_reset, port):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 30  # a screen that vanished without closing (Wi-Fi lost) frees its thread

        def log_message(self, *a):
            pass

        def handle(self):
            try:
                super().handle()
            except (BrokenPipeError, ConnectionResetError):
                pass  # the phone reloaded or left mid-download: nothing to log

        def _send(self, status, body, ctype="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _file(self, full, cache=True):
            try:
                with open(full or "", "rb") as f:
                    body = f.read()
                    mtime = int(os.fstat(f.fileno()).st_mtime)
            except OSError:
                return self._send(404, b'{"error": "not found"}')
            # the browser keeps a copy but asks every time; an unchanged file costs a 304, and a
            # git pull shows on the next reload instead of a day later
            stamp = email.utils.formatdate(mtime, usegmt=True)
            if cache:
                try:
                    since = email.utils.parsedate_to_datetime(self.headers.get("If-Modified-Since", ""))
                    if since is not None and mtime <= since.timestamp():
                        self.send_response(304)
                        self.send_header("Last-Modified", stamp)
                        self.send_header("Cache-Control", "no-cache")
                        self.end_headers()
                        return
                except (TypeError, ValueError, IndexError):
                    pass
            ctype = WEB_TYPES.get(os.path.splitext(full)[1], "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache" if cache else "no-store")
            if cache:
                self.send_header("Last-Modified", stamp)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj):
            self._send(200, json.dumps(obj).encode())

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/api/state":
                self._json(hub.snapshot())
            elif path == "/api/fields":
                self._json(fields_table())
            elif path == "/api/events":
                self._events()
            elif path == "/":
                self._file(os.path.join(WEB, "dashboard.html"), cache=False)
            elif path == "/test":
                self._file(os.path.join(HERE, "hud_test.html"), cache=False)
            elif path.startswith("/web/"):
                self._file(web_file(path[5:]))
            else:
                self._send(404, b'{"error": "not found"}')

        def do_POST(self):
            if self.path == "/api/compass/reset":
                on_compass_reset()
                self._json({})
            else:
                self._send(404, b'{"error": "not found"}')

        def _events(self):
            tune_stream_socket(self.connection)
            client = hub.subscribe()  # before the snapshot, so no change falls in between
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(format_sse("snapshot", hub.snapshot()))
                self.wfile.flush()
                while not client.dropped:
                    batch = client.next_batch(KEEPALIVE_S)
                    self.wfile.write(format_sse("change", batch) if batch else format_sse(None, None))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass  # the screen went away
            finally:
                hub.unsubscribe(client)
                self.close_connection = True

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.daemon_threads = True
    return server


def shutdown(rec, servers):
    """Close the serial reader (and any open recording, so the .gz is complete), stop the servers."""
    rec.close()
    for s in servers:
        s.shutdown()
        s.server_close()


def start_capture_server(rec, port, log_dir):
    """The capture page; None if it can't start (port busy), so it never takes the HUD down."""
    import capture
    import label_ui
    try:
        return label_ui.make_server(rec, port, log_dir, new_path=lambda: capture.new_log_path(log_dir))
    except OSError as e:
        print(f"capture page not started on :{port}: {e}", flush=True)
        return None


def build_parser():
    import argparse

    ap = argparse.ArgumentParser(description="HUD service: live car + sensor data for any screen")
    ap.add_argument("--car-port", default="/dev/ttyAMA5", help="ESP32-B serial port")
    ap.add_argument("--gps", default="/dev/serial0")
    ap.add_argument("--i2c-bus", type=int, default=6)
    ap.add_argument("--api-port", type=int, default=8081)
    ap.add_argument("--capture-port", type=int, default=8080)
    ap.add_argument("--log-dir", default=os.path.expanduser("~/xpander-can-logs"),
                    help="recordings folder; the capture page's Push button commits it, so it must be the logs git repo")
    ap.add_argument("--cal", default="compass_cal.json")
    return ap


def main(argv=None):
    import signal
    import threading

    import capture
    import hud_sources
    import sensors_web
    from hud_hub import Hub

    a = build_parser().parse_args(argv)

    hub = Hub()
    feed = hud_sources.CarFeed(hub)
    rec = capture.Recorder(a.car_port, None, on_frame=feed.on_frame, on_status=feed.on_status, retry_open=True)
    rec.frame_ids = set(signals.BY_ID)  # only IDs the decoder reads get parsed
    gps, compass, dht = sensors_web.GpsReader(a.gps), sensors_web.Compass(a.i2c_bus), sensors_web.Dht()
    for t in (gps, compass, dht):
        t.start()
    store = hud_sources.CalStore(a.cal)
    poller = hud_sources.Poller(hub, rec, feed, gps, compass, dht, store)
    poller.trip = hud_sources.TripLog(feed)
    poller.start()

    os.makedirs(a.log_dir, exist_ok=True)
    api = make_api_server(hub, lambda: hud_sources.reset_compass(compass, store), a.api_port)
    cap = start_capture_server(rec, a.capture_port, a.log_dir)
    servers = [s for s in (api, cap) if s]
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()

    addrs = capture.pi_addresses() or ["<pi-ip>"]
    print("HUD service running.", flush=True)
    print("  live values:  " + "  ".join(f"http://{x}:{a.api_port}" for x in addrs), flush=True)
    if cap:
        print("  capture page: " + "  ".join(f"http://{x}:{a.capture_port}" for x in addrs), flush=True)

    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    stop.wait()
    print("stopping: closing the serial port and any recording", flush=True)
    hud_sources.save_calibration_now(compass, store)
    shutdown(rec, servers)


if __name__ == "__main__":
    main()
