// 白宫面板冒烟测试。显式设置 PANEL_SMOKE_BROWSER=qt，在独立端口的 Qt WebEngine 中验证。
//   node tests/panel_v4_smoke.cjs [--screenshots]，服务、数据和浏览器状态均在临时目录中。
//   PANEL_SMOKE_SHARD=1/6 可在独立 Node 进程中分批跑相同用例，适合 Qt 连续建页受内存限制的环境。
//   --e4-bench 测合成大样本；--e4-evidence 截图。指定 PANEL_E4_BASELINE 后 --e4-compare 交替测改前与改后。
// 检查：每个视图都画出来了、没有脚本报错、四种显示风格（白瓷 / 夜航 / 琉璃 / 黑曜）都能切、工作室的 3D 画布在、统一页头、三栏基线对齐（视图页和记录页）、
//       有会商进行时左栏和检查器照常画出、设置抽屉（存储读不到也不连累）、键盘和焦点（标签页、抽屉、⋯ 菜单）、手机宽度下页面没有横向溢出。
if (!['qt','edge'].includes(process.env.PANEL_SMOKE_BROWSER)) {
  console.log('SKIP 面板冒烟需要测试服务和浏览器子进程，设置 PANEL_SMOKE_BROWSER=qt 后运行。');
  return;
}
const fs = require('fs');
const path = require('path');
const assert = require('assert/strict');
const os = require('os');
const { spawn } = require('child_process');
const { once } = require('events');
let puppeteer;
try { puppeteer = require('puppeteer-core'); } catch (e) { puppeteer = require(path.join(process.env.USERPROFILE || '', 'node_modules', 'puppeteer-core')); }
const EDGE = ['C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Microsoft/Edge/Application/msedge.exe'].find((p) => fs.existsSync(p));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const root = path.resolve(__dirname, '..');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'council-panel-v4-'));
const children = [], previewHomes = [];
let browser;
process.on('exit', () => { for (const child of children) if (child.exitCode === null && child.signalCode === null) child.kill(); });

async function readyFile(child, file, match) {
  for (let n = 0; n < 300; n++) {
    if (child.exitCode !== null) throw Error('进程在就绪前结束 ' + child.exitCode);
    if (fs.existsSync(file)) {
      const s = fs.readFileSync(file, 'utf8').trim();
      if (match.test(s)) return s;
    }
    await sleep(100);
  }
  throw Error('等待启动超时 ' + path.basename(file));
}
async function cdpEndpoint(child, port) {
  for (let i = 0; i < 50 && child.exitCode === null; i++) {
    try {
      const res = await fetch('http://127.0.0.1:' + port + '/json/version');
      if (res.ok) return (await res.json()).webSocketDebuggerUrl;
    } catch { /* Qt 会先写端口文件，再开始接受连接。 */ }
    await sleep(100);
  }
  throw Error('测试浏览器没有开放 CDP 端点');
}

async function preview(name) {
  const home = path.join(tmp, name);
  previewHomes.push(home);
  fs.cpSync(path.join(__dirname, 'fixtures', 'panel-v4'), home, { recursive: true });
  const child = spawn('python', ['-B', '-X', 'utf8', path.join(home, 'serve.py'), name], { cwd: root,
    env: { ...process.env, COUNCIL_PREVIEW_PORT: '0', COUNCIL_LIVE_HOME: home, COUNCIL_PREVIEW_WEATHER: 'clear',
      COUNCIL_PREVIEW_AGENTS: 'claude,codex,antigravity' }, windowsHide: true, stdio: 'inherit' });
  children.push(child);
  return 'http://127.0.0.1:' + await readyFile(child, path.join(home, 'port'), /^\d+$/);
}

(async () => {
  const [base, emptyBase] = await Promise.all([preview('history'), preview('empty')]);
  const data = async (url, name) => {
    const response = await fetch(url + '/' + encodeURIComponent(name));
    assert.equal(response.status, 200);
    const s = await response.text(); return JSON.parse(s.slice(s.indexOf('=') + 1).trim().replace(/;$/, ''));
  };
  for (const [origin, n] of [[emptyBase, 0], [base, 54]]) {
    const panel = await data(origin, '面板数据.js'), index = await data(origin, '面板索引.js'), stats = await data(origin, '面板统计.js');
    assert.equal(panel.jobs.length, n); assert.equal(index.records.length, n); assert.equal(stats.counts.total, n);
    if (n) {
      assert.deepEqual(panel.threads.map(t => t.turns), [3, 14]);
      assert.ok(panel.jobs.some(j => j.u === 1 && !j.thread));
      assert.equal(panel.jobs.filter(j => j.title.startsWith('装配比对')).length, 36);
      const job = panel.jobs.find(j => j.title === '装配比对 01');
      const res = await fetch(base + '/' + encodeURIComponent('会商记录') + '/' + encodeURIComponent(job.id) + '/view.js');
      assert.equal(res.status, 200);
      const view = JSON.parse((await res.text()).split('] = ')[1].trim().replace(/;$/, ''));
      assert.deepEqual(view.flow.map(f => f.k), ['ask', 'answer', 'fetched']);
      assert.equal(view.project.dirty, 5); assert.equal(view.project_after.dirty, 2);
    }
  }
  console.log('PASS 临时预览 HTTP：两套数据、索引、统计、短话题、长话题、未读与 36 个搜索结果');
  const before = await data(base, '面板索引.js');
  const refusal = await fetch(base + '/api/ask', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Council': '1' },
    body: JSON.stringify({ prompt: '固定拒写样本', engine: 'claude' }) });
  assert.equal(refusal.status, 403); assert.equal((await refusal.json()).error, 'preview');
  assert.deepEqual((await data(base, '面板索引.js')).records, before.records);
  console.log('PASS 临时预览 HTTP：创建会商返回 403，拒写后索引一致');
  const profile = path.join(tmp, 'browser');
  // PANEL_SMOKE_BROWSER=qt：不启动 Edge（Codex 沙盒里 Edge 会崩溃并弹出「应用程序错误」窗口），直接用本机 Qt WebEngine
  if (process.env.PANEL_SMOKE_BROWSER === 'qt' || !EDGE) {
    console.log('跳过 Edge，使用本机 Qt WebEngine 逐页运行相同用例。');
  } else {
    const edge = spawn(EDGE, [`--user-data-dir=${profile}`, '--headless=new', '--remote-debugging-port=0',
      '--no-first-run', '--disable-background-networking', '--enable-gpu', '--ignore-gpu-blocklist', '--use-angle=d3d11',
      'about:blank'], { windowsHide: true, stdio: 'ignore' });
    children.push(edge);
    try {
      const [port, endpoint] = (await readyFile(edge, path.join(profile, 'DevToolsActivePort'), /^\d+\s+\/devtools\/browser\/.+/)).split(/\s+/);
      browser = await puppeteer.connect({ browserWSEndpoint: 'ws://127.0.0.1:' + port + endpoint });
    } catch (error) {
      if (edge.exitCode === null) throw error;
      console.log('Edge 启动未完成，使用本机 Qt WebEngine 逐页运行相同用例。');
    }
  }
  const results = [];
  let context, qtPages = [], pageNo = 0, caseNo = 0;
  const shard = process.env.PANEL_SMOKE_SHARD;
  const [part,total] = shard ? shard.split('/').map(Number) : [1,1];
  assert.ok(Number.isInteger(part) && Number.isInteger(total) && part >= 1 && part <= total,'invalid PANEL_SMOKE_SHARD');
  const run = async (name, fn) => {
    if (caseNo++ % total !== part-1) return;
    if (process.env.PANEL_SMOKE_CASE && !name.includes(process.env.PANEL_SMOKE_CASE)) return;
    for(let attempt=0; ; attempt++){
      let failure;
      if (browser) context = await browser.createBrowserContext();
      try { await fn(); } catch (error) { failure=error; }
      finally {
        if (context) await context.close();
        for (const [client, proc] of qtPages){
          client.disconnect();
          if (proc.exitCode === null && proc.signalCode === null){ const ended=once(proc,'exit'); proc.kill(); await ended; }
        }
        qtPages=[];
      }
      const disconnected = /Target closed|Session closed|detached frame|frame (?:got|was) detached|Connection closed|Requesting main frame too early|测试浏览器没有开放 CDP 端点/i;
      if (failure && !browser && !attempt && disconnected.test([failure.message,failure.cause?.message].join(' '))){
        console.log('RETRY Qt 页面已断开，单独复跑 '+name);continue;
      }
      const line=failure?'FAIL '+name+' :: '+(failure.stack||failure):'PASS '+name;
      results.push(line);console.log(line);break;
    }
  };
  /* 量文字基线：在元素最前面插一个 0 高的行内块，取它的底边 */
  const baselines = (page, sels) => page.evaluate((ss) => ss.map((s) => { const el = document.querySelector(s); if (!el) return NaN; const m = document.createElement('span');
    m.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline'; el.insertBefore(m, el.firstChild); const y = m.getBoundingClientRect().bottom; m.remove(); return y; }), sels);
  let activeBase, layoutBase, galleryBase, queueBase, terminalBase, modelsBase;
  const json = (value, status = 200) => ({ status, contentType: 'application/json', body: JSON.stringify(value) });
  async function openQtPage(downloadDir) {
    for (let attempt = 0; ; attempt++) {
      const file = path.join(tmp, 'qt-port-' + ++pageNo);
      const proc = spawn('python', ['-B', '-X', 'utf8', path.join(__dirname, 'fixtures/panel-v4/qt_browser.py'), file, ...(downloadDir ? [downloadDir] : [])],
        { windowsHide: true, stdio: 'ignore' });
      children.push(proc);
      try {
        const port = await readyFile(proc, file, /^\d+$/);
        const client = await puppeteer.connect({ browserWSEndpoint: await cdpEndpoint(proc, port) });
        qtPages.push([client, proc]); return (await client.pages())[0];
      } catch (err) {
        if (proc.exitCode === null && proc.signalCode === null) { const ended = once(proc, 'exit'); proc.kill(); await ended; }
        if (attempt) throw err;
      }
    }
  }
  const open = async (hash = '', { w = 1600, h = 1000, mobile = false, theme = 'light', empty = false, active = false, layout = false, gallery = false, queue = false, terminal = false, models = false, route, allowAsk = false, downloadDir, init, expectedRecords, legacyTheme } = {}) => {
    const page = context ? await context.newPage() : await openQtPage(downloadDir);
    if (context && downloadDir) await context.setDownloadBehavior({policy:'allow',downloadPath:downloadDir});
    const origin = models ? (modelsBase ||= await preview('models')) : terminal ? (terminalBase ||= await preview('terminal')) : queue ? (queueBase ||= await preview('queue')) : gallery ? (galleryBase ||= await preview('gallery')) : layout ? (layoutBase ||= await preview('layout')) : active ? (activeBase ||= await preview('active')) : empty ? emptyBase : base;
    await page.setRequestInterception(true);
    page.on('request', async r => {
      const url = new URL(r.url()), p = decodeURIComponent(url.pathname);
      if (url.protocol === 'data:' || url.protocol === 'blob:') return r.continue();
      if (url.origin !== origin) return r.abort();
      const stub = route && await route(p, r.method(), r, url);
      const json = (obj, status = 200) => r.respond({ status, contentType: 'application/json', body: JSON.stringify(obj) });
      if (stub) return r.respond(stub);
      if (!['GET', 'HEAD'].includes(r.method())) {
        if (allowAsk && p === '/api/ask' && r.method() === 'POST') return r.continue();
        if (p === '/api/seen') return json({ ok: true, unread: 0, confirmed:JSON.parse(r.postData()).ids });
        return json({ ok: false, error: 'preview' }, 403);
      }
      if (p === '/api/tools') return json({ tools: [] });
      if (p === '/api/storage') return json({ error: 'preview' }, 403);
      if (p === '/api/options' && !models) {
        const engines = ['claude', 'codex', 'antigravity'];
        return json({ current: Object.fromEntries(engines.map(e => [e, { model: 'sample', effort: 'high' }])),
          options: Object.fromEntries(engines.map(e => [e, [{ id: 'sample', efforts: ['high'] }]])) });
      }
      return r.continue();
    });
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('console', (m) => { if (m.type() === 'error' && !/favicon|404/.test(m.text())) errors.push('console: ' + m.text()); });
    await page.evaluateOnNewDocument((t, legacy, fixtureOrigin) => {
      if (location.origin !== fixtureOrigin) return;
      if (legacy){ localStorage.removeItem('council.theme4'); localStorage.setItem('council.theme', legacy); }
      else localStorage.setItem('council.theme4', t);
    }, theme, legacyTheme, origin);
    if (init) await page.evaluateOnNewDocument(init);
    await page.setViewport(mobile ? { width: 360, height: 800, isMobile: true, hasTouch: true } : { width: w, height: h });
    await page.goto(origin + '/面板.html' + hash, { waitUntil: 'load' });
    await page.waitForFunction(() => typeof M !== 'undefined' && M && D && X && Array.isArray(X.records), { timeout: 20000 });
    assert.equal(await page.evaluate(() => M.recs.size), expectedRecords ?? (empty ? 0 : queue ? 56 : active ? 55 : 54), '已载入本用例的固定样本');
    return { page, errors };
  };

  if (process.argv.includes('--s1-replay')) {
    assert.equal(process.env.PANEL_SMOKE_BROWSER,'qt');
    await require('./fixtures/studio-replay/capture.cjs')({open,root,tmp});
    return;
  }
  const e4 = require('./fixtures/panel-v4/e4_cases.cjs');
  const evidence = process.argv.includes('--e4-evidence'), compare = process.argv.includes('--e4-compare'), bench = compare || process.argv.includes('--e4-bench');
  if (evidence || bench || process.argv.includes('--e4-only')){
    const api = {open, run, json, root, tmp};
    if (bench) await e4.benchmark(api, compare);
    else if (evidence) await e4.capture(api);
    else await e4.cases(api);
    if (!results.length) throw Error('没有匹配的冒烟用例');
  for (const home of previewHomes) {
    const rejected = path.join(home, 'rejected');
    if (fs.existsSync(rejected)) throw Error('预览服务意外调用 ' + fs.readFileSync(rejected, 'utf8').trim());
  }
    const failed = results.filter(r => r.startsWith('FAIL')).length;
    console.log(`PASS ${results.length + 2 - failed} / FAIL ${failed}`); if (failed) process.exitCode = 1;
    return;
  }
  await run('总览：大数字、等轴测日历、作息环', async () => {
    const { page, errors } = await open('');
    await page.waitForSelector('#ovDays .it', { timeout: 20000 });
    assert.equal(await page.$('.ov4-hero'), null, '先看动态，统计点开才画');
    await page.click('[data-ov="stats"]');
    await page.waitForSelector('.ov4-hero .ov4-n', { timeout: 20000 });
    assert.equal(await page.$$eval('.ov4-hero .ov4-n', (n) => n.length), 5);
    assert.equal(await page.$$eval('#now .rooms-h, #now [data-open]', ns => ns.length), 1);
    await page.waitForSelector('[data-iso] svg polygon');
    await page.waitForSelector('[data-clock] svg path');
    const shown = () => page.evaluate(() => ['#ovDays', '#homeStats', '.ov-seg'].map((s) => document.querySelector(s).getClientRects().length > 0));
    assert.deepEqual(await shown(), [false, true, true], '统计页只有统计');
    await page.setViewport({ width: 1920, height: 1080 });
    await page.waitForFunction(() => !document.querySelector('.ov-seg').getClientRects().length);
    assert.deepEqual(await shown(), [true, true, false], '宽窗口两栏一起看，不用切换');
    assert.match(await page.$eval('.brand img', (n) => n.getAttribute('src')), /图标-中\.svg$/);   // 顶栏 28 像素用加粗一档的图标（v4.5.1）
    assert.deepEqual(errors, []);
  });
  await run('工作室：3D 画布、标签、镜头按钮、演示', async () => {
    const { page, errors } = await open('#studio=1');
    await page.waitForSelector('#hallHost canvas.hall3d-canvas', { timeout: 20000 });
    await page.waitForFunction(() => document.querySelectorAll('.hall3d-tag').length >= 5);   // v4.5 去掉主持台后：议题板、书架、排队、档案柜、充电垫
    assert.equal(await page.evaluate(() => !!(window.CouncilHall && HALL && HALL.camera)), true);
    await page.click('[data-act="hall-cam"][data-cam="seats"]');
    await page.waitForFunction(() => HALL.camera() === 'seats');
    await page.click('[data-act="hall-demo"]');
    await page.waitForFunction(() => HALL.isDemo() && /第 1\/\d+ 幕/.test(document.querySelector('.hall-demo-label')?.textContent || ''), { timeout: 8000 });
    await page.evaluate(() => HALL.demoGo(9));
    await page.waitForSelector('.hall3d-board-controls button[data-job]');
    await page.$eval('.hall3d-board-controls button[data-job]', b => b.click());
    assert.deepEqual(await page.evaluate(() => [SEL.type, HALL?.isDemo()]), ['studio',true]);
    await page.click('[data-act="hall-demo"]');
    await page.waitForFunction(() => !HALL.isDemo());
    const cards = await page.$$eval('#inspBody .cast', els => els.filter(el => el.getClientRects().length).map(el => el.dataset.eng).sort());
    const members = await page.evaluate(() => [...memberIds()].sort());
    assert.deepEqual(members, ['antigravity','claude','codex']);
    assert.deepEqual(cards, members);
    assert.equal(await page.$('#inspBody .cast .qbar, #inspBody .cast .mtr'), null, '成员卡里不再画额度条（额度只在检查器顶部）');
    assert.deepEqual(errors, []);
  });
  await run('工作室：节奏轨道（汇流）能切换、能回放、能换一场', async () => {
    const { page, errors } = await open('#studio=1');
    await page.waitForSelector('#hallHost canvas.hall3d-canvas', { timeout: 20000 });
    await page.click('[data-act="studio-mode"][data-mode="rhythm"]');
    await page.waitForSelector('#rhHost .rh-note rect', { timeout: 20000 });
    assert.ok(await page.$$eval('#rhHost .rh-note', (n) => n.length) >= 2, '至少画出两个音符');
    assert.equal(await page.evaluate(() => document.querySelector('#hallHost').hidden), true, '3D 小屋藏起来');
    await page.click('#rhHost .rh-play');
    const chips = await page.$$('#rhHost .rh-chip');
    assert.ok(chips.length > 1, '固定样本包含多个可回放的会商');
    await chips[1].click(); await page.waitForSelector('#rhHost .rh-chip.on');
    await page.click('[data-act="studio-mode"][data-mode="room"]');
    await page.waitForFunction(() => !document.querySelector('#hallHost').hidden);
    assert.deepEqual(errors, []);
  });
  for (const [view, sel] of [['flow', '.dv-links path'], ['stars', '.dv-dots circle'], ['timeline', 'g.it rect']]) {
    await run(`数据视图：${view}`, async () => {
      const { page, errors } = await open('#view=' + view);
      await page.waitForSelector(sel, { timeout: 25000 });
      const n = await page.$$eval(sel, (x) => x.length);
      assert.ok(n > 20, `${view} 需要画出多个不同节点：${n}`);
      assert.ok(await page.$('#inspBody .dv-legend'), '检查器里有图例');
      assert.deepEqual(errors, []);
      });
  }
  await run('流向：指着节点会高亮，点一下会固定并列出记录', async () => {
    const { page, errors } = await open('#view=flow');
    await page.waitForSelector('.dv-nodes .nd rect', { timeout: 25000 });
    const box = await page.$$eval('.dv-nodes .nd', (ns) => { const r = ns[0].querySelector('rect').getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + Math.min(r.height / 2, 20) }; });
    await page.mouse.move(box.x, box.y);
    await sleep(300);
    assert.ok(await page.evaluate(() => [...document.querySelectorAll('.dv-links path')].some((p) => +p.getAttribute('opacity') < 0.1)), '其他路径变淡');
    await page.mouse.click(box.x, box.y);
    await page.waitForSelector('#inspBody .dv-rec');
    assert.deepEqual(errors, []);
  });
  await run('星图：指着点出现提示，点话题名会高亮', async () => {
    const { page, errors } = await open('#view=stars');
    await page.waitForSelector('.dv-dots circle', { timeout: 25000 });
    await sleep(1300);   // 点飞到位
    const pt = await page.$$eval('.dv-dots circle', (cs) => { const c = cs.find((x) => +x.getAttribute('r') > 4) || cs[0]; const r = c.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; });
    await page.mouse.move(pt.x, pt.y);
    await sleep(250);
    assert.equal(await page.evaluate(() => !document.querySelector('.dv-tip').hidden), true, '提示出现');
    assert.deepEqual(errors, []);
  });
  await run('时间线：滚轮放大后点变成卡片', async () => {
    const { page, errors } = await open('#view=timeline');
    await page.waitForSelector('g.it rect', { timeout: 25000 });
    const box = await page.$eval('.dv-canvas svg', (s) => { const r = s.getBoundingClientRect(); return { x: r.x + r.width * 0.55, y: r.y + r.height * 0.6 }; });
    await page.mouse.move(box.x, box.y);
    for (let i = 0; i < 14; i++) { await page.mouse.wheel({ deltaY: -400 }); await sleep(40); }
    await sleep(400);
    assert.ok(await page.$$eval('g.it text', (t) => t.length) > 0, '放大后出现卡片文字');
    assert.deepEqual(errors, []);
  });
  await run('手机日期详情在统计刷新后保留选日、记录焦点和滚动位置', async () => {
    const { page, errors } = await open('#view=timeline', {mobile:true});
    await page.waitForSelector('g.it rect');
    const day = await page.evaluate(() => {
      const counts = new Map();
      for (const r of STATS.records) { const day = r.t.slice(0,10); counts.set(day, (counts.get(day) || 0) + 1); }
      const busiest = [...counts].sort((a,b) => b[1] - a[1])[0];
      if (!busiest || busiest[1] < 15) return null;
      DATAV.zoomTo(5, busiest[0]); return busiest[0];
    });
    assert.ok(day, '固定统计里存在能展开更多记录的日期');
    const more = () => page.evaluate(day => {
      const g = [...document.querySelectorAll('g.more')].find(el => el.__data__.day === day);
      g.focus(); g.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter', bubbles:true}));
    }, day);
    await page.waitForSelector('g.more');
    await more();
    await page.waitForSelector('#dvDetail:not([hidden]) [data-dv-back]');
    const result = await page.evaluate(day => {
      const detail = document.querySelector('#dvDetail'), list = detail.querySelectorAll('[data-open]');
      const row = list[Math.floor(list.length / 2)]; row.focus(); const scroll = detail.scrollTop;
      const sample = STATS.records.find(r => r.t.startsWith(day));
      STATS = {...STATS, records: [...STATS.records, {...sample, i:'fixture-day-refresh'}]};
      paneData('timeline');
      return [detail.hidden, !!detail.querySelector('[data-open="fixture-day-refresh"]'),
        document.activeElement.dataset.open === row.dataset.open, detail.scrollTop === scroll, scroll > 0];
    }, day);
    assert.deepEqual(result,[false,true,true,true,true]);
    await page.waitForFunction(() => getComputedStyle(document.querySelector('#pane')).transform === 'none');   // 手机上窗格滑入动画（.28s）结束后才点得到返回钮
    await page.click('#dvDetail [data-dv-back]');
    await page.evaluate(() => { STATS = {...STATS}; paneData('timeline'); });
    assert.equal(await page.$eval('#dvDetail', el => el.hidden),true,'主动返回后刷新不会重新弹出');
    await more();
    await page.evaluate(day => { STATS = {...STATS, records:STATS.records.filter(r => !r.t.startsWith(day))}; paneData('timeline'); }, day);
    assert.equal(await page.$eval('#dvDetail', el => el.hidden),true,'选中的日期消失时返回概览');
    assert.deepEqual(errors, []);
  });
  await run('四种显示风格都能切换（含黑曜），配色跟着换', async () => {
    const { page, errors } = await open('#studio=1');
    await page.waitForSelector('#hallHost canvas', { timeout: 20000 });
    for (const t of ['dark', 'glass', 'obsidian', 'light']) {
      await page.click('#themeButton');
      await page.click(`#themeSeg [data-theme-set="${t}"]`);
      assert.equal(await page.evaluate(() => document.documentElement.dataset.theme), t);
      assert.equal(await page.evaluate(() => window.Palette.mode), t, '配色.js 的主题跟着换');
      assert.equal(await page.$eval(`#themeSeg [data-theme-set="${t}"]`, (b) => b.getAttribute('aria-pressed')), 'true');
      /* 危险色底上的字（删除按钮、出错提示）：每个主题对比度都要 ≥ 4.5 */
      const cr = await page.evaluate(() => { const lum = (c) => { const m = c.match(/[\d.]+/g).map(Number), f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(m[0]) + 0.7152 * f(m[1]) + 0.0722 * f(m[2]); };
        const ratio = (el) => { const c = getComputedStyle(el), a = lum(c.color), b = lum(c.backgroundColor); return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); };
        const tt = document.querySelector('#toast'), was = tt.className; tt.className = 'toast bad'; const r = [ratio(document.querySelector('#mOk')), ratio(tt)]; tt.className = was; return r; });
      assert.ok(Math.min(...cr) >= 4.5, `${t}：危险色上的字对比度不够 ${cr.map((x) => x.toFixed(2)).join(' / ')}`);
    }
    assert.deepEqual(errors, []);
  });
  /* v4.1 第二轮：统一页头（左边只有标题，右边 32 高的 .seg / .ibtn）、三栏基线对齐、额度只出现一次、工作室要的 finished */
  await run('统一页头：视图页没有副标题，控件 32 高；记录页元信息一行', async () => {
    const { page, errors } = await open('#view=flow');
    await page.waitForSelector('#dvTools .seg', { timeout: 25000 });
    assert.equal(await page.$('#phd .pmeta'), null, '视图页没有副标题');
    assert.ok(await page.$eval('#paneTitle', (h) => h.title.length > 0), '副标题移进了标题的 title');
    for (const h of await page.$$eval('#phd .seg, #phd .ibtn', (els) => els.map((e) => e.getBoundingClientRect().height))) assert.equal(Math.round(h), 32);
    const id = await page.evaluate(() => [...M.recs.values()].find((r) => r.kind === 'debate' && r.state === 'done')?.id);
    assert.ok(id, '固定样本有已完成的辩论');
    await page.evaluate((x) => openRecord(x, true), id);
    await page.waitForSelector('#tabs.seg [role="tab"]', { timeout: 20000 });
    assert.ok(await page.$eval('#phd .pmeta', (m) => m.getBoundingClientRect().height <= 26), '元信息压成一行');
    assert.ok(await page.$eval('#paneTitle', (h) => h.getBoundingClientRect().height <= 58), '标题最多两行');
    assert.deepEqual(errors, []);
  });
  await run('三栏基线对齐；额度只在检查器里出现一次；工作室状态里有 finished', async () => {
    const { page, errors } = await open('');
    await page.waitForSelector('#quota [data-quota-group], #quota .qm');
    if (await page.$('#quota [data-quota-group]')) await page.click('#quota [data-quota-group]');
    const base = await page.evaluate(() => ['.ttl', '#paneTitle', '#inspQuotaH b'].map((s) => { const el = document.querySelector(s), m = document.createElement('span');
      m.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline'; el.insertBefore(m, el.firstChild); const y = m.getBoundingClientRect().bottom; m.remove(); return y; }));
    assert.ok(Math.max(...base) - Math.min(...base) <= 1, '品牌、页头标题、检查器第一个小节标题在同一条基线上：' + base.join(' / '));
    const shown = await page.$$eval('.qm', (els) => els.filter((e) => e.getClientRects().length).length);
    assert.equal(shown, await page.evaluate(() => memberIds().length), '额度卡每位成员只出现一次');
    assert.equal(await page.$('#pbd .acs, #pbd .qcards, #pbd .ovw-rail, #pbd .qm'), null, '总览主区没有旧版的卡片墙，也不再画一遍额度');
    const [list, main] = await page.evaluate(() => ['#pbd .ov-recent .rowlist', '#ovMain'].map((s) => document.querySelector(s).getBoundingClientRect().width));
    assert.ok(Math.abs(list - main) <= 1, '按天的历史是整宽列表：' + [list, main]);
    assert.ok(await page.$('#pbd .ov-recent .rowlist .it'));
    assert.deepEqual(await page.evaluate(() => {
      const at = new Date().toISOString(), counts = {verified:2,doubtful:1,missing:0};
      M.recs.set('final-counts', {id:'final-counts',kind:'debate',state:'done',finished:at,verify_counts:counts});
      return hallState().finished.find(r => r.id === 'final-counts')?.verifyCounts;
    }), {verified:2,doubtful:1,missing:0});
    assert.deepEqual(await page.evaluate(() => {
      const job = jobState({id:'round',kind:'ask',title:'本轮具体问题',thread:'长期话题',state:'running'},0);
      return [job.title,job.thread];
    }), ['本轮具体问题','长期话题']);
    assert.deepEqual(errors, []);
  });
  await run('记录页：标题基线和品牌、检查器对齐，控件中线和视图页一样；元信息用同一种分隔点', async () => {
    const { page, errors } = await open('#view=flow');
    await page.waitForSelector('#dvTools .seg', { timeout: 25000 });
    const mid = (sel) => page.$eval(sel, (e) => { const r = e.getBoundingClientRect(); return r.top + r.height / 2; });
    const viewMid = await mid('#phd .ptools .seg');
    const key = await page.evaluate(() => { const ts = [...M.topics.values()]; return (ts.find((t) => t.turns >= 2) || ts[0])?.key; });
    assert.ok(key, '至少有一个话题');
    await page.evaluate((k) => select({ type: 'topic', key: k, pk: '' }, true), key);
    await page.waitForSelector('#phd.rec .pacts .ibtn', { timeout: 20000 });
    const base = await baselines(page, ['.ttl', '#paneTitle', '#inspQuotaH b']);
    assert.ok(Math.max(...base) - Math.min(...base) <= 1, '记录页：品牌、标题、检查器第一个小节标题在同一条基线上：' + base.join(' / '));
    assert.ok(Math.abs(await mid('#phd .pacts .ibtn') - viewMid) <= 1, '记录页的操作按钮和视图页的控件在同一条中线上');
    assert.ok(await page.$('#phd .pmeta .msep'), '元信息各项之间是同一种分隔点');
    assert.equal(await page.$eval('#pane', (p) => p.dataset.view), await page.$eval('#insp', (p) => p.dataset.view), '主区和检查器的 data-view 同一套取值');
    assert.deepEqual(errors, []);
  });
  await run('有会商在进行：成员、进度和另一场会商更新时的键盘焦点', async () => {
    let nextLive;
    const { page, errors } = await open('#studio=1', { layout: true, route:p => p === '/api/live' && nextLive ? json(nextLive) : undefined });
    await page.waitForSelector('#hallHost canvas', { timeout: 20000 });
    assert.equal(await page.evaluate(() => M.running.length), 2, '固定样本包含进行中的辩论和话题单问');
    await page.waitForSelector('#now[data-state="running"] .room', { timeout: 8000 });
    const xs = await page.$$eval('#now .room .room-t', (ts) => ts.map((t) => Math.round(t.getBoundingClientRect().left)));
    assert.equal(new Set(xs).size, 1, '每张卡的标题左边缘对齐（头像组固定宽）：' + xs.join(' / '));
    assert.ok((await page.$eval('#liveStatus', (n) => n.textContent)).length > 0, '进度播报（aria-live）有内容');
    assert.ok(await page.$('#inspBody .cast .office-link > i'), '成员卡里的会商链接，"›" 单独一格');
    assert.equal(await page.evaluate(() => hallState().jobs.length >= 1), true, '工作室拿到的状态里有进行中的会商');
    const [focused, other] = await page.$$('#now .room');
    const [firstId, otherId] = await page.$$eval('#now .room', cards => cards.map(card => card.dataset.open));
    assert.ok(firstId && otherId && firstId !== otherId);
    await focused.focus();
    assert.ok(await page.evaluate(el => {
      const clock = Date.now, later = clock() + 61000;
      try { Date.now = () => later; renderLive(); return el.isConnected && document.activeElement === el; }
      finally { Date.now = clock; }
    }, focused), '跨分钟刷新保持同一张运行卡和键盘焦点');
    const t = Date.now()/1000;
    nextLive = {t, jobs:{[otherId]:{seats:{ask:'claude'}, act:{ask:{k:'read',e:'claude',since:t,t,l:'desk.md'}}, flow:[]}}};
    await page.evaluate(() => pollActivity(true));
    await page.waitForFunction(() => document.querySelectorAll('#now .room')[1].querySelector('.transfer-label')?.textContent.includes('desk.md'));
    assert.deepEqual(await page.evaluate((a,b) => [document.activeElement === a, b.isConnected],focused,other),[true,true]);
    await page.evaluate(() => { M.running[1].progress += '（下一步）'; renderLive(); });
    assert.equal(await page.evaluate(() => document.activeElement.dataset.open),firstId);
    assert.deepEqual(errors, []);
  });
  await run('设置抽屉：存储读不到也画出其余小节、小节标题一个样；焦点进抽屉，Esc 还给齿轮', async () => {
    const { page, errors } = await open('');
    await page.click('#btnSet');
    await page.waitForFunction(() => document.querySelectorAll('#sBody .sset').length >= 7, { timeout: 10000 });
    assert.equal(await page.evaluate(() => document.activeElement.id), 'sClose', '打开时焦点在"关闭"上');
    const hs = await page.$$eval('#sBody .sset h4', (els) => els.map((h) => { const c = getComputedStyle(h); return [c.fontSize, c.fontWeight, c.color, c.marginTop, c.marginBottom].join(' '); }));
    assert.equal(new Set(hs).size, 1, '小节标题样式统一：' + [...new Set(hs)].join(' ; '));
    assert.equal(await page.$eval('#sLocalNote', (n) => n.getBoundingClientRect().height <= 1), true, '外观卡片末尾没有空着的提示行');
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => !document.querySelector('#setDrawer').classList.contains('show'));
    assert.equal(await page.evaluate(() => document.activeElement.id), 'btnSet', '关上后焦点回到齿轮');
    assert.deepEqual(errors.filter((e) => !/403/.test(e)), []);
  });
  await run('辩论的标签页：方向键切换，只有当前一个能 Tab 到，正文是对应的 tabpanel', async () => {
    const { page, errors } = await open('');
    const id = await page.evaluate(() => [...M.recs.values()].find((r) => r.kind === 'debate' && r.state === 'done')?.id);
    assert.ok(id, '固定样本有已完成的辩论');
    await page.evaluate((x) => openRecord(x, true), id);
    await page.waitForSelector('#tabs [role="tab"][aria-selected="true"]', { timeout: 20000 });
    await page.focus('#tabs [role="tab"][aria-selected="true"]');
    const first = await page.evaluate(() => document.activeElement.dataset.tab);
    await page.keyboard.press('ArrowRight');
    await page.waitForFunction((f) => { const a = document.activeElement; return a.dataset.tab && a.dataset.tab !== f && a.getAttribute('aria-selected') === 'true'; }, { timeout: 5000 }, first);
    assert.equal(await page.$$eval('#tabs [role="tab"]', (ts) => ts.filter((t) => t.tabIndex === 0).length), 1);
    assert.equal(await page.$eval('#pbd', (b) => b.getAttribute('role')), 'tabpanel');
    assert.equal(await page.$eval('#pbd', (b) => b.getAttribute('aria-labelledby')), await page.evaluate(() => document.activeElement.id));
    assert.deepEqual(errors, []);
  });
  await run('1280×800：大数字不留孤儿格，空闲时左栏把高度留给列表', async () => {
    const { page, errors } = await open('', { w: 1280, h: 800 });
    await page.waitForSelector('[data-ov="stats"]');
    await page.click('[data-ov="stats"]');
    await page.waitForSelector('.ov4-hero .ov4-n', { timeout: 20000 });
    const rows = await page.$$eval('.ov4-hero .ov4-n', (ns) => { const by = {}; for (const n of ns) { const r = n.getBoundingClientRect(); (by[Math.round(r.top)] = by[Math.round(r.top)] || []).push([r.left, r.right]); } return Object.values(by); });
    assert.deepEqual(rows.map(row => row.length), [5]);
    const right = (row) => Math.max(...row.map((x) => x[1])), left = (row) => Math.min(...row.map((x) => x[0]));
    for (const row of rows) assert.ok(Math.abs(right(row) - right(rows[0])) <= 1 && Math.abs(left(row) - left(rows[0])) <= 1, '每一行都铺满整宽');
    assert.ok(await page.$('#now[data-state="idle"]'), '固定样本所有会商均已结束');
    assert.ok(await page.$eval('#now', (n) => n.getBoundingClientRect().height) <= 24, '屏幕矮时空闲区块只留一行');
    assert.deepEqual(errors, []);
  });
  await run('单条辩论记录：旅程图', async () => {
    const { page, errors } = await open('');
    const id = await page.evaluate(() => [...M.recs.values()].find((r) => r.kind === 'debate' && r.state === 'done')?.id);
    assert.ok(id, '至少有一场完成的辩论');
    await page.evaluate((x) => openRecord(x, true), id);
    await page.waitForSelector('.sum-sections');
    assert.equal(await page.$('.jr'), null);
    await page.click('#tab-tr');
    await page.waitForSelector('.jr .jr-grid', { timeout: 20000 });
    assert.equal(await page.$eval('#pbd', el => el.firstElementChild.matches('.jr')), true);
    assert.deepEqual(errors, []);
  });
  /* v4.1：对话改成聊轨道条件泡（头像、主持人金边卡片、提问在右），界面能切换中 / 英 / 韩 */
  await run('辩论的讨论过程：聊轨道条件泡、头像、主持人卡片', async () => {
    const { page, errors } = await open('');
    const id = await page.evaluate(() => [...M.recs.values()].filter((r) => r.kind === 'debate' && r.state === 'done' && r.moderator_engine).sort((a, b) => String(b.started).localeCompare(String(a.started)))[0]?.id);
    assert.ok(id, '至少有一场带主持人的完成辩论');
    await page.evaluate((x) => { openRecord(x, true); }, id);
    await page.waitForSelector('#tabs [data-tab="tr"]', { timeout: 20000 });
    await page.click('#tabs [data-tab="tr"]');
    await page.waitForSelector('.chat .msg-ai .msg-av img.av', { timeout: 20000 });
    assert.ok(await page.$('.chat .msg-me .bubble'), '提问在右边的气泡里');
    assert.ok(await page.$('.chat .modcard .modcard-crown'), '主持人总结是带皇冠的卡片');
    assert.ok(await page.$$eval('.chat .msg-role', (n) => n.length) >= 2, '甲乙丙的角色徽章');
    assert.ok(await page.$('.chat .sep'), '每一轮之间有分隔胶囊');
    const more = await page.$('.bubble-more');
    assert.ok(more, '样本包含可展开的长发言');
    {
      await more.click(); await sleep(700);
      assert.equal(await page.evaluate(() => { const b = document.querySelector('.bubble-more'); return !b.closest('.bubble,.modcard').querySelector('.bubble-body').classList.contains('clamp') && b.getAttribute('aria-expanded') === 'true'; }), true, '展开全文');
    }
    assert.deepEqual(errors, []);
  });
  await run('单问：提问在右、回答在左，回答带复制按钮和时间', async () => {
    const { page, errors } = await open('');
    const id = await page.evaluate(() => [...M.recs.values()].find((r) => r.kind === 'ask' && r.state === 'done' && !r._tk)?.id);
    assert.ok(id, '至少有一条不属于话题的单问');
    await page.evaluate((x) => openRecord(x, true), id);
    await page.waitForSelector('.chat .msg-ai .bubble-copy', { timeout: 20000 });
    assert.ok(await page.$('.chat .msg-me .msg-app'), '提问方是应用图标头像');
    assert.ok(await page.$('.chat .msg-ai .bubble-foot time'), '回答有时间');
    assert.deepEqual(errors, []);
  });
  await run('设置里切换语言：导航文字立即变成英文、韩文，再切回中文', async () => {
    const { page, errors } = await open('');
    await page.evaluate(() => openSettings());
    await page.waitForSelector('#sBody [data-lang="en"]');
    await sleep(800);   // 抽屉滑入、服务的设置读完（预览里会被拒）再点
    const tap = (sel) => page.evaluate((s) => document.querySelector(s).click(), sel);
    await tap('#sBody [data-lang="en"]');
    await page.waitForFunction(() => document.querySelector('#goHome b').textContent === 'Overview' && document.documentElement.lang === 'en-US');
    assert.equal(await page.$eval('#goStudio b', (n) => n.textContent), 'Studio');
    await tap('#sBody [data-lang="ko"]');
    await page.waitForFunction(() => document.querySelector('#goHome b').textContent === '개요');
    assert.equal(await page.evaluate(() => getComputedStyle(document.body).fontFamily.includes('KoPubWorld Dotum Web')), true, '韩文界面用 KoPub 字体');
    await tap('#sBody [data-lang="zh"]');
    await page.waitForFunction(() => document.querySelector('#goHome b').textContent === '总览');
    /* 预览服务不许改设置（403），只保存在本机：这类读取被拒的提示不算错误 */
    assert.deepEqual(errors.filter((e) => !/403/.test(e)), []);
  });
  await run('外观：换配色方案，成员色变量跟着变', async () => {
    const { page, errors } = await open('');
    const before = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--agent-codex').trim());
    await page.evaluate(() => openSettings());
    await page.locator('#sLook > summary').click();
    await page.waitForSelector('#sBody [data-scheme="vivid"]', {visible:true});
    await sleep(800);
    await page.evaluate(() => document.querySelector('#sBody [data-scheme="vivid"]').click());
    await page.waitForFunction((b) => getComputedStyle(document.documentElement).getPropertyValue('--agent-codex').trim() !== b, {}, before);
    await page.evaluate(() => document.querySelector('#sBody [data-scheme="clay"]').click());
    assert.deepEqual(errors.filter((e) => !/403/.test(e)), []);
  });
  await run('手机：页面不横向溢出，点开的内容整页滑入', async () => {
    const { page, errors } = await open('', { mobile: true });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true, '首页没有横向滚动');
    assert.equal(await page.$$eval('#views [aria-current="page"]', (n) => n.length), 0, '手机首页（就是左栏）不高亮任何导航格');
    await page.click('#views [data-view="studio"]');
    await sleep(500);
    assert.equal(await page.evaluate(() => getComputedStyle(document.querySelector('#pane')).position), 'fixed');
    assert.equal(await page.evaluate(() => document.querySelector('#pane').classList.contains('show')), true);
    assert.deepEqual(errors, []);
  });
  await run('手机：记录页顶栏只留"保留"和"⋯"，菜单能开能关、焦点回到按钮', async () => {
    const { page, errors } = await open('', { mobile: true });
    const key = await page.evaluate(() => { const ts = [...M.topics.values()]; return (ts.find((t) => t.turns >= 2) || ts[0])?.key; });
    assert.ok(key, '固定样本有多轮话题');
    await page.evaluate((k) => select({ type: 'topic', key: k, pk: '' }, true), key);
    await page.waitForSelector('#phd .pmore', { visible: true, timeout: 20000 });
    await page.waitForSelector('#pbd .chat .bubble', { timeout: 20000 });   // 话题读完再点：读完时页头会按新数据重画一次
    await sleep(600);   // 整页滑入的动画走完
    assert.equal(await page.$$eval('#phd .pacts .opt', (bs) => bs.filter((b) => b.getClientRects().length).length), 0, '次要操作收进菜单');
    const targets = await page.$$eval('#phd .back, #phd .pacts>[data-act=keep], #phd .pmore', bs => bs.map(b => {
      const {width, height} = b.getBoundingClientRect(); return [width, height];
    }));
    assert.equal(targets.length, 3);
    assert.ok(targets.every(([w, h]) => w >= 44 && h >= 44), '三个独立触控目标均至少 44 × 44');
    await page.click('#phd .pmore');
    await page.waitForFunction(() => !document.querySelector('#pmenu').hidden && document.activeElement.getAttribute('role') === 'menuitem');
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => document.querySelector('#pmenu').hidden && document.activeElement.classList.contains('pmore'));
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true, '记录页没有横向滚动');
    assert.deepEqual(errors, []);
  });
  /* ---------- v4.3：交接卡、选句质询、未读、带回卡（/api/seen 一律回 403：测的是旧服务 / 预览的退路，也不会改预览的内存） ---------- */
  const open43 = (opts = {}) => open('', { ...opts, route: (p, method) =>
    p === '/api/seen' && method === 'POST' ? { status: 403, contentType: 'application/json', body: '{"ok":false,"error":"preview"}' } : null });
  const pickTopic = (page, name) => page.evaluate(n => {
    const hit = [...M.topics.values()].find(t => t.name === n);
    if (!hit) return null;
    select({ type: 'topic', key: hit.key, pk: '' }, true); return hit.key;
  }, name);
  /* 下载文件可能先出现、后写完：等内容完整再比。不用 deepEqual 比大 Buffer，失败时它会为整段内容算差异、占满内存 */
  const savedAs = async (file, expected, ms = 30000) => {   // 浏览器遇到同名下载会另存为「名字 (1).扩展名」：原名和编号名都认，按内容比对，返回实际存下的路径
    const dir = path.dirname(file), ext = path.extname(file), stem = path.basename(file, ext);
    for (const until = Date.now() + ms; ; await sleep(50)) {
      try {
        for (const name of fs.readdirSync(dir)) {
          if (name !== stem + ext && !(name.startsWith(stem + ' (') && name.endsWith(')' + ext))) continue;
          const found = path.join(dir, name);
          if (fs.readFileSync(found).equals(expected)) return found;
        }
      } catch {}
      if (Date.now() >= until) return null;
    }
  };
  await run('v4.3 交接卡：打开、开关改字数和额度条、超限截短', async () => {
    const downloadDir = path.join(tmp, 'handoff-download');
    fs.mkdirSync(downloadDir);
    const { page, errors } = await open('', {downloadDir, route:(p,m) =>
      p === '/api/handoff' && m === 'GET' ? json({preview:false,targets:[{id:'claude',ok:true}]}) : null});
    assert.ok(await pickTopic(page, '短话题'));
    await page.waitForSelector('#pbd .chat .bubble', { timeout: 20000 });
    await page.evaluate(() => handoffSelected());
    await page.waitForSelector('.ho .hp', { timeout: 20000 });
    const first = await page.evaluate(() => ({ n: +document.querySelector('#handoffDraft').value.length, pills: document.querySelectorAll('.ho .hp').length, meta: document.querySelector('.ho-meta').textContent }));
    assert.ok(first.pills >= 2 && first.n > 100 && /场/.test(first.meta), '来源一行和开关都在');
    await page.click('.ho .hp[data-k="a"]');
    const off = await page.evaluate(() => ({ n: document.querySelector('#handoffDraft').value.length, p: document.querySelector('.ho .hp[data-k="a"]').getAttribute('aria-pressed'), bar: document.querySelector('.ho-bar .num').textContent }));
    assert.equal(off.p, 'false'); assert.ok(off.n < first.n, '关掉回答字数变少'); assert.ok(off.bar.startsWith(off.n.toLocaleString('en-US')), '额度条数字跟着变');
    await page.evaluate(() => { const d = document.querySelector('#handoffDraft'); d.value += ' 手改'; d.dispatchEvent(new Event('input', { bubbles: true })); });
    assert.equal(await page.$eval('.ho .hp', (b) => b.disabled), true, '手改后开关变暗并原生禁用');
    assert.equal(await page.$eval('.ho-regen', (b) => b.hidden), false, '出现 ↺');
    await page.click('.ho-regen');
    assert.equal(await page.$eval('.ho .hp', (b) => b.disabled), false, '重新生成后开关恢复');
    await page.evaluate(() => document.querySelector('[data-close]').click());
    await page.waitForFunction(() => document.querySelector('#modal').hidden);
    /* 超限：大话题自动截短，路径和带回说明都在，额度条写「已截短」 */
    const big = await pickTopic(page, '超长话题');
    assert.ok(big, '固定样本有超长话题');
    {
      await page.waitForSelector('#pbd .chat .bubble', { timeout: 20000 });
      await page.evaluate(() => handoffSelected());
      await page.waitForSelector('.ho .hp', { timeout: 20000 });
      await page.waitForSelector('#handoffOpen[href^="claude:"]');
      const r = await page.evaluate(() => ({ n: document.querySelector('#handoffDraft').value.length, t: document.querySelector('#handoffDraft').value, bar: document.querySelector('.ho-bar .num').textContent }));
      assert.ok(r.n > 13000, '编辑和导出保留全文'); assert.ok(/已截短/.test(r.bar), '额度条写已截短');
      assert.ok(r.t.includes('council_handoff') && r.t.includes('超长话题第 14 问'));
      const op = await page.evaluate(() => { const a = document.querySelector('#handoffOpen'); return { dis: a.getAttribute('aria-disabled'), href: a.getAttribute('href') || '' }; });
      const linked = new URL(op.href).searchParams.get('q');
      const firstLine = linked.split('\n')[0];
      assert.ok(firstLine.includes('council_topic(topic="超长话题")'));
      assert.equal(linked.split('council_topic(').length - 1, 1);
      assert.ok(linked.length <= 13000);
      assert.ok(linked.length < r.n && linked.includes('会商记录') && linked.includes('council_handoff'));
      const autoExport = path.join(downloadDir, await page.evaluate(() => tr('panel.ho.file')));
      await page.click('#handoffSave'); await page.waitForFunction(() => !document.querySelector('#handoffSave').disabled);
      const exported = await savedAs(autoExport, Buffer.from(r.t)); assert.ok(exported, '存为文件得到全文'); fs.unlinkSync(exported);
      assert.equal(op.dis, 'false', '纯中文大话题截短后主按钮可用'); assert.ok(op.href.startsWith('claude://code/new') && op.href.length < 30000, '链接 < 30000');
      assert.ok(/ \/ [\d,]+/.test(r.bar) && +r.bar.split('/')[0].replace(/,/g, '') <= +r.bar.split('/')[1].replace(/[^\d]/g, ''), '额度条分母是有效上限');
      const full = '长简报 & # 한글 😀\n'.repeat(2400);
      await page.$eval('#handoffDraft', (el, text) => { el.value = text; el.dispatchEvent(new Event('input')); }, full);
      const target = path.join(downloadDir, await page.evaluate(() => tr('panel.ho.file')));
      await page.click('#handoffSave');
      assert.ok(await savedAs(target, Buffer.from(full, 'utf8')), '手改的长简报原样存下');
    }
    assert.deepEqual(errors.filter(e => !/403/.test(e)), []);
  });
  await run('长话题只签收打开的完整回答，历史详情已签收时不重复发送', async () => {
    const {page, errors} = await open(), posts = [];
    page.on('request', req => {
      if (req.method() === 'POST' && new URL(req.url()).pathname === '/api/seen') posts.push(...JSON.parse(req.postData()).ids);
    });
    const rows = await page.evaluate(() => [10, 1, 14].map(n => {
      const r = [...M.recs.values()].find(r => r.title === '超长话题第 ' + n + ' 问');
      return r && {id:r.id, unread:isUnread(r), summaryFlow:r.flow};
    }));
    assert.ok(rows.every(Boolean), '固定超长话题含第 10、1、14 轮');
    const [target, other, history] = rows;
    assert.equal(target.unread, true, '第 10 轮是未读的目标结果');
    assert.equal(other.unread, true, '第 1 轮在屏外且仍未读');
    assert.equal(history.unread, false, '第 14 轮已经读过');
    assert.equal(history.summaryFlow, undefined, '归档第 14 轮的摘要省略 flow');
    const revealAnswerEnd = async id => {
      const sel = '#pbd .turn[data-rid="' + id + '"] .msg-ai .bubble-foot';
      await page.waitForSelector(sel);
      await page.$eval(sel, el => el.scrollIntoView({block:'center'}));
    };
    await page.evaluate(id => openResult(id, true), target.id);
    await revealAnswerEnd(target.id);
    await page.waitForFunction(id => delivered.has(readKey(M.recs.get(id))), {timeout:10000}, target.id);
    assert.equal(await page.evaluate(id => isUnread(M.recs.get(id)), other.id), true);
    assert.deepEqual(posts, [target.id]);
    await page.goto('about:blank');
    await page.goto(base + '/面板.html#job=' + encodeURIComponent(history.id), {waitUntil:'load'});
    await revealAnswerEnd(history.id);
    await page.waitForFunction(id => window.COUNCIL_VIEW?.[id]?.flow?.some(e => e.k === 'fetched'), {timeout:10000}, history.id);
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    await page.evaluate(() => flushSeen());
    assert.deepEqual(posts, [target.id]);
    assert.deepEqual(errors, []);
  });
  await run('v4.3 选句：选中出现工具条、Esc 关闭、小编辑框', async () => {
    const { page, errors } = await open43({ allowAsk: true });
    assert.ok(await pickTopic(page, '短话题'));
    await page.waitForSelector('#pbd .msg-ai .bubble-body', { timeout: 20000 });
    await sleep(600);
    const sel = () => page.evaluate(() => { const b = document.querySelector('#pbd .msg-ai .bubble-body'); const tn = document.createTreeWalker(b, NodeFilter.SHOW_TEXT).nextNode(); const r = document.createRange(); r.setStart(tn, 0); r.setEnd(tn, Math.min(tn.length, 20)); const s = getSelection(); s.removeAllRanges(); s.addRange(r); });
    await page.evaluate(async () => {   // 打开话题会滚到底，入场的 3 px 走完还会再滚一下：等滚动事件都发完再选，不然忙的时候工具条刚出来就被它收掉
      await Promise.all(document.querySelector('#pbd').getAnimations({ subtree: true }).filter((a) => a.effect.getTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {})));
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    });
    await sel();
    await page.waitForSelector('#selbar:not([hidden])', { timeout: 5000 });
    const bar = await page.evaluate(() => ({ role: selbar.getAttribute('role'), n: selbar.querySelectorAll('button').length, aria: [...selbar.querySelectorAll('button')].every((b) => b.title && b.getAttribute('aria-label')), r: selbar.offsetHeight }));
    assert.equal(bar.role, 'toolbar'); assert.ok(bar.n >= 3 && bar.aria); assert.equal(Math.round(bar.r), 36);
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(() => selbar.contains(document.activeElement)), true, 'Tab 进工具条');
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => selbar.hidden);
    assert.equal(await page.evaluate(() => SEL.type), 'topic', 'Esc 只关工具条，不退出页面');
    await sel();
    await page.waitForSelector('#selbar:not([hidden])');
    await page.evaluate(() => document.querySelector('#selbar [data-sel="verify"]').click());
    await page.waitForSelector('.sel-form #selPrompt');
    assert.equal(await page.$eval('#selPrompt', (t) => /请联网核实/.test(t.value)), true);
    assert.equal(await page.$eval('.webpill', (b) => b.getAttribute('aria-checked')), 'true', '文献核验默认联网');
    const rejected = page.waitForResponse(r => r.url() === base + '/api/ask' && r.request().method() === 'POST');
    await page.click('#mOk');
    assert.equal((await rejected).status(), 403, '隔离预览实际拒绝创建会商');
    await page.waitForFunction(() => /预览/.test(document.querySelector('#selNote').textContent), { timeout: 8000 });
    assert.equal(await page.evaluate(() => document.querySelector('#modal').hidden), false, '预览 403 时编辑框保留');
    await page.click('#mCancel');
    assert.deepEqual(errors.filter((e) => !/403/.test(e)), []);
  });
  await run('v4.3 未读：有点、打开后消失；带回卡渲染且不算轮数', async () => {
    const { page, errors } = await open43();
    const n = await page.evaluate(() => [...M.recs.values()].filter(isUnread).length);
    assert.ok(n > 0, '固定样本有未读记录');
    {
      await page.evaluate(() => { for (const p of M.plist) if (p.recs.some(isUnread)) { EXP.add(p.key); COLL.delete(p.key); } NAV_SIG = ''; renderNav(true); });
      assert.ok(await page.$('.it[data-unread] .udot'), '列表里有未读点');
      assert.ok(await page.$('.proj .unr'), '窗口卡有未读数');
      const id = await page.evaluate(() => [...M.recs.values()].find((r) => isUnread(r) && !r._tk)?.id);
      assert.ok(id, '至少有一条独立未读结果');
      {
        await page.evaluate((i) => select({ type: 'rec', key: i, pk: '' }, true), id);
        await page.waitForFunction((i) => !isUnread(M.recs.get(i)), { timeout: 8000 }, id);
      }
    }
    const tk = await pickTopic(page, '短话题');
    assert.ok(tk, '固定样本有短话题');
    await page.waitForSelector('#pbd .msg-ai .bubble-body', { timeout: 20000 });
    const before = await page.evaluate(() => document.querySelectorAll('#pbd .turn').length);
    await page.evaluate((k) => { const o = fetchText; fetchText = (p, a) => /话题/.test(p) ? Promise.resolve() : o(p, a);
      const v = COUNCIL_THREAD[k]; v.md += '\n\n## 2026-11-28 16:05:00 · 带回 · Claude Code\n\n新结论：方案 B。\n\n- 改了 a.py\n'; v.updated = 'x' + Date.now(); PANE_SIG = ''; renderPane(true); }, tk);
    await page.waitForSelector('.bringcard', { timeout: 8000 });
    assert.equal(await page.evaluate(() => document.querySelectorAll('#pbd .turn').length), before, '带回卡不算一轮');
    assert.match(await page.$eval('.bringcard', (c) => c.textContent), /Claude.*带回/s);
    assert.deepEqual(errors.filter((e) => !/403/.test(e)), []);   // /api/seen 故意回 403（测退路），控制台记一条 403 不算错误
  });
  await run('空历史：页面就绪、统计为零、没有虚构的高峰或占比', async () => {
    const { page, errors } = await open('', { empty: true });
    await page.waitForFunction(() => STATS && STATS.records.length === 0);
    assert.deepEqual(await page.evaluate(() => [M.recs.size, M.topics.size]), [0, 0]);
    assert.doesNotMatch(await page.$eval('#pbd', el => el.textContent), /-1:00|100%/);
    const shown = () => page.evaluate(() => ['.et', '#homeStats', '.ov-seg', '.ov4-hero', '#pbd .h3'].map((s) => [...document.querySelectorAll(s)].filter((el) => el.getClientRects().length).length));
    assert.deepEqual(await shown(), [1, 0, 0, 0, 0], '没有会商时整页就一张空桌，不摆空的标题、统计和切换');
    await page.setViewport({ width: 1920, height: 1080 });
    assert.deepEqual(await shown(), [1, 0, 0, 0, 0], '宽窗口也一样');
    assert.deepEqual(errors, []);
  });
  await run('搜索：打开第 31 个结果', async () => {
    const { page } = await open();
    assert.equal(await page.evaluate(() => [...M.recs.values()].filter(r => r.title.startsWith('装配比对')).length), 36);
    await page.type('#q', '装配比对');
    await page.waitForFunction(() => document.querySelectorAll('#navlist .it').length === 30);
    await page.locator('#navlist [data-act=more]').click();
    await page.waitForFunction(() => document.querySelectorAll('#navlist .it').length === 35);
    const id = await page.$$eval('#navlist .it', rows => rows[30].dataset.key.slice(2));
    await page.locator(`#navlist .it[data-key="r:${id}"]`).click();
    await page.waitForFunction(id => SEL.type === 'rec' && SEL.key === id, {}, id);
    assert.match(await page.$eval('#paneTitle', el => el.textContent), /装配比对 31/);
  });
  await run('搜索：保留未读筛选并与关键词叠加', async () => {
    const { page } = await open();
    const sample = await page.evaluate(() => ['装配比对 01', '装配比对 30'].map(t => {
      const r = [...M.recs.values()].find(x => x.title === t); return r ? isUnread(r) : null;
    }));
    assert.deepEqual(sample, [true, false]);
    await page.click('[data-f=unread]');
    await page.type('#q', '装配比对 30');
    await page.waitForFunction(() => Q === '装配比对 30' && FILT === 'unread');
    assert.equal(await page.$('#navlist .it'), null);
    await page.click('[data-f=all]');
    await page.waitForSelector('#navlist .it');
    assert.match(await page.$eval('#navlist .it', el => el.textContent), /装配比对 30/);
  });
  await run('设置：坏的 HTTP 200 显示无法确认', async () => {
    let opens = 0;
    const zero = { count: 0, bytes: 0 };
    const { page } = await open('', { route(p, method) {
      if (p === '/api/storage') return json({ records: zero, topics: zero, claude_sessions: zero, codex_sessions: zero });
      if (p === '/api/open' && method === 'POST') { opens++; return { status: 200, body: 'incomplete' }; }
    } });
    await page.click('#btnSet');
    await page.waitForSelector('#openHomeFolder');
    await page.locator('#openHomeFolder').click();
    await page.waitForFunction(() => document.querySelector('#toast')?.textContent.includes('无法确认'));
    assert.equal(opens, 1);
  });
  await run('单条删除先预览记录，主动选择会话或永久删除后重新核对范围', async () => {
    const previews = [];
    const {page} = await open('', {route(p, method, req) {
      if (p !== '/api/delete' || method !== 'POST') return;
      const payload = JSON.parse(req.postData());
      previews.push(payload);
      return json({ok:true, dry_run:true, records:1, record_ids:payload.records, topics:0, topic_keys:[], skipped:[],
        sessions:payload.purge ? 2 : 0, bytes:1024});
    }});
    const id = await page.evaluate(() => [...M.recs.values()].find(r => r.title === '装配比对 01').id);
    await page.evaluate(id => openRecord(id, true), id);
    await page.locator('#phd .pmore').click();
    await page.locator('#pmenu [data-act=del]').click();
    await page.waitForFunction(() => !document.querySelector('#mOk').disabled && document.querySelector('#mOk').textContent === '移到回收站');
    assert.equal(await page.$eval('[data-o=purge]', el => el.checked), false);
    await page.click('[data-o=purge]');
    await page.waitForFunction(() => !document.querySelector('#mOk').disabled && document.querySelector('.pv').textContent.includes('2'));
    await page.click('[data-o=permanent]');
    await page.waitForFunction(() => !document.querySelector('#mOk').disabled && document.querySelector('#mOk').textContent === '彻底删除');
    await page.click('#mCancel');
    assert.deepEqual(previews.map(x => [x.dry_run, x.records, x.purge, x.permanent]),
      [[true,[id],false,false],[true,[id],true,false],[true,[id],true,true]]);
    assert.equal(await page.$eval('#brandBtn', el => el.title), '回到总览');
    await page.click('#brandBtn');
    await page.waitForSelector('.ov-recent', {visible:true});
  });
  await run('设置：工具扫描失败后的重试能加载工具列表', async () => {
    let scans = 0;
    const { page } = await open('', { route(p) {
      if (p === '/api/tools') return ++scans === 1 ? json({ error: '本次检测暂不可用' }, 503) :
        json({ tools: [{ id: 'cursor', name: 'Cursor', installed: true, can_ask: false, supported: false, source: 'installation' }] });
    } });
    assert.equal(scans, 0);
    await page.click('#btnSet');
    await page.waitForFunction(() => document.querySelector('#toolsBox')?.textContent.includes('本次检测暂不可用'));
    assert.equal(await page.$eval('#toolsRefresh', el => el.disabled), false);
    await page.locator('#toolsRefresh').click();
    await page.waitForFunction(() => document.querySelector('#toolsBox')?.textContent.includes('Cursor'));
    assert.equal(scans, 2);
  });
  const activeId = '20261130-130200-辩-载荷复测';
  const kinds = (page, selector) => page.$$eval(selector, els => els.map(el => el.dataset.kind));
  await run('运行中话题的提问时间可用键盘直接打开对应的单条详情', async () => {
    const {page} = await open('', {layout:true});
    const id = await page.evaluate(() => M.running.find(r => r.kind === 'ask' && r._tk && !r._tk.startsWith('n:'))?.id);
    assert.ok(id, '固定样本含正在运行且归属话题的单问');
    await page.evaluate(id => openResult(id, true), id);
    await page.waitForSelector('.turn .is-typing');
    const time = await page.evaluateHandle(id => [...document.querySelectorAll('.turn')]
      .find(turn => turn.dataset.rid === id && turn.querySelector('.is-typing'))?.querySelector('.msg-me .bubble-time'), id);
    assert.ok(time.asElement(), '该提问保留了单条时间入口');
    // 运行中的话题会随实时数据重画：按键恰好落在重画瞬间时按钮已被换掉。每次都在页面里取最新的按钮、确认焦点落在上面再按 Enter，最多试几次；
    // 键盘本身有问题的话几次都不会成功，用例照样失败
    let opened = false;
    for (let attempt = 0; attempt < 5 && !opened; attempt++) {
      await page.waitForFunction(id => { const b = [...document.querySelectorAll('.turn')].find(turn => turn.dataset.rid === id && turn.querySelector('.is-typing'))?.querySelector('.msg-me .bubble-time');
        if (!b) return false; b.focus(); return document.activeElement === b; }, {}, id);
      await page.keyboard.press('Enter');
      opened = await page.waitForFunction(id => SEL.type === 'rec' && SEL.key === id, {timeout: 3000}, id).then(() => true, () => false);
    }
    assert.ok(opened, '键盘 Enter 打开了这一问的单条详情');
    assert.ok(await page.$('#phd.rec'));
  });
  await run('实时接口：工作室成员状态、运行卡的当前活动和按需展开的完整传递记录', async () => {
    activeBase = await preview('active');
    const snapshot = await (await fetch(activeBase + '/api/live')).json();
    assert.equal(snapshot.jobs[activeId]?.act.a.k, 'search');
    assert.equal(snapshot.jobs[activeId].flow.length, 5);
    const { page } = await open('#studio=1', { active: true });
    const say = '.cast[data-eng=claude] .say[title="连接部位载荷"]';
    await page.waitForSelector(say);
    assert.match(await page.$eval(say, el => el.textContent), /查资料/);
    assert.equal(await page.evaluate(id => hallState().live[id].seats.a, activeId), 'claude');
    const room = '#now .room .transfer-row';
    assert.deepEqual(await kinds(page, room), ['search']);
    await page.evaluate(id => openRecord(id, true), activeId);
    await page.waitForSelector('#recordTrail .transfer-latest [data-kind=challenge]', {visible:true});
    await page.click('#recordTrail summary');
    assert.deepEqual(await kinds(page, '#recordTrail .transfer-list .transfer-row'), ['ask', 'assign', 'statement', 'assign', 'challenge', 'search']);
    assert.match(await page.$eval('#recordTrail .transfer-list [data-kind=challenge]', el => el.textContent), /Codex.*→.*Claude.*质疑/);
  });
  await run('记录详情：完成记录的交回与签收、项目路径、分支、8 位提交及未提交文件首尾值', async () => {
    const { page } = await open('', { active: true });
    const id = await page.evaluate(() => [...M.recs.values()].find(r => r.title === '装配比对 01' && r.flow?.length === 3)?.id);
    assert.ok(id, '固定样本有完整的单问传递记录');
    await page.evaluate(id => openRecord(id, true), id);
    await page.waitForSelector('.project-site[title]');
    const rows = '#recordTrail .transfer-list .transfer-row';
    assert.equal(await page.$eval('.project-site', el => el.open), false);
    await page.click('.project-site summary');
    await page.click('#recordTrail summary');
    assert.deepEqual(await kinds(page, rows), ['ask', 'answer', 'fetched']);
    const texts = await page.$$eval(rows, els => els.map(el => el.textContent));
    assert.match(texts[0], /Codex.*→.*Claude.*提问/);
    assert.match(texts[1], /Claude.*→.*Codex.*交回/);
    assert.match(texts[2], /Codex.*已签收/);
    assert.equal(await page.$eval('.project-site', el => el.title), 'D:\\实验项目\\积木演示');
    assert.deepEqual(await page.$$eval('.project-site section > span', ns => ns.map(n => n.textContent).slice(-3)),
      ['分支 design/toy-demo → review/toy-demo', '提交 a71c83df → bc34975e', '未提交文件 5 → 2']);
  });
  await require('./fixtures/panel-v4/refinement_cases.cjs')({run, open, json});
  await require('./fixtures/panel-v4/record_cases.cjs')({run, open, activeId});
  await require('./fixtures/panel-v4/overview_cases.cjs')({run, open});
  await require('./fixtures/panel-v4/handoff_cases.cjs')({run, open, json});
  await require('./fixtures/panel-v4/request_nav_cases.cjs')({run, open});
  await require('./fixtures/panel-v4/model_cases.cjs')({run, open, json});
  await require('./fixtures/panel-v4/settings_record_cases.cjs')({run, open, json, activeId});
  await require('./fixtures/panel-v4/f1_cases.cjs')({run, open, json, root});
  await require('./fixtures/panel-v4/f1_diff_cases.cjs')({run, open, json, root});
  await e4.cases({open, run, json, root, tmp});
  await run('v4.10.5：窄屏 Antigravity 自动启动开关、记录页等待与恢复', async () => {
    const writes = [];
    const {page,errors} = await open('', {mobile:true, theme:'dark', route:(p,m,r)=>{
      if (p === '/api/remote') return json({state:'off'});
      if (p === '/api/storage') return json({groups:[], total:0});
      if (p === '/api/settings' && m === 'POST'){
        const {patch} = JSON.parse(r.postData()); writes.push(patch);
        return json({ok:true,current:patch});
      }
    }});
    await page.click('#btnSet');
    await page.locator('#sDefaults > summary').click();
    const sw = '#swAgStart';
    await page.waitForSelector(sw+'[aria-checked="true"]',{visible:true});
    assert.equal(await page.$eval(sw, b => b.getAttribute('aria-label')), '需要时自动打开 Antigravity');
    await page.$eval(sw,b=>b.scrollIntoView({block:'center'}));
    await page.waitForFunction(s=>{const b=document.querySelector(s);return b.parentElement.scrollWidth<=b.parentElement.clientWidth && b.getBoundingClientRect().right<=innerWidth;},{timeout:3000},sw);   // 设置页是滑进来的，等它到位再量
    if (process.env.PANEL_MODEL_SHOTS){
      fs.mkdirSync(process.env.PANEL_MODEL_SHOTS,{recursive:true});
      await page.screenshot({path:path.join(process.env.PANEL_MODEL_SHOTS,'Antigravity-360.png')});
    }
    await page.click(sw);
    await page.waitForFunction(()=>OPT.current.antigravity.auto_start===false);
    assert.deepEqual(writes,[{antigravity:{auto_start:false}}]);
    assert.equal(await page.$eval(sw,b=>b.getAttribute('aria-checked')),'false');
    await page.click('#sClose');
    const states = await page.evaluate(()=>{
      const r = {id:'startup',kind:'ask',state:'running',title:'Wait',engines:['antigravity'],ag_starting:true,_run:true};
      const v = {...r,question:'Wait'};
      M.recs.set(r.id,r);
      window.COUNCIL_VIEW = {[r.id]:v}; loadEntry = ()=>{};
      openRecord(r.id,true);
      const shown = () => [document.querySelector('#phd .st-run').textContent,document.querySelector('#pbd .typing-t').textContent];
      const before = shown(); r.ag_starting = false; r.progress = '等待 Antigravity 回答'; paneRecord();
      return [before,shown()];
    });
    for (const text of states[0]) assert.match(text,/正在启动 Antigravity/);
    for (const text of states[1]) assert.doesNotMatch(text,/正在启动/);
    assert.deepEqual(errors,[]);
  });
  await run('F3 再问：离线清单只有 Medium 时显示原始 High，用户可主动改为自动', async () => {
    let posted;
    const {page,errors} = await open('', {models:true, route:(p,m,r)=>{
      if (p === '/api/ask-preview') return json({ok:true,target:'antigravity',web:false,files:[],dirs:[],missing:[],
        models:[{id:'gemini-4-hydrogen',efforts:['medium']}],model:'gemini-4-hydrogen',effort:'high'});
      if (p === '/api/ask' && m === 'POST'){
        posted = JSON.parse(r.postData());
        return json({ok:true,id:posted.ref});
      }
    }});
    await page.evaluate(() => openRecord([...M.recs.values()].find(r => r.choices?.target?.auto).id,true));
    await page.locator('.bubble-foot .ask-again').click();
    const level = '#againModels select[data-key=effort]';
    await page.waitForSelector(level,{visible:true});
    const shown = () => page.$eval(level, el => {
      const option = el.selectedOptions[0];
      return [el.value, option.label, option.hidden, option.disabled];
    });
    assert.deepEqual(await shown(), ['high','高 · high',false,false]);
    await page.select(level,'auto');
    assert.deepEqual(await shown(), ['auto','自动',false,false]);
    await page.click('#mOk');
    await page.waitForFunction(() => document.querySelector('#modal').hidden);
    assert.equal(posted.effort,'auto');
    assert.deepEqual(errors,[]);
  });
  await run('节奏轨道：细线、分席汇总、核验、单脉冲、键盘和记录', async () => {
    const {page,errors}=await open('#studio=1',{init:()=>{if(location.protocol==='http:')localStorage.setItem('council.studioMode','"rhythm"');}});
    await page.waitForSelector('.rh-note rect');
    await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);
    const check=await page.evaluate(()=>{
      const record=STATS.records.find(r=>r.k==='debate');
      const r={...record,e:['codex','antigravity','claude'],m:'codex',al:[[100,1600,3800],[2100,4200,0]],
        ml:6543,ms:'1100111',ds:[[null,null,null],[0,1,2]],vr:['doi_ok','doi_ok','not_found',null]};
      RHYTHM.update({...STATS,records:[r]});RHYTHM.show(r.i);
      const root=document.querySelector('#rhHost'), all=s=>[...root.querySelectorAll(s)];
      const paths=all('.rh-ribbon');
      return {widths:paths.map(p=>+getComputedStyle(p).strokeWidth.replace('px','')),summary:paths.filter(p=>p.dataset.to==='2:3').map(p=>+p.dataset.chars),
        names:all('.rh-lanes image').length, labels:all('.rh-note .ds').map(g=>g.textContent),
        checks:all('.rh-verify').map(g=>g.textContent), tabs:all('.rh-note[tabindex="0"]').length,
        active:all('.rh-ribbon.active').length, height:root.querySelector('.dv4-rh').clientHeight, id:r.i};
    });
    assert.equal(check.names,4);assert.equal(check.tabs,1);assert.equal(check.active,0);assert.ok(check.height<550);
    assert.equal(check.widths.length,9);assert.ok(check.widths.every(x=>x>=1&&x<=1.5));assert.equal(new Set(check.widths).size,3);
    assert.deepEqual(check.summary,[2200,5800,3800]);
    for(const s of ['无实质分歧','仍有分歧','其他说法'])assert.ok(check.labels.some(l=>l.includes(s)),s);
    for(const s of ['DOI 相符','没找到','认不出'])assert.ok(check.checks.some(l=>l.includes(s)),s);
    assert.match(check.checks.join(''),/DOI 相符\s*2/);
    await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'no-preference'}]);
    await page.click('.rh-play');
    await page.waitForSelector('.rh-ribbon.active');
    assert.equal(await page.$$eval('.rh-ribbon.active',els=>els.length),1);
    await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);
    await page.waitForSelector('.rh-ribbon.active',{hidden:true});
    await page.$eval('.rh-note[tabindex="0"]',n=>n.focus());await page.keyboard.press('ArrowRight');
    assert.equal(await page.evaluate(()=>document.activeElement===document.querySelectorAll('.rh-note')[1]),true);
    const restored=await page.evaluate(()=>{
      const before=document.activeElement.dataset.key;
      RHYTHM.update(STATS);
      return before===document.activeElement.dataset.key&&document.activeElement.tabIndex===0;
    });
    assert.ok(restored);
    await page.keyboard.press('Enter');
    await page.waitForFunction(id=>SEL.key===id,{},check.id);
    assert.deepEqual(errors,[]);
  });
  await run('节奏轨道：手机固定姓名、漫游焦点、单问回执和过程', async () => {
    const {page,errors}=await open('#studio=1',{mobile:true,init:()=>{if(location.protocol==='http:')localStorage.setItem('council.studioMode','"rhythm"');}});
    await page.waitForSelector('.rh-note rect');
    await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);
    await page.waitForFunction(()=>Math.abs(document.querySelector('#rhHost').getBoundingClientRect().x)<1);
    const x=await page.evaluate(()=>{
      const r={...STATS.records.find(r=>r.k==='ask'),ql:23,al:2468,sq:'arwwmc',s:'done'};
      RHYTHM.update({...STATS,records:[r]});RHYTHM.show(r.i);
      if (document.querySelector('#rhHost .dv-canvas').scrollLeft !== 0) throw Error('单问应从提问开始');
      return document.querySelector('.rh-name').getBoundingClientRect().left;
    });
    await page.$eval('.rh-note[tabindex="0"]',n=>n.focus());await page.keyboard.press('ArrowLeft');
    await page.waitForFunction(x=>document.querySelector('#rhHost .dv-canvas').scrollLeft>0&&
      Math.abs(document.querySelector('.rh-name').getBoundingClientRect().left-x)<1,{timeout:3000},x);
    const result=await page.evaluate(()=>{
      const name=document.querySelector('.rh-name').getBoundingClientRect(),el=document.activeElement;
      return {x:name.left,visible:el.getBoundingClientRect().left>name.right,label:el.getAttribute('aria-label'),
        steps:document.querySelector('.rh-events')?.textContent,over:document.documentElement.scrollWidth>innerWidth};
    });
    assert.ok(Math.abs(result.x-x)<1&&result.visible&&!result.over,JSON.stringify({x,result}));
    assert.match(result.label,/带回结论/);assert.match(result.steps,/联网搜索/);assert.match(result.steps,/思考.*联网搜索.*调用工具.*执行命令/);
    await page.click('.rh-note[tabindex="0"]');await page.waitForFunction(()=>SEL.type==='rec');
    assert.deepEqual(errors,[]);
  });
  await run('节奏轨道：窄屏直达实时核验，刷新保持回放和按钮焦点', async () => {
    const {page,errors}=await open('#studio=1',{mobile:true,init:()=>{if(location.protocol==='http:')localStorage.setItem('council.studioMode','"rhythm"');}});
    await page.waitForSelector('.rh-note rect');
    const state=await page.evaluate(()=>{
      const r={...STATS.records.find(r=>r.k==='debate'),s:'running',e:['claude','codex'],m:'antigravity',al:[[12,98],[130,280]],ml:6039};
      const at=Date.now()/1000-60, now=(phase,seats)=>({v:1,state:'running',phase,round:1,rounds:1,began:at,since:at,seats,verify:[0,2]});   // v4.12：轨道照后端算好的 now 画
      const job={id:r.i,title:r.i,kind:'debate',state:'running',engines:r.e,mod:r.m,rounds:1,now:now('verify',[])};
      RHYTHM.destroy();
      const host=document.querySelector('#rhHost');
      RHYTHM=DataViews.mount('rhythm',host,{...STATS,records:[{...r,ml:null}]},{live:()=>[{...job,now:now('summary',[{seat:'mod',id:r.m,role:'mod',state:'write',since:at,seen:at+59}])}],inspect:setInsp});
      const outline=getComputedStyle(host.querySelector('.rh-mk .ns-ring')).strokeDasharray,running=host.querySelector('.rh-conclusion').matches('.rh-run');   // 进行中：带缺口的圈加实心核（v4.12 起全站同一个记号）
      RHYTHM.destroy();
      RHYTHM=DataViews.mount('rhythm',host,{...STATS,records:[r]},{live:()=>[job],inspect:setInsp});
      RHYTHM.retheme();
      const current=host.querySelector('.rh-note.rh-run'),box=host.querySelector('.dv-canvas').getBoundingClientRect();
      const overhang=host.querySelector('.rh-conclusion .rh-lab').getBoundingClientRect().right-host.querySelector('.rh-lanes rect').getBoundingClientRect().right;
      return {outline,running,overhang,title:host.querySelector('.rh-col-run')?.textContent,visible:current?.getBoundingClientRect().right<=box.right,
        fixed:host.querySelector('.rh-name').getBoundingClientRect().x-box.x,scroll:host.querySelector('.dv-canvas').scrollLeft};
    });
    assert.ok(state.outline!=='none'&&state.running&&state.overhang<=0,JSON.stringify(state));
    assert.equal(state.title,'核验');assert.ok(state.scroll>0&&state.fixed>0&&state.visible,JSON.stringify(state));
    await page.waitForFunction(()=>Math.abs(document.querySelector('#rhHost').getBoundingClientRect().x)<1);
    const drift=await page.evaluate(async()=>{
      const name=document.querySelector('#rhHost .rh-name'), origin=name.getBoundingClientRect().x;
      document.querySelector('#rhHost .rh-play').click();
      const lane=document.querySelector('#rhHost .rh-name'), box=document.querySelector('#rhHost .dv-canvas');
      let shift=0, scrolled=0;
      while (!document.querySelector('#rhHost canvas').hidden) {
        await new Promise(requestAnimationFrame);
        shift=Math.max(shift,Math.abs(lane.getBoundingClientRect().x-origin));
        scrolled=Math.max(scrolled,box.scrollLeft);
      }
      return {shift,scrolled};
    });
    assert.ok(drift.scrolled>0&&drift.shift<1,JSON.stringify(drift));
    await page.focus('.rh-play');await page.keyboard.press('Enter');
    await page.waitForSelector('.rh-ribbon.active');
    assert.equal(await page.evaluate(()=>{
      const path=document.querySelector('.rh-ribbon.active');
      RHYTHM.update(STATS);
      return path.isConnected&&document.activeElement.matches('.rh-play');
    }),true);
    assert.deepEqual(errors,[]);
  });
  await run('节奏轨道 D2：双向交叉桥、三方分叉和主持终点', async () => {
    const {page,errors}=await open('#studio=1',{init:()=>{if(location.protocol==='http:')localStorage.setItem('council.studioMode','"rhythm"');}});
    await page.waitForSelector('.rh-note rect');
    await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);
    for(const parties of [3,2]){
      const view=await page.evaluate(n=>{
        const row=[968,3220,1721].slice(0,n);
        const r={...STATS.records.find(r=>r.k==='debate'),e:['claude','codex','antigravity'].slice(0,n),m:'codex',
          al:[row,row,row],ml:3642,ms:'1110111',vr:['found']};
        RHYTHM.update({...STATS,records:[r]});RHYTHM.show(r.i);
        const root=document.querySelector('#rhHost'),all=s=>[...root.querySelectorAll(s)];
        const paths=all('.rh-ribbon'), end=root.querySelector('.rh-note[data-key="3:'+n+'"]');
        const node=end.querySelector('.rh-node'),lab=end.querySelector('.rh-lab');
        const track=all('.dv4-rh line').filter(l=>+l.getAttribute('y1')===end.transform.baseVal[0].matrix.f);
        return {curves:paths.every(p=>/C/.test(p.getAttribute('d'))&&!/[QV]/.test(p.getAttribute('d'))),
          ports:paths.filter(p=>p.dataset.from==='1:0').map(p=>p.getPointAtLength(0).y),
          bridges:paths.every(p=>{
            const back=p.previousElementSibling;
            return back?.getAttribute('d')===p.getAttribute('d')&&back.getAttribute('aria-hidden')==='true'&&
              parseFloat(getComputedStyle(back).strokeWidth)-parseFloat(getComputedStyle(p).strokeWidth)===4;
          }),
          dash:track.map(l=>getComputedStyle(l).strokeDasharray!=='none'),
          fill:getComputedStyle(node).fill,stroke:getComputedStyle(node).stroke,diameter:node.getBBox().width,
          label:lab.textContent,weight:+getComputedStyle(lab).fontWeight,
          check:root.querySelector('.rh-check-link')?.dataset.from};
      },parties);
      assert.ok(view.curves&&view.bridges,JSON.stringify(view));
      if(parties===3)assert.equal(Math.abs(view.ports[0]-view.ports[1]),4);
      assert.deepEqual(view.dash,[true,false]);
      assert.equal(view.fill,view.stroke);assert.ok(view.diameter>=16&&view.weight>=700);
      assert.match(view.label,/结论.*3,642 字/);assert.equal(view.check,'3:'+parties);
    }
    const failedRoute=await page.evaluate(()=>{
      const r={...STATS.records.find(r=>r.k==='ask'),i:'failed-ask',e:['codex'],s:'error',al:35};   // 换一个面板里没有的编号：同一条记录，面板那份说了算
      RHYTHM.update({...STATS,records:[r]});RHYTHM.show(r.i);
      const style=s=>getComputedStyle(document.querySelector('#rhHost '+s));
      const sender=style('.rh-note[data-key="1:1"] .rh-node').stroke;
      const link=style('.rh-ribbon[data-to="2:1"]');
      return link.stroke===sender&&style('.rh-fail .rh-node').stroke===sender&&link.strokeDasharray!=='none'&&
        style('.rh-fail path').stroke!==sender;
    });
    assert.ok(failedRoute,'失败段和节点保留成员色，虚线和叉号标出错误');
    const fits=await page.evaluate(async()=>{
      setLang('en');theme('glass');await new Promise(requestAnimationFrame);
      const r={...STATS.records.find(r=>r.k==='debate'),e:['codex','antigravity'],m:'claude',
        al:[[2450,2778],[1884,2451],[766,2782]],ds:[[],[2,1],[0,1]],ml:6039,vr:['found']};
      RHYTHM.update({...STATS,records:[r]});RHYTHM.show(r.i);
      await document.fonts.ready;RHYTHM.retheme();
      const box=document.querySelector('#rhHost .dv-canvas');
      return [box.scrollWidth-box.clientWidth,box.querySelector('.rh-conclusion .rh-lab').textContent];
    });
    assert.deepEqual(fits,[0,'Conclusion · 6,039 chars']);
    assert.deepEqual(errors,[]);
  });
  await run('节奏轨道 D2：四主题发出方颜色、单段强调和回放复原', async () => {
    const {page,errors}=await open('#studio=1',{init:()=>{if(location.protocol==='http:')localStorage.setItem('council.studioMode','"rhythm"');}});
    await page.waitForSelector('.rh-note rect');
    for(const mode of ['dark','light','glass','obsidian']){
      const result=await page.evaluate(async mode=>{
        theme(mode);await new Promise(requestAnimationFrame);
        const r={...STATS.records.find(r=>r.k==='debate'),e:['claude','codex','antigravity'],m:'codex',
          al:[[90,120,350],[90,120,350]],ds:[[],[0,1,2]],ml:423,vr:[]};
        RHYTHM.update({...STATS,records:[r]});RHYTHM.retheme();
        const root=document.querySelector('#rhHost'),all=s=>[...root.querySelectorAll(s)];
        const snapshot=()=>all('.rh-ribbon,.rh-node').map(el=>[el.dataset.from,el.dataset.to,getComputedStyle(el).stroke]);
        const terminal=getComputedStyle(root.querySelector('.rh-conclusion .rh-node')).fill;
        const before=snapshot(), colors=all('.rh-ribbon').map(el=>getComputedStyle(el).stroke);
        const owners=all('.rh-ribbon').every(el=>getComputedStyle(el).stroke===getComputedStyle(
          root.querySelector('.rh-note[data-key="'+el.dataset.from+'"] .rh-node')).stroke);
        const labels=new Set(all('.rh-lab').map(el=>getComputedStyle(el).fill));
        const raf=window.requestAnimationFrame;
        let frame;
        window.requestAnimationFrame=f=>f.name==='trickle'?(frame=f,1):raf.call(window,f);
        try{
          root.querySelector('.rh-play').click();const t=performance.now();frame(t+120);
          const active=all('.rh-ribbon.active'), others=all('.rh-ribbon:not(.active)');
          const accented=active.length===1&&getComputedStyle(active[0]).stroke!==colors[0]&&all('.rh-read.active').length===1;
          const dim=others.every(p=>+getComputedStyle(p).strokeOpacity<.7)&&
            getComputedStyle(root.querySelector('.rh-conclusion .rh-node')).fill!==terminal&&
            all('.ds path').every(p=>getComputedStyle(p).strokeOpacity==='1');
          frame(t+1100);frame(t+6000);
          return {count:new Set(colors).size,owners,labels:labels.size,accented,dim,restored:JSON.stringify(before)===JSON.stringify(snapshot())};
        }finally{window.requestAnimationFrame=raf;}
      },mode);
      assert.deepEqual(result,{count:3,owners:true,labels:1,accented:true,dim:true,restored:true},mode+' '+JSON.stringify(result));
    }
    assert.deepEqual(errors,[]);
  });
  if (process.argv.includes('--screenshots')) await require('./fixtures/panel-v4/capture.cjs')({run, open, root, tmp});
  if (!results.length) throw Error('没有匹配的冒烟用例');
  for (const home of previewHomes) {
    const rejected = path.join(home, 'rejected');
    if (fs.existsSync(rejected)) throw Error('预览服务意外调用 ' + fs.readFileSync(rejected, 'utf8').trim());
  }
  const failures = results.filter(r => r.startsWith('FAIL')).length;
  console.log(`PASS ${results.length + 2 - failures} / FAIL ${failures}`);
  if (failures) process.exitCode = 1;
})().catch((e) => { console.error('FAIL 冒烟环境', e); process.exitCode = 1; }).finally(async () => {
  try { if (browser) await browser.close(); }
  finally {
    await Promise.all(children.filter(c => c.exitCode === null && c.signalCode === null).map(c => {
      const ended = once(c, 'exit'); c.kill(); return ended;
    }));
    fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  }
});
