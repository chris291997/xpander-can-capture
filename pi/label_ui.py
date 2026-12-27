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

# Tabs: (tab name, "parked" | "driving" | "other", title, how-to, [(button text, label), ...], show_text_box)
TABS = [
    ("Lights", "parked", "Lights · engine running",
     "Headlights ON and leave them on. Then switch only the high beam on and off, 3 times.", [
         ("Headlights ON", "headlights:on"), ("Headlights OFF", "headlights:off"),
         ("High beam ON", "high_beam:on"), ("High beam OFF", "high_beam:off"),
         ("Flash ON", "flash:on"), ("Flash OFF", "flash:off"),
     ], False),
    ("Brake", "parked", "Brake pedal · ignition ON is enough",
     "Press and hold the pedal, tap Pressed. Let go, tap Released. 3 times.", [
         ("Brake pressed", "brake:on"), ("Brake released", "brake:off"),
     ], False),
    ("Pedal", "parked", "Gas pedal · ignition ON, engine OFF",
     "Engine off, so nothing revs. Press the pedal slowly, hold each position about 3 seconds, then tap. 3 times.", [
         ("Released", "pedal:0"), ("Half", "pedal:50"), ("Fully pressed", "pedal:100"),
     ], False),
    ("RPM", "parked", "RPM · in P, engine running",
     "Hold the rev counter at each value for about 5 seconds, then tap.", [
         ("Idle", "rpm:idle"), ("1500", "rpm:1500"), ("2000", "rpm:2000"),
         ("2500", "rpm:2500"), ("3000", "rpm:3000"),
     ], False),
    ("Coolant", "parked", "Coolant · the C–H bar",
     "Start on a cold engine and let it idle. Tap how full the bar looks at the start, then each time it grows. Only tap what you see.", [
         ("Empty (at C)", "temp:empty"), ("1/4", "temp:quarter"), ("1/2", "temp:half"),
         ("3/4", "temp:3quarter"), ("Full (at H)", "temp:full"),
     ], False),
    ("Fuel", "parked", "Fuel · the E–F bar",
     "Tap how full it looks now. At the fuel station: before and after refuelling (ignition ON). Low-fuel warning: tap what it shows.", [
         ("Empty (at E)", "fuel:empty"), ("1/4", "fuel:quarter"), ("1/2", "fuel:half"),
         ("3/4", "fuel:3quarter"), ("Full (at F)", "fuel:full"), ("Low-fuel warning", "fuel:warning"),
     ], False),
    ("Speed", "driving", "Speed · passenger taps",
     "Tap the speedometer reading once the speed has been steady for a few seconds. Driver: eyes on the road.", [
         (str(v), f"speed:{v}") for v in range(0, 101, 10)
     ], False),
    ("km/L", "driving", "Average km/L · passenger types",
     "Reset the AVG before the drive if you can. Type the AVG from the centre display each time it changes, e.g. kml:12.4", [], True),
    ("Other", "other", "Your own label, and finish",
     "Type group:state, e.g. kml:16.2 or wipers:on. Stop and save when you are done.", [], True),
]

_LABEL_OK = re.compile(r"[^a-z0-9_.:+-]")


def clean_label(text):
    """Lower-case, spaces to underscores, only safe characters; '' if nothing usable."""
    label = _LABEL_OK.sub("", text.strip().lower().replace(" ", "_"))[:60]
    return label if label.strip(":") else ""


def page_html():
    tabs, panes = [], []
    for i, (name, kind, title, how, buttons, box) in enumerate(TABS):
        tabs.append(f'<button class="tab {kind}" data-t="{i}">{name}</button>')
        btns = "".join(f'<button class=b data-l="{label}">{text}</button>' for text, label in buttons)
        own = ('<div class=row><input class=own placeholder="kml:16.2" autocapitalize=off>'
               '<button class=go>Mark</button></div>') if box else ""
        stop = '<button id=stop>Stop and save the recording</button>' if kind == "other" else ""
        tag = {"parked": "PARKED", "driving": "DRIVING", "other": ""}[kind]
        badge = f'<span class="badge {kind}">{tag}</span>' if tag else ""
        panes.append(f'<section class=pane data-p="{i}">{badge}<h2>{title}</h2><p class=how>{how}</p>'
                     f'<div class=g>{btns}</div>{own}{stop}</section>')
    return PAGE.replace("{{TABS}}", "".join(tabs)).replace("{{PANES}}", "".join(panes))


PAGE = """<!DOCTYPE html><html><head><meta charset=utf-8>
<meta name=viewport content="width=device-width, initial-scale=1, maximum-scale=1">
<title>CAN capture labels</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#0d1117;color:#e6edf3;font:16px system-ui,sans-serif}
header{position:sticky;top:0;z-index:2;background:#161b22;border-bottom:1px solid #30363d}
.top{padding:8px 12px 6px}#st{font-size:12px;color:#8b949e}
#last{font-weight:700;font-size:15px;margin-top:2px;color:#7ee787;min-height:20px}
nav{display:flex;gap:6px;overflow-x:auto;padding:0 10px 10px;scrollbar-width:none}nav::-webkit-scrollbar{display:none}
.tab{flex:0 0 auto;font:inherit;font-size:14px;font-weight:700;padding:9px 13px;border-radius:999px;border:2px solid #30363d;background:#21262d;color:#c9d1d9}
.tab.parked{border-color:#238636}.tab.driving{border-color:#bb6b00}
.tab.on.parked{background:#238636;color:#fff}.tab.on.driving{background:#bb6b00;color:#fff}.tab.on.other{background:#30363d;color:#fff}
.pane{display:none;padding:12px}.pane.on{display:block}
.badge{display:inline-block;font-size:11px;font-weight:800;letter-spacing:.08em;padding:3px 8px;border-radius:6px}
.badge.parked{background:#0f3d24;color:#7ee787}.badge.driving{background:#4a2a00;color:#ffb757}
h2{font-size:19px;margin:8px 0 4px}.how{margin:0 0 12px;font-size:14px;line-height:1.4;color:#9da7b3}
.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(100px,1fr));gap:10px}
.b{font:inherit;font-size:17px;font-weight:700;min-height:64px;padding:8px 6px;border-radius:12px;border:1px solid #3b4b5b;background:#21303e;color:#fff}
.b:active,.b.hit{background:#1f6feb;border-color:#1f6feb}
.row{display:flex;gap:8px;margin-top:14px}.row input{flex:1;min-width:0;font:inherit;padding:14px;border-radius:12px;border:1px solid #3b4b5b;background:#010409;color:#fff}
.go{font:inherit;font-weight:700;padding:0 18px;border-radius:12px;border:1px solid #1f6feb;background:#1f6feb;color:#fff}
#stop{font:inherit;font-weight:700;width:100%;min-height:60px;margin-top:28px;border-radius:12px;border:1px solid #da3633;background:#6e1b1b;color:#fff}
</style></head><body>
<header><div class=top><div id=st>connecting...</div><div id=last></div></div><nav>{{TABS}}</nav></header>
{{PANES}}
<script>
const $=q=>document.querySelector(q), $$=q=>document.querySelectorAll(q);
function show(i){$$('.tab').forEach(t=>t.classList.toggle('on',t.dataset.t==i));$$('.pane').forEach(p=>p.classList.toggle('on',p.dataset.p==i));
  localStorage.setItem('tab',i);const t=$('.tab.on');if(t)t.scrollIntoView({inline:'center',block:'nearest'});}
$$('.tab').forEach(t=>t.onclick=()=>show(t.dataset.t));
show(localStorage.getItem('tab')||0);
async function mark(l,btn){
  try{const r=await fetch('/mark',{method:'POST',body:l});const j=await r.json();
    $('#last').textContent=j.ok?('\\u2713 '+j.label+'   '+new Date().toLocaleTimeString()):('\\u2717 '+j.error);
    if(j.ok&&btn){btn.classList.add('hit');setTimeout(()=>btn.classList.remove('hit'),400);}
  }catch(e){$('#last').textContent='\\u2717 not sent: Pi not reachable';}
  if(navigator.vibrate)navigator.vibrate(60);
}
$$('.b').forEach(b=>b.onclick=()=>mark(b.dataset.l,b));
$$('.go').forEach(g=>g.onclick=()=>{const i=g.previousElementSibling;if(i.value)mark(i.value,g);i.value='';});
const stop=$('#stop');if(stop)stop.onclick=async()=>{if(!confirm('Stop and save the recording?'))return;
  await fetch('/stop',{method:'POST'});$('#st').textContent='Stopped. The log is saved on the Pi.';clearInterval(t);};
async function poll(){try{const j=await (await fetch('/status')).json();
  $('#st').textContent=j.status+'  |  '+j.marks+' marks';}catch(e){$('#st').textContent='Pi not reachable';}}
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
