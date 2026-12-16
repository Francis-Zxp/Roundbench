const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {sample, options} = require('./e4_sample.cjs');

module.exports = async ({run, open, json, root}) => {
  const capture = async (page,name) => {
    const f2 = process.argv.includes('--f2-evidence');
    if (f2 ? !/质询草稿|改动已更新|重问重新选行|删除保护/.test(name) : !process.argv.includes('--f1-evidence')) return;
    const folder = path.join(root,'workspace','截图',f2?'v4.10':'v4.9',f2?'F2':'F1');
    fs.mkdirSync(folder,{recursive:true});
    await page.evaluate(()=>document.fonts.ready);
    await page.waitForFunction(()=>{const badge=document.querySelector('[style*="wh-preview-badge"]');return !badge || +getComputedStyle(badge).opacity===0;});
    await page.screenshot({path:path.join(folder,name+'.png')});
  };
  const record = () => {
    const f=sample(), r=f.records[2];
    f.details.get(r.id).omitted=16;
    f.details.get(r.id).project={root:'D:/积木演示',branch:'review/toy-demo',head:'7a22672ebc',dirty:4};
    return {f,r};
  };
  for (const [theme,lang,brand,mobile] of [['light','en','Roundbench',false],['dark','ko','라운드벤치',false],['light','zh','Roundbench',true]]){
    const mode=mobile?'手机360':theme==='light'?'白瓷':'夜航';
    await run('F1 A2-26 话题入口与安装品牌 '+mode, async()=>{
      const {f,r}=record();let reads=0;
      const {page}=await open('#record='+r.id,options(f,{theme,mobile,w:1440,h:900,route:p=>{if(p==='/api/diff')reads++;}}));
      await page.evaluate(l=>setLang(l),lang);await page.waitForSelector('[data-whole]');
      const text={en:'16 items omitted · View topic',ko:'항목 16개 생략 · 주제 보기',zh:'已略去 16 条 · 查看话题'}[lang];
      assert.equal(await page.$eval('[data-whole]',el=>el.textContent),text);
      assert.equal(await page.$eval('#brandBtn .ttl',el=>el.textContent),brand);
      assert.equal((await page.title()).split(' · ')[0],brand);
      if(lang!=='zh') await page.waitForFunction(l=>decodeURI(document.querySelector('link[rel=manifest]').href).includes('安装-'+l+'.webmanifest'),{},lang);
      const manifest=await page.evaluate(async()=>{
        const link=document.querySelector('link[rel=manifest]');
        const response=await fetch(link.href);
        if (!response.ok) throw Error('manifest HTTP '+response.status);
        const data=await response.json();
        return {...data,id:new URL(data.id,link.href).href,icons:data.icons.map(icon=>new URL(icon.src,link.href).href)};
      });
      assert.equal(manifest.name,brand);assert.equal(manifest.short_name,brand);
      const identity=await page.evaluate(m=>new URL(m.id,location.href).href===new URL('面板.html',location.href).href,manifest);
      assert.ok(identity);assert.equal(manifest.icons.length,9);
      assert.ok(manifest.icons.every(icon=>decodeURI(new URL(icon).pathname).startsWith('/面板素材/图标')));
      assert.equal(manifest.lang,lang==='zh'?'zh-CN':lang);
      if(mobile){
        await page.locator('.project-site summary').click();await page.waitForSelector('.project-site[open]');
        assert.equal(await page.$('[data-act=diff-load]'),null);
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      }
      await capture(page,mode+'-话题入口-'+lang);
      await page.locator('[data-whole]').click();await page.waitForFunction(()=>SEL.type==='topic' && !SEL.focus);await page.waitForFunction(n=>document.querySelectorAll('.turn[data-rid]').length===n,{timeout:20000},f.topicView.turns.length);
      assert.equal(await page.$$eval('.turn[data-rid]',els=>els.length),f.topicView.turns.length);
      assert.equal(reads,0);
      if(mobile && process.argv.includes('--f1-evidence')){
        await page.evaluate(()=>select({type:'home'},false));
        for(const [language,brandName,appearance] of [['en','Roundbench','light'],['ko','라운드벤치','dark']]){
          await page.evaluate(([l,t])=>{setLang(l);theme(t);},[language,appearance]);
          await page.waitForFunction(name=>{
            const brand=document.querySelector('#brandBtn .ttl'),r=brand.getBoundingClientRect();
            return brand.textContent===name && document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)?.closest('#brandBtn');
          },{},brandName);
          await capture(page,mode+'-品牌-'+language);
        }
      }
    });
  }
  await run('F1 旧服务未提供语言清单时仍保留同一安装入口',async()=>{
    const {page}=await open('',{route:p=>p==='/面板素材/语言/安装-en.webmanifest'?json({},404):null});
    const result=await page.evaluate(async()=>{
      setLang('en');
      await installLocales.get('en');
      return [document.querySelector('meta[name=application-name]').content,manifestLink.href===manifestSource.href];
    });
    assert.deepEqual(result,['Roundbench',true]);
  });
  const rows = (a,b) => [
    {t:' ',old:9,new:15,text:'[toy-demo]'}, {t:'-',old:10,new:null,text:a}, {t:'-',old:11,new:null,text:'angle = 30'},
    {t:'+',old:null,new:16,text:b}, {t:'+',old:null,new:17,text:'angle = 45'}];
  for (const [theme,lang] of [['light','zh'],['dark','ko']]){
    const mode=theme==='light'?'白瓷':'夜航';
    await run('F1 项目现场连续选行、复制与 409 草稿 '+mode,async()=>{
      const {f,r}=record(), requests=[];let reads=0;
      const diff=()=>({root:'D:/积木演示',at:'2026-12-05 12:00:00',truncated:true,files:[
        {path:'卡扣/设置.ini',staged:true,binary:false,hunks:[{old_start:9,new_start:15,lines:rows(reads===1?'height = 75':'height = 80','height = 90')}]},
        {path:'卡扣/设置.ini',staged:false,binary:false,hunks:[{old_start:9,new_start:15,lines:rows('height = 90','height = 95')}]},
        {path:'现场.png',staged:false,binary:true,hunks:[]},{path:'新增记录.txt',staged:false,binary:false,hunks:[]}]});
      const {page}=await open('#record='+r.id,options(f,{theme,w:1440,h:900,route:(p,method,request,url)=>{
        if(p==='/api/diff'){assert.equal(url.searchParams.get('ref'),r.id);reads++;return json(diff());}
        if(p==='/api/ask' && method==='POST'){
          requests.push(JSON.parse(request.postData()));
          return requests.length===1?json({ok:false,error:'changed'},409):json({ok:true,id:f.records[0].id});
        }
      }}));
      await page.evaluate(l=>setLang(l),lang);await page.waitForSelector('.project-site');
      await page.click('.project-site summary');assert.equal(reads,0);
      await page.click('[data-act=diff-load]');await page.waitForSelector('.diff-file');
      assert.equal(reads,1);assert.equal(await page.$$eval('.diff-file',els=>els.length),4);
      const unavailable=lang==='ko'?'줄 단위 미리보기 불가':'无法逐行预览';
      for(const n of [2,3])assert.ok((await page.$eval('.diff-file[data-file="'+n+'"]',el=>el.innerText)).includes(unavailable));
      const row=(f,i)=>'.diff-file[data-file="'+f+'"] [data-line="'+i+'"]';
      assert.deepEqual(await page.$$eval(row(0,1)+' small,'+row(0,1)+' i',els=>els.map(el=>el.textContent)),['10','−']);
      assert.deepEqual(await page.$$eval(row(1,3)+' small,'+row(1,3)+' i',els=>els.map(el=>el.textContent)),['16','+']);
      const drag=async(a,b)=>{
        const start=await page.$eval(a,el=>{const r=el.getBoundingClientRect();return [r.x+50,r.y+r.height/2];});
        const end=await page.$eval(b,el=>{const r=el.getBoundingClientRect();return [r.x+55,r.y+r.height/2];});
        await page.mouse.move(...start);await page.mouse.down();await page.mouse.move(...end,{steps:6});await page.mouse.up();
      };
      await drag(row(0,1),row(0,2));
      assert.equal(await page.$$eval('.diff-line[aria-pressed=true]',els=>els.length),2);
      await page.click(row(0,2));await page.keyboard.down('Shift');await page.click(row(0,3));await page.keyboard.up('Shift');
      assert.equal(await page.$eval('.diff-action',el=>el.hidden),false);   // 同时选了 − 和 + 行：取新侧，照常能质询（v4.10.4 C2-12）
      assert.ok(await page.$$eval('.diff-line[aria-pressed=true]',els=>els.length>0&&els.every(el=>el.querySelector('i')?.textContent!=='−')));
      await page.click(row(0,1));await page.keyboard.down('Shift');await page.click(row(0,2));await page.keyboard.up('Shift');
      assert.equal(await page.$$eval('.diff-line[aria-pressed=true]',els=>els.length),2);
      await capture(page,mode+'-当前改动-选行');
      await page.click('.diff-action');await page.waitForSelector('#selPrompt',{visible:true});
      const original=await page.$eval('#selPrompt',el=>el.value);
      assert.doesNotMatch(original,/卡扣\/设置.ini|height = 75/);
      assert.match(await page.$eval('#selExcerpt',el=>el.textContent),/10–11\nheight = 75\nangle = 30/);
      await page.click('.sel-targets [data-e=antigravity]');
      assert.equal(await page.$eval('#mOk',el=>el.textContent),lang==='zh'?'复制摘录':'발췌문 복사');
      await page.evaluate(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async s=>window.copiedExcerpt=s},configurable:true}));
      await page.click('#mOk');assert.match(await page.evaluate(()=>window.copiedExcerpt),/height = 75/);assert.equal(requests.length,0);
      await page.click('.sel-targets [data-e=codex]');await page.$eval('#selPrompt',el=>el.value+='\n复核测量依据。');
      await capture(page,mode+'-质询草稿');
      await page.$eval('#mOk',el=>{el.click();el.click();});await page.waitForSelector('#selNote button');
      assert.equal(requests.length,1);assert.equal(requests[0].ref,r.id);
      assert.deepEqual(requests[0].quote,{path:'卡扣/设置.ini',side:'old',start:10,end:11,text:'height = 75\nangle = 30',staged:true});
      assert.doesNotMatch(requests[0].prompt,/height = 75/);
      assert.ok(requests[0].request_id);assert.equal(await page.$eval('#selPrompt',el=>el.value),original+'\n复核测量依据。');
      assert.equal(await page.$eval('#selNote button',el=>el.textContent),lang==='zh'?'改动已更新 · 重新读取':'변경 사항이 달라짐 · 다시 읽기');
      await capture(page,mode+'-改动已更新');
      await page.click('#selNote button');await page.waitForSelector('.diff-line');assert.equal(reads,2);
      await page.click(row(1,3));await page.keyboard.down('Shift');await page.keyboard.press('ArrowDown');await page.keyboard.up('Shift');
      await page.click('.diff-action');const revised=await page.$eval('#selPrompt',el=>el.value);
      assert.equal(revised,original+'\n复核测量依据。');
      assert.match(await page.$eval('#selExcerpt',el=>el.textContent),/16–17\nheight = 95\nangle = 45/);
      await page.click('#mOk');await page.waitForFunction(id=>SEL.type==='rec'&&SEL.key===id,{},f.records[0].id);
      assert.deepEqual(requests[1].quote,{path:'卡扣/设置.ini',side:'new',start:16,end:17,text:'height = 95\nangle = 45',staged:false});
    });
  }
  await run('F2 删除预览列出所有保留原因',async()=>{
    const {f,r}=record();
    const reasons=['装配记录 A · 已标为保留','装配记录 B · 已标为保留','装配记录 C · 无法核对所属项目，已保留',
      '装配话题 · 记录归属无法确认，已保留话题','依赖无法确认，已保留外部会话文件 · 装配记录 D'];
    const {page}=await open('#record='+r.id,options(f,{w:1440,h:900,route:p=>{
      if(p==='/api/delete') return json({ok:true,dry_run:true,records:0,topics:0,record_ids:[],topic_keys:[],kept_skipped:2,skipped:reasons});
    }}));
    await page.locator('#phd .pmore').click();await page.locator('#pmenu [data-act=del]').click();
    await page.waitForSelector('.pv .sk li');
    assert.deepEqual(await page.$$eval('.pv .sk li',rows=>rows.map(r=>r.textContent)),reasons);
    assert.ok(await page.$eval('#mOk',el=>el.disabled));
    await capture(page,'白瓷-删除保护');
  });
  await run('F2 再问一次恢复摘录，409 后在原项目重新选行',async()=>{
    const {f,r}=record(), source=f.records[0].id, sent=[], reads=[];
    const quote={path:'现场.txt',side:'new',staged:false,start:16,end:16,text:'prior line'};
    const {page}=await open('#record='+r.id,options(f,{w:1440,h:900,route:(p,method,request,url)=>{
      if(p==='/api/ask-preview') return json({ok:true,target:'claude',web:false,files:[],dirs:[],missing:[],quote,quote_ref:source});
      if(p==='/api/diff'){
        reads.push(url.searchParams.get('ref'));
        return json({files:[{path:quote.path,staged:false,hunks:[{lines:[{t:'+',old:null,new:16,text:'updated line'}]}]}]});
      }
      if(p==='/api/ask' && method==='POST'){
        sent.push(JSON.parse(request.postData()));
        return sent.length===1?json({ok:false,error:'changed'},409):json({ok:true,id:source});
      }
    }}));
    await page.waitForSelector('[data-act=ask-again]');await page.click('[data-act=ask-again]');
    await page.waitForFunction(()=>document.querySelector('#selExcerpt')?.textContent.includes('prior line'));
    await page.$eval('#selPrompt',el=>el.value='保留我的问题');
    await page.click('#mOk');await page.locator('#selNote button').click();await page.waitForSelector('#modal .diff-line');
    await page.click('#modal .diff-line');await capture(page,'白瓷-重问重新选行');
    await page.click('#modal .diff-action');
    assert.equal(await page.$eval('#selPrompt',el=>el.value),'保留我的问题');
    assert.match(await page.$eval('#selExcerpt',el=>el.textContent),/updated line/);
    await page.click('#mOk');await page.waitForFunction(id=>SEL.key===id,{},source);
    assert.deepEqual(reads,[source]);
    assert.equal(sent[1].ref,r.id);assert.equal(sent[1].again,true);
    assert.equal(sent[1].quote.text,'updated line');assert.equal(sent[1].prompt,'保留我的问题');
  });
  await run('F1 设计预览的固定差异通过真实 HTTP 按需读取',async()=>{
    const {page}=await open();
    await page.evaluate(()=>openRecord([...M.recs.values()].find(r=>r.title==='装配比对 01').id,true));
    await page.waitForSelector('.project-site');await page.click('.project-site summary');
    await page.click('[data-act=diff-load]');await page.waitForSelector('.diff-line');
    const texts=await page.$$eval('.diff-line code',els=>els.map(e=>e.textContent));assert.deepEqual(texts,['timeout = 10','timeout = 20']);
  });
};
