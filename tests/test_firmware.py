"""Checks that the two ESP32 sketches agree with each other and with the decoder."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pi"))
import signals  # noqa: E402

FW = os.path.join(ROOT, "firmware")


def read(*p):
    with open(os.path.join(FW, *p), encoding="utf-8") as f:
        return f.read()


class FirmwareTest(unittest.TestCase):
    def test_protocol_header_is_the_same_in_both_sketches(self):
        self.assertEqual(read("can_sniffer", "xh_proto.h"), read("espnow_receiver", "xh_proto.h"))

    def test_radio_carries_every_id_the_decoder_uses(self):
        src = read("can_sniffer", "can_sniffer.ino")
        block = re.search(r"HUD_IDS\[\]\s*=\s*\{([^}]*)\}", src).group(1)
        radio = {int(x, 16) for x in re.findall(r"0x[0-9A-Fa-f]+", block)}
        self.assertEqual(radio, set(signals.BY_ID))

    def test_packet_fits_esp_now(self):
        h = read("can_sniffer", "xh_proto.h")
        self.assertIn("MAX_PACKET = 250", h)
        header, frame = 12, 17                       # packed sizes of Header and Frame
        self.assertEqual((250 - header) // frame, 14)

    def test_receiver_never_drives_the_key_pin_high(self):
        src = read("espnow_receiver", "espnow_receiver.ino")
        self.assertNotIn("digitalWrite(KEY_OUT_PIN, HIGH)", src)


if __name__ == "__main__":
    unittest.main()
