# -*- coding: utf-8 -*-
"""
Roundbench · council.py
让 Codex、Claude 与 Antigravity（Gemini）在任何窗口里互相调用、多轮讨论。只用 Python 标准库（3.9+）。

常用命令（PowerShell 里用 council.ps1，cmd 里用 council.cmd，效果相同）：
  council ask codex  "问题" [-f 文件 ...] [-d 目录 ...] [--thread 话题] [--strong]
  council ask claude "问题" [...] [--backend relay --model 模型 --effort 强度]
  council ask antigravity "问题" [...] [--thread 话题] [--model auto|模型编号]   （默认按需打开 Antigravity）
  council debate "问题" [--template 选题|审阅|决策|通用] [--rounds 2] [-f 文件 ...] [--out 目录] [--background]
  council debate "问题" --a codex --b antigravity [--c claude]   （--c 加入第三方，三方辩论）
  council resume <编号>           （继续中断的辩论）
  council status [编号|latest]    council show [编号|latest]    council list    council threads
  council backfill [--dry-run]    （给旧记录补上"发起窗口"）
  council selftest [--live]
"""
from __future__ import annotations

import collections
from contextlib import ExitStack, contextmanager, nullcontext
import datetime as dt
import functools
import glob
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import uuid
import unicodedata
import zlib

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

VERSION = '4.13.0'   # 版本历史见 更新日志.md
HOME = os.path.dirname(os.path.realpath(__file__))
REC_DIR = os.path.join(HOME, '会商记录')
TOPIC_DIR = os.path.join(HOME, '话题')
WORK_DIR = os.path.join(HOME, 'workspace')
WIN_DIR = os.path.join(HOME, '窗口')   # 三个模型各自的工作文件夹：它们的会话在各自的应用里按这个文件夹归在一起
# 成员注册表（v4.1）：面板、工作室、数据图、小窗都照这张表显示"谁在会商"，顺序就是界面上的顺序。
# 以后接入新的 AI：在这里加一行（或去掉预设那一行的 preset），再在 Participant 里接上它的调用方式即可。
#   id 和引擎编号一致；species 是工作室里的毛绒小动物（和 面板素材/成员.js 一致）；
#   preset=True：颜色和小动物都备好了、但还没接入，不出现在任何界面上（配色覆盖可以提前设）。
MEMBERS = (
    {'id': 'claude', 'name': 'Claude', 'vendor': 'Anthropic', 'species': 'crab'},
    {'id': 'codex', 'name': 'Codex', 'vendor': 'OpenAI', 'species': 'jellyfish'},
    {'id': 'antigravity', 'name': 'Antigravity', 'vendor': 'Google', 'species': 'rabbit'},
    {'id': 'deepseek', 'name': 'DeepSeek', 'vendor': 'DeepSeek', 'species': 'whale', 'preset': True},
    {'id': 'qwen', 'name': 'Qwen', 'vendor': 'Alibaba', 'species': 'meerkat', 'preset': True},
    {'id': 'kimi', 'name': 'Kimi', 'vendor': 'Moonshot', 'species': 'owl', 'preset': True},
    {'id': 'grok', 'name': 'Grok', 'vendor': 'xAI', 'species': 'fox', 'preset': True},
    {'id': 'mistral', 'name': 'Mistral', 'vendor': 'Mistral AI', 'species': 'cat', 'preset': True},
    {'id': 'cursor', 'name': 'Cursor', 'vendor': 'Anysphere', 'species': 'mouse', 'preset': True},
    {'id': 'copilot', 'name': 'Copilot', 'vendor': 'GitHub', 'species': 'octopus', 'preset': True},
    {'id': 'glm', 'name': 'GLM', 'vendor': 'Zhipu AI (Z.ai)', 'species': 'elephant', 'preset': True},
    {'id': 'doubao', 'name': 'Doubao', 'vendor': 'ByteDance', 'species': 'hamster', 'preset': True},
    {'id': 'minimax', 'name': 'MiniMax', 'vendor': 'MiniMax', 'species': 'snail', 'preset': True},
    {'id': 'hunyuan', 'name': 'Hunyuan', 'vendor': 'Tencent', 'species': 'penguin', 'preset': True},
    {'id': 'ernie', 'name': 'ERNIE', 'vendor': 'Baidu', 'species': 'bear', 'preset': True},
    {'id': 'llama', 'name': 'Llama', 'vendor': 'Meta', 'species': 'alpaca', 'preset': True},
    {'id': 'opencode', 'name': 'OpenCode', 'vendor': 'SST', 'species': 'beaver', 'preset': True},
)
# 成员别名（和 面板素材/成员.js、任务栏小窗.py 的 ALIASES 一致；测试逐项对照）
MEMBER_ALIASES = {
    'anthropic': 'claude', 'claude-code': 'claude', 'claudecode': 'claude', 'claude code': 'claude', 'openai': 'codex', 'gpt': 'codex',
    'chatgpt': 'codex', 'codex-cli': 'codex', 'openai-codex': 'codex', 'gemini': 'antigravity', 'google': 'antigravity', 'gemini-cli': 'antigravity',
    'gemini cli': 'antigravity', 'antigravity-cli': 'antigravity', 'deepseek-v4': 'deepseek', 'deepseek-coder': 'deepseek', '深度求索': 'deepseek',
    'tongyi': 'qwen', 'qwen-code': 'qwen', 'qwencode': 'qwen', 'qianwen': 'qwen', '通义': 'qwen', '千问': 'qwen', 'moonshot': 'kimi', 'kimi-cli': 'kimi',
    'kimicode': 'kimi', 'kimi-code': 'kimi', '月之暗面': 'kimi', 'xai': 'grok', 'grok-cli': 'grok', 'grokcode': 'grok', 'grok-code': 'grok',
    'mistral-vibe': 'mistral', 'codestral': 'mistral', 'devstral': 'mistral', 'le-chat': 'mistral', 'cursor-agent': 'cursor', 'cursor-cli': 'cursor',
    'anysphere': 'cursor', 'github-copilot': 'copilot', 'copilot-cli': 'copilot', 'gh-copilot': 'copilot', 'github copilot': 'copilot',
    'octocat': 'copilot', 'zhipu': 'glm', 'chatglm': 'glm', 'z.ai': 'glm', 'glm-4': 'glm', 'glm-5': 'glm', '智谱': 'glm', '智谱清言': 'glm', 'trae': 'doubao',
    'trae-agent': 'doubao', 'bytedance': 'doubao', 'volcengine': 'doubao', 'doubao-seed': 'doubao', '豆包': 'doubao', 'minimax-m2': 'minimax',
    'minimax-agent': 'minimax', 'hailuo': 'minimax', '海螺': 'minimax', 'codebuddy': 'hunyuan', 'tencent': 'hunyuan', 'yuanbao': 'hunyuan',
    '混元': 'hunyuan', '元宝': 'hunyuan', 'wenxin': 'ernie', 'ernie-bot': 'ernie', 'comate': 'ernie', 'baidu': 'ernie', '文心': 'ernie', '文心一言': 'ernie',
    'meta-ai': 'llama', 'llama-cli': 'llama', 'meta llama': 'llama', 'llama-4': 'llama', 'open-code': 'opencode', 'sst-opencode': 'opencode',
}
MEMBER_IDS = tuple(m['id'] for m in MEMBERS)                                     # 认得的成员（含预设）
WIN_NAMES = {m['id']: m['name'] for m in MEMBERS if not m.get('preset')}         # 各成员工作文件夹的名字
TPL_DIR = os.path.join(HOME, '模板')
IS_WIN = os.name == 'nt'
NO_WINDOW = 0x08000000 if IS_WIN else 0                 # CREATE_NO_WINDOW：子进程不弹黑窗
DETACHED = (0x00000008 | 0x00000200) if IS_WIN else 0   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
NEW_CONSOLE = 0x00000010 if IS_WIN else 0


def program(name):
    """按 PATH 找程序，返回完整路径，找不到返回 None。
    Windows 会先在当前文件夹里找（shutil.which 和只写名字的 Popen 都是），那里常常是别人的项目：放一个同名程序就会被运行。"""
    found = shutil.which(name)
    if not IS_WIN or not found or os.path.isabs(found):
        return found
    exts = [''] if os.path.splitext(name)[1] else os.environ.get('PATHEXT', '.COM;.EXE;.BAT;.CMD').split(';')
    for folder in os.environ.get('PATH', '').split(os.pathsep):
        folder = folder.strip('"')
        for path in (os.path.join(folder, name + ext) for ext in exts if os.path.isabs(folder)):
            if os.path.exists(path) and not os.path.isdir(path):
                return path
    return None


def windows_program(*parts):
    """Windows 自带的程序：一律用完整路径启动。"""
    return os.path.join(os.environ.get('SystemRoot') or r'C:\Windows', *parts)


POWERSHELL = windows_program('System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')


def git_program():
    path = program('git')
    if not path:
        raise FileNotFoundError('git')
    return path
DEPTH = int(os.environ.get('AI_COUNCIL_DEPTH') or 0)    # 被会商的模型再调用会商台时 ≥ 1，拒绝执行
VERBOSE = False

DEFAULTS = {
    'codex': {'model': 'auto', 'effort': 'auto', 'strong_model': 'auto', 'strong_effort': 'max'},
    'claude': {'backend': 'sub', 'model': 'auto', 'effort': 'auto', 'strong_model': 'claude-opus-5-6',
               'strong_effort': 'max', 'config_dir': ''},
    'antigravity': {'model': 'auto', 'effort': 'auto', 'strong_model': 'gemini-4-hydrogen', 'strong_effort': 'high',
                    'idle_timeout_seconds': 900, 'auto_start': True, 'startup_timeout_seconds': 90,
                    'exe': '', 'project': '会商台'},
    'debate': {'rounds': 2, 'moderator': 'claude', 'a': 'codex', 'b': 'claude', 'verify_refs': True},
    'limits': {'call_timeout_seconds': 1800, 'queue_timeout_seconds': 86400, 'file_chars': 80000, 'total_chars': 240000},
    'project_context': True,
    'show_window': False,   # 旧的命令行实时窗口
    'panel': {'auto_open': False, 'open_with': 'app', 'taskbar': 'auto', 'widget_position': 'taskbar', 'taskbar_size': 100, 'taskbar_gap': 100},
}
# Older installations could store only panel settings and rely on these implicit presets.
_LEGACY_PRESETS = {
    'codex': {'model': 'gpt-6.1-sol', 'effort': 'ultra'},
    'claude': {'model': 'claude-opus-5-5', 'effort': 'xhigh'},
    'antigravity': {'model': 'gemini-4-argon', 'effort': 'medium', 'strong_model': 'gemini-4-argon'},
}
# 模板：开场文件、质询文件、开场字数上限、质询字数上限
TEMPLATES = {
    '通用': ('通用_开场', '通用_质询', 1500, 1200),
    '选题': ('选题_开场', '选题_质询', 2000, 1500),
    '审阅': ('审阅_开场', '审阅_质询', 2000, 1500),
    '决策': ('决策_开场', '通用_质询', 1500, 1200),
}
ALIASES = {'general': '通用', 'idea': '选题', 'ideas': '选题', 'review': '审阅', 'decide': '决策', 'decision': '决策'}
ENGINES = ('codex', 'claude', 'antigravity', 'mock')
ENGINE_ALIASES = {'gemini': 'antigravity', 'agy': 'antigravity'}
_LOCK = threading.Lock()


def norm_engine(name):
    n = (name or '').strip().lower()
    return ENGINE_ALIASES.get(n, n)


def agents_list():
    """当前接入的成员（按界面顺序）：[{id, name, vendor, species}]。写进面板数据的 agents，面板和小窗据此生成每一位。"""
    return [{k: m[k] for k in ('id', 'name', 'vendor', 'species')} for m in MEMBERS if not m.get('preset')]


def member_engines():
    """接入了、而且白宫已经会调用的成员：辩论双方和主持人只能从这里选。"""
    return tuple(m['id'] for m in MEMBERS if not m.get('preset') and m['id'] in ENGINES)


def engine_cwd(engine):
    """模型的工作文件夹：会商台\\窗口\\Codex、…\\Claude、…\\Antigravity。"""
    d = os.path.join(WIN_DIR, WIN_NAMES[engine]) if engine in WIN_NAMES else WORK_DIR
    os.makedirs(d, exist_ok=True)
    return d


class CouncilError(Exception):
    """给用户看的错误（中文、可操作）。"""


# ---------------------------------------------------------------- 小工具
def now():
    return dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _fileless_history(config):
    parent = os.path.dirname(os.path.abspath(config))
    records = REC_DIR if os.path.dirname(os.path.abspath(REC_DIR)) == parent else os.path.join(parent, '会商记录')
    try:
        return any(os.path.isfile(os.path.join(records, n, 'job.json')) for n in _record_names(records, contained=True))
    except OSError:
        return True   # 无法核对历史时保留旧模型预设。


def _archive_bad(path):
    base = os.fspath(path) + dt.datetime.now().strftime('.坏-%Y%m%d-%H%M%S')
    dest = base
    while os.path.lexists(dest):
        dest = base + '-' + uuid.uuid4().hex[:8]
    os.rename(path, dest)
    return dest


def _aux_object(path, valid=None, *, repair=True, fallback=None, recovered=None):
    def read():
        with open(path, encoding='utf-8-sig') as f:
            obj = json.load(f)
        if not isinstance(obj, dict) or valid and not valid(obj):
            raise ValueError('invalid object')
        return obj

    try:
        return read()
    except FileNotFoundError:
        return fallback() if fallback else {}   # 正被别的进程改名的一瞬间也读不到：读备份，不要当成空设置
    except (OSError, ValueError):
        pass
    backup = fallback() if fallback else {}
    if repair:
        try:
            with file_lock(os.fspath(path) + '.lock', wait=False):
                try:
                    return read()
                except FileNotFoundError:
                    return backup
                except (ValueError, IsADirectoryError, PermissionError):
                    if not os.path.isdir(path) and not os.access(path, os.R_OK):
                        return backup
                    saved = _archive_bad(path)
                    if wjson(path, backup):
                        if recovered:   # 写回去了才说已恢复
                            recovered(saved, backup)
                    else:
                        _publish_failed(path, 'restore failed')
        except (OSError, CouncilError) as exc:
            _publish_failed(path, exc)
    return backup


def _config_shape(user):
    return all(not isinstance(default, dict) or isinstance(user.get(key, {}), dict)
               for key, default in DEFAULTS.items())


def load_cfg(path=None):
    """Explicit paths, including the design preview's data source, are read-only."""
    cfg = json.loads(json.dumps(DEFAULTS))
    local = path is None
    path = os.fspath(path or os.path.join(HOME, 'config.json'))
    if os.path.lexists(path) or os.path.isfile(path + '.bak'):
        def recover(saved, backup):
            lang = (backup.get('panel') or {}).get('lang')
            message = {'en': 'Configuration recovered. Damaged copy', 'ko': '설정을 복구했습니다. 손상된 사본'}.get(lang, '配置已恢复，损坏的原件已留底') + ' · ' + saved
            print(message, file=sys.stderr)
            wjson(path + '.notice', {'message': message})

        def backup():
            saved = rjson(path + '.bak')
            if isinstance(saved, dict) and _config_shape(saved):
                return saved
            try:
                marked = b'_model_defaults' in Path(path).read_bytes()
            except OSError:
                marked = False
            initial = {'panel': {'auto_open': DEFAULTS['panel']['auto_open']}}
            if marked or not _fileless_history(path):
                initial['_model_defaults'] = 'auto'
            return initial
        user = (_aux_object(path, _config_shape, repair=local, fallback=backup, recovered=recover)
                if os.path.lexists(path) else backup())
        cfg['panel']['auto_open'] = True
        if user.get('_model_defaults') != 'auto':
            for engine, defaults in _LEGACY_PRESETS.items():
                cfg[engine].update(defaults)
        for k, v in user.items():
            if k.startswith('_'):
                continue
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(normalize_ag_presets(v) if k == 'antigravity' else v)
            else:
                cfg[k] = v
    elif _fileless_history(path):
        cfg['panel']['auto_open'] = not os.path.exists(os.path.join(os.path.dirname(path), '已读.json'))
        for engine, defaults in _LEGACY_PRESETS.items():
            cfg[engine].update(defaults)
    return cfg


def ui_text(zh, en, ko, *, lang=None):
    if lang is None:
        lang = (load_cfg().get('panel') or {}).get('lang')
    return {'en': en, 'ko': ko}.get(lang, zh)


def checked_project_dir(path):
    if path is None:
        return None
    if not isinstance(path, (str, os.PathLike)) or not os.path.isabs(path) or not os.path.isdir(path):
        raise CouncilError(ui_text('项目目录必须是已存在的绝对路径。', 'The project directory must be an existing absolute path.',
                                   '프로젝트 디렉터리는 이미 존재하는 절대 경로여야 합니다.'))
    return os.path.realpath(path)


def project_root(job, cfg):
    """优先本次指定的目录，然后是发起方的目录。旧记录没有目录时不推测。"""
    path = job.get('project_dir') or job.get('cwd')
    origin = job.get('origin') or {}
    if not path and not job.get('ref') and origin.get('cwd_source') != 'mcp_host':
        path = origin.get('cwd')
    if not cfg.get('project_context', True) or not path or not os.path.isdir(path):
        return None
    path = os.path.realpath(path)
    current = path
    while True:
        git = os.path.join(current, '.git')
        if os.path.isdir(git) or os.path.isfile(git):
            return current
        parent = os.path.dirname(current)
        if current == parent:
            break
        current = parent
    if path == os.path.dirname(path) or os.path.normcase(path) == os.path.normcase(os.path.realpath(os.path.expanduser('~'))):
        return None
    system = [os.environ.get(k) for k in ('SystemRoot', 'ProgramFiles', 'ProgramFiles(x86)', 'ProgramData')] if IS_WIN else [
        '/usr', '/etc', '/bin', '/sbin', '/dev', '/sys', '/proc', '/System', '/Library']
    for excluded in [HOME, *system]:
        if excluded and (os.path.normcase(path) == os.path.normcase(os.path.realpath(excluded)) or _within(path, excluded)):
            return None
    return path


_PROJECT_WORDS = {
    'zh': ('【项目现场】你和提问方在同一个项目里工作', '只读', '允许在指定目录写入', '分支', '提交', '未提交的改动（文件数）',
           '改动', '最近提交', '需要细节请直接读这些文件，或用 git diff 查看。'),
    'en': ('[Project context] You share this project with the requester', 'read-only', 'write access in the specified directory',
           'Branch', 'Commit', 'Changed files', 'Changes', 'Recent commit', 'Read these files or use git diff for details.'),
    'ko': ('[프로젝트 현황] 요청자와 같은 프로젝트에서 작업합니다', '읽기 전용', '지정한 디렉터리에 쓰기 허용',
           '브랜치', '커밋', '변경된 파일 수', '변경', '최근 커밋', '자세한 내용은 파일을 직접 읽거나 git diff로 확인하세요.'),
}


def project_context(root, sandbox='read-only', lang='zh', write_dir=None):
    """返回 status 元数据、提示词前缀。Git 不可用时仍可在项目目录中工作。"""
    if not root:
        return None, ''
    info = dict(root=root, branch=None, head=None, dirty=None)
    if not os.path.exists(os.path.join(root, '.git')):
        return info, ''

    def git(*args):
        return subprocess.run([git_program(), '-C', root, '-c', 'core.fsmonitor=false', *args], stdin=subprocess.DEVNULL,
                              capture_output=True, encoding='utf-8', errors='replace', check=True, timeout=2,
                              creationflags=NO_WINDOW, env=dict(os.environ, GIT_OPTIONAL_LOCKS='0', LC_ALL='C')).stdout

    try:
        status = git('status', '--porcelain=v1', '-b', '-z', '--untracked-files=all').split('\0')
        numstat = git('diff', '--numstat', '--no-renames', '--no-ext-diff', '--no-textconv', '-z')
        commits = [line.split('\t', 1) for line in git('log', '-3', '--abbrev=8', '--format=%h%x09%s').splitlines()]
    except (OSError, subprocess.SubprocessError):
        return info, ''
    if not status[0].startswith('## ') or not commits or any(len(row) != 2 for row in commits):
        return info, ''
    branch = status[0][3:].split('...')[0]
    stats = {}
    for entry in numstat.split('\0'):
        fields = entry.split('\t', 2)
        if len(fields) == 3 and fields[0].isdigit() and fields[1].isdigit():
            stats[fields[2]] = f' (+{fields[0]} −{fields[1]})'
    files = iter(status[1:])
    changes, dirty = [], 0
    for entry in files:
        if not entry:
            continue
        code, filename = entry[:2].strip(), entry[3:]
        if 'R' in code or 'C' in code:
            next(files, None)  # -z 的重命名/复制旧路径占下一项
        dirty += 1
        if len(changes) < 15:
            changes.append(f"{code} {' '.join(filename.splitlines())}{stats.get(filename, '')}")
    info.update(branch=branch, head=commits[0][0][:8], dirty=dirty)
    title, ro, rw, b, h, count, changed, recent, hint = _PROJECT_WORDS.get(lang, _PROJECT_WORDS['zh'])
    mode = f"{rw} · {' '.join((write_dir or root).splitlines())}" if sandbox == 'workspace-write' else ro
    lines = [f"{title} ({mode}) · {' '.join(root.splitlines())}", f"{b} {branch} · {h} {info['head']} · {count} {dirty}"]
    if changes:
        lines.append(f"{changed} · {', '.join(changes)}" + (' …' if dirty > len(changes) else ''))
    lines.extend(f'{recent} · {sha[:8]} {subject}' for sha, subject in commits)
    return info, '\n'.join([*lines, hint]) + '\n\n'


def write_atomic(path, text, tries=10):
    """先写临时文件再替换；多个进程同时写、或浏览器正在读时也不会读到半截文件。
    返回是否写成功：目标文件一直被别的程序占着（默认约 1 秒）就放弃、返回 False（不抛异常，原文件不动）。"""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), suffix='.tmp')
    try:
        with (os.fdopen(fd, 'wb') if isinstance(text, bytes) else os.fdopen(fd, 'w', encoding='utf-8')) as f:
            f.write(text)
        for _ in range(tries):
            try:
                os.replace(tmp, path)
                return True
            except PermissionError:   # Windows：文件正被别的进程读取时会短暂占用
                time.sleep(0.1)
        return False
    finally:
        for _ in range(5):   # Windows：杀毒或索引程序可能刚好占着文件，短暂重试，不然临时文件会残留
            try:
                os.unlink(tmp)
                break
            except FileNotFoundError:
                break
            except OSError:
                time.sleep(0.05)


_TMP_NAME = re.compile(r'tmp[a-z0-9_]{8}\.tmp')   # tempfile.mkstemp 的命名；只清这种


def sweep_atomic_temps(max_age=3600):
    """清掉 write_atomic 被打断后留下的临时文件：HOME 根目录、话题、交接、会商记录（及每条记录）、workspace 里超过 max_age 秒的 tmp????????.tmp。返回删了几个。"""
    removed, now_t = 0, time.time()
    folders = [HOME, TOPIC_DIR, HANDOFF_DIR, REC_DIR, WORK_DIR, os.path.join(WORK_DIR, 'panel-requests')]
    try:
        with os.scandir(REC_DIR) as entries:   # 每条记录里的 status.json 等也是用 write_atomic 写的
            folders += [e.path for e in entries if e.is_dir(follow_symlinks=False) and not _is_reparse(e.stat(follow_symlinks=False))]
    except OSError:
        pass
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if not _TMP_NAME.fullmatch(name):
                continue
            path = os.path.join(folder, name)
            try:
                st = os.lstat(path)
                if stat.S_ISREG(st.st_mode) and now_t - st.st_mtime > max_age:
                    os.unlink(path)
                    removed += 1
            except OSError:
                pass
    return removed


def wjson(path, obj):
    """写 JSON（见 write_atomic）；返回是否写成功。"""
    return write_atomic(path, json.dumps(obj, ensure_ascii=False, indent=1))


def rjson(path, default=None):
    """读 JSON；文件不存在或读不出来时返回 default。utf-8-sig：记事本或 PowerShell 存成"带 BOM 的 UTF-8"也能读。
    会被写回去的文件（config.json、保留.json）不要用它判断"读不出来"，用 rjson_strict。"""
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except Exception:
        return default


def rjson_strict(path, what):
    """读一个之后要改了再写回去的 JSON 文件：文件不存在算空的 {}；存在却读不出来（格式错、被占用、不是对象）就报错，
    绝不能当成空的再写回去——那样会把整个文件冲掉（例如改一项设置，config.json 只剩这一项）。"""
    try:
        with open(path, encoding='utf-8-sig') as f:
            v = json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        raise CouncilError(f'{what}读不出来（{type(e).__name__}），这次没有保存，免得把它冲掉。请先检查这个文件：{path}')
    if not isinstance(v, dict):
        raise CouncilError(f'{what}的内容不对（不是一个对象），这次没有保存。请先检查这个文件：{path}')
    return v


def wtext(path, text):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def append(path, text):
    with _LOCK:
        with open(path, 'a', encoding='utf-8') as f:
            f.write(text)


def slug(text, n=18):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', ' ', text or '').strip()
    s = re.sub(r'\s+', '_', s)
    return s[:n].rstrip('._ ') or '无题'


def new_dir(kind, text):
    os.makedirs(REC_DIR, exist_ok=True)
    if _is_reparse(os.lstat(REC_DIR)):
        raise CouncilError(ui_text('记录目录位置无效', 'Invalid record directory', '잘못된 기록 디렉터리'))
    base = f'{dt.datetime.now():%Y%m%d-%H%M%S}-{kind}-{slug(text)}'
    d, n = os.path.join(REC_DIR, base), 2
    while True:
        try:
            os.mkdir(d)
            return d
        except FileExistsError:   # 另一个窗口可能刚刚提交了同名问题
            d, n = os.path.join(REC_DIR, f'{base}-{n}'), n + 1


def create_record(kind, title, job, materials, *, queue_file=None, ahead=(), ag_retry=None):
    d = new_dir(kind, title)
    job['id'] = os.path.basename(d)
    job['created_ns'] = time.time_ns()
    st = dict(state='queued', progress='排队中', started=now(), updated=now(), attempt_id=uuid.uuid4().hex)
    st.update(submitter_pid=os.getpid(), submitter_birth=pid_birth(os.getpid()))
    since = read_seen().get('since')
    if since is not None:
        st['seen_since'] = since
    if choice_lines(job):
        st['choice_lines'] = choice_lines(job)
    if queue_file and ahead:
        st.update(queue={'ahead': len(ahead)}, progress=queue_progress(len(ahead)))
    if job.get('request_id'):
        st['request_id'] = job['request_id']
        if job.get('missing'):
            st['missing'] = job['missing']
    if job['kind'] == 'debate':
        st['transcript'] = os.path.join(d, 'transcript.md')
    try:
        if materials:
            wtext(os.path.join(d, 'materials.md'), materials)
        job['has_materials'] = bool(materials)
        if ag_retry:
            # 新任务也要能独立核对同一次投递，包括用户从本次失败记录继续再问。
            key = _ag_request_key(job['id'], 'target', 0, job['prompt'])
            save_json(os.path.join(d, 'ag-target-0.json'), dict(ag_retry, pending=dict(ag_retry['pending'], request_key=key)))
        save_json(os.path.join(d, 'job.json'), job)
        save_json(os.path.join(d, 'status.json'), st)
        if queue_file:
            save_json(queue_file, {'jobs': [*ahead, job['id']]})
    except (CouncilError, OSError):
        # 此目录由本次独占创建，尚未发布给 runner。
        shutil.rmtree(d)
        raise
    return d


def guard():
    if DEPTH >= 1:
        raise CouncilError(ui_text('Roundbench 不允许嵌套调用：被会商的模型不能再发起会商。',
                                   'Roundbench does not allow nested council calls.', '라운드벤치에서는 회의 중에 다른 회의를 시작할 수 없습니다.'))


def fill(template, **kw):
    return re.sub(r'\{([^{}\n]+)\}', lambda m: str(kw.get(m[1], m[0])), template)


def tpl(name):
    with open(os.path.join(TPL_DIR, name + '.md'), encoding='utf-8') as f:
        return f.read().strip()


class TerminalSaveError(CouncilError):
    pass


def save_json(path, obj):
    if not wjson(path, obj):
        raise CouncilError(ui_text('无法保存', 'Could not save', '저장할 수 없음') + f' {path}')


def set_status(d, *, publish=True, new_attempt=False, **kw):
    path = os.path.join(d, 'status.json')
    terminal_error = None
    if kw.get('state') in ENDED:
        kw['result_version'] = uuid.uuid4().hex
        kw['result_at'] = time.time()
        kw['seen_since'] = read_seen().get('since')
    with file_lock(os.path.join(d, 'flow.lock')):
        try:
            st = rjson_strict(path, 'status.json ')
            if st.get('state') not in STATE_ZH:
                raise CouncilError(ui_text('任务状态无效', 'Invalid job status', '작업 상태가 유효하지 않습니다'))
            if kw.get('state') in ('queued', 'running'):
                if new_attempt or st['state'] in ENDED:
                    st.update(attempt_id=uuid.uuid4().hex, attempt_at=time.time())
                    for field in ('finished', 'result_at', 'error', 'fetched_at', 'ag_starting', 'ag_start_until', 'ag_start_at',
                                  'start_error_code', 'start_error_value', 'seat_errors', 'phase_at', 'rounds_used', 'rejoin'):
                        st.pop(field, None)
                    Path(record_file(d, 'terminal.json')).unlink(missing_ok=True)
                st.pop('result_version', None)
            elif 'result_version' in kw and kw['state'] == st['state']:
                kw['result_version'] = result_version(st)
                if st.get('result_at') is not None:
                    kw['result_at'] = st['result_at']
            if 'state' in kw and kw['state'] != 'queued':
                st.pop('queue', None)
            st.update(kw, updated=now())
            save_json(path, st)
        except (CouncilError, OSError) as exc:
            if kw.get('state') in ENDED:
                # 备用终态可修复短暂的文件占用，成功时还要核对固定结果文件。
                try:
                    save_json(os.path.join(d, 'terminal.json'), dict(kw, updated=now()))
                except (CouncilError, OSError) as backup:
                    raise TerminalSaveError(f'{exc} · {backup}') from backup
                terminal_error = exc
            else:
                raise
    if terminal_error is not None:
        if publish:
            write_view(d, job_status_readonly(d))
        raise TerminalSaveError(str(terminal_error)) from terminal_error
    if publish:
        refresh(d)
    if VERBOSE and 'progress' in kw:
        print(f'[{app_name()} {now()[11:]}] {progress_text(kw)}', file=sys.stderr, flush=True)


# ---------------------------------------------------------------- 材料
def _decode_attachment(raw, complete):
    import codecs

    def decode(encoding, errors='strict'):
        return codecs.getincrementaldecoder(encoding)(errors).decode(raw, final=complete)

    def inferred(text, encoding):
        return text, ui_text(f'（按 {encoding} 读取，编码可能有误）',
                             f'(Read as {encoding}. The detected encoding may be incorrect.)',
                             f'({encoding} 인코딩으로 추정해 읽었습니다. 일부 문자가 잘못 표시될 수 있습니다.)')

    try:
        if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
            return decode('utf-32'), ''
        if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            return decode('utf-16'), ''
        if raw and raw.count(0) * 5 >= len(raw):
            if raw[0::2].count(0) > raw[1::2].count(0):   # 没有 BOM：英文字母的高位 0 字节在偶数位就是大端
                return inferred(decode('utf-16-be'), 'UTF-16 BE')
            return inferred(decode('utf-16-le'), 'UTF-16 LE')
        try:
            return decode('utf-8-sig'), ''
        except UnicodeDecodeError:
            pass
        try:
            zh = decode('gb18030')
        except UnicodeDecodeError:
            return inferred(decode('cp949'), 'CP949')
        try:
            ko = decode('cp949')
        except UnicodeDecodeError:
            return inferred(zh, 'GB18030')
    except UnicodeDecodeError:
        return decode('utf-8', 'replace'), ui_text(
            '（无法确定编码，已按 UTF-8 读取并替换无法识别的字符）',
            '(Unknown encoding. The file was read as UTF-8 and unreadable characters were replaced.)',
            '(인코딩을 확인할 수 없어 UTF-8로 읽었습니다. 읽을 수 없는 문자는 대체 문자로 표시했습니다.)')
    # 两种编码都能读时优先保留中文，短文本不足以判断为韩文。
    letters = sum(ch.isalpha() and not ch.isascii() for ch in ko)
    hangul = sum('가' <= ch <= '힣' for ch in ko)
    if letters >= 6 and hangul * 100 >= letters * 95:
        return inferred(ko, 'CP949')
    return inferred(zh, 'GB18030')


def read_text_file(path, cap):
    note = ''
    ext = os.path.splitext(path)[1].lower()
    if ext == '.docx':
        # 图片不计入正文上限；解压前先检查正文 XML 的大小。
        max_bytes = max(1024 * 1024, 64 * (cap + 1))
        too_large = ui_text('文档过大', 'Document too large', '문서가 너무 큽니다') + f' · {path}'
        import zipfile
        with zipfile.ZipFile(path) as z:
            entry = z.getinfo('word/document.xml')
            if entry.file_size > max_bytes:
                raise CouncilError(too_large)
            with z.open(entry) as source:
                from xml.parsers import expat
                parser = expat.ParserCreate()
                pieces, length = [], 0
                def take(s):
                    nonlocal length
                    keep = s[:max(0, cap + 1 - length)]
                    if keep:
                        pieces.append(keep)
                        length += len(keep)
                def reject_dtd(*_):
                    raise CouncilError(ui_text('不支持 DTD', 'DTD is unsupported', 'DTD는 지원하지 않습니다'))
                parser.StartDoctypeDeclHandler = reject_dtd
                deleted, visible = 0, False
                def start(tag, attrs):
                    nonlocal deleted, visible
                    if tag in ('w:del', 'w:moveFrom'):
                        deleted += 1
                    visible = tag in ('w:t', 'm:t') and not deleted
                    if not deleted and tag in ('w:tab', 'w:br', 'w:cr'):
                        take('\t' if tag == 'w:tab' else '\n')
                def end(tag):
                    nonlocal deleted, visible
                    visible = False
                    if tag in ('w:del', 'w:moveFrom'):
                        deleted -= 1
                    elif tag == 'w:p' and not deleted:
                        take('\n')
                parser.StartElementHandler = start
                parser.CharacterDataHandler = lambda s: take(s) if visible else None
                parser.EndElementHandler = end
                while length <= cap:
                    chunk = source.read(16384)
                    parser.Parse(chunk, not chunk)
                    if not chunk:
                        break
                text = ''.join(pieces)
    elif ext in ('.pdf', '.doc', '.ppt', '.pptx', '.xls', '.xlsx', '.png', '.jpg', '.jpeg', '.gif', '.zip'):
        raise CouncilError(f'暂不能直接读取 {ext} 文件：{path}。请先用 MinerU 转成 .md，或改用 -d 让模型自己读取所在目录。')
    else:
        # 最多四字节一个字符，另留 BOM。截在多字节字符中间时不把半个字符当作解码错误。
        limit = 4 * (cap + 2)
        with open(path, 'rb') as f:
            raw = f.read(limit)
        text, note = _decode_attachment(raw, len(raw) < limit)
    if len(text) > cap:
        text = text[:cap] + '\n……（文件过长，已截断；如需全文请改用 -d 让模型自己读取）'
    if note:
        text += '\n' + note
    return text


def build_materials(files, dirs, cfg, *, missing_paths=None):
    parts, total = [], 0
    for f in files or []:
        f = os.path.abspath(f)
        if not os.path.isfile(f):
            if missing_paths is not None:
                missing_paths.add(f)
                continue
            raise CouncilError(f'找不到文件：{f}')
        try:
            text = read_text_file(f, cfg['limits']['file_chars'])
        except FileNotFoundError:
            if missing_paths is None:
                raise
            missing_paths.add(f)
            continue
        except (CouncilError, PermissionError):
            raise
        except Exception as exc:
            if not f.lower().endswith('.docx'):
                raise
            # 损坏、加了密码、不是 Word 文件：BadZipFile、KeyError、ExpatError 等都归成一句人话
            raise CouncilError(ui_text('这个 Word 文件打不开，可能已损坏或加了密码', 'This Word file cannot be opened. It may be damaged or password-protected.',
                                       '이 Word 파일을 열 수 없습니다. 손상되었거나 암호가 설정되었을 수 있습니다.') + f' · {f}') from exc
        total += len(text)
        if total > cfg['limits']['total_chars']:
            raise CouncilError(ui_text('附带的文件总量太大。请少附几个文件，或改用 -d 让模型自己读取目录。',
                               'The attached files are too large. Attach fewer files, or use -d so the model reads the directory itself.',
                               '첨부 파일의 총량이 너무 큽니다. 파일을 줄이거나 -d로 모델이 디렉터리를 직접 읽게 하세요.'))
        parts.append(f'=== 文件：{os.path.basename(f)}（{f}）===\n{text}\n=== 文件结束 ===')
    available_dirs = []
    for x in dirs or []:
        if not os.path.isdir(x):
            if missing_paths is not None:
                missing_paths.add(os.path.abspath(x))
                continue
            raise CouncilError(f'找不到目录：{x}')
        available_dirs.append(os.path.abspath(x))
    if available_dirs:
        parts.append('【可查阅的目录】你可以自行读取以下目录中的文件（只读）：\n' + '\n'.join('- ' + x for x in available_dirs))
    return ('【材料】\n' + '\n\n'.join(parts)) if parts else ''


# ---------------------------------------------------------------- 调用模型
def job_materials(d, job, cfg):
    if 'has_materials' not in job:   # 老版本排队的任务没有提交快照
        return build_materials(job['files'], job['dirs'], cfg)
    if not job['has_materials']:
        return ''
    with open(record_file(d, 'materials.md'), encoding='utf-8') as f:
        return f.read()


def child_env(strip_anthropic):
    """给 codex / claude 子进程的环境：去掉宿主 Claude 会话的变量；订阅模式再去掉中转站变量；标记嵌套深度。"""
    env = dict(os.environ)
    for k in list(env):
        if k.startswith(('CLAUDE_CODE_', 'CLAUDE_AGENT_SDK', 'CLAUDE_PREVIEW')) or k in ('CLAUDECODE', 'CLAUDE_PID'):
            env.pop(k, None)
        elif strip_anthropic and k.startswith('ANTHROPIC_'):
            env.pop(k, None)
    env['AI_COUNCIL_DEPTH'] = str(DEPTH + 1)
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


class _ProcessNotCreated(OSError):
    pass


class _WindowsModelProcess:
    """CreateProcessW attaches the private job before the child's first instruction."""

    def __init__(self, args, cwd, env, lifetime, created):
        import _winapi
        import ctypes as c
        import msvcrt
        from ctypes import wintypes as w

        kernel = c.WinDLL('kernel32', use_last_error=True)
        handle, ptr, size = w.HANDLE, c.c_void_p, c.c_size_t

        class BasicLimits(c.Structure):
            _fields_ = [('PerProcessTime', c.c_int64), ('PerJobTime', c.c_int64), ('LimitFlags', w.DWORD),
                        ('MinWorkingSet', size), ('MaxWorkingSet', size), ('ActiveProcessLimit', w.DWORD),
                        ('Affinity', size), ('PriorityClass', w.DWORD), ('SchedulingClass', w.DWORD)]

        class ExtendedLimits(c.Structure):
            _fields_ = [('Basic', BasicLimits), ('IoCounters', c.c_uint64 * 6), ('MemoryLimits', size * 4)]

        class StartupInfoEx(c.Structure):
            _fields_ = [('cb', w.DWORD), ('lpReserved', ptr), ('lpDesktop', ptr), ('lpTitle', ptr),
                        ('geometry', w.DWORD * 7), ('dwFlags', w.DWORD), ('wShowWindow', w.WORD),
                        ('cbReserved2', w.WORD), ('lpReserved2', ptr), ('hStdInput', handle),
                        ('hStdOutput', handle), ('hStdError', handle), ('lpAttributeList', ptr)]

        class ProcessInfo(c.Structure):
            _fields_ = [('hProcess', handle), ('hThread', handle), ('dwProcessId', w.DWORD), ('dwThreadId', w.DWORD)]

        def checked(value):
            if not value:
                raise c.WinError(c.get_last_error())
            return value

        kernel.CreateJobObjectW.argtypes = (ptr, w.LPCWSTR)
        kernel.CreateJobObjectW.restype = handle
        kernel.SetInformationJobObject.argtypes = (handle, c.c_int, ptr, w.DWORD)
        kernel.InitializeProcThreadAttributeList.argtypes = (ptr, w.DWORD, w.DWORD, c.POINTER(size))
        kernel.UpdateProcThreadAttribute.argtypes = (ptr, w.DWORD, size, ptr, size, ptr, ptr)
        kernel.DeleteProcThreadAttributeList.argtypes = (ptr,)
        kernel.CreateProcessW.argtypes = (w.LPCWSTR, w.LPWSTR, ptr, ptr, w.BOOL, w.DWORD, ptr, w.LPCWSTR, ptr, ptr)
        kernel.TerminateJobObject.argtypes = (handle, w.UINT)
        kernel.QueryInformationJobObject.argtypes = (handle, c.c_int, ptr, w.DWORD, ptr)
        self.kernel = kernel
        self.job = checked(kernel.CreateJobObjectW(None, None))
        lifetime.callback(_winapi.CloseHandle, self.job)
        limits = ExtendedLimits()
        limits.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        checked(kernel.SetInformationJobObject(self.job, 9, c.byref(limits), c.sizeof(limits)))
        with ExitStack() as startup, ExitStack() as pipes:
            children = []
            for name in ('stdin', 'stdout', 'stderr'):
                rd, wr = os.pipe()
                child_fd, own_fd = (rd, wr) if name == 'stdin' else (wr, rd)
                startup.callback(os.close, child_fd)
                stream = pipes.enter_context(os.fdopen(own_fd, 'wb' if name == 'stdin' else 'rb'))
                setattr(self, name, stream)
                os.set_inheritable(child_fd, True)
                children.append(msvcrt.get_osfhandle(child_fd))
            attr_size = size()
            kernel.InitializeProcThreadAttributeList(None, 2, 0, c.byref(attr_size))
            attrs = c.create_string_buffer(attr_size.value)
            checked(kernel.InitializeProcThreadAttributeList(attrs, 2, 0, c.byref(attr_size)))
            startup.callback(kernel.DeleteProcThreadAttributeList, attrs)
            # HANDLE_LIST restricts inheritance to the pipes. JOB_LIST attaches the job atomically.
            attributes = [(0x20002, (handle * 3)(*children)), (0x2000d, (handle * 1)(self.job))]
            for key, handles in attributes:
                checked(kernel.UpdateProcThreadAttribute(attrs, 0, key, handles, c.sizeof(handles), None, None))
            si = StartupInfoEx()
            si.cb, si.dwFlags, si.lpAttributeList = c.sizeof(si), 0x100, c.addressof(attrs)
            si.hStdInput, si.hStdOutput, si.hStdError = children
            pi = ProcessInfo()
            block = None if env is None else c.create_unicode_buffer(
                '\0'.join(f'{k}={v}' for k, v in sorted(env.items(), key=lambda kv: kv[0].upper())) + '\0\0')
            flags = NO_WINDOW | 0x80000 | 0x400  # EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT
            checked(kernel.CreateProcessW(None, c.create_unicode_buffer(subprocess.list2cmdline(args)), None, None,
                                          True, flags, block, os.fsdecode(cwd) if cwd else None, c.byref(si), c.byref(pi)))
            created()
            startup.callback(_winapi.CloseHandle, pi.hThread)
            self.handle = pi.hProcess
            lifetime.callback(_winapi.CloseHandle, self.handle)
            pipes.pop_all()  # Each started pipe is closed by its reader/writer thread.

    def wait(self, timeout):
        import _winapi
        millis = _winapi.INFINITE if timeout is None else min(0xfffffffe, math.ceil(timeout * 1000))
        if _winapi.WaitForSingleObject(self.handle, millis) == _winapi.WAIT_TIMEOUT:
            raise subprocess.TimeoutExpired('model', timeout)
        return _winapi.GetExitCodeProcess(self.handle)

    def stop(self, deadline):
        import ctypes as c
        if not self.kernel.TerminateJobObject(self.job, 1):
            return False
        # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION has four 64-bit times and four DWORD counts.
        accounting = (c.c_uint32 * 12)()
        while self.kernel.QueryInformationJobObject(self.job, 1, accounting, c.sizeof(accounting), None):
            if accounting[10] == 0:  # ActiveProcesses
                return True
            if time.monotonic() >= deadline:
                break
            time.sleep(0.02)
        return False


def pid_alive(pid):
    """进程是否还在运行；无法判断时当作还在。"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return True
    if pid <= 0:
        return False
    if IS_WIN:
        try:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL('kernel32', use_last_error=True)
            k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            k32.OpenProcess.restype = wintypes.HANDLE
            k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            k32.CloseHandle.argtypes = (wintypes.HANDLE,)
            h = k32.OpenProcess(0x00100000, False, pid)     # SYNCHRONIZE
            if not h:
                return ctypes.get_last_error() != 87        # ERROR_INVALID_PARAMETER：该 PID 不存在
            try:
                return k32.WaitForSingleObject(h, 0) != 0  # WAIT_OBJECT_0：进程已退出
            finally:
                k32.CloseHandle(h)
        except Exception:
            return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except OSError:
        return True


def _redact_diagnostic(text):
    text = re.sub(r'(?i)\b(?:Bearer|Basic)\s+[^\s,"\x27]+', '[redacted]', str(text or ''))
    text = re.sub(r'(?i)(?<![\w-])(["\x27]?(?:[\w-]*(?:token|api[_-]?key|secret|password)|authorization)["\x27]?\s*[:=]\s*)'
                  r'(?:"[^"]*"|\x27[^\x27]*\x27|[^\s,;}]+)', r'\1[redacted]', text)
    return re.sub(r'\b(?:sk-(?:ant-)?[\w-]+|AIza[\w-]{20,}|eyJ[\w-]+\.[\w-]+\.[\w-]+)\b', '[redacted]', text)


def run_proc(args, stdin_text, cwd, env, timeout, log_path, on_line=None, *, final_line=None):
    payload = stdin_text.encode('utf-8')
    t0 = time.time()
    with ExitStack() as lifetime:
        started = False
        def created():
            nonlocal started
            started = True
        try:
            if IS_WIN:
                p = _WindowsModelProcess(args, cwd, env, lifetime, created)
            else:
                p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     cwd=cwd, env=env, start_new_session=True)
        except OSError as exc:
            if started:
                raise
            raise _ProcessNotCreated(str(exc)) from exc
        deadline = None if timeout is None else time.monotonic() + timeout
        out, err = bytearray(), bytearray()

        def read_stdout():
            with p.stdout as stream:
                for raw in stream:
                    if final_line is None:
                        out.extend(raw)
                    else:
                        selected = final_line(raw)
                        if selected is not None:
                            out[:] = selected
                    if on_line:
                        try:
                            on_line(raw.decode('utf-8', 'replace').rstrip('\r\n'))
                        except Exception:
                            pass  # An activity observer must not interrupt the output drain.

        def read_stderr():
            with p.stderr as stream:
                for chunk in iter(lambda: stream.read(8192), b''):
                    err.extend(chunk)
                    if final_line is not None:
                        del err[:-65536]

        def send_prompt():
            try:
                with p.stdin as stream:
                    stream.write(payload)
            except OSError:
                pass  # A CLI may exit without reading the entire prompt.

        threads = [threading.Thread(target=f, daemon=True) for f in (read_stdout, read_stderr, send_prompt)]
        for th in threads:
            th.start()

        def drain(until):
            for th in threads:
                th.join(None if until is None else max(0, until - time.monotonic()))
            return all(not th.is_alive() for th in threads)

        try:
            code = p.wait(timeout=None if deadline is None else max(0, deadline - time.monotonic()))
            if not drain(deadline):
                raise subprocess.TimeoutExpired(args, timeout)
        except subprocess.TimeoutExpired:
            stop_by = time.monotonic() + 2
            if IS_WIN:
                stopped = p.stop(stop_by)
            else:
                try:
                    os.killpg(p.pid, 9)
                    p.wait(timeout=max(0, stop_by - time.monotonic()))
                    stopped = True
                except ProcessLookupError:
                    stopped = p.poll() is not None
                except (OSError, subprocess.TimeoutExpired):
                    stopped = False
            drained = drain(time.monotonic() + 2)
            status = ('已终止', 'terminated', '종료됨') if stopped and drained else (
                '停止等待、进程待核实', 'stopped waiting, process state unconfirmed', '대기 중단, 프로세스 확인 필요')
            raise CouncilError(f'模型调用超时（超过 {timeout} 秒），{status[0]}。 / '
                               f'Model timed out ({timeout}s), {status[1]}. / 모델 시간 초과({timeout}초), {status[2]}.') from None
    out_s, err_s = out.decode('utf-8', 'replace'), err.decode('utf-8', 'replace')
    err_s = _redact_diagnostic(err_s)
    if log_path:
        append(log_path, f'[{now()}] 命令：{" ".join(args)}\n退出码 {code}，用时 {time.time() - t0:.0f} 秒\n'
                         f'--- 标准输出 ---\n{out_s}\n--- 错误输出 ---\n{err_s}\n\n')
    return code, out_s, err_s


_CODEX_CMD = None


def _codex_version(cmd):
    """Return the CLI version tuple for a codex command list, or (0, 0, 0)."""
    try:
        r = subprocess.run(cmd + ['--version'], capture_output=True, timeout=30,
                           creationflags=NO_WINDOW if IS_WIN else 0)
        m = re.search(r'(\d+)\.(\d+)\.(\d+)', r.stdout.decode('utf-8', 'replace'))
        return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)
    except Exception:
        return (0, 0, 0)


def _npm_packages(package, shim):
    prefixes = []
    if os.environ.get('APPDATA'):
        prefixes.append(os.path.join(os.environ['APPDATA'], 'npm'))
    if shim and shim.lower().endswith(('.cmd', '.bat', '.ps1')):
        prefixes.append(os.path.dirname(os.path.abspath(shim)))
    return [os.path.join(prefix, 'node_modules', *package.split('/')) for prefix in dict.fromkeys(prefixes)]


def codex_candidates():
    cands = []
    exe = program('codex')
    if IS_WIN:
        node = program('node.exe')
        for package in _npm_packages('@openai/codex', exe):
            for bindir in ('bin', 'codex'):
                vendor = os.path.join('vendor', '*-pc-windows-msvc', bindir, 'codex.exe')
                native = glob.glob(os.path.join(package, vendor))
                native += glob.glob(os.path.join(package, 'node_modules', '@openai', 'codex-win32-*', vendor))
                cands.extend([p] for p in native if os.path.isfile(p))
            js = os.path.join(package, 'bin', 'codex.js')
            if node and node.lower().endswith('.exe') and os.path.isfile(js):
                cands.append([node, js])
        if os.environ.get('LOCALAPPDATA'):
            base = os.path.join(os.environ['LOCALAPPDATA'], 'OpenAI', 'Codex', 'bin')
            for p in glob.glob(os.path.join(base, '*', 'codex.exe')) + glob.glob(os.path.join(base, 'codex-*.exe')):
                if re.fullmatch(r'codex(-\d[\d.]*)?\.exe', os.path.basename(p), re.I):
                    cands.append([p])
    native_exe = program('codex.exe') if IS_WIN and not (exe or '').lower().endswith('.exe') else exe
    if native_exe and (not IS_WIN or native_exe.lower().endswith('.exe')):
        cands.append([native_exe])
    return cands


def find_codex():
    """Pick the newest Codex CLI among the npm package, PATH and the copy bundled with the Codex
    desktop app (the bundled copy is often newer and supports newly released models)."""
    global _CODEX_CMD
    if _CODEX_CMD:
        return _CODEX_CMD
    cands = codex_candidates()
    if not cands:
        raise CouncilError('找不到 Codex 命令行（codex）。请先安装并登录 Codex。')
    if len(cands) > 1:
        cands.sort(key=_codex_version, reverse=True)
    _CODEX_CMD = cands[0]
    return _CODEX_CMD


def codex_windows_sandbox():
    """Codex 在 Windows 上用哪种沙盒：照用户 ~/.codex/config.toml 里的 [windows] sandbox，没写就用不需要管理员权限的 unelevated。"""
    try:
        import tomllib
        with open(os.path.join(codex_home(), 'config.toml'), 'rb') as f:
            mode = (tomllib.load(f).get('windows') or {}).get('sandbox')
    except Exception:
        mode = None
    return mode if mode in ('elevated', 'unelevated') else 'unelevated'


# 只读沙盒里的 PowerShell 处在受限模式，改不了输出编码：Get-Content 会把中文变成乱码，rg 和 git 原样输出 UTF-8，不受影响。
CODEX_WIN_HINT = ('【本机提示】这是 Windows。读文件、搜代码请用 rg（例如 rg -n "" 文件名）或 git show、git diff；'
                  'PowerShell 的 Get-Content 会把中文输出成乱码。\n\n')


def call_codex(prompt, model, effort, session_id=None, cwd=None, sandbox='read-only', persist=True,
               timeout=1800, log_path=None, on_line=None, hint=True):
    cwd = cwd or engine_cwd('codex')
    ans_file = (log_path or os.path.join(WORK_DIR, uuid.uuid4().hex)) + f'.{uuid.uuid4().hex[:6]}.answer.txt'
    common = ['--skip-git-repo-check', '--ignore-user-config', '-m', model, '-o', ans_file, '--json']
    if effort:
        common += ['-c', f'model_reasoning_effort={effort}']
    if IS_WIN:
        # --ignore-user-config 会连 [windows] sandbox 一起忽略：没有沙盒后端，Codex 的每条命令都被执行策略拦下，连项目里的文件都读不了
        common += ['-c', f'windows.sandbox={codex_windows_sandbox()}', '-c', 'allow_login_shell=false']
        if hint:
            prompt = CODEX_WIN_HINT + prompt
    if session_id:
        args = find_codex() + ['exec', 'resume', session_id, '-'] + common + ['-c', f'sandbox_mode={sandbox}']
    else:
        args = find_codex() + ['exec', '-', '-s', sandbox, '-C', cwd] + common + ([] if persist else ['--ephemeral'])
    code, out, err = run_proc(args, prompt, cwd, child_env(False), timeout, log_path, on_line)
    tid, usage, errs, failed = None, {}, [], False
    for line in out.splitlines():
        try:
            ev = json.loads(line)
        except Exception:
            continue
        kind = ev.get('type', '')
        if kind == 'thread.started':
            tid = ev.get('thread_id')
        elif kind == 'turn.completed':
            failed = False
            usage = ev.get('usage') or {}
        elif kind in ('error', 'turn.failed'):
            failed = failed or kind == 'turn.failed'
            e = ev.get('error')
            errs.append(str(ev.get('message') or (e.get('message') if isinstance(e, dict) else e) or ev))
    text = ''
    if os.path.exists(ans_file):
        with open(ans_file, encoding='utf-8', errors='replace') as f:
            text = f.read().strip()
    if code or failed or not text:
        detail = _redact_diagnostic('；'.join(dict.fromkeys(errs)))[:800] or f'退出码 {code}'
        if 'usage limit' in detail.lower():
            detail = ui_text('额度用完了。', 'Usage limit reached. ', '사용 한도에 도달했습니다. ') + detail
        if err.strip():
            detail += '\n' + _redact_diagnostic(err).strip()[-600:]
        if 'active writer' in detail:
            raise CouncilError('这个 Codex 会话正在别处打开（例如 Codex 桌面端里的同一个对话），不能同时续接。'
                               '请换一个新的话题名，或者先关掉那个对话再问。')
        if re.search(r'log ?in|401|unauthori', detail, re.I):
            detail += '（Codex 可能未登录：请在终端运行 codex login）'
        if text:
            detail += '\n' + ui_text('未完成的输出', 'Incomplete output', '미완료 출력') + ' · ' + ans_file
        raise CouncilError(ui_text('Codex 调用失败', 'Codex call failed', 'Codex 호출 실패') + ' · ' + detail)
    return {'text': text, 'session_id': tid or session_id, 'usage': usage}


def relay_ready():
    """只检查 CC Switch 是否把中转站写进了 ~/.claude/settings.json（只看键是否存在，不读取值）。"""
    st = rjson(os.path.join(os.path.expanduser('~'), '.claude', 'settings.json'), {}) or {}
    return bool((st.get('env') or {}).get('ANTHROPIC_BASE_URL'))


def claude_config_dir():
    """会商台专用的 Claude 登录目录（CLAUDE_CONFIG_DIR）。和你平时用的 ~/.claude 分开：
    在这里登录哪个 Claude 账号都行，不影响桌面端、终端里的 claude 和 CC Switch。
    config.json 的 claude.config_dir 可以改；写 ~/.claude 就和平时的命令行共用同一个登录。"""
    d = _claude_profile(load_cfg())
    os.makedirs(d, exist_ok=True)
    return d


def _claude_profile(cfg):
    folder = (cfg.get('claude') or {}).get('config_dir') or '~/.claude-council'
    return os.path.abspath(os.path.expandvars(os.path.expanduser(folder)))


def _claude_quota_scope(directory):
    # Match a sample to the login that produced it without reading a token during routing.
    path = os.path.normcase(os.path.realpath(os.path.join(directory, '.credentials.json')))
    sig = _sig(path)[0]
    if sig:
        return hashlib.sha256(f'{path}|{sig[0]}|{sig[1]}'.encode()).hexdigest()


def claude_env(backend='sub'):
    env = child_env(backend != 'relay')
    if backend != 'relay':
        env['CLAUDE_CONFIG_DIR'] = claude_config_dir()   # 中转站模式仍读平时的设置（CC Switch 写在那里）
    return env


def claude_command():
    exe = program('claude')
    native_exe = program('claude.exe') if IS_WIN and not (exe or '').lower().endswith('.exe') else exe
    if native_exe and (not IS_WIN or native_exe.lower().endswith('.exe')):
        return [native_exe]
    if IS_WIN:
        node = program('node.exe')
        for package in _npm_packages('@anthropic-ai/claude-code', exe):
            native, js = os.path.join(package, 'bin', 'claude.exe'), os.path.join(package, 'cli.js')
            if os.path.isfile(native):
                return [native]
            if node and node.lower().endswith('.exe') and os.path.isfile(js):
                return [node, js]
    return []


@functools.lru_cache(maxsize=4)
def claude_partial_messages(command):
    try:
        help_text = subprocess.run([*command, '--help'], capture_output=True, timeout=8,
                                   creationflags=NO_WINDOW).stdout
        return b'--include-partial-messages' in help_text
    except (OSError, subprocess.SubprocessError):
        return False


def claude_result_line(raw):
    try:
        event = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return None
    if isinstance(event, dict) and event.get('type') == 'result':
        keys = ('type', 'is_error', 'result', 'errors', 'error', 'terminal_reason', 'session_id', 'usage', 'total_cost_usd')
        return json.dumps({k: event[k] for k in keys if k in event}).encode('utf-8')


def call_claude(prompt, model, effort, backend='sub', session_id=None, cwd=None, dirs=(), persist=True,
                web=False, timeout=1800, log_path=None, on_line=None):
    command = claude_command()
    if not command:
        raise CouncilError('找不到 Claude 命令行（claude）。')
    cwd = cwd or engine_cwd('claude')
    tools = 'Read,Grep,Glob' + (',WebSearch,WebFetch' if web else '')
    args = command + ['-p', '--output-format', 'stream-json', '--verbose', '--strict-mcp-config', '--tools', tools]
    if web:
        args += ['--allowedTools', 'WebSearch,WebFetch']   # --tools 只是列出可用工具；不授权的话，-p 模式下每次上网都会被拒
    if on_line and claude_partial_messages(tuple(command)):
        args.append('--include-partial-messages')
    if backend == 'relay':
        if not relay_ready():
            raise CouncilError('中转站当前没有启用。请先在 CC Switch 把 Claude Code 切到中转站，或改用订阅（backend=sub）。')
        args += ['--setting-sources', 'user']
    else:
        args.append('--restricted')   # 不读任何设置文件 → 不会误走中转站；只用登录的订阅账号
    if model:
        args += ['--model', model]
    if effort:
        args += ['--effort', effort]
    for d in dirs or []:
        args += ['--add-dir', os.path.abspath(d)]
    if session_id:
        args += ['--resume', session_id]
    if not persist:
        args.append('--no-session-persistence')
    started_session = None
    def selected(raw):
        nonlocal started_session
        result = claude_result_line(raw)
        if persist and started_session is None:
            try:
                event = json.loads(raw)
                if isinstance(event, dict) and event.get('type') == 'system' and event.get('subtype') == 'init':
                    started_session = event.get('session_id')
            except (ValueError, UnicodeError):
                pass
        return result
    try:
        code, out, err = run_proc(args, prompt, cwd, claude_env(backend), timeout, None, on_line, final_line=selected)
    except (OSError, CouncilError):
        if log_path and started_session:
            append(log_path, json.dumps({'at': now(), 'engine': 'claude', 'is_error': True, 'session_id': started_session}) + '\n')
        raise
    j = {}
    for line in out.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get('type') == 'result':
            j = event
    log_session = j.get('session_id') or started_session or session_id
    diagnostic = _redact_diagnostic(err).strip()[-600:] if code or j.get('is_error') or not j.get('result') else ''
    if log_path:
        usage = {k: v for k, v in (j.get('usage') or {}).items()
                 if k in ('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')
                 and type(v) is int}
        append(log_path, json.dumps({'at': now(), 'engine': 'claude', 'exit_code': code,
                                     'is_error': bool(j.get('is_error')), 'usage': usage,
                                     **({'session_id': log_session} if persist and isinstance(log_session, str) else {}),
                                     **({'stderr': diagnostic} if diagnostic else {})}) + '\n')
    res = (j.get('result') or '').strip()
    if j.get('is_error') or code != 0 or not res:
        details = [res, j.get('errors'), j.get('error'), j.get('terminal_reason')]
        msg = _redact_diagnostic(' · '.join(str(v) for v in details if v))[:800] or f'退出码 {code}'
        suffix = ('\n' + diagnostic) if diagnostic else ''
        # A retried stream may mention an earlier auth failure. The final diagnostic owns the login decision.
        final_errors = [j.get('errors'), j.get('error'), j.get('terminal_reason'), res if j.get('is_error') else None]
        final_cause = ' '.join(str(v) for v in final_errors if v and
                               str(v).lower() not in ('api_error', 'api error', 'error_during_execution'))
        not_logged = re.search(r'\b(?:authentication_(?:failed|error)|invalid_api_key|not_authenticated|not logged in|'
                               r'invalid (?:api key|authentication token)|(?:access|oauth) token (?:has )?expired|'
                               r'(?:please |must )?(?:run|use) /login|401\s+Unauthorized|'
                               r'(?:api error|http(?:/\d[.\d]*)?|status(?:[ _]code)?)[\x22\x27]?\s*[:=]?\s*401)\b',
                               final_cause, re.I)
        if backend != 'relay' and not_logged:
            note_claude_login(False)
            raise CouncilError(ui_text('Roundbench 专用的 Claude 登录还没有完成。请在终端运行一次：council claude-login'
                                       '（会打开浏览器，用你的任意一个 Claude 订阅账号授权；只影响 Roundbench，不影响桌面端和平时的 claude）。',
                                       'Sign in to Claude for Roundbench. Run council claude-login in a terminal and authorize your subscription in the browser.',
                                       '라운드벤치 전용 Claude 로그인이 필요합니다. 터미널에서 council claude-login을 실행하고 브라우저에서 구독 계정으로 인증하세요.') + suffix)
        raise CouncilError(('Claude 调用失败：' if j else 'Claude 没有返回可解析的结果：') + msg + suffix)
    if backend != 'relay':
        note_claude_login(True)
    return {'text': res, 'session_id': j.get('session_id') or session_id, 'usage': j.get('usage') or {},
            'cost_usd': j.get('total_cost_usd')}


# ---------------------------------------------------------------- Antigravity（本机已打开的 Antigravity 应用里的 Gemini 智能体）
# 原理：Antigravity 运行时把本机端口和 CSRF 令牌写在 ~/.gemini/antigravity/daemon/hub_<端口>.json；用它自带的
# language_server.exe agentapi 新建对话（new-conversation）或追问（send-message）；回答写在
# ~/.gemini/antigravity/brain/<对话编号>/.system_generated/logs/transcript_full.jsonl。
# 令牌只放进 agentapi 子进程的环境变量：不写盘、不打印、不进日志。
# agentapi 不是公开接口，Antigravity 升级后可能会变（接入时的版本：language server 2.29.0）。
AG_DIR = os.path.join(os.path.expanduser('~'), '.gemini', 'antigravity')
AG_READONLY = '【只读任务：不要修改、创建或删除任何文件，也不要运行命令或脚本；需要看文件时只读取，只在对话里作答。】'
AG_SAFE_TOOLS = {'read_file', 'view_file', 'list_dir', 'list_directory', 'grep_search', 'find_by_name',
                 'search_web', 'read_url_content', 'view_content_chunk',
                 'update_focus', 'invoke_subagent', 'manage_task', 'schedule'}   # 只读工具；用了其他工具会在回答后提示。最后四个只管它自己（状态文字、子助手、定时器），子助手做了什么另外检查
AG_CMDLINE_LIMIT = 30000    # Windows 命令行最长约 32767 字符；更长的提示词改为写进文件，请对方自己读取
AG_SETTLE = 4               # 出现最终回答后，再等几秒确认对方没有继续动作
AG_HELPER_QUIET = 180       # 派出去的子助手没回信，或回信后对方没接着说：两边的记录都这么久没动静，就不再等，交回已有的话并注明
AG_QUOTA_QUIET = 60   # 这么久没动静，就看一眼是不是额度用完了
AG_QUOTA_STOP = 240   # 额度用完、又这么久没动静：不会再有回答了
AG_ORPHAN_AFTER = 900       # 已投递的那一轮，对话里这么久还找不到它的标记：换了新问题就不再等它（同一个问题仍不自动重发）
AG_QUIET_AFTER = 3600       # 那一轮已经开始，记录文件这么久没有任何变化：当作卡住了，另开新对话继续，不会和它的回答混在一起
AG_NOT_RUNNING = ('Antigravity 没有打开：找不到正在运行的 Antigravity。请先打开 Antigravity 应用并登录 Google 账号'
                  '（打开即可，不用新建对话），然后重试。')


def short_label(value, limit=40):
    value = re.sub(r'(?i)\bBearer\s+[^\s,;]+|(?:sk-|gh[po]_)[^\s,;]+|[a-zA-Z0-9]{24,}', '…',
                   value if isinstance(value, str) else '')
    value = ' '.join(value.split())
    return value if len(value) <= limit else value[:limit - 1] + '…'


def _basename(path):
    return path.replace('\\', '/').rstrip('/').rsplit('/', 1)[-1] if isinstance(path, str) else ''


_CMD_WORD = re.compile(r"""^\s*(?:&\s*)?(?:"([^"]+)"|'([^']+)'|([^\s;&|]+))(.*)$""", re.S)
_READ_COMMANDS = {'cat', 'type', 'get-content', 'gc', 'gci', 'get-childitem', 'dir', 'ls', 'rg',
                  'grep', 'select-string', 'findstr', 'head', 'tail', 'pwd', 'find', 'get-item', 'test-path'}
_READ_GIT = {'status', 'diff', 'log', 'show', 'rev-parse', 'ls-files', 'grep', 'blame'}


def command_activity(command):
    command = command if isinstance(command, str) else ''
    for _ in range(4):
        match = _CMD_WORD.match(command)
        if not match:
            return 'shell', ''
        word = _basename(next(x for x in match.groups()[:3] if x is not None))
        name = word.lower().removesuffix('.exe')
        args = match[4].strip()
        option = (r'(?:^|\s)-(?:command|c)\s+' if name in ('pwsh', 'powershell') else
                  r'(?:^|\s)/[ck]\s+' if name == 'cmd' else
                  r'(?:^|\s)-[a-z]*c\s+' if name in ('sh', 'bash') else '')
        wrapper = re.search(option, args, re.I) if option else None
        if not wrapper:
            sub = args.split(None, 1)[0].lower() if args else ''
            if name == 'git' and sub == '-c' and args.startswith('-C '):
                folder = _CMD_WORD.match(args[3:])
                sub = (folder[4].strip().split() or [''])[0] if folder else ''
            if name == 'npm' and sub == 'test':
                return 'shell', 'npm test'
            read = name in _READ_COMMANDS or (name == 'git' and sub in _READ_GIT)
            return ('read' if read else 'shell'), word if re.fullmatch(r'[\w.-]+', word) else ''
        command = args[wrapper.end():].strip()
        if len(command) > 1 and command[0] in ('"', "'") and command[-1] == command[0]:
            command = command[1:-1]
    return 'shell', ''


def _tool_activity(name, args):
    args = args if isinstance(args, dict) else {}
    name = name if isinstance(name, str) else ''
    key = name.lower().rsplit('__', 1)[-1]
    path = next((args[k] for k in ('file_path', 'path', 'TargetFile', 'AbsolutePath', 'Path',
                                   'DirectoryPath', 'SearchDirectory', 'SearchPath', 'notebook_path') if args.get(k)), '')
    if key in ('read', 'grep', 'glob', 'ls', 'read_file', 'view_file', 'list_dir', 'list_directory',
               'grep_search', 'find_by_name'):
        return 'read', _basename(path)
    if key in ('edit', 'write', 'multiedit', 'notebookedit', 'write_to_file', 'replace_file_content',
               'multi_replace_file_content', 'apply_patch'):
        return 'edit', _basename(path)
    if key in ('websearch', 'search_web', 'web_search'):
        return 'search', args.get('query') or args.get('Query') or ''
    if key in ('webfetch', 'read_url_content', 'open_url', 'view_content_chunk'):
        url = args.get('url') or args.get('Url') or args.get('URL')
        try:
            parsed = urllib.parse.urlsplit(url if isinstance(url, str) else '')
            return 'search', (parsed.hostname or '') if parsed.scheme in ('http', 'https') else ''
        except ValueError:
            return 'search', ''
    if key in ('bash', 'powershell', 'run_command', 'exec_command'):
        return command_activity(args.get('command') or args.get('cmd') or args.get('CommandLine'))
    return 'tool', name


def activity_events(engine, ev):
    """Yield (kind, label, tool id). Only tool metadata can become a label."""
    if not isinstance(ev, dict):
        return
    typ = ev.get('type')
    if engine == 'codex' and typ in ('item.started', 'item.updated', 'item.completed'):
        item = ev.get('item')
        if not isinstance(item, dict):
            return
        tool_id = item.get('id')
        kind = STATS_EVENTS.get(item.get('type'))
        if kind in ('a', 'r'):
            yield ('write' if kind == 'a' else 'think'), '', None
        elif kind == 'w':
            action = item.get('action') if isinstance(item.get('action'), dict) else {}
            queries = action.get('queries')
            query = item.get('query') or action.get('query')
            if not query and isinstance(queries, list):
                query = ' · '.join(q for q in queries if isinstance(q, str))
            yield 'search', query or _tool_activity('WebFetch', action)[1], tool_id
        elif kind == 'c':
            yield (*command_activity(item.get('command')), tool_id)
        elif kind == 'f':
            changes = item.get('changes') or []
            path = changes[0].get('path') if isinstance(changes, list) and changes and isinstance(changes[0], dict) else ''
            yield 'edit', _basename(path), tool_id
        elif kind == 'm':
            yield (*_tool_activity(item.get('tool'), item.get('arguments')), tool_id)
        elif item.get('type') in ('tool_call', 'read_file', 'view_file', 'collab_tool_call'):
            yield (*_tool_activity(item.get('name') or item['type'], item.get('arguments') or item), tool_id)
    elif engine == 'claude' and typ in ('assistant', 'stream_event'):
        message = ev.get('message') or {}
        blocks = message.get('content') if isinstance(message, dict) else []
        if typ == 'stream_event':
            part = ev.get('event')
            if isinstance(part, dict) and part.get('type') == 'content_block_delta':
                delta = part.get('delta')
                if isinstance(delta, dict):
                    field = {'text_delta': 'text', 'thinking_delta': 'thinking'}.get(delta.get('type'))
                    if field and isinstance(delta.get(field), str) and delta[field]:
                        yield ('write' if field == 'text' else 'think'), '', None
            blocks = [part.get('content_block')] if isinstance(part, dict) and part.get('type') == 'content_block_start' else []
        for block in blocks or []:
            if not isinstance(block, dict):
                continue
            if block.get('type') in ('thinking', 'redacted_thinking', 'text'):
                yield ('write' if block['type'] == 'text' else 'think'), '', None
            elif block.get('type') in ('tool_use', 'server_tool_use'):
                if not _permission_denied(block):
                    yield (*_tool_activity(block.get('name'), block.get('input')), block.get('id'))
    elif engine == 'antigravity':
        for i, tool in enumerate(ev.get('tool_calls') or []):
            if isinstance(tool, dict):
                yield (*_tool_activity(tool.get('name'), tool.get('args')), tool.get('id') or (_step(ev), i))
        if not ev.get('tool_calls') and typ == 'PLANNER_RESPONSE':
            if ev.get('content'):
                yield 'write', '', None
            elif ev.get('thinking') or ev.get('thinking_content'):
                yield 'think', '', None
        elif typ == 'THINKING':
            yield 'think', '', None


def append_flow(data, k, source, target, label='', seat=None):
    flow = data.setdefault('flow', [])
    seq = int(flow[-1]['id'].rsplit(':', 1)[1]) + 1 if flow else 1
    flow.append({'id': f'{data["id"]}:{seq}', 't': time.time(), 'k': k, 'from': source, 'to': target,
                 'l': short_label(label, 30 if k == 'error' else 40)})
    if seat:
        flow[-1]['seat'] = seat   # a、b、c、mod、answer：同一位成员可以占两席，只看成员分不清
    del flow[:-40]
    if data.get('request_id'):
        flow[-1]['request_id'] = data['request_id']
    return flow[-1]


def _permission_denied(block):
    if block.get('type') == 'permission_denied' or block.get('error') == 'permission_denied' or block.get('permission_denied'):
        return True
    if not block.get('is_error'):
        return False
    content = block.get('content')
    parts = content if isinstance(content, list) else [content]
    return any(re.search(r"\bpermission_denied\b|^permission denied[.!]?$|permission to use .+ (?:was denied|hasn't been granted)|"
                         r"requested permissions? to use|haven't granted it|not (?:allowed|permitted) to use",
                         part if isinstance(part, str) else str(part.get('text', '')) if isinstance(part, dict) else '',
                         re.I) for part in parts)


class _SeatActivity:
    """One model call. Match late metadata and tool results by their provider IDs."""
    def __init__(self, writer, seat, engine):
        self.writer, self.seat, self.engine = writer, seat, engine
        self.active = {}
        self.counted, self.ended = set(), set()
        self.current = self.message = self.block = self.block_kind = None
        self.hold_until = None
        self.waiting = {}
        self.shown = None
        self.visible_until = float('-inf')

    def frame(self, t, deferred):
        ident, act = self.current, self.writer.data['act'][self.seat]
        if self.shown and t < self.visible_until and self.shown[0] in self.counted:
            shown_id, shown_act = self.shown
            if self.waiting or ident != shown_id:
                deferred.append(self.visible_until)
            return shown_id, shown_act
        if self.waiting:
            ident = next(iter(self.waiting))
            act = self.waiting[ident]
        return ident, act

    def published(self, ident, act, t, deferred):
        self.waiting.pop(ident, None)
        if not self.shown or self.shown[0] != ident:
            self.visible_until = t + 1.5 if ident in self.counted else t
        self.shown = ident, act
        if self.waiting or ident != self.current:
            deferred.append(self.visible_until)

    def show(self, ident, act):
        self.current = ident
        act['n'] = self.writer.counts[self.seat]
        previous = self.writer.data['act'].get(self.seat, {})
        self.writer.data['act'][self.seat] = act
        self.renew_at = self.writer.clock() + 30
        published = self.writer.published.get(self.seat)
        if previous.get('k') != act['k'] or not published or published[3] != ident:
            due = self.writer.clock()
        elif published[1] != act['l']:
            due = published[2] + 5
        else:
            due = self.writer.last + 5
        self.writer._schedule(due)

    def idle(self):
        self.hold_until = None
        t = time.time()
        self.show(None, dict(e=self.engine, k='think', l='', since=t, t=t))

    def observe(self, ident, kind, label, *, tool=False, action_id=None, remember=True):
        current = self.writer.data['act'].get(self.seat, {})
        displayed = self.shown and self.shown[0] == ident and ident in self.counted
        old = self.active.get(ident) or self.waiting.get(ident) or (self.shown[1] if displayed else
              current if ident == self.current else {})
        if ident in self.ended and ident not in self.waiting and not displayed and (ident != self.current or self.hold_until is None):
            return
        new_tool = tool and ident not in self.counted
        if new_tool:
            self.counted.add(ident)
            self.writer.counts[self.seat] += 1
        t = time.time()
        act = dict(e=self.engine, k=kind, l=short_label(label) or (old.get('l', '') if old.get('k') == kind else ''),
                   since=old['since'] if old.get('k') == kind else t, t=t)
        if action_id or old.get('action_id'):
            act['action_id'] = action_id or old['action_id']
        if new_tool and len(self.waiting) == 2:
            self.waiting.popitem()  # keep the next scheduled action and the newest arrival
        if new_tool or ident in self.waiting:
            self.waiting[ident] = act
        if displayed:
            self.shown = ident, act
        if ident in self.ended and ident != self.current:
            self.writer._schedule(self.writer.clock())
            return
        background = ident in self.active and ident != self.current
        if remember and ident not in self.ended:
            self.active[ident] = act
        if not background:
            if ident not in self.ended:
                self.hold_until = None
            self.show(ident, act)

    def end(self, ident, denied=False):
        if ident is None:
            return
        self.active.pop(ident, None)
        first = ident not in self.ended
        self.ended.add(ident)
        if denied and ident in self.counted:
            self.counted.remove(ident)
            self.waiting.pop(ident, None)
            if self.shown and self.shown[0] == ident:
                self.shown = None
            self.writer.counts[self.seat] -= 1
            self.writer.data['act'][self.seat]['n'] = self.writer.counts[self.seat]
            self.writer._schedule(self.writer.clock())
        if ident != self.current:
            return
        if self.active:
            latest = next(reversed(self.active))
            self.hold_until = None
            self.show(latest, self.active[latest])
        elif not denied and ident in self.counted:
            if first:
                self.hold_until = self.writer.clock() + 4
                self.writer._schedule(self.hold_until)
        else:
            self.idle()

    def claude(self, event):
        typ = event.get('type')
        for denial in event.get('permission_denials') or []:
            if isinstance(denial, dict):
                self.end(denial.get('tool_use_id'), denied=True)
        if typ == 'permission_denied' or event.get('subtype') == 'permission_denied':
            self.end(event.get('tool_use_id') or event.get('id'), denied=True)
            return
        message = event.get('message')
        if typ == 'user' and isinstance(message, dict):
            result = event.get('tool_use_result')
            for block in message.get('content') or []:
                if isinstance(block, dict) and block.get('type') in ('tool_result', 'permission_denied'):
                    denied = (_permission_denied(block) or result == 'permission_denied'
                              or isinstance(result, dict) and _permission_denied(result))
                    self.end(block.get('tool_use_id'), denied=denied)
            return
        events = list(activity_events('claude', event))
        if typ == 'assistant' and any(tool_id for _, _, tool_id in events):
            # The full message repeats any text/thinking blocks preceding the tool inputs.
            events = [entry for entry in events if entry[2]]
        action_id = None
        if typ == 'stream_event':
            part = event.get('event')
            if not isinstance(part, dict):
                return
            phase, index = part.get('type'), part.get('index')
            if phase == 'message_start':
                message = part.get('message')
                self.message = message.get('id') if isinstance(message, dict) else None
                self.block = self.block_kind = None
            elif phase == 'content_block_start':
                self.block, self.block_kind = index, events[0][0] if events else None
            elif phase in ('content_block_stop', 'content_block_delta'):
                if type(index) is not int or index != self.block:
                    return
                if phase == 'content_block_delta' and (not events or events[0][0] != self.block_kind):
                    return
            if self.message and type(index) is int:
                action_id = f'{self.message}:{index}'
            if phase in ('content_block_stop', 'message_stop'):
                # Tool input is complete here. Only the user's tool_result ends execution.
                if self.block_kind in ('write', 'think') and not self.active and not self.hold_until:
                    self.idle()
                self.block = self.block_kind = None
                return
        for kind, label, tool_id in events:
            self.observe(tool_id or action_id, kind, label, tool=tool_id is not None, action_id=action_id,
                         remember=tool_id is not None)

    def on_line(self, line):
        try:
            event = line if isinstance(line, dict) else json.loads(line)
        except (ValueError, TypeError):
            return
        with self.writer.lock:
            if not isinstance(event, dict) or self.writer.closed or self.writer.bindings.get(self.seat) is not self:
                return
            quiet = self.writer.heard(self.seat)
            if self.engine == 'claude':
                self.claude(event)
                self.writer.heard_soon(quiet)
                return
            item = event.get('item')
            ident = item.get('id') if isinstance(item, dict) else None
            for kind, label, tool_id in activity_events(self.engine, event):
                if (self.engine == 'codex' and item.get('type') == 'command_execution'
                        and not item.get('command') and ident in self.active):
                    old = self.active[ident]
                    kind, label = old['k'], old['l']
                tool = kind not in ('think', 'write')
                if self.engine == 'codex' and tool and not isinstance(ident, (int, str)):
                    continue
                self.observe(ident if self.engine == 'codex' else tool_id, kind, label, tool=tool,
                             remember=self.engine == 'codex')
            if self.engine == 'codex' and event.get('type') == 'item.completed':
                self.end(ident)
            if self.engine == 'antigravity' and event.get('type') in ('TOOL_RESPONSE', 'TOOL_RESULT'):
                self.end(event.get('tool_call_id') or self.current)
            self.writer.heard_soon(quiet)


class LiveWriter:
    def __init__(self, directory, seats, *, clock=None):
        self.clock = clock or time.monotonic
        self.path = os.path.join(directory, 'live.json')
        self.data = {'v': 1, 'id': os.path.basename(directory), 'seats': dict(seats), 'act': {}, 'seen': {}, 'flow': []}
        self.lock = threading.RLock()
        self.timer = None
        self.due = self.last = float('-inf')
        self.closed = False
        self.counts = collections.Counter()
        self.published = {}       # seat -> (kind, label, last label change, activity ID)
        self.bindings = {}

    def _flush(self):
        with self.lock:
            if self.closed:
                return
            if self.timer:
                self.timer.cancel()
                self.timer = None
            t = self.clock()
            self.last = t
            self.data['t'] = time.time()
            visible, frames, labels, deferred = {}, {}, {}, []
            for seat, act in self.data['act'].items():
                call = self.bindings[seat]
                if call.hold_until is not None:
                    if t >= call.hold_until:
                        call.idle()
                        act = self.data['act'][seat]
                    else:
                        deferred.append(call.hold_until)
                if t >= call.renew_at:
                    act['t'] = self.data['t']
                    call.renew_at = t + 30
                deferred.append(call.renew_at)
                ident, act = call.frame(t, deferred)
                frames[seat] = ident, act
                old = self.published.get(seat)
                visible[seat] = dict(act, n=self.counts[seat])
                if old and old[0] == act['k'] and old[3] == ident and old[1] != act['l'] and t < old[2] + 5:
                    visible[seat]['l'] = old[1]
                    deferred.append(old[2] + 5)
                elif not old or old[:2] != (act['k'], act['l']) or old[3] != ident:
                    # An empty start has no label yet. Publish its first real label on the next write.
                    labels[seat] = (act['k'], act['l'], t if act['l'] else float('-inf'), ident)
            try:
                saved = wjson(self.path, dict(self.data, act=visible))
            except OSError:
                saved = False
            if saved:
                self.published.update(labels)
                written_at = self.clock()
                for seat, (ident, act) in frames.items():
                    self.bindings[seat].published(ident, act, written_at, deferred)
            else:
                deferred.append(t + 1)
            if deferred:
                self._schedule(min(deferred))
            return saved

    def _schedule(self, due):
        if self.closed:
            return
        due = max(due, self.last + 0.5)
        # Coalesce an intervening update into an imminent display change so the 0.5 s
        # write throttle does not push that change back by another polling interval.
        for call in self.bindings.values():
            if call.shown and (call.waiting or call.shown[0] != call.current) and due < call.visible_until < due + .5:
                due = call.visible_until
        if self.timer and self.due <= due:
            return
        if self.timer:
            self.timer.cancel()
        self.due = due
        wait = due - self.clock()
        if wait <= 0:
            self._flush()
        else:
            def wake():
                with self.lock:
                    if self.timer is timer:
                        self._flush()
            timer = self.timer = threading.Timer(wait, wake)
            timer.daemon = True
            timer.start()

    def heard(self, seat):
        """这一席真的来了一条事件，返回之前静了多少秒。act 里的 t 会自动续期，只说明程序还在，不能当成有动静。"""
        t, before = time.time(), self.data['seen'].get(seat)
        self.data['seen'][seat] = t
        return t - before if before else 0

    def heard_soon(self, quiet):
        # 没有改变活动的事件（工具参数、思考片段）平时 15 秒内写一次盘；静了很久又有动静就马上写，界面不会多说一会儿「没动静」。
        self._schedule(self.clock() if quiet > 60 else self.last + 15)

    def bind(self, seat, participant):
        with self.lock:
            self.data['seats'][seat] = participant.engine
            self.data['seen'][seat] = time.time()
            call = _SeatActivity(self, seat, participant.engine)
            self.bindings[seat] = call
            self.published.pop(seat, None)
            call.idle()
            participant.on_line = call.on_line

    def clear(self, seat):
        with self.lock:
            self.data['act'].pop(seat, None)
            self.published.pop(seat, None)
            call = self.bindings.pop(seat, None)
            if call:
                call.waiting.clear()
                call.shown = None
            self._flush()

    def remove_seat(self, seat):
        with self.lock:
            self.data['seats'].pop(seat, None)
            self.clear(seat)

    def flow(self, k, source, target, label='', seat=None):
        with self.lock:
            append_flow(self.data, k, source, target, label, seat)
            self._schedule(self.clock())

    def flows(self):
        with self.lock:
            return list(self.data['flow'])

    def finish(self):
        with self.lock:
            self.data['act'].clear()
            for call in self.bindings.values():
                call.waiting.clear()
                call.shown = None
            self.bindings.clear()
            if not self._flush():
                self._flush()
            self.closed = True
            if self.timer:
                self.timer.cancel()
                self.timer = None


def ag_exe(cfg=None, *, remaining=None):
    """兼容原来的 language_server.exe 配置，也接受同一安装目录的桌面程序。"""
    cfg = load_cfg() if cfg is None else cfg
    exe = (cfg.get('antigravity') or {}).get('exe')
    component = os.path.join('resources', 'bin', 'language_server.exe')

    def complete(path):
        app = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(path))), 'Antigravity.exe')
        return os.path.isfile(path) and os.path.isfile(app)

    if exe:
        exe = os.path.expandvars(exe)
        if os.path.basename(exe).casefold() == 'antigravity.exe':
            exe = os.path.join(os.path.dirname(exe), component)
            if complete(exe):
                return exe
        elif os.path.isfile(exe):
            return exe  # 显式指定的独立命令行组件可对接已运行的宿主。
    elif IS_WIN:
        roots = [os.environ.get('LOCALAPPDATA'), os.path.join(os.path.expanduser('~'), 'AppData', 'Local')]
        dirs = [os.path.join(root, 'Programs') for root in roots if root]
        for root in [*dirs, os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)')]:
            if root and complete(path := os.path.join(root, 'antigravity', component)):
                return path
        for app in windows_app_paths('Antigravity.exe'):
            path = os.path.join(os.path.dirname(app), component)
            if complete(path):
                return path
        # 只读取目标路径，绝不执行快捷方式或它的参数。
        menus = [shortcut_dirs()[1]]
        if common := os.environ.get('ProgramData'):
            menus.append(os.path.join(common, 'Microsoft', 'Windows', 'Start Menu', 'Programs'))
        for menu in menus:
            for folder in ('', 'Antigravity'):
                link = os.path.join(menu, folder, 'Antigravity.lnk')
                if not os.path.isfile(link):
                    continue
                try:
                    app, _ = _shortcut_target(link, timeout=min(10, remaining())) if remaining else _shortcut_target(link)
                    app = os.path.expandvars(app or '')
                except (OSError, ValueError, subprocess.SubprocessError):
                    continue
                path = os.path.join(os.path.dirname(app), component)
                if os.path.basename(app).casefold() == 'antigravity.exe' and complete(path):
                    return path
    if remaining:
        remaining()
    raise AgStartupError(code='missing', lang=(cfg.get('panel') or {}).get('lang', 'zh'))


def ag_process(pid):
    """True for the hub's language server, False for an exited/reused PID, None if inaccessible."""
    if not IS_WIN:
        return None
    if type(pid) is not int or not 0 < pid <= 0xffffffff:
        return False
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000, False, wintypes.DWORD(pid))
    if not handle:
        return False if ctypes.get_last_error() == 87 else None
    try:
        size = wintypes.DWORD(32768)
        path = ctypes.create_unicode_buffer(size.value)
        if kernel.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, path, ctypes.byref(size)):
            return os.path.basename(path.value).casefold() == 'language_server.exe'
        return None
    finally:
        kernel.CloseHandle(wintypes.HANDLE(handle))


def ag_port_open(port, timeout=2):
    import socket
    try:
        with socket.create_connection(('127.0.0.1', int(port)), timeout=timeout):
            return True
    except (OSError, ValueError, TypeError):
        return False


class AgStuck(CouncilError):
    """应用开着，但它的本机服务不应答。"""


def ag_stuck():
    return ui_text('Antigravity 开着，但它的本机服务没有响应（多半是卡住了）。请退出并重新打开 Antigravity，再试一次。',
                   'Antigravity is open, but its local service is not responding. Quit and reopen Antigravity, then try again.',
                   'Antigravity가 열려 있지만 로컬 서비스가 응답하지 않습니다. Antigravity를 종료하고 다시 연 뒤 시도하세요.')


def ag_hub(deadline=None):
    """找出正在运行的 Antigravity，返回它的 hub 信息（端口、令牌只在内存里用）。没打开就报错。"""
    def mtime(p):
        try:
            return os.path.getmtime(p)
        except OSError:
            return 0
    hubs = sorted(glob.glob(os.path.join(AG_DIR, 'daemon', 'hub_*.json')), key=mtime, reverse=True)
    stuck = False               # 进程还在、端口连不上：应用开着，但它的本机服务卡死了
    for h in hubs:
        info = rjson(h, None)
        if not isinstance(info, dict) or not info.get('csrfToken') or not info.get('httpPort'):
            continue
        try:
            pid = int(info.get('pid') or 0)
        except (TypeError, ValueError):
            continue
        running = ag_process(pid)
        if running is False:
            continue            # 旧的 hub 文件：对应的进程已经退出
        if deadline is not None and time.monotonic() >= deadline:
            break
        if (ag_port_open(info['httpPort']) if deadline is None else
                ag_port_open(info['httpPort'], min(1, max(.001, deadline - time.monotonic())))):
            return info
        stuck = stuck or running is True
    raise AgStuck(ag_stuck()) if stuck else CouncilError(AG_NOT_RUNNING)


def ag_start_message(code, value=None, lang=None):
    labels = {
        'missing': ('找不到 Antigravity.exe 或 language_server.exe，请检查安装目录或 antigravity.exe 配置。',
                    'Antigravity.exe or language_server.exe not found. Check the installation or the antigravity.exe setting.',
                    'Antigravity.exe 또는 language_server.exe를 찾을 수 없습니다. 설치 경로나 antigravity.exe 설정을 확인하세요.'),
        'denied': ('无法启动 Antigravity，请检查运行权限和安装路径。',
                   'Could not start Antigravity. Check permissions and the installation path.',
                   'Antigravity를 시작할 수 없습니다. 실행 권한과 설치 경로를 확인하세요.'),
        'exit': (f'Antigravity 启动失败，程序已退出（退出码 {value}）。',
                 f'Antigravity quit during startup (exit code {value}).',
                 f'Antigravity가 시작 중 종료되었습니다(종료 코드 {value}).'),
        'timeout': (f'Antigravity 启动超时（{value} 秒），请检查应用和 Google 登录状态。',
                    f'Antigravity startup timed out after {value}s. Check the app and your Google sign-in.',
                    f'Antigravity 시작 시간 초과({value}초). 앱과 Google 로그인 상태를 확인하세요.'),
        'offline': ('Antigravity 的本机服务已断开，请重试。', 'Antigravity’s local service disconnected. Try again.',
                    'Antigravity 로컬 서비스 연결이 끊겼습니다. 다시 시도하세요.'),
        'cli': ('无法运行 Antigravity 的命令行组件。', 'Could not start the Antigravity command-line component.',
                'Antigravity 명령줄 구성 요소를 실행할 수 없습니다.'),
    }
    return ui_text(*labels[code], lang=lang) if code in labels else ''


class AgStartupError(CouncilError):
    """未投递任何消息，可以安全重试。"""
    def __init__(self, message=None, *, code=None, value=None, lang=None):
        super().__init__(message or ag_start_message(code, value, lang))
        self.details = {'start_error_code': code} if code else {}
        if value is not None:
            self.details['start_error_value'] = value


class _AgCancelled(CouncilError):
    pass


def _ag_check_cancel(cancelled):
    if cancelled is not None and cancelled.is_set():
        raise _AgCancelled('cancelled')


def ag_start_timeout(cfg):
    value = cfg.get('antigravity', {}).get('startup_timeout_seconds')
    return value if type(value) is int and 0 < value <= 3600 else DEFAULTS['antigravity']['startup_timeout_seconds']


def ag_app_running():
    """只查本次 Windows 登录会话的进程名，覆盖桌面应用已开、hub 尚未生成的间隙。"""
    if not IS_WIN:
        return False
    import ctypes as c
    from ctypes import wintypes as w

    class Process(c.Structure):
        _fields_ = [('session', w.DWORD), ('pid', w.DWORD), ('name', w.LPWSTR), ('sid', w.LPVOID)]

    wts = c.WinDLL('wtsapi32')
    rows, count, session = c.POINTER(Process)(), w.DWORD(), w.DWORD()
    if not c.windll.kernel32.ProcessIdToSessionId(os.getpid(), c.byref(session)):
        return None
    if not wts.WTSEnumerateProcessesW(None, 0, 1, c.byref(rows), c.byref(count)):
        return None
    try:
        return any(rows[i].session == session.value and (rows[i].name or '').casefold() == 'antigravity.exe'
                   for i in range(count.value))
    finally:
        wts.WTSFreeMemory(rows)


def _ag_process_parents():
    """桌面宿主可能由启动器另起。仅记录 Antigravity.exe 的 PID 和父 PID。"""
    import ctypes as c
    from ctypes import wintypes as w

    class Entry(c.Structure):
        _fields_ = [('size', w.DWORD), ('usage', w.DWORD), ('pid', w.DWORD), ('heap', c.c_size_t),
                    ('module', w.DWORD), ('threads', w.DWORD), ('parent', w.DWORD), ('priority', w.LONG),
                    ('flags', w.DWORD), ('exe', w.WCHAR * 260)]

    kernel = c.WinDLL('kernel32')
    kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if snapshot == w.HANDLE(-1).value:
        return {}
    handle = w.HANDLE(snapshot)
    try:
        item = Entry(c.sizeof(Entry))
        parents = {}
        more = kernel.Process32FirstW(handle, c.byref(item))
        while more:
            if item.exe.casefold() == 'antigravity.exe':
                parents[item.pid] = item.parent
            more = kernel.Process32NextW(handle, c.byref(item))
        return parents
    finally:
        kernel.CloseHandle(handle)


def _ag_user32():
    import ctypes as c
    from ctypes import wintypes as w
    user = c.WinDLL('user32')
    user.GetForegroundWindow.restype = w.HWND
    user.GetWindowThreadProcessId.argtypes = (w.HWND, c.POINTER(w.DWORD))
    user.ShowWindowAsync.argtypes = (w.HWND, c.c_int)
    for fn in (user.IsIconic, user.IsWindow, user.IsWindowVisible, user.SetForegroundWindow):
        fn.argtypes = (w.HWND,)
    return user


def _watch_ag_focus(user, previous, pid, stop, deadline):
    """仅处理本次启动的第一个可见窗口。模型探测可能阻塞，独立等待，不阻塞提问。"""
    try:
        import ctypes as c
        from ctypes import wintypes as w
        deadline = min(deadline, time.monotonic() + 30)
        windows = []

        @c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def collect(hwnd, _):
            windows.append(hwnd)
            return True

        while not stop.is_set() and time.monotonic() < deadline:
            parents = _ag_process_parents()
            hosts = {pid}
            while children := {p for p, parent in parents.items() if parent in hosts} - hosts:
                hosts.update(children)
            hosts.intersection_update(parents)
            windows.clear()
            if hosts and user.EnumWindows(collect, 0):
                for hwnd in windows:
                    owner = w.DWORD()
                    if not user.GetWindowThreadProcessId(hwnd, c.byref(owner)) or owner.value not in hosts:
                        continue
                    front = user.GetForegroundWindow() == hwnd
                    if user.IsIconic(hwnd) or not (front or user.IsWindowVisible(hwnd)):
                        continue
                    if stop.is_set() or time.monotonic() >= deadline:
                        return
                    user.ShowWindowAsync(hwnd, 7)  # SW_SHOWMINNOACTIVE，不等窗口线程处理消息
                    if front and previous and user.IsWindow(previous) and user.GetForegroundWindow() == hwnd:
                        user.SetForegroundWindow(previous)
                    return  # 即使系统拒绝，也不再干预用户切回的窗口。
            stop.wait(min(.2, max(0, deadline - time.monotonic())))
    except Exception:
        pass  # 桌面不可访问时，启动与提问照常进行。


def _start_ag_app(component, remaining, *, background, stack, deadline):
    exe = ag_app_exe(component)
    if not exe:
        raise AgStartupError(code='missing')
    startup = user = None
    if IS_WIN and background:
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 7  # SW_SHOWMINNOACTIVE：请求最小化且不激活；应用可以自行改变窗口状态
    env = handoff_env()
    if startup:
        try:
            user = _ag_user32()
            previous = user.GetForegroundWindow() if user else None
        except Exception:
            user = None
    remaining()
    try:
        process = subprocess.Popen([exe], startupinfo=startup, cwd=os.path.dirname(exe), env=env,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=NO_WINDOW)
    except OSError as exc:
        raise AgStartupError(code='denied') from exc
    if user:
        try:
            stop = threading.Event()
            stack.callback(stop.set)
            threading.Thread(target=_watch_ag_focus, args=(user, previous, process.pid, stop, deadline),
                             name='ag-start-focus', daemon=True).start()
        except Exception:
            pass
    return process


def _ag_store_models(ps, models, at):
    if ps.get('ag_models_ts', 0) > at:
        return ps.get('ag_models')
    ps.update(ag_models=models, ag_models_ts=at)
    ps.pop('ag_models_retry_ts', None)
    _AG_CATALOG_FAILED.pop(PANEL_STATE, None)
    return models


def _ag_start_state(*, until=None, error=None, models=None, sampled=None):
    # 进度独立于额度缓存。只保存展示所需的信息，绝不保存 hub 或 RPC 响应原文。
    with edit_panel_state() as ps:
        ps['ag_status_ts'] = time.time()
        if error:
            # 界面恢复后仍让同一轮的等待者拿到原结果，避免再次拉起应用。
            failure = getattr(error, 'details', None) or {'error': str(error)}
            ps['ag_start'] = ps['ag_start_failure'] = dict(failure, finished=time.time(), until=time.time() + 60)
        elif until:
            ps['ag_start'] = {'until': until}
            ps['ag_needs_probe'] = True
        elif models is None:
            ps.pop('ag_start', None)
        else:
            ps.pop('ag_start', None)
            cached = ps.get('antigravity')
            if ps.pop('ag_needs_probe', False) or not isinstance(cached, dict) or not cached.get('running'):
                ps['ag_next_ts'] = ps['ag_checked_ts'] = 0
            ps['antigravity'] = dict(cached if isinstance(cached, dict) else {}, running=True, stuck=False)
            return _ag_store_models(ps, models, sampled or ps['ag_status_ts'])


def _ag_start_info(ps):
    start = ps.get('ag_start')
    if isinstance(start, dict) and type(start.get('until')) in (float, int) and start['until'] > time.time():
        return start
    return {}


def _ag_wait_ready(deadline, timeout, process, cancelled=None, initial=None):
    from http.client import HTTPException
    exited = False
    while time.monotonic() < deadline:
        _ag_check_cancel(cancelled)
        hub, initial = initial, None
        try:
            if hub is None:
                hub = ag_hub(deadline)
            left = deadline - time.monotonic()
            if left <= 0:
                break
            _ag_check_cancel(cancelled)
            sampled = time.time()
            data = ag_rpc('GetCascadeModelConfigData', {}, hub, timeout=min(5, left), deadline=deadline)
            rows = data.get('clientModelConfigs') if isinstance(data, dict) else None
            if isinstance(rows, list):
                models = ag_capabilities(row.get('label') for row in rows if isinstance(row, dict))
                if models and time.monotonic() < deadline:
                    return hub, models, sampled
        except _AgCancelled:
            raise
        except AgStuck:
            hub = {}  # 已确认语言服务进程仍在，不能仅凭桌面进程枚举断言宿主消失。
        except (CouncilError, OSError, HTTPException):
            pass  # 新进程可能已开始监听，但模型服务还未初始化。
        _ag_check_cancel(cancelled)
        code = process.poll() if process else None
        if hub is None and (process is None or code is not None) and ag_app_running() is False:
            if exited:
                if process is None:
                    raise AgStartupError(code='offline')
                raise AgStartupError(code='exit', value=code)
            exited = True  # 单实例启动器可能先退出，短暂等待接替它的宿主。
        else:
            exited = False
        pause = max(0, min(.25 if exited else 1, deadline - time.monotonic()))
        (cancelled.wait if cancelled is not None else time.sleep)(pause)
    raise timeout


def ensure_ag_ready(cfg, on_starting=None, cancelled=None, *, preselected=False, background=False):
    """只共享启动动作。等待者、交接和每个实际席位都取自己这次确认的模型清单。"""
    auto = cfg.get('antigravity', {}).get('auto_start', True) is True
    seconds = ag_start_timeout(cfg)
    began, deadline = time.time(), time.monotonic() + seconds
    lang = (cfg.get('panel') or {}).get('lang', 'zh')
    timeout = AgStartupError(code='timeout', value=seconds, lang=lang)

    def remaining():
        _ag_check_cancel(cancelled)
        left = deadline - time.monotonic()
        if left <= 0:
            raise timeout
        return left

    with ExitStack() as updates, ExitStack() as stack:
        waiting = False
        def show_starting():
            nonlocal waiting
            if not waiting:
                waiting = True
                if on_starting:
                    updates.callback(on_starting, False)
                    on_starting(began + seconds)
                else:
                    write_panel()
                    if ensure_taskbar():
                        _refresh_taskbar()
                        updates.callback(_refresh_taskbar)
                    updates.callback(write_panel)

        while True:
            remaining()
            try:
                stack.enter_context(file_lock(os.fspath(PANEL_STATE) + '.ag.lock', wait=False))
                break
            except TopicBusy:
                show_starting()
                (cancelled.wait if cancelled is not None else time.sleep)(min(.25, remaining()))

        ps = _aux_object(PANEL_STATE, repair=False)
        previous = _ag_start_info(ps)
        failure = ps.get('ag_start_failure') or previous
        hub = None
        try:
            hub = ag_hub(deadline)
        except CouncilError as exc:
            if not auto:
                raise
            running = isinstance(exc, AgStuck) or ag_app_running()
            if not running and waiting and failure.get('finished', 0) >= began:
                raise AgStartupError(failure.get('error'), code=failure.get('start_error_code'),
                                     value=failure.get('start_error_value'), lang=lang)
        else:
            running = True
            # 低层适配器传入的是已选定的模型，正常热调用无需再次发现。
            if preselected and not waiting and not previous and not ps.get('ag_needs_probe'):
                return hub, False

        try:
            remaining()
            component = ag_exe(cfg, remaining=remaining)
            remaining()
            if hub is None or waiting or previous or ps.get('ag_needs_probe'):
                _ag_start_state(until=began + seconds)
                show_starting()
            process = None if running else _start_ag_app(
                component, remaining, background=background and running is False, stack=stack, deadline=deadline)
            hub, rows, sampled = _ag_wait_ready(deadline, timeout, process, cancelled, hub)
            remaining()
            fresh = _ag_start_state(models=rows, sampled=sampled)
            # 仅在内存传递本次就绪结果，后续不再解析快捷方式或重新读取过期缓存。
            return dict(hub, _ag_component=component, _ag_models=fresh), waiting
        except _AgCancelled:
            _ag_start_state()
            raise
        except (OSError, CouncilError) as exc:
            _ag_start_state(error=exc)
            if not waiting:
                write_panel()
                if not on_starting and ensure_taskbar():
                    _refresh_taskbar()
            if isinstance(exc, AgStartupError):
                raise
            raise AgStartupError(str(exc)) from exc


def ag_alive(hub):
    return ag_process(hub.get('pid')) is not False and ag_port_open(hub.get('httpPort'))


def _ag_probe(req, timeout, deadline):
    # socket 的 timeout 只限制单次读。正文分块复核总预算，慢响应头或半个分块也由定时器中断。
    from http.client import HTTPConnection
    import socket
    stop = min(deadline, time.monotonic() + timeout)
    conn = HTTPConnection(req.host, timeout=timeout)
    try:
        conn.connect()
        sock = conn.sock
        def interrupt():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        timer = threading.Timer(max(0, stop - time.monotonic()), interrupt)
        timer.daemon = True
        timer.start()
        try:
            conn.request('POST', req.selector, req.data, dict(req.header_items()))
            with conn.getresponse() as response:
                if response.status != 200:
                    raise CouncilError(f'HTTP {response.status}')
                data = bytearray()
                while time.monotonic() < stop:
                    chunk = response.read1(65536)
                    if not chunk:
                        return json.loads(data.decode('utf-8') or '{}')
                    data.extend(chunk)
                raise TimeoutError()
        finally:
            timer.cancel()
    finally:
        conn.close()


def ag_rpc(method, body=None, hub=None, timeout=20, *, deadline=None):
    """直接调用 Antigravity 本机语言服务的接口（HTTP + JSON）。令牌只放在这次请求的请求头里。"""
    hub = hub or ag_hub()
    from urllib import request
    req = request.Request(
        f'http://127.0.0.1:{hub["httpPort"]}/exa.language_server_pb.LanguageServerService/{method}',
        data=json.dumps(body or {}, ensure_ascii=False).encode('utf-8'), method='POST',
        headers={'Content-Type': 'application/json', 'Connect-Protocol-Version': '1',
                 'x-codeium-csrf-token': str(hub['csrfToken'])})
    try:
        if deadline is not None:
            return _ag_probe(req, timeout, deadline)
        opener = request.build_opener(request.ProxyHandler({}))   # 本机地址，不走代理
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode('utf-8') or '{}')
    except urllib.error.HTTPError as e:
        raise CouncilError(f'Antigravity 接口 {method} 出错（HTTP {e.code}）：{e.read().decode("utf-8", "replace")[:300]}')
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise CouncilError(f'Antigravity 接口 {method} 无法访问：{e}')


def file_uri(path):
    p = os.path.abspath(path).replace('\\', '/')
    if re.match(r'^[A-Za-z]:/', p):
        return f'file:///{p[0].lower()}%3A' + urllib.parse.quote(p[2:])
    return 'file://' + urllib.parse.quote(p)


_AG_PROJECT = {}
_AG_PROJECT_LOCK = threading.Lock()


def ag_project_id(hub, log_path=None, root=None, *, cancelled=None):
    """有共享项目时按真实目录绑定；普通会商沿用配置的侧栏项目。宿主不可用时由提示词传递路径。"""
    name = (os.path.basename(root) or root) if root else str((load_cfg().get('antigravity') or {}).get('project') or '').strip()
    if not name:
        return None
    uri = file_uri(root) if root else None
    key = (hub.get('pid'), name, uri)
    deadline = time.monotonic() + 5
    def rpc(method, body):
        _ag_check_cancel(cancelled)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise CouncilError('ListProjects timeout')
        result = ag_rpc(method, body, hub, timeout=remaining)
        _ag_check_cancel(cancelled)
        return result
    if not _AG_PROJECT_LOCK.acquire(timeout=5):
        return None
    try:
        if key in _AG_PROJECT:
            return _AG_PROJECT[key]
        pid = None
        try:
            ids = [i for i in rpc('ListProjects', {}).get('projectIds') or [] if i != 'outside-of-project']
            projects = (rpc('ReadProjects', {'ids': ids}).get('projects') or []) if ids else []
            if root:
                found = [p for p in projects if p.get('id') and
                         [r.get('folderUri') for r in (p.get('projectResources') or {}).get('resources') or []] == [uri]]
            else:
                found = [p for p in projects if p.get('id') and p.get('name') == name]
            if found:
                pid = sorted(p['id'] for p in found)[0]
            else:
                folder = root or engine_cwd('antigravity')
                new = str(uuid.uuid4())
                rpc('CreateProject', {'project': {'id': new, 'name': name, 'isWorkspaceOnly': False,
                                                     'projectResources': {'resources': [{'folderUri': file_uri(folder)}]}}})
                if (rpc('ReadProject', {'id': new}).get('project') or {}).get('id') == new:
                    pid = new
        except _AgCancelled:
            raise
        except CouncilError as e:
            if log_path:
                append(log_path, f'[{now()}] 没能把对话放进 Antigravity 的"{name}"文件夹（照常提问）：{e}\n')
        if pid:
            _AG_PROJECT[key] = pid
        return pid
    finally:
        _AG_PROJECT_LOCK.release()


class AgStopped(CouncilError):
    """The previous delivery is known to have stopped."""


class AgNotStarted(AgStartupError):
    """The local agentapi client never started, so no host reconciliation is needed."""


def ag_cli(args, log_path=None, timeout=90, extra_env=None, *, cancelled=None, expected_hub=None):
    """运行 language_server.exe agentapi …，返回 (退出码, JSON 结果, hub)。"""
    try:
        hub, exe = ag_hub(), (expected_hub or {}).get('_ag_component') or ag_exe()
    except (OSError, CouncilError) as exc:
        raise AgNotStarted(code='missing' if isinstance(exc, AgStartupError) else 'offline') from exc
    if expected_hub is not None and any(hub.get(k) != expected_hub.get(k) for k in ('pid', 'httpPort', 'csrfToken')):
        raise AgNotStarted(code='offline')
    tok = str(hub['csrfToken'])
    env = child_env(False)
    env['ANTIGRAVITY_LS_ADDRESS'] = f'127.0.0.1:{hub["httpPort"]}'
    env['ANTIGRAVITY_CSRF_TOKEN'] = tok
    env.update(extra_env or {})
    t0 = time.time()
    try:
        # Own only this new RPC client. The existing Antigravity host is reached over HTTP.
        _ag_check_cancel(cancelled)
        code, out, err = run_proc([exe, 'agentapi', *args], '', None, env, timeout, None)
    except _ProcessNotCreated as e:
        raise AgNotStarted(f"{ag_start_message('cli')} {e}", code='cli') from e
    out = out.replace(tok, '<已隐去>')
    err = _redact_diagnostic(err.replace(tok, '<已隐去>'))
    if log_path:
        shown = [a if len(a) <= 100 else f'<提示词 {len(a)} 字>' for a in args]
        if shown and shown[0] in ('new-conversation', 'send-message'):
            shown[-1] = f'<提示词 {len(args[-1])} 字>'
        shown = ' '.join(shown).replace(tok, '<已隐去>')
        append(log_path, f'[{now()}] 命令：agentapi {shown}\n退出码 {code}，用时 {time.time() - t0:.1f} 秒\n'
                         f'--- 标准输出 ---\n{out[:2000]}\n--- 错误输出 ---\n{err[-2000:]}\n\n')
    try:
        j = json.loads(out[out.find('{'):]) if '{' in out else None
    except ValueError:
        j = None
    if not isinstance(j, dict):
        j = {'error': (err.strip() or out.strip() or f'退出码 {code}')[-600:]}
    return code, j, hub


def ag_error(j, hub=None):
    e = str((j or {}).get('error') or '没有返回结果')
    if 'Unauthenticated' in e or 'CSRF' in e:
        return 'Antigravity 拒绝了连接（令牌已失效，多半是 Antigravity 刚重启过）。请等几秒再试。'
    detail = _redact_diagnostic(e)[-600:]
    if 'Unavailable' in e or 'refused' in e or 'closed network connection' in e:
        if hub and ag_alive(hub):
            return ui_text('Antigravity 正忙，没有及时应答。', 'Antigravity is busy and did not respond in time.',
                           'Antigravity가 바빠 제때 응답하지 않았습니다.') + ' ' + detail
        return (ag_stuck() if hub and ag_process(hub.get('pid')) is True else AG_NOT_RUNNING) + ' ' + detail
    return 'Antigravity 返回错误：' + detail


def _step(r):
    try:
        return int(r.get('step_index', -1))
    except (TypeError, ValueError):
        return -1


def ag_rows(conv_id, cache=None):
    """Read appended bytes. A partial UTF-8/JSON line stays in the cursor until its newline."""
    cache = {} if cache is None else cache
    f = os.path.join(AG_DIR, 'brain', conv_id, '.system_generated', 'logs', 'transcript_full.jsonl')
    try:
        st = os.stat(f)
    except OSError:
        return None
    sig = (st.st_ino, st.st_size, st.st_mtime_ns)
    if cache.get('sig') == sig:
        return cache['rows']
    try:
        with open(f, 'rb') as fh:
            offset, tail = cache.get('offset', 0), cache.get('anchor', b'')
            fh.seek(offset - len(tail))
            if (st.st_size <= offset or st.st_ino != cache.get('ino') or fh.read(len(tail)) != tail):
                cache.clear()
                offset, tail = 0, b''
            fh.seek(offset)
            added = fh.read()
            offset = fh.tell()
    except OSError:
        return cache.get('rows')
    rows = cache.setdefault('rows', [])
    lines = (cache.get('partial', b'') + added).split(b'\n')
    cache.update(sig=sig, ino=st.st_ino, offset=offset, partial=lines.pop(), anchor=(tail + added)[-64:])
    for line in lines:
        try:
            r = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            continue
        if isinstance(r, dict):
            rows.append(r)
    return rows


def ag_usage(rows):
    u = {}
    for r in rows:
        if r.get('type') == 'PLANNER_RESPONSE':
            for k in ('input_tokens', 'output_tokens', 'cache_read_tokens'):
                if isinstance(r.get(k), int):
                    u[k] = u.get(k, 0) + r[k]
    return u


def ag_warnings(rows, own=()):
    """只读检查：列出对方本轮用过的、不在只读白名单里的工具（写文件、改文件、运行命令等）。
    own：这一轮自己的几个对话（主对话和它派出的子助手），它们之间互相捎话不用提醒。"""
    seen = []
    for r in rows:
        for tc in r.get('tool_calls') or []:
            if not isinstance(tc, dict) or tc.get('name') in AG_SAFE_TOOLS:
                continue
            if tc.get('name') == 'send_message' and isinstance(tc.get('args'), dict) and tc['args'].get('Recipient') in own:
                continue
            name = short_label(tc.get('name'))
            _, detail = _tool_activity(tc.get('name'), tc.get('args'))
            detail = short_label(detail)
            note = f'{name}（{detail}）' if detail and detail != name else name
            if note not in seen:
                seen.append(note)
    if not seen:
        return []
    return [ui_text('Antigravity 使用了只读白名单以外的工具，请核对其操作：',
                    'Antigravity used tools outside the read-only list. Check their actions: ',
                    'Antigravity가 읽기 전용 목록 밖의 도구를 사용했습니다. 동작을 확인하세요: ') + ' · '.join(seen)[:900]]


_AG_HELPER = re.compile(r'"conversationId":\s*"([0-9a-f-]{36})"')
_AG_FROM = re.compile(r'\[Message\] timestamp=\S+ sender=([0-9a-f-]{36})\b')


class _AgTurn:
    def __init__(self, before, marker):
        self.before, self.marker = before, marker
        self.start = None
        self.closed = False
        self.after = []
        self.last = None
        self.helpers = []      # 本轮派出去的子助手（对话编号）
        self.waiting = set()   # 其中还没回信的
        self.said = []         # 子助手回信之前说过的话

    @property
    def open(self):
        """它说了话，但还没说完：子助手没回信，或刚回信、它还没接着说。这句多半是“正在等子助手”，不是最终回答。"""
        return bool(self.waiting or self.said and self.last is None)

    def feed(self, rows, on_line=None, on_warning=None):
        for row in rows:
            kind = row.get('type')
            if self.closed:
                break
            if (self.start is None and kind in ('USER_INPUT', 'SYSTEM_MESSAGE') and _step(row) > self.before
                    and self.marker in str(row.get('content') or '').splitlines()):
                self.start = _step(row)
            elif self.start is not None and _step(row) > self.start:
                if kind == 'USER_INPUT':
                    self.closed = True
                    break
                if kind == 'SYSTEM_MESSAGE' and self.helpers:
                    back = set(_AG_FROM.findall(str(row.get('content') or ''))).intersection(self.helpers)
                    if back:   # 子助手回信了：它一定会接着说，前面那句先收着
                        self.waiting -= back
                        text = self._text()[1]
                        if text:
                            self.said.append(text)
                        self.last = None
                if kind not in ('SYSTEM_MESSAGE', 'CHECKPOINT'):
                    if kind == 'GENERIC' and 'Created the following subagent' in str(row.get('content') or ''):
                        for helper in _AG_HELPER.findall(row['content']):
                            if helper not in self.helpers:
                                self.helpers.append(helper)
                                self.waiting.add(helper)
                    self.last = row
                    self.after.append(row)
                    if on_line:
                        on_line(row)
                    if on_warning:
                        for warning in ag_warnings([row], self.helpers):
                            on_warning(warning)

    def _text(self):
        last = self.last or {}
        if last.get('type') == 'PLANNER_RESPONSE' and not last.get('tool_calls'):
            return str(last.get('status') or '').upper(), str(last.get('content') or '').strip()
        return '', ''

    def result(self):
        status, text = self._text()
        if not self.said:
            return status, text
        if self.last is None:
            return 'DONE', max(self.said, key=len)
        if not text:
            return status, text
        # 回信之后只补一句短的（“子助手确认无误”），前面那段长的才是正文：一起交回，不能丢
        return status, '\n\n'.join([t for t in self.said if len(t) > len(text)] + [text])


def ag_helper_rows(turn):
    """本轮派出去的子助手各自的记录：它们用了什么工具、多少用量，也算在这次提问里。"""
    return [row for helper in turn.helpers for row in ag_rows(helper, {}) or []]


def _ag_log_sigs(helpers):
    out = []
    for helper in helpers:
        try:
            st = os.stat(os.path.join(AG_DIR, 'brain', helper, '.system_generated', 'logs', 'transcript_full.jsonl'))
            out.append((st.st_size, st.st_mtime_ns))
        except OSError:
            out.append(None)
    return out


def _ag_answer(turn, conv_id):
    """(用量, 提醒)，连子助手的一起算；没等到最后就交回的，要说明白。"""
    rows = turn.after + ag_helper_rows(turn)
    notes = ag_warnings(rows, (conv_id, *turn.helpers))
    if turn.open:
        notes.append(ui_text('Antigravity 派出的子助手没有回信，这可能不是它的最终回答。',
                             'A helper that Antigravity started never reported back, so this may not be its final answer.',
                             'Antigravity가 보낸 보조 에이전트의 답이 오지 않아 최종 답변이 아닐 수 있습니다.'))
    return ag_usage(rows), notes


_AG_THIRD = re.compile('claude|gpt', re.I)   # Antigravity 里这两家的模型另算一组额度，其余都算 Gemini 那组


def ag_quota_out(hub, model):
    """这个模型所在的那组额度用完了没有：用完了返回一句说明（带恢复时间），没用完或读不到返回空。"""
    ours = not _AG_THIRD.search(str(model or ''))
    try:
        groups = (ag_rpc('RetrieveUserQuotaSummary', {}, hub, timeout=5).get('response') or {}).get('groups') or []
    except CouncilError:
        return ''
    out = {}
    for b in (b for g in groups if isinstance(g, dict) for b in g.get('buckets') or [] if isinstance(b, dict)):
        kind = {'gemini-5h': 0, 'gemini-weekly': 1, '3p-5h': 0, '3p-weekly': 1}.get(b.get('bucketId'))
        left, reset = b.get('remainingFraction'), _quota_time(b.get('resetTime'))
        if (kind is not None and b['bucketId'].startswith('gemini') == ours and type(left) in (int, float) and left <= 0
                and (reset is None or reset > time.time())):
            out[kind] = reset
    if not out:
        return ''
    kind = max(out)   # 两种都用完时，等的是更久的那个
    who = ui_text('Antigravity 的', 'Antigravity is out of its ', 'Antigravity의 ') if ours else ui_text(
        'Antigravity 里 Claude 和 GPT 模型的', 'Antigravity is out of its Claude and GPT ', 'Antigravity의 Claude·GPT 모델 ')
    text = who + (ui_text('周额度用完了', 'weekly limit', '주간 한도를 모두 썼습니다') if kind else
                  ui_text(' 5 小时额度用完了', '5-hour limit', '5시간 한도를 모두 썼습니다'))
    if out[kind] is None:
        return text + ui_text('。', '.', '.')
    at = dt.datetime.fromtimestamp(out[kind])
    when = f'{at:%H:%M}' if at.date() == dt.date.today() else ui_text(
        f'{at.month}月{at.day}日 {at:%H:%M}', f'{at:%b} {at.day}, {at:%H:%M}', f'{at.month}월 {at.day}일 {at:%H:%M}')
    return text + ui_text(f'，{when} 恢复。', f'. It resets at {when}.', f'. {when}에 초기화됩니다.')


def _ag_low(model):
    """上次读到的额度是不是快没了（只看本机缓存，不联网）。Claude、GPT 那一组缓存里没有，每次都再看一眼。"""
    if _AG_THIRD.search(str(model or '')):
        return True
    seen = _aux_object(PANEL_STATE).get('antigravity')
    seen = seen if isinstance(seen, dict) else {}
    left = [float(seen[k]) for k in ('five_hour', 'weekly') if type(seen.get(k)) in (int, float)]
    return bool(left) and min(left) <= .02


def ag_wait(conv_id, before, hub, timeout, idle_limit, marker, on_line=None, on_warning=None, model=None, on_progress=None):
    """Only responses after this delivery's marker and before the next user message belong to us."""
    t0 = last_change = last_alive = asked_quota = time.monotonic()
    cache, seen, previous, index = {}, None, None, 0
    turn = _AgTurn(before, marker)
    while True:
        rows = ag_rows(conv_id, cache)
        t = time.monotonic()
        if rows is not None:
            if rows is not previous:
                previous, index = rows, 0
                turn = _AgTurn(before, marker)
            turn.feed(rows[index:], on_line, on_warning)
            index = len(rows)
        sig = [cache.get('sig'), *_ag_log_sigs(turn.helpers)]   # 子助手在干活，也算有进展
        if sig != seen:
            seen, last_change = sig, t
        status, text = turn.result()
        quiet = t - last_change
        if status == 'DONE' and text and (turn.closed or quiet >= (AG_HELPER_QUIET if turn.open else AG_SETTLE)):
            return text, *_ag_answer(turn, conv_id)
        if turn.closed and not (status == 'DONE' and text):
            # 本轮后面已经出现别的用户消息（多半是用户自己在对话里说了话），本轮不会再有回答：不要干等到超时
            raise AgStopped(ui_text('Antigravity 这一轮被对话里的新消息打断，没有给出回答。', 'Antigravity turn was interrupted by a new message in the conversation and has no answer.',
                                    'Antigravity의 이번 응답은 대화에 올라온 새 메시지로 중단되어 답변이 없습니다.') + f' ({conv_id})')
        if quiet >= 20 and (status in ('ERROR', 'CANCELED', 'CANCELLED') or (status == 'DONE' and not text)):
            raise AgStopped(f'Antigravity 这一轮没有给出回答（状态：{status}）。对话编号：{conv_id}')
        if turn.start is None and t - t0 > 180:
            raise CouncilError(f'Antigravity 收到了请求，但 3 分钟内一直没有开始处理（对话 {conv_id}）。'
                               '请看看 Antigravity 窗口是否正常、是否已登录 Google 账号，然后重试。')
        if t - t0 > timeout:
            raise CouncilError(f'Antigravity 超过 {timeout} 秒还没答完，已停止等待。对话 {conv_id} 可能仍在 Antigravity 里运行，'
                               '可以在它的 Agent Manager 里查看。')
        if model and quiet >= AG_QUOTA_QUIET and t - asked_quota >= AG_QUOTA_QUIET:
            # 额度用完时它停在半路，日志里什么也不写：别干等到超时。最后一段回答可能正在写，多等几分钟再下结论
            asked_quota, out = t, ag_quota_out(hub, model)
            if out and quiet >= AG_QUOTA_STOP:
                raise AgStopped(out)
            if out and on_progress:
                on_progress(out)
        if t - last_change > idle_limit:
            raise CouncilError(f'Antigravity 已经 {idle_limit} 秒没有任何进展，已停止等待（对话 {conv_id}）。'
                               '请在 Antigravity 的 Agent Manager 里看看：是不是在等你确认某个操作，或者额度用完了。')
        if t - last_alive > 15:
            last_alive = t
            if not ag_alive(hub):
                raise CouncilError(ui_text('Antigravity 已关闭，原请求待核对。', 'Antigravity closed. Check the previous request.',
                                           'Antigravity가 종료되었습니다. 이전 요청을 확인하세요.') + f' ({conv_id})')
        time.sleep(1 if t - t0 < 60 else 2)


EFFORT_ORDER = ('minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra')
AG_EFFORT_SUFFIX = re.compile(r'-(low|medium|high|xhigh|max)$', re.I)


def ag_model_pair(model, effort=None):
    suffix = AG_EFFORT_SUFFIX.search(model) if isinstance(model, str) else None
    return (model[:suffix.start()], effort or suffix[1].lower()) if suffix else (model, effort)


def normalize_ag_presets(section):
    section = dict(section)
    for key, level in (('model', 'effort'), ('strong_model', 'strong_effort')):
        model, effort = ag_model_pair(section.get(key), section.get(level))
        if model != section.get(key):
            section[key], section[level] = model, effort
    return section


def ag_model_id(model, effort=None):
    """agentapi expects the slug of the complete native label, including any effort."""
    slug = model or 'gemini-4-hydrogen'
    if effort in EFFORT_ORDER and not AG_EFFORT_SUFFIX.search(slug):
        return f'{slug}-{effort}'
    return slug


def windows_cmd_units(args):
    return len(subprocess.list2cmdline(args).encode('utf-16-le')) // 2 + 1


def pending_ag_conversation(pending, lang):
    """A new conversation can be accepted before agentapi returns its ID. Match our first turn."""
    marker = f'[council-turn {pending["turn"]}]'
    pattern = os.path.join(AG_DIR, 'brain', '*', '.system_generated', 'logs', 'transcript_full.jsonl')
    for path in glob.iglob(pattern):
        try:
            if os.path.getmtime(path) + 2 < pending.get('sent_at', 0):
                continue
            with open(path, 'rb') as f:
                for line in f:
                    row = json.loads(line)
                    if isinstance(row, dict) and row.get('type') in ('USER_INPUT', 'SYSTEM_MESSAGE'):
                        if str(row.get('content') or '').splitlines()[:2] == [AG_READONLY, marker]:
                            return os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(path))))
                        if row['type'] == 'USER_INPUT':
                            break
        except (OSError, ValueError):
            continue
    raise CouncilError({'en': 'Previous Antigravity delivery is unconfirmed. No new message was sent.',
                        'ko': '이전 Antigravity 요청의 수신 여부를 확인할 수 없어 새 메시지를 보내지 않았습니다.'}.get(
                            lang, 'Antigravity 原请求尚未确认受理，本次没有重复投递。'))


def _same_panel_question(original, prompt):
    # 文本框统一换行，提交时裁掉两端空白；核对请求键仍用派发时的原文。
    return original.strip().replace('\r\n', '\n') == prompt.strip().replace('\r\n', '\n')


def _ag_request_key(scope, seat, number, question):
    raw = json.dumps([scope, seat, number, question], ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def check_ag_pending(conv_id, pending, rows, cache, lang, hub, digest, request_key=None):
    old = _AgTurn(pending['before'], f'[council-turn {pending["turn"]}]')
    if rows is not None:
        old.feed(rows)
    status, answer = old.result()
    restarted = pending.get('host_pid') and hub.get('pid') and pending['host_pid'] != hub['pid']
    if old.open:   # 子助手还没回信：这句不是最终回答，对方换过进程也不能拿它当答案
        changed = max([cache['sig'][2] if cache.get('sig') else 0, *(x[1] for x in _ag_log_sigs(old.helpers) if x)])
        restarted, stable = False, time.time() - changed / 1e9 >= AG_HELPER_QUIET
    else:
        stable = AG_SETTLE == 0 or cache.get('sig') and time.time() - cache['sig'][2] / 1e9 >= AG_SETTLE
    same = (pending['request_key'] == request_key if pending.get('request_key')
            else pending.get('prompt_sha') == digest)
    if status == 'DONE' and answer and (old.closed or restarted or stable):
        if same:
            usage, notes = _ag_answer(old, conv_id)
            return dict(text=answer, session_id=conv_id, usage=usage, warnings=notes)
        # 有请求键的话题必须先归档旧回答，不能在这里放行覆盖。
        if not request_key:
            return
    if status in ('ERROR', 'CANCELED', 'CANCELLED') or old.closed and not request_key and not same:
        return
    msg = {'en': 'The previous Antigravity turn has no confirmed end. No new message was sent.',
           'ko': '이전 Antigravity 응답의 종료를 확인할 수 없어 새 메시지를 보내지 않았습니다.'}.get(
               lang, 'Antigravity 上一轮还在进行，本次没有重复投递。')
    raise CouncilError(f'{msg} ({conv_id})')


def _ag_model_fetch_failed(result):
    return 'failed to fetch available models' in str(result.get('error', '')).lower()


def _ag_rejected(result):
    # 对方明确拒收，或连接根本没建立（拒绝连接、令牌无效）：这条消息没有送到，票据可以清掉，重试不会重复
    return bool(re.search(r'\b(?:quota (?:exceeded|exhausted)|resource.?exhausted|invalid.?argument|'
                          r'(?:unknown|invalid|unsupported) model|model (?:not found|invalid)|'
                          r'(?:connection|actively) refused|unauthenticated|csrf)\b',
                          str(result.get('error', '')), re.I))


def ag_ticket_abandoned(ticket, conv_id, same_question):
    """这张还没有结论的票据，是不是已经等不到了？是就返回它的对话编号（可能是空串），否则返回 None。
    有凭据才放弃：本轮已经开始，而且 ① 后面出现了别的用户消息（被打断），② 承载它的 Antigravity 进程已经不在（关闭、重启、关机），
    或 ③ 记录文件长时间没有任何变化（卡住）；或者回执之后很久仍找不到本轮的标记，而且这次问的是另一个问题。
    同一个问题、没有任何凭据时从不放弃，免得重复投递。放弃后调用方另开新对话：对方旧的那一轮哪怕还会继续写，也写在旧对话里，不会和新回答混在一起。"""
    if not ticket.get('turn'):
        return None
    current = time.time()
    try:
        conv = conv_id or pending_ag_conversation(ticket, None)
    except CouncilError:
        conv = None
    if conv:
        cache = {}
        rows = ag_rows(conv, cache)
        old = _AgTurn(ticket.get('before', -1), f'[council-turn {ticket["turn"]}]')
        if rows is not None:
            old.feed(rows)
        status, answer = old.result()
        if status == 'DONE' and answer and not old.open or status in ('ERROR', 'CANCELED', 'CANCELLED'):
            return None   # 已有结论：照常放行或归档（只说了“在等子助手”不算结论）
        if old.start is not None:
            host = ticket.get('host_pid')
            if old.closed or host and ag_process(host) is False:
                return conv
            return conv if cache.get('sig') and current - cache['sig'][2] / 1e9 >= AG_QUIET_AFTER else None
    if not same_question and current - (ticket.get('sent_at') or current) >= AG_ORPHAN_AFTER:
        return conv or ''
    return None


def _release_ag_ticket(jp, engine, ticket, conv):
    """放弃等不到的票据：它的对话记进 previous，这个话题之后在新对话里继续（带上话题前情）。其余内容不动。"""
    with topic_meta_lock(jp):
        fresh = require_topic(jp)
        current = fresh['sessions'].get(engine) or {}
        if current.get('pending') == ticket:
            previous = list(current.get('previous') or [])
            for old in (current.get('id'), conv):
                if old and old not in previous:
                    previous.append(old)
            if previous:
                fresh['sessions'][engine] = {'previous': previous}
            else:
                fresh['sessions'].pop(engine, None)
            save_topic(jp, fresh)
        return fresh


def call_antigravity(prompt, model, conv_id=None, timeout=1800, log_path=None, title=None, effort=None,
                     on_line=None, pending=None, on_pending=None, on_warning=None, project_root=None, on_progress=None,
                     on_starting=None, ready_hub=None, request_key=None):
    """问 Antigravity。conv_id 为空就新建对话，否则在原对话里追问（对方记得上下文）。每条消息都加只读前缀。"""
    cfg = load_cfg()
    c = cfg.get('antigravity') or {}
    lang = (cfg.get('panel') or {}).get('lang')
    idle = int(c.get('idle_timeout_seconds') or 900)
    turn_id = uuid.uuid4().hex
    digest = hashlib.sha256(prompt.encode('utf-8')).hexdigest()
    if pending and not conv_id:
        conv_id = pending_ag_conversation(pending, lang)
    marker = f'[council-turn {turn_id}]'
    preamble = f'{AG_READONLY}\n{marker}\n\n'
    if project_root and str(project_root) not in prompt:
        project = {'en': 'Shared project (read only)', 'ko': '공유 프로젝트 (읽기 전용)'}.get(lang, '共同项目（只读）')
        prompt = f'{project} · {project_root}\n\n' + prompt
    body = preamble + prompt
    hub = ready_hub
    if hub is None:
        hub, started = ensure_ag_ready(cfg, on_starting, preselected=True, background=True)
        if started and not conv_id:
            job = dict(prompt=prompt, target=dict(model=model, effort=effort))
            choice = _model_choice('antigravity', job, cfg, {}, rows=hub['_ag_models'])
            model, effort = choice['model'], choice['effort']
    model = ag_model_id(model, effort)
    args = (['send-message', conv_id] if conv_id else
            ['new-conversation', f'--model={model}'] + ([f'--title={title}'] if title else []))
    if windows_cmd_units([hub.get('_ag_component') or ag_exe(), 'agentapi', *args, body]) > AG_CMDLINE_LIMIT:
        folder = os.path.dirname(os.path.abspath(log_path)) if log_path else WORK_DIR
        os.makedirs(folder, exist_ok=True)
        pf = os.path.join(folder, f'Antigravity提示词_{dt.datetime.now():%H%M%S}_{uuid.uuid4().hex[:4]}.md')
        wtext(pf, prompt)
        body = (f'{preamble}这一轮的完整内容较长（约 {len(prompt)} 字），保存在本机文件：\n{pf}\n'
                '请先用读取文件的工具把它从第一行到最后一行完整读完（只读；分段读取，直到读完为止），'
                '再严格按其中的要求，直接在对话里给出完整回答。')
    expected_hub = hub
    if conv_id:
        code, j, hub = ag_cli(['get-conversation-metadata', conv_id], log_path, expected_hub=expected_hub)
        if 'error' in j:
            if re.search(r'NotFound|not.found', str(j['error'])):
                raise CouncilError(f'这个话题原来的 Antigravity 对话已经找不到了（{conv_id}，可能在 Antigravity 里被删除了）。'
                                   '请换一个新的话题名再问。')
            raise CouncilError(ag_error(j, hub))
        cache = {}
        rows = ag_rows(conv_id, cache)
        if pending:
            recovered = check_ag_pending(conv_id, pending, rows, cache, lang, hub, digest, request_key)
            if recovered:
                return recovered
        before = max((_step(r) for r in rows or []), default=-1)
    else:
        before = -1
        proj = ag_project_id(hub, log_path, project_root)
    out = _ag_low(model) and ag_quota_out(hub, model)
    if out:
        raise CouncilError(out)   # 发过去也只会停在半路：直接说明几点恢复
    ticket = {'turn': turn_id, 'before': before, 'sent_at': time.time(), 'delivery': 'unknown'}
    ticket.update(prompt_sha=digest, host_pid=hub.get('pid'))
    if request_key:
        ticket['request_key'] = request_key
    if on_pending:
        on_pending(conv_id, ticket)
    try:
        if conv_id:
            code, j, hub = ag_cli([*args, body], log_path, expected_hub=expected_hub)
        else:
            for delay in (2, 5, 10, None):
                code, j, hub = ag_cli([*args, body], log_path, expected_hub=expected_hub,
                                      extra_env={'ANTIGRAVITY_PROJECT_ID': proj} if proj else None)
                created = ((j.get('response') or {}).get('newConversation') or {}).get('conversationId')
                if created or not _ag_model_fetch_failed(j):
                    break
                if delay is None or not ag_alive(hub):
                    raise AgNotStarted(ag_error(j, hub))
                if on_progress:
                    on_progress(ui_text(f'正在重试获取模型，等待 {delay} 秒', f'Retrying model discovery in {delay}s',
                                        f'{delay}초 후 모델 목록을 다시 요청합니다'))
                time.sleep(delay)
    except AgNotStarted:
        if on_pending:
            on_pending(conv_id, None)
        raise
    if conv_id:
        if not (j.get('response') or {}).get('sendMessage'):
            if on_pending and _ag_rejected(j):
                on_pending(conv_id, None)
            raise CouncilError(ag_error(j, hub))
    else:
        conv_id = ((j.get('response') or {}).get('newConversation') or {}).get('conversationId')
        if not conv_id:
            if on_pending and _ag_rejected(j):
                on_pending(None, None)
            raise CouncilError('Antigravity 没能新建对话。' + ag_error(j, hub))
    if on_pending:
        on_pending(conv_id, dict(ticket, delivery='accepted'))
    if 'error' in j:
        raise CouncilError(ag_error(j, hub))
    try:
        text, usage, warns = ag_wait(conv_id, before, hub, timeout, idle, marker, on_line, on_warning, model, on_progress)
    except AgStopped:
        if on_pending:
            on_pending(conv_id, None)
        raise
    if log_path:
        append(log_path, f'[{now()}] Antigravity 对话 {conv_id} 已回答（{len(text)} 字）\n' + ''.join(f'⚠ {w}\n' for w in warns) + '\n')
    return {'text': text, 'session_id': conv_id, 'usage': usage, 'warnings': warns}


def ag_status():
    """自检用：(是否正在运行, 版本或原因)。"""
    try:
        ag_exe()
        hub = ag_hub()
        return True, str(hub.get('lsVersion') or '版本未知')
    except CouncilError as e:
        return False, str(e)


def call_mock(prompt, label):
    """模拟模型：只用于自检，不花额度。AI_COUNCIL_MOCK_DELAY 可调慢它，用来检查面板的"进行中"画面。"""
    time.sleep(float(os.environ.get('AI_COUNCIL_MOCK_DELAY') or 0.2))
    m = re.search(r'第 (\d+) 轮', prompt)
    r = int(m.group(1)) if m else 0
    if '中立的会商主持人' in prompt:
        return {'text': '一、结论摘要：模拟主持人总结。\n七、主持人判断：模拟。', 'session_id': None, 'usage': {}}
    state = '无实质分歧' if r >= 2 else '仍有分歧：示例要点'
    text = (f'一、结论：这是{label}的模拟回答（第 {r} 轮）。[推断]\n二、理由：用于检查流程。\n'
            f'【分歧状态】{state}\n【参考文献】\nVaswani A., 2017, Attention Is All You Need, NeurIPS, 无\n')
    return {'text': text, 'session_id': 'mock-' + uuid.uuid4().hex[:8], 'usage': {}}


def valid_model(value):
    return isinstance(value, str) and bool(re.fullmatch(r'[^\W_][\w./:\[\]-]{0,127}', value))


# Related words express one signal, regardless of how many synonyms appear.
_HEAVY_TASKS = (
    (r'审查|审稿|审阅|评审|\breview(?:ing)?\b|검토|심사|리뷰', ('要求审查', 'review', '검토 요청')),
    (r'调试|排错|修复|\b(?:debug(?:ging)?|bugs?)\b|디버[깅그]|버그', ('调试问题', 'debugging', '디버깅')),
    (r'证明|推导|\b(?:prove|proof|derive|derivation)\b|증명|유도', ('证明或推导', 'proof or derivation', '증명 또는 유도')),
    (r'设计|架构|重构|\b(?:design|architecture|refactor(?:ing)?)\b|설계|아키텍처|리팩[터토]링', ('设计或重构', 'design or refactoring', '설계 또는 리팩터링')),
    (r'方案|对比|比较|分析|\b(?:plan|compare|comparison|analy[sz]e|analysis)\b|방안|비교|분석', ('方案或分析', 'planning or analysis', '방안 또는 분석')),
    (r'安全|漏洞|\b(?:security|vulnerabilit(?:y|ies))\b|보안|취약점', ('安全检查', 'security checks', '보안 점검')),
)
_LIGHT_TASK = re.compile(r'查询|翻译|润色|改格式|格式化|总结|概括|列出|是什么|查一下|'
                         r'\b(?:look up|translate|polish|reformat|format|summari[sz]e|list|what (?:is|are))\b|'
                         r'조회|번역|다듬|다듬어|서식|형식|요약|나열|목록|무엇|뭐야', re.I)
_CODE_TASK = re.compile(_HEAVY_TASKS[0][0] + '|' + _HEAVY_TASKS[1][0] +
                        r'|改代码|修改代码|改写代码|\b(?:edit|change|modify|fix) (?:the |this )?code\b|코드.{0,4}수정', re.I)
TIERS = ('light', 'regular', 'heavy', 'very_heavy')
_AUTO_EFFORT = ('low', 'medium', 'high', {'codex': 'max', 'claude': 'xhigh', 'antigravity': 'xhigh'})


def choice_context(job, cfg):
    """Take one read-only snapshot for all seats. Quota lookups never contact a provider."""
    prompt = job.get('prompt') or job.get('question') or ''
    project = job.get('project')
    if project is None and _CODE_TASK.search(prompt):
        root = project_root(job, cfg)
        if root and os.path.exists(os.path.join(root, '.git')):
            try:
                changed = subprocess.run([git_program(), '--no-optional-locks', '-C', root, '-c', 'core.fsmonitor=false',
                                          'status', '--porcelain=v1'], capture_output=True, check=True, timeout=2,
                                         creationflags=NO_WINDOW)
                project = {'dirty': bool(changed.stdout.strip())}
            except (OSError, subprocess.SubprocessError):
                pass
    at = time.time()
    state = _aux_object(PANEL_STATE, repair=False)
    live = state.get('claude_live') or {}
    scope = _claude_quota_scope(_claude_profile(cfg))
    live = live if isinstance(live, dict) and scope and live.get('scope') == scope else {}
    account = live.get('account_id') or live.get('account')
    desk = claude_plan_usage() or {}
    samples = [s for s in desk.get('samples', [desk]) if isinstance(s, dict) and account
               and (s.get('account_id') or s.get('account')) == account]
    readings = dict(state, claude_live=live, claude_quota={'samples': samples})
    return dict(job, project=project), quota_view(readings, at, raw=True)


def choice_tier(engine, job, quota):
    prompt = (job.get('prompt') or job.get('question') or '').strip()
    files, dirs = len(job.get('files') or []), len(job.get('dirs') or [])
    signals = [words for pattern, words in _HEAVY_TASKS if re.search(pattern, prompt, re.I)]
    if files:
        signals.append((f'附了 {files} 个文件', f'{files} attached file(s)', f'첨부 파일 {files}개'))
    if dirs:
        signals.append((f'附了 {dirs} 个目录', f'{dirs} attached folder(s)', f'첨부 폴더 {dirs}개'))
    if (job.get('project') or {}).get('dirty') and _CODE_TASK.search(prompt):
        signals.append(('项目有未提交改动', 'uncommitted project changes', '커밋 전 프로젝트 변경 사항'))
    seat = job.get('role')
    if len(prompt) >= 6000:
        signals.append(('长问题', 'long question', '긴 질문'))
    if seat == 'moderator':
        signals.append(('辩论主持', 'moderating a debate', '토론 진행'))
    light = len(prompt) <= 200 and _LIGHT_TASK.search(prompt)
    # 只靠关键词最多到「重」：一个几行的小文件同时写了「审查」「bug」，不值得加强模型的最高档。
    # 升到「很重」要材料真的多（附了目录，或附件合计约 2 万字节以上）且至少两类重活信号。
    keywords = sum(1 for pattern, _ in _HEAVY_TASKS if re.search(pattern, prompt, re.I))
    size = 0
    for path in job.get('files') or []:
        try:
            size += os.path.getsize(path)
        except (OSError, TypeError, ValueError):
            pass
    big = dirs > 0 or size >= 20000
    if len(prompt) >= 6000 or files + dirs >= 4 or seat == 'moderator' or (big and keywords + bool(files or dirs) >= 2):
        level = 3
    elif signals:
        level = 2
    elif seat == 'debater':
        level = 1
        signals.append(('辩论席位', 'debate seat', '토론 참여'))
    elif light:
        level = 0
        signals.append(('简短查询或文字处理', 'short lookup or text edit', '짧은 조회 또는 문장 편집'))
    else:
        level = 1
        signals.append(('常规问题', 'standard question', '일반 질문'))
    at = time.time()
    usage = max((w['used'] for w in (quota or {}).get(engine, []) if w.get('k') in ('five_hour', 'weekly')
                 and type(w.get('used')) in (int, float) and 0 <= w['used'] <= 100
                 and min(w.get('stale_at', float('inf')), w.get('gone_at', float('inf'))) > at), default=0)
    if usage >= 90:
        light = usage >= 97
        level = 0 if light else max(0, level - 1)
        usage = round(usage)
        if light:
            signals.append((f'额度已用 {usage:g}%，按轻量处理', f'{usage:g}% used, light tier', f'할당량 {usage:g}% 사용, 가벼운 단계 적용'))
        else:
            signals.append((f'额度已用 {usage:g}%，降低一档', f'{usage:g}% used, one tier lower', f'할당량 {usage:g}% 사용, 한 단계 낮춤'))
    return level, signals


_ORDINARY_EFFORTS = ('minimal', 'low', 'medium', 'high', 'xhigh', 'max')
_PERSISTENT = ('持续执行', 'Persistent', '지속 실행')


def call_limit(cfg, effort):
    return cfg['limits']['call_timeout_seconds'] * {'ultra': 2, 'persistent': 4}.get(effort, 1)


def nearest_effort(request, row, automatic=False):
    levels = row['efforts']
    if automatic or request not in levels:
        levels = [v for v in levels if v in _ORDINARY_EFFORTS]
        if request == 'persistent':
            request = 'max'
    if not levels or request in levels:
        return request if levels else None
    if request not in EFFORT_ORDER:
        return row['default_effort'] if row['default_effort'] in levels else levels[0]
    ranked = [v for v in levels if v in EFFORT_ORDER]
    return min(ranked, key=lambda v: (abs(EFFORT_ORDER.index(v) - EFFORT_ORDER.index(request)), EFFORT_ORDER.index(v))) if ranked else levels[0]


def _model_choice(engine, job, cfg, quota, rows=None):
    if rows is None:
        rows = model_capabilities(engine)
    if not rows:
        raise CouncilError(f'{engine} · 当前没有可用模型 / No available models / 사용 가능한 모델 없음')
    by_id = {r['id']: r for r in rows}
    recommended = {'claude': 'opus', 'antigravity': 'gemini-4-hydrogen'}.get(engine)
    default = by_id.get(recommended, rows[0])
    config = cfg.get(engine, {})
    target = job.get('target') or {}
    model = target.get('model') or config.get('model') or 'auto'
    effort = target.get('effort') or config.get('effort') or 'auto'
    if engine == 'antigravity':
        model, embedded = ag_model_pair(model, target.get('effort') if target.get('model') else config.get('effort'))
        effort = embedded or effort
    auto_model, auto_effort = model == 'auto', effort == 'auto'
    auto = auto_model or auto_effort
    tier, signals = choice_tier(engine, job, quota) if auto else (1, [])
    if auto_model:
        model = config.get('strong_model' if tier >= 2 or job.get('strong') else 'model')
        if not model or model == 'auto':
            model = default['id']
        elif engine == 'antigravity':
            model, _ = ag_model_pair(model)
    row = by_id.get(model) or unlisted_model(engine, model)
    if model not in by_id and not row['available']:
        row = default
    notices = []
    if row['id'] != model:
        label = row['label']
        notices.append((f'{model} 已下架，改用 {label}', f'{model} is retired, using {label}', f'{model} 제공 종료, {label} 사용'))
    if auto_effort:
        effort = _AUTO_EFFORT[tier] if tier < 3 else _AUTO_EFFORT[3][engine]
    if effort not in EFFORT_ORDER and effort not in row['efforts'] and not (engine == 'codex' and effort == 'persistent'):
        raise CouncilError('思考强度无效 / Invalid reasoning effort / 잘못된 추론 강도')
    used = nearest_effort(effort, row, auto_effort)
    label = row['label']
    if effort != used and (used or not auto_effort):
        requested = _PERSISTENT if effort == 'persistent' else (effort.title().replace('Xhigh', 'XHigh'),) * 3
        actual = used.title().replace('Xhigh', 'XHigh') if used else None
        notices.append((f'{label} 没有 {requested[0]}，改用 {actual}' if used else f'{label} 无独立强度档位',
                        f'{label} has no {requested[1]}, using {actual}' if used else f'{label} has no separate effort setting',
                        f'{label}에서 {requested[2]} 미지원, {actual} 사용' if used else f'{label}은 별도 강도를 지원하지 않음'))
    if used in ('ultra', 'persistent'):
        seconds = call_limit(cfg, used)
        notices.append((f'单次上限 {seconds} 秒', f'Time limit per call: {seconds} s', f'호출당 제한 시간 {seconds}초'))
    source = (job.get('origin') or {}).get('app') or job.get('source')
    if job.get('source') == '面板':
        source = '面板'
    actor = {'面板': ('面板用户', 'panel user', '패널 사용자'), '终端': ('终端', 'terminal', '터미널')}.get(source)
    if not actor:
        actor = (source,) * 3 if source else ('用户', 'user', '사용자')
    mode = (('加强模型', 'strong model', '강화 모델') if tier >= 2 or job.get('strong') else ('日常模型', 'daily model', '일상 모델')) if auto_model else ('指定模型', 'selected model', '지정 모델')
    reasons = {}
    for i, lang in enumerate(('zh', 'en', 'ko')):
        parts = []
        if auto:
            why = ', '.join(s[i] for s in signals)
            details = ' · '.join(x for x in (mode[i], label, _PERSISTENT[i] if used == 'persistent' else used) if x)
            parts.append(f'{("自动", "Auto", "자동")[i]} · {details} ({actor[i]}, {why})')
        parts.extend(n[i] for n in notices)
        reasons[lang] = ' · '.join(parts)
    lang = (cfg.get('panel') or {}).get('lang', 'zh')
    reason = reasons.get(lang, reasons['zh'])
    choice = dict(model=row['id'], effort=used)
    if auto:
        choice['auto'] = dict(model=row['id'], effort=used, tier=TIERS[tier], reason=reason)
    if auto or notices:
        choice.update(choice_note=reason, choice_i18n=reasons, requested=dict(model=target.get('model'), effort=target.get('effort')))
    return choice


def auto_choice(engine, job, cfg, quota):
    """Return the resolved native model, native effort (or None), and one localized reason."""
    choice = _model_choice(engine, job, cfg, quota)
    return choice['model'], choice['effort'], choice.get('choice_note', '')


def choice_lines(job):
    return [f"{WIN_NAMES.get(p.get('engine'), '')} · {p['choice_note']}"
            for seat in ('target', 'a', 'b', 'c', 'moderator') if (p := job.get(seat)) and p.get('choice_note')]


class Participant:
    """一位参与者：engine 为 codex / claude / antigravity / mock；spec 写法 codex[:模型[:思考强度]]、antigravity[:模型]。"""

    def __init__(self, spec, cfg, strong=False, backend=None, model=None, effort=None, web=False):
        parts = (spec or '').split(':')
        self.engine = norm_engine(parts[0])
        if self.engine not in ENGINES:
            raise CouncilError(f'不认识的模型：{spec}（可用：codex、claude、antigravity）')
        c = cfg.get(self.engine, {}) if self.engine != 'mock' else {}
        self.model = model if model is not None else (parts[1] if len(parts) > 1 and parts[1] else
                               (c.get('strong_model') if strong else c.get('model')))
        self.strong = strong
        self.effort = effort or (parts[2] if len(parts) > 2 and parts[2] else
                                 (c.get('strong_effort') if strong else c.get('effort')))
        if self.engine == 'antigravity':
            explicit = effort or (parts[2] if len(parts) > 2 else None)
            supplied_model = model is not None or len(parts) > 1 and parts[1]
            self.model, level = ag_model_pair(self.model, explicit if supplied_model else self.effort)
            self.effort = level or self.effort
        if len(parts) > 3 or (self.model is not None and not valid_model(self.model)):
            raise CouncilError('模型名格式不对 / Invalid model name / 잘못된 모델 이름')
        if self.effort is not None and (not isinstance(self.effort, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,31}', self.effort)):
            raise CouncilError('思考强度无效 / Invalid reasoning effort / 잘못된 추론 강도')
        self.backend = (backend or 'sub') if self.engine == 'claude' else None
        self.web = bool(web)
        self.session_id = None
        self.title = None   # 仅 Antigravity：新建对话时的标题，方便在它的 Agent Manager 里找到

    def selected(self, job, cfg, quota, role=None):
        target = self.to_dict()
        if self.engine == 'mock':
            return target
        if self.backend == 'relay':  # The relay has its own model IDs and bills the explicitly authorized pair.
            if self.effort not in EFFORTS['claude']:
                raise CouncilError('思考强度无效 / Invalid reasoning effort / 잘못된 추론 강도')
            return target
        rows = ag_catalog(False, probe=False) if self.engine == 'antigravity' else None
        context = dict(job, target=target, role=role, strong=self.strong)
        return dict(target, **_model_choice(self.engine, context, cfg, quota, rows=rows))

    def label(self):
        if self.engine == 'mock':
            return '模拟模型'
        if self.engine == 'antigravity':
            full = ag_model_id(self.model, self.effort)
            return f'Antigravity · {self.model} · {full[len(self.model) + 1:]}' if full != self.model else f'Antigravity · {self.model}'
        name = 'Codex' if self.engine == 'codex' else 'Claude'
        extra = '' if self.engine != 'claude' else ('（中转站）' if self.backend == 'relay' else '（订阅）')
        return ' · '.join(x for x in (name, self.model, self.effort) if x) + extra

    def to_dict(self):
        return {k: getattr(self, k) for k in ('engine', 'model', 'effort', 'backend', 'web', 'session_id')}

    @classmethod
    def from_dict(cls, d, cfg):
        p = cls(d['engine'], cfg, model=d.get('model'), effort=d.get('effort'), backend=d.get('backend'), web=d.get('web'))
        if 'effort' in d:
            p.effort = ag_model_pair(d.get('model'), d['effort'])[1] if p.engine == 'antigravity' else d['effort']
        p.session_id = d.get('session_id')
        return p

    def ask(self, prompt, *, cwd=None, dirs=(), persist=True, sandbox='read-only', timeout=1800, log_path=None):
        if self.engine == 'codex':
            r = call_codex(prompt, self.model, self.effort, self.session_id if persist else None, cwd, sandbox,
                           persist, timeout, log_path, getattr(self, 'on_line', None), hint=not getattr(self, 'raw', False))
        elif self.engine == 'claude':
            r = call_claude(prompt, self.model, self.effort, self.backend, self.session_id if persist else None,
                            cwd, dirs, persist, self.web, timeout, log_path, getattr(self, 'on_line', None))
        elif self.engine == 'antigravity':
            r = call_antigravity(prompt, self.model, self.session_id if persist else None, timeout, log_path, self.title,
                                 self.effort, getattr(self, 'on_line', None), getattr(self, 'pending', None),
                                 getattr(self, 'on_pending', None), getattr(self, 'on_warning', None),
                                 getattr(self, 'project_root', None), getattr(self, 'on_progress', None),
                                 on_starting=getattr(self, 'on_starting', None), ready_hub=getattr(self, 'ready_hub', None),
                                 request_key=getattr(self, 'request_key', None))
        else:
            r = call_mock(prompt, self.label())
        if persist and r.get('session_id'):
            self.session_id = r['session_id']
        return r


def check_relay(p, explicit):
    if p.engine == 'claude' and p.backend == 'relay' and not explicit:
        raise CouncilError('走中转站会按量计费：必须先问用户，由用户指定模型和思考强度'
                           '（ask 用 --model 与 --effort；debate 用 claude:模型:思考强度）。')


# ---------------------------------------------------------------- 话题（同一话题内续接上下文）
_TOPIC_TITLES = {}   # 话题文件路径 → ((修改时间, 大小), 原名, 规范化名)；同一进程里每次提问都要找话题，不必每次重读 196 个文件


def _normalized_topic_name(value):
    full = ''.join(ch for ch in unicodedata.normalize('NFKC', value) if not ch.isspace() and ch != '_')
    # 只去掉首尾的句读和引号：C++ 和 C#、方案A+ 和 方案A 是不同的话题。
    value = full.strip('。．.,，、;；:：!！?？…·~～“”‘’「」『』《》〈〉【】[]()（）"\'')
    return value or full   # 纯标点的名字去掉后是空串：改用原名，「。。。」和「！！！」才不会合成一个话题


def _topic_title(path, st):
    """一个话题文件的 (签名, 原名, 规范化名)，文件没动过就不重读；读不出来时后两项是 None。"""
    sig = st.st_mtime_ns, st.st_size
    hit = _TOPIC_TITLES.get(path)
    if not hit or hit[0] != sig:
        settled = _settled(sig)
        title = (read_topic(path) or {}).get('name')
        hit = (sig, title, _normalized_topic_name(title) if isinstance(title, str) else None)
        if len(_TOPIC_TITLES) > 4096:
            _TOPIC_TITLES.clear()
        if settled and title is not None:   # 读不出来可能只是那一刻被占着，下次再试
            _TOPIC_TITLES[path] = hit
            _SUM_NEW.add(path)
    return hit


def _topic_titles(directory):
    rows, live = [], set()
    try:
        entries = list(os.scandir(directory))
    except OSError:
        return rows
    for entry in entries:
        if not entry.name.endswith('.json') or entry.name.startswith('.'):
            continue
        try:
            stat_result = entry.stat()
        except OSError:
            continue
        live.add(entry.path)
        hit = _topic_title(entry.path, stat_result)
        if hit[2] is not None:
            rows.append((Path(entry.path).stem, hit[1], hit[2]))
    return rows


def thread_key(name, topic_dir=None):
    """话题键＝话题文件名（不含扩展名）。面板、删除、保留标记都用它指代话题。"""
    short = slug(name, 40)
    prefix = re.sub(r'[\x00-\x1f]', '_', short)
    if re.match(r'(?i)^(?:CON(?:IN\$|OUT\$)?|PRN|AUX|NUL|(?:COM|LPT)[0-9¹²³])(?:\.|$)', prefix):
        prefix = '_' + prefix   # Windows 设备名即使带扩展名也不能作为普通文件。
    key = prefix + '-' + hashlib.sha256(name.encode('utf-8')).hexdigest()[:40]
    directory = TOPIC_DIR if topic_dir is None else topic_dir
    if prefix == short:
        for candidate in (key, short):
            path = os.path.join(directory, candidate + '.json')
            try:
                st = os.lstat(path)
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise CouncilError(ui_text('无法核对话题，请重试', 'Cannot verify topic. Please retry',
                                           '주제를 확인하지 못했습니다. 다시 시도하세요') + ' ' + path) from exc
            title = None if candidate == key else _topic_title(path, st)[1]
            if candidate == key or (require_topic(path).get('name') if title is None else title) == name:
                return candidate
    wanted = _normalized_topic_name(name)
    matches = []
    for stem, title, norm in _topic_titles(directory):
        if norm == wanted:
            if title == name:
                return stem
            matches.append(stem)
    if len(matches) > 1:
        raise CouncilError(ui_text('匹配到多个话题，请使用完整原名。', 'Several topics match. Use the exact original name.',
                                   '일치하는 주제가 여러 개입니다. 정확한 원래 이름을 사용하세요.'))
    return matches[0] if matches else key


def thread_paths(name):
    n = thread_key(name)
    return tuple(record_file(TOPIC_DIR, n + ext) for ext in ('.json', '.md', '.lock'))


def _topic_info(obj):
    sessions = obj.get('sessions') if isinstance(obj, dict) else None
    if isinstance(sessions, dict) and all(isinstance(v, dict) and (v.get('id') is None or isinstance(v['id'], str))
                                          for v in sessions.values()):
        return obj
    return None


def read_topic(path):
    try:
        path = record_file(os.path.dirname(path), os.path.basename(path))
    except CouncilError:
        return None
    return _topic_info(rjson(path))


def topic_meta_lock(jp):
    os.makedirs(os.path.dirname(jp), exist_ok=True)
    return file_lock(jp + '.lck')


def save_topic(jp, info):
    if not wjson(jp, info):
        raise CouncilError(ui_text('话题保存失败', 'Could not save topic', '주제를 저장하지 못했습니다') + ' ' + jp)


def require_topic(jp):
    info = read_topic(jp)
    if info is None:
        raise CouncilError(ui_text('话题记录无法读取。请先复制损坏文件，再将备份中同名的话题 JSON 还原到此路径：',
                                   'Cannot read topic. Copy the damaged file, then restore its namesake JSON from backup here:',
                                   '주제를 읽을 수 없습니다. 손상 파일을 복사한 뒤 백업의 같은 이름 JSON을 이 경로에 복원하세요:') + ' ' + jp)
    return info

class TopicBusy(CouncilError):
    pass


_HELD_TOPICS = set()   # 这个进程自己占着的话题（面板服务正在删除的）


@contextmanager
def ThreadLock(path):
    # 保留旧版本正在使用的 PID 锁。新锁始终由内核释放，不删除或替换锁文件。
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _plain_sig(path + '.lck')
    with file_lock(path + '.lck', wait=False):
        if _plain_sig(path) is not None and pid_alive(_read(path).strip()):
            raise TopicBusy(ui_text('请等这个话题的上一轮结束。', 'Wait for the previous turn to finish.', '이전 차례가 끝날 때까지 기다리세요.'))
        key = os.path.splitext(os.path.basename(path))[0]
        _HELD_TOPICS.add(key)
        try:
            yield
        finally:
            _HELD_TOPICS.discard(key)


def topic_busy(key, probe=True):
    """probe=False：没有哪个提问会占着它，不必去抢一次锁；其他核对照旧。"""
    path = os.path.join(TOPIC_DIR, key + '.lock')
    if _plain_sig(path + '.lck') is None or not probe:
        return _plain_sig(path) is not None and pid_alive(_read(path).strip())
    try:
        with ThreadLock(path):
            return False
    except (TopicBusy, OSError):
        return True


def queue_progress(ahead, lang=None):
    return ui_text(f'排队中，前面还有 {ahead} 个', f'Queued, {ahead} ahead', f'대기 중, 앞에 {ahead}건', lang=lang)


def _topic_tickets(jp, topic, *, rebuild=False):
    path = record_file(TOPIC_DIR, os.path.basename(jp) + '.queue')
    if not rebuild and os.path.exists(path):
        queue = rjson(path)
        jobs = queue.get('jobs') if isinstance(queue, dict) else None
        if isinstance(jobs, list) and all(isinstance(r, str) and r and _seen_record_id(r) for r in jobs):
            return jobs
        try:
            _archive_bad(path)
        except OSError as exc:
            _publish_failed(path, exc)
    # The topic metadata lock serializes submission and reconstruction.
    legacy = []
    cutoff = time.time() - 86400
    for rid in _record_names(contained=True):
        created = _rec_epoch(rid)
        if not rebuild and created is not None and created < cutoff:
            continue
        try:
            directory = os.path.join(REC_DIR, rid)
            if _is_reparse(os.lstat(directory)):
                continue
            status_path = os.path.join(directory, 'status.json')
            st = rjson(status_path) if _plain_sig(status_path) else None
            if not isinstance(st, dict) or st.get('state') not in ('queued', 'running'):
                continue
            job_file = os.path.join(directory, 'job.json')
            sig = _plain_sig(job_file)
            job = rjson(job_file) if sig else None
            if isinstance(job, dict) and job.get('kind') == 'ask' and job.get('thread') == topic:
                legacy.append((job.get('created_ns') or sig[0], rid))
        except (OSError, CouncilError):
            continue  # an unrelated record may have been removed or linked outside the record tree
    return [rid for _, rid in sorted(legacy)]



def _pending_tickets(tickets, cfg, unreadable_since=None):
    pending = []
    waiting = unreadable_since is not None
    if not waiting:
        unreadable_since = {}
    stamp = time.monotonic()
    for rid in tickets:
        if not isinstance(rid, str) or not _seen_record_id(rid):
            raise CouncilError(ui_text('话题队列无效', 'Invalid topic queue', '잘못된 주제 대기열'))
        directory = record_file(REC_DIR, rid)
        if os.path.isdir(directory):
            st = job_status_readonly(directory, cfg)
            if waiting and not pending and st.get('stale_reason') == 'timeout':
                raise TopicBusy(ui_text('前一个任务已长时间没有更新，请检查它的状态。',
                                        'The previous job has stopped updating. Check its status.',
                                        '앞선 작업의 상태가 오랫동안 갱신되지 않았습니다. 상태를 확인하세요.'))
            if st['state'] == 'unknown' or st.get('stale_reason') == 'unreadable':
                if stamp - unreadable_since.setdefault(rid, stamp) >= 10:
                    continue
            else:
                unreadable_since.pop(rid, None)
            if st['state'] not in ENDED and st.get('stale_reason') != 'exited':
                pending.append(rid)
    return pending


@contextmanager
def topic_turn(d, topic, jp, lp, cfg):
    # Submission serialized this list with record creation. Later arrivals cannot move ahead.
    with topic_meta_lock(jp):
        tickets = _topic_tickets(jp, topic)
        rid = os.path.basename(d)
        if rid not in tickets:
            tickets = _topic_tickets(jp, topic, rebuild=True)
            if rid not in tickets:
                raise CouncilError(ui_text('无法恢复排队顺序', 'Could not recover queue order', '대기 순서를 복원할 수 없습니다'))
            save_json(jp + '.queue', {'jobs': tickets})
    before = tickets[:tickets.index(rid)]
    previous = (rjson_strict(record_file(d, 'status.json'), 'status.json ').get('queue') or {}).get('ahead')
    now_mono = time.monotonic()
    deadline = now_mono + cfg['limits'].get('queue_timeout_seconds', 86400)
    heartbeat = now_mono + 60
    unreadable_since = {}
    with ExitStack() as turn:
        while True:
            before = _pending_tickets(before, cfg, unreadable_since)
            ahead = len(before)
            if not ahead:
                try:
                    turn.enter_context(ThreadLock(lp))
                    break
                except TopicBusy:
                    ahead = 1  # previous-version runner or a topic operation still owns the lock
            now_mono = time.monotonic()
            if ahead != previous or now_mono >= heartbeat:
                set_status(d, queue={'ahead': ahead}, progress=queue_progress(ahead))
                previous, heartbeat = ahead, now_mono + 60
            remaining = deadline - now_mono
            if remaining <= 0:
                raise TopicBusy(ui_text('排队超时。这个话题正在进行中，请等上一个回答结束后再问。',
                                        'Queue wait timed out. Wait for the previous answer before asking again.',
                                        '대기 시간이 초과되었습니다. 이전 답변이 끝난 후 다시 질문하세요.'))
            time.sleep(min(1, remaining))
        if unreadable_since:
            # A later runner should not spend another ten seconds on the same expired ticket.
            # Merge with any submissions queued during the wait, under their submission lock.
            with topic_meta_lock(jp):
                path = record_file(TOPIC_DIR, os.path.basename(jp) + '.queue')
                queue = rjson(path)
                jobs = queue.get('jobs') if isinstance(queue, dict) else None
                if isinstance(jobs, list) and all(isinstance(r, str) for r in jobs):
                    kept = [r for r in jobs if r not in unreadable_since]
                    if kept != jobs:
                        wjson(path, dict(queue, jobs=kept))
        set_status(d, publish=False, state='running', progress=ui_text('准备回答', 'Preparing answer', '답변 준비 중'))
        yield


# ---------------------------------------------------------------- 任务：单问
def create_ask_job(target, prompt, files=(), dirs=(), thread=None, model=None, effort=None, backend=None,
                   strong=False, sandbox='read-only', cwd=None, raw=False, out_dir=None, web=False, source='终端',
                   origin=None, ref=None, request_id=None, before_effect=None, missing=None, quote=None, quote_ref=None,
                   ag_retry=None):
    guard()
    cfg = load_cfg()
    if not (prompt or '').strip():
        raise CouncilError(ui_text('问题不能为空。', 'The question cannot be empty.', '질문이 비어 있습니다.'))
    p = Participant(target, cfg, strong, backend, model, effort, web)
    check_relay(p, bool(model and effort and 'auto' not in (model, effort)))
    if quote is not None:
        quote_ref = quote_ref or ref
        cwd, _ = checked_quote(quote_ref, quote)
        prompt = _quote_question(prompt, quote)
        if p.engine not in ('codex', 'claude') or sandbox != 'read-only':
            raise CouncilError(ui_text('摘录需要只读成员', 'A read-only member is required for quotes', '발췌에는 읽기 전용 멤버가 필요합니다'))
    if sandbox not in ('read-only', 'workspace-write'):
        raise CouncilError('sandbox 只能是 read-only 或 workspace-write。')
    if sandbox == 'workspace-write' and (p.engine != 'codex' or not cwd):
        raise CouncilError('写入模式只给 Codex 用，而且必须用 --cwd 指定允许写入的目录。')
    if sandbox == 'workspace-write' and isinstance(cwd, (str, os.PathLike)) and os.path.isabs(cwd):
        os.makedirs(cwd, exist_ok=True)
    cwd = checked_project_dir(cwd)
    files = [os.path.abspath(f) for f in files or []]
    dirs = [os.path.abspath(x) for x in dirs or []]
    skipped = set() if missing is not None else None
    # 独立单问重试须先核对票据，只有旧轮已明确中止才读取当前附件。
    materials = '' if ag_retry else build_materials(files, dirs, cfg, missing_paths=skipped)
    if skipped:
        missing.extend(_basename(p) for p in (*files, *dirs) if p in skipped)
        files = [p for p in files if p not in skipped]
        dirs = [p for p in dirs if p not in skipped]
    job = {'kind': 'ask', 'created': now(), 'source': source,
           'prompt': prompt, 'files': files, 'dirs': dirs, 'thread': thread, 'sandbox': sandbox,
           'cwd': os.path.abspath(cwd) if cwd else None, 'raw': bool(raw),
           'out_dir': os.path.abspath(out_dir) if out_dir else None}
    if origin:
        job['origin'] = origin
    if quote is not None:
        job['quote_ref'] = quote_ref
        job['quote'] = {key: quote[key] for key in ('path', 'staged', 'side', 'start', 'end', 'text')}
    if ref:
        job['ref'] = {'id': str(ref)}   # 面板里"选中一句交给另一位"：源记录的编号
    if request_id:
        job['request_id'] = request_id
    if missing:
        job['missing'] = missing
    context, quota = choice_context(job, cfg) if 'auto' in (p.model, p.effort) else (job, {})
    job['target'] = p.selected(context, cfg, quota)
    if p.engine == 'antigravity' and strong:
        job['strong'] = True
    jp = thread_paths(thread)[0] if thread else None
    if jp and os.path.exists(jp):
        thread = job['thread'] = require_topic(jp).get('name') or thread
    require_seen()
    with topic_meta_lock(jp) if jp else nullcontext():
        ahead = _pending_tickets(_topic_tickets(jp, thread), cfg) if jp else []
        if before_effect:
            before_effect()
        d = create_record('问', prompt, job, materials, queue_file=jp + '.queue' if jp else None, ahead=ahead,
                          ag_retry=ag_retry)
    refresh(d)
    ensure_taskbar()
    return d


def flow_member(name):
    key = norm_engine(name)
    key = MEMBER_ALIASES.get(key, key)
    return member_of(key) or next((m['id'] for m in MEMBERS if m['id'] == key), 'user')


def job_asker(job):
    if job.get('source') == '面板':   # 摘录追问会继承来源窗口，但实际提问的是用户
        return 'user'
    return flow_member((job.get('origin') or {}).get('app'))


def call_tokens(engine, usage):
    """一次调用的 [输入（含缓存）, 其中缓存, 输出]，拿不到为 None。Codex 的输入已经含缓存，Claude 和 Antigravity 的不含。"""
    vals = _stats_usage(engine, usage)
    if not vals or vals[0] is None or vals[2] is None:
        return None
    read = vals[1] or 0
    return [vals[0] + (0 if engine == 'codex' else read + (vals[4] or 0)), read, vals[2]]


def total_cost(rows):
    """几次调用的 [输入, 其中缓存, 输出, 次数] 合成 status.json 的 cost；一次都拿不到就没有这个字段。"""
    return {'cost': dict(zip(('in', 'cached', 'out', 'calls'), map(sum, zip(*rows))))} if rows else {}


class JobRun:
    """一次运行共用一个活动写入器；主线程提交阶段，适配器可从多个席位提交活动和告警。"""
    def __init__(self, d, job):
        self.d, self.cfg = d, load_cfg()
        seats = {k: job[k]['engine'] for k in ('a', 'b', 'c') if job.get(k)}
        if job.get('moderator'):
            seats['mod'] = job['moderator']['engine']
        if job.get('target'):
            seats['ask'] = job['target']['engine']
        self.live = LiveWriter(d, seats)
        if job.get('request_id'):
            self.live.data['request_id'] = job['request_id']
        self.choices = choice_lines(job)
        self.call_seconds = max((call_limit(self.cfg, job[key].get('effort')) for key in ('target', 'a', 'b', 'c', 'moderator')
                                 if job.get(key)), default=self.cfg['limits']['call_timeout_seconds'])
        if VERBOSE:
            for line in self.choices:
                print(line, file=sys.stderr, flush=True)
        self.asker = job_asker(job)
        self.failed_engine = seats.get('ask', 'system')
        self.failed_seat = self.phase = self.rounds_used = None
        if job.get('kind') == 'debate':
            saved = rjson(os.path.join(d, 'status.json'))
            if isinstance(saved, dict) and saved.get('partial_round') is not None and isinstance(saved.get('flow'), list):
                self.live.data['flow'] = saved['flow']   # 续跑：还没开始就出错时，也不能丢掉之前的流水
        self.root = project_root(job, self.cfg)
        self.project, self.prefix = project_context(self.root, job.get('sandbox', 'read-only'),
                                                    lang=(self.cfg.get('panel') or {}).get('lang', 'zh'),
                                                    write_dir=job.get('cwd'))
        if job.get('raw'):
            self.prefix = ''
        self.warnings = []
        self.spent = {}   # 辩论到现在的用量，写进 status.json，接着跑时接着加
        self.lock = threading.RLock()

    def spend(self, p, result):
        used = call_tokens(p.engine, result.get('usage'))
        if used:
            with self.lock:
                own = p.engine == 'codex' and result.get('session_id')   # Codex 给的是整个会话的累计值：每个会话只留最新的
                key = f'{p.engine}·{own}' if own else p.engine
                old = self.spent.get(key) or [0, 0, 0, 0]
                self.spent[key] = (used if own else [a + b for a, b in zip(used, old)]) + [old[3] + 1]

    def status(self, **kw):
        with self.lock:
            if self.spent:
                kw.setdefault('spent', self.spent)
            if self.call_seconds > self.cfg['limits']['call_timeout_seconds']:
                kw['call_timeout_seconds'] = self.call_seconds
            if self.choices:
                kw['choice_lines'] = self.choices
            if self.project:
                kw['project'] = self.project
            detail = kw.get('progress_detail')
            if detail:
                phase = 'round' if detail['stage'] == 'partial' else detail['stage'], detail.get('round')
                if phase != self.phase:
                    self.phase = phase
                    kw['phase_at'] = time.time()   # 这一阶段从什么时候开始
            if self.rounds_used is not None:
                kw['rounds_used'] = self.rounds_used   # 实际质询了几轮：提前达成一致时比计划少
            if kw.get('state') in ENDED:
                if self.root:
                    kw['project_after'] = project_context(self.root)[0]
                self.live.finish()   # 终态可见后，MCP 或面板才可以追加签收
            if self.warnings:
                kw['warnings'] = self.warnings.copy()
            set_status(self.d, flow=self.live.flows(), **kw)

    def ag_starting(self, until):
        self.status(ag_starting=bool(until), ag_start_until=until or None, ag_start_at=time.time() if until else None)

    def ask(self, seat, p, prompt, **kw):
        self.live.bind(seat, p)
        def warn(message):
            with self.lock:
                item = {'seat': seat, 'engine': p.engine, 'message': message}
                if item not in self.warnings:
                    self.warnings.append(item)
                    self.status(publish=seat != 'ask')
        p.on_warning = warn
        p.on_progress = lambda message: self.status(progress=message)
        p.on_starting = self.ag_starting
        p.project_root = None if getattr(p, 'raw', False) else self.root
        if self.root:
            kw.setdefault('cwd', self.root)
            if p.engine == 'claude':
                kw['dirs'] = list(dict.fromkeys([*(kw.get('dirs') or []), self.root]))
        try:
            try:
                result = getattr(p, 'recovered', None) or p.ask(self.prefix + prompt, **kw)
            except OSError as exc:
                raise CouncilError(f'{p.label()} · {exc}') from exc
            for message in result.get('warnings') or []:
                warn(message)
            if seat != 'ask':
                self.spend(p, result)
            return result
        except Exception:
            if seat == 'ask':
                self.failed_seat = 'answer'
            raise
        finally:
            self.live.clear(seat)


def tracked_job(d, job, execute):
    run = JobRun(d, job)
    try:
        checked_project_dir(job.get('project_dir') or job.get('cwd'))
        return execute(d, job, run)
    except TerminalSaveError:
        raise
    except (Exception, KeyboardInterrupt) as exc:
        msg = str(exc) if isinstance(exc, CouncilError) else f'{type(exc).__name__}：{exc}'
        if job.get('kind') == 'ask' and isinstance(exc, AgStartupError):
            run.failed_seat = 'answer'   # 还没发出问题，但确实是这一席没能启动
        run.live.flow('error', run.failed_engine, run.asker, msg, run.failed_seat)
        state = 'interrupted' if isinstance(exc, KeyboardInterrupt) else 'error'
        partial = isinstance(exc, PartialRoundError)
        details = exc.details if isinstance(exc, AgStartupError) else {}
        run.status(state=state, progress=partial_label() if partial else ui_text(*STATE_LABELS[state]), error=msg,
                   finished=now(), **details)
        raise


def _record_ag_choice(job, seat, participant, run, choice):
    old = job[seat]
    selected = {k: v for k, v in old.items() if k not in ('auto', 'choice_note', 'choice_i18n')}
    selected.update(choice)
    if selected == old and (seat == 'target' or run.actual_seats.get(seat, old) == old):
        return
    if (choice['model'], choice['effort']) != (participant.model, participant.effort):
        participant.session_id = None
    participant.model, participant.effort = choice['model'], choice['effort']
    with run.lock:
        job[seat] = selected
        run.choices = choice_lines(job)
        if seat == 'target':
            save_json(record_file(run.d, 'job.json'), job)
            run.status(publish=False, choice_lines=run.choices)
        else:
            run.actual_seats[seat] = selected
            run.status(publish=False, choice_lines=run.choices, actual_seats=run.actual_seats)


def _rejoin_ag_turn(ticket, conv, participant, run, seat, model):
    """用户停过这一场又接着跑：Antigravity 那边其实没停，接着等原来那一轮写完，不重复投递。返回（结果，对话编号）。
    停的时候还没送到的（没有回执，对话里也找不到这一轮），返回空结果，由调用方重新问。"""
    lang, marker = run.cfg['panel'].get('lang'), f'[council-turn {ticket["turn"]}]'
    try:
        conv = conv or pending_ag_conversation(ticket, lang)
    except CouncilError:
        return None, None
    cache = {}
    rows = ag_rows(conv, cache)
    try:
        return check_ag_pending(conv, ticket, rows, cache, lang, {}, None, participant.request_key), conv
    except CouncilError:
        if ticket.get('delivery') != 'accepted' and not any(marker in str(r.get('content') or '') for r in rows or ()):
            return None, conv
    idle = int((run.cfg.get('antigravity') or {}).get('idle_timeout_seconds') or 900)
    run.live.bind(seat, participant)   # 等的时候照样看得到它在做什么、额度是不是用完了
    try:
        text, usage, warnings = ag_wait(conv, ticket['before'], ag_hub(), call_limit(run.cfg, participant.effort), idle, marker,
                                        getattr(participant, 'on_line', None), None, model,
                                        lambda message: run.status(progress=message))
    finally:
        run.live.clear(seat)
    return dict(text=text, session_id=conv, usage=usage, warnings=warnings), conv


def _recover_ag_request(job, seat, participant, run, saved):
    ticket = saved.get('pending') or {}
    if ticket.get('request_key') != participant.request_key:
        return
    lang = run.cfg['panel'].get('lang')
    if getattr(run, 'rejoin', False):
        used = saved if saved.get('model') else vars(participant)
        result, conv = _rejoin_ag_turn(ticket, saved.get('id'), participant, run, {'target': 'ask', 'moderator': 'mod'}.get(seat, seat),
                                       ag_model_id(used.get('model'), used.get('effort')))
    else:
        conv = saved.get('id') or pending_ag_conversation(ticket, lang)
        cache = {}
        result = check_ag_pending(conv, ticket, ag_rows(conv, cache), cache, lang, {}, None, participant.request_key)
    if result:
        choice = {k: saved[k] for k in ('model', 'effort', 'auto', 'choice_note', 'choice_i18n') if k in saved}
        _record_ag_choice(job, seat, participant, run, choice)
        participant.session_id = conv
    return result


def _ag_retry_snapshot(job, run, ticket, recovered):
    if recovered:
        original = ticket['job_id']
        source = _ask_source(original)
        directory = record_file(REC_DIR, original)
        saved = rjson_strict(record_file(directory, 'ag-target-0.json'), 'ag-target-0.json')
        if 'has_materials' not in source or (saved.get('pending') or {}).get('turn') != ticket['turn']:
            raise CouncilError(ui_text('原请求快照不匹配，未重复投递。', 'Original snapshot mismatch. Nothing was resent.',
                                       '원래 요청의 기록이 일치하지 않아 다시 보내지 않았습니다.'))
        job['has_materials'] = source['has_materials']
        for name in (['prompt.md', 'materials.md'] if job['has_materials'] else ['prompt.md']):
            shutil.copyfile(record_file(directory, name), record_file(run.d, name))
    else:
        materials = build_materials(job['files'], job['dirs'], run.cfg)
        job['has_materials'] = bool(materials)
        if materials:
            wtext(record_file(run.d, 'materials.md'), materials)
    save_json(record_file(run.d, 'job.json'), job)


def resolve_pending_ag(job, seat, participant, run, number=0):
    if participant.engine != 'antigravity':
        return
    # 话题有自己的会话票据。其余任务按席位和轮次保存，独立于尚未落盘的回答检查点。
    if not job.get('thread'):
        participant.request_key = _ag_request_key(job['id'], seat, number, job.get('question') or job.get('prompt'))
        file = record_file(run.d, f'ag-{seat}-{number}.json')
        saved = rjson_strict(file, os.path.basename(file))
        ticket = saved.get('pending') or {}
        participant.abandoned = ag_ticket_abandoned(ticket, saved.get('id'), True) is not None
        if participant.abandoned:
            saved = {k: v for k, v in saved.items() if k not in ('pending', 'id')}   # 等不到了：这一席另开新对话
            save_json(file, saved)
            participant.session_id = None
        try:
            participant.recovered = _recover_ag_request(job, seat, participant, run, saved)
        except AgStopped:
            save_json(file, {k: v for k, v in saved.items() if k != 'pending'})   # 那一轮确定没有回答了：放开旧票据，下次接着跑就重新问
            raise
        if seat == 'target' and 'job_id' in ticket:
            _ag_retry_snapshot(job, run, ticket, participant.recovered)
        if participant.recovered:
            return
        def remember(conv, ticket):
            save_json(file, dict(job[seat], id=conv, pending=ticket))
        participant.on_pending = remember
    # 轮到本席才启动。拿到真实清单后，按最初的请求核对模型，再决定能否接续会话。
    participant.ready_hub, _ = ensure_ag_ready(run.cfg, run.ag_starting, background=True)
    target = job[seat].get('requested') or participant.to_dict()
    role = 'moderator' if seat == 'moderator' else 'debater' if seat in ('a', 'b', 'c') else None
    context = dict(job, target=target, role=role)
    quota = {}
    if 'auto' in (target.get('model'), target.get('effort')):
        context, quota = choice_context(context, run.cfg)
    choice = _model_choice('antigravity', context, run.cfg, quota, rows=participant.ready_hub.get('_ag_models'))
    _record_ag_choice(job, seat, participant, run, choice)


def _save_topic_answer(jp, mp, name, info, turn):
    if 'turns' not in info:
        info.setdefault('legacy_bytes', os.path.getsize(mp) if os.path.isfile(mp) else 0)
    turns = info.setdefault('turns', [])
    _repair_topic_md(mp, info)   # 先补上次缺的，再记这一条
    turn.update(at=now(), seq=len(turns) + len(info.get('notes') or []))
    turns.append(turn)
    info['updated'] = turn['at']
    save_topic(jp, info)
    _append_topic_md(jp, mp, info, _turn_markdown(turn))
    write_thread_view(name)


def _turn_markdown(turn):
    q, a = (_NOTE_HEAD.sub(r' \1', s) for s in (turn['question'], turn['answer']))
    return f'\n## {turn["at"]} · {turn["from"]} → {turn["to"]}\n\n{q}\n\n### 回复\n\n{a}\n'


def _append_topic_md(jp, mp, info, text):
    """JSON 已保存后追加 Markdown。追加失败不能让调用方重试（会重复记一条）：在 JSON 里记下缺口，下次写这个话题时补上。"""
    try:
        append(mp, text)
    except OSError:
        info['md_gap'] = True
        save_topic(jp, info)


def _repair_topic_md(mp, info):
    """上次 Markdown 追加失败（md_gap）：把 JSON 里有、Markdown 里找不到的问答和带回补到末尾。只改 info，由调用方保存。"""
    if not info.get('md_gap'):
        return
    try:
        # 按原始字节读：文件里的 \r\r\n 用通用换行读会变成两个换行，对不上 _return_text(block)，以前的每一轮都会再追加一遍
        text = _return_text(Path(mp).read_bytes().decode('utf-8')) if os.path.isfile(mp) else ''
    except (OSError, UnicodeError):
        return
    missing = [block for block in (*(_turn_markdown(t) for t in info.get('turns') or [] if isinstance(t, dict)),
                                   *(_note_markdown(n) for n in info.get('notes') or [] if isinstance(n, dict) and n.get('text')))
               if _return_text(block).strip() not in text]
    try:
        if missing:
            append(mp, ''.join(missing))
    except OSError:
        return   # 还写不进去：保留标记，下次再补
    info.pop('md_gap')


def _archive_ag_answer(jp, mp, name, session, hub, lang):
    ticket = session['pending']
    conv = session.get('id') or pending_ag_conversation(ticket, lang)
    cache = {}
    result = check_ag_pending(conv, ticket, ag_rows(conv, cache), cache, lang, hub, None, ticket['request_key'])
    if not result:
        return
    with topic_meta_lock(jp):
        fresh = require_topic(jp)
        current = fresh['sessions']['antigravity']
        if current.get('pending') != ticket:
            raise TopicBusy(ui_text('话题请求已更新，请重试。', 'The topic request has changed. Please retry.',
                                    '주제 요청이 변경되었습니다. 다시 시도하세요.', lang=lang))
        current.pop('pending')
        current.update(id=conv, turns_seen=ticket['turns_seen'], notes_seen=ticket['notes_seen'])
        # 回放只取原回答和当时的会话信息，不回退此后已经推进的会话。
        replay = dict(id=conv, model=current['model'], effort=current.get('effort'), cwd=current.get('cwd'),
                      usage=result['usage'], warnings=result['warnings'])
        answer = result['text'] + ''.join(f'\n\n{ui_text(*WARNING_PREFIXES)}{w}' for w in result['warnings'])
        turn = {'id': ticket['job_id'], 'engine': 'antigravity', 'from': ticket['source'], 'to': ticket['label'],
                'question': ticket['question'], 'answer': answer, 'request_key': ticket['request_key'], 'ag_replay': replay}
        _save_topic_answer(jp, mp, name, fresh, turn)
        return fresh


def run_ask(d, job):
    return tracked_job(d, job, _run_ask)


def _run_ask(d, job, run):
    cfg = run.cfg
    p = Participant.from_dict(job['target'], cfg)
    if not job.get('thread'):
        resolve_pending_ag(job, 'target', p, run)
    restored = getattr(p, 'recovered', None)
    materials = '' if restored else job_materials(d, job, cfg)
    p.raw = bool(job.get('raw'))   # 原样发送：连本机提示也不加
    question = _quote_question(job['prompt'], job['quote']) if job.get('quote') else job['prompt']
    if restored:
        prompt = ''   # 已取回独立单问，保留原始 prompt.md，不套用当前模板。
    elif job.get('raw'):
        prompt = (materials + '\n\n' if materials else '') + question
    else:
        prompt = fill(tpl('单问'), 材料=materials, 问题=question)
    write_cwd = job.get('cwd') if job.get('sandbox') == 'workspace-write' else None
    cwd = write_cwd or run.root or job.get('cwd') or engine_cwd(p.engine)
    p.title = f'会商台·{slug(job.get("thread") or job["prompt"], 24)}'
    lock, tinfo, before = nullcontext(), None, [0, 0, 0]
    if job.get('thread'):
        jp, mp, lp = thread_paths(job['thread'])
        lock = topic_turn(d, job['thread'], jp, lp, cfg)
    with lock:
        recovered = archived = None
        if job.get('thread'):
            with topic_meta_lock(jp):
                if os.path.exists(jp):
                    tinfo = require_topic(jp)
                else:
                    tinfo = {'name': job['thread'], 'created': now(), 'sessions': {}, 'turns': [], 'asker': run.asker}
                    save_topic(jp, tinfo)
            if p.engine == 'antigravity':
                turns = [t for t in tinfo.get('turns') or [] if t.get('engine') == p.engine]
                scope, number = Path(jp).stem, len(turns)
                session = tinfo['sessions'].get(p.engine) or {}
                ticket = session.get('pending') or {}
                ref = (job.get('ref') or {}).get('id')
                question = job['prompt']
                if ref and ref == ticket.get('job_id') and _same_panel_question(ticket['question'], question):
                    question = ticket['question']
                p.request_key = _ag_request_key(scope, p.engine, number, question)
                stale = ag_ticket_abandoned(ticket, session.get('id'), ticket.get('request_key') == p.request_key)
                if stale is not None:
                    tinfo = _release_ag_ticket(jp, p.engine, ticket, stale)
                    session, ticket = tinfo['sessions'].get(p.engine) or {}, {}
                # 普通重试只匹配上一轮，面板再问还可明确指向更早的失败记录。
                for i in reversed(range(number)):
                    turn = turns[i]
                    if ref and turn.get('id') != ref:
                        continue
                    replay = turn.get('ag_replay')
                    if not replay or not ref and replay.get('replayed'):
                        break
                    if ref and _same_panel_question(turn['question'], question):
                        question = turn['question']
                    if turn['request_key'] == _ag_request_key(scope, p.engine, i, question):
                        archived = turn
                    break
                if archived:
                    _record_ag_choice(job, 'target', p, run, dict(model=replay['model'], effort=replay['effort']))
                    recovered = dict(text=archived['answer'], session_id=replay['id'], usage=replay['usage'], warnings=replay['warnings'])
                else:
                    recovered = _recover_ag_request(job, 'target', p, run, session)
                if not recovered:
                    resolve_pending_ag(job, 'target', p, run)
                    if ticket.get('job_id') and ticket.get('request_key') and ticket['request_key'] != p.request_key:
                        fresh = _archive_ag_answer(jp, mp, job['thread'], session, p.ready_hub, cfg['panel'].get('lang'))
                        if fresh:
                            tinfo = fresh
                            p.request_key = _ag_request_key(scope, p.engine, number + 1, job['prompt'])
            s = tinfo['sessions'].get(p.engine)
            if archived:
                s = replay
            elif recovered:
                s = dict(s, id=recovered['session_id'])
            previous = list((s or {}).get('previous') or [])
            config_dir = None
            if p.engine == 'claude':
                base = (os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude')
                        if p.backend == 'relay' else claude_config_dir())
                config_dir = os.path.normcase(os.path.realpath(base))
            if s and not recovered:
                old_cwd = s.get('cwd')
                missing_cwd = old_cwd and not os.path.isdir(old_cwd)
                moved = (job.get('cwd') or run.root) and (
                    not old_cwd or os.path.normcase(os.path.realpath(old_cwd)) != os.path.normcase(os.path.realpath(cwd)))
                changed_model = (p.engine == 'antigravity' and s.get('model') and
                                 ag_model_id(s['model'], s.get('effort')) != ag_model_id(p.model, p.effort))
                changed_store = False
                if p.engine == 'claude':
                    legacy_store = '~/.claude' if p.backend == 'relay' else '~/.claude-council'
                    prior_store = s.get('config_dir') or os.path.normcase(os.path.realpath(os.path.expanduser(legacy_store)))
                    changed_store = s.get('backend', 'sub') != p.backend or prior_store != config_dir
                if changed_store or changed_model or missing_cwd or moved and (write_cwd or not _within(old_cwd or cwd, WIN_DIR)):   # 同一目录连续写入：照旧接着原会话
                    if p.engine == 'antigravity' and s.get('pending'):
                        cache = {}
                        lang = (cfg.get('panel') or {}).get('lang')
                        ticket = s['pending']
                        original_id = s.get('id') or pending_ag_conversation(ticket, lang)
                        if original_id:
                            pre = '' if p.raw else topic_preamble(tinfo, p.engine, s, mp)[0]
                            digest = hashlib.sha256((run.prefix + pre + prompt).encode('utf-8')).hexdigest()
                            rows = ag_rows(original_id, cache)
                            recovered = check_ag_pending(original_id, ticket, rows, cache, lang, p.ready_hub, digest, p.request_key)
                    if recovered:
                        s = dict(s, id=recovered['session_id'])
                        if changed_model:
                            _record_ag_choice(job, 'target', p, run, dict(model=s['model'], effort=s.get('effort')))
                    else:
                        if s.get('id') and s['id'] not in previous:
                            previous.append(s['id'])
                        s = None
            if s:
                p.session_id = s.get('id')
                cwd = s.get('cwd') or cwd
                p.pending = s.get('pending')
                if p.engine == 'codex' and p.session_id:
                    before = s.get('used')   # Codex 给的是整个会话的累计值，要减去之前用掉的；不知道就不写用量
            seen = _turns_seen(tinfo.get('turns') or [], p.engine, s)
            notes_n = (s or {}).get('notes_seen', 0)
            if recovered:
                notes_n = (p.pending or {}).get('notes_seen', notes_n)
                seen = (p.pending or {}).get('turns_seen', seen)
            elif not p.raw:
                pre, notes_n, omitted = topic_preamble(tinfo, p.engine, s, mp)
                prompt = pre + prompt
                if omitted:
                    run.status(publish=False, omitted=omitted)
            if p.engine == 'antigravity':
                def save_pending(conv_id, pending):
                    with topic_meta_lock(jp):
                        fresh = require_topic(jp)
                        fresh.setdefault('asker', run.asker)
                        if pending is None:
                            current = (fresh['sessions'].get(p.engine) or {}).get('pending') or {}
                            if current.get('request_key') != p.request_key:
                                return
                            original = tinfo['sessions'].get(p.engine)
                            if original and original.get('id') == conv_id:
                                fresh['sessions'][p.engine] = {k: v for k, v in original.items() if k != 'pending'}
                            elif conv_id:
                                fresh['sessions'][p.engine] = dict(id=conv_id, cwd=cwd, model=p.model, effort=p.effort,
                                                                  previous=previous, turns_seen=seen)
                            elif original and original.get('id'):
                                fresh['sessions'][p.engine] = original
                            else:
                                fresh['sessions'].pop(p.engine, None)
                            save_topic(jp, fresh)
                            return
                        if pending.get('request_key'):
                            pending = dict(pending, job_id=job['id'], question=job['prompt'], source=job.get('source', '终端'),
                                           label=p.label(), notes_seen=notes_n, turns_seen=seen if p.raw else len(tinfo.get('turns') or []))
                        fresh['sessions'][p.engine] = dict(id=conv_id, pending=pending, cwd=cwd, model=p.model,
                                                           effort=p.effort, turns_seen=seen, notes_seen=(s or {}).get('notes_seen', 0))
                        if previous:
                            fresh['sessions'][p.engine]['previous'] = previous
                        save_topic(jp, fresh)
                p.on_pending = save_pending
        if job.get('quote') is not None:
            root, excerpt = checked_quote(job.get('quote_ref') or job['ref']['id'], job['quote'])
            if os.path.normcase(root) != os.path.normcase(job['cwd']):
                raise QuoteChanged()
            prompt += '\n\n' + excerpt
        sent = run.prefix + prompt
        if recovered:
            original = archived['id'] if archived else p.pending.get('job_id')
            if original and _seen_record_id(original):
                sent = _read(record_file(record_file(REC_DIR, original), 'prompt.md')) or job['prompt']
        if not restored:
            wtext(os.path.join(d, 'prompt.md'), sent)
        run.live.flow('ask', run.asker, p.engine, job['prompt'], 'answer')
        run.status(state='running', cwd=cwd, progress=f'等待 {p.label()} 回答')
        t0 = time.time()
        if recovered:
            r = recovered
            run.warnings.extend(dict(seat='ask', engine=p.engine, message=w) for w in r['warnings'])
        else:
            r = run.ask('ask', p, prompt, cwd=cwd, dirs=job['dirs'], persist=bool(job.get('thread')), sandbox=job['sandbox'],
                        timeout=call_limit(cfg, p.effort), log_path=os.path.join(d, 'call.log'))
        used = call_tokens(p.engine, r.get('usage'))
        ans = r['text'] if archived else r['text'] + ''.join(f'\n\n{ui_text(*WARNING_PREFIXES)}{w}' for w in r.get('warnings') or [])
        ans_path = os.path.join(d, 'answer.md')
        footer = ''.join('\n\n> ' + line for line in choice_lines(job))
        wtext(ans_path, f'# {p.label()} 的回答\n\n> 提问来自：{job.get("source", "终端")}　时间：{now()}'
                        f'{"　话题：" + job["thread"] if job.get("thread") else ""}\n\n{ans}{footer}\n')
        if archived and not replay.get('replayed'):
            with topic_meta_lock(jp):
                fresh = require_topic(jp)
                for turn in fresh['turns']:
                    if turn.get('request_key') == archived['request_key']:
                        turn['ag_replay']['replayed'] = True
                        break
                save_topic(jp, fresh)
        elif tinfo is not None and not archived:
            with topic_meta_lock(jp):
                fresh = require_topic(jp)
                fresh.setdefault('asker', run.asker)
                current = (fresh['sessions'].get(p.engine) or {}).get('pending') or {}
                if p.engine != 'antigravity' or not current.get('request_key') or current['request_key'] == p.request_key:
                    saved = dict(id=p.session_id, model=p.model, effort=p.effort, backend=p.backend, cwd=cwd, notes_seen=notes_n,
                                 turns_seen=seen if p.raw or recovered else len(fresh.get('turns') or []) + 1)
                    if config_dir:
                        saved['config_dir'] = config_dir
                    if previous:
                        saved['previous'] = previous
                    if used and p.engine == 'codex':
                        saved['used'] = used
                    fresh['sessions'][p.engine] = saved
                _save_topic_answer(jp, mp, job['thread'], fresh, {
                    'id': job['id'], 'engine': p.engine, 'from': job.get('source', '终端'),
                    'to': p.label(), 'question': job['prompt'], 'answer': ans})
        export = export_result(d, job)
        run.live.flow('answer', p.engine, run.asker, seat='answer')
        spent = [a - b for a, b in zip(used, before)] if used and before else [-1]
        run.status(state='done', progress='完成', finished=now(), answer_file=ans_path,
                   sessions=[{'engine': p.engine, 'id': p.session_id, 'cwd': cwd}] if tinfo and p.session_id else [],
                   seconds=round(time.time() - t0), usage=r.get('usage'), **total_cost([[*spent, 1]] if min(spent) >= 0 else []), **export)
        return ans + footer


# ---------------------------------------------------------------- 任务：辩论
STANCE_LINE = re.compile(r'\s*(?:[一二三四五六七八九十]+、)?【分歧状态】[ \t]*[：:]?[ \t]*(.*)')
STANCE_HEADING = re.compile(r'\s*(?:#{1,6}\s+|[一二三四五六七八九十]+、|\d+[.)、]\s*|(\*\*|__).+\1[：:]?\s*$)')


AGREE_TAIL_BLOCK = re.compile(
    '除|但|不过|然而|仍|保留|异议|不接受|不同意|反对|存疑|疑问|待核|需要核实|有待|遗漏|忽略|分歧|争议|不足|缺|错误'
    '|不认可|不认同|不赞同|不赞成|质疑|担心|不确定|未解决|只是|可是|却|并不|并非|不能|无法|尚未|还没|没有解决')


def disagreement(text):
    lines = (text or '').splitlines()
    def clean(value):
        value = re.sub(r'^\s*(?:(?:[#>]+|[-+*]|\d+[.)、])\s*)+', '', value)
        return value.replace('**', '').replace('__', '').strip(' \t*_~' + chr(96) + '“”‘’「」『』"\'')

    states = []
    fence = ''
    for i, line in enumerate(lines):
        marker = re.match(r'^\s*(`{3,}|~{3,})', line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence):
                fence = ''
            continue
        if fence:
            continue
        label = clean(line)
        m = STANCE_LINE.fullmatch(label)
        if m or (STANCE_HEADING.match(line) and re.fullmatch(r'(?:[一二三四五六七八九十]+、)?分歧状态[：:]?', label)):
            value = clean(m[1]) if m else ''
            end = i
            if not value:
                for j in range(i + 1, len(lines)):
                    nxt = lines[j].strip()
                    if nxt and not re.fullmatch(r'-{3,}|\*{3,}', nxt):
                        if not nxt.startswith(('#', '```', '~~~')):
                            value = clean(nxt)
                            end = j
                        break
            states.append((value, end))
    if len(states) != 1:
        return None
    state, end = states[0]
    state = clean(state.rstrip('。.!！')).strip()
    if re.fullmatch(r'(?:已(?:经)?|基本)?(?:无|没有)实质性?分歧'
                    r'(?:\s*(?:[（(](?:方案细节另定|已经没有分歧|已达成共识)[）)]|[，,；;](?:执行顺序可调整|只是表述上略有差异)'
                    r'|[：:]双方都同意先做小样本))?', state):
        for line in lines[end + 1:]:
            tail = clean(line)
            if not tail:
                continue
            if re.match(r'^(?:[一二三四五六七八九十]+、)?(?:【参考文献】|参考文献(?:[：:]|$))', tail):
                break
            tail = re.sub(r'(?:没有|无|不再有)(?:任何|实质性?)?(?:分歧|争议|异议)', '', tail)
            if AGREE_TAIL_BLOCK.search(tail):
                return None
        return 'agree'
    reason = re.fullmatch(r'仍有分歧(?:[：:，,]\s*(\S.*)|[（(]\s*([^()（）]+?)[）)])', state)
    if not reason:
        return None
    detail = (reason[1] or reason[2]).strip()
    if detail and not re.fullmatch(r'(?:已(?:经)?|双方|我们|各方)*(?:无|没有|不再有)(?:实质性?)?(?:分歧|争议)[。.!！]?'
                                   r'|(?:无|没有|没|暂无|不存在|无其他|无其它)[。.!！]?', detail):
        return 'challenge'


def converged(text):
    return disagreement(text) == 'agree'


class PartialRoundError(CouncilError):
    pass


def partial_label():
    return ui_text('部分完成', 'Partially completed', '일부 완료')


def explicit_relay_spec(spec):
    parts = (spec or '').split(':')
    return len(parts) == 3 and bool(parts[1] and parts[2]) and 'auto' not in parts[1:]


# 和模板一样用中文写给参与者；接在题目和规则后面
STANCE_RULES = {
    'pro': '【你的立场：正方】\n这一场由你为题目里的主张辩护：找出支持它的最强论据和证据，正面回应质疑，不要中途改当裁判。',
    'con': '【你的立场：反方】\n这一场由你反驳题目里的主张：找出反对它的最强论据、反例和风险，指出论证里站不住的地方，不要中途改当裁判。',
    'neutral': '【你的立场：中立】\n这一场你不站任何一边：分别衡量支持和反对的证据，指出各方站不住的地方，再说证据更支持哪一边。',
}
STANCE_HONEST = '\n立场只决定你替谁论证，不放松对诚实的要求：不编造，不歪曲，不隐瞒对己方不利的关键证据；证据确实不支持时要如实承认，并说明还剩下什么成立。'


def checked_stances(stances, seats):
    """{"a": "pro", "b": "con", "c": "neutral"}，可以只给一部分；也认三种语言的名称。"""
    if stances is None:
        return {}
    names = {name.lower(): key for key, labels in STANCES.items() for name in (key, *labels)}
    if not isinstance(stances, dict) or any(k not in tuple(seats) or not isinstance(v, str) or v.strip().lower() not in names
                                            for k, v in stances.items()):
        raise CouncilError(ui_text('立场要写成 {"a": "pro", "b": "con"}，可选 pro、con、neutral，席位只能是这一场有的',
                                   'Write stances as {"a": "pro", "b": "con"} with pro, con, or neutral, for seats in this debate only',
                                   '입장은 {"a": "pro", "b": "con"} 형식으로 쓰고 pro, con, neutral 중에서 고르세요. 이번 토론에 있는 자리만 쓸 수 있습니다'))
    return {k: names[v.strip().lower()] for k, v in stances.items()}


def stance_line(stances):
    return '、'.join(f'{n} {STANCES[stances[k]][0]}' for k, n in zip('abc', '甲乙丙') if k in stances)


def debate_defaults(cfg):
    """辩论没有指明时用的席位、主持人和轮数。"""
    return {k: cfg['debate'].get(k) for k in ('moderator', 'rounds', 'a', 'b')}


def create_debate_job(question, template='通用', rounds=None, a=None, b=None, moderator=None, files=(), dirs=(),
                      strong=False, claude_backend=None, out_dir=None, verify=None, web=False, source='终端', c=None,
                      origin=None, project_dir=None, stances=None, request_id=None, before_effect=None):
    """c 不为空时是三方辩论：甲、乙、丙。origin：发起会商的窗口（面板按它区分颜色）。"""
    guard()
    cfg = load_cfg()
    if not (question or '').strip():
        raise CouncilError(ui_text('问题不能为空。', 'The question cannot be empty.', '질문이 비어 있습니다.'))
    project_dir = checked_project_dir(project_dir)
    t = ALIASES.get(template or '通用', template or '通用')
    if t not in TEMPLATES:
        raise CouncilError(ui_text(f'没有这个模板：{template}（可用：{"、".join(TEMPLATES)}）',
                                   f'No such template: {template} (available: {", ".join(TEMPLATES)})',
                                   f'해당 템플릿이 없습니다: {template} (사용 가능: {", ".join(TEMPLATES)})'))
    defaults = debate_defaults(cfg)
    rounds = int(defaults['rounds'] if rounds is None else rounds)
    if not 0 <= rounds <= 4:
        raise CouncilError(ui_text('交叉质询轮数只能是 0–4。', 'Cross-examination rounds must be 0–4.', '교차 질의 라운드는 0–4만 가능합니다.'))
    specs = (a or defaults['a'], b or defaults['b']) + ((c,) if c else ())
    A, B, *rest = (Participant(s, cfg, strong, claude_backend, web=web) for s in specs)
    C3 = rest[0] if rest else None
    for P, selected in zip((A, B, C3), (a, b, c)):
        if P:
            check_relay(P, explicit_relay_spec(selected))
    mod = defaults['moderator'] if moderator is None else moderator
    M = None if mod in ('none', '无', '') else Participant(mod, cfg, strong, claude_backend)
    if M:
        check_relay(M, explicit_relay_spec(moderator))
    claude_fallback = Participant('claude', cfg, strong, backend='sub')
    stances = checked_stances(stances, 'abc' if c else 'ab')
    materials = build_materials(files, dirs, cfg)
    job = {'kind': 'debate', 'created': now(), 'source': source, 'question': question,
           'template': t, 'rounds': rounds, 'moderator': None, 'strong': bool(strong),
           'files': [os.path.abspath(f) for f in files or []], 'dirs': [os.path.abspath(x) for x in dirs or []],
           'out_dir': os.path.abspath(out_dir) if out_dir else None,
           'verify': cfg['debate']['verify_refs'] if verify is None else bool(verify)}
    if project_dir:
        job['project_dir'] = os.path.abspath(project_dir)
    if origin:
        job['origin'] = origin
    if stances:
        job['stances'] = stances
    if request_id:
        job['request_id'] = request_id
    seats = {'a': A, 'b': B, 'c': C3, 'moderator': M, 'claude_fallback': claude_fallback}
    adaptive = any(p and 'auto' in (p.model, p.effort) for p in seats.values())
    context, quota = choice_context(job, cfg) if adaptive else (job, {})
    for key, participant in seats.items():
        if participant:
            job[key] = participant.selected(context, cfg, quota, 'moderator' if key in ('moderator', 'claude_fallback') else 'debater')
    require_seen()
    if before_effect:
        before_effect()
    d = create_record('辩', question, job, materials)
    refresh(d)
    ensure_taskbar()
    return d


THREE_WAY = (('另一位顾问', '另外两位顾问'), ('另一位研究者', '另外两位研究者'), ('另一位审稿人', '另外两位审稿人'), ('仅对方', '仅其他方'),
             ('对方', '另外两位'), ('双方', '各方'))


def three_way(text):
    """把为两方写的模板文字改成三方的说法。只用于模板本身，不碰题目、材料和各方的发言；{占位符} 保持原样。"""
    parts = re.split(r'(\{[^{}\n]*\})', text)
    for i in range(0, len(parts), 2):
        for old, new in THREE_WAY:
            parts[i] = parts[i].replace(old, new)
    return ''.join(parts)


def three_way_mod(text):
    """主持人模板的三方版本。"""
    if '两位参与者（甲、乙）' in text:
        text = text.replace('两位参与者（甲、乙）', '三位参与者（甲、乙、丙）')
    else:
        text = '（本场共有三位参与者：甲、乙、丙。）\n' + text
    text = text.replace('例如（甲、乙）', '例如（甲、乙、丙）或（甲、乙）')
    return text.replace('甲的最强论点 / 乙的最强论点', '甲、乙、丙各自的最强论点').replace('双方', '各方')


def run_debate(d, job):
    return tracked_job(d, job, _run_debate)


DEBATE_STAGES = {'独立作答': ('独立作答', 'Independent answers', '독립 답변'), '交叉质询': ('交叉质询', 'Cross-examination', '교차 질의')}


def _statement_md(n, label, entry):
    """一份发言在 transcript.md 里的样子；没交成的写原因。"""
    return (f'\n### {n}（{label}）\n\n' + (entry.get('text') if 'text' in entry else '⚠ ' + entry['error']) + '\n'
            + ''.join(f'\n{ui_text(*WARNING_PREFIXES)}{w}\n' for w in entry.get('warnings', [])))


def _notes_md(notes, number):
    """逐行引用，补充里贴的轮次标题、代码围栏等不能改变记录结构。"""
    title = '主持人总结' if number == 'summary' else f'第 {number} 轮'
    return ''.join(f'\n## 用户中途补充（{title}）\n\n> ' + x['text'].replace('\n', '\n> ') + '\n'
                   for x in notes if x['round'] == number)


def _run_debate(d, job, run):
    cfg = run.cfg
    P = [Participant.from_dict(job['a'], cfg), Participant.from_dict(job['b'], cfg)]
    if job.get('c'):
        P.append(Participant.from_dict(job['c'], cfg))
    N = '甲乙丙'[:len(P)]
    original_labels = [_label(job[key], cfg) for key in 'abc' if job.get(key)]
    last_labels = original_labels.copy()
    session_models = {}
    three = len(P) == 3
    adapt = three_way if three else (lambda s: s)
    for n, X in zip(N, P):
        X.title = f'会商台·辩论{n}·{slug(job["question"], 20)}'
    o_name, x_name, w_open, w_cross = TEMPLATES[job['template']]
    rules_o, rules_x = adapt(fill(tpl('规则'), 字数=w_open)), adapt(fill(tpl('规则'), 字数=w_cross))
    stances = {k: v for k, v in (job.get('stances') or {}).items() if v in STANCE_RULES}
    side = ['\n\n' + STANCE_RULES[stances[k]] + STANCE_HONEST if k in stances else '' for k in 'abc'[:len(P)]]
    materials = job_materials(d, job, cfg)
    T = os.path.join(d, 'transcript.md')
    M = Participant.from_dict(job['moderator'], cfg) if job.get('moderator') else None
    moderator = M.engine if M else 'user'
    mlabel = M.label() if M else '无'
    previous = read_job_status(d)
    retry = previous.get('partial_round')
    saved_summary = None
    if M and retry is not None:
        offset = previous.get('summary_offset')
        if type(offset) is int or (previous.get('progress_detail') or {}).get('stage') == 'verify':
            with open(record_file(d, 'transcript.md'), 'rb') as f:
                f.seek(offset if type(offset) is int else previous['partial_offset'])
                tail = f.read().decode('utf-8').replace('\r\n', '\n')
            saved_summary = re.search(r'\n## 主持人总结（([^\n]+)）\n\n(.+)\n\Z', tail, re.S)
    run.actual_seats = dict(previous.get('actual_seats') or {})
    run.rejoin = bool(previous.get('rejoin'))
    run.spent = previous.get('spent') or {}
    if retry is None:
        wtext(T, f'# 会商记录\n\n- 问题：{job["question"]}\n- 模板：{job["template"]}　交叉质询最多 {job["rounds"]} 轮\n'
                 + (f'- 立场：{stance_line(stances)}\n' if stances else '')
                 + ''.join(f'- {n}：{"Antigravity" if X.engine == "antigravity" else X.label()}\n' for n, X in zip(N, P))
                 + f'- 主持人：{"Antigravity" if moderator == "antigravity" else mlabel}（只看到"{"、".join(N)}"，不知道谁是谁）\n- 开始：{now()}\n')
    else:
        run.live.data['flow'] = previous.get('flow', [])
        run.warnings = previous.get('warnings', [])
    uses_codex = any(X.engine == 'codex' for X in P)
    w0 = codex_weekly_used() if uses_codex else None
    t0 = time.time()
    round_starts = {}
    # 停在一轮中间且无人交稿时，断点仍是上一轮。新补充等到未开过的下一轮。
    begun = max(retry or 0, (previous.get('progress_detail') or {}).get('round') or 0)

    def advance(number, **status):
        # 和 note_job 在同一把锁里划分轮次：要么赶上这一轮，要么留给下一轮。
        with file_lock(record_file(d, 'flow.lock')):
            notes = rjson_strict(record_file(d, 'status.json'), 'status.json ').get('notes', [])
            if number == 'summary' or number > begun:
                for x in notes:
                    if x['round'] is None:
                        x['round'] = number
            run.status(publish=False, notes=notes, **status)
        refresh(d)
        return notes

    def ask_all(prompts, number, title):
        stage = ui_text(f'第 {number} 轮（{title}）', f'Round {number} ({DEBATE_STAGES.get(title, (0, title))[1]})',
                        f'{number}라운드 ({DEBATE_STAGES.get(title, (0, 0, title))[2]})')
        checkpoint = os.path.join(d, f'round-{number}.json')
        results, saved = {}, {}
        if retry is not None and number <= retry:
            saved = rjson_strict(checkpoint, os.path.basename(checkpoint))
            if (not saved or set(saved) - set(N) or any(not isinstance(v, dict) or not ('error' in v or 'text' in v)
                                                        for v in saved.values())
                    or number < retry and any('text' not in saved.get(n, {}) for n in N)):
                raise CouncilError(ui_text('轮次记录不完整', 'Incomplete round record', '라운드 기록이 불완전합니다'))
            results = {n: entry for n, entry in saved.items() if 'text' in entry}
            for i, (n, X) in enumerate(zip(N, P)):
                if n in results:
                    entry = results[n]
                    X.session_id = entry.get('session_id')
                    last_labels[i] = entry.get('label') or original_labels[i]
                    if X.engine == 'antigravity':
                        key = 'abc'[i]
                        recorded = run.actual_seats.get(key, job[key])
                        if 'model' in entry and any(entry.get(k) != recorded.get(k) for k in ('model', 'effort')):
                            recorded = {k: v for k, v in job[key].items() if k not in ('auto', 'choice_note', 'choice_i18n')}
                            recorded.update(model=entry['model'], effort=entry.get('effort'))
                        job[key] = recorded
                        X.model, X.effort = recorded['model'], recorded.get('effort')
                        run.choices = choice_lines(job)
                        session_models[i] = (ag_model_id(recorded.get('model'), recorded.get('effort')), X.session_id)
            if number < retry or saved_summary and len(results) == len(P):
                return [results[n]['text'] for n in N]
        missing = [i for i, n in enumerate(N) if n not in results]
        def ask_one(i):
            resolve_pending_ag(job, 'abc'[i], P[i], run, number)
            if i in session_models:
                model, session_id = session_models.pop(i)
                if not getattr(P[i], 'recovered', None):
                    # 刚放弃了等不到的旧对话：不能又把它接回来，要带上前几轮的内容另开新对话
                    keep = model == ag_model_id(P[i].model, P[i].effort) and not getattr(P[i], 'abandoned', False)
                    P[i].session_id = session_id if keep else None
            if number and P[i].engine == 'antigravity' and not P[i].session_id:
                excerpt = materials if len(materials) <= 8000 else materials[:6000] + '\n…\n' + materials[-2000:]
                question, source, speech = ui_text(
                    ('【原始问题】', '【材料摘要】', '【你在第 {r} 轮的发言】'),
                    ('[Original question]', '[Material excerpts]', '[Your statement in round {r}]'),
                    ('【원래 질문】', '【자료 발췌】', '【{r}라운드에서 한 발언】'), lang=cfg['panel'].get('lang', 'zh'))
                own = '\n\n'.join(speech.format(r=r) + '\n' + out[i] for r, out in hist)
                prompts[i] = f'{question}\n{job["question"]}\n\n{source}\n{excerpt}\n\n{own}\n\n{prompts[i]}'
            return run.ask('abc'[i], P[i], prompts[i], dirs=job['dirs'], timeout=call_limit(cfg, P[i].effort),
                           log_path=os.path.join(d, f'{N[i]}.log'))

        for i in missing:
            run.live.flow('assign', moderator, P[i].engine, seat='abc'[i])
        detail = {'stage': 'round', 'round': number, 'done': len(results), 'total': len(P)}
        notes = advance(number, state='running', progress=f'{stage} · {"、".join(N[i] for i in missing)}', progress_detail=detail)
        extra = ''.join('\n\n【用户中途补充】\n' + x['text'] + '\n请在这一轮里照此调整；和原问题冲突时，以这条补充为准。'
                        for x in notes if x['round'] == number)
        for i in missing:
            prompts[i] += extra
        offset = previous['partial_offset'] if number == retry else os.path.getsize(T)
        round_starts[number] = offset
        import concurrent.futures as cf
        with cf.ThreadPoolExecutor(len(P)) as ex:
            futs = {ex.submit(ask_one, i): i for i in missing}
            for fut in cf.as_completed(futs):
                i = futs[fut]
                n, X = N[i], P[i]
                try:
                    r = fut.result()
                except Exception as e:
                    results[n] = {'error': str(e)}
                    if isinstance(e, AgStartupError):
                        results[n].update(e.details)
                    run.failed_engine, run.failed_seat = X.engine, 'abc'[i]
                    run.live.flow('error', X.engine, moderator, str(e), 'abc'[i])   # 马上记下：别的席位可能还要写很久
                else:
                    results[n] = {'text': r['text'], 'warnings': r.get('warnings') or [], 'session_id': X.session_id}
                    if X.engine == 'antigravity':
                        results[n].update(model=X.model, effort=X.effort, label=X.label())
                    run.live.flow('statement', X.engine, moderator, seat='abc'[i])
                    stance = disagreement(r['text']) if number else None
                    if stance:
                        run.live.flow(stance, X.engine, moderator if three else P[1 - i].engine, seat='abc'[i])
                save_json(checkpoint, {**saved, **results})
                submitted = sum('text' in entry for entry in results.values())
                run.status(progress=f'{stage} · {submitted}/{len(P)}', progress_detail=dict(detail, done=submitted),
                           partial_round=number, partial_offset=offset)
        errors = [f'{n}（{X.label()}） · {results[n]["error"]}' for n, X in zip(N, P) if 'error' in results[n]]
        partial = 0 < len(errors) < len(P)
        heading = title + (' · ' + partial_label() if partial else '')
        chunks = [_notes_md(notes, number), f'\n## 第 {number} 轮 · {heading}\n']
        for i, (n, X) in enumerate(zip(N, P)):
            entry = results[n]
            label = entry.get('label') or (original_labels[i] if n in saved and 'text' in saved[n] else X.label())
            last_labels[i] = label
            chunks.append(_statement_md(n, label, entry))
        if number == retry:
            # 失败轮保持可读，直到重试结果可以一次替换。
            with open(T, 'rb') as f:
                prefix = f.read(offset).decode('utf-8').replace('\r\n', '\n')
            if not write_atomic(T, prefix + ''.join(chunks)):
                raise CouncilError(ui_text('无法保存', 'Could not save', '저장할 수 없음') + f' · {T}')
        else:
            append(T, ''.join(chunks))
        write_view(d)
        if errors:
            failures = [dict(results[n], round=number, seat=n, label=X.label()) for n, X in zip(N, P) if 'error' in results[n]]
            run.status(partial_round=number, partial_offset=offset, seat_errors=failures)
            if partial:
                run.status(progress_detail=dict(detail, stage='partial', done=len(P) - len(errors)))
                raise PartialRoundError(partial_label() + ' · ' + '\n'.join(errors))
            raise CouncilError('\n'.join(errors))
        return [results[n]['text'] for n in N]

    def others(i, outs):
        if not three:
            return outs[1 - i]
        return '\n\n'.join(f'【{N[k]}的意见】\n{o}' for k, o in enumerate(outs) if k != i)

    po = fill(adapt(tpl(o_name)), 问题=job['question'], 材料=materials, 规则=rules_o)
    wtext(os.path.join(d, '提示_开场.md'), run.prefix + po + ''.join(f'\n\n（{n}）{s}' for n, s in zip(N, side) if s))
    outs = ask_all([po + s for s in side], 0, '独立作答')
    hist, early, wrapped = [(0, outs)], False, False
    x_tpl = adapt(tpl(x_name))
    for r in range(1, job['rounds'] + 1):
        asked = rjson(record_file(d, 'status.json')) or {}
        if (retry is None or r > retry) and asked.get('wrapup') and r > (asked.get('wrapup_after') or 0):
            wrapped = True   # 用户要求到此收尾：不再开新一轮。接着跑时，按下时正在进行的那一轮照常补完，哪怕还没人交稿
            if not saved_summary:
                append(T, '\n> ' + ui_text('按要求到此收尾，不再开新一轮。', 'Wrapped up on request. No further rounds.',
                                           '요청에 따라 여기서 마무리합니다. 새 라운드는 열지 않습니다.') + '\n')
            break
        prompts = [fill(x_tpl, 轮次=r, 对方=others(i, outs), 规则=rules_x) + side[i] for i in range(len(P))]
        outs = ask_all(prompts, r, '交叉质询')
        hist.append((r, outs))
        if all(converged(o) for o in outs):
            if r < job['rounds']:
                with file_lock(record_file(d, 'flow.lock')):
                    notes = rjson_strict(record_file(d, 'status.json'), 'status.json ').get('notes', [])
                    if r < begun or any(x['round'] is None for x in notes):
                        continue
                    # 关上收件口再放锁，避免刚判定一致又收进一句要给下一轮的话。
                    early = True
                    if not saved_summary:
                        set_status(d, publish=False, rounds_used=r)
            if not saved_summary:
                append(T, f'\n> {"三方" if three else "双方"}都表示已无实质分歧，质询结束。\n')
            break

    body = ''
    fallback_choice = None
    run.rounds_used = len(hist) - 1
    if saved_summary:
        mlabel, body = saved_summary.groups()
        used = previous.get('moderator_used', job['moderator'])
        if used:
            moderator = used['engine']
            fallback_choice = used
            run.live.bind('mod', Participant.from_dict(used, cfg))
        else:
            moderator = 'user'
            run.live.remove_seat('mod')
    elif M:
        # 总结阶段被中断时可以从最后一轮续跑：已保存的发言不会重复，只补主持人总结。
        last_round = max(round_starts)
        used = dict(job['moderator'], label=mlabel)
        notes = advance('summary', moderator_used=used, progress=ui_text('主持人总结中', 'Moderator summarizing', '진행자 요약 중'),
                        progress_detail={'stage': 'summary'}, partial_round=last_round, partial_offset=round_starts[last_round])
        if tail := _notes_md(notes, 'summary'):
            append(T, tail)
        M.title = f'会商台·主持·{slug(job["question"], 20)}'
        record = []
        for r, outs in hist:
            record.extend('【用户中途补充】\n' + x['text'] for x in notes if x['round'] == r)
            record.extend(f'### 第 {r} 轮 · {n}\n\n{o}' for n, o in zip(N, outs))
        record.extend('【用户中途补充】\n' + x['text'] for x in notes if x['round'] == 'summary')
        record_md = '\n\n'.join(record)
        m_tpl = tpl('主持')
        extra = tpl('主持_选题附加') if job['template'] == '选题' else ''
        if three:
            m_tpl, extra = three_way_mod(m_tpl), extra.replace('双方', '各方')
        if stances:
            extra += (f'\n\n【立场安排】{stance_line(stances)}。立场是事先分配的，只说明谁负责论证哪一边，不代表他们自己的判断；'
                      '评判仍然只看论证和证据。')
        pm = fill(m_tpl, 问题=job['question'], 记录=record_md, 附加=extra)
        try:
            resolve_pending_ag(job, 'moderator', M, run)
            mlabel = M.label()
            resolved = dict(job['moderator'], label=mlabel)
            if used != resolved:
                run.status(moderator_used=resolved)
                used = resolved
            body = run.ask('mod', M, pm, persist=False, timeout=call_limit(cfg, M.effort), log_path=os.path.join(d, '主持.log'))['text']
        except CouncilError as e:
            # 三方任何一个都能当主持人；指定的那位出错时，依次请另外两位接手
            errs = [f'{M.label()}：{e}']
            run.live.flow('error', M.engine, 'user', str(e), 'mod')
            for alt in [x for x in member_engines() if x != M.engine]:
                try:
                    if alt == 'claude' and 'claude_fallback' in job:
                        if not job['claude_fallback']:
                            continue
                        selected = dict(job['claude_fallback'], backend='sub')
                    elif alt == 'antigravity':
                        selected = Participant(alt, cfg, strong=job.get('strong', False)).to_dict()
                    else:
                        context, quota = choice_context(job, cfg)
                        selected = Participant(alt, cfg, strong=job.get('strong', False)).selected(context, cfg, quota, 'moderator')
                    M2 = Participant.from_dict(selected, cfg)
                    if alt == 'antigravity':
                        alternate = dict(job, moderator=selected)
                        resolve_pending_ag(alternate, 'moderator', M2, run)
                        selected = alternate['moderator']
                    check_relay(M2, False)   # 旧任务没有明确授权替补使用中转站
                    M2.title = M.title
                    # 面板据此把"主持"换成接手的那位（动画、记录标题里的主持人头像都跟着换）
                    run.live.bind('mod', M2)
                    run.choices = choice_lines(dict(job, moderator=selected))
                    used = dict(selected, label=M2.label(), note=ui_text(f'原定 {M.label()} 出错，已换人',
                                                                        f'Replaced {M.label()} after an error', f'{M.label()} 오류로 진행자 교체'))
                    run.status(progress=ui_text(f'主持人出错，{WIN_NAMES.get(alt, alt)} 接替主持总结中',
                                               f'Moderator failed. {WIN_NAMES.get(alt, alt)} is taking over the summary',
                                               f'진행자 오류. {WIN_NAMES.get(alt, alt)}이(가) 요약을 이어받는 중'),
                               moderator_used=used)
                    body = run.ask('mod', M2, pm, persist=False, timeout=call_limit(cfg, M2.effort), log_path=os.path.join(d, '主持.log'))['text']
                    moderator = M2.engine
                    fallback_choice = selected
                    mlabel = f'{M2.label()}（原主持人出错，已换人：{e}）'
                    break
                except CouncilError as e2:
                    errs.append(f'{alt}：{e2}')
                    run.live.flow('error', alt, 'user', str(e2), 'mod')
            else:
                body, mlabel = f'（主持人总结失败：{"；".join(errs)}。请直接阅读完整记录。）', '无'
                moderator = 'user'
                run.live.remove_seat('mod')
                used = None
        if moderator != 'user':
            run.live.flow('summary', moderator, 'user', seat='mod')
        run.status(moderator_used=used, summary_offset=os.path.getsize(T))
        append(T, f'\n## 主持人总结（{mlabel}）\n\n{body}\n')
        write_view(d)

    ref_md = ''
    if job.get('verify'):
        refs = extract_refs([x for _, outs in hist for x in outs])
        if refs:
            run.status(progress=ui_text(f'核验讨论中提到的 {len(refs)} 条文献', f'Verifying {len(refs)} references mentioned in the discussion',
                                       f'토론에서 언급된 문헌 {len(refs)}건 검증 중'),
                       progress_detail={'stage': 'verify', 'done': 0, 'total': len(refs)})
            ref_md = verify_refs_md(refs, d)
            run.live.flow('verify', 'system', moderator)
    w1 = codex_weekly_used() if uses_codex else None
    S = os.path.join(d, 'summary.md')
    head = (f'# 会商结论\n\n- 问题：{job["question"]}\n- ' + '　'.join(f'{n}：{label}' for n, label in zip(N, last_labels))
            + (f'\n- 立场：{stance_line(stances)}（事先分配）' if stances else '')
            + f'\n- 主持人：{mlabel}\n'
            f'- 交叉质询：{len(hist) - 1} 轮{"（" + ("三方" if three else "双方") + "提前达成一致）" if early else "（按要求提前收尾）" if wrapped else ""}'
            f'　用时：约 {max(1, round((time.time() - t0) / 60))} 分钟\n'
            + (f'- Codex 周额度已用：{w0}% → {w1}%\n' if w0 is not None and w1 is not None else '')
            + ''.join(f'- ⚠ {w["seat"]} · {w["engine"]}：{w["message"]}\n' for w in run.warnings)
            + f'- 完整记录：{T}\n')
    wtext(S, head + '\n' + (body or '（没有设主持人，请直接阅读完整记录。）') +
          (f'\n\n## 参考文献核验（OpenAlex 自动检索，仅供参考）\n\n{ref_md}\n' if ref_md else '\n')
          + ''.join('\n> ' + line + '\n' for line in choice_lines(dict(job, moderator=fallback_choice or job.get('moderator')))))
    export = export_result(d, job)
    run.status(state='done', progress=ui_text(*STATE_LABELS['done']), progress_detail={'stage': 'done'}, finished=now(), summary_file=S, transcript=T,
               partial_round=None, partial_offset=None, error=None, seat_errors=None, spent=None, **total_cost(list(run.spent.values())), **export,
               seconds=round(time.time() - t0),
               sessions=[{'engine': X.engine, 'id': X.session_id} for X in P if X.session_id])   # 删除记录时一并清理
    return S


# ---------------------------------------------------------------- 文献核验（OpenAlex，不发送任何个人信息）
def extract_refs(texts, cap=40):
    seen, out = set(), []
    for text in texts:
        in_refs = False
        for line in (text or '').splitlines():
            line = line.strip()
            heading = re.match(r'^(?:#+\s*)?(?:\*\*|__)?【参考文献】(?:\*\*|__)?[：:]?\s*', line)
            if heading:
                in_refs = True
                line = line[heading.end():]
            if not in_refs or not line:
                continue
            if re.match(r'^(?:#|【|>|```|~~~|(?:\*\*|__).+(?:\*\*|__)[:：]?$|[-=_*]{3,}$|.{1,50}[:：]$'
                        r'|\[[^\d\]]+\]$|[一二三四五六七八九十]+、|附录|备注|附件|Appendix\b|Notes?\b|부록|메모)', line, re.I):
                in_refs = False
                continue
            s = re.sub(r'^(?:[-*•·]|\d+(?:\.(?!\d)|[、)）])|\[\d+\])\s*', '', line).strip()
            if (out and s == line and re.fullmatch(r'\S{1,80}', line)
                    and re.search(r'(?i)(?:[-/]|\bdoi\s*[:：]?|doi\.org/?|\b10\.\d{4,9})$', out[-1])):
                out[-1] += line   # DOI 在行尾断开，这一行是它的后半截：接上，不要拿前半截去查
                continue
            # 无 DOI 时只接受作者、年份、题名齐全的引文，不能把普通段落当成检索词。
            if not re.search(r'\b10\.\d{4,9}/\S+', s):
                ref = re.match(r'^([^\d\W].{0,180}?)[\s,(（，.]+(?:19|20)\d{2}[a-z]?\s*[)）.,:，。：]+\s*\S.{2,}', s)
                if not ref:
                    continue
                names = re.findall(r'[^\W\d_]+', ref[1])
                if any((w.islower() and w not in ('et', 'al', 'and', 'de', 'der', 'van', 'von', 'da', 'di', 'la'))
                       or re.fullmatch(r'[\u3400-\u9fff가-힣]{6,}', w) for w in names):
                    continue
            key = re.sub(r'\W+', '', s.lower())[:120]
            if key not in seen:
                seen.add(key)
                out.append(s)
    return out[:cap]


def _get_json(url, timeout=15):
    from urllib import request
    req = request.Request(url, headers={'User-Agent': 'ai-council/' + VERSION})
    for attempt in range(3):
        try:
            with request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or attempt == 2:
                raise
            try:   # 检索服务限流：按它说的等一下再试，最多再试两次
                wait = min(5, max(1, int(e.headers.get('Retry-After')))) if e.headers else 1
            except (TypeError, ValueError):
                wait = 1 + attempt
            time.sleep(wait)


def _tokens(s):
    return {w for w in re.findall(r'[a-z0-9]+', (s or '').lower()) if len(w) > 2}


def _fmt(w):
    venue = ((w.get('primary_location') or {}).get('source') or {}).get('display_name') or ui_text('来源不明', 'Unknown source', '출처 미상')
    doi = (w.get('doi') or '').replace('https://doi.org/', '')
    return f'{w.get("title")}（{w.get("publication_year")}，{venue}{"，" + doi if doi else ""}）'


_VERDICT_TEXT = {
    'doi_ok': ('✅ DOI 存在，标题相符', '✅ DOI and title match', '✅ DOI와 제목 일치'),
    'doi_only': ('✅ DOI 存在', '✅ DOI found', '✅ DOI 확인됨'),
    'doi_title': ('⚠️ DOI 存在，但对应的论文标题不同', '⚠️ DOI found, title differs', '⚠️ DOI 확인됨, 제목 불일치'),
    'doi_none': ('❌ 这个 DOI 不存在', '❌ DOI not found', '❌ DOI를 찾을 수 없음'),
    'found': ('✅ 找到', '✅ Found', '✅ 확인됨'),
    'found_year': ('❓ 标题相近，年份不符', '❓ Similar title, year differs', '❓ 유사한 제목, 연도 불일치'),
    'similar': ('❓ 只找到相近的', '❓ Only similar works found', '❓ 유사한 문헌만 찾음'),
    'not_found': ('❌ 没找到，可能是编造或记错', '❌ No match found. Check the citation.', '❌ 일치하는 문헌 없음. 인용 정보를 확인하세요.'),
    'zh': ('— 中文文献，请人工核实', '— Check this Chinese reference manually', '— 중국어 문헌은 직접 확인하세요'),
    'net': ('— 未能核验（网络）', '— Network error during verification', '— 네트워크 오류로 확인하지 못함'),
    'error': ('— 未能核验', '— Could not verify', '— 확인하지 못함'),
}


# DOI 的末尾没有固定写法：Markdown 链接、反引号、竖线、中文括号、中日韩引号、网址参数都可能紧贴在它后面。
# 先按「不可能属于 DOI 的符号」切出最可能的写法，再保留一个只按空白切的宽松写法；核验时依次试，不要拿被截歪的字符串去判「不存在」。
_DOI_START = re.compile(r'10\.\d{4,9}/')
_DOI_STOP = re.compile('[\\s<>"\'`|“”‘’「」『』《》〈〉【】（），；：、。！？…\u3000-\u303f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uff00-\uffef]')


def _doi_trim(s, url=False):
    close, stack = {')': '(', ']': '[', '}': '{'}, []
    for i, ch in enumerate(s):
        if ch in '([{':
            stack.append(ch)
        elif ch in close:
            if stack and stack[-1] == close[ch]:
                stack.pop()
            else:
                s = s[:i]   # 没有配对的右括号：它属于 DOI 外面的写法，如 [doi](网址)、(doi:…)
                break
    if url:
        s = re.split(r'[?#]', s, maxsplit=1)[0]   # 网址里的参数和锚点
    while s and (_DOI_STOP.match(s[-1]) or s[-1] in '.,;:!?*_~([{'):
        s = s[:-1]   # 紧贴在后面的标点、括号、引号
    return s


def _doi_candidates(line, start):
    """从 start 起取出可能的 DOI 写法（最可能的在前）和「疑似被截断」的标记。"""
    rest = line[start:]
    url = bool(re.search(r'(?i)(?:https?://|www\.)\S*$', line[:start]))
    loose = re.match(r'\S+', rest)[0]
    stop = _DOI_STOP.search(loose)
    found = []
    for text in (loose[:stop.start()] if stop else loose, loose):
        doi = _doi_trim(text, url)
        if _DOI_START.match(doi) and len(doi.split('/', 1)[1]) > 1 and doi not in found:
            found.append(doi)
    broken = not found or found[0].endswith(('-', '/'))   # 行尾断开的 DOI 只剩前半截
    return found or [_doi_trim(loose, url)], broken


def _doi_registered(doi):
    """DOI 注册中心（doi.org）里有没有这个 DOI：True / False；查不了（网络、限流、没写清）返回 None。OpenAlex 不收录所有 DOI，所以它的 404 不能直接当成不存在。"""
    try:
        reply = _get_json('https://doi.org/api/handles/' + urllib.parse.quote(doi, safe='/:'))
    except urllib.error.HTTPError as e:
        return False if e.code == 404 else None
    except Exception:
        return None
    code = reply.get('responseCode') if isinstance(reply, dict) else None
    return True if code == 1 else False if code == 100 else None


def verify_ref(line):
    doi_m = None
    try:
        doi_m = _DOI_START.search(line)
        if not doi_m:   # 全角数字、被网址编码的斜杠
            tidy = unicodedata.normalize('NFKC', line).replace('%2F', '/').replace('%2f', '/')
            if _DOI_START.search(tidy):
                line = tidy
                doi_m = _DOI_START.search(line)
        if not doi_m and not re.search(r'[A-Za-z]{4,}', line):
            return '— 中文文献，请人工核实', ''
        citation = (line[:doi_m.start()] if doi_m else line).strip()
        citation = re.sub(r'(?i)(?:https?://(?:dx\.)?doi\.org/|doi\s*[:：]?)?\s*$', '', citation.rstrip(' (（['))
        year = re.search(r'\b(?:19|20)\d{2}\b', citation)
        after_year = citation[year.end():].lstrip(' )）.,，。;；:：') if year else citation
        title = re.split(r'\.\s+|。', after_year, maxsplit=1)[0].strip('“”" .，,;；')
        author = _tokens(citation[:year.start()]) if year else set()
        def similarity(candidate):
            # 逗号可能属于题名，也可能分隔后面的期刊名。只匹配从题名开头开始的完整候选。
            if candidate and title.casefold() == candidate.casefold():
                return 1.0
            if candidate and ' ' in candidate and title.casefold().startswith(candidate.casefold()) and title[len(candidate):].startswith((',', '，')):
                return 0.95
            expected, actual = _tokens(title), _tokens(candidate)
            if expected and actual:
                return len(expected & actual) / max(len(expected), len(actual))
            clean = lambda s: ''.join(ch for ch in (s or '').casefold() if ch.isalnum())
            return float(bool(clean(title)) and clean(title) == clean(candidate))
        if doi_m:
            candidates, broken = _doi_candidates(line, doi_m.start())
            gone, first = [], None
            for doi in candidates:
                try:
                    w = _get_json('https://api.openalex.org/works/doi:' + urllib.parse.quote(doi, safe='/:'))
                except urllib.error.HTTPError as e:
                    if e.code != 404:
                        raise
                    gone.append(doi)
                    continue
                ok = not title or similarity(w.get('title')) >= 0.8
                result = (('✅ DOI 存在，标题相符' if title else '✅ DOI 存在') if ok else '⚠️ DOI 存在，但对应的论文标题不同'), _fmt(w)
                if ok:
                    return result
                first = first or result   # 标题对不上：再试一下另一种写法，都不行才报这个
            if first:
                return first
            # OpenAlex 没有它。OpenAlex 不收录所有 DOI，写法也可能切歪了：只有 DOI 注册中心也明确说没有，才说不存在
            known = [_doi_registered(doi) for doi in gone]
            if any(known):
                return '✅ DOI 存在', ''
            if all(k is False for k in known) and not broken:
                return '❌ 这个 DOI 不存在', ''
            return '— 未能核验', ''
        guess = title[:200]
        api = 'https://api.openalex.org/works?per-page=5&'
        res = _get_json(api + 'filter=title.search:' + urllib.parse.quote(guess)).get('results') or []
        if not res:
            res = _get_json(api + 'search=' + urllib.parse.quote(guess)).get('results') or []
        best, score = None, 0.0
        years = set(re.findall(r'(?:19|20)\d{2}', line))
        def rank(w, sc):
            names = ' '.join((a.get('author') or {}).get('display_name') or '' for a in w.get('authorships') or [])
            return round(sc, 2), str(w.get('publication_year')) in years, bool(author & _tokens(names))
        tied = False
        for w in res:
            sc = similarity(w.get('title'))
            if sc and (best is None or rank(w, sc) > rank(best, score)):
                best, score, tied = w, sc, False
            elif best and rank(w, sc) == rank(best, score):
                tied = True
        if best and score >= 0.8 and not tied:
            if years and str(best.get('publication_year')) not in years:
                return '❓ 标题相近，年份不符', _fmt(best)
            return '✅ 找到', _fmt(best)
        if best and score >= 0.55:
            return '❓ 只找到相近的', _fmt(best)
        return '❌ 没找到，可能是编造或记错', ''
    except urllib.error.HTTPError as e:
        return '— 未能核验（网络）', ''
    except OSError:
        return '— 未能核验（网络）', ''
    except Exception:
        return '— 未能核验', ''


def verify_kind(v):
    """核验结果归到工作室分拣台的三格：verified 核实 / doubtful 存疑 / missing 查无此文；'—' 开头（中文文献、网络失败）不归格。
    和面板 verifyCountsOf() 读核验表的规则一致。"""
    if v.startswith('✅'):
        return 'doubtful' if ('年份与引用不一致' in v or '标题不同' in v) else 'verified'
    if v.startswith('❌'):
        return 'missing'
    if v.startswith(('⚠', '❓')):
        return 'doubtful'
    return None


_VERIFY_HEADER = ('| # | 讨论中提到的文献 | 核验结果 | 检索到的最接近文献 |',
                  '| # | Reference | Verification | Closest match |',
                  '| # | 인용 문헌 | 검증 결과 | 가장 유사한 문헌 |')
_VERIFY_FOOTER = ('自动检索只能发现明显的问题。引用前请逐条核对文献及其内容。',
                  'Automated checks only flag obvious issues. Check each source and how it was cited before using it.',
                  '자동 검색으로는 명백한 오류만 찾을 수 있습니다. 인용하기 전에 출처와 인용 내용을 직접 확인하세요.')


def _verification_view(text, st):
    """只翻译最后一节中由本工具写入的核验表，保留原始总结文件。"""
    headings = list(_VERIFY_RE.finditer(text))
    if not headings:
        return text
    start = headings[-1].end()
    lines = text[start:].split('\n')
    codes = st.get('verify_codes')
    lang = load_cfg()['panel'].get('lang', 'zh')
    for i, line in enumerate(lines):
        if line in _VERIFY_HEADER:
            lines[i] = ui_text(*_VERIFY_HEADER, lang=lang)
        elif line in _VERIFY_FOOTER:
            lines[i] = ui_text(*_VERIFY_FOOTER, lang=lang)
        elif line.startswith('| '):
            cells = line.split('|')
            if len(cells) != 6 or not re.fullmatch(r'\s*[1-9]\d?\s*', cells[1]):
                continue
            n = int(cells[1]) - 1
            code = codes[n] if isinstance(codes, list) and n < len(codes) else _VERDICTS.get(_VERDICT_KEY(cells[3]))
            if isinstance(code, str) and code in _VERDICT_TEXT:
                cells[3] = ' ' + ui_text(*_VERDICT_TEXT[code], lang=lang) + ' '
                lines[i] = '|'.join(cells)
    return text[:start] + '\n'.join(lines)


def verify_refs_md(refs, d=None):
    """d 不为空时，每核完一条就把三格计数写进 status.json 的 verify_counts（面板据此让工作室分拣台边核边分）。"""
    esc = lambda s: (s or '').replace('|', '｜').replace('\n', ' ')
    codes = []
    lang = load_cfg()['panel'].get('lang', 'zh')
    rows = [ui_text(*_VERIFY_HEADER, lang=lang), '|---|---|---|---|']
    counts = {'verified': 0, 'doubtful': 0, 'missing': 0}
    for i, r in enumerate(refs, 1):
        try:
            v, m = verify_ref(r)
            code = _VERDICTS.get(_VERDICT_KEY(v), 'error')
            m = esc(m)
        except Exception:
            code, m = 'error', ''
        codes.append(code)
        v = ui_text(*_VERDICT_TEXT[code], lang=lang)
        k = verify_kind(v)
        if k:
            counts[k] += 1
        if d:
            try:
                set_status(d, verify_codes=codes.copy(), verify_counts=dict(counts, done=i, total=len(refs)),
                           progress_detail={'stage': 'verify', 'done': i, 'total': len(refs)})
            except Exception:
                pass
        rows.append(f'| {i} | {esc(r)} | {v} | {m} |')
        time.sleep(0.15)
    return '\n'.join(rows) + '\n\n' + ui_text(*_VERIFY_FOOTER, lang=lang)


# ---------------------------------------------------------------- Codex 额度（读最近会话记录的尾部）
def _codex_quota_lines(path):
    """先倒查末尾 64 KiB 的完整行；未命中时拼回跨界行，查完原有的 4 MiB 窗口。"""
    try:
        with open(path, 'rb') as fh:
            end = fh.seek(0, 2)
            start = max(0, end - 4 * 1024 * 1024)
            split = max(0, end - 64 * 1024)
            fh.seek(split)
            tail = fh.read()
            if split:
                boundary = re.search(rb'[\r\n]', tail)
                if boundary:
                    yield from reversed(tail[boundary.end():].splitlines())
                    tail = tail[:boundary.start()]
                fh.seek(start)
                tail = fh.read(split - start) + tail
            yield from reversed(tail.splitlines())
    except OSError:
        return


def codex_quota():
    """取主额度最近一次采样。顶层保留周窗口字段，five_hour 为同次采样的 5 小时窗口。"""
    profile = codex_home()
    files = []
    for path in glob.iglob(os.path.join(glob.escape(profile), 'sessions', '*', '*', '*', 'rollout-*.jsonl')):
        try:
            files.append((os.path.getmtime(path), path))
        except OSError:
            continue
    best = None
    now_ts = time.time()
    for _, f in sorted(files, reverse=True)[:8]:
        for line in _codex_quota_lines(f):
            if b'"rate_limits"' not in line:
                continue
            try:
                ev = json.loads(line)
                rl = ev['payload']['rate_limits']
                ts = dt.datetime.fromisoformat(ev['timestamp'].replace('Z', '+00:00')).timestamp()
            except (AttributeError, KeyError, TypeError, ValueError, OSError, OverflowError):
                continue
            if not isinstance(rl, dict) or rl.get('limit_id') not in (None, 'codex'):
                continue
            windows = {}
            for w in (rl.get('primary'), rl.get('secondary')):
                if not isinstance(w, dict) or w.get('window_minutes') not in (300, 10080):
                    continue
                used, reset = w.get('used_percent'), w.get('resets_at')
                if type(used) not in (int, float) or not 0 <= used <= 100:
                    continue
                if reset is not None and type(reset) not in (int, float):
                    continue
                minutes = w['window_minutes']
                win = {'used': used, 'resets_at': reset, 'sampled_ts': ts}
                if (reset if reset is not None else ts + minutes * 60) <= now_ts:
                    win.update(used=None, reset_passed=True)
                windows[minutes] = win
            if windows:
                if not best or ts > best['sampled_ts']:
                    week = windows.get(10080, {'used': None, 'resets_at': None})
                    best = dict(week, sampled_ts=ts, plan=rl.get('plan_type'), five_hour=windows.get(300))
                break
    return best


def codex_weekly_used():
    q = codex_quota()
    return round(q['used']) if q and q.get('used') is not None else None


# ---------------------------------------------------------------- 后台运行、实时窗口、查询
def pid_birth(pid):
    """PID 重用时用创建时间识别原进程，无法取得时使用存活检查。"""
    try:
        if IS_WIN:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL('kernel32', use_last_error=True)
            k32.OpenProcess.restype = wintypes.HANDLE
            h = k32.OpenProcess(0x1000, False, int(pid))
            if h:
                try:
                    times = [ctypes.c_ulonglong() for _ in range(4)]
                    if k32.GetProcessTimes(wintypes.HANDLE(h), *(ctypes.byref(t) for t in times)):
                        return str(times[0].value)
                finally:
                    k32.CloseHandle(wintypes.HANDLE(h))
        elif sys.platform.startswith('linux'):
            with open(f'/proc/{int(pid)}/stat', encoding='ascii') as f:
                return f.read().rsplit(')', 1)[1].split()[19]
    except (OSError, IndexError, ValueError, AttributeError):
        pass
    return None


def _require_runner_start(d, st, pid=None, token=None):
    if st['state'] == 'queued' and not st.get('stale_reason'):
        if not st.get('pid') and not st.get('runner_claimed'):
            return
        if st.get('runner_token'):
            # 虚拟环境、uv 的 python.exe 只是转发器，真正的执行进程号和记下的不同：有令牌就只认令牌，不看进程号。
            # 令牌随机、只交给自己启动的那个进程；父进程号对得上但没有令牌的，不能认领。
            if token and st.get('runner_claimed') is False and str(st['runner_token']) == str(token):
                return
        elif pid and st.get('pid') == pid and st.get('runner_claimed') is False:
            return
    if st.get('stale_reason') == 'exited':
        # Older runners checkpointed seats before storing the transcript offset.
        detail = st.get('progress_detail') or {}
        number = detail.get('round') if detail.get('stage') == 'round' else None
        if type(number) is int and 0 <= number <= 4:
            saved = rjson(record_file(d, f'round-{number}.json'))
            if isinstance(saved, dict) and any(isinstance(v, dict) and v.get('text') for v in saved.values()):
                if st.get('partial_round') != number or type(st.get('partial_offset')) is not int:
                    transcript = Path(record_file(d, 'transcript.md')).read_bytes()
                    header = re.search(fr'(?m)^## 第 {number} 轮 · '.encode(), transcript)
                    st.update(partial_round=number, partial_offset=header.start() if header else len(transcript))
    if ((st['state'] in ('error', 'interrupted') or st.get('stale_reason') == 'exited' and
         (st.get('progress_detail') or {}).get('stage') in ('round', 'partial', 'summary', 'verify'))
            and type(st.get('partial_round')) is int and st['partial_round'] >= 0
            and type(st.get('partial_offset')) is int and st['partial_offset'] >= 0):
        if rjson_strict(record_file(d, 'job.json'), 'job.json ').get('kind') == 'debate':
            return
    raise CouncilError(ui_text('当前任务状态无法启动', 'Job cannot start in its current state',
                               '현재 작업 상태에서는 시작할 수 없습니다'))


@contextmanager
def _runner_claim(d, pid=None, token=None):
    d = _panel_record_dir(d)
    with file_lock(record_file(d, 'flow.lock')):
        marker = record_file(d, 'deleting.json')
        if os.path.exists(marker):
            owner = rjson_strict(marker, 'deleting.json ')
            birth = pid_birth(owner['pid']) if owner.get('pid') and owner.get('birth') else None
            if pid_alive(owner.get('pid')) and not (birth and birth != owner.get('birth')):
                raise CouncilError(ui_text('记录正在删除', 'Record deletion in progress', '기록을 삭제하는 중입니다'))
            os.remove(marker)
        before = read_job_status(d)
        try:
            _require_runner_start(d, before, pid, token)
            if before.get('stale_reason') == 'exited':
                set_status(d, publish=False, partial_round=before['partial_round'], partial_offset=before['partial_offset'])
            yield before
        except (Exception, KeyboardInterrupt) as exc:
            current = rjson(record_file(d, 'status.json')) or {}
            if (current.get('state') == 'queued' and not current.get('runner_claimed')
                    and (not current.get('pid') or current['pid'] == pid or token and current.get('runner_token') == token)):
                msg = ui_text('任务启动失败', 'Job launch failed', '작업 시작 실패') + f' · {exc}'
                set_status(d, publish=False, state='error', progress=msg, error=msg, finished=now())
            raise


# 中间进程：启动执行进程后立刻退出，执行进程的父进程就不在了。宿主关窗时按进程树结束（taskkill /T），
# DETACHED_PROCESS 仍是发起方的子进程会被一起杀；断开父子关系才不会连带。CREATE_BREAKAWAY_FROM_JOB 在这台机器上被拒绝，不能用。
# 能做到的只有「断开父子关系」，管不到作业对象：发起方若在设了「关闭即结束」又不许子进程脱离的作业里，后台任务仍会随它一起结束
# （不改用 WMI 启动就绕不开；常见宿主的作业都允许脱离，实测正常）。所以说「后台任务和发起的窗口分开」，别说「彻底分开」。
_DETACH_LAUNCHER = (
    'import subprocess,sys\n'
    'log,cwd,flags=sys.argv[1],sys.argv[2],int(sys.argv[3])\n'
    'kw=dict(stdin=subprocess.DEVNULL,cwd=cwd,close_fds=True)\n'
    "kw.update(creationflags=flags) if flags else kw.update(start_new_session=True)\n"
    "with open(log,'ab') as f:\n"
    '    p=subprocess.Popen(sys.argv[4:],stdout=f,stderr=f,**kw)\n'
    "sys.stdout.write(str(p.pid)+'\\n')\n"
    'sys.stdout.flush()\n')


def start_detached(argv, cwd, log_path=os.devnull, flags=DETACHED, env=None):
    """起一个不属于本进程后代的后台进程，输出写进 log_path，返回它的 pid。"""
    with open(log_path, 'ab') as log:
        # python -c 会先从当前文件夹找模块，那里常常是用户的项目，里面的 types.py、locale.py 会被执行：-I 不看当前文件夹，cwd 也不留在那里
        mid = subprocess.Popen([sys.executable, '-I', '-S', '-c', _DETACH_LAUNCHER, log_path, cwd, str(flags), *argv], cwd=HOME,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, close_fds=True, env=env,
                               creationflags=NO_WINDOW if IS_WIN else 0)
    try:
        line = mid.stdout.readline()
        mid.wait(timeout=10)
    except Exception:
        mid.kill()
        raise
    finally:
        mid.stdout.close()
    try:
        return int(line)
    except (TypeError, ValueError):
        raise OSError(ui_text('启动进程没有返回进程号', 'The launcher did not return a process ID', '실행기가 프로세스 ID를 반환하지 않았습니다')) from None


def _wait_pid_exit(pid, timeout):
    """等 pid 退出，最多 timeout 秒；返回它是否已退出。"""
    end = time.monotonic() + timeout
    while pid_alive(pid):
        if time.monotonic() >= end:
            return False
        time.sleep(0.02)
    return True


def _kill_pid(pid):
    try:
        os.kill(pid, signal.SIGTERM)   # Windows 上等同 TerminateProcess
    except OSError:
        pass


def spawn_runner(d):
    with _runner_claim(d) as before:
        try:
            token = uuid.uuid4().hex   # 一次性认领令牌：只通过环境变量交给自己启动的执行进程
            pid = start_detached([sys.executable, '-X', 'utf8', os.path.abspath(__file__), 'run', d], HOME,
                                 os.path.join(d, 'runner.log'), env={**os.environ, RUNNER_TOKEN_ENV: token})
            try:
                set_status(d, publish=False, state='queued', pid=pid, pid_birth=pid_birth(pid), runner_claimed=False,
                           runner_token=token, new_attempt=before.get('stale_reason') == 'exited')
            except (OSError, CouncilError):
                if pid_alive(pid):
                    _kill_pid(pid)
                raise
        except (CouncilError, OSError) as e:
            msg = ui_text('后台任务启动失败', 'Runner launch failed', '작업 실행 실패') + f' · {e}'
            try:
                set_status(d, publish=False, state='error', progress=msg, error=msg, finished=now())
            except TerminalSaveError as save_err:
                msg += f' · {save_err}'
            launch_error = CouncilError(f'{msg} · {os.path.basename(d)}')
            launch_error.__cause__ = e
        else:
            launch_error = None
    if launch_error:
        refresh(d)
        raise launch_error
    if not _wait_pid_exit(pid, .3):
        return
    st = read_job_status(d)
    if st.get('runner_claimed') is False and st['state'] == 'error':
        refresh(d)
        raise CouncilError(st['error'])


def open_window(d):
    ps = program('pwsh') or program('powershell')
    if not (IS_WIN and ps):
        return False
    subprocess.Popen([ps, '-NoProfile', '-File', os.path.join(HOME, 'watch.ps1'), d, '-PythonPath', sys.executable],
                     creationflags=NEW_CONSOLE, close_fds=True)
    return True


RUNNER_TOKEN_ENV = 'ROUNDBENCH_RUNNER_TOKEN'


def run_job(d):
    with _runner_claim(d, os.getpid(), os.environ.pop(RUNNER_TOKEN_ENV, None)) as before:
        registered = rjson(record_file(d, 'job.json'))
        waiting = isinstance(registered, dict) and registered.get('kind') == 'ask' and registered.get('thread')
        set_status(d, publish=False, state='queued' if waiting else 'running', pid=os.getpid(),
                   pid_birth=pid_birth(os.getpid()), runner_claimed=True, runner_token=None,
                   new_attempt=before.get('stale_reason') == 'exited')
    if before['state'] == 'error' or before.get('partial_round') is not None or before.get('rejoin'):
        _notify_live(d, time.time())   # 实况不再盯着已经结束的：接着跑要告诉它一声
    if not isinstance(registered, dict) or registered.get('kind') != 'ask':
        refresh(d)
    try:
        job = registered if isinstance(registered, dict) else rjson_strict(record_file(d, 'job.json'), 'job.json ')
        if job.get('kind') not in ('ask', 'debate'):
            raise CouncilError('找不到任务：' + d)
        ensure_taskbar()
        return run_ask(d, job) if job['kind'] == 'ask' else run_debate(d, job)
    except Exception as e:
        msg = str(e) if isinstance(e, CouncilError) else f'{type(e).__name__}：{e}'
        append(os.path.join(d, 'runner.log'), f'[{now()}] 出错：{msg}\n{traceback.format_exc()}\n')
        if not isinstance(e, TerminalSaveError) and (rjson(os.path.join(d, 'status.json')) or {}).get('state') != 'error':
            set_status(d, state='error', progress='出错', error=msg, finished=now())
        raise CouncilError(msg) from e


# ---------------------------------------------------------------- 用户操作：停止、到此收尾、带句话、接着跑
def _end_process(pid, birth, timeout=5):
    """结束一个执行进程，返回它是否已经不在了。核对创建时间和结束用同一个句柄：进程号被别的程序重用时绝不误伤。"""
    if not (IS_WIN and birth) or int(pid) == os.getpid():
        return False
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    handle = k32.OpenProcess(0x0001 | 0x1000 | 0x100000, False, int(pid))   # 结束、查询、等待
    if not handle:
        return ctypes.get_last_error() == 87   # 已经没有这个进程；其余错误（例如没有权限）都算没结束
    handle = wintypes.HANDLE(handle)
    try:
        times = [ctypes.c_ulonglong() for _ in range(4)]
        if not k32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            return False
        if str(times[0].value) != str(birth):
            return True   # 原来的进程早就不在了，这个号现在属于别的程序：不碰它
        k32.TerminateProcess(handle, 1)
        return k32.WaitForSingleObject(handle, int(timeout * 1000)) == 0
    finally:
        k32.CloseHandle(handle)


@contextmanager
def _decide(d, refuse):
    """在锁里改一场会商的去向。refuse(状态, job) 说明现在为什么不能做，能做就返回空。
    取锁前后各看一次：等锁时别的操作先生效了（换了一次运行）就不再动它，同时来的停止和接着跑因此只有一个生效。"""
    d = _panel_record_dir(d)
    job = rjson(record_file(d, 'job.json'))
    job = job if isinstance(job, dict) else {}
    before = read_job_status(d)
    why = refuse(before, job)
    if why:
        raise CouncilError(why)
    with file_lock(record_file(d, 'flow.lock')):
        st = read_job_status(d)
        why = refuse(st, job)
        if st.get('attempt_id') != before.get('attempt_id'):
            why = ui_text('状态刚刚变了，请再看一眼', 'The status just changed. Check it again.', '방금 상태가 바뀌었습니다. 다시 확인하세요.')
        if why:
            raise CouncilError(why)
        yield d, st, job


def _not_running(st):
    """不在进行中（也不在排队）时说明原因。"""
    if st.get('stale_reason') == 'unreadable':
        return ui_text('暂时无法读取完整状态', 'The full status is unavailable', '전체 상태를 읽을 수 없습니다')
    if st['state'] not in ('queued', 'running') or st.get('stale_reason') == 'exited':
        return ui_text('这一场不在进行中', 'This session is not running', '진행 중인 회의가 아닙니다') + f' · {status_label(st)}'


def _close_round(d, job, st, now_seats):
    """停在一轮中间：把这一轮已经交的发言写进会商记录，返回断点。写法和「部分完成」一样，接着跑时整段替换。"""
    detail = st.get('progress_detail') or {}
    number = detail.get('round')
    if job.get('kind') != 'debate' or detail.get('stage') != 'round' or type(number) is not int:
        return {}
    saved = rjson(record_file(d, f'round-{number}.json'))
    if not isinstance(saved, dict) or not any(isinstance(v, dict) and v.get('text') for v in saved.values()):
        return {}   # 这一轮还没人交稿：断点仍是上一轮
    cfg, path = load_cfg(), record_file(d, 'transcript.md')
    raw = Path(path).read_bytes()
    offset = st.get('partial_offset')
    if st.get('partial_round') != number or type(offset) is not int:
        header = re.search(fr'(?m)^## 第 {number} 轮 · '.encode(), raw)
        offset = header.start() if header else len(raw)
    chunks, errors = [], []
    for key, n in zip('abc', '甲乙丙'):
        if not job.get(key):
            continue
        entry = saved.get(n) if isinstance(saved.get(n), dict) else {}
        label = entry.get('label') or _label(job[key], cfg)
        if 'text' not in entry:
            failed = 'error' in entry and now_seats.get(key) == 'fail'
            entry = entry if failed else {'error': ui_text(*STATE_LABELS['stopped'])}
            errors.append(dict(entry, round=number, seat=n, label=label) if failed else None)
        chunks.append(_statement_md(n, label, entry))
    title = ('交叉质询' if number else '独立作答') + (' · ' + partial_label() if errors else '')
    prefix = raw[:offset].decode('utf-8').replace('\r\n', '\n')
    prefix += _notes_md(st.get('notes', []), number)
    if not write_atomic(path, f'{prefix}\n## 第 {number} 轮 · {title}\n' + ''.join(chunks)):
        raise CouncilError(ui_text('无法保存', 'Could not save', '저장할 수 없음') + f' · {path}')
    return dict(partial_round=number, partial_offset=offset, seat_errors=[e for e in errors if e] or None)


def _leave_ag_turn(rid, job):
    """停掉的那一问还在 Antigravity 里写：这个话题以后换一段新对话，不等它，也不会和它混在一起。"""
    jp = thread_paths(job['thread'])[0]
    with topic_meta_lock(jp):
        info = read_topic(jp) or {}
        session = (info.get('sessions') or {}).get('antigravity') or {}
        if (session.get('pending') or {}).get('job_id') == rid:
            old = [x for x in (*(session.get('previous') or []), session.get('id')) if x]
            info['sessions'].pop('antigravity')
            if old:
                info['sessions']['antigravity'] = {'previous': list(dict.fromkeys(old))}
            save_topic(jp, info)
            return True
    return False


def stop_job(d, by='panel'):
    """用户按了停止：结束这一场的执行进程（它启动的引擎在它的作业对象里，随它一起结束），已经交的发言留着。
    Antigravity 是用户自己开着的应用，不是我们启动的子进程：只是不再等它，left 里会写明。"""
    with _decide(d, lambda st, job: '' if st['state'] == 'stopped' else _not_running(st)) as (d, st, job):
        rid = os.path.basename(d)
        if st['state'] == 'stopped':
            return {'id': rid, 'state': 'stopped'}
        if st.get('pid') and not _end_process(st['pid'], st.get('pid_birth')):
            raise CouncilError(ui_text('没能停下执行进程，请稍后再试', 'Could not stop the runner. Try again shortly.',
                                       '실행 프로세스를 멈추지 못했습니다. 잠시 후 다시 시도하세요.') + f' · PID {st["pid"]}')
        live = rjson(record_file(d, 'live.json'))
        live = live if isinstance(live, dict) else {}
        try:
            flow = _merged_flow(rid, live.get('flow') or [], st.get('flow') or [])
        except CouncilError:
            flow = st.get('flow') or []
        st = dict(st, flow=flow)
        rows = {row['seat']: row for row in job_now(job, st, live)['seats']}
        try:
            point = _close_round(d, job, st, {k: row['state'] for k, row in rows.items()})
        except (CouncilError, OSError, UnicodeError) as exc:
            _publish_failed(record_file(d, 'transcript.md'), exc)   # 进程已经结束，状态一定要写成已停止；发言仍在 round-N.json 里
            point = {}
        set_status(d, publish=False, state='stopped', progress=ui_text(*STATE_LABELS['stopped']), finished=now(), flow=flow, **point)
        if live:
            save_json(record_file(d, 'live.json'), dict(live, t=time.time(), act={}, flow=flow))
        left = [row['id'] for row in rows.values() if row['state'] == 'write' and row['id'] == 'antigravity']
        if job.get('thread') and (job.get('target') or {}).get('engine') == 'antigravity':
            try:   # 看话题里的票据是不是这一问的，不看画面上的状态：时钟不准时状态可能算不出来
                if _leave_ag_turn(rid, job):
                    left = ['antigravity']
            except (CouncilError, OSError) as exc:
                _publish_failed(thread_paths(job['thread'])[0], exc)
        version = result_version(rjson(record_file(d, 'status.json')) or {})
    if version:
        mark_seen([rid], by, {rid: version})   # 自己按的停止不算未读
    _notify_live(d, time.time())
    refresh(d)
    return {'id': rid, 'state': 'stopped', **({'left': left[:1]} if left else {})}


def wrapup_job(d):
    """到此收尾：这一轮交完稿就由主持人总结，不再开新一轮。"""
    def refuse(st, job):
        if job.get('kind') != 'debate':
            return ui_text('只有辩论可以提前收尾', 'Only debates can be wrapped up early', '토론만 일찍 마무리할 수 있습니다')
        why = _not_running(st)
        if not why and (st.get('progress_detail') or {}).get('stage') != 'round':
            why = ui_text('现在没有正在进行的一轮', 'No round is in progress', '진행 중인 라운드가 없습니다')
        if not why and not job.get('moderator') and any(x['round'] is None for x in st.get('notes', [])):
            why = ui_text('没有主持人，补充要等下一轮带上', 'Without a moderator, pending notes need the next round',
                          '사회자가 없어 남긴 말을 다음 라운드에 전달해야 합니다')
        if not why and 'phase_at' not in st:   # 旧版执行进程不认这个要求
            why = ui_text('这一场是旧版本启动的，不能提前收尾', 'This session was started by an older version and cannot be wrapped up early',
                          '이전 버전에서 시작한 회의라 일찍 마무리할 수 없습니다')
        return why
    with _decide(d, refuse) as (d, st, _):
        set_status(d, publish=False, wrapup=True, wrapup_after=(st.get('progress_detail') or {}).get('round'))
    _notify_live(d, time.time())
    refresh(d)
    return {'id': os.path.basename(d), 'state': st['state'], 'wrapping': True}


def note_job(d, text):
    """下一轮开场前收下补充。最后一轮或提前收尾时交给主持人。"""
    if not isinstance(text, str) or not text.strip() or len(text) > 2000:
        raise CouncilError(ui_text('补充要 1–2000 字', 'Notes must be 1–2000 characters', '추가 내용은 1–2000자여야 합니다'))

    def refuse(st, job):
        if job.get('kind') != 'debate':
            return ui_text('只有辩论能带话', 'Notes are only available in debates', '토론에만 말을 남길 수 있습니다')
        if why := _not_running(st):
            return why
        detail = st.get('progress_detail') or {}
        if detail.get('stage') in ('summary', 'verify') or st.get('rounds_used') is not None:
            return ui_text('已经开始总结了', 'The summary has already started', '이미 요약을 시작했습니다')
        if st['state'] != 'running' or st.get('stale_reason') or detail.get('stage') != 'round':
            return ui_text('现在没有正在进行的一轮', 'No round is in progress', '진행 중인 라운드가 없습니다')
        if 'phase_at' not in st or not isinstance(st.get('notes'), list):
            return ui_text('这一场是旧版本启动的，不能带话', 'This debate was started by an older version without notes',
                           '이전 버전에서 시작한 토론이라 말을 남길 수 없습니다')
        if not job.get('moderator') and (st.get('wrapup') or detail['round'] >= job['rounds']):
            return ui_text('没有下一轮，也没有主持人', 'No rounds left and no moderator', '다음 라운드도 사회자도 없습니다')
        if len(st['notes']) >= 10:
            return ui_text('一场最多带 10 句', 'Up to 10 notes per debate', '토론당 최대 10개까지 남길 수 있습니다')

    with _decide(d, refuse) as (d, st, _):
        note = {'t': time.time(), 'text': text.replace('\r\n', '\n').replace('\r', '\n'), 'round': None}
        set_status(d, publish=False, notes=[*st['notes'], note])
    refresh(d)
    return {'id': os.path.basename(d), 'state': st['state'], 'note': note}


def control_text(r):
    """停止、到此收尾或带句话之后的一两行说明。"""
    if r.get('note'):
        return ui_text('已收到补充', 'Note received', '추가 내용을 받았습니다') + f' · {r["id"]}'
    if r.get('wrapping'):
        return ui_text('这一轮结束就收尾，不再开新一轮', 'The debate will wrap up after the current round', '이번 라운드가 끝나면 마무리합니다') + f' · {r["id"]}'
    lines = [ui_text(*STATE_LABELS['stopped']) + f' · {r["id"]}']
    if r.get('left'):
        lines.append(ui_text('Antigravity 会在自己的窗口里写完这一条', 'Antigravity will finish this reply in its own window',
                             'Antigravity는 자체 창에서 이 답변을 마저 작성합니다'))
    d = os.path.join(REC_DIR, r['id'])
    return '\n'.join(filter(None, (*lines, resume_hint(d, read_job_status(d)))))


def _require_resume(d, st):
    """这场辩论能不能接着跑，不能就报错。停止的总能接着跑：一份发言都没留下就从头开始。旧记录会在检查时补出断点（写进 st）。"""
    if st['state'] in ('queued', 'running') and st.get('stale_reason') != 'exited':
        raise CouncilError(ui_text('这一场还在进行中', 'This session is still running', '아직 진행 중인 회의입니다'))
    if st['state'] != 'stopped':
        return _require_runner_start(d, st)
    if rjson_strict(record_file(d, 'job.json'), 'job.json ').get('kind') != 'debate':
        raise CouncilError(ui_text('只有辩论可以接着跑', 'Only debates can be resumed', '토론만 이어서 진행할 수 있습니다'))


def reopen_debate(d):
    """准备接着跑：停止的辩论放回排队（换一个新的运行编号），出错和中断的原样留给执行进程认领。"""
    def refuse(st, job):
        try:
            _require_resume(d, st.copy())
        except (CouncilError, OSError) as exc:
            if st['state'] in ENDED or st.get('stale_reason') in ('exited', 'unreadable'):
                return ui_text('这场辩论没有可续跑的进度', 'No resumable debate checkpoint', '이어서 진행할 토론 기록이 없습니다')
            return str(exc)
    with _decide(d, refuse) as (d, st, _):
        if st['state'] == 'stopped':
            set_status(d, publish=False, state='queued', progress=ui_text(*STATE_LABELS['queued']), rejoin=True, pid=None, pid_birth=None,
                       runner_claimed=None, submitter_pid=os.getpid(), submitter_birth=pid_birth(os.getpid()))
    return d


def resume_job(d):
    d = reopen_debate(d)
    spawn_runner(d)
    return {'id': os.path.basename(d), 'state': 'queued'}


def record_file(d, name):
    path = os.path.join(os.path.realpath(d), name)
    real = os.path.realpath(path)
    if os.path.normcase(real) != os.path.normcase(path):
        # 文件刚被别的进程建出来时，realpath 会带着 \\?\ 前缀返回：这不是换了位置，去掉前缀再比
        plain = lambda p: re.sub(r'(?i)^\\\\\?\\(?!unc\\)', '', os.path.normcase(p))
        if plain(real) != plain(path):
            raise CouncilError(ui_text('记录文件位置无效', 'Invalid record file location', '기록 파일 위치가 잘못되었습니다'))
    return path


def resolve(idarg, record_only=False):
    if record_only and (not isinstance(idarg, str) or idarg in ('.', '..') or any(ch in idarg for ch in '/\\:\0')):
        raise CouncilError(ui_text('记录编号无效', 'Invalid record ID', '잘못된 기록 ID'))
    if not record_only and idarg and os.path.isdir(idarg):
        d = os.path.realpath(idarg)
        if not os.path.isfile(record_file(d, 'job.json')):
            raise CouncilError(ui_text('找不到任务', 'Job not found', '작업을 찾을 수 없습니다') + f' · {d}')
        record_file(d, 'status.json')
        return d
    names = _record_names(contained=record_only)
    if record_only and idarg != 'latest' and idarg not in names:
        raise CouncilError(ui_text('原记录已移除或编号无效', 'The original record was removed or the ID is invalid',
                                   '원래 기록이 삭제되었거나 ID가 올바르지 않습니다') + ' · ' + idarg)
    if not names:
        raise CouncilError(ui_text('还没有任何会商记录。', 'No sessions recorded yet.', '아직 회의 기록이 없습니다.'))
    if not idarg or idarg == 'latest':
        rid = names[0]
    else:
        hits = [x for x in names if idarg in x]
        if len(hits) != 1 and idarg not in hits:
            raise CouncilError(f'找不到编号 {idarg}' if not hits else f'编号 {idarg} 对应多条记录，请写完整一些。')
        rid = idarg if idarg in hits else hits[0]
    d = record_file(REC_DIR, rid)
    if record_only:
        for name in ('job.json', 'status.json', 'terminal.json', 'live.json', 'flow.lock'):
            record_file(d, name)
    return d


STATE_ZH = {'queued': '排队中', 'running': '进行中', 'done': '完成', 'error': '出错', 'interrupted': '已中断', 'stopped': '已停止'}
ENDED = ('done', 'error', 'interrupted', 'stopped')   # 不会再变的状态。stopped 是用户自己按的停止，不是出错


def _job_status(d, cfg, *, kind=None, started=None, snapshot=None):
    path = record_file(d, 'status.json')
    def read(initial=None):
        st = initial.copy() if initial is not None else rjson(path)
        if not isinstance(st, dict) or st.get('state') not in STATE_ZH:
            return {'state': 'unknown', 'stale_reason': 'unreadable'}
        st.pop('stale_reason', None)   # 每次按当前进程和时间重算
        return st

    st = read(snapshot)
    if st['state'] not in ENDED and os.path.isfile(record_file(d, 'terminal.json')):
        terminal = rjson(record_file(d, 'terminal.json'))
        terminal = terminal if isinstance(terminal, dict) else {}
        completed = False
        if terminal.get('state') == 'done':
            if kind is None:
                job = rjson(record_file(d, 'job.json'))
                kind = job.get('kind') if isinstance(job, dict) else ''
            name = {'ask': 'answer.md', 'debate': 'summary.md'}.get(kind)
            completed = name and os.path.isfile(record_file(d, name))
        if completed or terminal.get('state') in ('error', 'interrupted', 'stopped'):
            recovered = {**st, **terminal}
            recovered.pop('stale_reason', None)
            recovered.pop('queue', None)
            if recovered['state'] == 'interrupted':
                recovered['stale_reason'] = 'exited'
            return recovered, st['state'] != 'unknown'
    if st['state'] == 'interrupted':
        return dict(st, stale_reason='exited'), False
    # An ask can lose its submitter before a runner has even been assigned.
    owner = 'submitter_pid' if st['state'] == 'queued' and st.get('pid') is None else 'pid'
    birth_field = 'submitter_birth' if owner == 'submitter_pid' else 'pid_birth'
    pid = st.get(owner)
    active = st['state'] in ('queued', 'running')
    if active and pid is not None:
        try:
            valid = type(pid) in (str, int) and 0 < int(pid) <= 0xFFFFFFFF
        except ValueError:
            valid = False
        if not valid:
            return dict(st, stale_reason='unreadable'), False
    birth = pid_birth(pid) if active and pid and st.get(birth_field) else None
    expected_birth = st.get(birth_field)
    if active and pid and (not pid_alive(pid) or birth and birth != expected_birth):
        # 进程可能刚写好结果并正常退出；复读终态，避免把完成误报为中断。
        st = read()
        if (st.get('state') in ('queued', 'running') and st.get(owner) == pid and st.get(birth_field) == expected_birth
                and (owner == 'pid' or st.get('pid') is None)):
            st.pop('queue', None)
            if owner == 'submitter_pid' or st.get('runner_claimed') is False:
                msg = ui_text('启动失败：运行进程在认领任务前退出', 'Launch failed before the runner claimed the job',
                              '실행 프로세스가 작업을 인수하기 전에 종료되었습니다')
                return dict(st, state='error', progress=msg, error=msg,
                            finished=st.get('updated') or st.get('started')), True
            return dict(st, stale_reason='exited'), False
    if st.get('state') in ('queued', 'running'):
        stamp = st.get('updated') or st.get('started') or started
        if not stamp and kind is None:
            job = rjson(record_file(d, 'job.json'))
            stamp = job.get('created') if isinstance(job, dict) else None
        try:
            age = time.time() - time.mktime(time.strptime(stamp, '%Y-%m-%d %H:%M:%S'))
        except (TypeError, ValueError, OverflowError, OSError):
            return dict(st, stale_reason='unreadable'), False
        if st['state'] == 'queued' and not pid and not st.get('runner_claimed') and age > 120:
            msg = ui_text('启动失败：两分钟内无人认领', 'Launch failed. No runner claimed the job within two minutes.',
                          '실행 실패. 2분 안에 작업을 인수한 프로세스가 없습니다.')
            return dict(st, state='error', progress=msg, error=msg, finished=stamp), True
        until = st.get('ag_start_until')
        if ag_starting(st) and type(until) in (int, float) and time.time() < until:
            return st, False
        if age > (st.get('call_timeout_seconds') or (cfg or load_cfg())['limits']['call_timeout_seconds']) + 600:
            return dict(st, stale_reason='timeout'), False
    return st, False


def _record_root_path(root):
    root = os.path.abspath(root)
    # Resolve installation ancestors, then validate the record root and leaves separately.
    if os.path.normcase(root) == os.path.normcase(REC_DIR):
        return root
    if os.path.normcase(os.path.basename(root)) == os.path.normcase(os.path.basename(REC_DIR)):
        parent = os.path.realpath(os.path.dirname(root))
        if os.path.normcase(parent) == os.path.normcase(os.path.dirname(REC_DIR)):
            return os.path.join(parent, os.path.basename(root))
    return root


def job_status_readonly(d, cfg=None, *, kind=None, started=None):
    """解释主状态、备用终态及进程身份。供只读观察者使用。"""
    d = os.path.join(_record_root_path(os.path.dirname(d)), os.path.basename(d))
    if os.path.normcase(os.path.realpath(d)) != os.path.normcase(os.path.abspath(d)):
        return {'state': 'unknown', 'stale_reason': 'unreadable'}
    try:
        return _job_status(d, cfg, kind=kind, started=started)[0]
    except (OSError, CouncilError):
        return {'state': 'unknown', 'stale_reason': 'unreadable'}


def read_job_status(d, cfg=None, *, kind=None, started=None, snapshot=None):
    root = os.path.realpath(REC_DIR)
    if is_preview() or os.path.normcase(os.path.dirname(os.path.realpath(d))) != os.path.normcase(root):
        return job_status_readonly(d, cfg)
    if os.path.normcase(os.path.realpath(d)) != os.path.normcase(os.path.abspath(d)):
        return {'state': 'unknown', 'stale_reason': 'unreadable'}
    try:
        st, repair = _job_status(d, cfg, kind=kind, started=started, snapshot=snapshot)
        if repair:
            with file_lock(record_file(d, 'flow.lock')):
                st, repair = _job_status(d, cfg)
                if repair:
                    save_json(record_file(d, 'status.json'), st)
            if repair:
                _SUM_CACHE.pop(d, None)
                write_view(d)
        return st
    except (CouncilError, OSError):
        return job_status_readonly(d, cfg)


STATE_LABELS = {'queued': ('排队中', 'Queued', '대기 중'), 'running': ('进行中', 'Running', '진행 중'),
                'done': ('完成', 'Done', '완료'), 'error': ('出错', 'Error', '오류'),
                'interrupted': ('已中断', 'Interrupted', '중단됨'), 'stopped': ('已停止', 'Stopped', '중지됨')}
STATE_UNKNOWN = ('待核实', 'Unconfirmed', '확인 필요')


def status_label(st, lang=None):
    if st.get('stale_reason'):
        return ui_text(*(STATE_LABELS['interrupted'] if st['stale_reason'] == 'exited' else STATE_UNKNOWN), lang=lang)
    return ui_text(*STATE_LABELS.get(st.get('state'), STATE_UNKNOWN), lang=lang)


def ag_starting(st):
    return st.get('state') == 'running' and st.get('ag_starting') is True and not st.get('stale_reason')


def progress_text(st, lang=None):
    if ag_starting(st):
        return ui_text('正在启动 Antigravity', 'Starting Antigravity', 'Antigravity 시작 중', lang=lang)
    value = st.get('progress') or ''
    for labels in STATE_LABELS.values():
        if value in labels:
            return ui_text(*labels, lang=lang)
    queue = st.get('queue')
    if isinstance(queue, dict) and 'ahead' in queue:
        return queue_progress(queue['ahead'], lang)
    if not isinstance(value, str):
        return ''
    if value in ('准备回答', 'Preparing answer', '답변 준비 중'):
        return ui_text('准备回答', 'Preparing answer', '답변 준비 중', lang=lang)
    wait = re.fullmatch(r'等待 (.+) 回答', value)
    if wait:
        label = wait[1].replace('（订阅）', ui_text('（订阅）', ' (subscription)', ' (구독)', lang=lang))
        label = label.replace('（中转站）', ui_text('（中转站）', ' (relay)', ' (중계)', lang=lang))
        return ui_text(value, f'Waiting for a reply from {label}', f'{label} 답변 대기 중', lang=lang)
    return value


def watch_ui():
    return dict(brand=app_name(), directory=ui_text('记录目录', 'Record folder', '기록 폴더'),
                progress=ui_text('进度', 'Progress', '진행 상황'),
                done=ui_text('会商完成。结论文件', 'Session complete. Result file', '회의 완료. 결과 파일'),
                error=ui_text(*STATE_LABELS['error']),
                interrupted=ui_text('会商已中断，运行进程已退出。', 'Session interrupted. The runner exited.',
                                    '실행 프로세스가 종료되어 회의가 중단되었습니다.'),
                close=ui_text('按任意键关闭窗口……', 'Press any key to close this window.', '아무 키나 누르면 창이 닫힙니다.'))


def status_text(d):
    cfg = load_cfg()
    lang = (cfg.get('panel') or {}).get('lang') or 'zh'
    translate = functools.partial(ui_text, lang=lang)
    st, job = read_job_status(d, cfg), rjson(os.path.join(d, 'job.json'), {}) or {}
    rid, kind = os.path.basename(d), job.get('kind') == 'ask'
    progress, label = progress_text(st, lang), status_label(st, lang)
    lines = [translate(f'编号：{rid}', f'ID: {rid}', f'ID: {rid}'),
             translate(f'类型：{"单问" if kind else "辩论"}', f'Type: {"ask" if kind else "debate"}', f'유형: {"단일 질문" if kind else "토론"}'),
             translate(f'状态：{label}　进度：{progress}',
                       f'Status: {label}  Progress: {progress}',
                       f'상태: {label}  진행: {progress}'),
             translate(f'开始：{st.get("started", "")}　更新：{st.get("updated", "")}',
                       f'Started: {st.get("started", "")}  Updated: {st.get("updated", "")}',
                       f'시작: {st.get("started", "")}  갱신: {st.get("updated", "")}')]
    lines.extend(st.get('choice_lines') or choice_lines(job))
    if st.get('error'):
        lines.append(translate(f'错误：{st["error"]}', f'Error: {st["error"]}', f'오류: {st["error"]}'))
    for k, zh, en, ko in (('answer_file', '回答', 'Answer', '답변'), ('summary_file', '结论', 'Conclusion', '결론'),
                          ('transcript', '完整记录', 'Full record', '전체 기록')):
        if st.get(k):
            lines.append(translate(f'{zh}：{st[k]}', f'{en}: {st[k]}', f'{ko}: {st[k]}'))
    return '\n'.join(lines)


def export_result(d, job, out=None):
    out = out or job.get('out_dir')
    if not out:
        return {}
    files = [('answer.md', '会商回答')] if job['kind'] == 'ask' else [('summary.md', '会商结论'), ('transcript.md', '会商记录')]
    try:
        os.makedirs(out, exist_ok=True)
        for source, name in files:
            shutil.copyfile(record_file(d, source), os.path.join(out, f'{name}_{os.path.basename(d)}.md'))
    except OSError as exc:
        return {'export_error': ui_text('副本导出失败', 'Export failed', '사본 내보내기 실패') + f' · {exc}'}
    return {'export_error': None}


def resume_hint(d, st):
    if st.get('state') not in ('error', 'interrupted', 'stopped') and st.get('stale_reason') != 'exited':
        return ''
    try:
        _require_resume(d, st.copy())   # 旧记录可能在检查时补出断点，不能改写展示用的状态。
    except (CouncilError, OSError):
        return ''
    return ui_text('继续辩论', 'Resume debate', '토론 이어서 진행') + ' · council resume ' + os.path.basename(d)


def result_text(d, st=None):
    st = read_job_status(d) if st is None else st
    text = _result_body(d, st)
    hint = resume_hint(d, st)
    if hint:
        text += '\n' + hint
    if st.get('export_error'):
        text += '\n' + st['export_error'] + ' · council export "' + os.path.basename(d) + '"'
    if st.get('state') != 'done' and st.get('choice_lines'):
        text += '\n' + '\n'.join(st['choice_lines'])
    return text


def _result_body(d, st):
    job = rjson(os.path.join(d, 'job.json'), {}) or {}
    if st.get('state') == 'done':
        name = {'ask': 'answer.md', 'debate': 'summary.md'}.get(job.get('kind'))
        if not name:
            raise CouncilError(ui_text('任务类型无效', 'Invalid job type', '잘못된 작업 유형'))
        f = record_file(d, name)
        try:
            with open(f, encoding='utf-8') as fh:
                body = fh.read()
        except (OSError, UnicodeError) as exc:
            raise CouncilError(str(exc)) from exc
        if not body.strip():
            raise CouncilError(ui_text('结果文件为空', 'The result file is empty', '결과 파일이 비어 있습니다') + f' · {f}')
        tail = '\n\n---\n' + ui_text(f'[Roundbench] 编号：{job.get("id")}　文件：{f}',
                                        f'[Roundbench] ID · {job.get("id")} · {f}', f'[라운드벤치] 기록 ID · {job.get("id")} · {f}')
        if job.get('thread'):
            tail += ui_text(f'　话题：{job["thread"]}（继续问时用同一个话题名，对方会记得上下文）',
                            f' · Topic: {job["thread"]} (use the same topic name to continue; the other side remembers the context)',
                            f' · 주제: {job["thread"]} (이어서 물을 때 같은 주제 이름을 쓰면 상대가 맥락을 기억합니다)')
        if st.get('transcript'):
            tail += '\n' + ui_text(f'完整记录：{st["transcript"]}', f'Full record: {st["transcript"]}', f'전체 기록: {st["transcript"]}')
        if job['kind'] == 'debate':
            body = _verification_view(body, st)
        return body + tail
    if st.get('state') == 'error':
        warnings = ''.join('\n⚠ ' + w['message'] for w in st.get('warnings') or [])
        text = ui_text('[Roundbench] 出错', '[Roundbench] Error', '[라운드벤치] 오류') + f' · {st.get("error")}{warnings}\nID · {job.get("id")}'
        if st.get('partial_round') is not None:
            with open(record_file(d, 'transcript.md'), encoding='utf-8') as fh:
                text += '\n\n' + fh.read()
        return text
    if st.get('state') in ('interrupted', 'stopped') or st.get('stale_reason') == 'exited':
        rid = os.path.basename(d)
        stopped = st.get('state') == 'stopped'
        text = (ui_text(f'会商已按要求停止，不是出错。用户没有要求就不要重新提交。编号：{rid}',
                        f'The session was stopped on request. This is not an error. Do not resubmit it unless the user asks. ID: {rid}',
                        f'요청에 따라 회의를 중지했습니다. 오류가 아닙니다. 사용자가 요청하지 않으면 다시 제출하지 마세요. ID: {rid}') if stopped else
                ui_text(f'会商已中断，运行进程已经退出。编号：{rid}',
                        f'The session was interrupted. Its runner exited. ID: {rid}',
                        f'회의가 중단되었고 실행 프로세스가 종료되었습니다. ID: {rid}'))
        if stopped and job.get('kind') == 'ask' and os.path.isfile(record_file(d, 'answer.md')):
            text += '\n' + ui_text('回答已经写好', 'The answer had been written', '답변은 이미 작성되었습니다') + ' · ' + record_file(d, 'answer.md')
        if st.get('progress') and not stopped:
            text += '\n' + ui_text('最后进度', 'Last progress', '마지막 진행 상태') + ' · ' + progress_text(st)
        transcript = record_file(d, 'transcript.md')
        record = transcript if os.path.isfile(transcript) else os.path.abspath(d)
        text += '\n' + ui_text('查看记录', 'View record', '기록 보기') + ' · ' + record
        if job.get('kind') == 'debate':
            # 每位先答完的成员先写进轮次文件；全员返回后才会汇入 transcript.md。
            for name in sorted(os.listdir(d)):
                if not re.fullmatch(r'round-\d+\.json', name):
                    continue
                path = record_file(d, name)
                seats = rjson(path)
                if isinstance(seats, dict) and any(isinstance(v, dict) and v.get('text') for v in seats.values()):
                    text += '\n' + ui_text('已保存的发言', 'Saved statements', '저장된 발언') + ' · ' + path
        return text
    if st.get('stale_reason'):
        rid = os.path.basename(d)
        why = (ui_text('进度很久没有更新', 'Progress has not updated recently', '최근 진행 상태가 갱신되지 않았습니다')
               if st['stale_reason'] == 'timeout' else
               ui_text('暂时无法读取完整状态', 'The full status is unavailable', '전체 상태를 읽을 수 없습니다'))
        check = ui_text('再查进度', 'Check status', '진행 상태 확인')
        ps_id = "'" + rid.replace("'", "''") + "'"
        return (ui_text('状态待核实', 'Status unconfirmed', '상태 확인 필요') + f' · {why}\nID · {rid}\n'
                + f'{check} · council_status(id={json.dumps(rid, ensure_ascii=False)})\nPowerShell · council status {ps_id}')
    if st.get('state') == 'queued' and st.get('queue'):
        return queue_progress(st['queue']['ahead']) + f'\nID · {os.path.basename(d)}'
    progress = progress_text(st)
    return ui_text(f'[Roundbench] 仍在进行中（编号：{job.get("id")}，进度：{progress}）。请过一会儿再取结果；不要重复提交同一个问题。',
                   f'[Roundbench] In progress ({job.get("id")} · {progress}). Check this result again shortly.',
                   f'[라운드벤치] 진행 중입니다 ({job.get("id")} · {progress}). 잠시 후 이 결과를 다시 확인하세요.')


def list_text(limit=10):
    cfg = load_cfg()
    lang = (cfg.get('panel') or {}).get('lang') or 'zh'
    none = ui_text('还没有任何会商记录。', 'No sessions recorded yet.', '아직 회의 기록이 없습니다.', lang=lang)
    if not os.path.isdir(REC_DIR):
        return none
    names = _record_names()[:limit]
    rows = []
    for n in names:
        st = read_job_status(os.path.join(REC_DIR, n), cfg)
        rows.append(f'{n}　{status_label(st, lang)}　{progress_text(st, lang)}')
    return '\n'.join(rows) or none


def threads_text():
    lang = (load_cfg().get('panel') or {}).get('lang') or 'zh'
    none = ui_text('还没有任何话题。', 'No topics yet.', '아직 주제가 없습니다.', lang=lang)
    if not os.path.isdir(TOPIC_DIR):
        return none
    rows = []
    for f in sorted(glob.glob(os.path.join(glob.escape(TOPIC_DIR), '*.json')), key=os.path.getmtime, reverse=True):
        t = read_topic(f)
        if t is None:
            rows.append(os.path.basename(f) + '　' + ui_text('话题记录无法读取', 'Topic record unreadable', '주제 기록을 읽을 수 없습니다', lang=lang))
            continue
        who = '、'.join(f'{k}（{v.get("model")}）' if v.get('model') else str(k) for k, v in t['sessions'].items()) or '—'
        rows.append(ui_text(f'{t.get("name")}　最近：{t.get("updated") or "—"}　参与：{who}',
                            f'{t.get("name")}  Latest: {t.get("updated") or "—"}  Members: {who}',
                            f'{t.get("name")}  최근: {t.get("updated") or "—"}  참여: {who}', lang=lang))
    return '\n'.join(rows) or none


# ---------------------------------------------------------------- 面板（面板.html 读取 面板数据.js 和各任务的 view.js，每 2 秒刷新）
PANEL_ON = True
PANEL_HTML = os.path.join(HOME, '面板.html')
PANEL_DATA = os.path.join(HOME, '面板数据.js')
PANEL_STATE = os.path.join(HOME, '面板状态.json')   # 缓存：Codex 周额度、Claude 登录状态


def _read(path, *, strict=False):
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()
    except OSError:
        if strict:
            raise
        return ''


@contextmanager
def edit_panel_state():
    with file_lock(os.fspath(PANEL_STATE) + '.lck'):
        previous = _aux_object(PANEL_STATE)
        state = dict(previous)
        yield state
        if state != previous:
            save_json(PANEL_STATE, state)


def panel_state(refresh_codex=False):
    """面板状态。默认只读缓存（写面板、提问路径用）：Codex 额度过期了就请后台刷新一次，绝不在这里扫会话文件。
    refresh_codex=True 才当场重算（后台刷新线程、测试用）。"""
    ps = _aux_object(PANEL_STATE)
    if refresh_codex:
        q = codex_quota()
        try:
            with edit_panel_state() as ps:
                ps.update(codex_quota=q, codex_weekly_used=q['used'] if q else None,
                          codex_checked=now(), codex_checked_ts=time.time())
        except (CouncilError, OSError):
            pass
    elif time.time() - ps.get('codex_checked_ts', 0) > CODEX_QUOTA_TTL:
        quota_refresh_request(('codex',))
    return ps


# ---------------------------------------------------------------- 额度刷新：只在后台做，写面板和提问路径只读缓存
CODEX_QUOTA_TTL, AG_QUOTA_TTL, CLAUDE_LIVE_TTL = 120, 60, 180
AG_QUOTA_BUDGET = 8      # 两个 RPC 合用的总时限（秒），后台里足够
AG_QUOTA_BACKOFF = 120   # 上一次刷新有失败：这么久之内不再试
_QUOTA = {'running': False, 'want': set(), 'force': set(), 'done': threading.Event()}
_QUOTA_MUTEX = threading.Lock()


_QUOTA_RETRY = {}


def _quota_due(name, ps, now_ts):
    if name == 'login':
        return True
    if name == 'codex':
        return now_ts - ps.get('codex_checked_ts', 0) > CODEX_QUOTA_TTL
    if name == 'claude':
        live = ps.get('claude_live')
        return not isinstance(live, dict) or now_ts - live.get('ts', 0) >= CLAUDE_LIVE_TTL
    return _ag_due(ps, now_ts)


def _ag_want(cfg=None):
    """Configuration key for cached quota. The refresh resolves it against the live catalog."""
    c = (load_cfg() if cfg is None else cfg).get('antigravity') or {}
    model = c.get('model')
    if not model or model == 'auto':
        model = 'gemini-4-hydrogen'
    effort = c.get('effort')
    return ag_model_id(model, 'medium' if effort == 'auto' else effort).lower()


def _ag_due(ps, now_ts):
    cached = ps.get('antigravity')
    if not (isinstance(cached, dict) and cached.get('requested_model') == _ag_want()):
        return True   # 没有读数、或默认模型换了：不受退避限制
    return now_ts >= ps.get('ag_next_ts', 0) and now_ts - ps.get('ag_checked_ts', 0) >= AG_QUOTA_TTL


def quota_refresh_request(sources, force=False):
    """请后台线程刷新这些额度来源（'ag' / 'codex' / 'claude'）；立刻返回，绝不等网络、RPC、扫文件。
    进程内只有一个刷新线程（重复请求合并），跨进程靠文件锁只跑一份；返回的事件在这一轮刷新结束时置位。"""
    with _QUOTA_MUTEX:
        sources = {s for s in sources if force or time.monotonic() >= _QUOTA_RETRY.get((PANEL_STATE, s), 0)}
        if not sources and not _QUOTA['running']:
            done = threading.Event()
            done.set()
            return done
        _QUOTA['want'] |= sources
        if force:
            _QUOTA['force'] |= set(sources)
        if _QUOTA['running']:
            return _QUOTA['done']
        _QUOTA['running'] = True
        _QUOTA['done'] = done = threading.Event()
    threading.Thread(target=_quota_worker, args=(done,), daemon=True, name='quota-refresh').start()
    return done


def _quota_worker(done):
    changed = False
    try:
        while True:
            with _QUOTA_MUTEX:
                want, force = set(_QUOTA['want']), set(_QUOTA['force'])
                _QUOTA['want'].clear()
                _QUOTA['force'].clear()
                if not want:
                    _QUOTA['running'] = False
                    break
            changed = _quota_pass(want, force) or changed
    except BaseException:
        with _QUOTA_MUTEX:
            _QUOTA['running'] = False
        raise
    finally:
        done.set()
    if changed:
        try:
            write_panel()   # 数据到手：补发一次面板数据（面板服务开着时它自己每 20 秒也会补）
        except Exception:
            pass


def _quota_pass(want, force):
    """拿到跨进程的刷新锁后，按最新的缓存时间决定哪些真的要查；别的进程正在刷新就让给它。"""
    try:
        with file_lock(PANEL_STATE + '.refresh.lock', wait=False):
            ps = _aux_object(PANEL_STATE)
            now_ts = time.time()
            changed = False
            for name in ('ag', 'codex', 'claude', 'login'):
                key = (PANEL_STATE, name)
                if name not in want or name not in force and (
                        time.monotonic() < _QUOTA_RETRY.get(key, 0) or not _quota_due(name, ps, now_ts)):
                    continue
                try:
                    if name == 'ag':
                        ag_panel_info(force=True)
                    elif name == 'codex':
                        panel_state(refresh_codex=True)
                    elif name == 'login':
                        li = claude_logged_in()   # 子进程，可能很慢：只在后台做
                        if li is not None:
                            note_claude_login(li)
                    else:
                        claude_live_usage(force=True)
                    saved = _aux_object(PANEL_STATE, repair=False)
                    field = {'codex': 'codex_checked_ts', 'ag': 'ag_checked_ts', 'claude': 'claude_live',
                             'login': 'claude_checked'}[name]
                    if saved.get(field) != ps.get(field):
                        changed = True
                        _QUOTA_RETRY.pop(key, None)
                    else:
                        _QUOTA_RETRY[key] = time.monotonic() + 60
                    ps = saved
                except Exception as exc:
                    _QUOTA_RETRY[key] = time.monotonic() + 60
                    _publish_failed(PANEL_STATE, f'{name}: {exc}')
            return changed
    except (TopicBusy, OSError, CouncilError):
        return False


def note_claude_login(flag):
    try:
        with edit_panel_state() as ps:
            if ps.get('claude_logged_in') != flag or time.time() - ps.get('claude_checked_ts', 0) > 60:
                ps.update(claude_logged_in=flag, claude_checked=now(), claude_checked_ts=time.time())
    except (CouncilError, OSError):
        pass


def _ag_unchecked(want):
    info = {'running': False, 'requested_model': want, 'samples': {}}
    for key in ('weekly', 'five_hour', 'model'):
        info['samples'][key] = {'at': None, 'stale': True, 'error': 'pending'}
    return info


def ag_panel_info(force=False):
    """面板用：Antigravity 有没有打开、版本、Gemini 额度。默认只读 面板状态.json 里的缓存（过期了请后台刷新，
    绝不在这里联网）；force=True 才当场查（后台刷新线程、用户主动打开面板时用）。"""
    fresh = _ag_panel_fetch() if force else None
    ps = _aux_object(PANEL_STATE)
    start = _ag_start_info(ps)
    want = _ag_want()
    cached = fresh if force else ps.get('antigravity')
    if not force and not start and _ag_due(ps, time.time()):
        quota_refresh_request(('ag',))
    if not isinstance(cached, dict):
        cached = _ag_unchecked(want)
    if start:
        cached = dict(cached, start_until=start['until'])
        if start.get('start_error_code'):
            code, value = start['start_error_code'], start.get('start_error_value')
            cached.update(start_error_code=code, start_error_value=value, start_error=ag_start_message(code, value))
        elif start.get('error'):
            cached['start_error'] = start['error']
        else:
            cached['starting'] = True
    if cached.get('requested_model') != want:   # 默认模型换了：别拿旧模型的额度冒充
        cached = {k: v for k, v in cached.items() if k not in ('model_left', 'model_reset', 'model_label')}
        samples = dict(cached.get('samples') or {})
        samples['model'] = {'at': None, 'stale': True, 'error': 'pending'}
        cached.update(requested_model=want, samples=samples)
    return cached


def _ag_panel_fetch():
    sampled = time.time()
    ps = _aux_object(PANEL_STATE)
    cfg = load_cfg()
    want = _ag_want(cfg)
    selected_id = None
    observed = _ag_start_info(ps)
    cached = ps.get('antigravity')
    deadline = time.monotonic() + AG_QUOTA_BUDGET
    cached = cached if isinstance(cached, dict) else {}
    info = {'running': False, 'requested_model': want, 'samples': {}}
    fields = {'weekly': ('weekly', 'weekly_reset'), 'five_hour': ('five_hour', 'five_hour_reset'),
              'model': ('model_left', 'model_reset', 'model_label')}
    for key in fields:
        info['samples'][key] = {'at': None, 'stale': True, 'error': 'hub_unavailable'}

    def sample(key, value, reset, label=None):
        if type(value) not in (int, float) or not 0 <= value <= 1:
            return
        value_name, reset_name = fields[key][:2]
        info.update({value_name: value, reset_name: reset})
        if key == 'model':
            info['model_label'] = label
        info['samples'][key] = {'at': now(), 'stale': False, 'error': None}

    try:
        hub = ag_hub()
        info.update(running=True, version=hub.get('lsVersion'))
        for status in info['samples'].values():
            status['error'] = 'sample_missing'
        try:
            q = ag_rpc('RetrieveUserQuotaSummary', {}, hub, timeout=max(1, deadline - time.monotonic()))
            for g in (q.get('response') or {}).get('groups') or []:
                for b in g.get('buckets') or []:
                    if b.get('bucketId') == 'gemini-weekly':
                        sample('weekly', b.get('remainingFraction'), b.get('resetTime'))
                    elif b.get('bucketId') == 'gemini-5h':
                        sample('five_hour', b.get('remainingFraction'), b.get('resetTime'))
        except CouncilError:
            for key in ('weekly', 'five_hour'):
                info['samples'][key]['error'] = 'rpc_failed'
        try:   # 默认模型自己的额度
            catalog = ag_rpc('GetCascadeModelConfigData', {}, hub, timeout=max(1, deadline - time.monotonic()))
            configs = [m for m in catalog.get('clientModelConfigs') or [] if isinstance(m, dict)]
            rows = ag_capabilities(m.get('label') for m in configs)
            if rows:
                pair = _model_choice('antigravity', {}, cfg, {}, rows)
                selected_id = ag_model_id(pair['model'], pair['effort'])
            for m in configs:
                if ag_label_slug(str(m.get('label') or '')) == selected_id:
                    q = m.get('quotaInfo') or {}
                    # 用完时它只给恢复时间、不带剩余：那就是 0，不能当成没读到、继续显示以前的数
                    sample('model', q.get('remainingFraction', 0 if q.get('resetTime') else None), q.get('resetTime'), m.get('label'))
                    break
        except CouncilError:
            info['samples']['model']['error'] = 'rpc_failed'
    except AgStuck:
        info['stuck'] = True   # 面板和小窗据此写「没有响应」，不说成「没有打开」
    except CouncilError:
        pass
    def retain_missing(previous, checked):
        if not isinstance(previous, dict):
            return
        for key, names in fields.items():
            status = info['samples'][key]
            if not status['stale'] or (key == 'model' and previous.get('requested_model') != want):
                continue
            if key == 'model' and selected_id and ag_label_slug(previous.get('model_label') or '') != selected_id:
                continue
            if previous.get(names[0]) is not None:
                info.update({n: previous[n] for n in names if n in previous})
                status['at'] = ((previous.get('samples') or {}).get(key) or {}).get('at', checked)

    retain_missing(cached, ps.get('ag_checked'))
    try:
        with edit_panel_state() as ps:
            if ps.get('ag_status_ts', 0) > sampled:
                return ps.get('antigravity') or _ag_unchecked(want)
            retain_missing(ps.get('antigravity'), ps.get('ag_checked'))
            if selected_id:
                _ag_store_models(ps, rows, sampled)
                if observed.get('finished') and ps.get('ag_start') == observed:
                    ps.pop('ag_start', None)
            ps.update(antigravity=info, ag_checked=now(), ag_checked_ts=time.time(), ag_status_ts=sampled)
            failed = not info['running'] or any(s.get('error') for s in info['samples'].values())
            ps['ag_next_ts'] = time.time() + AG_QUOTA_BACKOFF if failed else 0   # 失败退避：别每分钟都去撞一次
    except (CouncilError, OSError):
        pass
    return info


def claude_plan_usage(now_ts=None):
    """Claude 订阅额度（做法同 Tidepool OS）：Claude 桌面端会定时把 claude.ai 的套餐用量采样写进本机的
    plan-usage-history.json：{"samples":[{"t":毫秒,"u":{"fh":5 小时已用%,"sd":7 天已用%}}]}。
    只读本机文件，不需要任何登录凭据；文件里没有重置时间。5 小时的采样超过 2 小时、7 天的超过 24 小时就不再采用。
    另一个来源是 Tidepool 状态栏脚本写的快照（%TEMP%\\tidepool_quota.json，15 分钟内有效）：它比桌面端采样新、
    或者桌面端采样已经旧到两个数都不能用时，用快照（以前只要有桌面端采样，不管多旧都直接返回，快照永远用不上）。
    注意：这是 Claude 桌面端所登录账号的用量。"""
    now_ts = time.time() if now_ts is None else now_ts
    local, roam = os.environ.get('LOCALAPPDATA', ''), os.environ.get('APPDATA', '')
    files = (glob.glob(os.path.join(local, 'Claude-Data', '*', 'plan-usage-history.json'))
             + glob.glob(os.path.join(local, 'Packages', 'Claude_*', 'LocalCache', 'Roaming', 'Claude', 'plan-usage-history.json'))
             + [os.path.join(roam, 'Claude', 'plan-usage-history.json')])
    def pct(v):
        return v if type(v) in (int, float) and 0 <= v <= 100 else None

    best_ts, desk, latest = 0, None, {}

    def collect(source, ts, five, week, account, reset=None):
        if not 0 <= now_ts - ts < 604800:
            return
        account = account if isinstance(account, str) else ''
        for field, used in (('used_5h', five), ('used_7d', week)):
            key = (source, account, field)
            if used is not None and (key not in latest or ts > latest[key]['sampled_ts']):
                latest[key] = {'source': source, 'account_id': account, 'sampled_ts': ts, field: used, 'reset_min': reset}

    for p in files:
        history = rjson(p)
        if not isinstance(history, dict) or not isinstance(history.get('samples'), list):
            continue
        for smp in history['samples']:
            if not isinstance(smp, dict) or not isinstance(smp.get('u'), dict) or type(smp.get('t')) not in (int, float):
                continue
            if not 0 < smp['t'] <= now_ts * 1000:
                continue
            ts = smp['t'] / 1000
            age = now_ts - ts
            five, week = pct(smp['u'].get('fh')), pct(smp['u'].get('sd'))
            collect('桌面端用量采样', ts, five, week, smp.get('account_id') or history.get('account_id'))
            if ts <= best_ts or age > 24 * 3600:
                continue
            five = five if age <= 2 * 3600 else None
            if five is not None or week is not None:
                best_ts = ts
                desk = {'source': '桌面端用量采样', 'sampled': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts)),
                        'used_5h': five, 'used_7d': week, 'age_min': int(age // 60)}
    snap = rjson(os.path.join(tempfile.gettempdir(), 'tidepool_quota.json'), {}) or {}
    if isinstance(snap, dict) and snap.get('tool') == 'claude' and type(snap.get('ts')) in (int, float):
        stamp = _quota_time(snap['ts'])
        if stamp is not None:
            age = now_ts - stamp
            five, week = pct(snap.get('used_5h')), pct(snap.get('used_7d'))
            reset = snap.get('reset_min')
            reset = reset if type(reset) is int and reset >= 0 else None
            collect('Claude Code 状态栏', stamp, five, week, snap.get('account_id'), reset)
            if 0 <= age <= 900 and stamp > best_ts and (five is not None or week is not None):
                desk = {'source': 'Claude Code 状态栏', 'sampled': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(stamp)),
                        'used_5h': five, 'used_7d': week, 'reset_min': reset, 'age_min': int(age // 60)}
    return dict(desk or {}, samples=list(latest.values())) if latest else desk


def _quota_time(value):
    if isinstance(value, str):
        try:
            value = dt.datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
        except (ValueError, OverflowError, OSError):
            return None
    return float(value) if type(value) in (int, float) and 0 < value < 253402300800 else None


def quota_view(data, now, *, raw=False):
    """Provider samples in epoch seconds. Consumers compare their clock with stale_at and gone_at."""
    def obj(value):
        return value if isinstance(value, dict) else {}

    data = obj(data)
    selected = {e: {} for e in ('claude', 'codex', 'antigravity')}

    def add(engine, k, used, at, reset, src, sample, name='', length=None):
        at = _quota_time(at)
        if at is None or at > now or type(used) not in (int, float) or not 0 <= used <= 100:
            return
        resets = _quota_time(reset)
        if reset is not None and (resets is None or resets < at):
            return
        account = sample.get('account_id') or sample.get('account')
        key = (account if isinstance(account, str) else '', k, name if isinstance(name, str) else '')
        previous = selected[engine].get(key)
        if previous and previous['at'] >= at:
            return
        selected[engine][key] = dict(k=k, used=used if raw else round(used), at=at, reset=resets, stale_at=at + (900 if k == 'five_hour' else 3600),
                                      gone_at=resets or at + (18000 if k == 'five_hour' else 604800), src=src, name=key[2])
        length = length or {'five_hour': 18000, 'weekly': 604800}.get(k)
        if length:   # 窗口多长（秒）：和 reset 一起算出时间走到哪了。单个模型的窗口多长不一定知道，就不写
            selected[engine][key]['len'] = length
        if key[0]:
            selected[engine][key]['account'] = hashlib.sha256(key[0].encode()).hexdigest()[:12]

    live = obj(data.get('claude_live'))
    at = live.get('fetched_ts') or live.get('fetched')
    for field, win in live.items():
        if not isinstance(win, dict):
            continue
        if field in ('five_hour', 'seven_day'):
            k, name = ('five_hour' if field == 'five_hour' else 'weekly'), ''
        elif field.startswith('seven_day_') or field == 'model':
            k, name = 'model', win.get('name') or field.removeprefix('seven_day_').title()
        else:
            continue
        add('claude', k, win.get('used'), at, win.get('resets_at'), 'live', live, name,
            604800 if field.startswith('seven_day') else None)

    desk = obj(data.get('claude_quota'))
    for sample in desk.get('samples', []) if isinstance(desk.get('samples'), list) else [desk]:
        sample = obj(sample)
        at = sample.get('sampled_ts') or sample.get('sampled')
        src = 'statusline' if sample.get('source') == 'Claude Code 状态栏' else 'desktop'
        minutes = sample.get('reset_min')
        stamp = _quota_time(at)
        reset = stamp + minutes * 60 if stamp and type(minutes) is int and 0 <= minutes <= 300 else None
        add('claude', 'five_hour', sample.get('used_5h'), at, reset, src, sample)
        add('claude', 'weekly', sample.get('used_7d'), at, None, src, sample)

    codex = obj(data.get('codex_quota'))
    checked = data.get('codex_checked_ts') or data.get('codex_checked')
    for k, win in (('five_hour', obj(codex.get('five_hour'))), ('weekly', codex)):
        if not win.get('reset_passed'):
            add('codex', k, win.get('used'), win.get('sampled_ts') or codex.get('sampled_ts') or checked,
                win.get('resets_at'), 'codex', codex)
    if codex.get('used') is None and not codex.get('reset_passed'):
        add('codex', 'weekly', data.get('codex_weekly_used'), checked, None, 'legacy', codex)

    ag = obj(data.get('antigravity'))
    for k, field, reset in (('five_hour', 'five_hour', 'five_hour_reset'), ('weekly', 'weekly', 'weekly_reset'),
                            ('model', 'model_left', 'model_reset')):
        value = ag.get(field)
        if type(value) in (int, float) and 0 <= value <= 1:
            sample = obj(obj(ag.get('samples')).get(k))
            at = sample.get('at') if sample else ag.get('checked') if ag.get('running') else None
            add('antigravity', k, (1 - value) * 100, at, ag.get(reset), 'antigravity', ag,
                (ag.get('model_label') or ag.get('requested_model') or '') if k == 'model' else '')
    order = {'five_hour': 0, 'weekly': 1, 'model': 2}
    result = {e: sorted(rows.values(), key=lambda row: (order[row['k']], row['name'])) for e, rows in selected.items()}
    for rows in result.values():
        names = collections.Counter((row['k'], row['name']) for row in rows)
        for row in rows:
            if row.get('account') and names[row['k'], row['name']] > 1:
                row['name'] = (row['name'] + ' #' + row['account'][:8]).strip()
    return result


def _label(pd, cfg):
    try:
        if pd.get('engine') == 'antigravity' and AG_EFFORT_SUFFIX.search(pd.get('model') or ''):
            return 'Antigravity · ' + pd['model']   # 旧适配器直接使用带后缀的完整编号
        return Participant.from_dict(pd, cfg).label()
    except Exception:
        return str((pd or {}).get('engine') or '?')


def moderator_from_summary(d):
    """旧记录（status.json 里没有 moderator_used）：从 summary.md 的"- 主持人："一行看主持人有没有换过人。
    换过人 → {'engine', 'label', 'note'}；总结失败 → 'none'；没换过或还没有结论 → None。"""
    try:
        with open(record_file(d, 'summary.md'), encoding='utf-8', errors='replace') as f:
            head = f.read(3000)
    except (OSError, CouncilError):
        return None
    m = re.search(r'^- 主持人：(.*)$', head, re.M)
    if not m:
        return None
    line = m.group(1).strip()
    if line == '无':
        return 'none'
    if '原主持人出错，已换人' not in line:
        return None
    label = line.split('（原主持人出错')[0].strip()
    eng = next((e for e, n in (('codex', 'Codex'), ('claude', 'Claude'), ('antigravity', 'Antigravity'), ('antigravity', 'Gemini'))
                if label.startswith(n)), None)
    return {'engine': eng, 'label': label, 'note': '原主持人出错，已换人'} if eng else None


def merge_job_status(summary, st, lang=None):
    """将只读状态合入摘要。清除上一轮的动态字段，保留来源、标题等元数据。"""
    s = dict(summary)
    for k in ('stale', 'stale_reason', 'ag_starting', 'progress_detail', 'verify_counts', 'queue', 'result_version', 'result_at'):
        s.pop(k, None)
    for key in ('start_error_code', 'start_error_value', 'seat_errors', 'cost'):
        s.pop(key, None)
        if key in st:
            s[key] = st[key]
    if ag_starting(st):
        s['ag_starting'] = True
    s.update(state=st['state'], progress=progress_text(st, lang), started=st.get('started') or s.get('started'),
             updated=st.get('updated'), finished=st.get('finished'), seconds=st.get('seconds'), error=st.get('error'))
    if st.get('stale_reason'):
        s.update(stale=True, stale_reason=st['stale_reason'])
    elif st['state'] == 'queued' and st.get('queue'):
        s['queue'] = st['queue']
    if isinstance(st.get('progress_detail'), dict):
        s['progress_detail'] = st['progress_detail']
    vc = st.get('verify_counts')
    if isinstance(vc, dict) and all(type(vc.get(k)) is int and vc[k] >= 0 for k in ('verified', 'doubtful', 'missing')):
        s['verify_counts'] = {k: vc[k] for k in ('verified', 'doubtful', 'missing', 'done', 'total') if type(vc.get(k)) is int}
    if 'moderator_used' in st:
        mod = st['moderator_used']
        engine = mod.get('engine') if isinstance(mod, dict) else None
        s.update(moderator_engine=engine, moderator=(mod.get('label') or s.get('moderator') or engine) if engine else '无')
    version = result_version(st)
    if version:
        s['result_version'] = version
        if st.get('seen_since'):
            s['seen_since'] = st['seen_since']
        if st.get('result_at') is not None:
            s['result_at'] = st['result_at']
    return s


def job_summary(d, cfg, *, readonly=False, status=None, job=None, find=None):
    if job is None:
        job = rjson(os.path.join(d, 'job.json'))
    if not job:
        return None
    st = status if status is not None else (job_status_readonly(d, cfg) if readonly else read_job_status(d, cfg))
    s = {'id': job.get('id') or os.path.basename(d), 'kind': job.get('kind'), 'source': job.get('source') or '终端',
         'started': job.get('created')}
    # 发起会商的窗口：新记录写在 job.json 里；旧记录只有"来源"，就按来源归类（council backfill 会从对话记录里补上）
    o = job.get('origin') if isinstance(job.get('origin'), dict) else None
    s['origin'] = o or {'app': s['source'], 'title': s['source'], 'id': 'src·' + s['source']}
    s['project'] = project_key(s['origin'])
    s['asker'] = job_asker(job)
    if st.get('request_id'):
        s['request_id'] = st['request_id']
    if job.get('thread') and not readonly:
        s['thread_key'] = (find or _summary_thread_key)(job['thread'])
    if isinstance(job.get('ref'), dict) and isinstance(job['ref'].get('id'), str) and job['ref']['id']:
        s['rf'] = job['ref']['id']   # 从哪条记录里选中一句交给另一位提问的
    if job.get('kind') == 'ask':
        t = job.get('target') or {}
        s.update(title=(job.get('prompt') or '')[:240], engines=[t.get('engine')], labels=[_label(t, cfg)],
                 thread=job.get('thread'), files=len(job.get('files') or []))
    else:
        actual = st.get('actual_seats') or {}
        m = actual.get('moderator') or job.get('moderator')
        ps = [actual.get(key) or job.get(key) or {} for key in ('a', 'b', 'c') if key != 'c' or job.get(key)]
        s.update(title=(job.get('question') or '')[:240], engines=[x.get('engine') for x in ps],
                 labels=[_label(x, cfg) for x in ps], moderator=_label(m, cfg) if m else '无',
                 moderator_engine=(m or {}).get('engine'),
                 template=job.get('template'), rounds=job.get('rounds'), files=len(job.get('files') or []))
        if m:   # 指定的主持人出错、换了人：显示真正做总结的那位
            mu = st['moderator_used'] if 'moderator_used' in st else moderator_from_summary(d)
            if isinstance(mu, dict) and mu.get('engine'):
                s.update(moderator=mu.get('label') or s['moderator'], moderator_engine=mu['engine'])
                if mu.get('note') or mu['engine'] != m['engine']:
                    s['moderator_note'] = mu.get('note') or '原主持人出错，已换人'
            elif 'moderator_used' in st or mu == 'none':
                s.update(moderator='无', moderator_engine=None, moderator_note='主持人总结失败')
    seats = {k: job[k] for k in ('target', 'a', 'b', 'c', 'moderator') if job.get(k)}
    seats.update(st.get('actual_seats') or {})
    if 'moderator_used' in st:
        seats['moderator'] = st.get('moderator_used') or {}
    choices = {k: {f: p[f] for f in ('auto', 'choice_note', 'choice_i18n') if f in p}
               for k, p in seats.items() if p.get('choice_note') or p.get('auto')}
    if choices:
        s['choices'] = choices
    s = merge_job_status(s, st, (cfg.get('panel') or {}).get('lang', 'zh'))
    if s.get('result_version'):
        kinds = ('error',) if st['state'] == 'error' else ('answer', 'return', 'summary')
        if st['state'] == 'done' and s['kind'] == 'debate' and not s.get('moderator_engine'):
            kinds += ('statement',)
        flow = st.get('flow')
        for event in reversed(flow if isinstance(flow, list) else []):
            if (isinstance(event, dict) and event.get('k') in kinds and type(event.get('t')) in (int, float)
                    and 0 < event['t'] <= time.time() + 5
                    and all(isinstance(event.get(k), str) and event[k] for k in ('id', 'from', 'to'))):
                s['delivery'] = {k: event[k] for k in ('id', 't', 'k', 'from', 'to')}
                break
    return s


# ---------------------------------------------------------------- 谁在做什么（now）
# 全软件只在这里推断一次：面板数据.js、/api/live、设计预览都带着它，小窗也调用 job_now()。前端用 面板素材/状态.js 解释。
# 只看传进来的字典；拿不准的字段一律不写，状态拿不准就是 unknown，绝不猜。时间都是秒。
STANCES = {'pro': ('正方', 'For', '찬성'), 'con': ('反方', 'Against', '반대'), 'neutral': ('中立', 'Neutral', '중립')}
_SEAT_KEYS = {'甲': 'a', '乙': 'b', '丙': 'c'}


def _now_round(order, engines, flow, fresh):
    """本轮各席：最后一串连续的 assign 是这一轮派的活，数它后面的交稿和出错。
    返回 (这一轮从什么时候起, {席位: (状态, 从什么时候起)})。fresh 之前的派活是续跑前的，没交的算还没轮到。"""
    end = len(flow)
    while end and flow[end - 1]['k'] != 'assign':
        end -= 1
    start = end
    while start and flow[start - 1]['k'] == 'assign':
        start -= 1
    batch, after = flow[start:end], flow[end:]
    sent = {e['seat']: e for e in batch if e.get('seat') in engines}
    if not sent:   # 旧流水不带席位：按成员对应，同一位成员占两席时按先后
        for engine in dict.fromkeys(engines.values()):
            own = [k for k in order if engines[k] == engine]
            sent.update(zip(own, [e for e in batch if e['to'] == engine][-len(own):]))
    back = {}
    for e in after:
        seat = e.get('seat')
        if e['k'] == 'statement' and seat is None:
            seat = next((k for k in order if k in sent and k not in back and engines[k] == e['from']), None)
        if e['k'] in ('statement', 'error') and seat in engines:
            back.setdefault(seat, e)
    result = {}
    for k in order:
        e, r = sent.get(k), back.get(k)
        if r and r['k'] == 'statement':
            result[k] = 'done', r['t']
        elif not sent:
            result[k] = 'wait', None
        elif e is None:   # 这一轮没再派给他：续跑时已经保存了他的发言
            result[k] = 'done', _last_statement(k, engines, flow)
        elif e['t'] < fresh:
            result[k] = 'wait', None
        else:
            result[k] = ('fail', r['t']) if r else ('write', e['t'])
    begun = [e['t'] for e in sent.values() if e['t'] >= fresh]
    return (min(begun) if begun else None), result


def _last_statement(seat, engines, flow):
    alone = list(engines.values()).count(engines[seat]) == 1
    return next((e['t'] for e in reversed(flow) if e['k'] == 'statement'
                 and (e.get('seat') == seat or 'seat' not in e and alone and e['from'] == engines[seat])), None)


def job_now(job, st, live=None, d=None, at=None):
    """一场会商此刻的样子：谁在写、谁交了稿、第几轮、从什么时候起。

    job 是 job.json，st 是 read_job_status() 或 job_status_readonly() 的结果，live 是 live.json；给了 d（记录目录）才判断能不能接着跑。
    缺文件、旧格式、坏数据都不报错。"""
    at = time.time() if at is None else at
    job, st, live = (x if isinstance(x, dict) else {} for x in (job, st, live))

    def when(value):
        if isinstance(value, str):
            try:
                value = _ts(value)
            except (OverflowError, OSError):
                return None
        # 电脑时钟往回拨过，刚记下的时间就会落在「以后」：一天以内照常算数，更远的是坏数据
        return round(value, 3) if type(value) in (int, float) and 0 < value <= at + 86400 else None

    def latest(*values):
        return max(filter(None, map(when, values)), default=None)

    def events(source):
        flow = source.get('flow')
        # 时间一律先取整到毫秒再比先后：别处的时间都取过整，差几十微秒的两件事不能因此比反
        return [dict(e, t=when(e['t'])) for e in (flow if isinstance(flow, list) else ())
                if isinstance(e, dict) and type(e.get('t')) in (int, float) and when(e['t'])
                and all(isinstance(e.get(k), str) for k in ('k', 'from', 'to')) and isinstance(e.get('seat', ''), str)]

    def part(source, key):
        value = source.get(key)
        return value if isinstance(value, dict) else {}

    def count(value):
        return value if type(value) is int and 0 <= value < 100000 else None

    reason, state, kind = st.get('stale_reason'), st.get('state'), job.get('kind')
    state = ('interrupted' if reason == 'exited' else 'unknown' if reason or not isinstance(state, str) or state not in STATE_ZH
             else state)
    if reason == 'unreadable' or kind not in ('ask', 'debate'):
        return {'v': 1, 'state': state, 'phase': None, 'seats': []}
    ended = state in ENDED
    starting = state == 'running' and st.get('ag_starting') is True

    def newest(rows):
        tail = str(rows[-1].get('id')).rpartition(':')[2] if rows else ''
        return (rows[-1]['t'], int(tail) if tail.isascii() and tail.isdecimal() and len(tail) < 19 else 0) if rows else (0, 0)

    flow = max(events(live), events(st), key=newest)   # live.json 攒着写，可能比 status.json 旧半秒
    acts, heard = part(live, 'act'), part(live, 'seen')
    ns, fresh = job.get('created_ns'), when(st.get('attempt_at')) or 0
    began = when(ns / 1e9 if type(ns) is int and 0 < ns < 10 ** 21 else None) or when(st.get('started')) or when(job.get('created'))
    end = (when(st.get('result_at')) or when(st.get('finished'))) if ended else None
    if state == 'interrupted' and not end:   # 进程没了，没人记下结束时间：取最后一次有动静
        end = latest(st.get('updated'), flow[-1]['t'] if flow else None, *heard.values())
    phase_at, app_at = when(st.get('phase_at')), when(st.get('ag_start_at'))
    seats, failed = [], []

    def last(kinds, seat=None, after=0):
        return next((e for e in reversed(flow) if e['k'] in kinds and e['t'] >= after and seat in (None, e.get('seat'))), None)

    def add(name, engine, role, what, since=None):
        if not isinstance(engine, str) or not engine:
            return
        key = 'ask' if name == 'answer' else name
        if what == 'write' and starting and engine == 'antigravity':
            what, since = 'start', latest(since, app_at)
        row, act = {'seat': name, 'id': engine, 'role': role, 'state': what}, part(acts, key)
        if when(since):
            row['since'] = when(since)
        stance = part(job, 'stances').get(name)
        if role == 'seat' and isinstance(stance, str) and stance in STANCES:
            row['stance'] = stance
        if what in ('write', 'start'):
            busy = (state == 'running' and what == 'write' and type(act.get('t')) in (int, float)
                    and when(act['t']) and at - act['t'] <= 60)
            # 旧版的 live.json 没有 seen：续期的 t 只能证明程序还在，但总比误报「没动静」好
            seen = latest(since, heard.get(key), act['t'] if busy and key not in heard else None)
            if seen:
                row['seen'] = seen
            if busy and isinstance(act.get('k'), str):
                row['doing'] = act['k']
                if isinstance(act.get('l'), str) and act['l']:
                    row['what'] = act['l']
        elif what in ('done', 'fail'):
            if 'since' in row:
                row['seen'] = row['since']
            if what == 'fail':
                failed.append(engine)
        seats.append(row)

    out = {'v': 1, 'state': state, 'phase': None, 'round': 0, 'rounds': 0}
    if kind == 'ask':
        sent, act = last(('ask',)), part(acts, 'ask')
        back = last(('answer',) if state == 'done' else ('error',))
        since = None
        if state == 'queued':
            what = 'wait'
        elif state == 'done':
            what, since = 'done', back['t'] if back else end
        elif state == 'error':   # 只有真发给他了、或他的程序没启动起来，才算他没答上
            blamed = back and back.get('seat') == 'answer' or st.get('start_error_code') or sent and 'seat' not in sent
            what, since = ('fail', back['t'] if back else end) if blamed else ('wait', None)
        elif sent or act or starting:
            what, since = 'write', sent['t'] if sent else act.get('since')
        else:
            what = 'wait'
        out['phase'] = None if state in ('queued', 'done') else 'ask'
        add('answer', part(job, 'target').get('engine'), 'answer', what, since)
        try:
            asker = job_asker(job)
        except (AttributeError, TypeError):
            asker = 'user'
        if asker != 'user':
            add('ask', asker, 'ask', 'wait')
        phase_since = seats[0].get('since') if seats else None
    else:
        order = [k for k in 'abc' if isinstance(part(job, k).get('engine'), str)]
        engines = {k: job[k]['engine'] for k in order}
        detail = part(st, 'progress_detail')
        stage, number = detail.get('stage'), count(detail.get('round'))
        used = count(st.get('rounds_used'))
        batch_at, now_seats = _now_round(order, engines, flow, fresh)
        if state == 'queued' or state == 'done':
            phase, number = None, used if state == 'done' else 0
        elif stage in ('summary', 'verify'):
            phase, number = stage, used if used is not None else count(st.get('partial_round'))
        elif stage in ('round', 'partial') and number is not None:
            if stage == 'round' and phase_at and batch_at and batch_at > phase_at:
                number += 1   # 新一轮的活已经派出去，status.json 还差几十毫秒没写
            phase = 'cross' if number else 'open'
        else:
            phase, number = 'open' if state == 'running' else None, 0
        out.update(phase=phase, rounds=count(job.get('rounds')) or 0)
        if number is None:
            out.pop('round')   # 旧记录没写实际质询了几轮
        else:
            out['round'] = number
        errors = {_SEAT_KEYS.get(e.get('seat')) for e in (st.get('seat_errors') if isinstance(st.get('seat_errors'), list) else ())
                  if isinstance(e, dict) and isinstance(e.get('seat'), str) and e.get('round') == number}
        for k in order:
            if state == 'done':
                what, since = 'done', _last_statement(k, engines, flow)
            elif state == 'queued' or phase in ('summary', 'verify'):
                what, since = 'wait', None
            else:
                what, since = now_seats[k]
                if what in ('write', 'wait') and k in errors and ended:
                    what, since = 'fail', None
            add(k, engines[k], 'seat', what, since)
        moderator = part(job, 'moderator')
        if moderator:
            replaced = part(st, 'moderator_used')
            lost = 'moderator_used' in st and not replaced   # 三位都没总结成
            summed = last(('summary',), after=phase_at if phase == 'summary' and phase_at else batch_at or 0)
            broken = [e for e in flow if e['k'] == 'error' and e.get('seat') == 'mod' and e['t'] >= fresh]
            what, since = 'wait', None
            if phase == 'summary' or state == 'done':
                if lost:
                    what, since = 'fail', broken[-1]['t'] if broken else None
                elif summed or state == 'done':
                    what, since = 'done', summed['t'] if summed else None
                elif phase_at or not fresh:
                    what = 'write'
                    since = latest(phase_at or max((t for t in (_last_statement(k, engines, flow) for k in order) if t), default=None),
                                   broken[-1]['t'] if broken else None)
            failed.extend(e['from'] for e in broken)
            add('mod', (summed or {}).get('from') or (replaced or moderator).get('engine'), 'mod', what, since)
        phase_since = (batch_at or fresh or began if phase in ('open', 'cross') else
                       phase_at or max((e['t'] for e in flow if e['k'] in ('statement', 'summary')), default=None))
        if phase == 'verify' and count(detail.get('done')) is not None and count(detail.get('total')) is not None:
            out['verify'] = [detail['done'], detail['total']]
    if starting and out['phase'] in ('ask', 'open') and {row['state'] for row in seats} & {'start', 'write', 'done'} == {'start'}:
        out['state'] = 'starting'
    since = end if ended else fresh or began if state == 'queued' else phase_since
    times = dict(began=began, since=since,
                 seen=end if ended else latest(began, since, flow[-1]['t'] if flow else None, *(row.get('seen') for row in seats),
                                               st.get('updated') if out['phase'] == 'verify' else None))
    out.update({k: when(v) for k, v in times.items() if when(v)})
    out['seats'] = seats
    ahead = count(part(st, 'queue').get('ahead'))
    if state == 'queued' and ahead is not None:
        out['ahead'] = ahead
    if failed:
        out['failed'] = list(dict.fromkeys(failed))
    if st.get('wrapup') and state == 'running' and out['phase'] in ('open', 'cross'):
        out['wrapping'] = True
    if d and kind == 'debate' and state in ('error', 'interrupted', 'stopped'):
        point = resume_point(d, st, len(order))
        if point:
            out['resume'] = point
    return out


def resume_point(d, st, size):
    """这场辩论能从断点接着跑时，返回从哪里接、已经保存了几份发言；不能就返回 None。"""
    st = st.copy()
    try:
        _require_resume(d, st)   # 旧记录可能在检查时补出断点，不能改写展示用的状态
    except (CouncilError, OSError, ValueError, KeyError, TypeError):
        return None
    detail = st.get('progress_detail') if isinstance(st.get('progress_detail'), dict) else {}
    number = st.get('partial_round')
    if type(number) is not int:   # 停下时一份发言都没有：从头开始
        return {'phase': 'open', 'round': 0, 'saved': 0}
    if detail.get('stage') in ('summary', 'verify'):
        return {'phase': detail['stage'], 'round': number, 'saved': (number + 1) * size}
    if type(detail.get('round')) is int and detail['round'] >= number:
        number = detail['round']
    done = detail.get('done') if type(detail.get('done')) is int else 0
    return {'phase': 'cross' if number else 'open', 'round': number, 'saved': number * size + min(max(done, 0), size)}


_TURN_RE = re.compile(r'(?m)^## \d{4}-\d{2}-\d{2} (?!\d{2}:\d{2}:\d{2} · 带回 · )')   # 带回段落不算问答轮数


def topic_turns(text):
    """话题 md 里真正的问答轮数：只数 '## 2026-11-07 04:25:55 · …' 这种轮次标题，不数回答里的小标题。"""
    return len(_TURN_RE.findall(text or ''))


# ---------------------------------------------------------------- 话题带回：把别处（别的窗口、别的 AI）的进展写回话题
NOTE_MAX = 20000
_NOTE_HEAD = re.compile(r'(?m)^(#{1,2} \d{4}-\d{2}-\d{2} )')


_RETURN_MARK = re.compile(r'(?m)^<!-- roundbench-return:[0-9a-f]{64} -->\r?\n')


def _return_mark(request_id):
    return '<!-- roundbench-return:' + hashlib.sha256(request_id.encode()).hexdigest() + ' -->\n'


def _return_text(text):
    return text.replace('\r\r\n', '\n').replace('\r\n', '\n').replace('\r', '\n')


def _note_markdown(note):
    body = _NOTE_HEAD.sub(r' \1', _return_text(note['text']))
    return f"\n## {note['at']} · 带回 · {note['from']}\n\n{body}{note_files_block(note.get('files'))}\n"


def _return_markdown(mp, note, *, repair=False):
    """The topic lock serializes JSON and Markdown updates. A tagged block is all-or-nothing."""
    try:
        raw = Path(mp).read_bytes()
    except FileNotFoundError:
        raw = b''
    block = _note_markdown(note)
    mark = _return_mark(note['request_id'])
    body = _return_text(raw.decode('utf-8'))
    if block + mark in body:
        return body
    if not repair:
        return None
    # Before v4.10, a successful append had no request marker. Adopt that exact block.
    updated = None
    if not note.get('tagged'):
        # 旧版在 Windows 上写出的 CRCRLF 也只代表一次换行。只插入标记，原文保持原样。
        old = rb'(?:\r\r\n|\r\n|\r(?!\r?\n)|\n)'.join(re.escape(s.encode()) for s in block.split('\n'))
        for match in re.finditer(old, raw):
            end = match.end()
            if not raw.startswith(b'<!-- roundbench-return:', end):
                newline = '\r\n' if raw.endswith(b'\r\n', 0, end) else '\n'
                updated = raw[:end] + mark.replace('\n', newline).encode() + raw[end:]
                break
    if updated is None:
        updated = raw + (block + mark).replace('\n', os.linesep).encode()
    if not write_atomic(mp, updated):
        raise CouncilError(ui_text('带回正文尚未写入', 'The returned update was not saved', '가져온 진행 내용을 저장하지 못했습니다'))
    return _return_text(updated.decode('utf-8'))


def add_topic_note(topic, text, source, files=None, engine=None, client=None, request_id=None, before_effect=None, handoff_id=None):
    """给已有的话题追加一段"带回"：话题 md 里是 '## 时间 · 带回 · 来源' 加正文，话题 json 的 notes 里记一条。
    不算问答轮数；下次在这个话题里提问时，没看过它的成员会先看到它（见 run_ask）。"""
    text = _return_text(text).strip() if isinstance(text, str) else ''
    if not 1 <= len(text) <= NOTE_MAX:
        raise CouncilError(f'带回的内容要 1–{NOTE_MAX} 字。')
    source = re.sub(r'\s+', ' ', str(source or '')).strip()[:60] or '其他'
    if not isinstance(topic, str) or not topic.strip():
        raise CouncilError(ui_text('找不到这个话题。', 'Topic not found.', '해당 주제를 찾을 수 없습니다.'))
    jp, mp, _ = thread_paths(topic)
    # 新旧持久键都要用所存原名反向核对。原名和另一话题的短键重合时拒绝歧义。
    if _seen_record_id(topic) and len(topic) <= 82:
        direct = read_topic(os.path.join(TOPIC_DIR, topic + '.json'))
        if direct and isinstance(direct.get('name'), str) and thread_key(direct['name']) == topic:
            if os.path.exists(jp) and direct['name'] != topic and os.path.normcase(os.path.abspath(jp)) != os.path.normcase(
                    os.path.abspath(os.path.join(TOPIC_DIR, topic + '.json'))):   # 规范化后指到同一个文件不算歧义
                raise CouncilError(ui_text('话题键有歧义，请使用原话题全名。', 'Ambiguous topic key. Use the original full name.',
                                           '주제 키가 모호합니다. 원래 주제의 전체 이름을 사용하세요.'))
            topic = direct['name']
            jp, mp, _ = thread_paths(topic)
    if not os.path.exists(jp):   # 先查话题在不在，再加锁：不然会留下孤儿 .lck
        raise CouncilError(ui_text('找不到这个话题。', 'Topic not found.', '해당 주제를 찾을 수 없습니다.'))
    with topic_meta_lock(jp):
        info = read_topic(jp) if os.path.exists(jp) else None
        if info is None:
            raise CouncilError(ui_text('找不到这个话题。', 'Topic not found.', '해당 주제를 찾을 수 없습니다.'))
        at = now()
        notes = info.get('notes') if isinstance(info.get('notes'), list) else []
        if 'turns' not in info:
            info.setdefault('legacy_bytes', os.path.getsize(mp) if os.path.isfile(mp) else 0)
        entry = note_entry(at, source, text, files, engine)
        entry['seq'] = len(info.get('turns') or []) + len(notes)
        if client:
            entry['client'] = client
        prior = next((n for n in notes if request_id and n.get('request_id') == request_id), None)
        if before_effect:
            before_effect()
        if prior is None:
            if request_id:
                entry.update(request_id=request_id, tagged=True)
            _repair_topic_md(mp, info)
            info.update(notes=notes + [entry], updated=at)
            save_topic(jp, info)
        if request_id:
            _return_markdown(mp, prior or entry, repair=True)
        else:
            _append_topic_md(jp, mp, info, _note_markdown(entry))
        sender = prior or entry
        topic_flow(topic, 'return', flow_member(sender.get('engine') or sender['from']), info.get('asker') or 'user',
                   request_id=request_id, handoff_id=handoff_id)
    refresh()
    return info.get('name') or topic


def _replace_return_block(mp, old, new):
    """话题 Markdown 里把 old 那一段带回换成 new（同一条，位置不变）。换过了就什么也不做；找不到原段才补写到末尾。"""
    try:
        raw = Path(mp).read_bytes()
    except FileNotFoundError:
        raw = b''
    mark = _return_mark(old['request_id'])
    if _note_markdown(new) + mark in _return_text(raw.decode('utf-8')):
        return
    pattern = rb'(?:\r\r\n|\r\n|\r(?!\r?\n)|\n)'.join(re.escape(s.encode()) for s in (_note_markdown(old) + mark).split('\n'))
    found = list(re.finditer(pattern, raw))
    if not found:
        _return_markdown(mp, new, repair=True)
        return
    hit = found[-1]
    newline = b'\r\n' if b'\r\n' in hit.group(0) else b'\n'
    updated = raw[:hit.start()] + (_note_markdown(new) + mark).replace('\n', '\r\n' if newline == b'\r\n' else '\n').encode() + raw[hit.end():]
    if not write_atomic(mp, updated):
        raise CouncilError(ui_text('带回正文尚未写入', 'The returned update was not saved', '가져온 진행 내용을 저장하지 못했습니다'))


def update_topic_note(topic, request_id, text):
    """把已带回的那一条（按 request_id 找）改成新的全文：话题 json 和 Markdown 里仍是这一条，不新增。返回是否改了。
    先改 Markdown 再改 json：中途断了，下一次重做同一步也不会出错。"""
    text = _return_text(text).strip() if isinstance(text, str) else ''
    if not 1 <= len(text) <= NOTE_MAX:
        raise CouncilError(f'带回的内容要 1–{NOTE_MAX} 字。')
    jp, mp, _ = thread_paths(topic)
    if not os.path.exists(jp):
        raise CouncilError(ui_text('找不到这个话题。', 'Topic not found.', '해당 주제를 찾을 수 없습니다.'))
    with topic_meta_lock(jp):
        info = read_topic(jp)
        notes = info.get('notes') if info and isinstance(info.get('notes'), list) else []
        note = next((n for n in notes if isinstance(n, dict) and n.get('request_id') == request_id), None)
        if note is None:
            raise CouncilError(ui_text('找不到这条带回。', 'Brought-back note not found.', '해당 가져오기를 찾을 수 없습니다.'))
        if _return_text(note.get('text') or '').strip() == text:
            return False
        _replace_return_block(mp, note, dict(note, text=text))
        note['text'] = text
        info['updated'] = now()
        save_topic(jp, info)
    write_thread_view(topic)
    refresh()
    return True


def _turn_engine(turn):
    label = str(turn.get('to') or '').split(' · ', 1)[0]
    return turn.get('engine') or ('mock' if label == '模拟模型' else member_of(label))


def _turns_seen(turns, engine, session):
    if not session or not (session.get('id') or session.get('pending')):
        return 0
    seen = session.get('turns_seen')
    if type(seen) is int:
        return max(0, min(seen, len(turns)))
    return next((i + 1 for i in reversed(range(len(turns))) if _turn_engine(turns[i]) == engine), len(turns))


_PROMPT_LIMIT = 8000
_LEGACY_HEAD = re.compile(rb'(?m)^(?:\xef\xbb\xbf)?## (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) ' + '· '.encode() + rb'([^\r\n]+)\r?$')
_LEGACY_REPLY = re.compile(rb'(?m)^### ' + '回复'.encode() + rb'\r?$')


def _legacy_prompt_tail(path, size):
    """Read the original question and a bounded tail without copying entire archived replies."""
    import mmap
    rows, first, count, used = [], None, 0, 0
    try:
        with open(path, 'rb') as file:
            end = os.fstat(file.fileno()).st_size
            if size is not None:
                end = min(end, size)
            if not end:
                return [], 0
            with mmap.mmap(file.fileno(), end, access=mmap.ACCESS_READ) as archive:
                heads = list(_LEGACY_HEAD.finditer(archive))
                for i, head in enumerate(heads):
                    stop = heads[i+1].start() if i+1 < len(heads) else end
                    names = head[2].decode('utf-8', 'replace')
                    if names.startswith('带回 · ') or ' → ' not in names:
                        continue
                    reply = _LEGACY_REPLY.search(archive, head.end(), stop)
                    if not reply:
                        continue
                    def excerpt(a, b, limit):
                        return archive[a:min(b, a + 4 * limit + 8)].decode('utf-8', 'replace').strip()
                    source, target = names.split(' → ', 1)
                    turn = dict(at=head[1].decode(), to=target, question=excerpt(head.end(), reply.start(), 600),
                                answer=excerpt(reply.end(), stop, 2000), **{'from': source, 'seq': i-len(heads)})
                    first = first or turn
                    weight = min(600, len(turn['question'])) + min(2000, len(turn['answer'])) + 2
                    rows.append((turn, weight))
                    used += weight
                    while len(rows) > 1 and used - rows[0][1] >= _PROMPT_LIMIT:
                        used -= rows.pop(0)[1]
                    count += 1
    except FileNotFoundError:
        pass
    tail = [row for row, _ in rows]
    return ([first] + tail if first and first is not tail[0] else tail), count


def topic_preamble(info, engine, session, path, *, handoff=False):
    turns = info.get('turns') or []
    resumed = bool(session and (session.get('id') or session.get('pending')))
    seen = _turns_seen(turns, engine, session)
    turns = [t for t in turns[seen:] if not resumed or _turn_engine(t) != engine]
    archived, count = [], 0
    if path and not resumed and ('turns' not in info or info.get('legacy_bytes')):
        archived, count = _legacy_prompt_tail(path, info.get('legacy_bytes'))
    notes = [n for n in info.get('notes') or [] if isinstance(n, dict) and n.get('text')]
    cursor = (session or {}).get('notes_seen', 0) if resumed else 0
    fresh = notes[max(0, cursor) if type(cursor) is int else 0:]
    total = count + len(turns) + len(fresh)
    if not total:
        return '', len(notes), 0

    lang = (load_cfg().get('panel') or {}).get('lang') or 'zh'
    files_label = ui_text(FILES_LABEL, 'Changed files:', '변경한 파일:', lang=lang)
    title, footer, original, latest, question, answer, cut, skipped, full = ui_text(
        ('【这个话题此前的讨论】', '【以上是背景引用，请独立回答下面的问题】', '最初问题', '最近带回',
         '问：', '答：', '…（节选）', '已略去 {n} 条', '完整话题'),
        ('[Earlier discussion in this topic]', '[Quoted background. Answer the next question independently.]',
         'Original question', 'Latest returned update', 'Q: ', 'A: ', '… (excerpt)', '{n} items omitted', 'Full topic'),
        ('【이 주제의 이전 대화】', '【위 인용을 참고하여 다음 질문에 독립적으로 답하세요】', '처음 질문',
         '최근 가져온 진행 내용', '질문: ', '답변: ', '… (발췌)', '항목 {n}개 생략', '전체 주제'), lang=lang)
    if not turns and not archived:
        title, footer = ui_text(
            ('【自上次对话以来，用户在别处继续了这个话题，带回的进展如下】', '【以上是背景，下面是这次的问题】'),
            ('[Updates returned since the last conversation]', '[Background ends. The current question follows.]'),
            ('【지난 대화 이후 가져온 진행 내용】', '【배경 인용 끝. 다음은 이번 질문입니다】'), lang=lang)
    if handoff:
        footer = ''
    discussion = archived + turns
    first = discussion[0] if discussion and not resumed else None
    last = discussion[-1] if discussion else None
    note = fresh[-1] if fresh else None
    entries = discussion + fresh
    def order(pair):
        i, item = pair
        return str(item.get('at') or ''), item.get('seq') if type(item.get('seq')) is int else i
    entries = [entry for _, entry in sorted(enumerate(entries), key=order)]
    locator = full + ' · ' + (str(path) if path and len(str(path)) <= 512 else 'council_topic(full=true)')
    # Reserve the locator and the largest possible omission count before assigning space.
    room = _PROMPT_LIMIT - len(title + footer + locator + skipped.format(n=total)) - 12
    chosen = {}
    clipped = False
    notes_seen = len(notes)
    def clip(value, limit):
        nonlocal clipped
        text = str(value or '').strip()
        if len(text) <= limit:
            return text
        clipped = True
        return text[:limit-len(cut)].rstrip() + cut

    priority = [first, last, note, *reversed(entries)]
    for item in priority:
        if item is None or id(item) in chosen:
            continue
        source = clip(item.get('at'), 24) + ' · ' + clip(item.get('from') or '?', 90)
        if 'text' in item:
            text = _return_text(item['text']).strip()
            files = note_files_block(item.get('files'), files_label)
            if item is note:
                block = latest + '\n' + source + '\n'
                limit = room - len(block) - 2
                if len(text) > limit:
                    # 先留正文首尾。正文未读全时，下次续接仍带上本条。
                    clipped = True
                    notes_seen -= 1
                    tail = (limit - len(cut)) // 3
                    text = text[:limit-len(cut)-tail] + cut + text[-tail:]
                block += text
                budget = limit - len(text)
                if files and budget > len(files_label) + len(cut) + 5:
                    block += '\n\n' + clip(files, budget - 2)
                elif files:
                    clipped = True
            else:
                block = source + '\n' + clip(text + files, 2400)
        else:
            block = source + ' → ' + clip(item.get('to') or '?', 90) + '\n'
            block += (original + ' · ' if item is first else '') + question + clip(item.get('question'), 600)
            block += '\n' + answer + clip(item.get('answer'), 600 if item is first and first is not last else 1800)
        if len(block) + 2 <= room:
            chosen[id(item)] = block
            room -= len(block) + 2
    omitted = total - len(chosen)
    notice = (skipped.format(n=omitted) + ' · ' if omitted else '') + locator if omitted or clipped else ''
    body = '\n\n'.join(chosen[id(item)] for item in entries if id(item) in chosen)
    return title + '\n' + (notice + '\n' if notice else '') + body + '\n\n' + footer + '\n\n', notes_seen, omitted


def turns_preamble(info, engine, session, path):
    return topic_preamble(dict(info, notes=[]), engine, session, path)[0]


def notes_preamble(tinfo, engine):
    info = tinfo or {}
    session = (info.get('sessions') or {}).get(engine)
    return topic_preamble({'notes': info.get('notes')}, engine, session, None)[:2]


# ---------------------------------------------------------------- v4.5 换到别的 AI 接着做 · 带回 · 接回来
# 交出去：简报存成文件（话题绑定）→ 在 Codex 的新终端 / Antigravity 的新对话里打开；带回：mode=return 或面板里手动带回，记下是谁做的；
# 接回来：council_topic 读话题时间线（提问、回答、带回，都带来源）。设计预览里只存文件、绝不启动任何程序。
HANDOFF_DIR = os.path.join(HOME, '交接')
HANDOFF_TARGETS = ('claude', 'codex', 'antigravity', 'muse')
HANDOFF_BRIEF_MAX = 200000
FILES_LABEL = '改过的文件：'
_HO_NAMES = {'claude': 'Claude', 'codex': 'Codex', 'antigravity': 'Antigravity', 'muse': 'Muse'}
# Muse 只在交接和带回里出现：不是提问、辩论的席位，所以不在 MEMBERS 里（那份名单要和面板、小窗逐项对得上）。
VISITORS = {'muse': 'Muse'}
VISITOR_ALIASES = {'meta muse': 'muse', 'muse code': 'muse', 'muse-code': 'muse', 'meta-muse': 'muse'}


def is_preview():
    """设计预览进程（已读只在内存里）：交接只存文件，不启动程序。"""
    return SEEN_MEMORY[0] is not None


def member_of(name):
    """带回来源的名字 → 成员编号（Claude Code → claude、Gemini → antigravity）；认不出是 ''。"""
    n = re.sub(r'\s+', ' ', str(name or '')).strip().lower()
    ids = [m['id'] for m in MEMBERS if not m.get('preset')]
    a = MEMBER_ALIASES.get(n) or ENGINE_ALIASES.get(n) or VISITOR_ALIASES.get(n) or n
    if a in ids or a in VISITORS:
        return a
    return next((i for i in ids if n.startswith(i)), '')


def note_files(files):
    """带回时「改过的文件」：一行一个或列表，去掉列表符号和重复，最多 30 个。"""
    if files is None:
        return []
    if isinstance(files, str):
        files = re.split(r'[\r\n]+', files)
    if not isinstance(files, (list, tuple)):
        raise CouncilError('改过的文件要是列表。')
    out = []
    for f in files:
        f = re.sub(r'^[-*•]\s+', '', re.sub(r'\s+', ' ', str(f or '')).strip())[:300]
        if f and f not in out:
            out.append(f)
    return out[:30]


def note_files_block(files, label=FILES_LABEL):
    fs = note_files(files)
    return '\n\n' + label + '\n' + '\n'.join('- ' + f for f in fs) if fs else ''


def note_entry(at, source, text, files=None, engine=None):
    e = {'at': at, 'from': source, 'text': _return_text(text)}
    eng = engine if engine and member_of(engine) == engine else member_of(source)
    if eng:
        e['engine'] = eng
    fs = note_files(files)
    if fs:
        e['files'] = fs
    return e


def ensure_topic(name, fallback='', asker='user', *, fresh=False):
    """话题已经有就用它；没有就按名字（没给名字用 fallback 的第一行）新建一个空话题。返回话题名。"""
    name = str(name or '')
    if not name.strip():
        first = next((ln.strip(' #*>-\t') for ln in str(fallback or '').splitlines() if ln.strip(' #*>-\t')), '')
        name = first[:40].strip() or f'交接 {dt.datetime.now():%m-%d %H:%M}'
    jp, mp, _ = thread_paths(name)
    with topic_meta_lock(jp):
        if os.path.exists(jp):
            if fresh:
                return ensure_topic(name + ' · ' + uuid.uuid4().hex[:12], asker=asker, fresh=True)
            info = require_topic(jp)
            return info.get('name') or name
        os.makedirs(TOPIC_DIR, exist_ok=True)
        at = now()
        save_topic(jp, {'name': name, 'created': at, 'updated': at, 'sessions': {}, 'turns': [], 'asker': asker})
        if not os.path.exists(mp):
            wtext(mp, '')
        write_thread_view(name)
    refresh()
    return name


def codex_home():
    return os.environ.get('CODEX_HOME') or os.path.join(os.path.expanduser('~'), '.codex')


def codex_home_config():
    return os.path.join(codex_home(), 'config.toml')


def _points_to_mcp_server(values):
    """裸文件名和另一套安装无法证明接手方能读到本话题。"""
    ours = os.path.normcase(os.path.abspath(os.path.join(HOME, 'mcp_server.py')))
    for value in values:
        if isinstance(value, str):
            token = value.strip().strip('"\'')
            if os.path.isabs(token) and os.path.normcase(os.path.normpath(token)) == ours:
                return True
    return False


def _server_is_ours(spec):
    if not isinstance(spec, dict) or spec.get('enabled') is False or spec.get('disabled') is True:
        return False
    args = spec.get('args')
    return _points_to_mcp_server([spec.get('command')] + (args if isinstance(args, list) else []))


def _toml_servers(text):
    try:
        import tomllib
    except ImportError:
        tomllib = None
    if tomllib:
        try:
            servers = tomllib.loads(text).get('mcp_servers')
        except (tomllib.TOMLDecodeError, ValueError):
            servers = None
        else:
            return servers if isinstance(servers, dict) else {}
    # 没有 tomllib（3.9/3.10）或解析失败：去掉注释后按段保守判断
    servers, current = {}, None
    lines = iter(text.splitlines())
    for line in lines:
        stripped = line.strip()
        if stripped.startswith('#'):
            continue
        head = re.fullmatch(r'\[\s*mcp_servers\s*\.\s*("[^"]+"|\'[^\']+\'|[^\].\s]+)\s*\]\s*(?:#.*)?', stripped)
        if head:
            current = servers.setdefault(head[1].strip('"\''), {'args': []})
            continue
        if stripped.startswith('['):
            current = None
            continue
        if current is None:
            continue
        key = re.match(r'(\w+)\s*=\s*(.*)', stripped)
        if not key:
            continue
        if key[1] == 'enabled':
            current['enabled'] = not re.match(r'false\b', key[2])
        elif key[1] in ('command', 'args'):
            value = key[2]
            for _ in range(40):   # args 写成多行数组：读到方括号配平为止（最多 40 行，字符串里带方括号时不至于吞掉后面的段）
                if value.count('[') <= value.count(']'):
                    break
                more = next(lines, None)
                if more is None:
                    break
                if not more.strip().startswith('#'):
                    value += '\n' + more
            current['args'] += [a or c for a, c in re.findall(r'"([^"]*)"|\'([^\']*)\'', value)]
    return servers


def codex_has_council():
    """只读看 Codex 的配置里有没有接本工具的 MCP（有的话简报里就让它直接调用 council_handoff）。"""
    try:
        with open(codex_home_config(), encoding='utf-8-sig', errors='replace') as f:
            text = f.read()
    except OSError:
        return False
    return any(_server_is_ours(spec) for spec in _toml_servers(text).values())


def ag_has_council():
    try:
        with open(os.path.join(AG_DIR, 'mcp_config.json'), encoding='utf-8-sig', errors='replace') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return False
    servers = data.get('mcpServers') if isinstance(data, dict) else None
    return isinstance(servers, dict) and any(_server_is_ours(spec) for spec in servers.values())


def handoff_targets_info():
    """面板用：每个交接目标能不能用。why：missing＝没装、closed＝没打开；mcp＝对方已接白宫工具。Claude 一直可用。"""
    out = [{'id': 'claude', 'ok': True}]
    try:
        find_codex()
        out.append({'id': 'codex', 'ok': True, 'mcp': codex_has_council()})
    except CouncilError:
        out.append({'id': 'codex', 'ok': False, 'why': 'missing'})
    try:
        component = ag_exe()
        cfg = load_cfg()
        try:
            ag_hub()
            closed = False
        except CouncilError:
            closed = True
        auto = cfg['antigravity'].get('auto_start', True) is True
        if closed and not auto:
            out.append({'id': 'antigravity', 'ok': False, 'why': 'closed'})
        elif closed and not ag_app_exe(component):
            out.append({'id': 'antigravity', 'ok': False, 'why': 'missing'})
        else:
            out.append({'id': 'antigravity', 'ok': True, 'mcp': ag_has_council(),
                        'needs_start': closed, 'startup_timeout_seconds': ag_start_timeout(cfg) if auto else 0})
    except CouncilError:
        out.append({'id': 'antigravity', 'ok': False, 'why': 'missing'})
    out.append({'id': 'muse', 'ok': True} if muse_aumid() else {'id': 'muse', 'ok': False, 'why': 'missing'})
    return {'targets': out, 'preview': is_preview()}


def muse_reply_note(reply):
    """给 Muse 的回写要求（它读写本机文件，但不能调用 Roundbench）。"""
    return ui_text(f'把完整回答（新结论、改过的文件、待定问题）写进文件 {reply}，UTF-8 编码；写完后最后一行单独写 {MUSE_END}（不加引号和别的符号）。写不了文件就把回答直接发在聊天里。',
                   f'Write your complete answer (findings, changed files, open questions) to {reply} as UTF-8, and put {MUSE_END} alone on the last line when done (no quotes or other symbols). If you cannot write files, send the answer in the chat.',
                   f'전체 답변(새 결론, 수정한 파일, 남은 질문)을 UTF-8로 {reply}에 쓰고, 끝나면 마지막 줄에 {MUSE_END}만 따로 적으세요(따옴표나 다른 기호 없이). 파일을 쓸 수 없으면 답변을 채팅에 그대로 보내세요.')


def handoff_footer(target, topic, has_tool, reply=None):
    heading = ui_text(f'做完以后（Roundbench 话题：{topic}）', f'When you finish (Roundbench topic: {topic})',
                      f'작업을 마치면 (라운드벤치 주제: {topic})')
    if reply:
        return f'\n\n---\n## {heading}\n{muse_reply_note(reply)}\n'
    if has_tool:
        arg = 'topic=' + json.dumps(topic, ensure_ascii=False)
        way = ui_text(f'用 Roundbench 的 council_handoff 工具带回：mode="return"，{arg}，brief 里写新结论和待定问题，files 里列出改过的文件。',
                      f'Call council_handoff with mode="return", {arg}. Put new findings and open questions in brief and changed files in files.',
                      f'council_handoff에서 mode="return", {arg}를 사용하세요. brief에는 새 결론과 남은 질문을, files에는 수정한 파일을 적으세요.')
    else:
        name = _HO_NAMES.get(target, target)
        way = ui_text(f'把新结论、改过的文件和待定问题发给用户。请用户在 Roundbench 话题「{topic}」里点“带回”，选 {name} 并粘贴。',
                      f'Send the user your findings, changed files and open questions. Ask them to open “{topic}”, choose “Bring back”, select {name} and paste your summary.',
                      f'새 결론과 수정한 파일, 남은 질문을 사용자에게 보내세요. 사용자가 “{topic}” 주제에서 “가져오기”를 누르고 {name}을 선택해 붙여넣으면 됩니다.')
    return f'\n\n---\n## {heading}\n{way}\n'


def handoff_read_line(topic):
    call = 'council_topic(topic=' + json.dumps(topic, ensure_ascii=False) + ')'
    return ui_text(f'请先调用 {call} 阅读话题时间线，再开始处理简报。',
                   f'First call {call} to read the topic timeline, then start the brief.',
                   f'먼저 {call}을 호출해 주제 타임라인을 읽은 뒤 인계 작업을 시작하세요.')


def handoff_brief(brief, target, topic, info, md, has_tool, *, history_in_brief=False, reply=None):
    footer = handoff_footer(target, topic, has_tool, reply)
    if brief.rstrip().endswith(footer.rstrip()):
        brief = brief.rstrip().removesuffix(footer.rstrip())
    context = ''
    if has_tool or history_in_brief:
        has_history = info.get('turns') or any(isinstance(n, dict) and n.get('text') for n in info.get('notes') or [])
        if not has_history and ('turns' not in info or info.get('legacy_bytes')):
            _, has_history = _legacy_prompt_tail(md, info.get('legacy_bytes'))
        if has_history and has_tool:
            line = handoff_read_line(topic)
            if brief.split('\n', 1)[0] != line:
                brief = line + '\n\n' + brief
            context = 'read'
        elif has_history:
            context = 'selected'
    else:
        history = topic_preamble(info, target, None, md, handoff=True)[0].rstrip()
        if history:
            if not brief.rstrip().endswith(history):
                brief += '\n\n' + history
            context = 'attached'
    return brief + footer, context


def handoff_context_text(context):
    if context == 'read':
        return ui_text('已请对方先读话题。', 'The recipient is asked to read the topic first.',
                       '먼저 주제를 읽도록 안내했습니다.')
    if context == 'attached':
        return ui_text('已附上话题前情。', 'Topic history is attached.', '주제의 이전 대화를 첨부했습니다.')
    if context == 'selected':
        return ui_text('已使用交接卡选取的内容。', 'The brief uses the content selected in the card.',
                       '인계 카드에서 선택한 내용을 사용했습니다.')
    return ''


def claude_handoff_draft(brief, topic=None, title=None, source='user', *, create=False, before_effect=None):
    if not isinstance(brief, str) or not brief.strip():
        raise CouncilError(ui_text('请提供交接简报', 'Provide a handoff brief', '인계 내용을 입력하세요'))
    if any(v is not None and not isinstance(v, str) for v in (topic, title)):
        raise CouncilError(ui_text('话题或题名无效', 'Invalid topic or title', '주제 또는 제목이 올바르지 않습니다'))
    if create:
        name = next((v for v in (topic, title) if v and v.strip()), None)
        if not name:
            name = ui_text('交接', 'Handoff', '인계') + ' ' + uuid.uuid4().hex[:12]
        if before_effect:
            before_effect()
        name = ensure_topic(name, asker=flow_member(source))
    elif topic and topic.strip():
        name = topic
    else:
        return '', brief
    jp, md, _ = thread_paths(name)
    info = require_topic(jp) if create else read_topic(jp)
    if info is None:
        return '', brief
    name = info.get('name') or name
    draft, _ = handoff_brief(brief, 'claude', name, info, md, True)
    return name, draft


def _reserve_handoff_file(topic, target):
    """在交接文件夹里占一个新的简报文件名（建出空文件）。"""
    os.makedirs(HANDOFF_DIR, exist_ok=True)
    base = f'{dt.datetime.now():%Y%m%d-%H%M%S}-{target}-{slug(topic, 24).replace(";", "_")}'
    path, n = os.path.join(HANDOFF_DIR, base + '.md'), 2
    while True:
        try:
            open(path, 'x', encoding='utf-8').close()
        except FileExistsError:
            path, n = os.path.join(HANDOFF_DIR, f'{base}-{n}.md'), n + 1
            continue
        return path


def _write_handoff_file(path, text):
    try:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
    except OSError:
        os.remove(path)
        raise


def save_handoff_file(topic, target, text):
    path = _reserve_handoff_file(topic, target)
    _write_handoff_file(path, text)
    return path


def note_handoff(topic, target, path, folder, request_id=None, extra=None):
    """话题 json 里记一笔：什么时候、交给了谁、简报文件在哪。"""
    jp, _, _ = thread_paths(topic)
    with topic_meta_lock(jp):
        info = require_topic(jp)
        hs = info.get('handoffs') if isinstance(info.get('handoffs'), list) else []
        entry = {'at': now(), 'to': target, 'file': path, 'dir': folder or ''}
        if request_id:
            entry['request_id'] = request_id
        if extra:
            entry.update(extra)
        info['handoffs'] = (hs + [entry])[-50:]
        save_topic(jp, info)


def handoff_env():
    """交互式 Codex 用的环境：去掉宿主 Claude 会话的变量；不带嵌套深度，不然它里面的白宫工具会被当成嵌套调用拒绝。"""
    env = dict(os.environ)
    for k in list(env):
        if k.startswith(('CLAUDE_CODE_', 'CLAUDE_AGENT_SDK', 'CLAUDE_PREVIEW', 'AI_COUNCIL_DEPTH')) or k in ('CLAUDECODE', 'CLAUDE_PID'):
            env.pop(k, None)
    return env


def spawn_window(args, cwd, new_console):
    """起一个脱离当前进程的程序（测试里替换成记录）。new_console：给它一个新的控制台窗口。"""
    kw = {'cwd': cwd, 'env': handoff_env()}
    if new_console:
        kw['creationflags'] = 0x00000010   # CREATE_NEW_CONSOLE
    else:
        kw.update(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.Popen(args, **kw)


def handoff_launch_message(path):
    return ui_text(f'请读 Roundbench 交接简报：{path}。简述任务，等我指示。完成后按简报末尾指引带回进展。',
                   f'Read the Roundbench handoff brief at {path}. Summarize the task in two or three sentences and wait for instructions. Follow “When you finish” to return your progress.',
                   f'라운드벤치 인계문 {path}을 먼저 읽으세요. 두세 문장으로 작업을 요약한 뒤 지시를 기다리세요. 진행 내용을 가져올 때는 인계문 끝의 “작업을 마치면”을 따르세요.')


def launch_codex(path, folder, topic, wt=None):
    """新终端窗口（有 Windows Terminal 用 wt，没有就新控制台），在项目目录里交互式启动 Codex，第一句话让它先读简报。返回 'wt' 或 'console'。"""
    if not IS_WIN:
        raise CouncilError('目前只能在 Windows 上替你打开 Codex 终端。请复制简报，自己在终端里启动 Codex。')
    if ';' in path or ';' in folder:
        raise CouncilError('路径里有分号（;），终端打不开。请换一个不带分号的项目目录。')
    cmd = find_codex() + ['-C', folder, handoff_launch_message(path)]
    wt = wt if wt is not None else program('wt')
    if wt:
        title = re.sub(r'[;"\r\n]', ' ', ui_text('Roundbench 交接', 'Roundbench handoff', '라운드벤치 인계') + ' · ' + topic)[:60]
        spawn_window([wt, '-d', folder, '--title', title] + cmd, folder, False)
        return 'wt'
    spawn_window(cmd, folder, True)
    return 'console'


def ag_app_exe(component=None):
    """Antigravity 桌面应用的主程序（language_server.exe 往上三层）。找不到是 ''。"""
    try:
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(component or ag_exe()))), 'Antigravity.exe')
    except CouncilError:
        return ''
    return p if os.path.isfile(p) else ''


def focus_antigravity():
    """把 Antigravity 窗口提到前面：它是单实例应用，再启动一次主程序就是切回已有的窗口。尽力而为，失败不影响交接。"""
    exe = ag_app_exe()
    if not exe:
        return False
    try:
        spawn_window([exe], os.path.dirname(exe), False)
        return True
    except OSError:
        return False


def copy_file_to_clipboard(path):
    """把一个 UTF-8 文本文件的内容放进剪贴板（Windows）。路径走环境变量，不拼进命令。"""
    if not IS_WIN:
        return False
    env = dict(os.environ, COUNCIL_CLIP_FILE=path)
    try:
        r = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-Command',
                            "$t = [System.IO.File]::ReadAllText($env:COUNCIL_CLIP_FILE, [System.Text.Encoding]::UTF8); "
                            "foreach ($i in 1..6) { try { Set-Clipboard -Value $t -ErrorAction Stop; exit 0 } catch { Start-Sleep -Milliseconds 250 } }; exit 1"],   # 剪贴板偶尔被别的程序占着，重试几次
                           capture_output=True, env=env, timeout=30, creationflags=NO_WINDOW)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class _DeliveryUnconfirmed(CouncilError):
    pass


def _handoff_failure(exc):
    details = dict(getattr(exc, 'details', {}))
    if isinstance(exc, _DeliveryUnconfirmed):
        return 503, 'unconfirmed', dict(details, ok=False, error=str(exc), state='unconfirmed', code='unconfirmed')
    return 400, 'error', dict(details, ok=False, error=str(exc), state='unsent')


def launch_antigravity(path, folder, topic, *, cancelled=None):
    """已打开时沿用切回原窗口的行为；按需启动时不再二次激活。"""
    cfg = load_cfg()
    try:
        hub, started = ensure_ag_ready(cfg, cancelled=cancelled)
    except CouncilError:
        _ag_check_cancel(cancelled)
        if cfg.get('antigravity', {}).get('auto_start', True) is True:
            raise
        copied = copy_file_to_clipboard(path)
        focus_antigravity()
        return ('clipboard' if copied else 'opened'), ''
    _ag_check_cancel(cancelled)
    context, quota = choice_context({'prompt': topic or '', 'files': [path], 'project_dir': folder}, cfg)
    choice = _model_choice('antigravity', context, cfg, quota, rows=hub.get('_ag_models'))
    model = ag_model_id(choice['model'], choice['effort'])
    title = ui_text('Roundbench 交接', 'Roundbench handoff', '라운드벤치 인계') + '·' + slug(topic, 20)
    where = ui_text('项目目录：', 'Project folder: ', '프로젝트 폴더: ') + folder + '\n\n' if folder else ''
    body = where + handoff_launch_message(path)
    args = ['new-conversation', f'--model={model}', f'--title={title}', body]
    if windows_cmd_units([hub.get('_ag_component') or ag_exe(), 'agentapi', *args]) > AG_CMDLINE_LIMIT:
        raise CouncilError(ui_text('交接路径太长', 'The handoff path is too long', '인계 경로가 너무 깁니다'))
    _ag_check_cancel(cancelled)
    proj = ag_project_id(hub, root=folder, cancelled=cancelled)
    _ag_check_cancel(cancelled)
    try:
        code, j, hub = ag_cli(args, extra_env={'ANTIGRAVITY_PROJECT_ID': proj} if proj else None,
                              cancelled=cancelled, expected_hub=hub)
        conv = ((j.get('response') or {}).get('newConversation') or {}).get('conversationId')
        if not conv:
            error = ag_error(j)
            if _ag_rejected(j) or _ag_model_fetch_failed(j):
                raise AgNotStarted(error)
            raise _DeliveryUnconfirmed(error)
    except (AgNotStarted, _AgCancelled, _DeliveryUnconfirmed):
        raise
    except Exception as exc:
        raise _DeliveryUnconfirmed(str(exc)) from exc
    if not started:
        try:
            focus_antigravity()
        except Exception as exc:
            _publish_failed(path, exc)
    return 'sent', conv


def handoff_to(target, brief, project_dir=None, topic=None, title=None, source='user', request_id=None, before_effect=None,
               *, history_in_brief=False, cancelled=None):
    """交给 Codex / Antigravity 接着做：简报存成文件并绑定话题，再打开对方。返回 dict：
    target、topic、file、launched（真的打开了对方）、how（wt / console / sent / clipboard / opened / preview）、conv、note。"""
    guard()
    target = norm_engine(target) or 'claude'
    if target not in ('codex', 'antigravity', 'muse'):
        raise CouncilError(ui_text('target 只能是 codex、antigravity 或 muse（claude 走“在 Claude 继续”）。',
                               'target must be codex, antigravity or muse (use "Continue in Claude" for claude).',
                               'target은 codex, antigravity 또는 muse만 가능합니다 (claude는 "Claude에서 계속"을 사용).'))
    if not isinstance(brief, str) or not brief.strip():
        raise CouncilError(ui_text('请提供交接简报。', 'Provide a handoff brief.', '인계 브리핑을 입력하세요.'))
    brief = brief.strip()
    if len(brief) > HANDOFF_BRIEF_MAX:
        raise CouncilError(ui_text(f'简报太长了（上限 {HANDOFF_BRIEF_MAX} 字）。', f'The brief is too long (limit {HANDOFF_BRIEF_MAX} characters).',
                               f'브리핑이 너무 깁니다 (최대 {HANDOFF_BRIEF_MAX}자).'))
    folder = None
    if project_dir not in (None, ''):
        if not isinstance(project_dir, str) or not os.path.isabs(project_dir) or not os.path.isdir(project_dir):
            raise CouncilError(ui_text('项目目录无效：请填已经存在的绝对路径。', 'Invalid project directory: use an existing absolute path.',
                                   '프로젝트 디렉터리가 잘못되었습니다. 이미 존재하는 절대 경로를 입력하세요.'))
        folder = os.path.normpath(project_dir)
    codex_dir = folder or os.path.expanduser('~')
    if target == 'codex' and (';' in codex_dir or ';' in HANDOFF_DIR):
        raise CouncilError(ui_text('路径里有分号（;），终端打不开。请换一个不带分号的目录。',
                                   'Use a directory without a semicolon for this terminal.',
                                   '터미널에서 사용할 디렉터리 경로에는 세미콜론을 넣을 수 없습니다.'))
    sender = flow_member(source)
    if target == 'muse':
        return _handoff_muse(brief, topic, title, sender, request_id, before_effect)
    if target == 'antigravity' and not (str(topic or '').strip() or str(title or '').strip()):
        title = ui_text('交接', 'Handoff', '인계') + ' ' + uuid.uuid4().hex[:12]
    name = ensure_topic(topic, title or brief, asker=sender, fresh=not str(topic or '').strip())
    has_tool = codex_has_council() if target == 'codex' else ag_has_council()
    jp, md, _ = thread_paths(name)
    text, context = handoff_brief(brief, target, name, require_topic(jp), md, has_tool, history_in_brief=history_in_brief)
    path = save_handoff_file(name, target, text)
    r = {'target': target, 'topic': name, 'file': path, 'launched': False, 'how': '', 'conv': '', 'mcp': has_tool, 'context': context,
         'state': 'draft'}
    if is_preview():
        r['how'] = 'preview'
        return r
    try:
        _ag_check_cancel(cancelled)
        if before_effect:
            before_effect()
        if target == 'codex':
            r['how'] = launch_codex(path, codex_dir, name)
        else:
            r['how'], r['conv'] = launch_antigravity(path, folder, name, cancelled=cancelled)
    except _AgCancelled:
        raise
    except Exception as exc:
        msg = ui_text('交接结果待核对，已保存草稿', 'Check delivery. Draft saved', '인계 여부를 확인하세요. 초안을 저장했습니다') if isinstance(
            exc, _DeliveryUnconfirmed) else ui_text('交接启动失败，已保存草稿', 'Handoff failed to start. Draft saved',
                                                  '인계를 시작할 수 없어 초안을 저장했습니다')
        error = exc if isinstance(exc, CouncilError) else CouncilError(str(exc))
        error.details = dict(getattr(exc, 'details', {}), draft_path=path)
        error.args = (f'{msg} · {path}\n{exc}',)
        if error is exc:
            raise
        raise error from exc
    r['launched'] = r['how'] in ('wt', 'console', 'sent')
    if r['launched']:
        r['state'] = 'delivered'
        try:
            note_handoff(name, target, path, folder, request_id=request_id)
        except Exception as exc:
            _publish_failed(path, exc)
        try:
            topic_flow(name, 'handoff', sender, target, request_id=request_id)
        except Exception as exc:
            _publish_failed(path, exc)
    return r


def handoff_result_text(r):
    n = _HO_NAMES.get(r['target'], r['target'])
    how = r['how']
    if r['target'] == 'muse':
        return muse_result_text(r)
    messages = {
        'wt': (f'已在新终端窗口里启动 {n}，它会先读简报。', f'Started {n} in a new terminal to read the brief.', f'새 터미널에서 {n}을 시작해 인계문을 읽도록 했습니다.'),
        'console': (f'已在新的控制台窗口里启动 {n}，它会先读简报。', f'Started {n} in a new console to read the brief.', f'새 콘솔에서 {n}을 시작해 인계문을 읽도록 했습니다.'),
        'sent': (f'已在 {n} 里新建对话并发出简报。', f'Sent the brief to a new {n} conversation.', f'{n}의 새 대화에 인계문을 보냈습니다.'),
        'clipboard': (f'简报已复制。请在 {n} 的新对话里粘贴。', f'Brief copied. Paste it into a new {n} conversation.', f'인계문을 복사했습니다. {n}의 새 대화에 붙여 넣으세요.'),
        'opened': (f'已尝试打开 {n}。请从下面的文件里复制简报。', f'Tried to open {n}. Copy the brief from the file below.', f'{n} 열기를 시도했습니다. 아래 파일에서 인계문을 복사하세요.'),
        'preview': ('预览简报已存成文件。', 'Preview brief saved to file.', '미리보기 인계문을 파일로 저장했습니다.')}
    tool = (ui_text('做完可用 Roundbench 的 council_handoff 带回。', 'Return progress with council_handoff in Roundbench.',
                    '마친 뒤 라운드벤치의 council_handoff로 진행 내용을 가져오세요.') if r.get('mcp') else
            ui_text('做完把总结粘贴到 Roundbench 话题的“带回”。', 'Paste the summary into Bring back in the Roundbench topic.',
                    '마친 뒤 라운드벤치 주제의 가져오기에 요약을 붙여 넣으세요.'))
    return '\n'.join(filter(None, [ui_text(*messages[how]), handoff_context_text(r.get('context')),
                                   ui_text('话题：', 'Topic: ', '주제: ') + r['topic'],
                                   ui_text('简报文件：', 'Brief file: ', '인계 파일: ') + r['file'], tool]))


# ---------------------------------------------------------------- v4.11 Muse（Meta 的桌面应用）
# Muse 没有命令行也没有本机接口，不能被调用。半自动交接：简报复制给用户，Muse 被打开；用户在 Muse 里粘贴发送，
# Muse 把回答写进约定的回答文件，serve 进程发现后按「带回」写回原话题。交给 Muse 的内容会发到 Meta。
MUSE_END = '【完】'
MUSE_PACKAGES_KEY = r'Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages'
MUSE_INLINE_MAX = 30000          # 超过就让 Muse 先读简报文件
MUSE_REPLY_MAX = 200000          # 回答文件字数上限
MUSE_QUIET_SECONDS = 180         # 没有「【完】」时，文件这么久没变化才算写完（话题里带「可能不完整」的提示，文件再变会补成同一条）
MUSE_FAIL_QUIET_SECONDS = 30     # 编码认不出的文件，这么久没变化才下结论
MUSE_WAIT_DAYS = 14
MUSE_GUEST_SECONDS = 3600        # 交出超过这么久还没带回：状态是 late（不再消失，一直列到收回或到期）
MUSE_WATCH_SECONDS = 6 * 3600    # 带回之后继续看这么久：文件又变了，就把话题里的同一条改成新内容
MUSE_SERVICE_SECONDS = 24 * 3600 # 等待中的交接让面板服务不因闲置退出的最长时间
MUSE_RETURNS_MAX = 30
MUSE_LEDGER_MAX = 200            # 登记表里最多留这么多条带回记录（等待中的从不删）
_MUSE_CACHE = [None, 0.0]
_MUSE_STABLE = {}                # 旧版的内存计时；现在计时写在登记表里（重启不丢），只为兼容老测试保留


def muse_aumid():
    """装了 Muse 就返回它的 AppUserModelId（Facebook.Muse_<发布者标识>!App），否则 ''。读注册表，缓存 30 秒。"""
    if not IS_WIN:
        return ''
    if _MUSE_CACHE[0] is not None and time.monotonic() - _MUSE_CACHE[1] < 30:
        return _MUSE_CACHE[0]
    found = ''
    try:
        import winreg
        names, i = [], 0
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, MUSE_PACKAGES_KEY) as key:
            while True:
                try:
                    names.append(winreg.EnumKey(key, i))
                except OSError:
                    break
                i += 1
        def version(name):
            return tuple(int(p) if p.isdigit() else 0 for p in name.split('_')[1].split('.'))
        # 资源包的发布者位置写着 ~，只认主包
        mains = [n for n in names if n.startswith('Facebook.Muse_') and n.count('_') >= 4 and n.rsplit('_', 1)[-1] not in ('', '~')]
        if mains:
            best = max(mains, key=version)
            found = f"Facebook.Muse_{best.rsplit('_', 1)[-1]}!App"
    except (OSError, ImportError, IndexError):
        found = ''
    _MUSE_CACHE[:] = [found, time.monotonic()]
    return found


def launch_muse():
    """打开 Muse 桌面版。只是打开，不操作它的界面。"""
    aumid = muse_aumid()
    if not aumid:
        raise CouncilError(ui_text('没有找到 Muse。请先安装 Muse 桌面版。', 'Muse was not found. Install the Muse desktop app first.',
                                   'Muse를 찾을 수 없습니다. 먼저 Muse 데스크톱 앱을 설치하세요.'))
    spawn_window([windows_program('explorer.exe'), 'shell:AppsFolder\\' + aumid], os.path.expanduser('~'), False)


def copy_to_clipboard(text):
    """把文字放进 Windows 剪贴板，返回是否成功。剪贴板被别的程序占着就重试一会儿。
    由后台来写：Muse 一打开就抢走焦点，这时浏览器不让面板写剪贴板。"""
    if not IS_WIN:
        return False
    import ctypes as c
    import ctypes.wintypes as w
    user, kernel = c.WinDLL('user32', use_last_error=True), c.WinDLL('kernel32', use_last_error=True)
    user.OpenClipboard.argtypes, user.SetClipboardData.argtypes = (w.HWND,), (w.UINT, w.HANDLE)
    user.SetClipboardData.restype = kernel.GlobalAlloc.restype = kernel.GlobalLock.restype = c.c_void_p
    kernel.GlobalAlloc.argtypes = (w.UINT, c.c_size_t)
    kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = kernel.GlobalFree.argtypes = (c.c_void_p,)
    data = text.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-16-le', 'surrogatepass') + b'\0\0'
    for _ in range(20):
        if user.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return False
    try:
        block = kernel.GlobalAlloc(0x0002, len(data))   # GMEM_MOVEABLE
        if not block:
            return False
        c.memmove(kernel.GlobalLock(block), data, len(data))
        kernel.GlobalUnlock(block)
        if user.EmptyClipboard() and user.SetClipboardData(13, block):   # CF_UNICODETEXT；成功后内存归系统
            return True
        kernel.GlobalFree(block)
        return False
    finally:
        user.CloseClipboard()


def muse_reply_path(brief_path):
    return (brief_path[:-3] if brief_path.endswith('.md') else brief_path) + '.回答.md'


def muse_copy_text(text, path, reply, topic):
    """要复制给用户的全文；太长就改成让 Muse 先读简报文件。"""
    if len(text) <= MUSE_INLINE_MAX:
        return text
    return (ui_text(f'请先阅读 Roundbench 交接简报：{path}，按里面的要求处理。', f'Read the Roundbench handoff brief at {path} first and follow it.',
                    f'먼저 라운드벤치 인계문 {path}을 읽고 그 지시를 따르세요.') + '\n\n' + muse_reply_note(reply))


def _handoff_muse(brief, topic, title, sender, request_id, before_effect):
    name = ensure_topic(topic, title or brief, asker=sender, fresh=not str(topic or '').strip())
    jp, md, _ = thread_paths(name)
    path = _reserve_handoff_file(name, 'muse')
    reply = muse_reply_path(path)
    try:
        text, context = handoff_brief(brief, 'muse', name, require_topic(jp), md, False, reply=reply)
        _write_handoff_file(path, text)
    except Exception:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    r = {'target': 'muse', 'topic': name, 'file': path, 'reply_file': reply, 'launched': False, 'opened': False, 'copied': False, 'how': 'muse',
         'conv': '', 'mcp': False, 'context': context, 'state': 'draft', 'text': muse_copy_text(text, path, reply, name)}
    if is_preview():
        return r
    if before_effect:
        before_effect()
    try:
        r['copied'] = copy_to_clipboard(r['text'])   # 要在打开 Muse 之前
    except Exception:
        pass
    try:
        launch_muse()
        r['opened'] = True
    except Exception as exc:   # 没能打开不影响交接：文字照样可以复制
        r['open_error'] = str(exc)
    r.update(launched=True, state='delivered')
    handoff_id = uuid.uuid4().hex[:12]
    flow_id = ''
    noted = False
    try:
        note_handoff(name, 'muse', path, '', request_id=request_id, extra={'id': handoff_id, 'reply_file': reply, 'from': sender})
        noted = True
    except Exception as exc:
        _publish_failed(path, exc)
    try:
        flow_id = topic_flow(name, 'handoff', sender, 'muse', request_id=request_id) or ''
    except Exception as exc:
        _publish_failed(path, exc)
    if not muse_aumid():   # 没装 Muse：它写不了回答文件，不登记成「在干活」，回答要用户手动带回
        r['reply_watch'] = False
        return r
    try:
        info = read_topic(jp) or {}
        item = {'id': handoff_id, 'topic': name, 'brief_file': path, 'reply_file': reply, 'at': now(), 'ts': _muse_now(), 'flow_id': flow_id,
                'from': sender, 'topic_created': info.get('created'), 'key': os.path.splitext(os.path.basename(jp))[0], 'noted': noted}
        for attempt in range(3):
            try:
                muse_register(item)
                break
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(0.3)
    except Exception as exc:
        _publish_failed(path, exc)
        r['reply_watch'] = False
    return r


def muse_result_text(r):
    head = (ui_text('已复制并打开 Muse。在 Muse 里粘贴、发送就行，内容如下。', 'Copied, and opened Muse. Paste and send it there. The text is below.',
                    '복사하고 Muse를 열었습니다. Muse에 붙여 넣고 보내면 됩니다. 내용은 아래와 같습니다.') if r.get('opened') and r.get('copied') else
            ui_text('已打开 Muse。请把下面的文字粘贴到 Muse 里发送。', 'Opened Muse. Paste the text below into Muse and send it.',
                    'Muse를 열었습니다. 아래 글을 Muse에 붙여 넣고 보내세요.') if r.get('opened') else
            ui_text('没能打开 Muse。请自己打开它，再粘贴下面的文字。', 'Could not open Muse. Open it yourself and paste the text below.',
                    'Muse를 열지 못했습니다. 직접 열고 아래 글을 붙여 넣으세요.'))
    return '\n'.join([head, ui_text('话题：', 'Topic: ', '주제: ') + r['topic'],
                      ui_text('回答文件：', 'Reply file: ', '답변 파일: ') + r['reply_file'],
                      ui_text('内容会发到 Meta。', 'The text is sent to Meta.', '내용은 Meta로 전송됩니다.'),
                      *([ui_text(f'回答不会自动带回，要自己带回：Muse 写好后，请在话题「{r["topic"]}」里点“带回”，选 Muse 并粘贴。',
                                 f'The reply will not be brought back automatically. When Muse is done, open “{r["topic"]}”, choose Bring back, select Muse and paste it.',
                                 f'답변이 자동으로 돌아오지 않습니다. Muse가 끝나면 「{r["topic"]}」 주제에서 가져오기를 눌러 Muse를 선택하고 붙여 넣으세요.')]
                        if r.get('reply_watch') is False else []), '', r['text']])


def _muse_now():
    """交接的所有计时（登记、安静、期限、迟到）都读这里；测试可以换成假时钟。"""
    return time.time()


def _muse_registry():
    return os.path.join(HANDOFF_DIR, 'muse待收回.json')


# 一份交接的状态（登记表里的一项）：
#   等待 out（回答文件还没出现）→ writing（出现了、没写完）→ 带回 returned（话题里有了完整的一条）
#   或 failed（话题里留了一条说明，带文件路径）；等不到的：late（超过 60 分钟，仍然等）→ 14 天后 failed（expired）。
#   话题被删、换成同名新话题、用户已手动带回：不用再等，直接去掉（没有带回记录）。
#   returned / failed 之后再看 MUSE_WATCH_SECONDS：文件又变了，就把话题里的同一条改成新内容（不新增）。
#   登记表里 status 为空＝还在等；status 为 returned / failed 的留作带回记录（muse_returns），14 天后清掉。
#   项里的 obs＝[大小, 修改时间, 首次看到这个样子的时间]：判断「安静了多久」，写在文件里，换进程、重启都不丢。
def _muse_path_ok(path):
    return (isinstance(path, str) and path.endswith('.回答.md')
            and os.path.normcase(os.path.dirname(os.path.abspath(path))) == os.path.normcase(os.path.abspath(HANDOFF_DIR)))


def _muse_valid(i):
    return isinstance(i, dict) and isinstance(i.get('id'), str) and isinstance(i.get('topic'), str) and isinstance(i.get('reply_file'), str)


def _muse_rebuild():
    """登记表坏了：从各话题 json 里的 handoffs（交给 muse 的那几条）和 notes（带回的）重建。只取 14 天内的。"""
    items, at = [], _muse_now()
    try:
        names = [n for n in os.listdir(TOPIC_DIR) if n.endswith('.json')]
    except OSError:
        return items
    for n in names:
        info = read_topic(os.path.join(TOPIC_DIR, n))
        if not info or not isinstance(info.get('name'), str):
            continue
        notes = {x.get('request_id'): x for x in info.get('notes') or [] if isinstance(x, dict) and isinstance(x.get('request_id'), str)}
        for h in info.get('handoffs') or []:
            if not (isinstance(h, dict) and h.get('to') == 'muse' and isinstance(h.get('id'), str) and isinstance(h.get('reply_file'), str)):
                continue
            ts = _ts(h.get('at'))
            if ts is None or at - ts > MUSE_WAIT_DAYS * 86400:
                continue
            item = {'id': h['id'], 'topic': info['name'], 'brief_file': h.get('file') or '', 'reply_file': h['reply_file'], 'at': h.get('at'),
                    'ts': ts, 'flow_id': '', 'from': h.get('from') or '', 'topic_created': info.get('created'), 'key': n[:-5]}
            done = notes.get('muse-' + h['id'])
            if done:
                item['status'] = 'returned'
                item['res'] = {'at': _ts(done.get('at')) or ts, 'sha': _muse_sha(done.get('text')), 'final': True}
            elif ('muse-fail-' + h['id']) in notes:
                continue   # 失败的说明已在话题里，不必再等
            items.append(item)
    return items


def _muse_sha(text):
    return hashlib.sha256(_return_text(str(text or '')).strip().encode('utf-8')).hexdigest()[:16]


def _muse_load(*, repair=False, tries=6):
    """读登记表（list）。读不出来（被占用、损坏）抛 CouncilError，绝不返回空表去覆盖它。
    repair=True（调用方要持有登记锁）：损坏的先存一份 .坏-时间 再从话题重建；缺字段的项存档后去掉。"""
    path = _muse_registry()
    for attempt in range(tries):
        try:
            with open(path, 'rb') as f:
                raw = f.read()
            break
        except FileNotFoundError:
            return []
        except OSError as exc:
            if attempt + 1 == tries:
                raise CouncilError(ui_text('Muse 登记文件暂时读不出来，这次没有改它：', 'The Muse registry cannot be read right now, so nothing was changed: ',
                                           'Muse 등록 파일을 지금 읽을 수 없어 변경하지 않았습니다: ') + path) from exc
            time.sleep(0.15)
    try:
        data = json.loads(raw.decode('utf-8-sig'))
        items = data.get('items') if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise ValueError('items')
    except (ValueError, UnicodeDecodeError) as exc:
        if not repair:
            raise CouncilError(ui_text('Muse 登记文件损坏：', 'The Muse registry is damaged: ', 'Muse 등록 파일이 손상되었습니다: ') + path) from exc
        _muse_archive(path)
        rebuilt = _muse_rebuild()
        _muse_save(rebuilt)
        return rebuilt
    good = [i for i in items if _muse_valid(i)]
    if repair and len(good) != len(items):
        _muse_archive(path)   # 有缺字段的项：留一份原样的，再去掉它们
        _muse_save(good)
    return good


def _muse_archive(path):
    """复制（不是改名）：先留住原样，登记表随后由新内容原子替换。"""
    base = path + dt.datetime.now().strftime('.坏-%Y%m%d-%H%M%S')
    dest = base
    while os.path.lexists(dest):
        dest = base + '-' + uuid.uuid4().hex[:8]
    try:
        shutil.copy2(path, dest)
    except OSError as exc:
        raise CouncilError(ui_text('Muse 登记文件损坏，存档失败：', 'The Muse registry is damaged and could not be archived: ',
                                   'Muse 등록 파일이 손상되었고 보관하지 못했습니다: ') + path) from exc
    return dest


_MUSE_LAST = [None]   # 最近一次读到的登记表：一时读不到（被占用）时，小窗和面板沿用它


def _muse_items(strict=False):
    """登记表里的全部项（等待中的和带回记录）。strict=True 读不出来就抛错；否则沿用上一次读到的。"""
    try:
        items = _muse_load(tries=6 if strict else 1)
    except CouncilError:
        if strict:
            raise
        return list(_MUSE_LAST[0] or [])
    _MUSE_LAST[0] = items
    return items


def _muse_save(items):
    if items:
        save_json(_muse_registry(), {'v': 2, 'items': items})
    else:
        try:
            os.remove(_muse_registry())
        except OSError:
            pass


def muse_register(item):
    os.makedirs(HANDOFF_DIR, exist_ok=True)
    with file_lock(_muse_registry() + '.lock'):
        items = _muse_load(repair=True)   # 读不出来就抛错：这一份没登记成，别的绝不受影响
        items = [i for i in items if i['id'] != item['id']]
        for gone in [i for i in items if i.get('status')][:max(0, len(items) + 1 - MUSE_LEDGER_MAX)]:
            items.remove(gone)   # 只清最旧的带回记录
        _muse_save(items + [item])
    _muse_guests_changed()


def _muse_waiting(items):
    return [i for i in items if not i.get('status')]


def muse_guests(at=None):
    """正在替我们干活的外来成员（目前只有 Muse）：登记着还没带回的交接。
    out＝只知道文字复制了、应用打开了；writing＝回答文件已经出现、还没写完；late＝交出超过 60 分钟还没带回（一直列到收回、14 天到期）。"""
    at = _muse_now() if at is None else at
    out = []
    for item in _muse_waiting(_muse_items()):
        since = item.get('ts')
        if type(since) not in (int, float) or not _muse_valid(item):
            continue
        since = min(since, at)   # 时钟往回拨过：当作刚交出，不让它消失
        if at - since > MUSE_WAIT_DAYS * 86400:
            continue
        seen, state = since, 'out'
        if _muse_path_ok(item['reply_file']):
            try:
                st = os.stat(item['reply_file'])
                if stat.S_ISREG(st.st_mode) and st.st_size > 0:
                    state, seen = 'writing', min(max(since, st.st_mtime), at)
            except OSError:
                pass
        if at - since > MUSE_GUEST_SECONDS and not (state == 'writing' and at - seen <= 60):
            state = 'late'
        guest = {'id': 'muse', 'state': state, 'topic': item['topic'], 'job': 'topic-' + thread_key(item['topic']),
                 'since': int(since), 'seen': int(seen), 'handoff': item['id']}
        if isinstance(item.get('from'), str) and item['from']:
            guest['from'] = item['from']   # 交出方（成员编号或 user）：小屋里让它做交接、等待的动作
        out.append(guest)
    return out


def muse_returns(at=None):
    """带回记录（面板数据的 returns）：最近 30 条、14 天内；话题已删的不列。失败的带 fail 和 path；未读的带 u。"""
    at = _muse_now() if at is None else at
    seen = read_seen()
    since = seen.get('since')
    out = []
    for item in _muse_items():
        res = item.get('res')
        if not item.get('status') or not isinstance(res, dict) or not _muse_valid(item) or type(res.get('at')) not in (int, float):
            continue
        t = res['at']
        if at - t > MUSE_WAIT_DAYS * 86400:
            continue
        key = item.get('key')
        if not isinstance(key, str) or not key:
            try:
                key = thread_key(item['topic'])
            except CouncilError:
                continue
        if not os.path.exists(os.path.join(TOPIC_DIR, key + '.json')):
            continue
        entry = {'id': 'ret-' + item['id'], 'from': 'muse', 'topic': item['topic'], 'key': key, 't': int(t),
                 'to': item.get('from') if isinstance(item.get('from'), str) and item.get('from') else 'user'}
        if res.get('fail'):
            entry.update(fail=res['fail'], path=item['reply_file'])
        if since and t >= since and entry['id'] not in (seen.get('ids') or {}):
            entry['u'] = 1
        out.append(entry)
    out.sort(key=lambda e: (-e['t'], e['id']))
    return out[:MUSE_RETURNS_MAX]


def muse_service_needed(at=None):
    """面板服务闲置退出前问一句：还有没带回、没过一天的交接就别退（过了一天的，下一次任何 Roundbench 调用会顺手收）。"""
    at = _muse_now() if at is None else at
    return any(type(i.get('ts')) in (int, float) and at - i['ts'] <= MUSE_SERVICE_SECONDS for i in _muse_waiting(_muse_items()))


def _muse_guests_changed():
    """交出或收回后马上补发一次面板数据（小窗、面板读的都是它），不等下个周期。"""
    if is_preview():
        return
    try:
        write_panel()
    except Exception as exc:
        _publish_failed(PANEL_DATA, exc)


def muse_sync_panel():
    """登记里有交接、面板数据里却没有 guests / returns（旧版进程把文件覆盖成了旧格式）：重写一次。返回是否写了。"""
    if is_preview() or not os.path.exists(_muse_registry()) or not _muse_items():
        return False
    try:
        with open(PANEL_DATA, encoding='utf-8') as f:
            text = f.read()
    except OSError:
        return False
    if '"guests"' in text and '"returns"' in text:
        return False
    try:
        return bool(write_panel())
    except Exception as exc:
        return _publish_failed(PANEL_DATA, exc)


_MUSE_OPP = [0.0]


def collect_muse_opportunistic():
    """任何 Roundbench 调用（提问、查状态、看话题、列表）开头顺手收一次，面板服务没开也照样带回。
    没有登记表就什么也不读；3 秒内只做一次。"""
    if is_preview() or not os.path.exists(_muse_registry()):
        return 0
    at = time.monotonic()
    if 0 <= at - _MUSE_OPP[0] < 3:
        return 0
    _MUSE_OPP[0] = at
    done = 0
    try:
        done = collect_muse_replies()
    except Exception as exc:
        _publish_failed(_muse_registry(), exc)
    try:
        muse_sync_panel()
    except Exception as exc:
        _publish_failed(PANEL_DATA, exc)
    return done


_MUSE_MARKS = (MUSE_END, '[完]', '［完］')
_MUSE_DECOR = '"\'“”‘’「」『』*_`~ \t。.!！-—>•·'


def _muse_split_marker(text):
    """(正文, 是否写了结束标记)。标记在最后一个非空行：两边的引号、星号、句号都不算；后面多一行 ``` 也认。"""
    lines = _return_text(text).rstrip().split('\n')
    fenced = False
    while lines and (not lines[-1].strip() or set(lines[-1].strip()) == {'`'} and len(lines[-1].strip()) >= 3):
        fenced = fenced or bool(lines[-1].strip())
        lines.pop()
    if not lines or lines[-1].strip(_MUSE_DECOR).replace(' ', '') not in _MUSE_MARKS:
        return text, False
    lines.pop()
    if fenced:
        while lines and not lines[-1].strip():
            lines.pop()
        if lines and set(lines[-1].strip()) == {'`'} and len(lines[-1].strip()) >= 3:
            lines.pop()
    return '\n'.join(lines).rstrip(), True


def _muse_korean_default():
    try:
        import ctypes
        return ctypes.windll.kernel32.GetACP() == 949
    except Exception:
        return False


def _muse_decode(raw):
    """(文本, 末尾被截断) 或 (None, False)。认：带 BOM 的 UTF-8/16/32；没有 BOM 的 UTF-8；没有 BOM 的 UTF-16（空字节多）；GBK；CP949。
    不完整的末尾字节不当成错：写到一半的文件不会被误读成别的编码。"""
    import codecs

    def run(encoding):
        d = codecs.getincrementaldecoder(encoding)('strict')
        text = d.decode(raw, final=False)
        return text, bool(d.getstate()[0])

    try:
        if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
            return run('utf-32')
        if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            return run('utf-16')
        if raw and raw.count(0) * 5 >= len(raw):
            return run('utf-16-le' if raw[1::2].count(0) >= raw[0::2].count(0) else 'utf-16-be')
    except UnicodeDecodeError:
        return None, False
    try:
        return run('utf-8-sig')
    except UnicodeDecodeError:
        pass
    results = {}
    for encoding in ('gb18030', 'cp949'):
        try:
            results[encoding] = run(encoding)
        except UnicodeDecodeError:
            pass
    if not results:
        return None, False
    zh, ko = results.get('gb18030'), results.get('cp949')
    if zh and ko:
        # 两种都读得通：韩文字节按 GBK 读成一堆生僻汉字，中文字节按 CP949 读成零散的韩文和汉字夹杂。
        # 文字够长就看韩文占多少；太短认不准，就按本机系统编码（PowerShell 的 > 和 Set-Content 写的正是它）。
        letters = [ch for ch in ko[0].replace(MUSE_END, '') if ch.isalpha() and not ch.isascii()]
        hangul = sum('가' <= ch <= '힣' for ch in letters)
        korean = hangul * 100 >= len(letters) * 90 if len(letters) >= 8 else _muse_korean_default()
        pick = ko if korean else zh
    else:
        pick = zh or ko
    return (None, False) if '\x00' in pick[0] else pick


def _muse_reason(code, path):
    here = ui_text('回答文件：', 'Reply file: ', '답변 파일: ') + path
    reason = {
        'link': ui_text('回答文件是链接或特殊文件，没有读取', 'The reply file is a link or special file and was not read', '답변 파일이 링크 또는 특수 파일이라 읽지 않았습니다'),
        'size': ui_text(f'回答文件超过 {MUSE_REPLY_MAX} 字，没有读取', f'The reply file is over {MUSE_REPLY_MAX} characters and was not read',
                        f'답변 파일이 {MUSE_REPLY_MAX}자를 넘어 읽지 않았습니다'),
        'encoding': ui_text('回答文件的编码认不出来（能认 UTF-8、UTF-16、GBK、CP949）', 'The reply file encoding was not recognised (UTF-8, UTF-16, GBK and CP949 are supported)',
                            '답변 파일의 인코딩을 알 수 없습니다 (UTF-8, UTF-16, GBK, CP949 지원)'),
        'empty': ui_text(f'回答文件里只有结束标记“{MUSE_END}”，没有内容', f'The reply file has only the end marker “{MUSE_END}” and no content',
                         f'답변 파일에 종료 표시 “{MUSE_END}”만 있고 내용이 없습니다'),
        'expired': ui_text(f'等了 {MUSE_WAIT_DAYS} 天，Muse 还没有写出回答', f'Waited {MUSE_WAIT_DAYS} days and Muse has not written a reply',
                           f'{MUSE_WAIT_DAYS}일을 기다렸지만 Muse가 답변을 쓰지 않았습니다'),
    }[code]
    return reason + '\n' + here


def _muse_look(item, at):
    """看一眼登记的那个回答文件（只读这个确切的文件）。返回：
    ('wait', None, sig) 还没有可收的；('ok', (正文, 是否有结束标记), sig)；('fail', 原因代码, sig)。
    顺手把「这个样子首次看到的时间」记在 item['obs'] 里，用来判断安静了多久。"""
    path = item.get('reply_file')
    if not _muse_path_ok(path):
        return 'fail', 'link', None
    try:
        st = os.lstat(path)
    except OSError:
        return 'wait', None, None
    if stat.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 0x400 or not stat.S_ISREG(st.st_mode):
        return 'fail', 'link', None
    sig = [st.st_size, st.st_mtime_ns]
    if st.st_size == 0:
        return 'wait', None, sig
    if st.st_size > MUSE_REPLY_MAX * 4:
        return 'fail', 'size', sig
    obs = item.get('obs')
    if not (isinstance(obs, list) and len(obs) == 3 and obs[:2] == sig and type(obs[2]) in (int, float)):
        first = at if isinstance(obs, list) else min(at, st.st_mtime)   # 第一次看到：文件早就不动了就从它的修改时间算
        item['obs'] = obs = sig + [first]
    elif obs[2] > at + 300:
        obs[2] = at   # 时钟往回拨过
    quiet = max(0.0, at - obs[2])
    try:
        raw = Path(path).read_bytes()
        after = os.lstat(path)
    except OSError:
        return 'wait', None, sig
    if [after.st_size, after.st_mtime_ns] != sig or len(raw) != sig[0]:
        return 'wait', None, sig   # 读的时候又变了：下一轮再看
    text, cut = _muse_decode(raw)
    if text is None:
        return ('fail', 'encoding', sig) if quiet >= MUSE_FAIL_QUIET_SECONDS else ('wait', None, sig)
    if len(text) > MUSE_REPLY_MAX:
        return 'fail', 'size', sig
    body, final = _muse_split_marker(text)
    final = final and not cut
    if final:
        if body.strip():
            return 'ok', (body.strip(), True), sig
        return ('fail', 'empty', sig) if quiet >= MUSE_QUIET_SECONDS else ('wait', None, sig)
    if not text.strip():
        return 'wait', None, sig
    return ('ok', (text.strip(), False), sig) if quiet >= MUSE_QUIET_SECONDS else ('wait', None, sig)


def _muse_fit(item, text, warn=''):
    """带回的正文放进话题：太长就截断并写明完整内容在哪个文件；没有结束标记的加一句提示。"""
    path = item['reply_file']
    limit = NOTE_MAX - (len(warn) + 2 if warn else 0)
    if len(text) > limit:
        tail = '\n\n' + ui_text(f'…（回答较长，完整内容在 {path}）', f'… (long reply; full text in {path})', f'… (긴 답변입니다. 전체 내용은 {path})')
        text = text[:limit - len(tail)].rstrip() + tail
    return text + ('\n\n' + warn if warn else '')


def _muse_unfinished(item):
    path = item['reply_file']
    return ui_text(f'（没有看到结束标记“{MUSE_END}”，回答可能不完整。回答文件：{path}）',
                   f'(No end marker “{MUSE_END}” was seen, so the reply may be incomplete. Reply file: {path})',
                   f'(종료 표시 “{MUSE_END}”가 없어 답변이 불완전할 수 있습니다. 답변 파일: {path})')


def _muse_put(item, text, failure=False):
    """把这一条放进话题：没有就新增；已经有（上次没来得及记登记）而文字不同，就改成新文字，同一条。返回 'new' / 'updated' / 'same'。"""
    source = 'Roundbench' if failure else 'Muse'
    rid = ('muse-fail-' if failure else 'muse-') + item['id']
    jp, mp, _ = thread_paths(item['topic'])

    def prior():
        info = read_topic(jp) or {}
        return next((n for n in info.get('notes') or [] if isinstance(n, dict) and n.get('request_id') == rid), None)
    old = prior()
    if old is not None and _muse_sha(old.get('text')) != _muse_sha(text):
        update_topic_note(item['topic'], rid, text)
        return 'updated'
    if old is not None and _return_markdown(mp, old) is not None:
        return 'same'
    try:   # 没有就新增；话题里已经有、只是正文文件上次没写上的，再调一次只补缺的那部分，不会重复
        add_topic_note(item['topic'], text, source, engine=None if failure else 'muse', request_id=rid,
                       handoff_id=None if failure else item.get('flow_id') or None)
    except CouncilError:
        note = prior()
        if note is None or _return_markdown(mp, note) is None:
            raise   # 正文还没写进去（文件正被占用）：留着，下一轮再补
        _publish_failed(jp, 'return flow')   # 带回已经存进话题，只是传递记录没写上：不重来、不重复
    return 'new' if old is None else 'same'


_MUSE_TOPIC = {}   # 话题 json 路径 -> (签名, 内容)：每 10 秒看一遍等待中的交接，话题没变就不重新解析


def _muse_topic_info(jp):
    sig = _sig(jp)[0]
    if sig is None:
        return None
    hit = _MUSE_TOPIC.get(jp)
    if hit and hit[0] == sig:
        return hit[1]
    info = read_topic(jp)
    if len(_MUSE_TOPIC) > 64:
        _MUSE_TOPIC.clear()
    _MUSE_TOPIC[jp] = (sig, info)
    return info


def _muse_already_returned(item, info, items):
    """用户已经手动带回过这次交接：流水里有指向它的带回，或只有这一份待收回时话题里已有交接之后的 Muse 带回。"""
    key = 'topic-' + thread_key(item['topic'])
    try:
        live = rjson(record_file(record_file(REC_DIR, key), 'live.json'))
        flow = live.get('flow') if isinstance(live, dict) else []
        flow = flow if isinstance(flow, list) else []
    except CouncilError:
        flow = []
    if item.get('flow_id') and any(isinstance(e, dict) and e.get('k') == 'return' and e.get('handoff_id') == item['flow_id'] for e in flow):
        return True
    alone = sum(1 for i in _muse_waiting(items) if i.get('topic') == item['topic']) == 1
    # 自动收回的带回（编号以 muse- 开头）属于别的交接，不能算成这一次的
    return alone and any(isinstance(n, dict) and n.get('engine') == 'muse' and not str(n.get('request_id') or '').startswith('muse-')
                         and str(n.get('at') or '') >= str(item.get('at') or '~') for n in info.get('notes') or [])


def _muse_replaced(item, info):
    """话题被删掉、又建了同名的新话题：创建时间不同，或话题里已经没有这一份交接的记录（记录只留最近 50 条，满了就不用这一条）。"""
    if item.get('topic_created') is not None and info.get('created') != item['topic_created']:
        return True
    hs = info.get('handoffs') if isinstance(info.get('handoffs'), list) else []
    return bool(item.get('noted')) and len(hs) < 50 and not any(isinstance(h, dict) and h.get('id') == item['id'] for h in hs)


def _muse_step(item, items, at):
    """处理一份交接（item 可能被原地改动）。返回 (还要留的 item 或 None, 新带回了几条)。"""
    status, res = item.get('status'), item.get('res') if isinstance(item.get('res'), dict) else {}
    done_at = res.get('at') if type(res.get('at')) in (int, float) else at
    if status:
        if at - done_at > MUSE_WAIT_DAYS * 86400:
            return None, 0   # 带回记录到期
        if at - done_at > MUSE_WATCH_SECONDS:
            return item, 0   # 观察期过了：只留作记录（话题删了，muse_returns 自己不列）
    jp = thread_paths(item['topic'])[0]
    info = _muse_topic_info(jp)
    if info is None:
        return None, 0   # 话题被删了
    if _muse_replaced(item, info):
        return None, 0   # 同名的新话题：旧任务的回答不属于它
    if status:
        try:
            st = os.lstat(item['reply_file'])
            if res.get('sig') == [st.st_size, st.st_mtime_ns]:
                return item, 0   # 文件没变：不用读
        except OSError:
            return item, 0
        kind, a, sig = _muse_look(item, at)
        if kind == 'ok':
            body, final = a
            text = _muse_fit(item, body, '' if final else _muse_unfinished(item))
            _muse_put(item, text)
            item['status'] = 'returned'
            item['res'] = {'at': done_at if status == 'returned' else at, 'sig': sig, 'sha': _muse_sha(text), 'final': final}
            return item, int(status == 'failed')
        return item, 0
    if _muse_already_returned(item, info, items):
        return None, 0
    kind, a, sig = _muse_look(item, at)
    if kind == 'wait':
        since = item.get('ts')
        if type(since) in (int, float) and at - since > MUSE_WAIT_DAYS * 86400:
            kind, a = 'fail', 'expired'
        else:
            return item, 0
    if kind == 'ok':
        body, final = a
        text = _muse_fit(item, body, '' if final else _muse_unfinished(item))
        _muse_put(item, text)
        item['status'] = 'returned'
        item['res'] = {'at': at, 'sig': sig, 'sha': _muse_sha(text), 'final': final}
    else:
        text = ui_text('Muse 的回答没有收回：', 'Muse reply was not collected: ', 'Muse 답변을 가져오지 못했습니다: ') + _muse_reason(a, item['reply_file'])
        _muse_put(item, text, failure=True)
        item['status'] = 'failed'
        item['res'] = {'at': at, 'sig': sig, 'sha': _muse_sha(text), 'fail': a}
    return item, 1


def collect_muse_replies():
    """收回 Muse 写好的回答（面板服务每 10 秒一次，任何 Roundbench 调用也会顺手来一次）。
    没有登记表就什么也不读。返回新收回（含失败说明）的条数。一份出错不影响别的；话题暂时写不进就留着下次再试。"""
    if is_preview() or not os.path.exists(_muse_registry()):
        return 0
    try:
        with file_lock(_muse_registry() + '.lock', wait=False):
            items = _muse_load(repair=True)
            before = json.dumps(items, sort_keys=True)
            at, keep, done, failed = _muse_now(), [], 0, None
            for item in items:
                try:
                    new, n = _muse_step(item, items, at)
                except Exception as exc:   # 暂时写不进话题（被占用等）、话题文件异常：留着，下个周期再试
                    keep.append(item)
                    failed = failed or exc
                    continue
                if new is not None:
                    keep.append(new)
                done += n
            changed = json.dumps(keep, sort_keys=True) != before
            if changed:
                _muse_save(keep)
            if failed is not None:
                _publish_failed(_muse_registry(), failed)
    except TopicBusy:
        return 0
    except (CouncilError, OSError) as exc:
        _publish_failed(_muse_registry(), exc)
        return 0
    if changed:
        _muse_guests_changed()   # 放开锁再重写面板数据：正要登记新交接的进程不用等它
    return done


def _legacy_topic_hints():
    try:
        path = record_file(os.path.dirname(PANEL_INDEX), os.path.basename(PANEL_INDEX))
        lhs, _, body = _read(path).partition('=')
        if lhs.strip() == 'window.COUNCIL_INDEX':
            index = json.loads(body.strip().removesuffix(';'))
            if isinstance(index, dict) and isinstance(index.get('records'), list):
                return {r['id']: r.get('thread') for r in index['records'] if isinstance(r, dict)
                        and isinstance(r.get('id'), str) and r.get('kind') in ('ask', 'debate')}
    except (CouncilError, OSError, ValueError):
        pass
    return {}


def legacy_topic_turns(name, known):
    """旧话题用原始任务、固定的回答文件还原问答；不从话题正文推断作者。"""
    cfg = load_cfg()
    hints = _legacy_topic_hints()
    for rid in reversed(_record_names(contained=True)):
        if rid in known or rid in hints and hints[rid] != name:
            continue
        try:
            d = record_file(REC_DIR, rid)
            if rid not in hints:
                try:
                    raw = _read(record_file(d, 'view.js'))
                except (CouncilError, UnicodeError):
                    raw = ''
                prefix = '(window.COUNCIL_VIEW = window.COUNCIL_VIEW || {})[' + json.dumps(rid, ensure_ascii=False) + '] = '
                if raw.startswith(prefix):
                    try:
                        view = json.loads(raw[len(prefix):].strip().removesuffix(';'))
                    except ValueError:
                        view = None
                    if isinstance(view, dict) and view.get('id') == rid and (
                            view.get('kind') == 'debate' or 'thread' in view and view['thread'] != name):
                        continue
            job = rjson(record_file(d, 'job.json'))
            if not isinstance(job, dict) or job.get('thread') != name or job.get('kind') != 'ask':
                continue
            answer = _read(record_file(d, 'answer.md'))
            st = rjson(record_file(d, 'status.json')) or {}
        except CouncilError:
            continue
        if answer:
            yield {'at': st.get('finished') or job.get('created') or '', 'from': job.get('source') or '终端',
                   'to': _label(job.get('target') or {}, cfg), 'question': job.get('prompt') or '',
                   'answer': re.sub(r'^# [^\n]*\n\n(?:> [^\n]*\n\n)?', '', answer, count=1)}


def _cut(s, n, notice=None):
    s = (s or '').strip()
    if notice and len(s) > n:
        keep = n
        while keep + len(suffix := notice.format(n=len(s) - keep)) > n:
            keep = n - len(suffix)
        return s[:keep].rstrip() + suffix
    return s if len(s) <= n else s[:n].rstrip() + f'…（略 {len(s) - n} 字，完整内容在话题文件里）'


def topic_timeline(topic, full=False):
    """话题时间线的文字版：提问、回答、带回，每条都带来源和时间。给 council_topic 用，让 Claude 在聊天里直接接回来。"""
    if not isinstance(topic, str) or not topic.strip():
        raise CouncilError(ui_text('请用 topic 写明是哪个话题（council_list 能看到）。', 'Give the topic name in topic (council_list shows them).',
                               'topic에 주제 이름을 적으세요 (council_list에서 볼 수 있습니다).'))
    jp, mp, _ = thread_paths(topic)
    info = read_topic(jp) if os.path.exists(jp) else None
    if info is None:
        raise CouncilError(ui_text('找不到这个话题。', 'Topic not found.', '해당 주제를 찾을 수 없습니다.'))
    turns = list(info.get('turns') or [])
    notes = info.get('notes') or []
    lines = []
    if 'turns' not in info or 'legacy_bytes' in info:
        old = list(legacy_topic_turns(info.get('name') or topic, {t.get('id') for t in turns}))
        turns = old + turns
        if os.path.isfile(mp):
            with open(mp, 'rb') as f:
                archive = f.read(info.get('legacy_bytes', -1)).decode('utf-8-sig', 'replace').strip()
            if archive:
                label = ui_text('旧话题原文', 'Original topic text', '이전 주제 원문')
                lines.append(f'【{label}】\n' + (archive if full else _cut(archive, 1500)))
    events = [(t, 'turn') for t in turns] + [(n, 'note') for n in notes]
    for item, kind in sorted(events, key=lambda pair: (pair[0]['at'], pair[0].get('seq', -1))):
        when, frm = item['at'][5:16], item.get('from') or '?'
        if kind == 'note':
            if item.get('client') and item['client'] != frm:
                frm += ' / MCP ' + item['client']
            body = item['text'] + note_files_block(item.get('files'))
            lines.append(ui_text(f'【带回 · {frm} · {when}】', f'[Brought back · {frm} · {when}]', f'[가져옴 · {frm} · {when}]')
                         + f'\n{body if full else _cut(body, 3000)}')
        else:
            q, a, to = item['question'], item['answer'], item['to']
            lines.append(ui_text(f'【提问 · {frm} → {to} · {when}】', f'[Question · {frm} → {to} · {when}]', f'[질문 · {frm} → {to} · {when}]')
                         + f'\n{q if full else _cut(q, 800)}\n'
                         + ui_text(f'【{to}的回答】', f'[Answer from {to}]', f'[{to}의 답변]') + f'\n{a if full else _cut(a, 1500)}')
    hs = [h for h in info.get('handoffs') or [] if isinstance(h, dict)]
    tname = info.get('name') or topic
    head = [ui_text(f'话题：{tname}（{len(turns)} 轮问答，{len(notes)} 次带回）',
                    f'Topic: {tname} ({len(turns)} Q&A turns, {len(notes)} brought back)',
                    f'주제: {tname} (질의응답 {len(turns)}회, 가져오기 {len(notes)}회)')]
    if hs:
        head.append(ui_text('交出去过：', 'Handed off: ', '인계함: ') + ui_text('；', '; ', '; ').join(f'{h.get("at", "")[5:16]} → {_HO_NAMES.get(h.get("to"), h.get("to"))}' for h in hs[-5:]))
    head.append(ui_text(f'话题文件：{mp}', f'Topic file: {mp}', f'주제 파일: {mp}'))
    if not lines:
        return '\n'.join(head) + '\n\n' + ui_text('（这个话题里还没有内容。）', '(This topic has no content yet.)', '(이 주제에는 아직 내용이 없습니다.)')
    return '\n'.join(head) + '\n\n' + '\n\n'.join(lines)


# ---------------------------------------------------------------- 已读：一处看过，三处（面板、小窗、AI）安静
# 已读.json 放在 会商记录、话题 的同级目录：{"v":1,"since":文件创建时间,"ids":{编号:{"t":时间,"by":"panel|widget|ai"}}}
# 未读＝记录已结束（done / error / 已中断），结束时间不早于 since，编号不在 ids 里。
SEEN_MAX = 2000
SEEN_BY = ('panel', 'widget', 'ai', 'cli')
SEEN_MEMORY = [None]   # 设计预览：不为 None 时已读只存在这个字典里（内存），绝不读写文件
_SEEN_UNAVAILABLE = set()
_SEEN_CACHE = {}       # 文件路径 → (签名, 内容)


def seen_path():
    return os.path.join(os.path.dirname(REC_DIR), '已读.json')


def _seen_empty():
    return {'v': 1, 'since': None, 'ids': {}}


def _seen_clean(v):
    if not isinstance(v, dict) or not isinstance(v.get('ids'), dict):
        return None
    since = v.get('since')
    if type(since) not in (int, float) or not math.isfinite(since) or since <= 0:
        return None
    return {'v': 1, 'since': float(since),
            'ids': {k: x for k, x in v['ids'].items() if isinstance(k, str) and isinstance(x, dict)}}


def read_seen():
    """已读记录（按文件签名缓存，便宜，小窗每秒调也行）。返回的字典别改。文件不存在或读不出来：没有任何未读。"""
    if SEEN_MEMORY[0] is not None:
        return SEEN_MEMORY[0]
    path = seen_path()
    if path in _SEEN_UNAVAILABLE:
        return _seen_empty()
    sig = _sig(path)
    hit = _SEEN_CACHE.get(path)
    if hit and hit[0] == sig:
        return hit[1]
    v = _seen_clean(rjson(path)) if sig != (None,) else None
    v = v or _seen_empty()
    _SEEN_CACHE[path] = (sig, v)
    return v


class _SeenLock:
    """面板服务和 MCP 进程可能同时写：短锁加重试。拿不到锁（about 2 秒）就算了，这一次不写，也不抛错。"""
    def __init__(self, path, wait=True):
        self.path, self.ok, self.wait = path + '.lock', False, wait

    def _owner_gone(self):
        owner = _read(self.path).strip()
        return not owner.isdigit() or not pid_alive(owner)

    def __enter__(self):
        tries = self.wait if type(self.wait) is int and self.wait > 1 else 40 if self.wait else 2
        end = time.monotonic() + tries * .05
        while True:
            tries -= 1
            try:
                with open(self.path, 'x', encoding='ascii') as owner:
                    owner.write(str(os.getpid()))
                self.ok = True
                break
            except (FileExistsError, PermissionError):   # Windows：别人刚删的锁文件会短暂报 PermissionError
                try:
                    if time.time() - os.path.getmtime(self.path) > 10 and self._owner_gone():
                        os.remove(self.path)   # 持锁的进程没了、或锁文件内容不是进程号
                        if self.wait or tries > 0:
                            continue
                except OSError:
                    pass
                if not self.wait or time.monotonic() >= end:
                    break
                time.sleep(random.uniform(.004, .03))   # 间隔有长有短：几个进程同时来，不会总撞在一起让谁一直排不上
            except OSError:
                break
        return self

    def __exit__(self, *exc):
        if self.ok:
            try:
                os.remove(self.path)
            except OSError:
                pass


def _seen_write(path, v):
    ok = write_atomic(path, json.dumps(v, ensure_ascii=False, separators=(',', ':')))
    if ok:
        _SEEN_CACHE[path] = (_sig(path), v)
    return ok


def _initial_seen():
    boundary = time.time()
    second = int(boundary)
    ledger = dict(_seen_empty(), since=second)
    # 旧状态只有整秒。只签收建账时已在该秒落盘的终态，新版本/稍后完成仍会变成未读。
    for rid in _record_names(contained=True):
        try:
            directory = os.path.join(REC_DIR, rid)
            sig = _plain_sig(os.path.join(directory, 'status.json'))
            if not sig or not second <= sig[0] / 1e9 <= boundary:
                continue
            st = job_status_readonly(record_file(REC_DIR, rid))
            version = result_version(st)
            end = st.get('result_at') or _ts(st.get('finished') or st.get('updated') or st.get('started'))
            if version and type(end) in (int, float) and second <= end <= boundary:
                ledger['ids'][rid] = {'version': version, 't': boundary, 'by': 'upgrade'}
        except (OSError, CouncilError):
            continue
    return ledger


def _seen_unavailable(path, error=None):
    _SEEN_UNAVAILABLE.add(path)
    _publish_failed(path, error)
    return False


def ensure_seen():
    if SEEN_MEMORY[0] is not None:
        return True
    path = seen_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        config = os.path.join(os.path.dirname(path), 'config.json')
        initialized = os.path.exists(config) or os.path.exists(config + '.bak')
        retry = path in _SEEN_UNAVAILABLE
        if (initialized and not retry and read_seen().get('since') and not os.path.exists(path + '.lock')
                and os.access(path, os.W_OK)):
            return True
        with _SeenLock(path, wait=10) as lock:   # 最多约 0.5 秒：同时首次建账时让一让，不拖住提问
            if not lock.ok:   # 只是没抢到锁（别的进程正在写）：沿用已有的账本，这一次不写；不能把账本标成「不可用」，不然这个进程的未读数一直是 0
                _publish_failed(path, 'lock')
                return False
            if not initialized and not os.path.exists(config):
                with file_lock(config + '.lock'):
                    if not os.path.exists(config) and not os.path.exists(config + '.bak'):
                        legacy = _fileless_history(config)
                        initial = {'panel': {'auto_open': legacy and not os.path.exists(path)}}
                        if not legacy:
                            initial['_model_defaults'] = 'auto'
                        save_json(config, initial)
            if os.path.exists(path):
                if not os.access(path, os.W_OK):
                    return _seen_unavailable(path, 'read only')
                try:
                    with open(path, encoding='utf-8-sig') as f:
                        ledger = _seen_clean(json.load(f))
                except (ValueError, IsADirectoryError):
                    ledger = None
                except PermissionError:
                    if not os.path.isdir(path):
                        raise
                    ledger = None
                if ledger is None:
                    _archive_bad(path)
            else:
                ledger = None
            if ledger is None or retry:
                if not _seen_write(path, ledger or _initial_seen()):
                    return _seen_unavailable(path)
                _SEEN_CACHE.pop(path, None)
            _SEEN_UNAVAILABLE.discard(path)
            return bool(read_seen().get('since')) or _seen_unavailable(path)
    except (CouncilError, OSError) as exc:
        return _seen_unavailable(path, exc)


def require_seen():
    return ensure_seen()


def result_version(st):
    state = 'interrupted' if st.get('stale_reason') == 'exited' else st.get('state')
    if state in ENDED:
        stamp = st.get('attempt_id') or st.get('finished') or st.get('updated') or st.get('started') or ''
        return st.get('result_version') or f'{state}:{stamp}'


def _seen_record_id(rid):
    return (not rid.endswith(('.', ' ')) and not any(c in '/\\:<>"|?*' or ord(c) < 32 for c in rid)
            and not re.match(r'(?i)^(?:CON(?:IN\$|OUT\$)?|PRN|AUX|NUL|(?:COM|LPT)[0-9¹²³])(?:\.|$)', rid))


def _seen_file_ready(path):
    """账本文件本身是好的（不看「不可用」标记）：正常的等锁、接管陈旧锁都不该被短路。"""
    sig = _sig(path)
    if sig == (None,):
        return False
    hit = _SEEN_CACHE.get(path)
    if hit and hit[0] == sig:
        return bool(hit[1].get('since'))
    return _seen_clean(rjson(path)) is not None


def mark_seen(ids, by='panel', versions=None):
    """把这些记录标成已读，返回更新后的已读记录。未知编号也照记。出任何错都不抛：已读是锦上添花，不能打断会商。"""
    by = by if by in SEEN_BY else 'panel'
    ids = [i for i in dict.fromkeys(ids or ()) if isinstance(i, str) and 0 < len(i) <= 300][:5000]
    versions = versions or {}

    def update(cur, memory=False):
        changed = False
        t = time.time()
        for rid in ids:
            version = versions.get(rid)
            if not memory:
                if not _seen_record_id(rid):
                    continue
                directory = os.path.join(REC_DIR, rid)
                actual = result_version(job_status_readonly(directory))
                if rid in versions and actual != version:
                    continue
                if not actual and os.path.isdir(directory):
                    continue
                version = actual
            old = cur['ids'].get(rid)
            if old is None or version and old.get('version') != version:
                cur['ids'][rid] = {'t': t, 'by': by, **({'version': version} if version else {})}
                changed = True
        if changed and len(cur['ids']) > SEEN_MAX:
            if not memory:
                existing = set(_record_names(contained=True))
                for key in sorted(cur['ids'], key=lambda k: cur['ids'][k].get('t') or 0):
                    if key not in existing:
                        del cur['ids'][key]
                        if len(cur['ids']) <= SEEN_MAX:
                            break
        return changed

    try:
        if SEEN_MEMORY[0] is not None:
            m = SEEN_MEMORY[0]
            update(m, memory=True)
            return m
        path = seen_path()
        if not _seen_file_ready(path) and not ensure_seen():
            return _seen_empty()
        with _SeenLock(path) as lk:
            if not lk.ok:
                _publish_failed(path, 'lock')   # 账本本身是好的：这次不记，已记的照旧算数
                return read_seen()
            cur = _seen_clean(rjson(path))
            if cur is None:
                return read_seen()   # 文件在却读不出来：不写，免得冲掉
            if not update(cur) and os.path.exists(path):
                return read_seen()
            if not _seen_write(path, cur):
                _publish_failed(path)
                return read_seen()
            _SEEN_UNAVAILABLE.discard(path)
            return cur
    except (OSError, CouncilError) as exc:
        _seen_unavailable(seen_path(), exc)
        return _seen_empty()


@functools.lru_cache(maxsize=2048)
def _local_time_parts(text, fmt):
    return time.strptime(text, fmt)


def _ts(s):
    try:
        return time.mktime(_local_time_parts(s, '%Y-%m-%d %H:%M:%S'))
    except (TypeError, ValueError):
        return None


def receipt_matches(summary, receipt):
    """旧时间戳只能签收同一份旧格式的终态。"""
    version = result_version(summary)
    if not version or not isinstance(receipt, dict):
        return False
    if receipt.get('version'):
        return receipt['version'] == version
    state = 'interrupted' if summary.get('stale_reason') == 'exited' else summary.get('state')
    stamp = summary.get('finished') or summary.get('updated') or summary.get('started') or ''
    if version != f'{state}:{stamp}':
        return False
    end = _ts(stamp) if isinstance(stamp, str) else stamp
    signed = receipt.get('t')
    return type(end) in (int, float) and type(signed) in (int, float) and math.isfinite(signed) and signed >= end


def is_unread(summary, seen=None):
    """一条记录摘要（job_summary 或索引里的一条）是不是未读。"""
    seen = read_seen() if seen is None else seen
    since = seen.get('since')
    s = summary or {}
    if not since or not s.get('id') or s.get('state') == 'stopped':   # 停下来的没有新结果可看
        return False
    version = result_version(s)
    if not version:
        return False
    end = s.get('result_at')
    if type(end) not in (int, float):
        end = _ts(s.get('finished') or s.get('updated') or s.get('started'))
    if end is None or end < since and s.get('seen_since') != since:
        return False
    return not receipt_matches(s, seen['ids'].get(s['id']))


def flag_unread(s, seen):
    """面板数据里的摘要：未读的加 "u": 1（取决于已读存储，所以不放进摘要缓存里，输出时才加）。"""
    return dict(s, u=1) if is_unread(s, seen) else s


def checked_seen_versions(ids, versions):
    if not isinstance(versions, dict) or any(k not in ids or not isinstance(v, str) or not 0 < len(v) <= 300
                                             for k, v in versions.items()):
        raise CouncilError(ui_text('结果版本无效', 'Invalid result version', '결과 버전이 유효하지 않습니다'))
    return versions


def preview_seen_receipt(ids, by, records, versions=None):
    """Sign the terminal versions supplied by the preview's current in-memory snapshot."""
    if not is_preview():
        raise CouncilError(ui_text('预览账本未初始化', 'Preview ledger is not initialized', '미리보기 읽음 기록이 초기화되지 않았습니다'))
    versions = checked_seen_versions(ids, {} if versions is None else versions)
    current = {s['id']: result_version(s) for s in records if isinstance(s, dict) and isinstance(s.get('id'), str)}
    matching = {rid: current[rid] for rid in ids if current.get(rid) and versions.get(rid, current[rid]) == current[rid]}
    seen = mark_seen(list(matching), by if by in ('panel', 'widget') else 'panel', matching)
    confirmed = [rid for rid, version in matching.items() if seen['ids'].get(rid, {}).get('version') == version]
    return {'ok': True, 'unread': sum(is_unread(s, seen) for s in records if isinstance(s, dict)), 'confirmed': confirmed}


def _merged_flow(jid, *copies):
    events = {}
    for flow in copies:
        if not isinstance(flow, list):
            raise CouncilError('传递记录无效 / Invalid transfer history / 잘못된 전달 기록')
        for event in flow:
            eid = event.get('id') if isinstance(event, dict) else None
            prefix, _, seq = str(eid).rpartition(':')
            if prefix != jid or not seq.isascii() or not seq.isdecimal() or len(seq) > 18:
                raise CouncilError('传递编号无效 / Invalid transfer ID / 잘못된 전달 번호')
            events[int(seq)] = event
    return [events[n] for n in sorted(events)[-40:]]


def _notify_live(d, at):
    root = os.path.dirname(d)
    path = record_file(root, '.live-recent.json')
    with file_lock(record_file(root, '.live-recent.lock')):
        recent = rjson_strict(path, 'live ')
        if recent.get(os.path.basename(d)) == at:
            return
        recent = {k: v for k, v in recent.items() if type(v) in (int, float) and v >= time.time() - 600}
        recent[os.path.basename(d)] = at
        save_json(path, recent)


def _topic_history(key):
    jid = 'topic-' + key
    if not os.path.isdir(os.path.join(REC_DIR, jid)):
        return []   # 没有传递记录的话题不必逐层解析两个不存在的文件。
    try:
        directory = record_file(REC_DIR, jid)
        return _merged_flow(jid, *(rjson_strict(record_file(directory, name), name).get('flow', [])
                                   for name in ('status.json', 'live.json')))
    except (CouncilError, OSError):
        return []


def _returned_handoff(history, sender):
    """只有一份可确认的待带回交接时才关联编号。截断历史或重复交接由用户核对。"""
    pending, unmatched = set(), 0
    for seq, event in enumerate(history, 1):
        if event['id'].rsplit(':', 1)[-1] != str(seq):
            return None
        if event.get('k') == 'handoff' and event.get('to') == sender:
            pending.add(event['id'])
        elif event.get('k') == 'return' and event.get('from') == sender and pending:
            if event.get('handoff_id') in pending:
                pending.remove(event['handoff_id'])
            else:
                unmatched += 1
            if len(pending) == unmatched:
                pending.clear()
                unmatched = 0
    return next(iter(pending)) if len(pending) == 1 and not unmatched else None


def topic_flow(topic, k, sender, target, request_id=None, handoff_id=None):
    """独立交接没有问答任务。把这条传递按话题单独保存，避免和正在答题的 runner 抢写。"""
    key = 'topic-' + (thread_key(topic) if topic else uuid.uuid4().hex)
    directory = record_file(REC_DIR, key)
    jp = thread_paths(topic)[0] if topic else None
    with topic_meta_lock(jp) if jp else nullcontext():
        if jp:
            require_topic(jp)
        os.makedirs(directory, exist_ok=True)
        with file_lock(record_file(directory, 'flow.lock')):
            path = record_file(directory, 'live.json')
            mirror = record_file(directory, 'status.json')
            current = rjson_strict(path, 'live.json ')
            status = rjson_strict(mirror, 'status.json ')
            for file, copy in ((path, current), (mirror, status)):
                if os.path.exists(file) and not isinstance(copy.get('flow'), list):
                    raise CouncilError('传递记录无效 / Invalid transfer history / 잘못된 전달 기록')
            data = current or {'v': 1, 'id': key, 'seats': {}, 'act': {}, 'flow': []}
            flow = _merged_flow(key, status.get('flow', []), data.get('flow'))
            last = flow[-1] if flow else {}
            retry = (request_id and any(e.get('request_id') == request_id for e in flow)
                     or last and status.get('flow') != flow and
                     (last.get('request_id'), last.get('k'), last.get('from'), last.get('to')) ==
                     (request_id, k, sender, target))
            data['flow'] = flow
            if not retry:
                handoff_id = (handoff_id or _returned_handoff(flow, sender)) if k == 'return' else None
                event = append_flow(data, k, sender, target)
                if handoff_id:
                    event['handoff_id'] = handoff_id
                if request_id:
                    event['request_id'] = request_id
            if not topic:
                data['anonymous'] = True
            data['t'] = data['flow'][-1]['t']
            event_id = data['flow'][-1]['id']
            save_json(path, data)
            committed = {'state': 'done', 'finished': now(), 'flow': data['flow']}
            if data['flow'][-1].get('request_id'):
                committed['request_id'] = data['flow'][-1]['request_id']
            save_json(mirror, committed)
            _notify_live(directory, data['t'])
        if topic:
            required = k == 'return' and bool(request_id)
            if not write_thread_view(topic, required=required, flow=data['flow']) and required:
                raise CouncilError(ui_text('话题视图尚未写入', 'The topic view was not saved', '주제 보기를 저장하지 못했습니다'))
    ensure_taskbar()
    return event_id


def record_fetched(d, by, source=None, version=None):
    """只对已交付的终态结果签收。两份文件分别原子替换，重试可补全上次未写完的副本。"""
    d = os.path.realpath(d)
    if os.path.dirname(d) != os.path.realpath(REC_DIR) or not os.path.isdir(d) or is_preview():
        return
    status_path, live_path = (record_file(d, f) for f in ('status.json', 'live.json'))
    with file_lock(record_file(d, 'flow.lock')):
        st = rjson_strict(status_path, 'status.json ')
        if st.get('state') != 'done' or version and result_version(st) != version:
            return
        job = rjson_strict(record_file(d, 'job.json'), 'job.json ')
        if not job:
            return
        asker = job_asker(job)
        if source and flow_member(source) != asker:
            return
        if by in ('panel', 'cli') and (asker != 'user' or job.get('kind') != 'ask'):
            return
        if os.path.isfile(live_path):
            data = rjson_strict(live_path, 'live.json ')
            if not isinstance(data.get('flow'), list) or not isinstance(data.get('seats'), dict):
                raise CouncilError('live.json 格式有误 / Invalid live.json / 잘못된 live.json')
        else:
            seats = {k: job[k]['engine'] for k in ('a', 'b', 'c') if job.get(k)}
            for seat, field in (('ask', 'target'), ('mod', 'moderator')):
                if job.get(field):
                    seats[seat] = job[field]['engine']
            data = {'v': 1, 'id': os.path.basename(d), 'act': {}, 'seats': seats, 'flow': st.get('flow') or []}
        previous = data['flow']
        data['flow'] = _merged_flow(os.path.basename(d), previous, st.get('flow', []))
        current = result_version(st)
        receipt = next((e for e in reversed(data['flow']) if e['k'] == 'fetched' and
                        (e.get('result_version') == current or
                         not e.get('result_version') and (e['t'] == st.get('fetched_at') or not st.get('attempt_id')))), None)
        if receipt is None:
            seat = data['seats']
            sender = seat.get('ask') or seat.get('mod') or 'system'
            receipt = append_flow(data, 'fetched', sender, asker)
            receipt['result_version'] = current
            if st.get('request_id'):
                receipt['request_id'] = st['request_id']
        changed = st.get('flow') != data['flow'] or st.get('fetched_at') != receipt['t']
        if changed:
            st.update(flow=data['flow'], fetched_at=receipt['t'])
            save_json(status_path, st)
        if 0 <= time.time() - receipt['t'] <= 600:
            _notify_live(d, receipt['t'])
        if changed or previous != data['flow'] or not os.path.exists(live_path):
            data.update(t=receipt['t'], act={})
            write_view(d)
            save_json(live_path, data)


_LIVE_SCAN_LOCK = threading.Lock()


@functools.lru_cache(maxsize=4)
def _live_candidates(root):
    # alive：见过它在跑的 → 发现它没了的时刻；over：已经结束的 → status.json 的签名、结束和签收的时间
    return {'signature': None, 'known': set(), 'watch': set(), 'last': 0, 'alive': {}, 'over': {}}


def _long_over(root, name, stamp, over):
    """这一条早就结束、也没有刚签收，实况里不会有它。status.json 没动过就不重读；有一点拿不准都返回 False，走完整的核对。"""
    path = os.path.join(root, name, 'status.json')
    try:
        sig = _plain_sig(path)
        hit = over.get(name)
        if not hit or hit[0] != sig:
            st, end = rjson(path) if sig else None, None
            if not isinstance(st, dict) or st.get('state') not in ENDED:
                return False
            end = st.get('finished') or st.get('updated')
            hit = sig, end if type(end) in (int, float) else _ts(end), st.get('fetched_at')
            if _settled(sig):
                over[name] = hit
        return not any(type(t) in (int, float) and 0 <= stamp - t <= 20 for t in hit[1:])
    except (CouncilError, OSError, ValueError, OverflowError):
        return False


def _recent_live(root, stamp, seconds):
    data = rjson(record_file(root, '.live-recent.json')) or {}
    if not isinstance(data, dict):
        return set()
    return {key for key, at in data.items() if type(at) in (float, int) and 0 <= stamp - at <= seconds
            and key not in ('.', '..') and not any(c in key for c in '/\\:\0')}


def checked_live_snapshot(path, job, status, terminal):
    def finite(value):
        return type(value) in (int, float) and math.isfinite(value)

    def label(value):
        return isinstance(value, str) and len(value) <= 40 and (not value or value.splitlines() == [value])

    def check_flow(events):
        if not isinstance(events, list):
            raise ValueError
        previous = 0
        for event in events:
            if (not isinstance(event, dict) or not finite(event.get('t'))
                    or not all(isinstance(event.get(k), str) and event[k] for k in ('id', 'from', 'to', 'k'))
                    or not label(event.get('l', ''))):
                raise ValueError
            prefix, _, seq = event['id'].rpartition(':')
            if prefix != job or not seq.isascii() or not seq.isdecimal() or len(seq) > 18 or int(seq) <= previous:
                raise ValueError
            previous = int(seq)

    data = rjson(path)
    if (not isinstance(data, dict) or type(data.get('v')) is not int or data['v'] != 1
            or data.get('id') != job or not finite(data.get('t'))):
        raise ValueError
    seats, acts = data.get('seats'), data.get('act')
    if (not isinstance(seats, dict) or not isinstance(acts, dict)
            or not all(seat and isinstance(engine, str) and engine for seat, engine in seats.items())):
        raise ValueError
    for seat, act in acts.items():
        if (seat not in seats or not isinstance(act, dict) or act.get('e') != seats[seat]
                or act.get('k') not in ('read', 'search', 'think', 'write', 'edit', 'shell', 'tool')
                or not label(act.get('l', '')) or not finite(act.get('since')) or not finite(act.get('t'))
                or act['since'] > act['t'] or type(act.get('n')) is not int or act['n'] < 0):
            raise ValueError
    check_flow(data.get('flow'))
    if len(data['flow']) > 40:
        raise ValueError
    if terminal:
        saved = status.get('flow', [])
        check_flow(saved)
        data['flow'] = _merged_flow(job, data['flow'], saved)
        data['act'] = {}
    json.dumps(data, allow_nan=False)
    if not terminal:
        current = time.time()
        data['act'] = {seat: a for seat, a in acts.items() if -5 <= current - a['t'] <= 60}
    return _with_now(data, os.path.dirname(path), status)


def _with_now(data, directory, status):
    """给一场实况带上 now。没有 job.json 的（话题里的交接）不带。"""
    path = os.path.join(directory, 'job.json')
    sig = _plain_sig(path)
    if sig:
        try:
            job = _panel_record_json(path, sig, _settled(sig))
        except ValueError:
            job = None
        data['now'] = job_now(job, status, data, directory)
    data.pop('seen', None)   # 已经算进 now
    return data


def _quiet_live(directory, status, stamp):
    """还没有 live.json 的（排队、刚启动、没开始就停了）：用 status.json 拼出同样形状的一条，不编造活动。"""
    rid = os.path.basename(directory)
    data = _with_now({'v': 1, 'id': rid, 't': stamp, 'seats': {}, 'act': {},
                      'flow': _merged_flow(rid, status.get('flow') or [])}, directory, status)
    json.dumps(data, allow_nan=False)
    return data if 'now' in data else None


def live_snapshot(rec_dir=None):
    stamp, jobs = time.time(), {}
    root = _record_root_path(rec_dir or REC_DIR)
    if os.path.normcase(os.path.realpath(root)) != os.path.normcase(root):
        return {'t': stamp, 'jobs': jobs, 'guests': _safe_guests(stamp)}
    with _LIVE_SCAN_LOCK:
        cache = _live_candidates(root)
        if time.monotonic() - cache['last'] > 20:
            cache['known'].clear()
            cache['signature'] = None
        cache['last'] = time.monotonic()
        try:
            recent = _recent_live(root, stamp, 20)
        except CouncilError:
            recent = set()
        signature = _sig(root)
        if signature != cache['signature']:
            with os.scandir(root) if os.path.isdir(root) else nullcontext(()) as entries:
                names = {e.name for e in entries if e.is_dir(follow_symlinks=False) and not _is_reparse(e.stat(follow_symlinks=False))}
            cache['watch'].intersection_update(names)
            for key in ('alive', 'over'):
                cache[key] = {k: v for k, v in cache[key].items() if k in names}
            cache['watch'].update(k for k in names - cache['known'] - cache['watch']
                                  if k in recent or not _long_over(root, k, stamp, cache['over']))
            cache.update(signature=signature, known=names)
        for key in cache['watch'] | recent:
            job_dir = os.path.join(root, key)
            st = job_status_readonly(job_dir)
            active = st['state'] in ('queued', 'running') and st.get('stale_reason') not in ('exited', 'unreadable')
            if active:
                cache['watch'].add(key)
                cache['alive'][key] = None
            gone = False
            if st.get('stale_reason') == 'exited' and key in cache['alive']:   # 刚才还在跑，进程突然没了：再带 20 秒，画面马上知道它中断了
                cache['alive'][key] = cache['alive'][key] or stamp
                gone = stamp - cache['alive'][key] <= 20
            if st['state'] == 'unknown':
                try:
                    if 0 <= stamp - os.path.getmtime(job_dir) <= 20:
                        continue   # 刚创建或刚提交的文件暂不可读，下次轮询再试。
                except OSError:
                    pass
            end = st.get('finished') or st.get('updated')
            end = end if type(end) in (int, float) else _ts(end)
            receipt = st.get('fetched_at')
            late = type(receipt) in (int, float) and 0 <= stamp - receipt <= 20
            if not active and not (end and 0 <= stamp - end <= 20 or late or key in recent or gone):
                cache['watch'].discard(key)
                cache['alive'].pop(key, None)
                continue
            try:
                path = record_file(job_dir, 'live.json')
            except CouncilError:
                continue
            if not _within(path, root) or st['state'] not in STATE_ZH:
                continue
            try:
                data = (checked_live_snapshot(path, key, st, not active) if os.path.exists(path)
                        else _quiet_live(job_dir, st, stamp))
                if data:
                    jobs[key] = data
            except (ValueError, OverflowError, RecursionError, CouncilError):
                continue
    return {'t': stamp, 'jobs': jobs, 'guests': _safe_guests(stamp)}


def _safe_guests(at=None):
    try:
        return muse_guests(at)
    except Exception:
        return []


def _safe_returns():
    try:
        return muse_returns()
    except Exception:
        return []


def unread_count():
    seen = read_seen()
    if not seen.get('since'):
        return 0
    return sum(1 for _, s in all_summaries(load_cfg()) if is_unread(s, seen))


_PUBLISH_ERRORS = {}
_PUBLISH_LOG_LOCK = threading.Lock()


def _publish_failed(path, error=None):
    with _PUBLISH_LOG_LOCK:
        at = time.monotonic()
        if at - _PUBLISH_ERRORS.get(path, -float('inf')) >= 60:
            _PUBLISH_ERRORS[path] = at
            if len(_PUBLISH_ERRORS) > 256:
                _PUBLISH_ERRORS.pop(next(iter(_PUBLISH_ERRORS)))
            try:
                os.makedirs(WORK_DIR, exist_ok=True)
                log = os.path.join(WORK_DIR, '面板发布.log')
                if os.path.isfile(log) and os.path.getsize(log) > 256 * 1024:
                    os.replace(log, log + '.old')
                append(log, f'[{now()}] {path} · {error or "write_atomic"}\n')
            except OSError:
                pass
    return False


@functools.lru_cache(maxsize=4096)   # 要放得下全部话题：每次按顺序轮一遍，少一个位置就一次也用不上
def _panel_topic(path, signature):
    info = _topic_info(rjson(path))
    if (info is None or any(info.get(k) is not None and not isinstance(info[k], str)
                            for k in ('name', 'created', 'updated'))
            or any(v.get('model') is not None and not isinstance(v['model'], str) for v in info['sessions'].values())):
        raise ValueError(path)
    key = os.path.splitext(os.path.basename(path))[0]
    return {'name': info.get('name') or key, 'key': key, 'file': '话题/' + key + '.view.js',
            'created': info.get('created'), 'updated': info.get('updated') or info.get('created'),
            'sessions': {k: v.get('model') for k, v in info['sessions'].items()}}


def _topic_root(directory):
    root = os.path.abspath(directory)
    if os.path.normcase(os.path.realpath(root)) != os.path.normcase(root):
        raise ValueError(root)
    return root


def _summary_thread_key(name, root=None):
    try:
        return thread_key(name, root or _topic_root(TOPIC_DIR))
    except Exception as exc:
        _publish_failed(os.path.join(TOPIC_DIR, slug(name, 40)), exc)
        return None


_TOPIC_KEYS = [(None, {})]   # (全部话题文件的名字、时间和大小, {话题名: 话题键})


def _thread_finder():
    """给一批记录找话题键。话题文件一点没变就沿用上次找到的，有任何变化（改名、新建、删除）都重新找。"""
    try:
        with os.scandir(TOPIC_DIR) as entries:
            mark = [(e.name, (st := e.stat(follow_symlinks=False)).st_mtime_ns, st.st_size) for e in entries if e.name.endswith('.json')]
    except OSError:
        mark = []
    mark.append((TOPIC_DIR, 0, 0))
    before, known = _TOPIC_KEYS[0]
    if before != mark:
        known = {}
        if _settled(*(row[1:] for row in mark)):
            _TOPIC_KEYS[0] = mark, known
    root = []

    def find(name):
        if not isinstance(name, str):
            return _summary_thread_key(name)
        key = known.get(name)
        if key is None:
            if not root:
                try:
                    root.append(_topic_root(TOPIC_DIR))
                except (OSError, ValueError):
                    root.append(None)
            key = _summary_thread_key(name, root[0])
            if key is not None:   # 找不出来可能只是那一刻话题文件被占着，不记
                known[name] = key
        return key
    return find


def _maybe_busy(summaries, unread=()):
    """可能正被占着的话题键：提问还没结束、状态不明，或十分钟内才结束（写完结果还要收尾）的。其他话题没有程序会占着，不必逐个试锁。
    有这两天动过、却读不出来的记录时说不准是哪个话题，返回 None：全部试一遍。"""
    at = time.time()
    for name in unread:
        try:
            if abs(at - os.lstat(os.path.join(REC_DIR, name)).st_mtime) < 2 * 86400:
                return None
        except OSError:
            pass   # 刚被删掉
    recent, keys = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(at - 600)), set(_HELD_TOPICS)
    for s in summaries:
        if s.get('thread'):
            end = s.get('finished') or s.get('updated')
            if s.get('state') not in ENDED or not isinstance(end, str) or end >= recent:
                if not s.get('thread_key'):
                    return None
                keys.add(s['thread_key'])
    return keys


def _published_topics(projects=None, busy=None):
    """busy：可能被占着的话题键（见 _maybe_busy），只去抢它们的锁；None 是全部试一遍。"""
    try:
        root = _topic_root(TOPIC_DIR)
        files = glob.glob(os.path.join(glob.escape(root), '*.json'))
    except Exception as exc:
        _publish_failed(TOPIC_DIR, exc)
        return []
    entries = []
    for path in files:
        try:
            sig = _plain_sig(path)
            if sig is None:
                raise FileNotFoundError(path)
            entries.append((path, sig))
        except Exception as exc:
            _publish_failed(path, exc)
    if projects is None:
        entries.sort(key=lambda item: item[1][0], reverse=True)
    rows = []
    for path, sig in entries:
        try:
            topic = _panel_topic(path, sig)
            key = topic['key']
            row = dict(topic, turns=topic_file_turns(key, root=root), busy=topic_busy(key, busy is None or key in busy))
            if projects is not None:
                row.pop('file')
                row.update(engine=next(iter(row['sessions']), None), projects=projects.get(key, []), flow=_topic_history(key))
            json.dumps(row, ensure_ascii=False, allow_nan=False).encode('utf-8')
            rows.append(row)
        except Exception as exc:
            _publish_failed(path, exc)
        if projects is None and len(rows) >= 60:
            break
    if projects is not None:
        rows.sort(key=lambda row: row['updated'] or '', reverse=True)
    return rows


def _panel_flow(path, signature):
    if not signature:
        return None
    try:
        source = _panel_record_json(path, signature, _settled(signature))
    except ValueError:
        return None
    flow = source.get('flow')
    return flow[-12:] if isinstance(flow, list) else None


_PANEL_FALLBACK = {}


def _old_panel_script(path, assignment):
    try:
        with open(path, encoding='utf-8-sig') as f:
            old = f.read()
        if old.startswith(assignment) and old.rstrip().endswith('};'):
            return old
    except FileNotFoundError:
        return ''
    except (UnicodeError, IsADirectoryError):
        pass
    except PermissionError:
        if not os.path.isdir(path):
            return ''
    try:
        _archive_bad(path)
    except OSError as exc:
        _publish_failed(path, exc)
    return ''


def _publish_script(path, text):
    try:
        if write_atomic(path, text):
            _PANEL_FALLBACK.pop(path, None)
            return True
    except OSError:
        pass
    _PANEL_FALLBACK[path] = text.encode('utf-8')
    return _publish_failed(path)


_NOW_VOLATILE = re.compile(r'"seen": [\d.]+(?:, "doing": "[^"]*")?(?:, "what": "(?:[^"\\]|\\.)*")?')


def write_panel():
    if not PANEL_ON:
        return False
    try:
        cfg = load_cfg()
        require_seen()
        seen = read_seen()
        jobs, total, unread, older = [], 0, [], None
        if os.path.isdir(REC_DIR):
            names = _record_names(contained=True)
            total = len(names)
            recent_receipts = _recent_live(REC_DIR, time.time(), 600)
            selected = list(dict.fromkeys([*(n for n in names if n in recent_receipts), *names[:300]]))
            selected_ids = set(selected[:300])
            older = next((n for n in names if n not in selected_ids), None)
            names = [n for n in names if n in selected_ids]
            for n, s in zip(names, _summaries(names, cfg)):
                if not s:
                    unread.append(n)
                directory = os.path.join(REC_DIR, n)
                if s:
                    recent = _ts(s.get('finished') or s.get('updated'))
                    item = dict(flag_unread(s, seen))
                    active = s['state'] in ('queued', 'running') and s.get('stale_reason') != 'exited'
                    if 'now' in item and not active and not -5 <= time.time() - (recent or _ts(s.get('started')) or 0) <= NOW_KEEP:
                        del item['now']
                    if active or n in recent_receipts or recent and 0 <= time.time() - recent <= 600:
                        for filename in (('live.json', 'status.json') if active else ('status.json',)):
                            try:
                                path = record_file(directory, filename)
                                flow = _panel_flow(path, _plain_sig(path))
                            except (CouncilError, OSError):
                                flow = None
                            if flow is not None:
                                break
                        item['flow'] = flow or []
                    jobs.append(item)
        # 没进这一批的记录都早就过了排队和作答的时限（最高强度的作答时限是 4 倍，见 call_limit），才能肯定它们都不在跑
        longest = sum(v * n for k, n in (('queue_timeout_seconds', 1), ('call_timeout_seconds', 4)) if type(v := cfg['limits'].get(k)) in (int, float))
        settled = not older or (_rec_epoch(older) or time.time()) < time.time() - 2 * max(86400, longest)
        threads = _published_topics(busy=_maybe_busy(jobs, unread) if settled else None)
        ps = panel_state()
        ag = ag_panel_info()
        cl = claude_live_cached()
        data = {'generated': now(), 'version': VERSION, 'home': HOME, 'jobs': jobs, 'records_total': total, 'threads': threads,
                'stale_clients': stale_client_list(ps),
                'codex_weekly_used': ps.get('codex_weekly_used'), 'codex_checked': ps.get('codex_checked'),
                'codex_quota': ps.get('codex_quota'),
                'claude_logged_in': ps.get('claude_logged_in'), 'claude_checked': ps.get('claude_checked'),
                'antigravity': dict(ag, checked=ps.get('ag_checked')),
                'claude_live': {k: v for k, v in (cl or {}).items() if k != 'ts'},
                'claude_quota': claude_plan_usage(),
                'panel': panel_prefs(cfg), 'moderator': (cfg.get('debate') or {}).get('moderator'),
                'debate': debate_defaults(cfg),   # v4.12：「开一场」辩论的默认席位、主持人和轮数
                'guests': _safe_guests(),   # v4.11.1：正在干活的外来成员；没有时是 []
                'returns': _safe_returns(),   # v4.12：Muse 带回（或没能带回）的记录，最近 30 条；没有时是 []
                'agents': agents_list(),   # v4.1：当前接入的成员（按界面顺序）；旧面板不认这个字段，照样能读
                'nav': ps.get('nav'),
                'defaults': {'codex': f"{cfg['codex']['model']} · {cfg['codex']['effort']}",
                             'claude': f"{cfg['claude']['model']} · {cfg['claude']['effort']}",
                             'antigravity': ' · '.join(x for x in ((cfg.get('antigravity') or {}).get('model'),
                                                                     (cfg.get('antigravity') or {}).get('effort')) if x)}}
        data['quota_view'] = quota_view(dict(data, codex_checked_ts=ps.get('codex_checked_ts')), time.time())
        if isinstance(data['claude_quota'], dict) and 'samples' in data['claude_quota']:
            data['claude_quota'] = {k: v for k, v in data['claude_quota'].items() if k != 'samples'} or None
        text = 'window.COUNCIL_DATA = ' + json.dumps(data, ensure_ascii=False) + ';\n'
        # now 里的「最后动静、正在做什么」一直在变，每秒由 /api/live 送；只有它们变了，不算内容变了
        same = lambda t: _NOW_VOLATILE.sub('', re.sub(r'"generated": "[^"]*"', '', t, count=1))
        if same(text) != same(_old_panel_script(PANEL_DATA, 'window.COUNCIL_DATA')):   # 内容没变就不重写：面板（尤其手机）不用重新下载
            return _publish_script(PANEL_DATA, text)
        _PANEL_FALLBACK.pop(PANEL_DATA, None)
        return True
    except Exception as exc:
        return _publish_failed(PANEL_DATA, exc)


def _panel_record_dir(d):
    if os.path.normcase(os.path.realpath(REC_DIR)) != os.path.normcase(os.path.abspath(REC_DIR)):
        raise CouncilError(ui_text('记录目录位置无效', 'Invalid record directory', '잘못된 기록 디렉터리'))
    expected = record_file(REC_DIR, os.path.basename(os.path.abspath(d)))
    if os.path.normcase(os.path.realpath(d)) != os.path.normcase(expected):
        raise CouncilError(ui_text('记录目录位置无效', 'Invalid record directory', '잘못된 기록 디렉터리'))
    return expected


def record_view_js(d, st=None):
    job = rjson(record_file(d, 'job.json'))
    if not isinstance(job, dict) or not job:
        raise CouncilError(ui_text('记录无法读取', 'Cannot read record', '기록을 읽을 수 없습니다'))
    if st is None:
        st = job_status_readonly(d, kind=job.get('kind'), started=job.get('created'))
    v = {'id': job.get('id') or os.path.basename(d), 'kind': job.get('kind'), 'state': st.get('state'),
         'progress': progress_text(st), 'error': st.get('error'), 'updated': now(), 'dir': d,
         'files': job.get('files') or [], 'dirs': job.get('dirs') or []}
    version = result_version(st)
    if version:
        v['result_version'] = version
    if ag_starting(st):
        v['ag_starting'] = True
    if type(st.get('omitted')) is int and st['omitted'] > 0:
        v['omitted'] = st['omitted']
    for field in ('project', 'project_after', 'flow', 'progress_detail', 'queue', 'export_error', 'start_error_code', 'start_error_value', 'seat_errors',
                  'cost', 'notes', 'wrapup'):
        if field in st:
            v[field] = st[field]
    if job.get('stances'):
        v['stances'] = job['stances']
    if job.get('project_dir') or job.get('cwd'):
        v['project_dir'] = job.get('project_dir') or job['cwd']
    if job.get('kind') == 'ask':
        target = job.get('target') or {}
        if isinstance(target.get('web'), bool):
            v['target'] = {'web': target['web']}
        ans = _read(record_file(d, 'answer.md'))
        v.update(question=job.get('prompt'), thread=job.get('thread'),
                 answer=re.sub(r'^# .*\n\n(?:> .*\n\n)?', '', ans, count=1))
    else:
        v.update(question=job.get('question'), transcript=_read(record_file(d, 'transcript.md')),
                 summary=_verification_view(_read(record_file(d, 'summary.md')), st))
    return ('(window.COUNCIL_VIEW = window.COUNCIL_VIEW || {})[' + json.dumps(v['id'], ensure_ascii=False)
            + '] = ' + json.dumps(v, ensure_ascii=False) + ';\n')


def write_view(d, st=None):
    if not PANEL_ON:
        return False
    dest = os.path.join(d, 'view.js')
    try:
        d = _panel_record_dir(d)
        body = record_view_js(d, st)
        return write_atomic(record_file(_panel_record_dir(d), 'view.js'), body) or _publish_failed(dest)
    except Exception as exc:
        return _publish_failed(dest, exc)


def write_thread_view(name, *, required=False, flow=None):
    if not PANEL_ON and not required:
        return False
    dest = os.path.join(TOPIC_DIR, slug(name, 40) + '.view.js')
    try:
        jp, mp, _ = thread_paths(name)
        key = os.path.splitext(os.path.basename(jp))[0]
        dest = record_file(TOPIC_DIR, key + '.view.js')
        info = require_topic(jp)
        turns = [{k: turn[k] for k in ('id', 'at', 'from', 'to') if k in turn}
                 for turn in info.get('turns') or [] if isinstance(turn, dict)]
        md = _return_text(Path(mp).read_bytes().decode('utf-8')) if required or os.path.isfile(mp) else ''
        view = {'name': name, 'md': _RETURN_MARK.sub('', md), 'updated': now(), 'turns': turns,
                'flow': _topic_history(key) if flow is None else flow}
        return write_atomic(dest, '(window.COUNCIL_THREAD = window.COUNCIL_THREAD || {})['
                     + json.dumps(key, ensure_ascii=False) + '] = '
                     + json.dumps(view, ensure_ascii=False) + ';\n') or _publish_failed(dest)
    except Exception as exc:
        return _publish_failed(dest, exc)


def refresh(d=None):
    if d:
        write_view(d)
    write_panel()


_VIEW_LOCK = threading.Lock()


@functools.lru_cache(maxsize=512)
def _saved_view_state(path, signature, rid):
    if signature:
        try:
            prefix = '(window.COUNCIL_VIEW = window.COUNCIL_VIEW || {})[' + json.dumps(rid, ensure_ascii=False) + '] = '
            raw = _read(path).strip()
            if raw.startswith(prefix):
                view = json.loads(raw[len(prefix):].removesuffix(';'))
                if isinstance(view, dict) and view.get('id') == rid:
                    return view.get('state'), view.get('result_version')
        except (ValueError, OSError):
            pass
    return None


def record_view_current(d, st):
    path = record_file(d, 'view.js')
    sig = _sig(path)[0]
    if not sig:
        return False
    inputs = _sig(*(record_file(d, n) for n in ('job.json', 'status.json', 'terminal.json', 'answer.md', 'summary.md', 'transcript.md')))
    return (all(s is None or s[0] <= sig[0] for s in inputs)
            and _saved_view_state(path, sig, os.path.basename(d)) == (st.get('state'), result_version(st)))


def ensure_record_view(d):
    with _VIEW_LOCK:
        d = _panel_record_dir(d)
        if not os.path.isfile(record_file(d, 'job.json')):
            return False
        st = job_status_readonly(d)
        return record_view_current(d, st) or write_view(d, st)


def ensure_thread_view(key):
    with _VIEW_LOCK:
        jp = record_file(TOPIC_DIR, key + '.json')
        topic = read_topic(jp)
        if not topic or thread_key(topic.get('name') or key) != key:
            return False
        dest = record_file(TOPIC_DIR, key + '.view.js')
        sig = _sig(dest)[0]
        history = record_file(REC_DIR, 'topic-' + key)
        inputs = _sig(jp, record_file(TOPIC_DIR, key + '.md'), record_file(history, 'live.json'), record_file(history, 'status.json'))
        return bool(sig and all(s is None or s[0] <= sig[0] for s in inputs)) or write_thread_view(topic.get('name') or key)


def valid_panel_goto(where):
    return bool(where and re.fullmatch(r'#(?:studio=1|view=flow|(?:job|thread)=[^\s#&]{1,1024})(?:&src=click)?', where))


def open_panel(open_browser=True, serve=True, app=False, goto=None):
    """补齐所有记录的 view.js、更新额度与登录状态，然后（可选）用默认浏览器打开面板。serve=True 时用本机网址打开；
    app=True 时用 Edge 的应用窗口打开本机网址（没有地址栏，像一个独立软件）。"""
    goto = goto if valid_panel_goto(goto) else ''
    if app:
        serve = True
        ensure_taskbar()
    failures = []
    try:
        base = panel_url() if serve else None
    except (OSError, CouncilError) as exc:
        if not (app and open_browser and os.path.isfile(PANEL_HTML)):
            raise
        base = Path(PANEL_HTML).as_uri()
        failures.append(str(exc))
    target = (base or (Path(PANEL_HTML).as_uri() if serve or goto else PANEL_HTML)) + goto
    opened = False
    if open_browser and app:
        if base and base.startswith('file:'):
            open_url(target, app=False)
        elif not reuse_panel_window(goto or None, activate=True):
            try:
                open_url(target, app=True, wait_tag=True)
            except OSError:
                open_url(target, app=False)
        opened = True
    try:
        quota_refresh_request(('ag', 'codex', 'login'), force=True).wait(2.0)   # 用户主动打开：最多等 2 秒，超时先开面板，数据稍后自动更新
    except (OSError, CouncilError) as exc:
        failures.append(str(exc))
    if not base or base.startswith('file:'):
        for n in _record_names(contained=True):
            directory = os.path.join(REC_DIR, n)
            dest = os.path.join(directory, 'view.js')
            try:
                ok = ensure_record_view(directory)
            except (CouncilError, OSError) as exc:
                ok = _publish_failed(dest, exc)
            if not ok:
                failures.append(dest)
        for f in glob.glob(os.path.join(glob.escape(TOPIC_DIR), '*.json')):
            dest = os.path.splitext(f)[0] + '.view.js'
            try:
                ok = ensure_thread_view(os.path.splitext(os.path.basename(f))[0])
            except (CouncilError, OSError) as exc:
                ok = _publish_failed(dest, exc)
            if not ok:
                failures.append(dest)
    if not write_panel():
        failures.append(PANEL_DATA)
    try:
        write_index(strict=True)
    except CouncilError:
        failures.append(PANEL_INDEX)
    if open_browser and not opened:
        open_url(target if serve or goto or IS_WIN else Path(PANEL_HTML).as_uri(), app=False)
    label = ui_text('面板警告', 'Panel warning', '패널 경고') if failures else ''
    return '\n'.join([target, *(f'{label} · {item}' for item in dict.fromkeys(failures))])


# ---------------------------------------------------------------- 面板索引（面板索引.js）：全部记录、话题、项目（发起窗口）
# 只放不常变的字段（不放进度、更新时间），所以只在新增、完成、删除、保留标记变化时才变；内容没变不重写。
# 只由面板服务（有人在看时每 10 秒检查一次，删除、保留之后马上写）和 council panel 写，别的进程不写它。
PANEL_INDEX = os.path.join(HOME, '面板索引.js')
_SUM_CACHE = {}       # 记录文件夹 → 已结束记录的 (签名, 摘要, summary.md 的签名, 算出来的时刻, 读的时候文件是不是已经定了)，见 _record_summary
_TXT_CACHE = {}       # 文件 → (签名, 由它算出来的值, 读的时候文件是不是已经定了)：结论摘录
_TXT_USED = set()     # 这一次生成索引用到的文件；没用到的（记录、话题已删除）从缓存里去掉
_IDX_LOCK = threading.Lock()
_IDX_LAST = {}        # 上次写出的 面板索引.js：文件签名和去掉 generated 后的内容（不用每次重读文件来比较）


def _sig(*paths):
    """文件签名（修改时间、大小）；文件不在时为 None。"""
    out = []
    for p in paths:
        try:
            st = os.stat(p)
            out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


@functools.lru_cache(maxsize=4096)
def _topic_turn_count(path, signature):
    return topic_turns(_read(path, strict=True))


def topic_file_turns(key, *, root=None):
    # 批量建索引时，key 来自已解析目录下的直接子项；逐个核对 Markdown 本身。
    path = os.path.join(root, key + '.md') if root else record_file(TOPIC_DIR, key + '.md')
    sig = _plain_sig(path)
    return 0 if sig is None else _topic_turn_count(path, sig)


def _cached_file(path, fn, read=_read, *, record=False):
    """fn(文件内容) 的结果，按文件签名缓存。"""
    _TXT_USED.add(path)
    # all_summaries 已核对目录。即便命中也要排除链接，真正打开摘录前再完整解析路径。
    sig = (_plain_sig(path),) if record else _sig(path)
    hit = _TXT_CACHE.get(path)
    if hit and hit[0] == sig and (hit[2] or not _settled(*sig)):
        return hit[1]
    settled = _settled(*sig)
    source = record_file(*os.path.split(path)) if record else path
    v = fn(read(source))
    _TXT_CACHE[path] = (sig, v, settled)
    if record and settled:
        _SUM_NEW.add(os.path.dirname(path))
    return v


def _is_reparse(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _plain_sig(path):
    """修改时间、大小、文件编号。替换文件会换编号：同一时刻里写两次、大小也一样，照样认得出来。"""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    if _is_reparse(st):
        raise CouncilError(ui_text('记录文件位置无效', 'Invalid record file location', '기록 파일 위치가 잘못되었습니다'))
    return st.st_mtime_ns, st.st_size, st.st_ino


def _settled(*sigs):
    """这些文件这几秒都没动过。刚写完的文件在同一时刻里还可能原地再写一次，签名却不变：那时读到的过几秒要重读一次才算准。"""
    at = time.time_ns()
    return all(sig is None or abs(at - sig[0]) > 3_000_000_000 for sig in sigs)


@functools.lru_cache(maxsize=1024)
def _panel_record_json(path, signature, settled):
    data = rjson(path)
    if not isinstance(data, dict):
        raise ValueError(path)
    return data


NOW_KEEP = 86400   # 结束以后，面板数据.js 里再带多久的 now


def _now_kept(st, job):
    end = st.get('result_at')
    end = end if type(end) in (int, float) else _ts(st.get('finished') or st.get('updated') or st.get('started') or job.get('created'))
    return end is not None and -5 <= time.time() - end <= NOW_KEEP


def _summary_now(d, job, st):
    active = st['state'] in ('queued', 'running') and st.get('stale_reason') != 'exited'
    if not active and not _now_kept(st, job):
        return None
    live = None
    if st['state'] not in ('done', 'error', 'stopped'):   # 正常结束的，流水已经全在 status.json 里
        path = os.path.join(d, 'live.json')
        sig = _plain_sig(path)
        try:
            live = _panel_record_json(path, sig, _settled(sig)) if sig else None
        except ValueError:
            pass
    return job_now(job, st, live, d)


def job_summary_cached(d, cfg):
    """单独一条记录的摘要；目录是外面传进来的，须完整核对。"""
    try:
        return _record_summary(_panel_record_dir(d), cfg, _summary_key(cfg), _thread_finder())
    except (CouncilError, OSError):
        return None


def _summary_key(cfg):
    """摘要用得到的设置：除了面板的外观选项，有一项变了就重新算。"""
    return hashlib.sha256(json.dumps(dict(cfg, panel=(cfg.get('panel') or {}).get('lang')), sort_keys=True).encode()).hexdigest()[:16]


def _summary_md_sig(d):
    try:
        return _plain_sig(os.path.join(d, 'summary.md'))
    except (CouncilError, OSError):
        return None


def _has_later_time(job, st):
    """里面有没有比现在还晚的时间（系统时钟往回拨过）。有的话，算出来的东西过一会儿会变，不能缓存。"""
    flow, ns = st.get('flow'), job.get('created_ns')
    values = [*st.values(), job.get('created'), ns / 1e9 if type(ns) is int else None,
              *(e.get('t') for e in (flow if isinstance(flow, list) else ()) if isinstance(e, dict))]
    at = time.time()
    text = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(at))
    return any(at < v < 1e11 if type(v) in (int, float) else isinstance(v, str) and len(v) == 19 and v[4:5] == '-' and v > text
               for v in values)


def _record_summary(d, cfg, key, find):
    """一条记录的摘要，读不出来是 None；d 由调用方核对过。没结束的每次重算，已结束的按签名缓存。
    缓存的必须和重读一遍完全一样：用到的每个文件、设置都在签名里；随时间和话题文件变的（now、话题键）用的时候再核对。"""
    try:
        job_path, status_path = os.path.join(d, 'job.json'), os.path.join(d, 'status.json')
        sig = _plain_sig(job_path), _plain_sig(status_path), key
        hit, settled = _SUM_CACHE.get(d), _settled(*sig[:2])
        if (hit and hit[0] == sig and time.time() >= hit[3] and (hit[2] is None or hit[2][0] == _summary_md_sig(d))
                and (hit[4] or not settled or hit[2] and not _settled(*hit[2]))):
            s = hit[1]
            if s.get('thread') and s['thread_key'] != (topic := find(s['thread'])) and topic is not None:
                s = dict(s, thread_key=topic)
                _SUM_CACHE[d] = (sig, s, *hit[2:])
            if 'now' in s and not _now_kept(s, s):
                s = {k: v for k, v in s.items() if k != 'now'}
                _SUM_CACHE[d] = (sig, s, hit[2], time.time(), hit[4])   # 时钟再拨回去时要重新算
                _SUM_NEW.add(d)
            return s
        if _is_reparse(os.lstat(d)):
            return None
        job = _panel_record_json(job_path, sig[0], settled)
        try:
            raw = _panel_record_json(status_path, sig[1], settled)
        except ValueError:
            raw = {}
        terminal, md = raw.get('state') in ('done', 'error', 'stopped'), None
        if terminal:
            st = raw.copy()
            st.pop('stale_reason', None)
            if job.get('kind') != 'ask' and 'moderator_used' not in raw:   # 旧辩论：主持人换没换人要看 summary.md
                md = (_summary_md_sig(d),)
        else:
            st = read_job_status(d, cfg, kind=job.get('kind'), started=job.get('created'), snapshot=raw)
        s = job_summary(d, cfg, status=st, job=job, find=find)
        if s:
            current = _summary_now(d, job, st)
            if current:
                s['now'] = current
        if terminal and s and not _has_later_time(job, raw):
            settled = settled and _settled(*(md or ()))
            _SUM_CACHE[d] = (sig, s, md, time.time(), settled)
            if settled:
                _SUM_NEW.add(d)
        return s
    except (CouncilError, OSError, ValueError):
        return None


def _summaries(names, cfg):
    """一批记录的摘要，和 names 一一对应。names 来自 _record_names(contained=True)：根目录和直接子项已经核对过。"""
    key, find = _summary_key(cfg), _thread_finder()
    dirs = [os.path.join(REC_DIR, n) for n in names]
    _recall_summaries(names, dirs, cfg, key, find)
    return [_record_summary(d, cfg, key, find) for d in dirs]


# ---------------------------------------------------------------- 摘要存一份在硬盘上
# 每次提问都有一两个新开的进程，每个都要重读几百条记录才能写面板数据。已结束记录的摘要、摘录和话题原名存进一个文件，新进程先拿它
# 填好内存里的缓存；用的时候照样逐条核对签名，对不上的重新读，所以这份文件只影响快慢，不影响内容。
# 第一行是文件头，其余一行一条：名字、校验码、内容。程序、设置、语言、时区、目录有一项不同，整份都不用；读不出来、正被占用，就当没有。
SUM_BATCH = 16        # 缺（或多出）这么多条才值得读（或写）这份文件
_SUM_NEW = set()      # 这个进程自己读出来、还没存进硬盘的：记录文件夹、话题文件
_SUM_STATE = {'saved': None, 'key': None, 'asked': set(), 'wait': 0}   # 硬盘上那份的指纹；按哪个指纹、已经查过哪些记录；写不成时等到几时再写
_SUM_LOCK = threading.Lock()


def _saved_path():
    return os.path.join(WORK_DIR, '面板摘要缓存.txt')


def _saved_key(cfg):
    parts = [1, VERSION, LOADED_CODE, cfg, time.tzname, time.timezone, time.altzone,
             *(os.path.normcase(os.path.abspath(p)) for p in (REC_DIR, TOPIC_DIR))]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def _saved_rows(key):
    """(存的时刻, {名字: 校验码和内容})。不能用就是 (0, {})；比现在还晚（时钟往回拨过）也不能用。"""
    try:
        with open(_saved_path(), 'rb') as f:
            head = json.loads(f.readline(4096))
            if head['key'] == key and 0 < head['at'] <= time.time():
                return head['at'], dict(line.split(b'\t', 1) for line in f.read(1 << 26).split(b'\n') if b'\t' in line)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        pass
    return 0, {}


def _saved_line(name, data):
    body = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8', 'surrogatepass')
    return b'%08x\t%b' % (zlib.crc32(body, zlib.crc32(name)), body)


def _saved_row(rows, name):
    """一条的内容；没有、或者校验码对不上（文件坏了）是 None。"""
    code, _, body = rows.get(name, b'').partition(b'\t')
    return json.loads(body) if body and code == b'%08x' % zlib.crc32(body, zlib.crc32(name)) else None


def _saved_name(name):
    return name.encode('utf-8', 'surrogatepass') if isinstance(name, str) else name.decode('utf-8', 'surrogatepass')


def _recall_summaries(names, dirs, cfg, key, find):
    """内存里缺得多（多半是新开的进程）时，从硬盘上那份里补。"""
    lack = [(n, d) for n, d in zip(names, dirs) if (hit := _SUM_CACHE.get(d)) is None or hit[0][2] != key]
    if len(lack) < SUM_BATCH:
        return
    saved = _saved_key(cfg)
    if _SUM_STATE['key'] != saved:
        _SUM_STATE.update(key=saved, asked=set())
    lack = [(n, d) for n, d in lack if d not in _SUM_STATE['asked']]
    if len(lack) < SUM_BATCH:
        return
    _SUM_STATE['asked'].update(d for _, d in lack)
    at, rows = _saved_rows(saved)
    if not rows:
        return
    _SUM_STATE['saved'] = saved
    sig = lambda value: value and tuple(value)
    try:
        for name in rows:
            if name.startswith(b'topic/') and (row := _saved_row(rows, name)):
                path = os.path.join(TOPIC_DIR, _saved_name(name[6:]) + '.json')
                _TOPIC_TITLES.setdefault(path, (sig(row[0]), row[1], _normalized_topic_name(row[1])))
        for n, d in lack:
            if row := _saved_row(rows, _saved_name(n)):
                job_sig, status_sig, md, s, text = row
                if s.get('thread'):
                    s['thread_key'] = find(s['thread'])   # 存的时候的话题键不算数
                _SUM_CACHE[d] = (sig(job_sig), sig(status_sig), key), s, md and (sig(md[0]),), at, True
                if text:
                    _TXT_CACHE.setdefault(_text_path(d, s.get('kind')), ((sig(text[0]),), text[1], True))
    except Exception as exc:
        _publish_failed(_saved_path(), exc)


def _saved_alive():
    """现在还在的记录和话题，名字和那份文件里的一样写法。"""
    alive = {_saved_name(n) for n in os.listdir(REC_DIR)}
    if os.path.isdir(TOPIC_DIR):
        alive.update(b'topic/' + _saved_name(n[:-5]) for n in os.listdir(TOPIC_DIR) if n.endswith('.json'))
    return alive


def save_summaries():
    """把已结束记录的摘要存进硬盘，返回有没有写。只在没有人等的时候调用（面板服务的后台线程、后台任务做完以后）；攒够几条才写，写不成下次再说。
    硬盘上的程序已经换过（刚升级）时不写：旧进程写了也没人能用，还会冲掉新进程写的。"""
    try:
        if not PANEL_ON or is_preview() or not LOADED_CODE or LOADED_CODE != code_stamp():
            return False
        with _SUM_LOCK:
            cfg = load_cfg()
            key, saved, new = _summary_key(cfg), _saved_key(cfg), set(_SUM_NEW)
            if len(new) < SUM_BATCH and _SUM_STATE['saved'] == saved or time.monotonic() < _SUM_STATE['wait']:
                return False
            _SUM_STATE['wait'] = time.monotonic() + 60
            rows, at = _saved_rows(saved)[1], time.time()
            for d, (sig, s, md, made, settled) in list(_SUM_CACHE.items()):
                name = _saved_name(os.path.basename(d))
                if (settled and sig[2] == key and made <= at and os.path.dirname(d) == REC_DIR   # 时钟往回拨过：以后算出来的不存
                        and (d in new or name not in rows)):
                    text = _TXT_CACHE.get(_text_path(d, s.get('kind')))
                    text = [text[0][0], text[1]] if text and text[2] else (_saved_row(rows, name) or [None])[-1]
                    rows[name] = _saved_line(name, [*sig[:2], md, s, text])
            for path, (sig, title, _) in list(_TOPIC_TITLES.items()):
                name = b'topic/' + _saved_name(os.path.basename(path)[:-5])
                if isinstance(title, str) and os.path.dirname(path) == TOPIC_DIR and (path in new or name not in rows):
                    rows[name] = _saved_line(name, [sig, title])
            alive = _saved_alive()
            rows = {name: row for name, row in rows.items() if name in alive}
            if len(rows) < SUM_BATCH:
                return False
            os.makedirs(WORK_DIR, exist_ok=True)
            head = json.dumps({'key': saved, 'at': at}).encode()
            if not write_atomic(_saved_path(), b'\n'.join([head, *(b'%b\t%b' % row for row in rows.items()), b'']), tries=1):
                return False
            if rows.keys() - _saved_alive():   # 正要写的时候有记录被删掉：别把它的标题和摘录又留在硬盘上
                forget_saved_summaries()
                return False
            _SUM_STATE.update(saved=saved, wait=0)
            _SUM_NEW.difference_update(new)
            return True
    except Exception as exc:   # 只影响下一个进程快不快
        return _publish_failed(_saved_path(), exc)


def forget_saved_summaries():
    """删掉记录以后：那份文件里还留着它的标题和摘录，整份清空。面板服务随后会用内存里的重新存一份。"""
    _SUM_STATE.update(saved=None, wait=0)
    try:
        if os.path.exists(_saved_path()):
            write_atomic(_saved_path(), '')
    except OSError as exc:
        _publish_failed(_saved_path(), exc)


_FENCE_RE = re.compile(r'^\s*(?:`{3,}|~{3,})')   # 代码块的围栏行（``` 或 ~~~，后面可能跟语言名）
_CODE_SPAN = re.compile(r'(`+)([^`]{1,300})\1(?!`)')   # 行内代码（成对符号里的内容都限长，符号不成对时也不会越找越慢）
# HTML 标签和注释：只认常见的标签名，单个字母的标签不带属性（<b>、</p>），这样 x<y 且 z>w、List<String> 这种不会被误删
_HTML_RE = re.compile(
    r'<!--.{0,2000}?-->'
    r'|</?(?:abbr|big|blockquote|br|button|caption|center|cite|code|col|colgroup|dd|del|details|div|dl|dt|em|figcaption|'
    r'figure|font|footer|h[1-6]|header|hr|iframe|img|input|ins|kbd|label|li|mark|nobr|ol|picture|pre|samp|section|small|'
    r'source|span|strike|strong|sub|summary|sup|table|tbody|td|tfoot|th|thead|tr|tt|ul|var|video|wbr)(?=[\s/>])[^<>]*>'
    r'|</?[abipqsu]\s*/?>|<a\s+(?:href|name|id|title|target)\s*=[^<>]*>', re.I | re.S)


def _inline_plain(s):
    """行内代码以外的部分：去掉 HTML 标签、~~删除线~~、__加粗__ 的符号和 * ` |，单独的 # 去掉。"""
    s = _HTML_RE.sub(' ', s)
    s = re.sub(r'<(https?://[^<>\s]+)>', r'\1', s)                                     # <网址>
    s = re.sub(r'~~(?=\S)([^~]{1,200}?)(?<=\S)~~', r'\1', s)                              # ~~删除线~~ 只留文字
    s = re.sub(r'(?<![A-Za-z0-9_])__(?=\S)(.{1,200}?)(?<=\S)__(?![A-Za-z0-9_])', r'\1', s)   # __加粗__（a__b__c 这种不动）
    s = re.sub(r'[*`]+', '', s).replace('|', ' ')
    return re.sub(r'(?<!\S)#+(?!\S)', ' ', s)                                          # 表头里单独的 #


def _plain(md, n=110):
    """markdown → 一行纯文字：去掉 # * ` > | ~~ __、列表符号和任务框、代码块的围栏行、HTML 标签，空白合一，取前 n 个字。
    行内代码只去掉反引号，里面原样保留（`__init__.py`、`<br>` 不会被改掉）。
    只要前 n 个字，所以只处理开头约 40n 个字（长回答不用整篇处理）。"""
    out, cap, size = [], n * 40, 0
    for ln in (md or '').splitlines():
        if size > cap:
            break
        if _FENCE_RE.match(ln):
            continue                                               # 围栏行连同语言名整行去掉，代码本身留着
        ln = re.sub(r'^\s*(?:>\s?)+', '', ln)                     # 引用
        ln = re.sub(r'^\s*#{1,6}\s*', '', ln)                     # 标题
        ln = re.sub(r'^\s*(?:[-*+•·]|\d{1,3}[.)、])\s+', '', ln)   # 列表符号
        ln = re.sub(r'^\s*\[[ xX]\]\s+', '', ln)                  # 任务框 [ ] / [x]
        ln = re.sub(r'^\s*[-*_=:|\s]{3,}$', '', ln)               # 分隔线、表格的分隔行
        out.append(ln)
        size += len(ln) + 1
    s = re.sub(r'!?\[([^\]\n]*)\]\([^)\n]*\)', r'\1', ' '.join(out)[:cap])   # 链接、图片只留文字
    parts, pos = [], 0
    for m in _CODE_SPAN.finditer(s):
        parts += [_inline_plain(s[pos:m.start()]), m.group(2)]
        pos = m.end()
    parts.append(_inline_plain(s[pos:]))
    return re.sub(r'\s+', ' ', ''.join(parts)).strip()[:n]


def _ask_excerpt(text):
    """单问的摘录：answer.md 去掉开头的"# 标题"和"> 说明"行。"""
    lines = (text or '').splitlines()
    i = 0
    if lines and lines[0].startswith('# '):
        i = 1
    while i < len(lines) and (not lines[i].strip() or lines[i].lstrip().startswith('>')):
        i += 1
    return _plain('\n'.join(lines[i:]))


_META_LINE = re.compile(r'^\s*[-*]\s*(?:(?:问题|甲|乙|丙|主持人|交叉质询|完整记录|Codex 周额度)\s*[:：]|⚠)')
_CONCLUSION = re.compile(r'^\s*(?:#{1,6}\s*)?(?:[一1][、.．]\s*)?(?:结论摘要|结论)\s*(?:[（(][^）)]*[）)])?\s*(?:[:：]\s*(.*))?$')


def _first_para(lines):
    """从第一行有内容的地方取一段正文（遇到空行或下一个标题就停）；跳过"- 问题："这类元信息行。"""
    para = []
    for ln in lines:
        s = ln.strip()
        if not s:
            if para:
                break
            continue
        if s.startswith('#') or re.match(r'^[二三四五六七八九十][、.．]', s):
            if para:
                break
            continue
        if _META_LINE.match(ln) or re.match(r'^[-*_=]{3,}$', s):
            continue
        para.append(ln)
    return _plain('\n'.join(para))


def _debate_excerpt(text):
    """辩论的摘录：summary.md 里"结论摘要 / 结论"标题下的第一段正文；找不到就取主持人总结后的第一段正文。"""
    lines = (text or '').splitlines()
    for i, ln in enumerate(lines):
        m = _CONCLUSION.match(ln.replace('*', ''))   # 也认 **一、结论摘要** 这种加粗的标题
        if m:
            head = (m.group(1) or '').strip()
            ex = _first_para(([head] if head else []) + lines[i + 1:])
            if ex:
                return ex
    start = 0
    for i, ln in enumerate(lines):   # 开头的元信息（- 问题：… - 完整记录：…）之后就是主持人总结
        if _META_LINE.match(ln):
            start = i + 1
    return _first_para(lines[start:])


def _text_path(d, kind):
    return os.path.join(d, 'answer.md' if kind == 'ask' else 'summary.md')


def record_excerpt(d, kind):
    """记录的一句话摘录（≤110 字）：单问取回答开头，辩论取结论摘要。按文件签名缓存。"""
    try:
        return _cached_file(_text_path(d, kind), _ask_excerpt if kind == 'ask' else _debate_excerpt, record=True)
    except (CouncilError, OSError):
        return ''


def _record_names(rec_dir=None, *, contained=False):
    root = _record_root_path(rec_dir or REC_DIR)
    if contained and os.path.normcase(os.path.realpath(root)) != os.path.normcase(root):
        return []
    if not os.path.isdir(root):
        return []
    with os.scandir(root) as entries:
        names = [e.name for e in entries if not e.name.startswith('topic-')
                 and (not contained or not e.is_symlink() and not (IS_WIN and _is_reparse(e.stat(follow_symlinks=False))))
                 and e.is_dir(follow_symlinks=not contained)]
    seconds = collections.Counter(n[:15] for n in names)
    def order(n):
        stamp = n[:15]
        if seconds[stamp] == 1 or not re.fullmatch(r'\d{8}-\d{6}', stamp):
            return stamp, 0, 0, n
        try:
            path = record_file(record_file(root, n), 'job.json')
            sig = _plain_sig(path)
            created = _record_creation(path, sig) if sig else 0
        except (CouncilError, OSError):
            created = 0
        suffix = re.search(r'-(\d{1,12})$', n)
        return stamp, created, int(suffix[1]) if suffix else 1, n
    return sorted(names, key=order, reverse=True)


@functools.lru_cache(maxsize=4096)
def _record_creation(path, signature):
    job = rjson(path)
    value = job.get('created_ns') if isinstance(job, dict) else None
    if type(value) is int:
        return value
    st = os.stat(path)
    return getattr(st, 'st_birthtime_ns', st.st_mtime_ns)


def all_summaries(cfg=None, *, unread=None):
    """全部记录的摘要（新到旧）：[(编号, 摘要)]。读不出摘要的编号记进 unread。"""
    names = _record_names(contained=True)
    rows = list(zip(names, _summaries(names, cfg or load_cfg())))
    out = [(n, s) for n, s in rows if s]
    if unread is not None:
        unread.extend(n for n, s in rows if not s)
    alive = {os.path.join(REC_DIR, n) for n in names}
    for d in [d for d in list(_SUM_CACHE) if d not in alive]:   # 删掉的记录不再占缓存
        _SUM_CACHE.pop(d, None)
    return out


def build_index():
    """面板索引的内容（见 write_index）。"""
    cfg = load_cfg()
    _TXT_USED.clear()
    seen = read_seen()
    recs, unread = [], []
    rows = all_summaries(cfg, unread=unread)
    for n, s in rows:
        o = s.get('origin') or {}
        r = {'id': n, 'kind': s.get('kind'), 'state': s.get('state')}
        for field in ('asker', 'result_version', 'result_at', 'progress_detail', 'ag_starting', 'delivery', 'queue', 'choices',
                      'start_error_code', 'start_error_value', 'seat_errors'):
            if field in s:
                r[field] = s[field]
        if s.get('request_id'):
            r['request_id'] = s['request_id']
        if is_unread(s, seen):
            r['u'] = 1
        if s.get('rf'):
            r['rf'] = s['rf']
        if s.get('stale_reason'):
            r['stale_reason'] = s['stale_reason']
        if s.get('stale'):   # 已中断的"进行中"：面板数据.js 只有最近 300 条，更早的只能靠索引里的这个标记，不然会一直显示进行中
            r['stale'] = True
        if s.get('state') == 'error' and s.get('error'):   # 出错原因：话题里失败的提问要在对话里显示出来
            r['error'] = str(s['error'])[:400]
        r.update(started=s.get('started'), finished=s.get('finished'), seconds=s.get('seconds'),
                 title=re.sub(r'\s+', ' ', s.get('title') or '').strip()[:120],
                 engines=s.get('engines') or [], labels=s.get('labels') or [])
        if s.get('moderator_engine'):
            r['moderator_engine'] = s['moderator_engine']
        if s.get('kind') == 'debate':   # 只在索引里的旧辩论也要显示模板、轮数和真正的主持人
            r.update({k: s.get(k) for k in ('template', 'rounds', 'moderator', 'moderator_note') if s.get(k) is not None})
        if s.get('thread'):
            r.update(thread=s['thread'], thread_key=s.get('thread_key') or _summary_thread_key(s['thread']))
        ex = record_excerpt(os.path.join(REC_DIR, n), s.get('kind'))
        if not ex and s.get('state') == 'error' and s.get('error'):
            ex = _plain('出错：' + str(s['error']))
        r.update(origin={k: o.get(k) for k in ('app', 'title', 'id')}, project=s.get('project') or project_key(o),
                 excerpt=ex, files=s.get('files') or 0)
        recs.append(r)
    # 话题用在哪些项目里（按首次使用先后）；项目：同一个发起窗口（含它的分支）的全部记录
    t_proj, projs = {}, {}
    for r in reversed(recs):   # 旧 → 新
        k = r['project']
        if r.get('thread_key'):
            lst = t_proj.setdefault(r['thread_key'], [])
            if k not in lst:
                lst.append(k)
        p = projs.get(k)
        if not p:
            app, _, title = k.partition('|')
            p = projs[k] = {'key': k, 'app': app, 'title': title, 'windows': [], 'count': 0, 'topics': set(),
                            'first': r.get('started'), 'last': r.get('started')}
        p['count'] += 1
        if r['origin'].get('id') and r['origin']['id'] not in p['windows']:
            p['windows'].append(r['origin']['id'])
        if r.get('thread_key'):
            p['topics'].add(r['thread_key'])
        st = r.get('started') or ''
        if st and (not p['first'] or st < p['first']):
            p['first'] = st
        if st and (not p['last'] or st > p['last']):
            p['last'] = st
    projects = sorted((dict(p, topics=len(p['topics'])) for p in projs.values()), key=lambda p: p['last'] or '', reverse=True)
    topics = _published_topics(t_proj, _maybe_busy([s for _, s in rows], unread))
    for f in [f for f in list(_TXT_CACHE) if f not in _TXT_USED]:
        _TXT_CACHE.pop(f, None)
    return {'generated': now(), 'version': VERSION, 'records_total': len(recs), 'records': recs, 'topics': topics,
            'projects': projects, 'kept': keep_state()}


def write_index(*, strict=False):
    """写 面板索引.js：window.COUNCIL_INDEX = {generated, version, records_total, records, topics, projects, kept}。
    records 是全部记录（新到旧）；内容没变就不重写（手机不用重新下载）。返回是否写了文件。"""
    if not PANEL_ON:
        return False
    with _IDX_LOCK:
        try:
            text = 'window.COUNCIL_INDEX = ' + json.dumps(build_index(), ensure_ascii=False, separators=(',', ':')) + ';\n'
            same = lambda t: re.sub(r'"generated":"[^"]*"', '', t, count=1)
            sig = _sig(PANEL_INDEX)
            old = _IDX_LAST.get('text') if _IDX_LAST.get('sig') == sig else same(_old_panel_script(PANEL_INDEX, 'window.COUNCIL_INDEX'))
            if same(text) == old:
                _IDX_LAST.update(sig=sig, text=old)
                wrote = False
            elif not _publish_script(PANEL_INDEX, text):
                raise OSError(PANEL_INDEX)   # 文件正被占用、没写成：不记这次的内容，下一轮再写
            else:
                _IDX_LAST.update(sig=_sig(PANEL_INDEX), text=same(text))
                wrote = True
        except Exception as exc:
            _publish_failed(PANEL_INDEX, exc)
            if strict:
                raise CouncilError(PANEL_INDEX) from exc
            return False
    stats_after_index(wrote)   # 面板统计.js 跟着更新；它自己兜住所有错误
    return wrote


# ---------------------------------------------------------------- 面板统计（面板统计.js）：新版面板大图表用的派生统计
# 流向图、话题星图、时间线、每场会商的"旅程图"都从这里取数，前端不用再读全部记录。只读记录里的 job.json、status.json、
# answer.md、call.log（单问）和 transcript.md、summary.md、没写完那一轮的 round-N.json（辩论），从不往记录文件夹里写；
# 读不出来的值一律不写或为 null，不猜。
# 每条记录的解析结果连同所读文件的（修改时间, 大小）缓存在 workspace\面板统计缓存.json，文件没变就不重读。
# 和面板索引同步：只在 write_index 之后更新（见 stats_after_index）。
#
# window.COUNCIL_STATS = {schema: 统计格式版本, version: 会商台版本, generated: 生成时间, range: [最早, 最晚开始时间],
#   counts: {total, skipped: 读不出来、跳过的记录, kind: {ask, debate}, state: {done, error, …}},
#   projects: [{key: 项目键（应用|窗口名，见 project_key）, app, title, n: 记录数, first, last}]（最近用过的在前）,
#   topics: [{key: 话题键（见 thread_key）, name, n, first, last}]（同上）, codes: 下面各种代码的说明, records: [每条一项，新到旧]}
# records 的短键：
#   i 编号  t 开始时间  k ask/debate  s 状态 done/error/running/queued/unknown  sr 待核实的原因 exited/timeout/unreadable
#   e 引擎：单问 [对象]；辩论 [甲, 乙, 丙]（下面"各方"都按这个顺序）  m 实际做总结的主持人  sec 用时（秒）
#   p 项目在 projects 里的序号  w 发起窗口名（和项目名不同才有，例如分支窗口）  tp 话题在 topics 里的序号（单问）
#   rp 计划的交叉质询轮数  r 实际进行到第几轮（0＝只有独立作答）
#   tk token（单问）[输入, 缓存读取, 输出, 推理输出, 缓存写入]，各引擎对应的字段见 codes.tk，没有的为 null。Claude、Antigravity
#      记的就是这一轮的用量；Codex 记的是整个会话的累计值，这里是减去同一会话（call.log 里的 thread_id）上一条记录后的增量
#   tf 1＝只能给原始累计值（会话更早的轮次不在记录里，或者差值为负）；2＝和上一条之间夹着没记下用量的轮次，增量里含它们
#   al 回答字数：单问一个数；辩论 [[甲, 乙, 丙]（第 0 轮）, [...]（第 1 轮）, …]，缺的为 null   ml 主持人总结字数
#   er 辩论出错或中断时没写成的席位 [[席位 a/b/c, 第几轮], …]；停在主持人总结时是 [["mod", null]]
#   ev [事实, 推断, 需核实, 猜测] 标注个数（单问：回答；辩论：各轮发言＋主持人总结，不含开头的题目）  evp 各方的  evm 主持人的
#   ds 【分歧状态】[[甲, 乙, 丙]（第 0 轮）, …]：0 无实质分歧 1 仍有分歧 2 其他说法 null 没写（同 converged，只看最后一处）
#   ms 主持人总结有哪几节：7 个 0/1，顺序见 codes.ms   vr 文献核验表每行的结果代码（见 codes.vr；认不出的为 null）
#   cq Codex 周额度 [会商前 %, 会商后 %]
#   cx Codex 单问 call.log 里各类事件的个数 {字母: 个数}   sq 事件先后，每个一个字母，只留前 120 个（字母见 codes.ev）
PANEL_STATS = os.path.join(HOME, '面板统计.js')
STATS_CACHE = os.path.join(WORK_DIR, '面板统计缓存.json')
STATS_LOG = os.path.join(WORK_DIR, '面板统计.log')
STATS_V = 5      # 5：没写完的那一轮以 round-N.json 为准，出错的席位写在 er 里
STATS_SEQ = 120  # sq 最多几个字母
STATS_FILES = ('job.json', 'status.json', 'answer.md', 'call.log', 'transcript.md', 'summary.md', 'terminal.json')
STATS_TAGS = ('[事实]', '[推断]', '[需核实]', '[猜测]')
STATS_VERDICTS = {labels[0]: code for code, labels in _VERDICT_TEXT.items()}
_VERDICT_KEY = lambda s: re.sub(r'[\s️*]+', '', s)   # 比较时不管空白、表情符号的变体选择符和加粗
_VERDICTS = {_VERDICT_KEY(label): code for code, labels in _VERDICT_TEXT.items() for label in labels}
_VERDICTS[_VERDICT_KEY('✅ 找到（但年份与引用不一致，请核对）')] = 'found_year'
STATS_EVENTS = {'agent_message': 'a', 'reasoning': 'r', 'command_execution': 'c', 'file_change': 'f', 'mcp_tool_call': 'm',
                'web_search': 'w', 'todo_list': 't', 'error': 'x'}   # 其他条目 '?'；顶层的 error 事件 'E'，turn.failed 'F'
STATS_SECTIONS = (('结论摘要', ('结论',)), ('共识', ('共识',)), ('仍存分歧', ('分歧',)), ('被推翻或撤回', ('推翻', '撤回')),
                  ('需要核实', ('核实',)), ('下一步', ('下一步',)), ('主持人倾向', ('倾向', '主持人判断')))   # 见 模板\主持.md
STATS_TOKENS = {'codex': ['input_tokens', 'cached_input_tokens', 'output_tokens', 'reasoning_output_tokens', 'cache_write_input_tokens'],
                'claude': ['input_tokens', 'cache_read_input_tokens', 'output_tokens', None, 'cache_creation_input_tokens'],
                'antigravity': ['input_tokens', 'cache_read_tokens', 'output_tokens', None, None]}
STATS_CODES = {'tags': ['事实', '推断', '需核实', '猜测'], 'ds': ['无实质分歧', '仍有分歧', '其他说法'],
               'ms': [n for n, _ in STATS_SECTIONS], 'vr': {v: k for k, v in STATS_VERDICTS.items()},
               'ev': {**{v: k for k, v in STATS_EVENTS.items()}, '?': '其他条目', 'E': '顶层 error 事件', 'F': 'turn.failed'},
               'tk': STATS_TOKENS}
_RND_RE = re.compile(r'(?m)^## 第 (\d+) 轮 · [^\n]*$')        # run_debate 的 record() 写的轮次标题
_MOD_RE = re.compile(r'(?m)^## 主持人总结（[^\n]*）[ \t]*$')
_PARTY_RE = re.compile(r'(?m)^### ([甲乙丙])（[^\n]*）[ \t]*$')
_SEC_RE = re.compile(r'^[一二三四五六七八九十]+[、.．]\s*(.*)$')
_VERIFY_RE = re.compile(r'(?m)^## 参考文献核验[^\n]*$')
_QUOTA_RE = re.compile(r'(?m)^- Codex 周额度已用：\s*(\d+(?:\.\d+)?)%\s*→\s*(\d+(?:\.\d+)?)%')
_ANS_HEAD = re.compile(r'^# [^\n]*\n\n(?:> [^\n]*\n\n)?')     # answer.md 开头的"# 谁的回答"和"> 提问来自"（同 write_view）
WARNING_PREFIXES = ('> ⚠ Roundbench 提示：', '> ⚠ Roundbench warning: ', '> ⚠ 라운드벤치 알림: ')
_TAIL_NOTES = WARNING_PREFIXES + ('> ⚠ 白宫提示：', '> ⚠ 会商台提示：', '> 三方都表示已无实质分歧', '> 双方都表示已无实质分歧')   # 会商台自己加在发言后面的行
_STATS_LOCK = threading.Lock()
_STATS_MEM = {}         # 缓存文件 → (它的签名, 内容)：同一个进程里不用每次重读
_STATS_LAST = {}        # 写出的 面板统计.js → (签名, 去掉 generated 后的内容)
_STATS_PUBLISH_LOCK = threading.Lock()
_STATS_PUBLISHED = {}  # 输出路径 → 成功时为 0，失败时为下次可重试的单调时钟时间


def _stats_read(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return None


def _stats_tags(text):
    """[事实] [推断] [需核实] [猜测] 各有几个。"""
    return [text.count(t) for t in STATS_TAGS]


def _stats_trim(text):
    """去掉发言结尾会商台自己加的行（只读检查的提醒、"都表示已无实质分歧"）。"""
    lines = text.strip().split('\n')
    while lines and (not lines[-1].strip() or lines[-1].startswith(_TAIL_NOTES)):
        lines.pop()
    return '\n'.join(lines).strip()


def _stats_ds(text):
    """旧记录的【分歧状态】统计码：0 无实质分歧、1 仍有分歧、2 其他说法，没写为 None。"""
    stance = disagreement(text)
    if stance:
        return 0 if stance == 'agree' else 1
    return 2 if '分歧状态' in text else None


def stats_answer(text):
    """单问 answer.md → (回答字数, 依据标注)。不算开头的"# 谁的回答""> 提问来自"和结尾的会商台提示。"""
    body = _stats_trim(_ANS_HEAD.sub('', text, count=1))
    return len(body), _stats_tags(body)


def stats_codex_log(text):
    """Codex 单问的 call.log（codex exec --json 的事件流）：{sid: 会话编号, res: 是否续接已有会话, cx: 各类事件个数, sq: 先后}。
    同一个条目（item id 相同的 started / updated / completed）只算一次；一行事件都读不出来时没有 cx、sq。"""
    m = re.search(r'\bexec resume ([0-9a-fA-F-]{36})\b', text[:4000].split('\n', 1)[0])   # 第一行是 run_proc 记的命令
    tid, counts, seq, seen, parsed = None, {}, [], set(), 0
    for line in text.split('\n'):
        if not line.startswith('{'):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        parsed += 1
        kind = ev.get('type')
        if kind == 'thread.started':
            tid = tid or (str(ev['thread_id']) if ev.get('thread_id') else None)
            continue
        if kind == 'turn.started':
            seen.clear()   # 条目编号每轮从 item_0 重新数
            continue
        if kind in ('item.started', 'item.updated', 'item.completed'):
            it = ev.get('item') if isinstance(ev.get('item'), dict) else {}
            if it.get('id') is None:
                if kind != 'item.completed':
                    continue
            elif str(it['id']) in seen:
                continue
            else:
                seen.add(str(it['id']))
            c = STATS_EVENTS.get(it.get('type'), '?')
        elif kind in ('error', 'turn.failed'):
            c = 'E' if kind == 'error' else 'F'
        else:
            continue
        counts[c] = counts.get(c, 0) + 1
        if len(seq) < STATS_SEQ:
            seq.append(c)
    sid = tid or (m.group(1) if m else None)
    out = {'sid': sid.lower() if sid else None, 'res': bool(m)}
    if parsed:
        out.update(cx=counts, sq=''.join(seq))
    return out


def stats_sections(body):
    """主持人总结里有哪几节（顺序见 STATS_SECTIONS）：7 个 0/1。只看像标题的行：# 标题、"一、…"开头（可加粗）、"主持人判断："。"""
    got = ['0'] * len(STATS_SECTIONS)
    for ln in body.split('\n'):
        s = ln.strip()
        heading = s.startswith('#')
        s = s.lstrip('#').strip().lstrip('*').strip()
        m = _SEC_RE.match(s)
        if m:
            title = m.group(1)[:24]
        elif heading:
            title = s[:24]
        elif s.startswith('主持人判断'):
            title = '主持人判断'
        else:
            continue
        for k, (_, keys) in enumerate(STATS_SECTIONS):
            if any(x in title for x in keys):
                got[k] = '1'
                break
    return ''.join(got)


def stats_unfinished(d, st, parties):
    """没完成的辩论：(停在第几轮, 这一轮各席写好的发言（没有的为 None）), 出错或被打断的 [[席位, 轮次], …]。
    主持人总结时出的错是 ['mod', None]。还在跑的不算出错。旧记录看不出停在哪一轮时，第一项为 None。"""
    detail = st.get('progress_detail') if isinstance(st.get('progress_detail'), dict) else {}
    ended = st.get('state') in ('error', 'interrupted') or st.get('stale_reason') == 'exited'
    if detail.get('stage') in ('summary', 'verify', 'done'):
        return None, [['mod', None]] if ended and detail['stage'] == 'summary' else []
    number = detail.get('round') if type(detail.get('round')) is int else st.get('partial_round')
    if type(number) is not int:
        return None, []
    saved = rjson(os.path.join(d, f'round-{number}.json'))
    rows = [(saved.get(n) if isinstance(saved, dict) else None) or {} for n in '甲乙丙'[:parties]]
    said = [_stats_trim(e['text']) if isinstance(e.get('text'), str) else None for e in rows]
    return (number, said), [[k, number] for k, e, x in zip('abc', rows, said)
                            if x is None and (ended or e.get('error') and st.get('state') == 'stopped')]


def stats_transcript(text, question=None, parties=2, last=None):
    """辩论 transcript.md：实际轮数，各轮各方的字数、依据标注、【分歧状态】，主持人总结的字数、标注和小节。
    question（job.json 里的题目）用来跳过开头的题目：题目里贴进来的旧记录不会被当成这一场的轮次。
    last 是没写完的那一轮（见 stats_unfinished），用它代替记录里的：那里写的可能是出错的说明，也可能还没写进去。"""
    out = {}
    # 轮次前的用户补充不计入上一位的发言、依据和分歧状态。
    text = re.sub(r'(?m)^## 用户中途补充（(?:第 \d+ 轮|主持人总结)）\n\n(?:> [^\n]*\n)+', '', text)
    # 题目里的 Windows 换行（\r\n）读回来可能已经变成 \n：两种写法都认
    heads = ['# 会商记录\n\n- 问题：' + q + '\n' for q in dict.fromkeys(
        (question, question.replace('\r\n', '\n'), question.replace('\r\n', '\n').replace('\r', '\n')))] if question else []
    head = next((h for h in heads if text.startswith(h)), heads[0] if heads else None)
    known = bool(head) and text.startswith(head)
    start = len(head) if known else 0
    mods = list(_MOD_RE.finditer(text, start))
    mod = mods[-1] if mods else None
    end = mod.start() if mod else len(text)
    if not known:   # 对不上题目（例如换行符不同）：从最后一个"第 0 轮"算起
        zeros = [m.start() for m in _RND_RE.finditer(text, 0, end) if m.group(1) == '0']
        start = zeros[-1] if zeros else 0
    rounds = []
    for m in _RND_RE.finditer(text, start, end):
        if int(m.group(1)) == len(rounds):   # 只认 0、1、2… 依次出现的轮次标题
            rounds.append(m)
    names = '甲乙丙'[:parties]
    hdr = text[start:rounds[0].start()] if known and rounds else ''
    pats = []   # 各方的标题：开头写着各方的完整名字（"- 甲：Codex · …"）时按全名找，发言里碰巧有"### 乙（…）"也不会认错
    for n in names:
        lm = re.search(r'(?m)^- ' + n + r'：([^\n]+?)[ \t]*$', hdr)
        pats.append(re.compile(r'(?m)^### ' + n + '（' + re.escape(lm.group(1)) + r'）[ \t]*$') if lm else None)
    al, ds, evp, said = [], [], [[0] * 4 for _ in names], []
    for k, m in enumerate(rounds):
        body = text[m.end():rounds[k + 1].start() if k + 1 < len(rounds) else end]
        heads, pos = [], 0
        for n, pat in zip(names, pats):   # 按 甲、乙、丙 的顺序依次找；全名找不到时退回只认"### 甲（"
            hit = (pat.search(body, pos) if pat else None) or \
                next((x for x in _PARTY_RE.finditer(body, pos) if x.group(1) == n), None)
            heads.append(hit)
            pos = hit.end() if hit else pos
        said.append([None if hit is None else
                     _stats_trim(body[hit.end():next((h.start() for h in heads[j + 1:] if h is not None), len(body))])
                     for j, hit in enumerate(heads)])
    if last and last[0] <= len(said):
        said[last[0]:] = [last[1]]
    for row in said:
        al.append([None if ans is None else len(ans) for ans in row])
        ds.append([None if ans is None else _stats_ds(ans) for ans in row])
        evp = [e if ans is None else [a + b for a, b in zip(e, _stats_tags(ans))] for e, ans in zip(evp, row)]
    if said:
        out.update(r=len(said) - 1, al=al, ds=ds, evp=evp)
    first = rounds[0].start() if rounds else (mod.start() if mod else None)
    if first is not None:
        out['ev'] = _stats_tags(text[first:])
    if mod:
        body = text[mod.end():].strip()
        out.update(ml=len(body), evm=_stats_tags(body), ms=stats_sections(body))
    return out


def _stats_num(s):
    f = float(s)
    return int(f) if f.is_integer() else f


def stats_summary(text, question=None):
    """辩论 summary.md：Codex 周额度（会商前后）、文献核验表每一行的结果代码。"""
    out = {}
    head = '# 会商结论\n\n- 问题：' + question + '\n' if question else None
    start = len(head) if head and text.startswith(head) else 0
    m = _QUOTA_RE.search(text, start)
    if m:
        out['cq'] = [_stats_num(m.group(1)), _stats_num(m.group(2))]
    hs = list(_VERIFY_RE.finditer(text, start))
    if hs:   # 核验表在最后一节：| # | 讨论中提到的文献 | 核验结果 | 检索到的最接近文献 |
        vr, col = [], None
        for ln in text[hs[-1].end():].split('\n'):
            s = ln.strip()
            if not s.startswith('|'):
                if col is not None:
                    break
                continue
            cells = [c.strip() for c in s.strip('|').split('|')]
            if col is None:
                col = next((k for k, c in enumerate(cells) if any(h in c for h in ('核验结果', 'Verification', '검증 결과'))), None)
                if col is None:
                    break
                continue
            if not s.strip('|-: '):   # 分隔行
                continue
            vr.append(_VERDICTS.get(_VERDICT_KEY(cells[col])) if col < len(cells) else None)
        if col is not None:
            out['vr'] = vr
    return out


def _stats_usage(engine, usage):
    """status.json 里的 usage → [输入, 缓存读取, 输出, 推理输出, 缓存写入]（见 STATS_TOKENS）；一个数都没有时为 None。"""
    keys = STATS_TOKENS.get(engine)
    if not keys or not isinstance(usage, dict):
        return None
    vals = [usage.get(k) if k else None for k in keys]
    vals = [v if type(v) is int and v >= 0 else None for v in vals]
    return vals if any(v is not None for v in vals) else None


def _stats_sigs(d):
    """要读的几个文件的 [修改时间, 大小]（不在为 None）。一次列目录就拿到，Windows 上不用逐个 stat。"""
    if _is_reparse(os.lstat(d)):
        raise ValueError('external stats directory')
    sig = dict.fromkeys(STATS_FILES)
    with os.scandir(d) as it:
        for e in it:
            name = os.path.normcase(e.name)
            if name in sig:
                if _is_reparse(e.stat(follow_symlinks=False)):
                    raise ValueError('external stats input')
                try:
                    st = e.stat(follow_symlinks=False)
                    sig[name] = [st.st_mtime_ns, st.st_size]
                except OSError:
                    pass
    return [sig[n] for n in STATS_FILES]


def stats_record(d, cfg):
    """一条记录自己的统计：(row, aux)。row 是 records 里的一项（还缺 p、w、tp、tk、tf，它们要看别的记录）；
    aux 是算这些要用的：项目键、窗口名、话题、引擎、原始用量、Codex 会话。job.json 读不出来时 (None, None)，和面板索引一样跳过。"""
    s = job_summary(d, cfg, readonly=True)
    if not s:
        return None, None
    kind = s.get('kind')
    row = {'i': os.path.basename(d), 't': s.get('started'), 'k': kind, 's': s.get('state'), 'e': list(s.get('engines') or [])}
    if s.get('stale_reason'):
        row['sr'] = s['stale_reason']
    if s.get('moderator_engine'):
        row['m'] = s['moderator_engine']
    if type(s.get('seconds')) in (int, float):
        row['sec'] = s['seconds']
    o = s.get('origin') or {}
    aux = {'pk': s.get('project') or project_key(o), 'ow': re.sub(r'\s+', ' ', str(o.get('title') or '')).strip()}
    if s.get('thread'):
        aux['tn'] = s['thread']
    if kind == 'ask':
        job = rjson(os.path.join(d, 'job.json'))
        prompt = job.get('prompt') if isinstance(job, dict) else None
        if isinstance(prompt, str):
            row['ql'] = len(prompt)
        text = _stats_read(os.path.join(d, 'answer.md'))
        if text is not None:
            row['al'], row['ev'] = stats_answer(text)
        eng = row['e'][0] if row['e'] else None
        st = rjson(os.path.join(d, 'status.json'))
        aux.update(eng=eng, u=_stats_usage(eng, st.get('usage') if isinstance(st, dict) else None))
        if eng == 'codex':
            text = _stats_read(os.path.join(d, 'call.log'))
            if text is not None:
                c = stats_codex_log(text)
                aux.update(sid=c['sid'], res=c['res'])
                if 'cx' in c:
                    row.update(cx=c['cx'], sq=c['sq'])
    elif kind == 'debate':
        job = rjson(os.path.join(d, 'job.json'))
        job = job if isinstance(job, dict) else {}
        q = job.get('question') if isinstance(job.get('question'), str) else None
        if type(s.get('rounds')) is int:
            row['rp'] = s['rounds']
        parties, last = 3 if job.get('c') else 2, None
        if s.get('state') != 'done':
            last, failed = stats_unfinished(d, dict(rjson(os.path.join(d, 'status.json')) or {}, state=s.get('state'),
                                                    stale_reason=s.get('stale_reason')), parties)
            if failed:
                row['er'] = failed
        text = _stats_read(os.path.join(d, 'transcript.md'))
        if text is not None:
            row.update(stats_transcript(text, q, parties, last))
        text = _stats_read(os.path.join(d, 'summary.md'))
        if text is not None:
            row.update(stats_summary(text, q))
            st = rjson(os.path.join(d, 'status.json'))
            codes = st.get('verify_codes') if isinstance(st, dict) else None
            if isinstance(codes, list) and codes and all(isinstance(c, str) and c in _VERDICT_TEXT for c in codes):
                row['vr'] = codes
    return row, aux


def _stats_tokens(rows, aux):
    """单问的 token：{编号: (tk, tf)}。Claude、Antigravity 记的是这一轮的用量，原样用；Codex 记的是会话累计值：
    同一会话的记录按开始时间排好，减去上一条有用量的记录。"""
    out, groups = {}, {}
    for r in rows:
        a = aux.get(r['i']) or {}
        if r.get('k') != 'ask':
            continue
        if a.get('eng') == 'codex':   # 没记下用量的（多半出错）也排进会话里：后面那条的增量要标出来
            key = a.get('sid') or ('话题·' + a['th'] if a.get('th') else '记录·' + r['i'])
            groups.setdefault(key, []).append((r.get('t') or '', r['i'], a))
        elif a.get('u'):
            out[r['i']] = (a['u'], 0)
    for items in groups.values():
        # 同一秒开始的两次提问：Codex 记的是会话累计值，先问的累计值小，不能按文件夹名里的标题排
        items.sort(key=lambda x: (x[0], sum(v for v in (x[2].get('u') or ()) if type(v) in (int, float)), x[1]))
        prev, gap = None, False
        for _t, rid, a in items:
            u = a.get('u')
            if not u:
                gap = gap or prev is not None
                continue
            if prev is None:
                # 会话里的第一条：新开的会话，累计值就是这一轮的；续接的（更早的轮次不在记录里）、或者看不出来的，只能给原始值
                out[rid] = (u, 1 if a.get('res') or (not a.get('sid') and a.get('th')) else 0)
            else:
                d = [None if x is None or y is None else x - y for x, y in zip(u, prev)]
                bad = any(v is not None and v < 0 for v in d) or any(x is not None and v is None for x, v in zip(u, d))
                out[rid] = (u, 1) if bad else (d, 2 if gap else 0)
            prev, gap = u, False
    return out


def _stats_assemble(rows, aux, skipped):
    """把各条记录的统计拼成 COUNCIL_STATS：项目、话题（带条数）、token 增量、时间范围。rows 新到旧，不改动它们（缓存里的原件）。"""
    projs, topics, kinds, states = {}, {}, {}, {}
    for r in rows:
        a = aux.get(r['i']) or {}
        t = r.get('t') or None
        for table, key, extra in ((projs, a.get('pk'), None), (topics, a.get('th'), a.get('tn'))):
            if not key:
                continue
            x = table.get(key)
            if x is None:   # 第一次碰到的是最新的一条：话题名用它的
                if table is projs:
                    app, _, title = key.partition('|')
                    x = table[key] = {'key': key, 'app': app, 'title': title, 'n': 0, 'first': t, 'last': t}
                else:
                    x = table[key] = {'key': key, 'name': extra or key, 'n': 0, 'first': t, 'last': t}
            x['n'] += 1
            if t and (not x['first'] or t < x['first']):
                x['first'] = t
            if t and (not x['last'] or t > x['last']):
                x['last'] = t
        kinds[r.get('k')] = kinds.get(r.get('k'), 0) + 1
        states[r.get('s')] = states.get(r.get('s'), 0) + 1
    plist = sorted(projs.values(), key=lambda x: x['last'] or '', reverse=True)
    tlist = sorted(topics.values(), key=lambda x: x['last'] or '', reverse=True)
    pidx = {x['key']: i for i, x in enumerate(plist)}
    tidx = {x['key']: i for i, x in enumerate(tlist)}
    tokens = _stats_tokens(rows, aux)
    recs = []
    for r in rows:
        a = aux.get(r['i']) or {}
        o = dict(r)
        if a.get('pk') in pidx:
            o['p'] = pidx[a['pk']]
            if a.get('ow') and a['ow'] != plist[o['p']]['title']:
                o['w'] = a['ow']
        if a.get('th') in tidx:
            o['tp'] = tidx[a['th']]
        if r['i'] in tokens:
            o['tk'], tf = tokens[r['i']]
            if tf:
                o['tf'] = tf
        recs.append(o)
    times = [r['t'] for r in rows if r.get('t')]
    return {'schema': STATS_V, 'version': VERSION, 'generated': now(), 'range': [min(times), max(times)] if times else None,
            'counts': {'total': len(rows), 'skipped': skipped, 'kind': kinds, 'state': states},
            'projects': plist, 'topics': tlist, 'codes': STATS_CODES, 'records': recs}


_HANDOFF_MEM = {}   # 话题流水目录 -> (签名, 这个话题里的 Muse 交接)；只有 live.json 变了才重读


_STATS_UNREAD = object()   # 读失败的标记：和「读到了、里面没有交接」分开，读失败不缓存


def _stats_topic_handoffs(info, key, flow_items):
    """从话题 json 的 handoffs（交给 muse 的）和 notes（带回的、失败说明）取交接：不受流水只留 40 条的限制，也不会把带回记到别的交接上。
    没有话题文件或里面没有交接时返回 None（改用流水里的）。"""
    notes = [n for n in info.get('notes') or [] if isinstance(n, dict)]
    by_rid = {n['request_id']: n for n in notes if isinstance(n.get('request_id'), str)}
    out = []
    for h in info.get('handoffs') or []:
        if not (isinstance(h, dict) and h.get('to') == 'muse' and isinstance(h.get('id'), str)):
            continue
        start = _ts(h.get('at'))
        if start is None:
            continue
        who = h.get('from') if isinstance(h.get('from'), str) else ''
        if not who:   # 旧记录没写是谁交的：用流水里时间最近的那条
            near = min(flow_items, key=lambda x: abs(x['s'] - start), default=None)
            who = near['f'] if near and abs(near['s'] - start) <= 5 else ''
        item = {'i': h['id'], 'k': key, 'f': who, 's': int(start), 'r': None}
        done, bad = by_rid.get('muse-' + h['id']), by_rid.get('muse-fail-' + h['id'])
        if done and _ts(done.get('at')) is not None:
            item['r'] = int(_ts(done['at']))
        elif bad and _ts(bad.get('at')) is not None:
            item.update(x='failed', z=int(_ts(bad['at'])))   # 没带回成：有结局，别一直画成进行中
        out.append(item)
    manual = sorted((n for n in notes if n.get('engine') == 'muse' and not str(n.get('request_id') or '').startswith('muse-')),
                    key=lambda n: str(n.get('at') or ''))
    for n in manual:   # 用户手动带回的：给最早还开着的那一份
        when = _ts(n.get('at'))
        target = next((x for x in sorted(out, key=lambda x: x['s']) if x['r'] is None and 'x' not in x and when is not None and x['s'] <= when), None)
        if target:
            target['r'] = int(when)
    return sorted(out, key=lambda x: (x['s'], x['i'])) if out else None


def _stats_handoffs(rec_dir):
    """面板统计里的 Muse 交接：[{i, k: 话题键, n: 话题名, f: 交出方, s: 交出时间, r: 带回时间或 None, x: 'failed'（没带回成）}]，按时间。
    读话题流水（会商记录\\topic-*\\live.json）里的 handoff / return 事件；再用话题 json 的 handoffs 和 notes 校正（流水只留 40 条）。
    先看文件签名，没变就用缓存；读不出来的不缓存、沿用上次的；一个话题出错不影响别的。没用过 Muse 就是空列表（调用方据此不加字段）。"""
    out, seen = [], set()
    try:
        entries = [e for e in os.scandir(rec_dir) if e.name.startswith('topic-') and e.is_dir(follow_symlinks=False)]
    except OSError:
        return out
    for e in entries:
        path = os.path.join(e.path, 'live.json')
        key = e.name[len('topic-'):]
        tpath = os.path.join(TOPIC_DIR, key + '.json')
        try:
            st = os.stat(path)
        except OSError:
            continue
        sig = (st.st_mtime_ns, st.st_size, _sig(tpath)[0])
        hit = _HANDOFF_MEM.get(e.path)
        if hit and hit[0] == sig:
            items = hit[1]
        else:
            data = rjson(path, _STATS_UNREAD)
            if data is _STATS_UNREAD:   # 一时读不出来（被占用）：这次沿用上次的，不当成「没有交接」缓存下来
                out.extend(hit[1] if hit else [])
                seen.add(e.path)
                continue
            items = []
            try:
                flow = data.get('flow') if isinstance(data, dict) else None
                if isinstance(flow, list):
                    open_ids = []
                    for ev in flow:
                        if not isinstance(ev, dict) or type(ev.get('t')) not in (int, float):
                            continue
                        if ev.get('k') == 'handoff' and ev.get('to') == 'muse':
                            items.append({'i': str(ev.get('id') or ''), 'k': key, 'f': str(ev.get('from') or ''), 's': int(ev['t']), 'r': None})
                            open_ids.append(items[-1])
                        elif ev.get('k') == 'return' and ev.get('from') == 'muse' and open_ids:
                            want = next((x for x in open_ids if x['i'] == ev.get('handoff_id')), open_ids[0])
                            want['r'] = int(ev['t'])
                            open_ids.remove(want)
                if items:
                    raw = rjson(tpath) if sig[2] is not None else None
                    info = _topic_info(raw)
                    exact = _stats_topic_handoffs(info, key, items) if info else None
                    if exact and len(exact) >= len(items):
                        items = exact
                    name = raw.get('name') if isinstance(raw, dict) else None
                    for x in items:
                        x['n'] = name if isinstance(name, str) and name else key
            except Exception:   # 这个话题的数据有问题：只少它自己
                items = []
            if len(_HANDOFF_MEM) > 2000:
                _HANDOFF_MEM.clear()
            _HANDOFF_MEM[e.path] = (sig, items)
        out.extend(items)
        seen.add(e.path)
    for k in [k for k in _HANDOFF_MEM if k not in seen]:
        _HANDOFF_MEM.pop(k, None)
    return sorted(out, key=lambda x: (x['s'], x['i']))


def _stats_cache_load(path, root):
    sig = _sig(path)[0]
    hit = _STATS_MEM.get(path)
    data = hit[1] if hit and sig is not None and hit[0] == sig else rjson(path)
    if not (isinstance(data, dict) and data.get('v') == STATS_V and data.get('root') == root and isinstance(data.get('recs'), dict)):
        data = {'v': STATS_V, 'root': root, 'recs': {}}
    return data


def _stats_write(path, data):
    """写 面板统计.js；内容（不算 generated）没变就不重写。返回是否写了文件。"""
    text = 'window.COUNCIL_STATS = ' + json.dumps(data, ensure_ascii=False, separators=(',', ':')) + ';\n'
    same = lambda t: re.sub(r'"generated":"[^"]*"', '', t, count=1)
    key = os.path.normcase(os.path.abspath(path))
    sig = _sig(path)[0]
    hit = _STATS_LAST.get(key)
    if hit and hit[0] == sig and sig is not None:
        old = hit[1]
    else:
        try:
            old = same(_old_panel_script(path, 'window.COUNCIL_STATS'))
        except ValueError:   # 文件坏了（不是 UTF-8）：重写
            old = None
    if same(text) == old:
        _STATS_LAST[key] = (sig, old)
        return False
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if not _publish_script(path, text):
        raise OSError(path)
    _STATS_LAST[key] = (_sig(path)[0], same(text))
    return True


def _stats_topic_keys(data_root):
    path = os.path.join(data_root, '面板索引.js')
    if _within(path, data_root):
        try:
            raw = _read(path)
            lhs, _, body = raw.partition('=')
            idx = json.loads(body.strip().removesuffix(';')) if lhs.strip() == 'window.COUNCIL_INDEX' else None
            if isinstance(idx, dict):
                keys = {t['name']: t['key'] for t in idx.get('topics') or [] if isinstance(t, dict)
                        and isinstance(t.get('name'), str) and isinstance(t.get('key'), str) and t['key']}
                for r in idx.get('records') or []:
                    if isinstance(r, dict) and all(isinstance(r.get(k), str) and r[k] for k in ('id', 'thread', 'thread_key')):
                        keys[(r['id'], r['thread'])] = r['thread_key']
                return keys
        except (ValueError, OSError, TypeError):
            pass
    return {}


def build_stats(rec_dir=None, out=True, cache=None, cfg=None, *, memory_cache=None):
    """面板统计（格式见上面的说明）：返回 COUNCIL_STATS 字典。
    rec_dir：会商记录文件夹，默认 REC_DIR；只读，绝不往里写。out=True 写 面板统计.js（内容没变不重写），也可以给一个路径，
    False 不写文件。cache：解析缓存文件，默认 workspace\\面板统计缓存.json；False 不用缓存（全部重读）。"""
    rec_dir = os.path.abspath(rec_dir or REC_DIR)
    out = PANEL_STATS if out is True else (out or None)
    cache = STATS_CACHE if cache is None else (cache or None)
    for p in (out, cache):
        if p and (_within(p, rec_dir) or os.path.normcase(os.path.abspath(p)) == os.path.normcase(rec_dir)):
            raise CouncilError(f'面板统计不能写进会商记录文件夹：{p}')
    if cfg is None:
        try:
            cfg = load_cfg()
        except CouncilError:
            cfg = json.loads(json.dumps(DEFAULTS))
    with _STATS_LOCK:
        root = os.path.normcase(rec_dir)
        store = _stats_cache_load(cache, root) if cache else {'v': STATS_V, 'root': root, 'recs': {}}
        if memory_cache is not None:
            if memory_cache.get('root') != root:
                memory_cache.clear()
                memory_cache.update(root=root, recs={})
            store = memory_cache
        recs = store['recs']
        data_root = os.path.dirname(rec_dir)
        physical_root = os.path.realpath(rec_dir)
        names = _record_names(rec_dir, contained=True) if _within(rec_dir, data_root) else []
        topic_keys = _stats_topic_keys(data_root)
        topics = os.path.join(data_root, '话题')
        rows, aux, skipped, dirty = [], {}, 0, False
        for n in names:
            d = os.path.join(physical_root, n)
            hit = recs.get(n)
            try:
                sig = _stats_sigs(d)
                if hit and hit.get('sig') == sig and (hit.get('row') or {}).get('s') in ('done', 'error', 'stopped'):
                    row, a = hit['row'], hit.get('aux') or {}
                else:   # 新的、文件变了的、还在进行中的（要重新判断是否已中断）：重新读
                    row, a = stats_record(d, cfg)
            except Exception:   # 文件夹刚被删掉、文件格式怪：这一条跳过，不影响别的
                row = a = None
            if row is None:
                skipped += 1
                dirty = recs.pop(n, None) is not None or dirty
                continue
            if row.get('s') in ('done', 'error', 'stopped') and (hit is None or hit.get('row') is not row):   # 还在进行的下次总要重读，不存
                entry = {'sig': sig, 'row': row, 'aux': a}
                if entry != hit:
                    recs[n] = entry
                    dirty = True
            name = a.get('tn')
            if name and name not in topic_keys and (n, name) not in topic_keys and _within(topics, data_root):
                try:
                    topic_keys[name] = thread_key(name, _topic_root(topics))
                except Exception:   # 旧话题被占用时保留记录，下一次构建再核对归属。
                    topic_keys[name] = None
            rows.append(row)
            aux[n] = dict(a, th=topic_keys.get((n, name), topic_keys.get(name)))
        alive = set(names)
        for n in [n for n in recs if n not in alive]:   # 删掉的记录不再占缓存
            recs.pop(n)
            dirty = True
        data = _stats_assemble(rows, aux, skipped)
        handoffs = _stats_handoffs(physical_root)
        if handoffs:
            data['handoffs'] = handoffs   # 没用过 Muse 就没有这个字段，输出和以前逐字节一样
        if cache and dirty:
            os.makedirs(os.path.dirname(os.path.abspath(cache)), exist_ok=True)
            if write_atomic(cache, json.dumps(store, ensure_ascii=False, separators=(',', ':'))):
                _STATS_MEM[cache] = (_sig(cache)[0], store)
            else:
                _STATS_MEM.pop(cache, None)   # 没写成：下次从硬盘重读，变了的记录会再算一遍、再写
        elif cache:
            _STATS_MEM[cache] = (_sig(cache)[0], store)
        if out:
            _stats_write(out, data)
    return data


def stats_after_index(wrote):
    """GET 首次请求和索引发布共用一次生成；失败后即使索引没变也重试。"""
    with _STATS_PUBLISH_LOCK:
        retry = _STATS_PUBLISHED.get(PANEL_STATS)
        if retry == 0 and not wrote and os.path.isfile(PANEL_STATS):
            return True
        if retry and time.monotonic() < retry:
            return False
        try:
            build_stats()
            _STATS_PUBLISHED[PANEL_STATS] = 0
            return True
        except Exception:
            _STATS_PUBLISHED[PANEL_STATS] = time.monotonic() + 2
            try:
                os.makedirs(WORK_DIR, exist_ok=True)
                if os.path.exists(STATS_LOG) and os.path.getsize(STATS_LOG) > 256 * 1024:
                    os.replace(STATS_LOG, STATS_LOG + '.old')
                append(STATS_LOG, f'[{now()}] 面板统计.js\n{traceback.format_exc()}\n')
            except OSError:
                pass
            return False


# ---------------------------------------------------------------- 窗口身份：面板按"哪个窗口发起的"区分颜色
_TITLE_CACHE = {}


def desktop_session_title(sid):
    """Claude 桌面端里这个会话的标题（就是侧栏里看到的名字）。sid 来自环境变量 CLAUDE_CODE_HOST_SESSION_ID；只取 title 一项。"""
    if not sid or not re.fullmatch(r'[\w-]{6,80}', sid):
        return ''
    hit = _TITLE_CACHE.get(sid)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    local, roam, title = os.environ.get('LOCALAPPDATA', ''), os.environ.get('APPDATA', ''), ''
    for pat in (os.path.join(local, 'Claude-Data', '*', 'claude-code-sessions', '*', '*', sid + '.json'),
                os.path.join(local, 'Packages', 'Claude_*', 'LocalCache', 'Roaming', 'Claude', 'claude-code-sessions', '*', '*', sid + '.json'),
                os.path.join(roam, 'Claude', 'claude-code-sessions', '*', '*', sid + '.json')):
        for f in glob.glob(pat):
            title = re.sub(r'\s+', ' ', str((rjson(f, {}) or {}).get('title') or '')).strip()
            if title:
                break
        if title:
            break
    _TITLE_CACHE[sid] = (time.time(), title)
    return title


ORIGIN_V = 2   # make_origin 从 v2.2 起写上 v=2：发起时已经查过 Claude 桌面端的会话号，回填不再改写它（见 _weak_origin）


def make_origin(app, window=None, sid=None, cwd=None):
    """发起会商的窗口：app（Claude Code / Codex / 终端……）、title（窗口名）、id（同一个窗口的记录用同一种颜色）。
    窗口名依次取：Claude 桌面端的会话标题 → 调用方自己报的名字 → 所在文件夹名。"""
    cwd = cwd or os.getcwd()
    folder = os.path.basename(os.path.normpath(cwd)) or cwd
    if re.search(r'AppData|Program Files|Windows\\System32', cwd, re.I):
        folder = ''   # 应用自己的安装目录（例如桌面端聊天）没有意义，用应用名
    title = desktop_session_title(sid) or re.sub(r'\s+', ' ', str(window or '')).strip()[:40] or folder or app
    return {'app': app, 'title': title[:60], 'id': (sid or f'{app}·{title}')[:120], 'folder': folder,
            'cwd': os.path.abspath(cwd), 'v': ORIGIN_V}


def cli_origin(source):
    """终端里发起的会商：在 Claude 桌面端某个窗口的终端里运行时（环境变量里有那个窗口的会话号），就算那个窗口发起的，
    和它用 MCP 工具发起的会商归在同一个项目里；普通终端里运行时仍是"终端 + 所在文件夹名"。"""
    sid = os.environ.get('CLAUDE_CODE_HOST_SESSION_ID') or None
    app = 'Claude Code' if source == '终端' and desktop_session_title(sid) else source
    return make_origin(app, sid=sid)


_FORK_RE = re.compile(r'\s*[（(]\s*(?:fork|分支)(?:\s*\d+)?\s*[）)]\s*$', re.I)


def project_key(origin):
    """项目键：发起窗口的"应用|标题"。标题空白合一，并去掉结尾的分支标记（"X (fork)""X（分支 2）"都算 X），
    所以一个窗口和它的分支归在同一个项目里。面板前端用同一个规则分组。"""
    o = origin if isinstance(origin, dict) else {}
    app = str(o.get('app') or '终端').strip() or '终端'
    t = re.sub(r'\s+', ' ', str(o.get('title') or '')).strip()
    while True:
        t2 = _FORK_RE.sub('', t)
        if t2 == t:
            break
        t = t2
    return f'{app}|{t.strip() or app}'


# ---------------------------------------------------------------- 发起窗口回填：旧记录没有 origin，就从各窗口自己的对话记录里找是谁发起的
# 发起会商的窗口一定会在自己的对话记录里看到编号（工具返回"编号：…"）。同一个编号可能出现在好几个窗口（后来有人
# council list、读面板数据），取"出现时间 ≥ 记录创建时间−1 分钟且最早"的那个；创建 2 小时后才第一次出现的不算。
# 一行里出现超过 5 个编号的（列表、面板数据、目录清单）也不算。对话记录很大（几个 GB），按块读、按字节找，不整个读进内存。
CLAUDE_PROJECTS = os.path.join(os.path.expanduser('~'), '.claude', 'projects')   # Claude 桌面端 / Claude Code 的对话记录
REC_ID_RE = re.compile(r'^\d{8}-\d{6}-[问辩]-')                 # 记录编号（文件夹名）的开头
_ID_MARKS = ('-问-'.encode('utf-8'), '-辩-'.encode('utf-8'))   # 编号"日期-时间-问/辩-题目"中间这一段
_ID_HEAD = re.compile(rb'\d{8}-\d{6}')
_ISO_RE = re.compile(r'(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d)(?:[.,](\d+))?\s*(Z|[+-]\d\d:?\d\d)?')
_SCAN = {}                        # 对话文件 → {size, mtime, pos, hits}：面板服务里增量回填时，每个文件只读新追加的部分
_BACKFILL_LOCK = threading.Lock()
MAX_DELAY = 7200                  # 发起的窗口几秒到几十分钟内就会看到编号；创建 2 小时后才第一次出现的，是别的窗口后来查看，不算
WEAK_DELAY = 2700                 # 补全旧版 origin 时更严：编号必须在记录创建后 45 分钟内出现在那个窗口里


def _iso_epoch(s):
    """ISO 时间（对话记录的 timestamp，一般是带 Z 的 UTC）→ 时间戳；没写时区的按本机时间。"""
    m = _ISO_RE.match(str(s or '').strip())
    if not m:
        return None
    y, mo, d, h, mi, se = (int(x) for x in m.groups()[:6])
    frac = float('0.' + m.group(7)) if m.group(7) else 0.0
    tz = m.group(8)
    try:
        if not tz:
            return time.mktime((y, mo, d, h, mi, se, 0, 0, -1)) + frac
        off = 0 if tz == 'Z' else (1 if tz[0] == '+' else -1) * (int(tz[1:3]) * 60 + int(tz[-2:])) * 60
        return dt.datetime(y, mo, d, h, mi, se, tzinfo=dt.timezone.utc).timestamp() - off + frac
    except (ValueError, OverflowError):
        return None


def _rec_epoch(rid):
    """记录编号开头的创建时间（本机时间）→ 时间戳。"""
    try:
        return time.mktime(_local_time_parts(rid[:15], '%Y%m%d-%H%M%S'))
    except (ValueError, OverflowError):
        return None


def _line_time(line):
    """对话记录里一行的时间（顶层的 timestamp 字段）。"""
    ts = None
    if len(line) < (4 << 20):
        try:
            j = json.loads(line)
            ts = j.get('timestamp') if isinstance(j, dict) else None
        except ValueError:
            pass
    if not isinstance(ts, str):
        m = re.search(rb'"timestamp"\s*:\s*"([^"]{10,40})"', line)
        ts = m.group(1).decode('ascii', 'replace') if m else None
    return _iso_epoch(ts) if ts else None


def _scan_line(line, hits):
    found = {}
    for mark in _ID_MARKS:
        i = line.find(mark)
        while i >= 0:
            if i >= 15 and _ID_HEAD.fullmatch(line, i - 15, i):
                key = line[i - 15:i + len(mark) - 1].decode('utf-8', 'replace')        # 20261105-101530-问
                tail = line[i + len(mark):i + len(mark) + 120].decode('utf-8', 'ignore')[:32]
                found.setdefault(key, set()).add(tail)
            i = line.find(mark, i + 1)
    if not found or len(found) > 5:   # 一行里编号太多：是列表、面板数据，不是发起
        return
    t = _line_time(line)
    if t:
        hits.append((t, tuple((k, tuple(v)) for k, v in found.items())))


def _scan_block(block, hits):
    """在一段完整的行里找提到记录编号的行；每行只处理一次，按在文件里的先后。"""
    spans = {}   # 行首 → 行尾
    for mark in _ID_MARKS:
        i = block.find(mark)
        while i >= 0:
            nxt = i + 1
            if i >= 15 and _ID_HEAD.fullmatch(block, i - 15, i):
                b = block.find(b'\n', i)
                b = len(block) if b < 0 else b
                spans.setdefault(block.rfind(b'\n', 0, i) + 1, b)
                nxt = b
            i = block.find(mark, nxt)
    for a in sorted(spans):
        _scan_line(block[a:spans[a]], hits)


def _scan_file(path, start=0):
    """从 start 字节开始扫描对话文件，返回 (提及, 读到的位置)。只处理完整的行：最后一行还没写完就留到下次。"""
    hits, pos, rest = [], start, b''
    with open(path, 'rb') as f:
        f.seek(start)
        while True:
            chunk = f.read(8 << 20)
            if not chunk:
                break
            buf = rest + chunk if rest else chunk
            cut = buf.rfind(b'\n') + 1
            if cut:
                _scan_block(buf[:cut], hits)
                pos += cut
            rest = buf[cut:]
    return hits, pos


def _file_mentions(path, stats):
    """这个对话文件里提到记录编号的行：[(时间戳, ((编号前缀, (后面的文字, …)), …))]。结果按文件缓存，文件变长了只读新增部分。"""
    try:
        st = os.stat(path)
    except OSError:
        return []
    c = _SCAN.get(path)
    if c and c['size'] == st.st_size and c['mtime'] == st.st_mtime_ns:
        return c['hits']
    start, old = (c['pos'], c['hits']) if c and st.st_size >= c['pos'] else (0, [])
    try:
        new, pos = _scan_file(path, start)
    except OSError:
        return old
    stats['bytes_read'] += max(0, pos - start)
    stats['files_read'] += 1
    hits = old + new
    _SCAN[path] = {'size': st.st_size, 'mtime': st.st_mtime_ns, 'pos': pos, 'hits': hits}
    return hits


def _desktop_sessions():
    """Claude 桌面端的会话：{cliSessionId: {sid（local_…）, title, cwd, created}}。只读这几项。"""
    local, roam = os.environ.get('LOCALAPPDATA', ''), os.environ.get('APPDATA', '')
    out = {}
    for pat in (os.path.join(local, 'Claude-Data', '*', 'claude-code-sessions', '*', '*', 'local_*.json'),
                os.path.join(local, 'Packages', 'Claude_*', 'LocalCache', 'Roaming', 'Claude', 'claude-code-sessions', '*', '*',
                             'local_*.json'),
                os.path.join(roam, 'Claude', 'claude-code-sessions', '*', '*', 'local_*.json')):
        for f in glob.glob(pat):
            j = rjson(f)
            if j is None:   # 桌面端可能正在写这个文件：稍等再读一次
                time.sleep(0.1)
                j = rjson(f)
            j = j if isinstance(j, dict) else {}
            cid = str(j.get('cliSessionId') or '').lower()
            if not cid:
                continue
            created = j.get('createdAt') if isinstance(j.get('createdAt'), (int, float)) else 0
            info = {'sid': str(j.get('sessionId') or os.path.basename(f)[:-5]),
                    'title': re.sub(r'\s+', ' ', str(j.get('title') or '')).strip(), 'cwd': str(j.get('cwd') or ''),
                    'created': created / 1000}
            if cid not in out or (info['created'] and info['created'] < (out[cid]['created'] or 9e18)):
                out[cid] = info
    return out


def _claude_files(since=0):
    """Claude 的对话文件：[(路径, cliSessionId)]。子代理（会话文件夹里 subagents 下的）算在发起它的主会话头上。"""
    out = []
    if not os.path.isdir(CLAUDE_PROJECTS):
        return out
    for proj in os.scandir(CLAUDE_PROJECTS):
        try:
            if not proj.is_dir():
                continue
            for e in os.scandir(proj.path):
                if e.is_file() and e.name.endswith('.jsonl'):
                    if e.stat().st_mtime >= since:
                        out.append((e.path, e.name[:-6].lower()))
                elif e.is_dir() and re.fullmatch(r'[0-9a-fA-F-]{36}', e.name):
                    for root, _dirs, files in os.walk(os.path.join(e.path, 'subagents')):
                        for f in files:
                            p = os.path.join(root, f)
                            if f.endswith('.jsonl') and os.path.getmtime(p) >= since:
                                out.append((p, e.name.lower()))
        except OSError:
            continue
    return out


def _head_json_str(path, key, limit=256 * 1024):
    """读文件开头一段，取第一个 "key": "…" 的值（不解析整行）。"""
    try:
        with open(path, 'rb') as f:
            head = f.read(limit)
        m = re.search(rb'"' + key.encode() + rb'"\s*:\s*"((?:[^"\\]|\\.)*)"', head)
        return json.loads(b'"' + m.group(1) + b'"') if m else ''
    except (OSError, ValueError):
        return ''


def _clean_cwd(p):
    return re.sub(r'^\\\\\?\\', '', str(p or ''))


def _council_own(cwd):
    """会商台自己开的会话（模型在 会商台\\窗口\\…、会商台\\workspace 里干活），不是用户的窗口。"""
    cwd = _clean_cwd(cwd)
    if not cwd:
        return False
    same = lambda a, b: os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    return any(_within(cwd, r) or same(cwd, r) for r in (WIN_DIR, WORK_DIR))


def _codex_threads():
    """Codex 的线程：{线程号: {name, cwd, parent, created, guardian}}。读 Codex 自己的 state_*.sqlite（只读）和 session_index.jsonl。"""
    out = {}
    for db in glob.glob(os.path.join(glob.escape(codex_home()), 'state_*.sqlite')):
        try:
            import sqlite3
            con = sqlite3.connect('file:' + urllib.parse.quote(db.replace('\\', '/'), safe='/:') + '?mode=ro', uri=True, timeout=3)
            try:
                for tid, name, cwd, src, tsrc, created in con.execute(
                        'select id, name, cwd, source, thread_source, created_at_ms from threads'):
                    parent = None
                    try:
                        parent = ((json.loads(src) or {}).get('subagent') or {}).get('thread_spawn', {}).get('parent_thread_id')
                    except (ValueError, TypeError, AttributeError):
                        pass
                    out[str(tid).lower()] = {'name': re.sub(r'\s+', ' ', str(name or '')).strip(), 'cwd': _clean_cwd(cwd),
                                             'parent': str(parent).lower() if parent else None,
                                             'created': (created or 0) / 1000 if isinstance(created, (int, float)) else 0,
                                             'guardian': 'guardian' in str(src or '') or 'guardian' in str(tsrc or '')}
                for p, c in con.execute('select parent_thread_id, child_thread_id from thread_spawn_edges'):
                    t = out.get(str(c).lower())
                    if t is not None and not t['parent'] and p:
                        t['parent'] = str(p).lower()
            finally:
                con.close()
        except Exception:
            continue
    try:
        with open(os.path.join(codex_home(), 'session_index.jsonl'), encoding='utf-8', errors='replace') as f:
            for ln in f:   # 线程名改过的话，后面的行是新名字
                try:
                    j = json.loads(ln)
                except ValueError:
                    continue
                tid, name = str(j.get('id') or '').lower(), re.sub(r'\s+', ' ', str(j.get('thread_name') or '')).strip()
                if tid and name:
                    t = out.setdefault(tid, {'name': '', 'cwd': '', 'parent': None, 'created': 0, 'guardian': False})
                    t['index_name'] = name
    except OSError:
        pass
    return out


def _codex_files(since=0):
    """Codex 的对话文件（含已归档的）：[(路径, 线程号)]。"""
    out = []
    for base in (os.path.join(codex_home(), 'sessions'), os.path.join(codex_home(), 'archived_sessions')):
        for root, _dirs, files in os.walk(base):
            for f in files:
                m = re.search(r'([0-9a-fA-F-]{36})\.jsonl$', f)
                if f.startswith('rollout-') and m:
                    p = os.path.join(root, f)
                    try:
                        if os.path.getmtime(p) >= since:
                            out.append((p, m.group(1).lower()))
                    except OSError:
                        pass
    return out


def _weak_origin(o):
    """旧版本进程写的 origin：从 Claude Code / 终端发起，却没有 Claude 桌面端的会话号（拿不到窗口标题，只有文件夹名）。
    带 v（v2.2 起的 make_origin 写的）不算：发起时已经查过会话号，查不到说明确实是普通终端等发起的，
    不能因为后来别的窗口提到这个编号（贴编号看结果、council status）就改成那个窗口。"""
    v = o.get('v') if isinstance(o, dict) else None
    return (isinstance(o, dict) and not o.get('backfilled') and not (isinstance(v, int) and v >= ORIGIN_V)
            and str(o.get('app') or '') in ('Claude Code', '终端') and not str(o.get('id') or '').startswith('local_'))


def _sessions_of_files(since):
    """[(路径, 会话键, 这个文件所属线程/会话的创建时间, 会话信息)]；会商台自己开的会话不算。"""
    out = []
    desk = _desktop_sessions()
    cwd_of = {}
    for p, cid in _claude_files(since):
        m = desk.get(cid)
        if m:
            cwd, created, title, oid = m['cwd'], m['created'], m['title'], m['sid']
        else:   # 不是桌面端的会话（或桌面端已经删了它）：用对话记录里的工作目录
            if cid not in cwd_of:
                main = [x for x in glob.glob(os.path.join(glob.escape(CLAUDE_PROJECTS), '*', glob.escape(cid) + '.jsonl'))]
                cwd_of[cid] = _head_json_str(main[0] if main else p, 'cwd')
            cwd, created, title, oid = cwd_of[cid], 0, '', ''
        if _council_own(cwd):
            continue
        folder = os.path.basename(os.path.normpath(cwd)) if cwd else ''
        title = title or folder or 'Claude Code'
        out.append((p, 'claude:' + cid, created, {'app': 'Claude Code', 'title': title[:60], 'id': (oid or f'Claude Code·{title}')[:120],
                                                  'folder': folder}))
    files = _codex_files(since)
    threads = _codex_threads() if files else {}
    for p, tid in files:
        t = threads.get(tid) or {}
        root, seen = tid, {tid}
        while (threads.get(root) or {}).get('parent') and threads[root]['parent'] not in seen and len(seen) < 10:
            root = threads[root]['parent']
            seen.add(root)
        r = threads.get(root) or {}
        if root == tid and t.get('guardian'):
            continue   # 审核用的子线程，找不到它属于哪个窗口
        cwd = r.get('cwd') or t.get('cwd') or _clean_cwd(_head_json_str(p, 'cwd'))
        if _council_own(cwd) or _council_own(t.get('cwd')):
            continue
        folder = os.path.basename(os.path.normpath(cwd)) if cwd else ''
        title = r.get('name') or r.get('index_name') or folder or 'Codex'
        out.append((p, 'codex:' + root, t.get('created') or 0,
                    {'app': 'Codex', 'title': title[:60], 'id': f'Codex·{title}'[:120], 'folder': folder}))
    return out


def backfill_origins(dry_run=False, since_hours=None):
    """给没有 origin 的记录补上"发起窗口"，写回 job.json（其余字段原样保留）；进行中的跳过。
    另外，旧版本进程写的不完整 origin（见 _weak_origin；v2.2 起写的带 v，不算）也在这里补成窗口标题，原来的放进
    origin.reported；这种必须在记录创建后 45 分钟内出现在那个窗口里才算。
    since_hours：只看这么多小时内创建的记录、只扫这段时间改过的对话文件（面板服务里每 5 分钟用它做增量回填）。
    返回统计：多少条能回填、按项目的分布、多少条找不到；written 只算真正写进去的（文件被占用没写成的记在 write_failed，
    下一轮再试）。dry_run=True 时只统计，不写入。"""
    if not _BACKFILL_LOCK.acquire(timeout=600):
        raise CouncilError('另一个回填正在进行。')
    try:
        t0 = time.time()
        cut = t0 - since_hours * 3600 if since_hours else 0
        names = _record_names()
        heads = {}
        for n in names:
            m = REC_ID_RE.match(n)
            if m:
                heads.setdefault(n[:17], []).append(n)
        cands, run_n, none_n, weak_n = {}, 0, 0, 0
        for n in names:
            c = _rec_epoch(n)
            if c is None or n[:17] not in heads or (cut and c < cut):
                continue
            job = rjson(os.path.join(REC_DIR, n, 'job.json'))
            if not isinstance(job, dict):
                continue
            o = job.get('origin')
            weak = _weak_origin(o)
            if isinstance(o, dict) and not weak:
                continue
            st = rjson(os.path.join(REC_DIR, n, 'status.json'), {}) or {}
            if st.get('state') in ('queued', 'running'):
                run_n += 1
                continue
            cands[n] = {'created': c, 'weak': weak, 'old': o if weak else None}
            weak_n += weak
            none_n += not weak
        stats = {'dry_run': bool(dry_run), 'since_hours': since_hours, 'records': len(names), 'candidates': len(cands),
                 'no_origin': none_n, 'weak_origin': weak_n, 'skipped_running': run_n, 'files': 0, 'files_read': 0,
                 'bytes_read': 0, 'found': 0, 'not_found': 0, 'written': 0, 'write_failed': 0, 'by_project': [], 'missing': [],
                 'assign': {}}
        if cands:
            want = {n[:17] for n in cands}
            files = _sessions_of_files(cut - 3600 if cut else 0)
            stats['files'] = len(files)
            seen_paths, found_at = set(), {}
            for p, skey, created, info in files:
                seen_paths.add(p)
                for t, pairs in _file_mentions(p, stats):
                    if created and t < created - 60:
                        continue   # 分支 / 续接时从原会话复制过来的旧内容，不是在这个窗口里发生的
                    for key, tails in pairs:
                        if key in want:
                            found_at.setdefault(key, []).append((t, created or 9e18, skey, tails, info))
            if since_hours:   # 面板服务里：不再扫描的文件不用再占着缓存
                for p in [p for p in list(_SCAN) if p not in seen_paths]:
                    _SCAN.pop(p, None)
            assign = {}
            for n, c in cands.items():
                rest, best = n[18:], None
                for t, created, skey, tails, info in found_at.get(n[:17], ()):
                    if len(heads[n[:17]]) > 1 and not any(x.startswith(rest[:32]) for x in tails):
                        continue   # 同一秒有两条同类记录：要看后面的题目
                    if not c['created'] - 60 <= t <= c['created'] + (WEAK_DELAY if c['weak'] else MAX_DELAY):
                        continue
                    if c['weak'] and c['old'].get('app') == 'Claude Code' and not skey.startswith('claude:'):
                        continue
                    # 同一时刻出现在两个文件里（同一段对话的两份拷贝）：优先有窗口标题的（桌面端会话、有名字的 Codex 线程）
                    rank = 0 if (skey.startswith('codex:') or str(info.get('id', '')).startswith('local_')) else 1
                    k = (t, rank, created, skey)
                    if best is None or k < best[0]:
                        best = (k, info)
                if best:
                    assign[n] = dict(best[1], backfilled=True)
            stats['found'], stats['not_found'] = len(assign), len(cands) - len(assign)
            stats['by_project'] = sorted(collections.Counter(project_key(o) for o in assign.values()).items(),
                                         key=lambda x: (-x[1], x[0]))
            stats['missing'] = sorted(n for n in cands if n not in assign)
            stats['assign'] = {n: project_key(o) for n, o in sorted(assign.items())}
            if not dry_run:
                for n, o in assign.items():
                    path = os.path.join(REC_DIR, n, 'job.json')
                    job = rjson(path)
                    if not isinstance(job, dict):
                        continue
                    cur = job.get('origin')
                    if isinstance(cur, dict) and not _weak_origin(cur):
                        continue   # 这期间已经有了完整的 origin
                    if isinstance(cur, dict):
                        o = dict(o, reported={k: cur.get(k) for k in ('app', 'title', 'id') if cur.get(k)})
                    job['origin'] = o
                    if wjson(path, job):
                        stats['written'] += 1
                    else:
                        stats['write_failed'] += 1   # job.json 正被占用：这次没写成，下一轮再试
        stats['seconds'] = round(time.time() - t0, 1)
        return stats
    finally:
        _BACKFILL_LOCK.release()


def backfill_text(r):
    """council backfill 的输出。"""
    heading = ui_text('[Roundbench] 回填发起窗口', '[Roundbench] Backfill source windows', '[라운드벤치] 요청 창 복원')
    if r.get('dry_run'):
        heading += ui_text('（试运行，没有写入）', ' (dry run)', ' (미리보기)')
    lines = [heading,
             f'记录 {r["records"]} 条；要找发起窗口的 {r["candidates"]} 条（没有 origin {r["no_origin"]} 条，'
             f'旧版本写的不完整 origin {r["weak_origin"]} 条）；进行中跳过 {r["skipped_running"]} 条',
             f'对话文件 {r["files"]} 个，这次读了 {r["files_read"]} 个、{r["bytes_read"] / 1e9:.2f} GB，用时 {r.get("seconds")} 秒',
             f'找到 {r["found"]} 条，找不到 {r["not_found"]} 条' + ('' if r.get('dry_run') else f'；已写入 {r["written"]} 条')
             + (f'；{r["write_failed"]} 条文件被占用、没写成（再运行一次即可）' if r.get('write_failed') else '')]
    if r.get('by_project'):
        lines.append('按项目（发起窗口）：')
        lines += [f'  {v:>4}  {k}' for k, v in r['by_project']]
    if r.get('missing'):
        lines.append(f'找不到的（{len(r["missing"])} 条，最多列 30 条）：')
        lines += ['  ' + x for x in r['missing'][:30]]
    return '\n'.join(lines)


# ---------------------------------------------------------------- Claude 实时额度（会商台登录的那个账号）
def claude_live_usage(force=False):
    """会商台登录的 Claude 账号的实时用量（和 Claude Code 里 /usage 是同一个来源）。
    登录令牌只在内存里用来发这一个请求，不打印、不另存；缓存里只有百分比和重置时间。最多每 3 分钟查一次。"""
    ps = _aux_object(PANEL_STATE)
    old = ps.get('claude_live') if isinstance(ps.get('claude_live'), dict) else None
    if not force and old and time.time() - old.get('ts', 0) < 180:
        return old
    info, tok, scope = {'ts': time.time(), 'checked': now()}, None, None
    try:
        directory = claude_config_dir()
        scope = _claude_quota_scope(directory)
        o = (rjson(os.path.join(directory, '.credentials.json'), {}) or {}).get('claudeAiOauth') or {}
        tok = o.get('accessToken')
        if not tok:
            info['error'] = 'not_logged_in'
        elif (o.get('expiresAt') or 0) / 1000 < time.time() + 30:
            info['error'] = 'expired'   # 下一次用 Claude 时命令行会自动续期，之后这里就又能读到
        else:
            from urllib import request
            req = request.Request('https://api.anthropic.com/api/oauth/usage', headers={
                'Authorization': 'Bearer ' + tok, 'anthropic-beta': 'oauth-2025-04-20', 'Accept': 'application/json',
                'User-Agent': 'ai-council/' + VERSION})
            with request.urlopen(req, timeout=12) as r:
                j = json.loads(r.read().decode('utf-8', 'replace'))

            def win(x):
                if isinstance(x, dict) and isinstance(x.get('utilization'), (int, float)):
                    return {'used': max(0, min(100, x['utilization'])), 'resets_at': x.get('resets_at')}
                return None
            info.update(five_hour=win(j.get('five_hour')), seven_day=win(j.get('seven_day')),
                        plan=o.get('subscriptionType'), fetched=now(), fetched_ts=time.time())
            if scope and scope == _claude_quota_scope(directory):
                info['scope'] = scope
            account = j.get('account_id') or o.get('accountId')
            if isinstance(account, str):
                info['account_id'] = account
            for key, raw in j.items():
                if key.startswith('seven_day_') and (window := win(raw)):
                    info[key] = window
    except urllib.error.HTTPError as e:
        info['error'] = 'expired' if e.code in (401, 403) else f'HTTP {e.code}'
    except Exception as e:
        info['error'] = type(e).__name__
    finally:
        tok = None
    # 退出了登录、换了账号：上一个账号的数不能再当成现在的
    if (info.get('error') and old and old.get('fetched') and info['error'] != 'not_logged_in'
            and not (scope and old.get('scope') and old['scope'] != scope)):   # 这次没读到：保留上一次读到的数，并注明时间
        # stale＝这些数是 fetched 那一刻的旧读数（例如登录凭据过期、几小时没刷新），面板要标"旧"，不能当成现在的额度
        info = dict(old, error=info['error'], stale=True, ts=info['ts'], checked=info['checked'])
    try:
        with edit_panel_state() as ps:
            ps['claude_live'] = info
    except (CouncilError, OSError):
        pass
    return info


def claude_live_cached():
    """写面板数据时用：直接给缓存里的数；过期了请后台刷新，绝不让会商本身等网络。"""
    ps = _aux_object(PANEL_STATE)
    old = ps.get('claude_live') if isinstance(ps.get('claude_live'), dict) else None
    if _quota_due('claude', ps, time.time()):
        quota_refresh_request(('claude',))
    return old


# ---------------------------------------------------------------- 管理：占用空间、删除（默认移到回收站，可恢复）
SID_RE = re.compile(r'"(?:thread_id|session_id)"\s*:\s*"([0-9a-fA-F-]{36})"')


def path_size(p):
    if os.path.isfile(p):
        try:
            return os.path.getsize(p)
        except OSError:
            return 0
    total = 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def _within(p, root):
    p, root = os.path.normcase(os.path.realpath(p)), os.path.normcase(os.path.realpath(root))
    return p.startswith(root + os.sep)


def record_sessions(d, *, retained=False, scanned=False):
    """这条记录用到的 Codex / Claude 会话 [(engine, id)]：新记录写在 status.json 里，旧记录从调用日志里找。
    （一次性提问不留会话；Antigravity 的对话留在它自己的应用里，不在这里处理。）"""
    try:
        if scanned:   # 批量入口已核对根目录与直接子项（同 job_summary_cached），不再逐个文件做路径解析
            if os.path.normcase(os.path.dirname(d)) != os.path.normcase(os.path.abspath(REC_DIR)) or _is_reparse(os.lstat(d)):
                return None
            return _read_record_sessions(d, retained, lambda name: os.path.join(d, name))
        d = _panel_record_dir(d)
        return _read_record_sessions(d, retained, lambda name: record_file(d, name))
    except (CouncilError, OSError, ValueError, TypeError, AttributeError):
        return None   # 读不到的依赖不能当作空集合


def _read_record_sessions(d, retained, path):
    st = rjson(path('status.json'))
    job = rjson(path('job.json'))
    if not isinstance(st, dict) or not isinstance(job, dict) or job.get('kind') not in ('ask', 'debate'):
        return None
    if retained and not st.get('state'):
        return None
    sessions = st.get('sessions', [])
    if not isinstance(sessions, list) or any(not isinstance(x, dict) or not isinstance(x.get('id'), str)
                                             or not isinstance(x.get('engine'), str) for x in sessions):
        return None
    out = {(x['engine'], x['id'].lower()) for x in sessions if x['id']}
    who = {'call': (job.get('target') or {}).get('engine'), '甲': (job.get('a') or {}).get('engine'),
           '乙': (job.get('b') or {}).get('engine'), '丙': (job.get('c') or {}).get('engine')}
    persistent = job.get('kind') == 'debate' or bool(job.get('thread'))
    ended = st.get('state') == 'error'
    if retained and persistent and st.get('state') not in ('done', 'error'):
        # 只有真正还在跑的才整批保留；已中断的（记录里写着 interrupted，或进程已不在）用到的会话照常读出来比对
        now_state = job_status_readonly(d)
        if now_state.get('state') not in ENDED and now_state.get('stale_reason') != 'exited':
            return None
        ended = True
    examined = False   # 读过本记录 Codex / Claude 席位的调用日志：日志里没有会话编号，就是没开过会话
    for name in os.listdir(d):
        if re.fullmatch(r'round-\d+\.json', name):
            saved = rjson(path(name))
            if not isinstance(saved, dict) or not all(isinstance(entry, dict) for entry in saved.values()):
                return None
            for seat, entry in saved.items():
                sid = entry.get('session_id')
                if who.get(seat) in ('codex', 'claude') and isinstance(sid, str):
                    out.add((who[seat], sid.lower()))
        elif name.endswith('.log') and (eng := who.get(name[:-4])) in ('codex', 'claude'):
            with open(path(name), 'rb') as fh:   # 大日志分块读完（块间留重叠，编号不会被切断）
                tail = b''
                while chunk := fh.read(4 * 1024 * 1024):
                    data = tail + chunk
                    out.update((eng, sid.lower()) for sid in SID_RE.findall(data.decode('utf-8', 'replace')))
                    tail = data[-128:]
            examined = True
    # 失败的记录如果连调用日志都没有，说明还没叫到对方就失败了，不会有会话。
    if (retained and persistent and 'sessions' not in st and not out and not examined and not ended
            and any(e in ('codex', 'claude') for e in who.values())):
        return None
    return out


def _codex_session_dirs(records, topics):
    owned = {}
    for d in records:
        st = rjson(record_file(d, 'status.json'))
        if not isinstance(st, dict):
            continue
        project = st.get('project')
        for s in st.get('sessions') or []:
            if isinstance(s, dict) and s.get('engine') == 'codex' and isinstance(s.get('id'), str):
                cwd = s.get('cwd') or st.get('cwd') or (project.get('root') if isinstance(project, dict) else None)
                if isinstance(cwd, str) and os.path.isabs(cwd):
                    owned.setdefault(s['id'].lower(), set()).add(os.path.normcase(os.path.realpath(cwd)))
    for key in topics:
        topic = read_topic(os.path.join(TOPIC_DIR, key + '.json')) or {}
        s = (topic.get('sessions') or {}).get('codex') or {}
        previous = s.get('previous') if isinstance(s.get('previous'), list) else []
        for sid in (s.get('id'), *previous):   # 换过会话的话题：以前用过的会话也属于它
            if isinstance(sid, str) and sid and isinstance(s.get('cwd'), str) and os.path.isabs(s['cwd']):
                owned.setdefault(sid.lower(), set()).add(os.path.normcase(os.path.realpath(s['cwd'])))
    return owned


def _codex_rollouts(registered=None):
    """白宫目录内的旧会话，以及 ID、项目工作目录均与本应用登记一致的会话。"""
    out = {}
    sessions = os.path.join(codex_home(), 'sessions')
    for root, _dirs, files in os.walk(sessions):
        for f in files:
            m = re.search(r'([0-9a-fA-F-]{36})\.jsonl$', f)
            if not (f.startswith('rollout-') and m):
                continue
            p = os.path.join(root, f)
            if not _within(p, sessions):
                continue
            try:
                with open(p, encoding='utf-8', errors='replace') as fh:
                    meta = json.loads(fh.readline(400000))
                    payload = meta.get('payload') or {}
                    cwd = payload.get('cwd') or ''
            except Exception:
                continue
            sid = m.group(1).lower()
            if isinstance(cwd, str) and os.path.isabs(cwd):
                location = os.path.normcase(os.path.realpath(cwd))
                in_project = (meta.get('type') == 'session_meta' and payload.get('id') == sid
                              and location in (registered or {}).get(sid, ()))
                if in_project or _within(cwd, HOME) or location == os.path.normcase(os.path.realpath(HOME)):
                    out.setdefault(sid, []).append((p, path_size(p)))
    return out


def _claude_session_files(sid):
    base = os.path.join(claude_config_dir(), 'projects')
    hits = glob.glob(os.path.join(base, '*', glob.escape(sid) + '.jsonl')) + \
        [x for x in glob.glob(os.path.join(base, '*', glob.escape(sid))) if os.path.isdir(x)]
    return [p for p in hits if _within(p, base)]


def _topic_files(key):
    directory = record_file(REC_DIR, 'topic-' + key)
    # 话题正文（.json）放在最后删：前面任何一个删不掉，正文就保留，话题还在，不会出现「已经没了却报没删」
    paths = [directory, *(os.path.join(TOPIC_DIR, key + ext) for ext in ('.view.js', '.md', '.json.queue'))]
    # 交给 Codex、Antigravity、Muse 的简报和 Muse 的回答文件：话题里记着它们的位置，只删「交接」文件夹里的
    info = read_topic(os.path.join(TOPIC_DIR, key + '.json'))
    for item in (info or {}).get('handoffs') or []:
        for field in ('file', 'reply_file'):
            path = item.get(field) if isinstance(item, dict) else None
            if isinstance(path, str) and path and os.path.isabs(path) and _within(path, HANDOFF_DIR) and path not in paths:
                paths.append(path)
    paths.append(os.path.join(TOPIC_DIR, key + '.json'))
    return [p for p in paths if os.path.exists(p)]


def _expire_anonymous_flows():
    """无话题事件只供近期展示。例行维护回收已结束一天的独立传递目录。"""
    cutoff = time.time() - 86400
    for directory in glob.iglob(os.path.join(glob.escape(REC_DIR), 'topic-*')):
        key = os.path.basename(directory)
        if not re.fullmatch(r'topic-[0-9a-f]{32}', key) or uuid.UUID(hex=key[6:]).version != 4:
            continue
        try:
            directory = record_file(REC_DIR, key)
            try:
                os.lstat(os.path.join(TOPIC_DIR, key[6:] + '.json'))
            except FileNotFoundError:
                pass
            else:
                continue
            files = set(os.listdir(directory))
            if files - {'live.json', 'status.json', 'flow.lock', 'flow.expired'}:
                continue
            marker = record_file(directory, 'flow.expired')
            if 'flow.expired' not in files:
                if files != {'live.json', 'status.json', 'flow.lock'}:
                    continue
                lock = record_file(directory, 'flow.lock')
                with file_lock(lock, wait=False):
                    status = rjson(record_file(directory, 'status.json'))
                    live = rjson(record_file(directory, 'live.json'))
                    if not (isinstance(live, dict) and isinstance(status, dict)
                            and live.get('id') == key and status.get('state') == 'done'
                            and type(live.get('t')) in (int, float) and live['t'] < cutoff
                            and (live.get('anonymous') or status.get('flow') == live.get('flow'))):
                        continue
                # 在锁外改名。删除途中遇到读者或进程退出，下次维护凭此标记继续。
                os.rename(lock, marker)
            elif 'flow.lock' in files:
                continue
            for name in ('status.json', 'live.json', 'flow.expired'):
                try:
                    os.remove(record_file(directory, name))
                except FileNotFoundError:
                    pass
            os.rmdir(directory)
        except (OSError, CouncilError):
            continue


def storage_stats():
    """面板"管理"里显示的占用空间：每条记录的大小，以及话题、会商产生的模型会话文件一共多大。"""
    each = {}
    if os.path.isdir(REC_DIR):
        for n in _record_names():
            d = os.path.join(REC_DIR, n)
            if os.path.isdir(d):
                each[n] = path_size(d)
    topics = path_size(TOPIC_DIR) if os.path.isdir(TOPIC_DIR) else 0
    keys = [os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(glob.escape(TOPIC_DIR), '*.json'))]
    cx = _codex_rollouts(_codex_session_dirs([os.path.join(REC_DIR, n) for n in each], keys))
    cl_dir = os.path.join(claude_config_dir(), 'projects')
    projects, summaries = {}, dict(all_summaries())   # 每个项目（发起窗口）：记录条数、占用空间、最近一条的时间（全部记录）
    for n, size in each.items():
        s = summaries.get(n) or {}
        p = projects.setdefault(s.get('project') or project_key(None), {'count': 0, 'bytes': 0, 'last': None})
        p['count'] += 1
        p['bytes'] += size
        st = s.get('started') or ''
        if st and (not p['last'] or st > p['last']):
            p['last'] = st
    return {'records': {'count': len(each), 'bytes': sum(each.values()), 'each': each},
            'topics': {'count': len(glob.glob(os.path.join(glob.escape(TOPIC_DIR), '*.json'))), 'bytes': topics},
            'codex_sessions': {'count': sum(len(v) for v in cx.values()), 'bytes': sum(s for v in cx.values() for _, s in v)},
            'claude_sessions': {'bytes': path_size(cl_dir) if os.path.isdir(cl_dir) else 0},
            'projects': projects, 'checked': now()}


# ---------------------------------------------------------------- 保留标记：标为保留的项目、话题、记录，删除时默认跳过
KEEP_FILE = os.path.join(HOME, '保留.json')   # {"projects": [项目键], "topics": [话题键], "records": [记录编号], "updated": 时间}
KEEP_KINDS = {'project': 'projects', 'topic': 'topics', 'record': 'records'}


def keep_state(strict=False):
    """保留标记。strict=True（改保留标记、删除前）：保留.json 存在却读不出来就报错，
    不能当成"什么都没保留"——否则保留标记会被冲掉，清理时也不会再跳过标了保留的内容。"""
    try:
        k = rjson_strict(KEEP_FILE, '保留.json ') if strict else _aux_object(KEEP_FILE, repair=False, fallback=lambda: {'recovery_required': True})
    except CouncilError:
        k = {'recovery_required': True}
    out = {}
    invalid = k.get('recovery_required')
    for key in KEEP_KINDS.values():
        items = k.get(key, [])
        out[key] = [x for x in items if isinstance(x, str) and x.strip()] if isinstance(items, list) else []
        if not isinstance(items, list) or len(items) != len(out[key]):
            invalid = True
    if strict and invalid:
        raise CouncilError(ui_text('保留清单损坏或无法读取，请恢复后再清理或保存。', 'Cannot read the kept-item list. Restore it before cleaning up or saving.',
                                   '보관 목록이 손상되었거나 읽을 수 없습니다. 정리하거나 저장하기 전에 목록을 복원하세요.') + ' ' + KEEP_FILE)
    out['updated'] = k.get('updated')
    return out


def set_keep(kind, key, on):
    """标记 / 取消"保留"。kind：project / topic / record；key：项目键、话题键或记录编号。"""
    if kind not in KEEP_KINDS:
        raise CouncilError('保留标记只能用于 project / topic / record。')
    if not isinstance(key, str) or not key.strip() or len(key) > 200 or re.search(r'[\x00-\x1f]', key):
        raise CouncilError('要保留的项目、话题或记录名字不对。')
    with file_lock(KEEP_FILE + '.lck'):
        st = keep_state(strict=True)
        lst = [x for x in st[KEEP_KINDS[kind]] if x != key]
        if on:
            lst.append(key)
        st[KEEP_KINDS[kind]] = lst
        st['updated'] = now()
        if not wjson(KEEP_FILE, st):   # 没存上却报成功，面板会显示"已保留"、删除时却不会跳过它
            raise CouncilError('保留标记没有保存成功（保留.json 正被别的程序占用），请稍后再试。')
    return st


def recycle(paths, permanent=False):
    """删除会商台自己的文件。默认移到 Windows 回收站（可以还原）；permanent=True 时直接删除、立刻释放空间。
    只接受会商记录、话题、会商台产生的 Codex / Claude 会话文件这几个位置里的路径。"""
    roots = [REC_DIR, TOPIC_DIR, HANDOFF_DIR, os.path.join(codex_home(), 'sessions'), os.path.join(claude_config_dir(), 'projects')]
    todo = []
    for p in paths:
        p = os.path.abspath(p)
        if os.path.exists(p) and any(_within(p, r) for r in roots) and p not in todo:
            todo.append(p)
    if not todo:
        return 0
    if permanent or not IS_WIN:
        if not permanent:   # 非 Windows：挪到会商台里的"_已删除"文件夹
            dst = os.path.join(HOME, '_已删除', dt.datetime.now().strftime('%Y%m%d-%H%M%S'))
            os.makedirs(dst, exist_ok=True)
            for p in todo:
                shutil.move(p, os.path.join(dst, os.path.basename(p)))
            return len(todo)
        for p in todo:
            if os.path.isdir(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
        return len(todo)
    import ctypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [('hwnd', ctypes.c_void_p), ('wFunc', ctypes.c_uint), ('pFrom', ctypes.c_void_p), ('pTo', ctypes.c_void_p),
                    ('fFlags', ctypes.c_ushort), ('fAnyOperationsAborted', ctypes.c_int), ('hNameMappings', ctypes.c_void_p),
                    ('lpszProgressTitle', ctypes.c_void_p)]
    buf = ctypes.create_unicode_buffer('\0'.join(todo) + '\0')   # 多个路径用 \0 隔开，结尾两个 \0
    op = SHFILEOPSTRUCTW(None, 3, ctypes.cast(buf, ctypes.c_void_p), None,
                         0x0040 | 0x0010 | 0x0004 | 0x0400 | 0x4000, 0, None, None)
    # 可撤销（进回收站）| 不再确认 | 不显示进度 | 不弹错误框 | 万一放不进回收站、要永久删除时仍然先提示
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if rc != 0 or op.fAnyOperationsAborted:
        raise CouncilError(f'移到回收站失败（代码 {rc}）。文件可能正被打开，关掉后再试。')
    return len(todo)


def delete_items(records=(), topics=(), purge=None, permanent=False, projects=(), force=False, dry_run=False):
    if purge is None:
        purge = bool(topics or projects)
    if dry_run:
        return _delete_items(records, topics, purge, permanent, projects, force, locked=None)
    candidates = set(topics or [])
    if projects:
        candidates.update(_delete_items((), (), False, permanent, projects, force, locked=None)['topic_keys'])
    locked = set()
    with ExitStack() as locks:
        for key in sorted(candidates):
            jp = os.path.join(TOPIC_DIR, key + '.json')
            if not key or key != os.path.basename(key) or not _within(jp, TOPIC_DIR) or not os.path.isfile(jp):
                continue
            try:
                locks.enter_context(ThreadLock(os.path.join(TOPIC_DIR, key + '.lock')))
            except TopicBusy:
                continue
            locks.enter_context(topic_meta_lock(jp))
            locked.add(key)
        locks.enter_context(file_lock(KEEP_FILE + '.lck'))
        result = _delete_items(records, topics, purge, permanent, projects, force, locked)
    if permanent and (result['record_ids'] or result['topic_keys']):
        failures = _expire_panel_drafts(result['record_ids'], result['topic_keys'])
        if failures:
            result['errors'].update(failures)
            result['partial'] = True
            reason = ui_text('部分草稿回执未能清理', 'Some draft receipts could not be cleared',
                             '일부 초안 영수증을 지우지 못했습니다')
            result['error'] = ' · '.join(filter(None, (result.get('error'), reason)))
    if result['record_ids'] or result['topic_keys']:
        forget_saved_summaries()
    write_panel()
    return result


def _delete_items(records, topics, purge, permanent, projects, force, locked):
    """删除会商记录、话题、整个项目（项目键，见 project_key：这个发起窗口的全部记录）。
    purge=True 时，把只属于它们的 Codex / Claude 会话文件一起删掉（还在用的话题的会话会保留）。
    按项目删除时，话题只有在它的全部记录都在这次删除范围内时才一起删。
    不删：正在进行的会商、正在使用的话题；标为保留的默认也跳过，force=True 才删——记录：记录本身、所属项目或所属话题
    被保留；话题：话题本身被保留，或者用到它的记录里有被保留的（记录本身或所属项目被保留）。
    dry_run=True：什么都不删，只返回将删除多少条记录、话题、会话文件、多少字节，以及跳过的清单（删除前预览）。"""
    cfg = load_cfg()
    keep = keep_state(strict=True)   # 保留.json 读不出来就不删，免得把标了保留的内容删掉
    k_proj, k_top, k_rec = set(keep['projects']), set(keep['topics']), set(keep['records'])
    recs, tops, skipped, kept_n = [], [], [], 0
    proj = [str(p) for p in projects or [] if str(p)]
    tlist = [str(t) for t in topics or []]
    # 删除话题前须核对用到它的记录，force 只略过保留标记。
    every, unknown_owners = {}, set()
    if proj or tlist:
        try:
            names = _record_names(contained=True)
            # 摘要缓存按 job.json / status.json 的文件戳核对，未结束的记录每次重算状态；读不出摘要的记录归属不明。
            every = {n: s for n, s in all_summaries(cfg) if s.get('kind') in ('ask', 'debate')}
        except OSError:
            names = []
            unknown_owners.add(REC_DIR)
        unknown_owners.update(n for n in names if n not in every)
        if proj:
            for rid in sorted(unknown_owners):
                skipped.append(rid + ' · ' + ui_text('无法核对所属项目，已保留', 'Unknown project, record retained',
                                                      '소속 프로젝트를 확인할 수 없어 기록을 보존했습니다'))
    users = {}   # 话题键 → 用到这个话题的记录编号
    for n, s in every.items():
        if s.get('thread_key'):
            users.setdefault(s['thread_key'], set()).add(n)
    want = [str(r) for r in records or []]
    def protected(st):
        return st['state'] not in ('done', 'error', 'stopped') and st.get('stale_reason') != 'exited'

    for p in proj:
        hit = [n for n in sorted(every) if every[n].get('project') == p]
        if not hit:
            skipped.append(f'项目 {p}：没有记录')
        want += hit
    seen = set()
    for rid in want:
        if rid in seen:
            continue
        seen.add(rid)
        d = os.path.join(REC_DIR, rid)
        if not rid or rid != os.path.basename(rid) or rid.startswith('.') or not os.path.isdir(d):
            skipped.append(f'{rid}：找不到')
            continue
        job = rjson(record_file(_panel_record_dir(d), 'job.json'))
        if not isinstance(job, dict) or job.get('kind') not in ('ask', 'debate'):
            skipped.append(rid + ' · ' + ui_text('无法核对记录归属，已保留', 'Ownership unavailable, record retained',
                                                  '소속을 확인할 수 없어 기록을 보존했습니다'))
            continue
        st = job_status_readonly(d, cfg, kind=job['kind'], started=job.get('created'))
        s = job_summary(d, cfg, status=st, job=job)
        if protected(st):
            skipped.append(f'{rid}：{status_label(st)}')
            continue
        why = (('记录', 'record', '기록') if rid in k_rec else ('所属项目', 'project', '프로젝트') if s.get('project') in k_proj
               else ('所属话题', 'topic', '주제') if s.get('thread_key') in k_top else None)
        if why and not force:
            skipped.append(rid + ' · ' + ui_text('已标为保留', 'Marked to keep', '보관 표시됨') + ' · ' + ui_text(*why))
            kept_n += 1
            continue
        recs.append(d)

    def topic_ok(key, auto=False):
        nonlocal kept_n
        if not key or key != os.path.basename(key) or not os.path.isfile(os.path.join(TOPIC_DIR, key + '.json')):
            if not auto:
                skipped.append(f'话题 {key}：找不到')
            return False
        busy = topic_busy(key) if locked is None else key not in locked
        if busy:
            skipped.append(key + ' · ' + ui_text('话题正在使用', 'Topic in use', '사용 중인 주제'))
            return False
        info = read_topic(os.path.join(TOPIC_DIR, key + '.json'))
        if info is None:
            skipped.append(key + ' · ' + ui_text('记录无法读取，已保留原文件', 'Unreadable topic, original files retained',
                                                 '주제를 읽을 수 없어 원본 파일을 보존했습니다'))
            return False
        turns = info.get('turns', [])
        if not isinstance(turns, list) or any(not isinstance(t, dict) or not isinstance(t.get('id'), str)
                                              or not t['id'] or not _seen_record_id(t['id']) for t in turns):
            skipped.append(key + ' · ' + ui_text('无法核对话题成员，已保留', 'Unknown topic membership, topic retained',
                                                  '주제에 속한 기록을 확인할 수 없어 주제를 보존했습니다'))
            return False
        listed = {t['id'] for t in turns}
        ns = users.get(key, set()) | listed
        known = ns & every.keys()
        if any(protected(every[n]) for n in known):
            skipped.append(key + ' · ' + ui_text('有正在进行或状态待核实的记录', 'Record active or status unverified',
                                                 '진행 중이거나 상태를 확인할 수 없는 기록이 있습니다'))
            return False
        if not force:   # 话题里有保留的记录、或用到它的项目被保留：话题（连同它的会话文件）也留着
            why = (('话题', 'topic', '주제') if key in k_top else ('话题里有保留的记录', 'kept record in topic', '주제에 보관 기록이 있음') if ns & k_rec
                   else ('所属项目', 'project', '프로젝트') if any(every[n].get('project') in k_proj for n in known) else None)
            if why is not None:
                skipped.append(key + ' · ' + ui_text('已标为保留', 'Marked to keep', '보관 표시됨') + ' · ' + ui_text(*why))
                kept_n += 1
                return False
        uncertain = unknown_owners | ((k_rec - every.keys()) if 'turns' not in info else set())
        if uncertain:
            why = ui_text('记录归属无法确认，已保留话题', 'Unknown record ownership, topic retained',
                          '기록 소속을 확인할 수 없어 주제를 보존했습니다')
            skipped.append(f'{key} · {why} · {", ".join(sorted(uncertain))}')
            return False
        if auto and ('turns' not in info or info.get('legacy_bytes') or not ns <= gone):
            return False
        return True
    for key in tlist:
        if key not in tops and topic_ok(key):
            tops.append(key)
    if proj:   # 按项目删除：话题的全部记录都在这次删除范围内，才把话题一起删
        gone = {os.path.basename(d) for d in recs}
        for key in sorted({every[n]['thread_key'] for n in gone if n in every and every[n].get('thread_key')}):
            if key not in tops and users.get(key, set()) <= gone and topic_ok(key, auto=True):
                tops.append(key)
    sess = set()
    if purge:
        retained, unknown = set(), []
        for d in recs:
            found = record_sessions(d)
            if found is None:
                unknown.append(os.path.basename(d))
            else:
                sess.update(found)
        try:
            topic_files = [os.path.join(TOPIC_DIR, n) for n in os.listdir(TOPIC_DIR) if n.endswith('.json')]
        except FileNotFoundError:
            topic_files = []
        except OSError:
            unknown.append(TOPIC_DIR)
            topic_files = []
        for f in topic_files:
            key = os.path.splitext(os.path.basename(f))[0]
            t = read_topic(f)
            if t is None:
                if key in tops:
                    tops.remove(key)
                    skipped.append(f'话题 {key}：记录无法读取，已保留原文件')
                unknown.append(key)
                continue
            target = sess if key in tops else retained
            for engine, session in t['sessions'].items():
                previous = session.get('previous', [])
                if not isinstance(previous, list) or not all(isinstance(sid, str) for sid in previous):
                    unknown.append(key)
                    continue
                for sid in [session.get('id'), *previous]:
                    if isinstance(sid, str) and sid:
                        target.add((engine, sid.lower()))
        sess.difference_update(retained)
        if sess:
            removed_ids = {os.path.basename(d) for d in recs}
            try:
                remaining = set(_record_names(contained=True)) - removed_ids
            except OSError:
                unknown.append(REC_DIR)
                remaining = set()
            for n in sorted(remaining):
                dependencies = record_sessions(os.path.join(REC_DIR, n), retained=True, scanned=True)
                if dependencies is None:
                    unknown.append(n)
                elif sess & dependencies:
                    skipped.append(n + ' · ' + ui_text('仍在使用外部会话，已保留', 'Shared external session retained',
                                                       '공유 중인 외부 세션을 보존했습니다'))
                    sess.difference_update(dependencies)
                    if not sess:   # 候选会话都已确认在用：不必再查其余记录
                        break
        if unknown:
            why = ui_text('依赖无法确认，已保留外部会话文件', 'Unknown dependencies, external sessions retained',
                          '의존 관계를 확인할 수 없어 외부 세션 파일을 보존했습니다')
            skipped.append(why + ' · ' + ', '.join(unknown))
            sess.clear()
    files = []
    if sess:
        cx = _codex_rollouts(_codex_session_dirs(recs, tops)) if any(e == 'codex' for e, _ in sess) else {}
        for e, sid in sess:
            if e == 'codex':
                files += [p for p, _ in cx.get(sid, [])]
            elif e == 'claude':
                files += _claude_session_files(sid)
    topic_paths = {k: _topic_files(k) for k in tops}
    paths = list(dict.fromkeys(recs + [p for ps in topic_paths.values() for p in ps] + files))
    sizes = {p: path_size(p) for p in paths}
    freed = sum(sizes.values())
    res = {'records': len(recs), 'topics': len(tops), 'sessions': len(files), 'bytes': freed,
           'permanent': bool(permanent), 'skipped': skipped, 'kept_skipped': kept_n,
           'record_ids': [os.path.basename(d) for d in recs], 'topic_keys': tops}
    if locked is None:
        return dict(res, items=len({os.path.abspath(p) for p in paths if os.path.exists(p)}), dry_run=True)
    removed, errors, confirmed_bytes = set(), {}, 0
    metadata = {os.path.join(TOPIC_DIR, k + '.json'): ps for k, ps in topic_paths.items()}
    external = set(files)
    blocked_topic_files = set()
    for p in paths:
        if any(s in errors for s in metadata.get(p, ())):
            errors[p] = ui_text('保留话题元数据', 'Retained topic metadata', '주제 메타데이터를 보존했습니다')
            continue
        if p in blocked_topic_files:
            errors[p] = ui_text('记录仍在，已保留话题', 'Record remains, topic retained', '기록이 남아 주제를 보존했습니다')
            continue
        if p in external and errors.keys() - external:
            errors[p] = ui_text('保留依赖会话', 'Retained dependent session', '연결된 세션을 보존했습니다')
            continue
        marker = None
        try:
            if p in recs:
                with file_lock(record_file(p, 'flow.lock')):
                    current = read_job_status(p, cfg)
                    if protected(current):
                        raise CouncilError(status_label(current))
                    marker = record_file(p, 'deleting.json')
                    save_json(marker, {'pid': os.getpid(), 'birth': pid_birth(os.getpid())})
            recycle([p], permanent)
        except (OSError, CouncilError) as exc:
            errors[p] = str(exc)
        finally:
            if marker and os.path.isfile(marker):
                try:
                    os.remove(marker)
                except OSError as exc:
                    errors[p] = str(exc)
        if os.path.lexists(p):
            errors.setdefault(p, ui_text('文件仍存在', 'File remains', '파일이 남아 있습니다'))
            if p in recs:
                blocked_topic_files.update(topic_paths.get(every.get(os.path.basename(p), {}).get('thread_key'), ()))
        else:
            removed.add(p)
            confirmed_bytes += sizes[p]
    record_ids = [os.path.basename(d) for d in recs if d in removed]
    topic_keys = [k for k, ps in topic_paths.items() if ps and all(p in removed for p in ps)]
    skipped.extend(f'{p}：{why}' for p, why in errors.items())
    result = dict(res, records=len(record_ids), topics=len(topic_keys), sessions=len(removed.intersection(files)),
                  bytes=confirmed_bytes, confirmed_bytes=confirmed_bytes, planned_bytes=freed, items=len(removed),
                  record_ids=record_ids, topic_keys=topic_keys, partial=bool(errors), errors=errors)
    if errors:
        label = ui_text('部分完成', 'Partially completed', '일부 완료')
        result['error'] = f'{label} ({len(removed)}/{len(paths)}) · ' + ' / '.join(f'{p}: {e}' for p, e in errors.items())
    return result


def cleanup_old(days, purge=True, permanent=False):
    """清理 days 天前开始的、已经结束的会商记录（进行中的、标为保留的不动）。话题不在这里清理。
    新面板不再用它（不按天数自动清理），只留给旧版面板。"""
    try:
        days = int(days)
    except (TypeError, ValueError):
        raise CouncilError(ui_text('天数不对。', 'Invalid number of days.', '일수가 잘못되었습니다.'))
    if not 1 <= days <= 3650:
        raise CouncilError(ui_text('天数只能是 1–3650。', 'Days must be 1–3650.', '일수는 1–3650만 가능합니다.'))
    cut = (dt.datetime.now() - dt.timedelta(days=days)).strftime('%Y%m%d')
    ids = [n for n in (os.listdir(REC_DIR) if os.path.isdir(REC_DIR) else [])
           if re.match(r'^\d{8}-', n) and n[:8] < cut and os.path.isdir(os.path.join(REC_DIR, n))]
    return delete_items(ids, (), purge, permanent)


# ---------------------------------------------------------------- 设置：在面板里改默认模型和思考强度
CFG_PATH = os.path.join(HOME, 'config.json')
_HELD_LOCKS = threading.local()
EFFORTS = {'codex': EFFORT_ORDER, 'claude': EFFORT_ORDER[1:6], 'antigravity': EFFORT_ORDER[1:6]}
# 每个别名下可选的完整版本（新的在前）；用户配置里写着的旧版本编号照常可用。
CLAUDE_MODELS = [('opus', '5-6'), ('opus', '5-5'), ('sonnet', '5-6'), ('sonnet', '5-5'), ('haiku', '5-5'), ('fable', '5-2')]
AG_FAMILIES = [('Gemini 4 Neon', 4), ('Gemini 4 Hydrogen', 4), ('Gemini 4 Carbon', 3),
               ('Orchestrator (Neon)', 0), ('Orchestrator (Carbon)', 0), ('Orchestrator (Argon)', 0),
               ('Claude Opus 5.5', 3), ('Claude Sonnet 5.5', 3)]
_AG_CATALOG = {}
_AG_CATALOG_FAILED = {}
_AG_CATALOG_LOCK = threading.Lock()
PANEL_LANGS = ('zh', 'en', 'ko')                        # v4.1 界面语言：中文（默认）/ English / 한국어
PANEL_PALETTES = ('clay', 'mist', 'vivid', 'okabe')     # v4.1 配色方案：和 面板素材/配色.js 的四套一致，clay 是默认
HEX_COLOR = re.compile(r'#[0-9a-fA-F]{6}')


_WEATHER_CACHE = {}
_WEATHER_LOCK = threading.Lock()


def weather_kind(code):
    if type(code) is not int:
        return None
    if code in (0, 1):
        return 'clear'
    if code in (2, 3):
        return 'cloudy'
    if code in (45, 48):
        return 'fog'
    if 51 <= code <= 67 or 80 <= code <= 82:
        return 'rain'
    if 71 <= code <= 77 or code in (85, 86):
        return 'snow'
    if code in (95, 96, 99):
        return 'thunder'
    return None


def _weather_location(location):
    if not isinstance(location, dict):
        return None
    city, lat, lon = (location.get(k) for k in ('city', 'lat', 'lon'))
    if (isinstance(city, str) and city.strip() and type(lat) in (int, float) and -90 <= lat <= 90
            and type(lon) in (int, float) and -180 <= lon <= 180):
        return {'city': city.strip(), 'lat': lat, 'lon': lon}
    return None


def _config_location(cfg):
    panel = cfg.get('panel') if isinstance(cfg, dict) else None
    return _weather_location(panel.get('weather')) if isinstance(panel, dict) else None


def configured_weather(path=None):
    return _config_location(rjson(path or CFG_PATH))


def _weather_request(url, params):
    from http.client import HTTPException
    from urllib import request
    req = request.Request(url + '?' + urllib.parse.urlencode(params), headers={'User-Agent': 'WhiteHouse/4.2'})
    try:
        with request.urlopen(req, timeout=4) as response:
            data = json.load(response)
        if isinstance(data, dict) and not data.get('error'):
            return data
    except (OSError, ValueError, HTTPException):
        pass
    return None


class WeatherCityError(CouncilError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def geocode_city(city, language='zh'):
    if not isinstance(city, str):
        raise WeatherCityError('invalid_city', '请输入城市名。')
    city = city.strip()
    if not city:
        return None
    data = _weather_request('https://geocoding-api.open-meteo.com/v1/search',
                            {'name': city, 'count': 1, 'language': language if language in PANEL_LANGS else 'zh', 'format': 'json'})
    if data is not None:
        results = data.get('results', [])
        if results == []:
            raise WeatherCityError('city_not_found', '找不到这个城市。')
        if isinstance(results, list) and isinstance(results[0], dict):
            first = results[0]
            location = _weather_location({'city': first.get('name'), 'lat': first.get('latitude'), 'lon': first.get('longitude')})
            if location:
                return location
    raise WeatherCityError('geocoding_unavailable', '暂时无法查询城市，请稍后再试。')


def save_weather_city(city, language='zh'):
    location = geocode_city(city, language)
    with cfg_lock():  # 地理编码完成后再读当前配置，保留查询期间保存的其他设置。
        raw = rjson_strict(CFG_PATH, 'config.json ')
        panel = raw.setdefault('panel', {})
        if not isinstance(panel, dict):
            raise CouncilError('config.json 的 panel 设置格式不对。')
        panel['weather'] = location
        write_cfg(raw)
    return location['city'] if location else ''


def get_weather(location):
    location = _weather_location(location)
    if not location:
        return None
    city, lat, lon = (location[k] for k in ('city', 'lat', 'lon'))
    key = (city, lat, lon)
    with _WEATHER_LOCK:
        cached = _WEATHER_CACHE.get(key)
        if cached and time.monotonic() - cached[0] < 30 * 60:
            return cached[1]
        data = _weather_request('https://api.open-meteo.com/v1/forecast',
                                {'latitude': lat, 'longitude': lon, 'current': 'weather_code,is_day,temperature_2m', 'timezone': 'auto'})
        current = data.get('current') if data else None
        if isinstance(current, dict):
            kind = weather_kind(current.get('weather_code'))
            day, temp = current.get('is_day'), current.get('temperature_2m')
            valid_temp = temp is None or (type(temp) in (int, float) and math.isfinite(temp))
            if kind and day in (0, 1) and 'temperature_2m' in current and valid_temp:
                weather = {'kind': kind, 'isDay': bool(day), 'tempC': temp, 'city': city,
                           'at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}
                _WEATHER_CACHE[key] = (time.monotonic(), weather)
                return weather
        return cached[1] if cached else None


def panel_prefs(cfg):
    """config.json 的 panel 一节，补齐 v4.1 的 lang / palette / colors：没设过或写坏了就用默认值（不报错），
    colors 只留认得的成员和合法的 #rrggbb（统一小写）。面板设置页、面板数据、小窗读到的都是这一份。"""
    p = dict(cfg.get('panel')) if isinstance(cfg.get('panel'), dict) else {}
    p.pop('weather', None)   # 经纬度只供服务端查天气，不写进面板数据和会商摘要。
    p['lang'] = p.get('lang') if p.get('lang') in PANEL_LANGS else 'zh'
    p['palette'] = p.get('palette') if p.get('palette') in PANEL_PALETTES else 'clay'
    colors = p.get('colors') if isinstance(p.get('colors'), dict) else {}
    p['colors'] = {k: v.lower() for k, v in colors.items() if k in MEMBER_IDS and isinstance(v, str) and HEX_COLOR.fullmatch(v)}
    return p


def merge_colors(old, patch):
    """成员颜色覆盖：patch 是 {成员: '#rrggbb' 或 ''}，'' 表示恢复默认（去掉这一位的覆盖）；没提到的成员保持原样。
    只认得注册表里的成员（含预设）和合法的六位十六进制，有一项不对就整个不改、报错。"""
    if not isinstance(patch, dict):
        raise CouncilError('成员颜色的格式不对：应该是 {成员: "#rrggbb"}。')
    out = panel_prefs({'panel': {'colors': old}})['colors']
    for mid, val in patch.items():
        if mid not in MEMBER_IDS:
            raise CouncilError(f'不认识这位成员：{mid}')
        if val == '':
            out.pop(mid, None)
        elif isinstance(val, str) and HEX_COLOR.fullmatch(val):
            out[mid] = val.lower()
        else:
            raise CouncilError(f'颜色要写成 #rrggbb（六位十六进制），恢复默认请留空：{val}')
    return out


def windows_app_found(folder, exe):
    if not IS_WIN:
        return False
    local = os.environ.get('LOCALAPPDATA')
    roots = [os.path.join(local, 'Programs') if local else None, os.environ.get('ProgramFiles'),
             os.environ.get('ProgramFiles(x86)')]
    if any(root and os.path.isfile(os.path.join(root, folder, exe)) for root in roots):
        return True
    return any(windows_app_paths(exe))


def windows_app_paths(exe):
    import winreg
    key = r'Software\Microsoft\Windows\CurrentVersion\App Paths' + '\\' + exe
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, key) as k:
                value = winreg.QueryValueEx(k, None)[0]
            if isinstance(value, str) and os.path.isfile(path := os.path.expandvars(value.strip('"'))):
                yield path
        except OSError:
            pass


def local_tools(cfg=None):
    """只探测调用入口。can_ask 表示白宫已有适配器且找到了入口，不检查登录或额度。"""
    desktop = {'cursor': ('Cursor', 'Cursor.exe'), 'vscode': ('Microsoft VS Code', 'Code.exe'),
               'ollama': ('Ollama', 'ollama.exe')}
    tools = []
    for tool_id, name, cmd in (
            ('codex', 'Codex', 'codex'), ('claude', 'Claude Code', 'claude'), ('antigravity', 'Antigravity', None),
            ('opencode', 'OpenCode', 'opencode'), ('gemini', 'Gemini CLI', 'gemini'),
            ('copilot', 'GitHub Copilot CLI', 'copilot'), ('cursor', 'Cursor', 'cursor'),
            ('vscode', 'Visual Studio Code', 'code'), ('ollama', 'Ollama', 'ollama')):
        via_path = program(cmd) if cmd else None
        if tool_id == 'cursor' and not via_path:
            via_path = program('cursor-agent')
        source = 'path' if via_path else 'not_found'
        if tool_id == 'codex':
            candidates = codex_candidates()
            if not candidates:
                source = 'not_found'
            elif not via_path or all(via_path not in candidate for candidate in candidates):
                source = 'installation'
        elif tool_id == 'antigravity':
            try:
                ag_exe(cfg)
                source = 'installation'
            except CouncilError:
                pass
        elif not via_path and tool_id in desktop and windows_app_found(*desktop[tool_id]):
            source = 'installation'
        elif not via_path and IS_WIN and tool_id in ('opencode', 'gemini', 'copilot'):
            npm_root = os.environ.get('APPDATA')
            if npm_root and os.path.isfile(os.path.join(npm_root, 'npm', cmd + '.cmd')):
                source = 'installation'
        installed = source != 'not_found'
        supported = tool_id in ENGINES
        tools.append({'id': tool_id, 'name': name, 'installed': installed, 'supported': supported,
                      'can_ask': supported and installed, 'source': source})
    return {'tools': tools}


def capability(model, label, efforts, default=None, available=True):
    levels = list(dict.fromkeys(e for e in efforts if isinstance(e, str) and e))
    default = default if default in levels else 'medium' if 'medium' in levels else next(iter(levels), None)
    return dict(id=model, label=label, efforts=levels, default_effort=default, available=available)


def ag_label_slug(label):
    return re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-')


def ag_capabilities(labels):
    families = {}
    for label in labels:
        if not isinstance(label, str) or not label.strip():
            continue
        label = label.strip()
        match = re.fullmatch(r'(.+?)\s*\((Low|Medium|High|XHigh|Max)\)', label, re.I)
        name = match[1].strip() if match else label
        slug = ag_label_slug(name)
        if slug:
            levels = families.setdefault((slug, name), set())
            if match:
                levels.add(match[2].lower())
    return [capability(slug, name, [e for e in EFFORT_ORDER if e in levels]) for (slug, name), levels in families.items()]


def ag_catalog(persist, *, probe=True):
    # Cached-only readers never wait behind an in-flight provider RPC.
    with _AG_CATALOG_LOCK if probe else nullcontext():
        state = _aux_object(PANEL_STATE, repair=False)
        # Earlier caches dropped two providers' model families and XHigh.
        saved = state.get('ag_models') or []
        if not all(isinstance(row, dict) and 'default_effort' in row for row in saved):
            saved = []
        at = time.time()
        last_at, last = _AG_CATALOG.get(PANEL_STATE, (0, []))
        saved_at = state.get('ag_models_ts', 0)
        if saved and saved_at >= last_at and at - saved_at < 600:
            return saved
        if at - last_at < 600 and last:
            if not persist or saved == last:
                return last
            fresh, at = last, last_at
        elif not probe or at < max(_AG_CATALOG_FAILED.get(PANEL_STATE, 0), _quota_time(state.get('ag_models_retry_ts')) or 0):
            fresh = None
        else:
            try:
                configs = ag_rpc('GetCascadeModelConfigData', {}, timeout=8).get('clientModelConfigs') or []
                fresh = ag_capabilities(row.get('label') for row in configs if isinstance(row, dict))
            except (OSError, CouncilError):
                fresh = []
        if fresh is not None:
            try:
                with edit_panel_state() if persist else nullcontext(_aux_object(PANEL_STATE, repair=False)) as current:
                    if current.get('ag_models_ts', 0) > at and current.get('ag_models'):
                        return current['ag_models']
                    if fresh:
                        _AG_CATALOG[PANEL_STATE] = (at, fresh)
                        _ag_store_models(current, fresh, at)
                    else:
                        retry_at = time.time() + AG_QUOTA_BACKOFF
                        _AG_CATALOG_FAILED[PANEL_STATE] = retry_at
                        if persist:
                            current['ag_models_retry_ts'] = retry_at
            except (OSError, CouncilError):
                pass
            if fresh:
                return fresh
        if last or saved:
            return last if last and (not saved or last_at >= state.get('ag_models_ts', 0)) else saved
        return ag_capabilities(label for name, n in AG_FAMILIES
                               for label in ([name] if not n else [f'{name} ({e})' for e in EFFORT_ORDER[1:n + 1]]))


def model_capabilities(engine, persist=True):
    if engine == 'antigravity':
        return ag_catalog(persist)
    if engine == 'claude':
        rows = {}
        for alias, version in CLAUDE_MODELS:
            for model, label in ((alias, alias.title()), (f'claude-{alias}-{version}', alias.title() + ' ' + version.replace('-', '.'))):
                rows.setdefault(model, capability(model, label, EFFORTS[engine]))
        return list(rows.values())
    path = os.path.join(codex_home(), 'models_cache.json')
    cache = rjson(path)
    if not isinstance(cache, dict) or not isinstance(cache.get('models'), list):
        return [capability(slug, slug, EFFORT_ORDER[1:]) for slug in ('gpt-6.1-sol', 'gpt-6-astra')]
    return [capability(m['slug'], m.get('display_name') or m['slug'],
                       [x.get('effort') for x in m.get('supported_reasoning_levels') or [] if isinstance(x, dict)],
                       m.get('default_reasoning_level'))
            for m in sorted((m for m in cache['models'] if isinstance(m, dict) and m.get('slug') and m.get('visibility') == 'list'),
                            key=lambda m: m['priority'] if type(m.get('priority')) is int else float('inf'))]


def unlisted_model(engine, model):
    """表里没有的模型。比表里同一族最新的还新，就是刚出的版本：照用户写的用；其余当作已下架。"""
    m = re.fullmatch(r'claude-([a-z]+)-(\d{1,2})(?:-(\d{1,2}))?', model or '') if engine == 'claude' else None
    known = [tuple(map(int, v.split('-'))) for alias, v in CLAUDE_MODELS if m and alias == m[1]]
    if known and (int(m[2]), int(m[3] or 0)) > max(known):
        return capability(model, f'{m[1].title()} {m[2]}' + (f'.{m[3]}' if m[3] else ''), EFFORTS[engine])
    return capability(model, model, [], available=False)


def configured_options(cfg, opts):
    opts = {e: list(rows) for e, rows in opts.items()}
    cur = {e: {k: cfg[e].get(k) for k in ('model', 'effort', 'strong_model', 'strong_effort')} for e in EFFORTS}
    cur['antigravity'] = normalize_ag_presets(cur['antigravity'])
    cur['antigravity']['auto_start'] = cfg['antigravity'].get('auto_start', True) is True
    for e, rows in opts.items():
        for key in ('model', 'strong_model'):
            model = cur[e][key]
            if model and model != 'auto' and all(row['id'] != model for row in rows):
                rows.append(unlisted_model(e, model))
    cur['debate'] = debate_defaults(cfg)
    cur['panel'] = panel_prefs(cfg)   # 含 v4.1 的 lang / palette / colors（没设过时是默认值），设置页从这里读初值
    location = _config_location(cfg)
    cur['panel']['weather'] = {'city': location['city']} if location else None
    return {'options': opts, 'current': cur, 'version': VERSION, 'agents': agents_list()}


def model_options(cfg=None, persist=True):
    return configured_options(cfg or load_cfg(), {e: model_capabilities(e, persist) for e in EFFORTS})


def model_help(engine=None, *, cached=False):
    engines = [engine] if engine in EFFORTS else EFFORTS
    lines = ['自动 / Auto / 자동 (auto)']
    for e in engines:
        rows = ag_catalog(False, probe=False) if cached and e == 'antigravity' else model_capabilities(e, persist=False)
        if e == 'codex' and any('persistent' in row['efforts'] for row in rows):
            lines.append('persistent · ' + ' / '.join(_PERSISTENT))
        lines.append(e + ' · ' + ', '.join(row['id'] + ' [' + ('/'.join(row['efforts']) or '—') + ']' for row in rows))
    return '\n'.join(lines)


FILE_LOCK_WAIT = 10   # 等别的进程放锁最多这么多秒，之后明说「正忙」，不抛系统错误


@contextmanager
def file_lock(path, wait=True):
    """跨进程短锁；关闭句柄（包括进程退出）即解锁。同线程可重入。"""
    key = os.path.normcase(os.path.realpath(path))
    held = getattr(_HELD_LOCKS, 'paths', None)
    if held is None:
        held = _HELD_LOCKS.paths = set()
    if key in held and wait:
        yield
        return
    with open(path, 'a+b') as lock:
        try:
            if IS_WIN:
                import msvcrt
                lock.seek(0)
                deadline = time.monotonic() + FILE_LOCK_WAIT
                while True:   # 自己轮询：系统的 LK_LOCK 每秒才试一次，等满 10 秒还会抛 OSError 36
                    try:
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except PermissionError:
                        if not wait:
                            raise
                        if time.monotonic() >= deadline:
                            raise CouncilError(ui_text('文件正忙，请稍后再试。', 'The file is busy. Try again shortly.',
                                                       '파일이 사용 중입니다. 잠시 후 다시 시도하세요.')) from None
                        time.sleep(0.02)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except OSError as exc:
            if not wait and isinstance(exc, (PermissionError, BlockingIOError)):
                raise TopicBusy('这个话题正在进行中，请等上一个回答结束后再问。') from exc
            raise
        held.add(key)
        try:
            yield
        finally:
            held.remove(key)


def cfg_lock():
    return file_lock(os.path.realpath(CFG_PATH) + '.lock')


def write_cfg(raw):
    """在锁内合并给出的分区字段。传完整配置做读改写时，读取也应放在 cfg_lock() 内。"""
    with cfg_lock():
        current = rjson_strict(CFG_PATH, 'config.json ')
        if not os.path.isfile(CFG_PATH) and os.path.isfile(CFG_PATH + '.bak'):
            current = rjson_strict(CFG_PATH + '.bak', 'config.json.bak ')
        elif not os.path.isfile(CFG_PATH):
            panel = raw.get('panel') or {}
            history = _fileless_history(CFG_PATH)
            old_open = history and not os.path.exists(os.path.join(os.path.dirname(CFG_PATH), '已读.json'))
            current['panel'] = {'auto_open': panel.get('taskbar', 'auto') == 'off' or old_open}
            if not history:
                current['_model_defaults'] = 'auto'
        if isinstance(current.get('antigravity'), dict):
            current['antigravity'] = normalize_ag_presets(current['antigravity'])
        for k, v in raw.items():
            if k == 'antigravity' and isinstance(v, dict):
                v = normalize_ag_presets(v)
            if isinstance(v, dict) and isinstance(current.get(k), dict):
                current[k].update(v)
            else:
                current[k] = v
        body = ',\n'.join(f'  {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False, separators=(", ", ": "))}'
                          for k, v in current.items())
        try:   # 改之前留一份 config.json.bak，改坏了可以找回
            if os.path.isfile(CFG_PATH):
                shutil.copy2(CFG_PATH, CFG_PATH + '.bak')
        except OSError:
            pass
        if not write_atomic(CFG_PATH, '{\n' + body + '\n}\n'):
            raise CouncilError('config.json 正被别的程序占用，设置没有保存，请稍后再试。')


def save_settings(patch):
    """面板"设置"保存时调用：只允许改模型、思考强度、辩论默认值和面板选项；中转站（按量计费）不能在这里设成默认。"""
    _write_settings_patch(patch)
    write_panel()
    if 'taskbar' in (patch.get('panel') or {}):
        apply_taskbar(patch['panel']['taskbar'])
    elif {'taskbar_size', 'taskbar_gap', 'widget_position', 'widget_autohide'} & set(patch.get('panel') or {}):
        ensure_taskbar()              # 调大小、间距时任务栏上要能看到预览
    return model_options()['current']


def _write_settings_patch(patch):
    if not isinstance(patch, dict):
        raise CouncilError(ui_text('设置格式不对。', 'Invalid settings format.', '설정 형식이 잘못되었습니다.'))
    # Antigravity 的模型表可能需要实时查询，不能占着配置锁等待。
    catalogs = {sec: model_capabilities(sec) for sec, vals in patch.items()
                if sec in EFFORTS and isinstance(vals, dict) and vals}
    with cfg_lock():
        write_cfg(_validated_settings(patch, catalogs))


def _validated_settings(patch, catalogs):
    raw = rjson_strict(CFG_PATH, 'config.json ')   # 读不出来就报错，绝不当成空的写回去（那样会冲掉其他所有设置）
    if not os.path.isfile(CFG_PATH) and os.path.isfile(CFG_PATH + '.bak'):
        raw = rjson_strict(CFG_PATH + '.bak', 'config.json.bak ')   # 只剩备份时以它为底，别的设置和颜色不能丢
    if isinstance(raw.get('antigravity'), dict):
        raw['antigravity'] = normalize_ag_presets(raw['antigravity'])
    for sec, vals in patch.items():
        if not isinstance(vals, dict):
            raise CouncilError(ui_text(f'设置格式不对：{sec}', f'Invalid settings format: {sec}', f'설정 형식이 잘못되었습니다: {sec}'))
        if sec == 'antigravity':
            vals = normalize_ag_presets(vals)
        for k, v in vals.items():
            if sec in EFFORTS and k in ('model', 'strong_model'):
                if not valid_model(v):
                    raise CouncilError(f'模型名不对：{v}')
            elif sec in EFFORTS and k in ('effort', 'strong_effort'):
                if not isinstance(v, str) or not v:
                    raise CouncilError(ui_text('思考强度无效', 'Invalid reasoning effort', '추론 강도가 잘못되었습니다'))
            elif sec == 'debate' and k == 'moderator':
                if v not in member_engines() + ('none',):
                    raise CouncilError(f'主持人只能是 {" / ".join(member_engines() + ("none",))}：{v}')
            elif sec == 'debate' and k == 'rounds':
                if not (type(v) is int and 0 <= v <= 4):
                    raise CouncilError(ui_text('交叉质询轮数只能是 0–4。', 'Cross-examination rounds must be 0–4.', '교차 질의 라운드는 0–4만 가능합니다.'))
            elif sec == 'debate' and k in ('a', 'b'):
                if v not in member_engines():
                    raise CouncilError(f'辩论双方只能是 {" / ".join(member_engines())}：{v}')
            elif sec == 'antigravity' and k == 'auto_start':
                if not isinstance(v, bool):
                    raise CouncilError(ui_text('auto_start 只能是 true 或 false。', 'auto_start must be true or false.',
                                               'auto_start는 true 또는 false여야 합니다.'))
            elif sec == 'panel' and k == 'auto_open':
                if not isinstance(v, bool):
                    raise CouncilError('auto_open 只能是 true 或 false。')
            elif sec == 'panel' and k == 'open_with':
                if v not in ('app', 'browser'):
                    raise CouncilError('open_with 只能是 app 或 browser。')
            elif sec == 'panel' and k == 'taskbar':
                if v not in ('auto', 'always', 'off'):
                    raise CouncilError('taskbar 只能是 auto / always / off。')
            elif sec == 'panel' and k == 'widget_position':
                if v not in ('taskbar', 'left', 'right', 'top', 'bottom'):
                    raise CouncilError('小窗位置只能是 taskbar / left / right / top / bottom。')
            elif sec == 'panel' and k == 'widget_autohide':   # v4 小窗：贴边时自动缩进屏幕边缘，只留一条细条
                if not isinstance(v, bool):
                    raise CouncilError('widget_autohide 只能是 true 或 false。')
            elif sec == 'panel' and k in ('taskbar_size', 'taskbar_gap'):
                lo, hi = (60, 140) if k == 'taskbar_size' else (60, 160)
                if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                    raise CouncilError(f'{k} 只能是 {lo}–{hi} 的整数。')
            elif sec == 'panel' and k == 'lang':          # v4.1：界面语言（面板、小窗一起跟着变）
                if v not in PANEL_LANGS:
                    raise CouncilError('界面语言只能是 zh / en / ko。')
            elif sec == 'panel' and k == 'palette':       # v4.1：配色方案
                if v not in PANEL_PALETTES:
                    raise CouncilError(f'配色方案只能是 {" / ".join(PANEL_PALETTES)}。')
            elif sec == 'panel' and k == 'colors':        # v4.1：成员颜色覆盖，和已存的合并；'' 表示恢复默认
                v = merge_colors((raw.get('panel') if isinstance(raw.get('panel'), dict) else {}).get('colors'), v)
            else:
                raise CouncilError(f'这一项不能在面板里改：{sec}.{k}')
            if not isinstance(raw.get(sec), dict):
                raw[sec] = {}
            raw[sec][k] = v
        if sec in EFFORTS and vals:
            merged = dict(load_cfg(CFG_PATH)[sec], **raw[sec])
            rows = catalogs[sec]
            models = {r['id']: r for r in rows}
            default = {'claude': 'opus', 'antigravity': 'gemini-4-hydrogen'}.get(sec)
            for prefix in ('', 'strong_'):
                model, effort = merged[prefix + 'model'], merged[prefix + 'effort']
                keys = {prefix + 'model', prefix + 'effort'}
                if not prefix and model == 'auto':
                    keys.add('strong_model')
                if effort == 'auto' or not keys.intersection(vals):
                    continue
                routes = [model, merged['strong_model']] if not prefix and model == 'auto' else [model]
                for route in routes:
                    row = models.get(default, rows[0] if rows else None) if route == 'auto' else models.get(route)
                    supported = row['efforts'] if row else (*EFFORT_ORDER, 'persistent')
                    if route != model and row and not supported:
                        continue   # 自动选模型时可能落到的加强档模型根本没有强度档位（如 Orchestrator）：运行时会注明并照常使用，不拦这次设置
                    if effort not in supported:
                        name = row['label'] if row else route
                        raise CouncilError(ui_text(f'{name} 不支持强度 {effort}', f'{name} does not support {effort} effort',
                                                   f'{name} 모델은 {effort} 강도를 지원하지 않습니다'))
    return raw


# ---------------------------------------------------------------- 发起会商时自动把面板显示出来
def edge_exe():
    pf86, pf = os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'), os.environ.get('ProgramFiles', r'C:\Program Files')
    for p in (program('msedge'), os.path.join(pf86, 'Microsoft', 'Edge', 'Application', 'msedge.exe'),
              os.path.join(pf, 'Microsoft', 'Edge', 'Application', 'msedge.exe')):
        if p and os.path.isfile(p):
            return p
    return None


def open_url(url, app=True, wait_tag=False):
    """app=True：用 Edge 的"应用窗口"打开（没有地址栏，像一个独立的软件）；没有 Edge 就用默认浏览器。
    打开后在后台给新窗口设上会商台的任务栏身份。wait_tag=True：程序退出前一定等它设完（快捷方式启动的进程很快就退出）。"""
    exe = edge_exe() if app and IS_WIN else None
    if exe:
        before = panel_windows()
        if any(is_app for _, is_app in before):   # 只用一个窗口：已经有面板应用窗口就切过去，不再开第二个
            return 'app' if reuse_panel_window(('#' + url.split('#', 1)[1]) if '#' in url else None, activate=True) else None
        subprocess.Popen([exe, f'--app={url}', '--window-size=1340,900'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True, creationflags=DETACHED)
        threading.Thread(target=tag_new_panel_window, args=(before,), daemon=not wait_tag).start()
        return 'app'
    if IS_WIN:
        os.startfile(url)
    else:
        import webbrowser
        webbrowser.open(url)
    return 'browser'


# ---------------------------------------------------------------- 桌面 / 开始菜单快捷方式，以及面板窗口在任务栏上的身份
# 面板窗口是 Edge 的"应用窗口"。给它和快捷方式设同一个 AppUserModelID，任务栏就把两者当成同一个程序：
# 把快捷方式固定到任务栏后，打开的面板窗口归在这个图标下；直接在任务栏上"固定"开着的面板窗口，固定的也是会商台的启动命令。
APP_ID = 'AICouncil.Panel'
APP_NAME = 'Roundbench'
APP_NAME_EN = 'Roundbench'
APP_NAME_KO = '라운드벤치'


def app_name():
    return ui_text(APP_NAME, APP_NAME_EN, APP_NAME_KO)


APP_OLD_NAMES = ('AI 会商台', '白宫')   # 改过名：旧名字的窗口（升级那一刻还开着的）也认得，旧快捷方式会被换掉
APP_ICON = os.path.join(HOME, '面板素材', '图标.ico')
APP_LNK = APP_NAME + '.lnk'


def panel_icon_version():
    folder = Path(APP_ICON).parent
    stamps = [(p.name, file_stamp(p)) for p in sorted(folder.glob('图标*')) if p.is_file()]
    return hashlib.sha256(repr(stamps).encode()).hexdigest()[:16]


def version_panel_icons(body, version):
    return re.sub(rb'(?<=\?icon=)[0-9a-f]+', version.encode('ascii'), body)



def launcher_command():
    """快捷方式运行的命令：pythonw（不弹黑框）-X utf8 council.py panel --app。"""
    d = os.path.dirname(sys.executable)
    exe = os.path.join(d, 'pythonw.exe')
    return (exe if os.path.isfile(exe) else sys.executable), f'-X utf8 "{os.path.abspath(__file__)}" panel --app'


def panel_windows():
    """已经开着的面板窗口：[(窗口句柄, 是不是应用窗口)]。应用窗口的标题就是软件名字；
    普通 Edge 窗口当前标签页是面板时，标题是"软件名字 - …"。"""
    if not IS_WIN:
        return []
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _):
        try:
            n = u.GetWindowTextLengthW(h)
            if u.IsWindowVisible(h) and 0 < n < 400:
                t = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(h, t, n + 1)
                c = ctypes.create_unicode_buffer(64)
                u.GetClassNameW(h, c, 64)
                names = (APP_NAME, APP_NAME_EN, APP_NAME_KO) + APP_OLD_NAMES
                if c.value == 'Chrome_WidgetWin_1' and (t.value in names or t.value.startswith(tuple(x + ' - ' for x in names))):
                    out.append((h, t.value in names))
        except Exception:
            pass
        return True
    u.EnumWindows(each, 0)
    return sorted(out, key=lambda x: not x[1])   # 应用窗口排前面


def focus_window(h):
    """把窗口还原（如果最小化了）并切到最前面。"""
    try:
        import ctypes
        u = ctypes.windll.user32
        if u.IsIconic(h):
            u.ShowWindow(h, 9)          # SW_RESTORE
        u.ShowWindow(h, 5)              # SW_SHOW
        return bool(u.SetForegroundWindow(h))
    except Exception:
        return False


@functools.lru_cache(maxsize=None)
def _window_icon(path, width, height):
    import ctypes
    from ctypes import wintypes as W
    load = ctypes.windll.user32.LoadImageW
    load.argtypes = [W.HINSTANCE, W.LPCWSTR, W.UINT, ctypes.c_int, ctypes.c_int, W.UINT]
    load.restype = W.HANDLE
    return load(None, path, 1, width, height, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE


def _set_window_icons(hwnd):
    import ctypes
    from ctypes import wintypes as W
    u = ctypes.windll.user32
    send = u.SendMessageTimeoutW
    send.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT, ctypes.POINTER(ctypes.c_size_t)]
    send.restype = W.LPARAM
    for kind, x, y in ((0, 49, 50), (1, 11, 12)):  # ICON_SMALL / ICON_BIG, system icon metrics
        icon = _window_icon(APP_ICON, u.GetSystemMetrics(x), u.GetSystemMetrics(y))
        if icon:
            send(hwnd, 0x80, kind, icon, 2, 1000, None)  # WM_SETICON, SMTO_ABORTIFHUNG


def tag_panel_window(h):
    """给面板应用窗口设上会商台自己的任务栏身份（AppUserModelID）和"重新启动"命令、名字、图标。"""
    if IS_WIN and os.path.isfile(APP_ICON):
        _set_window_icons(h)
    try:
        import pythoncom
        from win32com.propsys import propsys, pscon
        exe, args = launcher_command()
        st = propsys.SHGetPropertyStoreForWindow(h, propsys.IID_IPropertyStore)
        vals = [(pscon.PKEY_AppUserModel_RelaunchCommand, f'"{exe}" {args}'),
                (pscon.PKEY_AppUserModel_RelaunchDisplayNameResource, app_name())]
        if os.path.isfile(APP_ICON):
            vals.append((pscon.PKEY_AppUserModel_RelaunchIconResource, APP_ICON + ',0'))
        vals.append((pscon.PKEY_AppUserModel_ID, APP_ID))   # 身份最后设：任务栏在身份变化时读取上面几项
        for k, v in vals:
            st.SetValue(k, propsys.PROPVARIANTType(v, pythoncom.VT_LPWSTR))
        st.Commit()
        return True
    except Exception:
        return False


def tag_new_panel_window(before=(), wait=12.0):
    """等新打开的面板应用窗口出现（最多 wait 秒），给它设上任务栏身份。"""
    old = {h for h, _ in before}
    end = time.time() + wait
    while time.time() < end:
        for h, is_app in panel_windows():
            if is_app and h not in old:
                time.sleep(0.4)          # 等 Edge 自己设完窗口属性，再覆盖成会商台的
                tag_panel_window(h)
                return h
        time.sleep(0.25)
    return None


def shortcut_dirs():
    """桌面和开始菜单"程序"文件夹（按系统设置取，桌面被 OneDrive 接管时也对）。"""
    try:
        from win32com.shell import shell, shellcon
        return [shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0),
                shell.SHGetFolderPath(0, shellcon.CSIDL_PROGRAMS, None, 0)]
    except Exception:
        home = os.path.expanduser('~')
        return [os.path.join(home, 'Desktop'),
                os.path.join(os.environ.get('APPDATA', home), 'Microsoft', 'Windows', 'Start Menu', 'Programs')]


def write_lnk(path, exe, args, desc, app_id=None):
    stage = os.path.join(os.path.dirname(path), uuid.uuid4().hex + '.lnk')
    try:
        _save_lnk(stage, exe, args, desc, app_id)
        os.replace(stage, path)
    finally:
        if os.path.exists(stage):
            os.unlink(stage)


def _set_lnk_app_id(path, app_id):
    """Set System.AppUserModel.ID without rewriting an already correctly grouped shortcut."""
    import ctypes as ct
    from ctypes import wintypes as wt
    from uuid import UUID

    class PropertyKey(ct.Structure):
        _fields_ = [('fmtid', ct.c_byte * 16), ('pid', wt.DWORD)]

    class StringPropVariant(ct.Structure):
        _fields_ = [('vt', wt.WORD), ('reserved', wt.WORD * 3), ('value', wt.LPWSTR), ('padding', ct.c_void_p)]

    iid = UUID('886d8eeb-8cf2-4446-8d02-cdba1dbdcf99').bytes_le  # IPropertyStore
    key = PropertyKey((ct.c_byte * 16).from_buffer_copy(UUID('9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3').bytes_le), 5)
    value = StringPropVariant(vt=31, value=app_id)  # VT_LPWSTR
    store = ct.c_void_p()
    init = ct.windll.ole32.CoInitialize(None)
    try:
        ct.oledll.shell32.SHGetPropertyStoreFromParsingName(ct.c_wchar_p(path), None, 2, iid, ct.byref(store))  # GPS_READWRITE
        table = ct.cast(store, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
        try:
            current = StringPropVariant()
            get_value = ct.WINFUNCTYPE(ct.HRESULT, ct.c_void_p, ct.POINTER(PropertyKey), ct.POINTER(StringPropVariant))(table[5])
            get_value(store, ct.byref(key), ct.byref(current))
            try:
                if current.vt == 31 and current.value == app_id:
                    return
            finally:
                ct.windll.ole32.PropVariantClear(ct.byref(current))
            set_value = ct.WINFUNCTYPE(ct.HRESULT, ct.c_void_p, ct.POINTER(PropertyKey), ct.POINTER(StringPropVariant))(table[6])
            commit = ct.WINFUNCTYPE(ct.HRESULT, ct.c_void_p)(table[7])
            set_value(store, ct.byref(key), ct.byref(value))
            commit(store)
        finally:
            ct.WINFUNCTYPE(wt.ULONG, ct.c_void_p)(table[2])(store)  # IUnknown.Release
    finally:
        if init in (0, 1):
            ct.windll.ole32.CoUninitialize()


def _save_lnk(path, exe, args, desc, app_id):
    """写一个 .lnk 快捷方式。有 pywin32 时连任务栏身份（AppUserModelID）一起写上；没有就用系统自带的 WScript.Shell。"""
    try:
        import pythoncom
        from win32com.shell import shell
        from win32com.propsys import propsys, pscon
        pythoncom.CoInitialize()
        lk = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
        lk.SetPath(exe)
        lk.SetArguments(args)
        lk.SetWorkingDirectory(HOME)
        lk.SetDescription(desc)
        if os.path.isfile(APP_ICON):
            lk.SetIconLocation(APP_ICON, 0)
        if app_id:
            ps = lk.QueryInterface(propsys.IID_IPropertyStore)
            ps.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(app_id, pythoncom.VT_LPWSTR))
            ps.Commit()
        persist = lk.QueryInterface(pythoncom.IID_IPersistFile)
        persist.Save(path, 0)
        persist.Load(path)
        target = lk.GetPath(shell.SLGP_RAWPATH)[0]
        if os.path.normcase(target) != os.path.normcase(exe) or lk.GetArguments() != args:
            raise CouncilError(ui_text('快捷方式核对失败', 'Shortcut verification failed', '바로 가기 확인 실패') + ' ' + path)
    except ImportError:
        q = lambda s: "'" + str(s).replace("'", "''") + "'"
        ps1 = os.path.join(tempfile.gettempdir(), f'council-lnk-{uuid.uuid4().hex}.ps1')
        with open(ps1, 'w', encoding='utf-8-sig') as f:
            f.write(f"$ErrorActionPreference = 'Stop'\n$ws = New-Object -ComObject WScript.Shell\n$s = $ws.CreateShortcut({q(path)})\n"
                    f"$s.TargetPath = {q(exe)}\n$s.Arguments = {q(args)}\n$s.WorkingDirectory = {q(HOME)}\n"
                    f"$s.Description = {q(desc)}\n"
                    + (f"$s.IconLocation = {q(APP_ICON + ',0')}\n" if os.path.isfile(APP_ICON) else '') + f"$s.Save()\n$r = $ws.CreateShortcut({q(path)})\n"
                    + f"if ($r.TargetPath -ine {q(exe)} -or $r.Arguments -cne {q(args)}) {{ exit 1 }}\n")
        try:
            subprocess.run([POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ps1],
                           check=True, capture_output=True, timeout=60, creationflags=NO_WINDOW)
            if app_id:
                _set_lnk_app_id(path, app_id)
        except (OSError, subprocess.SubprocessError) as exc:   # 含超时（TimeoutExpired）
            raise CouncilError(ui_text('快捷方式核对失败', 'Shortcut verification failed', '바로 가기 확인 실패') + ' ' + path) from exc
        finally:
            try:
                os.remove(ps1)
            except OSError:
                pass


def _shortcut_target(path, *, timeout=10):
    try:
        import pythoncom
        from win32com.shell import shell
    except ImportError:
        command = ("$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
                   "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:COUNCIL_LINK); "
                   "ConvertTo-Json -Compress -InputObject @($s.TargetPath,$s.Arguments)")
        result = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-Command', command],
                                env=dict(os.environ, COUNCIL_LINK=os.fspath(path)), capture_output=True,
                                check=True, timeout=timeout, creationflags=NO_WINDOW)
        return json.loads(result.stdout.decode('utf-8-sig'))
    pythoncom.CoInitialize()
    try:
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
        link.QueryInterface(pythoncom.IID_IPersistFile).Load(os.fspath(path))
        return link.GetPath(shell.SLGP_RAWPATH)[0], link.GetArguments()
    except pythoncom.com_error as exc:
        raise OSError(str(exc)) from exc
    finally:
        pythoncom.CoUninitialize()


def owns_shortcut(path, args):
    """Only links launching this installation's panel or widget may be changed."""
    if os.path.islink(path) or not os.path.isfile(path):
        return False
    try:
        target, actual = _shortcut_target(path)
        return (os.path.basename(target).lower() in ('python.exe', 'pythonw.exe')
                and os.path.normcase(actual.strip()) == os.path.normcase(args))
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def migrate_pinned_shortcut(directory, filename, aliases, args, app_id=None):
    dest = os.path.join(directory, filename)
    if os.path.lexists(dest):
        return
    for alias in aliases:
        old = os.path.join(directory, alias)
        if owns_shortcut(old, args):
            # Rename the existing pin, preserving its identity, target and property store.
            # Inform Explorer of the rename instead of removing and recreating the pin.
            import ctypes
            try:
                if app_id:
                    _set_lnk_app_id(old, app_id)
                os.rename(old, dest)
            except OSError:
                print(ui_text('已保留原任务栏固定项', 'Kept the original taskbar pin', '기존 작업 표시줄 고정을 유지했습니다') + ' · ' + old, file=sys.stderr)
                return
            ctypes.windll.shell32.SHChangeNotify(1, 0x1005, ctypes.c_wchar_p(old), ctypes.c_wchar_p(dest))
            return


def make_shortcuts(remove=False, *, existing_only=False):
    """Create or migrate this installation's links. An upgrade only migrates existing entries."""
    if not IS_WIN:
        raise CouncilError('快捷方式只支持 Windows。')
    done = []
    exe, args = launcher_command()
    name = app_name()
    aliases = tuple(dict.fromkeys(n for n in (*APP_OLD_NAMES, APP_NAME, APP_NAME_KO) if n != name))
    description = ui_text('打开 Roundbench（Claude、Codex、Antigravity 三方会商）', 'Open Roundbench', '라운드벤치 열기')
    for d in shortcut_dirs():
        path = os.path.join(d, name + '.lnk')
        old = [os.path.join(d, n + '.lnk') for n in aliases]
        old = [p for p in old if owns_shortcut(p, args)]
        current = owns_shortcut(path, args)
        if remove:
            for p in old + ([path] if current else []):
                os.remove(p)
                done.append(p)
            continue
        if os.path.lexists(path) and not current:
            print(ui_text('已保留其他快捷方式', 'Kept the existing unrelated shortcut', '기존의 다른 바로 가기를 유지했습니다') + ' · ' + path, file=sys.stderr)
            continue
        if existing_only and not old:
            continue
        os.makedirs(d, exist_ok=True)
        write_lnk(path, exe, args, description, APP_ID)
        for p in old:
            if owns_shortcut(p, args):
                Path(p).unlink(missing_ok=True)
        done.append(path)
    if not remove and os.environ.get('APPDATA'):
        pinned = os.path.join(os.environ['APPDATA'], 'Microsoft', 'Internet Explorer', 'Quick Launch', 'User Pinned', 'TaskBar')
        migrate_pinned_shortcut(pinned, name + '.lnk', [n + '.lnk' for n in aliases], args, APP_ID)
        widget = ui_text(*TASKBAR_LINK_NAMES)
        migrate_pinned_shortcut(pinned, widget, TASKBAR_OLD_LINK_NAMES + TASKBAR_LINK_NAMES, f'-X utf8 "{TASKBAR_PY}"')
    if not remove and (load_cfg().get('panel') or {}).get('taskbar') == 'always':
        taskbar_startup(True)
    if not remove:
        try:
            subprocess.run([windows_program('System32', 'ie4uinit.exe'), '-show'], timeout=5, creationflags=NO_WINDOW, capture_output=True)
        except (OSError, subprocess.SubprocessError):
            pass
    return done


# ---------------------------------------------------------------- 任务栏小窗（三个角色贴在任务栏左边，见 任务栏小窗.py）
TASKBAR_PY = os.path.join(HOME, '任务栏小窗.py')
TASKBAR_STATE = os.path.join(HOME, '任务栏小窗.json')
TASKBAR_LINK_NAMES = ('Roundbench 小窗.lnk', 'Roundbench Widget.lnk', '라운드벤치 위젯.lnk')
TASKBAR_OLD_LINK_NAMES = ('白宫小窗.lnk', 'AI 会商台小窗.lnk')


def _refresh_taskbar():
    """通知本安装已登记的小窗重读快照，不激活窗口。"""
    if not IS_WIN:
        return
    import ctypes
    try:
        info = _aux_object(TASKBAR_STATE, repair=False)
        hwnd = info.get('hwnd')
        if type(hwnd) is int and hwnd:
            owner = ctypes.c_ulong()
            user = ctypes.windll.user32
            user.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(owner))
            if owner.value and owner.value == info.get('pid'):
                user.PostMessageW(ctypes.c_void_p(hwnd), 0x8004, 0, 0)
    except (OSError, CouncilError):
        pass


def ensure_taskbar():
    """把任务栏小窗叫起来（已经在运行就什么也不做）；发起会商时、打开面板时调用。任何问题都不影响会商本身。"""
    try:
        if not IS_WIN or DEPTH > 0 or not PANEL_ON or not os.path.isfile(TASKBAR_PY) or (load_cfg().get('panel') or {}).get('taskbar', 'auto') == 'off':
            return False
        info = _aux_object(TASKBAR_STATE)
        # 记着启动时间的，核对进程号和启动时间就够了（小窗只在启动时写一次状态文件，开满 6 小时后每次提问都白起一个进程）；
        # 旧格式没有启动时间的，才靠「状态文件够新」防进程号被别的程序占用
        if (info.get('pid') and pid_alive(info['pid'])
                and (info['birth'] and pid_birth(info['pid']) == info['birth'] if 'birth' in info
                     else time.time() - os.path.getmtime(TASKBAR_STATE) < 6 * 3600)):
            return True
        exe, _ = launcher_command()          # 就算判断错了也没关系：小窗自己有互斥，第二个会马上退出
        start_detached([exe, '-X', 'utf8', TASKBAR_PY], HOME, flags=DETACHED | NO_WINDOW)   # 不跟着发起的窗口一起被关掉
        return True
    except Exception:
        return False


def taskbar_startup(on):
    """"一直显示"：开机后也显示（在"启动"文件夹里放一个快捷方式）；换成别的显示方式时把它去掉。"""
    if not IS_WIN:
        return
    try:
        from win32com.shell import shell, shellcon
        d = shell.SHGetFolderPath(0, shellcon.CSIDL_STARTUP, None, 0)
    except Exception:
        d = os.path.join(os.environ.get('APPDATA', os.path.expanduser('~')), 'Microsoft', 'Windows', 'Start Menu', 'Programs', 'Startup')
    current = ui_text(*TASKBAR_LINK_NAMES)
    args = f'-X utf8 "{TASKBAR_PY}"'
    if on:
        path = os.path.join(d, current)
        if os.path.lexists(path) and not owns_shortcut(path, args):
            return
        os.makedirs(d, exist_ok=True)   # 「启动」文件夹不存在时先建，不然开机启动悄悄没设成
        exe, _ = launcher_command()
        write_lnk(path, exe, args, ui_text('Roundbench 任务栏小窗', 'Roundbench taskbar widget', '라운드벤치 작업 표시줄 위젯'))
    for name in TASKBAR_LINK_NAMES + TASKBAR_OLD_LINK_NAMES:
        path = os.path.join(d, name)
        if (not on or name != current) and owns_shortcut(path, args):
            os.remove(path)


def apply_taskbar(mode):
    """显示方式改了以后：auto 只在干活时显示 / always 一直显示（开机后也显示）/ off 不显示（运行中的小窗 2 秒内自己退出）。"""
    try:
        taskbar_startup(mode == 'always')
    except Exception:
        pass
    if mode != 'off':
        ensure_taskbar()


def set_taskbar_mode(mode):
    if mode not in ('auto', 'always', 'off'):
        raise CouncilError('显示方式只能是 auto / always / off。')
    write_cfg({'panel': {'taskbar': mode}})
    apply_taskbar(mode)


def panel_viewer_age():
    """面板页面最近一次来取数据距今多少秒；没有页面开着（或面板服务没运行）时为 None。"""
    info = _server_registration()
    if not info.get('port') or not pid_alive(info.get('pid')):
        return None
    try:
        from urllib import request
        op = request.build_opener(request.ProxyHandler({}))
        with op.open(f'http://127.0.0.1:{info["port"]}/api/ping', timeout=3) as r:
            return json.loads(r.read().decode('utf-8')).get('viewer_age')
    except Exception:
        return None


def request_nav(where):
    """把导航目标和用户点击标记一起交给已开着的面板。"""
    if not valid_panel_goto(where):
        return False
    try:
        with edit_panel_state() as ps:
            ps['nav'] = {'hash': where, 'ts': round(time.time(), 3)}
        return bool(write_panel())
    except Exception:
        return False


def show_panel_window(h, activate=False):
    """把已经开着的面板窗口拿到最前面：最小化了先还原。activate=False 时不抢键盘焦点（正在写文档的人不会被打断），
    任务栏按钮闪一下提醒。"""
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        if activate:
            return focus_window(h)
        if u.IsIconic(h):
            u.ShowWindow(h, 4)                       # SW_SHOWNOACTIVATE：还原但不激活
        u.SetWindowPos(h, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0040)   # HWND_TOP，不移动、不改大小、不激活、显示

        class FLASHWINFO(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.UINT), ('hwnd', wintypes.HWND), ('dwFlags', wintypes.DWORD),
                        ('uCount', wintypes.UINT), ('dwTimeout', wintypes.DWORD)]
        u.FlashWindowEx(ctypes.byref(FLASHWINFO(ctypes.sizeof(FLASHWINFO), h, 0x2, 2, 0)))   # FLASHW_TRAY 两下
        return True
    except Exception:
        return False


def reuse_panel_window(where=None, activate=False):
    """只用一个面板窗口：已经开着就拿到前面（并跳到 where），返回 True；没有开着返回 False。"""
    wins = panel_windows()
    if not wins:
        return False
    h, is_app = wins[0]
    if is_app:
        tag_panel_window(h)
    focused = show_panel_window(h, activate)
    return bool(request_nav(where)) if where else bool(focused)


def ensure_panel(job_id=None):
    """有人发起会商时把面板显示出来。始终只用一个窗口：已经开着（哪怕最小化了）就把它拿到前面、切到工作室，
    不再开第二个；真的没有窗口时才打开一个。3 分钟内自动打开过也不再新开，免得连续提问时一直弹窗。
    config.json 的 panel.auto_open=false 可以关掉。"""
    pc = load_cfg().get('panel') or {}
    if not pc.get('auto_open', True) or DEPTH > 0:
        return None
    age = panel_viewer_age()   # 先问：panel_url 可能把旧服务换成新的，新服务还不知道有页面开着，会误以为没人在看、再弹一个窗口
    try:
        url = panel_url(start=True)
    except CouncilError:
        return None
    if reuse_panel_window('#studio=1'):
        return 'reused'
    if age is not None and age < 90:     # 面板开在普通浏览器的后台标签页里（找不到窗口，但页面还在取数据）
        request_nav('#studio=1')
        return 'already'
    try:
        with edit_panel_state() as ps:
            if time.time() - ps.get('auto_opened_ts', 0) < 180:
                return 'cooldown'
            ps['auto_opened_ts'] = time.time()
    except (CouncilError, OSError):
        pass
    try:
        return open_url(url + ('#job=' + urllib.parse.quote(job_id) if job_id else ''), pc.get('open_with', 'app') == 'app')
    except Exception:
        return None


# ---------------------------------------------------------------- 面板的本机网址（只在本机）
# 直接双击 面板.html 在普通浏览器里就能用；但有的预览窗口（例如 Claude 应用里的预览）不会加载本地文件，
# 面板就是空的。council panel --serve 会在 127.0.0.1 上提供面板，在哪里打开都能正常显示。
SERVER_FILE = os.path.join(HOME, '面板服务.json')
SERVER_LOCK = os.path.join(HOME, '面板服务.lock')


def file_stamp(path):
    """文件的指纹（修改时间 + 大小）；读不到时为空字符串。"""
    try:
        st = os.stat(path)
        return f'{st.st_mtime_ns:x}-{st.st_size:x}'
    except OSError:
        return ''


def code_stamp():
    """硬盘上 council.py 现在的指纹。面板服务启动时记下自己载入的那一份（LOADED_CODE），
    两者不同就说明会商台升级过、正在运行的面板服务还是旧代码，下次打开面板时会自动换成新的。"""
    # 只看文件指纹、不带内存里的 VERSION：一直开着的进程（例如 MCP 服务）内存里还是旧版本号，
    # 带上它就永远对不上，每次会商都会重启一遍面板服务。改版本号本身也会改变文件指纹
    return file_stamp(os.path.abspath(__file__))


LOADED_CODE = code_stamp()


def _mcp_clients(ps):
    clients = ps.get('mcp_clients')
    if not isinstance(clients, dict):
        return {}
    return {pid: info for pid, info in clients.items()
            if isinstance(pid, str) and pid.isdecimal() and len(pid) <= 10 and 0 < int(pid) <= 0xffffffff
            and isinstance(info, dict) and isinstance(info.get('birth'), str) and info['birth'].isdecimal()
            and len(info['birth']) <= 20 and all(isinstance(info.get(k, ''), str) for k in ('app', 'version', 'code', 'entry'))}


def register_mcp_client(app, entry_stamp):
    pid = os.getpid()
    try:
        with edit_panel_state() as ps:
            clients = {k: v for k, v in _mcp_clients(ps).items() if pid_alive(k)}
            clients[str(pid)] = dict(birth=pid_birth(pid), version=VERSION, code=LOADED_CODE, entry=entry_stamp, app=app[:80])
            ps['mcp_clients'] = clients
    except (OSError, CouncilError):
        pass


def _python_client_processes():
    # 可选的本机进程接口；没有 psutil 的独立安装走 Windows 自带的 CIM。
    import psutil
    paths = {os.path.normcase(os.path.join(HOME, f)): kind for f, kind in
             (('mcp_server.py', 'mcp'), ('任务栏小窗.py', 'widget'))}
    rows = []
    for proc in psutil.process_iter(['name']):
        try:
            if not (proc.info['name'] or '').lower().startswith('python'):
                continue
            args = iter(proc.cmdline()[1:])
            for arg in args:
                if arg == '-X':
                    next(args, None)
                elif arg in ('-u', '-B', '-I', '-Xutf8'):
                    continue
                else:
                    break
            else:
                continue
            if os.path.basename(arg).lower() not in ('mcp_server.py', '任务栏小窗.py') or '--preview' in args:
                continue
            path = arg if os.path.isabs(arg) else os.path.join(proc.cwd(), arg)
            kind = paths.get(os.path.normcase(os.path.normpath(path)))
            birth = pid_birth(proc.pid) if kind else None
            if not birth:
                continue
            app = ''
            for parent in proc.parents():
                name = os.path.splitext(parent.name())[0]
                if name.lower() in ('claude', 'codex', 'antigravity'):
                    app = name
                    break
            rows.append(dict(kind=kind, pid=proc.pid, birth=birth, app=app))
        except (psutil.Error, OSError):
            continue
    return rows


def _client_processes():
    """查询本安装的 Python 脚本及宿主进程名。命令行不写日志或面板数据。"""
    if not IS_WIN or not os.path.isfile(os.path.join(HOME, 'mcp_server.py')):
        return []
    try:
        return _python_client_processes()
    except (ImportError, OSError):
        pass
    script = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$root = [regex]::Escape($env:COUNCIL_CLIENT_ROOT)
$pattern = '^(?:"[^"]+"|\S+)(?:\s+-(?:[uBI]|X\s+utf8))*\s+"?' + $root + '\\(mcp_server|任务栏小窗)\.py"?(?:\s|$)'
$rows = foreach ($p in (Get-CimInstance Win32_Process -Filter "Name LIKE 'python%.exe'")) {
  if ($p.CommandLine -notmatch $pattern -or $p.CommandLine -match '\s--preview(?:\s|$)') { continue }
  $kind = if ($Matches[1] -eq 'mcp_server') {'mcp'} else {'widget'}
  $id = $p.ParentProcessId
  $app = ''
  for ($i = 0; $id -and $i -lt 6; $i++) {
    $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$id" -Property Name,ParentProcessId
    if (!$parent) { break }
    $name = [IO.Path]::GetFileNameWithoutExtension($parent.Name)
    if ($name -in 'Claude','Codex','Antigravity') { $app = $name; break }
    $id = $parent.ParentProcessId
  }
  [pscustomobject]@{kind=$kind; pid=$p.ProcessId; birth=$p.CreationDate.ToFileTimeUtc().ToString(); app=$app}
}
ConvertTo-Json -InputObject @($rows) -Compress
"""
    try:
        result = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-Command', script], check=True,
                                capture_output=True, timeout=8, creationflags=NO_WINDOW,
                                env=dict(os.environ, COUNCIL_CLIENT_ROOT=os.path.abspath(HOME)))
        return json.loads(result.stdout.decode('utf-8-sig'))
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def detect_stale_clients():
    ps = _aux_object(PANEL_STATE)
    clients = _mcp_clients(ps)
    pending = []
    observed = {r['pid']: r for r in _client_processes()}
    for pid, info in clients.items():
        observed.setdefault(int(pid), dict(kind='mcp', pid=int(pid), birth=info['birth'], app=info.get('app', '')))
    for row in observed.values():
        kind = row['kind']
        path = os.path.join(HOME, 'mcp_server.py' if kind == 'mcp' else '任务栏小窗.py')
        birth = pid_birth(row['pid'])
        # WMI 的创建时间只精确到微秒；内核的 FILETIME 还多一位。
        if not birth or not str(row.get('birth')).isdecimal() or abs(int(birth) - int(row['birth'])) >= 10:
            continue
        info = clients.get(str(row['pid']), {}) if kind == 'mcp' else (_aux_object(TASKBAR_STATE))
        if kind == 'widget' and info.get('pid') == row['pid'] and 'birth' in info and info['birth'] != birth:
            continue
        if (kind == 'mcp' and info.get('birth') != birth) or (kind == 'widget' and info.get('pid') != row['pid']):
            info = {}
        if info.get('code') and info.get('entry'):
            stale = (info['code'], info['entry']) != (LOADED_CODE, file_stamp(path))
        else:
            try:
                changed = max(os.path.getmtime(p) for p in (path, os.path.join(HOME, 'council.py')))
            except OSError:
                continue
            stale = (int(birth) - 116444736000000000) / 1e7 < changed
        if stale:
            item = dict(kind=kind, pid=row['pid'], birth=birth)
            for field, value in (('app', info.get('app') or row.get('app')), ('version', info.get('version'))):
                if value:
                    item[field] = value
            pending.append(item)
    return pending


def stale_client_list(ps):
    """还活着、还在用旧代码的客户端，按（种类, 程序, 版本）合并；同一组有几个进程（几个会话）就记 n（只有一个时不写）。"""
    result, seen = [], {}
    rows = ps.get('stale_clients')
    for row in rows if isinstance(rows, list) else []:
        if (not isinstance(row, dict) or row.get('kind') not in ('widget', 'mcp')
                or type(row.get('pid')) is not int or not 0 < row['pid'] <= 0xffffffff
                or not isinstance(row.get('birth'), str) or not row['birth']
                or not all(isinstance(row.get(k, ''), str) for k in ('app', 'version'))):
            continue
        if pid_birth(row['pid']) == row['birth']:
            item = {k: row[k] for k in ('kind', 'app', 'version') if k in row}
            key = tuple(sorted(item.items()))
            if key in seen:
                seen[key]['n'] = seen[key].get('n', 1) + 1
            else:
                seen[key] = item
                result.append(item)
    return result


def panel_asset_files():
    """面板运行时会加载的脚本（三维场景、数据图、共享的成员 / 配色 / 语言表）。
    任何一个更新，已经开着的面板在下次轮询时都会自动刷新。"""
    base = os.path.join(HOME, '面板素材')
    files = []
    for folder in (base, *(os.path.join(base, n) for n in ('场景', '视图', '语言'))):   # 直接列出文件夹里的全部 .js，新加的脚本不会漏
        try:
            files += sorted(os.path.join(folder, n) for n in os.listdir(folder) if n.endswith('.js'))
        except OSError:
            pass
    return files
# v4：面板素材下有子文件夹（场景/、视图/、vendor/three/addons/…、任务栏/），最多 5 层；"." ".." 段在请求处理里另外拒绝
PANEL_FILES =re.compile(r'^/(?:面板\.html|面板\.webmanifest|面板素材/语言/安装-(?:en|ko)\.webmanifest|面板数据\.js|面板索引\.js|面板统计\.js|面板素材/(?:[^/\\]+/){0,5}[^/\\]+\.(?:svg|webp|png|js|woff2?)'
                         r'|会商记录/[^/\\]+/view\.js|话题/[^/\\]+\.view\.js)$')
CTYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.svg': 'image/svg+xml',
          '.webp': 'image/webp', '.png': 'image/png', '.txt': 'text/plain; charset=utf-8',
          '.woff': 'font/woff', '.woff2': 'font/woff2',   # v4.1：面板自带的韩文字体子集（面板素材/fonts/）
          '.webmanifest': 'application/manifest+json; charset=utf-8'}
_INLINE_SCRIPT = re.compile(r'<script(?:\s+type="importmap")?>(.*?)</script>', re.S)   # 内联脚本（含 v4 的 import map）都要算哈希


def panel_csp(html_bytes):
    """面板页面的内容安全策略（CSP，由浏览器执行），第二道防线：就算哪天回答里混进了能注入 HTML 的内容，
    onfocus= 这类内联事件、javascript: 网址、别处来的脚本也都不会执行。
    只放行页面里现有的内联 <script>（按内容算 sha256，改了 面板.html 会自动跟上）和本机的脚本文件；
    样式允许内联（页面里大量用 style="…"），字体来自 Google Fonts，头像是 data: 图片。
    注意：面板.html 里不要写 onclick="…" 这种内联事件（会被拦下），事件一律在脚本里绑定。"""
    import base64
    import hashlib
    # 浏览器解析之前会把 \r\n、\r 统一成 \n，哈希要按统一后的内容算才对得上
    text = html_bytes.decode('utf-8', 'replace').replace('\r\n', '\n').replace('\r', '\n')
    hashes = ''.join(" 'sha256-" + base64.b64encode(hashlib.sha256(m.group(1).encode('utf-8')).digest()).decode('ascii') + "'"
                     for m in _INLINE_SCRIPT.finditer(text))
    return ("default-src 'self'; script-src 'self'" + hashes + "; style-src 'self' 'unsafe-inline'; "
            "font-src 'self'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def open_in_explorer(body):
    """面板里的"打开文件夹"：只能打开会商台自己的文件夹（某条记录、某个话题文件、会商台主文件夹）。"""
    if body.get('record'):
        rid = str(body['record'])
        d = os.path.join(REC_DIR, rid)
        if rid != os.path.basename(rid) or not os.path.isdir(d):
            raise CouncilError(ui_text('找不到这条记录。', 'Record not found.', '해당 기록을 찾을 수 없습니다.'))
        os.startfile(d) if IS_WIN else subprocess.Popen(['xdg-open', d])
        return d
    if body.get('topic'):
        key = str(body['topic'])
        f = os.path.join(TOPIC_DIR, key + '.md')
        if key != os.path.basename(key) or not os.path.isfile(f):
            raise CouncilError(ui_text('找不到这个话题。', 'Topic not found.', '해당 주제를 찾을 수 없습니다.'))
        if IS_WIN:
            subprocess.Popen([windows_program('explorer.exe'), '/select,', f])
        return f
    os.startfile(HOME) if IS_WIN else subprocess.Popen(['xdg-open', HOME])
    return HOME


# ---------------------------------------------------------------- 远程查看（手机）：经 Tailscale 私人网络，只读
# 面板服务本身始终只在 127.0.0.1 上监听；"tailscale serve" 把 https://<这台电脑>.<你的网络>.ts.net 转发进来。
# 只有你自己 Tailscale 网络里的设备能连到这个网址；会商台再核对一遍是不是你本人（Tailscale 带来的登录名），
# 或者带着会商台给的访问口令。手机上只能看，不能删除记录、改设置、打开文件夹。
REMOTE_FILE = os.path.join(HOME, '远程访问.json')   # 开关、网址、访问口令。只在这台电脑上，不要分享
TS_GUIDE = ('需要先在电脑和手机上装 Tailscale（免费；它建一个只有你自己设备能进的加密网络）：\n'
            '  1. 电脑：打开 https://tailscale.com/download ，下载安装，用 Google / 微软 / GitHub 等账号登录；\n'
            '  2. 手机：在 App Store 或 Google Play 搜 Tailscale，安装后用同一个账号登录；\n'
            '  3. 回到面板"设置 → 手机远程查看"点开启，或在终端运行 council remote on。')
_RC = {'t': 0, 'v': {}}


def _remote_registration():
    def valid(rc):
        if not (rc.get('enabled') or rc.get('pending')):
            return True
        return (type(rc.get('port')) is int and 1 <= rc['port'] <= 65535 and isinstance(rc.get('dns'), str)
                and bool(rc['dns']) and isinstance(rc.get('owner', ''), str) and isinstance(rc.get('token', ''), str))
    return _aux_object(REMOTE_FILE, valid)


def _server_registration():
    for path in (SERVER_FILE, SERVER_FILE + '.local'):
        info = _aux_object(path)
        if info.get('port') and (not info.get('pid') or pid_alive(info['pid'])) and _panel_identity(info):
            return info
    return {}


def remote_cfg(fresh=False):
    if fresh or time.time() - _RC['t'] > 5:
        _RC.update(t=time.time(), v=_remote_registration())
    return _RC['v']


def tailscale_exe():
    for p in (program('tailscale'), os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Tailscale', 'tailscale.exe')):
        if p and os.path.isfile(p):
            return p
    return None


def tailscale_status():
    """{dns: 这台电脑在 Tailscale 里的网址, owner: 登录的账号, exe}；没装、没登录时抛出带中文说明的错误。"""
    exe = tailscale_exe()
    if not exe:
        raise CouncilError('这台电脑还没有安装 Tailscale。\n' + TS_GUIDE)
    try:
        r = subprocess.run([exe, 'status', '--json'], capture_output=True, timeout=20, creationflags=NO_WINDOW)
        j = json.loads(r.stdout.decode('utf-8', 'replace') or '{}')
    except Exception as e:
        raise CouncilError(f'读不到 Tailscale 的状态（{type(e).__name__}）。请确认 Tailscale 已经打开。')
    if j.get('BackendState') != 'Running':
        raise CouncilError(f'Tailscale 现在没有连上（状态：{j.get("BackendState") or "未知"}）。请打开 Tailscale 并登录。')
    me = j.get('Self') or {}
    owner = ((j.get('User') or {}).get(str(me.get('UserID'))) or {}).get('LoginName') or ''
    dns = str(me.get('DNSName') or '').rstrip('.').lower()
    if not dns:
        raise CouncilError('Tailscale 没有给这台电脑分配网址：请在 Tailscale 网页后台的 DNS 页面打开 MagicDNS。')
    return {'dns': dns, 'owner': owner, 'exe': exe}


def remote_info():
    """Return the registered preference and the verified forwarding state independently."""
    rc = remote_cfg(fresh=True)
    enabled = bool(rc.get('enabled'))
    info = dict(installed=bool(tailscale_exe()), enabled=enabled, guide=TS_GUIDE,
                state='suspended' if enabled and rc.get('suspended') else 'unknown' if enabled else 'off')
    try:
        ts = tailscale_status()
        info.update(running=True, dns=ts['dns'], owner=ts['owner'])
        server = _server_registration() if enabled else {}
        if enabled and server.get('port') and server['port'] != rc.get('port'):
            info['state'] = 'lost'
        elif enabled and not rc.get('suspended'):
            same = (_remote_host(rc, ts) and server.get('port') == rc.get('port')
                    and not server.get('stopping') and _panel_identity(server))
            mapping = _serve_mapping(ts['exe'], ts['dns'], server['port']) if same else 'other'
            info['state'] = 'active' if mapping == 'match' else 'lost'
            if info['state'] == 'active':
                info.update(url=f'https://{rc["dns"]}/', key_url=f'https://{rc["dns"]}/?k={rc.get("token", "")}',
                            since=rc.get('since'))
    except CouncilError as e:
        info.setdefault('running', False)
        info['error'] = str(e)
    return info


def _remote_host(rc, ts):
    return rc.get('dns') == ts['dns'] and (not rc.get('owner') or rc['owner'].casefold() == ts['owner'].casefold())


def _serve_command(exe, *args):
    try:
        r = subprocess.run([exe, 'serve', *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=45, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        r = subprocess.CompletedProcess(args, -1, exc.stdout or b'', exc.stderr or b'')
    except OSError as exc:
        raise CouncilError(f'Tailscale Serve · {exc}') from exc
    output = ((r.stdout or b'') + b'\n' + (r.stderr or b'')).decode('utf-8', 'replace')
    link = re.search(r'https://login\.tailscale\.com/[^\s<>\x22\x27]+', output)
    if link and '--bg' in args:
        raise CouncilError(ui_text('请打开链接，点 Enable 后再开启手机查看。', 'Open the link, select Enable, then turn on remote access again.',
                                   '링크에서 Enable을 선택한 후 원격 보기를 다시 켜세요.') + '\n' + link[0])
    if r.returncode:
        raise CouncilError('Tailscale Serve · ' + output.strip()[-600:])
    return r.stdout


def _serve_mapping(exe, dns, port, *, registered=False):
    """辨认主机 HTTPS 443 根路径。拒绝接管 TCP、前台会话及 Funnel 的监听器。"""
    try:
        cfg = json.loads(_serve_command(exe, 'status', '--json'))
        if cfg is None:
            cfg = {}
        host = dns + ':443'
        web = cfg.get('Web') or {}
        listener = (cfg.get('TCP') or {}).get('443')
        if any('443' in (fg.get('TCP') or {}) for fg in (cfg.get('Foreground') or {}).values()):
            return 'other'
        if listener not in (None, {'HTTPS': True}):
            return 'other'
        handler = ((web.get(host) or {}).get('Handlers') or {}).get('/')
        if listener and handler == {'Proxy': f'http://127.0.0.1:{port}'}:
            return 'public' if (cfg.get('AllowFunnel') or {}).get(host) else 'match'
        if (registered and listener == {'HTTPS': True} and host in web and handler is None
                and not (cfg.get('AllowFunnel') or {}).get(host)):
            return 'free'  # 仅恢复登记过的根路径，同站点的其它挂载仍保留。
        occupied = listener or any(k.endswith(':443') for k in web) or (cfg.get('AllowFunnel') or {}).get(host)
        return 'other' if occupied else 'free'
    except (ValueError, TypeError, AttributeError) as e:
        raise CouncilError(ui_text('无法核实 Tailscale 转发配置。', 'Could not verify the Tailscale Serve configuration.',
                                   'Tailscale Serve 설정을 확인할 수 없습니다.')) from e


def _save_remote(rc):
    if not wjson(REMOTE_FILE, rc):
        raise CouncilError(ui_text('远程查看设置保存失败。', 'Could not save remote access settings.',
                                   '원격 보기 설정을 저장할 수 없습니다.'))
    _RC.update(t=time.time(), v=rc)


def _remote_mapping(rc):
    ts = tailscale_status()
    if not _remote_host(rc, ts):
        raise CouncilError(ui_text('请切回登记的 Tailscale 主机和账号。', 'Switch to the registered Tailscale host and account.',
                                   '등록된 Tailscale 호스트와 계정으로 전환하세요.'))
    return ts, _serve_mapping(ts['exe'], ts['dns'], rc['port'])


def _remove_forward(rc, ts):
    _serve_command(ts['exe'], '--https=443', '--set-path=/', 'off')
    if _serve_mapping(ts['exe'], ts['dns'], rc['port']) in ('match', 'public'):
        raise CouncilError(ui_text('远程转发尚未关闭。', 'The remote forwarding rule is still active.',
                                   '원격 전달 규칙이 아직 활성 상태입니다.'))


def _disable_remote(rc, *, allow_offline=False):
    pending = bool(rc.get('enabled') or rc.get('pending'))
    revoked = dict(rc, enabled=False, suspended=False, pending=pending)
    token = revoked.pop('token', None)
    if token:
        _RC['revoked'] = token
    try:
        _save_remote(revoked)
    finally:
        if pending:
            try:
                ts = tailscale_status()
            except CouncilError:
                if not allow_offline:
                    raise
            else:
                if not _remote_host(rc, ts):
                    raise CouncilError(ui_text('请切回登记的 Tailscale 账号。', 'Switch to the registered Tailscale account.',
                                               '등록된 Tailscale 계정으로 전환하세요.'))
                if _serve_mapping(ts['exe'], ts['dns'], rc['port']) in ('match', 'public'):
                    _remove_forward(rc, ts)
                pending = False
    if not pending and revoked['pending']:
        _save_remote(dict(revoked, pending=False))


def _suspend_remote(rc):
    if not rc.get('enabled'):
        if rc.get('pending'):
            _disable_remote(rc)
        return
    ts, mapping = _remote_mapping(rc)
    if mapping in ('match', 'public'):
        # 先记录是本应用主动撤下的，意外中断时仍可在同一端口继续。
        try:
            _save_remote(dict(rc, suspended=True))
        finally:
            _remove_forward(rc, ts)


def _suspend_for_exit(rc):
    """关服前撤下转发。Tailscale 没连上、或登录的是别的账号时，此刻没有可撤的：照常退出，
    否则面板服务永远换不了新版。转发若还登记着，指的仍是同一个端口，新服务起来后接着用。"""
    try:
        ts = tailscale_status()
    except CouncilError as exc:
        _publish_failed(REMOTE_FILE, exc)
        return
    if rc.get('dns') and not _remote_host(rc, ts):
        return
    _suspend_remote(rc)


def _publish_remote(rc, ts, port):
    registered = rc.get('enabled') or rc.get('pending')
    same = _remote_host(rc, ts) and rc.get('port') == port
    mapping = _serve_mapping(ts['exe'], ts['dns'], port, registered=bool(registered and same))
    if (registered and not same) or (mapping != 'free' and not (registered and same and mapping == 'match')):
        raise CouncilError(ui_text('HTTPS 443 转发与本机面板登记不符。', 'HTTPS forwarding on port 443 does not match the panel registration.',
                                   'HTTPS 443 전달 설정이 등록된 패널과 일치하지 않습니다.'))
    target = dict(dns=ts['dns'], owner=ts['owner'], port=port)
    existing = bool(rc.get('enabled') and rc.get('token') and rc['token'] != _RC.get('revoked'))
    token = rc['token'] if existing else __import__('secrets').token_urlsafe(18)
    if mapping == 'free' and not existing:
        _save_remote(dict(target, enabled=False, pending=True))
    try:
        if mapping == 'free':
            _serve_command(ts['exe'], '--bg', '--https=443', '--set-path=/', f'http://127.0.0.1:{port}')
            if _serve_mapping(ts['exe'], ts['dns'], port) != 'match':
                raise CouncilError(ui_text('Tailscale 未确认面板转发。', 'Tailscale did not confirm the panel forwarding rule.',
                                           'Tailscale에서 패널 전달 규칙을 확인하지 못했습니다.'))
        _save_remote(dict(target, enabled=True, suspended=False, token=token, since=(rc.get('since') if existing else None) or now()))
    except (CouncilError, OSError):
        if mapping == 'free':
            if existing:
                if _serve_mapping(ts['exe'], ts['dns'], port) in ('match', 'public'):
                    _remove_forward(rc, ts)
            else:
                _disable_remote(dict(target, pending=True))
        raise


def _retire_displaced(rc):
    # Only the registered host and its exact former target can be removed.
    try:
        ts, mapping = _remote_mapping(rc)
        if mapping in ('match', 'public'):
            _remove_forward(rc, ts)
    except (CouncilError, OSError):
        _save_remote(dict(rc, pending=True, suspended=False))
        raise
    rc = dict(rc, pending=False, suspended=False)
    _save_remote(rc)
    return rc


def remote_on():
    panel_url(start=True)
    with file_lock(REMOTE_FILE + '.lock'):
        server = _server_registration()
        if server.get('stopping') or server.get('code') != LOADED_CODE or not _panel_identity(server):
            raise CouncilError(ui_text('无法核实本机面板服务。', 'Could not verify the local panel service.',
                                       '로컬 패널 서비스를 확인할 수 없습니다.'))
        rc, ts = _remote_registration(), tailscale_status()
        if (rc.get('enabled') or rc.get('pending')) and rc.get('port') != server['port']:
            rc = dict(_retire_displaced(rc), port=server['port'])
        _publish_remote(rc, ts, server['port'])
    return remote_info()


def remote_off():
    with file_lock(REMOTE_FILE + '.lock'):
        _disable_remote(_remote_registration(), allow_offline=True)
    return remote_info()


def _panel_identity(server):
    from http.client import HTTPConnection, HTTPException
    port = server.get('port')
    if type(port) is not int or not 1 <= port <= 65535 or not server.get('pid') or not server.get('code'):
        return False
    connection = HTTPConnection('127.0.0.1', port, timeout=2)
    try:
        connection.request('GET', '/api/ping')
        with connection.getresponse() as response:
            if response.status != 200:
                return False
            ping = json.loads(response.read(4096))
        return ping.get('pid') == server['pid'] and ping.get('code') == server['code']
    except (OSError, HTTPException, ValueError, KeyError, AttributeError):
        return False
    finally:
        connection.close()


REMOTE_DENIED = ('<!doctype html><html lang="{lang}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                 '<title>{brand}</title><body style="font:15px/1.7 system-ui,sans-serif;background:#0b0b0d;color:#eee;padding:28px">'
                 '<h3 style="margin:0 0 8px">{heading}</h3><p>{message}</p></body></html>')


def remote_denied_page():
    lang, brand, heading, message = ui_text(
        ('zh', APP_NAME, '需要确认是你本人', '这台手机还没有被 Roundbench 认出来。请在电脑面板的“设置 → 手机远程查看”里复制<b>带口令的链接</b>，用手机打开一次。'),
        ('en', APP_NAME_EN, 'Verify your identity', 'Roundbench has not recognized this phone yet. In the desktop panel, open Settings → Remote viewing, copy the <b>link with the access key</b> and open it on your phone.'),
        ('ko', APP_NAME_KO, '본인 확인이 필요합니다', '라운드벤치가 아직 이 휴대폰을 인식하지 못했습니다. 컴퓨터 패널의 설정 → 휴대폰 원격 보기에서 <b>접근 키가 포함된 링크</b>를 복사해 휴대폰으로 한 번 여세요.'))
    return REMOTE_DENIED.format(lang=lang, brand=brand, heading=heading, message=message)


DIFF_LIMIT = 400 * 1024


class QuoteChanged(CouncilError):
    def __init__(self):
        super().__init__('changed')


def _diff_git(root, args, limit):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0', GIT_NO_LAZY_FETCH='1', LC_ALL='C')
    try:
        command = [git_program(), '--no-pager', '-C', root, '-c', 'core.fsmonitor=false', '-c', 'core.untrackedCache=false',
                   '-c', 'core.quotePath=true', *args]
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=NO_WINDOW, env=env) as proc:
            timer = threading.Timer(5, proc.kill)
            timer.start()
            try:
                data = proc.stdout.read(limit + 1)
                if len(data) > limit:
                    proc.kill()
                    return data[:limit], True
                if proc.wait() != 0:
                    raise OSError('git')
                return data, False
            finally:
                timer.cancel()
    except OSError as exc:
        raise CouncilError(ui_text('无法读取项目差异', 'Could not read the project diff', '프로젝트 변경 사항을 읽을 수 없습니다')) from exc


def record_diff(ref):
    source = _ask_source(ref)
    bound = source.get('project_dir') or source.get('cwd')
    directory = record_file(REC_DIR, ref)
    status = rjson(record_file(directory, 'status.json')) or {}
    captured = status.get('project') if isinstance(status, dict) else None
    recorded_root = captured.get('root') if isinstance(captured, dict) else None
    bound = bound or recorded_root
    root = project_root({'cwd': bound}, load_cfg()) if isinstance(bound, str) and os.path.isabs(bound) else None
    if (source.get('kind') not in ('ask', 'debate') or not root or not os.path.exists(os.path.join(root, '.git'))
            or recorded_root and (not isinstance(recorded_root, str) or not os.path.isabs(recorded_root)
                                  or os.path.normcase(root) != os.path.normcase(os.path.abspath(recorded_root)))):
        raise CouncilError(ui_text('记录没有可核实的 Git 项目', 'No verified Git project for this record',
                                   '이 기록에 연결된 Git 프로젝트를 확인할 수 없습니다'))
    result = dict(root=root, at=now(), files=[], truncated=False)
    def cost(value):
        return len(json.dumps(value, ensure_ascii=False).encode('utf-8')) + 2
    remaining = DIFF_LIMIT - cost(result)
    def add(items, value):
        nonlocal remaining
        size = cost(value)
        if remaining < size:
            result['truncated'] = True
            return False
        items.append(value)
        remaining -= size
        return True

    for staged in (True, False):
        args = ['diff', '--no-ext-diff', '--no-textconv', '--no-color', '--no-renames', '--no-relative',
                '--src-prefix=a/', '--dst-prefix=b/', '--submodule=short', '--unified=3', '--numstat', '-z', '--patch']
        raw, cut = _diff_git(root, args + (['--cached'] if staged else []) + ['--'], DIFF_LIMIT)
        result['truncated'] |= cut
        names, sep, patch = raw.partition(b'\0\0')
        rows = []
        for entry in names.split(b'\0') if sep else names.split(b'\0')[:-1]:
            plus, minus, filename = entry.split(b'\t', 2)
            row = dict(path=filename.decode('utf-8', 'replace'), staged=staged, binary=plus == b'-' or minus == b'-', hunks=[])
            if not add(result['files'], row):
                return result
            rows.append(row)
        files = iter(rows)
        row = hunk = None
        for line in patch.split(b'\n')[:-1]:
            if line.startswith((b'diff --git ', b'diff --cc ', b'diff --combined ')):
                row, hunk = next(files, None), None
            elif row and not row['binary'] and line.startswith(b'@@ '):
                header = re.match(rb'@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@', line)
                if header:
                    old, new = map(int, header.groups())
                    hunk = dict(old_start=old, new_start=new, lines=[])
                    if not add(row['hunks'], hunk):
                        return result
            elif hunk is not None and line[:1] in (b'+', b'-', b' '):
                t = chr(line[0])
                try:
                    content = line[1:].decode('utf-8').removesuffix('\r')
                except UnicodeDecodeError:
                    row.update(binary=True, hunks=[])
                    hunk = None
                    continue
                item = dict(t=t, old=old if t != '+' else None, new=new if t != '-' else None, text=content)
                if not add(hunk['lines'], item):
                    return result
                old += t != '+'
                new += t != '-'
    names, cut = _diff_git(root, ['ls-files', '--others', '--exclude-standard', '-z', '--'], DIFF_LIMIT)
    result['truncated'] |= cut
    for filename in names.split(b'\0')[:-1]:
        if not add(result['files'], dict(path=filename.decode('utf-8', 'replace'), staged=False, binary=False, hunks=[])):
            break
    return result


def _quote_heading(quote, lang):
    stage = ui_text('已暂存', 'staged', '스테이징됨', lang=lang) if quote['staged'] else ui_text('未暂存', 'unstaged', '스테이징 안 됨', lang=lang)
    side = ui_text('旧侧', 'old side', '이전 쪽', lang=lang) if quote['side'] == 'old' else ui_text('新侧', 'new side', '새 쪽', lang=lang)
    return f"{quote['path']} · {stage} · {side} {quote['start']}–{quote['end']}"


def _quote_question(prompt, quote):
    """Remove only the formatted selection inserted by pre-v4.10 editors."""
    for lang in PANEL_LANGS:
        heading = re.escape(_quote_heading(quote, lang))
        block = r'(?m)^(?i:' + heading + r')\n' + re.escape(quote['text']) + r'(?=\n|$)'
        prompt, count = re.subn(block, '', prompt, count=1)
        if count:
            break
    return prompt.strip()


def checked_quote(ref, quote):
    if (not isinstance(quote, dict) or not isinstance(quote.get('path'), str) or quote.get('side') not in ('old', 'new')
            or type(quote.get('staged')) is not bool or type(quote.get('start')) is not int or type(quote.get('end')) is not int
            or not 1 <= quote['start'] <= quote['end'] or not isinstance(quote.get('text'), str)):
        raise CouncilError(ui_text('摘录参数无效', 'Invalid quote parameters', '발췌 인자가 잘못되었습니다'))
    diff = record_diff(ref)
    side, start, end = quote['side'], quote['start'], quote['end']
    for file in diff['files']:
        if file['path'] != quote['path'] or file['staged'] != quote['staged'] or file['binary']:
            continue
        for hunk in file['hunks']:
            rows = [line for line in hunk['lines'] if line[side] is not None and start <= line[side] <= end]
            if len(rows) == end - start + 1 and '\n'.join(line['text'] for line in rows) == quote['text']:
                return diff['root'], _quote_heading(quote, (load_cfg().get('panel') or {}).get('lang', 'zh')) + '\n' + quote['text']
    raise QuoteChanged()


def _ask_source(ref, rec_dir=None):
    if not isinstance(ref, str) or not 0 < len(ref) <= 300 or not _seen_record_id(ref):
        raise CouncilError(ui_text('来源编号无效', 'Invalid source record ID', '잘못된 원본 기록 ID'))
    directory = record_file(rec_dir or REC_DIR, ref)
    return rjson(record_file(directory, 'job.json')) or {}


def _repeat_ask(ref, rec_dir=None, *, retry_prompt=None):
    source = _ask_source(ref, rec_dir)
    target = source.get('target') or {}
    if source.get('kind') != 'ask' or not isinstance(target, dict) or not target.get('engine'):
        raise CouncilError(ui_text('找不到原单问记录', 'Original question record not found', '원래 질문 기록을 찾을 수 없습니다'))
    requested = target.get('requested') or target
    args = dict(target=target['engine'], model=requested.get('model'), effort=requested.get('effort'),
                backend='sub' if target['engine'] == 'claude' else None, web=bool(target.get('web')), thread=source.get('thread'),
                raw=bool(source.get('raw')), origin=source.get('origin'), missing=[])
    if (retry_prompt and args['target'] == 'antigravity' and not args['thread']
            and _same_panel_question(source['prompt'], retry_prompt)):
        directory = record_file(rec_dir or REC_DIR, ref)
        st = job_status_readonly(directory, kind='ask')
        if st['state'] in ('error', 'interrupted') or st.get('stale_reason') == 'exited':   # 用户停掉的（stopped）再问就是重新问，不取回原来那一条
            saved = rjson_strict(record_file(directory, 'ag-target-0.json'), 'ag-target-0.json')
            if saved.get('pending'):
                if saved['pending'].get('request_key') != _ag_request_key(ref, 'target', 0, source['prompt']):
                    raise CouncilError(ui_text('原请求票据不匹配，未重复投递。', 'The original request ticket does not match. Nothing was resent.',
                                               '원래 요청 정보가 일치하지 않아 다시 보내지 않았습니다.'))
                saved['pending'].setdefault('job_id', ref)
                args['ag_retry'] = saved
    if source.get('quote') is not None:
        quote_ref = source.get('quote_ref') or (source.get('ref') or {}).get('id')
        if not quote_ref:
            raise QuoteChanged()
        args.update(quote=source['quote'], quote_ref=quote_ref)
    for field, exists in (('files', os.path.isfile), ('dirs', os.path.isdir)):
        args[field] = []
        for path in source.get(field) or []:
            if isinstance(path, str) and os.path.isabs(path) and exists(path):
                args[field].append(path)
            else:
                args['missing'].append(_basename(path))
    cwd = source.get('project_dir') or source.get('cwd')
    if cwd:
        if isinstance(cwd, str) and os.path.isabs(cwd) and os.path.isdir(cwd):
            args['cwd'] = cwd
        else:
            args['missing'].append(_basename(cwd))
    return args


def ask_preview(ref, rec_dir=None):
    args = _repeat_ask(ref, rec_dir)
    if args['target'] == 'antigravity':
        rows = ag_catalog(False, probe=False)
        args['model'], args['effort'] = ag_model_pair(args['model'], args['effort'])
    else:
        rows = model_capabilities(args['target'], persist=False) if args['target'] in EFFORTS else []
    model = args['model']
    if model and model != 'auto' and all(r['id'] != model for r in rows):
        rows = [*rows, unlisted_model(args['target'], model)]
    return dict(ok=True, models=rows, files=[_basename(p) for p in args['files']], dirs=[_basename(p) for p in args['dirs']],
                thread=args['thread'], target=args['target'], model=args['model'], effort=args['effort'],
                backend=args['backend'], web=args['web'], missing=args['missing'],
                **({'quote': args['quote'], 'quote_ref': args['quote_ref'],
                    'prompt': _quote_question(_ask_source(ref, rec_dir)['prompt'], args['quote'])} if 'quote' in args else {}))


def _panel_start(body, request_id, before_effect=None):
    """在面板里直接开一场单问或辩论。字段和命令行、MCP 的同名参数一样。"""
    fields = {'ask': ('target', 'thread', 'model', 'effort'),
              'debate': ('a', 'b', 'c', 'moderator', 'rounds', 'template', 'stances')}.get(str(body.get('kind')))
    if not fields:
        raise CouncilError(ui_text('kind 只能是 ask 或 debate', 'kind must be ask or debate', 'kind는 ask 또는 debate여야 합니다'))
    extra = set(body) - {'request_id', 'kind', 'prompt', *fields}
    if extra:
        raise CouncilError(ui_text('不支持的提问参数', 'Unsupported question fields', '지원하지 않는 질문 항목') + ' · ' + ', '.join(sorted(extra)))
    prompt = body.get('prompt')
    if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 20000:
        raise CouncilError(ui_text('问题要 1–20000 字。', 'The question must be 1–20000 characters.', '질문은 1–20000자여야 합니다.'))
    args = {}
    for key in fields:
        value = body.get(key)
        if value is None and key != 'target':
            continue
        if not (type(value) is int if key == 'rounds' else isinstance(value, dict) if key == 'stances' else
                isinstance(value, str) and 0 < len(value.strip()) <= 200):
            raise CouncilError(ui_text('提问参数无效', 'Invalid question field', '잘못된 질문 항목') + ' · ' + key)
        args[key] = value.strip() if isinstance(value, str) else value
    args.update({'prompt' if body['kind'] == 'ask' else 'question': prompt.strip()}, source='面板', request_id=request_id,
                before_effect=before_effect)
    d = (create_ask_job if body['kind'] == 'ask' else create_debate_job)(**args)
    spawn_runner(d)
    write_index()
    return {'ok': True, 'id': os.path.basename(d)}


def _panel_control(path, rid, text=None):
    """停止、到此收尾、带句话、接着跑。只认完整编号，不认 latest。"""
    d = resolve(rid, record_only=True)
    if os.path.basename(d) != rid:
        raise CouncilError(ui_text('请提供完整的记录编号', 'Provide the full record ID', '전체 기록 ID를 입력하세요'))
    if path == '/api/note':
        result = note_job(d, text)
    else:
        result = {'/api/stop': stop_job, '/api/wrapup': wrapup_job, '/api/resume': resume_job}[path](d)
    write_index()
    return dict(result, ok=True)


def _panel_action(path, body, flag, before_effect=None):
    rid = body.get('request_id')
    if path == '/api/start':
        return _panel_start(body, rid, before_effect)
    if path in ('/api/stop', '/api/wrapup', '/api/note', '/api/resume'):
        return _panel_control(path, body.get('id'), body.get('text'))
    if path == '/api/ask':
        prompt, ref = body.get('prompt'), body.get('ref')
        if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 20000:
            raise CouncilError(ui_text('问题要 1–20000 字。', 'The question must be 1–20000 characters.', '질문은 1–20000자여야 합니다.'))
        target = body.get('target')
        if (target is not None or not flag('again')) and (not isinstance(target, str) or not target.strip()):
            raise CouncilError(ui_text('target 不对。', 'Invalid target.', 'target이 잘못되었습니다.'))
        if flag('again'):
            args = _repeat_ask(ref, retry_prompt=prompt.strip())
            if target and norm_engine(target.strip()) != norm_engine(args['target']):
                # 换一位回答：问题、材料、话题照旧，模型和强度用这一位自己的设置
                args.update(target=target.strip(), model=None, effort=None, backend='sub' if norm_engine(target.strip()) == 'claude' else None)
                args.pop('ag_retry', None)
        else:
            source = _ask_source(ref) if ref is not None else {}
            bound = source.get('project_dir') or source.get('cwd')
            project = None
            if isinstance(bound, str) and os.path.isabs(bound) and os.path.isdir(bound):
                project = project_root({'project_dir': bound}, load_cfg())
            origin = source.get('origin') if isinstance(source.get('origin'), dict) else None
            args = dict(target=target.strip(), thread=source.get('thread'), origin=origin, cwd=project, web=flag('web'))
        extra = set(body) - {'request_id', 'prompt', 'ref', 'again', 'target', 'web', 'model', 'effort', 'quote'}
        if extra:
            raise CouncilError(ui_text('不支持的提问参数', 'Unsupported question fields', '지원하지 않는 질문 항목') + ' · ' + ', '.join(sorted(extra)))
        for key in ('model', 'effort'):
            if key in body:
                if not isinstance(body[key], str) or not body[key].strip():
                    raise CouncilError(ui_text('提问参数无效', 'Invalid question field', '잘못된 질문 항목') + ' · ' + key)
                args[key] = body[key].strip()
        if 'quote' in body:
            if norm_engine(args['target']) == 'antigravity':
                _, excerpt = checked_quote(ref, body['quote'])
                return {'ok': True, 'copy_only': True, 'text': excerpt}
            if body['quote'] is None or flag('again') and 'quote_ref' not in args:
                raise CouncilError(ui_text('摘录参数无效', 'Invalid quote parameters', '발췌 인자가 잘못되었습니다'))
            args['quote'] = body['quote']
        d = create_ask_job(prompt=prompt.strip(), source='面板', ref=ref or None, request_id=rid,
                           before_effect=before_effect, **args)
        spawn_runner(d)
        write_index()
        return {'ok': True, 'id': os.path.basename(d), 'missing': args.get('missing', [])}
    if path == '/api/handoff':
        if body.get('target') == 'claude':
            guard()
            topic = body.get('topic')
            record = body.get('record')
            if record is not None:
                directory = resolve(record, record_only=True)
                if os.path.basename(directory) != record:
                    raise CouncilError(ui_text('请提供完整的记录编号', 'Provide the full record ID', '전체 기록 ID를 입력하세요'))
                job = rjson_strict(record_file(directory, 'job.json'), 'job.json ')
                if not job:
                    raise CouncilError(ui_text('找不到记录', 'Record not found', '기록을 찾을 수 없습니다'))
                topic = job.get('thread') or topic or record
            name, draft = claude_handoff_draft(body.get('brief'), topic, body.get('title'),
                                                create=True, before_effect=before_effect)
            context = 'read' if draft.split('\n', 1)[0] == handoff_read_line(name) else ''
            return {'ok': True, 'target': 'claude', 'topic': name, 'brief': draft, 'state': 'draft', 'how': 'draft', 'context': context}
        r = handoff_to(body.get('target'), body.get('brief'), body.get('project_dir'), body.get('topic'), body.get('title'),
                       request_id=rid, before_effect=before_effect, history_in_brief=body.get('history_in_brief') is True)
        if r['target'] != 'muse':   # Muse 的 text 是要复制的全文
            try:
                r['text'] = handoff_result_text(r)
            except Exception as exc:
                _publish_failed(r['file'], exc)
        return dict(r, ok=True)
    if path == '/api/bring':   # 手动带回：粘贴一段总结，选是谁做的，可选填改过的文件
        eng = body.get('engine')
        src = (next((m['name'] for m in MEMBERS if m['id'] == member_of(eng)), '') or VISITORS.get(member_of(eng), '')
               or str(body.get('source') or '').strip() or '其他')
        name = add_topic_note(body.get('topic'), body.get('text'), src, body.get('files'), eng,
                              request_id=rid, before_effect=before_effect)
        return {'ok': True, 'topic': name}


def _panel_request_file(request_id):
    if not isinstance(request_id, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,128}', request_id):
        raise CouncilError(ui_text('请求编号无效。', 'Invalid request ID.', '요청 ID가 올바르지 않습니다.'))
    directory = record_file(WORK_DIR, 'panel-requests')
    return record_file(directory, hashlib.sha256(request_id.encode('ascii')).hexdigest() + '.json')


def _panel_evidence(receipt, *, repair=False):
    """按业务文件中的请求编号对账；只有重放原 POST 才补写正文、历史和视图。"""
    completed_return = receipt.get('state') == 'done' and receipt.get('path') == '/api/bring'
    if receipt.get('state') not in ('pending', 'unconfirmed', 'partial') and not completed_return:
        return receipt
    rid, path = receipt['request_id'], receipt.get('path')
    def outcome(receipt_state, status, **result):
        return dict(receipt, state=receipt_state, status=status, result=dict(result, request_id=rid))
    if path in (None, '/api/ask', '/api/start'):
        for name in _record_names(contained=True):
            d = record_file(REC_DIR, name)
            st = rjson(record_file(d, 'status.json')) or {}
            if st.get('request_id') != rid:
                if st.get('request_id') or not (repair and receipt.get('state') == 'pending'):
                    continue
                job = rjson(record_file(d, 'job.json'))
                if not isinstance(job, dict) or job.get('request_id') != rid:
                    continue
            missing = st.get('missing', [])
            if st.get('state') in ('done', 'running', 'stopped') or st.get('runner_claimed'):
                return outcome('done', 200, ok=True, id=name, missing=missing)
            if st.get('state') in ('error', 'interrupted'):
                return outcome('error', 400, ok=False, id=name, error=st.get('error') or st['state'], missing=missing)
            pending = outcome('partial', 202, ok=False, code='unconfirmed', state='created', id=name, missing=missing)
            detail = (receipt.get('result') or {}).get('error')
            if detail:
                pending['result']['error'] = detail
            return pending
    if path in (None, '/api/handoff', '/api/bring'):
        topic = receipt.get('topic')
        if topic:
            paths = [thread_paths(topic)[0]]
            if re.fullmatch(r'[^\\/:*?"<>|]{1,40}-[0-9a-f]{40}', topic):
                paths.append(record_file(TOPIC_DIR, topic + '.json'))
        else:
            paths = glob.iglob(os.path.join(glob.escape(TOPIC_DIR), '*.json'))
        for jp in paths:
            info = read_topic(jp)
            if not info or not isinstance(info.get('name'), str):
                continue
            name = info['name']
            d = record_file(REC_DIR, 'topic-' + os.path.basename(jp)[:-5])
            flows = [(rjson(record_file(d, f)) or {}).get('flow', []) for f in ('live.json', 'status.json')]
            def event(flow, kind):
                return any(isinstance(e, dict) and e.get('request_id') == rid and e.get('k') == kind for e in flow)
            handoff = any(isinstance(h, dict) and h.get('request_id') == rid for h in info.get('handoffs', []))
            if path != '/api/bring' and (handoff or any(event(flow, 'handoff') for flow in flows)):
                return outcome('done', 200, ok=True, topic=name, how='confirmed', state='delivered')
            note = next((n for n in info.get('notes', []) if isinstance(n, dict) and n.get('request_id') == rid), None)
            if path == '/api/handoff' or note is None:
                continue
            try:
                with topic_meta_lock(jp) if repair else nullcontext():
                    md = _return_markdown(str(Path(jp).with_suffix('.md')), note, repair=repair)
                    view_path = Path(jp).with_suffix('.view.js')
                    rolled_off = completed_return and len(flows[0]) == 40 and flows[0] == flows[1] and not event(flows[0], 'return')
                    ready = False
                    if md is not None:
                        try:
                            view = json.loads(view_path.read_text(encoding='utf-8').split('] = ', 1)[1].rstrip(';\n'))
                            history_ready = (view['flow'] == flows[0] if rolled_off else
                                             event(view['flow'], 'return') and all(event(f, 'return') for f in flows))
                            ready = history_ready and isinstance(view['md'], str) and _return_text(view['md']) == _RETURN_MARK.sub('', md)
                            if history_ready and not ready and not repair and '\r' in note['text']:
                                # 旧版视图用通用换行读取 CRCRLF，已把它写成了两个 LF。只接受与旧读法完全一致的视图。
                                legacy = Path(jp).with_suffix('.md').read_text(encoding='utf-8')
                                ready = view['md'] == _RETURN_MARK.sub('', legacy)
                        except (OSError, ValueError, IndexError, KeyError, TypeError):
                            pass
                    if not ready and repair:
                        if rolled_off:
                            # A completed transfer may already be outside the recent-history window.
                            ready = write_thread_view(name, required=True)
                        else:
                            topic_flow(name, 'return', flow_member(note.get('engine') or note['from']),
                                       info.get('asker') or 'user', request_id=rid)
                            ready = True
                    if ready:
                        return outcome('done', 200, ok=True, topic=name)
            except (OSError, ValueError, CouncilError):
                pass
            return outcome('partial', 202, ok=True, partial=True, note_saved=True, topic=name)
    if completed_return:
        return outcome('partial', 202, ok=False, code='unconfirmed', topic=receipt.get('topic'))
    return receipt


def _holds_brief(result):
    """这份回执里有没有完整简报：Claude 草稿放在 brief，交给 Muse 的放在 text。话题删掉后，这样的回执要作废。"""
    return isinstance(result, dict) and ('brief' in result or result.get('target') == 'muse' and 'text' in result)


def _retire_panel_draft(file, receipt, records=(), topics=()):
    result = receipt.get('result') or {}
    muse = 'brief' not in result
    if not _holds_brief(result):
        return receipt
    topic = result['topic']
    source = receipt.get('record')
    expired = os.path.getmtime(file) < time.time() - 86400
    # 老版本只保存回程话题。独立记录默认以完整记录编号为话题名。
    removed = (source in records or 'path' not in receipt and topic in records
               or source and not os.path.isfile(record_file(record_file(REC_DIR, source), 'job.json'))
               or receipt.get('topic_key') in topics or not os.path.isfile(thread_paths(topic)[0]))
    if not removed and (not expired or muse):   # Muse 的回答可能很久以后才回来，回执只在话题删除后才作废
        return receipt
    retired = {k: receipt[k] for k in ('request_id', 'fingerprint')}
    retired.update(state='error', status=410, result={'ok': False, 'request_id': receipt['request_id'],
                   'error': ui_text('交接草稿回执已失效', 'The handoff draft receipt has expired',
                                    '인계 초안 영수증이 만료되었습니다')})
    save_json(file, retired)
    return retired


def _expire_panel_drafts(records=(), topics=()):
    root = record_file(WORK_DIR, 'panel-requests')
    failures = {}
    for entry in glob.iglob(os.path.join(glob.escape(root), '*.json')):
        if not re.fullmatch(r'[a-f0-9]{64}\.json', os.path.basename(entry)):
            continue
        try:
            file = record_file(root, os.path.basename(entry))
            if not records and not topics and os.path.getmtime(file) >= time.time() - 86400:
                continue
            with file_lock(file + '.lock'):
                _retire_panel_draft(file, rjson_strict(file, 'request_id '), records, topics)
        except (OSError, CouncilError) as exc:
            failures[entry] = str(exc)
    return failures


_PANEL_PROCESS_STARTED = time.time()
_PANEL_UNSENT = {}  # 按请求编号对应的回执路径暂存，补写成功即移除。


def _panel_unsent(file, digest=None, *, locked=False):
    unsent = _PANEL_UNSENT.get(file)
    if not unsent:
        return
    if digest is not None and digest != unsent['fingerprint']:
        return unsent  # 交给重放入口返回 409，不为不同内容补写。
    try:
        # 补写不阻塞核对。并发 POST 等到原请求结束后也会在锁内再查一次。
        with nullcontext() if locked else file_lock(file + '.lock', wait=False):
            current = rjson_strict(file, 'request_id ')
            if current and (current.get('fingerprint') != unsent['fingerprint'] or current.get('state') != 'pending'):
                _PANEL_UNSENT.pop(file, None)
                return
            save_json(file, unsent)
            _PANEL_UNSENT.pop(file, None)
    except (CouncilError, OSError):
        pass
    return unsent


def _panel_conflict(rid):
    return 409, {'ok': False, 'code': 'request_conflict', 'request_id': rid,
                 'error': ui_text('此请求编号已用于其他内容。', 'This request ID already has different content.',
                                  '이 요청 ID는 다른 내용에 이미 사용되었습니다.')}


def _panel_submit(path, body, flag):
    if 'request_id' not in body:   # 兼容旧面板
        try:
            return 200, _panel_action(path, body, flag)
        except QuoteChanged:
            return 409, {'ok': False, 'error': 'changed'}
    rid = body['request_id']
    file = _panel_request_file(rid)
    content = json.dumps([path, body], ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    digest = hashlib.sha256(content.encode('utf-8')).hexdigest()
    # 存储故障也可能影响目录和锁文件，先返回进程内已确认的终态。
    prior = _panel_unsent(file, digest)
    if prior:
        if prior['fingerprint'] != digest:
            return _panel_conflict(rid)
        return prior['status'], prior['result']
    os.makedirs(os.path.dirname(file), exist_ok=True)
    # 同编号交接 POST 等待首个结果。GET 仍可随时读取原子快照。
    if path == '/api/handoff':
        with ExitStack() as stack:
            while True:
                try:
                    stack.enter_context(file_lock(file + '.lock', wait=False))
                    break
                except TopicBusy:
                    time.sleep(.05)
            return _registered_submit(path, body, flag, file, digest)
    return _registered_submit(path, body, flag, file, digest)


def _registered_submit(path, body, flag, file, digest):
    rid = body['request_id']
    with file_lock(file + '.lock'):
        prior = _panel_unsent(file, digest, locked=True) or rjson_strict(file, 'request_id ')
        if prior or os.path.lexists(file):
            if prior.get('fingerprint') != digest:
                return _panel_conflict(rid)
            prior = _retire_panel_draft(file, prior)
            evidence = _panel_evidence(dict(prior, path=path), repair=True)
            if evidence.get('state') != prior.get('state') and evidence['state'] in ('done', 'error'):
                save_json(file, evidence)
            prior = evidence
            if 'result' in prior:
                return prior['status'], prior['result']
            owner = prior.get('pid')
            birth = pid_birth(owner) if owner and prior.get('birth') else None
            active = owner and pid_alive(owner) and not (birth and birth != prior['birth'])
            if not owner and path in ('/api/ask', '/api/start') and os.path.getmtime(file) < _PANEL_PROCESS_STARTED:
                # Legacy receipts had no owner. Reclaim on restart only after checking
                # both registrations for any other surviving submitter.
                active = any(p and p != os.getpid() and pid_alive(p) for p in
                             (_aux_object(f, repair=False).get('pid') for f in (SERVER_FILE, SERVER_FILE + '.local')))
            elif not owner:
                active = True
            if active or prior.get('phase') != 'registered' and path not in ('/api/ask', '/api/start'):
                return 202, {'ok': False, 'state': 'pending', 'code': 'unconfirmed', 'request_id': rid}
        receipt = {'request_id': rid, 'fingerprint': digest, 'state': 'pending', 'path': path,
                   'pid': os.getpid(), 'birth': pid_birth(os.getpid()), 'phase': 'registered'}
        if isinstance(body.get('topic'), str):
            receipt['topic'] = body['topic']
        if path == '/api/handoff' and isinstance(body.get('record'), str):
            receipt['record'] = body['record']
        save_json(file, receipt)
    effect_started = False
    def before_effect():
        nonlocal effect_started
        if not effect_started:
            receipt['phase'] = 'executing'
            save_json(file, receipt)
            effect_started = True
    try:
        status, result = 200, _panel_action(path, body, flag, before_effect)
        state = 'done'
    except QuoteChanged:
        status, state, result = 409, 'error', {'ok': False, 'error': 'changed'}
    except Exception as exc:
        result = {'ok': False, 'error': str(exc)}
        if path == '/api/handoff' and body.get('target') != 'claude':
            status, state, result = _handoff_failure(exc)
        elif effect_started:
            status, state = 503, 'unconfirmed'
            result.update(code=state, state=state)
        else:
            status, state = (400 if isinstance(exc, CouncilError) else 500), 'error'
    if result.get('error') != 'changed':
        result['request_id'] = rid
    final = dict(receipt, state=state, result=result, status=status)
    try:
        with file_lock(file + '.lock'):
            if _holds_brief(result):
                final['topic_key'] = thread_key(result['topic'])
            try:
                save_json(file, final)
            except (CouncilError, OSError):
                if path != '/api/handoff' or result.get('state') != 'unsent':
                    raise
                save_json(file, final)  # 明确没有发送，只补写回执，不再次执行交接。
            final = _retire_panel_draft(file, final)
            status, result = final['status'], final['result']
    except (CouncilError, OSError) as exc:
        if path == '/api/handoff' and result.get('state') in ('delivered', 'unsent'):
            if result['state'] == 'unsent':
                _PANEL_UNSENT[file] = final
            _publish_failed(file, exc)
            return status, result
        # 登记仍在，但本次结果不能持久复核。不能把已执行的动作报告为被拒绝。
        return 503, {'ok': False, 'state': 'unconfirmed', 'code': 'unconfirmed', 'request_id': rid, 'error': str(exc)}
    return status, result


def read_panel_body(handler, size, timeout=5):
    deadline = time.monotonic() + timeout
    previous = handler.connection.gettimeout()
    body = bytearray()
    try:
        while len(body) < size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            handler.connection.settimeout(remaining)
            chunk = handler.rfile.read1(min(65536, size - len(body)))
            if not chunk:
                raise ValueError('Incomplete body')
            body.extend(chunk)
    except (ValueError, OSError):
        handler.close_connection = True
        raise
    finally:
        handler.connection.settimeout(previous)
    return body


def serve_panel(port=8765, idle_hours=8, *, on_ready=None):
    """面板的本机网址（只在 127.0.0.1 监听）。提供面板要用的文件，外加几个管理接口：占用空间、删除（可先预览）、保留标记、
    改设置、打开文件夹。后台线程：有人在看时更新 面板索引.js 和 面板数据.js；每 5 分钟给新记录补发起窗口。
    安全：只认 127.0.0.1 / localhost 这两个主机名（防 DNS 重绑定）；拒绝别的网站发起的请求（Sec-Fetch-Site、Origin）；
    写操作还必须带自定义请求头 X-Council（别的网站发不出这种请求）。经 Tailscale 来的手机请求只读，并要确认是你本人。
    省流量：文件带 ETag，没变就回 304；文本用 gzip 压缩。闲置 8 小时自动退出（开着远程查看时不退出）。"""
    import gzip
    import hmac
    import http.cookies
    import http.server
    import socket
    last = [time.time()]
    data_checked = [None]   # 服务上次核对面板数据的单调时钟；快照内容相同时也能确认这次核对成功
    view = {'local': 0.0, 'remote': 0.0}   # 最近一次有面板页面来取数据的时间（本机 / 手机分开记）
    gz_cache = {}
    csp_cache = {}   # 'v': (面板.html 的 ETag, 它的 CSP)；整个元组一次赋值，多个线程同时读也不会拿到对不上的一半

    def csp_for(f, etag, data=None):
        hit = csp_cache.get('v')
        if hit and hit[0] == etag:
            return hit[1]
        try:
            if data is None:
                with open(f, 'rb') as fh:
                    data = fh.read()
        except OSError:
            return None
        csp = panel_csp(data)
        csp_cache['v'] = (etag, csp)
        return csp

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.0'

        def log_message(self, *a):
            pass

        def _send(self, code, data=b'', ctype=None, extra=(), cache='no-store'):
            self.send_response(code)
            if ctype:
                self.send_header('Content-Type', ctype)
            for k, v in extra:
                self.send_header(k, v)
            if code != 304:
                self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', cache)
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.end_headers()
            if data and code != 304 and self.command != 'HEAD':
                self.wfile.write(data)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False, allow_nan=False).encode('utf-8'), 'application/json; charset=utf-8')

        def _who(self, write=False, nav=False):
            """'local'＝本机的面板页面；'remote'＝经 Tailscale 转发来的手机；None＝拒绝。
            nav=True：在地址栏层面打开面板页面本身（例如从用文件方式打开的面板跳过来）。这种跳转浏览器会标成跨站，
            但页面本身不含数据、别的网站也读不到它，所以只对它放宽；数据文件和接口仍然只认同源请求。"""
            p = self.server.server_port
            hosts = (f'127.0.0.1:{p}', f'localhost:{p}')
            host = (self.headers.get('Host') or '').lower()
            proxied = any(self.headers.get(h) for h in ('Tailscale-User-Login', 'X-Forwarded-For', 'X-Forwarded-Host', 'Forwarded'))
            if not nav and (self.headers.get('Sec-Fetch-Site') or 'none') not in ('same-origin', 'none'):
                return None
            if host in hosts and not proxied:
                if write:
                    origin = (self.headers.get('Origin') or '').lower()
                    if origin and origin not in tuple('http://' + h for h in hosts):
                        return None
                    if self.headers.get('X-Council') != '1':
                        return None
                return 'local'
            if write:
                return None
            rc = remote_cfg(fresh=True)   # 其他进程刚关闭或更换口令时，本次请求立即生效。
            if not rc.get('enabled') or rc.get('suspended') or rc.get('port') != self.server.server_port or not rc.get('dns'):
                return None
            shown = (self.headers.get('X-Forwarded-Host') or host).split(',')[0].strip().lower()
            if shown.split(':')[0] != rc['dns'].lower():   # 只认这台电脑在 Tailscale 里的网址
                return None
            return 'remote'

        def _remote_ok(self, query):
            """手机：是你本人（Tailscale 带来的登录名），或者带着会商台给的访问口令（第一次用链接里的 k=，之后记在 Cookie 里）。"""
            rc = remote_cfg()
            login = (self.headers.get('Tailscale-User-Login') or '').strip().lower()
            if login and rc.get('owner') and login == rc['owner'].lower():
                return True
            tok = rc.get('token') or ''
            try:
                ck = http.cookies.SimpleCookie(self.headers.get('Cookie') or '')
                if tok and 'council_k' in ck and hmac.compare_digest(ck['council_k'].value, tok):
                    return True
            except http.cookies.CookieError:
                pass
            return False

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            last[0] = time.time()
            parts = urllib.parse.urlsplit(self.path)
            path, query = urllib.parse.unquote(parts.path), urllib.parse.parse_qs(parts.query)
            nav = (path in ('', '/', '/面板.html') and self.headers.get('Sec-Fetch-Mode') == 'navigate'
                   and self.headers.get('Sec-Fetch-Dest') == 'document')
            who = self._who(nav=nav)
            if not who:
                return self._send(403)
            if who == 'remote':
                if path == '/api/diff':
                    return self._send(403)
                tok = remote_cfg().get('token') or ''
                k = (query.get('k') or [''])[0]
                if k and tok and hmac.compare_digest(k, tok):   # 第一次：记住口令，再把它从地址栏里去掉
                    home = '/' + urllib.parse.quote('面板.html')
                    cookie = ('Set-Cookie', f'council_k={tok}; Path=/; Max-Age=31536000; HttpOnly; Secure; SameSite=Strict')
                    if self.headers.get('Sec-Fetch-Site') == 'cross-site':
                        # 从网页邮箱、网页聊天里点开的：直接 302 会带着「跨站」的身份继续跳，Strict 的 Cookie 不会送出，第一次就进不去。
                        # 先回一个本站的小页面，由它自己跳过去；Cookie 不用放宽。
                        hop = f'<!doctype html><meta charset="utf-8"><title>Roundbench</title><meta http-equiv="refresh" content="0;url={home}">'
                        return self._send(200, hop.encode('utf-8'), 'text/html; charset=utf-8', [cookie])
                    return self._send(302, extra=[('Location', home), cookie])
                if not self._remote_ok(query):
                    return self._send(403, remote_denied_page().encode('utf-8'), 'text/html; charset=utf-8')
            if path in ('', '/'):
                return self._send(302, extra=[('Location', '/' + urllib.parse.quote('面板.html'))])
            if path.startswith('/api/'):
                try:
                    if path == '/api/ping':
                        age = lambda t: round(time.time() - t, 1) if t else None
                        return self._json(200, {'viewer_age': age(view['local']), 'remote_viewer_age': age(view['remote']),
                                                'version': VERSION, 'code': LOADED_CODE, 'pid': os.getpid()})
                    if path == '/api/weather':
                        return self._json(200, get_weather(configured_weather()))
                    if path == '/api/live':
                        return self._json(200, live_snapshot())
                    if who != 'local':
                        return self._send(403)
                    if path == '/api/diff':
                        return self._json(200, record_diff((query.get('ref') or [''])[0]))
                    if path == '/api/ask-preview':
                        return self._json(200, ask_preview((query.get('ref') or [''])[0]))
                    if path == '/api/request':
                        rid = (query.get('id') or [''])[0]
                        request_file = _panel_request_file(rid)
                        try:
                            receipt = _panel_unsent(request_file) or rjson_strict(request_file, 'request_id ')
                            if _holds_brief(receipt.get('result')):
                                with file_lock(request_file + '.lock'):
                                    receipt = _retire_panel_draft(request_file, rjson_strict(request_file, 'request_id '))
                            if receipt:
                                receipt = _panel_evidence(receipt)
                        except CouncilError as exc:
                            return self._json(503, {'ok': False, 'code': 'unconfirmed', 'error': str(exc), 'request_id': rid})
                        if not receipt:
                            return self._json(404, {'ok': False, 'state': 'unknown', 'request_id': rid})
                        return self._json(200, {k: receipt[k] for k in ('request_id', 'state', 'status', 'result') if k in receipt})
                    if path == '/api/storage':
                        return self._json(200, storage_stats())
                    if path == '/api/options':
                        return self._json(200, model_options())
                    if path == '/api/tools':
                        return self._json(200, local_tools())
                    if path == '/api/handoff':
                        return self._json(200, handoff_targets_info())
                    if path == '/api/remote':
                        return self._json(200, remote_info())
                except CouncilError as e:
                    return self._json(400, {'ok': False, 'error': str(e)})
                except Exception as e:
                    return self._json(500, {'ok': False, 'error': f'{type(e).__name__}：{e}'})
                return self._send(404)
            # 只拒绝 '.' '..' 和空的路径段（防止跳出会商台文件夹）；名字里带 '..' 的记录（例如"对比 v2.1..v2.2"）照常能打开
            if any(s in ('', '.', '..') for s in path.lstrip('/').split('/')) or not PANEL_FILES.match(path):
                return self._send(404)
            parts = path.lstrip('/').split('/')
            try:
                if parts[0] == '会商记录' and parts[-1] == 'view.js':
                    if len(parts) != 3 or not _seen_record_id(parts[1]) or not ensure_record_view(os.path.join(REC_DIR, parts[1])):
                        return self._send(404)
                if parts[0] == '话题' and parts[-1].endswith('.view.js'):
                    if len(parts) != 2 or not _seen_record_id(parts[1]) or not ensure_thread_view(parts[1][:-8]):
                        return self._send(404)
            except (CouncilError, OSError):
                return self._send(404)
            if path == '/面板统计.js' and not os.path.isfile(PANEL_STATS) and not stats_after_index(False):
                return self._send(503, extra=[('Retry-After', '2')])
            build = []
            if path in ('/面板数据.js', '/面板索引.js'):
                view[who] = time.time()
                # 面板打开时若有程序或绘图资源更新，下次轮询时加载对应版本。
                build = [('X-Council-Build', '|'.join((LOADED_CODE, file_stamp(PANEL_HTML), *map(file_stamp, panel_asset_files()))))]
                if path == '/面板数据.js' and data_checked[0] is not None:
                    build.append(('X-Council-Data-Age', str(int(time.monotonic() - data_checked[0]))))
            dataset = {'/面板数据.js': PANEL_DATA, '/面板索引.js': PANEL_INDEX}.get(path)
            if dataset and (dataset in _PANEL_FALLBACK or not os.path.isfile(dataset)):
                if path == '/面板数据.js':
                    write_panel()
                else:
                    write_index()
                if dataset in _PANEL_FALLBACK:
                    return self._send(200, _PANEL_FALLBACK[dataset], CTYPES['.js'], build)
            f = os.path.realpath(os.path.join(HOME, *path.lstrip('/').split('/')))
            if not f.startswith(os.path.realpath(HOME) + os.sep) or not os.path.isfile(f):
                return self._send(404)
            try:
                st = os.stat(f)
            except OSError:
                return self._send(404)
            etag = f'W/"{st.st_mtime_ns:x}-{st.st_size:x}-{st.st_ino:x}"'
            page = path == '/面板.html'
            icon_version = panel_icon_version() if page or path.endswith('.webmanifest') else None   # 三语安装清单里的图标地址也带版本
            if icon_version:
                etag = etag[:-1] + '-' + icon_version + '"'
            config_notice = os.path.join(HOME, 'config.json.notice')
            if page and who == 'local' and self.command == 'GET' and os.path.isfile(config_notice):
                import html
                with file_lock(config_notice + '.lock'):
                    notice = rjson(config_notice)
                    if isinstance(notice, dict) and isinstance(notice.get('message'), str):
                        body = version_panel_icons(Path(f).read_bytes(), icon_version)
                        message = '<div class="notice" role="status">' + html.escape(notice['message']) + '</div>'
                        body = re.sub(rb'<body[^>]*>', lambda m: m[0] + message.encode(), body, count=1, flags=re.I)
                        self._send(200, body, CTYPES['.html'], [('Content-Security-Policy', panel_csp(body))])
                        Path(config_notice).unlink(missing_ok=True)
                        return
            asked, known = self.headers.get('If-None-Match'), []
            if path not in ('/面板数据.js', '/面板索引.js', '/面板统计.js'):   # 这三份由面板自己带着 ETag 来问
                # 服务用的是 HTTP/1.0，浏览器不认 ETag，只会把 Last-Modified 原样带回来问。真的修改时间只到秒，一秒里改两次、
                # 换了图标都看不出来；所以由 ETag 算出一个过去的日期当记号，只有完全相同才算没变。
                mark = 946684800 + int(hashlib.sha256(etag.encode()).hexdigest()[:12], 16) % 757382400   # 2000 到 2023 年之间
                known = [('Last-Modified', self.date_time_string(mark))]
            same = etag in asked if asked else bool(known) and self.headers.get('If-Modified-Since') == known[0][1]
            if same:   # 没变：只回一个很小的 304，手机省流量
                csp = csp_for(f, etag) if page else None
                return self._send(304, extra=[('ETag', etag)] + known + build + ([('Content-Security-Policy', csp)] if csp else []), cache='no-cache')
            ctype = CTYPES.get(os.path.splitext(f)[1].lower(), 'application/octet-stream')
            try:
                with open(f, 'rb') as fh:
                    data = fh.read()
            except OSError:
                return self._send(404)
            if icon_version:
                data = version_panel_icons(data, icon_version)
            extra = [('ETag', etag), ('Vary', 'Accept-Encoding')] + known + build
            if page:   # 面板页面带上 CSP（按压缩前的原文算内联脚本的哈希）
                extra.append(('Content-Security-Policy', csp_for(f, etag, data)))
            if len(data) > 1024 and 'gzip' in (self.headers.get('Accept-Encoding') or '') and \
                    ctype.split(';')[0] in ('text/html', 'text/javascript', 'image/svg+xml', 'application/manifest+json'):
                hit = gz_cache.get(f)
                if not hit or hit[0] != etag:
                    hit = (etag, gzip.compress(data, 6))
                    gz_cache[f] = hit
                    if len(gz_cache) > 64:
                        try:   # 几个页面同时加载：别的线程可能正在改这个字典
                            gz_cache.pop(next(iter(gz_cache)), None)
                        except (RuntimeError, StopIteration):
                            pass
                data = hit[1]
                extra.append(('Content-Encoding', 'gzip'))
            self._send(200, data, ctype, extra, cache='no-cache')

        def do_POST(self):
            last[0] = time.time()
            try:
                n = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                n = -1
            if self._who(write=True) != 'local':
                self._send(403)
                # Windows 有时会在请求体仍未读时重置连接，导致客户端收不到已发出的 403。
                if 0 < n <= 256 * 1024:
                    try:
                        self.connection.shutdown(socket.SHUT_WR)
                        deadline = time.monotonic() + 0.5
                        while n and time.monotonic() < deadline:
                            self.connection.settimeout(max(0, deadline - time.monotonic()))
                            chunk = self.rfile.read1(min(n, 65536))
                            if not chunk:
                                break
                            n -= len(chunk)
                    except OSError:
                        pass
                return
            path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
            if not 0 <= n <= 256 * 1024:
                return self._send(413)
            try:
                body = json.loads(read_panel_body(self, n).decode('utf-8') or '{}')
                if not isinstance(body, dict):
                    raise ValueError
            except TimeoutError:
                return self._json(408, {'ok': False, 'error': 'timeout'})
            except Exception:
                return self._json(400, {'ok': False, 'error': ui_text('请求格式不对。', 'Invalid request format.', '요청 형식이 잘못되었습니다.')})
            def names(k):   # 记录编号、话题键、项目键的列表
                v = body.get(k)
                if v is None:
                    return []
                if not isinstance(v, list) or len(v) > 5000 or not all(isinstance(x, str) and len(x) <= 300 for x in v):
                    raise CouncilError(ui_text(f'{k} 的格式不对。', f'Invalid format for {k}.', f'{k} 형식이 잘못되었습니다.'))
                return v

            def flag(k, default=False):   # 开关只认 JSON 的 true / false："false"、"0" 这种字符串不能被当成"是"
                v = body.get(k)
                if v is None:
                    v = default
                if not isinstance(v, bool):   # 没给又没有默认值（default=None）也算格式不对
                    raise CouncilError(f'{k} 只能是 true 或 false。')
                return v
            try:
                if path == '/api/quit':
                    retire_remote()
                    try:
                        self._json(200, {'ok': True, 'pid': os.getpid()})
                    finally:
                        threading.Thread(target=srv.shutdown, daemon=True).start()
                    return
                if path == '/api/delete':
                    r = delete_items(names('records'), names('topics'), flag('purge', bool(names('topics') or names('projects'))), flag('permanent'),
                                     projects=names('projects'), force=flag('force'), dry_run=flag('dry_run'))
                    if not r.get('dry_run'):
                        write_index()
                    return self._json(200, dict(r, ok=not r.get('partial')))
                if path == '/api/seen':
                    ids = body.get('ids')
                    if not isinstance(ids, list) or len(ids) > 500 or not all(isinstance(x, str) and 0 < len(x) <= 300 for x in ids):
                        raise CouncilError('ids 要是最多 500 个编号的列表。')
                    by = body.get('by')
                    versions = checked_seen_versions(ids, body.get('versions', {}))
                    ledger = mark_seen(ids, by if by in ('panel', 'widget') else 'panel', versions)
                    confirmed = []
                    for rid in dict.fromkeys(ids):
                        receipt = ledger['ids'].get(rid)
                        if receipt is None or not _seen_record_id(rid):
                            continue
                        directory = os.path.join(REC_DIR, rid)
                        version = result_version(job_status_readonly(directory))
                        if receipt.get('version') == versions.get(rid, version) == version and (version or not os.path.isdir(directory)):
                            confirmed.append(rid)
                    if by == 'panel':
                        for rid in confirmed:
                            if os.path.basename(rid) == rid and rid not in ('.', '..') and ':' not in rid:
                                record_fetched(os.path.join(REC_DIR, rid), by, version=ledger['ids'][rid].get('version'))
                    write_panel()
                    write_index()
                    return self._json(200, {'ok': True, 'unread': unread_count(), 'confirmed': confirmed})
                if path in ('/api/ask', '/api/handoff', '/api/bring', '/api/start', '/api/stop', '/api/wrapup', '/api/note', '/api/resume'):
                    response = _panel_submit(path, body, flag)
                    return self._json(*response)
                if path == '/api/keep':
                    kept = set_keep(body.get('kind'), body.get('key'), flag('on', None))
                    write_index()
                    return self._json(200, {'ok': True, 'kept': kept})
                if path == '/api/cleanup':
                    r = cleanup_old(body.get('days'), flag('purge', True), flag('permanent'))
                    return self._json(200, dict(r, ok=not r.get('partial')))
                if path == '/api/weather/city':
                    try:
                        city = save_weather_city(body.get('city'), body.get('language'))
                    except WeatherCityError as e:
                        return self._json(502 if e.code == 'geocoding_unavailable' else 400,
                                          {'ok': False, 'error': str(e), 'code': e.code})
                    return self._json(200, {'ok': True, 'city': city})
                if path == '/api/settings':
                    return self._json(200, {'ok': True, 'current': save_settings(body.get('patch'))})
                if path == '/api/open':
                    return self._json(200, {'ok': True, 'opened': open_in_explorer(body)})
                if path == '/api/remote':
                    return self._json(200, dict(remote_on() if flag('on', None) else remote_off(), ok=True))
            except CouncilError as e:
                return self._json(400, {'ok': False, 'error': str(e)})
            except Exception as e:
                return self._json(500, {'ok': False, 'error': f'{type(e).__name__}：{e}'})
            return self._send(404)

    class Server(http.server.ThreadingHTTPServer):
        # Windows 上 SO_REUSEADDR 会让第二个服务悄悄绑上同一个端口（请求全落到第一个上，它退出后才轮到藏着的那个），
        # 端口被占时换下一个端口的逻辑也就失效了。所以在 Windows 上不用它，并且独占端口。
        allow_reuse_address = not IS_WIN

        def server_bind(self):
            if IS_WIN and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

        def shutdown(self):
            # 关服前先撤销本应用登记的远程映射：这时服务还能应答 /api/ping，撤销流程可以核对身份。
            retire_remote()
            super().shutdown()

    rc = _remote_registration()
    fixed = bool(rc.get('enabled') or rc.get('pending'))
    want = rc.get('port') if fixed else port
    other = _server_registration()
    if other.get('port') and other.get('pid') != os.getpid() and other.get('code') == LOADED_CODE \
            and pid_alive(other.get('pid')) and _panel_identity(other):
        label = ui_text('[Roundbench] 面板服务已经在运行', '[Roundbench] Panel already running', '[라운드벤치] 패널 실행 중')
        print(f'{label} · http://127.0.0.1:{other["port"]}/面板.html', flush=True)
        return
    srv = None
    for p in ([0] if want == 0 else [*range(want, min(65536, want + 11)), 0]):
        try:
            srv = Server(('127.0.0.1', p), Handler)
            break
        except OSError:
            continue
    if not srv:
        raise CouncilError(f'端口 {want} 不可用，无法提供面板网址。')
    srv.daemon_threads = True
    registration = {'port': srv.server_port, 'pid': os.getpid(), 'started': now(), 'version': VERSION, 'code': LOADED_CODE}
    registration_path = SERVER_FILE
    try:
        save_json(registration_path, registration)
    except (OSError, CouncilError) as exc:
        _publish_failed(registration_path, exc)
        registration_path = SERVER_FILE + '.local'
        try:
            save_json(registration_path, registration)
        except (OSError, CouncilError) as backup_error:
            _publish_failed(registration_path, backup_error)
    def restore_forward():
        # 仅恢复本次启动时登记的暂停项。取消、换账号或更换服务后，旧进程不得重新发布。
        try:
            with file_lock(REMOTE_FILE + '.lock'):
                current = _remote_registration()
                if (current == rc and current.get('enabled') and current.get('suspended') and not current.get('pending')
                        and current.get('token') and current['token'] != _RC.get('revoked')
                        and current.get('port') == srv.server_port and _aux_object(registration_path) == registration):
                    _publish_remote(current, tailscale_status(), srv.server_port)
        except (CouncilError, OSError) as exc:
            print(str(exc), file=sys.stderr, flush=True)
            return False
        return True

    retry_forward = False
    if fixed and want != srv.server_port:
        try:
            with file_lock(REMOTE_FILE + '.lock'):
                current = _remote_registration()
                if current == rc:
                    _retire_displaced(current)
        except (OSError, CouncilError) as exc:
            _publish_failed(REMOTE_FILE, exc)
    elif rc.get('suspended'):
        retry_forward = not restore_forward()

    stopped = threading.Event()
    retired = threading.Event()

    def retire_remote():
        with file_lock(REMOTE_FILE + '.lock'):
            if retired.is_set():
                return
            current = _remote_registration()
            if current.get('port') == srv.server_port and (current.get('enabled') or current.get('pending')):
                _suspend_for_exit(current)
            if _aux_object(registration_path) == registration:
                try:
                    save_json(registration_path, dict(registration, stopping=True))
                except (OSError, CouncilError) as exc:
                    _publish_failed(registration_path, exc)
            retired.set()

    def watchdog():
        delay = 60
        retry_at = time.monotonic() + delay if retry_forward else None
        while not stopped.wait(60):
            cleanup = remote_cfg()
            if retry_at is not None:
                if cleanup != rc:
                    retry_at = None
                elif time.monotonic() >= retry_at:
                    if restore_forward():
                        retry_at = None
                    else:
                        delay = min(delay * 2, 900)
                        retry_at = time.monotonic() + delay
            if cleanup.get('pending'):
                try:
                    with file_lock(REMOTE_FILE + '.lock'):
                        current = _remote_registration()
                        if current.get('pending'):
                            if current.get('enabled') and current.get('port') != srv.server_port:
                                _retire_displaced(current)
                            elif not current.get('enabled'):
                                _disable_remote(current, allow_offline=True)
                except (CouncilError, OSError) as exc:
                    _publish_failed(REMOTE_FILE, exc)
            if cleanup.get('enabled'):
                last[0] = time.time()   # 开着远程查看：手机随时可能来看，不自动退出
            if time.time() - last[0] > idle_hours * 3600 and not muse_service_needed():   # 还有等着带回的 Muse 交接就不退
                try:
                    retire_remote()
                except (CouncilError, OSError):
                    continue
                srv.shutdown()
                return

    def refresher():   # 有面板开着时（电脑或手机）：每 10 秒检查一次面板索引，每 20 秒更新一次额度等数据
        n = 0
        while not stopped.wait(10):
            n += 1
            try:
                collect_muse_replies()   # 只看登记过、还没收回的 Muse 交接；没有就不读任何文件
                muse_sync_panel()   # 旧版进程把面板数据覆盖成旧格式时补写一次
            except Exception as exc:
                _publish_failed(_muse_registry(), exc)
            if time.time() - max(view.values()) < 45:
                try:
                    write_index()
                    if n % 2 == 0 and write_panel():
                        data_checked[0] = time.monotonic()
                    save_summaries()
                except Exception:
                    pass

    def backfiller():   # 每 5 分钟：最近 2 天创建、还没有发起窗口的记录（多半是旧版本进程发起的），从对话记录里补上
        delay = 60
        swept = time.monotonic()
        while not stopped.wait(delay):
            if time.monotonic() - swept >= 3600:   # 每小时清一次写到一半留下的临时文件
                swept = time.monotonic()
                try:
                    sweep_atomic_temps()
                except Exception:
                    pass
            try:
                _expire_anonymous_flows()
                _expire_panel_drafts()
                r = backfill_origins(since_hours=48)
                if r.get('written'):
                    write_index()
                    write_panel()
            except Exception:
                pass
            delay = 300

    def first_index():
        try:
            sweep_atomic_temps()
        except Exception:
            pass
        try:
            stale = detect_stale_clients()
            if stale or (_aux_object(PANEL_STATE)).get('stale_clients'):
                with edit_panel_state() as ps:
                    ps['stale_clients'] = stale
        except (OSError, CouncilError):
            pass
        try:
            write_index()
            if write_panel():
                data_checked[0] = time.monotonic()
            save_summaries()
        except Exception:
            pass
    workers = [threading.Thread(target=f, name=f'panel-{srv.server_port}-{f.__name__}', daemon=True)
               for f in (watchdog, refresher, backfiller, first_index)]
    url = f'http://127.0.0.1:{srv.server_port}/面板.html'
    print(ui_text(f'[Roundbench] 面板网址：{url}（只在本机可用，闲置 {idle_hours} 小时后自动退出）',
                  f'[Roundbench] Local panel: {url} (closes after {idle_hours} idle hours)',
                  f'[라운드벤치] 로컬 패널: {url} ({idle_hours}시간 동안 사용하지 않으면 종료)'), flush=True)
    try:
        for worker in workers:
            worker.start()
        if on_ready is not None:
            on_ready(srv)
        srv.serve_forever()
    finally:
        while True:
            try:
                retire_remote()
                break
            except (CouncilError, OSError, KeyboardInterrupt) as exc:
                print(ui_text('远程转发尚未撤销，面板将继续监听。', 'Remote forwarding is pending. The panel will keep listening.',
                              '원격 전달 해제가 보류되어 패널이 계속 수신합니다.') + f' {exc}', file=sys.stderr, flush=True)
            try:
                srv.serve_forever()
            except KeyboardInterrupt:
                pass
            except OSError:
                time.sleep(0.5)
        stopped.set()
        srv.server_close()
        for worker in workers:
            if worker.ident is not None:
                worker.join()
        server = _aux_object(registration_path)
        if (server.get('pid'), server.get('port')) == (os.getpid(), srv.server_port):
            try:
                os.remove(registration_path)
            except OSError:
                pass


def _server_info():
    """正在运行的面板服务（面板服务.json 里记的、进程还在、端口能连上）；没有就是 None。"""
    info = _server_registration()
    if info.get('port') and pid_alive(info.get('pid')) and _panel_identity(info):
        return info
    return None


def stop_panel_server(info, wait=6.0):
    """停掉一个旧的面板服务（换新版本用）。新版服务有 /api/quit；v2.2 及以前的没有，
    先确认这个端口上答话的确实是会商台面板服务（/api/ping），再结束 面板服务.json 里记的那个进程。"""
    port, pid = info.get('port'), info.get('pid')
    if not _panel_identity(info):
        return False
    from urllib import request
    op = request.build_opener(request.ProxyHandler({}))
    asked = False
    try:
        req = request.Request(f'http://127.0.0.1:{port}/api/quit', data=b'{}', method='POST',
                                     headers={'X-Council': '1', 'Content-Type': 'application/json'})
        with op.open(req, timeout=3) as r:
            asked = bool(json.loads(r.read().decode('utf-8')).get('ok'))
    except Exception:
        asked = False
    if not asked and pid and int(pid) != os.getpid() and _panel_identity(info):
        rc = rjson(REMOTE_FILE)
        rc = rc if isinstance(rc, dict) else {}
        if rc.get('port') == port and (rc.get('enabled') or rc.get('pending')):
            try:
                tailscale_status()
            except CouncilError:
                pass           # 没连上：此刻没有转发，可以直接结束（旧版服务会因为撤不了转发而拒绝退出）
            else:
                return False
        try:
            import signal
            os.kill(int(pid), signal.SIGTERM)
        except OSError:
            pass
    t0 = time.time()
    while time.time() - t0 < wait:
        if not pid_alive(pid) and not ag_port_open(port):
            return True
        time.sleep(0.15)
    return False


class _SpawnLock:
    """启动面板服务时的跨进程锁：几个窗口同时发起会商时，只让一个进程去启动，免得同时开出好几个服务。
    锁文件超过 45 秒算残留。拿不到锁（别人正在启动）就等别人启动好。"""
    def __enter__(self):
        self.mine = False
        t0 = time.time()
        while time.time() - t0 < 40:   # 持锁的一方最多要约 20 秒（停旧服务 + 启新服务），等它做完
            try:
                fd = os.open(SERVER_LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                self.mine = True
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(SERVER_LOCK) > 45:
                        os.remove(SERVER_LOCK)
                        continue
                except OSError:
                    continue
                if _server_info() and (_server_info() or {}).get('code') == code_stamp():
                    return self   # 别人已经把新服务启动好了
                time.sleep(0.15)
            except OSError:
                return self       # 文件夹不能写之类：不加锁，照旧启动
        return self

    def __exit__(self, *exc):
        if self.mine:
            try:
                os.remove(SERVER_LOCK)
            except OSError:
                pass


def panel_url(start=True):
    """面板的本机网址；还没有在运行就在后台启动一个。
    start=True 时还会检查：正在运行的面板服务如果是旧代码（会商台升级过），先停掉它、换成新的。
    已经开着的面板页面会从数据里的版本指纹发现变化，自己刷新一次。"""
    url_of = lambda info: f'http://127.0.0.1:{info["port"]}/' + urllib.parse.quote('面板.html')
    info = _server_info()
    if info and (not start or info.get('code') == code_stamp() or info.get('pid') == os.getpid()):
        return url_of(info)
    if not start:
        return None
    with _SpawnLock():
        info = _server_info()   # 拿到锁以后再看一次：可能别的进程刚刚启动好
        if info and info.get('code') != code_stamp() and info.get('pid') != os.getpid():
            stop_panel_server(info)
            info = _server_info()
        if info:
            return url_of(info)
        try:
            start_detached([sys.executable, '-X', 'utf8', os.path.abspath(__file__), 'serve'], HOME, flags=(DETACHED | NO_WINDOW) if IS_WIN else 0)
        except (OSError, subprocess.SubprocessError):
            pass   # 起不来就走下面的等待超时，给出同一句提示
        for _ in range(80):
            time.sleep(0.1)
            info = _server_info()
            if info:
                return url_of(info)
    raise CouncilError('面板网址没能启动。可以直接双击 面板.html 用浏览器打开。')


# ---------------------------------------------------------------- 自检
def claude_logged_in():
    """会商台专用登录目录里有没有登录 Claude 订阅账号。
    （不能看平时的 ~/.claude：CC Switch 写进设置的中转站令牌会让 auth status 误报"已登录"。）"""
    command = claude_command()
    if not command:
        return None
    try:
        r = subprocess.run(command + ['auth', 'status'], capture_output=True, env=claude_env('sub'), timeout=60, creationflags=NO_WINDOW)
        j = json.loads(r.stdout.decode('utf-8', 'replace'))
        return j['loggedIn'] if isinstance(j.get('loggedIn'), bool) else None
    except Exception:
        return None


def claude_login(email=None):
    """在会商台专用的登录目录里登录 Claude（会打开浏览器）。任何一个你自己的 Claude 订阅账号都可以。"""
    command = claude_command()
    if not command:
        raise CouncilError('找不到 Claude 命令行（claude）。')
    folder = claude_config_dir()
    print(ui_text(f'[Roundbench] Roundbench 专用的 Claude 登录目录：{folder}\n'
                  '请在浏览器中用你想给 Roundbench 用的 Claude 订阅账号授权。桌面端、日常命令行和 CC Switch 各自使用原来的登录。',
                  f'[Roundbench] Claude sign-in folder: {folder}\nAuthorize the subscription you want to use for Roundbench in your browser. Desktop, CLI and CC Switch keep their own sign-ins.',
                  f'[라운드벤치] Claude 로그인 폴더: {folder}\n브라우저에서 라운드벤치에 쓸 구독 계정을 인증하세요. 데스크톱, CLI, CC Switch는 각자의 로그인을 유지합니다.'), flush=True)
    subprocess.run(command + ['auth', 'login', '--claudeai'] + (['--email', email] if email else []), env=claude_env('sub'))
    li = claude_logged_in()
    if li is not None:
        note_claude_login(li)
    print(f'[{app_name()}] ' + (ui_text('✓ 已登录。Roundbench 现在可以用 Claude 了。', '✓ Signed in. Roundbench can now use Claude.',
                                         '✓ 로그인했습니다. 이제 라운드벤치에서 Claude를 사용할 수 있습니다.') if li else
                               ui_text('还没有登录成功。可以再运行一次 council claude-login。', 'Sign-in incomplete. Run council claude-login again.',
                                       '로그인을 마치지 못했습니다. council claude-login을 다시 실행하세요.')))
    return 0 if li else 1


def selftest(live=False):
    global VERBOSE, REC_DIR, TOPIC_DIR, PANEL_ON
    REC_DIR = os.path.join(HOME, '_测试记录', '会商记录')   # 自检记录与正式记录分开，也不进面板
    TOPIC_DIR = os.path.join(HOME, '_测试记录', '话题')
    PANEL_ON = False
    ok = True
    rep = [f'Python：{sys.version.split()[0]}']
    try:
        rep.append('Codex 命令行：' + ' '.join(find_codex()))
    except CouncilError as e:
        rep.append('Codex 命令行：✗ ' + str(e))
        ok = False
    rep.append('Claude 命令行：' + (program('claude') or '✗ 没找到'))
    li = claude_logged_in()
    rep.append(ui_text('Claude 订阅登录（Roundbench 专用）：', 'Claude subscription (Roundbench): ', 'Claude 구독 로그인 (라운드벤치): ') + {True: '✓ 已登录',
                                     False: '⚠ 未登录（用 Claude 之前，在终端运行一次 council claude-login）',
                                     None: '? 无法检查'}[li] + f'（{claude_config_dir()}）')
    rep.append('中转站（CC Switch）：' + ('已启用' if relay_ready() else '未启用'))
    ag_on, ag_info = ag_status()
    rep.append('Antigravity：' + (f'✓ 正在运行（language server {ag_info}）' if ag_on else f'— {ag_info}（只在问 Antigravity 时才需要）'))
    missing = [n for n in ('规则', '单问', '主持', '主持_选题附加') + tuple(x for v in TEMPLATES.values() for x in v[:2])
               if not os.path.exists(os.path.join(TPL_DIR, n + '.md'))]
    rep.append('模板：' + ('✓ 齐全' if not missing else '✗ 缺少 ' + '、'.join(missing)))
    ok &= not missing
    VERBOSE = False
    try:
        d = create_debate_job('自检：模拟辩论', '选题', rounds=3, a='mock', b='mock', moderator='mock', verify=False, source='自检')
        run_job(d)
        s = (Path(d) / 'summary.md').read_text(encoding='utf-8')
        good = '主持人判断' in s and '提前达成一致' in s
        rep.append('模拟辩论流程：' + ('✓ 通过' if good else '✗ 结论文件不完整') + f'（{d}）')
        ok &= good
        d3 = create_debate_job('自检：模拟三方辩论', '审阅', rounds=2, a='mock', b='mock', c='mock', moderator='mock',
                               verify=False, source='自检')
        run_job(d3)
        t3 = (Path(d3) / 'transcript.md').read_text(encoding='utf-8')
        s3 = (Path(d3) / 'summary.md').read_text(encoding='utf-8')
        good = '### 丙（' in t3 and '三方都表示' in t3 and '丙：' in s3 and '主持人判断' in s3
        rep.append('模拟三方辩论：' + ('✓ 通过' if good else '✗ 记录不完整') + f'（{d3}）')
        ok &= good
        topic = '自检话题-' + uuid.uuid4().hex[:6]
        for q in ('第一问', '第二问'):
            run_job(create_ask_job('mock', q, thread=topic, source='自检'))
        t = rjson(thread_paths(topic)[0], {}) or {}
        good = 'mock' in (t.get('sessions') or {})
        rep.append('话题续接流程：' + ('✓ 通过' if good else '✗ 话题记录缺失'))
        ok &= good
        idx = build_index()   # 只生成、不写文件
        good = (idx['records_total'] >= 3 and any(x['key'] == thread_key(topic) for x in idx['topics'])
                and all(r.get('project') for r in idx['records']))
        rep.append('面板索引：' + ('✓ 通过' if good else '✗ 内容不完整') + f'（{idx["records_total"]} 条记录、{len(idx["projects"])} 个项目）')
        ok &= good
    except Exception as e:
        rep.append(f'模拟流程：✗ {e}')
        ok = False
    pk = [project_key({'app': 'Claude Code', 'title': t}) for t in ('X (fork)', 'X（fork）', 'X (fork 2)', 'X (fork) (fork)', ' X  （分支） ')]
    good = set(pk) == {'Claude Code|X'} and project_key({'app': 'Codex', 'title': '(fork)'}) == 'Codex|Codex'
    rep.append('项目分组规则：' + ('✓ 通过' if good else '✗ ' + '、'.join(pk)))
    ok &= good
    if live:
        for target, model, effort in (('codex', 'gpt-6-luna', 'low'), ('claude', 'haiku', 'low')):
            try:
                ans = run_job(create_ask_job(target, '只回复两个字：收到', model=model, effort=effort, raw=True, source='自检'))
                rep.append(f'真实调用 {target}：✓ {ans.strip()[:20]}')
            except CouncilError as e:
                rep.append(f'真实调用 {target}：✗ {e}')
                ok = False
        if ag_on:
            try:
                ans = run_job(create_ask_job('antigravity', '只回复两个字：收到', model='auto', effort='low', raw=True, source='自检'))
                rep.append(f'真实调用 antigravity：✓ {ans.strip()[:20]}')
            except CouncilError as e:
                rep.append(f'真实调用 antigravity：✗ {e}')
                ok = False
        else:
            rep.append('真实调用 antigravity：— 跳过（Antigravity 没有打开）')
    print('\n'.join(rep))
    if ok and not live:
        print(ui_text('本机检查通过', 'Local checks passed', '로컬 점검 통과'))
    else:
        print('自检结果：' + ('全部通过' if ok else '有问题，见上面打 ✗ 的项'))
    return 0 if ok else 1


# ---------------------------------------------------------------- 命令行
def _cli_receipt(d, st=None):
    try:
        st = st or read_job_status(d)
        rid, version = os.path.basename(d), result_version(st)
        if st.get('state') == 'done':
            record_fetched(d, 'cli', version=version)
        if version:
            receipt = mark_seen([rid], 'cli', {rid: version})
            if not receipt_matches(st, (receipt.get('ids') or {}).get(rid)):
                raise CouncilError(seen_path())
            write_panel()
    except (CouncilError, OSError) as exc:
        print(ui_text('签收未保存', 'Receipt was not saved', '수령 기록을 저장하지 못했습니다') + f' · {exc}', file=sys.stderr)


def _read_cli_text(path):
    """--prompt-file、--question-file：写错路径或不是 UTF-8 文本时，只说一句人话。"""
    try:
        with open(path, encoding='utf-8-sig') as f:
            return f.read()
    except FileNotFoundError:
        raise CouncilError(ui_text('找不到文件：', 'File not found: ', '파일을 찾을 수 없습니다: ') + str(path)) from None
    except UnicodeDecodeError:
        raise CouncilError(ui_text('这个文件不是 UTF-8 文本：', 'This file is not UTF-8 text: ', 'UTF-8 텍스트 파일이 아닙니다: ') + str(path)) from None
    except OSError as exc:
        raise CouncilError(ui_text('读不了这个文件：', 'Cannot read this file: ', '이 파일을 읽을 수 없습니다: ') + f'{path} · {exc.strerror or exc}') from None


def main(argv=None):
    args_in = sys.argv[1:] if argv is None else argv
    import argparse
    global VERBOSE
    ag_help = ui_text('默认在需要时自动打开 Antigravity，可在设置中关闭。',
                      'Antigravity opens automatically when needed by default. You can turn this off in Settings.',
                      '기본적으로 필요할 때 Antigravity가 자동으로 열립니다. 설정에서 끌 수 있습니다.')
    ap = argparse.ArgumentParser(prog='council', epilog=ag_help, description=ui_text('Roundbench：让 Codex、Claude 与 Antigravity（Gemini）互相调用、多轮讨论',
        'Roundbench · Ask Codex, Claude and Antigravity for a second opinion or debate.',
        '라운드벤치 · Codex, Claude, Antigravity에 의견을 묻거나 토론을 진행합니다.'))
    sub = ap.add_subparsers(dest='cmd', required=True)

    s = sub.add_parser('ask', epilog=ag_help, help='向一个模型提问（同一话题自动续接上下文）')
    s.add_argument('target', type=norm_engine, choices=ENGINES, help='codex / claude / antigravity（也可写 gemini）')
    s.add_argument('prompt', nargs='?', help='问题；不写则从 --prompt-file 或标准输入读取')
    s.add_argument('--prompt-file')
    s.add_argument('-f', '--file', action='append', default=[], help='附带的文本文件（可多次）')
    s.add_argument('-d', '--dir', action='append', default=[], help='允许对方只读查阅的目录（可多次）')
    s.add_argument('--thread', help='话题名（共享此前问答） / Topic name (shared Q&A) / 주제명 (이전 문답 공유)')
    detail = model_help(norm_engine(args_in[1]) if len(args_in) > 1 else None) if ('--help' in args_in or '-h' in args_in) and 'ask' in args_in else ''
    s.add_argument('--model', help='模型 / Model / 모델 · auto ' + detail)
    s.add_argument('--effort', help='按模型选择强度 / Effort by model / 모델별 추론 강도 · ' + detail)
    s.add_argument('--backend', choices=['sub', 'relay'], help='仅 Claude：sub=订阅（默认），relay=中转站（按量计费）')
    s.add_argument('--strong', action='store_true', help='用更强的模型（更慢、更耗额度）')
    s.add_argument('--sandbox', default='read-only', choices=['read-only', 'workspace-write'])
    s.add_argument('--cwd', help='Codex 的工作目录（写入模式必填）')
    s.add_argument('--raw', action='store_true', help='不加会商规则，原样发送')
    s.add_argument('--web', action='store_true', help='允许 Claude 上网检索')
    s.add_argument('--out', help='把回答另存一份到这个目录')
    s.add_argument('--from', dest='source', default='终端', help='记录里显示的提问方')
    s.add_argument('--background', action='store_true')

    g = sub.add_parser('debate', epilog=ag_help, help='两个模型独立作答 → 交叉质询 → 中立主持人总结')
    g.add_argument('question', nargs='?')
    g.add_argument('--question-file')
    g.add_argument('-t', '--template', default='通用', help='通用 / 选题 / 审阅 / 决策')
    g.add_argument('-f', '--file', action='append', default=[])
    g.add_argument('-d', '--dir', action='append', default=[])
    g.add_argument('--rounds', type=int)
    g.add_argument('--a', help='甲方，如 codex 或 codex:gpt-6-astra:high')
    g.add_argument('--b', help='乙方，如 claude、claude:opus:high 或 antigravity')
    g.add_argument('--c', help='丙方（可选）：写了就是三方辩论，如 antigravity 或 antigravity:gemini-4-hydrogen:xhigh')
    g.add_argument('--moderator', help='主持人：claude / codex / antigravity / none')
    g.add_argument('--stances', help=ui_text('立场，例如 a=pro,b=con,c=neutral（正方、反方、中立，可以只写一部分）',
                                             'Stances such as a=pro,b=con,c=neutral. Any subset works.', '입장. 예: a=pro,b=con,c=neutral (일부만 써도 됩니다)'))
    g.add_argument('--strong', action='store_true')
    g.add_argument('--claude-backend', choices=['sub', 'relay'])
    g.add_argument('--web', action='store_true', help='允许 Claude 一方上网检索')
    g.add_argument('--no-verify', action='store_true', help='不自动核验文献')
    g.add_argument('--out', help='把结论和记录另存一份到这个目录')
    g.add_argument('--from', dest='source', default='终端')
    g.add_argument('--background', action='store_true', help='后台运行，立即返回编号')
    g.add_argument('--quiet', action='store_true', help='后台运行时不弹出实时窗口')

    for name, hlp in (('status', '查看进度'), ('show', '查看结果')):
        x = sub.add_parser(name, help=hlp)
        x.add_argument('id', nargs='?', default='latest')
        if name == 'status':
            x.add_argument('--watch-json', action='store_true', help=argparse.SUPPRESS)
    x = sub.add_parser('export', help='重新导出结果 / Retry export / 결과 다시 내보내기')
    x.add_argument('id')
    x.add_argument('--out')
    sub.add_parser('list', help='最近的会商记录')
    sub.add_parser('threads', help='话题列表')
    x = sub.add_parser('panel', help=ui_text('打开 Roundbench 面板（浏览器，实时刷新）', 'Open the live Roundbench panel', '라운드벤치 실시간 패널 열기'))
    x.add_argument('--no-open', action='store_true', help='只更新面板数据，不打开浏览器')
    x.add_argument('--serve', action='store_true', default=True, help='用本机网址打开 / Open the local HTTP panel / 로컬 HTTP 패널 열기')
    x.add_argument('--file', dest='serve', action='store_false', help='打开本地面板文件 / Open the local panel file / 로컬 패널 파일 열기')
    x.add_argument('--app', action='store_true', help='用独立的应用窗口打开（Edge 应用模式，没有地址栏）')
    x.add_argument('--goto', default=None, help="打开（或切到已开着的窗口）以后跳到哪里，例如 '#studio=1'、'#job=编号'")
    sub.add_parser('version', help=ui_text('显示 Roundbench 版本', 'Show the Roundbench version', '라운드벤치 버전 보기'))
    x = sub.add_parser('shortcut', help='在桌面和开始菜单放快捷方式')
    mode = x.add_mutually_exclusive_group()
    mode.add_argument('--remove', action='store_true', help='删掉桌面和开始菜单里的快捷方式')
    mode.add_argument('--migrate', action='store_true', help=ui_text('升级已有快捷方式', 'Migrate existing shortcuts', '기존 바로 가기 이전'))
    x = sub.add_parser('taskbar', help='任务栏小窗：三个角色贴在任务栏左边，干活时自动出现')
    x.add_argument('--mode', choices=['auto', 'always', 'off'], help='auto 只在干活时显示 / always 一直显示（开机后也显示）/ off 不显示')
    x = sub.add_parser('remote', help='手机远程查看（经 Tailscale，只读）：on 开启 / off 关闭 / status 查看')
    x.add_argument('action', nargs='?', default='status', choices=['on', 'off', 'status'])
    x = sub.add_parser('serve', help='在本机网址提供面板（127.0.0.1）')
    x.add_argument('--port', type=int, default=8765)
    x = sub.add_parser('backfill', help='给旧记录补上"发起窗口"（从 Claude / Codex 的对话记录里找）')
    x.add_argument('--dry-run', action='store_true', help='只统计，不写入')
    x.add_argument('--hours', type=float, help='只看最近这么多小时内创建的记录')
    x = sub.add_parser('claude-login', help=ui_text('登录 Roundbench 专用的 Claude 订阅账号（会打开浏览器；任意一个你自己的账号都行）',
        'Sign in to Claude for Roundbench in your browser', '브라우저에서 라운드벤치 전용 Claude 구독 계정에 로그인'))
    x.add_argument('--email', help='预先填好登录邮箱')
    x = sub.add_parser('selftest', help='自检（默认不花额度）')
    x.add_argument('--live', action='store_true', help='再真实地各问一句（花极少额度）')
    x = sub.add_parser('resume', help=ui_text('继续中断的辩论', 'Resume an interrupted debate', '중단된 토론 이어서 진행'))
    x.add_argument('id', help=ui_text('辩论编号', 'Debate ID', '토론 ID'))
    for name, hlp in (('stop', ui_text('停下排队中或进行中的会商，已有的发言保留', 'Stop a queued or running session and keep its statements',
                                       '대기 중이거나 진행 중인 회의를 중지 (작성된 발언은 유지)')),
                      ('note', ui_text('给下一轮或主持人带句话', 'Send a note to the next round or moderator', '다음 라운드나 사회자에게 말 남기기')),
                      ('wrapup', ui_text('让辩论在这一轮结束后收尾', 'Wrap up a debate after the current round', '이번 라운드가 끝나면 토론 마무리'))):
        x = sub.add_parser(name, help=hlp)
        x.add_argument('id', help=ui_text('会商编号', 'Session ID', '회의 ID'))
        if name == 'note':
            x.add_argument('text', help=ui_text('补充内容', 'Note', '추가 내용'))
    x = sub.add_parser('run', help=argparse.SUPPRESS)
    x.add_argument('dir')

    a = ap.parse_args(argv)
    if a.cmd != 'run':
        try:
            collect_muse_opportunistic()   # 面板服务没开时，Muse 写好的回答也在这里顺手带回
        except Exception:
            pass
    try:
        if a.cmd == 'run':
            try:
                run_job(os.path.abspath(a.dir))
            finally:
                save_summaries()   # 结果已经写好，没有人在等这个进程
            return 0
        if a.cmd in ('status', 'show'):
            d = resolve(a.id)
            if a.cmd == 'status' and a.watch_json:   # watch.ps1 的长连接，每两秒取一次状态
                cfg = load_cfg()
                updated = None
                labels = watch_ui()
                while True:
                    st = read_job_status(d, cfg)
                    updated = st.get('updated') or updated
                    if st.get('stale_reason') in ('unreadable', 'timeout'):
                        st['watch_note'] = ui_text('状态待核实，继续监视', 'Status unconfirmed, still watching',
                                                   '상태 확인 중, 계속 감시합니다') + (f' · {updated}' if updated else '')
                    progress = '\n'.join(filter(None, [progress_text(st), *(st.get('choice_lines') or [])]))
                    print(json.dumps(dict(st, updated=updated, progress=progress, watch_ui=labels, resume=resume_hint(d, st))), flush=True)
                    if st.get('stale_reason') == 'exited' or st['state'] in ENDED:
                        return 0
                    time.sleep(3 if st.get('stale_reason') else 2)
            if a.cmd == 'status':
                print(status_text(d))
            else:
                st = read_job_status(d)
                print(result_text(d, st), flush=True)
                if st.get('state') in ENDED or st.get('stale_reason') == 'exited':
                    _cli_receipt(d, st)
            return 0
        if a.cmd == 'export':
            d = resolve(a.id, record_only=True)
            job = rjson_strict(record_file(d, 'job.json'), 'job.json ')
            if read_job_status(d)['state'] != 'done' or not (a.out or job.get('out_dir')):
                raise CouncilError(ui_text('需要已完成的记录和导出目录', 'A completed record and export directory are required',
                                           '완료된 기록과 내보낼 폴더가 필요합니다'))
            exported = export_result(d, job, a.out)
            set_status(d, **exported)
            if exported.get('export_error'):
                raise CouncilError(exported['export_error'])
            print(a.out or job['out_dir'])
            return 0
        if a.cmd == 'list':
            print(list_text(15))
            return 0
        if a.cmd == 'threads':
            print(threads_text())
            return 0
        if a.cmd == 'panel':
            try:
                target, _, warnings = str(open_panel(not a.no_open, a.serve, a.app, goto=a.goto)).partition('\n')
            except (OSError, CouncilError) as exc:
                if a.app and IS_WIN and not a.no_open:
                    import ctypes
                    ctypes.windll.user32.MessageBoxW(None, str(exc), app_name(), 0x10)
                raise CouncilError(str(exc)) from exc
            print(ui_text('[Roundbench] 面板', '[Roundbench] Panel', '[라운드벤치] 패널') + f' · {target}')
            if warnings:
                print(warnings, file=sys.stderr)
            return 0
        if a.cmd == 'version':
            print(ui_text(f'Roundbench v{VERSION}（原名白宫）', f'Roundbench v{VERSION} (formerly White House)',
                          f'라운드벤치 v{VERSION} (이전 이름 백악관)') + f' · {HOME}')
            return 0
        if a.cmd == 'shortcut':
            done = make_shortcuts(remove=a.remove, existing_only=a.migrate)
            if a.migrate and not done:
                return 0
            print((ui_text('[Roundbench] 已删除快捷方式：', '[Roundbench] Shortcuts removed:', '[라운드벤치] 바로 가기 삭제됨:') if a.remove else
                   ui_text('[Roundbench] 快捷方式已放好：', '[Roundbench] Shortcuts ready:', '[라운드벤치] 바로 가기 준비됨:'))
                  + ('\n  ' + '\n  '.join(done) if done else '（没有找到）'))
            if done and not a.remove:
                print(ui_text('在开始菜单里右键点击“Roundbench”，选择“固定到任务栏”。',
                              'Right-click Roundbench in the Start menu and choose Pin to taskbar.',
                              '시작 메뉴에서 라운드벤치를 마우스 오른쪽 버튼으로 클릭한 뒤 작업 표시줄에 고정하세요.'))
            return 0
        if a.cmd == 'taskbar':
            if a.mode:
                set_taskbar_mode(a.mode)
            else:
                ensure_taskbar()
            m = (load_cfg().get('panel') or {}).get('taskbar', 'auto')
            options = ui_text({'auto': '只在干活时显示', 'always': '一直显示（开机后也显示）', 'off': '不显示'},
                              {'auto': 'While working', 'always': 'Always (including at startup)', 'off': 'Hidden'},
                              {'auto': '작업 중에만 표시', 'always': '항상 표시 (시작 시 포함)', 'off': '숨김'})
            print(ui_text('[Roundbench] 任务栏小窗：', '[Roundbench] Taskbar widget: ', '[라운드벤치] 작업 표시줄 위젯: ') + options.get(m, m))
            return 0
        if a.cmd == 'remote':
            info = remote_on() if a.action == 'on' else remote_off() if a.action == 'off' else remote_info()
            state = info.get('state')
            if a.action == 'off':
                print(ui_text('手机查看已关闭', 'Remote access is off', '원격 보기를 껐습니다'))
                if remote_cfg().get('pending'):
                    print(ui_text('转发待清理', 'Forward cleanup pending', '전달 규칙 정리 대기 중'))
            elif info.get('running') is False:
                print(info.get('error') or ui_text('Tailscale 没有连上', 'Tailscale is disconnected', 'Tailscale 연결이 끊어졌습니다'))
            elif state in ('lost', 'suspended', 'unknown'):
                print(info.get('error') or {'lost': ui_text('转发已失效', 'Forwarding lost', '전달 규칙이 유실되었습니다'),
                      'suspended': ui_text('转发已暂停', 'Forwarding suspended', '전달이 일시 중지되었습니다'),
                      'unknown': ui_text('转发待核实', 'Forwarding unconfirmed', '전달 규칙 확인 필요')}[state])
            elif state == 'active' and info.get('url'):
                owner = info.get('owner') or ui_text('这台电脑的账号', 'the account on this PC', '이 컴퓨터의 계정')
                print(ui_text(f'[Roundbench] 手机远程查看：已开启（只读）\n  手机上打开：{info["url"]}（Tailscale 账号：{owner}）\n'
                              f'  首次确认身份请在自己的手机打开：{info["key_url"]}\n  口令只给你自己的设备用。关闭：council remote off',
                              f'[Roundbench] Read-only remote viewing is on.\n  Open {info["url"]} on your phone with Tailscale account {owner}.\n'
                              f'  Verify your own device once at {info["key_url"]}. Turn off with council remote off.',
                              f'[라운드벤치] 읽기 전용 원격 보기가 켜졌습니다.\n  휴대폰에서 {owner} Tailscale 계정으로 {info["url"]}을 여세요.\n'
                              f'  본인 기기에서 처음 한 번 {info["key_url"]}로 인증하세요. 끄려면 council remote off를 실행하세요.'))
            else:
                print(ui_text('[Roundbench] 手机远程查看：没有开启。', '[Roundbench] Remote viewing is off.', '[라운드벤치] 원격 보기가 꺼져 있습니다.')
                      + ('' if info.get('installed') else '\n' + TS_GUIDE) + (f'\n{info["warning"]}' if info.get('warning') else ''))
            return 0
        if a.cmd == 'serve':
            serve_panel(a.port)
            return 0
        if a.cmd == 'backfill':
            r = backfill_origins(a.dry_run, a.hours)
            print(backfill_text(r))
            if r.get('written'):
                write_panel()
            return 0
        if a.cmd == 'claude-login':
            return claude_login(a.email)
        if a.cmd == 'selftest':
            return selftest(a.live)
        if a.cmd == 'ask':
            prompt = a.prompt
            if prompt is None and a.prompt_file:
                prompt = _read_cli_text(a.prompt_file)
            if prompt is None and not sys.stdin.isatty():
                prompt = sys.stdin.read()
            d = create_ask_job(a.target, prompt, a.file, a.dir, a.thread, a.model, a.effort, a.backend, a.strong,
                               a.sandbox, os.path.abspath(a.cwd) if a.cwd else a.cwd, a.raw, a.out, a.web, a.source, origin=cli_origin(a.source))
            if a.background:
                spawn_runner(d)
                rid = os.path.basename(d)
                print(ui_text(f'[Roundbench] 已在后台提问，编号：{rid}（查看：council show {rid}）',
                              f'[Roundbench] Question started in the background. ID: {rid} · council show {rid}',
                              f'[라운드벤치] 백그라운드에서 질문을 시작했습니다. ID: {rid} · council show {rid}'))
                return 0
            VERBOSE = True
            print(result_text(d) if run_job(d) is not None else '')
            _cli_receipt(d)
            return 0
        if a.cmd == 'note':
            print(control_text(_panel_control('/api/note', os.path.basename(resolve(a.id, record_only=True)), a.text)))
            return 0
        if a.cmd in ('stop', 'wrapup'):
            d = resolve(a.id, record_only=True)
            print(control_text(stop_job(d, 'cli') if a.cmd == 'stop' else wrapup_job(d)))
            return 0
        if a.cmd == 'resume':
            d = reopen_debate(resolve(a.id, record_only=True))
        if a.cmd == 'debate':
            q = a.question
            if q is None and a.question_file:
                q = _read_cli_text(a.question_file)
            if q is None and not sys.stdin.isatty():
                q = sys.stdin.read()
            d = create_debate_job(q, a.template, a.rounds, a.a, a.b, a.moderator, a.file, a.dir, a.strong,
                                  a.claude_backend, a.out, False if a.no_verify else None, a.web, a.source, c=a.c,
                                  origin=cli_origin(a.source),
                                  stances=dict(p.partition('=')[::2] for p in a.stances.replace(' ', '').split(',')) if a.stances else None)
            if a.background:
                spawn_runner(d)
                win = (not a.quiet) and load_cfg().get('show_window', True) and open_window(d)
                rid, transcript = os.path.basename(d), os.path.join(d, 'transcript.md')
                window = ui_text('（已弹出实时窗口）', ' (live window opened)', ' (실시간 창 열림)') if win else ''
                print(ui_text(f'[Roundbench] 辩论已在后台开始，编号：{rid}{window}\n完整记录：{transcript}\n可视化面板：council panel（或直接打开 {PANEL_HTML}）\n查看结果：council show {rid}',
                              f'[Roundbench] Debate started in the background. ID: {rid}{window}\nTranscript: {transcript}\nPanel: council panel · {PANEL_HTML}\nResult: council show {rid}',
                              f'[라운드벤치] 백그라운드에서 토론을 시작했습니다. ID: {rid}{window}\n전체 기록: {transcript}\n패널: council panel · {PANEL_HTML}\n결과: council show {rid}'))
                return 0
        if a.cmd in ('debate', 'resume'):
            VERBOSE = True
            try:
                run_job(d)
            except (CouncilError, KeyboardInterrupt) as exc:
                hint = resume_hint(d, read_job_status(d))
                if hint:
                    print(hint, file=sys.stderr)
                if isinstance(exc, KeyboardInterrupt):
                    return 130
                raise
            print(result_text(d), flush=True)
            _cli_receipt(d)
            return 0
    except CouncilError as e:
        print(f'[{app_name()}] ' + str(e), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
