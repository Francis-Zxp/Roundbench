// v4.12 面板里的操作和页面结构：开一场、停止、到此收尾、接着跑、换一位、再查一次、总览、结论页、额度卡、空白页、键盘、手机页头。
//   node tests/panel_flow.cjs [--only 关键字] [--shots <目录>]
//   无头 Chrome + 只读预览（临时目录、随机端口），后端接口全部用 page.route 打桩：不调用真的引擎，不写任何数据，不碰正式版。
//   状态用 tests/fixtures/now/states.json（后端 job_now() 真的写出来的样子）；NOW_STATES 可以指别的位置。找不到 Playwright 时跳过。
const fs = require('fs'), os = require('os'), path = require('path'), assert = require('assert/strict');
const { spawn } = require('child_process');
let chromium;
try { ({ chromium } = require(process.env.PLAYWRIGHT_PATH || 'playwright')); } catch { console.log('SKIP 没找到 Playwright（可用 PLAYWRIGHT_PATH 指定）'); return; }
const FX = JSON.parse(fs.readFileSync(process.env.NOW_STATES || path.join(__dirname, 'fixtures', 'now', 'states.json'), 'utf8'));
const arg = (n) => process.argv.includes(n) ? process.argv[process.argv.indexOf(n) + 1] : '';
const only = arg('--only'), shotsAt = arg('--shots') && path.resolve(arg('--shots'));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms)), root = path.resolve(__dirname, '..');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'council-flow-')), kids = [];
let browser;
const cleanup = () => { for (const k of kids) try { if (k.exitCode === null) k.kill(); } catch {} try { fs.rmSync(tmp, { recursive: true, force: true }); } catch {} };
process.on('exit', cleanup);

async function preview(scenario) {
  const home = path.join(tmp, scenario); fs.cpSync(path.join(__dirname, 'fixtures', 'panel-v4'), home, { recursive: true });
  const p = spawn('python', ['-B', '-X', 'utf8', path.join(home, 'serve.py'), scenario], { cwd: root, windowsHide: true, stdio: 'ignore',
    env: { ...process.env, COUNCIL_PREVIEW_PORT: '0', COUNCIL_LIVE_HOME: home, COUNCIL_PREVIEW_WEATHER: 'clear', COUNCIL_PREVIEW_AGENTS: 'claude,codex,antigravity' } });
  kids.push(p); const f = path.join(home, 'port');
  for (let i = 0; i < 300; i++) {
    if (p.exitCode !== null) throw Error('预览服务提前退出 ' + p.exitCode);
    if (fs.existsSync(f) && /^\d+$/.test(fs.readFileSync(f, 'utf8').trim())) return 'http://127.0.0.1:' + fs.readFileSync(f, 'utf8').trim();
    await sleep(100);
  }
  throw Error('预览服务没有就绪');
}

/* ---------- 把示例状态平移到现在 ---------- */
const p2 = (n) => String(n).padStart(2, '0'), stamp = (ms) => { const d = new Date(ms); return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`; };
const shift = (x, dt) => typeof x === 'number' ? (x > 1.7e9 && x < 1.9e9 ? x + dt : x) : typeof x === 'string' ? (/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(x) ? stamp(new Date(x.replace(' ', 'T')).getTime() + dt * 1000) : x)
  : Array.isArray(x) ? x.map((y) => shift(y, dt)) : x && typeof x === 'object' ? Object.fromEntries(Object.entries(x).map(([k, v]) => [k, shift(v, dt)])) : x;
const quota = (used5, used7, { r5 = 8640, r7 = 276480, src = 'live' } = {}) => { const t = Date.now() / 1000, row = (k, used, reset, len) => ({ k, used, at: t - 60, reset: t + reset, stale_at: t + 9000, gone_at: t + reset, src, name: '', len }); return [row('five_hour', used5, r5, 18000), row('weekly', used7, r7, 604800)]; };
const okQuota = () => ({ claude: quota(32, 41), codex: quota(30, 40, { src: 'codex' }), antigravity: quota(18, 22, { src: 'antigravity' }) });
const SUMMARY = `# 会商结论

- 问题：南窗用哪一种？
- 完整记录：transcript.md

一、结论摘要
先装外遮阳百叶。甲方更省电。

二、双方共识
- 直射光要挡在玻璃外面。

三、仍存分歧
1. 得热和视野谁优先
   - 甲的最强论点：夏季午后得热最低。
   - 乙的最强论点：读者愿意坐在能看到外面的位置。
   - 什么证据可以裁决：同一房间各用两周。

四、需要人工核实的事实与文献
- “降三成”来自厂家资料。

五、建议的下一步
1. 装一组样品。
`;
const parseVar = (t) => JSON.parse(t.slice(t.indexOf('=') + 1).trim().replace(/;\s*$/, ''));
const json = (route, o, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(o) }).catch(() => {});

async function open(base, o = {}) {
  const { state, w = 1600, h = 1000, theme = 'obsidian', lang = 'zh', phone = false, data, reply = {}, cost, down } = o;
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, isMobile: phone, hasTouch: phone, reducedMotion: o.calm ? 'reduce' : 'no-preference', permissions: ['clipboard-read', 'clipboard-write'] });
  await ctx.addInitScript(([t, l]) => {
    try { localStorage.setItem('council.theme4', t); localStorage.setItem('council.lang', l); } catch {}
    window.left = []; navigation.addEventListener('navigate', (e) => { if (!/^(https?|about|blob|data):/.test(e.destination.url)) { left.push(e.destination.url); e.preventDefault(); } });   // 打开别的程序的链接：记下地址，不真的打开
  }, [theme, lang]);
  const page = await ctx.newPage(), log = [], errs = [], S = state && FX.states[state], s = S ? shift(S, Date.now() / 1000 - FX.t) : { jobs: [], guests: [], returns: [], live: { t: 0, jobs: {} } };
  const world = { page, ctx, log, errs, jobs: s.jobs, down: !!down };
  page.on('pageerror', (e) => errs.push(e.message)); page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) errs.push(m.text()); });
  if (cost) for (const j of s.jobs) j.cost = cost;
  const patch = (re, name, fn) => page.route(re, async (route) => {
    if (world.down) return route.abort().catch(() => {});
    let t; try { t = await (await route.fetch()).text(); } catch { return route.abort().catch(() => {}); }   // 读到一半页面关了
    const d = parseVar(t); fn(d); return route.fulfill({ contentType: 'text/javascript; charset=utf-8', headers: { 'X-Council-Data-Age': '1' }, body: `window.${name} = ${JSON.stringify(d)};\n` }).catch(() => {});
  });
  const mine = new Set(s.jobs.map((j) => j.id));
  await patch(/(面板数据|%E9%9D%A2%E6%9D%BF%E6%95%B0%E6%8D%AE)\.js/i, 'COUNCIL_DATA', (d) => { if (S) d.jobs = [...s.jobs, ...(d.jobs || []).filter((j) => !mine.has(j.id))]; d.guests = s.guests; d.returns = s.returns; d.quota_view = okQuota(); d.antigravity = s.antigravity || { running: true }; d.claude_logged_in = true; data?.(d); });
  await patch(/(面板索引|%E9%9D%A2%E6%9D%BF%E7%B4%A2%E5%BC%95)\.js/i, 'COUNCIL_INDEX', (x) => { if (S) x.records = [...s.jobs, ...(x.records || []).filter((j) => !mine.has(j.id))]; });
  await page.route('**/api/live', (r) => world.down ? r.abort().catch(() => {}) : json(r, S ? shift(S.live, Date.now() / 1000 - FX.t) : { t: Date.now() / 1000, jobs: {} }));
  await page.route(/view\.js(\?.*)?$/, (route) => {
    const id = decodeURIComponent(new URL(route.request().url()).pathname).match(/会商记录\/([^/]+)\/view\.js/)?.[1], j = s.jobs.find((x) => x.id === id);
    if (!j) return route.continue().catch(() => {});
    const v = { ...j, question: j.title, prompt: j.title, answer: j.kind === 'ask' && j.state === 'done' ? '取工作面 0.75 米。' : '', summary: j.kind === 'debate' && j.state === 'done' ? SUMMARY + '\n补充说明。'.repeat(o.long ? 400 : 0).replace(/。/g, '。\n') : '',
      transcript: j.kind === 'debate' ? '# 会商记录\n\n## 第 0 轮 · 独立作答\n' + j.engines.map((_, i) => `\n### ${'甲乙丙'[i]}（${j.labels[i]}）\n\n我主张方案${i + 1}。\n`).join('') : '' };
    return route.fulfill({ contentType: 'text/javascript; charset=utf-8', body: `(window.COUNCIL_VIEW = window.COUNCIL_VIEW || {})[${JSON.stringify(id)}] = ${JSON.stringify(v)};\n` }).catch(() => {});
  });
  const post = (name, def) => page.route('**/api/' + name, (route) => { let b = {}; try { b = route.request().postDataJSON() || {}; } catch {} if (route.request().method() === 'POST') log.push([name, b]); return (reply[name] || def)(route, b); });
  await post('options', (r) => json(r, OPTIONS));
  await post('settings', (r) => json(r, { ok: true })); await post('remote', (r) => json(r, { installed: true, running: true, enabled: false }));
  await post('handoff', (r, body) => json(r, r.request().method() === 'GET' ? { targets: ['claude', 'codex', 'antigravity', 'muse'].map((id) => ({ id, ok: true, mcp: id === 'codex' })), preview: false, can_deliver: true } : { ok: true, how: 'draft', topic: body.topic, brief: body.brief + (body.target === 'claude' ? `\n\n做完后带回话题「${body.topic}」。` : '') }));
  await post('tools', (r) => json(r, { ok: true, tools: ['codex', 'claude', 'antigravity'].map((id) => ({ id, name: id, supported: true, installed: true, can_ask: true })) }));
  await post('start', (r) => json(r, { ok: true, id: s.jobs[0]?.id })); for (const n of ['stop', 'wrapup', 'resume']) await post(n, (r) => json(r, { ok: true }));
  await post('ask', (r) => json(r, { ok: true, id: s.jobs[0]?.id })); await post('seen', (r, b) => json(r, { ok: true, confirmed: b.ids }));
  await page.route('**/api/ask-preview?**', (r) => json(r, { ok: true, target: 'x', web: false, files: [], dirs: [], missing: [], thread: '', models: [{ id: 'auto', label: '自动', efforts: ['auto'] }], model: 'auto', effort: 'auto' }));
  world.sent = (n) => log.filter((x) => x[0] === n).map((x) => { const { request_id, ...b } = x[1]; return b; });
  world.text = (sel) => page.$eval(sel, (e) => e.textContent.replace(/\s+/g, ' ').trim());
  world.home = () => page.evaluate(() => { select({ type: 'home' }, true); });
  world.rec = async (id = s.jobs[0].id) => { await page.evaluate((k) => { openRecord(k, true); }, id); await page.waitForFunction((k) => OPEN?.key === k && document.querySelector('#pbd').textContent.length > 20, id); await sleep(250); };
  await page.goto(base + '/面板.html'); if (!down) await page.waitForFunction(() => typeof M !== 'undefined' && M && D && X, null, { timeout: 20000 });
  await sleep(300); return world;
}
const OPTIONS = { options: Object.fromEntries(['codex', 'claude', 'antigravity'].map((e) => [e, [{ id: 'auto', label: '自动', efforts: ['auto', 'high'] }]])),
  current: { ...Object.fromEntries(['codex', 'claude', 'antigravity'].map((e) => [e, { model: 'auto', effort: 'auto', strong_model: 'auto', strong_effort: 'auto', auto_start: true }])),
    debate: { moderator: 'antigravity', rounds: 2, a: 'claude', b: 'codex' }, panel: { taskbar: 'auto', widget_position: 'taskbar', taskbar_size: 120, taskbar_gap: 90 } }, version: 'v4.13.0', agents: ['claude', 'codex', 'antigravity'] };
/* 页面元素不能直接拿去比：没过时 Node 会把整个浏览器对象展开成两百多万行，吃掉十几到二十几 GB 内存。先换成一句话 */
const plain = (v) => (typeof v?.boundingBox === 'function' ? '（页面上有这个元素）' : v);
const cases = [], test = (name, fn) => cases.push([name, fn]), eq = (a, b, m) => assert.deepEqual(plain(a), plain(b), m);
const Q = '南窗用外遮阳百叶还是电致变色玻璃？';
const compose = async (x) => { await x.page.click('.cz-q'); await x.page.keyboard.type(Q); };
/* 让这一场变成另一个示例状态，编号不变：按了停止之后，数据和实况都跟着变 */
const becomes = async (x, state) => { const dt = Date.now() / 1000 - FX.t, { id } = x.jobs[0]; x.jobs.splice(0, x.jobs.length, ...shift(FX.states[state].jobs, dt)); x.jobs[0].id = id; await x.page.route('**/api/live', (r) => json(r, shift(FX.states[state].live, dt))); };

/* ---------- 开一场 ---------- */
test('开一场：平时一行，写完直接回车，用默认的人开始', async (b) => {
  const x = await open(b, { state: 'askDone' }); await x.home();
  eq(await x.page.$eval('.cz', (e) => [e.dataset.open, e.offsetHeight < 60]), ['0', true]);
  await compose(x); eq(await x.page.$eval('.cz', (e) => e.dataset.open), '1');
  await x.page.keyboard.press('Enter'); await x.page.waitForFunction(() => SEL.type === 'rec');
  eq(x.sent('start').map((r) => [r.kind, r.prompt, typeof r.target]), [['ask', Q, 'string']]); return x;
});
test('开一场：点过小家伙、立场、轮数以后，回车还是开始', async (b) => {
  const x = await open(b, { state: 'askDone' }); await x.home(); await compose(x);
  await x.page.click('.cz-who[data-target=antigravity]'); await x.page.keyboard.press('Enter'); await x.page.waitForFunction(() => SEL.type === 'rec');
  await x.home(); await compose(x); await x.page.focus('.cz-who[aria-checked=true]'); await x.page.keyboard.press('ArrowRight'); const who = await x.page.$eval('.cz-who[aria-checked=true]', (e) => e.dataset.target);
  await x.page.keyboard.press('Enter'); await x.page.waitForFunction(() => SEL.type === 'rec');
  await x.home(); await compose(x); await x.page.click('[data-kind=debate]'); await x.page.click('[data-st=a]'); await x.page.click('.cz-nodes [data-round="3"]'); await x.page.click('.cz-add[data-seat=c]');
  await x.page.keyboard.press('Enter'); await x.page.waitForFunction(() => SEL.type === 'rec');
  eq(x.sent('start').map((r) => r.kind === 'ask' ? r.target : [r.stances, r.rounds, !!r.c]), ['antigravity', who, [{ a: 'pro' }, 3, true]]); assert.notEqual(who, 'antigravity'); return x;
});
test('开一场：辩论每一席都能指定立场，默认人选和轮数来自设置', async (b) => {
  const x = await open(b, { state: 'askDone' }); await x.home(); await compose(x);
  await x.page.click('[data-kind=debate]'); await x.page.click('[data-st=a]'); await x.page.click('[data-st=b]'); await x.page.click('[data-st=b]');
  await x.page.click('.cz-go'); await x.page.waitForFunction(() => SEL.type === 'rec');
  eq(x.sent('start'), [{ kind: 'debate', prompt: Q, a: 'claude', b: 'codex', moderator: 'antigravity', rounds: 2, stances: { a: 'pro', b: 'con' } }]); return x;
});
test('开一场：面板数据里带着辩论的默认值就直接用，不再多问一次设置', async (b) => {
  let asked = 0; const x = await open(b, { state: 'askDone', data: (d) => { d.debate = { a: 'antigravity', b: 'claude', moderator: 'codex', rounds: 3 }; }, reply: { options: (r) => { asked++; return json(r, OPTIONS); } } });
  await x.home(); await sleep(200); asked = 0; await compose(x); await x.page.click('[data-kind=debate]'); await sleep(200);
  await x.page.keyboard.press('Enter'); await x.page.waitForFunction(() => SEL.type === 'rec');
  eq([x.sent('start'), asked], [[{ kind: 'debate', prompt: Q, a: 'antigravity', b: 'claude', moderator: 'codex', rounds: 3 }], 0]); return x;
});
test('开一场：Shift+回车换行，Esc 收起后字还在', async (b) => {
  const x = await open(b, { state: 'askDone' }); await x.home(); await compose(x);
  await x.page.keyboard.press('Shift+Enter'); await x.page.keyboard.type('第二行'); eq(await x.page.$eval('.cz-q', (e) => e.value), Q + '\n第二行');
  await x.page.keyboard.press('Escape'); eq(await x.page.$eval('.cz', (e) => e.dataset.open), '0'); eq(await x.page.$eval('.cz-q', (e) => e.value), Q + '\n第二行'); eq(x.sent('start').length, 0); return x;
});
const inCz = (p) => p.evaluate(() => [document.activeElement.dataset.k || document.activeElement.className, document.querySelector('.cz').dataset.open]);   // 焦点在开一场的哪里、展开着没有
test('开一场：Esc 收起后焦点还在输入框，接着打字、按回车、点一下就展开', async (b) => {
  const x = await open(b, { state: 'askDone' }), p = x.page, at = () => inCz(p); await x.home(); await compose(x); await p.focus('[data-kind=debate]'); await p.keyboard.press('Escape'); eq(await at(), ['cz-q', '0']);
  await p.keyboard.press('Enter'); eq([await at(), x.sent('start').length], [['cz-q', '1'], 0], '收着时按回车是展开，不会直接发出去');
  await p.keyboard.press('Escape'); await p.keyboard.type('！'); eq([await at(), await p.$eval('.cz-q', (e) => e.value.length)], [['cz-q', '1'], Q.length + 1]);
  await p.keyboard.press('Escape'); await p.click('.cz-peek', { force: true }); eq(await at(), ['cz-q', '1']); return x;
});
test('开一场：用键盘补上、去掉第三位，焦点都在那一席', async (b) => {
  const x = await open(b, { state: 'askDone' }), p = x.page, at = () => inCz(p); await x.home(); await compose(x);
  await p.focus('[data-kind=debate]'); await p.keyboard.press('Enter'); await p.focus('.cz-add[data-seat=c]'); await p.keyboard.press('Enter'); await sleep(400); eq(await at(), ['s:c', '1']);
  await p.keyboard.press('Enter'); await p.focus('.cz-pick [data-pick=none]'); await p.keyboard.press('Enter'); await sleep(400); eq(await at(), ['add', '1']); return x;
});
const caret = (p) => p.evaluate(() => { const q = document.querySelector('.cz-q'); return [document.activeElement === q, q.value, q.selectionStart, q.selectionEnd, document.querySelector('.cz').dataset.open]; });
test('开一场：打着字时总览整块重画，焦点和光标还在原处', async (b, e) => {
  const x = await open(e, { state: 'askDone', w: 1280 }), p = x.page;
  const redraw = async (n, act) => { await p.evaluate(() => { document.querySelector('#ovStart').was = 1; }); await act(); await p.waitForFunction((k) => M.recs.size === k && !document.querySelector('#ovStart').was, n); };
  const poll = () => p.evaluate(() => refreshNow()), typed = [true, Q, 2, 5, '1'];
  await x.home(); await compose(x); await p.evaluate(() => { document.querySelector('.cz-q').setSelectionRange(2, 5); });
  const [j] = x.jobs.splice(0); await redraw(0, poll); eq(await caret(p), typed, '记录删光'); x.jobs.push(j); await redraw(1, poll); eq(await caret(p), typed, '又来了一条');
  await redraw(1, () => p.setViewportSize({ width: 1000, height: 900 })); eq(await caret(p), typed, '窗口变窄');
  await p.keyboard.press('Escape'); await redraw(1, () => p.setViewportSize({ width: 1280, height: 900 })); eq((await caret(p))[4], '0', '收着的不会自己展开'); return x;
});
test('开一场：正在用输入法拼字时总览要整块重画，等这个词拼完再换', async (b, e) => {
  const x = await open(e, { state: 'askDone' }), p = x.page, ime = await x.ctx.newCDPSession(p); await x.home(); await compose(x);
  await ime.send('Input.imeSetComposition', { text: 'nan', selectionStart: 3, selectionEnd: 3 }); eq((await caret(p))[1], Q + 'nan');
  x.jobs.splice(0); await p.evaluate(() => refreshNow()); await p.waitForFunction(() => !M.recs.size); await sleep(300); await ime.send('Input.insertText', { text: '南' });
  await p.waitForFunction(() => document.querySelector('.et')); eq((await caret(p)).slice(0, 2), [true, Q + '南']); return x;
});
test('开一场：用完、没登录、没装的不能选，原因写在名字下面', async (b) => {
  const x = await open(b, { state: 'askDone', data: (d) => { d.quota_view.codex = quota(74, 100, { src: 'codex' }); d.claude_logged_in = false; d.antigravity = { running: false, start_error_code: 'missing' }; } });
  await x.home(); await x.page.click('.cz-q');
  const who = await x.page.$$eval('.cz-who', (l) => l.map((e) => [e.dataset.target, e.getAttribute('aria-disabled'), e.querySelector('.cz-sub').textContent]));
  eq(who, [['claude', 'true', '需要登录'], ['codex', 'true', '3 天后恢复'], ['antigravity', 'true', '没安装']]);
  await x.page.keyboard.type(Q); eq(await x.page.$eval('.cz-go', (e) => e.disabled), true); return x;
});
test('开一场：失败时原因写在下面，字不丢，可以再试', async (b) => {
  const x = await open(b, { state: 'askDone', reply: { start: (r) => json(r, { ok: false, error: '排队已满' }, 409) } }); await x.home(); await compose(x);
  await x.page.keyboard.press('Enter'); await x.page.waitForSelector('.cz-note:not([hidden])');
  assert.match(await x.text('.cz-note'), /排队已满/); eq(await x.page.$eval('.cz-q', (e) => e.value), Q); eq(await x.page.$eval('.cz-go', (e) => e.disabled), false); return x;
});

test('在面板里开的归在「面板」名下，不算没记下窗口的旧记录', async (b) => {
  const mine = (d) => Object.assign(d.jobs[0], { source: '面板', project: '面板|面板', origin: { app: '面板', title: '面板', id: 'src·面板' } });
  for (const [lang, name, line, old] of [['zh', '面板', /^1 次会商/, /没记下窗口/], ['en', 'Panel', /^1 session/, /without a window/]]) {
    const x = await open(b, { state: 'askDone', lang, data: mine }), at = await x.page.evaluate((id) => { const p = projOf(M.recs.get(id)._pk); return [p.title, p.unknown]; }, x.jobs[0].id); eq(at, [name, false]);
    const rows = await x.page.$$eval('#navlist .proj', (l) => l.map((e) => [e.querySelector('.pt1 span').textContent, e.querySelector('.pt2').textContent])), row = rows.find((r) => r[0] === name);
    assert.ok(row, JSON.stringify(rows)); assert.match(row[1], line); assert.doesNotMatch(await x.text('#navlist'), old); if (lang === 'en') return x; await x.ctx.close();
  }
});

/* ---------- 停止、收尾、接着跑、换一位、再查 ---------- */
test('停止：按两次才执行，三秒后自己还原', async (b) => {
  const x = await open(b, { state: 'cross1' }); await x.rec();
  await x.page.click('.ja-stop'); assert.match(await x.text('.ja-stop'), /确定停止/); eq(x.sent('stop').length, 0);
  await sleep(3400); assert.doesNotMatch(await x.text('.ja-stop'), /确定/); eq(x.sent('stop').length, 0);
  await x.page.click('.ja-stop'); await x.page.click('.ja-stop'); await sleep(200); eq(x.sent('stop'), [{ id: x.jobs[0].id }]); return x;
});
test('停止：Antigravity 还会写完手上那条时写一句，接着跑就去掉', async (b) => {
  const left = (r, body) => json(r, { ok: true, id: body.id, state: 'stopped', left: ['antigravity'] });
  const y = await open(b, { state: 'askRun', reply: { stop: async (r, body) => { await becomes(y, 'askStopped'); return left(r, body); } } }); await y.rec();
  await y.page.click('.ja-stop'); await y.page.click('.ja-stop'); await y.page.waitForSelector('.is-soft .fail-t'); eq(await y.text('.is-soft .fail-t'), '已停止 · 还会在自己的窗口里写完'); eq(y.errs, []); await y.ctx.close();
  const x = await open(b, { state: 'cross1', reply: { stop: async (r, body) => { await becomes(x, 'stopped'); return left(r, body); }, resume: async (r) => { await becomes(x, 'cross1'); return json(r, { ok: true }); } } }); await x.rec();
  await x.page.click('.ja-stop'); await x.page.click('.ja-stop'); await x.page.waitForSelector('.ja-bar'); assert.match(await x.text('.ja-bar'), /已停止停在质询 1.*Antigravity 会在自己的窗口里写完/);
  await x.page.click('.ja-bar [data-ja=resume]'); await x.page.waitForFunction(() => document.querySelector('.ja-stop') && !document.querySelector('.ja-bar'));
  await becomes(x, 'stopped'); await x.page.evaluate(() => refreshNow()); await x.page.waitForSelector('.ja-bar'); assert.doesNotMatch(await x.text('.ja-bar'), /自己的窗口/); return x;
});
test('到此收尾：还有下一轮时才出现，按一下就生效', async (b) => {
  const x = await open(b, { state: 'cross1' }); await x.rec(); await x.page.click('.ja-wrap'); await sleep(200);
  eq(x.sent('wrapup'), [{ id: x.jobs[0].id }]); await x.ctx.close();
  for (const state of ['wrapping', 'sum', 'askRun']) { const y = await open(b, { state }); await y.rec(); eq([state, await y.page.$$eval('.ja-wrap', (l) => l.length), await y.page.$$eval('.ja-stop', (l) => l.length)], [state, 0, 1]); if (state !== 'askRun') await y.ctx.close(); else return y; }
});
test('接着跑：写清停在哪、存了几份，按一下从那里继续', async (b) => {
  for (const state of ['stopped', 'interrupted']) {
    const x = await open(b, { state }); await x.rec(); const bar = await x.text('.ja-bar');
    assert.match(bar, /质询 1|独立作答/); assert.match(bar, /接着跑/); await x.page.click('.ja-bar [data-ja=resume]'); await sleep(200); eq(x.sent('resume'), [{ id: x.jobs[0].id }]);
    if (state === 'interrupted') return x; await x.ctx.close();
  }
});
test('旅程图：停过又接着跑的，统计还停在旧的那一刻就先不画，跟上了再画', async (b) => {
  const x = await open(b, { state: 'debDone' }), [j] = x.jobs; let s = 'stopped';
  await x.page.route(/(面板统计|%E9%9D%A2%E6%9D%BF%E7%BB%9F%E8%AE%A1)\.js/i, async (r) => {
    let t; try { t = await (await r.fetch()).text(); } catch { return r.abort().catch(() => {}); }
    const d = parseVar(t), row = { i: j.id, t: j.started, k: 'debate', s, e: j.engines, rp: 2, r: 1, al: [[48, 48], [62, s === 'done' ? 60 : null]], ...(s === 'done' && j.seconds != null ? { sec: j.seconds } : {}) };
    return r.fulfill({ contentType: 'text/javascript; charset=utf-8', body: `window.COUNCIL_STATS = ${JSON.stringify({ ...d, records: [row, ...d.records] })};\n` }).catch(() => {});
  });
  await x.page.evaluate(() => loadStats(true)); await x.rec(); await x.page.click('[data-tab=tr]'); await sleep(400); eq(await x.page.$$eval('.jr', (l) => l.length), 0);
  s = 'done'; await x.page.evaluate(() => { lastIdx = 'new'; PANE_SIG = ''; renderPane(true); }); await x.page.waitForSelector('.jr .jr-grid'); return x;
});
test('换一位回答：点头像就选中他，请求带上新成员，不带原来的模型', async (b) => {
  const x = await open(b, { state: 'askErr' }); await x.rec(); const old = x.jobs[0].engines[0];
  const ids = await x.page.$$eval('.failed .ja-one,.ja-act .ja-one', (l) => [...new Set(l.map((e) => e.dataset.e))]); assert.ok(ids.length && !ids.includes(old));
  await x.page.click(`.ja-one[data-e=${ids[0]}]`); await x.page.waitForSelector('#modal:not([hidden])'); assert.match(await x.text('#mTitle'), /换一位/);
  await sleep(300); await x.page.click('#mOk'); await x.page.waitForFunction(() => document.querySelector('#modal').hidden); const [r] = x.sent('ask');
  eq([r.target, r.again, r.ref, 'model' in r, 'effort' in r], [ids[0], true, x.jobs[0].id, false, false]); return x;
});
test('再查一次：查过还是不行，会说已经查过', async (b) => {
  const x = await open(b, { state: 'unknown' }); await x.rec(); await x.page.click('#pbd [data-ja=recheck]'); await x.page.waitForFunction(() => /刚查过/.test(document.querySelector('#toast').textContent + document.querySelector('#pbd').textContent), null, { timeout: 15000 }); return x;
});
for (const [where, box] of [['记录页', '#pbd'], ['总览', '#ovNeed']]) test(`再查一次：断网时说没查成，不拿旧数据当结果；连上以后才说查过（${where}）`, async (b) => {
  const x = await open(b, { state: 'unknown' }), p = x.page, said = (re) => p.waitForFunction(([s, t]) => new RegExp(t).test(document.querySelector(s).textContent), [box, re.source], { timeout: 6000 });
  await (box === '#pbd' ? x.rec() : x.home()); await p.waitForSelector(box + ' [data-ja=recheck]'); x.down = true; await p.click(box + ' [data-ja=recheck]'); await said(/没查成/); assert.doesNotMatch(await x.text(box), /刚查过/);
  x.down = false; await p.click(box + ' [data-ja=recheck]'); await said(/刚查过/); assert.doesNotMatch(await x.text(box), /没查成/); return x;
});
test('手机上只读：没有开一场、停止、接着跑、换一位', async (b) => {
  for (const state of ['cross1', 'stopped', 'askErr']) { const x = await open(b, { state, w: 390, h: 844, phone: true }); await x.page.click('#goHome'); eq(await x.page.$$eval('.cz,.ov-a', (l) => l.length), 0); await x.rec(); eq([state, await x.page.$$eval('.ja button,.ja-bar button,.ja-act button,.ja-one', (l) => l.length)], [state, 0]); if (state === 'askErr') return x; await x.ctx.close(); }
});

/* ---------- 总览、结论 ---------- */
test('总览：开一场、进行中、需要你、今天，从上到下', async (b) => {
  const x = await open(b, { state: 'many' }); await x.home(); await sleep(300);
  const top = await x.page.$$eval('#ovStart,#ovLive,#ovNeed,#ovDays', (l) => l.map((e) => [e.id, e.hidden, Math.round(e.getBoundingClientRect().top)])); eq(top.map((t) => t[0]), ['ovStart', 'ovLive', 'ovNeed', 'ovDays']);
  assert.ok(top.every((t, i) => !t[1] && (!i || t[2] > top[i - 1][2]))); eq(await x.page.$$eval('#ovLive .ovl', (l) => l.length), 4); assert.match(await x.text('#ovLive .h3'), /3 进行 · 1 排队/);
  const left = await x.page.$$eval('#ovLive .ov-t,#ovNeed .ov-t,#ovDays .i1', (l) => [...new Set(l.map((e) => Math.round(e.getBoundingClientRect().left)))]); eq(left.length, 1); return x;
});
test('总览：自己停的不算「需要你」，中断和待核实算', async (b) => {
  for (const [state, n] of [['stopped', 0], ['interrupted', 1], ['unknown', 1], ['museLate', 1], ['askErr', 1]]) { const x = await open(b, { state }); await x.home(); await sleep(200); const ids = await x.page.evaluate((id) => Overview.needs().rows.map((r) => r[0]).filter((k) => !id || k.includes(id) || /museLate|guest|topic/.test(k)).length, x.jobs[0]?.id || ''); eq([state, Math.min(1, ids)], [state, n]); if (state === 'askErr') return x; await x.ctx.close(); }
});
test('总览：停在「统计」时记录被删光，主区不会空白；又有了记录照常', async (b, e) => {
  const x = await open(e, { state: 'askDone', w: 1280 }), p = x.page, seen = () => p.evaluate(() => ['.cz', '.et', '#ovNeed .ovl,#ovDays .it', '#homeStats'].map((s) => !!document.querySelector(s)?.getClientRects().length));
  await x.home(); await p.click('[data-ov=stats]'); await sleep(300); eq(await seen(), [false, false, false, true]);
  const [j] = x.jobs.splice(0); await p.evaluate(() => refreshNow()); await p.waitForFunction(() => !M.recs.size); await sleep(300); eq(await seen(), [true, true, false, false]);
  x.jobs.push(j); await p.evaluate(() => refreshNow()); await p.waitForFunction(() => M.recs.size); await sleep(300); eq(await seen(), [true, false, true, false]); eq(await p.$eval('[data-ov=feed]', (e) => e.getAttribute('aria-pressed')), 'true'); return x;
});
test('总览：搜索认得昨天和日期', async (b) => {
  const x = await open(b, { state: 'askDone' });
  const hit = await x.page.evaluate(() => { const at = (d, h) => { const t = new Date(); t.setDate(t.getDate() + d); t.setHours(h, 5, 0, 0); const p = (n) => String(n).padStart(2, '0'); return `${t.getFullYear()}-${p(t.getMonth() + 1)}-${p(t.getDate())} ${p(t.getHours())}:05:00`; };
    const it = (d) => ({ name: '话题', recs: [{ id: 'r', title: '百叶', started: at(d, 13) }] }), y = new Date(); y.setDate(y.getDate() - 1);
    const f = (q, d) => !!Overview.onDay(q, it(d), { title: '' }); return [f('昨天', -1), f('昨天', 0), f('어제', -1), f('yesterday', -1), f(`${y.getMonth() + 1}月${y.getDate()}日`, -1), f('昨天 百叶', -1), f('昨天 玻璃', -1), f('百叶', 0)]; });
  eq(hit, [true, false, true, true, true, true, false, false]); return x;
});
test('结论页：甲乙换成名字，分歧左右对照，没有用出错的红色；原文不变', async (b) => {
  const x = await open(b, { state: 'debDone', cost: { in: 12000, cached: 8000, out: 3400, calls: 3 } }); await x.rec(); const body = await x.text('#pbd');
  assert.doesNotMatch(body, /甲方|甲的|乙的/); assert.match(await x.text('#phd'), /1\.5 万 token · 3 次调用/);
  const col = await x.page.$$eval('.vd-two>*,.vi-sides>*', (l) => l.map((e) => Math.round(e.getBoundingClientRect().top))); if (col.length) eq(new Set(col.slice(0, 2)).size, 1);
  assert.match(await x.page.evaluate((id) => COUNCIL_VIEW[id].summary, x.jobs[0].id), /甲的最强论点/); return x;
});

/* ---------- 额度卡 ---------- */
test('额度卡：用完写什么时候恢复，没登录点一下复制命令，没装收起数字', async (b) => {
  const x = await open(b, { state: 'askDone', data: (d) => { d.quota_view.codex = quota(74, 100, { r7: 2.9 * 86400, src: 'codex' }); d.claude_logged_in = false; d.antigravity = { running: false, start_error_code: 'missing', start_error: 'x' }; } });
  const card = await x.page.$$eval('#quota .qm', (l) => l.map((e) => [e.dataset.state, e.querySelector('small').textContent, e.querySelector('b').textContent, !!e.querySelector('.mtr')]));
  eq(card, [['login', '需要登录', '', false], ['out', '3 天后恢复', '0%', true], ['missing', '没安装', '', false]]);
  await x.page.click('#quota [data-quota=claude]'); assert.match(await x.page.evaluate(() => navigator.clipboard.readText()), /claude-login$/); return x;
});
test('额度预测：用得比时间快才写，刚重置不写', async (b) => {
  const x = await open(b, {});
  const r = await x.page.evaluate(() => { const now = 1e9, w = (used, left, len = 1000) => ({ used, at: now, reset: now + left, len }); return [QuotaPace.timeLeft(w(50, 250), now), QuotaPace.gone(w(90, 500), now) - now, QuotaPace.gone(w(40, 500), now), QuotaPace.gone(w(4, 980), now), QuotaPace.gone(w(100, 500), now), QuotaPace.timeLeft({ used: 5, at: now, reset: now + 5 }, now)].map((v) => typeof v === 'number' ? Math.round(v * 100) / 100 : v); });
  eq(r, [0.25, 55.56, 0, 0, 0, null]); return x;
});

/* ---------- 第一次使用 ---------- */
test('空白页：每一页同一个画面，左栏不重复说明，复制的话能粘贴', async (b, e) => {
  const x = await open(e, { data: (d) => { d.jobs = []; } });
  for (const [t, extra] of [['home'], ['flow'], ['stars'], ['timeline'], ['studio', 'rhythm']]) { await x.page.evaluate(([k, m]) => { if (m) STUDIO_MODE = m; select({ type: k }, true); }, [t, extra]); await sleep(250); eq([t, await x.page.$$eval('#pane .et', (l) => l.length), await x.page.$$eval('.dv4-stage,.rh-play', (l) => l.length)], [t, 1, 0]); }
  assert.doesNotMatch(await x.text('#navlist'), /任何窗口/); await x.home(); await x.page.click('[data-et=copy]'); assert.match(await x.page.evaluate(() => navigator.clipboard.readText()), /会商一下/); return x;
});
test('读不到数据：主区写原因和重试，不再同时说正在读取；恢复后照常', async (b) => {
  for (const phone of [false, true]) {
    const x = await open(b, { down: true, phone, ...(phone ? { w: 390, h: 844 } : {}) }), p = x.page; await p.waitForSelector('[data-et=retry]', { timeout: 8000 });
    assert.doesNotMatch(await p.evaluate(() => document.body.innerText), /正在读取/); const seen = () => p.$$eval('#notice,#navlist>.et,#pbd>.et', (l) => l.filter((e) => { const b = e.getBoundingClientRect(); return b.width && b.left < innerWidth && getComputedStyle(e).visibility === 'visible'; }).map((e) => e.parentNode.id)); eq(await seen(), [phone ? 'navlist' : 'pbd']);
    eq(await p.$eval('#insp', (e) => !!e.getClientRects().length && getComputedStyle(e).visibility), phone ? false : 'hidden');
    x.down = false; await p.click('[data-et=retry]'); await p.waitForFunction(() => M && D && document.querySelector('#navlist .proj') && !document.querySelector('.et[role=alert]')); if (phone) return x; await x.ctx.close();
  }
});

/* ---------- 键盘 ---------- */
const focus = (p) => p.evaluate(() => { const e = document.activeElement; return e.id || e.dataset.key || e.dataset.act || e.className || e.tagName; });
test('键盘：第一下是跳到正文，左栏一站，方向键在里面走', async (b) => {
  const x = await open(b, { state: 'cross1' }), p = x.page; await x.home(); await p.evaluate(() => { document.activeElement.blur(); });
  await p.keyboard.press('Tab'); eq(await focus(p), 'skip'); await p.keyboard.press('Enter'); eq(await focus(p), 'paneTitle');
  await p.focus('#skip'); await p.keyboard.press('Tab'); assert.ok(await p.evaluate(() => !!document.activeElement.closest('.rail'))); await p.keyboard.press('Tab'); assert.ok(await p.evaluate(() => !!document.activeElement.closest('#pane')));
  await p.keyboard.press('Shift+Tab'); const a = await p.evaluate(() => document.activeElement === PaneNav.stop); await p.keyboard.press('ArrowDown'); eq([a, await p.evaluate(() => document.activeElement === PaneNav.stop && !!document.activeElement.closest('.rail'))], [true, true]); return x;
});
test('键盘：打开记录后焦点在标题，PageDown 翻正文，回左栏还在那一条', async (b) => {
  const x = await open(b, { state: 'debDone', long: true }), p = x.page; await p.evaluate(() => { const h = document.querySelector('#navlist .ph'); if (h.getAttribute('aria-expanded') !== 'true') h.click(); }); await sleep(300);
  const key = await p.evaluate(() => { const e = [...document.querySelectorAll('#navlist .it')].find((e) => e.dataset.key.startsWith('r:')); e.focus(); return e.dataset.key; });
  await p.keyboard.press('Enter'); await sleep(700); eq(await focus(p), 'paneTitle'); await p.keyboard.press('PageDown'); await sleep(600); assert.ok(await p.$eval('#pbd', (e) => e.scrollTop > 100));
  await p.keyboard.press('Shift+Tab'); eq(await focus(p), key); return x;
});
test('键盘：列表重画后焦点回到同一项，那一项没了就落在旁边', async (b) => {
  const x = await open(b, { state: 'cross1' }), p = x.page; await x.rec();   // 总览页的左栏可能只留一行，在记录页上试
  await p.evaluate(() => { document.querySelectorAll('#navlist .ph')[2].focus(); }); const pk = await p.evaluate(() => document.activeElement.closest('.proj').dataset.pk);
  await p.evaluate(() => { NAV_SIG = ''; renderNav(true); }); await sleep(60); eq(await p.evaluate(() => document.activeElement.closest('.proj')?.dataset.pk), pk);
  await p.focus('#now button'); await p.evaluate(() => { const n = document.querySelector('#now'), h = n.innerHTML; n.innerHTML = h; }); await sleep(60); assert.ok(await p.evaluate(() => !!document.activeElement.closest('#now')));
  await p.evaluate(() => { const l = document.querySelectorAll('#navlist .ph'); l[2].focus(); document.querySelector('#navlist').innerHTML = document.querySelector('#navlist').innerHTML.replaceAll(l[2].closest('.proj').dataset.pk, 'x'); }); await sleep(60); assert.ok(await p.evaluate(() => !!document.activeElement.closest('#navlist'))); return x;
});

/* ---------- 手机与窄窗口 ---------- */
const wheel = async (p, d) => { await p.mouse.move(195, 500); await p.mouse.wheel(0, d || 1); };
test('手机页头：打开话题会停到最后一轮，这时页头是完整的；自己往下滚才收', async (b) => {
  const x = await open(b, { w: 390, h: 844, phone: true }), p = x.page; await p.evaluate(() => { select({ type: 'topic', key: [...M.topics.keys()].sort((a, c) => topicRecs(c).length - topicRecs(a).length)[0] }, true); });
  await p.waitForSelector('#pbd .chat .bubble'); await sleep(900); const see = () => p.evaluate(() => ({ 往下停着: document.querySelector('#pbd').scrollTop > 150, 收起: document.querySelector('#pane').classList.contains('mini') }));
  eq(await see(), { 往下停着: true, 收起: false }); await p.click('#phd .pmore'); await p.waitForFunction(() => !document.querySelector('#pmenu').hidden); await p.keyboard.press('Escape');
  await wheel(p, -120); await sleep(400); eq((await see()).收起, false); await wheel(p, 90); await sleep(500); eq((await see()).收起, true); return x;
});
test('手机页头：往下读收成一行，往上翻展开，正文不跳', async (b) => {
  const x = await open(b, { state: 'debDone', w: 390, h: 844, phone: true, long: true }), p = x.page; await x.rec(); const go = async (d) => { await wheel(p, 0); for (let i = 0; i < 6; i++) { await p.evaluate((v) => { document.querySelector('#pbd').scrollTop += v; }, d / 6); await sleep(30); } await sleep(320); };
  const at = () => p.evaluate(() => ({ mini: document.querySelector('#pane').classList.contains('mini'), top: Math.round(document.querySelector('#pbd').firstElementChild.getBoundingClientRect().top + document.querySelector('#pbd').scrollTop) })); const t0 = (await at()).top;
  await go(600); eq(await at(), { mini: true, top: t0 }); assert.ok(await p.$eval('.phd-mini', (e) => e.offsetHeight <= 60)); await go(-90); eq(await at(), { mini: false, top: t0 }); await go(300); await p.click('.phd-mini [data-tab=tr]'); eq(await p.evaluate(() => TAB), 'tr'); return x;
});
test('手机页头：断线时写的是最后一次读到数据的钟点', async (b) => {
  const x = await open(b, { state: 'debDone', w: 390, h: 844, phone: true, long: true }), p = x.page; await x.rec();
  await p.evaluate(() => { NowState.Feed.last = new Date(2026, 11, 25, 9, 41).getTime(); NowState.Feed.set(true); }); assert.match(await x.text('.phd-mini .pm-old'), /09:41/); return x;
});
test('手机页头：开了减少动态效果，点标题直接回到顶上；没开的照样滑上去', async (b) => {
  for (const calm of [true, false]) {
    const x = await open(b, { state: 'debDone', w: 390, h: 844, phone: true, long: true, calm }), p = x.page; await x.rec(); await wheel(p, 900); await sleep(500);
    const y = await p.evaluate(() => { document.querySelector('.phd-mini .pm-t').click(); return document.querySelector('#pbd').scrollTop; }); eq([calm, y === 0], [calm, calm]); await p.waitForFunction(() => document.querySelector('#pbd').scrollTop === 0); if (!calm) return x; await x.ctx.close();
  }
});
/* 断线条把整页往下移，已经让出了刘海（[data-paused]，由「实况」加），收起的那一行就不再让。只有内边距变了，正文让出的高度也要跟着变，不然重连后开头几行压在页头下面 */
test('手机页头：有刘海时，正文让出的高度跟着页头变；断线时不多空一截', async (b) => {
  const x = await open(b, { state: 'debDone', w: 390, h: 844, phone: true }), p = x.page; await x.rec(); const cdp = await p.context().newCDPSession(p);
  const gap = () => p.evaluate(() => parseFloat(getComputedStyle(document.querySelector('#pbd')).paddingTop) - document.querySelector('#phd').offsetHeight);
  for (const top of [0, 47, 0]) { await cdp.send('Emulation.setSafeAreaInsetsOverride', { insets: { top, topMax: top } }); await sleep(200); eq([top, await gap()], [top, 12]); }
  await cdp.send('Emulation.setSafeAreaInsetsOverride', { insets: { top: 47, topMax: 47 } }); await sleep(200);
  eq(await p.evaluate(() => { const r = document.documentElement, h = () => document.querySelector('.phd-mini').offsetHeight, a = h(); r.setAttribute('data-paused', ''); const c = h(); r.removeAttribute('data-paused'); return [a, c]; }), [99, 52]); return x;
});
test('窄窗口：标题至少 200 宽，从话题点进来时返回按钮和标题同一行', async (b) => {
  const x = await open(b, { state: 'debDone', w: 1000 }), p = x.page;
  for (const w of [641, 700, 760, 1000]) { await p.setViewportSize({ width: w, height: 900 }); await sleep(250); await x.rec(); assert.ok(await p.$eval('#paneTitle', (e) => e.getBoundingClientRect().width) > 200, '宽 ' + w); }
  await p.evaluate(() => { document.querySelector('#pane').classList.add('return-topic'); }); const [a, c] = await p.evaluate(() => ['#phd .back', '#paneTitle'].map((s) => { const r = document.querySelector(s).getBoundingClientRect(); return (r.top + r.bottom) / 2; })); assert.ok(Math.abs(a - c) < 12); return x;
});

test('正文右边和页头对齐：桌面、窄窗口、手机，总览和记录都一样，没有横向滚动', async (b) => {
  for (const [w, phone] of [[1280, false], [760, false], [390, true]]) {
    const x = await open(b, { state: 'stopped', w, h: 844, phone });
    const at = () => x.page.evaluate(() => { const P = document.querySelector('#pbd'), H = document.querySelector('#phd'), c = P.querySelector('.ovx-m,.chat').getBoundingClientRect(), s = getComputedStyle(H), h = H.getBoundingClientRect(); return { l: c.left - h.left - parseFloat(s.paddingLeft), r: c.right - h.right + parseFloat(s.paddingRight), over: P.scrollWidth - P.clientWidth }; });
    if (w < 761) { await x.page.click('#goHome'); await sleep(700); } eq(await at(), { l: 0, r: 0, over: 0 }, '总览 ' + w);
    await x.rec(); await x.page.waitForSelector('#pbd .chat'); eq(await at(), { l: 0, r: 0, over: 0 }, '记录 ' + w); if (phone) return x; await x.ctx.close();
  }
});
test('手机横屏：工作室能往下滚到成员列表', async (b) => {
  const x = await open(b, { state: 'cross1', w: 667, h: 375, phone: true }), p = x.page; await p.evaluate(() => { STUDIO_MODE = 'room'; select({ type: 'studio' }, true); }); await sleep(700);
  const r = await p.evaluate(() => { const e = document.querySelector('#pbd'); e.scrollTop = 9999; const l = [...e.querySelectorAll('img.av')].at(-1).getBoundingClientRect(); return [e.scrollTop > 0, l.bottom <= innerHeight + 1, getComputedStyle(e).overflowY]; }); eq(r, [true, true, 'auto']); return x;
});
test('话题的第一问还在跑：不说「下面是每一次提问」，也不留空框；有了旧提问才列出来', async (b) => {
  const x = await open(b, { state: 'topicRun' }), p = x.page, go = () => p.evaluate((k) => { select({ type: 'topic', key: k }, true); }, x.jobs[0].thread_key); await go(); await p.waitForSelector('#pbd .chat .turn');
  const see = () => p.evaluate(() => [document.querySelectorAll('#pbd .chat .turn').length, document.querySelectorAll('#pbd .lnote,#pbd .rowlist').length, document.querySelectorAll('#pbd .rowlist>*').length]); eq(await see(), [1, 0, 0]);
  await p.evaluate(() => { const r = [...M.recs.values()].find((e) => e.state === 'done' && e.kind === 'ask' && !e.thread_key), run = [...M.recs.values()].find((e) => e._run); M.byTopic.get(run.thread_key).unshift(r); PANE_SIG = ''; paneTopic(true); }); eq(await see(), [1, 2, 1]); return x;
});
test('元信息换行后，行尾不留孤零零的分隔点；放得下时都在', async (b) => {
  const x = await open(b, { h: 800, state: 'debDone', cost: { in: 12000, cached: 8000, out: 3400, calls: 3 } }), p = x.page; await x.rec(); await p.waitForFunction(() => document.querySelector('#phd .pmeta').textContent.includes('token'));
  const dots = () => p.$$eval('#phd .pmeta>.msep', (l) => l.map((s) => { const a = s.getBoundingClientRect(), n = s.nextElementSibling?.getBoundingClientRect(); return { 看得见: !!a.height && getComputedStyle(s).visibility === 'visible' && getComputedStyle(s).fontSize !== '0px', 同一行: !!n && Math.abs((n.top + n.bottom - a.top - a.bottom) / 2) < 6 }; }));
  const wide = await dots(); assert.ok(wide.length >= 3 && wide.every((d) => d.看得见 && d.同一行), JSON.stringify(wide));
  let wrapped = 0; for (const w of [760, 700, 660, 641, 390]) { await p.setViewportSize({ width: w, height: 800 }); await p.waitForTimeout(250); const l = await dots(); wrapped += l.filter((d) => !d.同一行).length; assert.deepEqual(l.filter((d) => d.看得见 && !d.同一行), [], w + ' 宽'); }
  assert.ok(wrapped, '这几种宽度里要有换行的'); await p.setViewportSize({ width: 1600, height: 800 }); await p.waitForTimeout(250); eq(await dots(), wide); return x;
});
test('触屏：主持人总结卡上的复制按钮看得见', async (b) => {
  const x = await open(b, { state: 'debDone', w: 390, h: 844, phone: true }), p = x.page; await x.rec();
  const o = await p.evaluate(() => { const c = document.createElement('div'); c.className = 'modcard'; c.innerHTML = '<button class="bubble-copy"></button>'; document.querySelector('#pbd').append(c); return +getComputedStyle(c.firstChild).opacity; }); assert.ok(o > .5, '透明度 ' + o); return x;
});

/* ---------- 交接对话框 ---------- */
const noteOf = (p) => p.$eval('#handoffNote', (e) => e.textContent), ready = (p) => p.waitForFunction(() => document.querySelector('#handoffOpen')?.getAttribute('aria-disabled') === 'false');
async function handoff(x, find) { await x.page.evaluate((f) => { const r = [...M.recs.values()].find(f === 'solo' ? (r) => r.kind === 'ask' && r.state === 'done' && !r._tk : (r) => r.kind === 'ask' && r.state === 'done' && r._tk && M.topics.get(r._tk).turns > 1); select(f === 'solo' ? { type: 'rec', key: r.id } : { type: 'topic', key: r._tk }, true); }, find);
  await x.page.waitForSelector('#phd [data-act=handoff]'); await sleep(300); await x.page.click('#phd [data-act=handoff]'); await x.page.waitForSelector('#handoffOpen'); await ready(x.page); }
test('交接：没改过字就不算手改过，内容开关还能用，换人时正文跟着换', async (b) => {
  const x = await open(b, {}), p = x.page; await handoff(x, 'solo'); await p.click('.ho-tg [data-e=claude]'); await ready(p); await p.click('#handoffOpen'); await p.waitForFunction(() => left.length);
  eq(x.sent('handoff').length, 1); eq(await p.evaluate(() => [left.length, left[0].startsWith('claude://code/new?')]), [1, true]);
  eq(await p.evaluate(() => [document.querySelector('.ho-regen').hidden, [...document.querySelectorAll('.hp')].some((e) => e.disabled)]), [true, false]); assert.match(await p.$eval('#handoffDraft', (e) => e.value), /做完后带回话题「[^」]+」。$/, '显示服务端定稿的全文，复制出去才完整');
  const back = await p.evaluate(() => { const d = document.querySelector('#handoffDraft').value.trim().split('\n').at(-1); return d; }); await p.click('.ho-tg [data-e=codex]'); eq(await p.evaluate((l) => document.querySelector('#handoffDraft').value.includes(l), back), false); return x;
});
test('交接：失败的提示改了内容就消失，路径填错时先说路径', async (b) => {
  const x = await open(b, { reply: { handoff: (r) => r.request().method() === 'GET' ? json(r, { targets: ['claude', 'codex', 'antigravity', 'muse'].map((id) => ({ id, ok: true })), preview: false }) : json(r, { ok: false, error: '新终端没有打开' }, 409) } }), p = x.page;
  await handoff(x, 'solo'); await p.click('.ho-tg [data-e=codex]'); await ready(p); await p.click('#handoffOpen'); await p.waitForFunction(() => /新终端没有打开/.test(document.querySelector('#handoffNote').textContent)); await ready(p);
  await p.fill('#handoffFolder', '不是完整路径'); const n = await noteOf(p); assert.ok(n && !/新终端/.test(n), n); await p.fill('#handoffFolder', ''); eq(await noteOf(p), '');
  await p.click('#handoffOpen'); await p.waitForFunction(() => /新终端没有打开/.test(document.querySelector('#handoffNote').textContent)); await ready(p); await p.focus('#handoffDraft'); await p.keyboard.type('补'); eq(await noteOf(p), ''); return x;
});
test('交接：改过字以后切到 Muse 再切回来，「先读话题」那一行还在', async (b) => {
  const x = await open(b, {}), p = x.page; await handoff(x, 'topic'); await p.click('.ho-tg [data-e=claude]'); const head = () => p.$eval('#handoffDraft', (e) => e.value.split('\n')[0]), line = await head(), want = await p.evaluate(() => tr('panel.ho.readTopic', { topic: '' }).slice(0, 6)); assert.ok(line.includes(want.slice(0, 4)), line);
  await p.$eval('#handoffDraft', (e) => { e.setSelectionRange(e.value.length, e.value.length); }); await p.focus('#handoffDraft'); await p.keyboard.type(' 补一句'); await p.click('.ho-tg [data-e=muse]'); assert.notEqual(await head(), line); await p.click('.ho-tg [data-e=claude]'); eq(await head(), line);
  assert.match(await p.$eval('#handoffDraft', (e) => e.value), / 补一句/); return x;
});

/* ---------- 设置 ---------- */
const settings = async (p) => { await p.click('#btnSet'); await p.waitForSelector('#tbSize'); await sleep(250); };
test('设置：没读到最新的写一行，重试成功就收起', async (b) => {
  let bad = false; const x = await open(b, { reply: { options: (r) => bad ? json(r, { ok: false, error: '断了' }, 500) : json(r, OPTIONS) } }), p = x.page;
  await settings(p); eq(await p.$$eval('.set-old', (l) => l.length), 0); await p.click('#sClose'); bad = true; await p.click('#btnSet'); await p.waitForSelector('.set-old'); assert.match(await x.text('.set-old'), /没读到最新设置/); assert.ok(await p.$('#tbSize'));
  bad = false; await p.click('#setRetry'); await p.waitForFunction(() => !document.querySelector('.set-old')); return x;
});
test('设置：小窗大小没存上，滑块退回原来的位置', async (b) => {
  const x = await open(b, { reply: { settings: (r) => json(r, { ok: false, error: '写不进去' }, 500) } }), p = x.page; await settings(p); eq(await p.$eval('#tbSize', (e) => e.value), '120');
  await p.$eval('#tbSize', (e) => { e.value = 140; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); }); await p.waitForFunction(() => document.querySelector('#tbSize').value === '120', null, { timeout: 5000 }); eq(await x.text('#tbSizeV'), '120%'); eq(x.sent('settings'), [{ patch: { panel: { taskbar_size: 140 } } }]); return x;
});
test('设置：手机查看处理中不能再点，重画也一样；失败写在看得见的地方', async (b) => {
  let ok = true; const x = await open(b, { reply: { remote: async (r, body) => { if (r.request().method() === 'GET') return json(r, { installed: true, running: true, enabled: false }); await sleep(700); return ok ? json(r, { ok: true, installed: true, running: true, enabled: body.on, url: 'http://x.test' }) : json(r, { ok: false, error: '没连上' }, 500); } } }), p = x.page;
  const all = () => p.$$eval('#remoteBox button', (l) => l.every((e) => e.disabled)), off = () => p.waitForFunction(() => document.querySelector('#rmOn') && !document.querySelector('#rmOn').disabled);
  await settings(p); await off(); ok = false; await p.$eval('#rmOn', (e) => { e.click(); e.click(); }); eq(await all(), true); await p.evaluate(() => { renderSettings(OPT); }); await sleep(300); eq([await all(), await p.$$eval('#rmWait', (l) => l.length)], [true, 1]);
  await p.waitForSelector('#remoteBox .errbox'); assert.match(await x.text('#remoteBox .errbox'), /没连上/); eq(x.sent('remote'), [{ on: true }]); ok = true; await p.click('#rmOn'); await p.waitForSelector('#rmOff'); eq(await p.$$eval('#remoteBox .errbox,#rmWait', (l) => l.length), 0); return x;
});
test('设置：AI 工具没扫到，重画设置时会再扫一次', async (b) => {
  let bad = true, n = 0; const x = await open(b, { reply: { tools: (r) => { n++; return bad ? json(r, { ok: false, error: '断了' }, 500) : json(r, { ok: true, tools: [{ id: 'codex', name: 'Codex', supported: true, installed: true, can_ask: true }] }); } } }), p = x.page;
  await settings(p); await p.waitForFunction(() => document.querySelector('#toolsBox .lnote')); const before = n; bad = false; await p.evaluate(() => { renderSettings(OPT); }); await p.waitForSelector('#toolsBox .tool-list'); assert.ok(n > before); return x;
});

/* ---------- v4.13 接着问、并排看、谁同意、带句话 ---------- */
const followTopic = async (p, i = 0) => {
  const topic = await p.evaluate((i) => {
    const t = [...M.topics.values()].sort((a, b) => b.turns - a.turns)[i];
    select({ type: 'topic', key: t.key }, true); return { key: t.key, name: t.name };
  }, i);
  await p.waitForSelector('#pbd .chat .turn .msg-ai'); return topic;
};
test('接着问：共用输入框，草稿分开，带上话题，发完留在最后一问', async (b) => {
  const x = await open(b, { state: 'askRun', calm: true, reply: { start: (r, body) => {
    const id = x.jobs[0].id + '-follow';
    x.jobs.unshift({ ...x.jobs[0], id, thread: body.thread, title: body.prompt, engines: [body.target] });
    return json(r, { ok: true, id });
  } } }), p = x.page;
  await x.home(); await compose(x); await p.click('[data-target=claude]'); await p.click('.cz-kind [data-kind=debate]');
  await p.evaluate(() => { window.beforeFollow = Composer.el; });
  const a = await followTopic(p);
  eq(await p.evaluate(() => [Composer.el === beforeFollow, Composer.state.kind, document.querySelector('.cz-q').placeholder,
    document.querySelectorAll('.cz-peek .av').length, document.querySelector('.cz-peek .av').dataset.e === [...document.querySelectorAll('.turn .msg-ai')].at(-1).dataset.eng]),
    [true, 'ask', '接着问…', 1, true]);
  await p.fill('.cz-q', '再测一次'); eq(await p.isVisible('.cz-kind'), false);
  await followTopic(p, 1); eq(await p.inputValue('.cz-q'), ''); await p.fill('.cz-q', '另一份');
  await followTopic(p); eq(await p.inputValue('.cz-q'), '再测一次');
  await p.click('[data-target=codex]'); await p.keyboard.press('Enter');
  await p.waitForFunction(() => document.querySelector('.cz')?.dataset.open === '0' && document.querySelector('.turn[data-rid$="-follow"]'));
  eq(x.sent('start'), [{ kind: 'ask', prompt: '再测一次', target: 'codex', thread: a.name }]);
  eq(await p.evaluate(() => { const b = document.querySelector('#pbd'); return [SEL.type, SEL.key, document.querySelector('.cz-q').value, b.scrollHeight - b.clientHeight - b.scrollTop < 3]; }), ['topic', a.key, '', true]);
  await x.home(); eq(await p.evaluate(() => [Composer.state.kind, Composer.state.target, sessionStorage.getItem('council.startDraft')]), ['debate', 'claude', Q]);
  await followTopic(p, 1); eq(await p.inputValue('.cz-q'), '另一份'); return x;
});
test('接着问：重画保留光标，拼字完成前不换节点', async (b) => {
  const x = await open(b, { theme: 'glass' }), p = x.page, ime = await x.ctx.newCDPSession(p);
  await followTopic(p); await compose(x);
  const draw = () => p.evaluate(() => { PANE_SIG = ''; delete OPEN.rsig; renderPane(true); });
  await p.evaluate(() => document.querySelector('.cz-q').setSelectionRange(2, 5)); await draw();
  eq(await caret(p), [true, Q, 2, 5, '1']);
  await p.evaluate(() => { window.wasHost = document.querySelector('.cz-follow'); document.querySelector('.cz-q').setSelectionRange(0, 0); });
  await ime.send('Input.imeSetComposition', { text: 'nan', selectionStart: 3, selectionEnd: 3 }); await draw();
  eq(await p.evaluate(() => wasHost.isConnected), true);
  await ime.send('Input.insertText', { text: '南' }); await p.waitForFunction(() => !wasHost.isConnected);
  eq((await caret(p)).slice(0, 2), [true, '南' + Q]); return x;
});
test('接着问和带句话：手机只读，没有话题文件也不能追问', async (b) => {
  const x = await open(b, { state: 'topicRun' });
  await x.page.evaluate((key) => select({ type: 'topic', key }, true), x.jobs[0].thread_key);
  await x.page.waitForSelector('#pbd .turn'); eq(await x.page.$('.cz-follow'), null); await x.ctx.close();
  const y = await open(b, { state: 'cross1', w: 390, h: 844, phone: true }); y.jobs[0].notes = [];
  await followTopic(y.page); eq(await y.page.$('.cz-follow'), null);
  await y.rec(); eq(await y.page.$('.ja-write'), null); return y;
});
for (const [state, count] of [['cross1', 2], ['cross3', 3]]) test(`并排看：${count} 位，宽时等宽，窄时竖排，记住开关`, async (b) => {
  const x = await open(b, { state, w: 2200, theme: 'light', calm: true }), p = x.page; await x.rec();
  const layout = () => p.$eval('.round', (el) => {
    const cols = [...el.children].map(c => c.getBoundingClientRect());
    return [cols.length, cols.every(c => c.top === cols[0].top), Math.abs(cols[0].width - cols[1].width) < 1, !!document.querySelector('.round-mode').offsetWidth];
  });
  eq(await layout(), [count, true, true, true]);
  await p.setViewportSize({ width: 1325, height: 863 }); await sleep(200);   // 常用的窗口：两份排得下；三份没点过就竖着，点了右栏让位
  eq(await layout(), [count, count === 2, true, true]);
  if (count === 3) {
    eq(await p.isVisible('#insp'), true); await p.click('.round-mode [data-mode=side]'); eq(await layout(), [3, true, true, true]); eq(await p.isVisible('#insp'), false);
    await x.home(); eq(await p.isVisible('#insp'), true); await x.rec(); eq(await p.isVisible('#insp'), false);
  }
  await p.setViewportSize({ width: 900, height: 900 }); await sleep(200); eq(await layout(), [count, false, true, false]);
  await p.setViewportSize({ width: 2200, height: 900 }); await sleep(200); await p.click('.round-mode [data-mode=stack]');
  eq(await layout(), [count, false, true, true]);
  await x.home(); await x.rec(); eq(await layout(), [count, false, true, true]);
  eq(await p.evaluate(() => localStorage.getItem('council.sideBySide')), 'false');
  await p.click('.round-mode [data-mode=side]'); eq(await layout(), [count, true, true, true]);
  await p.evaluate(async () => {
    await Promise.all(entryRequests.values());
    const v = COUNCIL_VIEW[SEL.key]; v.transcript = v.transcript.replace(/我主张方案\d+。/g, '长回答。'.repeat(500));
    renderRecBody(v, M.recs.get(SEL.key));
  });
  await p.click('.round .msg-ai:first-child .bubble-more');
  eq(await p.$$eval('.round .bubble-body', l => l.map(e => e.classList.contains('clamp'))), Array.from({ length: count }, (_, i) => i !== 0)); return x;
});
test('谁同意：三种句尾，按席位排序，句中和其他节不加标记，重席和陌生成员保留原样', async (b) => {
  const x = await open(b, { state: 'debDone' }); await x.rec();
  const result = await x.page.evaluate(() => {
    const s = '一、结论摘要\n- 不在这里。（甲、乙）\n\n二、双方共识\n- 三位。（丙、甲、乙）\n- 两位。（甲、乙）\n- 一位。（仅乙）\n- 句中（甲、乙）还有字。\n- 旧记录。';
    const badges = engines => {
      const div = document.createElement('div'); div.innerHTML = Verdict.dress(conclusionHTML(s), s, { engines }, '');
      return [...div.querySelectorAll('.vn-agree')].map(el => [el.title, el.getAttribute('aria-label') === el.title, [...el.querySelectorAll('.av')].map(a => a.dataset.e)]);
    };
    const tail = document.createElement('div'); tail.innerHTML = Verdict.dress(conclusionHTML(s.replace('三位。（丙、甲、乙）', '三位（丙、甲、乙）。')), s, { engines: ['claude', 'codex', 'antigravity'] }, '');
    const li = tail.querySelector('.vn-agree').closest('li'); return [[li.textContent.trim(), li.lastElementChild.className], badges(['claude', 'codex', 'antigravity']), badges(['claude', 'claude']), badges(['claude', 'unlisted'])];
  });
  eq(result, [['三位。', 'vn-agree'], [['Claude、Codex、Antigravity 都同意', true, ['claude', 'codex', 'antigravity']], ['Claude、Codex 都同意', true, ['claude', 'codex']], ['只有 Codex 提到', true, ['codex']]], [], []]); return x;
});
test('带句话：空白不能发，重画光标不丢，发出和重开各一条，送达后回到轮次前', async (b) => {
  const x = await open(b, { state: 'cross1', theme: 'dark' }), p = x.page, j = x.jobs[0], msg = '先谈成本 <b>原文</b>'; j.notes = [];
  await p.route('**/api/note', (r) => {
    const body = r.request().postDataJSON(), note = { t: Date.now() / 1000, text: body.text, round: null };
    x.log.push(['note', body]); j.notes.push(note); return json(r, { ok: true, note });
  });
  await x.rec(); eq(await p.getAttribute('.ja-write input', 'placeholder'), '给下一轮带句话…');
  await p.fill('.ja-write input', '   '); eq(await p.isDisabled('.ja-write button'), true);
  await p.fill('.ja-write input', msg); await p.evaluate(() => { document.querySelector('.ja-write input').setSelectionRange(1, 3); PANE_SIG = ''; renderPane(true); });
  eq(await p.$eval('.ja-write input', q => [q === document.activeElement, q.value, q.selectionStart, q.selectionEnd]), [true, msg, 1, 3]);
  await p.keyboard.press('Enter'); await p.waitForSelector('.msg-me.ja-msg'); eq(x.sent('note'), [{ id: j.id, text: msg }]);
  eq(await x.text('.ja-msg .msg-extra'), '第 2 轮带上'); eq(await x.text('.ja-msg .bubble-body'), msg);
  await x.home(); await x.rec(); eq(await p.locator('.ja-msg').count(), 1);
  eq(await p.evaluate(() => {
    const v = COUNCIL_VIEW[SEL.key]; v.notes[0].round = 2;
    v.transcript += '\n## 用户中途补充（第 2 轮）\n\n> ' + v.notes[0].text + '\n\n## 第 2 轮 · 交叉质询\n';
    renderRecBody(v, M.recs.get(SEL.key));
    const all = document.querySelectorAll('.ja-msg'); return [all.length, all[0].querySelector('.msg-extra').textContent, all[0].nextElementSibling.matches('.sep-round')];
  }), [1, '第 2 轮已带上', true]); return x;
});
test('带句话：末轮和提前收尾交给主持人，总结、单问、结束及旧版不出现', async (b) => {
  for (const state of ['cross1', 'wrapping', 'sum', 'askRun', 'debDone', 'cross3']){
    const x = await open(b, { state }), p = x.page;
    if (state !== 'cross3') x.jobs[0].notes = [];
    if (state === 'cross1'){
      const j = x.jobs[0]; j.now.round = j.now.rounds; j.progress_detail.round = j.now.round;
      await p.route('**/api/live', r => json(r, { t: Date.now() / 1000, jobs: {} }));
      await p.waitForFunction(() => !activityRequest); await p.evaluate(() => Promise.all([pollActivity(true), refreshNow()]));
      await p.waitForFunction(id => Live.now(M.recs.get(id))?.round === 2, j.id);
    }
    await x.rec(); if (state === 'debDone') await p.click('[data-tab=tr]');
    eq([state, await p.$$eval('.ja-write input', l => l.map(q => q.placeholder))], [state, ['cross1', 'wrapping'].includes(state) ? ['给主持人带句话…'] : []]);
    if (state === 'cross3') return x; await x.ctx.close();
  }
});

(async () => {
  const gallery = await preview('gallery'), empty = await preview('empty');
  browser = await chromium.launch({ channel: 'chrome', headless: true, ignoreDefaultArgs: ['--hide-scrollbars'] });   // 露出滚动条，和正式窗口一样占位置
  let bad = 0, n = 0;
  for (const [name, fn] of cases) {
    if (only && !name.includes(only)) continue; n++; let x;
    try { x = await fn(gallery, empty); eq(x.errs, []); console.log('ok   ' + name); }
    catch (e) { bad++; console.log('FAIL ' + name + '\n     ' + String(e.stack || e).split('\n').slice(0, 9).join('\n     ')); }
    if (x && shotsAt) { fs.mkdirSync(shotsAt, { recursive: true }); await x.page.screenshot({ path: path.join(shotsAt, String(n).padStart(2, '0') + '.png') }).catch(() => {}); }
    for (const c of browser.contexts()) await c.close();
  }
  await browser.close(); console.log(`${n - bad}/${n} 通过`); cleanup(); process.exit(bad ? 1 : 0);
})().catch((e) => { console.error(e); cleanup(); process.exit(1); });
