"""Measure the backend against disposable, deterministic records. Run from the repo root."""
import datetime as dt
import json
import os
import shutil
import time
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import council as C


def fixture(home):
    records, topics = home / '会商记录', home / '话题'
    records.mkdir()
    topics.mkdir()
    for i in range(196):
        name = f'topic {i:03}'
        key = C.thread_key(name, topics)
        (topics / (key + '.json')).write_text(json.dumps({'name': name, 'sessions': {}}), encoding='utf-8')
        (topics / (key + '.md')).write_text('## 2026-01-01 00:00:00\n\ntext\n' * 4, encoding='utf-8')
    for i in range(800):
        stamp = dt.datetime(2026, 1, 1) + dt.timedelta(minutes=i)
        ask = i % 5 != 0
        rid = stamp.strftime('%Y%m%d-%H%M%S') + ('-问-' if ask else '-辩-') + str(i)
        d = records / rid
        d.mkdir()
        when = str(stamp)
        job = {'id': rid, 'created': when, 'source': 'Codex', 'origin': {'app': 'Codex', 'title': 'bench'}}
        if ask:
            job.update(kind='ask', prompt='synthetic question', thread=f'topic {i % 196:03}', target={'engine': 'claude'})
        else:
            job.update(kind='debate', question='synthetic debate', a={'engine': 'claude'}, b={'engine': 'codex'})
        status = dict(state='done', started=when, updated=when, finished=when)
        if i >= 798:
            status = dict(state='running', started=C.now(), updated=C.now())
            (d / 'live.json').write_text(json.dumps(dict(v=1, id=rid, t=1, seats={}, act={}, flow=[])), encoding='utf-8')
        for filename, value in [('job.json', job), ('status.json', status)]:
            (d / filename).write_text(json.dumps(value), encoding='utf-8')
        (d / ('answer.md' if ask else 'transcript.md')).write_bytes(b'Synthetic text. ' * 1024)
        (d / 'materials.md').write_bytes(b'x' * (165 * 1024))
    (home / '已读.json').write_text(json.dumps(dict(v=1, since=1, ids={})), encoding='utf-8')


def timed(fn):
    start = perf_counter()
    value = fn()
    return round(perf_counter() - start, 4), value


def measure(home):
    with patch.multiple(C, HOME=str(home), REC_DIR=str(home / '会商记录'), TOPIC_DIR=str(home / '话题'),
                        WORK_DIR=str(home), PANEL_DATA=str(home / '面板数据.js'), PANEL_STATE=str(home / '面板状态.json'),
                        PANEL_STATS=str(home / '面板统计.js'), STATS_CACHE=str(home / 'stats-cache.json'),
                        panel_state=dict, ag_panel_info=dict, claude_live_cached=dict, claude_plan_usage=dict):
        result = {}
        for module in ('council', 'mcp_server'):
            cmd = [sys.executable, '-B', '-X', 'utf8', '-X', 'pycache_prefix=' + str(home / 'empty-pyc'),
                   '-c', f'import time; t=time.perf_counter(); import {module}; print(time.perf_counter()-t)']
            result['import ' + module] = round(median(float(subprocess.check_output(cmd, cwd=ROOT)) for _ in range(5)), 4)
        result['cold write_panel'], ok = timed(C.write_panel)
        assert ok
        result['hot write_panel'] = median(timed(C.write_panel)[0] for _ in range(5))
        C._SUM_CACHE.clear()
        result['unread_count'], count = timed(C.unread_count)
        assert count == 798, count
        result['hot unread_count'] = median(timed(C.unread_count)[0] for _ in range(3))
        result['live_snapshot'], live = timed(C.live_snapshot)
        assert len(live['jobs']) == 2, live
        result['hot live_snapshot'] = median(timed(C.live_snapshot)[0] for _ in range(3))
        result['build_stats'], stats = timed(C.build_stats)
        assert stats['counts']['total'] == 800, stats['counts']
        result['hot build_stats'] = median(timed(C.build_stats)[0] for _ in range(3))
        realpath = C.os.path.realpath
        calls = 0
        def counted(*args, **kwargs):
            nonlocal calls
            calls += 1
            return realpath(*args, **kwargs)
        with patch.object(C.os.path, 'realpath', counted):
            C.write_panel()
            result['hot write_panel realpath calls'] = calls
            calls = 0
            C.unread_count()
            result['hot unread_count realpath calls'] = calls
        print(json.dumps(result, indent=2), flush=True)



_TRACE_ASK = """
import functools, json, sys, time
import council as c
events = []
begin = time.perf_counter()
def trace(name):
    fn = getattr(c, name)
    @functools.wraps(fn)
    def measured(*args, **kw):
        start = time.perf_counter()
        try:
            return fn(*args, **kw)
        finally:
            events.append([name, kw.get('state'), kw.get('publish', True), round(start - begin, 5),
                           round(time.perf_counter() - start, 5)])
    setattr(c, name, measured)
for name in ('create_ask_job', 'run_job', 'run_ask', 'set_status', 'refresh', 'write_panel',
             'call_mock', 'result_text', 'record_fetched', 'write_thread_view'):
    if hasattr(c, name):
        trace(name)
result = c.main(sys.argv[1:])
print('TRACE ' + json.dumps(sorted(events, key=lambda e: e[3])))
raise SystemExit(result)
"""


def ask_commands(parent):
    """Measure fresh CLI processes. Both versions start every case with the same 800 records."""
    seed = parent / 'seed'
    seed.mkdir()
    fixture(seed)
    old = subprocess.check_output(['git', 'show', 'df90026:会商台/council.py'], cwd=ROOT)
    sources = {'v2.5.0': old, 'current': (ROOT / 'council.py').read_bytes()}
    topic = 'continued'
    when = '2026-01-01 00:01:00'
    rid = '20260101-000100-问-1'
    job_file = seed / '会商记录' / rid / 'job.json'
    job = json.loads(job_file.read_text(encoding='utf-8'))
    job.update(thread=topic, target={'engine': 'mock'}, prompt='earlier question')
    job_file.write_text(json.dumps(job), encoding='utf-8')
    answer = 'earlier answer'
    (job_file.parent / 'answer.md').write_text(answer, encoding='utf-8')
    (seed / '话题' / (topic + '.md')).write_text(f'## {when} · Codex → 模拟模型\n\nearlier question\n\n### 回复\n\n{answer}\n',
                                               encoding='utf-8')
    options = {'plain': [], 'new-topic': ['--thread', 'new topic'], 'follow-up': ['--thread', topic]}
    samples = {label: {version: [] for version in sources} for label in options}
    runs, traces = [], {}
    profiles = str(parent / 'provider-fixtures')
    env = dict(os.environ, LOCALAPPDATA=profiles, APPDATA=profiles, TMP=profiles, TEMP=profiles)
    Path(profiles).mkdir()
    for key in ('CLAUDE_CODE_HOST_SESSION_ID', 'AI_COUNCIL_MOCK_DELAY'):
        env.pop(key, None)
    # Prepare copies before timing so thousands of hard-link operations do not overlap each CLI launch.
    for trial in range(4):
        trace = trial == 3
        versions = ['current'] if trace else list(sources)
        if trial % 2:
            versions.reverse()
        for label, switch in options.items():
            for version in versions:
                home = parent / f'{version}-{label}-{trial}'
                shutil.copytree(seed, home, copy_function=os.link)
                shutil.copytree(ROOT / '模板', home / '模板')
                (home / 'council.py').write_bytes(sources[version])
                session = {'mock': dict(id='mock-previous', cwd=str(home / 'workspace'))}
                (home / '话题' / (topic + '.json')).write_text(json.dumps(dict(name=topic, sessions=session)), encoding='utf-8')
                config = dict(panel=dict(auto_open=False, taskbar='off'), claude=dict(config_dir=profiles))
                (home / 'config.json').write_text(json.dumps(config), encoding='utf-8')
                runs.append((home, version, label, switch, trace))

    ag = C.DEFAULTS['antigravity']
    for home, version, label, switch, trace in runs:
        stamp = time.time()
        cache = dict(claude_live={'ts': stamp}, codex_checked_ts=stamp, ag_checked_ts=stamp,
                     antigravity={'requested_model': C.ag_model_id(ag['model'], ag['effort']).lower()})
        (home / '面板状态.json').write_text(json.dumps(cache), encoding='utf-8')
        runner = ['-c', _TRACE_ASK] if trace else ['council.py']
        cmd = [sys.executable, '-X', 'utf8', *runner, 'ask', 'mock', 'synthetic benchmark', *switch]
        start = perf_counter()
        result = subprocess.run(cmd, cwd=home, env=env, capture_output=True, encoding='utf-8', check=True)
        elapsed = round(perf_counter() - start, 4)
        assert '模拟回答' in result.stdout, result.stdout
        assert len(list((home / '会商记录').glob('*/job.json'))) == 801
        if trace:
            traces[label] = json.loads(result.stdout.split('TRACE ')[-1])
        else:
            samples[label][version].append(elapsed)
    times = {label: {version: median(values) for version, values in versions.items()} for label, versions in samples.items()}
    print(json.dumps({'records': 800, 'seconds': times, 'samples': samples, 'current_traces': traces}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='council-bench-') as tmp:
        home = Path(tmp)
        if '--ask' in sys.argv[1:]:
            ask_commands(home)
        else:
            fixture(home)
            measure(home)
