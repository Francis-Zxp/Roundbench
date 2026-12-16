/* 项目现场只在点击后取数。每个选区绑定一份响应的文件、差异块和侧别。 */
window.ProjectDiff = (() => {
  const label = key => tr('panel.diff.' + key);
  const stage = staged => label(staged ? 'staged' : 'unstaged');
  function excerpt(q){
    return [q.path, stage(q.staged), label(q.side) + ' ' + q.start + '–' + q.end].join(' · ') + '\n' + q.text;
  }
  async function load(host){
    if (!host?.isConnected || !HTTP || REMOTE || PHONE.matches || host.dataset.loading) return;
    const ref = host.dataset.ref, trigger = host.querySelector('[data-act="diff-load"]');
    const existing = host.querySelector('.diff-content');
    if (existing){ existing.remove(); trigger.setAttribute('aria-expanded','false'); return; }
    host.dataset.loading = '1'; trigger.disabled = true;
    try {
      const data = await api('/api/diff?ref=' + encodeURIComponent(ref));
      if (!Array.isArray(data.files)) throw Error(tr('panel.err.partial'));
      if (host.isConnected && SEL.type === 'rec' && SEL.key === ref) render(host, data);
    } catch(e){
      if (host.isConnected) toast(e.message, true);
    } finally { delete host.dataset.loading; trigger.disabled = false; }
  }
  function render(host, data, choose){
    const trigger = host.querySelector('[data-act="diff-load"]');
    trigger?.setAttribute('aria-expanded','true');
    const box = document.createElement('div');
    const fileHTML = (file, index) => {
      const hunks = file.hunks || [];
      const content = file.binary || !hunks.length ? '<div>' + esc(label('unavailable')) + '</div>' : hunks.map((h,j) =>
        '<div class="diff-hunk" data-hunk="'+j+'">' + h.lines.map((l,i) => {
          const side = l.t === '-' ? 'old' : 'new', sign = l.t === '-' ? '−' : l.t === '+' ? '+' : ' ';
          return '<button type="button" class="diff-line" aria-pressed="false" data-line="'+i+'" data-t="'+esc(l.t)+'" title="'+esc(label(side)+' '+l[side])+'"><small>'+esc(l[side])+'</small><i>'+sign+'</i><code>'+esc(l.text)+'</code></button>';
        }).join('') + '</div>').join('');
      return '<div class="diff-file" data-file="'+index+'"><strong>'+esc(file.path)+'</strong>'+content+'</div>';
    };
    const groups = [true,false].map(staged => {
      const files = data.files.map((file,i) => file.staged === staged ? fileHTML(file,i) : '').join('');
      return '<h4>'+esc(stage(staged))+'</h4>' + (files || '—');
    }).join('');
    box.innerHTML = '<div class="diff-scroll"><time>'+esc(data.at || '')+'</time>'+groups+(data.truncated ? '<div>'+esc(label('truncated'))+'</div>' : '')+'</div>'
      + '<button type="button" class="btn diff-action" hidden>'+esc(label('ask'))+'</button>';
    box.className = 'diff-content'; host.append(box);
    const action = box.querySelector('.diff-action');
    let first, quote, pressed;
    function selectRange(from, to){
      const group = from?.closest('.diff-hunk'), file = group && data.files[group.closest('.diff-file').dataset.file];
      box.querySelectorAll('[aria-pressed="true"]').forEach(el => el.setAttribute('aria-pressed','false'));
      quote = null; action.hidden = true;
      if (!group || group !== to?.closest('.diff-hunk')) return;
      const a = +from.dataset.line, b = +to.dataset.line, start = Math.min(a,b), end = Math.max(a,b);
      const range = file.hunks[group.dataset.hunk].lines.slice(start,end+1);
      const side = !range.some(l => l.t === '+') && range.some(l => l.t === '-') ? 'old' : 'new';
      const lines = side === 'new' ? range.filter(l => l.t !== '-') : range, number = lines[0][side];
      if (!Number.isInteger(number) || !lines.every((l,i) => l[side] === number+i)) return;
      quote = {path:file.path,side,start:number,end:number+lines.length-1,text:lines.map(l=>l.text).join('\n'),staged:file.staged};
      range.forEach((l,i) => { if (Number.isInteger(l[side])) group.children[start+i].setAttribute('aria-pressed','true'); });
      action.hidden = false;
    }
    box.addEventListener('mousedown', ev => { if (ev.shiftKey && ev.target.closest('.diff-line')) ev.preventDefault(); });
    box.addEventListener('click', ev => {
      const row = ev.target.closest('.diff-line');
      if (!row) return;
      const s = getSelection();
      if (!s.isCollapsed && box.contains(s.anchorNode) && box.contains(s.focusNode)) return;
      if (!ev.shiftKey || !first) first = row;
      selectRange(first,row);
    });
    box.addEventListener('pointerdown', ev => { pressed = ev.button === 0 && ev.target.closest('.diff-line'); });
    box.addEventListener('pointerup', ev => {
      const start = pressed, end = ev.target.closest('.diff-line'), s = getSelection();
      pressed = null;
      if (start && end && start !== end){
        first = start; selectRange(start,end); s.removeAllRanges(); return;
      }
      if (s.isCollapsed) return;
      const rowAt = node => (node?.nodeType === 1 ? node : node?.parentElement)?.closest('.diff-line');
      const a = rowAt(s.anchorNode), b = rowAt(s.focusNode);
      if (a && box.contains(a)){ first = a; selectRange(a,b); }
    });
    box.addEventListener('keydown', ev => {
      const row = ev.target.closest('.diff-line');
      if (!row || !['ArrowUp','ArrowDown'].includes(ev.key)) return;
      const next = ev.key === 'ArrowUp' ? row.previousElementSibling : row.nextElementSibling;
      if (!next) return;
      ev.preventDefault(); first = ev.shiftKey ? first || row : next; next.focus(); selectRange(first,next);
    });
    action.onclick = () => {
      if (!quote || REMOTE || PHONE.matches) return;
      if (choose){ choose(quote); return; }
      const retry = host.diffRetry; delete host.diffRetry;   // 409 重读后只交给下一次选区
      const target = retry?.target || memberIds().find(e => e !== M.recs.get(host.dataset.ref)?.engines?.[0]) || memberIds()[0];
      selDialog('diff',target,{ref:host.dataset.ref, quote, source:excerpt(quote), draft:label('ask'), retryText:retry?.text, reload(text,target){
        host.diffRetry = {text,target};
        box.remove(); trigger.setAttribute('aria-expanded','false'); load(host);
      }});
    };
  }
  async function reselect(host, ref, choose){
    if (REMOTE || PHONE.matches) throw Error(tr('panel.err.partial'));
    const data = await api('/api/diff?ref=' + encodeURIComponent(ref));
    if (!Array.isArray(data.files)) throw Error(tr('panel.err.partial'));
    if (host.isConnected) render(host, data, choose);
  }
  return {load, excerpt, reselect};
})();
