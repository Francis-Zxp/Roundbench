const assert = require('node:assert/strict');
const path = require('node:path');

module.exports = async ({run, open, json, root}) => {
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
  const js = (variable, value) => ({contentType:'application/javascript', body:'window.' + variable + ' = ' + JSON.stringify(value) + ';'});
  const entry = (key, value) => ({contentType:'application/javascript', body:'(window.COUNCIL_VIEW ||= {})[' + JSON.stringify(key) + '] = ' + JSON.stringify(value) + ';'});
  const id = '20261205-120000-问-测试';
  const rec = {id, kind:'ask', state:'done', title:'卡扣复核', engines:['claude'], labels:['Claude'], result_version:'v2', u:1,
    started:'2026-12-05 12:00:00', finished:'2026-12-05 12:00:10', origin:{app:'Codex',id:'test',title:'积木演示'}};
  const single = (record, view, extra) => async (p, method, request, url) => {
    const override = await extra?.(p, method, request, url);
    if (override) return override;
    const base = {generated:record.started, version:'fixture', records_total:1};
    if (p === '/面板数据.js') return js('COUNCIL_DATA',{...base,jobs:[record],threads:[]});
    if (p === '/面板索引.js') return js('COUNCIL_INDEX',{...base,records:[record],topics:[],kept:{}});
    if (p.endsWith('/view.js')) return entry(record.id,{...record,...view});
  };
  await run('F1 A2-02 答案滚入手机可见区才签收版本', async () => {
    const receipts = [];
    const route = single(rec,{question:Array(86).fill('这一行是提问。').join('\n\n'),answer:'可签收的结果'},(p,m,r) => {
      if (p === '/api/seen') {const b=JSON.parse(r.postData()); receipts.push(b); return json({ok:true,confirmed:b.ids});}
    });
    const {page} = await open('#record='+id,{w:360,h:480,route,expectedRecords:1});
    await page.waitForSelector('.msg-ai .bubble-body');
    assert.ok(await page.$eval('.msg-ai .bubble-body', e => e.getBoundingClientRect().top >= innerHeight));
    await delay(650); assert.equal(receipts.length,0);
    await page.$eval('.msg-ai .bubble-body', e => e.scrollIntoView({block:'center'}));
    await page.waitForFunction(() => delivered.size > 0);
    assert.deepEqual(receipts.map(r=>r.versions),[{[id]:'v2'}]);
  });
  await run('F1 A2-04 第二处相同选文的上下文', async () => {
    const {page} = await open('#record='+id,{expectedRecords:1,route:single(rec,{question:'Q',answer:'First context. repeated phrase. '+ 'x'.repeat(680)+'\n\nSecond context. repeated phrase.'})});
    await page.waitForSelector('.msg-ai .bubble-body p:nth-child(2)');
    const ctx=await page.evaluate(() => {
      const n=document.querySelector('.msg-ai p:nth-child(2)').firstChild, r=document.createRange();
      r.setStart(n,n.textContent.indexOf('repeated')); r.setEnd(n,n.textContent.length);
      const s=getSelection();s.removeAllRanges();s.addRange(r);showSel(selInfo());return SELCTX.ctx;
    });
    assert.match(ctx,/Second context/);assert.doesNotMatch(ctx,/First context/);
  });
  await run('F1 A2-05 刷新前段长答保住阅读锚点',async () => {
    const {page}=await open('');
    await page.evaluate(()=>select({type:'topic',key:[...M.topics.values()].find(t=>t.turns===14).key},true));
    await page.waitForSelector('.turn[data-rid] .msg-ai');
    const drift=await page.evaluate(async () => {
      const b=document.querySelector('#pbd'), turns=b.querySelectorAll('.turn[data-rid]'), id=turns[7].dataset.rid;
      const offset=()=>b.querySelector('.turn[data-rid="'+id+'"]').getBoundingClientRect().top-b.getBoundingClientRect().top;
      b.scrollTop+=offset()-12;const before=offset(), data=window.COUNCIL_THREAD[SEL.key];
      // Questions are expanded in a topic. Increase the height of an earlier real turn.
      const prior=turns[2].dataset.rid, rec=M.recs.get(prior), question=rec.title;
      const updated={...data,md:data.md.replace(question+'\n',question+'\n\n'+('新行\n\n').repeat(55))};
      window.COUNCIL_THREAD[SEL.key]=updated;OPEN.rsig=null;paneTopic();
      return Math.abs(offset()-before);
    });assert.ok(drift<8,'阅读锚点漂移 '+drift+' px');
  });
  await run('F1 A2-06 慢索引旧话题深链', async () => {
    const record={...rec,thread:'旧话题',thread_key:'old'}, topic={key:'old',name:'旧话题',file:'话题/old.view.js',turns:1};
    const base={generated:rec.started,records_total:1};
    const route=single(record,{question:rec.title,answer:'旧轮全文'},async p=>{
      if(p==='/面板数据.js')return js('COUNCIL_DATA',{...base,jobs:[],threads:[]});
      if(p==='/面板索引.js'){await delay(1100);return js('COUNCIL_INDEX',{...base,records:[record],topics:[topic]});}
      if(p==='/话题/old.view.js')return {contentType:'application/javascript',body:'(window.COUNCIL_THREAD ||= {})["old"] = '+JSON.stringify({name:topic.name,md:'## '+rec.finished+' · Codex → Claude\n\n'+rec.title+'\n\n### 回复\n\n旧轮全文'})+';'};
    });
    const {page}=await open('#job='+id,{route,expectedRecords:1});await delay(200);
    assert.deepEqual(await page.evaluate(()=>[SEL.type,SEL.focus]),['topic',id]);
  });
  await run('F1 A2-07 300 轮交接只补读缺失的材料',async()=>{
    const {sample,options}=require('./e4_sample.cjs'), f=sample({large:true});
    for(const [i,turn] of f.topicView.turns.entries()){
      const record=f.records[i];record.project_dir='D:/装配';turn.result_version=record.result_version;
    }
    const reads=[];
    const {page}=await open('#thread=light-0',options(f,{route:p=>{if(p.endsWith('/view.js'))reads.push(p);}}));
    await page.waitForSelector('.turn[data-rid]');const initial=reads.length;
    await page.evaluate(()=>handoffSelected('topic'));await page.waitForSelector('#handoffDraft');
    assert.equal(await page.$eval('#handoffFolder',el=>el.value),'D:/装配');assert.equal(reads.length-initial,0);
  });
  await run('F1 A2-11 滑块释放立即提交最终值',async()=>{
    const saved=[];
    const {page}=await open('',{route:(p,m,r)=>{if(p==='/api/settings'){saved.push(JSON.parse(r.postData()).patch.panel);return json({ok:true});}}});
    await page.click('#btnSet');await page.waitForSelector('#sBody input[type=range]');
    await page.$eval('#sBody input[type=range]', el=>{el.value=120;el.dispatchEvent(new Event('input'));el.dispatchEvent(new Event('change'));});
    await delay(45);await page.goto('about:blank');await delay(250);
    assert.equal(saved.length,1);assert.ok(Object.values(saved[0]).includes(120));
  });
  await run('F1 A2-12 单项损坏的偏好不影响启动及其他偏好', async()=>{
    const {page}=await open('',{init:()=>{localStorage.setItem('council.exp','{}');localStorage.setItem('council.coll','["valid"]');
      sessionStorage.setItem('council.read','{}');sessionStorage.setItem('council.delivered','false');sessionStorage.setItem('council.seenQ','[42]');}});
    assert.deepEqual(await page.evaluate(()=>[[...EXP],[...COLL],seenQ.size,READ.size]),[[],['valid'],0,0]);
  });
  await run('F1 A2-13 手机详情的搜索快捷键显示搜索框',async()=>{
    const {page}=await open('#record='+id,{mobile:true,theme:'glass',expectedRecords:1,route:single(rec,{question:'问题',answer:'结果'})});
    await page.waitForSelector('.msg-ai');await page.keyboard.down('Control');await page.keyboard.press('k');await page.keyboard.up('Control');await delay(350);
    assert.ok(await page.$eval('#q',el=>{const r=el.getBoundingClientRect();return document.activeElement===el&&document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===el;}));
  });
  await run('F1 A2-14 空节奏视图收到首场会商',async()=>{
    let running=false;
    const {page}=await open('#studio=1',{empty:true,init:()=>localStorage.setItem('council.studioMode','"rhythm"'),
      route:p=>p==='/面板数据.js' && running ? js('COUNCIL_DATA',{generated:rec.started,jobs:[{...rec,state:'running'}],threads:[]}) : null});
    await page.waitForSelector('#rhHost .et');assert.equal(await page.$('.rh-play'),null);   // 还没有会商：空桌，不画空轨道
    running=true;await page.evaluate(()=>refreshNow());
    await page.waitForSelector('.rh-chip.on[data-id^="live:"]',{timeout:4800});assert.equal(await page.$('.et'),null);
  });
  await run('F1 A2-15 排队只属于发起人',async()=>{
    const {page}=await open('',{expectedRecords:1,route:single({...rec,state:'queued',asker:'codex',queue:{ahead:1}}, {})});
    assert.deepEqual(await page.evaluate(()=>{stageStates();return [studioStates.codex.st,studioStates.claude.st];}),['wait','idle']);
  });
  await run('F1 A2-17 WebGL 建立失败后可进入节奏视图',async()=>{
    const {page}=await open('#studio=1',{init:()=>{const get=HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext=function(type,...args){return type.includes('webgl')?null:get.call(this,type,...args);};}});
    await page.waitForSelector('#hallHost [data-mode=rhythm]',{timeout:4500});
    assert.equal(await page.$('#hallHost canvas'),null);
    await page.click('#hallHost [data-mode=rhythm]');await page.waitForSelector('.rh-chips');
  });
  await run('F1 A2-21 空星图单位变换与缩放禁用',async()=>{
    /* 一条记录都没有：和别的页一样是空桌，没有空的图，也没有缩放按钮 */
    const first=await open('#view=stars',{empty:true});await first.page.waitForSelector('#pbd .et');
    assert.deepEqual(await first.page.evaluate(()=>[!!document.querySelector('.dv4-stars'),document.querySelectorAll('[data-z]').length]),[false,0]);
    const none=await first.page.evaluate(async()=>{await loadStats(true);return JSON.stringify(STATS);});
    assert.equal(JSON.parse(none).records.length,0);
    /* 第一场还在跑：有记录，统计里还没有点。这张空星图的坐标和缩放都要是好的 */
    const {page,errors}=await open('#view=stars',{expectedRecords:1,route:single({...rec,state:'running'},{},p=>p==='/面板统计.js' ? {contentType:'application/javascript',body:'window.COUNCIL_STATS = '+none+';'} : null)});
    await page.waitForFunction(()=>document.querySelector('.dv4-stars g[transform]'));
    const values=await page.evaluate(()=>[document.querySelector('.dv4-stars g').getAttribute('transform'),document.querySelectorAll('[data-z]').length>0,[...document.querySelectorAll('[data-z]')].every(x=>x.disabled)]);
    assert.deepEqual(values,['translate(0,0) scale(1)',true,true]);
    /* 正看着图时记录被删光，再来新的一场：图要重新画出来 */
    await page.evaluate(()=>{window.keep=[D.jobs,X.records];D.jobs=[];X.records=[];renderAll();});await page.waitForSelector('#pbd .et');
    await page.evaluate(()=>{[D.jobs,X.records]=window.keep;renderAll();});await page.waitForSelector('#dvHost .dv4-stars');assert.equal(await page.$('.et'),null);
    assert.deepEqual(errors,[]);
  });
  await run('F1 A2-25 档案柜随记录更新',async()=>{
    const {page}=await open('#studio=1',{empty:true});await page.waitForFunction(()=>HALL?.update);
    const result=await page.evaluate(r=>{D.jobs=[r];renderAll();HALL.update();return document.querySelector('#hallHost').textContent;},rec);
    assert.match(result,/1 条记录/);
  });
  await run('F1 A2-27 首个任务运行中不出现空库提示',async()=>{
    const {page}=await open('',{expectedRecords:1,route:single({...rec,state:'running'}, {})});
    await page.waitForSelector('#ovLive .ovl');   // 空白提示不在 .ov-recent 里了：看整页
    assert.equal(await page.$('#pane .et'),null);assert.doesNotMatch(await page.$eval('#pane',el=>el.textContent),/还没有会商/);
  });
};
