#!/usr/bin/env python3
"""HUD service: car data (ESP32-B), GPS, compass, DHT11 and Pi health, pushed live to any screen.

    python3 hud_service.py        # normally started by systemd (hud-service.service)

API on :8081  GET /api/state   snapshot of every value
              GET /api/events  live stream (Server-Sent Events): 'snapshot', then 'change' batches
              GET /api/fields  every field with unit and label
              POST /api/compass/reset
              GET /            test page
Capture page on :8080 (record + marks), using the same serial reader.
"""
import json
import os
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
    "health.radio": ("", "Radio link: ok / lost / unpaired"),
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


def make_api_server(hub, on_compass_reset, port):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 30  # a screen that vanished without closing (Wi-Fi lost) frees its thread

        def log_message(self, *a):
            pass

        def _send(self, status, body, ctype="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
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
                with open(os.path.join(HERE, "hud_test.html"), "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            else:
                self._send(404, b'{"error": "not found"}')

        def do_POST(self):
            if self.path == "/api/compass/reset":
                on_compass_reset()
                self._json({})
            else:
                self._send(404, b'{"error": "not found"}')

        def _events(self):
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
