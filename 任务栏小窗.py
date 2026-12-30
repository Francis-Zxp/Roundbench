# -*- coding: utf-8 -*-
"""
Roundbench 小窗（v4）：照着 Agent HUD 的"简洁模式"做的一条浮在屏幕边上的圆角胶囊。
    · 贴在左边、右边时竖排，每家一行：左边是图标，外面一圈额度环；右边是用得最多的那个额度窗口的百分比。
      贴在上边、下边或放在任务栏上时横排。
    · 额度环把一个圆分成几段，一段是一个额度窗口（Claude、Codex：5 小时和本周；Antigravity：当前模型），
      填满的长度＝已经用掉的比例：绿色 < 70%，黄色 ≥ 70%，红色 ≥ 90%，读不到是灰色。
    · 图标表示这一家在做什么：空闲是官方图标；干活时换成小家伙，眼睛跟着鼠标转、轻轻上下浮动；
      等待显示两针小钟；完成是笑脸加勾；出错是叉眼加叉号；休息、没打开是闭眼、变淡；
      用不了（Antigravity 应用没开、Claude 没登录）时图标变淡，另加一个灰点。
    · 鼠标在一个图标上停 0.4 秒，旁边伸出成员名和活动、阶段或空闲额度；再移到这行字上，展开详情卡片：
      卡头显示题目和阶段，指向成员行可查额度与重置时间，卡片保留最近两场会商。
    · 会商结束时，那一家旁边滑出一枚提示条（停 4 秒，鼠标停在上面时不走），单击打开那条记录。
    · 单击胶囊打开 Roundbench（始终只用一个窗口）；按住拖到任意一条屏幕边，松手就贴住并记住（连同是哪块屏幕）；
      右键可以选贴哪条边、靠哪一头，以及"自动隐藏"：收进屏幕边、只留一道细条，鼠标碰到就滑出来。
    · v4.1：成员不再写死三位——按面板数据里的 agents（没有就是 Claude、Codex、Antigravity）排 1–8 位，竖排变长、横排变宽，
      详情卡每位成员一行；新成员用 小家伙-<小动物>-<表情>.png，没有图就用彩色圆点加首字母。
      所有文字有中文 / English / 한국어 三套，跟着 config.json 的 panel.lang；成员身份色跟着 panel.palette、panel.colors
      （和 面板素材/配色.js 的四套方案一模一样）；额度环仍用固定的状态色。

做法：一个归任务栏所有（owner = Shell_TrayWnd）的置顶、不抢焦点、每像素透明的小窗口，用系统自带的 GDI+ 绘制，
不用浏览器内核；透明的地方鼠标会穿过去，不挡别的窗口。图标是 面板素材\\任务栏 里现成的 PNG（品牌图标、三个小家伙
各种表情；小家伙-眼睛.json 记着没画眼睛那一张的眼睛位置）。

    pythonw 任务栏小窗.py                  运行（已经在运行就什么也不做）
    pythonw 任务栏小窗.py --preview        新版小窗的试用版：读正在用的 Roundbench 数据（只读），位置另存，不影响正式小窗

显示方式在面板的"设置 → 面板 → 任务栏小窗"里改，也可以在小窗上点右键：
    auto    只在干活时显示（默认）；闲下来 20 分钟后这个小程序自己退出，下次会商时再启动
    always  一直显示，开机后也显示
    off     不显示
"""
import ctypes
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from collections import OrderedDict
from contextlib import contextmanager
from ctypes import wintypes as W
from datetime import datetime
from functools import lru_cache
from http.client import HTTPConnection, HTTPException
from urllib.parse import quote


class _LazyCouncil:
    """council.py 连同它用到的网络库要占十几 MB 内存，小窗多数时候用不到它：第一次真正用到时才导入。
    读写属性都转给真正的模块，所以测试里 patch.object(widget.council, …) 照样有效。"""

    @staticmethod
    def _real():
        import council as real
        return real

    def __getattr__(self, name):
        return getattr(self._real(), name)

    def __setattr__(self, name, value):
        setattr(self._real(), name, value)

    def __delattr__(self, name):
        delattr(self._real(), name)


council = _LazyCouncil()

HOME = os.path.dirname(os.path.abspath(__file__))
PREVIEW = '--preview' in sys.argv[1:]
DEMO_FLOW = PREVIEW and '--demo' in sys.argv and sys.argv[sys.argv.index('--demo') + 1:][:1] == ['flow']
# 试用版读正式 Roundbench 的数据（只读），自己的摆放位置另存在 workspace 里
if PREVIEW and not DEMO_FLOW:
    from 设计预览 import LIVE as _preview_root
    LIVE = os.fspath(_preview_root)
else:
    LIVE = HOME
DATA_FILE = os.path.join(LIVE, '面板数据.js')
CFG_FILE = os.path.join(LIVE, 'config.json')
REC_DIR = os.path.join(LIVE, '会商记录')
PLACE_FILE = os.path.join(HOME, 'workspace', '小窗预览位置.json') if PREVIEW else None
STATE_FILE = os.path.join(HOME, 'workspace', '小窗预览.json') if PREVIEW else os.path.join(HOME, '任务栏小窗.json')
ASSET_DIR = os.path.join(HOME, '面板素材', '任务栏')
WINDOW_CLASS = 'AICouncilWidgetPreview' if PREVIEW else 'AICouncilTaskbar'
MUTEX = 'Local\\AICouncilWidgetPreview' if PREVIEW else 'Local\\AICouncilTaskbarWidget'


def preview_widget_identity(port, service):
    """启动器和小窗共用的实例身份，包含小窗自身版本、预览服务、数据根和端口。"""
    from hashlib import sha256
    with open(__file__, 'rb') as source:
        widget_version = sha256(source.read()).hexdigest()
    identity = dict(service, port=port, widget=widget_version)
    suffix = sha256(json.dumps(identity, sort_keys=True).encode('ascii')).hexdigest()[:32]
    return identity, suffix


if DEMO_FLOW:
    MUTEX += 'FlowDemo'
    WINDOW_CLASS += 'FlowDemo'
elif PREVIEW:
    from 设计预览 import PORT, preview_identity
    WIDGET_IDENTITY, _instance = preview_widget_identity(PORT, preview_identity())
    MUTEX += '-' + _instance
    WINDOW_CLASS += '-' + _instance
    STATE_FILE = os.path.join(HOME, 'workspace', '小窗预览-' + _instance + '.json')
ENGINES = ('claude', 'codex', 'antigravity')        # 默认的三位（面板数据里没有 agents 时）
EDGES = ('left', 'right', 'top', 'bottom')
FACES = ('normal', 'eyeless', 'happy', 'closed', 'x')
MAX_AGENTS = 8                                      # 最多排几位（和配色的 8 个身份色槽位一样多）


# ---------------------------------------------------------------- 成员表（和 面板素材/成员.js、council.MEMBERS 一致）
# id → (显示名, 厂商, 配色槽位, 头像图前缀)；头像图是 面板素材/任务栏/小家伙-<前缀>-<表情>.png，官方图标是 品牌-<id>.png
MEMBERS = {
    'claude': ('Claude', 'Anthropic', 0, 'claude'),
    'codex': ('Codex', 'OpenAI', 1, 'codex'),
    'antigravity': ('Antigravity', 'Google', 2, 'antigravity'),
    'deepseek': ('DeepSeek', 'DeepSeek', 3, 'whale'),
    'qwen': ('Qwen', 'Alibaba', 4, 'meerkat'),
    'kimi': ('Kimi', 'Moonshot', 5, 'owl'),
    'grok': ('Grok', 'xAI', 6, 'fox'),
    'mistral': ('Mistral', 'Mistral AI', 7, 'cat'),
    'cursor': ('Cursor', 'Anysphere', 8, 'mouse'),
    'copilot': ('Copilot', 'GitHub', 9, 'octopus'),
    'glm': ('GLM', 'Zhipu AI (Z.ai)', 10, 'elephant'),
    'doubao': ('Doubao', 'ByteDance', 11, 'hamster'),
    'minimax': ('MiniMax', 'MiniMax', 12, 'snail'),
    'hunyuan': ('Hunyuan', 'Tencent', 13, 'penguin'),
    'ernie': ('ERNIE', 'Baidu', 14, 'bear'),
    'llama': ('Llama', 'Meta', 15, 'alpaca'),
    'opencode': ('OpenCode', 'SST', 16, 'beaver'),
}
# 别名（和 面板素材/成员.js 一致，加上小窗以前就认的 agy）
ALIASES = {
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
    'agy': 'antigravity',
}
# 每位成员一种小动物（工作室里一共 17 种，互不重复）；17 套预渲染头像图都有，顺延过的自定义成员没有对得上的图（前缀 None），小窗用首字母圆片
SPECIES = {'claude': 'crab', 'codex': 'jellyfish', 'antigravity': 'rabbit', 'deepseek': 'whale', 'qwen': 'meerkat', 'kimi': 'owl', 'grok': 'fox', 'mistral': 'cat', 'cursor': 'mouse', 'copilot': 'octopus', 'glm': 'elephant', 'doubao': 'hamster', 'minimax': 'snail', 'hunyuan': 'penguin', 'ernie': 'bear', 'llama': 'alpaca', 'opencode': 'beaver'}
SPARE_SPRITES = ('whale', 'bear', 'owl', 'fox', 'penguin', 'cat')   # 不认得的新成员依次用这些小动物（已有头像图的六种排在前面）
ALL_SPECIES = SPARE_SPRITES + ('crab', 'jellyfish', 'rabbit', 'meerkat', 'mouse', 'octopus', 'elephant', 'hamster', 'snail', 'alpaca', 'beaver')   # 同一份名单里撞了物种时，后来的按这个顺序顺延
SLOT_COUNT = 17                                                    # 身份色一共 17 个：配色方案的 8 个 + EXTRA 的 9 个
# 从"谁发起的"那串文字里认人：老三位的顺序和以前一样（先认 codex 再认 claude）
MATCH = (('codex', ('codex',)), ('claude', ('claude',)), ('antigravity', ('antigravity', 'gemini')), ('deepseek', ('deepseek',)),
         ('qwen', ('qwen', 'tongyi')), ('kimi', ('kimi', 'moonshot')), ('grok', ('grok',)), ('mistral', ('mistral',)),
         ('cursor', ('cursor',)), ('copilot', ('copilot',)), ('glm', ('zhipu', 'chatglm', 'glm')), ('doubao', ('doubao', 'trae')),
         ('minimax', ('minimax',)), ('hunyuan', ('hunyuan', 'codebuddy')), ('ernie', ('ernie', 'wenxin')), ('llama', ('llama',)), ('opencode', ('opencode',)))
# 访客（面板素材/成员.js 的 GUESTS）：不是席位，不能被提问；面板数据的 guests 里说它在干活时，小窗才临时多一个图标。
# id → (显示名, 厂商, 小动物)；颜色和 配色.js 的 GUESTS 一致（亮 / 暗各一档，不随配色方案变）。
GUESTS = {'muse': ('Muse', 'Meta', 'alpaca')}
GUEST_COLORS = {'muse': {'light': '#8f3470', 'dark': '#d98fd3'}}
HEAD_CROPS = {'alpaca': (94, 14, 162, 91)}                  # 羊驼头像图里脑袋的范围（原图 256 像素里的 x0, y0, x1, y1）
GUEST_SECONDS = 3600                                # 和后端一致：交出去超过一小时没有回答就不再显示
NAMES = {k: v[0] for k, v in MEMBERS.items()}       # 成员显示名；后台线程读到面板数据里的新名字时整体换掉
NAMES.update((k, v[0]) for k, v in GUESTS.items())
_ID_RE = re.compile(r'[a-z0-9][a-z0-9._-]{0,31}')


NAME_MAX = 24


def wrap_label(label, fits):
    """把一段字折成几行：fits(text) 说这行放不放得下。有空格的西文在最后一个空格处断，下一行不以空格开头；
    中日韩文字（和放不下的长单词）照旧按字符断。"""
    out = []
    label = str(label).lstrip()
    while label and not fits(label):
        lo, hi = 1, len(label)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if fits(label[:mid]):
                lo = mid
            else:
                hi = mid - 1
        cut = lo
        inside_word = cut < len(label) and label[cut - 1].isascii() and label[cut - 1].isalnum() and label[cut].isascii() and label[cut].isalnum()
        if cut < len(label) and (label[cut] == ' ' or inside_word):
            space = label.rfind(' ', 1, cut + 1)
            if space > 0:
                cut = space
        line = label[:cut].rstrip()
        if line:
            out.append(line)
        label = label[cut:].lstrip()
    if label:
        out.append(label)
    return out


def clip_name(name):
    """成员名最多 24 字；超出的部分用「…」收尾，不再硬切。"""
    name = str(name).strip()
    return name if len(name) <= NAME_MAX else name[:NAME_MAX - 1].rstrip() + '…'


def roster(agents=None):
    """当前成员（按界面顺序）：[{id, name, vendor, slot, sprite}]，最多 8 位。agents 是面板数据里的 agents
    （['claude', …] 或 [{id, name, vendor, species}]），没有就是默认三位。认得的成员用固定的颜色槽位和头像；
    不认得的依次分到还空着的槽位、没人用的小动物（whale / bear / owl / fox / penguin / cat）。"""
    items = agents if isinstance(agents, (list, tuple)) and agents else list(ENGINES)
    specs, seen = [], set()
    for a in items:
        spec = {'id': a} if isinstance(a, str) else a if isinstance(a, dict) else {}
        mid = str(spec.get('id') or '').strip().lower()
        mid = ALIASES.get(mid, mid)
        if mid in seen or not _ID_RE.fullmatch(mid):
            continue
        seen.add(mid)
        specs.append((mid, spec))
        if len(specs) >= MAX_AGENTS:
            break
    if not specs:
        return roster(list(ENGINES))
    # 认得的成员按名单顺序占位：颜色或小动物已被前面的人占了，就顺延到没被占用的（顺延过的没有对得上的预渲染头像，sprite = None）
    used_slots, used_sprites, known = set(), set(), {}
    for mid, _ in specs:
        if mid not in MEMBERS:
            continue
        k = MEMBERS[mid]
        slot, species, sprite = k[2], SPECIES[mid], k[3]
        if slot in used_slots:
            slot, sprite = next((s for s in range(SLOT_COUNT) if s not in used_slots), -1), None
        if species in used_sprites:
            species, sprite = next((s for s in ALL_SPECIES if s not in used_sprites), species), None
        used_slots.add(slot)
        used_sprites.add(species)
        known[mid] = (slot, species, sprite)
    out = []
    for mid, spec in specs:
        name = spec.get('name') if isinstance(spec.get('name'), str) and spec.get('name').strip() else None
        vendor = spec.get('vendor') if isinstance(spec.get('vendor'), str) else None
        if mid in MEMBERS:
            k = MEMBERS[mid]
            slot, species, sprite = known[mid]
            out.append({'id': mid, 'name': clip_name(name or k[0]), 'vendor': vendor or k[1], 'slot': slot, 'sprite': sprite, 'species': species})
            continue
        slot = next((s for s in range(SLOT_COUNT) if s not in used_slots), -1)
        used_slots.add(slot)
        species = str(spec.get('species') or '').strip().lower()
        if not _ID_RE.fullmatch(species) or species in used_sprites:
            species = next((s for s in ALL_SPECIES if s not in used_sprites), ALL_SPECIES[len(out) % len(ALL_SPECIES)])
        used_sprites.add(species)
        out.append({'id': mid, 'name': clip_name(name or mid.title()), 'vendor': vendor or '', 'slot': slot, 'sprite': species, 'species': species})
    return out


def guest_member(mid, taken=()):
    """访客的 {id, name, vendor, slot, sprite, species}：用自己的小动物；和席位里的成员撞了就顺延到没人用的，
    顺延过的没有对得上的头像图（sprite = None），小窗用身份色首字母圆片（和成员重名时的现有规则一致）。"""
    name, vendor, species = GUESTS[mid]
    sprite = species
    if species in taken:
        species, sprite = next((s for s in ALL_SPECIES if s not in taken), species), None
    return {'id': mid, 'name': name, 'vendor': vendor, 'slot': -1, 'sprite': sprite, 'species': species, 'guest': True}


def read_guests(d, now):
    """面板数据里 guests 说在外面的访客：[{id, state, topic, since, count, job, ...}]，同一位多份交接合成一条（writing 优先，其次最早交出的）。
    state：out（只知道交出去了，静止的信封）、writing（回答文件在变，才流动）；late（交出超过 60 分钟）不再留位置。
    旧版数据的 working 当作 writing（那时超过一小时就不再列）。旧数据没有 guests、格式不对、不认得的、时间在未来的都忽略。"""
    found = {}
    for g in d.get('guests') if isinstance(d.get('guests'), list) else ():
        if not isinstance(g, dict) or g.get('id') not in GUESTS or g.get('state') not in ('out', 'writing', 'working'):
            continue
        since = g.get('since')
        if type(since) not in (int, float) or not math.isfinite(since) or since <= 0 or since > now + 5:
            continue
        legacy = g['state'] == 'working'
        if legacy and now - since > GUEST_SECONDS:
            continue
        state = 'out' if g['state'] == 'out' else 'writing'
        topic = ' '.join(str(g.get('topic') or '').split())[:60]
        found.setdefault(g['id'], []).append({'id': g['id'], 'state': state, 'topic': topic, 'since': since, 'job': g.get('job'),
                                              'seen': live_time(g.get('seen'), now), 'handoff': g.get('handoff'), 'from': g.get('from')})
    # 同一位的多份交接合成一条：正在写的优先，其次最早交出的；count 是份数
    return [dict(min(rows, key=lambda r: (r['state'] != 'writing', r['since'])), count=len(rows)) for rows in found.values()]


def guest_state(g):
    """访客画成什么样：回答文件在变才算在写，只是交出去了就是静止的信封。"""
    return 'run' if g['state'] == 'writing' else 'out'


def read_returns(d, now):
    """面板数据里的 returns：Muse（或别的访客）带回的记录。只留格式对的、最近 30 条；失败的带 fail。"""
    out = []
    for r in d.get('returns') if isinstance(d.get('returns'), list) else ():
        if (isinstance(r, dict) and isinstance(r.get('id'), str) and r['id'] and r.get('from') in GUESTS and isinstance(r.get('key'), str)
                and r['key'] and live_time(r.get('t'), now)):
            out.append({'id': r['id'], 'from': r['from'], 'key': r['key'], 'topic': ' '.join(str(r.get('topic') or '').split())[:60],
                        't': r['t'], 'to': r.get('to'), 'u': bool(r.get('u')), 'fail': r['fail'] if isinstance(r.get('fail'), str) and r['fail'] else None})
    return sorted(out, key=lambda r: -r['t'])[:30]


def name_of(e):
    return NAMES.get(e) or (MEMBERS[e][0] if e in MEMBERS else str(e or ''))


# ---------------------------------------------------------------- 界面语言：中文（默认）/ English / 한국어，跟着 config.json 的 panel.lang
LANGS = ('zh', 'en', 'ko')
LANG_NAMES = {'zh': '中文', 'en': 'English', 'ko': '한국어'}
LANG = 'zh'
TEXT = {
    'zh': {
        'app': 'Roundbench', 'window.title': '{app} 小窗', 'window.preview': '{app} 小窗（试用）',
        'state.idle': '待命', 'state.sleep': '休息', 'state.off': '没有打开', 'state.wait': '等待中', 'state.review': '核验文献',
        'state.think': '辩论作答', 'state.mod': '主持总结', 'state.run': '作答中', 'state.done': '完成', 'state.error': '出错',
        'strip.starting': '启动中', 'say.starting': '正在启动',
        'strip.review': '核验中', 'strip.think': '辩论中', 'strip.mod': '总结中', 'strip.run': '作答中', 'strip.search': '查资料',
        'menu.panel': '打开面板', 'menu.read_all': '全部看过', 'read.failed': '部分结果未能签收', 'win.left': '剩余 {n}%',
        'result.error': '出错', 'result.interrupted': '已中断', 'result.unknown': '结果未知', 'result.done': '完成',
        'toast.done': '会商完成', 'toast.error': '会商出错', 'toast.interrupted': '会商已中断', 'toast.unknown': '会商结果未知',
        'toast.ended': '会商结束', 'toast.more': '（共 {n} 项）', 'toast.open': '点开查看', 'toast.view': '查看',
        'say.queued': '排队中', 'queue.ahead': '排队中 · 前面还有 {n} 个', 'say.answering': '作答中', 'say.wait_for': '等 {name}', 'say.other': '对方', 'say.summary': '主持总结',
        'say.wait_mod': '等主持人', 'say.review': '核验文献', 'say.round': '第 {n} 轮质询', 'say.solo': '独立作答', 'say.stand_by': '等候主持',
        'line.queued': '排队中', 'line.ask': '{a} 问 {b}', 'line.answering': '{name} 回答中', 'line.mod': '主持总结', 'line.review': '文献核验',
        'line.round': '交叉质询 第 {n} 轮', 'line.opening': '开场陈述',
        'reset.done': '已重置', 'reset.min': '{m} 分钟后重置', 'reset.hm': '{h} 小时 {m} 分后重置', 'reset.h': '{h} 小时后重置', 'reset.at': '{day} {time} 重置',
        'reset.unknown': '重置时间未知',
        'week': ('周一', '周二', '周三', '周四', '周五', '周六', '周日'),
        'when.yesterday': '昨天', 'when.md': '{m}月{d}日',
        'recent.ask': '问 {name}', 'recent.debate': '辩论', 'recent.nway': '{n}方辩论',
        'summary.drag_failed': '位置没有保存', 'summary.drag_again': '请重新拖动一次', 'summary.running': '会商进行中', 'summary.more': ' · 另有 {n} 项',
        'summary.ended': '会商结束', 'summary.see': '{word} · 单击打开看结论', 'summary.idle': '现在空闲', 'summary.studio': ' · 单击打开工作室',
        'today.n': '今天 {n} 场会商', 'today.none': '今天还没有会商',
        'unread.n': '{n} 条新回复', 'unread.one': '1 条新回复', 'summary.unread_open': '',
        'peek.signin': '没登录', 'peek.app_off': '应用没开', 'peek.no_quota': '读不到额度',
        'win.5h.short': '5h', 'win.week.short': '周', 'win.model.short': '模型', 'win.5h': '5 小时', 'win.week': '本周', 'win.model': '模型',
        'avail.claude': 'Roundbench 还没登录 Claude', 'avail.antigravity': 'Antigravity 应用没有打开', 'avail.ag_stuck': 'Antigravity 没有响应，请重启它', 'peek.app_stuck': '没有响应',
        'card.running': '进行中 {n} 项', 'card.just': '刚结束', 'card.idle': '空闲', 'card.reading': '正在读取额度…', 'card.no_reading': '没有读数',
        'card.current': '正在会商', 'card.more': '另有 {n} 项', 'card.recent': '最近会商', 'card.studio': '打开工作室', 'card.stats': '统计',
        'card.refresh': '刷新', 'card.refreshed': '已刷新', 'card.updated': '数据更新于 {t}',
        'menu.studio': '打开工作室', 'menu.align_left': '靠左', 'menu.align_top': '靠上', 'menu.center': '居中', 'menu.align_right': '靠右',
        'menu.align_bottom': '靠下', 'menu.dock_left': '贴在左边', 'menu.dock_right': '贴在右边', 'menu.dock_top': '贴在上边',
        'menu.dock_bottom': '贴在下边', 'menu.taskbar': '放回任务栏', 'menu.autohide': '自动隐藏', 'menu.lang': '语言',
        'menu.position': '位置', 'menu.align': '对齐', 'menu.display': '显示方式',
        'menu.close_preview': '关闭试用小窗', 'menu.auto': '只在干活时显示', 'menu.always': '一直显示（开机后也显示）', 'menu.off': '不显示',
    },
    'en': {
        'app': 'Roundbench', 'window.title': '{app} widget', 'window.preview': '{app} widget (preview)',
        'state.idle': 'Idle', 'state.sleep': 'Resting', 'state.off': 'Not running', 'state.wait': 'Waiting', 'state.review': 'Checking refs',
        'state.think': 'Debating', 'state.mod': 'Summarizing', 'state.run': 'Answering', 'state.done': 'Done', 'state.error': 'Failed',
        'strip.starting': 'Starting', 'say.starting': 'Starting',
        'strip.review': 'Checking', 'strip.think': 'Debating', 'strip.mod': 'Summary', 'strip.run': 'Replying', 'strip.search': 'Searching',
        'menu.panel': 'Open panel', 'menu.read_all': 'Mark all as read', 'read.failed': 'Some results could not be marked as read', 'win.left': '{n}% left',
        'result.error': 'Failed', 'result.interrupted': 'Interrupted', 'result.unknown': 'Result unknown', 'result.done': 'Done',
        'toast.done': 'Session done', 'toast.error': 'Session failed', 'toast.interrupted': 'Session interrupted', 'toast.unknown': 'Result unknown',
        'toast.ended': 'Session ended', 'toast.more': ' ({n} total)', 'toast.open': 'Click to view', 'toast.view': 'View',
        'say.queued': 'Queued', 'queue.ahead': 'Queued · {n} ahead', 'say.answering': 'Answering', 'say.wait_for': 'Waiting for {name}', 'say.other': 'the other side',
        'say.summary': 'Summarizing', 'say.wait_mod': 'Waiting for moderator', 'say.review': 'Checking refs', 'say.round': 'Round {n} cross-exam',
        'say.solo': 'Opening answer', 'say.stand_by': 'Standing by',
        'line.queued': 'Queued', 'line.ask': '{a} asks {b}', 'line.answering': '{name} answering', 'line.mod': 'Moderator summary',
        'line.review': 'Reference check', 'line.round': 'Cross-exam round {n}', 'line.opening': 'Opening statements',
        'reset.done': 'Reset', 'reset.min': 'Resets in {m} min', 'reset.hm': 'Resets in {h} h {m} min', 'reset.h': 'Resets in {h} h', 'reset.at': 'Resets {day} {time}',
        'reset.unknown': 'Reset time unknown',
        'week': ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'),
        'months': ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'),
        'when.yesterday': 'Yesterday', 'when.md': '{mon} {d}',
        'recent.ask': 'Asked {name}', 'recent.debate': 'Debate', 'recent.nway': '{n}-way debate',
        'summary.drag_failed': 'Position not saved', 'summary.drag_again': 'Please drag it again', 'summary.running': 'Session in progress',
        'summary.more': ' · {n} more', 'summary.ended': 'Session ended', 'summary.see': '{word} · Click to see the conclusion',
        'summary.idle': 'All idle', 'summary.studio': ' · Click to open the studio',
        'today.n': '{n} sessions today', 'today.n.1': '1 session today', 'today.none': 'No sessions yet today',
        'unread.n': '{n} new replies', 'unread.one': '1 new reply', 'summary.unread_open': '',
        'peek.signin': 'Not signed in', 'peek.app_off': 'App not open', 'peek.no_quota': 'No quota data',
        'win.5h.short': '5h', 'win.week.short': '7d', 'win.model.short': 'model', 'win.5h': '5-hour', 'win.week': 'Weekly', 'win.model': 'Model',
        'avail.claude': 'Claude isn’t signed in yet', 'avail.antigravity': 'The Antigravity app isn’t open', 'avail.ag_stuck': 'Antigravity isn’t responding. Restart it', 'peek.app_stuck': 'Not responding',
        'card.running': '{n} running', 'card.just': 'Just finished', 'card.idle': 'Idle', 'card.reading': 'Reading quota…', 'card.no_reading': 'No reading',
        'card.current': 'Current session', 'card.more': '{n} more', 'card.recent': 'Recent', 'card.studio': 'Open studio', 'card.stats': 'Stats',
        'card.refresh': 'Refresh', 'card.refreshed': 'Refreshed', 'card.updated': 'Updated {t}',
        'menu.studio': 'Open studio', 'menu.align_left': 'Align left', 'menu.align_top': 'Align top', 'menu.center': 'Center',
        'menu.align_right': 'Align right', 'menu.align_bottom': 'Align bottom', 'menu.dock_left': 'Dock left', 'menu.dock_right': 'Dock right',
        'menu.dock_top': 'Dock top', 'menu.dock_bottom': 'Dock bottom', 'menu.taskbar': 'Move to taskbar', 'menu.autohide': 'Auto-hide',
        'menu.position': 'Position', 'menu.align': 'Align', 'menu.display': 'Display',
        'menu.lang': 'Language', 'menu.close_preview': 'Close preview widget', 'menu.auto': 'Show only while working',
        'menu.always': 'Always show (also at startup)', 'menu.off': 'Don’t show',
    },
    'ko': {
        'app': '라운드벤치', 'window.title': '{app} 위젯', 'window.preview': '{app} 위젯 (미리보기)',
        'state.idle': '대기', 'state.sleep': '휴식', 'state.off': '꺼져 있음', 'state.wait': '대기 중', 'state.review': '문헌 확인 중',
        'state.think': '토론 중', 'state.mod': '사회자 정리 중', 'state.run': '답변 중', 'state.done': '완료', 'state.error': '오류',
        'strip.starting': '시작 중', 'say.starting': '시작 중',
        'strip.review': '확인 중', 'strip.think': '토론 중', 'strip.mod': '정리 중', 'strip.run': '답변 중', 'strip.search': '검색 중',
        'menu.panel': '패널 열기', 'menu.read_all': '모두 읽음으로 표시', 'read.failed': '일부 결과를 읽음으로 표시하지 못했습니다', 'win.left': '{n}% 남음',
        'result.error': '오류', 'result.interrupted': '중단됨', 'result.unknown': '결과 알 수 없음', 'result.done': '완료',
        'toast.done': '회의 완료', 'toast.error': '회의 오류', 'toast.interrupted': '회의 중단됨', 'toast.unknown': '결과 알 수 없음',
        'toast.ended': '회의 종료', 'toast.more': ' (총 {n}건)', 'toast.open': '눌러서 보기', 'toast.view': '보기',
        'say.queued': '대기열', 'queue.ahead': '대기 중 · 앞에 {n}개', 'say.answering': '답변 중', 'say.wait_for': '{name} 기다리는 중', 'say.other': '상대', 'say.summary': '사회자 정리 중',
        'say.wait_mod': '사회자 기다리는 중', 'say.review': '문헌 확인 중', 'say.round': '{n}라운드 질의', 'say.solo': '각자 답변 중', 'say.stand_by': '사회 대기 중',
        'line.queued': '대기열', 'line.ask': '{a} → {b} 질문', 'line.answering': '{name} 답변 중', 'line.mod': '사회자 정리', 'line.review': '문헌 확인',
        'line.round': '교차 질의 {n}라운드', 'line.opening': '모두 발언',
        'reset.done': '재설정됨', 'reset.min': '{m}분 후 재설정', 'reset.hm': '{h}시간 {m}분 후 재설정', 'reset.h': '{h}시간 후 재설정', 'reset.at': '{day} {time} 재설정',
        'reset.unknown': '재설정 시간 알 수 없음',
        'week': ('월요일', '화요일', '수요일', '목요일', '금요일', '토요일', '일요일'),
        'when.yesterday': '어제', 'when.md': '{m}월 {d}일',
        'recent.ask': '{name}에게 질문', 'recent.debate': '토론', 'recent.nway': '{n}자 토론',
        'summary.drag_failed': '위치를 저장하지 못했어요', 'summary.drag_again': '다시 끌어다 놓아 주세요', 'summary.running': '회의 진행 중',
        'summary.more': ' · 외 {n}건', 'summary.ended': '회의 종료', 'summary.see': '{word} · 클릭하면 결론을 볼 수 있어요',
        'summary.idle': '모두 쉬는 중', 'summary.studio': ' · 클릭하면 스튜디오가 열려요',
        'today.n': '오늘 회의 {n}건', 'today.none': '오늘은 아직 회의가 없어요',
        'unread.n': '새 답변 {n}건', 'unread.one': '새 답변 1건', 'summary.unread_open': '',
        'peek.signin': '로그인 필요', 'peek.app_off': '앱 꺼짐', 'peek.no_quota': '사용량 정보 없음',
        'win.5h.short': '5시간', 'win.week.short': '주간', 'win.model.short': '모델', 'win.5h': '5시간', 'win.week': '주간', 'win.model': '모델',
        'avail.claude': 'Claude 로그인이 필요해요', 'avail.antigravity': 'Antigravity 앱이 열려 있지 않아요', 'avail.ag_stuck': 'Antigravity가 응답하지 않아요. 다시 시작하세요', 'peek.app_stuck': '응답 없음',
        'card.running': '진행 중 {n}건', 'card.just': '방금 끝남', 'card.idle': '쉬는 중', 'card.reading': '사용량 읽는 중…', 'card.no_reading': '값 없음',
        'card.current': '진행 중인 회의', 'card.more': '외 {n}건', 'card.recent': '최근 회의', 'card.studio': '스튜디오 열기', 'card.stats': '통계',
        'card.refresh': '새로고침', 'card.refreshed': '새로고침 완료', 'card.updated': '{t} 기준',
        'menu.studio': '스튜디오 열기', 'menu.align_left': '왼쪽 정렬', 'menu.align_top': '위쪽 정렬', 'menu.center': '가운데 정렬',
        'menu.align_right': '오른쪽 정렬', 'menu.align_bottom': '아래쪽 정렬', 'menu.dock_left': '왼쪽에 붙이기', 'menu.dock_right': '오른쪽에 붙이기',
        'menu.dock_top': '위쪽에 붙이기', 'menu.dock_bottom': '아래쪽에 붙이기', 'menu.taskbar': '작업 표시줄로 이동', 'menu.autohide': '자동 숨기기',
        'menu.position': '위치', 'menu.align': '정렬', 'menu.display': '표시 방식',
        'menu.lang': '언어', 'menu.close_preview': '미리보기 위젯 닫기', 'menu.auto': '작업할 때만 표시', 'menu.always': '항상 표시 (부팅 후에도)',
        'menu.off': '표시 안 함',
    },
}
for lang, label in zip(('zh', 'en', 'ko'), ('待查看 {n} 项', '{n} to review', '확인할 결과 {n}건')):
    TEXT[lang]['unread.review'] = label
# v4.12：词和 面板素材/状态.js 一致（阶段、席位、交出去的人、数量）
for lang, row in zip(LANGS, (
        dict(zip(('result.stopped', 'result.unknown', 'toast.stopped', 'toast.unknown', 'state.sent', 'state.fail', 'state.verify', 'state.out',
                  'say.round', 'say.solo', 'say.summary', 'say.wait_check', 'line.round', 'line.opening', 'line.mod', 'line.review', 'state.review', 'say.review',
                  'card.running', 'card.queued', 'card.out', 'quiet', 'pace', 'toast.returned', 'toast.return_failed', 'strip.sent', 'strip.fail'),
                 ('已停止', '待核实', '会商已停止', '待核实', '已交稿', '没答上', '核验', '已交出',
                  '质询 {n}', '独立作答', '总结', '等核验', '质询 {n}', '独立作答', '总结', '核验', '核验', '核验',
                  '{n} 进行', '{n} 排队', '{n} 交出', '{t}没动静', '照这样，{t} 用完', 'Muse 带回了', 'Muse 没有收回', '已交稿', '没答上'))),
        dict(zip(('result.stopped', 'result.unknown', 'toast.stopped', 'toast.unknown', 'state.sent', 'state.fail', 'state.verify', 'state.out',
                  'say.round', 'say.solo', 'say.summary', 'say.wait_check', 'line.round', 'line.opening', 'line.mod', 'line.review', 'state.review', 'say.review',
                  'card.running', 'card.queued', 'card.out', 'quiet', 'pace', 'toast.returned', 'toast.return_failed', 'strip.sent', 'strip.fail'),
                 ('Stopped', 'Unconfirmed', 'Session stopped', 'Unconfirmed', 'Submitted', 'No answer', 'Source check', 'Handed over',
                  'Round {n}', 'Opening', 'Summary', 'Waiting for source check', 'Round {n}', 'Opening', 'Summary', 'Source check', 'Source check', 'Source check',
                  '{n} running', '{n} queued', '{n} handed over', 'Quiet for {t}', 'Gone by {t}', 'Muse brought it back', 'Muse: not collected', 'Sent', 'Failed'))),
        dict(zip(('result.stopped', 'result.unknown', 'toast.stopped', 'toast.unknown', 'state.sent', 'state.fail', 'state.verify', 'state.out',
                  'say.round', 'say.solo', 'say.summary', 'say.wait_check', 'line.round', 'line.opening', 'line.mod', 'line.review', 'state.review', 'say.review',
                  'card.running', 'card.queued', 'card.out', 'quiet', 'pace', 'toast.returned', 'toast.return_failed', 'strip.sent', 'strip.fail'),
                 ('중지됨', '확인 필요', '회의 중지됨', '확인 필요', '제출함', '답변 실패', '출처 확인', '인계함',
                  '질의 {n}', '독립 답변', '요약', '출처 확인 대기', '질의 {n}', '독립 답변', '요약', '출처 확인', '출처 확인', '출처 확인',
                  '{n} 진행', '{n} 대기', '{n} 인계', '{t}째 조용함', '이대로면 {t} 소진', 'Muse가 답을 가져왔어요', 'Muse: 가져오지 못함', '제출', '실패'))))):
    TEXT[lang].update(row)
CN_NUM = {2: '两', 3: '三', 4: '四', 5: '五', 6: '六', 7: '七', 8: '八'}

TEXT['zh'].update({'data.failed': '任务数据不可用', 'data.last': '上次成功读取于 {t}',
                   'config.failed': '设置读取失败',
                   'save.position': '位置未保存', 'save.lang': '语言未保存', 'save.autohide': '自动隐藏设置未保存', 'open.failed': '面板未打开'})
TEXT['en'].update({'data.failed': 'Task data unavailable', 'data.last': 'Last read at {t}',
                   'config.failed': 'Settings unavailable',
                   'save.position': 'Position not saved', 'save.lang': 'Language not saved', 'save.autohide': 'Auto-hide not saved', 'open.failed': 'Panel unavailable'})
TEXT['ko'].update({'data.failed': '작업 데이터를 읽을 수 없음', 'data.last': '마지막으로 읽은 시각 {t}',
                   'config.failed': '설정을 읽을 수 없음',
                   'save.position': '위치 저장 실패', 'save.lang': '언어 저장 실패', 'save.autohide': '자동 숨기기 저장 실패', 'open.failed': '패널을 열 수 없음'})

ACTIVITY_WORDS = {
    'think': ('思考', 'Think', '생각'), 'read': ('读文件', 'Read', '읽기'),
    'search': ('查资料', 'Search', '검색'), 'shell': ('跑命令', 'Run', '실행'),
    'edit': ('改文件', 'Edit', '수정'), 'write': ('写回答', 'Write', '작성'),
    'tool': ('用工具', 'Tool', '도구'),
}
FLOW_WORDS = {
    'ask': ('提问', 'Ask', '질문'), 'answer': ('交回', 'Reply', '답변'),
    'fetched': ('已签收', 'Received', '수신 완료'), 'error': ('退回', 'Returned', '반송'),
    'assign': ('派活', 'Assign', '배정'), 'statement': ('交稿', 'Submit', '제출'),
    'challenge': ('质疑', 'Challenge', '이의 제기'), 'agree': ('认同', 'Agree', '동의'),
    'verify': ('核验', 'Verify', '검증'), 'summary': ('总结', 'Summary', '정리'),
    'handoff': ('交接', 'Handoff', '인계'), 'return': ('带回', 'Bring back', '회신'),
}
for words in (ACTIVITY_WORDS, FLOW_WORDS, {'user': ('用户', 'User', '사용자'), 'system': ('系统', 'System', '시스템')}):
    for key, values in words.items():
        for lang, value in zip(LANGS, values):
            TEXT[lang]['live.' + key] = value
for lang, label in zip(LANGS, ('最近交接', 'Recent handoffs', '최근 인계')):
    TEXT[lang]['card.handoffs'] = label
for lang, labels in zip(LANGS, (
        ('部分交稿', '旧读数', '读取失败', '未取到样本', '应用未开'),
        ('Partial', 'Stale', 'Read failed', 'No sample', 'App closed'),
        ('일부 제출', '이전 값', '조회 실패', '표본 없음', '앱 종료'))):
    TEXT[lang].update(zip(('line.partial', 'win.old', 'win.read_failed', 'win.missing', 'win.closed'), labels))


def live_time(value, now=None):
    return value if (type(value) in (float, int) and 0 < value < 253402300799
                     and (now is None or value <= now + 5)) else 0


def valid_flows(flows, now):
    for f in flows if isinstance(flows, list) else ():
        if (isinstance(f, dict) and live_time(f.get('t'), now)
                and all(isinstance(f.get(key), str) and f[key] for key in ('id', 'k', 'from', 'to'))
                and f['k'] in FLOW_WORDS):
            yield f


class LiveActivity:
    """每个任务保留最近五行。按席位识别活动变化，按事件编号识别传递。"""

    def __init__(self):
        self.rows = {}
        self.previous = {}
        self.flow_ids = {}
        self.by_member = {}
        self.topic_rows = {}

    def update(self, jobs, running, now):
        new_flows = []
        working = {j['id'] for j in running if j.get('state') == 'running' and debate_phase(j)[0] != 'verify'}
        # 后端说这一席已经交稿、没答上、在等的，就不再有「正在做什么」，哪怕 60 秒内还留着它最后一条活动
        writers = {j['id']: {s['id'] for s in now_of(j)['seats'] if isinstance(s, dict) and s.get('state') == 'write'}
                   for j in running if now_of(j)}
        self.by_member = {}
        for jid in self.rows.keys() - jobs.keys():
            del self.rows[jid], self.previous[jid], self.flow_ids[jid]
        for jid, live in jobs.items():
            if not isinstance(live, dict):
                continue
            rows = [row for row in self.rows.get(jid, ()) if live_time(row[0], now)]
            known = self.flow_ids.get(jid, set())
            present = set()
            for f in valid_flows(live.get('flow'), now):
                key, k, t = f['id'], f['k'], f['t']
                if key not in known and key not in present:
                    label = ' '.join(str(f.get('l') or '').split())[:40]
                    row = (t, k, f['to'] if k == 'fetched' else f['from'], None if k == 'fetched' else f['to'], label)
                    # 同一任务只有一次签收；真实回执可校正预览行的时间、收件人。
                    if k == 'fetched':
                        rows = [item for item in rows if item[1] != 'fetched']
                    if k != 'fetched' or not ('fetched' in known or 'fetched' in present):
                        new_flows.append(f)
                    rows.append(row)
                    if jid.startswith('topic-') and k in ('handoff', 'return'):
                        self.topic_rows[key] = row
                present.add(key)
                if k == 'fetched':
                    present.add('fetched')
            self.flow_ids[jid] = present
            prev, current = self.previous.get(jid, {}), {}
            acts = live.get('act')
            for seat, act in acts.items() if isinstance(acts, dict) else ():
                if not isinstance(act, dict):
                    continue
                e, k, t = act.get('e'), act.get('k'), live_time(act.get('t'), now)
                if not isinstance(e, str) or e in ('system', 'user') or not isinstance(k, str) or k not in ACTIVITY_WORDS or not t:
                    continue
                label = ' '.join(str(act.get('l') or '').split())[:40]
                previous = prev.get(seat)
                if previous and previous[1:3] == (k, e) and live_time(previous[0], now):
                    row = previous
                    if label != previous[4]:
                        row = (*previous[:4], label)
                        rows = [row if item is previous else item for item in rows]
                else:
                    row = (live_time(act.get('since'), now) or t, k, e, None, label)
                    if k != 'think':
                        rows.append(row)
                current[seat] = row
                if jid in working and now - t <= 60 and (jid not in writers or e in writers[jid]) and (e not in self.by_member or t >= self.by_member[e][1]):
                    self.by_member[e] = (k, t, label)
            self.previous[jid] = current
            self.rows[jid] = sorted(rows, key=lambda row: row[0])[-5:]
        topics = sorted(self.topic_rows.items(), key=lambda item: item[1][0])
        self.topic_rows = {key: row for key, row in topics[-5:] if -5 <= now - row[0] <= 600}
        return sorted(new_flows, key=lambda f: f['t'])

    def current(self, now):
        return {e: k for e, (k, t, _) in self.by_member.items() if -5 <= now - t <= 60}


def tr(key, n=None, **kw):
    """当前语言的一句话；这种语言缺这个词条就用中文。n：数量（单数另有词条时用它，例如英文的 today.n.1）。"""
    table = TEXT.get(LANG) or TEXT['zh']
    if n is not None:
        kw['n'] = n
        s = table.get(f'{key}.{n}') if n == 1 else None
        if s is None:
            s = table.get(key, TEXT['zh'].get(key, key))
    else:
        s = table.get(key, TEXT['zh'].get(key, key))
    return s.format(**kw) if kw and isinstance(s, str) else s


def window_title():
    return tr('window.preview' if PREVIEW else 'window.title', app=tr('app'))


def set_lang(lang, hwnd=None):
    global LANG
    previous = LANG
    LANG = lang if lang in LANGS else 'zh'
    if hwnd and LANG != previous:
        u32.SetWindowTextW(hwnd, window_title())
    return LANG


# ---------------------------------------------------------------- 成员身份色：和 面板素材/配色.js 的四套方案逐位一致（亮 / 暗两种）
PALETTES = {
    'clay': {'light': ('#c55c43', '#4c7dd9', '#2faf96', '#835cbe', '#819f47', '#2594b3', '#c6952c', '#d06091'),
             'dark': ('#d3694d', '#5483dd', '#28aa91', '#9470cd', '#76923f', '#1794b5', '#ba8b25', '#cc6490')},
    'mist': {'light': ('#c3755c', '#5d87c5', '#50b39b', '#9077bc', '#89a458', '#3a99ba', '#c99d4e', '#c77596'),
             'dark': ('#c6725b', '#577fc9', '#2baa94', '#9176bf', '#779241', '#098db2', '#b68c39', '#c06e93')},
    'vivid': {'light': ('#d54d1d', '#0e6ee6', '#14aa8e', '#8347cf', '#719502', '#0187ab', '#cc9311', '#d43b86'),
              'dark': ('#e6653c', '#3783f0', '#0bac8f', '#9867e1', '#719502', '#0e94ba', '#bf8804', '#db5392')},
    'okabe': {'light': ('#D55E00', '#0072B2', '#009E73', '#CC79A7', '#E69F00', '#56B4E9', '#8C8C2B', '#A35F9A'),
              'dark': ('#d55e00', '#0072b2', '#009e73', '#c673a1', '#c0850d', '#3c9cd0', '#8c8c2b', '#a35f9a')},
}
# 槽位 8–16：其他主流智能体的身份色（不随配色方案变；和 配色.js 的 EXTRA 逐位一致：cursor copilot glm doubao minimax hunyuan ernie llama opencode）
EXTRA_COLORS = {'light': ('#c658c3', '#7f74eb', '#3f8f00', '#21884f', '#eb475f', '#d0661c', '#8a8000', '#a8602e', '#178581'),
                'dark': ('#de72da', '#9486fc', '#79c93f', '#42a066', '#fe5f71', '#ea7e38', '#a8a02e', '#c4784a', '#3e9c98')}
OTHER_COLOR = {'light': '#a1a6b4', 'dark': '#69708a'}   # 第 9 位起（或槽位用完）：中性灰
_HEX_RE = re.compile(r'#[0-9a-fA-F]{6}')


def mix_hex(a, b, t):
    """和 配色.js 的 mix 一样：逐个通道 a + (b - a)·t，四舍五入（.5 进位，同 JS 的 Math.round）。"""
    A, B = (int(a[i:i + 2], 16) for i in (1, 3, 5)), [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return '#' + ''.join(f'{int(math.floor(v + (B[i] - v) * t + 0.5)):02x}' for i, v in enumerate(A))


def agent_hex(slot, mode='light', scheme='clay', override=None):
    """成员身份色（'#rrggbb'）：先看用户覆盖（暗色下提亮 8%），再按方案和槽位取；槽位超出 0–7 用中性灰。"""
    mode = 'dark' if mode == 'dark' else 'light'
    if isinstance(override, str) and _HEX_RE.fullmatch(override):
        return mix_hex(override, '#ffffff', 0.08) if mode == 'dark' else override.lower()
    if isinstance(slot, int) and 0 <= slot < MAX_AGENTS:
        return PALETTES.get(scheme, PALETTES['clay'])[mode][slot].lower()
    if isinstance(slot, int) and MAX_AGENTS <= slot < SLOT_COUNT:
        return EXTRA_COLORS[mode][slot - MAX_AGENTS]
    return OTHER_COLOR[mode]


def ink_hex(color, mode='light'):
    """写在字上的身份色（同 配色.js 的 agentInk）：暗色下混 35% 白，亮色下混 28% 黑。"""
    return mix_hex(color, '#ffffff', 0.35) if mode == 'dark' else mix_hex(color, '#000000', 0.28)


def argb(h, a=0xFF):
    return (a << 24) | int(h[1:7], 16)


# ---------------------------------------------------------------- Win32 / GDI+
u32 = ctypes.WinDLL('user32', use_last_error=True)
g32 = ctypes.WinDLL('gdi32', use_last_error=True)
k32 = ctypes.WinDLL('kernel32', use_last_error=True)
gdip = ctypes.WinDLL('gdiplus')
shell32 = ctypes.WinDLL('shell32')
shcore = ctypes.WinDLL('shcore')
dwmapi = ctypes.WinDLL('dwmapi')
LRESULT = ctypes.c_ssize_t
WPARAM_ = ctypes.c_size_t
LPARAM_ = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, WPARAM_, LPARAM_)
ENUMPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, LPARAM_)
MONPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HANDLE, W.HDC, ctypes.POINTER(W.RECT), LPARAM_)
PARGB = 0xE200B                  # PixelFormat32bppPARGB
ARGB = 0x26200A                  # PixelFormat32bppARGB
F = ctypes.c_float


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [('cbSize', W.UINT), ('style', W.UINT), ('lpfnWndProc', WNDPROC), ('cbClsExtra', ctypes.c_int), ('cbWndExtra', ctypes.c_int),
                ('hInstance', W.HINSTANCE), ('hIcon', W.HANDLE), ('hCursor', W.HANDLE), ('hbrBackground', W.HANDLE), ('lpszMenuName', W.LPCWSTR),
                ('lpszClassName', W.LPCWSTR), ('hIconSm', W.HANDLE)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', W.DWORD), ('biWidth', W.LONG), ('biHeight', W.LONG), ('biPlanes', W.WORD), ('biBitCount', W.WORD), ('biCompression', W.DWORD),
                ('biSizeImage', W.DWORD), ('biXPelsPerMeter', W.LONG), ('biYPelsPerMeter', W.LONG), ('biClrUsed', W.DWORD), ('biClrImportant', W.DWORD)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [('BlendOp', ctypes.c_ubyte), ('BlendFlags', ctypes.c_ubyte), ('SourceConstantAlpha', ctypes.c_ubyte), ('AlphaFormat', ctypes.c_ubyte)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [('cbSize', W.DWORD), ('rcMonitor', W.RECT), ('rcWork', W.RECT), ('dwFlags', W.DWORD), ('szDevice', W.WCHAR * 32)]


class GdiplusStartupInput(ctypes.Structure):
    _fields_ = [('GdiplusVersion', ctypes.c_uint32), ('DebugEventCallback', ctypes.c_void_p), ('SuppressBackgroundThread', W.BOOL), ('SuppressExternalCodecs', W.BOOL)]


class PointF(ctypes.Structure):
    _fields_ = [('X', F), ('Y', F)]


class RectF(ctypes.Structure):
    _fields_ = [('X', F), ('Y', F), ('Width', F), ('Height', F)]


class GpRect(ctypes.Structure):
    _fields_ = [('X', ctypes.c_int), ('Y', ctypes.c_int), ('Width', ctypes.c_int), ('Height', ctypes.c_int)]


class BitmapData(ctypes.Structure):
    _fields_ = [('Width', W.UINT), ('Height', W.UINT), ('Stride', ctypes.c_int), ('PixelFormat', ctypes.c_int), ('Scan0', ctypes.c_void_p),
                ('Reserved', ctypes.c_size_t)]


u32.DefWindowProcW.restype = LRESULT
u32.DefWindowProcW.argtypes = [W.HWND, W.UINT, WPARAM_, LPARAM_]
u32.CreateWindowExW.restype = W.HWND
u32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
u32.FindWindowW.restype = W.HWND
u32.FindWindowW.argtypes = [W.LPCWSTR, W.LPCWSTR]
u32.FindWindowExW.restype = W.HWND
u32.FindWindowExW.argtypes = [W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR]
u32.GetWindowRect.argtypes = [W.HWND, ctypes.POINTER(W.RECT)]
u32.IsWindowVisible.argtypes = [W.HWND]
u32.ShowWindow.argtypes = [W.HWND, ctypes.c_int]
u32.SetTimer.argtypes = [W.HWND, ctypes.c_size_t, W.UINT, ctypes.c_void_p]
u32.SetTimer.restype = ctypes.c_size_t
u32.MonitorFromWindow.argtypes = [W.HWND, W.DWORD]
u32.MonitorFromWindow.restype = W.HANDLE
u32.GetForegroundWindow.restype = W.HWND
u32.MonitorFromPoint.argtypes = [W.POINT, W.DWORD]
u32.MonitorFromPoint.restype = W.HANDLE
u32.GetMonitorInfoW.argtypes = [W.HANDLE, ctypes.POINTER(MONITORINFO)]
u32.EnumDisplayMonitors.argtypes = [W.HDC, ctypes.POINTER(W.RECT), MONPROC, LPARAM_]
shcore.GetDpiForMonitor.argtypes = [W.HANDLE, ctypes.c_int, ctypes.POINTER(W.UINT), ctypes.POINTER(W.UINT)]
u32.SetCapture.argtypes = [W.HWND]
u32.SetCapture.restype = W.HWND
u32.GetCapture.restype = W.HWND
u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
u32.GetAsyncKeyState.restype = ctypes.c_short
if hasattr(u32, 'GetSystemMetricsForDpi'):
    u32.GetSystemMetricsForDpi.argtypes = [ctypes.c_int, W.UINT]
u32.GetSystemMetrics.argtypes = [ctypes.c_int]
u32.EnumWindows.argtypes = [ENUMPROC, LPARAM_]
u32.LoadCursorW.restype = W.HANDLE
u32.LoadCursorW.argtypes = [W.HINSTANCE, ctypes.c_void_p]
u32.SetCursor.restype = W.HANDLE
u32.SetCursor.argtypes = [W.HANDLE]
u32.UpdateLayeredWindow.argtypes = [W.HWND, W.HDC, ctypes.POINTER(W.POINT), ctypes.POINTER(W.SIZE), W.HDC, ctypes.POINTER(W.POINT), W.COLORREF, ctypes.POINTER(BLENDFUNCTION), W.DWORD]
u32.GetClassNameW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
u32.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
u32.SetWindowTextW.argtypes = [W.HWND, W.LPCWSTR]
u32.CreatePopupMenu.restype = W.HMENU
u32.AppendMenuW.argtypes = [W.HMENU, W.UINT, ctypes.c_size_t, W.LPCWSTR]
u32.TrackPopupMenu.argtypes = [W.HMENU, W.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, ctypes.c_void_p]
u32.TrackPopupMenu.restype = ctypes.c_int
u32.DestroyMenu.argtypes = [W.HMENU]
u32.SetForegroundWindow.argtypes = [W.HWND]
u32.GetCursorPos.argtypes = [ctypes.POINTER(W.POINT)]
u32.PostMessageW.argtypes = [W.HWND, W.UINT, WPARAM_, LPARAM_]
u32.DestroyWindow.argtypes = [W.HWND]
u32.GetMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT]
u32.TranslateMessage.argtypes = [ctypes.POINTER(W.MSG)]
u32.DispatchMessageW.argtypes = [ctypes.POINTER(W.MSG)]
u32.DispatchMessageW.restype = LRESULT
g32.CreateCompatibleDC.restype = W.HDC
g32.CreateCompatibleDC.argtypes = [W.HDC]
g32.CreateDIBSection.restype = W.HBITMAP
g32.CreateDIBSection.argtypes = [W.HDC, ctypes.c_void_p, W.UINT, ctypes.POINTER(ctypes.c_void_p), W.HANDLE, W.DWORD]
g32.SelectObject.restype = W.HGDIOBJ
g32.SelectObject.argtypes = [W.HDC, W.HGDIOBJ]
g32.DeleteObject.argtypes = [W.HGDIOBJ]
g32.DeleteDC.argtypes = [W.HDC]
g32.GetStockObject.restype = W.HGDIOBJ
g32.GetStockObject.argtypes = [ctypes.c_int]
u32.SetWindowPos.argtypes = [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT]
u32.SetWindowCompositionAttribute.argtypes = [W.HWND, ctypes.c_void_p]
dwmapi.DwmSetWindowAttribute.argtypes = [W.HWND, W.DWORD, ctypes.c_void_p, W.DWORD]
k32.CreateMutexW.restype = W.HANDLE
k32.CreateMutexW.argtypes = [ctypes.c_void_p, W.BOOL, W.LPCWSTR]
k32.GetModuleHandleW.restype = W.HMODULE
k32.GetModuleHandleW.argtypes = [W.LPCWSTR]
k32.GetCurrentProcess.restype = W.HANDLE
k32.GetProcessTimes.argtypes = [W.HANDLE] + [ctypes.POINTER(ctypes.c_ulonglong)] * 4
shell32.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
VP = ctypes.c_void_p
for _n, _a in {
    'GdiplusStartup': [ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(GdiplusStartupInput), VP],
    'GdipCreateBitmapFromFile': [W.LPCWSTR, ctypes.POINTER(VP)],
    'GdipCreateBitmapFromScan0': [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, VP, ctypes.POINTER(VP)],
    'GdipGetImageGraphicsContext': [VP, ctypes.POINTER(VP)],
    'GdipGetImageWidth': [VP, ctypes.POINTER(W.UINT)],
    'GdipGetImageHeight': [VP, ctypes.POINTER(W.UINT)],
    'GdipBitmapLockBits': [VP, ctypes.POINTER(GpRect), W.UINT, ctypes.c_int, ctypes.POINTER(BitmapData)],
    'GdipBitmapUnlockBits': [VP, ctypes.POINTER(BitmapData)],
    'GdipDisposeImage': [VP],
    'GdipDeleteGraphics': [VP],
    'GdipSetInterpolationMode': [VP, ctypes.c_int],
    'GdipSetPixelOffsetMode': [VP, ctypes.c_int],
    'GdipSetSmoothingMode': [VP, ctypes.c_int],
    'GdipSetTextRenderingHint': [VP, ctypes.c_int],
    'GdipGraphicsClear': [VP, ctypes.c_uint32],
    'GdipDrawImageRectRectI': [VP, VP] + [ctypes.c_int] * 8 + [ctypes.c_int, VP, VP, VP],
    'GdipDrawImageRectI': [VP, VP, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int],
    'GdipCreateImageAttributes': [ctypes.POINTER(VP)],
    'GdipSetImageAttributesColorMatrix': [VP, ctypes.c_int, W.BOOL, VP, VP, ctypes.c_int],
    'GdipSetImageAttributesWrapMode': [VP, ctypes.c_int, ctypes.c_uint32, W.BOOL],
    'GdipDisposeImageAttributes': [VP],
    'GdipCreateFontFamilyFromName': [W.LPCWSTR, VP, ctypes.POINTER(VP)],
    'GdipDeleteFontFamily': [VP],
    'GdipGetEmHeight': [VP, ctypes.c_int, ctypes.POINTER(ctypes.c_uint16)],
    'GdipGetCellAscent': [VP, ctypes.c_int, ctypes.POINTER(ctypes.c_uint16)],
    'GdipCreateFont': [VP, F, ctypes.c_int, ctypes.c_int, ctypes.POINTER(VP)],
    'GdipDeleteFont': [VP],
    'GdipCreateSolidFill': [ctypes.c_uint32, ctypes.POINTER(VP)],
    'GdipCreateLineBrush': [ctypes.POINTER(PointF), ctypes.POINTER(PointF), ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int, ctypes.POINTER(VP)],
    'GdipSetSolidFillColor': [VP, ctypes.c_uint32],
    'GdipDeleteBrush': [VP],
    'GdipCreatePen1': [ctypes.c_uint32, F, ctypes.c_int, ctypes.POINTER(VP)],
    'GdipDeletePen': [VP],
    'GdipSetPenColor': [VP, ctypes.c_uint32],
    'GdipSetPenWidth': [VP, F],
    'GdipSetPenStartCap': [VP, ctypes.c_int],
    'GdipSetPenEndCap': [VP, ctypes.c_int],
    'GdipSetPenLineJoin': [VP, ctypes.c_int],
    'GdipStringFormatGetGenericTypographic': [ctypes.POINTER(VP)],
    'GdipCloneStringFormat': [VP, ctypes.POINTER(VP)],
    'GdipSetStringFormatFlags': [VP, ctypes.c_int],
    'GdipSetStringFormatTrimming': [VP, ctypes.c_int],
    'GdipSetStringFormatLineAlign': [VP, ctypes.c_int],
    'GdipSetStringFormatAlign': [VP, ctypes.c_int],
    'GdipDrawString': [VP, W.LPCWSTR, ctypes.c_int, VP, ctypes.POINTER(RectF), VP, VP],
    'GdipMeasureString': [VP, W.LPCWSTR, ctypes.c_int, VP, ctypes.POINTER(RectF), VP, ctypes.POINTER(RectF), ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)],
    'GdipCreatePath': [ctypes.c_int, ctypes.POINTER(VP)],
    'GdipResetPath': [VP],
    'GdipAddPathArc': [VP] + [F] * 6,
    'GdipClosePathFigure': [VP],
    'GdipFillPath': [VP, VP, VP],
    'GdipDrawPath': [VP, VP, VP],
    'GdipDeletePath': [VP],
    'GdipFillRectangle': [VP, VP] + [F] * 4,
    'GdipFillEllipse': [VP, VP] + [F] * 4,
    'GdipDrawEllipse': [VP, VP] + [F] * 4,
    'GdipDrawArc': [VP, VP] + [F] * 6,
    'GdipDrawLine': [VP, VP] + [F] * 4,
    'GdipFillPolygon': [VP, VP, ctypes.POINTER(PointF), ctypes.c_int, ctypes.c_int],
    'GdipDrawLines': [VP, VP, ctypes.POINTER(PointF), ctypes.c_int],
    'GdipSaveImageToFile': [VP, W.LPCWSTR, VP, VP],
    'GdipSetClipPath': [VP, VP, ctypes.c_int],
    'GdipSetClipRect': [VP] + [F] * 4 + [ctypes.c_int],
    'GdipResetClip': [VP],
}.items():
    getattr(gdip, _n).argtypes = _a


def rect_of(h):
    r = W.RECT()
    return (r.left, r.top, r.right, r.bottom) if u32.GetWindowRect(h, ctypes.byref(r)) else None


def monitor_info(mon):
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    if mon and u32.GetMonitorInfoW(mon, ctypes.byref(info)):
        r = info.rcWork
        dx, dy = W.UINT(), W.UINT()
        ok = shcore.GetDpiForMonitor(mon, 0, ctypes.byref(dx), ctypes.byref(dy)) == 0
        screen = info.rcMonitor
        return {'work': (r.left, r.top, r.right, r.bottom), 'screen': (screen.left, screen.top, screen.right, screen.bottom),
                'monitor': info.szDevice, 'scale': dx.value / 96 if ok and dx.value else 1.0}


def fullscreen_on_slot(state, slot):
    if state == 4:                      # 演示模式在所有屏幕静默
        return True
    if state not in (2, 3) or not slot or not slot.get('screen'):
        return False
    rect = rect_of(u32.GetForegroundWindow())
    if not rect:
        return False
    left, top, right, bottom = slot['screen']
    return rect[0] <= left + 1 and rect[1] <= top + 1 and rect[2] >= right - 1 and rect[3] >= bottom - 1


def saved_monitor(tray, name):
    primary = monitor_info(u32.MonitorFromWindow(tray, 1))
    if not name or (primary and primary['monitor'] == name):
        return primary
    found = []

    def visit(handle, *_):
        item = monitor_info(handle)
        if item and item['monitor'] == name:
            found.append(item)
            return False
        return True
    u32.EnumDisplayMonitors(None, None, MONPROC(visit), 0)
    return found[0] if found else primary


def reg_dword(path, name, default=None):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return default


def clamp_int(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


DEBUG_LOG = os.environ.get('COUNCIL_WIDGET_LOG')   # 排查用：设了这个环境变量（一个文件路径），小窗吞掉的异常都记到那里


def debug_log(where):
    if DEBUG_LOG and not DEMO_FLOW:
        try:
            import traceback
            with open(DEBUG_LOG, 'a', encoding='utf-8') as f:
                f.write(time.strftime('%H:%M:%S') + ' ' + where + '\n' + traceback.format_exc() + '\n')
        except OSError:
            pass


def read_json(path):
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except Exception:
        return {}


def preview_port():
    return int(os.environ.get('COUNCIL_PREVIEW_PORT') or 8878)


def preview_request(path, payload=None):
    conn = HTTPConnection('127.0.0.1', preview_port(), timeout=1.0)
    try:
        headers = {'X-Council': '1'}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        conn.request('GET' if body is None else 'POST', quote(path, safe='/'), body, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise OSError(f'HTTP {response.status}')
        return response.read()
    finally:
        conn.close()


def preview_session():
    """预览身份不含启动代号；用回环监听进程的 PID 和创建时间区分重启。"""
    import socket
    listeners = ctypes.windll.iphlpapi.GetExtendedTcpTable
    size = W.DWORD()
    # AF_INET, TCP_TABLE_OWNER_PID_LISTENER；每行依次为状态、本地/远端地址端口、PID。
    if listeners(None, ctypes.byref(size), False, socket.AF_INET, 3, 0) != 122:
        return None
    for _ in range(4):
        table = ctypes.create_string_buffer(size.value)
        result = listeners(table, ctypes.byref(size), False, socket.AF_INET, 3, 0)
        if result != 122:
            break
    if result:
        return None
    words = (W.DWORD * (len(table) // 4)).from_buffer(table)
    port = socket.htons(preview_port())
    for pos in range(1, 1 + words[0] * 6, 6):
        if words[pos + 1] == 0x0100007F and words[pos + 2] & 0xffff == port:
            pid = words[pos + 5]
            birth = council.pid_birth(pid)
            return (pid, birth) if birth else None
    return None


def check_preview():
    from 设计预览 import preview_identity
    if json.loads(preview_request('/api/preview')) != preview_identity():
        raise ValueError('Unexpected preview instance')


def ensure_preview():
    from 设计预览 import ensure_preview as launch
    launch(preview_port())


def focus_preview_window():
    titles = tuple(TEXT[lang]['app'] + ' · ' + suffix for lang, suffix in
                   (('zh', '新版设计预览'), ('en', 'Design preview'), ('ko', '디자인 미리보기')))
    handles = []

    @ENUMPROC
    def inspect(h, _):
        if u32.IsWindowVisible(h):
            title, cls = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(80)
            u32.GetWindowTextW(h, title, len(title))
            u32.GetClassNameW(h, cls, len(cls))
            if cls.value in ('Chrome_WidgetWin_1', 'MozillaWindowClass') and any(
                    title.value == t or title.value.startswith(t + ' - ') or title.value.startswith(t + ' — ') for t in titles):
                handles.append(h)
        return True

    u32.EnumWindows(inspect, 0)
    return len(handles) == 1 and council.focus_window(handles[0])


def unread_index_rows(raw, day):
    rows = json.loads(raw.split('=', 1)[1].strip().rstrip(';')).get('records') or []
    today_ids = {r['id'] for r in rows if isinstance(r, dict) and isinstance(r.get('id'), str)
                 and str(r.get('started') or '').startswith(day)}
    unread = tuple(dict(r, state='interrupted') if r.get('stale_reason') == 'exited' else r
                 for r in rows if isinstance(r, dict) and r.get('u') and isinstance(r.get('id'), str)
                 and (r.get('state') in RESULT_WORDS or r.get('stale_reason') == 'exited'))
    return unread, today_ids


@lru_cache(maxsize=1)
def local_unread_index(path, signature, day):
    with open(path, encoding='utf-8-sig') as source:
        return unread_index_rows(source.read(), day)


@lru_cache(maxsize=1)
def preview_unread_index(body, day):
    return unread_index_rows(body.decode('utf-8-sig'), day)


def primary_button_down():
    """主键（左键；对调后是物理右键）此刻是否按着。GetAsyncKeyState 读的是物理键。"""
    try:
        value = u32.GetSystemMetrics(23)           # SM_SWAPBUTTON
        swapped = type(value) is int and value != 0
    except (OSError, AttributeError, ValueError):
        swapped = False
    return bool(u32.GetAsyncKeyState(2 if swapped else 1) & 0x8000)


_panel_cache = {}


def file_stamp(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def read_panel_source():
    now = time.monotonic()
    if PREVIEW:
        return _read_panel_source(now)
    # 文件没变就复用上次解析的结果：每秒解析一次 2000 条要 170 毫秒，会卡帧。
    key = (file_stamp(DATA_FILE), file_stamp(os.path.join(os.path.dirname(DATA_FILE), '面板索引.js')), time.strftime('%Y-%m-%d'))
    hit = _panel_cache.get('local')
    if key[0] is not None and hit and hit[0] == key and now < hit[2]:
        data = hit[1]
        if '_index_retry' in data:
            data = dict(data, _index_retry=hit[2] - now)
    else:
        data, _ = _read_panel_source(now, key[1])
        if key[0] is not None and file_stamp(DATA_FILE) == key[0]:   # 读的过程中被改写就不缓存
            # 有任务时仍每秒检查文件变化，索引失败的快照只复用到下次重试。
            _panel_cache['local'] = key, data, now + data.get('_index_retry', math.inf)
    return dict(data, jobs=list(data.get('jobs') or ())), False


def _read_panel_source(now, index_stamp=None):
    if PREVIEW:
        check_preview()
        raw = preview_request('/面板数据.js').decode('utf-8-sig')
    else:
        with open(DATA_FILE, encoding='utf-8-sig') as f:
            raw = f.read()
    data = json.loads(raw.split('=', 1)[1].strip().rstrip(';'))
    if not isinstance(data, dict) or not isinstance(data.get('jobs', []), list):
        raise ValueError('Invalid panel data')
    # 旧发布者的主摘要只有最近 300 条；仅在确有截断时补索引中的未读终态。
    if (type(data.get('records_total')) is int and data['records_total'] > len(data.get('jobs', ()))
            and ('unread_jobs' not in data or type(data.get('today_count')) is not int)):
        day = time.strftime('%Y-%m-%d')
        source = (DATA_FILE, PREVIEW, day)
        # 主摘要更新不提前重试坏索引；索引本身被替换时立即读取。
        key = source, index_stamp
        prior, delay, due = _panel_cache.get('retry', (None, 0, 0))
        if prior != key or now >= due:
            try:
                if PREVIEW:
                    rows, today_ids = preview_unread_index(preview_request('/面板索引.js'), day)
                else:
                    path = os.path.join(os.path.dirname(DATA_FILE), '面板索引.js')
                    st = os.stat(path)
                    rows, today_ids = local_unread_index(path, (st.st_ino, st.st_mtime_ns, st.st_size), day)
                _panel_cache['index'] = source, rows, today_ids
                _panel_cache.pop('retry', None)
                delay = 0
            except (OSError, HTTPException, ValueError, AttributeError, IndexError):
                debug_log('读取旧版未读索引')
                delay = min(30.0, delay * 2) if prior == key else POLL_RETRY
                due = now + delay
                _panel_cache['retry'] = key, delay, due
        if delay:
            data['_index_retry'] = due - now
            last = _panel_cache.get('index')
            if not last or last[0] != source:
                return data, PREVIEW
            _, rows, today_ids = last
        # 失败时沿用上次完整的索引，仍以本次主摘要为准，不把缺行的结果缓存成完整快照。
        shown = {j['id'] for j in data.get('jobs', ()) if isinstance(j, dict) and isinstance(j.get('id'), str)}
        if 'unread_jobs' not in data:
            data['unread_jobs'] = [r for r in rows if r['id'] not in shown]
        if type(data.get('today_count')) is not int:
            recent_today = {j['id'] for j in data.get('jobs', ()) if isinstance(j, dict) and j.get('id') in shown
                            and str(j.get('started') or '').startswith(day)}
            data['today_count'] = len(today_ids - shown) + len(recent_today)
    return data, PREVIEW


def thread_target(job):
    """Muse 等访客的话题：guests 里的 job 是 topic-<话题键>，不是记录编号，要用 #thread= 打开。"""
    key = job[6:] if isinstance(job, str) and job.startswith('topic-') else ''
    return '#thread=' + quote(key, safe='') if record_id_ok(key) else None


def record_id_ok(jid):
    return (isinstance(jid, str) and bool(jid) and os.path.basename(jid) == jid
            and not jid.endswith(('.', ' ')) and ':' not in jid and '\0' not in jid)


def record_json(jid, name):
    """只在指定记录内读一个已知文件。目录连接点与文件链接都按最终路径核对。"""
    if not record_id_ok(jid):
        return {}
    try:
        root = os.path.realpath(REC_DIR)
        folder = os.path.realpath(os.path.join(root, jid))
        if folder == root or os.path.commonpath((root, folder)) != root:
            return {}
        target = os.path.realpath(os.path.join(folder, name))
        if os.path.commonpath((folder, target)) != folder:
            return {}
        value = read_json(target)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def poll_interval(info):
    if info.get('running') or (info.get('ag_start') and info['S']['antigravity'] == 'wait'):
        return 2.0       # 每次要核对每一场的几个文件，同时跑八场时一次二三十毫秒
    if info.get('guests'):
        return 2.0       # 访客在干活：交出和收回都要尽快反映，但没有会商任务那么急
    now = time.time()
    for job in info.get('recent', ()):
        value = job.get('finished') or job.get('updated')
        end = live_time(value) or parse_time(value)
        if end and 0 <= now - end <= 30:
            return 1.0
    return min(8.0, info.get('_index_retry', 8.0))   # 索引退避不拖慢主摘要的正常轮询


def read_live(info, now, topics=None, elapsed=None):
    recent = {j['id'] for j in info.get('running', [])}
    for jid, job in info.get('outcomes', {}).items():
        value = job.get('finished') or job.get('updated')
        end = live_time(value) or parse_time(value)
        if end and -5 <= now - end <= 20:
            recent.add(jid)
    if PREVIEW:
        # 服务负责数据隔离。旧版服务没有候选查询参数，先在小窗限制轮询与使用范围。
        found = json.loads(preview_request('/api/live'))['jobs']
        if not isinstance(found, dict):
            raise ValueError('Invalid live snapshot')
        return {jid: row for jid, row in found.items() if isinstance(row, dict) and
                (jid in recent or jid.startswith('topic-') and -5 <= now - live_time(row.get('t')) <= 20
                 or any(isinstance(f, dict) and f.get('k') == 'fetched' and -5 <= now - live_time(f.get('t')) <= 20
                        for f in row.get('flow') or []))}
    # 低频发现只看话题目录元数据。Windows 枚举结果可能仍带旧时间，需向目录本身取值。
    if topics is None:
        topics = {}
    elapsed = now if elapsed is None else elapsed
    if elapsed - topics.get('scan', -math.inf) >= 8:
        candidates = {}
        try:
            with os.scandir(REC_DIR) as entries:
                for entry in entries:
                    if entry.name.startswith('topic-'):
                        try:
                            stamp = os.stat(entry.path, follow_symlinks=False).st_mtime
                        except OSError:
                            continue
                        if -5 <= now - stamp <= 20:
                            candidates[entry.name] = stamp
        except FileNotFoundError:
            pass
        topics.update(scan=elapsed, candidates=candidates)
    recent.update(jid for jid, stamp in topics['candidates'].items() if -5 <= now - stamp <= 20)
    jobs = {}
    for jid in recent:
        live = record_json(jid, 'live.json')
        if (live.get('id') == jid and live.get('v') == 1 and isinstance(live.get('seats'), dict)
                and isinstance(live.get('flow'), list) and isinstance(live.get('act'), dict)):
            jobs[jid] = live
    return jobs


def write_atomic(path, text):
    """先写临时文件再替换（和 council.write_atomic 同样的做法）；文件一直被占着就返回 False。"""
    tmp = f'{path}.{os.getpid()}.{threading.get_ident()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
    for _ in range(10):
        try:
            os.replace(tmp, path)
            return True
        except PermissionError:
            time.sleep(0.1)
    try:
        os.remove(tmp)
    except OSError:
        pass
    return False


def prefs_mtime(path):
    try:
        return os.stat(path).st_mtime_ns if path else 0
    except OSError:
        return 0


def load_prefs(strict=False):
    """显示方式、位置（任务栏 / 左 / 右 / 上 / 下、哪块屏幕、沿着边的位置）、大小、自动隐藏，以及 v4.1 的界面语言、
    配色方案、成员颜色覆盖。在面板的"设置"里改；试用版的语言、配色也可以另存在 workspace 的位置文件里（只读正式版的设置）。"""
    read = (lambda path: council.rjson_strict(path, '小窗设置')) if strict else read_json
    cfg = read(CFG_FILE)
    p = cfg.get('panel') if isinstance(cfg, dict) else None
    if not isinstance(p, dict):
        p = {}
    if PREVIEW:                  # 试用版：一直显示，默认贴右边，位置另存
        p = dict(p, taskbar='always', widget_position=p.get('widget_position') if p.get('widget_position') in EDGES else 'right')
        own = read(PLACE_FILE)
        p.update({k: v for k, v in (own.items() if isinstance(own, dict) else ()) if k in ('widget_position', 'widget_monitor', 'widget_y', 'widget_autohide',
                                                                                             'taskbar_size', 'taskbar_gap', 'lang', 'palette', 'colors', 'agents')})
    m = p.get('taskbar', 'auto')
    position = p.get('widget_position')
    y = p.get('widget_y', 0.5)
    monitor = p.get('widget_monitor')
    colors = p.get('colors') if isinstance(p.get('colors'), dict) else {}
    return {'mode': m if m in ('auto', 'always', 'off') else 'auto',
            'position': position if position in EDGES + ('taskbar',) else 'taskbar',
            'monitor': monitor if isinstance(monitor, str) else '',
            'y': max(0.0, min(1.0, y)) if type(y) in (int, float) and math.isfinite(y) else 0.5,
            'size': clamp_int(p.get('taskbar_size'), 60, 140, 100),
            'gap': clamp_int(p.get('taskbar_gap'), 60, 160, 100),
            'autohide': p.get('widget_autohide') is True,
            'lang': p.get('lang') if p.get('lang') in LANGS else 'zh',
            'palette': p.get('palette') if isinstance(p.get('palette'), str) and p['palette'] in PALETTES else 'clay',
            'colors': {k: v.lower() for k, v in colors.items() if isinstance(k, str) and isinstance(v, str) and _HEX_RE.fullmatch(v)},
            'agents': p.get('agents') if isinstance(p.get('agents'), list) else None}


def load_mode():
    return load_prefs()['mode']


@contextmanager
def cfg_lock():
    shared_lock = getattr(council, 'cfg_lock', None)
    if shared_lock:
        with shared_lock():
            yield
        return
    import msvcrt
    with open(os.path.realpath(CFG_FILE) + '.lock', 'a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def save_prefs(patch):
    """把小窗自己的设置（位置、自动隐藏）写回去：试用版写 workspace 里的位置文件，正式版写 config.json 的 panel。"""
    if DEMO_FLOW:
        return
    if PREVIEW:
        cur = read_json(PLACE_FILE)
        cur = dict(cur if isinstance(cur, dict) else {}, **patch)
        os.makedirs(os.path.dirname(PLACE_FILE), exist_ok=True)
        if not write_atomic(PLACE_FILE, json.dumps(cur, ensure_ascii=False)):
            raise OSError('试用版位置文件被占用')
        return
    with cfg_lock():
        raw = council.rjson_strict(CFG_FILE, '小窗设置')
        panel = raw.setdefault('panel', {})
        if not isinstance(panel, dict):
            raise council.CouncilError('小窗设置格式有误')
        panel.update(patch)
        council.write_cfg(raw)  # 后端共享锁同线程可重入，也保留原有备份和格式。


def save_placement(slot):
    save_prefs(dict(widget_position=slot['edge'], widget_monitor=slot['monitor'], widget_y=round(slot['y'], 6)))


# ---------------------------------------------------------------- 现在谁在干活（和面板的 stageStates 同一个规则）
PRI = {'idle': 0, 'sleep': 0, 'off': 0, 'done': 1, 'error': 1, 'out': 1.5, 'wait': 2, 'fail': 2.2, 'sent': 2.5, 'review': 3, 'verify': 3,
       'think': 4, 'mod': 4, 'run': 5}
# 会商结束的几种结果，出错排在最前（文字见 result.* 词条）。unknown 是小窗自己的「待核实」，其余四种和 council.ENDED 一样
ENDED = ('done', 'error', 'interrupted', 'stopped')   # 不会再变的状态；测试保证它和 council.ENDED 一致（这里不导入 council，它很占内存）
RESULT_WORDS = ('error', 'interrupted', 'stopped', 'unknown', 'done')
ALERTS = ('error', 'interrupted')    # 要立刻提醒的结果；stopped 是用户自己按的停止，不提醒
STATES = ('idle', 'sleep', 'off', 'wait', 'review', 'think', 'mod', 'run', 'done', 'error', 'sent', 'fail', 'verify', 'out')
WORKING = ('run', 'think', 'mod', 'review')


def state_word(st):
    if st == 'unavailable':
        return tr('data.failed')
    if st in ('unknown', 'interrupted', 'stopped'):
        return result_word(st)
    return tr('state.' + st) if st in STATES else str(st)


def result_word(st):
    return tr('result.' + st) if st in RESULT_WORDS else str(st)


def eng_of(s, extra=()):
    """从"谁发起的"那串文字（应用名、来源）认出是哪位成员；extra：面板数据里另外接入的成员 id。"""
    s = str(s or '').lower()
    if not s:
        return None
    for mid, words in MATCH:
        if any((w in s) if len(w) > 4 else re.search(r'(?<![a-z0-9])' + re.escape(w) + r'(?![a-z0-9])', s) for w in words):
            return mid
    return next((e for e in extra if e and e in s), None)


def current_job(j):
    if j.get('state') in RESULT_WORDS:
        return j
    if PREVIEW:
        merged = j
    else:
        if not record_id_ok(j.get('id')):
            return dict(j, state='unknown', stale_reason='unreadable')
        st = council.job_status_readonly(os.path.join(REC_DIR, j['id']), kind=j.get('kind') or '', started=j.get('started'))
        merged = council.merge_job_status(j, st)
        if 'flow' in st:
            merged['flow'] = st['flow']
        # 早期核验进度只记 done/total，没有三类核验小计。
        counts = as_dict(st.get('verify_counts'))
        if 'verify_counts' not in merged and all(type(counts.get(k)) is int for k in ('done', 'total')):
            merged['verify_counts'] = counts
    if merged.get('state') in ('queued', 'running') and (merged.get('stale_reason') or merged.get('stale')):
        merged = dict(merged, state='interrupted' if merged.get('stale_reason') == 'exited' else 'unknown')
        merged.pop('now', None)
        return merged
    if merged.get('state') in ('queued', 'running') and not PREVIEW:
        merged = attach_now(merged, st, j['id'])
    return merged


def ask_parties(job):
    for f in job.get('flow') or ():
        if f['k'] == 'ask':
            return job.get('asker') or f['from'], f['to']
    return job.get('asker') or council.job_asker(job), next(iter(job.get('engines') or []), None)


def awaiting_statements(job):
    """最近一批派活中尚未交稿的成员；同一成员的两个席位分别计数。"""
    pending = {}
    submitted = False
    for f in job.get('flow') or ():
        if f['k'] == 'assign':
            if submitted:
                pending.clear()
                submitted = False
            member = f['to']
            pending[member] = pending.get(member, 0) + 1
        elif f['k'] == 'statement' and f['from'] in pending:
            submitted = True
            pending[f['from']] = max(0, pending[f['from']] - 1)
    return [e for e, count in pending.items() if count] if pending else job.get('engines') or []


def stage(d, say=None, agents=None, now=None, extra=None):
    """返回每位成员的状态、进行中的会商、按任务编号索引的其余结果；say 里写上每位此刻在做什么（和面板同样的说法，按当前语言）。
    agents：要显示的成员 id（默认按面板数据里的 agents，没有就是三位）。"""
    agents = tuple(agents) if agents else tuple(m['id'] for m in roster(d.get('agents')))
    now = time.time() if now is None else now
    jobs = []
    extras = d.get('unread_jobs')
    # 300 条展示上限之外的未读结果也能打开；同编号优先采用当前主摘要。
    listed = d.get('jobs') or []
    shown = {j['id'] for j in listed if isinstance(j, dict) and isinstance(j.get('id'), str)}
    extra_jobs = [dict(j, state='interrupted') if j.get('stale_reason') == 'exited' else j for j in extras
                  if isinstance(j, dict) and isinstance(j.get('id'), str) and j['id'] not in shown
                  and (j.get('state') in RESULT_WORDS or j.get('stale_reason') == 'exited')] if isinstance(extras, list) else []
    for j in [*listed, *extra_jobs]:
        if not isinstance(j, dict):
            continue
        jid = j.get('id')
        if not record_id_ok(jid):
            continue
        if not isinstance(j.get('engines', []), list) or not all(isinstance(e, str) for e in j.get('engines', [])):
            continue
        if not isinstance(j.get('origin') or {}, dict) or not isinstance(j.get('progress') or '', str):
            continue
        if j.get('moderator_engine') is not None and not isinstance(j['moderator_engine'], str):
            continue
        if j.get('state') not in ('queued', 'running', *RESULT_WORDS):
            continue
        try:
            job = current_job(j)
        except (OSError, TypeError, ValueError):
            continue
        if not isinstance(job.get('progress') or '', str) or not isinstance(job.get('moderator_engine') or '', str):
            continue
        if not isinstance(job.get('verify_counts') or {}, dict):
            job = dict(job, verify_counts={})
        if 'flow' in job:
            job = dict(job, flow=list(valid_flows(job['flow'], now)))
        # 摘要还写着进行中，后端的 now 已经说它结束了（中断、停止）或拿不准：按 now 的说法，不再画成在跑
        n = now_of(job)
        if n and job['state'] in ('queued', 'running') and n.get('state') in (*ENDED, 'unknown'):
            job = dict(job, state=n['state'])
        jobs.append(job)
    running = [j for j in jobs if j['state'] in ('queued', 'running')]
    outcomes = {j['id']: j for j in jobs if j['state'] not in ('queued', 'running')}
    return active_states(running, agents, {} if say is None else say, extra, now), running, outcomes


QUIET_AFTER = 90.0     # 秒：写稿的席位这么久没有任何活动就放慢、写出多久没动静（和 状态.js 的 QUIET 一致）
PACE_EARLY = .05       # 刚重置不到 5% 的时间，用量太少，不预测（和 视图/额度.js 一致）


def now_of(job):
    """后端算好的「谁在做什么」（council.job_now）。没有的（旧记录）返回 None：小窗不再自己推断。"""
    n = job.get('now') if isinstance(job, dict) else None
    return n if isinstance(n, dict) and n.get('v') == 1 and isinstance(n.get('seats'), list) else None


def attach_now(job, st, jid):
    """正式版：用磁盘上的 job.json / status / live.json 现算一份 now，挂在摘要里的这一场上。试用版用服务算好的。"""
    if PREVIEW or not record_id_ok(jid):
        return job
    try:
        base = record_json(jid, 'job.json')
        if not base:       # 没有 job.json 的老记录：后端也没法算，按记录自己写的状态画最简单的样子
            return job
        found = council.job_now(base, st, record_json(jid, 'live.json') or None, os.path.join(REC_DIR, jid))
    except Exception:
        debug_log('算 now')
        return job
    return dict(job, now=found) if isinstance(found, dict) else job


def seat_quiet(seat, wall):
    """这一席多少秒没动静（只有在写时才算）；不到 90 秒是 0。"""
    if seat.get('state') != 'write':
        return 0
    stamp = max(live_time(seat.get('seen')), live_time(seat.get('since')))
    return wall - stamp if stamp and wall - stamp > QUIET_AFTER else 0


def span_text(sec):
    """一段时间怎么说：5 分钟、1 小时 15 分（和 状态.js 的 span 一致）。"""
    m = max(1, round(max(0, sec) / 60))
    h, r = divmod(m, 60)
    d = h // 24
    if d >= 2:
        return {'zh': f'{d} 天', 'en': f'{d} days', 'ko': f'{d}일'}[LANG]
    if h:
        return ({'zh': f'{h} 小时 {r} 分', 'en': f'{h} h {r} min', 'ko': f'{h}시간 {r}분'} if r else
                {'zh': f'{h} 小时', 'en': f'{h} h', 'ko': f'{h}시간'})[LANG]
    return {'zh': f'{m} 分钟', 'en': f'{m} min', 'ko': f'{m}분'}[LANG]


def debate_phase(job):
    n = now_of(job)
    if n and n.get('phase') in ('open', 'cross', 'summary', 'verify'):
        number = n.get('round')
        return ({'open': 'round', 'cross': 'round', 'summary': 'summary', 'verify': 'verify'}[n['phase']],
                number if n['phase'] == 'cross' and type(number) is int and number > 0 else None)
    detail = job.get('progress_detail')
    if isinstance(detail, dict) and detail.get('stage') in ('verify', 'summary', 'round', 'partial'):
        number = detail.get('round')
        return detail['stage'], number if type(number) is int and number >= 0 else None
    progress = job.get('progress')
    progress = progress if isinstance(progress, str) else ''
    number = re.search(r'第 (\d+) 轮', progress)
    return ('verify' if '核验' in progress else 'summary' if '主持' in progress else 'round',
            int(number.group(1)) if number else None)


def queue_ahead(job):
    ahead = as_dict(job.get('queue')).get('ahead')
    return ahead if type(ahead) is int and ahead >= 0 else None


def queue_word(job):
    ahead = queue_ahead(job)
    return tr('queue.ahead', n=ahead) if ahead is not None else tr('say.queued')


def is_queue_word(word):
    return word == tr('say.queued') or word.startswith(tr('queue.ahead', n=0).partition(' · ')[0] + ' · ')


def strip_activity(kind):
    return tr('strip.search' if kind == 'search' else 'live.' + kind)


def now_states(r, n, put, extra, wall):
    """后端的 now 怎么画成每位成员：在写 → 动；已交稿、没答上、等候 → 静止。席位按 seat 对应，同一位可以占两席。"""
    seats = [s for s in n['seats'] if isinstance(s, dict) and isinstance(s.get('id'), str)]
    phase, number = n.get('phase'), n.get('round')
    verify = n.get('verify') if isinstance(n.get('verify'), list) and len(n['verify']) == 2 else None
    answer = next((s for s in seats if s.get('role') == 'answer'), None)
    if answer:                                   # 单问：被问的在答，提问的在等
        sst = answer.get('state')
        put(answer['id'], {'write': 'run', 'done': 'sent', 'fail': 'fail'}.get(sst, 'wait'),
            {'write': tr('say.answering'), 'done': state_word('sent'), 'fail': state_word('fail')}.get(sst, tr('say.starting') if sst == 'start' else ''))
        if sst == 'start':
            extra['starting'].add(answer['id'])
        if sst == 'write' and (q := seat_quiet(answer, wall)):
            extra['quiet'][answer['id']] = q
        asker = next((s for s in seats if s.get('role') == 'ask'), None)
        if asker and asker['id'] != answer['id']:
            put(asker['id'], 'wait', tr('say.wait_for', name=name_of(answer['id'])))
        return
    for s in seats:
        e, sst, role = s['id'], s.get('state'), s.get('role')
        if sst == 'write':
            put(e, 'mod' if role == 'mod' else 'think',
                tr('say.summary') if role == 'mod' else tr('say.round', n=number if type(number) is int and number > 0 else 1) if phase == 'cross' else tr('say.solo'))
            if q := seat_quiet(s, wall):
                extra['quiet'][e] = q
        elif sst == 'done':
            put(e, 'sent', state_word('sent'))
        elif sst == 'fail':
            put(e, 'fail', state_word('fail'))
        elif sst == 'start':
            put(e, 'wait', tr('say.starting'))
            extra['starting'].add(e)
        elif phase == 'verify':
            if role == 'mod':
                text = f'{verify[0]}/{verify[1]}' if verify and all(type(v) is int and v >= 0 for v in verify) else ''
                put(e, 'verify', ' '.join(filter(None, (tr('say.review'), text))))
                if text:
                    extra['verify'][e] = text
            else:
                put(e, 'wait', tr('say.wait_check'))
        else:
            put(e, 'wait', tr('say.wait_mod') if phase == 'summary' else tr('say.stand_by'))


def active_states(running, agents, say, extra=None, wall=None):
    S, queued = dict.fromkeys(agents, 'idle'), set()
    extra = {'starting': set(), 'quiet': {}, 'verify': {}} if extra is None else extra
    wall = time.time() if wall is None else wall
    def put(e, st, word):
        if e in S and PRI[st] >= PRI[S[e]]:
            S[e] = st
            say[e] = word
    # 同席可同时等几场。先保留正在工作的状态，在等候任务中显示离开跑最近的一场。
    def order(job):
        ahead = queue_ahead(job)
        return job['state'] == 'queued', -ahead if ahead is not None else float('-inf')
    for r in sorted(running, key=order):
        if r['state'] == 'queued':
            asker, target = ask_parties(r)
            e = target if asker == 'user' else asker
            if e in S and S[e] != 'wait' or e in queued:   # 已经在等一场正在进行的：先说那一场，排队的在卡片里数
                queued.add(e)
                put(e, 'wait', queue_word(r))
            continue
        if (n := now_of(r)) and n.get('state') != 'queued':
            now_states(r, n, put, extra, wall)
            continue
        if r.get('kind') == 'ask':
            s, t = ask_parties(r)
            put(t, 'run', tr('say.answering'))
            if s and s != t:
                put(s, 'wait', tr('say.wait_for', name=name_of(t) if t else tr('say.other')))
        else:
            parts, mod = r.get('engines') or [], r.get('moderator_engine')
            phase, number = debate_phase(r)
            if phase == 'verify':
                continue
            if phase == 'summary':
                put(mod, 'mod', tr('say.summary'))
                for e in parts:
                    if e != mod:
                        put(e, 'wait', tr('say.wait_mod'))
            else:
                word = tr('say.round', n=number) if number else tr('say.solo')
                for e in awaiting_statements(r):
                    put(e, 'think', word)
                if mod not in parts:
                    put(mod, 'wait', tr('say.stand_by'))
    return S


def timeline_sources(info, now):
    """摘要与实时快照共用事件编号；晚签收按事件发生时刻入场。"""
    jobs = {jid: live for jid, live in (info.get('live') or {}).items() if isinstance(live, dict)}
    if info.get('data_error'):
        return jobs
    for job in (*info.get('running', ()), *info.get('outcomes', {}).values()):
        history = list(valid_flows(job.get('flow'), now))
        jid = job['id']
        if not history or (jid not in jobs and job.get('state') not in ('queued', 'running')
                           and not any(now - f['t'] <= 20 for f in history)):
            continue
        live = jobs.get(jid, {})
        events = {f['id']: f for f in history}
        events.update((f['id'], f) for f in valid_flows(live.get('flow'), now))
        jobs[jid] = dict(live, flow=sorted(events.values(), key=lambda f: f['t']))
    return jobs


def merge_live_roles(info, now):
    """读完两种数据后再发布席位和卡片，让它们与同一帧的传递一致。"""
    live = info['live'] = timeline_sources(info, now)
    def with_flow(job):
        snapshot = live.get(job['id'])
        if snapshot:
            job = dict(job, flow=list(valid_flows(snapshot.get('flow'), now)))
            if now_of(snapshot):      # 预览服务每次现算一份，比面板数据里的那份新
                job['now'] = snapshot['now']
        return job
    running = [with_flow(j) for j in info['running']]
    outcomes = {jid: with_flow(j) for jid, j in info['outcomes'].items()}
    info.update(running=running, outcomes=outcomes, recent=[outcomes[j['id']] for j in info.get('recent', ())])
    if running:
        say, extra = {}, {'starting': set(), 'quiet': {}, 'verify': {}}
        states = active_states(running, info.get('agents', ENGINES), say, extra, now)
        info.update(quiet=extra['quiet'], verify=extra['verify'])
        if info.get('ag_start'):
            states['antigravity'], say['antigravity'] = info['S']['antigravity'], info['ag_start']
        elif info.get('S', {}).get('antigravity') == 'off' and states.get('antigravity') == 'idle':
            states['antigravity'] = 'off'
        for gid, g in (info.get('guests') or {}).items():      # 访客的状态不来自会商任务，重算时带过去
            states[gid], say[gid] = guest_state(g), g['topic']
        info.update(S=states, say=say)


@lru_cache(maxsize=512)
def _local_time_parts(text):
    # 轮询反复检查相同的终态时间。只缓存拆分结果，时区换算仍按系统当前设置。
    return time.strptime(text, '%Y-%m-%d %H:%M:%S')


def parse_time(s):
    try:
        return time.mktime(_local_time_parts(str(s)))
    except Exception:
        return None


def iso_ts(s):
    try:
        return datetime.fromisoformat(str(s).replace('Z', '+00:00')).timestamp()
    except Exception:
        return None


def clock_text(sec):
    sec = max(0, int(sec))
    return f'{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}' if sec >= 3600 else f'{sec // 60}:{sec % 60:02d}'


def quota_left(d, now=None, windows=None):
    wins = quota_windows(d, now) if windows is None else windows
    if 'quota_view' in d:
        return {e: main['left'] if (main := primary_window(e, rows)) else None for e, rows in wins.items()}
    out = {}
    for e, rows in wins.items():
        used = [w['used'] for w in rows if w['used'] is not None]
        out[e] = 100 - max(used) if used else None
    ag = as_dict(d.get('antigravity'))
    if ag.get('running') is False and not ag.get('starting'):
        out['antigravity'] = 'off'
    return out


def as_dict(value):
    return value if isinstance(value, dict) else {}


def finite_number(v):
    return type(v) is int or type(v) is float and math.isfinite(v)


def _pct(v):
    return max(0, min(100, round(v))) if finite_number(v) else None


def _win(short, name, used, reset):
    return {'short': short, 'name': name, 'used': used, 'reset': reset}


def primary_window(engine, rows):
    current = [r for r in rows if not r['historical']] or rows
    if engine == 'antigravity':
        model = next((r for r in current if r['k'] == 'model'), None)
        if model:
            return model
    return max(current, key=lambda r: r['used'], default=None)


def published_windows(view, now):
    windows = {}
    labels = {'five_hour': '5h', 'weekly': 'week', 'model': 'model'}
    for engine, samples in as_dict(view).items():
        rows = windows[engine] = []
        for sample in samples if isinstance(samples, list) else ():
            w = as_dict(sample)
            kind, used = w.get('k'), w.get('used')
            if (not isinstance(kind, str) or kind not in labels or type(used) is not int or not 0 <= used <= 100
                    or not all(finite_number(w.get(k)) for k in ('at', 'stale_at', 'gone_at'))
                    or not w['at'] <= now < w['gone_at']):
                continue
            key = 'win.' + labels[kind]
            name = w.get('name') if isinstance(w.get('name'), str) else ''
            historical = now >= w['stale_at']
            try:
                stamp = time.strftime('%Y-%m-%d %H:%M', time.localtime(w['at'])) if historical else None
            except (ValueError, OverflowError, OSError):
                continue
            row = _win(name or tr(key + '.short'), name or tr(key), used, w.get('reset') if finite_number(w.get('reset')) else None)
            rows.append(dict(row, k=kind, left=100-used, at=stamp, historical=historical, ts=w['at'],
                         len=w['len'] if finite_number(w.get('len')) and w['len'] > 0 else None))
    return windows


def quota_windows(d, now=None):
    """每家的额度窗口（已用百分比）；Gemini 的圆环使用与面板相同的主窗口。"""
    now = time.time() if now is None else now
    if 'quota_view' in d:
        return published_windows(d['quota_view'], now)
    cq = as_dict(d.get('codex_quota'))

    def codex(w):
        if not isinstance(w, dict):
            return None, None
        r = w.get('resets_at') if isinstance(w.get('resets_at'), (int, float)) else None
        live = isinstance(w.get('used'), (int, float)) and not w.get('reset_passed') and not (r and r <= now)
        return (_pct(w['used']) if live else None), r
    h5, wk = (tr('win.5h.short'), tr('win.5h')), (tr('win.week.short'), tr('win.week'))
    out = {'codex': [_win(*h5, *codex(cq.get('five_hour'))), _win(*wk, *codex(cq))]}
    L = as_dict(d.get('claude_live'))
    fresh = not L.get('error') and not L.get('stale') and isinstance(L.get('fetched_ts'), (int, float)) and now - L['fetched_ts'] < 15 * 60
    wins = []
    for key, old, (short, name) in (('five_hour', 'used_5h', h5), ('seven_day', 'used_7d', wk)):
        if fresh:
            w = as_dict(L.get(key))
            r = iso_ts(w.get('resets_at')) if w.get('resets_at') else None
            wins.append(_win(short, name, _pct(w.get('used')) if r is None or r > now else None, r))
        else:                    # 实时读数旧了：和 quota_left 一样改用桌面端的采样（没有重置时间）
            wins.append(_win(short, name, _pct(as_dict(d.get('claude_quota')).get(old)), None))
    out['claude'] = wins
    ag = as_dict(d.get('antigravity'))
    samples = as_dict(ag.get('samples'))
    choices = []
    for key, field, names, reset_key in (('model', 'model_left', (tr('win.model.short'), tr('win.model')), 'model_reset'),
                                         ('five_hour', 'five_hour', h5, 'five_hour_reset'), ('weekly', 'weekly', wk, 'weekly_reset')):
        sample = as_dict(samples.get(key))
        value = ag.get(field)
        reset = iso_ts(ag.get(reset_key))
        expired = reset is not None and reset <= now
        valid = finite_number(value) and 0 <= value <= 1 and (ag.get('running') or sample.get('at'))
        stale = bool(sample.get('stale') or sample.get('error') or expired or ag.get('running') is False)
        used = _pct(100 - value * 100) if valid else None
        row = _win(*names, None if stale else used, reset)
        if stale and (used is not None or sample.get('error')):
            row.update(old_used=used, at=sample.get('at'), error=sample.get('error'))
        # 新鲜优先；只剩旧样本时先选未越过重置点的。模型优先于通用窗口。
        choices.append(((not valid, stale, expired, key != 'model', value if valid else 1), row))
    out['antigravity'] = [min(choices, key=lambda item: item[0])[1]]
    return out


def time_left(w, now):
    """这个额度窗口的时间还剩多少（0–1）；不知道窗口多长、什么时候重置就是 None。和 面板素材/视图/额度.js 的 timeLeft 一样。"""
    length, reset = w.get('len'), w.get('reset')
    if finite_number(length) and length > 0 and finite_number(reset) and reset > now and reset - now <= length * 1.02:
        return min(1.0, (reset - now) / length)
    return None


def gone_at(w, now):
    """按读数那一刻的平均速度，什么时候用完（秒）；重置前用不完、刚重置不到 5% 的时间、读数太旧都是 0。和 额度.js 的 gone 一样。"""
    if w.get('historical') or time_left(w, now) is None:
        return 0
    used, stamp, length, reset = w.get('used'), w.get('ts'), w['len'], w['reset']
    if not (finite_number(used) and used > 0) or used >= 100 or not finite_number(stamp):
        return 0
    run = length - (reset - stamp)
    if run < length * PACE_EARLY or run > length:
        return 0
    at = stamp + run * (100 - used) / used
    return at if now < at < reset else 0


def pace_text(w, now):
    """照这样什么时候用完；不会用完就什么都不写。"""
    t = gone_at(w, now)
    if not t:
        return ''
    try:
        a, b = time.localtime(t), time.localtime(now)
    except (OSError, ValueError, OverflowError):   # 坏数据：几千年以后的重置时间
        return ''
    clock = f'{a.tm_hour:02d}:{a.tm_min:02d}'
    return tr('pace', t=clock if a[:3] == b[:3] else f"{tr('week')[a.tm_wday]} {clock}")


def quota_history(row):
    if row.get('historical'):
        return ' · '.join((row['name'], tr('win.old'), tr('win.left', n=row['left']), row['at']))
    used = row['old_used']
    value = f"{tr('win.old')} {used}%" if used is not None else '--'
    key = {'sample_missing': 'win.missing', 'hub_unavailable': 'win.closed'}.get(row.get('error'), 'win.read_failed')
    reason = tr(key) if row.get('error') else ''
    return ' · '.join(str(v) for v in (row['name'], value, row.get('at'), reason) if v)


def level(used):
    """额度用量的颜色档：< 70% 绿，≥ 70% 黄，≥ 90% 红；没有读数为 None（灰）。"""
    if not isinstance(used, (int, float)):
        return None
    return 'bad' if used >= 90 else 'warn' if used >= 70 else 'ok'


def backend_status(d):
    """数据里已经知道用不了的几家：{角色: 原因}（Antigravity 应用没开、Roundbench 的 Claude 没登录）。"""
    out = {}
    if d.get('claude_logged_in') is False or as_dict(d.get('claude_live')).get('error') == 'not_logged_in':
        out['claude'] = tr('avail.claude')
    ag = as_dict(d.get('antigravity'))
    if not ag.get('starting'):
        if isinstance(ag.get('start_error'), str) and ag['start_error']:
            out['antigravity'] = ag['start_error']
        elif ag.get('running') is False:
            out['antigravity'] = tr('avail.ag_stuck' if ag.get('stuck') else 'avail.antigravity')
    return out


def result_author(j):
    """结果产出者；提示条在胶囊上靠哪一位显示由布局另外决定。"""
    event = 'error' if j.get('state') == 'error' else 'answer' if j.get('kind') == 'ask' else 'summary'
    for f in reversed(j.get('flow') or ()):
        if f['k'] == event:
            return f['from']
    if j.get('kind') != 'ask' and j.get('state') == 'error':
        return 'system'
    if j.get('kind') != 'ask' and j.get('moderator_engine'):
        return j['moderator_engine']
    return next(iter(j.get('engines') or []), None) if j.get('kind') == 'ask' else None


def result_version(job):
    version = council.result_version(job)
    return str(version) if version else (job.get('state'), str(job.get('finished') or job.get('updated') or job.get('started') or ''))


def result_members(job):
    if job['state'] == 'error' and any(f['k'] == 'error' for f in job.get('flow') or ()):
        return {result_author(job)}
    members = set(job.get('engines') or ())
    members.add(job.get('moderator_engine'))
    members.add(ask_parties(job)[0])
    return members


def result_delivery(job, now):
    kinds = ('error',) if job['state'] == 'error' else ('answer', 'summary', 'return')
    events = list(valid_flows(job.get('flow'), now))
    events.extend(valid_flows([job.get('delivery')], now))
    last = max((f for f in events if f['k'] in kinds), key=lambda f: f['t'], default=None)
    if not last and job['state'] == 'done' and job.get('kind') == 'debate' and not job.get('moderator_engine'):
        return max((f for f in events if f['k'] == 'statement'), key=lambda f: f['t'], default=None)
    return last


def has_receipt(job, store):
    receipt = (store.get('ids') or {}).get(job['id']) if store and store.get('since') else None
    return council.receipt_matches(job, receipt)


def lead_engine(j, agents=ENGINES):
    """提示条贴在哪个可见席位。"""
    author = result_author(j)
    if author in agents:
        return author
    if j.get('moderator_engine') in agents:
        return j['moderator_engine']
    sender = ask_parties(j)[0]
    return next((e for e in j.get('engines') or [] if e in agents), sender if sender in agents else agents[0])


def job_title(r):
    t = r.get('title') or r.get('thread') or ((r.get('origin') or {}).get('title') if r.get('kind') != 'ask' else '') or ''
    return re.sub(r'\s+', ' ', str(t)).strip()


def job_line(r, now):
    """进行中的一项用一行字怎么说（当前语言）。"""
    t = parse_time(r.get('started'))
    el = clock_text(now - t) if t else ''
    if r.get('state') == 'queued':
        return queue_word(r)
    if r.get('ag_starting') and r.get('progress'):
        return r['progress']
    if r.get('kind') == 'ask':
        s, tgt = ask_parties(r)
        tname = name_of(tgt) if tgt else tr('say.other')
        sender = tr('live.' + s) if s in ('user', 'system') else name_of(s)
        who = tr('line.ask', a=sender, b=tname) if s and s != tgt else tr('line.answering', name=tname)
        return f'{who} · {el}' if el else who
    phase, number = debate_phase(r)
    detail = r.get('progress_detail')
    counts = detail if isinstance(detail, dict) and detail.get('stage') == phase else {}
    if phase == 'verify' and not counts:
        counts = r.get('verify_counts') or {}
    done, total = counts.get('done'), counts.get('total')
    count = f'{done}/{total}' if type(done) is int and type(total) is int and 0 <= done <= total else ''
    if phase == 'verify' and (n := now_of(r)) and isinstance(n.get('verify'), list) and len(n['verify']) == 2 and all(type(v) is int and v >= 0 for v in n['verify']):
        count = f"{n['verify'][0]}/{n['verify'][1]}"
    elif phase != 'verify' and now_of(r):
        count = ''              # 「1/2」读成两轮里的第一轮，其实是两位里一位交稿；谁交了稿在成员那一行看（已交稿 / 在写）
    if phase == 'verify':
        if not count:
            fraction = re.search(r'\d+\s*/\s*\d+', r.get('progress') or '')
            count = fraction.group().replace(' ', '') if fraction else ''
        return ' '.join(filter(None, (tr('say.review'), count)))
    label = tr('line.mod') if phase == 'summary' else tr('line.round', n=number) if number else tr('line.opening')
    return ' · '.join(filter(None, (label, count, tr('line.partial') if phase == 'partial' else '', el)))


PLAN_NAMES = {'max': 'Max', 'pro': 'Pro', 'plus': 'Plus', 'team': 'Team', 'free': 'Free', 'prolite': 'Pro Lite', 'business': 'Business', 'enterprise': 'Enterprise'}


def reset_text(ts, now):
    """额度窗口什么时候重置：一小时内说几分钟后，一天内说几小时几分后，再远就写星期几几点。"""
    if not isinstance(ts, (int, float)):
        return ''
    try:
        t = time.localtime(ts)
    except (OSError, ValueError, OverflowError):
        return tr('reset.unknown')
    s = ts - now
    if s <= 0:
        return tr('reset.done')
    if s < 3600:
        return tr('reset.min', m=max(1, int(s // 60)))
    if s < 86400:
        h, m = divmod(int(s // 60), 60)
        return tr('reset.hm', h=h, m=m) if m else tr('reset.h', h=h)
    return tr('reset.at', day=tr('week')[t.tm_wday], time=f'{t.tm_hour:02d}:{t.tm_min:02d}')


def when_text(ts, now):
    if not ts:
        return ''
    a, b = time.localtime(ts), time.localtime(now)
    if a[:3] == b[:3]:
        return f'{a.tm_hour:02d}:{a.tm_min:02d}'
    if a[:3] == time.localtime(now - 86400)[:3]:
        return tr('when.yesterday')
    if a.tm_year != b.tm_year:
        return f'{a.tm_year}-{a.tm_mon:02d}-{a.tm_mday:02d}'
    months = TEXT['en']['months']
    return tr('when.md', m=a.tm_mon, d=a.tm_mday, mon=months[a.tm_mon - 1])


def recent_meta(j, now):
    """最近会商那一行右边的小字：问谁 / 几方辩论 · 什么时候。"""
    if j.get('kind') == 'ask':
        tgt = (j.get('engines') or [None])[0]
        who = tr('recent.ask', name=name_of(tgt) if tgt else tr('say.other'))
    else:
        n = len({e for e in (j.get('engines') or []) + [j.get('moderator_engine')] if isinstance(e, str) and e and e != 'mock'})
        who = tr('recent.nway', n=CN_NUM.get(n, n) if LANG == 'zh' else n) if n >= 3 else tr('recent.debate')
    w = when_text(parse_time(j.get('finished') or j.get('updated') or j.get('started')), now)
    return f'{who} · {w}' if w else who


# ---------------------------------------------------------------- 动效
MOTION = 0.4                     # 展开、收起、提示条滑出都是 0.4 秒，cubic-bezier(.2,.8,.2,1)（Agent HUD 的默认）
HOVER_DELAY = 0.4                # 鼠标在图标上停多久伸出那一行小字
COLLAPSE_DELAY = 0.2             # 鼠标离开多久收起
TUCK_DELAY = 0.8                 # 自动隐藏：鼠标离开多久收进屏幕边


def _bezier(p1, p2, s):
    return 3 * (1 - s) * (1 - s) * s * p1 + 3 * (1 - s) * s * s * p2 + s * s * s


def _ease_table(x1=.2, y1=.8, x2=.2, y2=1.0, n=200):
    out = []
    for i in range(n + 1):
        t, lo, hi = i / n, 0.0, 1.0
        for _ in range(30):
            s = (lo + hi) / 2
            lo, hi = (s, hi) if _bezier(x1, x2, s) < t else (lo, s)
        out.append(_bezier(y1, y2, (lo + hi) / 2))
    return out


EASE = _ease_table()


def ease(t):
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    f = t * (len(EASE) - 1)
    i = int(f)
    return EASE[i] + (EASE[i + 1] - EASE[i]) * (f - i)


class Tween:
    """一个数从 a 走到 b：用时 dur 秒，按上面的缓动曲线；中途改目标就从当前位置重新出发。"""
    __slots__ = ('a', 'b', 't0', 'dur')

    def __init__(self, v=0.0, dur=MOTION):
        self.a = self.b = float(v)
        self.t0 = 0.0
        self.dur = dur

    def to(self, b, now):
        b = float(b)
        if b != self.b:
            self.a, self.b, self.t0 = self.value(now), b, now

    def value(self, now):
        if self.a == self.b:
            return self.b
        k = (now - self.t0) / self.dur
        if k >= 1:
            self.a = self.b
            return self.b
        return self.a + (self.b - self.a) * ease(k)

    def busy(self):
        return self.a != self.b

    def settle(self):
        self.a = self.b


# ---------------------------------------------------------------- 小窗
WM_PREVIEW_READY = 0x8001
WM_PANEL_READY = 0x8002
WM_READ_READY = 0x8003
WM_REFRESH = 0x8004
WM_DESTROY, WM_TIMER, WM_MOUSEMOVE, WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_RBUTTONUP, WM_CLOSE = 0x2, 0x113, 0x200, 0x202, 0x203, 0x205, 0x10
WM_LBUTTONDOWN, WM_CAPTURECHANGED, WM_CANCELMODE, WM_SETCURSOR = 0x201, 0x215, 0x1F, 0x20
EX_STYLE = 0x00080000 | 0x00000080 | 0x00000008 | 0x08000000    # WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_NOACTIVATE
WS_POPUP = 0x80000000
POLL_MISS_COUNT, POLL_MISS_SECONDS, POLL_RETRY = 3, 3.0, 1.0   # 数据文件读失败：连续几次/几秒才报错、失败期间几秒重试
IDLE_EXIT = 20 * 60              # 只在干活时显示：闲下来 20 分钟，小程序自己退出
DONE_HOLD = 120.0                # 完成的笑脸和绿勾保留两分钟（单击打开后清掉）
CHEER_HOP, CHEER_SHAKE = 1.1, 0.6   # 会商刚结束：完成的小家伙跳两下（秒）、出错的摇一摇
TOAST_HOLD = 4.0                 # 结束提示条停几秒（鼠标停在上面时不走）
PREVIEW_HOLD = 6.0               # 调大小、换位置时显示几秒预览
SHADOW = 12                      # 阴影留的边（DIP）
# 下面的尺寸都按 100% 缩放给出（DIP），取自 Agent HUD 简洁模式的默认值：图标位 22、环线 1.5、两段之间 1.5。
# 字号比 Agent HUD 的 9 大：Windows 上中文 9 号字笔画挤在一起、比任务栏时钟（12）小一圈，看不清。
SLOT, RING_W = 22, 1.5
DOCK_RADIUS = 8                  # 贴边时胶囊的圆角：和 Windows 11 窗口圆角一样大，后面那层毛玻璃由系统按这个圆角裁形，两边才对得齐
CARD_W, CARD_R = 540, 26
LINE_H = 26                      # 悬停那一行和提示条的高度
STRIP_FONT = 11                  # 胶囊上的状态词和百分比（图标 22 的一半，和任务栏图标、时钟的比例一样）
STRIP_COLUMN = 78                # 贴屏幕左右边时胶囊竖排，最宽多少（放得下 11 号的「≈100%」「검색 중」）
PEEK_FONT = 12                   # 悬停那一行、提示条的字（和 Windows 的说明文字一样大）
BAR_LONG, BAR_THICK = 64, 4      # 自动隐藏后留在屏幕边的细条
PHASE = {'claude': 0.0, 'codex': 0.37, 'antigravity': 0.71}   # 几位的动作错开一点，不要整齐划一
DENSE_FROM = 4                   # 四位起收紧行距
DENSE_ROW = 34                   # 紧凑行的高度（DIP）


def phase_of(e):
    return PHASE[e] if e in PHASE else (sum(map(ord, str(e))) * 0.618) % 1.0

THEMES = {
    # 深色：胶囊 #000（约 0.92 不透明），卡片同色更实一点；字和发丝线用 Agent HUD 面板的灰阶
    'dark': dict(bg=0xEB000000, line=0x1FFFFFFF, card=0xF5000000, block=0x0FFFFFFF, divider=0x1AFFFFFF, hover=0x17FFFFFF,
                 ink=0xFFF5F5F7, ink2=0xFF98989D, ink3=0xFF7C7C82, track=0x1FFFFFFF, accent=0xFF82AAFF,
                 ok=0xFF3DDC84, warn=0xFFFFD23F, text_ok=0xFF3DDC84, text_warn=0xFFFFD23F, bad=0xFFFF453A, text_bad=0xFFFF453A, none=0xFF8E8E93, amber=0xFFF5A623, glyph=0xF0000000,
                 bar=0xCCF2F2F7, shadow=0.0, light=False,
                 glass=0x73000000, dock=0xC8000000),     # 贴边：毛玻璃上只铺一层薄的黑；系统关了透明效果时用实一点的底
    # 浅色：#F5F5F7 加一道 rgba(0,0,0,.08) 的细边；三档颜色用 Agent HUD 浅色主题加深过的版本，浅底上看得清
    'light': dict(bg=0xF5F5F5F7, line=0x14000000, card=0xFAF5F5F7, block=0x0A000000, divider=0x14000000, hover=0x0F000000,
                  ink=0xFF1C1C1E, ink2=0xFF6E6E73, ink3=0xFF6E6E73, track=0x1A000000, accent=0xFF2F62D0,
                  ok=0xFF1F9D4C, warn=0xFFC08000, text_ok=0xFF1B763D, text_warn=0xFF875900, bad=0xFFFF3B30, text_bad=0xFFD70015, none=0xFF8E8E93, amber=0xFFC97A00, glyph=0xFFFFFFFF,
                  bar=0xCC1C1C1E, shadow=1.0, light=True,
                  glass=0x99F5F5F7, dock=0xE0F5F5F7),
}
# 字体：'ui' 是界面文字，按这串字里有什么文字挑字体——有韩文用 KoPub World 돋움（面板也用它；没装就用 Malgun Gothic），
# 有汉字用微软雅黑 UI；只有拉丁字母时中文界面仍用雅黑 UI（它的西文就是 Segoe 的字形），英文、韩文界面用 Segoe UI。
# 数字和成员名用 Segoe UI。KoPub 的粗体是单独的一套字体（KoPubWorldDotum Bold），不用程序加粗。
FONT_FACES = {'zh': ('Microsoft YaHei UI', 'Segoe UI'), 'ko': ('KoPubWorldDotum Medium', 'Malgun Gothic', 'Microsoft YaHei UI'),
              'en': ('Segoe UI', 'Microsoft YaHei UI'), 'num': ('Segoe UI', 'Arial'), 'numb': ('Segoe UI Semibold', 'Segoe UI'),
              'strip_en': ('Bahnschrift Condensed', 'Arial Narrow', 'Segoe UI')}
BOLD_FAMILY = {'KoPubWorldDotum Medium': 'KoPubWorldDotum Bold'}
CRISP_SAMPLE = {'zh': '看目查量重置周模型', 'ko': '할당량 재설정 모델 주간', 'en': 'Resets Weekly model Hm', 'num': '0123456789%', 'numb': '0123456789%', 'strip_en': 'Checking Debating Summary'}
HALF_GREY = bytes(1 if 48 <= v < 208 else 0 for v in range(256))     # 量字形清不清楚用：半灰的像素
SOLID = bytes(1 if v >= 208 else 0 for v in range(256))


def script_of(s):
    """这串字里有什么文字：'ko'（有韩文）/ 'zh'（有汉字、假名、全角符号）/ None（只有拉丁字母、数字）。"""
    han = False
    for ch in str(s):
        c = ord(ch)
        if 0xAC00 <= c <= 0xD7AF or 0x1100 <= c <= 0x11FF or 0x3130 <= c <= 0x318F:
            return 'ko'
        if 0x2E80 <= c <= 0x9FFF or 0xF900 <= c <= 0xFAFF or 0xFF00 <= c <= 0xFFEF:
            han = True
    return 'zh' if han else None


def face_for(face, s):
    """'ui' → 按文字挑 zh / ko / en；数字字体遇到中韩文字（以后有中文名的成员）也换成对应的界面字体。"""
    if face == 'ui':
        return script_of(s) or ('zh' if LANG == 'zh' else 'en')
    if face in ('num', 'numb'):
        return script_of(s) or face
    return face


def rounded(path, x, y, w, h, r):
    r = max(0.5, min(r, w / 2, h / 2))
    d = r * 2.0
    gdip.GdipAddPathArc(path, F(x), F(y), F(d), F(d), F(180.0), F(90.0))
    gdip.GdipAddPathArc(path, F(x + w - d), F(y), F(d), F(d), F(270.0), F(90.0))
    gdip.GdipAddPathArc(path, F(x + w - d), F(y + h - d), F(d), F(d), F(0.0), F(90.0))
    gdip.GdipAddPathArc(path, F(x), F(y + h - d), F(d), F(d), F(90.0), F(90.0))
    gdip.GdipClosePathFigure(path)


def with_alpha(c, a):
    """把颜色的不透明度乘上 a（0–1）。"""
    return (int(((c >> 24) & 0xFF) * max(0.0, min(1.0, a))) << 24) | (c & 0xFFFFFF)


def opaque(c):
    return c | 0xFF000000


def mix(c1, c2, k):
    """两种颜色按 k（0–1）混合，含不透明度。"""
    out = 0
    for sh in (24, 16, 8, 0):
        a, b = (c1 >> sh) & 0xFF, (c2 >> sh) & 0xFF
        out |= int(round(a + (b - a) * k)) << sh
    return out


def lerp(a, b, k):
    return a + (b - a) * k


def inside(r, x, y):
    return bool(r) and r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]


def alpha_bbox(path, threshold=24):
    """一张透明底 PNG 里看得见的部分（像素坐标 x0, y0, x1, y1），后面跟着整张图的宽、高。"""
    src = VP()
    if gdip.GdipCreateBitmapFromFile(path, ctypes.byref(src)) != 0:
        return None
    try:
        w, h = W.UINT(), W.UINT()
        gdip.GdipGetImageWidth(src, ctypes.byref(w))
        gdip.GdipGetImageHeight(src, ctypes.byref(h))
        w, h = w.value, h.value
        data = BitmapData()
        if not w or not h or gdip.GdipBitmapLockBits(src, ctypes.byref(GpRect(0, 0, w, h)), 1, ARGB, ctypes.byref(data)) != 0:
            return None
        try:
            stride = data.Stride
            raw = ctypes.string_at(data.Scan0, stride * h)
        finally:
            gdip.GdipBitmapUnlockBits(src, ctypes.byref(data))
    finally:
        gdip.GdipDisposeImage(src)
    alpha = raw[3::4] if stride == w * 4 else b''.join(raw[y * stride:y * stride + w * 4][3::4] for y in range(h))
    rows = [y for y in range(h) if max(alpha[y * w:(y + 1) * w]) > threshold]
    cols = [x for x in range(w) if max(alpha[x::w]) > threshold]
    return (cols[0], rows[0], cols[-1] + 1, rows[-1] + 1, w, h) if rows and cols else None


# ---------------------------------------------------------------- 文字：DirectWrite 排字，Direct2D 灰阶抗锯齿
# GDI+ 画字不用字体自带的微调：小字号的中文横笔压在两行像素之间就糊成一片灰，同一行字还忽粗忽细。DirectWrite 按微调把横笔
# 对齐到整像素，和 Windows 11 自己的界面文字一样清楚。西文和数字用 Segoe UI Variable（小字号换成 Small 字形），中文、韩文
# 由系统按语言补字（微软雅黑 UI、Malgun Gothic）。每串字先画成一张透明底的小图存起来，再由 GDI+ 按原来的顺序贴到画布上：
# 遮挡、裁切、淡入淡出都和以前一样。系统缺这些组件，或者中途出任何错，就退回 GDI+ 的画法。
class _Guid(ctypes.Structure):
    _fields_ = [('b', ctypes.c_ubyte * 16)]


def _guid(text):
    g = _Guid()
    ctypes.memmove(ctypes.byref(g), uuid.UUID(text).bytes_le, 16)
    return g


class D2DPixelFormat(ctypes.Structure):
    _fields_ = [('format', ctypes.c_uint32), ('alphaMode', ctypes.c_uint32)]


class D2DTargetProps(ctypes.Structure):
    _fields_ = [('type', ctypes.c_uint32), ('pixelFormat', D2DPixelFormat), ('dpiX', F), ('dpiY', F),
                ('usage', ctypes.c_uint32), ('minLevel', ctypes.c_uint32)]


class D2DColor(ctypes.Structure):
    _fields_ = [('r', F), ('g', F), ('b', F), ('a', F)]


class D2DPoint(ctypes.Structure):
    _fields_ = [('x', F), ('y', F)]


class DWTextMetrics(ctypes.Structure):
    _fields_ = [('left', F), ('top', F), ('width', F), ('widthIncludingTrailingWhitespace', F), ('height', F),
                ('layoutWidth', F), ('layoutHeight', F), ('maxBidiReorderingDepth', ctypes.c_uint32), ('lineCount', ctypes.c_uint32)]


class DWLineMetrics(ctypes.Structure):
    _fields_ = [('length', ctypes.c_uint32), ('trailingWhitespaceLength', ctypes.c_uint32), ('newlineLength', ctypes.c_uint32),
                ('height', F), ('baseline', F), ('isTrimmed', W.BOOL)]


class DWTrimming(ctypes.Structure):
    _fields_ = [('granularity', ctypes.c_uint32), ('delimiter', ctypes.c_uint32), ('delimiterCount', ctypes.c_uint32)]


class DWRange(ctypes.Structure):
    _fields_ = [('start', ctypes.c_uint32), ('length', ctypes.c_uint32)]


class DWFeature(ctypes.Structure):
    _fields_ = [('tag', ctypes.c_uint32), ('value', ctypes.c_uint32)]


HRESULT_ = ctypes.c_long
_VTABLES = {}


def com(obj, slot, res, args, *vals):
    """调 COM 接口虚表里的第 slot 个方法：按 SDK 头文件里的声明顺序数，IUnknown 的三个方法占 0–2。"""
    proto = _VTABLES.get((res, args))
    if proto is None:
        proto = _VTABLES[res, args] = ctypes.WINFUNCTYPE(res, VP, *args)
    return proto(ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(VP)))[0][slot])(obj, *vals)


def com_ok(hr, what):
    if hr < 0:
        raise OSError(f'{what}: 0x{hr & 0xFFFFFFFF:08X}')
    return hr


def com_release(obj):
    if obj:
        com(obj, 2, ctypes.c_ulong, ())


# 西文、数字的字体（按顺序用第一套装了的）。Segoe UI Variable 是 Windows 11 的界面字体：Small 字形给小字号，笔画间距更开；
# Windows 10 没有它，就用 Segoe UI。中文、韩文不单独指定，交给系统按语言补字（zh-cn → 微软雅黑 UI，ko-kr → Malgun Gothic）。
DW_LATIN = {True: ('Segoe UI Variable Small', 'Segoe UI'), False: ('Segoe UI Variable Text', 'Segoe UI')}
DW_FACES = {'ko': ('KoPubWorldDotum', 'KoPubWorldDotum Medium'), 'strip_en': ('Bahnschrift',)}     # 面板韩文也用 KoPub World 돋움；竖排英文用窄体
DW_LOCALE = {'zh': 'zh-cn', 'ko': 'ko-kr'}
DW_SMALL_BELOW = 14.0             # 字号（像素）小于它用 Small 字形
DW_GAMMA, DW_CONTRAST = 1.8, 0.5  # 灰阶抗锯齿的伽马和增强对比：笔画实而不粗
SPRITE_BUDGET = 6 << 20           # 字图缓存最多占多少内存（字节），超了先丢最久没用的


def select_dib(dc, w, h):
    """先保证新 DIB 已选入，失败时保留旧画布。"""
    bi = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=w, biHeight=-h, biPlanes=1, biBitCount=32, biCompression=0)
    bits = VP()
    dib = g32.CreateDIBSection(dc, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
    if not dib:
        raise OSError('CreateDIBSection')
    old = g32.SelectObject(dc, dib)
    if not old or old in (-1, VP(-1).value):
        g32.DeleteObject(dib)
        raise OSError('SelectObject')
    return dib, bits, old


class TextEngine:
    """DirectWrite 量字宽、Direct2D 把一串字画成透明底的小图（预乘透明度的 BGRA）。只在界面线程里用。"""

    def __init__(self):
        self.ok = False
        self.factory = self.dw = self.coll = self.params = self.tnum = self.rt = self.brush = None
        self.dc = self.dib = self.old = None
        self.bits, self.sw, self.sh = VP(), 0, 0
        self.formats, self.signs, self.names, self.found = {}, [], {}, {}
        self.sprites, self.used = OrderedDict(), 0
        try:
            self.start()
            self.selftest()
            self.ok = True
        except Exception:
            self.close()

    def start(self):
        d2d, dwrite = ctypes.WinDLL('d2d1'), ctypes.WinDLL('dwrite')
        self.factory, self.dw = VP(), VP()
        com_ok(d2d.D2D1CreateFactory(0, ctypes.byref(_guid('06152247-6f50-465a-9245-118bfd3b6007')), None,
                                     ctypes.byref(self.factory)), 'D2D1CreateFactory')
        com_ok(dwrite.DWriteCreateFactory(0, ctypes.byref(_guid('b859ee5a-d838-4b5b-a2e8-1adc7d93db48')),
                                          ctypes.byref(self.dw)), 'DWriteCreateFactory')
        self.coll = VP()
        com_ok(com(self.dw, 3, HRESULT_, (ctypes.POINTER(VP), W.BOOL), ctypes.byref(self.coll), False), 'GetSystemFontCollection')
        self.params = VP()
        com_ok(com(self.dw, 12, HRESULT_, (F, F, F, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(VP)),
                   DW_GAMMA, DW_CONTRAST, 0.0, 0, 4, ctypes.byref(self.params)), 'CreateCustomRenderingParams')   # 4 = NATURAL
        self.tnum = VP()
        com_ok(com(self.dw, 16, HRESULT_, (ctypes.POINTER(VP),), ctypes.byref(self.tnum)), 'CreateTypography')
        com_ok(com(self.tnum, 3, HRESULT_, (DWFeature,), DWFeature(0x6D756E74, 1)), 'AddFontFeature')   # tnum：数字等宽，百分比变了不跳
        self.dc = g32.CreateCompatibleDC(None)
        if not self.dc:
            raise OSError('CreateCompatibleDC')
        self.target()

    def target(self):
        com_release(self.brush)
        com_release(self.rt)
        self.rt, self.brush = VP(), VP()
        props = D2DTargetProps(1, D2DPixelFormat(87, 1), 96.0, 96.0, 0, 0)   # 软件渲染、BGRA 预乘透明度、96 DPI：单位就是像素
        com_ok(com(self.factory, 16, HRESULT_, (ctypes.POINTER(D2DTargetProps), ctypes.POINTER(VP)),
                   ctypes.byref(props), ctypes.byref(self.rt)), 'CreateDCRenderTarget')
        com(self.rt, 34, None, (ctypes.c_uint32,), 2)            # 灰阶抗锯齿：分层窗口带透明度，用不了 ClearType
        com(self.rt, 36, None, (VP,), self.params)
        com_ok(com(self.rt, 8, HRESULT_, (ctypes.POINTER(D2DColor), VP, ctypes.POINTER(VP)),
                   ctypes.byref(D2DColor(0, 0, 0, 1)), None, ctypes.byref(self.brush)), 'CreateSolidColorBrush')

    def selftest(self):
        """虚表的位置一旦数错，调用就会写坏内存：先用读得回来的值核对一遍，对不上就不用 DirectWrite。"""
        if abs(com(self.format('en', False, 12.5), 25, F, ()) - 12.5) > 1e-3:          # IDWriteTextFormat::GetFontSize
            raise OSError('IDWriteTextFormat')
        lay = self.layout('Hg', 12.5, 'en', False, 123.0)
        try:
            if abs(com(lay, 42, F, ()) - 123.0) > 1e-3:                                 # IDWriteTextLayout::GetMaxWidth
                raise OSError('IDWriteTextLayout')
        finally:
            com_release(lay)
        got = self.render('Hg', 12.5, 'en', False, 0xFFFFFF, None)                     # 只用 Direct2D，不依赖 GDI+ 有没有启动
        if not got or max(got[5].raw[3::4]) < 200:
            raise OSError('Direct2D text')

    def has(self, name):
        got = self.found.get(name)
        if got is None:
            i, ok = ctypes.c_uint32(), W.BOOL()
            hr = com(self.coll, 5, HRESULT_, (W.LPCWSTR, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(W.BOOL)),
                     name, ctypes.byref(i), ctypes.byref(ok))
            got = self.found[name] = hr >= 0 and bool(ok.value)
        return got

    def style(self, face, bold, small):
        """(字体名, 字重, 字宽)。粗体统一用半粗 600：西文是 Semibold，中文、韩文补字时落到各自的粗体。"""
        k = (face, bold, small)
        got = self.names.get(k)
        if got is None:
            name = next((n for n in DW_FACES.get(face, ()) + DW_LATIN[small] if self.has(n)), 'Segoe UI')
            if name == 'KoPubWorldDotum':      # WWS 家族：Medium 和 Bold 是同一族的两个字重
                got = (name, 700 if bold else 500, 5)
            elif name == 'KoPubWorldDotum Medium':
                got = ('KoPubWorldDotum Bold' if bold and self.has('KoPubWorldDotum Bold') else name, 400, 5)
            else:
                got = (name, 600 if bold or face == 'numb' else 400, 3 if name == 'Bahnschrift' else 5)
            self.names[k] = got
        return got

    def format(self, face, bold, size):
        name, weight, stretch = self.style(face, bold, size < DW_SMALL_BELOW)
        k = (name, weight, stretch, size, DW_LOCALE.get(face, 'en-us'))
        f = self.formats.get(k)
        if f is None:
            if len(self.formats) >= 160:                  # 字号一般只有十来种；万一一直在变（拖动缩放），整批放掉重建
                for obj in list(self.formats.values()) + self.signs:
                    com_release(obj)
                self.formats, self.signs = {}, []
            f = VP()
            com_ok(com(self.dw, 15, HRESULT_, (W.LPCWSTR, VP, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, F, W.LPCWSTR,
                                                ctypes.POINTER(VP)), name, None, weight, 0, stretch, size, k[4], ctypes.byref(f)),
                   'CreateTextFormat')
            sign = VP()
            try:
                com_ok(com(f, 5, HRESULT_, (ctypes.c_uint32,), 1), 'SetWordWrapping')
                com_ok(com(self.dw, 20, HRESULT_, (VP, ctypes.POINTER(VP)), f, ctypes.byref(sign)), 'CreateEllipsisTrimmingSign')
                com_ok(com(f, 9, HRESULT_, (ctypes.POINTER(DWTrimming), VP),
                           ctypes.byref(DWTrimming(1, 0, 0)), sign), 'SetTrimming')
            except Exception:
                com_release(sign)
                com_release(f)
                raise
            self.signs.append(sign)
            self.formats[k] = f
        return f

    def layout(self, s, size, face, bold, limit=None):
        n = len(s.encode('utf-16-le')) // 2
        lay = VP()
        com_ok(com(self.dw, 18, HRESULT_, (W.LPCWSTR, ctypes.c_uint32, VP, F, F, ctypes.POINTER(VP)),
                   s, n, self.format(face, bold, size), limit or 1e5, size * 4, ctypes.byref(lay)), 'CreateTextLayout')
        if face in ('num', 'numb') and n:
            com(lay, 40, HRESULT_, (VP, DWRange), self.tnum, DWRange(0, n))
        return lay

    def measure(self, s, size, face, bold):
        """一行字的宽度（像素，含行尾空格，和 GDI+ 那边的量法一致）；出错时返回 None，交回 GDI+。"""
        if not s:
            return 0.0
        try:
            lay = self.layout(s, round(size * 4) / 4, face, bold)
            try:
                tm = DWTextMetrics()
                com_ok(com(lay, 60, HRESULT_, (ctypes.POINTER(DWTextMetrics),), ctypes.byref(tm)), 'GetMetrics')
                return tm.widthIncludingTrailingWhitespace
            finally:
                com_release(lay)
        except Exception:
            return None

    def surface(self, w, h):
        if w <= self.sw and h <= self.sh:
            return
        w, h = max(w, self.sw, 512), max(h, self.sh, 64)
        dib, bits, old = select_dib(self.dc, w, h)
        if self.dib:
            g32.DeleteObject(self.dib)
        else:
            self.old = old
        self.dib, self.bits, self.sw, self.sh = dib, bits, w, h

    def sprite(self, s, size, face, bold, rgb, limit):
        """把一串字画成小图：(GDI+ 位图, 宽, 高, 左边留白, 基线在第几行, 字宽, 像素缓冲)。画过的直接从缓存拿。
        limit 是最多多宽（像素），放不下用省略号。基线落在整像素上，贴图时也按整像素放，横笔不会被拆到两行里。"""
        size = round(size * 4) / 4
        limit = None if limit is None else max(1.0, math.ceil(limit * 4 - 1e-6) / 4)   # 只往宽里取整：按量出来的宽度画，不会被截成省略号
        key = (s, size, face, bold, rgb, limit)
        sp = self.sprites.get(key)
        if sp:
            self.sprites.move_to_end(key)
            return sp
        got = self.render(s, size, face, bold, rgb, limit)
        if not got:
            return None
        w, h, pad, top, tw, buf = got
        bmp = VP()
        if gdip.GdipCreateBitmapFromScan0(w, h, w * 4, PARGB, ctypes.addressof(buf), ctypes.byref(bmp)):
            return None
        sp = self.sprites[key] = (bmp, w, h, pad, top, tw, buf)
        self.used += w * h * 4
        while self.used > SPRITE_BUDGET and len(self.sprites) > 1:
            _, old = self.sprites.popitem(last=False)
            gdip.GdipDisposeImage(old[0])
            self.used -= old[1] * old[2] * 4
        return sp

    def render(self, s, size, face, bold, rgb, limit):
        """Direct2D 把字画进自己的 DIB，拷出来：(宽, 高, 左边留白, 基线行, 字宽, 预乘 BGRA 像素)；出错返回 None。"""
        try:
            lay = self.layout(s, size, face, bold, limit and limit + .02)
            try:
                tm, count = DWTextMetrics(), ctypes.c_uint32()
                com_ok(com(lay, 60, HRESULT_, (ctypes.POINTER(DWTextMetrics),), ctypes.byref(tm)), 'GetMetrics')
                lm = (DWLineMetrics * max(1, tm.lineCount))()
                com_ok(com(lay, 59, HRESULT_, (ctypes.POINTER(DWLineMetrics), ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)),
                           lm, len(lm), ctypes.byref(count)), 'GetLineMetrics')
                tw, base = tm.widthIncludingTrailingWhitespace, lm[0].baseline
                pad = math.ceil(size * .25) + 1
                top = math.ceil(pad + base)
                w, h = max(1, math.ceil(tw) + 2 * pad), top + math.ceil(max(tm.height, size) - base) + pad
                if w * h > 4_000_000:
                    return None
                self.surface(w, h)
                g32.GdiFlush()
                com_ok(com(self.rt, 57, HRESULT_, (W.HDC, ctypes.POINTER(W.RECT)), self.dc, ctypes.byref(W.RECT(0, 0, w, h))), 'BindDC')
                com(self.rt, 48, None, ())
                com(self.rt, 47, None, (ctypes.POINTER(D2DColor),), ctypes.byref(D2DColor(0, 0, 0, 0)))
                com(self.brush, 8, None, (ctypes.POINTER(D2DColor),),
                    ctypes.byref(D2DColor(((rgb >> 16) & 255) / 255, ((rgb >> 8) & 255) / 255, (rgb & 255) / 255, 1.0)))
                com(self.rt, 28, None, (D2DPoint, VP, VP, ctypes.c_uint32), D2DPoint(pad, top - base), lay, self.brush, 0)
                if com(self.rt, 49, HRESULT_, (VP, VP), None, None) < 0:
                    try:
                        self.target()                 # 本次用 GDI+；重建失败后测量也一起切换
                    except Exception:
                        self.close()
                    return None
                g32.GdiFlush()
            finally:
                com_release(lay)
            buf = ctypes.create_string_buffer(w * h * 4)
            base_addr, row = ctypes.addressof(buf), self.sw * 4
            for y in range(h):
                ctypes.memmove(base_addr + y * w * 4, self.bits.value + y * row, w * 4)
            return w, h, pad, top, tw, buf
        except Exception:
            return None

    def close(self):
        """放掉所有资源；只在建不起来、或者整个退出时调用，所以一步出错也接着放下一样，绝不往外抛。"""
        for sp in self.sprites.values():
            try:
                gdip.GdipDisposeImage(sp[0])
            except Exception:
                pass
        self.sprites.clear()
        self.used = 0
        try:
            if self.dc:
                if self.dib:
                    g32.SelectObject(self.dc, self.old)
                    g32.DeleteObject(self.dib)
                g32.DeleteDC(self.dc)
        except Exception:
            pass
        self.dc = self.dib = self.old = None
        for obj in list(self.formats.values()) + self.signs + [self.brush, self.rt, self.tnum, self.params, self.coll, self.dw, self.factory]:
            try:
                com_release(obj)
            except Exception:
                pass
        self.formats, self.signs = {}, []
        self.factory = self.dw = self.coll = self.params = self.tnum = self.rt = self.brush = None
        self.ok = False


# ---------------------------------------------------------------- 贴边时的毛玻璃
# DWM 的模糊只肯对整扇窗口做，分层窗口（小窗自己）的形状和区域都裁不住它；Windows 11 给普通窗口加的系统圆角却裁得住。
# 所以单独开一扇普通窗口垫在小窗下面、和胶囊一样大：系统做亚克力模糊、按 8 DIP 圆角裁形，小窗只在上面铺一层薄底色、画图标。
class AccentPolicy(ctypes.Structure):
    _fields_ = [('state', ctypes.c_int), ('flags', ctypes.c_int), ('color', ctypes.c_uint32), ('animation', ctypes.c_int)]


class CompositionData(ctypes.Structure):
    _fields_ = [('attribute', ctypes.c_int), ('data', ctypes.c_void_p), ('size', ctypes.c_size_t)]


GLASS_EX = 0x00000080 | 0x00000008 | 0x08000000 | 0x00000020     # WS_EX_TOOLWINDOW | TOPMOST | NOACTIVATE | TRANSPARENT
PERSONALIZE = r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize'


def _glass_proc(h, msg, wp, lp):
    return -1 if msg == 0x0084 else u32.DefWindowProcW(h, msg, wp, lp)    # WM_NCHITTEST → HTTRANSPARENT：点不中


GLASS_PROC = WNDPROC(_glass_proc)


class Glass:
    """胶囊后面那扇毛玻璃窗口。点不中、不抢焦点，始终紧贴在小窗下面一层；出任何错就不再用，胶囊改用实一点的底色。"""

    def __init__(self):
        self.hwnd, self.rect, self.color, self.shown, self.failed = None, None, None, False, False
        self.checked, self.allowed = -10.0, False

    def available(self, now):
        """Windows 11（系统圆角）且没关「透明效果」。设置每两秒重读一次，用户在设置里一改就跟上。"""
        if self.failed:
            return False
        if now - self.checked > 2.0:
            self.checked = now
            self.allowed = sys.getwindowsversion().build >= 22000 and reg_dword(PERSONALIZE, 'EnableTransparency', 1) != 0
        return self.allowed

    def create(self, owner):
        hinst = k32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = GLASS_PROC
        wc.hInstance = hinst
        wc.hbrBackground = g32.GetStockObject(4)                  # 黑色底：在亚克力下面等于透明
        wc.lpszClassName = WINDOW_CLASS + 'Glass'
        u32.RegisterClassExW(ctypes.byref(wc))
        self.hwnd = u32.CreateWindowExW(GLASS_EX, WINDOW_CLASS + 'Glass', '', WS_POPUP, 0, 0, 1, 1, owner, None, hinst, None)
        if not self.hwnd:
            self.failed = True
            return False
        round_, none = ctypes.c_int(2), ctypes.c_uint32(0xFFFFFFFE)                 # DWMWCP_ROUND；DWMWA_COLOR_NONE：不要系统描边
        if dwmapi.DwmSetWindowAttribute(self.hwnd, 33, ctypes.byref(round_), 4) != 0:
            self.destroy()
            self.failed = True
            return False
        dwmapi.DwmSetWindowAttribute(self.hwnd, 34, ctypes.byref(none), 4)
        return True

    def tint(self, argb):
        """亚克力自带的底色只给一点点（不透明度 1/255），真正的底色由小窗画；系统关掉模糊时退回这个颜色，所以按主题给深或浅。"""
        color = 0x01000000 | ((argb & 0xFF) << 16) | (argb & 0xFF00) | ((argb >> 16) & 0xFF)
        if color != self.color:
            accent = AccentPolicy(4, 0, color, 0)                                  # ACCENT_ENABLE_ACRYLICBLURBEHIND
            data = CompositionData(19, ctypes.cast(ctypes.byref(accent), ctypes.c_void_p), ctypes.sizeof(accent))
            if not u32.SetWindowCompositionAttribute(self.hwnd, ctypes.byref(data)):
                return False
            self.color = color
        return True

    def show(self, rect, above, argb, owner):
        """把毛玻璃放到 rect（屏幕像素）、紧贴在 above 下面。返回是否显示成功。"""
        try:
            if not self.hwnd and not self.create(owner):
                return False
            if not self.tint(argb):
                self.hide()
                return False
            if rect != self.rect or not self.shown:
                x, y, w, h = rect
                if not u32.SetWindowPos(self.hwnd, above, x, y, w, h, 0x0010 | 0x0040):   # SWP_NOACTIVATE | SWP_SHOWWINDOW
                    return False
                self.rect, self.shown = rect, True
            return True
        except Exception:
            self.failed = True
            self.destroy()
            return False

    def hide(self):
        if self.hwnd and self.shown:
            u32.ShowWindow(self.hwnd, 0)
        self.shown = False

    def destroy(self):
        if self.hwnd:
            u32.DestroyWindow(self.hwnd)
        self.hwnd, self.rect, self.color, self.shown = None, None, None, False


_TEXT_ENGINE = None


def text_engine():
    """DirectWrite 文字引擎（第一次用到时建好）；建不起来返回 None，调用方照旧用 GDI+。"""
    global _TEXT_ENGINE
    if _TEXT_ENGINE is None:
        _TEXT_ENGINE = TextEngine()
    return _TEXT_ENGINE if _TEXT_ENGINE.ok else None


class Bar:
    demo_flow = DEMO_FLOW
    glass, glass_live = None, False    # 离屏画、测试里没有毛玻璃窗口
    visual, visual_shown = None, False
    exiting = False
    activities = {}
    label_fades = {}

    @property
    def info(self):
        reader = getattr(self, '_reader', None)
        return getattr(reader, 'frame', getattr(self, '_latest_info', None))

    @info.setter
    def info(self, value):
        if not hasattr(self, '_reader'):
            self._reader = threading.local()
        self._latest_info = value

    # 测试里用 Bar.__new__ 只测布局和状态、不走 __init__：没设置过的就用这些默认值
    card = peek_a = toast_a = hide_k = 0.0
    peek_eng = None
    autohide = False
    gap = 100
    gfx = mgfx = None
    zone = None
    L = None
    drag_slot = None
    cheer = {}                       # 会商刚结束的那几位：{成员: (开始时间, 'done' / 'error')}，画跳一跳、摇一摇
    palette = ('clay', {})           # 配色方案、成员颜色覆盖（config.json 的 panel.palette / panel.colors）
    prefs_agents = None              # config.json 里手写的成员列表（面板数据里没有 agents 时才用）
    assets_dirty = False
    config_error = False
    unread = ()                      # 还没读的结果：[{id, engine}]，最新的在前（小窗上的未读点、副标题、单击跳转都看它）
    seen_local = frozenset()         # 本进程里点过的（试用版不写盘，只记在这里）
    unread_at = -1e9
    unread_sig = ()

    @property
    def agents(self):
        """小窗上依次排的成员 id（按界面顺序）：后台线程从面板数据读出来；还没读到时是默认三位。"""
        return (getattr(self, 'info', None) or {}).get('agents') or ENGINES

    def member(self, e):
        """这位成员的 {id, name, vendor, slot, sprite}：先看面板数据里的，再看成员表；都不认得就当新成员。"""
        m = ((getattr(self, 'info', None) or {}).get('members') or {}).get(e)
        if m:
            return m
        k = MEMBERS.get(e)
        if k:
            return {'id': e, 'name': k[0], 'vendor': k[1], 'slot': k[2], 'sprite': k[3], 'species': SPECIES[e]}
        if e in GUESTS:        # 交接记录里的访客（不在席位上时也认得名字、头像和颜色）
            return guest_member(e)
        return {'id': e, 'name': str(e).title(), 'vendor': '', 'slot': -1, 'sprite': SPARE_SPRITES[0]}

    def ident(self, e, th, ink=False):
        """成员身份色（ARGB）：跟着配色方案、颜色覆盖和深浅色；ink=True 是写字用的那一档（更深 / 更亮，看得清）。"""
        scheme, colors = self.palette
        mode = 'light' if th.get('light') else 'dark'
        c = GUEST_COLORS[e][mode] if e in GUEST_COLORS else agent_hex(self.member(e)['slot'], mode, scheme, colors.get(e))
        return argb(ink_hex(c, mode) if ink else c)

    def __init__(self, offscreen=False):
        self.hwnd = None
        self.exiting = False
        self.glass, self.glass_live = Glass(), False     # 贴边时胶囊后面的毛玻璃（见 Glass）
        self.mem = g32.CreateCompatibleDC(None)
        self.dib = self.old = self.bmp = self.gfx = None
        self.w = self.h = 0
        self.fonts, self.families, self.ascents, self.mcache = {}, {}, {}, {}
        self.bitmaps, self.figures = {}, {}
        self.eyes = read_json(os.path.join(ASSET_DIR, '小家伙-眼睛.json'))
        base = VP()
        gdip.GdipStringFormatGetGenericTypographic(ctypes.byref(base))
        self.fmt = VP()
        gdip.GdipCloneStringFormat(base, ctypes.byref(self.fmt))
        gdip.GdipSetStringFormatFlags(self.fmt, 0x1000 | 0x4000 | 0x0800)      # 不换行、不裁字形、量宽度时算上空格
        gdip.GdipSetStringFormatTrimming(self.fmt, 3)                            # 放不下时用省略号
        gdip.GdipSetStringFormatLineAlign(self.fmt, 0)
        self.brush = VP()
        gdip.GdipCreateSolidFill(0xFFFFFFFF, ctypes.byref(self.brush))
        self.pen = VP()
        gdip.GdipCreatePen1(0xFFFFFFFF, F(1.5), 2, ctypes.byref(self.pen))
        self.path = VP()
        gdip.GdipCreatePath(0, ctypes.byref(self.path))
        self.attr = VP()
        gdip.GdipCreateImageAttributes(ctypes.byref(self.attr))
        self.mbmp, self.mgfx = VP(), VP()                                         # 量字宽用的 1×1 画布（布局在第一次画之前就要用）
        gdip.GdipCreateBitmapFromScan0(1, 1, 0, PARGB, None, ctypes.byref(self.mbmp))
        gdip.GdipGetImageGraphicsContext(self.mbmp, ctypes.byref(self.mgfx))
        gdip.GdipSetTextRenderingHint(self.mgfx, 4)
        # 下面这些由后台线程写、界面线程读（整体替换，不会读到一半）
        self.info = {'S': {e: 'idle' for e in ENGINES}, 'running': [], 'outcomes': {}, 'quota': {}, 'today': 0, 'agents': ENGINES, 'loading': True}
        if offscreen:
            self.size, self.autohide, self.drag_slot, self.toast = 100, False, None, None
            self.flights, self.t0 = FlightQueue(), 0
            self.reset_motion()
            return
        p = (dict(mode='always', size=100, gap=100, position='right', monitor='', y=.5, autohide=False,
                  lang=LANG, palette='clay', colors={}) if self.demo_flow else load_prefs())
        self.mode, self.size, self.gap = p['mode'], p['size'], p['gap']
        self.position, self.monitor, self.anchor, self.autohide = p['position'], p['monitor'], p['y'], p['autohide']
        self.apply_look(p)
        self.press = self.drag_slot = None
        self.drag_error_until = 0.0
        self.preview_until = 0.0
        self.slot = None
        self.hide_for_fullscreen = False
        self.t0 = time.monotonic()
        self.visible = False
        self.reset_motion()
        self.refresh_req = False
        self.refreshed_at = 0.0
        self.theme_name, self.theme_at = 'dark', 0.0
        self.interval = 0
        self.last_sig = None
        self.tracked = {}
        self.results = []
        self.seen_info = None
        self.done_until = 0.0
        self.done_set = {}
        self.toast = None                # {'text', 'status', 'tone', 'engine', 'id', 'until'}
        self.idle_since = self.t0
        self.L = None                    # 上一帧的布局（点击、悬停时判断点在哪）
        self.proc = WNDPROC(self.wndproc)
        threading.Thread(target=self.worker, daemon=True).start()

    def reset_motion(self):
        """悬停、展开、提示条、自动隐藏这些过渡的初始状态（测试也用它，不必建窗口）。"""
        self.alpha = self.card = self.peek_a = self.toast_a = self.hide_k = 0.0
        self.alpha_tw, self.card_tw, self.peek_tw, self.toast_tw, self.hide_tw = Tween(0, 0.25), Tween(), Tween(), Tween(), Tween()
        self.card_on = self.peek_on = self.tucked = False
        self.peek_eng = self.zone = self.cursor_pt = self.away = None
        self.dwell, self.last_tick = (None, 0.0), time.monotonic()
        self.live_activity = LiveActivity()
        self.live_info = None
        self.flights = FlightQueue()
        self.activities, self.label_fades, self.last_labels = {}, {}, {}

    def apply_look(self, p):
        """界面语言、配色、手写的成员列表：设置改了马上跟上（已经算好的状态说明等下一次读数据时换成新语言）。"""
        lang_changed = p['lang'] != LANG
        set_lang(p['lang'], getattr(self,'hwnd',None))
        self.palette = (p['palette'], dict(p['colors']))
        self.prefs_agents = p.get('agents')
        if lang_changed:
            self.refresh_req = True
        self.last_sig = None

    @staticmethod
    def asset_sig():
        """头像图（面板素材\\任务栏 里的 PNG 和眼睛位置文件）的名字和修改时间：换了新头像（毛绒质感）时不用重启小窗。"""
        try:
            with os.scandir(ASSET_DIR) as it:
                return hash(tuple(sorted((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in it if f.name.endswith(('.png', '.json')))))
        except OSError:
            return None

    def read_data(self, d, now):
        """把面板数据整理成小窗要用的样子（界面线程只读这一份，整体替换）。"""
        members = roster(d.get('agents') if isinstance(d.get('agents'), list) and d.get('agents') else self.prefs_agents)
        agents = tuple(m['id'] for m in members)
        say = {}
        extra = {'starting': set(), 'quiet': {}, 'verify': {}}
        S, running, outcomes = stage(d, say, agents, now, extra)
        # 访客：writing 才流动（和别人干活时同一套样式）；out 只是静止的信封；late 不留位置；收回后下一次读就没有了
        guests = [g for g in read_guests(d, now) if g['id'] not in agents]
        for g in guests:
            members.append(guest_member(g['id'], {m['species'] for m in members}))
            S[g['id']], say[g['id']] = guest_state(g), g['topic']
        agents = tuple(m['id'] for m in members)
        names = dict(NAMES)
        names.update((m['id'], m['name']) for m in members)
        globals()['NAMES'] = names
        ag = as_dict(d.get('antigravity'))
        # 面板未开时摘要可能不再发布。每次轮询按墙钟判断，不改动缓存的原件。
        if finite_number(ag.get('start_until')) and now >= ag['start_until']:
            ag = dict(ag, starting=False, start_error=None)
            d = dict(d, antigravity=ag)
            running = [dict(j, ag_starting=False, progress='') if j.get('ag_starting') else j for j in running]
        # 旧摘要未保留收件人。在后台核对明确未读的终态，每个版本只缓存交付事件。
        previous = getattr(self, 'delivery_cache', {})
        cache = {}
        ledger = self.seen_store() if not PREVIEW else None
        for jid, job in outcomes.items():
            if not job.get('u'):
                # 首次回执早于刚刚续跑的终态时，旧发布者可能仍省略 u。
                if jid not in ((ledger or {}).get('ids') or {}) or has_receipt(job, ledger):
                    continue
            if result_delivery(job, now):
                continue
            version = result_version(job)
            if jid in previous and previous[jid][0] == version:
                delivery = previous[jid][1]
            else:
                if PREVIEW:
                    try:
                        raw = preview_request(f'/会商记录/{jid}/view.js').decode('utf-8-sig')
                        detail = json.loads(raw.split('] = ', 1)[1].strip().rstrip(';'))
                    except (OSError, HTTPException, ValueError, IndexError):
                        continue
                    if not isinstance(detail, dict) or detail.get('id') != jid:
                        continue
                else:
                    detail = record_json(jid, 'status.json')
                if (detail.get('state') != job['state'] or
                        detail.get('finished') and job.get('finished') and detail['finished'] != job['finished']):
                    continue
                delivery = result_delivery(dict(job, flow=detail.get('flow')), now)
            cache[jid] = (version, delivery)
            if delivery:
                outcomes[jid] = dict(job, delivery=delivery)
        self.delivery_cache = cache
        wins = quota_windows(d, now)
        q = quota_left(d, now, wins)
        today = time.strftime('%Y-%m-%d')
        n_today = d.get('today_count')
        if type(n_today) is not int:
            n_today = sum(str(j.get('started') or '').startswith(today) for j in (*running, *outcomes.values()))
        recent = sorted(outcomes.values(), key=lambda j: str(j.get('finished') or j.get('updated') or j.get('started') or ''), reverse=True)[:5]
        plans = {'claude': as_dict(d.get('claude_live')).get('plan'), 'codex': as_dict(d.get('codex_quota')).get('plan')}
        info = {'S': S, 'running': running, 'outcomes': outcomes, 'quota': q, 'today': n_today, 'say': say,
                'wins': wins, 'avail': backend_status(d), 'recent': recent,
                'models': d.get('defaults') if isinstance(d.get('defaults'), dict) else {}, 'plans': plans,
                'generated': d.get('generated'), 'read_at': now, 'agents': agents, 'members': {m['id']: m for m in members}, 'lang': LANG}
        if guests:
            info['guests'] = {g['id']: g for g in guests}
        info['returns'] = read_returns(d, now)
        if extra['quiet']:
            info['quiet'] = extra['quiet']
        if extra['verify']:
            info['verify'] = extra['verify']
        if 'antigravity' in S:
            if ag.get('starting') or 'antigravity' in extra['starting'] or any(j.get('ag_starting') for j in running):
                info['avail'].pop('antigravity', None)
                S['antigravity'] = 'wait'
                info['ag_start'] = say['antigravity'] = tr('say.starting')
            elif isinstance(ag.get('start_error'), str) and ag['start_error']:
                S['antigravity'] = 'error'
                code = ag.get('start_error_code')
                label = council.ag_start_message(code, ag.get('start_error_value'), LANG) if code else ''
                info['ag_start'] = say['antigravity'] = label or ag['start_error']
            elif ag.get('running') is False and PRI[S['antigravity']] <= PRI['done']:
                S['antigravity'] = 'off'
        if d.get('_index_retry'):
            info['_index_retry'] = d['_index_retry']
        if 'quota_view' in d:
            info['quota_view'] = d['quota_view']
        return info

    # ------------ 后台线程：读数据、找位置
    def poll_failed(self, elapsed=None):
        # 读一次失败（文件正好在被改写）不算故障：连续失败 3 次或持续 3 秒才进入出错状态，期间 1 秒重试。
        elapsed = time.monotonic() if elapsed is None else elapsed
        misses = self.__dict__.get('poll_misses', 0) + 1
        first = self.__dict__.get('poll_miss_since') if misses > 1 else None
        self.poll_misses, self.poll_miss_since = misses, elapsed if first is None else first
        if (misses >= POLL_MISS_COUNT or elapsed - self.poll_miss_since >= POLL_MISS_SECONDS) and not self.info.get('data_error'):
            self.info = dict(self.info, data_error=True)
        self.refreshed_at = 0.0

    def poll_data(self, now, refresh=False, elapsed=None):
        elapsed = now if elapsed is None else elapsed
        try:
            session = preview_session() if PREVIEW else None
            data, remote = read_panel_source()
            info = self.read_data(data, now)
            info['preview_http'] = remote
            info['live'] = read_live(info, now, self.__dict__.setdefault('topic_scan', {}), elapsed)
            if remote:
                info['preview_session'] = session if session and preview_session() == session else None
            self.poll_receipts(info, remote, elapsed)
            merge_live_roles(info, now)
        except (OSError, ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError,
                HTTPException, council.CouncilError):
            debug_log('读小窗快照')
            self.poll_failed(elapsed)
            return
        self.poll_misses = 0
        self.last_poll_at = elapsed
        self.info = info
        if refresh:
            self.refreshed_at = elapsed

    def poll_receipts(self, info, remote, now):
        if remote:
            previous = self.info or {}
            prior, session = previous.get('preview_session'), info.get('preview_session')
            if prior and session and prior != session:
                self.__dict__.pop('opened_results', None)
            # 每次成功响应都以本次服务的已读账本为准，重启期间即使错过断线也不会压住重新出现的未读。
            self.seen_local = frozenset()
        # 等面板成功打开对应结果、提交它自己的回执，再记录本次领取。
        opened = self.__dict__.setdefault('opened_results', {})
        for jid, (version, deadline) in list(opened.items()):
            job = info['outcomes'].get(jid)
            changed = job is not None and result_version(job) != version
            confirmed = job and (not job.get('u') if remote else has_receipt(job, self.seen_store()))
            if deadline < now or changed or confirmed and self.mark_read([jid], snapshot=info):
                if opened.get(jid) == (version, deadline):
                    opened.pop(jid, None)

    def worker(self):
        if getattr(self, 'demo_flow', False):
            return self.flow_demo_worker()
        last_slot = last_data = retry_config_at = -math.inf
        cfg_sig = -1
        last_assets, assets = -math.inf, None
        while not self.exiting:
            now = time.monotonic()
            sig = prefs_mtime(CFG_FILE), prefs_mtime(PLACE_FILE)
            if sig != cfg_sig or self.config_error and now >= retry_config_at:
                first = cfg_sig == -1
                cfg_sig = sig
                try:
                    p = load_prefs(strict=True)
                except (OSError, ValueError, TypeError, council.CouncilError):
                    debug_log('读小窗设置')
                    self.config_error = True
                    retry_config_at = now + 1
                else:
                    self.config_error = False
                    if not first and (p['size'], p['gap'], p['position']) != (self.size, self.gap, self.position):
                        self.preview_until = now + PREVIEW_HOLD
                        last_slot = -math.inf
                    self.mode, self.size, self.gap = p['mode'], p['size'], p['gap']
                    self.position, self.monitor, self.anchor, self.autohide = p['position'], p['monitor'], p['y'], p['autohide']
                    self.apply_look(p)
                    if self.mode == 'off':
                        self.quit_soon()
                        return
            if self.refresh_req or now - last_data >= (POLL_RETRY if self.__dict__.get('poll_misses') else poll_interval(self.info)):
                refresh = self.refresh_req
                self.refresh_req = False
                last_data = now
                previous = self.info
                self.poll_data(time.time(), refresh, now)
                if (getattr(self, 'hwnd', None) and self.interval >= 500 and
                        any(previous.get(k) != self.info.get(k) for k in ('running', 'outcomes', 'live', 'data_error', 'ag_start'))):
                    u32.PostMessageW(self.hwnd, WM_TIMER, 1, 0)
            if now - last_assets >= 60:
                a = self.asset_sig()
                if last_assets != -math.inf and a != assets:
                    self.assets_dirty = True
                last_assets, assets = now, a
            if now - last_slot >= (.1 if getattr(self, 'tray_moving', False) else 1.8):
                last_slot = now
                try:
                    previous_slot = getattr(self, 'slot', None)
                    self.slot = self.find_slot()
                    if self.slot != previous_slot and getattr(self, 'hwnd', None):
                        u32.PostMessageW(self.hwnd, WM_TIMER, 1, 0)
                except Exception:
                    pass
                try:
                    n = ctypes.c_int(0)
                    shell32.SHQueryUserNotificationState(ctypes.byref(n))
                    self.hide_for_fullscreen = fullscreen_on_slot(n.value, self.drag_slot or self.slot)
                except Exception:
                    self.hide_for_fullscreen = False
            delay = poll_interval(self.info) - (time.monotonic() - last_data)
            time.sleep(max(0.01, min(.1 if getattr(self, 'tray_moving', False) else 1.0, delay)))

    def quit_soon(self):
        self.exiting = True
        if self.hwnd:
            u32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)

    def flow_demo_worker(self):
        start = time.monotonic()
        while not self.exiting:
            now = time.time()
            self.slot = self.find_slot()
            self.info = demo_snapshot(now - (time.monotonic() - start), now)
            time.sleep(.4)

    def find_slot(self):
        """贴边：用保存的那块屏幕的工作区；任务栏：找任务栏上还空着的地方（左边到开始按钮之间，让开已经贴在上面的小部件）。"""
        self.tray_moving = False
        tray = u32.FindWindowW('Shell_TrayWnd', None)
        if not tray:
            return None
        if self.position in EDGES:
            mon = saved_monitor(tray, self.monitor)
            return dict(mon, edge=self.position, y=self.anchor) if mon else None
        if not u32.IsWindowVisible(tray):
            return None
        r = rect_of(tray)
        mon = monitor_info(u32.MonitorFromWindow(tray, 1))
        if not r or not mon:
            return None
        scale = mon['scale']
        ml, mt, mr, mb = mon['screen']
        sw = mr - ml
        visible_w = min(mr, r[2]) - max(ml, r[0])
        visible_h = min(mb, r[3]) - max(mt, r[1])
        if min(visible_w, visible_h) <= 8 * scale:   # 系统自动隐藏，贴屏幕只露一道细边
            return None
        if r[2] - r[0] < r[3] - r[1]:
            edge = 'left' if r[0] + r[2] < ml + mr else 'right'
        else:
            edge = 'top' if r[1] + r[3] < mt + mb else 'bottom'
        if edge != 'bottom' or visible_w < sw - 4:
            return dict(mon, edge=edge, y=self.anchor)
        tall = r[3] - r[1]
        if visible_h < tall:
            self.tray_moving = True
            ph = min(tall, round((SLOT + 8) * scale * self.size / 100))
            py = r[1] + (tall - ph) // 2
            if py < mt or py + ph > mb:
                return None
        st = u32.FindWindowExW(tray, None, 'Start', None)
        sr = rect_of(st) if st else None
        centered = reg_dword(r'Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced', 'TaskbarAl', 1) != 0
        if centered and sr and sr[0] > r[0] + 120 * scale:
            right = sr[0] - int(6 * scale)
            left = r[0] + int(10 * scale)
            if reg_dword(r'Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced', 'TaskbarDa', 0):   # 开着"小组件"（天气）：最左边让出来
                left += int(170 * scale)
            me = self.hwnd

            def cb(h, _):
                nonlocal left
                if h != tray and h != me and u32.IsWindowVisible(h):
                    q = rect_of(h)
                    if q and q[1] >= r[1] - 2 and q[3] <= r[3] + 2 and q[2] - q[0] < sw * 0.5 and q[0] < right and q[2] > r[0] and q[2] - q[0] > 8:
                        left = max(left, q[2] + int(6 * scale))
                return True
            u32.EnumWindows(ENUMPROC(cb), 0)
            return dict(mon, left=left, right=right, top=r[1], h=tall, tray=tray)
        tn = u32.FindWindowExW(tray, None, 'TrayNotifyWnd', None)   # 图标靠左对齐：放到右边通知区的左边
        nr = rect_of(tn) if tn else None
        band = u32.FindWindowExW(tray, None, 'ReBarWindow32', None)
        tasks = u32.FindWindowExW(band or tray, None, 'MSTaskSwWClass', None)
        task_rect = rect_of(tasks) if tasks else None
        if not nr or not task_rect or task_rect[2] >= nr[0]:
            return dict(mon, edge='bottom', y=self.anchor)
        return dict(mon, left=max(ml, task_rect[2] + int(6 * scale)), right=nr[0] - int(6 * scale),
                    top=r[1], h=tall, tray=tray, alignright=True)

    # ------------ 图片、字体、画布
    def bitmap(self, name, px, ph=None):
        """面板素材\\任务栏\\<name>.png 缩放成 px×ph（默认正方形；高质量双三次，只缩放这一次），之后原样贴上去，小图也清楚。
        没有这张图返回 None（新成员还没有头像、没有官方图标时）。"""
        ph = ph or px
        key = (name, px, ph)
        b = self.bitmaps.get(key)
        if b is None:
            if len(self.bitmaps) > 96:   # 换了屏幕或缩放：旧尺寸的都扔掉
                self.drop_bitmaps()
            b = self.bitmaps[key] = self.load_scaled(os.path.join(ASSET_DIR, name + '.png'), px, ph) or 0
        return b or None

    def drop_bitmaps(self):
        for old in self.bitmaps.values():
            if old:
                gdip.GdipDisposeImage(old)
        self.bitmaps.clear()

    def reload_assets(self):
        """头像图换了（A 重新渲染了毛绒小动物）：缩放好的图、可见范围、眼睛位置都重新来。"""
        self.assets_dirty = False
        self.drop_bitmaps()
        self.figures.clear()
        self.eyes = read_json(os.path.join(ASSET_DIR, '小家伙-眼睛.json'))
        self.drop_card_cache()
        self.last_sig = None

    def load_scaled(self, path, size, size_h=None):
        size_h = size_h or size
        src = VP()
        if not os.path.isfile(path) or gdip.GdipCreateBitmapFromFile(path, ctypes.byref(src)) != 0:
            return None
        w, h = W.UINT(), W.UINT()
        gdip.GdipGetImageWidth(src, ctypes.byref(w))
        gdip.GdipGetImageHeight(src, ctypes.byref(h))
        dst = VP()
        gdip.GdipCreateBitmapFromScan0(size, size_h, 0, PARGB, None, ctypes.byref(dst))
        g = VP()
        gdip.GdipGetImageGraphicsContext(dst, ctypes.byref(g))
        gdip.GdipSetInterpolationMode(g, 7)
        gdip.GdipSetPixelOffsetMode(g, 4)
        attr = VP()
        gdip.GdipCreateImageAttributes(ctypes.byref(attr))
        gdip.GdipSetImageAttributesWrapMode(attr, 3, 0, False)                  # 边缘取样时镜像，贴边的图标不会多一圈半透明
        gdip.GdipDrawImageRectRectI(g, src, 0, 0, size, size_h, 0, 0, w.value, h.value, 2, attr, None, None)
        gdip.GdipDisposeImageAttributes(attr)
        gdip.GdipDeleteGraphics(g)
        gdip.GdipDisposeImage(src)
        return dst

    def figure_box(self, sprite):
        """某种小动物几张图合起来看得见的范围（原图像素）和原图大小：按它居中、缩放，换表情时身子不会跳。
        返回 (x0, y0, x1, y1, 原图宽, 原图高)；一张图都没有时返回 None。"""
        if sprite in self.figures:
            return self.figures[sprite]
        boxes, size = [], None
        for v in FACES:
            path = os.path.join(ASSET_DIR, f'小家伙-{sprite}-{v}.png')
            b = alpha_bbox(path) if os.path.isfile(path) else None
            if b:
                boxes.append(b[:4])
                size = size or b[4:]
        box = self.figures[sprite] = ((min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)) + size
                                      if boxes else None)
        return box

    def ensure_surface(self, w, h):
        if self.dib and w == self.w and h == self.h:
            return
        dib, bits, old = select_dib(self.mem, w, h)
        if self.gfx:
            gdip.GdipDeleteGraphics(self.gfx)
            gdip.GdipDisposeImage(self.bmp)
        if self.dib:
            g32.DeleteObject(self.dib)
        else:
            self.old = old
        self.dib = dib
        self.bmp = VP()
        gdip.GdipCreateBitmapFromScan0(w, h, w * 4, PARGB, bits, ctypes.byref(self.bmp))
        self.gfx = VP()
        gdip.GdipGetImageGraphicsContext(self.bmp, ctypes.byref(self.gfx))
        gdip.GdipSetInterpolationMode(self.gfx, 7)
        gdip.GdipSetPixelOffsetMode(self.gfx, 4)
        gdip.GdipSetSmoothingMode(self.gfx, 4)
        gdip.GdipSetTextRenderingHint(self.gfx, 4)            # 灰阶抗锯齿（对齐像素的 GridFit 会把小字号里的空格挤没）
        self.w, self.h = w, h     # 合成用默认的 sRGB 混合：HighQuality 会按线性光混合，半透明的灰全都偏亮

    def family(self, face, bold=False):
        """(字体家族, 字形样式)：按 FONT_FACES 的顺序用第一套装了的；粗体有单独一套字体（KoPub）时用那一套的常规字形。"""
        face = LANG if face == 'ui' else face
        k = (face, bool(bold))
        got = self.families.get(k)
        if got is None:
            fam, chosen = VP(), None
            for name in FONT_FACES.get(face) or FONT_FACES['zh']:
                if gdip.GdipCreateFontFamilyFromName(name, None, ctypes.byref(fam)) == 0:
                    chosen = name
                    break
            style = 1 if bold else 0
            if bold and chosen in BOLD_FAMILY:
                heavy = VP()
                if gdip.GdipCreateFontFamilyFromName(BOLD_FAMILY[chosen], None, ctypes.byref(heavy)) == 0:
                    gdip.GdipDeleteFontFamily(fam)
                    fam, style = heavy, 0
            got = self.families[k] = (fam, style)
        return got

    def font(self, size, face='ui', bold=False):
        face = LANG if face == 'ui' else face
        k = (face, round(size * 4) / 4, bold)
        f = self.fonts.get(k)
        if not f:
            f = VP()
            fam, style = self.family(face, bold)
            gdip.GdipCreateFont(fam, F(k[1]), style, 2, ctypes.byref(f))
            self.fonts[k] = f
        return f

    def ascent(self, face, bold=False):
        """字体的上升高度占字号的比例：几种字体混排时按它对齐基线。"""
        face = LANG if face == 'ui' else face
        k = (face, bold)
        v = self.ascents.get(k)
        if v is None:
            em, a = ctypes.c_uint16(), ctypes.c_uint16()
            fam, style = self.family(face, bold)
            gdip.GdipGetEmHeight(fam, style, ctypes.byref(em))
            gdip.GdipGetCellAscent(fam, style, ctypes.byref(a))
            v = self.ascents[k] = a.value / em.value if em.value else 0.9
        return v

    def measure(self, s, size, face='ui', bold=False):
        """一行字有多宽（像素）。还没有画布时（只算布局）按字数估计。"""
        g = self.mgfx or self.gfx
        cache = self.__dict__.setdefault('mcache', {})
        face, bold = self.pick_face(face, s, bold)
        engine = text_engine()
        k = (s, round(size * 4) / 4, face, bold, bool(g), bool(engine))
        v = cache.get(k)
        if v is not None:
            return v
        if engine:
            v = engine.measure(s, size, face, bold)
        if v is None:
            if g:
                out = RectF()
                gdip.GdipMeasureString(g, s, -1, self.font(size, face, bold), ctypes.byref(RectF(0, 0, 4000, 400)), self.fmt, ctypes.byref(out), None, None)
                v = out.Width
            else:
                v = sum(size * (1.0 if ord(c) >= 0x2E80 else 0.56) for c in s)
        if len(cache) >= 600:
            cache.clear()
        cache[k] = v
        return v

    @staticmethod
    def pick_face(face, s, bold=False):
        """按这串字挑真正用的字体（见 face_for）；成员名、百分比用的半粗 Segoe 换成中韩字体时改用粗体，分量差不多。"""
        real = face_for(face, s)
        return real, (bold or (face == 'numb' and real != 'numb'))

    # ------------ 现在该显示什么
    def update_results(self, info, now, store=...):
        if info.get('loading') or info.get('data_error'):
            return
        outcomes = info['outcomes']
        active = {j['id']: j for j in info['running']}
        scan = info.get('read_at', self.wall_time(now))
        previous_scan = getattr(self, 'result_scan_at', scan)
        self.result_scan_at = scan
        known = getattr(self, 'terminal_states', None)
        if known is None:
            self.result_baseline_at = scan
            self.terminal_states = {jid: (result_version(j), now) for jid, j in outcomes.items()}
            self.tracked = active
            return
        if active and any(j['id'] in active for j in self.results):
            self.keep_results([j for j in self.results if j['id'] not in active], now, resumed=True)
        # 读取成功只界定断线时段。摘要可能不变或乱序发布，按结果自己的时间和版本补报，
        # 平时最多回看 20 秒，不越过启动快照；系统时钟回拨时重置起点。
        self.result_baseline_at = min(self.result_baseline_at, scan)
        since = min(previous_scan, max(self.result_baseline_at, scan - 20))
        # 摘要边缘的记录可以短暂消失。只保留当前摘要及最近 20 秒的 ID。
        known = self.terminal_states = {jid: entry for jid, entry in known.items()
                                        if jid not in active and (jid in outcomes or now - entry[1] <= 20)}
        changes = []
        for jid, j in outcomes.items():
            old = known.get(jid)
            version = result_version(j)
            known[jid] = (version, now)
            if old and old[0] == version:
                continue
            result_at = live_time(j.get('result_at'))
            ended = result_at or parse_time(j.get('finished') or j.get('updated'))
            if jid in self.tracked or old or (ended is not None and ended >= (since if result_at else math.floor(since))):
                changes.append(j)
        changes.extend(dict(j, state='unknown') for jid, j in self.tracked.items()
                       if jid not in active and jid not in outcomes)
        self.tracked = active
        if not changes:
            return
        if store is ...:
            store = self.seen_store()
        current = {j['id']: j for j in self.results} if (now < self.done_until or self.reading_notice() or getattr(self, 'notice_queue', ())
                                                          or (self.toast or {}).get('deferred')) else {}
        pending = []
        for j in changes:
            jid = j['id']
            known[jid] = (result_version(j), now)
            if not self.is_seen(jid, store, j):
                if jid not in current:
                    pending.append(jid)
                current[jid] = j
        if current:
            self.results = list(current.values())
            previous = self.toast.get('id') if self.toast and (self.toast['until'] > now or self.reading_notice() or self.toast.get('deferred')) else None
            order = [j['id'] for j in sorted(self.results, key=lambda j: RESULT_WORDS.index(j['state']))]
            queue = [jid for jid in getattr(self, 'notice_queue', ()) if jid in current]
            queue.extend(jid for jid in order if jid in pending and jid not in queue)
            if self.toast and self.toast.get('ret') and (now < self.toast['until'] or self.reading_notice() or self.toast.get('deferred')):
                self.notice_queue = queue     # 「Muse 带回了」还没走完：会商的结果排在它后面，不顶掉它
                self.update_badges()
                return
            if previous in current and queue and not self.reading_notice() and RESULT_WORDS.index(current[queue[0]]['state']) < RESULT_WORDS.index(current[previous]['state']):
                if previous not in queue:
                    queue.append(previous)
                previous = None
            if not pending and previous not in current:    # 没有新的没看过的结果（只是已看过的又变了）：不再弹一次提示条、不重播庆祝
                self.update_badges()
                return
            first = previous if previous in current else queue.pop(0) if queue else order[0]
            self.notice_queue = [jid for jid in queue if jid != first]
            self.announce(now, fresh=first != previous, jid=first)

    # ------------ 已读：一处看过，小窗也安静
    def seen_store(self):
        """已读存储（council.read_seen，按文件签名缓存，便宜）；试用版、读不到、还没有这个接口：None。"""
        read = None if PREVIEW else getattr(council, 'read_seen', None)
        if not callable(read):
            return None
        try:
            v = read()
        except Exception:
            return None
        return v if isinstance(v, dict) else None

    def is_seen(self, jid, store, job=None):
        job = job or self.info.get('outcomes', {}).get(jid)
        if not job:
            return False
        if PREVIEW:
            return (self.info.get('preview_http') and not job.get('u')) or (jid, result_version(job)) in self.seen_local
        return has_receipt(job, store)

    def unread_now(self, now, force=False):
        """新快照和主动签收立即更新；静态画面只低频检查账本是否更换。"""
        outcomes = self.info.get('outcomes', {})
        previous = getattr(self, 'unread_outcomes', None)
        if not force and outcomes is previous and now - self.unread_at < .4:
            return self.unread
        self.unread_at = now
        store = self.seen_store()
        # 正式 read_seen 按落盘签名替换整个只读对象。内存账本也可原位增加签收。
        sig = ((store or {}).get('since'), len((store or {}).get('ids') or {}), self.seen_local, PREVIEW)
        self.unread_outcomes = outcomes
        if (not force and sig == self.unread_sig and store is getattr(self, 'unread_store', None)
                and (outcomes is previous or outcomes == previous)):
            return self.unread
        self.unread_sig, self.unread_store = sig, store
        judge = None if PREVIEW else getattr(council, 'is_unread', None)
        known = {(u['id'], u.get('version')): u for u in self.unread}
        unread = []
        wall = self.wall_time(self.info.get('read_at', now))
        for job in outcomes.values():
            jid, version = job['id'], result_version(job)
            if (jid, version) in self.seen_local:
                continue
            try:
                if PREVIEW:
                    new = job.get('u')
                elif store is not None and callable(judge):
                    new = judge(job, store)
                else:
                    new = False
            except Exception:
                new = False
            if new:
                delivery = result_delivery(job, wall)
                previous_item = known.get((jid, version), {})
                recipient = (delivery or as_dict(job.get('delivery'))).get('to')
                to_user = recipient == 'user' if recipient else previous_item.get('to_user', False)
                to_ai = recipient != 'user' if recipient else previous_item.get('to_ai', False)
                alert = job['state'] in ALERTS
                if alert and not (to_user or to_ai):   # 进程退出等情况没有交付事件，仍由提问方签收
                    to_ai = ask_parties(job)[0] != 'user'
                unread.append((str(job.get('finished') or job.get('updated') or job.get('started') or ''),
                               {'id': jid, 'engine': result_author(job), 'title': job_title(job), 'version': version,
                                'to_user': to_user, 'to_ai': to_ai, 'alert': alert}))
        unread.sort(key=lambda row: row[0], reverse=True)
        self.unread = tuple(item for _, item in unread)
        return self.unread

    def user_unread_ids(self):
        return tuple(j['id'] for j in self.unread if j.get('to_user') or j.get('alert'))

    def reading_notice(self):
        return self.zone == 'toast' or (getattr(self, 'press', None) or {}).get('zone') == 'toast'

    def reading_details(self):
        return bool(getattr(self, 'card_on', False) or (getattr(self, 'peek_on', False) and self.zone)
                    or self.zone in ('peek', 'card', 'bridge', 'envelope')
                    or (self.zone or '').startswith('card:'))

    def drop_seen(self, now, store=...):
        """提示条、笑脸正显示着的结果被看过了（面板里打开了、AI 拿到了）：提示条马上开始淡出，都看过了就提前结束完成标记。"""
        if self.reading_notice() or not (self.results or self.toast):
            return
        if store is ...:
            store = self.seen_store()
        keep = [j for j in self.results if not self.is_seen(j['id'], store)]
        if len(keep) == len(self.results) and not (self.toast and self.is_seen(self.toast['id'], store)):
            return
        self.keep_results(keep, now)

    def keep_results(self, keep, now, resumed=False):
        """签收和续跑都撤下旧结果，保留同批其余任务的顺序和提示时间。"""
        self.results = keep
        if keep:
            ids = {j['id'] for j in keep}
            self.notice_queue = [jid for jid in getattr(self, 'notice_queue', ()) if jid in ids]
            jid = (self.toast or {}).get('id')
            if jid and jid not in ids:
                jid = self.notice_queue.pop(0) if self.notice_queue else None
                if not jid:
                    self.toast = None
            if jid:
                self.announce(now, fresh=False, jid=jid)
            else:
                self.update_badges()
            self.cheer = {e: v for e, v in self.cheer.items() if self.done_set.get(e) == v[1]}
            return
        self.done_set, self.done_until, self.cheer, self.notice_queue = {}, 0.0, {}, []
        if self.toast and self.toast.get('id'):
            if resumed:
                self.toast = None
                return
            self.toast['deferred'] = False
            self.toast['until'] = min(self.toast['until'], now)

    def mark_read(self, ids, snapshot=None):
        if getattr(self, 'demo_flow', False):
            return False
        jobs = (snapshot or self.info).get('outcomes', {})
        ids = list(dict.fromkeys(ids))
        if snapshot is None:   # “全部看过”仅补未确认项；打开面板后的领取仍需小窗自己的回执。
            store = self.seen_store()
            ids = [jid for jid in ids if not self.is_seen(jid, store, jobs.get(jid))]
        complete = True
        for start in range(0, len(ids), 500):
            if not self.mark_read_batch(ids[start:start+500], jobs, snapshot):
                complete = False
        self.unread_now(time.monotonic(), force=True)
        return complete

    def mark_read_batch(self, ids, jobs, snapshot):
        versions = {jid: jobs[jid]['result_version'] for jid in ids if jobs.get(jid, {}).get('result_version')}
        try:
            if PREVIEW:
                check_preview()
                payload = {'ids': list(ids), 'by': 'widget'}
                if versions:
                    payload['versions'] = versions
                reply = json.loads(preview_request('/api/seen', payload))
                if not reply.get('ok'):
                    return False
                confirmed = reply.get('confirmed')
                if not isinstance(confirmed, list):
                    if snapshot is not None and not versions:
                        confirmed = [jid for jid in ids if jobs.get(jid) and not jobs[jid].get('u')]
                    else:
                        data, _ = read_panel_source()
                        confirmed = [j['id'] for j in [*(data.get('jobs') or []), *(data.get('unread_jobs') or [])]
                                     if isinstance(j, dict) and j.get('id') in jobs and not j.get('u')
                                     and result_version(j) == result_version(jobs[j['id']])]
            else:
                if versions:
                    try:
                        ledger = council.mark_seen(list(ids), 'widget', versions=versions)
                    except TypeError:  # 旧接口只认编号，不能代签有版本的终态。
                        return False
                else:
                    ledger = council.mark_seen(list(ids), 'widget')
                confirmed = [jid for jid in ids if jobs.get(jid) and has_receipt(jobs[jid], ledger)]
        except (OSError, ValueError, AttributeError, HTTPException, council.CouncilError):
            debug_log('标记已读')
            return False
        applied = {(jid, result_version(jobs[jid])) for jid in ids if jid in confirmed and jid in jobs}
        if PREVIEW:
            self.seen_local = self.seen_local | applied
        return len(applied) == len(set(ids))

    def update_badges(self):
        """出错排在最前，不会被别的成功盖掉。"""
        self.results.sort(key=lambda j: RESULT_WORDS.index(j['state']))
        self.done_set = {}
        agents = self.agents
        for j in self.results:
            mark = j['state']
            for e in result_members(j):
                if e in agents:
                    self.done_set.setdefault(e, mark)

    def update_returns(self, info, now):
        """Muse 带回了（或没能收回）：弹一条提示条。第一次读到的不算（只记下），之后出现的新条目才弹。"""
        if info.get('data_error') or info.get('loading'):
            return
        rows = info.get('returns') or ()
        known = getattr(self, 'returns_known', None)
        self.returns_known = {r['id'] for r in rows} | (known or set())
        if known is None:
            return
        fresh = sorted((r for r in rows if r['id'] not in known), key=lambda r: r['t'])
        if fresh:
            self.return_queue = [*getattr(self, 'return_queue', ()), *fresh][-5:]

    def pump_returns(self, now):
        queue = getattr(self, 'return_queue', None)
        if not queue or getattr(self, 'notice_queue', None):
            return
        if self.toast and (now < self.toast['until'] or self.toast.get('deferred') or self.reading_notice()):
            return
        self.announce_return(queue.pop(0), now)

    def announce_return(self, r, now):
        fail = bool(r.get('fail'))
        status = tr('toast.return_failed' if fail else 'toast.returned')
        title = ' · '.join(filter(None, (status, r.get('topic'))))
        self.toast = {'deferred': self.reading_details(), 'title': title, 'text': title, 'status': status, 'state': 'error' if fail else 'done', 'more': 1,
                      'tone': 'bad' if fail else 'ok', 'engine': r['from'], 'anchor': r['to'] if r.get('to') in self.agents else None, 'id': '',
                      'target': '#thread=' + quote(r['key'], safe=''), 'ret': r['id'], 'until': now + TOAST_HOLD}
        self.last_sig = None

    def mark_return(self, rid):
        """点开了「Muse 带回了」：把这条带回按编号标为已读（本机、不阻塞界面）。"""
        def run():
            try:
                if PREVIEW:
                    check_preview()
                    preview_request('/api/seen', {'ids': [rid], 'by': 'widget'})
                else:
                    council.mark_seen([rid], 'widget')
            except Exception:
                debug_log('标记带回已读')
        threading.Thread(target=run, daemon=True).start()

    def announce(self, now, fresh, jid=None):
        self.update_badges()
        agents = self.agents
        first = next((j for j in self.results if j['id'] == jid), self.results[0])
        more = tr('toast.more', n=len(self.results)) if len(self.results) > 1 else ''
        status = tr('toast.' + first['state']) + more
        fresh = fresh or bool(self.toast and self.toast.get('id') != first['id'])
        until = now + TOAST_HOLD if fresh or not self.toast else self.toast['until']
        deferred = self.reading_details() or (not fresh and (self.toast or {}).get('deferred', False))
        self.toast = {'deferred': deferred, 'title': job_title(first), 'text': f'{status} · {job_title(first) or tr("toast.open")}', 'status': status, 'state': first['state'], 'more': len(self.results),
                      'tone': 'ok' if first['state'] in ('done', 'stopped') else 'bad' if first['state'] in ALERTS else 'wait',   # 自己按的停止不染色，靠虚线圆和文字
                      'engine': result_author(first), 'anchor': lead_engine(first, agents), 'id': first['id'], 'until': until}
        if fresh:
            self.done_until = now + DONE_HOLD
            self.cheer = {e: (now, mark) for e, mark in self.done_set.items() if mark in ('done', 'error')}

    def wanted(self, now):
        """(是否显示, 每个角色的状态)"""
        info = self.info
        S = dict(info['S'])
        running = [] if info.get('data_error') else info['running']
        busy = bool(running or self.ag_start_label('antigravity') or (info.get('guests') and not info.get('data_error')))
        self.unread_now(now)
        store = getattr(self, 'unread_store', None)
        if self.results and now >= self.done_until and not (self.reading_notice() or getattr(self, 'notice_queue', ())
                or self.toast and (self.toast.get('deferred') or now < self.toast['until'])):
            self.results, self.done_set, self.cheer = [], {}, {}
        if info is not self.seen_info:
            if busy:
                self.idle_since = getattr(self, 'last_poll_at', now)
            self.update_results(info, now, store)
            self.update_returns(info, now)
            self.seen_info = info
        self.pump_returns(now)
        self.drop_seen(now, store)
        queue = getattr(self, 'notice_queue', None)
        if self.toast and self.toast.get('deferred') and not self.reading_details():
            self.toast.update(deferred=False, until=now + TOAST_HOLD)
        if queue and self.toast and not self.reading_notice() and not self.toast.get('deferred') and now >= self.toast['until']:
            while queue:
                jid = queue.pop(0)
                if any(j['id'] == jid for j in self.results):
                    self.announce(now, fresh=True, jid=jid)
                    break
        if now < self.done_until:
            for e, st in self.done_set.items():
                if e in S and PRI[S[e]] <= PRI['done'] and not self.ag_start_label(e):
                    S[e] = st
        elif not running and time.localtime(self.wall_time(now)).tm_hour < 7:
            for e in S:
                if S[e] == 'idle':
                    S[e] = 'sleep'
        toast = bool(self.toast and (now < self.toast['until'] or self.toast.get('deferred')))
        # 数据一直读不到时，出错提示也只撑到空闲退出时间，之后照常退出。
        broken = (info.get('data_error') or self.config_error) and now - self.idle_since <= IDLE_EXIT
        show = (busy or broken or toast or now < self.done_until or self.mode == 'always'
                or now < self.preview_until or bool(self.press) or bool(self.user_unread_ids()))
        if self.hide_for_fullscreen or self.mode == 'off' or not self.slot:
            show = False
        return show, ({e: 'unavailable' for e in S} if info.get('data_error') else S)

    def dismiss(self):
        self.done_until = 0.0
        self.toast = None
        self.notice_queue = []
        self.idle_since = time.monotonic()

    def summary(self, now):
        """卡片和提示条上的字：标题、副标题。"""
        info = self.info
        run = info['running']
        if info.get('data_error'):
            return tr('data.failed'), self.data_status()
        if now < getattr(self, 'drag_error_until', 0):
            return tr('summary.drag_failed'), tr('summary.drag_again')
        if run:
            r = sorted(run, key=lambda j: (j.get('state') == 'queued', str(j.get('started') or '')))[0]
            more = tr('summary.more', n=len(run) - 1) if len(run) > 1 else ''
            return job_title(r) or tr('summary.running'), job_line(r, self.wall_time(now)) + more
        if self.results and now < self.done_until:
            r = self.results[0]
            return job_title(r) or tr('summary.ended'), tr('summary.see', word=result_word(r['state']))
        if self.unread and self.mode == 'always':
            return tr('summary.idle'), (tr('unread.one') if len(self.unread) == 1 else tr('unread.n', n=len(self.unread))) + tr('summary.unread_open')
        n = info.get('today') or 0
        return tr('summary.idle'), self.today_text(n) + tr('summary.studio')

    @staticmethod
    def today_text(n):
        return tr('today.n', n=n) if n else tr('today.none')

    def data_status(self):
        stamp = self.info.get('read_at')
        return tr('data.last', t=time.strftime('%H:%M:%S', time.localtime(stamp))) if stamp else tr('data.failed')

    def ring_windows(self, e):
        rows = (self.info.get('wins') or {}).get(e) or []
        if 'quota_view' in self.info and len(rows) > 4:
            main = primary_window(e, rows)
            if main not in rows[:4]:
                return rows[:3] + [main]
        return rows[:4]

    def ag_start_label(self, e):
        if e == 'antigravity' and not self.info.get('data_error'):
            return self.info.get('ag_start')

    def strip_label(self, e):
        """新鲜活动、已知的工作阶段、空闲额度共用同一列。"""
        if self.info.get('data_error'):
            return '–', None
        st = (self.info.get('S') or {}).get(e)
        if self.ag_start_label(e):
            return (tr('strip.starting'), 'ink') if st == 'wait' else (state_word('error'), 'bad')
        if e in self.activities:
            return strip_activity(self.activities[e]), 'ink'
        if st == 'verify':          # 放大镜在头像上，这里写核对到第几个：3/9
            return (self.info.get('verify') or {}).get(e) or tr('strip.review'), 'ink'
        if st in ('sent', 'fail'):
            return tr('strip.' + st), 'ink'
        if st == 'out':             # 交出去了：已经过了多久（静止的信封，不动）
            g = (self.info.get('guests') or {}).get(e) or {}
            return (span_text(self.wall_time(time.time()) - g['since']) if g.get('since') else state_word('out')), 'ink'
        if st == 'wait' and is_queue_word((self.info.get('say') or {}).get(e, '')):
            return tr('say.queued'), 'ink'
        if st in (*WORKING, 'wait'):
            return tr('strip.' + st) if st in WORKING else state_word(st), 'ink'
        rows = self.ring_windows(e)
        if 'quota_view' in self.info:
            main = primary_window(e, rows)
            if not main:
                return '--', None
            return ('≈' if main['historical'] else '') + f"{main['left']}%", None if main['historical'] else level(main['used'])
        vals = [w['used'] for w in rows if isinstance(w.get('used'), (int, float))]
        if not vals:
            return (tr('win.old') if any(w.get('old_used') is not None for w in rows) else '--'), None
        u = max(vals)
        return f'{u}%', level(u)

    def peek_runs(self, e, S):
        """悬停那一行要说的话：[(种类, 文字, 值)]，颜色画的时候按主题定。"""
        runs = [('name', self.member(e)['name'], None)]
        st = S.get(e, 'idle')
        if label := self.ag_start_label(e):
            return ([] if label.startswith('Antigravity') else runs) + [('word', label, st)]
        if e in self.activities:
            k = self.activities[e]
            runs.append(('word', tr('live.' + k), st))
            row = getattr(getattr(self, 'live_activity', None), 'by_member', {}).get(e)
            if row and row[0] == k and row[2]:
                runs.append(('object', row[2], None))
            return runs
        active = getattr(getattr(self, 'flights', None), 'active', {})
        for (src, dst), flight in reversed(active.items()):
            k = flight['event']['k']
            if (k in ('answer', 'fetched') and e == dst) or (k == 'error' and e == src):
                return runs + [('word', tr('live.' + k), st)]
        if st not in ('idle', 'sleep', 'off'):
            detail = (self.info.get('say') or {}).get(e)
            if st == 'wait' and detail:
                return runs + [('word', detail, st)]
            runs.append(('word', state_word(st), st))
            if st in (*WORKING, 'verify') and detail and detail != state_word(st):
                runs.append(('object', detail, None))
            if st == 'out' and (g := (self.info.get('guests') or {}).get(e)):
                runs.append(('object', span_text(self.wall_time(time.time()) - g['since']), None))
            if q := (self.info.get('quiet') or {}).get(e):
                runs.append(('object', tr('quiet', t=span_text(q)), None))
            return runs
        wins = self.ring_windows(e)
        if 'quota_view' in self.info:
            rows = (self.info.get('wins') or {}).get(e) or []
            notes = [('note', quota_history(w) if w['historical'] else w['short'] + ' ' + tr('win.left', n=w['left']), None) for w in rows]
            if text := self.pace_note(e):
                notes.append(('note', text, None))
            return runs + (notes or [('note', tr('peek.no_quota'), None)])
        why = (self.info.get('avail') or {}).get(e)
        if any('old_used' in w for w in wins):
            for row in wins:
                runs.append(('note', quota_history(row), None))
        elif why and not any(w['used'] is not None for w in wins):
            runs.append(('note', tr('peek.signin') if e == 'claude' else tr('peek.app_stuck' if why == tr('avail.ag_stuck') else 'peek.app_off'), None))
        else:
            runs += [('pair', w['short'], w['used']) for w in wins] or [('note', tr('peek.no_quota'), None)]
        return runs

    def fit_runs(self, runs, sc, limit):
        """悬停那一行太宽（旧读数带着日期和原因）：把最长的一段文字用省略号收短，直到不超过屏幕里放得下的宽度。"""
        runs = list(runs)
        f = PEEK_FONT * sc
        while runs:
            over = self.runs_width(runs, sc) - limit
            if over <= 0:
                break
            texts = [i for i, r in enumerate(runs) if r[0] in ('note', 'object', 'word') and r[1] != '…']
            if not texts:
                texts = [i for i, r in enumerate(runs) if r[0] == 'name' and r[1] != '…']
            if not texts:
                runs.pop()  # 连分隔符和省略号都放不下
                continue
            i = max(texts, key=lambda k: self.measure(runs[k][1], f))
            kind, text, val = runs[i]
            target = max(1.0, self.measure(text, f) - over)
            text = text.rstrip('…')
            lo, hi = 0, max(0, len(text) - 1)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if self.measure(text[:mid].rstrip() + '…', f) <= target:
                    lo = mid
                else:
                    hi = mid - 1
            runs[i] = (kind, text[:lo].rstrip() + '…', val)
        return runs

    def runs_width(self, runs, sc):
        f, gap, sep = PEEK_FONT * sc, 5 * sc, 17 * sc
        w = 0.0
        for kind, text, val in runs:
            if kind == 'pair':
                w += self.measure(text, f) + gap + self.measure('--' if val is None else f'{val}%', f, 'numb')
            else:
                w += self.measure(text, f)
        return math.ceil(w + sep * max(0, len(runs) - 1))

    def toast_parts(self, sc, available=None):
        t = self.toast or {}
        anchor = t.get('anchor') or t.get('engine')
        e = anchor if anchor in self.agents else self.agents[0]
        title = t.get('title')
        if not title and t.get('state') in RESULT_WORDS:
            total = t.get('more') or 0
            title = tr('toast.' + t['state']) + (tr('toast.more', n=total) if total > 1 else '')
        title = title or t.get('status') or t.get('text') or ''
        # 头像和结果图形固定，单行题名使用剩余宽度；只有可打开的记录留箭头。
        fixed = (12 + (22 if t.get('engine') else 0) + 17 + (17 if t.get('id') or t.get('target') else 0) + 8) * sc
        limit = min(340 * sc, available if available is not None else 340 * sc)
        width = max(0, min(self.measure(title, PEEK_FONT * sc) + 2 * sc, limit - fixed))
        return e, title, width, math.ceil(min(limit, fixed + width))

    # ------------ 布局
    def metrics(self, sc):
        """简洁模式的各个尺寸（像素）：图标位 22、图标和数字隔 5、两行隔 10、四周留 5/10/7……都乘上缩放。"""
        r = lambda v: max(1, round(v * sc))
        return {'mark': r(SLOT), 'font': STRIP_FONT * sc, 'lgap': r(5), 'gap': r(10 * self.gap / 100), 'left': r(5), 'right': r(10), 'padv': r(7), 'padh': r(4),
                'radius': r(16), 'line': r(LINE_H), 'cgap': r(6), 'pad': r(12)}

    @staticmethod
    def strip_face(word, across):
        return 'strip_en' if not across and LANG == 'en' and word.isascii() and word.isalpha() else 'num'

    def strip_size(self, sc, across, compact=False):
        """胶囊有多宽多高，以及每位数字的宽度。成员 1–8 位：竖排一位一行（越多越长），横排一位一格（越多越宽）。
        compact：任务栏上放不下时只留图标和额度环、不写百分比（环本身就是用量）。"""
        m = self.metrics(sc)
        agents = self.agents
        n = len(agents)
        labels = [self.strip_label(e) for e in agents]
        # 活动与百分比占同一列，文字切换时不移动旁边正在接信的头像。
        words = ([strip_activity(k) for k in ACTIVITY_WORDS] +
                 [tr('strip.' + st) for st in WORKING] + [tr('strip.starting'), state_word('error'), state_word('wait'), tr('strip.sent'), tr('strip.fail'),
                 tr('say.queued'), tr('win.old'), '≈100%'])
        reserve = math.ceil(max(self.measure(word, m['font'], self.strip_face(word, across)) for word in words)) if not compact else 0
        lgap = 0 if compact else m['lgap']
        right = m['left'] if compact else m['right']
        if not across and not compact:
            right = math.ceil(8 * sc)
        lw = [reserve] * n
        if across:
            pw = m['left'] + sum(m['mark'] + lgap + w for w in lw) + m['gap'] * (n - 1) + right
            ph = round((SLOT + 8) * sc)
        else:
            pw = m['left'] + m['mark'] + lgap + max(lw) + right
            ph = m['padv'] * 2 + m['mark'] * n + m['gap'] * (n - 1)
        return pw, ph, dict(m, lgap=lgap, right=right, compact=compact), labels, lw

    def mail_state(self, now, mail_ids):
        visible_notice = self.toast and not self.toast.get('deferred') and (now < self.toast.get('until', 0) or self.toast_a > .01)
        notice_id = self.toast.get('id') if visible_notice else None
        mail = any(jid != notice_id for jid in mail_ids)
        only_mail = bool(mail and getattr(self, 'mode', None) == 'auto' and not self.info.get('running') and not self.info.get('ag_start')
                         and not visible_notice and now >= getattr(self, 'done_until', 0) and now >= getattr(self, 'preview_until', 0)
                         and not self.info.get('data_error') and not self.config_error and not getattr(getattr(self, 'flights', None), 'active', None))
        return mail, only_mail

    def pill_size(self, slot, now):
        """拖动和落位使用同一份胶囊尺寸，包括贴边收紧、信封和工作区缩放。"""
        edge = slot.get('edge')
        dpi = slot['scale']
        sc = dpi * self.size / 100
        if not edge:
            sc = min(sc, slot['h'] / (SLOT + 8))
        across = edge in ('top', 'bottom') or not edge
        # 贴边时存在感低一点：只留图标和额度环，不写百分比和状态词（指到哪位，旁边那一行照样写出具体数值）
        pw, ph, m, labels, lw = self.strip_size(sc, across, compact=bool(edge))
        mail, only_mail = self.mail_state(now, self.user_unread_ids())
        mail_size = round(26 * sc) if mail else 0
        if not edge and not only_mail and pw + mail_size > slot['right'] - slot['left']:      # 任务栏上空地不够（成员多）：先不写百分比
            pw, ph, m, labels, lw = self.strip_size(sc, across, compact=True)
        if only_mail:
            pw, ph = round(32 * sc), round(26 * sc)
        elif across:
            pw += mail_size
        else:
            ph += mail_size
        if edge and not only_mail:
            left, top, right, bottom = slot['work']
            margin = round(6 * dpi)
            fit_w, fit_h = right - left - 2 * margin, bottom - top - 2 * margin
            for _ in range(6):
                if pw <= fit_w and ph <= fit_h:
                    break
                sc *= max(.3, min(fit_w / max(1, pw), fit_h / max(1, ph))) * .97
                pw, ph, m, labels, lw = self.strip_size(sc, across, compact=True)
                mail_size = round(26 * sc) if mail else 0
                pw, ph = (pw + mail_size, ph) if across else (pw, ph + mail_size)
        return pw, ph, sc, m, labels, lw, mail_size, only_mail

    def layout(self, slot, now, S, with_card=True):
        """算出这一帧要画的东西在屏幕上的位置：胶囊、每位的图标位和数字、悬停那一行、提示条、卡片、自动隐藏的细条，以及整个窗口。"""
        edge, dpi = slot.get('edge'), slot['scale']
        across = edge in ('top', 'bottom') or not edge
        agents = self.agents
        pw, ph, sc, m, labels, lw, mail_size, only_mail = self.pill_size(slot, now)
        mark, margin = m['mark'], round(6 * dpi)
        if edge:
            work = slot['work']
            left, top, right, bottom = work
            along = slot.get('y', 0.5)
            if edge in ('left', 'right'):
                px = left + margin if edge == 'left' else right - margin - pw
                free = bottom - top - ph - 2 * margin
                py = top + margin + round(free * along) if free > 0 else top
            else:
                py = top + margin if edge == 'top' else bottom - margin - ph
                free = right - left - pw - 2 * margin
                px = left + margin + round(free * along) if free > 0 else left
        else:
            if pw > slot['right'] - slot['left']:
                # 图标排满仍放不下：临时贴在同屏工作区内；下次布局继续用原任务栏位置。
                work = slot.get('work')
                return self.layout(dict(slot, edge='bottom', y=.5), now, S, with_card=with_card) if work else None
            px = slot['right'] - pw if slot.get('alignright') else slot['left']   # 任务栏模式
            py = slot['top'] + (slot['h'] - ph) // 2
            screen = slot.get('screen')
            if screen and (py < screen[1] or py + ph > screen[3]):
                return None
            work = slot.get('work') or (min(0, slot['left']), 0, max(slot['right'], 1920), slot['top'])
        inward = {'left': (1, 0), 'right': (-1, 0), 'top': (0, 1), 'bottom': (0, -1)}.get(edge, (0, -1))
        L = {'sc': sc, 'dpi': dpi, 'edge': edge, 'across': across, 'm': m, 'labels': labels, 'work': work, 'margin': margin, 'inward': inward,
             'center': (px + pw / 2, py + ph / 2), 'shore': slot['top'] if not edge else None}   # 任务栏模式：弹出的东西要越过任务栏的上沿
        tuck = self.hide_k if (edge and self.autohide) else 0.0
        if tuck:                         # 自动隐藏：整条往屏幕边外面滑
            dist = (ph if across else pw) + margin + 2
            px -= round(inward[0] * dist * tuck)
            py -= round(inward[1] * dist * tuck)
        cells, rows, texts = [], [], []
        last = len(agents) - 1
        if across:
            x = px + m['left']
            for i, e in enumerate(agents):
                w = mark + m['lgap'] + lw[i]
                cells.append((x, py + m['padh'], mark))
                texts.append((x + mark + m['lgap'], py, lw[i], ph))
                x0 = px if i == 0 else x - m['gap'] // 2
                x1 = px + pw if i == last else x + w + m['gap'] - m['gap'] // 2
                rows.append((x0, py, x1 - x0, ph))
                x += w + m['gap']
        else:
            for i, e in enumerate(agents):
                y = py + m['padv'] + i * (mark + m['gap'])
                cells.append((px + m['left'], y, mark))
                texts.append((px + m['left'] + mark + m['lgap'], y, max(lw), mark))
                y0 = py if i == 0 else y - m['gap'] // 2
                y1 = py + ph if i == last else y + mark + m['gap'] - m['gap'] // 2
                rows.append((px, y0, pw, y1 - y0))
        radius = min(round(DOCK_RADIUS * dpi), min(pw, ph) / 2) if edge else min(m['radius'], min(pw, ph) / 2)
        L.update(pill=(px, py, pw, ph), cells=cells, rows=rows, texts=texts, radius=radius, agents=agents)
        # 悬停那一行、提示条：贴在那一位旁边，朝屏幕中间
        L['only_mail'] = only_mail
        if mail_size:
            L['mail_alert'] = any(j.get('alert') for j in self.unread)
            L['mail_count'] = len(self.user_unread_ids())
            if only_mail:
                L['envelope'] = L['pill']
            elif across:
                L['envelope'] = (px + pw - mail_size, py, mail_size, ph)
            else:
                L['envelope'] = (px, py + ph - mail_size, pw, mail_size)
        if self.peek_eng in agents and not only_mail:
            runs = self.peek_runs(self.peek_eng, S)
            room = (work[2] - work[0] - 2 * margin if across else
                    (work[2] - px - pw - margin if inward[0] > 0 else px - work[0] - margin)) - 2 * m['pad']
            runs = self.fit_runs(runs, sc, max(1, room))
            L['peek_runs'] = runs
            width = min(room, self.runs_width(runs, sc)) + 2 * m['pad']
            L['peek'] = self.beside(L, agents.index(self.peek_eng), max(1, width))
        if self.toast:
            available = work[2] - work[0] - 2 * margin if across else (
                work[2] - px - pw - margin if inward[0] > 0 else px - work[0] - margin)
            e, title, width, tw = self.toast_parts(sc, max(1, available))
            L['toast_parts'] = (e, title, width)
            L['toast'] = self.beside(L, agents.index(e), tw)
        if with_card:
            self.place_card(L, now, slot)
        # 自动隐藏后留在屏幕边的细条，和鼠标碰到它就滑出来的那一块
        if edge and self.autohide:
            long_, thick, deep = round(BAR_LONG * dpi), max(2, round(BAR_THICK * dpi)), round(14 * dpi)
            cx, cy = L['center']
            left, top, right, bottom = work
            extra = round(8 * dpi)
            if not across:
                long_ = min(long_, bottom - top)
                y = max(top, min(bottom - long_, round(cy - long_ / 2)))
                bx = left + round(2 * dpi) if edge == 'left' else right - round(2 * dpi) - thick
                L['bar'] = (bx, y, thick, long_)
                y0, y1 = max(top, y - extra), min(bottom, y + long_ + extra)
                L['bar_hit'] = (left if edge == 'left' else right - deep, y0, deep, y1 - y0)
            else:
                long_ = min(long_, right - left)
                x = max(left, min(right - long_, round(cx - long_ / 2)))
                by = top + round(2 * dpi) if edge == 'top' else bottom - round(2 * dpi) - thick
                L['bar'] = (x, by, long_, thick)
                x0, x1 = max(left, x - extra), min(right, x + long_ + extra)
                L['bar_hit'] = (x0, top if edge == 'top' else bottom - deep, x1 - x0, deep)
            if mail_size and tuck > .5:
                # 收起时信封占用原有 14 DIP 的热区，朝工作区凸出。
                hx, hy, hw, hh = L['bar_hit']
                length = min(long_, round((32 if L['mail_alert'] else 19) * dpi))
                offset = (long_ - length) // 2
                L['envelope'] = ((x + offset, hy, length, hh) if across else (hx, y + offset, hw, length))
        self.place_hint(L)
        # 整个窗口：包住这一帧要画的部分，四周留阴影；卡片按展开后的大小算，动画期间窗口不用每帧变大小
        sh = round(SHADOW * sc)
        grow = lambda r, g: (r[0] - g, r[1] - g, r[0] + r[2] + g, r[1] + r[3] + g)
        parts = [grow(L['hint'], sh)] if 'hint' in L else []
        if tuck < 0.999:
            parts.append(grow(L['pill'], sh if edge else 0))
        if self.peek_a > 0.01 and L.get('peek'):
            parts.append(grow(L['peek'][0], sh))
        if self.toast_a > 0.01 and L.get('toast'):
            parts.append(grow(L['toast'][0], sh))
        if self.card > 0.01:
            parts.append(grow(L['card'], sh))
            parts.append(grow(L['card_from'], sh))
        if L.get('bar') and tuck > 0.01:
            parts.append(grow(L['bar_hit'], 0))
        if not parts:
            parts.append(grow(L['pill'], 0))
        x0, y0 = min(p[0] for p in parts), min(p[1] for p in parts)
        x1, y1 = max(p[2] for p in parts), max(p[3] for p in parts)
        if edge:                         # 不越过这块屏幕的工作区（旁边的屏幕上不会冒出一截阴影）
            x0, y0, x1, y1 = max(x0, work[0]), max(y0, work[1]), min(x1, work[2]), min(y1, work[3])
        else:                            # 任务栏上只占胶囊本身，不挡任务栏上别的东西；左右和上边也不越出这块屏幕
            y1 = min(y1, py + ph)
            screen = slot.get('screen')
            if screen:
                x0, y0, x1 = max(x0, screen[0]), max(y0, screen[1]), min(x1, screen[2])
        L['win'] = (x0, y0, max(1, x1 - x0), max(1, y1 - y0))
        return L

    def place_hint(self, L):
        if self.zone == 'toast' and self.toast and (self.toast.get('id') or self.toast.get('target')) and self.toast_a > .5:
            anchor = L['toast'][1]
            title = L['toast_parts'][1]
            status = result_word(self.toast['state']) if self.toast.get('state') in RESULT_WORDS and not self.toast.get('target') else self.toast.get('status', '')
            labels = [title, status]
        elif self.zone == 'envelope' and L.get('envelope') and not getattr(self, 'card_on', False):
            anchor = L['envelope']
            labels = [tr('unread.review', n=len(self.user_unread_ids()))]
        else:
            return
        sc, margin = L['sc'], L['margin']
        wl, wt, wr, wb = L['work']
        limit = max(sc, min(360 * sc, wr - wl - 2 * margin - 20 * sc))
        lines, paragraphs = [], []
        for i, label in enumerate(labels):
            wrapped = wrap_label(label, lambda t: self.measure(t, PEEK_FONT * sc) <= limit)
            lines.extend(wrapped)
            paragraphs.extend([i] * len(wrapped))
        if not lines:
            return
        w = math.ceil(min(limit, max(self.measure(t, PEEK_FONT * sc) for t in lines)) + 20 * sc)
        h = math.ceil((8 + 16 * len(lines)) * sc)
        x, y, aw, ah = anchor
        if L['across']:
            x += (aw - w) / 2
            y = y + ah + margin if L['inward'][1] > 0 else min(y, L['shore'] or y) - h - margin
        else:
            x = x + aw + margin if L['inward'][0] > 0 else x - w - margin
            y += (ah - h) / 2
        L['hint'] = (round(max(wl+margin, min(wr-margin-w, x))), round(max(wt+margin, min(wb-margin-h, y))), w, h)
        L['hint_lines'], L['hint_paragraphs'], L['hint_zone'] = lines, paragraphs, self.zone

    def beside(self, L, i, w):
        """贴在第 i 家旁边、朝屏幕中间的一枚胶囊（悬停那一行、提示条）：(整个矩形, 露在外面的矩形)。
        竖排时它从胶囊后面伸出来（一半藏在胶囊底下，像胶囊长出一截）；横排时在胶囊上方或下方隔一点。"""
        px, py, pw, ph = L['pill']
        cx0, cy0, d = L['cells'][i]
        h = L['m']['line']
        wl, wt, wr, wb = L['work']
        if not L['across']:
            y = round(cy0 + d / 2 - h / 2)
            tuck = pw // 2
            if L['inward'][0] > 0:
                return (px + tuck, y, pw - tuck + w, h), (px + pw, y, w, h)
            return (px - w, y, w + pw - tuck, h), (px - w, y, w, h)
        x = round(cx0 + d / 2 - w / 2)
        x = max(wl + L['margin'], min(wr - L['margin'] - w, x))
        y = py + ph + L['m']['cgap'] if L['inward'][1] > 0 else (L['shore'] if L['shore'] is not None else py) - L['m']['cgap'] - h
        return (x, y, w, h), (x, y, w, h)

    # ------------ 卡片
    def card_sections(self):
        """先显示所指成员的会商。用户单击多个候选时只列这些题目。"""
        run = self.info.get('running') or []
        def priority(job):
            who = set(job.get('engines') or ())
            who.add(job.get('moderator_engine'))
            if job.get('kind') == 'ask':
                who.update(ask_parties(job))
            return bool(self.peek_eng and self.peek_eng not in who), job.get('state') == 'queued', str(job.get('started') or '')
        cur = min(run, key=priority, default=None)
        recent = list(self.info.get('recent') or [])
        activity = getattr(self, 'live_activity', None)
        history = getattr(activity, 'rows', {})
        if cur is None and self.info.get('guests') and not self.info.get('data_error'):
            pass                      # 只有访客在干活：标题写访客的话题，不拿上一场结束的会商充数
        elif cur is None:
            ended = self.info.get('outcomes') or {j['id']: j for j in recent}
            cur = max((ended[jid] for jid, rows in history.items() if rows and jid in ended),
                      key=lambda j: history[j['id']][-1][0], default=recent[0] if recent else None)
            if cur in recent:
                recent.remove(cur)
        return {'current': cur, 'timeline': history.get(cur['id'], ()) if cur else (),
                'topics': tuple(getattr(activity, 'topic_rows', {}).values()),
                'recent': recent[:2], 'dense': len(self.agents) >= DENSE_FROM, 'members': self.agents,
                'choices': getattr(self, 'choice_jobs', ())}

    def engine_rows(self, e):
        """卡片里这一位列几行额度：和圆环上的窗口一一对应（读不到写 --）；用不了又没有读数时只写一句原因。
        Roundbench 读不到额度的成员（以后接入的）写"读不到额度"。"""
        if label := self.ag_start_label(e):
            return [{'note': label}]
        if 'quota_view' in self.info:
            return (self.info.get('wins') or {}).get(e) or [{'note': tr('peek.no_quota')}]
        rows = self.ring_windows(e)
        why = (self.info.get('avail') or {}).get(e)
        if not rows or (why and not any(w['used'] is not None or 'old_used' in w for w in rows)):
            reading = e in ENGINES and not self.info.get('read_at')
            return [{'note': why or (tr('card.reading') if reading else tr('peek.no_quota'))}]
        return rows

    def card_height(self, sec):
        """成员额度展现在原行内；指针移动不会改变卡片尺寸。"""
        if sec.get('choices'):
            return 34 + 30 * len(sec['choices']) + (30 if sec.get('pages', 1) > 1 else 0)
        h = 16 + 25 + 20 + 10 + 8 + (DENSE_ROW if sec['dense'] else 40) * len(sec['members'])
        history_slots = sec.get('history_slots', max(0, len(sec['timeline']) - 1))
        if history_slots:
            h += 8 + 18 * history_slots
        if sec.get('topics'):
            h += 14 + 16 + 4 + 18 * len(sec['topics'])
        if sec['recent']:
            h += 14 + 16 + 4 + len(sec['recent']) * 24
        return h + 12 + 1 + 8 + 28 + 12

    def place_card(self, L, now, slot):
        """优先保留标题、阶段和正文字号；小屏收起明细和较早的行。"""
        px, py, pw, ph = L['pill']
        sc, m, margin = L['sc'], L['m'], L['margin']
        wl, wt, wr, wb = L['work']
        gap = m['cgap']
        previous = self.L or {}
        L['card_anchor'] = (dict(slot), sc, getattr(self, 'choice_jobs', ()), getattr(self, 'choice_page', 0))
        if (getattr(self, 'card_on', False) and self.card > .5 and self.zone and (self.zone.startswith('card') or self.zone == 'bridge')
                and previous.get('card_anchor') == L['card_anchor']):
            for key in ('card', 'card_sc', 'card_from'):
                L[key] = previous[key]
            sec = L['card_sec'] = dict(previous['card_sec'])
            jobs = dict(self.info.get('outcomes') or {})
            jobs.update((j['id'], j) for j in (*self.info.get('recent', ()), *self.info.get('running', ())))
            for key in ('choices', 'recent'):
                sec[key] = [jobs.get(j['id'], j) for j in sec[key]]
            if sec['current']:
                current = sec['current'] = jobs.get(sec['current']['id'], sec['current'])
                rows = self.live_activity.rows.get(current['id'], ())
                slots = sec.setdefault('history_slots', max(0, len(sec['timeline']) - 1))
                sec['timeline'] = rows[-(slots + 1):]
            x, y, w, h = L['card']
            if L['across']:
                top, bottom = (py+ph, y) if L['inward'][1] > 0 else (y+h, py)
                L['bridge'] = (x, top, w, max(0, bottom-top))
            else:
                left, right = (px+pw, x) if L['inward'][0] > 0 else (x+w, px)
                L['bridge'] = (left, y, max(0, right-left), h)
            return
        near = L['shore'] if L['shore'] is not None else py         # 朝上弹出时从哪条线往上算（任务栏模式是任务栏上沿）
        if not L['across']:
            avail_w = (wr - margin) - (px + pw + gap) if L['inward'][0] > 0 else (px - gap) - (wl + margin)
            avail_h = wb - wt - 2 * margin
        else:
            avail_w = wr - wl - 2 * margin
            avail_h = (wb - margin) - (py + ph + gap) if L['inward'][1] > 0 else (near - gap) - (wt + margin)
        sec = self.card_sections()
        csc = max(0.3, min(sc, avail_w / 350))
        if sec['choices']:
            cap = max(1, int((avail_h / csc - 64) / 30))
            pages = math.ceil(len(sec['choices']) / cap)
            page = max(0, min(getattr(self, 'choice_page', 0), pages - 1))
            sec.update(choices=sec['choices'][page*cap:(page+1)*cap], page=page, pages=pages)
        sec['quota_detail'] = self.card_height(sec) * csc <= avail_h
        while len(sec['timeline']) > 1 and self.card_height(sec) * csc > avail_h:
            sec['timeline'] = sec['timeline'][1:]
        while sec['topics'] and self.card_height(sec) * csc > avail_h:
            sec['topics'] = sec['topics'][1:]
        while sec['recent'] and self.card_height(sec) * csc > avail_h:
            sec['recent'].pop()
        if self.card_height(sec) * csc > avail_h:
            csc = max(0.3, avail_h / self.card_height(sec))
        cw, ch = round(min(avail_w, CARD_W * csc)), round(self.card_height(sec) * csc)
        cx, cy = L['center']
        if not L['across']:
            x = px + pw + gap if L['inward'][0] > 0 else px - gap - cw
            y = max(wt + margin, min(wb - margin - ch, round(cy - ch / 2)))
            bridge = (px + pw, y, gap, ch) if L['inward'][0] > 0 else (x + cw, y, gap, ch)
        else:
            x = max(wl + margin, min(wr - margin - cw, round(cx - cw / 2)))
            y = py + ph + gap if L['inward'][1] > 0 else near - gap - ch
            bridge = (x, py + ph, cw, gap) if L['inward'][1] > 0 else (x, y + ch, cw, py - y - ch)
        L.update(card=(x, y, cw, ch), card_sc=csc, card_sec=sec, bridge=bridge)
        L['card_from'] = L['peek'][0] if L.get('peek') else L['pill']

    # ------------ 画：基本笔画
    def fill_round(self, x, y, w, h, r, color):
        gdip.GdipResetPath(self.path)
        rounded(self.path, x, y, w, h, r)
        gdip.GdipSetSolidFillColor(self.brush, color)
        gdip.GdipFillPath(self.gfx, self.brush, self.path)

    def stroke_round(self, x, y, w, h, r, color, width=1.0):
        gdip.GdipResetPath(self.path)
        rounded(self.path, x, y, w, h, r)
        self.pen_style(color, width, 0)
        gdip.GdipDrawPath(self.gfx, self.pen, self.path)

    def clip_round(self, x, y, w, h, r):
        gdip.GdipResetPath(self.path)
        rounded(self.path, x, y, w, h, r)
        gdip.GdipSetClipPath(self.gfx, self.path, 1)                            # 和已有的裁剪取交集（任务栏模式还裁着任务栏）

    def pen_style(self, color, width, cap=2):
        gdip.GdipSetPenColor(self.pen, color)
        gdip.GdipSetPenWidth(self.pen, F(width))
        gdip.GdipSetPenStartCap(self.pen, cap)
        gdip.GdipSetPenEndCap(self.pen, cap)

    def dot(self, cx, cy, d, color):
        gdip.GdipSetSolidFillColor(self.brush, color)
        gdip.GdipFillEllipse(self.gfx, self.brush, F(cx - d / 2), F(cy - d / 2), F(d), F(d))

    def shadow(self, x, y, w, h, r, th, sc, a=1.0):
        """柔和的投影：几层逐渐变大、变淡的圆角矩形（深色主题底本来就是黑的，只留很淡的一点）。"""
        k = (0.35 + th['shadow'] * 0.65) * a
        for i in range(5, 0, -1):
            g = i * 1.5 * sc
            self.fill_round(x - g, y - g + 2 * sc, w + 2 * g, h + 2 * g, r + g, with_alpha(0x12000000, k * (1 - i / 6)))

    def text(self, s, x, y, w, h, size, color, face='ui', bold=False, align=0):
        """在 (x, y, w, h) 里画一行字，基线放在正中偏下一点（中文、数字混排也对齐），放不下用省略号。
        有 DirectWrite 时贴它画好的字图（见 TextEngine），基线和左边都对齐整像素；没有时用 GDI+，竖直方向再挪动不到半个像素，
        落到这个字号最清楚的位置（见 crisp_phase）。字体按文字自动挑（中文 / 韩文 / 英文）。"""
        face, bold = self.pick_face(face, s, bold)
        engine = text_engine()
        if engine and s:
            sp = engine.sprite(s, size, face, bold, color & 0xFFFFFF, max(1.0, w))
            if sp:
                bmp, sw, sh, pad, base, tw = sp[:6]
                left = x if align == 0 else x + (w - tw) / 2 if align == 1 else x + w - tw
                if self.blit(bmp, round(left) - pad, round(y + h / 2 + size * 0.36) - base, sw, sh, ((color >> 24) & 0xFF) / 255):
                    return
            elif not engine.ok:
                self.mcache.clear()
                self._layout_key = self._base_layout = self.last_sig = None
                self.drop_card_cache()
        top = y + h / 2 + size * 0.36 - self.ascent(face, bold) * size
        phase = self.crisp_phase(face, bold, size)
        top = min((math.floor(top) + phase + d for d in (-1, 0, 1)), key=lambda t: abs(t - top))
        gdip.GdipSetStringFormatAlign(self.fmt, align)
        gdip.GdipSetSolidFillColor(self.brush, color)
        gdip.GdipDrawString(self.gfx, s, -1, self.font(size, face, bold), ctypes.byref(RectF(x, top, max(1.0, w), size * 2)), self.fmt, self.brush)

    def blit(self, bmp, x, y, w, h, alpha):
        """原尺寸贴一张字图：整像素位置、不插值（插值会把刚对齐的横笔又抹开）。"""
        if alpha <= 0.004:
            return True
        gdip.GdipSetInterpolationMode(self.gfx, 5)
        try:
            return self.image(bmp, x, y, w, alpha, h)
        finally:
            gdip.GdipSetInterpolationMode(self.gfx, 7)

    def crisp_phase(self, face, bold, size):
        """这个字号的字，顶边落在像素的哪个小数位置最清楚。GDI+ 的灰阶抗锯齿不做字形微调：同一个字，横笔正好压在像素格上
        就清楚，压在两格中间就糊成一片灰（"看""目"这种横笔密的字最明显，整个方块会变成灰色）。第一次用到某个字号时，
        把一串横笔多的字在 8 个小数位置各画一遍，挑灰边最少的那个，记下来。"""
        cache = self.__dict__.setdefault('phases', {})
        k = (face, bold, round(size * 4) / 4)
        v = cache.get(k)
        if v is not None:
            return v
        v = cache[k] = 0.0
        try:
            if not self.__dict__.get('pgfx'):
                self.pbmp, self.pgfx = VP(), VP()
                gdip.GdipCreateBitmapFromScan0(320, 80, 0, PARGB, None, ctypes.byref(self.pbmp))
                gdip.GdipGetImageGraphicsContext(self.pbmp, ctypes.byref(self.pgfx))
                for fn, mode in ((gdip.GdipSetSmoothingMode, 4), (gdip.GdipSetPixelOffsetMode, 4), (gdip.GdipSetTextRenderingHint, 4)):
                    fn(self.pgfx, mode)
            sample = CRISP_SAMPLE.get(face, CRISP_SAMPLE['zh'])
            scores = []
            for i in range(8):
                gdip.GdipGraphicsClear(self.pgfx, 0xFF000000)
                gdip.GdipSetStringFormatAlign(self.fmt, 0)
                gdip.GdipSetSolidFillColor(self.brush, 0xFFFFFFFF)
                gdip.GdipDrawString(self.pgfx, sample, -1, self.font(k[2], face, bold), ctypes.byref(RectF(2.0, 2.0 + i / 8, 316.0, 76.0)), self.fmt, self.brush)
                data = BitmapData()
                if gdip.GdipBitmapLockBits(self.pbmp, ctypes.byref(GpRect(0, 0, 320, 80)), 1, ARGB, ctypes.byref(data)) != 0:
                    return v
                try:
                    ink = ctypes.string_at(data.Scan0, data.Stride * 80)[0::4]
                finally:
                    gdip.GdipBitmapUnlockBits(self.pbmp, ctypes.byref(data))
                scores.append(ink.translate(HALF_GREY).count(1) / (ink.translate(SOLID).count(1) + 1))   # 半灰的像素比实心的多少：越少越清楚
            v = cache[k] = min(range(8), key=scores.__getitem__) / 8
        except Exception:
            pass
        return v

    def image_part(self, bmp, dest, src, alpha=1.0):
        """只画图的一块：dest、src 都是 (x, y, w, h) 整数像素，src 在这张缩放过的图上。"""
        m = (F * 25)(1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, max(0.0, min(1.0, alpha)), 0, 0, 0, 0, 0, 1)
        if gdip.GdipSetImageAttributesColorMatrix(self.attr, 0, True, ctypes.byref(m), None, 0):
            return False
        return gdip.GdipDrawImageRectRectI(self.gfx, bmp, *dest, *src, 2, self.attr, None, None) == 0

    def image(self, bmp, x, y, size, alpha=1.0, size_h=None):
        size_h = size_h or size
        if alpha >= 0.999:
            return gdip.GdipDrawImageRectI(self.gfx, bmp, x, y, size, size_h) == 0
        m = (F * 25)(1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, max(0.0, alpha), 0, 0, 0, 0, 0, 1)
        if gdip.GdipSetImageAttributesColorMatrix(self.attr, 0, True, ctypes.byref(m), None, 0):
            return False
        return gdip.GdipDrawImageRectRectI(self.gfx, bmp, x, y, size, size_h, 0, 0, size, size_h, 2, self.attr, None, None) == 0

    def glyph(self, kind, cx, cy, d, color):
        """按直径画轮廓，9 DIP 的徽章不依赖字体字形。"""
        g = self.gfx
        self.pen_style(color, max(1.2, d * 0.15))
        x, y = cx - d / 2, cy - d / 2
        if kind == 'wait':
            gdip.GdipDrawLine(g, self.pen, F(cx), F(cy - .29*d), F(cx), F(cy))
            gdip.GdipDrawLine(g, self.pen, F(cx), F(cy), F(cx + .23*d), F(cy + .12*d))
        elif kind == 'error':
            for direction in (-1, 1):
                gdip.GdipDrawLine(g, self.pen, F(cx - .24*d), F(cy - direction*.24*d), F(cx + .24*d), F(cy + direction*.24*d))
        elif kind in ('interrupted', 'stopped'):    # 虚线圆：和面板里的「停」记号同形
            for k in range(4):
                gdip.GdipDrawArc(g, self.pen, F(cx - .27*d), F(cy - .27*d), F(.54*d), F(.54*d), F(k * 90 + 8), F(52))
        elif kind == 'out':                          # 信封
            gdip.GdipDrawRectangle(g, self.pen, F(cx - .27*d), F(cy - .19*d), F(.54*d), F(.38*d))
            gdip.GdipDrawLine(g, self.pen, F(cx - .27*d), F(cy - .19*d), F(cx), F(cy + .04*d))
            gdip.GdipDrawLine(g, self.pen, F(cx + .27*d), F(cy - .19*d), F(cx), F(cy + .04*d))
        elif kind == 'unknown':
            gdip.GdipDrawArc(g, self.pen, F(cx-.21*d), F(cy-.31*d), F(.42*d), F(.38*d), F(190), F(280))
            gdip.GdipDrawLine(g, self.pen, F(cx), F(cy+.06*d), F(cx), F(cy+.09*d))
            self.dot(cx, cy+.32*d, max(1.2, .16*d), color)
        elif kind in ('✓', 'done'):
            gdip.GdipDrawLine(g, self.pen, F(x + d * .28), F(y + d * .53), F(x + d * .44), F(y + d * .68))
            gdip.GdipDrawLine(g, self.pen, F(x + d * .44), F(y + d * .68), F(x + d * .73), F(y + d * .36))
        elif kind == '!':
            gdip.GdipDrawLine(g, self.pen, F(x + d * .5), F(y + d * .27), F(x + d * .5), F(y + d * .54))
            self.dot(x + d * .5, y + d * .74, max(1.4, d * 0.17), color)
        else:
            gdip.GdipDrawLine(g, self.pen, F(x + d * .3), F(y + d * .5), F(x + d * .7), F(y + d * .5))

    # ------------ 画：图标位
    def draw_ring(self, e, cx, cy, d, th, sc):
        """额度环：一个圆分成几段，每段一个额度窗口，从段头顺时针填上用掉的比例（Agent HUD 的分段环）。"""
        wins = self.ring_windows(e)
        n = max(1, min(4, len(wins)))
        rw = RING_W * sc
        r = d / 2 - rw / 2
        if e in GUESTS:                  # 访客没有额度：整圈画成它的身份色，不画空的额度轨道
            self.pen_style(with_alpha(self.ident(e, th), 0xC0 / 255), rw, 0)
            gdip.GdipDrawEllipse(self.gfx, self.pen, F(cx - r), F(cy - r), F(2 * r), F(2 * r))
            return
        gap = max(1.0, d * 0.068)
        spans = {1: [(0, 360)], 2: [(-90, 90), (90, 270)], 3: [(-60, 60), (60, 180), (180, 300)], 4: [(-90, 0), (0, 90), (90, 180), (180, 270)]}[n]
        inset = math.degrees((gap + rw) / 2 / r) if n > 1 else 0.0
        box = (F(cx - r), F(cy - r), F(2 * r), F(2 * r))
        for i, (s, t) in enumerate(spans):
            s, t = s + inset, t - inset
            whole = t - s >= 359.9
            self.pen_style(th['track'], rw, 0 if whole else 2)
            if whole:
                gdip.GdipDrawEllipse(self.gfx, self.pen, *box)
            else:
                gdip.GdipDrawArc(self.gfx, self.pen, *box, F(s - 90), F(t - s))
            row = wins[i] if i < len(wins) else {}
            amount = row.get('left', row.get('used'))
            if isinstance(amount, (int, float)) and amount > 0.3:
                self.pen_style(th['none' if row.get('historical') else level(row['used'])], rw, 2)
                gdip.GdipDrawArc(self.gfx, self.pen, *box, F(s - 90), F((t - s) * min(100, amount) / 100))

    def bob(self, e, st, now, sc):
        """在写的人轻轻上下浮动，其余静止（像素，取整：小图整像素移动才清楚）。"""
        t = now - self.t0 + phase_of(e) * 2
        if st in WORKING and e not in (self.info.get('quiet') or ()):   # 很久没动静的放慢到不动；等候的不再跳（只有在写的才动）
            return round(math.sin(t * 2 * math.pi * 0.8) * 0.9 * sc)
        return 0

    @staticmethod
    def beat(now):
        """呼吸：1.8 秒一次，亮度在 1 和 0.42 之间（和面板记号的呼吸同一个节奏）；量化成 12 格，画面签名不会每帧都变。"""
        return 1 - .58 * round((.5 - .5 * math.cos(now * 2 * math.pi / 1.8)) * 12) / 12

    def blink(self, e, now):
        """眨眼：每隔 4 秒多一点，有 0.14 秒眼睛合上。"""
        p = (now - self.t0 + phase_of(e) * 3.1) % 4.3
        return max(0.12, abs(p - 0.07) / 0.07) if p < 0.14 else 1.0

    def eye_sig(self, L, S, agents):
        """画面签名里的眼睛部分：每个干活的小家伙瞳孔朝向（量化到 1/24），而不是光标坐标——远处晃鼠标瞳孔几乎不动，不该整窗重画。"""
        out = []
        sc = L.get('sc') or 1.0
        for i, e in enumerate(agents):
            if S.get(e) not in WORKING:
                continue
            try:
                cx0, cy0, d = L['cells'][i]
                ax, ay = self.eye_aim(cx0 + d / 2, cy0 + d / 2, sc)
            except (KeyError, IndexError, TypeError, ValueError):
                ax, ay = self.eye_aim(0, 0, sc)
            out.append((round(ax * 24), round(ay * 24)))
        return tuple(out)

    def eye_aim(self, ex, ey, sc):
        """眼睛朝鼠标那边偏多少（-1–1）：越远越接近看满，和 Agent HUD 一样按 距离/(距离+120) 收着。"""
        pt = self.cursor_pt
        if not pt:
            return 0.0, 0.0
        dx, dy = pt[0] - ex, pt[1] - ey
        dist = math.hypot(dx, dy)
        reach = dist + 120 * sc
        return (dx / reach, dy / reach) if dist >= 1 else (0.0, 0.0)

    def mascot(self, e, face, cx, cy, box, alpha=1.0, eyes=False, now=0.0, sc=1.0, origin=(0, 0), th=None):
        """小家伙（毛绒小动物头像）：可见部分的长边是 box 像素，居中在 (cx, cy)。eyes：画没画眼睛那一张，补上跟着鼠标转的黑眼睛
        （小家伙-眼睛.json 里没有这种小动物的眼睛位置时，改用自带眼睛的那一张）。这种小动物还没有头像图时画彩色圆点加首字母。"""
        sprite = self.member(e)['sprite']
        fb = self.figure_box(sprite)
        crop = HEAD_CROPS.get(sprite) if fb and e in GUESTS else None
        if crop:                                       # 访客的羊驼：图标位太小，全身是根细脖子；只取脑袋，放大到填满圆环
            fb, box = (*crop, *fb[4:]), box * 1.12
        spec = self.eyes.get(sprite) if (eyes and isinstance(self.eyes, dict)) else None
        if eyes and not (isinstance(spec, dict) and isinstance(spec.get('eyeSize'), dict) and spec.get('eyes')):
            spec, face = None, 'normal'
        if not fb:
            return self.monogram(e, cx, cy, box * 0.8, th, alpha)
        bx0, by0, bx1, by1, iw, ih = fb
        k = box / max(1, bx1 - bx0, by1 - by0)          # 原图 → 屏幕的缩放（原图多大都行：256、512……）
        pw_, ph_ = max(1, round(iw * k)), max(1, round(ih * k))
        k = pw_ / iw
        x, y = round(cx - (bx0 + bx1) / 2 * k), round(cy - (by0 + by1) / 2 * k)
        bmp = self.bitmap(f'小家伙-{sprite}-{face}', pw_, ph_)
        if not bmp and face != 'normal':                # 缺这个表情：用平常那张（自带眼睛，不再补画）
            bmp, spec = self.bitmap(f'小家伙-{sprite}-normal', pw_, ph_), None
        if not bmp:
            return self.monogram(e, cx, cy, box * 0.8, th, alpha)
        if crop:
            self.image_part(bmp, (round(x + bx0 * k), round(y + by0 * k), round((bx1 - bx0) * k), round((by1 - by0) * k)),
                            (round(bx0 * k), round(by0 * k), round((bx1 - bx0) * k), round((by1 - by0) * k)), alpha)
        else:
            self.image(bmp, x, y, pw_, alpha, ph_)
        if not spec:
            return True
        ek = k * iw / float(spec.get('size') or iw)     # 眼睛坐标按原图像素记；带 size 字段时按那个画布大小换算
        try:
            ew, eh = float(spec['eyeSize']['w']) * ek, float(spec['eyeSize']['h']) * ek
        except (KeyError, TypeError, ValueError):
            return True
        k = ek
        if ew < 1.7:                     # 图标位很小时眼睛不到两个像素，画出来只是一点灰：保底放大到看得出是黑眼睛
            eh, ew = eh * 1.7 / ew, 1.7
        open_ = self.blink(e, now)
        for eye in spec.get('eyes') or ():
            try:
                ex, ey = x + float(eye['x']) * k, y + float(eye['y']) * k
            except (KeyError, TypeError, ValueError):
                continue
            ax, ay = self.eye_aim(ex + origin[0], ey + origin[1], sc)
            ex, ey = ex + ax * ew * 0.18, ey + ay * ew * 0.18
            h = eh * open_
            gdip.GdipSetSolidFillColor(self.brush, with_alpha(0xFF141416, alpha))
            gdip.GdipFillEllipse(self.gfx, self.brush, F(ex - ew / 2), F(ey - h / 2), F(ew), F(h))
            if open_ > 0.6:              # 右上角一点高光
                gdip.GdipSetSolidFillColor(self.brush, with_alpha(0xF2FFFFFF, alpha))
                gdip.GdipFillEllipse(self.gfx, self.brush, F(ex + ew * 0.02), F(ey - h * 0.36), F(ew * 0.42), F(h * 0.3))
        return True

    def monogram(self, e, cx, cy, d, th=None, alpha=1.0):
        """还没有头像图的新成员：身份色的小圆片（上亮下深，像一颗陶土小圆子，和毛绒小动物放在一起不显得平），
        中间是名字的首字母（颜色浅时用深色字）。"""
        th = th or THEMES['light' if getattr(self, 'theme_name', 'dark') == 'light' else 'dark']
        col = self.ident(e, th)
        hi = mix(col, 0xFFFFFFFF, 0.28)
        brush = VP()
        if self.gfx and gdip.GdipCreateLineBrush(ctypes.byref(PointF(cx, cy - d / 2)), ctypes.byref(PointF(cx, cy + d / 2 + 0.5)),
                                                 with_alpha(hi, alpha), with_alpha(col, alpha), 3, ctypes.byref(brush)) == 0:
            gdip.GdipFillEllipse(self.gfx, brush, F(cx - d / 2), F(cy - d / 2), F(d), F(d))
            gdip.GdipDeleteBrush(brush)
        else:
            self.dot(cx, cy, d, with_alpha(col, alpha))
        r, g, b = (col >> 16) & 255, (col >> 8) & 255, col & 255
        ink = 0xFF1C1C1E if (0.2126 * r + 0.7152 * g + 0.0722 * b) > 170 else 0xFFFFFFFF
        letter = (self.member(e)['name'] or '?')[:1].upper()
        if d >= 6:
            self.text(letter, cx - d / 2, cy - d / 2, d, d, d * 0.54, with_alpha(ink, alpha * 0.96), 'numb', False, 1)
        return True

    def member_icon(self, e, cx, cy, size, alpha=1.0, th=None):
        """成员的小图标（卡片、提示条里用）：官方图标 → 毛绒小动物 → 彩色圆点加首字母，有哪个用哪个。"""
        px = max(1, round(size))
        bmp = self.bitmap(f'品牌-{e}', px)
        if bmp:
            self.image(bmp, round(cx - px / 2), round(cy - px / 2), px, alpha)
            return
        self.mascot(e, 'normal', cx, cy, size * 1.08, alpha, th=th)

    def badge(self, kind, cx, cy, d, th, sc, alpha=1.0):
        """头像右下角的活动或状态图形。"""
        bd = (7 if kind == 'off' else 9) * sc
        bx, by = cx + d * 0.39, cy + d * 0.39
        self.dot(bx, by, bd + 3 * sc, with_alpha(opaque(th['bg']), alpha))
        if kind in ACTIVITY_WORDS:
            self.dot(bx, by, bd, with_alpha(th['ink'], alpha))
            self.activity_glyph(kind, bx, by, bd, with_alpha(opaque(th['bg']), alpha))
            return
        self.status_mark(kind, bx, by, bd, th, sc, alpha)

    def status_mark(self, kind, cx, cy, d, th, sc=1., alpha=1.):
        tone = {'done': 'text_ok', 'error': 'bad', 'interrupted': 'text_warn'}.get(kind, 'none')   # 等候、已停止、信封都是灰的：颜色不单独说话
        self.dot(cx, cy, d, with_alpha(th[tone], alpha))
        self.glyph(kind, cx, cy, d, with_alpha(th['glyph'], alpha))

    def activity_glyph(self, kind, cx, cy, d, color):
        self.pen_style(color, max(1., d * .11))

        def line(*points):
            for (x, y), (xx, yy) in zip(points, points[1:]):
                gdip.GdipDrawLine(self.gfx, self.pen, F(cx + d*x), F(cy + d*y), F(cx + d*xx), F(cy + d*yy))

        if kind == 'search':
            gdip.GdipDrawEllipse(self.gfx, self.pen, F(cx - .27*d), F(cy - .27*d), F(.38*d), F(.38*d))
            line((.05, .05), (.28, .28))
        elif kind == 'read':
            line((-.20, -.29), (.07, -.29), (.21, -.14), (.21, .28), (-.20, .28), (-.20, -.29))
            line((-.08, .06), (.09, .06))
        elif kind == 'shell':
            line((-.29, -.17), (-.09, 0), (-.29, .17))
            line((0, .19), (.27, .19))
        elif kind == 'think':
            for x in (-.24, 0, .24):
                self.dot(cx + x*d, cy, .14*d, color)
        elif kind == 'edit':
            line((-.27, .27), (-.20, .03), (.13, -.29), (.29, -.13), (-.04, .20), (-.27, .27))
        elif kind == 'write':
            line((-.26, .27), (-.20, -.03), (.05, -.26), (.27, -.05), (.04, .19), (-.26, .27), (0, 0))
        elif kind == 'tool':
            line((-.25, .26), (.01, .01), (-.03, -.17), (.07, -.29), (.08, -.11),
                 (.18, -.07), (.29, -.17), (.25, .01), (.10, .10), (.02, .09))

    def draw_slot(self, e, st, cx, cy, d, th, now, sc, origin):
        """一个图标位：额度环，里面按状态是官方图标或小家伙，右下角可能有徽章。"""
        self.draw_ring(e, cx, cy, d, th, sc)
        badge_x = cx
        active = self.flights.active if hasattr(self, 'flights') else {}
        shift, size = flight_avatar(active, e, now, sc)
        cx += shift
        why = (self.info.get('avail') or {}).get(e)
        dim = 0.42 if why else 1.0
        box = d * 0.76 * size
        if st in WORKING:
            self.mascot(e, 'eyeless', cx, cy + self.bob(e, st, now, sc), box, dim, True, now, sc, origin, th)
        elif st in ('wait', 'sent', 'verify', 'out'):    # 静止：等候、已交稿、有人在核验、交出去的信封
            self.mascot(e, 'normal', cx, cy, box, dim, th=th)
        elif st == 'fail':
            self.mascot(e, 'x', cx, cy, box, dim, th=th)
        elif st in ('done', 'error'):    # 刚结束那一下：完成的跳两下、身边冒几颗身份色的小星点；出错的左右摇一摇
            dx, dy, k = (0, 0, None) if any(e in pair for pair in active) else self.cheer_offset(e, now, sc)
            self.mascot(e, 'happy' if st == 'done' else 'x', cx + dx, cy + dy, box, dim, th=th)
            if st == 'done' and k is not None and k < 0.85:
                q = k / 0.85
                col = self.ident(e, th)
                for i, deg in enumerate((-165, -115, -62, 118, 168)):   # 往左、往上散开：让开右边的百分比和右下角的徽章
                    ang = math.radians(deg)
                    rad = d * (0.40 + 0.42 * ease(q))
                    self.dot(cx + math.cos(ang) * rad, cy + math.sin(ang) * rad, (1 - q) * (2.8 if i % 2 == 0 else 2.0) * sc, with_alpha(col, 1 - q * q))
        elif st in ('sleep', 'off'):
            self.mascot(e, 'closed', cx, cy, box, min(dim, 0.5), th=th)
        else:                            # 空闲：官方图标；以后接入、还没有官方图标的成员用它的毛绒小动物
            px = max(1, round(d * 0.55 * size))
            bmp = self.bitmap(f'品牌-{e}', px)
            if bmp:
                box = px
                self.image(bmp, round(cx - px / 2), round(cy - px / 2), px, dim)
            else:
                self.mascot(e, 'normal', cx, cy, box, dim, th=th)
        kind = ({'sent': 'done', 'fail': 'error', 'verify': 'search'}.get(st) or st if st in ('wait', 'sent', 'fail', 'verify', 'out', *RESULT_WORDS)
                else 'unknown' if st == 'unavailable' else 'off' if why else None)
        kind = self.activities.get(e) or kind
        if kind:
            self.badge(kind, badge_x, cy, d, th, sc, self.beat(now) if st == 'verify' else 1.0)
        return box

    def cheer_offset(self, e, now, sc):
        """会商刚结束时这一位的小动作：(横向偏移, 纵向偏移, 进度 0–1)；不在动作里时进度是 None。
        完成：1.1 秒里跳两下，一下比一下低（整像素移动，小图才清楚）；出错：0.6 秒里左右摇四下，越摇越轻。"""
        c = self.cheer.get(e)
        if not c:
            return 0, 0, None
        t = now - c[0]
        if c[1] == 'done' and 0 <= t < CHEER_HOP:
            k = t / CHEER_HOP
            return 0, -round(abs(math.sin(k * 2 * math.pi)) * 3.4 * sc * (1 - k * 0.6)), k
        if c[1] == 'error' and 0 <= t < CHEER_SHAKE:
            k = t / CHEER_SHAKE
            return round(math.sin(k * 2 * math.pi * 4) * 1.8 * sc * (1 - k)), 0, k
        return 0, 0, None

    def draw_strip(self, L, S, th, now, ox, oy):
        px, py, pw, ph = L['pill']
        x, y, r, sc, m = px - ox, py - oy, L['radius'], L['sc'], L['m']
        bg = (th['glass'] if self.glass_live else th['dock']) if L['edge'] else th['bg']
        self.fill_round(x, y, pw, ph, r, bg)
        self.stroke_round(x + .5, y + .5, pw - 1, ph - 1, r - .5, th['line'])
        if self.drag_slot:               # 拖动中：在将要贴住的那条边上画一道亮线
            t, edge = 3.0 * sc, self.drag_slot.get('edge')
            if edge in ('left', 'right'):
                self.fill_round(x - 5 * sc if edge == 'left' else x + pw + 2 * sc, y + ph * 0.3, t, ph * 0.4, t / 2, th['accent'])
            else:
                self.fill_round(x + pw * 0.3, y - 5 * sc if edge == 'top' else y + ph + 2 * sc, pw * 0.4, t, t / 2, th['accent'])
        L['avatar_sizes'] = {}
        for i, e in enumerate(L.get('agents') or self.agents):
            press = getattr(self, 'press', None)
            if press and press.get('zone') == 'row:' + e and not press.get('moved'):
                rx, ry, rw, rh = L['rows'][i]
                self.fill_round(rx - ox + sc, ry - oy + sc, rw - 2*sc, rh - 2*sc, min(r, rh/2), th['hover'])
            cx0, cy0, d = L['cells'][i]
            L['avatar_sizes'][e] = self.draw_slot(e, S.get(e, 'idle'), cx0 - ox + d / 2, cy0 - oy + d / 2, d, th, now, sc, (ox, oy))
            if m.get('compact'):
                continue
            text, lev = L['labels'][i]
            opacity = 1.
            fade = self.label_fades.get(e)
            if fade:
                progress = min(1., max(0., (now - fade[1]) / .24))
                if progress < .5:
                    text, lev = fade[0]
                opacity = abs(2 * progress - 1)
            tx, ty, tw, tht = L['texts'][i]
            self.text(text, tx - ox, ty - oy, tw, tht, m['font'], with_alpha(self.text_tone(th, lev), opacity),
                      self.strip_face(text, L['across']))

    # ------------ 画：悬停那一行、提示条
    def slide(self, L, full, vis, k):
        """胶囊旁边伸出来的那一截此刻的样子：竖排时从胶囊后面长出来；横排时从胶囊那边滑过来、淡入。返回 (矩形, 不透明度)。"""
        x, y, w, h = full
        if not L['across']:
            hidden = full[2] - vis[2]
            cur = hidden + (w - hidden) * k
            return ((x, y, cur, h) if L['inward'][0] > 0 else (x + w - cur, y, cur, h)), min(1.0, k * 2)
        d = (1 - k) * 5 * L['sc'] * -L['inward'][1]
        return (x, y + d, w, h), k

    def draw_runs(self, runs, x, cy, h, th, sc, a):
        f, gap, sep = PEEK_FONT * sc, 5 * sc, 17 * sc
        for n, (kind, text, val) in enumerate(runs):
            if n:
                self.text('·', x, cy - h / 2, sep, h, f, with_alpha(th['ink3'], a), 'ui', False, 1)
                x += sep
            if kind == 'pair':
                w = self.measure(text, f)
                self.text(text, x, cy - h / 2, w + 2, h, f, with_alpha(th['ink2'], a))
                x += w + gap
                v = '--' if val is None else f'{val}%'
                w = self.measure(v, f, 'numb')
                self.text(v, x, cy - h / 2, w + 2, h, f, with_alpha(self.text_tone(th, level(val)), a), 'numb')
            else:
                col = th['ink'] if kind == 'name' else th['ink2'] if kind in ('note', 'object') else self.text_tone(th, self.state_tone(val))
                w = self.measure(text, f)
                self.text(text, x, cy - h / 2, w + 2, h, f, with_alpha(col, a))
            x += w

    @staticmethod
    def text_tone(th, tone):
        return th[{'ok': 'text_ok', 'warn': 'text_warn', 'amber': 'text_warn', 'bad': 'text_bad'}.get(tone, tone or 'ink2')]

    @staticmethod
    def state_tone(st):
        return {'run': 'accent', 'think': 'accent', 'mod': 'accent', 'review': 'accent', 'verify': 'accent', 'fail': 'bad', 'error': 'bad'}.get(st, 'ink2')

    def draw_peek(self, L, th, ox, oy):
        full, vis = L['peek']
        (x, y, w, h), a = self.slide(L, full, vis, self.peek_a)
        sc = L['sc']
        x -= ox
        y -= oy
        self.shadow(x, y, w, h, h / 2, th, sc, a * 0.8)
        self.fill_round(x, y, w, h, h / 2, with_alpha(th['card'], a))
        self.stroke_round(x + .5, y + .5, w - 1, h - 1, h / 2 - .5, with_alpha(th['line'], a))
        ca = max(0.0, (self.peek_a - 0.3) / 0.7)
        if ca > 0.01:
            gdip.GdipSetClipRect(self.gfx, F(x), F(y), F(w), F(h), 1)
            tx = vis[0] - ox + L['m']['pad'] if (L['across'] or L['inward'][0] > 0) else x + L['m']['pad']
            self.draw_runs(L['peek_runs'], tx, y + h / 2, h, th, sc, ca)
            gdip.GdipResetClip(self.gfx)

    def draw_toast(self, L, th, ox, oy):
        full, vis = L['toast']
        (x, y, w, h), a = self.slide(L, full, vis, self.toast_a)
        sc = L['sc']
        x -= ox
        y -= oy
        tone = (self.toast or {}).get('tone', 'ok')
        bg = th['card'] if tone == 'ok' else mix(th['card'], opaque(th['bad'] if tone == 'bad' else th['amber']), 0.13 if th['light'] else 0.22)   # 出错带一点红
        hover = self.zone == 'toast'
        self.shadow(x, y, w, h, h / 2, th, sc, a)
        self.fill_round(x, y, w, h, h / 2, with_alpha(bg, a))
        self.stroke_round(x + .5, y + .5, w - 1, h - 1, h / 2 - .5, with_alpha(th['line'] if tone == 'ok' else mix(th['line'], opaque(th['bad']), 0.35), a))
        ca = max(0.0, (self.toast_a - 0.3) / 0.7)
        if ca <= 0.01 or not L.get('toast_parts'):
            return
        _, title, title_width = L['toast_parts']
        t = self.toast
        e = t.get('engine')
        gdip.GdipSetClipRect(self.gfx, F(x), F(y), F(w), F(h), 1)
        tx = (vis[0] - ox if (L['across'] or L['inward'][0] > 0) else x) + 12 * sc
        cy = y + h / 2
        if e:
            self.member_icon(e, tx + 8.5 * sc, cy, 17 * sc, ca, th)
            tx += 22 * sc
        self.status_mark(t.get('state') or 'error', tx + 6 * sc, cy, 12 * sc, th, sc, ca)
        tx += 17 * sc
        self.text(title, tx, y, title_width, h, PEEK_FONT * sc, with_alpha(th['ink'], ca))
        if t.get('id') or t.get('target'):
            self.chevron(tx + title_width + 5 * sc, cy, 3 * sc, with_alpha(th['ink' if hover else 'ink2'], ca), sc)
        gdip.GdipResetClip(self.gfx)

    def chevron(self, x, cy, d, color, sc):
        """一个朝右的小箭头（›）：用两笔线条画，小尺寸也清楚。"""
        self.pen_style(color, max(1.0, 1.1 * sc))
        gdip.GdipDrawLine(self.gfx, self.pen, F(x), F(cy - d), F(x + d * 0.8), F(cy))
        gdip.GdipDrawLine(self.gfx, self.pen, F(x + d * 0.8), F(cy), F(x), F(cy + d))

    def draw_bar(self, L, th, ox, oy):
        """自动隐藏后留在屏幕边的细条：主题的字色，外面一圈胶囊底色，在什么壁纸上都看得见。"""
        x, y, w, h = L['bar']
        a = self.hide_k
        r = min(w, h) / 2
        self.fill_round(x - ox - 1, y - oy - 1, w + 2, h + 2, r + 1, with_alpha(th['bg'], a))
        self.fill_round(x - ox, y - oy, w, h, r, with_alpha(th['bar'], a))

    def draw_envelope(self, L, th, ox, oy):
        x, y, w, h = L['envelope']
        sc = L['dpi'] if self.hide_k > .5 else L['sc']
        left, top = x - ox, y - oy
        cx, cy = left + w / 2, top + h / 2
        ew, eh = min(16 * sc, w - sc), min(11 * sc, h - sc)
        alert = L.get('mail_alert')
        narrow = w < 22 * sc
        if alert:
            cx -= min(4 * sc, (w - ew) / 2) if not narrow else 0
            cy = top + eh/2 + sc if narrow else cy - min(3 * sc, (h - eh) / 2)
        if L['only_mail'] and self.hide_k < .5:
            self.fill_round(x-ox, y-oy, w, h, h/2, th['bg'])
            self.stroke_round(x-ox+.5, y-oy+.5, w-1, h-1, h/2, th['line'])
        x, y = cx - ew / 2, cy - eh / 2
        self.fill_round(x, y, ew, eh, 2*sc, th['card'])
        color = th['ink'] if self.zone == 'envelope' else th['ink2']
        self.stroke_round(x, y, ew, eh, 2*sc, color, 1.25*sc)
        self.pen_style(color, 1.15*sc)
        for end in (x+sc, x+ew-sc):
            gdip.GdipDrawLine(self.gfx, self.pen, F(end), F(y+1.2*sc), F(cx), F(cy+sc))
        if alert:
            count = str(L['mail_count'])
            size = 9 * sc
            badge_w = min(w, self.measure(count, size, 'numb') + (4 if narrow else 11) * sc)
            badge_h = min(h, (19 if narrow else 12) * sc)
            bx = left + (w - badge_w)/2 if narrow else min(left + w - badge_w, x + ew - 4*sc)
            by = top + h - badge_h if narrow else min(top + h - badge_h, y + eh - 2*sc)
            self.fill_round(bx, by, badge_w, badge_h, 4*sc, th['bad'])
            self.glyph('!', cx if narrow else bx + 4*sc, by + (4 if narrow else 6)*sc, 9*sc, th['glyph'])
            tx, ty = (bx, by + 8*sc) if narrow else (bx + 8*sc, by)
            tw = bx + badge_w - tx
            self.text(count, tx, ty, tw, by + badge_h - ty, min(size, size*tw/max(1, self.measure(count, size, 'numb'))),
                      th['glyph'], 'numb', align=1)

    def draw_hint(self, L, th, ox, oy):
        x, y, w, h = L['hint']
        x, y, sc = x-ox, y-oy, L['sc']
        self.fill_round(x, y, w, h, 7*sc, th['card'])
        self.stroke_round(x+.5, y+.5, w-1, h-1, 7*sc, th['line'])
        for i, text in enumerate(L['hint_lines']):
            self.text(text, x+9*sc, y+(4+16*i)*sc, w-16*sc, 16*sc,
                      PEEK_FONT*sc, th['ink'] if L['hint_paragraphs'][i] == 0 else th['ink2'])

    # ------------ 画：卡片
    def draw_card(self, L, S, th, now, ox, oy):
        """详情卡片：从悬停那一行长成整张卡片（位置、大小、圆角一起过渡），内容随后淡入。
        完全展开以后整张卡片先画到一张缓存图上，之后每一帧直接贴上去（小家伙在动时不用每帧重画几十行字）。"""
        k = self.card
        press = getattr(self, 'press', None)
        if press and not press.get('moved') and press.get('zone') == self.zone:
            th = dict(th, hover=with_alpha(th['ink'], .14))
        tx, ty, tw, th_ = L['card']
        if k >= 0.999:
            sh = round(SHADOW * L['card_sc'])
            hot = self.zone if self.zone and self.zone.startswith('card:') else None
            tick = self.tick(now)
            key = (th['light'], th.get('hover'), L['card'], L.get('card_sec'), L['card_sc'], hot, id(self.info), tuple(S.get(e) for e in self.agents), tick, bool(press and press.get('moved')), now - self.refreshed_at < 2.0,
                   bool(self.results) and now < self.done_until, self.card_feedback(now), LANG, self.palette[0], tuple(sorted(self.palette[1].items())))
            cache = self.__dict__.get('card_cache')
            if not cache or cache[0] != key:
                bmp, g = VP(), VP()
                main = self.gfx
                try:
                    if cache and (cache[1], cache[2]) == (tw + 2 * sh, th_ + 2 * sh):
                        bmp, g = cache[3], cache[4]
                        del self.card_cache
                    else:
                        self.drop_card_cache()
                        if gdip.GdipCreateBitmapFromScan0(tw + 2 * sh, th_ + 2 * sh, 0, PARGB, None, ctypes.byref(bmp)):
                            raise OSError('GdipCreateBitmapFromScan0')
                        if gdip.GdipGetImageGraphicsContext(bmp, ctypes.byref(g)):
                            raise OSError('GdipGetImageGraphicsContext')
                        for fn, v in ((gdip.GdipSetSmoothingMode, 4), (gdip.GdipSetPixelOffsetMode, 4), (gdip.GdipSetTextRenderingHint, 4), (gdip.GdipSetInterpolationMode, 7)):
                            fn(g, v)
                    gdip.GdipGraphicsClear(g, 0)
                    self.gfx = g
                    self.card_frame(L, S, th, now, tx - sh, ty - sh, 1.0)
                    cache = self.card_cache = (key, tw + 2 * sh, th_ + 2 * sh, bmp, g, L['hits'])
                finally:
                    self.gfx = main
                    if 'card_cache' not in self.__dict__:
                        if g:
                            gdip.GdipDeleteGraphics(g)
                        if bmp:
                            gdip.GdipDisposeImage(bmp)
            L['hits'] = cache[5]
            gdip.GdipDrawImageRectI(self.gfx, cache[3], tx - sh - ox, ty - sh - oy, cache[1], cache[2])
            return
        self.drop_card_cache()
        self.card_frame(L, S, th, now, ox, oy, k)

    def tick(self, now):
        """卡片上的用时多久换一次：有会商进行、或有交出去的访客时每秒，否则每分钟。"""
        return int(now) if self.info.get('running') or self.info.get('guests') else int(now // 60)

    def drop_card_cache(self):
        cache = self.__dict__.pop('card_cache', None)
        if cache:
            gdip.GdipDeleteGraphics(cache[4])
            gdip.GdipDisposeImage(cache[3])

    def card_frame(self, L, S, th, now, ox, oy, k):
        tx, ty, tw, th_ = L['card']
        fx, fy, fw, fh = L['card_from']
        csc = L['card_sc']
        x, y = lerp(fx, tx, k) - ox, lerp(fy, ty, k) - oy
        w, h = lerp(fw, tw, k), lerp(fh, th_, k)
        r = lerp(min(fw, fh) / 2, CARD_R * csc, k)
        a = min(1.0, k * 2.5)
        self.shadow(x, y, w, h, r, th, csc, a)
        self.fill_round(x, y, w, h, r, with_alpha(th['card'], a))
        self.stroke_round(x + .5, y + .5, w - 1, h - 1, r - .5, with_alpha(th['line'], a))
        ca = max(0.0, (k - 0.35) / 0.65)
        L['hits'] = []
        if ca <= 0.01:
            return
        self.clip_round(x, y, w, h, r)
        try:
            self.card_content(L, S, th, now, tx - ox, ty - oy, tw, csc, ca, (ox, oy))
        finally:
            gdip.GdipResetClip(self.gfx)

    def hit_rect(self, L, x, y, w, h, act, origin):
        """记下卡片里一块可以点的地方（屏幕坐标），返回鼠标是不是正停在上面。"""
        L['hits'].append(((round(x + origin[0]), round(y + origin[1]), round(w), round(h)), act))
        return self.zone == f'card:{len(L["hits"]) - 1}'

    def card_content(self, L, S, th, now, x, y, w, s, a, origin):
        A = lambda c: with_alpha(c, a)
        P = 16 * s
        sec = L['card_sec']
        info = self.info
        run = info.get('running') or []
        bx, bw = x + P, w - 2 * P
        cy = y + 16 * s
        L['member_rows'] = []
        feedback = self.card_feedback(now)
        def draw_feedback(top):
            if feedback:
                self.text(feedback, bx, top, bw, 20*s, 11*s, A(th['text_bad']), 'ui', False, 2)

        if sec.get('choices'):
            cy = y + 12*s
            for job in sec['choices']:
                action = ('open', '#job=' + job['id'])
                if self.hit_rect(L, bx - 6*s, cy, bw + 12*s, 30*s, action, origin):
                    self.fill_round(bx - 6*s, cy, bw + 12*s, 30*s, 8*s, A(th['hover']))
                state = job.get('state')
                symbol = {'error':'!', 'interrupted':'■', 'stopped':'■', 'done':'✓', 'unknown':'?'}.get(state)
                title_w = bw - 24*s
                if symbol:
                    label = symbol + ' ' + result_word(state)
                    label_w = self.measure(label, 12*s) + 6*s
                    title_w -= label_w + 6*s
                    self.text(label, bx + title_w + 6*s, cy, label_w, 30*s, 12*s, A(th['ink2']), 'ui', False, 2)
                self.text(job_title(job) or job['id'], bx, cy, title_w, 30*s, 13*s, A(th['ink']), 'ui', True)
                self.chevron(bx + bw - 7*s, cy + 15*s, 5*s, A(th['ink2']), s)
                cy += 30*s
            if sec.get('pages', 1) > 1:
                for n, glyph in ((-1, '‹'), (1, '›')):
                    page = sec['page'] + n
                    if 0 <= page < sec['pages']:
                        xx = bx if n < 0 else bx + bw - 38*s
                        if self.hit_rect(L, xx, cy, 38*s, 30*s, ('choice_page', page), origin):
                            self.fill_round(xx, cy, 38*s, 30*s, 8*s, A(th['hover']))
                        self.text(glyph, xx, cy, 38*s, 30*s, 16*s, A(th['accent']), 'ui', False, 1)
                cy += 30*s
            draw_feedback(cy)
            return
        r = sec['current']
        history = sec.get('timeline') or ()
        guests = [] if info.get('data_error') else list((info.get('guests') or {}).values())
        if r:
            if self.hit_rect(L, bx - 6*s, cy - 2*s, bw + 12*s, 26*s, ('open', '#job=' + r['id']), origin):
                self.fill_round(bx - 6*s, cy - 2*s, bw + 12*s, 26*s, 8*s, A(th['hover']))
            state = r.get('state')
            if info.get('data_error') or state in ('queued', 'running'):
                label, color = self.card_status(run if r in run else [r], now, th, len(guests))
            else:
                label, color = result_word(state), self.text_tone(th, self.state_tone(state))
            sw = min(bw*.42, self.measure(label, 11*s) + 3*s)
            sx = bx + bw - 16*s - sw
            self.text(job_title(r) or r['id'], bx, cy, sx - bx - 14*s, 24*s, 14*s, A(th['ink']), 'ui', True)
            if state == 'queued' and not info.get('data_error'):
                self.status_mark('wait', sx - 7*s, cy + 12*s, 9*s, th, s, a)
            else:
                self.dot(sx - 6*s, cy + 12*s, 5*s, A(color))
            self.text(label, sx, cy, sw, 24*s, 11*s, A(color), 'ui', False, 2)
            self.chevron(bx + bw - 7*s, cy + 12*s, 5*s, A(th['ink2']), s)
            cy += 25*s
            terminal = state in RESULT_WORDS
            updated = parse_time(r.get('updated')) if r.get('progress_detail') else None
            if (history and state != 'queued' and not r.get('ag_starting') and (not terminal or history[-1][1] in ('answer', 'summary', 'error', 'fetched'))
                    and not (updated and history[-1][0] < updated)):
                self.timeline_row(history[-1], bx, cy, bw, s, th, a)
            else:
                partial = as_dict(r.get('progress_detail')).get('stage') == 'partial'
                status = job_line(r, self.wall_time(now)) if not terminal or partial else result_word(state)
                self.text(status, bx, cy, bw, 20*s, 12*s, A(th['ink2']))
        elif guests:                 # 只有访客在干活：话题名当标题，写「进行中 N 项」，第二行是它的名字和用时
            g = guests[0]
            link = thread_target(g.get('job'))
            if link and self.hit_rect(L, bx - 6*s, cy - 2*s, bw + 12*s, 26*s, ('open', link), origin):
                self.fill_round(bx - 6*s, cy - 2*s, bw + 12*s, 26*s, 8*s, A(th['hover']))
            label, color = self.card_status([], now, th, len(guests))
            sw = min(bw*.42, self.measure(label, 11*s) + 3*s)
            sx = bx + bw - 16*s - sw
            self.text(g['topic'] or name_of(g['id']), bx, cy, sx - bx - 14*s, 24*s, 14*s, A(th['ink']), 'ui', True)
            self.dot(sx - 6*s, cy + 12*s, 5*s, A(color))
            self.text(label, sx, cy, sw, 24*s, 11*s, A(color), 'ui', False, 2)
            if link:
                self.chevron(bx + bw - 7*s, cy + 12*s, 5*s, A(th['ink2']), s)
            cy += 25*s
            self.text(f"{name_of(g['id'])} · {clock_text(self.wall_time(now) - g['since'])}", bx, cy, bw, 20*s, 12*s, A(th['ink2']))
        else:
            status, col = self.card_status(run, now, th)
            if run:
                dot = 'bad' if info.get('data_error') else 'ink2' if all(j.get('state') == 'queued' for j in run) else 'accent'
                self.dot(bx + 3*s, cy + 12*s, 6*s, A(th[dot]))
            self.text(status, bx + (12*s if run else 0), cy, bw - 12*s, 24*s, 14*s, A(col), 'ui', True)
            cy += 25*s
            self.text(self.today_text(info.get('today') or 0), bx, cy, bw, 20*s, 12*s, A(th['ink2']))
        cy += 30*s
        cy = self.card_members(L, S, th, now, bx, cy, bw, s, a, origin)
        if sec.get('history_slots', max(0, len(history) - 1)):
            cy += 8*s
        for row in history[:-1]:
            self.timeline_row(row, bx, cy, bw, s, th, a)
            cy += 18*s
        cy += 18*s * max(0, sec.get('history_slots', 0) - max(0, len(history) - 1))
        if sec.get('topics'):
            cy += 14 * s
            self.text(tr('card.handoffs'), x + P, cy, 200*s, 16*s, 11*s, A(th['ink3']))
            cy += 20 * s
            for row in sec['topics']:
                self.timeline_row(row, x + P, cy, w - 2*P, s, th, a)
                cy += 18 * s
        # 最近会商
        if sec['recent']:
            cy += 14 * s
            self.text(tr('card.recent'), x + P, cy, 200 * s, 16 * s, 11 * s, A(th['ink3']))
            cy += 20 * s
            for j in sec['recent']:
                hov = self.hit_rect(L, x + P - 6 * s, cy, w - 2 * P + 12 * s, 24 * s, ('open', '#job=' + j['id']), origin)
                if hov:
                    self.fill_round(x + P - 6 * s, cy, w - 2 * P + 12 * s, 24 * s, 8 * s, A(th['hover']))
                self.status_mark(j.get('state') or 'unknown', x + P + 5*s, cy + 12*s, 10*s, th, s, a)
                meta = recent_meta(j, self.wall_time(now))
                mw = self.measure(meta, 11 * s)
                self.text(job_title(j) or j.get('id', ''), x + P + 14 * s, cy, w - 2 * P - 14 * s - mw - 16 * s, 24 * s, 12.5 * s, A(th['ink']))
                self.text(meta, x + w - P - mw - 2 * s, cy, mw + 2 * s, 24 * s, 11 * s, A(th['ink3']), 'ui', False, 2)
                cy += 24 * s
        # 底部：打开工作室 · 统计 · 刷新 …… 更新时间
        draw_feedback(cy)
        cy += 12 * s
        if not feedback:
            gdip.GdipSetSolidFillColor(self.brush, A(th['divider']))
            gdip.GdipFillRectangle(self.gfx, self.brush, F(x + P), F(cy), F(w - 2 * P), F(max(1.0, s)))
        cy += (1 + 8) * s
        bx = x + P - 10 * s
        for label, act, col, bold in ((tr('card.studio'), ('open', '#studio=1'), th['accent'], True), (tr('card.stats'), ('open', '#view=flow'), th['ink2'], False),
                                      (tr('card.refresh'), ('refresh',), th['ink2'], False)):
            bw = self.measure(label, 12 * s, 'ui', bold) + 20 * s
            if self.hit_rect(L, bx, cy, bw, 28 * s, act, origin):
                self.fill_round(bx, cy, bw, 28 * s, 8 * s, A(th['hover']))
            self.text(label, bx + 10 * s, cy, bw, 28 * s, 12 * s, A(col), 'ui', bold)
            bx += bw + 2 * s
        gen = str(info.get('generated') or '')[11:16]
        note = (self.data_status() if info.get('data_error') else tr('card.refreshed') if now - self.__dict__.get('refreshed_at', 0) < 2.0
                else tr('card.updated', t=gen) if gen else '')
        if note and not feedback:
            self.text(note, bx, cy, max(1, x+w-P-bx), 28*s, 10.5*s, A(th['ink3']), 'ui', False, 2)

    def timeline_row(self, row, x, y, width, s, th, alpha):
        ts, k, sender, target, label = row
        edge = x + width
        ink = with_alpha(th['ink2'], alpha)
        try:
            stamp = time.strftime('%H:%M', time.localtime(ts))
        except (ValueError, OSError, OverflowError):
            stamp = '–'
        self.text(stamp, x, y, 39*s, 18*s, 10*s, ink, 'num')
        x += 42*s
        for i, e in enumerate((sender, target) if target else (sender,)):
            if i:
                self.text('→', x, y, 17*s, 18*s, 11*s, ink)
                x += 18*s
            name = tr('live.' + e) if e in ('user', 'system') else self.member(e)['name']
            self.dot(x + 3*s, y + 9*s, 5*s, with_alpha(self.ident(e, th, True), alpha))
            x += 10*s
            w = min(100*s, self.measure(name, 11*s, 'numb') + 2*s)
            self.text(name, x, y, w, 18*s, 11*s, with_alpha(th['ink'], alpha), 'numb')
            x += w + 6*s
        self.text(tr('live.' + k) + (' · ' + label if label else ''), x, y, max(1, edge-x), 18*s, 11*s, ink)

    def card_status(self, tasks, now, th, extra=0):
        """卡片右上角：真实总数「2 进行 · 1 排队 · 1 交出」。extra 是交出去还没带回的访客数。"""
        if self.info.get('data_error'):
            return tr('data.failed'), th['text_bad']
        queued = sum(j.get('state') == 'queued' for j in tasks)
        counts = [tr(key, n=n) for key, n in (('card.running', len(tasks) - queued), ('card.queued', queued), ('card.out', extra)) if n]
        if counts:
            return ' · '.join(counts), th['accent'] if len(tasks) > queued else th['ink2']
        if self.ag_start_label('antigravity'):
            if self.info['S']['antigravity'] == 'wait':
                return tr('live.handoff'), th['ink2']
            return state_word('error'), th['text_bad']
        return (tr('card.just'), th['ink2']) if self.results and now < self.done_until else (tr('card.idle'), th['ink3'])

    def state_label(self, e, S, now=None):
        """这一位此刻在做什么（卡片右上角那几个字）和它的颜色档。"""
        st = S.get(e, 'idle')
        if label := self.ag_start_label(e):
            return label, self.state_tone(st)
        wall = self.wall_time(time.time() if now is None else now)
        if (q := (self.info.get('quiet') or {}).get(e)) and st in WORKING:    # 很久没动静：说出来，不再假装在忙
            return tr('quiet', t=span_text(q)), 'ink2'
        if e in self.activities:
            return tr('live.' + self.activities[e]), 'accent'
        guest = (self.info.get('guests') or {}).get(e)
        if guest and st == 'out':          # 交出去了：静止的信封加已过时间
            return ' · '.join((state_word('out'), span_text(wall - guest['since']))), 'ink2'
        if guest and st in WORKING:        # 访客：话题名和已用时间，没有话题名就只写时间
            return ' · '.join(filter(None, (guest['topic'], clock_text(wall - guest['since'])))), 'accent'
        if st in ('idle', 'sleep', 'off') and (note := self.pace_note(e)):    # 按现在的速度会在重置前用完
            return note, 'warn'
        word = ((self.info.get('say') or {}).get(e) if st not in (*RESULT_WORDS, 'idle', 'sleep', 'off', 'unavailable') else None) or state_word(st)
        if st == 'wait' and is_queue_word(word):
            word = tr('say.queued')
        return word, (self.state_tone(st) if st not in ('idle', 'sleep', 'off') else 'ink3')

    def pace_note(self, e):
        """这一位照现在的速度会在重置前用完的话（读不到、不会用完都是 None）；只看发布的额度窗口。"""
        if 'quota_view' not in self.info:
            return None
        at = self.wall_time(time.time())       # 用此刻的时间：睡眠醒来后，不写已经过去的时刻
        for row in (self.info.get('wins') or {}).get(e) or ():
            if text := pace_text(row, at):
                return text
        return None

    def member_sub(self, e):
        """名字后面的灰字：默认模型 · 套餐（读得到的话）。"""
        models, plans = self.info.get('models') or {}, self.info.get('plans') or {}
        plan = PLAN_NAMES.get(str(plans.get(e) or '').lower(), str(plans.get(e) or '').title())
        parts = str(models.get(e) or '').split(' · ')
        auto = {'zh': '自动', 'en': 'Auto', 'ko': '자동'}[LANG]
        model = ' · '.join(dict.fromkeys(auto if v == 'auto' else v for v in parts if v))
        return ' · '.join(v for v in (model, plan) if v)

    def tab(self, e, th, x, cy, h, s, a):
        """成员标记：名字左边一道身份色的竖条（跟着配色方案，和面板、数据图里这位的颜色一样）。"""
        self.fill_round(x, cy - h / 2, 3 * s, h, 1.5 * s, with_alpha(self.ident(e, th), a))

    def card_members(self, L, S, th, now, bx, cy, bw, s, a, origin):
        """每位成员一行，指到该行时在同一行右侧展开窗口、用量及重置时间。"""
        A = lambda c: with_alpha(c, a)
        sec = L['card_sec']
        members = sec.get('members', self.agents)
        rh = (DENSE_ROW if sec.get('dense') else 40) * s
        bh = 8*s + rh * len(members)
        self.fill_round(bx, cy, bw, bh, 12*s, A(th['block']))
        self.stroke_round(bx+.5, cy+.5, bw-1, bh-1, 12*s, A(th['divider']))
        for i, e in enumerate(members):
            ry = cy + 4*s + rh*i
            if i:
                self.fill_round(bx + 37*s, ry, bw - 49*s, max(1., .7*s), .35*s, A(th['divider']))
            L['member_rows'].append((e, (bx, ry, bw, rh)))
            hovered = self.hit_rect(L, bx + 3*s, ry, bw - 6*s, rh, ('member', e), origin)
            if hovered:
                self.fill_round(bx + 3*s, ry, bw - 6*s, rh, 8*s, A(th['hover']))
            mid = ry + rh/2
            self.tab(e, th, bx + 5*s, mid, 16*s, s, a)
            self.member_icon(e, bx + 21*s, mid, max(1, round(16*s)), a, th)
            left, right = bx + 37*s, bx + bw - 12*s
            name = self.member(e)['name']
            nw = min(self.measure(name, 13*s, 'numb') + 3*s, bw*.35)
            self.text(name, left, ry, nw, rh, 13*s, A(th['ink']), 'numb')
            left += nw + 10*s
            rows = [] if e in GUESTS else self.engine_rows(e) if hovered else None    # 访客没有额度：悬停时照样写它在做什么，不写「未知」
            if hovered and sec.get('quota_detail', True) and rows:
                cols = (len(rows) + 1) // 2
                cw = (right - left) / cols
                for n, row in enumerate(rows):
                    xx = left + (n // 2)*cw
                    hh = rh / min(2, len(rows))
                    yy = ry + (n % 2)*hh
                    if 'note' in row:
                        self.text(row['note'], xx, yy, cw, hh, 11*s, A(th['ink2']), 'ui', False, 2)
                        continue
                    if 'old_used' in row or row.get('historical'):
                        detail = quota_history(row)
                        stamp = str(row.get('at') or '')
                        if stamp and hh >= 2 * math.ceil(11 * s):
                            label, _, tail = detail.partition(stamp)
                            self.text(label.rstrip(' ·'), xx, yy, cw, hh / 2, 11*s, A(th['ink2']), 'ui', False, 2)
                            self.text(stamp + tail, xx, yy + hh / 2, cw, hh / 2, 10*s, A(th['ink2']), 'ui', False, 2)
                        else:
                            self.text(detail, xx, yy, cw, hh, 11*s, A(th['ink2']), 'ui', False, 2)
                        continue
                    used = row['used']
                    value = tr('win.left', n=row['left']) if 'left' in row else '--' if used is None else f'{used}%'
                    label = row['name'] + '  ' + value
                    pace = pace_text(row, self.wall_time(now)) if 'quota_view' in self.info else ''
                    reset = pace or reset_text(row.get('reset'), self.wall_time(now))     # 照这样什么时候用完（不会用完就是重置时间）
                    rw = min(self.measure(reset, 10.5*s) + 4*s, cw*(.8 if pace else .57)) if reset else 0
                    self.text(label, xx, yy, cw-rw, hh, 11*s, A(self.text_tone(th, level(used))), 'ui', False, 2)
                    if reset:
                        self.text(reset, xx+cw-rw+3*s, yy, rw-3*s, hh, 10.5*s, A(th['text_warn'] if pace else th['ink2']), 'ui', False, 2)
            else:
                word, tone = self.state_label(e, S, now)
                why = (self.info.get('avail') or {}).get(e)
                if why and S.get(e, 'idle') in ('off', 'sleep', 'idle'):
                    word = why
                ww = min(self.measure(word, 11*s) + 3*s, max(0, right - left))
                word_left = right - ww
                if S.get(e) == 'wait' and word_left - left >= 12*s:
                    self.status_mark('wait', word_left - 7*s, mid, 9*s, th, s, a)
                    word_left -= 12*s
                self.text(word, right-ww, ry, ww, rh, 11*s, A(self.text_tone(th, tone)), 'ui', False, 2)
                sub = self.member_sub(e)
                if sub and word_left - left > 28*s:
                    self.text(sub, left, ry, word_left - left - 8*s, rh, 11*s, A(th['ink2']))
        return cy + bh

    # ------------ 一帧
    def cursor(self):
        pt = W.POINT()
        return (pt.x, pt.y) if u32.GetCursorPos(ctypes.byref(pt)) else None

    def visible_layers(self, L):
        layers = []
        if self.hide_k < .999 and not L.get('only_mail'):
            layers.append('strip')
        if L.get('bar') and self.hide_k > .01:
            layers.append('bar')
        if self.toast_a > .01 and L.get('toast'):
            layers.append('toast')
        if getattr(getattr(self, 'flights', None), 'active', None) and not L.get('only_mail'):
            layers.append('flights')
        if self.peek_a > .01 and L.get('peek') and self.card < .6:
            layers.append('peek')
        if self.card > .01 and L.get('card'):
            layers.append('card')
        if L.get('envelope'):
            layers.append('envelope')
        if L.get('hint'):
            layers.append('hint')
        return layers

    def hit_areas(self, L):
        """按从上到下的顺序列出接收点击的区域。阴影、飞行和只供悬停的桥不接收点击。"""
        for layer in reversed(self.visible_layers(L)):
            if layer in ('hint', 'envelope'):
                yield layer, L[layer]
            elif layer == 'card' and self.card > .5:
                start = L.get('card_from', L['card'])
                yield layer, tuple(lerp(a, b, self.card) for a, b in zip(start, L['card']))
            elif layer in ('peek', 'toast'):
                progress = self.peek_a if layer == 'peek' else self.toast_a
                if progress > .5:
                    full, visible = L[layer]
                    (x, y, w, h), _ = self.slide(L, full, visible, progress)
                    vx, vy, vw, vh = visible
                    left, top = max(x, vx), max(y, vy)
                    yield layer, (left, top, min(x + w, vx + vw) - left, min(y + h, vy + vh) - top)
            elif layer == 'strip' and self.hide_k < .5:
                yield layer, L['pill']

    def hit(self, pt):
        L = self.L
        if not L or not pt:
            return None
        for layer, area in self.hit_areas(L):
            if not inside(area, *pt):
                continue
            if layer == 'hint':
                return L.get('hint_zone')
            if layer == 'card':
                for n, (r, _) in enumerate(L.get('hits') or ()):
                    if inside(r, *pt):
                        return f'card:{n}'
            if layer == 'strip':
                for e, rect in zip(L.get('agents') or self.agents, L['rows']):
                    if inside(rect, *pt):
                        return 'row:' + e
            return layer
        if self.card > .5 and inside(L.get('bridge'), *pt):
            return 'bridge'
        if inside(L.get('bar_hit'), *pt):
            return 'bar'
        return None

    def track(self, now, S, show):
        """鼠标悬停：停在某一家上 0.4 秒伸出那一行小字，移到小字上展开卡片，离开 0.2 秒收起；提示条被指着时不计时；自动隐藏。"""
        dt, self.last_tick = max(0.0, now - self.last_tick), now
        pt = self.cursor() if (show and self.visible) else None
        self.cursor_pt = pt
        zone = self.hit(pt) if pt else None
        self.zone = zone
        if self.reading_notice() and self.toast:
            self.toast['until'] += dt
        if self.press:
            return
        if not show:
            self.peek_on = self.card_on = False
            self.dwell = (None, now)
            return
        eng = zone[4:] if zone and zone.startswith('row:') else None
        if eng != self.dwell[0]:
            self.dwell = (eng, now)
        toasting = bool(self.toast and not self.toast.get('deferred') and now < self.toast['until'])
        if eng and not (toasting and eng == self.toast.get('engine')) and not self.card_on and (self.peek_on and self.peek_a > 0.5 or now - self.dwell[1] >= HOVER_DELAY):
            self.peek_eng, self.peek_on = eng, True
        if zone == 'peek' and self.peek_a > 0.6:
            self.card_on, self.peek_on = True, False
        if zone:
            self.away = None
        elif self.away is None:
            self.away = now
        if self.away is not None and now - self.away >= COLLAPSE_DELAY:
            self.peek_on = self.card_on = False
            self.choice_jobs = ()
        edge = bool((self.drag_slot or self.slot or {}).get('edge'))
        if not (self.autohide and edge) or now < getattr(self, 'preview_until', 0):
            self.tucked = False
        elif zone == 'envelope' and self.hide_k > .5 and not self.card_on:
            self.tucked = True
        elif zone or self.card_on or self.peek_on or toasting:
            self.tucked = False
        elif self.away is not None and now - self.away >= TUCK_DELAY:
            self.tucked = True

    def advance(self, now, show):
        self.card_tw.to(1.0 if (self.card_on and show) else 0.0, now)
        want_toast = (show and bool(self.toast and not self.toast.get('deferred') and now < self.toast['until'])
                      and not self.reading_details() and not self.tucked)
        self.peek_tw.to(1.0 if self.peek_on and show and not self.card_on and not want_toast else 0.0, now)
        self.toast_tw.to(1.0 if want_toast else 0.0, now)
        self.hide_tw.to(1.0 if self.tucked else 0.0, now)
        self.card, self.peek_a, self.toast_a, self.hide_k = (t.value(now) for t in (self.card_tw, self.peek_tw, self.toast_tw, self.hide_tw))
        if self.toast and not self.toast.get('deferred') and now > self.toast['until'] and self.toast_a == 0:
            self.toast = None
        if not self.peek_on and not self.card_on and self.peek_a == 0 and self.card == 0:
            self.peek_eng = None

    def settle(self):
        """（截图、测试用）所有过渡直接走到终点。"""
        for t in (self.alpha_tw, self.card_tw, self.peek_tw, self.toast_tw, self.hide_tw):
            t.settle()

    def theme(self, now):
        if now - self.theme_at > 1.0:
            self.theme_at = now
            self.theme_name = 'light' if reg_dword(r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize', 'SystemUsesLightTheme', 0) else 'dark'
        return self.theme_name

    def pace(self, ms):
        """动画用 16 毫秒，悬停用 33 毫秒，工作用 50 毫秒。鼠标进入直接唤醒静止的小窗。"""
        if self.hwnd and ms != self.interval:
            self.interval = ms
            u32.SetTimer(self.hwnd, 1, ms, None)

    def wall_time(self, fallback):
        return getattr(getattr(self, '_reader', None), 'wall_time', fallback)

    def paint(self, now, wall_now=None):
        self._reader.frame = self._latest_info
        self._reader.wall_time = now if wall_now is None else wall_now
        try:
            if 'quota_view' in self._reader.frame:
                self._reader.frame = self.quota_frame(self._reader.frame, self._reader.wall_time)
            self.paint_frame(now)
        finally:
            del self._reader.frame
            del self._reader.wall_time

    def quota_frame(self, info, wall):
        source, start, deadline, frame = getattr(self, '_dated_quota', (None, 0, 0, None))
        if source is info and start <= wall < deadline:
            return frame
        view = as_dict(info['quota_view'])
        boundaries = (row.get(key) for rows in view.values() if isinstance(rows, list)
                      for row in rows if isinstance(row, dict) for key in ('at', 'stale_at', 'gone_at'))
        deadline = min((t for t in boundaries if finite_number(t) and t > wall), default=math.inf)
        wins = published_windows(view, wall)
        frame = dict(info, wins=wins, quota=quota_left(info, wall, wins))
        self._dated_quota = info, wall, deadline, frame
        return frame

    def glass_hide(self):
        if self.glass:
            self.glass.hide()

    def glass_rect(self, L, now):
        """这一帧毛玻璃该在哪（屏幕像素），不该有就是 None：只在贴边、小窗基本显出来时；自动隐藏滑出屏幕的那部分裁掉，
        免得模糊透到旁边那块屏幕上。"""
        if not (self.glass and L.get('edge') and self.hwnd and self.alpha >= .6 and self.glass.available(now)):
            return None
        px, py, pw, ph = L['pill']
        wl, wt, wr, wb = L['work']
        x0, y0, x1, y1 = max(px, wl), max(py, wt), min(px + pw, wr), min(py + ph, wb)
        return (x0, y0, x1 - x0, y1 - y0) if x1 - x0 >= 4 and y1 - y0 >= 4 else None

    def hide_visual(self):
        if self.visual_shown:
            u32.ShowWindow(self.visual, 0)
            self.visual_shown = False

    def present(self, L):
        """HTTRANSPARENT 只能转给同线程窗口。有阴影或飞行时，让整幅画面点穿，
        原窗口只在可点击区域留 1/255 的 alpha。两层复用同一画布，普通胶囊仍只提交一次。"""
        wx, wy, ww, wh = L['win']
        pos, size, src = W.POINT(wx, wy), W.SIZE(ww, wh), W.POINT(0, 0)
        bf = BLENDFUNCTION(0, 0, int(255 * min(1.0, self.alpha)), 1)
        args = (None, ctypes.byref(pos), ctypes.byref(size), self.mem, ctypes.byref(src), 0, ctypes.byref(bf), 2)
        effects = any(layer in ('flights', 'toast', 'peek', 'card') for layer in self.visible_layers(L))
        if effects and not self.visual:
            # WS_EX_LAYERED | WS_EX_TRANSPARENT。归主窗口所有，跟随主窗口销毁。
            self.visual = u32.CreateWindowExW(EX_STYLE | 0x20, 'STATIC', '', WS_POPUP, 0, 0, 1, 1, self.hwnd, None, None, None)
        if effects and self.visual and u32.UpdateLayeredWindow(self.visual, *args):
            if not self.visual_shown:
                u32.ShowWindow(self.visual, 8)
                self.visual_shown = True
            gdip.GdipGraphicsClear(self.gfx, 0)
            radii = {'strip': L['radius'], 'hint': 7 * L['sc'], 'card': CARD_R * L.get('card_sc', 1)}
            for layer, (x, y, w, h) in self.hit_areas(L):
                self.fill_round(x - wx, y - wy, w, h, radii.get(layer, h / 2), 0x01000000)
            return u32.UpdateLayeredWindow(self.hwnd, *args)
        ok = u32.UpdateLayeredWindow(self.hwnd, *args)     # 先让主窗口拿回整幅画面，再收起上面那层：中间不留空白的一帧
        self.hide_visual()
        return ok

    def paint_frame(self, now):
        if self.assets_dirty:            # 头像换了：先丢掉缩放好的旧图
            self.reload_assets()
        if self.visible:
            self.zone = self.hit(self.cursor())
        show, S = self.wanted(now)
        slot = self.drag_slot or self.slot
        info = self.info
        wall_now = self.wall_time(now)
        if info is not self.live_info:
            self.live_info = info
            fields = {k: v for k, v in info.items() if k not in ('read_at', 'live')}
            if fields != getattr(self, '_display_data', None):
                self._display_data = fields
            jobs = info['live'] if 'live' in info else timeline_sources(info, wall_now)
            flows = [] if info.get('data_error') else self.live_activity.update(jobs, info['running'], wall_now)
            can_wake = self.mode == 'auto' and slot and not self.hide_for_fullscreen
            for event in flows:
                wake = can_wake and event['k'] in ('handoff', 'return', 'fetched')
                self.flights.push(event, now, bool((show or wake) and not self.tucked), wall_now=wall_now)
            self.flights.drop_finished(info.get('outcomes', {}))
        self.activities = {} if info.get('data_error') else self.live_activity.current(wall_now)
        if info.get('ag_start'):
            self.activities.pop('antigravity', None)
        for e in self.activities.keys() & S.keys():
            if S[e] not in WORKING:
                S[e] = 'run'
        if slot and self.mode != 'off' and not self.hide_for_fullscreen and (self.flights.pending or self.flights.active):
            show = True
        self.track(now, S, show)
        self.advance(now, show)
        exposed = show and not self.tucked and self.hide_k < .5
        animate = animations_enabled() if exposed and (self.flights.pending or self.flights.active) else True
        self.flights.tick(now, exposed, animate, wall_now=wall_now)
        self.alpha_tw.to(1.0 if show else 0.0, now)
        self.alpha = self.alpha_tw.value(now)
        if self.card <= 0.01:
            self.drop_card_cache()       # 卡片收起来了：缓存图（好几 MB）马上还掉
        tweening = any(t.busy() for t in (self.alpha_tw, self.card_tw, self.peek_tw, self.toast_tw, self.hide_tw)) or bool(self.press)
        agents = self.agents
        if self.alpha <= 0.001 and not show:
            self.pace(250 if info.get('running') else 1000)
            self.last_sig = None
            self.hide_visual()
            if self.visible:
                u32.ShowWindow(self.hwnd, 0)
                self.visible = False
            self.glass_hide()
            if self.mode != 'always' and now - self.idle_since > IDLE_EXIT and not self.toast and not self.user_unread_ids():
                self.quit_soon()
            return
        tucked_sig = None
        mail_ids = self.user_unread_ids()
        mail_state = self.mail_state(now, mail_ids)
        alert = any(j.get('alert') for j in self.unread)
        if self.tucked and self.hide_k >= .999 and not tweening:
            reader = (mail_ids, alert, self.zone) + (mail_state if mail_ids else ())
            tucked_sig = ('tucked', slot, self.size, agents, LANG, self.theme(now), reader, self.palette)
            self.pace(250 if self.flights.pending or info.get('running') else 500)
            if self.visible and self.last_sig == tucked_sig:
                return
        labels = {e: self.strip_label(e) for e in agents}
        self.label_fades = {e: v for e, v in self.label_fades.items() if e in labels and now - v[1] < .24}
        for e, label in labels.items():
            if e in self.last_labels and self.last_labels[e] != label:
                self.label_fades[e] = (self.last_labels[e], now)
        self.last_labels = labels
        card_open = self.card > .01
        timeline = (tuple(self.live_activity.rows.items()), tuple(self.live_activity.topic_rows.values())) if card_open else None
        peek = tuple(self.peek_runs(self.peek_eng, S)) if self.peek_eng else None
        hint_zone = self.zone if self.zone in ('toast', 'envelope') else None
        choices = (getattr(self, 'choice_jobs', ()), getattr(self, 'choice_page', 0))
        layout_key = (slot, mail_ids, alert, mail_state, self.config_error, hint_zone, choices, peek, self.mode, self.card_on,
                      self.size, self.gap, now < getattr(self, 'done_until', 0), now < getattr(self, 'preview_until', 0),
                      self.autohide, self.hide_k, agents, labels, self.peek_eng,
                      self.peek_a > .01, self.toast_a > .01, self.toast and (self.toast.get('id'), self.toast.get('engine'),
                      self.toast.get('text'), self.toast.get('more'), self.toast.get('deferred'), now < self.toast['until']), card_open, LANG,
                      self._display_data if card_open or self.peek_eng or self.toast else None,
                      timeline)
        if layout_key != getattr(self, '_layout_key', None):
            self._base_layout = self.layout(slot, now, S, with_card=card_open) if slot else None
            self._layout_key = layout_key
        L = self._base_layout
        if not L:
            self.hide_visual()
            if self.visible:
                u32.ShowWindow(self.hwnd, 0)
                self.visible = False
            self.glass_hide()
            self.last_sig = None
            self.pace(250)
            return
        if self.flights.active:
            L = dict(L)
            expand_flight_window(L, self.flights.active)
        sc0 = L['sc']
        cheering = any(self.cheer_offset(e, now, sc0)[2] is not None for e in self.cheer)
        tweening = tweening or cheering                                  # 刚结束的那一下要 60 帧才顺
        lively = any(S.get(e) in WORKING or S.get(e) == 'verify' for e in agents)
        near = self.zone is not None or (self.away is not None and now - self.away < 1.0) or (self.dwell[0] is not None)
        animated = self.flights.active or self.label_fades
        if tucked_sig is None:
            self.pace(16 if tweening or (animated and exposed) else 33 if near else 50 if lively else 500)
        theme = self.theme(now)
        th = THEMES[theme]
        sc = L['sc']
        glass_rect = self.glass_rect(L, now)
        self.glass_live = glass_rect is not None
        motion = tuple((self.bob(e, S.get(e), now, sc), round(self.blink(e, now), 1) if S.get(e) in WORKING else 0,
                        self.cheer_offset(e, now, sc) if S.get(e) in ('done', 'error') and e in self.cheer else None,
                        self.beat(now) if S.get(e) == 'verify' else 0) for e in agents)
        eyes = self.eye_sig(L, S, agents) if (self.cursor_pt and any(S.get(e) in WORKING for e in agents)) else None
        sig = (theme, (self.press or {}).get('zone'), (self.press or {}).get('moved'), choices, peek, L.get('envelope'), L.get('mail_alert'), L.get('mail_count'), L.get('only_mail'), L['win'], L['pill'], tuple(S.get(e) for e in agents), tuple(L['labels']), motion, eyes, round(self.alpha, 3), round(self.card, 3),
               round(self.peek_a, 3), round(self.toast_a, 3), round(self.hide_k, 3), self.zone, self.peek_eng, self.toast and self.toast.get('text'),
               self.card_feedback(now) if card_open else None,
               self._display_data if card_open or self.peek_eng else (info.get('wins'), info.get('avail'), info.get('members')),
               tuple(u['id'] for u in self.unread), tuple(j['id'] for j in info['running']), self.results[0]['id'] if self.results else None,
               tuple(self.activities.items()), now if animated and exposed else 0,
               timeline, self.tick(now) if card_open else 0,
               bool(self.drag_slot), self.refreshed_at, card_open and now - self.refreshed_at < 2.0, LANG, self.palette[0], glass_rect,
               tuple(sorted(self.palette[1].items())))
        if sig == self.last_sig:
            return
        wx, wy, ww, wh = L['win']
        self.ensure_surface(ww, wh)
        gdip.GdipGraphicsClear(self.gfx, 0x00000000)
        ox, oy = wx, wy
        self.draw_layers(L, S, th, now, ox, oy)
        if self._layout_key is None:    # 画到一半换了文字引擎，下一帧按新字宽重新布局
            self.drop_card_cache()
            return
        if self.hwnd and not self.present(L):
            return
        self.last_sig = tucked_sig or sig
        if glass_rect is None:
            self.glass_hide()
        elif not self.glass.show(glass_rect, self.hwnd, th['glass'], u32.FindWindowW('Shell_TrayWnd', None)):
            self.glass_live, self.last_sig = False, None      # 毛玻璃出不来：下一帧换实一点的底色重画
        self.bind_targets(L, now)
        self.L = L
        if self.hwnd and not self.visible:
            u32.ShowWindow(self.hwnd, 8)   # SW_SHOWNA：显示但不抢焦点
            self.visible = True

    def draw_layers(self, L, S, th, now, ox, oy):
        for layer in self.visible_layers(L):
            if layer in ('card', 'peek', 'toast') and not L['edge']:
                gdip.GdipSetClipRect(self.gfx, F(0), F(0), F(L['win'][2]), F(max(0, L['shore']-oy)), 0)
            if layer in ('peek', 'toast') and not L['across']:
                px, _, pw, _ = L['pill']
                if L['inward'][0] > 0:
                    cut = px + pw - ox
                    cx, width = cut, L['win'][2]-cut
                else:
                    cx, width = 0, px-ox
                gdip.GdipSetClipRect(self.gfx, F(cx), F(0), F(max(0,width)), F(L['win'][3]), 1)
            if layer == 'flights':
                draw_flights(self, L, th, now, ox, oy)
            elif layer in ('strip', 'card'):
                getattr(self, 'draw_' + layer)(L, S, th, now, ox, oy)
            else:
                getattr(self, 'draw_' + layer)(L, th, ox, oy)
            gdip.GdipResetClip(self.gfx)

    # ------------ 按住时锁定命中对象；从胶囊拖出时预览落边
    def begin_drag(self):
        pt = self.cursor()
        zone = self.hit(pt)
        if not zone or not self.slot:
            return
        px, py, pw, ph = self.L['pill']
        dpi = round(self.slot['scale'] * 96)
        metric = getattr(u32, 'GetSystemMetricsForDpi', None)
        threshold = tuple(max(1, metric(i, dpi) if metric else u32.GetSystemMetrics(i)) for i in (68, 69))
        grip = (pt[0] - px) / max(1, pw) if self.L['across'] else (pt[1] - py) / max(1, ph)
        self.press = dict(pt=pt, zone=zone, action=self.pointer_action(zone), grip=grip, moved=False,
                          dock=zone == 'strip' or zone.startswith('row:'), taskbar=not self.L.get('edge'),
                          threshold=threshold)
        u32.SetCapture(self.hwnd)
        self.pace(16)

    def move_drag(self, pt):
        press = self.press
        x, y = press['pt']
        threshold_x, threshold_y = press['threshold']
        if not press['moved'] and abs(pt.x - x) < threshold_x and abs(pt.y - y) < threshold_y:
            return
        press['moved'] = True
        if not press['dock']:
            return
        mon = monitor_info(u32.MonitorFromPoint(pt, 2))  # MONITOR_DEFAULTTONEAREST
        if not mon:
            return
        left, top, right, bottom = mon['work']
        if press['taskbar'] and not (left <= pt.x < right and top <= pt.y < bottom):
            self.drag_slot = None       # 拖回任务栏，撤回落边预览
            return
        dist = {'left': pt.x - left, 'right': right - pt.x, 'top': pt.y - top, 'bottom': bottom - pt.y}
        edge = min(dist, key=dist.get)   # 离哪条边最近就贴哪条边
        previous = self.drag_slot or self.slot
        if previous and previous.get('monitor') == mon['monitor'] and previous.get('edge') in dist and dist[previous['edge']] - dist[edge] < 0.12 * min(right - left, bottom - top):
            edge = previous['edge']      # 同一块屏幕上，离原来那条边没远出多少：不换边，免得在屏幕中间来回跳
        across = edge in ('top', 'bottom')
        pw, ph = self.pill_size(dict(mon, edge=edge), time.monotonic())[:2]
        long_, margin = (pw if across else ph), round(6 * mon['scale'])
        free = (right - left if across else bottom - top) - long_ - 2 * margin
        start = (pt.x - left if across else pt.y - top) - margin - press['grip'] * long_
        along = max(0.0, min(1.0, start / free)) if free > 0 else 0.5
        for snap in (0.0, 0.5, 1.0):     # 靠近两头或正中时吸过去
            if abs(along - snap) < 0.025:
                along = snap
        self.drag_slot = dict(mon, edge=edge, y=along)
        self.card_on = self.peek_on = False

    def end_drag(self, commit):
        press = self.press
        slot = self.drag_slot
        self.press = self.drag_slot = None
        if u32.GetCapture() == self.hwnd:
            u32.ReleaseCapture()
        if commit:
            if slot:
                self.apply_placement(slot)
            elif not press['moved'] and press['action'] and self.hit(self.cursor()) == press['zone']:
                self.act(press['action'])

    def apply_placement(self, slot):
        try:
            save_placement(slot)
        except (OSError, ValueError, council.CouncilError):
            self.drag_error_until = self.preview_until = time.monotonic() + PREVIEW_HOLD
            self.show_feedback('save.position')
        else:
            self.position, self.monitor, self.anchor = slot['edge'], slot['monitor'], slot['y']
            self.slot = slot

    def cancel_drag(self):
        if self.press:
            self.end_drag(False)

    # ------------ 打开面板（始终只用一个窗口）
    def open_panel(self, where=None, clicked=False):
        if getattr(self, 'demo_flow', False):
            return
        if where and where.startswith('#job='):
            jid = where[5:]
            where = '#job=' + quote(jid, safe='')
        else:
            jid = None             # #thread= 已经转义过
        if where and clicked:
            where += '&src=click'
        if PREVIEW:
            pending = self.__dict__.setdefault('preview_targets', [])
            pending.append((where, jid))
            if len(pending) == 1:
                threading.Thread(target=self.prepare_preview, daemon=True).start()
            return
        pending = self.__dict__.setdefault('formal_targets', [])
        pending.append((where, jid))
        if len(pending) == 1:
            threading.Thread(target=self.prepare_panel, args=(where,), daemon=True).start()

    def prepare_panel(self, where):
        ready = False
        try:
            if not council.panel_url(start=True):
                ready = False
            elif council.reuse_panel_window(activate=True):
                started = round(time.time(), 3)
                ready = council.request_nav(where) if where else True
                if ready is None:  # 兼容无回值的发布接口：核对页面实际轮询的快照。
                    nav = read_panel_source()[0].get('nav') or {}
                    ready = (nav.get('hash') == where and finite_number(nav.get('ts')) and nav['ts'] >= started)
            else:
                args = [sys.executable, '-X', 'utf8', os.path.join(HOME, 'council.py'), 'panel', '--app']
                subprocess.Popen(args + (['--goto', where] if where else []),
                                 cwd=HOME, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True, creationflags=0x8 | 0x200 | 0x08000000)
                ready = True
        except Exception:
            debug_log('打开面板')
        finally:
            if not self.hwnd or u32.PostMessageW(self.hwnd, WM_PANEL_READY, int(bool(ready)), 0) == 0:
                self.formal_targets = []

    def finish_panel_open(self, ready):
        _, jid = self.formal_targets.pop(0)
        if ready:
            self.await_receipt(jid)
        else:
            self.show_feedback('open.failed')
        if self.formal_targets:
            threading.Thread(target=self.prepare_panel, args=(self.formal_targets[0][0],), daemon=True).start()

    def await_receipt(self, jid):
        job = self.info.get('outcomes', {}).get(jid)
        if job and (not PREVIEW or job.get('u')):
            # 已经读过的预览结果没有新的交付回执，重开详情不再盖第二次章。
            self.__dict__.setdefault('opened_results', {})[jid] = (result_version(job), time.monotonic() + 30)
            self.refresh_req = True

    def prepare_preview(self):
        try:
            ensure_preview()
            ready = True
        except (OSError, ValueError, RuntimeError, HTTPException):
            debug_log('启动预览')
            ready = False
        if self.hwnd:
            u32.PostMessageW(self.hwnd, WM_PREVIEW_READY, int(ready), 0)

    def finish_preview_open(self, ready):
        targets, self.preview_targets = self.preview_targets, []
        if not ready:
            self.show_feedback('open.failed')
            return
        for where, jid in targets:
            try:
                if not where and focus_preview_window():
                    continue
                os.startfile(f'http://127.0.0.1:{preview_port()}/' + quote('面板.html') + (where or ''))
            except OSError:
                self.show_feedback('open.failed')
            else:
                self.await_receipt(jid)

    def bind_targets(self, L, now):
        L['strip_target'] = self.strip_target(now)
        L['toast_target'] = (('#job=' + self.toast['id'] if self.toast.get('id') else self.toast.get('target')) if self.toast else None)
        members = {e: [] for e in self.agents}
        bound = set()
        for job in self.info.get('running', ()):
            if job['id'] in bound:
                continue
            bound.add(job['id'])
            parties = set(job.get('engines') or ())
            parties.add(job.get('moderator_engine'))
            if job.get('kind') == 'ask':
                parties.update(ask_parties(job))
            for e in parties.intersection(members):
                members[e].append(job)
        results = getattr(self, 'results', ()) if now < getattr(self, 'done_until', 0) else ()
        for job in results:
            if job['id'] in bound:
                continue
            bound.add(job['id'])
            for e in result_members(job).intersection(members):
                members[e].append(job)
        L['member_targets'] = {e: tuple(jobs) for e, jobs in members.items()}
        outcomes = self.info.get('outcomes', {})
        unread = (outcomes[jid] for jid in self.user_unread_ids() if jid in outcomes)
        L['envelope_targets'] = tuple(sorted(unread, key=lambda j: j.get('state') not in ALERTS))

    def strip_target(self, now):
        running = self.info.get('running', ())
        if running:
            job = min(running, key=lambda j: (j.get('state') == 'queued', str(j.get('started') or '')))
            return '#job=' + job['id']
        if self.results and now < self.done_until:
            return '#job=' + self.results[0]['id']
        mail = self.user_unread_ids()      # 只数给用户的：发给 AI、AI 还没取的回信不在这里替它签收
        return '#job=' + mail[0] if mail else '#studio=1'

    def click_target(self, zone='strip'):
        if self.L and 'strip_target' in self.L:
            return self.L.get('toast_target') if zone == 'toast' else self.L['strip_target']
        if zone == 'toast':
            return (('#job=' + self.toast['id'] if self.toast.get('id') else self.toast.get('target')) if self.toast else None)
        return self.strip_target(time.monotonic())

    def pointer_action(self, zone):
        if not zone or not self.L:
            return None
        if zone.startswith('card:'):
            index = int(zone[5:])
            hits = self.L.get('hits', ())
            action = hits[index][1] if index < len(hits) else None
            if not action or action[0] != 'member':
                return action
            zone = 'row:' + action[1]
        if zone in ('strip', 'toast'):
            target = self.click_target(zone)
            return ('open', target) if target else None
        if zone == 'bar':
            return ('unfold',)
        if zone == 'envelope':
            jobs = self.L.get('envelope_targets', ())
        elif zone.startswith('row:') or zone == 'peek':
            e = self.peek_eng if zone == 'peek' else zone[4:]
            jobs = self.L.get('member_targets', {}).get(e, ())
            if not jobs:
                guest = (self.info.get('guests') or {}).get(e)
                return ('open', (thread_target(guest.get('job')) if guest else None) or '#studio=1')
        else:
            return None
        if len(jobs) > 1:
            return ('choose', jobs)
        return ('open', '#job=' + jobs[0]['id']) if jobs else None

    def card_feedback(self, now):
        message = getattr(self, 'feedback', None)
        if message and now < message[1]:
            return tr(message[0])
        return tr('config.failed') if self.config_error else None

    def show_feedback(self, key):
        until = time.monotonic() + PREVIEW_HOLD
        self.feedback = key, until
        self.preview_until = until
        self.toast = dict(id='', engine=None, tone='bad', text=tr(key), status=tr(key), until=until)
        self.last_sig = None

    def act(self, action):
        """卡片上的按钮、会商条目被点了。"""
        if action[0] == 'open':
            if self.toast and self.toast.get('ret') and action[1] == self.toast.get('target'):
                self.mark_return(self.toast['ret'])
            self.card_on = False
            self.choice_jobs = ()
            self.open_panel(action[1], clicked=True)
        elif action[0] == 'choose':
            self.choice_jobs = action[1]
            self.choice_page = 0
            self.card_on, self.peek_on, self.tucked = True, False, False
            self.away = None
        elif action[0] == 'choice_page':
            self.choice_page = action[1]
            self._layout_key = self.last_sig = None
        elif action[0] == 'unfold':
            self.tucked = False
        elif action[0] == 'refresh':     # 马上重新读一次数据（试用版只读，不会去改正式版的数据）
            self.refresh_req = True

    def set_mode(self, mode):
        if PREVIEW:
            return
        kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=HOME, close_fds=True, creationflags=0x08000000)
        subprocess.Popen([sys.executable, '-X', 'utf8', os.path.join(HOME, 'council.py'), 'taskbar', '--mode', mode], **kw)

    def set_position(self, pos):
        if pos in EDGES:
            base = self.slot or saved_monitor(u32.FindWindowW('Shell_TrayWnd', None), self.monitor)
            if base and base.get('work'):
                self.apply_placement(dict(base, edge=pos, y=self.anchor))
        elif pos == 'taskbar':
            try:
                save_prefs({'widget_position': 'taskbar'})
            except (OSError, ValueError, council.CouncilError):
                self.show_feedback('save.position')
                return
            self.position = 'taskbar'
            self.slot = self.find_slot()

    def set_autohide(self, on):
        try:
            save_prefs({'widget_autohide': bool(on)})
        except (OSError, ValueError, council.CouncilError):
            self.show_feedback('save.autohide')
            return
        self.autohide, self.tucked = bool(on), False

    def set_language(self, lang):
        """右键菜单里换界面语言：写进设置（正式版是 config.json 的 panel.lang，和面板设置页同一项；试用版写自己的位置文件）。"""
        if lang not in LANGS:
            return
        try:
            save_prefs({'lang': lang})
        except (OSError, ValueError, council.CouncilError):
            self.show_feedback('save.lang')
            return
        set_lang(lang, getattr(self,'hwnd',None))
        self.refresh_req = True          # 状态说明、额度窗口的名字下一次读数据时换成新语言
        self.drop_card_cache()
        self.last_sig = None

    def menu_items(self):
        """右键菜单有哪些项：[(命令, 文字, 打勾, 子菜单)]，None 是分隔线；文字按当前语言。另返回"靠哪一头"的几个位置。"""
        cur = self.mode
        edge = self.slot if self.slot and self.slot.get('edge') else None
        across = not edge or edge['edge'] in ('top', 'bottom')
        anchors = {6: (0., tr('menu.align_left') if across else tr('menu.align_top')), 7: (0.5, tr('menu.center')),
                   8: (1., tr('menu.align_right') if across else tr('menu.align_bottom'))}
        pos = self.position
        sides = [(c, tr('menu.dock_' + p), pos == p, None) for c, p in ((9, 'left'), (10, 'right'), (12, 'top'), (13, 'bottom'))]
        align = [(c, label, bool(edge and abs(edge['y'] - anchor) < .001), None) for c, (anchor, label) in anchors.items()]
        display = []
        if edge:
            display.append((14, tr('menu.autohide'), self.autohide, None))
        display.append((0, tr('menu.lang'), False, [(20 + i, LANG_NAMES[l], l == LANG, None) for i, l in enumerate(LANGS)]))
        if PREVIEW:
            display.append((5, tr('menu.close_preview'), False, None))
        else:
            display += [(2, tr('menu.auto'), cur == 'auto', None), (3, tr('menu.always'), cur == 'always', None), (4, tr('menu.off'), False, None)]
        items = [(1, tr('menu.panel'), False, None), (15, tr('menu.read_all'), False, None), None,
                 (11, tr('menu.taskbar'), pos == 'taskbar', None), (0, tr('menu.position'), False, sides),
                 (0, tr('menu.align'), False, align), (0, tr('menu.display'), False, display)]
        return items, anchors, edge

    def menu(self):
        items, anchors, edge = self.menu_items()
        # “全部看过”只管给用户的结果；发给 AI 的结果要等 AI 自己取走，不替它们签收。
        mine = set(self.user_unread_ids())
        unread = tuple(u for u in self.unread if u['id'] in mine and not u.get('to_ai'))
        outcomes = getattr(self, 'unread_outcomes', None) or self.info.get('outcomes', {})

        def build(entries):
            h = u32.CreatePopupMenu()
            for it in entries:
                if it is None:
                    u32.AppendMenuW(h, 0x800, 0, None)                         # MF_SEPARATOR
                elif it[3]:
                    flags = 0x10 | (1 if not edge and it[1] == tr('menu.align') else 0)
                    u32.AppendMenuW(h, flags, build(it[3]) or 0, it[1])
                else:
                    flags = 8 if it[2] else 0
                    u32.AppendMenuW(h, flags | (1 if it[0] == 15 and not unread else 0), it[0], it[1])
            return h
        m = build(items)
        pt = W.POINT()
        u32.GetCursorPos(ctypes.byref(pt))
        u32.SetForegroundWindow(self.hwnd)
        c = u32.TrackPopupMenu(m, 0x0100 | 0x0020 | 0x0002, pt.x, pt.y, 0, self.hwnd, None)
        u32.DestroyMenu(m)               # 子菜单跟着一起销毁
        if c == 1:
            self.open_panel()
        elif c == 15 and unread:
            # 菜单打开后可能有新回信。只签收打开时看见的编号与版本。
            snapshot = {u['id']: dict(outcomes[u['id']], result_version=u['version']) for u in unread
                        if u['id'] in outcomes and result_version(outcomes[u['id']]) == u['version']}
            if snapshot:
                threading.Thread(target=self.read_all, args=(snapshot,), daemon=True).start()
        elif c in (20, 21, 22):
            self.set_language(LANGS[c - 20])
        elif c in anchors and edge:
            self.apply_placement(dict(edge, y=anchors[c][0]))
        elif c in (9, 10, 11, 12, 13):
            self.set_position({9: 'left', 10: 'right', 11: 'taskbar', 12: 'top', 13: 'bottom'}[c])
        elif c == 14:
            self.set_autohide(not self.autohide)
        elif c == 5:
            self.quit_soon()
        elif c in (2, 3, 4):
            self.set_mode({2: 'auto', 3: 'always', 4: 'off'}[c])

    def read_all(self, outcomes):
        ok = self.mark_read(tuple(outcomes), snapshot={'outcomes': outcomes})
        if self.hwnd:
            u32.PostMessageW(self.hwnd, WM_READ_READY, int(ok), 0)

    def wndproc(self, h, msg, wp, lp):
        try:
            if msg in (WM_READ_READY, WM_REFRESH):
                self.refresh_req = True
                if msg == WM_READ_READY and not wp:
                    self.show_feedback('read.failed')
                return 0
            if msg == WM_PANEL_READY:
                self.finish_panel_open(bool(wp))
                return 0
            if msg == WM_PREVIEW_READY:
                self.finish_preview_open(bool(wp))
                return 0
            if msg == 0x0084 and self.L:  # WM_NCHITTEST
                pt = ctypes.c_short(lp & 0xFFFF).value, ctypes.c_short((lp >> 16) & 0xFFFF).value
                if self.hit(pt) is None:
                    return -1  # HTTRANSPARENT
            if msg in (WM_TIMER, WM_MOUSEMOVE, WM_LBUTTONUP) and self.press and u32.GetAsyncKeyState(0x1B) & 0x8000:
                self.cancel_drag()       # 小窗没有键盘焦点，只在按住期间检查 Esc
            if msg == WM_TIMER:
                if self.press:
                    pt = W.POINT()
                    if u32.GetCursorPos(ctypes.byref(pt)):
                        self.move_drag(pt)
                    if not primary_button_down():
                        self.end_drag(True)
                self.paint(time.monotonic(), time.time())
                return 0
            if msg == WM_LBUTTONDOWN:
                self.begin_drag()
                return 0
            if msg == WM_MOUSEMOVE:
                if self.press:
                    pt = W.POINT()
                    if u32.GetCursorPos(ctypes.byref(pt)):
                        self.move_drag(pt)
                if self.interval > 33:   # 鼠标进来了：定时器先快起来，悬停才跟得上
                    self.pace(33)
                return 0
            if msg == WM_SETCURSOR:
                zone = self.hit(self.cursor())
                u32.SetCursor(u32.LoadCursorW(None, ctypes.c_void_p(32649 if self.pointer_action(zone) else 32512)))
                return 1
            if msg == WM_LBUTTONUP:
                if self.press:
                    pt = W.POINT()
                    if u32.GetCursorPos(ctypes.byref(pt)):
                        self.move_drag(pt)
                    self.end_drag(True)
                return 0
            if msg == WM_LBUTTONDBLCLK:  # Windows 用双击消息替代第二次按下，第二次松手没有待执行的动作
                return 0
            if msg == WM_RBUTTONUP:
                self.cancel_drag()
                self.menu()
                return 0
            if self.press and (msg == WM_CANCELMODE or (msg == WM_CAPTURECHANGED and lp != h)):
                self.cancel_drag()
                return 0
            if msg == WM_CLOSE:
                self.exiting = True
                u32.DestroyWindow(h)
                return 0
            if msg == WM_DESTROY:
                if self.glass:
                    self.glass.destroy()
                if not self.exiting and not PREVIEW:   # 资源管理器重启，任务栏没了：过几秒再起一个新的
                    subprocess.Popen([sys.executable, '-X', 'utf8', os.path.abspath(__file__), '--delay', '8'], creationflags=0x00000008 | 0x00000200 | 0x08000000, cwd=HOME)
                u32.PostQuitMessage(0)
                return 0
        except Exception:
            debug_log('窗口消息')
        return u32.DefWindowProcW(h, msg, wp, lp)

    def run(self):
        if self.exiting:
            return
        hinst = k32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.style = 0x0008                # CS_DBLCLKS：才收得到双击
        wc.lpfnWndProc = self.proc
        wc.hInstance = hinst
        wc.hCursor = u32.LoadCursorW(None, ctypes.c_void_p(32649))   # 手形光标
        wc.lpszClassName = WINDOW_CLASS
        u32.RegisterClassExW(ctypes.byref(wc))
        t0 = time.monotonic()
        while not self.exiting and not self.slot and time.monotonic() - t0 < 30:      # 等任务栏（开机时可能还没出来）
            time.sleep(0.3)
        tray = u32.FindWindowW('Shell_TrayWnd', None)
        if self.exiting or not tray:
            return
        self.hwnd = u32.CreateWindowExW(EX_STYLE, WINDOW_CLASS, window_title(), WS_POPUP, 0, 0, 10, 10, tray, None, hinst, None)
        if not self.hwnd:
            return
        if self.exiting:
            u32.DestroyWindow(self.hwnd)
            return
        self.pace(33)
        if not self.demo_flow:
            os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
            state = {'pid': os.getpid(), 'hwnd': self.hwnd, 'started': time.strftime('%Y-%m-%d %H:%M:%S')}
            times = [ctypes.c_ulonglong() for _ in range(4)]
            if k32.GetProcessTimes(k32.GetCurrentProcess(), *(ctypes.byref(t) for t in times)):
                state['birth'] = str(times[0].value)
            if PREVIEW:
                state['identity'] = WIDGET_IDENTITY
            write_atomic(STATE_FILE, json.dumps(state))
        msg = W.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))
        if not self.demo_flow:
            try:
                os.remove(STATE_FILE)
            except OSError:
                pass


FLIGHT_KINDS = frozenset(('ask', 'assign', 'handoff', 'statement', 'challenge', 'agree', 'return',
                          'answer', 'fetched', 'error', 'verify', 'summary'))


def animations_enabled():
    enabled = W.BOOL(True)
    # SPI_GETCLIENTAREAANIMATION
    return not u32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0) or bool(enabled.value)


class FlightQueue:
    """UI 线程按有向端点排队。隐藏期间只保留可补播的传递，已起飞的不重放。"""

    reverse_predecessor = {'answer': 'ask', 'error': 'ask', 'fetched': 'ask',
                           'statement': 'assign', 'return': 'handoff'}

    def __init__(self):
        self.active = {}
        self.pending = []
        self.seen = {}
        self.last_assign = {}
        self.delivered = {}

    def push(self, event, now, visible=True, *, wall_now=None):
        if not isinstance(event, dict) or not isinstance(event.get('k'), str) or event['k'] not in FLIGHT_KINDS:
            return
        key, stamp = event.get('id'), event.get('t')
        pair = (event.get('from'), event.get('to'))
        if not isinstance(key, str) or not key or not all(isinstance(x, str) and x for x in pair):
            return
        job = key.rpartition(':')[0] or key
        if key in self.seen:
            return
        wall_now = now if wall_now is None else wall_now
        if type(stamp) not in (int, float) or not wall_now - (20 if visible else 4) <= stamp <= wall_now + 5:
            return
        self.seen[key] = now
        kind = event['k']
        if kind == 'ask' and (job, pair[::-1]) in self.delivered:
            return
        if kind in ('answer', 'summary', 'error', 'fetched'):
            prior = self.delivered.get((job, pair))
            if prior and prior[0] == 'fetched' and kind != 'fetched':
                return
            self.delivered[job, pair] = kind, now
            self.pending = [e for e in self.pending if not
                            (e['job'] == job and
                             (e['pair'] == pair[::-1] and e['event']['k'] == 'ask' or
                              e['pair'] == pair and e['event']['k'] in ('answer', 'summary') and kind == 'fetched'))]
        ready = now
        if kind == 'assign':
            batch = (job, pair[0])
            ready = max(now, self.last_assign.get(batch, now - .25) + .25)
            self.last_assign[batch] = ready
        self.pending.append({'event': event, 'job': job, 'pair': pair, 'ready': ready, 'hidden': not visible})

    def drop_finished(self, outcomes):
        self.pending = [e for e in self.pending if e['job'] not in outcomes or
                        e['event']['k'] in ('answer', 'error', 'summary', 'fetched')]

    def tick(self, now, visible=True, animate=True, *, wall_now=None):
        wall_now = now if wall_now is None else wall_now
        if not visible:
            self.active.clear()
            for entry in self.pending:
                entry['hidden'] = True
        if self.pending:
            self.pending = [entry for entry in self.pending if entry['event']['t'] <= wall_now + 5
                            and (not entry['hidden'] or wall_now - entry['event']['t'] <= 4)]
        for pair, flight in list(self.active.items()):
            if now - flight['start'] >= flight['duration']:
                del self.active[pair]
            elif not animate and flight['mode'] != 'quiet':
                flight.update(mode='quiet', start=now, duration=1.2)
        if visible and self.pending:
            waiting, blocked = [], set(self.active)
            for entry in self.pending:
                pair = entry['pair']
                kind = entry['event']['k']
                reverse = self.active.get(pair[::-1])
                follows = (reverse and reverse['job'] == entry['job']
                           and reverse['event']['k'] == self.reverse_predecessor.get(kind))
                receipt_waits = kind == 'fetched' and any(
                    f['job'] == entry['job'] and f['event']['k'] in ('answer', 'summary') for f in self.active.values())
                if follows or receipt_waits:
                    waiting.append(entry)
                    continue
                if pair in blocked or len(self.active) >= 3 or now < entry['ready']:
                    waiting.append(entry)
                else:
                    mode = 'quiet' if not animate else kind if kind in ('fetched', 'error') else 'flight'
                    duration = 1.2 if mode == 'quiet' else 1.3
                    lanes = {flight['lane'] for flight in self.active.values()}
                    lane = next(i for i in range(3) if i not in lanes)
                    self.active[pair] = dict(entry, start=now, mode=mode, duration=duration, queued=0, lane=lane)
                blocked.add(pair)
            self.pending = waiting
        for pair, flight in self.active.items():
            flight['queued'] = sum(entry['pair'] == pair for entry in self.pending)
        # 后端只保留最近 40 条；超过补播时限的事件即使再次读到也不会入队。
        for history in (self.seen, self.last_assign):
            if history and now - next(iter(history.values())) > 25:
                for key in [k for k, t in history.items() if now - t > 25]:
                    del history[key]
        for key in [k for k, (_, stamp) in self.delivered.items() if now - stamp > 25]:
            del self.delivered[key]


def _unit(t):
    return max(0., min(1., t))


def _smooth(t):
    t = _unit(t)
    return t * t * (3 - 2 * t)


def flight_avatar(active, member, now, sc):
    scale = 1.
    for (source, target), flight in active.items():
        age = now - flight['start']
        if ((flight['mode'] == 'flight' and member == target and 1.06 <= age < 1.26)
                or (flight['mode'] == 'error' and member == source and .86 <= age < 1.06)):
            p = (age - (.86 if flight['mode'] == 'error' else 1.06)) / .20
            scale = min(scale, 1 - 1.8 / (22 * max(1., sc)) * math.sin(math.pi * p) ** 2)
    return 0., scale


PORT_NAME_WIDTH = 84  # DIP，席外成员图标右侧的名字


def _flight_route(L, pair, lane=0):
    sc = L['sc']
    nx, ny = L['inward']
    px, py, pw, ph = L['pill']
    wl, wt, wr, wb = L['work']
    cells = {e: (x + d / 2, y + d / 2, d) for e, (x, y, d) in zip(L['agents'], L['cells'])}
    if L['across']:
        end = px if (wl + wr) / 2 < px + pw / 2 else px + pw
        dock = end, py + ph / 2 + ny * (ph / 2 + 9 * sc), 14 * sc
    else:
        end = py if (wt + wb) / 2 < py + ph / 2 else py + ph
        dock = px + pw / 2 + nx * (pw / 2 + 9 * sc), end, 14 * sc
    offset = 22 * sc
    if L['across']:
        system = (dock[0] + (offset if end == px else -offset), dock[1], dock[2])
    else:
        system = (dock[0], dock[1] + (offset if end == py else -offset), dock[2])
    cells.update(user=dock, system=system)
    guests = [e for e in dict.fromkeys(pair) if e not in cells]
    if guests:
        # 每架飞机固定使用一对名字位置；同飞的另一架落地时，这里的收发口不会重新排位。
        if L['across']:
            x, y, step = dock[0], dock[1] + ny * 18 * sc, ny
        else:
            x = px + pw + (PORT_NAME_WIDTH + 12) * sc if nx > 0 else px - (PORT_NAME_WIDTH + 12) * sc
            y, step = dock[1], (1 if dock[1] < (wt + wb) / 2 else -1)
        label_left = nx > 0
        before, after = (PORT_NAME_WIDTH + 10, 9) if label_left else (9, PORT_NAME_WIDTH + 10)
        x = max(wl + before*sc, min(wr - after*sc, x))
        spacing = min(18*sc, max(0, (wb - wt - 18*sc) / 5))
        y = max(wt + 9*sc - min(0, 5*spacing*step), min(wb - 9*sc - max(0, 5*spacing*step), y))
        for index, e in enumerate(guests):
            cells[e] = (x, y + step*spacing*(2*lane + index), 14*sc)
    sender, receiver = (cells[e] for e in pair)
    sx, sy, sd = sender
    tx, ty, td = receiver
    distance = math.hypot(tx - sx, ty - sy)
    ax, ay = ((1, 0) if L['across'] else (0, 1))
    if (tx - sx) * ax + (ty - sy) * ay < 0:
        ax, ay = -ax, -ay
    # 收发口落在头像朝向对方的一侧，同时避开额度文字。外部端点的 14px 图标留在弧线下面。
    A = sx + nx * (sd * .5 + 4 * sc) + ax * sd * .32, sy + ny * (sd * .5 + 4 * sc) + ay * sd * .32
    B = tx + nx * (td * .5 + 4 * sc) - ax * td * .32, ty + ny * (td * .5 + 4 * sc) - ay * td * .32
    height = min(1.25 * min(pw, ph), max(22 * sc, distance * .6))
    control = ((A[0] + B[0]) / 2 + nx * 2 * height, (A[1] + B[1]) / 2 + ny * 2 * height)
    return A, control, B, sender, receiver


def _curve(route, t):
    A, C, B = route[:3]
    u = 1 - t
    return tuple(u*u*a + 2*t*u*c + t*t*b for a, c, b in zip(A, C, B))


def _tangent(route, t):
    A, C, B = route[:3]
    return tuple(2 * ((1 - t) * (c - a) + t * (b - c)) for a, c, b in zip(A, C, B))


def expand_flight_window(L, active):
    """只扩大分层窗口；胶囊、命中区和收发口保持原来的屏幕坐标。"""
    if not active:
        return
    x, y, w, h = L['win']
    left, top, right, bottom = x, y, x + w, y + h
    sc = L['sc']
    for pair, flight in active.items():
        route = _flight_route(L, pair, flight.get('lane', 0))
        points = [route[0], route[2], route[3][:2], route[4][:2]]
        for e, (cx, cy, _) in zip(pair, route[3:]):
            if e not in L['agents'] and e not in ('user', 'system'):
                side = -1 if L['inward'][0] > 0 else 1
                points.extend(((cx, cy), (cx + side*(PORT_NAME_WIDTH + 8)*sc, cy)))
        if flight['mode'] in ('flight', 'error'):
            points.extend(_curve(route, i / 12) for i in range(13))
            points.append(route[3][:2])
            if flight['mode'] == 'error':
                points.append(_fall(route, 1., sc)[0])
        pad = 16 * sc
        for cx, cy in points:
            left, top = min(left, cx - pad), min(top, cy - pad)
            right, bottom = max(right, cx + pad), max(bottom, cy + pad)
    wl, wt, wr, wb = L['work']
    # 任务栏属于工作区以外，原胶囊仍须完整保留。
    left, top = math.floor(max(min(x, wl), left)), math.floor(max(min(y, wt), top))
    right, bottom = math.ceil(min(max(x + w, wr), right)), math.ceil(min(max(y + h, wb), bottom))
    L['win'] = left, top, right - left, bottom - top


def _fall(route, p, sc):
    x, y = _curve(route, .5)
    dx, dy = _tangent(route, .5)
    # 保留半程切线速度，随即失速下坠。指数衰减避免长距离航线冲过收件方。
    drift = (1 - math.exp(-10 * p)) * .0774
    # 竖直向上的切线若原路落下，机头会瞬间翻转 180°；让一侧机翼先失速，转过一个小弧。
    bank = 0.
    if abs(dx) < sc and dy < 0:
        bank = math.copysign(9 * sc, route[1][0] - x)
    pos = x + dx * drift + bank*p*p, y + dy * drift + 33 * sc * p * p
    tangent = dx * .774 * math.exp(-10 * p) + 2*bank*p, dy * .774 * math.exp(-10 * p) + 66 * sc * p
    return pos, tangent


class _FlightArt:
    """纸面的局部坐标以 DIP 为单位，整体姿态跟随曲线切线。"""

    def __init__(self, bar, sc, ox, oy):
        self.bar, self.sc, self.ox, self.oy = bar, sc, ox, oy

    def pose(self, xy, angle=0., scale=1., flip=1, alpha=1.):
        self.x, self.y = xy[0] - self.ox, xy[1] - self.oy
        self.cos, self.sin = math.cos(angle), math.sin(angle)
        self.scale, self.flip, self.alpha = scale * self.sc, flip, _unit(alpha)

    def coords(self, pts):
        return (PointF * len(pts))(*(PointF(self.x + (u*self.flip*self.cos - v*self.sin)*self.scale,
                                             self.y + (u*self.flip*self.sin + v*self.cos)*self.scale) for u, v in pts))

    def stroke(self, pts, color, width=1.):
        b = self.bar
        b.pen_style(with_alpha(color, self.alpha), max(.55, width*self.scale))
        gdip.GdipSetPenLineJoin(b.pen, 2)
        gdip.GdipDrawLines(b.gfx, b.pen, self.coords(pts), len(pts))
        gdip.GdipSetPenLineJoin(b.pen, 0)

    def polygon(self, pts, color, outline=None):
        b = self.bar
        gdip.GdipSetSolidFillColor(b.brush, with_alpha(color, self.alpha))
        gdip.GdipFillPolygon(b.gfx, b.brush, self.coords(pts), len(pts), 0)
        if outline:
            self.stroke([*pts, pts[0]], outline, .95)

    def spot(self, x, y, size, color):
        pt = self.coords([(x, y)])[0]
        self.bar.dot(pt.X, pt.Y, size*self.scale, with_alpha(color, self.alpha))

    def end_icon(self, end, th):
        col, bg = th['ink'], opaque(th['bg'])
        self.spot(0, 0, 15., th['line'])
        self.spot(0, 0, 13.6, bg)
        if end == 'user':
            self.spot(0, -2.5, 4.25, col)
            self.stroke([(-3.9, 3.3), (-3.5, 2.1), (-2., 1.), (2., 1.), (3.5, 2.1), (3.9, 3.3)], col, 1.4)
        else:
            teeth = []
            for i in range(8):
                for j, radius in enumerate((3.4, 4.7, 4.7, 3.4)):
                    a = (i + j/4) * math.pi/4
                    teeth.append((radius * math.cos(a), radius * math.sin(a)))
            self.polygon(teeth, col)
            self.spot(0, 0, 3.6, bg)

    def stamp(self, ink, th):
        # 局部直径为 1，描边中心在半径 0.45 处。
        d = self.scale
        self.spot(0, 0, .90, mix(opaque(th['bg']), ink, .10))
        self.bar.pen_style(with_alpha(ink, self.alpha), .10 * d)
        gdip.GdipDrawEllipse(self.bar.gfx, self.bar.pen, F(self.x - .45*d), F(self.y - .45*d), F(.90*d), F(.90*d))
        self.stroke([(-.24, -.01), (-.07, .17), (.25, -.17)], ink, .13)

    def returned(self, th):
        ink = th['bad']
        self.polygon([(-5,-7), (1,-7), (5,-3), (5,7), (-5,7)], opaque(th['bg']), ink)
        self.stroke([(1,-6.8), (1,-3), (4.8,-3)], ink, 1.)
        self.stroke([(0,-1.4), (0,2.4)], ink, 1.6)
        self.spot(0, 4.6, 1.6, ink)

    def paper(self, folded, opened, kind, flap=0):
        # 同一组四个角依次从信封折成两翼，再打开成一张有折痕的信纸。
        env = ((-8,-4.6), (8,-4.6), (8,4.9), (-8,4.9))
        jet = ((-9,-6.8), (11,0), (-8,7.1), (-4,.55))
        page = ((-5.6,-7.2), (5.7,-7.2), (5.7,7.2), (-5.6,7.2))
        mixp = lambda p, q, k: (lerp(p[0], q[0], k), lerp(p[1], q[1], k))
        pts = [mixp(mixp(a,b,folded), c, opened) for a,b,c in zip(env, jet, page)]
        ink = 0xFF796D5E
        self.polygon([(x+.4,y+1.1) for x,y in pts], 0x200B100E)
        if flap > .04:
            self.polygon([pts[0], (0, -4.5 - 4*flap), pts[1]], 0xFFF3EADC, ink)
        self.polygon(pts, 0xFFFFFBF2, ink)
        mid = mixp(mixp((0, .85 - 4.9*flap), (-4,.55), folded), page[0], opened)
        if opened < .99:
            wing = mixp((8,-4.6), (11,0), folded)
            crease = mixp(mixp((0,.85), (-5.2,3.85), folded), page[3], opened)
            if folded > .01:
                self.polygon([mid, mixp(wing,page[1],opened), crease], with_alpha(0xFFBDB1A2, folded*(1-opened)))
            self.polygon([pts[0], pts[1], mid], with_alpha(0xFFF0E6D5, 1-opened))
            self.stroke([pts[0], mid, pts[1]], with_alpha(ink, (1-opened)*.9), .9)
            if folded < .98:
                self.stroke([(-7.4,4.4), (-2.5,.8)], with_alpha(ink, .45*(1-folded)), .7)
                self.stroke([(7.4,4.4), (2.5,.8)], with_alpha(ink, .45*(1-folded)), .7)
        if opened > .3:
            # 符号和字迹始终按读者的方向显示。
            self.flip = 1
            a = _smooth((opened - .3)/.7)
            col = with_alpha(ink, a)
            self.stroke([(-3.1,-4.1), (1.6,-4.1)], col, .85)
            if kind == 'answer':
                self.stroke([(3,-1.5), (3,2.3), (-3,2.3)], col, 1.25)
                self.stroke([(-.8,.1), (-3.2,2.3), (-.8,4.5)], col, 1.25)
            else:
                self.stroke([(-3.1,-1.3), (2.5,-1.3)], col, .8)
                self.stroke([(-3.1,1.3), (-.4,1.3)], col, .8)
                if kind == 'agree':
                    self.stroke([(.2,4.0), (1.7,5.4), (4.0,2.8)], col, 1.15)
                if kind == 'challenge':
                    self.stroke([(.5,2.9), (1.1,2.2), (2.6,2.1), (3.4,2.9), (3.2,3.7), (2.,4.5)], col, 1.)
                    self.spot(2.,5.8,1.,col)


def _trail(bar, route, t, opacity, color, sc, ox, oy):
    if t <= 0 or opacity <= 0:
        return
    # 按弧长排短线，机头减速时虚线的位置也保持不动。
    import bisect
    lengths, last = [0.], route[0]
    for i in range(1, 33):
        pt = _curve(route, i/32)
        lengths.append(lengths[-1] + math.dist(last, pt))
        last = pt
    idx = min(31, int(t*32))
    end = lerp(lengths[idx], lengths[idx+1], t*32-idx) - 7.5*sc
    tail = min(lengths[-1], 70*sc)
    def at(length):
        i = max(1, bisect.bisect_left(lengths, length))
        f = (length-lengths[i-1]) / max(.0001, lengths[i]-lengths[i-1])
        return _curve(route, (i-1+f)/32)
    dash = max(0, math.floor((end - tail)/(6*sc))) * 6*sc
    while dash < end:
        start, finish = at(dash), at(min(end, dash + 2.5*sc))
        strength = _unit(1 - (end-dash)/tail)
        bar.pen_style(with_alpha(color, opacity*strength*.82), 1.3*sc)
        gdip.GdipDrawLine(bar.gfx, bar.pen, F(start[0]-ox), F(start[1]-oy), F(finish[0]-ox), F(finish[1]-oy))
        dash += 6*sc


PAPER_SCALE = .85


def draw_flights(bar, L, th, now, ox, oy):
    if not bar.flights.active:
        return
    sc = L['sc']
    art = _FlightArt(bar, sc, ox, oy)
    for pair, flight in bar.flights.active.items():
        route = _flight_route(L, pair, flight.get('lane', 0))
        A, C, B, sender, receiver = route
        kind, mode = flight['event']['k'], flight['mode']
        age, duration = now - flight['start'], flight['duration']
        if not 0 <= age < duration:
            continue
        card = L.get('card')
        if card and mode in ('flight', 'error'):
            x, y, w, h = card
            pad = 12*sc
            blocked = (x-pad, y-pad, w+2*pad, h+2*pad)
            if any(inside(blocked, *_curve(route, i/16)) for i in range(17)):
                mode = 'quiet'
        col = th['accent'] if pair[0] in ('user','system') else bar.ident(pair[0], th)
        port_alpha = 1. if mode == 'quiet' else _smooth(age/.12) * _smooth((duration-age)/.10)
        for e, pt in zip(pair, (sender, receiver)):
            if e in ('user', 'system'):
                art.pose(pt[:2], alpha=port_alpha)
                art.end_icon(e, th)
            elif e not in L['agents']:
                x, y = pt[0] - ox, pt[1] - oy
                name = bar.member(e)['name']
                w = min(PORT_NAME_WIDTH*sc, bar.measure(name, 8.5*sc) + 3*sc)
                left = x-w-10*sc if L['inward'][0] > 0 else x-8*sc
                label_x = left+2*sc if L['inward'][0] > 0 else x+8*sc
                bar.fill_round(left, y-7*sc, w+18*sc, 14*sc, 7*sc, with_alpha(opaque(th['bg']), port_alpha))
                bar.stroke_round(left, y-7*sc, w+18*sc, 14*sc, 7*sc, with_alpha(th['line'], port_alpha))
                bar.member_icon(e, x, y, 12*sc, port_alpha, th)
                bar.text(name, label_x, y-7*sc, w, 14*sc, 8.5*sc, with_alpha(th['ink'], port_alpha))
        if kind == 'fetched':
            p = 1. if mode == 'quiet' else _unit(age/.25)
            settle = 1 + .25 * (1-p)**2 * (1-3*p)
            rx, ry, slot_d = receiver
            avatar = L.get('avatar_sizes', {}).get(pair[1], slot_d)
            pos = rx + .39*avatar, ry - .39*avatar
            opacity = 1. if mode == 'quiet' else _smooth(age/.1) * _smooth((duration-age)/.15)
            art.pose(pos, math.radians(-12), max(9., .55*avatar/sc) * settle, alpha=opacity)
            art.stamp(bar.ident(pair[1], th, True) if pair[1] not in ('user','system') else th['accent'], th)
        elif mode == 'quiet':
            cx, cy, d = sender if kind == 'error' else receiver
            pos, opacity = (cx + .40*d, cy - .30*d), 1.
            art.pose(pos, scale=PAPER_SCALE)
            if kind == 'error':
                art.returned(th)
            else:
                art.paper(0, int(kind == 'answer'), kind)
        else:
            flip = -1 if B[0] < A[0] else 1
            t = _smooth((age-.29)/.62)
            pos = _curve(route, t)
            dx, dy = _tangent(route, t)
            folded, opened = _smooth((age-.13)/.16), _smooth((age-.91)/.15)
            scale, opacity = 1., 1.
            if age < .13:
                scale = _smooth(age/.13)
            if mode == 'error' and age >= .60:
                p = _unit((age-.60)/.32)
                pos, (dx, dy) = _fall(route, p, sc)
                t, opened, opacity, scale = .5, 0., 1 - _smooth(p), 1 - .18*p
            elif age >= 1.06:
                p = _smooth((age-1.06)/.20)
                rx, ry, d = receiver
                if kind == 'answer':
                    rx, ry = rx + .40*d, ry - .30*d
                    opacity = _smooth((duration-age)/.08)
                else:
                    scale, opacity = 1 - .67*p, 1 - _smooth((p-.26)/.74)
                pos = (lerp(B[0],rx,p), lerp(B[1],ry,p))
            angle = math.atan2(dy*flip, dx*flip)
            tail_fade = _unit(1 - max(0., age - (.60 if mode == 'error' else .91)) / .12)
            _trail(bar, route, t, tail_fade, col, sc, ox, oy)
            if scale > .01 and opacity > .005:
                art.pose(pos, angle*folded*(1-opened), PAPER_SCALE * scale, flip, opacity)
                art.paper(folded, opened, kind, (1-_smooth((age-.10)/.10))*(1-folded))
            if mode == 'error' and age >= .86:
                sx, sy, d = sender
                pos = sx + .40*d, sy - .30*d
                opacity = _smooth((age-.86)/.09) * _smooth((duration-age)/.08)
                art.pose(pos, scale=PAPER_SCALE, alpha=opacity)
                art.returned(th)
        count = flight['queued']
        if count:
            text = f'+{count}'
            w, h = bar.measure(text, 6.7*sc, 'num', True) + 4*sc, 9*sc
            x, y = pos[0]-ox+4*sc, pos[1]-oy-10*sc
            if mode == 'quiet' and L['inward'][1] > 0:
                y = pos[1]-oy+2*sc
            if 'win' in L:
                wx, wy, ww, wh = L['win']
                x = max(wx-ox, min(wx-ox+ww-w, x))
                y = max(wy-oy, min(wy-oy+wh-h, y))
            bar.fill_round(x, y, w, h, h/2, with_alpha(0xFF575047, opacity))
            bar.text(text, x, y, w, h, 6.7*sc, with_alpha(0xFFFFFFFF, opacity), 'num', True, 1)


def snap_flights(directory):
    """离屏调用实际的排版、胶囊和飞行画法；每组图片在同一个固定屏幕坐标系内。"""
    from uuid import UUID
    encoder = ctypes.create_string_buffer(UUID('557cf406-1a04-11d3-9a73-0000f81ef32e').bytes_le)
    token = ctypes.c_size_t()
    startup = GdiplusStartupInput(1, None, False, False)
    if gdip.GdiplusStartup(ctypes.byref(token), ctypes.byref(startup), None):
        raise RuntimeError('GdiplusStartup')
    bar = Bar(offscreen=True)
    def save(bitmap, filename):
        status = gdip.GdipSaveImageToFile(bitmap, os.path.abspath(filename), encoder, None)
        if status:
            raise OSError(f'GDI+ PNG ({status}): {filename}')
    cases = (
        ('ask', 'ask', 'codex', 'claude'), ('answer', 'answer', 'claude', 'codex'),
        ('error', 'error', 'antigravity', 'codex'), ('fetched', 'fetched', 'claude', 'codex'),
        ('user', 'summary', 'codex', 'user'), ('system', 'verify', 'system', 'user'),
        ('challenge', 'challenge', 'claude', 'antigravity'), ('agree', 'agree', 'antigravity', 'claude'),
        ('assign', 'assign', 'codex', 'claude'))
    for theme, th in THEMES.items():
        bar.theme_name = theme
        for edge in ('taskbar', 'right'):
            slot = dict(scale=2., left=950, right=1800, top=640, h=80, work=(0,0,1920,640))
            if edge == 'right':
                slot.update(edge='right', y=.42)
            for name, kind, source, target in cases:
                prefix = f'flight-{name}-{edge}-{theme}'
                frame_dir = os.path.join(directory, prefix)
                os.makedirs(frame_dir, exist_ok=True)
                states = {e: 'idle' for e in ENGINES}
                bar.activities = {}
                if kind in ('ask', 'assign'):
                    states[target], bar.activities[target] = 'think', 'think'
                bar.info = dict(S=states, agents=ENGINES, wins={e: [dict(used=v)] for e,v in zip(ENGINES,(32,46,17))})
                bar.flights = FlightQueue()
                def enqueue(serial, to):
                    bar.flights.push({'k': kind, 'from': source, 'to': to, 'id': f'snap:{serial}', 't': 0}, 0, True)
                enqueue(1, target)
                if kind == 'assign':
                    enqueue(2, 'antigravity')
                bar.flights.tick(0, True, True)
                L = bar.layout(slot, 0, states, with_card=False)
                base_win = L['win']
                expand_flight_window(L, bar.flights.active)
                if kind == 'assign':
                    # 两架错开起飞，联系表在第一帧就预留完整轨迹的空间。
                    expand_flight_window(L, {(source, 'antigravity'): {'mode':'flight'}})
                x, y, w, h = L['win']
                pad = 7 * 2
                x, y, w, h = x-pad, y-pad, w+2*pad, h+2*pad
                bar.ensure_surface(w, h)
                sheet, graphics = VP(), VP()
                if gdip.GdipCreateBitmapFromScan0(w*17, h, 0, PARGB, None, ctypes.byref(sheet)):
                    raise MemoryError(prefix)
                try:
                    if gdip.GdipGetImageGraphicsContext(sheet, ctypes.byref(graphics)):
                        raise RuntimeError('GdipGetImageGraphicsContext')
                    gdip.GdipGraphicsClear(graphics, 0xFFE1E3E7 if th['light'] else 0xFF282B30)
                    for i, ms in enumerate((0, 100, 150, 210, 250, 320, 400, 500, 600, 700, 800,
                                            910, 980, 1060, 1150, 1250, 1470)):
                        now = ms/1000.
                        bar.flights.tick(now, True, True)
                        L['win'] = base_win
                        expand_flight_window(L, bar.flights.active)
                        wx, wy, ww, wh = L['win']
                        gdip.GdipGraphicsClear(bar.gfx, 0)
                        gdip.GdipSetClipRect(bar.gfx, F(wx-x), F(wy-y), F(ww), F(wh), 0)
                        bar.draw_strip(L, states, th, now, x, y)
                        draw_flights(bar, L, th, now, x, y)
                        gdip.GdipResetClip(bar.gfx)
                        save(bar.bmp, os.path.join(frame_dir, f'{ms:04d}.png'))
                        gdip.GdipDrawImageRectI(graphics, bar.bmp, i*w, 0, w, h)
                    save(sheet, os.path.join(directory, prefix + '.png'))
                finally:
                    if graphics:
                        gdip.GdipDeleteGraphics(graphics)
                    gdip.GdipDisposeImage(sheet)
    return 0


# 秒数相对于每轮演示的起点；只有显式 --preview --demo flow 使用这份剧本。
DEMO_EVENTS = (
    (1, 0, 'ask', 'codex', 'claude'), (13, 0, 'answer', 'claude', 'codex'),
    (16, 0, 'fetched', 'claude', 'codex'),
    (20, 1, 'assign', 'codex', 'claude'), (20, 1, 'assign', 'codex', 'antigravity'),
    (24, 1, 'statement', 'claude', 'codex'), (24.5, 1, 'statement', 'antigravity', 'codex'),
    (27.5, 1, 'challenge', 'claude', 'antigravity'), (30, 1, 'agree', 'antigravity', 'claude'),
    (33, 1, 'summary', 'codex', 'user'),
    (37, 2, 'ask', 'user', 'antigravity'), (40, 2, 'error', 'antigravity', 'user'),
)
DEMO_ACTS = (
    (3, 6, 0, 'ask', 'claude', 'search', 'Ultra-Water caustics'),
    (6, 8, 0, 'ask', 'claude', 'read', 'references.md'),
    (8, 10, 0, 'ask', 'claude', 'think', ''), (10, 13, 0, 'ask', 'claude', 'write', ''),
    (21, 24, 1, 'a', 'claude', 'write', ''), (21, 24.5, 1, 'b', 'antigravity', 'write', ''),
    (26, 27.5, 1, 'a', 'claude', 'think', ''), (28, 30, 1, 'b', 'antigravity', 'think', ''),
    (30.5, 33, 1, 'mod', 'codex', 'write', ''), (38, 40, 2, 'ask', 'antigravity', 'tool', ''),
)


def demo_snapshot(start, now):
    cycle, age = divmod(max(0., now - start), 45.)
    epoch = start + cycle * 45
    live, running, outcomes = {}, [], {}
    states = dict.fromkeys(ENGINES, 'idle')
    for j, (begin, terminal, engines) in enumerate(((1, 13, ['claude']), (20, 33, ['claude', 'antigravity']), (37, 40, ['antigravity']))):
        if age < begin:
            continue
        jid = f'demo-{int(cycle)}-{j}'
        done = age >= terminal
        stamp = lambda seconds: time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(epoch + seconds))
        kind = ('ask', 'assign', 'error')[j]
        job = dict(id=jid, kind='debate' if j == 1 else 'ask', engines=engines, title=tr('live.' + kind),
                   started=stamp(begin), state=('error' if j == 2 else 'done') if done else 'running',
                   moderator_engine='codex' if j == 1 else None, source='codex' if j == 0 else 'user')
        if done:
            job['finished'] = stamp(terminal)
            outcomes[jid] = job
        else:
            running.append(job)
            if j == 0:
                states['codex'], states['claude'] = 'wait', 'run'
        acts = {seat: dict(e=e, k=k, l=label, since=epoch+lo, t=now, n=n)
                for n, (lo, hi, job_no, seat, e, k, label) in enumerate(DEMO_ACTS, 1) if job_no == j and lo <= age < hi}
        for act in acts.values():
            states[act['e']] = 'run'
        flow = [{'id': f'{jid}:{n}', 't': epoch + t, 'k': k, 'from': sender, 'to': target, 'l': ''}
                for n, (t, job_no, k, sender, target) in enumerate(DEMO_EVENTS, 1) if job_no == j and age >= t]
        if age <= terminal + 20:
            live[jid] = {'id': jid, 'v': 1, 't': now, 'act': acts, 'flow': flow,
                         'seats': {'a': 'claude', 'b': 'antigravity', 'mod': 'codex'} if j == 1 else {'ask': engines[0]}}
    wins = {e: [{'short': '5h', 'name': tr('win.5h'), 'used': used, 'reset': None}] for e, used in zip(ENGINES, (32, 48, 16))}
    return dict(S=states, running=running, outcomes=outcomes, live=live, agents=ENGINES, wins=wins,
                quota={}, today=len(outcomes)+len(running), recent=list(reversed(outcomes.values())), read_at=now)


def snap_states(directory, scale=1.0, lang=None):
    # 小窗仍由 GDI+ 原尺寸绘制。Pillow 只给 PNG 留边、排列联系表。
    from pathlib import Path
    from uuid import UUID
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    if lang:
        set_lang(lang)
    token = ctypes.c_size_t()
    startup = GdiplusStartupInput(1, None, False, False)
    if gdip.GdiplusStartup(ctypes.byref(token), ctypes.byref(startup), None):
        raise RuntimeError('GdiplusStartup')
    encoder = ctypes.create_string_buffer(UUID('557cf406-1a04-11d3-9a73-0000f81ef32e').bytes_le)
    bar = Bar(offscreen=True)
    cases = ('idle', 'working', 'peek', 'card', 'done-toast', 'error-toast', 'toast-hover',
             'envelope', 'envelope-hover', 'wait', 'error', 'interrupted', 'stopped', 'unknown', 'done', 'queued', 'alert-envelope', 'reply-notice',
             'muse', 'muse-peek', 'muse-card')
    now = 1_780_000_000
    samples = {}
    for position in ('taskbar', 'right'):
        k = scale     # 按这台显示器的缩放拍：150% 时字号、图标、圆角都按 1.5 倍画，和真机一样
        slot = dict(work=(0, 0, round(1440 * k), round(850 * k)), left=round(670 * k), right=round(1310 * k), top=round(850 * k), h=round(48 * k), scale=k)
        if position == 'right':
            slot.update(edge='right', y=.48)
        for theme, th in THEMES.items():
            for case in cases:
                bar.reset_motion()
                bar.drop_card_cache()
                bar.unread, bar.toast, bar.results = (), None, []
                bar.theme_name, bar.mode, bar.press, bar.autohide = theme, 'always', None, False
                bar.done_until, bar.refreshed_at = 0., 0.
                info = demo_snapshot(now-7, now)
                info['wins']['claude'][0]['reset'] = now + 4620
                info['wins']['claude'].append(dict(short=tr('win.week.short'), name=tr('win.week'), used=71, reset=now+86580))
                job = dict(info['running'][0], title={'zh': '这篇引言的论证顺序要不要调整？',
                           'en': 'Should the introduction present its evidence earlier?',
                           'ko': '서론의 논증 순서를 조정해야 할까요?'}[LANG], flow=info['live']['demo-0-0']['flow'])
                job['flow'] = list(job['flow'])
                titles = {'zh': ('补充采光对比图', '核对参考文献'), 'en': ('Compare daylight studies', 'Check the references'),
                          'ko': ('채광 비교도 보완', '참고문헌 확인')}[LANG]
                info['recent'] = [dict(job, id=f'recent-{i}', title=t, state='done') for i, t in enumerate(titles)]
                info['running'] = []
                states = dict.fromkeys(ENGINES, 'idle')
                if case in ('working', 'peek', 'card'):
                    info['running'] = [job]
                    states.update(claude='run', codex='wait')
                    bar.live_activity.update(info['live'], [job], now)
                    bar.activities = bar.live_activity.current(now)
                    if case == 'peek':
                        bar.peek_eng, bar.peek_a, bar.peek_on = 'claude', 1., True
                    elif case == 'card':
                        bar.peek_eng, bar.card, bar.card_on = 'claude', 1., True
                elif case == 'queued':
                    job.update(state='queued', queue={'ahead': 2}, flow=[], origin={'app': 'Codex'})
                    info['running'] = [job]
                    info['say'] = {}
                    states = active_states([job], ENGINES, info['say'])
                    bar.activities = {}
                    bar.peek_eng, bar.card, bar.card_on = 'codex', 1., True
                elif case.endswith('toast') or case in ('toast-hover', 'envelope', 'envelope-hover', 'alert-envelope', 'reply-notice'):
                    status = 'error' if case == 'error-toast' else 'done'
                    if case == 'toast-hover':
                        job['title'] = {'zh': '重新核对引言、现场调查与文献中有关自然采光的论证顺序，以及附录比较表内每一项数据的出处，是否需要在展示结果之前先列出筛选条件？',
                                        'en': 'Before showing the results, should the introduction give the inclusion criteria and identify the source of every daylight observation in the comparison table?',
                                        'ko': '결과를 제시하기 전에 서론에 선정 기준을 제시하고 부록 비교표의 모든 자연 채광 관찰 자료의 출처를 밝혀야 할까요?'}[LANG]
                    job.update(state=status, finished='2026-05-29 12:00:00')
                    job['flow'].append(dict(id='demo-0-0:9', k='error' if status == 'error' else 'answer',
                                            t=now, **{'from': 'claude', 'to': 'user'}))
                    info['outcomes'] = {job['id']: job}
                    bar.info, bar.results = info, [job]
                    bar.announce(now, True)
                    states['claude'] = status
                    if case == 'alert-envelope':
                        info['outcomes'] = {s: dict(job, state=s, id=s, flow=[]) for s in ('error', 'interrupted')}
                        bar.results = list(info['outcomes'].values())
                        bar.unread = tuple(dict(id=j['id'], alert=True) for j in bar.results)
                        bar.toast, bar.mode, bar.done_until = None, 'auto', 0
                        states['claude'] = 'idle'
                    elif case == 'reply-notice':
                        bar.unread = (dict(id='older', alert=True), dict(id=job['id'], to_user=True))
                        bar.toast_a = 1.
                        bar.flights.push(dict(id=job['id']+':10', k='answer', t=now, **{'from': 'claude', 'to': 'codex'}), now-.60)
                        bar.flights.tick(now-.60)
                    elif case.startswith('envelope'):
                        bar.toast, bar.mode, bar.done_until = None, 'auto', 0
                        bar.unread = ({'id': job['id'], 'engine': 'claude', 'title': job_title(job), 'to_user': True},)
                        bar.autohide = position == 'right'
                        bar.hide_k = float(bar.autohide)
                        bar.zone = 'envelope' if case.endswith('hover') else None
                    else:
                        bar.toast_a = 1.
                        bar.zone = 'toast' if case == 'toast-hover' else None
                elif case.startswith('muse'):
                    # 访客 Muse 在干活：第四个图标（Muse 的羊驼、梅紫色），悬停条和卡片写话题名与用时，最近交接里有它
                    guest = dict(id='muse', count=1, since=now - 300, topic={'zh': '引言的论证顺序', 'en': 'Introduction argument order',
                                 'ko': '서론의 논증 순서'}[LANG])
                    info.update(agents=(*ENGINES, 'muse'), guests={'muse': guest}, say={'muse': guest['topic']},
                                members={m['id']: m for m in (*roster(ENGINES), guest_member('muse', {'crab', 'jellyfish', 'rabbit'}))})
                    states['muse'] = 'run'
                    topic_flow = [dict(id='topic-demo:1', t=now - 300, k='handoff', l='', **{'from': 'claude', 'to': 'muse'})]
                    earlier = [dict(id='topic-old:1', t=now - 40, k='return', l='', **{'from': 'muse', 'to': 'codex'})]
                    bar.live_activity.update({'topic-demo': {'id': 'topic-demo', 'v': 1, 't': now, 'act': {}, 'flow': topic_flow, 'seats': {}},
                                              'topic-old': {'id': 'topic-old', 'v': 1, 't': now, 'act': {}, 'flow': earlier, 'seats': {}}}, [], now)
                    bar.activities = {}
                    if case == 'muse-peek':
                        bar.peek_eng, bar.peek_a, bar.peek_on = 'muse', 1., True
                    elif case == 'muse-card':
                        bar.peek_eng, bar.card, bar.card_on = 'muse', 1., True
                elif case != 'idle':
                    states['claude'] = case
                info['S'], bar.info = states, info
                L = bar.layout(slot, now, states, with_card=case in ('card', 'queued', 'muse-card'))
                if bar.flights.active:
                    expand_flight_window(L, bar.flights.active)
                x, y, w, h = L['win']
                bar.ensure_surface(w, h)
                bg = '#E1E3E7' if th['light'] else '#282B30'
                gdip.GdipGraphicsClear(bar.gfx, argb(bg))
                if case in ('card', 'muse-card'):
                    # 第一次绘制取得实际成员命中框，然后用同一路径绘制指向该成员的卡片。
                    bar.draw_layers(L, states, th, now, x, y)
                    bar.zone = next((f'card:{i}' for i, (_, act) in enumerate(L['hits'])
                                     if act == ('member', 'muse' if case == 'muse-card' else 'claude')), None)
                    gdip.GdipGraphicsClear(bar.gfx, argb(bg))
                bar.draw_layers(L, states, th, now, x, y)
                path = out / f'state-{case}-{position}-{theme}.png'
                if gdip.GdipSaveImageToFile(bar.bmp, str(path.resolve()), encoder, None):
                    raise OSError(str(path))
                with Image.open(path) as im:
                    samples[case, position, theme] = ImageOps.expand(im.convert('RGB'), border=8, fill=bg)
    columns = [('taskbar', 'light'), ('taskbar', 'dark'), ('right', 'light'), ('right', 'dark')]
    widths = [max(samples[case, *col].width for case in cases) + 12 for col in columns]
    heights = [max(samples[case, *col].height for col in columns) + 12 for case in cases]
    labels = dict(zip(cases, (
        ('空闲', 'Idle', '대기'), ('工作中', 'Working', '작업 중'), ('悬停条', 'Member hover', '멤버 정보'),
        ('悬停卡', 'Session card', '회의 카드'), ('完成提示', 'Done notice', '완료 알림'),
        ('出错提示', 'Error notice', '오류 알림'), ('完整题名', 'Full title', '전체 제목'),
        ('未读信封', 'Unread envelope', '읽지 않은 결과'), ('待查看项数', 'Review count', '확인할 결과 수'),
        ('等待', 'Waiting', '대기 중'), ('出错', 'Failed', '오류'), ('已中断', 'Interrupted', '중단됨'), ('已停止', 'Stopped', '중지됨'),
        ('未知', 'Unknown', '알 수 없음'), ('完成', 'Done', '완료'), ('排队', 'Queued', '대기열'),
        ('异常未读', 'Unread errors', '읽지 않은 오류'), ('回信与提示', 'Reply and notice', '회신과 알림'),
        ('Muse 工作中', 'Muse working', 'Muse 작업 중'), ('Muse 悬停条', 'Muse hover', 'Muse 정보'), ('Muse 卡片', 'Muse card', 'Muse 카드'))))
    sheet = Image.new('RGB', (124+sum(widths), 58+sum(heights)), '#EDF0F1')
    pen = ImageDraw.Draw(sheet)
    fonts = [ImageFont.truetype(f, 13) for f in ('msyh.ttc', 'segoeui.ttf', 'malgun.ttf')]
    def caption(x, y, words):
        for i, (word, font) in enumerate(zip(words, fonts)):
            pen.text((x, y+16*i), word, font=font, fill='#253240')
    x = 124
    for (position, theme), w in zip(columns, widths):
        dock = ('任务栏', 'Taskbar', '작업 표시줄') if position == 'taskbar' else ('贴右边', 'Right edge', '오른쪽 가장자리')
        colors = ('浅色', 'Light', '밝게') if theme == 'light' else ('深色', 'Dark', '어둡게')
        caption(x+8, 4, [a+' / '+b for a, b in zip(dock, colors)])
        x += w
    y = 58
    for case, h in zip(cases, heights):
        caption(8, y+(h-48)//2, labels[case])
        x = 124
        for col, w in zip(columns, widths):
            img = samples[case, *col]
            sheet.paste(img, (x+(w-img.width)//2, y+(h-img.height)//2))
            x += w
        y += h
    sheet.save(out / 'states-overview.png')
    print(f'{len(samples)} PNG + states-overview.png')
    return 0


def main():
    if '--snap-states' in sys.argv:
        args = sys.argv[sys.argv.index('--snap-states') + 1:]
        opt = lambda name, cast: cast(args[args.index(name) + 1]) if name in args[:-1] else None
        return snap_states(args[0], opt('--scale', float) or 1.0, opt('--lang', str)) if args else 2
    if '--snap-flight' in sys.argv:
        args = sys.argv[sys.argv.index('--snap-flight') + 1:]
        return snap_flights(args[0]) if args else 2
    if '--build-sprites' in sys.argv:    # 旧版要用 Edge 生成头像；现在图标都是现成的 PNG
        print(f'小窗的图标是 {ASSET_DIR} 里现成的 PNG，不需要再生成。')
        return 0
    if '--delay' in sys.argv:
        time.sleep(float(sys.argv[sys.argv.index('--delay') + 1]))
    if not DEMO_FLOW and load_mode() == 'off':
        return 0
    mutex = k32.CreateMutexW(None, False, MUTEX)
    if ctypes.get_last_error() == 183:                       # 已经有一个在运行
        return 0
    try:
        u32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    tok = ctypes.c_size_t()
    si = GdiplusStartupInput(1, None, False, False)
    if gdip.GdiplusStartup(ctypes.byref(tok), ctypes.byref(si), None) != 0:
        return 1
    Bar().run()
    del mutex
    return 0


if __name__ == '__main__':
    sys.exit(main())
