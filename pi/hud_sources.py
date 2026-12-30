"""Turn what the readers know into HUD fields, and feed them to the hub.

Pure functions map reader states to fields (gps.*, compass.*, cabin.*, pi.*, health.*).
"""
import json
import os
import re
import threading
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


def _fresh(age, limit):
    """A negative age (clock went backwards) is not trusted as fresh."""
    return age is not None and 0 <= age <= limit


def can_health(age):
    return {"health.can": "ok" if _fresh(age, CAN_STALE_S) else "stale"}


def radio_health(connected, age):
    """ESP32-B itself gone quiet or unplugged. Fresh lines: the status line decides (ok/lost/unpaired)."""
    if not connected:
        return {"health.radio": "no port"}
    return {} if _fresh(age, RADIO_LOST_S) else {"health.radio": "lost"}


def key_health(age):
    """ESP32-A silent for a while: its last key state can't be trusted."""
    return {} if _fresh(age, KEY_UNKNOWN_S) else {"health.key": "unknown"}


def gps_fields(s):
    age = s.get("age")
    live = _fresh(age, GPS_STALE_S)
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
        "health.cabin": "ok" if _fresh(age, CABIN_STALE_S) else "stale",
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

    def maybe_save(self, cal, force=False):
        sx, sy = _spans(cal)
        if sx <= 0 or sy <= 0:
            return False
        if self.saved_spans and sx <= self.saved_spans[0] and sy <= self.saved_spans[1]:
            return False
        now = self.clock()
        if not force and self.saved_at is not None and now - self.saved_at < self.min_interval:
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
        self.last_radio = None  # clock time of ESP32-B's last 'radio' line
        self.lock = threading.Lock()  # health.key has two writers: keep them in order
        self.frames = 0  # frames seen, for the trip log

    def on_frame(self, t, can_id, data):
        self.frames += 1
        changes = self.decoder.feed(t, can_id, data)
        if changes:
            self.hub.update(changes)

    def on_status(self, text):
        with self.lock:
            if text.startswith("stats "):
                self.last_stats = self.clock()
            elif text.startswith("radio "):
                self.last_radio = self.clock()
            fields = status_fields(text)
            if fields:
                self.hub.update(fields)

    def key_check(self, now):
        """Key 'unknown' once ESP32-A has been silent; ordered with on_status so it never lands late."""
        with self.lock:
            age = None if self.last_stats is None else now - self.last_stats
            fields = key_health(age)
            if fields:
                self.hub.update(fields)


class TripLog:
    """One health line a minute in the service log, so a drive can be read back afterwards
    (journalctl -u hud-service) without anyone at a terminal during the drive."""

    EVERY = 60.0

    def __init__(self, feed, cpu=time.process_time, out=None):
        self.feed, self.cpu = feed, cpu
        self.out = out or (lambda line: print(line, flush=True))
        self.start = None
        self._reset()

    def _reset(self):
        self.max_temp, self.low_power, self.slowed = None, False, False

    def note_pi(self, h):
        temp = h.get("temp")
        if temp is not None and (self.max_temp is None or temp > self.max_temp):
            self.max_temp = temp
        th = h.get("throttled") or {}
        self.low_power = self.low_power or bool(th.get("low_volt_now"))
        self.slowed = self.slowed or bool(th.get("now"))

    def tick(self, now, clients):
        if self.start is None:
            self.start, self.cpu0, self.frames0 = now, self.cpu(), self.feed.frames
            return
        span = now - self.start
        if span < self.EVERY:
            return
        cpu, frames = self.cpu(), self.feed.frames
        temp = "?" if self.max_temp is None else f"{self.max_temp:.1f}"
        problems = [w for w, on in (("LOW POWER", self.low_power), ("SLOWED DOWN", self.slowed)) if on]
        self.out(f"trip: pi max {temp}C, cpu {100 * (cpu - self.cpu0) / span:.1f}%, "
                 f"car {round((frames - self.frames0) / span)} frames/s, screens {clients}, "
                 + (", ".join(problems) or "power ok"))
        self.start, self.cpu0, self.frames0 = now, cpu, frames
        self._reset()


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
        self.trip = None  # a TripLog, if the service wants the minute lines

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
        fields.update(radio_health(getattr(self.rec, "connected", True), self._age(self.car_feed.last_radio, now)))
        fields.update(gps_fields(self.gps.state()))
        fields.update(compass_fields(self.compass.state()))
        fields.update(cabin_fields(self.dht.state()))
        if self._pi_at is None or now - self._pi_at >= self.PI_EVERY:
            self._pi_at = now
            h = self.health_fn()
            fields.update(pi_fields(h))
            if self.trip:
                self.trip.note_pi(h)
        self.hub.update(fields)
        if self.trip:
            self.trip.tick(now, self.hub.clients())
        self.car_feed.key_check(now)
        # copy and save under the compass lock, so a reset in between can't be undone on disk
        with self.compass.lock:
            try:
                self.cal_store.maybe_save(dict(self.compass.cal))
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


def save_calibration_now(compass, store):
    """Save the compass turns right away (on shutdown), skipping the one-minute wait."""
    with compass.lock:
        store.maybe_save(dict(compass.cal), force=True)


def reset_compass(compass, cal_store):
    with compass.lock:
        compass.reset_cal()
    cal_store.clear()
