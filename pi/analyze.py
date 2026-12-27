#!/usr/bin/env python3
"""Find which CAN message bits follow each action you marked in a capture.

    python3 analyze.py captures/capture-20261213-190000.log.gz   (or a plain .log)

For each group of marks (door_fl, headlights, ...) it looks at the few seconds
after every mark and lists the bits that
  * hold one value for one state and another value for the other state, every time
    ("steady" candidates: doors, locks, headlights), or
  * blink in one state and stay still in the other ("blinking": turn signals).
Bits that also change at other times (counters, checksums, sensors) rank lower.
"""
import argparse
import bisect
import gzip
import sys
from collections import defaultdict

WINDOW_START_S = 0.3  # skip the moment of pressing Enter
WINDOW_LEN_S = 3.5    # how long after a mark the new state is read
MIN_WINDOW_S = 0.5


class Capture:
    def __init__(self):
        self.times = defaultdict(list)  # id -> [t]
        self.data = defaultdict(list)   # id -> [int, 8 bytes big-endian]
        self.dlc = {}
        self.marks = []                 # (t, group, state)


def parse(lines):
    cap = Capture()
    for line in lines:
        p = line.split()
        if not p:
            continue
        if p[0] == "F" and len(p) == 6:
            t, ident, dlc, hexdata = float(p[1]), p[3], int(p[4]), p[5]
            raw = b"" if hexdata in ("-", "R") else bytes.fromhex(hexdata)
            cap.times[ident].append(t)
            cap.data[ident].append(int.from_bytes(raw.ljust(8, b"\0")[:8], "big"))
            cap.dlc.setdefault(ident, dlc)
        elif p[0] == "M" and len(p) == 3:
            group, _, state = p[2].partition(":")
            cap.marks.append((float(p[1]), group, state or "mark"))
    cap.marks.sort()
    return cap


def bit_name(k):
    """Bit k counts from the end of the 8-byte payload: byte 7-k//8, bit k%8."""
    return 7 - k // 8, k % 8


def windows(cap):
    """For each mark: (group, state, t0, t1) of the time the new state is held."""
    out = []
    for i, (t, group, state) in enumerate(cap.marks):
        t0 = t + WINDOW_START_S
        t1 = t + WINDOW_LEN_S
        if i + 1 < len(cap.marks):
            t1 = min(t1, cap.marks[i + 1][0] - 0.2)
        if t1 - t0 >= MIN_WINDOW_S:
            out.append((group, state, t0, t1))
    return out


def window_summary(cap, ident, t0, t1):
    """(steady_mask, values, toggles[64]) for one ID within [t0, t1]."""
    ts = cap.times[ident]
    a, b = bisect.bisect_left(ts, t0), bisect.bisect_right(ts, t1)
    rows = cap.data[ident][a:b]
    if not rows:
        return None
    all_or, all_and = 0, (1 << 64) - 1
    toggles = [0] * 64
    prev = rows[0]
    for v in rows:
        all_or |= v
        all_and &= v
        x = v ^ prev
        while x:
            low = x & -x
            toggles[low.bit_length() - 1] += 1
            x ^= low
        prev = v
    steady = ~(all_or ^ all_and) & ((1 << 64) - 1)
    return steady, all_and, toggles


def total_toggles(cap, ident, k):
    rows = cap.data[ident]
    return sum(1 for i in range(1, len(rows)) if ((rows[i] ^ rows[i - 1]) >> k) & 1)


def analyse(cap, top=5):
    wins = windows(cap)
    by_group = defaultdict(list)
    for w in wins:
        by_group[w[0]].append(w)
    summaries = {}  # (ident, window index) -> summary
    for ident in cap.times:
        for wi, (_, _, t0, t1) in enumerate(wins):
            summaries[(ident, wi)] = window_summary(cap, ident, t0, t1)

    results = {}
    for group, gwins in by_group.items():
        states = sorted({w[1] for w in gwins})
        if group == "baseline" or len(states) < 2:
            continue
        idx = [i for i, w in enumerate(wins) if w[0] == group]
        other = [i for i, w in enumerate(wins) if w[0] != group]
        # expected number of changes = state changes in this group's sequence
        seq = [wins[i][1] for i in idx]
        expected = sum(1 for i in range(1, len(seq)) if seq[i] != seq[i - 1]) + 1
        steady, blinking = [], []
        for ident in cap.times:
            sums = [summaries[(ident, i)] for i in idx]
            if any(s is None for s in sums):
                continue
            for k in range(64):
                bit = 1 << k
                # steady: same value within every window, value decided by state
                if all(s[0] & bit for s in sums):
                    value_of = {}
                    ok = True
                    for s, i in zip(sums, idx):
                        v = 1 if s[1] & bit else 0
                        if value_of.setdefault(wins[i][1], v) != v:
                            ok = False
                            break
                    if ok and len(set(value_of.values())) == len(states) == 2:
                        others = [summaries[(ident, i)] for i in other]
                        vals = [1 if s[1] & bit else 0 for s in others if s and s[0] & bit]
                        noisy = sum(1 for s in others if s and not s[0] & bit)
                        minority = min(vals.count(0), vals.count(1)) if vals else 0
                        toggles = total_toggles(cap, ident, k)
                        score = noisy + minority + abs(toggles - expected)
                        steady.append((score, ident, k, value_of, toggles))
                # blinking: moves in every window of one state, still in the other
                for on_state in states:
                    on = [s for s, i in zip(sums, idx) if wins[i][1] == on_state]
                    off = [s for s, i in zip(sums, idx) if wins[i][1] != on_state]
                    if on and off and all(s[2][k] >= 2 for s in on) and all(s[0] & bit for s in off):
                        others = [summaries[(ident, i)] for i in other]
                        noisy = sum(1 for s in others if s and not s[0] & bit)
                        blinking.append((noisy, ident, k, on_state))
        steady.sort(key=lambda c: (c[0], c[1], c[2]))
        blinking.sort(key=lambda c: (c[0], c[1], c[2]))
        results[group] = {"states": states, "expected": expected,
                          "steady": steady[:top], "blinking": blinking[:top]}
    return results


def print_ids(cap):
    print("IDs seen (ID, DLC, frames, rate):")
    for ident in sorted(cap.times, key=lambda s: int(s, 16)):
        ts = cap.times[ident]
        span = (ts[-1] - ts[0]) or 1
        print(f"  {ident:>8}  dlc={cap.dlc[ident]}  n={len(ts):7d}  {len(ts) / span:7.1f} Hz")


def print_results(results):
    for group, r in sorted(results.items()):
        print(f"\n== {group}  (states: {', '.join(r['states'])}; expected changes: {r['expected']})")
        if not r["steady"] and not r["blinking"]:
            print("   no candidate bits (maybe not on this bus, or not enough repeats)")
        for score, ident, k, value_of, toggles in r["steady"]:
            byte, b = bit_name(k)
            vals = ", ".join(f"{s}={v}" for s, v in sorted(value_of.items()))
            tag = "STRONG" if score == 0 else f"score {score}"
            print(f"   steady   ID {ident:>8} byte {byte} bit {b} (mask 0x{1 << b:02X})  {vals}"
                  f"  changes={toggles}  [{tag}]")
        for noisy, ident, k, on_state in r["blinking"]:
            byte, b = bit_name(k)
            tag = "STRONG" if noisy == 0 else f"noise {noisy}"
            print(f"   blinking ID {ident:>8} byte {byte} bit {b} (mask 0x{1 << b:02X})"
                  f"  blinks when {on_state}  [{tag}]")


def read_log_lines(path):
    """Lines of a capture log, plain or .gz. A .gz cut short (power lost while
    recording) is read up to where it stops, with a warning."""
    if not path.endswith(".gz"):
        with open(path) as f:
            yield from f
        return
    with gzip.open(path, "rt", encoding="ascii", errors="replace") as f:
        try:
            yield from f
        except (EOFError, gzip.BadGzipFile, OSError) as e:
            print(f"warning: {path} ends early ({e}); using what was saved", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log")
    ap.add_argument("--top", type=int, default=5, help="candidates per group")
    ap.add_argument("--ids", action="store_true", help="also list every ID seen")
    args = ap.parse_args()
    cap = parse(read_log_lines(args.log))
    n = sum(len(v) for v in cap.times.values())
    print(f"{n} frames, {len(cap.times)} IDs, {len(cap.marks)} marks")
    if not n:
        sys.exit("No frames in this capture.")
    if args.ids:
        print_ids(cap)
    print_results(analyse(cap, args.top))


if __name__ == "__main__":
    main()
