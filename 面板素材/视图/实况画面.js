/* 实况画面（v4.12）：把 实况.js 算好的状态画出来——左栏「正在会商」、右栏的成员和步骤、话题里正在答的气泡、
   辩论页正在进行的那一轮、交给 Muse 的那一条，还有数据停住时主区顶上的一条。
   词、记号、状态色、该不该动都只取自 NowState；成员色只给头像、发言长短的那条线。
   动的东西：一件事只有一颗呼吸的记号，正在写的那一席下面一道光。断线、减少动态时全部停住，形状照样分得清。

   window.LiveUI
     rail / inspector        左栏那一块；右栏的成员卡和步骤
     slot / paint            正文、页头里会自己更新的小块（[data-live]）：内容变了只改那一小块，整页不重画
     tick                    每秒：秒表、几分钟没动静
     feed                    数据停住时的那一条
     news / latest           列表里话题的第二行：交出去了、带回来了；最近的那一条带回
     sent / lost             记下这台电脑上刚交给 Muse 的那段话，等会儿能「再复制一次」；没能收回的那一条说明 */
window.LiveUI = (() => {
  'use strict';
  const NS = window.NowState, $id = id => document.getElementById(id), {word, lang} = Live;
  const tone = (st, t) => `<b class="ns-${NS.kind(st)}">${esc(t)}</b>`;
  const titleOf = r => cleanTitle(r.title) || r.thread || r.id;

  /* ---------- 只改变了的地方 ----------
     同一个位置、同一种标签就留着原来的节点：正在放的动画、键盘焦点、头像都不断。带 data-k 的按名字找，换了位置也认得。 */
  function morph(el, html){
    if (!el || el._h === html) return false;
    el._h = html; const t = document.createElement('template'); t.innerHTML = html; sync(el, t.content); return true;
  }
  function sync(a, b){
    const named = new Map(); for (const x of a.children) if (x.dataset.k) named.set(x.dataset.k, x);
    let at = a.firstChild;
    for (const n of [...b.childNodes]){
      const k = n.dataset?.k, o = k ? named.get(k) : at?.dataset?.k ? null : at;
      if (o && o.nodeName === n.nodeName){
        if (o === at) at = at.nextSibling; else a.insertBefore(o, at);
        same(o, n);
      } else if (!k && o){ at = o.nextSibling; o.replaceWith(n); }
      else a.insertBefore(n, at);
    }
    while (at){ const x = at.nextSibling; at.remove(); at = x; }
  }
  function same(o, n){
    if (n.nodeType !== 1){ if (o.data !== n.data) o.data = n.data; return; }
    for (const x of [...o.attributes]) if (!n.hasAttribute(x.name)) o.removeAttribute(x.name);
    const hot = o.classList.contains('hot') ? ' hot' : '';   // 小屋里指着谁，右栏那张卡亮着：不能被刷新冲掉
    for (const x of n.attributes){ const v = x.name === 'class' ? x.value + hot : x.value; if (o.getAttribute(x.name) !== v) o.setAttribute(x.name, v); }
    if (!n.hasAttribute('data-el') && !n.hasAttribute('data-span')) sync(o, n);   // 秒表的数字归 tick() 管
  }

  /* ---------- 一位成员 ----------
     在写的下面一道线，交了稿的带 ✓，没答上的带 ✕，等着的退后半步；主持人总是戴皇冠 */
  const FACE = {done:'happy', fail:'x'}, RANK = {write:5, start:4, fail:3, done:2, wait:1};
  const says = s => mname(s.id) + (s.state ? ' · ' + (word('seat.' + s.state) || word(s.state)) : '');
  function face(s, px, plain){
    const st = s.state || '', over = st === 'fail' || st === 'done';
    return `<i class="lv-av" data-st="${st}" style="--p:${px}px;${window.Composer?.stand?.(s.id) || ''}" title="${esc(says(s))}">${av(s.id, px, '', FACE[st] || 'normal')}${s.role === 'mod' ? CROWN : ''}${over && !plain ? `<u>${NS.mark(st, px < 20 ? 10 : 12)}</u>` : ''}</i>`;
  }
  /* 几位站成一排，脚在同一条线上 */
  const bench = (list, px) => list.length ? `<span class="lv-bench" role="img" aria-label="${esc(list.map(says).join(', '))}">${list.map(s => face(s, px)).join('')}</span>` : '';
  /* 这一步轮到的几位，每位一个头像：几轮发言时是各席，总结时是主持人，核验是系统在做、没有人。同一位坐两席时，看更要紧的那一席 */
  function people(r){
    const n = Live.now(r), by = new Map(); if (n?.phase === 'verify') return [];
    for (const s of n?.seats || []) if (s.role !== 'ask' && (s.role === 'mod') === (n.phase === 'summary')){ const o = by.get(s.id); if (!o || (RANK[s.state] || 0) > (RANK[o.state] || 0)) by.set(s.id, s); }
    const off = Live.ended(r) && Live.state(r) !== 'done';   // 停下以后，当时在写的那几位不再画成在写
    return n?.seats?.length ? [...by.values()].map(s => off && (s.state === 'write' || s.state === 'start') ? {...s, state:''} : s) : whoOf(r).map(id => ({id, state:''}));
  }
  /* 正在写的几位，最近有动静的在前。旧服务没有 now：看它报上来的活动，没报就不说是谁 */
  function writers(r){
    const n = Live.now(r), by = new Map(); if (Live.state(r) !== 'running') return [];
    const job = !n && liveJobs()[r.id];
    const list = n ? n.seats.filter(s => s.state === 'write') : Object.entries(job?.act || {}).map(([seat, a]) => ({id:engId(a.e || job.seats?.[seat]), state:'write', doing:a.k, what:a.l || '', seen:a.t}));
    for (const s of list.sort((x, y) => (y.seen || 0) - (x.seen || 0))) if (s.id && !by.has(s.id)) by.set(s.id, s);
    return [...by.values()];
  }
  /* 「查资料 百叶 眩光」；很久没动静就说没动静，不再说它在做什么 */
  function doing(s){
    const q = Live.quiet(s), what = !q && s.what;
    return `<span class="transfer-kind">${esc(q ? Live.quietText(q) : s.doing ? Live.act(s) : word('seat.write'))}</span>${what ? `<span class="transfer-label" title="${esc(what)}">${esc(what)}</span>` : ''}`;
  }
  /* 这一场此刻的记号：几位都很久没动静才算慢 */
  function markOf(r){
    const st = Live.state(r), w = st === 'running' ? writers(r) : [];
    return w.length && w.every(Live.quiet) ? 'slow' : st;
  }

  /* ---------- 左栏 ----------
     最多两张整卡（矮屏一张），再多就一场一行；排队的并成一行；交给 Muse 的也在这里。总览页主区已经有一份，这里只留一行。 */
  const LINGER = 3600, ROWS = 3;
  const gone = new Map(); let was = null, page = '', timer = 0;
  function segs(r){
    const S = Live.steps(r), at = S.findIndex(x => x.at === 'now');
    return `<span class="room-st" role="progressbar" aria-valuemin="0" aria-valuemax="${S.length}" aria-valuenow="${at < 0 ? S.length : at}" aria-valuetext="${esc(S[at]?.text || word('done'))}">${S.map(x => `<i data-at="${x.at}"${x.at === 'now' ? ` data-st="${NS.kind(x.mark)}"` : ''} title="${esc(x.text)}"></i>`).join('')}</span>`;
  }
  function card(r){
    const st = Live.state(r), deb = r.kind === 'debate', w = writers(r), m = markOf(r), p = projOf(r._pk), title = titleOf(r);
    /* 一个人在写就写他在做什么；几个人同时写，右边那排头像下面的线已经说清了。旧记录没有席位，照活动写名字 */
    const old = !Live.now(r), row = w.length && (old || w.length === 1) ? `<span class="transfer-row" data-kind="${esc(w[0].doing || 'write')}">${old && deb ? `<span class="transfer-member">${esc(mname(w[0].id))}</span>` : ''}${doing(w[0])}${w.length > 1 ? `<b class="room-others" title="${esc(w.slice(1).map(s => mname(s.id)).join(', '))}">+${w.length - 1}</b>` : ''}</span>` : '';
    return `<button class="room" type="button" data-k="r:${esc(r.id)}" data-open="${esc(r.id)}" data-state="${st}" data-kind="${deb ? 'debate' : 'ask'}" title="${esc(title + (p ? ' · ' + p.title : ''))}">
      <span class="room-t"${langAttr(title)}>${esc(title)}</span><span class="room-el num" data-el="${esc(r.id)}"></span>
      <span class="room-m">${NS.mark(m)}${tone(m, Live.phase(r))}<span class="transfer-list">${row}</span>${bench(people(r).slice(0, 4), 22)}</span>${deb ? segs(r) : ''}</button>`;
  }
  function line(r){
    const st = Live.state(r), q = st === 'queued', a = q && Live.ahead(r), title = titleOf(r), m = markOf(r);
    return `<button class="room-row" type="button" data-k="r:${esc(r.id)}" data-open="${esc(r.id)}" data-state="${st}" title="${esc(title + ' · ' + Live.phase(r))}">${NS.mark(m)}<span class="room-t"${langAttr(title)}>${esc(title)}</span>${q ? `<span class="room-q">${esc(a ? word('ahead', {n:a}) : word('queued'))}</span>` : `<span class="room-el num" data-el="${esc(r.id)}"></span>`}</button>`;
  }
  const GUEST = {out:'out', writing:'writing', late:'late', returned:'returned', failed:'error'};
  const guestTitle = g => M.topics.get(g.key)?.name || g.topic || '';
  function guest(g, full){
    const title = guestTitle(g), t = esc(word('guest.' + g.state)), attr = `type="button" data-k="g:${esc(Live.guestKey(g))}" data-topic="${esc(g.key)}" data-state="${g.state}" title="${esc(mname(g.id) + ' · ' + title)}"`;
    if (!full) return `<button class="room-row" ${attr}>${NS.mark(GUEST[g.state])}<span class="room-t"${langAttr(title)}>${esc(title)}</span><span class="room-q">${t}</span></button>`;
    return `<button class="room" ${attr} data-kind="guest"><span class="room-t"${langAttr(title)}>${esc(title)}</span><span class="room-el num" data-span="${g.since}"></span>
      <span class="room-m">${NS.mark(GUEST[g.state])}<b class="ns-${NS.kind(GUEST[g.state])}">${t}</b>${bench([{id:g.id}], 22)}</span></button>`;
  }
  const out = g => g.state === 'out' || g.state === 'writing';
  function head(n, ls, gs){
    const t = ls.length ? 'panel.rooms.running' : gs.length ? '' : 'panel.rooms.idle', many = ls.length + gs.length > 1;
    return `<div class="rooms-h" data-k="head">${ls.length || gs.length ? '' : '<span class="okd" aria-hidden="true"></span>'}<b>${esc(t ? tr(t) : word('phase.handoff'))}</b>${many ? `<span class="room-n num">${esc(NS.countText(n, lang()))}</span>` : ''}</div>`;
  }
  /* 总览页：一行，标题和数量。只有一场就直接去那一场，几场就去主区的「进行中」 */
  function folded(n, ls, gs){
    if (!ls.length && !gs.length) return head(n, ls, gs);
    const st = ls.length ? (n.running ? 'running' : 'queued') : GUEST[gs[0].state], text = NS.countText(n, lang()) || word('guest.' + gs[0].state);
    return `<button class="room-fold" type="button" data-k="fold" data-key="live-fold" data-go="ov">${NS.mark(st)}<b>${esc(ls.length ? tr('panel.rooms.running') : word('phase.handoff'))}</b><span class="room-n num">${esc(text)}</span>${SVG.chev}</button>`;
  }
  function rail(){
    const host = $id('now'); if (!host || !M) return;
    if (LIVE_SIG === ''){ host._h = null; was = null; gone.clear(); }   // 换主题、换语言：整块重来
    /* 实时活动先说结束、记录还没跟上的那一两秒：不算在场，直接当刚结束的画 */
    const ls = Live.list().filter(r => !Live.ended(r)), gs = Live.guests(), n = Live.count(gs), t = Date.now(), here = new Set(ls.map(r => r.id));
    /* 刚结束的那一场换成 ✓ 或 ✕ 停三秒多再收起，不突然消失 */
    for (const id of was || []) if (!here.has(id) && M.recs.has(id) && Live.ended(M.recs.get(id))) gone.set(id, t);
    was = here;
    for (const [id, at] of gone) if (here.has(id) || t - at >= LINGER || !M.recs.has(id)) gone.delete(id);
    clearTimeout(timer); if (gone.size) timer = setTimeout(rail, 400);
    const fold = SEL.type === 'home' && !SEL.sheet && !PHONE.matches, run = ls.filter(r => Live.state(r) !== 'queued'), wait = ls.filter(r => Live.state(r) === 'queued');
    let h;
    if (fold) h = folded(n, ls, gs);
    else {
      const cap = SHORT.matches ? 1 : 2, big = [...run.map(r => [r]), ...gs.map(g => [null, g])], small = big.slice(cap), rest = small.length - ROWS;
      h = head(n, ls, gs) + [...gone.keys()].map(id => card(M.recs.get(id))).join('') + big.slice(0, cap).map(([r, g]) => r ? card(r) : guest(g, true)).join('')
        + small.slice(0, rest > 1 ? ROWS - 1 : ROWS + 1).map(([r, g]) => r ? line(r) : guest(g)).join('')
        + (rest > 1 ? `<button class="room-row" type="button" data-k="more" data-go="home">${esc(tr('panel.rooms.more', {n:rest + 1}))}</button>` : '')
        + (wait.length === 1 ? line(wait[0]) : wait.length ? `<button class="room-row" type="button" data-k="queue" data-go="home" data-state="queued" title="${esc(wait.map(titleOf).join('\n'))}">${NS.mark('queued')}<span class="room-t">${esc(word('n.queued', {n:wait.length}))}</span>${SVG.chev}</button>` : '');
    }
    const sig = lang() + '|' + h;
    if (sig !== LIVE_SIG){
      const jump = LIVE_SIG === '' || page !== (fold ? 'fold' : 'full');   // 换页时当场到位；人还在看这一页时才滑过去
      LIVE_SIG = sig; page = fold ? 'fold' : 'full';
      host.dataset.state = ls.length ? 'running' : gs.length ? 'away' : M.latest ? 'idle' : 'empty'; host.toggleAttribute('data-fold', fold);
      if (jump) morph(host, h); else glide(host, () => morph(host, h));
    }
    tick(host); badge(n); forget(); if (NS.Feed.stale) stopped();   // 直接打开的文件先停住、后有数据
    /* 进度播报（读屏和智能体）：只在场数或哪一场到了哪一步变了时才改 */
    const say = ls.length || gs.length ? NS.countText(n, lang()) + ls.slice(0, 3).map(r => ' · ' + short(r.thread || cleanTitle(r.title), 24) + ' ' + Live.phase(r)).join('') : M.latest ? tr('panel.rooms.idle') : '';
    const ls0 = $id('liveStatus'); if (ls0 && ls0.textContent !== say) ls0.textContent = say;
  }
  /* 高度变了：下面的列表跟着滑过去，不跳 */
  function glide(el, act){
    const a = el.offsetHeight; act(); const b = el.offsetHeight;
    if (a && b && a !== b && !REDUCE.matches && !document.hidden) el.animate([{height:a + 'px', overflow:'clip'}, {height:b + 'px', overflow:'clip'}], {duration:240, easing:'cubic-bezier(.2,0,0,1)'});
  }
  /* 导航里「工作室」右边的数字：平时不动，数目变了跳一下 */
  function badge(n){
    const el = $id('vStudio'), k = n.running || n.queued, text = k ? nfmt(k) : '', full = NS.countText({running:n.running, queued:n.queued}, lang()); if (!el) return;
    const old = el.textContent; el.hidden = !k; el.dataset.st = n.running ? 'run' : 'wait'; el.title = full;
    if (old !== text){ el.textContent = text; if (old && text && !REDUCE.matches) el.animate([{transform:'scale(1)'}, {transform:'scale(1.16)'}, {transform:'scale(1)'}], {duration:280, easing:'ease-out'}); }
    $id('goStudio').setAttribute('aria-label', tr('panel.nav.studio') + (full ? ' · ' + full : ''));
  }
  $id('now').addEventListener('click', ev => {
    const b = ev.target.closest('button'); if (!b || !M) return;
    if (b.dataset.open) return select({type:'rec', key:b.dataset.open}, true);
    if (b.dataset.topic != null) return M.topics.has(b.dataset.topic) ? select({type:'topic', key:b.dataset.topic, pk:''}, true) : goHome();
    if (b.dataset.go === 'home') return PHONE.matches ? select({type:'home', sheet:true}, true) : goHome();
    const ls = Live.list(), gs = Live.guests();
    if (ls.length === 1 && !gs.length) return select({type:'rec', key:ls[0].id}, true);
    if (!ls.length && gs.length === 1 && M.topics.has(gs[0].key)) return select({type:'topic', key:gs[0].key, pk:''}, true);
    const row = document.querySelector('#ovLive button'); (row || $id('pbd')).scrollIntoView({block:'nearest'}); $id('pbd').scrollTop = 0; row?.focus({preventScroll:true});
  });

  /* ---------- 右栏：成员 ---------- */
  const TONE = {write:'run', slow:'run', start:'run', fail:'bad', done:'done'};
  function cast(){
    const S = studioStates, rows = memberIds().map(e => {
      const a = S[e] || {jobs:[], st:'idle', say:tr('panel.st.idle')}, mm = liveModel(e), jobs = a.jobs || [];
      const later = M.running.filter(r => Live.state(r) === 'queued' && !jobs.includes(r) && [...whoOf(r), engOf(askingApp(r))].includes(e));
      const code = a.st === 'startError' && D?.antigravity?.start_error_code;   // 起不来：先说一个词，完整的原因放在悬停里
      const say = a.st === 'sleep' ? tr('panel.st.nightIdle') : a.st === 'off' ? tr(a.stuck ? 'panel.st.appStuck' : 'panel.st.appNotOpen') : code ? tr(code === 'missing' ? 'start.missing' : 'panel.p.failStart') : a.say;
      const links = [...jobs, ...later].slice(0, 3).map((r, _, all) => {
        const t = titleOf(r), from = r.kind !== 'debate' && engId(r.engines?.[0]) !== e, st = Live.state(r), how = st === 'queued' ? word('queued') : from ? tr('panel.st.waitFor', {name:mname(r.engines?.[0])}) : Live.phase(r);
        return `<button class="office-link" type="button" data-act="studio-job" data-id="${esc(r.id)}" title="${esc(t)}"><span${langAttr(t)}>${esc(t)}</span><small${how === say && all.length === 1 ? ' hidden' : ''}>${esc(how)}</small><i aria-hidden="true">›</i></button>`;   // 只有一件事时，上一行刚说过「等 Claude」，这里不再说一遍
      }).join('');
      return `<section class="cast" data-k="${esc(e)}" data-eng="${esc(e)}" data-state="${TONE[a.mark] || (a.mark ? 'wait' : 'idle')}" style="--ec:${ecss(e)}">${face({id:e, role:a.role === 'mod' && a.mark ? 'mod' : ''}, 32)}<h3>${esc(mname(e))}${mm.text ? `<small title="${esc(mm.raw)}">${esc(mm.text)}</small>` : ''}</h3>
        <div class="say"${a.label ? ` title="${esc(a.label)}"` : ''}>${a.mark ? NS.mark(a.mark) + tone(a.mark, say) : `<i class="lv-dot"></i><span>${esc(say)}</span>`}${a.label && a.label !== say && code !== 'missing' ? `<span class="say-l">${esc(a.label)}</span>` : ''}</div>${links ? `<div class="links">${links}</div>` : ''}</section>`;
    });
    for (const g of Live.guests()){
      if (g.state !== 'out' && g.state !== 'writing' && g.state !== 'late') continue;
      const t = guestTitle(g);
      rows.push(`<section class="cast" data-k="g:${esc(Live.guestKey(g))}" data-eng="${esc(g.id)}" data-state="${g.state === 'writing' ? 'run' : 'wait'}" style="--ec:${ecss(g.id)}">${face({id:g.id}, 32)}<h3>${esc(mname(g.id))}</h3>
        <div class="say">${NS.mark(GUEST[g.state])}${tone(GUEST[g.state], word('guest.' + g.state))}<span class="say-l num" data-span="${g.since}"></span></div>
        <div class="links"><button class="office-link" type="button" data-act="live-topic" data-key="${esc(g.key)}" title="${esc(t)}"><span${langAttr(t)}>${esc(t)}</span><i aria-hidden="true">›</i></button></div></section>`);
    }
    return rows.join('');
  }

  /* ---------- 右栏：这一场的步骤 ----------
     正在进行的那一步用小头像说明谁交了、谁在写、谁还没动 */
  const minis = seats => seats.length ? `<span class="step-who">${seats.map(s => face(s, 18)).join('')}</span>` : '';
  const steps = r => Live.steps(r).map(x => `<div class="step" data-at="${x.at}" role="listitem"${x.at === 'now' ? ' aria-current="step"' : ''}>${x.at === 'done' ? NS.mark('done') : x.at === 'now' ? NS.mark(x.mark) : '<i class="lv-dot"></i>'}<span>${esc(x.text)}</span>${x.at !== 'now' ? '' : x.note ? `<em class="num">${esc(x.note)}</em>` : r.kind === 'debate' ? minis(x.seats) : ''}</div>`).join('');

  /* 外框由 renderInsp() 画，里面的成员和步骤只改变了的地方。窄屏没有右栏，成员画在小屋下面 */
  function inspector(r){
    const a = $id('hallCast'), b = $id('hallCastM');
    if (a || b){ const h = cast(); morph(a, h); morph(b, h); if (r) morph($id('liveSteps'), steps(r)); }
    tick($id('insp')); if (b) tick(b);
    if (typeof RHYTHM !== 'undefined') RHYTHM?.refresh?.();   // 轨道的字和成员卡同一刻换，不等下一个整秒
  }

  /* ---------- 正文里会自己更新的小块 ---------- */
  const rec = id => { const r = M?.recs.get(id); return r?._run ? r : null; };
  const clock = r => `<span class="typing-el num" data-el="${esc(r.id)}"></span>`;
  const dots = '<span class="typing" aria-hidden="true"><i></i><i></i><i></i></span>';
  /* 气泡里的一句：「查资料 百叶 眩光」「5 分钟没动静」「在写」 */
  const saying = s => { const q = Live.quiet(s); return q ? esc(Live.quietText(q)) : esc(s.doing ? Live.act(s) : word('seat.write')) + (s.what ? ` <em>${esc(s.what)}</em>` : ''); };
  /* 页头里的「质询 1 · 4:23」 */
  function status(id){
    const r = rec(id); if (!r) return '';
    const m = markOf(r); return `${NS.mark(m)}${tone(m, Live.phase(r))}<span class="num" data-el="${esc(id)}"></span>`;
  }
  /* 一问一答：回答的人在写就有三个点，排队、启动、很久没动静都不跳 */
  function turn(id){
    const r = rec(id); if (!r) return '';
    const n = Live.now(r), st = Live.state(r), s = n?.seats?.find(x => x.role === 'answer'), raw = (r.engines || [])[0], e = s?.id || (isEng(raw) ? engId(raw) : null);
    const w = st === 'running' && writers(r)[0], q = w ? Live.quiet(w) : 0, still = st !== 'running' || q;
    const text = Live.ended(r) ? esc(word(st)) : st === 'queued' ? esc(Live.queueText(r)) : st === 'starting' ? esc(tr('panel.p.agStarting')) : w ? saying(w) : esc(tr('panel.chat.answering', {name:mname(e) || tr('panel.other')}));
    return `<div class="msg msg-ai is-typing" data-state="${st}" style="--c:${ecss(e)};--cs:${esoft(e)}"><span class="msg-av">${e ? av(e, 40, '', still ? 'normal' : 'closed') : ''}</span>
      <div class="msg-col"><div class="msg-meta"><b class="msg-name">${esc(e ? mname(e) : tr('panel.other'))}</b></div>
      <div class="bubble">${still ? NS.mark(q ? 'slow' : st, 16) : dots}<span class="typing-t">${text}</span>${clock(r)}</div></div></div>`;
  }
  /* 辩论记录页：正在进行的这一轮就画成正文里的一轮。分隔条上是会动的记号，下面每一席占着自己发言要出现的位置：
     在写的是会动的气泡，交了的打勾，没答上的打叉。等着总结的主持人这时不出现 */
  const pill = (r, inner) => `<div class="sep sep-round lv-sep" data-state="${Live.state(r)}"><span>${NS.mark(markOf(r))}${inner}</span></div>`;
  function board(id){
    const r = rec(id); if (!r) return '';
    const n = Live.now(r), st = Live.state(r), text = tone(markOf(r), Live.phase(r));
    if (st === 'queued' || Live.ended(r) || !n?.seats?.length) return pill(r, text + clock(r));
    if (n.phase === 'verify'){ const [a, b] = n.verify || []; return pill(r, `${tone('running', word('phase.verify'))}${b ? `<i class="lv-bar"><i style="width:${Math.round(a / b * 100)}%"></i></i><b class="num">${a}/${b}</b>` : ''}`); }
    const late = n.phase === 'summary', here = said(id)[n.round] || {};   // 接着跑的时候，上次交过的发言就在上面，这里只画重答的
    return pill(r, text) + n.seats.filter(s => s.role === (late ? 'mod' : 'seat') && !(s.state === 'done' && here[s.seat])).map(s => {
      const w = s.state === 'write', q = w ? Live.quiet(s) : 0, role = late ? `<span class="msg-role is-mod">${CROWN}${esc(tr('panel.chat.mod'))}</span>` : `<span class="msg-role">${esc(roleName('甲乙丙'['abc'.indexOf(s.seat)] || ''))}</span>`;
      return `<div class="msg msg-ai is-typing${late ? ' is-mod' : ''}" data-k="${esc(s.seat)}" data-st="${s.state}" style="--c:${ecss(s.id)};--cs:${esoft(s.id)}"><span class="msg-av">${av(s.id, 40, '', FACE[s.state] || (w && !q ? 'closed' : 'normal'))}${late ? `<i class="msg-crown">${CROWN}</i>` : ''}</span>
        <div class="msg-col"><div class="msg-meta"><b class="msg-name">${esc(mname(s.id))}</b>${role}</div>
        <div class="${w ? 'bubble' : 'lv-line'}">${w && !q ? dots : NS.mark(q ? 'slow' : s.state, w ? 16 : 14)}<span class="typing-t">${w ? saying(s) : esc(word('seat.' + s.state))}</span></div></div></div>`;
    }).join('');
  }

  /* 旅程：进行中时也画到正在写的这一轮。字数从已经交了的发言里数 */
  const SAID = new Map();
  function said(id){
    const text = window.COUNCIL_VIEW?.[id]?.transcript || '', old = SAID.get(id); if (old?.text === text) return old.n;
    const n = []; let round = -1, seat = '', fence = false, buf = '';
    const put = () => { const s = buf.trim(); if (round >= 0 && seat && !s.startsWith('⚠ ')) (n[round] ||= {})[seat] = s.length; buf = ''; };   // ⚠ 开头的是没答上的原因，不是发言：重答时它还留在记录里
    for (const line of text.split('\n')){
      if (/^ {0,3}(`{3,}|~{3,})/.test(line)) fence = !fence;
      let m;
      if (!fence && (m = line.match(/^## 第 (\d+) 轮/))){ put(); round = +m[1]; seat = ''; continue; }
      if (!fence && /^## 主持人总结/.test(line)){ put(); seat = ''; round = -1; continue; }
      if (!fence && (m = line.match(/^### ([甲乙丙])（/))){ put(); seat = 'abc'['甲乙丙'.indexOf(m[1])]; continue; }
      buf += line + '\n';
    }
    put(); SAID.set(id, {text, n}); if (SAID.size > 4) SAID.delete(SAID.keys().next().value); return n;
  }
  function journey(id){
    const r = rec(id), n = r && Live.now(r); if (!r || r.kind !== 'debate' || !n?.phase || !n.seats?.length || Live.state(r) === 'queued') return '';
    const over = Live.ended(r) && Live.state(r), cut = s => over && s && (s.state === 'write' || s.state === 'start') ? {...s, state:over} : s, say = st => word('seat.' + st) || word(st);   // 已经停下：当时在写的那一格写怎么停的
    const S = Live.steps(r).filter(x => x.key !== 'verify'), seats = n.seats.filter(s => s.role === 'seat').map(cut), mod = cut(n.seats.find(s => s.role === 'mod')), len = said(id);
    const max = Math.max(1, ...len.flatMap(x => Object.values(x || {}))), done = S.length && S.every(x => x.at !== 'now');
    const col = x => `<div class="jr-col" data-at="${x.at}">${x.at === 'now' ? NS.mark(x.mark, 12) : ''}<span>${esc(x.text)}</span></div>`;
    const cell = (s, x, i) => {
      const k = len[i]?.[s.seat];
      if (k) return `<div class="jr-c"><div class="jr-len"><i style="width:${Math.max(6, k / max * 100)}%;background:${ecss(s.id)}"></i></div><div class="jr-m">${esc(tr('dv.rh.len', {n:nfmt(k)}))}</div></div>`;
      if (x.at === 'todo') return '<div class="jr-c jr-todo"></div>';
      if (x.at === 'done') return `<div class="jr-c"><div class="jr-m lv-in">${NS.mark('done', 12)}${esc(word('seat.done'))}</div></div>`;
      const w = s.state === 'write', q = w ? Live.quiet(s) : 0;
      return `<div class="jr-c" data-st="${s.state}">${w ? `<div class="jr-len${q ? '' : ' lv-flow'}"></div>` : ''}<div class="jr-m lv-in">${w && !q ? '' : NS.mark(q ? 'slow' : s.state, 12)}${esc(q ? Live.quietText(q) : say(s.state))}</div></div>`;   // 在做什么写在正文里，这里只说到了哪一步
    };
    const rounds = S.filter(x => x.key !== 'summary'), sum = S.find(x => x.key === 'summary');
    const last = sum && mod ? `<div class="jr-c jr-sum${sum.at === 'todo' ? ' jr-todo' : ''}" data-st="${mod.state}" style="grid-row:2/span ${seats.length};grid-column:${rounds.length + 2}">${face(mod, 32, true)}<span class="jr-m lv-in">${mod.state === 'write' && !Live.quiet(mod) ? dots : NS.mark(sum.at === 'done' ? 'done' : Live.quiet(mod) ? 'slow' : mod.state, 12)}<span>${esc(sum.at === 'done' ? word('seat.done') : say(mod.state))}</span></span></div>` : '';
    const at = (row, c) => `grid-row:${row};grid-column:${c}`;
    return `<section class="jr jr-live"><div class="jr-head"><b>${esc(tr('dv.jr.title'))}</b><span>${esc([rounds.length > 1 ? NS.rounds(rounds.length - 1, lang()) : '', trn('panel.jr.parties', seats.length)].filter(Boolean).join(' · '))}</span></div>
      <div class="jr-grid" style="--cols:${S.length}"><div class="jr-lab" style="${at(1, 1)}"></div>${S.map((x, i) => col(x).replace('<div ', `<div style="${at(1, i + 2)}" `)).join('')}
      ${seats.map((s, y) => `<div class="jr-lab" style="${at(y + 2, 1)}" title="${esc(mname(s.id))}">${av(s.id, 22)}<span class="lg">${esc(mname(s.id))}</span></div>` + rounds.map((x, i) => cell(s, x, i).replace('<div ', `<div style="${at(y + 2, i + 2)}" `)).join('')).join('')}${last}</div></section>`;
  }

  /* ---------- 列表里话题的第二行：交出去了、带回来了、没有收回 ----------
     先说没看过的结果，再说还在外面的；没有提问过的话题（old）没别的可写，看过的结果也留着 */
  const latest = L => (L || []).reduce((a, b) => !a || b.t > a.t ? b : a, null);
  function news(t, old){
    if (!t) return '';
    const got = latest(t.back?.filter(isUnread)), g = !got && Live.guests().find(g => g.key === t.key && g.state !== 'returned' && g.state !== 'failed'), x = got || !g && old && latest(t.back); if (!g && !x) return '';
    const e = g ? g.id : x.from, k = g ? g.state : x.fail ? 'failed' : 'returned';
    return `<span class="mdl">${av(e, 15)}<span${k === 'failed' ? ' class="lv-bad"' : ''}><span class="sr">${esc(mname(e))} </span>${esc(word('guest.' + k))}</span></span>`;
  }

  /* ---------- 交给 Muse 的那一条 ----------
     在话题最下面，接着时间线：几点交出去的、现在怎样、再复制一次、带回来。带回以后换成话题里的「带回」卡片。 */
  const KEEP = 14 * 864e5;
  const sentList = () => { const x = ss.get('museSent', []); return Array.isArray(x) ? x.filter(s => s && typeof s.text === 'string' && Date.now() - s.at < KEEP) : []; };
  function sent(topic, text){
    if (typeof text === 'string' && text) ss.set('museSent', [{at:Date.now(), topic:topic || '', text}, ...sentList()].slice(0, 5));
    pollActivity(true);   // 马上出现在左栏，不等下一次
  }
  const belongs = (s, g) => Math.abs(s.at + NS.Feed.skew - g.since * 1000) < 30000 && (!s.topic || !g.topic || s.topic === g.topic);
  const briefOf = g => sentList().find(s => belongs(s, g))?.text;
  /* 只替还没带回的那几份留着：带回了、没收回、话题删了，就从浏览器里清掉（刚交出去的两分钟内名单里可能还没有它） */
  function forget(){
    const L = sentList(), gs = L.length && Array.isArray(D?.guests) ? Live.guests() : null; if (!gs) return;
    const keep = L.filter(s => Date.now() - s.at < 120000 || gs.some(g => belongs(s, g) && g.state !== 'returned' && g.state !== 'failed')); if (keep.length !== L.length) ss.set('museSent', keep);
  }
  function away(key){
    if (!M) return '';
    return Live.guests().filter(g => g.key === key && g.state !== 'returned').map(g => {
      const st = GUEST[g.state], t = new Date(g.since * 1000 - NS.Feed.skew), text = briefOf(g), old = new Date().toDateString() !== t.toDateString();
      const again = text && HTTP && !REMOTE ? `<button type="button" class="btn" data-act="copy-msg" data-raw="${rawKey(text)}">${SVG.copy}<span>${esc(tr('panel.ho.museAgain'))}</span></button>` : '';
      const back = HTTP && !REMOTE && g.state !== 'failed' ? `<button type="button" class="btn" data-act="bring">${SVG.ret}<span>${esc(tr('panel.bring.send'))}</span></button>` : '';
      /* 标题已经说了「已交给 Muse」，还没动静时下面只写过了多久 */
      return `<section class="lv-away" data-k="${esc(Live.guestKey(g))}" data-state="${g.state}">${face({id:g.id}, 32)}<div><b>${esc(tr('panel.away.given', {name:mname(g.id)}))}</b><time class="num">${esc((old ? mdDate(t) + ' ' : '') + hm(t))}</time>
        <span class="lv-in" title="${esc(word('guest.' + g.state))}">${NS.mark(st)}${g.state === 'out' ? '' : tone(st, word('guest.' + g.state))}${g.state === 'failed' ? '' : `<span class="num" data-span="${g.since}"></span>`}</span></div>${again || back ? `<div class="lv-acts">${again}${back}</div>` : ''}</section>`;
    }).join('');
  }
  /* 没能收回的回答：话题里留的是 Roundbench 写的一条说明（为什么、文件在哪）。它不是带回，照实画成「没有收回」，给出文件路径和手动带回 */
  function lost(x){
    const m = x.from === 'Roundbench' && x.text.match(/^([^\n:：]{4,60})[:：]\s*([^\n]+)(?:\n[^\n:：]{2,20}[:：]\s*(\S[^\n]*))?\s*$/), id = m && engOf(m[1]); if (!id) return '';
    const over = (Array.isArray(D?.returns) ? D.returns : []).some(r => r.fail === 'expired' && Math.abs(r.t * 1000 - x.at) < 5000), [, , why, path] = m;   // 等到期的那一份根本没有文件
    return `<section class="lv-away" data-state="failed">${face({id}, 32)}<div><b>${esc(mname(id))}</b><time class="num"${x.at ? ` datetime="${esc(x.raw)}"` : ''}>${esc(x.at ? hm(x.at) : x.raw)}</time>
      <span class="lv-in">${NS.mark('fail')}${tone('fail', word('guest.failed'))}<span class="lv-why">${esc(why)}</span></span></div><div class="lv-acts">${path && !over ? `<button type="button" class="btn" data-act="copy" data-path="${esc(path)}" title="${esc(path)}">${SVG.copy}<span>${esc(tr('panel.act.copyPath'))}</span></button>` : ''}${HTTP && !REMOTE ? `<button type="button" class="btn" data-act="bring">${SVG.ret}<span>${esc(tr('panel.bring.send'))}</span></button>` : ''}</div></section>`;
  }

  const DRAW = {status, turn, board, journey, away};
  const slot = (kind, id, tag = 'div', cls = '') => `<${tag} class="lv-slot${cls && ' ' + cls}" data-live="${kind}" data-id="${esc(id)}"></${tag}>`;
  function paint(root = document){
    const todo = []; for (const el of root.querySelectorAll('[data-live]')){ const h = DRAW[el.dataset.live](el.dataset.id); if (el._h !== h) todo.push([el, h]); }
    if (todo.length){
      const b = $id('pbd'), low = root === document && b.scrollTop > 0 && b.scrollHeight - b.scrollTop - b.clientHeight < 24;   // 本来就在最底下：内容长了跟着往下
      for (const [el, h] of todo) morph(el, h);
      if (low) b.scrollTop = b.scrollHeight;
    }
    tick(root);
  }

  /* ---------- 每秒 ---------- */
  const put = (el, t) => { if (el.textContent !== t) el.textContent = t; };
  function tick(root = document){
    if (!M) return;
    for (const el of root.querySelectorAll('[data-el]')){ const r = M.recs.get(el.dataset.el); if (r) put(el, Live.clock(r)); }
    for (const el of root.querySelectorAll('[data-span]:not(#ov *)')) put(el, NS.span(NS.since(+el.dataset.span) ?? 0, lang()));
  }

  /* ---------- 数据停了 ----------
     主区顶上一条：停在几点、重试。秒表和动画由 NowState.Feed 停住，恢复后这条收起来、秒表一次走到位 */
  function stopped(){
    const F = NS.Feed, bar = $id('feedBar'), file = F.mode === 'snapshot', on = F.stale && (!file || !!M && M.running.length + Live.guests().length > 0); if (!bar) return;
    document.documentElement.toggleAttribute('data-paused', on);
    if (on){
      const t = new Date(F.last), day = t.toDateString() === new Date().toDateString() ? '' : mdDate(t) + ' ';
      morph(bar, `${NS.mark('stop')}<span>${esc(word('stale', {t:day + hm(t)}))}</span>${file ? '' : `<button type="button" data-act="feed-retry">${esc(tr('panel.stats.retry'))}</button>`}`);
    }
    bar.toggleAttribute('data-on', on); bar.inert = !on;
  }
  function feed(){
    stopped(); if (M){ rail(); paint(); }
  }
  NS.Feed.on(feed);
  document.addEventListener('click', async ev => {
    const t = ev.target.closest('[data-act="live-topic"]'); if (t){ if (M?.topics.has(t.dataset.key)) select({type:'topic', key:t.dataset.key, pk:''}, true); return; }
    const b = ev.target.closest('[data-act="feed-retry"]'); if (!b || b.ariaBusy === 'true') return;
    b.ariaBusy = 'true'; const wait = new Promise(f => setTimeout(f, 500));   // 点了要看得出在试
    await Promise.allSettled([refreshNow(), pollActivity(true), wait]); b.ariaBusy = null;
  });

  /* 小东西的动画切成格，只动 transform 和 opacity。快慢和原来的曲线一样：
     br72 是左下角绿点身后的光圈（ease-out，70% 处散尽；只放一遍，实况.js 的 beat() 叫它再放），typ38 是正在写的三个点（一起一落各 40%，歇 20%） */
  const ease = (x, x1, x2) => { let a = 0, b = 1; for (let k = 0; k < 30; k++){ const m = (a + b) / 2; if (3 * (1 - m) ** 2 * m * x1 + 3 * (1 - m) * m * m * x2 + m ** 3 < x) a = m; else b = m; } return 3 * (1 - a) * a * a + a ** 3; };
  const frames = (n, f) => Array.from({length:n}, (_, i) => { const [t, o] = f(i); return `${(i / n * 100).toFixed(3)}%{transform:${t};opacity:${o.toFixed(4)};animation-timing-function:step-end}`; }).join('');
  const KEYS = `@keyframes br72{${frames(72, i => { const e = i < 50 ? ease(i / 50, 0, .58) : 1; return [`scale(${(1 + 2 * e).toFixed(4)})`, 1 - e]; })}100%{transform:scale(3);opacity:0}}
@keyframes typ38{${frames(38, i => { const p = i / 38 / .4, d = p < 1 ? ease(p, .42, .58) : p < 2 ? 1 - ease(p - 1, .42, .58) : 0; return [`translateY(${(-3 * d).toFixed(3)}px)`, .25 + .75 * d]; })}100%{transform:translateY(0);opacity:.25}}`;
  /* 只要有一个动画在放，浏览器就照屏幕的刷新率合成整页（240 赫兹的屏幕每秒 240 次），把它切成几格也省不下来。
     所以一直循环的动画都停着，由一只钟每秒拨 15 下（拨 20 下在 60 赫兹的屏幕上就不省了）：看的是同一个时刻，自然同拍。样式里说停的（断线、离开、回放）就不拨。
     节奏轨道上的光要走一长段路，拨 15 下看得出一跳一跳，所以有光在走时每一帧都拨，跟着显示器的刷新率；页面藏起来时一下都不拨 */
  const turning = new Set(); let turner = 0, slowAt = 0;
  const wind = flows => { turner = turning.size && (flows ? requestAnimationFrame(crank) : setTimeout(() => requestAnimationFrame(crank), 62)); };
  const crank = t => {
    const go = [], all = t - slowAt > 60; if (all) slowAt = t;
    for (const a of turning){
      const e = a.effect?.target;
      if (a.playState === 'idle' || !e?.isConnected) turning.delete(a);
      else if ((all || a.animationName === 'rhFlow') && getComputedStyle(e, a.effect.pseudoElement).animationPlayState !== 'paused') go.push(a);
    }
    for (const a of go) a.currentTime = t;
    wind(go.some(a => a.animationName === 'rhFlow'));
  };
  document.addEventListener('animationstart', ev => {
    for (const a of ev.target.getAnimations({subtree:true})) if (a.effect?.getTiming().iterations === Infinity && !turning.has(a)){ a.pause(); a.currentTime = document.timeline.currentTime; turning.add(a); }   // 接着大家的拍子走：重画之后光不会从头再来
    if (!turner) wind(true);
  });

  const st = document.createElement('style'); st.id = 'live-css';
  st.textContent = KEYS + `
/* 成员头像上的状态 */
.lv-av{position:relative;display:block;flex:none;width:var(--p);height:var(--p);font-style:normal}
.lv-av>.av{display:block;width:var(--p);height:var(--p);border-radius:50%;transition:opacity .2s}
.lv-av[data-st="wait"]>.av{opacity:.42}
.lv-bench{flex:none;display:flex;align-items:flex-end;gap:8px;margin-left:auto;padding-right:2px}
.lv-bench .av{border-radius:0;translate:0 calc(var(--f,0)*var(--p))}
:is(.lv-bench,.step-who) .lv-av:is([data-st="write"],[data-st="start"])::after{content:"";position:absolute;left:18%;right:18%;bottom:-4px;height:2px;border-radius:1px;background:var(--st-run)}
.lv-av>.crown{position:absolute;left:50%;top:calc(var(--h,0)*var(--p) - var(--p)*.24);width:calc(var(--p)*.4);height:calc(var(--p)*.4);margin-left:calc(var(--p)*-.2);color:var(--gold);z-index:1}
.lv-av>u{position:absolute;right:-5px;bottom:-4px;display:grid;place-items:center;width:14px;height:14px;border-radius:50%;background:var(--s2);text-decoration:none;z-index:1}
.lv-dot{flex:none;width:6px;height:6px;margin:0 4px;border-radius:50%;background:var(--ink4)}
.lv-in{display:inline-flex;align-items:center;gap:6px;min-width:0}
.ns-out{color:var(--st-wait)}
b[class^="ns-"]{font-weight:600}

/* 左栏 */
.rail-mid{flex:1;display:flex;flex-direction:column;min-height:0}
.rooms-h .room-n,.room-fold .room-n{margin-left:auto;font-weight:500;color:var(--ink3);white-space:nowrap}
.room{appearance:none;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 8px;align-items:center;width:100%;padding:10px 12px 12px;text-align:left;font:inherit;color:inherit;cursor:pointer;transition:background .2s,box-shadow .2s}
.room:hover{box-shadow:inset 0 1px 0 var(--hi),0 0 0 1px var(--hair2),var(--sh)}
.room:active{background:var(--s3)}
.room:focus-visible,.room-row:focus-visible,.room-fold:focus-visible{outline-offset:-2px}
.room-t{flex:1;min-width:0;font-weight:600;font-size:13px;line-height:18px;color:var(--ink1);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.room-el{font:500 12px/18px var(--font);font-variant-numeric:tabular-nums;color:var(--ink2)}
.room-m{grid-column:1/-1;display:flex;align-items:center;gap:6px;min-width:0;height:24px;font-size:12px;line-height:18px;color:var(--ink2);white-space:nowrap}
.room-m b{flex:none;font-weight:600;color:var(--st-run)}
.lv-bad{color:var(--st-fail)}
.room-m b.ns-out,.room-m b.ns-queue{color:var(--st-wait)}.room-m b.ns-done{color:var(--st-done)}.room-m b.ns-fail{color:var(--st-fail)}.room-m b.ns-stop,.room-m b.ns-unknown{color:var(--st-stop)}
.room .transfer-list{flex:1;overflow:hidden}
.room .transfer-row{flex-wrap:nowrap;gap:0 5px;line-height:18px}
.room .transfer-member,.room .transfer-kind{flex:none}
.room-others{flex:none;font-weight:500!important;color:var(--ink3)!important}
.room-st{grid-column:1/-1;display:flex;gap:4px;margin-top:6px}
.room-st i{position:relative;flex:1;height:3px;border-radius:2px;overflow:hidden;background:var(--s4);transition:background .24s}
.room-st i[data-at="done"]{background:color-mix(in srgb,var(--st-done) 48%,var(--s4))}
.room-st i[data-at="now"]{background:color-mix(in srgb,var(--st-run) 38%,var(--s4))}
.room-st i[data-at="now"][data-st="run"]::before,.lv-flow::before{content:"";position:absolute;inset:0;width:50%;background:linear-gradient(90deg,transparent,var(--st-run),transparent);animation:lv-flow 2.4s linear infinite}
@keyframes lv-flow{from{transform:translateX(-100%)}to{transform:translateX(200%)}}
.room[data-state="done"] .room-st i,.room[data-state="error"] .room-st i{background:color-mix(in srgb,var(--st-done) 48%,var(--s4))}
.room-row{appearance:none;display:flex;align-items:center;gap:8px;width:100%;min-height:28px;padding:0 8px;border:0;border-radius:8px;background:none;color:var(--ink2);font:400 12px/18px var(--font);text-align:left;cursor:pointer}
.room-row:hover,.room-fold:hover{background:var(--hov)}
.room-row:active,.room-fold:active{background:var(--s3)}
.room-row+.room-row,.room-row+.room-row+.room-row{margin-top:-6px}
.room-row .room-t{font-weight:500;color:var(--ink1)}
.room-row[data-state="queued"] .room-t{color:var(--ink2)}
.room-q{flex:none;color:var(--ink3)}
.room-row>svg,.room-fold>svg{flex:none;width:12px;height:12px;color:var(--ink3)}
.room-fold{appearance:none;display:flex;align-items:center;gap:8px;width:100%;height:32px;margin:-8px 0;padding:0 6px;border:0;border-radius:10px;background:none;color:var(--ink3);font:600 12px/16px var(--font);letter-spacing:.02em;text-align:left;cursor:pointer}
.room-fold b{font:inherit}
/* 按下去看得出来：底色再深一层 */
:is(.views button,.ph,.it,.more,.qm,.insp-open,.thc,.sb):active{background:var(--s3)}
:is(.btn,.ibtn):not(:disabled):active{background:var(--s4)}
.btn:is(.pri,.danger):not(:disabled):active{filter:brightness(.9)}

/* 右栏 */
.cast>.lv-av{grid-row:span 2}
.cast>.lv-av>.av{background:var(--s3)}
.cast .say .lv-dot{width:6px;height:6px;margin:0 4px;background:var(--ink4);box-shadow:none}
.cast .say>span:not(.ns-mark){min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cast .say b{flex:none}
.cast .say:has(.say-l)>b{max-width:100%}
.say-l{color:var(--ink3)}
.step{grid-template-columns:14px minmax(0,1fr) auto}
.step .lv-dot{justify-self:center;margin:0;border:0;z-index:1}
.step:not(:last-child)::after{left:6.5px;top:22px;bottom:-6px;width:1px}
.step[data-at="done"]{color:var(--ink2)}.step[data-at="done"]:not(:last-child)::after{background:color-mix(in srgb,var(--st-done) 40%,var(--s4))}
.step[data-at="now"]{color:var(--ink1);font-weight:600}
.step[data-at="now"] em{color:var(--st-run);font-weight:500}
.step-who{display:flex;gap:8px;padding-right:4px}
.step-who .lv-av>u{right:-4px;width:12px;height:12px}

/* 正文 */
.lv-slot:empty{display:none}
.lv-slot .msg{animation:none}
.pmeta .st-run{color:var(--ink3)}
.typing-t em{font-style:normal;color:var(--ink3)}
.is-typing[data-state="queued"] .bubble,.is-typing[data-state="starting"] .bubble{background:var(--s2);box-shadow:inset 0 0 0 1px var(--hair)}
.chat>.lv-slot[data-live="board"]{display:flex;flex-direction:column;gap:20px}
.lv-sep>span{display:inline-flex;align-items:center;gap:8px;min-height:28px}
.lv-sep .typing-el{font-weight:500}
.lv-sep .num{font-weight:500;color:var(--ink2)}
.lv-line{display:flex;align-items:center;gap:8px;min-height:20px;margin-top:4px;color:var(--ink3)}
.lv-line .typing-t{color:var(--ink3)}
.lv-bar{display:block;width:96px;height:4px;border-radius:2px;background:var(--s4);overflow:hidden}
.lv-bar i{display:block;height:100%;border-radius:2px;background:var(--st-run);transition:width .3s}
.jr-live .jr-col{display:flex;align-items:center;gap:6px;letter-spacing:.02em}
.jr-live .jr-col[data-at="now"]{color:var(--st-run)}.jr-live .jr-col[data-at="todo"]{color:var(--ink4)}
.jr-live .jr-c{align-content:center;min-height:46px;min-width:0;height:100%}
.jr-live .jr-todo{background:none;box-shadow:inset 0 0 0 1px var(--hair)}
.jr-live .jr-m{overflow:hidden;white-space:nowrap;font-size:12px}
.jr-live [data-st="write"] .jr-m{color:var(--st-run)}
.jr-live .jr-lab .av{border-radius:50%}
.jr-sum{justify-items:center;gap:8px!important}
.jr-sum .typing i{width:5px;height:5px;background:var(--st-run)}
@container (max-width:600px){   /* 手机：各列按自己的字分宽度，先换行再收窄，字不截断；实在放不下时这一块自己横着滑 */
  .jr.jr-live .jr-grid{grid-template-columns:24px repeat(var(--cols),minmax(min-content,auto));gap:6px;overflow-x:auto;scrollbar-width:none}
  .jr-live .jr-c{padding:8px 6px}
  .jr-live .jr-grid[style*="cols:6"] .jr-c{padding:8px 4px}
  .jr-live .jr-col{gap:0 4px}
  .jr-live :is(.jr-col,.jr-m){word-break:keep-all}
  .jr-live .jr-m{overflow:visible;font-size:11px;line-height:14px;white-space:normal}
  .jr-live .jr-m.lv-in{flex-wrap:wrap;gap:2px 4px;min-width:auto}
  .jr-sum .jr-m.lv-in{justify-content:center;text-align:center}
}
.lv-flow{position:relative}
.lv-away{align-self:stretch;display:flex;align-items:center;flex-wrap:wrap;gap:8px 12px;margin:0 52px;padding:12px 16px;border-radius:12px;background:var(--s2);box-shadow:inset 0 0 0 1px var(--hair2)}
.lv-away+.lv-away{margin-top:8px}
.lv-why{overflow-wrap:anywhere}
.lv-away>div:nth-child(2){flex:1 1 220px;display:flex;align-items:center;flex-wrap:wrap;gap:0 8px;min-width:0;font-size:12px;line-height:20px;color:var(--ink3)}
.lv-away>div>b{font-size:13px;font-weight:600;color:var(--ink1)}
.lv-away>div>.lv-in{flex-basis:100%}
.lv-acts{display:flex;gap:8px}
.lv-acts .btn svg{width:14px;height:14px}

/* 数据停了 */
.app>.rail{grid-area:1/1}.app>:is(.pane,#feedBar){grid-area:1/2}.app>.insp{grid-area:1/3}
#feedBar{align-self:start;z-index:6;display:flex;align-items:center;justify-content:center;gap:8px;height:32px;border-radius:20px 20px 0 0;background:var(--s3);box-shadow:inset 0 -1px 0 var(--hair);color:var(--ink2);font:500 12px/16px var(--font);font-variant-numeric:tabular-nums;opacity:0;clip-path:inset(0 0 100%);visibility:hidden;transition:opacity .2s,clip-path .24s cubic-bezier(.2,0,0,1),visibility 0s .24s}
#feedBar[data-on]{opacity:1;clip-path:inset(0);visibility:visible;transition-delay:0s}
#feedBar button{appearance:none;height:24px;padding:0 8px;border:0;border-radius:6px;background:none;color:var(--ink1);font:inherit;font-weight:600;cursor:pointer}
#feedBar button:hover{background:var(--hov)}
#feedBar button[aria-busy="true"]{opacity:.5}
.pane{transition:padding-top .24s cubic-bezier(.2,0,0,1)}
[data-paused] .pane{padding-top:32px}
[data-feed="stale"]{--st-run:var(--st-wait)}
[data-feed="stale"] :is(.typing i,.room-st i::before,.lv-flow::before){animation-play-state:paused}
[data-feed="stale"] :is(.room-st i,.lv-flow)::before{display:none}
.nav .ns-beat,.room-fold .ns-beat,#phd .ns-beat,.jr-live .jr-col .ns-beat{animation:none}

/* 进行中的辩论，页头多了「到此收尾」「停止」：不够宽时标签页和操作换到元信息下面一行（和更窄时同一套排法），标题不被挤成两截 */
@container pane (min-width:820.02px) and (max-width:1040px){
  .phd.rec:has(#tabs):has([data-live="status"]){display:grid;grid-template-columns:minmax(0,1fr);column-gap:12px}
  .phd.rec:has(#tabs):has([data-live="status"]) .prow{display:contents}
  .phd.rec:has(#tabs):has([data-live="status"]) .ptl{grid-row:1;align-self:center}
  .phd.rec:has(#tabs):has([data-live="status"]) .pmeta{grid-row:2;grid-column:1/-1}
  .phd.rec:has(#tabs):has([data-live="status"]) .ptools{grid-row:3;grid-column:1/-1;margin-top:12px}
  #pane.return-topic .phd.rec:has(#tabs):has([data-live="status"]){grid-template-columns:auto minmax(0,1fr)}
  #pane.return-topic .phd.rec:has(#tabs):has([data-live="status"]) .back{grid-column:1;grid-row:1}
  #pane.return-topic .phd.rec:has(#tabs):has([data-live="status"]) .ptl{grid-column:2}
}
@container pane (min-width:640.02px) and (max-width:1040px){.phd.rec:has([data-live="status"]) #tabs{margin-right:auto}}

@media (max-width:760px){
  .rail-mid{display:contents}
  #feedBar{position:fixed;inset:0 0 auto;z-index:40;height:calc(32px + env(safe-area-inset-top));padding-top:env(safe-area-inset-top);border-radius:0}
  [data-paused] .app{padding-top:calc(42px + env(safe-area-inset-top))}
  .pane{transition:transform .28s cubic-bezier(.2,.8,.2,1)}
  [data-paused] .pane{top:calc(32px + env(safe-area-inset-top));padding-top:0}
  [data-paused] .phd{padding-top:12px}
  [data-paused] .pm-old{display:none}
  .room-row{min-height:40px}.room-row+.room-row{margin-top:-4px}
  .lv-away{margin:0 8px}
  .lv-acts{flex:1 1 100%}.lv-acts .btn{flex:1;height:40px}
}
@media (max-height:860px) and (min-width:761px){
  .rail-mid{overflow:auto;padding:0 14px;margin:0 -14px}
  .rail-mid>.nav{flex:1 0 auto;min-height:264px;height:0}
}
@media (prefers-reduced-motion:reduce){
  :is(.room-st i,.lv-flow)::before{display:none}
  .room-st i[data-at="now"]{background:var(--st-run)}
  .typing i{animation:none!important;opacity:.7}
}`;
  document.head.append(st);
  return {rail, cast, steps, inspector, slot, paint, tick, feed, sent, lost, news, latest, morph};
})();
