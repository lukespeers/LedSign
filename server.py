"""A small web service that keeps the LED sign updated.

The sign holds 8 message slots; its buttons pick one to show, or cycle through
all the slots that aren't empty. Every send rewrites all 8, so the service keeps
them in state.json and changes one at a time.

    GET  /                the web page
    GET  /api/status      is the sign connected, the 8 slots, sign settings, recent messages
    POST /api/preview     {"text", "font", "size", "rotate"} -> the bitmap, for the preview
    POST /api/send        {"slot", "text", "font", "size", "speed", "action", "flash",
                           "border", "brightness", "rotate"}
                          -> puts the message in a slot (default 1) and updates the sign
    POST /api/clear       {"slot"} -> empties a slot and updates the sign
    POST /api/sign        {"brightness", "rotate"} -> changes sign settings and updates it

speed is 1 (fastest) to 8 (slowest); action indexes ledsign.ACTIONS. brightness
(1 to 5) and rotate (0, 90, 180, 270) are for the whole sign; when /api/send leaves
them out, the current settings stay.

/api/send also takes plain text, for slot 1, so scripts can do:

    curl -d "Back in 5 minutes" http://127.0.0.1:8765/api/send

Listens on 127.0.0.1 only unless --host says otherwise.
"""

import argparse
import datetime
import json
import logging
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import ledsign

HERE = Path(__file__).resolve().parent
STATE_FILE = HERE / "state.json"
PAGE = HERE / "static" / "index.html"
FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
FONT_CHOICES = {
    "arialbd.ttf": "Arial Bold",
    "arial.ttf": "Arial",
    "verdanab.ttf": "Verdana Bold",
    "verdana.ttf": "Verdana",
    "tahomabd.ttf": "Tahoma Bold",
    "tahoma.ttf": "Tahoma",
    "consolab.ttf": "Consolas Bold",
    "consola.ttf": "Consolas",
    "segoeuib.ttf": "Segoe UI Bold",
    "segoeui.ttf": "Segoe UI",
}
FONTS = {f: name for f, name in FONT_CHOICES.items() if (FONT_DIR / f).exists()}
DEFAULT_FONT = next(iter(FONTS), "arialbd.ttf")
MAX_TEXT = 500
HISTORY = 20

log = logging.getLogger("ledsign")
send_lock = threading.Lock()


MESSAGE_KEYS = ("text", "font", "size", "speed", "action", "flash", "border")


def load_state() -> dict:
    try:
        st = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    if "slots" not in st:                    # state from before slots: last send -> slot 1
        last = st.get("last") or {}
        st["slots"] = [{k: last[k] for k in MESSAGE_KEYS if k in last} if last else None]
        st["sign"] = {"brightness": last.get("brightness", 3),
                      "rotate": 180 if last.get("upside_down") else last.get("rotate", 0)}
    st["slots"] = (st["slots"] + [None] * ledsign.SLOTS)[:ledsign.SLOTS]
    st.setdefault("sign", {"brightness": 3, "rotate": 0})
    st.setdefault("history", [])
    st.pop("last", None)
    return st


def save_state(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


state = load_state()


class BadRequest(Exception):
    pass


def int_field(body: dict, key: str, default: int, lo: int, hi: int) -> int:
    try:
        v = int(body.get(key) if body.get(key) not in (None, "") else default)
    except (TypeError, ValueError):
        raise BadRequest(f"{key} must be a number")
    if not lo <= v <= hi:
        raise BadRequest(f"{key} must be between {lo} and {hi}")
    return v


def parse_message(body: dict) -> dict:
    text = str(body.get("text", "")).strip()
    if not text:
        raise BadRequest("the message is empty")
    if len(text) > MAX_TEXT:
        raise BadRequest(f"the message is longer than {MAX_TEXT} characters")
    font = body.get("font") or DEFAULT_FONT
    if font not in FONTS:
        raise BadRequest("unknown font")
    return {
        "text": text,
        "font": font,
        "size": int_field(body, "size", 13, 6, 20),
        "speed": int_field(body, "speed", 4, 1, 8),
        "action": int_field(body, "action", 0, 0, len(ledsign.ACTIONS) - 1),
        "flash": bool(body.get("flash")),
        "border": bool(body.get("border")),
    }


def parse_slot(body: dict) -> int:
    """1-8 in the API, 0-7 inside."""
    return int_field(body, "slot", 1, 1, ledsign.SLOTS) - 1


def parse_sign(body: dict, current: dict) -> dict:
    """Sign-wide settings from the request; anything left out keeps its current value."""
    sign = dict(current)
    if body.get("brightness") not in (None, ""):
        sign["brightness"] = int_field(body, "brightness", 3, 1, 5)
    if body.get("rotate") not in (None, ""):
        rotate = int_field(body, "rotate", 0, 0, 270)
        if rotate not in ledsign.ROTATIONS:
            raise BadRequest("rotate must be 0, 90, 180 or 270")
        sign["rotate"] = rotate
    return sign


def render(text: str, font: str, size: int, rotate: int = 0):
    return ledsign.render(text, str(FONT_DIR / font), size, rotate)


def update_sign(slots: list, sign: dict) -> str:
    """Send all 8 slots; returns the COM port. Raises before sending if they don't fit."""
    built = [ledsign.Slot(render(m["text"], m["font"], m["size"], sign["rotate"]),
                          m["speed"], m["action"], m["flash"], m["border"]) if m else None
             for m in slots]
    pkts = ledsign.build_slots(built, sign["brightness"], swap_directions=sign["rotate"] == 180)
    return ledsign.send(pkts)


def sign_port() -> str | None:
    try:
        return ledsign.find_port()
    except RuntimeError:
        return None


class Handler(BaseHTTPRequestHandler):
    server_version = "LedSign/1.0"

    def log_message(self, fmt, *args):
        log.info("%s %s", self.address_string(), fmt % args)

    def reply(self, code: int, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def read_body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 64 * 1024:
            raise BadRequest("request too large")
        raw = self.rfile.read(n).decode("utf-8", errors="replace")
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype == "application/json":
            try:
                body = json.loads(raw or "{}")
            except ValueError:
                raise BadRequest("not valid JSON")
            if not isinstance(body, dict):
                raise BadRequest("expected a JSON object")
            return body
        return {"text": raw}                 # plain text, or curl's default form type

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/status":
            self.reply(200, {
                "port": sign_port(),
                "slots": state["slots"],
                "sign": state["sign"],
                "history": state["history"],
                "fonts": FONTS,
                "actions": ledsign.ACTIONS,
                "default_font": DEFAULT_FONT,
            })
        else:
            self.reply(404, {"error": "not found"})

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            if path == "/api/preview":
                body = self.read_body()
                m = parse_message(body)
                rotate = parse_sign(body, state["sign"])["rotate"]
                img = render(m["text"], m["font"], m["size"], rotate)
                ledsign.encode(img)              # raises if too long for the sign
                px = img.load()
                rows = ["".join("1" if px[x, y] else "0" for x in range(img.width))
                        for y in range(img.height)]
                self.reply(200, {"width": img.width, "height": img.height, "rows": rows})
            elif path in ("/api/send", "/api/clear", "/api/sign"):
                body = self.read_body()
                with send_lock:
                    slots = list(state["slots"])
                    sign = parse_sign(body, state["sign"])
                    entry = None
                    if path == "/api/send":
                        i = parse_slot(body)
                        entry = parse_message(body)
                        slots[i] = entry
                    elif path == "/api/clear":
                        i = parse_slot(body)
                        slots[i] = None
                        if not any(slots):
                            raise BadRequest("that's the only message; the sign needs at least one")
                    port = update_sign(slots, sign)          # state changes only if this works
                    state["slots"], state["sign"] = slots, sign
                    if entry:
                        entry = dict(entry, sent_at=datetime.datetime.now().isoformat(timespec="seconds"))
                        # one entry per text: the latest settings win
                        hist = [h for h in state["history"] if h.get("text") != entry["text"]]
                        state["history"] = ([entry] + hist)[:HISTORY]
                    save_state(state)
                log.info("%s %s -> %s", path, entry["text"] if entry else body, port)
                self.reply(200, {"ok": True, "port": port, "slots": state["slots"], "sign": state["sign"]})
            else:
                self.reply(404, {"error": "not found"})
        except BadRequest as e:
            self.reply(400, {"error": str(e)})
        except ValueError as e:                  # messages too long for the sign's memory
            self.reply(400, {"error": str(e)})
        except RuntimeError as e:                # sign not connected
            self.reply(503, {"error": str(e)})
        except Exception as e:                   # serial errors and the like
            log.exception("send failed")
            self.reply(500, {"error": f"couldn't reach the sign: {e}"})


def main() -> None:
    ap = argparse.ArgumentParser(description="Web service for the LED sign.")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(HERE / "server.log", encoding="utf-8")],
    )
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    log.info("listening on http://%s:%d", a.host, a.port)
    srv.serve_forever()


if __name__ == "__main__":
    main()
