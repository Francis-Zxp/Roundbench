// v4.12 图表：节奏轨道、流向、星图、时间线、作息环照 now / guests 画；在写的会动，写完的不动，截成静态图也分得清；断线停住，交接到时会变。
//   node tests/panel_charts.cjs [--only 关键字] [--shots <目录>]
//   无头 Chrome 打开一张只装图表代码的空页（本机随机端口，只读），数据全是虚构的：不启动 Python，不调用真的引擎，不碰正式版。找不到 Playwright 时跳过。
//   状态用 tests/fixtures/now/states.json（后端 job_now() 真的写出来的样子）。
//   CHARTS_OLD=<旧版 会商台 目录>：图表代码、词条、样式从那里读，用来确认这些用例在旧代码上会失败。
const fs = require('fs'), http = require('http'), path = require('path'), assert = require('assert/strict');
let chromium;
try { ({ chromium } = require(process.env.PLAYWRIGHT_PATH || 'playwright')); } catch { console.log('SKIP 没找到 Playwright（可用 PLAYWRIGHT_PATH 指定）'); return; }
const root = path.resolve(__dirname, '..'), OLD = process.env.CHARTS_OLD, arg = (n) => (process.argv.includes(n) ? process.argv[process.argv.indexOf(n) + 1] : '');
const only = arg('--only'), shotsAt = arg('--shots') && path.resolve(arg('--shots')), sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/* ---------- 空页：面板的样式 + 图表用得到的几份脚本 ---------- */
const SWAP = ['面板.html', '面板素材/视图/数据视图.js', '面板素材/语言/数据视图.js'], TYPE = { '.js': 'text/javascript; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png' };
const read = (rel) => fs.readFileSync(path.join(OLD && SWAP.includes(rel) ? OLD : root, rel));
const blank = () => `<!doctype html><html lang="zh-CN" data-theme="obsidian"><meta charset="utf-8"><title>图表</title><style>${/<style>([\s\S]*?)<\/style>/.exec(read('面板.html'))[1]}</style><script>var sourceOffset = ''; const T = (s) => (s ? new Date(String(s).replace(' ', 'T')) : null);</script>${
  ['状态', '动效', '语言', '语言/面板', '语言/数据视图', '成员', '配色', 'vendor/d3/d3.min', '视图/数据视图'].map((x) => `<script src="/面板素材/${x}.js"></script>`).join('')}<body></body></html>`;
const server = http.createServer((q, a) => {
  const rel = decodeURIComponent(new URL(q.url, 'http://x').pathname).slice(1);
  try {
    if (!rel) return a.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }).end(blank());
    if (!rel.startsWith('面板素材/') || rel.includes('..')) throw 0;
    const body = read(rel); a.writeHead(200, { 'Content-Type': TYPE[path.extname(rel)] || 'application/octet-stream' }).end(body);
  } catch { a.writeHead(404).end(); }
});

/* ---------- 示例状态平移到现在 ---------- */
const FX = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'now', 'states.json'), 'utf8'));
const shift = (x, d) => (typeof x === 'number' ? (x > 1.7e9 && x < 1.9e9 ? x + d : x) : Array.isArray(x) ? x.map((y) => shift(y, d)) : x && typeof x === 'object' ? Object.fromEntries(Object.entries(x).map(([k, v]) => [k, shift(v, d)])) : x);
const state = (key) => shift(FX.states[key], Date.now() / 1000 - FX.t);
const job = (key, i = 0) => state(key).jobs[i];

/* ---------- 页面里的帮手 ---------- */
function lib() {
  const p2 = (n) => String(n).padStart(2, '0'), $ = (s) => document.querySelector(s), all = (s) => [...document.querySelectorAll(s)], text = (e) => (e ? e.textContent.trim() : '');
  const C = window.C = { sec: () => Date.now() / 1000, wait: (ms) => new Promise((r) => setTimeout(r, ms)), all, $, text, opened: [], view: null };
  C.ts = (s) => { const d = new Date(s * 1000); return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`; };
  C.stats = (records, more) => ({ generated: 'g' + Math.random(), records, projects: [{ key: 'Codex|a', app: 'Codex', title: '遮阳实验' }, { key: 'Claude Code|b', app: 'Claude Code', title: '问卷' }],
    topics: [{ key: 't1', name: '南窗遮阳', n: 9 }, { key: 't2', name: '量表', n: 9 }], counts: { total: records.length, kind: { ask: records.length, debate: 0 } }, ...more });
  C.ask = (i, ago, o) => ({ i, k: 'ask', t: C.ts(C.sec() - ago), s: 'done', e: ['codex'], p: 0, sec: 60, al: 800, ql: 12, ...o });
  C.clear = () => { C.view?.destroy(); C.view = null; document.body.replaceChildren(); };
  C.mount = (kind, stats, opts = {}, w = 1240, h = 720) => {
    C.clear(); C.opened = [];
    document.body.innerHTML = `<div id="tools" class="dv-tools" style="position:fixed;left:0;top:0;width:${w}px;height:44px"></div><div id="host" class="dv-host${kind === 'rhythm' ? ' rh-host' : ''}" style="position:fixed;inset:48px auto auto 0;width:${w}px;height:${h}px"></div><div id="insp" style="position:fixed;left:${w + 16}px;top:0;width:300px"></div>`;
    C.view = DataViews.mount(kind, $('#host'), stats, { theme: 'obsidian', lang: I18N.lang, tools: $('#tools'), inspect: (x) => { $('#insp').innerHTML = x; }, lookup: () => null, open: (i) => C.opened.push(i), topic() {}, project: (k) => C.opened.push('窗口 ' + k), ...opts });
    return C.view;
  };
  /** 实况给轨道的一行：now 原样带上，其余是一直在用的几个字段（面板素材/视图/实况.js 的 rhythm()） */
  C.row = (j) => {
    const n = j.now || {}, deb = j.kind === 'debate', es = j.engines.map((e) => Members.get(e).id), late = ['summary', 'verify'].includes(n.phase), rounds = deb ? n.rounds ?? j.rounds : 1, mod = Members.get(j.moderator_engine)?.id || null;
    const seats = deb ? es.map((_, i) => (n.seats || []).find((s) => s.seat === 'abc'[i])) : [], ms = (s) => (s ? s * 1000 : null);
    return { id: j.id, kind: j.kind, title: j.title, engines: es, mod, asker: 'codex', rounds, step: !deb ? (n.state === 'queued' ? 0 : 1) : late ? rounds + (mod ? 1 : 0) : Math.min(n.round || 0, rounds), started: ms(n.began) || Date.now(),
      seatDone: seats.map((s) => late || ['done', 'fail'].includes(s?.state)), seatSince: seats.map((s) => ms(s?.state === 'write' ? s.since : n.since)), stageSince: ms(n.since), ...(late ? { phase: n.phase } : {}), state: n.state === 'queued' ? 'queued' : 'running', now: j.now, cls: 'x' };
  };
  C.guest = (g) => ({ id: 'handoff:' + g.handoff, kind: 'ask', handoff: true, returned: g.state === 'returned', title: g.topic, engines: [g.id], mod: null, asker: g.from, rounds: 1, step: g.state === 'returned' ? 2 : 1, started: g.since * 1000, seatDone: [], seatSince: [g.since * 1000], stageSince: g.since * 1000, state: 'running', cls: g.id, guest: g });
  C.rail = async (rows, { records = [], look = {}, id, w, h, ms = 500, more } = {}) => {
    C.rows = rows; C.look = look; C.mount('rhythm', C.stats(records, more), { live: () => C.rows, lookup: (i) => C.look[i] || null, initial: id ?? rows[0]?.id ?? records[0]?.i }, w, h); await C.wait(ms); return C.rh();
  };
  C.rh = () => {
    const cols = all('#host text.rh-col').filter((e) => !e.closest('.rh-lanes,.rh-idle,.rh-tag')), notes = all('#host .rh-note').map((e) => ({ key: e.dataset.key, st: e.dataset.st, run: e.classList.contains('rh-run'), done: e.classList.contains('rh-done'), fail: e.classList.contains('rh-fail'),
      lab: text(e.querySelector('.rh-lab')), tm: text(e.querySelector('.rh-tm')), what: text(e.querySelector('.rh-what')) }));
    const pick = (k) => notes.filter((n) => n[k]).map((n) => n.key).sort();
    return { cols: cols.map(text), current: cols.findIndex((e) => /\brh-col-(run|stop)\b/.test(e.getAttribute('class'))), notes, run: pick('run'), done: pick('done'), fail: pick('fail'), todo: all('#host .rh-todo').length, names: all('#host .rh-lanes .rh-name').map(text), at: Object.fromEntries(notes.map((n) => [n.key, n])),
      chips: all('#host .rh-chip').map(text), insp: text($('#insp')), marks: all('#host .rh-mk').map((e) => e.dataset.key) };
  };
  /** 正在跑的动画：加在谁身上、动了哪些属性 */
  C.moving = () => document.getAnimations().filter((a) => a.playState === 'running' && $('#host')?.contains(a.effect.target)).map((a) => ({
    on: a.effect.target.closest('.rh-run-flow') ? 'flow' : a.effect.target.closest('.ns-beat') ? 'beat' : (a.effect.target.getAttribute('class') || a.effect.target.tagName) + (a.effect.pseudoElement || ''), name: a.animationName || a.transitionProperty || '', key: a.effect.target.closest('[data-key]')?.dataset.key,
    svg: a.effect.target instanceof SVGElement && !!a.effect.target.ownerSVGElement, props: [...new Set(a.effect.getKeyframes().flatMap((k) => Object.keys(k)))].filter((k) => !['offset', 'computedOffset', 'easing', 'composite'].includes(k)) }));
  C.box = (s) => { const r = (typeof s === 'string' ? $(s) : s).getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height, cx: r.x + r.width / 2, cy: r.y + r.height / 2 }; };
  C.many = (n = 160, hours = 6) => C.stats(Array.from({ length: n }, (_, i) => C.ask('r' + i, i * hours * 3600, { e: [['codex', 'claude', 'antigravity'][i % 3]], p: i % 2, tp: i % 4 < 2 ? i % 4 : null })));
  /** 各种还没写完、没写成的记录，加上几份交接 */
  C.mixed = () => C.stats([...Array.from({ length: 24 }, (_, i) => C.ask('d' + i, 7200 + i * 9000, { tp: i % 3 ? i % 2 : null, p: i % 2 })),
    C.ask('run', 100, { s: 'running', sec: null, al: null }), C.ask('queue', 40, { s: 'queued', sec: null, al: null }), C.ask('bad', 900, { s: 'error', sec: null, al: null }), C.ask('gone', 1500, { s: 'running', sr: 'exited', sec: null, al: null }),
    C.ask('halt', 1800, { s: 'stopped', sec: null, al: null }), C.ask('lost', 2100, { s: 'unknown', sr: 'unreadable', sec: null, al: null })],
  { handoffs: [{ i: 'topic-t1:1', k: 't1', n: '南窗遮阳', f: 'claude', s: C.sec() - 300, r: null }, { i: 'topic-t1:2', k: 't1', n: '南窗遮阳', f: 'claude', s: C.sec() - 9000, r: null }, { i: 'topic-t1:3', k: 't1', n: '南窗遮阳', f: 'claude', s: C.sec() - 5000, r: C.sec() - 4000 }, { i: 'topic-t1:4', k: 't1', n: '南窗遮阳', f: 'claude', s: C.sec() - 600, r: null, x: 'failed', z: C.sec() - 400 }] });
}
const cases = [], test = (name, fn) => cases.push([name, fn]);
const shot = async (page, name) => { if (shotsAt) { fs.mkdirSync(shotsAt, { recursive: true }); await page.screenshot({ path: path.join(shotsAt, name + '.png') }); } };
const rail = (page, rows, opts) => page.evaluate(([r, o]) => C.rail(r.map((j) => (j.handoff && !j.kind ? C.guest(j) : C.row(j))), o), [rows, opts]);
const history = (page, rec, look = {}) => page.evaluate(([r, l]) => C.rail([], { records: [{ t: C.ts(C.sec() - 3600), p: 0, ...r }], look: { [r.i]: l } }), [rec, look]);
const drag = async (page, b, from, to) => { await page.mouse.move(b.x + b.w * from, b.cy); await page.mouse.down(); await page.mouse.move(b.x + b.w * (from + to) / 2, b.cy, { steps: 4 }); await page.mouse.move(b.x + b.w * to, b.cy, { steps: 4 }); await page.mouse.up(); };

/* ═════ 节奏轨道 ═════ */
/** now 里在写的席位，轨道上该落在哪一格（列:行） */
function writing(j) {
  const n = j.now, es = j.engines.length;
  if (n?.state !== 'running') return [];
  if (j.kind === 'ask') return ['1:1'];
  if (n.phase === 'verify') return [`${n.round + 1 + (j.moderator_engine ? 1 : 0)}:${es}`];
  return n.seats.filter((s) => s.state === 'write').map((s) => (s.seat === 'mod' ? `${n.round + 1}:${es}` : `${n.round || 0}:${'abc'.indexOf(s.seat)}`)).sort();
}
test('轨道 · 42 种状态：谁在写、写到第几轮都和 now 一致，正好那几格在动', async (page) => {
  const wrong = [];
  for (const key of Object.keys(FX.states)) for (const j of state(key).jobs.filter((x) => x.now && ['running', 'queued', 'starting'].includes(x.now.state))) {
    const m = await rail(page, [j], { ms: 180 }), want = writing(j), moving = await page.evaluate(() => [...new Set(C.moving().filter((a) => a.on === 'beat').map((a) => a.key))].sort());
    if (String(m.run) !== String(want) || String(m.marks.sort()) !== String(want) || String(moving) !== String(want)) wrong.push([key, { 应当: want, 在写: m.run, 会动: moving }]);
  }
  assert.deepEqual(wrong, []);
});
test('轨道 · 在写的一段在动、写完的一段完全静止，动画只动 transform 和 opacity', async (page) => {
  await rail(page, [job('cross3')]); await sleep(900);
  const a = await page.evaluate(() => C.moving());
  assert.deepEqual([...new Set(a.map((x) => x.on))].sort(), ['beat', 'flow'], '只有光点和呼吸的圈在动 ' + JSON.stringify(a));
  assert.equal(a.filter((x) => x.on === 'flow').length, 4); assert.equal(a.filter((x) => x.on === 'beat').length, 2);
  // 流在别人送话过来的弧上，不在自己的横轨上：两个在写的人，各有两条弧送进来
  const d = await page.evaluate(() => [...document.querySelectorAll('#host .rh-run-flow')].map((e) => e.lastChild.getAttribute('d')));
  assert.equal(new Set(d).size, 4); assert.deepEqual(d.filter((x) => !/C/.test(x)), [], '横轨上不能再有流动的线');
  for (const x of a) if (x.on !== 'flow') { assert.deepEqual(x.props.sort(), ['opacity', 'transform']); assert.equal(x.svg, false, '不能加在图里面的图形上'); }
});
test('轨道 · 关掉动画、截成静态图也分得清：线一样细，在写的有光停在线上、圈带缺口，写完的是实心圆点', async (page) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await rail(page, [job('cross1')]); const r = await page.evaluate(() => { const css = (e, k) => getComputedStyle(e)[k], run = C.$('.rh-note.rh-run'), done = C.$('.rh-note.rh-done');
    return { n: C.moving().length, thick: Math.max(...C.all('.rh-ribbon,.rh-run-flow path:not(.rh-glow)').map((e) => parseFloat(css(e, 'strokeWidth')))), at: +getComputedStyle(C.$('.rh-run-flow')).getPropertyValue('--at'), ring: C.$('.rh-mk .ns-ring')?.getAttribute('stroke-dasharray'), core: !!C.$('.rh-mk .ns-core'), dot: css(done.querySelector('.rh-node'), 'fill'), doneMarks: done.querySelectorAll('.ns').length, runKey: run.dataset.key }; });
  assert.equal(r.n, 0, '一个动画都不能跑'); assert.ok(r.thick <= 2, '线不能变粗 ' + r.thick); assert.ok(r.at > .5 && r.at < 1, '光停在线上 ' + r.at); assert.ok(r.ring, '圈上有缺口'); assert.ok(r.core); assert.notEqual(r.dot, 'none'); assert.equal(r.doneMarks, 0);
});
test('轨道 · 写了多久、在做什么写在节点上，每秒在走，和 now 里的时刻对得上', async (page) => {
  const j = job('cross1'), s = j.now.seats.find((x) => x.state === 'write'), a = await rail(page, [j]), key = writing(j)[0]; await sleep(2100);
  const [b, want] = await page.evaluate((t0) => [C.rh(), NowState.clock(NowState.since(t0))], s.since);
  assert.match(a.at[key].tm, /^\d+:\d\d$/); assert.notEqual(b.at[key].tm, a.at[key].tm, '时间在走');
  const secs = (x) => x.split(':').reduce((m, n) => m * 60 + +n, 0); assert.ok(Math.abs(secs(b.at[key].tm) - secs(want)) <= 1, b.at[key].tm + ' / ' + want);
  assert.ok(b.at[key].lab.length > b.at[key].tm.length, '还写着在做什么：' + b.at[key].lab);
});
test('轨道 · 断线：动画、时间都停在最后一次更新，连回来接着走', async (page) => {
  await rail(page, [job('cross1')]); const key = writing(job('cross1'))[0];
  await page.evaluate(() => { const F = NowState.Feed; F.beat(C.sec()); F.last -= 20000; F.check(); }); await sleep(1100);
  const a = await page.evaluate(() => [C.rh(), C.moving().length]); await sleep(2200);
  const b = await page.evaluate(() => [C.rh(), C.moving().length]);
  assert.equal(a[1], 0, '断线后还有动画在跑'); assert.equal(b[0].at[key].tm, a[0].at[key].tm, '断线后时间还在走');
  await page.evaluate(() => NowState.Feed.beat(C.sec())); await sleep(1300);
  const c = await page.evaluate(() => [C.rh(), C.moving().length]); assert.ok(c[1] > 0); assert.notEqual(c[0].at[key].tm, a[0].at[key].tm);
});
test('轨道 · 5 分钟没动静：放慢并写出来，不再装作在忙', async (page) => {
  const j = job('askQuiet'), m = await rail(page, [j]), at = m.at['1:1'];
  assert.match(at.what, /分钟没动静$/, JSON.stringify(at));
  assert.equal(await page.evaluate(() => getComputedStyle(C.$('.rh-mk .ns-beat')).animationDuration), '4.2s');
  // 说几分钟和别处是同一条规则（四舍五入），同一屏上不会一处 1 分钟、一处 2 分钟
  j.now.seats.find((s) => s.state === 'write').seen = Date.now() / 1000 - 100; assert.equal((await rail(page, [j])).at['1:1'].what, '2 分钟没动静');
});
test('轨道 · B2 P1-4 接着跑时，正在重答的人是「在写」，不是旧统计里的「10 字」', async (page) => {
  const j = job('resumed'), li = j.now.seats.findIndex((s) => s.state === 'write'), al = [[900, 2485], [1851, 1851]]; al[1][li] = 10;
  const m = await rail(page, [j], { records: [{ i: j.id, k: 'debate', t: '2026-12-25 10:00:00', s: 'running', e: j.engines, m: j.moderator_engine, rp: 2, al, p: 0 }] });
  assert.deepEqual(m.run, [`1:${li}`]); assert.doesNotMatch(m.at[`1:${li}`].lab, /10 字/);
});
test('轨道 · B2 P1-5 出错、中断的历史记录：错落在出错的那一席、那一轮', async (page) => {
  const base = { k: 'debate', s: 'error', e: ['codex', 'claude'], m: 'antigravity', rp: 2 }, err = { error: '部分完成 · Claude 没有答上：没有登录', state: 'error' };
  const open = await history(page, { ...base, i: 'e1', al: [[48, null]], er: [['b', 0]] }, err);
  assert.deepEqual(open.fail, ['0:1'], '乙开场失败'); assert.ok(!open.at['0:1'].lab.includes('字'));
  const cross = await history(page, { ...base, i: 'e2', al: [[48, 49], [null, 54]], er: [['a', 1]] }, err);
  assert.deepEqual(cross.fail, ['1:0'], '甲在质询 1 失败'); assert.deepEqual(cross.done, ['0:0', '0:1', '1:1']);
  const none = await history(page, { ...base, i: 'e3', e: ['codex', 'claude', 'antigravity'], al: [[null, null, null]], er: [['a', 0], ['b', 0], ['c', 0]] }, err);
  assert.deepEqual(none.fail, ['0:0', '0:1', '0:2'], '三家开场都失败'); assert.deepEqual(none.done, []);
  const killed = await history(page, { ...base, i: 'e4', s: 'running', sr: 'exited', al: [[48, null]], er: [['b', 0]] }, { state: 'running', sr: 'exited' });
  assert.deepEqual(killed.fail, ['0:1'], '乙在答时进程没了'); assert.equal(killed.at['0:1'].st, 'stop'); assert.deepEqual(killed.done, ['0:0']);
  const mod = await history(page, { ...base, i: 'e5', al: [[48, 49], [50, 54]], er: [['mod', null]] }, err);
  assert.deepEqual(mod.fail, ['2:2'], '主持人没写成总结'); assert.deepEqual(mod.done, ['0:0', '0:1', '1:0', '1:1']);
});
test('轨道 · B2 P2-11 第 1 轮就一致：不画没有发生的质询 2、3、4', async (page) => {
  assert.deepEqual((await rail(page, [job('early')])).cols, ['独立作答', '质询 1', '总结']);
});
test('轨道 · B2 P2-11 没有主持人也有核验这一列；同一家坐两席各走各的', async (page) => {
  const v = await rail(page, [job('noMod')]); assert.equal(v.cols.at(-1), '核验'); assert.equal(v.current, v.cols.length - 1); assert.ok(v.names.includes('核验'));
  const s = await rail(page, [job('sameMember')]); assert.deepEqual([s.run, s.at['1:2'].done], [['1:0', '1:1'], true]);
});
test('轨道 · B2 P2-11 这一场从实况里没了、统计还没到：1 秒多就停下', async (page) => {
  await rail(page, [job('cross1')]); await page.evaluate(() => { C.rows = []; }); await sleep(1400);
  assert.deepEqual(await page.evaluate(() => [C.moving().length, C.rh().run]), [0, []]);
});
test('轨道 · B2 P2-12 交接只数接手方；带回以后写用了多久，不再写进行中', async (page) => {
  const g = { ...state('museWait').guests[0], handoff: 'topic-t1:1' }, a = await rail(page, [g]);
  assert.match(a.insp, /1位接手/); assert.doesNotMatch(a.insp, /2位/);
  assert.deepEqual([a.run, a.at['1:1'].st], [[], 'out'], '还没开始写回：信封，不动');
  await page.evaluate((x) => { C.rows = [C.guest({ ...x, state: 'returned', left: x.since * 1000 + 600000 })]; }, g); await sleep(1300);
  const b = await page.evaluate(() => C.rh()); assert.match(b.insp, /10:00用时/); assert.doesNotMatch(b.insp, /进行中/); assert.match(b.at['1:1'].lab, /10 分/); assert.deepEqual(b.run, []);
});
test('轨道 · 交接：只有回答文件真的在变才算在写；正看着的那一份等满 60 分钟写「还没带回」，不跳走', async (page) => {
  const g = state('museWriting').guests[0]; assert.deepEqual((await rail(page, [g])).run, ['1:1']);
  const old = { ...g, state: 'out', handoff: 'topic-t1:9', since: Date.now() / 1000 - 3598 }; await rail(page, [old], { records: [{ i: 'x', k: 'ask', t: '2026-12-24 10:00:00', s: 'done', e: ['codex'], al: 5, ql: 5 }] });
  await sleep(2600); await page.evaluate(() => { C.rows = []; }); await sleep(1300);
  const m = await page.evaluate(() => C.rh()); assert.ok(m.names.includes('Muse')); assert.match(m.at['1:1'].lab, /还没带回/); assert.deepEqual(m.run, []);
});
test('轨道 · B1 D7 核验时出错、统计还没到：核验那一格写出错，不写进行中', async (page) => {
  const j = job('verify'); await rail(page, [j]);
  await page.evaluate(([id, n]) => { C.look = { [id]: { state: 'error', error: '核验时出错', now: { ...n, state: 'error' } } }; C.rows = []; }, [j.id, j.now]); await sleep(1400);
  const m = await page.evaluate(() => C.rh()), key = writing(j)[0]; assert.deepEqual(m.fail, [key]); assert.doesNotMatch(JSON.stringify(m.notes), /进行中/); assert.match(m.at[key].lab, /出错|没答上/);
});
test('轨道 · 列名、状态词和全站共用的一份逐字相同（中、英、韩）', async (page) => {
  for (const lang of ['zh', 'en', 'ko']) {
    await page.evaluate((l) => I18N.set(l), lang);
    for (const key of ['askRun', 'open1', 'cross1', 'sum', 'verify']) { const j = job(key), m = await rail(page, [j], { ms: 120 }); assert.equal(m.cols[m.current], await page.evaluate(([n, l]) => NowState.phase(n, l), [j.now, lang]), key + ' ' + lang); }
    for (const [key, word] of [['interrupted', 'interrupted'], ['stopped', 'stopped'], ['queuedOnly', 'queued'], ['agStart', 'starting']]) { const j = job(key), m = await rail(page, [j], { ms: 120 }); assert.ok(m.chips[0].startsWith(await page.evaluate(([w, l]) => NowState.word(w, l), [word, lang])), key + ' ' + lang + ' ' + m.chips[0]); }
  }
});
const played = (page) => page.evaluate(() => ({ playing: !C.$('#host canvas').hidden, says: C.all('#host .rh-play>span').filter((e) => getComputedStyle(e).visibility !== 'hidden').map(C.text).join('|'), corner: C.all('#host .rh-tag').filter((e) => getComputedStyle(e).display !== 'none').map(C.text).join('') }));
test('轨道 · D13 打开已结束的一场是静止的；按「回放」才播，按钮变「停止」，图角写「回放」，再按就停', async (page) => {
  await history(page, { i: 'd1', k: 'debate', s: 'done', e: ['codex', 'claude', 'antigravity'], m: 'codex', rp: 1, sec: 300, al: [[900, 800, 700], [600, 500, 400]], ds: [[null, null, null], [1, 0, 2]], ml: 1200, ms: '1111011' });
  const idle = { playing: false, says: '回放', corner: '' }, press = async () => { await page.click('#host .rh-play'); await sleep(300); return played(page); };
  assert.deepEqual(await played(page), idle, '一打开就自己播了');
  assert.deepEqual(await press(), { playing: true, says: '停止', corner: '回放' }); assert.deepEqual(await press(), idle);
});
test('轨道 · 回放从画出第一帧算起：电脑正忙、第一帧来得晚，也从第一步开始播', async (page) => {
  await history(page, { i: 'd', k: 'debate', s: 'done', e: ['codex', 'claude'], m: 'antigravity', rp: 1, al: [[900, 800], [700, 600]], ds: [[null, null], [1, 0]], ml: 1200, sec: 300 });
  const r = await page.evaluate(async () => { const at = () => C.$('#host .rh-ribbon.active')?.dataset.from, on = () => C.$('#host').classList.contains('rh-playing'), press = () => C.$('#host .rh-play').click();
    press(); await C.wait(250); const first = at(); press(); await C.wait(100); const idle = at();
    press(); for (const t = performance.now(); performance.now() - t < 5000;); await C.wait(250); const late = [at(), on()]; await C.wait(5000); return { first, idle, late, end: on() }; });
  assert.ok(r.first); assert.equal(r.idle, undefined); assert.deepEqual([r.late, r.end], [[r.first, true], false], JSON.stringify(r));
});
test('轨道 · D14 默认打开哪一场：在写的，再排队的，再 3 分钟内刚结束的，再最近的辩论；芯片前是状态记号', async (page) => {
  const run = job('cross1'), wait = job('queuedOnly'), open = (rows, records) => page.evaluate(async ([r, recs]) => {
    await C.rail(r.map(C.row), { records: recs.map(({ ago, ...x }) => ({ t: C.ts(C.sec() - ago), p: 0, e: ['codex'], ...x })), id: '' });
    return { on: C.$('#host .rh-chip.on').dataset.id.replace('live:', ''), marks: Object.fromEntries(C.all('#host .rh-chip').map((e) => [e.dataset.id, e.querySelector('.ns')?.getAttribute('class') || ''])) };
  }, [rows, records]);
  const old = { i: 'old', k: 'debate', ago: 1440, s: 'done', e: ['codex', 'claude'], m: 'codex', sec: 300, al: [[90, 80], [70, 60]], ml: 120 }, bad = { i: 'bad', k: 'ask', ago: 100, s: 'error', sec: 40 };
  assert.equal((await open([wait, run], [old])).on, run.id, '一场在写、一场在排队'); assert.equal((await open([wait], [old])).on, wait.id);
  const a = await open([], [bad, old, { i: 'cut', k: 'ask', ago: 9000, s: 'running', sr: 'exited' }]); assert.equal(a.on, 'bad', '刚出错的单问'); assert.deepEqual(a.marks, { bad: 'ns ns-fail', old: '', cut: 'ns ns-stop' });
  assert.equal((await open([], [{ ...bad, ago: 700 }, old])).on, 'old', '11 分钟前的单问不算刚结束');
});
test('轨道 · 刚停下、统计还没跟上：芯片照面板那份写，不再写进行中；点开也不画成在写', async (page) => {
  const j = job('cross1'), q = { ...job('askRun'), id: 'q1' }, ends = { done: ['', ''], stopped: ['已停止', 'ns ns-stop'], error: ['出错', 'ns ns-fail'], interrupted: ['已中断', 'ns ns-stop'] };
  for (const [s, bare] of [['running', false], ['queued', true]]) for (const [end, [word, mark]] of Object.entries(ends)) {
    await page.evaluate(([j, q, s]) => C.rail([C.row(j), C.row(q)], { records: [{ i: j.id, k: 'debate', t: C.ts(C.sec() - 300), p: 0, s, e: j.engines, m: j.moderator_engine, al: [[90, 80]] }, { i: q.id, k: 'ask', t: C.ts(C.sec() - 200), p: 0, s, e: q.engines, ql: 9 }], ms: 150 }), [j, q, s]);
    await page.evaluate(([list, end, bare]) => { C.rows = []; for (const r of list) C.look[r.id] = { state: end, ...(bare ? {} : { now: { ...r.now, state: end } }) }; }, [[j, q], end, bare]); await sleep(1300);
    for (const x of [j, q]) {
      const what = `${x.kind} 统计写 ${s}，其实 ${end}`, sel = `#host .rh-chip[data-id="${x.id}"]`, c = await page.evaluate((k) => { const e = C.$(k); return e && [e.querySelector('.ns')?.getAttribute('class') || '', e.title + e.getAttribute('aria-label')]; }, sel);
      assert.ok(c, what + '：芯片不见了'); assert.equal(c[0], mark, what); assert.doesNotMatch(c[1], /进行中|排队/, what + ' ' + c[1]); assert.ok(c[1].includes(word), what + ' ' + c[1]);
      await page.click(sel); await sleep(120); const r = await page.evaluate(() => [C.rh().run, C.moving().filter((m) => /beat|flow/.test(m.on)).length, C.text(C.$('#host')) + C.text(C.$('#insp'))]);
      assert.deepEqual(r.slice(0, 2), [[], 0], what); assert.doesNotMatch(r[2], /进行中|排队中/, what);
    }
  }
});
test('轨道 · 换语言时就地换字，还停在看着的那一场', async (page) => {
  await page.evaluate(() => C.rail([], { records: [C.ask('a', 600), C.ask('b', 900), C.ask('c', 1200, { e: ['claude'] })] })); await page.click('#host .rh-chip[data-id="c"]'); await sleep(300);
  const r = await page.evaluate(async () => { const node = C.$('#host svg.dv4-rh'), before = C.rh(); I18N.set('en'); C.view.setLang('en'); const now = C.rh(); await C.wait(400); const on = C.$('#host .rh-chip[aria-pressed="true"]')?.dataset.id; I18N.set('zh'); return { before: before.cols, now: now.cols, on, same: node === C.$('#host svg.dv4-rh') }; });
  assert.deepEqual(r.before, ['提问', '作答', '回到窗口']); assert.ok(r.now.length === 3 && r.now.every((x) => /^[A-Z]/.test(x)), '马上就是英文：' + r.now); assert.deepEqual([r.on, r.same], ['c', true]);
});
test('轨道 · 统计刷新时芯片行没变就不重建：翻开的芯片行不跳回去，按到一半的「回放」也算数', async (page) => {
  await page.evaluate(async () => { C.recs = [{ i: 'd', t: C.ts(C.sec() - 3600), p: 0, k: 'debate', s: 'done', e: ['codex', 'claude'], m: 'antigravity', rp: 1, al: [[900, 800], [700, 600]], ds: [[null, null], [1, 0]], ml: 1200, sec: 300 }, ...Array.from({ length: 12 }, (_, i) => C.ask('r' + i, 7200 + i * 900, { tp: i % 2 }))]; await C.rail([], { records: C.recs, id: 'd', w: 700 }); });
  const at = await page.evaluate(() => { const e = C.$('#host .rh-chips'); e.scrollLeft = 1e4; const far = e.scrollLeft; C.view.update(C.stats(C.recs)); return [far, C.$('#host .rh-chips').scrollLeft]; });
  assert.ok(at[0] > 100, at[0]); assert.equal(at[1], at[0], '翻开的芯片行跳回去了');
  const b = await page.evaluate(() => C.box('#host .rh-play')); await page.mouse.move(b.cx, b.cy); await page.mouse.down(); await page.evaluate(() => C.view.update(C.stats(C.recs))); await page.mouse.up(); await sleep(200);
  assert.equal((await played(page)).playing, true, '按到一半的「回放」丢了');
  await page.evaluate(() => { C.recs[1].s = 'error'; C.view.update(C.stats(C.recs)); }); assert.equal(await page.evaluate(() => !!C.$('#host .rh-chip[data-id="r0"] .rh-st')), true, '真的变了还是要重画');
});
test('轨道 · D34 主持人是皇冠，和别处一样', async (page) => {
  await rail(page, [job('cross1')]); assert.equal(await page.evaluate(() => C.all('#host .rh-lanes svg.dv4-crown').length), 1);
});
test('轨道 · D34 选中的芯片整个露在两端的渐隐外面', async (page) => {
  for (const id of ['r2', 'r4', 'r7', 'r9', 'r13']) {
    const r = await page.evaluate(async (k) => { await C.rail([], { records: Array.from({ length: 14 }, (_, i) => C.ask('r' + i, 4000 + i * 900, { tp: i % 2 })), id: k, w: 390, ms: 200 }); const b = C.box('#host .rh-chips'), c = C.box('#host .rh-chip.on'), e = C.$('#host .rh-chips'); return { left: c.x - b.x, right: b.x + b.w - c.x - c.w, fade: e.dataset.fade || '' }; }, id);
    assert.ok((!r.fade.includes('l') || r.left >= 32) && (!r.fade.includes('r') || r.right >= 32), id + ' ' + JSON.stringify(r));
  }
});
test('轨道 · 窄屏一打开就看得见正在写的那一段', async (page) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const key of ['askRun', 'open1', 'cross1', 'cross3', 'sum', 'verify']) {
    await rail(page, [job(key)], { w: 390, h: 700 });
    const r = await page.evaluate(() => { const e = C.$('.dv-rhythm .dv-canvas'), c = C.box(e), fade = +(/100% - (\d+)px/.exec(getComputedStyle(e).maskImage)?.[1] || 0), edge = c.x + c.w;
      return { marks: C.all('.rh-mk').map((m) => { const b = C.box(m); return b.x >= c.x - 1 && b.x + b.w <= edge + 1; }), over: C.all('.rh-note.rh-run :is(.rh-lab,.rh-what)').filter((t) => C.text(t) && C.box(t).x + C.box(t).w > edge - fade + 1).map((t) => C.text(t)) }; });
    assert.ok(r.marks.length && r.marks.every(Boolean), key + ' ' + r.marks); assert.deepEqual(r.over, [], key + '：字压在右端的渐隐里');
  }
});

/* ═════ 流向、星图、时间线：同一套记号 ═════ */
const legend = (page) => page.evaluate(() => C.text(C.$('#insp')) + ' ' + C.all('#host .dv4-lg, #host .dv-legend, #host [class*="legend"]').map(C.text).join(' '));
for (const kind of ['flow', 'stars', 'timeline']) {
  test(`三张图 · D9 ${kind}：没写完、没写成的各有各的记号和说法，只有在写的那一个会动`, async (page) => {
    await page.evaluate((k) => C.mount(k, C.mixed()), kind); await sleep(kind === 'stars' ? 3200 : 1800); await shot(page, 'marks-' + kind);
    const text = await legend(page) + (await page.evaluate(() => C.text(C.$('#host')))), words = ['进行中', '排队', '已中断', '已停止', '待核实', '已交出', '还没带回', '没有收回'];
    if (kind !== 'flow') assert.deepEqual(words.filter((w) => !text.includes(w)), [], '图例里缺：');
    assert.doesNotMatch(text, /其他状态/);
    if (kind === 'stars') { const k = await page.evaluate(() => C.all('#host .dv4-keyrow > span').map((e) => e.firstElementChild.outerHTML)); assert.equal(new Set(k).size, k.length, '图例里同一个记号列了两遍：' + (await page.evaluate(() => C.text(C.$('#host .dv4-keyrow'))))); }
    const a = await page.evaluate(() => C.moving());
    assert.ok(a.length >= 1, '在写的那一条没有动'); for (const x of a) { assert.equal(x.on, 'beat', JSON.stringify(x)); assert.equal(x.svg, false); assert.deepEqual(x.props.sort(), ['opacity', 'transform']); }
    assert.equal(a.length, 1);
    const at = await page.evaluate(() => C.box('#host .dv4-marks .ns-mark')); await page.mouse.move(at.cx - 4, at.cy); await page.mouse.move(at.cx, at.cy, { steps: 3 }); await sleep(400);
    assert.match(await page.evaluate(() => C.text(C.$('#host .dv4-tip:not([hidden])'))), /进行中/, '指着会动的记号没有提示');
    await page.evaluate(() => { const F = NowState.Feed; F.beat(C.sec()); F.last -= 20000; F.check(); }); await sleep(200);
    assert.equal(await page.evaluate(() => C.moving().length), 0, '断线后还在动');
  });
}
test('流向 · 结果按状态分开写，不再有一格「其他状态」；一组里只有一种就写那一种', async (page) => {
  await page.evaluate(() => C.mount('flow', C.mixed())); await sleep(1500);
  const names = () => page.evaluate(() => C.all('svg.dv4-flow g.nd').map((n) => n.__data__).filter((d) => String(d.key).startsWith('o:')).map((d) => d.label)), a = await names();
  for (const w of ['完成', '出错', '进行中', '已中断', '已停止', '待核实', '未带回']) assert.ok(a.some((x) => x.startsWith(w)), w + ' / ' + a);
  await page.evaluate(() => C.view.update(C.stats([C.ask('q', 30, { s: 'queued', sec: null }), C.ask('d', 4000)]))); await sleep(1200);
  assert.deepEqual((await names()).sort(), ['完成', '排队'].sort());
});
test('时间线 · 进行中的卡片每秒走时间，断线停住，写完了自己变成用时', async (page) => {
  await page.evaluate(() => { C.now = { state: 'running', began: C.sec() - 100, since: C.sec() - 100 }; C.mount('timeline', C.stats([C.ask('run', 100, { s: 'running', sec: null, al: null }), C.ask('d', 4000)]), { lookup: (i) => (i === 'run' ? { title: '走着的', state: C.now.state === 'done' ? 'done' : 'running', now: C.now } : null) }); }); await sleep(900);
  const day = await page.evaluate(() => C.ts(C.sec() - 100).slice(0, 10)); await page.evaluate((d) => C.view.zoomTo(9, d), day); await sleep(1300);
  const read = () => page.evaluate(() => C.all('svg.dv4-time text').map(C.text).join('|')), a = await read(); await sleep(2100); const b = await read();
  assert.match(a, /1:4\d/); assert.notEqual(a, b, '时间在走');
  await page.evaluate(() => { const F = NowState.Feed; F.beat(C.sec()); F.last -= 20000; F.check(); }); await sleep(1100); const c = await read(); await sleep(2100); assert.equal(await read(), c, '断线后时间还在走');
  await page.evaluate(() => { NowState.Feed.beat(C.sec()); C.now = { state: 'done', began: C.now.began, since: C.now.began + 130 }; }); await sleep(1600); assert.match(await read(), /2 分钟/); assert.equal(await page.evaluate(() => C.moving().length), 0);
});
test('时间线、流向、星图 · 最后一场写完以后，每秒看一次的定时器也停掉', async (page) => {
  for (const kind of ['timeline', 'flow', 'stars']) {
    await page.evaluate((k) => { C.asked = 0; C.now = { state: 'running', began: C.sec() - 100, since: C.sec() - 100 };
      C.mount(k, C.stats([C.ask('run', 100, { s: 'running', sec: null, al: null, tp: 0 }), C.ask('d', 4000, { tp: 0 })]), { lookup: (i) => { C.asked++; return i === 'run' ? { title: '走着的', state: C.now.state, now: C.now } : null; } }); }, kind); await sleep(1200);
    const asked = async (ms) => { await page.evaluate(() => { C.asked = 0; }); await sleep(ms); return page.evaluate(() => C.asked); };
    assert.ok(await asked(2200) > 0, kind + '：在写时每秒要看一次'); await page.evaluate(() => { C.now = { ...C.now, state: 'done', since: C.now.began + 130 }; }); await sleep(2600);
    assert.equal(await asked(2600), 0, kind + '：都写完了还在每秒看一次');
  }
});
test('时间线、流向 · B2 P2-3 交接满 60 分钟自己变成「还没带回」；没收回来的不写进行中', async (page) => {
  for (const kind of ['timeline', 'flow']) {
    await page.evaluate((k) => { const s = C.stats([C.ask('d', 4000)], { handoffs: [{ i: 'topic-t1:1', k: 't1', n: '南窗遮阳', f: 'claude', s: C.sec() - 3596, r: null }, { i: 'topic-t2:1', k: 't2', n: '量表', f: 'claude', s: C.sec() - 60, r: null, x: 'failed', z: C.sec() - 20 }] }); C.mount(k, s); }, kind); await sleep(1300);
    const read = async () => (await legend(page)) + (await page.evaluate(() => C.text(C.$('#host')))), a = await read(); await sleep(4600); const b = await read();
    if (kind === 'timeline') { assert.match(a, /已交出/); assert.match(a, /没有收回/); assert.match(b, /还没带回/); assert.doesNotMatch(b, /已交出/); }
    else { assert.match(a, /已交出/); assert.doesNotMatch(b, /已交出|进行中/); assert.match(b, /未带回|还没带回/); }
  }
});
test('时间线 · D34 「最忙」：图上和右栏是同一天、同一个数，交接不算会商', async (page) => {
  await page.evaluate(() => { const day = 86400, r = Array.from({ length: 30 }, (_, i) => C.ask('o' + i, (8 + i * 2) * day)); for (let i = 0; i < 6; i++) r.push(C.ask('a' + i, 3 * day + i * 60)); for (let i = 0; i < 5; i++) r.push(C.ask('b' + i, day + i * 60));
    C.mount('timeline', C.stats(r, { handoffs: Array.from({ length: 4 }, (_, i) => ({ i: 'topic-t1:' + i, k: 't1', n: '南窗遮阳', f: 'claude', s: C.sec() - day - 600 - i, r: C.sec() - day })) })); }); await sleep(1500);
  const [svg, insp] = await page.evaluate(() => [C.all('svg.dv4-time text').map(C.text).join('|'), C.text(C.$('#insp'))]);
  assert.match(svg, /最忙 · 6 次/); assert.match(insp, /6/); assert.doesNotMatch(insp, /9 ?次/);
});
test('星图 · D30 没有话题的一团写窗口的名字，不写「没有话题」', async (page) => {
  await page.evaluate(() => { const r = []; for (let i = 0; i < 30; i++) r.push(C.ask('a' + i, i * 9000, { tp: null })); for (let i = 0; i < 20; i++) r.push(C.ask('b' + i, i * 9000, { tp: 0, p: 1 })); C.mount('stars', C.stats(r)); }); await sleep(3200);
  const s = await page.evaluate(() => C.all('#host svg text').map(C.text).filter(Boolean)); assert.ok(s.some((x) => x.startsWith('遮阳实验')), s.join('|')); assert.ok(!s.some((x) => /未归话题|没有话题|无话题/.test(x)), s.join('|'));
  assert.equal(s.filter((x) => x.startsWith('遮阳实验')).length, 1, '同一个窗口名写了两遍：' + s.join('|'));
});

/* ═════ B1 的 D1–D10 ═════ */
const flowBox = async (page) => { await page.waitForSelector('.dv4-br .dv-br .overlay'); return page.evaluate(() => C.box('.dv4-br .dv-br .overlay')); };
const range = (page) => page.evaluate(() => ({ on: C.$('#tools [data-r][aria-pressed="true"]')?.dataset.r || '', text: C.text(C.$('#insp .dv4-range')), n: C.text(C.$('#insp .dv-big em')), nodes: C.all('svg.dv4-flow g.nd').length }));
const click = (page, k) => page.evaluate((x) => C.$(`#tools [data-r="${x}"]`).click(), k);
test('流向 · B1 D1 点「7 天」后马上拖时间刷，图和范围跟着走', async (page) => {
  await page.evaluate(() => C.mount('flow', C.many())); await sleep(1100); const b = await flowBox(page); await page.mouse.move(b.x + b.w * .2, b.cy);
  await click(page, '7'); await sleep(60); await drag(page, b, .2, .5); await sleep(900); const a = await range(page); assert.equal(a.on, '', JSON.stringify(a));
  await drag(page, b, .6, .75); await sleep(900); assert.notEqual((await range(page)).text, a.text, '再拖一次没有反应');
});
test('流向 · B1 D2 「7 天」和「全部」快速来回点，节点的竖条一根不少', async (page) => {
  await page.evaluate(() => { const noon = new Date(); noon.setHours(12, 0, 0, 0); const ago = C.sec() - noon / 1000; C.mount('flow', C.stats(Array.from({ length: 40 }, (_, i) => { const old = i >= 20; return C.ask('r' + i, ago + (old ? 20 + i % 15 : i % 5) * 86400 + 60 * i, { e: [['codex', 'claude', 'antigravity'][i % 3]], p: old ? 1 : 0, tp: old ? 1 : 0 }); }))); }); await sleep(1100);
  const n = (await range(page)).nodes; await click(page, '7'); await sleep(150); await click(page, 'all'); await sleep(1400);
  assert.equal((await range(page)).nodes, n); assert.deepEqual(await page.evaluate(() => [...new Set(C.all('svg.dv4-flow g.nd').map((e) => getComputedStyle(e).opacity))]), ['1']);
});
test('流向 · B1 D3 在时间刷最后一天的右半边拖一小段：是最后一天，不是空的', async (page) => {
  await page.evaluate(() => C.mount('flow', C.many())); await sleep(1100); const b = await flowBox(page), n = await page.evaluate(() => C.all('.dv4-br .bars rect').length), x = b.x + b.w - (b.w / n) * .4;
  await page.mouse.move(x, b.cy); await page.mouse.down(); await page.mouse.move(x + 3, b.cy); await page.mouse.move(x + 7, b.cy, { steps: 3 }); await page.mouse.up(); await sleep(900);
  const r = await range(page); assert.ok(r.nodes > 0, JSON.stringify(r)); assert.notEqual(r.n, '0');
});
test('流向 · B1 D4 指着一个节点，无关的名字和引线也变淡', async (page) => {
  await page.evaluate(() => C.mount('flow', C.many())); await sleep(1300);
  const r = await page.evaluate(async () => { const n = C.$('svg.dv4-flow g.nd'); n.dispatchEvent(new PointerEvent('pointerenter', { clientX: 300, clientY: 300 })); await C.wait(600); return C.all('svg.dv4-flow text.lb:not(.on)').map((e) => +getComputedStyle(e).opacity); });
  assert.ok(r.length && r.every((o) => o < .6), r.join());
});
test('流向 · B1 D5 没有窗口的记录不算一个窗口；只交接过的话题没有打不开的「打开这个窗口」', async (page) => {
  const r = await page.evaluate(async () => { const rec = (o) => Array.from({ length: 6 }, (_, i) => C.ask('r' + i, i * 9000, o)); C.mount('flow', C.stats(rec({ p: undefined }))); await C.wait(900); const big = C.all('#insp .dv-big > *').map(C.text);
    C.mount('flow', C.stats(rec({}), { handoffs: [{ i: 'topic-zz:1', k: 'zz', n: '只交接过', s: C.sec() - 600, f: 'user' }] })); await C.wait(1100); const nd = C.all('svg.dv4-flow g.nd').find((n) => String(n.__data__.key).startsWith('p:from:')); nd?.dispatchEvent(new MouseEvent('click', { bubbles: true })); await C.wait(300);
    return { big, nd: !!nd, btn: !!C.$('#insp [data-proj]') }; });
  assert.ok(r.big.some((x) => /^0个窗口$/.test(x.replace(/\s/g, ''))), r.big.join('|')); assert.equal(r.nd, true); assert.equal(r.btn, false);
});
test('流向 · B1 D6 松开时间刷的那一帧，图从原处滑过去，不直接跳到终点', async (page) => {
  // 前后两段的构成要不一样：均匀的数据在某些钟点恰好同比例，图本来就不用动
  await page.evaluate(() => C.mount('flow', C.stats(Array.from({ length: 160 }, (_, i) => C.ask('r' + i, i * 6 * 3600, { e: [i < 78 ? 'claude' : ['codex', 'claude', 'antigravity'][i % 3]], p: i % 2, tp: i % 4 < 2 ? i % 4 : null }))))); await sleep(1300); const b = await flowBox(page);
  await page.mouse.move(b.x + b.w * .3, b.cy); await page.mouse.down(); await page.mouse.move(b.x + b.w * .5, b.cy, { steps: 3 }); await sleep(500);
  const r = await page.evaluate(async ({ x, y }) => { const at = () => C.all('svg.dv4-flow g.nd').map((n) => n.getBoundingClientRect().height).join(), ev = (k, dx) => window.dispatchEvent(new MouseEvent(k, { bubbles: true, view: window, clientX: x + dx, clientY: y })), frame = () => new Promise((f) => requestAnimationFrame(f));
    const from = at(); ev('mousemove', 260); ev('mouseup', 260); await frame(); await frame(); await frame(); const early = at(); await C.wait(1200); return { moved: from !== at(), jumped: early === at() }; }, { x: b.x + b.w * .5, y: b.cy });
  await page.mouse.up(); assert.deepEqual(r, { moved: true, jumped: false });
});
test('流向 · 拖时间刷时，没变的工具栏不跟着每帧重建', async (page) => {
  await page.evaluate(() => C.mount('flow', C.many())); await sleep(1100); const b = await flowBox(page);
  await page.mouse.move(b.x + b.w * .3, b.cy); await page.mouse.down(); await page.mouse.move(b.x + b.w * .4, b.cy, { steps: 4 }); await sleep(120); assert.ok(await page.evaluate(() => !!(C.bar = C.$('#tools .dv4-tools'))));
  await page.mouse.move(b.x + b.w * .7, b.cy, { steps: 8 }); await sleep(120); const same = await page.evaluate(() => C.bar === C.$('#tools .dv4-tools')); await page.mouse.up(); assert.ok(same);
  await sleep(60); await click(page, '7'); await sleep(900); assert.equal((await range(page)).on, '7');
});
test('流向 · 时间刷底下的月份和日期互不相叠；几年的历史、手机宽度也打得开', async (page) => {
  for (const w of [390, 980, 1600]) for (const days of [3, 27, 40, 75, 130, 400, 800, 2000]) {
    const r = await page.evaluate(async ([w, days]) => { C.mount('flow', C.many(200, days * 24 / 200), {}, w, 720); await C.wait(60); const b = C.all('.dv4-br .ax text').map((e) => ({ t: C.text(e), ...C.box(e) })).sort((p, q) => p.x - q.x); return { t: b.map((e) => e.t), hit: b.slice(1).filter((e, i) => e.x < b[i].x + b[i].w + 2).map((e) => e.t), months: b.filter((e) => /月$/.test(e.t)).length }; }, [w, days]);
    const at = `${w} 宽、${days} 天：${r.t.join(' ')}`; assert.deepEqual(r.hit, [], at); assert.ok(r.months >= 1, at); if (days === 800) assert.ok(r.months >= 4, at);
  }
});
test('星图 · B1 D8 指着一团时统计更新，全图不会一直暗着', async (page) => {
  await page.evaluate(() => { const r = []; for (let i = 0; i < 60; i++) r.push(C.ask('s' + i, i < 30 ? i * 3600 : 20 * 86400 + i * 3600, { tp: 0 })); for (let i = 0; i < 30; i++) r.push(C.ask('u' + i, i * 3600, { e: ['claude'], tp: 1 })); C.base = r; C.mount('stars', C.stats(r)); }); await sleep(3000);
  const p = await page.evaluate(() => C.box(C.all('g.cl')[0].querySelector('circle.cluster'))); await page.mouse.move(p.cx, p.cy); await sleep(300);
  const foc = () => page.evaluate(() => ({ dim: C.$('svg.dv4-stars').classList.contains('focusing'), on: C.all('g.cl.on').length })); assert.deepEqual(await foc(), { dim: true, on: 1 });
  await page.evaluate(() => C.view.update(C.stats(C.base))); await sleep(2200); const a = await foc(); assert.ok(!a.dim || a.on === 1, JSON.stringify(a)); await page.mouse.move(5, 5);
});
test('星图 · B1 D9 选 7 天后，看不见的点不再挡住旁边的点', async (page) => {
  const r = await page.evaluate(async () => { const rec = []; let k = 0; for (let t = 0; t < 40; t++) for (let i = 0; i < 20; i++) rec.push(C.ask('s' + k++, i % 2 ? i * 3600 : 25 * 86400 + i * 3600, { e: [['codex', 'claude'][i % 2]], p: t % 6, tp: t, sec: 30 + i * 10 }));
    C.mount('stars', C.stats(rec, { projects: Array.from({ length: 6 }, (_, i) => ({ key: 'Claude Code|' + i, app: 'Claude Code', title: '窗口' + i })), topics: Array.from({ length: 40 }, (_, i) => ({ key: 't' + i, name: '话题' + i, n: 20 })) })); await C.wait(3000); C.$('#tools [data-r="7"]').click(); await C.wait(1500);
    const svg = C.$('svg.dv4-stars'), out = { hidden: C.all('circle.d.off').length, miss: 0 }; for (const c of C.all('circle.d:not(.off)')) { const b = C.box(c); for (let a = 0; a < 8; a++) { svg.dispatchEvent(new PointerEvent('pointermove', { clientX: b.cx + Math.cos(a * Math.PI / 4) * (b.w / 2 + 3), clientY: b.cy + Math.sin(a * Math.PI / 4) * (b.w / 2 + 3), bubbles: true })); if (!C.$('.dv4-hi circle')) { out.miss++; break; } } } return out; });
  assert.ok(r.hidden > 100, '选了 7 天，25 天前的点应当藏起来'); assert.equal(r.miss, 0, `${r.miss} 个看得见的点，点外 3 像素处点不中`);
});
test('作息环 · B1 D10 换主题重画，不会一次多出一个提示框', async (page) => {
  const n = await page.evaluate(async () => { C.clear(); const el = document.createElement('div'); document.body.append(el); const st = C.stats([C.ask('a', 60)]); el.innerHTML = DataViews.overviewHTML(st); DataViews.overviewMount(el, st); await C.wait(300); const out = [el.querySelectorAll('.ov4-clock .dv-tip').length]; for (let i = 0; i < 6; i++) { DataViews.setTheme(i % 2 ? 'light' : 'dark'); await C.wait(60); } out.push(el.querySelectorAll('.ov4-clock .dv-tip').length); DataViews.setTheme('obsidian'); return out; });
  assert.equal(n[1], n[0]);
});
test('旅程图 · D34 分歧是中性的「≠」，红色只留给出错', async (page) => {
  const r = await page.evaluate(() => { C.clear(); const rec = { i: 'j', k: 'debate', t: C.ts(C.sec() - 900), s: 'done', e: ['codex', 'claude'], m: 'antigravity', p: 0, rp: 1, al: [[900, 800], [700, 600]], ds: [[null, null], [1, 0]], ml: 1200, ms: '1111011', sec: 300 }; const st = C.stats([rec]), el = document.createElement('div'); document.body.append(el); el.innerHTML = DataViews.journeyHTML(rec, st, []);
    const probe = document.createElement('i'); document.body.append(probe); const rgb = (v) => { probe.style.color = `var(${v})`; return getComputedStyle(probe).color; }, bad = rgb('--bad'), ok = rgb('--ok'), used = [...el.querySelectorAll('.ds0,.ds1,.ds2,.jr-dis,.jr-dis *')].flatMap((e) => { const c = getComputedStyle(e); return [c.color, c.backgroundColor]; }); return { cols: el.textContent, bad: used.includes(bad), ok: used.includes(ok), n: used.length }; });
  assert.ok(r.n > 4); assert.deepEqual([r.bad, r.ok], [false, false]); assert.match(r.cols, /质询 1/); assert.doesNotMatch(r.cols, /交叉质询/);
});
test('旅程图 · 谁都没标事实、推断和分歧时，不留空的「证据构成」和一排破折号；有一位标了就画那一位', async (page) => {
  const r = await page.evaluate(() => { C.clear(); const st = C.stats([]), one = (more) => { const e = document.createElement('div'); e.innerHTML = DataViews.journeyHTML({ i: 'j', k: 'debate', t: C.ts(C.sec() - 900), s: 'done', e: ['codex', 'claude'], m: 'antigravity', p: 0, rp: 1, al: [[900, 800], [700, 600]], ml: 1200, sec: 300, ...more }, st, []); return [/证据构成/.test(e.textContent), [...e.querySelectorAll('.jr-evrow')].map((x) => x.textContent), e.querySelectorAll('.jr-dis').length]; };
    return [one({ evp: [[0, 0, 0, 0], [0, 0, 0, 0]], evm: [0, 0, 0, 0], ds: [[null, null], [null, null]] }), one({}), one({ evp: [[0, 0, 0, 0], [3, 1, 0, 0]], evm: null, ds: [[null, null], [1, null]] })]; });
  assert.deepEqual(r, [[false, [], 0], [false, [], 0], [true, ['Claude'], 2]]);
});
test('旅程图 · B1 F1 韩文里几方写「명」，不和字数的「자」混在一起', async (page) => {
  const said = await page.evaluate(() => { C.clear(); const st = C.stats([]), txt = (h) => { const e = document.createElement('div'); e.innerHTML = h; return [e.querySelector('.jr-head').textContent, ...[...e.querySelectorAll('.jr-dis')].map((x) => x.textContent)].join(' | '); };
    const one = (ds) => txt(DataViews.journeyHTML({ i: 'j', k: 'debate', t: C.ts(C.sec() - 900), s: 'done', e: ['codex', 'claude', 'antigravity'], m: 'codex', p: 0, rp: 1, al: [[900, 800, 700], [700, 600, 500]], ds: [[null, null, null], ds], ml: 1200, sec: 300 }, st, []));
    I18N.set('ko'); const r = [one([1, 0, 2]), one([0, 0, 2])]; I18N.set('zh'); return r; });
  for (const x of said) { assert.match(x, /질의 1회 · 3명/); assert.match(x, /3명 중 \d명/); assert.match(x, /1명은 다른 입장/); assert.doesNotMatch(x, /\d자/); }
});

(async () => {
  await new Promise((r) => server.listen(0, '127.0.0.1', r)); const base = `http://127.0.0.1:${server.address().port}/`;
  const browser = await chromium.launch({ channel: 'chrome', headless: true }); let bad = 0, n = 0;
  for (const [name, fn] of cases) {
    if (only && !name.includes(only)) continue;
    n++; const ctx = await browser.newContext({ viewport: { width: 1600, height: 820 } }), page = await ctx.newPage(), errs = [];
    await ctx.addInitScript(() => { try { localStorage.setItem('council.theme4', 'obsidian'); localStorage.setItem('council.lang', 'zh'); } catch {} }); page.on('pageerror', (e) => errs.push(e.message));
    try { await page.goto(base); await page.evaluate(lib); await fn(page); assert.deepEqual(errs, [], '页面报错'); console.log('ok   ' + name); } catch (e) { bad++; console.log('FAIL ' + name + '\n     ' + String(e.message || e).split('\n').slice(0, 14).join('\n     ')); await shot(page, 'FAIL-' + n).catch(() => {}); }
    await ctx.close();
  }
  await browser.close(); server.close(); console.log(bad ? `${bad} 项失败，共 ${n} 项` : `${n}/${n} 通过`); process.exit(bad ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
