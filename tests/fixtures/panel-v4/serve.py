"""为冒烟测试生成固定剧情，并从临时副本启动真正的预览 HTTP 处理器。"""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import sys

ROOT = Path.cwd()
LIVE = Path(os.environ['COUNCIL_LIVE_HOME']).resolve()
if LIVE != Path(__file__).resolve().parent or LIVE.is_relative_to(ROOT):
    raise SystemExit('测试服务只可在临时副本中启动')
sys.path.insert(0, str(ROOT))
import council
import 设计预览 as preview
from isolate_panel import isolate


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def snapshot(name, var, obj):
    write(LIVE / name, f'window.{var} = ' + json.dumps(obj, ensure_ascii=False) + ';\n')


def entry(path, var, key, obj):
    write(path, f'(window.{var} = window.{var} || {{}})[{json.dumps(key)}] = '
          + json.dumps(obj, ensure_ascii=False) + ';\n')


def make_history(scenario):
    jobs, topics = [], []
    # 所有序号、时间间隔、问答、已读标签固定；仅整体平移到测试当天，适配最近七天和未读的 72 小时窗口。
    anchor = datetime.now().replace(microsecond=0) - timedelta(minutes=8)
    fmt = lambda d: d.strftime('%Y-%m-%d %H:%M:%S')
    members = ['claude', 'codex', 'antigravity']
    def job(num, title, project, thread=None, debate=False, answer=None):
        at = anchor - timedelta(minutes=12 * num)
        start, end = fmt(at), fmt(at + timedelta(minutes=3))
        rid = at.strftime('%Y%m%d-%H%M%S') + ('-辩-' if debate else '-问-') + str(num)
        folder = LIVE / '会商记录' / rid
        engine = members[num % len(members)]
        party = lambda e: {'engine': e, 'model': e + '-fixture', 'effort': 'high'}
        origin = {'app': 'Codex', 'id': project, 'title': project, 'v': 2}
        answer = answer or '选择轮轴轮轴后，先在试装复测底盘载荷。'
        data = dict(id=rid, kind='debate' if debate else 'ask', created=start, source='Codex', origin=origin)
        status = dict(state='done', started=start, finished=end, updated=end, seconds=180, progress='完成')
        if debate:
            data.update(question=title, rounds=1, a=party('claude'), b=party('codex'), moderator=party('antigravity'))
            summary = '# 会商结论\n\n- 完整记录：transcript.md\n\n一、结论摘要\n建议先对连接部位的载荷进行实测。'
            tr = ('# 会商记录\n\n## 第 0 轮 · 独立作答\n\n### 甲（Claude · sample）\n\n'
                  + ('连接部位与车头各选一处卡扣。[事实]\n\n' * 50)
                  + '### 乙（Codex · sample）\n\n观察轮轴构件的角度。\n\n## 第 1 轮 · 交叉质询\n\n'
                  + '### 甲（Claude · sample）\n\n【分歧状态】无实质分歧\n\n## 主持人总结（Antigravity · sample）\n\n采用相同卡扣。')
            write(folder / 'summary.md', summary)
            write(folder / 'transcript.md', tr)
        else:
            data.update(prompt=title, target=party(engine), thread=thread)
            if scenario == 'models' and num == 2:
                cfg = council.load_cfg(str(LIVE / 'config.json'))
                data.update(prompt='审查卡扣是否覆盖了玩具区。', source='面板')
                data['target'] = council.Participant('antigravity', cfg, model='auto', effort='auto').selected(data, cfg, {})
                answer += '\n\n> ' + council.choice_lines(data)[0]
            write(folder / 'answer.md', answer)
        if scenario == 'layout' and num in (36, 37):
            stamp = fmt(datetime.now() - timedelta(seconds=95 if debate else 40))
            progress = '第 1 轮（交叉质询）：甲、乙同时作答中' if debate else '等待回答'
            status.update(state='running', pid=os.getpid(), started=stamp, updated=stamp, finished=None, progress=progress)
        if scenario == 'gallery' and num == 37:
            material = LIVE / '测量表' / '试装载荷.md'
            write(material, '固定卡扣和轮轴角度')
            data.update(files=[str(material), str(LIVE / '旧图纸.pdf')], dirs=[str(material.parent)])
        if num == 0:
            site = dict(root='D:\\实验项目\\积木演示', branch='design/toy-demo', head='a71c83df8901', dirty=5)
            flow = [dict(id=f'{rid}:{i + 1}', t=at.timestamp() + i * 60, k=k, **{'from': f, 'to': t})
                    for i, (k, f, t) in enumerate([('ask', 'codex', 'claude'), ('answer', 'claude', 'codex'),
                                                   ('fetched', 'claude', 'codex')])]
            status.update(project=site, project_after=dict(site, branch='review/toy-demo', head='bc34975e1234', dirty=2), flow=flow)
            if scenario == 'terminal':
                now = datetime.now().replace(microsecond=0)
                status.update(finished=fmt(now), updated=fmt(now), seconds=int((now - at).total_seconds()))
        if num in (40, 49, 53):
            kinds = ('answer', 'fetched') if num == 53 else ('answer',)
            status['flow'] = [dict(id=f'{rid}:{i + 1}', t=at.timestamp() + 180 + i, k=kind,
                                 **{'from': engine, 'to': 'codex'}) for i, kind in enumerate(kinds)]
        write(folder / 'job.json', json.dumps(data, ensure_ascii=False))
        write(folder / 'status.json', json.dumps(status, ensure_ascii=False))
        council.write_view(str(folder), status)
        row = council.job_summary(str(folder), council.DEFAULTS)
        if num == 0:
            row.update(u=1, flow=status['flow'], project_after=status['project_after'])
        if num in (40, 49):
            row['u'] = 1
        jobs.append(row)
        return f'## {end} · Codex → {engine.title()}\n\n{title}\n\n### 回复\n\n{answer}\n'

    if scenario != 'empty':
        gallery = scenario == 'gallery'
        recent_titles = ['小车试装时，连接部位应该在哪些位置检查？', '现场记录表要保留哪些轨道条件条件？',
                         '东西向车厢的载荷数据可以直接比较吗？', '整理玩具区的轮轴构件清单',
                         '怎样记录齿轮间隙对读数的影响？', '核对前部卡扣的坐标']
        for i in range(36):
            title = recent_titles[i] if gallery and i < len(recent_titles) else f'装配比对 {i + 1:02d}'
            job(i, title, '载荷测量', answer='沿同一条测线，分别在车头、车身中央和内侧取点。记录测量高度、时间和轮轴角度，下一次按相同位置复测。' if gallery else None)
        job(36, '小车需要哪种轮轴？', '轮轴实验', debate=True)
        for first, count, name in [(37, 3, '短话题'), (40, 14, '超长话题')]:
            sections = []
            if gallery:
                name = '小车装配实验' if count == 3 else '玩具区现场观察'
            for i in range(count):
                answer = '先记录车外载荷，再复测车内的三个卡扣。' * (120 if count > 10 else 4)
                question = f'{name}第 {i + 1} 问'
                if gallery and count == 3:
                    question = ['复测安排在什么时候？', '轮轴角度要怎样记录？', '哪几个位置需要固定卡扣？'][i]
                    answer = ['选两个相同的试装时段。先记录轨道状况，再依次测量车头和车身中央。',
                              '用角度计记录车轮倾角。每次测量前，从同一方向拍一张参照照片。',
                              '车头、车身中央和内侧各设一个卡扣，标记位置及连接件高度。'][i]
                sections.append(job(first + i, question, '玩具观察', name, answer=answer))
            key = council.thread_key(name)
            topics.append(dict(name=name, key=key, turns=count, updated=fmt(anchor), file=f'话题/{key}.view.js'))
            entry(LIVE / topics[-1]['file'], 'COUNCIL_THREAD', key,
                  dict(name=name, md='\n'.join(reversed(sections)), updated=fmt(anchor)))
        if scenario == 'queue':
            for i, (state, question) in enumerate([('running', '复测采用哪个高度？'), ('queued', '需要记录轮轴角度吗？')]):
                stamp = fmt(datetime.now() - timedelta(seconds=45-i))
                rid = '20261203-13000' + str(i) + '-问-装配复测'
                row = dict(jobs[37], id=rid, state=state, title=question, started=stamp, updated=stamp,
                           finished=None, labels=['Claude'], engines=['claude'], flow=[], u=0)
                row.pop('result_version', None)
                if state == 'queued':
                    row['queue'] = {'ahead': 1}
                folder = LIVE / '会商记录' / rid
                write(folder / 'status.json', json.dumps(dict(row, pid=os.getpid()), ensure_ascii=False))
                entry(folder / 'view.js', 'COUNCIL_VIEW', rid, dict(row, kind='ask', question=question))
                jobs.append(row)
        if scenario == 'active':
            # 五次传递、一次新活动。时间线卡片会裁掉最早的提问。
            rid = '20261130-130200-辩-载荷复测'
            now = datetime.now().timestamp()
            flow = [dict(id=f'{rid}:{i + 1}', t=now - 40 + i * 5, k=k, **{'from': f, 'to': t})
                    for i, (k, f, t) in enumerate([('ask', 'user', 'codex'), ('assign', 'codex', 'claude'),
                                                   ('statement', 'claude', 'codex'), ('assign', 'codex', 'claude'),
                                                   ('challenge', 'codex', 'claude')])]
            project = dict(root='D:\\实验项目\\积木演示', branch='design/toy-demo', head='a71c83df8901', dirty=2)
            r = dict(jobs[36], id=rid, title='小车与连接部位载荷复检', progress='第 1 轮（交叉质询）', started=fmt(datetime.now()),
                     state='running', finished=None, flow=flow, moderator_engine='codex')
            r.pop('result_version', None)
            jobs.insert(0, r)
            folder = LIVE / '会商记录' / rid
            write(folder / 'status.json', json.dumps(dict(state='running', pid=os.getpid(), started=r['started'],
                  updated=r['started'], project=project, flow=flow), ensure_ascii=False))
            write(folder / 'live.json', json.dumps(dict(v=1, id=rid, t=now, seats={'a': 'claude', 'mod': 'codex'},
                 act={'a': dict(e='claude', k='search', l='连接部位载荷', since=now - 4, t=now, n=2)}, flow=flow), ensure_ascii=False))
            entry(folder / 'view.js', 'COUNCIL_VIEW', rid, dict(id=rid, kind='debate', state='running', updated=fmt(anchor),
                  question=r['title'], transcript='', project=project, flow=flow))
    snap = dict(generated=fmt(anchor), version='v4-fixture', records_total=len(jobs))
    # 预览处理器会按自己的已读账本重算 u。让它使用本次固定样本的读过记录。
    council.SEEN_MEMORY[0] = dict(v=1, since=anchor.timestamp() - 72 * 3600,
        ids={j['id']: dict(t=anchor.timestamp(), by='panel', version=j['result_version'])
             for j in jobs if j.get('result_version') and not j.get('u')})
    snapshot('面板数据.js', 'COUNCIL_DATA', dict(snap, home=str(LIVE), jobs=jobs, threads=topics))
    snapshot('面板索引.js', 'COUNCIL_INDEX', dict(snap, records=jobs, topics=topics, kept={}))


if __name__ == '__main__':
    isolate(council, LIVE)
    preview.STATS_CACHE = LIVE / '统计缓存.json'
    if sys.argv[1] == 'models':
        # This fixture exercises local discovery without opening the user's agent or reading its hub.
        models = [{'label': name} for name in ('Orchestrator (Neon)', 'Orchestrator (Carbon)', 'Orchestrator (Argon)')]
        for family, levels in [('Gemini 4 Neon', 4), ('Gemini 4 Hydrogen', 4), ('Gemini 4 Carbon', 3),
                               ('Claude Opus 5.5', 3), ('Claude Sonnet 5.5', 3)]:
            models.extend({'label': f'{family} ({level})'} for level in ('Low','Medium','High','XHigh')[:levels])
        council.ag_rpc = lambda *a, **kw: {'clientModelConfigs': models}
        write(LIVE / 'config.json', json.dumps({'_model_defaults':'auto', 'antigravity': {'model':'gemini-4-hydrogen', 'effort':'xhigh',
                                                                'strong_model':'gemini-4-hydrogen'},
                                                 'codex':{'strong_model':'retired-test-model'}}))
    make_history(sys.argv[1])
    with preview.create_server() as server:
        write(LIVE / 'port', str(server.server_port))
        server.serve_forever()
