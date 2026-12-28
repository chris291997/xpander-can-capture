#!/usr/bin/env python3
"""Shut the Pi down cleanly when the ignition (ACC) has been off for a while.

The PC817 optocoupler pulls GPIO3 (pin 5) LOW while the key is on. Key off -> the Pi's own
pull-up makes it HIGH. Once it has stayed HIGH for HOLD seconds, the Pi powers off; the
delay-off relay cuts the power 90 s after the key went off, so this has to happen well before.

Safety: it only arms after it has seen the key ON (LOW) at least once since boot, so a Pi on the
desk without the optocoupler (pin 5 floats HIGH) never shuts itself down.
Reads the pin with `pinctrl` (Raspberry Pi OS Bookworm and later), so no Python packages needed.

Run as a service: see the README section "Clean shutdown (acc_shutdown.py)".
"""
import subprocess
import sys
import time

PIN = 3          # GPIO3 = physical pin 5
HOLD = 10        # seconds HIGH (key off) before shutting down; rides out the cranking dip
POLL = 0.5


def read_pin(pin=PIN):
    """True = HIGH (key off), False = LOW (key on), None = couldn't read."""
    try:
        out = subprocess.run(["pinctrl", "get", str(pin)], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    if "| hi" in out:
        return True
    if "| lo" in out:
        return False
    return None


class AccWatch:
    """Decides when to shut down from a stream of (time, level) readings."""

    def __init__(self, hold=HOLD):
        self.hold = hold
        self.armed = False      # seen the key on since boot
        self.high_since = None

    def update(self, t, high):
        """Feed one reading; returns True when it's time to shut down."""
        if high is None:
            return False
        if not high:
            self.armed, self.high_since = True, None
            return False
        if not self.armed:
            return False
        if self.high_since is None:
            self.high_since = t
        return t - self.high_since >= self.hold


def log(msg):
    print(msg, flush=True)  # journald keeps it: journalctl -u acc-shutdown


def main():
    w = AccWatch()
    log(f"watching GPIO{PIN} (pin 5): LOW = key on, HIGH = key off; shutdown after {HOLD} s off")
    last = "start"
    while True:
        high = read_pin()
        state = {True: "key off", False: "key on", None: "unreadable"}[high]
        if state != last:
            log(state)
            last = state
        if w.update(time.monotonic(), high):
            log("ignition off for %d s: shutting down" % HOLD)
            subprocess.run(["systemctl", "poweroff"])
            return 0
        time.sleep(POLL)


if __name__ == "__main__":
    sys.exit(main())
