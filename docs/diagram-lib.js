// Small schematic renderer shared by wiring-diagram.html and capture-diagram.html.
// Parts and wires have fixed coordinates; `st` lists the stages an item is shown in.
const NS = 'http://www.w3.org/2000/svg';
const COL = {
  v12:'#d62828', pgnd:'#e07b00', v5:'#8e44ad', canh:'#2a9d48', canl:'#2a9d48', sgnd:'#3a9ad9',
  v33:'#d6336c', lgnd:'#6c757d', sig:'#c99000', usb:'#1f6feb', gps:'#0a9396', i2c:'#8d6e63', dsi:'#343a40', off:'#adb5bd',
};
const FUSECOL = { '2 A':'#9aa3ad', '3 A':'#8e44ad', '5 A':'#d2b48c' };

// ---------- light / dark theme ----------
// Diagrams are drawn with light-theme colours; in dark mode el() swaps them through this map.
const DARK = {
  '#fff':'#161b22', '#111':'#e6edf3', '#222':'#8b949e', '#333':'#c9d1d9', '#555':'#9da7b3', '#666':'#9da7b3',
  '#888':'#7d8590', '#868e96':'#7d8590', '#999':'#7d8590', '#495057':'#8b949e', '#adb5bd':'#6e7681', '#ced4da':'#3d444d',
  '#f1f3f5':'#21262d', '#1e1e1e':'#010409', '#eef8f0':'#132a1b', '#f3f8ff':'#131d2b', '#fff3e0':'#2d2214',
  '#343a40':'#9198a1', '#6c757d':'#a2abb5', '#1f6feb':'#4493f8', '#d62828':'#f0524f', '#8e44ad':'#b07fd6', '#0a9396':'#21b8bb', '#8d6e63':'#c4a597',
};
const isDark = () => document.documentElement.dataset.theme === 'dark';
const themed = v => (isDark() && DARK[v]) || v;

function setupTheme(redraw) {
  let t = null; try { t = localStorage.getItem('diagramTheme'); } catch (e) {}
  document.documentElement.dataset.theme = t || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  const css = document.createElement('style');
  css.textContent = `
  .bar .theme { margin-left:auto; }
  html[data-theme=dark] body { background:#0d1117; color:#e6edf3; }
  html[data-theme=dark] .lead { color:#9da7b3; }
  html[data-theme=dark] a { color:#58a6ff; }
  html[data-theme=dark] .bar button { background:#161b22; color:#e6edf3; border-color:#30363d; }
  html[data-theme=dark] .bar button.on { background:#1f6feb; border-color:#1f6feb; color:#fff; }
  html[data-theme=dark] svg#dia { background:#161b22; border-color:#30363d; }
  html[data-theme=dark] .legend { color:#c9d1d9; }
  html[data-theme=dark] .box { background:#161b22; border-color:#30363d; }
  html[data-theme=dark] .box.fuse { background:#1b1830; border-color:#6e56cf; }
  html[data-theme=dark] .box.warn { background:#231c10; border-color:#9a6b1f; }
  html[data-theme=dark] th { background:#21262d; color:#9da7b3; }
  html[data-theme=dark] th, html[data-theme=dark] td { border-color:#21262d; }
  html[data-theme=dark] .grp td { background:#1c2128; color:#c9d1d9; }
  html[data-theme=dark] .fz { border-color:#8b949e; }
  html[data-theme=dark] .dtip { background:#1c2128; color:#e6edf3; border-color:#30363d; box-shadow:0 14px 40px rgba(0,0,0,.6); }
  html[data-theme=dark] .dtip .k { color:#9da7b3; }
  html[data-theme=dark] .dtip .row { background:#262c36; }
  html[data-theme=dark] .dtip .row b { color:#adbac7; }
  html[data-theme=dark] .dtip .warn { background:#2d2210; border-color:#9a6b1f; }`;
  document.head.appendChild(css);
  const b = document.createElement('button'); b.className = 'theme';
  const label = () => { b.textContent = isDark() ? '☀ Light mode' : '☾ Dark mode'; };
  label();
  b.onclick = () => {
    const n = isDark() ? 'light' : 'dark';
    document.documentElement.dataset.theme = n;
    try { localStorage.setItem('diagramTheme', n); } catch (e) {}
    label(); redraw();
  };
  document.getElementById('bar').appendChild(b);
}

function el(tag, attrs, parent, text) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) if (attrs[k] != null) e.setAttribute(k, k === 'fill' || k === 'stroke' ? themed(attrs[k]) : attrs[k]);
  if (text != null) e.textContent = text;
  if (parent) parent.appendChild(e);
  return e;
}
const shown = (it, stage) => !it.st || it.st.includes(stage);

// ---------- hover cards ----------
let TIP = null;
function tipEl() {
  if (TIP) return TIP;
  const css = document.createElement('style');
  css.textContent = `
  .dtip { position:fixed; z-index:50; width:440px; max-width:calc(100vw - 24px); background:#fff; color:#111;
          border:1px solid #adb5bd; border-left:10px solid #333; border-radius:12px; box-shadow:0 14px 40px rgba(0,0,0,.28);
          padding:14px 20px 16px; font:15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; pointer-events:none; display:none; }
  .dtip .k { font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:.05em; color:#666; }
  .dtip h4 { margin:2px 0 8px; font-size:19px; line-height:1.3; }
  .dtip p { margin:7px 0; } .dtip ul { margin:6px 0; padding-left:20px; } .dtip li { margin:3px 0; }
  .dtip .row { display:grid; grid-template-columns:110px 1fr; gap:4px 10px; margin:8px 0; padding:8px 10px; background:#f5f6f8; border-radius:8px; font-size:14px; }
  .dtip .row b { color:#444; }
  .dtip .warn { background:#fff4e0; border:1px solid #f0b35a; border-radius:8px; padding:7px 10px; margin-top:8px; font-size:14px; }
  svg .hov { cursor:help; }`;
  document.head.appendChild(css);
  TIP = document.createElement('div'); TIP.className = 'dtip'; document.body.appendChild(TIP);
  return TIP;
}
function moveTip(e) {
  const d = tipEl(), w = d.offsetWidth, h = d.offsetHeight;
  let x = e.clientX + 22, y = e.clientY + 18;
  if (x + w > innerWidth - 10) x = Math.max(10, e.clientX - w - 22);
  if (y + h > innerHeight - 10) y = Math.max(10, innerHeight - h - 10);
  d.style.left = x + 'px'; d.style.top = y + 'px';
}
function bindTip(node, tip, color, onIn, onOut) {
  if (!tip) return;
  node.classList.add('hov');
  node.addEventListener('mouseenter', e => {
    const d = tipEl();
    const facts = tip.facts ? `<div class="row">${tip.facts.map(([a, b]) => `<b>${a}</b><span>${b}</span>`).join('')}</div>` : '';
    d.innerHTML = `<div class="k">${tip.k || ''}</div><h4>${tip.t}</h4>${facts}${tip.h || ''}${tip.warn ? `<div class="warn">⚠ ${tip.warn}</div>` : ''}`;
    d.style.borderLeftColor = color || '#333'; d.style.display = 'block'; moveTip(e); if (onIn) onIn();
  });
  node.addEventListener('mousemove', moveTip);
  node.addEventListener('mouseleave', () => { tipEl().style.display = 'none'; if (onOut) onOut(); });
}
const tipFor = (M, id, stage) => { const t = M.tips && M.tips[id]; return typeof t === 'function' ? t(stage) : t; };

// ---------- symbols ----------
function fuseSym(g, cx, cy, rating, small) {
  const w = small ? 36 : 52, h = small ? 16 : 24;
  el('rect', { x:cx - w / 2, y:cy - h / 2, width:w, height:h, rx:4, fill:FUSECOL[rating] || '#ccc', stroke:'#222', 'stroke-width':1.5 }, g);
  el('text', { x:cx, y:cy + (small ? 4 : 5), 'text-anchor':'middle', 'font-size':small ? 10 : 13, 'font-weight':800,
               fill:rating === '3 A' ? '#fefefe' : '#000' }, g, rating);
}
function groundSym(g, x, y) {
  el('line', { x1:x, y1:y, x2:x, y2:y + 12, stroke:COL.pgnd, 'stroke-width':3 }, g);
  [26, 17, 8].forEach((w, i) => el('line', { x1:x - w / 2, y1:y + 13 + i * 6, x2:x + w / 2, y2:y + 13 + i * 6, stroke:COL.pgnd, 'stroke-width':3 }, g));
}
function obdFace(g, x, y, used) {
  // J1962 socket, seen from the front: pins 1-8 on top, 9-16 below.
  el('path', { d:`M${x} ${y} L${x + 200} ${y} L${x + 186} ${y + 66} L${x + 14} ${y + 66} Z`, fill:'#f1f3f5', stroke:'#333', 'stroke-width':1.5 }, g);
  for (let i = 0; i < 16; i++) {
    const top = i < 8, n = i + 1, cx = x + 22 + (i % 8) * 22.3, cy = y + (top ? 20 : 47);
    const c = used[n];
    el('circle', { cx, cy, r:9, fill:c || '#fff', stroke:c ? '#222' : '#adb5bd', 'stroke-width':c ? 1.6 : 1 }, g);
    el('text', { x:cx, y:cy + 3.5, 'text-anchor':'middle', 'font-size':9.5, 'font-weight':700, fill:c ? '#fefefe' : '#868e96' }, g, n);
  }
  el('text', { x:x + 100, y:y + 84, 'text-anchor':'middle', 'font-size':11, fill:'#555' }, g, 'OBD2 socket seen from the front');
}
function piHeader(g, x0, y0, used) {
  // 2 x 10 rows (pins 1-20). Odd pins at x0, even at x0 + 30, 26 px per row.
  el('rect', { x:x0 - 15, y:y0 - 14, width:60, height:10 * 26 + 2, rx:4, fill:'#1e1e1e' }, g);
  for (let r = 0; r < 10; r++) for (let s = 0; s < 2; s++) {
    const n = r * 2 + s + 1, c = used[n];
    el('circle', { cx:x0 + s * 30, cy:y0 + r * 26, r:9.5, fill:c || '#ced4da', stroke:'#111', 'stroke-width':1 }, g);
    el('text', { x:x0 + s * 30, y:y0 + r * 26 + 3.5, 'text-anchor':'middle', 'font-size':9.5, 'font-weight':800, fill:c ? '#fefefe' : '#495057' }, g, n);
  }
}

// ---------- the renderer ----------
function drawDiagram(svg, M, stage) {
  svg.innerHTML = '';
  svg.setAttribute('viewBox', `0 0 ${M.w} ${M.h}`);
  el('rect', { x:0, y:0, width:M.w, height:M.h, fill:'#fff' }, svg);
  const gP = el('g', {}, svg), gW = el('g', {}, svg), gT = el('g', {}, svg), gD = el('g', {}, svg);

  for (const p of M.parts) {
    if (!shown(p, stage)) continue;
    const g = el('g', { 'data-pid':p.id || '' }, gP);
    bindTip(g, tipFor(M, p.id, stage), '#495057',
            () => g.firstChild.setAttribute('stroke-width', 4), () => g.firstChild.setAttribute('stroke-width', isNew ? 3 : 1.6));
    const isNew = !M.noBadges && p.st && p.st[0] === stage && stage !== M.stages[0];
    el('rect', { x:p.x, y:p.y, width:p.w, height:p.h, rx:8, fill:p.fill || '#fff', stroke:isNew ? '#2a9d48' : '#495057',
                 'stroke-width':isNew ? 3 : 1.6 }, g);
    el('text', { x:p.x + 12, y:p.y + (p.ty || 22), 'font-size':15, 'font-weight':800, fill:'#111' }, g, p.title);
    if (p.sub) el('text', { x:p.x + 12, y:p.y + (p.ty || 22) + 16, 'font-size':11.5, fill:'#666' }, g, typeof p.sub === 'function' ? p.sub(stage) : p.sub);
    if (isNew) {
      const [bx, by] = p.badgeAt ? [p.x + p.badgeAt[0], p.y + p.badgeAt[1]] : [p.x + p.w - 8, p.y - 5];
      const t = el('text', { x:bx, y:by, 'text-anchor':'end', 'font-size':11, 'font-weight':800, fill:'#fefefe' }, null, 'NEW IN THIS STAGE');
      const r = el('rect', { rx:4, fill:'#2a9d48' }, g); g.appendChild(t);
      const bb = t.getBBox(); r.setAttribute('x', bb.x - 6); r.setAttribute('y', bb.y - 2); r.setAttribute('width', bb.width + 12); r.setAttribute('height', bb.height + 4);
    }
    if (p.draw) p.draw(g, p, stage);
    for (const pin of (p.pins || [])) {
      if (!shown(pin, stage)) continue;
      const [x, y, side, label, col] = pin.at;
      el('circle', { cx:x, cy:y, r:4.5, fill:'#fff', stroke:col || '#333', 'stroke-width':2.2 }, gD);
      if (!label) continue;
      const t = { l:[x + 9, y + 4, 'start'], r:[x - 9, y + 4, 'end'], t:[x, y + 17, 'middle'], b:[x, y - 9, 'middle'] }[side];
      el('text', { x:t[0], y:t[1], 'text-anchor':t[2], 'font-size':12, 'font-weight':700, fill:col && col !== COL.off ? '#111' : '#888' }, g, label);
    }
  }

  const wires = M.wires.filter(w => shown(w, stage));
  // vertical segments of every visible wire, for line hops
  const verts = [];
  wires.forEach((w, wi) => w.pts.forEach((p, i) => {
    const q = w.pts[i + 1];
    if (q && p[0] === q[0]) verts.push({ wi, x:p[0], y1:Math.min(p[1], q[1]), y2:Math.max(p[1], q[1]) });
  }));
  wires.forEach((w, wi) => {
    let d = `M${w.pts[0][0]} ${w.pts[0][1]}`;
    for (let i = 1; i < w.pts.length; i++) {
      const [ax, ay] = w.pts[i - 1], [bx, by] = w.pts[i];
      if (ay === by && ax !== bx) {
        const s = Math.sign(bx - ax);
        const hops = verts.filter(v => v.wi !== wi && v.x > Math.min(ax, bx) + 8 && v.x < Math.max(ax, bx) - 8 && ay > v.y1 + 8 && ay < v.y2 - 8)
                          .map(v => v.x).sort((a, b) => s * (a - b));
        for (const hx of hops) d += ` L${hx - s * 7} ${ay} A7 7 0 0 ${s > 0 ? 1 : 0} ${hx + s * 7} ${ay}`;
      }
      d += ` L${bx} ${by}`;
    }
    const gw = el('g', { 'data-wid':w.id || '' }, gW), sw = w.width || 3.5;
    el('path', { d, fill:'none', stroke:'#fff', 'stroke-width':sw + 4, 'stroke-linejoin':'round' }, gw);
    const vis = el('path', { d, fill:'none', stroke:w.c, 'stroke-width':sw, 'stroke-linejoin':'round', 'stroke-linecap':'round', 'stroke-dasharray':w.dash }, gw);
    const hit = el('path', { d, fill:'none', stroke:'transparent', 'stroke-width':18, 'pointer-events':'stroke' }, gw);
    bindTip(hit, tipFor(M, w.id, stage), w.c, () => {
      for (const o of gW.children) o.style.opacity = o.getAttribute('data-wid') === w.id ? 1 : 0.18;
      for (const o of gW.children) if (o.getAttribute('data-wid') === w.id) o.children[1].setAttribute('stroke-width', sw + 2.5);
    }, () => {
      for (const o of gW.children) { o.style.opacity = 1; if (o.children[1]) o.children[1].setAttribute('stroke-width', o === gw ? sw : o.children[1].getAttribute('stroke-width')); }
      for (const o of gW.children) if (o.getAttribute('data-wid') === w.id) o.children[1].setAttribute('stroke-width', sw);
      if (window.__reapplyHL) window.__reapplyHL();
    });
    for (const [x, y] of (w.dots || [])) el('circle', { cx:x, cy:y, r:5.5, fill:w.c, stroke:'#fff', 'stroke-width':1.5 }, gD);
    for (const gd of (w.gnd || [])) groundSym(gw, gd[0], gd[1]);
    if (w.label) {
      const [tx, ty, text] = w.label;
      const t = el('text', { x:tx, y:ty, 'text-anchor':'middle', 'font-size':11.5, 'font-weight':700, fill:'#111' }, null, text);
      const r = el('rect', { rx:4, fill:'#fff', stroke:w.c, 'stroke-width':1.5 }, gT); gT.appendChild(t);
      const bb = t.getBBox(); r.setAttribute('x', bb.x - 6); r.setAttribute('y', bb.y - 3); r.setAttribute('width', bb.width + 12); r.setAttribute('height', bb.height + 6);
    }
  });
  for (const n of (M.notes || [])) if (shown(n, stage))
    el('text', { x:n.x, y:n.y, 'text-anchor':n.a || 'start', 'font-size':n.size || 11.5, fill:n.c || '#555', 'font-weight':n.b ? 700 : 400 }, gT, n.text);
}

function legendHTML() {
  const L = [['+12 V (always-on / switched)', COL.v12], ['ACC 12 V (on with the key)', COL.v12, '9 6'], ['Chassis ground', COL.pgnd],
             ['5 V USB power', COL.v5], ['CAN-H', COL.canh], ['CAN-L', COL.canl, '7 5'], ['Signal ground (OBD pin 5)', COL.sgnd],
             ['3.3 V', COL.v33], ['Logic ground', COL.lgnd], ['Data / signal', COL.sig], ['USB data', COL.usb], ['GPS serial', COL.gps], ['Compass I²C', COL.i2c], ['DSI ribbon', COL.dsi]];
  return L.map(([t, c, d]) => `<span><svg width="34" height="10"><line x1="2" y1="5" x2="32" y2="5" stroke="${themed(c)}" stroke-width="4" ${d ? `stroke-dasharray="${d}"` : ''}/></svg>${t}</span>`).join('')
    + `<span><svg width="22" height="22"><line x1="11" y1="2" x2="11" y2="9" stroke="${COL.pgnd}" stroke-width="3"/><line x1="3" y1="10" x2="19" y2="10" stroke="${COL.pgnd}" stroke-width="3"/><line x1="6" y1="15" x2="16" y2="15" stroke="${COL.pgnd}" stroke-width="3"/><line x1="9" y1="20" x2="13" y2="20" stroke="${COL.pgnd}" stroke-width="3"/></svg>Chassis ground: every one goes to the same bolt</span>`
    + `<span><svg width="30" height="16"><path d="M1 12 L9 12 A6 6 0 0 1 21 12 L29 12" fill="none" stroke="currentColor" stroke-width="2.5"/></svg>Wires cross, not connected</span>`
    + `<span><svg width="16" height="16"><circle cx="8" cy="8" r="5.5" fill="currentColor"/></svg>Junction: connected</span>`;
}

// Highlight a set of wires (by id) and parts (by id); everything else fades. Empty lists = reset.
function hlDiagram(svg, wids, pids) {
  const on = (wids && wids.length) || (pids && pids.length);
  for (const g of svg.querySelectorAll('[data-wid]')) {
    const hit = on && wids && wids.includes(g.getAttribute('data-wid'));
    g.style.opacity = !on || hit ? 1 : 0.12;
    const v = g.children[1];
    if (v) {
      if (!v.dataset.sw) v.dataset.sw = v.getAttribute('stroke-width');
      v.setAttribute('stroke-width', hit ? +v.dataset.sw + 2.5 : v.dataset.sw);
    }
  }
  for (const g of svg.querySelectorAll('[data-pid]')) {
    const r = g.firstChild; if (!r) continue;
    if (!r.dataset.stroke) { r.dataset.stroke = r.getAttribute('stroke'); r.dataset.sw = r.getAttribute('stroke-width'); }
    const hit = on && pids && pids.includes(g.getAttribute('data-pid'));
    r.setAttribute('stroke', hit ? '#1f6feb' : r.dataset.stroke);
    r.setAttribute('stroke-width', hit ? 4.5 : r.dataset.sw);
    g.style.opacity = !on || hit || !(pids && pids.length) ? 1 : 0.55;
  }
}
