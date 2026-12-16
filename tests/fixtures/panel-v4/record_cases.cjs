const assert = require('node:assert/strict');

module.exports = async ({run, open, activeId}) => {
  await run('命中摘录安全高亮，打开历史轮次的记录，刷新及返回恢复阅读位置', async () => {
    const {page} = await open();
    const id = await page.evaluate(() => [...M.recs.values()].find(r => r.title === '超长话题第 3 问').id);
    const sample = await page.evaluate(() => {
      const old = Q;
      try {
        Q = '[한a]';
        const recent = {id:'recent', excerpt:'载荷 <tag> [한A] 文'}, previous = {id:'old', title:'[한a]'};
        const hit = matchQ({recs:[recent,previous]}, {});
        return {id:hit.id, html:matchExcerpt(hit)};
      } finally { Q = old; }
    });
    assert.deepEqual(sample, {id:'recent', html:'载荷 &lt;tag&gt; <mark>[한A]</mark> 文'});
    await page.$eval('#q', el => { el.value = '超长话题第 3 问'; el.dispatchEvent(new Event('input')); });
    await page.waitForSelector('#navlist button[data-focus] mark');
    assert.equal(await page.$eval('#navlist button[data-focus]', el => el.dataset.focus), id);
    await page.click('#navlist button[data-focus]');
    const turn = '.turn[data-rid="' + id + '"]';
    await page.waitForSelector(turn + '.hit .bubble-time');
    const top = await page.$eval(turn + ' .bubble-time', el => {
      el.scrollIntoView({block:'center'});
      return el.closest('.turn').getBoundingClientRect().top - document.querySelector('#pbd').getBoundingClientRect().top;
    });
    assert.match(await page.$eval(turn + ' .bubble-time', el => el.textContent), /打开记录/);
    await page.click(turn + ' .bubble-time');
    await page.waitForFunction(id => SEL.type === 'rec' && SEL.key === id && location.hash.startsWith('#record='), {}, id);
    await page.reload({waitUntil:'load'});
    await page.waitForFunction(id => SEL.type === 'rec' && SEL.key === id && document.querySelector('.msg-ai'), {}, id);
    await page.click('#phd .back');
    await page.waitForFunction(id => SEL.type === 'topic' && SEL.focus === id && OPEN?.positioned, {}, id);
    const restored = await page.$eval(turn, el => el.getBoundingClientRect().top - document.querySelector('#pbd').getBoundingClientRect().top);
    assert.ok(Math.abs(restored - top) < 3, '返回同一轮，保持打开前的阅读位置');
  });

  await run('记录只预览实际传递；展开保留顺序、未变化的行、项目现场和刷新位置', async () => {
    const {page} = await open();
    const id = await page.evaluate(() => [...M.recs.values()].find(r => r.title === '装配比对 01').id);
    await page.evaluate(id => openRecord(id, true), id);
    await page.waitForSelector('#recordTrail summary [data-kind=fetched]');
    assert.equal(await page.$eval('#recordTrail', el => el.open), false);
    assert.equal(await page.$eval('.project-site', el => el.open), false);
    assert.equal(await page.$eval('.project-site summary', el => el.textContent), '积木演示');
    await page.focus('.project-site summary');
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => document.querySelector('.project-site').open);
    assert.match(await page.$eval('.project-site section', el => el.textContent), /根路径 D:.*积木演示.*未提交文件 5 → 2/);
    await page.click('#recordTrail summary');
    assert.deepEqual(await page.$$eval('#recordTrail .transfer-list [data-kind]', els => els.map(el => el.dataset.kind)), ['ask','answer','fetched']);
    const kept = await page.evaluate(id => {
      const original = document.querySelector('#recordTrail .transfer-list').firstElementChild;
      const r = M.recs.get(id);
      rememberEvents(id, {act:{a:{since:r.flow.at(-1).t + 8, t:r.flow.at(-1).t + 8, k:'read', e:'claude', l:'desk.md'}}});
      updateRecordTrail(r);
      return [original === document.querySelector('#recordTrail .transfer-list').firstElementChild,
        document.querySelector('#recordTrail summary [data-kind]').dataset.kind,
        document.querySelector('#recordTrail .transfer-list').lastElementChild.dataset.kind];
    }, id);
    assert.deepEqual(kept, [true, 'fetched', 'read']);
    await page.waitForFunction(id => history.state?.trailFor === id && history.state?.projectFor === id, {}, id);
    await page.reload({waitUntil:'load'});
    await page.waitForFunction(() => document.querySelector('#recordTrail')?.open && document.querySelector('.project-site')?.open);
  });

  await run('运行卡只显示当前成员与其他人数，过期回到阶段；辩论进度按实交份数显示三语', async () => {
    const {page} = await open('#record=' + encodeURIComponent(activeId), {active:true});
    await page.waitForSelector('#phd .st-run');
    for (const [lang, expected] of [['zh','第 1 轮 · 1/2'], ['en','Round 1 · 1/2'], ['ko','1라운드 · 1/2']]){
      const progress = await page.evaluate(({lang, id}) => {
        setLang(lang);
        const r = M.recs.get(id);
        r.progress_detail = {stage:'round', round:1, done:1, total:2};
        paneRecord(true); renderLive();
        return [document.querySelector('#phd .st-run').textContent, document.querySelector('#now .room-m b').textContent];
      }, {lang, id:activeId});
      assert.ok(progress.every(text => text.includes(expected)), expected);
    }
    const counts = await page.evaluate(id => {
      activityServerTime = 100; activityAt = performance.now();
      activityJobs = {[id]:{flow:[], seats:{}, act:{
        a:{k:'search', e:'claude', t:100, since:99}, b:{k:'write', e:'codex', t:98, since:98}, c:{k:'read', e:'claude', t:97, since:97}
      }}};
      renderLive();
      const room = document.querySelector('#now .room');
      const row = room.querySelector('.transfer-row');
      const result = [room.querySelectorAll('.transfer-row').length, row.dataset.kind, row.querySelector('.room-others').textContent];
      activityAt -= 61000;
      renderLive();
      return [...result, room.querySelectorAll('.transfer-row').length, room.querySelector('.room-m b').textContent];
    }, activeId);
    assert.deepEqual(counts, [1,'search','+1',0,'1라운드 · 1/2']);
  });
};
