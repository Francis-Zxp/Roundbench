const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const read = (...parts) => fs.readFileSync(path.join(__dirname, '..', ...parts), 'utf8');

function roster() {
  const ctx = vm.createContext({
    window: {}, localStorage: {getItem(){return null;}, setItem(){}},
    document: {documentElement:{style:{setProperty(){}}}},
  });
  for (const file of ['成员.js','配色.js']) vm.runInContext(read('面板素材', file), ctx);
  return ctx.window;
}
const {members, rosters} = require('./fixtures/member_roster.json');

test('aliases resolve to the right member', () => {
  const {Members:M} = roster();
  assert.deepEqual(Array.from(M.KNOWN, m => [m.id, Array.from(m.aliases)]),
    members.map(row => [row[0], row[8]]));
  for (const [id,,,,,,,,aliases] of members)
    for (const name of [id, ...aliases]) assert.equal(M.get(name)?.id, id, name);
  assert.equal(M.get('Claude Code').id, 'claude');
  assert.equal(M.get('Z.ai').id, 'glm');
});

test('member matching does not misread free text', () => {
  const {Members:M} = roster();
  assert.deepEqual(['GPT-5 high','betrae','metadata.json','Gemini 4 Argon','glm-4.6 thinking','cursor agent'].map(s => M.match(s)),
    ['codex',null,null,'antigravity','glm','cursor']);
});

test('members share the widget registry, species and distinct light and dark colours', () => {
  const {Members:M, Palette:P} = roster();
  const rows = Array.from(M.KNOWN, m => [m.id,m.name,m.vendor,m.slot,m.species,m.sprite,
    (P.setMode('light'), P.agent(m.id)), (P.setMode('dark'), P.agent(m.id))]);
  assert.deepEqual(rows, members.map(row => row.slice(0,8)));
  assert.equal(rows.length, 17);
  assert.deepEqual(rows.map(row => row[3]), Array.from({length:17}, (_, i) => i));
  assert.deepEqual(rows.map(row => row[4]).sort(), Array.from(M.ALL_SPECIES).sort());
  for (const index of [4,6,7]) assert.equal(new Set(rows.map(row => row[index])).size, 17);
  for (const [id,,,slot,species,sprite,light,dark] of rows) {
    assert.equal(sprite, slot < 3 ? id : species);
    for (const colour of [light,dark]) assert.match(colour,/^#[a-f0-9]{6}$/i);
  }
});

test('member avatars use the assigned sprite or initials', () => {
  const {Members:M} = roster();
  M.sync(['claude','cursor','deepseek',{id:'zz-x',species:'whale'}]);
  assert.ok(M.hasAvatar('cursor'));
  assert.ok(M.avatar('cursor').endsWith('小家伙-mouse-normal.png'));
  assert.ok(M.avatar('claude').endsWith('小家伙-claude-normal.png'));
  assert.ok(M.avatar('deepseek','happy').endsWith('小家伙-whale-happy.png'));
  assert.notEqual(M.get('zz-x').species,'whale');
  assert.ok(M.avatar('zz-x').startsWith('data:image/svg+xml') || M.hasAvatar('zz-x'));
});

test('Muse is a guest: known by name, with its own avatar and colour, but never in the roster', () => {
  const {Members:M, Palette:P} = roster();
  assert.equal(M.get('Muse').id, 'muse');
  assert.equal(M.name('muse'), 'Muse');
  assert.ok(M.get('muse').guest);
  assert.equal(M.match('Muse'), 'muse');
  assert.deepEqual(Array.from(M.ids()), ['claude','codex','antigravity']);
  assert.ok(!M.has('muse'));
  assert.equal(M.KNOWN.length, 17);
  M.sync(['claude','muse','codex','antigravity']);   // 后端名单里即使有它，也不能坐进席位
  assert.deepEqual(Array.from(M.ids()), ['claude','codex','antigravity']);
  assert.ok(M.hasAvatar('muse'));
  assert.ok(M.avatar('muse','happy').endsWith('标志/muse.svg'));
  assert.ok(fs.existsSync(path.join(__dirname,'..','面板素材','标志','muse.svg')));
  const light = [], dark = [];
  for (const id of ['claude','codex','antigravity','muse']) { P.setMode('light'); light.push(P.agent(id)); P.setMode('dark'); dark.push(P.agent(id)); }
  assert.equal(new Set(light).size, 4);
  assert.equal(new Set(dark).size, 4);
  assert.equal(light[3], '#8f3470');
  assert.equal(dark[3], '#d98fd3');
  P.setMode('obsidian');
  assert.equal(P.agent('muse'), '#d98fd3');
  P.setMode('glass');
  assert.equal(P.agent('muse'), '#8f3470');
});

test('custom members shift to an unused species and match widget roster order', () => {
  const {Members:M, Palette:P} = roster();
  for (const [names, expected] of rosters) {
    M.sync(names);
    assert.deepEqual(Array.from(M.list(), m => [m.id,m.slot,m.species,m.sprite]), expected);
    for (const [id,slot] of expected) {
      P.setMode('light');
      assert.equal(P.agent(id),members[slot][6]);
      P.setMode('dark');
      assert.equal(P.agent(id),members[slot][7]);
    }
  }
  const custom = {id:'zhipu-x',species:'whale'};
  for (const list of [['deepseek',custom],[custom,'deepseek'],['deepseek']]) {
    M.sync(['claude',...list]);
    const whale = M.get('deepseek');
    assert.deepEqual([whale.species,whale.sprite,whale.slot],['whale','whale',3]);
    if (list.includes(custom)) assert.ok(!['crab','whale'].includes(M.get(custom.id).species));
  }
  M.sync(['claude','codex','antigravity','cursor',{id:'a1'},{id:'a2'},{id:'a3'},{id:'a4'}]);
  assert.deepEqual(Array.from(M.list(), m => m.species).slice(4),['whale','bear','owl','fox']);
});

test('known members keep species and sprite in reverse order', () => {
  const {Members:M} = roster();
  M.sync(members.map(row => row[0]).reverse());
  for (const m of M.list()) assert.deepEqual([m.id,m.species,m.sprite],[members[m.slot][0],...members[m.slot].slice(4,6)]);
});

test('no two members share species or colour in sampled rosters of up to eight', () => {
  const {Members:M} = roster();
  let seed = 4105;
  for (let i = 0; i < 300; i++) {
    const pool = [...members.map(row => row[0]), 'alpha','beta','gamma'], names = [];
    while (names.length <= i % 8) {
      seed = (Math.imul(1664525,seed) + 1013904223) >>> 0;
      names.push(pool.splice(seed % pool.length,1)[0]);
    }
    M.sync(names);
    for (const key of ['slot','species']) assert.equal(new Set(M.list().map(m => m[key])).size,names.length);
    assert.ok(M.list().every(m => M.ALL_SPECIES.includes(m.species)));
  }
});

test('a roster holds at most eight members in the supplied order', () => {
  const {Members:M} = roster();
  M.sync([...members.map(row => row[0]),'alpha','beta']);
  assert.deepEqual(Array.from(M.list(), m => m.id), members.slice(0,8).map(row => row[0]));
  for (const key of ['slot','species']) assert.equal(new Set(M.list().map(m => m[key])).size,8);
});

test('background navigation offers to open without interrupting reading', () => {
  const html = read('面板.html'), start = html.indexOf('function applyNav(');
  assert.match(html, /applyNav\(d\.nav\b/);
  const notice = {}, jumps = [];
  const ctx = vm.createContext({
    URLSearchParams, REMOTE:false, ss:{set(){}}, SEL:{type:'rec'}, activeDialog:null, M:false, NAV_TS:0,
    location:{hash:'#record=reading'}, tr:key => key, $:() => notice,
    history:{pushState(state,title,hash){jumps.push(hash);}},
  });
  vm.runInContext(html.slice(start,html.indexOf('/* ----------',start)),ctx);
  ctx.applyNav({ts:Date.now()/1000, hash:'#job=new'});
  assert.deepEqual(jumps,[]);
  assert.equal(notice.hidden,false);
  notice.onclick();
  assert.deepEqual(jumps,['#job=new']);
  assert.equal(notice.hidden,true);
  assert.equal(notice.onclick,null);
});
