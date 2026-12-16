const assert = require('node:assert/strict');

module.exports = async ({run, open}) => {
  await run('带回笔记部分落盘后，在原表单用原编号补记传递', async () => {
    let service;
    const posts = [];
    const {page} = await open('', {route:async (path,method,request,url) => {
      if (!service || !['/api/bring','/api/request'].includes(path)) return;
      const options = {method,headers:{'X-Council':'1'}};
      if (method === 'POST'){
        options.body = request.postData(); options.headers['Content-Type'] = 'application/json'; posts.push(JSON.parse(options.body));
      }
      const response = await fetch(service + path + url.search,options);
      return {status:response.status,contentType:'application/json',body:await response.text()};
    }});
    await require('./with_request_service.cjs')(async ({origin,topics,allowRepair}) => {
      service = origin;
      await page.evaluate(() => {
        const topic = [...M.topics.values()].find(t => t.name === '短话题');
        select({type:'topic',key:topic.key},true);
        topic.name = 'missing-transfer'; bringSelected();
      });
      await page.click('.sel-targets [data-e=codex]');
      await page.type('#bringText','one saved note'); await page.click('#mOk');
      await page.waitForFunction(() => document.querySelector('#mOk').textContent === tr('panel.bring.repair'));
      assert.ok((await page.$eval('#modal',el => el.textContent)).includes('笔记已保存'));
      assert.equal(await page.$eval('#bringText',el => el.readOnly),true);
      const [original] = posts;
      const notes = () => JSON.parse(require('node:fs').readFileSync(topics['missing-transfer'],'utf8')).notes.map(n => [n.request_id,n.text]);
      assert.deepEqual(notes(),[[original.request_id,'one saved note']]);
      allowRepair(); await page.click('#mOk');
      await page.waitForFunction(() => document.querySelector('#modal').hidden);
      assert.deepEqual(posts,[original,original]);
      assert.deepEqual(notes(),[[original.request_id,'one saved note']]);
      const receipt = await fetch(origin + '/api/request?id=' + original.request_id,{headers:{'X-Council':'1'}});
      assert.equal((await receipt.json()).state,'done');
    });
  });
  await run('总览搜索输入后保留筛选，可主动查看后台会商', async () => {
    const {page} = await open();
    await page.bringToFront();
    await page.click('#q'); await page.type('#q','01');
    await page.waitForFunction(() => Q === '01' && document.activeElement === document.querySelector('#q'));
    await page.evaluate(() => applyNav({ts:Date.now()/1000,hash:'#view=flow'}));
    assert.equal(await page.evaluate(() => SEL.type),'home');
    assert.equal(await page.$eval('#q',el => el.value),'01');
    await page.click('#navNotice');
    await page.waitForFunction(() => SEL.type === 'flow');
  });
  await run('冷启动优先打开明确指定的记录，后台提醒等待查看', async () => {
    let oldNav;
    const {page} = await open('', {route:async (path, method, request, url) => {
      if (path !== '/面板数据.js' || !oldNav) return;
      const response = await fetch(url), text = await response.text();
      const snapshot = JSON.parse(text.slice(text.indexOf('=') + 1).trim().replace(/;$/, ''));
      return {status:200,contentType:'text/javascript',body:'window.COUNCIL_DATA = ' + JSON.stringify({...snapshot,nav:oldNav}) + ';'};
    }});
    const [a,b] = await page.evaluate(() => [...M.recs.values()].filter(r => r.state === 'done' && !r._tk).slice(0,2).map(r => r.id));
    oldNav = {ts:Date.now()/1000,hash:'#job=' + encodeURIComponent(a) + '&src=click'};
    const url = new URL(page.url()); url.hash = 'job=' + encodeURIComponent(b) + '&src=click';
    await page.goto(url.href.split('#')[0] + '?cold=1' + url.hash, {waitUntil:'load'});
    await page.waitForFunction((id,ts) => SEL.type === 'rec' && SEL.key === id && NAV_TS === ts, {}, b,oldNav.ts);
    await page.evaluate(id => {
      document.hasFocus = () => false;
      applyNav({ts:NAV_TS + 1,hash:'#job=' + encodeURIComponent(id)});
    },a);
    assert.equal(await page.evaluate(() => SEL.key),b);
    await page.click('#navNotice');
    await page.waitForFunction(id => SEL.type === 'rec' && SEL.key === id, {},a);
    assert.equal(await page.$eval('#navNotice',el => el.hidden),true);
  });
};
