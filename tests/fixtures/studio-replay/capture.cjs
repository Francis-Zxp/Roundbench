const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {probe,snapshot,evidence,origin,members} = require('./timelines.cjs');

module.exports = async function capture({open,root,tmp}) {
  const out=path.join(root,'workspace/截图/v4.10/S1'), frames=path.join(tmp,'frames'), fps=6;
  fs.mkdirSync(out,{recursive:true}); fs.mkdirSync(frames);
  const receiptFile=path.join(tmp,'receipt.json');
  const python=(script,...args)=>execFileSync('python',['-B','-X','utf8',path.join(__dirname,script),...args],
    {cwd:root,stdio:'inherit',windowsHide:true});
  python('receipt.py',receiptFile);
  const receipt=JSON.parse(fs.readFileSync(receiptFile,'utf8'));
  const terminal=JSON.parse(fs.readFileSync(path.join(evidence,'probe/codex-ask.jsonl'),'utf8').trim().split(/\r?\n/).at(-1));
  const debate=probe('debate'), files=['工作室.js','对话线.js'], old={};
  for (const file of files) {
    const temp=path.join(tmp,file), fd=fs.openSync(temp,'w');
    try {execFileSync('git',['show','HEAD:./面板素材/场景/'+file],{cwd:root,stdio:['ignore',fd,'inherit'],windowsHide:true});}
    finally {fs.closeSync(fd);}
    old[file]=fs.readFileSync(temp,'utf8').replace("from './对话线.js'","from './对话线.js?s1-before'");
  }
  const {page,errors}=await open('',{empty:true,w:1120,h:700,route:(p,method,r,url)=>
    url.searchParams.has('s1-before') ? {status:200,contentType:'text/javascript; charset=utf-8',body:old[path.basename(p)]} : null});
  const evidenceFrames={}, metrics={};
  const keys=['01-第0轮交稿','02-质询问号','03-主持人总结','04-单问签收章'];
  const lang=await page.evaluate(()=>window.I18N.lang || document.documentElement.lang);
  const empty = {jobs:[],live:{},engines:{},members,now:origin*1000};
  async function mount(suffix,initial) {
    await page.evaluate(async({suffix,initial})=>{
      if (window.filmHall) {window.filmHall.destroy();document.querySelector('#s1-film').remove();}
      const host=document.createElement('div'); host.id='s1-film';
      host.style.cssText='position:fixed;inset:0;z-index:10000;background:var(--bg,#f6f6f4);width:100vw;height:100vh';
      document.body.append(host);
      const url='./面板素材/场景/工作室.js'+suffix;
      const {mount}=await import(url);
      window.filmClock=initial.now; Date.now=()=>window.filmClock;
      window.filmState=initial;
      window.filmHall=mount(host,()=>window.filmState,{members:initial.members,demo:false,lang:'zh',theme:'porcelain',quality:'low'});
      filmHall.pause(true); filmHall.setCamera('seats'); filmHall.settle(2);
    },{suffix,initial});
  }
  for (const baseline of [true,false]) {
    await mount(baseline?'?s1-before':'',empty);
    const counts={planes:new Set(),badges:new Set(),statements:new Set(),stances:new Set(),stamps:new Set()};
    const rid=receipt.id.slice(0,receipt.id.lastIndexOf(':'));
    let state, markerOnly=false;
    const end=(baseline?62:66)*fps;
    for (let i=0;i<end;i++) {
      const sec=i/fps, appendix=sec>=62;
      const wall=appendix ? receipt.t+(sec-63) : origin+.2+sec;
      if (i%fps===0) {
        if (!appendix) state=snapshot([debate],wall);
        else {
          const flow=wall>=receipt.t ? [...terminal.flow,receipt] : terminal.flow;
          state={members,jobs:[],engines:{},finished:[],now:wall*1000,
            live:{[rid]:{seats:terminal.seats,act:{},flow}},recent:{id:rid,title:terminal.job,state:'done',kind:'ask',engines:['codex']}};
        }
      }
      if (sec===62) await mount('?s1-receipt',state);
      const result=await page.evaluate(({st,wall,delta})=>{
        window.filmClock=wall*1000;
        if (st) {window.filmState=st; filmHall.update(st);}
        filmHall.settle(delta);
        return {demo:filmHall.isDemo(),talk:filmHall.debugTalk(),people:filmHall.debugState()};
      },{st:i%fps===0?state:null,wall,delta:1/fps});
      assert.equal(result.demo,false);
      const {says,transfers}=result.talk, labels=new Map(says), marks=[];
      for (const f of transfers) {
        const flying=['flight','unfold','drop'].includes(f.phase);
        const visible=flying ? !!f.at : labels.has('flow:'+f.id);
        if (!visible) continue;
        if (!appendix) counts[flying?'planes':f.kind==='fetched'?'stamps':'badges'].add(f.id);
        if (f.kind==='challenge' && flying && f.progress>=.25 && f.progress<=.8) marks.push(1);
        if (appendix && f.kind==='fetched' && labels.get('flow:'+f.id)==='已签收' && f.progress>.22) marks.push(3);
      }
      for (const person of result.people.filter(p=>p.visible && !p.moving)) {
        const label=labels.get(person.id);
        if (person.act==='argue' && ['交稿','正在质询','认同'].includes(label)) {
          const kind={'交稿':'statement','正在质询':'challenge','认同':'agree'}[label];
          const e=state.live.debate?.flow.findLast(f=>f.from===person.id && f.k===kind);
          if (e) counts[kind==='statement'?'statements':'stances'].add(e.id);
          if (kind==='statement' && state.jobs[0]?.round===0 && sec>=8.4) marks.push(0);
        }
        if (person.act==='speak' && label==='正在总结' && sec>35) marks.push(2);
      }
      if (!baseline) {
        const shot=await page.screenshot({type:'jpeg',quality:90});
        fs.writeFileSync(path.join(frames,String(i).padStart(4,'0')+'.jpg'),shot);
        for (const k of marks) if (!evidenceFrames[keys[k]]) {
          await page.screenshot({path:path.join(out,keys[k]+'.png')});
          evidenceFrames[keys[k]]={filmSeconds:sec+(sec>29.5?1:0),source:appendix?'isolated council_result':'probe/debate.jsonl',...result};
          console.log('PASS Qt keyframe '+keys[k]+' @ '+sec.toFixed(2)+'s');
        }
        if (appendix) markerOnly ||= marks.includes(3);
      }
    }
    if (!baseline) assert.ok(markerOnly,'the receipt was laid out above the recipient');
    metrics[baseline?'before':'after']=Object.fromEntries(Object.entries(counts).map(([k,v])=>[k,v.size]));
  }
  assert.deepEqual(Object.keys(evidenceFrames).sort(),keys);
  // Insert one second of the very same challenge in the room's native reduced-motion view.
  await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);
  await mount('?s1-reduced',empty);
  for (let sec=0;sec<=29;sec++) {
    const state=snapshot([debate],origin+.2+sec);
    await page.evaluate(st=>{
      window.filmClock=st.now; window.filmState=st; filmHall.update(st); filmHall.settle(1);
    },state);
  }
  for (let n=0;n<fps;n++) {
    const mark=await page.evaluate(delta=>{
      filmHall.settle(delta);
      return [...document.querySelectorAll('#s1-film .hall3d-pin > span')].filter(el=>!el.hidden && el.getClientRects().length)
        .map(el=>el.textContent);
    },1/fps);
    assert.ok(mark.includes('?'),'native challenge marker');
    await page.screenshot({path:path.join(frames,'0177a-'+n+'.jpg'),type:'jpeg',quality:90});
    if (n===2) {
      const name='02b-原生问号';
      await page.screenshot({path:path.join(out,name+'.png')});
      evidenceFrames[name]={filmSeconds:(178+n)/fps,source:'probe/debate.jsonl',motion:'reduce',marker:'?'};
    }
  }
  assert.deepEqual(errors,[]);
  python('encode.py',frames,path.join(out,'工作室回放.mp4'),String(fps));
  fs.writeFileSync(path.join(out,'回放帧.json'),JSON.stringify({fps,seconds:67,lang,debate:metrics,receipt,keyframes:evidenceFrames},null,2));
  console.log('PASS Qt replay '+JSON.stringify(metrics)+'; 402 video frames / 5 keyframes');
};
