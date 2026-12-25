/* 额度卡（v4.12）：最需要的时候先说重点。
   用完了写「3 天后恢复」；没登录写「需要登录」，点一下复制登录命令；没安装写「没安装」，数字收起来。
   条子是剩下的额度，小刻度是剩下的时间：条子比刻度短，就是用得比时间快。
   照现在的速度会在重置前用完，才写「照这样，周六 18:00 用完」；不会用完就什么都不写。 */
window.QuotaPace = (() => {
  'use strict';
  const EARLY = .05;   // 刚重置不到 5% 的时间，用量太少，不预测
  /* 这个窗口的时间还剩多少（0–1）；不知道窗口多长、什么时候重置就返回 null */
  const timeLeft = (w, now = Date.now() / 1000) => w?.len > 0 && Number.isFinite(w.reset) && w.reset > now && w.reset - now <= w.len * 1.02 ? Math.min(1, (w.reset - now) / w.len) : null;
  /* 按读数那一刻的平均速度，什么时候用完（秒）；重置前用不完返回 0 */
  function gone(w, now = Date.now() / 1000){
    if (timeLeft(w, now) == null || !(w.used > 0) || w.used >= 100 || !Number.isFinite(w.at)) return 0;
    const run = w.len - (w.reset - w.at); if (run < w.len * EARLY || run > w.len) return 0;
    const at = w.at + run * (100 - w.used) / w.used;
    return at < w.reset && at > now ? at : 0;
  }
  function at(sec){
    const d = new Date(sec * 1000), day = x => new Date(x).setHours(0, 0, 0, 0);
    return day(d) === day(Date.now()) ? hm(d) : window.I18N.date(d, {weekday:'short'}).replace(/[()]/g, '') + ' ' + hm(d);
  }
  const pace = w => { const t = gone(w); return t ? tr('flow.pace', {t:at(t)}) : ''; };

  /* x 是 quotaInfo() 算好的一张卡，main 是卡上显示的那个窗口，rows 是还有效的全部窗口 */
  function apply(x, e, main, rows){
    const no = window.JobActions?.why(e);
    if (no?.kind === 'login') return Object.assign(x, {state:'login', left:null, old:false, pending:false, main:no.text, sub:'', tip:tr('panel.q.clLoginHelp')});
    if (no?.kind === 'missing') return Object.assign(x, {state:'missing', left:null, old:false, pending:false, main:no.text, sub:'', def:'', tip:(e === 'antigravity' && startupErrorText(D?.antigravity)) || no.text});
    x.tick = timeLeft(main);
    if (no?.kind === 'out' && x.left === 0) return Object.assign(x, {state:'out', main:no.text});
    const soon = !x.old && pace(main); if (soon) Object.assign(x, {fast:true, window:x.main, main:soon});
    const rest = rows.filter(w => w !== main).map(w => { const t = pace(w); return t && `${w.name || tr(w.k === 'five_hour' ? 'panel.q.h5' : w.k === 'weekly' ? 'panel.q.week' : 'panel.q.ag.model')} · ${t}`; }).filter(Boolean);
    if (soon || rest.length) x.tip = [soon ? `${x.window} · ${soon}` : '', ...rest, x.tip].filter(Boolean).join('\n');
    return x;
  }
  const short = x => x.state === 'login' || x.state === 'missing' ? x.main : '';
  const canCopy = () => HTTP && !REMOTE;
  const side = x => x.state === 'login' && canCopy() ? SVG.copy : x.state === 'login' || x.state === 'missing' ? '' : null;   // 右边不放数字时放什么
  const tick = x => x.tick == null ? '' : `<u aria-hidden="true" style="left:${(x.tick * 100).toFixed(1)}%"></u>`;

  /* 没登录：点一下复制登录命令。写全路径，不用先配 PATH，也不用管现在在哪个目录 */
  const command = () => D?.home ? `python -X utf8 "${D.home}\\council.py" claude-login` : 'council claude-login';
  async function copy(){
    try { await navigator.clipboard.writeText(command()); toast(tr('flow.loginCopied')); }
    catch(e){ toast(command(), true); }
  }
  document.addEventListener('click', ev => {
    const b = ev.target.closest('.qm[data-state="login"],.quota-chip[data-state="login"]'); if (!b || !canCopy()) return;
    ev.stopPropagation(); copy();
  }, true);

  const st = document.createElement('style'); st.id = 'quota-pace-css';
  st.textContent = `
.qm:not(:has(.qmt)){grid-template-rows:auto}
.qmt{grid-column:1/-1;position:relative;display:block}
.qmt .mtr{display:block}
.qmt u{position:absolute;top:-3px;width:2px;height:10px;margin-left:-1px;border-radius:1px;background:var(--ink1);box-shadow:0 0 0 2px var(--s2);text-decoration:none}
.qm.old .qmt u{opacity:.4}
.qm.fast small{color:var(--warn-t,var(--warn))}
.qm:is([data-state="login"],[data-state="missing"]) .av{filter:grayscale(1);opacity:.55}
.qm[data-state="login"] b svg{width:16px;height:16px;color:var(--ink3)}
.qm[data-state="login"]:hover b svg{color:var(--ink1)}
.quota-chip b.txt{font:500 12px/1.4 var(--font);color:var(--ink3)}`;
  document.head.append(st);
  return {timeLeft, gone, at, pace, apply, short, side, tick, command};
})();
