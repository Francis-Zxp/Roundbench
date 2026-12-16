const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const evidence = path.resolve(__dirname, '.');
const origin = 1000;
const members = ['claude','codex','antigravity'];

function probe(name) {
  const rows = fs.readFileSync(path.join(evidence, 'probe', name+'.jsonl'), 'utf8').trim().split(/\r?\n/).map(JSON.parse);
  const base = rows[0].wall - rows[0].rel, clock = stamp => origin + stamp - base;
  const last = rows.at(-1), id = name, seats = last.seats;
  const events = last.flow.map(({k,from,to,t},i)=>({id:id+':'+(i+1), k, from, to, t:clock(t)}));
  const job = {id, title:rows[0].job, kind:seats.ask ? 'ask' : 'debate', engines:seats.ask ? [seats.ask] : [seats.a,seats.b],
    mod:seats.mod, sender:seats.ask ? events[0].from : 'user', started:origin*1000};
  const frames = rows.map(r=>({
    at:clock(r.wall), state:r.state, phase:r.progress_detail?.stage, round:r.progress_detail?.round || 0, count:r.flow.length,
    act:Object.fromEntries(Object.entries(r.act).map(([seat,a])=>[seat,{...a,t:clock(a.t),since:clock(a.since)}])),
  }));
  return {job,seats,events,frames};
}

// Entirely fictional cohort: fixed event kinds, directed pairs and overlaps exercise replay.
// Times below are invented, not measurements from any user sessions.
function archiveModel() {
  const IDs = {C:'claude',X:'codex',G:'antigravity'};
  const groups = [['CG','CX'],['CG','CX'],['CG','CG'],['CG','CG'],['CG','CG'],['XC','XG','XX'],['XC','XG','XC','XG']];
  for (const [pair,n] of [['XG',1],['XC',1],['CX',3],['CG',13]]) for (let i=0;i<n;i++) groups.push([pair]);
  const lengths = [8,10,14,16,20,26,34,44,56,68,72,80,86,92,100,104,108,
    112,118,128,134,142,154,166,176,188,202,216,230,234,252,306,400];
  const delays = [.5,1,1.5,2,2.5,3,3.5,4,4.5,5,6,7,8,9,10,16,20,24,30,36,48,64,84,104,144,184,264,360,1680,1700];
  const sessions = [], used = {};
  let start = origin, answers = 0, receipts = 0;
  for (const group of groups) {
    let endGroup = start;
    group.forEach((pair,i)=>{
      const [sender,target] = [...pair].map(k=>IDs[k]), seen = used[pair] = (used[pair] || 0)+1;
      const at = start+i*2, id = 'ask-'+(sessions.length+1), error = pair === 'CG' && seen > 19;
      const length = error ? 48 : lengths[(answers++ * 7) % lengths.length], end = at+length;
      const job = {id,kind:'ask',engines:[target],sender,started:at*1000};
      const events = [{id:id+':1',k:'ask',from:sender,to:target,t:at},
        {id:id+':2',k:error?'error':'answer',from:target,to:sender,t:end}];
      const frames = [{at,state:'running',count:1},{at:end,state:error?'error':'done',count:2}];
      if (!error && !(pair === 'CX' && seen > 3 || pair === 'XG' && seen > 3)) {
        const t = end + delays[receipts++];
        events.push({id:id+':3',k:'fetched',from:target,to:sender,t});
        frames.push({at:t,state:'done',count:3});
      }
      sessions.push({job,seats:{ask:target},events,frames});
      endGroup = Math.max(endGroup,events.at(-1).t);
    });
    start = endGroup+24;
  }
  const id='partial', seats={a:'codex',b:'claude',c:'antigravity',mod:'claude'};
  const moves = [[0,'assign','claude','codex'],[0,'assign','claude','claude'],[0,'assign','claude','antigravity'],
    [360,'statement','codex','claude'],[490,'statement','antigravity','claude'],[491,'error','claude','claude']];
  sessions.push({job:{id,kind:'debate',engines:members,mod:'claude',started:start*1000},seats,
    events:moves.map(([t,k,from,to],i)=>({id:id+':'+(i+1),t:start+t,k,from,to})),
    frames:moves.map(([t],i)=>({at:start+t,count:i+1,phase:'opening',state:i===5?'error':'running'}))});
  const t=start+500;
  sessions.push({job:{id:'topic-1',kind:'topic',started:t*1000},seats:{},
    events:[{id:'topic-1:1',t,k:'return',from:'claude',to:'codex'}],frames:[{at:t,count:1,state:'done'}]});
  const all=sessions.flatMap(s=>s.events);
  const counts=key=>all.reduce((out,e)=>{const k=key(e);out[k]=(out[k]||0)+1;return out;},{});
  assert.deepEqual(counts(e=>e.k),{ask:35,answer:33,fetched:30,error:3,assign:3,statement:2,return:1});
  assert.deepEqual(counts(e=>e.from+'>'+e.to),{
    'antigravity>claude':41,'claude>antigravity':22,'claude>codex':15,'codex>claude':13,
    'antigravity>codex':7,'codex>antigravity':4,'codex>codex':3,'claude>claude':2});
  return sessions;
}

function snapshot(sessions, now) {
  const jobs=[], live={}, finished=[];
  for (const {job,seats,events,frames} of sessions) {
    const frame=frames.findLast(f=>f.at <= now);
    if (!frame) continue;
    const running=['queued','running'].includes(frame.state);
    if (running) jobs.push({...job,state:frame.state,phase:frame.phase,round:frame.round || 0});
    if (!running && job.kind !== 'topic') {
      const at=frames.find(f=>!['queued','running'].includes(f.state)).at;
      if (now-at<=60) finished.push({...job,state:frame.state,at:at*1000});
    }
    if (running || now-frame.at <= 20) live[job.id]={seats,act:frame.act || {},flow:events.slice(0,frame.count)};
  }
  jobs.sort((a,b)=>b.started-a.started);
  finished.sort((a,b)=>b.at-a.at);
  return {members,jobs,live,finished,recent:finished[0],engines:{},now:now*1000};
}

module.exports = {probe,archiveModel,snapshot,evidence,origin,members};
