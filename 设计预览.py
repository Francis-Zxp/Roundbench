# -*- coding: utf-8 -*-
"""Roundbench 新版设计的只读预览。

    python -X utf8 设计预览.py            然后打开 http://127.0.0.1:8878/

页面、角色、讲堂、图标用这个文件夹里的新版；会商数据（面板数据.js、面板索引.js、每条记录和话题）只读地取自正在用的 Roundbench，
所以看到的是你自己的真实会商。面板统计.js 由新版的 council.build_stats 用正式版的会商记录在内存里现算（30 秒内复用），
默认只在内存中缓存统计结果。任何写操作（保留、删除、改设置）都会被拒绝，不会碰正式版的数据。
加上 ?demo=1 打开工作室时会自动演示每一幕。
打开 /panel?scene=ask、debate 或 error，面板和工作室按同一份内存时间线播放该幕。
v4.1：正式版（旧版）写的 面板数据.js 里没有成员列表 agents，这里在内存里按新版的成员注册表补上（不改文件）；
设了环境变量 COUNCIL_PREVIEW_AGENTS=claude,codex,antigravity,deepseek,qwen 时用它（演示多位成员）。
设置页要的 /api/options 也能只读地看：当前值取自正式版的 config.json，保存仍然被拒绝。
v4.3：已读只存在预览进程的内存里（council.SEEN_MEMORY），since 取启动时间往前 72 小时，所以能看到最近几场的未读点；
POST /api/seen 只改内存并照常返回 ok，POST /api/ask 返回 403 {"ok": false, "error": "preview"}，什么也不创建。预览绝不写盘。
GET /api/handoff（交接卡查目标）在预览里一律返回「能用」；交出去、带回（POST）仍然拒绝。
/api/weather 使用同一份设置。COUNCIL_PREVIEW_WEATHER 可指定 clear、cloudy、rain、snow、fog 或 thunder 以离线演示窗景。
"""
import json
import inspect
import math
import mimetypes
import os
import re
import shutil
import socket
import stat
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PureWindowsPath
from urllib.parse import parse_qs, quote, unquote, urlsplit

from council import HOME as COUNCIL_HOME, read_panel_body

HERE = Path(COUNCIL_HOME)
# 开发预览默认只读本目录的测试样本；可用 COUNCIL_LIVE_HOME 指定独立样本目录。
LIVE = Path(os.environ.get('COUNCIL_LIVE_HOME') or HERE / '_测试记录').resolve()
PORT = int(os.environ.get('COUNCIL_PREVIEW_PORT') or 8878)
TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.svg': 'image/svg+xml',
         '.png': 'image/png', '.jpg': 'image/jpeg', '.ico': 'image/x-icon', '.webp': 'image/webp',
         '.webmanifest': 'application/manifest+json; charset=utf-8', '.woff': 'font/woff', '.woff2': 'font/woff2'}
# 短网址：文档和聊天里贴中文路径的链接常常点不开（被截断或编码不对），这几个页面另给一个纯英文地址，跳转时带上 ?参数
SHORT = {'/panel': '/面板.html', '/logo': '/workspace/logo候选/logo候选.html', '/critters': '/workspace/概念稿/角色卡.html',
         '/studio': '/workspace/概念稿/工作室.html', '/round': '/workspace/概念稿/圆桌.html'}
PUBLIC_DEMOS = frozenset(SHORT.values()) | {
    '/workspace/概念稿/标志方向.html', '/workspace/概念稿/头像.html', '/workspace/概念稿/状态表.html',
    '/workspace/logo候选/logo候选-v3.html', '/workspace/logo候选/logo候选-v4.4.html',
}
DEMO_PAGE = re.compile(r'/demo-(ask|debate|error)-(\d{1,13})\.html')
STATS_CACHE = None  # 默认只用 _STATS；嵌入方可指定预览专用的解析缓存。
STATS_TTL = 30                                           # 秒：这段时间里再要 面板统计.js 就给上次算好的
_STATS = {'live': None, 't': 0.0, 'body': None}
_STATS_LOCK = threading.Lock()
_STATS_RECORDS = {}  # 由 build_stats 按根目录和每条输入签名维护，仅驻留内存。
_SEEN_LOCK = threading.Lock()
_OPTIONS_LOCK = threading.Lock()
_OLD_OPTIONS = {}


SEEN_BACK = 72 * 3600   # 预览里已读的 since 最多往前推 72 小时
SEEN_DEMO = 5           # 预览里最多把最近 5 场当作未读（正式版装上后是从零开始的，几十个未读点会让演示失真）


def seen_memory():
    """预览的已读：只在内存里（council.SEEN_MEMORY），council.read_seen / mark_seen 见到它就绝不碰文件。
    since 取「最近第 5 场结束的时间」，并且不早于启动前 72 小时。"""
    import council
    if council.SEEN_MEMORY[0] is None:
        since = time.time() - SEEN_BACK
        idx = live_js('/面板索引.js', 'COUNCIL_INDEX') or {}
        ends = sorted((t for t in (council._ts(s.get('finished') or s.get('updated') or s.get('started'))
                                   for s in idx.get('records') or []
                                   if isinstance(s, dict) and (s.get('state') in ('done', 'error') or s.get('stale_reason') == 'exited'))
                       if t is not None), reverse=True)
        if len(ends) >= SEEN_DEMO:
            since = max(since, ends[SEEN_DEMO - 1])
        council.SEEN_MEMORY[0] = {'v': 1, 'since': since, 'ids': {}}
    return council.SEEN_MEMORY[0]


def live_js(path, var):
    """读正式版的 面板数据.js / 面板索引.js → 里面的对象；读不出来是 None。"""
    try:
        file = data_file(path)
        if file is None:
            return None
        text = file.read_text(encoding='utf-8')
        data = json.loads(text[text.index('=') + 1:].strip().rstrip(';'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def refresh_active_summary(summary, *, verify_result=False):
    """旧快照里的运行状态可能过时；只在内存中合入同一条记录的状态。"""
    import council
    if not isinstance(summary, dict) or not verify_result and summary.get('state') not in ('queued', 'running'):
        return
    job = summary.get('id')
    directory = contained_file(LIVE / '会商记录', job) if isinstance(job, str) else None
    if verify_result and summary.get('state') not in ('queued', 'running'):
        status = contained_file(directory, 'status.json') if directory else None
        if not status or not status.is_file():
            return  # 索引独有的旧记录仍按发布者提供的终态签收。
    st = {}
    if directory and all(contained_file(directory, name) for name in ('status.json', 'terminal.json')):
        try:
            st = _readonly_live_status(directory)
        except (OSError, ValueError, TypeError, AttributeError, OverflowError, council.CouncilError):
            pass
    if not isinstance(st, dict) or st.get('state') not in ('queued', 'running', *_ended(council)):
        st = {'state': 'unknown', 'stale_reason': 'unreadable'}
    merge = getattr(council, 'merge_job_status', None)
    if merge:
        merged = merge(summary, st)
        summary.clear()
        summary.update(merged)
        return
    for key in ('state', 'progress', 'progress_detail', 'updated', 'finished', 'seconds', 'error', 'verify_counts'):
        if key in st:
            summary[key] = st[key]
    summary.pop('stale', None)
    summary.pop('stale_reason', None)
    if st.get('stale_reason'):
        summary.update(stale=True, stale_reason=st['stale_reason'])
    if 'moderator_used' in st:
        mod = st['moderator_used']
        engine = mod.get('engine') if isinstance(mod, dict) else None
        summary.update(moderator_engine=engine, moderator=(mod.get('label') or engine) if engine else None)


def with_unread(body, key, var, sep, *, from_live=False):
    """正式版（旧版）写的数据里没有 u：按预览内存里的已读补上（只改发出去的内容，不改文件）。"""
    import council
    seen = seen_memory()
    try:
        text = body.decode('utf-8')
        data = json.loads(text[text.index('=') + 1:].strip().rstrip(';'))
    except ValueError:
        return body
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        return body
    if var == 'COUNCIL_DATA' and 'quota_view' not in data:
        data['quota_view'] = council.quota_view(data, time.time())
    data.pop('nav', None)  # 导航只取预览窗口自己的 URL。
    for s in data[key]:
        if isinstance(s, dict):
            if from_live:
                refresh_active_summary(s)
            s.pop('u', None)
            if council.is_unread(s, seen):
                s['u'] = 1
    return (f'window.{var} = ' + json.dumps(data, ensure_ascii=False, separators=sep) + ';\n').encode('utf-8')


def mark_preview_seen(ids, by, records, versions=None):
    import council
    with _SEEN_LOCK:
        seen_memory()
        return council.preview_seen_receipt(ids, by, records, versions)


def contained_file(root, *parts):
    # 先检查 Windows 组件，再做 resolve，连网络共享或盘符指向的目录都不探测。
    for part in parts:
        if (not part or part in ('.', '..') or part.endswith((' ', '.')) or PureWindowsPath(part).anchor
                or any(c in '/\\:<>"|?*' or ord(c) < 32 for c in part)):
            return None
    try:
        base = root.resolve()
        if base != root.absolute() or not base.is_relative_to(LIVE.resolve()):
            return None
        file = base.joinpath(*parts).resolve()
        return file if file == base.joinpath(*parts) and file.is_relative_to(base) else None
    except (OSError, RuntimeError):
        return None


def data_file(path):
    """会商数据只从正式版读，而且只认这几种文件。"""
    parts = path.removeprefix('/').split('/')
    if path in ('/面板数据.js', '/面板索引.js'):
        return contained_file(LIVE, parts[0])
    if len(parts) == 3 and parts[0] == '会商记录' and parts[2] == 'view.js':
        return contained_file(LIVE / '会商记录', *parts[1:])
    if len(parts) == 2 and parts[0] == '话题' and parts[1].endswith('.view.js'):
        return contained_file(LIVE / '话题', parts[1])
    return None


# 面板和小窗轮询同一数据根。短时快照由一个请求刷新，终态文件未变时复用解析结果。
_LIVE_TTL = 1.5
_ARCHIVED_RECHECK = 10  # 兼容就地写入的旧版本，在 20 秒签收展示期内至少复核一次。
_LIVE_LOCK = threading.Lock()
_LIVE_CACHE = {'root': None, 'dir_sig': None, 'until': 0, 'body': None, 'ended': {}, 'missing': {}}


def _ended(council):
    """不会再变的状态。旧版的 council 没有这份名单，也没有「已停止」。"""
    return getattr(council, 'ENDED', ('done', 'error', 'interrupted'))


def _readonly_live_status(directory):
    import council
    reader = getattr(council, 'job_status_readonly', None)
    status_path = directory / 'status.json'
    st = reader(str(directory)) if reader else council.rjson(status_path) or {}
    if not reader and st.get('state') not in _ended(council):
        terminal = council.rjson(directory / 'terminal.json') or {}
        if terminal.get('state') in ('error', 'interrupted'):
            return terminal
        if terminal.get('state') == 'done':
            for name in ('answer.md', 'summary.md'):
                artifact = contained_file(directory, name)
                if artifact and artifact.is_file():
                    return terminal
    pid = st.get('pid')
    if st.get('state') in ('queued', 'running') and pid is not None:
        if type(pid) not in (str, int) or not str(pid).isdecimal() or not 0 < int(pid) <= 0xffffffff:
            raise ValueError
        if reader:
            return st
        birth = council.pid_birth(pid) if st.get('pid_birth') else None
        if not council.pid_alive(pid) or birth and birth != st['pid_birth']:
            fresh = council.rjson(status_path) or {}
            if (fresh.get('state') in ('queued', 'running') and fresh.get('pid') == pid
                    and fresh.get('pid_birth') == st.get('pid_birth')):
                return dict(fresh, stale_reason='exited')
            return fresh
    if not reader and st.get('state') in ('queued', 'running'):
        if council._ts(st.get('updated') or st.get('started')) is None:
            return dict(st, stale_reason='unreadable')
    return st


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _short_live_label(value):
    return isinstance(value, str) and len(value) <= 40 and (not value or value.splitlines() == [value])


def _check_flow(events, job, *, live=False):
    if not isinstance(events, list) or (live and len(events) > 40):
        raise ValueError
    last = 0
    for event in events:
        if (not isinstance(event, dict) or not _finite(event.get('t'))
                or not all(isinstance(event.get(k), str) and event[k] for k in ('id', 'from', 'to', 'k'))
                or not _short_live_label(event.get('l', ''))):
            raise ValueError
        prefix, _, number = event['id'].rpartition(':')
        if prefix != job or not number.isascii() or not number.isdecimal() or len(number) > 18 or int(number) <= last:
            raise ValueError
        last = int(number)


def _checked_live_snapshot(path, job, status, terminal):
    import council
    check = getattr(council, 'checked_live_snapshot', None)
    if check is not None and (not terminal or callable(getattr(council, '_merged_flow', None))):
        return check(path, job, status, terminal)
    data = council.rjson(path)
    if (not isinstance(data, dict) or type(data.get('v')) is not int or data['v'] != 1
            or data.get('id') != job or not _finite(data.get('t'))):
        raise ValueError
    seats, acts = data.get('seats'), data.get('act')
    if (not isinstance(seats, dict) or not isinstance(acts, dict)
            or not all(seat and isinstance(engine, str) and engine for seat, engine in seats.items())):
        raise ValueError
    for seat, act in acts.items():
        if (seat not in seats or not isinstance(act, dict) or act.get('e') != seats[seat]
                or act.get('k') not in ('read', 'search', 'think', 'write', 'edit', 'shell', 'tool')
                or not _short_live_label(act.get('l', '')) or not _finite(act.get('since')) or not _finite(act.get('t'))
                or act['since'] > act['t']
                or type(act.get('n')) is not int or not _finite(act['n']) or act['n'] < 0):
            raise ValueError
    _check_flow(data.get('flow'), job, live=True)
    if terminal:
        saved = status.get('flow', [])
        _check_flow(saved, job)
        if saved:
            merge = getattr(council, '_merged_flow', None)
            if merge:
                data['flow'] = merge(job, data['flow'], saved)
            else:
                events = {int(e['id'].rsplit(':', 1)[1]): e for e in data['flow'] + saved}
                data['flow'] = [events[i] for i in sorted(events)[-40:]]
        data['act'] = {}
    # 扩展字段也可能含 NaN 或 Infinity，在单条记录边界拒绝。
    json.dumps(data, allow_nan=False)
    if not terminal:
        now = time.time()
        data['act'] = {seat: a for seat, a in acts.items() if -5 <= now - a['t'] <= 60}
    return data


def real_live_snapshot():
    import council
    with _LIVE_LOCK:
        root = contained_file(LIVE, '会商记录')
        now = time.time()
        if not root:
            return {'t': now, 'jobs': {}}
        cache = _LIVE_CACHE
        dir_sig = council._sig(root)
        started = time.monotonic()
        if cache['root'] == root and cache['dir_sig'] == dir_sig and started < cache['until']:
            return cache['body']
        previous = cache['ended'] if cache['root'] == root else {}
        recent = set()
        if previous and hasattr(council, '_recent_live'):
            try:
                recent = council._recent_live(root, now, 20)
            except council.CouncilError:
                pass
        previously_missing = cache['missing'] if cache['root'] == root else {}
        ttl = _LIVE_TTL
        jobs, ended, missing = {}, {}, {}
        try:
            with os.scandir(root) as scan:
                entries = list(scan)
        except OSError:
            entries = []
        for entry in entries:
            try:
                job = entry.name
                # NTFS 父目录的枚举时间可能滞后于新增子文件；缺失缓存必须核对子目录自己的时间。
                directory_stat = (os.stat(entry.path, follow_symlinks=False) if os.name == 'nt' and job not in previous
                                  else entry.stat(follow_symlinks=False))
                if not stat.S_ISDIR(directory_stat.st_mode) and not entry.is_symlink():
                    continue
                # 旧任务目录未变时，无需再次解析路径和探测 live.json。
                directory_sig = (directory_stat.st_mtime_ns, directory_stat.st_ctime_ns)
                if previously_missing.get(job) == directory_sig:
                    missing[job] = directory_sig
                    continue
                hit = previous.get(job)
                if (hit and now - hit[1] > 20 and job not in recent
                        and hit[0][0] == directory_sig and started < hit[3]):
                    ended[job] = hit
                    continue
                live = contained_file(root, job, 'live.json')
                if live is None:
                    continue
                try:
                    live_stat = live.stat()
                except FileNotFoundError:
                    if live == root / job / 'live.json':
                        missing[job] = directory_sig
                    continue
                if not stat.S_ISREG(live_stat.st_mode):
                    continue
                status = contained_file(root, job, 'status.json')
                backup = contained_file(root, job, 'terminal.json')
                if status is None or backup is None:
                    continue
                sig = (directory_sig, (live_stat.st_mtime_ns, live_stat.st_size), *council._sig(status, backup))
                if hit and hit[0] == sig:
                    _, end, data, _ = hit
                else:
                    directory = contained_file(root, job)
                    if directory is None:
                        continue
                    st = _readonly_live_status(directory)
                    state = st.get('state')
                    if st.get('stale_reason') == 'unreadable':
                        continue
                    exited = state in ('queued', 'running') and st.get('stale_reason') == 'exited'
                    terminal = exited or state in _ended(council)
                    if not terminal and state not in ('queued', 'running'):
                        continue
                    end = None if exited or not terminal else st.get('finished') or st.get('updated')
                    if end is not None and not _finite(end):
                        end = datetime.fromisoformat(end).timestamp()
                    receipt = st.get('fetched_at')
                    if terminal and _finite(receipt) and 0 <= now - receipt <= 20:
                        end = max(end, receipt) if end is not None else receipt
                    data = None
                    if end is None or now - end <= 20:
                        data = _checked_live_snapshot(live, job, st, terminal)
                        if terminal and end is None:
                            end = data['t']
                if end is not None:
                    ended[job] = (sig, end, data if now - end <= 20 else None, started + _ARCHIVED_RECHECK)
                    if not 0 <= now - end <= 20:
                        continue
                    ttl = min(ttl, end + 20 - now)
                if data is not None:
                    jobs[job] = data
            except (ValueError, TypeError, AttributeError, OSError, OverflowError, RecursionError, council.CouncilError):
                continue
        result = {'t': now, 'jobs': jobs}
        cache.update(root=root, dir_sig=dir_sig, until=started + ttl, body=result, ended=ended, missing=missing)
        return result


# 每幕以打开页面的时间为起点。活动表的空种类表示该席已交稿，传递表按实际发生顺序排列。
DEMO_SCENES = {
    'ask': {
        'period': 68, 'title': 'README.md', 'seats': {'ask': 'claude'},
        'activity': {'ask': [(0, 'search', 'Crossref'), (20, 'read', 'README.md'),
                             (35, 'think', ''), (42, 'write', ''), (52, '', '')]},
        'flow': [(0, 'ask', 'codex', 'claude', 'README.md'), (52, 'answer', 'claude', 'codex', ''),
                 (56, 'fetched', 'claude', 'codex', '')],
    },
    'debate': {
        'period': 72, 'title': 'RFC.md', 'seats': {'a': 'claude', 'b': 'codex', 'mod': 'antigravity'},
        'activity': {'a': [(0, 'search', 'Crossref'), (17, 'write', ''), (26, '', ''),
                           (32, 'read', 'RFC.md'), (39, 'write', ''), (43, '', '')],
                     'b': [(1, 'read', 'RFC.md'), (20, 'write', ''), (29, '', ''),
                           (33, 'search', 'Crossref'), (41, 'write', ''), (46, '', '')],
                     'mod': [(46, 'write', ''), (56, '', '')]},
        'flow': [(0, 'assign', 'antigravity', 'claude', ''), (1, 'assign', 'antigravity', 'codex', ''),
                 (26, 'statement', 'claude', 'antigravity', ''), (29, 'statement', 'codex', 'antigravity', ''),
                 (32, 'assign', 'antigravity', 'claude', ''), (33, 'assign', 'antigravity', 'codex', ''),
                 (43, 'statement', 'claude', 'antigravity', ''), (43, 'challenge', 'claude', 'codex', ''),
                 (46, 'statement', 'codex', 'antigravity', ''), (46, 'agree', 'codex', 'claude', ''),
                 (56, 'summary', 'antigravity', 'user', '')],
    },
    'error': {
        'period': 24, 'title': 'agentapi', 'seats': {'ask': 'antigravity'},
        'activity': {'ask': [(0, 'think', ''), (8, '', '')]},
        'flow': [(0, 'ask', 'codex', 'antigravity', 'agentapi'), (8, 'error', 'antigravity', 'codex', 'ETIMEDOUT')],
    },
}


# 交给 Muse 并带回的演示话题（全是虚构内容）：设了 COUNCIL_PREVIEW_MUSE_DEMO=1 才叠加在预览数据上，只在内存里，不写盘。
MUSE_DEMO_TOPIC = '阅览区采光复测（Muse 演示）'
_MUSE_T0 = int(time.time())


def muse_demo(now=None):
    """一条话题：Claude 答完 → 交给 Muse → Muse 带回。返回 (记录摘要, 话题摘要, 话题视图, 记录视图)。"""
    import council
    now = _MUSE_T0 if now is None else now   # 编号和时间在进程内固定，几次请求拿到的是同一条记录
    key = council.thread_key(MUSE_DEMO_TOPIC)
    stamp = lambda t: datetime.fromtimestamp(t).strftime('%Y-%m-%d %H:%M:%S')
    asked, answered, handed, returned = now - 3600, now - 3420, now - 1800, now - 420
    rid = datetime.fromtimestamp(asked).strftime('%Y%m%d-%H%M%S') + '-问-阅览区采光'
    question = '阅览区窗边的照度应该怎么复测？'
    answer = '沿同一条测线取三个点：窗边、桌面中央、内侧。记录高度、时间和百叶角度，下次在相同位置复测。'
    topic_job = 'topic-' + key
    flow = [{'id': f'{topic_job}:1', 't': handed, 'k': 'handoff', 'from': 'claude', 'to': 'muse'},
            {'id': f'{topic_job}:2', 't': returned, 'k': 'return', 'from': 'muse', 'to': 'claude', 'handoff_id': f'{topic_job}:1'}]
    origin = {'app': 'Codex', 'id': 'muse-demo', 'title': '采光研究', 'v': 2}
    row = {'id': rid, 'kind': 'ask', 'source': 'Codex', 'started': stamp(asked), 'origin': origin, 'project': '采光研究',
           'title': question, 'engines': ['claude'], 'labels': ['Claude'], 'thread': MUSE_DEMO_TOPIC, 'thread_key': key, 'files': 0,
           'state': 'done', 'progress': council.STATE_ZH['done'], 'updated': stamp(answered), 'finished': stamp(answered),
           'seconds': int(answered - asked), 'result_version': 'demo-1', 'u': 0}
    turn = f'## {stamp(answered)} · Codex → Claude\n\n{question}\n\n### 回复\n\n{answer}\n'
    note = (f'\n## {stamp(returned)} · 带回 · Muse\n\n测线上的三个点我都复核了：窗边 820 lx，桌面中央 540 lx，内侧 310 lx。'
            '百叶角度记为 35°。建议下周同一时段再测一次。\n\n改过的文件：\n- 测量表/午后照度.md\n')
    topic = {'name': MUSE_DEMO_TOPIC, 'key': key, 'turns': 1, 'updated': stamp(returned),
             'file': f'话题/{key}.view.js', 'flow': flow}
    thread = {'name': MUSE_DEMO_TOPIC, 'md': note + '\n' + turn, 'updated': stamp(returned),
              'turns': [{'id': rid, 'at': stamp(answered), 'from': 'codex', 'to': 'claude'}], 'flow': flow}
    view = dict(row, question=question, answer=answer, flow=[])
    return row, topic, thread, view


def muse_demo_enabled():
    return os.environ.get('COUNCIL_PREVIEW_MUSE_DEMO') == '1'


def muse_demo_body(path, base=None):
    """给 /面板数据.js、/面板索引.js、话题视图、记录视图叠上演示话题；不是这几个路径返回 None。"""
    if not muse_demo_enabled():
        return None
    row, topic, thread, view = muse_demo()
    js = lambda var, key, obj: ('(window.%s = window.%s || {})[%s] = %s;\n'
                                % (var, var, json.dumps(key), json.dumps(obj, ensure_ascii=False))).encode('utf-8')
    if path == f"/话题/{topic['key']}.view.js":
        return js('COUNCIL_THREAD', topic['key'], thread)
    if path == f"/会商记录/{row['id']}/view.js":
        return js('COUNCIL_VIEW', row['id'], view)
    if base is None or path not in ('/面板数据.js', '/面板索引.js'):
        return None
    var, rows, topics = (('COUNCIL_DATA', 'jobs', 'threads') if path == '/面板数据.js' else ('COUNCIL_INDEX', 'records', 'topics'))
    try:
        text = base.decode('utf-8')
        data = json.loads(text[text.index('=') + 1:].strip().rstrip(';'))
    except ValueError:
        return None
    data[rows] = [r for r in data.get(rows, []) if r.get('id') != row['id']] + [row]
    data[topics] = [t for t in data.get(topics, []) if t.get('key') != topic['key']] + [topic]
    return (f'window.{var} = ' + json.dumps(data, ensure_ascii=False) + ';\n').encode('utf-8')


def demo_frame(scene, started, now=None):
    """实时接口、面板摘要和索引由同一幕同一时钟产生；循环开始时换任务编号。"""
    import council
    now = time.time() if now is None else now
    script = DEMO_SCENES[scene]
    cycles, elapsed = divmod(max(0, now - started), script['period'])
    start = started + cycles * script['period']
    job_id = f'demo-{scene}-{int(start * 1000)}'
    seats = script['seats']
    flow = [{'id': f'{job_id}:{i}', 't': start + at, 'k': kind, 'from': sender, 'to': to, 'l': label}
            for i, (at, kind, sender, to, label) in enumerate(script['flow'], 1) if at <= elapsed]
    act = {}
    for seat, steps in script['activity'].items():
        calls = 0
        for at, kind, label in steps:
            if at > elapsed:
                break
            if kind:
                calls += kind in ('search', 'read', 'tool', 'shell', 'edit')
                act[seat] = {'e': seats[seat], 'k': kind, 'l': label, 'since': start + at, 't': now, 'n': calls}
            else:
                act.pop(seat, None)
    end = next((event for event in flow if event['k'] in ('answer', 'summary', 'error')), None)
    live = {'v': 1, 'id': job_id, 't': now if act else flow[-1]['t'],
            'seats': seats, 'act': act, 'flow': flow}
    kind = 'debate' if scene == 'debate' else 'ask'
    engines = [e for seat, e in seats.items() if seat != 'mod']
    source = '面板' if kind == 'debate' else 'Codex'
    stamp = lambda t: datetime.fromtimestamp(t).strftime('%Y-%m-%d %H:%M:%S')
    state = 'running'
    if end:
        state = 'error' if end['k'] == 'error' else 'done'
    progress = council.STATE_ZH[state]
    if kind == 'debate' and not end:
        progress = '主持人总结中' if 'mod' in act else ('第 1 轮' if elapsed >= 32 else '第 0 轮')
    row = {'id': job_id, 'kind': kind, 'title': script['title'], 'source': source, 'state': state, 'progress': progress,
           'engines': engines, 'labels': [e.title() for e in engines], 'started': stamp(start), 'updated': stamp(live['t']),
           'finished': stamp(end['t']) if end else None, 'seconds': int((end['t'] if end else now) - start),
           'origin': {'app': source, 'title': script['title'], 'id': 'demo-' + scene}, 'flow': flow[-12:]}
    if kind == 'debate':
        row.update(moderator='Antigravity', moderator_engine=seats['mod'], rounds=1)
    if state == 'error':
        row['error'] = end['l']
    base = {'generated': stamp(now), 'version': council.VERSION, 'records_total': 1}
    panel = dict(base, jobs=[row], agents=preview_agents(), threads=[])
    index = dict(base, records=[row], topics=[], projects=[], kept={'projects': [], 'topics': [], 'records': []})
    return {'t': now, 'jobs': {job_id: live}}, panel, index


def legacy_stats(root, cfg):
    """旧统计器缺少逐文件边界检查，只把已核对的任务交给它，解析结果留在内存。"""
    import council
    seen_memory()  # 旧版 stats_record 通过这一标记禁止恢复状态时回写。
    index = live_js('/面板索引.js', 'COUNCIL_INDEX') or {}
    keys = {t['name']: t['key'] for t in index.get('topics') or [] if isinstance(t, dict)
            and isinstance(t.get('name'), str) and isinstance(t.get('key'), str)}
    rows, aux, skipped = [], {}, 0
    entries = sorted(root.iterdir(), reverse=True) if root and root.is_dir() else []
    for entry in entries:
        directory = contained_file(root, entry.name)
        if not directory or entry.name.startswith('topic-') or not directory.is_dir():
            continue
        if any(contained_file(directory, f) is None for f in (*council.STATS_FILES, 'terminal.json')):
            skipped += 1
            continue
        try:
            row, info = council.stats_record(str(directory), cfg)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, council.CouncilError):
            row = None
        if row is None:
            skipped += 1
            continue
        rows.append(row)
        aux[row['i']] = dict(info, th=keys.get(info.get('tn'), info.get('th')))
    return council._stats_assemble(rows, aux, skipped)


def _preview_stats(cfg):
    import council
    records = str(LIVE / '会商记录')
    if STATS_CACHE is None:
        options = {'memory_cache': _STATS_RECORDS} if 'memory_cache' in inspect.signature(council.build_stats).parameters else {}
        return council.build_stats(rec_dir=records, out=False, cache=False, cfg=cfg, **options)
    cache = STATS_CACHE.absolute()
    parent = cache.parent
    try:
        if parent.resolve() != parent or cache.resolve().is_relative_to(LIVE.resolve()):
            return council.build_stats(rec_dir=records, out=False, cache=False, cfg=cfg)
        try:
            info = cache.lstat()
        except FileNotFoundError:
            info = None
        if info and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
            return council.build_stats(rec_dir=records, out=False, cache=False, cfg=cfg)
        parent.mkdir(parents=True, exist_ok=True)
        # 旧统计器的临时文件名固定。让它只在本次独占的新目录中写，再原子发布解析缓存。
        with tempfile.TemporaryDirectory(dir=parent) as work:
            stage = str(Path(work) / cache.name)
            if info:
                shutil.copyfile(cache, stage)
            before = council._sig(stage)
            try:
                data = council.build_stats(rec_dir=records, out=False, cache=stage, cfg=cfg)
                if before != council._sig(stage):
                    os.replace(stage, cache)
                return data
            finally:
                council._STATS_MEM.pop(stage, None)
    except (OSError, RuntimeError):
        return council.build_stats(rec_dir=records, out=False, cache=False, cfg=cfg)


def stats_js():
    """面板统计.js：用正式版的会商记录在内存里现算（只读，不写文件），30 秒内复用。返回 (内容, 算好了几秒)。"""
    import council
    with _STATS_LOCK:
        live = str(LIVE)
        if _STATS['body'] is None or _STATS['live'] != live or time.monotonic() - _STATS['t'] > STATS_TTL:
            cfg = council.load_cfg(str(LIVE / 'config.json'))
            if getattr(council, '_stats_topic_keys', None) is not None:
                data = _preview_stats(cfg)
            else:
                data = legacy_stats(contained_file(LIVE, '会商记录'), cfg)
            body = 'window.COUNCIL_STATS = ' + json.dumps(data, ensure_ascii=False, separators=(',', ':')) + ';\n'
            _STATS.update(live=live, t=time.monotonic(), body=body.encode('utf-8'))
        return _STATS['body'], int(time.monotonic() - _STATS['t'])


def preview_agents():
    """预览里用的成员列表：环境变量 COUNCIL_PREVIEW_AGENTS（逗号分隔的成员编号）优先，否则是新版注册表里接入的成员。"""
    import council
    want = [x.strip().lower() for x in os.environ.get('COUNCIL_PREVIEW_AGENTS', '').split(',') if x.strip()]
    if not want:
        return council.agents_list()
    known = {m['id']: m for m in council.MEMBERS}
    return [{k: known[i][k] for k in ('id', 'name', 'vendor', 'species')} if i in known else {'id': i, 'name': i.title(), 'vendor': ''}
            for i in dict.fromkeys(want)]


def with_agents(body):
    """旧版写的 面板数据.js 里没有 agents：补上（只改发出去的内容，不改文件）。已经有了、又没要求演示别的成员，就原样返回。"""
    override = bool(os.environ.get('COUNCIL_PREVIEW_AGENTS'))
    try:
        text = body.decode('utf-8')
        data = json.loads(text[text.index('=') + 1:].strip().rstrip(';'))
    except ValueError:
        return body
    if not isinstance(data, dict) or (isinstance(data.get('agents'), list) and data['agents'] and not override):
        return body
    data['agents'] = preview_agents()
    return ('window.COUNCIL_DATA = ' + json.dumps(data, ensure_ascii=False) + ';\n').encode('utf-8')


def legacy_options(cfg):
    """旧版 model_options 会写 PANEL_STATE。这里只调用读接口，结果随进程退出消失。"""
    import council
    with _OPTIONS_LOCK:
        if (_OLD_OPTIONS.get('root') == LIVE and _OLD_OPTIONS.get('cfg') == cfg
                and time.monotonic() - _OLD_OPTIONS['at'] < 600):
            return _OLD_OPTIONS['value']
        opts = {engine: council.model_capabilities(engine, persist=False) for engine in council.EFFORTS}
        value = council.configured_options(cfg, opts)
        value['agents'] = preview_agents()
        _OLD_OPTIONS.update(root=LIVE, cfg=cfg, at=time.monotonic(), value=value)
        return value


def options_json():
    """设置页的选项和当前值（只读）：可选的模型照新版的规则列，当前值取自正式版的 config.json。"""
    import council
    cfg = council.load_cfg(str(LIVE / 'config.json'))
    try:
        result = council.model_options(cfg, persist=False)
    except TypeError as error:
        if "unexpected keyword argument 'persist'" not in str(error):
            raise
        result = legacy_options(cfg)
    return json.dumps(result, ensure_ascii=False).encode('utf-8')


def preview_weather():
    import council
    location = council.configured_weather(LIVE / 'config.json')
    kind = os.environ.get('COUNCIL_PREVIEW_WEATHER', '').strip().lower()
    if not kind:
        return council.get_weather(location)
    if kind not in ('clear', 'cloudy', 'rain', 'snow', 'fog', 'thunder'):
        return None
    local = datetime.now().astimezone()
    return {'kind': kind, 'isDay': 6 <= local.hour < 18, 'tempC': None, 'city': (location or {}).get('city', ''),
            'at': local.astimezone(timezone.utc).isoformat(timespec='seconds')}


def preview_tools():
    import council
    probe = getattr(council, 'local_tools', None)
    if probe is None:
        return {'tools': []}
    cfg = council.load_cfg(str(LIVE / 'config.json'))
    try:
        inspect.signature(probe).bind(cfg)
    except TypeError:
        # 旧后端不接受配置；沿用其余入口的只读扫描，按 LIVE 的设置核对 Antigravity。
        result = probe()
        exe = (cfg.get('antigravity') or {}).get('exe')
        rel = Path('Programs/antigravity/resources/bin/language_server.exe')
        candidates = [Path(exe)] if exe else [Path(os.environ.get('LOCALAPPDATA', '')) / rel,
                                               Path.home() / 'AppData/Local' / rel]
        for item in result['tools']:
            if item['id'] == 'antigravity':
                found = any(p.is_file() for p in candidates)
                item.update(installed=found, can_ask=bool(found and item['supported']),
                            source='installation' if found else 'not_found')
        return result
    return probe(cfg)


def code_file(path):
    if path in ('/面板.html', '/面板.webmanifest'):
        return HERE / path.lstrip('/')
    # v4 的设计稿只在本机预览里看：概念稿（标志方向、小家伙、工作室各幕、圆桌方向图）、logo 候选、截图、小家伙设定图
    for sub in ('概念稿', 'logo候选', '截图', '小家伙设定'):
        if path.startswith(f'/workspace/{sub}/'):
            f = (HERE / path.lstrip('/')).resolve()
            if f.is_relative_to(HERE / 'workspace' / sub) and f.suffix in ('.html', '.js', '.png', '.jpg', '.webp', '.svg') and f.is_file():
                return f
    if path.startswith('/面板素材/'):
        f = (HERE / path.lstrip('/')).resolve()
        if f.is_relative_to(HERE / '面板素材') and f.suffix in TYPES and f.is_file():
            return f
    return None


class Preview(BaseHTTPRequestHandler):
    def parse_request(self):
        if not super().parse_request():
            return False
        port = self.server.server_port
        host = self.headers.get('Host', '').lower()
        origin = self.headers.get('Origin')
        site = self.headers.get('Sec-Fetch-Site', 'none')
        path = unquote(self.path.partition('?')[0])
        public_page = path == '/' or path.rstrip('/') in SHORT or path in PUBLIC_DEMOS or DEMO_PAGE.fullmatch(path)
        navigation = (self.command == 'GET' and public_page
                      and self.headers.get('Sec-Fetch-Mode') == 'navigate'
                      and self.headers.get('Sec-Fetch-Dest') == 'document')
        if (host not in (f'localhost:{port}', f'127.0.0.1:{port}')
                or any(len(self.headers.get_all(h, [])) > 1 for h in ('Host', 'Origin', 'Sec-Fetch-Site', 'X-Council'))
                or any(h in self.headers for h in ('Forwarded', 'X-Forwarded-For', 'X-Forwarded-Host', 'Tailscale-User-Login'))
                or not self.path.startswith('/')
                or (not navigation and (site not in ('same-origin', 'none') or
                                        (origin is not None and origin.lower() != 'http://' + host)))
                or (self.command == 'POST' and path == '/api/seen' and self.headers.get('X-Council') != '1')):
            self.drain_body()
            self.send(403, 'application/json', b'{"ok":false,"error":"origin"}')
            return False
        return True

    def end_headers(self):
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('X-Content-Type-Options', 'nosniff')
        super().end_headers()

    def demo_clock(self, query):
        # Referer 只认本机同源面板；不共享浏览器 cookie，多页可同时演示不同幕。
        params = parse_qs(query)
        if 'scene' not in params:
            try:
                ref = urlsplit(self.headers.get('Referer', ''))
            except ValueError:
                return None
            if ref.scheme == 'http' and ref.netloc.lower() == self.headers['Host'].lower():
                if unquote(ref.path) == '/面板.html':
                    params = parse_qs(ref.query)
                else:
                    match = DEMO_PAGE.fullmatch(ref.path)
                    if match:
                        return match[1], int(match[2]) / 1000
        scene = params.get('scene', [''])[0]
        if scene not in DEMO_SCENES:
            return None
        now = time.time()
        try:
            start = float(params['start'][0])
            if 0 < start <= now:
                return scene, start
        except (KeyError, ValueError):
            pass
        return scene, self.server.demo_starts.setdefault(scene, now)

    def drain_body(self):
        # 拒绝前先把请求正文读掉：没读完就回 403 并关连接，Windows 会直接重置，客户端读不到 403（WinError 10053）
        if getattr(self, '_drained', False) or self.command not in ('POST', 'PUT', 'PATCH'):
            return
        self._drained = True
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            return
        if 0 < n <= 1024 * 1024:
            try:
                read_panel_body(self, n, timeout=1)
            except (ValueError, OSError):
                pass

    def send(self, status, kind, body, extra=None):
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        import council
        url = urlsplit(self.path)
        path = unquote(url.path)
        demo_page = DEMO_PAGE.fullmatch(path)
        if demo_page:
            path = '/面板.html'
        params = parse_qs(url.query)
        scene = params.get('scene', [''])[0]
        if not demo_page and path in ('/', '/panel', '/面板.html') and scene in DEMO_SCENES:
            # 把时钟写在本页路径里：面板切换视图会清掉 query，子请求仍可从 Referer 找回这场演示。
            start = int((self.demo_clock(url.query)[1] if 'start' in params else time.time()) * 1000)
            return self.send(302, 'text/plain', b'', {'Location': f'/demo-{scene}-{start}.html#studio=1'})
        if path == '/' or path.rstrip('/') in SHORT:
            to = SHORT.get(path.rstrip('/'), '/面板.html')
            self.send_response(HTTPStatus.FOUND)
            self.send_header('Location', quote(to) + ('?' + url.query if url.query else '') + ('#studio=1' if to == '/面板.html' else ''))
            self.end_headers()
            return
        if path == '/api/preview':
            return self.send(200, 'application/json', json.dumps(preview_identity()).encode())
        if path == '/api/diff':
            ref = params.get('ref', [''])[0]
            if not 0 < len(ref) <= 300 or not council._seen_record_id(ref):
                return self.send(400, 'application/json', b'{"ok":false,"error":"ref"}')
            sample = {'root': 'Roundbench/demo', 'at': '2026-12-05 12:00:00', 'truncated': False, 'files': [
                {'path': 'example.txt', 'staged': False, 'binary': False, 'hunks': [{'old_start': 1, 'new_start': 1, 'lines': [
                    {'t': '-', 'old': 1, 'new': None, 'text': 'timeout = 10'},
                    {'t': '+', 'old': None, 'new': 1, 'text': 'timeout = 20'}]}]}]}
            return self.send(200, 'application/json', json.dumps(sample).encode())
        if path == '/api/ask-preview':
            ref = params.get('ref', [''])[0]
            root = contained_file(LIVE, '会商记录')
            if not root or not contained_file(root, ref, 'job.json'):
                return self.send(400, 'application/json', b'{"ok":false,"error":"ref"}')
            try:
                result = council.ask_preview(ref, str(root))
            except council.CouncilError as exc:
                return self.send(400, 'application/json', json.dumps({'ok': False, 'error': str(exc)}).encode())
            return self.send(200, 'application/json', json.dumps(result).encode())
        if path == '/api/tools':
            return self.send(200, 'application/json', json.dumps(preview_tools(), ensure_ascii=False).encode())
        if path in ('/api/live', '/面板数据.js', '/面板索引.js', '/面板统计.js') or path.startswith(('/会商记录/', '/话题/')):
            clock = self.demo_clock(url.query)
            if clock:
                snap, panel, index = demo_frame(*clock)
                if path == '/api/live':
                    return self.send(200, 'application/json', json.dumps(snap, allow_nan=False).encode('ascii'))
                if path in ('/面板数据.js', '/面板索引.js'):
                    obj, var, rows = ((panel, 'COUNCIL_DATA', 'jobs') if path == '/面板数据.js'
                                      else (index, 'COUNCIL_INDEX', 'records'))
                    body = (f'window.{var} = ' + json.dumps(obj, ensure_ascii=False) + ';\n').encode()
                    return self.send(200, TYPES['.js'], with_unread(body, rows, var, (',', ':')))
                row = panel['jobs'][0]
                if path == '/面板统计.js':
                    import council
                    record = dict(i=row['id'], t=row['started'], k=row['kind'], s=row['state'], e=row['engines'],
                                  sec=row['seconds'])
                    if 'moderator_engine' in row:
                        record['m'] = row['moderator_engine']
                    stats = council._stats_assemble([record], {row['id']: {'pk': council.project_key(row['origin'])}}, 0)
                    return self.send(200, TYPES['.js'], ('window.COUNCIL_STATS = ' + json.dumps(stats) + ';\n').encode())
                if path == f"/会商记录/{row['id']}/view.js":
                    view = dict(row, question=row['title'])
                    if row['state'] == 'done':
                        view['summary' if row['kind'] == 'debate' else 'answer'] = row['title']
                    body = ('(window.COUNCIL_VIEW = window.COUNCIL_VIEW || {})[' + json.dumps(row['id'])
                            + '] = ' + json.dumps(view, ensure_ascii=False) + ';\n')
                    return self.send(200, TYPES['.js'], body.encode())
                return self.send(404, 'text/plain', b'')
            if path == '/api/live':
                snap = dict(real_live_snapshot())
                snap.setdefault('guests', [])   # 预览只读，没有待收回的交接；演示模式下给一位在干活的 Muse
                if muse_demo_enabled():
                    import council
                    snap['guests'] = [{'id': 'muse', 'state': 'working', 'topic': MUSE_DEMO_TOPIC, 'job': 'topic-' + council.thread_key(MUSE_DEMO_TOPIC),
                                       'since': int(time.time()) - 90, 'handoff': 'demo', 'from': 'claude'}]
                if muse_demo_enabled():   # 演示话题的交接 / 带回也要出现在实时传递里（工作室、对话线）
                    flow = muse_demo()[2]['flow']
                    snap.setdefault('jobs', {})[flow[0]['id'].rsplit(':', 1)[0]] = {
                        'v': 1, 'id': flow[0]['id'].rsplit(':', 1)[0], 'seats': {}, 'act': {}, 'flow': flow, 't': flow[-1]['t']}
                return self.send(200, 'application/json', json.dumps(snap, allow_nan=False).encode('ascii'))
        if path == '/面板统计.js':
            try:
                body, age = stats_js()
            except Exception as error:
                return self.send(500, 'text/plain; charset=utf-8', f'面板统计没算出来：{type(error).__name__}'.encode('utf-8'))
            return self.send(200, TYPES['.js'], body, {'X-Council-Data-Age': str(age)})
        if path == '/api/weather':
            return self.send(200, 'application/json; charset=utf-8', json.dumps(preview_weather(), ensure_ascii=False).encode('utf-8'))
        if path == '/api/handoff':      # 交接卡查目标能不能用：预览里一律当作能用，真正交出去（POST）仍然拒绝
            targets = [{'id': e, 'ok': True} for e in ('claude', 'codex', 'antigravity', 'muse')]
            return self.send(200, 'application/json; charset=utf-8', json.dumps({'targets': targets, 'preview': True, 'can_deliver': False}).encode('utf-8'))
        if path == '/api/options':      # 设置页的选项和当前值：只读（保存仍然拒绝）
            try:
                return self.send(200, 'application/json; charset=utf-8', options_json())
            except Exception as error:
                return self.send(500, 'application/json; charset=utf-8', json.dumps({'error': f'设置选项没读出来：{type(error).__name__}'},
                                                                                      ensure_ascii=False).encode('utf-8'))
        demo = muse_demo_body(path)
        if demo is not None:
            return self.send(200, TYPES['.js'], demo)
        f = data_file(path)
        if f is not None:
            if f.name == 'view.js' and hasattr(council, 'record_view_current'):
                meta = contained_file(f.parent, 'job.json')
                if meta and meta.is_file():
                    try:
                        directory = str(f.parent)
                        st = council.job_status_readonly(directory)
                        if not council.record_view_current(directory, st):
                            return self.send(200, TYPES['.js'], council.record_view_js(directory, st).encode('utf-8'))
                    except (OSError, council.CouncilError):
                        return self.send(404, TYPES['.js'], b'')
            if not f.is_file():
                return self.send(404, 'text/plain; charset=utf-8', '还没有这份数据'.encode('utf-8'))
            try:
                body = f.read_bytes()
            except FileNotFoundError:
                return self.send(404, 'text/plain', b'')
            except OSError:
                return self.send(503, 'text/plain', b'', {'Retry-After': '2'})
            body = muse_demo_body(path, body) or body
            if path == '/面板数据.js':
                body = with_unread(with_agents(body), 'jobs', 'COUNCIL_DATA', (', ', ': '), from_live=True)
            elif path == '/面板索引.js':
                body = with_unread(body, 'records', 'COUNCIL_INDEX', (',', ':'), from_live=True)
            return self.send(200, TYPES['.js'], body)
        f = code_file(path)
        if f is not None:
            try:
                body = f.read_bytes()
            except FileNotFoundError:
                return self.send(404, 'text/plain', b'')
            except OSError:
                return self.send(503, 'text/plain', b'', {'Retry-After': '2'})
            if path == '/面板.html' or f.suffix == '.webmanifest' and council.PANEL_FILES.fullmatch(path):
                body = council.version_panel_icons(body, council.panel_icon_version())
            if f.name == '面板.html':
                page = body.decode('utf-8').replace('<html ', '<html data-council-preview="readonly" ', 1)
                # 窗口标题带上"新版设计预览"：试用小窗靠它认出已经开着的预览窗口（标题前半截随面板改，也认得）
                page = re.sub(r'<title>(.*?)</title>', lambda m: f'<title>{m.group(1)} · 新版设计预览</title>', page, count=1, flags=re.S)
                # 预览标记：只在预览里出现；不折行、不带品牌色，3 秒后淡出，免得盖住页面底部的控件和截图（窗口标题里一直有"新版设计预览"）
                badge = ('<style>@keyframes wh-preview-badge{0%,78%{opacity:1}100%{opacity:0}}</style>'
                         '<div aria-hidden="true" style="position:fixed;left:50%;bottom:10px;transform:translateX(-50%);z-index:99;padding:4px 10px;border-radius:999px;'
                         'background:rgba(16,16,18,.78);color:#fff;font:11px/1.4 system-ui,sans-serif;white-space:nowrap;pointer-events:none;'
                         'animation:wh-preview-badge 3.6s ease forwards">'
                         '新版设计预览 · 真实会商数据只读</div>')
                page = page.replace('</body>', badge + '</body>', 1)
                body = page.encode('utf-8')
                # 和正式面板服务一样带上内容安全策略：预览里能跑的，正式版里也一定能跑（import map、按需加载、d3 都要过这一关）
                import council
                return self.send(200, TYPES['.html'], body, {'Content-Security-Policy': council.panel_csp(body),
                                                             'Referrer-Policy': 'same-origin'})
            return self.send(200, TYPES.get(f.suffix) or mimetypes.guess_type(f.name)[0] or 'application/octet-stream', body)
        if path.startswith('/api/'):
            return self.read_only()
        self.send_error(404)

    def read_only(self):
        self.drain_body()
        from council import ui_text
        msg = json.dumps({'error': ui_text('这是新版设计的只读预览：请在正式的 Roundbench 里保留、删除或修改设置。',
                                           'This preview is read-only. Use Roundbench to keep or delete items or change settings.',
                                           '읽기 전용 미리보기입니다. 보관, 삭제, 설정 변경은 라운드벤치에서 하세요.')}, ensure_ascii=False)
        self.send(403, 'application/json; charset=utf-8', msg.encode('utf-8'))

    def do_POST(self):
        import council
        path = unquote(urlsplit(self.path).path)
        if path not in ('/api/seen', '/api/ask'):
            return Preview.read_only(self)
        def reply(status, obj):
            self.send(status, 'application/json; charset=utf-8', json.dumps(obj, ensure_ascii=False).encode('utf-8'))
        if path == '/api/ask':   # 预览里不创建任何东西
            self.drain_body()
            return reply(403, {'ok': False, 'error': 'preview'})
        try:
            n = int(self.headers.get('Content-Length') or 0)
            self._drained = 0 <= n <= 256 * 1024
            body = json.loads(read_panel_body(self, n).decode('utf-8') or '{}') if self._drained else None
        except TimeoutError:
            return reply(408, {'ok': False, 'error': 'timeout'})
        except (ValueError, UnicodeDecodeError):
            body = None
        ids = body.get('ids') if isinstance(body, dict) else None
        if not isinstance(ids, list) or len(ids) > 500 or not all(isinstance(x, str) and 0 < len(x) <= 300 for x in ids):
            self.drain_body()
            return reply(400, {'ok': False, 'error': 'ids'})
        clock = self.demo_clock(urlsplit(self.path).query)
        index = demo_frame(*clock)[2] if clock else live_js('/面板索引.js', 'COUNCIL_INDEX') or {}
        records = index.get('records') or []
        if not clock:
            requested = set(ids)
            for record in records:
                if isinstance(record, dict):
                    refresh_active_summary(record, verify_result=record.get('id') in requested)
        try:
            versions = council.checked_seen_versions(ids, body.get('versions', {}))
            return reply(200, mark_preview_seen(ids, body.get('by'), records, versions))
        except council.CouncilError as exc:
            return reply(400, {'ok': False, 'error': str(exc)})

    def log_message(self, *_):
        pass


class PreviewServer(ThreadingHTTPServer):
    # 默认 listen 队列只有 5：几个截图脚本同时开页面时会被拒绝连接（ERR_CONNECTION_REFUSED），冒烟测试随机失败
    request_queue_size = 64
    daemon_threads = True
    # 独占端口：Windows 上 SO_REUSEADDR 允许两个进程同时绑 8878，再开一次「试用新版」就多出一个预览，悄悄分走一半请求。
    # 现在第二个绑不上就退出（已经开着的那个照常服务）
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


# 浏览器不肯打开的端口（Chromium 的 restricted ports）。端口由系统随机给时可能正好碰上，换一个再绑
BLOCKED_PORTS = frozenset((1719, 1720, 1723, 2049, 3659, 4045, 4190, 5060, 5061, 6000, 6566, 6665, 6666, 6667, 6668, 6669, 6679, 6697, 10080))


def create_server(port=PORT):
    seen_memory()
    server = PreviewServer(('127.0.0.1', port), Preview)
    while not port and server.server_port in BLOCKED_PORTS:
        server.server_close()
        server = PreviewServer(('127.0.0.1', port), Preview)
    server.demo_starts = {}
    return server


def _preview_version():
    from hashlib import sha256
    version = sha256(os.fsencode(os.path.normcase(HERE)))
    for source in (Path(__file__), HERE / 'council.py'):
        version.update(source.read_bytes())
    return version.hexdigest()


PREVIEW_VERSION = _preview_version()  # 在启动时固定，旧进程不能因磁盘文件更新而冒充新版。


def preview_identity():
    from hashlib import sha256
    return {'service': 'white-house-preview', 'version': PREVIEW_VERSION,
            'data': sha256(os.fsencode(os.path.normcase(LIVE))).hexdigest()}


def _probe_preview(port):
    from http.client import HTTPConnection, HTTPException
    connection = HTTPConnection('127.0.0.1', port, timeout=0.5)
    deadline = None
    try:
        connection.connect()
        peer = connection.sock

        def stop_read():
            try:
                peer.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        # HTTPConnection 的 timeout 只限制单次 read；占用端口的程序可能一直缓慢发送响应头。
        deadline = threading.Timer(0.5, stop_read)
        deadline.daemon = True
        deadline.start()
        connection.request('GET', '/api/preview', headers={'X-Council': '1'})
        response = connection.getresponse()
        return response.status == 200 and json.loads(response.read(1024)) == preview_identity()
    except (OSError, HTTPException, ValueError, RecursionError):
        return False if deadline is not None else None  # 连接成功但身份不符 / 未连到服务
    finally:
        if deadline is not None:
            deadline.cancel()
        connection.close()


def preview_ready(port=PORT):
    return _probe_preview(port) is True


def preview_environment(port):
    return dict(os.environ, COUNCIL_LIVE_HOME=str(LIVE), COUNCIL_PREVIEW_PORT=str(port))


def ensure_preview(port=PORT):
    import subprocess
    import tempfile
    if not 1 <= port <= 65535:
        raise ValueError('端口 / Port / 포트: 1–65535')
    ready = _probe_preview(port)
    if ready:
        return
    if ready is False:
        raise OSError('端口已被占用，服务、版本或数据目录不符 / Port in use with a different service, version or data directory'
                      ' / 포트 사용 중, 서비스·버전·데이터 경로 불일치')
    with tempfile.TemporaryFile() as errors:
        child = subprocess.Popen([sys.executable, '-B', '-X', 'utf8', str(Path(__file__).resolve())],
                                 env=preview_environment(port),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errors,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if preview_ready(port):
                return child
            if child.poll() is not None:
                errors.seek(0)
                detail = errors.read().decode('utf-8', 'replace').strip()
                raise RuntimeError(detail or f'退出码 / Exit code / 종료 코드: {child.returncode}')
            time.sleep(0.1)
        child.kill()
        child.wait()
        raise TimeoutError('预览服务或版本未确认 / Preview service or version unverified / 미리보기 서비스 또는 버전 확인 실패')


def _preview_widget_ready(identity, suffix):
    import ctypes
    import 任务栏小窗 as widget
    hwnd = widget.u32.FindWindowW('AICouncilWidgetPreview-' + suffix, None)
    if not hwnd:
        return False
    owner = widget.W.DWORD()
    get_owner = widget.u32.GetWindowThreadProcessId
    get_owner.argtypes = (widget.W.HWND, ctypes.POINTER(widget.W.DWORD))
    if not get_owner(hwnd, ctypes.byref(owner)):
        return False
    state = HERE / 'workspace' / f'小窗预览-{suffix}.json'
    try:
        if state.resolve(strict=True) != state:
            return False
        receipt = json.loads(state.read_text(encoding='utf-8'))
    except (OSError, ValueError, RuntimeError):
        return False
    return isinstance(receipt, dict) and receipt.get('identity') == identity and receipt.get('pid') == owner.value


def ensure_preview_widget(port):
    import subprocess
    import 任务栏小窗 as widget
    identify = getattr(widget, 'preview_widget_identity', None)
    if not callable(identify):
        raise RuntimeError('小窗版本不兼容 / Incompatible preview widget / 미리보기 창 버전 불일치')
    identity, suffix = identify(port, preview_identity())
    def safe_output(path):
        return (not path.is_relative_to(LIVE) and path.resolve() == path
                and (not path.exists() or path.stat().st_nlink == 1))

    # 核对已知的最终文件以及此前遗留的暂存文件。
    workspace = HERE / 'workspace'
    for name in (f'小窗预览-{suffix}.json', '小窗预览位置.json'):
        if not safe_output(workspace / name) or not all(map(safe_output, workspace.glob(name + '.*.tmp'))):
            raise OSError('小窗写入位置不安全 / Unsafe widget output path / 작은 창 저장 경로가 안전하지 않습니다')
    if _preview_widget_ready(identity, suffix):
        return
    env = preview_environment(port)
    if env.get('COUNCIL_WIDGET_LOG') and not safe_output(HERE / env['COUNCIL_WIDGET_LOG']):
        env.pop('COUNCIL_WIDGET_LOG')
    child = subprocess.Popen([str(Path(sys.executable).with_name('pythonw.exe')), '-B', '-X', 'utf8', str(HERE / '任务栏小窗.py'), '--preview'],
                             cwd=HERE, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    # Bar.run 最多等待任务栏 30 秒。同实例并发启动时，拿不到互斥的子进程正常退出，等持有者的回执。
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        if _preview_widget_ready(identity, suffix):
            return
        if child.poll() not in (None, 0):
            raise RuntimeError(f'小窗未就绪 / Widget did not start / 작은 창 시작 실패 ({child.returncode})')
        time.sleep(0.05)
    if child.poll() is None:
        child.terminate()
        child.wait()
    raise TimeoutError('小窗身份未确认 / Widget identity unverified / 작은 창 인스턴스 확인 실패')


def launch_preview(port, widget=False):
    ensure_preview(port)
    if widget:
        ensure_preview_widget(port)
        if not preview_ready(port):
            raise RuntimeError('预览实例已更改 / Preview instance changed / 미리보기 인스턴스 변경')
    return f'http://127.0.0.1:{port}/'


if __name__ == '__main__':
    try:
        if '--ensure' in sys.argv[1:]:
            print(launch_preview(PORT, widget='--widget' in sys.argv[1:]))
        else:
            with create_server() as server:
                if not (LIVE / '面板数据.js').is_file():
                    print(f'提示：没找到正式版的会商数据（{LIVE}），页面会是空的。', file=sys.stderr)
                from council import ui_text
                label = ui_text('Roundbench 新版设计预览', 'Roundbench design preview', '라운드벤치 디자인 미리보기')
                print(f'{label} · http://127.0.0.1:{server.server_port}/ · {LIVE}', flush=True)
                server.serve_forever()
    except (OSError, RuntimeError, ValueError) as error:
        raise SystemExit(f'预览启动失败 / Preview startup failed / 미리보기 시작 실패 (127.0.0.1:{PORT}): {error}')
    except KeyboardInterrupt:
        pass
