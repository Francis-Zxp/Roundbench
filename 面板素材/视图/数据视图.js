/* 白宫 v4.1 · 数据视图（d3 7.9）
   ─────────────────────────────────────────────────────────────────────────────
   流向：发起的窗口 → 问了谁 → 话题 → 结果。带子颜色＝回答方，从头贯穿到尾；底部时间刷筛选时间段。
   星图（星系图集）：每个话题是一个向日葵螺旋排开的小星团（越靠外越新），每团底下只有一层极淡的径向晕；
         窗口只写名字；同一个窗口里的话题之间的细弧只在指着某团时出现。布局在后台（Web Worker）算一次并缓存。
   时间线：按天排开；滚轮以鼠标位置为中心缩放；放大到一天够宽时点变成卡片。
   节奏轨道：一场会商的回放；每位参与者一条轨道，逐段展示谁读了谁的发言。
   总览：大数字 + 等轴测日历（默认按数量用单色色阶，可切换按回答方）+ 作息环。旅程：单场辩论的每一轮、每一方。
   约定：颜色只表示"是谁"（配色.js）；辩论等多方用中性墨色；数量用单色色阶；状态色一定配图标或文字。
         出错的记号全站一致：点外一圈 0.8px 的红色细环（星图、时间线、图例都用 errMarkSVG）。
         字距拉开的小号标题（列名、窗口名）只对拉丁字母拉开；含中日韩文字的加 .cjk（isCJK）。
         横向会滚动的图（手机上的流向、节奏轨道，芯片行）两端按能滚的方向渐隐（scrollFade + .dv4-hfade）。
         页头工具只用面板的 .seg（分段控件）和 .ibtn（32×32 图标按钮）；时间范围一律「7 天｜30 天｜全部」。
         界面上不放"怎么读"之类的说明：说明写进 aria-describedby / title（读屏和智能体照样读得到）。
         成员来自 成员.js（以后接入更多 AI 不用改这里）；文字来自 语言/数据视图.js（中 / 英 / 韩）。
   主题：light 白瓷 · dark 夜航 · glass 琉璃 · obsidian 黑曜；底色、墨色都读面板的 CSS 变量，暗底（夜航、黑曜）按暗色画。
   原则：只画统计里真实有的数；没有的就不画。
   这个文件也会被当作 Web Worker 加载（星图布局在后台算），所以开头先看有没有 document。 */
(function () {
  'use strict';
  if (typeof document === 'undefined') { if (typeof importScripts === 'function') workerMain(); return; }
  const W = window, d3 = W.d3;
  const SELF = (document.currentScript && document.currentScript.src) || new URL('面板素材/视图/数据视图.js', location.href).href;
  const REDUCE = matchMedia('(prefers-reduced-motion: reduce)');
  const reduced = () => REDUCE.matches;
  const GOLDEN = Math.PI * (3 - Math.sqrt(5));   // 黄金角：向日葵序

  /* ───── 动效（面板素材/动效.js → window.Motion）：时长、曲线、帧率无关的平滑，以及 wh-* 关键帧和 [data-loop] 规则都从那里来。
     页面没加载它时自己补一次（同一个文件，重复加载没关系）；到之前用同一组数值的最小兜底 ───── */
  const MOTION_FB = {
    dur: { instant: 80, fast: 150, base: 240, slow: 380, deliberate: 560 },
    ease: { standard: Object.assign((u) => d3.easeCubicOut(u), { css: 'cubic-bezier(0.2, 0, 0, 1)' }) },
    damp: (lambda, dt) => 1 - Math.exp(-lambda * Math.max(0, dt)),
  };
  const MO = () => W.Motion || MOTION_FB;
  let motionLoading = null;
  function ensureMotion() {
    if (W.Motion || motionLoading) return;
    motionLoading = new Promise((res) => { const s = document.createElement('script'); s.src = new URL('../动效.js', SELF).href; s.onload = s.onerror = res; document.head.appendChild(s); });
  }

  /* ───── 共享模块：成员 / 配色 / 语言（页面还没加载它们时用最小兜底，界面照样能用） ───── */
  const FB_MEM = [['claude', 'Claude', 0], ['codex', 'Codex', 1], ['antigravity', 'Antigravity', 2]];
  const FB_ALIAS = { gemini: 'antigravity', google: 'antigravity', openai: 'codex', gpt: 'codex', chatgpt: 'codex', anthropic: 'claude' };
  const MemFB = {
    get(id) { const k = String(id || '').toLowerCase(), a = FB_ALIAS[k] || k, m = FB_MEM.find((x) => x[0] === a); return m ? { id: m[0], name: m[1], slot: m[2], sprite: m[0] } : null; },
    list() { return FB_MEM.map((m) => MemFB.get(m[0])); },
    ids() { return FB_MEM.map((m) => m[0]); },
    name(id) { const m = MemFB.get(id); return m ? m.name : String(id || ''); },
    avatar(id, face = 'normal') { const m = MemFB.get(id); return m ? `面板素材/任务栏/小家伙-${m.sprite}-${face}.png` : ''; },
  };
  const Mem = () => W.Members || MemFB;
  const hexRgb = (h) => { h = String(h || '').replace('#', ''); if (h.length === 3) h = h.split('').map((c) => c + c).join(''); const n = parseInt(h, 16) || 0; return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
  const mix = (a, b, t) => { const A = hexRgb(a), B = hexRgb(b); return '#' + A.map((v, i) => Math.round(v + (B[i] - v) * t).toString(16).padStart(2, '0')).join(''); };
  const rgba = (h, a) => { const [r, g, b] = hexRgb(h); return `rgba(${r},${g},${b},${a})`; };
  const FB_PAL = { light: ['#c55c43', '#4c7dd9', '#2faf96', '#835cbe', '#819f47', '#2594b3', '#c6952c', '#d06091'], dark: ['#d3694d', '#5483dd', '#28aa91', '#9470cd', '#76923f', '#1794b5', '#ba8b25', '#cc6490'] };
  const FB_NEU = {
    light: { group: '#3d4458', other: '#a1a6b4', seq: ['#ecebe6', '#d3d4d6', '#adb2bf', '#7d869d', '#566079', '#353c52'] },
    dark: { group: '#c9d0e6', other: '#69708a', seq: ['#252c46', '#323c5c', '#4a5779', '#6c7ca3', '#97a6ca', '#c9d3ee'] },
    glass: { group: '#2D3B56', other: '#8896AE', seq: ['#E4ECF5', '#C7D5E7', '#9BB1CE', '#6D89B0', '#45618A', '#233858'] },
    obsidian: { group: '#d7d9de', other: '#5f636c', seq: ['#1b1c20', '#2a2c31', '#3e4148', '#5d616b', '#8b909b', '#c9ccd3'] },
  };
  const MODES = ['light', 'dark', 'glass', 'obsidian'];
  const darkMode = (m) => m === 'dark' || m === 'obsidian';
  let fbMode = 'light';
  const PalFB = {
    get mode() { return fbMode; },
    get dark() { return darkMode(fbMode); },
    agent(id) { const m = Mem().get(id), s = m ? m.slot : -1; return s >= 0 && s < 8 ? FB_PAL[darkMode(fbMode) ? 'dark' : 'light'][s] : PalFB.other(); },
    group() { return (FB_NEU[fbMode] || FB_NEU.light).group; },
    other() { return (FB_NEU[fbMode] || FB_NEU.light).other; },
    seq(t) { const s = (FB_NEU[fbMode] || FB_NEU.light).seq, x = Math.max(0, Math.min(1, t)) * (s.length - 1), i = Math.floor(x); return i >= s.length - 1 ? s[s.length - 1] : mix(s[i], s[i + 1], x - i); },
    seqSteps() { return (FB_NEU[fbMode] || FB_NEU.light).seq.slice(); },
    status(k) { return { good: '#22a06b', warning: '#d99a1e', serious: '#e0763c', critical: '#d8432f' }[k] || '#d99a1e'; },
    setMode(m) { fbMode = MODES.includes(m) ? m : 'light'; },
  };
  const Pal = () => W.Palette || PalFB;

  /* ───── 文字（I18N；词条在 面板素材/语言/数据视图.js） ───── */
  const LOCALES = { zh: 'zh-CN', en: 'en-US', ko: 'ko-KR' };
  function lang() { if (W.I18N && LOCALES[W.I18N.lang]) return W.I18N.lang; try { const s = localStorage.getItem('council.lang'); return LOCALES[s] ? s : 'zh'; } catch (e) { return 'zh'; } }
  const locale = () => LOCALES[lang()];
  let dictAdded = false, dictLoading = null;
  const fill = (s, v) => (v ? String(s).replace(/\{(\w+)\}/g, (m, k) => (v[k] != null ? v[k] : m)) : String(s));
  function t(key, vars) {
    const I = W.I18N, D = W.DV_I18N;
    if (I) {
      if (!dictAdded && D) { if (!I.has('dv.flow.col0')) I.add(D); dictAdded = true; }
      const s = I.t(key, vars); if (s !== key || !D) return s;
    }
    if (!D) return key;
    const l = lang(), s = (D[l] && D[l][key]) != null ? D[l][key] : D.zh[key];
    return s == null ? key : fill(s, vars);
  }
  /** 带数量的词条：英文里正好 1 时用 key.one（1 session / 1 error），其余照常；vars 里的 n 默认就是 num(n) */
  function tn(key, n, vars) {
    const v = Object.assign({ n: num(n) }, vars);
    if (lang() === 'en' && +n === 1) { const one = t(key + '.one', v); if (one !== key + '.one') return one; }
    return t(key, v);
  }
  /** 词条文件没跟着页面加载：自己补一次（自己的文件，重复加载也没关系），到了就重画 */
  function ensureDict() {
    if (W.DV_I18N || dictLoading) return;
    dictLoading = new Promise((res) => { const s = document.createElement('script'); s.src = new URL('../语言/数据视图.js', SELF).href; s.onload = s.onerror = res; document.head.appendChild(s); })
      .then(() => { dictAdded = false; envChanged(); });
  }
  const num = (n, o) => { try { return W.I18N ? W.I18N.num(n, o) : new Intl.NumberFormat(locale(), o).format(n); } catch (e) { return String(n); } };
  const fmtDate = (d, o) => { try { return W.I18N ? W.I18N.date(d, o) : new Intl.DateTimeFormat(locale(), o).format(d); } catch (e) { return String(d); } };
  const dMD = (d) => fmtDate(d, { month: 'short', day: 'numeric' });
  const dMDn = (d) => fmtDate(d, { month: 'numeric', day: 'numeric' });
  const dWk = (d) => fmtDate(d, { weekday: 'short' });
  const dHM = (d) => fmtDate(d, { hour: '2-digit', minute: '2-digit', hour12: false });
  const dMonth = (d) => fmtDate(d, { month: 'short' });
  function fmtDur(sec) {
    if (sec == null) return '—';
    if (sec < 60) return t('dv.dur.s', { n: num(Math.round(sec)) });
    if (sec < 3600) return t('dv.dur.m', { n: num(Math.round(sec / 60)) });
    return t('dv.dur.h', { n: num(sec / 3600, { maximumFractionDigits: 1 }) });
  }
  /** 甲乙丙丁……（辩论各方的代号） */
  const party = (i) => { const s = t('dv.parties').split(/[,，]/); return s[i] || String.fromCharCode(65 + i); };

  /* ───── 主题与颜色 ───── */
  let THEME = 'light', TK = null, FONT = '';
  /** 暗底（夜航、黑曜）：按暗色画 */
  const dark = () => darkMode(THEME);
  /** 面板没给 CSS 变量时的兜底（与面板的令牌一致；黑曜按 v4.1 规范 §1.1） */
  const TK_FB = {
    light: { ink1: '#1C1D21', ink2: 'rgba(28,29,33,.74)', ink3: 'rgba(28,29,33,.62)', ink4: 'rgba(28,29,33,.28)', s1: '#FFFFFF', s2: '#FFFFFF', s3: '#F3F2EE', s4: '#E8E6E1', bg: '#F4F3F0', hair: 'rgba(28,29,33,.075)', hair2: 'rgba(28,29,33,.14)', accent: '#1C1D21' },
    dark: { ink1: 'rgba(237,241,249,.95)', ink2: 'rgba(222,229,242,.76)', ink3: 'rgba(208,217,235,.60)', ink4: 'rgba(208,217,235,.28)', s1: '#1B212D', s2: '#212835', s3: '#272F3D', s4: '#323B4C', bg: '#141922', hair: 'rgba(182,198,232,.09)', hair2: 'rgba(182,198,232,.17)', accent: '#E8ECF4' },
    glass: { ink1: '#12161F', ink2: 'rgba(18,22,31,.78)', ink3: 'rgba(18,22,31,.69)', ink4: 'rgba(18,22,31,.63)', s1: '#F7F8FB', s2: '#FBFCFE', s3: '#EEF0F5', s4: '#E2E5EC', bg: '#E9EAF0', hair: 'rgba(24,32,56,.09)', hair2: 'rgba(24,32,56,.17)', accent: '#20232D' },
    obsidian: { ink1: '#EDEDEF', ink2: '#A4A6AD', ink3: '#83858D', ink4: '#4B4D54', s1: '#111114', s2: '#16161A', s3: '#1D1D22', s4: '#25252B', bg: '#0B0B0D', hair: 'rgba(255,255,255,.065)', hair2: 'rgba(255,255,255,.11)', accent: '#F2EFE9' },
  };
  /** 面板的 CSS 变量（墨色、底色、细线……）；主题一换就作废重读 */
  function tok() {
    if (TK) return TK;
    const cs = getComputedStyle(document.documentElement), g = (n, fb) => cs.getPropertyValue(n).trim() || fb, F = TK_FB[THEME] || TK_FB.light;
    TK = {
      ink1: g('--ink1', '') || g('--ink', F.ink1), ink2: g('--ink2', F.ink2), ink3: g('--ink3', F.ink3), ink4: g('--ink4', F.ink4),
      s1: g('--s1', F.s1), s2: g('--s2', F.s2), s3: g('--s3', F.s3), s4: g('--s4', F.s4), bg: g('--bg', F.bg),
      hair: g('--hair', F.hair), hair2: g('--hair2', F.hair2), accent: g('--accent', F.accent),
    };
    // 画布要用实色：把墨色解析成 rgb，方便配透明度
    TK.inkRGB = parseColor(TK.ink1);
    TK.s1RGB = parseColor(TK.s1);
    return TK;
  }
  function parseColor(c) {
    const m = String(c).match(/rgba?\(([^)]+)\)/);
    if (m) { const p = m[1].split(',').map((x) => parseFloat(x)); return [p[0], p[1], p[2]]; }
    return hexRgb(c);
  }
  const inkA = (a) => { const [r, g, b] = tok().inkRGB; return `rgba(${r},${g},${b},${a})`; };
  const fontFamily = () => FONT || (FONT = getComputedStyle(document.body).fontFamily || 'sans-serif');
  const isDebate = (cls) => /^debate/.test(cls || '');
  /** 类别的颜色：成员 → 身份色；辩论 → 中性墨色；其他 → 灰 */
  function colorOf(cls) { if (isDebate(cls)) return Pal().group(); if (!cls || cls === 'other') return Pal().other(); return Pal().agent(cls); }
  /** HTML 里用 CSS 变量写颜色：换配色方案不用重画也会跟着变（--agent-<id> 由 配色.js 写到 :root） */
  function cssColor(cls) { if (isDebate(cls)) return `var(--group,${Pal().group()})`; if (!cls || cls === 'other') return `var(--other,${Pal().other()})`; return `var(--agent-${cls},${Pal().agent(cls)})`; }
  const stat = (k) => Pal().status(k);
  /** 类别的名字：成员名 / 双方辩论 / 三方辩论 / N 方辩论 / 其他 */
  function clsName(cls, np) {
    if (isDebate(cls)) { const n = np || (cls === 'debate2' ? 2 : cls === 'debate3' || cls === 'debate' ? 3 : 0); return n === 2 ? t('dv.debate2') : n === 3 ? t('dv.debate3') : n ? t('dv.debateN', { n }) : t('dv.debate'); }
    if (!cls || cls === 'other') return t('dv.other');
    return Mem().name(cls);
  }
  /** 旧接口：CLS_NAME.codex → "Codex"，CLS_NAME.debate2 → "双方辩论"（随语言变化，任何成员 id 都认） */
  const CLS_NAME = new Proxy({}, { get: (o, k) => (typeof k === 'string' ? clsName(k) : undefined) });
  /** 成员在界面上的顺序：已接入的在前，统计里出现过、现在没接入的接在后面 */
  function memberOrder(extra) {
    const ids = Mem().ids().slice();
    for (const e of extra || []) if (e && !ids.includes(e) && !isDebate(e) && e !== 'other') ids.push(e);
    return ids;
  }

  /* ───── 小工具 ───── */
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  // 记录时间交给面板的 T；日历键已经是访问者的本地日期。
  const calendarDay = (key) => /^\d{4}-\d\d-\d\d$/.test(key) ? new Date(key + 'T12:00:00') : T(key);
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const dayKey = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const r2 = (v) => Math.round(v * 100) / 100;
  /** 按"看起来多宽"截断：汉字、韩文算 2，拉丁字母算 1 */
  function clip(s, units) {
    s = String(s || '').replace(/\s+/g, ' ').trim(); let w = 0, i = 0;
    for (const ch of s) { w += /[ᄀ-ᇿ⺀-鿿가-힯豈-﫿＀-￯]/.test(ch) ? 2 : 1; if (w > units) return s.slice(0, i) + '…'; i += ch.length; }
    return s;
  }
  /** 从尾部截："…报告审查"（同一系列的名字前半截都一样时，留后半截才分得开） */
  function clipTail(s, units) {
    const ch = [...String(s || '').replace(/\s+/g, ' ').trim()]; let w = 0, i = ch.length;
    while (i > 0) { const cw = /[ᄀ-ᇿ⺀-鿿가-힯豈-﫿＀-￯]/.test(ch[i - 1]) ? 2 : 1; if (w + cw > units - 1) break; w += cw; i--; }
    return i > 0 ? '…' + ch.slice(i).join('') : ch.join('');
  }
  /** 有没有汉字 / 假名 / 韩文：字距拉开（.16em）只给拉丁字母用，中日韩文字用 .cjk 收回到 .04em */
  const isCJK = (s) => /[ᄀ-ᇿ⺀-鿿가-힯豈-﫿＀-￯]/.test(String(s || ''));
  const MEAS = document.createElement('canvas').getContext('2d');
  function textW(s, size = 12, weight = 500) { MEAS.font = `${weight} ${size}px ${fontFamily()}`; return MEAS.measureText(String(s)).width; }
  /** 截到给定像素宽 */
  function fitText(s, maxW, size = 12, weight = 500) {
    s = String(s || '').replace(/\s+/g, ' ').trim();
    if (textW(s, size, weight) <= maxW) return s;
    let lo = 0, hi = s.length;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (textW(s.slice(0, mid) + '…', size, weight) <= maxW) lo = mid; else hi = mid - 1; }
    return lo ? s.slice(0, lo) + '…' : '';
  }
  const div = (cls, parent) => { const e = document.createElement('div'); e.className = cls; if (parent) parent.appendChild(e); return e; };
  /** 横向能滚的容器（.dv4-hfade）：还能往哪边滚，哪边就渐隐 32px（data-fade = l / r / lr）；sides 限定只在哪几边渐隐 */
  function scrollFade(el, sides = 'lr') {
    const max = el.scrollWidth - el.clientWidth;
    const f = (sides.includes('l') && el.scrollLeft > 2 ? 'l' : '') + (sides.includes('r') && el.scrollLeft < max - 2 ? 'r' : '');
    if ((el.dataset.fade || '') !== f) el.dataset.fade = f;
  }
  const DPR = () => Math.min(2, W.devicePixelRatio || 1);
  function sizeCanvas(cv, w, h) { const r = DPR(); const W2 = Math.max(1, Math.round(w * r)), H2 = Math.max(1, Math.round(h * r)); if (cv.width !== W2 || cv.height !== H2) { cv.width = W2; cv.height = H2; } cv.style.width = w + 'px'; cv.style.height = h + 'px'; return r; }
  const ICON = {
    plus: '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M8 3.5v9M3.5 8h9"/></svg>',
    minus: '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M3.5 8h9"/></svg>',
    fit: '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 6V2.5H6M10 2.5h3.5V6M13.5 10v3.5H10M6 13.5H2.5V10"/></svg>',
    play: '<svg width="16" height="16" viewBox="0 0 16 16"><path d="M5.2 3.4v9.2l7.3-4.6z" fill="currentColor"/></svg>',
    stop: '<svg width="16" height="16" viewBox="0 0 16 16"><rect x="4" y="4" width="8" height="8" rx="1.6" fill="currentColor"/></svg>',
  };
  /** 皇冠（主持人）：金色，一点高光 */
  const crownSVG = (cls = '') => `<svg class="dv4-crown ${cls}" viewBox="0 0 18 14" aria-hidden="true"><defs><linearGradient id="dvCrownG" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F6DC8A"/><stop offset=".55" stop-color="#E2B547"/><stop offset="1" stop-color="#B8862A"/></linearGradient></defs><path d="M2 11.2 1.2 4.4l4.2 3.1L9 1.6l3.6 5.9 4.2-3.1-.8 6.8z" fill="url(#dvCrownG)" stroke="#9A6E1C" stroke-width=".7" stroke-linejoin="round"/><rect x="2" y="11.4" width="14" height="1.9" rx=".9" fill="#C99A35" stroke="#9A6E1C" stroke-width=".6"/><circle cx="9" cy="1.6" r="1.15" fill="#FBEBB5" stroke="#9A6E1C" stroke-width=".5"/><circle cx="1.2" cy="4.4" r=".95" fill="#FBEBB5" stroke="#9A6E1C" stroke-width=".5"/><circle cx="16.8" cy="4.4" r=".95" fill="#FBEBB5" stroke="#9A6E1C" stroke-width=".5"/></svg>`;

  /* ───── 记录预处理 ───── */
  let prepared;
  function prep(stats) {
    const M = Mem();
    if (prepared?.stats === stats && prepared.members === M && prepared.offset === sourceOffset) return prepared.records;
    const records = (stats.records || []).map((r) => {
      const seats = (r.e || []).map((e) => M.get(e)?.id).filter(Boolean);
      const real = [...new Set(seats)], np = seats.length;
      const cls = r.k === 'debate' ? 'debate' : real[0] || 'other';
      const tt = T(r.t);
      const proj = r.p != null ? stats.projects[r.p] : null, topic = r.tp != null ? stats.topics[r.tp] : null;
      const slug = String(r.i || '').replace(/^\d{8}-\d{6}-[问辩]-/, '').replace(/_/g, ' ');
      return Object.assign({}, r, { ts: r.t || '', cls, np, real, t: tt, day: tt ? dayKey(tt) : '', hour: tt ? tt.getHours() : null, proj, topic, slug, bad: r.s === 'error' });
    });
    prepared = {stats, members:M, offset:sourceOffset, records};
    return records;
  }
  /** Muse 的交接：面板统计里的 handoffs 变成一条条「记录」，只给流向、星图、时间线画（总览按成员的那一档单独加）。
      会话数、额度、节奏轨道不用它。状态：done 已带回 · failed 没有收回 · running 还在等（不到 60 分钟）· unanswered 超过 60 分钟没带回（不当作进行中）。 */
  const HANDOFF_WAIT = 3600;
  function prepH(stats) {
    const hs = stats.handoffs, M = Mem();
    if (!Array.isArray(hs) || !hs.length || !M.get('muse')) return [];
    const recs = prep(stats), common = new Map();
    for (const r of recs) if (r.tp != null && r.proj) { const m = common.get(r.tp) || new Map(); m.set(r.proj, (m.get(r.proj) || 0) + 1); common.set(r.tp, m); }
    const nowS = (W.NowState?.Feed || Date).now() / 1000;
    return hs.filter((h) => h && Number.isFinite(h.s)).map((h) => {
      const tp = stats.topics.findIndex((x) => x.key === h.k), topic = tp >= 0 ? stats.topics[tp] : { key: h.k, name: h.n || h.k, n: 0 };
      const m = common.get(tp), top = m ? [...m].sort((a, b) => b[1] - a[1])[0][0] : null;
      const who = M.get(h.f), proj = top || { key: 'from:' + (h.f || 'user'), app: '', title: who ? who.name : t('dv.rh.you') };
      const tt = new Date(h.s * 1000), state = h.r != null ? 'done' : h.x ? 'failed' : nowS - h.s <= HANDOFF_WAIT ? 'running' : 'unanswered';
      return { i: 'handoff:' + h.i, k: 'ask', ho: true, hs: state, s: state === 'done' ? 'done' : state, e: ['muse'], real: ['muse'], cls: 'muse', np: 1, ts: String(h.s), t: tt, day: dayKey(tt), hour: tt.getHours(),
        proj, topic, slug: topic.name, sec: h.r != null ? Math.max(0, h.r - h.s) : 0, bad: false, from: h.f, end: h.r != null ? new Date(h.r * 1000) : null };
    });
  }
  /* ───── 一条记录现在怎么样：流向、星图、时间线、图例、提示框、右栏共用一个判断、一套记号（状态.js 的，轨道也是） ─────
     r.sk 是说法（running / queued / interrupted / guest.out …），r.st 是记号（run / queue / stop / out …，写完的是 done：实心点）。
     面板那份记录比统计新，先看它；交接等满 60 分钟，从「已交出」变成「还没带回」。 */
  const STATE_MARK = { queued: 'queue', running: 'run', starting: 'start', done: 'done', error: 'fail', interrupted: 'stop', stopped: 'stop', unknown: 'unknown',
    'guest.out': 'out', 'guest.late': 'out', 'guest.returned': 'done', 'guest.failed': 'fail' };
  const HANDOFF_STATE = { done: 'guest.returned', failed: 'guest.failed', running: 'guest.out', unanswered: 'guest.late' };
  const STATE_ORDER = ['running', 'starting', 'queued', 'guest.out', 'guest.late', 'guest.failed', 'interrupted', 'stopped', 'unknown'];
  const word = (key, vars) => W.NowState?.word(key, lang(), vars) || key;
  function stamp(recs, opts) {
    const nowS = (W.NowState?.Feed || Date).now() / 1000;
    for (const r of recs) {
      const x = (!r.ho && opts?.lookup?.(r.i)) || {}, s = x.state || r.s || 'done', sr = x.state ? x.sr : r.sr;
      if (r.hs === 'running' && nowS - +r.t / 1000 > HANDOFF_WAIT) r.hs = 'unanswered';
      r.sk = r.ho ? HANDOFF_STATE[r.hs] : x.now?.state || (sr && s !== 'done' && s !== 'error' ? (sr === 'exited' ? 'interrupted' : 'unknown') : s);
      if (!STATE_MARK[r.sk]) r.sk = 'unknown';
      r.st = STATE_MARK[r.sk]; r.bad = r.sk === 'error';
      r.began = x.now?.began ?? (r.t ? +r.t / 1000 : null);
      if (r.sec == null && r.sk === 'done' && x.now?.since > r.began) r.sec = x.now.since - r.began;   // 刚写完、统计还没跟上
    }
    return recs;
  }
  const going = (r) => r.st === 'run' || r.st === 'start';
  /** 还没写完、没写成的（出错的另有一圈红环）：图上的点换成状态记号 */
  const odd = (r) => r.st !== 'done' && !r.bad;
  /** 用时那一栏：写完的写用了多久，在写的写走动的时间，交出去的写等了多久，别的写它的状态 */
  function durOf(r) {
    const ns = W.NowState, ms = ns && (going(r) || r.sk === 'guest.out') ? ns.since(r.began) : null;
    return ms != null ? (r.ho ? ns.span(ms, lang()) : ns.clock(ms)) : r.sk === 'error' && r.sec == null ? '' : r.st === 'done' || r.sk === 'error' ? fmtDur(r.sec) : word(r.sk);
  }
  /** 光写一个时间说不清的，再写上它的状态 */
  const tagOf = (r) => (going(r) || r.sk === 'guest.out' ? word(r.sk) : '');
  /** 图例里没写完、没写成的那几项：[颜色, 说法, 条数, 记号]。图里没有的不列 */
  function stateItems(recs) {
    const n = d3.rollup(recs, (v) => v.length, (r) => r.sk);
    return STATE_ORDER.filter((k) => n.get(k)).map((k) => [null, word(k), num(n.get(k)), 'st:' + STATE_MARK[k]]);
  }
  /** 每秒一次。在面板里和左栏、总览共用一只钟，几处的秒表同一刻跳 */
  const everySecond = (fn) => {
    if (W.NowState) return W.NowState.every(fn);
    const id = setInterval(fn, 1000); return () => clearInterval(id);
  };
  /** 还没写完的那几条：每秒改一次走动的时间；状态变了（写完、停下、交接等满 60 分钟）就重画。没有这样的记录时不跑，看不见时不动 */
  function liveClock(opts, tick, redraw) {
    let rest = null, all = [];
    const beat = () => {
      if (document.hidden || !all.length) return;
      const was = all.map((r) => r.sk).join(); stamp(all, opts);
      if (all.map((r) => r.sk).join() !== was) redraw(); else tick();
    };
    return {
      set(recs) { all = recs.filter((r) => going(r) || r.st === 'queue' || r.sk === 'guest.out'); if (!all.length) this.stop(); else rest ||= everySecond(beat); },
      stop() { rest = rest?.(); },
    };
  }
  /** 提示框里的那一行：用时（或状态）、日期、时间 */
  function whenHTML(r) { const d = durOf(r), tag = tagOf(r); return `${d ? `<b>${esc(d)}</b>` : ''}${esc([tag, r.t ? dMD(r.t) + ' ' + dHM(r.t) : ''].filter(Boolean).join(' · '))}`; }
  /** 有几次：会商和交接分开数，全站同一个口径（会商数不算交接） */
  function countHTML(recs) {
    const ho = recs.filter((r) => r.ho).length, n = recs.length - ho;
    return [...(n || !ho ? [`<b>${num(n)}</b>${esc(tn('dv.unit.councils', n))}`] : []), ...(ho ? [`<b>${num(ho)}</b>${esc(tn('dv.unit.handoffs', ho))}`] : [])].join(' · ');
  }
  function countText(recs) {
    const ho = recs.filter((r) => r.ho).length, n = recs.length - ho;
    return [...(n || !ho ? [tn('dv.nTimes', n)] : []), ...(ho ? [`${num(ho)} ${tn('dv.unit.handoffs', ho)}`] : [])].join(' · ');
  }
  /** 立场的记号：0 一致「＝」· 1 仍有分歧「≠」· 2 其他说法「≈」。一律用中性的字色：有分歧不是出错 */
  const stancePath = (ds) => (ds === 2 ? 'M-5 -2C-1 -6 1 2 5 -2M-5 2C-1 -2 1 6 5 2' : 'M-5 -2H5M-5 2H5' + (ds === 1 ? 'M-3 5L3 -5' : ''));
  const kindOf = (r) => (r.ho ? t('dv.ho.kind') : r.k === 'debate' ? t('dv.kind.debate') : t('dv.kind.ask'));
  /** 画图用的全部记录：没有 Muse 交接时就是 prep() 本身（同一个数组） */
  function prepAll(stats) { const a = prep(stats), h = prepH(stats); return h.length ? a.concat(h) : a; }
  function titleOf(r, opts) { const x = opts && opts.lookup && opts.lookup(r.i); return (x && x.title) || r.slug || r.i; }
  function span(recs) {
    const ext = d3.extent(recs, (r) => r.t);
    if (!ext[0]) { const d = d3.timeDay.floor(new Date()); return { d0: d, d1: d3.timeDay.offset(d, 1) }; }
    return { d0: d3.timeDay.floor(ext[0]), d1: d3.timeDay.offset(d3.timeDay.floor(ext[1]), 1) };
  }
  /** 当前语言的日期范围文字（同一天只写一次） */
  function rangeText(s) { const a = s[0], b = d3.timeDay.offset(s[1], -1); return +a === +b ? dMD(a) : `${dMD(a)} – ${dMD(b)}`; }

  /* ───── 公共小件：提示、图例、检查器 ───── */
  function makeTip(host) {
    const tip = div('dv-tip dv4-tip', host); tip.hidden = true; let last = '';
    function place(ev) {
      const r = host.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
      let x = ev.clientX - r.left + 16, y = ev.clientY - r.top + 16;
      if (x + w > r.width - 8) x = ev.clientX - r.left - w - 16;
      if (y + h > r.height - 8) y = ev.clientY - r.top - h - 14;
      tip.style.transform = `translate(${Math.round(Math.max(8, x))}px,${Math.round(Math.max(8, y))}px)`;
    }
    return {
      show(html, ev) { if (html != null && html !== last) { tip.innerHTML = html; last = html; } tip.hidden = false; if (ev) place(ev); },
      move(ev) { if (!tip.hidden) place(ev); },
      hide() { tip.hidden = true; },
      get shown() { return !tip.hidden; },
    };
  }
  /** 提示框：数值在前、说明在后；rows 用一小段颜色线标出是谁（"点一下……"这类操作提示不写：手形光标已经说明能点） */
  function tipHTML({ title, value, sub, rows, warn }) {
    return `${title ? `<div class="tt">${esc(title)}</div>` : ''}${value ? `<div class="tv">${value}</div>` : ''}${sub ? `<div class="ts">${esc(sub)}</div>` : ''}`
      + (rows && rows.length ? `<div class="tr">${rows.map(([c, name, v]) => `<span><i style="background:${c}"></i><em>${esc(name)}</em><b>${v}</b></span>`).join('')}</div>` : '')
      + (warn ? `<div class="tw">${W.NowState?.mark('fail', 13) || ''}${esc(warn)}</div>` : '');
  }
  /** 出错的记号（全站一致：星图、时间线、图例）：点外隔一点空，一圈 0.8px 的红色细环 */
  const ERR_GAP = 1.5, ERR_W = 0.8;
  function errMarkSVG(c, r = 2.6) {
    const R = r + ERR_GAP + ERR_W / 2, s = Math.ceil(R + 1) * 2;
    return `<svg class="dv4-mksvg" width="${s}" height="${s}" viewBox="${-s / 2} ${-s / 2} ${s} ${s}" aria-hidden="true"><circle r="${r}" fill="${c}"/><circle r="${r2(R)}" fill="none" stroke="${stat('critical')}" stroke-width="${ERR_W}"/></svg>`;
  }
  /** 会动的记号叠在图的上面（HTML）：动画加在图里面的图形上，浏览器每帧都要把整张图重画一遍。底下垫一块底色，图里同一处不再画别的 */
  function markLayer(box) {
    const layer = div('dv4-marks', box), els = new Map();
    put.el = layer;
    return put;
    /** items：[{ key, x, y, size, col, op }]，不在里面的就拿掉 */
    function put(items) {
      const keep = new Set(items.map((o) => o.key));
      for (const [k, e] of els) if (!keep.has(k)) { e.remove(); els.delete(k); }
      for (const o of items) {
        let e = els.get(o.key);
        if (!e) { els.set(o.key, e = document.createElement('span')); layer.appendChild(e); }
        if (e.dataset.size !== String(o.size)) { e.dataset.size = o.size; e.innerHTML = W.NowState?.mark('run', o.size) || ''; }
        e.style.transform = `translate(${r2(o.x - o.size / 2)}px,${r2(o.y - o.size / 2)}px)`; e.style.color = o.col; e.style.opacity = o.op ?? '';
      }
    }
  }
  /** 静止的状态记号，嵌进图里用 */
  const glyphHTML = (st, r) => W.NowState?.glyph(st, r) || '';
  /** 图例的小记号跟着图里的记号走：dot 圆点（点图）· sq 方块（带子、柱子）· sqo 带细框的方块（色阶最淡的一档）· line 短线 · ring 细环 · err 出错 · st:… 状态记号 */
  function markHTML(c, sh) {
    if (sh && sh.startsWith('st:')) return `<svg class="dv4-mksvg" width="13" height="13" viewBox="-8 -8 16 16" aria-hidden="true">${glyphHTML(sh.slice(3))}</svg>`;
    if (sh === 'err') return errMarkSVG(c || tok().ink3);
    if (sh === 'ring') return `<i class="dv4-mk ring" style="color:${c}"></i>`;
    return `<i class="dv4-mk ${sh || 'sq'}" style="background:${c}"></i>`;
  }
  /** 图例：紧凑的两列；items 每项 [颜色, 名字, 数量?, 记号?, 悬停说明?]；shape 是没写记号时的默认记号 */
  function legendHTML(items, shape = 'sq', title = '') {
    return `<div class="dv-legend dv4-lg"${title ? ` title="${esc(title)}"` : ''}>${items.map(([c, txt, n, sh, tip]) => `<span${tip ? ` title="${esc(tip)}"` : ''}>${markHTML(c, sh || shape)}<b>${esc(txt)}</b>${n != null ? `<em>${n}</em>` : ''}</span>`).join('')}</div>`;
  }
  function inspBlock(title, body, extra = '') { return `<div class="insp-h"><b>${esc(title)}</b>${extra}</div><div class="dv-ib">${body}</div>`; }
  function bigHTML(items) { return `<div class="dv-big">${items.map(([n, label]) => `<span><em>${n}</em>${esc(label)}</span>`).join('')}</div>`; }
  function recRow(r, opts) {
    return `<button class="dv-rec" type="button" data-open="${esc(r.i)}"><i style="background:${cssColor(r.cls)}"></i><span class="t">${esc(clip(titleOf(r, opts), 34))}</span><span class="m">${r.t ? esc(dMDn(r.t) + ' ' + dHM(r.t)) : ''}${r.bad ? ` · <b>${esc(word('error'))}</b>` : r.sk && r.st !== 'done' ? ' · ' + esc(word(r.sk)) : ''}</span></button>`;
  }
  /** 分段控件：面板的全站通用 .seg（高、圆角、内边距、字号、选中态都由面板定义，这里不写样式） */
  function segHTML(aria, items, cur, attr = 'k') { return `<span class="seg" role="group" aria-label="${esc(aria)}">${items.map(([k, label, title]) => `<button type="button" data-${attr}="${k}" aria-pressed="${k === cur}"${title ? ` title="${esc(title)}"` : ''}>${esc(label)}</button>`).join('')}</span>`; }
  /** 时间范围：全站同一个组件、同一顺序「7 天｜30 天｜全部」；cur 不是这三个（流向用时间刷选的一段）时都不按下 */
  const rangeSeg = (cur) => segHTML(t('dv.range.aria'), [['7', t('dv.range.d7')], ['30', t('dv.range.d30')], ['all', t('dv.range.all')]], cur, 'r');
  /** 缩放：三个面板的 .ibtn（32×32 图标按钮）；操作说明（help）写进每个按钮的 title 第二行，不占页面 */
  function zoomBtns(help = '', disabled = false) {
    const b = (z, icon, label) => `<button type="button" class="ibtn" data-z="${z}"${disabled ? ' disabled' : ''} title="${esc(label + (help ? '\n' + help : ''))}" aria-label="${esc(label)}">${icon}</button>`;
    return `<span class="dv4-zoom" role="group" aria-label="${esc(t('dv.zoom.aria'))}">${b('out', ICON.minus, t('dv.zoom.out'))}${b('in', ICON.plus, t('dv.zoom.in'))}${b('fit', ICON.fit, t('dv.zoom.fitTip'))}</span>`;
  }
  /** 被砍掉的"怎么读"说明不是删掉了事：写进一段看不见的文字，图用 aria-describedby 指过去 */
  let DESC_SEQ = 0;
  function describe(host, el, html) {
    let p = host.querySelector(':scope > .dv4-sr[data-desc]');
    if (!p) { p = document.createElement('p'); p.className = 'dv4-sr'; p.dataset.desc = ''; p.id = 'dvDesc' + (++DESC_SEQ); host.appendChild(p); }
    p.innerHTML = html;
    if (el) el.setAttribute('aria-describedby', p.id);
  }
  /** 头部工具栏：面板换主题、刷新时会重建头部，容器会被换掉——发现换了就重新画上去。
      内容没变就不动（返回 false）：按到一半的按钮不会落空，翻开的芯片行不会跳回去 */
  function paintControls(box, html) {
    if (box.firstElementChild?.dvFrom === html) return false;
    const active = document.activeElement;
    const key = box.contains(active) && ['r', 'z', 'id'].find((k) => active.dataset[k] != null);
    box.innerHTML = html;
    if (box.firstElementChild) box.firstElementChild.dvFrom = html;
    if (key) {
      const value = active.dataset[key];
      const buttons = [...box.querySelectorAll('[data-' + key + ']')];
      const match = buttons.find((b) => b.dataset[key] === value) ||
        (key === 'id' && buttons.find((b) => b.dataset.id.replace(/^live:/, '') === value.replace(/^live:/, '')));
      match?.focus({preventScroll:true});
    }
    return true;
  }
  function toolsCtl(opts, render, onClick) {
    let el = null;
    const find = () => (opts.tools && opts.tools.isConnected ? opts.tools : document.getElementById('dvTools'));
    const paint = (cur) => { el = cur; opts.tools = cur; paintControls(cur, `<div class="dv4-tools" data-dv-tools>${render()}</div>`); cur.onclick = onClick; };
    const sync = () => { const cur = find(); if (cur && (cur !== el || !cur.querySelector('[data-dv-tools]'))) paint(cur); };
    const phd = document.getElementById('phd');
    const mo = phd && W.MutationObserver ? new MutationObserver(sync) : null;
    if (mo) mo.observe(phd, { childList: true, subtree: true });
    sync();
    return { refresh() { const cur = find(); if (cur) paint(cur); }, destroy() { if (mo) mo.disconnect(); const cur = find(); if (cur && cur.querySelector('[data-dv-tools]')) { cur.innerHTML = ''; cur.onclick = null; } } };
  }
  /** 检查器（右栏）里的点击：话题、窗口、取消选中……（打开记录由面板统一处理 data-open） */
  function inspClicks(handler) {
    const click = (e) => { if (e.target.closest('#insp,#dvDetail')) handler(e); };
    document.addEventListener('click', click);
    return () => document.removeEventListener('click', click);
  }
  /** 流向、星图、时间线里的节点、连线、圆点：和日历一样漫游 tabindex——整张图只有一个停靠点（tabindex=0），方向键在图里移动、焦点所在的那个成为停靠点 */
  const roveButtons = (svg) => Array.from(svg.querySelectorAll('[data-gb]'));
  function roveTo(svg, target) { for (const b of roveButtons(svg)) b.setAttribute('tabindex', b === target ? '0' : '-1'); }
  const ROVE_PENDING = new WeakSet();
  function roveStop(svg) {   // 重画后原来的停靠点可能没了：补上一个，保证 Tab 进得来
    ROVE_PENDING.delete(svg);
    const all = roveButtons(svg);
    if (all.length && !all.some((b) => b.getAttribute('tabindex') === '0')) all[0].setAttribute('tabindex', '0');
  }
  function graphButton(selection, label, activate) {
    selection.attr('role', 'button').attr('data-gb', '').attr('aria-label', label)
      .each(function () {
        const svg = this.ownerSVGElement;
        if (this.getAttribute('tabindex') == null) this.setAttribute('tabindex', svg?.querySelector('[data-gb][tabindex="0"]') ? '-1' : '0');
        if (svg && W.requestAnimationFrame && !ROVE_PENDING.has(svg)) { ROVE_PENDING.add(svg); W.requestAnimationFrame(() => roveStop(svg)); }
      })
      .on('focus.rove', function () { if (this.ownerSVGElement) roveTo(this.ownerSVGElement, this); })
      .on('keydown.access', function (ev, datum) {
        if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); ev.stopPropagation(); activate(ev, datum); return; }
        if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(ev.key)) return;
        ev.preventDefault();
        const buttons = roveButtons(this.ownerSVGElement);
        const dir = ev.key === 'ArrowLeft' || ev.key === 'ArrowUp' ? -1 : 1;
        const next = buttons[(buttons.indexOf(this) + dir + buttons.length) % buttons.length];
        if (next) { roveTo(this.ownerSVGElement, next); next.focus(); }
      });
  }
  const emptyHTML = (title, body) => `<div class="dv4-empty"><div class="ic">◌</div><b>${esc(title)}</b>${body ? `<span>${esc(body)}</span>` : ''}</div>`;

  /* ───── 主题 / 配色 / 语言 / 成员变化：所有正在显示的图重画（同一帧里只画一次） ───── */
  const LIVE = new Set(), OVERVIEWS = new Set();
  let envRaf = 0;
  function envChanged() {
    TK = null; FONT = '';
    cancelAnimationFrame(envRaf);
    envRaf = requestAnimationFrame(() => {
      envRaf = 0;
      for (const v of LIVE) { try { v.retheme && v.retheme(); } catch (e) { console.warn('[数据视图] 重画失败', e); } }
      for (const o of OVERVIEWS) { try { o(); } catch (e) { console.warn('[数据视图] 总览重画失败', e); } }
    });
  }
  const SUBS = { pal: false, lang: false, mem: false };
  function subscribe() {
    if (!SUBS.pal && W.Palette && W.Palette.onChange) { W.Palette.onChange(envChanged); SUBS.pal = true; }
    if (!SUBS.lang && W.I18N && W.I18N.onChange) { W.I18N.onChange(envChanged); SUBS.lang = true; }
    if (!SUBS.mem && W.Members && W.Members.onChange) { W.Members.onChange(() => { prepared = null; for (const v of LIVE) v.remodel && v.remodel(); envChanged(); }); SUBS.mem = true; }
  }
  function applyTheme(t0) {
    THEME = MODES.includes(t0) ? t0 : 'light';
    const P = Pal(); if (P.setMode && P.mode !== THEME) P.setMode(THEME);   // 面板没同步配色的深浅时，这里补上（重复调用没关系）
    TK = null;
  }

  /* ───── 样式：数据视图自带（注入一次；面板.html 里的旧 .dv-* 规则在这里被覆盖）
     页头工具区只排版：分段控件和图标按钮是面板的全站通用 .seg / .ibtn，这里不给它们写样式。 ───── */
  const CSS = `
.dv-svg{font-family:inherit;font-size:12px;line-height:1;-webkit-font-smoothing:antialiased}
.dv-svg text{font-family:inherit}
.dv4-sr{position:absolute!important;width:1px!important;height:1px!important;margin:-1px!important;padding:0!important;overflow:hidden!important;clip:rect(0 0 0 0)!important;clip-path:inset(50%)!important;white-space:nowrap!important;border:0!important}
.dv4-tools{display:flex;align-items:center;justify-content:flex-end;gap:8px;flex-wrap:wrap}
.dv4-zoom{display:inline-flex;align-items:center;gap:8px}
.dv4-tip{max-width:320px;padding:10px 12px 11px;border-radius:14px;font-size:12px;line-height:1.45}
.dv4-tip .tt{font-weight:600;color:var(--ink1);font-size:13px;line-height:1.4;word-break:break-word}
.dv4-tip .tv{margin-top:3px;color:var(--ink1);font-size:12px}.dv4-tip .tv b{font-size:16px;font-weight:600;font-variant-numeric:tabular-nums;margin-right:3px}
.dv4-tip .ts{margin-top:2px;color:var(--ink3);font-size:12px}
.dv4-tip .tr{display:grid;gap:3px;margin-top:7px;padding-top:7px;border-top:1px solid var(--hair)}
.dv4-tip .tr span{display:grid;grid-template-columns:12px 1fr auto;align-items:center;gap:8px;color:var(--ink2);font-size:12px}
.dv4-tip .tr i{width:12px;height:3px;border-radius:2px}.dv4-tip .tr em{font-style:normal}.dv4-tip .tr b{font-weight:600;color:var(--ink1);font-variant-numeric:tabular-nums}
.dv4-tip .tw{display:flex;align-items:center;gap:5px;margin-top:6px;color:var(--st-fail);font-size:12px;font-weight:600}
.dv-legend.dv4-lg{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px 16px;margin:0;font-size:12px;color:var(--ink2)}
.dv-legend.dv4-lg span{display:flex;align-items:center;gap:8px;min-width:0}
.dv-legend.dv4-lg b{flex:1;min-width:0;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.dv-legend.dv4-lg em{font-style:normal;font-weight:600;color:var(--ink1);font-variant-numeric:tabular-nums}
.dv4-mk{flex:none;display:inline-block}
.dv4-mk.sq,.dv4-mk.sqo{width:9px;height:9px;border-radius:3px}
.dv4-mk.sqo{box-shadow:inset 0 0 0 1px var(--ink3)}
.dv4-mk.dot{width:8px;height:8px;border-radius:50%}
.dv4-mk.line{width:12px;height:3px;border-radius:2px}
.dv4-mk.ring{width:9px;height:9px;border-radius:50%;background:none;border:1.5px solid currentColor;box-sizing:border-box}
.dv4-mksvg{flex:none;display:block;overflow:visible}
.dv-sel{display:grid;gap:8px}.dv-sel .dv-big{margin:2px 0 0}.dv-sel .insp-open{width:100%}.dv-sel .dv-clear{justify-self:center}
.dv4-range{font-size:12px;font-weight:600;color:var(--ink2);font-variant-numeric:tabular-nums}
.dv4-empty{position:absolute;inset:0;display:grid;place-content:center;justify-items:center;gap:6px;color:var(--ink3);font-size:13px;text-align:center;pointer-events:none}
.dv4-empty .ic{font-size:22px;opacity:.6}.dv4-empty b{color:var(--ink2);font-weight:600;font-size:13px}
.dv4-loading{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);display:flex;align-items:center;gap:10px;color:var(--ink3);font-size:13px;pointer-events:none}
/* 横向会滚动的容器：还能往哪边滚，哪边就渐隐 32px（scrollFade 写 data-fade） */
.dv4-hfade[data-fade="l"]{-webkit-mask-image:linear-gradient(90deg,transparent,#000 32px);mask-image:linear-gradient(90deg,transparent,#000 32px)}
.dv4-hfade[data-fade="r"]{-webkit-mask-image:linear-gradient(90deg,#000 calc(100% - 32px),transparent);mask-image:linear-gradient(90deg,#000 calc(100% - 32px),transparent)}
.dv4-hfade[data-fade="lr"]{-webkit-mask-image:linear-gradient(90deg,transparent,#000 32px,#000 calc(100% - 32px),transparent);mask-image:linear-gradient(90deg,transparent,#000 32px,#000 calc(100% - 32px),transparent)}
/* 流向 */
.dv-flow{display:flex;flex-direction:column}
.dv4-flow-main{position:relative;flex:1;min-height:0;display:flex}
.dv-flow .dv-scroll{flex:1;min-height:0;overflow:auto;padding:0 10px}
.dv4-flow .dv-col{font-size:11px;font-weight:600;letter-spacing:.16em;text-transform:uppercase}
.dv4-flow .dv-col.cjk,.dv4-lab text.reg.cjk,.dv4-rh .rh-col.cjk{letter-spacing:.04em}
.dv4-flow .dv-links path{cursor:pointer;transition:opacity .22s,fill-opacity .22s;shape-rendering:geometricPrecision}
.dv4-flow .nd{cursor:pointer}
.dv4-flow .nd rect{transition:opacity .22s}
.dv4-flow text.lb{font-size:12px;font-weight:500;paint-order:stroke;stroke:var(--s1);stroke-width:4px;stroke-linejoin:round;transition:opacity .22s;cursor:pointer}
.dv4-flow text.lb .c{font-size:11px;font-weight:500;font-variant-numeric:tabular-nums}
.dv4-flow .dv4-leads path{fill:none;stroke-width:.8;transition:opacity .22s}
.dv4-flow.focusing .dv-links path{opacity:.09}
.dv4-flow.focusing .dv-links path.on{opacity:1;fill-opacity:.78}
.dv4-flow.focusing .nd{opacity:.22}.dv4-flow.focusing .nd.on{opacity:1}
.dv4-flow.focusing text.lb{opacity:.28}.dv4-flow.focusing text.lb.on{opacity:1}
.dv4-flow.focusing .dv4-leads path{opacity:.2}
.dv4-flow .mk{color:var(--st-wait)}
.dv4-flow.focusing:not(:has(.nd.run.on))~.dv4-marks{opacity:.22}
/* 叠在图上的记号：在跑的那几条，动画只在这几个小方块里 */
.dv4-marks{position:absolute;left:0;top:0;width:0;height:0;pointer-events:none;transition:opacity .22s}
.dv4-marks>span{position:absolute;left:0;top:0;display:block;line-height:0;transition:opacity .28s}
.dv4-marks .ns{color:inherit}
.dv-flow .dv4-marks{left:10px}
.dv-particles{position:absolute;left:10px;top:0;pointer-events:none}
.dv4-brush{position:relative;flex:none;height:76px;margin:0 24px 8px;border-top:1px solid var(--hair);padding-top:4px}
.dv4-br{display:block;overflow:visible}
.dv4-br .bars rect{transition:fill .25s}
.dv4-br .overlay{cursor:crosshair}
.dv4-br .selection{fill:var(--accent);fill-opacity:.08;stroke:none;shape-rendering:crispEdges}
.dv4-br .handle{fill:transparent;cursor:ew-resize}
.dv4-grip{pointer-events:none}
.dv4-grip rect{fill:var(--s1);stroke:var(--ink3);stroke-width:1}
.dv4-grip path{fill:none;stroke:var(--ink2);stroke-width:1;stroke-linecap:round}
.dv4-brlab text{font-size:11px;font-weight:600;font-variant-numeric:tabular-nums}
.dv4-br .ax text{font-size:10.5px;font-variant-numeric:tabular-nums}
.dv4-br .ax text.mo{font-weight:600}
.dv4-br .edge{stroke-width:1;shape-rendering:crispEdges}
/* 星图（星系图集） */
.dv-stars{display:flex;flex-direction:column}
.dv4-stage{position:relative;flex:1;min-height:0;overflow:hidden;background:var(--s1);touch-action:none}
.dv4-stage canvas{position:absolute;left:0;top:0;pointer-events:none}
.dv4-field{opacity:0;transition:opacity .9s ease}
.dv4-field.on{opacity:1}
.dv4-stars{position:absolute;left:0;top:0;cursor:grab}
.dv4-stars:active{cursor:grabbing}
.dv4-stars.hand{cursor:pointer}
.dv4-stars .cl{transition:opacity .28s}
.dv4-stars .cl circle.off{opacity:.1}
.dv4-stars .cl circle.odd:not(.off){fill:none}
.dv4-stars .mk{pointer-events:none;transition:opacity .28s}
.dv4-stars .ring{fill:none;pointer-events:none}
.dv4-stars.focusing .cl{opacity:.16}.dv4-stars.focusing .cl.sib{opacity:.62}.dv4-stars.focusing .cl.on{opacity:1}
.dv4-lab{transition:opacity .3s;pointer-events:none}
.dv4-lab text{font-size:11.5px;font-weight:500;paint-order:stroke;stroke-width:3.5px;stroke-linejoin:round}
.dv4-lab text.big{font-size:12.5px;font-weight:600}
.dv4-lab text .c{font-size:10.5px;font-weight:500;font-variant-numeric:tabular-nums}
.dv4-lab text.reg{font-size:10.5px;font-weight:600;letter-spacing:.16em;text-transform:uppercase}
.dv4-lab line{stroke-width:.6}
.dv4-stars.focusing .dv4-lab{opacity:.25}.dv4-stars.focusing .dv4-lab.on{opacity:1}
.dv4-hi circle{fill:none;pointer-events:none}
.dv4-key{flex:none;display:flex;align-items:center;min-height:20px;padding:10px 24px 14px;font-size:12px;color:var(--ink2)}
.dv4-keyrow{display:flex;flex-wrap:wrap;align-items:center;gap:6px 18px;cursor:help}
.dv4-keyrow span{display:inline-flex;align-items:center;gap:7px;white-space:nowrap}
@media (max-width:760px){.dv4-key{padding:8px 14px 12px}.dv4-brush{margin:0 14px 8px}}
/* 时间线 */
.dv-time{display:flex;flex-direction:column}
.dv4-time{position:absolute;left:0;top:0;cursor:grab;touch-action:none}
.dv4-time:active{cursor:grabbing}
.dv4-time .ax text{font-size:10.5px;font-variant-numeric:tabular-nums}
.dv4-time .ax text.mo{font-size:11px;font-weight:600}
.dv4-time .it{cursor:pointer}
.dv4-time .it .er{pointer-events:none}
.dv4-time .dots .odd rect{fill:none}
.dv4-time .card text.t{font-size:12px;font-weight:600}
.dv4-time .card text.m{font-size:11px;font-variant-numeric:tabular-nums}
.dv4-time .card.live rect.bg{stroke:var(--st-run);stroke-opacity:.5}
.dv4-time .card.pend rect.bg{stroke-dasharray:4 3}
.dv4-time .card.pend rect.bar{fill-opacity:.4}
.dv4-time .mk{pointer-events:none}
.dv4-time .card .mk{color:var(--st-wait)}
.dv4-time .more{cursor:pointer}
.dv4-time .more text{font-size:12px;font-weight:600}
.dv4-time .peak text{font-size:11px;font-weight:600;font-variant-numeric:tabular-nums}
.dv4-time .lay{transition:opacity .3s}
.dv4-time .lay.hide{opacity:0;pointer-events:none}
/* 节奏轨道：芯片行和页头同宽（左右 24）、同高（32）；回放是面板的 .ibtn.lbl（面板旧的 .rh-play 深色底在这里改回 .ibtn 的样子） */
.dv-rhythm .rh-body{flex:1;min-height:0;overflow-y:auto;container-type:inline-size}
.dv-rhythm .dv-canvas{overflow-x:auto;overflow-y:hidden}
@media (max-width:760px){.dv-rhythm .dv-canvas{scrollbar-width:none}.dv-rhythm .dv-canvas::-webkit-scrollbar{display:none}
  .dv-rhythm{--rh-pad:16px}}
.dv-rhythm .dv-svg{position:relative;font-variant-numeric:tabular-nums}
.dv-rhythm .rh-bar{flex:none;display:flex;align-items:center;gap:8px;padding-block:2px 10px;padding-inline:var(--rh-pad,24px);border-bottom:1px solid var(--hair)}
.dv-rhythm .rh-chips{flex:1;min-width:0;display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;padding:2px 0}
.dv-rhythm .rh-chip{flex:none;display:inline-flex;align-items:center;gap:6px;height:32px;padding:0 12px 0 10px;border:0;border-radius:10px;box-shadow:inset 0 0 0 1px var(--hair);background:transparent;color:var(--ink2);font:500 12.5px/1 var(--font);white-space:nowrap;cursor:pointer;transition:background .18s,color .18s,box-shadow .18s}
.dv-rhythm .rh-chip:hover{box-shadow:inset 0 0 0 1px var(--hair2);color:var(--ink1)}
.dv-rhythm .rh-chip[aria-pressed="true"]{background:var(--accent);color:var(--on-accent);box-shadow:none}
.dv-rhythm .rh-chip i{flex:none;display:inline-block;width:8px;height:8px;border-radius:50%;box-sizing:border-box}
.dv-rhythm .rh-chip i.db{background:none;border:1.6px solid currentColor}
.dv-rhythm .rh-chip .tm{color:var(--ink3);font-variant-numeric:tabular-nums}
.dv-rhythm .rh-chip[aria-pressed="true"] .tm{color:inherit;opacity:.7}
.dv-rhythm .rh-chip .rh-st{flex:none;overflow:visible}
.dv-rhythm .rh-chip[aria-pressed="true"] .ns{color:inherit}
.dv-rhythm .rh-chip[aria-pressed="false"] .rh-live{color:var(--st-wait)}
.dv-rhythm .rh-chip[aria-pressed="false"] .rh-live:is([data-st="run"],[data-st="start"]){color:var(--st-run)}
.dv-rhythm .rh-bar>.rh-play{height:32px;padding:0 12px;background:var(--s2);color:var(--ink2);font:500 12.5px/1 var(--font)}
.dv-rhythm .rh-bar>.rh-play:hover{background:var(--s3);color:var(--ink1)}
/* 回放和停止是同一个按钮：两套字叠在一格里，换字时不变宽 */
.dv-rhythm .rh-play{display:inline-grid;place-items:center}
.dv-rhythm .rh-play>span{grid-area:1/1;display:inline-flex;align-items:center;gap:6px}
.dv-rhythm:not(.rh-playing) .rh-play>.halt,.dv-rhythm.rh-playing .rh-play>.go{visibility:hidden}
@media (prefers-reduced-motion:reduce){.dv-rhythm .rh-play{display:none}}
.dv4-rh .rh-col,.dv4-rh .rh-lab,.dv4-rh .rh-name{font:600 13px/1 var(--font);font-variant-numeric:tabular-nums;letter-spacing:normal;fill:var(--ink1)}
.dv4-rh .rh-role,.dv4-rh .ds,.dv4-rh .rh-sub{font:500 12px/1 var(--font);fill:var(--ink2)}
.dv4-rh .rh-col{fill:var(--ink2);font-size:12px}
.dv4-rh .rh-col.current{fill:var(--ink1);text-decoration:underline;text-underline-offset:5px}
.dv4-rh :is(.rh-ribbon,.rh-check-link,.rh-note,.rh-run-flow){--trace:color-mix(in srgb,var(--member) 76%,var(--ink1));--lit:color-mix(in srgb,var(--member) 86%,black)}
.dv4-rh.night :is(.rh-ribbon,.rh-check-link,.rh-note,.rh-run-flow){--trace:color-mix(in srgb,var(--member) 84%,var(--s1));--lit:var(--member)}
.dv4-rh .rh-bridge{stroke:var(--s1);fill:none;pointer-events:none}
.dv4-rh :is(.rh-ribbon,.rh-check-link){stroke:var(--trace);stroke-linecap:round;fill:none}
.dv4-rh:has(.rh-note.active) :is(.rh-ribbon,.rh-check-link):not(.active),
.dv4-rh:has(.rh-note.active) .rh-note:not(.active) .rh-node{stroke-opacity:.42}
.dv4-rh:has(.rh-note.active) .rh-conclusion.rh-done:not(.active) .rh-node{fill:color-mix(in srgb,var(--lit) 42%,var(--s1))}
.dv4-rh :is(.rh-ribbon,.rh-check-link).active{stroke:var(--lit);stroke-width:1.5}
.dv4-rh .rh-note{outline:none}
.dv4-rh .rh-hit{fill:transparent;stroke:transparent}
.dv4-rh .rh-note[role=button]{cursor:pointer}
.dv4-rh .rh-note[role=button]:hover .rh-hit{fill:var(--hair)}
.dv4-rh .rh-note:focus-visible .rh-hit{stroke:var(--ink1);stroke-width:1.5}
.dv4-rh .rh-node{fill:var(--trace);stroke:var(--trace);stroke-width:1.5}
.dv4-rh .rh-node.ring{fill:var(--s1)}
.dv4-rh .rh-node.pad{fill:var(--s1);stroke:none}
.dv4-rh .rh-note.active .rh-node:not(.pad){stroke:var(--lit);stroke-width:2.5}
.dv4-rh .rh-note.active .rh-halo{fill:var(--member);fill-opacity:.18}
.dv4-rh:has(.rh-note.active) .rh-note.rh-done:not(.active) .rh-node:not(.ring){fill:color-mix(in srgb,var(--trace) 42%,var(--s1))}
/* 实况：写完 = 细线 + 实心圆点；在写 = 同一条细线，一小段光沿着它滑进在写的人 + 带缺口、会呼吸的圈；没开始 = 虚线 + 小空心圆。静止的一张图也分得清 */
.dv4-rh .rh-run{pointer-events:none}
/* 正在送话的线还是原来那条细线，读完的退后一步；上面加一段光 */
.dv4-rh.rh-air :is(.rh-ribbon,.rh-check-link){stroke-opacity:.36}
.dv4-rh.rh-air :is(.rh-ribbon,.rh-check-link):has(+.rh-run-flow){stroke-opacity:.55}
.dv4-rh.rh-air.night :is(.rh-ribbon,.rh-check-link):has(+.rh-run-flow){stroke-opacity:.85}
/* 光是叠起来的几段：一段比一段短，头对齐，尾巴就淡下去。--a 这一段多长，--l 整条线多长，--at 头走到哪（0 到 1） */
@property --at{syntax:'<number>';inherits:true;initial-value:0}
.dv4-rh .rh-run-flow{--beam:var(--trace);animation:rhFlow 2.6s cubic-bezier(.45,.05,.4,1) infinite}
.dv4-rh.night .rh-run-flow{--beam:color-mix(in srgb,var(--member) 45%,white)}
.dv4-rh .rh-run-flow.slow{animation-duration:7.8s}
.dv4-rh .rh-run-flow path{fill:none;stroke:var(--beam);stroke-linecap:round;stroke-dasharray:var(--a) 9999;stroke-dashoffset:calc(var(--a) - var(--at)*(var(--l) + 72px))}
.dv4-rh:not(.night) .rh-glow{display:none}
.dv4-rh .rh-note:is(.rh-run,[data-st="start"]) .rh-tm{fill:var(--st-run);font-weight:700}
.dv4-rh .rh-note.rh-run .rh-lab{font-weight:600}
.dv4-rh .rh-note[data-st="fail"] .rh-lab{fill:var(--st-fail)}
.dv4-rh .rh-note:is([data-st="stop"],[data-st="queue"],[data-st="unknown"],[data-st="out"]) .rh-lab{fill:var(--ink2)}
.dv4-rh .rh-what{fill:var(--ink3)}
.dv4-rh .rh-note,.dv4-rh .rh-idle{color:var(--ink2)}
.dv4-rh .rh-todo{fill:var(--s1);stroke:var(--ink4);stroke-width:1.5}
.dv4-rh .rh-sys{fill:none;stroke:var(--ink2);stroke-width:1.4;stroke-linecap:round;stroke-linejoin:round}
.dv4-rh .rh-col-todo{opacity:.45}
.dv4-rh .rh-col-run{fill:var(--ink1);font-weight:700}
.dv4-rh .rh-tag{display:none}.dv4-rh .rh-tag path{fill:var(--ink1)}.dv4-rh .rh-tag .rh-col{fill:var(--ink1)}
.dv-rhythm.rh-playing .rh-tag{display:inline}.dv-rhythm.rh-playing .rh-idle{display:none}
/* 右端的渐隐比别处窄一半：正在写的那一格离边 16px，字不能压在渐隐里 */
.dv-rhythm .dv-canvas[data-fade="r"]{-webkit-mask-image:linear-gradient(90deg,#000 calc(100% - 16px),transparent);mask-image:linear-gradient(90deg,#000 calc(100% - 16px),transparent)}
.dv-rhythm .rh-marks{position:absolute;left:0;top:0;pointer-events:none}
.dv-rhythm .rh-mk{position:absolute;color:var(--member);translate:-50% -50%}
.dv-rhythm .rh-mk .ns{color:inherit}.dv-rhythm .rh-mk .ns-mark{display:block}
@keyframes rhFlow{to{--at:1}}
/* 断线、切到后台标签页：停住；断线时颜色再降一档。减少动态效果：不动，光停在线的末端，带缺口的圈还在 */
:is([data-feed="stale"] .dv-rhythm,.dv-rhythm.rh-paused,.dv-rhythm.rh-playing) .rh-run-flow{animation-play-state:paused}
:is(.dv-rhythm.rh-paused,.dv-rhythm.rh-playing) .rh-mk .ns-beat{animation-play-state:paused}
.dv-rhythm.rh-playing :is(.rh-run-flow,.rh-mk){opacity:.36}
[data-feed="stale"] .dv-rhythm :is(.rh-run-flow,.rh-mk){opacity:.5}
@media (prefers-reduced-motion:reduce){.dv4-rh .rh-run-flow{animation:none;--at:.72}}
.dv-big em>i{font-style:normal}
/* 这一场停下的原因：记号 + 一句话 */
.rh-end{display:grid;grid-template-columns:14px minmax(0,1fr);gap:8px;margin:2px 0 4px;font-size:12px;line-height:1.5;color:var(--ink2);overflow-wrap:anywhere}
.rh-end .ns-mark{margin-top:2px}
.rh-end b{font-weight:600;color:var(--ink1)}
.dv4-rh .rh-conclusion.rh-done .rh-node{fill:var(--lit);stroke:var(--lit)}
.dv4-rh .rh-conclusion .rh-lab{font-weight:700}
.rh-events{margin:0 24px 24px;border-top:1px solid var(--hair);font:500 12.5px/1.55 var(--font);font-variant-numeric:tabular-nums;color:var(--ink2)}
.rh-events:empty{display:none}
.rh-events h3{margin:20px 0 12px;font:600 14px/1.5 var(--font);color:var(--ink1)}
.rh-events section{position:relative;display:grid;grid-template-columns:144px minmax(0,1fr);gap:16px;padding:8px 0 12px 22px}
.rh-events section:before{content:"";position:absolute;left:1px;top:17px;width:7px;height:7px;border:1.5px solid var(--ink2);box-sizing:border-box;border-radius:50%}
.rh-events section:not(:last-child):after{content:"";position:absolute;left:4px;top:28px;bottom:-13px;width:1px;background:var(--hair2)}
.rh-events b{font-weight:600;color:var(--ink1)}
.rh-events section>b{line-height:26px}
.rh-events .rh-read{display:flex;align-items:center;gap:12px;min-height:26px}
.rh-events .rh-read b{min-width:110px}
.rh-events .rh-details svg{color:var(--ink2)}
.rh-events .rh-read.active b,.rh-events .rh-read.active span{color:var(--ink1);font-weight:700}
.rh-events .rh-read.active svg{color:var(--member)}
.rh-events .rh-read em{margin-left:auto;font-style:normal;white-space:nowrap}
.rh-events .rh-read span,.rh-events .rh-read b{overflow-wrap:anywhere}
.rh-events svg{flex:none;vertical-align:middle}
.rh-events .rh-details{display:flex;flex-wrap:wrap;align-items:center;gap:4px 18px;min-height:26px}
.rh-events .rh-details span{display:inline-flex;gap:5px;align-items:center}
.rh-events .rh-details b{font-weight:600}
@container (max-width:700px){
  .rh-events{margin-inline:16px}
  .rh-events section{grid-template-columns:minmax(0,1fr);gap:2px;padding-bottom:6px}
  .rh-events .rh-read{gap:7px}
  .rh-events .rh-read b{min-width:0}
}
/* 总览统计：五列，窄主区按两列换行。 */
.ov4-h{align-items:center;min-height:32px}
.ov4-h .seg{margin-left:auto}
.ov4-iso{position:relative}
.ov4-iso svg{display:block;overflow:visible}
.ov4-iso .tw:hover polygon.top{filter:brightness(1.06)}
.ov4-isolab text{font-variant-numeric:tabular-nums}
.dv4-ramp{display:flex;align-items:center;gap:6px;font-size:11px;color:var(--ink3)}
.dv4-ramp i{width:11px;height:11px;border-radius:3px}
.dv4-isofoot{display:flex;align-items:center;justify-content:flex-end;gap:14px;margin-top:4px;min-height:16px}
.dv4-isofoot .dv-legend.dv4-lg{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:11px}
.ov4-clock{display:flex;flex-direction:column}
.ov4-clock [data-clock]{flex:1;display:grid;place-items:center;min-height:0}
.ov4-clock svg{display:block;overflow:visible}
/* 旅程图（单场辩论）：.jr 是尺寸容器——容器窄（手机）时第一列只放头像，名字和分歧说明收进读屏文字（.lg）和 title，
   界面上换成短的（.sh）；单元格里的字数和分歧记号是两个不折行的块，放不下就各占一行，不再拆开短语 */
.jr{container-type:inline-size}
.jr .sh{display:none}
.jr-lab img{width:22px;height:22px;margin:-3px 0;flex:none;object-fit:contain}
.jr-lab .dv4-crown{width:14px;height:11px;margin-left:-2px}
.jr-head .dv4-crown{width:13px;height:10px;vertical-align:-1px;margin:0 2px 0 4px}
.jr-m .st{margin-right:4px;vertical-align:-2px;fill:none;stroke:var(--ink2);stroke-width:1.5;stroke-linecap:round}
.jr-cm{display:flex;flex-wrap:wrap;align-items:center;gap:2px 8px}
.jr-cm>span{white-space:nowrap}
.jr-dis .jr-m>span{white-space:nowrap}
.jr-ev i,.jr-dbar i{min-width:2px}
.jr-dbar i{background:var(--s4)}.jr-dbar .d1{background:var(--ink2)}.jr-dbar .d2{background:color-mix(in srgb,var(--ink2) 55%,var(--s3))}.jr-dbar .d0{background:color-mix(in srgb,var(--ink2) 24%,var(--s3))}
.jr-ev i.g{box-shadow:inset 0 0 0 1px var(--ink3)}
.jr-ev i.g:last-child{border-radius:0 4px 4px 0}.jr-ev i.g:first-child{border-radius:4px 0 0 4px}.jr-ev i.g:only-child{border-radius:4px}
.jr-vr i{border-radius:3px}
.jr-box .dv4-lg{margin-top:2px}
@container (max-width:600px){
  .jr .jr-grid{grid-template-columns:28px repeat(var(--cols),minmax(0,1fr));gap:6px 8px}
  .jr .jr-c,.jr .jr-dis{padding:8px}
  .jr .jr-lab{justify-content:center}
  .jr .jr-lab .sh{font-size:15px;font-weight:700;line-height:1}
  .jr .lg{position:absolute!important;width:1px!important;height:1px!important;margin:-1px!important;padding:0!important;overflow:hidden!important;clip:rect(0 0 0 0)!important;clip-path:inset(50%)!important;white-space:nowrap!important;border:0!important}
  .jr .sh{display:inline}
}
`;
  function injectCSS() {
    if (document.getElementById('dv4-css')) return;
    const s = document.createElement('style'); s.id = 'dv4-css'; s.textContent = CSS;
    document.head.appendChild(s);
  }
  injectCSS();

  /* ═══════════════════ 流向（冲积图） ═══════════════════
     四层：发起的窗口 → 问了谁 → 话题 → 结果。每股带子按"问了谁"分色，颜色从头贯穿到尾。
     对齐规则（自检见 check）：节点高度 ＝ 流入带宽之和 ＝ 流出带宽之和；带子两端落在节点边缘；同一层间距一致。 */
  /* 流向的时间范围（7 天 / 30 天 / 全部）刷新后保留；底部时间刷选的任意一段不记 */
  const RANGE_KEY = 'council.flowRange';
  const rangeSaved = () => { try { const v = localStorage.getItem(RANGE_KEY); return v === '7' || v === '30' ? +v : 0; } catch (e) { return 0; } };
  const rangeSave = (k) => { try { localStorage.setItem(RANGE_KEY, k); } catch (e) {} };
  function flow(host, stats, opts) {
    let ST = stats, ALL = prepAll(ST), SP = span(ALL);
    host.innerHTML = ''; host.classList.add('dv-flow');
    const main = div('dv4-flow-main', host);
    const scroller = div('dv-scroll dv4-hfade', main);   // 手机上图比屏幕宽、要横着滚：两端按能滚的方向渐隐
    scroller.addEventListener('scroll', () => scrollFade(scroller), { passive: true });
    const svg = d3.select(scroller).append('svg').attr('class', 'dv-svg dv4-flow').attr('role', 'group');
    const gHead = svg.append('g').attr('class', 'dv4-heads');
    const gLinks = svg.append('g').attr('class', 'dv-links');
    const gNodes = svg.append('g').attr('class', 'dv-nodes');
    const gLeads = svg.append('g').attr('class', 'dv4-leads');
    const gLabs = svg.append('g').attr('class', 'dv4-labs');
    const canvas = document.createElement('canvas'); canvas.className = 'dv-particles'; scroller.appendChild(canvas);
    const putMarks = markLayer(scroller);
    const emptyBox = div('dv4-emptyhost', main);
    const brushBox = div('dv-brush dv4-brush', host);
    const tip = makeTip(host), clock = liveClock(opts, () => {}, () => draw(true));
    let stamped = null;        // 已经标过状态的那一份记录
    let sel = null;            // 时间筛选 [起, 止)，按天对齐；null＝全部
    let pin = null, hoverSet = null, model = null, raf = 0, liveRaf = 0, nSel = ALL.length, BR = null, alive = true;
    const MINW = matchMedia('(max-width:760px)').matches ? 640 : 680;

    /* —— 头部：时间范围（7 天｜30 天｜全部）；任意一段由底部时间刷来选，那时三个都不按下 —— */
    let range = String(rangeSaved() || 'all');
    const presetOf = () => range;
    const lastDays = (n) => [d3.max([SP.d0, d3.timeDay.offset(SP.d1, -n)]), SP.d1];
    if (range !== 'all') sel = lastDays(+range);
    const tools = toolsCtl(opts, () => rangeSeg(presetOf()), (e) => {
      const b = e.target.closest('[data-r]'); if (!b) return;
      const k = b.dataset.r; if (k === presetOf()) return;
      setSel(k === 'all' ? null : lastDays(+k), k);
    });
    function setSel(s, kind = s ? 'custom' : 'all') {
      if (kind === 'custom' && s[0] <= SP.d0 && s[1] >= SP.d1) { kind = 'all'; s = null; }
      range = kind; sel = s; pin = null; hoverSet = null;
      rangeSave(range);
      if (liveRaf) { cancelAnimationFrame(liveRaf); liveRaf = 0; }   // 拖动时排下的那一次重画不要了：它会让这次过渡一下跳到终点
      draw(true); tools.refresh(); brushSync(true);
    }
    const filtered = () => (sel ? ALL.filter((r) => r.t && r.t >= sel[0] && r.t < sel[1]) : ALL);

    /* —— 数据 → 四层节点与股 —— */
    function build(recs, Hd) {
      const order1 = clsKeys(recs);
      const room = Math.max(160, Hd - 60);
      const KP = clamp(Math.floor(room / 34), 4, 14), KT = clamp(Math.floor(room / 30), 4, 16);
      const projN = d3.rollup(recs, (v) => v.length, (r) => (r.proj ? r.proj.key : '·'));
      const topicN = d3.rollup(recs.filter((r) => r.topic), (v) => v.length, (r) => r.topic.key);
      const topKeys = (m, K) => { const s = [...m].sort((a, b) => b[1] - a[1]); return new Set(s.slice(0, s.length > K ? K - 1 : K).map((x) => x[0])); };
      const projTop = topKeys(projN, KP), topicTop = topKeys(topicN, KT);
      const restP = projN.size - projTop.size, restT = topicN.size - topicTop.size;
      const nodes = new Map();
      const node = (stage, key, label, sub) => { let x = nodes.get(key); if (!x) nodes.set(key, (x = { key, stage, label, sub, recs: [], value: 0, ins: [], outs: [] })); return x; };
      for (const r of recs) {
        const pk = r.proj ? r.proj.key : '·';
        const p = projTop.has(pk) ? node(0, 'p:' + pk, r.proj ? r.proj.title : t('dv.unknownWin'), r.proj ? r.proj.app : '') : node(0, 'p:~', tn('dv.flow.moreWins', restP), '');
        const ck = r.cls === 'debate' ? 'debate:' + r.np : r.cls;
        const c = node(1, 'c:' + ck, clsName(r.cls, r.np), '');
        c.cls = r.cls;
        const tk = r.topic ? (topicTop.has(r.topic.key) ? r.topic.key : '~') : '-';
        const tp = node(2, 't:' + tk, tk === '~' ? tn('dv.flow.moreTopics', restT) : tk === '-' ? t('dv.flow.noTopic') : r.topic.name, '');
        if (tk !== '~' && tk !== '-') tp.topicKey = r.topic.key;
        if (projTop.has(pk) && r.proj && isWin(pk)) p.projKey = r.proj.key;
        const o = node(3, 'o:' + (RESULT[r.sk] || 'unk'), '', '');
        const path = [p, c, tp, o];
        for (const x of path) { x.recs.push(r); x.value++; }
        r._path = path; r._ck = ck;
      }
      for (const x of nodes.values()) if (x.stage === 3) nameResult(x);
      const ci = (ck) => { const i = order1.indexOf(ck); return i < 0 ? 999 : i; };
      const bary = (x) => (x._b != null ? x._b : (x._b = d3.mean(x.recs, (r) => ci(r._ck))));
      const tail = (x) => (/:~$/.test(x.key) ? 1 : /:[-·]$/.test(x.key) ? 2 : 0);
      const stages = [0, 1, 2, 3].map((s) => [...nodes.values()].filter((x) => x.stage === s));
      // 窗口和话题按"主要问了谁"排（重心排序），交叉最少；同一组里多的在上；"其他"放最后
      stages[0].sort((a, b) => tail(a) - tail(b) || bary(a) - bary(b) || b.value - a.value);
      stages[1].sort((a, b) => ci(a.key.slice(2)) - ci(b.key.slice(2)));
      stages[2].sort((a, b) => tail(a) - tail(b) || bary(a) - bary(b) || b.value - a.value);
      const oo = ['o:ok', 'o:err', 'o:run', 'o:stop', 'o:halt', 'o:unk', 'o:none'];
      stages[3].sort((a, b) => oo.indexOf(a.key) - oo.indexOf(b.key));
      const links = new Map();
      for (const r of recs) for (let i = 0; i < 3; i++) {
        const a = r._path[i], b = r._path[i + 1], k = a.key + '>' + b.key + '>' + r._ck;
        let l = links.get(k);
        if (!l) { links.set(k, (l = { key: k, a, b, ck: r._ck, cls: r.cls, value: 0, recs: [] })); a.outs.push(l); b.ins.push(l); }
        l.value++; l.recs.push(r);
      }
      return { stages, links: [...links.values()], n: recs.length, nh: recs.filter((r) => r.ho).length, order1, wins: [...projN.keys()].filter(isWin).length };
    }
    /** 是不是一个真的窗口：没写窗口的记录（·）和只交出去过的话题（from:谁）不算 */
    const isWin = (k) => k !== '·' && !String(k).startsWith('from:');
    /** 结果这一列：「进行中」也收正在启动、排队、已交出的（只有一种时就写那一种），中断和停止各算各的，不再混成「其他状态」 */
    const RESULT = { done: 'ok', 'guest.returned': 'ok', error: 'err', running: 'run', starting: 'run', queued: 'run', 'guest.out': 'run', interrupted: 'stop', stopped: 'halt', unknown: 'unk', 'guest.late': 'none', 'guest.failed': 'none' };
    function nameResult(x) {
      const has = STATE_ORDER.filter((k) => x.recs.some((r) => r.sk === k)), k = x.key.slice(2);
      x.st = k === 'ok' ? 'done' : k === 'err' ? 'fail' : STATE_MARK[has[0]];
      x.label = k === 'none' ? t('dv.flow.res.none') : word(k === 'ok' ? 'done' : k === 'err' ? 'error' : has.length > 1 ? 'running' : has[0]);
      x.sub = has.length > 1 ? stateItems(x.recs).map(([, name, n]) => name + ' ' + n).join(' · ') : '';
    }
    /** 第二层的顺序：成员（成员表顺序）→ 辩论（按方数）→ 其他 */
    function clsKeys(recs) {
      const ids = memberOrder(recs.map((r) => r.cls));
      const nps = [...new Set(recs.filter((r) => r.cls === 'debate').map((r) => r.np))].sort((a, b) => a - b);
      return [...ids, ...nps.map((n) => 'debate:' + n), 'other'];
    }
    function layout(m, Wd, Hd) {
      const padT = 30, padB = 8;
      const labW = (x, w8) => textW(clip(x.label, 24), 12, w8) + textW(' ' + num(x.value), 11) + 4;
      const L = clamp((d3.max(m.stages[0], (x) => labW(x, 500)) || 60) + 24, 96, Math.min(250, Wd * 0.25));
      const R = clamp((d3.max(m.stages[3], (x) => labW(x, 600)) || 50) + 26 + MARK_W, 84, 188);
      const nodeW = 6, colX = (i) => L + i * (Wd - L - R) / 3;
      const avail = Hd - padT - padB, maxCount = d3.max(m.stages, (s) => s.length) || 1;
      const gap = clamp(avail * 0.24 / Math.max(1, maxCount - 1), 2, 12);
      const k = m.n ? d3.min(m.stages, (s) => (avail - gap * (s.length - 1)) / m.n) : 0;
      for (const [i, s] of m.stages.entries()) {
        let y = padT + (avail - (m.n * k + gap * (s.length - 1))) / 2;
        for (const x of s) { x.x0 = colX(i) - nodeW / 2; x.x1 = x.x0 + nodeW; x.y0 = y; x.h = x.value * k; x.y1 = y + x.h; y = x.y1 + gap; }
      }
      const oi = (l) => m.order1.indexOf(l.ck);
      for (const s of m.stages) for (const x of s) {
        x.outs.sort((p, q) => p.b.y0 - q.b.y0 || oi(p) - oi(q));
        let y = x.y0; for (const l of x.outs) { l.w = l.value * k; l.sy = y; y += l.w; }
        x.ins.sort((p, q) => p.a.y0 - q.a.y0 || oi(p) - oi(q));
        y = x.y0; for (const l of x.ins) { l.ty = y; y += l.value * k; }
      }
      Object.assign(m, { k, L, R, colX, nodeW, padT, gap, W: Wd, H: Hd });
    }
    /** 对齐自检：每股带子的起止都在对应节点里（误差 < 0.5px），节点高 ＝ 进出带宽之和 */
    function check(m) {
      let bad = 0; const e = 0.5;
      for (const l of m.links) {
        if (l.sy < l.a.y0 - e || l.sy + l.w > l.a.y1 + e) bad++;
        if (l.ty < l.b.y0 - e || l.ty + l.w > l.b.y1 + e) bad++;
      }
      for (const s of m.stages) for (const x of s) {
        if (x.outs.length && Math.abs(d3.sum(x.outs, (l) => l.w) - x.h) > e) bad++;
        if (x.ins.length && Math.abs(d3.sum(x.ins, (l) => l.value * m.k) - x.h) > e) bad++;
      }
      for (const s of m.stages) for (let i = 1; i < s.length; i++) if (Math.abs(s[i].y0 - s[i - 1].y1 - m.gap) > e) bad++;
      host.dataset.align = bad ? 'fail:' + bad : 'ok';
      if (bad) console.warn('[数据视图] 流向对齐自检没通过：' + bad + ' 处');
      return bad;
    }
    const geom = (l) => ({ x0: l.a.x1, x1: l.b.x0, sy: l.sy, ty: l.ty, w: l.w });
    const ribbon = (g) => { const xm = (g.x0 + g.x1) / 2, a = r2(g.sy), b = r2(g.ty), w = Math.max(0, g.w); return `M${r2(g.x0)},${a}C${r2(xm)},${a} ${r2(xm)},${b} ${r2(g.x1)},${b}L${r2(g.x1)},${r2(g.ty + w)}C${r2(xm)},${r2(g.ty + w)} ${r2(xm)},${r2(g.sy + w)} ${r2(g.x0)},${r2(g.sy + w)}Z`; };
    const collapsed = (g) => Object.assign({}, g, { sy: g.sy + g.w / 2, ty: g.ty + g.w / 2, w: 0 });
    const labelOf = (x) => x.label;
    const MARK = 13, MARK_W = MARK + 4;   // 结果节点名字前的状态记号，和它占的宽
    const nodeFill = (x) => (x.stage === 1 ? colorOf(x.cls) : x.stage < 3 || x.key === 'o:ok' ? tok().ink1 : x.key === 'o:err' ? stat('critical') : `var(--st-${x.key === 'o:run' ? 'run' : 'stop'})`);
    const markAt = (x) => `translate(${r2(x.x1 + 9 + MARK / 2)},${r2(x.ly)})`;

    /* —— 画 —— */
    function draw(animate) {
      if (!alive) return;
      if (stamped !== ALL) { stamp(ALL, opts); stamped = ALL; }
      clock.set(ALL);
      const recs = filtered(); nSel = recs.length;
      const Wd = Math.max(MINW, scroller.clientWidth - 20), Hd = Math.max(320, scroller.clientHeight);
      const m = build(recs, Hd); layout(m, Wd, Hd); model = m;
      check(m);
      svg.attr('width', Wd).attr('height', Hd).attr('viewBox', `0 0 ${Wd} ${Hd}`);
      emptyBox.innerHTML = m.n ? '' : emptyHTML(t('dv.flow.emptyT'), t('dv.flow.emptyB'));
      svg.attr('aria-label', t('dv.flow.name'));
      describe(host, svg.node(), t('dv.flow.how') + ' ' + t('dv.marks.how'));
      const tk = tok(), dur = animate && !reduced() ? 720 : 0, ease = d3.easeCubicInOut;
      gHead.selectAll('text').data([0, 1, 2, 3]).join('text').attr('class', (i) => 'dv-col' + (isCJK(t('dv.flow.col' + i)) ? ' cjk' : '')).attr('x', (i) => m.colX(i)).attr('y', 15)
        .attr('text-anchor', 'middle').attr('fill', tk.ink3).text((i) => t('dv.flow.col' + i));
      // 股
      const op = THEME === 'obsidian' ? 0.55 : dark() ? 0.5 : THEME === 'glass' ? 0.4 : 0.44;   // 黑曜底更黑，带子略浓一点才和夜航一样亮
      const ls = gLinks.selectAll('path').data(m.links, (l) => l.key);
      const lx = ls.exit();
      if (dur) lx.classed('on', false).interrupt('geom').transition('geom').duration(dur * 0.55).ease(ease).attrTween('d', function () { const i = d3.interpolateObject(this.__g, collapsed(this.__g)); return (q) => ribbon((this.__g = i(q))); }).remove();
      else lx.remove();
      const le = ls.enter().append('path').each(function (l) { this.__g = collapsed(geom(l)); }).attr('d', function () { return ribbon(this.__g); });
      const lm = le.merge(ls).attr('fill', (l) => colorOf(l.cls)).attr('fill-opacity', op);
      if (dur) lm.interrupt('geom').transition('geom').duration(dur).ease(ease).attrTween('d', function (l) { const i = d3.interpolateObject(this.__g, geom(l)); return (q) => ribbon((this.__g = i(q))); });
      else lm.interrupt('geom').each(function (l) { this.__g = geom(l); }).attr('d', function () { return ribbon(this.__g); });
      const linkName = (l) => `${labelOf(l.a)} → ${labelOf(l.b)}`;
      const pickLink = (ev, l) => pinIt({ key: l.key, title: linkName(l), recs: l.recs }, ev.currentTarget);
      lm.call(graphButton, linkName, pickLink).on('pointerenter', (ev, l) => hoverOn(l.recs, ev, linkTip(l, m))).on('pointermove', (ev) => tip.move(ev)).on('pointerleave', hoverOff).on('click', pickLink);
      // 节点（直角细条：和带子的边缘严丝合缝）
      const all = m.stages.flat();
      const ns = gNodes.selectAll('g.nd').data(all, (x) => x.key);
      if (dur) ns.exit().interrupt('geom').transition('geom').duration(dur * 0.5).style('opacity', 0).remove(); else ns.exit().remove();
      const ne = ns.enter().append('g').attr('class', 'nd');
      ne.append('rect').attr('x', (x) => x.x0).attr('width', nodeW()).attr('y', (x) => x.y0 + x.h / 2).attr('height', 0);
      const nm = ne.merge(ns).interrupt('geom').style('opacity', null);   // 正在退场的又回来了：别让退场动画接着把它删掉
      nm.select('rect').attr('fill', nodeFill).attr('fill-opacity', (x) => (x.stage === 1 || x.key === 'o:err' || x.key === 'o:run' ? 1 : dark() ? 0.7 : 0.85));
      const nr = nm.select('rect');
      if (dur) nr.interrupt('geom').transition('geom').duration(dur).ease(ease).attr('x', (x) => x.x0).attr('width', m.nodeW).attr('y', (x) => x.y0).attr('height', (x) => x.h);
      else nr.interrupt('geom').attr('x', (x) => x.x0).attr('width', m.nodeW).attr('y', (x) => x.y0).attr('height', (x) => x.h);
      const pickNode = (ev, x) => pinIt({ key: x.key, title: x.label, recs: x.recs, node: x }, nm.filter((n) => n.key === x.key).node());
      nm.call(graphButton, (x) => x.label, pickNode).on('pointerenter', (ev, x) => hoverOn(x.recs, ev, nodeTip(x, m))).on('pointermove', (ev) => tip.move(ev)).on('pointerleave', hoverOff).on('click', pickNode);
      // 标签：名字 + 次数；同一层互相让开，至少隔 15px；让开太远就画一条细引线
      for (const s of m.stages) {
        let prev = -1e9; for (const x of s) { x.ly = Math.max(x.y0 + x.h / 2, prev + 15); prev = x.ly; }
        const over = s.length ? s[s.length - 1].ly - (Hd - 7) : 0;
        if (over > 0) { prev = 1e9; for (let i = s.length - 1; i >= 0; i--) { s[i].ly = Math.min(s[i].ly - over, prev - 15); prev = s[i].ly; } }
      }
      const labX = (x) => (x.stage === 0 ? x.x0 - 9 : x.x1 + 9 + (x.stage === 3 ? MARK_W : 0));
      const room = (x) => (x.stage === 0 ? m.L - 26 : x.stage === 3 ? m.R - 22 - MARK_W : (m.colX(1) - m.colX(0)) * 0.6);
      // 结果节点的状态记号：画在节点里，跟着节点一起变淡；在跑的那个会动，另叠一个
      const live = m.stages[3].find((x) => x.st === 'run');
      const mk = nm.classed('run', (x) => x === live).selectAll('g.mk').data((x) => (x.stage === 3 ? [x] : []));
      const mm = mk.enter().append('g').attr('class', 'mk').attr('transform', markAt).merge(mk).html((x) => '<rect x="-9" y="-8" width="20" height="16" fill="transparent"/>' + (x === live ? '' : glyphHTML(x.st, 6.4 * MARK / 16)));
      if (dur) mm.interrupt('geom').transition('geom').duration(dur).ease(ease).attr('transform', markAt); else mm.interrupt('geom').attr('transform', markAt);
      putMarks(live ? [{ key: 'run', x: live.x1 + 9 + MARK / 2, y: live.ly, size: MARK, col: 'var(--st-run)' }] : []);
      const lab = gLabs.selectAll('text.lb').data(all, (x) => x.key);
      lab.exit().remove();
      const lbe = lab.enter().append('text').attr('class', 'lb').attr('dy', '0.35em').attr('x', labX).attr('y', (x) => x.ly).style('opacity', 0);
      const lbm = lbe.merge(lab).attr('text-anchor', (x) => (x.stage === 0 ? 'end' : 'start')).style('stroke', tk.s1);
      lbm.each(function (x) {
        const cnt = num(x.value), cw = textW(' ' + cnt, 11), name = fitText(x.label, Math.max(30, room(x) - cw), 12, x.stage === 3 ? 600 : 500);
        const el = d3.select(this); el.selectAll('tspan').remove();
        el.append('tspan').attr('class', 'n').attr('fill', tk.ink1).attr('font-weight', x.stage === 3 || x.stage === 1 ? 600 : 500).text(name);
        el.append('tspan').attr('class', 'c').attr('fill', tk.ink2).attr('dx', 5).text(cnt);   // 计数常压在流带上：用二级字，深色主题下也读得清
      });
      lbm.on('pointerenter', (ev, x) => hoverOn(x.recs, ev, nodeTip(x, m))).on('pointermove', (ev) => tip.move(ev)).on('pointerleave', hoverOff)
        .on('click', pickNode);
      // 到位后把透明度还给样式表：留着行内的 1，指着别处时文字和引线就淡不下去
      if (dur) lbm.interrupt('geom').transition('geom').duration(dur).ease(ease).attr('x', labX).attr('y', (x) => x.ly).style('opacity', 1).on('end', function () { this.style.opacity = ''; });
      else lbm.interrupt('geom').attr('x', labX).attr('y', (x) => x.ly).style('opacity', null);
      const leads = all.filter((x) => Math.abs(x.ly - (x.y0 + x.h / 2)) > 3);
      const ld = gLeads.selectAll('path').data(leads, (x) => x.key).join('path').attr('stroke', tk.ink3).interrupt()
        .attr('d', (x) => { const yc = x.y0 + x.h / 2, a = x.stage === 0 ? x.x0 - 2 : x.x1 + 2, b = x.stage === 0 ? x.x0 - 7 : x.x1 + 7; return `M${a},${r2(yc)}L${b},${r2(x.ly)}`; })
        .style('opacity', dur ? 0 : null);
      if (dur) ld.transition().delay(dur).duration(200).style('opacity', 1).on('end', function () { this.style.opacity = ''; });
      if (pin) refreshPin(m);
      else { applyFocus(hoverSet); inspectDefault(); }
      startParticles();
      scrollFade(scroller);
    }
    const nodeW = () => (model ? model.nodeW : 6);
    /* —— 提示 —— */
    function mixRows(recs) {
      const by = d3.rollups(recs, (v) => v.length, (r) => (r.cls === 'debate' ? 'debate:' + r.np : r.cls));
      const order = clsKeys(recs);
      return by.sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0])).map(([k, n]) => { const isD = k.startsWith('debate:'); return [colorOf(isD ? 'debate' : k), clsName(isD ? 'debate' : k, isD ? +k.split(':')[1] : 0), num(n)]; });
    }
    /** 图例（检查器）：辩论不分双方 / 三方，合成一项"辩论 N"（同一种颜色只写一种口径，和星图、时间线一致）；拆分写在这一项的 title 里，提示框里仍分开写 */
    function legendRows(recs) {
      const by = d3.rollups(recs, (v) => v.length, (r) => (r.cls === 'debate' ? 'debate:' + r.np : r.cls)), order = clsKeys(recs), out = [];
      let deb = null;
      for (const [k, n] of by.sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]))) {
        if (!k.startsWith('debate:')) { out.push([cssColor(k), clsName(k), n]); continue; }
        if (!deb) { deb = [cssColor('debate'), t('dv.debate'), 0, null, []]; out.push(deb); }
        deb[2] += n; deb[4].push(`${clsName('debate', +k.split(':')[1])} ${num(n)}`);
      }
      return out.map(([c, name, n, sh, parts]) => [c, name, num(n), sh, parts && parts.length > 1 ? parts.join(' · ') : '']);
    }
    function nodeTip(x, m) {
      const err = x.recs.filter((r) => r.bad).length;
      return tipHTML({ title: x.label, value: `${countHTML(x.recs)} · ${esc(t('dv.share', { p: num(x.value / Math.max(1, m.n) * 100, { maximumFractionDigits: 1 }) }))}`, sub: x.sub || '', rows: x.stage === 1 ? null : mixRows(x.recs), warn: err && x.key !== 'o:err' ? tn('dv.nErr', err) : '' });
    }
    function linkTip(l, m) {
      return tipHTML({ title: `${l.a.label} → ${l.b.label}`, value: countHTML(l.recs), rows: [[colorOf(l.cls), clsName(l.cls, l.recs[0].np), esc(t('dv.share', { p: num(l.value / Math.max(1, m.n) * 100, { maximumFractionDigits: 1 }) }))]] });
    }
    /* —— 高亮 —— */
    function applyFocus(recs) {
      const set = recs ? new Set(recs.map((r) => r.i)) : null; hoverSet = recs;
      svg.classed('focusing', !!set);
      if (!set) { gLinks.selectAll('path.on').classed('on', false); gNodes.selectAll('g.nd.on').classed('on', false); gLabs.selectAll('text.on').classed('on', false); return; }
      gLinks.selectAll('path').classed('on', (l) => l.recs.some((r) => set.has(r.i)));
      gNodes.selectAll('g.nd').classed('on', (x) => x.recs.some((r) => set.has(r.i)));
      gLabs.selectAll('text.lb').classed('on', (x) => x.recs.some((r) => set.has(r.i)));
      kickParticles();
    }
    function hoverOn(recs, ev, html) { applyFocus(recs); tip.show(html, ev); }
    function hoverOff() { tip.hide(); applyFocus(pin ? pin.recs : null); }
    function refreshPin(m) {
      const item = (pin.node ? m.stages.flat() : m.links).find((x) => x.key === pin.key);
      if (!item) { pin = null; applyFocus(null); inspectDefault(); return; }
      const title = pin.node ? item.label : labelOf(item.a) + ' → ' + labelOf(item.b);
      pinIt({ key:item.key, recs:item.recs, node:pin.node && item, title }, pin.opener, true);
    }
    function pinIt(x, opener, refresh = false) {
      pin = !refresh && pin?.key === x.key ? null : { ...x, opener };
      applyFocus(pin ? pin.recs : null);
      if (!pin) { inspectDefault(); return; }
      const recs = pin.recs.slice().sort((a, b) => (b.t || 0) - (a.t || 0));
      const err = recs.filter((r) => r.bad).length, secs = d3.sum(recs, (r) => r.sec || 0), ho = recs.filter((r) => r.ho).length, n = recs.length - ho;
      let extra = '';
      if (pin.node && pin.node.topicKey) extra = `<button class="insp-open" type="button" data-topic="${esc(pin.node.topicKey)}">${esc(t('dv.openTopic'))} →</button>`;
      if (pin.node && pin.node.projKey) extra = `<button class="insp-open" type="button" data-proj="${esc(pin.node.projKey)}">${esc(t('dv.openWin'))} →</button>`;
      opts.inspect(inspBlock(t('dv.selected'), `<div class="dv-sel"><b>${esc(pin.title)}</b>${bigHTML([...(n || !ho ? [[num(n), tn('dv.unit.councils', n)]] : []), ...(ho ? [[num(ho), tn('dv.unit.handoffs', ho)]] : []), [esc(fmtDur(secs)), t('dv.total')], ...(n || !ho ? [[num(err), tn('dv.unit.errors', err)]] : [])])}
        ${legendHTML(legendRows(recs))}${extra}<button class="dv-clear" type="button">${esc(t('dv.unpin'))}</button></div>`)
        + inspBlock(t('dv.recent'), recs.slice(0, 12).map((r) => recRow(r, opts)).join('')), opener, refresh);
    }
    function inspectDefault() {
      if (pin || !model) return;
      const m = model, errN = (m.stages[3].find((x) => x.key === 'o:err') || {}).value || 0;
      opts.inspect(inspBlock(t('dv.legend.who'), legendHTML(legendRows(filtered())))
        + inspBlock(sel ? t('dv.flow.inRange') : t('dv.flow.inAll'), (sel ? `<div class="dv4-range">${esc(rangeText(sel))}</div>` : '') + bigHTML([[num(m.n - m.nh), tn('dv.unit.councils', m.n - m.nh)], [num(m.wins), tn('dv.unit.windows', m.wins)], [num(errN), tn('dv.unit.errors', errN)]])));
    }

    /* —— 底部时间刷：每天一根小柱；拖动选一段，点柱子选那一天，双击回到全部（这些说明在 aria-label 里，界面上不写） ——
       指着时间刷：提示框写出指着的那一天和次数；指着把手不弹提示框（日期胶囊已经写着日期），把对应的日期胶囊反白。 */
    function drawBrush() {
      brushBox.innerHTML = '';
      const Wb = brushBox.clientWidth || 800, Hb = 70, top = 22, base = 50, padX = 14;
      const days = d3.timeDays(SP.d0, SP.d1);
      const x = d3.scaleTime().domain([SP.d0, SP.d1]).range([padX, Wb - padX]);
      const byDay = d3.group(ALL, (r) => r.day), cnt = new Map([...byDay].map(([k, v]) => [k, v.length])), max = d3.max(cnt.values()) || 1;
      const tk = tok();
      const s = d3.select(brushBox).append('svg').attr('class', 'dv4-br').attr('width', Wb).attr('height', Hb).attr('role', 'group').attr('aria-label', t('dv.flow.brushHint'));
      const step = days.length > 1 ? x(days[1]) - x(days[0]) : Wb - 2 * padX;
      const bw = Math.max(1, Math.min(18, step - Math.max(1, step * 0.22)));
      const hOf = (d) => { const n = cnt.get(dayKey(d)) || 0; return n ? Math.max(2, Math.sqrt(n / max) * (base - top - 2)) : 0; };
      const bars = s.append('g').attr('class', 'bars').selectAll('rect').data(days).join('rect')
        .attr('x', (d) => x(d) + (step - bw) / 2).attr('width', bw).attr('y', (d) => base - hOf(d)).attr('height', hOf).attr('rx', Math.min(2, bw / 2));
      s.append('line').attr('class', 'edge').attr('x1', padX).attr('x2', Wb - padX).attr('y1', base + 0.5).attr('y2', base + 0.5).attr('stroke', tk.hair2);
      // 轴：每周一一个日期，一周太窄时不写；月份换了写月份，和前一个字撞上时留月份，写不下时隔 2、3、6 个月写一个（从一月数起）
      const ax = s.append('g').attr('class', 'ax');
      const every = step >= 30 ? 1 : step * 7 >= 18 ? 7 : 0, nth = [1, 2, 3, 6].find((n) => n * 30 * step >= 34) || 12;
      let lastMo = -1, lastX = -1e9, last = null;
      days.forEach((d) => {
        const mo = d.getMonth(), xx = x(d);
        if (mo !== lastMo) { lastMo = mo; if (mo % nth) return; if (xx < lastX + 3) last.remove(); last = ax.append('text').attr('class', 'mo').attr('x', xx + 1).attr('y', Hb - 4).attr('fill', tk.ink2).text(dMonth(d)); lastX = xx + textW(dMonth(d), 10, 650) + 6; return; }
        if ((every === 1 || (every && d.getDay() === 1)) && xx + step / 2 - 8 > lastX) { last = ax.append('text').attr('x', xx + step / 2).attr('y', Hb - 4).attr('text-anchor', 'middle').attr('fill', tk.ink3).text(d.getDate()); lastX = xx + step / 2 + 8; }
      });
      const brush = d3.brushX().extent([[padX, top - 6], [Wb - padX, base + 1]]).handleSize(16)
        .on('start brush', brushed).on('end', ended);
      const g = s.append('g').attr('class', 'dv-br').call(brush);
      g.select('.overlay').attr('rx', 6);
      g.select('.handle--w').attr('aria-label', t('dv.flow.brushStart'));   // 把手的名字给读屏（界面上靠日期胶囊和刻痕认）
      g.select('.handle--e').attr('aria-label', t('dv.flow.brushEnd'));
      // 把手：一根竖条，中间三道刻痕，一眼认得出能拖
      const mid = (top + base) / 2;
      const grips = g.selectAll('.dv4-grip').data(['w', 'e']).join('g').attr('class', 'dv4-grip').style('display', 'none');
      grips.append('rect').attr('x', -3.5).attr('y', mid - 13).attr('width', 7).attr('height', 26).attr('rx', 3.5);
      grips.append('path').attr('d', `M-1.6 ${mid - 3}h3.2M-1.6 ${mid}h3.2M-1.6 ${mid + 3}h3.2`);
      const labs = s.append('g').attr('class', 'dv4-brlab');
      g.on('dblclick', () => setSel(null));
      s.on('pointermove.day', (ev) => {
        if (ev.buttons) { tip.hide(); return; }
        const [px] = d3.pointer(ev, s.node());
        let hot = -1;
        if (sel) { const ex = [x(sel[0]), x(sel[1])]; hot = Math.abs(px - ex[0]) <= 8 ? 0 : Math.abs(px - ex[1]) <= 8 ? 1 : -1; }
        hotPill(hot);
        if (hot >= 0) { tip.hide(); return; }   // 指着把手：日期胶囊反白就够了，不再弹一个压住胶囊的提示框
        const d = d3.timeDay.floor(x.invert(px));
        if (d < SP.d0 || d >= SP.d1) { tip.hide(); return; }
        tip.show(tipHTML({ title: `${dMD(d)} ${dWk(d)}`, value: countHTML(byDay.get(dayKey(d)) || []) }), ev);
      }).on('pointerleave.day', () => { tip.hide(); hotPill(-1); });
      BR = { s, x, brush, g, grips, labs, bars, base, top, Wb, padX };
      brushSync(false);
    }
    let syncing = false;
    function brushSync(animate) {
      if (!BR) return;
      const px = sel ? [BR.x(sel[0]), BR.x(sel[1])] : null;
      syncing = true;
      if (animate && !reduced()) BR.g.transition().duration(260).ease(d3.easeCubicOut).call(BR.brush.move, px).on('end interrupt', () => { syncing = false; });   // 对齐到一半就被拖走：也要放开，否则时间刷再也不听使唤
      else { BR.g.call(BR.brush.move, px); syncing = false; }
      paintBrush(px, sel);
    }
    /** 选中范围里的柱子加深；两个把手上方各写一个日期（挨得太近就合成一个） */
    function paintBrush(px, s) {
      BR.bars.attr('fill', (d) => (s ? (d >= s[0] && d < s[1] ? Pal().seq(0.82) : Pal().seq(0.3)) : Pal().seq(0.6)));
      const narrow = px && px[1] - px[0] < 30;
      BR.grips.style('display', px ? null : 'none').attr('transform', (d, i) => (px ? `translate(${r2(px[i] + (narrow ? (i ? 3 : -3) : 0))},0) scale(${narrow ? 0.72 : 1},1)` : null));
      BR.labs.selectAll('*').remove();
      if (!px || !s) return;
      const a = dMD(s[0]), b = dMD(d3.timeDay.offset(s[1], -1));
      const put = (txt, cx, ends) => {   // ends：这个胶囊写的是哪个把手的日期（0 起点 / 1 终点；合成一个时两个都是）
        const w = textW(txt, 11, 600) + 14, x0 = clamp(cx - w / 2, 0, BR.Wb - w);
        const g = BR.labs.append('g').attr('class', 'pill').attr('data-ends', ends).attr('transform', `translate(${r2(x0)},2)`);
        g.append('rect').attr('width', w).attr('height', 17).attr('rx', 8.5);
        g.append('text').attr('x', w / 2).attr('y', 12.2).attr('text-anchor', 'middle').text(txt);
      };
      const wa = textW(a, 11, 600) + 14, wb = textW(b, 11, 600) + 14;
      if (a === b) put(a, (px[0] + px[1]) / 2, '01');
      else if (px[1] - px[0] < (wa + wb) / 2 + 8) put(`${a} – ${b}`, (px[0] + px[1]) / 2, '01');
      else { put(a, px[0], '0'); put(b, px[1], '1'); }
      hotPill(-1);
    }
    /** 指着把手时把它的日期胶囊反白（墨色底、底色字）；i = -1 时都恢复成淡底 */
    function hotPill(i) {
      if (!BR) return;
      const tk = tok();
      BR.labs.selectAll('g.pill').each(function () {
        const on = i >= 0 && this.dataset.ends.includes(String(i)), g = d3.select(this);
        g.select('rect').attr('fill', on ? tk.ink1 : tk.accent).attr('fill-opacity', on ? 1 : 0.14);
        g.select('text').attr('fill', on ? tk.s1 : tk.ink1);
      });
    }
    const snap = (px) => { let a = d3.min([d3.timeDay.round(BR.x.invert(px[0])), d3.timeDay.offset(SP.d1, -1)]), b = d3.timeDay.round(BR.x.invert(px[1])); if (+b <= +a) b = d3.timeDay.offset(a, 1); return [d3.max([a, SP.d0]), d3.min([b, SP.d1])]; };   // 起点最多到最后一天：在它的右半边拖一小段，选中的也是这一天
    function brushed(ev) {
      if (!ev.sourceEvent || syncing) { if (BR && ev.selection) BR.grips.style('display', null).attr('transform', (d, i) => `translate(${r2(ev.selection[i])},0)`); return; }
      if (!ev.selection || ev.selection[1] - ev.selection[0] < 2) return;
      const s = snap(ev.selection);
      paintBrush(ev.selection, s);
      if (sel && +s[0] === +sel[0] && +s[1] === +sel[1]) return;
      sel = s; range = 'custom'; pin = null; hoverSet = null;
      // 拖动时跟着画（每帧最多一次，不做过渡），松手时再平滑对齐到整天
      if (!liveRaf) liveRaf = requestAnimationFrame(() => { liveRaf = 0; draw(false); tools.refresh(); });
    }
    function ended(ev) {
      if (!ev.sourceEvent || syncing) return;
      if (!ev.selection) {   // 只是点了一下：选点到的那一天
        const [px] = d3.pointer(ev.sourceEvent, BR.s.node());
        const d = d3.timeDay.floor(BR.x.invert(px));
        if (d >= SP.d0 && d < SP.d1) setSel([d, d3.timeDay.offset(d, 1)]); else setSel(null);
        return;
      }
      setSel(snap(ev.selection));
    }

    /* —— 流动的微光：只在指着（或固定住）某些带子时，沿着这些带子从左往右走；平时不画，静态截图里也没有"灰尘" —— */
    let PT = null;
    function startParticles() {
      cancelAnimationFrame(raf); raf = 0; PT = null;
      const w = +svg.attr('width'), h = +svg.attr('height'), dpr = sizeCanvas(canvas, w, h), ctx = canvas.getContext('2d');
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);
      if (reduced() || !model) return;
      const parts = [];
      for (const l of model.links) { if (l.w < 1.6) continue; const n = Math.min(8, Math.ceil(l.value / 7)); for (let i = 0; i < n; i++) parts.push({ l, t: Math.random(), v: 0.045 + Math.random() * 0.05, o: 0.15 + Math.random() * 0.7 }); }
      PT = { ctx, w, h, dpr, parts };
      kickParticles();
    }
    function kickParticles() { if (!raf && PT && hoverSet && alive) { PT.last = performance.now(); raf = requestAnimationFrame(stepParticles); } }
    function stepParticles(now) {
      raf = 0;
      if (!alive || !host.isConnected || !PT) return;
      const { ctx, w, h, dpr, parts } = PT, dt = Math.min(0.05, (now - PT.last) / 1000); PT.last = now;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);
      if (!hoverSet) return;   // 不指了：清掉、停下
      if (!document.hidden) {
        const els = new Map(); gLinks.selectAll('path.on').each(function (l) { els.set(l.key, this); });
        ctx.globalCompositeOperation = dark() ? 'lighter' : 'source-over';
        for (const q of parts) {
          q.t += q.v * dt; if (q.t > 1) q.t -= 1;
          const el = els.get(q.l.key), g = el && el.__g; if (!g || g.w < 1) continue;
          const tt = q.t, u = 1 - tt, xm = (g.x0 + g.x1) / 2;
          const bx = u * u * u * g.x0 + 3 * u * u * tt * xm + 3 * u * tt * tt * xm + tt * tt * tt * g.x1;
          const by = u * u * u * g.sy + 3 * u * u * tt * g.sy + 3 * u * tt * tt * g.ty + tt * tt * tt * g.ty;
          ctx.fillStyle = `rgba(255,255,255,${r2(Math.sin(tt * Math.PI) * (dark() ? 0.75 : 0.9))})`;
          ctx.beginPath(); ctx.arc(bx, by + g.w * q.o, 1.25, 0, Math.PI * 2); ctx.fill();
        }
      }
      raf = requestAnimationFrame(stepParticles);
    }

    const offInsp = inspClicks((e) => {
      const tp = e.target.closest('[data-topic]'); if (tp && opts.topic) { opts.topic(tp.dataset.topic); return; }
      const pj = e.target.closest('[data-proj]'); if (pj && opts.project) { opts.project(pj.dataset.proj); return; }
      if (e.target.closest('.dv-clear')) { pin = null; applyFocus(null); inspectDefault(); }
    });
    host.addEventListener('click', (e) => { const o = e.target.closest('[data-open]'); if (o && opts.open) opts.open(o.dataset.open); });
    let firstRO = true;
    const ro = new ResizeObserver(() => { if (firstRO) { firstRO = false; return; } clearTimeout(ro.t); ro.t = setTimeout(() => { drawBrush(); draw(false); }, 120); });
    ro.observe(host);
    drawBrush(); draw(true);
    return {
      destroy() { alive = false; clock.stop(); cancelAnimationFrame(raf); cancelAnimationFrame(liveRaf); ro.disconnect(); offInsp(); tools.destroy(); host.innerHTML = ''; host.classList.remove('dv-flow'); delete host.dataset.align; },
      update(st) { ST = st; ALL = prepAll(ST); SP = span(ALL);
        if (range === '7' || range === '30') sel = lastDays(+range);
        else if (sel) {
          sel = [d3.max([sel[0], SP.d0]), d3.min([sel[1], SP.d1])];
          if (+sel[1] <= +sel[0]) { sel = null; range = 'all'; }
        }
        drawBrush(); draw(true); tools.refresh(); },
      remodel() { ALL = prepAll(ST); },
      retheme() { tools.refresh(); drawBrush(); draw(false); },
      check() { return model ? check(model) : -1; },
      select(a, b) { setSel(a ? [d3.timeDay.floor(calendarDay(a)), d3.timeDay.offset(d3.timeDay.floor(calendarDay(b || a)), 1)] : null); },
    };
  }

  /* ═══════════════════ 星图（星系图集） ═══════════════════
     每个点＝一次会商：按向日葵序围着自己的话题长成一个小星团（越早越靠里，越新越靠外）；点是实心小圆，不描边。
     团的位置在后台算一次（Web Worker；不行就分帧算），按 stats.generated 缓存在本机；有新记录时暖启动，老的团不挪窝。
     三层：画布（每团一层主色光晕，浅底加淡色细边；暗底时点的柔光；指着一团时同窗口的细弧）→ 画布（弧上流动的微光）→ SVG（点、出错细环、名字）。
     名字：窗口只写名字（小号、字距拉开、--ink3，不填色不画边界）；话题名同屏最多 12 个（手机 5 个），其余指上去才出现；
     选了时间范围（7 天｜30 天）时，名字后的数字、哪些团和窗口有名字，都按范围里的次数算（和检查器同一个数）。 */
  const STAR_CACHE = 'council.dv.stars.v4', STAR_LAYOUT = 3;   // 改了团的大小或布局参数就把 STAR_LAYOUT 加一，旧缓存自动作废
  try { localStorage.removeItem('council.dv.stars.v3'); } catch (e) {}   // 旧版（水彩星图）的布局缓存，不再有用
  const readStarCache = () => { try { const c = JSON.parse(localStorage.getItem(STAR_CACHE) || 'null'); return c && c.v === STAR_LAYOUT ? c : null; } catch (e) { return null; } };
  function writeStarCache(gen, keys, pos) { try { const o = {}; keys.forEach((k, i) => { o[k] = pos[i]; }); localStorage.setItem(STAR_CACHE, JSON.stringify({ v: STAR_LAYOUT, gen, pos: o })); } catch (e) {} }
  let WORKER = null, WSEQ = 0;   // null＝还没建；false＝建不了，改在主线程分帧算
  function layoutAnchors(msg) {
    if (WORKER === null) { try { WORKER = new Worker(SELF); WORKER.addEventListener('error', () => { WORKER = false; }); } catch (e) { WORKER = false; } }
    if (!WORKER) return layoutSliced(msg);
    const w = WORKER, id = ++WSEQ;
    return new Promise((res) => {
      let done = false;
      const fin = (pos) => { if (done) return; done = true; w.removeEventListener('message', onMsg); w.removeEventListener('error', onErr); clearTimeout(to); res(pos); };
      const onMsg = (e) => { const d = e.data || {}; if (d.id !== id) return; if (d.error || !d.pos) layoutSliced(msg).then(fin); else fin(d.pos); };
      const onErr = () => { WORKER = false; layoutSliced(msg).then(fin); };
      const to = setTimeout(() => { WORKER = false; layoutSliced(msg).then(fin); }, 7000);
      w.addEventListener('message', onMsg); w.addEventListener('error', onErr);
      w.postMessage(Object.assign({ type: 'stars', id }, msg));
    });
  }
  /** 没有 Worker 时：每一片最多算 8ms，让出主线程，进入页面不卡 */
  function layoutSliced(msg) {
    const S = starsSim(d3, msg);
    return new Promise((res) => { let i = 0; (function slice() { const t0 = performance.now(); while (i < S.ticks && performance.now() - t0 < 8) { S.sim.tick(); i++; } if (i < S.ticks) setTimeout(slice, 0); else res(S.result()); })(); });
  }
  const SPRITES = new Map();
  /** 光点贴图（每种颜色、浓度一张，缓存）：中心浓，很快淡出（节奏轨道的脉冲、星图弧上的微光、暗底的点光都用它） */
  function glowSprite(col, a) {
    const k = 'g|' + col + '|' + a; let c = SPRITES.get(k); if (c) return c;
    c = document.createElement('canvas'); c.width = c.height = 64;
    const g = c.getContext('2d'), gr = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    gr.addColorStop(0, rgba(col, a)); gr.addColorStop(0.35, rgba(col, a * 0.45)); gr.addColorStop(1, rgba(col, 0));
    g.fillStyle = gr; g.fillRect(0, 0, 64, 64); SPRITES.set(k, c); return c;
  }
  /** 星团的晕：保留宽而柔和的色盘，靠近外缘再淡到透明 */
  function haloSprite(col) {
    const k = 'h|' + col; let c = SPRITES.get(k); if (c) return c;
    c = document.createElement('canvas'); c.width = c.height = 128;
    const g = c.getContext('2d'), gr = g.createRadialGradient(64, 64, 0, 64, 64, 64);
    [[0, 1], [0.55, 0.85], [0.8, 0.46], [1, 0]].forEach(([o, a]) => gr.addColorStop(o, rgba(col, a)));
    g.fillStyle = gr; g.fillRect(0, 0, 128, 128); SPRITES.set(k, c); return c;
  }

  function stars(host, stats, opts) {
    let ST = stats, ALL = stamp(prepAll(ST), opts), range = 'all', alive = true;
    host.innerHTML = ''; host.classList.add('dv-stars');
    const box = div('dv-canvas dv4-stage', host);
    const key = div('dv4-key', host);   // 图例在左下角（不再用面板旧的 .dv-key 横条样式）
    const cvField = document.createElement('canvas'); cvField.className = 'dv4-field'; box.appendChild(cvField);
    cvField.style.transition = 'opacity var(--dur-slow) var(--ease-standard)';
    const cvGlint = document.createElement('canvas'); cvGlint.className = 'dv4-glint'; box.appendChild(cvGlint);
    // role=group（不是 img）：读屏能进到里面；名字写在 aria-label，怎么读写在 aria-describedby
    const svg = d3.select(box).append('svg').attr('class', 'dv-svg dv4-stars').attr('role', 'group');
    const gWorld = svg.append('g');
    const gDots = gWorld.append('g').attr('class', 'dv-dots');
    const gMarks = svg.append('g').attr('class', 'ns-own');
    const gLab = svg.append('g').attr('class', 'dv4-labels');
    const gHi = svg.append('g').attr('class', 'dv4-hi');
    const putMarks = markLayer(box), tip = makeTip(host);
    const clock = liveClock(opts, () => { if (hoverD && tip.shown) tip.show(dotTip(hoverD)); }, () => build(false));
    clock.set(ALL);
    const loading = div('dv4-loading', box); loading.innerHTML = `<span class="dots3"><i></i><i></i><i></i></span>${esc(t('dv.stars.laying'))}`;
    let Lay = null, view = d3.zoomIdentity, BW = 0, BH = 0, KFIT = 1, userZoomed = false, lastK = 0;
    let focusA = null, hoverD = null, glintRaf = 0, paintRaf = 0, labT = 0, building = 0;
    const zoom = d3.zoom(), defaultFilter = zoom.filter();
    zoom.filter(ev => !!Lay?.dots.length && defaultFilter(ev)).scaleExtent([0.3, 12]).on('zoom', (ev) => { view = ev.transform; if (ev.sourceEvent) userZoomed = true; onZoom(); })
      .on('end', () => { clearTimeout(labT); labT = setTimeout(placeLabels, 110); });
    svg.call(zoom).on('dblclick.zoom', null).on('dblclick', () => fit(true));

    const tools = toolsCtl(opts, () => rangeSeg(range) + zoomBtns(t('dv.zoom.help'), !Lay?.dots.length), (e) => {
      const b = e.target.closest('[data-r]'); if (b) { if (b.dataset.r !== range) { range = b.dataset.r; tools.refresh(); applyRange(); } return; }
      const z = e.target.closest('[data-z]'); if (!z) return;
      if (z.dataset.z === 'fit') fit(true); else svg.transition().duration(420).ease(d3.easeCubicOut).call(zoom.scaleBy, z.dataset.z === 'in' ? 1.6 : 1 / 1.6);
    });
    let CUT = null;   // 时间范围的起点（"全部"时为 null）；换范围、数据更新时由 markVis 重算
    const inRange = (r) => !CUT || (r.t && r.t >= CUT);

    /** 图例（左下角一行）：只有回答方、辩论、出错、还没写完的几种状态；怎么读写在图例的 title 和图的说明里 */
    function renderKey() {
      const present = memberOrder(ALL.map((r) => r.cls)).filter((id) => ALL.some((r) => r.cls === id));
      const items = [...present.map((id) => [colorOf(id), Mem().name(id), null, 'dot'])];
      if (ALL.some((r) => isDebate(r.cls))) items.push([Pal().group(), t('dv.stars.k.debate'), null, 'dot']);
      if (ALL.some((r) => r.bad)) items.push([tok().ink4, word('error'), null, 'err']);
      items.push(...d3.groups(stateItems(ALL), (x) => x[3]).map(([sh, v]) => [null, v.map((x) => x[1]).join(' / '), null, sh]));   // 一个记号只占一项
      const how = [t('dv.stars.k.total', { n: num(ALL.filter((r) => !r.ho).length) }), t('dv.stars.k.size'), t('dv.stars.k.order'), t('dv.stars.k.arc')].join(' · ');
      key.innerHTML = `<div class="dv4-keyrow" title="${esc(how)}" aria-label="${esc(how)}">${items.map(([c, txt, , sh]) => `<span>${markHTML(c, sh)}${esc(txt)}</span>`).join('')}</div>`;
      svg.attr('aria-label', t('dv.stars.name'));
      describe(host, svg.node(), t('dv.stars.how') + ' ' + t('dv.marks.how'));
    }

    /* —— 模型：团（话题；没有话题的归到发起窗口）和点 —— */
    function model() {
      const anchors = new Map();
      for (const r of ALL) {
        const k = r.topic ? 'T:' + r.topic.key : 'P:' + (r.proj ? r.proj.key : '·');
        let a = anchors.get(k);
        if (!a) { anchors.set(k, (a = { key: k, loose: !r.topic, topic: r.topic, proj: r.proj, recs: [], pc: new Map() })); Object.defineProperty(a, 'label', { get() { return this.topic ? this.topic.name : this.proj ? this.proj.title : t('dv.unknownWin'); } }); }   // 没归话题的一团就写它的窗口
        a.recs.push(r); if (r.proj) a.pc.set(r.proj.key, (a.pc.get(r.proj.key) || 0) + 1);
      }
      const A = [...anchors.values()];
      // 点的半径（世界坐标）：按用时开方；适应窗口时屏幕上约 1.6–4.5px。点距多留 2.6，团里每颗都看得清
      const secs = ALL.map((r) => r.sec || 0).sort(d3.ascending), q95 = d3.quantile(secs, 0.95) || 60;
      const rs = d3.scaleSqrt().domain([0, q95]).range([2.2, 6]).clamp(true);
      for (const a of A) {
        a.recs.sort((x, y) => (x.t || 0) - (y.t || 0));
        let area = 0, R = 0; a.dots = [];
        a.recs.forEach((r, i) => {
          const rad = odd(r) ? 4.6 : rs(r.sec || 0), s = (odd(r) ? 7 : rad) * 2 + 2.6, ai = s * s * 0.92;   // 状态记号多留一点空，不碰到旁边的点
          const rho = i ? Math.sqrt((area + ai * 0.5) / Math.PI) : 0, th = i * GOLDEN;
          const d = { r, a, i, rad, ox: rho * Math.cos(th), oy: rho * Math.sin(th) };
          a.dots.push(d); area += ai; R = Math.max(R, rho + rad);
        });
        a.R = R + 1.5; a.n = a.recs.length;
        a.mix = d3.rollups(a.recs, (v) => v.length, (r) => r.cls).sort((x, y) => y[1] - x[1]);
        a.main = a.mix[0][0];
        a.pk = a.pc.size ? [...a.pc].sort((x, y) => y[1] - x[1])[0][0] : null;
      }
      // 两层：先按发起窗口分区（一个"星座"），区里的话题紧紧排在一起（大的在中间），团与团之间留出晕的位置
      const P = new Map();
      for (const a of A) { const k = a.pk || '·'; if (!P.has(k)) P.set(k, { key: k, anchors: [], n: 0, proj: null }); const p = P.get(k); p.anchors.push(a); p.n += a.n; if (!p.proj && a.proj && a.proj.key === k) p.proj = a.proj; }
      const projects = [...P.values()];
      for (const p of projects) {
        p.anchors.sort((x, y) => y.n - x.n);
        const circles = p.anchors.map((a) => ({ a, r: a.R + (a.n >= 8 ? 13 : 8) }));
        d3.packSiblings(circles);
        const enc = d3.packEnclose(circles);
        for (const c of circles) { c.a.qx = c.x - enc.x; c.a.qy = c.y - enc.y; c.a.p = p; }
        p.R = enc.r + 4;
        p.title = p.proj ? p.proj.title : t('dv.unknownWin');
      }
      projects.sort((x, y) => y.n - x.n);
      return { A, projects };
    }
    async function layoutAll() {
      const m = model(), gen = ST.generated || String(ALL.length);
      const cache = readStarCache(), have = (cache && cache.pos) || {};
      let pos;
      if (cache && cache.gen === gen && m.projects.every((p) => have[p.key])) pos = m.projects.map((p) => have[p.key]);
      else {
        const msg = { links: [], anchors: m.projects.map((p) => { const c = have[p.key]; return { R: p.R, x: c ? c[0] : null, y: c ? c[1] : null }; }) };
        pos = await layoutAnchors(msg);
        writeStarCache(gen, m.projects.map((p) => p.key), pos);
      }
      const dots = [];
      m.projects.forEach((p, i) => { p.x = pos[i][0]; p.y = pos[i][1]; for (const a of p.anchors) { a.x = p.x + a.qx; a.y = p.y + a.qy; for (const d of a.dots) { d.x = a.x + d.ox; d.y = a.y + d.oy; dots.push(d); } } });
      m.dots = dots;
      // 弧线：同一个窗口里的团用最小生成树连起来（像星座，不是从一个点放射出去的蜘蛛网）；平时不画，指着某团时画它那个窗口的
      for (const p of m.projects) {
        p.arcs = [];
        const list = p.anchors; if (list.length < 2) continue;
        const inT = [list[0]], rest = list.slice(1);
        while (rest.length) {
          let best = null, bd = Infinity, bi = -1;
          for (const a of inT) for (let i = 0; i < rest.length; i++) { const b = rest[i], d = (a.x - b.x) ** 2 + (a.y - b.y) ** 2; if (d < bd) { bd = d; best = [a, b]; bi = i; } }
          inT.push(rest[bi]); rest.splice(bi, 1);
          p.arcs.push({ a: best[0], b: best[1], phase: Math.random() * 30, period: 5 + Math.sqrt(bd) / 30 });
        }
      }
      return m;
    }
    /** 看得见的那些团的外沿（适应窗口按它算，不按窗口的外接圆，图能铺得更满） */
    function extent() {
      const vis = Lay.A.filter((a) => a.vis !== false), src = vis.length ? vis : Lay.A;
      return { x0: d3.min(src, (a) => a.x - a.R), x1: d3.max(src, (a) => a.x + a.R), y0: d3.min(src, (a) => a.y - a.R), y1: d3.max(src, (a) => a.y + a.R) };
    }

    /* —— 画布：晕、暗底的点光、指着时的细弧 —— */
    const schedulePaint = () => { if (!paintRaf) paintRaf = requestAnimationFrame(paint); };
    function paint() {
      paintRaf = 0;
      if (!Lay || !alive) return;
      const ctx = cvField.getContext('2d'), dpr = sizeCanvas(cvField, BW, BH), dk = dark(), k = view.k;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.globalCompositeOperation = 'source-over'; ctx.globalAlpha = 1; ctx.clearRect(0, 0, BW, BH);
      ctx.imageSmoothingEnabled = true;
      // 主色取自这团的主要回答方，筛选和悬停会让色盘与细边一起变淡。
      ctx.globalCompositeOperation = dk ? 'lighter' : 'source-over';
      for (const a of Lay.A) {
        if (a.vis === false) continue;
        const x = view.applyX(a.x), y = view.applyY(a.y);
        const rim = a.R * k + clamp(5 * k, 2, 6), rr = rim * 1.22;
        if (x < -rr || y < -rr || x > BW + rr || y > BH + rr) continue;
        const col = colorOf(a.main);
        ctx.globalAlpha = (dk ? 0.16 : 0.17) * focusMul(a, 0.25, 0.7) * (CUT ? Math.max(0.2, a.on / a.n) : 1);
        ctx.drawImage(haloSprite(col), x - rr, y - rr, rr * 2, rr * 2);
        if (!dk) {
          ctx.strokeStyle = rgba(col, 0.62); ctx.lineWidth = 0.75;
          ctx.beginPath(); ctx.arc(x, y, rim, 0, 2 * Math.PI); ctx.stroke();
        }
      }
      // 暗底：每个点 1–2px 的柔光（不加底雾）；状态记号是空心的，不垫光
      if (dk) for (const d of Lay.dots) {
        if (d.off || odd(d.r)) continue;
        const x = view.applyX(d.x), y = view.applyY(d.y); if (x < -12 || y < -12 || x > BW + 12 || y > BH + 12) continue;
        const g = rScreen(d) + 2.6;
        ctx.globalAlpha = focusMul(d.a, 0.12, 0.5);
        ctx.drawImage(glowSprite(colorOf(d.r.cls), 0.55), x - g, y - g, g * 2, g * 2);
      }
      ctx.globalAlpha = 1; ctx.globalCompositeOperation = 'source-over';
      // 指着某团：它那个窗口里各话题之间的细弧（0.8px，40%），像星图上的星座连线——从团心连到团心、压在点的下面，
      // 看得见的是团与团之间的那一段；团挨得很近也画得出来
      const p = focusA && focusA.p;
      if (p) for (const lk of p.arcs) {
        lk.s = null;
        if (lk.a.vis === false || lk.b.vis === false) continue;
        const [ax, ay] = view.apply([lk.a.x, lk.a.y]), [bx, by] = view.apply([lk.b.x, lk.b.y]);
        const dx = bx - ax, dy = by - ay, len = Math.hypot(dx, dy); if (len < 4) continue;
        const bend = len * 0.12, cx = (ax + bx) / 2 - dy / len * bend, cy = (ay + by) / 2 + dx / len * bend;
        lk.s = [[ax, ay], [cx, cy], [bx, by]];
        ctx.lineWidth = 0.8; ctx.lineCap = 'round'; ctx.strokeStyle = inkA(0.4);
        ctx.beginPath(); ctx.moveTo(ax, ay); ctx.quadraticCurveTo(cx, cy, bx, by); ctx.stroke();
      }
    }
    /** 指着某团时：它自己 1，同一个窗口的 sib，别的 other */
    function focusMul(a, other, sib) { if (!focusA) return 1; if (a === focusA) return 1; return a.p === focusA.p ? sib : other; }
    /* —— 弧上流动的微光：只在指着某团时跑，平时不占 CPU —— */
    function glintLoop(now) {
      glintRaf = 0;
      const ctx = cvGlint.getContext('2d'), dpr = sizeCanvas(cvGlint, BW, BH);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, BW, BH);
      const p = focusA && focusA.p;
      if (!alive || !host.isConnected || !Lay || reduced() || !p || !p.arcs.length) return;
      if (!document.hidden) {
        const dk = dark(), ts = now / 1000, m = focusA.main;
        const c = dk ? '#ffffff' : isDebate(m) || m === 'other' || !Pal().agentInk ? colorOf(m) : Pal().agentInk(m);
        ctx.globalCompositeOperation = dk ? 'lighter' : 'source-over';
        for (const lk of p.arcs) {
          if (!lk.s) continue;
          const u0 = ((ts + lk.phase) % lk.period) / lk.period;
          for (let j = 0; j < 4; j++) {   // 一颗亮点带一小段尾巴
            const u = u0 - j * 0.014; if (u < 0) continue;
            const v = 1 - u, [p0, p1, p2] = lk.s;
            const x = v * v * p0[0] + 2 * v * u * p1[0] + u * u * p2[0], y = v * v * p0[1] + 2 * v * u * p1[1] + u * u * p2[1];
            ctx.globalAlpha = Math.sin(u * Math.PI) * (1 - j * 0.24);
            const g = j ? 3 : 4.2;
            ctx.drawImage(glowSprite(c, dk ? 0.9 : 0.8), x - g, y - g, g * 2, g * 2);
          }
        }
        ctx.globalAlpha = 1;
      }
      glintRaf = requestAnimationFrame(glintLoop);
    }
    const kickGlint = () => { if (!glintRaf && alive) glintRaf = requestAnimationFrame(glintLoop); };

    /* —— 点（SVG）：屏幕上的半径＝适应窗口时与布局成比例（团里点距不变）；放大时按开方慢慢变大，团会散开、好指 —— */
    const zf = () => (view.k <= KFIT ? view.k : Math.sqrt(view.k * KFIT));
    const rScreen = (d) => d.rad * zf();
    const rW = (d) => rScreen(d) / view.k;
    const ringW = (d) => (rScreen(d) + ERR_GAP + ERR_W / 2) / view.k;
    function buildDots() {
      const cl = gDots.selectAll('g.cl').data(Lay.A, (a) => a.key).join('g').attr('class', 'cl');
      cl.selectAll('circle.cluster').data((a) => a.vis && (a.topic || a.proj) ? [a] : []).join('circle').attr('class','cluster')
        .attr('cx', (a) => a.x).attr('cy', (a) => a.y).attr('r', (a) => a.R).attr('fill','none')
        .call(graphButton, (a) => a.label, (ev, a) => a.topic ? opts.topic?.(a.topic.key) : opts.project?.(a.proj.key));
      const dots = cl.selectAll('circle.d').data((a) => a.dots, (d) => d.r.i).join('circle').attr('class', (d) => 'd' + (d.off ? ' off' : ''))
        .attr('cx', (d) => r2(d.x)).attr('cy', (d) => r2(d.y)).attr('fill', (d) => colorOf(d.r.cls)).attr('r', rW);
      dots.filter((d) => d.off).attr('tabindex', null).attr('role', null).attr('data-gb', null).attr('aria-label', null).on('.rove', null).on('.access', null);
      dots.filter((d) => !d.off).call(graphButton, (d) => titleOf(d.r, opts), (ev, d) => opts.open?.(d.r.i));
      cl.selectAll('circle.ring').data((a) => a.dots.filter((d) => d.r.bad), (d) => d.r.i).join('circle').attr('class', (d) => 'ring' + (d.off ? ' off' : ''))
        .attr('cx', (d) => r2(d.x)).attr('cy', (d) => r2(d.y)).attr('stroke', stat('critical')).attr('stroke-width', ERR_W)
        .attr('vector-effect', 'non-scaling-stroke').attr('r', ringW);
      cl.classed('on', (a) => a === focusA).classed('sib', (a) => !!focusA && a !== focusA && a.p === focusA.p);
    }
    function updateRadii() {
      gDots.selectAll('circle.d').attr('r', rW);
      gDots.selectAll('circle.ring').attr('r', ringW);
      placeMarks();
    }
    /** 还没写完、没写成的几个点换成状态记号（成员的颜色）；在跑的那几个叠在图上面，会动 */
    let MK = [];
    function paintDots() {
      buildDots();
      gDots.selectAll('circle.d').classed('odd', (d) => odd(d.r));
      MK = Lay.dots.filter((d) => !d.off && odd(d.r));
      placeMarks(true);
    }
    function placeMarks(redraw = false) {
      if (!Lay) return;
      const size = (d) => Math.max(clamp(7 * zf(), 3.4, 4.8), rScreen(d) + 0.4), g = gMarks.selectAll('g.mk').data(MK.filter((d) => d.r.st !== 'run'), (d) => d.r.i).join('g').attr('class', 'mk')
        .attr('transform', (d) => `translate(${r2(view.applyX(d.x))},${r2(view.applyY(d.y))}) scale(${r2(size(d) / 4.8)})`).style('opacity', (d) => focusMul(d.a, 0.16, 0.62));
      if (redraw) g.style('color', (d) => colorOf(d.r.cls)).html((d) => glyphHTML(d.r.st, 4.8));
      putMarks(MK.filter((d) => d.r.st === 'run').map((d) => ({ key: d.r.i, x: view.applyX(d.x), y: view.applyY(d.y), size: r2(size(d) * 2.5), col: colorOf(d.r.cls), op: focusMul(d.a, 0.16, 0.62) })));
    }
    function onZoom() {
      gWorld.attr('transform', view);
      if (view.k !== lastK) { lastK = view.k; updateRadii(); } else placeMarks();
      positionLabels(); drawHi(); schedulePaint();
    }

    /* —— 名字：话题名按团在当前时间范围里的次数依次放（桌面最多 12 个，手机 5 个），数字也写这个次数——和检查器"讨论最多的话题"
       用同一个计数 a.nIn（markVis 算）；窗口名随后补在每个"星座"的上沿；放不下的先不放，缩放停下来再重新排。
       放的规矩（像印刷的星图）：名字贴在自己的团外侧，不压任何别的点、别的名字和引线；离团远一点时画一根 0.6px 的引线，
       引线不穿过别的点，长度有上限（手机 max(24, 1.2R)，桌面 max(56, 1.6R)），宁可不写也不拉一根穿过半张图的线。
       候选：16 个方向 ×（紧贴 / 18 / 34 / 52px），桌面上的大团再试 72、96px。先找一个连别的团的晕都不碰的位置；
       最大的几团（桌面 5 个，手机 3 个）和指着的那一团找不到时，退一步允许名字落在别的团的晕里（桌面仍然不压点），挑碰得最少、引线最短的；
       手机上星系只有一屏宽，最大的 3 团再退一步：名字可以压住别的团几颗点（≤6），或者写在自己的团上 —— */
    const MAX_REGION_LABELS = 8;
    const narrow = () => BW < 480;
    const maxTopicLabels = () => (narrow() ? 5 : 12);
    const priTopics = () => (narrow() ? 3 : 5);
    const DIR_ORDER = [0, 4, 12, 8, 2, 14, 6, 10, 1, 15, 3, 13, 5, 11, 7, 9];   // 先上、右、左、下，再斜 45°，再 22.5°
    const DIRS16 = DIR_ORDER.map((i) => { const th = -Math.PI / 2 + i * Math.PI / 8; return [r2(Math.cos(th)), r2(Math.sin(th))]; });
    const specs = (gaps) => gaps.flatMap((gap) => DIRS16.map(([ux, uy]) => ({ ux, uy, gap })));
    const NEAR = specs([6, 18, 34, 52]), FAR = specs([72, 96]), OVER = [{ ux: 0, uy: 0, gap: 0, over: true }];
    const leadCap = (R) => (narrow() ? Math.max(24, R * 1.2) : Math.max(56, R * 1.6));
    /** 名字的位置：基线 (x, y)、对齐；gap>6 时要画引线（lead）。上方的名字底边贴着点，下方的顶边贴着点，左右的竖直居中 */
    function labPos(a, spec, fs) {
      const [cx, cy] = view.apply([a.x, a.y]), R = a.R * view.k, { ux, uy, gap } = spec;
      if (spec.over) return { x: cx, y: cy + fs * 0.36, anchor: 'middle', lead: false, cx, cy, R, fs, up: false };   // 手机上的大团实在没处放：写在团上（字有底色描边）
      const px = cx + ux * (R + gap), py = cy + uy * (R + gap), anchor = ux > 0.3 ? 'start' : ux < -0.3 ? 'end' : 'middle';
      const y = anchor !== 'middle' ? py + fs * 0.36 : uy < 0 ? py - 1 : py + fs - 2;
      return { x: px, y, anchor, lead: gap > 6, cx, cy, R, fs, up: uy < 0 };
    }
    /** 引线：从团的外沿（R+3）指向名字靠团的那一边（左右的指到字头 / 字尾，上下的指到字的底边 / 顶边）；放名字时和画的时候用同一条 */
    function leadSeg(p) {
      const tx = p.anchor === 'start' ? p.x - 3 : p.anchor === 'end' ? p.x + 3 : p.x;
      const ty = p.anchor !== 'middle' ? p.y - p.fs * 0.36 : p.up ? p.y + 3 : p.y - p.fs + 1;
      const ang = Math.atan2(ty - p.cy, tx - p.cx);
      return [p.cx + Math.cos(ang) * (p.R + 3), p.cy + Math.sin(ang) * (p.R + 3), tx, ty];
    }
    function labBox(p, w) {
      const x0 = p.anchor === 'middle' ? p.x - w / 2 : p.anchor === 'end' ? p.x - w : p.x;
      return { x0: x0 - 3, y0: p.y - p.fs, x1: x0 + w + 3, y1: p.y + 4 };
    }
    function segHitsCircle(s, c) {
      const dx = s[2] - s[0], dy = s[3] - s[1], u = clamp(((c.x - s[0]) * dx + (c.y - s[1]) * dy) / (dx * dx + dy * dy || 1), 0, 1);
      return (s[0] + u * dx - c.x) ** 2 + (s[1] + u * dy - c.y) ** 2 < c.r * c.r;
    }
    /** 线段和矩形相交（Liang–Barsky 裁剪） */
    function segHitsRect(s, b) {
      let t0 = 0, t1 = 1; const dx = s[2] - s[0], dy = s[3] - s[1];
      for (const [p, q] of [[-dx, s[0] - b.x0], [dx, b.x1 - s[0]], [-dy, s[1] - b.y0], [dy, b.y1 - s[1]]]) {
        if (p === 0) { if (q < 0) return false; continue; }
        const r = q / p;
        if (p < 0) { if (r > t1) return false; if (r > t0) t0 = r; } else { if (r < t0) return false; if (r < t1) t1 = r; }
      }
      return true;
    }
    function rectHitsCircle(b, c) { const x = clamp(c.x, b.x0, b.x1), y = clamp(c.y, b.y0, b.y1); return (x - c.x) ** 2 + (y - c.y) ** 2 < c.r * c.r; }
    /** 窗口名：写在这一区各团的上沿居中（小号、字距拉开）——像星图上的星座名 */
    function regPos(p) {
      let x0 = Infinity, x1 = -Infinity, y0 = Infinity;
      const vis = p.anchors.filter((a) => a.vis !== false);   // 换了时间范围、正在淡出的旧名字：这一区已经没有亮着的团时按全部团算，不出 NaN
      for (const a of vis.length ? vis : p.anchors) { x0 = Math.min(x0, a.x - a.R); x1 = Math.max(x1, a.x + a.R); y0 = Math.min(y0, a.y - a.R); }
      return { x: view.applyX((x0 + x1) / 2), y: view.applyY(y0) - 13, anchor: 'middle' };
    }
    function placeLabels() {
      if (!Lay) return;
      const k = view.k, boxes = [], segs = [], placed = [], nr = narrow();
      const inView = (bx) => bx.x0 >= 6 && bx.x1 <= BW - 6 && bx.y0 >= 6 && bx.y1 <= BH - 6;
      // 名字之间至少留出 4px（竖向）/ 6px（横向）的空：挨着排成一列会像一张清单，读不出谁是谁的
      const free = (bx) => inView(bx) && !boxes.some((q) => bx.x0 - 6 < q.x1 && bx.x1 + 6 > q.x0 && bx.y0 - 4 < q.y1 && bx.y1 + 4 > q.y0) && !segs.some((s) => segHitsRect(s, bx));
      const onScreen = (a) => { const [x, y] = view.apply([a.x, a.y]), r = a.R * k; return x + r > 0 && x - r < BW && y + r > 0 && y - r < BH; };
      const disks = Lay.A.filter((a) => a.vis !== false && onScreen(a)).map((a) => { const [x, y] = view.apply([a.x, a.y]); return { a, x, y, r: a.R * k + 1 }; });
      // 屏幕上看得见的点放进 24px 的格子里：名字和引线不压任何别的团的点（比按团的外接圆判断更准，挤的地方也找得到空）
      const G = 24, grid = new Map(), gkey = (i, j) => (i + 64) * 4096 + (j + 64);
      for (const d of Lay.dots) {
        if (d.off) continue;
        const x = view.applyX(d.x), y = view.applyY(d.y); if (x < -8 || y < -8 || x > BW + 8 || y > BH + 8) continue;
        const key = gkey(Math.floor(x / G), Math.floor(y / G)); let L = grid.get(key); if (!L) grid.set(key, (L = []));
        L.push({ a: d.a, x, y, r: rScreen(d) + 2 });
      }
      const nearDots = (x0, y0, x1, y1, fn) => { for (let i = Math.floor((Math.min(x0, x1) - 8) / G); i <= Math.floor((Math.max(x0, x1) + 8) / G); i++) for (let j = Math.floor((Math.min(y0, y1) - 8) / G); j <= Math.floor((Math.max(y0, y1) + 8) / G); j++) { const L = grid.get(gkey(i, j)); if (L) for (const q of L) if (fn(q)) return true; } return false; };
      const boxHitsDots = (bx, a) => nearDots(bx.x0, bx.y0, bx.x1, bx.y1, (q) => q.a !== a && rectHitsCircle(bx, q));
      const segHitsDots = (s, a) => nearDots(s[0], s[1], s[2], s[3], (q) => q.a !== a && segHitsCircle(s, q));
      const countDots = (bx, a) => { let c = 0; nearDots(bx.x0, bx.y0, bx.x1, bx.y1, (q) => { if (q.a !== a && rectHitsCircle(bx, q)) c++; return false; }); return c; };
      // 碰到别的团的晕（外接圆）算多少：碰到团心附近重（4），只擦到外圈轻（1）；引线擦过别的团的晕各算 1
      const boxHalo = (bx, a) => { let c = 0; for (const dd of disks) if (dd.a !== a && rectHitsCircle(bx, dd)) c += rectHitsCircle(bx, { x: dd.x, y: dd.y, r: dd.r * 0.6 }) ? 4 : 1; return c; };
      const segHalo = (s, a) => { let c = 0; for (const dd of disks) if (dd.a !== a && segHitsCircle(s, dd)) c++; return c; };
      // 话题名：看得见的团里当前范围内次数最多的几个（指着的那一团一定有；未归话题团也显示条数；选了时间范围时只剩 1 次的不常驻）
      const minT = CUT ? 2 : 3;
      // 手机上只给最大的 8 团找位置：放不下时宁可少写几个，也不让小团的名字顶替大团（放大以后再补上）
      const cands = Lay.A.filter((a) => a.vis !== false && onScreen(a) && ((a.nIn >= minT || a.loose && a.nIn > 1) || a === focusA)).sort((x, y) => (y === focusA) - (x === focusA) || y.nIn - x.nIn).slice(0, nr ? 8 + (focusA ? 1 : 0) : Infinity);
      // 手机上名字截得短（10 个字宽）；截完撞名的（同一个系列的话题前缀一样，比如"新媒体营销…"）改留后半截，一眼分得开
      const shortN = new Map();
      if (nr) { const base = cands.map((a) => clip(a.label, 10)), dup = new Set(base.filter((x, i) => base.indexOf(x) !== i)); cands.forEach((a, i) => shortN.set(a, dup.has(base[i]) ? clipTail(a.label, 10) : base[i])); }
      let nT = 0, rank = 0;
      for (const a of cands) {
        if (nT >= maxTopicLabels() && a !== focusA) break;
        const pri = a === focusA || rank++ < priTopics();
        const n = a.nIn, big = n >= 25, fs = nr ? (big ? 11.5 : 11) : big ? 12.5 : 11.5, fw = big ? 600 : 500;
        const name = nr ? shortN.get(a) : clip(a.label, big ? 22 : 18), cnt = n ? num(n) : '';
        const w = textW(name, fs, fw) + textW(' ' + cnt, 10.5) + 6;
        // 手机上最大的几团：实在找不到空位时，允许名字压住别的团的几颗点（≤6，字有底色描边），或者干脆写在自己的团上（压住的点 ≤30）
        const tight = nr && pri;
        let best = null;
        for (const spec of !nr && (n >= 15 || a === focusA) ? NEAR.concat(FAR) : tight ? NEAR.concat(OVER) : NEAR) {
          const p = labPos(a, spec, fs), bx = labBox(p, w);
          if (!free(bx)) continue;
          let hit = 0;
          if (boxHitsDots(bx, a)) { if (!tight || (hit = countDots(bx, a)) > (spec.over ? 30 : 6)) continue; }
          let seg = null, len = 0;
          if (p.lead) {
            seg = leadSeg(p); len = Math.hypot(seg[2] - seg[0], seg[3] - seg[1]);
            if (len > leadCap(p.R) || boxes.some((q) => segHitsRect(seg, q)) || segHitsDots(seg, a)) continue;
          }
          const cost = boxHalo(bx, a) + (seg ? segHalo(seg, a) : 0) + (hit ? 10 + hit * 3 : 0) + (spec.over ? 8 : 0);
          if (cost === 0) { best = { bx, seg, spec, cost, len }; break; }
          if (pri && (!best || cost + len / 40 < best.cost + best.len / 40)) best = { bx, seg, spec, cost, len };
        }
        if (!best || (best.cost && !pri)) continue;
        boxes.push(best.bx); if (best.seg) segs.push(best.seg);
        placed.push({ kind: 't', key: a.key, a, spec: best.spec, name, cnt, big, fs, box: best.bx }); nT++;
      }
      // 窗口名：只写当前范围里还有点的窗口（全部：至少两团、十次以上；选了范围：至少一团、三次以上）；指着的那一团所在的窗口排第一个，
      // 总数不超过上限（先放进去再截，不会因为指着而多出一个不相干的窗口名）；缩得太小、放得很大、手机上都不写
      if (k / KFIT < 2.6 && !nr) {
        const minN = CUT ? 3 : 10, minA = CUT ? 1 : 2, fp = focusA && focusA.p, said = new Set(placed.filter((l) => l.a.loose).map((l) => l.a.p));   // 没归话题的那一团已经写了这个窗口名，不再写一遍
        const regs = Lay.projects.filter((p) => p.vis && p !== fp && !said.has(p) && p.visA >= minA && p.nIn >= minN).sort((x, y) => y.nIn - x.nIn);
        if (fp && fp.vis && !said.has(fp) && fp.visA >= minA) regs.unshift(fp);
        for (const p of regs.slice(0, MAX_REGION_LABELS)) {
          const name = clip(p.title, 24), cjk = isCJK(name), w = textW(name.toUpperCase(), 10.5, 600) + [...name].length * (cjk ? 0.42 : 1.68) + 6, pp = regPos(p);
          const bx = { x0: pp.x - w / 2 - 3, y0: pp.y - 10, x1: pp.x + w / 2 + 3, y1: pp.y + 4 };
          if (!free(bx) || disks.some((dd) => rectHitsCircle(bx, dd))) continue;
          boxes.push(bx); placed.push({ kind: 'r', key: 'R:' + p.key, p, name, cjk, box: bx });
        }
      }
      Lay.labels = placed; renderLabels();
    }
    function renderLabels() {
      const tk = tok();
      const g = gLab.selectAll('g.dv4-lab').data(Lay.labels || [], (l) => l.key);
      g.exit().interrupt().transition().duration(180).style('opacity', 0).remove();
      const ge = g.enter().append('g').attr('class', 'dv4-lab').style('opacity', 0);
      ge.append('line'); ge.append('text');
      const gm = ge.merge(g);
      gm.classed('reg', (l) => l.kind === 'r').classed('on', lit);
      gm.select('line').attr('stroke', tk.ink3).attr('stroke-opacity', 0.55);
      gm.select('text').attr('class', (l) => (l.kind === 'r' ? 'reg' + (l.cjk ? ' cjk' : '') : l.big ? 'big' : null)).style('stroke', tk.s1)
        .style('font-size', (l) => (l.kind === 't' ? l.fs + 'px' : null)).each(function (l) {   // 字号和量宽时用的一致（手机上小半号）
        const el = d3.select(this); el.selectAll('tspan').remove();
        if (l.kind === 'r') { el.append('tspan').attr('fill', tk.ink3).text(l.name); return; }
        el.append('tspan').attr('fill', l.a.loose ? tk.ink3 : tk.ink2).text(l.name);
        el.append('tspan').attr('class', 'c').attr('fill', tk.ink3).attr('dx', 4).text(l.cnt);
      });
      // 淡入结束后去掉行内的 opacity，指着某团时"别的名字变淡"（CSS 的 .focusing）才管用
      ge.transition().duration(320).style('opacity', 1).on('end', function () { this.style.removeProperty('opacity'); });
      g.interrupt().style('opacity', null);
      positionLabels();
    }
    function positionLabels() {
      if (!Lay || !Lay.labels) return;
      gLab.selectAll('g.dv4-lab').each(function (l) {
        const p = l.kind === 'r' ? regPos(l.p) : labPos(l.a, l.spec, l.fs), el = d3.select(this);
        el.select('text').attr('x', r2(p.x)).attr('y', r2(p.y)).attr('text-anchor', p.anchor);
        if (p.lead) { const s = leadSeg(p); el.select('line').style('display', null).attr('x1', r2(s[0])).attr('y1', r2(s[1])).attr('x2', r2(s[2])).attr('y2', r2(s[3])); }
        else el.select('line').style('display', 'none');
      });
    }

    /* —— 指着：最近的点（屏幕上至少 9px 好指）；不在点上就看在哪一团里 —— */
    function clusterAt(px, py) {
      for (const l of Lay.labels || []) if (l.kind === 't' && px >= l.box.x0 && px <= l.box.x1 && py >= l.box.y0 && py <= l.box.y1) return l.a;
      let best = null, bd = 1e9;
      for (const a of Lay.A) { if (a.vis === false) continue; const [x, y] = view.apply([a.x, a.y]), d = Math.hypot(px - x, py - y), r = a.R * view.k + 10; if (d < r && d / r < bd) { bd = d / r; best = a; } }
      return best;
    }
    /** 指着一团时，哪些名字也亮着：它自己，和它那个窗口的名字（没归话题的那一团写的就是窗口名） */
    const lit = (l) => !!focusA && (l.kind === 't' ? l.a === focusA || (l.a.loose && l.a.p === focusA.p) : l.p === focusA.p);
    function setFocus(a) {
      if (a === focusA) return;
      const prevP = focusA && focusA.p;
      focusA = a;
      svg.classed('focusing', !!a);
      gDots.selectAll('g.cl').classed('on', (x) => x === a).classed('sib', (x) => !!a && x !== a && x.p === a.p);
      gLab.selectAll('g.dv4-lab').classed('on', lit);
      placeMarks(); schedulePaint(); kickGlint();
      const shown = (Lay.labels || []).some((l) => l.kind === 't' && l.a === a);
      if ((a && !shown) || (a ? a.p : null) !== prevP) placeLabels();
    }
    function drawHi() {
      const d = hoverD;
      gHi.selectAll('circle').data(d ? [d] : []).join('circle').attr('stroke', tok().ink1).attr('stroke-width', 1.5)
        .attr('cx', (x) => view.applyX(x.x)).attr('cy', (x) => view.applyY(x.y)).attr('r', (x) => rScreen(x) + 3.5);
    }
    function starHit(ev) {
      const [px, py] = d3.pointer(ev, svg.node()), [wx, wy] = view.invert([px, py]), k = view.k;
      const d = Lay.qt.find(wx, wy, 16 / k);
      if (d && !d.off && Math.hypot((d.x - wx) * k, (d.y - wy) * k) <= Math.max(9, rScreen(d) + 5)) return {d, a:d.a};
      return {a:clusterAt(px, py)};
    }
    svg.on('pointermove', (ev) => {
      if (!Lay) return;
      const {d, a} = starHit(ev);
      if (d) {
        if (hoverD !== d) { hoverD = d; drawHi(); }
        setFocus(d.a); svg.classed('hand', true);
        tip.show(dotTip(d), ev);
        return;
      }
      if (hoverD) { hoverD = null; drawHi(); }
      if (a) { setFocus(a); svg.classed('hand', true); tip.show(clusterTip(a), ev); return; }
      setFocus(null); svg.classed('hand', false); tip.hide();
    });
    svg.on('pointerleave', () => { hoverD = null; drawHi(); setFocus(null); svg.classed('hand', false); tip.hide(); });
    svg.on('click', (ev) => {
      if (ev.defaultPrevented || !Lay) return;
      const {d, a} = starHit(ev);
      if (d) opts.open?.(d.r.i);
      else if (a?.topic) opts.topic?.(a.topic.key);
      else if (a?.proj) opts.project?.(a.proj.key);
    });
    function dotTip({ r, a }) {
      return tipHTML({ title: clip(titleOf(r, opts), 46), value: whenHTML(r), rows: [[colorOf(r.cls), clsName(r.cls, r.np), esc(kindOf(r))]], sub: a.label, warn: r.bad ? word('error') : '' });
    }
    function clusterTip(a) {
      const vis = a.recs.filter(inRange), err = vis.filter((r) => r.bad).length;
      const mixRows = d3.rollups(vis, (v) => v.length, (r) => r.cls).sort((x, y) => y[1] - x[1]).map(([c, n]) => [colorOf(c), clsName(c, (vis.find((r) => r.cls === c) || {}).np), num(n)]);
      return tipHTML({ title: a.label, value: countHTML(vis), sub: a.loose ? t('dv.flow.noTopic') : a.proj ? a.proj.title : '', rows: mixRows, warn: err ? tn('dv.nErr', err) : '' });
    }

    /* —— 适应窗口、时间范围、入场 —— */
    function fitTransform() {
      if (!Lay?.A.length) return d3.zoomIdentity;
      const b = extent(), nr = narrow(), padX = nr ? 20 : 48, padT = nr ? 32 : 44, padB = 30;   // 手机上左右少留白，星系大一些
      const k = clamp(Math.min((BW - padX * 2) / Math.max(1, b.x1 - b.x0), (BH - padT - padB) / Math.max(1, b.y1 - b.y0)), 0.3, 2.4);
      return d3.zoomIdentity.translate(BW / 2, padT + (BH - padT - padB) / 2).scale(k).translate(-(b.x0 + b.x1) / 2, -(b.y0 + b.y1) / 2);
    }
    function refit(animate) {
      const T0 = fitTransform(); KFIT = T0.k;
      if (animate && !reduced()) svg.transition().duration(600).ease(d3.easeCubicInOut).call(zoom.transform, T0); else svg.call(zoom.transform, T0);
    }
    function fit(animate) { if (!Lay) return; userZoomed = false; refit(animate); }
    function applyRange() {
      if (!Lay) return;
      markVis();
      paintDots();
      if (!userZoomed) refit(true); else { KFIT = fitTransform().k; updateRadii(); }
      schedulePaint(); placeLabels(); inspect();
    }
    /** 按时间范围标出淡掉的点；每团、每个窗口在范围里还有几次会商（nIn，交接不算）——图上的话题名、窗口名和检查器都用这个数。
        找点只在看得见的点里找：淡掉的点不挡后面的 */
    function markVis() {
      CUT = range === 'all' ? null : d3.timeDay.offset(span(ALL).d1, -(+range));
      for (const a of Lay.A) { a.nIn = a.on = 0; for (const d of a.dots) { d.off = !inRange(d.r); if (!d.off) { a.on++; if (!d.r.ho) a.nIn++; } } a.vis = a.on > 0; }
      Lay.qt = d3.quadtree(Lay.dots.filter((d) => !d.off), (d) => d.x, (d) => d.y);
      for (const p of Lay.projects) { p.nIn = 0; p.visA = 0; for (const a of p.anchors) { p.nIn += a.nIn; if (a.vis) p.visA++; } p.vis = p.visA > 0; }
    }
    function measure() { const r = box.getBoundingClientRect(); BW = Math.max(300, Math.round(r.width)); BH = Math.max(260, Math.round(r.height)); svg.attr('width', BW).attr('height', BH); zoom.extent([[0, 0], [BW, BH]]); }
    /** 半径在第 0 帧就位，入场只让整团从中心向外依次淡入。 */
    function reveal() {
      if (reduced() || !W.Motion) return;
      const [cx, cy] = view.invert([BW / 2, BH / 2]);
      const distance = (g) => { const a = d3.select(g).datum(); return Math.hypot(a.x - cx, a.y - cy); };
      W.Motion.enter([...gDots.selectAll('g.cl').nodes().sort((a, b) => distance(a) - distance(b)), gMarks.node(), putMarks.el], 'fade');
    }
    async function build(first) {
      const my = ++building;
      const L2 = await layoutAll();
      if (!alive || my !== building) return;
      Lay = L2; loading.remove(); tools.refresh();
      markVis(); clock.set(ALL);
      // 正指着的那一团、那个点换成新排的这一份；没有了就不再指着，图不会一直暗着
      focusA = (focusA && Lay.A.find((a) => a.vis && a.key === focusA.key)) || null;
      hoverD = (hoverD && Lay.dots.find((d) => !d.off && d.r.i === hoverD.r.i)) || null;
      svg.classed('focusing', !!focusA); if (!focusA) { svg.classed('hand', false); tip.hide(); }
      measure();
      renderKey();
      if (first || !userZoomed) refit(false); else KFIT = fitTransform().k;
      paintDots(); drawHi();
      if (first) reveal();
      placeLabels();
      inspect();
      // 晕在下一帧淡入：点先出来，进入页面不会卡一下
      requestAnimationFrame(() => { if (!alive || my !== building) return; schedulePaint(); cvField.classList.add('on'); });
    }
    function inspect() {
      const vis = ALL.filter(inRange);
      const by = d3.rollups(vis, (v) => v.length, (r) => (isDebate(r.cls) ? 'debate' : r.cls)), order = [...memberOrder(vis.map((r) => r.cls)), 'debate', 'other'];
      by.sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
      const errN = vis.filter((r) => r.bad).length, top = Lay ? Lay.A.filter((a) => a.nIn && !a.loose).map((a) => [a, a.nIn]).sort((x, y) => y[1] - x[1]).slice(0, 8) : [];   // 和图上话题名同一个计数
      opts.inspect(inspBlock(t('dv.legend.who'), legendHTML(by.map(([c, n]) => [cssColor(c), c === 'debate' ? t('dv.debate') : clsName(c), num(n)]).concat(errN ? [[tok().ink4, word('error'), num(errN), 'err']] : [], stateItems(vis)), 'dot'))
        + inspBlock(t('dv.stars.top'), top.map(([a, n]) => `<button class="dv-rec" type="button" data-topic="${esc(a.topic.key)}"><i style="background:${cssColor(a.main)}"></i><span class="t">${esc(clip(a.label, 28))}</span><span class="m">${esc(tn('dv.nTimes', n))}</span></button>`).join('') || `<p class="insp-note">${esc(t('dv.none'))}</p>`));
    }
    const offInsp = inspClicks((e) => { const tp = e.target.closest('[data-topic]'); if (tp && opts.topic) opts.topic(tp.dataset.topic); });
    let firstRO = true;
    const ro = new ResizeObserver(() => {
      if (firstRO) { firstRO = false; return; }
      clearTimeout(ro.t); ro.t = setTimeout(() => { if (!Lay) return; measure(); if (!userZoomed) refit(false); else { KFIT = fitTransform().k; onZoom(); } placeLabels(); schedulePaint(); }, 120);
    });
    ro.observe(box);
    measure(); renderKey();
    build(true);
    return {
      destroy() { alive = false; clock.stop(); cancelAnimationFrame(glintRaf); cancelAnimationFrame(paintRaf); ro.disconnect(); offInsp(); tools.destroy(); host.innerHTML = ''; host.classList.remove('dv-stars'); },
      update(st) { ST = st; ALL = stamp(prepAll(ST), opts); build(false); },
      remodel() { ALL = stamp(prepAll(ST), opts); if (Lay) build(false); },
      retheme() { tools.refresh(); renderKey(); if (!Lay) return; paintDots(); renderLabels(); drawHi(); schedulePaint(); inspect(); },
      fit() { fit(true); },
    };
  }

  /* ═══════════════════ 时间线（点 → 卡片） ═══════════════════
     滚轮＝以鼠标所在的日期为中心缩放；显示的视角每帧向目标缓动（顺滑，不是一格一格跳）。
     点的大小和间距按"最忙的那一天"算：任何缩放下那一列都放得下，不会顶出图区。
     放大到一天够宽（≥132px）时点变成卡片；一天放不下就留一枚"还有 N 条"，点它在右边列出这一天。 */
  function timeline(host, stats, opts) {
    let ST = stats, ALL = [], alive = true;
    host.innerHTML = ''; host.classList.add('dv-time');
    const box = div('dv-canvas', host);
    const svg = d3.select(box).append('svg').attr('class', 'dv-svg dv4-time').attr('role', 'group');
    const gBg = svg.append('g'), gAx = svg.append('g').attr('class', 'ax');
    const gDots = svg.append('g').attr('class', 'lay dots'), gMarks = svg.append('g').attr('class', 'ns-own'), gCards = svg.append('g').attr('class', 'lay cards hide'), gTop = svg.append('g');
    const putMarks = markLayer(box), tip = makeTip(host);
    const repaint = () => { clock.set(ALL); lastDD = -1; cardSig = ''; render(); refreshInspector(); };   // 都写完了，每秒那一下也停掉
    const clock = liveClock(opts, () => { gCards.selectAll('g.it').filter((o) => going(o.r) || o.r.sk === 'guest.out').each(function (o) { cardMeta(d3.select(this), o.r); }); if (hoverR && tip.shown) tip.show(recTip(hoverR.r)); }, repaint);
    const PAD = { l: 26, r: 24, t: 40, b: 48 };
    let BW = 0, BH = 0, x0 = null, SPn = null, byDay = new Map(), days = [], maxN = 1, peak = null, CW = 0, KMAX = 20;
    let view = d3.zoomIdentity, target = d3.zoomIdentity, raf = 0, mode = 'dots', DOT = null, lastDD = -1, cardSig = '', hoverR = null;
    const zoom = d3.zoom().on('zoom', (ev) => { target = ev.transform; kick(); });
    svg.call(zoom).on('dblclick.zoom', null).on('dblclick', () => svg.call(zoom.transform, d3.zoomIdentity));
    const tools = toolsCtl(opts, () => zoomBtns(t('dv.zoom.help')), (e) => {
      const z = e.target.closest('[data-z]'); if (!z) return;
      if (z.dataset.z === 'fit') svg.call(zoom.transform, d3.zoomIdentity);
      else svg.call(zoom.scaleBy, z.dataset.z === 'in' ? 1.8 : 1 / 1.8, [BW / 2, BH / 2]);
    });
    function remodel() {
      ALL = stamp(prepAll(ST), opts).filter((r) => r.t).sort((a, b) => a.t - b.t);
      byDay = d3.group(ALL, (r) => r.day);
      maxN = d3.max(byDay.values(), (v) => v.length) || 1;
      // 最忙的一天：图上和右栏写同一个数，都只数会商（交接不算）
      peak = [...byDay].map(([day, v]) => ({ day, n: v.filter((r) => !r.ho).length })).filter((x) => x.n).sort((a, b) => b.n - a.n)[0] || null;
      clock.set(ALL);
    }
    function setup() {
      svg.attr('aria-label', t('dv.time.name'));
      const r = box.getBoundingClientRect(); BW = Math.max(320, Math.round(r.width)); BH = Math.max(280, Math.round(r.height));
      svg.attr('width', BW).attr('height', BH);
      SPn = span(ALL);
      days = d3.timeDays(SPn.d0, SPn.d1);
      x0 = d3.scaleTime().domain([SPn.d0, SPn.d1]).range([PAD.l, BW - PAD.r]);
      const dayW0 = (BW - PAD.l - PAD.r) / Math.max(1, days.length);
      KMAX = Math.max(3, 480 / dayW0);
      zoom.scaleExtent([1, KMAX]).extent([[0, 0], [BW, BH]]).translateExtent([[0, 0], [BW, BH]]);
      view = target = d3.zoomTransform(svg.node());
      if (view.k > KMAX) { view = target = d3.zoomIdentity; svg.property('__zoom', view); }
    }
    /* 缓动：显示的视角每帧追目标 32%；k 和 x 一起线性插值时，鼠标下的那一天保持不动 */
    function kick() { if (!raf) raf = requestAnimationFrame(tick); }
    function tick() {
      raf = 0; if (!alive) return;
      const a = reduced() ? 1 : 0.32;
      view = new d3.ZoomTransform(view.k + (target.k - view.k) * a, view.x + (target.x - view.x) * a, view.y + (target.y - view.y) * a);
      if (Math.abs(view.k - target.k) < target.k * 2e-4 && Math.abs(view.x - target.x) < 0.25) view = target; else kick();
      render();
    }
    /** 每一列怎么排：每天一行排几个点（c）、点多大（s，最大 11px）、横竖点距（px、py）。同时照顾两件事——点尽量大，
        最忙的那一天尽量占满图区高度的 88%：竖向点距可以比横向略松（最多 1.45 倍），列就能往上长满，不必为了填满把点缩成一串小珠子。
        打分＝点的大小 ×（高度占比 / 85%，到 1 为止）²：只追求点大会让图压在下半截（上面空出三四成），矮于 85% 的按差距扣分。 */
    function pitchFor(innerW, Hp) {
      let best = null;
      for (let c = 1; c <= 60; c++) {
        const rows = Math.ceil(maxN / c), px = innerW / c, s = Math.min(px, Hp * 0.88 / rows, 11), py = Math.min(Hp * 0.88 / rows, s * 1.45);
        const fill = rows * py / Hp, score = s * Math.min(1, fill / 0.85) ** 2;
        if (!best || score > best.score + 1e-6) best = { s, px: Math.min(px, s * 1.3), py, cols: c, score };
        if (innerW / c < 1.5) break;
      }
      return best;
    }
    function render() {
      if (!SPn) return;
      const tk = tok(), xs = view.rescaleX(x0), dayW = xs(d3.timeDay.offset(SPn.d0, 1)) - xs(SPn.d0);
      const base = BH - PAD.b, top = PAD.t, Hp = base - top;
      const vis = days.filter((d) => { const x = xs(d); return x + dayW > -2 && x < BW + 2; });
      // 周末浅底：墨色 2.5%，往上渐渐淡到 0（不再是一整列灰）；够宽时每天之间一条细线
      const we = gBg.selectAll('linearGradient#dvWeG').data([0]).join((e) => { const g = e.append('linearGradient').attr('id', 'dvWeG').attr('x1', 0).attr('y1', 0).attr('x2', 0).attr('y2', 1); g.append('stop').attr('offset', 0); g.append('stop').attr('offset', 0.5); return g; });
      we.selectAll('stop').attr('stop-color', tk.ink1).attr('stop-opacity', (d, i) => (i ? 0.025 : 0));
      gBg.selectAll('rect.we').data(vis.filter((d) => d.getDay() === 0 || d.getDay() === 6), dayKey).join('rect').attr('class', 'we')
        .attr('x', (d) => r2(xs(d))).attr('width', r2(dayW)).attr('y', top - 14).attr('height', Hp + 14).attr('fill', 'url(#dvWeG)');
      gBg.selectAll('line.sep').data(dayW > 56 ? vis : [], dayKey).join('line').attr('class', 'sep').attr('x1', (d) => r2(xs(d)) + 0.5).attr('x2', (d) => r2(xs(d)) + 0.5).attr('y1', top - 14).attr('y2', base).attr('stroke', tk.hair);
      gBg.selectAll('line.base').data([0]).join('line').attr('class', 'base').attr('x1', 0).attr('x2', BW).attr('y1', base + 0.5).attr('y2', base + 0.5).attr('stroke', tk.hair2);
      renderAxis(xs, dayW, vis, base, tk);
      const cards = dayW >= 132;
      if (cards !== (mode === 'cards')) { mode = cards ? 'cards' : 'dots'; gDots.classed('hide', cards); gCards.classed('hide', !cards); hoverR = null; drawHover(); tip.hide(); }
      if (cards) renderCards(xs, dayW, vis, base, Hp, tk); else renderDots(xs, dayW, vis, base, Hp, tk);
      drawHover();
    }
    function renderAxis(xs, dayW, vis, base, tk) {
      const every = dayW >= 46 ? 1 : dayW >= 23 ? 2 : dayW >= 6.6 ? 7 : 14;
      const showWk = dayW >= 74, tickTxt = (d) => (showWk ? `${d.getDate()} ${dWk(d)}` : String(d.getDate()));
      // 刻度：只写整个落在图里的（被左右边缘切掉一半的不写）
      const ticks = vis.filter((d) => (every <= 2 ? d3.timeDay.count(SPn.d0, d) % every === 0 : d.getDay() === 1 && (every === 7 || Math.round(d3.timeDay.count(SPn.d0, d) / 7) % 2 === 0)))
        .filter((d) => { const x = xs(d) + dayW / 2, w = textW(tickTxt(d), 10.5) / 2; return x - w >= 2 && x + w <= BW - 2; });
      gAx.selectAll('text.dd').data(ticks, dayKey).join('text').attr('class', 'dd').attr('text-anchor', 'middle').attr('x', (d) => r2(xs(d) + dayW / 2)).attr('y', base + 17)
        .attr('fill', (d) => (dayKey(d) === dayKey(new Date()) ? tk.accent : tk.ink3)).text(tickTxt);
      // 月份：写在这个月第一个刻度下面一行，和刻度的文字左对齐（不和日期挤在一行）；两个月挨太近时丢掉左边那个
      const placed = [];
      for (const d of ticks) {
        if (placed.length && placed[placed.length - 1].mo === d.getMonth()) continue;
        const x = Math.max(4, xs(d) + dayW / 2 - textW(tickTxt(d), 10.5) / 2), o = { d, x, mo: d.getMonth(), w: textW(dMonth(d), 11, 650) };
        if (placed.length && x - placed[placed.length - 1].x < placed[placed.length - 1].w + 10) placed.pop();
        placed.push(o);
      }
      gAx.selectAll('text.mo').data(placed, (o) => dayKey(o.d)).join('text').attr('class', 'mo').attr('x', (o) => r2(o.x)).attr('y', base + 34).attr('fill', tk.ink2).text((o) => dMonth(o.d));
    }
    function renderDots(xs, dayW, vis, base, Hp, tk) {
      gCards.selectAll('*').remove(); cardSig = '';
      const innerW = Math.max(2, dayW * (dayW > 26 ? 0.78 : 0.9));
      const { s, px, py, cols } = pitchFor(innerW, Hp - 22);
      const dd = Math.max(1.6, s * 0.76), items = [];
      for (const d of vis) {
        const list = byDay.get(dayKey(d)); if (!list) continue;
        const gx = xs(d) + (dayW - cols * px) / 2;
        list.forEach((r, i) => items.push({ r, x: gx + (i % cols) * px + px / 2, y: base - 3 - Math.floor(i / cols) * py - py / 2 }));
      }
      const sel = gDots.selectAll('g.it').data(items, (o) => o.r.i);
      sel.exit().remove();
      const en = sel.enter().append('g').attr('class', 'it');
      en.append('rect');
      const all = en.merge(sel).attr('transform', (o) => `translate(${r2(o.x)},${r2(o.y)})`);
      en.call(graphButton, (o) => titleOf(o.r, opts), (ev, o) => opts.open?.(o.r.i));
      if (en.empty() && !sel.exit().empty()) roveStop(svg.node());
      // 点：实心、不描边；出错＝点外一圈 0.8px 红色细环（和星图同一个记号），点太小时环贴近一点，不碰到邻居
      const ringR = dd / 2 + (dd > 3.4 ? ERR_GAP : 0.7) + ERR_W / 2;
      all.selectAll('circle.er').data((o) => o.r.bad ? [o] : []).join('circle').attr('class', 'er').attr('fill', 'none')
        .attr('r', r2(ringR)).attr('stroke', stat('critical')).attr('stroke-width', ERR_W);
      const shape = (s) => s.select('rect').attr('x', -dd / 2).attr('y', -dd / 2).attr('width', dd).attr('height', dd).attr('rx', dd / 2).attr('fill', (o) => colorOf(o.r.cls));
      if (Math.abs(dd - lastDD) > 0.01) { shape(all); lastDD = dd; } else if (!en.empty()) shape(en);
      DOT = { px, py, cols, dd, xs, dayW, base };
      // 最忙的一天：在那一列顶上标一下
      const pk = peak && vis.find((d) => dayKey(d) === peak.day), pt = t('dv.time.peak', { n: num(peak?.n) }), half = textW(pt, 11, 600) / 2 + 6;
      const pd = pk ? [{ x: clamp(xs(pk) + dayW / 2, half, BW - half), y: base - 3 - Math.ceil(byDay.get(peak.day).length / cols) * py - 9 }] : [];
      const pg = gTop.selectAll('g.peak').data(pd).join((e) => { const g = e.append('g').attr('class', 'peak'); g.append('text'); return g; });
      pg.attr('transform', (o) => `translate(${r2(o.x)},${r2(o.y)})`).select('text').attr('text-anchor', 'middle').attr('fill', tk.ink2).text(pt);
      dotMarks(items.filter((o) => odd(o.r)), tk);
    }
    /** 点图里的状态记号：成员的颜色，代替原来的点；点挤得比记号还密时，底下垫一块底色。在跑的那几个叠在图上面，会动 */
    const markR = () => Math.max(4.8, DOT.dd / 2 + 0.6);
    function dotMarks(items, tk) {
      gDots.selectAll('g.it').classed('odd', (o) => odd(o.r));
      const r = markR(), tight = Math.min(DOT.px, DOT.py) < r * 2 + 1, g = gMarks.selectAll('g.mk').data(items, (o) => o.r.i).join((e) => { const g = e.append('g').attr('class', 'mk'); g.append('circle'); g.append('g'); return g; });
      g.attr('transform', (o) => `translate(${r2(o.x)},${r2(o.y)})`).style('color', (o) => colorOf(o.r.cls));
      g.select('circle').attr('r', tight ? r2(r + 0.8) : 0).attr('fill', tk.s1);
      g.select('g').html((o) => (o.r.st === 'run' ? '' : glyphHTML(o.r.st, r2(r))));
      putMarks(items.filter((o) => o.r.st === 'run').map((o) => ({ key: o.r.i, x: o.x, y: o.y, size: r2(r * 2.5), col: colorOf(o.r.cls) })));
    }
    /** 卡片第二行：时间 · 谁 · 用时；没写完、没写成的写状态。放不下时先不写是谁（左边那条颜色就是），状态总要写全 */
    function cardMeta(g, r) {
      const room = CW - 26 - (r.bad || odd(r) ? 20 : 0), at = dHM(r.t) + ' · ', who = clsName(r.cls, r.np) + ' · ', d = durOf(r), tag = tagOf(r);
      const long = r.bad ? word('error') : tag ? tag + ' ' + d : d, short = r.bad || !(r.ho && tag) ? (r.bad ? long : d) : tag, took = r.bad && d ? d + ' · ' : '';
      const [head, tail] = [[at + who + took, long], [at + who, short], [at + took, long], [at, short]].find(([a, b]) => textW(a + b, 11, 600) <= room) || ['', short];
      const mt = g.select('text.m').attr('x', -CW / 2 + 16).attr('y', 12).attr('fill', tok().ink3); mt.selectAll('tspan').remove();
      mt.append('tspan').text(head);
      const tl = mt.append('tspan').text(tail);
      if (r.bad || going(r)) tl.attr('font-weight', 600).style('fill', `var(--st-${r.bad ? 'fail' : 'run'})`);
    }
    function renderCards(xs, dayW, vis, base, Hp, tk) {
      gDots.selectAll('*').remove(); gMarks.selectAll('*').remove(); lastDD = -1; gTop.selectAll('g.peak').remove(); DOT = null;
      const ch = 38, gap = 5, cw = Math.min(dayW - 14, 380), fit = Math.max(2, Math.floor((Hp - 4) / (ch + gap)));
      const items = [], more = [];
      for (const d of vis) {
        const list = byDay.get(dayKey(d)); if (!list) continue;
        const cx = xs(d) + dayW / 2, shown = list.length > fit ? list.slice(-(fit - 1)) : list;
        shown.forEach((r, i) => items.push({ r, x: cx, y: base - 6 - ch / 2 - i * (ch + gap) }));
        if (list.length > fit) more.push({ day: dayKey(d), list, x: cx, y: base - 6 - ch / 2 - (fit - 1) * (ch + gap), n: list.length - shown.length });
      }
      CW = cw;
      const sig = r2(cw) + '|' + lang() + '|' + THEME;
      const sel = gCards.selectAll('g.it').data(items, (o) => o.r.i);
      sel.exit().remove();
      const en = sel.enter().append('g').attr('class', 'it card');
      en.append('rect').attr('class', 'bg'); en.append('rect').attr('class', 'bar'); en.append('text').attr('class', 't'); en.append('text').attr('class', 'm'); en.append('g').attr('class', 'mk');
      const all = en.merge(sel).attr('transform', (o) => `translate(${r2(o.x)},${r2(o.y)})`);
      (sig !== cardSig ? all : en).each(function (o) {
        const g = d3.select(this), r = o.r, x = -cw / 2, mk = r.bad || odd(r);
        g.select('rect.bg').attr('x', x).attr('y', -ch / 2).attr('width', cw).attr('height', ch).attr('rx', 10).attr('fill', tk.s2).attr('stroke', r.bad ? stat('critical') : tk.hair2).attr('stroke-width', r.bad ? 1.2 : 1);
        g.select('rect.bar').attr('x', x + 6).attr('y', -ch / 2 + 8).attr('width', 3).attr('height', ch - 16).attr('rx', 1.5).attr('fill', colorOf(r.cls));
        g.select('text.t').attr('x', x + 16).attr('y', -2.5).attr('fill', tk.ink1).text(fitText(titleOf(r, opts), cw - 26 - (mk ? 20 : 0), 12, 600));
        g.classed('ho-run', r.hs === 'running').classed('ho-none', r.hs === 'unanswered').classed('live', going(r)).classed('pend', odd(r) && !going(r));
        g.select('g.mk').attr('transform', `translate(${r2(cw / 2 - 16)},0)`).html(mk && r.st !== 'run' ? glyphHTML(r.st, 5.6) : '');
        cardMeta(g, r);
      });
      putMarks(items.filter((o) => o.r.st === 'run').map((o) => ({ key: o.r.i, x: o.x + cw / 2 - 16, y: o.y, size: 14, col: 'var(--st-run)' })));
      cardSig = sig;
      const openCard = (ev, o) => opts.open?.(o.r.i);
      all.call(graphButton, (o) => titleOf(o.r, opts), openCard).on('pointerenter', (ev, o) => { tip.show(recTip(o.r), ev); }).on('pointermove', (ev) => tip.move(ev)).on('pointerleave', () => tip.hide()).on('click', openCard);
      const mg = gCards.selectAll('g.more').data(more, (o) => o.day).join((e) => { const g = e.append('g').attr('class', 'more'); g.append('rect'); g.append('text'); return g; });
      mg.attr('transform', (o) => `translate(${r2(o.x)},${r2(o.y)})`);
      mg.select('rect').attr('x', -cw / 2).attr('y', -ch / 2).attr('width', cw).attr('height', ch).attr('rx', 10).attr('fill', inkA(dark() ? 0.07 : 0.045)).attr('stroke', tk.hair);
      mg.select('text').attr('text-anchor', 'middle').attr('dy', '0.35em').attr('fill', tk.ink2).text((o) => { const full = t('dv.time.more', { n: num(o.n) }); return textW(full, 11.5, 600) <= cw - 20 ? full : fitText(t('dv.time.moreShort', { n: num(o.n) }), cw - 16, 11.5, 600); });
      const moreDay = (ev, o) => showDay(o.day, o.list, ev.currentTarget);
      mg.call(graphButton, (o) => `${o.day} · ${t('dv.time.more', { n: num(o.n) })}`, moreDay).on('click', moreDay);
    }
    function recTip(r) {
      return tipHTML({ title: clip(titleOf(r, opts), 46), value: whenHTML(r), rows: [[colorOf(r.cls), clsName(r.cls, r.np), esc(kindOf(r))]], sub: r.topic ? r.topic.name : r.proj ? r.proj.title : '', warn: r.bad ? word('error') : '' });
    }
    function dayTip(day, list) {
      const d = calendarDay(day), by = d3.rollups(list, (v) => v.length, (r) => r.cls), order = [...memberOrder(list.map((r) => r.cls)), 'debate', 'other'];
      by.sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
      return tipHTML({ title: `${dMD(d)} ${dWk(d)}`, value: countHTML(list), rows: by.map(([c, n]) => [colorOf(c), c === 'debate' ? t('dv.debate') : clsName(c), num(n)]) });
    }
    let selectedDay = '', dayOpener = null;
    function showDay(day, list, opener, refresh = false) {
      selectedDay = day; dayOpener = opener;
      const d = calendarDay(day);
      opts.inspect(inspBlock(`${dMD(d)} ${dWk(d)} · ${countText(list)}`, list.slice().reverse().map((r) => recRow(r, opts)).join(''), `<button class="dv-clear" type="button" data-dv-back>${esc(t('dv.back'))}</button>`), opener, refresh);
    }
    /* 点模式：按网格直接算出指着的是哪一个点（不用逐个点比较） */
    function hitDot(px, py) {
      if (!DOT) return null;
      const d = d3.timeDay.floor(DOT.xs.invert(px)), key = dayKey(d), list = byDay.get(key);
      if (!list) return { day: key, list: null };
      const gx = DOT.xs(d) + (DOT.dayW - DOT.cols * DOT.px) / 2, col = Math.floor((px - gx) / DOT.px), row = Math.floor((DOT.base - 3 - py) / DOT.py);
      const i = row * DOT.cols + col;
      if (col >= 0 && col < DOT.cols && row >= 0 && i < list.length) return { day: key, list, r: list[i], x: gx + col * DOT.px + DOT.px / 2, y: DOT.base - 3 - row * DOT.py - DOT.py / 2 };
      return { day: key, list };
    }
    function drawHover() {
      const h = mode === 'dots' && hoverR && DOT ? [hoverR] : [];
      gTop.selectAll('circle.hv').data(h).join('circle').attr('class', 'hv').attr('fill', 'none').attr('stroke', tok().ink1).attr('stroke-width', 1.5)
        .attr('cx', (o) => r2(o.x)).attr('cy', (o) => r2(o.y)).attr('r', (o) => r2(odd(o.r) ? markR() + 2.6 : DOT.dd / 2 + 3)).style('pointer-events', 'none');
    }
    svg.on('pointermove', (ev) => {
      if (mode !== 'dots') return;
      const [px, py] = d3.pointer(ev, svg.node()), h = hitDot(px, py);
      if (h && h.r) { hoverR = h; drawHover(); svg.style('cursor', 'pointer'); tip.show(recTip(h.r), ev); return; }
      hoverR = null; drawHover(); svg.style('cursor', null);
      if (h && h.list && py < BH - PAD.b && py > PAD.t - 16) tip.show(dayTip(h.day, h.list), ev); else tip.hide();
    });
    svg.on('pointerleave', () => { hoverR = null; drawHover(); tip.hide(); });
    svg.on('click', (ev) => {
      if (ev.defaultPrevented || mode !== 'dots') return;
      const [px, py] = d3.pointer(ev, svg.node()), h = hitDot(px, py);
      if (h && h.r) { if (opts.open) opts.open(h.r.i); } else if (h && h.list) showDay(h.day, h.list, gDots.selectAll('g.it').filter(o => o.r.day === h.day).node() || svg.node());
    });
    function refreshInspector() {
      if (!byDay.has(selectedDay)) return inspectDefault();
      const opener = dayOpener?.isConnected ? dayOpener : svg.selectAll('g.more,g.it').filter(o => (o.day || o.r?.day) === selectedDay).node() || svg.node();
      showDay(selectedDay, byDay.get(selectedDay), opener, true);
    }
    function inspectDefault() {
      selectedDay = ''; dayOpener = null;
      const by = d3.rollups(ALL, (v) => v.length, (r) => r.cls), order = [...memberOrder(ALL.map((r) => r.cls)), 'debate', 'other'];
      by.sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]));
      const real = ALL.filter((r) => !r.ho), nd = new Set(real.map((r) => r.day)).size;
      const errN = ALL.filter((r) => r.bad).length;
      opts.inspect(inspBlock(t('dv.legend.who'), legendHTML([...by.map(([c, n]) => [cssColor(c), c === 'debate' ? t('dv.debate') : clsName(c), num(n)]), ...(errN ? [[tok().ink4, word('error'), num(errN), 'err']] : []), ...stateItems(ALL)], 'dot'))
        + inspBlock(t('dv.time.pace'), bigHTML([[num(nd), t('dv.time.daysOn')], [num(real.length / Math.max(1, nd), { maximumFractionDigits: 1 }), t('dv.time.perDay')], [num(peak ? peak.n : 0), peak ? t('dv.time.peakDay', { d: dMD(calendarDay(peak.day)) }) : '']])));
    }
    const offInsp = inspClicks((e) => { if (e.target.closest('[data-dv-back]')) inspectDefault(); });
    let firstRO = true;
    const ro = new ResizeObserver(() => { if (firstRO) { firstRO = false; return; } clearTimeout(ro.t); ro.t = setTimeout(() => { svg.property('__zoom', d3.zoomIdentity); setup(); lastDD = -1; cardSig = ''; render(); }, 120); });
    ro.observe(box);
    remodel(); setup(); render(); inspectDefault(); describe(host, svg.node(), t('dv.time.how') + ' ' + t('dv.marks.how'));
    return {
      destroy() { alive = false; clock.stop(); cancelAnimationFrame(raf); ro.disconnect(); offInsp(); tools.destroy(); host.innerHTML = ''; host.classList.remove('dv-time'); },
      update(st) { ST = st; remodel(); setup(); repaint(); },
      remodel,
      retheme() { svg.attr('aria-label', t('dv.time.name')); tools.refresh(); lastDD = -1; cardSig = ''; render(); refreshInspector(); describe(host, svg.node(), t('dv.time.how') + ' ' + t('dv.marks.how')); },
      zoomTo(k, day) { const x = day ? x0(calendarDay(day)) : BW / 2; svg.call(zoom.transform, d3.zoomIdentity.translate(BW / 2, 0).scale(k).translate(-x, 0)); },
      get k() { return view.k; },
    };
  }

  /* ═══════════════════ 节奏轨道 · 一场会商的回放 ═══════════════════
     每条线对应一次阅读。交叉质询读其他各方上一轮的回答，主持总结读每一方所有轮次的发言。单问分别传递问题和回答。 */
  const EV_KEY = { a: 'a', r: 'r', w: 'w', m: 'm', c: 'c', f: 'f', t: 't', x: 'x', E: 'x', F: 'F', '?': 'o' };
  function rhythm(host, stats, opts) {
    let ST = stats, ALL = prep(ST), alive = true;
    host.innerHTML = ''; host.classList.add('dv-rhythm');
    const bar = div('rh-bar', host);
    const body = div('rh-body', host), box = div('dv-canvas dv4-hfade', body), events = div('rh-events', body);
    const svg = d3.select(box).append('svg').attr('class', 'dv-svg dv4-rh').attr('role', 'group');
    const cv = document.createElement('canvas'); cv.className = 'dv-particles'; cv.style.left = '0'; box.appendChild(cv);
    const marks = div('rh-marks', box);   // 会呼吸的记号叠在图上面：动画加在图里面的图形上，浏览器每帧都要重画整张图
    const tip = makeTip(host);
    let cur = null, M = null, flowsP = [], raf = 0, SW = 0, SH = 0;
    /* 窄屏（手机）上图比框宽、要横着滚：轨道的名字贴在左边不动（laneG 跟着 scrollLeft 平移，底下垫一层底色）；右沿渐隐提示还能往右滚；
       回放时视野跟着播放头走（follow），停下时露出结论（进行中的停在当前阶段）；用户自己一碰就不再跟。 */
    let PL = null, follow = false, laneG = null, laneBg = null, drawnId;
    let layoutTimer = 0, layoutAfter = 0, boxWidth = 0, boxHeight = 0;
    function onScroll() {
      const sl = box.scrollLeft;
      if (laneG) { laneG.attr('transform', sl > 0 ? `translate(${r2(sl)},0)` : null); laneBg.style('opacity', sl > 1 ? 1 : 0); }
      marks.style.clipPath = sl > 1 && PL ? `inset(0 0 0 ${r2(sl + PL.L)}px)` : '';   // 不盖住固定的姓名栏
      scrollFade(box, 'r');
    }
    box.addEventListener('scroll', onScroll, { passive: true });
    for (const ev of ['pointerdown', 'wheel', 'touchstart']) box.addEventListener(ev, () => { follow = false; }, { passive: true });
    const av = (e) => Mem().avatar(e, 'normal');
    /** 可选的场次：正在进行的在前（在写 → 正在启动 → 排队 → 交出去还没回来的）；最近的记录里去掉正在进行的那几场（同一场不出现两枚芯片） */
    function choices() {
      const rows = (opts.live && opts.live()) || [], sort = W.NowState?.sortLive, live = sort ? sort(rows, orderOf) : rows, ids = new Set(live.map((x) => x.id));
      return { live, recent: ALL.filter((r) => r.real.length && !ids.has(r.i)).slice(0, 14) }; }
    /** 实况里哪几行、各是什么状态：变了才重画芯片行 */
    const chipSig = (live) => JSON.stringify(live.map((x) => [x.id, x.title, stateOf(x)]));
    /** 芯片上的身份记号：选中的芯片是强调色底，辩论的空心圈不写颜色、跟着字色（--on-accent）走，否则和底色几乎一样；成员的实心点保持身份色 */
    function chipDot(cls, on) { return isDebate(cls) ? `<i class="db"${on ? '' : ` style="color:${cssColor('debate')}"`}></i>` : `<i style="background:${cssColor(cls)}"></i>`; }
    /** 芯片行：截到 20 个字宽，完整标题和时间写在 title / aria-label；截短后一样的几枚在尾部加一小段 --ink3 的区分：
        回答方不同写回答方，同一天不同时刻写时刻，不同天写日期（都一样就写日期加时刻）；选中状态写在 aria-pressed（.on 留给旧的样式和测试） */
    let liveChoices = '';
    /** 芯片前的状态记号（静止的那一版）。好好结束的不带记号，仍写是谁 */
    const chipMark = (st) => { const g = W.NowState?.glyph(st); return g ? `<svg class="rh-st" width="13" height="13" viewBox="-8 -8 16 16" aria-hidden="true">${g}</svg>` : ''; };
    function renderBar() {
      const { live, recent } = choices(), items = [];
      liveChoices = chipSig(live);
      const row = (x, o) => { const st = stateOf(x); items.push({ label: x.title, cls: liveCls(x), np: x.engines?.length, st: MARK[st], word: say(st), ...o }); };
      if (cur?.live && !live.some(x => x.id === cur.id) && !recent.some(r => r.i === cur.id)) row(cur.live, { id: cur.id, on: true });
      if (cur && cur.rec && !recent.includes(cur.rec)) recent.unshift(cur.rec);
      for (const x of live) row(x, { id: 'live:' + x.id, on: !!cur && cur.id === x.id, at: x.started ? new Date(x.started) : null, live: true });
      for (const r of recent) { const end = endOf(r); items.push({ id: r.i, label: titleOf(r, opts), cls: r.cls, np: r.np, on: !!cur && cur.id === r.i, at: r.t, st: end?.st, word: end ? say(end.key) : '' }); }
      for (const it of items) it.short = clip(it.label, 20);
      for (const g of d3.group(items, (it) => it.short).values()) {
        if (g.length < 2) continue;
        const uniq = (f) => new Set(g.map(f)).size === g.length, at = (it) => it.at || new Date(0);
        const tag = uniq((it) => it.cls) ? (it) => clsName(it.cls, it.np)
          : uniq((it) => dayKey(at(it))) ? (it) => dMDn(at(it))
          : uniq((it) => dMDn(at(it)) + dHM(at(it))) && new Set(g.map((it) => dayKey(at(it)))).size === 1 ? (it) => dHM(at(it))
          : (it) => `${dMDn(at(it))} ${dHM(at(it))}`;
        for (const it of g) it.tm = tag(it);
      }
      const chip = (it) => { const full = [it.word, it.label, it.at ? `${dMD(it.at)} ${dHM(it.at)}` : ''].filter(Boolean).join(' · ');
        return `<button type="button" class="rh-chip${it.on ? ' on' : ''}" data-id="${esc(it.id)}" aria-pressed="${it.on}" title="${esc(full)}" aria-label="${esc(full)}">${(it.st && chipMark(it.st)) || chipDot(it.cls, it.on)}${it.live ? `<b class="rh-live" data-st="${it.st || ''}">${esc(it.word)}</b>` : ''}${esc(it.short)}${it.tm ? `<span class="tm">${esc(it.tm)}</span>` : ''}</button>`; };
      const keep = bar.querySelector('.rh-chips'), sl = keep ? keep.scrollLeft : 0;
      const playingFocus = document.activeElement === bar.querySelector('.rh-play');
      if (!paintControls(bar, `<div class="rh-chips dv4-hfade" role="group" aria-label="${esc(t('dv.rh.pick'))}">${items.map(chip).join('')}</div><button type="button" class="ibtn lbl rh-play"><span class="go">${ICON.play}${esc(t('dv.rh.replay'))}</span><span class="halt">${ICON.stop}${esc(t('dv.rh.stop'))}</span></button>`)) return;
      if (playingFocus) bar.querySelector('.rh-play').focus({preventScroll:true});
      const ch = bar.querySelector('.rh-chips'); ch.scrollLeft = sl;
      ch.addEventListener('scroll', () => scrollFade(ch), { passive: true });
      ch.addEventListener('wheel', (e) => { if (Math.abs(e.deltaY) > Math.abs(e.deltaX) && ch.scrollWidth > ch.clientWidth) { ch.scrollLeft += e.deltaY; e.preventDefault(); } }, { passive: false });
      const on = ch.querySelector('.rh-chip.on'), at = on ? on.offsetLeft - ch.offsetLeft : 0, clear = 40;   // 两端渐隐 32px：选中的那枚要整个露在渐隐外面
      if (on && (at < ch.scrollLeft + clear || at + on.offsetWidth > ch.scrollLeft + ch.clientWidth - clear)) ch.scrollLeft = at - clear;
      scrollFade(ch);
    }
    const liveCls = (x) => x.kind === 'debate' ? 'debate' : Mem().get(x.engines?.[0])?.id || 'other';
    bar.addEventListener('click', (e) => { const c = e.target.closest('.rh-chip'); if (c) { pick(c.dataset.id); return; } if (e.target.closest('.rh-play')) draw(!host.classList.contains('rh-playing')); });
    /** 打开一场总是静止、全亮，只有按「回放」才播。fresh＝用户自己点的；数据刷新时（false）不打断正在播的回放 */
    function pick(id, fresh = true) {
      const { live, recent } = choices();
      const key = id?.replace(/^live:/, ''), x = key && live.find((y) => y.id === key);
      const rec = key && !x && ALL.find((y) => y.i === key);
      // 实况先结束、统计稍后到达时，仍留在当前场次。
      if (cur?.live && cur.id === key && !x && (!rec || (!rec.sr && ['running','queued'].includes(rec.s)))) {
        renderBar(); return;
      }
      const replaying = !fresh && cur?.id === key && (x || rec) && (PL?.paused ?? performance.now()) < layoutAfter;
      cur = x ? { id:key, live:x } : rec ? { id:key, rec } : first(live, recent);
      renderBar();
      if (replaying) scheduleLayout(); else draw(false);
    }
    const memId = (e) => { const m = Mem().get(e); return m ? m.id : e || null; };
    /* 实况一律照 now 画（council.job_now 算好的：阶段、第几轮、每个席位在做什么），这里不再推断；没有 now 的旧记录只画它自己的状态，不猜谁在写。
       状态的键和说法都是 状态.js 的：queued / running / … 是一场会商，guest.out / guest.writing / … 是交给 Muse 的那一份。 */
    const OVER = ['done', 'error', 'interrupted', 'stopped'], SEATS = 'abcdefgh';
    const MARK = { queued: 'queue', running: 'run', starting: 'start', done: 'done', error: 'fail', interrupted: 'stop', stopped: 'stop', unknown: 'unknown',
      'guest.out': 'out', 'guest.writing': 'run', 'guest.late': 'out', 'guest.returned': 'done', 'guest.failed': 'fail' };
    const say = (key, v) => W.NowState?.word(key, lang(), v) || '';
    const oneLine = (s) => String(s || '').replace(/\s+/g, ' ').trim().slice(0, 240);
    /** 交接的那一份；z 是结束的时刻（服务端的秒）。实况给的是这台电脑看到它带回的时刻 left（毫秒） */
    const guestOf = (x) => { const g = x.guest; return g ? (g.z || !g.left ? g : { ...g, z: (g.left + (W.NowState?.Feed.skew || 0)) / 1000 }) : x.handoff ? { id: x.engines?.[0], state: x.returned ? 'returned' : 'out', since: x.started / 1000, from: x.asker } : null; };
    /** 从名单里消失以后：面板那份记录写着怎么结束的就用它；还没写到就先停住（settling），不能接着动 */
    function nowOf(x) {
      if (!x.ended) return x.now || null;
      const late = opts.lookup?.(x.id) || {}, own = late.now;
      if (own && own.state !== 'running' && own.state !== 'starting') return own;
      const state = late.sr ? (late.sr === 'exited' ? 'interrupted' : 'unknown') : OVER.includes(late.state) ? late.state : 'settling';
      return { ...x.now, state };
    }
    const stateOf = (x) => { const g = guestOf(x); return g ? 'guest.' + g.state : nowOf(x)?.state || (x.state === 'queued' ? 'queued' : 'running'); };
    const orderOf = (x) => { const g = guestOf(x); return g ? { state: g.state === 'writing' ? 'running' : 'out', began: g.since } : x.now || { state: x.state }; };
    /** 没指定看哪一场：在写的、正在启动的、排队的 → 刚结束的（3 分钟内，不分辩论还是单问）→ 交出去还没回来的 → 最近一场有完整轮次的辩论 → 最近一条 */
    function first(live, recent) {
      const over = (x) => { const g = guestOf(x); return g ? ['returned', 'failed'].includes(g.state) : OVER.includes(nowOf(x)?.state); };
      const busy = live.find((x) => (guestOf(x) ? guestOf(x).state === 'writing' : !over(x)));
      if (busy) return { id: busy.id, live: busy };
      const now = (W.NowState?.Feed || Date).now(), ends = [...live.filter(over).map((x) => [guestOf(x)?.z ?? x.now?.since, { id: x.id, live: x }]),
        ...recent.map((r) => { const n = opts.lookup?.(r.i)?.now; return [OVER.includes(n?.state) ? n.since : r.sec != null && r.t ? +r.t / 1000 + r.sec : null, { id: r.i, rec: r }]; })];
      const fresh = d3.greatest(ends.filter(([at]) => at && now - at * 1000 < 180000), ([at]) => at), out = live.find((x) => guestOf(x)?.state === 'out');
      const r = ALL.find((x) => x.k === 'debate' && Array.isArray(x.al) && x.al.length > 1) || recent[0];
      return fresh ? fresh[1] : out ? { id: out.id, live: out } : r ? { id: r.i, rec: r } : null;
    }
    /** 重画的依据：阶段、轮数、谁在什么状态。时间、正在读什么每秒只改字（tickLive） */
    const shape = (x) => { const n = x.now, g = guestOf(x); return JSON.stringify([x.ended, x.state, x.step, x.mod, g && [g.state, g.z], n && [n.state, n.phase, n.round, n.rounds, n.wrapping, n.ahead,
      (n.seats || []).map((s) => [s.seat, s.id, s.state, s.since, s.stance])]]); };
    const debateCols = (rounds, mod, verify) => [t('dv.rh.c.indep'), ...d3.range(1, rounds + 1).map((i) => t('dv.rh.c.cross', { n: i })), ...(mod ? [t('dv.rh.c.sum')] : []), ...(verify ? [t('dv.rh.c.verify')] : [])];
    /** 辩论的轨道：各方、主持人；没有主持人又要核验时，核验由系统做，自己占一行 */
    const debateLanes = (es, mod, verify, stance) => [...es.map((e, i) => ({ e, role: party(i), side: stance?.[SEATS[i]] })), ...(mod ? [{ e: mod, role: t('dv.rh.mod'), mod: true }] : verify ? [{ e: null, role: t('dv.rh.sys'), sys: true }] : [])];
    /** 节点：st 是记号（done / run / start / queue / out / stop / fail / unknown），run 只在真的在写时为真——只有它会动；sid 是席位，时间和正在做的事从 now 里取 */
    const note = (li, c, st, o) => ({ li, c, st, done: st === 'done', run: false, fail: st === 'fail' || st === 'stop', interrupted: st === 'stop', ...o });
    function model() {
      return !cur ? null : cur.live ? (guestOf(cur.live) ? guestModel(cur.live, guestOf(cur.live)) : liveModel(cur.live)) : recModel(cur.rec);
    }
    function liveModel(x) {
      const now = nowOf(x), state = stateOf(x), going = state === 'running', over = OVER.includes(state), rec = ALL.find((r) => r.i === x.id), debate = x.kind === 'debate';
      const seat = Object.fromEntries((now?.seats || []).map((s) => [s.seat, s])), es = (x.engines || []).map(memId), mod = memId(x.mod || seat.mod?.id);
      const why = over ? oneLine(opts.lookup?.(x.id)?.error) : '', base = { title: x.title, live: true, going, state, debate, now, vr: rec?.vr || [], queued: state === 'queued', end: over && state !== 'done' ? { st: MARK[state], key: state, why } : null };
      // 一个席位画成什么：在写（会动）、正在启动、排队、还没轮到；结束时还没写完的，停在原地（整场出错的算没答上）
      const halt = state === 'error' ? 'fail' : 'stop', markOf = (s) => ({ write: going || state === 'settling' ? 'run' : state === 'unknown' ? 'unknown' : state === 'starting' ? 'start' : halt, start: over ? halt : 'start', wait: state === 'queued' ? 'queue' : 'wait' })[s] || s;
      const notes = [], todo = [], put = (li, c, sid, o) => {
        const st = markOf(o?.as || seat[sid]?.state || 'wait');
        if (st === 'wait') { if (!over) todo.push({ li, c }); } else notes.push(note(li, c, st, { sid, run: st === 'run' && going, why, ...(st === 'done' ? o : { seq: o?.seq, conclusion: o?.conclusion && !['stop', 'fail'].includes(st), verify: o?.verify }) }));
      };
      if (!debate) {
        notes.push(note(0, 0, 'done', { len: rec?.ql }));
        put(1, 1, 'answer', { len: rec?.al, seq: rec?.sq || '' });
        if (state === 'done') notes.push(note(0, 2, 'done', { back: true })); else if (!over) todo.push({ li: 0, c: 2 });
        return { ...base, lanes: [{ e: x.asker ? memId(x.asker) : null, role: t('dv.rh.ask'), asks: true }, { e: es[0], role: t('dv.rh.answer') }], cols: [t('dv.rh.c.ask'), t('dv.rh.c.answer'), t('dv.rh.c.back')], notes, todo, playhead: state === 'done' ? 2 : 1 };
      }
      // 提前收尾、第 1 轮就一致：后面几轮不会再有，只画真的走过的
      const phase = now?.phase, talk = !['summary', 'verify'].includes(phase) && state !== 'done', planned = now?.rounds ?? x.rounds ?? 1;
      const rounds = talk && !now?.wrapping ? Math.max(planned, now?.round || 0) : now?.round ?? (rec?.al?.length ? rec.al.length - 1 : planned);
      const verify = phase === 'verify' || (state === 'done' && !!rec?.vr?.length), cols = debateCols(rounds, mod, verify), lanes = debateLanes(es, mod, verify, Object.fromEntries((now?.seats || []).map((s) => [s.seat, s.stance])));
      const at = phase === 'cross' ? now.round || 1 : phase === 'summary' ? rounds + 1 : verify || state === 'done' ? cols.length - 1 : 0, last = talk ? at : rounds;
      const onward = !over && !(talk && es.some((_, li) => seat[SEATS[li]]?.state === 'fail'));   // 有人没答上，这一轮完了就停，不会再往后走
      for (let c = 0; c <= rounds; c++) es.forEach((_, li) => {
        const said = { len: rec?.al?.[c]?.[li], ds: rec?.ds?.[c]?.[li] };
        if (c < last || (c === last && !talk)) put(li, c, SEATS[li], { as: 'done', ...said }); else if (c === at && now) put(li, c, SEATS[li], said); else if (onward) todo.push({ li, c });
      });
      if (mod) {
        const li = es.length, said = { conclusion: true, len: rec?.ml, ms: rec?.ms };
        if (phase === 'summary') put(li, rounds + 1, 'mod', said); else if (!talk) put(li, rounds + 1, 'mod', { as: 'done', ...said }); else if (onward) todo.push({ li, c: rounds + 1 });
      }
      if (verify) put(es.length, cols.length - 1, '', { as: state === 'done' ? 'done' : state === 'error' ? 'fail' : 'write', verify: true });
      return { ...base, lanes, cols, notes, todo, rounds, playhead: at };
    }
    /** 交给 Muse 的那一份：交出 → 作答 → 带回。只有回答文件真的在变（writing）才算在写 */
    function guestModel(x, g) {
      const back = g.state === 'returned', lost = g.state === 'failed', st = MARK['guest.' + g.state];
      const notes = [note(0, 0, 'done', { give: true }), note(1, 1, back ? 'done' : lost ? 'out' : st, { run: st === 'run', guest: true })], todo = [];
      if (back || lost) notes.push(note(0, 2, back ? 'done' : 'fail', { back, guest: true })); else todo.push({ li: 0, c: 2 });
      return { title: x.title, live: true, going: st === 'run', state: 'guest.' + g.state, debate: false, guest: g, vr: [], todo, notes, playhead: back || lost ? 2 : 1,
        lanes: [{ e: g.from ? memId(g.from) : null, role: t('dv.rh.h.from'), asks: true }, { e: memId(g.id), role: t('dv.rh.h.guest') }], cols: [t('dv.rh.h.give'), t('dv.rh.h.work'), t('dv.rh.h.back')] };
    }
    function recModel(r) {
      const debate = r.k === 'debate', end = endOf(r), why = end?.why || '', bad = (li, c, st, o) => note(li, c, st, { why, live: st === 'run', ...o });
      const base = { title: titleOf(r, opts), debate, rec: r, end, state: end?.key || 'done', queued: end?.st === 'queue' };
      if (!debate) {
        const app = r.proj?.app || '';
        const asker = Mem().match?.(app) || (/codex/i.test(app) ? 'codex' : /claude/i.test(app) ? 'claude' : /antigravity|gemini/i.test(app) ? 'antigravity' : null);
        const lanes = [{ e: asker, role: t('dv.rh.ask'), app, asks: true }, { e: r.real[0], role: t('dv.rh.answer') }], notes = [note(0, 0, 'done', { len: r.ql })];
        const said = { len: r.al, seq: r.sq || '' }, cols = [t('dv.rh.c.ask'), t('dv.rh.c.answer'), t('dv.rh.c.back')];
        if (!end) notes.push(note(1, 1, 'done', said), note(0, 2, 'done', { back: true }));
        else if (end.st !== 'queue' && r.al != null) { notes.push(note(1, 1, 'done', said), bad(1, 2, end.st)); cols[2] = end.key === 'error' ? t('dv.rh.c.err') : say(end.key); }   // 写了一半才出错：回答在，后面多一格
        else if (end.st !== 'queue') notes.push(bad(1, 1, end.st, { seq: r.sq || '' }));
        return { ...base, lanes, cols, notes };
      }
      const es = (r.e || []).map(memId), mod = r.m ? memId(r.m) : null, al = r.al || [], last = opts.lookup?.(r.i)?.now, check = last?.phase === 'verify';
      // 没写成的席位：统计的 er（[席位, 第几轮]，主持人不写轮数）；不在 er 里又空着的，是停下时还在写的。进程没了的那种，er 里也有只是没写完的，画成中断
      const er = (r.er || []).map(([s, c]) => (s === 'mod' ? null : [SEATS.indexOf(s), c])), lostMod = er.includes(null), lost = er.filter(Boolean);
      const lostAs = (li) => (end?.key === 'interrupted' && !last?.seats?.some((s) => s.seat === (li == null ? 'mod' : SEATS[li]) && s.state === 'fail') ? 'stop' : 'fail');
      const at = Math.max(al.length - 1, d3.max(lost, ([, c]) => c) ?? 0, 0), said = r.ml != null, open = end ? es.map((_, li) => li).filter((li) => al[at]?.[li] == null && al.length && !lost.some(([l, c]) => l === li && c === at)) : [];
      const talk = !!end && !said && !lostMod && (lost.length > 0 || open.length > 0 || !al.length), rounds = talk ? Math.max(at, r.rp ?? 0) : Math.max(0, al.length - 1);
      const verify = !!r.vr?.length || (check && !!end), cols = debateCols(rounds, mod, verify), lanes = debateLanes(es, mod, verify), notes = [];
      al.forEach((row, c) => row.forEach((len, li) => { if (len != null && li < es.length) notes.push(note(li, c, 'done', { len, ds: r.ds?.[c]?.[li] ?? null })); }));
      for (const [li, c] of lost) notes.push(bad(li, c, lostAs(li)));
      for (const li of open) notes.push(bad(li, at, end.st));
      if (mod && (said || !end)) notes.push(note(es.length, rounds + 1, 'done', { len: r.ml, conclusion: true, ms: r.ms }));
      if (r.vr?.length) notes.push(note(es.length, cols.length - 1, 'done', { verify: true }));
      if (end && !talk) {   // 发言都齐了才出的事：停在总结，或者总结之后（核验那一格；不知道是不是核验就单独一列）
        if (!said && mod) notes.push(bad(es.length, rounds + 1, lostMod ? lostAs() : end.st));
        else if (check && !r.vr?.length) notes.push(bad(es.length, cols.length - 1, end.st, { verify: true }));
        else if (mod) { cols.push(t('dv.rh.c.err')); notes.push(bad(es.length, cols.length - 1, end.st)); }
      }
      return { ...base, lanes, cols, notes, rounds, vr: r.vr || [], evp: r.evp, evm: r.evm };
    }
    /** 一条记录是怎么停下的（写完了返回 null）：面板那份比统计新，先看它 */
    function endOf(r) {
      const x = opts.lookup?.(r.i) || {}, now = x.now?.state, s = now || x.state || (r.bad ? 'error' : r.s), sr = now ? '' : x.state ? x.sr : r.sr;
      const key = s === 'done' || !s ? 'done' : s === 'error' || s === 'stopped' ? s : sr ? (sr === 'exited' ? 'interrupted' : 'unknown') : MARK[s] ? s : 'unknown';
      return key === 'done' ? null : { key, st: MARK[key], why: oneLine(x.error) };
    }
    /** 节点上那一行：走动的时间 + 正在做的事；底下一行小字是对象，或「5 分钟没动静」。时间从 now 里的时刻算，断线时跟着停住 */
    function saying(n) {
      const ns = W.NowState, now = M.now, g = M.guest, s = now?.seats?.find((x) => x.seat === n.sid) || {};
      const tm = (sec) => { const ms = ns?.since(sec); return ms == null ? '' : ns.clock(ms); };
      if (n.verify) {
        if (n.st === 'done') return { word: M.vr?.length ? tn('dv.rh.sources', M.vr.length) : say('done') };
        const [a, b] = now?.verify || [], check = b ? t('dv.rh.check', { n: `${num(a)}/${num(b)}` }) : say('phase.verify');
        return n.run ? { tm: tm(now.since), word: check } : { word: say(M.state), sub: b ? check : '' };
      }
      if (g && n.guest) {
        const ms = ns?.since(g.since);
        return n.c === 2 ? { word: say('guest.' + g.state) } : n.st === 'done' ? { word: g.z ? fmtDur(g.z - g.since) : say('seat.done') }
          : g.state === 'late' ? { word: say('guest.late') + (ms == null ? '' : ' · ' + ns.span(ms, lang())) } : { tm: g.state === 'failed' ? '' : tm(g.since), word: say(n.run ? 'guest.writing' : 'guest.out') };
      }
      if (n.run) {
        const quiet = (W.Live?.quiet || ns.quietFor)(s), act = s.doing ? W.Live?.act?.(s) || t('panel.event.' + s.doing) : '';   // 和左栏同一个判断、同一句话
        return { tm: tm(s.since), word: act && !act.startsWith('panel.') ? act : say('seat.write'), sub: quiet ? say('quiet', { t: ns.span(quiet, lang()) }) : s.what || '', slow: quiet > 0 };
      }
      switch (n.st) {
        case 'done': return { word: n.back ? t('dv.rh.back') : n.give ? t('dv.rh.h.gave') : n.len != null ? tn(n.conclusion ? 'dv.rh.conclLen' : 'dv.rh.len', n.len) : n.conclusion ? t('dv.rh.concl') : n.c === 0 && !M.debate ? t('dv.rh.c.ask') : M.live ? say('seat.done') : '—' };
        case 'start': return { tm: tm(s.since ?? now?.since), word: say('seat.start') };
        case 'queue': return { tm: tm(now?.since), word: say('queued'), sub: now?.ahead ? say('ahead', { n: num(now.ahead) }) : '' };
        case 'fail': return { word: say(n.sid || M.rec ? 'seat.fail' : 'error') };
        case 'run': return { word: say('seat.write') };
        default: return { word: say(M.state) || say('unknown') };
      }
    }
    /** 把那两行写进图里；字没变就不碰。放慢和恢复也在这里换 */
    function write(n) {
      const s = saying(n), sub = s.sub ? fitText(s.sub, n.subW, 12, 500) : '';
      if (n.lab.dataset.v !== s.word) { n.lab.dataset.v = s.word; n.lab.lastChild.data = s.word; }
      if ((n.tmEl.textContent || '') !== (s.tm || '')) n.tmEl.textContent = s.tm || '';
      if (n.gap.data !== (s.tm ? ' ' : '')) n.gap.data = s.tm ? ' ' : '';
      if (n.subEl.textContent !== sub) n.subEl.textContent = sub;
      if (n.mk && n.slow !== !!s.slow) { n.slow = !!s.slow; n.mk.innerHTML = W.NowState.mark(n.slow ? 'slow' : 'run', 20); n.rails?.forEach(e => e.classList.toggle('slow', n.slow)); }
    }
    // 同一场的统计、实时阶段、字体和尺寸变化合并到回放结束后处理。
    function scheduleLayout(delay = 0) {
      clearTimeout(layoutTimer);
      if (PL?.paused != null) { PL.relayout = true; return; }
      layoutTimer = setTimeout(() => draw(false), Math.ceil(Math.max(delay, layoutAfter - performance.now(), 0)));
    }
    function draw(animate) {
      if (!alive) return;
      clearTimeout(layoutTimer); layoutTimer = 0; layoutAfter = 0; cancelAnimationFrame(raf); raf = 0;
      const lastPhase = M?.playhead, same = cur && cur.id === drawnId, focus = svg.node().contains(document.activeElement);
      const stop = same && svg.node().querySelector('.rh-note[tabindex="0"]')?.dataset.key;
      const sl = same ? box.scrollLeft : 0;
      if (!same || animate) body.scrollTop = 0;
      svg.selectAll('*').remove(); marks.replaceChildren(); tip.hide(); events.replaceChildren();
      host.classList.remove('rh-playing');
      cv.hidden = true;
      flowsP = []; laneG = null; PL = null; follow = false;
      M = model();
      const m = M, tk = tok(), narrow = body.clientWidth < 620, compact = body.clientHeight < 460;
      if (!m) {
        svg.attr('width', '100%').attr('height', 144).attr('aria-label', t('dv.rh.none'));
        svg.append('text').attr('x', '50%').attr('y', 76).attr('text-anchor', 'middle').attr('fill', tk.ink2).text(t('dv.rh.none'));
        cv.width = 0; inspectNone(); onScroll(); return;
      }
      if (document.fonts?.status === 'loading') document.fonts.ready.then(() => { if (alive && M === m) scheduleLayout(); });
      const name = l => l.sys ? say('phase.verify') : l.e ? Mem().name(l.e) : l.app || t('dv.rh.you');
      const seat = n => m.lanes[n.li], key = n => `${n.c}:${n.li}`;
      const side = l => { const s = l.side ? t('start.' + l.side) : ''; return s.startsWith('start.') ? '' : s; };   // 立场的叫法和「开一场」里的相同
      const role = l => [l.role, side(l)].filter(Boolean).join(' · ');
      const endpoint = n => [...new Set([name(seat(n)), role(seat(n)), m.cols[n.c]])].join(' · ');
      const concl = m.notes.find(n => n.conclusion), verify = m.notes.find(n => n.verify);
      const paths = [];
      function connect(from, to, chars = to.fail ? null : from.len) {
        paths.push({ from, to, chars, col: colorOf(seat(from).e) });
      }
      if (m.debate) {
        const answers = m.notes.filter(n => !seat(n).mod && !seat(n).sys), byRound = d3.group(answers, n => n.c), sums = m.notes.filter(n => seat(n).mod && !n.verify);
        for (const from of answers) for (const to of byRound.get(from.c + 1) || []) {
          if (from.done && from.li !== to.li) connect(from, to, from.len);   // 没写成的那一格也收到了别人的发言
        }
        // 每一方所有轮次的发言汇到主持人；没有主持人时汇到核验那一行。总结之后才出的错，从前一格接过去
        const end = sums[0] || (verify && !m.lanes.some(l => l.mod) ? verify : null);
        if (sums[1]) connect(verify || sums[0], sums[1]);
        if (end) m.lanes.forEach((l, li) => {
          const mine = answers.filter(n => n.li === li && n.done);
          if (mine.length) connect(mine[mine.length - 1], end, mine.every(n => n.len != null) ? d3.sum(mine, n => n.len) : null);
        });
        if (verify && concl) connect(concl, verify, null);
      } else {
        const [q, a, back] = m.notes;
        if (a) connect(q, a);
        if (back) connect(a, back);
      }
      paths.sort((a, b) => a.to.c - b.to.c);
      drawEvents(m, paths, name, concl);

      // 留出两侧标签的实测宽度。折弯集中在两列之间，交叉的各股错开，姓名栏永远在最上层。
      const pad = narrow ? 16 : 24, size = narrow ? 34 : 40;
      const nameW = d3.max(m.lanes, l => Math.max(textW(name(l), 13, 600), textW(role(l), 12, 500) + (l.mod ? 18 : 0))) || 0;
      const L = Math.ceil(Math.max(narrow ? 122 : 174, pad + size + 10 + nameW + 12));
      const laneH = compact ? 78 : m.lanes.length >= 4 ? 95 : m.debate ? 108 : 132;
      const top = compact ? 42 : 54;
      let minCol = Math.max(m.debate ? 144 : 124, d3.max(m.cols, c => textW(c, 12, 600)) + 24);
      // 在写的那一格按最宽的「时间 + 活动」留位置：每秒换字，列宽不动
      const busyW = Math.max(...['think', 'read', 'search', 'shell', 'edit', 'write', 'sum', 'tool'].map(k => textW(t('panel.event.' + k), 13, 600)), textW(say('seat.write'), 13, 600));
      for (const n of m.notes) {
        const s = saying(n);
        n.label = s.word;
        n.sub = n.ds != null ? t('dv.rh.stance.' + n.ds) : '';
        n.w = Math.ceil(Math.max(54, (s.tm ? textW('88:88 ', 13, 600) : 0) + (n.run && n.sid ? busyW : textW(n.label, 13, n.conclusion ? 700 : 600)), n.sub ? textW(n.sub, 12, 500) + 20 : 0, s.sub && !n.run ? textW(s.sub, 12, 500) : 0));
        minCol = Math.max(minCol, n.w + (n.conclusion ? 6 : m.debate ? 62 : 26));
      }
      const room = (body.clientWidth - L - pad) / m.cols.length;
      if (room < minCol && room > minCol - 20) minCol = room;   // 只差一点点就挤一挤，不为几个像素横滚
      // 手机上先让上一列和当前这一列都露全；放不下时当前列居中，上一列的标签整个收进固定姓名栏后面，不露半个字。
      const space = body.clientWidth - L, at = m.live ? m.playhead : m.end ? d3.max(m.notes, n => n.c) ?? 0 : verify && concl ? verify.c : 0;
      const wide = c => Math.max(textW(m.cols[c], 12, 600), d3.max(m.notes.filter(n => n.c === c), n => n.w) || 0);
      const both = at > 0 && !(verify && concl) && (wide(at - 1) + wide(at)) / 2 + minCol + 28 <= space;
      if (at > 0 && !both && space < minCol * 2) minCol = Math.max(minCol, (space + wide(at - 1)) / 2 + 2);
      const colW = Math.max(Math.ceil(minCol), (space - pad) / m.cols.length);
      const edge = !both && space < colW * 1.65 ? Math.max(0, (space - colW) / 2) : 0;
      const cx = c => Math.round(L + edge + colW * (c + 0.5)), ly = i => top + laneH * (i + 0.5);
      SW = Math.round(L + edge + m.cols.length * colW + Math.max(pad, edge)); SH = top + laneH * m.lanes.length + (compact ? concl?.run ? 24 : 8 : 16);
      svg.attr('width', SW).attr('height', SH).attr('aria-label', m.title).classed('night', dark()).classed('rh-air', !!m.live);
      boxWidth = box.clientWidth; boxHeight = body.clientHeight;
      const surface = `rgb(${tk.s1RGB.join(',')})`;
      svg.append('defs').html(`<linearGradient id="rhLaneFade"><stop stop-color="${surface}"/><stop offset="1" stop-color="${surface}" stop-opacity="0"/></linearGradient>`);
      const g = svg.append('g');
      const label = (parent, cls, x, y, s, anchor = 'middle') => parent.append('text').attr('class', cls)
        .attr('x', x).attr('y', y).attr('dy', '.35em').attr('text-anchor', anchor).text(s);
      const columns = m.cols.map((c, i) => label(g, 'rh-col', cx(i), top / 2, c).node());
      laneG = svg.append('g').attr('class', 'rh-lanes');
      laneBg = laneG.append('g');
      laneBg.append('rect').attr('width', L).attr('height', SH).attr('fill', surface);
      laneBg.append('rect').attr('x', L).attr('width', 12).attr('height', SH).attr('fill', 'url(#rhLaneFade)');
      // 左上角：平时是列名；回放时写「回放」；图里没有哪一格能写明整场状态的（旧记录、读不出来的）写在这里
      const corner = laneG.append('g').attr('transform', `translate(${pad},${top / 2})`), idle = corner.append('g').attr('class', 'rh-idle'), tag = corner.append('g').attr('class', 'rh-tag');
      const end = m.end || (m.live ? { st: MARK[m.state], key: m.state } : null), shown = end?.st && !m.notes.some(n => n.st === end.st) && W.NowState;
      if (shown) {
        idle.append('g').attr('transform', 'translate(7,0)').html(W.NowState.glyph(end.st, 6.4)).append('title').text(end.why || say(end.key));
        label(idle, 'rh-col', 20, 0, say(end.key), 'start');
      } else label(idle, 'rh-col', 0, 0, t('dv.rh.member'), 'start');
      tag.append('path').attr('d', 'M.5 -4.6L8 0L.5 4.6Z'); label(tag, 'rh-col', 14, 0, t('dv.rh.replay'), 'start');
      // 实况：写完的是细线和实心圆点；在写的是带缺口的圈，送话过来的线上有光点流；没开始的是虚线和小空心圆
      const lv = !!m.live;
      m.lanes.forEach((l, i) => {
        const y = ly(i), lg = laneG.append('g').attr('transform', `translate(${pad},${y})`);
        const last = d3.max(m.notes.filter(n => n.li === i), n => n.c);
        const end = m.live || last == null ? m.cols.length - 1 : last;
        const track = (a, b, pending, alpha) => g.append('line').attr('x1', a).attr('x2', b).attr('y1', y).attr('y2', y)
          .attr('stroke', inkA(alpha ?? (l.mod ? .32 : .14))).attr('stroke-dasharray', pending ? '4 4' : null);
        if (lv) {
          const mine = m.notes.filter(n => n.li === i), done = d3.max(mine.filter(n => n.done), n => n.c);
          const last = d3.max([...mine, ...m.todo.filter(n => n.li === i)], n => n.c), xd = done == null ? L : cx(done), xe = last == null ? L : cx(last);
          if (xe > xd) track(xd, xe, true, .17);
          if (xd > L) track(L, xd, false, .42);
        } else if (l.mod && concl) {
          const start = cx(concl.c) - colW / 2;
          track(L, start, true); track(start, cx(end), false);
        } else track(L, cx(end), l.mod || last == null);
        lg.append('rect').attr('width', size).attr('height', size).attr('y', -size / 2).attr('rx', 10)
          .attr('fill', l.e ? colorOf(l.e) : tk.ink1).attr('fill-opacity', .08).attr('stroke', tk.hair);
        const placeholder = () => label(lg, 'rh-name', size / 2, 0, name(l).slice(0, 1).toUpperCase());
        if (l.sys) lg.append('path').attr('transform', `translate(${size / 2 - 8},-8)`).attr('class', 'rh-sys').attr('d', 'M3.5 2h6l3 3v5M3.5 2v12h3.5M9.5 2v3h3M6 6h1.5M6 9h2M11 14.2a2.6 2.6 0 1 0 0-5.2 2.6 2.6 0 0 0 0 5.2ZM12.9 13.5 14.6 15.2');
        else if (l.e) lg.append('image').attr('href', av(l.e)).attr('width', size).attr('height', size).attr('y', -size / 2)
          .on('error', function () { d3.select(this).remove(); placeholder(); });
        else placeholder();
        label(lg, 'rh-name', size + 10, -8, name(l), 'start');
        if (l.mod) lg.append('g').attr('transform', `translate(${size + 10},4)`).html(crownSVG()).select('svg').attr('width', 14).attr('height', 11);
        label(lg, 'rh-role', size + (l.mod ? 28 : 10), 10, role(l), 'start');
      });
      const onAir = m.going || m.state === 'starting';
      if (lv) columns.forEach((c, i) => c.classList.add('rh-col-' + (i < m.playhead ? 'done' : i > m.playhead ? 'todo' : onAir ? 'run' : 'stop')));
      else if (m.end) columns.forEach((c, i) => { if (i > d3.max(m.notes, n => n.c)) c.classList.add('rh-col-todo'); });
      const links = g.append('g'), nodes = g.append('g');
      for (const n of m.todo || []) nodes.append('circle').attr('class', 'rh-todo').attr('cx', cx(n.c)).attr('cy', ly(n.li)).attr('r', 4);
      // 在写：光从送话的人滑向在写的人。快慢不代表进度
      const BEAM = [[.1, 8, .1], [.1, 5, .2], [72, 1.5, .2], [54, 1.5, .25], [38, 1.6, .35], [22, 1.8, .5], [10, 2, .9]];   // 每段：长、粗、浓
      const flowInto = (n, parent, path, col) => {
        const gg = parent.append('g').attr('class', 'rh-run rh-run-flow').style('--member', col);
        for (const [a, w, o] of BEAM) {
          const p = gg.append('path').attr('class', a < 1 ? 'rh-glow' : null).attr('d', path).attr('stroke-width', w).attr('stroke-opacity', o).style('--a', a + 'px');
          gg.style('--l') || gg.style('--l', p.node().getTotalLength() + 'px');
        }
        (n.rails ||= []).push(gg.node());
      };
      // 开场那一轮没有人送话过来，流在自己的轨道上
      for (const n of m.notes) if (n.run && !paths.some(p => p.to === n)) flowInto(n, links, `M${L},${ly(n.li)}H${cx(n.c)}`, colorOf(seat(n).e));
      // 两端按对面席位的顺序分配端口。整束线只在接收列前的同一段空白里转弯。
      for (const group of d3.group(paths, p => p.to.c).values()) {
        const ports = (a, b, coord) => {
          for (const [node, bundle] of d3.group(group, p => p[a])) {
            bundle.sort((u, v) => u[b].li - v[b].li);
            bundle.forEach((p, i) => { p[coord] = ly(node.li) + (p.from.li === p.to.li ? 0 : i - (bundle.length - 1) / 2) * 4; });
          }
        };
        ports('from', 'to', 'sy'); ports('to', 'from', 'ty');
        const target = group[0].to, tx = cx(target.c);
        const left = cx(target.c - 1) + d3.max(group, p => p.from.w) / 2 - 6;
        // 结论标签在下方，曲线从上方汇入，英文长标签也不挤占转弯空间。
        const right = tx - (target.conclusion ? 34 : d3.max(group, p => p.to.w) / 2 - 6);
        const bend = (right - left) * .43;
        group.forEach(p => {
          const { from, to, chars, col, sy, ty } = p, sx = cx(from.c);
          const path = sy === ty ? `M${sx},${sy}H${tx}`
            : `M${sx},${sy}H${left}C${left + bend},${sy} ${right - bend},${ty} ${right},${ty}H${tx}`;
          const aria = [endpoint(from) + ' → ' + endpoint(to), chars == null ? '' : tn('dv.rh.len', chars)].filter(Boolean).join(' · ');
          const width = chars >= 3000 ? 1.5 : chars >= 1000 ? 1.25 : 1;
          const layer = links.append('g');
          // 底色衬线和路线一起升层，交叉处各留 2 px，脉冲仍沿完整路径行进。
          layer.append('path').attr('class', 'rh-bridge').attr('aria-hidden', 'true').attr('d', path).attr('stroke-width', width + 4);
          const line = layer.append('path').attr('class', to.verify ? 'rh-check-link' : 'rh-ribbon')
            .attr('data-from', key(from)).attr('data-to', key(to)).attr('data-chars', chars ?? null)
            .attr('role', 'img').attr('aria-label', aria).attr('d', path).style('--member', col)
            .attr('stroke-width', width)
            .attr('stroke-dasharray', to.fail && from.li === to.li || !from.done ? '4 4' : null);
          line.append('title').text(aria); if (to.run) flowInto(to, layer, path, col);
          p.el = line.node(); p.layer = layer.node(); p.column = columns[to.c];
        });
      }
      for (const n of m.notes) {
        const l = seat(n), x = cx(n.c), y = ly(n.li), badge = !n.run && !n.done, below = n.conclusion;   // 主持人那一格的曲线从上面汇进来，字写在下面
        const sub = n.ds != null ? t('dv.ds.' + n.ds) : n.sub;
        const aria = n.fail && n.why ? t('dv.rh.failAria', { who: name(l), col: m.cols[n.c], why: n.why }) : [endpoint(n), n.label, sub].filter(Boolean).join(' · ');
        const gg = nodes.append('g').attr('class', 'rh-note' + (n.fail ? ' rh-fail' : n.conclusion ? ' rh-conclusion' : '') + (n.run ? ' rh-run' : n.done ? ' rh-done' : ''))
          .attr('transform', `translate(${x},${y})`).attr('data-key', key(n)).attr('data-st', n.st)
          .style('--member', colorOf(l.e));
        n.el = gg.node();
        gg.append('rect').attr('class', 'rh-hit').attr('x', -n.w / 2 - 6).attr('width', n.w + 12).attr('y', -32).attr('height', 64).attr('rx', 8);
        gg.append('circle').attr('class', 'rh-halo').attr('r', 11).attr('fill', 'none');
        // 写完的是实心圆点；带回、核验完是圈里一个勾（文件）；其余用全站的状态记号，底下垫一块底色
        const plain = n.done && !n.back && !n.verify;
        gg.append('circle').attr('class', 'rh-node' + (plain ? '' : badge && n.st !== 'fail' || n.run ? ' pad' : ' ring')).attr('r', n.run ? 11 : n.conclusion && n.done ? 8 : plain ? 5 : n.done ? 7 : 9);
        if (n.done && !plain) gg.append('path').attr('d', n.verify ? 'M-2.5 -3.5H1L3 -1.5V3.5H-2.5ZM-1 0H1M-1 2H1' : 'M-3 0L-1 2L3 -2')
          .attr('stroke', tk.ink1).attr('stroke-width', 1.5).attr('stroke-linecap', 'round').attr('fill', 'none');
        else if (badge) gg.append('g').html(W.NowState?.glyph(n.st, n.st === 'fail' ? 6 : 8.5) || '');
        if (n.run) {
          n.mk = document.createElement('span'); n.mk.className = 'rh-mk'; n.mk.dataset.key = key(n);
          n.mk.style.cssText = `left:${x}px;top:${y}px;--member:${l.e && !n.verify ? colorOf(l.e) : 'var(--st-run)'}`; marks.appendChild(n.mk);
        }
        const lab = label(gg, 'rh-lab', 0, below ? 23 : -20, '');
        n.lab = lab.node(); n.tmEl = lab.append('tspan').attr('class', 'rh-tm').node(); n.gap = n.lab.appendChild(document.createTextNode('')); n.lab.appendChild(document.createTextNode(''));
        n.subEl = label(gg, 'rh-sub rh-what', 0, below ? 41 : 21, '').node(); n.subW = Math.max(n.w, colW - 20); n.slow = null;
        write(n);
        if (n.ds != null) {
          const ds = gg.append('g').attr('class', 'ds').attr('transform', 'translate(0,21)');
          const left = -(textW(n.sub, 12, 500) + 18) / 2;
          ds.append('path').attr('transform', `translate(${left + 6},0)`)
            .attr('d', stancePath(n.ds))
            .attr('stroke', tk.ink2).attr('stroke-width', 1.5).attr('stroke-linecap', 'round').attr('fill', 'none');
          label(ds, 'rh-sub', left + 18, 0, n.sub, 'start');
        }
        if (m.rec || !m.guest) {
          const open = () => opts.open?.(cur.id);
          graphButton(gg, aria, open);
          gg.on('click', open).on('focus.track', () => {
            follow = false;
            const left = x - n.w / 2 - L - 12, right = x + n.w / 2 + 24 - box.clientWidth;
            box.scrollLeft = clamp(box.scrollLeft, right, left); onScroll();
          });
        } else gg.attr('role', 'img').attr('aria-label', aria);
        gg.on('pointerenter', ev => { const s = saying(n); tip.show(tipHTML({title: endpoint(n), value: `<b>${esc([s.tm, s.word].filter(Boolean).join(' '))}</b>`, sub: n.why || s.sub || sub}), ev); })
          .on('pointermove', ev => tip.move(ev)).on('pointerleave', () => tip.hide());
      }

      const current = onAir ? { column: columns[m.playhead] } : null;   // 同时在写的可能不止一位：只标出走到哪一列，谁在写看各自的轨道
      // 打开实况直接定位到当前阶段；手动回放才从头走
      if (!reduced() && animate) flowsP = paths;
      const dur = flowsP.length > 6 ? MO().dur.slow : MO().dur.deliberate;
      if (flowsP.length) {
        prepFlows();
        sizeCanvas(cv, SW, SH); cv.hidden = false;
        if (animate) host.classList.add('rh-playing');
      } else cv.width = 0;
      marks.style.width = SW + 'px'; marks.style.height = SH + 'px';
      const t0 = performance.now(), over = Math.max(0, SW - box.clientWidth);
      const focusX = both ? cx(at) + wide(at) / 2 + 16 : cx(m.live || m.end ? at : m.cols.length - 1) + (box.clientWidth - L) / 2;
      PL = { t0, dur, L, focusX, current, index: 0, fresh: true };
      if (flowsP.length) { layoutAfter = t0 + dur * flowsP.length; if (document.hidden) PL.paused = t0; }
      else highlight(current);
      follow = animate && flowsP.length > 0 && over > 0;
      if (follow) box.scrollLeft = 0;
      else if (!same || lastPhase !== m.playhead) box.scrollLeft = m.live ? clamp(PL.focusX - box.clientWidth, 0, over) : 0;
      else box.scrollLeft = sl;
      if (!same && m.end && !m.live && !follow) box.scrollLeft = clamp(PL.focusX - box.clientWidth, 0, over);   // 停下来的那一场，先看停在哪
      drawnId = cur.id;
      if (stop) {
        const target = svg.node().querySelector(`[data-key="${stop}"][data-gb]`) || svg.node().querySelector('[data-gb]');
        if (target) { roveTo(svg.node(), target); if (focus) target.focus({preventScroll:true}); }
      }
      onScroll(); queueTrickle();
      describe(host, svg.node(), t('dv.rh.how') + ' ' + t('dv.marks.how')); inspect(m);
    }
    function drawEvents(m, paths, name, concl) {
      // 同一段话给多位读者时只列一次字数，避免把发言长度重复相加。
      const parts = [];
      const icon = d => `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;
      const arrow = icon('M2 8h12M10 4l4 4-4 4'), tick = icon('M2 8l4 4 8-8');
      const section = (title, rows) => parts.push(`<section><b>${esc(title)}</b><div>${rows}</div></section>`);
      const details = (title, items) => section(title, `<div class="rh-details">${items.join('')}</div>`);
      const recipient = n => {
        const l = m.lanes[n.li], who = name(l);
        return l.mod || m.lanes.some(other => other !== l && other.e === l.e) ? `${who} · ${l.role}` : who;
      };
      const entries = [];
      for (const [col, links] of d3.group(paths.filter(p => !p.to.verify && !p.to.fail), p => p.to.c)) {
        const rows = [];
        for (const [from, group] of d3.group(links, p => p.from)) {
          const readers = group.map(p => recipient(p.to)).join(t('dv.sep')), count = group[0].chars;
          rows.push(`<div class="rh-read" style="--member:${esc(group[0].col)}"><b>${esc(recipient(from))}</b>${arrow}<span>${esc(readers)}</span><em>${count == null ? (m.live ? '' : '—') : esc(tn('dv.rh.len', count))}</em></div>`);
          entries.push(group);
        }
        section(m.cols[col], rows.join(''));
        const seq = links[0].to.seq;
        if (seq) {
          const steps = [];
          for (const ch of seq) {
            const k = EV_KEY[ch] || 'o', last = steps[steps.length - 1];
            if (last?.k === k) last.n++; else steps.push({ k, n: 1 });
          }
          details(t('dv.rh.steps'), steps.map(({k, n}, i) => `<span>${i ? arrow : ''}${esc(t('dv.ev.' + k))}${n > 1 ? ' × ' + num(n) : ''}</span>`));
        }
      }
      if (concl?.ms) {
        const present = t('dv.rh.sections').split(',').filter((_, i) => concl.ms[i] === '1');
        if (present.length) details(t('dv.jr.ms'), present.map(s => `<span>${tick}${esc(s)}</span>`));
      }
      if (m.vr?.length) details(t('dv.rh.c.verify'), Array.from(d3.rollup(m.vr, a => a.length, c => c ?? 'null'), ([code, count]) => {
        const mark = ['doi_ok','doi_only','found'].includes(code) ? tick : ['not_found','doi_none'].includes(code)
          ? icon('M3 3l10 10M3 13L13 3') : icon('M8 3v6M8 12.5v.5M8 1a7 7 0 1 0 .01 0');
        return `<span class="rh-verify">${mark}${esc(t('dv.vr.' + code))} <b>${num(count)}</b></span>`;
      }));
      if (!parts.length) return;
      events.innerHTML = `<h3>${esc(t('dv.rh.read'))}</h3>${parts.join('')}`;
      events.querySelectorAll('.rh-read').forEach((el, i) => { for (const p of entries[i]) p.row = el; });
    }
    function prepFlows() {
      for (const f of flowsP) {
        const len = f.el.getTotalLength(), n = Math.max(2, Math.ceil(len / 5)), pts = new Float32Array((n + 1) * 2);
        for (let i = 0; i <= n; i++) { const p = f.el.getPointAtLength(len * i / n); pts[i * 2] = p.x; pts[i * 2 + 1] = p.y; }
        f.pts = pts; f.n = n; f.dot = dark() ? mix(f.col, '#ffffff', 0.55) : getComputedStyle(f.el).stroke;
      }
    }
    function highlight(next) {
      if (PL.active === next) return;
      const paint = (f, on) => {
        f?.el?.classList.toggle('active', on);
        if (f?.layer) {
          if (on) f.after = f.layer.nextSibling;
          f.layer.parentNode.insertBefore(f.layer, on ? null : f.after);
        }
        f?.to?.el.classList.toggle('active', on);
        f?.row?.classList.toggle('active', on);
        f?.column?.classList.toggle('current', on);
      };
      paint(PL.active, false); paint(next, true);
      PL.active = next;
    }
    function queueTrickle() {
      if (!raf && PL && !document.hidden && !reduced() && (PL.index < flowsP.length || follow)) raf = requestAnimationFrame(trickle);
    }
    function trickle(now) {
      raf = 0;
      if (!alive || !host.isConnected || document.hidden || reduced()) return;
      const ctx = cv.getContext('2d'), dpr = DPR();
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, SW, SH);
      if (PL.fresh) {   // 时钟从画出第一帧算起：电脑正忙、第一帧来得晚，也从第一步开始播
        const lag = performance.now() - PL.t0; PL.fresh = false; PL.t0 += lag; layoutAfter += lag;   // 忙的时候 now 比真实时间早，不能用
        if (layoutTimer) scheduleLayout();
      }
      const elapsed = Math.max(0, now - PL.t0) / PL.dur;
      PL.index = Math.floor(elapsed);
      const f = flowsP[PL.index];
      if (!f) {
        highlight(PL.current); host.classList.remove('rh-playing');
        if (follow) { box.scrollLeft = PL.focusX - box.clientWidth; onScroll(); }
        follow = false; layoutAfter = 0; flowsP = []; cv.hidden = true; cv.width = 0; return;
      }
      highlight(f);
      const u = elapsed - PL.index, pos = d3.easeSinInOut(u) * f.n, pts = f.pts;
      const spot = p => { const i = clamp(Math.floor(p), 0, f.n - 1), k = i * 2, t = Math.max(0, p - i); return [pts[k] + (pts[k + 2] - pts[k]) * t, pts[k + 1] + (pts[k + 3] - pts[k + 1]) * t]; };
      const [x, y] = spot(pos);
      // scroll 事件要到下一帧才到。回放自动横滚时，同帧平移姓名栏，避免每帧落后一步。
      if (follow) {
        const left = x - (box.clientWidth + PL.L) / 2;
        if (left > box.scrollLeft) { box.scrollLeft = left; onScroll(); }
      }
      if (!box.scrollLeft || x > box.scrollLeft + PL.L + 10) {
        // 和实况同一种光：头亮、尾巴淡下去
        ctx.strokeStyle = f.dot; ctx.lineCap = 'round';
        for (let j = Math.min(16, Math.ceil(pos)) - 1; j >= 0; j--) {
          ctx.globalAlpha = Math.min(1, Math.sin(u * Math.PI) * 3) * (1 - j / 16) ** 2; ctx.lineWidth = 2.4 - j * .06;
          ctx.beginPath(); ctx.moveTo(...spot(pos - j)); ctx.lineTo(...spot(Math.max(0, pos - j - 1))); ctx.stroke();
        }
        ctx.globalAlpha = 1;
      }
      queueTrickle();
    }
    function inspectNone() { opts.inspect(inspBlock(t('dv.rh.thisOne'), `<p class="insp-note">${esc(t('dv.rh.none'))}</p>`)); }
    /** 每秒一次：走动的时间、正在做的事、很久没动静就放慢。结构没变就只改字，不重画整张图 */
    function tickLive() {
      if (!M?.live || !cur?.live) return;
      M.now = nowOf(cur.live); M.guest = guestOf(cur.live);
      for (const n of M.notes) if (!n.done && n.lab) write(n);
      const s = lasted(M);
      if (s) document.querySelectorAll('[data-el="rh"]').forEach((el) => { if (el.textContent !== s) el.textContent = s; });
    }
    /** 这一场走了多久（断线时停住；结束的停在结束那一刻） */
    function lasted(m) {
      const ns = W.NowState, n = m.now, g = m.guest;
      if (!ns || (!n && !g)) return '';
      const from = g ? g.since : m.queued ? n.since : n.began, to = g ? g.z : m.end || m.state === 'done' ? n.since : null, ms = to ? (to - from) * 1000 : ns.since(from);
      return ms == null || !(ms >= 0) ? '' : g?.state === 'late' ? ns.span(ms, lang()) : ns.clock(ms);
    }
    function inspect(m) {
      const r = m.rec;
      const evi = evidenceHTML([...m.lanes.filter((l) => !l.mod).map((l, i) => [Mem().name(l.e), m.evp?.[i]]), [t('dv.rh.mod'), m.evm]]);
      const parties = m.lanes.filter((l) => !l.mod && !l.sys && !l.asks).length, took = r ? (r.sec != null ? fmtDur(r.sec) : '') : lasted(m);
      const big = [[num(parties), t(m.debate ? 'dv.rh.parties' : m.guest ? 'dv.rh.h.takers' : 'dv.rh.answerers')], ...(m.debate ? [[num(m.rounds), tn('dv.rh.rounds', m.rounds)]] : []),
        ...(took ? [[r ? esc(took) : `<i data-el="rh">${esc(took)}</i>`, r || m.end || ['done', 'guest.returned', 'guest.failed'].includes(m.state) ? t('dv.rh.took') : say(m.state)]] : [])];
      const end = m.end && W.NowState ? `<p class="rh-end">${W.NowState.mark(m.end.st, 14)}<span><b>${esc(say(m.end.key))}</b>${m.end.why ? esc(' · ' + clip(m.end.why, 120)) : ''}</span></p>` : '';
      opts.inspect(inspBlock(t('dv.rh.thisOne'), `<div class="dv-sel"><b>${esc(clip(m.title, 44))}</b>${bigHTML(big)}${end}${m.guest ? '' : `<button class="insp-open" type="button" data-open="${esc(cur.id)}">${esc(t('dv.rh.openRec'))} →</button>`}</div>`)
        + (evi ? inspBlock(t('dv.ev.title'), evi) : ''));
    }
    const ro = new ResizeObserver(() => { if (boxWidth !== box.clientWidth || boxHeight !== body.clientHeight) scheduleLayout(MO().dur.fast); });
    ro.observe(body);
    // 允许动效的通知可能晚于用户点击回放。只在开启减少动态时停下并重画。
    const onMotionChange = () => { if (reduced()) draw(false); };
    REDUCE.addEventListener?.('change', onMotionChange);
    pick(opts.initial || null);   // 从记录页点「节奏轨道」进来时直接显示那一场
    function refreshRhythm() {
      const {live, recent} = choices();
      if (!cur){ if (live.length || recent.length) pick(null); return; }
      if (liveChoices !== chipSig(live)) renderBar();
      const x = live.find(y => y.id === cur.id);
      if (!x && cur.live) {
        const r = ALL.find(y => y.i === cur.id), g = guestOf(cur.live), h = g && (ST.handoffs || []).find((y) => y.i === g.handoff);
        if (g) {   // 交出去的那一份离开了名单：有结局的停在结局上，等满 60 分钟的写「还没带回」，都不是（删掉了）才离场
          if (['returned', 'failed'].includes(g.state)) return;
          const to = h?.r ? 'returned' : h?.x ? 'failed' : (W.NowState?.since(g.since) ?? 0) > HANDOFF_WAIT * 1000 ? 'late' : '';
          if (!to) pick(null); else if (to === g.state) tickLive();
          else { cur.live = { ...cur.live, guest: { ...g, state: to, z: h?.r || h?.z } }; renderBar(); draw(false); }
        } else if (r && (r.sr || !['running','queued'].includes(r.s))) pick(cur.id, false);
        else if (!cur.live.ended) { cur.live = { ...cur.live, ended: true }; draw(false); }   // 实况没了、统计还没到：先停下，不能接着转
      } else if (x && (!cur.live || cur.live.ended || shape(x) !== shape(cur.live))) {
        pick(x.id, false);
      } else { if (x) cur.live = x; tickLive(); }
    }
    let rest = null;
    function syncRhythm(event) {
      host.classList[document.hidden ? 'add' : 'remove']('rh-paused');
      if (document.hidden) {
        if (raf) {
          cv.getContext('2d').clearRect(0, 0, cv.width, cv.height);
          PL.paused = performance.now();
          clearTimeout(layoutTimer);
        }
        rest = rest?.(); cancelAnimationFrame(raf); raf = 0;
      } else if (!rest) {
        if (PL?.paused != null) {
          const gap = performance.now() - PL.paused;
          PL.t0 += gap; layoutAfter += gap; PL.paused = null;
          if (layoutTimer || PL.relayout) scheduleLayout();
        }
        rest = everySecond(refreshRhythm);
        if (event) refreshRhythm();
        queueTrickle();
      }
    }
    document.addEventListener('visibilitychange', syncRhythm);
    syncRhythm();
    return {
      destroy() { alive = false; document.removeEventListener('visibilitychange', syncRhythm); cancelAnimationFrame(raf); clearTimeout(layoutTimer); ro.disconnect(); REDUCE.removeEventListener?.('change', onMotionChange); rest?.(); host.innerHTML = ''; host.classList.remove('dv-rhythm'); },
      update(st) { ST = st; ALL = prep(ST); if (cur) pick(cur.id, false); else pick(null); }, refresh: refreshRhythm,
      remodel() { ALL = prep(ST); },
      retheme() { renderBar(); draw(false); },
      setLang() { renderBar(); draw(false); },   // 就地换字：不拆掉重来，看着的那一场还在
      show(id) { pick(id); },
    };
  }
  /** 证据标注的颜色：事实 → 推断 → 需核实 → 猜测，确定程度从高到低，用同一个色阶由浓到淡；暗底时最淡的一档也要和卡片底分得开 */
  const EVI_COL = (i) => Pal().seq((dark() ? [0.95, 0.74, 0.54, 0.36] : [0.95, 0.68, 0.44, 0.24])[i]);
  /** 证据构成的一条（节奏轨道检查器、旅程图共用）：最淡的"猜测"和卡片底只差约 1.6:1，加一圈 --ink3 细框（.g）才看得出这一段——
      "猜测"是最不确定的一档，用"只有轮廓、填色最淡"来画也合它的意思；图例里的小方块同样带框（sqo） */
  function evBarHTML(ev) { const sum = d3.sum(ev) || 1; return `<div class="jr-ev">${ev.map((n, i) => (n ? `<i${i === 3 ? ' class="g"' : ''} style="flex:${n / sum};background:${EVI_COL(i)}" title="${esc(t('dv.tag.' + i))} ${n}"></i>` : '')).join('')}</div>`; }
  const evLegendHTML = () => legendHTML([0, 1, 2, 3].map((i) => [EVI_COL(i), t('dv.tag.' + i), null, i === 3 ? 'sqo' : 'sq']));
  /** 每位标了多少事实、推断、猜测。一个都没标就返回空：不画空行，也不留一排图例 */
  function evidenceHTML(list) { const rows = list.filter(([, ev]) => ev && d3.sum(ev)).map(([name, ev]) => `<div class="jr-evrow"><span>${esc(name)}</span>${evBarHTML(ev)}</div>`).join(''); return rows && rows + evLegendHTML(); }

  /* ═══════════════════ 总览：大数字 + 等轴测日历 + 作息环 ═══════════════════ */
  let ISO_MODE = (() => { try { return localStorage.getItem('council.dv.isoMode') === 'who' ? 'who' : 'count'; } catch (e) { return 'count'; } })();
  const HERO_LAST = new Map();   // 上一次显示的大数字：数据更新时从旧值滚到新值，不从 0 重来
  const rgbHex = (c) => '#' + c.map((v) => Math.round(clamp(v, 0, 255)).toString(16).padStart(2, '0')).join('');
  const rgbMix = (a, b, k) => rgbHex(a.map((v, i) => v + (b[i] - v) * k));
  let overviewCache;
  function overviewHTML(stats) {
    ensureDict(); applyTheme(THEME);
    const recs = prep(stats), key = [lang(), ISO_MODE, dayKey(new Date()), dictAdded].join('|');
    if (overviewCache?.records === recs && overviewCache.key === key) return overviewCache.html;
    const days = d3.rollup(recs, (v) => v.length, (r) => r.day);
    const secs = d3.sum(recs, (r) => r.sec || 0);
    const peak = [...days].sort((a, b) => b[1] - a[1])[0] || ['', 0];
    // 最长连续天数 / 现在连续几天
    const keys = [...days.keys()].sort();
    let best = 0, run = 0, prev = null;
    for (const k of keys) { const d = calendarDay(k); run = prev && (d - prev) / 864e5 < 1.5 ? run + 1 : 1; best = Math.max(best, run); prev = d; }
    let cur = 0; { let d = new Date(); if (!days.has(dayKey(d))) d = new Date(Date.now() - 864e5); while (days.has(dayKey(d))) { cur++; d = new Date(d.getTime() - 864e5); } }
    const kind = (stats.counts && stats.counts.kind) || { ask: recs.filter((r) => r.k !== 'debate').length, debate: recs.filter((r) => r.k === 'debate').length };
    const who = new Set(recs.flatMap((r) => r.real.concat(r.m ? [(Mem().get(r.m) || {}).id].filter(Boolean) : [])).concat(prepH(stats).length ? ['muse'] : [])).size;
    const big = [
      [recs.length, 0, t('dv.ov.councils'), [tn('dv.ov.nAsk', kind.ask || 0), tn('dv.ov.nDebate', kind.debate || 0)].join(' · ')],
      [(stats.topics || []).length, 0, t('dv.ov.topics'), tn('dv.ov.topicsSub', (stats.projects || []).length)],
      [Math.round(secs / 360) / 10, 1, t('dv.ov.duration'), tn('dv.ov.hoursSub', who), t('dv.ov.hours')],
      [peak[1], 0, t('dv.ov.peak'), peak[0] ? `${dMD(calendarDay(peak[0]))} ${dWk(calendarDay(peak[0]))}` : '', t(peak[1] === 1 ? 'dv.ov.session' : 'dv.ov.sessions')],
      [best, 0, t('dv.ov.streak'), cur ? tn('dv.ov.streakNow', cur) : t('dv.ov.streakNone'), t(best === 1 ? 'dv.ov.day' : 'dv.ov.days')],
    ];
    const fmt = (n, dec) => num(n, dec ? { minimumFractionDigits: 1, maximumFractionDigits: 1 } : undefined);
    // 大数字卡只有"数字 + 名称"；副行（626 次单问 · 39 场辩论……）写进 title，读屏另读一段看不见的文字
    const html = `<div class="ov4" data-dv-ov>
      <div class="ov4-hero">${big.map(([n, dec, label, sub, unit], i) => `<div class="ov4-n"${sub ? ` title="${esc(sub)}"` : ''}><b>${esc(label)}</b><div class="metric-value"><em data-n="${n}" data-dec="${dec}" data-k="h${i}">${fmt(n, dec)}</em>${unit ? ` <small>${esc(unit)}</small>` : ''}</div>${sub ? `<span class="dv4-sr">${esc(sub)}</span>` : ''}</div>`).join('')}</div>
      <div class="ov4-row">
        <div class="ov4-card ov4-cal"><div class="ov4-h"><b>${esc(t('dv.ov.cal'))}</b>${segHTML(t('dv.ov.calMode'), [['count', t('dv.ov.byCount')], ['who', t('dv.ov.byWho')]], ISO_MODE, 'isomode')}</div><div class="ov4-iso" data-iso></div><div class="dv4-isofoot" data-iso-foot></div></div>
        <div class="ov4-card ov4-clock"><div class="ov4-h"><b>${esc(t('dv.ov.clock'))}</b></div><div data-clock></div></div>
      </div></div>`;
    overviewCache = {records:recs, key, html};
    return html;
  }
  function overviewMount(root, stats) {
    subscribe(); ensureDict();
    const ov = (root && root.querySelector('[data-dv-ov]')) || root; if (!ov) return;
    const recs = prep(stats), all = prepAll(stats);   // 「按成员」的日历里加上 Muse 的交接；会话数、钟面不算它
    const isoRecs = () => (ISO_MODE === 'who' ? all : recs);
    const draw = (anim) => { drawIso(ov, isoRecs(), anim); drawClock(ov, recs, anim); };
    draw(true); countUp(ov);
    const seg = ov.querySelector('.ov4-cal .seg');
    if (seg) seg.addEventListener('click', (e) => {
      const b = e.target.closest('[data-isomode]'); if (!b || b.dataset.isomode === ISO_MODE) return;
      ISO_MODE = b.dataset.isomode; try { localStorage.setItem('council.dv.isoMode', ISO_MODE); } catch (err) {}
      seg.querySelectorAll('[data-isomode]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
      drawIso(ov, isoRecs(), true);
    });
    // 主题、配色变了就在原地重画；页面换掉以后自己退场
    for (const f of [...OVERVIEWS]) if (f.root === ov || !f.root.isConnected) { OVERVIEWS.delete(f); if (f.ro) f.ro.disconnect(); }
    const redraw = () => { if (!ov.isConnected) { OVERVIEWS.delete(redraw); if (redraw.ro) redraw.ro.disconnect(); return; } draw(false); };
    redraw.root = ov; OVERVIEWS.add(redraw);
    const iso = ov.querySelector('[data-iso]');
    if (iso && W.ResizeObserver) { let w0 = iso.clientWidth; redraw.ro = new ResizeObserver(() => { if (!ov.isConnected) { redraw.ro.disconnect(); return; } if (Math.abs(iso.clientWidth - w0) > 4) { w0 = iso.clientWidth; draw(false); } }); redraw.ro.observe(iso); }
  }
  function countUp(ov) {
    ov.querySelectorAll('.ov4-hero em[data-n]').forEach((el) => {
      const to = +el.dataset.n, dec = +el.dataset.dec, k = el.dataset.k, from = HERO_LAST.has(k) ? HERO_LAST.get(k) : 0;
      HERO_LAST.set(k, to);
      if (reduced() || from === to) return;
      const fmt = (v) => num(dec ? Math.round(v * 10) / 10 : Math.round(v), dec ? { minimumFractionDigits: 1, maximumFractionDigits: 1 } : undefined);
      const t0 = performance.now(), D = 900;
      const step = (now) => { const p = Math.min(1, (now - t0) / D), e = 1 - Math.pow(1 - p, 3); el.textContent = fmt(from + (to - from) * e); if (p < 1 && el.isConnected) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    });
  }
  /** 等轴测日历（GitHub 等轴测贡献图的思路）：一周一列、一天一格，柱高＝那天的会商数。
      默认按数量着色（单色色阶，柱顶亮、两侧按光照压暗）；切到"按回答方"时柱子按成员分段叠起来。
      画多大：先按格子 1 个单位量出实际的外框（只算真有的柱子，不给"可能的最高柱"留空），再放大到铺满卡片的宽（高有上限）。
      刻度都在柱子外侧：前左边写每周一的日期，前右边写星期，柱子挡不住。今天：柱顶面（没有柱子时是格子）中间一个墨色小圆点。 */
  let isoChartId = 0;
  function drawIso(ov, recs, anim) {
    const host = ov.querySelector('[data-iso]'), foot = ov.querySelector('[data-iso-foot]'); if (!host) return;
    const hadFocus = host.contains(document.activeElement);
    host.innerHTML = '';
    const tk = tok(), P = Pal(), dk = dark(), byDay = d3.group(recs, (r) => r.day), ext = d3.extent(recs, (r) => r.t);
    if (!ext[0]) { host.innerHTML = emptyHTML(t('dv.none')); return; }
    const monday = (d) => { const x = d3.timeDay.floor(d); return d3.timeDay.offset(x, -((x.getDay() + 6) % 7)); };
    const start = monday(ext[0]), end = d3.timeDay.offset(d3.timeDay.floor(new Date(Math.max(+ext[1], Date.now()))), 1);
    const daysL = d3.timeDays(start, end), weeks = Math.ceil(daysL.length / 7);
    const max = d3.max(byDay.values(), (v) => v.length) || 1, HR = 2.8;   // 最高的柱子＝2.8 个格子高
    const now = new Date(), today = dayKey(now), order = [...memberOrder(recs.map((r) => r.cls)), 'debate', 'other'];
    const stackOrder = ['other', 'debate', ...memberOrder(recs.map((r) => r.cls))];   // 叠的时候辩论、其他压在最底下，柱顶是成员的颜色
    const cells = daysL.map((d, i) => {
      const list = byDay.get(dayKey(d)) || [];
      const segs = d3.rollups(list, (v) => v.length, (r) => r.cls).sort((a, b) => stackOrder.indexOf(a[0]) - stackOrder.indexOf(b[0]));
      return { d, list, gx: Math.floor(i / 7), gy: (d.getDay() + 6) % 7, n: list.length, segs, today: dayKey(d) === today, future: d > now };
    });
    // —— 量尺寸（格子边长 c 待定；文字是固定像素） ——
    const FS = 11, WK = [0, 2, 4, 6], wkW = d3.max(WK, (k) => textW(dWk(d3.timeDay.offset(start, k)), FS, 500)) || 24, dateW = textW(dMDn(daysL[0]), FS, 500);
    const Wd = host.clientWidth || 640;
    const top1 = Math.min(-0.42, d3.min(cells, (c) => (c.gx + c.gy) * 0.5 - HR * Math.sqrt(c.n / max))), bot1 = (weeks + 7.4) * 0.5;
    const spanX1 = 0.866 * (weeks + 7.4), padL = dateW / 2 + 4, padR = wkW + 12, padT = 8, padB = FS + 4;
    const Hmax = Math.max(300, Math.min(430, Wd * 0.64));
    const cell = clamp(Math.min((Wd - padL - padR) / spanX1, (Hmax - padT - padB) / (bot1 - top1)), 10, 48);
    const hx = cell * 0.866, hy = cell * 0.5, gap = 0.84, hMax = cell * HR, hS = d3.scaleSqrt().domain([0, max]).range([0, hMax]);
    const iso = (gx, gy) => [(gx - gy) * hx, (gx + gy) * hy];
    const Hh = Math.ceil(padT + (bot1 - top1) * cell + padB);
    const left = -7.4 * hx - padL, right = Math.max(weeks * hx + 4, d3.max(WK, (k) => (weeks - k - 0.15) * hx) + padR);
    const svg = d3.select(host).append('svg').attr('width', Wd).attr('height', Hh).attr('role', 'group').attr('aria-label', `${t('dv.ov.cal')} · ${t(ISO_MODE === 'who' ? 'dv.ov.calSubWho' : 'dv.ov.calSub')}`);
    const g = svg.append('g').attr('transform', `translate(${r2((Wd - (right - left)) / 2 - left)},${r2(padT - top1 * cell)})`);
    const pts = (a) => a.map((p) => `${r2(p[0])},${r2(p[1])}`).join(' ');
    g.append('polygon').attr('points', pts([iso(-0.4, -0.4), iso(weeks + 0.2, -0.4), iso(weeks + 0.2, 7.2), iso(-0.4, 7.2)])).attr('fill', inkA(dk ? 0.11 : 0.028));
    cells.sort((a, b) => a.gx + a.gy - (b.gx + b.gy) || a.gx - b.gx);
    const empty = rgbMix(tk.s1RGB, tk.inkRGB, dk ? 0.075 : 0.05), emptyEdge = rgbMix(tk.s1RGB, tk.inkRGB, dk ? 0.14 : 0.1);
    const lightK = dk ? [0.2, 0.36] : [0.075, 0.18];
    const countCol = (n) => P.seq(0.18 + 0.82 * Math.pow(n / max, 0.72));
    const card = ov.querySelector('.ov4-cal');
    card.querySelector('.dv-tip')?.remove();
    const tip = makeTip(card);
    const w2 = hx * gap, h2 = hy * gap;
    // 陶土质感：侧面上亮下暗（近地面一点环境光遮蔽），顶面一抹柔光；地上一片向右下的软影子（光从左上来）
    const defs = svg.insert('defs', ':first-child');
    const lin = (id, x2, y2, stops) => { const gg = defs.append('linearGradient').attr('id', id).attr('x1', 0).attr('y1', 0).attr('x2', x2).attr('y2', y2); stops.forEach(([o, c, a]) => gg.append('stop').attr('offset', o).attr('stop-color', c).attr('stop-opacity', a)); };
    lin('dvAoL', 0, 1, [[0, '#ffffff', dk ? 0.06 : 0.16], [0.45, '#ffffff', 0], [1, '#000000', dk ? 0.2 : 0.1]]);
    lin('dvAoR', 0, 1, [[0, '#ffffff', dk ? 0.03 : 0.08], [0.5, '#000000', 0], [1, '#000000', dk ? 0.26 : 0.14]]);
    lin('dvSheen', 1, 1, [[0, '#ffffff', dk ? 0.14 : 0.32], [0.65, '#ffffff', 0]]);
    defs.append('filter').attr('id', 'dvIsoShadow').attr('x', '-20%').attr('y', '-20%').attr('width', '140%').attr('height', '140%').append('feGaussianBlur').attr('stdDeviation', Math.max(1.4, cell * 0.12));
    const shadowG = g.append('g').attr('filter', 'url(#dvIsoShadow)').attr('opacity', dk ? 0.5 : 0.85);
    const sideL = (o, q) => pts([[o.x - w2, o.y + h2 - o.hi * q], [o.x, o.y + 2 * h2 - o.hi * q], [o.x, o.y + 2 * h2 - o.lo * q], [o.x - w2, o.y + h2 - o.lo * q]]);
    const sideR = (o, q) => pts([[o.x, o.y + 2 * h2 - o.hi * q], [o.x + w2, o.y + h2 - o.hi * q], [o.x + w2, o.y + h2 - o.lo * q], [o.x, o.y + 2 * h2 - o.lo * q]]);
    const topF = (o, q) => pts([[o.x, o.y - o.H * q], [o.x + w2, o.y + h2 - o.H * q], [o.x, o.y + 2 * h2 - o.H * q], [o.x - w2, o.y + h2 - o.H * q]]);
    const shadowF = (o, q) => { const L = o.H * q * 0.42; const fp = [[o.x, o.y + 0.2 * h2], [o.x + w2, o.y + h2], [o.x, o.y + 2 * h2], [o.x - w2, o.y + h2]]; return pts(d3.polygonHull(fp.concat(fp.map(([a, b]) => [a + L * 0.866, b + L * 0.5])))); };
    const dayInfo = (c) => ({ title: `${dMD(c.d)} ${dWk(c.d)}`, value: `<b>${num(c.n)}</b>${esc(tn('dv.unit.councils', c.n))}`, rows: c.segs.slice().sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0])).map(([k, n]) => [colorOf(k), k === 'debate' ? t('dv.debate') : clsName(k), num(n)]), warn: c.list.some((r) => r.bad) ? tn('dv.nErr', c.list.filter((r) => r.bad).length) : '' });
    const dates = daysL.map(dayKey).filter(day => byDay.has(day) || day === today), buttons = new Map();
    let current = dates.includes(host.dataset.day) ? host.dataset.day : dates[0];
    const chartId = ++isoChartId;
    for (const c of cells) {
      const [x, y] = iso(c.gx, c.gy), H = hS(c.n);
      const tw = g.append('g').attr('class', 'tw').style('cursor', c.n ? 'pointer' : 'default');
      if (c.n || c.today){
        const day = dayKey(c.d), info = dayInfo(c), html = tipHTML(info), desc = 'iso-day-' + chartId + '-' + day;
        buttons.set(day, tw.node());
        tw.append('desc').attr('id', desc).text([...info.rows.map(([, label, n]) => label + ' ' + n), info.warn].filter(Boolean).join(' · '));
        const showDay = () => {
          buttons.get(current)?.setAttribute('tabindex', '-1');
          current = host.dataset.day = day;
          tw.attr('tabindex', 0);
          const r = tw.node().getBoundingClientRect();
          tip.show(html, {clientX:r.left + r.width / 2, clientY:r.top});
        };
        tw.attr('tabindex', day === current ? 0 : -1).attr('role', 'button').attr('aria-describedby', desc).attr('aria-label', info.title + ' · ' + num(c.n) + ' ' + tn('dv.unit.councils', c.n))
          .on('pointerenter', ev => tip.show(html, ev)).on('pointermove', ev => tip.move(ev))
          .on('pointerleave', () => { if (document.activeElement !== tw.node()) tip.hide(); })
          .on('focus click', showDay).on('blur', () => tip.hide())
          .on('keydown', ev => {
            if (ev.key === 'Escape' && tip.shown){ ev.stopPropagation(); tip.hide(); }
            else if (ev.key === 'Enter' || ev.key === ' '){ ev.preventDefault(); showDay(); }
            else if (['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp', 'Home', 'End'].includes(ev.key)){
              ev.preventDefault();
              const step = ['ArrowRight', 'ArrowDown'].includes(ev.key) ? 1 : -1;
              const next = ev.key === 'Home' ? 0 : ev.key === 'End' ? dates.length - 1 : clamp(dates.indexOf(day) + step, 0, dates.length - 1);
              buttons.get(dates[next]).focus();
            }
          });
      }
      const face = (cls, p, fill) => tw.append('polygon').attr('class', cls).attr('points', pts(p)).attr('fill', fill);
      if (!c.n) {
        face('top', [[x, y], [x + w2, y + h2], [x, y + 2 * h2], [x - w2, y + h2]], c.future ? 'none' : empty).attr('stroke', c.future ? emptyEdge : 'none').attr('stroke-width', 0.8).attr('stroke-dasharray', c.future ? '2 2' : null);
        if (c.today) { tw.append('circle').attr('class', 'today').attr('cx', r2(x)).attr('cy', r2(y + h2)).attr('r', r2(Math.max(2, cell * 0.075))).attr('fill', tk.ink1); }
        continue;
      }
      // 一段一段往上叠（按数量模式只有一段）
      const segs = ISO_MODE === 'who' ? c.segs.map(([k, n]) => ({ col: colorOf(k), n })) : [{ col: countCol(c.n), n: c.n }];
      let acc = 0; const parts = [];
      for (const s0 of segs) { const lo = acc / c.n * H; acc += s0.n; parts.push({ col: s0.col, lo, hi: acc / c.n * H }); }
      const grow = anim && !reduced(), k0 = grow ? 0 : 1;
      const so = { x, y, H };
      shadowG.append('polygon').datum(so).attr('class', 'sh').attr('points', shadowF(so, k0)).attr('fill', '#000').attr('fill-opacity', dk ? 0.5 : 0.11);
      parts.forEach((p, i) => {
        const dl = { x, y, lo: p.lo, hi: p.hi, side: 'l' }, dr = { x, y, lo: p.lo, hi: p.hi, side: 'r' };
        tw.append('polygon').datum(dl).attr('class', 'side').attr('points', sideL(dl, k0)).attr('fill', mix(p.col, '#000000', lightK[0]));
        tw.append('polygon').datum(dl).attr('class', 'side ao').attr('points', sideL(dl, k0)).attr('fill', 'url(#dvAoL)');
        tw.append('polygon').datum(dr).attr('class', 'side').attr('points', sideR(dr, k0)).attr('fill', mix(p.col, '#000000', lightK[1]));
        tw.append('polygon').datum(dr).attr('class', 'side ao').attr('points', sideR(dr, k0)).attr('fill', 'url(#dvAoR)');
        if (i) tw.append('polyline').attr('class', 'sep').datum({ x, y, at: p.lo }).attr('points', pts([[x - w2, y + h2 - p.lo * k0], [x, y + 2 * h2 - p.lo * k0], [x + w2, y + h2 - p.lo * k0]])).attr('fill', 'none').attr('stroke', tk.s1).attr('stroke-width', 1);
      });
      const topCol = parts[parts.length - 1].col, to = { x, y, H };
      tw.append('polygon').datum(to).attr('class', 'top').attr('points', topF(to, k0)).attr('fill', ISO_MODE === 'who' ? mix(topCol, '#ffffff', dk ? 0.12 : 0.1) : topCol);
      tw.append('polygon').datum(to).attr('class', 'top sheen').attr('points', topF(to, k0)).attr('fill', 'url(#dvSheen)');
      if (c.today) tw.append('circle').datum(to).attr('class', 'today').attr('cx', r2(x)).attr('cy', r2(y + h2 - H * k0)).attr('r', r2(Math.max(2, cell * 0.075))).attr('fill', tk.ink1);
      if (grow) {
        const dl = (c.gx * 7 + c.gy) * 6, tr = (sel) => sel.transition().delay(dl).duration(640).ease(d3.easeCubicOut);
        tr(tw.selectAll('polygon.side')).attrTween('points', function (o) { return (q) => (o.side === 'l' ? sideL(o, q) : sideR(o, q)); });
        tr(tw.selectAll('polyline.sep')).attrTween('points', function (o) { return (q) => pts([[o.x - w2, o.y + h2 - o.at * q], [o.x, o.y + 2 * h2 - o.at * q], [o.x + w2, o.y + h2 - o.at * q]]); });
        tr(tw.selectAll('polygon.top')).attrTween('points', function (o) { return (q) => topF(o, q); });
        tr(tw.selectAll('circle.today')).attrTween('cy', function (o) { return (q) => r2(o.y + h2 - o.H * q); });
        tr(shadowG.selectAll('polygon.sh').filter((o) => o === so)).attrTween('points', function (o) { return (q) => shadowF(o, q); });
      }
    }
    if (hadFocus) buttons.get(current)?.focus();
    // 刻度（都在柱子外侧）：前左边写每周一的日期，前右边写星期
    const lab = g.append('g').attr('class', 'ov4-isolab').attr('font-size', FS).attr('fill', tk.ink3);
    const stepW = weeks > 16 ? 2 : 1;
    for (let wk = 0; wk < weeks; wk += stepW) { const [x, y] = iso(wk + 0.5, 7.75); lab.append('text').attr('x', r2(x)).attr('y', r2(y + 4)).attr('text-anchor', 'middle').text(dMDn(daysL[wk * 7])); }
    for (const k of WK) { const [x, y] = iso(weeks + 0.3, k + 0.5); lab.append('text').attr('x', r2(x + 3)).attr('y', r2(y + 4)).attr('text-anchor', 'start').text(dWk(d3.timeDay.offset(start, k))); }
    if (foot) {
      if (ISO_MODE === 'who') { const ids = order.filter((k) => recs.some((r) => r.cls === k)); foot.innerHTML = legendHTML(ids.map((k) => [cssColor(k), k === 'debate' ? t('dv.debate') : clsName(k)])); }
      else foot.innerHTML = `<span class="dv4-ramp" title="${esc(t('dv.ov.calSub'))}">${esc(t('dv.ov.less'))}${[0, 0.25, 0.5, 0.75, 1].map((q) => `<i style="background:${P.seq(0.18 + 0.82 * q)}"></i>`).join('')}${esc(t('dv.ov.more'))}</span>`;
    }
  }
  /** 作息环：24 小时，柱长＝那个小时开始的会商数；颜色同一个色阶。里外两圈细线给出环的内外沿，
      0 / 6 / 12 / 18 都离外沿一样远；中心只写最常会商的时刻和它的占比（"最常会商的时刻"这几个字在 aria-label 里）。 */
  function drawClock(ov, recs, anim) {
    const host = ov.querySelector('[data-clock]'); if (!host) return;
    host.innerHTML = '';
    const tk = tok(), P = Pal();
    const S = clamp(host.clientWidth || 240, 190, 268), R = S / 2 - 26, r0 = R * 0.5, TAU = Math.PI * 2;
    const hours = d3.range(24).map((h) => recs.filter((r) => r.hour === h).length), max = d3.max(hours), total = d3.sum(hours);
    if (!total) { host.textContent = t('dv.ov.noClock'); return; }
    const pk = hours.indexOf(max), share = num(max / total, { style: 'percent', maximumFractionDigits: 1 });
    const svg = d3.select(host).append('svg').attr('width', S).attr('height', S).attr('role', 'img').attr('aria-label', `${t('dv.ov.clock')} · ${t('dv.ov.clockSub')} · ${t('dv.ov.peakHour')} ${pk}:00 · ${share}`);
    const g = svg.append('g').attr('transform', `translate(${S / 2},${S / 2})`), arc = d3.arc();
    g.append('circle').attr('r', r0).attr('fill', 'none').attr('stroke', tk.hair2);
    g.append('circle').attr('r', R + 2.5).attr('fill', 'none').attr('stroke', tk.hair);
    const card = ov.querySelector('.ov4-clock'); card.querySelector('.dv-tip')?.remove();   // 每重画一次就多一个提示框
    const tip = makeTip(card);
    hours.forEach((n, h) => {
      const a0 = h / 24 * TAU + 0.022, a1 = (h + 1) / 24 * TAU - 0.022, out = r0 + 2 + (R - r0 - 2) * n / max;
      const p = g.append('path').attr('fill', n ? P.seq(0.26 + 0.74 * n / max) : tk.hair).style('cursor', 'default');
      const dOf = (q) => arc({ innerRadius: r0 + 2, outerRadius: r0 + 2 + Math.max(1.5, (out - r0 - 2) * q), startAngle: a0, endAngle: a1, cornerRadius: 1.6 });
      if (anim && !reduced()) p.attr('d', dOf(0)).transition().delay(h * 18).duration(560).ease(d3.easeCubicOut).attrTween('d', () => dOf);
      else p.attr('d', dOf(1));
      p.on('pointerenter', (ev) => tip.show(tipHTML({ title: `${String(h).padStart(2, '0')}:00 – ${String((h + 1) % 24).padStart(2, '0')}:00`, value: `<b>${num(n)}</b>${esc(tn('dv.unit.councils', n))} · ${esc(t('dv.share', { p: num(n / total * 100, { maximumFractionDigits: 1 }) }))}` }), ev)).on('pointermove', (ev) => tip.move(ev)).on('pointerleave', () => tip.hide());
    });
    for (const h of [0, 6, 12, 18]) { const a = h / 24 * TAU, rr = R + 2.5 + 12; g.append('text').attr('x', r2(Math.sin(a) * rr)).attr('y', r2(-Math.cos(a) * rr)).attr('dy', '0.35em').attr('text-anchor', 'middle').attr('font-size', 11).attr('fill', tk.ink3).style('font-variant-numeric', 'tabular-nums').text(h); }
    g.append('text').attr('class', 'ov4-pk').attr('text-anchor', 'middle').attr('y', 3).attr('font-size', 28).attr('font-weight', 300).attr('fill', tk.ink1).style('font-variant-numeric', 'tabular-nums').text(`${pk}:00`);
    g.append('text').attr('text-anchor', 'middle').attr('y', 22).attr('font-size', 12).attr('fill', tk.ink3).style('font-variant-numeric', 'tabular-nums').text(share);
  }

  /* ═══════════════════ 旅程图：单场辩论 ═══════════════════ */
  function vrColor(code) { return { doi_ok: stat('good'), doi_only: stat('good'), found: stat('good'), found_year: stat('warning'), doi_title: stat('warning'), similar: stat('warning'), not_found: stat('critical'), doi_none: stat('critical') }[code] || Pal().other(); }
  function journeyHTML(rec, stats, labels) {
    if (!rec || rec.k !== 'debate' || !Array.isArray(rec.al)) return '';
    ensureDict();
    const M = Mem(), ids = (rec.e || []).map((e) => { const m = M.get(e); return m ? m.id : e; }), rounds = rec.al.length;
    const maxLen = d3.max(rec.al.flat().filter((x) => x != null)) || 1;
    const mod = rec.m ? ((M.get(rec.m) || {}).id || rec.m) : null;
    const cols = d3.range(rounds).map((i) => (i === 0 ? t('dv.rh.c.indep') : t('dv.rh.c.cross', { n: num(i) })));
    const stTag = (ds) => `<svg class="st" width="12" height="12" viewBox="-6 -6 12 12" aria-hidden="true"><path d="${stancePath(ds)}"/></svg>`;
    /** 长短两种写法：.lg 是完整的（宽的时候显示；窄的时候收进读屏文字），.sh 是窄的时候显示的短写法（读屏跳过） */
    const ls = (long, short) => `<span class="lg">${long}</span><span class="sh" aria-hidden="true">${short}</span>`;
    // 单元格：字数、分歧记号是两个不折行的块（.jr-cm 放不下就各占一行）；窄的时候分歧只留记号，说明写进 title 和读屏文字
    const cell = (ri, pi) => {
      const len = rec.al[ri] && rec.al[ri][pi];
      if (len == null) return '<div class="jr-c jr-none">—</div>';
      const ds = rec.ds && rec.ds[ri] ? rec.ds[ri][pi] : null, lt = tn('dv.rh.len', len);
      return `<div class="jr-c" title="${esc(lt + (ds != null ? ' · ' + t('dv.ds.' + ds) : ''))}"><div class="jr-len"><i style="width:${Math.max(6, len / maxLen * 100)}%;background:${cssColor(ids[pi])}"></i></div><div class="jr-m jr-cm"><span>${esc(lt)}</span>${ds != null ? `<span>${stTag(ds)}<b class="ds${ds} lg">${esc(t('dv.ds.' + ds))}</b></span>` : ''}</div></div>`;
    };
    const name = (pi) => (labels && labels[pi]) || M.name(ids[pi]);
    const vr = rec.vr || [], vrG = d3.rollups(vr, (v) => v.length, (c) => c).sort((a, b) => b[1] - a[1]);
    const msNames = t('dv.ms.long').split(/[,，]/), evi = evidenceHTML([...ids.map((e, pi) => [M.name(e), rec.evp?.[pi]]), [t('dv.rh.mod'), rec.evm]]);
    // 分歧一行：宽的时候"≠ 2/2 方仍有分歧 · 1 方说法不一"，窄的时候"≠ 2/2 · ≈ 1"；完整的话在 title 和读屏文字里
    const disRow = (ri) => {
      const row = (rec.ds && rec.ds[ri]) || [], n = ids.length, c = [0, 1, 2].map((k) => row.filter((x) => x === k).length), none = n - c[0] - c[1] - c[2];
      if (none === n) return `<div class="jr-dis" title="${esc(t('dv.jr.noTag'))}"><span class="jr-m">${ls(esc(t('dv.jr.noTag')), '—')}</span></div>`;
      const frac = (a) => `${num(a)}/${num(n)}`;
      const main = c[1] ? [1, t('dv.jr.disN', { a: num(c[1]), n: num(n) }), frac(c[1])] : c[0] === n - none ? [0, t('dv.ds.0'), frac(c[0])] : [null, t('dv.jr.agreeN', { a: num(c[0]), n: num(n) }), frac(c[0])];
      const other = c[2] ? t('dv.jr.otherN', { n: num(c[2]) }) : '';
      const head = main[0] != null ? `${stTag(main[0])}<b class="ds${main[0]}">${ls(esc(main[1]), esc(main[2]))}</b>` : ls(esc(main[1]), `${stTag(0)}${esc(main[2])}`);
      return `<div class="jr-dis" title="${esc(main[1] + (other ? ' · ' + other : ''))}"><div class="jr-dbar">${[['d1', c[1]], ['d2', c[2]], ['d0', c[0]], ['', none]].map(([k, v]) => (v ? `<i class="${k}" style="flex:${v}"></i>` : '')).join('')}</div><span class="jr-m"><span>${head}</span>${other ? `<span>${ls(esc(' · ' + other), ` ${stTag(2)}${esc(num(c[2]))}`)}</span>` : ''}</span></div>`;
    };
    return `<section class="jr">
      <div class="jr-head"><b>${esc(t('dv.jr.title'))}</b><span>${esc(rounds > 1 ? tn('dv.jr.meta', rounds - 1, { r: num(rounds - 1), n: num(ids.length) }) : num(ids.length) + ' ' + t('dv.rh.parties'))}${mod ? ` · ${esc(t('dv.rh.mod'))}${crownSVG()}${esc(M.name(mod))}` : ''}</span></div>
      <div class="jr-grid" style="--cols:${rounds}">
        <div class="jr-lab"></div>${cols.map((c) => `<div class="jr-col">${esc(c)}</div>`).join('')}
        ${ids.map((e, pi) => `<div class="jr-lab" title="${esc(name(pi))}"><img src="${esc(M.avatar ? M.avatar(e, 'normal') : '')}" alt="" loading="lazy"><span class="lg">${esc(name(pi))}</span></div>${d3.range(rounds).map((ri) => cell(ri, pi)).join('')}`).join('')}
        ${rec.ds?.flat().some((x) => x != null) ? `<div class="jr-lab" title="${esc(t('dv.jr.dis'))}">${ls(esc(t('dv.jr.dis')), '≠')}</div>${d3.range(rounds).map(disRow).join('')}` : ''}
      </div>
      <div class="jr-foot">
        ${evi ? `<div class="jr-box"><b>${esc(t('dv.ev.title'))}</b>${evi}</div>` : ''}
        ${vr.length ? `<div class="jr-box"><b>${esc(t('dv.rh.c.verify') + ' · ' + tn('dv.rh.sources', vr.length))}</b><div class="jr-vr">${vr.map((c) => `<i style="background:${vrColor(c)}" title="${esc(t('dv.vr.' + c))}"></i>`).join('')}</div>${legendHTML(vrG.map(([c, n]) => [vrColor(c), t('dv.vr.' + c), num(n)]))}</div>` : ''}
        ${rec.ms ? `<div class="jr-box"><b>${esc(t('dv.jr.ms'))}</b><div class="jr-ms">${msNames.map((tt, i) => `<span class="${rec.ms[i] === '1' ? 'on' : ''}">${rec.ms[i] === '1' ? '✓ ' : ''}${esc(tt)}</span>`).join('')}</div>${rec.ml ? `<div class="jr-m">${esc(tn('dv.rh.len', rec.ml))}</div>` : ''}</div>` : ''}
      </div></section>`;
  }

  /* ───── 入口 ───── */
  const VIEWS = { flow, stars, timeline, rhythm };
  W.DataViews = {
    /** 面板切换主题时调用：所有正在显示的图在下一帧重画 */
    setTheme(t0) { applyTheme(t0); envChanged(); },
    /** kind = flow / stars / timeline / rhythm；返回 {destroy, update, retheme, …} */
    mount(kind, host, stats, opts = {}) {
      subscribe(); ensureDict(); ensureMotion(); injectCSS();
      applyTheme(opts.theme || THEME);
      if (!VIEWS[kind]) throw new Error('未知的数据视图：' + kind);
      const v = VIEWS[kind](host, stats, opts);
      LIVE.add(v);
      const d = v.destroy; v.destroy = () => { LIVE.delete(v); d(); };
      return v;
    },
    overviewHTML, overviewMount, journeyHTML, prep, colorOf, clsName, CLS_NAME,
    get theme() { return THEME; },
  };
  subscribe(); ensureMotion();

  /* ───── 星图布局（主线程和 Worker 共用；这里不能用上面的任何变量） ───── */
  function starsSim(d3x, msg) {
    const A = msg.anchors.map((a, i) => {
      const has = a.x != null && a.y != null, ang = i * 2.39996, rr = 40 + Math.sqrt(i) * 40;
      const x = has ? a.x : a.hx != null ? a.hx + Math.cos(ang) * (a.R + 40) : Math.cos(ang) * rr;
      const y = has ? a.y : a.hy != null ? a.hy + Math.sin(ang) * (a.R + 40) : Math.sin(ang) * rr * 0.62;
      return { i, R: a.R, px: has ? a.x : null, py: has ? a.y : null, x, y };
    });
    const L = (msg.links || []).map(([s, t]) => ({ source: s, target: t }));
    const warm = A.some((a) => a.px != null);
    const sim = d3x.forceSimulation(A)
      .force('link', d3x.forceLink(L).distance((l) => l.source.R + l.target.R + 24).strength(0.32))
      .force('charge', d3x.forceManyBody().strength((a) => -8 - a.R * 0.9).distanceMax(500))
      .force('x', d3x.forceX((a) => (a.px != null ? a.px : 0)).strength((a) => (a.px != null ? 0.3 : 0.06)))
      .force('y', d3x.forceY((a) => (a.py != null ? a.py : 0)).strength((a) => (a.py != null ? 0.3 : 0.085)))
      .force('collide', d3x.forceCollide((a) => a.R + (a.R > 30 ? 22 : 12)).strength(1).iterations(4))
      .alpha(warm ? 0.5 : 1).alphaDecay(warm ? 0.035 : 0.021).stop();
    return { sim, ticks: warm ? 150 : 340, result: () => A.map((a) => [Math.round(a.x * 10) / 10, Math.round(a.y * 10) / 10]) };
  }
  /** 作为 Web Worker 运行：只收"星图布局"一种消息，用 d3-force 算完把每个团的位置发回去 */
  function workerMain() {
    let ready = false;
    self.onmessage = (e) => {
      const msg = e.data || {};
      if (msg.type !== 'stars') return;
      try {
        if (!ready) { importScripts(new URL('../vendor/d3/d3.min.js', self.location.href).href); ready = true; }
        const S = starsSim(self.d3, msg);
        for (let i = 0; i < S.ticks; i++) S.sim.tick();
        self.postMessage({ id: msg.id, pos: S.result() });
      } catch (err) { self.postMessage({ id: msg.id, error: String((err && err.message) || err) }); }
    };
  }
})();
