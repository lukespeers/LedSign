# The sign's serial protocol

Everything here was worked out by recording what the sign's own Windows software,
**LED Config_P5** ("MiniLedDisplay" v4.0.0.1), sends over USB, changing one setting
at a time, and checking each finding on the sign. `tests/recordings.jsonl` holds
those recordings, and `ledsign.py` rebuilds every one of them byte for byte
(`python -m unittest discover tests`).

## Is your sign this one?

- A red LED sign 16 LEDs high and 96 wide, with a mini-USB socket, a DC jack, an
  on/off switch and two buttons on the side.
- It came with **LED Config_P5** (or "MiniLedDisplay") on a small CD.
- Plugged in, it shows up as a **Prolific PL2303** USB-to-serial port
  (USB VID `067B`, PID `2303`), and gets a COM port number.

Similar signs with other software may use the same protocol with a different
height or width. If yours doesn't respond, see [Recording your own sign's
software](#recording-your-own-signs-software).

## Serial settings

9600 baud, 8 data bits, no parity, 1 stop bit, with **RTS and DTR on**. The
software clears both buffers before each packet and waits about 110 ms between
packets. The sign sends no reply.

## Packets

Every packet has the same shape:

```
[command] [payload length] [payload ...] [checksum]
```

The checksum is the sum of every earlier byte in the packet (command and length
included), modulo 256. A send is these packets, in this order:

| Cmd | Payload | Meaning |
|---|---|---|
| `01` | `01 55 AA 5A A5` | Hello |
| `02` | 8 bytes, one per slot | Each slot's mode, bits `B TTT F AAA` (below) |
| `03` | 8 × 2 bytes, big-endian | Each slot's width **in bytes** (8 columns each); `0` = empty slot |
| `04` | `[chunk no.]` + up to 32 bytes | The bitmap, 32 bytes per packet, the last one shorter; chunks numbered from 0 |
| `05` | `10 BB 00` | `10` = 16 rows; `BB` = brightness, 1 (dim) to 5 (bright), default 3 |
| `06` | 8 bytes, one per slot | The software's "Insert" (clock, date or logo). This sign ignores it, even from the original software |
| `07` | `00 00` | Not known; always zero |
| `09` | `YY YY MM DD hh mm ss` | The PC's clock, each byte two BCD digits (`20 26 12 16` = 2026-12-16) |

The software's **Timing** button sends only packet `09`.

### Slot mode byte (packet 02)

| Bits | Mask | Meaning |
|---|---|---|
| `B` | `80` | Border round the message |
| `TTT` | `70` | Time − 1: Time 1 (fastest) is `0`, Time 8 (slowest) is `7` |
| `F` | `08` | Flash |
| `AAA` | `07` | Action: 0 Move left, 1 Move right, 2 Move up, 3 Move down, 4 Motionless, 5 Reserved, 6 Snow, 7 Divide |

Empty slots send `00`.

### Bitmap (packets 04)

- Row by row, top to bottom, 16 rows.
- Each row holds **every slot side by side**: slot 1's bytes, then slot 2's, and
  so on, using the widths from packet `03`.
- The leftmost pixel is the **most significant bit**.
- A **0 bit is a lit LED**, 1 is dark.
- The software won't send more than 8192 bitmap bytes in all (`BUFFER_LIMIT` in
  its `Settings.ini`), which is 512 bytes per row: about 4,000 columns across all
  slots.

### Example

One 8-column slot showing a short vertical bar, Motionless, Time 1, brightness 3,
clock 2026-12-16 09:30:00:

```
01 05 01 55 AA 5A A5 05
02 08 04 00 00 00 00 00 00 00 0E
03 10 00 01 00 00 00 00 00 00 00 00 00 00 00 00 00 00 14
04 11 00 FF FF FF FF E7 E7 E7 E7 E7 E7 E7 E7 FF FF FF FF 45
05 03 10 03 00 1B
06 08 00 00 00 00 00 00 00 00 0E
07 02 00 00 09
09 07 20 26 12 16 09 30 00 B7
```

`E7` is `11100111`: the two middle columns lit in rows 4 to 11.

## How the sign behaves

- **Slots:** the sign holds 8 messages. Its own button picks one slot to show, or
  cycles through all of them, skipping empty slots. Every send replaces all 8
  slots.
- **Rotate and brightness** apply to the whole sign. The software's Rotate menu
  sends nothing new: it only redraws the bitmap.
  - 180°: the whole picture upside down. The sign still scrolls the same way, so
    to read correctly when hung upside down, Move left and Move right swap (as do
    up and down).
  - 90°: each letter turned clockwise in its own cell, letters in reverse order,
    for a sign standing on its end. 270° is the mirror of that.
- **Scrolling speed**, timed on the sign for a 126-column message crossing the
  96-column screen (222 columns of travel): about **2.3 s at Time 1** (≈10 ms per
  column) and **11.7 s at Time 8** (≈53 ms per column). Times 2–7 haven't been
  timed.
- **Motionless** messages wider than 96 columns are shown a screen (96 columns) at
  a time, one part after another.
- **Insert** (clock, date, logo) does nothing on this sign, presumably because it
  has no clock chip.

## Not worked out yet

- Packet `05`'s last byte and packet `07`: always zero so far.
- How the Snow, Divide, Move up and Move down effects time their steps.
- Uploading a logo for the Insert column.

## Recording your own sign's software

If your sign doesn't respond to this protocol but you have its Windows software,
you can see exactly what that software sends:

```powershell
pip install frida
python tools/record_serial.py "C:\path\to\YourSignSoftware.exe" recording.jsonl
```

Send a message from the software, close it, and look at the `write` events in
`recording.jsonl`. For this sign's software, `tools/decode_log.py recording.jsonl`
prints each send's settings and bitmap and says whether `ledsign.py` would have
sent the same bytes. Change one setting per send, and the difference between two
recordings shows what that setting does.
