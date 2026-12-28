#!/usr/bin/env python3
"""Play a recorded capture log through the decoder and print what changes.

    python3 replay.py capture-....log.gz                  # every change, as fast as possible
    python3 replay.py LOG --only door_driver,lock,gear   # just these signals
    python3 replay.py LOG --realtime                     # at the speed it was recorded
    python3 replay.py LOG --summary                      # only the overview at the end
    python3 replay.py --list                             # all signal names

Your marks from the capture page are shown in between (── mark ...), so you
can check that e.g. the driver door opens where you tapped "door open".
"""
import argparse
import gzip
import sys
import time

import signals


def read_lines(path):
    if not path.endswith(".gz"):
        with open(path, encoding="ascii", errors="replace") as f:
            yield from f
        return
    with gzip.open(path, "rt", encoding="ascii", errors="replace") as f:
        try:
            yield from f
        except (EOFError, gzip.BadGzipFile, OSError) as e:
            print(f"warning: {path} ends early ({e}); using what was saved", file=sys.stderr)


def fmt_value(name, v):
    s = signals.BY_NAME[name]
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "ON" if v else "off"
    if isinstance(v, float):
        v = f"{v:.1f}" if s.step and s.step < 10 else f"{v:.0f}"
    return f"{v} {s.unit}".strip()


def fmt_time(t):
    m, s = divmod(t, 60)
    return f"{int(m):3d}:{s:04.1f}"


class Printer:
    """Decides which changes are worth a line: numbers only when they move by a step."""

    def __init__(self, only=None, out=sys.stdout):
        self.only, self.out, self.shown = only, out, {}

    def change(self, rel_t, name, v):
        s = signals.BY_NAME[name]
        if (self.only and name not in self.only) or (s.hidden and not self.only):
            return
        last = self.shown.get(name, "unset")
        if (isinstance(v, (int, float)) and not isinstance(v, bool) and s.step
                and isinstance(last, (int, float)) and abs(v - last) < s.step):
            return
        self.shown[name] = v
        sure = "" if s.sure == "strong" else f"  ({s.sure})"
        print(f"{fmt_time(rel_t)}  {(s.label or name):44} {fmt_value(name, v)}{sure}", file=self.out)

    def mark(self, rel_t, text):
        print(f"{fmt_time(rel_t)}  ── mark: {text}", file=self.out)


def replay(lines, printer=None, realtime=False):
    """Feed every frame to a Decoder. Returns (decoder, stats)."""
    dec = signals.Decoder()
    stats = {"frames": 0, "marks": 0, "t0": None, "t1": None, "minmax": {}, "on": {}}
    wall0 = time.monotonic()
    for line in lines:
        if line.startswith("M "):
            p = line.split(None, 2)
            stats["marks"] += 1
            if printer and stats["t0"] is not None and len(p) == 3:
                printer.mark(float(p[1]) - stats["t0"], p[2].strip())
            continue
        f = signals.parse_frame_line(line)
        if f is None:
            continue
        t, can_id, data = f
        if stats["t0"] is None:
            stats["t0"] = t
        stats["t1"] = t
        stats["frames"] += 1
        if realtime:
            ahead = (t - stats["t0"]) - (time.monotonic() - wall0)
            if ahead > 0:
                time.sleep(ahead)
        for name, v in dec.feed(t, can_id, data).items():
            if v is True:
                stats["on"][name] = stats["on"].get(name, 0) + 1
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                lo, hi = stats["minmax"].get(name, (v, v))
                stats["minmax"][name] = (min(lo, v), max(hi, v))
            if printer:
                printer.change(t - stats["t0"], name, v)
    return dec, stats


def print_summary(dec, stats, out=sys.stdout):
    if not stats["frames"]:
        print("No CAN frames in this log.", file=out)
        return
    span = stats["t1"] - stats["t0"]
    print(f"\n{stats['frames']:,} frames over {fmt_time(span).strip()} min, {stats['marks']} marks", file=out)
    print(f"{'signal':20} {'at the end':>12} {'min':>10} {'max':>10}  sure", file=out)
    for name, s in signals.BY_NAME.items():
        if name not in dec.values:
            print(f"{name:20} {'not seen':>12}", file=out)
            continue
        lo, hi = stats["minmax"].get(name, (None, None))
        if isinstance(dec.values[name], bool):
            n = stats["on"].get(name, 0)
            mm = f"{'turned on ' + str(n) + '×' if n else 'never on':>21}"
        else:
            mm = (f"{lo:>10.1f} {hi:>10.1f}" if lo is not None else f"{'':>10} {'':>10}")
        print(f"{name:20} {fmt_value(name, dec.values[name]):>12} {mm}  {s.sure}", file=out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log", nargs="?", help="capture log (.log or .log.gz)")
    ap.add_argument("--only", help="comma-separated signal names (see --list)")
    ap.add_argument("--realtime", action="store_true", help="play at the recorded speed")
    ap.add_argument("--summary", action="store_true", help="skip the change list, print only the overview")
    ap.add_argument("--list", action="store_true", help="list the signal names and exit")
    a = ap.parse_args()
    if a.list:
        for name, s in signals.BY_NAME.items():
            print(f"{name:20} {s.unit:5} {s.sure:9} {s.label}")
        return
    if not a.log:
        ap.error("give a log file, or --list")
    only = set(a.only.split(",")) if a.only else None
    if only and only - signals.BY_NAME.keys():
        ap.error("unknown signal(s): " + ", ".join(sorted(only - signals.BY_NAME.keys())))
    printer = None if a.summary else Printer(only)
    try:
        dec, stats = replay(read_lines(a.log), printer, a.realtime)
    except KeyboardInterrupt:
        return
    print_summary(dec, stats)


if __name__ == "__main__":
    main()
