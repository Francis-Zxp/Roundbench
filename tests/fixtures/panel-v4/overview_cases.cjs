'use strict';
const assert = require('node:assert/strict');

module.exports = async function overviewCases({run, open}){
  await run('两百个活跃日共用一个 Tab 入口，方向键更新日期、成员数和异常数', async () => {
    const {page} = await open();
    await page.waitForSelector('[data-ov=stats]');
    await page.click('[data-ov=stats]');
    await page.waitForSelector('.ov4-cal .tw[tabindex]');
    await page.evaluate(() => {
      const records = Array.from({length:200}, (_, i) => {
        const d = new Date(); d.setHours(12,0,0,0); d.setDate(d.getDate() + i - 199);
        const local = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
        return {i:'day-' + i,k:'ask',t:local.toISOString().slice(0,19),e:['codex'],s:i === 1 ? 'error' : 'done'};
      });
      DataViews.overviewMount(document.querySelector('[data-dv-ov]'), {records,projects:[],topics:[]});
    });
    const group = '.ov4-cal .tw[role=button]';
    assert.equal(await page.$$eval(group, nodes=>nodes.length),200);
    assert.equal(await page.$$eval(group+'[tabindex="0"]', nodes=>nodes.length),1);
    await page.$eval(group+'[tabindex="0"]', el=>el.focus());
    const before = await page.evaluate(()=>document.activeElement.getAttribute('aria-label'));
    await page.keyboard.press('ArrowRight');
    const focus = await page.evaluate(()=>{
      const el = document.activeElement, desc = document.getElementById(el.getAttribute('aria-describedby'));
      return [el.getAttribute('aria-label'),el.getAttribute('tabindex'),desc?.textContent];
    });
    assert.notEqual(focus[0],before);
    assert.equal(focus[1],'0');
    assert.match(focus[2],/Codex 1/);
    assert.match(focus[2],/1.*(出错|异常|错误)/);
    await page.keyboard.press('ArrowLeft');
    assert.equal(await page.evaluate(()=>document.activeElement.getAttribute('aria-label')),before);
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(()=>!!document.activeElement.closest('[data-iso]')),false);
  });

  await run('手机工作室刷新保留深链，记录返回工作室后再返回列表', async () => {
    const {page} = await open('', {mobile:true,active:true});
    await page.click('#goStudio');
    await page.waitForSelector('#hallCastM .office-link', {visible:true});
    await page.reload({waitUntil:'load'});
    await page.waitForSelector('.pane.show #hallCastM .office-link', {visible:true});
    assert.match(page.url(),/#studio=1$/);
    const tap = async selector => {
      const point = await page.waitForFunction(s=>{
        if (getComputedStyle(document.querySelector('#pane')).transform !== 'none') return false;
        const el = document.querySelector(s); if (!el) return false;
        el.scrollIntoView({block:'center'});
        const r = el.getBoundingClientRect(), x = r.left+r.width/2, y = r.top+r.height/2;
        return el.contains(document.elementFromPoint(x,y)) && [x,y];
      },{},selector);
      await page.touchscreen.tap(...await point.jsonValue());
    };
    await tap('#hallCastM .office-link');
    await page.waitForFunction(()=>SEL.type==='rec' && location.hash.startsWith('#record='));
    await tap('#pane .back');
    await page.waitForFunction(()=>SEL.type==='studio' && location.hash==='#studio=1');
    await page.goBack();
    await page.waitForFunction(()=>!location.hash && !document.querySelector('#pane').classList.contains('show'));
  });
  await run('U2 手机总览先是一行额度和动态，滚到底接着加载，统计在另一页，日历触摸与聚焦读同一数据', async () => {
    const {page} = await open('', {mobile:true});
    await page.click('#goHome');
    await page.waitForSelector('#ovDays .it');
    const total = await page.evaluate(() => M.plist.flatMap(p => p.items.filter(it => !it.run).map(it => p.key + '|' + it.key)).length);
    const rows = () => page.evaluate(() => [document.querySelectorAll('#ovNeed .rowlist>*').length + (+document.querySelector('#ovMore:not([hidden])')?.textContent.match(/\d+/)?.[0] || 0), document.querySelectorAll('#ovDays .it').length]);
    const [need, first] = await rows();
    assert.deepEqual(await page.evaluate(() => [
      document.querySelector('#pbd').firstElementChild.id === 'homeQuota',
      document.querySelectorAll('#homeQuota [data-quota-chip][aria-expanded=false]').length,
      document.querySelector('#homeStats').getClientRects().length, document.querySelectorAll('.cz,.ov-a').length
    ]), [true,3,0,0], '额度一行在最前，统计不挤在同一页，手机上没有操作');
    assert.equal(first, 20); assert.ok(need + first < total, '固定样本多于一屏');
    const times = await page.evaluate(() => { const at = new Map(M.plist.flatMap(p => p.items.map(it => [it.key, it.last]))); return [...document.querySelectorAll('#ovDays .it')].map(b => at.get(b.dataset.key)); });
    assert.deepEqual(times, [...times].sort().reverse(), '最近的在前');
    await page.waitForFunction(() => getComputedStyle(document.querySelector('#pane')).transform === 'none');
    for (let i = 0; i < 6 && (await rows())[1] < total - need; i++){
      await page.$eval('#pbd', el => { el.scrollTop = el.scrollHeight; });
      await new Promise(done => setTimeout(done, 300));
    }
    assert.equal((await rows())[1], total - need, '一条不少，也不和「需要你」重复');
    await page.$eval('#pbd', el => { el.scrollTop = 0; });
    await page.waitForFunction(() => !document.querySelector('#pane').classList.contains('mini'));
    await page.waitForFunction(() => getComputedStyle(document.querySelector('#pane')).transform === 'none' && document.body.classList.contains('sheet'));
    await page.click('#homeQuota [data-quota-chip=claude]');
    assert.equal(await page.$$eval('#homeQuota [data-quota=claude][aria-expanded=true]', els => els.length), 1);
    await page.click('[data-ov=stats]');
    await page.waitForSelector('#homeStats [data-iso] .tw[tabindex]');
    const bar = '.ov4-cal .tw[tabindex]', tip = '.ov4-cal .dv-tip:not([hidden])';
    await page.waitForFunction(() => {
      const host = document.querySelector('[data-iso]');
      return host.clientWidth && Math.abs(host.querySelector('svg').width.baseVal.value - host.clientWidth) <= 4;
    });
    await page.$eval(bar, el => el.focus());
    assert.equal(await page.evaluate(()=>{
      const group=document.querySelector('#homeStats'), focused=document.activeElement;
      paneHome();
      return group.getClientRects().length>0 && group===document.querySelector('#homeStats') && document.activeElement===focused;
    }),true);
    await page.waitForSelector(tip);
    const data = await page.$eval(tip, el => el.textContent);
    await page.keyboard.press('Escape');
    assert.equal(await page.$(tip), null);
    const point = await page.$eval(bar, el => {
      el.scrollIntoView({block:'center'});
      const face = el.querySelector('polygon.top').getBoundingClientRect();
      return [face.left + face.width / 2, face.top + face.height / 2];
    });
    await page.touchscreen.tap(...point);
    await page.waitForSelector(tip);
    assert.equal(await page.$eval(tip, el => el.textContent), data);
  });

  await run('U2 额度逐窗显示时间和过期错误，实时零值优先于旧模型样本', async () => {
    const {page} = await open();
    await page.evaluate(() => {
      delete D.quota_view; // 旧面板数据没有统一额度字段。
      D.antigravity = {running:true, model_left:0.79, weekly:0.2, five_hour:0, samples:{
        model:{at:'2026-11-29 10:00',stale:true,error:'rpc_failed'},
        weekly:{at:'2026-11-29 12:30',stale:true,error:'sample_missing'},
        five_hour:{at:'2026-11-30 07:02',stale:false,error:null}
      }};
      renderQuota();
    });
    const selector = '#quota [data-quota="antigravity"]';
    assert.equal(await page.$eval(selector + ' .num', el => el.textContent), '0%');
    await page.click(selector);
    const details = await page.$eval(selector + ' .qd', el => el.textContent);
    assert.match(details, /模型[^\n]*79%[^\n]*10:00[^\n]*已过期[^\n]*读取失败/);
    assert.match(details, /通用周额度[^\n]*20%[^\n]*12:30[^\n]*已过期[^\n]*没有读数/);
    assert.match(details, /通用 5 小时[^\n]*0%[^\n]*07:02/);
    assert.doesNotMatch(details, /07:02[^\n]*已过期/);
  });

  await run('U2 底栏的当前主题及实时时态完整可读，五个菜单选项有唯一勾选项', async () => {
    const {page} = await open('', {w:1280,h:800});
    /* 换窗口宽度：检查器收起时额度挪到总览最上面，正在看的统计页不跳走 */
    await page.waitForSelector('[data-ov=stats]'); await page.click('[data-ov=stats]');
    const layout = quota => page.waitForFunction(on => !!document.querySelector('#homeQuota') === on && document.querySelector('.ov4-hero')?.getClientRects().length > 0, {}, quota);
    await layout(false);
    await page.setViewport({width:960, height:800}); await layout(true);
    await page.setViewport({width:1280, height:800}); await layout(false);
    assert.equal(await page.$eval('#themeSeg', el => el.open), false);
    assert.equal(await page.$eval('#themeName', el => el.textContent), '白瓷');
    await page.click('#themeButton');
    assert.equal(await page.$$eval('#themeSeg [data-theme-set]', els => els.length), 5);
    await page.click('#themeSeg [data-theme-set="glass"]');
    assert.equal(await page.$eval('#themeSeg', el => el.open), false);
    assert.equal(await page.$eval('#themeName', el => el.textContent), '琉璃');
    assert.deepEqual(await page.$$eval('#themeSeg [aria-pressed="true"]', els => els.map(el => [el.dataset.themeSet,getComputedStyle(el,'::before').content])), [['glass','"✓"']]);
    const expected = {zh:['实时','快照','仅阶段','刷新暂停'],en:['Live','Snapshot','Phases only','Updates paused'],ko:['실시간','스냅샷','단계만','새로고침 멈춤']};
    for (const [lang, labels] of Object.entries(expected)){
      const states = await page.evaluate(lang => {
        setLang(lang); theme('auto');
        return ['live','snapshot','phaseOnly','paused'].map(state => {
          lastOk = Date.now(); producerChecked = state === 'snapshot' ? 0 : lastOk;
          dataFailed = state === 'paused'; activityFailures = state === 'phaseOnly' ? 1 : 0; setLive();
          const el = document.querySelector('#live>span'), r = el.getBoundingClientRect();
          return [el.textContent,r.right <= document.querySelector('#themeButton').getBoundingClientRect().left + 1 && el.scrollWidth <= el.clientWidth + 1];
        });
      }, lang);
      assert.deepEqual(states, labels.map(label => [label,true]));
    }
  });

  await run('U2 小窗设置在语言后，隐藏项保留数值，保存后恢复分组、键盘焦点与滚动', async () => {
    const current = {panel:{taskbar:'auto',widget_position:'taskbar',widget_autohide:true,taskbar_size:115,taskbar_gap:80}, claude:{model:'sample',effort:'high'}};
    const options = {claude:[{id:'sample', efforts:['high']}]};
    const json = obj => ({status:200,contentType:'application/json',body:JSON.stringify(obj)});
    const {page} = await open('', {route:(path,method,request) => {
      if (path === '/api/options') return json({current,options});
      if (path === '/api/settings' && method === 'POST'){
        const patch = JSON.parse(request.postData()).patch;
        for (const [section, values] of Object.entries(patch)) Object.assign(current[section] ||= {}, values);
        return json({current,ok:true});
      }
    }});
    await page.click('#btnSet');
    await page.waitForSelector('#sWidget');
    await page.waitForFunction(() => getComputedStyle(document.querySelector('#setDrawer')).transform === 'none');
    assert.deepEqual(await page.evaluate(() => [
      document.querySelector('#sBody').children[1].id, document.querySelector('#sLook').open,
      document.querySelector('#sDefaults').open, !!document.querySelector('#swHide')
    ]), ['sWidget',false,false,false]);
    await page.click('#sWidget [data-key="taskbar"] [data-v="off"]');
    await page.waitForFunction(() => !document.querySelector('#tbSize'));
    assert.equal(await page.$('#sWidget [data-key="widget_position"]'), null);
    await page.click('#sWidget [data-key="taskbar"] [data-v="always"]');
    await page.waitForSelector('#tbSize');
    assert.deepEqual(await page.evaluate(() => [document.querySelector('#tbSize').value,document.querySelector('#tbGap').value]), ['115','80']);
    await page.click('#sWidget [data-key="widget_position"] [data-v="left"]');
    await page.waitForSelector('#swHide[aria-checked="true"]');
    await page.click('#sDefaults>summary');
    const control = '#sDefaults [data-key="rounds"] [data-v="3"]';
    await page.focus(control);
    const before = await page.$eval('#sBody', el => el.scrollTop);
    await page.keyboard.press('Enter');
    await page.waitForSelector(control + '[aria-pressed="true"]');
    assert.equal(await page.$eval(control, el => el === document.activeElement), true);
    assert.equal(await page.$eval('#sDefaults', el => el.open), true);
    assert.ok(Math.abs(await page.$eval('#sBody', el => el.scrollTop) - before) <= 2);
  });
};
