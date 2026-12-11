# Xpander CAN capture

Find the **door, lock and lamp signals** on the CAN bus of a **2025 Mitsubishi Xpander**, so the
[Xpander HUD](../xpander-hud) dashboard can show real door status.

Standard OBD2 has no door data. Mitsubishi's body computer (ETACS) handles doors and lights over
CAN, but its message IDs aren't public. So we **listen** to the OBD port while opening each door,
and let a script find which bits change.

**Safety:** the ESP32 runs in **listen-only** mode. It never transmits and never acknowledges
frames, so it can't affect the car. Pin 16 (12 V) is never connected.

```
 Car OBD port ──(pins 6, 14, 5)──> SN65HVD230 ──> ESP32 ──USB──> Raspberry Pi 4B <──SSH── phone (Termux)
```

---

## Parts

| # | Part | Link | Approx. | Notes |
|---|---|---|---|---|
| 1 | **ESP32 38-pin Type-C, CP2102** (ESP-WROOM-32) | [Shopee](https://shopee.ph/product/580325202/14223060123) | ₱250–400 | Built-in antenna (no "U" module). Pins pre-soldered. Has the CAN controller built in. |
| 2 | **SN65HVD230 CAN transceiver module** (WCMCU-230) | [Shopee](https://shopee.ph/product/1622086447/45555313613) | ₱80–150 | 3.3 V transceiver. Header pins usually come **loose** (solder them). R2 = 120 Ω termination. |
| 3 | **OBD2 16-pin cable, MALE to bare wires** | [Shopee](https://shopee.ph/product/1005972867/14397786432) | ₱100–250 | Choose the **MALE** option (pins sticking out). All 16 wires, colour chart below. |
| 4 | Jumper wires, female-to-female (Dupont, 20 cm) | — | ₱50–100 | ESP32 ↔ SN65HVD230 (4 wires) |
| 5 | Wago 221 lever connectors (3-way) or a small screw terminal block | — | ₱100–200 | Joins the bare OBD wires to jumper wires, holds up in a car |
| 6 | USB-C data cable | — | ₱50–100 | ESP32 ↔ Pi (must carry data, not charge-only) |
| 7 | Car USB-C charger, **5 V / 3 A** (15 W+), plus a good short cable | — | ₱250–500 | Powers the Pi 4B in the car. Weak chargers cause reboots. A 5 V / 3 A power bank also works. |
| 8 | microSD card 16 GB+ | — | ₱250–400 | Only if the Pi doesn't already have one |

Already have: **Raspberry Pi 4 Model B**.

### Tools

| Tool | Why |
|---|---|
| **Multimeter** (continuity/beep mode) | Confirm which wire colour is OBD pin 5, 6, 14 and 16 before connecting |
| **Electrical tape** or heat-shrink | Insulate every unused OBD wire, **especially red (pin 16, 12 V)** |
| **Wire stripper** | Strip the OBD wire ends |
| **Soldering iron + solder** | Solder the 6 header pins onto the SN65HVD230 module |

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

### OBD2 cable colours (from the seller's chart; **verify with a multimeter**)

| OBD pin | Signal | Wire colour | Connect to |
|---|---|---|---|
| **6** | CAN-H | **Green** | SN65HVD230 **CANH** |
| **14** | CAN-L | **Green-White** | SN65HVD230 **CANL** |
| **5** | Signal ground | **Light blue** | **GND** (ESP32 GND and module GND) |
| 4 | Chassis ground | Orange | (alternative to pin 5) |
| **16** | **+12 V battery** | **Red** | **NOTHING. Tape it off.** |
| all others | — | — | Tape off individually |

On the **male** plug seen from the front, pin 1 is at the **top right** (the chart is drawn that way).

### ESP32 ↔ SN65HVD230

| ESP32 pin | SN65HVD230 pin |
|---|---|
| **3V3** | 3V3 |
| **GND** | GND |
| **G5** | **CTX** |
| **G4** | **CRX** |

The ESP32 is powered by USB from the Pi. Nothing takes power from the car's OBD port.

**Termination:** the module's R2 (120 Ω, marked "121") adds a terminator. It's fine for a short
listen-only capture. For a permanent install later, remove R2.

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

1. **Ignition ON, engine OFF.** All doors closed, lights off.
2. With the cable **unplugged**: check pins 5, 6, 14, 16 with the multimeter, then wire it up.
3. Plug the OBD connector in (port is under the dashboard, driver's side). Plug the ESP32 into the Pi.
4. On the phone (Termux, over SSH):
   ```
   cd ~/xpander-can-capture/pi
   python3 capture.py --check      # should now show frames, e.g. ids=40+
   python3 capture.py              # guided session
   ```
   If `--check` shows no frames: confirm ignition ON and CANH/CANL wiring, then try `--kbps 250`.
5. The guided session asks you to: wait 20 s (baseline), open/close **each door and the tailgate
   3 times**, lock/unlock, headlights, high beam, left/right signals, hazards (2 times each).
   **Do the action, then press Enter, then wait** for the 4-second countdown.
   Commands: `s` skip, `r` redo previous, `q` stop.
6. Unplug from the OBD port when done. **Don't leave it plugged in overnight.**

The capture is saved in `pi/captures/capture-<date>-<time>.log`.

## Analyse
```
python3 analyze.py captures/capture-<date>-<time>.log --ids
```
For each group it lists the best bits, for example:
```
== door_fl  (states: closed, open; expected changes: 6)
   steady   ID      2A0 byte 1 bit 3 (mask 0x08)  closed=0, open=1  changes=6  [STRONG]
```
`STRONG` means the bit changed exactly when you did the action and at no other time.
Turn signals usually show as `blinking`. Bring the log back to the PC (`scp`) to look at it together.

**If nothing is found for the doors:** the car's gateway may not forward body messages to the
OBD port. Next step would be asking the ETACS module directly with read-only diagnostic
requests (needs more work; not in this repo yet).

---

## Tests
```
python3 -m unittest discover -s tests -v
```
Plants known door and signal bits in a fake capture and checks the analysis finds them.

## Next steps
1. Run the capture and confirm the door / lamp bits.
2. Permanent setup: the ESP32 reads only those bits and sends them to the Xpander HUD app
   over Bluetooth (no Pi in the car). Needs: remove R2, a 12 V → 5 V supply with sleep when the
   car is off (the OBD port is always powered), and a small enclosure.
