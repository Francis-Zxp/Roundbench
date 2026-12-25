// 小屋测试共用：把 tests/fixtures/now/states.json 里的一种状态变成小屋吃的那份数据（和面板的 hallState() 同形，另外带上 now、guests、returns），
// 起一个只用虚构数据的预览服务，用无头 Chrome 打开面板的工作室页，把数据换成指定的状态。给 studio_now.cjs 和截图脚本用。
const fs = require('fs'), os = require('os'), path = require('path');
const { spawn } = require('child_process');
const root = path.resolve(__dirname, '../..');
const FILE = JSON.parse(fs.readFileSync(path.join(__dirname, 'now', 'states.json'), 'utf8'));
const TEAM = ['claude', 'codex', 'antigravity'];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/* 例子里的时间都以 t 为「现在」：秒数和「年-月-日 时:分:秒」一起平移到真的现在 */
const two = (n) => String(n).padStart(2, '0');
const stamp = (d) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}`;
function shift(x, by) {
  if (typeof x === 'number') return x > 1.7e9 && x < 1.9e9 ? x + by : x;
  if (typeof x === 'string') return /^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(x) ? stamp(new Date(+new Date(x.replace(' ', 'T')) + by * 1000)) : x;
  if (Array.isArray(x)) return x.map((v) => shift(v, by));
  if (x && typeof x === 'object') return Object.fromEntries(Object.entries(x).map(([k, v]) => [k, shift(v, by)]));
  return x;
}
const ms = (s) => (s ? +new Date(String(s).replace(' ', 'T')) : NaN);
const isMember = (e) => TEAM.includes(e) || e === 'muse';
function jobOf(r, more) {
  const d = r.progress_detail || {}, m = /第 (\d+) 轮/.exec(r.progress || ''), round = Number.isInteger(d.round) ? d.round : m ? +m[1] : 0, stage = d.stage || (/主持/.test(r.progress || '') ? 'summary' : /核验/.test(r.progress || '') ? 'verify' : '');
  return { id: r.id, kind: r.kind === 'ask' ? 'ask' : 'debate', state: r.state === 'queued' ? 'queued' : 'running', title: r.title, thread: r.thread || '', engines: r.engines || [], mod: r.moderator_engine || null,
    sender: isMember(r.asker) ? r.asker : null, agStarting: !!r.ag_starting, progress: r.progress || '', progressText: r.progress || '', phase: stage === 'summary' || stage === 'verify' ? stage : round >= 1 ? 'round' : 'opening',
    ...(r.queue ? { queue: r.queue } : {}), round, started: ms(r.started), more, ...(r.verify_counts ? { verifyCounts: r.verify_counts } : {}), ...(r.now ? { now: r.now } : {}) };
}
const ended = (r) => ({ id: r.id, state: r.state, result_version: r.result_version, kind: r.kind === 'ask' ? 'ask' : 'debate', title: r.title, thread: r.thread || '', sender: isMember(r.asker) ? r.asker : null, engines: r.engines || [], mod: r.moderator_engine || null,
  verifyCounts: r.verify_counts || null, ...(r.now ? { now: r.now } : {}) });

/** 一种状态 → 小屋的数据。bare = true 时去掉 now（旧后端的样子）；at 是「现在」的毫秒 */
function hall(key, { at = Date.now(), bare = false, extra = {} } = {}) {
  const S = FILE.states[key]; if (!S) throw Error('没有这种状态：' + key);
  const v = shift(S, at / 1000 - FILE.t), rows = v.jobs || [], live = {}, ag = v.antigravity || {};
  for (const [id, j] of Object.entries((v.live && v.live.jobs) || {})) live[id] = { seats: j.seats || {}, act: j.act || {}, flow: j.flow || [], ...(j.now && !bare ? { now: j.now } : {}) };
  const run = rows.filter((r) => r.state === 'running' || r.state === 'queued'), rest = rows.filter((r) => !run.includes(r));
  run.sort((a, b) => (a.state === 'queued') - (b.state === 'queued') || String(b.started).localeCompare(String(a.started)));
  const jobs = run.map((r, i) => jobOf(r, i ? 0 : run.length - 1)), last = rest[0] || null, guests = v.guests || [];
  if (bare) for (const j of jobs) delete j.now;
  const members = [...TEAM, ...new Set(guests.map((g) => g.id))], engines = {};
  for (const e of members) engines[e] = { st: 'idle', say: '', jobs: [], model: '', modelLive: false, modelDefault: '', quota: null };
  const starting = !!ag.starting || jobs.some((j) => j.agStarting), failed = !!(ag.start_error || ag.start_error_code);
  if (starting) Object.assign(engines.antigravity, { st: 'starting', say: '正在启动 Antigravity' });
  else if (failed) Object.assign(engines.antigravity, { st: 'startError', say: '没找到 Antigravity' });
  else if (ag.running === false) Object.assign(engines.antigravity, { st: 'off', say: '应用没开' });
  const terminal = last && (last.state === 'done' || last.state === 'error') ? ended(last) : null;
  if (terminal && bare) delete terminal.now;
  return Object.assign({ now: at, lang: 'zh', weather: { kind: 'clear' }, members, guests, returns: v.returns || [], engines, jobs, job: jobs[0] || null, live, recent: jobs.length ? null : terminal,
    finished: terminal ? [{ ...terminal, at: ms(last.finished || last.updated) }] : [], unread: [], unreadCount: 0, today: 5, archiveCount: 128, agOff: ag.running === false && !starting && !failed,
    last: last ? { id: last.id, title: last.title, state: last.state, result_version: last.result_version } : { id: 'old', title: '上一场的题目', state: 'done', result_version: 'x' } }, extra);
}

/* ───────── 预览服务和浏览器 ───────── */
function playwright() { try { return require(process.env.PLAYWRIGHT_PATH || 'playwright').chromium; } catch { return null; } }
/* 端口由系统随机给，偶尔会落在 Chrome 不肯打开的那几个上（比如 5060）：换一个再来 */
const UNSAFE = new Set([1719, 1720, 1723, 2049, 3659, 4045, 4190, 5060, 5061, 6000, 6566, 6665, 6666, 6667, 6668, 6669, 6679, 6697, 10080]);
async function serve() {
  for (let i = 0; ; i++) { const v = await serveOnce(); if (!UNSAFE.has(+new URL(v.base).port) || i > 8) return v; v.close(); }
}
async function serveOnce() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'council-studio-')), home = path.join(tmp, 'home');
  fs.cpSync(path.join(__dirname, 'panel-v4'), home, { recursive: true });
  const server = spawn('python', ['-B', '-X', 'utf8', path.join(home, 'serve.py'), 'gallery'], { cwd: root, windowsHide: true, stdio: 'ignore',
    env: { ...process.env, COUNCIL_PREVIEW_PORT: '0', COUNCIL_LIVE_HOME: home, COUNCIL_PREVIEW_WEATHER: 'clear', COUNCIL_PREVIEW_AGENTS: TEAM.join(',') } });
  const close = () => { try { if (server.exitCode === null) server.kill(); } catch {} try { fs.rmSync(tmp, { recursive: true, force: true }); } catch {} };
  process.on('exit', close);
  const file = path.join(home, 'port');
  for (let i = 0; i < 300; i++) {
    if (server.exitCode !== null) throw Error('预览服务提前退出 ' + server.exitCode);
    if (fs.existsSync(file) && /^\d+$/.test(fs.readFileSync(file, 'utf8').trim())) return { base: 'http://127.0.0.1:' + fs.readFileSync(file, 'utf8').trim(), close };
    await sleep(100);
  }
  throw Error('预览服务没有就绪');
}
/* gpu：真显卡（对图、量帧率）；默认软件渲染，哪台电脑上都跑得动 */
const GL = { gpu: ['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist'], soft: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] };

/* STUDIO_OLD=<目录>：换上另一份「场景/」「语言/工作室.js」，用来证明同一条测试在改之前是不过的 */
const OLD = process.env.STUDIO_OLD ? Object.fromEntries(['场景/工作室.js', '场景/对话线.js', '场景/小家伙.js', '场景/房间-材质.js', '语言/工作室.js'].map((f) => ['面板素材/' + f, fs.readFileSync(path.join(process.env.STUDIO_OLD, f), 'utf8')])) : null;

/** 打开工作室页，数据一直是 feed。files：{ '面板素材/场景/工作室.js': '换上的内容' }，用来和改之前的比 */
async function open(browser, base, { theme = 'light', lang = 'zh', w = 1440, h = 900, dpr = 1, reduce = false, files = null, state = 'agOff', quiet = true, init = null } = {}) {
  if (OLD) files = { ...OLD, ...files };
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: dpr, reducedMotion: reduce ? 'reduce' : 'no-preference' });
  await ctx.addInitScript(([t, l]) => { try { localStorage.setItem('council.theme4', t); localStorage.setItem('council.lang', l); localStorage.setItem('council.studioMode', 'room'); } catch {} }, [theme, lang]);
  if (init) await ctx.addInitScript(init);
  const page = await ctx.newPage(); page.errs = [];
  page.on('pageerror', (e) => page.errs.push('pageerror ' + e.message));
  page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) page.errs.push(m.text()); });
  if (files) await page.route((u) => Object.hasOwn(files, decodeURIComponent(u.pathname).slice(1)), (r) => r.fulfill({ body: files[decodeURIComponent(new URL(r.request().url()).pathname).slice(1)], contentType: (/\.html$/i.test(new URL(r.request().url()).pathname) ? 'text/html' : 'text/javascript') + '; charset=utf-8' }));
  if (quiet) await page.route('**/api/live', (r) => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ t: Date.now() / 1000, jobs: {}, guests: [], returns: [] }) }));
  await page.goto(base + '/%E9%9D%A2%E6%9D%BF.html');
  await page.waitForFunction(() => typeof M !== 'undefined' && !!M, null, { timeout: 20000 });
  await page.evaluate((s) => { window.__feed = s; window.hallState = () => ({ ...window.__feed, lang: LANG() }); location.hash = '#studio=1'; }, typeof state === 'string' ? hall(state) : state);
  await page.waitForFunction(() => typeof HALL !== 'undefined' && !!HALL && !!window.__studioFrames, null, { timeout: 60000 });
  page.feed = async (s) => { await page.evaluate((x) => { window.__feed = x; HALL.update(); }, typeof s === 'string' ? hall(s) : s); };
  return { page, ctx, close: () => ctx.close() };
}
module.exports = { root, FILE, TEAM, sleep, shift, hall, serve, open, playwright, GL, keys: Object.keys(FILE.states) };
