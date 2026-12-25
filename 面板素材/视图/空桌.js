/* 第一次使用（v4.12）：
   一、一条记录都没有时，每一页都是同一个画面：小家伙坐在空桌边，一句点一下就能复制的话，再加「看演示」。
   二、读不到数据时也用这个画面：原因和「重试」放在主区中间；手机上放在列表的位置。
   三、小屋第一帧画出来之前，先放一张小屋的剪影。角度和大小按小屋取景的同一套算法算（场景/工作室.js 的 fit），真的画面淡入时正好盖在上面。 */
window.EmptyTable = (() => {
  'use strict';
  const WOOD = {light:['#DEC7A5', '#CDB08A', '#B08F66'], dark:['#8D7558', '#75604A', '#54442F'], glass:['#D8CCBC', '#C6B7A4', '#A39581'], obsidian:['#A37C55', '#86643F', '#5B432B']};
  const none = () => !!M && !!(D || X) && !M.recs.size && !M.soloTopics.length;

  /* ---- 画面：地上一圈影子，三位坐在桌子后面，桌面是空的 ---- */
  function scene(faces){
    const who = memberIds().slice(0, 3), [top, mid, low] = WOOD[curTheme()] || WOOD.obsidian;
    /* 图片下边留白约两成：这样放，桌沿正好挡住他们的下半身 */
    const seat = who.length === 3 ? [[46, 16], [130, 6], [214, 16]] : who.length === 2 ? [[82, 10], [178, 10]] : [[130, 6]];
    return `<div class="et-pic" aria-hidden="true"><svg viewBox="0 0 368 168"><ellipse cx="184" cy="138" rx="156" ry="25" fill="var(--s3)"/></svg>`
      + who.map((e, i) => `<img class="et-m" src="${esc(MEM.avatar(engId(e), faces[i % faces.length]))}" alt="" draggable="false" style="left:${seat[i][0]}px;top:${seat[i][1]}px">`).join('')
      + `<svg viewBox="0 0 368 168"><defs><linearGradient id="etT" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${mid}"/><stop offset="1" stop-color="${top}"/></linearGradient><linearGradient id="etS" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="${low}"/><stop offset=".5" stop-color="${mid}"/><stop offset="1" stop-color="${low}"/></linearGradient><radialGradient id="etL"><stop offset="0" stop-color="#FFE9C4" stop-opacity=".5"/><stop offset="1" stop-color="#FFE9C4" stop-opacity="0"/></radialGradient></defs>
        <path d="M168 118h32l6 24a22 6 0 0 1-44 0z" fill="${low}"/>
        <path d="M66 100v8a118 27 0 0 0 236 0v-8z" fill="url(#etS)"/><ellipse cx="184" cy="100" rx="118" ry="27" fill="url(#etT)"/><ellipse cx="184" cy="98" rx="74" ry="15" fill="url(#etL)"/><path d="M66.5 100a117.5 26.5 0 0 0 235 0" fill="none" stroke="#fff" stroke-opacity=".28" stroke-width="1"/></svg></div>`;
  }
  const canTry = () => HTTP && !REMOTE && !PHONE.matches;
  function ask(){ const e = memberIds().filter(e => e !== 'claude').find(e => window.JobActions?.why(e)?.kind !== 'missing') || 'codex'; return tr('flow.try', {name:mname(e)}); }
  function html(){
    const line = ask();
    return `<div class="et">${scene(['normal', 'closed', 'normal'])}<h3>${esc(tr('panel.empty.none'))}</h3>`
      + (canTry() ? `<button type="button" class="et-say" data-et="copy" data-say="${esc(line)}" aria-label="${esc(tr('panel.chat.copy') + ' ' + line)}"><span>${esc(line.trim())}<i aria-hidden="true">${LANG() === 'zh' ? '……' : ' …'}</i></span>${SVG.copy}</button>` : '')
      + `<button type="button" class="btn ghost et-demo" data-et="demo">${SVG.play}<span>${esc(tr('flow.demo'))}</span></button></div>`;
  }
  /* 整页都是空的：返回 true 表示已经画好，调用的地方不用再画图表 */
  function show(kind){
    if (!none()) return false;
    if (stopData){ stopData(); stopData = null; }   // 正看着图时记录被删光：图先收掉，下一场来了才会重新画
    setBody(html(), 'empty|' + kind + '|' + LANG() + '|' + curTheme()); return true;
  }
  /* 读不到数据：电脑上画在主区中间；手机上主区还没打开，画在列表的位置。左栏原来写着「正在读取」，一起收掉 */
  function fail(){
    const go = HTTP ? `<button type="button" class="btn pri" data-et="retry">${esc(tr('panel.stats.retry'))}</button>` : `<a class="btn pri" href="${localPanelURL()}">${esc(tr('panel.notice.open'))}</a>`;
    const h = `<div class="et" role="alert">${scene(['closed', 'closed', 'closed'])}<h3>${esc(tr('panel.notice.title'))}</h3>${HTTP && !REMOTE ? `<p>${tr('panel.notice.server')}</p>` : ''}${go}</div>`;
    document.getElementById('now').replaceChildren(); document.getElementById('navlist').innerHTML = PHONE.matches ? h : '';
    PANE_SIG = ''; setBody(PHONE.matches ? '' : h, 'fail');
    return true;
  }
  matchMedia('(max-width:760px)').addEventListener('change', () => { if (!D && !X && document.querySelector('.et[role="alert"]')) fail(); });
  /* 看演示：到小屋去，等小屋准备好就从第一幕开始 */
  function demo(){
    STUDIO_MODE = 'room'; select({type:'studio'}, true);
    const t0 = Date.now(), wait = setInterval(() => {
      if (SEL.type !== 'studio' || Date.now() - t0 > 20000) return clearInterval(wait);
      if (!HALL) return; clearInterval(wait); if (!HALL.isDemo()) HALL.setDemo(true); paneStudio();
    }, 120);
  }
  document.addEventListener('click', async e => {
    const b = e.target.closest?.('[data-et]'); if (!b) return;
    if (b.dataset.et === 'demo') return demo();
    if (b.dataset.et === 'retry'){ b.disabled = true; await refreshNow(); b.disabled = false; return; }
    const faces = [...b.closest('.et').querySelectorAll('.et-m')], was = faces.map(x => x.src);
    try { await navigator.clipboard.writeText(b.dataset.say); toast(tr('flow.tryCopied')); } catch(err){ toast(b.dataset.say, true); return; }
    memberIds().slice(0, 3).forEach((m, i) => { if (faces[i]) faces[i].src = MEM.avatar(engId(m), 'happy'); });
    setTimeout(() => faces.forEach((x, i) => { x.src = was[i]; }), 1600);
  });

  /* ---- 小屋的剪影 ---- */
  const R = {x0:-6, x1:6, z0:-4.5, z1:4.5, h:3, t:.3, s:.38}, AZ = 36 * Math.PI / 180, FILL = .94;
  function project(w, h){
    const out = [], hw = (R.x1 - R.x0 + R.t + .06) / 2, hd = (R.z1 - R.z0 + R.t + .06) / 2, cx = (R.x0 + R.x1) / 2 - R.t / 2, cz = (R.z0 + R.z1) / 2 - R.t / 2;
    for (const x of [cx - hw, cx + hw]) for (const z of [cz - hd, cz + hd]) for (const y of [-R.s, 0]) out.push([x, y, z]);
    for (const [x, z] of [[R.x0 - R.t, R.z0 - R.t], [R.x1, R.z0 - R.t], [R.x1, R.z0], [R.x0 - R.t, R.z1], [R.x0, R.z1]]) out.push([x, R.h, z]);
    const uv = el => ([x, y, z]) => [x * Math.cos(AZ) - z * Math.sin(AZ), y * Math.cos(el) - Math.sin(el) * (x * Math.sin(AZ) + z * Math.cos(AZ))];
    const box = el => { const p = out.map(uv(el)), u = p.map(a => a[0]), v = p.map(a => a[1]), b = {l:Math.min(...u), r:Math.max(...u), b:Math.min(...v), t:Math.max(...v)}; return {...b, asp:(b.r - b.l) / (b.t - b.b)}; };
    const rad = d => d * Math.PI / 180, asp = w / h; let lo = 31, hi = 40, el = lo;
    if (box(rad(lo)).asp > asp){ if (box(rad(hi)).asp >= asp) el = hi; else { for (let i = 0; i < 14; i++){ const m = (lo + hi) / 2; if (box(rad(m)).asp > asp) lo = m; else hi = m; } el = (lo + hi) / 2; } }
    const E = box(rad(el)), f = uv(rad(el)), k = Math.min(w * FILL / (E.r - E.l), h * FILL / (E.t - E.b));
    const at = (x, y, z) => { const [u, v] = f([x, y, z]); return [w / 2 + (u - (E.l + E.r) / 2) * k, h / 2 - (v - (E.t + E.b) / 2) * k]; };
    return {at, k, el:rad(el)};
  }
  const poly = (at, pts, cls) => `<path class="${cls}" d="M${pts.map(p => at(...p).map(n => n.toFixed(1)).join(' ')).join('L')}Z"/>`;
  function ghostSVG(w, h){
    const {at, k, el} = project(w, h), T = {x:-.94, z:-.72, r:1.02, y:.42};
    const disc = (x, y, z, r, cls) => { const [a, b] = at(x, y, z); return `<ellipse class="${cls}" cx="${a.toFixed(1)}" cy="${b.toFixed(1)}" rx="${(r * k).toFixed(1)}" ry="${(r * k * Math.sin(el)).toFixed(1)}"/>`; };
    const back = (x0, x1, y0, y1, cls) => poly(at, [[x0, y0, R.z0], [x1, y0, R.z0], [x1, y1, R.z0], [x0, y1, R.z0]], cls), side = (z0, z1, y0, y1, cls) => poly(at, [[R.x0, y0, z0], [R.x0, y0, z1], [R.x0, y1, z1], [R.x0, y1, z0]], cls);
    const X0 = R.x0 - R.t, Z0 = R.z0 - R.t;
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true">`
      + poly(at, [[X0, -R.s, R.z1], [R.x1, -R.s, R.z1], [R.x1, 0, R.z1], [X0, 0, R.z1]], 'g3') + poly(at, [[R.x1, -R.s, Z0], [R.x1, -R.s, R.z1], [R.x1, 0, R.z1], [R.x1, 0, Z0]], 'g3')
      + poly(at, [[R.x0, 0, R.z0], [R.x1, 0, R.z0], [R.x1, 0, R.z1], [R.x0, 0, R.z1]], 'g1')
      + poly(at, [[R.x0, 0, R.z0], [R.x1, 0, R.z0], [R.x1, R.h, R.z0], [R.x0, R.h, R.z0]], 'g2') + poly(at, [[R.x0, 0, R.z0], [R.x0, 0, R.z1], [R.x0, R.h, R.z1], [R.x0, R.h, R.z0]], 'g2 g2l')
      + poly(at, [[X0, R.h, Z0], [R.x1, R.h, Z0], [R.x1, R.h, R.z0], [R.x0, R.h, R.z0], [R.x0, R.h, R.z1], [X0, R.h, R.z1]], 'g3') + poly(at, [[X0, 0, R.z1], [R.x0, 0, R.z1], [R.x0, R.h, R.z1], [X0, R.h, R.z1]], 'g3') + poly(at, [[R.x1, 0, Z0], [R.x1, 0, R.z0], [R.x1, R.h, R.z0], [R.x1, R.h, Z0]], 'g3')
      + side(-3.5, -1.1, .95, 2.5, 'g4') + back(-2.86, .98, .62, 2.78, 'g4') + back(4.87, 5.81, 0, 2.25, 'g4')
      + disc(T.x, .01, T.z, 2.25, 'g5') + disc(T.x, .2, T.z, T.r, 'g3') + disc(T.x, T.y, T.z, T.r, 'g6') + `</svg>`;
  }
  const ghost = () => `<div class="hall-ghost" id="hallGhost" aria-hidden="true"></div>`;
  function paint(){
    const g = document.getElementById('hallGhost'), w = g?.clientWidth, h = g?.clientHeight;
    if (g && !g.dataset.seen){ g.dataset.seen = 1; new ResizeObserver(paint).observe(g); }   // 刚插进页面时高度还是 0，等有了大小再画
    if (!w || !h) return;
    const sig = w + 'x' + h; if (g.dataset.sig !== sig){ g.dataset.sig = sig; g.innerHTML = ghostSVG(w, h); }
  }

  const st = document.createElement('style'); st.id = 'empty-table-css';
  st.textContent = `
.et{display:flex;flex-direction:column;align-items:center;justify-content:center;min-height:min(62vh,560px);padding:24px 16px 56px;text-align:center}
.pbd>.et{margin:auto;min-height:100%}
.navlist>.et{min-height:0;padding:20px 12px 32px}.navlist>.et .et-pic{zoom:.84}
body:has(#pbd>.et[role="alert"]) #insp{visibility:hidden}   /* 没有数据时右栏只剩一个「额度」标题 */
.studio-view .et,.data-view .et{flex:1}
.et-pic{position:relative;flex:none;width:368px;height:168px;margin:0 -8px 20px}
.et-pic svg{position:absolute;inset:0;width:368px;height:168px}
.et-m{position:absolute;width:108px;height:auto}
.et h3{margin:0 0 16px;font:600 16px/24px var(--font);color:var(--ink1)}
.et p{max-width:44ch;margin:-8px 0 20px;font-size:13px;line-height:1.7;color:var(--ink2)}
.et p code{white-space:nowrap;padding:1px 6px;border-radius:6px;background:var(--s3);font-size:12px}
.et-say{appearance:none;display:inline-flex;align-items:center;gap:12px;height:44px;padding:0 14px 0 20px;border:0;border-radius:14px;background:var(--s2);box-shadow:inset 0 1px 0 var(--hi),0 0 0 1px var(--ring),var(--sh);color:var(--ink1);font:500 14px/1 var(--font);cursor:pointer;transition:transform .16s ease-out}
.et-say i{font-style:normal;color:var(--ink4)}:lang(zh) .et-say i{position:relative;top:-.3em}
.et-say svg{width:16px;height:16px;color:var(--ink3)}
.et-say:hover svg{color:var(--ink1)}.et-say:active{transform:scale(.985)}
.et-demo{margin-top:12px}.et-demo svg{width:14px;height:14px}
.hall-ghost{position:absolute;inset:0;pointer-events:none;opacity:1;transition:opacity .45s ease-out,visibility 0s .45s}
@keyframes et-breathe{50%{opacity:.45}}
.hall-ghost svg{display:block;animation:et-breathe 2.4s ease-in-out infinite}
.hall-ghost path,.hall-ghost ellipse{fill:color-mix(in srgb,var(--ink1) var(--m),var(--s1))}
.hall-ghost .g1{--m:5%}.hall-ghost .g2{--m:9%}.hall-ghost .g2l{--m:7%}.hall-ghost .g3{--m:15%}.hall-ghost .g4{--m:13%}.hall-ghost .g5{--m:9%}.hall-ghost .g6{--m:20%}
.hall-wrap:has(.hall3d-canvas:not(.is-warming)) .hall-ghost{opacity:0;visibility:hidden}
.hall-wrap:has(.hall3d-canvas:not(.is-warming)) .hall-ghost svg{animation-play-state:paused}
.hall-wrap:has(>#hallHost[hidden]) .hall-ghost,.hall-wrap:has([data-mount="failed"]) .hall-ghost{display:none}
@media (prefers-reduced-motion:reduce){.hall-ghost svg{animation:none}}`;
  document.head.append(st);
  return {none, html, show, fail, demo, ghost, paint, project, ghostSVG};
})();
