/* 辩论的结论（v4.12）：
   1. 主持人看不到谁是谁，结论里写的是甲、乙、丙；显示时换成头像加名字，读的人不用回上面对照。复制、导出的仍是原文。
   2. 「仍存分歧」按条拆开：两边各一栏，写各自最强的论点，下面一行是什么能分出对错。拆不出来就照原样显示。
   3. 列表里辩论那一行写「＝ 一致」或「≠ 2 处分歧」。分歧不是出错，用中性的颜色。 */
window.Verdict = (() => {
  'use strict';
  const SEATS = {甲:0, 乙:1, 丙:2}, KEYS = ['a', 'b', 'c'];
  /* 「甲醛、乙醇、甲基、指甲、丙午年」不是在说人 */
  const CHEM = /^(?:[二三四五六]?[醛烷苯酸醇胺酯醚酮酚烯炔腈肼氧氯溴碘氟氰酰脒脲]|基(?![于本]))/;
  const NEXT = {甲:/^[骨板壳状级型亢沟胄鱼虫流肝]/, 乙:/^[级型肝流脑]/, 丙:/^[级型肝纶]/};
  const YEAR = /^[子寅辰午申戌丑卯巳未酉亥](?:年|战争|海战)/, PREV = /[指装铠盔龟花鳞马趾爪兜某太片]/;
  /* 第 i 个字是不是在说一位参与者：是就返回占几个字（甲、甲方），不是返回 0 */
  function party(s, i){
    const c = s[i], next = s.slice(i + 1, i + 8);
    if (!(c in SEATS)) return 0;
    if (/^方(?![法案式向面程])/.test(next)) return 2;
    if (PREV.test(s[i - 1] || '') || NEXT[c].test(next) || CHEM.test(next) || YEAR.test(next) || /^等[奖级医生]/.test(next)) return 0;
    return 1;
  }
  const talks = s => { for (let i = 0; i < s.length; i++) if (party(s, i)) return true; return false; };

  /* ---------- 名字 ---------- */
  const seats = r => (r?.engines || []).slice(0, 3).map(e => isEng(e) ? engId(e) : null);
  function chip(r, k, size = 16){
    const es = seats(r), e = es[k]; if (!e) return '';
    const twice = es.filter(x => x === e).length > 1;   // 同一位成员坐两席：名字后面留着甲、乙
    return `<span class="vn">${av(e, size)}${esc(mname(e))}${twice ? `<small>${esc(roleName('甲乙丙'[k]))}</small>` : ''}</span>`;
  }
  /* 只看共识里一条的末尾。加粗里的括号后面还接着正文，也算句中。 */
  function agreement(n, es){
    const m = n.data.match(/（(仅[甲乙丙]|[甲乙丙](?:、[甲乙丙]){1,2})）(?=[。.!！?？]?\s*$)/);
    if (!m || !n.parentElement.closest('#sum-part-1 :is(li,p)')) return;
    for (let el = n; !el.matches?.('li,p'); el = el.parentElement){
      let after = el.nextSibling;
      while (after?.nodeType === 3 && !after.data.trim()) after = after.nextSibling;
      if (after) { if (after.nodeName !== 'BR') return; break; }
    }
    const who = es.filter((_, i) => m[1].includes('甲乙丙'[i]));
    if (who.length !== m[1].match(/[甲乙丙]/g).length) return;
    const label = tr(who.length === 1 ? 'flow.only' : 'flow.agreedBy', {names:LANG() === 'en'
      ? new Intl.ListFormat('en').format(who.map(mname)) : who.map(mname).join(LANG() === 'zh' ? '、' : ', ')});
    const row = document.createElement('span'); row.className = 'vn-agree'; row.title = label;
    row.setAttribute('role', 'img'); row.setAttribute('aria-label', label);
    row.innerHTML = who.map(e => av(e, 18)).join('');
    n.data = n.data.slice(0, m.index) + n.data.slice(m.index + m[0].length).trimEnd(); n.after(row);   // 句号留在字后面，头像跟在最后
  }
  function names(root, r){
    const es = seats(r), walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), found = [];
    for (let n; (n = walk.nextNode());) if (/[甲乙丙]/.test(n.data) && !n.parentElement?.closest('code,pre,a,.vn')) found.push(n);
    const distinct = es.every(isMem) && new Set(es).size === es.length;
    for (const n of found){
      if (distinct) agreement(n, es);
      const s = n.data; let h = '', at = 0;
      for (let i = 0; i < s.length; i++){
        const len = party(s, i), k = SEATS[s[i]];
        if (!len || !es[k]) continue;
        h += esc(s.slice(at, i)) + chip(r, k); i += len - 1; at = i + 1;
      }
      if (!at) continue;
      const t = document.createElement('template'); t.innerHTML = h + esc(s.slice(at)); n.replaceWith(t.content);
    }
  }

  /* ---------- 仍存分歧：拆成一条一条 ---------- */
  const NOUN = '(?:论点|论据|观点|主张|立场|理由|看法|说法)', STRONG = '(?:最强|主要|核心|最有力)?(?:的)?';
  const WHO = `([甲乙丙])方?(?:的)?${STRONG}(?:${NOUN}(?:\\*\\*)?\\s*(?:[：:]|是(?!否)|为(?!什么))|(?:\\*\\*)?\\s*[：:]|(?=认为|主张|坚持|强调|指出|担心|倾向))`;
  const JUDGE = '([^；;。：:\\n*|]{0,16}?(?:裁决|判据|判别|分出对错)[^；;。：:\\n*|]{0,12})(?:\\*\\*)?\\s*[：:]';
  const LABEL = () => new RegExp(`(^|[；;。/｜]\\s*|[：:]\\s*|\\s[—–-]\\s*)(?:\\*\\*)?(?:${WHO}|${JUDGE})\\s*(?:\\*\\*)?`, 'g');
  const tidy = s => String(s || '').trim().replace(/^(?:\*\*\s*[：:]?\s*)(?=[^*]*$)/, '').replace(/[；;，,]\s*$/, '').trim();
  /* 一行里可能写了好几个人的话：「是否分层：甲……；乙……；裁决证据：……」 */
  function cut(text){
    const out = [], rx = LABEL(); let at = 0, who = '';
    for (let m; (m = rx.exec(text));){
      const head = m.index + (/^[；;。]/.test(m[1]) ? 1 : 0);
      out.push([who, tidy(text.slice(at, head).replace(/[：:]\s*$/, ''))]);
      who = m[2] ? KEYS[SEATS[m[2]]] : 'v'; at = rx.lastIndex;
    }
    out.push([who, tidy(text.slice(at))]);
    return out.filter(([w, b]) => w || b);
  }
  const plain = s => tidy(s).replace(/^#+\s*/, '').replace(/\*\*/g, '').replace(/^(?:分歧|争议)\s*[一二三四五六七八九十\d]+\s*[：:、.．]?\s*/, '').replace(/[：:]\s*$/, '').trim();
  function table(rows){
    const cells = l => l.trim().replace(/^\||\|$/g, '').split('|').map(x => x.trim()), head = cells(rows[0]);
    const col = head.map(h => { const m = h.match(/[甲乙丙]/); return m && party(h, h.indexOf(m[0])) ? KEYS[SEATS[m[0]]] : /裁决|判据|证据|实验/.test(h) ? 'v' : ''; });
    if (new Set(col.filter(x => x && x !== 'v')).size < 2) return null;
    return rows.slice(1).filter(l => !/^[\s|:\-]+$/.test(l)).map(l => { const x = {title:'', a:'', b:'', c:'', v:''}; cells(l).forEach((t, i) => { if (col[i]) x[col[i]] = t; else if (!/^\d*$/.test(t)) x.title = x.title || plain(t); }); return x; });
  }
  const sides = x => KEYS.filter(k => x[k]).length;
  function issues(text){
    const lines = String(text || '').split('\n'), rows = lines.filter(l => /^\s*\|.*\|\s*$/.test(l));
    if (/^\s*(`{3,}|~{3,})/m.test(text)) return null;
    if (rows.length >= 3){ const list = table(rows); return list?.length && list.every(x => sides(x) > 1) ? {list, notes:[]} : null; }
    const list = [], notes = []; let cur = null, last = '', gap = false;
    const fresh = title => { cur = {title:plain(title), a:'', b:'', c:'', v:''}; last = ''; list.push(cur); };
    for (const raw of lines){
      if (!raw.trim()){ gap = true; continue; }
      const m = raw.match(/^(\s*)(#{1,6}\s+|[-*•]\s+|\d+[.、)）]\s*|[（(]\d+[）)]\s*)?(.*)$/), sign = (m[2] || '').trim(), body = m[3].trim();
      const top = /[\d#]/.test(sign) || /^\*\*[^*]+\*\*\s*[：:]?$/.test(body);
      cut(body).forEach(([who, said], i) => {
        if (who){ if (!cur || cur[who]) fresh(''); cur[who] = said; last = who; return; }
        if (i || !said) return;
        if (!cur || top || (sign && sides(cur) > 1 && !/^\s{2,}/.test(m[1]))) return fresh(said);
        if (gap && !sign && sides(cur) > 1) return void notes.push(said);
        if (last) cur[last] += (cur[last] ? '\n' : '') + (sign ? '- ' : '') + said; else cur.title = plain([cur.title, said].filter(Boolean).join(' '));
      });
      gap = false;
    }
    return list.length && list.every(x => sides(x) > 1) ? {list, notes} : null;
  }
  const SCALE = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 2.4v11M5 13.4h6M3 4.4h10M3.4 4.6 1.7 9a2 2 0 0 0 3.6 0L3.6 4.6M12.4 4.6 10.7 9a2 2 0 0 0 3.6 0l-1.7-4.4"/></svg>';
  function issueHTML(x, r){
    const on = KEYS.filter((k, i) => x[k] && seats(r)[i]), es = seats(r);
    return `<article class="vs">${x.title ? `<h4><i aria-hidden="true">≠</i><span>${inline(x.title)}</span></h4>` : ''}<div class="vs-c" data-n="${on.length}">`
      + on.map(k => { const i = KEYS.indexOf(k), e = es[i]; return `<div class="vs-p" style="--ec:${ecss(e)}"><div class="vs-n">${chip(r, i, 24)}</div>${md(x[k])}</div>`; }).join('')
      + `</div>${x.v ? `<div class="vs-v" title="${esc(tr('flow.judge'))}">${SCALE}<span class="sr">${esc(tr('flow.judge'))}</span>${md(x.v)}</div>` : ''}</article>`;
  }

  /* 每一段的标题：主持人常常只写一行「一、结论摘要」，和正文挨在一起、同一个样子，换成小标题 */
  function headings(box){
    for (const s of box.querySelectorAll('section[id^="sum-part-"]')){
      const p = s.querySelector('.md > :first-child'); if (p?.tagName !== 'P') continue;
      const [first, ...rest] = p.innerHTML.split('<br>'), t = document.createElement('i'); t.innerHTML = first;
      const words = t.textContent.trim(); if (!words || words.length > 30 || /[。；;]|[：:]./.test(words)) continue;
      const h = document.createElement('h3'); h.textContent = words.replace(/[：:]$/, ''); p.before(h);
      if (rest.length) p.innerHTML = rest.join('<br>'); else p.remove();
    }
  }
  /* 给记录页用：把 conclusionHTML() 画好的结论换成带名字的。题目自己就用甲、乙编号时不换，免得张冠李戴 */
  function dress(html, summary, r, question){
    if (!html || !seats(r).some(Boolean)) return html;
    const box = document.createElement('div'); box.innerHTML = html; headings(box);
    if (talks(String(question || ''))) return box.innerHTML;
    const sec = box.querySelector('#sum-part-2'), text = sec && sectionText(summary);
    const got = text && issues(text);
    if (got){
      const head = sec.querySelector('.md > :first-child');
      sec.innerHTML = `<div class="md">${head ? head.outerHTML : ''}</div>${got.list.map(x => issueHTML(x, r)).join('')}${got.notes.length ? md(got.notes.join('\n\n')) : ''}`;
    }
    names(box, r);
    return box.innerHTML;
  }
  /* 「仍存分歧」那一段的原文，不含标题 */
  function sectionText(summary){
    const L = sumBody(summary).split('\n'), bare = l => l.trim().replace(/^#{1,6}\s+/, '').replace(/\*\*/g, '');
    const num = l => /^[一二三四五六七八九]\s*[、.．]/.test(bare(l)) || /^#{1,3}\s/.test(l.trim());
    const i = L.findIndex(l => /^(?:[一二三四五六七八九\d]+\s*[、.．)）]\s*)?(?:仍存|主要|尚存)?分歧(?:$|[（(：:\s]|的)/.test(bare(l))); if (i < 0) return '';
    let j = i + 1; while (j < L.length && !(num(L[j]) && !/^分歧/.test(bare(L[j]).replace(/^[一二三四五六七八九\d]+\s*[、.．)）]\s*/, '')))) j++;
    return L.slice(i + 1, j).join('\n').trim();
  }

  /* ---------- 列表里的一句话 ---------- */
  let index = new Map(), from = null;
  const stat = id => { if (from !== STATS){ from = STATS; index = new Map((STATS?.records || []).map(x => [x.i, x])); } return index.get(id); };
  /* {n:0} 一致；{n:2} 两处分歧；{n:null} 还有分歧、不知道几处；null 不知道 */
  function of(r){
    if (r?.kind !== 'debate' || r.state !== 'done') return null;
    if (Number.isInteger(r.dissent)) return {n:r.dissent};
    const last = (stat(r.id)?.ds || []).at(-1)?.filter(x => x != null) || [];
    return !last.length ? null : last.every(x => x === 0) ? {n:0} : last.includes(1) ? {n:null} : null;
  }
  const text = v => !v ? '' : v.n === 0 ? tr('flow.agree') : v.n ? trn('flow.dissent', v.n) : tr('flow.dissent.some');
  const tag = r => { const v = of(r); return v ? `<span class="i2-n vd" data-agree="${v.n === 0}">· <i aria-hidden="true">${v.n === 0 ? '＝' : '≠'}</i> ${esc(text(v))}</span>` : ''; };

  const st = document.createElement('style'); st.id = 'verdict-css';
  st.textContent = `
.vn-agree{display:inline-flex;gap:2px;margin-inline-start:4px;vertical-align:-4px;white-space:nowrap}
.vn-agree .av{width:18px;height:18px}
.vn{display:inline-flex;align-items:center;gap:3px;margin:0 4px 0 2px;font-weight:600;color:var(--ink1);white-space:nowrap;vertical-align:-3px;line-height:1.35}
.vn .av{border-radius:50%}.vn small{font:500 12px/1 var(--font);color:var(--ink3);margin-left:2px}
.vd i{font:600 12px/1 var(--font-d);color:var(--ink2)}
.vs{margin:12px 0 16px;border-radius:14px;background:var(--s2);box-shadow:inset 0 1px 0 var(--hi),0 0 0 1px var(--ring),var(--sh);overflow:hidden}
.record-conclusion .vs h4{display:flex;align-items:baseline;gap:8px;margin:0;padding:13px 16px 12px;font:600 14px/22px var(--font);color:var(--ink1);border-bottom:1px solid var(--hair)}
.vs h4 i{flex:none;font:600 15px/22px var(--font-d);color:var(--ink3)}
.vs-c{position:relative;display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
.vs-c[data-n="3"]{grid-template-columns:repeat(3,minmax(0,1fr))}
.vs-p{min-width:0;padding:14px 16px 14px}
.vs-p+.vs-p{border-left:1px solid var(--hair)}
.vs-n{position:relative;display:flex;margin-bottom:8px}
.vs-n .vn{gap:8px;margin:0;font-size:13px;line-height:24px;vertical-align:0}
.vs-n .vn::after{content:"";width:16px;height:2px;border-radius:1px;background:var(--ec);opacity:.8}
.vs :is(.vs-p,.vs-v) .md{font-size:14px;line-height:1.75}
.vs :is(.vs-p,.vs-v) .md>:first-child{margin-top:0}.vs :is(.vs-p,.vs-v) .md>:last-child{margin-bottom:0}
.vs-v{display:grid;grid-template-columns:16px minmax(0,1fr);gap:10px;padding:12px 16px 13px;border-top:1px solid var(--hair);background:color-mix(in srgb,var(--ink1) 3%,transparent);color:var(--ink2)}
.vs-v>svg{width:16px;height:16px;margin-top:4px;color:var(--ink3)}
.record-conclusion section h3{margin:0 0 6px}
.record-conclusion section+section{margin-top:20px}
@container panebody (max-width:560px){
  .vs-c,.vs-c[data-n="3"]{grid-template-columns:minmax(0,1fr)}
  .vs-p+.vs-p{border-left:0;border-top:1px solid var(--hair)}
}`;
  document.head.append(st);
  return {of, text, tag, dress, issues, party, names, chip, sectionText};
})();
