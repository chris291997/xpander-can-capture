# HUD service Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An always-on Pi service that reads car data (ESP32-B), GPS, compass, DHT11 and Pi health, and pushes every change live to any screen, with the capture page running inside it.

**Architecture:** One Python process. Readers (the existing `capture.Recorder` and the `sensors_web` readers) feed a central `Hub` of latest values. The hub hands changes to a per-screen outbox with a 50 ms leading-edge rate limit for numbers. An HTTP server on 8081 serves the snapshot, an SSE event stream, the field list and a test page. The existing capture page (`label_ui.make_server`) runs on 8080 using the same `Recorder`.

**Tech Stack:** Python 3 standard library + pyserial, systemd, browser `EventSource`. Tests: `python3 -m unittest discover -s tests`.

**Spec:** `docs/superpowers/specs/2026-12-31-hud-service-design.md`

## Global Constraints

- Python 3 standard library plus `pyserial` only. No other packages.
- Never transmit on the car's CAN; the service sends **nothing** to the ESP32s.
- No continuous SD logging: log files only while Recording is on; `compass_cal.json` written at most once a minute and only when the span grew.
- Serial reads stay chunked (`Recorder._run` reads `in_waiting` at once); never per-byte reads.
- A slow or dead screen never blocks decoding or other screens.
- Ports: API + test page **8081**; capture page **8080** (unchanged).
- Paths on the Pi: user `ceetoo`, code `/home/ceetoo/xpander-can-capture`, working dir `pi/`, logs `pi/captures`, calibration `pi/compass_cal.json`.
- Defaults: car port `/dev/ttyAMA5`, GPS `/dev/serial0`, I²C bus `6`.
- Numbers: rate-limit gap 50 ms; CAN stale after 2 s; radio `lost` when `last` > 3 s; GPS `no data` after 3 s without NMEA; cabin `stale` after 15 s without a good read; SSE keep-alive every 15 s; Pi health every 3 s.
- Field names: decoder signal names unchanged; `gps.*`, `compass.*`, `cabin.*`, `pi.*`, `health.*` as listed in the spec.
- Existing tests (`tests/`) keep passing.

## Review Focus

1. **Something missing at start** (ESP32-B port, GPS, compass or DHT11 absent): the service still starts, serves the API, and `health.*` says what's missing. Test in Task 5.
2. **A phone drops off mid-stream** (Wi-Fi gone, tab closed): its server thread ends, it is unsubscribed, other screens and decoding carry on. Tests in Tasks 1 and 5.
3. **`True`/`False` are ints in Python**: on/off values must go out at once, never rate-limited like numbers. Test in Task 1.
4. **Shutdown while recording**: SIGTERM closes the `.gz` so it reads back complete. Test in Task 6.
5. **`None` values** (e.g. `kml_instant` while coasting, GPS lat with no fix): pushed as JSON `null` at once and never crash the rate limiter. Test in Task 1.

---

## File map

| File | Responsibility |
|---|---|
| `pi/hud_hub.py` (new) | `Hub` (latest values, seq, subscribers), `Client` outbox with rate limit, `format_sse()` |
| `pi/hud_sources.py` (new) | Turns reader states into fields and health, ESP status-line parsing, compass calibration file, `CarFeed`, `Poller` |
| `pi/hud_service.py` (new) | HTTP API server (8081), `fields_table()`, `main()` wiring incl. capture page and SIGTERM |
| `pi/hud_test.html` (new) | Test page driven only by `/api/events` |
| `pi/hud-service.service` (new) | systemd unit |
| `pi/capture.py` (modify) | `Recorder`: frame / status callbacks, retry opening the port |
| `README.md` (modify) | Install + use section for the service |
| `tests/test_hud_hub.py`, `tests/test_hud_sources.py`, `tests/test_hud_service.py` (new) | Tests |

---

### Task 1: Hub and rate-limited outbox

**Files:**
- Create: `pi/hud_hub.py`
- Test: `tests/test_hud_hub.py`

**Interfaces:**
- Produces:
  - `class Hub(clock=time.monotonic, min_gap=0.05, idle_drop=10.0)`
    - `update(values: dict) -> None`: store; only fields whose value differs are passed to clients; bumps the per-field timestamp for every field given.
    - `snapshot() -> dict`: `{"seq": int, "t": float, "values": dict, "updated": {field: age_s}}`.
    - `subscribe() -> Client`, `unsubscribe(client) -> None`, `clients() -> int`.
  - `class Client`: `next_batch(timeout: float) -> dict | None` returns `{"seq": int, "values": dict, "lag_ms": float}` or `None` on timeout; `.dropped: bool`. `lag_ms` = longest time, in this batch, between a value's `hub.update` and the batch being returned (the Pi's own delay, for the latency check).
  - `format_sse(event: str | None, data: dict | None) -> bytes`: `event: <e>\ndata: <json>\n\n`; with `event=None, data=None` returns the keep-alive comment `b": keep-alive\n\n"`.
- Rules: a value is a **number** only if `isinstance(v, (int, float)) and not isinstance(v, bool)`. Everything else (bool, str, None, list) goes out at once. A number goes out at once unless that client sent the same field less than `min_gap` ago; then the latest value is held until `last_sent + min_gap`. A client that hasn't called `next_batch` for `idle_drop` seconds while it has pending changes gets `dropped = True` and is unsubscribed. `seq` increases by 1 for each batch returned to any client and each snapshot shows the current seq.

- [ ] **Step 1: Write the failing tests** (`FakeClock` with a settable `.t`; `Hub(clock=fc)`; `next_batch(0)` never sleeps)

```python
def test_discrete_goes_out_at_once(self):          # update({"door_driver": True}) -> batch values == {"door_driver": True}
def test_bool_is_not_rate_limited(self):          # True at t=0, False at t=0.01 -> second next_batch(0) == {"door_driver": False}
def test_number_first_change_immediate_then_held(self):
    # t=0 speed 10 -> {"speed_kmh": 10}; t=0.01 speed 11; t=0.02 speed 12 -> next_batch(0) is None;
    # t=0.05 -> {"speed_kmh": 12}
def test_unchanged_value_not_pushed(self):        # update same value twice -> second next_batch(0) is None
def test_none_is_pushed_at_once(self):            # speed 10, then t=0.01 kml_instant None -> {"kml_instant": None}
def test_snapshot_has_values_and_ages(self):      # snapshot()["values"]["speed_kmh"] == 10; "updated" age == fc.t - t_set
def test_seq_increases(self):                     # two batches -> second seq == first seq + 1
def test_lag_ms(self):                            # update at t=0 discrete; fc.t = 0.02; next_batch(0)["lag_ms"] == 20
def test_idle_client_is_dropped(self):            # subscribe, update, fc.t += 11, hub.update(...) -> client.dropped, hub.clients() == 0
def test_two_clients_independent(self):           # client A drained, client B still gets the change
def test_format_sse(self):
    assert format_sse("change", {"a": 1}) == b'event: change\ndata: {"a": 1}\n\n'
    assert format_sse(None, None) == b": keep-alive\n\n"
```

- [ ] **Step 2: Run, expect FAIL** — `python3 -m unittest tests.test_hud_hub -v` → `ModuleNotFoundError: hud_hub`
- [ ] **Step 3: Implement `pi/hud_hub.py`** with one `threading.Condition` per client; `next_batch` waits until something is due or `timeout`.
- [ ] **Step 4: Run, expect PASS** — same command; then the full suite `python3 -m unittest discover -s tests -q` → `OK`
- [ ] **Step 5: Commit** — `git add pi/hud_hub.py tests/test_hud_hub.py && git commit -m "HUD hub: latest values, per-screen outbox, 50 ms leading-edge rate limit"`

---

### Task 2: Recorder callbacks and retrying the port

**Files:**
- Modify: `pi/capture.py` (`Recorder.__init__`, `_run`, `_line`, `send`, `close`)
- Test: add to `tests/test_recorder_feed.py`. Its `bare_recorder()` builds a `Recorder` with `__new__` (no `__init__`), so give it `on_frame = on_status = None` too, and read the callbacks in `_line` as attributes that may be `None`.

**Interfaces:**
- Produces: `Recorder(port, path, on_frame=None, on_status=None, retry_open=False)`
  - `on_frame(t: float, can_id: int, data: bytes)` called for every good frame line (`parts[1]` = ID hex, `parts[3]` = data hex), after the existing counting / writing.
  - `on_status(text: str)` called with the status text (the line without `#`).
  - `retry_open=True`: a failure to open the port is not raised; the reader thread retries every 2 s. `send()` does nothing while closed. `.connected: bool`.
  - Exceptions inside a callback are caught and printed once per kind; they never stop the reader.
- Existing behaviour and `capture.py` CLI unchanged (defaults keep `retry_open=False`).

- [ ] **Step 1: Write the failing tests**

```python
def test_on_frame_gets_id_and_bytes(self):        # _line(b"123456 1A3 8 0011223344556677", 5.0) -> on_frame(5.0, 0x1A3, bytes.fromhex("0011223344556677"))
def test_on_status_gets_text(self):               # _line(b"# radio paired=- last=0s", 1.0) -> on_status("radio paired=- last=0s")
def test_callback_error_does_not_stop_reader(self):  # on_frame raises -> next _line still counts the frame
def test_retry_open_missing_port_does_not_raise(self):  # Recorder("/dev/does-not-exist", None, retry_open=True) -> .connected False; close() returns
```

- [ ] **Step 2: Run, expect FAIL** — `python3 -m unittest tests.test_recorder_feed -v`
- [ ] **Step 3: Implement** in `capture.py`.
- [ ] **Step 4: Run the full suite, expect OK**
- [ ] **Step 5: Commit** — `git commit -am "Recorder: frame/status callbacks, optional retry when the port is missing"`

---

### Task 3: Field mapping, health rules, compass calibration file

**Files:**
- Create: `pi/hud_sources.py` (pure functions + `CalStore`)
- Test: `tests/test_hud_sources.py`

**Interfaces:**
- Consumes: state dicts from `sensors_web.GpsReader.state()`, `Compass.state()`, `Dht.state()`; `label_ui.pi_health()` → `{"temp": float|None, "throttled": {"now","since_boot","low_volt_now","low_volt_earlier"}|None}`.
- Produces (all return `dict` of fields):
  - `status_fields(text: str) -> dict`: `"radio paired=<mac> ... last=<N>s"` → `{"health.radio": "ok"}` if N ≤ 3 else `"lost"`; `paired=-` → `"unpaired"`. `"stats ... key=on|off ..."` → `{"health.key": "on"|"off"}`. Anything else → `{}`.
  - `can_health(age: float | None) -> dict`: `{"health.can": "ok"}` if age is not None and ≤ 2.0 else `"stale"`.
  - `key_health(age: float | None) -> dict`: `{"health.key": "unknown"}` if age is None or > 5.0 (no ESP32-A `stats` line for 5 s: the radio is down, so the last key state can't be trusted), else `{}`.
  - `gps_fields(s: dict) -> dict`: `gps.lat, gps.lon, gps.speed_kmh, gps.course, gps.sats_used, gps.hdop, gps.alt_m, gps.valid, gps.utc` + `health.gps`: `"fix"` if valid and age ≤ 3, `"searching"` if age ≤ 3, else `"no data"` (lat/lon/speed/course are `None` when not valid).
  - `compass_fields(s: dict) -> dict`: `compass.heading` (rounded to whole degrees, `None` if no reading), `compass.ok` (bool), `compass.calibrated` (both `cal_span` values ≥ `CAL_MIN_SPAN`), `health.compass` `"ok"`/`"missing"`.
  - `cabin_fields(s: dict) -> dict`: `cabin.temp_c`, `cabin.humidity`, `health.cabin` `"ok"` if age ≤ 15 else `"stale"`.
  - `pi_fields(h: dict) -> dict`: `pi.temp_c`, `pi.throttled_now`, `pi.low_volt_now`.
  - `CAL_MIN_SPAN = 1500` (raw counts; a starting value to adjust from bench data, see Task 7).
  - `class CalStore(path, min_interval=60.0, clock=time.monotonic)`: `load() -> dict | None` (None if missing or unreadable); `maybe_save(cal: dict) -> bool` writes only if X or Y span grew since the last save and `min_interval` passed (atomic: write `path + ".tmp"`, `os.replace`); `clear() -> None` deletes the file.

- [ ] **Step 1: Write the failing tests**

```python
def test_radio_ok_lost_unpaired(self):   # "radio paired=40:2B:D6:43:E0:34 pkts=9 lost=0 ... last=0s" -> ok; "... last=5s" -> lost; "radio paired=- ..." -> unpaired
def test_key_from_esp32a_stats(self):    # "stats fps=0 ... key=on radio=paired ..." -> {"health.key": "on"}; B's "radio ... key=free ..." gives no health.key
def test_can_health(self):               # 1.0 -> ok, 2.5 -> stale, None -> stale
def test_key_unknown_when_esp32a_silent(self):  # key_health(1.0) == {}; key_health(6.0) == {"health.key": "unknown"}; key_health(None) same
def test_gps_no_fix_and_fix(self):       # {"valid": False, "age": 0.5, ...} -> health.gps searching, gps.lat None; valid+age 0.5 -> fix; age 4 -> "no data"
def test_compass_calibrated_threshold(self):  # cal_span [1600, 1600] -> True; [1600, 900] -> False; xyz None -> health.compass missing, heading None
def test_cabin_stale(self):              # age 3 -> ok, age 20 -> stale, age None -> stale
def test_pi_fields(self):                # {"temp": 51.2, "throttled": {"now": False, "low_volt_now": True, ...}} -> pi.temp_c 51.2, pi.low_volt_now True
def test_calstore_saves_only_on_growth_and_interval(self):  # tmp dir; first save True; same span False; bigger span within 60 s False; after 60 s True; load() round-trips; clear() -> load() None
```

- [ ] **Step 2: Run, expect FAIL** — `python3 -m unittest tests.test_hud_sources -v`
- [ ] **Step 3: Implement** the functions and `CalStore` in `pi/hud_sources.py`.
- [ ] **Step 4: Run the full suite, expect OK**
- [ ] **Step 5: Commit** — `git commit -m "HUD sources: field mapping, health rules, compass calibration file"` (add both files)

---

### Task 4: CarFeed and Poller (sources into the hub)

**Files:**
- Modify: `pi/hud_sources.py`
- Test: `tests/test_hud_sources.py`

**Interfaces:**
- Consumes: `Hub.update` (Task 1), `Recorder` callbacks (Task 2), Task 3 functions, `signals.Decoder`.
- Produces:
  - `class CarFeed(hub, decoder=None, clock=time.monotonic)`: `on_frame(t, can_id, data)` → `decoder.feed` → `hub.update(changes)` if any; `on_status(text)` → `hub.update(status_fields(text))` if any, and records `.last_stats` (clock time) when the text starts with `stats`.
  - `class Poller(hub, rec, car_feed, gps, compass, dht, cal_store, health_fn=label_ui.pi_health, clock=time.monotonic)`: `.start()` runs a daemon thread; `poll_once(now: float) -> None` does one round (tests call it directly):
    - every call: `can_health(age of rec.last_frame)`, `key_health(age of car_feed.last_stats)`, `gps_fields`, `compass_fields`, `cabin_fields` → `hub.update`;
    - `cal_store.maybe_save(compass.cal)` (read under `compass.lock`);
    - every 3 s: `pi_fields(health_fn())`.
    - The thread calls `poll_once` every 0.1 s. On start, a saved calibration (`cal_store.load()`) is copied into `compass.cal`.
  - `reset_compass(compass, cal_store) -> None`: `compass.reset_cal()` under its lock + `cal_store.clear()`.

- [ ] **Step 1: Write the failing tests** (fakes: a hub recording `update` calls; reader fakes with `.state()`, `.lock`, `.cal`)

```python
def test_carfeed_door_change_reaches_hub(self):   # two 0x425 frames with the driver-door bit (CONFIRM=2) -> hub got {"door_driver": True}
def test_carfeed_matches_plain_decoder(self):     # feed the frames used in tests/test_signals.py through CarFeed and through Decoder directly -> same final values
def test_carfeed_status_line(self):               # on_status("radio paired=- last=0s") -> hub got {"health.radio": "unpaired"}
def test_poller_round(self):                      # poll_once(now) -> hub got health.can, gps.*, compass.*, cabin.*; pi.* only on first call and again after 3 s
def test_poller_key_unknown_after_silence(self):  # car_feed.last_stats = now - 6 -> hub got {"health.key": "unknown"}
def test_poller_loads_saved_calibration(self):    # cal_store with saved span -> after start-up load, compass.cal equals the saved dict
def test_reset_compass_clears_file(self):         # reset_compass -> compass.cal spans reset, cal_store.load() is None
```

- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement** `CarFeed`, `Poller`, `reset_compass`.
- [ ] **Step 4: Run the full suite, expect OK**
- [ ] **Step 5: Commit** — `git commit -am "HUD sources: CarFeed and Poller feed the hub"`

---

### Task 5: API server and test page

**Files:**
- Create: `pi/hud_service.py` (server part), `pi/hud_test.html`
- Test: `tests/test_hud_service.py`

**Interfaces:**
- Consumes: `Hub`, `format_sse` (Task 1); `reset_compass` (Task 4); `signals.SIGNALS`, `signals.COMPUTED`.
- Produces:
  - `fields_table() -> dict`: `{field: {"unit": str, "label": str}}` for every decoder signal and computed value (from their `unit` / `label`) plus every `gps.*`, `compass.*`, `cabin.*`, `pi.*`, `health.*` field (a `SENSOR_FIELDS` dict in this file).
  - `make_api_server(hub, on_compass_reset, port: int) -> ThreadingHTTPServer` (`daemon_threads = True`, bound `0.0.0.0`). Routes:
    - `GET /api/state` → `hub.snapshot()` JSON.
    - `GET /api/events` → `text/event-stream`, `Cache-Control: no-cache`; first `format_sse("snapshot", hub.snapshot())`, then `format_sse("change", batch)` per `client.next_batch(15)`, keep-alive on `None`; ends when `client.dropped` or the socket write fails, always calling `hub.unsubscribe`.
    - `GET /api/fields` → `fields_table()`.
    - `POST /api/compass/reset` → calls `on_compass_reset()`, returns `{}`.
    - `GET /` → `hud_test.html`.
    - All `/api/*` responses carry `Access-Control-Allow-Origin: *`.
  - `hud_test.html`: `EventSource('/api/events')`; on `snapshot` render all fields grouped by prefix (car = no prefix, gps, compass, cabin, pi, health) with value, unit (from `/api/fields`), and age; on `change` update and briefly highlight; header shows connected / reconnecting, the last `seq`, and the last and worst `lag_ms` of the past minute.

- [ ] **Step 1: Write the failing tests** (start the server on port 0 in a thread; use `http.client`)

```python
def test_state_endpoint(self):              # hub.update({"speed_kmh": 10}) -> GET /api/state JSON values.speed_kmh == 10, CORS header "*"
def test_events_snapshot_then_change(self): # read stream: first event "snapshot"; hub.update({"door_driver": True}) -> next event "change" with values {"door_driver": True}
def test_disconnect_unsubscribes(self):     # open /api/events, close the socket, hub.update(...) a few times -> hub.clients() == 0 within 2 s
def test_fields_cover_signals_and_sensors(self):  # every signals.SIGNALS name, "gps.lat", "health.can" in fields_table()
def test_compass_reset_calls_back(self):    # POST /api/compass/reset -> callback called once
def test_starts_with_nothing_attached(self):  # Poller over readers built with bogus ports (GpsReader("/dev/none"), Compass(99), Dht()) + one poll_once -> /api/state has health.gps "no data", health.compass "missing", health.can "stale"
```

- [ ] **Step 2: Run, expect FAIL** — `python3 -m unittest tests.test_hud_service -v`
- [ ] **Step 3: Implement** `make_api_server`, `fields_table`, `hud_test.html`.
- [ ] **Step 4: Run the full suite, expect OK.** Then open the test page locally: `python3 -c` a small script that builds a hub + server on 8081 and calls `hub.update` in a loop; the page in a browser shows values changing without reload.
- [ ] **Step 5: Commit** — `git add pi/hud_service.py pi/hud_test.html tests/test_hud_service.py && git commit -m "HUD service: push API (state, events, fields) and live test page"`

---

### Task 6: main(), capture page inside, shutdown, systemd, README

**Files:**
- Modify: `pi/hud_service.py` (add `main()`)
- Create: `pi/hud-service.service`
- Modify: `README.md` (new section "HUD service" after "Decode and replay")
- Test: `tests/test_hud_service.py`

**Interfaces:**
- Consumes: everything above; `label_ui.make_server(rec, port, log_dir, new_path)`; `capture.new_log_path(log_dir)`; `sensors_web.GpsReader/Compass/Dht`.
- Produces:
  - `main(argv=None)` with options `--car-port /dev/ttyAMA5 --gps /dev/serial0 --i2c-bus 6 --api-port 8081 --capture-port 8080 --log-dir captures --cal compass_cal.json`. Builds `Hub`, `Decoder`, `CarFeed`, `Recorder(car_port, None, on_frame, on_status, retry_open=True)`, the three readers, `CalStore`, `Poller`; starts the API server and `label_ui.make_server(...)` each in a thread; prints both URLs.
  - `shutdown(rec, servers) -> None`: `rec.close()` (closes any recording), `server.shutdown()` for each. Installed as the SIGTERM and SIGINT handler.
  - `hud-service.service`: like `acc-shutdown.service`, plus `User=ceetoo`, `WorkingDirectory=/home/ceetoo/xpander-can-capture/pi`, `ExecStart=/usr/bin/python3 hud_service.py`, `After=multi-user.target`, `Restart=always`, `RestartSec=2`, `KillSignal=SIGTERM`, `TimeoutStopSec=10`.

- [ ] **Step 1: Write the failing test**

```python
def test_shutdown_closes_recording(self):
    # Recorder built like Task 2's tests, start_recording(tmp/"x.log.gz"), _line a few frames,
    # shutdown(rec, []) -> gzip.open(...).read() decodes and contains the frames
```

- [ ] **Step 2: Run, expect FAIL**
- [ ] **Step 3: Implement** `main`, `shutdown`, the unit file.
- [ ] **Step 4: README section** with: what it is; install
  ```
  cd ~/xpander-can-capture && git pull
  sudo cp pi/hud-service.service /etc/systemd/system/
  sudo systemctl daemon-reload && sudo systemctl enable --now hud-service
  systemctl status hud-service --no-pager
  ```
  addresses (`http://<pi-ip>:8081` test page, `:8080` capture page); `journalctl -u hud-service -f` for logs; **before using `capture.py` or `sensors_web.py`: `sudo systemctl stop hud-service`**; the serial console must be off (`sudo raspi-config nonint do_serial_cons 1`); recordings only hold the 15 HUD IDs.
- [ ] **Step 5: Run the full suite, expect OK**
- [ ] **Step 6: Commit** — `git add pi/hud_service.py pi/hud-service.service README.md tests/test_hud_service.py && git commit -m "HUD service: main, capture page on 8080, clean shutdown, systemd unit, README"` and `git push`

---

### Task 7: On the Pi (with the user)

No code unless something fails. The user runs the commands; report results back.

- [ ] **Step 1: Install** (README commands). Expected: `systemctl status` shows `active (running)`; journal prints both URLs.
- [ ] **Step 2: Desk test** at `http://10.49.133.9:8081`: `gps.*` updating (or `health.gps searching` indoors), `compass.heading` follows turning the board, `cabin.temp_c` / `cabin.humidity` set and jump when breathed on, `pi.temp_c` set, `health.can` `stale` (no car). No browser refresh used.
- [ ] **Step 3: Compass threshold:** turn the board a full circle flat; read `cal_span` from `journalctl` or `/api/state`; if a full turn gives less than `CAL_MIN_SPAN`, set it to about 70 % of the observed span and commit.
- [ ] **Step 4: Reboot test:** `sudo reboot`; without SSH, the test page comes back by itself; `compass.calibrated` keeps its value.
- [ ] **Step 5: Car test:** key on → `health.can ok`, `health.key on`, `health.radio ok`; open a door, change gear, drive: values follow live. Start a recording on `:8080`, make a mark, stop; the test page stays live throughout; the log appears in the Logs tab.
- [ ] **Step 6: Latency:** open and close a door 5 times; the test page's worst `lag_ms` (Pi side) plus `ping -c 5 10.49.133.9` from the phone (Wi-Fi side) must stay ≤ 100 ms together.
- [ ] **Step 6b: Heat / CPU:** after 10 minutes of driving with the test page open, `top -b -n 1 | grep python3` shows the service below about 15 % CPU, and `pi.temp_c` stays below 70 °C. If not, stop and fix before leaving the service enabled (the capture script heated the Pi once before).
- [ ] **Step 7: Key off** → Pi shuts down via `acc-shutdown`; the last recording (if any) is readable.
- [ ] **Step 8: Update memory** (`xpander-hud-decoder-plan.md`): service built, API on 8081, next = dashboard.
