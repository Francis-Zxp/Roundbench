/* 总览（v4.12）：三秒看懂——谁在忙、什么要我看、最近做了什么。
   从上到下：开一场 → 进行中 → 需要你 → 今天 / 昨天 / 更早（滚到底接着加载）。统计在旁边（宽屏两栏）或另一页（页头切换）。
   各区各比各的：只换真的变了的那一行，正在看的位置、焦点、写到一半的问题都不动。
   状态的名称、记号、秒表都用 NowState；停下来的那几件事能做什么，问 JobActions。 */
window.Overview = (() => {
  'use strict';
  const STEP = 20, NEED = 5, DAY = 864e5, LATE = 3600e3;
  let tab = 'feed', shown = STEP, more = false, io = null, fit = null, rows0 = '', opened = null;
  const box = id => document.getElementById(id);
  const dayStart = (n = 0) => { const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() + n); return d; };

  /* ---------- 时间 ---------- */
  /* 列表已经按天分好组时只写几点；没分组的地方（窗口页）写「昨天 13:37」 */
  function timeOf(s, grouped){
    const t = T(s); if (!t || isNaN(t)) return '';
    if (t >= dayStart()) return hm(t);
    if (t >= dayStart(-1)) return grouped ? hm(t) : tr('panel.t.yesterday') + ' ' + hm(t);
    return t.getFullYear() === new Date().getFullYear() ? mdDate(t) : window.I18N ? I18N.date(t, {year:'numeric', month:'short', day:'numeric'}) : String(s).slice(0, 10);
  }
  /* 搜索框里写「昨天」「12月23日」「dec 23」「어제」：找那一天的；后面还有别的词就两样都要对上 */
  const MON = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
  const SAY = [[/今天|今日|오늘|\btoday\b/, 0, 1], [/前天|그저께|그제/, -2, 1], [/昨天|昨日|어제|\byesterday\b/, -1, 1]];
  let dayQ = null, dayV = null;
  function dayOf(q){
    const key = q + '|' + dayStart().getTime(); if (key === dayQ) return dayV;
    dayQ = key; dayV = null;
    const got = (m, from, to) => dayV = {from, to, rest:q.replace(m, ' ').replace(/\s+/g, ' ').trim()};
    const on = (y, m, d) => { const t = new Date(y, m - 1, d); return t.getMonth() === m - 1 && t.getDate() === d ? t : null; };
    /* 没写年份的日子是最近的那一次：12 月 30 日在 1 月初说的是去年 */
    const near = (m, d) => { const y = new Date().getFullYear(), t = on(y, m, d); return t && t > dayStart(1) ? on(y - 1, m, d) : t; };
    const next = t => { const x = new Date(t); x.setDate(x.getDate() + 1); return x; };
    for (const [rx, a, n] of SAY){ const m = q.match(rx); if (m) return got(m[0], dayStart(a), dayStart(a + n)); }
    let m, t;
    if ((m = q.match(/(\d{4})\s*[-/.年년]\s*(\d{1,2})\s*[-/.月월]\s*(\d{1,2})\s*[日号일]?/)) && (t = on(+m[1], +m[2], +m[3]))) return got(m[0], t, next(t));
    if ((m = q.match(/(\d{1,2})\s*[月월]\s*(\d{1,2})\s*[日号일]?/)) && (t = near(+m[1], +m[2]))) return got(m[0], t, next(t));
    if ((m = q.match(new RegExp(`\\b(${MON.join('|')})[a-z]*\\.?\\s+(\\d{1,2})\\b`))) && (t = near(MON.indexOf(m[1]) + 1, +m[2]))) return got(m[0], t, next(t));
    if ((m = q.match(new RegExp(`\\b(\\d{1,2})\\s+(${MON.join('|')})[a-z]*\\b`))) && (t = near(MON.indexOf(m[2]) + 1, +m[1]))) return got(m[0], t, next(t));
    if ((m = q.match(/^(\d{1,2})[-/](\d{1,2})(?=\s|$)/)) && (t = near(+m[1], +m[2]))) return got(m[0], t, next(t));
    if ((m = q.match(/^(\d{1,2})\s*[月월](?=\s|$)/)) && +m[1] >= 1 && +m[1] <= 12){ t = near(+m[1], 1); return t && got(m[0], t, new Date(t.getFullYear(), t.getMonth() + 1, 1)); }
    return null;
  }
  function onDay(q, it, p){
    const d = q && dayOf(q); if (!d) return null;
    const has = r => !d.rest || [r.title, r.excerpt, it.name, p.title].some(x => String(x || '').toLowerCase().includes(d.rest));
    for (const r of it.recs) for (const s of [r.started, r.finished]){
      const t = T(s); if (t && t >= d.from && t < d.to && has(r)) return {id:r.id, text:hm(t) + ' ' + cleanTitle(r.title), index:0, length:0};
    }
    return null;
  }

  /* ---------- 只换变了的那一行 ---------- */
  const node = h => { const t = document.createElement('template'); t.innerHTML = h.trim(); return t.content.firstElementChild; };
  function patch(list, rows){
    const old = new Map([...list.children].map(n => [n.dataset.k, n]));
    let at = list.firstElementChild;
    for (const [k, h] of rows){
      let n = old.get(k); old.delete(k);
      if (!n || n._h !== h){
        const x = node(h); x.dataset.k = k; x._h = h;
        if (n){
          const a = document.activeElement, had = n.contains(a) && (a.dataset.ja || a.dataset.act || a.dataset.ovo || ' '), e = had && a.dataset.e;
          if (at === n) at = x;
          n.replaceWith(x);
          if (had) (x.querySelector(e ? `[data-e="${CSS.escape(e)}"]` : `[data-ja="${had}"],[data-act="${had}"]`) || (x.matches('button') ? x : x.querySelector('button')))?.focus({preventScroll:true});
        }
        n = x;
      }
      if (n === at) at = at.nextElementSibling; else list.insertBefore(n, at);
    }
    old.forEach(n => n.remove());
  }
  /* 一个小节：没有内容就整个不出现 */
  function section(host, title, rows, extra = ''){
    if (!host) return;
    host.hidden = !rows.length;
    if (!rows.length){ host.replaceChildren(); return; }
    let head = host.querySelector(':scope>.h3'), list = host.querySelector(':scope>.rowlist');
    if (!head){ host.innerHTML = '<div class="h3"></div><div class="rowlist"></div>'; [head, list] = host.children; }
    const h = `<b>${esc(title)}</b>${extra}`; if (head._h !== h){ head.innerHTML = h; head._h = h; }
    patch(list, rows);
  }

  /* ---------- 进行中 ---------- */
  const lang = () => LANG();
  const guests = () => ((activityGuests && Live.fresh() ? activityGuests : Array.isArray(D?.guests) ? D.guests : [])
    .filter(g => g && MEM?.get(g.id) && Number.isFinite(g.since)));
  const away = g => g.state === 'writing' ? 'writing' : g.state === 'late' || (NowState.since(g.since) ?? 0) > LATE ? 'late' : 'out';
  const topicKey = g => String(g.job || '').replace(/^topic-/, '') || M.byName.get(g.topic) || '';
  const clock = sec => Number.isFinite(sec) ? `<b class="num" data-clk="${sec}"></b>` : '';
  const says = (names, key, st, face) => `<span class="ovs">${face ? av(names[0], 16) : ''}<b>${names.map(e => esc(mname(e))).join('<i>, </i>')}</b> <span data-st="${st}">${esc(NowState.word(key, lang()))}</span></span>`;
  const began = (r, n) => n?.began ?? (T(r.started)?.getTime() || 0) / 1000;
  /* 第二行：谁在做什么。只说正在动的那几位，等着的不提 */
  function doing(r, n){
    const st = JobActions.stateOf(r), out = [];
    if (Live.ended(r)) return esc(Live.phase(r));   // 刚结束、记录还没跟上的那一两秒
    if (st === 'queued'){ const a = n?.ahead ?? r.queue?.ahead; return a ? esc(NowState.word('ahead', lang(), {n:a})) : ''; }
    if (!n?.seats?.length) return esc(phaseOf(r));   // 旧版窗口写的记录没有席位：照它自己说的写，不猜
    if (n.phase === 'verify') return n.verify ? `<span class="num">${n.verify.join(' / ')}</span>` : '';
    const start = n.seats.filter(s => s.state === 'start'), write = n.seats.filter(s => s.state === 'write');
    if (start.length) out.push(says(start.map(s => s.id), 'seat.start', 'run'));
    if (write.length){
      out.push(says(write.map(s => s.id), 'seat.write', 'run'));
      const s = write[0], quiet = write.length === 1 && Live.quiet(s);
      if (quiet) out.push(`<span>${esc(Live.quietText(quiet))}</span>`);
      else if (write.length === 1 && s.doing && s.doing !== 'write') out.push(`<span>${esc(Live.act(s))}${s.what ? ` <em>${esc(s.what)}</em>` : ''}</span>`);
    }
    if (n.wrapping) out.push(`<span>${esc(tr('flow.wrapping'))}</span>`);
    return out.join('<i class="ovd">·</i>');
  }
  /* 右边站着的几位：在写的最显眼，交了稿的在笑，等着的退后半步，出错的叉叉眼；主持人戴皇冠 */
  const FACE = {done:'happy', fail:'x'};
  function bench(list){
    if (!list.length) return '';
    const label = list.map(s => mname(s.id) + (s.state ? ' ' + NowState.word('seat.' + s.state, lang()) : '')).join(' · ');
    return `<span class="ovb" role="img" aria-label="${esc(label)}">${list.map(s => `<i data-st="${esc(s.state || '')}" style="${window.Composer?.stand(s.id) || ''}">${s.role === 'mod' ? CROWN : ''}${av(s.id, 30, '', FACE[s.state] || 'normal')}</i>`).join('')}</span>`;
  }
  const link = (r, k) => `data-act="item" data-ovo="${esc(r.id)}" data-key="${esc(k)}" data-pk="${esc(r._pk)}"`;
  const itemKey = r => r._tk ? 't:' + r._tk : 'r:' + r.id;
  function liveRow(r){
    const n = JobActions.nowOf(r), st = JobActions.stateOf(r), title = cleanTitle(r.title) || r.thread || r.id;   // 写正在问的那句话：同一话题里可以有好几问在跑
    const seats = (n?.seats || (r.engines || []).filter(isEng).map(e => ({id:engId(e), role:'seat'}))).filter(s => s.role !== 'ask');
    const quiet = n?.seats?.some(s => s.state === 'write') && n.seats.every(s => s.state !== 'write' || Live.quiet(s));
    const phase = st === 'queued' ? NowState.word('queued', lang()) : NowState.phase(n, lang());
    return ['r:' + r.id, `<button type="button" class="ovl" ${link(r, itemKey(r))} data-state="${st}">${NowState.mark(quiet ? 'slow' : st, 16)}
      <span class="ov-t"${langAttr(title)}>${esc(title)}</span><span class="ov-s">${doing(r, n)}</span>${bench(seats)}<span class="ov-r">${clock(began(r, n))}<small>${esc(phase)}</small></span></button>`];
  }
  function guestRow(g, st){
    const k = topicKey(g), title = M.topics.get(k)?.name || g.topic || '';
    return ['g:' + (g.handoff || g.id), `<button type="button" class="ovl" data-ovt="${esc(k)}" data-state="${st}">${NowState.mark(st === 'writing' ? 'writing' : 'out', 16)}
      <span class="ov-t"${langAttr(title)}>${esc(title)}</span><span class="ov-s">${says([g.id], 'guest.' + st, st === 'writing' ? 'run' : 'wait', st === 'late')}</span>${st === 'late' ? '' : bench([{id:g.id, role:'guest', state:''}])}<span class="ov-r"><b class="num" data-span="${g.since}"></b>${st === 'late' ? '' : `<small>${esc(NowState.word('phase.handoff', lang()))}</small>`}</span></button>`];
  }
  function lives(){
    const now = r => JobActions.nowOf(r) || {state:r.state, began:began(r), ahead:r.queue?.ahead};
    const rs = NowState.sortLive(M.running, now), gs = guests().filter(g => away(g) !== 'late');
    return {n:NowState.count(rs, gs, now), rows:[...rs.map(liveRow), ...gs.map(g => guestRow(g, away(g)))]};
  }

  /* ---------- 需要你 ---------- */
  const seenOnce = () => opened ||= new Set(ss.get('ovSeen', []));
  /* 出错、中断、待核实、Muse 没带回的在前，没看过的结论在后。打开过就回到下面的历史里 */
  function needs(){
    const bad = [], good = [], skip = new Set(), at = s => T(s)?.getTime() || 0;
    for (const p of M.plist) for (const it of p.items){
      if (it.run) continue;
      const r = it.recs.find(x => isUnread(x) && JobActions.stateOf(x) !== 'stopped'), top = it.top, k = p.key + '|' + it.key;
      if (JobActions.stateOf(top) === 'unknown' && !seenOnce().has(top.id) && Date.now() - at(top.updated || top._last) < DAY) bad.push({t:at(top._last), it, p, r:top, k});
      else if (r) (JobActions.stateOf(r) === 'done' ? good : bad).push({t:at(r._last), it, p, r, k});
      else continue;
      skip.add(k);
    }
    for (const g of guests()) if (away(g) === 'late') bad.push({t:g.since * 1000, row:guestRow(g, 'late')});
    for (const x of Array.isArray(D?.returns) ? D.returns : []) if (x?.id && isUnread(x)) (x.fail ? bad : good).push({t:x.t * 1000, row:returnRow(x)});
    const byTime = (a, b) => b.t - a.t;
    return {skip, rows:[...bad.sort(byTime), ...good.sort(byTime)].map(x => x.row || needRow(x))};
  }
  function returnRow(x){
    const title = M.topics.get(x.key)?.name || x.topic || '';
    return ['x:' + x.id, `<button type="button" class="ovl" data-ovt="${esc(x.key || '')}" data-ret="${esc(x.id)}" data-state="${x.fail ? 'error' : 'done'}">${NowState.mark(x.fail ? 'error' : 'done', 16)}
      <span class="ov-t"${langAttr(title)}>${esc(title)}</span><span class="ov-s"><span class="ovs">${av(x.from, 16)}<b>${esc(mname(x.from))}</b> <span data-st="${x.fail ? 'fail' : 'done'}">${esc(NowState.word(x.fail ? 'guest.failed' : 'guest.returned', lang()))}</span></span></span><span class="ov-r"><small class="num">${esc(whenAt(x.t * 1000))}</small></span></button>`];
  }
  const whenAt = ms => { const d = new Date(ms); return timeOf(`${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${hm(d)}:00`); };
  function needRow({it, p, r, k}){
    const st = JobActions.stateOf(r), ok = st === 'done', n = JobActions.nowOf(r), resume = n?.resume, who = whoOf(r), name = cleanTitle(r.title) || it.name;
    const word = ok ? '' : `<span data-st="${st === 'error' ? 'fail' : 'stop'}">${esc(NowState.word(st, lang()))}</span>`;
    const why = ok ? r.excerpt || '' : st === 'error' ? startupErrorText(r) || r.error || '' : st === 'unknown' ? JobActions.told(r) : resume?.phase ? tr('flow.stoppedAt', {p:JobActions.point(resume)}) : '';
    const verdict = ok ? window.Verdict?.tag(r) || '' : '', act = JobActions.fix(r, true);
    return ['n:' + k, `<div class="ovl ovn" data-state="${st}">${NowState.mark(st, 16)}
      <button type="button" class="ov-t" ${link(r, it.key)}${it.type === 'topic' ? ` title="${esc('# ' + it.name)}"` : ''}><span${langAttr(name)}>${esc(name)}</span></button>
      <span class="ov-s">${ok ? `<span class="ovs">${who.map(e => av(e, 16)).join('')}${verdict ? verdict.replace('· ', '') : ''}</span>` : word}${why ? `${ok && !verdict ? '' : '<i class="ovd">·</i>'}<span class="ov-w"${langAttr(why)} title="${esc(short(why, 300))}">${esc(short(why, 160))}</span>` : ''}</span>
      ${act ? `<span class="ov-a">${act}</span>` : ''}<span class="ov-r"><small class="num">${esc(timeOf(r._last))}</small></span></div>`];
  }

  /* ---------- 今天、昨天、更早 ---------- */
  function days(skip){
    const all = [];
    for (const p of M.plist) for (const it of p.items) if (!it.run && !skip.has(p.key + '|' + it.key)) all.push([it, p]);
    all.sort((a, b) => b[0].last.localeCompare(a[0].last));
    const d0 = dayStart(), d1 = dayStart(-1), groups = [['today', tr('panel.t.today'), []], ['yesterday', tr('panel.t.yesterday'), []], ['earlier', tr('flow.earlier'), []]];
    for (const [it, p] of all.slice(0, shown)){
      const t = T(it.last); groups[t >= d0 ? 0 : t >= d1 ? 1 : 2][2].push([p.key + '|' + it.key, itemHTML(it, p, true)]);
    }
    return {groups:groups.filter(g => g[2].length), total:all.length};
  }

  /* ---------- 画 ---------- */
  const visible = el => !!el && el.getClientRects().length > 0;
  function drawLive(){
    const {n, rows} = lives();
    section(box('ovLive'), NowState.word('running', lang()), rows, n.queued || n.out ? `<em>${esc(NowState.countText(n, lang()))}</em>` : rows.length > 1 ? `<em>${nfmt(rows.length)}</em>` : '');
    tick();
    if (!rows.length) unhook = unhook?.(); else unhook ||= NowState.every(second);
  }
  function draw(){
    const main = box('ovMain'); if (!main) return;
    const {skip, rows} = needs(), d = days(skip), list = more || rows.length < NEED + 3 ? rows : rows.slice(0, NEED);   // 只多出一两件就直接列全
    const act = () => {
      drawLive();
      section(box('ovNeed'), tr('flow.need'), list, `<em>${nfmt(rows.length)}</em>`);
      const rest = rows.length - list.length, b = box('ovMore');
      b.hidden = !rest; if (rest) b.textContent = tr('panel.more.items', {n:rest, total:rows.length});
      const host = box('ovDays'); d.groups.forEach(([k]) => { if (!host.querySelector(`[data-k="${k}"]`)) host.append(node(`<section data-k="${k}"></section>`)); });
      const order = ['today', 'yesterday', 'earlier']; [...host.children].sort((a, b) => order.indexOf(a.dataset.k) - order.indexOf(b.dataset.k)).forEach((x, i) => { if (host.children[i] !== x) host.insertBefore(x, host.children[i]); });
      for (const x of host.children){ const g = d.groups.find(g => g[0] === x.dataset.k); section(x, g?.[1] || '', g?.[2] || []); }
    };
    /* 一件事从「进行中」到了「需要你」，或从「需要你」回到历史：让它自己走过去，不突然消失 */
    const sig = [...M.running.map(r => r.id), '|', ...list.map(x => x[0])].join(), moved = rows0 && rows0 !== sig && window.Motion && !Motion.reduced;
    rows0 = sig;
    if (moved) Motion.flip(main, act, {selector:'[data-k] .rowlist>*,#ovLive .rowlist>*,#ovNeed .rowlist>*', key:el => el.dataset.k?.replace(/^(?:n:.*\||[rn]:)/, '')}); else act();
    const end = box('ovEnd'); end.hidden = d.total <= shown;
    if (!end.hidden && io){ io.unobserve(end); io.observe(end); }
    drawStats();
  }
  function drawStats(){
    const el = box('homeStats'); if (!visible(el)) return;
    const sig = [statsVersion, curTheme(), lang(), statsFailed, !!STATS].join('|'); if (el.dataset.sig === sig) return;
    el.dataset.sig = sig;
    el.innerHTML = `<div class="h3"><b>${esc(tr('panel.home.stats'))}</b></div>` + statsNotice() + (STATS && window.DataViews ? DataViews.overviewHTML(STATS)
      : statsFailed ? '' : `<div class="ov4-wait"><span class="dots3"><i></i><i></i><i></i></span>${esc(tr('panel.loading.sum'))}</div>`);
    /* 日历按当时的宽度画：先把滚动条的位置占上，免得画完滚动条才出来，日历比卡片宽一截（触屏模拟、没有预留位置的窗口） */
    if (STATS && window.DataViews){ const b = $('#pbd').style; b.overflowY = 'scroll'; try { DataViews.overviewMount(el, STATS); } finally { b.overflowY = ''; } }
  }
  function header(){
    const n = (X && X.records_total) || (D && D.records_total) || M.recs.size;
    const seg = M.recs.size ? `<span class="seg ov-seg" role="group" aria-label="${esc(tr('panel.nav.home'))}">${[['feed', tr('flow.feed')], ['stats', tr('panel.home.stats')]].map(([k, t]) => `<button type="button" data-ov="${k}" aria-pressed="${tab === k}">${esc(t)}</button>`).join('')}</span>` : '';
    head({title:tr('panel.nav.home'), full:tr('panel.home.meta', {w:M.plist.filter(p => !p.unknown).length, n:nfmt(n)}), tools:seg});
  }
  function render(){
    if (!M.recs.size) tab = 'feed';   // 没有记录就没有统计，也没有切换的按钮：还停在「统计」会是一片空白
    header();
    const narrow = compactOverview.matches, none = !!window.EmptyTable?.none(), h = (narrow ? `<div class="home-quota" id="homeQuota" aria-label="${esc(tr('panel.insp.quota'))}"></div>` : '')
      + `<div class="ovx" id="ov" data-show="${tab}"><div class="ovx-m" id="ovMain"><div id="ovStart"></div><section id="ovLive" hidden></section><section id="ovNeed" hidden></section><button type="button" class="more pm" id="ovMore" hidden></button>`
      + `<div class="ov-recent" id="ovDays" data-view="recent"></div><div id="ovEnd" hidden aria-hidden="true"></div>${none ? EmptyTable.html() : ''}</div><aside class="home-stats" id="homeStats"${none ? ' hidden' : ''} aria-label="${esc(tr('panel.home.stats'))}"></aside></div>`;
    const sig = 'home|' + (narrow ? 'narrow' : 'desktop') + '|' + lang() + (none ? '|none|' + curTheme() : '');
    if (sig !== PANE_SIG && box('ov') && window.Composer?.wait(() => { if (SEL.type === 'home') render(); })) return draw();
    const back = window.Composer?.hold();
    if (setBody(h, sig)){
      shown = STEP; more = false; rows0 = '';
      io?.disconnect(); io = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting) && box('ovEnd')){ shown += STEP; draw(); } }, {root:$('#pbd'), rootMargin:'0px 0px 600px'});
      /* 右边的统计比窗口高时，滚到它的底再停住，不把下半截永远藏在外面 */
      fit?.disconnect(); fit = new ResizeObserver(() => { const s = box('homeStats'), b = $('#pbd'); if (!s) return; s.style.setProperty('--top', Math.min(0, b.clientHeight - s.offsetHeight - 32) + 'px'); drawStats(); });
      fit.observe(box('homeStats')); fit.observe($('#pbd'));
      box('ov').addEventListener('click', click, true);
    }
    box('ov').dataset.show = tab;
    window.Composer?.mount(box('ovStart')); back?.();
    if (narrow) renderQuota();
    draw(); loadStats();
  }
  /* 秒表：每秒只改数字。断线后 NowState.since() 自己停住 */
  function tick(){
    for (const el of document.querySelectorAll('#ov [data-clk]')){ const t = NowState.clock(NowState.since(+el.dataset.clk) ?? 0); if (el.textContent !== t) el.textContent = t; }
    for (const el of document.querySelectorAll('#ov [data-span]')){ const t = NowState.span(NowState.since(+el.dataset.span) ?? 0, lang()); if (el.textContent !== t) el.textContent = t; }
  }
  /* 和左栏同一只钟，同一刻跳；没有正在进行的、离开了总览就停 */
  let unhook;
  function second(){ if (SEL.type !== 'home' || !box('ovLive')) unhook = unhook?.(); else if (!document.hidden && M) drawLive(); }

  /* ---------- 点 ---------- */
  function click(ev){
    if (ev.target.closest('#ovMore')){ ev.stopPropagation(); more = true; draw(); return; }
    const t = ev.target.closest('[data-ovt]');
    if (t){ ev.stopPropagation(); const k = t.dataset.ovt; if (t.dataset.ret) sawReturn(t.dataset.ret); if (k && M.topics.has(k)) select({type:'topic', key:k, pk:''}, true); return; }
    const b = ev.target.closest('[data-ovo]'); if (!b) return;
    ev.stopPropagation(); const r = M.recs.get(b.dataset.ovo); if (!r) return;
    if (JobActions.stateOf(r) === 'unknown'){ seenOnce().add(r.id); ss.set('ovSeen', [...opened].slice(-200)); }
    if (b.dataset.key.startsWith('t:')) select({type:'topic', key:b.dataset.key.slice(2), pk:r._pk, focus:r.id}, true); else openRecord(r.id, true);
  }
  function sawReturn(id){
    const x = (D?.returns || []).find(x => x.id === id); if (!x || !isUnread(x)) return;
    READ.add(readKey(x)); saveRead();
    if (HTTP && !REMOTE) api('/api/seen', {ids:[id], by:'panel'}).catch(() => {});
  }
  document.addEventListener('click', ev => {
    const b = ev.target.closest('[data-ov]'); if (!b || b.dataset.ov === tab) return;
    tab = b.dataset.ov; box('ov').dataset.show = tab; header(); $('#pbd').scrollTop = 0; drawStats();
    document.querySelector(`[data-ov="${tab}"]`)?.focus({preventScroll:true});
  });

  const st = document.createElement('style'); st.id = 'overview-css';
  st.textContent = `
.ovx{display:grid;grid-template-columns:minmax(0,1fr);gap:0 24px;max-width:2200px}
.ovx-m{min-width:0}
.pbd>.home-quota{margin-bottom:20px}
.ovx section>.h3,.ovx .home-stats>.h3{margin:24px 0 8px;padding:0 4px}
.ovx .h3 em{font:500 12px/16px var(--font);font-style:normal;color:var(--ink3);font-variant-numeric:tabular-nums;letter-spacing:0}
.ovx-m>#ovStart:empty+section:not([hidden])>.h3,.ovx-m>#ovStart:empty+section[hidden]+section>.h3,.ovx-m>#ovStart:empty+section[hidden]+section[hidden]~.ov-recent>section:first-child>.h3{margin-top:0}
.ovx .ov-recent{margin-bottom:0;max-width:none}
/* 历史也是两行：窗口、谁答的、说了什么排成一行，和上面两区一样高 */
.ov-recent .it>.itx{display:grid;grid-column:2;grid-template-columns:fit-content(64%) minmax(0,1fr);column-gap:6px;min-width:0}
.ov-recent .it .i1{grid-column:1/-1}
.ov-recent .it .i2{grid-column:1;grid-row:2}
.ov-recent .it .ex{grid-column:2;grid-row:2;display:block;margin:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px;line-height:18px;color:var(--ink2)}
.ov-recent .it .ex::before{content:"·";margin-right:6px;color:var(--ink4)}
#ovEnd{height:1px}
.ovx .home-stats{max-width:none;min-width:0;container:ovstats/inline-size}
/* 旁边那一栏窄时，五个数字分两行放，字不折行 */
@container ovstats (max-width:620px) and (min-width:400px){.ov4-hero{grid-template-columns:repeat(3,minmax(0,1fr));row-gap:16px}.ov4-n:nth-child(3n+1){border-inline-start:0}}
.ovx[data-show="feed"]>.home-stats,.ovx[data-show="stats"]>.ovx-m{display:none}
.ovx[data-show="stats"]>.home-stats>.h3{display:none}
@container panebody (min-width:1180px){
  .ovx{grid-template-columns:minmax(0,1fr) minmax(400px,38%)}
  .ovx[data-show]>:is(.home-stats,.ovx-m){display:block}
  .ovx[data-show]>.home-stats>.h3{display:flex;margin:0;height:0;overflow:hidden}
  .ovx .home-stats{position:sticky;top:var(--top,0px);align-self:start}
  .ovx .ov4-row{grid-template-columns:minmax(0,1fr)}
}
@container pane (min-width:1228px){.ov-seg{display:none}}
/* 进行中、需要你：和下面的历史同一条左边线 */
.ovl{appearance:none;position:relative;display:grid;grid-template-columns:22px minmax(0,1fr) auto auto;grid-template-areas:"m t b r" "m s b r";column-gap:8px;align-items:center;width:100%;padding:10px 10px 10px 18px;border:0;border-radius:10px;background:none;color:inherit;font:inherit;text-align:left;cursor:pointer}
.ovl:hover,.ovn:has(.ov-t:hover){background:var(--hov)}
.ovl>.ns-mark{grid-area:m;justify-self:center}
.ov-t{grid-area:t;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font:500 13px/20px var(--font);color:var(--ink1)}
.ov-s{grid-area:s;display:flex;align-items:center;gap:6px;min-width:0;overflow:hidden;font:400 12px/18px var(--font);color:var(--ink3);white-space:nowrap}
.ov-s:empty{min-height:18px}
.ovs{display:inline-flex;align-items:center;gap:5px;flex:none}
.ovs b{font-weight:500;color:var(--ink2)}.ovs b i{font-style:normal}
.ov-s>span:not(.ovs):last-child,.ov-w{min-width:0;overflow:hidden;text-overflow:ellipsis}
.ov-s em{font-style:normal;color:var(--ink2)}
.ovd{flex:none;font-style:normal;color:var(--ink4)}
.ov-s [data-st="run"]{color:var(--st-run)}.ov-s [data-st="fail"]{color:var(--st-fail);flex:none}.ov-s [data-st="stop"]{color:var(--st-stop);flex:none}.ov-s [data-st="done"]{color:var(--st-done)}.ov-s [data-st="wait"]{color:var(--st-wait)}
.ov-s .vd{color:var(--ink3)}
.ov-r{grid-area:r;display:grid;justify-items:end;min-width:52px;padding-left:4px;font-variant-numeric:tabular-nums}
.ov-r b{font:500 13px/20px var(--font);color:var(--ink1)}
.ov-r small{font:400 12px/18px var(--font);color:var(--ink3);white-space:nowrap}
.ovb{grid-area:b;display:flex;align-items:flex-end;gap:2px;height:38px;padding:0 6px 0 4px}
.ovb i{position:relative;display:block;width:30px;height:30px;transition:opacity var(--dur-base)}
.ovb .av{display:block;translate:0 calc(var(--f,0)*30px)}
.ovb .crown{position:absolute;left:50%;top:calc(var(--h,0)*30px - 7px);width:11px;height:11px;margin-left:-5.5px;color:var(--gold);z-index:1}
[data-theme="glass"] .ovb .crown{color:#C2911A}
.ovb i[data-st="wait"]{opacity:.38}
.ovb i[data-st="write"]::after,.ovb i[data-st="start"]::after{content:"";position:absolute;left:7px;right:7px;bottom:-4px;height:2px;border-radius:1px;background:var(--st-run)}
.ovn{cursor:default}
.ovn>.ov-t{appearance:none;border:0;padding:0;background:none;text-align:left;cursor:pointer}
.ovn>.ov-t>span{display:block;overflow:hidden;text-overflow:ellipsis}
.ovn>.ov-t i{font-style:normal;color:var(--ink3);margin-right:2px}
.ovn>.ov-t::after{content:"";position:absolute;inset:0;border-radius:10px}
.ovn>.ov-t:focus-visible{outline:0}.ovn>.ov-t:focus-visible::after{outline:2px solid var(--focus);outline-offset:-2px}
.ov-a{grid-area:b;position:relative;z-index:1;display:flex;align-items:center;gap:8px;padding-left:8px}
.ov-a .btn{height:28px;padding:0 10px;font-size:12px}
.ovn[data-state="done"]>.ov-t{font-weight:600}
@container panebody (max-width:560px){
  .ov-recent .it>.itx{display:contents}
  .ov-recent .it>.ki{grid-column:1;grid-row:1}
  .ov-recent .it .i1{grid-column:2;grid-row:1}
  .ov-recent .it>.ir{grid-column:3;grid-row:1}
  .ov-recent .it .i2{grid-column:2/-1}
  .ov-recent .it .ex{grid-column:2/-1;grid-row:3}
  .ov-recent .it .ex::before{content:none}
  .ovl{grid-template-columns:22px minmax(0,1fr) auto}
  .ovl{grid-template-areas:"m t r" "m s s" "m b b"}
  .ovl:not(.ovn)>.ovb{display:none}
  .ovl>.ns-mark{align-self:start;margin-top:2px}
  .ov-r{min-width:0}.ovl:not(.ovn) .ov-r small{display:none}
  .ov-a{padding:8px 0 2px;flex-wrap:wrap}
}`;
  document.head.append(st);
  return {render, draw, timeOf, onDay, needs, get tab(){ return tab; }};
})();
