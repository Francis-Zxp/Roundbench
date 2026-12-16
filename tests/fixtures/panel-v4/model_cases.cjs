const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

module.exports = async ({run, open, json}) => {
  await run('v4.9 三家原生模型、独立强度和再问一次的覆盖', async () => {
    let posted, current;
    const writes = [];
    const {page, errors} = await open('', {models:true, route:(url, method, req) => {
      if (url === '/api/settings' && method === 'POST'){
        const {patch} = JSON.parse(req.postData());
        for (const [engine, values] of Object.entries(patch)) Object.assign(current[engine], values);
        writes.push(patch);
        return json({ok:true, current});
      }
      if (url === '/api/remote' && method === 'GET') return json({state:'off'});
      if (url === '/api/storage' && method === 'GET') return json({groups:[], total:0});
      if (url === '/api/ask' && method === 'POST'){
        posted = JSON.parse(req.postData());
        return json({ok:true, id:posted.ref, missing:[]});
      }
    }});
    const shots = process.env.PANEL_MODEL_SHOTS;
    if (shots) fs.mkdirSync(shots, {recursive:true});
    await page.click('#btnSet');
    await page.waitForSelector('#sDefaults > summary');
    await page.locator('#sDefaults > summary').click();
    const select = (engine, key) => '#sDefaults select[data-sec="' + engine + '"][data-key="' + key + '"]';
    const values = selector => page.$$eval(selector + ' option:not(:disabled)', ns => ns.map(o => o.value));
    current = await page.evaluate(() => JSON.parse(JSON.stringify(OPT.current)));
    for (const engine of ['claude','codex','antigravity']){
      for (const key of ['model','effort']){
        const selector = select(engine, key);
        await page.waitForSelector(selector, {visible:true});
        assert.equal((await values(selector))[0], 'auto');
      }
      if (shots){
        // The offscreen compositor omits the OS popup. Expose the same two single-select option lists
        // in Qt's page surface for the evidence image, then restore their original presentation.
        const controls = [select(engine,'model'), select(engine,'effort')];
        const styles = await page.evaluate(selectors => selectors.map(selector => {
          const el = document.querySelector(selector), style = el.style.cssText;
          el.size = el.options.length; el.style.cssText += ';height:auto;padding:5px;background-image:none;align-self:flex-start';
          return style;
        }), controls);
        const row = await (await page.$(controls[0])).evaluateHandle(el => el.closest('.srow'));
        await row.asElement().screenshot({path:path.join(shots, engine + '-模型与强度.png')});
        await page.evaluate((selectors, original) => selectors.forEach((selector, i) => {
          const el = document.querySelector(selector); el.removeAttribute('size'); el.style.cssText = original[i];
        }), controls, styles);
        await row.dispose();
      }
    }
    const ag = select('antigravity','model'), effort = select('antigravity','effort');
    assert.equal(await page.$eval(ag, el => el.value), 'gemini-4-hydrogen');
    assert.equal(await page.$eval(effort, el => el.value), 'xhigh');
    assert.deepEqual(await values(effort), ['auto','low','medium','high','xhigh']);
    assert.ok(await page.$eval(select('codex','strong_model') + ' option:disabled', el => el.textContent.includes('已下架')));
    await page.select(ag, 'gemini-4-carbon');
    await page.waitForFunction(() => OPT.current.antigravity.model === 'gemini-4-carbon');
    assert.deepEqual(await values(effort), ['auto','low','medium','high']);
    await page.select(effort, 'high');
    await page.waitForFunction(() => OPT.current.antigravity.effort === 'high');
    await page.select(ag, 'gemini-4-hydrogen');
    await page.waitForFunction(() => OPT.current.antigravity.model === 'gemini-4-hydrogen');
    await page.select(effort, 'xhigh');
    await page.waitForFunction(() => OPT.current.antigravity.effort === 'xhigh');
    assert.equal(writes.length, 4);
    if (shots) await page.screenshot({path:path.join(shots,'设置-Hydrogen-XHigh.png')});
    await page.click('#sClose');
    const rid = await page.evaluate(() => [...M.recs.values()].find(r => r.choices?.target?.auto)?.id);
    assert.ok(rid);
    await page.evaluate(id => openRecord(id,true), rid);
    const chip = '#phd .choice-chip';
    await page.waitForSelector(chip);
    assert.match(await page.$eval(chip, el => el.innerText), /自动 · 高/);
    await page.hover(chip);
    await page.waitForSelector(chip + ' [role=tooltip]', {visible:true});
    assert.match(await page.$eval(chip + ' [role=tooltip]', el => el.innerText), /Gemini 4 Hydrogen.*附|Gemini 4 Hydrogen.*审查/);
    if (shots) await page.screenshot({path:path.join(shots,'记录-自动-high-悬停理由.png')});
    await page.locator('.bubble-foot .ask-again').click();
    const model = '#againModels select[data-key=model]', level = '#againModels select[data-key=effort]';
    await page.waitForSelector(model, {visible:true});
    assert.equal(await page.$eval(model, el => el.value), 'auto');
    await page.select(model, 'orchestrator-neon');
    assert.deepEqual(await values(level), ['auto']);
    await page.select(model, 'gemini-4-carbon');
    assert.deepEqual(await values(level), ['auto','low','medium','high']);
    await page.select(model, 'gemini-4-hydrogen');
    await page.select(level, 'xhigh');
    if (shots) await page.screenshot({path:path.join(shots,'再问一次-Hydrogen-XHigh.png')});
    await page.click('#mOk');
    await page.waitForFunction(() => document.querySelector('#modal').hidden);
    assert.equal(posted.model, 'gemini-4-hydrogen');
    assert.equal(posted.effort, 'xhigh');
    assert.deepEqual(errors, []);
  });
};
