#!/usr/bin/env python3
"""Decode the 2025 Xpander's body CAN into named values.

One table (SIGNALS) holds every signal found so far (see FINDINGS.md in the
private logs repo). The Decoder takes raw frames, keeps the latest value of
each signal, and also works out km/L from speed and fuel flow.

    dec = Decoder()
    changed = dec.feed(t, 0x215, bytes.fromhex("2A44000000000700"))
    # -> {"speed_kmh": 84.5}   only the signals whose value changed
    dec.values                  # every signal seen so far

Same code for the live HUD (frames from the ESP32) and for replay.py (frames
from a recorded log): it can't tell the difference.
"""
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass(frozen=True)
class Signal:
    name: str
    can_id: int
    decode: Callable[[bytes], object]
    unit: str = ""
    step: float = 0          # replay prints a numeric change only when it moves by at least this
    sure: str = "strong"     # how certain the finding is: strong / likely / candidate
    label: str = ""
    hidden: bool = False     # raw helper signal: decoded, but not printed by replay (see door_rear)


def bit(byte, n):
    return lambda d: bool(d[byte] >> n & 1)


def u8(byte, scale=1.0, offset=0.0):
    return lambda d: round(d[byte] * scale + offset, 2)


def be16(byte, scale=1.0, offset=0.0):
    return lambda d: round((d[byte] << 8 | d[byte + 1]) * scale + offset, 2)


def be24(byte, scale=1.0, offset=0.0):
    return lambda d: round((d[byte] << 16 | d[byte + 1] << 8 | d[byte + 2]) * scale + offset, 2)


GEARS = {"P": "P", "R": "R", "N": "N", "D": "D", "2": "2", "L": "L"}


def gear(d):
    return GEARS.get(chr(d[0]), None)


def lock_state(d):
    if d[2] & 0x01:
        return "locked"
    if d[2] & 0x02:
        return "unlocked"
    return None


SIGNALS = [
    # doors, locks, signals
    Signal("door_driver", 0x425, bit(1, 1), label="Driver door open"),
    Signal("door_passenger", 0x425, bit(1, 2), label="Passenger door open"),
    Signal("door_any", 0x425, bit(1, 0), hidden=True, label="Some door open (raw: on for any of the 5)"),
    Signal("lock", 0x425, lock_state, label="Lock state"),
    Signal("hazard", 0x425, bit(6, 0), label="Hazard switch"),
    Signal("turn_left", 0x315, bit(2, 3), label="Left turn signal (stalk)"),
    Signal("turn_right", 0x315, bit(2, 4), label="Right turn signal (stalk)"),
    # the lamps themselves: blink on/off with the indicator (also during hazard)
    Signal("lamp_left", 0x315, bit(4, 1), hidden=True, label="Left indicator lamp lit"),
    Signal("lamp_right", 0x315, bit(4, 2), hidden=True, label="Right indicator lamp lit"),
    # lights, wipers
    Signal("lights", 0x424, bit(6, 1), label="Position / low beam on"),
    Signal("high_beam", 0x424, bit(6, 2), label="High beam"),
    Signal("flash", 0x424, bit(6, 0), label="Flash-to-pass"),
    Signal("fog", 0x424, bit(6, 3), label="Front fog lights"),
    Signal("wipers_front", 0x424, bit(3, 6), label="Front wipers moving"),
    Signal("wiper_rear", 0x424, bit(3, 7), label="Rear wiper"),
    # driving
    Signal("speed_kmh", 0x215, be16(0, 1 / 128), "km/h", step=1, label="Speed (true; the dash shows ~6 % more)"),
    Signal("rpm", 0x308, be16(1), "rpm", step=100, label="Engine RPM"),
    Signal("gear", 0x418, gear, label="Gear"),
    Signal("pedal_pct", 0x210, u8(2, 1 / 2.5), "%", step=10, label="Gas pedal"),
    Signal("brake", 0x315, bit(0, 0), label="Brake pedal"),
    Signal("asc_off", 0x200, bit(0, 4), label="Traction control switched off"),
    Signal("parking_brake", 0x34A, bit(0, 4), label="Parking brake on"),
    # engine, fuel
    Signal("coolant_c", 0x608, u8(0, 1, -40), "°C", step=1, label="Coolant temperature"),
    Signal("fuel_lph", 0x608, be16(5, 0.01), "L/h", step=1, sure="likely", label="Fuel flow (0 when coasting)"),
    Signal("at_c", 0x418, u8(2, 1, -40), "°C", step=1, sure="likely", label="Transmission (AT) fluid temperature"),
    # 154 byte 1 = fuel level, damped (byte 0 is the same level unfiltered: it sloshes while driving).
    # Refuels 2026-12-29 (102 -> 133) and 2026-12-31 (84 at 1/4 -> 164 full): % = (raw - 57.3) * 0.9375.
    Signal("fuel_level_raw", 0x154, u8(1), "", step=1, sure="likely", label="Fuel level (raw; 84 = 1/4, 164 = full)"),
    Signal("range_km", 0x151, be16(1), "km", step=10, label="Range (distance to empty)"),
    Signal("odometer_km", 0x154, be24(5, 0.1), "km", step=1, label="Odometer (0.1 km steps; the dash shows whole km)"),
    Signal("kml_dash", 0x152, u8(1, 0.1), "km/L", step=0.1, label="Average km/L, as the dash shows it (updates every 30 s)"),
    # cabin
    Signal("belt_driver_off", 0x347, bit(0, 0), label="Driver seatbelt unbuckled"),
    Signal("belt_passenger_off", 0x347, bit(0, 4), label="Passenger seatbelt unbuckled"),
    # A/C compressor: byte 0 = 0x02 parked, 0x01 while driving, 0x00 when it cycles off (also 415 byte 0 = 0xA0)
    Signal("ac_compressor", 0x349, lambda d: bool(d[0] & 0x03), sure="likely", label="A/C compressor running", hidden=True),
]

# computed from the decoded signals (not on the bus)
COMPUTED = {
    # the car has no own bit for the rear doors / tailgate: "some door" on while both front doors are shut
    "door_rear": Signal("door_rear", -1, None, label="Rear door or tailgate open"),
    # the speed as the car's own dash shows it (speedometers read high on purpose); trip km uses the true speed
    "speed_dash_kmh": Signal("speed_dash_kmh", -1, None, "km/h", step=1, label="Speed as the car's dash shows it"),
    "kml_instant": Signal("kml_instant", -1, None, "km/L", step=2, sure="likely", label="Instant km/L"),
    "trip_km": Signal("trip_km", -1, None, "km", step=0.5, label="Distance since start"),
    "trip_l": Signal("trip_l", -1, None, "L", step=0.1, sure="likely", label="Fuel used since start"),
    "kml_trip": Signal("kml_trip", -1, None, "km/L", step=0.5, sure="likely", label="Average km/L since start"),
    # from a 1/4 tank and a full tank (refuel 2026-12-31); the empty end is extrapolated
    "fuel_pct": Signal("fuel_pct", -1, None, "%", step=5, sure="likely", label="Fuel level %"),
    # rolling with the foot off the gas and the engine on fuel cut (the HUD's ECO coasting indicator)
    "coasting": Signal("coasting", -1, None, sure="likely", label="Coasting (fuel cut)"),
    # the A/C is on while the compressor runs, held through its normal off-cycles (~7 s while driving)
    "ac": Signal("ac", -1, None, sure="likely", label="A/C on"),
}

# refuel 2026-12-31: 1/4 tank = 84, full = 164 (the 12-29 photos, 102 ~ 41 %, also fit)
FUEL_EMPTY_RAW, FUEL_PCT_PER_RAW = 84 - 25 / 0.9375, 0.9375   # empty ~ 57
DASH_SPEED_FACTOR = 1.06  # dash 90 at a true 84.5 km/h, dash 50 at 47.6 (2026-12-28)


def fuel_pct(raw):
    return max(0, min(100, round((raw - FUEL_EMPTY_RAW) * FUEL_PCT_PER_RAW)))

BY_NAME = {s.name: s for s in SIGNALS} | COMPUTED
BY_ID = {}
for _s in SIGNALS:
    BY_ID.setdefault(_s.can_id, []).append(_s)


class Decoder:
    """Latest value of every signal. feed() returns only what changed."""

    MAX_GAP = 2.0    # s: longer gaps in a signal (lost data) don't count towards distance / fuel
    AC_HOLD = 11.0   # s: the compressor pauses up to 10 s with the A/C still on (drive 2026-12-29)
    CONFIRM = 2      # on/off and text signals change only after this many frames in a row agree
                     # (the captures had one-frame glitches in the gear and turn-stalk bytes)

    def __init__(self):
        self.values = {}
        self.updated = {}           # name -> time of the last frame that carried it
        self._last = {}             # integration state: name -> (t, value)
        self.trip_km = 0.0
        self.trip_l = 0.0
        self._pending = {}          # name -> (candidate value, frames seen in a row)
        self._ac_seen = None        # time the A/C compressor last ran

    def feed(self, t: float, can_id: int, data: bytes) -> dict:
        changed = {}
        if len(data) < 8 or can_id not in BY_ID:
            return changed
        for s in BY_ID[can_id]:
            v = s.decode(data)
            if v is None and s.name == "gear":           # not one of P R N D 2 L: a glitch, keep the last gear
                continue
            self.updated[s.name] = t
            if s.name in self.values and self.values[s.name] == v:
                self._pending.pop(s.name, None)
                continue
            discrete = isinstance(v, bool) or not isinstance(v, (int, float))
            if discrete and s.name in self.values:     # the first value is taken at once; changes must repeat
                cand, n = self._pending.get(s.name, (None, 0))
                n = n + 1 if cand == v else 1
                if n < self.CONFIRM:
                    self._pending[s.name] = (v, n)
                    continue
                self._pending.pop(s.name, None)
            self.values[s.name] = v
            changed[s.name] = v
        if can_id == 0x215:
            self._integrate(t, "speed_kmh", lambda v: v / 3600, "trip_km")
        elif can_id == 0x608:
            self._integrate(t, "fuel_lph", lambda v: v / 3600, "trip_l")
        if can_id in (0x215, 0x608, 0x210, 0x154):
            changed.update(self._computed())
        if can_id == 0x349:
            if self.values.get("ac_compressor"):
                self._ac_seen = t
            ac = self._ac_seen is not None and t - self._ac_seen <= self.AC_HOLD
            if self.values.get("ac") != ac:
                self.values["ac"] = changed["ac"] = ac
        if can_id == 0x425:
            rear = bool(self.values.get("door_any")) and not self.values.get("door_driver") and not self.values.get("door_passenger")
            if self.values.get("door_rear") != rear:
                self.values["door_rear"] = changed["door_rear"] = rear
        return changed

    def _integrate(self, t, name, per_second, total):
        v = self.values.get(name)
        prev = self._last.get(name)
        self._last[name] = (t, v)
        if prev is None or v is None or prev[1] is None:
            return
        dt = t - prev[0]
        if 0 < dt <= self.MAX_GAP:
            setattr(self, total, getattr(self, total) + per_second(prev[1]) * dt)

    def _computed(self):
        out = {}
        speed, flow = self.values.get("speed_kmh"), self.values.get("fuel_lph")
        new = {
            "speed_dash_kmh": round(speed * DASH_SPEED_FACTOR) if speed is not None else None,
            # below 0.3 L/h the engine is coasting on fuel cut: km/L is "infinite", shown as None
            "kml_instant": min(99.9, round(speed / flow, 1)) if speed and flow and speed > 5 and flow >= 0.3 else None,
            "trip_km": round(self.trip_km, 2),
            "trip_l": round(self.trip_l, 3),
            "kml_trip": round(self.trip_km / self.trip_l, 1) if self.trip_l > 0.05 else None,
            "fuel_pct": fuel_pct(self.values["fuel_level_raw"]) if self.values.get("fuel_level_raw") is not None else None,
            "coasting": bool(speed and speed > 5 and flow is not None and flow < 0.3 and not self.values.get("pedal_pct")),
        }
        for k, v in new.items():
            if k not in self.values or self.values[k] != v:
                self.values[k] = v
                out[k] = v
        return out


def parse_frame_line(line: str) -> Optional[tuple]:
    """'F <t> <esp_ms> <ID> <DLC> <DATA>' -> (t, id, data); anything else -> None."""
    p = line.split()
    if len(p) < 6 or p[0] != "F":
        return None
    try:
        return float(p[1]), int(p[3], 16), bytes.fromhex(p[5])
    except ValueError:
        return None
