"""Turn what the readers know into HUD fields, and feed them to the hub.

Pure functions map reader states to fields (gps.*, compass.*, cabin.*, pi.*, health.*).
"""
import json
import os
import re
import time

CAN_STALE_S = 2.0
RADIO_LOST_S = 3.0
KEY_UNKNOWN_S = 5.0
GPS_STALE_S = 3.0
CABIN_STALE_S = 15.0
CAL_MIN_SPAN = 1500  # raw compass counts per axis; adjust from bench data (plan Task 7)


def _word(text, key):
    m = re.search(rf"(?:^| ){key}=(\S+)", text)
    return m.group(1) if m else None


def status_fields(text):
    """Health from an ESP32 status line: B's 'radio ...' line, or A's 'stats ...' line."""
    if text.startswith("radio "):
        if _word(text, "paired") == "-":
            return {"health.radio": "unpaired"}
        last = _word(text, "last")
        try:
            age = float(last.rstrip("s"))
        except (AttributeError, ValueError):
            return {}
        return {"health.radio": "ok" if age <= RADIO_LOST_S else "lost"}
    if text.startswith("stats "):
        key = _word(text, "key")
        return {"health.key": key} if key in ("on", "off") else {}
    return {}


def can_health(age):
    return {"health.can": "ok" if age is not None and age <= CAN_STALE_S else "stale"}


def key_health(age):
    """ESP32-A silent for a while: its last key state can't be trusted."""
    return {"health.key": "unknown"} if age is None or age > KEY_UNKNOWN_S else {}


def gps_fields(s):
    age = s.get("age")
    live = age is not None and age <= GPS_STALE_S
    fix = live and bool(s.get("valid"))
    pos = (lambda k: s.get(k)) if fix else (lambda k: None)
    return {
        "gps.valid": fix,
        "gps.lat": pos("lat"), "gps.lon": pos("lon"),
        "gps.speed_kmh": pos("speed_kmh"), "gps.course": pos("course"),
        "gps.alt_m": pos("alt_m"),
        "gps.sats_used": s.get("sats_used") if live else None,
        "gps.hdop": s.get("hdop") if live else None,
        "gps.utc": s.get("utc") if live else None,
        "health.gps": "fix" if fix else "searching" if live else "no data",
    }


def compass_fields(s):
    ok = s.get("xyz") is not None and s.get("heading") is not None
    span = s.get("cal_span") or [0, 0]
    return {
        "compass.heading": round(s["heading"]) % 360 if ok else None,
        "compass.ok": ok,
        "compass.calibrated": ok and min(span) >= CAL_MIN_SPAN,
        "health.compass": "ok" if ok else "missing",
    }


def cabin_fields(s):
    age = s.get("age")
    return {
        "cabin.temp_c": s.get("temp_c"),
        "cabin.humidity": s.get("humidity"),
        "health.cabin": "ok" if age is not None and age <= CABIN_STALE_S else "stale",
    }


def pi_fields(h):
    th = h.get("throttled") or {}
    return {"pi.temp_c": h.get("temp"), "pi.throttled_now": th.get("now"), "pi.low_volt_now": th.get("low_volt_now")}


def _spans(cal):
    return cal["xmax"] - cal["xmin"], cal["ymax"] - cal["ymin"]


class CalStore:
    """Compass turn-span calibration on disk: saved only when it grew, at most once a minute."""

    def __init__(self, path, min_interval=60.0, clock=time.monotonic):
        self.path, self.min_interval, self.clock = path, min_interval, clock
        self.saved_spans = None
        self.saved_at = None

    def load(self):
        try:
            with open(self.path) as f:
                cal = json.load(f)
            if all(isinstance(cal.get(k), (int, float)) for k in ("xmin", "xmax", "ymin", "ymax")):
                self.saved_spans = _spans(cal)
                return cal
        except (OSError, ValueError, AttributeError):
            pass
        return None

    def maybe_save(self, cal):
        sx, sy = _spans(cal)
        if sx <= 0 or sy <= 0:
            return False
        if self.saved_spans and sx <= self.saved_spans[0] and sy <= self.saved_spans[1]:
            return False
        now = self.clock()
        if self.saved_at is not None and now - self.saved_at < self.min_interval:
            return False
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(cal, f)
        os.replace(tmp, self.path)
        self.saved_spans, self.saved_at = (sx, sy), now
        return True

    def clear(self):
        self.saved_spans = None
        try:
            os.remove(self.path)
        except FileNotFoundError:
            pass


class CarFeed:
    """Recorder callbacks -> decoder -> hub."""

    def __init__(self, hub, decoder=None, clock=time.monotonic):
        import signals
        self.hub, self.clock = hub, clock
        self.decoder = decoder or signals.Decoder()
        self.last_stats = None  # clock time of ESP32-A's last 'stats' line

    def on_frame(self, t, can_id, data):
        changes = self.decoder.feed(t, can_id, data)
        if changes:
            self.hub.update(changes)

    def on_status(self, text):
        if text.startswith("stats "):
            self.last_stats = self.clock()
        fields = status_fields(text)
        if fields:
            self.hub.update(fields)


class Poller:
    """Every 0.1 s: health and sensor fields into the hub; Pi health every 3 s."""

    INTERVAL = 0.1
    PI_EVERY = 3.0

    def __init__(self, hub, rec, car_feed, gps, compass, dht, cal_store, health_fn=None, clock=time.monotonic):
        if health_fn is None:
            import label_ui
            health_fn = label_ui.pi_health
        self.hub, self.rec, self.car_feed = hub, rec, car_feed
        self.gps, self.compass, self.dht, self.cal_store = gps, compass, dht, cal_store
        self.health_fn, self.clock = health_fn, clock
        self._pi_at = None
        self._errors = set()

    def load_calibration(self):
        saved = self.cal_store.load()
        if saved:
            with self.compass.lock:
                self.compass.cal = saved

    def _age(self, t, now):
        return None if t is None else now - t

    def poll_once(self, now):
        fields = {}
        fields.update(can_health(self._age(self.rec.last_frame, now)))
        fields.update(key_health(self._age(self.car_feed.last_stats, now)))
        fields.update(gps_fields(self.gps.state()))
        fields.update(compass_fields(self.compass.state()))
        fields.update(cabin_fields(self.dht.state()))
        if self._pi_at is None or now - self._pi_at >= self.PI_EVERY:
            self._pi_at = now
            fields.update(pi_fields(self.health_fn()))
        self.hub.update(fields)
        with self.compass.lock:
            cal = dict(self.compass.cal)
        try:
            self.cal_store.maybe_save(cal)
        except OSError:
            pass  # a full or read-only card must not stop the HUD

    def poll_safely(self, now):
        """poll_once, but an error is printed once per kind and never stops polling."""
        try:
            self.poll_once(now)
        except Exception as e:
            kind = type(e).__name__ + str(e)[:60]
            if kind not in self._errors:
                self._errors.add(kind)
                print(f"poller error: {e!r}", flush=True)

    def _run(self):
        while True:
            self.poll_safely(self.clock())
            time.sleep(self.INTERVAL)

    def start(self):
        import threading
        self.load_calibration()
        threading.Thread(target=self._run, daemon=True).start()


def reset_compass(compass, cal_store):
    with compass.lock:
        compass.reset_cal()
    cal_store.clear()
