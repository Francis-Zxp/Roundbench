const assert = require('node:assert/strict');

module.exports = async function refinementCases({run, open, json}) {
  await run('长话题批量收起，59 轮的布局次数和三轮同阶', async () => {
    const {page} = await open();
    const source = await page.evaluate(() => ({
      clamp:clampBubbles.toString(), escape:esc.toString(), lines:CLAMP_LINES, expand:tr('panel.chat.expand'), chevron:SVG.chevDown
    }));
    // 用面板的原函数量同步重排。独立文档排除额度、时钟和其他页面轮询引发的布局。
    await page.goto('about:blank');
    await page.setContent('<style>.bubble-body{line-height:24px}.bubble-body.clamp{max-height:var(--clampH);overflow:hidden}</style>');
    await page.addScriptTag({content:'const CLAMP_LINES='+source.lines+', esc='+source.escape+', SVG='+JSON.stringify({chevDown:source.chevron})
      +', tr=()=>'+JSON.stringify(source.expand)+';\n'+source.clamp});
    const client = await page.createCDPSession();
    await client.send('Performance.enable');
    const layouts = async () => (await client.send('Performance.getMetrics')).metrics.find(m => m.name === 'LayoutCount').value;
    const cost = async n => {
      await page.evaluate(n => {
        const box = document.createElement('section');
        box.id = 'layout-fixture'; box.style.cssText = 'position:fixed;left:-2000px;width:450px';
        const body = '<div class="bubble"><div class="bubble-body">' + '长话题回归。<br>'.repeat(30) + '</div><div class="bubble-foot"></div></div>';
        box.innerHTML = ('<div class="turn">' + body + body + '</div>').repeat(n);
        document.body.append(box); void box.offsetHeight;
      }, n);
      const before = await layouts();
      const count = await page.evaluate(() => {
        const el = document.querySelector('#layout-fixture'); clampBubbles(el, null, new Map()); void el.offsetHeight;
        return el.querySelectorAll('.bubble-body.clamp').length;
      });
      assert.equal(count, n * 2);
      const delta = await layouts() - before;
      await page.$eval('#layout-fixture', el => el.remove());
      return delta;
    };
    const small = await cost(3), long = await cost(59);
    assert.ok(long <= small + 3 && long <= 6, JSON.stringify({small,long}));
    console.log('Qt LayoutCount · 3 / 59 rounds:', small, '/', long);
    await client.detach();
  });

  await run('rAF 没有回调时，两次更新只绘制一次并恢复页面', async () => {
    const {page} = await open();
    const result = await page.evaluate(async () => {
      await new Promise(requestAnimationFrame);
      const frame = window.requestAnimationFrame, render = renderAll;
      let requested = 0, drawn = 0;
      try {
        window.requestAnimationFrame = () => { requested++; return 123456; };
        renderAll = () => { drawn++; render(); };
        LIVE_SIG = ''; document.querySelector('#now').replaceChildren();
        scheduleRender(); scheduleRender();
        await new Promise(resolve => setTimeout(resolve, 800));
        return [requested >= 1, drawn, document.querySelector('#now').textContent.trim()];
      } finally { window.requestAnimationFrame = frame; renderAll = render; }
    });
    assert.deepEqual(result, [true,1,'现在空闲']);
  });

  for (const mobile of [false, true]) await run((mobile ? '触屏更多' : '鼠标与键盘') + ' · 气泡底部和统计布局', async () => {
    const {page} = await open('', {mobile, gallery:true});
    if (mobile) await page.click('#goHome');
    await page.waitForSelector('[data-ov=stats]');
    await page.waitForFunction(() => getComputedStyle(document.querySelector('#pane')).transform === 'none');
    await page.click('[data-ov=stats]');
    await page.waitForSelector('.ov4-n');
    const counts = await page.$$eval('.ov4-n', els => {
      const rows = new Map();
      for (const el of els){ const y = Math.round(el.getBoundingClientRect().top); rows.set(y, (rows.get(y)||0)+1); }
      return [...rows.values()];
    });
    assert.deepEqual(counts, mobile ? [2,2,1] : [5]);
    assert.deepEqual(await page.$$eval('[data-ov]', els => els.map(el => [el.dataset.ov, el.getAttribute('aria-pressed')])), [['feed','false'],['stats','true']]);
    await page.waitForSelector('[data-iso] svg text');
    assert.doesNotMatch(await page.$eval('[data-iso]', el=>el.textContent), /undefined|Invalid Date/);
    const topic = await page.evaluate(() => [...M.topics.values()].find(t => t.name === '小车装配实验').key);
    await page.evaluate(key => select({type:'topic',key,pk:''},true),topic);
    await page.waitForSelector('.turn .msg-ai .ask-again');
    const earlier = await page.$('.msg-ai .bubble-foot:has(.ask-quiet)'), last = await page.$('.turn:not(:has(~ .turn)) .msg-ai .bubble-foot');
    assert.ok(earlier && last && await last.$('.ask-again:not(.ask-quiet)'));
    assert.equal(await page.$('.result-actions .ask-again'), null);
    await earlier.evaluate(el => el.scrollIntoView({block:'center',behavior:'instant'}));
    const id=await earlier.evaluate(el=>el.closest('.turn').dataset.rid);
    const foot='.turn[data-rid="'+id+'"] .msg-ai .bubble-foot';
    const timeX = () => page.$eval(foot+' time', el => el.closest('.bubble-foot').getBoundingClientRect().right - el.getBoundingClientRect().right);
    const x = await timeX();
    if (mobile) {
      const menu=foot+' .turn-more summary', action=foot+' .turn-more[open] .ask-again';
      const point=await page.waitForFunction(async sel=>{
        const el=document.querySelector(sel); if(!el) return false;
        const moving=document.getAnimations().filter(a=>a.effect?.target?.contains(el) && a.effect.getTiming().iterations!==Infinity);
        await Promise.all(moving.map(a=>a.finished.catch(()=>{})));
        const first=el.getBoundingClientRect();
        await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
        const r=el.getBoundingClientRect(), x=r.x+r.width/2, y=r.y+r.height/2;
        return Math.abs(first.x-r.x)<.1 && Math.abs(first.y-r.y)<.1 && el.contains(document.elementFromPoint(x,y)) && {x,y};
      },{},menu);
      const {x:tapX,y:tapY}=await point.jsonValue(); await page.touchscreen.tap(tapX,tapY);
      await page.waitForSelector(action,{visible:true});
      await page.evaluate(()=>{PANE_SIG=''; renderPane(true);});
      assert.ok(await page.$(action));
      assert.ok(await page.$('#pbd .result-actions [data-act=handoff]'));
    } else {
      const btn = await earlier.$('.ask-quiet');
      await page.mouse.move(1,1);
      assert.equal(await btn.evaluate(el => getComputedStyle(el).opacity), '0');
      await earlier.hover(); assert.equal(await btn.evaluate(el => getComputedStyle(el).opacity), '1');
      await page.mouse.move(1,1); await btn.focus();
      assert.equal(await btn.evaluate(el => getComputedStyle(el).opacity), '1');
    }
    const after = await timeX(); assert.ok(Math.abs(x) < 1 && Math.abs(x - after) < 1, JSON.stringify({x,after}));
    for (const [type,selector,property] of [['flow','.dv4-brush','marginLeft'],['stars','.dv4-key','paddingLeft']]) {
      await page.evaluate(type=>select({type},true),type); await page.waitForSelector(selector);
      assert.equal(await page.$eval(selector,(el,prop)=>getComputedStyle(el)[prop],property),mobile ? '14px' : '24px');
    }
  });

  await run('同话题排队轮保留自己的提问，并随人数、语言、开跑一起更新', async () => {
    const {page} = await open('', {queue:true});
    const row = await page.evaluate(() => {
      const r = M.running.find(r => r.queue); select({type:'topic',key:r._tk,pk:r._pk},true);
      return {id:r.id, question:r.title};
    });
    const turn = '.turn[data-rid="' + row.id + '"]';
    await page.waitForSelector(turn + ' .typing-t');
    assert.equal(await page.$eval(turn+' .msg-me .bubble-body', el=>el.innerText.trim()),row.question);
    for (const [lang,n,word] of [['zh',1,'排队 · 前面 1 个'],['en',3,'Queued · 3 ahead'],['ko',0,'대기 중']]){
      await page.evaluate(({id,lang,n}) => {D.jobs.find(r=>r.id===id).queue={ahead:n}; setLang(lang); renderAll();}, {id:row.id,lang,n});
      await page.waitForFunction((turn,word)=>document.querySelector(turn+' .typing-t')?.textContent===word,{},turn,word);
      assert.equal(await page.evaluate(id=>hallState().jobs.find(j=>j.id===id).queue.ahead,row.id),n);
    }
    await page.evaluate(id => {const r=D.jobs.find(r=>r.id===id);r.state='running';delete r.queue;renderAll();},row.id);
    assert.equal(await page.evaluate(id=>hallState().jobs.find(j=>j.id===id).state,row.id),'running');
    await page.waitForFunction(turn=>!document.querySelector(turn+' .typing-t')?.textContent.includes('대기 중'),{},turn);
  });

  await run('排队墙、手里的便签、议题卡与回桌共用同一条任务', async () => {
    const {page} = await open('#studio=1', {queue:true});
    await page.emulateMediaFeatures([{name:'prefers-reduced-motion',value:'reduce'}]);
    await page.waitForFunction(() => HALL?.debugState().some(c=>c.id==='codex' && c.goal?.startsWith('queue:') && c.prop==='note'), {timeout:30000});
    const queued = await page.evaluate(()=>M.running.find(r=>r.queue).id);
    const card = '.hall3d-board-controls button[data-job="'+queued+'"]';
    assert.match(await page.$eval(card,b=>b.textContent), /排队 · 前面 1 个/);
    const links=await page.$$eval('.cast[data-eng="codex"] .office-link',list=>list.map(el=>el.title));
    assert.equal(new Set(links).size,2);
    await page.waitForFunction(()=>performance.getEntriesByName('hall:first-frame').length,{timeout:30000});   // 着色器还在编译时小屋不走帧，议题板不会换
    await page.evaluate(id=>{const r=D.jobs.find(r=>r.id===id);r.queue.ahead=0;renderAll();HALL.update();},queued);
    await page.waitForFunction(sel=>/排队( · 前面 0 个)?$/.test(document.querySelector(sel)?.textContent.trim()||''),{},card);
    await page.evaluate(id=>{const r=D.jobs.find(r=>r.id===id);r.state='running';delete r.queue;renderAll();HALL.update();},queued);
    await page.waitForFunction(()=>HALL.debugState().some(c=>c.id==='codex' && c.goal==='seat' && !c.prop),{timeout:20000});
  });

  await run('工作室结果标签避开已有的人脸、灯具与其他标签后保持原位', async () => {
    const {page}=await open();
    const positions=await page.evaluate(async () => {
      const {labelPosition}=await import('/面板素材/场景/对话线.js');
      const anchor={cx:150,cy:120}, fixture=[{x0:130,x1:170,y0:76,y1:122}];
      const place=(taken,previous)=>labelPosition(anchor,72,20,taken,320,200,previous,0,true);
      const centered=place([],null), available=[...fixture], first=place(available,null), second=place(available,null);
      return [centered,first,second,place([...fixture],first.index)];
    });
    const [centered,a,b,steady]=positions; assert.equal(centered.x,150); assert.ok(a && b);
    assert.notDeepEqual([a.x,a.y],[b.x,b.y]); assert.deepEqual(a,steady);
    for (const p of [a,b]) assert.ok(p.x+36<=130 || p.x-36>=170 || p.y+10<=76 || p.y-10>=122);
  });

  await run('完成瞬间和冷启动的工作室都取得同一份终态证据', async () => {
    const {page}=await open();
    const data=await page.evaluate(()=>{
      const r=[...M.recs.values()].find(r=>r.kind==='debate');
      Object.assign(r,{title:'本轮题名',thread:'所属话题',state:'done',finished:new Date().toISOString(),
        verify_counts:{verified:3,doubtful:1,missing:0}});
      M.latest=r;
      const state=hallState();
      return [state.finished.find(x=>x.id===r.id),state.recent];
    });
    for(const r of data){assert.equal(r.title,'本轮题名');assert.equal(r.thread,'所属话题');
      assert.deepEqual(r.verifyCounts,{verified:3,doubtful:1,missing:0});assert.ok(r.mod && r.engines.length>=2);}
  });

  await run('再问预览失败可重读，材料标签区分缺失，编辑后按来源提交', async () => {
    let previews=0, sent, ref;
    const {page}=await open('',{route:(p,method,req,url)=>{
      if(p==='/api/ask-preview'){
        previews++; ref=url.searchParams.get('ref');
        return previews===1 ? json({error:'fixture'},503) : json({ok:true,files:['表.md'],dirs:['参考'],thread:'装配',target:'claude',web:true,missing:['旧图.pdf']});
      }
      if(p==='/api/ask' && method==='POST'){sent=JSON.parse(req.postData());return json({ok:true,id:ref,missing:['旧图.pdf']});}
    }});
    await page.evaluate(()=>openRecord([...M.recs.values()].find(r=>r.kind==='ask' && !r.thread).id,true));
    await page.locator('.bubble-foot .ask-again').click();
    await page.waitForSelector('#askMaterials button');assert.ok(await page.$eval('#mOk',b=>b.disabled));
    await page.$eval('#selPrompt',ta=>{ta.value='新问题';});
    await page.click('#askMaterials button');await page.waitForSelector('#askMaterials s');
    assert.deepEqual(await page.$$eval('#askMaterials .material-chip',ns=>ns.map(n=>n.textContent.replace(/^#/,''))),['表.md','参考','装配','旧图.pdf']);
    assert.ok(await page.$('#askMaterials .material-chip:has(s) svg'));
    await page.click('#mOk'); await page.waitForFunction(()=>document.querySelector('#modal').hidden);
    assert.ok(sent.request_id && sent.again);assert.equal(sent.ref,ref);assert.equal(sent.prompt,'新问题');assert.equal(previews,2);
  });
};
