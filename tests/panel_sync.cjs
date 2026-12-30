const { test } = require('node:test');
require('./panel_members_navigation.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const studioVM = require('./fixtures/studio_vm.cjs');

const html = fs.readFileSync(path.join(__dirname, '..', '面板.html'), 'utf8');
const source = html.slice(html.indexOf('/* ---------- 数据：'), html.indexOf('function showNotice()'));
// v4.1：界面文字走 I18N（面板素材/语言.js + 语言/面板.js）；测试里照样加载真的词条，断言仍按中文界面写
const i18nCore = fs.readFileSync(path.join(__dirname, '..', '面板素材', '语言.js'), 'utf8');
const i18nPanel = fs.readFileSync(path.join(__dirname, '..', '面板素材', '语言', '面板.js'), 'utf8');
// v4.12：谁在做什么只从 now 读（视图/实况.js），名称和秒表都在 状态.js；这里装真的，画面（视图/实况画面.js）用空的顶替
const stateSource = fs.readFileSync(path.join(__dirname, '..', '面板素材', '状态.js'), 'utf8');
const liveUI = fs.readFileSync(path.join(__dirname, '..', '面板素材', '视图', '实况画面.js'), 'utf8').replace(/\r\n/g, '\n');
const liveSource = fs.readFileSync(path.join(__dirname, '..', '面板素材', '视图', '实况.js'), 'utf8');
function panel(http = true) {
  const live = {dataset: {}}, notice = {}, stale = {setAttribute(k,v){this[k]=v;}}, replies = [], requests = [];   // #live 的替身：setLive 会写 data-state
  const ctx = vm.createContext({
    HTTP: http, REMOTE: false, window: {}, navigator: { onLine: true }, document: { hidden: false, documentElement: { dataset: {} } },
    M: null, SEL: { type: 'home' }, MEM: new Map(), performance, LiveUI: { rail() {}, paint() {}, tick() {}, inspector() {} },
    T: s => { const t = s ? new Date(String(s).replace(' ', 'T')) : null; return t && !isNaN(t) ? t : null; }, Date, AbortController, setTimeout, clearTimeout, requestAnimationFrame: () => 1, cancelAnimationFrame() {},
    $: selector => selector === '#live' ? live : selector === '#staleClients' ? stale : notice,
    fetch: async (url, opts) => { requests.push(opts); return await replies.shift(); },
  });
  vm.runInContext(i18nCore, ctx);
  vm.runInContext(i18nPanel, ctx);
  vm.runInContext('var tr = (k, v) => window.I18N.t(k, v);', ctx);
  vm.runInContext(stateSource, ctx);
  vm.runInContext(liveSource, ctx);
  vm.runInContext('var NowState = window.NowState, Live = window.Live;', ctx);
  vm.runInContext(source, ctx);
  // This test exercises the real polling and validation code without rendering unrelated panel controls.
  vm.runInContext('scheduleRender = () => {}', ctx);
  return { ctx, run: js => vm.runInContext(js, ctx), live, stale, replies, requests };
}
const body = (id = 'A') => 'window.COUNCIL_DATA = ' + JSON.stringify({
  generated: '2026-11-20 08:00:00', jobs: [{ id }], threads: [],
}) + ';';
function reply(text, tag, age, status = 200) {
  const headers = new Headers({ ETag: tag });
  if (age !== undefined) headers.set('X-Council-Data-Age', String(age));
  return new Response(status === 304 ? null : text, { status, headers });
}

function topicParser(records = [], views = {}) {
  const ctx = vm.createContext({ records, T: value => new Date(value.replace(' ', 'T')), window: { COUNCIL_VIEW: views } });
  vm.runInContext(section(html, 'function parseTopicSections(', 'async function handoffSelected('), ctx);
  return (md, turns = []) => { Object.assign(ctx,{md,turns}); return vm.runInContext('parseTopicSections(md, records, turns)', ctx); };
}
const firstTurn = '## 2026-11-29 13:03:00 · Codex → Claude\n\nA question\n\n### 回复\n\nFirst paragraph';

test('the topic renderer and handoff parser keep headings inside the answer', () => {
  const answerTail = '\n\n### 回复\nSecond paragraph\n\n## 2026-11-30 发布 计划\n最后一段\n\n```md\n## 2026-11-30 12:00:00 · Codex → Claude\n### 回复\n```';
  const [turn, next] = topicParser()(firstTurn + answerTail + '\n\n## 2026-11-30 12:03:00 · Claude → Codex\n\nFollow-up\n\n### 回复\n\nSecond round');
  assert.equal(turn.q, 'A question');
  assert.equal(turn.a, 'First paragraph' + answerTail);
  assert.equal(next.a, 'Second round');
});

test('a cached topic only matches the record whose question is present', () => {
  const before = { id: 'shown', state: 'done', title: 'A question', finished: '2026-11-29 13:03:01' };
  const after = { ...before, id: 'unseen', title: 'Another question', finished: '2026-11-29 13:03:00' };
  const [turn] = topicParser([after, before], { shown: { question: 'Full original question', answer: 'Full structured answer' } })(firstTurn);
  assert.equal(turn.rec.id, before.id);
  assert.equal(topicParser([{ ...before, title: 'A' }])(firstTurn)[0].rec, null);
  assert.equal(turn.q, 'Full original question');
  assert.equal(turn.a, 'Full structured answer');
  assert.equal(topicParser([{ ...before, id: 'ambiguous' }, before])(firstTurn)[0].rec, null);
});

test('a topic can contain a handoff note without a session', () => {
  const parse = topicParser();
  assert.equal(parse('# Empty topic\n').length, 0);
  const [note] = parse('# Field notes\n\n## 2026-11-29 13:05:00 · 带回 · Claude Code\n\nNew findings.');
  assert.equal(note.k, 'note');
  assert.equal(note.text, 'New findings.');
  assert.equal(note.from, 'Claude Code');
});

test('a failed topic handoff retries the complete topic before reading any single record', async () => {
  const reads = [], dialogs = [], rec = {id:'round', thread:'topic'}, topic = {file:'topic.view.js', name:'topic'};
  const ctx = vm.createContext({
    canWrite: () => true, SEL:{type:'topic', key:'topic'}, dialogSerial:0, activeDialog:null, D:{home:'fixture'},
    topicRecs: () => [rec], M:{topics:new Map([['topic',topic]])}, window:{}, tr: x => x, esc:String,
    loadEntry(file, store, key, cb){ reads.push(file); cb(new Error('offline')); },
    dialog(options){ dialogs.push(options); return Promise.resolve(dialogs.length === 1); },
  });
  vm.runInContext(section(html, 'const handoffDrafts =', 'const KINDS =') + '}', ctx);
  await vm.runInContext('handoffSelected()', ctx);
  assert.deepEqual(reads, ['topic.view.js', 'topic.view.js']);
  assert.equal(dialogs.length, 2);
  assert.equal(dialogs[0].body, 'panel.ho.topicReadErr');
  assert.equal(dialogs[0].ok, 'panel.stats.retry');
});

test('handoff requires an explicit project directory shared across all rounds', () => {
  const ctx = vm.createContext({window:{}});
  vm.runInContext(section(html, 'function recordProject(', 'function projectSite(') +
    section(html, 'function handoffProjectDir(', 'async function handoffSelected('), ctx);
  const start = {id:'A', origin:{cwd:'C:/Launcher'}}, next = {id:'B', project_dir:'d:/work/repo/'};
  const details = new Map([['A',{project_dir:'D:\\Work\\Repo', project:{root:'C:/Launcher'}}]]);
  const dir = (records, views = details) => { Object.assign(ctx,{records,views}); return vm.runInContext('handoffProjectDir(records, views)',ctx); };
  assert.equal(dir([start]), 'D:\\Work\\Repo');
  assert.equal(dir([start,next]), 'D:\\Work\\Repo');
  assert.equal(dir([start,{...next,project_dir:'D:/different'}]), '');
  assert.equal(dir([start,{id:'unknown'}]), '');
  ctx.window.COUNCIL_VIEW={A:{project_dir:'D:/old',result_version:'old'}};
  assert.equal(dir([{...start,result_version:'new',project_dir:'D:/current'}],new Map()),'D:/current');
  delete ctx.window.COUNCIL_VIEW;
  assert.equal(dir([start], new Map([['A',{project:{root:'C:/Launcher'}}]])), '');
  assert.equal(dir([{id:'B',status:{project:{root:'C:/Launcher'}}}]), '');
  assert.equal(dir([start], new Map()), '');
});

test('markdown validates the header and preserves ordinary hyphenated cells', () => {
  const ctx = vm.createContext({ langAttr: () => '', inline: s => s });
  vm.runInContext(section(html, 'const esc =', 'const T =') + section(html, 'function md(src)', 'function renderTranscript('), ctx);
  const md = text => { ctx.text = text; return vm.runInContext('md(text)', ctx); };
  assert.match(md('| --- | --- |'), /<p>\| --- \| --- \|<\/p>/);
  assert.match(md('| <sample> | row |'), /&lt;sample&gt;/);
  const table = md('| Flag | Name |\n| :--- | ---: |\n| --list | Names |');
  assert.match(table, /<th>Flag<\/th>/);
  assert.match(table, /<td>--list<\/td>/);
  assert.match(md('| A | B |\n|:-:|--|\n|1|2|'), /<table>/);
  assert.doesNotMatch(md('|--|\n|--|\n---'), /<table>/);
});

test('all mounted messages retain their originals until their view is replaced', () => {
  let keys = [];
  const body = { scrollTop: 0, querySelectorAll: () => keys.map(raw => ({ dataset: { raw } })) };
  Object.assign(body, { classList: { toggle() {} } });
  const ctx = vm.createContext({ $: () => body, paneScrolled() {}, hashStr: s => Number(s.slice(1)), PANE_SIG: '', SEL: {}, TAB: null, LiveUI: { paint() {} } });
  vm.runInContext(section(html, 'const RAW =', 'const ICON_APP =') + section(html, 'let ENTERED =', 'function paneScrolled('), ctx);
  keys = vm.runInContext("Array.from({length: 602}, (_, i) => rawKey('m' + i))", ctx);
  vm.runInContext("setBody('', 'large')", ctx);
  ctx.first = keys[0]; ctx.last = keys.at(-1);
  assert.equal(vm.runInContext('RAW.get(first)', ctx), 'm0');
  assert.equal(vm.runInContext('RAW.get(last)', ctx), 'm601');
  keys = [];
  vm.runInContext("setBody('', 'empty')", ctx);
  assert.equal(vm.runInContext('RAW.size', ctx), 0);
});

test('dialog cancellation restores focus and preserves the underlying drawer state', async () => {
  const doc = {}, elements = new Map();
  const el = name => {
    if (!elements.has(name)) elements.set(name, {
      isConnected: true, inert: false, classList: { toggle() {} },
      focus() { doc.activeElement = this; }, getClientRects() { return [1]; },
    });
    return elements.get(name);
  };
  doc.activeElement = el('opener'); el('#app').inert = true;
  const ctx = vm.createContext({ document: doc, $: name => name === '#mBody textarea' ? null : el(name), tr: key => key });
  vm.runInContext(section(html, 'let activeDialog =', '/* ---------- 数据：'), ctx);
  const open = title => vm.runInContext("dialog({title:" + JSON.stringify(title) + ", body:'content'})", ctx);
  const one = open('One');
  assert.equal(doc.activeElement, el('#mCancel'));
  assert.equal(el('#setDrawer').inert, true);
  const two = open('Two');
  assert.equal(await one, false);
  el('#mCancel').onclick();
  assert.equal(await two, false);
  assert.equal(doc.activeElement, el('opener'));
  assert.equal(el('#setDrawer').inert, false);
  assert.equal(el('#app').inert, true);
});

test('only a visible terminal result with the selected record ID qualifies for a receipt', () => {
  const ctx = vm.createContext({});
  vm.runInContext(section(html, 'const isFinished =', 'const isUnread =') + section(html, 'function recordResultShown(', '/* 正文区'), ctx);
  const shown = (r, v, tab) => { Object.assign(ctx, { r, v, tab }); return vm.runInContext('recordResultShown(v, r, tab)', ctx); };
  const r = { id: 'old', kind: 'ask', state: 'done' }, v = { ...r, answer: 'Delivered answer' };
  assert.equal(shown(r, v), true);
  assert.equal(shown(r, { ...v, id: 'other' }), false);
  assert.equal(shown(r, { ...v, state: 'running' }), false);
  assert.equal(shown(r, { ...v, answer: '' }), false);
  assert.equal(shown({...r,result_version:'second'}, {...v,result_version:'first'}), false);
  assert.equal(shown({...r,result_version:'second'}, {...v,result_version:'second'}), true);
  const debate = { ...r, kind: 'debate' }, result = { ...debate, summary: 'Decision' };
  assert.equal(shown(debate, result, 'q'), false);
  assert.equal(shown(debate, result, 'sum'), true);
});

test('topic receipts require a visible, expanded, authoritative answer and honor an explicit focus', () => {
  const records = ['old', 'offscreen', 'partial', 'folded', 'missing'].map(id => ({id,kind:'ask',state:'done'}));
  const views = Object.fromEntries(records.slice(0,-1).map(r => [r.id,{...r,answer:'Complete result'}]));
  const nodes = records.map(r => ({
    isConnected:true, classList:{contains: () => false},
    previousElementSibling:{classList:{contains: cls => cls === 'bubble-body' || (cls === 'clamp' && r.id === 'folded')}},
    closest: () => ({dataset:{rid:r.id}}), querySelector: () => ({dataset:{raw:r.id}}),
  }));
  let deliver;
  const seen = [], loads = [];
  const ctx = vm.createContext({
    document:{hidden:false}, window:{COUNCIL_VIEW:views}, M:{recs:new Map(records.map(r=>[r.id,r]))},
    SEL:{type:'topic',focus:'old'}, delivered:new Set(), isUnread:() => true,
    $: selector => selector === '#pbd' ? {querySelectorAll:() => nodes} : {inert:false},
    RAW:new Map(records.map(r => [r.id, r.id === 'partial' ? 'Complete' : 'Complete result'])),
    markSeen(items){ seen.push(...items.map(r=>r.id)); },
    loadEntry(file, store, key){ loads.push(key); },
    IntersectionObserver:class {constructor(cb){ deliver = cb; } observe(){} disconnect(){} },
  });
  vm.runInContext(section(html, 'const isFinished =', 'const isUnread =') +
    section(html, 'let topicReceiptObserver;', '/* 话题的对话') +
    section(html, 'function recordResultShown(', '/* 正文区'), ctx);
  const show = visible => deliver(nodes.map((target,i) => ({target, isIntersecting:visible.includes(i), intersectionRect:{height:visible.includes(i) ? 10 : 0}})));
  vm.runInContext('watchTopicResults()', ctx);
  show([0,1,2,3,4]);
  assert.deepEqual(seen, ['old']);
  assert.deepEqual(loads, []);
  ctx.SEL = {type:'topic'};
  vm.runInContext('watchTopicResults()', ctx);
  show([0,2,3,4]);
  assert.deepEqual(seen, ['old','old']);
  assert.deepEqual(loads, ['missing']);
  show([1]);
  assert.equal(seen.at(-1), 'offscreen');
});

test('unread sync and delivery receipts distinguish omitted flow from a pending or historical receipt', async () => {
  const posts = [], app = { inert: false };
  const storage = new Map();
  const stubs = { sessionStorage: { getItem:k => storage.get(k), setItem:(k,v) => storage.set(k,v) }, document: {hidden:false},
    window:{COUNCIL_VIEW:{history:{status:{flow:[{k:'fetched'}]}}, detail:{flow:[]}}},
    observedEvents:new Map([['live',{events:new Map([['event',{k:'fetched'}]])}]]),
    $: () => app, HTTP: true, REMOTE: false, FILT: 'all', M: null, setTimeout() {}, clearTimeout() {},
    api: async (url, body) => { posts.push(Array.from(body.ids)); return {ok:true,confirmed:body.ids}; } };
  const ctx = vm.createContext({...stubs});
  vm.runInContext(section(html, 'const READ =', 'function itemHTML('), ctx);
  const older = { id: 'older', state: 'done', flow:[{k:'returned'}] }, received = { ...older, id: 'received', flow: [{k:'fetched'}] };
  ctx.records = [older, received, { ...older,id:'live' }, {id:'history',state:'done'}, {id:'unknown',state:'done'},
    {id:'detail',state:'done'}, {id:'unread',state:'done',u:1}, { id:'pending', state:'running' }];
  app.inert = true;
  vm.runInContext('markSeen(records)', ctx);
  assert.equal(vm.runInContext('seenQ.size', ctx), 0);
  app.inert = false;
  await vm.runInContext('markSeen(records); flushSeen()', ctx);
  await vm.runInContext('markSeen(records); flushSeen()', ctx);
  const refreshed = vm.createContext({...stubs,records:ctx.records});
  vm.runInContext(section(html, 'const READ =', 'function itemHTML('), refreshed);
  await vm.runInContext('markSeen(records); flushSeen()', refreshed);
  assert.deepEqual(posts, [['older','detail','unread']]);
});

test('a reload retains an error receipt until its version is acknowledged, and a resumed result stays unread', async () => {
  const store = new Map(), batches = [], versions = [], timers = [];
  const failed = {id:'retry', state:'error', finished:'first', u:1, result_version:'attempt-1'};
  const next = {...failed, state:'done', finished:'second', result_version:'attempt-2'};
  let snapshot = failed;
  const load = () => {
    const ctx = vm.createContext({
      sessionStorage:{getItem:k=>store.get(k), setItem:(k,v)=>store.set(k,v)},
      document:{hidden:false}, window:{}, $:()=>({}), HTTP:true, REMOTE:false, FILT:'all',
      M:{recs:new Map([[snapshot.id,snapshot]])}, D:{}, X:{}, pendingResult:null, failed, next,
      syncActivityTimer(){}, build(){}, renderQuota(){}, renderLive(){}, renderNav(){}, renderPane(){}, tick(){},
      observedEvents:new Map(), setTimeout:fn=>timers.push(fn), clearTimeout(){}, AbortSignal,
      api:async (_,body)=>{ batches.push(Array.from(body.ids)); versions.push({...body.versions}); return {ok:true}; },
      parseVar:JSON.parse, fetch:async()=>new Response(JSON.stringify({records:[snapshot]})),
    });
    vm.runInContext(section(html,'const READ =','function itemHTML(') +
      section(html,'function renderAll()', '/* 版本号'),ctx);
    return expr => vm.runInContext(expr, ctx);
  };
  load()('markSeen([failed])');
  assert.deepEqual(batches,[]);
  const refreshed = load();
  refreshed('renderAll()');
  while (refreshed('seenBusy')) await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(batches,[['retry']]);
  assert.equal(refreshed('seenQ.size'),1);
  snapshot = {...failed,u:0};
  await refreshed('flushSeen()');
  assert.equal(refreshed('seenQ.size'),0);
  assert.equal(refreshed('isUnread(next)'),true);
  assert.equal(refreshed('delivered.has(readKey(next))'),false);
  assert.equal(refreshed("isUnread({...failed, result_version:'same-second-retry'})"),true);
  assert.deepEqual(versions,[{retry:'attempt-1'},{retry:'attempt-1'}]);
  snapshot = {...failed,id:'later'};
  const live = load();
  live("markSeen([M.recs.get('later')]); M.recs.set('later', {...next,id:'later'})");
  await live('flushSeen()');
  assert.equal(live('seenQ.size'),0);
  assert.deepEqual(batches,[['retry'],['retry']]);
});

test('a deletion preview accepts only the acknowledged dry run and valid counts', async () => {
  const calls = [], result = { records: 1, topics: 0, skipped: [], dry_run: true };
  const ctx = vm.createContext({ tr: s => s, api: async (url, payload) => { calls.push(payload); return { ...result }; } });
  vm.runInContext(section(html, 'async function deletionPreview(', 'async function confirmDelete('), ctx);
  const preview = () => vm.runInContext("deletionPreview({records:['example'], purge:true})", ctx);
  assert.deepEqual(Array.from((await preview()).confirmed.records), ['example']);
  for (const spec of [{projects:['project A']}, {records:['example'], permanent:true}, {records:['example','skipped']}]){
    ctx.spec = spec;
    const limited = await vm.runInContext('deletionPreview(spec)', ctx);
    assert.equal(limited.error, 'panel.del.exactRequired');
    assert.equal(limited.confirmed, undefined);
  }
  result.record_ids = ['example']; result.topic_keys = [];
  const approved = await vm.runInContext("deletionPreview({projects:['project A'], purge:true})", ctx);
  assert.deepEqual(Array.from(approved.confirmed.records), ['example']);
  assert.deepEqual(Array.from(approved.confirmed.projects), []);
  result.records = 2; result.record_ids = ['example','example'];
  assert.equal((await preview()).error, 'panel.err.partial');
  result.records = 1; result.record_ids = []; assert.equal((await preview()).error, 'panel.err.partial'); result.record_ids = ['example'];
  result.dry_run = false;
  assert.equal((await preview()).error, 'panel.err.partial');
  result.dry_run = true; result.records = '1';
  assert.equal((await preview()).error, 'panel.err.partial');
  assert.ok(calls.every(request => request.dry_run === true));
});

test('a count-only service cannot enable confirmation for project cleanup or permanent deletion', async () => {
  for (const spec of [{projects:['fixture-project']}, {records:['fixture-record']}]){
    const calls = [], ok = {}, checkbox = {dataset:{o:'permanent'}, checked:false}, previewLine = {};
    const box = {querySelector:() => previewLine, querySelectorAll:() => [checkbox]};
    const ctx = vm.createContext({spec, tr:key => key, esc:String, canManage:() => true, DEL_OPTS:() => '',
      pvHTML:pv => pv.error || '', api:async (_, body) => {
        calls.push(body); return {dry_run:true,records:1,topics:0,skipped:[]};
      },
      dialog:async ({bind,body}) => {
        let afterRender;
        const bindNow = () => bind(box, () => {bindNow(); afterRender();}, ok, {active:() => true});
        const first = new Promise(resolve => {afterRender = resolve;});
        bindNow(); assert.equal(ok.disabled, true); await first;
        if (spec.records){
          assert.equal(ok.disabled, false);
          const toggled = new Promise(resolve => {afterRender = resolve;});
          checkbox.checked = true; checkbox.onchange(); assert.equal(ok.disabled, true); await toggled;
        }
        assert.equal(ok.disabled, true); assert.match(body(), /panel.del.exactRequired/);
        return true; // Even a forced confirmation cannot send a delete without an approved list.
      }});
    vm.runInContext(section(html, 'async function deletionPreview(', '/* 删除完成后'), ctx);
    await vm.runInContext("confirmDelete(spec, 'fixture')", ctx);
    assert.ok(calls.length > 0); assert.ok(calls.every(body => body.dry_run === true));
  }
});

test('only a recent producer confirmation marks unchanged data live', async () => {
  const p = panel();
  for (const [r, expected, state] of [
    [reply(body(), 'A'), /快照/, 'snapshot'], [reply('', 'A', 22, 304), /实时/, 'live'], [reply('', 'A', 140, 304), /快照/, 'snapshot'],
  ]) {
    p.replies.push(r);
    await p.run('pollData()');
    assert.match(p.live.innerHTML, expected);
    assert.equal(p.live.dataset.state, state);   // 状态也写在 data-state 上（给读屏和智能体）
    assert.equal(p.live.className, 'live ' + (state === 'live' ? 'ok' : 'warn'));
    assert.equal(p.run('D.jobs[0].id'), 'A');
  }
});

test('invalid responses keep prior data and validators and can recover under the same ETag', async () => {
  const p = panel();
  p.replies.push(reply(body(), 'good', 0), reply('data = {', 'changed', 0),
    reply('data = {"generated":"x","jobs":"bad"}', 'changed', 0), reply(body('B'), 'changed', 0));
  await p.run('pollData()');
  for (let i = 0; i < 2; i++) {
    await p.run('pollData()');
    assert.equal(p.run('D.jobs[0].id'), 'A');
    assert.equal(p.run("ETAGS['面板数据.js']"), 'good');
    assert.equal(p.requests.at(-1).headers['If-None-Match'], 'good');
    assert.doesNotMatch(p.live.innerHTML, /实时/);
  }
  await p.run('pollData()');
  assert.match(p.live.innerHTML, /实时/);
  assert.equal(p.run('D.jobs[0].id'), 'B');
});

test('an invalid index keeps the project history and retries without acknowledging it', async () => {
  const p = panel();
  p.replies.push(reply(body(), 'D', 0), reply('idx = {"generated":"a","records":[{"id":"A"}]};', 'I'),
    reply('idx = {"generated":"b","records":null};', 'J'), reply('idx = {"generated":"b","records":[{"id":"B"}]};', 'J'));
  await p.run('pollData()');
  await p.run('pollIndex()');
  await p.run('pollIndex()');
  assert.equal(p.run('X.records[0].id'), 'A');
  assert.match(p.live.innerHTML, /刷新暂停/);
  await p.run('pollIndex()');
  assert.equal(p.run('X.records[0].id'), 'B');
  assert.match(p.live.innerHTML, /实时/);
});

test('slow overlapping ticks do not issue a second data request', async () => {
  const p = panel();
  let finish;
  p.replies.push(new Promise(resolve => { finish = resolve; }));
  const a = p.run('pollData()'), b = p.run('pollData()');
  finish(reply(body(), 'A', 0));
  await Promise.all([a, b]);
  assert.equal(p.requests.length, 1);
  assert.equal(p.run('D.jobs[0].id'), 'A');
});

test('file mode shows a read-only snapshot and offline mode preserves data', async () => {
  const p = panel(false);
  p.run('loadScript = (_path, cb) => { window.COUNCIL_DATA = {generated:"2026-11-20 08:00:00",jobs:[]}; cb(false); }');
  await p.run('pollData()');
  assert.match(p.live.innerHTML, /快照.*只读/);

  const h = panel();
  h.replies.push(reply(body(), 'A', 0));
  await h.run('pollData()');
  h.run('navigator.onLine = false; setLive()');
  assert.match(h.live.innerHTML, /离线/);
  assert.equal(h.run('D.jobs[0].id'), 'A');
});

const views = fs.readFileSync(path.join(__dirname, '..', '面板素材', '视图', '数据视图.js'), 'utf8');
test('a queued question uses the actual asker even when a repeat inherits an AI window', () => {
  const ctx=vm.createContext({engOf:app=>({'Codex':'codex','Claude':'claude'})[app] || null, mname:e=>({claude:'Claude'})[e]});
  vm.runInContext(section(html, 'const appOf =', 'const unknownOrigin ='),ctx);
  const app = job => {ctx.job=job; return vm.runInContext('askingApp(job)',ctx);};
  const origin={app:'Codex'};
  assert.equal(app({origin,source:'面板'}),'面板');
  assert.equal(app({origin,asker:'user'}),'user');
  assert.equal(app({origin,asker:'claude'}),'Claude');
  assert.equal(app({origin}),'Codex');
  assert.equal(app({source:'终端',asker:'user'}),'终端');
});
function activityPanel(){
  const p = panel(), now = {ms:200000, wallOffset:0};
  Object.assign(p.ctx, {Date:class extends Date {static now(){return now.ms + now.wallOffset;}}, performance:{now:()=>now.ms},
    SEL:{type:'home'}, renderLive(){}, paneStudio(){}, short:String, hm:()=>'13:03', mname:e=>e,
    memberIds:()=>['codex','claude'], engId:e=>e, pcol:()=>'', engOf:e=>e, askingApp:()=> 'codex', ecss:()=> 'gray'});
  p.run(section(html, 'const esc =', 'const T ='));
  p.ctx.mdlText = p.ctx.cleanTitle = String; p.ctx.isEng = e => ['codex','claude','antigravity'].includes(e);
  p.run(section(html, 'const ACT_KINDS =', '/* 一场会商里出现的成员') + section(html, 'function moderatorProgress(', '/* 右侧检查器：'));
  p.run("M={running:[],latest:null,recs:new Map()}; const whoOf=r=>[...new Set([...(r.engines||[]),r.moderator_engine].filter(isEng))]");
  return {...p, now};
}
test('live polling follows visibility and switches between busy, studio and idle intervals', async () => {
  const p = activityPanel();
  p.ctx.job = {seats:{a:'claude'},act:{a:{e:'claude',k:'search',l:'toy-demo',since:196,t:200}},flow:[]};
  const response = () => new Response(JSON.stringify({t:p.now.ms/1000,jobs:{one:p.ctx.job}}));
  p.replies.push(response());
  await p.run('pollActivity()');
  assert.equal(p.run('liveJobs().one.act.a.l'), 'toy-demo');
  for (const [elapsed,view,busy,count] of [[1000,'home',false,1],[9000,'home',false,2],[3000,'studio',false,3],[1000,'home',true,4]]){
    p.now.ms += elapsed;
    p.ctx.SEL.type = view;
    p.run('M.running=' + (busy ? '[{id:"one"}]' : '[]'));
    if (count > p.requests.length) p.replies.push(response());
    await p.run('pollActivity()');
    assert.equal(p.requests.length, count);
  }
  p.now.ms+=1000; p.ctx.document.hidden=true;
  await p.run('pollActivity(true)');
  assert.equal(p.requests.length,4);
  p.ctx.document.hidden=false; p.replies.push(new Response('',{status:503}));
  await p.run('pollActivity(true)');
  assert.equal(p.run('liveJobs().one.act.a.k'), 'search');
  p.now.ms=260000; assert.ok(p.run('liveJobs().one.act.a'));
  p.now.ms++; assert.equal(p.run('Object.keys(liveJobs().one.act).length'),0);
  p.now.ms+=60000; assert.equal(p.run('Object.keys(liveJobs()).length'),0);
});
test('seat activity overrides the phase, while automatic verification leaves members waiting', () => {
  const p = activityPanel();
  p.run(`M.running=[{id:'one',kind:'debate',state:'running',progress:'核验讨论中提到的 2 条文献',progress_detail:{stage:'verify',done:0,total:2},engines:['claude','codex'],moderator_engine:'codex'}];
    activityAt=performance.now(); activityServerTime=200; activityJobs={one:{seats:{a:'claude'},act:{a:{e:'claude',k:'read',l:'study.md',since:190,t:200}},flow:[]}}`);
  assert.equal(p.run("stageStates().claude.say"),'读文件');
  assert.equal(p.run("stageStates().claude.label"),'study.md');
  assert.equal(p.run("stageStates().codex.st"),'wait');
  p.now.ms+=60001;
  assert.equal(p.run("stageStates().claude.st"),'wait');
  for (const [lang,word] of [['en','Reading'],['ko','읽기']]){
    p.run('window.I18N.set(' + JSON.stringify(lang) + ')');
    assert.equal(p.run("tr('panel.event.read')"),word);
  }
});
test('timeline merges archived transfers with observed activity once and caps only the room card', () => {
  const p = activityPanel();
  p.ctx.flow = ['ask','assign','statement','answer','fetched'].map((k,i)=>({id:'one:'+i,k,t:100+i*10,from:'claude',to:'codex'}));
  p.run(`window.COUNCIL_VIEW={one:{status:{flow}}}; const r={id:'one',flow:flow.slice(-2)};
    const job={act:{a:{k:'search',e:'claude',since:110,t:115,l:'toy-demo'}},flow:flow.slice(-1)};
    rememberEvents('one',job); job.act.a.t++; rememberEvents('one',job)`);
  const kinds = markup => [...markup.matchAll(/data-kind="(\w+)"/g)].map(m=>m[1]);
  assert.deepEqual(kinds(p.run('transferRows(r)')),['ask','assign','search','statement','answer','fetched']);
  assert.deepEqual(kinds(p.run('transferRows(r,5)')),['assign','search','statement','answer','fetched']);
  assert.doesNotMatch(p.run('transferRows(r,1)'),/claude|→/);
  assert.match(p.run('transferRows(r,1)'),/codex.*已签收/);
  p.run("job.act.a.l='shading'; job.act.a.t=195; rememberEvents('one',job); job.act.a.t++; rememberEvents('one',job)");
  assert.deepEqual(kinds(p.run('transferRows(r)')),['ask','assign','search','statement','answer','fetched','search']);
  assert.match(p.run('transferRows(r)'),/toy-demo[\s\S]*shading/);
});
test('a fast or slow client clock cannot hide fresh activity or extend its expiry', async () => {
  for (const offset of [-90000, 90000]){
    const p = activityPanel(); p.now.wallOffset = offset;
    const act = {a:{e:'claude', k:'read', t:490, since:480}};
    const flow = [{id:'one:1',k:'assign',from:'codex',to:'claude',t:475}];
    p.replies.push(Response.json({t:500, jobs:{one:{seats:{a:'claude'}, act, flow}}}));
    await p.run('pollActivity(true)');
    assert.equal(p.run('liveJobs().one.act.a.t'), 490);
    assert.equal(p.run('Date.now()/1000 - liveJobs(true).one.act.a.since'), 20);
    assert.equal(p.run('liveJobs(true).one.act.a.since - liveJobs(true).one.flow[0].t'), 5);
    assert.equal(p.run('liveJobs().one.flow[0].t'), 475);
    p.now.wallOffset *= -2; p.now.ms += 50000;
    assert.equal(p.run('Date.now()/1000 - liveJobs(true).one.act.a.t'), 60);
    p.now.ms++;
    assert.equal(p.run('liveJobs().one.act.a'), undefined);
    assert.equal(p.run('liveJobs(true).one.act.a'), undefined);
  }
});

test('think is a current seat state and never a transfer or timeline entry', () => {
  const p = activityPanel();
  p.run(`const a={k:'think',e:'claude',since:180,t:200,l:''}, job={act:{a}};
    rememberEvents('fallback',job); a.t++; rememberEvents('fallback',job);
    a.k='read'; a.l='notes.md'; rememberEvents('fallback',job);
    a.k='think'; a.since=a.t+=4; a.l=''; rememberEvents('fallback',job)`);
  assert.equal(p.run("JSON.stringify([...observedEvents.get('fallback').events.values()].map(e=>e.k))"), '["read"]');
});

test('the first observed filename and later label changes use the reported observation time', () => {
  const p = activityPanel();
  p.run(`const a = {e:'claude',k:'read',since:100,t:340,l:'B.md'}, job = {act:{ask:a}};
    rememberEvents('one',job); a.t=345; rememberEvents('one',job);
    a.t=349; a.l='C.md'; rememberEvents('one',job); a.t++; rememberEvents('one',job)`);
  assert.equal(p.run("JSON.stringify([...observedEvents.get('one').events.values()].map(e=>[e.t,e.l]))"), '[[340,"B.md"],[349,"C.md"]]');
});

test('live read failures keep fresh activity, show a translated phase-only state on expiry, and recover', async () => {
  const p = activityPanel(), fresh = () => Response.json({t:200,jobs:{one:{seats:{},act:{ask:{k:'read',since:195,t:200}},flow:[]}}});
  p.run("D={}; lastOk=producerChecked=Date.now()");
  p.replies.push(fresh()); await p.run('pollActivity(true)');
  assert.equal(p.live.dataset.state, 'live');
  p.replies.push(new Response('',{status:503})); await p.run('pollActivity(true)');
  assert.equal(p.live.dataset.state, 'activityPaused');
  assert.ok(p.run('liveJobs().one.act.ask'));
  p.now.ms += 60001; p.run('lastOk=producerChecked=Date.now()');
  for (const [lang, msg, invalid] of [
    ['zh','仅阶段',new TypeError('disconnected')],
    ['en','Phases only',new Response('incomplete')],
    ['ko','단계만',Response.json({t:300,jobs:{one:{}}})]
  ]){
    p.run('window.I18N.set(' + JSON.stringify(lang) + ')');
    p.replies.push(invalid instanceof Error ? Promise.reject(invalid) : invalid);
    await p.run('pollActivity(true)');
    assert.equal(p.live.dataset.state, 'phaseOnly'); assert.ok(p.live.innerHTML.includes(msg));
  }
  assert.equal(p.run('activityFailures'), 4);
  p.replies.push(fresh()); await p.run('pollActivity(true)');
  assert.equal(p.live.dataset.state, 'live'); assert.equal(p.run('activityFailures'), 0);
});

test('room timelines read only recent events and completed observations expire', () => {
  const p = activityPanel();
  p.run(`const row = i => ({id:'desk:'+i,k:'ask',t:i,from:'codex',to:'claude'}), desk={id:'desk',flow:Array.from({length:900},(_,i)=>row(i))};
    for(let i=0;i<900;i++) rememberEvents('desk',{act:{a:{since:800,t:1000+i,e:'claude',k:'read',l:'file-'+i}}});
    rememberEvents('done',{flow:[row(7)]}); M.running=[desk]`);
  assert.equal(p.run("observedEvents.get('desk').events.size"), p.run('OBSERVED_LIMIT'));
  assert.equal(p.run("observedEvents.get('desk').recent.length"), 5);
  assert.match(p.run('transferRows(desk)'), /file-899/);
  p.run(`Object.defineProperty(desk.flow,0,{get(){throw Error('read entire archive')}});
    observedEvents.get('desk').events.values=()=>{throw Error('scanned observed history')}`);
  const room = p.run('transferRows(desk,5)');
  assert.deepEqual([...room.matchAll(/title="(file-\d+)"/g)].map(m=>m[1]),['file-895','file-896','file-897','file-898','file-899']);
  p.now.ms += p.run('HISTORY_TTL') + 1; p.run('refreshActivity()');
  assert.equal(p.run("observedEvents.has('done')"),false);
  assert.equal(p.run("observedEvents.has('desk')"),true);
  assert.match(p.run("transferRows({id:'done',flow:[row(7)]})"), /data-kind="ask"/);
});

test('project metadata uses the detail snapshot, full path and eight-character revision', () => {
  const p = activityPanel(); p.ctx.SVG = {folder:'<svg></svg>'}; p.ctx.PHONE={matches:false}; p.ctx.LANG=()=>'zh'; p.run(section(html,'function recordProject(','function paneRecord('));
  p.ctx.site = {root:'D:/实验项目/积木演示',branch:'main',head:'0123456789abcdef',dirty:5};
  const rendered = p.run("projectSite({}, {status:{project:site,project_after:{...site,branch:'review',head:'fedcba9876543210',dirty:2}}})");
  assert.match(rendered,/title="D:\/实验项目\/积木演示"/);
  const fields = s => Array.from(s.matchAll(/<span>([^<]*)<\/span>/g), m => m[1]).slice(-3);
  assert.deepEqual(fields(rendered), ['分支 main → review', '提交 01234567 → fedcba98', '未提交文件 5 → 2']);
  assert.deepEqual(fields(p.run("projectSite({project:site,project_after:{head:'888888889'}})")), ['分支 main', '提交 01234567 → 88888888', '未提交文件 5']);
  assert.deepEqual(fields(p.run("projectSite({project:site,project_after:{branch:'next',dirty:5}})")), ['分支 main → next', '提交 01234567', '未提交文件 5']);
  assert.doesNotMatch(p.run('projectSite({project:site,project_after:{...site}})'),/→/);
  assert.match(p.run('projectSite({project:site,project_after:{dirty:0}})'),/5 → 0/);
  assert.equal(p.run('projectSite({})'),'');
});
function section(code, from, until) {
  const start = code.indexOf(from), end = code.indexOf(until, start);
  assert.ok(start >= 0 && end > start, 'missing panel function ' + from);
  return code.slice(start, end);
}
function statsPanel(http = true) {
  const p = panel(http);
  p.run(section(html, 'let stopData =', 'const compactOverview ='));
  p.run("M = {}; const SEL = {type:'home'}, VIEWS = ['flow','timeline']; const esc = String, renderPane = () => {}");
  return p;
}
test('reset replaces pending slider input and follows the in-flight settings write', async () => {
  const pending = new Map(), writes = [];
  let next = 0, finish;
  const ctx = vm.createContext({OPT:{}, clearTimeout:id=>pending.delete(id),
    setTimeout:fn=>{ pending.set(++next,fn); return next; }, api:(_,body)=>{
      writes.push(body.patch.panel); return writes.length === 1 ? new Promise(resolve=>{finish=resolve;}) : Promise.resolve({current:{}});
    }});
  const run = code => vm.runInContext(code,ctx);
  run(section(html,'let taskbarTimer =','function bindLocalSettings()'));
  run('saveTaskbar({taskbar_size:80})'); pending.get(next)(); await Promise.resolve();
  run('saveTaskbar({taskbar_gap:125}); saveTaskbar({taskbar_size:100,taskbar_gap:100},true)');
  assert.equal(writes.length,1);
  finish({current:{}}); await run('settingsWrite');
  assert.deepEqual(JSON.parse(JSON.stringify(writes)),[{taskbar_size:80},{taskbar_size:100,taskbar_gap:100}]);
});
test('color change commits the final picker value even when input and change run together', () => {
  const sw = {style:{setProperty(){}}}, input = {dataset:{colorFor:'claude'},value:'#abc123',closest:()=>sw};
  const saved = [], colors = {};
  const palette = {set({override}){ Object.assign(colors,override); }, overrides:()=>({...colors})};
  const ctx = vm.createContext({window:{Palette:palette}, Palette:palette, savePanel:patch=>saved.push(patch),
    $$:s=>s.includes('input[data-color-for]')?[input]:[]});
  vm.runInContext(section(html,'function bindLocalSettings()', 'function refreshLocalSettings()')+'bindLocalSettings()',ctx);
  input.oninput(); assert.deepEqual(colors,{});
  input.value='#fed321'; input.onchange();
  assert.deepEqual({...saved[0].colors},{claude:'#fed321'});
});
test('seen sends all batches, retains failures and retries only unacknowledged IDs', async () => {
  const calls=[], scheduled=[]; let fail=true;
  const ctx = vm.createContext({document:{hidden:false}, HTTP:true, REMOTE:false, M:null, clearTimeout(){},setTimeout:fn=>scheduled.push(fn),
    api:async (_,body)=>{ calls.push(Array.from(body.ids)); if(fail){fail=false;throw new Error('offline');} return {confirmed:body.ids}; }});
  const run = code=>vm.runInContext(code,ctx);
  run(section(html,'function storedList(', 'const saveRead =')+section(html,'const seenQ =','function markSeen(')+section(html,'async function flushSeen()', 'function itemHTML('));
  run("for(let i=0;i<1001;i++)seenQ.set('test'+i,'version'+i)");
  await run('flushSeen()'); assert.equal(run('seenQ.size'),1001);
  await scheduled.pop()(); assert.equal(run('seenQ.size'),0);
  assert.deepEqual(calls.map(x=>x.length),[500,500,500,1]);
  assert.deepEqual(calls[0],calls[1]); assert.equal(new Set(calls.slice(1).flat()).size,1001);
});
function actionPanel(fetch, store = new Map(), hooks = {}){
  const ctx = vm.createContext({fetch, crypto:require('node:crypto').webcrypto, TextEncoder, AbortController, setTimeout, clearTimeout,
    tr:(key, vars) => vars?.id ? key + ' ' + vars.id : key, D:{jobs:[], threads:[]}, X:{records:[]}, refreshNow:async () => {},
    liveJobs:() => ({}), observedEvents:new Map(),
    localStorage:{getItem:k => store.get(k), setItem:(k,v) => store.set(k,v), removeItem:k => store.delete(k)}, ...hooks});
  vm.runInContext(section(html, 'const CL_ERR =', 'function quotaSampleTime(') + section(html, 'async function api(', 'let toastT'), ctx);
  return ctx;
}
test('writes retain a request ID after disconnect or incomplete success, and only recheck after a reload', async () => {
  for (const [path, kind] of [['/api/ask','ask'], ['/api/handoff','handoff'], ['/api/bring','return']]){
    const store = new Map(), posts = [], snapshots = [];
    const fetch = async (url, opts) => {
      if (url.startsWith('/api/request?')) return new Response('', {status:404});
      posts.push(JSON.parse(opts.body));
      if (kind === 'handoff') return new Response('{"ok":true}');
      if (kind === 'return') return new Response('unavailable', {status:502});
      throw new TypeError('connection reset after sending');
    };
    const open = () => actionPanel(fetch, store, {refreshNow:async () => { snapshots.push(path); }});
    const call = ctx => vm.runInContext(`api('${path}', {prompt:'private fixture'})`, ctx);
    const first = open();
    let error; await assert.rejects(call(first), e => {error = e; return e.code === 'unconfirmed';});
    const id = posts[0].request_id;
    assert.match(id, /^[0-9a-f-]{36}$/); assert.ok(error.message.includes(id));
    assert.ok(!JSON.stringify([...store]).includes('private fixture'));
    await assert.rejects(error.check(), {code:'unconfirmed'});
    const reopened = open();
    await assert.rejects(call(reopened), {code:'unconfirmed'});
    assert.equal(posts.length, 1); assert.equal(snapshots.length, 3);
    if (kind === 'ask') reopened.D.jobs.push({id:'record',request_id:id,state:'running'});
    else reopened.D.threads.push({flow:[{k:kind,request_id:id}]});
    const confirmed = await call(reopened);
    assert.equal(confirmed.ok, true); assert.equal(posts.length, 1); assert.equal(store.size, 0);
  }
});
test('explicit refusals can be retried and a timed-out submission checks status before any new POST', async () => {
  let abort, started, reads = 0, refuse = true;
  const ids = [], begun = new Promise(resolve => {started = resolve;});
  const ctx = actionPanel(async (url, opts) => {
    if (url.startsWith('/api/request?')) return new Response('', {status:404});
    if (refuse){ ids.push(JSON.parse(opts.body).request_id); return new Response('{"ok":false,"error":"preview"}', {status:403}); }
    if (opts.body) ids.push(JSON.parse(opts.body).request_id);
    started(); return new Promise((_, reject) => opts.signal.addEventListener('abort', () => reject(new Error('timeout'))));
  }, new Map(), {setTimeout:fn => {abort = fn;},clearTimeout(){},refreshNow:async () => {reads++;}});
  const write = () => vm.runInContext("api('/api/ask',{prompt:'fixture'})", ctx);
  await assert.rejects(write(), {status:403,message:'preview'}); assert.equal(reads, 0);
  refuse = false; const sent = write(); await begun; abort();
  await assert.rejects(sent, {code:'unconfirmed'}); assert.equal(reads, 1); assert.equal(new Set(ids).size, 2);
  await assert.rejects(write(), {code:'unconfirmed'}); assert.equal(ids.length, 2); assert.equal(reads, 2);
  const read = vm.runInContext("api('/api/options')", ctx); abort();
  await assert.rejects(read, {message:'panel.err.timeout'}); assert.equal(reads, 2);
});

test('only a matching 404 unknown receipt authorizes replay of the original payload and request ID', async () => {
  let id, state = 'bad-404';
  const sent = [], ctx = actionPanel(async (url, options) => {
    if (options.method === 'POST'){
      sent.push(JSON.parse(options.body));
      if (sent.length === 1){ id = sent[0].request_id; throw new TypeError('offline'); }
      return Response.json({ok:true,id:'created'});
    }
    if (state === 'offline') throw new TypeError('offline');
    return Response.json({ok:false,state:'unknown',request_id:state === 'bad-404' ? 'other' : id}, {status:404});
  });
  ctx.form = {prompt:'original'};
  const failure = async promise => {
    let error; await assert.rejects(promise, e => { error = e; return e.code === 'unconfirmed'; });
    return error;
  };
  let error = await failure(vm.runInContext("api('/api/ask', form)", ctx));
  ctx.form.prompt = 'edited'; state = 'offline';
  assert.equal(error.retry, false); error = await failure(error.check());
  assert.equal(error.retry, false); state = 'known-404'; error = await failure(error.check());
  assert.equal(error.retry, true); assert.equal(sent.length, 1);
  assert.equal((await error.check()).id,'created');
  assert.equal(sent.length,2); assert.deepEqual(sent[1],sent[0]); assert.equal(sent[1].prompt,'original');
});

test('pending receipts reconcile durable records and transfers, retaining saved-draft errors without a second launch', async () => {
  for (const [path, kind] of [['ask','ask'],['handoff','handoff'],['bring','return']]){
    let id, posts = 0;
    const ctx = actionPanel(async (url, options) => {
      if (options.method === 'POST'){ posts++; id = JSON.parse(options.body).request_id; }
      if (options.method === 'POST') throw new TypeError('lost response');
      return Response.json({request_id:id,state:path === 'ask' ? 'pending' : 'unconfirmed',
        result:{ok:false,error:'Draft saved · D:/fixture/brief.md'}});
    });
    const send = () => vm.runInContext("api('/api/" + path + "', {topic:'fixture'})",ctx);
    await assert.rejects(send(), /D:\/fixture\/brief\.md/);
    if (path === 'ask') ctx.X.records = [{id:'job',request_id:id,state:'done'}];
    else ctx.X.topics = [{flow:[{k:kind,request_id:id}]}];
    const result = await send();
    assert.equal(result.id || result.topic || result.how, path === 'ask' ? 'job' : path === 'bring' ? 'fixture' : 'confirmed');
    assert.equal(posts,1);
  }
});

test('a receipt confirming only a saved note retains the original ID and reports the missing transfer', async () => {
  let id, writes = 0;
  const store = new Map();
  const fetch = async (url, options) => {
    if (options.method === 'POST'){
      writes++; id = JSON.parse(options.body).request_id;
      return Response.json({ok:false,code:'unconfirmed',error:'transfer failed'}, {status:503});
    }
    return Response.json({request_id:id,state:'partial',result:{ok:true,topic:'fixture',note_saved:true}});
  };
  const call = ctx => vm.runInContext("api('/api/bring',{topic:'fixture',text:'only once'})",ctx);
  assert.equal((await call(actionPanel(fetch,store))).partial,true);
  assert.equal((await call(actionPanel(fetch,store))).partial,true);
  assert.equal(writes,1); assert.deepEqual([...store.values()],[id]);
});

test('real HTTP receipts reconcile a lost response and same-ID replays leave exactly one note on disk', {
  skip:process.env.ROUNDBENCH_TEST_INTEGRATION === '1' ? false : 'Requires an isolated Python HTTP subprocess (ROUNDBENCH_TEST_INTEGRATION=1)'
}, async () => {
  await require('./fixtures/panel-v4/with_request_service.cjs')(async ({origin,topics,receipts,allowRepair}) => {
    for (const topic of ['received','missing-transfer']){
      const posts = [], lookups = [];
      const ctx = actionPanel(async (url, options) => {
        const response = await fetch(origin + url, options);
        if (options.method === 'POST'){
          posts.push(JSON.parse(options.body));
          if (posts.length === 1){
            await response.arrayBuffer();   // The service finished its write; the panel never received the response.
            throw new TypeError('response lost');
          }
        } else {
          lookups.push({url,receipt:await response.clone().json()});
        }
        return response;
      });
      ctx.body = {topic,engine:'codex',text:'one note'};
      const result = await vm.runInContext("api('/api/bring', body)",ctx);
      const [post] = posts, notesOnDisk = () => JSON.parse(fs.readFileSync(topics[topic],'utf8')).notes.map(n => [n.request_id,n.text]);
      assert.equal(posts.length,1); assert.equal(result.topic,topic);
      assert.deepEqual(lookups.map(q => q.url),['/api/request?id=' + post.request_id]);
      assert.deepEqual(notesOnDisk(),[[post.request_id,'one note']]);
      if (topic === 'received'){
        assert.equal(lookups[0].receipt.state,'done');
      } else {
        assert.equal(lookups[0].receipt.state,'partial');
        assert.equal(lookups[0].receipt.result.note_saved,true); assert.equal(result.partial,true);
        const stillPartial = await result.repair();
        assert.equal(stillPartial.partial,true); assert.deepEqual(notesOnDisk(),[[post.request_id,'one note']]);
        allowRepair();
        const fixed = await stillPartial.repair();
        assert.equal(fixed.ok,true); assert.equal(fixed.partial,undefined);
        assert.deepEqual(posts,[post,post,post]); assert.deepEqual(notesOnDisk(),[[post.request_id,'one note']]);
      }
      const replay = await fetch(origin + '/api/bring',{method:'POST',headers:{'Content-Type':'application/json','X-Council':'1'},
        body:JSON.stringify(post)});
      assert.equal(replay.status,200);
      const hash = require('node:crypto').createHash('sha256').update(post.request_id).digest('hex');
      const stored = JSON.parse(fs.readFileSync(path.join(receipts,hash + '.json'),'utf8'));
      assert.equal(stored.state,'done');
      assert.deepEqual(await replay.json(),stored.result);
      const {notes} = JSON.parse(fs.readFileSync(topics[topic],'utf8'));
      assert.deepEqual(notes.map(n => [n.request_id,n.text]),[[post.request_id,'one note']]);
    }
    const saved = new Map();
    let asks = 0, creation;
    const queued = actionPanel(async (url,options) => {
      if (options.method === 'POST') asks++;
      const response = await fetch(origin + url,options);
      if (url.startsWith('/api/request?')) creation = await response.clone().json();
      return response;
    },saved);
    queued.refreshNow = async () => {
      const response = await fetch(origin + '/面板数据.js');
      assert.equal(response.status,200);
      const snapshot = await response.text();
      queued.D = JSON.parse(snapshot.slice(snapshot.indexOf('=') + 1).trim().replace(/;$/, ''));
    };
    let pending;
    await assert.rejects(vm.runInContext("api('/api/ask',{target:'codex',prompt:'queued fixture'})",queued), e => {
      pending = e; return e.code === 'unconfirmed' && e.message.includes('panel.write.created');
    });
    const [record] = queued.D.jobs;
    assert.equal(creation.state,'partial'); assert.equal(creation.result.state,'created'); assert.equal(creation.result.id,record.id);
    assert.equal(record.state,'queued'); assert.ok(pending.message.includes(record.id));
    assert.equal(pending.retry,false); assert.deepEqual([...saved.values()],[record.request_id]);
    queued.D = {jobs:[]}; queued.refreshNow = async () => {};
    await assert.rejects(pending.check(),e => e.code === 'unconfirmed' && e.message.includes(record.id)); assert.equal(asks,1);
  });
});

test('remote pages ignore local widget navigation even when its receipt is fresh and explicit', () => {
  const p = panel();
  Object.assign(p.ctx, {REMOTE:true, addEventListener(){}, ss:{get:() => 0,set:() => assert.fail('Consumed a local command')}});
  p.run(section(html, 'let NAV_TS', '/* ---------- 合成：'));
  p.run("applyNav({ts:Date.now()/1000,hash:'#job=B&src=click'})");
  assert.equal(p.run('NAV_TS'),0);
});

test('each write reconciles pending, unconfirmed and incomplete receipts with the original request ID', async () => {
  for (const [path, result] of [['/api/ask',{id:'new-record'}], ['/api/handoff',{how:'sent'}], ['/api/bring',{topic:'fixture'}]]){
    let id, posts = 0;
    const replies = [
      {state:'pending'}, {state:'unconfirmed', result:{ok:false}},
      {state:'done', result:{ok:true}}, {state:'done', result:{ok:true, ...result}}
    ];
    const ctx = actionPanel(async (url, opts) => {
      if (opts.method === 'POST'){
        posts++; id = JSON.parse(opts.body).request_id;
        throw new TypeError('lost response');
      }
      assert.equal(url, '/api/request?id=' + id);
      return Response.json({request_id:id, ...replies.shift()});
    });
    const submit = () => vm.runInContext(`api('${path}', {prompt:'same fixture'})`, ctx);
    for (let i = 0; i < 3; i++) await assert.rejects(submit(), {code:'unconfirmed'});
    assert.deepEqual(await submit(), {ok:true, ...result});
    assert.equal(posts, 1);
    assert.equal(replies.length, 0);
  }
});
test('storage failure exposes an independent retry that restores usage and cleanup', async () => {
  const button = {}, storage = {querySelector:() => button}, selectors = {}, calls = [];
  const stats = {records:{count:5,bytes:10},topics:{count:0,bytes:0},codex_sessions:{count:0,bytes:0},claude_sessions:{bytes:0}};
  const ctx = vm.createContext({settingsRequest:2, storageFailed:false, OPT_ST:null, HTTP:true, REMOTE:false,
    $:id => id === '#sStorage' ? storage : (selectors[id] ||= {}), setOpen:() => true,
    esc:String, tr:k => k, trn:k => k, nfmt:String, fmtBytes:String, cleanupDialog(){}, refusedByPreview:() => false,
    api:async path => {calls.push(path); if (calls.length === 1) throw new Error('offline'); return stats;}});
  vm.runInContext(section(html, 'async function loadStorage(', 'let cityDraft ='), ctx);
  await vm.runInContext('loadStorage(settingsRequest)', ctx);
  assert.match(storage.innerHTML, /panel.set.storageFailed/); assert.match(storage.innerHTML, /retryStorage/);
  await button.onclick(); assert.deepEqual(calls, ['/api/storage','/api/storage']);
  assert.match(storage.innerHTML, /goClean/); assert.doesNotMatch(storage.innerHTML, /storageFailed/);
  assert.equal(ctx.OPT_ST.records.count, 5);
});
test('remote recovery retries the current page and local preview links use the preview port', () => {
  const p=panel(), nodes = {};
  p.ctx.$ = s => nodes[s] ||= {};
  Object.assign(p.ctx,{location:{pathname:'/.%E9%A2%84%E8%A7%88/v3/面板.html'},REMOTE:true,esc:String});
  p.run(section(html,'function showNotice()', '/* 只用一个窗口'));
  p.run('showNotice()'); assert.match(nodes['#noticeTxt'].innerHTML,/retrySnapshots/);
  assert.doesNotMatch(nodes['#noticeTxt'].innerHTML,/127\.0\.0\.1|8765/);
  p.ctx.HTTP=false; p.run('showNotice()'); assert.match(nodes['#noticeTxt'].innerHTML,/127\.0\.0\.1:8878/);
});
test('remote settings display local preferences without issuing service requests', async () => {
  const p=panel(), calls=[];
  Object.assign(p.ctx,{REMOTE:true,citySaving:false,showSet(){},renderSettings(){calls.push('render');},api(){calls.push('api');}});
  p.run(section(html,'let OPT =', '/* 设置里的选择'));
  await p.run('openSettings()'); assert.deepEqual(calls,['render']);
});
test('the signed-out Claude quota shows login instructions and keeps desktop samples in details', () => {
  const p=panel();
  Object.assign(p.ctx,{T:s=>s?new Date(s):null,ago:()=> '刚刚',memberIds:()=>['claude','codex','antigravity']});
  p.run(section(html,'const CL_ERR =','const OLD_TAG'));
  p.run("D={claude_logged_in:false,claude_quota:{source:'desktop',sampled:'2026-11-30',used_7d:14}}");
  assert.equal(p.run('quotaInfo().claude.left'),null);
  assert.match(p.run('quotaInfo().claude.main'),/未登录/);
  assert.match(p.run('quotaInfo().claude.sub'),/14%/);
  assert.match(p.run('quotaInfo().claude.tip'),/council claude-login/);
});
const sampleStats = (id, generated) => ({
  generated, counts: {total: 1}, projects: [], topics: [], records: [{i: id}],
});
const statsBody = (id, generated) => 'window.COUNCIL_STATS = ' + JSON.stringify(sampleStats(id, generated)) + ';';

test('statistics refresh on an index change or cache expiry and retain a chart for unchanged data', async () => {
  const p = statsPanel();
  p.replies.push(reply(statsBody('A', 'first'), 'v1'));
  await p.run('loadStats()');
  await p.run('loadStats()');
  assert.equal(p.requests.length, 1);
  p.replies.push(reply(statsBody('A', 'later'), 'v2'));
  await p.run("lastIdx='new-index'; loadStats()");
  assert.equal(p.run('statsVersion'), 1, 'a timestamp change alone keeps the chart');
  p.replies.push(reply(statsBody('B', 'later'), 'v3'));
  await p.run('statsChecked -= 60001; loadStats()');
  assert.equal(p.run('STATS.records[0].i'), 'B');
  assert.equal(p.run('statsVersion'), 2);
  assert.equal(p.requests[2].headers['If-None-Match'], 'v2');
});

test('failed statistics expose retry, retain the last snapshot and recover on the same ETag', async () => {
  const p = statsPanel();
  p.replies.push(reply('missing', 'missing', undefined, 404), reply(statsBody('A', '2026-11-28'), 'good'),
    reply('window.COUNCIL_STATS = {"records":null};', 'next'), reply(statsBody('B', '2026-11-30'), 'next'));
  await p.run('loadStats()');
  assert.match(p.run('statsNotice()'), /统计读取失败.*retry-stats.*重试/);
  await p.run('loadStats(true)');
  assert.equal(p.run('statsNotice()'), '');
  await p.run('loadStats(true)');
  assert.match(p.run('statsNotice()'), /更新于 2026-11-28/);
  assert.equal(p.run('STATS.records[0].i'), 'A');
  await p.run('loadStats(true)');
  assert.equal(p.run('STATS.records[0].i'), 'B');
  assert.equal(p.run('statsNotice()'), '');
});

test('file snapshots load statistics through the local script path', async () => {
  const p = statsPanel(false);
  p.ctx.fixtureStats = sampleStats('file-result', 'snapshot');
  p.run("loadScript=(path, cb)=>{ if(path !== '面板统计.js') throw Error(path); window.COUNCIL_STATS=fixtureStats; cb(false); }");
  await p.run('loadStats()');
  assert.equal(p.run('STATS.records[0].i'), 'file-result');
  assert.equal(p.requests.length, 0);
});

test('a pending statistics read mounts only the current view once and leaving for the studio destroys it', async () => {
  const p = panel(), instances = [], hosts = new Map([['#pane', {toggleAttribute(){}}]]);
  Object.assign(p.ctx, {
    topicReceiptObserver: null,
    $: key => hosts.get(key),
    setBody: markup => {
      const kind = markup.match(/id="dvHost" data-kind="(\w+)"/)[1];
      hosts.set('#dvHost', {dataset:{kind}}); hosts.set('#dvStat', {dataset:{}});
    },
    DataViews: {mount(kind) {
      const item = {kind, destroyed: false}; instances.push(item);
      return {destroy() { item.destroyed = true; }};
    }},
  });
  p.run("M={}; const SEL={type:'flow'}, VIEWS=['flow','timeline']; window.DataViews=DataViews; let detailOpener=null, INSP_EXTRA='', stopStudio=null; const head=()=>{}, esc=String, nfmt=String, LANG=()=> 'zh', curTheme=()=> 'light', setInsp=()=>{}, renderInsp=()=>{}, tabPanel=()=>{}, viewAttrs=()=>{}, paneStudio=()=>{}; document.body={classList:{toggle(){}}};");
  p.run(section(html, 'let stopData =', 'const compactOverview ='));
  p.run(section(html, 'function renderPane(force)', '/* 统一页头'));
  let finish;
  p.replies.push(new Promise(resolve => { finish = resolve; }));
  p.run("renderPane(); renderPane(); SEL.type='timeline'; renderPane()");
  assert.equal(p.requests.length, 1);
  assert.equal(instances.length, 0);
  const waiting = p.run('loadStats()');
  finish(reply(statsBody('one', 'generated'), 'v1'));
  await waiting;
  p.run('renderPane()');
  assert.deepEqual(instances, [{kind:'timeline', destroyed:false}]);
  p.run("SEL.type='studio'; renderPane()");
  assert.equal(instances[0].destroyed, true);
});

test('mobile overview stays open across the responsive breakpoint', () => {
  const classes = new Map(), toggle = (key, on) => classes.set(key, on);
  const ctx = vm.createContext({SEL:{type:'home',sheet:true}, PHONE:{matches:true}, document:{body:{classList:{toggle}}}, $:()=>({classList:{toggle}})});
  vm.runInContext(section(html, 'function syncPaneVisibility()', 'function goHome()'), ctx);
  for (const phone of [true, false, true]) {
    ctx.PHONE.matches = phone; vm.runInContext('syncPaneVisibility()', ctx);
    assert.equal(classes.get('show'), true); assert.equal(classes.get('sheet'), phone);
  }
  assert.match(html, /PHONE\.matches !== wasPhone[^\n]+syncPaneVisibility\(\)/);
});

test('a narrow inspector shows the selected records, focuses its back button and restores the opener', () => {
  let focused = null;
  const back = {focus() { focused = this; }, closest() { return detail; }};
  const detail = {offsetHeight: 160, querySelector() { return back; }};
  const opener = {isConnected: true, focus() { focused = this; }};
  const ctx = vm.createContext({document:{get activeElement() { return focused; }}, $:s => s === '#dvDetail' ? detail : null, renderInsp(){}, opener});
  vm.runInContext('let INSP_EXTRA="";' + section(html, 'let detailOpener =', '/* 今天的小结'), ctx);
  vm.runInContext("setInsp('<button data-open=\"fixture\">Fixture</button>', opener)", ctx);
  assert.equal(detail.hidden, false); assert.match(detail.innerHTML, /data-open="fixture"/); assert.equal(focused, back);
  vm.runInContext("setInsp('')", ctx);
  assert.equal(detail.hidden, true); assert.equal(focused, opener);
});

test('chart buttons have accessible names and are announced as buttons', () => {
  for (const button of ['nm', 'mg', 'all', 'en']) assert.ok(views.includes(button + '.call(graphButton,'), button);
  assert.match(section(views, '  function graphButton(', '  const emptyHTML'), /attr\('role', 'button'\)\.attr\('data-gb', ''\)\.attr\('aria-label', label\)/);
});

test('an empty daily rhythm has no peak hour or percentage', () => {
  const host = {clientWidth:240}, ov = {querySelector:()=>host};
  const ctx = vm.createContext({ov, tok:()=>({}), Pal:()=>({}), clamp:n=>n, t:k=>k,
    d3:{range:n=>Array.from({length:n},(_,i)=>i), sum:a=>a.reduce((n,x)=>n+x,0), max:a=>Math.max(...a)}});
  vm.runInContext(section(views, 'function drawClock(', '  /* ═══════════════════ 旅程图') + 'drawClock(ov, [], false)', ctx);
  assert.equal(host.textContent, 'dv.ov.noClock'); assert.equal(host.innerHTML, '');
});

test('porcelain keyboard focus and evidence text stay legible on the card and page surfaces', () => {
  const palette = section(html, ':root,[data-theme="light"]{', '[data-theme="dark"]{');
  const rgb = hex => [0, 2, 4].map(i => parseInt(hex.slice(i, i + 2), 16) / 255);
  const token = name => rgb(palette.match(new RegExp('--' + name + ':#(\\w{6})'))[1]);
  const lum = color => color.reduce((y, c, i) => y + [0.2126, 0.7152, 0.0722][i] * (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4), 0);
  const contrast = (a, b) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);
  for (const surface of ['s1', 'bg']) assert.ok(contrast(token('focus'), token(surface)) >= 3);
  for (const cls of ['f', 'i', 'g', 'v']) {
    const textColor = html.match(new RegExp('\\[data-theme="light"\\] \\.ev\\.' + cls + '\\{color:#(\\w{6})'))[1];
    const [, bgToken, percent] = html.match(new RegExp('\\.ev\\.' + cls + '\\{[^}]*background:color-mix\\(in srgb,var\\(--(\\w+)\\) (\\d+)%'));
    const alpha = Number(percent) / 100, surface = token('s2');
    const background = token(bgToken).map((c, i) => c * alpha + surface[i] * (1 - alpha));
    assert.ok(contrast(rgb(textColor), background) >= 4.5, cls);
  }
});


test('300 structured rounds use one ID index and real rounds recover from unclosed fences', () => {
  let reads=0;
  const stamp=i=>new Date(Date.UTC(2026,11,3,12)+i*60000).toISOString().slice(0,19).replace('T',' ');
  const records=Array.from({length:300},(_,i)=>({get id(){reads++;return 'r'+i;},state:'done',title:'Q'+i,finished:stamp(i)}));
  const turns=records.map((r,i)=>({id:'r'+i,at:r.finished,from:'Codex',to:'Claude'}));
  const src=turns.map((v,i)=>'## '+v.at+' · Codex → Claude\n\nQ'+i+'\n\n### 回复\n\nA'+i+(i===0?'\n```js\n## 2020-01-01 01:00:00 · Codex → Claude\n示例标题':'')).join('\n\n');
  const ctx=vm.createContext({window:{},T:s=>new Date(s),records,turns,src});
  vm.runInContext(section(html,'function parseTopicSections(', 'function handoffProjectDir('),ctx);
  const parsed=vm.runInContext('parseTopicSections(src,records,turns)',ctx);
  assert.equal(parsed.length,300);assert.equal(parsed[299].rec.id,'r299');assert.ok(reads<1500,reads);
  assert.match(parsed[0].a,/示例标题/);
  assert.equal(vm.runInContext('parseTopicSections(src,[],turns).length',ctx),300);
  records[1].finished=stamp(1).slice(0,-2)+'10';
  assert.equal(vm.runInContext('parseTopicSections(src,records,[])[1].rec.id',ctx),'r1');
  records[1].finished=stamp(1).slice(0,-2)+'11';
  assert.equal(vm.runInContext('parseTopicSections(src,records,[]).length',ctx),299);
});

test('old detail validators get one unconditional repair per result version before signing', async () => {
  const r={id:'a',kind:'ask',state:'done',result_version:'new'};
  let reads=0, repairSucceeds=false;
  const ctx=vm.createContext({HTTP:true,M:{recs:new Map([['a',r]])},window:{},ETAGS:{},r,
    parseEntry:JSON.parse,tr:k=>k,
    async fetchText(path,accept){
      reads++;
      if(reads===2) assert.equal(ctx.ETAGS[path],undefined);
      accept(JSON.stringify({...r,result_version:repairSucceeds?r.result_version:'old',answer:'全文'}));
      ctx.ETAGS[path]='sample';
    }});
  vm.runInContext(section(html,'const entryRequests =','/* ---------- 交接卡')+
    section(html,'const isFinished =','const isUnread =')+section(html,'function recordResultShown(', '/* 正文区'),ctx);
  const read=()=>vm.runInContext("new Promise(resolve=>loadEntry('entry.js','COUNCIL_VIEW','a',resolve))",ctx);
  assert.equal(await read(),null);assert.equal(reads,2);
  assert.equal(vm.runInContext('recordResultShown(window.COUNCIL_VIEW.a,r)',ctx),false);
  await read();assert.equal(reads,3);
  repairSucceeds=true;await read();assert.equal(reads,4);
  assert.equal(vm.runInContext('recordResultShown(window.COUNCIL_VIEW.a,r)',ctx),true);
});

test('published quota windows are authoritative at the stale and reset boundaries', () => {
  const p=panel();
  Object.assign(p.ctx,{Date:class extends Date{static now(){return p.ctx.clock*1000;}},clock:100,
    LOC:()=> 'en-US',memberIds:()=>['claude','codex','antigravity'],resetIn:()=>'',mname:e=>e});
  p.run(section(html,'const CL_ERR =','const OLD_TAG'));
  p.run("D={codex_weekly_used:99,claude_quota:{used_5h:99},quota_view:{claude:[{k:'five_hour',src:'desktop',used:12,at:1,stale_at:101,gone_at:103}],codex:[{k:'weekly',src:'legacy',used:37,at:1,stale_at:102,gone_at:103}],antigravity:[]}}");
  assert.equal(p.run('quotaInfo().claude.left'),88);assert.equal(p.run('quotaInfo().codex.left'),63);
  p.ctx.clock=101;assert.equal(p.run('quotaInfo().claude.old'),true);assert.match(p.run('quotaInfo().claude.sub'),/采样/);
  p.ctx.clock=103;assert.equal(p.run('quotaInfo().claude.left'),null);assert.equal(p.run('quotaInfo().codex.left'),null);
  p.run('D.quota_view={}');assert.equal(p.run('quotaInfo().codex.left'),null);
  p.run('delete D.quota_view;D.claude_quota=null');Object.assign(p.ctx,{T:()=>null,ago:()=>''});
  assert.equal(p.run('quotaInfo().codex.left'),1);
});

test('asking actor prefers the published summary and falls back to receipts in older indexes', () => {
  const ctx=vm.createContext({engOf:s=>/codex/i.test(s)?'codex':null,mname:s=>({claude:'Claude',codex:'Codex'})[s]});
  vm.runInContext(section(html,'const appOf =','const unknownOrigin'),ctx);
  ctx.r={origin:{app:'Codex CLI'},flow:[{k:'ask',from:'codex'}],asker:'claude'};
  assert.equal(vm.runInContext('askingApp(r)',ctx),'Claude');
  delete ctx.r.asker;assert.equal(vm.runInContext('askingApp(r)',ctx),'Codex CLI');
  ctx.r.source='面板';ctx.r.asker='user';assert.equal(vm.runInContext('askingApp(r)',ctx),'面板');
});

test('file snapshots offer the local URL after a successful probe in both directory layouts', () => {
  for(const [pathname,port] of [['/D:/demo/面板.html',8765],['/D:/demo/.%E9%A2%84%E8%A7%88/v3/面板.html',8878]]){
    const links=[];let probe;
    const ctx=vm.createContext({location:{pathname},HTTP:false,URL,Image:class{constructor(){probe=this;}},
      document:{createElement:()=>({dataset:{}})},$:()=>({after:el=>links.push(el)}),tr:k=>k});
    vm.runInContext(section(html,'function localPanelURL()', 'function showNotice()')+
      section(html.replace(/\r\n/g,'\n'),'if (!HTTP){\n  const probe = new Image()', 'setTimeout(showNotice,'),ctx);
    assert.equal(links.length,0);assert.equal(new URL(probe.src).port,String(port));
    probe.onload();assert.equal(links.length,1);assert.equal(decodeURI(links[0].href),'http://127.0.0.1:'+port+'/面板.html');
  }
});

test('date and number formatters reuse locale and options and refresh on a language change',()=>{
  const counters={date:0,num:0};
  function count(Type,key){return class extends Type{constructor(...args){super(...args);counters[key]++;}};}
  const ctx=vm.createContext({window:{},document:{documentElement:{}},localStorage:{getItem:()=>null,setItem:()=>{}},
    Intl:{DateTimeFormat:count(Intl.DateTimeFormat,'date'),NumberFormat:count(Intl.NumberFormat,'num')}});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../面板素材/语言.js'),'utf8'),ctx);
  const api=ctx.window.I18N, d=new Date('2026-12-03T12:00:00Z');
  for(const lang of ['zh','en','ko']){
    api.set(lang);const locale=api.locale;
    for(let i=0;i<3;i++){
      assert.equal(api.date(d,{month:'short',day:'numeric'}),new Intl.DateTimeFormat(locale,{month:'short',day:'numeric'}).format(d));
      assert.equal(api.num(0.37,{style:'percent'}),new Intl.NumberFormat(locale,{style:'percent'}).format(.37));
      assert.equal(api.num(1200),new Intl.NumberFormat(locale).format(1200));
    }
  }
  assert.deepEqual(counters,{date:3,num:6});
});

test('conclusion navigation follows the moderator template, excludes quoted code, and uses each interface language',()=>{
  const body=['一、结论摘要（3–5 句）','二、双方共识','三、仍存分歧','四、讨论中被推翻或撤回的观点',
    '五、需要人工核实的事实与文献','六、建议的下一步','七、主持人倾向'];
  const ctx=vm.createContext({sumBody:s=>s,md:s=>s,esc:s=>s,labels:'',tr:k=>k==='dv.ms.long'?ctx.labels:'结论'});
  vm.runInContext(section(html,'function conclusionHTML(', 'function renderRecBody('),ctx);
  for(const labels of ['结论摘要,共识,仍存分歧,被推翻或撤回,需要核实,下一步,主持人倾向',
    'Summary,Consensus,Open disagreements,Retracted,To verify,Next steps,Moderator’s leaning',
    '결론 요약,합의,남은 이견,철회·번복,확인 필요,다음 단계,진행자 판단']){
    ctx.labels=labels;
    const rendered=ctx.conclusionHTML(body.join('\n\n'));
    assert.deepEqual([...rendered.matchAll(/data-section="sum-part-\d">([^<]+)<\/button>/g)].map(m=>m[1]),labels.split(','));
  }
  const code='```\n'+body[3]+'\n```\n'+body[0];
  assert.equal((ctx.conclusionHTML(code).match(/data-act="sum-section"/g)||[]).length,1);
});

test('cached topic and window hashes preserve legacy keys for mixed Unicode',()=>{
  const ctx=vm.createContext({});
  vm.runInContext(section(html,'function hashStr(', 'let WMAP'),ctx);
  for(const raw of ['', 'Claude · 사건 · 话题', '𠮷😀', 'a\ud800b', 'x\udcff', 123]){
    let legacy=2166136261;
    for(const c of String(raw)) legacy=Math.imul(legacy^c.codePointAt(0),16777619);
    assert.equal(ctx.hashStr(raw),legacy>>>0);
  }
});

test('F1 A2-01 expired cached answer cannot replace the current topic wording', () => {
  const r={id:'one',title:'A question',state:'done',finished:'2026-11-29 13:03:00',result_version:'second'};
  const [turn]=topicParser([r],{one:{answer:'replaced answer',result_version:'first'}})(firstTurn);
  assert.equal(turn.a,'First paragraph');
  const legacy={id:r.id,at:r.finished,from:'Codex',to:'Claude',answer:'unversioned old text'};
  assert.equal(topicParser([r])(firstTurn,[legacy])[0].a,'First paragraph');
  assert.equal(topicParser([r])(firstTurn,[{...legacy,result_version:'second',answer:'verified'}])[0].a,'verified');
});

test('F1 A2-03 fenced speaker and round examples stay in their original speech',()=>{
  const ctx=vm.createContext({aiMsg:({role,text})=>JSON.stringify({role,text}),engOf:s=>s,md:s=>s,sepPill:()=>'',trRound:s=>s});
  vm.runInContext(section(html,'function renderTranscript(', '/* ---------- 设置'),ctx);
  for(const fence of ['````','~~~']){
    ctx.src=['# 会商记录','### 甲（Claude · fixture）','example:',fence+'md','### 乙（Codex · sample）','## 第 1 轮',fence,'end'].join('\n');
    const speech=JSON.parse(vm.runInContext('renderTranscript(src)',ctx));assert.equal(speech.role,'甲');assert.match(speech.text,/乙（Codex/);
  }
});

test('F1 A2-08 full detail caches evict old data and validators but keep the open record',async()=>{
  const ctx=vm.createContext({HTTP:true,SEL:{type:'rec',key:'0'},M:{recs:new Map()},window:{},ETAGS:{},parseEntry:JSON.parse,tr:k=>k,
    async fetchText(path,accept){const id=path.split('/')[1];accept(JSON.stringify({id,answer:'x'.repeat(2048)}));ctx.ETAGS[path]='current';}});
  vm.runInContext(section(html,'const entryRequests =','/* ---------- 交接卡'),ctx);
  for(let i=0;i<300;i++) await vm.runInContext("new Promise(done=>loadEntry('会商记录/"+i+"/view.js','COUNCIL_VIEW','"+i+"',done))",ctx);
  assert.ok(ctx.window.COUNCIL_VIEW['0']);assert.ok(ctx.window.COUNCIL_VIEW['299']);
  assert.ok(Object.keys(ctx.window.COUNCIL_VIEW).length<=64);assert.ok(Object.keys(ctx.ETAGS).length<=64);
});

test('F1 A2-09 file snapshots can publish two different states in one second',()=>{
  const p=panel(false);
  for(const state of ['running','done']){
    p.ctx.current={id:'r',state};p.run("onData({generated:'same second',jobs:[current]});onIndex({generated:'same second',records:[current]})");
  }
  assert.equal(p.run('D.jobs[0].state'), 'done');assert.equal(p.run('X.records[0].state'),'done');
});

test('F1 A2-10 Korea archive times and ISO offsets resolve to the same instant in UTC',()=>{
  const ctx=vm.createContext({location:{protocol:'file:'},Date:class extends Date{
    constructor(value){super(typeof value==='string' && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$/.test(value)?value+'Z':value);}
  }});
  vm.runInContext(section(html,'const T =','const ss ='),ctx);
  assert.equal(vm.runInContext("+T('2026-12-05 12:00:00')",ctx),Date.parse('2026-12-05T03:00:00Z'));
  assert.equal(vm.runInContext("+T('2026-12-05T12:00:00+02:00')",ctx),Date.parse('2026-12-05T10:00:00Z'));
});

test('F1 A2-16 every terminal result version is presented once, including retries',()=>{
  const studio=fs.readFileSync(path.join(__dirname,'../面板素材/场景/工作室.js'),'utf8');
  const ctx=vm.createContext({FX_PENDING:new Map(),FX_SEEN:new Set(),demo:false,rememberJob:j=>j,fxUntil:0});
  vm.runInContext(section(studio,'  function confirmFeedbackFrame(', '  function finishedFx('),ctx);
  for(const state of ['error','done'])for(const version of ['one','two']){
    ctx.j={id:'same',state,result_version:version};vm.runInContext('queueFeedback(j);',ctx);
    assert.equal(ctx.FX_PENDING.size,1);
    vm.runInContext('feedbackJob = feedbackInFrame = j; feedbackPresented = false; confirmFeedbackFrame(1); queueFeedback(j);',ctx);
    assert.equal(ctx.FX_PENDING.size,0);
  }
});

test('F1 A2-22 retired paper transfers stay bounded and replay only a new late sequence',()=>{
  const src=fs.readFileSync(path.join(__dirname,'../面板素材/场景/对话线.js'),'utf8');
  const ctx=vm.createContext({THREE:{Vector3:class{}},flowLabels:{ask:1},Object,Number,Math});
  const code=section(src,'export function createPaperTransfers(', '  function badgeFor(').replace('export ','');
  vm.runInContext(code+'return {sync,pending,consumedThrough};}',ctx);
  const p=vm.runInContext('createPaperTransfers({}, {})',ctx), feed=(id,n,t)=>({flow:[{id:id+':'+n,k:'ask',from:'codex',to:'claude',t}]});
  const live=Object.fromEntries(Array.from({length:4000},(_,i)=>['j'+i,feed('j'+i,1,100)]));
  p.sync(live,{},100);p.pending.length=0;p.sync({},{},130);
  assert.ok(p.consumedThrough.size<=512);
  p.sync({j0:live.j0,j3999:live.j3999},{},131);assert.equal(p.pending.length,0);
  p.sync({j3999:feed('j3999',2,132)},{},132);assert.equal(p.pending.length,1);
});

test('F1 A2-26 localized installation manifests resolve to the same app and icons', () => {
  const root = path.join(__dirname,'..'), origin = 'https://example.invalid/';
  const load = relative => {
    const url = new URL(relative,origin);
    const manifest = JSON.parse(fs.readFileSync(path.join(root,relative),'utf8'));
    const absolute = p => new URL(p,url).href;
    return {manifest,resources:[absolute(manifest.id),absolute(manifest.start_url),absolute(manifest.scope),
      ...manifest.icons.map(icon=>({...icon,src:absolute(icon.src)}))]};
  };
  const canonical = load('面板.webmanifest');
  assert.equal(canonical.manifest.name,'Roundbench');
  assert.equal(canonical.manifest.short_name,'Roundbench');
  for (const [lang,name] of [['en','Roundbench'],['ko','라운드벤치']]){
    const {manifest,resources} = load('面板素材/语言/安装-'+lang+'.webmanifest');
    assert.equal(manifest.lang,lang);
    assert.equal(manifest.name,name);
    assert.equal(manifest.short_name,name);
    assert.notEqual(manifest.description,canonical.manifest.description);
    assert.deepEqual(resources,canonical.resources);
  }
});

const debateS1 = {id:'D', kind:'debate', state:'running', phase:'opening', round:0, engines:['codex','claude'], mod:'claude'};
const askS1 = (id, target, sender) => ({id, kind:'ask', state:'running', engines:[target], sender});
const moveS1 = (n, k, from = 'codex', to = 'claude', t = 100, job = 'D') => ({id:job+':'+n, k, from, to, t});

test('S1 opening and adjacent rounds keep each real speaker over placeholder thought', () => {
  const direct = studioVM.director(), flow = [moveS1(1,'statement')];
  const act = {a:{k:'think', e:'codex', since:101, t:101}};
  const state = {jobs:[debateS1], live:{D:{flow,act}}};
  const open = direct(state,101);
  assert.equal(open.plan.codex.act,'argue'); assert.equal(open.says.codex.key,'statement');
  assert.deepEqual([...open.links].map(l=>[l.from,l.to]),[['codex','claude']]);
  state.jobs = [{...debateS1, phase:'round', round:1}];
  flow.push(moveS1(2,'assign','claude','codex',101),moveS1(3,'challenge','claude','codex',101),
    moveS1(4,'agree','claude','codex',102),moveS1(5,'statement','claude','claude',102));
  const both = direct(state,103);
  assert.equal(both.plan.codex.eventKind,'statement'); assert.equal(both.plan.claude.eventKind,'agree');
  assert.equal(both.plan.claude.look,'codex'); assert.equal(both.links.length,2);
  for (const kind of ['read','search','shell','edit','write','tool']) {
    act.a.k = kind;
    assert.equal(direct(state,103).says.codex.key,kind);
  }
  act.a.k = 'think';
  assert.equal(direct(state,104.01).says.codex.key,'think');
  flow.push(moveS1(6,'challenge','codex','claude',103));
  assert.equal(direct(state,103).speaker,'codex');
});

test('S1 the summary host takes the stage while the other debater finishes their turn', () => {
  const direct = studioVM.director(), job = {...debateS1, phase:'summary', round:1};
  const flow = [moveS1(1,'challenge','claude','codex'),moveS1(2,'statement')];
  for (const kind of ['think','write','read']) {
    const state = {jobs:[job],live:{D:{flow,act:{mod:{k:kind,e:'claude',t:101}}}}};
    const d = direct(state,102);
    assert.equal(d.plan.codex.eventKind,'statement');
    assert.equal(d.plan.claude.act,kind === 'read' ? 'read' : 'speak');
    assert.equal(d.says.claude.key,kind === 'read' ? 'read' : 'sum');
    if (kind !== 'read') { assert.ok(d.plan.claude.stand); assert.equal(d.hostLight,1); }
    assert.equal(direct(state,105).plan.codex.act,'listen');
  }
});

test('S1 background opening and summary keep thought, background rounds show turns', () => {
  const direct = studioVM.director(), other = askS1('A','antigravity','user');
  for (const [phase,round,act] of [['opening',0,'ponder'],['summary',1,'ponder'],['round',1,'argue']]) {
    const d = direct({jobs:[other,{...debateS1,phase,round}],live:{D:{flow:[moveS1(1,'statement')],
      act:{a:{k:'think',e:'codex',t:101}}}}},101);
    assert.equal(d.plan.codex.act,act);
  }
});

test('S1 the scripted live debate keeps its opening, single speaker and summary cues', () => {
  const direct = studioVM.director(), flow = [moveS1(1,'statement'),moveS1(2,'challenge','claude','codex')];
  const state = {demoKey:'liveDebate',jobs:[debateS1],live:{D:{flow}}};
  assert.equal(direct(state,101).speaker,undefined);
  state.jobs = [{...debateS1,round:1,phase:'round'}];
  const round = direct(state,101);
  assert.equal(round.plan.codex.act,'ponder'); assert.equal(round.speaker,'claude');
  flow.push(moveS1(3,'assign','claude','codex',101));
  assert.equal(direct(state,101).speaker,undefined);
  state.jobs[0].phase='summary'; assert.equal(direct(state,101).plan.claude.act,'speak');
});

test('S1 only the sender who is merely waiting or queued releases transfers', async () => {
  const direct = studioVM.director(), p = await studioVM.paperTransfers(), event = moveS1(1,'answer');
  for (const state of ['running','queued']) {
    const other = {...askS1('B','antigravity','claude'),state};
    const d = direct({jobs:[other]},100);
    assert.equal(d.waiting.claude,true); assert.equal(d.owner.claude,'B');
    assert.equal(d.waiting.antigravity,undefined);
  }
  assert.equal(direct({jobs:[askS1('B','claude','claude')]},100).waiting.claude,undefined);
  const live = {D:{flow:[event]}}, owner = {claude:'B',codex:'D'};
  p.sync(live,owner,100,100,{claude:true}); p.frame(0,false);
  assert.equal(p.boardMarks.size,0); assert.ok(p.inFlight('codex','claude'));
  p.sync(live,{claude:'C',codex:'D'},101,101,{claude:true});
  assert.ok(p.inFlight('codex','claude'));
  p.sync(live,owner,101,101,{}); assert.equal(p.boardMarks.get('D').id,event.id); assert.equal(p.debug().length,0);
  p.clear(); p.sync(live,owner,100); p.frame(0,false);
  assert.equal(p.boardMarks.get('D').id,event.id);
  p.clear(); p.sync({D:{flow:[moveS1(1,'statement','antigravity','codex'),moveS1(2,'challenge','antigravity','codex')]}},
    {antigravity:'B'},100,100,{claude:true});
  assert.equal(p.boardMarks.get('D').k,'challenge');
});

test('S1 self-addressed transfers show one name and a 1.2 second badge, with one error shake', async () => {
  const shakes = [], p = await studioVM.paperTransfers({shake:e=>shakes.push(e)});
  for (const [n,k,phase] of [[1,'assign','envelope'],[2,'summary','delivered'],[3,'error','returned']]) {
    const f = moveS1(n,k,'claude','claude');
    p.clear(); p.sync({D:{flow:[f]}},{},100); p.frame(0,false);
    assert.equal(p.debug()[0].phase,phase); assert.equal(p.inFlight('claude','claude'),false);
    p.frame(.5,false); p.relayout(); p.frame(.5,false); p.frame(1.19,false);
    assert.equal(p.badges().length,1); p.frame(1.21,false); assert.equal(p.badges().length,0);
  }
  assert.deepEqual(shakes,['claude']);
  const ctx = vm.createContext({transfers:p,transferName:e=>e,tr:k=>k});
  vm.runInContext(section(studioVM.scene('工作室.js'),'  function transferCardLine(', '  function boardModel('),ctx);
  p.boardMarks.set('D',moveS1(4,'assign','claude','claude'));
  assert.equal(ctx.transferCardLine('D'),'claude · studio.talk.assign');
});

test('S1 first observation, resume, receipt order and remount share the 20 second window', async () => {
  const seen = new Set(), p = await studioVM.paperTransfers({getHistory:()=>seen});
  const data = {D:{flow:[moveS1(1,'ask','claude','codex',80),moveS1(2,'answer','codex','claude',105),moveS1(3,'fetched','codex','claude',114)]}};
  for (const age of [6,15,20,25]) {
    p.clear(); seen.clear(); p.sync({}, {}, 80+age, 80+age);
    p.sync({D:{flow:data.D.flow.slice(0,1)}},{},80+age); p.frame(0,false);
    assert.equal(p.debug().length,age <= 20 ? 1 : 0);
  }
  p.clear(); seen.clear(); p.sync({D:{flow:data.D.flow.slice(0,1)}},{},80); p.frame(0,false);
  p.resume(120); p.sync(data,{},120); p.frame(40,false);
  assert.equal(p.debug()[0].kind,'answer'); p.frame(41.6,false);
  assert.equal(p.debug()[0].phase,'stamp'); p.onBadgeLayout('flow:D:3',true,120);
  p.frame(43,false); p.sync(data,{},121); assert.equal(p.busy,false);
  const remount = await studioVM.paperTransfers({getHistory:()=>seen});
  remount.sync(data,{},121); remount.frame(0,false); assert.equal(remount.busy,false);
});

test('S1 catch-up consumes all older IDs and plays just the newest two per meeting plus fresh events', async () => {
  const history = new Set(), p = await studioVM.paperTransfers({getHistory:()=>history});
  const make = job => [76,82,86,90,96,100].map((t,i)=>moveS1(i+1,'statement','codex','claude',t,job));
  const live = {A:{flow:make('A')},B:{flow:make('B')}}, ids = new Set();
  p.sync(live,{},100);
  for (let t=0;t<16;t+=.2) {p.frame(t,false); for (const f of p.debug()) ids.add(f.id);}
  assert.deepEqual([...ids].sort(),['A:3','A:4','A:5','A:6','B:3','B:4','B:5','B:6']);
  p.sync(live,{},110); p.frame(17,false); assert.equal(p.busy,false);
  const remount = await studioVM.paperTransfers({getHistory:()=>history});
  remount.sync(live,{},101); remount.frame(0,false); assert.equal(remount.busy,false);
  history.clear();
  p.clear(); p.sync({A:{flow:[moveS1(1,'answer','codex','claude',80),moveS1(2,'fetched','codex','claude',105)]}},{},100+6);
  p.frame(0,false); assert.equal(p.debug()[0].kind,'fetched');
});

test('S1 single answers and errors remain eligible for one minute; debate celebrations for twelve seconds', () => {
  const recs = new Map(), ctx = vm.createContext({M:{recs},Date:{now:()=>100000},T:t=>new Date(t),terminalJob:r=>r});
  vm.runInContext(section(html,'function finishedJobs()', '/* 这位成员此刻'),ctx);
  for (const [id,kind,state,age] of [['a','ask','done',30],['b','debate','error',60],['c','ask','error',70],
    ['d','debate','done',30],['e','debate','done',12]]) recs.set(id,{id,kind,state,finished:100000-age*1000});
  assert.deepEqual([...ctx.finishedJobs()].map(j=>j.id),['e','a','b']);
});

test('view-wide layout rules never lock the settings drawer body', () => {
  // body 上的 studio-view / data-view 只能管主视图 #pane；设置抽屉的 .pbd 必须照常滚动
  const css = html.slice(0, html.indexOf('</style>')).replace(/\/\*[\s\S]*?\*\//g, '');
  const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)];
  const loose = rules.filter(([, sel]) => sel.split(',').some(s => /\.(?:studio|data)-view\b/.test(s) && /\.pbd\b/.test(s) && !/#pane\s*>\s*\.pbd/.test(s)));
  assert.deepEqual(loose.map(([, sel]) => sel.trim()), []);
  assert.ok(rules.some(([sel, body]) => /\.drawer \.pbd/.test(sel) || /\.pbd\{flex:1;min-height:0;overflow:auto/.test(sel + '{' + body)), 'drawer body keeps the scrolling .pbd base rule');
});

/* ---------- v4.10.2 前端修复 ---------- */
const studioSource = studioVM.scene('工作室.js');
function dvDictionary() { const w = {}; vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', '面板素材', '语言', '数据视图.js'), 'utf8'), {window: w}); return w.DV_I18N; }
function studioDictionary() { const w = {}; vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', '面板素材', '语言', '工作室.js'), 'utf8'), {window: w}); return w.__STUDIO_I18N; }

test('I3 Escape inside a text field only clears it and does not close the open record', () => {
  const ctx = vm.createContext({Event: class { constructor(type, init) { this.type = type; this.bubbles = !!(init && init.bubbles); } }});
  vm.runInContext(section(html, 'const TEXT_FIELD =', "addEventListener('keydown', e => {"), ctx);
  const FIELDS = vm.runInContext('TEXT_FIELD', ctx);
  assert.match(FIELDS, /textarea/); assert.match(FIELDS, /\[type=range\]/); assert.match(FIELDS, /\[type=checkbox\]/);
  const field = value => ({value, events: [], blurred: false, matches(sel) { return sel === FIELDS; },
    dispatchEvent(e) { this.events.push(e.type); }, blur() { this.blurred = true; }});
  const escape = el => { ctx.el = el; return vm.runInContext('escapeInField(el)', ctx); };
  const filled = field('abc');
  assert.equal(escape(filled), true); assert.equal(filled.value, ''); assert.deepEqual(filled.events, ['input']); assert.equal(filled.blurred, false);
  const empty = field('');
  assert.equal(escape(empty), true); assert.equal(empty.blurred, true); assert.deepEqual(empty.events, []);
  assert.equal(escape({value: 'x', matches: () => false}), false);   // 滑块、复选框、按钮等照旧
  assert.equal(escape(null), false); assert.equal(escape({}), false);
  // 全局 Esc：菜单、设置抽屉先处理；输入框其次；最后才关记录
  assert.match(html, /showSet\(false\); return; \}\s*if \(escapeInField\(e\.target\)\) return;\s*const detail/);
});

test('I7 English singulars: 1 session, 1 error, 1 record', () => {
  const D = dvDictionary(), keys = lang => Object.keys(D[lang]).sort().join();
  assert.equal(keys('zh'), keys('en')); assert.equal(keys('en'), keys('ko'));
  const count = (cur, key, n, vars) => {
    const ctx = vm.createContext({lang: () => cur, num: String,
      t: (k, v) => { const s = D[cur][k] ?? D.zh[k]; return s == null ? k : String(s).replace(/\{(\w+)\}/g, (m, x) => (v && v[x] != null ? v[x] : m)); }});
    vm.runInContext(section(views, '  function tn(', '  /** 词条文件没跟着'), ctx);
    Object.assign(ctx, {key, n, vars});
    return vm.runInContext('tn(key, n, vars)', ctx);
  };
  for (const [key, one, many] of [['dv.nTimes', '1 session', '2 sessions'], ['dv.nErr', '1 error', '2 errors'], ['dv.unit.councils', 'session', 'sessions'],
    ['dv.unit.windows', 'window', 'windows'], ['dv.unit.errors', 'error', 'errors'], ['dv.rh.len', '1 char', '2 chars'], ['dv.rh.conclLen', 'Conclusion · 1 char', 'Conclusion · 2 chars'],
    ['dv.flow.moreWins', '1 more window', '2 more windows'], ['dv.flow.moreTopics', '1 more topic', '2 more topics'], ['dv.ov.topicsSub', 'from 1 window', 'from 2 windows'],
    ['dv.ov.nAsk', '1 ask', '2 asks'], ['dv.ov.nDebate', '1 debate', '2 debates']]) {
    assert.equal(count('en', key, 1), one, key); assert.equal(count('en', key, 2), many, key);
    assert.equal(count('en', key, 0), many.replace('2', '0'), key + ' zero uses the plural');
  }
  assert.equal(count('en', 'dv.jr.meta', 1, {r: '1', n: '3'}), '1 round · 3 parties');
  assert.equal(count('en', 'dv.jr.meta', 2, {r: '2', n: '3'}), '2 rounds · 3 parties');
  assert.equal(count('ko', 'dv.nTimes', 1), '1회'); assert.equal(count('zh', 'dv.nTimes', 1), '1 次');
  // 不再有绕过 tn 的直接写法
  for (const key of ['dv.nErr', 'dv.nTimes', 'dv.rh.len', 'dv.rh.conclLen', 'dv.flow.moreWins', 'dv.flow.moreTopics', 'dv.ov.topicsSub', 'dv.ov.hoursSub', 'dv.ov.streakNow', 'dv.jr.meta'])
    assert.ok(!views.includes("t('" + key + "'"), key);
  assert.ok(!views.includes("t('dv.unit."));
  // 工作室的议题板和档案柜
  const S = studioDictionary(), skeys = lang => Object.keys(S[lang]).sort().join();
  assert.equal(skeys('zh'), skeys('en')); assert.equal(skeys('en'), skeys('ko'));
  const studio = (cur, key, n) => {
    const ctx = vm.createContext({curLang: () => cur, tr: (k, v) => { const s = S[cur][k] ?? S.zh[k]; return s == null ? k : String(s).replace(/\{(\w+)\}/g, (m, x) => (v && v[x] != null ? v[x] : m)); }});
    vm.runInContext(section(studioSource, 'function trn(', '// 字体：和面板一致'), ctx);
    Object.assign(ctx, {key, n}); return vm.runInContext('trn(key, n)', ctx);
  };
  assert.equal(studio('en', 'studio.board.todayN', 1), '1 council today'); assert.equal(studio('en', 'studio.board.todayN', 3), '3 councils today');
  assert.equal(studio('en', 'studio.tag.archive.n', 1), '1 record'); assert.equal(studio('en', 'studio.tag.archive.n', 0), '0 records');
  assert.match(studio('en', 'studio.board.multi', 1), /^1 council/); assert.equal(studio('ko', 'studio.tag.archive.n', 1), '기록 1건');
  assert.ok(!studioSource.includes("tr('studio.board.todayN'") && !studioSource.includes("tr('studio.board.multi'") && !studioSource.includes("tr('studio.tag.archive.n'"));
});

test('I8 studio keys 1 and 2 ignore modifiers, inert pages, dialogs and fields', () => {
  const ctx = vm.createContext({});
  vm.runInContext(section(studioSource, 'function cameraKey(', '// 字体：和面板一致'), ctx);
  const host = (inert = false, connected = true) => ({isConnected: connected, closest: sel => (inert && sel === '[inert]' ? {} : null)});
  const press = (key, extra = {}, h = host()) => { Object.assign(ctx, {ev: {key, target: {closest: () => null}, ...extra}, h}); return vm.runInContext('cameraKey(ev, h)', ctx); };
  assert.equal(press('1'), 'full'); assert.equal(press('2'), 'seats'); assert.equal(press('3'), null);
  for (const mod of ['ctrlKey', 'metaKey', 'altKey']) assert.equal(press('2', {[mod]: true}), null, mod);
  assert.equal(press('2', {isComposing: true}), null);
  assert.equal(press('2', {}, host(true)), null, 'settings drawer or dialog (#app inert)');
  assert.equal(press('2', {}, host(false, false)), null, 'disconnected');
  assert.equal(press('2', {target: {closest: () => ({})}}), null, 'text field');
  assert.match(studioSource, /const camera = cameraKey\(ev, host\);/);
});

test('I9 round titles translate every segment, including the partial-result suffix', () => {
  const p = panel();
  p.ctx.LANG = () => p.run('window.I18N.lang');
  p.run(section(html, 'const STAGE_WORDS =', '/* ---------- 成员：'));
  const title = t => { p.ctx.title = t; return p.run('trRound(title)'); };
  const sample = '第 0 轮 · 独立作答 · 部分完成';
  assert.equal(title(sample), '独立作答 · 部分完成');   // 没有「第 0 轮」：独立作答不算在轮数里
  assert.equal(title('第 2 轮 · 交叉质询'), '质询 2');
  p.run("window.I18N.set('en')");
  assert.equal(title(sample), 'Opening · Partially completed');
  assert.equal(title('第 2 轮 · 交叉质询'), 'Round 2');
  assert.equal(title('第 1 轮 · 交叉质询 · Partially completed'), 'Round 1 · Partially completed');
  p.run("window.I18N.set('ko')");
  assert.equal(title(sample), '독립 답변 · 일부 완료');
  assert.equal(title('第 1 轮 · 交叉质询 · 일부 완료'), '질의 1 · 일부 완료');
  assert.doesNotMatch(title(sample), /[\u4e00-\u9fff]/);
});

test('I10 evidence labels follow the interface language', () => {
  const p = panel();
  p.run(section(html, 'const esc =', 'const T ='));
  p.run(section(html, 'const EV_CLS =', 'function inline('));
  const tags = () => p.run("evTags('[事实][推断][猜测][需核实]')").replace(/<span class="ev [figv]" title="[^"]*">/g, '|').replace(/<\/span>/g, '');
  assert.equal(tags(), '|事实|推断|猜测|需核实');
  p.run("window.I18N.set('en')"); assert.equal(tags(), '|Fact|Inference|Guess|To verify');
  p.run("window.I18N.set('ko')"); assert.equal(tags(), '|사실|추론|추측|확인 필요');
});

test('I11 the display-style menu moves with the arrow keys, Home and End', () => {
  const button = name => ({name, pressed: false, getAttribute(k) { return k === 'aria-pressed' ? String(this.pressed) : null; }, focus() { ctx.document.activeElement = this; }});
  const items = ['light', 'dark', 'glass', 'obsidian', 'auto'].map(button); items[1].pressed = true;
  const ctx = vm.createContext({document: {activeElement: null}});
  vm.runInContext(section(html, 'const roving =', "$('#themeSeg').addEventListener('keydown', e => { menuKey"), ctx);
  const d = {open: false, querySelectorAll: () => items};
  const press = key => { const e = {key, prevented: false, preventDefault() { this.prevented = true; }}; Object.assign(ctx, {e, d}); const r = vm.runInContext("menuKey(e, d, '[data-theme-set]')", ctx); return {r, e}; };
  assert.equal(press('Enter').r, false); assert.equal(press('ArrowDown').e.prevented, true);
  assert.equal(d.open, true); assert.equal(ctx.document.activeElement, items[1], 'opens on the current style');
  press('ArrowDown'); assert.equal(ctx.document.activeElement, items[2]);
  press('ArrowUp'); press('ArrowUp'); assert.equal(ctx.document.activeElement, items[0]);
  press('ArrowUp'); assert.equal(ctx.document.activeElement, items[4], 'wraps');
  press('Home'); assert.equal(ctx.document.activeElement, items[0]); press('End'); assert.equal(ctx.document.activeElement, items[4]);
  ctx.document.activeElement = null; d.open = false; press('ArrowUp'); assert.equal(ctx.document.activeElement, items[4]);
});

test('I12 filter and studio camera survive a reload and tolerate unreadable storage', () => {
  const store = new Map();
  const ctx = vm.createContext({localStorage: {getItem: k => (store.has(k) ? store.get(k) : null), setItem: (k, v) => { store.set(k, String(v)); }}});
  const code = html.slice(html.indexOf('const ss = {'), html.indexOf('\n', html.indexOf('\n', html.indexOf('const ss = {')) + 1)) + '\n'
    + section(html, 'const NAV_FILTERS =', 'let Q =');
  vm.runInContext(code, ctx);
  assert.equal(vm.runInContext('savedFilter()', ctx), 'all'); assert.equal(vm.runInContext('savedCamera()', ctx), 'full');
  vm.runInContext("ss.set('navFilter','issue'); ss.set('studioCam','seats')", ctx);
  assert.equal(vm.runInContext('savedFilter()', ctx), 'issue'); assert.equal(vm.runInContext('savedCamera()', ctx), 'seats');
  vm.runInContext("ss.set('navFilter','bogus'); ss.set('studioCam','podium')", ctx);
  assert.equal(vm.runInContext('savedFilter()', ctx), 'all'); assert.equal(vm.runInContext('savedCamera()', ctx), 'full');
  const broken = vm.createContext({localStorage: {getItem() { throw new Error('denied'); }, setItem() { throw new Error('denied'); }}});
  vm.runInContext(code, broken);
  assert.equal(vm.runInContext("ss.set('navFilter','run'); savedFilter()", broken), 'all'); assert.equal(vm.runInContext('savedCamera()', broken), 'full');
  // 写入点：点筛选、切镜头
  assert.match(html, /FILT = b\.dataset\.f; ss\.set\('navFilter', FILT\);/);
  assert.match(html, /onCamera: k => \{ if \(k === 'full' \|\| k === 'seats'\) ss\.set\('studioCam', k\);/);
  // 流向的时间范围
  const flowStore = new Map();
  const fctx = vm.createContext({localStorage: {getItem: k => (flowStore.has(k) ? flowStore.get(k) : null), setItem: (k, v) => { flowStore.set(k, String(v)); }}});
  vm.runInContext(section(views, '  const RANGE_KEY =', '  function flow('), fctx);
  assert.equal(vm.runInContext('rangeSaved()', fctx), 0);
  vm.runInContext("rangeSave('30')", fctx); assert.equal(vm.runInContext('rangeSaved()', fctx), 30);
  vm.runInContext("rangeSave('all')", fctx); assert.equal(vm.runInContext('rangeSaved()', fctx), 0);
  vm.runInContext("rangeSave('7')", fctx); assert.equal(vm.runInContext('rangeSaved()', fctx), 7);
  flowStore.set('council.flowRange', '999'); assert.equal(vm.runInContext('rangeSaved()', fctx), 0);
  const denied = vm.createContext({localStorage: {getItem() { throw new Error('x'); }, setItem() { throw new Error('x'); }}});
  vm.runInContext(section(views, '  const RANGE_KEY =', '  function flow('), denied);
  assert.equal(vm.runInContext("rangeSave('7'); rangeSaved()", denied), 0);
});

test('I2 a dialog keeps what was typed when it is dismissed and drops it once sent', () => {
  const ctx = vm.createContext({});
  vm.runInContext(section(html, 'const dialogDrafts =', 'function dialog('), ctx);
  let text = 'half-written';
  ctx.read = () => (text.trim() ? {text} : null);
  const open = () => { ctx.instance = {}; return {instance: ctx.instance, saved: vm.runInContext("keepDraft(instance, 'bring:t', read)", ctx)}; };
  const first = open(); assert.equal(first.saved, undefined);
  first.instance.leave();                                                            // Esc / 点背景 / 取消
  const second = open(); assert.deepEqual({...second.saved}, {text: 'half-written'});
  second.instance.sent = true; second.instance.leave();                              // 发送成功
  assert.equal(open().saved, undefined);
  text = '   '; open().instance.leave(); assert.equal(open().saved, undefined, 'blank text is not kept');
  assert.match(html, /instance\.leave\?\.\(\);\s*activeDialog = null;/);
  assert.equal((html.match(/instance\.sent = true; instance\.close\(\)/g) || []).length, 2);
});

test('I1 each chart has a single roving tab stop and arrow keys move it', () => {
  class Item {
    constructor(svg) { this.svg = svg; this.attrs = new Map(); this.handlers = {}; this.ownerSVGElement = svg; }
    setAttribute(k, v) { this.attrs.set(k, String(v)); } getAttribute(k) { return this.attrs.has(k) ? this.attrs.get(k) : null; }
    focus() { ctx.active = this; this.handlers['focus.rove']?.call(this); }
  }
  const svg = { items: [], querySelectorAll(sel) { assert.equal(sel, '[data-gb]'); return this.items.filter(i => i.attrs.has('data-gb')); },
    querySelector(sel) { assert.equal(sel, '[data-gb][tabindex="0"]'); return this.items.find(i => i.attrs.has('data-gb') && i.getAttribute('tabindex') === '0') || null; } };
  const frames = [], ctx = vm.createContext({W: {requestAnimationFrame: cb => frames.push(cb)}, active: null});
  vm.runInContext(section(views, '  const roveButtons =', '  const emptyHTML'), ctx);
  const select = items => { const sel = {attr(k, v) { for (const i of items) i.setAttribute(k, typeof v === 'function' ? v.call(i) : v); return sel; },
    each(fn) { items.forEach(i => fn.call(i)); return sel; }, on(name, cb) { for (const i of items) i.handlers[name] = cb; return sel; }}; return sel; };
  const make = n => Array.from({length: n}, () => { const i = new Item(svg); svg.items.push(i); return i; });
  const stops = () => svg.items.filter(i => i.getAttribute('tabindex') === '0');
  const first = make(6); let activated = 0;
  Object.assign(ctx, {selection: select(first), activate() { activated++; }});
  vm.runInContext("graphButton(selection, 'Name', activate)", ctx);
  assert.equal(stops().length, 1); assert.equal(stops()[0], first[0]);
  assert.ok(first.every(i => i.getAttribute('role') === 'button' && i.getAttribute('aria-label') === 'Name' && i.attrs.has('data-gb')));
  frames.splice(0).forEach(f => f()); assert.equal(stops().length, 1);
  const key = (item, k) => item.handlers['keydown.access'].call(item, {key: k, preventDefault() {}, stopPropagation() {}});
  key(first[0], 'ArrowRight'); assert.equal(ctx.active, first[1]); assert.deepEqual(stops(), [first[1]]);
  key(first[1], 'ArrowDown'); key(first[2], 'ArrowLeft'); key(first[1], 'ArrowUp'); assert.equal(ctx.active, first[0]);
  key(first[0], 'ArrowLeft'); assert.equal(ctx.active, first[5], 'wraps'); assert.deepEqual(stops(), [first[5]]);
  key(first[5], 'Enter'); key(first[5], ' '); assert.equal(activated, 2);
  // 重画后原来的停靠点被删：新进来的补上；没有新进来的由 roveStop 补上
  svg.items.splice(svg.items.indexOf(first[5]), 1); assert.equal(stops().length, 0);
  vm.runInContext('roveStop(first[0].svg)', Object.assign(ctx, {first}));
  assert.deepEqual(stops(), [first[0]]);
  svg.items.splice(svg.items.indexOf(first[0]), 1);
  const extra = make(2); Object.assign(ctx, {selection: select(extra)}); vm.runInContext("graphButton(selection, 'More', activate)", ctx);
  assert.deepEqual(stops(), [extra[0]]); assert.equal(extra[1].getAttribute('tabindex'), '-1');
});

test('F3 a replay that is not live starts at the left edge on a narrow screen', () => {
  assert.match(views, /box\.scrollLeft = m\.live \? clamp\(PL\.focusX - box\.clientWidth, 0, over\) : 0;/);
});
test('programs still on an old version get a notice that names them, their sessions and both versions', () => {
  const text = {}, el = { querySelector: () => text }, store = {};
  let storageWorks = true;
  const ctx = vm.createContext({
    window: {}, navigator: { onLine: true }, document: { hidden: false, documentElement: {}, activeElement: null }, setTimeout, clearTimeout,
    localStorage: {
      getItem: k => storageWorks ? store[k] ?? null : (() => { throw new Error('denied'); })(),
      setItem: (k, v) => { if (!storageWorks) throw new Error('denied'); store[k] = String(v); },
    },
    $: s => s === '#staleClients' ? el : {}, esc: s => String(s ?? ''),
  });
  vm.runInContext(i18nCore, ctx);
  vm.runInContext(i18nPanel, ctx);
  vm.runInContext('var tr = (k, v) => window.I18N.t(k, v), LANG = () => window.I18N.lang, X = null, D = null;', ctx);
  vm.runInContext(section(html, 'const appVersion', 'function localPanelURL()'), ctx);
  const claude = { kind: 'mcp', app: 'Claude Code', version: '4.10.1', n: 4 }, codex = { kind: 'mcp', app: 'Codex', version: '4.10.1' };
  ctx.D = { version: '4.10.2', stale_clients: [claude, codex] };
  const shown = lang => { vm.runInContext(`window.I18N.set('${lang}'); staleNote()`, ctx); return el.hidden ? null : text.innerHTML; };
  assert.equal(shown('zh'), '<b>需要重启：Claude Code（4 个会话）、Codex</b>还在用旧版 Roundbench 4.10.1，重启后用上 4.10.2');
  assert.equal(shown('en'), '<b>Restart needed: Claude Code (4 sessions), Codex</b>Still running Roundbench 4.10.1. Restart to use 4.10.2.');
  assert.match(shown('ko'), /Claude Code 세션 4개, Codex 재시작이 필요해요.*4\.10\.1.*4\.10\.2/);
  vm.runInContext('X = {version: "4.10.3"}', ctx);                                            // 索引比数据新：目标版本以 appVersion 为准
  assert.match(shown('zh'), /4\.10\.1，重启后用上 4\.10\.3/);
  ctx.D = { ...ctx.D, version: '4.10.3' };                                                      // 之后的数据都由现在这个版本写出
  vm.runInContext('staleDismiss(staleRows(appVersion()))', ctx);                              // 点过 ×
  assert.equal(shown('zh'), null);
  ctx.D = { ...ctx.D, stale_clients: [claude] };                                                // 只重启了 Codex：仍然不出现
  assert.equal(shown('zh'), null);
  ctx.D = { ...ctx.D, stale_clients: [claude, { kind: 'mcp', app: 'Codex', version: '4.10.2' }] };   // 冒出没确认过的旧版本：重新出现
  assert.match(shown('zh'), /4\.10\.1 \/ 4\.10\.2/);
  vm.runInContext('staleDismiss(staleRows(appVersion()))', ctx);
  assert.equal(shown('zh'), null);
  vm.runInContext('X = {version: "4.10.4"}', ctx);                                            // 再升级一次又会出现
  assert.match(shown('zh'), /重启后用上 4\.10\.4/);
  storageWorks = false;                                                                         // 本地存储被禁用：这一页里照样关得掉
  vm.runInContext('staleDismiss(staleRows(appVersion()))', ctx);
  assert.equal(shown('zh'), null);
  vm.runInContext('X = null', ctx); ctx.D = { stale_clients: [{ kind: 'mcp', app: 'Codex' }] };  // 两边都没有版本号：整句不留空
  storageWorks = true;
  assert.equal(shown('zh'), '<b>需要重启：Codex</b>还在用旧版 Roundbench，重启后生效');
  ctx.D = { version: '4.10.4', stale_clients: [] };
  assert.equal(shown('zh'), null);
  vm.runInContext('X = {version: "4.10.4"}', ctx);                                          // 旧进程写回的数据：版本和名单都按旧代码算，不采用
  ctx.D = { version: '4.10.4', stale_clients: [{ kind: 'mcp', app: 'Claude 桌面端（聊天）', version: '4.10.3', n: 2 }] };
  assert.match(shown('en'), /Restart needed: Claude Desktop \(2 sessions\)/);                     // 带「（聊天）」的名字也翻译
  ctx.D = { version: '4.10.3', stale_clients: [{ kind: 'mcp', app: 'Claude Code', version: '4.10.3' }] };
  assert.match(shown('en'), /Restart needed: Claude Desktop \(2 sessions\)/);                     // 仍是现在这个版本算出来的名单
  assert.doesNotMatch(html, /id="staleClients"[^>]*>⚠/);                                       // 不再是一个没有说明的感叹号
});

const tick = () => new Promise(resolve => setImmediate(resolve));
const until = async (ok, ms = 2000) => { for (const end = Date.now() + ms; !ok() && Date.now() < end;) await new Promise(resolve => setTimeout(resolve, 1)); };
function dialogPanel(fetch){
  const elements = new Map(), store = new Map(), local = [], document = {createElement:() => ({click:()=>local.push('save')})};
  function el(key){
    if (!elements.has(key)) elements.set(key, {value:'',dataset:{},style:{},classList:{toggle(){}}, isConnected:true,
      getClientRects:()=>[1], focus(){ document.activeElement = this; }, querySelector:el,
      querySelectorAll:s => s === '.stg' || s === '.ho-tg .stg' ? seats : s.split(',').filter(x=>x.startsWith('#')).map(el),
      setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b;}, addEventListener(k,f){this[k]=f;},
      setAttribute(k,v){this[k]=v;},getAttribute(k){return this[k];},hasAttribute(k){return k in this;},removeAttribute(k){delete this[k];}});
    return elements.get(key);
  }
  Object.defineProperty(el('#mBody'),'innerHTML',{set(){
    for(const key of ['#bringText','#bringFiles','#selPrompt','#handoffDraft','#handoffFolder','#askMaterials','#againModels']) elements.delete(key);
  }});
  const members = ['claude','codex','antigravity'], seats = members.map(e=>Object.assign(el(e),{dataset:{e}}));
  const session = new Map();
  const ctx = actionPanel(fetch, store, {$:el, document, URLSearchParams, Blob, URL,
    sessionStorage:{getItem:k=>session.get(k),setItem:(k,v)=>session.set(k,v),removeItem:k=>session.delete(k)},
    window:{addEventListener(){},
    COUNCIL_VIEW:{r:{question:'q',answer:'a'}}}, SEL:{type:'topic',key:'a'}, canWrite:()=>true,
    M:{topics:new Map(), recs:new Map([['r',{id:'r',title:'title',engines:['claude']} ]])},
    navigator:{clipboard:{writeText:t=>local.push(t)}}, ss:{get:()=>'',set(){}}, T:()=>null, langAttr:()=>'', cleanTitle:String,
    memberIds:()=>members, isEng:e=>members.includes(e),engId:String, topicRecs:()=>[], bringAuthor:()=>'', av:()=>'',SVG:{},esc:String,mname:String,
    toast(){},renderPane(){},PANE_SIG:'',openRecord(){},waitRec(){},ProjectDiff:{excerpt:q=>q.text}});
  vm.runInContext(section(html,'let activeDialog =','/* ---------- 数据：') + section(html,'function hashStr(','let WMAP') +
    section(html,'const HO_CAP =','async function prepareHandoff(') + section(html,'function bringSelected()', '/* ---------- 选句') +
    section(html,'function selDialog(', '/* 右栏的点击'),ctx);
  ctx.D.home = 'fixture';
  const run = code => vm.runInContext(code,ctx);
  const choose = (e,group='.sel-targets') => el(group).click({target:{closest:()=>el(e)}});
  const diff = (quote={}) => ctx.selDialog('diff','claude',{ref:'r',draft:'ask',quote:{path:'a',staged:false,side:'new',start:1,end:1,text:'code',...quote}});
  return {ctx,el,run,choose,diff,store,local,close:()=>run('activeDialog.close()'),submit:()=>el('#mOk').onclick()};
}
test('F2 X2-01 bring and ask reopen with the original receipt, target and private body', async()=>{
  for (const bring of [true,false]){
    const posts = []; let unknown = false;
    const p = dialogPanel(async (url,o)=>{
      if (o.method !== 'POST') return Response.json({ok:false,state:unknown?'unknown':'pending',request_id:posts[0].request_id},{status:unknown?404:409});
      posts.push(JSON.parse(o.body)); if (posts.length===1) throw Error('offline');
      return Response.json({ok:true,topic:'a',id:'job'});
    });
    const open = () => bring ? p.ctx.bringSelected() : p.diff(), field = bring?'#bringText':'#selPrompt';
    open(); p.choose('codex'); p.el(field).value='private'; p.el('#bringFiles').value='secret.txt';
    await p.submit(); p.close(); open();
    assert.equal(p.el(field).value,'private'); assert.equal(p.el('codex')['aria-checked'],'true');
    if (bring) assert.equal(p.el('#bringFiles').value,'secret.txt');
    assert.equal(p.el('#mOk').textContent,'panel.write.check'); assert.equal(p.el(field).readOnly,true);
    unknown=true; await p.submit(); p.close(); open();
    assert.equal(p.el('#mOk').textContent,'panel.write.retry');
    assert.doesNotMatch(JSON.stringify([...p.store]),/private|secret/);
    await p.submit(); assert.equal(posts.length,2); assert.deepEqual(posts[0],posts[1]); assert.ok(posts[0].request_id);
    open(); assert.equal(p.el(field).value,bring?'':'ask');
  }
});
function delayedPanel(){
  let release, posts=0;
  const reply=new Promise(resolve=>release=resolve);
  return {...dialogPanel(()=>{ posts++; return reply; }),release,get posts(){return posts;}};
}
test('F2 X2-02 late bring receipts belong only to the submitted draft', async()=>{
  for (const partial of [true,false]){
    const p=delayedPanel();
    p.ctx.bringSelected(); p.choose('codex'); p.el('#bringText').value='A'; const sent=p.submit();
    p.close(); p.ctx.SEL.key='b'; p.ctx.bringSelected();
    p.release(Response.json({ok:true,topic:'a',partial,note_saved:partial})); await sent;
    assert.equal(p.el('#mOk').disabled,true); assert.equal(p.el('#mOk').textContent,'panel.bring.choose');
    p.close(); p.ctx.SEL.key='a'; p.ctx.bringSelected();
    assert.equal(p.el('#bringText').value,partial?'A':'');
    if (partial) assert.equal(p.el('#mOk').textContent,'panel.bring.repair');
  }
});
test('F2 X2-03 diff drafts require the same file, index, side, line range and text',()=>{
  const p=dialogPanel(); p.diff(); p.el('#selPrompt').value='for a'; p.close();
  for(const change of [{path:'b'},{staged:true},{side:'old'},{start:2},{end:2},{text:'edit'}]){
    p.diff(change); assert.equal(p.el('#selPrompt').value,'ask'); p.close();
  }
  p.diff(); assert.equal(p.el('#selPrompt').value,'for a');
});
test('F2 X2-15 handoff exit saves manual edits and selection until confirmed',async()=>{
  const p=dialogPanel(async (_,o)=>Response.json(o.method==='POST'?{ok:true,how:'sent'}:{ok:true,preview:false}));
  p.ctx.SEL={type:'rec',key:'r'};
  const open=async()=>{await p.ctx.handoffSelected(); await tick();};
  await open(); p.choose('codex','.ho-tg');
  const d=p.el('#handoffDraft'); d.value='edited';d.oninput();d.setSelectionRange(2,4); d.scrollTop=3;p.el('#handoffFolder').value='D:/mock';
  for (const leave of [p.close,()=>p.el('[data-close]').onclick(),()=>p.el('#modal').onclick({target:p.el('#modal')})]){
    leave(); await open(); const d=p.el('#handoffDraft'); assert.equal(d.value,'edited');assert.equal(p.el('#handoffFolder').value,'D:/mock');
    assert.deepEqual([d.selectionStart,d.selectionEnd,d.scrollTop],[2,4,3]);assert.equal(p.el('codex')['aria-checked'],'true');
  }
  p.el('#handoffOpen').click({preventDefault(){}});await tick();assert.equal(p.run('handoffDrafts.size'),0);
});
test('F2 X2-16 failed target lookup still allows both local exports',async()=>{
  const p=dialogPanel(async()=>{throw Error('offline');}); p.ctx.SEL={type:'rec',key:'r'};
  await p.ctx.handoffSelected(); await tick(); assert.equal(p.el('#handoffOpen')['aria-disabled'],'true');
  for(const id of ['#handoffCopy','#handoffSave']){ assert.equal(p.el(id).disabled,false); await p.el(id).onclick(); }
  assert.deepEqual(p.local,[p.el('#handoffDraft').value,'save']);
});

const modelRows = [{id:'new',efforts:['high','persistent']},{id:'old',efforts:['high']}];
const modelSource = section(html,'const EFFS =','/* 发起端') + section(html,'const effLab =','/* 一行设置') + section(html,'function mchip(', 'const stamp =');
test('v4.10.5 Antigravity switch is local to its engine and defaults on in all languages', () => {
  const p = panel();
  Object.assign(p.ctx,{esc:String, mname:String, av:()=>'', engOf:()=>''});
  p.run(modelSource + section(html,'const shRow =','function palState('));
  for (const [lang,label] of [['zh','需要时自动打开 Antigravity'],['en','Open Antigravity automatically when needed'],['ko','필요할 때 Antigravity 자동 실행']]){
    p.run("window.I18N.set('"+lang+"')");
    const row = p.run("engineRow('antigravity',{current:{},options:{}})");
    assert.ok(row.includes('aria-label="'+label+'"'));
    assert.match(row,/role="switch"[^>]*aria-checked="true"/);
  }
  assert.match(p.run("engineRow('antigravity',{current:{antigravity:{auto_start:false}},options:{}})"),/aria-checked="false"/);
  assert.doesNotMatch(p.run("engineRow('codex',{current:{},options:{}})"),/role="switch"/);
});
test('v4.10.5 starting overrides a stale offline sample without changing other jobs or the debate phase', () => {
  const p = activityPanel();
  Object.assign(p.ctx,{memberIds:()=>['codex','claude','antigravity'], T:()=>null, ago:()=>'', resetIn:()=>'', trProg:s=>s});
  p.run(section(html,'const CL_ERR =','const OLD_TAG'));
  p.run(`D={antigravity:{running:false,starting:true},quota_view:{}};
    M.running=[{kind:'ask',state:'running',id:'a',engines:['antigravity'],ag_starting:true},
      {kind:'debate',state:'running',id:'b',engines:['claude','codex'],moderator_engine:'antigravity',moderator_note:'fallback',progress_detail:{stage:'summary'},ag_starting:true},
      {kind:'ask',state:'running',id:'c',engines:['claude']}]`);
  for (const [lang,short,full] of [['zh','正在启动','正在启动 Antigravity'],['en','Starting','Starting Antigravity'],['ko','시작 중','Antigravity 시작 중']]){
    p.run("window.I18N.set('"+lang+"')");
    assert.equal(p.run('stageStates().antigravity.say'),short);
    assert.equal(p.run('quotaInfo().antigravity.main'),short);
    assert.equal(p.run('phaseOf(M.running[0])'),full);
    assert.equal(p.run('phaseOf(M.running[1])'),full);
    assert.equal(p.run('Live.stage(M.running[1]).stage'),'summary');
    assert.equal(p.run('phaseOf(M.running[2])'),p.run("tr('panel.st.answering')"));
  }
  // 旧版快照只有服务端的文本，没有可供切换语言的错误码。
  p.run("M.running=[]; delete D.quota_view; D.antigravity={running:false,start_error:'startup timed out'}");
  assert.equal(p.run('stageStates().antigravity.say'),'startup timed out');
  assert.equal(p.run('quotaInfo().antigravity.tip'),'startup timed out');
});
test('v4.10.5 a cached file snapshot cannot keep an expired startup visible', async () => {
  const p = panel(false);
  p.ctx.Date = class extends Date { static now(){return 99000;} };
  p.run(`loadScript = (_, cb) => {
    window.COUNCIL_DATA = {generated:'fixture', jobs:[{id:'a',ag_starting:true},{id:'b',progress:'answering'}],
      antigravity:{starting:true, start_until:100, running:false}};
    cb(false);
  }`);
  await p.run('pollData()');
  assert.ok(p.run('D.antigravity.starting && D.jobs[0].ag_starting'));
  p.ctx.Date.now = () => 101000;
  await p.run('pollData()');
  assert.ok(p.run('!D.antigravity.starting && !D.jobs[0].ag_starting'));
  assert.equal(p.run('D.jobs[1].progress'),'answering');
});
test('v4.10.5 studio waits at the desk while starting and reports a failed launch', () => {
  const direct = studioVM.director(), job = {...askS1('a','antigravity','user'), agStarting:true, progressText:'Starting Antigravity'};
  const state = {jobs:[job], engines:{antigravity:{st:'starting',say:'Starting'}}};
  const d = direct(state,101);
  assert.equal(d.plan.antigravity.act,'wait'); assert.equal(d.says.antigravity.text,'Starting');
  assert.equal(d.board.phase,job.progressText);
  const failed = direct({engines:{antigravity:{st:'startError',say:'not found'}}},102,d);
  assert.equal(failed.plan.antigravity.act,'error'); assert.equal(failed.plan.antigravity.tag,'not found');
});
test('v4.10.5 handoff waits through startup, shows progress and keeps the reported error', async () => {
  let finish, posted;
  const times = [], p = dialogPanel(async (_,o)=>{
    if (o.method!=='POST') return Response.json({ok:true,preview:false,targets:[{id:'antigravity',ok:true,needs_start:true,startup_timeout_seconds:240}]});
    posted = JSON.parse(o.body);
    return new Promise(resolve=>{ finish = () => resolve(Response.json({ok:false,error:'could not start'},{status:400})); });
  });
  p.ctx.setTimeout = (_,ms)=>times.push(ms);
  p.ctx.SEL = {type:'rec',key:'r'};
  await p.ctx.handoffSelected(); await tick(); p.choose('antigravity','.ho-tg');
  const open = p.el('#handoffOpen'), sent = open.click({preventDefault(){}});
  for(let n=0; n<20 && !finish; n++) await new Promise(r=>setTimeout(r,1));
  assert.equal(posted.target,'antigravity');
  assert.ok(times.at(-1)>=330000); assert.equal(times[0],12000);
  assert.equal(open.textContent,'panel.st.starting');
  finish(); await sent; await tick();
  assert.equal(p.el('#handoffNote').textContent,'could not start');
});
test('v4.10.5-F reopening a cold handoff adopts its delayed receipt and sends only once', async () => {
  let start, finish;
  const posted = new Promise(resolve=>{ start=resolve; }), posts = [];
  const p = dialogPanel(async (_,o)=>{
    if (o.method!=='POST') return Response.json({preview:false,targets:[{id:'antigravity',ok:true,needs_start:true}]});
    posts.push(JSON.parse(o.body));
    if (posts.length===1) return new Promise(resolve=>{ finish=resolve; start(); });
    return Response.json({ok:true,how:'sent'});
  });
  p.ctx.SEL = {type:'rec',key:'r'};
  const open = async () => { await p.ctx.handoffSelected(); await tick(); };
  const send = () => p.el('#handoffOpen').click({preventDefault(){}});
  await open(); p.choose('antigravity','.ho-tg');
  const draft = p.el('#handoffDraft'); draft.value='edited'; draft.oninput();
  send(); await posted; p.close(); await open();
  const locked = p.el('#handoffDraft').readOnly;
  assert.equal(p.el('#handoffDraft').value,'edited');
  finish(Response.json({ok:true,how:'sent'})); await tick();
  if (!p.el('#modal').hidden) { send(); await new Promise(r=>setTimeout(r,10)); }
  assert.equal(posts.length,1);
  assert.equal(locked,true);
  assert.equal(p.el('#modal').hidden,true);
  assert.equal(p.run('handoffDrafts.size'),0);
});
test('F2 receipt during delayed handoff load either closes or restores the rejected draft',async()=>{
  for (const ok of [true,false]){
    let start, finish, load;
    const posted=new Promise(resolve=>{start=resolve;}), posts=[];
    const p=dialogPanel(async (_,o)=>{
      if(o.method!=='POST') return Response.json({preview:false,targets:[{id:'antigravity',ok:true}]});
      posts.push(JSON.parse(o.body)); start(); return new Promise(resolve=>{finish=resolve;});
    });
    p.ctx.SEL={type:'rec',key:'r'};
    await p.ctx.handoffSelected(); await tick(); p.choose('antigravity','.ho-tg');
    const d=p.el('#handoffDraft'); d.value='private';d.oninput();
    p.el('#handoffOpen').click({preventDefault(){}}); await posted; p.close();
    const views=p.ctx.window.COUNCIL_VIEW, record=views.r;delete views.r;
    p.ctx.loadEntry=(_path,_store,_id,cb)=>{load=()=>{views.r=record; cb();};};
    const opening=p.ctx.handoffSelected();
    finish(ok?Response.json({ok:true,how:'sent'}):Response.json({ok:false,error:'denied D:/draft.md',draft_path:'D:/draft.md'},{status:400}));
    await tick(); load(); await opening; await tick();
    assert.equal(p.el('#modal').hidden,ok);
    if(!ok){
      assert.equal(p.el('#handoffDraft').value,'private');
      assert.match(p.el('#handoffNote').textContent,/draft.md/);
      assert.equal(p.el('#handoffDraft').readOnly,false);
    }
    assert.equal(posts.length,1);
  }
});
for (const delayed of [false,true]) test(delayed ? 'F3 index before panel data cannot bypass a pending handoff ID'
  : 'F2 reloading a submitted handoff checks its saved ID and preserves the exact draft',async()=>{
  const data=new Map(), sessionStorage={getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)};
  let start, finish; const posted=new Promise(r=>{start=r;}), posts=[], checks=[];
  const fresh=()=>{
    const p=dialogPanel(async (url,o)=>{
      if(url.startsWith('/api/request?')){
        checks.push(url);return Response.json({request_id:posts[0].request_id,state:'pending'});
      }
      if(o.method!=='POST')return Response.json({preview:false,targets:[{id:'antigravity',ok:true}]});
      posts.push(JSON.parse(o.body));start();return new Promise(resolve=>{finish=resolve;});
    });
    Object.assign(p.ctx,{sessionStorage,SEL:{type:'rec',key:'r'}});
    return p;
  };
  const a=fresh();
  await a.ctx.handoffSelected();await tick();a.choose('antigravity','.ho-tg');
  const draft=a.el('#handoffDraft');draft.value='kept on refresh';draft.oninput();
  a.el('#handoffOpen').click({preventDefault(){}});await posted;
  const b=fresh();b.ctx.window.COUNCIL_VIEW.r.answer='changed history';
  if (delayed){
    b.run(section(html,'function handoffButton(', 'function againButton('));
    const ready=b.ctx.D;
    try {
      for (b.ctx.D of [null,{}]){
        await b.ctx.handoffSelected();await tick();
        assert.equal(b.run('!!activeDialog'),false,'no handoff dialog until home is known');
        assert.doesNotMatch(b.ctx.handoffButton(),/data-act="handoff"/);
      }
    } catch (err){ finish(Response.json({ok:true,how:'sent'}));throw err; }
    b.ctx.D=ready;
    assert.match(b.ctx.handoffButton(),/data-act="handoff"/);
  }
  await b.ctx.handoffSelected();await tick();
  await until(()=>checks.length);
  assert.deepEqual(checks,['/api/request?id='+posts[0].request_id]);
  assert.equal(b.el('#handoffDraft').value,'kept on refresh');assert.equal(b.el('#handoffDraft').readOnly,true);
  assert.equal(posts.length,1);finish(Response.json({ok:true,how:'sent'}));await tick();
});
test('F2 adopted failure reloads the target timeout before a fresh retry',async()=>{
  let start,finish,seconds=90;
  const posted=new Promise(r=>{start=r;}),posts=[],waits=[];
  const p=dialogPanel(async (_,o)=>{
    if(o.method!=='POST') return Response.json({preview:false,targets:[{id:'antigravity',ok:true,startup_timeout_seconds:seconds}]});
    posts.push(JSON.parse(o.body));waits.push(timeout);start();
    if(posts.length===1)return new Promise(r=>{finish=r;});
    return Response.json({ok:true,how:'sent'});
  });
  let timeout;
  p.ctx.setTimeout=(_,ms)=>{timeout=ms;};p.ctx.SEL={type:'rec',key:'r'};
  const open=async()=>{await p.ctx.handoffSelected();await tick();};
  const send=()=>p.el('#handoffOpen').click({preventDefault(){}});
  await open();p.choose('antigravity','.ho-tg');send();await posted;
  p.close();await open();seconds=0;finish(Response.json({ok:false,error:'failed'},{status:400}));
  await tick();await tick();send();await until(()=>posts.length>=2);
  assert.deepEqual(waits,[200000,12000]);assert.notEqual(posts[0].request_id,posts[1].request_id);
});
test('F2 a handoff cannot be dispatched before the draft and ID are saved',async()=>{
  let posts=0;
  const p=dialogPanel(async (_,o)=>{
    if(o.method!=='POST')return Response.json({preview:false,targets:[{id:'antigravity',ok:true}]});
    posts++;return Response.json({ok:true,how:'sent'});
  });
  p.ctx.sessionStorage={getItem:()=>null,setItem(){throw Error('quota');}};
  p.ctx.SEL={type:'rec',key:'r'};await p.ctx.handoffSelected();await tick();p.choose('antigravity','.ho-tg');
  const draft=p.el('#handoffDraft');draft.value='my draft';draft.oninput();
  p.el('#handoffOpen').click({preventDefault(){}});await new Promise(r=>setTimeout(r,10));
  assert.equal(posts,0);assert.equal(draft.value,'my draft');assert.equal(draft.readOnly,false);
  assert.equal(p.el('#modal').hidden,false);assert.ok(p.el('#handoffNote').textContent);
});
test('F2 an opened-only handoff can retry with a new ID after manual start',async()=>{
  const posts=[],p=dialogPanel(async (_,o)=>{
    if(o.method!=='POST')return Response.json({preview:false,targets:[{id:'antigravity',ok:true,startup_timeout_seconds:0}]});
    posts.push(JSON.parse(o.body));return Response.json({ok:true,how:posts.length===1?'opened':'sent'});
  });
  p.ctx.SEL={type:'rec',key:'r'};await p.ctx.handoffSelected();await tick();p.choose('antigravity','.ho-tg');
  for(let i=1;i<=2;i++){
    p.el('#handoffOpen').click({preventDefault(){}});
    await until(()=>posts.length>=i);
    await tick();
  }
  assert.equal(posts.length,2);assert.notEqual(posts[0].request_id,posts[1].request_id);
});
test('F2 offline repeat leaves explicit effort untouched until the user interacts',async()=>{
  const writes=[],p=dialogPanel(async (_,o)=>{
    if(o.method==='POST'){writes.push(JSON.parse(o.body));return Response.json({ok:true,id:'job'});}
    return Response.json({ok:true,target:'antigravity',web:false,files:[],dirs:[],missing:[],
      models:[{id:'family',efforts:['medium']}],model:'family',effort:'high'});
  });
  p.run(modelSource);p.ctx.selDialog('again','antigravity',{ref:'r',q:'ask'});await tick();
  const fields=p.el('#againModels');
  assert.match(fields.innerHTML,/<option value="high" selected>panel.eff.high · high<\/option>/);
  await p.submit();
  assert.equal('effort' in writes[0],false);assert.equal('model' in writes[0],false);
});
test('F2 localize only the failed seat in the failed transcript round',()=>{
  const p=panel();
  Object.assign(p.ctx,{sepPill:()=>'',trRound:String,engOf:String,aiMsg:({text})=>text});
  p.run(section(html,'const CL_ERR =','function quotaSampleTime(')+section(html,'function renderTranscript(', '/* ---------- 设置 ----------'));
  p.ctx.transcript='## 第 0 轮 · 开场\n### 甲（Antigravity）\n⚠ old\n## 第 1 轮 · 质询\n### 甲（Antigravity）\n⚠ old\n';
  p.ctx.errors=[{round:1,seat:'甲',error:'old',start_error_code:'exit',start_error_value:17}];
  const text=p.run("window.I18N.set('ko');renderTranscript(transcript,errors)");
  assert.match(text,/종료 코드 17/);assert.equal(text.match(/old/g).length,1);
});
test('F2 debate startup failures localize each seat and keep other errors',()=>{
  const p=panel();Object.assign(p.ctx,{engOf:()=>'',mname:String});
  p.run(section(html,'const CL_ERR =','function quotaSampleTime('));
  p.ctx.row={seat_errors:[{seat:'甲',label:'Antigravity',start_error_code:'timeout',start_error_value:29,error:'old'},
    {seat:'乙',label:'mock',error:'busy'}]};
  for(const [lang,words] of [['en','29s'],['ko','29초'],['zh','29 秒']]){
    const message=p.run("window.I18N.set('"+lang+"');startupErrorText(row)");
    assert.ok(message?.includes(words));assert.match(message,/busy/);assert.doesNotMatch(message,/old/);
  }
});
test('v4.10.5-F disabling auto-start restores the 12s slow handoff timeout', async () => {
  let start, timer, ms, request_id;
  const posted = new Promise(resolve=>{start=resolve;});
  const p = dialogPanel(async (url,o)=>{
    if (url.startsWith('/api/request?')) return Response.json({state:'done',request_id,result:{ok:true,how:'sent'}});
    if (o.method!=='POST') return Response.json({preview:false,targets:[{id:'antigravity',ok:true,startup_timeout_seconds:0}]});
    request_id = JSON.parse(o.body).request_id;
    return new Promise((_,reject)=>{ o.signal.onabort=()=>reject(Error('aborted')); start(); });
  });
  p.ctx.setTimeout = (fn,timeout)=>{timer=fn;ms=timeout;};
  p.ctx.SEL = {type:'rec',key:'r'};
  await p.ctx.handoffSelected(); await tick(); p.choose('antigravity','.ho-tg');
  p.el('#handoffOpen').click({preventDefault(){}}); await posted;
  const wait = ms;
  timer(); await tick();
  assert.equal(wait,12000);
  assert.equal(p.el('#modal').hidden,true);
});
test('v4.10.5-F startup errors follow panel and phone language, including exit zero', () => {
  const p = activityPanel();
  Object.assign(p.ctx,{memberIds:()=>['antigravity'], T:()=>null, ago:()=>'', resetIn:()=>''});
  p.run(section(html,'const CL_ERR =','const OLD_TAG'));
  for (const [code,value,...phrases] of [
    ['missing',null,'找不到','not found','찾을 수 없'],
    ['denied',null,'运行权限','permissions','실행 권한'],
    ['exit',0,'退出码 0','exit code 0','종료 코드 0'],
    ['timeout',90,'90 秒','90s','90초'],
    ['offline',null,'已断开','disconnected','연결이 끊겼'],
    ['cli',null,'命令行组件','command-line component','명령줄 구성 요소']
  ]){
    p.ctx.sample = {running:false,start_error:'old text',start_error_code:code,start_error_value:value};
    p.run('D={antigravity:sample}');
    for (const [i,lang] of ['zh','en','ko'].entries()){
      p.run("window.I18N.set('"+lang+"')");
      const shown = p.run('stageStates().antigravity.say');
      assert.ok(shown.includes(phrases[i]),lang+' '+code+' '+shown);
      assert.equal(p.run('quotaInfo().antigravity.tip'),shown);
    }
  }
});
test('v4.10.5-F failed record details and excerpts use the current language without mutating snapshots',()=>{
  const p=panel();
  Object.assign(p.ctx,{isRun:()=>false,pkOf:()=>'',appOf:()=>'',unknownOrigin:()=>true,cleanTitle:String,assignColors(){},W_PAL:[]});
  p.run(section(html,'function build()', 'function renderAll()') + section(html,'const CL_ERR =', 'function quotaSampleTime('));
  p.run("X={records:[{id:'a',state:'error',error:'old',excerpt:'出错：old',start_error_code:'exit',start_error_value:7}]}; D={jobs:[]}");
  for (const [lang,words] of [['en','exit code 7'],['ko','종료 코드 7'],['zh','退出码 7']]){
    p.run("window.I18N.set('"+lang+"');build()");
    const r=p.run("M.recs.get('a')");
    assert.ok(r.error.includes(words),r.error);
    assert.ok(r.excerpt.includes(words),r.excerpt);
  }
  assert.equal(p.run("X.records[0].error"),'old');
  p.run("D.jobs=[{id:'a',state:'error',error:'other'}];build()");
  assert.equal(p.run("M.recs.get('a').error"),'other');
  assert.ok(!p.run("M.recs.get('a').start_error_code"));
});
test('v4.10.5-F a rejected handoff localizes both direct and recovered errors and keeps its draft path',async()=>{
  for (const lost of [false,true]){
    let request_id;
    const result={ok:false,error:'old text',start_error_code:'cli',draft_path:'D:/mock/인계.md'};
    const p=dialogPanel(async (url,o)=>{
      if (url.startsWith('/api/request?')) return Response.json({request_id,state:'error',status:400,result});
      if (o.method!=='POST') return Response.json({preview:false,targets:[{id:'antigravity',ok:true}]});
      request_id=JSON.parse(o.body).request_id;
      if (lost) throw Error('offline');
      return Response.json(result,{status:400});
    });
    p.ctx.document.documentElement = {};
    p.run(i18nCore); p.run(i18nPanel);
    p.run("tr=(k,v)=>window.I18N.t(k,v); window.I18N.set('ko')");
    p.ctx.SEL={type:'rec',key:'r'};
    await p.ctx.handoffSelected(); await tick(); p.choose('antigravity','.ho-tg');
    p.el('#handoffOpen').click({preventDefault(){}});
    for (let i=0; i<50 && !p.el('#handoffNote').textContent; i++) await new Promise(r=>setTimeout(r,1));
    const note=p.el('#handoffNote').textContent;
    assert.match(note,/명령줄 구성 요소/); assert.ok(note.includes(result.draft_path));
    p.run("window.I18N.set('en');activeDialog.onLang()");
    assert.match(p.el('#handoffNote').textContent,/command-line component/);
    assert.ok(p.el('#handoffNote').textContent.includes(result.draft_path));
    assert.equal(p.el('#handoffDraft').readOnly,false);
    assert.equal(p.el('#handoffOpen')['aria-disabled'],'false');
  }
});
test('F2 X2-04 repeat and settings reset unsupported efforts in the same request',async()=>{
  const writes=[],p=dialogPanel(async (_,o)=>{
    if (o.method==='POST'){writes.push(JSON.parse(o.body)); return Response.json({ok:true,id:'job'});}
    return Response.json({ok:true,target:'codex',web:false,files:[],dirs:[],missing:[],models:modelRows,model:'new',effort:'persistent'});
  });
  p.run(modelSource);
  p.ctx.selDialog('again','codex',{ref:'r',q:'ask'}); await tick();
  const fields=p.el('#againModels'); fields.onchange({target:{dataset:{key:'model'},value:'old'}});
  assert.doesNotMatch(fields.innerHTML,/persistent/); await p.submit();
  assert.equal(writes[0].model,'old');assert.equal(writes[0].effort,'auto');
  assert.equal(p.run("effortChoices("+JSON.stringify(modelRows)+",'auto','persistent').some(r=>r.id==='persistent')"),false);
  for (const prefix of ['','strong_']){
    const s={dataset:{sec:'codex',key:prefix+'model'},value:'old',nextElementSibling:{value:'persistent',dataset:{key:prefix+'effort'}}};
    Object.assign(p.ctx,{$$:()=>[s], o:{options:{codex:modelRows}},saveSet:(sec,v)=>writes.push({...v})});
    p.run(section(html,"$$('#sBody select.selbox')","$('#toolsRefresh').onclick"));
    s.onchange(); assert.deepEqual(writes.at(-1),{[prefix+'model']:'old',[prefix+'effort']:'auto'});
    const level=s.nextElementSibling;level.value='high';level.dataset.sec='codex';level.previousElementSibling=s;
    p.ctx.$$=()=>[level];p.run(section(html,"$$('#sBody select.selbox')","$('#toolsRefresh').onclick"));
    level.onchange();assert.deepEqual(writes.at(-1),{[prefix+'model']:'old',[prefix+'effort']:'high'});
  }
});
test('F2 X2-24 persistent and automatic efforts use the panel language',()=>{
  const p=panel();Object.assign(p.ctx,{engOf:()=>'',esc:String});p.run(modelSource);
  for (const [lang,label,high] of [['zh','持续执行','高'],['en','Persistent','High'],['ko','지속 실행','높음']]){
    p.run("window.I18N.set('"+lang+"')");
    assert.equal(p.run("effName('persistent')"),label);assert.equal(p.run("effName('future')"),'future');
    assert.ok(p.run("mchip('x',false,'',{auto:{effort:'high'}})").includes(' · '+high+'<'));
    assert.doesNotMatch(p.run("tr('panel.set.effNote')"),/gpt-6-astra/);
  }
});
test('F2 C2-6 Claude Desktop chat is localized at the common app label',()=>{
  const p=panel(); p.ctx.engOf=()=>null;p.run(section(html,'const APP =','const appIcon'));
  for(const [lang,label] of [['zh','Claude 桌面端（聊天）'],['en','Claude Desktop (Chat)'],['ko','Claude 데스크톱(채팅)']]){
    p.run("window.I18N.set('"+lang+"')");
    const info=p.run("appInfo('Claude 桌面端（聊天）')");assert.equal(info.label,label);assert.equal(info.eng,'claude');
  }
});
test('F2 X2-10 the active moderator uses the moderator model',()=>{
  const r={id:'a',labels:['seat'],moderator_engine:'claude',moderator:'host'};
  const state={el:'a',st:'mod',jobs:[r]};
  const ctx=vm.createContext({studioStates:{claude:state},isEng:()=>true,engId:String,mdlText:String,parseLabel:()=>({e:'claude'})});
  vm.runInContext(section(html,'function liveModel(','/* 没看过的结果'),ctx);
  assert.equal(ctx.liveModel('claude').text,'host'); state.st='speak';assert.equal(ctx.liveModel('claude').text,'seat');
});
test('F2 X2-25 connection tips match polling and unchanged status is silent',()=>{
  for(const [http,remote,sec] of [[true,true,3],[true,false,2],[false,false,2]]){
    const p=panel(http);p.ctx.REMOTE=remote;let writes=0;
    Object.defineProperty(p.live,'innerHTML',{set(){writes++;}});
    p.run('D={}; lastOk=producerChecked=Date.now()');
    for(const lang of ['zh','en','ko']){
      p.run("window.I18N.set('"+lang+"');setLive()");const before=writes;
      p.run('setLive();setLive()');assert.equal(writes,before);
      assert.ok(p.live.title.includes(String(sec)),p.live.title);
    }
    assert.equal(writes,3);
  }
  assert.match(html,/REMOTE \? 3000 : 2000/);
});
function filterPanel(){
  const button={dataset:{},addEventListener(k,f){this[k]=f;}},it={recs:[{id:'r'}]},proj={key:'p',items:[it]};
  const ctx=vm.createContext({ss:{get:(_,d)=>d,set(){}},KEEP:new Set(['r']),X:null,D:{},indexFailed:false,PHONE:{matches:true},
    M:{running:[],plist:[proj],soloTopics:[]},itemUnread:()=>false,matchQ:()=>true,hasIssue:()=>false,projOf:()=>proj,
    tr:String,nfmt:String,esc:String,$:()=>button,renderNav(){},proj,it});
  const run=s=>vm.runInContext(s,ctx);
  run(section(html,'const NAV_FILTERS =','/* 搜索看这一项') + section(html,'const unreadRow =', "$('#nfil').addEventListener") +
    section(html,"$('#navlist').addEventListener('click'", "for (const ev of ['wheel'"));
  return {run,ctx,button};
}
test('F2 X2-05 kept rows are visible but not counted after the last read',()=>{
  const {run,button}=filterPanel();run("X={}; FILT='unread';renderFilter()");
  assert.equal(run('unreadRow(it,proj)'),false);assert.equal(run('itemPass(it,proj)'),true);
  assert.match(button.innerHTML,/nf-unread" aria-pressed="true">[^<]+<em>0/);
});
test('F2 X2-17 saved filters wait for the index before deciding there are no matches',()=>{
  const {run}=filterPanel();assert.equal(run("FILT='kept';renderFilter();FILT"),'kept');
  assert.equal(run('X={};it.kept=true;renderFilter();FILT'),'kept');
  assert.equal(run('it.kept=false;renderFilter();FILT'),'all');
});
test('F23b 4 empty saved filters recover even if the index never loads',()=>{
  for(const filter of ['run','issue','kept','unread']){
    const {run,button,ctx}=filterPanel();
    ctx.KEEP.clear();ctx.filter=filter;
    const depends=filter==='kept'||filter==='unread';
    assert.equal(run('FILT=filter;renderFilter();FILT'),depends?filter:'all',filter);
    if(depends){
      assert.equal(button.hidden,false);
      assert.match(button.innerHTML,/data-f="all"/);
      assert.ok(button.innerHTML.includes('data-f="'+filter+'"'));
    }
    assert.equal(run('indexFailed=true;renderFilter();FILT'),'all',filter);
    assert.equal(button.hidden,true);
    if(!depends){
      assert.equal(run('X={};D=null;FILT=filter;renderFilter();FILT'),'all',filter);
      run('D={};X=null');
    }
    ctx.M.running.push({});
    if(filter!=='run'){
      assert.equal(run('FILT=filter;renderFilter();FILT'),'all',filter);
      assert.match(button.innerHTML,/data-f="all"[^>]*aria-pressed="true"/);
    }
  }
});
test('F23b 4 first index failure triggers a render without a new data snapshot',async()=>{
  const p=panel();let frames=0;
  p.ctx.scheduleRender=()=>frames++;
  p.run('D={jobs:[]}');
  for(let i=0;i<2;i++){
    p.replies.push(reply('broken','broken',0,503));await p.run('pollIndex()');
    assert.equal(p.run('indexFailed'),true);assert.equal(frames,1);
  }
});
test('F2 X2-18 phone project toggles follow rendered state and filtered defaults',()=>{
  const {run,button}=filterPanel();
  const click=open=>button.click({target:{closest:()=>({dataset:{act:'proj',pk:'p'},getAttribute:()=>String(open)})}});
  for (const query of ["Q='x'","Q='';FILT='kept'","FILT='all';M.plist.unshift({})"]){
    run(query); assert.ok(run('isOpen(proj,0)'));click(true);assert.equal(run('isOpen(proj,0)'),false);
    click(false);assert.equal(run('isOpen(proj,0)'),true);
  }
});
test('F2 phone sheets keep the covered rail out of keyboard navigation',()=>{
  const rail={},pane={classList:{toggle(){}}},ctx=vm.createContext({history:{},SEL:{type:'rec'},PHONE:{matches:true},document:{body:pane},$:s=>s==='.rail'?rail:pane});
  vm.runInContext(section(html,'function syncPaneVisibility()', 'function goHome()'),ctx);
  ctx.syncPaneVisibility(); assert.equal(rail.inert,true);
  ctx.PHONE.matches=false;ctx.syncPaneVisibility();assert.equal(rail.inert,false);
  ctx.PHONE.matches=true;ctx.SEL={type:'home'};ctx.syncPaneVisibility();assert.equal(rail.inert,false);
});
test('F2 X2-12 phone theme menu opens below its trigger with visible focus and bounded height',()=>{
  const mobile=section(html,'@media (max-width:760px){\r\n  .app{','  .brandrow{');
  assert.match(mobile,/\.theme-picker \.pmenu\{[^}]*top:calc\(100% \+ 6px\);bottom:auto;[^}]*max-height:[^}]*overflow:auto/);
  assert.match(html,/\.pmenu>button:focus-visible\{outline:2px solid var\(--focus\);outline-offset:-2px/);
});
test('F2 X2-23 short rails scroll as a whole with room for search, filter and list',()=>{
  const short=section(liveUI,'@media (max-height:860px) and (min-width:761px){','@media (prefers-reduced-motion');
  assert.match(short,/\.rail-mid\{overflow:auto\b/);   // 只滚中间：品牌、五个导航按钮和页脚不动
  const height=Number(short.match(/\.nav\{[^}]*min-height:(\d+)px/)?.[1]);assert.ok(height>=96+160);
});
test('F23b 3 scrollable rail keeps both focus edges outside the original content width',()=>{
  const rule=section(liveUI,'@media (max-height:860px) and (min-width:761px){','@media (prefers-reduced-motion').match(/\.rail-mid\{([^}]+)\}/)[1];
  const pad=Number(rule.match(/padding:0 (\d+)px/)?.[1]), margin=Number(rule.match(/margin:0 (-?\d+)px/)?.[1]);
  const [,width,offset]=html.match(/:focus-visible\{outline:(\d+)px solid var\(--focus\);outline-offset:(\d+)px/);
  assert.ok(pad>=Number(width)+Number(offset),rule);
  assert.equal(pad+margin,0);
});
test('F2 read-only preview still asks, and only a refusal shows the read-only note without retry',async()=>{
  const p=panel(),calls=[],nodes={};p.ctx.document.documentElement.dataset={councilPreview:'readonly'};
  Object.assign(p.ctx,{citySaving:false,showSet(){},setOpen:()=>true,bindLocalSettings(){},settingsPosition:()=>()=>{},localSettingsHTML:()=>'',aboutHTML:()=>'',widgetSettingsHTML:()=>'',serverSettingsHTML:()=>'',esc:String,
    $:s=>nodes[s]||={classList:{contains:()=>true},querySelector:()=>({})},$$:()=>[],saveCity(){},syncCityForm(){},loadTools(){},renderRemote(){},
    api:async path=>{calls.push(path);if(path!=='/api/options')throw Object.assign(new Error('denied'),{status:403});return {current:{panel:{}},options:{}};}});
  p.run(section(html,'let OPT =','/* 设置里的选择')+section(html,'async function loadStorage(','let cityDraft =')+
    section(html,'function renderSettings(o)','/* 语言、外观'));
  await p.run('openSettings()');await new Promise(r=>setTimeout(r,0));
  assert.ok(calls.includes('/api/storage')&&calls.includes('/api/remote'));      // 照样去请求：测试和改过路由的环境里这些接口能用
  assert.match(JSON.stringify(nodes),/只读/);assert.doesNotMatch(JSON.stringify(nodes),/retryStorage/);
});

test('F2 X2-20 unrelated refresh reuses 300 formatted turns but relevant changes invalidate them',()=>{
  const records=Array.from({length:300},(_,i)=>({id:'r'+i,state:'done',title:'Q'+i,finished:new Date(Date.UTC(2026,11,3,12)+i*60000).toISOString().slice(0,19).replace('T',' ')}));
  const turns=records.map(r=>({id:r.id,at:r.finished,from:'Codex',to:'Claude'}));
  const answer='A **formatted** paragraph with a detail and some notes.\n\n'.repeat(39);
  const v={md:turns.map((x,i)=>'## '+x.at+' · Codex → Claude\n\nQ'+i+'\n\n### 回复\n\n'+answer+i).join('\n\n'),turns};
  const ctx=vm.createContext({window:{},recs:records,v,M:{},runs:[],OPEN:{},SEL:{},tk:'topic',isStale:()=>false,lang:'zh',
    LANG:()=>ctx.lang,sourceOffset:'+09:00',T:s=>s?new Date(s):null,dayLabel:String,hm:String,sepPill:String,engOf:x=>x,
    tr:x=>x,langAttr:()=>'',againButton:()=>'',appInfo:()=>({label:'app'}),MEM:null,SVG:{},mdlText:String,parseLabel:()=>({}),
    isEng:()=>false,ecss:String,esoft:String,mname:String});
  vm.runInContext(section(html,'const esc =','const T =')+section(html,'const EV_CLS','function renderTranscript(')+
    section(html,'function hashStr(','let WMAP')+section(html,'const RAW =','const typingMsg =')+
    section(html,'function parseTopicSections(', 'function handoffProjectDir(')+section(html,'function topicTurns(', '/* 单条记录：辩论')+
    'function render(){'+section(html,'const rsig = recs.map','    const missingUnread')+
    'turns.hash ??= hashStr(turns.html);return turns;};return draw(v);}',ctx);
  const first=ctx.render(), times=[];let next;
  assert.equal(first.ids.size,300);
  for(let i=0;i<5;i++){
    ctx.M={};ctx.recs=records.map(r=>({...r}));
    const start=performance.now();next=ctx.render();times.push((performance.now()-start).toFixed(2));
  }
  if(process.env.PANEL_BENCH) console.log('300 rounds',v.md.length,first.html.length,times);
  assert.equal(next===first,true);
  ctx.v={...v,turns:turns.slice()};assert.equal(ctx.render()===first,true);
  const original=ctx.topicTurns;let calls=0;
  ctx.topicTurns=()=>({html:String(++calls)});
  for(const update of [()=>ctx.SEL.focus='r3',()=>ctx.lang='ko',()=>ctx.recs[0].result_version='v2',()=>ctx.recs[0].state='interrupted',
    ()=>ctx.v={...v,md:v.md+'!'},()=>ctx.window.COUNCIL_VIEW={r1:{answer:'edited'}}]){
    update();const cur=ctx.render();assert.notEqual(cur===next,true);next=cur;
  }
  ctx.topicTurns=original;
});
test('F23b 7 cached topic day separators advance at local midnight',()=>{
  let now=new Date(2026,11,15,23,59);
  const ctx=vm.createContext({window:{},recs:[],runs:[],OPEN:{},SEL:{},v:{md:'body'},LANG:()=> 'zh',sourceOffset:0,tr:k=>k,
    Date:class extends Date{constructor(...args){super(...(args.length?args:[now]));}}});
  vm.runInContext(section(html,'function dayLabel(', 'const short =')+
    'function topicTurns(){return {html:dayLabel(new Date(2026,11,15,12))};}'+
    'function render(){'+section(html,'const rsig = recs.map','    const missingUnread')+'return turns;};return draw(v);}',ctx);
  const first=ctx.render();assert.match(first.html,/panel\.t\.today/);assert.equal(ctx.render(),first);
  // 主数据和索引都没更新，下一轮轮询也要让已打开的话题换日期。
  Object.assign(ctx,{document:{hidden:false},M:null,REMOTE:false,pollData(){},performance:{now:()=>0},
    scheduleRender:()=>ctx.render()});
  ctx.SEL.type='topic';
  vm.runInContext(section(html,'let indexDue =','let firstData ='),ctx);
  now=new Date(2026,11,16,0,1);ctx.pollSnapshots();
  assert.match(ctx.OPEN.renderedTurns.turns.html,/panel\.t\.yesterday/);
});
test('F2 C2-10 redrawing the dialog restores the focused cleanup checkbox by key',()=>{
  for (const key of ['o','pk']){
    const p=dialogPanel(),box=p.el('#mBody');let redraw;
    const input={dataset:{[key]:'mock'},focus(){p.ctx.document.activeElement=this;}};
    const fresh={...input};box.contains=()=>true;box.querySelectorAll=()=>[fresh];
    p.ctx.dialog({body:'test',bind:(_,rerender)=>redraw=rerender});
    input.focus();redraw();assert.equal(p.ctx.document.activeElement===fresh,true);
  }
});
test('F2 C2-11 skipped record titles accept both colon and middle-dot reasons',()=>{
  const id='20261215-101010-问-test',ctx=vm.createContext({M:{recs:new Map([[id,{title:'name'}]])},short:String,cleanTitle:String,tr:String,trn:String,esc:String});
  vm.runInContext(section(html,'function pvHTML','const DEL_OPTS'),ctx);
  for (const sep of [' · ','：',':'])assert.match(ctx.pvHTML({skipped:[id+sep+'已标为保留 · 项目']},{}),/"name"：已标为保留 · 项目/);
});
const diffSource=fs.readFileSync(path.join(__dirname,'..','面板素材','视图','项目改动.js'),'utf8');
test('F23b 1 diff reload carries the question and target to exactly one new selection',async()=>{
  const posts=[], p=dialogPanel(async (_,o)=>{
    posts.push(JSON.parse(o.body));
    return posts.length===1?Response.json({ok:false,error:'changed'},{status:409}):Response.json({ok:true,id:'new'});
  });
  p.ctx.M.recs.get('r').engines=['codex'];
  const host={dataset:{ref:'r'}}, note=p.el('#selNote');
  note.replaceChildren=b=>{note.reload=b;};
  Object.assign(p.ctx,{host,action:{},choose:null,box:{remove(){}},trigger:p.el('trigger'),label:String,excerpt:q=>q.text,
    REMOTE:false,PHONE:{matches:false},load:h=>assert.equal(h,host)});
  p.run('function openDiff(quote){'+section(diffSource,'action.onclick =', '  }\r\n  async function reselect')+'action.onclick();}');
  const old={path:'a',staged:true,side:'old',start:10,end:11,text:'height = 75'};
  const revised={...old,staged:false,side:'new',start:16,end:17,text:'height = 95'};
  p.ctx.openDiff(old);p.choose('codex');
  const question=p.el('#selPrompt').value+'\n复核测量依据。';
  p.el('#selPrompt').value=question;
  await p.submit();await note.reload.onclick();p.ctx.openDiff(revised);
  assert.equal(p.el('#selPrompt').value,question);
  assert.equal(p.el('#selExcerpt').textContent,revised.text);
  await p.submit();
  assert.equal(posts[1].target,'codex');assert.equal(posts[1].prompt,question);assert.deepEqual(posts[1].quote,revised);
  for(const q of [old,revised,{...revised,path:'b'}]){
    p.ctx.openDiff(q);assert.equal(p.el('#selPrompt').value,'ask');p.close();
  }
});
test('F2 C2-12 mixed diff ranges select and highlight only new-side lines',()=>{
  const lines=[{t:' ',old:1,new:1,text:'before'},{t:'-',old:2,text:'old'},{t:'+',new:2,text:'new'},{t:' ',old:3,new:3,text:'after'}];
  const group={dataset:{hunk:0},closest:()=>({dataset:{file:0}}),children:lines.map((_,line)=>({dataset:{line},closest:()=>group,setAttribute(k,v){this[k]=v;}}))};
  const ctx=vm.createContext({group,box:{querySelectorAll:()=>[]},action:{},data:{files:[{path:'a',staged:true,hunks:[{lines}]}]}});
  assert.doesNotMatch(diffSource,/host\.draft/);
  const quote=vm.runInContext(section(diffSource,'let first, quote',"box.addEventListener('mousedown'")+'selectRange(group.children[3],group.children[0]);quote',ctx);
  assert.equal(quote?.text,'before\nnew\nafter');assert.equal(quote.side,'new');assert.deepEqual([quote.start,quote.end],[1,3]);
  assert.deepEqual(group.children.map(el=>el['aria-pressed']==='true'),[true,false,true,true]);assert.equal(ctx.action.hidden,false);
});
test('F2 C2-13 all 17 hover species use registered critter keys',()=>{
  const critters=studioVM.scene('小家伙.js');
  const names=vm.runInNewContext(section(critters,'const SPECIES_NAME =','\n};')+'\n};SPECIES_NAME');
  assert.equal(Object.keys(names).length,17);
  const head={children:[{style:{}},{},{}]};
  for(const [id,labels] of Object.entries(names))for(const lang of [0,1,2]){
    vm.runInNewContext(section(studioSource,'const head = tip.firstElementChild, sp =','tip.children[1].textContent'),{
      tip:{firstElementChild:head},Mem:{species:x=>x,name:x=>x},Pal:{agent:x=>x},id,tr:k=>k==='studio.critter.species.'+id?labels[lang]:k});
    assert.equal(head.children[2].textContent,labels[lang]);
  }
});
test('F2 C2-c waiting paper transfers expire even when an endpoint never arrived',async()=>{
  let ready=false;
  const THREE=await import(require('node:url').pathToFileURL(path.join(__dirname,'..','面板素材/vendor/three/three.core.min.js')));
  const p=await studioVM.paperTransfers({anchor:id=>ready||id==='claude'?new THREE.Vector3(id==='claude'?0:1,1,0):null});
  const data={D:{flow:[moveS1(1,'assign','claude','antigravity')]}};
  p.sync(data,{},100);p.frame(0,false);ready=true;p.sync(data,{},121);p.frame(21,false);
  assert.equal(p.debug().length,0);
});
test('F2 C2-d restoring WebGL invalidates the studio shadow map',()=>{
  const renderer={shadowMap:{}},canvas={addEventListener(k,f){this[k]=f;}};
  vm.runInNewContext(section(studioSource,'renderer.shadowMap.enabled =','renderer.setPixelRatio('),{renderer,canvas,THREE:{}});
  renderer.shadowMap={};canvas.webglcontextrestored?.();assert.equal(renderer.shadowMap.needsUpdate,true);
  assert.match(studioSource,/removeEventListener\('webglcontextrestored'/);
});

const d3 = require('../面板素材/vendor/d3/d3.min.js');
function dataPanel(){
  const members=new Map(['codex','claude'].map(id=>[id,{id}]));
  const ctx=vm.createContext({Mem:()=>members,d3, location:{protocol:'file:'}, Date:class extends Date{
    constructor(value){super(typeof value==='string' && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$/.test(value)?value+'Z':value);}
    getFullYear(){return this.getUTCFullYear();} getMonth(){return this.getUTCMonth();} getDate(){return this.getUTCDate();} getHours(){return this.getUTCHours();}
  }});
  vm.runInContext(section(html,'const T =','const ss =')+'(()=>{'+section(views,'const esc =','/** 按"看起来多宽"')+
    section(views,'let prepared;', 'function titleOf(')+'Object.assign(globalThis,{prep,dayKey,calendar:day=>typeof calendarDay==="function"?calendarDay(day):T(day+" 12:00:00")});})();',ctx);
  return ctx;
}
test('F2 X2-11 repeated debate engines keep every valid seat',()=>{
  const {prep}=dataPanel();
  for(const e of [['codex','codex'],['codex','claude','codex']]){
    const [r]=prep({records:[{i:'d',k:'debate',e:[...e,'unknown']}]});
    assert.equal(r.cls,'debate'); assert.equal(r.np,e.length);assert.equal(r.real.length,new Set(e).size);
  }
});
test('F2 X2-19 archive timestamps share the source offset while calendar keys stay local',()=>{
  const p=dataPanel(),stats={records:[{i:'r',t:'2026-12-15 00:30:00'}]};
  const [r]=p.prep(stats);assert.equal(+r.t,Date.parse('2026-12-14T15:30Z'));assert.equal(r.day,'2026-12-14');assert.equal(r.hour,15);
  assert.equal(p.dayKey(p.calendar('2026-12-15')),'2026-12-15');assert.equal(p.calendar('2026-12-15').getHours(),12);
  vm.runInContext("sourceOffset='-05:00'",p);assert.equal(+p.prep(stats)[0].t,Date.parse('2026-12-15T05:30Z'));
});
function svgFixture(){
  const root={querySelectorAll:()=>all.filter(x=>x.hasAttribute('data-gb') && x.parentNode),
    querySelector:()=>root.querySelectorAll().find(x=>x.getAttribute('tabindex')==='0')},all=[];
  class Element {
    constructor(tag){this.tag=tag;this.ownerSVGElement=root;this.ownerDocument=doc;this.attrs={};this.children=[];this.handlers={};all.push(this);}
    setAttribute(k,v){this.attrs[k]=String(v);}getAttribute(k){return this.attrs[k]??null;}hasAttribute(k){return k in this.attrs;}removeAttribute(k){delete this.attrs[k];}
    querySelectorAll(s){const [tag,c]=s.split('.');return this.children.filter(x=>x.tag===tag&&(!c||x.attrs.class.split(' ').includes(c)));}
    querySelector(s){return this.querySelectorAll(s)[0];}
    insertBefore(x){x.parentNode=this;this.children.push(x);return x;}appendChild(x){return this.insertBefore(x);}
    removeChild(x){this.children.splice(this.children.indexOf(x),1);x.parentNode=null;}
    addEventListener(k,f){this.handlers[k]=f;}removeEventListener(k){delete this.handlers[k];}
    compareDocumentPosition(){return 4;}
    focus(){doc.activeElement=this;this.handlers.focus?.call(this,{});}
    key(key){this.handlers.keydown.call(this,{key,preventDefault(){},stopPropagation(){}});}
  }
  const doc={createElementNS:(_,tag)=>new Element(tag)};
  return {doc,root,group:d3.select(new Element('g'))};
}
test('F2 X2-06 timeline error rings enter and exit on the same record',()=>{
  const {group}=svgFixture(),ctx=vm.createContext({gDots:group,dd:5,r2:x=>x,ERR_GAP:1,ERR_W:1,stat:String,colorOf:String,lastDD:-1,graphButton(){}});
  const paint=vm.runInContext('(items)=>{'+section(views,"const sel = gDots.selectAll('g.it')",'DOT = { px, py')+'}',ctx);
  for (const bad of [false,true,false]){
    paint([{r:{i:'one',bad}}]);const rings=group.selectAll('g').selectAll('circle.er');
    assert.equal(rings.size(),Number(bad));if(bad)assert.ok(+rings.attr('r')>0);
  }
});
function flowRangePanel(){
  const ctx=vm.createContext({d3,rangeSaved:()=>0,rangeSave(){},matchMedia:()=>({matches:false}),draw(){},drawBrush(){},brushSync(){},
    opts:{},ALL:[],SP:{d0:new Date(2026,8,1),d1:new Date(2026,10,20)},span:x=>x,prep:x=>x,prepAll:x=>x,rangeSeg:x=>x,
    toolsCtl:(_,render,click)=>{ctx.range=render;ctx.click=r=>click({target:{closest:()=>({dataset:{r}})}});return {refresh(){}};}});
  vm.runInContext(section(views,'let sel = null;', '/* —— 数据 → 四层')+'globalThis.update=({'+
    section(views,'update(st) { ST = st; ALL = prepAll(ST); SP = span(ALL);','remodel()')+'}).update',ctx);
  return ctx;
}
test('F2 X2-21 flow presets roll forward, equal-length hand selections remain fixed',()=>{
  const ctx=flowRangePanel();
  const day=n=>new Date(2026,10,n), refresh=n=>ctx.update({d0:new Date(2026,8,1),d1:day(n)});
  for(const [k,n] of [['7',21],['30',22]]){
    ctx.click(k);refresh(n);assert.equal(ctx.range(),k);
    assert.equal(+vm.runInContext('sel[1]',ctx),+day(n));assert.equal(+vm.runInContext('sel[0]',ctx),+day(n-Number(k)));
  }
  ctx.setSel([day(15),day(22)]);refresh(23);assert.equal(ctx.range(),'custom');assert.equal(+vm.runInContext('sel[1]',ctx),+day(22));
});
test('F23b 6 brushing the entire timeline includes the next day as All',()=>{
  const ctx=flowRangePanel();
  ctx.setSel([new Date(+ctx.SP.d0),new Date(+ctx.SP.d1)]);
  assert.equal(ctx.range(),'all');
  const next={t:new Date(+ctx.SP.d1)};
  ctx.span=()=>({d0:ctx.SP.d0,d1:d3.timeDay.offset(next.t,1)});
  ctx.update([next]);
  assert.equal(vm.runInContext('filtered()[0]',ctx),next);
  ctx.SP.d0=next.t;
  ctx.click('7');assert.equal(ctx.range(),'7');
});
test('F2 X2-09 flow pins refresh links, nodes, highlights and inspector by ID',()=>{
  const calls=[],marks=[],rows=[{i:'x'},{i:'y'}],node={key:'n',label:'Node',recs:rows},link={key:'l',a:node,b:node,recs:rows};
  const layer={selectAll:()=>({classed:(k,f)=>marks.push(typeof f==='function'?f({recs:[{i:'x'}]}):f)})};
  const ctx=vm.createContext({d3,svg:{classed(){}},gLinks:layer,gNodes:layer,gLabs:layer,kickParticles(){},hoverSet:null,
    labelOf:n=>n.label,opts:{inspect:(...args)=>calls.push(args)},t:String,tn:String,esc:String,num:String,fmtDur:String,
    inspBlock:(_,h)=>h,recRow:r=>'record-'+r.i,bigHTML:()=>'',legendHTML:()=>'',legendRows:()=>[],inspectDefault(){calls.push(['default']);}});
  vm.runInContext(section(views,'function applyFocus(recs)', 'function inspectDefault()'),ctx);
  ctx.applyFocus(rows);assert.deepEqual(marks,[true,true,true]);
  for(const item of [node,link]){
    ctx.pin={key:item.key,node:item===node?node:null,recs:[{i:'old'}]};
    ctx.refreshPin({stages:[[node]],links:[link]});
    assert.equal(ctx.pin.recs,rows);assert.match(calls.at(-1)[0],/record-y/);assert.doesNotMatch(calls.at(-1)[0],/record-old/);
    ctx.refreshPin({stages:[],links:[]});assert.equal(ctx.pin,null);assert.equal(calls.at(-1)[0],'default');
  }
  assert.match(views,/refreshPin\(m\);/);
});
test('F2 X2-22 C2-5 star click recomputes the hit after touch leave or stale hover',()=>{
  const opened=[],a={topic:{key:'topic'}},dot={r:{i:'now'},a,x:4,y:5};
  const svg={on:(k,f)=>{svg[k]=f;},node:()=>({}),classed(){}};
  const ctx=vm.createContext({svg,d3:{pointer:ev=>ev.pos},view:{invert:p=>p,k:1},Lay:{qt:{find:()=>dot}},rScreen:()=>4,clusterAt:()=>a,
    opts:{open:i=>opened.push(i),topic:i=>opened.push(i)},hoverD:{r:{i:'old'}},focusA:null,drawHi(){},setFocus(){},tip:{hide(){}}});
  vm.runInContext(section(views,'function drawHi()', 'function clusterTip(').replace(/function drawHi\(\) \{[\s\S]*?\n    \}/,'') ,ctx);
  svg.click({pos:[4,5]});svg.pointerleave();svg.click({pos:[4,5]});svg.click({pos:[60,55]});assert.deepEqual(opened,['now','now','topic']);
});
test('F2 X2-22 C2-9 star topics and records share one stable keyboard stop',()=>{
  const {group,root,doc}=svgFixture(),opened=[],a={key:'a',topic:{key:'t'},label:'name',vis:true,R:10,dots:[{r:{i:'r'}},{r:{i:'off'},off:true}]};
  const ctx=vm.createContext({W:{},Lay:{A:[a]},gDots:group,focusA:null,r2:x=>x,rW:()=>1,ringW:()=>1,colorOf:String,stat:String,
    ERR_W:1,titleOf:r=>r.i,t:String,opts:{topic:key=>opened.push(key),open:id=>opened.push(id)}});
  vm.runInContext(section(views, 'const roveButtons =','const emptyHTML')+section(views,'function buildDots()', 'function updateRadii()'),ctx);
  ctx.buildDots();assert.equal(root.querySelectorAll().length,2);const start=root.querySelector();start.key('Enter');start.key('ArrowRight');
  const next=doc.activeElement;next.key('Enter');assert.deepEqual(opened.sort(),['r','t']);
  ctx.buildDots();assert.equal(root.querySelector()===next,true);
  assert.equal(root.querySelectorAll().filter(x=>x.getAttribute('tabindex')==='0').length,1);
});
test('F2 C2-9 range, zoom and rhythm controls recover focus by key and charts have names',()=>{
  for(const field of ['r','z','id']){
    const doc={},button={dataset:{[field]:'x'},focus(){doc.activeElement=this;}},root={contains:()=>true,querySelectorAll:()=>[button],
      set innerHTML(x){doc.activeElement=null;}};
    doc.activeElement={dataset:{...button.dataset}};
    const ctx=vm.createContext({document:doc,root,W:{}});doc.getElementById=()=>null;root.isConnected=true;
    vm.runInContext(section(views,'/** 头部工具栏：','/** 检查器（右栏）')+'toolsCtl({tools:root},()=>"test",()=>{});',ctx);
    assert.equal(doc.activeElement,button);
  }
  assert.match(views,/paintControls\(bar,/);assert.match(views,/paintControls\(cur,/);
  for(const chart of ['flow','time']){
    assert.ok(views.includes("attr('aria-label', t('dv."+chart+".name'))"));
    for(const lang of ['zh','en','ko'])assert.ok(dvDictionary()[lang]['dv.'+chart+'.name']);
  }
});

function rhythmPanel(){
  const job={id:'a',engines:['codex'],kind:'ask',title:'current',step:1,state:'running'};
  const record=s=>({i:'a',k:'ask',s,bad:s==='error',real:['codex'],e:['codex'],ql:10});
  const old={i:'old',real:['codex'],k:'debate',al:[[1],[2]]};
  const ctx=vm.createContext({cur:null,M:{},PL:null,liveChoices:'',ALL:[record('running'),old],live:[job],opts:{live:()=>ctx.live},
    W:{},Mem:()=>({get:e=>({id:e})}),titleOf:r=>r.i,t:k=>k,d3,bar:{addEventListener(){}},draw:()=>{ctx.painted=ctx.cur?.id;},
    renderBar(){},layoutAfter:0,layoutTimer:0,performance:{now:()=>1000},clearTimeout(){},
    setTimeout(f,ms){ctx.scheduled={f,ms};},prep:st=>st});
  const run=s=>vm.runInContext(s,ctx);
  run(section(views,'function choices()','/** 芯片上的身份记号')+section(views,'function pick(id','function draw(animate)')+
    section(views,'function refreshRhythm()', '    let rest = null;')+'globalThis.timer=refreshRhythm;'+
    'globalThis.update=({'+section(views,'update(st) { ST = st; ALL = prep(ST); if (cur', 'retheme()')+'}).update;');
  return {ctx,record,job,old};
}
test('F2 X2-07 rhythm ordinary IDs prefer live sessions, only done asks get a receipt',()=>{
  const {ctx,record,job}=rhythmPanel();ctx.pick('a');assert.equal(ctx.cur.live,job);assert.ok(ctx.model().live);
  ctx.live=[];
  for (const s of ['queued','running','interrupted','error','done']){
    ctx.cur=null;ctx.ALL=[record(s)];ctx.pick('a');const m=ctx.model();
    assert.equal(m.notes.some(n=>n.back),s==='done',s);
    assert.equal(m.notes.some(n=>n.fail),s==='error'||s==='interrupted',s);
    if(s==='queued')assert.equal(m.notes.length,1);
    if(s==='running')assert.equal(m.notes[1].live,true);
  }
});
test('v4.12 rhythm live model follows now: running / answered / not started / ended are told apart',()=>{
  const {ctx}=rhythmPanel();ctx.party=i=>'P'+i;ctx.live=[];
  const seat=(seat,id,state)=>({seat,id,state,since:9}),seats=(a,b,mod='wait')=>[seat('a','claude',a),seat('b','codex',b),seat('mod','antigravity',mod)];
  const job=(now={},o={})=>({id:'d',kind:'debate',engines:['claude','codex'],mod:'antigravity',rounds:1,state:'running',title:'x',started:1,now:{state:'running',phase:'cross',round:1,rounds:1,began:1,since:5,seats:seats('done','write'),...now},...o});
  const model=(j,lookup)=>{ctx.opts.lookup=lookup;ctx.cur={id:'d',live:j};return ctx.model();};
  let m=model(job());
  assert.equal(m.going,true);
  assert.deepEqual(JSON.parse(JSON.stringify(m.notes.filter(n=>n.c===1).map(n=>[n.li,n.run,n.done]))),[[0,false,true],[1,true,false]],'one answered, one still running');
  assert.ok(m.notes.filter(n=>n.c===0).every(n=>n.done&&!n.run),'earlier round is finished');
  assert.deepEqual(JSON.parse(JSON.stringify(m.todo.map(n=>[n.li,n.c]))),[[2,2]],'the summary is a placeholder');
  m=model(job({phase:'summary',seats:seats('wait','wait','write')}));
  assert.equal(m.notes.filter(n=>n.run).length,1);assert.equal(m.notes.find(n=>n.run).conclusion,true);
  m=model(job({state:'queued',phase:null,round:0,seats:seats('wait','wait')},{state:'queued'}));assert.equal(m.going,false);assert.ok(!m.notes.some(n=>n.run));assert.ok(m.todo.length>0);
  m=model(job({},{ended:true}),()=>null);assert.equal(m.going,false);assert.ok(!m.notes.some(n=>n.run||n.fail),'ended without a reason: static, nothing spins');
  m=model(job({},{ended:true}),()=>({sr:'exited'}));assert.ok(!m.notes.some(n=>n.run));
  const fail=m.notes.find(n=>n.fail);assert.ok(fail&&fail.interrupted&&fail.li===1,'interruption lands on the lane that was still working');
  m=model(job({},{ended:true}),()=>({state:'error',error:'boom'}));assert.equal(m.notes.find(n=>n.fail).interrupted,false);
  m=model({id:'d',kind:'ask',engines:['claude'],asker:'codex',state:'running',started:1,title:'q',now:{state:'running',phase:'ask',round:0,rounds:0,began:1,since:1,seats:[seat('answer','claude','write'),seat('ask','codex','wait')]}});
  assert.equal(m.notes.find(n=>n.run)?.li,1);assert.deepEqual(JSON.parse(JSON.stringify(m.todo.map(n=>[n.li,n.c]))),[[0,2]]);
  m=model({...job(),now:undefined});assert.ok(!m.notes.some(n=>n.run||n.done),'a record without now: nobody is claimed to be writing or finished');
});
test('rhythm resolves Antigravity as an asker as well as an answerer',()=>{
  const {ctx,record}=rhythmPanel();ctx.live=[];
  for(const app of ['Antigravity','Gemini']){
    ctx.ALL=[{...record('done'),proj:{app}}];ctx.pick('a');
    assert.equal(ctx.model().lanes[0].e,'antigravity');
  }
});
test('rhythm defers live step changes and the final receipt during a replay',()=>{
  const {ctx,record,job}=rhythmPanel();
  ctx.pick('a');ctx.painted=null;ctx.M=ctx.model();ctx.layoutAfter=4600;
  ctx.live=[{...job,step:0}];ctx.timer();assert.equal(ctx.painted,null);assert.equal(ctx.scheduled.ms,3600);
  ctx.live=[];ctx.update([record('done')]);assert.equal(ctx.painted,null);
  assert.ok(ctx.model().notes.some(n=>n.back));ctx.scheduled.f();assert.equal(ctx.painted,'a');
});
test('rhythm distinguishes live verification from summary and retains positions',()=>{
  const {ctx,job}=rhythmPanel();ctx.party=i=>String(i);
  ctx.live=[{...job,kind:'debate',engines:['claude','codex'],rounds:2,mod:'codex',now:{state:'running',phase:'verify',round:1,rounds:2,began:1,since:5,verify:[0,1],seats:[]}}];
  ctx.ALL=[{i:'a',real:['claude','codex'],al:[[0,3],[12,21]],ml:8,ds:[[],[0,1]],vr:['found']}];ctx.pick('a');
  const m=ctx.model();
  assert.equal(m.cols[m.playhead],'dv.rh.c.verify');assert.equal(m.notes.find(n=>n.conclusion).c,2);
  assert.equal(m.notes.find(n=>n.c===1).ds,0);assert.equal(m.vr[0],'found');
});
test('rhythm keeps a paused replay when refreshed after its original deadline',()=>{
  const {ctx,record}=rhythmPanel();ctx.live=[];ctx.pick('a');ctx.painted=null;
  ctx.layoutAfter=4600;ctx.PL={paused:2000};ctx.performance.now=()=>9800;
  ctx.update([record('done')]);assert.equal(ctx.painted,null);assert.equal(ctx.scheduled,undefined);
});
test('rhythm gives a failure after the summary its own column',()=>{
  const {ctx}=rhythmPanel();ctx.live=[];ctx.party=i=>String(i);
  for(const vr of [[],['not_found']]){
    ctx.ALL=[{i:'a',k:'debate',bad:true,real:['codex','claude'],e:['codex','claude'],m:'codex',al:[[21,33]],ml:14,vr}];
    ctx.pick('a');const m=ctx.model(),failure=m.notes.find(n=>n.fail);
    assert.equal(failure.c,2+vr.length);assert.equal(m.cols[failure.c],'dv.rh.c.err');
  }
});
test('F23b 5 statistics refresh preserves replay of the selected session',()=>{
  const {ctx,record,old}=rhythmPanel();ctx.live=[];ctx.ALL=[record('done'),old];
  ctx.pick('a');ctx.painted=null;ctx.layoutAfter=5000;
  const refreshed=record('done');
  ctx.update([old,refreshed]);
  assert.equal(ctx.cur.rec,refreshed);assert.equal(ctx.painted,null);
  assert.equal(ctx.scheduled.ms,4000);ctx.scheduled.f();assert.equal(ctx.painted,'a');
  ctx.pick('old');assert.equal(ctx.painted,'old');
});
test('F2 C2-2 rhythm holds its selected ID until the final version arrives',async()=>{
  const {ctx,record,old}=rhythmPanel();
  ctx.pick('live:a');ctx.live=[];ctx.ALL=[old];ctx.timer();assert.equal(ctx.cur.id,'a');
  ctx.pick('a');assert.equal(ctx.cur.id,'a');
  ctx.update([old,record('running')]);ctx.timer();assert.equal(ctx.cur.id,'a');assert.equal(ctx.model().notes.some(n=>n.back),false);
  ctx.painted=null;ctx.update([old,record('done')]);assert.equal(ctx.cur.rec?.i,'a');assert.equal(ctx.painted,'a');
  assert.equal(ctx.model().notes.some(n=>n.back),true);
  const p=statsPanel(),updates=[];Object.assign(p.ctx,{STUDIO_MODE:'rhythm',RHYTHM:{update:st=>updates.push(st.records[0].i)}});
  p.run("SEL.type='studio'");
  for (const [i,id] of ['a','a','b'].entries()){
    p.replies.push(reply(statsBody(id,'snapshot'+i),'v'+i));await p.run('loadStats(true)');
  }
  assert.deepEqual(updates,['a','b']);
  assert.match(section(html,'function paneStudio()', 'let stopData ='),/if \(RHYTHM\) loadStats\(\)/);
});

test('F2 X2-01 repeat reopens the original materials and edits without re-querying the preview',async()=>{
  let previews=0,post;
  const p=dialogPanel(async (url,o)=>{
    if (url.startsWith('/api/ask-preview')){
      previews++;return Response.json({ok:true,target:'codex',web:false,files:['original.md'],dirs:[],missing:[],models:modelRows,model:'new',effort:'high'});
    }
    if (o.method==='POST'){post=JSON.parse(o.body);throw Error('lost response');}
    return Response.json({ok:false,state:'unknown',request_id:post.request_id},{status:404});
  });
  p.run(modelSource); const open=()=>p.ctx.selDialog('again','codex',{ref:'r',q:'q'});
  open();await tick();p.el('#selPrompt').value='private';await p.submit();p.close();open();await tick();
  assert.equal(previews,1);assert.equal(p.el('#selPrompt').value,'private');
  assert.match(p.el('#askMaterials').innerHTML,/original.md/);assert.equal(p.el('#mOk').textContent,'panel.write.retry');
  assert.equal(p.el('#againModels select').disabled,true);
});
test('F2 X2-02 reopening during submission watches one request and never replays it',async()=>{
  for(const bring of [false,true]){
    const p=delayedPanel();
    const open=()=>bring?p.ctx.bringSelected():p.diff();
    open();p.choose('codex');p.el(bring?'#bringText':'#selPrompt').value='once';
    const sending=p.submit();p.close();open();assert.equal(p.el('#mOk').disabled,true);
    p.release(Response.json({ok:true,id:'created',topic:'a'})); await sending;await tick();
    assert.equal(p.posts,1);assert.equal(p.run('activeDialog'),null);assert.equal(p.run('dialogDrafts.size'),0);
  }
});

test('F2 X2-01 copy-only replies after close keep the unsent question and excerpt',async()=>{
  const p=delayedPanel();
  p.diff();p.el('#selPrompt').value='editable';
  const sending=p.submit();p.close();
  p.release(Response.json({ok:true,copy_only:true,text:'prepared excerpt'}));await sending;
  p.diff();assert.equal(p.el('#selPrompt').value,'editable');
  assert.equal(p.el('#mOk').textContent,'panel.diff.copy');
  await p.submit();assert.deepEqual(p.local,['prepared excerpt']);
});

test('F2 C2-9 timeline keeps a Tab stop when only the focused dot leaves the view',()=>{
  const {group,root}=svgFixture(),ctx=vm.createContext({W:{},svg:d3.select(root),gDots:group,dd:5,r2:x=>x,ERR_GAP:1,ERR_W:1,stat:String,colorOf:String,lastDD:-1,titleOf:r=>r.i,opts:{}});
  const paint=vm.runInContext(section(views,'const roveButtons =','const emptyHTML')+
    '(items)=>{'+section(views,"const sel = gDots.selectAll('g.it')",'DOT = { px, py')+'}',ctx);
  const items=['a','b'].map(i=>({r:{i}}));
  paint(items);root.querySelector().key('ArrowRight');assert.equal(root.querySelector().__data__.r.i,'b');
  paint(items.slice(0,1));assert.equal(root.querySelector()?.__data__.r.i,'a');
});

test('hidden snapshots suspend every interval, then recover first navigation and existing cadences',()=>{
  const timers=new Map(), calls=[], listeners={};
  let id=0;
  const ctx=vm.createContext({HTTP:true,REMOTE:false,M:null,SEL:{type:'home'},OPEN:null,location:{hash:'#job=one'},Live:{cadence:()=>ctx.M?.running.length?1000:10000},
    NowState:{every(fn){const i=ctx.setInterval(fn,1000);return()=>ctx.clearInterval(i);}},
    document:{hidden:true,addEventListener:(name,fn)=>listeners[name]=fn},addEventListener(){},setTimeout(){},
    setInterval(fn,ms){timers.set(++id,{fn,ms});return id;},clearInterval:i=>timers.delete(i),
    fromHash:()=>calls.push('hash'),pollData:()=>calls.push('data'),pollIndex:()=>calls.push('index'),
    pollActivity:()=>calls.push('live'),pollWeather:()=>calls.push('weather'),activityRequest:null,
    setLive(){},tick(){},showNotice(){},flushSeen(){},scheduleRender(){},i18nStatic(){},theme(){},themePref(){}});
  vm.runInContext(section(html,'/* ---------- 启动 ---------- */','</script>'),ctx);
  const rates=()=>[...timers.values()].map(x=>x.ms).sort((a,b)=>a-b);
  const show=visible=>{ctx.document.hidden=!visible;calls.length=0;listeners.visibilitychange();};
  assert.deepEqual(rates(),[]);
  show(true);assert.deepEqual(calls,['data','index','live','weather']);
  assert.deepEqual(rates(),[200,2000,10000,60000,600000]);
  show(false);assert.deepEqual(rates(),[]);
  ctx.M={running:[{}]};show(true);
  [...timers.values()].find(x=>x.ms===200).fn();assert.equal(calls.at(-1),'hash');
  ctx.REMOTE=true;show(false);show(true);show(true);
  assert.deepEqual(rates(),[1000,3000,60000,600000]);assert.deepEqual(calls,['data','index','live','weather']);
});

test('a language changed in the widget reaches the open panel, and the panel never undoes its own change',async()=>{
  const page=(store,{remote=false,lang='zh',fail=false}={})=>{
    const shown=[],timers=[],I18N={LANGS:{zh:1,en:1,ko:1},lang,set(l){I18N.lang=l;shown.push(l);store['council.lang']=l;}};let now=1000000;
    const ctx=vm.createContext({REMOTE:remote,HTTP:true,window:{I18N},I18N,LANG:()=>I18N.lang,$:()=>null,tr:k=>k,Date:{now:()=>now},clearTimeout(){timers.length=0;},setTimeout:fn=>{timers.push(fn);return 1;},
      writeSettings:async()=>{if(fail)throw new Error('x');},localStorage:{getItem:k=>store[k]??null,setItem(k,v){store[k]=String(v);},removeItem(k){delete store[k];}}});
    vm.runInContext(section(html,'let panelSaveT = 0, panelPatch = {};','async function loadTools(')+section(html,'function setLang(l, {save = false}','function onLang(')+section(html,'let ADOPTED = false','function onDataExtra('),ctx);
    // made：这份数据是第几秒生成的
    return {data:(l,made=0)=>vm.runInContext(`followLang(${JSON.stringify(l)},${made*1000})`,ctx),pick:l=>vm.runInContext(`setLang(${JSON.stringify(l)},{save:true})`,ctx),
      async save(at){now=at*1000;for(const fn of timers.splice(0))await fn();},shown,lang:()=>I18N.lang};
  };
  const disk={'council.lang':'zh'};let p=page(disk);
  p.data('en',1);assert.equal(p.lang(),'zh');              // 第一次见到设置：这台电脑选过的语言优先
  p.data('ko',2);assert.equal(p.lang(),'ko');              // 之后在小窗里换了，跟着换
  p.pick('en');p.data('zh',3);assert.equal(p.lang(),'en'); // 自己刚点的，还没来得及存：小窗先一步换的也不能盖过它
  await p.save(5);p.data('zh',4);assert.equal(p.lang(),'en'); // 存好了，但这份数据是存之前生成的
  p.data('en',6);p.data('zh',7);assert.deepEqual(p.shown,['ko','en','zh']);
  p.pick('en');await p.save(9);p.data('ko',12);assert.equal(p.lang(),'ko'); // 存好以后小窗马上又换了：后来的算数，以后也照常跟
  p.data('zh',13);assert.equal(p.lang(),'zh');
  p=page(disk);p.data('en',20);assert.equal(p.lang(),'en'); // 面板关着时在小窗里换的，打开就跟上
  p=page({'council.lang':'zh','council.langSeen':'zh'},{fail:true});p.pick('ko');await p.save(2);p.data('zh',3);assert.equal(p.lang(),'ko');p.data('en',4);assert.equal(p.lang(),'en'); // 没存成：这一页先用着，设置里真换了再跟
  p=page({'council.lang':'ko','council.langSeen':'zh'},{remote:true,lang:'ko'});p.data('en',1);assert.equal(p.lang(),'ko'); // 手机选过的归手机
  const phone={};p=page(phone,{remote:true});p.data('en',1);p.data('ko',2);assert.equal(p.lang(),'ko');  // 从没选过：一直用设置里的
  p=page(phone,{remote:true,lang:'ko'});p.data('zh',3);assert.equal(p.lang(),'zh');p.pick('en');await p.save(4);p.data('ko',5);assert.equal(p.lang(),'en');
});

test('rhythm lists only the marked conclusion sections in all three languages',()=>{
  const dict=dvDictionary();
  for(const lang of ['zh','en','ko']){
    const events={querySelectorAll:()=>[]}, t=k=>dict[lang][k];
    const draw=vm.runInNewContext('('+section(views,'function drawEvents(m, paths','function prepFlows()')+')',{d3,events,t,esc:s=>s});
    const render=ms=>{events.innerHTML='';draw({},[],null,{ms});return events.innerHTML;};
    const html=render('1010101');
    assert.equal((html.match(/<svg /g)||[]).length,4);
    assert.ok(!/推翻|Retract|철회/.test(html));
    assert.ok(html.includes({zh:'待核实',en:'To verify',ko:'확인 필요'}[lang]));
    assert.equal(render('0000000'),'');
  }
});
test('rhythm does not cancel a new replay when the motion preference event arrives late',()=>{
  const draws=[];let change,reduce=false;
  vm.runInNewContext(section(views,'const onMotionChange =','pick(opts.initial || null);'),{
    REDUCE:{addEventListener(_,fn){change=fn;}},reduced:()=>reduce,draw:animated=>draws.push(animated),
  });
  change();assert.deepEqual(draws,[]);
  reduce=true;change();assert.deepEqual(draws,[false]);
});
function rhythmClock(night=false){
  let frame, visibility, timer, mixes=0, clears=0, refreshes=0;
  const points=[],canvas={setTransform(){},clearRect(){clears++;},beginPath(){},moveTo(){},lineTo(){},stroke(){if(this.lineWidth===2.4)points.push(this.strokeStyle);}};   // 每帧只记光的头那一段
  const ctx=vm.createContext({alive:true,host:{isConnected:true,classList:{add(){},remove(){}}},box:{scrollLeft:0},cv:{getContext:()=>canvas},DPR:()=>1,
    flowsP:[{el:{classList:{toggle(){}},parentNode:{appendChild(){}},getTotalLength:()=>210,getPointAtLength:x=>({x,y:3})},col:'#ace',row:null}],SW:400,SH:300,follow:false,
    PL:{t0:8800,dur:500,index:0},raf:0,layoutAfter:9300,performance:{now:()=>9000},d3,
    reduced:()=>false,dark:()=>night,mix(){mixes++;return '#abc';},clamp:(v,a,b)=>Math.min(b,Math.max(a,v)),getComputedStyle:()=>({stroke:'#def'}),
    document:{hidden:false,addEventListener:(_,fn)=>visibility=fn,removeEventListener:()=>visibility=null},
    requestAnimationFrame(fn){frame=fn;return 1;},cancelAnimationFrame(){frame=null;},
    everySecond(){timer=1000;return()=>{timer=null;};},clearTimeout(){},layoutTimer:0,
    ro:{disconnect(){}},REDUCE:{},opts:{},pick(){},cur:null,choices(){refreshes++;return {live:[],recent:[]};}});
  const api=vm.runInContext('(function(){'+section(views,'function prepFlows()','function inspectNone()')+
    'prepFlows();globalThis.trickle=trickle;globalThis.queueTrickle=queueTrickle;'+section(views,'pick(opts.initial || null);','  /** 证据标注的颜色')+')()',ctx);
  return {ctx,api,points,clears:()=>clears,refreshes:()=>refreshes,mixes:()=>mixes,timer:()=>timer,pending:()=>!!frame,
    visible(v){ctx.document.hidden=!v;visibility?.({type:'visibilitychange'});},frame(now=9000){frame=null;ctx.trickle(now);}};
}
test('the replay light takes its colour once per ribbon: bright in dark themes, the line itself in light ones',()=>{
  for(const [night,colour,mixes] of [[true,'#abc',1],[false,'#def',0]]){
    const p=rhythmClock(night);p.frame();p.frame();
    assert.deepEqual(p.points,[colour,colour]);assert.equal(p.mixes(),mixes);
  }
});
test('rhythm clears the last pulse and sleeps after replay',()=>{
  const p=rhythmClock();p.frame();p.frame(9500);
  assert.equal(p.pending(),false);assert.equal(p.points.length,1);
  p.visible(false);p.visible(true);assert.equal(p.pending(),false);
});
test('rhythm stops on empty tracks but keeps following replay',()=>{
  const p=rhythmClock();p.frame();assert.ok(p.pending());
  p.ctx.flowsP=[];p.frame();assert.equal(p.pending(),false);
  p.ctx.follow=true;p.ctx.queueTrickle();assert.ok(p.pending());
});
test('rhythm resumes at the same pulse position after a hidden interval',()=>{
  const p=rhythmClock();p.frame();p.visible(false);p.ctx.performance.now=()=>19000;
  p.visible(true);p.frame(19000);assert.equal(p.points.length,2);assert.ok(p.pending());
  p.frame(19400);assert.equal(p.pending(),false);
});
test('rhythm stops on hide and destroy, then resumes only while mounted',()=>{
  const p=rhythmClock();p.frame();p.visible(false);assert.equal(p.timer(),null);assert.equal(p.pending(),false);
  assert.equal(p.clears(),2);const n=p.refreshes();
  p.visible(true);assert.equal(p.timer(),1000);assert.ok(p.pending());assert.equal(p.refreshes(),n+1);
  p.api.destroy();p.visible(true);assert.equal(p.timer(),null);assert.equal(p.pending(),false);
});
