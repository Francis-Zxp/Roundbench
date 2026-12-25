const assert = require('node:assert/strict');

module.exports = async ({run, open, json}) => {
  const shortTopic = page => page.evaluate(() => {
    const topic = [...M.topics.values()].find(t => t.name === '短话题');
    const recs = topicRecs(topic.key);
    select({type:'topic', key:topic.key}, true);
    return {key:topic.key, ids:recs.map(r => r.id), titles:recs.map(r => r.title)};
  });
  const clickHandoff = async page => {
    await page.locator('#phd .handoff-entry').click();
    await page.waitForSelector('#handoffDraft', {visible:true});
  };
  await run('交接范围、点击导航和草稿恢复', async () => {
    const {page} = await open();
    const t = await shortTopic(page);
    await clickHandoff(page);
    assert.equal(await page.$eval('.ho-scope [aria-pressed=true]', b => b.dataset.scope), 'topic');
    await page.click('[data-close]');
    await page.evaluate(id => {
      document.hasFocus = () => false;
      applyNav({ts:Date.now()/1000, hash:'#job=' + encodeURIComponent(id)});
    }, t.ids[0]);
    assert.equal(await page.evaluate(() => SEL.focus || ''), '');
    await page.evaluate(id => applyNav({ts:NAV_TS+0.01, hash:'#job='+encodeURIComponent(id)+'&src=click'}), t.ids[0]);
    await page.waitForFunction(id => SEL.focus === id, {}, t.ids[0]);
    await clickHandoff(page);
    assert.equal(await page.$eval('.ho-scope [aria-pressed=true]', b => b.dataset.scope), 'turn');
    const brief = await page.$eval('#handoffDraft', b => b.value);
    assert.ok(brief.includes(t.titles[0]) && !brief.includes(t.titles[1]) && brief.includes('短话题'));
    const reading = await page.evaluate(() => {
      const d = document.querySelector('#handoffDraft');
      d.value += '\n'.repeat(40) + '手改保留'; d.dispatchEvent(new Event('input'));
      d.setSelectionRange(3,8); d.scrollTop = 32;
      applyNav({ts:NAV_TS+0.01, hash:'#view=flow&src=click'});
      applyNav({ts:NAV_TS+0.01, hash:'#studio=1'});
      return [d.selectionStart,d.selectionEnd,d.scrollTop];
    });
    assert.equal(await page.$eval('#handoffNav', b => b.hidden), false);
    await page.click('#handoffNav');
    await page.waitForFunction(() => SEL.type === 'flow' && document.querySelector('#modal').hidden);
    await page.evaluate(() => history.back());
    await page.waitForSelector('#handoffDraft', {visible:true});
    assert.equal(await page.evaluate(() => SEL.focus),t.ids[0]);
    assert.equal(await page.$eval('.ho-scope [aria-pressed=true]', b => b.dataset.scope), 'turn');
    assert.deepEqual(await page.$eval('#handoffDraft', d => [d.selectionStart,d.selectionEnd,d.scrollTop]),reading);
    assert.ok((await page.$eval('#handoffDraft', d => d.value)).endsWith('手改保留'));
    await page.click('[data-scope="topic"]');
    await page.waitForFunction(() => document.querySelector('[data-scope="topic"]')?.getAttribute('aria-pressed') === 'true');
    assert.ok((await page.$eval('#handoffDraft', d => d.value)).includes(t.titles[1]));
  });
  await run('Claude 话题指引进入最终链接，工具检测和手改正文决定文件交接内容', async () => {
    const {sample, options} = require('./e4_sample.cjs');
    const fixture = sample(), name = '讨论 "A" / 한글';
    const oldName = fixture.topics[0].name;
    fixture.topicView.name = fixture.topics[0].name = name;
    for (const record of fixture.records) if (record.thread === oldName) record.thread = name;
    let posted;
    const {page} = await open('', options(fixture,{route:(p,method,req) => {
      if (p !== '/api/handoff') return;
      if (method === 'GET') return json({preview:false,targets:[{id:'claude',ok:true},{id:'codex',ok:true,mcp:false}]});
      posted = JSON.parse(req.postData());
      return json({ok:true,how:'sent'});
    }}));
    await page.evaluate(key => select({type:'topic',key},true),fixture.topics[0].key);
    await page.waitForSelector('.turn .msg-ai .bubble-body');
    await clickHandoff(page);
    await page.click('.ho-tg [data-e=claude]');
    await page.waitForSelector('#handoffOpen[href]');
    const readCall = 'council_topic(topic=' + JSON.stringify(name) + ')';
    const linkText = async () => new URL(await page.$eval('#handoffOpen', b => b.href)).searchParams.get('q');
    const full = await linkText();
    assert.ok(full.split('\n')[0].includes(readCall));
    assert.equal(full.split(readCall).length, 2);
    await page.$eval('#handoffDraft', d => {d.value = 'edited task'; d.dispatchEvent(new Event('input'));});
    assert.ok((await linkText()).startsWith(full.split('\n')[0] + '\n\nedited task'));
    await page.$eval('#handoffDraft', d => {d.value = 'a'.repeat(12999); d.dispatchEvent(new Event('input'));});
    assert.equal(await page.$eval('#handoffOpen', a => a.hasAttribute('href')),false);
    await page.click('.ho-tg [data-e=codex]');
    await page.click('#handoffOpen');
    await page.waitForFunction(() => document.querySelector('#modal').hidden);
    assert.equal(posted.history_in_brief, false);
    assert.equal(posted.brief, 'a'.repeat(12999));
  });
  await run('交接目标手选、重新检测、焦点复查和复制失败', async () => {
    let opened = false, reads = 0, posts = 0, release;
    const first = new Promise(resolve => {release = resolve;});
    const {page} = await open('', {route:async (p, method) => {
      if (p !== '/api/handoff') return;
      if (method === 'POST'){ posts++; return json({ok:true, how:'opened', state:'draft'}); }
      if (++reads === 1) await first;
      return json({preview:false,targets:[{id:'claude',ok:true},{id:'codex',ok:true},
        {id:'antigravity',ok:opened,why:opened ? '' : 'closed'}]});
    }});
    await shortTopic(page); await clickHandoff(page);
    assert.deepEqual(await page.$eval('#handoffDraft',d=>[d.scrollTop,d.selectionStart]), [0,0]);
    await page.click('.ho-tg [data-e="antigravity"]');
    await page.evaluate(() => {
      const d=document.querySelector('#handoffDraft');
      d.value+=' 手编'; d.dispatchEvent(new Event('input')); d.setSelectionRange(6,6);
    });
    release();
    await page.waitForSelector('#handoffCheck', {visible:true});
    assert.equal(await page.$eval('#handoffDraft',d=>d.selectionStart),6);
    assert.equal(await page.$eval('#handoffOpen', b => b.getAttribute('aria-disabled')), 'true');
    await page.click('#handoffCheck');
    await page.waitForFunction(() => !document.querySelector('#handoffCheck').disabled);
    opened = true;
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await page.waitForFunction(() => document.querySelector('#handoffOpen').getAttribute('aria-disabled') === 'false');
    assert.equal(reads, 3); assert.equal(posts, 0);
    const edited = '用户手改交接正文';
    await page.evaluate(text => { const d=document.querySelector('#handoffDraft'); d.value=text; d.dispatchEvent(new Event('input')); }, edited);
    await page.click('#handoffOpen');
    await page.waitForFunction(() => document.querySelector('#handoffNote')?.textContent.includes('复制失败'));
    assert.equal(await page.$eval('#handoffDraft', d => d.value), edited);
    assert.equal(posts, 1);
  });
  await run('再问一次保留原题与回答者，超时按请求编号对账', async () => {
    let request, reads = 0, finished = false, posts = 0;
    const {page} = await open('', {route:(p, method, req, url) => {
      if (p === '/api/ask' && method === 'POST'){
        posts++; request = JSON.parse(req.postData()); return json({ok:false, code:'unconfirmed'},503);
      }
      if (p === '/api/request'){
        reads++; assert.equal(url.searchParams.get('id'), request.request_id);
        return json(finished ? {request_id:request.request_id,state:'done',result:{ok:true,id:request.ref}}
          : {request_id:request.request_id,state:'pending'});
      }
    }});
    const rec = await page.evaluate(() => {
      const r = [...M.recs.values()].find(r => r.kind === 'ask' && r.state === 'done' && !r._tk);
      select({type:'rec',key:r.id}, true); return {id:r.id, engine:r.engines[0]};
    });
    await page.waitForSelector('.ask-again', {visible:true});
    const question = await page.evaluate(id => window.COUNCIL_VIEW[id].question, rec.id);
    await page.click('.ask-again');
    await page.waitForSelector('#selPrompt', {visible:true});
    assert.equal(await page.$eval('#selPrompt', t => t.value), question);
    assert.equal(await page.$eval('.sel-targets [aria-checked=true]', b => b.dataset.e), rec.engine);
    await page.waitForFunction(() => !document.querySelector('#mOk').disabled);
    await page.type('#selPrompt', ' edited');
    await page.click('#mOk');
    await page.waitForFunction(() => document.querySelector('#mOk').textContent === tr('panel.write.check'));
    assert.equal(posts, 1); assert.equal(reads, 1); assert.equal(request.ref, rec.id);
    assert.equal(request.again, true); assert.equal(request.target, undefined); assert.ok(request.prompt.includes(' edited'));
    finished = true; await page.click('#mOk');
    await page.waitForFunction(() => document.querySelector('#modal').hidden);
    assert.equal(posts, 1); assert.equal(reads, 2);
  });
  await run('带回只预选唯一尚未交回的接手方，提交前可核对署名', async () => {
    let posted;
    const {page} = await open('', {route:(p,method,r) => {
      if (p === '/api/bring' && method === 'POST'){ posted=JSON.parse(r.postData()); return json({ok:true,topic:'短话题'}); }
    }});
    const t = await shortTopic(page);
    assert.deepEqual(await page.evaluate(key => {
      const job = 'topic-' + key, members = ['codex','antigravity'];
      const seq = (i,k,from,to) => ({id:job+':'+i,k,from,to,t:i});
      const view = (window.COUNCIL_THREAD ||= {})[key] ||= {};
      view.flow = [seq(1,'handoff','user','codex')];
      const cold = bringAuthor(key,members);
      view.flow.push(seq(2,'handoff','user','codex'),seq(3,'handoff','user','antigravity'),seq(4,'return','codex','user'));
      const ambiguous = bringAuthor(key,members);
      view.flow.push(seq(5,'return','antigravity','user'));
      const unpaired = bringAuthor(key,members);
      view.flow[3].handoff_id = job+':2';
      const paired = bringAuthor(key,members);
      view.flow.shift();
      const truncated = bringAuthor(key,members);
      delete view.flow;
      return [cold, ambiguous, unpaired, paired, truncated];
    },t.key), ['codex','','','codex','']);
    await page.evaluate(key => {
      const job='topic-'+key, now=Date.now()/1000;
      rememberEvents(job,{flow:[{id:job+':1',k:'handoff',from:'user',to:'codex',t:now},
        {id:job+':2',k:'handoff',from:'user',to:'antigravity',t:now+1}]});
      bringSelected();
    }, t.key);
    assert.equal(await page.$eval('#mOk', b => b.disabled), true);
    await page.click('#mCancel');
    await page.evaluate(key => {
      const job='topic-'+key;
      rememberEvents(job,{flow:[{id:job+':3',k:'return',from:'codex',to:'user',t:Date.now()/1000+4}]});
      bringSelected();
    }, t.key);
    assert.equal(await page.$eval('.sel-targets [aria-checked=true]', b => b.dataset.e), 'antigravity');
    assert.match(await page.$eval('#mOk', b => b.textContent), /Antigravity/);
    await page.type('#bringText','测试带回'); await page.click('#mOk');
    await page.waitForFunction(() => document.querySelector('#modal').hidden);
    assert.equal(posted.engine, 'antigravity');
  });
  /* 答完的：再问一次仍选着原来那位，如实写明不可用。出错的：原来那位已经不在，不给点了也没用的「再问一次」，直接列出现在能用的人 */
  for (const state of ['done', 'error']) await run('失败单问保留原题，原回答者离开时如实显示材料和不可用状态' + (state === 'error' ? '：直接换一位' : ''), async () => {
    let fixture;
    const {page} = await open('', {route:(p,method) => {
      if (p === '/api/ask-preview') return json({ok:true, target:'retired', web:false, files:fixture.files, dirs:fixture.dirs, thread:fixture.thread, missing:[]});
      if (fixture && method === 'GET' && p === '/会商记录/'+fixture.id+'/view.js')
        return {status:200,contentType:'text/javascript',body:'(window.COUNCIL_VIEW = window.COUNCIL_VIEW || {})['+
          JSON.stringify(fixture.id)+'] = '+JSON.stringify(fixture)+';'};
    }});
    const id = await page.evaluate(() => [...M.recs.values()].find(r => r.kind === 'ask' && !r._tk).id);
    fixture = {id,kind:'ask',state,question:'旧成员的完整原题\n第二段',error:state === 'error' ? 'fixture' : '',answer:state === 'error' ? '' : '旧成员的回答',
      files:['材料.pdf'],dirs:['材料目录'],thread:'原话题'};
    await page.evaluate((id,state) => {
      const r=M.recs.get(id);
      Object.assign(r,{state,error:state === 'error' ? 'fixture' : '',engines:['retired'],labels:['Retired']});
      select({type:'rec',key:id},true);
    },id,state);
    let who = 'retired';
    if (state === 'error'){
      await page.waitForSelector('.ja-one',{visible:true});
      assert.equal(await page.$$eval('.ask-again,[data-ja=again]',l=>l.length),0);
      const ids = await page.$$eval('.ja-one',l=>l.map(b=>b.dataset.e)); assert.ok(ids.length && !ids.includes('retired')); who = ids[0];
      await page.click('.ja-one');
    } else { await page.waitForSelector('.ask-again',{visible:true}); await page.click('.ask-again'); }
    await page.waitForSelector('#selPrompt',{visible:true});
    assert.equal(await page.$eval('#selPrompt',t=>t.value),fixture.question);
    if (state === 'done') assert.equal(await page.$eval('#mOk',b=>b.disabled),true);
    await page.waitForSelector('#askMaterials .material-chip');
    assert.equal(await page.$eval('.sel-targets [aria-checked=true]', b=>b.dataset.e),who);
    const info = await page.$eval('#mBody',el=>el.textContent);
    for (const text of ['Retired','材料.pdf','材料目录','原话题']) assert.ok(info.includes(text));
    assert.equal(await page.$eval('#mOk',b=>b.disabled),state === 'done');
  });
  await run('独立记录的 Claude 回程话题在执行时建立，长草稿保留可复制原文', async () => {
    let posted;
    const {page}=await open('', {mobile:true,route:(p,method,r) => {
      if (p === '/api/handoff' && method === 'GET') return json({preview:false,targets:[{id:'claude',ok:true}]});
      if (p === '/api/handoff' && method === 'POST'){
        posted=JSON.parse(r.postData());
        return json({ok:true,how:'draft',state:'draft',topic:posted.topic,brief:'原文 '.repeat(5100)+'\n'+posted.topic});
      }
    }});
    const id=await page.evaluate(() => {
      const r=[...M.recs.values()].find(r=>r.kind==='ask' && r.state === 'done' && !r._tk);
      select({type:'rec',key:r.id},true); return r.id;
    });
    await page.waitForSelector('.result-actions .handoff-entry',{visible:true});
    assert.equal(await page.$eval('#phd .handoff-entry',b=>b.getClientRects().length),0);
    await page.waitForFunction(() => getComputedStyle(document.querySelector('#pane')).transform === 'none');
    await page.locator('.result-actions .handoff-entry').click();
    await page.waitForSelector('#handoffDraft',{visible:true});
    assert.equal(posted,undefined);
    assert.equal(await page.$('.ho-scope'),null);
    await page.click('.ho-tg [data-e=claude]');
    await page.waitForFunction(() => document.querySelector('#handoffOpen').getAttribute('aria-disabled') === 'false');
    assert.equal(await page.$eval('#handoffOpen',a=>a.hasAttribute('href')), false);
    await page.click('#handoffOpen');
    await page.waitForFunction(() => document.querySelector('#handoffDraft').value.length>13000);
    assert.equal(posted.topic,id); assert.equal(posted.record,id);
    assert.ok((await page.$eval('#handoffDraft',t=>t.value)).endsWith(id));
    assert.equal(await page.$eval('#handoffCopy',b=>b.disabled),false);
  });
  for (const first of ['copy','save']){
    await run('独立记录先' + (first === 'copy' ? '复制' : '下载') + '保留全文且不创建回程话题', async () => {
      const posts = [], canonical = '服务核实的独立话题', edited = '手改\n😀';
      const {page} = await open('', {route:(p,method,r) => {
        if (p !== '/api/handoff') return;
        if (method === 'GET') return json({preview:false,targets:[{id:'claude',ok:true}]});
        const body = JSON.parse(r.postData()); posts.push(body);
        return json({ok:true,how:'draft',topic:canonical,brief:body.brief+'\n'+canonical});
      }});
      const id = await page.evaluate(() => {
        const r = [...M.recs.values()].find(r=>r.kind==='ask' && r.state==='done' && !r._tk);
        select({type:'rec',key:r.id},true);
        window.exportsSeen = {};
        Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{ exportsSeen.copy=text; }}});
        const make = URL.createObjectURL.bind(URL);
        URL.createObjectURL = blob => { blob.text().then(text=>{ exportsSeen.save=text; }); return make(blob); };
        const click = HTMLAnchorElement.prototype.click;
        HTMLAnchorElement.prototype.click = function(){ if (!this.download) return click.call(this); };
        return r.id;
      });
      await clickHandoff(page); await page.click('.ho-tg [data-e=claude]');
      await page.waitForFunction(() => !document.querySelector('#handoffCopy').disabled);
      assert.equal(posts.length,0);
      await page.$eval('#handoffDraft',(d,text)=>{d.value=text;d.dispatchEvent(new Event('input'));},edited);
      for (const action of [first,first === 'copy' ? 'save' : 'copy']){
        await page.click(action === 'copy' ? '#handoffCopy' : '#handoffSave');
        await page.waitForFunction(action=>Object.hasOwn(exportsSeen,action),{},action);
        assert.equal(await page.evaluate(action=>exportsSeen[action],action),edited);
      }
      assert.equal(posts.length,0);
      assert.equal(await page.$eval('#handoffOpen',a=>a.hasAttribute('href')),false);
      await page.click('#handoffOpen');
      await page.waitForSelector('#handoffOpen[href]');
      assert.equal(posts.length,1); assert.equal(posts[0].record,id);
      assert.equal(posts[0].target,'claude'); assert.equal(posts[0].brief,edited);
      const prepared = new URL(await page.$eval('#handoffOpen',a=>a.href));
      assert.equal(prepared.protocol,'claude:'); assert.equal(prepared.searchParams.get('q'),edited+'\n'+canonical);
    });
  }
  await run('预览已有话题在能力确认前后均无法发起协议交接，可复制演示草稿', async () => {
    let resolveCheck, posts = 0;
    const check = new Promise(resolve=>{resolveCheck=resolve;});
    const {page} = await open('',{route:async (p,method) => {
      if (p !== '/api/handoff') return;
      if (method === 'POST'){ posts++; return json({ok:false,error:'preview'},403); }
      await check; // 交给真实预览服务响应。
    }});
    await shortTopic(page); await clickHandoff(page); await page.click('.ho-tg [data-e=claude]');
    assert.deepEqual(await page.$eval('#handoffOpen',a=>[a.getAttribute('aria-disabled'),a.hasAttribute('href')]),['true',false]);
    resolveCheck();
    await page.waitForFunction(() => !document.querySelector('#handoffCopy').disabled);
    assert.deepEqual(await page.$eval('#handoffOpen',a=>[a.getAttribute('aria-disabled'),a.hasAttribute('href')]),['true',false]);
    await page.click('#handoffOpen');
    await page.evaluate(() => {
      Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{ window.previewCopy=text; }}});
    });
    await page.click('#handoffCopy');
    await page.waitForFunction(() => !!window.previewCopy);
    assert.equal(await page.evaluate(() => window.previewCopy.includes('council_handoff')),false);
    assert.equal(await page.evaluate(() => window.previewCopy.includes(tr('panel.ho.previewReturn'))),true);
    assert.equal(posts,0);
  });
};
