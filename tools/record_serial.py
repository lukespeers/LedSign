"""Record every byte a Windows program sends to a serial (COM) port.

This is how the sign's protocol was worked out: run the sign's original software
under this recorder, send a message from it, and read the log. It works for any
program that talks to a COM port, so it's also the place to start if your sign
speaks a slightly different protocol.

    pip install frida
    python tools/record_serial.py "C:\\path\\to\\LED Config_P5.exe" recording.jsonl

Use the program as usual (pick the COM port, send a message), then close it.
Each line of the log is one JSON event:

    open    the program opened a port ("path": "\\\\.\\COM3")
    dcb     port settings: baud, byte size, parity (0 = none), stop bits (0 = 1 bit)
    escape  a control line change (3 = RTS on, 5 = DTR on)
    purge   buffers cleared
    write   bytes sent, as hex in "hex"
    read    bytes received, as hex in "hex"
    close   the port was closed

tools/decode_log.py turns a recording of the LED sign software into something readable.
The recorder hooks Windows' file and serial functions inside the program with Frida
(https://frida.re); it doesn't need drivers or admin rights, and it changes nothing the
program sends. Only record software you trust enough to run anyway.
"""

import argparse
import json
import os
import sys
import time

import frida

HOOKS = r"""
const kb = Process.getModuleByName('kernelbase.dll');
const ports = {};
const isPort = p => /COM\d|^\\\\\.\\/i.test(p || '');
function hook(name, callbacks) {
  try { Interceptor.attach(kb.getExportByName(name), callbacks); }
  catch (e) { send({ev: 'hookfail', name, err: '' + e}); }
}
function opened(path, handle) {
  if (isPort(path)) { ports[handle] = path; send({ev: 'open', path, h: handle}); }
}
hook('CreateFileW', { onEnter(a) { this.p = a[0].readUtf16String(); },
                      onLeave(r) { opened(this.p, r.toString()); } });
hook('CreateFileA', { onEnter(a) { this.p = a[0].readAnsiString(); },
                      onLeave(r) { opened(this.p, r.toString()); } });
hook('SetCommState', { onEnter(a) {
  const d = a[1];   // DCB
  send({ev: 'dcb', h: a[0].toString(), baud: d.add(4).readU32(), flags: d.add(8).readU32(),
        bytesize: d.add(18).readU8(), parity: d.add(19).readU8(), stop: d.add(20).readU8()});
}});
hook('EscapeCommFunction', { onEnter(a) { send({ev: 'escape', h: a[0].toString(), fn: a[1].toInt32()}); } });
hook('PurgeComm', { onEnter(a) { send({ev: 'purge', h: a[0].toString(), fl: a[1].toInt32()}); } });
hook('CloseHandle', { onEnter(a) {
  const k = a[0].toString();
  if (ports[k]) { send({ev: 'close', h: k}); delete ports[k]; }
}});
hook('WriteFile', { onEnter(a) {
  const k = a[0].toString();
  if (!ports[k]) return;
  const n = a[2].toInt32();
  send({ev: 'write', h: k, n}, a[1].readByteArray(n));
}});
hook('ReadFile', {
  onEnter(a) { this.k = a[0].toString(); this.buf = a[1]; this.np = a[3]; },
  onLeave(r) {
    if (!ports[this.k] || this.np.isNull()) return;
    const n = this.np.readU32();
    if (n > 0) send({ev: 'read', h: this.k, n}, this.buf.readByteArray(n));
  }
});
send({ev: 'ready'});
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="Record what a program sends to COM ports.")
    ap.add_argument("program", help="the .exe to start and record")
    ap.add_argument("log", help="file to append events to, one JSON object per line")
    a = ap.parse_args()

    exe = os.path.abspath(a.program)
    out = open(a.log, "a", buffering=1, encoding="utf-8")
    t0 = time.time()

    def on_message(msg, data):
        if msg["type"] == "send":
            event = msg["payload"]
            event["t"] = round(time.time() - t0, 3)
            if data is not None:
                event["hex"] = data.hex()
            out.write(json.dumps(event) + "\n")
            if event["ev"] in ("open", "close"):
                print(event["ev"], event.get("path", ""), flush=True)
        else:
            out.write(json.dumps({"ev": "error", "message": msg}) + "\n")
            print("error:", msg, file=sys.stderr, flush=True)

    device = frida.get_local_device()
    pid = device.spawn([exe], cwd=os.path.dirname(exe))
    session = device.attach(pid)
    finished = []
    session.on("detached", lambda *args: finished.append(True))
    script = session.create_script(HOOKS)
    script.on("message", on_message)
    script.load()
    device.resume(pid)
    print(f"recording {os.path.basename(exe)} (pid {pid}) to {a.log}; close the program to stop")
    try:
        while not finished:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    out.write(json.dumps({"ev": "exited"}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
