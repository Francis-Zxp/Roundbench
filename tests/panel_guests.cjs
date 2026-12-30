// v4.11.1 节奏轨道的「进行中」动效、Muse 在轨道和小屋里的显示。
//   node tests/panel_guests.cjs [--shots <目录>]    Playwright 的 Chrome（无头），服务和数据都在临时目录里，/api/live 和面板数据用 page.route 桩住，不碰正式版。
//   找不到 Playwright 时跳过；PLAYWRIGHT_PATH 可指定它的位置。
const fs = require('fs');
const os = require('os');
const path = require('path');
const assert = require('assert/strict');
const { spawn } = require('child_process');

let chromium;
try {
  ({ chromium } = require(process.env.PLAYWRIGHT_PATH || 'playwright'));
} catch {
  console.log('SKIP 没找到 Playwright（可用 PLAYWRIGHT_PATH 指定）');
  return;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// 找元素和读它要在同一步里：轨道随时会重画，page.$eval 分两步，读到的可能已经被换掉
const one = (page, sel, fn) => page.evaluate(`(${fn})(document.querySelector(${JSON.stringify(sel)}))`);
const root = path.resolve(__dirname, '..');
const shotsAt = process.argv.includes('--shots') ? path.resolve(process.argv[process.argv.indexOf('--shots') + 1]) : '';
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'council-guests-'));
let server, browser;
const cleanup = () => { try { if (server && server.exitCode === null) server.kill(); } catch {} try { fs.rmSync(tmp, { recursive: true, force: true }); } catch {} };
process.on('exit', cleanup);

async function startPreview() {
  const home = path.join(tmp, 'home');
  fs.cpSync(path.join(__dirname, 'fixtures', 'panel-v4'), home, { recursive: true });
  server = spawn('python', ['-B', '-X', 'utf8', path.join(home, 'serve.py'), 'gallery'], {
    cwd: root, windowsHide: true, stdio: 'ignore',
    env: { ...process.env, COUNCIL_PREVIEW_PORT: '0', COUNCIL_LIVE_HOME: home, COUNCIL_PREVIEW_WEATHER: 'clear', COUNCIL_PREVIEW_AGENTS: 'claude,codex,antigravity' },
  });
  const file = path.join(home, 'port');
  for (let i = 0; i < 300; i++) {
    if (server.exitCode !== null) throw Error('预览服务提前退出 ' + server.exitCode);
    if (fs.existsSync(file) && /^\d+$/.test(fs.readFileSync(file, 'utf8').trim())) return 'http://127.0.0.1:' + fs.readFileSync(file, 'utf8').trim();
    await sleep(100);
  }
  throw Error('预览服务没有就绪');
}

/* 虚构的一场辩论：甲 Claude、乙 Codex，主持 Antigravity。stage：opening / cross / summary / done / interrupted / gone */
const S = { stage: 'cross', said: [], kind: 'debate', guests: [] };
const fmt = (d) => { const p = (n) => String(n).padStart(2, '0'); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`; };
function build() {
  const now = Date.now() / 1000, id = S.kind === 'ask' ? '20261225-100100-问-演示' : '20261225-100000-辩-演示', ev = [];
  const add = (k, f, t, dt) => ev.push({ id: `${id}:${ev.length + 1}`, t: now - dt, k, from: f, to: t });
  // v4.12：面板和轨道只认后端算好的 now，不再从流水和文字里推断
  const seat = (k, who, state, dt) => ({ seat: k, id: who, role: k === 'mod' ? 'mod' : k === 'ask' ? 'ask' : 'seat', state, since: now - dt, seen: now - 1 });
  if (S.kind === 'ask') {
    add('ask', 'codex', 'claude', 50);
    return { id, ev, row: { id, kind: 'ask', source: 'Codex', started: fmt(new Date(Date.now() - 50000)), project: 'Codex|遮阳实验', asker: 'codex', title: '复测采用哪个高度？', engines: ['claude'], labels: ['Claude · claude-fixture · high'], state: S.stage === 'done' ? 'done' : 'running', progress: '', updated: fmt(new Date()), finished: null, flow: ev, rounds: null, now: { v: 1, state: 'running', phase: 'ask', round: 0, rounds: 0, began: now - 50, since: now - 50, seen: now - 1, seats: [seat('answer', 'claude', 'write', 50), seat('ask', 'codex', 'wait', 50)] } } };
  }
  let detail = { stage: 'round', round: 0, done: 0, total: 2 };
  add('ask', 'user', 'antigravity', 120); add('assign', 'antigravity', 'claude', 100); add('assign', 'antigravity', 'codex', 100);
  if (S.stage === 'opening') { for (const e of S.said) add('statement', e, 'antigravity', 30); detail.done = S.said.length; }
  else {
    add('statement', 'claude', 'antigravity', 80); add('statement', 'codex', 'antigravity', 70);
    add('assign', 'antigravity', 'claude', 60); add('assign', 'antigravity', 'codex', 60);
    if (S.stage === 'cross' || S.stage === 'interrupted') { for (const e of S.said) add('statement', e, 'antigravity', 25); detail = { stage: 'round', round: 1, done: S.said.length, total: 2 }; }
    else { add('statement', 'claude', 'antigravity', 40); add('statement', 'codex', 'antigravity', 30); detail = { stage: 'summary' }; }
  }
  const row = { id, kind: 'debate', source: 'Codex', started: fmt(new Date(Date.now() - 120000)), origin: { app: 'Codex', id: '遮阳实验', title: '遮阳实验', v: 2 }, project: 'Codex|遮阳实验', asker: 'codex',
    title: '南窗与工作面照度复测', engines: ['claude', 'codex'], labels: ['Claude · claude-fixture · high（订阅）', 'Codex · codex-fixture · high'], moderator: 'Antigravity · antigravity-fixture · high', moderator_engine: 'antigravity',
    rounds: 1, files: 0, state: 'running', progress: '', progress_detail: detail, updated: fmt(new Date()), finished: null, flow: ev };
  const sum = S.stage === 'summary', open = S.stage === 'opening', one = (k, who) => seat(k, who, S.stage === 'done' ? 'done' : sum ? 'wait' : S.said.includes(who) ? 'done' : 'write', open ? 100 : 60);
  row.now = { v: 1, state: ['done', 'interrupted'].includes(S.stage) ? S.stage : 'running', phase: S.stage === 'done' ? null : sum ? 'summary' : open ? 'open' : 'cross', round: open ? 0 : 1, rounds: 1, began: now - 120, since: now - (sum ? 25 : open ? 100 : 60), seen: now - 1,
    seats: [one('a', 'claude'), one('b', 'codex'), seat('mod', 'antigravity', S.stage === 'done' ? 'done' : sum ? 'write' : 'wait', 25)] };
  if (S.stage === 'interrupted') Object.assign(row, { stale: true, stale_reason: 'exited' });
  if (S.stage === 'done') Object.assign(row, { state: 'done', finished: fmt(new Date()) });
  return { id, ev, row };
}
async function wire(page) {
  await page.route(/(面板数据|%E9%9D%A2%E6%9D%BF%E6%95%B0%E6%8D%AE)\.js/i, async (route) => {
    let t; try { t = await (await route.fetch()).text(); } catch { return route.abort().catch(() => {}); }   // 用例结束、页面正在关：不算失败
    const d = JSON.parse(t.replace(/^window\.COUNCIL_DATA = /, '').replace(/;\s*$/, ''));
    d.jobs = d.jobs.filter((j) => j.state !== 'running');
    if (S.stage !== 'gone') d.jobs.unshift(build().row);
    d.guests = S.guests; d.returns = S.returns || [];
    await route.fulfill({ contentType: 'text/javascript; charset=utf-8', body: 'window.COUNCIL_DATA = ' + JSON.stringify(d) + ';\n' });
  });
  await page.route('**/api/live', async (route) => {
    const { row, ev, id } = build(), now = Date.now() / 1000;
    const jobs = ['done', 'gone', 'interrupted'].includes(S.stage) ? {} : { [id]: { v: 1, id, t: now, seats: row.kind === 'ask' ? { ask: 'codex', a: 'claude' } : { a: 'claude', b: 'codex', mod: 'antigravity' }, act: {}, flow: ev, now: row.now } };
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ t: now, jobs, guests: S.guests }) });
  });
}
async function open(base, { theme = 'light', lang = 'zh', mode = 'rhythm', reduce = false, w = 1440, h = 900 } = {}) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, reducedMotion: reduce ? 'reduce' : 'no-preference' });
  await ctx.addInitScript(([t, l, m]) => { try { localStorage.setItem('council.theme4', t); localStorage.setItem('council.lang', l); localStorage.setItem('council.studioMode', m); } catch {} }, [theme, lang, mode]);
  const page = await ctx.newPage(); page.errs = [];
  page.on('pageerror', (e) => page.errs.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) page.errs.push(m.text()); });
  await wire(page);
  await page.goto(base + '/面板.html#studio=1');
  await page.waitForFunction(() => typeof M !== 'undefined' && M, null, { timeout: 15000 });
  if (mode === 'rhythm') {
    await page.evaluate(() => { try { ss.set('studioMode', 'rhythm'); } catch {} });
    await page.waitForTimeout(400);
    await page.evaluate(() => document.querySelector('[data-act="studio-mode"][data-mode="rhythm"]')?.click());
    await page.waitForSelector('#rhHost svg .rh-note', { timeout: 20000 });
  }
  else await page.waitForSelector('#hallHost canvas', { timeout: 30000 });
  return { page, ctx };
}
const shot = async (page, name) => { if (shotsAt) { fs.mkdirSync(shotsAt, { recursive: true }); await page.screenshot({ path: path.join(shotsAt, name + '.png') }); } };
/* 轨道上三种状态的数量：进行中（带缺口、会呼吸的圈）、已完成（.rh-done）、没开始（.rh-todo），和正在动的动画数 */
const tally = (page) => page.evaluate(() => {
  const q = (s) => document.querySelectorAll('#rhHost ' + s).length;
  const moving = [...document.querySelectorAll('#rhHost .rh-run-flow, #rhHost .rh-mk .ns-beat')].filter((e) => getComputedStyle(e).animationName !== 'none').length;
  return { run: q('.rh-note.rh-run'), segs: q('.rh-run-flow'), done: q('.rh-note.rh-done'), todo: q('.rh-todo'), moving, col: [...document.querySelectorAll('#rhHost .rh-col')].map((c) => (c.getAttribute('class').match(/rh-col-(\w+)/) || [])[1] || '') };
});
const settle = (ms = 4500) => sleep(ms);   // 面板数据 2 秒一刷、轨道 1 秒一查

const cases = [];
const test = (name, fn) => cases.push([name, fn]);

test('进行中的阶段和已完成、没开始的分得开：开场两人都在答', async (base) => {
  Object.assign(S, { kind: 'debate', stage: 'opening', said: [], guests: [] });
  const { page, ctx } = await open(base); await settle();
  const t = await tally(page);
  assert.equal(t.run, 2, '两位都在答，两条线都要动');
  assert.equal(t.segs, 2);
  assert.ok(t.moving >= 4, '有动画在跑：' + JSON.stringify(t));
  assert.ok(t.todo >= 3, '后面的阶段是占位');
  assert.deepEqual(t.col.slice(0, 3), ['run', 'todo', 'todo']);
  await shot(page, 'opening-light');
  assert.deepEqual(page.errs, []);
  await ctx.close();
});

test('质询：答完的那条立即变静止，另一条还在动；总结只有主持人在动', async (base) => {
  Object.assign(S, { kind: 'debate', stage: 'cross', said: ['claude'], guests: [] });
  const { page, ctx } = await open(base); await settle();
  let t = await tally(page);
  assert.equal(t.run, 1, JSON.stringify(t));
  assert.equal(t.segs, 1);
  assert.deepEqual(t.col.slice(0, 3), ['done', 'run', 'todo']);
  await shot(page, 'cross-light');
  S.said = ['claude', 'codex']; await settle(5500);
  t = await tally(page);
  assert.equal(t.run, 0, '两人都答完了：没有人在动 ' + JSON.stringify(t));
  S.stage = 'summary'; await settle(5500);
  t = await tally(page);
  assert.equal(t.run, 1);
  assert.deepEqual(t.col.slice(0, 3), ['done', 'done', 'run']);
  assert.equal(await one(page, '#rhHost .rh-note.rh-run', (n) => n.dataset.key), '2:2', '在动的是主持人的总结格');
  await shot(page, 'summary-light');
  await ctx.close();
});

test('结束、中断后立刻停下，中断显示成中断；单问也一样', async (base) => {
  Object.assign(S, { kind: 'debate', stage: 'cross', said: ['claude'], guests: [] });
  let { page, ctx } = await open(base); await settle(3000);
  S.stage = 'interrupted'; await settle(6000);
  let t = await tally(page);
  assert.equal(t.run, 0, '中断后不能再转 ' + JSON.stringify(t)); assert.equal(t.segs, 0); assert.equal(t.moving, 0);
  assert.ok(await page.$('#rhHost .rh-fail'), '中断落成一个中断节点');
  assert.equal(await one(page, '#rhHost .rh-fail', (n) => n.dataset.key), '1:1', '中断落在还没答完的乙（Codex）那一格，不是已经答完的甲');
  await shot(page, 'interrupted-light');
  await ctx.close();
  Object.assign(S, { kind: 'ask', stage: 'running' });
  ({ page, ctx } = await open(base)); await settle(3000);
  t = await tally(page); assert.equal(t.run, 1); assert.equal(t.segs, 1);
  await shot(page, 'ask-running-light');
  S.stage = 'gone'; await settle(5500);
  t = await tally(page); assert.equal(t.run, 0); assert.equal(t.moving, 0);
  await ctx.close();
});

test('系统开了「减少动态效果」：不动，但仍分得清（虚圈、空心点、虚线）', async (base) => {
  Object.assign(S, { kind: 'debate', stage: 'cross', said: ['claude'], guests: [] });
  const { page, ctx } = await open(base, { reduce: true }); await settle();
  const t = await tally(page);
  assert.equal(t.run, 1); assert.equal(t.moving, 0, '一个动画都不能跑');
  const st = await page.evaluate(() => ({ ring: getComputedStyle(document.querySelector('#rhHost .rh-mk .ns-ring')).strokeDasharray, flow: getComputedStyle(document.querySelector('#rhHost .rh-run-flow path')).strokeDasharray,
    core: getComputedStyle(document.querySelector('#rhHost .rh-mk .ns-core')).fill }));
  assert.notEqual(st.ring, 'none'); assert.notEqual(st.flow, 'none');
  await shot(page, 'reduced-light');
  await ctx.close();
});

test('切到后台标签页时动画暂停，回来继续', async (base) => {
  Object.assign(S, { kind: 'debate', stage: 'cross', said: ['claude'], guests: [] });
  const { page, ctx } = await open(base); await settle(3000);
  await page.evaluate(() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => true }); document.dispatchEvent(new Event('visibilitychange')); });
  assert.equal(await one(page, '#rhHost', (h) => h.classList.contains('rh-paused')), true);
  assert.equal(await one(page, '#rhHost .rh-run-flow', (e) => getComputedStyle(e).animationPlayState), 'paused');
  await page.evaluate(() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => false }); document.dispatchEvent(new Event('visibilitychange')); });
  assert.equal(await one(page, '#rhHost .rh-run-flow', (e) => getComputedStyle(e).animationPlayState), 'running');
  await ctx.close();
});

test('四个主题、中英韩：进行中的轨道都画得出来', async (base) => {
  Object.assign(S, { kind: 'debate', stage: 'cross', said: ['claude'], guests: [] });
  for (const [theme, lang] of [['light', 'zh'], ['dark', 'en'], ['glass', 'ko'], ['obsidian', 'zh']]) {
    const { page, ctx } = await open(base, { theme, lang }); await settle(3500);
    const t = await tally(page); assert.equal(t.run, 1, theme);
    assert.match(await one(page, '#rhHost .rh-note.rh-run .rh-lab', (e) => e.textContent), new RegExp('^\\d+:\\d\\d ' + (await page.evaluate((l) => NowState.word('seat.write', l), lang)) + '$'));
    await shot(page, `cross-${theme}-${lang}`);
    assert.deepEqual(page.errs, [], theme);
    await ctx.close();
  }
});

const guest = (o = {}) => ({ id: 'muse', state: 'out', topic: '阅览区采光复测', job: 'topic-x', since: Math.floor(Date.now() / 1000) - 60, handoff: 'h1', from: 'claude', ...o });
test('Muse 在轨道里有自己的线（梅紫色、头像），已交出时不动，正在写回时才动，带回后静止', async (base) => {
  Object.assign(S, { kind: 'debate', stage: 'gone', said: [], guests: [guest()] });
  const { page, ctx } = await open(base); await settle(3500);
  let t = await tally(page); assert.equal(t.run, 0); assert.equal(t.moving, 0); assert.equal(await one(page, '#rhHost .rh-note[data-key="1:1"]', (n) => n.dataset.st), 'out');
  S.guests = [guest({ state: 'writing', seen: Math.floor(Date.now() / 1000) })]; await settle(3500);
  t = await tally(page); assert.equal(t.run, 1); assert.equal(t.segs, 1);
  const lane = await page.evaluate(() => ({ img: [...document.querySelectorAll('#rhHost .rh-lanes image')].map((i) => i.getAttribute('href')), name: [...document.querySelectorAll('#rhHost .rh-lanes .rh-name')].map((n) => n.textContent) }));
  assert.ok(lane.img.some((s) => /muse\.svg$/.test(s)), '有 Muse 的头像 ' + JSON.stringify(lane));
  assert.ok(lane.name.includes('Muse'));
  const color = await one(page, '#rhHost .rh-note.rh-run', (g) => getComputedStyle(g).getPropertyValue('--member').trim());
  assert.match(color, /^#8f3470$/i, '亮色主题下是梅紫色');
  await shot(page, 'muse-working-light');
  S.guests = []; S.returns = [{ id: 'ret-h1', topic: '阅览区采光复测', from: 'muse', to: 'claude', t: Date.now() / 1000 }]; await settle(5500);
  t = await tally(page); assert.equal(t.run, 0); assert.equal(t.moving, 0); assert.equal(await one(page, '#rhHost .rh-note[data-key="2:0"]', (n) => n.classList.contains('rh-done')), true, '带回落在交出方那一行');
  S.returns = [];
  await shot(page, 'muse-returned-light');
  assert.deepEqual(page.errs, []);
  await ctx.close();
});

test('小屋：guests 里有 Muse 就加进小屋，收回后离场；没有时座位不变', async (base) => {
  Object.assign(S, { kind: 'debate', stage: 'gone', said: [], guests: [] });
  const { page, ctx } = await open(base, { mode: 'room' }); await settle(5000);
  const ids = () => page.evaluate(() => HALL.debugState().map((x) => x.id));
  assert.deepEqual(await ids(), ['claude', 'codex', 'antigravity'], 'Muse 不在时和以前一模一样');
  S.guests = [guest({ since: Math.floor(Date.now() / 1000) - 5 })];
  await page.waitForFunction(() => HALL.debugState().some((x) => x.id === 'muse'), null, { timeout: 15000 });
  await sleep(1500);
  assert.deepEqual(await ids(), ['claude', 'codex', 'antigravity', 'muse']);
  const spec = await page.evaluate(() => ({ tag: [...document.querySelectorAll('#hallHost .hall3d-tag')].map((x) => x.textContent) }));
  assert.ok(spec.tag.some((x) => /Muse/.test(x)), '交出方的头顶写着等 Muse：' + JSON.stringify(spec));
  await shot(page, 'room-muse-working');
  S.guests = []; S.returns = [{ id: 'ret-h1', topic: '阅览区采光复测', from: 'muse', to: 'claude', t: Date.now() / 1000 }];   // 名单里没了不等于带回，returns 里有才是
  await page.waitForFunction(() => liveGuests().some((g) => g.state === 'returned'), null, { timeout: 15000 });
  await sleep(1500);
  assert.ok((await ids()).includes('muse'), '带回的 5 秒里 Muse 还在');
  await shot(page, 'room-muse-return');
  await page.waitForFunction(() => !HALL.debugState().some((x) => x.id === 'muse'), null, { timeout: 15000 });
  S.returns = [];
  assert.deepEqual(await ids(), ['claude', 'codex', 'antigravity'], '收回后离场');
  assert.deepEqual(page.errs, []);
  await ctx.close();
});

/* 图表：面板统计里的 handoffs 画进流向、星图、时间线（按成员的总览日历），会话数不算它；没有 handoffs 时一个 Muse 都没有 */
async function chartsPage(base, withMuse) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await ctx.addInitScript(() => { try { localStorage.setItem('council.theme4', 'light'); localStorage.setItem('council.lang', 'zh'); } catch {} });
  const page = await ctx.newPage(); page.errs = [];
  page.on('pageerror', (e) => page.errs.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) page.errs.push(m.text()); });
  if (withMuse) await page.route(/(面板统计|%E9%9D%A2%E6%9D%BF%E7%BB%9F%E8%AE%A1)\.js/i, async (route) => {
    const res = await route.fetch(); const d = JSON.parse((await res.text()).replace(/^window\.COUNCIL_STATS = /, '').replace(/;\s*$/, ''));
    const now = Math.floor(Date.now() / 1000), k = d.topics[0].key;
    d.handoffs = [{ i: `topic-${k}:1`, k, n: d.topics[0].name, f: 'claude', s: now - 3 * 86400, r: now - 3 * 86400 + 600 }, { i: 'topic-solo:1', k: 'solo', n: '独立交接话题', f: 'user', s: now - 7200, r: null },
      { i: `topic-${k}:5`, k, n: d.topics[0].name, f: 'codex', s: now - 300, r: null }];
    await route.fulfill({ contentType: 'text/javascript; charset=utf-8', body: 'window.COUNCIL_STATS = ' + JSON.stringify(d) + ';\n' });
  });
  await page.goto(base + '/面板.html'); await page.waitForFunction(() => typeof M !== 'undefined' && M, null, { timeout: 15000 });
  return { page, ctx };
}
const goView = async (page, v) => { await page.evaluate((k) => document.querySelector(`#views [data-view="${k}"]`).click(), v); await sleep(5000); };
test('图表：Muse 的交接出现在流向、星图、时间线、总览日历里，会话数不变', async (base) => {
  const none = await chartsPage(base, false);
  await goView(none.page, 'flow');
  const sessions = await none.page.evaluate(() => document.querySelector('#insp').innerText.match(/(\d+)\s*次会商/)[1]);
  assert.ok(!/Muse/.test(await none.page.evaluate(() => document.querySelector('#insp').innerText)), '没用过 Muse：流向里一个 Muse 都没有');
  await goView(none.page, 'timeline'); assert.equal(await none.page.$$eval('#pane .ho-run, #pane .ho-none', (x) => x.length), 0);
  await none.ctx.close();
  const { page, ctx } = await chartsPage(base, true);
  await goView(page, 'flow');
  assert.match(await page.evaluate(() => document.querySelector('#insp').innerText), /Muse\s*3/);
  assert.equal(await page.evaluate(() => document.querySelector('#insp').innerText.match(/(\d+)\s*次会商/)[1]), sessions, '流向的会商数不算交接');
  assert.ok(await page.evaluate(() => /Muse/.test(document.querySelector('#pane').innerText)), '流向里有 Muse 节点');
  assert.ok(await page.evaluate(() => /未带回/.test(document.querySelector('#pane').innerText)), '超过一小时没带回写未带回');
  await shot(page, 'chart-flow-muse');
  await goView(page, 'timeline');
  assert.equal(await page.$$eval('#pane .ho-run', (x) => x.length), 1, '等待中的交接是进行中的样式');
  assert.equal(await page.$$eval('#pane .ho-none', (x) => x.length), 1, '超过一小时没带回的不当作进行中');
  await shot(page, 'chart-timeline-muse');
  await goView(page, 'stars');
  assert.match(await page.evaluate(() => document.querySelector('#pane').innerText), /Muse/);
  await shot(page, 'chart-stars-muse');
  await goView(page, 'home'); await page.click('[data-ov="stats"]'); await page.waitForSelector('.ov4-n em');
  await page.click('[data-ov="stats"]'); await page.waitForSelector('.ov4-n em');   // 统计在总览的另一页
  assert.equal(await page.evaluate(() => document.querySelector('.ov4-n em').dataset.n), sessions, '总览的会商数不算交接');
  await page.click('[data-isomode="who"]'); await sleep(3500);
  await page.evaluate(() => document.querySelector('.ov4-cal').scrollIntoView());
  await sleep(800);
  await shot(page, 'chart-overview-who-muse');
  assert.deepEqual(page.errs, []);
  await ctx.close();
});

(async () => {
  const base = await startPreview();
  browser = await chromium.launch({ channel: 'chrome', headless: true, args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  let failed = 0;
  for (const [name, fn] of cases) {
    if (process.env.ONLY && !name.includes(process.env.ONLY)) continue;
    try { await fn(base); console.log('ok   ' + name); } catch (e) { failed++; console.log('FAIL ' + name + '\n     ' + String(e.stack || e).split('\n').slice(0, 16).join('\n     ')); }
  }
  await browser.close(); cleanup();
  console.log(failed ? `${failed} 项失败` : `${cases.length}/${cases.length} 通过`);
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); cleanup(); process.exit(1); });
