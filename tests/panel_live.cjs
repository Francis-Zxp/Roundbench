// v4.12 面板说真话：谁在写、谁交了、谁在等、谁没答上，交给 Muse 的那一份在哪，数据停了就说停了。
//   node tests/panel_live.cjs [--only 关键字] [--shots <目录>]
//   无头 Chrome + 只读预览（临时目录、随机端口），状态用 tests/fixtures/now/states.json（后端 job_now() 真的写出来的样子）。
//   后端接口全部用 page.route 打桩：不调用真的引擎，不写任何数据，不碰正式版。找不到 Playwright 时跳过。
//   PANEL_ROOT 指另一份副本：拿这套测试去量别的版本（每一条在 v4.11 的面板上都应当失败）。
const fs = require('fs'), os = require('os'), path = require('path'), assert = require('assert/strict');
const { spawn } = require('child_process'), { pathToFileURL } = require('url');
let chromium;
try { ({ chromium } = require(process.env.PLAYWRIGHT_PATH || 'playwright')); } catch { console.log('SKIP 没找到 Playwright（可用 PLAYWRIGHT_PATH 指定）'); return; }
const root = path.resolve(process.env.PANEL_ROOT || path.join(__dirname, '..'));
const FX = JSON.parse(fs.readFileSync(process.env.NOW_STATES || path.join(__dirname, 'fixtures', 'now', 'states.json'), 'utf8'));
const arg = (n) => process.argv.includes(n) ? process.argv[process.argv.indexOf(n) + 1] : '';
const only = arg('--only'), shotsAt = arg('--shots') && path.resolve(arg('--shots'));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms)), eq = assert.deepEqual, has = assert.match, hasnt = assert.doesNotMatch;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'council-live-')), kids = [];
let browser;
const cleanup = () => { for (const k of kids) try { if (k.exitCode === null) k.kill(); } catch {} try { fs.rmSync(tmp, { recursive: true, force: true }); } catch {} };
process.on('exit', cleanup);

async function preview(scenario) {
  const home = path.join(tmp, scenario); fs.cpSync(path.join(root, 'tests', 'fixtures', 'panel-v4'), home, { recursive: true });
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

/* ---------- 把示例状态平移到打开的那一刻；时间字符串按服务所在的时区写 ---------- */
const stamp = (ms, tz) => { const p = Object.fromEntries(new Intl.DateTimeFormat('en-CA', { ...(tz ? { timeZone: tz } : {}), hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' }).formatToParts(ms).map((x) => [x.type, x.value])); return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second}`; };
const shift = (x, dt, tz) => typeof x === 'number' ? (x > 1.7e9 && x < 1.9e9 ? x + dt : x) : typeof x === 'string' ? (/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(x) ? stamp(new Date(x.replace(' ', 'T')).getTime() + dt * 1000, tz) : x)
  : Array.isArray(x) ? x.map((y) => shift(y, dt, tz)) : x && typeof x === 'object' ? Object.fromEntries(Object.entries(x).map(([k, v]) => [k, shift(v, dt, tz)])) : x;
const quota = (a, b, src) => { const t = Date.now() / 1000, row = (k, used, reset, len) => ({ k, used, at: t - 60, reset: t + reset, stale_at: t + 9000, gone_at: t + reset, src, name: '', len }); return [row('five_hour', a, 8640, 18000), row('weekly', b, 276480, 604800)]; };
const parseVar = (t) => JSON.parse(t.slice(t.indexOf('=') + 1).trim().replace(/;\s*$/, ''));
const json = (route, o, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(o) }).catch(() => {});
const js = (route, body, age = 1) => route.fulfill({ contentType: 'text/javascript; charset=utf-8', headers: { 'X-Council-Data-Age': String(age) }, body }).catch(() => {});
const KEY = '南窗遮阳与眩光-f4aa1a6d19836017cae5dde1ed71bfe55e87ceba';   // 示例里那个交给 Muse 的话题
const SAYS = ['我主张外遮阳百叶：能把直射光挡在玻璃外，得热最低。', '我主张电致变色玻璃：不占立面，也不挡视线。', '我主张百叶加浅色内帘：先挡光，再把反射压下去。'];
/* 一场辩论到现在写进记录的发言：已经走完的每一轮 */
function transcript(j, more = 0) {
  const n = j.now || {}, end = (['summary', 'verify'].includes(n.phase) ? n.round : n.phase === 'cross' ? n.round - 1 : -1) + more; let t = '# 会商记录\n';
  for (let r = 0; r <= end; r++) t += `\n## 第 ${r} 轮 · ${r ? '交叉质询' : '独立作答'}\n` + j.engines.map((_, i) => `\n### ${'甲乙丙'[i]}（${j.labels[i]}）\n\n${SAYS[i]}\n`).join('');
  return t;
}

async function open(base, o = {}) {
  const { state, w = 1440, h = 900, theme = 'obsidian', lang = 'zh', phone = false, tz, reduce, mode, ls = {}, down = false, url, wait = true } = o;
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, isMobile: phone, hasTouch: phone, ...(tz ? { timezoneId: tz } : {}), reducedMotion: reduce ? 'reduce' : 'no-preference', permissions: ['clipboard-read', 'clipboard-write'] });
  await ctx.addInitScript(([t, l, m, ls]) => {
    try { localStorage.setItem('council.theme4', t); localStorage.setItem('council.lang', l); if (m) localStorage.setItem('council.studioMode', m); for (const [k, v] of Object.entries(ls)) if (localStorage.getItem(k) === null) localStorage.setItem(k, v); } catch {}
    window.beats = new Map(); const si = setInterval, ci = clearInterval;   // 页面上正在走的钟：编号 → 间隔
    window.setInterval = (f, ms, ...a) => { const id = si(f, ms, ...a); beats.set(id, ms); return id; }; window.clearInterval = (id) => { beats.delete(id); ci(id); };
    window.began = []; addEventListener('animationstart', (e) => began.push([e.animationName, e.target.className, e.target]), true);
  }, [theme, lang, mode, ls]);
  const page = await ctx.newPage(), errs = [], t0 = Date.now() / 1000, dt = t0 - FX.t;
  const x = { page, ctx, errs, base, down, hits: [], slow: 0, more: 0, age: o.age, log: [], extra: null };
  x.set = (name) => { const S = FX.states[name]; x.live = S.live; x.s = shift(S, dt, tz); return x; }; x.shift = (y) => shift(y, dt, tz);
  x.each = (f) => { x.live = structuredClone(x.live); for (const j of [...x.s.jobs, ...Object.values(x.live.jobs || {})]) if (j.now) f(j.now); };   // 改每一场的 now，两处数据一起改
  if (state) x.set(state); else { x.s = { jobs: [], guests: [], returns: [] }; x.live = { t: 0, jobs: {} }; }
  page.on('pageerror', (e) => errs.push(e.message)); page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) errs.push(m.text()); });
  /* 话题：交给 Muse 的那一个，另加一个更新的，用来看谁排在前面 */
  const g = () => [...(x.s.guests || []), ...(x.s.returns || [])][0], ret = () => (x.s.returns || [])[0];
  const topics = () => !g() ? [] : [{ key: KEY, name: '南窗遮阳与眩光', turns: 1, updated: stamp((ret()?.t || t0 - 9000) * 1000, tz), file: `话题/${KEY}.view.js` }, { key: 'plain', name: '照度测点布置', turns: 1, updated: stamp((t0 - 600) * 1000, tz), file: '话题/plain.view.js' }];
  const thread = (k) => ({ name: k === KEY ? '南窗遮阳与眩光' : '照度测点布置', updated: '', turns: [], md: (k === KEY && ret() ? ret().fail
    ? `\n## ${stamp(ret().t * 1000, tz)} · 带回 · Roundbench\n\nMuse 的回答没有收回：回答文件超过 20000 字，没有读取\n回答文件：${ret().path}\n` : `\n## ${stamp(ret().t * 1000, tz)} · 带回 · Muse\n\n三个点都复核了。\n` : '')
    + `\n## ${stamp((t0 - 9000) * 1000, tz)} · Codex → Claude\n\n这段推理有没有跳步？\n\n### 回复\n\n建议拆成两句。\n` });
  const asks = () => !g() ? [] : [KEY, 'plain'].slice(o.solo ? 1 : 0).map((k, i) => ({ id: `2026-topic-${i}`, kind: 'ask', state: 'done', title: '这段推理有没有跳步？', thread: k === KEY ? '南窗遮阳与眩光' : '照度测点布置', thread_key: k, engines: ['claude'], labels: ['Claude · opus'], started: stamp((t0 - 9060) * 1000, tz), finished: stamp((t0 - 9000) * 1000, tz), updated: stamp((t0 - 9000) * 1000, tz), seconds: 60, source: 'Codex', origin: { app: 'Codex', id: 'p' + i, title: i ? '另一个窗口' : '遮阳实验', v: 2 } }));
  const patch = (re, name, kind, fn) => page.route(re, async (route) => {
    if (url) return route.continue().catch(() => {});
    const hit = [kind, Date.now(), 0]; x.hits.push(hit); if (x.slow) await sleep(x.slow);
    if (x.down) return route.abort().catch(() => {});
    let d; try { d = parseVar(await (await route.fetch()).text()); } catch { return route.abort().catch(() => {}); }
    fn(d); await js(route, `window.${name} = ${JSON.stringify(d)};\n`, x.age); hit[2] = Date.now();
  });
  const mine = (list) => { const own = [...x.s.jobs, ...asks()], ids = new Set(own.map((j) => j.id)); return [...own, ...(o.alone ? [] : (list || []).filter((j) => !ids.has(j.id)))]; };
  await patch(/(面板数据|%E9%9D%A2%E6%9D%BF%E6%95%B0%E6%8D%AE)\.js/i, 'COUNCIL_DATA', 'data', (d) => { Object.assign(d, { generated: stamp(Date.now(), tz), jobs: mine(d.jobs), guests: x.s.guests || [], returns: x.s.returns || [], antigravity: x.s.antigravity || { running: true }, claude_logged_in: true, quota_view: { claude: quota(32, 41, 'live'), codex: quota(30, 40, 'codex'), antigravity: quota(18, 22, 'antigravity') } }); x.extra?.(d); });
  await patch(/(面板索引|%E9%9D%A2%E6%9D%BF%E7%B4%A2%E5%BC%95)\.js/i, 'COUNCIL_INDEX', 'index', (d) => { d.generated = stamp(Date.now(), tz); d.records = mine(d.records); d.topics = [...topics(), ...(o.alone ? [] : d.topics || [])]; });
  await page.route('**/api/live', async (r) => { x.hits.push(['live', Date.now(), Date.now()]); if (x.down || o.live === false) return r.abort().catch(() => {}); return json(r, { ...shift(x.live, dt, tz), t: Date.now() / 1000 }); });
  await page.route(/view\.js(\?.*)?$/, (route) => {
    if (url) return route.continue().catch(() => {});
    if (x.down) return route.abort().catch(() => {});
    const u = decodeURIComponent(new URL(route.request().url()).pathname), id = u.match(/会商记录\/([^/]+)\/view\.js/)?.[1], tk = u.match(/话题\/([^/]+)\.view\.js/)?.[1];
    if (tk === KEY || tk === 'plain') return js(route, `(window.COUNCIL_THREAD = window.COUNCIL_THREAD || {})[${JSON.stringify(tk)}] = ${JSON.stringify(thread(tk))};\n`);
    const j = mine([]).find((y) => y.id === id); if (!j) return route.continue().catch(() => {});
    const v = { ...j, question: j.title, prompt: j.title, answer: j.kind === 'ask' && j.state === 'done' ? '取工作面 0.75 米。' : '', summary: '', transcript: j.kind === 'debate' ? transcript(j, x.more) + (o.tail || '') : '', updated: x.stamp || j.updated };
    return js(route, `(window.COUNCIL_VIEW = window.COUNCIL_VIEW || {})[${JSON.stringify(id)}] = ${JSON.stringify(v)};\n`);
  });
  const post = (name, def) => page.route('**/api/' + name + '*', (r) => { let b = {}; try { b = r.request().postDataJSON() || {}; } catch {} x.log.push([name, b]); return (o.reply?.[name] || def)(r, b); });
  await post('seen', (r, b) => json(r, { ok: true, confirmed: b.ids })); await post('handoff', (r) => json(r, { targets: ['claude', 'codex', 'antigravity', 'muse'].map((id) => ({ id, ok: true })), preview: false, can_deliver: true }));
  for (const n of ['ask', 'request']) if (o.reply?.[n]) await post(n, null);
  x.t = (sel) => page.evaluate((s) => [...document.querySelectorAll(s)].filter((e) => e.getClientRects().length).map((e) => e.innerText.replace(/\s+/g, ' ').trim()).join(' | '), sel);
  x.home = async () => { await page.evaluate(() => { select({ type: 'home' }, true); }); await sleep(300); };
  x.studio = async () => { await page.evaluate(() => { select({ type: 'studio' }, true); }); await page.waitForSelector('#hallCast .cast', { timeout: 20000 }); await sleep(300); };
  x.topic = async (k = KEY) => { await page.evaluate((k) => { select({ type: 'topic', key: k }, true); }, k); await page.waitForFunction(() => /跳步/.test(document.querySelector('#pbd').textContent), null, { timeout: 15000 }); await sleep(300); };
  x.rec = async (id = x.s.jobs[0].id) => { await page.evaluate((k) => { openRecord(k, true); }, id); await page.waitForFunction((k) => OPEN?.key === k && document.querySelector('#pbd').textContent.length > 20, id); await sleep(400); };
  x.member = (e) => x.t(`#hallCast .cast[data-eng="${e}"]`);
  /* 一直在动的动画：名字和动了哪些属性 */
  // 一直循环的动画由 实况画面.js 的一只钟拨：看时刻走没走，不看 playState
  x.loops = () => page.evaluate(async () => { const all = document.getAnimations().filter((a) => a.effect.getTiming().iterations === Infinity && a.effect.target.getClientRects().length), t0 = all.map((a) => a.currentTime); await new Promise((r) => setTimeout(r, 160)); return all.filter((a, i) => a.currentTime !== t0[i]).map((a) => ({ name: a.animationName, at: a.currentTime, free: a.playState === 'running', on: a.effect.target.className + (a.effect.pseudoElement || ''), props: [...new Set(a.effect.getKeyframes().flatMap((k) => Object.keys(k)))].filter((k) => !/^(offset|computedOffset|easing|composite)$/.test(k)) })); });
  await page.goto(url || base + '/面板.html' + (o.hash || '')); if (wait && !down) await page.waitForFunction(() => typeof M !== 'undefined' && M && D && X, null, { timeout: 20000 });
  await sleep(400); return x;
}
/* 「4:20」「1:02:03」；旧版写「4 分 20 秒」「1 小时 4 分」，也认，免得在旧代码上只因为写法不同而失败 */
const secs = (t) => { t = String(t); const m = t.match(/(\d+:)?\d+:\d\d/); if (m) return m[0].split(':').reduce((s, y) => s * 60 + +y, 0);
  const o = t.match(/(?:(\d+) 小时 ?)?(?:(\d+) 分 ?)?(?:(\d+) 秒)?/g).find((y) => y.trim()); if (!o) return null; const n = (u) => +(o.match(new RegExp('(\\d+) ' + u))?.[1] || 0); return n('小时') * 3600 + n('分') * 60 + n('秒'); };
const until = async (fn, ms = 8000) => { const t = Date.now(); let last; for (;;) { try { if (await fn()) return; } catch (e) { last = e; } if (Date.now() - t > ms) throw Error('等了 ' + ms / 1000 + ' 秒没等到：' + fn + (last ? '\n' + last.message : '')); await sleep(80); } };
const cases = [], test = (name, fn) => cases.push([name, fn]);

/* ==================== 数据停了 ==================== */
test('服务停掉 15 秒：秒表、动画停在那一刻，顶上写「停在」；恢复后自己接上，秒表一次走到位', async (b) => {
  const x = await open(b, { state: 'cross1' }), p = x.page; await x.rec();
  const clocks = async () => [secs(await x.t('#now')), secs(await x.t('#phd .st-run'))], run = await clocks(); await sleep(1500);
  assert.ok((await clocks())[0] > run[0], '服务在的时候秒表在走');
  x.down = true; await sleep(15000);
  const a = await clocks(); await sleep(2300); const c = await clocks(); eq(c, a); has(await x.t('body'), /停在 \d\d:\d\d/); has(await x.t('body'), /重试/);
  eq((await x.loops()).map((y) => y.name), []); eq(await p.evaluate(() => document.documentElement.dataset.feed), 'stale');
  has(await x.t('#now'), /质询 1/); has(await x.t('#pbd'), /已交稿/);   // 停住的是钟，不是内容
  x.down = false; await until(async () => !/停在 \d\d:\d\d/.test(await x.t('body')), 12000); const d = await clocks();
  for (const i of [0, 1]) assert.ok(d[i] - a[i] >= 15, `恢复后秒表走到位：${a[i]} → ${d[i]}`); assert.ok((await x.loops()).length > 0); return x;
});
test('数据停了，点「重试」马上去问一次', async (b) => {
  const x = await open(b, { state: 'cross1' }), p = x.page; x.down = true; await p.evaluate(() => { NowState.Feed.last -= 20000; }); await until(() => p.$('#feedBar[data-on] button'), 9000); await sleep(400);
  const n = x.hits.length; x.down = false; await p.click('#feedBar button'); await sleep(250); assert.ok(x.hits.slice(n).some((y) => y[0] === 'data') && x.hits.slice(n).some((y) => y[0] === 'live')); await until(async () => !(await p.$('#feedBar[data-on]')), 4000); return x;
});
test('手机：总览、记录、话题每一页顶上都看得到「停在」，不挡住返回和标题', async (b) => {
  const x = await open(b, { state: 'museWait', w: 390, h: 844, phone: true }), p = x.page; x.down = true; await p.evaluate(() => { NowState.Feed.last -= 20000; });
  const seen = async (what) => { await sleep(700); eq(await p.evaluate(() => { const b = [...document.querySelectorAll('body *')].find((e) => /^停在 \d\d:\d\d$/.test(e.textContent.trim()) && e.getClientRects().length), r = b?.getBoundingClientRect(); return !!r && r.top >= 0 && r.bottom < 60 && b.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); }), true, what); };
  await until(async () => /停在/.test(await x.t('body')), 9000); await seen('首页');
  for (const [what, go] of [['话题', () => p.evaluate((k) => { select({ type: 'topic', key: k }, true); }, KEY)], ['总览', () => p.evaluate(() => { select({ type: 'home', sheet: true }, true); })], ['记录', () => p.evaluate(() => { openRecord('2026-topic-1', true); })]]) {
    await go(); await seen(what); const [bar, back] = await p.evaluate(() => [document.querySelector('#feedBar').getBoundingClientRect().bottom, document.querySelector('#phd .back').getBoundingClientRect().top]); assert.ok(back >= bar - 1, `${what}：返回按钮 ${back} 在横条 ${bar} 下面`);
  }
  return x;
});
/* 不经过服务、直接打开的那种面板：文件是 at 那一刻写成的 */
async function onDisk(b, name, at) {
  const dir = path.join(tmp, name), get = async (f) => parseVar(await (await fetch(b + '/' + encodeURIComponent(f))).text()), d = await get('面板数据.js'), i = await get('面板索引.js');
  fs.cpSync(path.join(root, '面板素材'), path.join(dir, '面板素材'), { recursive: true }); fs.copyFileSync(path.join(root, '面板.html'), path.join(dir, '面板.html'));
  const save = (f, k, o) => fs.writeFileSync(path.join(dir, f), `window.${k} = ${JSON.stringify({ ...o, generated: stamp(at * 1000) })};\n`);
  return { url: pathToFileURL(path.join(dir, '面板.html')).href, put(jobs, guests = []) { save('面板数据.js', 'COUNCIL_DATA', { ...d, jobs: [...jobs, ...d.jobs], guests, returns: [] }); save('面板索引.js', 'COUNCIL_INDEX', { ...i, records: [...jobs, ...i.records] }); } };
}
test('直接打开文件：停在文件写成的那一刻，不给「重试」；没有进行中的就什么也不说', async (b) => {
  const at = Date.now() / 1000 - 3600, s = shift(FX.states.cross1, at - FX.t), f = await onDisk(b, 'file', at); f.put(s.jobs);
  const x = await open(b, { url: f.url }), clock = async (sel) => secs(await x.t(sel));
  for (const sel of ['#ov', '#now', '#phd .st-run']) {   // 先是总览，再打开那一场
    if (sel === '#now') { await x.page.evaluate((k) => { openRecord(k, true); }, s.jobs[0].id); await sleep(500); }
    const a = await clock(sel); assert.ok(a !== null && Math.abs(a - 260) <= 3, sel + ' 停在写成的那一刻：4:20 上下，不是一小时后，现在是 ' + a); if (sel !== '#now') { await sleep(2300); eq(await clock(sel), a); }
  }
  has(await x.t('body'), new RegExp('停在 ' + stamp(at * 1000).slice(11, 16))); hasnt(await x.t('#feedBar'), /重试/); eq((await x.loops()).map((y) => y.name), []);
  f.put([]); await x.page.reload(); await x.page.waitForFunction(() => typeof M !== 'undefined' && M && D && X, null, { timeout: 20000 }); await sleep(2600); hasnt(await x.t('body'), /停在 \d/); return x;
});
test('直接打开文件：五小时前交给 Muse、一直没带回的，写「还没带回」，不算在干活', async (b) => {
  const at = Date.now() / 1000 - 600, f = await onDisk(b, 'file-muse', at); f.put([], [{ id: 'muse', state: 'out', topic: '窗边眩光', job: 'topic-窗边眩光', from: 'claude', handoff: 'h1', since: at - 5 * 3600, seen: at - 5 * 3600 }]);
  const x = await open(b, { url: f.url }); await x.page.evaluate(() => { select({ type: 'proj', pk: M.plist[0].key }, true); }); await sleep(300); has(await x.t('#now'), /窗边眩光 5 小时 还没带回/);   // 从文件打开时小屋载入不了，看它要拿到的数据
  eq(await x.page.evaluate(() => { const h = hallState(); return [h.guests.map((g) => g.state), h.members.includes('muse'), /^(待命|睡着了)$/.test(h.engines.claude.say)]; }), [['late'], false, true]); return x;   // 半夜空闲时写「睡着了」
});
test('一条数据都没有时换语言、换主题：「读不到数据」那一页跟着换', async (b) => {
  const x = await open(b, { down: true }), p = x.page; await until(async () => /没有读到会商数据/.test(await x.t('#pane')), 20000);
  await p.evaluate(() => I18N.set('en')); await sleep(300); const en = await x.t('#pane'); hasnt(en, /[\u4e00-\u9fff]/); await p.evaluate(() => I18N.set('ko')); await sleep(300); const ko = await x.t('#pane'); has(ko, /[가-힣]/); hasnt(ko, /[\u4e00-\u9fff]/);
  await p.evaluate(() => I18N.set('zh')); await sleep(300); has(await x.t('#pane'), /没有读到会商数据/); return x;
});
for (const tz of ['Asia/Shanghai', 'America/New_York', 'Asia/Seoul']) test('第一次用、还没有完成过的记录：刚开始的提问在 ' + tz + ' 也从 0 秒算起', async (_, empty) => {
  const x = await open(empty, { tz, alone: true }), p = x.page, at = Date.now() / 1000 - 2, id = '2026-new', row = { id, kind: 'ask', state: 'running', title: '南窗复测采用哪个高度？', engines: ['claude'], labels: ['Claude · opus'], started: stamp(at * 1000, tz), updated: stamp(at * 1000, tz), source: 'Codex', origin: { app: 'Codex', id: 'w', title: '窗口', v: 2 } };
  x.s.jobs = [row]; await until(async () => /南窗复测/.test(await x.t('#now, #ov, #pbd')), 9000); await x.rec(id); const s = secs(await x.t('#phd .st-run')); assert.ok(s !== null && s <= 12, tz + '：' + await x.t('#phd .st-run')); return x;
});

/* ==================== 谁在做什么 ==================== */
test('排队：灰的、不动，写前面有几个；数目写成「1 进行 · 1 排队」', async (b) => {
  const x = await open(b, { state: 'queued' }), p = x.page; await x.studio(); const rail = await x.t('#now'); has(rail, /1 进行 · 1 排队/); has(rail, /前面 1 个/);
  const q = await p.evaluate(() => { const row = [...document.querySelectorAll('#now button')].find((e) => /可见光透射比/.test(e.textContent)), wait = getComputedStyle(document.documentElement).getPropertyValue('--st-wait').trim(), probe = document.createElement('i'); probe.style.color = wait; document.body.append(probe); const grey = getComputedStyle(probe).color; probe.remove();
    return { mark: getComputedStyle(row.querySelector('.ns-mark')).color === grey, moving: row.getAnimations({ subtree: true }).length, red: [...row.querySelectorAll('*')].map((e) => getComputedStyle(e).color).some((c) => { const [r, g, b] = c.match(/[\d.]+/g).map(Number); return r > g + 60 && r > b + 60; }) }; });
  eq(q, { mark: true, moving: 0, red: false }); hasnt(await x.t('body'), /第 0 轮/); return x;
});
test('三场在跑一场排队：最久的在最前，排队的在最后，左下角在矮屏上也看得见', async (b) => {
  for (const [w, h] of [[1366, 768], [1440, 900]]) {
    const x = await open(b, { state: 'many', w, h }), p = x.page; await x.studio(); const order = await p.$$eval('#now [data-open]', (l) => l.map((e) => e.innerText.replace(/\s+/g, ' ')));
    eq(order.length, 4, order.join(' | ')); has(order[0], /电致变色玻璃/); has(order[1], /哪个高度/); has(order[2], /坐标轴/); has(order[3], /几次/);
    const r = await p.evaluate(() => { const f = document.querySelector('.railfoot').getBoundingClientRect(), n = document.querySelector('#navlist').getBoundingClientRect(); return { bottom: f.bottom, top: f.top, h: innerHeight, list: n.height, rail: document.querySelector('.rail').scrollHeight - document.querySelector('.rail').clientHeight }; });
    assert.ok(r.bottom <= r.h && r.rail <= 1, `${w}×${h}：左下角 ${r.bottom} ≤ ${r.h}，左栏不用滚（多出 ${r.rail}）`); assert.ok(r.list > 60, '列表还有地方：' + r.list); await x.ctx.close(); if (w === 1440) return x;
  }
});
test('窗口页：只数这个窗口自己的「进行 · 排队」，别的窗口的不算进来', async (b) => {
  const x = await open(b, { state: 'many' }), p = x.page, head = async (t) => { await p.evaluate((t) => { select({ type: 'proj', pk: M.plist.find((q) => q.title.startsWith(t)).key }, true); }, t); await sleep(300); return x.t('#phd .pmeta'); };
  has(await head('遮阳实验'), /2 进行 · 1 排队/); const other = await head('论文初稿'); has(other, /1 进行/); hasnt(other, /排队/); eq(await p.$$eval('#navlist .cnt', (l) => l.map((e) => [e.dataset.st, e.title])), [['run', '2 进行 · 1 排队'], ['run', '1 进行']]); return x;
});
test('谁交了、谁在写、谁在等：左栏、右栏、旅程、正文说的是同一件事', async (b) => {
  const x = await open(b, { state: 'cross1' }), p = x.page; await x.studio();
  has(await x.member('claude'), /已交稿/); has(await x.member('codex'), /查资料/); has(await x.member('antigravity'), /等候/); hasnt(await x.member('claude'), /进行中|回答中|查资料/);
  await x.rec(); const jr = await x.t('#pbd .jr'); has(jr, /质询 1/); has(jr, /已交稿/); has(jr, /在写/); has(jr, /等候/); hasnt(jr, /第 0 轮/);
  const tail = await p.evaluate(() => [...document.querySelectorAll('#pbd .is-typing')].map((e) => e.innerText.replace(/\s+/g, ' ').trim())); eq(tail.length, 2, tail.join(' | ')); has(tail[0], /Claude.*已交稿/); has(tail[1], /Codex.*查资料/);
  has(await x.t('#now'), /质询 1/); has(await x.t('#phd .st-run'), /质询 1 4:2\d/); return x;
});
test('一席没答上：只有那一席是「没答上」，别人照写', async (b) => {
  const x = await open(b, { state: 'seatFail' }); await x.studio(); has(await x.member('codex'), /没答上/); has(await x.member('claude'), /读文件/); has(await x.member('antigravity'), /写回答|在写/); for (const e of ['claude', 'antigravity']) hasnt(await x.member(e), /没答上|出错/);
  await x.rec(); const red = await x.page.evaluate(() => [...document.querySelectorAll('#pbd .is-typing')].filter((e) => e.querySelector('.ns-fail')).map((e) => e.querySelector('.msg-name').textContent)); eq(red, ['Codex']); return x;
});
test('核验文献是单独一步，是系统在做：3/9；成员都是等候', async (b) => {
  const x = await open(b, { state: 'verify' }); await x.studio(); const now = await x.t('#insp [aria-current="step"]'); has(now, /核验文献/); has(now, /3\/9/); for (const e of ['claude', 'codex', 'antigravity']) has(await x.member(e), /等候/);
  has(await x.t('#now'), /核验 3\/9/); await x.rec(); has(await x.t('#pbd'), /3\/9/); eq(await x.page.$$eval('#pbd .typing', (l) => l.filter((e) => e.getClientRects().length).length), 0); return x;
});
test('很久没动静：写几分钟，三个点停下来', async (b) => {
  const x = await open(b, { state: 'askQuiet' }); await x.rec(); has(await x.t('#pbd .is-typing'), /5 分钟没动静/); has(await x.t('#now'), /5 分钟没动静/); eq(await x.page.$$eval('#pbd .typing', (l) => l.length), 0); return x;
});
test('手机：旅程每一格的字都写得下，三种语言、最多四轮也一样', async (b) => {
  const cut = (page) => page.evaluate(() => [...document.querySelectorAll('.jr-live :is(.jr-m,.jr-col)')].filter((e) => { const box = (e.closest('.jr-c') || e).getBoundingClientRect(), g = document.createRange(); g.selectNodeContents(e); return [...g.getClientRects()].some((r) => r.width && (r.right > box.right + 1 || r.left < box.left - 1)) || e.scrollWidth > e.clientWidth + 1; }).map((e) => e.textContent));
  let x; for (const [state, lang, rounds, round] of [['cross1', 'zh'], ['cross1', 'en'], ['cross1', 'ko'], ['seatFail', 'zh'], ['agBeside', 'en'], ['cross1', 'zh', 4, 4], ['cross3', 'en', 4], ['cross1', 'en', 4, 4]]) {
    if (x) { await x.ctx.close(); eq(x.errs, []); } x = await open(b, { state, lang, phone: true, w: 390, h: 844 }); if (rounds) x.each((n) => { n.rounds = rounds; if (round) n.round = round; }); await x.rec(); await x.page.waitForFunction((n) => document.querySelectorAll('.jr-live .jr-col').length === n, (rounds || 2) + 2);
    eq(await cut(x.page), [], state + ' ' + lang + ' ' + (rounds || '')); eq(await x.page.evaluate(() => { const g = document.querySelector('.jr-live .jr-grid'); return [document.documentElement.scrollWidth <= innerWidth, g.scrollWidth <= g.clientWidth + 1 || g.scrollWidth + ' > ' + g.clientWidth]; }), [true, true], state + ' ' + lang + ' ' + (rounds || ''));
  }
  return x;
});
test('多久没动静：总览、左栏、右栏、正文写的是同一个数', async (b) => {
  const x = await open(b, { state: 'queued' }), said = {}, all = (t) => [...t.matchAll(/\d+ 分钟没动静/g)].map((m) => m[0]);
  await x.home(); said.总览 = all(await x.t('#ovLive')); await x.rec(x.s.jobs.find((j) => j.now.state === 'running').id); said.左栏 = all(await x.t('#now')); said.正文 = all(await x.t('#pbd')); await x.studio(); said.右栏 = all(await x.t('#hallCast'));
  for (const [k, v] of Object.entries(said)) assert.ok(v.length, k + ' 没有写 ' + JSON.stringify(said)); eq([...new Set(Object.values(said).flat())], ['2 分钟没动静']); return x;
});
test('同一位既在等回答、又有排队的：先说正在等的（C8）；两场都在等，说左栏排在前面的那一场', async (b) => {
  const x = await open(b, { state: 'many' }), say = () => x.t('#hallCast .cast[data-eng="codex"] .say'), first = x.s.jobs[0].id; await x.studio(); eq(await say(), '等候');   // 它主持的那一场排在最前面，小屋里也坐在那一桌
  x.s.jobs = x.s.jobs.filter((j) => j.id !== first); x.live = structuredClone(x.live); delete x.live.jobs[first]; await until(async () => await say() === '等 Claude'); return x;
});
test('右栏：每个小标题离上一张卡一样远，离自己的卡也一样远', async (b) => {
  const x = await open(b, { state: 'cross1' }), p = x.page, seen = [];
  const gaps = () => p.evaluate(() => {
    const all = [...document.querySelectorAll('#insp *')].filter((e) => e.getClientRects().length).map((e) => [e, e.getBoundingClientRect()]);
    return [...document.querySelectorAll('#insp .insp-h')].filter((h) => h.getClientRects().length).map((h) => { const r = h.getBoundingClientRect(), others = all.filter(([e]) => !h.contains(e)).map(([, q]) => q);
      return [Math.round(r.top - Math.max(...others.filter((q) => q.bottom <= r.top + 1).map((q) => q.bottom))), Math.round(Math.min(...others.filter((q) => q.top >= r.bottom - 1).map((q) => q.top)) - r.bottom)]; }); });
  await x.studio(); seen.push(...await gaps()); await x.home(); seen.push(...await gaps()); await x.rec(); seen.push(...await gaps());
  const up = new Set(seen.map((g) => g[0]).filter(Number.isFinite)), down = new Set(seen.map((g) => g[1])); assert.ok(seen.length >= 7 && up.size === 1 && down.size === 1, JSON.stringify(seen)); return x;
});
test('主持人换了人：阶段还叫「总结」，原来那位写「没答上」，接手的在写', async (b) => {
  const x = await open(b, { state: 'modSwap' }); await x.studio(); has(await x.member('antigravity'), /没答上/); has(await x.member('claude'), /读文件/); has(await x.t('#now'), /7:0\d 总结/); await x.rec(); has(await x.t('#phd .st-run'), /^总结 7:0\d$/); has(await x.t('#phd'), /接手/); return x;
});
test('主持人在写的是总结：左栏、右栏、旅程都不说成「写回答」', async (b) => {
  const x = await open(b, { state: 'early' }), mod = x.s.jobs.find((j) => j.now?.phase === 'summary').now.seats.find((s) => s.role === 'mod').id;
  await x.rec(); for (const at of ['#now', '#insp', '#pbd']) hasnt(await x.t(at), /写回答/); has(await x.t('#now') + await x.t('#pbd'), /写总结/);
  await x.studio(); has(await x.member(mod), /写总结/); return x;
});
test('左栏、总览、轨道的秒表共用一只钟：同一刻跳；没有正在进行的就不走', async (b, empty) => {
  const x = await open(b, { state: 'cross1' }), p = x.page, beatsOf = (q) => q.evaluate(() => [...beats.values()].filter((ms) => ms === 1000).length);
  await x.home(); eq(await beatsOf(p), 1); await x.rec(); eq(await beatsOf(p), 1);
  await x.studio(); await p.click('[data-act=studio-mode][data-mode=rhythm]'); await p.waitForSelector('.dv-rhythm .rh-tm', { state: 'attached', timeout: 15000 }); eq(await beatsOf(p), 1);
  // 左栏和轨道上的秒表在同一批里改：分开两只钟时，永远不会落在同一批
  const together = await p.evaluate(() => new Promise((done) => {
    let n = 0; const at = (e, sel) => e.nodeType === 1 && !!e.closest(sel);
    const ob = new MutationObserver((list) => { if (list.some((m) => at(m.target, '#now [data-el]')) && list.some((m) => at(m.target, '.rh-tm'))) n++; });
    for (const el of [document.querySelector('#now'), document.querySelector('.dv-rhythm')]) ob.observe(el, { childList: true, subtree: true });
    setTimeout(() => { ob.disconnect(); done(n); }, 4200);
  }));
  assert.ok(together >= 2, '左栏和轨道同一刻跳了 ' + together + ' 次');
  await x.home(); eq(await beatsOf(p), 1); const y = await open(empty, {}); await y.home(); eq(await beatsOf(y.page), 0);
  eq(y.errs, []); return x;
});
test('提前收尾：旅程只写真的进行过的轮数', async (b) => {
  const x = await open(b, { state: 'early' }); await x.rec(); const jr = await x.t('#pbd .jr'); has(jr, /质询 1 轮/); hasnt(jr, /质询 4|质询 2/); return x;
});
test('没答完的辩论：说是谁、为什么，不写席位和型号', async (b) => {
  const x = await open(b, { state: 'debPartial' }); await x.rec(); has(await x.t('#pbd .errbox'), /出错：Codex · 调用超过 600 秒没有返回/); has(await x.t('#recordTrail'), /退回 · Codex · 调用超过 600 秒/); has(await x.t('#phd .pmeta'), /出错 · 质询 1/); return x;
});
test('42 种状态逐一换过去：哪里都没有原始标签、第 0 轮和漏出来的 undefined', async (b) => {
  const x = await open(b, { alone: true }), p = x.page, bad = [], seen = async (name, where) => { const t = await x.t('.app'), m = t.match(/undefined|NaN|\[object|null|第 0 轮|（订阅）|(gpt|gemini|claude-opus)-\d[\w.-]*|· (medium|xhigh|high|max)\b/); if (m) bad.push(`${name} ${where}：…${t.slice(Math.max(0, m.index - 30), m.index + 40)}…`); };
  await p.evaluate(() => { select({ type: 'studio' }, true); }); await p.waitForSelector('#hallCast .cast', { timeout: 20000 });
  for (const name of Object.keys(FX.states)) {
    x.set(name); await p.evaluate(async () => { select({ type: 'studio' }, true); await refreshNow(); await pollActivity(true); }); const id = x.s.jobs[0]?.id; await until(() => p.evaluate((k) => k ? M.recs.has(k) : true, id)); await sleep(150); await seen(name, '工作室');
    if (id) { await p.evaluate((k) => { openRecord(k, true); }, id); await until(() => p.evaluate((k) => OPEN?.key === k && document.querySelector('#pbd').textContent.length > 20, id)); await sleep(150); await seen(name, '记录'); }
    await x.home(); await seen(name, '总览');
  }
  eq(bad, []); return x;
});
test('单问进行时，页头不写原始标签', async (b) => { const x = await open(b, { state: 'askRun' }); await x.rec(); const t = await x.t('#phd .st-run'); has(t, /作答 1:3\d/); hasnt(t, /等待|opus|订阅/); return x; });
test('打开正在进行的辩论：停在最上面，旅程看得见，正在写的那一格在动', async (b) => {
  const x = await open(b, { state: 'cross3' }); await x.rec(); const r = await x.page.evaluate(() => { const b = document.querySelector('#pbd'), j = b.querySelector('.jr')?.getBoundingClientRect(); return { top: b.scrollTop, seen: !!j && j.top >= b.getBoundingClientRect().top - 1 && j.bottom <= innerHeight, moving: b.querySelectorAll('.jr').length && b.querySelector('.jr').getAnimations({ subtree: true }).length }; });
  eq([r.top, r.seen], [0, true]); assert.ok(r.moving > 0); return x;
});

test('辩论里的发言：气泡上下留白一样，移上去才出现的复制点得到；有时间的那一行照旧', async (b) => {
  const x = await open(b, { state: 'cross3' }), p = x.page; await x.rec();
  const gaps = (sel) => p.$$eval(sel, (l) => l.map((e) => { const k = e.getBoundingClientRect(), t = [...e.querySelectorAll('.bubble-body p')]; return [t[0].getBoundingClientRect().top - k.top, k.bottom - t.at(-1).getBoundingClientRect().bottom]; }));
  const said = await gaps('#pbd .msg-ai:not(.is-typing) .bubble'); assert.ok(said.length >= 3); for (const [top, bottom] of said) assert.ok(Math.abs(top - bottom) <= 3, `上 ${top} 下 ${bottom}`);
  const copy = p.locator('#pbd .msg-ai:not(.is-typing) .bubble-copy').first(); eq(await copy.evaluate((e) => getComputedStyle(e).opacity), '0'); await p.locator('#pbd .msg-ai:not(.is-typing) .bubble').first().hover(); await sleep(300); eq(await copy.evaluate((e) => getComputedStyle(e).opacity), '1');
  await copy.click(); eq(await p.evaluate(() => navigator.clipboard.readText()), SAYS[0]); const [[, mine]] = await gaps('#pbd .msg-me .bubble'); assert.ok(mine > 36, '提问那一行有时间：' + mine); return x;
});
test('接着跑、重答没答上的那一席：旅程写它在写，不把上次的报错当成发言', async (b) => {
  for (const round of [1, 0]) {
    const tail = `\n## 第 ${round} 轮 · ${round ? '交叉质询' : '独立作答'} · 部分完成\n\n### 甲（Claude · opus）\n\n${SAYS[0]}\n\n### 乙（Codex · 5.6）\n\n⚠ 等了 20 分钟没有收到回答，可能是网络断了；已经写下的内容没有收到。\n`;   // 没答上的那一轮留在记录里，等重答完才换掉
    const x = await open(b, { state: 'resumed', tail }); if (!round) x.each((n) => { n.phase = 'open'; n.round = 0; }); await x.rec();
    const at = () => x.page.evaluate(() => [...document.querySelectorAll('.jr-live .jr-c[data-st]:not(.jr-sum), .jr-live .jr-c:not([data-st]):not(.jr-todo)')].map((e) => [e.style.gridRow[0], e.textContent.trim(), !!e.querySelector('.lv-flow')]));
    await until(async () => (await at()).length > 1); const cells = (await at()).filter(([row]) => row === '3'), now = cells.at(-1);
    assert.match(now[1], /在写|查资料|搜索/, `第 ${round} 轮：` + JSON.stringify(cells)); assert.doesNotMatch(now[1], /字/, `第 ${round} 轮：` + JSON.stringify(cells)); eq(now[2], true);
    const board = () => x.page.$$eval('#pbd .is-typing[data-k]', (l) => l.map((e) => e.dataset.k).join()); await until(async () => await board() === 'b', 6000);   // 上次交过的发言在上面，底下只画重答的
    const first = (await at()).filter(([row]) => row === '2').at(-1); assert.match(first[1], new RegExp(SAYS[0].length + ' 字|已交稿')); eq(x.errs, []); if (round) await x.ctx.close(); else return x;
  }
});
/* 实时活动每秒一份、面板数据.js 每两秒一份：前一份已经说结束、后一份还写着进行中的那一两秒 */
for (const [end, said] of [['done', '完成'], ['stopped', '已停止'], ['error', '出错']]) test(`刚${said}、记录还没跟上的那一两秒：哪里都不再说在写，总览也不出错`, async (b) => {
  for (const state of ['askRun', 'cross3', 'sum']) {
    const x = await open(b, { state, alone: true }), p = x.page, id = x.s.jobs[0].id, over = () => { x.live = structuredClone(x.live); for (const j of Object.values(x.live.jobs)) { j.now.state = end; j.now.since = FX.t + 5; if (end === 'done') for (const s of j.now.seats) s.state = 'done'; } };
    await x.home(); has(await x.t('#now'), /1 进行|正在会商/); over(); await until(async () => !/1 进行|正在会商/.test(await x.t('#now')), 5000);   // 总览页左栏那一行收起来，不报错
    await until(async () => !/在写|正在回答/.test(await x.t('#ovLive')), 2500); await x.studio(); for (const e of ['claude', 'codex', 'antigravity']) hasnt(await x.member(e), /在写|读文件|查资料|写回答/, `${state} 右栏 ${e}`);
    await x.rec(id); hasnt(await x.t('#pbd'), /正在回答|在写/, state + ' 正文'); eq(await p.$$eval('#pbd .typing, #pbd .lv-flow', (l) => l.filter((e) => e.getClientRects().length).length), 0, state + ' 三个点停了'); hasnt(await x.t('#now'), /在写/); eq(x.errs, []); if (state !== 'sum') await x.ctx.close(); else return x;
  }
});
test('断线满一分钟：画面还停在断开的那一刻，不退回更旧的那份', async (b) => {
  const x = await open(b, { state: 'askQuiet' }), p = x.page; await x.rec(); has(await x.t('#pbd .is-typing'), /5 分钟没动静/); x.down = true;
  await p.evaluate(() => { NowState.Feed.last -= 20000; }); await until(() => p.$('#feedBar[data-on]'), 9000); const was = await x.t('#pbd .is-typing'); await p.evaluate(() => { activityAt -= 65000; NowState.Feed.last -= 65000; });   // 又过了 65 秒：停住的那一刻不变
 
  await sleep(2500); has(await x.t('#pbd .is-typing'), /分钟没动静/); eq((await x.t('#pbd .is-typing')).replace(/\d+:\d\d(:\d\d)?/, ''), was.replace(/\d+:\d\d(:\d\d)?/, '')); eq(await p.$$eval('#pbd .typing', (l) => l.length), 0); return x;
});
test('网页打得开、数据却没人更新了：写「停在」最后核对的那一刻', async (b) => {
  const x = await open(b, { state: 'cross1', age: 90, live: false }), p = x.page, bar = () => p.$('#feedBar[data-on]'); await until(bar, 9000);   // 打开时就已经一分半没人更新
  const at = await p.evaluate(() => Date.now() - NowState.Feed.last); assert.ok(at > 85000 && at < 120000, '停在的时刻不对：' + at); x.age = 1; await until(async () => !(await bar()), 9000);
  x.age = 30; await sleep(6000); assert.ok(!(await bar()), '刚停几秒不急着说'); await until(bar, 15000); return x;
});
test('窗口头像上没有像「在线」的圆点：代表色是左边一道色条（D19）', async (b) => {
  const x = await open(b, {}), l = await x.page.$$eval('#navlist .ph .pic', (list) => list.map((e) => { const c = getComputedStyle(e, '::after'); return { w: parseFloat(c.width), h: parseFloat(c.height), left: parseFloat(c.left), color: c.backgroundColor }; }));
  assert.ok(l.length >= 3 && l.every((q) => q.w <= 3 && q.h >= 16 && q.left < 0) && new Set(l.map((q) => q.color)).size >= 3, JSON.stringify(l)); return x;
});
/* ==================== 交给 Muse ==================== */
test('交出去以后：左栏、右栏、话题最下面都看得到 Muse，交的人写「等 Muse」', async (b) => {
  const x = await open(b, { state: 'museWait', ls: { 'council.museSent': JSON.stringify([{ at: Date.now() - 260000, topic: '南窗遮阳与眩光', text: '请接着做：复核三个测点。' }]) } }), p = x.page; await x.studio();
  has(await x.t('#now'), /南窗遮阳与眩光.*4 分钟.*已交出/); hasnt(await x.t('#now'), /现在空闲/); has(await x.member('claude'), /等 Muse/); has(await x.member('muse'), /已交出.*4 分钟/);
  await x.topic(); const t = await x.t('#pbd'); has(t, new RegExp('已交给 Muse ' + stamp(x.s.guests[0].since * 1000).slice(11, 16))); has(t, /带回/); assert.ok(t.lastIndexOf('已交给 Muse') > t.lastIndexOf('建议拆成两句'), '接在时间线最后');
  await p.click('#pbd button:has-text("再复制一次")'); eq(await p.evaluate(() => navigator.clipboard.readText()), '请接着做：复核三个测点。'); return x;
});
test('正在写回、超过一小时：说法和记号都不一样；超过一小时的不再算「在外」', async (b) => {
  const x = await open(b, { state: 'museWriting' }); await x.topic(); has(await x.t('#now'), /正在写回/); has(await x.t('#pbd'), /正在写回/); const mark = () => x.page.$eval('#now .ns-mark', (e) => e.className); const w = await mark();
  x.set('museLate'); await until(async () => /还没带回/.test(await x.t('#now'))); has(await x.t('#pbd'), /还没带回 1 小时 15 分/); assert.notEqual(await mark(), w); await x.studio(); hasnt(await x.member('claude'), /等 Muse/); has(await x.member('muse'), /还没带回/); return x;
});
test('带回来了：话题排到最前，带没看过的点；看到那张卡就算看过，这台电脑上留的那段话也清掉', async (b) => {
  const x = await open(b, { state: 'museWait', ls: { 'council.museSent': JSON.stringify([{ at: Date.now() - 260000, topic: '南窗遮阳与眩光', text: '请接着做' }]) } }), p = x.page;
  x.set('museBack'); await until(async () => /已带回/.test(await x.t('#now'))); await until(() => p.$('#navlist [data-unread="1"]')); const row = () => p.$$eval('#navlist [data-unread="1"]', (l) => l.map((e) => e.innerText.replace(/\s+/g, ' '))); has((await row()).join(), /南窗遮阳与眩光/);
  has(await p.$eval('#navlist .ph', (e) => e.innerText), /遮阳实验/); await x.topic(); has(await x.t('#pbd'), /三个点都复核了/); await until(() => x.log.some((l) => l[0] === 'seen' && l[1].ids.includes('ret-h1'))); await until(async () => !(await p.$('#navlist [data-unread="1"]')));
  await until(async () => !/请接着做/.test(await p.evaluate(() => localStorage.getItem('council.museSent') || ''))); return x;
});
test('直接交给 Muse、没有提问过的话题：带回来排在列表最前，算进未读，看过以后不跳走', async (b) => {
  const x = await open(b, { state: 'museWait', solo: true, alone: true }), p = x.page, first = () => p.$eval('#navlist > *', (e) => (e.dataset.unread ? '● ' : '') + e.innerText.replace(/\s+/g, ' ').trim()); has(await first(), /^# 南窗遮阳与眩光 .*已交出/);
  x.set('museBack'); await until(async () => /^● # 南窗遮阳与眩光 .*已带回/.test(await first())); has(await x.t('#nfil'), /未读 1/); await p.click('#nfil [data-f="unread"]'); await sleep(200); eq(await p.$$eval('#navlist .it', (l) => l.length), 1);
  await p.click('#navlist .it'); await until(async () => /三个点都复核了/.test(await x.t('#pbd'))); await until(async () => !/^●/.test(await first())); has(await first(), /^# 南窗遮阳与眩光 .*已带回/); await p.click('#nfil [data-f="all"]'); await sleep(200); has(await first(), /^# 南窗遮阳与眩光 .*已带回/); return x;
});
test('小屋拿到的数据：满一小时还没带回的在名单里、不坐桌边；结束的那一场说得出是谁没答上', async (b) => {
  const x = await open(b, { state: 'museLate', alone: true }), p = x.page, hall = () => p.evaluate(() => { const h = hallState(); return { guests: h.guests.map((g) => g.id + ' ' + g.state), table: h.members, ended: h.finished.map((f) => [f.state, f.now?.failed]), recent: h.recent?.now?.failed }; });
  const late = await hall(); eq(late.guests, ['muse late']); eq(late.table.includes('muse'), false);
  x.set('museWait'); await until(async () => (await hall()).guests[0] === 'muse out'); eq((await hall()).table.includes('muse'), true);
  x.set('debPartial'); await until(async () => (await hall()).ended.length); const h = await hall(); eq(h.ended, [['error', ['codex']]]); eq(h.recent, ['codex']); return x;
});
test('没能收回：写「没有收回」、为什么、文件在哪，哪里都不说带回了', async (b) => {
  const x = await open(b, { state: 'museWait', mode: 'rhythm' }), p = x.page; x.set('museFail'); await until(async () => /没有收回/.test(await x.t('#now'))); hasnt(await x.t('body'), /已带回|带回结论/);
  has(await x.t('#navlist'), /南窗遮阳与眩光 .*没有收回/); await x.topic(); const t = await x.t('#pbd'); has(t, /Muse \d\d:\d\d 没有收回 回答文件超过 20000 字，没有读取/); hasnt(t, /Roundbench/); await p.click('#pbd button:has-text("复制文件路径")'); eq(await p.evaluate(() => navigator.clipboard.readText()), x.s.returns[0].path); return x;
});
test('话题被删：Muse 安静地离开，轨道和左栏都不说带回', async (b) => {
  const x = await open(b, { state: 'museWait', mode: 'rhythm' }), p = x.page; await p.evaluate(() => { select({ type: 'studio' }, true); }); await until(async () => /Muse/.test(await x.t('#pane')), 9000);
  x.s.guests = []; x.live = { ...x.live, guests: [] }; let said = ''; for (let i = 0; i < 28; i++) { said += await x.t('#now, #pane, #insp'); await sleep(500); } hasnt(said, /已带回|带回结论/); has(await x.t('#now'), /现在空闲/); return x;
});
test('名单缺了一帧又回来：真带回时照样停五秒说「已带回」（C9）', async (b) => {
  const x = await open(b, { state: 'museWait' }); await x.studio(); has(await x.t('#now'), /已交出/);
  const live = x.live, g = x.s.guests; x.s.guests = []; x.live = { ...live, guests: [] }; await sleep(4500); x.s.guests = g; x.live = live; await sleep(4500); has(await x.t('#now'), /已交出/); x.set('museBack'); await until(async () => /已带回/.test(await x.t('#now'))); await sleep(2500); has(await x.t('#now'), /已带回/); await until(async () => /现在空闲/.test(await x.t('#now')), 6000); return x;
});
test('从小窗点 Muse 那一行（#job=topic-…）打开的是话题', async (b) => { const x = await open(b, { state: 'museWait', hash: '#job=topic-' + encodeURIComponent(KEY) }); await until(async () => /跳步/.test(await x.t('#pbd'))); has(await x.t('#phd h2'), /南窗遮阳与眩光/); return x; });

/* ==================== 页面怎么动 ==================== */
test('总览页：左栏那块收成一行，点一下到主区；换页时五个导航按钮一个像素都不动', async (b) => {
  const x = await open(b, { state: 'many' }), p = x.page, pos = () => p.$$eval('#views button', (l) => l.map((e) => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }));
  await x.rec(); const a = await pos(), full = await p.$eval('#now', (e) => e.offsetHeight); await x.home(); const c = await pos(), one = await p.$eval('#now', (e) => [e.offsetHeight, e.querySelectorAll('button').length]); eq(c, a); assert.ok(one[0] <= 40 && one[1] === 1 && full > 150, `${full} → ${one}`); has(await x.t('#now'), /正在会商 3 进行 · 1 排队/);
  await p.click('#now button'); eq(await p.evaluate(() => !!document.activeElement.closest('#ov')), true); await x.studio(); eq(await pos(), a); return x;
});
test('停在最底下，新发言来了跟到底；停在中间就不动（C10）', async (b) => {
  const x = await open(b, { state: 'cross1' }), p = x.page; x.more = 2; await x.rec(); const gap = () => p.$eval('#pbd', (e) => e.scrollHeight - e.scrollTop - e.clientHeight), h = () => p.$eval('#pbd', (e) => e.scrollHeight);
  const say = async () => { const was = await h(); x.more++; x.stamp = stamp(Date.now() + x.more * 1000); for (const j of x.s.jobs) j.updated = x.stamp; await until(async () => await h() > was + 100, 12000); await sleep(200); };
  await p.$eval('#pbd', (e) => { e.scrollTop = 1e6; }); await sleep(200); assert.ok(await gap() < 3); await say(); assert.ok(await gap() < 8, '离最底下 ' + await gap());
  await p.$eval('#pbd', (e) => { e.scrollTop = 300; }); await say(); eq(await p.$eval('#pbd', (e) => e.scrollTop), 300); return x;
});
test('答案到了：没变的提问不再重新淡入一遍', async (b) => {
  const x = await open(b, { state: 'askRun' }), p = x.page; await x.rec(); await sleep(500); await p.evaluate(() => { began.length = 0; }); const j = x.s.jobs[0]; Object.assign(j, { state: 'done', finished: stamp(Date.now()), updated: stamp(Date.now()), seconds: 95, now: { ...j.now, state: 'done', phase: null, seats: [] } }); x.live = { ...x.live, jobs: {} };
  await until(async () => /0\.75 米/.test(await x.t('#pbd')), 12000); await sleep(400); eq(await p.evaluate(() => began.filter(([n, , e]) => n === 'msgIn' && e.closest?.('.msg-me')).length), 0); return x;
});
test('刚结束的那一场在左栏打个勾停一会儿再收起，列表滑上去不跳', async (b) => {
  const x = await open(b, { state: 'askRun' }), p = x.page; await x.rec(); const top = () => p.$eval('.nav', (e) => e.getBoundingClientRect().top), a = await top(), j = x.s.jobs[0]; Object.assign(j, { state: 'done', finished: stamp(Date.now()), updated: stamp(Date.now()), seconds: 95, now: { ...j.now, state: 'done', phase: null, seats: [] } }); x.live = { ...x.live, jobs: {} };
  await until(() => p.$('#now .ns-done')); eq(await top(), a); const at = []; const t = Date.now(); while (Date.now() - t < 6000) { at.push(await top()); await sleep(16); if (at.at(-1) < a - 10 && at.length > 6 && at.slice(-6).every((v) => v === at.at(-1))) break; }
  const steps = [...new Set(at)]; assert.ok(steps.length >= 4 && at.at(-1) < a - 10, '分几步滑上去：' + steps.map(Math.round)); return x;
});
test('一直在动的只有 transform 和 opacity，由一只钟拨，踩在同一个拍子上', async (b) => {
  const x = await open(b, { state: 'cross1' }); await x.rec(); await sleep(400); const l = await x.loops(); assert.ok(l.length >= 4, '有东西在动'); eq(l.filter((a) => a.props.some((k) => k !== 'transform' && k !== 'opacity')), []); eq(new Set(l.map((a) => a.at)).size, 1); eq(l.filter((a) => a.free).length, 0);
  eq(l.filter((a) => /ns-beat/.test(a.on)).length <= 3, true); return x;
});
test('左下角的绿点不一直动：对上数据荡开一圈，半分钟内不再动', async (b) => {
  const x = await open(b, {}), p = x.page; await until(() => p.$('#live.ok i')); const n = () => p.evaluate(() => document.querySelector('#live i').getAnimations({ subtree: true }).filter((a) => a.playState === 'running').length);
  await until(async () => (await n()) === 0, 6000); let again = 0; for (let k = 0; k < 40; k++) { again += await n(); await sleep(100); } eq(again, 0); return x;
});
test('系统开了「减少动态」：一个一直在动的都没有（C4）', async (b) => { const x = await open(b, { state: 'many', reduce: true }); await x.rec(); eq(await x.loops(), []); await x.home(); eq(await x.loops(), []); return x; });
test('琉璃主题：「没有读到数据」的叹号看得清（C5）', async (b) => {
  const x = await open(b, { theme: 'glass', down: true }); await until(async () => /没有读到会商数据/.test(await x.t('#pane, #nav, .nav')), 20000); const r = await x.page.evaluate(() => { const e = [...document.querySelectorAll('.notice .ic, .empty .ic')].find((e) => e.textContent.trim() === '!'), s = getComputedStyle(e), c = document.createElement('canvas').getContext('2d', { willReadFrequently: true }), rgb = (v) => { c.fillStyle = '#fff'; c.fillRect(0, 0, 1, 1); c.fillStyle = v; c.fillRect(0, 0, 1, 1); return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3); }, lum = (v) => rgb(v).map((n) => (n /= 255) <= .03928 ? n / 12.92 : ((n + .055) / 1.055) ** 2.4).reduce((s, n, i) => s + n * [.2126, .7152, .0722][i], 0), a = lum(s.color), d = lum(s.backgroundColor); return (Math.max(a, d) + .05) / (Math.min(a, d) + .05); }); assert.ok(r >= 4.5, '对比度 ' + r.toFixed(2)); return x;
});
test('手机「异常」筛选里收起一个窗口，它的异常数还在（C11）', async (b) => {
  const x = await open(b, { state: 'askErr', w: 390, h: 844, phone: true }), p = x.page; await p.click('#nfil [data-f="issue"]'); await sleep(200); const n = () => p.$eval('#navlist .ph', (e) => e.querySelector('.pst')?.textContent); const a = await n(); assert.ok(+a > 0); await p.click('#navlist .ph'); await sleep(200); eq(await n(), a); return x;
});

/* ==================== 读数据、核对 ==================== */
test('正在读的时候要求「立刻刷新」：读完马上再读一次（C6）', async (b) => {
  const x = await open(b, {}), p = x.page, data = () => x.hits.filter((h) => h[0] === 'data'); x.slow = 1300; const n = data().length; await until(() => data().length > n); await p.evaluate(() => { refreshNow(); }); const cur = data().at(-1); await until(() => cur[2]); x.slow = 0; await sleep(500); const next = data()[data().indexOf(cur) + 1]; assert.ok(next && next[1] - cur[2] < 400, '下一次读在 ' + (next ? next[1] - cur[2] : '—') + ' 毫秒后'); return x;
});
test('提交后核对：回执还停在「已创建」，但那件事已经在跑，就算交上了（C7）', async (b) => {
  let id = ''; const x = await open(b, { reply: { ask: (r, body) => { id = body.request_id || id; return r.abort(); }, request: (r) => { id = new URL(r.request().url()).searchParams.get('id'); return json(r, { request_id: id, state: 'partial', result: { ok: true, state: 'created', id: '2026-new' } }); } } });
  x.extra = (d) => { d.jobs = [{ id: '2026-new', kind: 'ask', state: 'running', title: '再问一次', engines: ['claude'], labels: ['Claude · opus'], started: stamp(Date.now()), updated: stamp(Date.now()), source: 'Codex' }, ...d.jobs]; };
  await until(() => x.page.evaluate(() => D.jobs.some((j) => j.id === '2026-new'))); eq(await x.page.evaluate(() => api('/api/ask', { q: '再问一次', target: 'claude' }, 900).then((r) => r, (e) => e.message)), { ok: true, id: '2026-new' }); return x;
});

(async () => {
  const gallery = await preview('gallery'), empty = await preview('empty');
  browser = await chromium.launch({ channel: 'chrome', headless: true }); let bad = 0, n = 0;
  for (const [name, fn] of cases) {
    if (only && !name.includes(only)) continue; n++; let x;
    try { x = await fn(gallery, empty); eq(x.errs, []); console.log('ok   ' + name); }
    catch (e) { bad++; console.log('FAIL ' + name + '\n     ' + String(e.stack || e).split('\n').slice(0, 9).join('\n     ')); }
    if (x && shotsAt) { fs.mkdirSync(shotsAt, { recursive: true }); await x.page.screenshot({ path: path.join(shotsAt, String(n).padStart(2, '0') + '.png') }).catch(() => {}); }
    for (const c of browser.contexts()) await c.close();
  }
  await browser.close(); console.log(`${n - bad}/${n} 通过`); cleanup(); process.exit(bad ? 1 : 0);
})().catch((e) => { console.error(e); cleanup(); process.exit(1); });
