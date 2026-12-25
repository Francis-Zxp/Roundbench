// v4.11 面板里的 Muse：交接对话框、话题时间线里的头像和名字、手动带回的来源、不出现在提问 / 辩论 / 模型设置里。
//   node tests/panel_muse.cjs [--shots <目录>]    用 Playwright 的 Chrome（无头），服务和数据都在临时目录里，不碰正式版。
//   找不到 Playwright 时跳过；PLAYWRIGHT_PATH 可指定它的位置。后端接口用 page.route 桩住：不会真的启动 Muse，也不写任何数据。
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
const root = path.resolve(__dirname, '..');
const shotsAt = process.argv.includes('--shots') ? path.resolve(process.argv[process.argv.indexOf('--shots') + 1]) : '';
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'council-muse-'));
let server, browser;
const cleanup = () => { try { if (server && server.exitCode === null) server.kill(); } catch {} try { fs.rmSync(tmp, { recursive: true, force: true }); } catch {} };
process.on('exit', cleanup);

async function startPreview() {
  const home = path.join(tmp, 'home');
  fs.cpSync(path.join(__dirname, 'fixtures', 'panel-v4'), home, { recursive: true });
  server = spawn('python', ['-B', '-X', 'utf8', path.join(home, 'serve.py'), 'gallery'], {
    cwd: root, windowsHide: true, stdio: 'ignore',
    env: { ...process.env, COUNCIL_PREVIEW_PORT: '0', COUNCIL_LIVE_HOME: home, COUNCIL_PREVIEW_WEATHER: 'clear',
      COUNCIL_PREVIEW_AGENTS: 'claude,codex,antigravity', COUNCIL_PREVIEW_MUSE_DEMO: '1' },
  });
  const file = path.join(home, 'port');
  for (let i = 0; i < 300; i++) {
    if (server.exitCode !== null) throw Error('预览服务提前退出 ' + server.exitCode);
    if (fs.existsSync(file) && /^\d+$/.test(fs.readFileSync(file, 'utf8').trim())) return 'http://127.0.0.1:' + fs.readFileSync(file, 'utf8').trim();
    await sleep(100);
  }
  throw Error('预览服务没有就绪');
}

const REPLY = {
  ok: true, how: 'muse', topic: '阅览区采光复测（Muse 演示）', opened: true,
  text: '请接着做这个话题。\n\n把完整回答写进 C:\\Roundbench\\交接\\x.回答.md，最后一行单独写【完】。',
  reply_file: 'C:\\Roundbench\\交接\\x.回答.md',
};
/* 后端桩：GET 报告各目标能不能用，POST 记下请求再给定好的回复 */
async function stub(page, { muse = { id: 'muse', ok: true }, reply = REPLY, noLive = false } = {}) {
  const calls = { handoff: [], bring: [] };
  if (noLive) await page.route('**/api/live', (route) => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ t: 0, jobs: {} }) }));
  await page.route('**/api/handoff', async (route) => {
    const req = route.request();
    if (req.method() === 'GET') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({
        targets: [{ id: 'claude', ok: true }, { id: 'codex', ok: true }, { id: 'antigravity', ok: true }, muse], preview: false, can_deliver: true }) });
    }
    calls.handoff.push(req.postDataJSON());
    return route.fulfill({ contentType: 'application/json', body: JSON.stringify(reply) });
  });
  await page.route('**/api/bring', async (route) => {
    const body = route.request().postDataJSON();
    calls.bring.push(body);
    return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ok: true, topic: body.topic }) });
  });
  return calls;
}

async function open(base, { theme = 'light', lang = 'zh', w = 1440, h = 900, route } = {}) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, permissions: ['clipboard-read', 'clipboard-write'] });
  await ctx.addInitScript(([t, l]) => { try { localStorage.setItem('council.theme4', t); localStorage.setItem('council.lang', l); } catch {} }, [theme, lang]);
  const page = await ctx.newPage();
  page.errs = [];
  page.on('pageerror', (e) => page.errs.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) page.errs.push(m.text()); });
  const calls = await stub(page, route);
  await page.goto(base + '/面板.html');
  await page.waitForFunction(() => typeof M !== 'undefined' && M && [...M.topics.values()].some((t) => /Muse/.test(t.name)), null, { timeout: 15000 });
  const key = await page.evaluate(() => [...M.topics.values()].find((t) => /Muse/.test(t.name)).key);
  await page.evaluate((k) => { location.hash = 'thread=' + encodeURIComponent(k); }, key);
  await page.waitForSelector('.bringcard', { timeout: 10000 });
  return { page, calls, ctx };
}
async function openHandoff(page) {
  if (page.viewportSize().width <= 760) await page.evaluate(() => prepareHandoff());   // 手机宽度下入口在结果区，不在页头
  else await page.click('#phd [data-act="handoff"]');
  await page.waitForSelector('#handoffOpen');
  await page.click('.ho-tg [data-e="muse"]');
  await page.waitForFunction(() => document.querySelector('#handoffOpen').getAttribute('aria-disabled') === 'false'
    || document.querySelector('#handoffNote').textContent, null, { timeout: 8000 });
}
const lf = (s) => s.replace(/\r\n/g, '\n');   // Windows 的剪贴板会把换行存成 \r\n
const shot = async (page, name) => { if (shotsAt) { fs.mkdirSync(shotsAt, { recursive: true }); await page.screenshot({ path: path.join(shotsAt, name + '.png') }); } };

const cases = [];
const test = (name, fn) => cases.push([name, fn]);

test('时间线：Muse 带回卡片有头像、名字和身份色，页面没有脚本错误', async (base) => {
  const { page, ctx } = await open(base);
  const card = await page.evaluate(() => {
    const c = document.querySelector('.bringcard'), img = c.querySelector('img.av');
    return { name: c.querySelector('header b').textContent, e: img && img.dataset.e, src: img && img.getAttribute('src'),
      loaded: img && img.complete && img.naturalWidth > 0, color: getComputedStyle(document.documentElement).getPropertyValue('--agent-muse').trim() };
  });
  assert.equal(card.name, 'Muse');
  assert.equal(card.e, 'muse');
  assert.match(card.src, /标志\/muse\.svg$/);
  assert.ok(card.loaded, '头像没加载出来');
  assert.match(card.color, /^#[0-9a-f]{6}$/i);
  assert.deepEqual(page.errs, []);
  await ctx.close();
});

test('成员名单里没有 Muse：提问、辩论、模型设置、工作室都不出现', async (base) => {
  const { page, ctx } = await open(base);
  assert.deepEqual(await page.evaluate(() => memberIds()), ['claude', 'codex', 'antigravity']);
  await page.evaluate(() => { location.hash = 'studio=1'; });
  await page.waitForFunction(() => SEL.type === 'studio' && !!document.querySelector('#insp img.av'));
  await page.waitForTimeout(1000);
  // 三位成员的卡片里没有它；它在外面时，右栏最后单独有一行「已交出」（v4.12）
  assert.deepEqual(await page.evaluate(() => [...document.querySelectorAll('#insp .cast')].map((e) => [e.dataset.eng, e.dataset.k.startsWith('g:')])),
    [['claude', false], ['codex', false], ['antigravity', false], ['muse', true]]);
  await page.click('#btnSet');
  await page.waitForSelector('#setDrawer.show');
  await page.waitForTimeout(800);
  assert.equal(await page.evaluate(() => /Muse/.test(document.querySelector('#setDrawer').innerText)), false);
  assert.deepEqual(page.errs, []);
  await ctx.close();
});

test('交接对话框：Muse 排在 Antigravity 后面，选中后主按钮是「交给 Muse」', async (base) => {
  const { page, ctx } = await open(base);
  await openHandoff(page);
  assert.deepEqual(await page.$$eval('.ho-tg .stg', (b) => b.map((x) => x.dataset.e)), ['claude', 'codex', 'antigravity', 'muse']);
  assert.equal((await page.textContent('#handoffOpen')).trim(), '交给 Muse');
  assert.equal(await page.getAttribute('.ho-tg [data-e="muse"]', 'aria-checked'), 'true');
  assert.equal(await page.$eval('.ho-tg [data-e="muse"] img', (i) => i.naturalWidth > 0), true);
  await shot(page, 'dialog-zh-light');
  assert.deepEqual(page.errs, []);
  await ctx.close();
});

test('交给 Muse：按约定发请求，全文进剪贴板，按钮变「已复制」，再点可再复制', async (base) => {
  const { page, calls, ctx } = await open(base);
  await openHandoff(page);
  await page.click('#handoffOpen');
  await page.waitForFunction(() => document.querySelector('#handoffOpen').textContent.trim() === '已复制');
  assert.equal(calls.handoff.length, 1);
  assert.equal(calls.handoff[0].target, 'muse');
  assert.ok(calls.handoff[0].brief.length > 20);
  assert.ok(calls.handoff[0].request_id);
  assert.equal(lf(await page.evaluate(() => navigator.clipboard.readText())), REPLY.text);
  assert.equal(await page.inputValue('#handoffDraft'), REPLY.text);
  assert.equal(await page.isDisabled('.ho-tg [data-e="claude"]'), true, '交完之后不能再换目标');
  assert.equal(await page.textContent('#handoffNote'), '');
  await shot(page, 'dialog-zh-light-copied');
  await page.waitForFunction(() => document.querySelector('#handoffOpen').textContent.trim() === '再复制一次', null, { timeout: 6000 });
  await page.evaluate(() => navigator.clipboard.writeText('x'));
  await page.click('#handoffOpen');
  assert.equal(lf(await page.evaluate(() => navigator.clipboard.readText())), REPLY.text);
  assert.equal(calls.handoff.length, 1, '再复制不能再发一次交接');
  assert.deepEqual(page.errs, []);
  await ctx.close();
});

test('没能打开 Muse（opened=false）：文字照样复制，旁边说明没打开', async (base) => {
  const { page, ctx } = await open(base, { route: { reply: { ...REPLY, opened: false } } });
  await openHandoff(page);
  await page.click('#handoffOpen');
  await page.waitForFunction(() => document.querySelector('#handoffOpen').textContent.trim() === '已复制');
  assert.equal(await page.textContent('#handoffNote'), '没能打开 Muse');
  assert.equal(lf(await page.evaluate(() => navigator.clipboard.readText())), REPLY.text);
  await shot(page, 'dialog-zh-light-notopened');
  await ctx.close();
});

test('后台已复制（copied=true）：Muse 抢走焦点、浏览器不让写剪贴板，也显示已复制', async (base) => {
  const { page, ctx } = await open(base, { route: { reply: { ...REPLY, copied: true } } });
  await page.evaluate(() => { navigator.clipboard.writeText = () => Promise.reject(new Error('not focused')); });
  await openHandoff(page);
  await page.click('#handoffOpen');
  await page.waitForFunction(() => document.querySelector('#handoffOpen').textContent.trim() === '已复制');
  assert.deepEqual(page.errs, []);
  await ctx.close();
});

test('剪贴板写不进去：全文放在文本框里并选中', async (base) => {
  const { page, ctx } = await open(base);
  await page.addInitScript(() => { navigator.clipboard.writeText = () => Promise.reject(new Error('denied')); });
  await page.evaluate(() => { navigator.clipboard.writeText = () => Promise.reject(new Error('denied')); });
  await openHandoff(page);
  await page.click('#handoffOpen');
  await page.waitForFunction(() => document.querySelector('#handoffDraft').value.startsWith('请接着做'));
  const sel = await page.$eval('#handoffDraft', (t) => [t.selectionStart, t.selectionEnd, t.value.length, t.readOnly, document.activeElement === t]);
  assert.deepEqual(sel, [0, REPLY.text.length, REPLY.text.length, true, true]);
  await ctx.close();
});

test('没装 Muse：和没装 Codex 一样，主按钮不可用，头像变淡并写明原因', async (base) => {
  const { page, calls, ctx } = await open(base, { route: { muse: { id: 'muse', ok: false, why: 'missing' } } });
  await openHandoff(page);
  assert.equal(await page.getAttribute('#handoffOpen', 'aria-disabled'), 'true');
  assert.equal(await page.textContent('#handoffNote'), '没找到 Muse');
  assert.equal(await page.$eval('.ho-tg [data-e="muse"]', (b) => b.classList.contains('na')), true);
  await shot(page, 'dialog-zh-light-missing');
  await page.click('#handoffOpen', { force: true }).catch(() => {});
  assert.equal(calls.handoff.length, 0);
  await ctx.close();
});

test('旧服务不认识 Muse（目标表里没有它）：按没装处理', async (base) => {
  const { page, ctx } = await open(base);
  await page.unroute('**/api/handoff');
  await page.route('**/api/handoff', (route) => route.request().method() === 'GET'
    ? route.fulfill({ contentType: 'application/json', body: JSON.stringify({ targets: [{ id: 'claude', ok: true }, { id: 'codex', ok: true }, { id: 'antigravity', ok: true }], preview: false }) })
    : route.abort());
  await openHandoff(page);
  assert.equal(await page.getAttribute('#handoffOpen', 'aria-disabled'), 'true');
  await ctx.close();
});

test('手动带回：来源可以选 Muse，请求里 engine 是 muse', async (base) => {
  const { page, ctx } = await open(base);
  await page.evaluate(() => bringSelected());
  await page.waitForSelector('#bringText');
  assert.deepEqual(await page.$$eval('.sel-targets .stg', (b) => b.map((x) => x.dataset.e)), ['claude', 'codex', 'antigravity', 'muse']);
  assert.equal(await page.getAttribute('.sel-targets [data-e="muse"]', 'aria-checked'), 'false', '这条话题里 Muse 的交接已带回，不预选');
  await page.click('.sel-targets [data-e="muse"]');
  assert.equal(await page.getAttribute('.sel-targets [data-e="muse"]', 'aria-checked'), 'true');
  assert.match(await page.textContent('#mOk'), /Muse/);
  await ctx.close();
});

test('手动带回：话题里正等着 Muse 时预选 Muse，并以它的名义提交', async (base) => {
  const { page, calls, ctx } = await open(base, { route: { noLive: true } });
  await page.evaluate(() => {
    const key = [...M.topics.values()].find((t) => /Muse/.test(t.name)).key, t = M.topics.get(key);
    t.flow = [{ id: 'topic-' + key + ':1', t: 1, k: 'handoff', from: 'claude', to: 'muse' }];
    (window.COUNCIL_THREAD[key] || {}).flow = t.flow;
  });
  await page.evaluate(() => bringSelected());
  await page.waitForSelector('#bringText');
  assert.equal(await page.getAttribute('.sel-targets [data-e="muse"]', 'aria-checked'), 'true');
  assert.match(await page.textContent('#mOk'), /Muse/);
  await page.fill('#bringText', 'Muse 的结论：三个点都复核过了。');
  await page.click('#mOk');
  await page.waitForFunction(() => document.querySelector('#modal').hidden);
  assert.equal(calls.bring.length, 1);
  assert.equal(calls.bring[0].engine, 'muse');
  assert.equal(calls.bring[0].text, 'Muse 的结论：三个点都复核过了。');
  await page.waitForTimeout(1200);
  await shot(page, 'bring-zh-light');
  await ctx.close();
});

test('三种语言、四个主题：对话框和时间线都能画出来，没有脚本错误', async (base) => {
  for (const lang of ['zh', 'en', 'ko']) {
    for (const theme of ['light', 'dark', 'glass', 'obsidian']) {
      const { page, ctx } = await open(base, { theme, lang });
      await page.waitForTimeout(900);   // 等卡片的入场动画走完再截图
      await shot(page, `timeline-${lang}-${theme}`);
      await openHandoff(page);
      const label = (await page.textContent('#handoffOpen')).trim();
      assert.equal(label, { zh: '交给 Muse', en: 'Hand off to Muse', ko: 'Muse에 넘기기' }[lang]);
      await shot(page, `dialog-${lang}-${theme}`);
      assert.deepEqual(page.errs, [], `${lang}/${theme}`);
      await ctx.close();
    }
  }
});

test('手机宽度：四个目标头像排得下，不溢出', async (base) => {
  const { page, ctx } = await open(base, { w: 390, h: 844 });
  await openHandoff(page);
  const over = await page.$eval('.ho', (el) => el.scrollWidth - el.clientWidth);
  assert.ok(over <= 0, '横向溢出 ' + over);
  await shot(page, 'dialog-zh-light-mobile');
  await ctx.close();
});

(async () => {
  const base = await startPreview();
  browser = await chromium.launch({ channel: 'chrome', headless: true });
  let failed = 0;
  for (const [name, fn] of cases) {
    try { await fn(base); console.log('ok   ' + name); } catch (e) { failed++; console.log('FAIL ' + name + '\n     ' + String(e.stack || e).split('\n').slice(0, 6).join('\n     ')); }
  }
  await browser.close();
  console.log(`${cases.length - failed}/${cases.length} 通过`);
  cleanup();   // 预览服务是子进程，不结束它 node 不会退出
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); cleanup(); process.exit(1); });
