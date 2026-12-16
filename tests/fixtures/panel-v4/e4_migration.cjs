const assert = require('node:assert/strict');
const {sample,options} = require('./e4_sample.cjs');

module.exports = async function migration({run,open,json}){
  await run('旧客户端提示、转发恢复、统一额度与接手进度按当前语言显示',async()=>{
    const f=sample(), actions=[];
    f.data.codex_weekly_used=99;
    const {page}=await open('',options(f,{route:(p,m,r)=>{
      if(p==='/api/remote' && m==='POST'){actions.push(JSON.parse(r.postData()));return json({ok:true,enabled:true,url:'https://council.invalid',owner:'fixture'});}
    }}));
    await page.waitForSelector('#quota [data-quota=codex]');
    assert.equal(await page.$eval('#quota [data-quota=codex] .num',e=>e.textContent),'63%');
    const texts=await page.evaluate(()=>{
      const debate=[...M.recs.values()].find(r=>r.kind==='debate');
      return ['en','ko','zh'].map(l=>{
        setLang(l);setLive();
        return [document.querySelector('#staleClients').title, moderatorProgress(debate,'主持人总结中',{stage:'summary'})];
      });
    });
    for(const [hint,progress] of texts){assert.ok(hint.includes('2.5.0'));assert.match(progress,/Claude/);assert.match(progress,/Antigravity/);}
    assert.match(texts[0][0],/restart/i);assert.match(texts[1][0],/다시|재시작/);assert.match(texts[2][0],/重启/);
    assert.equal(await page.evaluate(()=>{D.stale_clients=[];setLive();return document.querySelector('#staleClients').hidden;}),true);
    await page.click('#btnSet');await page.waitForSelector('#rmRestore');
    assert.match(await page.$eval('#remoteBox',e=>e.textContent),/转发已失效.*恢复/);
    assert.equal(await page.$eval('#settingsQuota [data-quota=codex] .num',e=>e.textContent),'63%');
    await page.locator('#rmRestore').click(); await page.waitForSelector('#rmCopy');
    assert.deepEqual(actions,[{on:true}]);
  });

  await run('旧版设置：五个小窗位置单选并回读，文件夹独立，扫描按需分类与重扫',async()=>{
    let scans=0;const opens=[],patches=[];
    const current={panel:{taskbar:'auto'},claude:{model:'sample',effort:'high'}}, choices={claude:[{id:'sample',efforts:['high']}]};
    const {page}=await open('',{route:(p,m,r)=>{
      if(p==='/api/open'){opens.push(JSON.parse(r.postData()));return json({ok:true});}
      if(p==='/api/options') return json({current,options:choices});
      if(p==='/api/storage'){const zero={n:0,bytes:0};return json({records:zero,topics:zero,codex_sessions:zero,claude_sessions:zero});}
      if(p==='/api/settings'){const body=JSON.parse(r.postData());patches.push(body);Object.assign(current.panel,body.patch.panel);return json({ok:true,current});}
      if(p==='/api/tools') return json({tools:[{id:'codex',name:'Codex',installed:true,can_ask:true,supported:true},
        {id:'cursor',name:'Cursor',installed:true,can_ask:false},{id:'gemini',name:'Gemini CLI',installed:++scans>1,can_ask:false}]});
    }});
    assert.equal(scans,0);await page.click('#btnSet');await page.waitForSelector('#toolsBox li');
    const found=()=>page.$$eval('#toolsBox li',els=>els.map(e=>e.textContent));
    assert.deepEqual((await found()).map(t=>t.split(' · ')[0]),['Codex已接入','Cursor已发现']);
    assert.match(await page.$eval('#toolsBox details',e=>e.textContent),/未找到.*1.*Gemini CLI/);
    await page.locator('#toolsRefresh').click();await page.waitForFunction(()=>document.querySelectorAll('#toolsBox li').length===3);
    assert.match((await found())[2],/Gemini CLI已发现/);assert.equal(scans,2);
    const group='[data-key=widget_position]';
    for(const position of ['left','right','top','bottom','taskbar']){
      await page.locator(group+' [data-v='+position+']').click();
      await page.waitForSelector(group+' [aria-pressed=true][data-v='+position+']');
      assert.deepEqual(patches.at(-1),{patch:{panel:{widget_position:position}}});
      await page.click('#sClose');await page.click('#btnSet');await page.waitForSelector(group+' [aria-pressed=true][data-v='+position+']');
      assert.equal(await page.$$eval(group+' [aria-pressed=false]',ns=>ns.length),4);
    }
    await page.locator('#openHomeFolder').click();await page.click('#sClose');await page.click('#goHome');
    assert.deepEqual(opens,[{}]);assert.equal(await page.evaluate(()=>SEL.type),'home');assert.equal(patches.length,5);
  });

  await run('旧版交接草稿显式目录、特殊字符与长手改稿；工作室按成员打开相应记录',async()=>{
    const f=sample({work:true}), active=f.records[5];
    active.asker='codex'; active.source='Codex';
    const {page}=await open('#studio=1',options(f));
    await page.waitForSelector('#hallCast [data-eng=codex] .office-link');
    assert.match(await page.$eval('#hallCast [data-eng=codex]',e=>e.innerText),/Claude/);
    assert.equal(await page.$('#hallCast [data-eng=antigravity] .office-link'),null);
    await page.locator('#hallCast [data-eng=codex] .office-link').click();
    await page.waitForFunction(id=>SEL.type==='rec' && SEL.key===id,{},active.id);
    await page.evaluate(id=>openRecord(id,true),f.records[2].id);
    await page.waitForSelector('.msg-ai table'); await page.evaluate(()=>handoffSelected());
    await page.waitForSelector('#handoffDraft');await page.click('.ho-tg [data-e=claude]');
    await page.waitForFunction(()=>!!document.querySelector('#handoffOpen')?.getAttribute('href'));
    const input=(selector,value)=>page.$eval(selector,(e,t)=>{e.value=t;e.dispatchEvent(new Event('input',{bubbles:true}));},value);
    const url=()=>page.$eval('#handoffOpen',a=>a.getAttribute('href'));
    await input('#handoffDraft','编辑 & #');
    const draft=new URL(await url()).searchParams.get('q').split('\n\n');
    assert.ok(draft[0].includes('council_topic(topic='+JSON.stringify(f.topics[0].name)+')'));
    assert.deepEqual(draft.slice(1),['编辑 & #']);
    assert.equal(new URL(await url()).searchParams.has('folder'),false);
    await input('#handoffFolder','相对目录');assert.equal(await url(),null);
    await input('#handoffFolder','D:\\研究 & 记录');assert.equal(new URL(await url()).searchParams.get('folder'),'D:\\研究 & 记录');
    await input('#handoffDraft','长'.repeat(15000));assert.equal(await url(),null);
    assert.equal(await page.$eval('#handoffSave',b=>b.disabled),false);
  });

  await run('缺少话题文件时从单轮返回对应行；错误详情补齐版本才签收',async()=>{
    const f=sample(), failed=f.records[4], legacy=f.records[5], oldTopic='旧装配记录';
    legacy.thread=oldTopic;
    for(const r of f.records.slice(6,11)) r.thread=oldTopic;
    Object.assign(failed,{state:'error',error:'缺少输入材料',u:1});
    const detail=f.details.get(failed.id);
    Object.assign(detail,{state:'error',error:failed.error,answer:''});
    f.topicView.md=f.topicView.md.slice(0,f.topicView.md.lastIndexOf('## '+failed.finished)).trim();
    f.topicView.turns.pop();
    let reads=0, ready=false;const seen=[];
    const {page}=await open('',options(f,{route:(p,m,r)=>{
      if(p.endsWith('/'+failed.id+'/view.js')){
        reads++;
        const view=ready?detail:{...detail,result_version:'previous'};
        return {status:200,contentType:'text/javascript; charset=utf-8',body:'window.COUNCIL_VIEW['+JSON.stringify(failed.id)+'] = '+JSON.stringify(view)+';'};
      }
      if(p==='/api/seen' && m==='POST'){const ids=JSON.parse(r.postData()).ids;seen.push(...ids);return json({ok:true,confirmed:ids});}
    }}));
    await page.evaluate(id=>openRecord(id,true),legacy.id); await page.waitForSelector('[data-act=record-topic]');
    await page.type('#q','不在这个话题里');await page.waitForFunction(()=>Q==='不在这个话题里');
    await page.click('[data-act=record-topic]');
    await page.waitForFunction(id=>document.querySelector('#pbd .rowlist .hit')?.dataset.key==='r:'+id,{},legacy.id);
    assert.equal(await page.$eval('#navlist .it.cur',e=>e.dataset.key),'t:n:'+oldTopic);
    await page.evaluate(id=>select({type:'topic',key:'light-0',focus:id},true),failed.id);
    await page.waitForSelector('.turn.hit .fail-t'); await page.$eval('.turn.hit .fail-t',e=>e.scrollIntoView({block:'center'}));
    await page.waitForFunction(id=>window.COUNCIL_VIEW?.[id]?.result_version==='previous' && entryRequests.size===0,{},failed.id);
    assert.ok(reads>=2);assert.ok(!seen.includes(failed.id));
    ready=true;await page.evaluate(()=>watchTopicResults());
    await page.waitForFunction(id=>delivered.has(readKey(M.recs.get(id))),{},failed.id);
    assert.equal(seen.filter(id=>id===failed.id).length,1);
  });

  await run('旧版异常筛选只保留最新异常；旧额度保留最紧窗口与重置等待',async()=>{
    const f=sample(), now=Date.now()/1000;
    f.records[0].state='error';f.records[5].state='running';f.records[5].stale_reason='timeout';
    delete f.data.quota_view; f.data.codex_quota={used:12,sampled_ts:now,resets_at:now+1000,five_hour:{used:93,sampled_ts:now,resets_at:now+100}};
    const {page}=await open('',options(f,{mobile:true}));
    const sel='#quota [data-quota=codex]';
    assert.equal(await page.$eval(sel+' .num',e=>e.textContent),'7%');
    assert.match(await page.$eval(sel,e=>e.textContent),/88%/);
    const expired=await page.evaluate(()=>{D.codex_quota={used:0,reset_passed:true,resets_at:Date.now()/1000-10};D.codex_weekly_used=0;renderQuota();return document.querySelector('#quota [data-quota=codex]').textContent;});
    assert.match(expired,/等待新采样/);assert.doesNotMatch(expired,/100%/);
    await page.click('[data-f=issue]');await page.waitForSelector('#navlist .it');
    const rows=await page.$$eval('#navlist .it',ns=>ns.map(n=>n.textContent));
    assert.equal(rows.length,1); assert.match(rows[0],/待核实/);
    await page.click('#navlist .it');await page.waitForFunction(id=>SEL.key===id,{},f.records[5].id);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  });
};
