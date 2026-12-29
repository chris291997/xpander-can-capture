// Radio protocol between ESP32-A (the CAN reader, firmware/can_sniffer) and
// ESP32-B (at the Pi, firmware/espnow_receiver), over ESP-NOW.
//
// THE SAME FILE IS IN BOTH SKETCH FOLDERS: keep the two copies identical
// (tests/test_firmware.py checks that).
//
// Every packet starts with a Header. Packets are numbered (seq) so B can tell how
// many were lost, and carry the key state (flags) so a lost packet never matters
// for long: the next one says the same thing.

#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>

namespace xh {

static const uint8_t MAGIC0 = 'X', MAGIC1 = 'H', VERSION = 1;
static const int MAX_PACKET = 250;              // ESP-NOW v1 payload limit

enum Type : uint8_t {
  T_DATA = 1,    // CAN frames (count of them follow the header)
  T_TEXT = 2,    // a status line from A (count bytes of text follow, no newline)
  T_HELLO = 3,   // A looking for a partner (broadcast, until paired)
  T_PAIR = 4,    // B answering a HELLO: "I'm yours"
};

static const uint8_t F_KEY_ON = 0x01;           // opto says the key is on
static const uint8_t F_CAN_OK = 0x02;           // A's CAN controller is running

struct __attribute__((packed)) Header {
  uint8_t m0, m1, ver, type;
  uint16_t session;   // random per A boot: lets B tell "A restarted" from "packets lost"
  uint8_t flags;
  uint8_t count;      // frames (T_DATA) or text bytes (T_TEXT)
  uint32_t seq;       // +1 for every DATA / TEXT packet A queues
};

static const uint32_t ID_EXT = 0x80000000u;     // 29-bit identifier
static const uint32_t ID_RTR = 0x40000000u;     // remote frame

struct __attribute__((packed)) Frame {
  uint32_t ms;        // A's millis() when the frame arrived
  uint32_t id;        // CAN ID | ID_EXT | ID_RTR
  uint8_t dlc;
  uint8_t data[8];
};

static const int MAX_FRAMES = (MAX_PACKET - (int)sizeof(Header)) / (int)sizeof(Frame);   // 14
static const int MAX_TEXT = MAX_PACKET - (int)sizeof(Header);

inline void fillHeader(Header &h, Type type, uint16_t session, uint8_t flags, uint8_t count, uint32_t seq) {
  h.m0 = MAGIC0; h.m1 = MAGIC1; h.ver = VERSION; h.type = type;
  h.session = session; h.flags = flags; h.count = count; h.seq = seq;
}

// Checks a received packet; returns its header or nullptr if it isn't ours / is cut short.
inline const Header *parse(const uint8_t *buf, int len) {
  if (len < (int)sizeof(Header)) return nullptr;
  const Header *h = (const Header *)buf;
  if (h->m0 != MAGIC0 || h->m1 != MAGIC1 || h->ver != VERSION) return nullptr;
  if (h->type == T_DATA && len < (int)sizeof(Header) + h->count * (int)sizeof(Frame)) return nullptr;
  if (h->type == T_TEXT && len < (int)sizeof(Header) + h->count) return nullptr;
  return h;
}

// One frame as a text line, exactly like the USB capture firmware prints it:
// "<ms> <ID> <DLC> <DATA>\n". Returns the length. out needs 48 bytes.
inline int formatFrame(const Frame &f, char *out) {
  static const char HEX_DIGITS[] = "0123456789ABCDEF";
  bool ext = f.id & ID_EXT, rtr = f.id & ID_RTR;
  uint32_t id = f.id & 0x1FFFFFFFu;
  int n = snprintf(out, 48, "%lu %0*lX %u ", (unsigned long)f.ms, ext ? 8 : 3, (unsigned long)id, (unsigned)f.dlc);
  uint8_t len = f.dlc > 8 ? 8 : f.dlc;
  if (rtr || len == 0) {
    out[n++] = rtr ? 'R' : '-';
  } else {
    for (uint8_t i = 0; i < len; i++) {
      out[n++] = HEX_DIGITS[f.data[i] >> 4];
      out[n++] = HEX_DIGITS[f.data[i] & 0x0F];
    }
  }
  out[n++] = '\n';
  return n;
}

// On B: counts lost and duplicate packets from the sequence numbers.
struct SeqTracker {
  bool have = false;
  uint16_t session = 0;
  uint32_t next = 0;
  uint32_t lost = 0, dup = 0, restarts = 0;

  // true = new packet, use it; false = a copy we already had (A resent it), skip it
  bool accept(uint16_t ses, uint32_t seq) {
    if (!have || ses != session) {
      if (have) restarts++;
      have = true; session = ses; next = seq + 1;
      return true;
    }
    if (seq < next) { dup++; return false; }
    lost += seq - next;
    next = seq + 1;
    return true;
  }
};

// On B: decides whether to hold the Pi's pin 5 LOW (= key on).
//  - KEY ON in a packet: hold at once.
//  - KEY OFF: let go only after it has said so for OFF_CONFIRM_MS.
//  - Nothing heard: keep the last state (a radio dropout while driving must not
//    shut the Pi down), but let go after SILENCE_MS so a dead A can't keep the Pi up.
struct KeyHold {
  static const uint32_t OFF_CONFIRM_MS = 2000;
  static const uint32_t SILENCE_MS = 60000;
  bool hold = false;
  bool heard = false;
  bool offPending = false;
  uint32_t lastRx = 0, offSince = 0;

  void onPacket(uint32_t now, bool keyOn) {
    heard = true;
    lastRx = now;
    if (keyOn) {
      hold = true;
      offPending = false;
    } else if (!offPending) {
      offPending = true;
      offSince = now;
    }
  }

  bool update(uint32_t now) {
    if (hold && offPending && now - offSince >= OFF_CONFIRM_MS) hold = false;
    if (hold && heard && now - lastRx >= SILENCE_MS) hold = false;
    return hold;
  }
};

}  // namespace xh
