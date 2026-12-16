"""Make a recording of the LED sign software readable.

    python tools/decode_log.py recording.jsonl

For each time the software sent to the sign, prints the settings it chose for each
message slot, draws each slot's bitmap with # for a lit LED, and says whether
ledsign.py builds exactly the same bytes from those settings. A mismatch is the
sign that the software sent something this project doesn't know about yet.
"""

import argparse
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ledsign  # noqa: E402
from PIL import Image  # noqa: E402


def sends(log_path: str) -> list[list[bytes]]:
    """The packets of each send: everything written between opening and closing a port."""
    out, current = [], None
    for line in open(log_path, encoding="utf-8"):
        e = json.loads(line)
        if e["ev"] == "open":
            current = []
        elif e["ev"] == "write" and current is not None:
            current.append(bytes.fromhex(e["hex"]))
        elif e["ev"] == "close" and current is not None:
            if current:
                out.append(current)
            current = None
    return out


def bcd(b: int) -> int:
    return (b >> 4) * 10 + (b & 0xF)


def decode(pkts: list[bytes]):
    """Split one send back into slots, sign settings and clock time."""
    by_cmd = {}
    for p in pkts:
        by_cmd.setdefault(p[0], []).append(p)
    widths = [int.from_bytes(by_cmd[0x03][0][2 + 2 * i:4 + 2 * i], "big") for i in range(ledsign.SLOTS)]
    bitmap = b"".join(p[3:-1] for p in by_cmd.get(0x04, []))
    modes = by_cmd[0x02][0][2:2 + ledsign.SLOTS]
    inserts = by_cmd[0x06][0][2:2 + ledsign.SLOTS]
    brightness = by_cmd[0x05][0][3]
    c = by_cmd[0x09][0][2:9]
    now = datetime.datetime(bcd(c[0]) * 100 + bcd(c[1]), bcd(c[2]), bcd(c[3]),
                            bcd(c[4]), bcd(c[5]), bcd(c[6]))
    total = sum(widths)
    slots, x0 = [], 0
    for i, wb in enumerate(widths):
        if not wb:
            slots.append(None)
            continue
        img = Image.new("1", (wb * 8, ledsign.HEIGHT))
        for y in range(ledsign.HEIGHT):
            for x in range(wb * 8):
                col = x0 * 8 + x
                lit = not (bitmap[y * total + col // 8] >> (7 - col % 8)) & 1
                img.putpixel((x, y), 1 if lit else 0)
        m = modes[i]
        slots.append(ledsign.Slot(img, speed=((m >> 4) & 7) + 1, action=m & 7,
                                  flash=bool(m & 0x08), border=bool(m & 0x80), insert=inserts[i]))
        x0 += wb
    return slots, brightness, now


def main() -> int:
    ap = argparse.ArgumentParser(description="Decode a recording of the LED sign software.")
    ap.add_argument("log")
    a = ap.parse_args()
    found = sends(a.log)
    if not found:
        print("no sends in this recording")
        return 1
    for n, pkts in enumerate(found, 1):
        if not any(p[0] == 0x04 for p in pkts):
            print(f"send {n}: {' '.join(p.hex() for p in pkts)} (not a message send)\n")
            continue
        slots, brightness, now = decode(pkts)
        same = ledsign.build_slots(slots, brightness, now=now) == pkts
        print(f"send {n}: brightness {brightness}, clock {now:%Y-%m-%d %H:%M:%S}, "
              f"{'matches ledsign.py' if same else 'DIFFERS from what ledsign.py builds'}")
        for i, s in enumerate(slots, 1):
            if s is None:
                continue
            print(f"  slot {i}: {s.img.width} px, time {s.speed}, {ledsign.ACTIONS[s.action]}"
                  f"{', flash' if s.flash else ''}{', border' if s.border else ''}"
                  f"{f', insert {s.insert}' if s.insert else ''}")
            for row in ledsign.preview(s.img).splitlines():
                print("    " + row)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
