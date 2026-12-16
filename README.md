# LED scrolling sign

Sends text or pictures to the red 16-pixel-high LED scrolling sign (sold with
"LED Config_P5" software on a mini CD). The sign shows up as a Prolific USB-serial
port, COM3 on this PC. The full protocol is described at the top of
`ledsign.py`.

## Setup

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.\install-startup.ps1
```

`install-startup.ps1` adds a Windows scheduled task, "LED Sign", that runs the
web service whenever you log in, and starts it now.

## Web page and API

Open http://127.0.0.1:8765 to edit the sign's 8 message slots, preview each one
as the sign will show it, and send it. The sign's own buttons pick which slot to
show, or cycle through every slot that has a message. Rotate and brightness apply
to the whole sign. Recent messages can be sent again with one click.

Every send rewrites all 8 slots, so the service keeps them in `state.json`; a
message sent from the original LED Config software is replaced by the service's
slots on the next send.

Scripts can send plain text, which goes in slot 1:

```powershell
curl.exe -d "Back in 5 minutes" http://127.0.0.1:8765/api/send
```

or JSON with `Content-Type: application/json`, for example
`{"slot": 3, "text": "...", "action": 4, "flash": true}`. `POST /api/clear` with
`{"slot": 3}` empties a slot, and `POST /api/sign` with `{"brightness": 5}` or
`{"rotate": 180}` changes the whole sign. `GET /api/status` says whether the sign
is connected and what each slot holds. The full list of fields is at the top of
`server.py`. The service writes `server.log` and keeps
recent messages in `state.json`. It only listens on this PC (127.0.0.1); run
`server.py --host 0.0.0.0` to reach it from other devices on your network.

## Command line

```powershell
.venv\Scripts\python ledsign.py "Hello from Claude"
.venv\Scripts\python ledsign.py --preview "Check the bitmap first"
.venv\Scripts\python ledsign.py --font consola.ttf --size 14 "Another font"
.venv\Scripts\python ledsign.py --image logo.bmp
.venv\Scripts\python ledsign.py --action 6 --speed 3 "Snowing"   # --help lists the actions
.venv\Scripts\python ledsign.py --flash --border "Look here"
.venv\Scripts\python ledsign.py --rotate 180 "For a sign hung upside down"
```

From Python:

```python
import ledsign
ledsign.send(ledsign.build(ledsign.render("Hello")))          # slot 1 only
ledsign.send(ledsign.build_slots([
    ledsign.Slot(ledsign.render("One"), action=4),
    ledsign.Slot(ledsign.render("Two"), flash=True),
]))
```

The command line sets slot 1 and empties the others.

## Not worked out yet

These only matter for things the original software can set. To find out what
they do, record the original software again with one setting changed:

- packet 05 byte 3, and packet 07 (always 0 so far)
- the Insert column (packet 06: clock, date, logo): this sign shows nothing for it, even from
  the original software
