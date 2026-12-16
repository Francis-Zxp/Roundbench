const fs = require('node:fs');
const path = require('node:path');

const members = ['claude','codex','antigravity'];
const topic = '积木小车与轨道装配';
const question = '怎样复测车头、底盘和内侧三个固定卡扣，并在不同轨道条件准确比对试装车内载荷？';
const summary = '# 会商结论\n\n- 完整记录：transcript.md\n\n一、结论摘要\n先固定三个卡扣，在相同的试装时段复测。\n\n二、双方共识\n卡扣位置和轮轴角度应一致。\n\n三、仍存分歧\n弯道是否应单独比较，需要更多观测。\n\n五、需要人工核实的事实与文献\n复核连接件高度。\n\n六、建议的下一步\n连续三天各复测一次。';

function sample({large = false, work = false, brokenFence = false} = {}){
  const records = [], details = new Map(), statsRows = [], turns = [], sections = [];
  const count = large ? 800 : 43, roundCount = large ? 300 : 5, clock = Date.UTC(2026,11,3,14);
  const stamp = ms => new Date(ms).toISOString().slice(0,19).replace('T',' ');
  const names = [topic, ...(large ? Array.from({length:198},(_,i) => '装配观察 '+(i+1)) : [])];
  const topics = names.map((name,i) => ({key:'light-'+i, name, turns:i ? 0 : roundCount, updated:stamp(clock)}));
  const projects = Array.from({length:large ? 30 : 2},(_,i) => ({key:'Codex|'+i, name:i ? '现场记录 '+i : '积木装配演示', app:'Codex'}));
  for (let i=0; i<count; i++){
    const deb = i === count-1 || large && i >= roundCount && i % 17 === 0;
    const ti = i < roundCount ? 0 : large && i >= roundCount+37 && !deb ? 1+(i-roundCount-37)%198 : null;
    const pi = ti == null ? (deb ? 1 : 0) : ti % projects.length, e = members[i%3];
    const at = clock - (count-i)*600000, started = stamp(at), finished = stamp(at+60000);
    const id = started.replace(/[-: ]/g,'').replace(/^(.{8})/,'$1-')+(deb ? '-辩-' : '-问-')+i;
    const title = deb ? '三方复核小车的轮轴与装配' : i === roundCount ? question : (i < roundCount ? '第 '+(i+1)+' 轮 · ' : '卡扣 '+i+' · ')+['固定卡扣的位置','复核轮轴角度','核对记录时段'][i%3];
    const r = {id,kind:deb?'debate':'ask',title,origin:{id:'window-'+pi,app:'Codex',title:projects[pi].name}, project:projects[pi].key,
      state:'done', engines:deb ? [...members] : [e], labels:deb ? ['Claude · Opus 4.6 Extended','Codex · GPT-6.2 Astra High','Antigravity · Gemini 3.1 Pro'] : [e+' · sample'],
      asker:'codex',started,finished,seconds:60,result_version:'sample-'+i,u:!large && (i===1 || i===2) ? 1 : 0,flow:[]};
    if (ti !== null){r.thread=names[ti];r.thread_key=topics[ti].key; if(ti) topics[ti].turns++;}
    if (deb) Object.assign(r,{moderator_engine:'antigravity',moderator:'Antigravity · Gemini 3.1 Pro',moderator_note:'原定 Claude · Opus 出错，已换人',rounds:2});
    const answer = i === 2 && !large ? '| 位置 | 读数 |\n|:-:|--|\n| 车头 | 570 g |\n| 内侧 | 360 g |' :
      (!large && (i === 1 || i === roundCount) ? Array.from({length:i===1?36:255},(_,n) => (n+1)+' 号卡扣，复核时记录轨道条件、车轮角度、载荷与采样时间。').join('\n') :
      '保持相同的测量高度与时段，再比较车头和车身中央的载荷。') + (!large && i===roundCount ? '\n末尾原文保留。' : '');
    const view = {id:r.id,kind:r.kind,state:r.state,updated:finished,question:title,result_version:r.result_version,answer};
    if(deb) Object.assign(view,{summary,transcript:'# 会商记录\n\n## 第 0 轮 · 独立作答\n\n### 甲（Claude · sample）\n\n'+('先在车身中央记录载荷。\n'.repeat(60))+'\n### 乙（Codex · sample）\n\n确认轮轴角度。\n\n## 主持人总结（Antigravity · sample）\n\n固定三个卡扣后复测。'});
    if(ti===0){
      const to = e==='claude'?'Claude':e==='codex'?'Codex':'Antigravity';
      turns.push({id:r.id,at:finished,from:'Codex',to});
      sections.push('## '+finished+' · Codex → '+to+'\n\n'+title+'\n\n### 回复\n\n'+answer+(brokenFence && i===0 ? '\n\n```python\nprint("试装复测")' : ''));
    }
    records.push(r); details.set(id,view);
    statsRows.push({i:id,k:r.kind,e:r.engines,p:pi,tp:ti,t:started,s:r.state,sec:60,...(deb?{m:'antigravity',al:[[50,35,41],[32,18,24]],ds:[[0,1,2],[0,0,0]]}:{})});
  }
  if(work){
    for(const [idx,state] of [[5,'running'],[6,'queued']]){
      const r=records[idx]; Object.assign(r,{state,finished:null,started:stamp(Date.now()-new Date().getTimezoneOffset()*60000-60000),engines:['claude'],labels:['Claude · sample'],source:'面板',asker:'user',queue:state==='queued'?{ahead:1}:null});
      const v=details.get(r.id);Object.assign(v,{state,answer:''});
    }
  }
  const now=Date.now()/1000;
  const windowFor=(k,used,src)=>({k,used,src,at:now-60,reset:now+6000,stale_at:now+900,gone_at:now+6000,name:''});
  const quota_view={claude:[windowFor('five_hour',64,'live')],codex:[windowFor('weekly',37,'legacy')],antigravity:[windowFor('model',18,'antigravity')]};
  const common={generated:stamp(clock), records_total:count,version:'fixture'};
  const data={...common,jobs:records.slice(-300),threads:topics,quota_view,stale_clients:[{app:'Claude 桌面端',version:'2.5.0',kind:'mcp'}],
    home:'D:\\装配样本',codex_weekly_used:37,claude_quota:{used_5h:64,source:'Claude Code 状态栏',sampled:stamp(clock)},antigravity:{running:true,model_left:.82}};
  const index={...common,records,topics,kept:{}};
  const stats={...common,counts:{total:count},projects,topics,records:statsRows};
  const topicView={name:topic,md:sections.join('\n\n'),turns};
  return {records,details,topics,data,index,stats,topicView};
}

const js = body => ({status:200,contentType:'text/javascript; charset=utf-8',body});
const json = value => ({status:200,contentType:'application/json',body:JSON.stringify(value)});
const baselineAssets = new Set(['面板.html','面板素材/语言.js','面板素材/视图/数据视图.js','面板素材/语言/面板.js','面板素材/语言/数据视图.js','面板素材/场景/工作室.js','面板素材/场景/小家伙.js']);
function options(f, extra={}){
  const {route:override, assetRoot=process.env.PANEL_E4_BASELINE, ...rest}=extra;
  return {expectedRecords:f.records.length,...rest,route:async (p, method, request, url)=>{
    const custom=await override?.(p,method,request,url);
    if(custom) return custom;
    const rel=p.slice(1);
    if(assetRoot && baselineAssets.has(rel)){
      return {status:200,contentType:rel.endsWith('.html')?'text/html; charset=utf-8':'text/javascript; charset=utf-8',
        body:fs.readFileSync(path.join(assetRoot,rel))};
    }
    for(const [file,variable,value] of [['面板数据.js','COUNCIL_DATA',f.data],['面板索引.js','COUNCIL_INDEX',f.index],['面板统计.js','COUNCIL_STATS',f.stats]]){
      if(rel===file){
        const headers={ETag:'"e4-'+file.length+'-1"','X-Council-Data-Age':'1'};
        if(request.headers()['if-none-match']===headers.ETag) return {status:304,headers};
        return {...js('window.'+variable+' = '+JSON.stringify(value)+';'),headers};
      }
    }
    if(p.startsWith('/话题/')) return js('(window.COUNCIL_THREAD = window.COUNCIL_THREAD || {})["light-0"] = '+JSON.stringify(f.topicView)+';');
    if(p.startsWith('/会商记录/')){const id=p.split('/')[2];return js('(window.COUNCIL_VIEW = window.COUNCIL_VIEW || {})['+JSON.stringify(id)+'] = '+JSON.stringify(f.details.get(id))+';');}
    if(p==='/api/live') return json({t:Date.now()/1000,jobs:{}});
    if(p==='/api/remote') return json({state:'lost',enabled:true,installed:true,running:true});
    if(p==='/api/handoff') return json({preview:false,targets:members.map(id=>({id,ok:true}))});
    if(p==='/api/ask-preview') return json({ok:true,target:'claude',web:false,files:[],dirs:[],missing:[],thread:topic});
  }};
}
module.exports={sample,options,members};
