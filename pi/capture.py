#!/usr/bin/env python3
"""Record CAN traffic from the ESP32 sniffer and mark what you did in the car.

Guided session (default): walks you through doors, locks and lights, and writes a
mark each time you press Enter.

    python3 capture.py                 # guided session, port auto-detected
    python3 capture.py --free          # type your own labels instead
    python3 capture.py --check         # desk test: show what the ESP32 sends
    python3 capture.py --scan          # try 500/250/125/100/83.3 kbps, report which one hears frames
    python3 capture.py --kbps 500 --web   # label by tapping buttons on the phone (http://<pi-ip>:8080)

Log format (one line each, times in seconds on the Pi's clock):
    F <t> <esp_ms> <ID> <DLC> <DATA>   a CAN frame
    M <t> <group:state>                a mark (e.g. door_fl:open)
    I <t> <text>                       a status line from the ESP32
"""
import argparse
import glob
import gzip
import os
import sys
import threading
import time

try:
    import serial  # sudo apt install python3-serial
except ImportError:
    sys.exit("pyserial is missing: sudo apt install python3-serial")

BAUD = 921600
SETTLE_S = 4  # wait after each mark so the new state can be recorded

DOORS = [
    ("door_fl", "FRONT LEFT door (driver)"),
    ("door_fr", "FRONT RIGHT door (passenger)"),
    ("door_rl", "REAR LEFT door"),
    ("door_rr", "REAR RIGHT door"),
    ("tailgate", "TAILGATE"),
]
TOGGLES = [
    ("lock", "locked", "unlocked", "LOCK all doors (inside lock switch)", "UNLOCK all doors"),
    ("headlights", "on", "off", "Turn the HEADLIGHTS on (low beam)", "Turn the headlights OFF"),
    ("high_beam", "on", "off", "Turn the HIGH BEAM on (lights on first if needed)", "Turn the high beam OFF"),
    ("turn_left", "on", "off", "Switch the LEFT turn signal on (leave it blinking)", "Switch the left signal OFF"),
    ("turn_right", "on", "off", "Switch the RIGHT turn signal on (leave it blinking)", "Switch the right signal OFF"),
    ("hazard", "on", "off", "Switch the HAZARD lights on", "Switch the hazard lights OFF"),
]
REPEATS = 3


def guided_steps():
    """(instruction, label) pairs; the label is written when you press Enter."""
    steps = [("Everything closed and off. Don't touch anything for 20 s.", "baseline:rest")]
    for group, name in DOORS:
        for i in range(REPEATS):
            steps.append((f"OPEN the {name}  ({i + 1}/{REPEATS})", f"{group}:open"))
            steps.append((f"CLOSE the {name}  ({i + 1}/{REPEATS})", f"{group}:closed"))
    for group, on, off, do_on, do_off in TOGGLES:
        for i in range(2):
            steps.append((f"{do_on}  ({i + 1}/2)", f"{group}:{on}"))
            steps.append((f"{do_off}  ({i + 1}/2)", f"{group}:{off}"))
    return steps


HEX = set("0123456789ABCDEFabcdef")


def is_frame(parts):
    """True if the 4 words match the firmware's frame line: <ms> <ID> <DLC> <DATA>.

    ID is 3 hex digits (standard) or 8 (extended); DATA is 2 hex digits per byte, or
    '-' (no data) / 'R' (remote frame). Anything else, such as the ESP32's boot
    message read at the wrong speed, is rejected instead of being counted as a frame.
    """
    if len(parts) != 4:
        return False
    ms, ident, dlc, data = parts
    if not ms.isdigit() or not dlc.isdigit():
        return False
    if len(ident) not in (3, 8) or not set(ident) <= HEX:
        return False
    n = min(int(dlc), 8)
    if data in ("-", "R"):
        return data == "R" or n == 0
    return len(data) == 2 * n and set(data) <= HEX


def new_log_path(out_dir):
    """Default name: capture-<date>-<time>.log.gz (rename it from the page)."""
    return os.path.join(out_dir, time.strftime("capture-%Y%m%d-%H%M%S.log.gz"))


def open_log_for_writing(path):
    """Compressed (.gz, ~10x smaller) or plain text, by file name."""
    if path.endswith(".gz"):
        return gzip.open(path, "wt", compresslevel=6, encoding="ascii", errors="replace")
    return open(path, "w", buffering=1 << 16)


def find_port():
    ports = sorted(glob.glob("/dev/ttyUSB*")) + sorted(glob.glob("/dev/ttyACM*"))
    return ports[0] if ports else None


class Recorder:
    """Reads the serial port in the background and writes every line to the log."""

    def __init__(self, port, path, on_frame=None, on_status=None, retry_open=False):
        """on_frame(t, can_id, data) and on_status(text) are called for every frame / status line.
        retry_open: if the port can't be opened, keep trying every 2 s instead of raising."""
        # Open with DTR and RTS de-asserted. On ESP32 boards these two lines drive EN (reset)
        # and BOOT through the auto-program circuit; pyserial's default (both asserted) left
        # the ESP32 held in reset on the Pi, so nothing arrived. Setting them before open()
        # restarts it once and then it runs normally (same as Arduino's Serial Monitor).
        self.ser = serial.Serial()
        self.ser.port = port
        self.ser.baudrate = BAUD
        self.ser.timeout = 0.5
        self.ser.dtr = False
        self.ser.rts = False
        self.on_frame, self.on_status = on_frame, on_status
        self.frame_ids = None  # set of CAN IDs (int) to pass to on_frame; None = all
        self._cb_errors = set()
        try:
            self.ser.open()
        except (serial.SerialException, OSError):
            if not retry_open:
                raise
        self.path = path  # the web page can rename it while recording (Linux keeps the open file)
        self.out = open_log_for_writing(path) if path else None
        self.status_lines = 0
        self.lock = threading.Lock()
        self.frames = 0
        self.ids = set()
        self.last_status = ""
        self.total = 0  # frames since start-up, never reset: the page's live CAN indicator
        self.last_frame = None  # time.monotonic() of the newest good frame
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _write(self, line):
        with self.lock:  # check inside the lock: stop_recording() may close the file meanwhile
            if self.out:
                self.out.write(line)

    @property
    def recording(self):
        return self.out is not None

    def stop_recording(self):
        """Close the log (everything written is kept); keep reading the bus."""
        with self.lock:
            if self.out:
                self.out.close()
                self.out = None

    def start_recording(self, path):
        """Begin a new log file. Ignored if already recording."""
        with self.lock:
            if self.out:
                return False
            self.out = open_log_for_writing(path)
            self.path = path
            self.frames, self.ids = 0, set()
            return True

    @property
    def connected(self):
        return self.ser.is_open

    def _run(self):
        # Read whatever is waiting in one call. pyserial's readline() reads one byte per
        # system call, which at ~1,900 frames/s kept a CPU core busy and heated the Pi.
        buf = b""
        while self.running:
            if not self.ser.is_open:
                try:
                    self.ser.open()
                    buf = b""
                except (serial.SerialException, OSError):
                    for _ in range(20):  # 2 s, but notice close() quickly
                        if not self.running:
                            return
                        time.sleep(0.1)
                    continue
            try:
                chunk = self.ser.read(self.ser.in_waiting or 1)
            except (serial.SerialException, OSError):
                self.ser.close()  # unplugged or gone: reopen on the next round
                continue
            if chunk:
                buf = self._feed(buf + chunk, time.monotonic())

    def _call(self, fn, *args):
        """Run a callback; an error in it is printed once per kind and never stops reading."""
        try:
            fn(*args)
        except Exception as e:
            kind = type(e).__name__ + str(e)[:60]
            if kind not in self._cb_errors:
                self._cb_errors.add(kind)
                print(f"callback error: {e!r}", file=sys.stderr, flush=True)

    def _feed(self, buf, t):
        """Handle every complete line in buf; return the unfinished tail."""
        *lines, tail = buf.split(b"\n")
        for raw in lines:
            self._line(raw, t)
        return tail[-4096:]  # a line never gets this long; guards against garbage with no newline

    def _line(self, raw, t):
        text = raw.decode("ascii", "replace").strip()
        if not text:
            return
        if text.startswith("#"):
            self.last_status = text[1:].strip()
            self._write(f"I {t:.4f} {self.last_status}\n")
            if self.on_status:
                self._call(self.on_status, self.last_status)
            self.status_lines += 1
            if self.status_lines % 5 == 0:  # ESP32 sends one a second
                with self.lock:
                    if self.out:
                        self.out.flush()  # gzip sync point: a power cut loses at most ~5 s
            return
        parts = text.split()
        if not is_frame(parts):
            return  # garbled line (e.g. the boot message at start-up)
        self.frames += 1
        self.total += 1
        self.last_frame = time.monotonic()
        self.ids.add(parts[1])
        self._write(f"F {t:.4f} {text}\n")
        if self.on_frame and parts[3] not in ("-", "R"):
            can_id = int(parts[1], 16)
            if self.frame_ids is None or can_id in self.frame_ids:
                self._call(self.on_frame, t, can_id, bytes.fromhex(parts[3]))

    def send(self, command):
        if self.ser.is_open:
            self.ser.write((command + "\n").encode())

    def mark(self, label):
        self._write(f"M {time.monotonic():.4f} {label}\n")

    def status(self):
        return f"frames={self.frames} ids={len(self.ids)} | esp: {self.last_status or 'no status yet'}"

    def close(self):
        self.running = False
        self.thread.join(timeout=2)
        self.ser.close()
        self.stop_recording()


def countdown(seconds, rec):
    for left in range(seconds, 0, -1):
        print(f"\r  recording... {left:2d} s   ({rec.status()})", end="", flush=True)
        time.sleep(1)
    print("\r" + " " * 100 + "\r", end="")


def run_guided(rec):
    steps = guided_steps()
    print(f"\n{len(steps)} steps. After each action press Enter, then wait for the countdown.")
    print("Commands: Enter = done, s = skip step, r = redo previous step, q = stop\n")
    i = 0
    while i < len(steps):
        text, label = steps[i]
        answer = input(f"[{i + 1}/{len(steps)}] {text}\n    -> press Enter when done: ").strip().lower()
        if answer == "q":
            break
        if answer == "s":
            i += 1
            continue
        if answer == "r":
            i = max(0, i - 1)
            continue
        rec.mark(label)
        wait = 20 if label == "baseline:rest" else SETTLE_S
        countdown(wait, rec)
        i += 1


def run_free(rec):
    print("\nType a label as group:state (e.g. door_fl:open) and press Enter. 'q' to stop.\n")
    while True:
        label = input("label> ").strip()
        if label == "q":
            break
        if label:
            rec.mark(label.replace(" ", "_"))
            print(f"  marked {label}   ({rec.status()})")


def run_check(rec):
    print("Showing what the ESP32 sends for 10 seconds (Ctrl+C to stop early)...")
    try:
        for _ in range(10):
            time.sleep(1)
            print(" ", rec.status())
    except KeyboardInterrupt:
        pass
    if rec.frames == 0:
        print("\nNo CAN frames. At your desk that's expected (no car connected).")
        print("In the car: check ignition ON, wiring CANH/CANL, and try --kbps 250.")
    else:
        print(f"\nOK: {rec.frames} frames from {len(rec.ids)} IDs.")


SCAN_SPEEDS = [500, 250, 125, 100, 83]


def run_scan(rec):
    """Listen 4 s at each speed and report which one hears clean frames."""
    print("Trying each speed for 4 seconds (listen-only, harmless at the wrong speed)...\n")
    found = []
    for kbps in SCAN_SPEEDS:
        rec.send(f"b{kbps}")
        time.sleep(0.5)
        before = rec.frames
        time.sleep(4)
        got = rec.frames - before
        esp = rec.last_status or "no status"
        print(f"  {kbps:>4} kbps: {got:5d} frames   | {esp}")
        if got > 0:
            found.append((got, kbps))
    if found:
        best = max(found)[1]
        print(f"\nBus speed looks like {best} kbps. Next: python3 capture.py --kbps {best}")
    else:
        print("\nNo frames at any speed. Check ignition ON and the CANH/CANL connections.")


def pi_addresses():
    try:
        import subprocess
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=3).stdout
        return [a for a in out.split() if "." in a]
    except Exception:
        return []


def run_web(rec, port, log_dir):
    """Stop / start recordings and push from the page; Ctrl+C here quits."""
    import label_ui
    addrs = pi_addresses() or ["<pi-ip>"]
    print("\nOpen on the phone (Chrome): " + "  or  ".join(f"http://{a}:{port}" for a in addrs))
    print("Tap the buttons to mark. Stop / start recordings and push on the page's Logs tab. Ctrl+C here quits.\n")
    label_ui.run(rec, port, log_dir, new_path=lambda: new_log_path(log_dir))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="serial port (default: first /dev/ttyUSB*)")
    ap.add_argument("--kbps", type=int, default=500, choices=[83, 100, 125, 250, 500, 1000],
                    help="bus speed (83 = 83.3 kbps)")
    ap.add_argument("--scan", action="store_true", help="try every speed, nothing saved")
    ap.add_argument("--web", action="store_true", help="label by tapping buttons on a phone web page")
    ap.add_argument("--web-port", type=int, default=8080, help="port for --web (default 8080)")
    ap.add_argument("--free", action="store_true", help="type your own labels")
    ap.add_argument("--check", action="store_true", help="desk test, nothing saved")
    ap.add_argument("--out", default="captures", help="folder for capture logs")
    args = ap.parse_args()

    port = args.port or find_port()
    if not port:
        sys.exit("No ESP32 found. Is it plugged in? (look for /dev/ttyUSB0)")

    path = None
    if not (args.check or args.scan):
        os.makedirs(args.out, exist_ok=True)
        if not args.web:  # --web starts stopped: tap "Start recording" on the page
            path = new_log_path(args.out)

    rec = Recorder(port, path)
    time.sleep(0.3)
    rec.send(f"b{args.kbps}")
    print(f"ESP32 on {port}, {args.kbps} kbps, listen-only." + (f" Saving to {path}" if path else "")
          + (" Not recording yet: tap Start recording on the page." if args.web else ""))
    try:
        if args.scan:
            run_scan(rec)
        elif args.check:
            run_check(rec)
        elif args.web:
            run_web(rec, args.web_port, args.out)
        elif args.free:
            run_free(rec)
        else:
            run_guided(rec)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    finally:
        rec.close()
    if rec.path:
        print(f"\nLast recording: {rec.path}")
        print(f"Next: python3 analyze.py {rec.path}")


if __name__ == "__main__":
    main()
