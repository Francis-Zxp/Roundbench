/* 白宫 v4.4 · 对话线：谁和谁在说话，头顶之间就连一条会流动的虚线弧；每个人头顶一枚短短的状态标签，小尾巴指着主人（v4.12）。
   这一层是叠在 WebGL 画布上的一张 SVG + 几枚小 DOM 胶囊，不进 three 场景（文字和虚线要保持清晰的像素边）。
   工作室每帧只给它「谁连谁、谁说什么」和「每个人头顶在屏幕上的哪里」，这里只改坐标和属性：
   虚线、箭头、跑动的小圆点都是创建一次、之后只改 d / transform，不重建 DOM。
   用法：
     const talk = createTalkLines(wrapEl, { font });        // 放在画布之后、CSS2D 气泡之前
     talk.sync(links, tags);   // 变化时才调：links [{from,to,both,c1,c2}]，tags [{id,text,kind,prio}]
     talk.frame(t, { at, reduced, avoid });   // 每次渲染后调：at(id) → {nx,ny,cx,cy,radius}（头顶、身体中心，屏幕像素）
     talk.setTheme(dark); talk.clear(); talk.dispose();
   标签里的记号和颜色来自 状态.js（NowState.mark，--st-* 变量），和面板、节奏轨道是同一套。
   减少动态：虚线静止，不跑点、不脉动，淡入淡出直接切换。 */
import * as THREE from 'three';

const NS = 'http://www.w3.org/2000/svg';
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const smooth = (u) => { u = clamp(u, 0, 1); return u * u * (3 - 2 * u); };
const DOT_GAP = 8.5, FLOW = 20, FADE = 0.42, LEAVE = 0.32;
const STYLE_ID = 'hall3d-talk-style';
const CSS = `.hall3d-talk{position:absolute;inset:0;pointer-events:none;overflow:hidden;--tk-bg:#fbfaf8;--tk-ink:#1c1d21;--tk-line:rgba(28,29,33,.14)}
.hall3d-talk[data-dark="1"]{--tk-bg:#1f2129;--tk-ink:#eef0f6;--tk-line:rgba(255,255,255,.17)}
.hall3d-talk>svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.hall3d-say{position:absolute;left:0;top:0;display:flex;align-items:center;gap:5px;height:22px;box-sizing:border-box;padding:0 10px 0 7px;border-radius:11px;white-space:nowrap;
  background:var(--tk-bg);color:var(--tk-ink);border:1px solid var(--tk-line);
  box-shadow:0 6px 14px -8px rgba(10,14,30,.45);font:600 12px/1 var(--tk-font,"Segoe UI",sans-serif);letter-spacing:.01em;
  opacity:0;transition:opacity .2s ease;will-change:transform}
.hall3d-say.on{opacity:1}
.hall3d-say i{flex:none;font-style:normal;color:var(--tk-ink)}
.hall3d-say .ns-mark{width:13px!important;height:13px!important}.hall3d-say .ns-mark>svg{width:100%;height:100%}
.hall3d-say[data-kind=run],.hall3d-say[data-kind=slow],.hall3d-say[data-kind=start]{color:var(--st-run)}
.hall3d-say[data-kind=wait],.hall3d-say[data-kind=queue],.hall3d-say[data-kind=unknown]{color:var(--st-wait)}
.hall3d-say[data-kind=done]{color:var(--st-done)}.hall3d-say[data-kind=fail]{color:var(--st-fail)}.hall3d-say[data-kind=stop]{color:var(--st-stop)}
.hall3d-say.small{padding:0;width:22px;justify-content:center}.hall3d-say.small>span:not(.ns-mark){display:none}
.hall3d-say>svg{position:absolute;left:0;top:100%;width:1px;height:1px;overflow:visible}
.hall3d-say>svg path{fill:var(--tk-bg);stroke:none}.hall3d-say>svg path+path{fill:none;stroke:var(--tk-line);stroke-linejoin:round;stroke-linecap:round}
.hall3d-say.receipt i{font:700 15px/1 sans-serif}
[data-feed] .hall3d-talk[data-demo="1"] .ns-beat{animation-play-state:running}
@media (prefers-reduced-motion:reduce){.hall3d-say{transition:none}}
.hall3d-talk[data-still="1"] .hall3d-say{transition:none}`;

function el(tag, attrs, parent) {
  const n = document.createElementNS(NS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(n);
  return n;
}
const bez = (S, C, E, u) => { const a = (1 - u) * (1 - u), b = 2 * (1 - u) * u, c = u * u; return [a * S[0] + b * C[0] + c * E[0], a * S[1] + b * C[1] + c * E[1]]; };
const norm = (x, y) => { const d = Math.hypot(x, y) || 1; return [x / d, y / d]; };

// 同一位置仍安全就沿用；演员移动或镜头切换时才换到另一侧。
export function labelPosition(a, width, height, blocked, W, H, last, preferred, centered = false) {
  const gap = 6, radius = a.radius || 0, side = width / 2 + gap + radius;
  const dx = width / 2 + gap + radius*.45, dy = height / 2 + gap;
  const row = height + gap;
  const candidates = [[dx,-dy],[-dx,-dy],[side,0],[-side,0],[0,-dy-row],[dx,-dy-row],[-dx,-dy-row],[side,dy],[-side,dy],[0,-dy-2*row]];
  if (centered) candidates.push([0,-dy]);
  for (const index of new Set([last, centered ? candidates.length - 1 : preferred, preferred, 1 - preferred, ...candidates.keys()])) {
    if (!candidates[index]) continue;
    const [ox,oy] = candidates[index], x = clamp(a.cx + ox, width / 2 + 3, W - width / 2 - 3), y = a.cy + oy;
    const r = { x0:x-width/2-2, x1:x+width/2+2, y0:y-height/2-2, y1:y+height/2+2 };
    if (r.x0 < 0 || r.x1 > W || r.y0 < 0 || r.y1 > H || blocked.some(q => r.x0 < q.x1 && r.x1 > q.x0 && r.y0 < q.y1 && r.y1 > q.y0)) continue;
    blocked.push(r); return { x, y, index };
  }
  return null;
}

/* 状态标签放哪：主人头顶正上方。灯罩、别人的头、别的标签挡住了，才一点点往旁边挪，挪到头的斜上方还不行就升一行；离别人比离主人近的位置不要。
   a = {x, y, r}：头顶在屏幕上的位置和头的半径；others 是其他人的头顶。返回标签中心相对头顶的偏移 */
const TAIL = 8, EDGE = 13;
export function bubblePosition(a, width, height, blocked, W, H, others = [], last = null) {
  const reach = width / 2 + a.r + 8, row = height + 7;
  const test = ([dx, dy]) => {
    const x = a.x + dx, y = a.y + dy, r = { x0: x - width / 2 - 2, x1: x + width / 2 + 2, y0: y - height / 2 - 2, y1: y + height / 2 + 2 };
    if (r.x0 < 0 || r.x1 > W || r.y0 < 0 || r.y1 > H || blocked.some((q) => r.x0 < q.x1 && r.x1 > q.x0 && r.y0 < q.y1 && r.y1 > q.y0)) return null;
    const away = (p) => Math.hypot(Math.max(r.x0 - p.x, 0, p.x - r.x1), Math.max(r.y0 - p.y, 0, p.y - r.y1)), mine = away(a);
    return others.some((o) => away(o) < mine) ? null : { x, y, dx, dy, rect: r };
  };
  if (last) { const same = test(last); if (same) return same; }
  for (let k = 0; k < 3; k++) for (let d = 0; d <= reach; d += 6) for (const dx of d ? [d, -d] : [0]) {
    const at = test([dx, -TAIL - height / 2 - k * row]); if (at) return at;
  }
  return null;
}
// 尾巴：从标签下沿伸向主人的头（指着头的轮廓上最近的一点）的小三角；隔得远时再接一根细线。坐标以标签左下角为原点
function tailPath(width, dx, drop, r) {
  const hx = width / 2 - dx, base = clamp(hx, EDGE, width - EDGE), cx = hx - base, cy = drop + r, far = Math.hypot(cx, cy) || 1;
  const len = Math.max(1, far - r), ux = cx / far, uy = cy / far, k = Math.min(len - 1.5, 10), x = base + ux * k, y = uy * k;
  const f = (n) => n.toFixed(1);
  return [`M${f(base - 5)} 0H${f(base + 5)}L${f(x)} ${f(y)}Z`, `M${f(base - 5)} .5L${f(x)} ${f(y)}L${f(base + 5)} .5` + (len > 18 ? `M${f(x)} ${f(y)}L${f(base + ux * (len - 3))} ${f(uy * (len - 3))}` : '')];
}

export function createTalkLines(parent, { font = '' } = {}) {
  if (!document.getElementById(STYLE_ID)) { const s = document.createElement('style'); s.id = STYLE_ID; s.textContent = CSS; document.head.appendChild(s); }
  const root = document.createElement('div'); root.className = 'hall3d-talk'; root.setAttribute('aria-hidden', 'true');
  if (font) root.style.setProperty('--tk-font', font);
  const svg = el('svg', { xmlns: NS }, root), gLines = el('g', {}, svg), gNodes = el('g', {}, svg);
  parent.appendChild(root);
  const links = new Map();   // key → 一条弧线的全部元素
  const nodes = new Map();   // id → 头顶的小节点
  const says = new Map();    // id → 状态小胶囊
  let linkSig = '', tagSig = '', wantTags = [], lastT = 0, still = false;
  const receipts = new Map();

  function makeLink(spec, t) {
    const g = el('g', {}, gLines);
    const glow = el('path', { fill: 'none', 'stroke-linecap': 'round', 'stroke-width': 9, opacity: 0.15 }, g);
    const dotsA = el('path', { fill: 'none', 'stroke-linecap': 'round', 'stroke-width': 3.2, 'stroke-dasharray': `0.01 ${DOT_GAP}` }, g);
    const dotsB = spec.both ? el('path', { fill: 'none', 'stroke-linecap': 'round', 'stroke-width': 3.2, 'stroke-dasharray': `0.01 ${DOT_GAP}` }, g) : null;
    const head = (c) => el('path', { d: 'M0 0 L-8.5 -4.4 Q-6.6 0 -8.5 4.4 Z', fill: c, stroke: c, 'stroke-width': 1.6, 'stroke-linejoin': 'round' }, g);
    const arrowB = head(spec.c2), arrowA = spec.both ? head(spec.c1) : null;
    const comet = spec.rehearsal ? [0, 1, 2].map((i) => el('circle', { r: 3.9 - i * 1.0, opacity: 0 }, g)) : null;
    const cometB = spec.rehearsal && spec.both ? [0, 1, 2].map((i) => el('circle', { r: 3.9 - i * 1.0, opacity: 0 }, g)) : null;
    glow.setAttribute('stroke', spec.c1); dotsA.setAttribute('stroke', spec.c1); if (dotsB) dotsB.setAttribute('stroke', spec.c2);
    comet?.forEach((c) => c.setAttribute('fill', spec.c1)); cometB?.forEach((c) => c.setAttribute('fill', spec.c2));
    return { g, glow, dotsA, dotsB, arrowA, arrowB, comet, cometB, spec, born: t, out: null, seed: Math.random() * 3, shown: true };
  }
  function nodeFor(id, color) {
    let n = nodes.get(id);
    if (!n) {
      const g = el('g', {}, gNodes), ring = el('circle', { r: 6.5, fill: 'none', 'stroke-width': 1.4, opacity: 0.4 }, g), dot = el('circle', { r: 3.2 }, g);
      n = { g, ring, dot, color: '', shown: true }; nodes.set(id, n);
    }
    if (n.color !== color) { n.color = color; n.ring.setAttribute('stroke', color); n.dot.setAttribute('fill', color); }
    return n;
  }
  function sayFor(id) {
    let s = says.get(id);
    if (!s) {
      const d = document.createElement('div'); d.className = 'hall3d-say'; d.innerHTML = '<i></i><span></span>'; root.appendChild(d);
      s = { d, span: d.lastChild, text: '', kind: '', on: false, x: NaN, y: NaN, width: 0 }; says.set(id, s);
    }
    return s;
  }
  function sync(ls, tags) {
    const sig = JSON.stringify(ls), tsig = JSON.stringify(tags);
    if (sig === linkSig && tsig === tagSig) return;
    linkSig = sig; tagSig = tsig; wantTags = tags;
    const keep = new Set(ls.map((l) => l.key));
    for (const [k, e] of links) if (!keep.has(k) && e.out == null) e.out = lastT;
    for (const l of ls) {
      const e = links.get(l.key);
      if (e && (e.spec.c1 !== l.c1 || e.spec.c2 !== l.c2 || !!e.spec.both !== !!l.both || !!e.spec.rehearsal !== !!l.rehearsal)) { e.g.remove(); links.delete(l.key); }
      else if (e && e.out != null) { e.out = null; e.born = lastT - FADE * 0.5; }
      if (!links.has(l.key)) links.set(l.key, makeLink(l, lastT));
      else links.get(l.key).spec = l;
    }
    const tkeep = new Set(tags.map((x) => x.id));
    for (const [id, s] of says) if (!tkeep.has(id) && s.on) { s.on = false; s.d.classList.remove('on'); }
    for (const x of tags) {
      const s = sayFor(x.id), kind = x.kind || 'run';
      if (!s.tail) { const svg = el('svg', { 'aria-hidden': 'true' }, s.d); s.tail = [el('path', {}, svg), el('path', { 'stroke-width': 1 }, svg)]; }
      if (s.text !== x.text) { s.text = x.text; s.span.textContent = x.text; s.width = 0; }
      if (s.kind !== kind) { s.kind = s.d.dataset.kind = kind; s.d.firstChild.outerHTML = globalThis.NowState ? globalThis.NowState.mark(kind, 13) : '<i>·</i>'; }
    }
  }
  function measure() { for (const s of says.values()) s.width = 0; }   // 字体到了，字宽会变
  function layout(S, E, d, k, avoid, sc) {
    // 拱高约 0.22 倍两点距离（弧顶离两端连线中点的高度），全景 28–110 像素，特写按缩放等比；低而柔和
    let h = clamp(d * 0.22, 28 * sc, 110 * sc) * 2 * (0.55 + 0.45 * k);
    const mx = (S[0] + E[0]) / 2, my = (S[1] + E[1]) / 2;
    // 议题板的下沿（avoid：{x0,x1,y0,y1} 是下沿两端的屏幕坐标）：弧顶不能高过它，至少还留 26 像素的弧度
    for (const r of avoid) if (mx > r.x0 && mx < r.x1) {
      const edge = r.y0 + (mx - r.x0) / (r.x1 - r.x0) * (r.y1 - r.y0);
      if (my - h / 2 < edge + 8) h = Math.max(20, (my - edge - 8) * 2);
    }
    if (my - h / 2 < 8) h = Math.max(16, (my - 8) * 2);   // 不出画面上沿
    // 两个头几乎上下对着时，弧线向右侧鼓出去，不然会变成一根竖线
    const dx = Math.abs(E[0] - S[0]), dy = Math.abs(E[1] - S[1]), side = Math.max(0, dy - 0.6 * dx) * 0.55;
    return [mx + side, my - h];
  }
  // 状态标签：按优先级摆，摆好的给后来的让位。头顶位置不跟着呼吸起伏，标签稳稳停住；换位置时滑过去
  function placeSays(t, ctx, at, inView, placed, W, H) {
    const reduced = !!ctx.reduced, dpr = globalThis.devicePixelRatio || 1, px = (v) => Math.round(v * dpr) / dpr, ids = ctx.ids || [];
    for (const x of wantTags.slice().sort((a, b) => (b.prio || 0) - (a.prio || 0))) {
      const s = sayFor(x.id), a = at(x.id), height = 22;
      if (!s.width) { s.d.classList.remove('small'); s.width = s.d.offsetWidth; s.d.classList.toggle('small', !!s.small); }
      let pos = null;
      if (a && inView(a)) {
        const head = { x: a.tx ?? a.nx, y: a.ty ?? a.ny, r: a.radius || 0 }, others = ids.filter((id) => id !== x.id).map(at).filter(Boolean).map((o) => ({ x: o.tx ?? o.nx, y: o.ty ?? o.ny }));
        // 原来的位置还能用就先不动；更好的位置空出来半秒以后再挪过去。写不下字的时候只留记号
        const taken = placed.filter((q) => q.id !== x.id);   // 自己的身子不算挡路
        const tryAt = (small, last) => bubblePosition(head, small ? height : s.width, height, taken, W, H, others, last);
        const full = tryAt(false), best = full || tryAt(true), small = !full, key = best && small + ':' + best.dx + ':' + best.dy;
        const kept = s.on && s.slot && s.key !== key ? tryAt(s.small, s.slot) : null;
        if (!kept || !best) s.since = null; else s.since ??= t;
        pos = kept && t - s.since < .5 ? kept : best;
        if (pos) {
          if (pos !== kept) { s.key = key; s.slot = [pos.dx, pos.dy]; if (small !== !!s.small) { s.small = small; s.d.classList.toggle('small', small); } }
          const width = s.small ? height : s.width, snap = !s.on || reduced || !Number.isFinite(s.ox), k = snap ? 1 : 1 - Math.exp(-14 * Math.max(0, t - (s.t ?? t)));
          s.ox = snap ? pos.dx : s.ox + (pos.dx - s.ox) * k; s.oy = snap ? pos.dy : s.oy + (pos.dy - s.oy) * k;
          if (Math.abs(s.ox - pos.dx) < .3 && Math.abs(s.oy - pos.dy) < .3) { s.ox = pos.dx; s.oy = pos.dy; }
          const left = px(head.x + s.ox - width / 2), top = px(head.y + s.oy - height / 2), tail = width + '|' + s.ox.toFixed(1) + '|' + s.oy.toFixed(1);
          if (left !== s.x || top !== s.y) { s.x = left; s.y = top; s.d.style.transform = `translate3d(${left}px,${top}px,0)`; }
          if (tail !== s.tailKey) { s.tailKey = tail; tailPath(width, s.ox, -s.oy - height / 2, head.r).forEach((d, i) => s.tail[i].setAttribute('d', d)); }
          s.rect = pos.rect; s.head = head; placed.push(pos.rect);
        }
      }
      s.t = t;
      if (!!pos !== s.on) { s.on = !!pos; s.d.classList.toggle('on', s.on); }
    }
  }
  function frame(t, ctx) {
    lastT = t;
    const reduced = !!ctx.reduced, avoid = ctx.avoid || [], sc = ctx.scale || 1, W = ctx.w || 1e5, H = ctx.h || 1e5;
    const inView = (a) => a.nx >= 0 && a.nx <= W && a.ny >= 0 && a.ny <= H;
    if (reduced !== still) { still = reduced; root.dataset.still = reduced ? '1' : '0'; }
    if (root.dataset.demo !== (ctx.demo ? '1' : '0')) root.dataset.demo = ctx.demo ? '1' : '0';
    const placed = [...(ctx.obstacles || [])], marks = ctx.marks || [];
    placeSays(t, ctx, ctx.at, inView, placed, W, H);
    // 弧线从说话的人那枚标签朝着对方的一头出发，落到对方标签顶上，不从字上穿过去；没有标签的人就是头顶
    const at = ctx.at, tagged = (id) => { const s = says.get(id); return s?.on && s.tail ? s.rect : null; };
    const end = (id, o, leaving) => {
      const a = at(id), q = a && tagged(id); if (!q) return a;
      const x = (q.x0 + q.x1) / 2, side = leaving && o && Math.abs(o.nx - x) > (q.x1 - q.x0) / 2 + 8;
      return side ? { ...a, nx: o.nx < x ? q.x0 - 1 : q.x1 + 1, ny: (q.y0 + q.y1) / 2 } : { ...a, nx: x, ny: q.y0 - 1 };
    };
    const used = new Set();
    for (const [key, e] of links) {
      const A = end(e.spec.from, at(e.spec.to), !e.spec.both), B = end(e.spec.to, at(e.spec.from), false);
      let alpha = e.out != null ? 1 - clamp((t - e.out) / LEAVE, 0, 1) : clamp((t - e.born) / FADE, 0, 1);
      if (reduced) alpha = e.out != null ? 0 : 1;
      if (e.out != null && alpha <= 0) { e.g.remove(); links.delete(key); continue; }
      if (!A || !B || !inView(A) || !inView(B) || ctx.inFlight?.(e.spec.from,e.spec.to)) { if (e.shown) { e.g.setAttribute('display', 'none'); e.shown = false; } continue; }
      if (!e.shown) { e.g.removeAttribute('display'); e.shown = true; }
      nodeFor(e.spec.from, A.color); nodeFor(e.spec.to, B.color);
      used.add(e.spec.from); used.add(e.spec.to);
      const k = e.out != null ? 1 : smooth((t - e.born) / FADE), S0 = [A.nx, A.ny], E0 = [B.nx, B.ny], d = Math.hypot(E0[0] - S0[0], E0[1] - S0[1]);
      const C = layout(S0, E0, d, reduced ? 1 : k, avoid, sc);
      const ts = norm(C[0] - S0[0], C[1] - S0[1]), te = norm(E0[0] - C[0], E0[1] - C[1]);
      const gap = 6, base = 8;
      const S = [S0[0] + ts[0] * gap, S0[1] + ts[1] * gap];
      const tipB = [E0[0] - te[0] * gap, E0[1] - te[1] * gap];
      const endB = e.spec.both ? [tipB[0] - te[0] * base, tipB[1] - te[1] * base] : [tipB[0] - te[0] * base, tipB[1] - te[1] * base];
      const startA = e.spec.both ? [S[0] + ts[0] * base, S[1] + ts[1] * base] : S;
      const f = (n) => n.toFixed(1);
      const dFwd = `M${f(startA[0])} ${f(startA[1])}Q${f(C[0])} ${f(C[1])} ${f(endB[0])} ${f(endB[1])}`;
      e.glow.setAttribute('d', dFwd); e.dotsA.setAttribute('d', dFwd);
      if (e.dotsB) e.dotsB.setAttribute('d', `M${f(endB[0])} ${f(endB[1])}Q${f(C[0])} ${f(C[1])} ${f(startA[0])} ${f(startA[1])}`);
      const flow = reduced ? 0 : t * FLOW + e.seed * 5;
      e.dotsA.setAttribute('stroke-dashoffset', f(-flow));
      e.dotsB?.setAttribute('stroke-dashoffset', f(-flow - DOT_GAP / 2));
      const ang = (v) => Math.atan2(v[1], v[0]) * 180 / Math.PI;
      e.arrowB.setAttribute('transform', `translate(${f(tipB[0])} ${f(tipB[1])}) rotate(${f(ang(te))})`);
      if (e.arrowA) e.arrowA.setAttribute('transform', `translate(${f(S[0])} ${f(S[1])}) rotate(${f(ang(ts) + 180)})`);
      e.g.setAttribute('opacity', alpha.toFixed(3));
      // 「发出去了」：一小串彗星点沿弧线跑一趟，停一会儿再跑
      const run = (list, from, ctrl, to, phase) => {
        if (reduced) { for (const c of list) c.setAttribute('opacity', 0); return; }
        const cyc = 2.5, u = ((t + phase) % cyc) / 1.35;
        for (let i = 0; i < list.length; i++) {
          const uu = u - i * 0.045;
          if (uu < 0 || uu > 1) { list[i].setAttribute('opacity', 0); continue; }
          const p = bez(from, ctrl, to, smooth(uu));
          list[i].setAttribute('cx', f(p[0])); list[i].setAttribute('cy', f(p[1]));
          list[i].setAttribute('opacity', ((1 - i * 0.3) * Math.sin(Math.PI * uu) ** 0.5).toFixed(2));
        }
      };
      if (e.comet) run(e.comet, startA, C, endB, e.seed);
      if (e.cometB) run(e.cometB, endB, C, startA, e.seed + 1.25);
    }
    // 节点：只给有线连着的人
    for (const [id, n] of nodes) {
      const a = used.has(id) && !tagged(id) ? at(id) : null;   // 有标签的人，标签就是节点
      if (!a) { if (n.shown) { n.g.setAttribute('display', 'none'); n.shown = false; } continue; }
      if (!n.shown) { n.g.removeAttribute('display'); n.shown = true; }
      n.g.setAttribute('transform', `translate(${a.nx.toFixed(1)} ${a.ny.toFixed(1)})`);
    }
    // 纸页送到时的回执：摆在收件人旁边，给状态标签让位
    for (const [key, s] of receipts) if (!marks.some(m => m.id === key)) {
      s.d.remove(); receipts.delete(key); says.delete(key);
    }
    for (const x of marks) {
      const s = sayFor(x.id), a = ctx.at(x.to);
      receipts.set(x.id,s); s.d.classList.add('receipt'); s.d.dataset.recipient = x.to;
      if (s.text !== x.text) { s.span.textContent = s.text = x.text; s.d.firstChild.textContent = x.icon; }
      const anchor = a && { ...a, cx:a.nx, cy:a.ny + (a.radius || 0)*.45 };
      const pos = a && inView(a) && labelPosition(anchor, s.d.offsetWidth || 90, s.d.offsetHeight || 24, placed, W, H, s.slot, 0);
      const ok = !!pos;
      ctx.onBadgeLayout?.(x.id, ok);
      if (ok !== s.on) { s.on = ok; s.d.classList.toggle('on', ok); }
      if (pos && (pos.x !== s.x || pos.y !== s.y)) {
        s.x = pos.x; s.y = pos.y; s.slot = pos.index;
        s.d.style.transform = `translate3d(${pos.x.toFixed(1)}px,${pos.y.toFixed(1)}px,0) translate(-50%,-50%)`;
      }
    }
  }
  function clear() { sync([], []); }
  return {
    el: root, sync, frame, clear, measure,
    setTheme(dark) { root.dataset.dark = dark ? '1' : '0'; },
    get active() { return links.size > 0 || wantTags.length > 0 || receipts.size > 0; },
    // 调试 / 截图：现在画着几条线、几枚胶囊
    debug() {
      const on = [...says].filter(([, s]) => s.on);
      return { links: [...links.keys()], says: on.map(([id, s]) => [id, s.text]), tags: on.filter(([, s]) => s.tail).map(([id, s]) => ({ id, text: s.text, kind: s.kind, small: !!s.small, dx: s.ox, dy: s.oy, rect: s.rect, head: s.head })) };
    },
    dispose() { root.remove(); links.clear(); nodes.clear(); says.clear(); },
  };
}

const flowLabels = {
  ask:'studio.talk.ask', answer:'studio.flow.delivered', assign:'studio.talk.assign', statement:'studio.talk.statement',
  challenge:'studio.talk.challenge', agree:'studio.talk.agree', handoff:'studio.flow.handoff',
  return:'studio.flow.delivered', error:'studio.flow.returned', fetched:'studio.flow.received',
  summary:'studio.flow.delivered', verify:'studio.board.phase.systemVerify',
};
const PAPER_SCALE = 1.7;

// 一张纸沿四条窄面折成机翼和龙骨。展开用同一组八个三角面、同一张纸上的印记。
function foldedPaper() {
  const folded = [], flat = [], uv = [];
  const tail = [[-.058,.016,-.055],[-.012,.006,-.045],[0,-.019,-.055],[.012,.006,-.045],[.058,.016,-.055]];
  const nose = [[-.003,.002,.060],[-.001,.003,.063],[0,0,.065],[.001,.003,.063],[.003,.002,.060]];
  for (let i = 0; i < 4; i++) {
    for (const [col, front] of [[i,0],[i,1],[i+1,0],[i+1,0],[i,1],[i+1,1]]) {
      folded.push(...(front ? nose : tail)[col]);
      flat.push((col / 4 - .5) * .12, 0, (front - .5) * .16);
      uv.push(col / 4, front);
    }
  }
  const g = new THREE.BufferGeometry(), sheet = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(folded, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2)); g.computeVertexNormals();
  sheet.setAttribute('position', new THREE.Float32BufferAttribute(flat, 3)); sheet.computeVertexNormals();
  g.morphAttributes.position = [sheet.attributes.position]; g.morphAttributes.normal = [sheet.attributes.normal];
  sheet.dispose();
  return g;
}

function paperInk(mark) {
  const canvas = document.createElement('canvas'); canvas.width = canvas.height = 128;
  const g = canvas.getContext('2d');
  g.fillStyle = '#fffdf6'; g.fillRect(0,0,128,128);
  // 纸脊折下去的两道窄面留冷灰反光。纸白与木桌接近时，也看得见中央折线和两侧机翼。
  g.fillStyle = '#dce4e5'; g.fillRect(32,0,32,128);
  g.fillStyle = '#b6c4c7'; g.fillRect(64,0,32,128);
  g.strokeStyle = '#305449'; g.lineWidth = 5; g.lineCap = 'round'; g.lineJoin = 'round';
  g.beginPath();
  if (mark === '?') {
    g.moveTo(53,50); g.bezierCurveTo(55,32,86,35,79,55); g.bezierCurveTo(76,62,64,64,64,76);
    g.moveTo(64,87); g.lineTo(64,88);
  } else if (mark) {
    g.moveTo(41,64); g.lineTo(58,80); g.lineTo(86,46);
  }
  g.stroke();
  const tex = new THREE.CanvasTexture(canvas); tex.colorSpace = THREE.SRGBColorSpace; return tex;
}

// 外纸边约一个屏幕像素。使用整张纸的 UV，展开时描边仍贴着外缘，不画三角面的内边。
function paperRim(shader) {
  shader.fragmentShader = shader.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>
    vec2 edgeUV = min(vMapUv, 1.0 - vMapUv);
    vec2 edgePx = edgeUV / max(fwidth(vMapUv), vec2(0.0001));
    float paperEdge = 1.0 - smoothstep(0.25, 1.15, min(edgePx.x, edgePx.y));
    diffuseColor.rgb *= mix(vec3(1.0), vec3(0.09, 0.12, 0.14), paperEdge);
  `);
}

// 同一块软影按真实桌沿、地毯外缘分到三个接收面，过桌沿时不会悬空或跳层。
function shadowPatches() {
  const vertices = [], indices = [];
  for (let layer = 0; layer < 3; layer++) {
    const i = vertices.length / 3;
    vertices.push(-1,layer,-1, -1,layer,1, 1,layer,1, 1,layer,-1);
    indices.push(i,i+1,i+2, i,i+2,i+3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3)); g.setIndex(indices);
  return g;
}

function paperShadow(geometry, table) {
  const material = new THREE.ShaderMaterial({
    transparent:true, depthWrite:false,
    uniforms:{
      footprint:{value:new THREE.Vector4(table.x, table.z, table.r - .024, table.rug.a)},
      heights:{value:new THREE.Vector3(.001, table.rugTop, table.h)}, rugN:{value:table.rug.n}, fade:{value:1},
    },
    vertexShader:`
      uniform vec3 heights;
      varying vec2 offset, worldXZ;
      varying float layer, strength;
      void main() {
        layer = position.y;
        float y = heights[int(layer)];
        vec3 plane = modelMatrix[3].xyz;
        float height = max(0.0, plane.y - y);
        offset = position.xz;
        worldXZ = plane.xz + offset * vec2(1.0, 0.76) * (0.10 + 0.08 * height);
        strength = 0.21 / (1.0 + 0.85 * height);
        gl_Position = projectionMatrix * viewMatrix * vec4(worldXZ.x, y + 0.0007, worldXZ.y, 1.0);
      }`,
    fragmentShader:`
      uniform vec4 footprint;
      uniform float rugN, fade;
      varying vec2 offset, worldXZ;
      varying float layer, strength;
      void main() {
        vec2 d = abs(worldXZ - footprint.xy);
        vec2 rug = pow(d / footprint.w, vec2(rugN));
        float receiver = length(d) <= footprint.z ? 2.0 : (rug.x + rug.y <= 1.0 ? 1.0 : 0.0);
        float falloff = 1.0 - smoothstep(0.0, 1.0, length(offset));
        if (abs(layer - receiver) > 0.5 || falloff <= 0.0) discard;
        gl_FragColor = vec4(0.018, 0.014, 0.012, strength * falloff * fade);
        #include <colorspace_fragment>
      }`,
  });
  const mesh = new THREE.Mesh(geometry, material); mesh.frustumCulled = false; return mesh;
}

export function createPaperTransfers(scene, { anchor, heading, table, color, shake, getHistory = () => null, isDemo = () => false }) {
  const pending = [], active = [], streams = new Map(), consumedThrough = new Map(), ink = new Map();
  const boardMarks = new Map();
  const REPLAY_SECONDS = 20;
  const seq = id => Number(String(id).split(':').pop()) || 0;
  const tangent = new THREE.Vector3(), ahead = new THREE.Vector3();
  let paper, dot, shadowGeometry, lastLaunch = -Infinity, watchFrom = null, retiredBefore = -Infinity, boardVersion = 0;
  function texture(mark) {
    if (!ink.has(mark)) ink.set(mark, paperInk(mark));
    return ink.get(mark);
  }
  const sheetMaterial = mark => {
    const mat = new THREE.MeshStandardMaterial({color:'#fffdf9', roughness:.92, side:THREE.DoubleSide, map:texture(mark), transparent:true});
    mat.onBeforeCompile = paperRim; return mat;
  };
  const guideMaterial = from => new THREE.LineDashedMaterial({color:color(from), dashSize:.036, gapSize:.055, transparent:true, opacity:.34, depthWrite:false});
  const dotMaterial = from => new THREE.MeshBasicMaterial({color:color(from), transparent:true, depthWrite:false});
  // 每样材质留一件看不见的在场景里：着色器随开场一起编好并一直留着。不然第一张纸起飞时画面会顿一下，以后每飞一张也要重编
  function keep() {
    paper ||= foldedPaper(); dot ||= new THREE.SphereGeometry(.0205,8,6); shadowGeometry ||= shadowPatches();
    const g = new THREE.Group(), t = table(), sheet = new THREE.Mesh(paper, sheetMaterial(''));
    const guide = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3(0,1,0)]), guideMaterial('user'));
    sheet.receiveShadow = true; guide.computeLineDistances();
    for (const o of [sheet, guide, new THREE.Mesh(dot, dotMaterial('user')), t.rug && paperShadow(shadowGeometry, t)]) if (o) { o.visible = false; g.add(o); }
    g.name = 'paper-samples'; g.visible = false; scene.add(g); return g;
  }
  let samples = null;
  function release(f) {
    scene.remove(f.group);
    for (const child of f.group.children) child.material.dispose();
    if (f.guide) { f.guide.geometry.dispose(); f.guide = null; }
  }
  function relayout() {
    for (let i = active.length - 1; i >= 0; i--) {
      const f = active[i];
      release(f); f.event.resumeProgress = f.progress; pending.unshift(f.event);
    }
    active.length = 0; lastLaunch = -Infinity;
    for (const p of pending) p.waiting = false;
  }
  function stop() { relayout(); pending.length = 0; boardMarks.clear(); boardVersion++; }
  function clear() { stop(); streams.clear(); consumedThrough.clear(); watchFrom = null; retiredBefore = -Infinity; }
  function expireMarks(now) {
    for (const [job, mark] of boardMarks) if (now >= mark.until) { boardMarks.delete(job); boardVersion++; }
  }
  function remember(id) {
    const history = getHistory();
    if (!history || history.has(id)) return;
    history.add(id);
    if (history.size > 512) history.delete(history.values().next().value);
  }
  function markBoard(e, now, displaced = false) {
    const old = boardMarks.get(e.job);
    if (old && (e.t < old.t || e.t === old.t && seq(e.id) < seq(old.id))) return;
    boardMarks.set(e.job, {id:e.id, from:e.from, to:e.to, k:e.k, t:e.t, until:now+4, displaced});
    boardVersion++;
  }
  function onBadgeLayout(id, visible, now = Date.now() / 1000) {
    const i = active.findIndex(f => f.badge && 'flow:' + f.id === id);
    if (i < 0) return;
    const f = active[i];
    if (visible) remember(f.id);
    else { markBoard(f, now, true); release(f); active.splice(i,1); }
  }
  function sync(live, owners, now, sampledAt, waiting) {
    // 用户席和系统板不占成员席。只要真实端点已获释放，即可显示这一场的交回或晚签收。
    const elsewhere = (id, job) => id !== 'user' && id !== 'system' && owners?.[id] != null && owners[id] !== job && !waiting?.[id];
    const divert = (e) => {
      if (!elsewhere(e.from,e.job) && !elsewhere(e.to,e.job)) return false;
      markBoard(e, now);
      return true;
    };
    expireMarks(now);
    for (let i = active.length-1; i >= 0; i--) if (divert(active[i])) { release(active[i]); active.splice(i,1); }
    // 已确认的空响应就能建立观看起点；占位的空对象或旧缓存仍等第一份实况。
    const windowSecs = isDemo() ? 4 : REPLAY_SECONDS;
    if (live && Number.isFinite(sampledAt) && Math.abs(now - sampledAt) <= 4) watchFrom ??= now - windowSecs;
    for (const [job, data] of Object.entries(live || {})) {
      const events = (data?.flow || []).filter(e => e?.id && Object.hasOwn(flowLabels,e.k) && Number.isFinite(e.t) && e.from && e.to);
      if (!events.length) continue;
      // 空的轮询不能建立观看基线。第一份含传递的快照即使全是旧编号，也能确认已恢复观看。
      watchFrom ??= now - windowSecs;
      let stream = streams.get(job);
      if (!stream) {
        const retired = consumedThrough.get(job);
        stream = { ids:new Set(), latest:retired?.latest || 0, through:retired?.latest || 0, cutoff:retired ? -Infinity : retiredBefore, lastEvent:retired?.lastEvent ?? -Infinity };
        consumedThrough.delete(job); streams.set(job,stream);
      }
      stream.at = now;
      const receipt = events.find(e => e.k === 'fetched'), answer = events.find(e => e.k === 'answer');
      const late = receipt && (!answer || receipt.t - answer.t > 20);
      const cutoff = late ? Math.max(watchFrom, receipt.t - 4) : watchFrom;
      for (const e of events) {
        const n = seq(e.id);
        if (stream.ids.has(e.id) || (n && n <= stream.through)) continue;
        stream.lastEvent = Math.max(stream.lastEvent, e.t);
        stream.ids.add(e.id); stream.latest = Math.max(stream.latest,n);
        if (e.t < cutoff || e.t <= stream.cutoff || getHistory()?.has(e.id)) continue;
        pending.push({ ...e, job, pair:[e.from,e.to].sort().join('|'), replay:e.t < now - 4 });
      }
      // 后端只保留 40 条。已滚过两个窗口的编号或已退出的任务只留序号，防止话题再次活跃时重播。
      while (stream.ids.size > 80) {
        const id = stream.ids.values().next().value; stream.ids.delete(id);
        stream.through = Math.max(stream.through,seq(id));
      }
    }
    for (const [job,stream] of streams) if (live && !live[job] && now - stream.at > 20) {
      consumedThrough.set(job, {latest:stream.latest,lastEvent:stream.lastEvent}); streams.delete(job);
      if (consumedThrough.size > 512){
        const oldest = consumedThrough.keys().next().value;
        retiredBefore = Math.max(retiredBefore,consumedThrough.get(oldest).lastEvent);
        consumedThrough.delete(oldest);
      }
    }
    pending.sort((a,b) => a.t - b.t);
    const replayCounts = new Map();
    for (let i = pending.length - 1; i >= 0; i--) {
      const p = pending[i];
      if (now - p.t > windowSecs) { remember(p.id); pending.splice(i,1); continue; }
      if (p.replay) replayCounts.set(p.job, (replayCounts.get(p.job) || 0) + 1);
      if (p.replay && replayCounts.get(p.job) > 2) { remember(p.id); pending.splice(i,1); }
      else if (divert(p)) pending.splice(i,1);
      else p.waiting = false;
    }
  }
  function badgeFor(f, t) {
    f.phase = f.k === 'fetched' ? 'stamp' : f.k === 'error' ? 'returned' : ['return','answer','summary'].includes(f.k) ? 'delivered' : 'envelope';
    f.badge = true; f.start = t; f.duration = 1.2;
  }
  function launch(p, t, reduced) {
    const badge = p.k === 'fetched' || reduced || p.from === p.to;
    const b = anchor(p.to, badge), a = badge ? null : anchor(p.from, false, true);
    if (!badge && (!b || !a)) return false;
    const f = { ...p, event:p, group: new THREE.Group(), start:t, duration:1.55, a, b, phase:'flight', progress:0 };
    f.group.name = 'flow:' + p.id;
    if (badge) {
      badgeFor(f, t);
      if (p.k === 'error' && p.from === p.to && p.resumeProgress == null) shake(p.from,t);
    }
    else {
      f.dock = heading(p.to); f.table = table();
      samples ||= keep();
      const mark = p.k === 'challenge' ? '?' : ['agree','answer','summary'].includes(p.k) ? 'check' : '';
      f.mesh = new THREE.Mesh(paper,sheetMaterial(mark)); f.mesh.scale.setScalar(PAPER_SCALE); f.mesh.receiveShadow = true; f.group.add(f.mesh);
      if (f.table.rug) { f.shadow = paperShadow(shadowGeometry, f.table); f.group.add(f.shadow); }
      const path = Array.from({length:49}, (_,i) => point(f,i / 48,new THREE.Vector3(),false));
      f.guide = new THREE.Line(new THREE.BufferGeometry().setFromPoints(path), guideMaterial(p.from));
      f.guide.computeLineDistances(); f.group.add(f.guide);
      f.trail = Array.from({length:7}, (_,i) => {
        const m = new THREE.Mesh(dot, dotMaterial(p.from));
        m.scale.setScalar(1 - i * .095); f.group.add(m); return m;
      });
    }
    f.start -= (p.resumeProgress || 0) * f.duration; delete p.resumeProgress;
    scene.add(f.group); active.push(f); lastLaunch = t;
    if (!badge) remember(f.id);
    return true;
  }
  function point(f, u, v, error = f.k === 'error') {
    const drop = error && u > .5, s = drop ? .5 + .14 * Math.tanh((u - .5) / .14) : u;
    v.lerpVectors(f.a, f.b, smooth(s));
    const peak = Math.max(1.83, f.a.y + .13, f.b.y + .13);
    // 板子到桌面的航线会经过后排座椅；在成员头顶保留飞行高度，退回时也在头顶上方淡出。
    const overSeats = f.from === 'system' || f.to === 'system', power = overSeats ? 9 : 3;
    v.y = s < .5 ? peak + (f.a.y - peak) * (1 - 2*s) ** power : peak + (f.b.y - peak) * (2*s - 1) ** power;
    if (drop) {
      const d = (2 * u - 1) ** 2; v.y -= (overSeats ? .32 : .70) * d;
      if (!overSeats) { v.x += (f.table.x - v.x) * .35 * d; v.z += (f.table.z - v.z) * .35 * d; }
    }
    return v;
  }
  function frame(t, reduced) {
    for (let i = active.length - 1; i >= 0; i--) {
      const f = active[i];
      if (t - f.start >= f.duration) { release(f); active.splice(i,1); }
      else if (reduced && !f.badge) {
        release(f); f.group.clear(); badgeFor(f,t); scene.add(f.group);
      }
    }
    for (let i = 0; i < pending.length && active.length < 3;) {
      const p = pending[i];
      if (p.waiting || (p.resumeProgress == null && t - lastLaunch < .14) || active.some((f) => f.pair === p.pair)) { i++; continue; }
      if (launch(p,t,reduced)) pending.splice(i,1);
      else { p.waiting = true; i++; }
    }
    for (const f of active) {
      const u = clamp((t - f.start) / f.duration,0,1); f.progress = u;
      if (f.badge) {
        f.b = anchor(f.to, true); continue;
      }
      const error = f.k === 'error', flight = error ? u : Math.min(1, u / .85);
      const m = f.mesh, landing = error ? 0 : smooth((u - .78) / .19);
      point(f,flight,m.position);
      if (flight < .999) tangent.subVectors(point(f,Math.min(1,flight+.001),ahead),m.position).normalize();
      else tangent.subVectors(f.b,f.a).setY(0).normalize();
      const level = error ? 0 : smooth((u - .69) / .15);
      const yaw = Math.atan2(tangent.x,tangent.z), dock = f.dock, turn = dock - yaw;
      const pitch = clamp(Math.asin(clamp(tangent.y,-1,1)), error && u > .5 ? -.82 : -.39, .39);
      m.rotation.set(-pitch * (1-level), yaw + Math.atan2(Math.sin(turn), Math.cos(turn)) * landing, 0, 'YXZ');
      m.morphTargetInfluences[0] = landing;
      if (landing) {
        const slide = smooth((u - .85) / .15);
        m.position.x += .03 * Math.sin(dock) * slide; m.position.z += .03 * Math.cos(dock) * slide;
        if (f.to === 'system') { m.rotateX(-Math.PI/2 * landing); m.position.z -= .125 * slide; }
        else m.position.y -= .039 * slide;
      }
      f.phase = error && u >= .5 ? 'drop' : landing > 0 ? 'unfold' : 'flight';
      if (error && u >= .5 && !f.shook) { f.shook = true; shake(f.from,t); }
      m.material.opacity = 1 - smooth(error ? (u-.57)/.43 : (u-.97)/.03);
      if (f.shadow) {
        f.shadow.position.copy(m.position); f.shadow.material.uniforms.fade.value = m.material.opacity * (1 - landing);
        f.shadow.visible = f.shadow.material.uniforms.fade.value > .001;
      }
      f.guide.material.opacity = .34 * m.material.opacity * (1 - landing);
      f.trail.forEach((part,i) => {
        const lag = flight - (i+1) * .023; part.visible = lag > 0 && u < .94;
        if (part.visible) { point(f,lag,part.position); part.material.opacity = (.84 - .095*i) * m.material.opacity * (1 - landing); }
      });
    }
  }
  return { sync, frame, clear, stop, relayout, expireMarks, boardMarks, onBadgeLayout,
    boardShown(markIds) { for (const id of markIds) remember(id); },
    get boardVersion() { return boardVersion; },
    labelKey: kind => flowLabels[kind],
    get hasBadge() { return active.some(f => f.badge); },
    badges() { return active.filter(f => f.badge).map(f => ({
      id:'flow:' + f.id, to:f.to, key:flowLabels[f.k], icon:({stamp:'✓', returned:'↩!', delivered:'↶', envelope:'✉'})[f.phase],
    })); },
    hideAOEffects(cache) {
      for (const f of active) for (const part of f.group.children) if (part !== f.mesh && part.visible) {
        part.visible = false; cache.push(part);
      }
    },
    get busy() { return active.length > 0 || pending.some(p => !p.waiting); },
    inFlight(from,to) { return active.some((f) => !f.badge && (f.from === from && f.to === to || f.from === to && f.to === from)); },
    resume(now) {
      watchFrom = null;
      const windowSecs = isDemo() ? 4 : REPLAY_SECONDS;
      for (let i = pending.length-1; i >= 0; i--) {
        const age = now - pending[i].t;
        if (age > windowSecs) pending.splice(i,1);
        else pending[i].replay = age > 4;
      }
      for (let i = active.length-1; i >= 0; i--) if (now-active[i].t > windowSecs) { release(active[i]); active.splice(i,1); }
    },
    debug() { return active.map((f) => ({ id:f.id, job:f.job, kind:f.k, from:f.from, to:f.to, phase:f.phase, progress:f.progress, at:(f.badge ? f.b : f.mesh.position)?.toArray() })); },
    warm() { samples ||= keep(); },
    dispose() { clear(); if (samples) { scene.remove(samples); for (const o of samples.children) { o.material.dispose(); if (o.isLine) o.geometry.dispose(); } samples = null; } paper?.dispose(); dot?.dispose(); shadowGeometry?.dispose(); for (const tex of ink.values()) tex.dispose(); ink.clear(); },
  };
}
