/* 走动（v4.12）：只用键盘也走得顺，手机上读长记录时页头让位。
   一、第一下 Tab 是「跳到正文」。左栏整个算一站，里面用方向键走，Tab 离开。
   二、打开一条记录后，焦点在标题上；这时 PageDown、空格、上下键直接翻正文。
   三、列表、卡片每次重画后，焦点按编号回到原来那一项；那一项没了就落在原来的位置上。
   四、手机上往下读，页头收成一行（返回、标题、标签页）；往上翻或回到顶部再展开。只动 transform，正文不跳。
   五、有滚动条的窗口里，滚动条一直留着位置、算在右边距里：正文右边和页头对齐，换页、内容变长都不左右跳。
       触屏上用系统自己的细滚动条，不占位置（自定义的会一直占着 10 像素）。 */
window.PaneNav = (() => {
  'use strict';
  const STYLE = `
.skip{position:fixed;left:16px;top:16px;z-index:90;height:36px;padding:0 16px;border:0;border-radius:10px;background:var(--accent);color:var(--on-accent);font:500 13px/36px var(--font);box-shadow:var(--pop);cursor:pointer;transform:translateY(calc(-100% - 24px));transition:transform var(--dur-fast,.16s) ease-out}
.skip:focus{transform:none}
#paneTitle{outline-offset:6px;border-radius:4px}
@supports selector(::-webkit-scrollbar){@media (hover:hover) and (pointer:fine){
  body:not(.studio-view,.data-view) #pane>.pbd{--pbd-r:14px;scrollbar-gutter:stable;padding-right:var(--pbd-r)}
}
@media (hover:hover) and (pointer:fine) and (max-width:760px){body:not(.studio-view,.data-view) #pane>.pbd{--pbd-r:6px}}}
@media (hover:none) and (pointer:coarse){*{scrollbar-width:thin}}
.phd-mini{display:none}
@media (max-width:760px){
  #pane.lift>.phd{position:absolute;inset:0 0 auto;z-index:5;background:var(--s1);transition:transform .24s cubic-bezier(.2,.8,.2,1),visibility 0s}
  #pane.lift>.pbd{padding-top:calc(var(--phd-h,0px) + 12px);scroll-padding-top:calc(60px + env(safe-area-inset-top))}
  #pane.lift:not(.scrolled)>.phd{background:none}   /* 没滚动时下面没有字，透出背景的渐变 */
  #pane.lift.mini>.phd{transform:translateY(-100%);visibility:hidden;transition:transform .24s cubic-bezier(.2,.8,.2,1),visibility 0s .24s}
  #pane.lift>.phd-mini{position:absolute;inset:0 0 auto;z-index:4;display:flex;align-items:center;gap:4px;height:calc(52px + env(safe-area-inset-top));padding:env(safe-area-inset-top) 12px 0 8px;background:var(--s1);box-shadow:0 1px 0 var(--hair);visibility:hidden;transition:visibility 0s .24s}
  #pane.lift.mini>.phd-mini{visibility:visible;transition:none}
  /* 断线条在最上面时已经让出了刘海，这里不再让一次 */
  [data-paused] #pane.lift>.phd-mini{height:52px;padding-top:0}
  [data-paused] #pane.lift>.pbd{scroll-padding-top:60px}
  .phd-mini .back{background:none;min-width:44px;height:44px}
  .phd-mini .pm-t{appearance:none;flex:1 1 72px;min-width:56px;height:44px;padding:0;border:0;background:none;color:var(--ink1);font:600 14px/44px var(--font);text-align:left;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .phd-mini .pm-old{flex:none;font-size:12px;color:var(--warn-t,var(--warn))}
  .phd-mini .seg{flex:0 1 auto;min-width:0;margin-left:8px}
  .phd-mini .seg>button{flex:0 1 auto;min-width:0;padding:0 8px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
}
@media (max-width:760px) and (prefers-reduced-motion:reduce){#pane.lift>.phd,#pane.lift.mini>.phd,#pane.lift>.phd-mini{transition:none}}`;
  const PHONE_MQ = matchMedia('(max-width:760px)'), CALM = matchMedia('(prefers-reduced-motion:reduce)');
  const el = s => document.querySelector(s);
  const FOCUSABLE = 'button:not(:disabled),input:not(:disabled),summary,a[href]';
  const seen = e => e.getClientRects().length > 0;

  /* ---- 三、重画后找回焦点 ---- */
  const KEYS = ['act', 'key', 'pk', 'open', 'quota', 'quotaChip', 'quotaGroup', 'f', 'tab', 'view', 'ja', 'e', 'id', 'show', 'eng'];
  const dash = k => k.replace(/[A-Z]/g, c => '-' + c.toLowerCase());
  function selectorOf(e){
    if (e.id) return '#' + CSS.escape(e.id);
    const own = KEYS.filter(k => k in e.dataset).map(k => `[data-${dash(k)}="${CSS.escape(e.dataset[k])}"]`).join('');
    if (!own) return '';
    const p = e.dataset.pk ? null : e.parentElement?.closest('[data-pk]');
    return (p ? `[data-pk="${CSS.escape(p.dataset.pk)}"] ` : '') + e.tagName.toLowerCase() + own;
  }
  let last = null;   // 最近一次焦点：在哪个盒子里、怎么再找到它、排第几
  function remember(e){
    const box = e.target.closest?.('#navlist,#now,#nfil,#quota,#inspBody,#phd,#pbd'); if (!box){ last = null; return; }
    last = {box, el:e.target, sel:selectorOf(e.target), i:[...box.querySelectorAll(FOCUSABLE)].filter(seen).indexOf(e.target)};
  }
  function restore(){
    if (!last || last.el.isConnected || document.activeElement && document.activeElement !== document.body || document.hidden && !document.hasFocus()) return;
    const {box, sel, i} = last; if (!box.isConnected || !seen(box)) return;
    const near = box.id === 'pbd' ? null : [...box.querySelectorAll(FOCUSABLE)].filter(seen);
    const to = sel && box.querySelector(sel) || near && i >= 0 && near[Math.min(i, near.length - 1)];
    if (to && seen(to)) to.focus({preventScroll:true});
  }

  /* ---- 一、左栏一站 ---- */
  const railItems = () => [...el('.rail').querySelectorAll(FOCUSABLE)].filter(e => seen(e) && !e.closest('.pmenu'));
  let stop = null, stopSel = '';
  function rail(){
    const box = el('.rail'); if (!box) return;
    const items = railItems(), one = !PHONE_MQ.matches;
    if (!one){ items.forEach(e => { if (e.tabIndex < 0) e.removeAttribute('tabindex'); }); return; }
    if (!stopSel || !stop?.isConnected || !items.includes(stop)) stop = stopSel && box.querySelector(stopSel) || box.querySelector('#navlist .it.cur') || box.querySelector('#views [aria-current="page"]') || items[0];
    for (const e of items){ const t = e === stop ? 0 : -1; if (e.tabIndex !== t) e.tabIndex = t; }
  }
  function railKey(e){
    if (PHONE_MQ.matches || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return;
    if (!/^(Arrow(Up|Down|Left|Right)|Home|End)$/.test(e.key) || e.target.closest('.pmenu')) return;
    const text = e.target.matches('input'); if (text && !/^Arrow(Up|Down)$/.test(e.key)) return;
    const items = railItems(), i = items.indexOf(e.target); if (i < 0) return;
    const to = e.key === 'Home' ? items[0] : e.key === 'End' ? items.at(-1) : items[i + (/Down|Right/.test(e.key) ? 1 : -1)];
    e.preventDefault(); if (!to) return;
    to.focus(); to.scrollIntoView({block:'nearest'});
  }

  /* ---- 二、打开后到标题，翻页键翻正文 ---- */
  function toTitle(){
    const t = el('#paneTitle'); if (!t) return;
    t.tabIndex = -1; t.focus({preventScroll:true});
  }
  const reading = () => ['home', 'proj', 'rec', 'topic'].includes(SEL.type);
  function page(e){
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || activeDialog || setOpen() || !reading()) return;
    const a = document.activeElement; if (a && a !== document.body && a.id !== 'paneTitle') return;
    const b = el('#pbd'), h = b.clientHeight; if (PHONE_MQ.matches || b.scrollHeight <= h) return;
    const by = {PageDown:h * .88, PageUp:-h * .88, ArrowDown:56, ArrowUp:-56, ' ':e.shiftKey ? -h * .88 : h * .88}[e.key];
    if (by == null && e.key !== 'Home' && e.key !== 'End') return;
    e.preventDefault();
    const top = by != null ? b.scrollTop + by : e.key === 'Home' ? 0 : b.scrollHeight;
    b.scrollTo({top, behavior:/^Arrow/.test(e.key) || CALM.matches ? 'auto' : 'smooth'});
  }

  /* ---- 四、手机页头 ---- */
  let mini, y0 = 0, way = 0, lifted = false, at = '', since = 0;   // since：这一页是什么时候打开的
  const full = () => el('#phd').offsetHeight;
  function setMini(on){ const p = el('#pane'); if (p.classList.contains('mini') !== on) p.classList.toggle('mini', on); }
  /* 元信息放不下、换了行时，行尾不留一个孤零零的「·」 */
  function dots(){
    const mid = e => e.offsetTop + e.offsetHeight / 2, all = [...document.querySelectorAll('#phd .pmeta>.msep')];
    const off = all.map(s => !s.nextElementSibling || mid(s.nextElementSibling) - mid(s) > 8);
    all.forEach((s, i) => { s.style.visibility = off[i] ? 'hidden' : ''; });
  }
  function lift(){
    dots();
    const now = SEL.type + '|' + SEL.key; if (now !== at){ at = now; since = Date.now(); setMini(false); }   // 换了一页：先给完整的页头
    const p = el('#pane'), h = el('#phd'), on = PHONE_MQ.matches && h.classList.contains('rec');
    if (on !== lifted){ lifted = on; p.classList.toggle('lift', on); if (!on){ setMini(false); p.style.removeProperty('--phd-h'); } }
    if (!on) return;
    const v = full() + 'px'; if (p.style.getPropertyValue('--phd-h') !== v) p.style.setProperty('--phd-h', v);
    fill();
  }
  function fill(){
    const old = NowState.Feed.stale ? NowState.word('stale', LANG(), {t:hm(new Date(NowState.Feed.last))}) : '';
    const tabs = el('#tabs'), h2 = el('#paneTitle'), title = h2 ? h2.textContent.slice(h2.querySelector('.sr')?.textContent.length || 0) : '';
    const html = `<button class="back" type="button" data-act="back" aria-label="${esc(tr('panel.back'))}">${SVG.back}</button><button class="pm-t" type="button">${esc(title)}</button>`
      + (old ? `<span class="pm-old num">${esc(old)}</span>` : '')
      + (tabs?.children.length ? `<span class="seg" role="tablist" aria-label="${esc(tr('panel.tab.aria'))}">${[...tabs.children].map(b => `<button type="button" role="tab" data-tab="${esc(b.dataset.tab)}" aria-selected="${b.getAttribute('aria-selected')}" aria-label="${esc(b.textContent)}">${esc(b.dataset.tab === 'q' ? tr('flow.tabQ') : b.textContent)}</button>`).join('')}</span>` : '');
    if (mini.dataset.h !== html){ mini.innerHTML = html; mini.dataset.h = html; }
  }
  function scrolled(){
    if (!lifted) return;
    const b = el('#pbd'), y = Math.max(0, Math.min(b.scrollTop, b.scrollHeight - b.clientHeight)), d = y - y0; y0 = y;
    if (pmenuOpen()) return;
    way = d > 0 ? Math.max(0, way) + d : Math.min(0, way) + d;
    if (y <= full() - 52) setMini(false);
    else if (LAST_INPUT <= since) way = 0;   // 打开话题会自动停到最后一轮，这不算往下读
    else if (way > 12) setMini(true); else if (way < -28) setMini(false);
  }

  function start(){
    const st = document.createElement('style'); st.id = 'pane-nav-css'; st.textContent = STYLE; document.head.append(st);
    const pane = el('#pane'), pbd = el('#pbd'), phd = el('#phd');
    for (const s of ['.rail', '#navlist']) el(s).tabIndex = -1;   // 能滚动的盒子自己不占一站
    mini = document.createElement('div'); mini.className = 'phd-mini'; phd.after(mini);
    mini.addEventListener('click', e => { if (e.target.closest('.pm-t')) pbd.scrollTo({top:0, behavior:CALM.matches ? 'auto' : 'smooth'}); });
    el('#skip')?.addEventListener('click', toTitle);
    document.addEventListener('focusin', e => { remember(e); const r = e.target.closest?.('.rail'); if (r && !e.target.closest('.pmenu') && !PHONE_MQ.matches){ stop = e.target; stopSel = selectorOf(stop); rail(); } });
    document.addEventListener('focusout', e => { if (e.target.isConnected && !e.relatedTarget && document.hasFocus()) setTimeout(() => { if (last?.el === e.target && e.target.isConnected && document.activeElement === document.body) last = null; }, 0); });
    el('.rail').addEventListener('keydown', railKey);
    addEventListener('keydown', page);
    /* 从左栏、总览、检查器打开一页后，焦点跟过去 */
    document.addEventListener('click', e => {
      if (PHONE_MQ.matches || !e.target.closest?.('.rail,#pbd,#insp')) return;
      const was = SEL.type + '|' + SEL.key + '|' + SEL.pk;
      setTimeout(() => { if (was !== SEL.type + '|' + SEL.key + '|' + SEL.pk && ['proj', 'rec', 'topic'].includes(SEL.type) && !activeDialog && !setOpen()) toTitle(); }, 0);
    }, true);
    const back = new MutationObserver(list => { restore(); if (list.some(m => m.target.closest?.('.rail'))) rail(); if (list.some(m => m.target === phd || m.target.id === 'tabs')) lift(); });
    for (const s of ['#navlist', '#now', '#nfil', '#quota', '#inspBody', '#pbd', '#phd']) if (el(s)) back.observe(el(s), {childList:true});
    /* 标签页是后来补进页头的，另外看着它 */
    new MutationObserver(() => { if (lifted) fill(); }).observe(phd, {subtree:true, childList:true, attributes:true, attributeFilter:['aria-selected']});
    new ResizeObserver(lift).observe(phd, {box:'border-box'});   // 刘海、断线条只改内边距，内容区不变，默认的量法看不出来
    pbd.addEventListener('scroll', scrolled, {passive:true});
    PHONE_MQ.addEventListener('change', () => { lift(); rail(); });
    NowState.Feed.on(() => { if (lifted) fill(); });
    lift(); rail();
  }
  addEventListener('DOMContentLoaded', start);
  return {toTitle, rail, lift, selectorOf, restore, get stop(){ return stop; }};
})();
