// Small schematic renderer shared by wiring-diagram.html and capture-diagram.html.
// Parts and wires have fixed coordinates; `st` lists the stages an item is shown in.
const NS = 'http://www.w3.org/2000/svg';
const COL = {
  v12:'#d62828', pgnd:'#e07b00', v5:'#8e44ad', canh:'#2a9d48', canl:'#2a9d48', sgnd:'#3a9ad9',
  v33:'#d6336c', lgnd:'#6c757d', sig:'#c99000', usb:'#1f6feb', gps:'#0a9396', dsi:'#343a40', off:'#adb5bd',
};
const FUSECOL = { '2 A':'#9aa3ad', '3 A':'#8e44ad', '5 A':'#d2b48c' };

function el(tag, attrs, parent, text) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) if (attrs[k] != null) e.setAttribute(k, attrs[k]);
  if (text != null) e.textContent = text;
  if (parent) parent.appendChild(e);
  return e;
}
const shown = (it, stage) => !it.st || it.st.includes(stage);

// ---------- symbols ----------
function fuseSym(g, cx, cy, rating, small) {
  const w = small ? 36 : 52, h = small ? 16 : 24;
  el('rect', { x:cx - w / 2, y:cy - h / 2, width:w, height:h, rx:4, fill:FUSECOL[rating] || '#ccc', stroke:'#222', 'stroke-width':1.5 }, g);
  el('text', { x:cx, y:cy + (small ? 4 : 5), 'text-anchor':'middle', 'font-size':small ? 10 : 13, 'font-weight':800,
               fill:rating === '3 A' ? '#fff' : '#111' }, g, rating);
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
    el('text', { x:cx, y:cy + 3.5, 'text-anchor':'middle', 'font-size':9.5, 'font-weight':700, fill:c ? '#fff' : '#868e96' }, g, n);
  }
  el('text', { x:x + 100, y:y + 84, 'text-anchor':'middle', 'font-size':11, fill:'#555' }, g, 'OBD2 socket seen from the front');
}
function piHeader(g, x0, y0, used) {
  // 2 x 10 rows (pins 1-20). Odd pins at x0, even at x0 + 30, 26 px per row.
  el('rect', { x:x0 - 15, y:y0 - 14, width:60, height:10 * 26 + 2, rx:4, fill:'#1e1e1e' }, g);
  for (let r = 0; r < 10; r++) for (let s = 0; s < 2; s++) {
    const n = r * 2 + s + 1, c = used[n];
    el('circle', { cx:x0 + s * 30, cy:y0 + r * 26, r:9.5, fill:c || '#ced4da', stroke:'#111', 'stroke-width':1 }, g);
    el('text', { x:x0 + s * 30, y:y0 + r * 26 + 3.5, 'text-anchor':'middle', 'font-size':9.5, 'font-weight':800, fill:c ? '#fff' : '#495057' }, g, n);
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
    const g = el('g', {}, gP);
    const isNew = !M.noBadges && p.st && p.st[0] === stage && stage !== M.stages[0];
    el('rect', { x:p.x, y:p.y, width:p.w, height:p.h, rx:8, fill:p.fill || '#fff', stroke:isNew ? '#2a9d48' : '#495057',
                 'stroke-width':isNew ? 3 : 1.6 }, g);
    el('text', { x:p.x + 12, y:p.y + (p.ty || 22), 'font-size':15, 'font-weight':800, fill:'#111' }, g, p.title);
    if (p.sub) el('text', { x:p.x + 12, y:p.y + (p.ty || 22) + 16, 'font-size':11.5, fill:'#666' }, g, typeof p.sub === 'function' ? p.sub(stage) : p.sub);
    if (isNew) {
      const [bx, by] = p.badgeAt ? [p.x + p.badgeAt[0], p.y + p.badgeAt[1]] : [p.x + p.w - 8, p.y - 5];
      const t = el('text', { x:bx, y:by, 'text-anchor':'end', 'font-size':11, 'font-weight':800, fill:'#fff' }, null, 'NEW IN THIS STAGE');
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
    el('path', { d, fill:'none', stroke:'#fff', 'stroke-width':(w.width || 3.5) + 4, 'stroke-linejoin':'round' }, gW);
    el('path', { d, fill:'none', stroke:w.c, 'stroke-width':w.width || 3.5, 'stroke-linejoin':'round', 'stroke-linecap':'round', 'stroke-dasharray':w.dash }, gW);
    for (const [x, y] of (w.dots || [])) el('circle', { cx:x, cy:y, r:5.5, fill:w.c, stroke:'#fff', 'stroke-width':1.5 }, gD);
    for (const gd of (w.gnd || [])) groundSym(gW, gd[0], gd[1]);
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
             ['3.3 V', COL.v33], ['Logic ground', COL.lgnd], ['Data / signal', COL.sig], ['USB data', COL.usb], ['GPS serial', COL.gps], ['DSI ribbon', COL.dsi]];
  return L.map(([t, c, d]) => `<span><svg width="34" height="10"><line x1="2" y1="5" x2="32" y2="5" stroke="${c}" stroke-width="4" ${d ? `stroke-dasharray="${d}"` : ''}/></svg>${t}</span>`).join('')
    + `<span><svg width="22" height="22"><line x1="11" y1="2" x2="11" y2="9" stroke="${COL.pgnd}" stroke-width="3"/><line x1="3" y1="10" x2="19" y2="10" stroke="${COL.pgnd}" stroke-width="3"/><line x1="6" y1="15" x2="16" y2="15" stroke="${COL.pgnd}" stroke-width="3"/><line x1="9" y1="20" x2="13" y2="20" stroke="${COL.pgnd}" stroke-width="3"/></svg>Chassis ground: every one goes to the same bolt</span>`
    + `<span><svg width="30" height="16"><path d="M1 12 L9 12 A6 6 0 0 1 21 12 L29 12" fill="none" stroke="#333" stroke-width="2.5"/></svg>Wires cross, not connected</span>`
    + `<span><svg width="16" height="16"><circle cx="8" cy="8" r="5.5" fill="#333"/></svg>Junction: connected</span>`;
}
