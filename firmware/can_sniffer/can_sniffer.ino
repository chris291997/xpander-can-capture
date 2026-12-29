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
// ESP32-A radio (fw 3): the same frames also go over ESP-NOW to ESP32-B at the Pi,
// together with the key state read from the optocoupler on GPIO32 (LOW = key on).
// By default only the IDs the HUD decoder uses go over the radio (the bus has ~1,900
// frames/s; the USB output above always has all of them). Packets are numbered and
// sent to B's own address (the radio acknowledges and retries them), and a failed one
// is sent once more. A and B pair themselves: on first start A calls out until a B
// answers, and both remember each other.
//
//     more serial commands: pair    = forget the partner and look for a new one
//                           r all   = radio every frame      r hud = only the HUD IDs (default)
//
// Optocoupler (HY-M154 channel 4, resistor A bridged): V4 -> GPIO32, output G -> GND.
//
// Wiring (SN65HVD230 / VP230 module): GPIO4 <- module RX, 3V3 and GND to the module,
// OBD pin 5 (signal ground) to a second ESP32 GND pin.
// The module's TX (CTX on other boards) is tied to its own 3.3V pin (not to the ESP32), so the transceiver can never
// drive the bus, whatever the ESP32 does (e.g. while booting). GPIO21 is given to
// the driver as its TX pin only because it needs one; leave GPIO21 unconnected.
// (Not GPIO5: it's a boot strapping pin that outputs a signal during start-up.)

#include <Arduino.h>
#include <WiFi.h>
#include <Preferences.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include "driver/twai.h"
#include "esp_idf_version.h"
#include "xh_proto.h"

static const gpio_num_t CAN_TX_PIN = GPIO_NUM_21;  // unused, leave unconnected
static const gpio_num_t CAN_RX_PIN = GPIO_NUM_4;
static const uint32_t SERIAL_BAUD = 921600;
static const uint32_t STATS_EVERY_MS = 1000;
static const int FW_VERSION = 3;

// ---- radio (ESP-NOW) ----
static const int KEY_PIN = 32;                    // opto V4: LOW = key on (internal pull-up)
static const uint8_t RADIO_CHANNEL = 1;
static const uint32_t PACKET_MAX_WAIT_MS = 20;    // send a part-full packet after this long
static const uint32_t KEEPALIVE_MS = 200;         // at least 5 packets a second, even on a quiet bus
static const uint32_t HELLO_EVERY_MS = 500;
static const uint32_t SEND_TIMEOUT_MS = 50;
static const uint32_t HUD_IDS[] = {0x151, 0x152, 0x154, 0x200, 0x210, 0x215, 0x308, 0x315,
                                   0x347, 0x349, 0x34A, 0x418, 0x424, 0x425, 0x608};
static const uint8_t BROADCAST[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
static const int QLEN = 24;

struct Pkt { uint8_t len; uint8_t buf[xh::MAX_PACKET]; };
static Pkt q[QLEN];
static int qHead = 0, qCount = 0;                 // q[qHead] = oldest, sent first
static xh::Frame cur[xh::MAX_FRAMES];
static uint8_t curCount = 0;
static uint32_t curFirstMs = 0, lastQueuedMs = 0, lastHelloMs = 0;
static uint32_t seq = 0;
static uint16_t session = 0;
static bool radioOk = false, paired = false, radioAll = false;
static uint8_t peer[6];
static Preferences prefs;
static volatile int sendResult = -1;              // -1 waiting, 0 delivered, 1 failed
static bool inFlight = false, retried = false;
static uint32_t sentAt = 0;
static uint32_t radioSent = 0, radioFail = 0, radioDrop = 0;
static volatile bool pairHeard = false;
static uint8_t pairMac[6];

static bool keyOn = false;
static int keyRaw = -1;
static uint32_t keyRawSince = 0;
static bool keyChanged = false;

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

static uint8_t flags() { return (keyOn ? xh::F_KEY_ON : 0) | (canRunning ? xh::F_CAN_OK : 0); }

static void macText(const uint8_t *m, char *out) {
  snprintf(out, 18, "%02X:%02X:%02X:%02X:%02X:%02X", m[0], m[1], m[2], m[3], m[4], m[5]);
}

static void enqueue(xh::Type type, const void *payload, int plen, uint8_t count) {
  if (!paired) return;
  xh::Header h;
  xh::fillHeader(h, type, session, flags(), count, seq++);   // seq moves on even if dropped: B sees the gap
  lastQueuedMs = millis();
  if (qCount == QLEN) { radioDrop++; return; }
  Pkt &p = q[(qHead + qCount) % QLEN];
  memcpy(p.buf, &h, sizeof h);
  if (plen) memcpy(p.buf + sizeof h, payload, plen);
  p.len = sizeof h + plen;
  qCount++;
}

static void flushFrames() {
  enqueue(xh::T_DATA, cur, curCount * sizeof(xh::Frame), curCount);
  curCount = 0;
}

static bool wanted(uint32_t id, bool ext) {
  if (radioAll) return true;
  if (ext) return false;
  for (uint32_t h : HUD_IDS) if (h == id) return true;
  return false;
}

static void radioFrame(const twai_message_t &m) {
  if (!paired || !wanted(m.identifier, m.extd)) return;
  xh::Frame &f = cur[curCount];
  f.ms = millis();
  f.id = m.identifier | (m.extd ? xh::ID_EXT : 0) | (m.rtr ? xh::ID_RTR : 0);
  f.dlc = m.data_length_code;
  memcpy(f.data, m.data, 8);
  if (curCount == 0) curFirstMs = f.ms;
  if (++curCount == xh::MAX_FRAMES) flushFrames();
}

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
  radioFrame(m);
}

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0)
static void onSent(const wifi_tx_info_t *info, esp_now_send_status_t st) {
#else
static void onSent(const uint8_t *mac, esp_now_send_status_t st) {
#endif
  sendResult = (st == ESP_NOW_SEND_SUCCESS) ? 0 : 1;
}

static void onRecv(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  const xh::Header *h = xh::parse(data, len);
  if (h && h->type == xh::T_PAIR && !paired && !pairHeard) {
    memcpy(pairMac, info->src_addr, 6);
    pairHeard = true;
  }
}

static bool addPeer(const uint8_t *mac) {
  esp_now_peer_info_t p = {};
  memcpy(p.peer_addr, mac, 6);
  p.channel = 0;                 // = the channel we are on
  p.ifidx = WIFI_IF_STA;
  p.encrypt = false;
  return esp_now_add_peer(&p) == ESP_OK;
}

static void startRadio() {
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  esp_wifi_set_ps(WIFI_PS_NONE);
  esp_wifi_set_channel(RADIO_CHANNEL, WIFI_SECOND_CHAN_NONE);
  if (esp_now_init() != ESP_OK) {
    Serial.println("# error: ESP-NOW start failed (radio off, USB output still works)");
    return;
  }
  esp_now_register_send_cb(onSent);
  esp_now_register_recv_cb(onRecv);
  addPeer(BROADCAST);
  session = (uint16_t)esp_random();
  prefs.begin("xh", false);
  char mine[18], theirs[18];
  uint8_t m[6];
  WiFi.macAddress(m);
  macText(m, mine);
  if (prefs.getBytes("peer", peer, 6) == 6 && addPeer(peer)) {
    paired = true;
    macText(peer, theirs);
    Serial.printf("# radio ch=%u me=%s paired=%s\n", RADIO_CHANNEL, mine, theirs);
  } else {
    Serial.printf("# radio ch=%u me=%s looking for ESP32-B...\n", RADIO_CHANNEL, mine);
  }
  radioOk = true;
}

static void forgetPeer() {
  if (paired) esp_now_del_peer(peer);
  paired = false;
  qCount = 0;
  inFlight = false;
  curCount = 0;
  if (radioOk) prefs.remove("peer");
  Serial.println("# radio: partner forgotten, looking for ESP32-B...");
}

static void sendHead(uint32_t now) {
  sendResult = -1;
  if (esp_now_send(peer, q[qHead].buf, q[qHead].len) != ESP_OK) sendResult = 1;
  inFlight = true;
  sentAt = now;
}

static void pumpRadio(uint32_t now) {
  if (!radioOk) return;
  if (pairHeard && !paired) {
    memcpy(peer, pairMac, 6);
    if (addPeer(peer)) {
      paired = true;
      prefs.putBytes("peer", peer, 6);
      char t[18];
      macText(peer, t);
      Serial.printf("# radio: paired with ESP32-B %s\n", t);
    }
    pairHeard = false;
  }
  if (!paired) {
    if (now - lastHelloMs >= HELLO_EVERY_MS) {
      lastHelloMs = now;
      xh::Header h;
      xh::fillHeader(h, xh::T_HELLO, session, flags(), 0, 0);
      esp_now_send(BROADCAST, (const uint8_t *)&h, sizeof h);
    }
    return;
  }
  if (keyChanged) {                                   // tell B at once
    keyChanged = false;
    flushFrames();
  }
  if (curCount && now - curFirstMs >= PACKET_MAX_WAIT_MS) flushFrames();
  if (!curCount && !qCount && now - lastQueuedMs >= KEEPALIVE_MS) flushFrames();   // empty: key state only
  if (inFlight) {
    int r = sendResult;
    if (r < 0 && now - sentAt < SEND_TIMEOUT_MS) return;
    if (r != 0) {
      radioFail++;
      if (!retried) { retried = true; sendHead(now); return; }   // one more try
    } else {
      radioSent++;
    }
    inFlight = false;
    qHead = (qHead + 1) % QLEN;
    qCount--;
  }
  if (qCount) { retried = false; sendHead(now); }
}

static void readKey(uint32_t now) {
  int r = digitalRead(KEY_PIN) == LOW;
  if (keyRaw < 0) { keyRaw = r; keyOn = r; return; }
  if (r != keyRaw) { keyRaw = r; keyRawSince = now; }
  else if (r != (int)keyOn && now - keyRawSince >= 50) { keyOn = r; keyChanged = true; }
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
  char line[200];
  int n;
  if (canRunning && twai_get_status_info(&s) == ESP_OK) {
    n = snprintf(line, sizeof line, "# stats fps=%lu missed=%lu buserr=%lu rxerr=%lu state=%s kbps=%lu",
                 (unsigned long)framesThisSecond, (unsigned long)s.rx_missed_count,
                 (unsigned long)s.bus_error_count, (unsigned long)s.rx_error_counter,
                 stateName(s.state), (unsigned long)bitrateKbps);
  } else {
    n = snprintf(line, sizeof line, "# stats fps=0 state=NOT_STARTED kbps=%lu", (unsigned long)bitrateKbps);
  }
  n += snprintf(line + n, sizeof line - n, " key=%s radio=%s sent=%lu fail=%lu drop=%lu ids=%s",
                keyOn ? "on" : "off", !radioOk ? "off" : paired ? "paired" : "looking",
                (unsigned long)radioSent, (unsigned long)radioFail, (unsigned long)radioDrop,
                radioAll ? "all" : "hud");
  Serial.println(line);
  enqueue(xh::T_TEXT, line, n, (uint8_t)n);
  framesThisSecond = 0;
}

static void runCommand(const char *c) {
  if (c[0] == 'b') {
    long kbps = atol(c + 1);
    if (kbps == 83 || kbps == 100 || kbps == 125 || kbps == 250 || kbps == 500 || kbps == 1000)
      startCan((uint32_t)kbps);
    else Serial.println("# error: use b83, b100, b125, b250, b500 or b1000");
  } else if (!strcmp(c, "pair")) {
    forgetPeer();
  } else if (!strcmp(c, "r all")) {
    radioAll = true;
    Serial.println("# radio: every frame (heavier link)");
  } else if (!strcmp(c, "r hud")) {
    radioAll = false;
    Serial.println("# radio: HUD IDs only");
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
  pinMode(KEY_PIN, INPUT_PULLUP);
  startCan(bitrateKbps);
  startRadio();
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
  readKey(now);
  pumpRadio(now);
  if (now - lastStatsMs >= STATS_EVERY_MS) {
    lastStatsMs = now;
    printStats();
  }
}
