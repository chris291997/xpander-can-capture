// Xpander ESP32-B: receives ESP32-A's radio (ESP-NOW) and feeds the Raspberry Pi.
//
//  - CAN frames come out of TX2 (GPIO17) -> Pi pin 33 (GPIO13, UART5 RX) at 921600 baud,
//    one per line in exactly the USB capture format ("<ms> <ID> <DLC> <DATA>"), so
//    capture.py, the decoder and the dashboard work unchanged:
//        python3 capture.py --check --port /dev/ttyAMA5      (Pi: dtoverlay=uart5)
//  - Status lines start with '#': A's own stats line once a second, and B's:
//        # radio paired=.. pkts=.. lost=.. dup=.. restarts=.. qdrop=.. rssi=.. key=hold|free last=..s
//  - Key: GPIO27 -> Pi pin 5 (GPIO3). KEY ON -> held LOW (wakes / keeps the Pi on).
//    KEY OFF for 2 s, or 60 s without hearing A -> let go (input, never driven HIGH),
//    so the Pi's acc-shutdown service shuts it down 10 s later.
//    Silence is NOT "off": a radio dropout while driving can't shut the Pi down.
//  - Power: 5V/VIN <- Pi pin 2, GND -> Pi pin 34. Pin 2 stays live while the Pi is
//    shut down, so B keeps listening and can wake it.
//
// Pairing is automatic: the first ESP32-A that calls out is remembered (and only it is
// listened to after that). USB serial commands (921600 baud, like the rest):
//     pair    = forget ESP32-A and accept the next one that calls out
//     mirror  = also print the CAN lines on USB (for desk tests); again to stop
//     ?       = version

#include <Arduino.h>
#include <WiFi.h>
#include <Preferences.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "xh_proto.h"

static const int FW_VERSION = 1;
static const int KEY_OUT_PIN = 27;   // -> Pi pin 5
static const int PI_TX_PIN = 17;     // TX2 -> Pi pin 33
static const int PI_RX_PIN = 16;     // not connected
static const uint32_t BAUD = 921600;
static const uint8_t RADIO_CHANNEL = 1;
static const uint32_t STATS_EVERY_MS = 1000;

struct RxItem { uint8_t mac[6]; int8_t rssi; uint8_t len; uint8_t buf[xh::MAX_PACKET]; };
static QueueHandle_t rxq;
static volatile uint32_t queueFull = 0;

static Preferences prefs;
static bool paired = false, mirror = false, pinHeld = false;
static uint8_t peer[6];
static xh::SeqTracker tracker;
static xh::KeyHold key;
static uint32_t pkts = 0, foreign = 0, lastStatsMs = 0;
static int lastRssi = 0;
static char cmd[16];
static uint8_t cmdLen = 0;

static void macText(const uint8_t *m, char *out) {
  snprintf(out, 18, "%02X:%02X:%02X:%02X:%02X:%02X", m[0], m[1], m[2], m[3], m[4], m[5]);
}

// Status lines go to the Pi and to USB.
static void status(const char *fmt, ...) {
  char line[220];
  va_list ap;
  va_start(ap, fmt);
  int n = vsnprintf(line, sizeof line - 1, fmt, ap);
  va_end(ap);
  if (n < 0) return;
  if (n > (int)sizeof line - 2) n = sizeof line - 2;
  line[n++] = '\n';
  Serial2.write((const uint8_t *)line, n);
  Serial.write((const uint8_t *)line, n);
}

static void onRecv(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  if (len <= 0 || len > xh::MAX_PACKET) return;
  RxItem it;
  memcpy(it.mac, info->src_addr, 6);
  it.rssi = info->rx_ctrl ? info->rx_ctrl->rssi : 0;
  it.len = (uint8_t)len;
  memcpy(it.buf, data, len);
  if (xQueueSend(rxq, &it, 0) != pdTRUE) queueFull++;
}

static bool addPeer(const uint8_t *mac) {
  esp_now_peer_info_t p = {};
  memcpy(p.peer_addr, mac, 6);
  p.channel = 0;
  p.ifidx = WIFI_IF_STA;
  p.encrypt = false;
  esp_err_t e = esp_now_add_peer(&p);
  return e == ESP_OK || e == ESP_ERR_ESPNOW_EXIST;
}

static void applyKey(bool hold) {
  if (hold == pinHeld) return;
  pinHeld = hold;
  if (hold) {
    digitalWrite(KEY_OUT_PIN, LOW);   // set LOW first so it never drives HIGH, even for a moment
    pinMode(KEY_OUT_PIN, OUTPUT);
    digitalWrite(KEY_OUT_PIN, LOW);
    status("# key hold: pin 5 LOW (key on)");
  } else {
    pinMode(KEY_OUT_PIN, INPUT);      // let go: the Pi's own pull-up makes it HIGH
    status("# key free: pin 5 let go (key off or A silent)");
  }
}

static void handle(const RxItem &it, uint32_t now) {
  const xh::Header *h = xh::parse(it.buf, it.len);
  if (!h) return;
  bool fromPeer = paired && !memcmp(it.mac, peer, 6);

  if (h->type == xh::T_HELLO) {
    if (!paired) {
      memcpy(peer, it.mac, 6);
      if (addPeer(peer)) {
        paired = true;
        prefs.putBytes("peer", peer, 6);
        char t[18];
        macText(peer, t);
        status("# radio: paired with ESP32-A %s", t);
        fromPeer = true;
      }
    }
    if (fromPeer) {                         // answer (again) so A knows us
      xh::Header r;
      xh::fillHeader(r, xh::T_PAIR, 0, 0, 0, 0);
      esp_now_send(peer, (const uint8_t *)&r, sizeof r);
    }
    return;
  }
  if (!fromPeer) { foreign++; return; }
  if (h->type != xh::T_DATA && h->type != xh::T_TEXT) return;

  pkts++;
  lastRssi = it.rssi;
  if (!tracker.accept(h->session, h->seq)) return;     // a resent copy we already have
  key.onPacket(now, h->flags & xh::F_KEY_ON);

  const uint8_t *body = it.buf + sizeof(xh::Header);
  if (h->type == xh::T_TEXT) {
    Serial2.write(body, h->count);
    Serial2.write('\n');
    Serial.write(body, h->count);
    Serial.write('\n');
    return;
  }
  char line[48];
  for (int i = 0; i < h->count; i++) {
    xh::Frame f;
    memcpy(&f, body + i * sizeof(xh::Frame), sizeof f);   // packed: copy before use
    int n = xh::formatFrame(f, line);
    Serial2.write((const uint8_t *)line, n);
    if (mirror) Serial.write((const uint8_t *)line, n);
  }
}

static void runCommand(const char *c) {
  if (!strcmp(c, "pair")) {
    if (paired) esp_now_del_peer(peer);
    paired = false;
    prefs.remove("peer");
    tracker = xh::SeqTracker();
    status("# radio: ESP32-A forgotten, waiting for one to call out");
  } else if (!strcmp(c, "mirror")) {
    mirror = !mirror;
    status("# mirror %s", mirror ? "on: CAN lines on USB too" : "off");
  } else if (c[0] == '?') {
    status("# xpander-espnow-receiver fw=%d", FW_VERSION);
  }
}

static void readCommands() {
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (cmdLen) { cmd[cmdLen] = 0; runCommand(cmd); cmdLen = 0; }
    } else if (cmdLen < sizeof(cmd) - 1) {
      cmd[cmdLen++] = ch;
    }
  }
}

void setup() {
  pinMode(KEY_OUT_PIN, INPUT);        // let go until A says the key is on
  Serial.setTxBufferSize(4096);
  Serial.begin(BAUD);
  Serial2.setTxBufferSize(8192);      // must be set before begin()
  Serial2.begin(BAUD, SERIAL_8N1, PI_RX_PIN, PI_TX_PIN);
  delay(200);
  rxq = xQueueCreate(48, sizeof(RxItem));

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  esp_wifi_set_ps(WIFI_PS_NONE);
  esp_wifi_set_channel(RADIO_CHANNEL, WIFI_SECOND_CHAN_NONE);
  char mine[18];
  uint8_t m[6];
  WiFi.macAddress(m);
  macText(m, mine);
  status("# xpander-espnow-receiver fw=%d ready me=%s ch=%u", FW_VERSION, mine, RADIO_CHANNEL);
  if (esp_now_init() != ESP_OK) {
    status("# error: ESP-NOW start failed");
    return;
  }
  esp_now_register_recv_cb(onRecv);
  prefs.begin("xh", false);
  if (prefs.getBytes("peer", peer, 6) == 6 && addPeer(peer)) {
    paired = true;
    char t[18];
    macText(peer, t);
    status("# radio: listening to ESP32-A %s", t);
  } else {
    status("# radio: waiting for ESP32-A to call out");
  }
  lastStatsMs = millis();
}

void loop() {
  RxItem it;
  if (xQueueReceive(rxq, &it, pdMS_TO_TICKS(5)) == pdTRUE) {
    uint32_t now = millis();
    do { handle(it, now); } while (xQueueReceive(rxq, &it, 0) == pdTRUE);
  }
  uint32_t now = millis();
  applyKey(key.update(now));
  readCommands();
  if (now - lastStatsMs >= STATS_EVERY_MS) {
    lastStatsMs = now;
    char t[18] = "-";
    if (paired) macText(peer, t);
    status("# radio paired=%s pkts=%lu lost=%lu dup=%lu restarts=%lu qdrop=%lu foreign=%lu rssi=%d key=%s last=%lus",
           t, (unsigned long)pkts, (unsigned long)tracker.lost, (unsigned long)tracker.dup,
           (unsigned long)tracker.restarts, (unsigned long)queueFull, (unsigned long)foreign, lastRssi,
           pinHeld ? "hold" : "free", key.heard ? (unsigned long)((now - key.lastRx) / 1000) : 0UL);
  }
}
