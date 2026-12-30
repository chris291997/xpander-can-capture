# Xpander CAN capture

Find the **door, lock and lamp signals** on the CAN bus of a **2025 Mitsubishi Xpander**, so the
[Xpander HUD](../xpander-hud) dashboard can show real door status.

Standard OBD2 has no door data. Mitsubishi's body computer (ETACS) handles doors and lights over
CAN, but its message IDs aren't public. So we **listen** to the **body CAN** behind the dash (the
**yellow** and **violet** wires at the instrument cluster / infotainment wiring) while opening each
door, and let a script find which bits change. (The OBD port isn't used: it's a silent
diagnosis-only line, see [Capture session](#capture-session-in-the-car-about-30-minutes).)

**Safety:** listen-only twice over. The ESP32 runs its CAN controller in **listen-only** mode (never
transmits, never acknowledges), and the transceiver's transmit input (TX on the module) is **wired to 3.3V**, so
it physically can't drive the bus even while the ESP32 boots. During the capture **nothing takes power
from the car**: the Pi and the ESP32 run on a power bank.

```
 Body CAN behind the dash
   yellow (CAN-H) ──┐
   violet (CAN-L) ──┴──> SN65HVD230 ──> ESP32 ──USB──> Raspberry Pi 4B <──SSH / web page── phone
 chassis bolt ─────────────────────> ESP32 GND            └── USB-C ── power bank
```

---

## The plan, step by step

**Current phase: 3 (capturing in the car).** Body CAN found and first captures analysed (doors, locks, lamps, gear); the remaining signals are being recorded with the phone label page.

### Phase 1: Buy the parts
Everything in [Parts](#parts): ESP32, SN65HVD230 module, back-probe needles, jumper wires, Wago
connectors, power bank, USB cables, and the tools (multimeter, soldering iron, tape, stripper).
Tick them off in the [Order checklist](#order-checklist).

### Phase 2: Prepare at home (about 1–2 hours, no car)
1. **Prepare the module** (SN65HVD230 / VP230, [details](#esp32--sn65hvd230)): its pins come
   pre-soldered. Check that **TX** beeps to the chip's leg 1 and **RX** to leg 4, solder a short
   wire on the back from **TX to 3.3V**, keep the **yellow jumper off** and **remove the "121"
   resistor** ([Termination](#termination-the-120-ω-jumper)). Multimeter: 3.3V to TX beeps; CANH to
   CANL reads **OL** once the resistor is out.
   Step by step with drawings: [multimeter page, "Prepare the CAN module" tab](docs/multimeter.html#canmod).
   New to the multimeter? See the [Multimeter guide](#multimeter-guide) (checks 1–2).
2. **Flash the ESP32** from the PC with Arduino IDE ([Setup 1](#1-flash-the-esp32-once-from-the-pc)).
   The Serial Monitor shows `ready` and a status line every second.
3. **Set up the Pi** ([Setup 2](#2-prepare-the-raspberry-pi-4b)): Raspberry Pi OS with SSH and the
   phone hotspot's Wi-Fi, connect from Termux, install the tools, `git clone` this repo.
4. **Wire the ESP32 to the module:** 3 jumper wires: 3.3V → 3V3, GND → GND, RX → G4 ([Wiring](#esp32--sn65hvd230)).
5. **Desk test** ([Setup 3](#3-desk-test)): ESP32 into the Pi, `capture.py --check` finds it.
   "No CAN frames" is expected without the car.
6. **Prepare the probe leads** ([Body CAN wires](#body-can-wires-behind-the-dash)):
   - two back-probe needles with leads: one for **yellow → module CANH**, one for **violet → module
     CANL** (label them)
   - a ground lead with a ring terminal or clip for a **chassis bolt → ESP32 GND** (a second GND pin)
   - charge the **power bank** ([Power](#power-for-the-pi)); nothing is powered from the car

### Phase 3: Capture in the car (about 30–45 minutes, parked)
1. **Ignition off.** Find the yellow / violet pair behind the dash and a chassis bolt. Back-probe
   one needle into each wire (nothing cut). Check the bus termination: yellow ↔ violet about
   **60 Ω** ([Multimeter guide](#multimeter-guide) check 6).
2. **Ignition ON, engine off.** Check the ground bolt and the two wires ([Multimeter guide](#multimeter-guide)
   checks 3–5): bolt ↔ 12 V socket about 12 V, yellow about 2.7–2.8 V, violet about 2.2–2.3 V.
3. **Ignition off.** Connect the needle leads to the module (yellow → CANH, violet → CANL) and the
   ground lead to the bolt, then the ESP32 to the Pi and the Pi to the power bank.
4. **Ignition ON, engine off.** Check 7: the module's screws show the same voltages, so the needles
   make contact. Wait about a minute for the Pi to boot and join the hotspot.
   On the phone: `capture.py --kbps 500 --check` should show CAN messages (about 65 IDs, ~1,900 frames/s).
5. Start the **web capture** (`capture.py --kbps 500 --web --out ~/xpander-can-logs`), open the page
   on the phone, **Logs tab → Start recording**, then do each action and tap its button:
   - 20 seconds untouched
   - each door and the tailgate opened and closed
   - lock and unlock
   - headlights, high beam, left and right signals, hazards
   - each button counts its taps against a target
6. **Finish:** Logs tab → **Stop recording**, Ctrl+C in Termux, `sudo poweroff`, ignition off,
   then take the needles out.

Details: [Capture session](#capture-session-in-the-car-about-30-minutes).

### Phase 4: Analyse (about 15 minutes, at home)
1. Run `analyze.py` on the recording ([Analyse](#analyse)): it lists the bits that changed for each action.
2. Copy the recording to the PC and go through the results.
3. **Three possible outcomes:**
   - **Per-door bits found** (best): exactly which door is open.
   - **Only an "any door open" bit:** the HUD can show "a door is open".
   - **Nothing for the doors:** they're not on this body CAN pair. Plan B is asking the ETACS
     module directly with read-only diagnostic requests (needs more research first).

### Phase 5: Confirm (about 10 minutes in the car)
A short second session watching only the bits we found while opening and closing the doors, to
make sure they're right.

### Phase 6: Build the real thing (later)
Planned setup: a **Raspberry Pi 4B driving a DFRobot 8.8″ bar screen** on the dash, without Android
Auto. Built in three stages, the same three as the buttons on `docs/wiring-diagram.html` (every
wire) and shown in place on `docs/wiring-layout.html` (where everything goes). The 12 V parts
(converter, delay relay, optocoupler, Wagos) go in one closed **power box**: `docs/power-box.html`
shows what goes inside and what stays outside, with the wiring, a to-scale layout and the holes.

| Stage | Adds | Details |
|---|---|---|
| **Stage 1** | Pi + CAN reader (body CAN tap) + GPS + cabin temperature / humidity (DHT11) + safe shutdown (delay relay, optocoupler), permanent power. No screen yet: set up over SSH. | Steps 1, 2 and 4 below, [CAN tap](#permanent-can-tap-stage-1), [GPS](#stage-1-gps-bn-880), [DHT11](#stage-1-cabin-temperature--humidity-dht11), [Permanent install power](#permanent-install-power-later) |
| **Stage 2** | DFRobot 8.8″ screen + the dashboard | Step 3 below |
| **Stage 3** | Dashcam: SSD, powered hub, 3 cameras | [Dashcam](#stage-3-dashcam-front-rear-cabin-much-later) |

1. **CAN tap:** the module stays on the body CAN pair (yellow / violet) behind the dash, now with
   non-cutting T-taps or soldered splices instead of needles ([Permanent CAN tap](#permanent-can-tap-stage-1)).
   **Its yellow jumper stays off and its "121" resistor is removed** ([Termination](#termination-the-120-ω-jumper)): no 120 Ω on the car's bus.
2. **ESP32 firmware:** reads only the door, lock and lamp bits and sends them to the Pi over USB.
3. **Dashboard on the Pi** (Stage 2): shows those states (each door, turn signals, headlights, high
   beam, cabin temperature and humidity) on the 8.8″ screen.
4. **Permanent power:** 12 V from the **fuse box** and ground from the **chassis**, with the
   **delay relay + optocoupler** so the Pi always gets to shut down cleanly when the key goes off.
   See [Permanent install power](#permanent-install-power-later).

(Alternative kept open: ESP32 → Bluetooth → the Xpander HUD phone app on Android Auto.)

### Stage 1: GPS (BN-880)
The Pi has no GPS of its own, so add a small receiver.

**Accuracy** of a modern receiver: about **2–3 m** on open road, **3–10 m** in towns, near buildings
or under trees; it drifts or drops out under flyovers, in tunnels and in multi-storey car parks.
That's about the same as a phone's raw GPS. Phones look better because they combine GPS with
motion sensors, Wi-Fi and cell towers, and snap you onto the road.

**What to buy:**
- A **u-blox M8 or M10 GNSS receiver** (M10 is newer and better). It uses several satellite systems
  at once (GPS, Galileo, BeiDou, GLONASS) and can update **5–10 times a second** for smoother movement.
- Easiest form: a **USB GNSS dongle** with a cable, plug-and-play with Linux's `gpsd`. It takes a
  USB port, so plan for the powered hub.
- **Antenna placement matters most:** on **top of the dashboard near the windscreen**, not under the
  dash. Best: an **external active antenna** (small magnetic puck) on the dash top or roof.
- Roughly ₱400–1,500 depending on M8/M10 and the antenna.

**Making the position look accurate on the map** (two of these already exist in the Xpander HUD app
and can be reused):
1. **Snap to the road:** pick the most likely road using road direction, one-way streets and the
   previous road, so 5 m of error never shows as driving off the road.
2. **Smooth movement between fixes:** the app's "Glide" code predicts the position every frame from
   speed and heading, so the car doesn't jump.
3. **New with CAN:** the car's **real wheel speed** keeps the position moving accurately through
   tunnels and under flyovers when GPS drops out.
4. **Optional upgrade:** a receiver with **built-in dead reckoning** (u-blox NEO-M8U or ZED-F9R)
   keeps tracking without satellites using its own motion sensors. Costs more; only worth it if
   tunnels and car parks matter.

**Chosen module: BN-880 (u-blox M8, Beitian)**, for the best reception of the cheap boards.

| | BN-180 | BN-220 | **BN-880** |
|---|---|---|---|
| Chip | u-blox M8 | u-blox M8 | u-blox M8 (same) |
| Antenna | ~18 mm | ~25 mm | **~28 mm, best reception** |
| Extra | — | — | **compass** (used: heading when parked or slow, see below) |

Avoid "NEO-6M" (old, GPS only, often counterfeit) and listings named "NEO-8M" (not a real u-blox
part name; often relabelled older chips). A genuine NEO-M8N with an external roof antenna is the
upgrade path if the BN-880 on the dash isn't good enough.

Wiring page with your photos and which side faces up: [docs/gps-pi-wiring.html](docs/gps-pi-wiring.html).

**Wiring to the Pi's pins** (check the labels printed next to the BN-880's connector; cable colours
vary). All 6 wires are used:

| BN-880 | Raspberry Pi |
|---|---|
| VCC | **Pin 1 (3.3 V)**: keeps its signals at 3.3 V, which the Pi's pins need |
| GND | Pin 6 (GND) |
| TX | **Pin 10** (GPIO 15, RX) |
| RX | **Pin 8** (GPIO 14, TX) |
| SDA (compass) | **Pin 15** (GPIO 22, I²C bus 6 SDA) |
| SCL (compass) | **Pin 16** (GPIO 23, I²C bus 6 SCL) |

Its cable has small 1.25 mm 6-pin plugs on both ends. Either buy a `1.25mm 6 pin to dupont female`
cable, or cut one plug off and join the wires to female Dupont jumpers (solder + heat-shrink).

**Pi setup (one time):** in `raspi-config` enable the serial port hardware and turn off the serial
login console; add `dtoverlay=miniuart-bt` to the boot config (on the Pi 4, Bluetooth normally uses
the good serial port; this moves it to the other one, so Bluetooth still works for the Android Auto dongle). Then `gpsd` reads it at the default 9600 baud. Later we can raise it to
10 updates per second for smoother movement.

**Compass (heading when parked or slow).** GPS only knows which way the car faces while it's
moving (above about 5–10 km/h). The BN-880's compass chip knows it even when parked, starting off
or crawling in traffic, so the HUD's arrow is right as soon as the car starts.
- **Why pins 15 / 16, not the usual I²C pins 3 / 5:** pin 5 (GPIO3) is the shutdown signal from the
  optocoupler, and it has to stay there: it's the only pin that can wake a halted Pi. The Pi 4 has
  spare I²C buses; bus 6 uses pins 15 and 16.
- **Pull-ups:** pins 15 / 16 have no pull-up resistors on the Pi, so they must come from the
  BN-880 (most compass boards have them). Check: BN-880 powered from pins 1 and 6, SDA / SCL not
  yet on the Pi, meter on DC V: SDA and SCL to GND read about **3.3 V** → pull-ups present. If they
  read 0 V, add a **4.7 kΩ** resistor from each to pin 1 (3.3 V). Step by step: [check 13](#permanent-install-checks-stage-1-later). Nothing can exceed 3.3 V either
  way, because the BN-880 runs on 3.3 V.
- **Pi setup:** add `dtoverlay=i2c6` to `/boot/firmware/config.txt`, then `i2cdetect -y 6` shows
  **0x0D** (QMC5883L chip, newer boards) or **0x1E** (HMC5883L, older boards): that picks the driver.
- **Accuracy in a car:** the steel body and wiring bend the magnetic field, so a raw reading can be
  10–30° off. Three fixes:
  1. **Mount it** flat and fixed, printed arrow pointing straight ahead, away from speakers and
     the 12 V wires.
  2. **Calibrate once:** drive slowly in a full circle.
  3. **Let the GPS correct it:** while driving straight above about 20 km/h the GPS heading is very
     accurate, and the software keeps adjusting the compass against it. The HUD uses the GPS heading
     above about 10 km/h and the corrected compass below that: about ±5–10° when stopped.

**What to expect:** the **TX** LED blinks when it sends data; **PPS** blinks once a second when it
has a fix. The first fix takes 30 s–2 min, then a few seconds (backup battery). About 2–5 m
accuracy while driving.

**Placement inside the car:**
- On **top of the dashboard near the bottom of the windscreen**, sticker side **up**, lying flat.
- Away from metal and a few cm from the screen and Pi electronics. Not under the dash or in the glovebox.
- Neater: **under the plastic top cover of the dash**, close to the windscreen (plastic doesn't block
  GPS; metal does). Test the fix there before closing up.
- **Metallic window tint can block GPS.** Test: fix outside the car vs on the dash. If it fails
  inside only, the tint is the cause; use an external roof antenna. If your phone's GPS tracks well
  on the dash, the BN-880 will too.

**Case:** plastic only, antenna side up under thin plastic (≤ 2–3 mm).
- Search `BN-880 case`, or a small `ABS project box 50x50` (the board is about 28 × 28 × 10 mm).
- It must survive dash heat (**70–80 °C** in the sun): **ABS, ASA or PETG**, **not PLA** (warps at
  about 55–60 °C). For a 3D print, ask for PETG or ASA.
- Mount with **3M VHB** double-sided tape.

**Bonus:** the Pi has no clock that keeps time while powered off, so GPS also sets the **correct
time** every drive, which the dashcam clips will need.

### Stage 1: Cabin temperature + humidity (DHT11)
A **DHT11** module (already have) gives the HUD the **cabin temperature and humidity**.

Wiring page with your photo: [docs/dht-pi-wiring.html](docs/dht-pi-wiring.html).

**The module:** a small 3-pin board with the pull-up resistor already on it and a red power LED.
Pins **VCC / DATA / GND** (check the labels printed on the board).

| DHT11 | Raspberry Pi |
|---|---|
| VCC | **Pin 17 (3.3 V)** |
| DATA | **Pin 7** (GPIO 4) |
| GND | **Pin 14** (GND) |

- **Never 5 V:** the pull-up on the board pulls DATA up to VCC, so on 5 V the DATA wire would carry
  5 V into the Pi's pin 7. On 3.3 V it's safe.
- **No clash** with the pins already in use: pin 1 (3.3 V, GPS), pin 5 (GPIO3, shutdown signal),
  pins 6 / 9 (GND), pins 8 / 10 (GPS serial), pins 15 / 16 (compass, I²C bus 6).
- The red LED lights when it has power.

**Pi setup (one time):** add `dtoverlay=dht11,gpiopin=4` to `/boot/firmware/config.txt` and reboot.
Then:
```
cat /sys/bus/iio/devices/iio:device0/in_temp_input               # e.g. 29000 = 29.0 °C
cat /sys/bus/iio/devices/iio:device0/in_humidityrelative_input   # relative humidity
```
Values are in thousandths (29000 = 29.0 °C). Supply check: [check 14](#permanent-install-checks-stage-1-later).

**Check page for the GPS, compass and DHT11:** `python3 ~/xpander-can-capture/pi/sensors_web.py`, then open
`http://<pi-ip>:8082` (live position, satellites, compass heading, cabin temperature / humidity).

**Where to mount it:** a **shaded** spot in the cabin, **away from the Pi** (it's warm), the **AC
vents** and **direct sun**, so it measures the cabin air and not a nearby heat or cold source.

**Range and accuracy:** **0–50 °C ±2 °C**, **20–90 % RH ±5 %**. A parked car in the sun can get
hotter than 50 °C: that doesn't harm the sensor, the readings just aren't accurate above 50 °C (and
the Pi is off while parked anyway).

**Upgrade:** a **DHT22** is a drop-in replacement (same 3 pins, same wiring) with a wider range
(**−40–80 °C**) and better accuracy (**±0.5 °C**).

### Stage 3: Dashcam: front, rear, cabin (much later)
Only after Stages 1 and 2 are done: the DFRobot screen installed, the HUD working well, GPS in.

**Cameras:** USB cameras **with built-in H.264** (e.g. ELP "H.264 USB camera"). They compress the
video themselves, so the Pi only saves the stream. Its own encoder is limited to about one
1080p30 stream in total, too little for three cameras.

| Camera | Where | Type |
|---|---|---|
| Front | Behind the rear-view mirror, facing forward | H.264 USB, 1080p, wide angle |
| Rear | Top of the tailgate glass, inside the car (no weatherproofing needed) | H.264 USB, 720p–1080p, long cable |
| Cabin | Next to the mirror, facing the cabin | H.264 USB with **infrared night vision** |

**What it needs:**
- **Storage:** an **SSD on USB 3**, not the SD card (constant recording wears SD cards out). About
  6–8 GB per hour for 3 cameras, so 256 GB holds 30+ hours before looping.
- **Loop recording:** 1–3 minute clips, oldest deleted when full (ffmpeg segments).
- **Event lock** (optional): an accelerometer detects a jolt and protects that clip.
- **Powered USB hub:** ESP32 + SSD + 3 cameras is more than the Pi 4's 4 USB ports.
- **Rear cable:** about 4–5 m; use an active USB extension or a long-cable camera.
- **Power:** cameras add about 1–1.5 A at 5 V, bringing the total close to the XY-3606T's 6 A.
  Re-check `vcgencmd get_throttled` with everything running; move to a bigger converter if needed.

**SSD write safety** (the read-only SD card doesn't protect the SSD):
- Format it **ext4** (journaled), not exFAT/NTFS.
- Record **1–3 minute segments** as **MPEG-TS (.ts)** or **fragmented MP4**: they stay playable if
  power is cut mid-recording (a plain MP4 doesn't).
- Write each finished clip to disk immediately; run `fsck` on the SSD at every boot.
- **SSD, not HDD:** spinning disks dislike vibration, heat and sudden power loss.

**Shutdown:** already handled by the delay relay from Stage 1 (see
[Delayed shutdown](#delayed-shutdown-delay-relay--optocoupler)). With the dashcam, on key off the Pi
first closes the current clip and unmounts the SSD, then shuts down, all within the relay's 90 s.

**Limits:**
- **Records only while the ignition is on.** No parking mode unless we add always-on power with a
  battery-voltage cutoff.
- **Heat:** the Pi needs a case with a fan, out of direct sun.
- A ready-made 3-channel dashcam is more reliable for evidence recording. The Pi route is for
  integration with the HUD (camera views on the screen, clips tagged with speed and location).

### Safety throughout
- The CAN side **can't transmit**: the firmware only listens, and the TX → 3.3V wire stops the module
  from transmitting even if the firmware fails.
- **Capture (phases 3–5):** nothing is powered from the car (power bank). Push the needles in and
  take them out **only with the ignition off**, and never leave the rig connected overnight.
- **Yellow is CAN-H here, but yellow connectors and conduit elsewhere are airbags.** Only probe the
  thin yellow / violet pair at the cluster / infotainment wiring, and confirm it by voltage (checks 4–5)
  before tapping it.
- **Permanent install:** fused at the fuse box (add-a-fuses), CAN tapped with non-cutting T-taps or
  soldered splices, never scotch-locks.

---

**Multimeter:** `docs/multimeter.html`: how to use the ANENG SZ304, a home test of the HW-688 (from the old OBD power plan), and
the dial setting for every check.

**ESP32 ↔ CAN module:** `docs/esp32-can-wiring.html`: the 3 jumper wires drawn on photos of the
actual boards (the photos stay on the PC in `docs/parts/`, which is git-ignored).

**Power box:** `docs/power-box.html`: what goes inside the box (Box X5, 148 × 96 × 52 mm) and what
stays outside, with every wire, a top view to scale, the holes (H1–H5) and a checklist before closing the lid.

**Visual layout:** open `docs/wiring-layout.html` in a browser to see where every part goes on the
Xpander's dashboard (permanent install and capture session). The page includes a schematic
dashboard illustration; component locations are approximate.

**Wiring diagrams** (open in a browser; hover over any wire or part for a detailed explanation; each has a full pin-to-pin connection table, fuses and checks):
- `docs/capture-diagram.html`: the temporary capture rig, with a desk-test / in-the-car toggle (Phases 2, 3, 5).
- `docs/wiring-diagram.html`: the permanent install as one diagram with three stage buttons.
  Parts never move; each stage only shows or hides parts and wires:
  1. Pi + CAN reader + GPS + safe shutdown (delay relay, optocoupler)
  2. + DFRobot screen
  3. complete (SSD, hub, cameras)

  The panel on its right has a **step-by-step wiring guide and testing guide** for the selected
  stage: build order with the test to pass after each step, safety notes, and tick boxes that the
  browser remembers. Hover or tap a step to light up its wires and parts in the diagram.

## Order checklist

Mark an item as ordered by changing `[ ]` to `[x]` (edit this file on GitHub or in any editor).
Only the first group is needed now; the rest depend on the capture working.

**Now: capture session (Phases 1–3)**
- [x] ESP32 38-pin Type-C, CP2102 (ESP-WROOM-32)
- [x] SN65HVD230 CAN transceiver module (first order, delayed)
- [x] SN65HVD230**DR (VP230)** module with blue screw terminal and yellow jumper (replacement, 28 × 11 × 14 mm): the docs now use this one
- [x] OBD2 16-pin cable, **male** to bare wires: **no longer needed** (the OBD port is silent; CAN now comes from the body CAN behind the dash)
- [x] 2 × back-probe needles with leads (yellow → CANH, violet → CANL) + a ground lead for a chassis bolt
- [x] Jumper wires, female-to-female (Dupont, 20 cm)
- [x] Wago 221 lever connectors (3-way) or a small screw terminal block
- [x] USB-C **data** cable (ESP32 → Pi)
- [x] Inline blade fuse holder + 3 A blade fuses: **no longer needed** (only fused the OBD pin 16 power)
- [x] Short, thick USB-A → USB-C cable, 50 cm or less (now: power bank → Pi)
- [x] Power bank, **5 V 3 A** port (15 W or more): powers the Pi + ESP32 during the capture
- [x] microSD 16 GB+ (only if the Pi doesn't have one)
- [x] Raspberry Pi 4 Model B (already have)
- [x] HW-688 12 V → 5 V converter (already have): **no longer needed for the capture** (it ran the Pi from OBD pin 16)

**Tools**
- [x] Multimeter
- [x] Soldering iron + solder
- [x] Wire stripper
- [x] Electrical tape or heat-shrink

**Later: Stage 1 · Pi + CAN reader + GPS + safe shutdown (Phase 6)**
- [x] XY-3606T converter (9–36 V in, 5.2 V 6 A, 4 USB-A)
- [x] 2 × short, thick USB-A → USB-C cables (converter → Pi, converter → screen)
- [ ] USB voltage tester (`USB voltage current tester`, about ₱100): converter output check ([check 11](#permanent-install-checks-stage-1-later))
- [x] 2 × add-a-fuse (match the fuse type in the fuse box): one always-on slot, one ACC slot
- [x] Fuses for them: **5 A** (always-on, slot #5) and **2 A or 3 A** (ACC, slot #2), plus a **7.5 A** for #5's lower position
- [x] Delay-off relay, DC 6–30 V, with mode P-4 (relay, not MOSFET; Type-C or Micro USB both fine)
- [x] 4-channel PC817 optocoupler isolation board (3.6–30 V)
- [x] 18 AWG wire, red + black, a few metres
- [x] Ring terminal + crimp tool (chassis ground)
- [x] Box X5 (148 × 96 × 52 mm, ABS) for the power box ([power-box.html](docs/power-box.html))
- [ ] 1 × Wago 221-415 (**5-way**): joins the four grounds in the power box into one wire to the bolt
- [ ] Rubber grommet kit (`rubber grommet kit`): one in every hole of the power box
- [ ] Pi case with fan, or heatsink
- [ ] High-endurance microSD (optional)
- [x] BN-880 GPS module
- [x] JST 1.25 mm 6-pin to Dupont cable
- [ ] Small plastic box (ABS/PETG, not PLA) + 3M VHB tape
- [ ] 2 × 4.7 kΩ resistors (¼ W), **only if** the compass [pull-up check](#stage-1-gps-bn-880) reads 0 V on SDA / SCL. Cheap: fine to order a small pack anyway
- [x] DHT11 temperature + humidity module, 3-pin with pull-up (already have) ([DHT11](#stage-1-cabin-temperature--humidity-dht11))
- [ ] 2 × non-cutting T-taps (Posi-Tap style) for the body CAN pair, or solder + heat-shrink. **Not** scotch-locks ([CAN tap](#permanent-can-tap-stage-1))

**Later: Stage 2 · screen**
- [ ] DFRobot 8.8″ screen

**Much later: Stage 3 · dashcam**
- [ ] SSD + USB 3 enclosure (or a USB SSD)
- [ ] 3 × H.264 USB cameras (front, rear, cabin with infrared)
- [ ] Powered USB hub
- [ ] Active USB extension, about 5 m (rear camera)

## Parts

| # | Part | Link | Approx. | Notes |
|---|---|---|---|---|
| 1 | **ESP32 38-pin Type-C, CP2102** (ESP-WROOM-32) | [Shopee](https://shopee.ph/product/580325202/14223060123) | ₱250–400 | Built-in antenna (no "U" module). Pins pre-soldered. Has the CAN controller built in. |
| 2 | **SN65HVD230DR (VP230) CAN module**, blue board with screw terminal | — | ₱80–150 | 3.3 V transceiver. Pins **3.3V, GND, RX, TX** pre-soldered; **CANH / CANL in a screw terminal**; **120 Ω terminator ("121") always connected, and the yellow jumper shorts CANH to CANL**: jumper off, remove the resistor. Only **one GND pin**. Not the 5 V MCP2551. |
| 3 | **Back-probe needles** with leads (2) + a ground lead | — | — | Slide in beside the yellow and violet wires at the back of the connector, nothing cut. Ground lead (ring terminal or clip) for a chassis bolt. |
| 4 | Jumper wires, female-to-female (Dupont, 20 cm) | — | ₱50–100 | ESP32 ↔ module (3 wires) + chassis ground → a second ESP32 GND pin (1, via a Wago) |
| 5 | Wago 221 lever connectors (3-way) or a small screw terminal block | — | ₱100–200 | Joins the probe / ground leads to jumper wires, holds up in a car |
| 6 | USB-C data cable | — | ₱50–100 | ESP32 ↔ Pi (must carry data, not charge-only) |
| 7 | **Power bank**, 5 V 3 A port (15 W or more) | — | — | Runs the Pi (and the ESP32 through it) during the capture. Nothing from the car. |
| 8 | **Short, thick USB-A to USB-C cable** (≤ 50 cm) | — | ₱80–150 | Power bank → Pi 4B. Thin/long cables drop voltage. |
| 9 | microSD card 16 GB+ | — | ₱250–400 | Only if the Pi doesn't already have one |

Already have: **Raspberry Pi 4 Model B**. Bought for the old OBD plan and **no longer needed**: the
OBD2 male cable, the inline fuse holder + 3 A fuses, and the HW-688 12 V → 5 V converter (they took
power from OBD pin 16).

### Tools

| Tool | Why |
|---|---|
| **Multimeter** (DC volts, Ω, beep) | Confirm the yellow / violet wires and the ground bolt before connecting ([checks 3–7](#checks-in-the-car-body-can)) |
| **Electrical tape** or heat-shrink | Insulate the needles while in place; the permanent splices |
| **Wire stripper** | The leads and, later, the permanent CAN splice |
| **Soldering iron + solder** | The short TX → 3.3V wire on the back of the module; optionally the permanent CAN splice |

### Software (free)
- **Arduino IDE 2** with the **esp32 by Espressif** boards package (to flash the ESP32 once, from a PC)
- **CP2102 USB driver** on Windows only ([Silicon Labs](https://www.silabs.com/developer-tools/usb-to-uart-bridge-vcp-drivers)); the Pi needs none
- **Raspberry Pi OS Lite (64-bit)** via Raspberry Pi Imager
- **Termux** (or JuiceSSH) on the phone, to control the Pi
- This repo: `firmware/can_sniffer` (ESP32), `pi/capture.py`, `pi/analyze.py`

### Don't buy
ELM327 / "OBD2 Bluetooth scanner" (can't do raw CAN listening), TJA1050 or MCP2515 boards
(5 V parts, not needed with an ESP32), ESP32-CAM, ESP8266, ESP32-S2 (no Bluetooth).

---

## Wiring

### Body CAN wires (behind the dash)

The body CAN pair runs behind the dash at the **instrument cluster / infotainment wiring**.
**500 kbps**, about **1,900 frames/s** from about **65 IDs**. **Verify with the multimeter** before
connecting ([checks 3–7](#checks-in-the-car-body-can)).

| Wire | Signal | Ignition ON (to chassis) | Connect to |
|---|---|---|---|
| **Yellow** | **CAN-H** | about **2.78 V** (2.7–2.8 V) | Module screw terminal **CANH** |
| **Violet** | **CAN-L** | about **2.21 V** (2.2–2.3 V) | Module screw terminal **CANL** |
| Chassis bolt | Ground | — | **ESP32 GND**, a *second* GND pin (Wago → female jumper) |

Ignition OFF, yellow ↔ violet reads about **60 Ω** (50–70 Ω is fine): the car's two terminators.

- **Capture:** back-probe needles slid in beside the two wires at the back of the connector
  (nothing cut), leads to the module's screws. Pi and ESP32 on the power bank.
- **Permanent install:** T-taps or soldered splices instead: [Permanent CAN tap](#permanent-can-tap-stage-1).
- Drawings: [capture diagram, "In the car: body CAN"](docs/capture-diagram.html#s2), [ESP32 photo page, body CAN](docs/esp32-can-wiring.html#body).

### ESP32 ↔ SN65HVD230

The module is the blue **SN65HVD230DR (VP230)** board: four pins on one end (**3.3V, GND, RX, TX**),
a blue **screw terminal** (CANH, CANL) on the other, and a **yellow jumper** in between.

```
SN65HVD230 module                ESP32 38-pin
┌──────────────┐                 ┌──────────────────┐
│ 3.3V ●───────┼─────────────────┼─● 3V3            │
│ GND  ●───────┼─────────────────┼─● GND  (pin A)   │   ← module ground
│ RX   ●───────┼─────────────────┼─● G4             │
│ TX   ●──┐    │                 │                  │
│         └─ short wire on the back to 3.3V         │
│ CANH [screw]─┼── yellow (CAN-H)│                  │
│ CANL [screw]─┼── violet (CAN-L)│                  │
└──────────────┘                 │                  │
              chassis bolt ──────┼─● GND  (pin B)   │   ← car ground
                                 └──────────────────┘
yellow jumper: OFF
```

| Module pin | Goes to |
|---|---|
| **3.3V** | ESP32 **3V3** |
| **GND** (its only GND pin) | ESP32 **GND** (any GND pin) |
| **RX** | ESP32 **G4** |
| **TX** | the module's own **3.3V** pin (short wire on the back), not to the ESP32 |
| **CANH** / **CANL** (screw terminal) | **yellow** wire / **violet** wire |
| — | **chassis bolt** → a **second** ESP32 GND pin (the module has no GND on the CAN side) |

**Why the chassis ground goes to the ESP32:** the module's single GND pin is taken by the ESP32
ground jumper. Every GND pin on the ESP32 is joined inside the board, so the chassis ground reaches
the module's ground through the ESP32: the module, the ESP32 and the car share one 0 V, which the
transceiver needs to read CAN-H and CAN-L. (On the power bank the rig has no other connection to the
car.) The 38-pin board has several GND pins (usually one on the left side between G12 and
G13, and two on the right side); use any free one.

**Why TX goes to 3.3V (hardware listen-only):** TX is the transceiver's transmit input (called
CTX on other modules). A high TX means "stay recessive", so the transceiver can never put
anything on the car's bus. The ESP32 only listens, so it doesn't need TX. Don't use GPIO 5 for
it: GPIO 5 is a boot strapping pin that outputs a signal while the ESP32 starts, before the
firmware runs. The firmware gives the CAN driver GPIO 21 as a dummy TX pin; **leave GPIO 21
unconnected**.

**How:** 3.3V and TX aren't next to each other, so solder a short insulated wire on the **back**
of the board between those two pins. Check with the multimeter: 3.3V to TX should beep.

**Check the labels first** ([check 1](#checks-at-home-nothing-powered)): the **TX** pin must beep
to the chip's **leg 1** (the corner with the dot) and **RX** to **leg 4** (same side, other end).
If a board's labels were ever swapped, tying the wrong pin to 3.3V would leave the transmit input
floating, so this one-minute check matters.

The ESP32 is powered by USB from the Pi. Nothing on the CAN side takes power from the car.

### Permanent CAN tap (Stage 1)

For the permanent install the module stays on the same **yellow (CAN-H) / violet (CAN-L)** pair, but
the needles are replaced by a proper tap:

- **Non-cutting T-taps** (Posi-Tap style: they pierce between the strands without cutting them), or
  a **soldered splice**: strip a short window in the car's wire, wrap and solder the branch wire,
  then **heat-shrink** (or tape well).
- **Never scotch-locks** or other insulation-displacement taps: they cut strands and loosen with
  vibration, which on a CAN wire means bus errors and warning lights.
- **Short, twisted branch:** under **30 cm** from the tap to the module's CANH / CANL screws, the two
  wires twisted together (like the car's own pair). Yellow → **CANH**, violet → **CANL**.
- **Module as for the capture:** yellow jumper **off**, **"121" removed**
  ([Termination](#termination-the-120-ω-jumper)), **TX tied to 3.3V** (listen-only).
- **Ground:** a free ESP32 GND pin to chassis ground, as in the capture.
- **Power:** unchanged, from the fuse box with the delay relay: [Permanent install power](#permanent-install-power-later).
  The ESP32 runs from the Pi's USB, so it switches off with the Pi.
- Before tapping: confirm the pair with [checks 4–6](#checks-in-the-car-body-can), and keep clear of
  anything yellow that belongs to the airbags (yellow connectors / conduit).

### Power for the Pi

**Capture: power bank, nothing from the car.** Run the Pi from a charged power bank with a
**5 V 3 A** port (15 W or more) and a short, thick USB-A → USB-C cable. The ESP32 gets its power
over USB from the Pi. The only connections to the car are the two CAN needles and the chassis ground.

- **Once the Pi is running:** `vcgencmd get_throttled` should print `throttled=0x0`. Anything else
  means the bank or the cable sags: use a shorter, thicker cable or a stronger bank.
- **Always `sudo poweroff`** and wait for the Pi's green light to stop before unplugging, or the
  SD card can be corrupted.
- Nothing is wired to the car's 12 V, so the rig can't drain the car battery.
- Diagram: [capture diagram, "In the car: body CAN"](docs/capture-diagram.html#s2).

**Permanent install:** 12 V from the fuse box through the delay relay and the XY-3606T converter:
[Permanent install power](#permanent-install-power-later).

### Termination (the 120 Ω jumper)

The module has a **120 Ω resistor** (marked **"121"**, the resistor code for 12 × 10¹ = 120 Ω,
next to the "120R" print, right-hand side) between CANH and CANL.

**Measured on this board (VP230 with screw terminal):** the resistor is **always connected**, and the
yellow jumper **shorts CANH straight to CANL**:

| Jumper | CANH ↔ CANL | Meaning |
|---|---|---|
| on | **0.8 Ω** (same as the meter's own leads, 0.6) | A dead short across the bus: it would stop the car's CAN bus. **Never fit it.** |
| off | **120 Ω** | The terminator is still there |
| off, "121" removed | **OL** ✅ | What the car needs |

So on this board: **jumper off, and remove the "121" resistor.** (The **"103"** on the left is a
10 kΩ that sets the chip's speed mode; leave it.)

**Why CAN needs termination**
- The car's CAN bus is a twisted pair (CAN-H and CAN-L) running through the car, with every module
  (engine, ETACS, meter cluster, airbags…) tapped onto it.
- Signals bounce back when they hit a wire end, like an echo, and the echoes corrupt the next bits.
- So the bus has a **120 Ω resistor at each of its two ends** to soak the signal up. That's
  termination. The car already has both, usually inside two of its modules; together they measure
  **60 Ω** (two 120 Ω in parallel).

**What the jumper does here**
- The resistor is there for bench setups with just two devices, where the module is one of the
  bus's ends.
- Left in, it becomes a **third** terminator on the car's bus, which drops to about **40 Ω**. The
  signal gets a little weaker and every module in the car works slightly harder.

**Take it off before the module goes near the car** (capture and permanent install)
- 40 Ω is below the load CAN transceivers are designed to drive. A short listen-only capture often
  copes, but it can cause communication errors, which may show up as warning lights or stored fault
  codes. Since protecting the car comes first, the resistor comes off in Phase 2.
- The ESP32 never needs it: it only listens, and the car's two terminators are all the bus needs.

**Checking it**
- **Before:** jumper off, nothing connected, multimeter on 200Ω, CANH screw to CANL screw: about
  **120 Ω**.
- **Remove the "121" resistor** with the soldering iron: a blob of fresh solder across both ends
  heats them together, then slide it off with tweezers (or heat one end, lift it, then the other).
  Don't touch the chip's legs or the "103"; if a pad lifts, that's fine, nothing else uses it.
- **After:** the same measurement reads **OL** (or tens of kΩ through the chip). ✅
- **Check the car** (ignition **off**, nothing connected to the module): measure **yellow to violet**
  through the needles. About **60 Ω** (50–70 fine) confirms the car's own two terminators
  ([check 6](#checks-in-the-car-body-can)).

(On CANable boards the **120R** jumper really is a switch for the terminator: there you just pull it.)

### Permanent install power (later)

**Where the 12 V comes from depends on the setup:**

| Setup | 12 V from | Why |
|---|---|---|
| **Capture session** (Phase 3, temporary) | **Nothing from the car**: a power bank | No wiring to the car's 12 V, so nothing can drain the battery. |
| **Permanent install** (Phase 6) | **Fuse box**, via two **add-a-fuses**: an **always-on** slot (5 A, the power) and an **ACC** slot (2 A, the key-on signal) | The power goes through the **delay relay**, so everything comes on with the key and goes off 90 s after it, once the Pi has shut down. |

The CAN wires ([Permanent CAN tap](#permanent-can-tap-stage-1)) carry data only, never power. The
ESP32 is powered over its USB cable from the Pi, so it switches off with the ignition too.

**12 V: add-a-fuse in the fuse box**
- An add-a-fuse plugs into an existing fuse slot. It holds **the car's original fuse** (that circuit
  keeps working) **plus a new fuse** for your device, and has a wire lead that becomes your 12 V.
  No cutting or splicing; fully removable.
- **Choose the slot** from the fuse box diagram (on the lid or in the owner's manual): an accessory
  circuit such as the **12 V socket / cigarette lighter** or **radio ACC**.
- **Confirm it** with the multimeter (DC 20 V, black probe on ground): ignition **OFF → 0 V**,
  ignition **ON/ACC → about 12 V**. Step by step: [Multimeter guide](#multimeter-guide) checks 8–9.
- **The second slot is always-on**, such as the **dome light** or **hazard** fuse: about 12 V with the
  ignition both off and on. This one carries the real power (5 A fuse); the ACC one only the signal (2 A fuse).
- **Orientation:** the add-a-fuse must take its power from the slot's live side. Easiest test after
  fitting it: pull the car's original (lower) fuse; the lead must still read 12 V
  ([check 9](#permanent-install-checks-stage-1-later)).

#### Your fuse box (2025 Xpander, interior, driver side)

Slot numbers are printed on the inside of the lid (part `4L45W LID, FUSE (LHD)`); the ratings on the
lid match the fuses in the box slot for slot. Rows as seen when facing the box:

| Row (from top) | Slots, left to right |
|---|---|
| Top (right part) | #1 7.5 A · **#2 15 A accessory socket** · #3 10 A engine |
| 2nd | #4 7.5 A engine · **#5 USB 7.5 A (empty)** · #6 15 A · #7 7.5 A · #8 7.5 A · #9 7.5 A engine |
| 3rd | #10 7.5 A · #11 10 A fog · #12 15 A door locks · **#13 15 A room lamp** · #14 15 A · #15 7.5 A meter |
| 4th | #16 7.5 A · #17 10 A A/C · #18 10 A · #19 7.5 A · #20 25 A wiper · #21 7.5 A |

**Chosen slots** (measured 2026-12-28 with [check 8](#permanent-install-checks-stage-1-later)):

| Use | Slot | Our fuse (upper position) | Lower position | Measured |
|---|---|---|---|---|
| **Always-on** (the power) | **#5** USB, empty from the factory | **5 A** | **7.5 A** (the slot's rating) | **12.4 V with the car off** |
| **ACC** (the key-on signal) | **#2** accessory socket | **2 A**, or **3 A** (the fuse set has no 2 A; still safe for this wire) | the car's **15 A** | 0 V key off, ~12 V key on |

**Why #5 is always-on:** it's labelled USB, but the car's USB ports work without it, so it's a spare
always-on circuit. **#13 (room lamp) is no longer used.** The add-a-fuse in #5 only passes power
with a fuse in its **lower** position, and it can't be turned around (something blocks it), so a
**7.5 A** sits there: no more than the slot's own rating.

**Leave alone:** engine #3, #4, #9 · meter #15 · door locks #12 · #6, #10, #16, #18 (most likely
ignition feeds for the car's computers) · the big green 30 A fuses · the **yellow holder** · the
relays · the **large bolt at the bottom** of the box (likely the main +12 V feed: never use it as
ground, never touch it with a tool or probe).

**Fuse type:** mini family, 11 mm wide. Pull the 15 A from #2 and measure its height with the
blades: about **16 mm** = mini, about **9 mm** = low-profile mini. Use the **"Mini"** add-a-fuse
either way (low-profile add-a-fuses are often loose); it must push in **fully and feel snug**.
Your fuse set (sold as "micro", 11 × 8.8 mm) is actually low-profile mini: it fits the Mini
add-a-fuse's two positions. Don't buy "Micro" (Micro2, 9 mm) or "Standard" add-a-fuses.

#### Fitting the add-a-fuses

```
        ┌──────────────┐
        │  [ our fuse ]│  ← upper position: OUR fuse → feeds the wire lead
        │  [ car fuse ]│  ← lower position: the car's 15 A in #2, a 7.5 A in #5
        └──┬────────┬──┘
           ║        ║      ← two blades: plug into the slot like a normal fuse
                    └─────── wire lead → our 12 V wire
```

1. **Key out.** Pull the slot's fuse with the fuse puller (usually clipped in the box or lid).
2. **Slot #2:** the car's **15 A** into the add-a-fuse's **lower** position. **Slot #5:** a **7.5 A**
   into the lower position. Upper positions stay empty for now: our fuses go in last.
3. Push the add-a-fuse **fully** into the slot, lead pointing out where the lid won't pinch it.
4. **Orientation ([check 9](#permanent-install-checks-stage-1-later)):** with our fuse in
   temporarily and the lead's end insulated:
   - #5 (always-on): lead ~12 V with the key off **and** on. (It only works with the 7.5 A in the
     lower position; that's expected here, as it can't be turned around.)
   - #2 (ACC): key on → lead ~12 V, key off → 0 V. Pull the car's 15 A out of the add-a-fuse: lead
     **still ~12 V** with the key on. 0 V → turn the add-a-fuse around. Put the 15 A back.
   Take our fuses out again.
5. **Join each lead to its wire** with a butt connector, then a firm **tug test**. The add-a-fuse's
   blue butt connector is for 16–14 AWG: fold the stripped 18 AWG end double before crimping, or
   use a red (22–18 AWG) butt connector, or solder + heat-shrink.
6. **Route** both wires under the dash to the glovebox, zip-tied along existing harnesses, away from
   the pedals, the steering column and the airbag wiring (**yellow connectors / conduit**; the thin yellow CAN-H wire is the only yellow you touch).
7. **Split with Wago 3-way connectors:**
   ```
   #5 (5 A) ─ lead ═ 18 AWG red ─── Wago ─┬─> relay DC 6–30 V (+)
                                          └─> relay COM
   #2 (2–3 A) ─ lead ═ red ──────── Wago ─┬─> relay Trigger (+)
                                          └─> opto IN4
   ```
   At screw terminals: strip ~7 mm, twist or crimp a ferrule, tighten, tug test.
8. **Fuses in last:** everything connected and insulated → our **5 A** into #5's upper position,
   our **2 A / 3 A** into #2's. The add-a-fuse may make the inner lid sit proud: route the leads out
   through an existing gap, don't force the lid onto them.

**Ground: a chassis bolt near the converter**

The whole metal body is connected to the battery's negative terminal, so any solid bare-metal bolt
on the body or the metal dash frame works as ground. Best options, in order:
1. **A factory ground point:** a bolt that already has **black wires with ring terminals** under it.
2. **A bolt on the metal dash cross-beam** behind the dashboard, often reachable from behind the
   **glovebox**, right where the converter goes.
3. **A bolt into bare body metal** near the kick panel.

Avoid:
- **anything near the airbags** (yellow connectors or wiring, the steering column, the passenger
  airbag area)
- **plastic brackets or painted surfaces** (scrape a small bare patch under the terminal if needed)
- **seat-belt or seat mounting bolts**

**How:** crimp a **ring terminal** on the black wire, slide it under the bolt, tighten firmly, and
run the other end to the converter's **IN−**.

**Check** (multimeter on DC 20 V): red probe on each add-a-fuse output, black probe on the ground bolt.
ACC: ignition **ON → 12–14 V** ✅, **OFF → 0 V** ✅. Always-on: **12–14 V** both ways ✅.
Then the relay, converter, optocoupler and compass checks: [checks 10–13](#permanent-install-checks-stage-1-later).

**Wire:** **18 AWG** (about 0.75–1 mm²) for both the 12 V and the ground. The Pi plus the screen
draw only about **2 A at 12 V**. Keep the ground wire short.

```
Fuse box (always-on slot) ─ add-a-fuse 5 A ─> delay relay COM ── NO ─> converter IN+
Fuse box (ACC slot) ─ add-a-fuse 2 A ─> relay trigger + optocoupler ─> Pi (shutdown signal)
Chassis bolt (near glovebox) ─ ring terminal ─ ground ─> converter IN−, relay, optocoupler
converter OUT ──> 5 V USB-C → Pi   and   5 V USB-C → screen
```

**Converter:** **XY-3606T** (9–36 V in, 5.2 V / 6 A out, 4 USB-A ports, aluminium case). Use short,
thick USB-A to USB-C cables (3 A / 20 AWG), one to the Pi and one to the screen. Check with
`vcgencmd get_throttled` (`0x0` = power is fine).

**Safe shutdown:** the converter has none (buck converters never do), so the **delay relay and
optocoupler are part of the install from the start**. The SD card also runs **read-only** (overlay
file system in `raspi-config`) as a second safety net in case power is ever cut unexpectedly.

#### Delayed shutdown (delay relay + optocoupler)

Power stays on about 90 s after the key is off, so the Pi always shuts down cleanly.

| Part | Search on Shopee | Notes |
|---|---|---|
| Delay-off relay | `DC 6-30V delay timer relay module P-4` (blue board, 3-digit display, STOP/SET/UP/DOWN) | Mode **P-4 "signal holding"**. Separate power and trigger inputs, relay dry contacts 10 A, 20 mA standby, sleep mode. **Not** the 12 V-only P1-1~P1-3 boards. |
| Optocoupler | `4 Channel PC817 optocoupler isolation board 3.6-30V` | Tells the Pi the ignition is off. Uses 1 channel; the spare 3 can sense reverse light / headlights later. |
| 2 × add-a-fuse | `add a fuse mini blade` (match the fuse type in the box) | One on an **always-on** slot, one on an **ACC** slot. |

Wiring (as in the relay's own "sharing one power supply" diagram). Names as printed on the back of
the board (**HCW-M421**); bench test: [multimeter page, relay tab](docs/multimeter.html#relay).

| Delay relay terminal | Connects to |
|---|---|
| **6-30V** | Always-on 12 V (add-a-fuse in slot #5) |
| **GND** | Chassis ground |
| **Trigger** (3–24 V) | ACC 12 V (add-a-fuse in slot #2) |
| **GND_T** | Chassis ground |
| **Com** | Always-on 12 V (same feed) |
| **NO** | XY-3606T VIN+ |
| NC | Not used |

```
Slot #5 (always-on) ─ add-a-fuse ─┬─> relay DC+ 
                                   └─> relay COM ── relay NO ──> XY-3606T VIN+
Slot #2 (ACC) ─ add-a-fuse ───────┬─> relay trigger (+)
                                   └─> optocoupler IN4 ──> V4 ──> Pi pin 5 (GPIO3), G ──> pin 9
Chassis ground ──> relay GND, GND_T, optocoupler G, XY-3606T VIN−
```

- **Ignition on:** relay closes, everything powers up.
- **Ignition off:** the optocoupler tells the Pi, the Pi shuts down cleanly (and, with the
  dashcam, closes the current clip first); 90 s later the relay cuts the power.
- **Settings:** mode **P-4**, **OP = 090.** (the dot after the last digit means seconds: 90 s; `0.9.0.` would be
  90 minutes), sleep mode on. Ignore its USB port: this board doesn't start from it. Set it up with 12 V on
  6-30V/GND ([relay tab](docs/multimeter.html#relay)).
- **Optocoupler output:** OUT1 → Pi **pin 5** (GPIO3), output GND → Pi **pin 9**. The output side's
  **VCC is not connected**: OUT1 is a transistor that can only connect pin 5 to ground, and the
  Pi's own built-in 1.8 kΩ pull-up on GPIO3 supplies the HIGH. No wire from this board carries any
  voltage to the Pi.
  - **Key on** → LED lit → OUT1 pulls pin 5 **LOW**. **Key off** → pin 5 goes **HIGH**.
  - ⚠️ **HY-M154 boards: bridge the output resistor.** Each of its 4 channels has a **3 kΩ (302) resistor
    in series with its output** (Vx). Against GPIO3's strong 1.8 kΩ pull-up, pin 5 then only falls to
    ≈ 2.1 V and the Pi still reads `hi`. Fix: solder a wire strand (or blob) across that channel's output
    302, leaving the resistor in place (channel 4 = the one just below the top-left terminal). Check: V4 ↔
    far end of the resistor beeps, V4 ↔ G doesn't; car ON → `pinctrl get 3` = `lo`. Our build uses
    **channel 4** (ACC → IN4, V4 → pin 5, G → pin 9). Tested 2026-12-28: `lo`/`hi`, clean shutdown and
    wake all work. Wiring photos: [docs/opto-pi-wiring.html](docs/opto-pi-wiring.html).
  - **Shutdown:** a small script shuts the Pi down once pin 5 has stayed HIGH for **10 s**. Not the
    instant `gpio-shutdown` overlay: on many cars ACC drops for a moment while the engine cranks.
    That script is [`pi/acc_shutdown.py`](pi/acc_shutdown.py). It only arms after it has seen the key **on**
    once since boot, so a Pi on the desk (pin 5 HIGH with nothing connected) never shuts itself down.
    **Check the signal first:** `pinctrl get 3` shows `| lo` with the key on and `| hi` with it off.
    **Install once:**
    ```
    sudo cp ~/xpander-can-capture/pi/acc-shutdown.service /etc/systemd/system/
    sudo systemctl enable --now acc-shutdown
    journalctl -u acc-shutdown -f     # watch it: "key on" / "key off" / "shutting down"
    ```
    **Test:** key off. About 10 s later the Pi shuts down (SSH drops, green LED stops), well before the
    relay's 90 s cut. Stop `capture.py` (Logs tab → Stop recording) before you switch the key off, so the
    log is closed properly.
  - **Wake:** a halted Pi 4 wakes when GPIO3 is pulled LOW, so turning the key back on during the
    90 s countdown starts it again. That's why the signal is LOW for "key on".
  - **Input side:** terminal names differ between boards. *IN1 + G*: ACC → IN1, chassis → G.
    *VCC + GND + IN1*: ACC → VCC, IN1 → chassis ground. Either way channel 1's LED lights with the key on.
  - **Isolation check before it touches the Pi:** [check 12](#permanent-install-checks-stage-1-later).
  - Don't enable "I2C" in `raspi-config`: that's bus 1, which uses pin 5. The compass uses bus 6.
- **Standby drain:** about 20 mA (≈0.5 Ah/day): fine for normal use; matters only if the car sits
  for more than ~2 weeks.
- Mount the relay with a little airflow (its onboard 5 V regulator gets warm).


---

## Multimeter guide

### The basics

**Interactive guide for your ANENG SZ304:** [`docs/multimeter.html`](docs/multimeter.html) shows the dial
setting, sockets and expected reading for every check below, plus a step-by-step test of the HW-688 at home
with a 12 V wall adapter (only needed for the old OBD power plan).

**Probes:** **black** → the socket marked **COM**; **red** → the socket marked **VΩHz** (on other meters
VΩmA or V/Ω). On the SZ304 the dial positions are **20V** (press **SEL** until the display says **DC**),
**200Ω**, and the orange **▶| )))** beep position (press **SEL** until **)))** shows). Don't use **12V BAT**
for 12 V checks: it's a battery tester that loads the circuit.
**Never use the 10A socket** for any of these checks.

**The three dial settings:**

| Setting | Symbol on the dial | Used for |
|---|---|---|
| **Continuity (beep)** | sound-wave symbol ))) , often sharing a spot with the diode symbol ▶\| | "Are these two points connected?" It beeps if they are. |
| **Resistance** | **Ω** (choose **200** or **2k** if the meter has ranges) | Checking the module's 120 Ω jumper and the car's CAN termination |
| **DC voltage** | **V⎓** or **DCV** (V with a straight line, **not** V~). Choose **20** if it has ranges. | Measuring the car's 12 V and the converter's 5 V |

**Quick test of the meter:** set it to beep and touch the probe tips together. It should beep.
With the tips apart (or two points that aren't connected) it's silent and shows **OL** ("open"; it can
look like **0L** or **.0L**).

**Two rules:**
- **Beep and Ω modes only on things with no power** (on the car: ignition off).
- **Don't let a probe tip touch two pins at once.**

### Checks at home (nothing powered)

**1. Module labels and the TX wire**, on **beep**:
- Before soldering: touch the module's **TX** pin and the chip's **leg 1** (the corner with the
  dot). ✅ **Beeps.** Then **RX** pin and chip **leg 4** (same row, other end). ✅ **Beeps.**
  If they don't, stop and send me a photo of the board.
- After soldering the TX → 3.3V wire: touch the module's **3.3V** pin and **TX** pin. ✅ **Beeps.**

**2. The 120 Ω terminator**, on **Ω** ([Termination](#termination-the-120-ω-jumper)):
- Jumper **off**. Touch the two screw terminals (**CANH** and **CANL**): about **120 Ω** before.
- Remove the **"121"** resistor, then measure again. ✅ **OL** (or tens of kΩ). That's the state it
  must be in before it goes near the car. Never fit the jumper: it shorts CANH to CANL.

### Checks in the car (body CAN)

The needles sit in the **yellow** (CAN-H) and **violet** (CAN-L) wires behind the dash; put the
meter's probes on the needles. Black probe on the **chassis bolt** you'll use for the ground.

**3. Good ground**, on **DC voltage (20 V)**, ignition **ON**:
- Black probe on the **chassis bolt**, red probe on the centre contact of the **12 V socket**.
- ✅ About **12 V** → the bolt is a good ground.
- A **minus sign** just means the probes are the wrong way round. ❌ **0 V** or jumping: try
  another bolt or scrape a bare patch.

**4. CAN-H (yellow)**, on **DC voltage (20 V)**, ignition **ON**:
- Black probe on the chassis bolt, red probe on the **yellow** needle.
- ✅ About **2.7–2.8 V** (measured 2.78 V).

**5. CAN-L (violet)**, on **DC voltage (20 V)**, ignition **ON**:
- Black probe on the chassis bolt, red probe on the **violet** needle.
- ✅ About **2.2–2.3 V** (measured 2.21 V).
- ❌ Anything near 12 V or 0 V: wrong wire, stop.

**6. The car's CAN termination**, on **Ω**, ignition **OFF** (wait a minute), module **not** connected:
- Probes on the **yellow** and **violet** needles.
- ✅ About **60 Ω** (50–70 is fine): the car's two 120 Ω terminators.
- If the reading jumps around, the bus is still awake: wait a few minutes and measure again.

**7. Needles reach the module**, on **DC voltage (20 V)**, ignition **ON**, everything connected:
- Black probe on the chassis bolt, red probe on the module's **CANH** screw, then its **CANL** screw.
- ✅ Same as checks 4 and 5 (about 2.7–2.8 V and 2.2–2.3 V). ❌ 0 V: that needle isn't in contact.

### Permanent install checks (Stage 1, later)

Same meter and same two rules. Do these in order while building the permanent install; each one
must pass before the next part gets connected.

**8. Find the two fuse slots** (in your box: #5 always-on, #2 ACC: [fuse map](#your-fuse-box-2025-xpander-interior-driver-side)), on **DC voltage (20 V)**:
- **Black probe** on bare metal (the ground bolt you'll use), **red probe** on the two tiny metal
  test points on top of a fuse (each blade fuse has them, one per side).
- **ACC slot** (e.g. 12 V socket, radio): ✅ **0 V** with the key **off**, **about 12 V** with the key
  **on**.
- **Always-on slot** (e.g. dome light, hazard): ✅ **about 12 V** with the key off **and** on.
- Skip anything labelled airbag / SRS, ABS, engine / ECU.

**9. Add-a-fuse the right way round** (each one, after fitting it), on **DC voltage (20 V)**:
- Red probe on the add-a-fuse's **wire lead**, black on ground. ✅ About **12 V** (ACC: key on).
- Now **pull out the car's original fuse** (the lower one) and measure again.
  ✅ **Still about 12 V** → correct way round.
  ❌ **0 V** → it's reversed: turn the add-a-fuse around in the slot and repeat.
- Put the original fuse back.

**10. Relay output**, on **DC voltage (20 V)**, converter **not** connected yet:
- Red probe on the relay's **NO** screw, black on ground.
- ✅ Key **on**: about **12 V**. Key **off**: still about **12 V** for about **90 s** (the display
  counts down), then **0 V**.

**11. Converter output**, on **DC voltage (20 V)**, Pi and screen **not** connected yet:
- Easiest and safest: a cheap **USB voltage tester** (`USB voltage current tester`, about ₱100)
  plugged into each port you'll use.
- With the multimeter instead: probes on the two **outer** contacts inside one USB-A port (the
  +5 V and GND contacts). A minus sign just means the probes are swapped. Take care the probe
  tips don't touch the middle contacts or each other.
- ✅ **5.1–5.3 V** (it's set to 5.2 V). ❌ Over **5.35 V** or under **4.9 V**: don't connect the Pi.

**12. Optocoupler board, before it touches the Pi**:
- **a. Isolation**, on **beep**, nothing connected to the board: one probe on the **input-side
  ground** (G / GND by the IN terminals), the other on the **output-side GND**.
  ✅ **No beep.** ❌ Beeps: the two sides are linked (a jumper or the wrong board); don't use it.
- **b. Switching**, on **beep**: input side wired to ACC and ground, **output side still not
  connected to anything**. Probes on **OUT1** and the **output-side GND** (if it doesn't beep with
  the key on, swap the probes once).
  ✅ Key **on**: channel 1's LED lights and it **beeps**. Key **off**: LED off, **silent**.
  (The beep mode is fine here: the output side has no power, the car side is separate.)
- **c. After wiring OUT1 → pin 5 and GND → pin 9**, Pi on, on **DC voltage (20 V)**, black probe on
  pin 9, red probe on pin 5. ✅ Key **on**: below **0.4 V**. Key **off**: about **3.3 V**.
  ❌ Anything above **3.4 V**: disconnect immediately.

**13. Compass pull-ups**, on **DC voltage (20 V)**:
- GPS wired to pins 1, 6, 8, 10 only; **SDA and SCL not yet on the Pi**, their ends apart. Pi on.
- Black probe on pin 6 (GND), red probe on the BN-880's **SDA** wire, then on its **SCL** wire.
- ✅ About **3.3 V** on both → it has its own pull-ups. Connect SDA → pin 15, SCL → pin 16.
- About **0 V** → Pi off, add a **4.7 kΩ** resistor from SDA to pin 1 and one from SCL to pin 1,
  then connect SDA → pin 15, SCL → pin 16.
- Then on the Pi: `i2cdetect -y 6` shows **0d** or **1e** → the compass answers.

**14. DHT11 supply** ([DHT11](#stage-1-cabin-temperature--humidity-dht11)), on **DC voltage (20 V)**:
- DHT11 wired VCC → pin 17, DATA → pin 7, GND → pin 14. Pi on.
- Black probe on pin 14 (GND), red probe on the DHT11's **VCC**: ✅ about **3.3 V**, red LED lit.
- Red probe on **DATA**: ✅ about **3.3 V** at rest (its pull-up). ❌ About **5 V** on either: VCC is
  on a 5 V pin; Pi off and move it to pin 17.
- Then on the Pi: `cat /sys/bus/iio/devices/iio:device0/in_temp_input` gives a value like `29000`.

---

## Setup (at home, before going to the car)

### 1. Flash the ESP32 (once, from the PC)
1. Install **Arduino IDE 2**. In *File → Preferences → Additional boards manager URLs* add
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`, then install
   **esp32 by Espressif Systems** in *Boards Manager*.
2. Windows: install the CP2102 driver if the board doesn't show up as a COM port.
3. Open `firmware/can_sniffer/can_sniffer.ino`. Board: **ESP32 Dev Module**. Port: the ESP32's COM port.
4. Click **Upload**. (If it says "Connecting…" for long, hold the **BOOT** button until it starts.)
5. Open *Serial Monitor* at **921600** baud: you should see `# xpander-can-capture fw=1 ready`
   and a `# stats ... state=RUNNING` line every second.

### 2. Prepare the Raspberry Pi 4B
1. In **Raspberry Pi Imager**: *Raspberry Pi OS Lite (64-bit)*. In the settings (gear icon):
   set a hostname (e.g. `xpander-pi`), username/password, **enable SSH**, and enter your
   **phone hotspot's** Wi-Fi name and password.
2. Boot the Pi with the phone hotspot on. In Termux: `ssh <user>@xpander-pi.local`
   (or use the IP shown in the hotspot's connected-devices list).
3. Install: `sudo apt update && sudo apt install -y python3-serial git`
4. Copy this repo to the Pi, e.g. from Windows PowerShell:
   `scp -r D:\personal_projects\xpander-can-capture <user>@xpander-pi.local:~/`

### 3. Desk test
Plug the ESP32 into the Pi by USB, then:
```
cd ~/xpander-can-capture/pi
python3 capture.py --check
```
Expect `ESP32 on /dev/ttyUSB0` and status lines. "No CAN frames" is normal at the desk.

---

## Capture session in the car (about 30 minutes)

> **Why not the OBD port:** in the car, OBD pins 6/14 read a steady 2.5 V and `capture.py --check`
> saw 0 frames and 0 errors at 500 and 250 kbps. On Mitsubishis the OBD port is a separate
> *diagnosis-only* CAN line behind the ETACS gateway: it only answers scan-tool requests and never
> carries the body traffic. So the OBD port isn't used at all; the capture listens to the **body CAN
> pair** behind the dash instead ([Body CAN wires](#body-can-wires-behind-the-dash)).

Wiring: [capture diagram, "In the car: body CAN"](docs/capture-diagram.html#s2) and the [ESP32 photo page, body CAN](docs/esp32-can-wiring.html#body).

1. Park. All doors closed, lights off. Pi and power bank charged.
2. **Ignition OFF.** Back-probe the needles into the **yellow** (CAN-H) and **violet** (CAN-L) wires
   (nothing cut), and do [checks 3–6](#checks-in-the-car-body-can) (check 6 now, checks 3–5 with
   the ignition ON, then off again).
3. **Ignition OFF.** Yellow needle → module **CANH** screw, violet needle → **CANL** screw, chassis
   bolt → a second **ESP32 GND** pin. ESP32 → Pi by USB, Pi → **power bank**. Nothing is powered
   from the car. Route everything away from the pedals.
4. **Ignition ON (engine off).** [Check 7](#checks-in-the-car-body-can). Wait about a minute for the
   Pi to boot and join the hotspot.
5. On the phone (Termux, over SSH):
   ```
   cd ~/xpander-can-capture/pi
   python3 capture.py --kbps 500 --check                           # about 65 IDs, ~1,900 frames/s
   python3 capture.py --kbps 500 --web --out ~/xpander-can-logs    # phone page
   ```
   If `--check` shows no frames: confirm ignition ON, checks 4–7, and the CANH/CANL wiring.
   (`python3 capture.py --scan` tries every speed, nothing saved.)
6. Open the address it prints (`http://<pi-ip>:8080`) in the phone's browser. The page has tabs:
   **Lights, Cabin, Seatbelt, Horn, AC, ASC, Wipers, Brake, Pedal, RPM, Coolant, Fuel, Speed, km/L,
   Logs, Other**.
7. It starts **not recording**: **Logs tab → Start recording**.
8. Do each action and tap its button as you do it: wait 20 s untouched (baseline), open/close
   **each door and the tailgate**, lock/unlock, headlights, high beam, left/right signals, hazards,
   and whatever else the tabs list. Each button shows a **taps / target** counter: keep going until
   it reaches the target.
9. When done: **Logs tab → Stop recording**, then **Ctrl+C** in Termux to quit. `sudo poweroff`,
   wait for the green light to stop, **ignition OFF**, then take the needles out.

**Logs:** each recording is saved as `~/xpander-can-logs/capture-<date>-<time>.log.gz`: gzip,
about 6× smaller (~40 MB per hour of driving), so long drives stay under GitHub's 100 MB file limit.
If the power is cut mid-recording, everything up to the last ~5 seconds is kept. In the **Logs
tab** you can **rename** or **delete** finished logs, and **Push to GitHub** (only while stopped)
sends them to the private logs repo.
To read one yourself: `zcat capture-<date>-<time>.log.gz | less`.

## Analyse
```
python3 analyze.py ~/xpander-can-logs/capture-<date>-<time>.log.gz --ids
```
For each group it lists the best bits, for example:
```
== door_fl  (states: closed, open; expected changes: 6)
   steady   ID      2A0 byte 1 bit 3 (mask 0x08)  closed=0, open=1  changes=6  [STRONG]
```
`STRONG` means the bit changed exactly when you did the action and at no other time.
Turn signals usually show as `blinking`. Bring the log back to the PC (`scp`) to look at it together.

**If nothing is found for the doors:** they may not be on this body CAN pair. Next step would be
asking the ETACS module directly with read-only diagnostic requests (needs more work; not in this
repo yet).

## Decode and replay

[`pi/signals.py`](pi/signals.py) is the **decoder**: one table of every signal found so far (doors,
locks, lights, wipers, speed, RPM, gear, pedals, coolant, transmission (AT) fluid temperature, fuel flow, seatbelts, A/C,
ASC) and the code that turns raw frames into named values, plus km/L worked out from speed and fuel
flow (the car doesn't send km/L). The live HUD backend will use the same decoder.

[`pi/replay.py`](pi/replay.py) plays a recorded log through the decoder, so it can be checked against
real drives on any PC:
```
python3 replay.py ~/xpander-can-logs/capture-<...>.log.gz             # every change, with your marks
python3 replay.py LOG --only door_driver,lock,gear                     # just these signals
python3 replay.py LOG --summary                                        # overview: min / max / how often on
python3 replay.py LOG --realtime                                       # at the recorded speed
python3 replay.py --list                                               # all signal names
```
**As a dashboard:** `python3 replay_web.py --logs ~/xpander-can-logs`, then open
http://localhost:8090: pick a log, a speed (1× = as recorded, up to 60×) and a start minute, press Play.
The page shows the decoded values live; the terminal prints every change the decoder reports, with
your marks. On the Windows PC, start it inside Ubuntu (`wsl -d Ubuntu`): the default WSL distro there
is docker-desktop.

A 26-minute drive replays in a few seconds. Signals marked `likely` or `candidate` still need a
confirming recording (fuel level: the refuel; fuel-flow scale: a drive after resetting the dash's
average km/L).

## HUD service (always on)

`pi/hud_service.py` runs all the time on the Pi, started by systemd at boot. It reads:
- the car data from ESP32-B (`/dev/ttyAMA5`),
- the GPS (`/dev/serial0`),
- the compass (I²C bus 6),
- the DHT11,
- the Pi's temperature and power.

It pushes every change live to any screen. It knows nothing about the screen, so any dashboard can plug in.

| Address | What |
|---|---|
| `http://<pi-ip>:8081` | **Dashboard** for the phone: speed, gear, warning lights, 3D car with open doors, fuel, economy, temperatures, compass, GPS. Add `?demo` to see a made-up drive without the car |
| `http://<pi-ip>:8081/test` | Test page: every live value, updating by itself |
| `http://<pi-ip>:8081/api/state` | Snapshot of every value (JSON) |
| `http://<pi-ip>:8081/api/events` | Live stream (Server-Sent Events): a `snapshot`, then `change` batches |
| `http://<pi-ip>:8081/api/fields` | Every field with its unit and label |
| `http://<pi-ip>:8080` | Capture page (record, marks, logs, push), same as before |

**Install (once):**
```
sudo raspi-config nonint do_serial_cons 1      # no login console on the GPS port
cd ~/xpander-can-capture && git pull
sudo cp pi/hud-service.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now hud-service
systemctl status hud-service --no-pager
```

**Day to day:**
- **Logs:** `journalctl -u hud-service -f`
- **Drive report:** every minute the service logs one line, e.g.
  `trip: pi max 52.5C, cpu 3.0%, car 100 frames/s, screens 1, power ok`
  (`LOW POWER` / `SLOWED DOWN` if that happened during the minute). To keep these across reboots, run once:
  `sudo mkdir -p /var/log/journal && sudo systemctl restart systemd-journald`.
  After a drive: `journalctl -u hud-service -b -1 | grep trip:` (`-b -1` = the boot before this one).
- **After a `git pull`:** `sudo systemctl restart hud-service`
- **Recording:** use the capture page on `:8080`. The HUD keeps running while it records. Recordings
  hold only the 15 IDs ESP32-A sends over the radio (enough for the fuel scale). A full-bus capture
  needs ESP32-A's own USB port.
- **Before using the bench tools** `capture.py` or `sensors_web.py`: run `sudo systemctl stop hud-service`.
  Two programs can't share the serial ports. Start it again afterwards with `sudo systemctl start hud-service`.
- **Compass:** its calibration builds up as the car turns and is kept in `pi/compass_cal.json`.
  `compass.calibrated` turns true after enough turning. To start the calibration over:
  `curl -X POST http://<pi-ip>:8081/api/compass/reset`

---

## Tests
```
python3 -m unittest discover -s tests -v
```
Plants known door and signal bits in a fake capture and checks the analysis finds them.

## Next steps
See [The plan](#the-plan-step-by-step), Phases 4–6.

### Later (recorded 2026-12-29)

- [x] **Capture the signals never looked for.** Done 2026-12-29: parking brake `34A` b0.4, odometer `154` b5–7 × 0.1 km,
  dash AVG km/L `152` b1 × 0.1 (in the decoder; ESP32-A radios them).
- [ ] **Fuel scale end points** (capture page → To do tab): tap Fuel full (at F) after a full tank, Low-fuel warning
  when that light comes on. Until then fuel % is a rough estimate.

- [x] **Reflash both ESP32s for the ESP-NOW link.** Done 2026-12-29; desk test passed (paired, 2,600+ packets lost=0,
  key on → pin 5 lo, jumper off → Pi shut down, jumper on → Pi woke, data on /dev/ttyAMA5). Still to do: the car install.
  Firmware (esp32 core 4.0.0):
  `firmware/can_sniffer` (ESP32-A, fw 3) and `firmware/espnow_receiver` (ESP32-B, fw 1). Steps:
  Step-by-step pictures: `docs/esp32b-flash-wiring.html`.
  1. Flash ESP32-B (`espnow_receiver`). Serial Monitor at 921600: `# ... ready` and `waiting for ESP32-A`.
  2. Flash ESP32-A (`can_sniffer`). Within a second both print `paired with ...` (they remember each other;
     `pair` in either Serial Monitor forgets the partner).
  3. Desk check on B's Serial Monitor: `# radio ... pkts=` rising, `lost=0`. Type `mirror` to see CAN lines too.
  4. Wire B to the Pi (5V pin 2, GND pin 34, GPIO27 pin 5, TX2 pin 33), `dtoverlay=uart5`, reboot,
     `python3 capture.py --check --port /dev/ttyAMA5`, then test E2 in the wiring guide.
  By default only the 13 IDs the HUD decoder uses go over the radio (the bus has ~1,900 frames/s); `r all` on
  ESP32-A sends everything. A's USB output always has every frame.
  Original notes: ESP32-A (the CAN reader): keep the CAN side listen-only, read
  the optocoupler on GPIO32, send CAN messages + key state to ESP32-B (addressed to B, numbered packets, one
  resend). ESP32-B (the spare, at the Pi): CAN lines out on TX2 → Pi pin 33 (UART5, 921600 baud), GPIO27 → pin 5
  for the key (KEY OFF for 2 s or 60 s of silence → let go). Pi: `dtoverlay=uart5`, read with
  `capture.py --port /dev/ttyAMA5`. Wiring: `docs/wiring-diagram.html#s4`, `docs/espnow-wake-wiring.html`.
- [ ] **Pi as a wireless Android Auto dongle** (the head unit only has wired Android Auto):
  `phone ──Wi-Fi + Bluetooth──► Pi 4 ──USB-C (pretends to be a phone)──► head unit`, using aa-proxy-rs.
  The phone still runs Android Auto; the Pi relays it. Changes needed:
  - Pi power moves from USB-C to the 5 V header pins (from the converter); the USB-C cable to the head unit has its
    5 V wire cut so the two supplies don't fight.
  - Bluetooth is already kept on: the GPS uses `miniuart-bt`, not `disable-bt`, so the GPS stays on pins 8/10.
  - First test at the desk: aa-proxy-rs on a spare SD card, then one try in the car to see if the head unit accepts it.
