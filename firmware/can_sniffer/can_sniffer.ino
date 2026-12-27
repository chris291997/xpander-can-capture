// Xpander CAN capture firmware: ESP32 + SN65HVD230, LISTEN-ONLY.
//
// The ESP32's built-in CAN controller (TWAI) is started in listen-only mode:
// it never transmits and never acknowledges frames, so it cannot affect the car.
// Every frame it hears is printed over USB serial, one per line:
//
//     <esp_ms> <ID hex> <DLC> <DATA hex | - >
//     123456 1A3 8 0011223344556677
//     123457 18DAF110 3 021001           (29-bit IDs are printed with 8 digits)
//
// Lines starting with '#' are status lines, printed once a second:
//
//     # stats fps=1234 missed=0 buserr=0 state=RUNNING kbps=500
//
// Serial commands (end with Enter): b83 / b100 / b125 / b250 / b500 / b1000 change the bitrate
// (b83 = 83.3 kbps, a common speed for body networks). Listening at a wrong speed is harmless:
// in listen-only mode the controller only counts errors, it never sends error frames.
//
// Wiring (SN65HVD230 / VP230 module): GPIO4 <- module RX, 3V3 and GND to the module,
// OBD pin 5 (signal ground) to a second ESP32 GND pin.
// The module's TX (CTX on other boards) is tied to its own 3.3V pin (not to the ESP32), so the transceiver can never
// drive the bus, whatever the ESP32 does (e.g. while booting). GPIO21 is given to
// the driver as its TX pin only because it needs one; leave GPIO21 unconnected.
// (Not GPIO5: it's a boot strapping pin that outputs a signal during start-up.)

#include <Arduino.h>
#include "driver/twai.h"
#include "esp_idf_version.h"

static const gpio_num_t CAN_TX_PIN = GPIO_NUM_21;  // unused, leave unconnected
static const gpio_num_t CAN_RX_PIN = GPIO_NUM_4;
static const uint32_t SERIAL_BAUD = 921600;
static const uint32_t STATS_EVERY_MS = 1000;
static const int FW_VERSION = 2;

static uint32_t bitrateKbps = 500;
static bool canRunning = false;
static uint32_t framesThisSecond = 0;
static uint32_t lastStatsMs = 0;
static char cmd[16];
static uint8_t cmdLen = 0;

static twai_timing_config_t timingFor(uint32_t kbps) {
  if (kbps == 83) {
    // 83.3 kbps: 80 MHz / 48 = 1.667 MHz quanta, 20 quanta per bit (no stock macro for it)
    twai_timing_config_t t = TWAI_TIMING_CONFIG_100KBITS();
#if defined(ESP_IDF_VERSION_MAJOR) && ESP_IDF_VERSION_MAJOR >= 5
    t.quanta_resolution_hz = 0;  // use brp below instead
#endif
    t.brp = 48;
    return t;
  }
  if (kbps == 100) { twai_timing_config_t t = TWAI_TIMING_CONFIG_100KBITS(); return t; }
  if (kbps == 125) { twai_timing_config_t t = TWAI_TIMING_CONFIG_125KBITS(); return t; }
  if (kbps == 250) { twai_timing_config_t t = TWAI_TIMING_CONFIG_250KBITS(); return t; }
  if (kbps == 1000) { twai_timing_config_t t = TWAI_TIMING_CONFIG_1MBITS(); return t; }
  twai_timing_config_t t = TWAI_TIMING_CONFIG_500KBITS();
  return t;
}

static void stopCan() {
  if (!canRunning) return;
  twai_stop();
  twai_driver_uninstall();
  canRunning = false;
}

static bool startCan(uint32_t kbps) {
  stopCan();
  twai_general_config_t g = TWAI_GENERAL_CONFIG_DEFAULT(CAN_TX_PIN, CAN_RX_PIN, TWAI_MODE_LISTEN_ONLY);
  g.rx_queue_len = 512;  // room for bursts while the serial port catches up
  g.tx_queue_len = 0;    // listen-only: no transmit queue at all
  twai_timing_config_t t = timingFor(kbps);
  twai_filter_config_t f = TWAI_FILTER_CONFIG_ACCEPT_ALL();
  if (twai_driver_install(&g, &t, &f) != ESP_OK) {
    Serial.println("# error: CAN driver install failed");
    return false;
  }
  if (twai_start() != ESP_OK) {
    Serial.println("# error: CAN start failed");
    twai_driver_uninstall();
    return false;
  }
  bitrateKbps = kbps;
  canRunning = true;
  Serial.printf("# listening kbps=%lu mode=listen-only tx=GPIO%d rx=GPIO%d\n",
                (unsigned long)kbps, (int)CAN_TX_PIN, (int)CAN_RX_PIN);
  return true;
}

static const char HEX_DIGITS[] = "0123456789ABCDEF";

static void emit(const twai_message_t &m) {
  char line[64];
  int n = snprintf(line, sizeof line, "%lu %0*lX %u ",
                   (unsigned long)millis(), m.extd ? 8 : 3,
                   (unsigned long)m.identifier, (unsigned)m.data_length_code);
  uint8_t len = m.data_length_code > 8 ? 8 : m.data_length_code;
  if (m.rtr || len == 0) {
    line[n++] = m.rtr ? 'R' : '-';
  } else {
    for (uint8_t i = 0; i < len; i++) {
      line[n++] = HEX_DIGITS[m.data[i] >> 4];
      line[n++] = HEX_DIGITS[m.data[i] & 0x0F];
    }
  }
  line[n++] = '\n';
  Serial.write((const uint8_t *)line, n);
  framesThisSecond++;
}

static const char *stateName(twai_state_t s) {
  switch (s) {
    case TWAI_STATE_STOPPED: return "STOPPED";
    case TWAI_STATE_RUNNING: return "RUNNING";
    case TWAI_STATE_BUS_OFF: return "BUS_OFF";
    case TWAI_STATE_RECOVERING: return "RECOVERING";
    default: return "?";
  }
}

static void printStats() {
  twai_status_info_t s;
  if (canRunning && twai_get_status_info(&s) == ESP_OK) {
    Serial.printf("# stats fps=%lu missed=%lu buserr=%lu rxerr=%lu state=%s kbps=%lu\n",
                  (unsigned long)framesThisSecond, (unsigned long)s.rx_missed_count,
                  (unsigned long)s.bus_error_count, (unsigned long)s.rx_error_counter,
                  stateName(s.state), (unsigned long)bitrateKbps);
  } else {
    Serial.printf("# stats fps=0 state=NOT_STARTED kbps=%lu\n", (unsigned long)bitrateKbps);
  }
  framesThisSecond = 0;
}

static void runCommand(const char *c) {
  if (c[0] == 'b') {
    long kbps = atol(c + 1);
    if (kbps == 83 || kbps == 100 || kbps == 125 || kbps == 250 || kbps == 500 || kbps == 1000)
      startCan((uint32_t)kbps);
    else Serial.println("# error: use b83, b100, b125, b250, b500 or b1000");
  } else if (c[0] == '?') {
    Serial.printf("# xpander-can-capture fw=%d kbps=%lu\n", FW_VERSION, (unsigned long)bitrateKbps);
  }
}

static void readCommands() {
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (cmdLen > 0) {
        cmd[cmdLen] = 0;
        runCommand(cmd);
        cmdLen = 0;
      }
    } else if (cmdLen < sizeof(cmd) - 1) {
      cmd[cmdLen++] = ch;
    }
  }
}

void setup() {
  Serial.setTxBufferSize(8192);  // must be set before begin()
  Serial.begin(SERIAL_BAUD);
  delay(200);
  Serial.printf("# xpander-can-capture fw=%d ready\n", FW_VERSION);
  startCan(bitrateKbps);
  lastStatsMs = millis();
}

void loop() {
  twai_message_t m;
  if (canRunning && twai_receive(&m, pdMS_TO_TICKS(5)) == ESP_OK) {
    do { emit(m); } while (twai_receive(&m, 0) == ESP_OK);
  } else if (!canRunning) {
    delay(5);
  }
  readCommands();
  uint32_t now = millis();
  if (now - lastStatsMs >= STATS_EVERY_MS) {
    lastStatsMs = now;
    printStats();
  }
}
