# HUD service: design

Date: 2026-12-31. Status: draft for approval.

## Why

The Pi has to give a heads-up display live car data (from the body CAN, via ESP32-A → radio → ESP32-B
→ Pi) plus its own sensors (BN-880 GPS + compass, DHT11). The screen is not decided yet: a phone
browser now, later the DFRobot 8.8″ screen in kiosk mode, or the Pi fed into Android Auto. So the
data has to come from one **always-on backend that knows nothing about any screen**, and any front
end can plug into it. This was agreed on 2026-12-27 and is the first step. The dashboard is a
separate, later step.

## Goals

- Starts by itself when the Pi boots, with no screen or SSH session. Restarts itself if it crashes.
- **Realtime, push only.** A screen asks once for a snapshot when it opens. After that every change
  is pushed to it as it happens; screens never poll.
  - Doors, locks, gear, lights, belts, A/C, parking brake: pushed on the frame that confirms the change.
  - Speed, RPM, pedal and other fast numbers: a change is pushed **at once**. Only if the same field
    changes again within 50 ms is the newer value held until those 50 ms are up (leading-edge rate
    limit, ≤ 20 updates/s per field). So nothing is delayed when it first moves; only bursts are thinned.
  - GPS: every new fix (1 Hz now, up to 10 Hz later). Compass: on change (≥ 1° heading). DHT11: when a
    reading changes.
  - Target: a door or gear change visible on a screen within about 100 ms of the CAN frame reaching
    the Pi.
- A screen that loses its connection reconnects by itself and is brought up to date.
- Owns all the hardware ports: ESP32-B serial (`/dev/ttyAMA5`), GPS serial (`/dev/serial0`), compass
  (I²C bus 6), DHT11 (kernel `iio` device).
- Contains the existing capture page (tabs, marks, start / stop recording, log list, rename, delete,
  push) so recordings can be made while the HUD keeps running.
- Reports source health so a screen can show "no car data", "no GPS", "Pi too hot / low power".
- Has a small built-in test page showing every live value, to check the service before any
  dashboard exists.

## Non-goals (this step)

- The real dashboard design and layout.
- Auto-starting a screen / kiosk browser.
- Android Auto integration.
- Any ESP32 firmware change.
- Calibrating the compass to true north, smoothing GPS, or dead reckoning.
- Auto-updating the code from git on boot.

## Anti-goals

- **Never transmit on the car's CAN.** The service only reads. It may send the existing ESP32
  configuration commands over the Pi ↔ ESP32-B serial link (as `capture.py` does today, e.g. the bus
  speed), never anything that makes ESP32-A transmit.
- No UI code or layout decisions inside the data part of the service; the dashboard must be
  swappable without touching it.
- No continuous logging to the SD card. Logs are written only while "Recording" is on.
- Must not make the Pi run hot. Reading the serial port stays chunked (the lesson from
  `capture.py`: per-byte reads kept a core busy).
- A slow or dead screen must not slow down or block decoding for anyone else.
- Must not break the clean shutdown: an open recording is closed properly when the Pi shuts down.

## Constraints

- Raspberry Pi 4, Raspberry Pi OS, Python 3 standard library plus `pyserial` (already installed).
  No other packages.
- `signals.py` (the decoder) and `sensors_web.py` (GPS / compass / DHT11 readers) already exist and
  are tested; reuse them rather than rewrite.
- `capture.py`'s `Recorder` already reads ESP32-B in chunks and handles start / stop recording;
  `label_ui.py` serves the capture page around a `Recorder`.
- The existing `acc-shutdown.service` shuts the Pi down when the key is off; the HUD service is
  stopped by that shutdown.
- User `ceetoo`, code at `/home/ceetoo/xpander-can-capture`. Pi reached over phone hotspot Wi-Fi;
  IP currently 10.49.133.9 and not fixed.
- Ports already in use: 8080 = capture page. 8082 = `sensors_web.py` (test tool).

## Approaches considered

1. **Service owns all ports, capture page inside it (chosen by the user).** One process reads
   everything, decodes, pushes to screens, and records when asked. Recording never interrupts the HUD.
   The capture page is removed later once the signal list is final.
2. **Separate programs; starting a capture pauses the HUD.** Simpler, but the HUD goes blank while
   recording. Rejected.
3. **Service records everything all the time, capture page just adds marks.** Rejected: constant SD
   card writes (anti-goal).

Push channel: **Server-Sent Events** (`text/event-stream`) over plain HTTP. My call: it is one-way
(server → screen), which is all a dashboard needs. Browsers reconnect automatically (`EventSource`),
and it works with only the standard library. WebSocket would need a hand-written protocol layer for
no gain.

## Design

### Process and files

- `pi/hud_service.py`: the service (entry point).
- `pi/hud-service.service`: systemd unit, like `acc-shutdown.service`. `Restart=always`,
  `RestartSec=2`, `User=ceetoo`, `WorkingDirectory=/home/ceetoo/xpander-can-capture/pi`, after
  `multi-user.target`. Install steps go in the README.
- `pi/hud_test.html`: the built-in test page.
- Reuses: `signals.Decoder`, `capture.Recorder`, `label_ui` (the capture page), and the
  `GpsReader` / `Compass` / `Dht` readers from `sensors_web.py`. Small changes to those modules are fine
  (e.g. a frame callback on `Recorder`, a change callback on the sensor readers); their existing
  tests must keep passing.

### Data flow

```
ESP32-B ──serial──► Recorder (chunked read) ──F line──► Decoder.feed() ──changes──┐
                        └── writes log only while recording                       │
GPS / compass / DHT11 readers ──changes─────────────────────────────────────────► State hub ──► SSE clients
Pi health (temp, throttling, every 3 s) ─────────────────────────────────────────┘
```

- **State hub**: one in-memory dict of the latest value of every field, plus a per-field timestamp.
  Sources call `hub.update(source, {field: value})`. The hub stores the values and hands the changes to
  every connected screen.
- Field names: the decoder's signal names unchanged (`speed_kmh`, `door_driver`, `gear`, …), and
  prefixed groups for the rest: `gps.lat`, `gps.lon`, `gps.speed_kmh`, `gps.course`, `gps.sats_used`,
  `gps.hdop`, `gps.alt_m`, `gps.valid`, `gps.utc`; `compass.heading`, `compass.ok`, `compass.calibrated`; `cabin.temp_c`,
  `cabin.humidity`; `pi.temp_c`, `pi.throttled_now`, `pi.low_volt_now`.
- **Rate limit**: each screen has its own outbox. Discrete values (bool / text) go out at once. A number
  goes out at once too, unless that field was already sent less than 50 ms ago; then only its latest
  value is sent when the 50 ms are up. A screen whose outbox backs up
  (slow phone, dead Wi-Fi) is dropped; it reconnects and gets a fresh snapshot. Decoding never waits for
  a screen.

### Compass calibration

My call. The compass's turn-span calibration (min / max per axis, from `sensors_web.Compass`) is kept in
`pi/compass_cal.json`, so it survives a reboot. It is written only when the span has grown and at most
once a minute: a handful of small writes, not logging. Field `compass.calibrated` is `false` until both
X and Y spans are wide enough to trust (builder picks the threshold from bench data), so a screen can
avoid showing an untrustworthy heading. `POST /api/compass/reset` clears it (the only write endpoint).
True-north alignment stays a non-goal.

### Health / staleness

A `health` group, pushed on change:

| Field | Meaning |
|---|---|
| `health.can` | `ok` if a CAN frame arrived in the last 2 s, else `stale` (car off or no data) |
| `health.radio` | from ESP32-B's `# radio … last=<N>s` line: `ok` if `last` ≤ 3 s, else `lost`; `unpaired` if `paired=-` (my call) |
| `health.key` | `on` / `off` from **ESP32-A's** `# stats … key=on/off` line, which also arrives on this port (my call: B's `key=free` mixes "key off" with "A silent") |
| `health.gps` | `fix` / `searching` / `no data` (no NMEA for 3 s) |
| `health.compass` | `ok` / `missing` |
| `health.cabin` | `ok` / `stale` (no good DHT11 read for 15 s) |

When `health.can` goes stale, the car values keep their last value. The screen decides how to show
that (e.g. greyed out).

### API (port 8081)

- `GET /api/state` → JSON `{"seq": n, "t": <server time>, "values": {...}, "updated": {field: age_s}}`.
- `GET /api/events` → SSE stream. First event `snapshot` (same body as `/api/state`). Then `change`
  events: `{"seq": n, "values": {field: value, ...}}`. A comment line every 15 s as a keep-alive.
  `seq` increases with every pushed batch.
- `GET /api/fields` → every field with unit and description (from the decoder's `Signal` labels and a
  table for the sensor fields), so a screen can label values without hard-coding them.
- `GET /` → the test page.
- CORS `Access-Control-Allow-Origin: *` on the API, so a dashboard served from elsewhere (or a phone
  app) can use it.
- No login: the Pi is only on the phone's own hotspot. (Revisit if the Pi gets its own 4G.)

### Capture page

- Served by the same process on **port 8080**, so the address and the page stay exactly as now.
- **Recordings contain only the 15 IDs ESP32-A radios to the Pi** (its default `r hud` filter), not the
  full bus as the old USB setup did. That's enough for what is left to capture (the fuel scale is on
  0x154). A full-bus capture would need ESP32-A's own USB port, as before (my call; out of scope here).
- Uses the service's own `Recorder`; "Start / Stop recording", marks, the log list, rename, delete and
  push work as today. Logs go to the logs git repo (`~/xpander-can-logs`), the folder Push commits; the first build wrongly used `pi/captures`, which is not a repo.
- The decoder keeps decoding while recording.
- On shutdown (SIGTERM from systemd), an open recording is closed so the `.gz` file is complete.
- Later, removing the capture feature = delete the 8080 part. Nothing else depends on it.

### Built-in test page

`http://<pi>:8081/`: a plain list of every field with its live value, unit, and age, grouped
(car, GPS, compass, cabin, Pi, health), driven only by `/api/events`. It shows the connection state and
`seq`, and flashes a value when it changes. Not the dashboard.

### Startup and failure

- Each source runs in its own thread. A missing source (GPS unplugged, no compass) is reported in
  `health` and retried every few seconds; it never stops the others.
- If `/dev/ttyAMA5` can't be opened at start, the service keeps retrying instead of exiting.
- The service sends **nothing** to the ESP32s. (ESP32-B doesn't read commands from the Pi link, and
  ESP32-A already starts at 500 kbps.)
- The GPS port is opened raw with no echo (pyserial does this). The serial login console must be off
  (`raspi-config nonint do_serial_cons 1`): part of the install steps.

### Migration

- After install, `capture.py --web` and `sensors_web.py` must not run at the same time as the service
  (they would fight over the ports). They stay in the repo as bench tools; the README says to
  `sudo systemctl stop hud-service` before using them.

### Testing

- Unit tests (no hardware): hub coalescing and per-screen outbox, the health rules, SSE formatting,
  snapshot + change sequence, slow-client drop.
- Replay test: feed a real capture log through the service's frame path and check the pushed values
  match `replay.py`'s output.
- On the Pi: test page live at the desk (GPS, compass, DHT11, health), then in the car (doors / gear /
  speed), plus a recording made from the capture page while the test page stays live.
- Latency check: open the test page, open a door, confirm it shows within about 100 ms by
  timestamping the frame and the pushed event.

## Left to the builder

- Thread / queue structure inside the hub, exact keep-alive and outbox sizes.
- How `label_ui` gets the service's `Recorder` (small refactor allowed).
- Test page styling.
- Field table for `/api/fields` for the sensor and health fields.
