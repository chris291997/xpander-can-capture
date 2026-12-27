"""Tap-to-label web page for capture.py --web.

The Pi serves one page on the phone hotspot. Each button writes a mark
(group:state) into the running capture, exactly like typing it in --free mode.
Standard library only.
"""
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# (part title, part intro, [(section title, hint, [(button text, label), ...]), ...])
GROUPS = [
    ("PARKED", "Car in P, handbrake ON. Do the action first, then tap its button.", [
        ("Lights (engine running)", "Headlights ON and leave them on, then switch only the high beam on and off.", [
            ("Headlights ON", "headlights:on"), ("Headlights OFF", "headlights:off"),
            ("High beam ON", "high_beam:on"), ("High beam OFF", "high_beam:off"),
            ("Flash ON", "flash:on"), ("Flash OFF", "flash:off"),
        ]),
        ("Brake pedal (ignition ON is enough)", "Press the pedal and hold it, tap Pressed. Let go, tap Released. Repeat 3 times.", [
            ("Brake pressed", "brake:on"), ("Brake released", "brake:off"),
        ]),
        ("RPM (engine running)", "Hold the rev counter at each speed for about 5 seconds, then tap.", [
            ("Idle", "rpm:idle"), ("1500", "rpm:1500"), ("2000", "rpm:2000"),
            ("2500", "rpm:2500"), ("3000", "rpm:3000"),
        ]),
        ("Coolant temperature: the C–H bar (start on a cold engine, let it idle)", "Tap how full the bar looks: at the start, then each time it grows.", [
            ("Empty (at C)", "temp:empty"), ("1/4", "temp:quarter"), ("1/2", "temp:half"),
            ("3/4", "temp:3quarter"), ("Full (at H)", "temp:full"),
        ]),
        ("Fuel: the E–F bar", "Tap how full the bar looks now. At the fuel station: tap before and after refuelling (ignition ON).", [
            ("Empty (at E)", "fuel:empty"), ("1/4", "fuel:quarter"), ("1/2", "fuel:half"),
            ("3/4", "fuel:3quarter"), ("Full (at F)", "fuel:full"),
        ]),
    ]),
    ("DRIVING", "Only the passenger taps. Driver: eyes on the road.", [
        ("Speed", "Tap the speedometer reading when the speed is steady for a few seconds.", [
            ("0", "speed:0"), ("10", "speed:10"), ("20", "speed:20"), ("30", "speed:30"),
            ("40", "speed:40"), ("50", "speed:50"), ("60", "speed:60"), ("70", "speed:70"),
            ("80", "speed:80"), ("90", "speed:90"), ("100", "speed:100"),
        ]),
        ("Accelerator", "Pressing = foot on the gas. Coasting = foot off the gas and off the brake.", [
            ("Pressing gas", "drive:accel"), ("Coasting", "drive:coast"),
        ]),
        ("Average km/L (centre display)", "Type it in the box at the bottom when it changes, e.g. kml:16.2", []),
    ]),
]

_LABEL_OK = re.compile(r"[^a-z0-9_.:+-]")


def clean_label(text):
    """Lower-case, spaces to underscores, only safe characters; '' if nothing usable."""
    label = _LABEL_OK.sub("", text.strip().lower().replace(" ", "_"))[:60]
    return label if label.strip(":") else ""


def page_html():
    parts = []
    for group, intro, sections in GROUPS:
        parts.append(f"<div class=grp><h1>{group}</h1><p>{intro}</p></div>")
        for title, hint, buttons in sections:
            btns = "".join(f'<button data-l="{label}">{text}</button>' for text, label in buttons)
            hint_html = f"<p>{hint}</p>" if hint else ""
            parts.append(f"<section><h2>{title}</h2>{hint_html}<div class=g>{btns}</div></section>")
    return PAGE.replace("{{SECTIONS}}", "".join(parts))


PAGE = """<!DOCTYPE html><html><head><meta charset=utf-8>
<meta name=viewport content="width=device-width, initial-scale=1">
<title>CAN capture labels</title>
<style>
body{margin:0;background:#111;color:#eee;font:16px system-ui,sans-serif}
header{position:sticky;top:0;background:#1f2933;padding:10px 12px;border-bottom:1px solid #333}
#st{font-size:13px;color:#9fb3c8}#last{font-weight:700;margin-top:4px;color:#7ee787;min-height:20px}
.grp{margin:18px 0 0;padding:10px 12px;background:#0b3d2e;border-top:2px solid #2ea043;border-bottom:2px solid #2ea043}
.grp h1{font-size:18px;margin:0;letter-spacing:.06em;color:#7ee787}.grp p{margin:2px 0 0;color:#cfe9d8}
section{padding:8px 12px}h2{font-size:15px;margin:10px 0 2px;color:#ffd166}p{margin:0 0 6px;font-size:13px;color:#aaa}
.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(96px,1fr));gap:8px}
button{font:inherit;font-weight:700;padding:16px 6px;border-radius:10px;border:1px solid #3b4b5b;background:#24323f;color:#fff}
button:active{background:#1f6feb}
.row{display:flex;gap:8px}.row input{flex:1;font:inherit;padding:12px;border-radius:10px;border:1px solid #3b4b5b;background:#0d1117;color:#fff}
#stop{background:#7a1f1f;border-color:#a33;width:100%;margin:16px 0 30px}
</style></head><body>
<header><div id=st>connecting...</div><div id=last></div></header>
{{SECTIONS}}
<section><h2>Your own label</h2><p>group:state, e.g. kml:14.5 or fuel:3bars</p>
<div class=row><input id=own placeholder="kml:14.5" autocapitalize=off><button id=go>Mark</button></div>
<button id=stop>Stop and save the recording</button></section>
<script>
async function mark(l){
  const r=await fetch('/mark',{method:'POST',body:l});const j=await r.json();
  document.getElementById('last').textContent=j.ok?('\\u2713 '+j.label+'  '+new Date().toLocaleTimeString()):('\\u2717 '+j.error);
  if(navigator.vibrate)navigator.vibrate(60);
}
document.querySelectorAll('button[data-l]').forEach(b=>b.onclick=()=>mark(b.dataset.l));
document.getElementById('go').onclick=()=>{const i=document.getElementById('own');if(i.value)mark(i.value);i.value='';};
document.getElementById('stop').onclick=async()=>{if(!confirm('Stop and save the recording?'))return;
  await fetch('/stop',{method:'POST'});document.getElementById('st').textContent='Stopped. The log is saved on the Pi.';clearInterval(t);};
async function poll(){try{const j=await (await fetch('/status')).json();
  document.getElementById('st').textContent=j.status+'  |  '+j.marks+' marks';}catch(e){document.getElementById('st').textContent='Pi not reachable';}}
const t=setInterval(poll,1000);poll();
</script></body></html>"""


def make_server(rec, port, stop_event):
    """rec needs .mark(label) and .status(); stop_event is set by the Stop button."""
    marks = {"n": 0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/":
                self._send(200, page_html(), "text/html; charset=utf-8")
            elif self.path == "/status":
                self._send(200, json.dumps({"status": rec.status(), "marks": marks["n"]}))
            else:
                self._send(404, "{}")

        def do_POST(self):
            length = min(int(self.headers.get("Content-Length") or 0), 200)
            body = self.rfile.read(length).decode("utf-8", "replace")
            if self.path == "/mark":
                label = clean_label(body)
                if not label:
                    self._send(400, json.dumps({"ok": False, "error": "empty label"}))
                    return
                rec.mark(label)
                marks["n"] += 1
                print(f"  {time.strftime('%H:%M:%S')} marked {label}   ({rec.status()})", flush=True)
                self._send(200, json.dumps({"ok": True, "label": label}))
            elif self.path == "/stop":
                stop_event.set()
                self._send(200, json.dumps({"ok": True}))
            else:
                self._send(404, "{}")

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.daemon_threads = True
    return server


def run(rec, port=8080):
    """Serve the label page until the Stop button or Ctrl+C."""
    stop = threading.Event()
    server = make_server(rec, port, stop)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        while not stop.wait(0.5):
            pass
    finally:
        server.shutdown()
        server.server_close()
