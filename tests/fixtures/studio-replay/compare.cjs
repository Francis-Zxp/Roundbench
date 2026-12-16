// node tests/fixtures/studio-replay/compare.cjs [baseline revision]
const fs = require('node:fs');
const assert = require('node:assert/strict');
const os = require('node:os');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {director,paperTransfers,scene} = require('../studio_vm.cjs');
const {probe,archiveModel,snapshot,origin} = require('./timelines.cjs');
const revision=process.argv[2] || 'HEAD';
const root=path.resolve(__dirname,'../../..');
const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'studio-replay-'));
function output(program,args,input) {
  const dest=path.join(tmp,'out'), out=fs.openSync(dest,'w');
  let source;
  try {
    if (input) {
      const file=path.join(tmp,'in'); fs.writeFileSync(file,input); source=fs.openSync(file,'r');
    }
    execFileSync(program,args,{cwd:root,stdio:[source ?? 'ignore',out,'inherit'],windowsHide:true});
  } finally {
    fs.closeSync(out);
    if (source!=null) fs.closeSync(source);
  }
  return fs.readFileSync(dest,'utf8');
}
const baseline=Object.fromEntries(['工作室.js','对话线.js'].map(file=>[file,output('git',['show',revision+':./面板素材/场景/'+file])]));
const before=file=>baseline[file];

function samples(sessions) {
  const last=Math.ceil(Math.max(...sessions.map(s=>s.frames.at(-1).at)))+9, rows=[];
  let previous='';
  for (let t=origin+.2;t<=last;t++) {
    const {jobs,live,finished}=snapshot(sessions,t);
    const data={jobs,live,finished}, signature=JSON.stringify(data);
    if (signature!==previous) { rows.push({t,data}); previous=signature; }
  }
  return {rows,last};
}

async function runStudio(sessions, source, visits) {
  const direct=director(source('工作室.js')), history=new Set();
  const p=await paperTransfers({getHistory:()=>history},source('对话线.js'));
  const {rows,last}=samples(sessions), counted={planes:new Set(),badges:new Set(),statements:new Set(),stances:new Set(),stamps:new Set()};
  let cursor=0, current, previous, watching=false;
  for (let t=origin+.2;t<=last;t++) {
    while (cursor<rows.length && rows[cursor].t<=t) current=rows[cursor++].data;
    const show=!visits || visits.some(([a,b])=>t>=a && t<=b);
    if (show && !watching) p.resume(t);
    watching=show;
    if (!show || !current) continue;
    const d=direct(current,t,previous); previous=d;
    for (const [id,w] of Object.entries(d.plan)) {
      if (w.act!=='argue' || !w.eventKind) continue;
      const event=current.live[w.jobId]?.flow.findLast(f=>f.from===id && f.to===w.look && f.k===w.eventKind);
      if (event) counted[w.eventKind==='statement'?'statements':'stances'].add(event.id);
    }
    p.sync(current.live,d.owner,t,t,d.waiting);
    for (let n=0;n<10 && p.busy;n++) {
      p.frame(t+n/10,false);
      for (const f of p.debug()) {
        if (f.at && ['flight','drop','unfold'].includes(f.phase)) counted.planes.add(f.id);
      }
      for (const badge of p.badges()) {
        const id=badge.id.slice(5);
        p.onBadgeLayout(badge.id,true,t);
        counted[badge.icon==='✓'?'stamps':'badges'].add(id);
      }
    }
  }
  p.dispose();
  return Object.fromEntries(Object.entries(counted).map(([k,v])=>[k,v.size]));
}

(async()=>{
  const archive=archiveModel(), report={base:revision,
    sampling:{studioPollSeconds:1,phaseSeconds:.2,studioFramesPerSecond:10,widgetFramesPerSecond:5,
      archive:{jobs:37,events:107,receipts:30,overlappingJobs:17,source:'fictional test cohort'},
      visits:'Ask/assign +8 s, answer/error/fetched/return +6 s, each visit lasts 5 s. Other studio cases are continuously visible.',
      counts:'Distinct visible event IDs. Studio VM assumes clear badge positions; the debate is also counted in Qt. Badges exclude receipt stamps.'},
    studio:{},widget:{}};
  const cases=Object.fromEntries(['mock-ask','claude-ask','codex-ask','debate'].map(n=>[n,[probe(n)]]));
  cases.archive=archive;
  const input={};
  for (const [name,sessions] of Object.entries(cases)) {
    report.studio[name]=[await runStudio(sessions,before),await runStudio(sessions,scene)];
    input[name]=samples(sessions);
  }
  const visits=archive.flatMap(s=>s.events.filter(e=>['ask','assign','answer','error','fetched','return'].includes(e.k)).map(e=>{
    const start=e.t+(e.k==='ask' || e.k==='assign'?8:6);
    return [start,start+5];
  }));
  report.studio.archiveVisits=[await runStudio(archive,before,visits),await runStudio(archive,scene,visits)];
  report.widget=JSON.parse(output('python',['-B','-X','utf8',path.join(__dirname,'widget.py'),revision],JSON.stringify(input)));
  assert.deepEqual(report.studio.debate[1],{planes:6,badges:4,statements:2,stances:1,stamps:0});
  for (const name of ['claude-ask','codex-ask']) {
    assert.equal(report.studio[name][1].planes,2); assert.equal(report.widget[name][1].planes,2);
  }
  assert.ok(report.studio.archiveVisits[1].planes > report.studio.archiveVisits[0].planes);
  assert.equal(report.widget.archive[1].stamps,28);  // Two receipts arrive after auto mode exits.
  const result=JSON.stringify(report,null,2)+'\n';
  if (process.argv[3]) fs.writeFileSync(process.argv[3],result);
  process.stdout.write(result);
})().catch(err=>{console.error(err);process.exitCode=1;}).finally(()=>fs.rmSync(tmp,{recursive:true,force:true}));
