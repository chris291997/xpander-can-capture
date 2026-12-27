"""Tap-to-label web page for capture.py --web.

The Pi serves one page on the phone hotspot. Each button writes a mark
(group:state) into the running capture, exactly like typing it in --free mode.
Standard library only.
"""
import json
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Tabs: (tab name, "parked" | "driving" | "other", title, how-to, [(button text, label), ...], show_text_box)
TABS = [
    ("Lights", "parked", "Lights · engine running",
     "Headlights ON and leave them on. Then switch one light at a time on and off. "
     "Flash: pull the stalk towards you and hold 2-3 s. Fog light needs the headlights on.", [
         ("Headlights ON", "headlights:on"), ("Headlights OFF", "headlights:off"),
         ("High beam ON", "high_beam:on"), ("High beam OFF", "high_beam:off"),
         ("Flash ON", "flash:on"), ("Flash OFF", "flash:off"),
         ("Fog light ON", "fog:on"), ("Fog light OFF", "fog:off"),
     ], False),
    ("Cabin", "parked", "Cabin lights · ignition ON, doors closed",
     "Doors closed so only the switch changes the light. Use the switch on each lamp: ON, wait about 3 s, tap. "
     "Then OFF, tap. One lamp at a time.", [
         ("Front cabin ON", "cabin_front:on"), ("Front cabin OFF", "cabin_front:off"),
         ("Rear cabin ON", "cabin_rear:on"), ("Rear cabin OFF", "cabin_rear:off"),
     ], False),
    ("Seatbelt", "parked", "Seatbelts · ignition ON",
     "Buckle, wait about 3 s, tap. Unbuckle, wait, tap. "
     "Passenger: someone must sit in the seat, or the car won't warn for it.", [
         ("Driver buckled", "belt_driver:on"), ("Driver unbuckled", "belt_driver:off"),
         ("Passenger buckled", "belt_pass:on"), ("Passenger unbuckled", "belt_pass:off"),
         ("Passenger sits down", "seat_pass:occupied"), ("Passenger gets out", "seat_pass:empty"),
     ], False),
    ("Horn", "parked", "Horn · ignition ON",
     "Press and hold about 1 s, tap Horn ON while holding (or right after), let go, tap OFF. "
     "Short presses are fine: mind the neighbours.", [
         ("Horn ON", "horn:on"), ("Horn OFF", "horn:off"),
     ], False),
    ("AC", "parked", "AC · engine running",
     "Change one control at a time, wait about 5 s (the compressor needs a moment), then tap. "
     "Skip what your panel doesn't have.", [
         ("AC button ON", "ac:on"), ("AC button OFF", "ac:off"),
         ("Fan OFF", "fan:0"), ("Fan 1", "fan:1"), ("Fan 2", "fan:2"), ("Fan 3", "fan:3"), ("Fan 4", "fan:4"),
         ("Temp coldest", "ac_temp:cold"), ("Temp middle", "ac_temp:mid"), ("Temp hottest", "ac_temp:hot"),
         ("Recirculate ON", "recirc:on"), ("Recirculate OFF", "recirc:off"),
         ("Rear blower ON", "rear_fan:on"), ("Rear blower OFF", "rear_fan:off"),
         ("Defog ON", "defog:on"), ("Defog OFF", "defog:off"),
     ], False),
    ("ASC", "parked", "Traction control (ASC) · engine running",
     "Press and hold the ASC OFF button until the ASC OFF light comes on, tap. Press again until it goes out, tap. "
     "Leave it ON when you finish (it also turns back on with the next ignition).", [
         ("ASC switched OFF", "asc:off"), ("ASC back ON", "asc:on"),
     ], False),
    ("Wipers", "parked", "Wipers · ignition ON",
     "Wet the windscreen first (washer or water): wipers on dry glass wear the blades. "
     "Set each position, wait about 3 s, tap. Then OFF.", [
         ("Wipers OFF", "wipers:off"), ("Intermittent", "wipers:int"), ("Low", "wipers:low"),
         ("High", "wipers:high"), ("Washer spray ON", "washer:on"), ("Washer spray OFF", "washer:off"),
         ("Rear wiper ON", "rear_wiper:on"), ("Rear wiper OFF", "rear_wiper:off"),
     ], False),
    ("Brake", "parked", "Brake pedal · ignition ON is enough",
     "Press and hold the pedal, tap Pressed. Let go, tap Released.", [
         ("Brake pressed", "brake:on"), ("Brake released", "brake:off"),
     ], False),
    ("Pedal", "parked", "Gas pedal · ignition ON, engine OFF",
     "Engine off, so nothing revs. Press the pedal slowly, hold each position about 3 seconds, then tap.", [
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

# How often to do each tab's actions (shown in a highlighted box on the tab).
REPEAT = {
    "Lights": "3 times each light: ON, then OFF",
    "Cabin": "3 times each lamp: ON, then OFF",
    "Seatbelt": "3 times each: buckle, then unbuckle. Sit down / get out: 2 times",
    "Horn": "3 times: ON, then OFF",
    "AC": "AC button: 3 times ON/OFF. Fan, temp: go through all steps 2 times. Recirculate, rear blower, defog: 3 times each",
    "ASC": "3 times: OFF, then back ON",
    "Wipers": "Go through all positions 2 times. Washer and rear wiper: 2 times each",
    "Brake": "3 times: pressed, then released",
    "Pedal": "3 times: released, half, fully pressed",
    "RPM": "Once through: idle, 1500, 2000, 2500, 3000. Twice if you have time",
    "Coolant": "Once, as it warms up: tap each time the bar grows",
    "Fuel": "Once now. Again before and after the next refuel",
    "Speed": "A few taps over the drive: 2-3 different steady speeds is enough",
    "km/L": "Each time the AVG changes, 3-5 values over the drive",
}

# Taps per button before its counter turns green (matches the Repeat box).
TARGET = {"Lights": 3, "Cabin": 3, "Seatbelt": 3, "Horn": 3, "AC": 2, "ASC": 3,
          "Wipers": 2, "Brake": 3, "Pedal": 3, "RPM": 1, "Coolant": 1, "Fuel": 1, "Speed": 1}
# Buttons whose target differs from their tab's.
LABEL_TARGET = {"ac:on": 3, "ac:off": 3, "recirc:on": 3, "recirc:off": 3, "rear_fan:on": 3, "rear_fan:off": 3,
                "defog:on": 3, "defog:off": 3, "seat_pass:occupied": 2, "seat_pass:empty": 2}

_LABEL_OK = re.compile(r"[^a-z0-9_.:+-]")


def clean_label(text):
    """Lower-case, spaces to underscores, only safe characters; '' if nothing usable."""
    label = _LABEL_OK.sub("", text.strip().lower().replace(" ", "_"))[:60]
    return label if label.strip(":") else ""


def page_html():
    tabs, panes = [], []
    for i, (name, kind, title, how, buttons, box) in enumerate(TABS):
        tabs.append(f'<button class="tab {kind}" data-t="{i}">{name}</button>')
        def goal(label):
            return LABEL_TARGET.get(label, TARGET.get(name, 1))
        btns = "".join(f'<button class=b data-l="{label}" data-g="{goal(label)}">{text}<span class=n>0/{goal(label)}</span></button>'
                       for text, label in buttons)
        own = ('<div class=row><input class=own placeholder="kml:16.2" autocapitalize=off>'
               '<button class=go>Mark</button></div>') if box else ""
        stop = '<button id=stop>Stop and save the recording</button>' if kind == "other" else ""
        tag = {"parked": "PARKED", "driving": "DRIVING", "other": ""}[kind]
        badge = f'<span class="badge {kind}">{tag}</span>' if tag else ""
        rpt = f'<p class=rep><b>Repeat:</b> {REPEAT[name]}</p>' if name in REPEAT else ""
        panes.append(f'<section class=pane data-p="{i}">{badge}<h2>{title}</h2><p class=how>{how}</p>{rpt}'
                     f'<div class=g>{btns}</div>{own}{stop}</section>')
    return PAGE.replace("{{TABS}}", "".join(tabs)).replace("{{PANES}}", "".join(panes))


PAGE = """<!DOCTYPE html><html><head><meta charset=utf-8>
<meta name=viewport content="width=device-width, initial-scale=1, maximum-scale=1">
<title>CAN capture labels</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#0d1117;color:#e6edf3;font:16px system-ui,sans-serif}
header{position:sticky;top:0;z-index:2;background:#161b22;border-bottom:1px solid #30363d}
.top{padding:8px 12px 6px}.trow{display:flex;align-items:center;gap:10px}
#temp{flex:0 0 auto;font-size:15px;font-weight:800;padding:5px 11px;border-radius:999px;background:#21262d;color:#8b949e}
#last{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
footer{position:fixed;left:0;right:0;bottom:0;z-index:2;background:#161b22;border-top:1px solid #30363d;padding:6px 12px}
#st{font-size:12px;color:#8b949e}body{padding-bottom:64px}
#temp.ok{background:#0f3d24;color:#7ee787}#temp.warm{background:#4a3500;color:#ffd166}#temp.hot{background:#5c1414;color:#ff8c8c}
#tnote{font-size:12px;color:#ff8c8c}
#last{font-weight:700;font-size:15px;color:#7ee787;min-height:20px}
nav{display:flex;gap:6px;overflow-x:auto;padding:0 10px 10px;scrollbar-width:none}nav::-webkit-scrollbar{display:none}
.tab{flex:0 0 auto;font:inherit;font-size:14px;font-weight:700;padding:9px 13px;border-radius:999px;border:2px solid #30363d;background:#21262d;color:#c9d1d9}
.tab.parked{border-color:#238636}.tab.driving{border-color:#bb6b00}
.tab.on.parked{background:#238636;color:#fff}.tab.on.driving{background:#bb6b00;color:#fff}.tab.on.other{background:#30363d;color:#fff}
.pane{display:none;padding:12px}.pane.on{display:block}
.badge{display:inline-block;font-size:11px;font-weight:800;letter-spacing:.08em;padding:3px 8px;border-radius:6px}
.badge.parked{background:#0f3d24;color:#7ee787}.badge.driving{background:#4a2a00;color:#ffb757}
h2{font-size:19px;margin:8px 0 4px}.how{margin:0 0 12px;font-size:14px;line-height:1.4;color:#9da7b3}
.rep{margin:-4px 0 12px;padding:8px 10px;border-radius:10px;background:#3a2e05;border:1px solid #6b5408;color:#ffe08a;font-size:14px;line-height:1.35}
.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(100px,1fr));gap:10px}
.b{font:inherit;font-size:17px;font-weight:700;min-height:64px;padding:8px 6px;border-radius:12px;border:1px solid #3b4b5b;background:#21303e;color:#fff}
.b{position:relative;padding-bottom:20px}
.b .n{position:absolute;right:7px;bottom:5px;font-size:12px;font-weight:800;color:#7d8590}
.b.some .n{color:#ffd166}.b.done{border-color:#2ea043}.b.done .n{color:#7ee787}
.b:active,.b.hit{background:#1f6feb;border-color:#1f6feb}
.row{display:flex;gap:8px;margin-top:14px}.row input{flex:1;min-width:0;font:inherit;padding:14px;border-radius:12px;border:1px solid #3b4b5b;background:#010409;color:#fff}
.go{font:inherit;font-weight:700;padding:0 18px;border-radius:12px;border:1px solid #1f6feb;background:#1f6feb;color:#fff}
#stop{font:inherit;font-weight:700;width:100%;min-height:60px;margin-top:28px;border-radius:12px;border:1px solid #da3633;background:#6e1b1b;color:#fff}
</style></head><body>
<header><div class=top><div class=trow><span id=temp title="Pi CPU temperature">Pi --</span><div id=last></div></div><div id=tnote></div></div><nav>{{TABS}}</nav></header>
{{PANES}}
<footer><div id=st>connecting...</div></footer>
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
    if(j.ok)poll();
  }catch(e){$('#last').textContent='\\u2717 not sent: Pi not reachable';}
  if(navigator.vibrate)navigator.vibrate(60);
}
$$('.b').forEach(b=>b.onclick=()=>mark(b.dataset.l,b));
$$('.go').forEach(g=>g.onclick=()=>{const i=g.previousElementSibling;if(i.value)mark(i.value,g);i.value='';});
const stop=$('#stop');if(stop)stop.onclick=async()=>{if(!confirm('Stop and save the recording?'))return;
  await fetch('/stop',{method:'POST'});$('#st').textContent='Stopped. The log is saved on the Pi.';clearInterval(t);};
async function poll(){try{const j=await (await fetch('/status')).json();
  $('#st').textContent=j.status+'  |  '+j.marks+' marks';
  const c=j.counts||{};$$('.b').forEach(b=>{const n=c[b.dataset.l]||0,g=+b.dataset.g;
    b.querySelector('.n').textContent=n+'/'+g;b.classList.toggle('some',n>0&&n<g);b.classList.toggle('done',n>=g);});
  const pi=j.pi||{},tc=pi.temp,el=$('#temp'),th=pi.throttled;
  el.textContent=tc==null?'Pi --':('Pi '+tc.toFixed(0)+'\u00b0C');
  el.className=tc==null?'':(tc>=80?'hot':tc>=70?'warm':'ok');
  $('#tnote').textContent=th&&th.now?'Pi is slowing down from heat or low power right now':
    th&&th.under_voltage?'Low power supply voltage seen: use a stronger 5 V supply':
    th&&th.since_boot?'Pi got too hot earlier (since it started)':(tc>=80?'Too hot: give the Pi air or shade':'');
  }catch(e){$('#st').textContent='Pi not reachable';}}
const t=setInterval(poll,1000);poll();
</script></body></html>"""


THERMAL = "/sys/class/thermal/thermal_zone0/temp"


def pi_health(thermal=THERMAL):
    """CPU temperature in C (None off a Pi) and whether it has throttled since boot."""
    temp = None
    try:
        with open(thermal) as f:
            temp = round(int(f.read().strip()) / 1000, 1)
    except (OSError, ValueError):
        pass
    throttled = None
    try:
        out = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=2).stdout
        bits = int(out.strip().split("=")[1], 16)
        # 0x8 soft temp limit now, 0x2 throttled now, 0x80000 / 0x20000 / 0x40000 since boot
        throttled = {"now": bool(bits & 0xE), "since_boot": bool(bits & 0xE0000), "under_voltage": bool(bits & 0x10001)}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    return {"temp": temp, "throttled": throttled}


def make_server(rec, port, stop_event):
    """rec needs .mark(label) and .status(); stop_event is set by the Stop button."""
    marks = {"n": 0}
    counts = {}  # label -> taps this recording
    health = {"at": 0.0, "v": {"temp": None, "throttled": None}}

    def cached_health():
        if time.monotonic() - health["at"] > 3:  # vcgencmd is cheap, but no need every second
            health["v"], health["at"] = pi_health(), time.monotonic()
        return health["v"]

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
                self._send(200, json.dumps({"status": rec.status(), "marks": marks["n"], "counts": counts, "pi": cached_health()}))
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
                counts[label] = counts.get(label, 0) + 1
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
