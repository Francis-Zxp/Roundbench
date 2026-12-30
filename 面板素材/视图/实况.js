/* 实况（v4.12）：「谁在做什么」只有一个来源——每场会商的 now（后端 council.job_now() 算好，名称和记号见 面板素材/状态.js）。
   左栏、右栏、话题、记录页、小屋、节奏轨道要的状态都从这里拿：这里只挑出新的那一份 now，换成各处要的样子，不再从文字或流水里推断。
   没有 now 的旧记录照它自己写的说，不猜谁在写。画法在 实况画面.js。

   window.Live
     now / state / phase      这一场的 now、状态、到了哪一步（文字）
     list / count             进行中和排队的，排好序、数清楚
     guests                   交出去的人（Muse）：out 已交出、writing 正在写回、late 还没带回、returned 已带回、failed 没有收回
     members                  每位成员此刻的状态（右栏和小屋用）
     steps                    这一场的步骤（左栏、右栏用）
     jobState / rhythm        给小屋、节奏轨道的一份，带着原样的 now
     beat / check / cadence   数据还新鲜吗、多久问一次
     sig                      画面要不要重画：这串字没变就不用 */
window.Live = (() => {
  'use strict';
  const NS = window.NowState, FRESH = 60000, HOUR = 3600e3;
  const ENDED = new Set(['done', 'error', 'stopped', 'interrupted', 'unknown']);
  const lang = () => window.I18N?.lang || 'zh';
  const word = (k, v) => NS.word(k, lang(), v);
  const ms = s => { const t = T(s); return t && !isNaN(t) ? t.getTime() : 0; };

  /* ---------- 哪一份 now 最新 ----------
     /api/live 每秒一份，面板数据.js 每两秒一份：时间更晚的那份说了算；一样晚时，已经结束的那份说了算 */
  /* 每秒那份有多旧。断线以后停在断开的那一刻算：画面既然停住了，就不能过一分钟又退回更旧的那份 */
  const age = () => performance.now() - activityAt - (NS.Feed.stale ? Date.now() - NS.Feed.last : 0);
  const fresh = () => age() <= FRESH;
  const liveJob = id => typeof activityJobs === 'object' && fresh() ? activityJobs?.[id] : null;
  const stamp = n => Math.max(n.since || 0, n.seen || 0, ...(n.seats || []).map(s => Math.max(s.since || 0, s.seen || 0)));
  function nowOf(r){
    if (!r) return null;
    const own = r.now || null, live = liveJob(r.id)?.now || null;
    if (!own || !live) return live || own;
    const d = stamp(live) - stamp(own);
    return d > 0 || (!d && !ENDED.has(own.state)) ? live : own;
  }
  const stale = r => typeof isStale === 'function' ? isStale(r) : !!r.stale;
  function stateOf(r){
    if (!r) return 'unknown';
    if (stale(r)) return r.stale_reason === 'exited' ? 'interrupted' : 'unknown';
    const s = nowOf(r)?.state; if (s) return s;
    return r.state === 'running' && r.ag_starting ? 'starting' : r.state === 'queued' || r.state === 'running' || ENDED.has(r.state) ? r.state : 'unknown';
  }
  const ended = r => ENDED.has(stateOf(r));

  /* ---------- 秒表 ---------- */
  const began = r => nowOf(r)?.began || ms(r?.started) / 1000 || null;
  function spent(r){   // 这一场走了多少毫秒；结束的停在结束那一刻
    const n = nowOf(r), b = began(r); if (!b) return null;
    return n && ENDED.has(n.state) && n.since > b ? (n.since - b) * 1000 : NS.since(b);
  }
  const clock = r => { const x = spent(r); return x == null ? '' : NS.clock(x); };
  /* 多久没动静只看每秒一份的实时活动：面板数据.js 不是每秒都写，它旧了不等于人停了 */
  const quiet = s => s?.seen && fresh() ? NS.quietFor(s) : 0;
  const quietText = q => word('quiet', {t:NS.span(q, lang())});

  /* ---------- 到了哪一步 ---------- */
  const detail = r => r.progress_detail || r.status?.progress_detail;
  /* 旧记录没有 now：阶段只认它自己写下的 progress_detail */
  function stageOf(r){
    const n = nowOf(r), d = detail(r);
    if (n?.phase) return {stage:n.phase === 'summary' || n.phase === 'verify' ? n.phase : 'round', round:n.phase === 'open' || n.phase === 'ask' ? 0 : n.round ?? null};
    return {stage:d?.stage || '', round:Number.isInteger(d?.round) ? d.round : null};
  }
  const aheadOf = r => { const n = nowOf(r)?.ahead ?? r.queue?.ahead; return Number.isInteger(n) && n > 0 ? n : 0; };
  const queueText = r => { const n = aheadOf(r); return word('queued') + (n ? ' · ' + word('ahead', {n}) : ''); };
  const verifyText = n => n?.verify?.[1] ? ' ' + n.verify.join('/') : '';
  function phaseOf(r){
    const n = nowOf(r), st = stateOf(r);
    if (st === 'queued') return queueText(r);
    if (st === 'starting') return tr('panel.p.agStarting');
    if (ENDED.has(st)) return word(st);
    if (!n?.phase) return r.kind !== 'debate' ? tr('panel.st.answering') : moderatorProgress(r, r.progress, detail(r)) || word('running');
    if (n.phase === 'verify') return NS.phase(n, lang()) + verifyText(n);
    return NS.phase(n, lang()) + (n.wrapping ? ' · ' + tr('flow.wrapping') : '');
  }

  /* ---------- 进行中的、排队的 ---------- */
  const brief = r => nowOf(r) || {state:stateOf(r), began:began(r), ahead:r.queue?.ahead};
  const list = () => NS.sortLive(M.running, brief);
  const count = (gs = guests(), rows = M.running) => NS.count(rows, gs.filter(g => g.state === 'out' || g.state === 'writing'), brief);

  /* ---------- 交出去的人 ----------
     服务每次都给全部还没回来的；某一位不见了，去 returns 里看是带回了还是没收回来，两处都没有就安静地离开。 */
  const LEAVE = 5000, WAIT = 8000;
  const track = new Map(), past = new Map();
  const back = () => new Map((Array.isArray(D?.returns) ? D.returns : []).filter(x => typeof x?.id === 'string').map(x => [x.id.replace(/^ret-/, ''), x]));
  const away = g => g.state === 'writing' ? 'writing' : g.state === 'late' || (NS.since(g.since) ?? 0) > HOUR ? 'late' : 'out';
  const topicOf = g => String(g.job || '').replace(/^topic-/, '') || M?.byName?.get(g.topic) || '';
  /* 空闲时 /api/live 十秒才问一次，面板数据.js 可能更新：谁写得晚听谁的 */
  function newest(){
    const own = Array.isArray(D?.guests) ? D.guests : null, live = fresh() && activityGuests;
    return live && own ? (ms(D.generated) / 1000 > activityServerTime + 1 ? own : live) : live || own || [];
  }
  function guests(){
    const raw = newest(), home = back(), t = Date.now(), out = [], here = new Set();
    for (const g of raw){
      if (!g || typeof g.id !== 'string' || !MEM?.get(g.id) || !Number.isFinite(g.since)) continue;
      const k = g.handoff || g.id; if (home.has(k)) continue;
      here.add(k); const x = {...g, key:topicOf(g), state:away(g)};
      track.set(k, {g:x}); out.push(x);   // 又回到名单里的从头算起
    }
    for (const [k, e] of track){
      if (here.has(k)) continue;
      const x = home.get(k); e.gone ??= t;
      if (x && !e.end){ e.end = x.fail ? 'failed' : 'returned'; e.at = t; e.z = x.t; if (!x.fail){ past.set(k, {...e.g, state:'returned', left:t, z:x.t}); if (past.size > 3) past.delete(past.keys().next().value); } }
      if (e.end ? t - e.at < LEAVE : t - e.gone < WAIT) out.push(e.end ? {...e.g, state:e.end, left:e.at, z:e.z} : e.g);   // z：服务记下的那一刻
      else track.delete(k);
    }
    return out;
  }
  const guestKey = g => g.handoff || g.id;

  /* ---------- 每位成员此刻在做什么 ----------
     同时在几场里：正在写的 > 正在启动 > 没答上 > 交了稿或等着 > 排队（看最靠前的） > 等交出去的人；
     一样的时候听左栏排在前面的那一场，小屋里也坐在那一桌 */
  const RANK = {write:6, start:5, fail:4, done:3, wait:3};
  function members(){
    const S = Object.create(null);
    for (const e of memberIds()) S[e] = {st:'idle', say:tr('panel.st.idle'), mark:'', label:'', el:null, jobs:[], rank:0, at:0};
    const put = (e, rank, at, r, x) => {
      const a = S[engId(e)]; if (!a) return;
      if (r && !a.jobs.includes(r)) a.jobs.push(r);
      if (rank < a.rank || (rank === a.rank && at <= a.at)) return;
      delete a.activityTime; Object.assign(a, {label:'', quiet:0, role:''}, x, {rank, at, el:rank >= RANK.start && r ? r.id : null});
    };
    for (const [i, r] of list().entries()){
      const n = nowOf(r), st = stateOf(r);
      if (st === 'queued') put(engOf(askingApp(r)), 1, -(n?.ahead ?? r.queue?.ahead ?? 1e6), r, {st:'wait', mark:'queued', say:queueText(r)});
      else if (n){
        const seats = n.seats || [], off = ENDED.has(st);   // 停下的那一刻谁在写，now 里还写着「在写」：这一场已经不在进行，就不说他在写
        for (const s of seats) if (!off || s.state !== 'write' && s.state !== 'start') put(s.id, RANK[s.state] ?? 3, -i, r, seatSay(s, r, n));
        /* 没答上、已经换了人的（比如原来的主持人）不占席位了，也要说 */
        for (const e of n.failed || []) if (!seats.some(s => engId(s.id) === engId(e) && (s.state === 'write' || s.state === 'start'))) put(e, RANK.fail, -i, r, {st:'error', mark:'fail', say:word('seat.fail')});
      }
      else plain(r, st, put);
    }
    for (const g of guests()) if (g.state === 'out' || g.state === 'writing') put(g.from, .8, g.since, null, {st:'wait', mark:'out', say:tr('panel.st.waitFor', {name:mname(g.id)})});
    afterwards(S, put);
    antigravity(S);
    return S;
  }
  /* 正在做的事。主持人「写」的是总结，不是回答 */
  const act = s => tr('panel.event.' + (s.doing === 'write' && s.role === 'mod' ? 'sum' : s.doing));
  /* 一席 → 一句话 + 一个记号。st 是小屋一直在用的那几个词 */
  function seatSay(s, r, n){
    const {role} = s;
    if (s.state === 'start') return {role, st:'starting', mark:'start', say:tr('panel.st.starting')};
    if (s.state === 'fail') return {role, st:'error', mark:'fail', say:word('seat.fail')};
    if (s.state === 'done') return {role, st:'wait', mark:'done', say:word('seat.done')};
    if (s.state !== 'write'){
      const t = role === 'ask' && n.seats.find(x => x.role === 'answer');
      return {role, st:'wait', mark:'wait', say:t ? tr('panel.st.waitFor', {name:mname(t.id)}) : word('seat.wait')};
    }
    const q = quiet(s), busy = s.doing && s.doing !== 'think';
    return {role, st:busy || r.kind === 'ask' ? 'run' : s.role === 'mod' ? 'mod' : 'think', mark:q ? 'slow' : 'write', quiet:q,
      say:q ? quietText(q) : s.doing ? act(s) : word('seat.write'), label:q ? '' : s.what || '', ...(s.doing ? {activityTime:s.seen} : {})};
  }
  /* 没有 now 的旧记录：一问只有一个人能在答；辩论只说「进行中」，不说是谁在写。活动是服务看到的事实，有就照写 */
  function plain(r, st, put){
    const at = began(r) || 0, ids = (r.engines || []).filter(isEng), run = {st:'run', mark:'running', say:tr('panel.st.answering')};
    if (r.kind !== 'debate'){
      const t = engId(ids[0]), from = engOf(askingApp(r));
      put(t, st === 'starting' ? 5 : 6, at, r, st === 'starting' ? {st:'starting', mark:'start', say:tr('panel.st.starting')} : run);
      if (from && from !== t) put(from, 3, at, r, {st:'wait', mark:'wait', say:tr('panel.st.waitFor', {name:mname(t)})});
    } else {
      const stage = stageOf(r).stage, wait = {st:'wait', mark:'wait', say:word('seat.wait')}, mod = isEng(r.moderator_engine) ? engId(r.moderator_engine) : '';
      for (const e of new Set(ids.map(engId))) put(e, stage === 'round' || !stage ? 6 : 3, at, r, stage === 'round' || !stage ? {...run, st:'think', say:word('running')} : wait);
      if (mod) put(mod, stage === 'summary' ? 6 : 3, at, r, stage === 'summary' ? {...run, st:'mod', say:word('phase.summary')} : wait);
      if (st === 'starting') put('antigravity', 7, at, r, {st:'starting', mark:'start', say:tr('panel.st.starting')});
    }
    const job = liveJobs()[r.id];
    for (const [seat, a] of Object.entries(job?.act || {})) put(a.e || job.seats?.[seat], 7, a.t, r, {st:'run', mark:'write', say:tr('panel.event.' + a.k), label:a.l || '', activityTime:a.t});
  }
  /* 都停下来以后：刚干完活的三分钟内说「刚完成」，出错只记在真正没答上的那一位身上 */
  function afterwards(S, put){
    if (M.running.length) return;
    const r = M.latest, at = r ? ms(r.finished) || ms(r.updated) : 0, age = Date.now() - at;
    if (r && at && (r.state === 'done' || r.state === 'error')){
      const n = nowOf(r), bad = new Set((n?.failed || (r.state === 'error' && r.kind === 'ask' ? r.engines || [] : [])).map(engId));
      if (r.state === 'done' && age < 180000) for (const e of whoOf(r)) if (!bad.has(e)) put(e, .6, at, null, {st:'done', mark:'done', say:tr('panel.st.justDone')});
      if (age < 600000) for (const e of bad) put(e, .7, at, null, {st:'error', mark:'fail', say:tr('panel.st.lastError')});
    }
    if (new Date().getHours() < 7) for (const a of Object.values(S)) if (!a.rank) Object.assign(a, {st:'sleep', say:tr('panel.st.asleep')});
  }
  function antigravity(S){
    const a = S.antigravity, ag = D?.antigravity || {}; if (!a || a.rank >= RANK.start) return;
    const fail = ag.start_error || ag.start_error_code;
    if (ag.starting || M.running.some(r => r.ag_starting && !nowOf(r))) Object.assign(a, {st:'starting', mark:'start', say:tr('panel.st.starting'), label:''});
    else if (fail){ const t = startupErrorText(ag); Object.assign(a, {st:'startError', mark:'fail', say:t, label:t}); }
    else if (ag.running === false && a.rank < .8 && a.st !== 'error') Object.assign(a, {st:'off', mark:'', stuck:!!ag.stuck, say:tr(ag.stuck ? 'panel.st.appStuck' : 'panel.st.appClosed')});
  }

  /* ---------- 这一场的步骤 ----------
     核验是系统自己做的事，单独一步，只在真的核验时出现。提前收尾的那几轮不画。 */
  const planned = r => Math.max(0, nowOf(r)?.rounds ?? (r.rounds == null ? 1 : +r.rounds));
  function steps(r){
    const n = nowOf(r), st = stateOf(r), mark = {queued:'queued', starting:'start', running:'running'}[st] || st;
    if (r.kind !== 'debate'){
      const e = (r.engines || [])[0], seat = n?.seats?.find(s => s.role === 'answer');
      return [{key:'ask', text:tr('panel.step.asked'), at:'done'},
        {key:'answer', text:tr('panel.step.answers', {name:isEng(e) ? mname(e) : tr('panel.other')}), at:st === 'done' ? 'done' : 'now', mark:quiet(seat) ? 'slow' : mark, seats:seat ? [seat] : []},
        {key:'back', text:tr('panel.step.back', {app:zsp(appInfo(askingApp(r)).label)}), at:st === 'done' ? 'done' : 'todo'}];
    }
    const {stage, round} = stageOf(r), late = stage === 'summary' || stage === 'verify', max = planned(r);
    const rounds = late || n?.wrapping ? Math.min(max, round ?? max) : max, seats = n?.seats || [];
    const debate = seats.filter(s => s.role === 'seat'), out = [{key:'open', text:word('phase.open'), seats:debate}];
    for (let i = 1; i <= rounds; i++) out.push({key:'cross' + i, text:word('phase.cross', {n:i}), seats:debate});
    if (isEng(r.moderator_engine)) out.push({key:'summary', text:word('phase.summary'), seats:seats.filter(s => s.role === 'mod')});
    if (stage === 'verify') out.push({key:'verify', text:tr('panel.step.verify'), note:verifyText(n).trim(), seats:[]});
    const at = out.findIndex(x => x.key === (late ? stage : round ? 'cross' + round : 'open'));
    const cur = st === 'done' ? out.length : at < 0 ? out.length - 1 : at, writing = (out[cur]?.seats || []).filter(s => s.state === 'write');
    return out.map((x, i) => ({...x, at:i < cur ? 'done' : i > cur ? 'todo' : 'now', ...(i === cur ? {mark:writing.length && writing.every(quiet) ? 'slow' : mark} : {seats:[]})}));
  }

  /* ---------- 给小屋和节奏轨道 ----------
     now 原样带上；其余字段是它们一直在用的那几个，意思不变 */
  const local = sec => Number.isFinite(sec) && sec > 0 ? sec * 1000 - NS.Feed.skew : null;   // 服务的秒 → 这台机器的毫秒
  const engines = r => (r.engines || []).filter(isEng).map(engId);
  const modOf = r => isEng(r.moderator_engine) ? engId(r.moderator_engine) : null;
  function jobState(r, more){
    const n = nowOf(r), {stage, round} = stageOf(r), st = stateOf(r), queue = n?.ahead != null ? {...r.queue, ahead:n.ahead} : r.queue;
    const counts = verifyCountsOf(r);
    return {id:r.id, kind:r.kind === 'ask' ? 'ask' : 'debate', state:st === 'queued' ? 'queued' : 'running',
      title:cleanTitle(r.title || r.thread || r.id), thread:r.thread || '', engines:engines(r), mod:modOf(r),
      sender:engOf(askingApp(r)), agStarting:st === 'starting', progress:String(r.progress || ''), progressText:phaseOf(r),
      phase:stage === 'summary' || stage === 'verify' ? stage : round >= 1 ? 'round' : 'opening',
      ...(st === 'queued' && queue ? {queue} : {}), round:round || 0, started:local(began(r)) || Date.now(), more, now:n, ...(counts ? {verifyCounts:counts} : {})};
  }
  function rhythm(){
    return list().map(r => {
      const n = nowOf(r), es = engines(r), debate = r.kind === 'debate', {stage, round} = stageOf(r), late = stage === 'summary' || stage === 'verify', rounds = r.kind === 'debate' ? planned(r) : 1;
      const seats = debate && n?.seats ? es.map((_, i) => n.seats.find(s => s.seat === 'abc'[i])) : [];
      return {id:r.id, kind:debate ? 'debate' : 'ask', title:r.thread || cleanTitle(r.title) || r.id, engines:es, mod:modOf(r), asker:engOf(askingApp(r)), rounds,
        step:!debate ? (stateOf(r) === 'queued' ? 0 : 1) : late ? rounds + (modOf(r) ? 1 : 0) : Math.min(round || 0, rounds), started:local(began(r)) || Date.now(),
        seatDone:seats.map(s => late || s?.state === 'done' || s?.state === 'fail'), seatSince:seats.map(s => s?.state === 'write' ? local(s.since) : local(n.since)), stageSince:local(n?.since),
        state:stateOf(r) === 'queued' ? 'queued' : 'running', now:n, cls:debate ? (es.length >= 3 ? 'debate' : 'debate2') : es[0] || 'other'};
    }).concat(handoffs());
  }
  /* 节奏轨道里的「交接」：在外面的、刚有结果的，加上这次打开面板以来带回过的几条 */
  function handoffs(){
    const rows = guests().filter(g => g.state !== 'late'), have = new Set(rows.map(guestKey));
    for (const [k, g] of past) if (!have.has(k) && Date.now() - g.left < HOUR) rows.push(g);
    return rows.map(g => ({id:'handoff:' + guestKey(g), kind:'ask', handoff:true, returned:g.state === 'returned', title:g.topic || '', engines:[g.id], mod:null,
      asker:g.from && MEM?.get(g.from) ? engId(g.from) : null, rounds:1, step:g.state === 'returned' ? 2 : 1, started:local(g.since), stageSince:local(g.since), seatDone:[], seatSince:[local(g.since)],
      state:'running', cls:g.id, guest:g}));
  }

  /* ---------- 数据还新鲜吗 ----------
     任何一次成功读到服务的数据都算一次心跳。刚打开、从后台回来、电脑睡醒时先等三秒，不马上说「停在」 */
  let checked = 0, grace = 0;
  function check(){
    const F = NS.Feed;
    if (!HTTP || document.hidden){ checked = 0; return; }
    const t = Date.now(); if (t - checked > 5000 || t < checked) grace = t + 3000;
    checked = t; if (t >= grace) F.check();
  }
  /* at：服务自己上次核对这份数据的时刻。网页打得开、数据却没人更新了，不算心跳，停在它最后核对的那一刻 */
  let rippled = 0;   // 左下角的绿点：对上数据就荡开一圈，最多半分钟一次。一直动的话，光它就占面板空着时九成多的开销
  function beat(sec, at){
    if (!HTTP) return;
    if (at && Date.now() - at > 12000){ NS.Feed.last = Math.max(NS.Feed.last, at); return; }
    NS.Feed.beat(sec);
    if (Date.now() - rippled > 30000){ rippled = Date.now(); document.querySelector?.('#live i')?.getAnimations?.({subtree:true}).forEach(a => a.play()); }
  }
  /* 直接打开的文件本来就不会更新：停在它写成的那一刻 */
  function snapshot(d){ const t = ms(d?.generated); NS.Feed.last = t || NS.Feed.last; NS.Feed.stale = false; NS.Feed.snapshot(); }
  /* 多久问一次服务：有会商每秒，开着小屋或只有 Muse 在外面每三秒，都没有每十秒 */
  const cadence = () => M?.running.length ? 1000 : SEL.type === 'studio' || guests().some(g => g.state === 'out' || g.state === 'writing') ? 3000 : 10000;

  /* 「最后一次动静」每秒都在变，不影响画面，不算；它安静了几分钟才算 */
  const sig = () => JSON.stringify([M.running.map(r => { const n = nowOf(r); return [stateOf(r), n, (n?.seats || []).map(s => { const q = s.state === 'write' && quiet(s); return q ? quietText(q) : 0; })]; }), liveJobs(), guests()], (k, v) => k === 'seen' ? undefined : v);

  return {now:nowOf, state:stateOf, ended, phase:phaseOf, stage:stageOf, queueText, ahead:aheadOf, began, spent, clock, quiet, quietText, list, count, guests, guestKey, members, act, seatSay, steps, jobState, rhythm, check, beat, snapshot, cadence, age, fresh, sig, word, lang};
})();
