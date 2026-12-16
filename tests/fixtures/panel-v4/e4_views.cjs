const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {sample, options} = require('./e4_sample.cjs');

module.exports = async function views({run,open,root,json},capture){
  const before = capture && !!process.env.PANEL_E4_BASELINE;
  const dir = path.join(root,'workspace','截图','v4.8-E4',before ? '改前' : '改后');
  if(capture) fs.mkdirSync(dir,{recursive:true});
  const modes = capture ? ['白瓷','夜航','手机-360'] : ['白瓷','手机-360'];
  for(const mode of modes){
    const mobile=mode==='手机-360', theme=mode==='夜航'?'dark':'light';
    const opts={mobile,theme,w:1440,h:900};
    const snap=async (page,name,note='')=>{
      if(!capture) return;
      await page.evaluate(async()=>{await document.fonts.ready; await Promise.all(document.getAnimations().filter(a=>a.animationName==='wh-preview-badge').map(a=>a.finished));});
      await new Promise(r=>setTimeout(r,220));
      await page.screenshot({path:path.join(dir,mode+'-'+name+'.png')});
      if(note && mode==='白瓷') console.log('E4_SHOT '+JSON.stringify({name,note}));
    };
    const rec=async(page,id)=>{
      await page.evaluate(id=>openRecord(id,true),id);
      await page.waitForFunction(id=>OPEN?.key===id && OPEN.positioned && !!window.COUNCIL_VIEW?.[id],{},id);
      if(mobile) await page.waitForFunction(()=>getComputedStyle(document.querySelector('#pane')).transform==='none');
    };
    const view=async(page,type)=>page.evaluate(type=>select({type,sheet:type==='home'},true),type);
    const topic=async(page,id)=>{
      await page.evaluate(id=>select({type:'topic',key:'light-0',focus:id},true),id);
      await page.waitForSelector('.chat .turn .msg-ai');
    };
    await run('E4 '+mode+' · 未读、话题、表格、气泡和再问',async()=>{
      const f=sample(), {page}=await open('',options(f,opts));
      await page.click('[data-f=unread]');
      const counts=await page.evaluate(()=>[+document.querySelector('[data-f=unread] em').textContent,
        [...document.querySelectorAll('#navlist .unr')].reduce((n,b)=>n+parseInt(b.textContent),0),
        document.querySelectorAll('#navlist .it').length]);
      if(!before){
        assert.deepEqual(counts,[1,1,1]);
        assert.equal(await page.evaluate(()=>{renderNav(true);const row=document.querySelector('#navlist .it');renderNav(true);return row===document.querySelector('#navlist .it');}),true);
      }
      await snap(page,'13-未读计数');
      await page.click('[data-f=all]');
      await page.type('#q',f.records[5].title.slice(0,7));
      await page.waitForSelector('#navlist .search-excerpt');
      const title=await page.$eval('#navlist .i1>span',el=>({text:el.textContent,title:el.title}));
      if(!before) assert.equal(title.title,title.text);
      if(!mobile) await page.hover('#navlist .i1>span');
      await snap(page,'28-左栏完整题名','悬停文字 · '+(title.title||'无'));
      await page.click('#qx');
      await rec(page,f.records[2].id);
      if(!before) assert.ok(await page.$('.msg-ai table th'));
      await snap(page,'22-短横表格');
      await snap(page,'21-单轮页头');
      if(!before){
        await page.click('[data-act=record-topic]');
        await page.waitForFunction(id=>SEL.focus===id && document.querySelector('.turn.hit')?.dataset.rid===id,{},f.records[2].id);
        assert.equal(await page.$eval('#navlist .it.cur',b=>b.dataset.key),'t:light-0');
      }
      await topic(page,f.records[4].id);
      const jump='.turn.hit .bubble-time';
      await page.$eval(jump,b=>b.scrollIntoView({block:'center'}));
      if(!before){
        assert.equal(await page.$eval(jump,b=>getComputedStyle(b,'::before').maskImage.startsWith('url(') && getComputedStyle(b,'::before').width==='14px' && getComputedStyle(b).textDecorationLine==='none'),true);
        if(!mobile){await page.hover(jump);assert.equal(await page.$eval(jump,b=>getComputedStyle(b).textDecorationLine),'underline');await page.mouse.move(0,0);}
      }
      await snap(page,'17-气泡脚注');
      await page.evaluate(id=>askAgain(id),f.records[4].id);
      await page.waitForSelector('#selPrompt');
      await page.focus('#selPrompt');
      const short=await page.$eval('#selPrompt',e=>[e.clientHeight,parseFloat(getComputedStyle(e).lineHeight),parseFloat(getComputedStyle(e).outlineOffset)]);
      if(!before){assert.ok(short[2]<=-2); assert.ok(short[0]>=short[1]*4 && short[0]<short[1]*6);}
      await snap(page,'11-再问焦点');
      await snap(page,'12-短问题');
      await page.$eval('#selPrompt',e=>{e.value='每个时段记录载荷。\n'.repeat(45);e.dispatchEvent(new Event('input'));});
      if(!before) assert.ok(await page.$eval('#selPrompt',(e,h)=>e.clientHeight>h+20 && e.clientHeight<=innerHeight/2+1,short[0]));
      await snap(page,'12-长问题'); await page.click('#mCancel');
      await page.click('#phd .pmore');
      await snap(page,'20-阅读菜单');
      if(!before){
        await page.click('#pmenu [data-act=expand-all]');
        await page.waitForFunction(()=>document.querySelectorAll('.bubble-more[aria-expanded=true]').length>0 && !document.querySelector('.bubble-body.clamp'));
        await page.click('#phd .pmore');await page.click('#pmenu [data-act=collapse-all]');
        await page.waitForSelector('.bubble-body.clamp');
        const earlier='.turn[data-rid="'+f.records[1].id+'"]';
        await page.$eval(earlier+' .bubble-more',b=>b.click());
        await page.waitForFunction(sel=>!document.querySelector(sel+' .msg-ai .bubble-body.clamp'),{},earlier);
        await page.evaluate(()=>{PANE_SIG=''; delete OPEN.rsig; paneTopic(true);});
        await page.waitForFunction(sel=>document.querySelector(sel+' .bubble-more')?.getAttribute('aria-expanded')==='true',{},earlier);
        await page.reload(); await page.waitForFunction(()=>M && X); await topic(page);
        assert.equal(await page.evaluate(()=>ss.get('expandAll',null)),false);
      } else await page.keyboard.press('Escape');
      f.topicView.md = sample({brokenFence:true}).topicView.md;
      await rec(page,f.records[0].id);
      await page.evaluate(()=>{delete window.COUNCIL_THREAD['light-0'];});
      await topic(page);
      await page.waitForFunction(n=>document.querySelectorAll('#pbd .turn').length===n,{},before ? 1 : 5);
      if(!before) await page.$eval('.turn:nth-last-child(2)',e=>e.scrollIntoView({block:'center'}));
      await snap(page,'19-未闭合代码围栏');
    });
    await run('E4 '+mode+' · 辩论、星图、成员和额度',async()=>{
      const f=sample({work:true}), {page}=await open('',options(f,opts));
      const debate=f.records.at(-1);
      await rec(page,debate.id);
      await page.waitForSelector(before?'.jr':'.sum-sections');
      if(!before){
        assert.equal(await page.$('#pbd .jr'),null);
        assert.deepEqual(await page.$$eval('.sum-sections button',ns=>ns.map(n=>n.textContent)),['结论摘要','共识','仍存分歧','需要核实','下一步']);
        await page.locator('.sum-sections button:last-child').click();
        assert.equal(await page.evaluate(()=>document.activeElement.id),'sum-part-5');
        await page.$eval('#pbd',e=>{e.scrollTop=0;});
        assert.equal(await page.$eval('.pmeta',m=>m.scrollWidth<=m.clientWidth+1 && getComputedStyle(m).maskImage==='none'),true);
        if(!mobile) assert.ok(await page.$eval('.pmeta',m=>m.offsetHeight>26));
      }
      await snap(page,'14-结论'); await snap(page,'18-三方页头'); await snap(page,'24-主持人接手');
      await page.click('#tab-tr');
      await page.waitForSelector(before?'.chat .modcard':'.jr .jr-grid');
      await snap(page,'14-讨论过程');
      if(!before){assert.equal(await page.$eval('#pbd',e=>e.firstElementChild.matches('.jr')),true);
        assert.equal(await page.$eval('.mchip.mod small',e=>e.textContent),'接手');}
      await view(page,'stars'); await page.waitForSelector('.dv4-lab text');
      if(!before) await page.waitForFunction(()=>[...document.querySelectorAll('.dv4-lab text')].some(n=>n.textContent.includes('未归话题37')));
      await snap(page,'15-未归话题');
      await view(page,'studio'); await page.waitForSelector('#hallHost canvas'); await page.waitForSelector('.hall3d-board-controls [data-job]');
      await page.waitForFunction(()=>performance.getEntriesByName('hall:first-frame').length && Number(getComputedStyle(document.querySelector('.hall3d-canvas')).opacity)>.95);
      const cast=(mobile?'#hallCastM':'#hallCast')+' .cast[data-eng=claude]';
      await page.$eval(cast,e=>e.scrollIntoView({block:'center'}));
      if(!before){
        const rows=await page.$$eval(cast+' .office-link',ns=>Object.fromEntries(ns.map(b=>[b.dataset.id,b.querySelector('small')?.textContent])));
        assert.equal(rows[f.records[5].id],'回答中');assert.match(rows[f.records[6].id],/排队/);
      }
      await snap(page,'16-成员各场状态');
      if(!mobile) await page.setViewport({width:1080,height:900});
      await view(page,'home'); await page.waitForSelector('.ov-recent');
      if(!before){
        const chips=await page.$$eval('#homeQuota [data-quota-chip]',ns=>ns.map(n=>n.textContent));
        assert.deepEqual(chips.sort(),['36%','63%','82%']);
        assert.equal(await page.$eval('#pbd',e=>e.firstElementChild.id),'homeQuota');
      }
      await snap(page,'23-紧凑额度');
      if(!before){
        await page.click('[data-quota-chip=codex]');assert.match(await page.$eval('#homeQuota .qm .qd',e=>e.innerText),/周|采样/);
        if(!mobile){await page.setViewport({width:1440,height:900});await page.waitForFunction(()=>!document.querySelector('#homeQuota'));}
      }
    });
    await run('E4 '+mode+' · 交接全文、本机入口和设置',async()=>{
      const f=sample(),posts=[];
      const {page}=await open('',options(f,{...opts,route:(p,m,r)=>{
        if(p==='/api/handoff' && m==='POST'){const b=JSON.parse(r.postData());posts.push(b);
          return json({ok:true,how:'draft',topic:b.topic,brief:b.brief+'\n'+b.topic});}
      }}));
      await rec(page,f.records[5].id);
      await page.evaluate(()=>handoffSelected()); await page.waitForSelector('#handoffDraft');
      await page.click('.ho-tg [data-e=claude]'); await page.waitForFunction(()=>!document.querySelector('#handoffCopy').disabled);
      await page.focus('#handoffDraft');
      if(!before) assert.ok(await page.$eval('#handoffDraft',e=>parseFloat(getComputedStyle(e).outlineOffset)<=-2));
      await snap(page,'11-交接焦点'); await snap(page,'25-完整简报','编辑框 · '+await page.$eval('#handoffDraft',e=>e.value.length)+' 字符');
      await page.evaluate(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>{window.e4Copied=t;}}}));
      await page.click('#handoffCopy'); await page.waitForFunction(()=>!!window.e4Copied);
      if(!before){
        assert.equal(posts.length,0);assert.ok((await page.evaluate(()=>window.e4Copied)).includes(f.details.get(f.records[5].id).answer));
        assert.equal(await page.$eval('#handoffDraft',e=>e.value),await page.evaluate(()=>window.e4Copied));
      }
      await snap(page,'26-独立记录复制','复制 '+await page.evaluate(()=>window.e4Copied.length)+' 字符，建话题请求 '+posts.length+' 次'); await page.click('.ho [data-close]');
      if(mobile) await page.evaluate(()=>select({type:'home'},false));
      await page.click('#btnSet'); await page.waitForSelector('#swAuto');
      await page.waitForFunction(()=>getComputedStyle(document.querySelector('#setDrawer')).transform==='none');
      await page.$eval('#swAuto',e=>e.closest('.sh').scrollIntoView({block:'center'}));
      if(!before) assert.match(await page.$eval('#swAuto',e=>e.closest('.sh').querySelector('b').title),/键盘焦点/);
      if(!mobile) await page.hover('.sh:has(#swAuto) b');
      await snap(page,'30-自动开窗','悬停文字 · '+await page.$eval('.sh:has(#swAuto) b',e=>e.title));
      await page.click('#sClose');
      await page.setJavaScriptEnabled(false); await page.reload({waitUntil:'load'});
      if(!before) assert.equal(await page.$eval('noscript a',a=>decodeURI(a.href)),'http://127.0.0.1:8765/面板.html');
      await snap(page,'27-无脚本入口'); await page.setJavaScriptEnabled(true);
    });
    await run('E4 '+mode+' · 旧主题继承',async()=>{
      const f=sample(), legacy=mode==='白瓷'?'light':mode==='夜航'?'dark':'auto';
      const migrated=await open('',options(f,{...opts,legacyTheme:legacy}));
      if(!before){
        const themeState=await migrated.page.evaluate(()=>[curTheme(),themePref(),autoTheme()]);
        assert.equal(themeState[0],legacy==='auto'?themeState[2]:legacy);assert.equal(themeState[1],legacy);
      }
      await snap(migrated.page,'29-继承主题');
    });
  }
  if(!capture) await require('./e4_migration.cjs')({run,open,json});
};
