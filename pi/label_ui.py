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

# (section title, hint, [(button text, label), ...])
SECTIONS = [
    ("Lights (parked, engine running)", "Headlights ON and left on, then toggle only the high beam.", [
        ("Headlights ON", "headlights:on"), ("Headlights OFF", "headlights:off"),
        ("High beam ON", "high_beam:on"), ("High beam OFF", "high_beam:off"),
        ("Flash ON", "flash:on"), ("Flash OFF", "flash:off"),
    ]),
    ("RPM (parked, in P)", "Hold each speed about 5 s, then tap.", [
        ("Idle", "rpm:idle"), ("1500", "rpm:1500"), ("2000", "rpm:2000"),
        ("2500", "rpm:2500"), ("3000", "rpm:3000"),
    ]),
    ("Coolant temperature (start on a cold engine)", "Cold: needle at the bottom. Rising: it starts to move. Middle: where it normally sits.", [
        ("Cold (bottom)", "temp:cold"), ("Rising", "temp:rising"), ("Middle (warm)", "temp:middle"),
    ]),
    ("Speed (passenger taps, when the speed is steady)", "Driver: eyes on the road.", [
        ("0", "speed:0"), ("10", "speed:10"), ("20", "speed:20"), ("30", "speed:30"),
        ("40", "speed:40"), ("50", "speed:50"), ("60", "speed:60"), ("70", "speed:70"),
        ("80", "speed:80"), ("90", "speed:90"), ("100", "speed:100"),
    ]),
    ("Driving events", "", [
        ("Brake ON", "brake:on"), ("Brake OFF", "brake:off"),
        ("Accelerating", "drive:accel"), ("Coasting", "drive:coast"),
    ]),
    ("Fuel", "Before and after refuelling, ignition ON.", [
        ("Before refuel", "fuel:before"), ("After refuel", "fuel:after"),
    ]),
]

_LABEL_OK = re.compile(r"[^a-z0-9_.:+-]")


def clean_label(text):
    """Lower-case, spaces to underscores, only safe characters; '' if nothing usable."""
    label = _LABEL_OK.sub("", text.strip().lower().replace(" ", "_"))[:60]
    return label if label.strip(":") else ""


def page_html():
    parts = []
    for title, hint, buttons in SECTIONS:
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
