const assert = require('node:assert/strict');
const path = require('node:path');
const {sample,options} = require('./e4_sample.cjs');

exports.benchmark = async ({run,open}, compare=false) => {
  const original=process.env.PANEL_E4_BASELINE, f=sample({large:true});
  if(compare && !original) throw Error('--e4-compare 需要 PANEL_E4_BASELINE 指向改前源码');
  const modes=compare?['改前','改后']:[original?'改前':'改后'];
  const values=Object.fromEntries(modes.map(mode=>[mode,{}])), idle={};
  // 两版静态资源都经同一个 HTTP 拦截器读取，避免把预览服务与本地拦截的时差算成产品变化。
  const assetRoot=mode=>mode==='改前'?original:path.resolve(__dirname,'../../..');
  // 每轮独立的无痕页，从可用的总览依次打开同样的视图。关闭页面后再开始下一轮。
  const runs=compare?10:5;
  for(let i=0;i<runs;i++) for(const mode of (i%2?[...modes].reverse():modes)){
    await run(mode+' · 800 条记录、199 个话题、最长 300 轮 · 第 '+(i+1)+' 次',async()=>{
      const {page,errors}=await open('',options(f,{assetRoot:assetRoot(mode),w:1440,h:900,init:()=>{
        const ready=()=>{if(typeof M!=='undefined' && M?.recs.size===800 && document.querySelector('.ov-recent .it')) window.e4Ready=performance.now(); else requestAnimationFrame(ready);};
        requestAnimationFrame(ready);
      }}));
      await page.waitForSelector('.ov-recent .it');await page.waitForFunction(()=>window.e4Ready);
      const result=await page.evaluate(async()=>{
        const frame=()=>new Promise(requestAnimationFrame), measurements={ready:window.e4Ready};
        const measure=async(name,change,selector)=>{
          await frame();await frame();
          const start=performance.now();change();
          while(!document.querySelector(selector)){if(performance.now()-start>20000) throw Error('等待 '+selector);await frame();}
          void document.querySelector(selector).getBoundingClientRect();
          if(name!=='renderAll') await frame();
          measurements[name]=+(performance.now()-start).toFixed(1);
        };
        const go=(name,type,key,selector)=>measure(name,()=>select({type,key},false),selector);
        const record=[...M.recs.values()].find(r=>!r._tk && r.kind==='ask');
        await measure('renderAll',()=>renderAll(),'.ov-recent .it');
        await go('topic','topic','light-0','.turn:nth-last-child(1) .bubble-body');
        if(document.querySelectorAll('.turn').length!==300) throw Error('未显示 300 轮');
        await go('flow','flow',null,'.dv-links path');
        await go('stars','stars',null,'.dv-dots circle');
        await go('timeline','timeline',null,'g.it rect');
        await go('record','rec',record.id,'.msg-ai .bubble-body');
        await go('overview','home',null,'.ov-recent .it');
        return measurements;
      });
      assert.deepEqual(errors.filter(e=>!/403/.test(e)),[]);
      for(const [name,ms] of Object.entries(result)) (values[mode][name] ||= []).push(ms);
      console.log('E4_TRIAL '+JSON.stringify({mode,...result}));
    });
  }
  for(const mode of modes){
    await run(mode+' · 总览显示且空闲 60 秒',async()=>{
      const {page}=await open('',options(f,{assetRoot:assetRoot(mode),w:1440,h:900,init:()=>{
        const interval=window.setInterval;
        window.e4Intervals=0;window.e4Long=0;
        window.setInterval=(fn,delay,...args)=>interval(()=>{window.e4Intervals++;fn(...args);},delay);
        new PerformanceObserver(list=>{for(const entry of list.getEntries()) window.e4Long+=entry.duration;}).observe({type:'longtask'});
      }}));
      await page.waitForSelector('.ov-recent .it');
      idle[mode]=await page.evaluate(async()=>{
        const start=performance.now(), count=window.e4Intervals, long=window.e4Long;
        await new Promise(r=>setTimeout(r,12000));const first12=window.e4Long-long;
        await new Promise(r=>setTimeout(r,48000));
        return {ms:performance.now()-start,intervals:window.e4Intervals-count,longTaskFirst12:first12};
      });
    });
    const medians=Object.fromEntries(Object.entries(values[mode]).map(([key,rows])=>{
      const sorted=rows.slice().sort((a,b)=>a-b), mid=Math.floor(sorted.length/2);
      return [key,+((sorted[mid]+sorted[sorted.length-1-mid])/2).toFixed(1)];
    }));
    console.log('E4_BENCH '+JSON.stringify({mode,medians,ms:values[mode],idle:idle[mode]}));
  }
};
exports.cases = api => require('./e4_views.cjs')(api,false);
exports.capture = api => require('./e4_views.cjs')(api,true);
