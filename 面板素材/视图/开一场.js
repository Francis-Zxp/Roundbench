/* 开一场（v4.12）：在总览顶部直接发起单问或辩论。
   平时只有一行；点进去就地展开，三只小家伙从右边走到台上站好。
   单问：点谁谁回答。辩论：一条线从左读到右——谁对谁、质询几轮、谁主持；每席名字下面的小牌点一下换一种立场。
   默认值取用户的设置（面板数据里的 D.debate），用不了的成员置灰并写原因。只在本机的电脑页面上出现，手机只读。
   提交走面板的 submitAction（/api/start，沿用 request_id 防重复），成功后直接打开那一场。 */
window.Composer = (() => {
  'use strict';
  /* 每只小家伙的脚底和头顶在图里的高度（占图高的比例，量自 面板素材/任务栏/小家伙-*.png）：脚站在同一条线上，皇冠正好落在头顶 */
  const FEET = {claude:.734, codex:.75, antigravity:.84, whale:.758, meerkat:.836, owl:.828, fox:.828, cat:.828, mouse:.82, octopus:.742, elephant:.797, hamster:.723, snail:.762, penguin:.824, bear:.812, alpaca:.836, beaver:.812};
  const HEAD = {claude:.207, codex:.043, antigravity:.09, whale:.09, meerkat:.055, owl:.109, fox:.168, cat:.137, mouse:.172, octopus:.066, elephant:.055, hamster:.109, snail:.285, penguin:.055, bear:.062, alpaca:.094, beaver:.117};
  const SIDES = ['', 'pro', 'con', 'neutral'], MAX_ROUNDS = 4;
  const ENTER = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13 3.5v3.6a2 2 0 0 1-2 2H3.4"/><path d="M6 6.4 3.2 9.1 6 11.8"/></svg>';
  const home = {open:false, busy:false, kind:'ask', target:'', a:'', b:'', c:'', mod:'', rounds:2, side:{a:'', b:'', c:''}, touched:new Set()};
  const topics = new Map();
  let S = home;
  let root = null, q, peek, more, stage, go, note, opts = null, optsAt = 0, picking = '', byKey = false;
  let shut = false, ime = false, later = null;   // 按 Esc 收起、焦点还在输入框；正在用输入法拼字；拼完再做的事
  const sideWord = s => tr('start.' + (s || 'any'));
  const usable = () => HTTP && !REMOTE && !PHONE.matches;
  const why = e => window.JobActions?.why(e) || null;
  const calm = () => !window.Motion || window.Motion.reduced;

  /* ---------- 样子 ---------- */
  const STYLE = `
.cz{--fs:64px;--cw:84px;--line:calc(var(--fs)*.84 + 12px);container:cz/inline-size;position:relative;z-index:4;border-radius:14px;background:var(--s2);box-shadow:inset 0 1px 0 var(--hi),0 0 0 1px var(--ring),var(--sh);transition:box-shadow var(--dur-base) var(--ease-standard)}
.cz:hover,.cz[data-open="1"]{box-shadow:inset 0 1px 0 var(--hi),0 0 0 1px var(--hair2),var(--sh2)}
[data-theme="obsidian"] .cz{background:var(--bg);box-shadow:inset 0 0 0 1px var(--hair2)}
[data-theme="obsidian"] .cz:hover,[data-theme="obsidian"] .cz[data-open="1"]{box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--ink1) 20%,transparent)}
[data-theme="dark"] .cz{background:var(--bg);box-shadow:inset 0 0 0 1px var(--hair2)}
[data-theme="dark"] .cz:hover,[data-theme="dark"] .cz[data-open="1"]{box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--ink1) 24%,transparent)}
[data-theme="glass"] .cz{background:linear-gradient(180deg,rgba(255,255,255,.9),rgba(251,250,253,.8))}
.cz-follow{position:sticky;bottom:0;z-index:4;max-width:1000px;margin:0 auto}
.cz-follow::before{content:"";position:absolute;inset:-18px -4px -32px;pointer-events:none;background:linear-gradient(transparent,var(--s1) 18px)}
.cz[data-open="0"]:has(.cz-q:focus){outline:3px solid color-mix(in srgb,var(--focus) 35%,transparent)}   /* 按 Esc 收起后焦点还在这里：和搜索框同样的一圈 */
.cz-top{display:flex;align-items:flex-start;gap:12px;padding:0 10px 0 24px}
.cz-q{appearance:none;flex:1;min-width:0;height:52px;padding:13px 0;border:0;outline:0;resize:none;background:none;color:var(--ink1);font:400 16px/26px var(--font);overflow:hidden;cursor:text}
.cz-q::placeholder{color:var(--ink3);opacity:1}
.cz[data-open="0"] .cz-q{white-space:pre;mask-image:linear-gradient(90deg,#000 calc(100% - 24px),transparent)}
.cz[data-open="1"] .cz-q{overflow-y:auto;max-height:min(40vh,320px)}
.cz-peek{flex:none;display:flex;gap:4px;height:52px;padding-right:6px;align-items:center;pointer-events:none}
.cz-peek>span{position:relative;display:block;width:28px;height:28px}
.cz-peek img,.cz-peek .av-mono{position:absolute;inset:0;width:28px!important;height:28px!important;top:calc(var(--f)*28px);transition:translate var(--dur-base) var(--spring-snappy)}
@media (prefers-reduced-motion:no-preference){.cz[data-open="0"]:hover .cz-peek img{translate:0 -3px}}
.cz-peek>span:nth-child(2) img{transition-delay:40ms}.cz-peek>span:nth-child(3) img{transition-delay:80ms}
.cz[data-open="1"] .cz-peek,.cz[data-open="0"] .cz-kind,.cz[data-open="0"] .cz-more{display:none}
.cz-kind{margin-top:10px}
.cz-floor{position:relative;display:flex;align-items:flex-end;gap:12px;padding:2px 12px 12px 12px}
.cz-floor::before{content:"";position:absolute;left:18px;right:12px;top:calc(2px + var(--line));height:1px;background:linear-gradient(90deg,var(--hair2) 0,var(--hair2) 58%,transparent)}
.cz-stage{position:relative;flex:1;min-width:0;display:flex;align-items:flex-start;min-height:calc(var(--line) + 54px)}
.cz-p{position:relative;flex:0 1 var(--cw);min-width:0;width:var(--cw);display:flex;flex-direction:column;align-items:center}
.cz-who{appearance:none;position:relative;border:0;padding:0;background:none;color:var(--ink1);width:100%;display:flex;flex-direction:column;align-items:center;font:500 13px/18px var(--font);border-radius:12px;cursor:pointer;-webkit-tap-highlight-color:transparent}
.cz-who:focus-visible,.cz-rnd:focus-visible,.cz-add:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
.cz-fig{position:relative;display:block;width:var(--fs);height:var(--line)}
.cz-fig .av{position:absolute;left:0;top:calc(12px + var(--f)*var(--fs));width:var(--fs)!important;height:var(--fs)!important;z-index:1;transform-origin:50% calc((.84 - var(--f))*100%);transition:transform var(--dur-slow) var(--spring-snappy),opacity var(--dur-base),filter var(--dur-base)}
.cz-fig .av-mono{transform:scale(.8)}
.cz-fig::after{content:"";position:absolute;left:20%;right:20%;bottom:-4px;height:8px;border-radius:50%;background:radial-gradient(closest-side,rgba(38,32,24,.24),transparent);transition:opacity var(--dur-base)}
:is([data-theme="dark"],[data-theme="obsidian"]) .cz-fig::after{background:radial-gradient(closest-side,rgba(0,0,0,.7),transparent)}
.cz-fig .crown{position:absolute;left:50%;top:calc(12px + var(--h)*var(--fs) - 14px);width:18px;height:18px;margin-left:-9px;color:var(--gold);z-index:2;filter:drop-shadow(0 1px 1px rgba(0,0,0,.18))}
[data-theme="glass"] .cz-fig .crown{color:#C2911A}   /* 琉璃的 --gold 是写字用的深色，画王冠会发褐 */
.cz-name{display:block;max-width:100%;margin-top:9px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:500}
.cz-sub{display:block;max-width:calc(100% + 8px);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font:400 12px/16px var(--font);color:var(--ink3)}
.cz-who:active .cz-fig .av{transform:scale(.94)}
/* 单问：选中的那位更大、在笑、脚下一道亮线；其余的退后半步 */
.cz-ask .cz-who{color:var(--ink3);transition:color var(--dur-base)}
.cz-ask .cz-fig .av{transform:scale(.8);opacity:.6}
.cz-ask .cz-fig::after{opacity:.5}
.cz-ask .cz-who:not([aria-disabled="true"]):hover{color:var(--ink1)}
@media (prefers-reduced-motion:no-preference){.cz-ask .cz-who:not([aria-disabled="true"]):hover .av{opacity:.95;transform:scale(.88)}}
.cz-ask .cz-who[aria-checked="true"]{color:var(--ink1)}
.cz-ask .cz-who[aria-checked="true"] .cz-name{font-weight:600}
.cz-ask .cz-who[aria-checked="true"] .av{transform:none;opacity:1}
.cz-ask .cz-who[aria-checked="true"] .cz-fig::after{opacity:1}
.cz-ask .cz-who::before{content:"";position:absolute;left:50%;top:calc(var(--line) - 1px);width:44px;height:3px;margin-left:-22px;border-radius:2px;background:var(--accent);transform:scaleX(0);opacity:0;transition:transform var(--dur-slow) var(--spring-gentle),opacity var(--dur-fast);z-index:2}
.cz-ask .cz-who[aria-checked="true"]::before{transform:none;opacity:1}
/* 用不了的：灰、闭着眼，名字下面写原因 */
.cz-who[aria-disabled="true"],.cz-who.zz{color:var(--ink3);cursor:default}
.cz .cz-who[aria-disabled="true"] .av,.cz .cz-who.zz .av{filter:grayscale(1);opacity:.42}
/* 辩论 */
.cz-vs{flex:none;width:18px;text-align:center;font:500 13px/18px var(--font);color:var(--ink3);margin-top:calc(var(--line)*.5)}
.cz-st{appearance:none;display:inline-flex;align-items:center;justify-content:center;height:22px;min-width:46px;margin-top:5px;padding:0 9px;border:0;border-radius:6px;background:none;box-shadow:inset 0 0 0 1px var(--hair2);color:var(--ink3);font:500 12px/1 var(--font);white-space:nowrap;cursor:pointer;transition:background var(--dur-fast),color var(--dur-fast),box-shadow var(--dur-fast)}
.cz-st:hover{color:var(--ink1);background:var(--hov)}
.cz-st[data-side="pro"]{background:var(--ink1);color:var(--s2);box-shadow:none}
.cz-st[data-side="con"]{color:var(--ink1);box-shadow:inset 0 0 0 1.5px var(--ink1)}
.cz-st[data-side="neutral"]{color:var(--ink1);background:var(--s4);box-shadow:none}
.cz-role{margin-top:5px;font:500 12px/22px var(--font);color:var(--warn-t);white-space:nowrap}
.cz-add{appearance:none;flex:none;width:52px;height:var(--line);border:0;padding:0 0 8px;background:none;display:grid;place-items:end center;color:var(--ink3);border-radius:12px;cursor:pointer}
.cz-add>i{display:grid;place-items:center;width:28px;height:28px;border-radius:50%;background:var(--s2);box-shadow:inset 0 0 0 1px var(--hair2);transition:color var(--dur-fast),box-shadow var(--dur-fast)}
:is([data-theme="dark"],[data-theme="obsidian"]) .cz-add>i{background:var(--bg)}
.cz-add:hover>i{color:var(--ink1);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--ink1) 34%,transparent)}
.cz-add svg{width:12px;height:12px}
.cz-rnd{position:relative;flex:none;width:136px;display:flex;flex-direction:column;align-items:center;border-radius:12px;color:var(--ink2);font:500 13px/18px var(--font);touch-action:none}
.cz-nodes{display:flex;align-items:flex-end;height:calc(var(--line) + 7px)}
.cz-nodes>i{position:relative;display:grid;place-items:end center;width:30px;height:100%;cursor:pointer}
.cz-nodes>i::before{content:"";width:13px;height:13px;border-radius:50%;background:var(--s2);box-shadow:inset 0 0 0 1.5px var(--ink4);transition:background var(--dur-fast),box-shadow var(--dur-fast),scale var(--dur-base) var(--spring-snappy)}
:is([data-theme="dark"],[data-theme="obsidian"]) .cz-nodes>i::before{background:var(--bg)}
.cz-nodes>i:hover::before{scale:1.18}
.cz-nodes>i.on::before{background:var(--ink1);box-shadow:none}
.cz-rnd>span:last-child{margin-top:2px;white-space:nowrap}
/* 换人：从脚下弹开的一排小家伙 */
.cz-pick{position:absolute;z-index:6;top:calc(var(--line) + 14px);display:flex;gap:2px;padding:6px;border-radius:14px;background:var(--s1);box-shadow:inset 0 1px 0 var(--hi),0 0 0 1px var(--ring),var(--pop);transform-origin:var(--ox,50%) 0;animation:wh-pop-in var(--dur-base) var(--ease-decelerate)}
[data-theme="glass"] .cz-pick{background:#fff}
.cz-pick>button{appearance:none;border:0;background:none;width:76px;padding:6px 4px 8px;border-radius:10px;display:flex;flex-direction:column;align-items:center;color:var(--ink1);font:500 12px/16px var(--font);cursor:pointer}
.cz-pick>button:hover,.cz-pick>button:focus-visible{background:var(--hov);outline:0}
.cz-pick>button:focus-visible{box-shadow:inset 0 0 0 2px var(--focus)}
.cz-pick>button[aria-checked="true"]{background:var(--s3)}
.cz-pick>button>span:not(.av){max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cz-pick small{font:400 12px/16px var(--font);color:var(--ink3);white-space:nowrap}
.cz-pick .av{width:44px;height:44px;margin-bottom:4px}
.cz-pick>button[aria-disabled="true"]{color:var(--ink3);cursor:default;background:none}
.cz-pick>button[aria-disabled="true"] .av{filter:grayscale(1);opacity:.42}
.cz-pick .cz-no{display:grid;place-items:center;width:44px;height:44px;margin-bottom:4px;color:var(--ink3)}
.cz-pick .cz-no svg{width:16px;height:16px}
.cz-go{appearance:none;flex:none;position:relative;display:inline-flex;align-items:center;gap:8px;height:36px;padding:0 13px 0 16px;border:0;border-radius:10px;background:var(--accent);color:var(--on-accent);font:600 13px/1 var(--font);white-space:nowrap;cursor:pointer;transition:opacity var(--dur-base),scale var(--dur-fast) var(--ease-standard),background var(--dur-fast)}
.cz-go:not(:disabled):hover{background:color-mix(in srgb,var(--accent) 88%,var(--bg))}
@media (prefers-reduced-motion:no-preference){.cz-go:not(:disabled):active{scale:var(--scale-press)}}
.cz-go:disabled{opacity:.34;cursor:default}
.cz[data-busy="1"] .cz-go:disabled{opacity:1}
.cz[data-busy="1"] :is(.cz-stage,.cz-kind){opacity:.6;pointer-events:none}
.cz-go svg{width:15px;height:15px}
.cz-go .dots3 i{width:4px;height:4px;background:currentColor}
.cz-note{display:flex;align-items:flex-start;gap:10px;margin:-2px 14px 14px 24px;font:400 13px/20px var(--font);color:var(--st-fail,var(--bad));white-space:pre-line;overflow-wrap:anywhere}
.cz-note .btn{height:28px;margin-top:-4px}
@container cz (max-width:640px){
  .cz-floor,.cz-top{--cw:70px}
  .cz-stage{--cw:70px}
  .cz-rnd{width:106px}.cz-nodes>i{width:24px}
  .cz-add{width:36px}
  .cz-go{padding:0;width:36px;justify-content:center}.cz-go>span:first-child{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
}
@container cz (max-width:500px){
  .cz-stage{--cw:62px;--fs:54px}.cz-floor{--fs:54px}
  .cz-vs{width:12px}.cz-rnd{width:86px}.cz-nodes>i{width:20px}.cz-name{font-size:12px}
}
@media (pointer:coarse){.cz-st{height:28px}}`;

  const st = document.createElement('style'); st.id = 'composer-css'; st.textContent = STYLE; document.head.append(st);
  function build(){
    if (root) return root;
    root = document.createElement('section');
    root.className = 'cz'; root.dataset.open = '0';
    root.innerHTML = `<div class="cz-top"><textarea class="cz-q" rows="1" maxlength="20000" autocomplete="off" spellcheck="false"></textarea><span class="cz-peek" aria-hidden="true"></span>`
      + `<span class="seg cz-kind" role="group"><button type="button" data-kind="ask"></button><button type="button" data-kind="debate"></button></span></div>`
      + `<div class="cz-more"><div class="cz-floor"><div class="cz-stage"></div><button type="button" class="cz-go" data-k="go"></button></div><div class="cz-note" role="alert" hidden></div></div>`;
    q = root.querySelector('.cz-q'); peek = root.querySelector('.cz-peek'); more = root.querySelector('.cz-more');
    stage = root.querySelector('.cz-stage'); go = root.querySelector('.cz-go'); note = root.querySelector('.cz-note');
    const saved = ss.get('start', {});
    if (saved?.kind === 'debate') S.kind = 'debate';
    if (typeof saved?.target === 'string') S.last = saved.target;
    bind();
    window.I18N?.onChange?.(() => { words(); drawPeek(); if (S.open) draw(); });
    window.Members?.onChange?.(() => { drawPeek(); if (S.open){ settle(); draw(); } });
    return root;
  }
  function words(){
    q.placeholder = tr(S.ctx ? 'start.follow' : 'start.ph'); q.setAttribute('aria-label', q.placeholder);
    root.setAttribute('aria-label', S.ctx ? q.placeholder : tr('start.aria'));
    root.querySelector('.cz-kind').hidden = !!S.ctx;
    root.querySelector('.cz-kind').setAttribute('aria-label', tr('start.kind'));
    root.querySelectorAll('[data-kind]').forEach(b => { b.textContent = tr('start.' + b.dataset.kind); });
  }

  /* ---------- 小家伙 ---------- */
  const lift = e => { const s = MEM?.get(e)?.sprite; return {f:(.84 - (FEET[s] ?? .84)), h:(HEAD[s] ?? .06)}; };
  const vars = e => { const {f, h} = lift(e); return `--f:${f.toFixed(3)};--h:${(h + f).toFixed(3)}`; };
  const fig = (e, face, key, crown) => `<span class="cz-fig" data-fk="${esc(key)}" style="${vars(e)}">${crown ? CROWN : ''}${av(e, 64, '', face)}</span>`;
  function drawPeek(){
    const h = (S.ctx ? [S.target] : memberIds()).map(e => `<span data-fk="s:${esc(e)}" style="${vars(e)}">${av(e, 28, '', why(e) ? 'closed' : 'normal')}</span>`).join('');
    if (peek.dataset.h !== h){ peek.innerHTML = h; peek.dataset.h = h; }
  }

  /* ---------- 谁坐在哪 ---------- */
  /* 用户设置里的甲、乙、主持和轮数。旧服务的面板数据没有这一项：展开时问一次 /api/options */
  const prefs = () => D?.debate || opts?.debate || {};
  function settle(){
    const ids = memberIds(), free = ids.filter(e => !why(e)), d = prefs();
    const has = e => ids.includes(e) ? e : '';
    const last = S.ctx ? S.ctx.target : S.last;
    if (!S.touched.has('target')) S.target = [last, ...ids].find(e => has(e) && !why(e)) || has(last) || ids[0] || '';
    if (S.ctx) return;
    const want = {a:has(engId(d.a || 'codex')) || ids[0] || '', b:has(engId(d.b || 'claude')) || ids[1] || ''};
    if (want.a === want.b) want.b = ids.find(e => e !== want.a) || '';
    /* 设置里的那位现在用不了，就换成还空着的一位；都用不了时保留原样，置灰写原因 */
    const taken = new Set(['a', 'b', 'c'].filter(s => S.touched.has(s)).map(s => S[s]).filter(Boolean));
    for (const s of ['a', 'b']){
      if (S.touched.has(s)) continue;
      const other = want[s === 'a' ? 'b' : 'a'];
      let e = want[s];
      if (taken.has(e) || why(e)) e = free.find(x => !taken.has(x) && x !== other) || free.find(x => !taken.has(x)) || ids.find(x => !taken.has(x)) || e;
      S[s] = e; taken.add(e);
    }
    if (!S.touched.has('mod')){
      const m = d.moderator === 'none' ? 'none' : has(engId(d.moderator || D?.moderator || 'claude')) || ids[0] || 'none';
      S.mod = m !== 'none' && why(m) ? free.find(x => ![S.a, S.b, S.c].includes(x)) || free[0] || m : m;
    }
    if (!S.touched.has('rounds')) S.rounds = Number.isInteger(d.rounds) ? Math.max(0, Math.min(MAX_ROUNDS, d.rounds)) : 2;
    if (S.c && !ids.includes(S.c)) S.c = '';
  }
  const seated = () => S.kind === 'ask' ? [S.target] : [S.a, S.b, S.c, S.mod === 'none' ? '' : S.mod].filter(Boolean);
  const ready = () => !!q.value.trim() && !S.busy && (S.kind === 'ask' ? !!S.target : !!S.a && !!S.b) && !seated().some(why);

  /* ---------- 画 ---------- */
  const modelOf = e => { const m = String((D?.defaults || {})[e] || '').split(' · ')[0]; return m ? prettyModel(m) : ''; };
  function askHTML(){
    return memberIds().map(e => { const no = why(e), on = e === S.target;
      return `<div class="cz-p"><button type="button" class="cz-who" role="radio" data-k="t:${esc(e)}" data-target="${esc(e)}" aria-checked="${on}"${no ? ' aria-disabled="true"' : ''} tabindex="${on ? 0 : -1}" aria-label="${esc([mname(e), no ? no.text : modelOf(e)].filter(Boolean).join(' · '))}">`
        + fig(e, no ? 'closed' : on ? 'happy' : 'normal', 's:' + e) + `<span class="cz-name">${esc(mname(e))}</span><span class="cz-sub">${esc(no ? no.text : on ? modelOf(e) : '')}</span></button></div>`; }).join('');
  }
  const SEAT = {a:'甲', b:'乙', c:'丙'};
  function seatHTML(s){
    const e = S[s], no = why(e), side = S.side[s], label = tr('start.seatAria', {seat:roleName(SEAT[s]), name:mname(e)});
    return `<div class="cz-p"><button type="button" class="cz-who${no ? ' zz' : ''}" data-k="s:${s}" data-seat="${s}" aria-haspopup="menu" aria-expanded="${picking === s}" aria-label="${esc(label + (no ? ' · ' + no.text : ''))}" title="${esc(mname(e))}">`
      + fig(e, no ? 'closed' : 'normal', 's:' + e) + `<span class="cz-name">${esc(mname(e))}</span></button>`
      + (no ? `<span class="cz-sub" style="margin-top:8px">${esc(no.text)}</span>` : `<button type="button" class="cz-st" data-k="d:${s}" data-side="${side}" data-st="${s}" aria-label="${esc(tr('start.stAria', {name:mname(e), st:sideWord(side)}))}">${esc(sideWord(side))}</button>`) + '</div>';
  }
  function debateHTML(){
    const vs = `<span class="cz-vs" aria-hidden="true">${esc(tr('start.vs'))}</span>`, more = memberIds().filter(e => e !== S.a && e !== S.b && !why(e));
    const third = S.c ? vs + seatHTML('c') : more.length ? `<button type="button" class="cz-add" data-k="add" data-seat="c" aria-haspopup="menu" aria-expanded="${picking === 'c'}" title="${esc(tr('start.add'))}" aria-label="${esc(tr('start.add'))}"><i><svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M6 1.8v8.4M1.8 6h8.4"/></svg></i></button>` : '';
    const n = S.rounds, word = n ? NowState.rounds(n, LANG()) : tr('start.rounds0');
    const rnd = `<div class="cz-rnd" role="slider" tabindex="0" data-k="rnd" aria-label="${esc(tr('start.rounds'))}" aria-valuemin="0" aria-valuemax="${MAX_ROUNDS}" aria-valuenow="${n}" aria-valuetext="${esc(word)}"><span class="cz-nodes" aria-hidden="true">${Array.from({length:MAX_ROUNDS}, (_, i) => `<i data-round="${i + 1}"${i < n ? ' class="on"' : ''}></i>`).join('')}</span><span aria-hidden="true">${esc(word)}</span></div>`;
    const m = S.mod, no = m !== 'none' && why(m), mlabel = tr('start.seatAria', {seat:tr('start.mod'), name:m === 'none' ? tr('start.noMod') : mname(m)});
    const mod = m === 'none'
      ? `<div class="cz-p"><button type="button" class="cz-add" data-k="s:mod" data-seat="mod" aria-haspopup="menu" aria-expanded="${picking === 'mod'}" aria-label="${esc(mlabel)}" title="${esc(tr('start.mod'))}"><i>${CROWN}</i></button><span class="cz-sub" style="margin-top:9px;line-height:18px">${esc(tr('start.noMod'))}</span></div>`
      : `<div class="cz-p cz-mod"><button type="button" class="cz-who${no ? ' zz' : ''}" data-k="s:mod" data-seat="mod" aria-haspopup="menu" aria-expanded="${picking === 'mod'}" aria-label="${esc(mlabel + (no ? ' · ' + no.text : ''))}" title="${esc(mname(m))}">${fig(m, no ? 'closed' : 'normal', 'm:' + m, true)}<span class="cz-name">${esc(mname(m))}</span></button>`
        + (no ? `<span class="cz-sub" style="margin-top:8px">${esc(no.text)}</span>` : `<span class="cz-role">${esc(tr('start.mod'))}</span>`) + '</div>';
    return seatHTML('a') + vs + seatHTML('b') + third + rnd + mod;
  }
  /* 台上重画以后找回焦点：先找原来那个按钮，没了就找同一席（「+」变成了坐下的第三位，或反过来） */
  const place = () => { const a = document.activeElement; return root.contains(a) ? {...a.dataset} : {}; };
  const again = ({k, seat}) => k && root.querySelector(`[data-k="${CSS.escape(k)}"]`) || seat && stage.querySelector(`[data-seat="${CSS.escape(seat)}"]`) || null;
  function draw(){
    const at = place();
    const h = S.kind === 'ask' ? askHTML() : debateHTML();
    root.querySelectorAll('[data-kind]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.kind === S.kind)));
    if (stage.dataset.h !== h){
      stage.className = 'cz-stage cz-' + S.kind; stage.innerHTML = h; stage.dataset.h = h;
      stage.setAttribute('role', S.kind === 'ask' ? 'radiogroup' : 'group'); stage.setAttribute('aria-label', tr(S.kind === 'ask' ? 'start.who' : 'start.seats'));
      if (!root.contains(document.activeElement)) again(at)?.focus({preventScroll:true});
    }
    sync();
  }
  /* 换位、换人、切换单问和辩论：小家伙从原来的位置走过去 */
  function move(change){
    const at = place();
    if (window.Motion && !calm()) Motion.flip(stage, () => { change(); draw(); }, {selector:'.cz-fig', key:el => el.dataset.fk}); else { change(); draw(); }
    if (!root.contains(document.activeElement)) again(at)?.focus({preventScroll:true});
  }
  function sync(){
    const on = ready(), label = tr(S.busy ? 'start.going' : 'start.go');
    go.disabled = !on; root.dataset.busy = S.busy ? '1' : '0'; q.readOnly = S.busy;
    const h = `<span>${esc(label)}</span>` + (S.busy ? '<span class="dots3" aria-hidden="true"><i></i><i></i><i></i></span>' : ENTER);
    if (go.dataset.h !== h){ go.innerHTML = h; go.dataset.h = h; go.setAttribute('aria-label', label); }
  }
  function grow(){
    if (!S.open){ q.style.height = ''; q.scrollTop = 0; return; }
    q.style.height = 'auto'; q.style.height = Math.max(78, q.scrollHeight) + 'px';   // 展开后至少两行，写长了跟着长高
  }
  function hop(e){
    if (calm()) return;
    stage.querySelectorAll('[data-fk="s:' + CSS.escape(e) + '"] .av').forEach(el => el.animate([{translate:'0 0'}, {translate:'0 -9px', offset:.36}, {translate:'0 0'}], {duration:Motion.dur.slow, easing:Motion.ease.standard.css}));
  }

  /* ---------- 展开、收起 ---------- */
  function morph(change, visible){
    const pane = S.ctx && $('#pbd'), bottom = pane && pane.scrollHeight - pane.scrollTop - pane.clientHeight < 2;
    const h0 = root.offsetHeight; change(); const h1 = root.offsetHeight;
    if (bottom){ pane.scrollTop = pane.scrollHeight; return; }
    if (calm() || h0 === h1) return;
    const o = visible ? 'visible' : 'clip';
    root.animate([{height:h0 + 'px', overflow:o}, {height:h1 + 'px', overflow:o}], {duration:Motion.dur.base, easing:Motion.ease.standard.css});
  }
  function open(){
    if (S.open || !usable()) return;
    shut = false; settle();
    const act = () => { S.open = true; root.dataset.open = '1'; draw(); grow(); };
    morph(() => { if (window.Motion && !calm()) Motion.flip(stage, act, {selector:'[data-fk]', key:el => el.dataset.fk, sources:[peek]}); else act(); });
    for (const e of memberIds()) if (MEM?.hasAvatar(e)) new Image().src = MEM.avatar(e, 'happy');
    load();
  }
  /* stay：按 Esc 收起。里面的按钮都藏起来了，焦点留在输入框上；接着打字、按回车、点一下就再展开 */
  function close(stay){
    if (!S.open || S.busy) return;
    unpick(); if (stay){ shut = true; q.focus({preventScroll:true}); }
    const act = () => { S.open = false; root.dataset.open = '0'; drawPeek(); grow(); };
    morph(() => { if (window.Motion && !calm()) Motion.flip(peek, act, {selector:'[data-fk]', key:el => el.dataset.fk, sources:[stage]}); else act(); }, true);
  }
  const idle = () => S.open && !q.value.trim() && !S.busy && !S.err?.check;
  async function load(){
    window.JobActions?.scan().then(() => { if (S.open){ settle(); draw(); } });
    if (D?.debate || (opts && performance.now() - optsAt < 60000)) return;
    try {
      const o = await api('/api/options');
      if (o?.current?.debate){ opts = {debate:o.current.debate}; optsAt = performance.now(); if (S.open) move(settle); }
    } catch(e){}   // 读不到设置就照常用甲 Codex、乙 Claude，不打断
  }

  /* ---------- 换人 ---------- */
  function unpick(back){
    const s = picking; if (!s) return; picking = '';
    root.querySelector('.cz-pick')?.remove();
    const b = stage.querySelector(`[data-seat="${s}"]`); b?.setAttribute('aria-expanded', 'false');
    if (back) b?.focus({preventScroll:true});
  }
  function pick(s, at){
    if (picking === s) return unpick(true);
    unpick();
    const ids = memberIds(), cur = S[s];
    /* 只剩一位能加的时候不用选，直接坐下 */
    if (s === 'c' && !cur){ const left = ids.filter(e => e !== S.a && e !== S.b && !why(e)); if (left.length === 1 && ids.length <= 3) return seat('c', left[0]); }
    picking = s; at.setAttribute('aria-expanded', 'true');
    const el = document.createElement('div'); el.className = 'cz-pick'; el.setAttribute('role', 'menu'); el.setAttribute('aria-label', at.getAttribute('aria-label'));
    const no = s === 'mod' ? tr('start.noMod') : s === 'c' && cur ? tr('start.drop') : '';
    el.innerHTML = ids.map(e => { const x = why(e); return `<button type="button" role="menuitemradio" tabindex="-1" data-pick="${esc(e)}" aria-checked="${e === cur}"${x ? ' aria-disabled="true"' : ''}>${av(e, 44, '', x ? 'closed' : e === cur ? 'happy' : 'normal')}<span>${esc(mname(e))}</span>${x ? `<small>${esc(x.text)}</small>` : ''}</button>`; }).join('')
      + (no ? `<button type="button" role="menuitemradio" tabindex="-1" data-pick="none" aria-checked="${cur === 'none'}"><span class="cz-no av">${SVG.missing}</span><span>${esc(no)}</span></button>` : '');
    const floor = more.querySelector('.cz-floor'); floor.append(el);
    const box = floor.getBoundingClientRect(), r = at.getBoundingClientRect(), mid = r.left + r.width / 2 - box.left;
    const left = Math.max(8, Math.min(mid - el.offsetWidth / 2, box.width - el.offsetWidth - 8));
    el.style.left = left + 'px'; el.style.setProperty('--ox', (mid - left) + 'px');
    (el.querySelector('[aria-checked="true"]') || el.querySelector('button')).focus({preventScroll:true});
  }
  function seat(s, e){
    unpick(true);
    if (e === S[s]) return;
    move(() => {
      S.touched.add(s);
      if (s === 'mod'){ S.mod = e; return; }
      if (e === 'none'){ S.c = ''; S.side.c = ''; return; }
      const from = ['a', 'b', 'c'].find(x => x !== s && S[x] === e);
      if (from){ S[from] = S[s]; S.touched.add(from); if (!S[from]) S.side[from] = ''; }   // 他本来坐在另一席：两位对调
      S[s] = e;
    });
    if (e !== 'none') hop(e);
  }
  function setRounds(n){
    S.rounds = Math.max(0, Math.min(MAX_ROUNDS, n)); S.touched.add('rounds'); draw();
  }

  /* ---------- 开始 ---------- */
  const request = () => S.kind === 'ask' ? {kind:'ask', prompt:q.value.trim(), target:S.target, ...(S.ctx ? {thread:S.ctx.thread} : {})}
    : {kind:'debate', prompt:q.value.trim(), a:S.a, b:S.b, ...(S.c ? {c:S.c} : {}), moderator:S.mod, rounds:S.rounds,
      ...(['a', 'b', 'c'].some(s => S[s] && S.side[s]) ? {stances:Object.fromEntries(['a', 'b', 'c'].filter(s => S[s] && S.side[s]).map(s => [s, S.side[s]]))} : {})};
  function say(err){
    note.hidden = !err; note.textContent = '';
    if (!err) return;
    const text = document.createElement('span');
    text.textContent = err.status === 403 && /preview/i.test(err.message) ? tr('panel.sel.preview') : err.message || tr('panel.err.partial');
    note.append(text);
    if (err.check){ const b = document.createElement('button'); b.type = 'button'; b.className = 'btn'; b.textContent = tr(err.retry ? 'panel.write.retry' : 'panel.write.check'); b.onclick = () => submit(err.check); note.append(b); }
  }
  async function submit(again){
    if (!usable() || S.busy || (!again && (!ready() || !canWrite()))) return;
    const here = SEL, current = S;
    unpick(); S.err = null; say(null); S.busy = true; sync();
    try {
      const j = await (again ? again() : api('/api/start', request(), 30000));
      if (!current.ctx){ ss.set('start', {kind:current.kind, target:current.target}); current.last = current.target; }
      await waitRec(j.id);
      clear(current);
      if (SEL !== here || activeDialog) return;
      if (!current.ctx) return openRecord(j.id, true);
      const b = $('#pbd'); b.scrollTop = b.scrollHeight;
    } catch(err){
      current.busy = false; current.err = err;
      if (current !== S) return;
      say(err); sync();
      if (!err.check && root.isConnected) q.focus({preventScroll:true});
    }
  }
  function clear(s){
    s.busy = s.open = false; s.touched.clear(); s.side = {a:'', b:'', c:''}; s.c = ''; keep(s, '');
    if (s !== S) return;
    q.value = ''; say(null); root.dataset.open = '0'; drawPeek(); grow(); sync();
  }
  const draftKey = s => 'council.startDraft' + (s.ctx ? '.' + s.ctx.key : '');
  function keep(s, text){
    s.draft = text;
    try { text ? sessionStorage.setItem(draftKey(s), text) : sessionStorage.removeItem(draftKey(s)); } catch(e){}
  }

  /* ---------- 事件 ---------- */
  function bind(){
    root.addEventListener('pointerdown', ev => { byKey = false; if (!S.open && ev.target !== q){ ev.preventDefault(); q.focus({preventScroll:true}); } });
    q.addEventListener('focus', () => { if (!shut) open(); });
    const spelt = () => { ime = false; const f = later; later = null; if (f) setTimeout(f, 0); };
    q.addEventListener('compositionstart', () => { ime = true; });
    q.addEventListener('compositionend', spelt);
    q.addEventListener('blur', () => { spelt(); if (document.hasFocus()) shut = false; });   // 切到别的窗口再回来，收着的还是收着
    q.addEventListener('input', () => { open(); if (S.err){ S.err = null; say(null); } grow(); keep(S, q.value); sync(); });
    root.addEventListener('click', ev => {
      if (!S.open) return open();
      const el = ev.target.closest('[data-kind],[data-target],[data-st],[data-seat],[data-pick],[data-round],.cz-go'); if (!el || S.busy) return;
      if (el === go) return submit();
      if (el.dataset.kind && !S.ctx){ if (el.dataset.kind !== S.kind){ unpick(); move(() => { S.kind = el.dataset.kind; }); } return q.focus({preventScroll:true}); }
      if (el.dataset.target) choose(el.dataset.target);
      else if (el.dataset.st){ const s = el.dataset.st; S.side[s] = SIDES[(SIDES.indexOf(S.side[s]) + 1) % SIDES.length]; draw(); }
      else if (el.dataset.pick){ if (el.getAttribute('aria-disabled') !== 'true') seat(picking, el.dataset.pick); }
      else if (el.dataset.round){ const n = +el.dataset.round; setRounds(n === S.rounds ? n - 1 : n); }
      else if (el.dataset.seat) pick(el.dataset.seat, el);
      /* 用鼠标选完人、换完立场，光标回到问题里：接着按回车就是开始，不会又点一次刚才那个 */
      if (ev.detail && !picking) q.focus({preventScroll:true});
    });
    root.addEventListener('keydown', ev => {
      byKey = true;
      if (ev.isComposing || ev.keyCode === 229) return;
      if (ev.key === 'Escape'){ if (!S.open) return; ev.stopPropagation(); ev.preventDefault(); if (picking) unpick(true); else close(true); return; }
      if (ev.target === q){ if (ev.key === 'Enter' && !ev.shiftKey){ ev.preventDefault(); S.open ? submit() : open(); } return; }
      if (ev.key === 'Enter' && ev.target.closest('.cz-ask .cz-who')){ ev.preventDefault(); return q.value.trim() ? submit() : q.focus({preventScroll:true}); }   // 用方向键选好人，回车就开始
      const step = {ArrowRight:1, ArrowDown:1, ArrowLeft:-1, ArrowUp:-1}[ev.key];
      const rnd = ev.target.closest('.cz-rnd');
      if (rnd){
        const n = ev.key === 'Home' ? 0 : ev.key === 'End' ? MAX_ROUNDS : step ? S.rounds + ({ArrowUp:1, ArrowDown:-1}[ev.key] ?? step) : null;
        if (n != null){ ev.preventDefault(); setRounds(n); } return;
      }
      if (!step) return;
      const list = ev.target.closest('.cz-pick') ? [...root.querySelectorAll('.cz-pick button')] : ev.target.closest('.cz-ask') ? [...stage.querySelectorAll('.cz-who:not([aria-disabled="true"])')] : null;
      if (!list?.length) return;
      ev.preventDefault();
      const next = list[(list.indexOf(ev.target.closest('button')) + step + list.length) % list.length];
      if (next.dataset.target) choose(next.dataset.target); else next.focus({preventScroll:true});
    });
    /* 没写字就离开：键盘走开时收起，鼠标点别处时等这一下点完再收，免得列表在手指下面挪位 */
    document.addEventListener('focusin', ev => { if (byKey && !root.contains(ev.target) && idle()) close(); if (picking && !ev.target.closest?.('.cz-pick') && !ev.target.closest?.('[data-seat]')) unpick(); });
    document.addEventListener('pointerdown', ev => { byKey = false; if (picking && !ev.target.closest('.cz-pick,[data-seat]')) unpick(); }, true);
    document.addEventListener('keydown', () => { byKey = true; }, true);
    document.addEventListener('click', ev => { if (root.isConnected && !root.contains(ev.target) && idle() && ev.target.isConnected) close(); });
    new ResizeObserver(() => { if (S.open) grow(); }).observe(root);
  }
  function choose(e){
    if (why(e)) return;
    if (e !== S.target){ S.target = e; S.touched.add('target'); draw(); hop(e); }
    stage.querySelector(`[data-target="${CSS.escape(e)}"]`)?.focus({preventScroll:true});
  }

  /* 总览和各话题共用输入框。请求可能在切页后才回来，草稿和忙闲状态归发出它的地方。 */
  function mount(host, ctx){
    if (!host) return;
    if (!usable()){ root?.remove(); return; }
    build();
    if (ctx && !topics.has(ctx.key)) topics.set(ctx.key, {open:false, busy:false, kind:'ask', touched:new Set()});
    const next = ctx ? topics.get(ctx.key) : home;
    next.ctx = ctx;
    if (next !== S || S.draft === undefined){
      unpick(); shut = false; S = next;
      try { S.draft ??= sessionStorage.getItem(draftKey(S)) || ''; } catch(e){ S.draft ??= ''; }
      q.value = S.draft; root.dataset.open = S.open ? '1' : '0'; words(); say(S.err); sync();
    }
    if (ctx && !S.busy) settle();
    if (root.parentNode === host) return refresh();
    host.replaceChildren(root); drawPeek(); grow();
    if (S.open){ settle(); draw(); }
  }
  /* 整块换掉的那一刻输入框会离开页面，焦点和光标就没了：换之前叫一次，搬回来以后再叫它返回的那个 */
  function hold(){
    const a = document.activeElement; if (!root?.contains(a)) return null;
    const current = S, at = place(), sel = a === q && [q.selectionStart, q.selectionEnd, q.selectionDirection], y = q.scrollTop;
    return () => {
      if (current !== S || !root.isConnected || root.contains(document.activeElement)) return;
      shut = !S.open; (a.isConnected ? a : again(at) || q).focus({preventScroll:true});
      if (sel){ q.setSelectionRange(...sel); q.scrollTop = y; }
    };
  }
  /* 正在用输入法拼字时不能换：拼到一半的字会断。返回 true 表示先等着，这个词拼完再叫 fn */
  const wait = fn => ime && !!root?.isConnected && (later = fn, true);
  /* 额度、登录状态变了：灰着的可能又能用了 */
  function refresh(){
    if (!root?.isConnected) return;
    if (!S.open) return drawPeek();
    if (!picking && !S.busy) draw();
  }
  const focus = () => { if (usable() && root?.isConnected){ q.focus(); open(); } };
  return {usable, mount, hold, wait, refresh, focus, close, stand:vars, get state(){ return S; }, get el(){ return root; }, request};
})();
