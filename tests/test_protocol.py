"""Check that ledsign.py still builds exactly what the original software sent.

tests/recordings.jsonl holds every send recorded from the sign's own "LED Config"
software while its settings were worked out (see PROTOCOL.md). Each one is decoded
into slots and settings, rebuilt with ledsign.build_slots, and compared byte for byte.

    python -m unittest discover tests
"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import decode_log  # noqa: E402
import ledsign  # noqa: E402


def recordings():
    for line in open(ROOT / "tests" / "recordings.jsonl", encoding="utf-8"):
        r = json.loads(line)
        yield r, [bytes.fromhex(p) for p in r["packets"]]


class RecordedSends(unittest.TestCase):
    def test_rebuilds_every_recorded_send(self):
        checked = 0
        for r, pkts in recordings():
            if not any(p[0] == 0x04 for p in pkts):
                continue  # clock-only sends carry no message
            with self.subTest(send=r["send"], note=r["note"]):
                slots, brightness, now = decode_log.decode(pkts)
                self.assertEqual(ledsign.build_slots(slots, brightness, now=now), pkts)
                checked += 1
        self.assertGreater(checked, 10)

    def test_checksums(self):
        for r, pkts in recordings():
            for p in pkts:
                self.assertEqual(p[-1], sum(p[:-1]) & 0xFF, f"send {r['send']}: {p.hex()}")


class Encoding(unittest.TestCase):
    def test_lit_pixel_is_a_zero_bit_msb_first(self):
        from PIL import Image
        img = Image.new("1", (8, ledsign.HEIGHT))
        img.putpixel((0, 0), 1)                     # top-left LED on
        width, data = ledsign.encode(img)
        self.assertEqual(width, 1)
        self.assertEqual(data[0], 0x7F)
        self.assertTrue(all(b == 0xFF for b in data[1:]))

    def test_packet_checksum(self):
        self.assertEqual(ledsign.packet(0x01, bytes([0x01, 0x55, 0xAA, 0x5A, 0xA5])).hex(),
                         "010501" + "55aa5aa5" + "05")


if __name__ == "__main__":
    unittest.main()
