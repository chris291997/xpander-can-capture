"""Tap-to-label web page for capture.py --web.

The Pi serves one page on the phone hotspot. Each button writes a mark
(group:state) into the running capture, exactly like typing it in --free mode.
Standard library only.
"""
import json
import os
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Tabs: (tab name, "parked" | "driving" | "other", title, how-to, [(button text, label), ...], show_text_box)
TABS = [
    ("To do", "driving", "Still to capture · never looked for, and the fuel scale",
     "Start the engine first, then start capture.py, and check the CAN chip is green. "
     "1) PARKING BRAKE (parked, foot on the brake): pull it up, tap ON; release it, tap OFF. Three times. "
     "2) ODOMETER (driving, passenger): type the dash odometer in the ODO box each time the last digit changes, e.g. 40662. At least 3 readings. "
     "3) DASH AVG km/L (driving, passenger): type the AVG from the centre display each time it changes, e.g. 6.8. "
     "4) FUEL SCALE, whenever it happens: tap 'Fuel full (at F)' after a full tank, 'Low-fuel warning' when that light comes on.", [
         ("Parking brake ON", "pbrake:on"), ("Parking brake OFF", "pbrake:off"),
         ("Fuel full (at F)", "fuel:full"), ("Low-fuel warning", "fuel:warning"),
     ], True),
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
    ("Logs", "other", "Recordings on the Pi",
     "Start and stop recordings, then rename, delete or push the saved ones. Names keep their date and time at the front.", [], False),
    ("Other", "other", "Your own label, and finish",
     "Type group:state, e.g. kml:16.2 or wipers:on. Stop the recording on the Logs tab.", [], True),
]

# How often to do each tab's actions (shown in a highlighted box on the tab).
REPEAT = {
    "To do": "Parking brake: 3× on and off. Odometer: every km, at least 3 readings. AVG km/L: each time it changes. Fuel full / warning: once each, when it happens",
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
TARGET = {"To do": 1, "Lights": 3, "Cabin": 3, "Seatbelt": 3, "Horn": 3, "AC": 2, "ASC": 3,
          "Wipers": 2, "Brake": 3, "Pedal": 3, "RPM": 1, "Coolant": 1, "Fuel": 1, "Speed": 1}
# Buttons whose target differs from their tab's.
LABEL_TARGET = {"ac:on": 3, "ac:off": 3, "recirc:on": 3, "recirc:off": 3, "rear_fan:on": 3, "rear_fan:off": 3,
                "defog:on": 3, "defog:off": 3, "seat_pass:occupied": 2, "seat_pass:empty": 2,
                "pbrake:on": 3, "pbrake:off": 3}

_LOG_NAME = re.compile(r"^[A-Za-z0-9._-]+\.log(\.gz)?$")
_STAMP = re.compile(r"^(capture-\d{8}-\d{6})")


def log_slug(text):
    """A recording name made file-safe: 'Night lights 2' -> 'night-lights-2'."""
    s = re.sub(r"[^a-z0-9_-]+", "-", text.strip().lower()).strip("-_")
    return s[:40]


def _log_ext(name):
    return ".log.gz" if name.endswith(".log.gz") else ".log"


def list_logs(log_dir, current=None):
    """Saved recordings, newest first."""
    out = []
    for name in os.listdir(log_dir) if os.path.isdir(log_dir) else []:
        p = os.path.join(log_dir, name)
        if _LOG_NAME.match(name) and os.path.isfile(p):
            st = os.stat(p)
            out.append({"name": name, "size": st.st_size, "mtime": st.st_mtime,
                        "current": bool(current) and os.path.abspath(p) == os.path.abspath(current)})
    return sorted(out, key=lambda x: x["name"], reverse=True)


def _checked(log_dir, name):
    if not _LOG_NAME.match(name or ""):
        raise ValueError("not a log file name")
    p = os.path.join(log_dir, name)
    if not os.path.isfile(p):
        raise ValueError("no such log")
    return p


def rename_log(log_dir, name, new_text):
    """Rename keeping the capture-<date>-<time> prefix; returns the new file name."""
    old = _checked(log_dir, name)
    m = _STAMP.match(name)
    prefix = m.group(1) if m else name[: -len(_log_ext(name))]
    slug = log_slug(new_text)
    new = prefix + ("-" + slug if slug else "") + _log_ext(name)
    if new == name:
        return new
    if os.path.exists(os.path.join(log_dir, new)):
        raise ValueError("a log with that name already exists")
    os.rename(old, os.path.join(log_dir, new))
    return new


def _git(log_dir, *args, timeout=60):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")  # never hang waiting for a password
    r = subprocess.run(["git", "-C", log_dir, *args], capture_output=True, text=True, timeout=timeout, env=env)
    return r.returncode, (r.stdout + r.stderr).strip()


def push_logs(log_dir, current=None):
    """Commit every new, renamed or deleted log in log_dir and push it.
    The recording still running is left out. Returns {"ok", "added", "deleted", "message"}."""
    try:
        code, _ = _git(log_dir, "rev-parse", "--is-inside-work-tree")
        if code:
            return {"ok": False, "message": "the logs folder is not a git repo"}
        _git(log_dir, "add", "-A", "--", "*.log", "*.log.gz")
        if current:
            _git(log_dir, "reset", "-q", "--", os.path.basename(current))
        _, staged = _git(log_dir, "diff", "--cached", "--name-status")
        rows = [l.split("\t") for l in staged.splitlines() if l.strip()]
        added = sum(1 for r in rows if r[0][0] in "AMR")
        deleted = sum(1 for r in rows if r[0][0] == "D")
        if rows:
            msg = f"Logs from the Pi: {added} new or changed, {deleted} deleted"
            code, out = _git(log_dir, "commit", "-q", "-m", msg)
            if code:
                return {"ok": False, "message": "commit failed: " + out[-300:]}
        code, out = _git(log_dir, "pull", "-q", "--rebase", timeout=120)  # e.g. FINDINGS.md pushed from the PC
        if code:
            _git(log_dir, "rebase", "--abort")
            return {"ok": False, "message": "could not pull first: " + out[-300:]}
        code, out = _git(log_dir, "push", "-q", timeout=180)
        if code:
            return {"ok": False, "message": "push failed (internet? gh login?): " + out[-300:]}
        note = "" if rows else "No log changes; "
        return {"ok": True, "added": added, "deleted": deleted,
                "message": note + f"pushed: {added} new or changed, {deleted} deleted"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "message": "git took too long (no internet?)"}
    except OSError as e:
        return {"ok": False, "message": str(e)}


def delete_log(log_dir, name, current=None):
    p = _checked(log_dir, name)
    if current and os.path.abspath(p) == os.path.abspath(current):
        raise ValueError("this recording is still running: stop it first")
    os.remove(p)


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
        field = ('<input class=own placeholder="group:state, e.g. wipers:on" autocapitalize=off>' if name == "Other" else
                 '<input class="own num" data-p=kml type=number inputmode=decimal step=0.1 min=0 max=40 placeholder="AVG km/L, e.g. 10.2">')
        own = f'<div class=row>{field}<button class=go>Mark</button></div>' if box else ""
        if name == "To do":
            own += ('<div class=row><input class="own num" data-p=odo type=number inputmode=numeric step=1 min=0 max=999999 '
                    'placeholder="ODO km, e.g. 40662"><button class=go>Mark</button></div>')
        stop = ""
        if name == "Logs":
            own = ('<div id=recbox><div id=cur></div><button id=recbtn></button></div><button id=push disabled>Push to GitHub</button><div id=pushmsg></div><div id=logs class=logs>loading...</div>')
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
#st{font-size:12px;color:#8b949e;max-height:3.2em;overflow-y:auto;overflow-wrap:anywhere}body{padding-bottom:64px}
#can{flex:0 0 auto;font-size:15px;font-weight:800;padding:5px 11px;border-radius:999px;background:#21262d;color:#8b949e}#can.ok{background:#0f3d24;color:#7ee787}#can.hot{background:#5c1414;color:#ff8c8c;animation:bl 1s step-start infinite}#temp.ok{background:#0f3d24;color:#7ee787}#temp.warm{background:#4a3500;color:#ffd166}#temp.hot{background:#5c1414;color:#ff8c8c}
#tnote{font-size:12px;color:#ff8c8c}
#last{font-weight:700;font-size:15px;color:#7ee787;min-height:20px}
nav{display:grid;grid-template-columns:repeat(4,1fr);gap:5px;padding:0 8px 8px}
.tab{min-width:0;font:inherit;font-size:13px;font-weight:700;padding:8px 2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;border-radius:10px;border:2px solid #30363d;background:#21262d;color:#c9d1d9}
.tab.parked{border-color:#238636}.tab.driving{border-color:#bb6b00}
.tab.on.parked{background:#238636;color:#fff}.tab.on.driving{background:#bb6b00;color:#fff}.tab.on.other{background:#30363d;color:#fff}
.pane{display:none;padding:12px}.pane.on{display:block}
.badge{display:inline-block;font-size:11px;font-weight:800;letter-spacing:.08em;padding:3px 8px;border-radius:6px}
.badge.parked{background:#0f3d24;color:#7ee787}.badge.driving{background:#4a2a00;color:#ffb757}
h2{font-size:19px;margin:8px 0 4px}.how{margin:0 0 12px;font-size:14px;line-height:1.4;color:#9da7b3}
.rep{margin:-4px 0 12px;padding:8px 10px;border-radius:10px;background:#3a2e05;border:1px solid #6b5408;color:#ffe08a;font-size:14px;line-height:1.35}
#push{font:inherit;font-weight:700;width:100%;min-height:54px;margin-top:14px;border-radius:12px;border:1px solid #2ea043;background:#1a4d2a;color:#fff}
#push:disabled{opacity:.6}#pushmsg{margin-top:8px;font-size:14px;min-height:18px}#pushmsg.ok{color:#7ee787}#pushmsg.err{color:#ff8c8c}
.logs{margin-top:16px;display:flex;flex-direction:column;gap:8px}
.lg{padding:10px;border-radius:12px;background:#161b22;border:1px solid #30363d}.lg.cur{border-color:#2ea043}
.lg .nm{font-weight:700;word-break:break-all}.lg .meta{font-size:12px;color:#8b949e;margin:2px 0 8px}
.lg button{font:inherit;font-size:14px;font-weight:700;padding:8px 14px;border-radius:10px;border:1px solid #3b4b5b;background:#21303e;color:#fff;margin-right:8px}
.lg button.del{border-color:#da3633;background:#4a1515}#cur{font-size:14px;color:#9da7b3}#cur b{color:#7ee787;word-break:break-all}
.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(100px,1fr));gap:10px}
.b{font:inherit;font-size:17px;font-weight:700;min-height:64px;padding:8px 6px;border-radius:12px;border:1px solid #3b4b5b;background:#21303e;color:#fff}
.b{position:relative;padding-bottom:20px}
.b .n{position:absolute;right:7px;bottom:5px;font-size:12px;font-weight:800;color:#7d8590}
.b.some .n{color:#ffd166}.b.done{border-color:#2ea043}.b.done .n{color:#7ee787}
.b:active,.b.hit{background:#1f6feb;border-color:#1f6feb}
.row{display:flex;gap:8px;margin-top:14px}.row input{flex:1;min-width:0;font:inherit;padding:14px;border-radius:12px;border:1px solid #3b4b5b;background:#010409;color:#fff}
.go{font:inherit;font-weight:700;padding:0 18px;border-radius:12px;border:1px solid #1f6feb;background:#1f6feb;color:#fff}
#recbox{padding:12px;border-radius:12px;background:#161b22;border:1px solid #30363d;margin-bottom:12px}
#recbtn{font:inherit;font-weight:700;width:100%;min-height:54px;margin-top:10px;border-radius:12px;color:#fff}
#recbtn.stop{border:1px solid #da3633;background:#6e1b1b}#recbtn.start{border:1px solid #2ea043;background:#1a4d2a}
#rec{cursor:pointer;flex:0 0 auto;font-size:13px;font-weight:800;padding:5px 9px;border-radius:999px;background:#21262d;color:#8b949e}
#rec.on{background:#5c1414;color:#ff8c8c}#rec.on::before{content:'\u25cf ';animation:bl 1s steps(1) infinite}
@keyframes bl{50%{opacity:0}}body.stopped .b{opacity:.45}
</style></head><body>
<header><div class=top><div class=trow><span id=temp title="Pi CPU temperature">Pi --</span><span id=can title="CAN frames per second from the ESP32">CAN --</span><span id=rec>...</span><div id=last></div></div><div id=tnote></div></div><nav>{{TABS}}</nav></header>
{{PANES}}
<footer><div id=st>connecting...</div></footer>
<script>
const $=q=>document.querySelector(q), $$=q=>document.querySelectorAll(q);
function show(i){$$('.tab').forEach(t=>t.classList.toggle('on',t.dataset.t==i));$$('.pane').forEach(p=>p.classList.toggle('on',p.dataset.p==i));
  localStorage.setItem('tab',i);window.scrollTo(0,0);}
$$('.tab').forEach(t=>t.onclick=()=>{show(t.dataset.t);if(t.textContent==='Logs')loadLogs();});
const kb=n=>n>1e6?(n/1e6).toFixed(1)+' MB':Math.max(1,Math.round(n/1e3))+' kB';
async function post(u,o){const r=await fetch(u,{method:'POST',body:JSON.stringify(o)});return r.json();}
async function loadLogs(){const box=$('#logs');if(!box)return;
  try{const j=await (await fetch('/logs')).json();
    $('#cur').innerHTML=j.current?('Recording now: <b>'+j.current+'</b>'):'Not recording. Every log is closed and safe to push. Tap Start recording to begin.';
    box.innerHTML=j.logs.length?'':'No logs yet.';
    j.logs.forEach(l=>{const d=document.createElement('div');d.className='lg'+(l.current?' cur':'');
      d.innerHTML='<div class=nm></div><div class=meta></div>'+(l.current?'':'<button class=rn>Rename</button><button class=del>Delete</button>');
      d.querySelector('.nm').textContent=l.name;
      d.querySelector('.meta').textContent=kb(l.size)+'  \u00b7  '+new Date(l.mtime*1000).toLocaleString()+(l.current?'  \u00b7  recording now':'');
      const rn=d.querySelector('.rn');if(rn)rn.onclick=async()=>{const t=prompt('New name (date and time stay at the front):','');if(t===null)return;
        const r=await post('/logs/rename',{name:l.name,to:t});if(!r.ok)alert(r.error);loadLogs();};
      const del=d.querySelector('.del');if(del)del.onclick=async()=>{if(!confirm('Delete '+l.name+'? This cannot be undone.'))return;
        const r=await post('/logs/delete',{name:l.name});if(!r.ok)alert(r.error);loadLogs();};
      box.appendChild(d);});
  }catch(e){box.textContent='Could not load the list.';}}
const pushb=$('#push');if(pushb)pushb.onclick=async()=>{
  if(!confirm('Push to GitHub? New logs are uploaded and deleted logs are removed from the repo. The recording still running is left out.'))return;
  const m=$('#pushmsg');pushb.disabled=true;pushb.textContent='Pushing...';m.className='';m.textContent='';
  try{const r=await (await fetch('/logs/push',{method:'POST'})).json();m.className=r.ok?'ok':'err';m.textContent=(r.ok?'\u2713 ':'\u2717 ')+r.message;}
  catch(e){m.className='err';m.textContent='\u2717 no answer from the Pi';}
  pushb.disabled=false;pushb.textContent='Push to GitHub';loadLogs();};
if($('.tab.on')&&$('.tab.on').textContent==='Logs')loadLogs();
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
$$('.go').forEach(g=>g.onclick=()=>{const i=g.previousElementSibling,v=i.value.trim();
  if(v)mark(/^\\d+([.,]\\d+)?$/.test(v)?(i.dataset.p||'kml')+':'+v.replace(',','.'):v,g);i.value='';});
$$('.own').forEach(i=>i.onkeydown=e=>{if(e.key==='Enter')i.nextElementSibling.click();});
let recording=null,canOk=true;
function setRec(on){if(on===recording)return;recording=on;
  const r=$('#rec');r.className=on?'on':'';r.textContent=on?'REC':'\u25a0 STOPPED';document.body.classList.toggle('stopped',!on);
  const b=$('#recbtn');if(b){b.className=on?'stop':'start';b.textContent=on?'Stop recording':'Start recording';}
  const p=$('#push');if(p){p.disabled=on;p.textContent=on?'Push to GitHub (stop the recording first)':'Push to GitHub';}
  loadLogs();}
$('#rec').onclick=()=>{const t=[...$$('.tab')].find(x=>x.textContent==='Logs');if(t)t.click();};
const recbtn=$('#recbtn');if(recbtn)recbtn.onclick=async()=>{
  if(recording&&!confirm('Stop the recording? The log is closed and saved.'))return;
  if(!recording&&!canOk&&!confirm('No CAN data is arriving right now: the log would be empty. Start anyway?'))return;
  recbtn.disabled=true;const r=await (await fetch(recording?'/rec/stop':'/rec/start',{method:'POST'})).json();
  recbtn.disabled=false;if(!r.ok)alert(r.error);recording=null;poll();};
async function poll(){try{const j=await (await fetch('/status')).json();
  $('#st').textContent=j.status+'  |  '+j.marks+' marks';setRec(!!j.recording);
  document.body.style.paddingBottom=($('footer').offsetHeight+24)+'px';
  const c=j.counts||{};$$('.b').forEach(b=>{const n=c[b.dataset.l]||0,g=+b.dataset.g;
    b.querySelector('.n').textContent=n+'/'+g;b.classList.toggle('some',n>0&&n<g);b.classList.toggle('done',n>=g);});
  const pi=j.pi||{},tc=pi.temp,el=$('#temp'),th=pi.throttled;
  el.textContent=tc==null?'Pi --':('Pi '+tc.toFixed(0)+'\u00b0C');
  el.className=tc==null?'':(tc>=80?'hot':tc>=70?'warm':'ok');
  const cn=j.can||{},ce=$('#can'),bad=cn.age==null||cn.age>3;canOk=!bad;
  ce.textContent=bad?'NO CAN DATA':('CAN '+cn.fps+'/s');ce.className=bad?'hot':'ok';
  $('#tnote').textContent=bad?'No CAN frames from the ESP32: unplug and replug its USB cable, then Ctrl+C and restart capture.py':th&&th.now?'Pi is slowing down from heat or low power right now':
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


def make_server(rec, port, log_dir=None, new_path=None):
    """rec needs .mark(label) and .status(); for the Logs tab also .path, .recording,
    .stop_recording() and .start_recording(path). new_path() names a new recording."""
    marks = {"n": 0}
    counts = {}  # label -> taps this recording

    def recording():
        return getattr(rec, "recording", True)

    def current():
        return getattr(rec, "path", None) if recording() else None
    health = {"at": 0.0, "v": {"temp": None, "throttled": None}}

    def cached_health():
        if time.monotonic() - health["at"] > 3:  # vcgencmd is cheap, but no need every second
            health["v"], health["at"] = pi_health(), time.monotonic()
        return health["v"]

    can = {"at": time.monotonic(), "total": getattr(rec, "total", 0), "fps": 0}

    def can_health():
        """Live CAN rate, so a session with a stuck ESP32 shows up before it wastes a drive."""
        now, total = time.monotonic(), getattr(rec, "total", 0)
        if now - can["at"] >= 0.9:
            can["fps"] = round((total - can["total"]) / (now - can["at"]))
            can["at"], can["total"] = now, total
        last = getattr(rec, "last_frame", None)
        return {"fps": can["fps"], "age": None if last is None else round(now - last, 1)}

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

        def do_GET(self):  # noqa: N802
            if self.path == "/":
                self._send(200, page_html(), "text/html; charset=utf-8")
            elif self.path == "/logs":
                cur = current()
                logs = list_logs(log_dir, cur) if log_dir else []
                self._send(200, json.dumps({"logs": logs, "current": os.path.basename(cur) if cur else None}))
            elif self.path == "/status":
                self._send(200, json.dumps({"status": rec.status(), "marks": marks["n"], "counts": counts, "pi": cached_health(),
                                            "recording": recording(), "can": can_health()}))
            else:
                self._send(404, "{}")

        def do_POST(self):
            length = min(int(self.headers.get("Content-Length") or 0), 500)
            body = self.rfile.read(length).decode("utf-8", "replace")
            if self.path == "/mark":
                if not recording():
                    self._send(400, json.dumps({"ok": False, "error": "not recording: tap Start recording on the Logs tab"}))
                    return
                label = clean_label(body)
                if not label:
                    self._send(400, json.dumps({"ok": False, "error": "empty label"}))
                    return
                rec.mark(label)
                marks["n"] += 1
                counts[label] = counts.get(label, 0) + 1
                print(f"  {time.strftime('%H:%M:%S')} marked {label}   ({rec.status()})", flush=True)
                self._send(200, json.dumps({"ok": True, "label": label}))
            elif self.path in ("/rec/stop", "/stop"):
                if hasattr(rec, "stop_recording"):
                    rec.stop_recording()
                    print(f"  {time.strftime('%H:%M:%S')} recording stopped: {getattr(rec, 'path', '')}", flush=True)
                self._send(200, json.dumps({"ok": True}))
            elif self.path == "/rec/start":
                if recording():
                    self._send(400, json.dumps({"ok": False, "error": "already recording"}))
                elif not (new_path and hasattr(rec, "start_recording")):
                    self._send(400, json.dumps({"ok": False, "error": "can't start from here"}))
                else:
                    rec.start_recording(new_path())
                    counts.clear()
                    marks["n"] = 0
                    print(f"  {time.strftime('%H:%M:%S')} recording to {rec.path}", flush=True)
                    self._send(200, json.dumps({"ok": True, "name": os.path.basename(rec.path)}))
            elif self.path == "/logs/push":
                if recording():
                    self._send(400, json.dumps({"ok": False, "message": "stop the recording first"}))
                elif not log_dir:
                    self._send(400, json.dumps({"ok": False, "message": "no log folder"}))
                else:
                    r = push_logs(log_dir)
                    print(f"  {time.strftime('%H:%M:%S')} push: {r['message']}", flush=True)
                    self._send(200 if r["ok"] else 400, json.dumps(r))
            elif self.path in ("/logs/rename", "/logs/delete"):
                try:
                    req = json.loads(body or "{}")
                    if not log_dir:
                        raise ValueError("no log folder")
                    cur = current()
                    if self.path == "/logs/rename":
                        if cur and os.path.basename(cur) == req.get("name"):
                            raise ValueError("this recording is still running: stop it first")
                        new = rename_log(log_dir, req.get("name", ""), str(req.get("to", "")))
                        self._send(200, json.dumps({"ok": True, "name": new}))
                    else:
                        delete_log(log_dir, req.get("name", ""), cur)
                        self._send(200, json.dumps({"ok": True}))
                except (ValueError, OSError) as e:
                    self._send(400, json.dumps({"ok": False, "error": str(e)}))
            else:
                self._send(404, "{}")

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.daemon_threads = True
    return server


def run(rec, port=8080, log_dir=None, new_path=None):
    """Serve the label page until Ctrl+C (stopping a recording keeps the page up)."""
    server = make_server(rec, port, log_dir, new_path)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        while True:
            time.sleep(1)
    finally:
        server.shutdown()
        server.server_close()
