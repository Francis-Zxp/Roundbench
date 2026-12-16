const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');

module.exports = async function capture({run, open, root, tmp}) {
  const dir = path.join(root, 'workspace', '截图', 'v4.8');
  fs.mkdirSync(dir, {recursive:true});
  const modes = [['白瓷', 'light'], ['夜航', 'dark'], ['手机-360', 'light']];
  const files = [];
  for (const [name, theme] of modes) {
    await run('截图 · ' + name, async () => {
      const mobile = name === '手机-360';
      let {page, errors} = await open('', {gallery:true, theme, mobile, w:1440, h:900});
      const save = async (label, selector) => {
        await page.waitForSelector(selector, {visible:true});
        await page.evaluate(() => document.fonts.ready.then(() => true));
        // 每个新加载的页面都等只读预览角标淡出，再截下已展开的抽屉或气泡。
        await page.evaluate(() => Promise.all(document.getAnimations()
          .filter(a => a.animationName === 'wh-preview-badge').map(a => a.finished)).then(() => true));
        await new Promise(resolve => setTimeout(resolve, 500));
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
        const file = name + '-' + label + '.png';
        await page.screenshot({path:path.join(dir, file)});
        files.push(file);
      };
      if (mobile) await page.click('#goHome');
      await save('总览', '.ov-recent .it');
      await page.$eval('#homeStats', el => { el.open = true; el.scrollIntoView({block:'start'}); });
      await save('统计', '.ov4-hero');
      const topic = await page.evaluate(() => [...M.topics.values()].find(t => t.name === '小车装配实验').key);
      await page.evaluate(key => select({type:'topic', key, pk:''}, true), topic);
      await page.waitForSelector('.turn .msg-ai .bubble-body');
      await save('话题', '#pbd .turn');
      await page.locator('.turn:last-child .msg-ai .bubble-foot .ask-again').click();
      await save('再问一次', '#askMaterials .material-chip');
      await page.click('#mCancel');
      const id = await page.evaluate(() => [...M.recs.values()].find(r => r.title.startsWith('小车试装时')).id);
      await page.evaluate(id => openRecord(id, true), id);
      await page.waitForSelector('#pbd .chat .msg-ai .bubble-body');
      await save('记录详情', '#recordTrail > summary');
      await page.locator('.project-site > summary').click();
      await page.locator('#recordTrail > summary').click();
      await page.waitForSelector('.project-site[open] section', {visible:true});
      await save('展开记录', '#recordTrail[open] .transfer-list');
      await page.evaluate(key => select({type:'topic', key, pk:''}, true), topic);
      await page.waitForSelector('.turn .msg-ai .bubble-body');
      await page.locator((mobile ? '#pbd' : '#phd') + ' [data-act=handoff]').click();
      await save('交接卡', '#handoffDraft');
      await page.click('.ho [data-close]');
      await page.waitForSelector('#modal', {hidden:true});
      if (mobile) {
        await page.evaluate(() => select({type:'home'}, false));
        await page.waitForSelector('#pane.show', {hidden:true});
      }
      await page.click('#btnSet');
      await save('设置', '#sBody #tbSize');
      await page.click('#sClose');
      const debate = await page.evaluate(() => [...M.recs.values()].find(r => r.kind === 'debate').id);
      await page.evaluate(id => openRecord(id, true),debate);
      await save('辩论', '#tabs [role="tab"]');
      for (const [view,label] of [['flow','流向'],['stars','星图'],['timeline','时间线']]){
        await page.evaluate(type=>select({type}, true),view);
        await save(label, view === 'flow' ? '#dvHost svg' : '#dvHost canvas, #dvHost svg');
      }
      assert.deepEqual(errors.filter(e => !/403/.test(e)), []);
      ({page, errors} = await open('', {queue:true, theme, mobile, w:1440, h:900}));
      const wait = await page.evaluate(()=>{const r=M.running.find(r=>r.queue); select({type:'topic',key:r._tk,pk:r._pk,focus:r.id},true); return r.id;});
      await page.waitForSelector('.turn[data-rid="'+wait+'"] .typing-t');
      await page.$eval('.turn[data-rid="'+wait+'"]',el=>el.scrollIntoView({block:'center'}));
      await save('话题排队', '.turn[data-rid="'+wait+'"] .typing-t');
      await page.emulateMediaFeatures([{name:'prefers-reduced-motion', value:'reduce'}]);
      await page.evaluate(()=>select({type:'studio'},true));
      await page.waitForFunction(()=>HALL?.debugState().some(c=>c.prop==='note'),{timeout:45000});
      await save('工作室排队', '.hall3d-board-controls [data-job]');
      assert.deepEqual(errors.filter(e => !/403/.test(e)), []);
      ({page, errors} = await open('#studio=1', {terminal:true, theme, mobile, w:1440, h:900}));
      await page.emulateMediaFeatures([{name:'prefers-reduced-motion', value:'reduce'}]);
      await page.waitForFunction(() => HALL?.debugState().length && hallState().recent?.state==='done');
      const completed=await page.evaluate(() => { HALL.setCamera('seats'); return hallState().recent.id; });
      const action='.hall3d-ask[data-job="'+completed+'"]:not([hidden]) button';
      await save('工作室结论', action);
      assert.ok(await page.$eval(action,el=>el.checkVisibility() && el.getBoundingClientRect().width>0));
      assert.deepEqual(errors.filter(e => !/403/.test(e)), []);
    });
  }
  if (files.length === modes.length * 15) await run('截图 · 原生小窗和联系表', async () => {
    const nativeDir = path.join(tmp, 'widget-states');
    execFileSync('python', ['-B', '-X', 'utf8', path.join(root, '任务栏小窗.py'), '--snap-states', nativeDir],
      {cwd:root, windowsHide:true, stdio:'inherit'});
    for (const state of ['card','queued']) for (const edge of ['right','taskbar']) for (const theme of ['light','dark']) {
      const file = `state-${state}-${edge}-${theme}.png`;
      fs.copyFileSync(path.join(nativeDir,file),path.join(dir,file));
    }
    execFileSync('python', ['-B', '-X', 'utf8', path.join(__dirname, 'contact_sheet.py'), dir],
      {windowsHide:true, stdio:'inherit'});
  });
};
