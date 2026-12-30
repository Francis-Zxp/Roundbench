/* 会商的操作（v4.12）：停止、到此收尾、接着跑、换一位回答、再查一次。
   都放在用户这时会看的地方：停止在正在进行的记录页头；接着跑、换一位在它停下来的那一行。
   停止要再点一次：按钮原地变成「确定停止？」，三秒后自己还原，不弹窗。手机只读，不出现任何操作。
   状态的名称和记号一律用 NowState；谁现在用不了（没登录、没安装、额度用完）也只在这里判断一次，开一场和额度卡共用。 */
window.JobActions = (() => {
  'use strict';
  const ARM = 3000;
  const busy = new Map();      // 记录编号 → 正在做的操作（stop / wrap / resume / recheck）
  const checked = new Map();   // 刚按过「再查一次」的结果，留 8 秒：same 还是没核实，off 没连上、没查成
  const left = new Map();      // 停止之后还会把手上那条写完的成员（Antigravity 是用户自己开着的应用）。停止的回执里才有，只在这次打开面板期间记着
  let armed = null, tools = null, toolsAt = 0, scanning = null, bar = null;
  const usable = () => HTTP && !REMOTE && !PHONE.matches;

  /* ---------- 这一场现在是什么状态 ---------- */
  const nowOf = r => Live.now(r);
  const stateOf = r => Live.state(r);
  const LIVE = new Set(['queued', 'starting', 'running']), SOFT = new Set(['stopped', 'interrupted', 'unknown']);
  const isLive = r => LIVE.has(stateOf(r));
  /* 自己停的、中断的、待核实的都不是出错：返回状态名，其余返回空 */
  const soft = r => { const s = r ? stateOf(r) : ''; return SOFT.has(s) ? s : ''; };
  const leaves = r => stateOf(r) === 'stopped' && left.get(r.id) || [];
  const told = r => ({same:tr('flow.stillUnknown'), off:tr('flow.uncheck')})[checked.get(r?.id)] || '';
  const say = r => { const s = soft(r); return s === 'stopped' ? NowState.word(s, LANG()) + (leaves(r).length ? ' · ' + tr('flow.leftIt') : '') : s === 'unknown' && told(r) || (s ? staleMessage(r) : ''); };
  /* 这一场用了多少：1.5 万 token · 3 次调用。缓存是输入里的一部分，不重复加 */
  function cost(r, v){
    const c = r?.cost || v?.cost, n = c ? (c.in || 0) + (c.out || 0) : 0; if (!n) return '';
    const f = x => nfmt(x), tip = [tr('flow.costIn', {n:f(c.in || 0)}) + (c.cached ? tr('flow.costCached', {n:f(c.cached)}) : ''), tr('flow.costOut', {n:f(c.out || 0)})].join(' · ');
    return `<span class="num" title="${esc(tip)}">${esc([tr('flow.tokens', {n:big(n)}), c.calls ? trn('flow.calls', c.calls) : ''].filter(Boolean).join(' · '))}</span>`;
  }
  const cut = x => String(+x.toFixed(1));
  const big = n => LANG() === 'en' ? (n >= 1e6 ? cut(n / 1e6) + 'M' : n >= 1e4 ? cut(n / 1e3) + 'k' : nfmt(n)) : n >= 1e4 ? cut(n / 1e4) + tr('flow.wan') : nfmt(n);

  /* ---------- 谁现在用不了 ---------- */
  function why(e, d = D || {}){
    if (e === 'claude' && (d.claude_logged_in === false || d.claude_live?.error === 'not_logged_in')) return {kind:'login', text:tr('start.login')};
    if (tools?.get(e) === false || (e === 'antigravity' && d.antigravity?.start_error_code === 'missing')) return {kind:'missing', text:tr('start.missing')};
    const out = spent(e, d);
    return out && {kind:'out', reset:out.reset, text:out.reset ? tr('start.back', {t:until(out.reset)}) : tr('start.out')};
  }
  /* 哪个额度窗口已经用完、什么时候恢复。用完了就要等到重置，所以读数旧了也算；不知道何时重置的只认新鲜读数。
     Claude 先看 Roundbench 自己的登录（live），Antigravity 看它默认模型的那一档 */
  function spent(e, d = D || {}){
    const now = Date.now() / 1000, rows = (Array.isArray(d.quota_view?.[e]) ? d.quota_view[e] : []).filter(w => Number.isFinite(w?.used) && now < (w.gone_at ?? 0));
    const own = rows.filter(w => e === 'claude' ? w.src === 'live' : e === 'antigravity' && w.k === 'model');
    const full = (own.length ? own : rows).filter(w => w.used >= 100 && now < (w.reset || w.stale_at || 0));
    return full.length ? {reset:Math.max(...full.map(w => w.reset || 0)), rows:full} : null;
  }
  /* 本机装了哪些：开一场、换人之前查一次，五分钟内不重复查 */
  async function scan(){
    if (!usable() || (tools && performance.now() - toolsAt < 300000)) return tools;
    scanning ||= api('/api/tools').then(r => {
      if (Array.isArray(r?.tools)){ tools = new Map(r.tools.filter(t => t.supported).map(t => [t.id, t.installed !== false])); toolsAt = performance.now(); }
    }).catch(() => {}).finally(() => { scanning = null; });
    await scanning; return tools;
  }

  /* ---------- 记录页头：停止、到此收尾 ---------- */
  /* 还有下一轮可以省的时候才有「到此收尾」：最后一轮质询、总结、核验时按了也没有区别 */
  const canWrap = (r, n = nowOf(r)) => r.kind === 'debate' && n?.state === 'running' && !n.wrapping && (n.phase === 'open' ? n.rounds > 0 : n.phase === 'cross' && n.round < n.rounds);
  const slot = r => usable() && isLive(r) ? `<span class="ja" data-id="${esc(r.id)}"></span>` : '';
  const dots = '<span class="dots3" aria-hidden="true"><i></i><i></i><i></i></span>';
  function headHTML(r){
    const op = busy.get(r.id), n = nowOf(r), on = armed?.id === r.id;
    if (op === 'stop') return `<span class="ja-note" role="status">${esc(tr('flow.stopping'))}${dots}</span>`;
    const wrap = op === 'wrap' || n?.wrapping ? `<span class="ja-note" role="status">${esc(tr('flow.wrapping'))}</span>`
      : canWrap(r, n) ? `<button type="button" class="btn ja-wrap" data-ja="wrap" data-id="${esc(r.id)}">${esc(tr('flow.wrap'))}</button>` : '';
    const stop = `<button type="button" class="btn ja-stop${on ? ' armed' : ''}" data-ja="stop" data-id="${esc(r.id)}"${on ? ` style="min-width:${armed.w}px;--at:${Math.round(armed.at - performance.now())}ms"` : ''}>${on ? '' : SVG.stop}<span>${esc(tr(on ? 'flow.stopSure' : 'flow.stop'))}</span></button>`;
    return (on ? '' : wrap) + stop;
  }
  /* 页头每次重画之后把按钮放回去：倒计时接着走，焦点不丢 */
  function mount(){
    const el = $('#phd .ja'), r = el && M?.recs.get(el.dataset.id); if (!r) return;
    const h = headHTML(r); if (el.dataset.h === h) return;
    const k = el.contains(document.activeElement) || keepFocus ? 'stop' : '';
    el.innerHTML = h; el.dataset.h = h; keepFocus = false;
    if (k) el.querySelector('.ja-stop')?.focus({preventScroll:true});
  }
  let keepFocus = false;
  function disarm(){
    if (!armed) return; clearTimeout(armed.t); armed = null; mount();
  }
  function stop(id, el){
    if (armed?.id === id) { clearTimeout(armed.t); armed = null; return run('stop', id); }
    if (armed) clearTimeout(armed.t);
    armed = {id, at:performance.now(), w:Math.ceil(el.parentNode.getBoundingClientRect().width), t:setTimeout(disarm, ARM)};
    keepFocus = true; mount();
  }

  /* 一场用一个输入框。重画时把它搬回「正在写」后面，回执和草稿都跟着这一场。 */
  function noteTarget(r){
    const n = nowOf(r);
    if (n?.state !== 'running' || !['open', 'cross'].includes(n.phase)) return null;
    return canWrap(r, n) ? n.round + 1 : isEng(r.moderator_engine) ? 'summary' : null;
  }
  function noteForm(r, v, next){
    if (!next || !usable() || !Array.isArray(v.notes) || ['summary', 'verify'].includes(v.progress_detail?.stage)) return null;
    const page = OPEN, id = r.id;
    if (!page.noteForm){
      const form = page.noteForm = document.createElement('form');
      form.className = 'cz ja-write'; form.dataset.open = '0';
      form.innerHTML = `<div class="cz-top"><input class="cz-q" type="text" maxlength="2000" autocomplete="off"><button class="cz-go" type="submit" disabled>${SVG.ret}</button></div>`;
      const q = form.querySelector('input'), go = form.querySelector('button');
      q.oninput = () => { go.disabled = q.readOnly || !q.value.trim(); };
      q.oncompositionstart = () => { page.composing = true; };
      q.oncompositionend = () => { page.composing = false; if (OPEN === page) scheduleRender(); };
      form.onsubmit = async ev => {
        ev.preventDefault();
        if (page.composing || go.disabled || !usable()) return;
        const text = q.value.trim();
        q.readOnly = go.disabled = true;
        try {
          const j = await api('/api/note', {id, text});
          q.value = '';
          if (OPEN === page){
            if (!page.notes.some(x => x.t === j.note.t)) page.notes.push(j.note);
            const view = window.COUNCIL_VIEW[id];
            if (view && TAB === 'tr'){
              renderRecBody(view, M.recs.get(id));
              const b = $('#pbd'); b.scrollTop = b.scrollHeight;
            }
          }
          refreshNow();
        } catch(e){ toast(e.message || tr('panel.err.partial'), true); }
        finally { q.readOnly = false; q.oninput(); if (q.isConnected && document.activeElement === document.body) q.focus({preventScroll:true}); }
      };
    }
    const form = page.noteForm, q = form.querySelector('input'), go = form.querySelector('button');
    q.placeholder = tr(next === 'summary' ? 'flow.noteMod' : 'flow.noteNext'); q.setAttribute('aria-label', q.placeholder);
    go.title = tr('flow.send'); go.setAttribute('aria-label', go.title);
    return form;
  }

  /* ---------- 停在哪、下一步按什么 ---------- */
  const point = p => NowState.phase({phase:p.phase, round:p.round}, LANG());
  const at = (key, p) => tr(key, {p}).replace(/(\d)(?=[\u4e00-\u9fff])/g, '$1 ');   // 「从质询 1 接着跑」：数字后面留一格
  const btn = (act, r, label, pri, extra = '') => { const on = busy.get(r.id) === act;
    return `<button type="button" class="btn${pri ? ' pri' : ''}" data-ja="${act}" data-id="${esc(r.id)}"${on ? ' disabled aria-busy="true"' : ''}${extra}>${esc(on && act === 'resume' ? tr('flow.resuming') : label)}${on ? dots : ''}</button>`; };
  const askable = r => r?.kind === 'ask' && isFinished(r) && isEng(r.engines?.[0]);
  const otherIds = r => memberIds().filter(e => e !== engId(r.engines?.[0]) && !why(e));
  /* 换一位回答：直接列出现在能用的成员，点谁就由谁来答 */
  function others(r, small, name = !small){
    if (!usable() || !askable(r)) return '';
    const ids = otherIds(r); if (!ids.length) return '';
    return `<span class="ja-alt${small ? ' sm' : ''}" role="group" aria-label="${esc(tr('flow.other'))}">${name ? `<span>${esc(tr('flow.other'))}</span>` : ''}${ids.map(e =>
      `<button type="button" class="ja-one" data-ja="other" data-id="${esc(r.id)}" data-e="${esc(e)}" title="${esc(tr('flow.otherTo', {name:mname(e)}))}" aria-label="${esc(tr('flow.otherTo', {name:mname(e)}))}">${av(e, small ? 22 : 20)}${small ? '' : `<span>${esc(mname(e))}</span>`}</button>`).join('')}</span>`;
  }
  /* 一条需要处理的会商，按钮只给最有用的那几个 */
  function fix(r, small){
    if (!usable() || !r) return '';
    const st = stateOf(r), p = nowOf(r)?.resume;
    if (st === 'unknown') return btn('recheck', r, tr('flow.recheck'), !small);
    if (r.kind === 'debate') return p && ['interrupted', 'error', 'stopped'].includes(st) ? btn('resume', r, p.phase ? at('flow.resumeAt', point(p)) : tr('flow.resume'), !small) : '';
    if (!['error', 'interrupted', 'stopped'].includes(st) || !askable(r)) return '';
    const was = engId(r.engines[0]), out = why(was) || !memberIds().includes(was);   // 原来那位现在用不了、或已经不在了：不放「再问一次」，直接换人
    return (out ? '' : btn('again', r, tr('panel.ask.again'), false)) + others(r, small, !small || !!out);
  }
  /* 记录页最下面的一条：哪里停了、留下多少、按钮在右边。滚动时贴着底边，读到哪都按得到 */
  function barHTML(r, progress){
    const st = stateOf(r); if (r.kind !== 'debate' || LIVE.has(st) || st === 'done') return '';
    const act = fix(r); if (!act && st !== 'stopped') return '';
    const p = nowOf(r)?.resume, n = nowOf(r);
    const spot = p?.phase ? point(p) : progress || '';
    const more = [spot ? at('flow.stoppedAt', spot) : '', p?.saved ? trn('flow.saved', p.saved) : ''].filter(Boolean).join(' · ');
    const main = st === 'unknown' ? say(r) : NowState.word(st, LANG()), still = leaves(r).map(e => mname(engId(e))).join(LANG() === 'zh' ? '、' : ', ');
    return `<div class="ja-bar" data-state="${st}">${NowState.mark(st, 16)}<span class="ja-t"><b>${esc(main)}</b>${more ? `<span>${esc(more)}</span>` : ''}${still ? `<span>${esc(tr('flow.left', {name:still}))}</span>` : ''}</span>${act ? `<span class="ja-act">${act}</span>` : ''}</div>`;
  }

  /* ---------- 动手 ---------- */
  function repaint(){ mount(); if (SEL.type === 'rec'){ PANE_SIG = ''; renderPane(true); } else if (SEL.type === 'home') renderPane(true); }
  async function run(act, id){
    if (busy.get(id) === act || !canWrite()) return;   // 同一个操作不重复发；换了操作（停下后马上接着跑）就由新的接手
    const was = stateOf(M.recs.get(id)), path = {stop:'/api/stop', wrap:'/api/wrapup', resume:'/api/resume'}[act];   // 先记下原来的状态：实况可能比回执先到
    busy.set(id, act); keepFocus = act === 'stop'; act === 'resume' ? repaint() : mount();
    try {
      const j = await api(path, {id});
      if (act === 'stop' && Array.isArray(j.left) && j.left.length) left.set(id, j.left); else left.delete(id);
      /* 等面板数据真的变了再收起「正在停止」：不先画一个还没发生的状态 */
      for (let i = 0; i < 24 && busy.get(id) === act; i++){
        await refreshNow(); const x = M.recs.get(id), st = stateOf(x);
        if (act === 'wrap' ? nowOf(x)?.wrapping || st !== 'running' : st !== was) break;
        await new Promise(f => setTimeout(f, 400));
      }
    } catch(e){ toast(e.message || tr('panel.err.partial'), true); }
    finally { if (busy.get(id) === act) busy.delete(id); repaint(); }
  }
  /* 真的读到新数据才算查过。轮询自己吞掉错误；也可能正好有一次在路上，等它回来再读。
     refreshNow 先把两份数据的指纹清空，读到了才会重新填上。页面被藏起来时不读，返回空：回来时会自己读 */
  async function reread(){
    for (let i = 0; i < 3; i++){
      for (let n = 0; n < 130 && (dataBusy || indexBusy); n++) await new Promise(f => setTimeout(f, 100));
      await refreshNow().catch(() => {});
      if (document.hidden) return null;
      if (lastGen && lastIdx) return true;
      if (dataFailed || indexFailed) return false;
    }
    return false;
  }
  /* 待核实：重新读一遍数据。还是核实不了、或者没连上，都说出来，不让人以为没点到，也不拿旧数据当结果 */
  async function recheck(id){
    if (busy.has(id)) return;
    busy.set(id, 'recheck'); checked.delete(id); repaint();
    const t0 = performance.now(), got = await reread();
    await new Promise(f => setTimeout(f, Math.max(0, 600 - (performance.now() - t0))));
    busy.delete(id);
    if (got === false || got && stateOf(M.recs.get(id)) === 'unknown'){ checked.set(id, got ? 'same' : 'off'); setTimeout(() => { if (checked.delete(id)) repaint(); }, 8000); }
    repaint();
  }
  document.addEventListener('click', ev => {
    const b = ev.target.closest('[data-ja]');
    if (!b){ if (armed) disarm(); return; }
    ev.stopPropagation(); if (b.disabled) return;
    const id = b.dataset.id, act = b.dataset.ja;
    if (act === 'stop') return stop(id, b);
    if (armed) disarm();
    if (act === 'again') return askAgain(id);
    if (act === 'other') return askAgain(id, b.dataset.e);
    if (act === 'recheck') return recheck(id);
    run(act, id);
  }, true);
  addEventListener('keydown', ev => { if (ev.key === 'Escape' && armed){ ev.stopPropagation(); disarm(); } }, true);

  const st = document.createElement('style'); st.id = 'job-actions-css';
  st.textContent = `
.ja-write .cz-top{align-items:center}
.ja-write .cz-go{justify-content:center;width:36px;padding:0}
.ja-write .cz-go:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
.ja-msg .bubble{border-radius:18px}
.ja-msg .bubble::before{display:none}   /* 旁边没有头像，不带小尖角；手机上它还会把页面撑宽 1 px */
.ja-msg .bubble-body{white-space:pre-wrap}
.ja-msg .msg-extra{margin-top:5px}
.ja{display:inline-flex;align-items:center;gap:8px}
.ja:empty{display:none}
.ja .btn svg{width:14px;height:14px;margin-left:-3px}
.ja-stop{position:relative;overflow:hidden;transition:background var(--dur-fast),color var(--dur-fast)}
[data-theme] .btn.ja-stop.armed,[data-theme] .btn.ja-stop.armed:hover{background:color-mix(in srgb,var(--bad) 14%,var(--s1));box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--bad) 46%,transparent);color:var(--bad);font-weight:600}
/* 三秒的倒计时画在按钮底下：走完就还原 */
.ja-stop.armed::after{content:"";position:absolute;left:0;right:0;bottom:0;height:2px;background:currentColor;opacity:.8;transform-origin:0 50%;animation:ja-drain ${ARM}ms linear var(--at,0ms) both}
@keyframes ja-drain{to{transform:scaleX(0)}}
.ja-note{display:inline-flex;align-items:center;gap:8px;height:32px;padding:0 4px;font:500 12.5px/1 var(--font);color:var(--ink2);white-space:nowrap}
.ja-note .dots3 i,.ja-act .dots3 i{width:4px;height:4px;background:currentColor}
.ja-alt{display:inline-flex;align-items:center;flex-wrap:wrap;gap:6px;color:var(--ink3);font:400 12px/1.4 var(--font)}
.ja-alt>span:first-child{margin-right:2px}
.ja-one{appearance:none;display:inline-flex;align-items:center;gap:5px;height:28px;padding:0 10px 0 5px;border:0;border-radius:8px;background:var(--s2);box-shadow:inset 0 0 0 1px var(--hair2);color:var(--ink1);font:500 12.5px/1 var(--font);cursor:pointer;transition:background var(--dur-fast),box-shadow var(--dur-fast)}
.ja-one:hover{background:var(--s3)}
.ja-alt.sm{gap:4px;flex-wrap:nowrap}
.ja-alt.sm .ja-one{width:28px;padding:0;justify-content:center}
.ja-bar{position:sticky;bottom:-20px;z-index:3;display:flex;align-items:center;flex-wrap:wrap;gap:8px 12px;margin:20px 0 0;padding:12px 12px 12px 16px;font-size:13px;line-height:20px}
/* 正文滚到它后面时先淡出去，下面不露出半行字 */
.ja-bar::before{content:"";position:absolute;z-index:-2;inset:-20px calc(-1*var(--pbd-r,24px)) -12px -24px;background:linear-gradient(transparent,var(--s1) 20px);pointer-events:none}
.ja-bar::after{content:"";position:absolute;z-index:-1;inset:0;border-radius:14px;background:var(--s2);box-shadow:inset 0 1px 0 var(--hi),0 0 0 1px var(--hair2),var(--sh2);pointer-events:none}
:is([data-theme="obsidian"],[data-theme="dark"]) .ja-bar::after{background:var(--s3)}
@media (max-width:760px){.ja-bar::before{left:-16px;right:calc(-1*var(--pbd-r,16px))}}
.ja-t{flex:1 1 200px;min-width:0;display:flex;flex-wrap:wrap;gap:0 10px;overflow-wrap:anywhere}
.ja-t b{font-weight:600;color:var(--ink1)}.ja-t span{color:var(--ink3)}
.ja-act{display:inline-flex;align-items:center;flex-wrap:wrap;gap:8px 12px}
.is-fail .ja-act{margin-top:10px}
.is-soft{--c:var(--st-stop);--cs:var(--s2)}
.is-soft .bubble{--bl:var(--hair2)}
.is-soft .fail-t{display:flex;align-items:center;gap:7px;color:var(--ink2)}
.st-off{color:var(--st-stop)}
.set-old{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:0 0 16px;padding:10px 10px 10px 14px;border-radius:12px;background:color-mix(in srgb,var(--warn) 10%,transparent);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--warn) 26%,transparent);font-size:13px;color:var(--ink1)}`;
  document.head.append(st);

  return {nowOf, stateOf, isLive, usable, why, spent, scan, canWrap, slot, mount, noteTarget, noteForm, others, fix, barHTML, askable, otherIds, point, busy, disarm, soft, say, told, cost, get armed(){ return armed; }, get tools(){ return tools; }, set tools(v){ tools = v; }};
})();
