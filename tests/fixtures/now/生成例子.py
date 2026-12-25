"""生成 states.json：每种状态一份面板数据、一份 /api/live，都带着真的 council.job_now() 算出来的 now。

运行：python -X utf8 tests/fixtures/now/生成例子.py
会商由真的运行器（council.run_job）跑：成员的回答由下面的台本放行，时钟也由台本拨，所以 job.json、status.json、live.json 和真实的
一模一样。只用临时目录，不启动任何程序、不联网。内容全是编的。test_v412_now.py 会核对 states.json 和这里跑出来的 now 是否一致。
"""
import contextlib
import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import types
from unittest.mock import patch
import uuid

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[2]), str(HERE.parents[1])]

T = 1798200000.0          # 基准时间：2026-12-25 21:00（东九区）。用的时候把所有时间平移到现在
WINDOW = {'app': 'Codex', 'id': '遮阳实验', 'title': '遮阳实验', 'v': 2}
CLAUDE = {'app': 'Claude Code', 'id': '论文初稿', 'title': '论文初稿：照度与视觉疲劳', 'v': 2}
TOPIC = '南窗遮阳与眩光'
DEBATE = '南窗用外遮阳百叶还是电致变色玻璃？'
SAY = '我主张外遮阳百叶：能把直射光挡在玻璃外，得热最低。[事实]'
AGREE = '造价可以接受。\n\n【分歧状态】\n无实质分歧'
DIFFER = '没有回答夏季得热。\n\n【分歧状态】\n仍有分歧：造价和得热谁优先。'
REFS = '\n\n【参考文献】\n' + '\n'.join(f'{n} A., 20{10 + i}, Daylight sample study number {i}, Journal'
                                  for i, n in enumerate(('Kim', 'Lee', 'Park', 'Choi', 'Jung', 'Kang', 'Yoon', 'Jang', 'Lim')))


class Clock:
    """台本拨的钟：ago(95) 就是基准时间之前 95 秒。"""
    def __init__(self):
        self.now = T

    def ago(self, seconds):
        self.now = T - seconds

    def __call__(self):
        return self.now


class Call:
    def __init__(self, seat, participant):
        self.seat, self.participant = seat, participant
        self.ready, self.text, self.error = threading.Event(), None, None


class Stage:
    """一场会商的台本。真的运行器在后台线程里跑，每位成员开口、出错都由这里放行。"""
    def __init__(self, C, clock):
        self.C, self.clock = C, clock
        self.threads, self.calls, self.runs, self.closing = [], [], {}, False
        self.changed = threading.Condition()
        self.app_gate = None            # 设成 Event：Antigravity 要等它才算启动好
        self.app_error = None
        self.verified = None            # 核验到第几条停住

    # ---- 换掉的底层入口 ----
    def ask(self, participant, prompt, **kw):
        title = participant.title or ''
        seat = next((k for n, k in (('辩论甲', 'a'), ('辩论乙', 'b'), ('辩论丙', 'c'), ('·主持·', 'mod')) if n in title), 'answer')
        call = Call(seat, participant)
        with self.changed:
            self.calls.append(call)
            self.changed.notify_all()
        if self.closing or not call.ready.wait(60):
            raise self.C.CouncilError('台本结束')
        if call.error:
            raise self.C.CouncilError(call.error)
        return {'text': call.text, 'usage': {}}

    def start_app(self, cfg, on_starting=None, cancelled=None, **kw):
        if self.app_error:
            raise self.app_error
        if self.app_gate and not self.app_gate.is_set():
            on_starting(self.clock() + 90)
            with self.changed:
                self.changed.notify_all()
            self.app_gate.wait(60)
            on_starting(False)
        return {}, False

    def check(self, reference):
        with self.changed:
            if self.verified is not None:
                if self.verified == 0:
                    self.changed.notify_all()
                    self.changed.wait_for(lambda: self.closing, 60)
                else:
                    self.verified -= 1
        return '查到题录', ''

    # ---- 台本用的动作 ----
    def wait(self, test, what):
        deadline = time.monotonic() + 30
        while True:
            value = test()
            if value:
                return value
            if time.monotonic() > deadline:
                raise AssertionError('台本卡住：' + what)
            time.sleep(.002)

    def run(self, directory):
        def work():
            with contextlib.suppress(self.C.CouncilError):
                self.C.run_job(directory)
        thread = threading.Thread(target=work, daemon=True)
        self.threads.append(thread)
        thread.start()
        return directory

    def seat(self, seat):
        """等到这一席真的开始作答。"""
        return self.wait(lambda: next((c for c in self.calls if c.seat == seat and not c.ready.is_set()), None), f'{seat} 没有开始')

    def reply(self, seat, ago, text=None, error=None):
        call = self.seat(seat)
        writer = call.participant.on_line.__self__.writer
        kinds = ('error',) if error else ('statement', 'summary', 'answer')
        before = sum(e['k'] in kinds for e in writer.flows())
        self.clock.ago(ago)
        call.text, call.error = text or SAY, error
        call.ready.set()
        self.wait(lambda: sum(e['k'] in kinds for e in self.saved(writer).get('flow') or []) > before, f'{seat} 的结果没有存进 status.json')

    def saved(self, writer):
        return self.C.rjson(Path(writer.path).with_name('status.json')) or {}

    def act(self, seat, ago, kind, label=''):
        """这一席在 ago 秒前有了动静。"""
        call = self.seat(seat)
        self.clock.ago(ago)
        call.participant.on_line(event(call.participant.engine, kind, label))
        call.participant.on_line.__self__.writer._flush()

    def renew(self):
        """真实运行时，活动每 30 秒自动续期一次（只说明程序还在）。"""
        for writer in {id(w): w for w in (c.participant.on_line.__self__.writer for c in self.calls)}.values():
            with writer.lock:
                for call in writer.bindings.values():
                    call.renew_at = float('-inf')
                writer._flush()

    def ended(self, directory):
        return self.wait(lambda: (self.C.rjson(Path(directory) / 'status.json') or {}).get('state') in self.C.ENDED, '会商没有结束')

    def close(self):
        self.closing = True
        with self.changed:
            self.changed.notify_all()
        if self.app_gate:
            self.app_gate.set()
        for call in list(self.calls):
            call.ready.set()
        for thread in self.threads:
            thread.join(30)


def event(engine, kind, label):
    """一条活动，按各家自己的格式：search 查资料，read 读文件，write 正在写。"""
    if engine == 'codex':
        return {'type': 'item.started', 'item': {'search': {'id': 'i1', 'type': 'web_search', 'query': label},
                                                 'read': {'id': 'i1', 'type': 'command_execution', 'command': f'Get-Content "{label}"'},
                                                 'write': {'id': 'i1', 'type': 'agent_message', 'text': ''}}[kind]}
    if engine == 'claude':
        block = {'type': 'text', 'text': '…'} if kind == 'write' else {
            'type': 'tool_use', 'id': 't1', 'name': {'search': 'WebSearch', 'read': 'Read'}[kind],
            'input': {{'search': 'query', 'read': 'file_path'}[kind]: label}}
        return {'type': 'assistant', 'message': {'content': [block]}}
    if kind == 'write':
        return {'type': 'PLANNER_RESPONSE', 'content': '…'}
    return {'type': 'PLANNER_RESPONSE', 'tool_calls': [{'id': 'g1', 'name': {'search': 'search_web', 'read': 'view_file'}[kind],
                                                        'args': {{'search': 'query', 'read': 'AbsolutePath'}[kind]: label}}]}


class World:
    """一种状态的世界：自己的记录目录、自己的钟。"""
    def __init__(self, C, root):
        self.C, self.root, self.clock = C, root, Clock()
        self.stage = Stage(C, self.clock)
        self.focus, self.guests, self.returns, self.extra, self.dead = [], [], [], {}, set()

    def ask(self, ago, target='claude', prompt='南窗复测采用哪个高度？', run=True, **kw):
        self.clock.ago(ago)
        kw.setdefault('origin', WINDOW)
        d = self.C.create_ask_job(target, prompt, **kw)
        self.focus.append(d)
        return self.stage.run(d) if run else d

    def debate(self, ago, a='claude', b='codex', c=None, moderator='antigravity', rounds=2, run=True, **kw):
        self.clock.ago(ago)
        d = self.C.create_debate_job(DEBATE, template='决策', a=a, b=b, c=c, moderator=moderator, rounds=rounds,
                                     verify=kw.pop('verify', False), origin=kw.pop('origin', WINDOW), **kw)
        self.focus.append(d)
        return self.stage.run(d) if run else d

    def round(self, seats, ago, text=SAY):
        self.started(seats)
        for i, seat in enumerate(seats):
            self.stage.reply(seat, ago - i * 6, text)

    def started(self, seats):
        for seat in seats:   # 都开口了才拨钟，谁先谁后不影响时间
            self.stage.seat(seat)

    def stop(self, d, ago, seat):
        """用户在 ago 秒前按了停止。运行器在这里只是线程，用关掉它的写入器代替结束进程。"""
        writer = self.stage.seat(seat).participant.on_line.__self__.writer
        def end(pid, birth):
            with writer.lock:
                writer.closed = True
            return True
        self.clock.ago(ago)
        with patch.object(self.C, '_end_process', end):
            self.C.stop_job(d)


STATES = {}


def state(key, name):
    def register(fn):
        STATES[key] = (name, fn)
        return fn
    return register


def crossing(w, **kw):
    """最常见的样子：质询 1，甲交了稿，乙在查资料。"""
    d = debating(w, **kw)
    w.stage.act('b', 20, 'search', '百叶 眩光')
    return d


def debating(w, **kw):
    """到质询 1：一位已交稿，其余在写。"""
    d = w.debate(260, **kw)
    seats = 'abc' if kw.get('c') else 'ab'
    w.round(seats, 180)
    w.started(seats)
    w.stage.reply('a', 40, DIFFER)
    return d


@state('queued', '排队，前面有一个')
def _(w):
    w.ask(95, thread=TOPIC)
    w.stage.seat('answer')
    d = w.ask(35, prompt='电致变色玻璃的可见光透射比是多少？', thread=TOPIC)
    w.stage.wait(lambda: (w.C.rjson(Path(d) / 'status.json') or {}).get('runner_claimed'), '没有排上队')
    w.focus.reverse()


@state('queuedOnly', '刚提交，还没开始')
def _(w):
    w.ask(2, prompt='电致变色玻璃的可见光透射比是多少？', run=False)


@state('askRun', '单问进行中')
def _(w):
    w.ask(95)
    w.stage.act('answer', 12, 'read', '照度实测记录.md')


@state('askQuiet', '单问，五分钟没动静')
def _(w):
    w.ask(340)
    w.stage.act('answer', 300, 'read', '照度实测记录.md')


@state('askMember', 'Claude 问 Codex，正在查资料')
def _(w):
    w.ask(70, 'codex', '百叶角度对眩光的影响有哪些实测？', origin=CLAUDE)
    w.stage.act('answer', 9, 'search', '桌面照度 标准')


@state('topicRun', '话题里的单问进行中')
def _(w):
    w.ask(95, prompt='百叶角度每小时要记录几次？', thread=TOPIC)
    w.stage.act('answer', 15, 'read', '照度实测记录.md')


@state('open1', '辩论：独立作答，一位已交稿')
def _(w):
    w.debate(130)
    w.started('ab')
    w.stage.reply('a', 40)
    w.stage.act('b', 20, 'search', '百叶 眩光')


@state('cross1', '辩论：质询 1，一位已交稿')
def _(w):
    crossing(w)


@state('cross3', '三方辩论：质询 1，一位已交稿')
def _(w):
    debating(w, a='codex', b='claude', c='antigravity', moderator='claude')
    w.stage.act('b', 20, 'read', '采光资料.pdf')
    w.stage.act('c', 11, 'write')


@state('stances', '辩论：指定正方、反方、中立')
def _(w):
    debating(w, a='claude', b='codex', c='antigravity', moderator='claude', stances={'a': 'pro', 'b': 'con', 'c': 'neutral'})
    w.stage.act('b', 14, 'search', '百叶 眩光')
    w.stage.act('c', 9, 'read', '采光资料.pdf')


@state('seatFail', '三方辩论：一位先出错，另两位还在写')
def _(w):
    w.debate(130, a='codex', b='claude', c='antigravity', moderator='claude')
    w.started('abc')
    w.stage.reply('a', 118, error='Codex 周额度已用完')
    w.stage.act('b', 15, 'read', '采光资料.pdf')
    w.stage.act('c', 12, 'write')


@state('sameMember', '同一位成员占两席，后面那席先交稿')
def _(w):
    w.debate(260, a='codex', b='claude', c='codex', moderator='claude')
    w.round('abc', 180)
    w.started('abc')
    w.stage.reply('c', 40, DIFFER)
    w.stage.act('a', 18, 'search', '百叶 眩光')
    w.stage.act('b', 6, 'write')


@state('agBeside', '三方辩论：Antigravity 还在启动，另两位已经在写')
def _(w):
    w.stage.app_gate = threading.Event()
    w.debate(14, a='antigravity', b='claude', c='codex', moderator='claude')
    w.started('bc')
    d = Path(w.focus[0])
    w.stage.wait(lambda: (w.C.rjson(d / 'status.json') or {}).get('ag_starting'), 'Antigravity 没有启动')


def to_summary(w, ago, **kw):
    d = w.debate(ago, rounds=kw.pop('rounds', 1), **kw)
    seats = 'abc' if kw.get('c') else 'ab'
    w.round(seats, ago * .75, SAY + REFS)
    w.round(seats, ago * .3, DIFFER)
    return d


@state('sum', '主持人正在总结')
def _(w):
    to_summary(w, 420, moderator='claude', a='codex', b='antigravity')
    w.stage.act('mod', 12, 'read', '会商记录.md')


@state('early', '第 1 轮就一致（最多 4 轮），正在总结')
def _(w):
    w.debate(300, rounds=4, moderator='codex')
    w.round('ab', 200)
    w.round('ab', 60, AGREE)
    w.stage.act('mod', 5, 'write')


@state('modSwap', '主持人中途换人')
def _(w):
    to_summary(w, 420, moderator='antigravity')
    w.stage.reply('mod', 60, error='Antigravity 已经 600 秒没有任何进展')
    w.stage.act('mod', 12, 'read', '会商记录.md')


@state('verify', '正在核验文献，9 条里核了 3 条')
def _(w):
    w.stage.verified = 3
    d = to_summary(w, 480, verify=True)
    w.stage.reply('mod', 15, '先用外遮阳百叶。')
    w.stage.wait(lambda: ((w.C.rjson(Path(d) / 'status.json') or {}).get('progress_detail') or {}).get('done') == 3, '没有核到第 3 条')


@state('noMod', '没有主持人，正在核验文献')
def _(w):
    w.stage.verified = 3
    d = to_summary(w, 480, verify=True, moderator='none')
    w.stage.wait(lambda: ((w.C.rjson(Path(d) / 'status.json') or {}).get('progress_detail') or {}).get('done') == 3, '没有核到第 3 条')


@state('wrapping', '已按「到此收尾」，写完这一轮就总结')
def _(w):
    d = crossing(w, rounds=4)
    w.clock.ago(8)
    w.C.wrapup_job(d)


@state('askDone', '单问完成')
def _(w):
    d = w.ask(100)
    w.stage.reply('answer', 15, '高度取工作面 0.75 米。沿同一条测线设窗边、桌面中央和内侧三个点。')
    w.stage.ended(d)


@state('debDone', '辩论完成')
def _(w):
    d = to_summary(w, 460, rounds=1)
    w.stage.reply('mod', 20, '一、结论摘要\n先用外遮阳百叶，电致变色玻璃留作北侧对照。')
    w.stage.ended(d)


@state('askErr', '单问出错：超时')
def _(w):
    d = w.ask(700, 'antigravity', '帮我核对这三个标准号')
    w.stage.reply('answer', 80, error='Antigravity 调用超过 600 秒没有返回')
    w.stage.ended(d)


@state('quotaOut', '单问出错：额度用完')
def _(w):
    d = w.ask(60, 'codex', '帮我核对这三个标准号', origin=CLAUDE)
    w.stage.reply('answer', 52, error='Codex 周额度已用完，12月28日 09:00 重置')
    w.stage.ended(d)


@state('debPartial', '辩论部分完成：乙没答上')
def _(w):
    d = w.debate(700)
    w.round('ab', 640)
    w.started('ab')
    w.stage.reply('a', 560, DIFFER)
    w.stage.reply('b', 20, error='调用超过 600 秒没有返回')
    w.stage.ended(d)


@state('resumed', '接着跑：只补没答上的那一席')
def _(w):
    d = w.debate(1400)
    w.round('ab', 1300)
    w.started('ab')
    w.stage.reply('a', 1200, DIFFER)
    w.stage.reply('b', 700, error='调用超过 600 秒没有返回')
    w.stage.ended(d)
    for thread in w.stage.threads:
        thread.join(30)
    w.clock.ago(60)
    w.stage.run(d)
    w.stage.act('b', 10, 'search', '百叶 眩光')


@state('interrupted', '辩论中断：进程没了')
def _(w):
    d = w.debate(900)
    w.round('ab', 760)
    w.started('ab')
    w.stage.reply('a', 620, DIFFER)
    w.dead.add(d)


@state('stopped', '辩论已停止，可以接着跑')
def _(w):
    w.stop(debating(w), 8, 'b')


@state('askStopped', '单问已停止')
def _(w):
    w.stop(w.ask(80), 8, 'answer')


@state('unknown', '待核实：很久没有更新')
def _(w):
    w.ask(9000, prompt='整理阅览区的遮阳构件清单')
    w.stage.seat('answer')


@state('unreadable', '状态文件读不出来')
def _(w):
    d = w.ask(1200, prompt='整理阅览区的遮阳构件清单', run=False)
    (Path(d) / 'status.json').write_text('{"state": "run', encoding='utf-8')


@state('agStart', '正在启动 Antigravity')
def _(w):
    w.stage.app_gate = threading.Event()
    d = Path(w.ask(22, 'antigravity', '这张立面图的开窗率大概多少？'))
    w.stage.wait(lambda: (w.C.rjson(d / 'status.json') or {}).get('ag_starting'), 'Antigravity 没有启动')
    w.extra['antigravity'] = {'running': False, 'starting': True}


@state('agMissing', '出错：没找到 Antigravity')
def _(w):
    w.stage.app_error = w.C.AgStartupError(code='missing')
    w.stage.ended(w.ask(60, 'antigravity', '这张立面图的开窗率大概多少？'))
    w.extra['antigravity'] = {'running': False, 'start_error_code': 'missing'}


@state('agOff', '没有任务，Antigravity 关着')
def _(w):
    w.extra['antigravity'] = {'running': False}


def muse(w, state, ago, seen=None):
    w.guests.append({'id': 'muse', 'state': state, 'topic': TOPIC, 'job': 'topic-' + w.C.thread_key(TOPIC),
                     'since': T - ago, 'seen': T - (ago if seen is None else seen), 'handoff': 'h1', 'from': 'claude'})


def brought(w, **kw):
    w.returns.append(dict({'id': 'ret-h1', 'from': 'muse', 'topic': TOPIC, 'key': w.C.thread_key(TOPIC), 't': T - 30, 'to': 'claude', 'u': 1}, **kw))


@state('museWait', '已交给 Muse，还在等')
def _(w):
    muse(w, 'out', 260)


@state('museWriting', 'Muse 正在写回')
def _(w):
    muse(w, 'writing', 260, 4)


@state('museLate', '交给 Muse 超过 60 分钟，还没带回')
def _(w):
    muse(w, 'late', 75 * 60)


@state('museBack', 'Muse 的回答已带回')
def _(w):
    brought(w)


@state('museFail', 'Muse 的回答没能收回：文件太大')
def _(w):
    brought(w, fail='size', path=r'D:\Roundbench\workspace\handoffs\h1.回答.md')


@state('offline', '整个服务连不上（数据和质询 1 一样）')
def _(w):
    crossing(w)
    w.extra['network'] = 'down'


@state('liveDown', '只有 /api/live 取不到（数据和质询 1 一样）')
def _(w):
    crossing(w)
    w.extra['network'] = 'live-down'


@state('many', '同时好几件事：辩论、两个单问、排队、出错')
def _(w):
    failed = w.ask(700, 'codex', '帮我核对这三个标准号', origin=CLAUDE)
    w.stage.reply('answer', 400, error='Codex 周额度已用完，12月28日 09:00 重置')
    w.stage.ended(failed)
    debate = debating(w, a='claude', b='antigravity', moderator='codex')
    w.stage.act('b', 22, 'read', '采光资料.pdf')
    first = w.ask(95, thread=TOPIC)
    w.stage.act('answer', 12, 'read', '照度实测记录.md')
    known = w.stage.seat('answer')
    second = w.ask(40, 'antigravity', '这张图的坐标轴合适吗？', origin=CLAUDE)
    w.stage.wait(lambda: any(c.seat == 'answer' and c is not known and not c.ready.is_set() for c in w.stage.calls), '第二个单问没有开始')
    queued = w.ask(35, prompt='百叶角度每小时要记录几次？', thread=TOPIC)
    w.stage.wait(lambda: (w.C.rjson(Path(queued) / 'status.json') or {}).get('runner_claimed'), '没有排上队')
    w.focus = [debate, first, second, queued, failed]


@state('legacy', '旧版写的记录：流水没有席位，也没有最后动静')
def _(w):
    d = debating(w, a='codex', b='claude', c='antigravity', moderator='claude')
    writer = w.stage.seat('b').participant.on_line.__self__.writer
    w.clock.ago(6)
    w.stage.renew()
    with writer.lock:
        writer.closed = True   # 之后只留磁盘上的样子
    live, status = (w.C.rjson(Path(d) / name) for name in ('live.json', 'status.json'))
    for source in (live, status):
        source['flow'] = [{k: v for k, v in e.items() if k != 'seat'} for e in source['flow']]
        for key in ('seen', 'attempt_at', 'phase_at', 'rounds_used'):
            source.pop(key, None)
    w.C.wjson(str(Path(d) / 'live.json'), live)
    w.C.wjson(str(Path(d) / 'status.json'), status)


@contextlib.contextmanager
def stand_in(C, world):
    """把数据目录、时钟、成员和会启动程序的入口都换掉。"""
    root, clock, stage = world.root, world.clock, world.stage
    folders = [root / n for n in ('会商记录', '话题', 'workspace', 'handoffs', 'windows')]
    for folder in folders:
        folder.mkdir(parents=True)
    strftime = time.strftime

    class Local(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(clock(), tz)

    ids = iter(range(1, 10 ** 6))
    modules = types.SimpleNamespace(**{k: v for k, v in vars(dt).items() if not k.startswith('__')})
    modules.datetime = Local
    alive = lambda pid: pid != 'dead'
    with patch.multiple(C, PANEL_ON=True, REC_DIR=str(folders[0]), TOPIC_DIR=str(folders[1]), WORK_DIR=str(folders[2]),
                        HANDOFF_DIR=str(folders[3]), WIN_DIR=str(folders[4]), KEEP_FILE=str(root / 'keep.json'),
                        PANEL_DATA=str(root / '面板数据.js'), PANEL_INDEX=str(root / '面板索引.js'), PANEL_STATS=str(root / '面板统计.js'),
                        PANEL_STATE=str(root / '面板状态.json'), STATS_CACHE=str(root / 'cache.json'), STATS_LOG=str(root / 'stats.log'),
                        SERVER_FILE=str(root / '面板服务.json'), CFG_PATH=str(root / 'config.json'),
                        _IDX_LAST={}, _SUM_CACHE={}, _TXT_CACHE={}, _SEEN_CACHE={}, SEEN_MEMORY=[None], dt=modules,
                        ensure_taskbar=lambda: None, codex_weekly_used=lambda: None, panel_state=lambda refresh_codex=False: {},
                        ag_panel_info=lambda force=False: {}, claude_live_cached=lambda: {}, claude_plan_usage=lambda: None,
                        agents_list=lambda: [], spawn_runner=lambda d: None, ensure_ag_ready=stage.start_app, verify_ref=stage.check,
                        muse_guests=lambda at=None: list(world.guests)), \
            patch.object(C.Participant, 'ask', lambda p, prompt, **kw: stage.ask(p, prompt, **kw)), \
            patch.object(time, 'time', clock), patch.object(time, 'time_ns', lambda: int(clock() * 1e9)), \
            patch.object(time, 'strftime', lambda fmt, t=None: strftime(fmt, time.localtime(clock()) if t is None else t)), \
            patch.object(uuid, 'uuid4', lambda: uuid.UUID(int=next(ids))):
        yield alive


def panel_data(C):
    """此刻 write_panel() 要写的内容。直接截下来：运行器的线程也在写这个文件，读文件可能读到旧的。"""
    me, texts = threading.current_thread(), []

    def keep(path, text):
        if threading.current_thread() is me:
            texts.append(text)
        return True
    with patch.multiple(C, _old_panel_script=lambda *a: '', _publish_script=keep):
        C.write_panel()
    return json.loads(texts[0].split('=', 1)[1].strip().rstrip(';'))


def scene(C, key, root):
    """跑一种状态，返回它此刻的面板数据和实况。"""
    name, play = STATES[key]
    world = World(C, Path(root))
    with stand_in(C, world):
        try:
            play(world)
            world.clock.now = T
            if key not in ('unknown', 'legacy'):   # 这两种：程序卡住了、旧版写的
                world.stage.renew()
            C._live_candidates.cache_clear()
            C.live_snapshot()   # 面板一直开着：先看到它们在跑
            births = {}
            for directory in world.dead:   # 进程没了：换一个肯定不存在的进程号
                path = Path(directory) / 'status.json'
                status = births[path] = world.stage.wait(lambda: C.rjson(path), '状态文件读不出来')
                C.wjson(str(path), dict(status, pid=4294967294, pid_birth='1'))
            data = panel_data(C)
            live = C.live_snapshot()
            order = [Path(d).name for d in world.focus]
            jobs = sorted(data['jobs'], key=lambda j: order.index(j['id']) if j['id'] in order else 99)
            live['jobs'] = {j['id']: live['jobs'].pop(j['id']) for j in jobs if j['id'] in live['jobs']} | live['jobs']
            result = {'name': name, 'jobs': jobs, 'guests': world.guests, 'returns': world.returns, 'live': live, **world.extra}
            return json.loads(json.dumps(result, ensure_ascii=False, allow_nan=False).replace(json.dumps(str(root))[1:-1], 'ROOT'))
        finally:
            for path, status in locals().get('births', {}).items():
                C.wjson(str(path), status)
            world.stage.close()


def build(C, keys=None):
    states = {}
    for key in keys or STATES:
        with tempfile.TemporaryDirectory(prefix='rb-now-', ignore_cleanup_errors=True) as tmp:
            states[key] = scene(C, key, Path(tmp).resolve() / 'app')
    return {'v': 1, 't': T,
            '说明': '由 tests/fixtures/now/生成例子.py 生成，不要手改。时间都以 t 为「现在」：用的时候给每个秒数加上（真的现在 − t），'
                  '“年-月-日 时:分:秒”的文字同样平移。jobs 是 面板数据.js 里的行，第一条是主角；live 是同一刻 /api/live 的整个回答；'
                  'guests、returns 按接口约定第 2 节。',
            'states': states}


def main():
    import _sandbox
    import council as C
    with tempfile.TemporaryDirectory(prefix='rb-now-home-', ignore_cleanup_errors=True) as tmp:
        root = Path(tmp).resolve()
        profile = _sandbox.private_environment(root, __import__('os').environ.__setitem__, __import__('os').environ.pop, setattr)
        (root / 'app').mkdir()
        _sandbox.private_data(C, root / 'app', profile, setattr)
        _sandbox.private_discovery(C, profile, setattr)
        data = build(C, sys.argv[1:])
    if sys.argv[1:]:
        print(json.dumps(data['states'], ensure_ascii=False, indent=1))
        return
    text = json.dumps(data, ensure_ascii=False, indent=1) + '\n'
    (HERE / 'states.json').write_text(text, encoding='utf-8', newline='\n')
    print(len(data['states']), '种状态', len(text) // 1024, 'KB')


if __name__ == '__main__':
    main()
