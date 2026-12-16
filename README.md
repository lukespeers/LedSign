# LedSign

Send messages to a cheap USB LED scrolling sign from your PC, without the mini CD
it came with: a web page, a small HTTP API for scripts, a command-line tool and a
Python library.

These signs are red, 16 LEDs high and 96 wide, and come with Windows software
called **LED Config_P5** ("MiniLedDisplay"). If you've lost the CD, can't read it,
or want the sign to show something from your own scripts, this replaces it. The
sign's protocol was decoded by recording that software over USB; it's written up
in [PROTOCOL.md](PROTOCOL.md).

## Will it work with my sign?

Probably, if:

- it's a red LED sign 16 dots high, with a mini-USB socket, a DC jack, an on/off
  switch and two buttons on the side, and
- when you plug it in and switch it on, Device Manager shows a **Prolific
  USB-to-Serial** port (USB ID `067B:2303`) under *Ports (COM & LPT)*.

If Windows shows the port with a warning icon, it needs Prolific's PL2303 driver
(Windows Update usually installs it). Signs from the same family may differ in
size; if yours doesn't respond, [PROTOCOL.md](PROTOCOL.md) explains how to record
what your sign's own software sends.

Needs Python 3.10 or later; developed on Windows 11. The service uses Windows for
its fonts and its start-at-login task. The library and command line should also
work on Linux or macOS with a font file given to `--font`, but that hasn't been
tried.

## Quick start

```powershell
git clone https://github.com/lukespeers/LedSign.git
cd LedSign
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python ledsign.py "Hello"
```

With the sign switched on, "Hello" should scroll across it. The port is found
automatically; use `--port COM5` if you have more than one Prolific adapter.

To keep the web page and API running whenever you log in:

```powershell
.\install-startup.ps1
```

This adds a Windows scheduled task called "LED Sign" and starts it. To remove it
later, run `Unregister-ScheduledTask "LED Sign"`.

## Web page

Open **http://127.0.0.1:8765**. You can:

- edit each of the sign's **8 message slots**: text, font, size, action (scroll
  left/right/up/down, motionless, snow, divide), speed, flash and border;
- see a **preview** that scrolls at the sign's real speed;
- set **brightness** and **rotate** (for a sign mounted upside down or on its end)
  for the whole sign;
- resend recent messages with one click.

The sign's own button chooses which slot to show, or cycles through every slot
that has a message.

## API

Plain text goes to slot 1:

```powershell
curl.exe -d "Back in 5 minutes" http://127.0.0.1:8765/api/send
```

Or send JSON for more control:

```powershell
curl.exe -H "Content-Type: application/json" -d '{\"slot\": 2, \"text\": \"Meeting\", \"action\": 4, \"flash\": true}' http://127.0.0.1:8765/api/send
```

| Endpoint | Body | Does |
|---|---|---|
| `GET /api/status` | | Whether the sign is connected, and what each slot holds |
| `POST /api/send` | `slot` (1–8), `text`, `font`, `size`, `speed` (1 fast – 8 slow), `action` (0–7), `flash`, `border` | Sets one slot and keeps the others |
| `POST /api/clear` | `slot` | Empties a slot |
| `POST /api/sign` | `brightness` (1–5), `rotate` (0, 90, 180, 270) | Changes the whole sign |
| `POST /api/preview` | as for send | Returns the bitmap without sending |

Actions are 0 Move left, 1 Move right, 2 Move up, 3 Move down, 4 Motionless,
5 Reserved, 6 Snow, 7 Divide. The full details are at the top of `server.py`.

The service listens only on this PC. Run `server.py --host 0.0.0.0` to reach it
from other devices on your network; it has no password, so only do that on a
network you trust.

## Command line

```powershell
.venv\Scripts\python ledsign.py "Hello"
.venv\Scripts\python ledsign.py --preview "Check the bitmap first"
.venv\Scripts\python ledsign.py --font consola.ttf --size 14 "Another font"
.venv\Scripts\python ledsign.py --image logo.bmp
.venv\Scripts\python ledsign.py --action 6 --speed 3 "Snowing"   # --help lists the actions
.venv\Scripts\python ledsign.py --flash --border --brightness 5 "Look here"
.venv\Scripts\python ledsign.py --rotate 180 "For a sign hung upside down"
```

The command line sets slot 1 and empties the others. Images must be 16 pixels
high; white pixels light up.

## From Python

```python
import ledsign

ledsign.send(ledsign.build(ledsign.render("Hello")))          # slot 1 only
ledsign.send(ledsign.build_slots([
    ledsign.Slot(ledsign.render("One"), action=4),
    ledsign.Slot(ledsign.render("Two"), flash=True),
]))
```

## Example: the weather

`examples/weather.py` puts a one-line forecast on the sign, such as
`Now -3° light snow · Today -1°/-8° · snow 70%` (tomorrow's high and low after
6 pm). It uses [Open-Meteo](https://open-meteo.com), which is free and needs no
account or key. By default it goes in slot 1 and every other slot is emptied, so
the sign shows only the weather.

```powershell
.venv\Scripts\python examples\weather.py "Toronto" --dry-run   # just print it
.venv\Scripts\python examples\weather.py "Toronto"             # send it
.\examples\install-weather.ps1 "Toronto"                        # every 15 minutes
```

Add a province, state or country code if the name is ambiguous
(`"London, GB"`). `install-weather.ps1` takes `-Slot 3 -KeepOthers` to share the
sign with other messages, `-Minutes 30`, and `-Fahrenheit`. It logs to
`weather.log`; remove it with
`Unregister-ScheduledTask "LED Sign weather" -Confirm:$false`.

## Good to know

- **Every send replaces all 8 slots.** The service remembers them in `state.json`,
  so a message sent from the original software is overwritten by the next send
  from here.
- **Motionless messages wider than the sign** (96 dots) are shown a screenful at a
  time.
- **The clock and date "Insert" options** in the original software do nothing on
  this sign, so they're left out here.
- **Only one program can use the COM port at a time.** Close the original software
  before sending from here.

## Files

| File | |
|---|---|
| `ledsign.py` | Protocol, text rendering, sending, command line |
| `server.py` | Web service and API |
| `static/index.html` | The web page |
| `install-startup.ps1` | Runs the service at login |
| `PROTOCOL.md` | The sign's protocol, in full |
| `tools/record_serial.py` | Records what any Windows program sends to a COM port |
| `tools/decode_log.py` | Decodes a recording of the sign's software |
| `examples/weather.py` | The weather example, and `install-weather.ps1` to schedule it |
| `tests/` | Rebuilds every recorded send and checks it's byte-identical |

Run the tests with `python -m unittest discover tests`.

## License

MIT; see [LICENSE](LICENSE). Not affiliated with the sign's maker, and the
original software isn't included.
