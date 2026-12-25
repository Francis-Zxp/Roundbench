/* 状态.js（v4.12）：「谁在做什么」只算一次——后端 council.job_now() 算好放在每场会商的 now 里，
   这里统一它的名称、记号、秒表和「该不该动」。面板、节奏轨道、图表、小屋、手机页都用这一份，不要各自再推一遍。
   接口说明见 workspace/codex任务/v4.12-接口约定.md。

   window.NowState
     Feed            数据是不是还新鲜。所有秒表和动画都用 Feed.now()：断线后它停在最后一次确认的时刻
     word / phase    名称（中英韩只有这一套词）
     mark / glyph    状态记号：mark() 是一整个 <svg>，glyph() 是给已有 <svg> 用的图形，圆心在 (0,0)
     motion          这一席现在该怎么动：'flow' 流动、'slow' 很久没动静、'still' 不动
     clock / span    3:40 / 5 分钟
     every           每秒叫一次。全页共用一只钟，几处的秒表同一刻跳；没有人用就停
     sortLive / count 进行中在前、排队在后；数出「2 进行 · 1 排队」 */
(function (root, make) {
  const api = make(root);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.NowState = api;
})(typeof window === 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const LANGS = ['zh', 'en', 'ko'];
  const W = {
    // 一场会商
    running: ['进行中', 'In progress', '진행 중'],
    queued: ['排队', 'Queued', '대기 중'],
    starting: ['正在启动', 'Starting', '시작 중'],
    done: ['完成', 'Done', '완료'],
    error: ['出错', 'Failed', '오류'],
    interrupted: ['已中断', 'Interrupted', '중단됨'],
    stopped: ['已停止', 'Stopped', '중지됨'],
    unknown: ['待核实', 'Unconfirmed', '확인 필요'],
    // 一个席位
    'seat.write': ['在写', 'Writing', '작성 중'],
    'seat.start': ['正在启动', 'Starting', '시작 중'],
    'seat.done': ['已交稿', 'Submitted', '제출함'],
    'seat.wait': ['等候', 'Waiting', '기다림'],
    'seat.fail': ['没答上', 'No answer', '답변 실패'],
    // 交出去的人（Muse）
    'guest.out': ['已交出', 'Handed over', '넘김'],
    'guest.writing': ['正在写回', 'Writing back', '답변 쓰는 중'],
    'guest.returned': ['已带回', 'Brought back', '가져옴'],
    'guest.late': ['还没带回', 'Not back yet', '아직 안 옴'],
    'guest.failed': ['没有收回', 'Not collected', '가져오지 못함'],
    // 阶段：全站只有这一套说法
    'phase.ask': ['作答', 'Answer', '답변'],
    'phase.open': ['独立作答', 'Opening', '독립 답변'],
    'phase.cross': ['质询 {n}', 'Round {n}', '질의 {n}'],
    'phase.summary': ['总结', 'Summary', '요약'],
    'phase.verify': ['核验', 'Source check', '출처 확인'],
    'phase.handoff': ['交接', 'Hand-off', '인계'],
    // 数量和时间
    'n.running': ['{n} 进行', '{n} running', '{n} 진행'],
    'n.queued': ['{n} 排队', '{n} queued', '{n} 대기'],
    'n.out': ['{n} 交出', '{n} handed over', '{n} 인계'],
    'n.rounds': ['质询 {n} 轮', '{n} rounds', '질의 {n}회'],
    'n.round1': ['质询 1 轮', '1 round', '질의 1회'],
    ahead: ['前面 {n} 个', '{n} ahead', '앞에 {n}개'],
    quiet: ['{t}没动静', 'Quiet for {t}', '{t}째 조용함'],
    stale: ['停在 {t}', 'Paused at {t}', '{t}에 멈춤'],
  };
  const LANG_ALIAS = (l) => { const i = LANGS.indexOf(String(l || 'zh').slice(0, 2)); return i < 0 ? 0 : i; };
  const word = (key, lang, vars) => {
    const row = W[key];
    if (!row) return '';
    return row[LANG_ALIAS(lang)].replace(/\{(\w+)\}/g, (_, k) => (vars && vars[k] != null ? vars[k] : ''));
  };

  /* 阶段名。r 是质询的第几轮（1 起），独立作答不算在轮数里 */
  const phase = (now, lang) => (!now || !now.phase ? '' : word('phase.' + now.phase, lang, { n: now.round || 1 }));
  const rounds = (n, lang) => word(n === 1 ? 'n.round1' : 'n.rounds', lang, { n });

  /* ---------------------------------------------------------------- 数据是不是还新鲜
     每次成功拿到服务的数据就 beat(服务端秒数)。超过 LIMIT 没有新数据就是断线：
     <html data-feed="stale">，now() 停住，所有记号的动画由下面的样式暂停。手机和电脑的钟可能不一样，差值记在 skew 里。 */
  const LIMIT = 12000;
  const Feed = {
    mode: 'live', stale: false, last: 0, frozen: 0, skew: 0, hooks: [],
    now() { return this.stale ? this.frozen : Date.now() + this.skew; },
    /* 服务端时间（秒）。往返时延只会让服务端时间显得旧，所以差值取最近见过的最大值，换了一天或改了钟再重来 */
    beat(serverSec) {
      const t = Date.now(); this.last = t;
      if (Number.isFinite(serverSec)) {
        const s = serverSec * 1000 - t;
        this.skew = Math.abs(s - this.skew) > 5000 ? s : Math.max(s, this.skew - 5);
        if (Math.abs(this.skew) < 1500) this.skew = 0;   // 同一台电脑：几百毫秒的差只是时延
      }
      this.set(false);
    },
    check() { if (this.mode === 'live' && this.last && Date.now() - this.last > LIMIT) this.set(true); return this.stale; },
    snapshot() { this.mode = 'snapshot'; this.last = this.last || Date.now(); this.set(true); },   // 直接打开的文件：本来就不会更新
    set(stale) {
      if (stale === this.stale) return;
      if (stale) this.frozen = this.last + this.skew;
      this.stale = stale;
      const el = root.document && root.document.documentElement;
      if (el) { if (stale) el.dataset.feed = 'stale'; else delete el.dataset.feed; }
      this.hooks.slice().forEach((f) => { try { f(stale); } catch (e) { /* 一个画面出错不影响别的 */ } });
    },
    on(f) { this.hooks.push(f); return () => { this.hooks = this.hooks.filter((x) => x !== f); }; },
  };

  /* ---------------------------------------------------------------- 时间 */
  const pad = (n) => String(n).padStart(2, '0');
  const clock = (ms) => {
    const s = Math.max(0, Math.floor((ms || 0) / 1000)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
    return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`;
  };
  const span = (ms, lang) => {
    const i = LANG_ALIAS(lang), m = Math.max(1, Math.round((ms || 0) / 60000)), h = Math.floor(m / 60), r = m % 60, d = Math.floor(h / 24);
    if (d >= 2) return [`${d} 天`, `${d} days`, `${d}일`][i];
    if (h) return r ? [`${h} 小时 ${r} 分`, `${h} h ${r} min`, `${h}시간 ${r}분`][i] : [`${h} 小时`, `${h} h`, `${h}시간`][i];
    return [`${m} 分钟`, `${m} min`, `${m}분`][i];
  };
  /* 从服务端秒数到现在。没有时间就返回 null，调用的地方不要写成 0:00 */
  const since = (sec) => (Number.isFinite(sec) && sec > 0 ? Math.max(0, Feed.now() - sec * 1000) : null);

  /* ---------------------------------------------------------------- 该不该动
     只有真在写的席位才动；断线、排队、启动、等候、交了稿都不动。90 秒没有任何活动就放慢，并说出多久没动静 */
  const QUIET = 90000;
  const quietFor = (seat) => {
    if (!seat || seat.state !== 'write') return 0;
    const q = since(Math.max(seat.seen || 0, seat.since || 0));
    return q != null && q > QUIET ? q : 0;
  };
  const motion = (now, seat) => {
    if (!now || now.state !== 'running' || Feed.stale || !seat || seat.state !== 'write') return 'still';
    return quietFor(seat) ? 'slow' : 'flow';
  };
  const guestMotion = (g) => (!Feed.stale && g && g.state === 'writing' ? 'flow' : 'still');   // 只有回答文件真的在变才动

  /* ---------------------------------------------------------------- 记号
     形状就能分清，颜色只是加强；系统关了动画也分得清（进行中的外圈留一个缺口）。 */
  const ALIAS = { running: 'run', write: 'run', writing: 'run', queued: 'queue', starting: 'start', error: 'fail', interrupted: 'stop', stopped: 'stop', returned: 'done', late: 'out' };
  const kind = (s) => ALIAS[s] || s || 'unknown';
  const f = (n) => +n.toFixed(2);
  /* 圆心 (0,0)、外接半径 r 的图形，给别的 SVG 嵌进去用；不带动画（见下面 BEAT 的说明） */
  const glyph = (state, r = 6.4, part = 'all') => {
    const k = kind(state), sw = f(r * 0.24), ring = f(r * 0.8);
    const line = `fill="none" stroke="currentColor" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round"`;
    const g = (inner) => `<g class="ns ns-${k}">${inner}</g>`;
    if (k === 'run' || k === 'slow') {
      const halo = `<circle class="ns-ring" r="${ring}" ${line} stroke-dasharray="${f(ring * 4.9)} ${f(ring * 1.39)}"/>`;
      const core = k === 'run' ? `<circle class="ns-core" r="${f(r * 0.36)}" fill="currentColor"/>` : `<circle class="ns-core" r="${f(r * 0.3)}" ${line}/>`;
      return part === 'ring' ? halo : part === 'core' ? core : g(halo + core);
    }
    switch (k) {
      case 'start': return g(`<circle r="${ring}" ${line} opacity=".45"/><path d="M0 ${-ring}A${ring} ${ring} 0 0 1 ${ring} 0" ${line}/>`);
      case 'queue': return g(`<circle r="${ring}" ${line}/><path d="M0 ${f(-ring * 0.56)}V0H${f(ring * 0.46)}" ${line}/>`);
      case 'wait': return g(`<circle r="${ring}" ${line}/>`);
      case 'done': return g(`<path d="M${f(-r * 0.68)} ${f(r * 0.04)}L${f(-r * 0.18)} ${f(r * 0.54)}L${f(r * 0.7)} ${f(-r * 0.52)}" ${line}/>`);
      case 'fail': return g(`<path d="M${f(-r * 0.54)} ${f(-r * 0.54)}L${f(r * 0.54)} ${f(r * 0.54)}M${f(r * 0.54)} ${f(-r * 0.54)}L${f(-r * 0.54)} ${f(r * 0.54)}" ${line}/>`);
      case 'stop': return g(`<circle r="${ring}" ${line} stroke-dasharray="${f(ring * 0.5)} ${f(ring * 0.547)}"/>`);
      case 'out': return g(`<rect x="${f(-r * 0.9)}" y="${f(-r * 0.62)}" width="${f(r * 1.8)}" height="${f(r * 1.26)}" rx="${f(r * 0.22)}" ${line}/><path d="M${f(-r * 0.78)} ${f(-r * 0.42)}L0 ${f(r * 0.16)}L${f(r * 0.78)} ${f(-r * 0.42)}" ${line}/>`);
      default: return g(`<path d="M${f(-r * 0.36)} ${f(-r * 0.36)}A${f(r * 0.38)} ${f(r * 0.38)} 0 1 1 ${f(r * 0.1)} ${f(r * 0.02)}Q0 ${f(r * 0.08)} 0 ${f(r * 0.28)}" ${line}/><circle cy="${f(r * 0.64)}" r="${f(r * 0.13)}" fill="currentColor"/>`);
    }
  };
  /* 单独放在文字旁的记号。装饰用：旁边总要有文字，所以对读屏隐藏。样式只认 .ns-mark，不要认里面的 svg */
  const mark = (state, size = 14) => {
    const k = kind(state), svg = (inner) => `<svg width="${size}" height="${size}" viewBox="-8 -8 16 16" focusable="false">${inner}</svg>`;
    const inner = k === 'run' || k === 'slow' ? svg(glyph(k, 6.4, 'core')) + `<span class="ns-beat">${svg(glyph(k, 6.4, 'ring'))}</span>` : svg(glyph(k));
    return `<span class="ns-mark ns ns-${k}" style="width:${size}px;height:${size}px" aria-hidden="true">${inner}</span>`;
  };

  /* 呼吸（ease-in-out，1.8 秒一次）切成每秒 30 格，只动 opacity 和 transform，肉眼看不出差别，电脑省一半力气。
     动画只能加在 HTML 元素上：加在 SVG 里面的图形上，浏览器每帧都要在主线程重画整块（P-减负测量 提案 2）；
     加在 <svg> 本身上，系统缩放不是 100% 时 Chrome 也不肯交给合成线程，主线程照样每秒醒 60 次（完成-图表 第四节）。
     图表里要会动的记号，就在 SVG 上面叠一个 mark()。别处要同样的呼吸，用 animation:ns-beat 1.8s linear infinite。 */
  const ease = (x) => {
    let a = 0, b = 1, t = x;
    for (let i = 0; i < 30; i++) { t = (a + b) / 2; if (1.26 * t * (1 - t) ** 2 + 1.74 * t * t * (1 - t) + t ** 3 < x) a = t; else b = t; }
    return 3 * t * t * (1 - t) + t ** 3;
  };
  const BEAT = Array.from({ length: 54 }, (_, i) => {
    const x = i / 27, d = x < 1 ? ease(x) : 1 - ease(x - 1);
    return `${(i / 0.54).toFixed(3)}%{opacity:${(1 - 0.58 * d).toFixed(4)};transform:scale(${(1 - 0.1 * d).toFixed(4)});animation-timing-function:step-end}`;
  }).join('') + '100%{opacity:1;transform:scale(1)}';

  /* 记号的颜色和动画。面板里要用状态色写字也取这几个变量：对比度在四个主题上都 ≥ 4.5 */
  const CSS = `
:root{--st-run:#2559BD;--st-wait:#62656F;--st-done:#4A4D57;--st-fail:#B3261E;--st-stop:#62656F}
[data-theme="dark"]{--st-run:#8FB4FF;--st-wait:#9BA1B2;--st-done:#C3C8D6;--st-fail:#FF9A91;--st-stop:#A9AFC0}
[data-theme="obsidian"]{--st-run:#9DBEFF;--st-wait:#9A9AA3;--st-done:#CFCDC8;--st-fail:#FF9E95;--st-stop:#A8A8B0}
.ns-mark{flex:none;display:inline-block;position:relative;vertical-align:-2px;overflow:clip;overflow-clip-margin:2px}
.ns-mark>svg,.ns-mark>.ns-beat{position:absolute;inset:0;overflow:visible}
.ns-beat>svg{display:block;overflow:visible}
.ns-run,.ns-slow,.ns-start{color:var(--st-run)}
.ns-queue,.ns-wait,.ns-unknown{color:var(--st-wait)}
.ns-done{color:var(--st-done)}.ns-fail{color:var(--st-fail)}.ns-stop{color:var(--st-stop)}
.ns-own .ns{color:inherit}
@keyframes ns-beat{${BEAT}}
.ns-beat{animation:ns-beat 1.8s linear infinite}
.ns-slow .ns-beat{animation-duration:4.2s}
[data-feed="stale"] .ns-beat,[data-away] .ns-beat{animation-play-state:paused}
@media (prefers-reduced-motion:reduce){.ns-beat{animation:none}}`;
  const doc = root.document;
  if (doc && doc.head && !doc.getElementById('now-state-css')) {
    const st = doc.createElement('style'); st.id = 'now-state-css'; st.textContent = CSS; doc.head.appendChild(st);
  }

  /* ---------------------------------------------------------------- 一组正在进行的事
     进行中（最久的在前）→ 正在启动 → 排队（前面人少的在前） */
  const RANK = { running: 0, starting: 1, queued: 2 };
  const sortLive = (list, get = (x) => x.now) => list.map((x, i) => [x, get(x) || {}, i]).sort((a, b) => {
    const r = (RANK[a[1].state] ?? 3) - (RANK[b[1].state] ?? 3);
    if (r) return r;
    if (a[1].state === 'queued') return (a[1].ahead ?? 99) - (b[1].ahead ?? 99) || a[2] - b[2];
    return (a[1].began ?? a[1].since ?? 9e12) - (b[1].began ?? b[1].since ?? 9e12) || a[2] - b[2];
  }).map((x) => x[0]);
  const count = (list, guests = [], get = (x) => x.now) => {
    const n = { running: 0, queued: 0, out: guests.filter((g) => g.state !== 'late').length };
    list.forEach((x) => { const s = (get(x) || {}).state; if (s === 'queued') n.queued++; else if (s === 'running' || s === 'starting') n.running++; });
    return n;
  };
  const countText = (n, lang) => ['running', 'queued', 'out'].filter((k) => n[k]).map((k) => word('n.' + k, lang, { n: n[k] })).join(' · ');

  /* 看不见这一页时停下，回来先补叫一次 */
  const hands = new Set();
  let bell = 0;
  const ring = () => { for (const fn of [...hands]) try { fn(); } catch (e) { setTimeout(() => { throw e; }); } };   // 一处出错不耽误别处
  const wind = () => {
    const on = hands.size > 0 && !(doc && doc.hidden);
    if (on && !bell) bell = setInterval(ring, 1000); else if (!on && bell) { clearInterval(bell); bell = 0; }
  };
  const every = (fn) => { hands.add(fn); wind(); return () => { hands.delete(fn); wind(); }; };
  if (doc && doc.addEventListener) doc.addEventListener('visibilitychange', () => { wind(); if (bell) ring(); });

  return { Feed, LIMIT, QUIET, LANGS, word, phase, rounds, mark, glyph, kind, motion, guestMotion, quietFor, clock, span, since, every, sortLive, count, countText, CSS };
});
