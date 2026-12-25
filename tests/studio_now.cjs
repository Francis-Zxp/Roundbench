// v4.12 小屋：场景说真话（灯、标签、合上的电脑、核验取书、Muse 三种样子、断线停住）、修过的毛病、两条减负。
//   node tests/studio_now.cjs            无头 Chrome，软件渲染，哪台电脑上都跑得动；GL=gpu 用真显卡；ONLY=<名字里的字> 只跑一部分
//   数据全是虚构的（tests/fixtures/now/states.json），服务和文件都在临时目录里。找不到 Playwright 时跳过；PLAYWRIGHT_PATH 可指定它的位置。
const fs = require('fs'), path = require('path'), vm = require('vm'), assert = require('assert/strict');
const H = require('./fixtures/studio_hall.cjs'), { hall, sleep, root } = H;
const chromium = H.playwright();
if (!chromium) { console.log('SKIP 没找到 Playwright（可用 PLAYWRIGHT_PATH 指定）'); return; }
const ONLY = process.env.ONLY || '', tests = [], test = (name, fn) => tests.push([name, fn]);
const SRC = '面板素材/场景/工作室.js', code = () => fs.readFileSync(process.env.STUDIO_OLD ? path.join(process.env.STUDIO_OLD, '场景/工作室.js') : path.join(root, SRC), 'utf8');
let browser, base;
const open = (o = {}) => H.open(browser, base, { theme: 'obsidian', w: 960, h: 640, ...o });
/* 冻结时间里的一帧：画两遍（第二遍的遮蔽和第一遍一致），取回像素 */
const GRAB = `window.__grab = () => { const { renderer, composer, gtao } = HALL, g = renderer.getContext(), w = g.drawingBufferWidth, h = g.drawingBufferHeight; gtao.reuse = false; composer.render(); composer.render(); const p = new Uint8Array(w * h * 4); g.readPixels(0, 0, w, h, g.RGBA, g.UNSIGNED_BYTE, p); return p; };
window.__diff = (a, b) => { let same = 0, max = 0; for (let i = 0; i < a.length; i += 4) { let d = 0; for (let k = 0; k < 4; k++) d = Math.max(d, Math.abs(a[i + k] - b[i + k])); if (!d) same++; max = Math.max(max, d); } return { same: same / (a.length / 4), max }; };
window.__mean = (a) => { let s = 0, n = 0; for (let i = 0; i < a.length; i += 4) if (a[i + 3]) { s += a[i] + a[i + 1] + a[i + 2]; n += 3; } return s / n; };`;

/* ───────── 场景说真话：不开浏览器，42 种状态直接喂给导演 ───────── */
const NS = require(path.join(root, '面板素材/状态.js')), NAME = { claude: 'Claude', codex: 'Codex', antigravity: 'Antigravity', muse: 'Muse' };
function director(lang) {
  const w = globalThis.window; globalThis.window = {}; const at = path.join(root, '面板素材/语言/工作室.js'); delete require.cache[at]; require(at); const dict = globalThis.window.__STUDIO_I18N[lang]; if (w) globalThis.window = w; else delete globalThis.window;
  const tr = (k, v = {}) => { assert.ok(dict[k] != null, `${lang} 缺词：${k}`); return dict[k].replace(/\{(\w+)\}/g, (_, n) => v[n] ?? ''); }, s = code(), name = NAME;
  const ctx = vm.createContext({ NowState: NS, curLang: () => lang, Date, hourOf: (x) => x.hourOverride ?? 12, Mem: { canon: (e) => e || '', name: (e) => name[e] || e }, Pal: { agent: (e) => '#' + e }, tr, DWELL: 6, QUEUE: { n: 6 }, RUNNING: new Set(['run', 'think', 'mod', 'review']), Motion: { reduced: false }, VERIFY: { cycle: 9, top: 2.4, hand: 3.9, sort: 7.2 } });
  return { tr, ...vm.runInContext(s.slice(s.indexOf('function jobsOf(st)'), s.indexOf('const HAS_REACH')) + '\n({ direct, phaseText })', ctx) };
}
test('42 种状态、三种语言：灯只照正在写的人，没参加的合上电脑，皇冠只给主持人，说法和 状态.js 一样', async () => {
  const DO = ['think', 'read', 'search', 'shell', 'edit', 'write', 'tool', 'sum'], same = (a, b, m) => assert.deepEqual([...a].sort(), [...b].sort(), m); let checked = 0;
  const wait = /\[`panel\.st\.waitFor`, `([^`]*)`, `([^`]*)`, `([^`]*)`\]/.exec(fs.readFileSync(path.join(root, '面板素材/语言/面板.js'), 'utf8'));
  for (const [i, lang] of ['zh', 'en', 'ko'].entries()) {
    assert.equal(director(lang).tr('studio.act.waitFor', { name: '{name}' }), wait[i + 1], lang + '：「等谁」要和右栏一样');
    const { direct, tr } = director(lang), word = (k, v) => NS.word(k, lang, v), doing = new Set([...DO.map((k) => tr('studio.talk.' + k)), word('seat.write'), word('guest.writing')]);
    const say = { run: (t) => doing.has(t), done: (t) => [word('seat.done'), word('guest.returned')].includes(t), wait: (t, id, jobs) => jobs.some((j) => j.sender === id && t === tr('studio.act.waitFor', { name: NAME[j.engines[0]] })), start: (t) => t === word('seat.start'), fail: (t) => [word('seat.fail'), word('guest.failed')].includes(t),
      queue: (t) => t.startsWith(word('queued')), out: (t) => t.startsWith(word('guest.out')), slow: (t) => NS.LANGS ? true : t.length > 0 };
    for (const key of H.keys) {
      const s = hall(key, { extra: { hourOverride: 14 } }), d = direct(s, s.members, 0), jobs = s.jobs.filter((j) => j.now), at = `${lang} ${key}：`; if (!jobs.length && !s.guests.length) continue; checked++;
      const run = jobs.filter((j) => j.now.state === 'running'), writes = new Set([...run.flatMap((j) => j.now.seats.filter((x) => x.state === 'write').map((x) => x.id)), ...s.guests.filter((g) => g.state === 'writing').map((g) => g.id)]);
      same(d.lights.map((l) => l.id), writes, at + '灯照的和在写的不一样');
      for (const [id, y] of Object.entries(d.says)) { const t = y.text || tr('studio.talk.' + y.key); assert.ok(say[y.kind]?.(t, id, jobs), `${at}${id} 头顶写着「${t}」（${y.kind}）`); }
      for (const j of run) for (const x of j.now.seats) if (x.state === 'write' && NS.quietFor(x)) assert.equal(d.says[x.id].text, word('quiet', { t: NS.span(NS.quietFor(x), lang) }), at + '很久没动静要写出来');
      const part = new Set(jobs.flatMap((j) => [...j.engines, j.mod, j.sender, ...j.now.seats.map((x) => x.id), ...(j.now.failed || [])]).filter(Boolean));
      if (jobs.length) for (const id of s.members) if (!s.guests.some((g) => g.id === id)) assert.equal(!!d.plan[id].shut, !part.has(id), `${at}${id} 的电脑`);
      const one = run.length === 1 && jobs.length === 1 ? run[0] : null, mod = one?.now.seats.find((x) => x.seat === 'mod')?.id;
      if (one) { same(s.members.filter((id) => d.plan[id].crown), mod ? [mod] : [], at + '皇冠'); assert.ok(d.board.phase.startsWith(NS.phase(one.now, lang)), at + d.board.phase); assert.equal(!!d.shelfLit, one.now.phase === 'verify', at + '书架灯'); }
      if (one && one.now.phase === 'verify' && one.now.verify) { assert.deepEqual([...d.board.verify], one.now.verify, at + '议题板的 3/9'); assert.ok(!Object.keys(d.says).length, at + '核验不算在成员头上'); }
    }
  }
  assert.ok(checked >= 75, '只核对了 ' + checked);
});
test('没有 now 的旧数据照常演，不报错；排队的说法和有 now 时一样', async () => {
  const { direct } = director('zh');
  for (const lang of ['zh', 'en', 'ko']) for (const [ahead, want] of [[3, NS.word('queued', lang) + ' · ' + NS.word('ahead', lang, { n: 3 })], [0, NS.word('queued', lang)], [undefined, NS.word('queued', lang)]]) {
    const { phaseText } = director(lang), old = { kind: 'ask', state: 'queued', queue: { ahead } };
    assert.equal(phaseText(old), want, `${lang}：前面 ${ahead} 个`); assert.equal(phaseText({ ...old, now: { state: 'queued', ahead, seats: [] } }), want, `${lang}：有 now，前面 ${ahead} 个`);
  }
  for (const key of H.keys) { const s = hall(key, { bare: true, extra: { hourOverride: 14 } }), d = direct(s, s.members, 0); assert.ok(d.board.mode && s.members.every((id) => d.plan[id]), key); }
});

/* ───────── 场景说真话：在小屋里看 ───────── */
const DAY = { hourOverride: 14 }, seen = (page) => page.evaluate(() => ({ who: Object.fromEntries(HALL.debugState().map((x) => [x.id, x])), tags: HALL.debugTalk().tags, beat: HALL.debugBeat() }));
/* 停掉自己的帧循环，时间只由 settle 推着走：电脑忙不忙，演到第几秒都一样。面板刷新时会叫它接着跑，所以按住不放，直到 free() */
const hold = (page, on) => page.evaluate((x) => { if (!window.__pause) { window.__pause = HALL.pause.bind(HALL); HALL.pause = (y = true) => window.__pause(window.__held || y); } window.__held = x; HALL.pause(x); }, on);
const free = async (page) => { await hold(page, false); await sleep(300); };
const play = async (page, key, sec, more = {}) => { await hold(page, true); if (key) await page.feed(hall(key, { extra: { ...DAY, ...more } })); await page.evaluate((n) => { if (n > .4) HALL.settle(n - .2); HALL.settle(.1); HALL.settle(.1); }, sec); await sleep(120); return seen(page); };   // 每次 settle 只画一帧，标签多给两帧落位
test('灯、电脑、标签：照着在写的人；标签在自己头顶、带尾巴、不压别人的头', async () => {
  const { page, close } = await open({ w: 1280, h: 800, state: hall('agOff', { extra: DAY }) });
  for (const key of ['cross3', 'askRun', 'seatFail', 'open1', 'agBeside', 'queuedOnly']) {
    const s = await play(page, key, 9), now = hall(key).jobs[0].now, writes = now.state === 'running' ? now.seats.filter((x) => x.state === 'write').map((x) => x.id) : [];
    assert.deepEqual(Object.keys(s.who).filter((id) => s.who[id].lit > .1).sort(), [...new Set(writes)].sort(), key + '：灯');
    if (key === 'askRun') { assert.ok(s.who.antigravity.lid < -1.5, '不在这一场的电脑没有合上'); assert.ok(s.who.claude.lid > 0 && s.who.codex.lid > 0, '在场的电脑要开着'); }
    const heads = await page.evaluate(() => HALL.debugState().filter((x) => x.visible).map((x) => { const c = HALL.critters[x.id], p = c.root.position, [px, py] = HALL.project(p.x, p.y + c.topY, p.z), r = Math.hypot(...[0, 1].map((i) => HALL.project(p.x, p.y + c.topY - c.radius, p.z)[i] - [px, py][i])); return { id: x.id, x: px, y: py, r }; }));
    for (const t of s.tags) {
      const { x0: x, y0: y, x1, y1 } = t.rect, w = x1 - x, h = y1 - y, mid = x + w / 2, own = heads.find((q) => q.id === t.id); assert.ok(Math.hypot(mid - own.x, y + h - own.y) < 70, `${key} ${t.id}：标签离主人 ${Math.round(Math.hypot(mid - own.x, y + h - own.y))} 像素`);
      for (const q of heads) if (q.id !== t.id) { const cy = q.y + q.r * .8, dx = Math.max(x - q.x, 0, q.x - x - w), dy = Math.max(y - cy, 0, cy - y - h); assert.ok(Math.hypot(dx, dy) > q.r * .6, `${key}：${t.id} 的标签压在 ${q.id} 头上`); }
    }
    const tails = await page.evaluate(() => [...document.querySelectorAll('.hall3d-talk svg[aria-hidden] path[stroke-width="1"]')].filter((e) => e.getAttribute('d') && e.getBoundingClientRect().width > 3).length); assert.ok(tails >= s.tags.length, `${key}：${s.tags.length} 个标签只有 ${tails} 条小尾巴`);
  }
  for (const [key, n] of [['queued', { running: 1, queued: 1 }], ['many', { running: 3, queued: 1 }]]) { await play(page, key, 2); const board = await page.evaluate(() => [...document.querySelectorAll('#hallHost .hall3d-tag')].map((e) => e.textContent).find((t) => t.startsWith('议题板'))); assert.equal(board, '议题板' + NS.countText(n, 'zh'), '排队的不能算作正在进行'); }
  assert.deepEqual(page.errs, []); await close();
});
test('核验：书架亮起来、有人爬梯取书；核完灯灭', async () => {
  const { page, close } = await open({ state: hall('cross3', { extra: DAY }) }); let s = await play(page, null, 3); assert.equal(s.beat.shelf, 0);
  await play(page, 'verify', 6); let up = 0; const acts = new Set();
  for (let i = 0; i < 20; i++) { s = await play(page, null, .5); acts.add(s.who.claude.act); up = Math.max(up, await page.evaluate(() => HALL.critters.claude.root.position.y)); }
  assert.ok(s.beat.shelf > .9, '书架没有亮'); assert.ok(up > .15, '没有爬上梯子：' + up.toFixed(2)); assert.ok(acts.has('fetch'), [...acts].join()); assert.ok(s.who.codex.goal.startsWith('shelf'), s.who.codex.goal);
  assert.ok(Object.values(s.who).every((x) => x.lit < .05), '核验由系统做，不照成员');
  s = await play(page, 'debDone', 6); assert.ok(s.beat.shelf < .05, '核完了书架还亮着'); assert.deepEqual(page.errs, []); await close();
});
/* 记下议题板上写过的每一段字 */
const LOG = `{ const P = CanvasRenderingContext2D.prototype, f = P.fillText; window.__ink = []; P.fillText = function (t, x, y) { if (this.canvas.width === 1536) { const w = this.measureText(t).width, x0 = this.textAlign === 'right' ? x - w : this.textAlign === 'center' ? x - w / 2 : x; window.__ink.push({ t, x0, x1: x0 + w, px: +this.font.match(/([\\d.]+)px/)[1] }); } return f.apply(this, arguments); }; }`;
test('待核实：停在总结、核验的会商不演——没有灯、书架不亮、没人站上椅子，字也不说在核验', async () => {
  const { page, close } = await open({ state: hall('cross3', { extra: DAY }) }); await play(page, null, 3); await page.evaluate(LOG);
  for (const key of ['sum', 'verify']) {
    const st = hall(key, { extra: DAY }); for (const j of [...st.jobs, ...Object.values(st.live || {})]) if (j.now) j.now.state = 'unknown';   // 程序没了动静：席位还留着最后那一刻的样子
    assert.ok(st.jobs[0].now.phase, key); await hold(page, true); await page.evaluate((x) => { window.__ink = []; window.__feed = x; HALL.update(); }, st); const s = await play(page, null, 8);
    assert.ok(Object.values(s.who).every((x) => x.lit < .05), `${key}：还亮着灯 ` + JSON.stringify(s.who)); assert.ok(s.beat.shelf < .05, key + '：书架还亮着');
    assert.ok(Object.values(s.who).every((x) => !['speak', 'fetch'].includes(x.act) && !String(x.goal).startsWith('shelf')), `${key}：` + JSON.stringify(s.who));
    const said = await page.evaluate(() => ({ board: window.__ink.map((x) => x.t), tags: [...document.querySelectorAll('#hallHost .hall3d-tag')].map((e) => e.textContent).join(' | ') }));
    assert.ok(said.board.includes('待核实') && !said.board.some((t) => /核验|\d\/\d|总结/.test(t)), `${key}：议题板写着 ` + said.board.join(' | ')); assert.doesNotMatch(said.tags, /正在核验|系统核验|\d\/\d/, `${key}：` + said.tags);
  }
  assert.deepEqual(page.errs, []); await close();
});
test('Muse：交出去坐着看信；写回时才打字、才有灯；带回、没收回、撤掉各演各的；满一小时离场挂牌子', async () => {
  const html = fs.readFileSync(path.join(root, '面板.html'), 'utf8');   // 面板自己有 onTopic 就在它里面记一笔，还没有就现接一个
  const topic = html.includes('onTopic: key => {') ? html.replace('onTopic: key => {', 'onTopic: key => { window.__topic = key;') : html.replace('.mount(host, hallState, {', '.mount(host, hallState, {onTopic: (k) => { window.__topic = k; }, '); assert.notEqual(topic, html);
  const { page, close } = await open({ w: 1280, h: 800, files: { '面板.html': topic }, state: hall('agOff', { extra: { ...DAY, agOff: false } }) }), text = (s) => s.tags.map((t) => t.id + ' ' + t.text).join('|');
  let s = await play(page, 'museWait', 12); assert.equal(s.who.muse.act, 'letter'); assert.ok(s.who.muse.lid < -1.5 && s.who.muse.lit < .05, '看信时电脑合着、没有灯'); assert.match(text(s), /^muse 已交出/);
  s = await play(page, 'museWriting', 5); assert.equal(s.who.muse.act, 'type'); assert.ok(s.who.muse.lid > 0 && s.who.muse.lit > .3); assert.equal(text(s), 'muse 正在写回');
  s = await play(page, 'museBack', 3); assert.equal(text(s), 'muse 已带回'); assert.equal(s.who.muse.act, 'present'); s = await play(page, null, 20); assert.ok(!s.who.muse, '带回以后要离场');
  await play(page, 'museWriting', 12); s = await play(page, 'museFail', 3); assert.equal(text(s), 'muse 没有收回'); s = await play(page, null, 20); assert.ok(!s.who.muse);
  await play(page, 'museWriting', 12); await page.feed(hall('museBack', { extra: { ...DAY, returns: [] } })); let words = ''; for (let i = 0; i < 24 && (i < 4 || s.who.muse); i++) { s = await play(page, null, 1); words += text(s); } assert.ok(!s.who.muse, '撤掉的交接也要离场'); assert.ok(!/带回|收回/.test(words), '撤掉的交接不该演带回：' + words);
  s = await play(page, 'museLate', 14); assert.ok(!s.who.muse, '满一小时要离场'); assert.ok(s.beat.late, '门把手上没有牌子');
  await free(page); const at = await page.evaluate(() => { const b = document.querySelector('.hall3d-canvas').getBoundingClientRect(), p = HALL.scene.getObjectByName('late').position, [x, y] = HALL.project(p.x, p.y - .27, p.z); return [b.x + x, b.y + y]; }); await page.mouse.move(...at); await sleep(400);
  assert.match(await page.evaluate(() => document.querySelector('.hall3d-hint').textContent), /Muse · 还没带回/, '指着牌子要写清楚'); await page.mouse.click(...at); await sleep(200); assert.ok(await page.evaluate(() => window.__topic), '点牌子要打开话题');
  assert.deepEqual(page.errs, []); await close();
});
test('夜里只有交接在进行：不熄灯，交出的人坐在位子上；都忙完了才睡', async () => {
  const { page, close } = await open({ state: hall('museWait', { extra: { hourOverride: 2 } }) });
  let s = await play(page, null, 10); assert.ok(!s.beat.night); assert.equal(s.who.claude.goal, 'seat'); assert.equal(s.who.muse.act, 'letter');
  s = await play(page, 'agOff', 14, { hourOverride: 2, agOff: false }); assert.ok(s.beat.night); assert.ok(['claude', 'codex', 'antigravity'].every((id) => s.who[id].act === 'sleep'), JSON.stringify(s.who)); assert.deepEqual(page.errs, []); await close();
});
test('断线：全场停在那一刻、暗一档、停稳以后不再出帧；连上从同一刻接着动', async () => {
  const { page, close } = await open({ state: hall('cross3', { extra: DAY }) }); await play(page, null, 6); await free(page);
  await page.evaluate(() => { const push = HALL.update; window.__pushed = 0; HALL.update = function (...a) { window.__pushed++; return push.apply(this, a); }; });   // 面板每两秒推一次状态，推一次画一帧
  const at = () => page.evaluate(() => ({ t: HALL.simTime(), n: window.__studioFrames, p: window.__pushed, f: HALL.debugFrame(), e: HALL.renderer.toneMappingExposure })), stale = (on) => page.evaluate((x) => { const F = NowState.Feed; window.__beat ??= F.beat; if (x) F.beat(Date.now() / 1000); F.beat = x ? () => {} : window.__beat; F.set(x); }, on);   // 面板每秒都在报平安，断开时先不让它报
  const a = await at(); assert.ok(!a.f.held && a.e === 1); await stale(true); await page.waitForFunction(() => HALL.debugFrame().dim === 1 && !HALL.debugFrame().fx, null, { timeout: 15000 }); await sleep(900);
  const b = await at(); await sleep(3000); const c = await at(); assert.ok(b.f.held && b.e < .75, '没有暗下来 ' + b.e); assert.equal(c.t, b.t, '停住以后时间还在走'); assert.ok(c.n - b.n <= c.p - b.p, `停稳了还在出帧：面板推了 ${c.p - b.p} 次，画了 ${c.n - b.n} 帧`);
  await page.evaluate(() => HALL.setCamera('seats')); await page.waitForFunction((n) => window.__studioFrames > n + 2, c.n, { timeout: 15000 }); assert.equal(await page.evaluate(() => HALL.camera()), 'seats', '停住时也能换镜头');
  await stale(false); await page.waitForFunction((t) => HALL.simTime() > t, c.t, { timeout: 15000 }); const d = await at(); assert.ok(d.t - c.t < 1.5, '连上以后跳过了 ' + (d.t - c.t).toFixed(1) + ' 秒'); await page.waitForFunction(() => HALL.renderer.toneMappingExposure === 1, null, { timeout: 15000 });
  // 演示不受影响
  await page.evaluate(() => HALL.setDemo(true)); await stale(true); const e = await at(); await sleep(800); assert.ok((await at()).t > e.t, '演示不该跟着停'); assert.deepEqual(page.errs, []); await close();
});
test('断线时换主题：天空、灯光当场换到位，连上以后不再变', async () => {
  const lights = (page) => page.evaluate(() => { const o = { env: HALL.scene.environmentIntensity }; let n = 0, fades = 0; HALL.scene.traverse((x) => { if (x.isLight) o[x.type + n++] = x.intensity; if (x.name === 'skyFade' && x.visible) fades++; }); return { o, fades }; });
  for (const [from, to] of [['light', 'obsidian'], ['obsidian', 'light']]) {
    const { page, close } = await open({ theme: from, state: hall('cross3', { extra: DAY }) }); await play(page, null, 6); await free(page);
    const stale = (on) => page.evaluate((x) => { const F = NowState.Feed; window.__beat ??= F.beat; if (x) F.beat(Date.now() / 1000); F.beat = x ? () => {} : window.__beat; F.set(x); }, on);
    await stale(true); await page.waitForFunction(() => HALL.debugFrame().dim === 1 && !HALL.debugFrame().fx, null, { timeout: 15000 }); await sleep(700);
    const was = await lights(page); await page.evaluate((t) => HALL.setTheme({ light: 'porcelain' }[t] || t), to); await sleep(900); const held = await lights(page);
    assert.notDeepEqual(held.o, was.o, '灯光没有换'); assert.equal(held.fades, 0, '窗外还盖着旧主题的天空');
    await stale(false); await play(page, null, 12); const live = await lights(page);
    for (const k of Object.keys(live.o)) assert.ok(Math.abs(live.o[k] - held.o[k]) <= Math.max(.03, live.o[k] * .03), `${from}→${to} ${k}：断线时 ${held.o[k].toFixed(3)}，连上以后 ${live.o[k].toFixed(3)}`);
    assert.deepEqual(page.errs, []); await close();
  }
});
test('减动效：没有呼吸和走路，Muse 带回以后座位和议题板都收好', async () => {
  const { page, close } = await open({ reduce: true, state: hall('museWriting', { extra: { ...DAY, agOff: false } }) }); await play(page, null, 4); const board = () => page.evaluate(() => HALL.debugBoard()), was = await board();
  assert.ok(await page.evaluate(() => [...document.querySelectorAll('.hall3d-talk .ns-beat')].every((e) => getComputedStyle(e).animationName === 'none' || getComputedStyle(e).animationPlayState === 'paused')), '减动效时还在呼吸');
  await play(page, 'museBack', 4); const back = await board(); const s = await play(page, null, 6); assert.ok(!s.who.muse); assert.notEqual(await board(), back, '议题板还停在交接上'); assert.notEqual(back, was); assert.deepEqual(page.errs, []); await close();
});

/* ───────── 减负 ───────── */
test('遮蔽并进输出：和原来的三步画法比，每个像素最多差 1，第二张缓冲从不使用', async () => {
  for (const theme of ['light', 'dark', 'glass', 'obsidian']) {
    const { page, close } = await open({ theme, state: hall('cross3', { extra: { hourOverride: 14 } }) });
    await page.evaluate((s) => { eval(s); HALL.settle(4); HALL.pause(true); }, GRAB); await sleep(150);
    const r = await page.evaluate(async () => {
      const T = await import('three'), at = 'three/addons/postprocessing/', { EffectComposer } = await import(at + 'EffectComposer.js'), { RenderPass } = await import(at + 'RenderPass.js'), { GTAOPass } = await import(at + 'GTAOPass.js'), { OutputPass } = await import(at + 'OutputPass.js');
      const { renderer, scene, composer, gtao } = HALL, cam = gtao.camera, now = window.__grab();
      const ref = new EffectComposer(renderer, new T.WebGLRenderTarget(4, 4, { type: T.HalfFloatType, samples: 4 })), a = new GTAOPass(scene, cam, 4, 4), u = gtao.gtaoMaterial.uniforms, p = gtao.pdMaterial.uniforms;
      a.updateGtaoMaterial({ radius: u.radius.value, distanceExponent: u.distanceExponent.value, thickness: u.thickness.value, scale: u.scale.value, samples: gtao.gtaoMaterial.defines.SAMPLES, distanceFallOff: u.distanceFallOff.value });
      a.updatePdMaterial({ lumaPhi: p.lumaPhi.value, depthPhi: p.depthPhi.value, normalPhi: p.normalPhi.value, radius: p.radius.value, rings: gtao.pdRings, samples: gtao.pdSamples });
      a.pdMaterial.uniforms.tNoise.value = gtao.pdNoiseTexture; a.gtaoMaterial.uniforms.tNoise.value = gtao.gtaoNoiseTexture;   // 噪点图每个实例随机生成，用同一张才能逐像素比
      a.blendIntensity = gtao.blendIntensity; a._overrideVisibility = gtao._overrideVisibility;
      ref.addPass(new RenderPass(scene, cam)); ref.addPass(a); ref.addPass(new OutputPass()); ref.setSize(composer._width, composer._height);
      ref.render(); ref.render(); const g = renderer.getContext(), old = new Uint8Array(now.length); g.readPixels(0, 0, g.drawingBufferWidth, g.drawingBufferHeight, g.RGBA, g.UNSIGNED_BYTE, old);
      a.enabled = false; ref.render(); const bare = new Uint8Array(now.length); g.readPixels(0, 0, g.drawingBufferWidth, g.drawingBufferHeight, g.RGBA, g.UNSIGNED_BYTE, bare);
      const has = (t) => { const q = renderer.properties.get(t); return !!(q.__webglFramebuffer || q.__webglMultisampledFramebuffer); };
      return { ...window.__diff(old, now), ao: 1 - window.__diff(bare, now).same, second: has(composer.renderTarget1), first: has(composer.renderTarget2) };
    });
    assert.ok(r.max <= 1 && r.same > .97, `${theme}：最多差 ${r.max}，完全一样的占 ${(r.same * 100).toFixed(1)}%`);
    assert.ok(r.ao > .05, theme + '：遮蔽没有画出来'); assert.ok(r.first && !r.second, theme + '：第二张缓冲不该占显存'); assert.deepEqual(page.errs, []); await close();
  }
});
test('看不见满 30 秒归还画面缓冲；回来先恢复大小再画第一帧，画面一样', async () => {
  const s = code(); assert.ok(s.includes('const REST_AFTER = 30000;'), '30 秒的常量不见了');
  const { page, close } = await open({ files: { [SRC]: s.replace('const REST_AFTER = 30000;', 'const REST_AFTER = 1500;') }, state: hall('cross3', { extra: { hourOverride: 14 } }) });
  await page.evaluate((x) => { eval(x); const c = HALL.composer, f = c.render.bind(c); window.__drawn = []; c.render = (...a) => { window.__drawn.push(c.renderTarget2.width); return f(...a); }; HALL.settle(2); }, GRAB);
  const size = () => page.evaluate(() => { const { composer: c, gtao: g } = HALL; return [c.renderTarget1, c.renderTarget2, g.gtaoRenderTarget, g.pdRenderTarget, g.normalRenderTarget].map((t) => t.width); });
  const full = await size(); assert.ok(full.every((w) => w > 400), String(full));
  const hide = { 节奏轨道: ["document.querySelector('[data-act=studio-mode][data-mode=rhythm]').click()", "document.querySelector('[data-act=studio-mode][data-mode=room]').click()"],
    别的标签页: ["Object.defineProperty(document, 'hidden', { configurable: true, get: () => true }); document.dispatchEvent(new Event('visibilitychange'))", "delete document.hidden; document.dispatchEvent(new Event('visibilitychange'))"] };
  for (const [name, [off, on]] of Object.entries(hide)) {
    await page.evaluate(off); await sleep(200); assert.equal((await size())[1], full[1], name + '：刚离开不该马上放');
    await page.waitForFunction(() => HALL.composer.renderTarget2.width <= 2, null, { polling: 100, timeout: 8000 }).catch(() => { throw Error(name + '：缓冲没有放掉'); });
    assert.ok((await size()).every((w) => w <= 2), name + '：还有没放掉的 ' + await size());
    const n = await page.evaluate(() => (window.__drawn.length = 0, window.__studioFrames)); await page.evaluate(on); await page.waitForFunction((k) => window.__studioFrames > k, n, { timeout: 15000 });
    assert.ok((await page.evaluate(() => window.__drawn)).every((w) => w === full[1]), name + '：第一帧的大小不对');
  }
  const same = await page.evaluate(() => { HALL.pause(true); const { composer: c } = HALL, w = c._width, h = c._height, a = window.__grab(); c.setSize(1, 1); c.setSize(w, h); return window.__diff(a, window.__grab()); });
  assert.deepEqual(same, { same: 1, max: 0 }); assert.deepEqual(page.errs, []); await close();
});
/* ───────── 修过的毛病 ───────── */
test('小家伙：螃蟹说话时钳子真的张开；变灰时腮红和花纹不发白；走路时肩膀不往后偏', async () => {
  const { page, close } = await open(); await page.evaluate(() => HALL.pause(true));
  const r = await page.evaluate(async () => {
    const m = await import('./面板素材/场景/小家伙.js'), T = await import('three'), v = new T.Vector3(), rgb = (c) => { const x = c.getHexString(); return [0, 2, 4].map((i) => parseInt(x.slice(i, i + 2), 16)); };
    const make = (id) => { const c = m.createCritter(id, { color: Palette.agent(id) }); c.ph = 1.3; c.rand = () => .5; return c; }, run = (c, t, n) => { for (let i = 0; i < n; i++) { c.idleNext = c.blinkAt = 1e9; c.update(t + i / 60, 1 / 60); } return t + n / 60; };
    // 钳口：上下两根钳指指尖的距离（上钳指固定，下钳指挂在 jaw 上）
    const crab = make('claude'), gap = () => Math.min(...crab.claws.map((q) => { crab.root.updateMatrixWorld(true); const up = q.jaw.parent.localToWorld(new T.Vector3(-.0617 * q.sx, .0162, 0)), low = q.jaw.localToWorld(new T.Vector3(-.1 * q.sx, .03, 0)); return up.distanceTo(low); }));
    crab.fixedPose = false; let t = run(crab, 10, 60); const rest = gap(); crab.clawOpen = 0; let open = 0; crab.setState('done'); for (let i = 0; i < 40; i++) { t = run(crab, t, 2); open = Math.max(open, gap()); }
    // 变灰：每块贴花都是「自己的颜色」往同一个灰里调
    const pale = []; for (const id of ['claude', 'codex', 'antigravity', 'muse']) { const c = make(id), own = c.decalMats.map((x) => rgb(x.color)); c.offManual = c.offK = 1; for (let i = 0; i < 20; i++) c.update(20 + i / 60, 1 / 60); c.recolor(); c.decalMats.forEach((x, i) => { const now = rgb(x.color), light = (q) => q[0] * .3 + q[1] * .59 + q[2] * .11; if (light(now) > Math.max(light(own[i]), 158) + 3) pale.push([id, own[i], now]); }); }
    // 走路：肩膀的前后位置不随身子摇
    const w = make('codex'); w.setState('walk'); const z = []; let at = 30; for (let i = 0; i < 90; i++) { at = run(w, at, 1); z.push(w.lieK || 0); }
    return { rest, open, pale, lie: Math.max(...z) };
  });
  assert.ok(r.open > r.rest * 1.35, `钳口：休息 ${r.rest.toFixed(3)}，张到最大 ${r.open.toFixed(3)}`); assert.deepEqual(r.pale, []); assert.equal(r.lie, 0, '走路被当成躺下'); assert.deepEqual(page.errs, []); await close();
});
test('走路绕开椅子：挨着自己的椅子站着时，重新找的路不穿过椅子', async () => {
  const s = code(), at = '    renderer, scene, critters: C, composer, gtao,'; assert.ok(s.includes(at)); const { page, close } = await open({ files: { [SRC]: s.replace(at, at + ' nav, spotPos,') } });
  for (const ids of [['claude', 'codex', 'antigravity'], ['claude', 'codex', 'antigravity', 'deepseek', 'qwen', 'kimi', 'grok', 'mistral']]) {
    const r = await page.evaluate((ids) => { HALL.setMembers(ids); const nav = HALL.nav; let tested = 0, bad = 0, none = 0;
      for (const id of HALL.members) { const ch = nav.chairs.find((c) => c.id === id), rr = HALL.critters[id].radius;
        for (let a = 0; a < 36; a++) for (const more of [.006, .02, .035]) { const d = ch.r + rr + more, x = ch.x + Math.sin(a * Math.PI / 18) * d, z = ch.z + Math.cos(a * Math.PI / 18) * d; if (nav.clear(x, z, nav.chairs) < rr + .004) continue;
          for (const spot of ['door', 'pad', 'window']) { const g = HALL.spotPos(id, { spot }), P = nav.plan(x, z, g.x, g.z, rr, [], id); tested++; if (!P) { none++; continue; } let m = 1e9; for (let i = 0; i < P.n; i++) m = Math.min(m, Math.hypot(P.xs[i] - ch.x, P.zs[i] - ch.z)); if (ch.r + rr - m >= .02) bad++; } } }
      let stuck = 0; for (const id of HALL.members) { const q = HALL.spotPos(id, { spot: 'seat' }), rr = HALL.critters[id].radius; for (const spot of ['door', 'pad', 'window']) { const g = HALL.spotPos(id, { spot }); if (!nav.plan(q.x, q.z, g.x, g.z, rr, [], id) || !nav.plan(g.x, g.z, q.x, q.z, rr, [], id)) stuck++; } }
      const own = HALL.navTest(); return { tested, bad, none, stuck, ok: own.ok }; }, ids);
    assert.ok(r.tested > 200, String(r.tested)); assert.deepEqual([r.bad, r.none, r.stuck, r.ok], [0, 0, 0, true], `${ids.length} 位：${JSON.stringify(r)}`);
  }
  assert.deepEqual(page.errs, []); await close();
});
test('议题板换行：长文件名、网址、哈希都不出界；英文「出错了」放得下', async () => {
  const s = code(), src = s.slice(s.indexOf('function fitText('), s.indexOf('function hourOf(')), { page, close } = await open({ lang: 'en', state: hall('agOff', { extra: DAY }) });
  const bad = await page.evaluate((src) => { const f = new Function(src + '; return { wrapText };')(), c = document.createElement('canvas').getContext('2d'), W = 1100, out = [];
    for (const n of [92, 64, 44]) for (const rows of [2, 3]) { c.font = `700 ${n}px "Segoe UI","Microsoft YaHei UI",sans-serif`; const hang = c.measureText('？').width * 2 + 1;
      for (const t of ['检查一下 Antigravity提示词_151628_final_version_for_review.md', 'https://example.com/someone/project/blob/main/a_very_long_file_name.py 看看', '哈希 ' + 'a1b2c3d4'.repeat(30), '真的吗' + '！'.repeat(80), 'C:\\Users\\someone\\very_long_folder_name\\another\\file.final.v2.docx', '啊'.repeat(200), '왜'.repeat(90)]) { const l = f.wrapText(c, t, W, rows), w = Math.max(...l.map((x) => c.measureText(x).width)); if (w > W + hang || l.length > rows) out.push([n, t.slice(0, 16), Math.round(w)]); } }
    return out; }, src); assert.deepEqual(bad, []);
  // 板子右边 1.5% 的一条里不该有字：和同一块空板比
  await play(page, 'askErr', 8); const edge = await page.evaluate(() => { const c = document.createElement('canvas'), i = new Image(); return new Promise((ok) => { i.onload = () => { c.width = i.width; c.height = i.height; const g = c.getContext('2d'); g.drawImage(i, 0, 0); const w = Math.round(i.width * .015), d = g.getImageData(i.width - w, 0, w, i.height).data; let lo = 255, hi = 0; for (let k = 0; k < d.length; k += 4) { lo = Math.min(lo, d[k]); hi = Math.max(hi, d[k]); } ok(hi - lo); }; i.src = HALL.debugBoard(); }); });
  assert.ok(edge < 24, '标题顶到了板边 ' + edge); assert.deepEqual(page.errs, []); await close();
});
test('议题板第一行：没动静会自己写出来，最长的一句也不碰计时；核验的数字和标题一样大', async () => {
  const still = (st, sec) => { const at = Date.now() / 1000 - sec; for (const n of [...st.jobs.map((j) => j.now), ...Object.values(st.live || {}).map((l) => l.now)]) for (const s of n?.seats || []) if (s.state === 'write') s.seen = s.since = at; return st; };
  for (const lang of ['zh', 'en', 'ko']) {
    const { page, close } = await open({ lang, state: hall('agOff', { extra: DAY }) }); await page.evaluate(LOG);
    const ink = async (st, wait = 900) => { await page.evaluate((x) => { window.__feed = x; HALL.update(); window.__ink = []; }, st); await sleep(wait);   // 换数据和清记录在同一拍里，中间不会夹进一帧旧的
      return page.evaluate(() => window.__ink); };
    const long = await ink(still(hall('wrapping', { extra: DAY }), 1500)), clock = long.filter((x) => /^\d+:\d\d/.test(x.t)).at(-1), step = long.filter((x) => x.t.includes(' · ')).at(-1), t = NS.word('quiet', lang, { t: NS.span(1500e3, lang) });
    assert.ok(step && step.t.includes(t), `${lang} 没写出多久没动静：${step?.t}`); assert.ok(!step.t.includes('…') && step.x1 + 24 < clock.x0, `${lang} 步骤字碰到计时：${Math.round(step.x1)} / ${Math.round(clock.x0)}`);
    if (lang === 'zh') {
      const before = await ink(still(hall('cross3', { extra: DAY }), 30)); assert.ok(!before.some((x) => x.t.includes('没动静')), '还不到 90 秒就说没动静');
      const later = await ink(still(hall('cross3', { extra: DAY }), 87), 6000); assert.ok(later.some((x) => x.t.includes('没动静')), '没有新数据时，到点了也要自己写出来');
      const check = await ink(hall('verify', { extra: DAY })), num = check.filter((x) => x.t === '3/9').at(-1), title = Math.max(...check.filter((x) => /[\u4e00-\u9fff]{4}/.test(x.t)).map((x) => x.px)); assert.equal(num?.px, title);
    }
    assert.deepEqual(page.errs, []); await close();
  }
});
test('打开小屋：每次都是淡入，不会一下跳到全亮（第二次显卡里已有编好的着色器）', async () => {
  const init = `addEventListener('transitionrun', (e) => { if (e.propertyName === 'opacity' && e.target.classList?.contains('hall3d-canvas')) window.__fade = (window.__fade || 0) + 1; }, true);`;
  for (const n of [1, 2]) { const { page, close } = await open({ init, state: hall('cross3', { extra: DAY }) }); await page.waitForFunction(() => window.__fade, null, { timeout: 15000 }).catch(() => {}); await sleep(600); assert.equal(await page.evaluate(() => window.__fade || 0), 1, `第 ${n} 次打开：只该有一次淡入，不该先淡出`); assert.deepEqual(page.errs, []); await close(); }
});
test('聚光灯第一次亮、再熄灭，换过主题也一样：着色器都先在后台编好，画面不停住等它', async () => {
  // 「刚链接、同一帧就要用」的着色器：那一帧主线程得停下来等它编完。显卡没有缓存时，一次二十几份要停 6 秒
  const init = `(() => { let n = 0; const born = new WeakMap(), P = WebGL2RenderingContext.prototype, link = P.linkProgram, use = P.useProgram; window.__hot = 0; window.__linked = 0;
    const tick = () => { n++; requestAnimationFrame(tick); }; requestAnimationFrame(tick);
    P.linkProgram = function (p) { born.set(p, n); window.__linked++; return link.call(this, p); };
    P.useProgram = function (p) { if (p && born.get(p) === n) { window.__hot++; born.delete(p); } return use.call(this, p); }; })()`;
  const { page, close } = await open({ init, state: hall('agOff', { extra: DAY }) });
  await page.waitForFunction(() => !document.querySelector('.hall3d-canvas.is-warming'), null, { timeout: 30000 }); await sleep(800);
  const lit = (on) => page.waitForFunction((x) => { let s; HALL.scene.traverse((o) => { if (o.isSpotLight) s = o; }); return s.parent.visible === x && (!x || s.intensity > 1); }, on, { timeout: 40000, polling: 100 });
  const take = () => page.evaluate(() => { const r = [window.__hot, window.__linked]; window.__hot = window.__linked = 0; return r; });
  for (const [i, turn] of ['第一次', '换了主题以后'].entries()) {
    if (i) { await page.evaluate(() => HALL.setTheme('porcelain')); await sleep(1500); } await take();
    await page.feed(hall('askRun', { extra: DAY })); await lit(true); await sleep(600); const on = await take();
    await page.feed(hall('agOff', { extra: DAY })); await lit(false); await sleep(600); const off = await take();
    if (!i) assert.ok(on[1] >= 10, '亮灯应当用到另一套着色器，只编了 ' + on[1]);
    assert.ok(on[0] <= 4, `${turn}亮灯：有 ${on[0]} 份着色器是临时编的`); assert.ok(off[0] <= 4, `${turn}熄灯：有 ${off[0]} 份着色器是临时编的`);
    if (process.env.SHOW) console.log(turn, '亮', on, '熄', off);
  }
  assert.deepEqual(page.errs, []); await close();
});
test('拖动窗口大小、从节奏轨道回来，都不会闪一下空白', async () => {
  const { page, close } = await open({ state: hall('cross3', { extra: { hourOverride: 14 } }) });
  // 排在小屋自己的观察器后面、同一帧上屏之前：看画布正中有没有画面
  await page.evaluate(() => { window.__blank = []; const g = HALL.renderer.getContext(), px = new Uint8Array(4), host = document.querySelector('.hall3d-stage');
    new ResizeObserver(() => { if (!host.clientWidth) return; g.bindFramebuffer(g.FRAMEBUFFER, null); g.readPixels(g.drawingBufferWidth >> 1, g.drawingBufferHeight >> 1, 1, 1, g.RGBA, g.UNSIGNED_BYTE, px); window.__blank.push([host.clientWidth, px[3]]); }).observe(host); });
  await sleep(300); await page.evaluate(() => { window.__blank.length = 0; });
  for (const w of [930, 900, 870, 960]) { await page.setViewportSize({ width: w, height: 640 }); await sleep(120); }
  await page.click('[data-act=studio-mode][data-mode=rhythm]'); await sleep(300); assert.equal(await page.evaluate(() => document.querySelector('.hall3d-stage').clientWidth), 0, '节奏轨道没有打开');
  await page.click('[data-act=studio-mode][data-mode=room]'); await sleep(400);
  const seen = await page.evaluate(() => window.__blank); assert.ok(seen.length >= 5, '没有观察到改大小 ' + JSON.stringify(seen)); assert.ok(seen.every(([, a]) => a > 0), '有空白的一帧：' + JSON.stringify(seen));
  assert.deepEqual(page.errs, []); await close();
});
test('显卡重置以后，屋子和原来一样亮', async () => {
  for (const theme of ['light', 'obsidian']) {
    const { page, close } = await open({ theme, state: hall('agOff', { extra: { hourOverride: 14 } }) });
    const r = await page.evaluate(async (x) => {
      eval(x); const wait = (ms) => new Promise((f) => setTimeout(f, ms)); HALL.settle(3); HALL.pause(true); await wait(100);
      const a = window.__mean(window.__grab()), e = HALL.renderer.getContext().getExtension('WEBGL_lose_context');
      e.loseContext(); await wait(300); e.restoreContext(); await wait(600); HALL.pause(false); await wait(800); HALL.pause(true); await wait(100);
      return { before: a, after: window.__mean(window.__grab()) };
    }, GRAB);
    assert.ok(r.before > 20 && Math.abs(r.before - r.after) < 1.5, `${theme}：重置前 ${r.before.toFixed(1)}，之后 ${r.after.toFixed(1)}`); await close();
  }
});

(async () => {
  const v = await H.serve(); base = v.base; browser = await chromium.launch({ channel: 'chrome', headless: true, args: H.GL[process.env.GL || 'soft'] });
  let bad = 0, ran = 0;
  for (const [name, fn] of tests) {
    if (ONLY && !name.includes(ONLY)) continue;
    ran++; const at = Date.now();
    try { await fn(); console.log(`PASS ${name}  ${((Date.now() - at) / 1000).toFixed(1)} 秒`); } catch (e) { bad++; console.log(`FAIL ${name}\n     ${String(e.message || e).split('\n').slice(0, 6).join('\n     ')}`); for (const c of browser.contexts()) await c.close(); }
  }
  await browser.close(); v.close(); console.log(`${ran - bad}/${ran} 通过`); process.exit(bad ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
