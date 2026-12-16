const assert = require('node:assert/strict');

module.exports = async ({run, open, json, activeId}) => {
  await run('F2 旧索引长题定位至原轮次，同题相撞时只接受结构化编号', async () => {
    let topic;
    const {page} = await open('', {route:p => {
      if (topic && p === '/话题/' + topic.key + '.view.js') return {status:200, contentType:'text/javascript',
        body:'(window.COUNCIL_THREAD = window.COUNCIL_THREAD || {})[' + JSON.stringify(topic.key) + '] = ' + JSON.stringify(topic) + ';'};
    }});
    const question = '会议室装配   \n连接部位 ' + '窗🪟'.repeat(80);
    topic = await page.evaluate(q => {
      const r = [...M.recs.values()].find(r => r.title === '短话题第 2 问');
      const key = r._tk, name = r.thread;
      const title = [...q.replace(/\s+/g,' ')].slice(0,120).join('');
      for (const row of [...D.jobs, ...X.records]) if (row.id === r.id) row.title = title;
      renderAll();
      const md = '## ' + r.finished + ' · Codex → Claude\n\n' + q + '\n\n### 回复\n\n第一轮正文\n\n' +
        '## 2026-11-30 14:01:00 · Codex → Claude\n\n另一题\n\n### 回复\n\n末轮正文';
      return {id:r.id, key, name, md, at:r.finished};
    }, question);
    await page.$eval('#q', el => { el.value = '会议室装配'; el.dispatchEvent(new Event('input')); });
    await page.waitForSelector('#navlist [data-focus="' + topic.id + '"]');
    await page.click('#navlist [data-focus="' + topic.id + '"]');
    const turn = '.turn.hit[data-rid="' + topic.id + '"]';
    await page.waitForSelector(turn + ' .bubble-time');
    assert.match(await page.$eval(turn, el => el.textContent), /第一轮正文/);
    assert.match(await page.$eval(turn + ' .bubble-time', el => el.textContent), /打开记录/);
    const ids = await page.evaluate(t => {
      const same = {...M.recs.get(t.id), id:'other'}, records = [same,M.recs.get(t.id)];
      const md = t.md.split('\n\n## 2026-11-30 14:01:00')[0];
      const refs = [{id:t.id,at:t.at,from:'Codex',to:'Claude'}];
      return [parseTopicSections(md,records)[0].rec?.id || null,
        parseTopicSections(md,records,refs)[0].rec?.id,
        parseTopicSections(md,[same],refs)[0].rec?.id || null];
    }, topic);
    assert.deepEqual(ids, [null,topic.id,null]);
  });

  await run('F2 设置按点击顺序送达，较早回包不重画，失败后仍能保存', async () => {
    const {page} = await open();
    await page.click('#btnSet');
    await page.waitForSelector('#sWidget');
    const result = await page.evaluate(async () => {
      const real = api, render = renderSettings, calls = [], drawn = [];
      let releaseFirst;
      const held = new Promise(resolve => { releaseFirst = resolve; });
      api = async (path, body) => {
        if (path !== '/api/settings') return real(path, body);
        const rounds = body.patch.debate.rounds;
        calls.push(rounds);
        if (rounds === 1) await held;
        if (rounds === 3) throw new Error('test');
        return {current:{...OPT.current, debate:{...OPT.current.debate, rounds}}};
      };
      renderSettings = o => { drawn.push(o.current.debate.rounds); render(o); };
      try {
        const first = saveSet('debate', {rounds:1}), second = saveSet('debate', {rounds:2});
        // 第二个应答已就绪，第一个仍挂起。如果并发提交，此处将先收到第二个应答。
        await new Promise(resolve => requestAnimationFrame(resolve));
        const before = calls.slice(), beforeDraw = drawn.slice();
        releaseFirst();
        await Promise.all([first, second]);
        const saved = OPT.current.debate.rounds, confirmedDraw = drawn.slice();
        await Promise.all([saveSet('debate', {rounds:3}), saveSet('debate', {rounds:4})]);
        return {before,beforeDraw,saved,confirmedDraw,calls,last:OPT.current.debate.rounds};
      } finally { releaseFirst(); api = real; renderSettings = render; }
    });
    assert.deepEqual(result, {before:[1],beforeDraw:[],saved:2,confirmedDraw:[2],calls:[1,2,3,4],last:4});
  });

  await run('F2 两名成员的颜色修改与重置合并，空值送达服务', async () => {
    const writes = [];
    const {page} = await open('', {route:(p,method,req) => {
      if (p === '/api/settings' && method === 'POST'){
        writes.push(JSON.parse(req.postData()).patch.panel.colors);
        return json({ok:true});
      }
    }});
    await page.click('#btnSet');
    await page.waitForSelector('#sWidget');
    await page.evaluate(() => {
      Palette.set({override:{codex:'#121212',antigravity:'#131313'}});
      const change = (id, color) => {
        const input = document.querySelector('[data-color-for="' + id + '"]');
        input.value = color; input.dispatchEvent(new Event('change'));
      };
      change('claude','#123456'); change('codex','#456789');
      document.querySelector('[data-color-reset="codex"]').click();
    });
    await page.waitForFunction(() => document.querySelector('#sLocalNote')?.textContent === tr('panel.set.savedBoth'));
    assert.deepEqual(writes, [{claude:'#123456',codex:''}]);
    assert.deepEqual(await page.evaluate(() => {
      const c = Palette.overrides(); return [c.claude, c.codex || null, c.antigravity];
    }), ['#123456',null,'#131313']);
  });

  await run('再问 Claude 以来源预览的联网设置为准，提交只指定原任务', async () => {
    let record, posted;
    const {page} = await open('', {route:(p,method,req) => {
      if (p === '/api/ask-preview') return json({ok:true, target:'claude', files:[], dirs:[], thread:null, missing:[], web:!!record.target?.web});
      if (record && p === '/会商记录/' + record.id + '/view.js')
        return {status:200,contentType:'text/javascript',body:'(window.COUNCIL_VIEW = window.COUNCIL_VIEW || {})[' +
          JSON.stringify(record.id) + '] = ' + JSON.stringify(record) + ';'};
      if (p === '/api/ask' && method === 'POST'){ posted = JSON.parse(req.postData()); return json({ok:true,id:record.id}); }
    }});
    const id = await page.evaluate(() => [...M.recs.values()].find(r => r.kind === 'ask' && !r._tk && r.engines[0] === 'claude').id);
    record = {id,kind:'ask',state:'done',question:'原题',answer:'原答',target:{web:true}};
    await page.evaluate(id => openRecord(id,true), id);
    await page.waitForSelector('.ask-again');
    for (const value of [true, false, undefined]){
      record.target = value === undefined ? {} : {web:value};
      await (await page.waitForSelector('.ask-again', {visible:true})).click();   // 提交后记录页会重画，等按钮重新出现再点
      await page.waitForSelector('#selPrompt', {visible:true});
      await page.waitForFunction(() => !document.querySelector('#mOk').disabled);
      assert.equal(await page.$eval('.webpill', b => b.getAttribute('aria-checked')), String(value === true));
      assert.equal(await page.$eval('.webpill', b => b.disabled), true);
      if (value === undefined) await page.click('#mCancel');
      else {
        await page.click('#mOk');
        await page.waitForFunction(() => document.querySelector('#modal').hidden);
        assert.equal(posted.again, true); assert.equal(posted.web, undefined); assert.equal(posted.ref, id);
      }
    }
  });

  await run('F2 辩论从运行转为部分交稿时，三语页头保留轮次、份数和错误', async () => {
    const {page} = await open('#record=' + encodeURIComponent(activeId), {active:true});
    await page.waitForSelector('#phd .st-run');
    await page.evaluate(id => {
      const row = D.jobs.find(r => r.id === id);
      Object.assign(row, {state:'error',progress:'出错',finished:D.generated,progress_detail:{stage:'partial',round:2,done:1,total:3}});
      onData(D);
    }, activeId);
    await page.waitForSelector('#phd .st-bad');
    for (const [lang, expected] of [['zh','出错 · 第 2 轮 · 1/3 · 部分交稿'], ['en','Error · Round 2 · 1/3 · Partially submitted'], ['ko','오류 · 2라운드 · 1/3 · 일부 제출']]){
      assert.equal(await page.evaluate(l => { setLang(l); return document.querySelector('#phd .st-bad').textContent; },lang), expected);
    }
  });
};
