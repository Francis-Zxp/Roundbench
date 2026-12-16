/* 白宫 v4.1 · 动效（所有页面共用：面板、数据图、工作室；小窗的 Python 版用同一套曲线）
   规范：workspace/动效/动效规范-定稿.md（Gemini 4 Carbon 设计，Claude 审定）。细节数值见原稿。
   ─────────────────────────────────────────────────────────────────────────────
   一处定义，处处同源：
     CSS  —— 本文件在 <head> 注入 :root 令牌（--dur-* / --ease-* / --spring-* / --stagger-* / --dist-*）、
             公共 keyframes（wh-*）、[data-enter] 入场规则、主题圆形揭开规则，以及「减少动态」时的归零。
     JS   —— Motion.dur.* / Motion.ease.*（d3 transition、three.js 都能直接用）/ Motion.damp(λ, dt)。
   帮手：
     Motion.withViewTransition(fn, {x, y})   视图切换 / 主题圆形揭开（不支持或减少动态时直接执行 fn）
     Motion.flip(container, mutate, opts)    列表出现、重排、跨区飞入（FLIP）；mutate 同步执行（AX：第 0 帧就是终态）
     Motion.countUp(el, to, opts)            大数字滚动；第 0 帧把终值写进 data-value 和 aria-label
     Motion.enter(nodes)                     只给"这次新插入"的节点挂入场动画（轮询重绘的旧节点不要调用）
     Motion.reduced / Motion.onReducedChange(fn)
   原则：只动 transform / opacity / clip-path；状态先行；重绘绝不重播；随时可打断；减少动态时保留因果、去掉位移。 */
(function () {
  'use strict';
  const DUR = { instant: 80, fast: 150, base: 240, slow: 380, deliberate: 560 };
  const STAGGER = { tight: 12, step: 24, relaxed: 40, cap: 240 };
  const DIST = { micro: 2, sm: 6, md: 12, lg: 24 };

  // ── 缓动：三次贝塞尔求值（Newton + 二分兜底）
  function cubicBezier(x1, y1, x2, y2) {
    const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
    const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
    const sx = (t) => ((ax * t + bx) * t + cx) * t, sy = (t) => ((ay * t + by) * t + cy) * t;
    const dsx = (t) => (3 * ax * t + 2 * bx) * t + cx;
    function solve(x) {
      let t = x;
      for (let i = 0; i < 8; i++) { const e = sx(t) - x; if (Math.abs(e) < 1e-6) return t; const d = dsx(t); if (Math.abs(d) < 1e-6) break; t -= e / d; }
      let lo = 0, hi = 1; t = x;
      for (let i = 0; i < 32; i++) { const v = sx(t); if (Math.abs(v - x) < 1e-6) break; if (v < x) lo = t; else hi = t; t = (lo + hi) / 2; }
      return t;
    }
    const f = (x) => (x <= 0 ? 0 : x >= 1 ? 1 : sy(solve(x)));
    f.css = `cubic-bezier(${x1}, ${y1}, ${x2}, ${y2})`;
    return f;
  }
  // ── 弹簧：与 CSS linear() 同一组采样点（二阶阻尼振子；snappy ζ=0.62 超调 8.4%，gentle ζ=0.76 超调 2.5%）
  const SNAPPY = [[0, 0], [.05, .073], [.10, .241], [.15, .443], [.20, .638], [.25, .803], [.30, .928], [.36, 1.024], [.42, 1.071], [.48, 1.084], [.56, 1.069], [.65, 1.039], [.75, 1.012], [.85, .997], [.94, .993], [1, 1]];
  const GENTLE = [[0, 0], [.04, .054], [.08, .177], [.12, .33], [.18, .556], [.24, .742], [.32, .906], [.40, .989], [.48, 1.021], [.54, 1.025], [.64, 1.019], [.76, 1.008], [.88, 1.002], [1, 1]];
  function piecewise(pts) {
    const f = (u) => { if (u <= 0) return 0; if (u >= 1) return 1; let i = 1; while (pts[i][0] < u) i++; const [x0, y0] = pts[i - 1], [x1, y1] = pts[i]; return y0 + ((y1 - y0) * (u - x0)) / (x1 - x0); };
    f.css = `linear(${pts.map(([x, y], i) => (i === 0 || i === pts.length - 1 ? String(y) : `${y} ${Math.round(x * 100)}%`)).join(', ')})`;
    return f;
  }
  const EASE = {
    standard: cubicBezier(0.2, 0, 0, 1),        // 屏幕内的状态和位置变化
    emphasized: cubicBezier(0.2, 0.8, 0.2, 1),  // 焦点过渡、圆形揭开、镜头
    decelerate: cubicBezier(0, 0, 0, 1),        // 进入视口
    accelerate: cubicBezier(0.3, 0, 1, 1),      // 离开视口
    snappy: piecewise(SNAPPY),                  // 干脆的触感：按钮回弹、冒泡、戳一下
    gentle: piecewise(GENTLE),                  // 丝滑落定：面板、卡片、FLIP 落地
  };
  /** 帧率无关的指数逼近系数：x += (target - x) * Motion.damp(λ, dt)；λ=16 约 220ms 收敛 97% */
  const damp = (lambda, dt) => 1 - Math.exp(-lambda * Math.max(0, dt));
  const stagger = (i, step = STAGGER.step, cap = STAGGER.cap) => Math.min(Math.max(0, i) * step, cap);

  // ── 减少动态
  const mq = typeof matchMedia === 'function' ? matchMedia('(prefers-reduced-motion: reduce)') : null;
  const rmListeners = new Set();
  if (mq && mq.addEventListener) mq.addEventListener('change', () => { document.documentElement.dataset.motion = mq.matches ? 'reduced' : 'full'; rmListeners.forEach((fn) => { try { fn(mq.matches); } catch (e) {} }); });

  // ── CSS：令牌 + 公共 keyframes + 入场规则 + 主题揭开 + 减少动态归零
  const CSS = `
:root{--dur-instant:${DUR.instant}ms;--dur-fast:${DUR.fast}ms;--dur-base:${DUR.base}ms;--dur-slow:${DUR.slow}ms;--dur-deliberate:${DUR.deliberate}ms;
--ease-standard:${EASE.standard.css};--ease-emphasized:${EASE.emphasized.css};--ease-decelerate:${EASE.decelerate.css};--ease-accelerate:${EASE.accelerate.css};
--spring-snappy:${EASE.snappy.css};--spring-gentle:${EASE.gentle.css};
--stagger-tight:${STAGGER.tight}ms;--stagger-step:${STAGGER.step}ms;--stagger-relaxed:${STAGGER.relaxed}ms;--stagger-cap:${STAGGER.cap}ms;
--dist-micro:${DIST.micro}px;--dist-sm:${DIST.sm}px;--dist-md:${DIST.md}px;--dist-lg:${DIST.lg}px;--scale-press:.97;--scale-pop-from:.96;
--vt-x:50vw;--vt-y:50vh;--vt-r:120vmax}
@keyframes wh-enter-up{from{opacity:0;translate:0 var(--dist-sm)}to{opacity:1;translate:0 0}}
@keyframes wh-pop-in{from{opacity:0;scale:var(--scale-pop-from);translate:0 var(--dist-sm)}to{opacity:1;scale:1;translate:0 0}}
@keyframes wh-fade-in{from{opacity:0}to{opacity:1}}
@keyframes wh-fade-out{to{opacity:0;scale:.992}}
@keyframes wh-shimmer{from{transform:translateX(-100%)}to{transform:translateX(100%)}}
@keyframes wh-typing-dot{0%,70%,100%{transform:translateY(0);opacity:.35}35%{transform:translateY(-3px);opacity:1}}
@keyframes wh-baton-beat{0%{transform:rotate(-24deg);animation-timing-function:cubic-bezier(.45,0,.2,1)}28%{transform:rotate(28deg);animation-timing-function:cubic-bezier(.2,.8,.2,1)}42%{transform:rotate(18deg);animation-timing-function:cubic-bezier(.3,0,.2,1)}100%{transform:rotate(-24deg)}}
@keyframes wh-crown-bob{0%,100%{transform:translateY(0) rotate(-2deg)}50%{transform:translateY(-2px) rotate(2deg)}}
@keyframes wh-theme-reveal{from{clip-path:circle(0px at var(--vt-x) var(--vt-y))}to{clip-path:circle(var(--vt-r) at var(--vt-x) var(--vt-y))}}
[data-enter]{animation:wh-enter-up var(--dur-base) var(--ease-decelerate) both;animation-delay:min(calc(var(--i,0) * var(--stagger-step)),var(--stagger-cap))}
[data-enter="pop"]{animation-name:wh-pop-in}
[data-enter="fade"]{animation-name:wh-fade-in}
html.vt-theme *,html.vt-theme *::before,html.vt-theme *::after{view-transition-name:none!important}
html.vt-theme::view-transition-old(root),html.vt-theme::view-transition-new(root){animation:none;mix-blend-mode:normal}
html.vt-theme::view-transition-old(root){z-index:1}
html.vt-theme::view-transition-new(root){z-index:2;animation:wh-theme-reveal var(--dur-deliberate) var(--ease-emphasized) both}
@media (prefers-reduced-motion: reduce){
:root{--dur-instant:0ms;--dur-fast:100ms;--dur-base:120ms;--dur-slow:120ms;--dur-deliberate:140ms;--stagger-tight:0ms;--stagger-step:0ms;--stagger-relaxed:0ms;--dist-micro:0px;--dist-sm:0px;--dist-md:0px;--dist-lg:0px;--scale-press:1;--scale-pop-from:1}
[data-enter]{animation-name:wh-fade-in}
[data-loop]{animation:none!important}
html.vt-theme::view-transition-new(root){animation:wh-fade-in 140ms linear both}}`;
  function injectCSS() {
    if (document.getElementById('motion-tokens')) return;
    const s = document.createElement('style'); s.id = 'motion-tokens'; s.textContent = CSS;
    (document.head || document.documentElement).prepend(s);   // 放在最前：面板自己的样式可以覆盖
    document.documentElement.dataset.motion = mq && mq.matches ? 'reduced' : 'full';
  }

  // ── 帮手 1：View Transition（视图切换 / 主题圆形揭开）
  function withViewTransition(fn, { x, y } = {}) {
    const root = document.documentElement, reduce = api.reduced, hasOrigin = Number.isFinite(x) && Number.isFinite(y);
    if (typeof document.startViewTransition !== 'function' || (reduce && !hasOrigin)) { fn(); return Promise.resolve(); }
    if (hasOrigin && !reduce) {
      const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
      root.style.setProperty('--vt-x', `${x}px`); root.style.setProperty('--vt-y', `${y}px`); root.style.setProperty('--vt-r', `${Math.ceil(r)}px`);
    }
    if (hasOrigin) root.classList.add('vt-theme');
    root.dataset.transitioning = hasOrigin ? 'theme' : 'view';
    const done = () => { root.classList.remove('vt-theme'); delete root.dataset.transitioning; };
    let vt;
    try { vt = document.startViewTransition(() => { fn(); }); } catch (e) { done(); fn(); return Promise.resolve(); }
    return vt.finished.catch(() => {}).finally(done);   // 连点被打断时忽略 AbortError
  }

  // ── 帮手 2：FLIP（opts: {selector, key(el), sources:[额外快照的容器], cross:'跨区飞入的容器'}）
  function flip(container, mutate, opts = {}) {
    if (!container) { mutate(); return; }
    const selector = opts.selector || '[data-flip-key]';
    const keyOf = opts.key || ((el) => el.dataset.flipKey || '');
    const sources = [container, ...(opts.sources || [])].filter(Boolean);
    const first = new Map();
    for (const root of sources) for (const el of root.querySelectorAll(selector)) {
      const k = keyOf(el); if (k && el.offsetParent !== null && !first.has(k)) first.set(k, { rect: el.getBoundingClientRect(), cross: root !== container });
    }
    mutate();   // 状态先行：DOM 在第 0 帧就是终态
    if (api.reduced) return;
    let n = 0;
    for (const el of container.querySelectorAll(selector)) {
      const k = keyOf(el); if (!k || el.offsetParent === null) continue;
      for (const a of el.getAnimations()) a.cancel();
      const last = el.getBoundingClientRect(), prev = first.get(k);
      if (!prev) {
        el.animate([{ opacity: 0, transform: `translateY(-${DIST.sm}px)` }, { opacity: 1, transform: 'none' }], { duration: 220, delay: stagger(n++, 18, 180), easing: EASE.decelerate.css, fill: 'backwards' });
        continue;
      }
      const dx = prev.rect.left - last.left, dy = prev.rect.top - last.top;
      if (Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5) continue;
      const sx = prev.cross ? prev.rect.width / Math.max(1, last.width) : 1, sy = prev.cross ? prev.rect.height / Math.max(1, last.height) : 1;
      el.animate([{ transformOrigin: 'top left', transform: `translate(${dx}px, ${dy}px) scale(${sx}, ${sy})` }, { transformOrigin: 'top left', transform: 'none' }],
        { duration: prev.cross ? DUR.slow : DUR.base, delay: prev.cross ? 0 : stagger(n++, STAGGER.tight, 120), easing: prev.cross ? EASE.gentle.css : EASE.standard.css, fill: 'backwards' });   // 错峰等待期间停在旧位置，不先跳到终点再闪回
    }
  }

  // ── 帮手 3：数字滚动（opts: {duration, delay, format(n)}）
  function countUp(el, to, opts = {}) {
    if (!el) return;
    const target = Number(to);
    if (!Number.isFinite(target)) { el.textContent = String(to ?? ''); return; }
    const decimals = Number.isInteger(target) ? 0 : Math.min(2, (String(target).split('.')[1] || '').length);
    const nf = new Intl.NumberFormat(document.documentElement.lang || 'zh-CN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
    const format = opts.format || ((v) => nf.format(v));
    const finalText = format(target);
    const prevRaw = Number(el.dataset.value);
    const from = Number.isFinite(prevRaw) ? prevRaw : 0;
    el.dataset.value = String(target); el.setAttribute('aria-label', finalText); el.style.fontVariantNumeric = 'tabular-nums';
    if (el._cuRaf) { cancelAnimationFrame(el._cuRaf); el._cuRaf = 0; }
    if (api.reduced || Math.abs(target - from) < 1e-9) { el.textContent = finalText; return; }
    const duration = opts.duration || 420, t0 = performance.now() + (opts.delay || 0);
    const step = (now) => {
      const u = Math.max(0, Math.min(1, (now - t0) / duration)), e = 1 - Math.pow(1 - u, 4);
      const cur = from + (target - from) * e;
      el.textContent = u < 1 ? format(decimals ? +cur.toFixed(decimals) : Math.round(cur)) : finalText;
      el._cuRaf = u < 1 ? requestAnimationFrame(step) : 0;
    };
    el._cuRaf = requestAnimationFrame(step);
  }

  // ── 帮手 4：只给新插入的节点挂入场动画（--i 用来错峰；动画结束后摘掉，重排时不会重播）
  function enter(nodes, kind) {
    let i = 0;
    for (const el of nodes instanceof Element ? [nodes] : Array.from(nodes || [])) {
      if (!(el instanceof Element)) continue;
      if (api.reduced) continue;   // 减少动态：不挂入场动画（状态本来就在第 0 帧写好了）
      el.style.setProperty('--i', String(i++)); el.dataset.enter = kind || '';
      // animationend 会冒泡：子元素的动画先结束时不能提前摘掉，只认这个节点自己的那一次
      const done = (e) => { if (e.target !== el) return; el.removeEventListener('animationend', done); delete el.dataset.enter; el.style.removeProperty('--i'); };
      el.addEventListener('animationend', done);
    }
  }

  const api = {
    dur: DUR, stagger: STAGGER, dist: DIST, ease: EASE, cubicBezier, damp,
    staggerDelay: stagger,
    get reduced() { return !!(mq && mq.matches); },
    onReducedChange(fn) { rmListeners.add(fn); return () => rmListeners.delete(fn); },
    withViewTransition, flip, countUp, enter, css: CSS,
  };
  window.Motion = api;
  if (typeof document !== 'undefined') injectCSS();
})();
