// 状态.js：全站共用的名称、记号、秒表和「该不该动」。运行：node --test tests/panel_state.cjs
const test = require('node:test'), assert = require('node:assert/strict'), path = require('node:path'), fs = require('node:fs');
const FILE = path.join(__dirname, '..', '面板素材', '状态.js');
const fresh = () => { delete require.cache[require.resolve(FILE)]; return require(FILE); };
const at = (t, fn) => { const real = Date.now; Date.now = () => t; try { return fn(); } finally { Date.now = real; } };
const T = 1_800_000_000_000, S = T / 1000;

test('同一个阶段三种语言各只有一种叫法，独立作答不算在轮数里', () => {
  const N = fresh();
  assert.equal(N.phase({ phase: 'open', round: 0 }, 'zh'), '独立作答');
  assert.equal(N.phase({ phase: 'cross', round: 2 }, 'zh'), '质询 2');
  assert.equal(N.phase({ phase: 'cross', round: 1 }, 'en-US'), 'Round 1');
  assert.equal(N.phase({ phase: 'verify' }, 'ko'), '출처 확인');
  assert.equal(N.phase(null, 'zh'), '');
  assert.deepEqual([N.rounds(1, 'en'), N.rounds(2, 'en'), N.rounds(2, 'zh')], ['1 round', '2 rounds', '质询 2 轮']);
});

test('断线：12 秒没有新数据，秒表停在最后一次确认的时刻，恢复后跳到真实值', () => {
  const N = fresh(), seen = [];
  N.Feed.on((s) => seen.push(s));
  at(T, () => N.Feed.beat(S));
  at(T + 11_000, () => { assert.equal(N.Feed.check(), false); assert.equal(N.clock(N.since(S - 60)), '1:11'); });
  at(T + 13_000, () => { assert.equal(N.Feed.check(), true); assert.equal(N.clock(N.since(S - 60)), '1:00'); });
  at(T + 90_000, () => { N.Feed.check(); assert.equal(N.clock(N.since(S - 60)), '1:00', '断线以后不能接着走'); });
  at(T + 95_000, () => { N.Feed.beat(S + 95); assert.equal(N.clock(N.since(S - 60)), '2:35'); });
  assert.deepEqual(seen, [true, false]);
});

test('手机和电脑的钟差很多时，用时按电脑的钟算；同一台电脑的时延不当成钟差', () => {
  const N = fresh();
  at(T, () => { N.Feed.beat(S + 300); assert.equal(N.clock(N.since(S + 240)), '1:00'); });
  const M = fresh();
  at(T, () => { M.Feed.beat(S - 0.4); assert.equal(M.Feed.now(), T); });
});

test('直接打开的文件不会更新：一直是停住的样子', () => {
  const N = fresh();
  at(T, () => { N.Feed.snapshot(); assert.equal(N.Feed.stale, true); assert.equal(N.motion({ state: 'running' }, { state: 'write', since: S }), 'still'); });
  at(T + 60_000, () => assert.equal(N.Feed.now(), T));
});

test('只有真在写的席位才动；排队、启动、等候、交了稿、断线都不动；90 秒没动静就放慢', () => {
  const N = fresh(), run = { state: 'running' }, seat = (state, seen = S) => ({ state, since: S - 400, seen });
  at(T, () => {
    N.Feed.beat(S);
    assert.equal(N.motion(run, seat('write')), 'flow');
    for (const s of ['done', 'wait', 'start', 'fail']) assert.equal(N.motion(run, seat(s)), 'still', s);
    for (const s of ['queued', 'starting', 'done', 'error', 'interrupted', 'stopped', 'unknown']) assert.equal(N.motion({ state: s }, seat('write')), 'still', s);
    assert.equal(N.motion(run, seat('write', S - 91)), 'slow');
    assert.equal(N.word('quiet', 'zh', { t: N.span(N.quietFor(seat('write', S - 300)), 'zh') }), '5 分钟没动静');
    assert.equal(N.quietFor({ state: 'write', since: S - 10, seen: 0 }), 0, '刚派到活、还没有动作，不算没动静');
    assert.equal(N.guestMotion({ state: 'out' }), 'still', '只知道文字复制了，不能装作在写');
    assert.equal(N.guestMotion({ state: 'writing' }), 'flow');
    for (const k of ['out', 'writing', 'late', 'returned', 'failed']) assert.equal(new Set(['zh', 'en', 'ko'].map((l) => N.word('guest.' + k, l))).size, 3, k);
  });
  at(T + 20_000, () => { N.Feed.check(); assert.equal(N.motion(run, seat('write', S + 19)), 'still'); });
});

test('每种状态的记号形状都不同，颜色不是唯一的区别', () => {
  const N = fresh(), strip = (s) => N.glyph(s).replace(/ns-?\w*/g, '');
  const kinds = ['run', 'slow', 'start', 'queue', 'wait', 'done', 'fail', 'stop', 'out', 'unknown'];
  assert.equal(new Set(kinds.map(strip)).size, kinds.length);
  assert.equal(N.glyph('running'), N.glyph('write'));
  assert.equal(N.glyph('error'), N.glyph('fail'));
  assert.match(N.mark('queued'), /aria-hidden="true"/);
  assert.doesNotMatch(kinds.map((k) => N.glyph(k) + N.mark(k)).join(''), /NaN|undefined/);
});

test('会动的只有一圈，由外面一层 HTML 来动（不是 svg 本身），只动透明度和大小，每秒 30 格：主线程不用醒', () => {
  const N = fresh();
  for (const k of ['running', 'slow']) {
    const svgs = N.mark(k).match(/<svg.*?<\/svg>/g);
    assert.equal(svgs.length, 2, k);
    assert.deepEqual(svgs.map((x) => [/ns-beat/.test(x), /ns-ring/.test(x), /ns-core/.test(x)]), [[false, false, true], [false, true, false]], k);
    assert.equal(N.mark(k).includes(`<span class="ns-beat">${svgs[1]}</span>`), true, k);
  }
  for (const k of ['start', 'queue', 'wait', 'done', 'fail', 'stop', 'out', 'unknown']) assert.doesNotMatch(N.mark(k), /ns-beat/, k);
  assert.match(N.CSS, /overflow:clip/);                              // 不裁的话，旁边的字会被放到另一层去画，边缘会变
  const frames = N.CSS.match(/@keyframes ns-beat\{(.*)\}\n/)[1];
  assert.equal((frames.match(/step-end/g) || []).length, 54);        // 1.8 秒 × 30
  assert.deepEqual([...new Set([...frames.matchAll(/([a-z-]+):/g)].map((m) => m[1]))].sort(), ['animation-timing-function', 'opacity', 'transform']);
  assert.match(frames, /50\.000%\{opacity:0\.4200;transform:scale\(0\.9000\)/);
  assert.doesNotMatch(N.CSS, /\.ns-ring[^{]*\{[^}]*animation/, 'SVG 里面的图形不能带动画');
});

test('进行中排在排队前面，跑得最久的最前；计数把两者分开', () => {
  const N = fresh(), list = [
    { id: '排队2', now: { state: 'queued', ahead: 2 } }, { id: '新', now: { state: 'running', began: S - 10 } }, { id: '排队1', now: { state: 'queued', ahead: 1 } },
    { id: '启动', now: { state: 'starting', began: S - 5 } }, { id: '久', now: { state: 'running', began: S - 900 } }];
  assert.deepEqual(N.sortLive(list).map((x) => x.id), ['久', '新', '启动', '排队1', '排队2']);
  const n = N.count(list, [{ state: 'out' }, { state: 'late' }]);
  assert.deepEqual(n, { running: 3, queued: 2, out: 1 });
  assert.equal(N.countText(n, 'zh'), '3 进行 · 2 排队 · 1 交出');
  assert.equal(N.countText({ running: 0, queued: 1, out: 0 }, 'en'), '1 queued');
});

test('时间写法', () => {
  const N = fresh();
  assert.deepEqual([0, 9_000, 220_000, 3_725_000].map(N.clock), ['0:00', '0:09', '3:40', '1:02:05']);
  assert.deepEqual([300_000, 3_600_000, 4_500_000, 3 * 86_400_000].map((t) => N.span(t, 'zh')), ['5 分钟', '1 小时', '1 小时 15 分', '3 天']);
  assert.equal(N.since(undefined), null);
  assert.equal(N.since(0), null);
});

test('状态色写字的对比度在四个主题的底色上都够', () => {
  const N = fresh(), lum = (h) => { const c = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const block = (sel) => Object.fromEntries([...N.CSS.split('\n').find((l) => l.startsWith(sel)).matchAll(/--st-(\w+):(#[0-9A-F]{6})/gi)].map((m) => [m[1], m[2]]));
  const bg = { ':root': ['#FFFFFF', '#F4F3F0', '#E9EAF0'], '[data-theme="dark"]': ['#141922', '#1C222E'], '[data-theme="obsidian"]': ['#0B0B0D', '#17171B'] };
  for (const [sel, list] of Object.entries(bg)) for (const [k, c] of Object.entries(block(sel))) for (const b of list)
    assert.ok(ratio(c, b) >= 4.5, `${sel} ${k} ${c} 在 ${b} 上只有 ${ratio(c, b).toFixed(2)}`);
});

test('文件里没有本机路径，行尾统一', () => {
  const s = fs.readFileSync(FILE, 'utf8');
  assert.doesNotMatch(s, /[A-Z]:[\\/]{1,2}My Files/);
});

test('全页共用一只钟：看不见时停下，回来先补叫一次；没人用就不走，一处出错不耽误别处', () => {
  const vm = require('node:vm'), live = new Map(), late = []; let n = 0, on = null;
  const document = { hidden: false, addEventListener: (k, fn) => { if (k === 'visibilitychange') on = fn; } }, window = { document };
  vm.runInNewContext(fs.readFileSync(FILE, 'utf8'), { window, setInterval: (fn, ms) => { live.set(++n, [fn, ms]); return n; }, clearInterval: (id) => live.delete(id), setTimeout: (fn) => late.push(fn) });
  const tick = () => { for (const [fn] of [...live.values()]) fn(); }, hits = { a: 0, b: 0 }, N = window.NowState;
  assert.equal(live.size, 0);
  const a = N.every(() => { hits.a++; throw new Error('这一处坏了'); }), b = N.every(() => { hits.b++; if (hits.b === 4) b(); });
  assert.deepEqual([...live.values()].map((x) => x[1]), [1000], '只有一只');
  tick(); assert.deepEqual(hits, { a: 1, b: 1 }); assert.throws(late[0], /这一处坏了/);
  document.hidden = true; on(); assert.equal(live.size, 0, '看不见时停下'); const c = N.every(() => {}); assert.equal(live.size, 0, '看不见时登记的也先不走'); c();
  document.hidden = false; on(); assert.equal(live.size, 1); assert.deepEqual(hits, { a: 2, b: 2 }, '回来先补叫一次');
  tick(); tick(); tick(); assert.deepEqual(hits, { a: 5, b: 4 }, '在自己里面退订也行'); a(); assert.equal(live.size, 0);
  on(); assert.deepEqual([live.size, hits.a], [0, 5]);
});
