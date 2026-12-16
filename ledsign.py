"""Send messages to the red 16-pixel-high LED scrolling sign.

The sign's own software is "LED Config_P5". The sign shows up on Windows as a
Prolific PL2303 USB-to-serial port (COM3 here). The protocol below was recorded
from that software sending to the sign.

Serial: 9600 baud, 8N1, DTR and RTS on. Every packet is

    [command] [payload length] [payload ...] [checksum]

where the checksum is the sum of all earlier bytes of the packet, mod 256.
The software sends these packets in this order, about 110 ms apart:

    01  01 55 AA 5A A5              hello
    02  8 bytes                     one per message slot, bits: B TTT F AAA
                                    B border (80), TTT time - 1, F flash (08), AAA action
    03  8 x 16-bit big-endian       width of each message slot, in bytes (8 px each);
                                    0 = empty, which the sign's 1-8 cycle skips
    04  [chunk no.] [32 bytes]      the bitmap, 32 bytes at a time, last chunk shorter
    05  10 BB 00                    10 = 16 rows high; BB brightness 1 (dim) to 5 (bright)
    06  8 bytes                     one per message slot: the software's Insert (INSERTS);
                                    this sign ignores it, so the tool always sends 0
    07  00 00                       not known yet
    09  YY YY MM DD hh mm ss        the PC's clock, each byte two BCD digits

The software's Rotate menu sends nothing extra; it only changes the bitmap.
At 180 degrees the message is drawn upside down. At 90 each letter is turned 90
degrees clockwise in its own cell and the letters run in reverse order, for a
sign standing on its end; 270 is the mirror of that (checked on the sign).

The bitmap is row by row, top to bottom. Each row holds every slot side by side:
slot 1's <width> bytes, then slot 2's, and so on. The leftmost pixel is in the top
bit, and a 0 bit is a lit LED. Rotate and brightness apply to all slots.
"""

import argparse
import datetime
import sys
import time
from dataclasses import dataclass

import serial
from PIL import Image, ImageDraw, ImageFont

HEIGHT = 16
SLOTS = 8
CHUNK = 32
MAX_BITMAP = 8192          # BUFFER_LIMIT in the software's Settings.ini
PACKET_GAP = 0.11          # seconds between packets, as the software does

# The software's Action list, in order: the low 4 bits of a slot's packet 02 byte.
ACTIONS = ["Move left", "Move right", "Move up", "Move down",
           "Motionless", "Reserved", "Snow", "Divide"]

# The software's Insert list, in order: a slot's packet 06 byte (1 confirmed by a
# recording, the rest assumed). Signs with a clock chip draw these themselves;
# this one shows nothing, even when the original software sends them. The list
# goes on with Left/Right/Middle LOGO (13-15), which need a logo upload first.
INSERTS = ["Nothing",
           "Time HH:MM:SS on the left", "Time HH:MM:SS on the right", "Time HH:MM:SS in the middle",
           "Time HH:MM on the left", "Time HH:MM on the right", "Time HH:MM in the middle",
           "Date YYYY-MM-DD on the left", "Date YYYY-MM-DD on the right", "Date YYYY-MM-DD in the middle",
           "Date DD-MM-YYYY on the left", "Date DD-MM-YYYY on the right", "Date DD-MM-YYYY in the middle"]


def packet(cmd: int, payload: bytes) -> bytes:
    body = bytes([cmd, len(payload)]) + payload
    return body + bytes([sum(body) & 0xFF])


def bcd(n: int) -> int:
    return (n // 10) << 4 | (n % 10)


ROTATIONS = (0, 90, 180, 270)


def render(text: str, font: str = "arialbd.ttf", size: int = 13, rotate: int = 0) -> Image.Image:
    """Draw text as a 1-bit image, 16 rows high, as narrow as the text.

    rotate is the software's Rotate menu: 0, 90, 180 or 270 degrees.
    """
    if rotate not in ROTATIONS:
        raise ValueError(f"rotate must be one of {ROTATIONS}")
    if rotate in (90, 270):
        return render_stacked(text, font, size, clockwise=rotate == 90)
    f = ImageFont.truetype(font, size)
    left, top, right, bottom = f.getbbox(text)
    width = max(1, right - left) + 2             # 1 px margin each side
    img = Image.new("1", (width, HEIGHT), 0)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"                          # no anti-aliasing
    # centre the text's ink vertically in the 16 rows
    y = (HEIGHT - (bottom - top)) // 2 - top
    draw.text((1 - left, y), text, font=f, fill=1)
    return img.rotate(180) if rotate == 180 else img


def render_stacked(text: str, font: str, size: int, clockwise: bool) -> Image.Image:
    """Each letter turned a quarter turn in its own cell, for a sign on its end.

    Clockwise (the software's Rotate 90) runs the letters in reverse order, so they
    read top to bottom when the sign's left end is at the bottom.
    """
    f = ImageFont.truetype(font, size)
    ascent, descent = f.getmetrics()
    line = ascent + descent                      # a letter's height becomes its cell width
    pitch = line + 2
    chars = [c for c in text if c != "\n"] or [" "]
    if clockwise:
        chars.reverse()
    img = Image.new("1", (pitch * len(chars), HEIGHT), 0)
    for i, c in enumerate(chars):
        w = max(1, min(HEIGHT, round(f.getlength(c))))
        glyph = Image.new("1", (w, line), 0)
        draw = ImageDraw.Draw(glyph)
        draw.fontmode = "1"
        draw.text((0, 0), c, font=f, fill=1)
        glyph = glyph.rotate(-90 if clockwise else 90, expand=True)   # now line x w
        img.paste(glyph, (i * pitch + 1, (HEIGHT - w) // 2))
    return img


def encode(img: Image.Image) -> tuple[int, bytes]:
    """Return (width in bytes, bitmap bytes) for one slot, row by row."""
    img = img.convert("1")
    if img.height != HEIGHT:
        raise ValueError(f"image must be {HEIGHT} pixels high")
    wb = (img.width + 7) // 8
    px = img.load()
    out = bytearray()
    for y in range(HEIGHT):
        for xb in range(wb):
            byte = 0xFF
            for bit in range(8):
                x = xb * 8 + bit
                if x < img.width and px[x, y]:
                    byte &= ~(0x80 >> bit)
            out.append(byte)
    if len(out) > MAX_BITMAP:
        raise ValueError(f"message too long: {len(out)} bytes, the sign holds {MAX_BITMAP}")
    return wb, bytes(out)


@dataclass
class Slot:
    """One of the sign's 8 messages: a picture 16 rows high and how to show it."""
    img: Image.Image
    speed: int = 1             # the software's "Time": 1 (fastest) to 8 (slowest)
    action: int = 0            # indexes ACTIONS
    flash: bool = False
    border: bool = False
    insert: int = 0            # indexes INSERTS; this sign ignores it

    def mode(self, swap_directions: bool = False) -> int:
        if not 1 <= self.speed <= 8:
            raise ValueError("speed must be 1 to 8")
        if not 0 <= self.action < len(ACTIONS):
            raise ValueError(f"action must be 0 to {len(ACTIONS) - 1}")
        if not 0 <= self.insert < len(INSERTS):
            raise ValueError(f"insert must be 0 to {len(INSERTS) - 1}")
        action = self.action
        if swap_directions:
            action = {0: 1, 1: 0, 2: 3, 3: 2}.get(action, action)
        return ((0x80 if self.border else 0) | (self.speed - 1) << 4
                | (0x08 if self.flash else 0) | action)


def build_slots(slots: list[Slot | None], brightness: int = 3, swap_directions: bool = False,
                now: datetime.datetime | None = None) -> list[bytes]:
    """All the packets that set the sign's 8 message slots at once.

    slots has up to 8 entries; None (or a missing entry) is an empty slot, which the
    sign skips when it cycles through 1-8. The sign holds one bitmap: each row is
    slot 1's row, then slot 2's, and so on, every slot padded to whole bytes.
    brightness (1 dim to 5 bright) is for the whole sign. swap_directions swaps
    left/right and up/down movement, for messages drawn with rotate=180 on a sign
    mounted upside down.
    """
    if len(slots) > SLOTS:
        raise ValueError(f"the sign has {SLOTS} message slots")
    if not 1 <= brightness <= 5:
        raise ValueError("brightness must be 1 to 5")
    slots = list(slots) + [None] * (SLOTS - len(slots))
    widths, rows = [], []
    for slot in slots:
        if slot is None:
            widths.append(0)
            rows.append([b""] * HEIGHT)
            continue
        wb, bm = encode(slot.img)
        widths.append(wb)
        rows.append([bm[y * wb:(y + 1) * wb] for y in range(HEIGHT)])
    bitmap = b"".join(r[y] for y in range(HEIGHT) for r in rows)
    if not bitmap:
        raise ValueError("all 8 slots are empty")
    if len(bitmap) > MAX_BITMAP:
        raise ValueError(f"messages too long: {len(bitmap)} bytes, the sign holds {MAX_BITMAP}")
    modes = [s.mode(swap_directions) if s else 0 for s in slots]
    inserts = [s.insert if s else 0 for s in slots]
    now = now or datetime.datetime.now()
    pkts = [
        packet(0x01, bytes([0x01, 0x55, 0xAA, 0x5A, 0xA5])),
        packet(0x02, bytes(modes)),
        packet(0x03, b"".join(w.to_bytes(2, "big") for w in widths)),
    ]
    for i in range(0, len(bitmap), CHUNK):
        pkts.append(packet(0x04, bytes([i // CHUNK]) + bitmap[i:i + CHUNK]))
    pkts += [
        packet(0x05, bytes([HEIGHT, brightness, 0x00])),
        packet(0x06, bytes(inserts)),
        packet(0x07, bytes([0x00, 0x00])),
        packet(0x09, bytes([bcd(now.year // 100), bcd(now.year % 100), bcd(now.month),
                            bcd(now.day), bcd(now.hour), bcd(now.minute), bcd(now.second)])),
    ]
    return pkts


def build(img: Image.Image, speed: int = 1, action: int = 0, flash: bool = False,
          border: bool = False, insert: int = 0, brightness: int = 3,
          swap_directions: bool = False,
          now: datetime.datetime | None = None) -> list[bytes]:
    """The packets that put one message in slot 1 and empty the other 7."""
    return build_slots([Slot(img, speed, action, flash, border, insert)],
                       brightness, swap_directions, now)


def find_port() -> str:
    """The COM port of the sign's Prolific PL2303 chip (USB 067B:2303)."""
    from serial.tools import list_ports
    for p in list_ports.comports():
        if p.vid == 0x067B and p.pid == 0x2303:
            return p.device
    raise RuntimeError("the sign isn't connected: no Prolific USB-serial port found")


def send(pkts: list[bytes], port: str | None = None) -> str:
    """Send the packets; returns the COM port used."""
    port = port or find_port()
    with serial.Serial(port, 9600, bytesize=8, parity="N", stopbits=1, timeout=0.2) as s:
        s.rts = True
        s.dtr = True
        for p in pkts:
            s.reset_input_buffer()
            s.reset_output_buffer()
            s.write(p)
            s.flush()
            time.sleep(PACKET_GAP)
    return port


def preview(img: Image.Image) -> str:
    px = img.load()
    return "\n".join("".join("#" if px[x, y] else "." for x in range(img.width))
                     for y in range(img.height))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Send a message to the LED scrolling sign.")
    ap.add_argument("text", nargs="?", help="the message to show")
    ap.add_argument("--image", help="a picture to show instead, 16 pixels high (white = lit)")
    ap.add_argument("--port", help="COM port; found automatically if left out")
    ap.add_argument("--font", default="arialbd.ttf", help="a font file in C:\\Windows\\Fonts")
    ap.add_argument("--size", type=int, default=13, help="font size in pixels")
    ap.add_argument("--speed", type=int, default=1, help="1 (fastest) to 8 (slowest)")
    ap.add_argument("--action", type=int, default=0,
                    help="; ".join(f"{i} = {n}" for i, n in enumerate(ACTIONS)))
    ap.add_argument("--flash", action="store_true", help="flash the message")
    ap.add_argument("--border", action="store_true", help="draw a border around the message")
    ap.add_argument("--rotate", type=int, choices=ROTATIONS, default=0,
                    help="180 for a sign mounted upside down (also swaps left/right "
                         "movement); 90 or 270 for a sign standing on its end")
    ap.add_argument("--brightness", type=int, default=3, help="1 (dimmest) to 5 (brightest)")
    ap.add_argument("--insert", type=int, default=0, help=argparse.SUPPRESS)  # sign ignores it
    ap.add_argument("--preview", action="store_true", help="print the bitmap, don't send")
    a = ap.parse_args(argv)

    if a.image:
        if a.rotate in (90, 270):
            ap.error("--rotate 90 and 270 only work with text")
        img = Image.open(a.image).convert("1")
        if a.rotate == 180:
            img = img.rotate(180)
    elif a.text:
        img = render(a.text, a.font, a.size, a.rotate)
    else:
        ap.error("give a message, or --image")

    if a.preview:
        print(preview(img))
        return 0
    pkts = build(img, a.speed, a.action, a.flash, a.border, a.insert, a.brightness,
                 swap_directions=a.rotate == 180)
    port = send(pkts, a.port)
    print(f"sent {img.width} px wide message in {len(pkts)} packets to {port}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
