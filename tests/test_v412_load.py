"""v4.12 减负：缓存只能更快，不能更旧。

每一条都拿「清掉所有缓存、从头读一遍」写出来的内容逐字节比（见 LoadEnv.check）。"""
import contextlib
import ctypes
import functools
import json
import os
from pathlib import Path
import random
import re
import shutil
import stat
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

import council as C
import test_panel_ask
from test_seen import CouncilEnv, stamp

CACHED = ('_panel_topic', '_topic_turn_count', '_panel_record_json', '_record_creation', '_live_candidates')


@contextlib.contextmanager
def new_process():
    """换成一套空的内存缓存，像刚启动的进程；离开时换回原来那套。"""
    empty = {name: functools.lru_cache(maxsize=4096)(getattr(C, name).__wrapped__) for name in CACHED}
    with patch.multiple(C, _SUM_CACHE={}, _TXT_CACHE={}, _TOPIC_TITLES={}, _TOPIC_KEYS=[(None, {})], _IDX_LAST={}, _SEEN_CACHE={},
                        _SUM_NEW=set(), _SUM_STATE={'saved': None, 'key': None, 'asked': set(), 'wait': 0}, **empty):
        yield


class LoadEnv(CouncilEnv):
    def setUp(self):
        self.setUpEnv()
        self.at, self.mono = time.time(), 1000.
        for p in (patch.object(C, 'HOME', str(self.root)), patch.object(C, 'SUM_BATCH', 1), new_process(),
                  patch.object(time, 'time', lambda: self.at), patch.object(time, 'time_ns', lambda: int(self.at * 1e9)),
                  patch.object(time, 'monotonic', lambda: self.mono), patch.object(C, 'now', lambda: stamp(self.at))):
            self.enterContext(p)
        self.saved = Path(C._saved_path())
        self.write_seen(self.at - 5 * 86400)

    # ---- 造数据。mtime 都按 self.at 写，默认是一分钟前写好的
    def put(self, path, value, age=60, atomic=True):
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        if atomic:
            new = path.with_name(path.name + '.new')
            new.write_text(text, encoding='utf-8', newline='')
            os.replace(new, path)
        else:
            path.write_text(text, encoding='utf-8', newline='')
        self.age(path, age)

    def age(self, path, age=60):
        ns = int((self.at - age) * 1e9)
        os.utime(path, ns=(ns, ns))

    def add(self, name, state='done', kind='ask', ago=3600, status=None, answer='回答', write_age=60, **job):
        """一条完整的记录：有流水、版本和结束时间。"""
        d = self.records / name
        d.mkdir(exist_ok=True)
        began, ended = self.at - ago - 30, self.at - ago
        base = {'kind': kind, 'id': name, 'created': stamp(began), 'source': '终端', 'origin': {'app': 'Codex', 'title': '窗口', 'id': 'w'}}
        base.update({'prompt': '问题 ' + name, 'target': {'engine': 'codex'}} if kind == 'ask' else
                    {'question': '题目 ' + name, 'a': {'engine': 'codex'}, 'b': {'engine': 'claude'},
                     'moderator': {'engine': 'claude'}, 'rounds': 1, 'template': '通用'})
        flow = [{'id': f'{name}:1', 't': began, 'k': 'ask' if kind == 'ask' else 'assign', 'from': 'user', 'to': 'codex', 'l': ''},
                {'id': f'{name}:2', 't': ended, 'k': 'answer' if kind == 'ask' else 'summary', 'from': 'codex', 'to': 'user', 'l': ''}]
        st = {'state': state, 'started': stamp(began), 'updated': stamp(ended), 'progress': '完成', 'flow': flow}
        if state in C.ENDED:
            st.update(finished=stamp(ended), result_at=ended, result_version='v-' + name)
        self.put(d / 'job.json', {**base, **job}, write_age)
        self.put(d / 'status.json', {**st, **(status or {})}, write_age)
        if answer is not None:
            self.put(d / ('answer.md' if kind == 'ask' else 'summary.md'), answer, write_age)
        return d

    def topic(self, key, name, age=60, **extra):
        self.put(self.topics / (key + '.json'), {'name': name, 'sessions': {'codex': {'model': None}}, 'updated': stamp(self.at - 90), **extra}, age)
        self.put(self.topics / (key + '.md'), '## 2026-01-01 00:00:00 · A → B\n', age)

    def sample(self):
        """各种状态都有的一批。"""
        self.topic('旧名字', '旧名字')
        self.topic(C.thread_key('新名字'), '新名字')
        self.add('20260101-000001-问-旧', ago=30 * 86400, thread='旧名字')
        self.add('20260201-000001-问-新', ago=7200, thread='新名字', status={'seconds': 12.5})
        self.add('20260201-000002-问-没有话题文件', ago=7200, thread='从没存过')
        self.add('20260301-000001-问-出错', 'error', answer=None, status={'error': '额度用完了'})
        self.add('20260301-000002-辩-旧格式', kind='debate', ago=400 * 86400,
                 answer='- 主持人：Codex · x（原主持人出错，已换人）\n\n## 结论\n\n先这样。\n')
        self.add('20260301-000003-辩-停止', 'stopped', kind='debate', ago=300, answer=None,
                 status={'partial_round': 0, 'partial_offset': 0, 'progress_detail': {'stage': 'round', 'round': 0, 'done': 1}})
        self.add('20260301-000004-辩-出错', 'error', kind='debate', ago=5,
                 status={'moderator_used': None, 'partial_round': 1, 'partial_offset': 9, 'error': '主持人都没答上'})
        self.add('20260301-000005-问-中断', 'running', ago=900, status={'pid': 4, 'pid_birth': 'gone', 'runner_claimed': True}, thread='旧名字')
        self.add('20260301-000006-问-杂字符 %20&+', ago=50, prompt='第一行\n第二行\t😀 "引号" \\ \u2028 <b>', answer='| a\tb |\n\n😀 "x"\\')
        broken = self.records / '20260301-000007-问-坏的'
        broken.mkdir()
        (broken / 'job.json').write_text('{', encoding='utf-8')
        (self.records / '20260301-000008-问-空的').mkdir()

    # ---- 比较
    def outputs(self):
        """这个进程现在会写出来的全部内容。"""
        texts = []   # 截下要写进面板数据.js 的全文，不和杀毒、索引程序抢文件
        with patch.object(C, '_publish_script', lambda path, text: texts.append(text) or True), patch.object(C, '_old_panel_script', return_value=''):
            self.assertTrue(C.write_panel(), C._PUBLISH_ERRORS)
        return [*texts, *(json.dumps(x, ensure_ascii=False) for x in (C.build_index(), C.all_summaries()))]

    def truth(self):
        with new_process(), patch.object(C, '_saved_rows', lambda key: (0, {})):
            return self.outputs()

    def check(self, message=''):
        """这个进程、一个新开的进程（用硬盘上那份）写出来的，都要和从头读一遍完全一样。"""
        want = self.truth()
        for got, who in ((self.outputs(), '一直开着的进程'), (self.reopened(), '新开的进程')):
            for a, b in zip(got, want):
                if a != b:
                    k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
                    self.fail(f'{message} · {who}\n缓存：{a[max(0, k - 90):k + 90]!r}\n重读：{b[max(0, k - 90):k + 90]!r}')
        return want

    def reopened(self):
        with new_process():
            return self.outputs()

    def save(self):
        """像后台那样存一次，再确认新进程真的会用到它。"""
        self.outputs()
        C._SUM_STATE.update(saved=None, wait=0)
        self.assertTrue(C.save_summaries())

    def opened(self, fn):
        """fn 运行时读了哪些记录和话题文件。"""
        paths, reader = [], C.rjson
        def spy(path, *args):
            paths.append(os.path.relpath(path, self.root))
            return reader(path, *args)
        with patch.object(C, 'rjson', spy):
            fn()
        return [p for p in paths if p.startswith(('会商记录', '话题'))]

    def wait(self, seconds):
        self.at += seconds
        self.mono += seconds


class SameContentTests(LoadEnv, unittest.TestCase):
    def test_every_kind_of_record_is_identical_cold_warm_saved_and_a_day_later(self):
        self.sample()
        self.check('第一次')
        self.save()
        self.check('存过以后')
        self.wait(700)   # 刚结束十分钟内的还要读 status.json 里的流水
        ended = {p.parent.name for p in self.records.glob('*/status.json') if C.rjson(p)['state'] in C.ENDED}
        with new_process():
            read = {Path(p).parent.name for p in self.opened(C.write_panel)}
        self.assertEqual((len(ended), ended & read), (8, set()), '已结束的记录不该再打开')
        with patch.object(C, '_saved_rows', wraps=C._saved_rows) as rows, new_process():
            self.outputs()
            self.assertEqual(rows.call_count, 1, '一个进程只为同一批记录查一次')
        for seconds in (2, 4, 700, 86400 - 7200, 86400, 40 * 86400):   # now 只带一天；flow 只带十分钟
            self.wait(seconds)
            self.check(f'又过了 {seconds} 秒')

    def test_random_changes_never_leave_anything_old(self):
        rng = random.Random(412)
        names = ['甲', '乙', '丙。', 'C++']
        for i, name in enumerate(names):
            self.topic(name if i % 2 else C.thread_key(name), name)
        serial = iter(range(1, 999))
        def rows():
            return sorted(p for p in self.records.iterdir() if (p / 'status.json').exists())
        def status(d, change, atomic=True):
            self.put(d / 'status.json', change(json.loads((d / 'status.json').read_text(encoding='utf-8'))), 0, atomic)
        def add():
            i = next(serial)
            self.add(f'2026{i:04d}-000001-{"问" if i % 3 else "辩"}-{i}', rng.choice(('done', 'error', 'stopped', 'running')),
                     'ask' if i % 3 else 'debate', rng.choice((0, 30, 500, 90000)), write_age=0,
                     **({'thread': rng.choice(names)} if i % 3 else {}))
        def quiet_edit():   # 原地改，文件夹的时间放回原样
            d = rng.choice(rows())
            before = os.stat(d).st_mtime_ns
            status(d, lambda st: dict(st, seconds=rng.randrange(10, 99)), atomic=False)
            os.utime(d, ns=(before, before))
        def resume_and_finish():
            d = rng.choice(rows())
            status(d, lambda st: dict(st, state='queued', updated=stamp(self.at), finished=None, result_at=None))
            self.check('又排上了')
            status(d, lambda st: dict(st, state='done', updated=stamp(self.at), finished=stamp(self.at), result_at=self.at, result_version=str(self.at)))
        def recreate():
            d = rng.choice(rows())
            shutil.rmtree(d)
            self.add(d.name, 'done', 'ask' if '-问-' in d.name else 'debate', 10, answer='换了一条', write_age=0)
        def rename():
            path = rng.choice(sorted(self.topics.glob('*.json')))
            self.put(path, dict(json.loads(path.read_text(encoding='utf-8')), name=rng.choice(names) + rng.choice(('', '二'))), 0)
        def excerpt():
            d = rng.choice(rows())
            self.put(d / ('answer.md' if '-问-' in d.name else 'summary.md'), '- 主持人：无\n\n## 结论\n\n第 %d 版\n' % rng.randrange(99), 0)
        def settings():
            self.put(self.root / 'config.json', {'panel': {'lang': rng.choice(('zh', 'en', 'ko')), 'theme': rng.choice(('dark', 'light'))},
                                                 'codex': {'model': rng.choice(('gpt-a', 'gpt-b'))}}, 0)
        steps = [add, add, quiet_edit, resume_and_finish, recreate, rename, excerpt, settings, lambda: shutil.rmtree(rng.choice(rows())),
                 lambda: C.save_summaries(), lambda: C.save_summaries()]
        for _ in range(12):
            add()
        for i in range(50):
            step = rng.choice(steps if len(rows()) > 6 else [add])
            step()
            self.wait(rng.choice((0.02, 1, 4, 4, 30, 5000)))
            self.check(f'第 {i} 步 {getattr(step, "__name__", step)}')
        self.assertTrue(self.saved.exists())

    def test_two_writes_in_the_same_instant(self):
        d = self.add('a', status={'seconds': 11})
        self.check()
        self.save()
        ns = os.stat(d / 'status.json').st_mtime_ns
        old = (d / 'status.json').read_text(encoding='utf-8')
        # 替换写：时间和大小都一样，马上就要认出来
        self.put(d / 'status.json', old.replace('"seconds": 11', '"seconds": 22'))
        os.utime(d / 'status.json', ns=(ns, ns))
        self.assertIn('"seconds": 22', self.check('同一时刻替换了两次')[0])
        # 刚写完时读到的：同一时刻又原地改了一次（签名完全一样），过几秒一定更正，这期间也不存进硬盘
        self.put(d / 'status.json', old.replace('"seconds": 11', '"seconds": 33'), 0)
        ns = os.stat(d / 'status.json').st_mtime_ns
        self.assertIn('"seconds": 33', self.outputs()[0])
        (d / 'status.json').write_text(old.replace('"seconds": 11', '"seconds": 44'), encoding='utf-8', newline='')
        os.utime(d / 'status.json', ns=(ns, ns))
        C._SUM_STATE.update(saved=None, wait=0)
        C.save_summaries()
        self.assertNotIn(b'"seconds":33', self.saved.read_bytes())
        self.wait(4)
        self.assertIn('"seconds": 44', self.check('过了几秒')[0])
        for name, text in (('answer.md', '第一版'), ('answer.md', '第二版')):   # 摘录也一样
            (d / name).write_text(text, encoding='utf-8')
            self.age(d / name, 0)
            if text == '第一版':
                self.outputs()
        self.wait(4)
        self.assertIn('第二版', self.check('摘录')[1])

    def test_status_changed_without_touching_the_folder(self):
        d = self.add('a')
        self.check()
        self.save()
        before = os.stat(d).st_mtime_ns
        for i, state in enumerate(('error', 'done')):
            path = d / 'status.json'
            path.write_text(json.dumps(dict(json.loads(path.read_text(encoding='utf-8')), state=state, seconds=i)), encoding='utf-8')
            self.age(path, 30 - i)
            os.utime(d, ns=(before, before))
            self.assertEqual(os.stat(d).st_mtime_ns, before)
            self.assertIn(f'"state": "{state}"', self.check(state)[0])

    def test_deleted_and_created_again_under_the_same_name(self):
        d = self.add('a', prompt='第一条', answer='甲乙')
        self.check()
        self.save()
        stamps = {p.name: os.stat(p).st_mtime_ns for p in d.iterdir()}
        shutil.rmtree(d)
        self.check('删掉以后')
        self.add('a', prompt='第二条', answer='丙丁')
        for name, ns in stamps.items():   # 连时间和大小都一样，只剩文件编号不同（别的系统会马上重用编号）
            if os.name == 'nt':
                os.utime(d / name, ns=(ns, ns))
        text = self.check('又建了同名的')
        self.assertIn('第二条', text[0])
        self.assertIn('丙丁', text[1])

    def test_clock_moved_back_and_forward_again(self):
        self.add('a', ago=20)
        self.add('b', kind='debate', ago=20)
        self.check()
        self.save()
        size = len(self.saved.read_bytes())
        for seconds in (-3, -3600, 3600 + 10, -86400 * 30, 86400 * 30, 86400 * 2):
            self.wait(seconds)
            self.check(f'时钟走了 {seconds} 秒')
            C._SUM_STATE['wait'] = 0
            C.save_summaries()
            self.check(f'时钟走了 {seconds} 秒，又存了一次')
        self.assertGreater(size, 200)

    def test_clock_moved_back_a_little(self):
        self.add('刚做完', ago=0)
        self.add('刚满一天', ago=86401)   # 只带一天的 now：算的时候已经去掉，拨回去以后又该带上
        self.assertEqual(self.check()[0].count('"now": {'), 1)
        self.save()
        for back, delivered in ((-2, 2), (-4, 1)):
            self.wait(back)
            got = self.check(f'拨回 {back} 秒')
            self.assertEqual((got[0].count('"now": {'), got[2].count('"delivery"')), (2 if delivered == 2 else 1, delivered))
            C._SUM_STATE.update(saved=None, wait=0)
            C.save_summaries()
            self.check('又存了一次')

    def test_clock_moved_back_over_the_one_day_line(self):
        self.add('a', ago=86400 - 5)
        for seconds, count in ((0, 1), (10, 0), (-8, 1), (20, 0)):   # 满一天就不带 now；拨回一天以内又该带上
            self.wait(seconds)
            self.assertEqual(self.check(f'走了 {seconds} 秒')[0].count('"now": {'), count)

    def test_record_from_the_future_is_not_cached(self):
        self.add('a', ago=-1000)   # 时钟往回拨过：结束时间比现在还晚
        self.save_nothing()
        self.assertNotIn('"delivery"', self.check('还没到')[2])
        self.wait(1001)
        self.assertIn('"delivery"', self.check('到了')[2])

    def save_nothing(self):
        self.outputs()
        C._SUM_STATE.update(saved=None, wait=0)
        self.assertFalse(C.save_summaries())
        self.assertFalse(self.saved.exists())

    def test_running_records_are_never_cached(self):
        self.add('a', 'running', status={'pid': os.getpid(), 'runner_claimed': True, 'updated': stamp(self.at)})
        self.add('b', 'queued', status={'updated': stamp(self.at)})
        self.save_nothing()
        self.assertFalse(C._SUM_CACHE)

    def test_stopped_then_resumed_then_finished(self):
        d = self.add('辩-a', 'stopped', 'debate', ago=600, answer=None)
        self.check()
        self.save()
        self.assertEqual(C.live_snapshot()['jobs'], {})
        with patch.object(C, 'refresh'), patch.object(C, 'pid_birth', return_value=None):
            C.reopen_debate(str(d))
            self.assertIn('"state": "queued"', self.check('放回排队')[0])
            self.wait(1)
            with patch.object(C, 'run_debate', lambda d, job: None):
                C.run_job(str(d))
            self.assertIn('"state": "running"', self.check('又跑起来了')[0])
            self.assertEqual(set(C.live_snapshot()['jobs']), {'辩-a'}, '一份发言都没留下的也要马上回到实况里')
            self.wait(1)
            C.set_status(str(d), state='done', finished=C.now(), seconds=77)
        self.assertIn('"seconds": 77', self.check('做完了')[0])
        self.wait(10)
        C._SUM_STATE['wait'] = 0
        C.save_summaries()
        self.assertIn('"seconds": 77', self.check('做完又存过')[0])

    def test_language_and_settings(self):
        self.sample()
        config = self.root / 'config.json'
        seen = set()
        for cfg in ({}, {'panel': {'lang': 'en'}}, {'panel': {'lang': 'ko'}}, {'codex': {'model': 'gpt-new', 'effort': 'low'}},
                    {'panel': {'lang': 'zh', 'theme': 'light'}}, {'panel': {'lang': 'en'}}):
            self.put(config, cfg)
            seen.add(self.check(str(cfg))[0])
            C._SUM_STATE['wait'] = 0
            self.assertTrue(C.save_summaries(), '设置变了，那份整个重写')
            self.check(str(cfg) + ' 存过')
        self.assertEqual(len(seen), 5)

    def test_renamed_moved_and_ambiguous_topics(self):
        self.topic('旧', '旧')
        self.add('a', thread='旧')
        self.add('b', thread='新')
        key = lambda name: {n: s.get('thread_key') for n, s in C.all_summaries()}[name]
        self.check()
        self.save()
        self.assertEqual(key('a'), '旧')
        self.topic('旧', '新', age=5)   # 同一个文件，里面的名字改了
        self.check('改名')
        self.assertEqual((key('a'), key('b')), (C.thread_key('旧'), '旧'))
        os.replace(self.topics / '旧.json', self.topics / '搬走.json')
        self.check('文件换了名字')
        self.assertEqual(key('b'), '搬走')
        self.topic('又一个', '新 ', age=4)
        self.check('多了一个只差空格的')
        self.topic(C.thread_key('新'), '新', age=4)
        self.check('有了正式的文件')
        self.assertEqual(key('b'), C.thread_key('新'))

    def test_unreadable_topic_keeps_the_last_known_key(self):
        self.topic('旧', '旧')
        self.add('a', thread='旧')
        self.outputs()
        self.topic('旧', '旧', age=0)
        with patch.object(C, 'read_topic', return_value=None):
            self.assertEqual(C.all_summaries()[0][1]['thread_key'], '旧')
        self.topic('旧', '旧')
        self.save()
        self.topic('旧', '旧', age=0)
        with patch.object(C, 'read_topic', return_value=None):
            self.assertEqual(self.reopened(), self.truth(), '新进程不拿存着的话题键顶替')
        self.assertEqual(self.check('又能读了') and C.all_summaries()[0][1]['thread_key'], '旧')

    def test_old_debate_follows_its_summary(self):
        d = self.add('辩-a', kind='debate', answer='- 主持人：Claude\n\n## 结论\n\n一。\n')
        self.check()
        self.save()
        self.put(d / 'summary.md', '- 主持人：Codex · x（原主持人出错，已换人）\n\n## 结论\n\n二。\n', 30)
        self.assertIn('原主持人出错，已换人', self.check('主持人换了人')[0])
        (d / 'summary.md').unlink()
        self.check('结论没了')


class SavedFileTests(LoadEnv, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.sample()
        self.want = self.check()
        self.save()

    def test_damaged_file_only_means_reading_again(self):
        good = self.saved.read_bytes()
        head, body = good.split(b'\n', 1)
        rng = random.Random(7)
        cases = {'空的': b'', '半截': good[:len(good) // 2], '全是零': bytes(len(good)), '后半是零': good[:900] + bytes(len(good) - 900),
                 '不是文件头': b'{"key"\n' + body, '一层套一层': b'[' * 9000, '文件头是数组': b'[]\n' + body, '时间不是数字': re.sub(rb'"at": [\d.]+', b'"at": "x"', head) + b'\n' + body,
                 '以后的时间': re.sub(rb'"at": [\d.]+', b'"at": 9e12', head) + b'\n' + body, '乱码': rng.randbytes(5000),
                 '标题被改': good.replace('问题'.encode(), '别的'.encode()), '状态被改': good.replace(b'"state":"done"', b'"state":"gone"'),
                 '名字对调': good.replace(b'20260101-000001', b'20260201-000001')}
        for i in range(12):
            at = rng.randrange(len(head) + 1, len(good))
            cases[f'第 {at} 个字节'] = good[:at] + bytes([good[at] ^ 1 << i % 8]) + good[at + 1:]
        for name, data in cases.items():
            self.assertNotEqual(data, good, name)
            self.saved.write_bytes(data)
            self.assertEqual(self.reopened(), self.want, name)
            with new_process():   # 坏的那份会被整份换掉，不会把坏的行带进新的
                self.outputs()
                self.assertTrue(C.save_summaries() or data.startswith(head), name)
                self.assertEqual(self.reopened(), self.want, name)

    def test_file_held_by_another_program(self):
        with new_process(), patch('builtins.open', self.refuse(open)):
            self.assertEqual(self.outputs(), self.want)
            C._SUM_STATE.update(saved=None, wait=0)
            before = self.saved.read_bytes()
        self.assertEqual(self.saved.read_bytes(), before)
        with patch.object(os, 'replace', self.refuse(os.replace)), patch.object(time, 'sleep') as sleep:
            C._SUM_STATE.update(saved=None, wait=0)
            self.assertFalse(C.save_summaries())
            self.assertLessEqual(sleep.call_count, 1, '写不成就下次再说，不在这里等')
            with patch.object(C, 'write_atomic') as write, patch.object(C, '_saved_rows') as read:
                self.assertFalse(C.save_summaries())
                self.assertFalse(write.called or read.called, '一分钟内不再试')
        self.wait(61)
        self.assertTrue(C.save_summaries())
        self.assertFalse([p.name for p in self.work.iterdir() if p.name.endswith('.tmp')])

    def refuse(self, fn):
        def call(path, *args, **kw):
            if self.saved in (Path(str(x)) for x in (path, *args[:1])):
                raise PermissionError(13, 'held', str(self.saved))
            return fn(path, *args, **kw)
        return call

    @unittest.skipUnless(os.name == 'nt', 'Windows sharing modes')
    def test_file_opened_exclusively(self):
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        k32.CreateFileW.restype = ctypes.c_void_p
        handle = k32.CreateFileW(str(self.saved), 0x80000000, 0, None, 3, 0, None)   # 不许别人读，也不许别人换掉
        self.assertNotIn(handle, (None, ctypes.c_void_p(-1).value))
        try:
            self.assertEqual(self.reopened(), self.want)
            C._SUM_STATE.update(saved=None, wait=0)
            self.assertFalse(C.save_summaries())
        finally:
            k32.CloseHandle(ctypes.c_void_p(handle))
        self.assertEqual(self.reopened(), self.want)

    def test_other_program_version_or_folder_never_uses_it(self):
        for change in (dict(LOADED_CODE='other'), dict(VERSION='0'), dict(REC_DIR=str(self.root / '别处'))):
            with self.subTest(change=change), patch.multiple(C, **change):
                self.assertEqual(C._saved_rows(C._saved_key(C.load_cfg())), (0, {}))
        with patch.object(time, 'tzname', ('X', 'Y')):
            self.assertEqual(C._saved_rows(C._saved_key(C.load_cfg())), (0, {}))
        before = self.saved.read_bytes()
        for name, value in (('LOADED_CODE', 'other'), ('PANEL_ON', False), ('SEEN_MEMORY', [{}])):
            with self.subTest(name=name), patch.object(C, name, value):   # 刚升级时的旧进程、自检、设计预览都不写
                C._SUM_STATE.update(saved=None, wait=0)
                self.assertFalse(C.save_summaries())
        self.assertEqual(self.saved.read_bytes(), before)

    def test_writers_and_readers_at_the_same_time(self):
        key, errors, reads = C._saved_key(C.load_cfg()), [], []
        whole = len(C._saved_rows(key)[1])
        stop = threading.Event()
        def writer():   # 几个进程各写各的：互不加锁
            for _ in range(25):
                C._SUM_STATE.update(saved=None, wait=0)
                C.save_summaries()
        def reader():
            while not stop.is_set():
                _, rows = C._saved_rows(key)
                if rows and (len(rows) != whole or any(C._saved_row(rows, name) is None for name in rows)):
                    errors.append(len(rows))
                reads.append(bool(rows))
        with patch.object(C, '_SUM_LOCK', contextlib.nullcontext()):
            readers, writers = ([threading.Thread(target=f) for _ in range(n)] for f, n in ((reader, 2), (writer, 3)))
            for t in readers + writers:
                t.start()
            for t in writers:
                t.join()
            stop.set()
            for t in readers:
                t.join()
        self.assertFalse(errors)
        self.assertTrue(any(reads))
        self.assertEqual(self.reopened(), self.want)

    def test_rows_from_two_processes_are_merged(self):
        with new_process():
            self.add('只有这个进程见过')
            C._SUM_STATE['wait'] = 0
            C.write_panel()   # 后台任务只看最近 300 条，也不读摘录
            self.assertTrue(C.save_summaries())
        self.check('合在一起')
        with new_process():
            self.assertNotIn('answer.md', {Path(p).name for p in self.opened(C.write_index)})
            self.assertEqual(self.outputs()[1], self.truth()[1])

    def test_only_a_batch_of_new_records_is_worth_writing(self):
        with patch.object(C, 'SUM_BATCH', 4):
            for i in range(5):
                self.assertFalse(C.save_summaries())
                self.add(f'new-{i}')
                self.outputs()
                if i == 3:
                    self.assertTrue(C.save_summaries())

    def test_deleted_text_does_not_stay_on_disk(self):
        d = self.add('秘密', prompt='不想留下的问题', answer='不想留下的回答', ago=9000)
        self.save()
        self.assertIn('不想留下的问题', self.saved.read_text(encoding='utf-8', errors='replace'))
        with patch.object(C, '_expire_panel_drafts', return_value={}):
            self.assertEqual(C.delete_items(records=['秘密'], permanent=True)['record_ids'], ['秘密'])
        self.assertFalse(d.exists())
        self.assertNotIn('不想留下的', self.saved.read_text(encoding='utf-8', errors='replace'))
        self.check('删除以后')
        self.assertTrue(C.save_summaries())
        self.assertNotIn('不想留下的', self.saved.read_text(encoding='utf-8', errors='replace'))

    def test_deleted_while_the_file_is_being_written(self):
        d = self.add('秘密', prompt='不想留下的问题', answer='不想留下的回答', ago=9000)
        self.add('留下', ago=9000)
        self.save()
        write = C.write_atomic
        def late(path, data, *args, **kw):
            if path == C._saved_path() and data and d.exists():   # 内容已经拼好，这时另一个窗口把记录删了
                shutil.rmtree(d)
                C.forget_saved_summaries()
            return write(path, data, *args, **kw)
        C._SUM_STATE.update(saved=None, wait=0)
        with patch.object(C, 'write_atomic', late):
            C.save_summaries()
        self.assertFalse(d.exists())
        self.assertNotIn('不想留下的', self.saved.read_text(encoding='utf-8', errors='replace'))
        self.check('写到一半被删掉')
        self.assertTrue(C.save_summaries(), '下一次照常存')
        self.assertIn('留下', self.saved.read_text(encoding='utf-8', errors='replace'))

    def test_deleting_a_topic_checks_the_current_owner(self):
        self.topic(C.thread_key('共用'), '共用', turns=[])
        self.add('用着', 'running', thread='共用', status={'pid': os.getpid(), 'runner_claimed': True, 'updated': stamp(self.at)})
        self.save()
        with new_process():
            result = C.delete_items(topics=[C.thread_key('共用')], dry_run=True)
        self.assertEqual(result['topic_keys'], [])

    def test_runner_saves_after_the_job_and_never_fails_because_of_it(self):
        self.saved.unlink()
        def run(d):
            self.assertFalse(self.saved.exists())
            C.write_panel()
        with new_process(), patch.object(C, 'run_job', run):
            self.assertEqual(C.main(['run', 'x']), 0)
        self.assertTrue(self.saved.exists())
        self.assertEqual(self.reopened(), self.want)
        with new_process(), patch.object(C, 'write_atomic', side_effect=OSError('disk full')), patch.object(C, 'run_job'):
            self.assertEqual(C.main(['run', 'x']), 0)
        with new_process(), patch.object(C, 'run_job', side_effect=C.CouncilError('x')), patch('builtins.print'):
            self.assertNotEqual(C.main(['run', 'x']), 0)


class BusyTests(LoadEnv, unittest.TestCase):
    def rows(self, limited=True):
        keys = lambda topics: {t['key']: t['busy'] for t in topics}
        with patch.object(C, '_maybe_busy', C._maybe_busy if limited else lambda *a: None):
            C.write_panel()
            data = json.loads(Path(C.PANEL_DATA).read_text(encoding='utf-8').split('=', 1)[1].strip().rstrip(';'))
            return keys(C.build_index()['topics']), keys(data['threads'])

    def test_busy_is_the_same_as_trying_every_lock(self):
        for name in ('空闲', '正在跑', '刚做完', '这个进程占着', '读不出来'):
            self.topic(C.thread_key(name), name)
        lock = {name: C.ThreadLock(str(self.topics / (C.thread_key(name) + '.lock'))) for name in ('正在跑', '刚做完', '这个进程占着', '读不出来')}
        self.add('a', thread='空闲', ago=9000)
        self.add('b', 'running', thread='正在跑', status={'pid': os.getpid(), 'runner_claimed': True, 'updated': stamp(self.at)})
        self.add('c', thread='刚做完', ago=20)
        idle = str(self.topics / (C.thread_key('空闲') + '.lock'))
        with C.ThreadLock(idle):   # 用过的话题都留着一个 .lck
            pass
        with lock['正在跑'], lock['刚做完'], lock['这个进程占着']:
            got = self.rows()
            self.assertEqual(got, self.rows(limited=False))
            self.assertEqual({k for k, busy in got[0].items() if busy}, {C.thread_key(n) for n in ('正在跑', '刚做完', '这个进程占着')})
            with patch.object(C, 'ThreadLock', wraps=C.ThreadLock) as tried:
                C.build_index()
                self.assertTrue(tried.called)
                self.assertNotIn(idle, [call.args[0] for call in tried.call_args_list])
        self.assertFalse(any(self.rows()[0].values()))
        self.assertFalse(C._HELD_TOPICS)
        d = self.records / '20260301-000001-问-半截'   # 刚写到一半、读不出来的记录：说不准是哪个话题，全部试
        d.mkdir()
        (d / 'job.json').write_text('{', encoding='utf-8')
        self.age(d, 60)
        with lock['读不出来'], patch.object(C, '_HELD_TOPICS', set()):
            self.assertTrue(self.rows()[0][C.thread_key('读不出来')])
            self.assertEqual(self.rows(), self.rows(limited=False))

    def test_idle_topics_are_otherwise_checked_as_before(self):
        """没有提问占着的话题只省掉抢锁：旧版本留下的 .lock、锁文件被指到别处去，结果都和逐个试锁一样。"""
        path = {name: self.topics / (C.thread_key(name) + '.lock') for name in ('空闲', '旧版占着', '旧版没了', '锁被指走')}
        for name, lock in path.items():
            self.topic(C.thread_key(name), name)
            self.add('a-' + name, thread=name, ago=9000)
            with C.ThreadLock(str(lock)):
                pass
        path['旧版占着'].write_text(str(os.getpid()), encoding='utf-8')   # 旧版本把进程号写在 .lock 里
        path['旧版没了'].write_text('4999999', encoding='utf-8')
        lstat = os.lstat
        for suffix in ('', '.lck'):
            def redirect(file, *args, **kwargs):
                if str(file) == str(path['锁被指走']) + suffix:
                    return os.stat_result((stat.S_IFLNK,) + (0,) * 9)
                return lstat(file, *args, **kwargs)
            with self.subTest(suffix=suffix), patch.object(os, 'lstat', redirect):
                got = self.rows()
                self.assertEqual(got, self.rows(limited=False))
                self.assertEqual(got[0], {C.thread_key('空闲'): False, C.thread_key('旧版占着'): True, C.thread_key('旧版没了'): False})

    def test_newer_records_outside_the_batch_mean_trying_every_lock(self):
        self.topic(C.thread_key('排得很后'), '排得很后')
        began = self.at - 5 * 86400
        for i in range(302):
            self.record(time.strftime('%Y%m%d-%H%M%S', time.localtime(began + i)) + '-问-x', state='running' if i == 0 else 'done',
                        finished=stamp(began), thread='排得很后' if i == 0 else None)
        with C.ThreadLock(str(self.topics / (C.thread_key('排得很后') + '.lock'))), patch.object(C, '_HELD_TOPICS', set()):
            self.put(self.root / 'config.json', {'limits': {'queue_timeout_seconds': 7 * 86400}})   # 用户把排队时限改长了
            self.assertEqual(self.rows()[1], {C.thread_key('排得很后'): True})
            self.put(self.root / 'config.json', {'limits': {'queue_timeout_seconds': 0, 'call_timeout_seconds': 86400}})   # 最高强度能答 4 天
            self.assertEqual(self.rows()[1], {C.thread_key('排得很后'): True})
            self.put(self.root / 'config.json', {})
            self.wait(-4 * 86400)   # 才过去一天
            self.assertEqual(self.rows()[1], {C.thread_key('排得很后'): True})


class LiveTests(LoadEnv, unittest.TestCase):
    def live(self, name, ago=0, **extra):
        d = self.records / name
        self.put(d / 'live.json', {'v': 1, 't': self.at - ago, 'id': name, 'seats': {'ask': 'codex'}, 'act': {}, 'flow': [], **extra}, 0)

    def test_long_gaps_give_the_same_answer_as_reading_everything(self):
        """同样的变化、同样的间隔，和每次都重读全部的旧做法对着比。"""
        rng, old = random.Random(20), functools.lru_cache(maxsize=4)(C._live_candidates.__wrapped__)
        states = ('done', 'error', 'stopped', 'interrupted', 'running', 'queued')
        serial = iter(range(99))
        def add():
            name = f'r{next(serial):02}'
            self.add(name, rng.choice(states), ago=rng.choice((0, 5, 19, 25, 4000)), write_age=rng.choice((0, 60)),
                     status=rng.choice(({}, {'pid': os.getpid()}, {'pid': 4, 'pid_birth': 'gone', 'runner_claimed': True}, {'fetched_at': self.at - 9})))
            if rng.random() < .7:
                self.live(name)
        def change():
            path = rng.choice(sorted(self.records.glob('*/status.json')))
            st = C.rjson(path) or {'state': 'queued'}
            st.update(rng.choice(({'state': 'running', 'updated': stamp(self.at), 'pid': os.getpid()}, {'fetched_at': self.at},
                                  {'state': 'done', 'finished': stamp(self.at), 'updated': stamp(self.at)}, {'pid': 4, 'pid_birth': 'gone'})))
            self.put(path, st, 0, atomic=rng.random() < .8)
        def remove():
            shutil.rmtree(rng.choice(sorted(p for p in self.records.iterdir() if p.is_dir())))
        def broken():
            (rng.choice(sorted(p for p in self.records.iterdir() if p.is_dir())) / 'status.json').write_text('{', encoding='utf-8')
        for _ in range(8):
            add()
        shown = 0
        for i in range(150):
            self.wait(rng.choice((0, 0, 0, 19, 30)))   # 变化可能在隔着的这段时间的任何一刻发生
            for step in rng.sample([add, change, change, change, remove, broken], rng.choice((0, 1, 1, 2))):
                if len(list(self.records.iterdir())) > 4 or step is add:
                    step()
            if rng.random() < .3:
                C._notify_live(str(rng.choice(sorted(p for p in self.records.iterdir() if p.is_dir()))), self.at)
            self.wait(rng.choice((.5, 1, 3, 15, 21, 21, 40)))
            got = C.live_snapshot()['jobs']
            with patch.object(C, '_live_candidates', old), patch.object(C, '_long_over', lambda *a: False):
                self.assertEqual(json.dumps(got, sort_keys=True), json.dumps(C.live_snapshot()['jobs'], sort_keys=True), f'第 {i} 步')
            shown += bool(got)
        self.assertGreater(shown, 30)

    def test_a_notified_record_stays_watched(self):
        d = self.add('old', ago=9000)
        C._notify_live(str(d), self.at)   # 早就结束了，但刚收到过通知：通知过期以后也接着看它
        self.assertEqual(set(C.live_snapshot()['jobs']), {'old'})
        self.wait(15)
        self.assertEqual(set(C.live_snapshot()['jobs']), {'old'})
        self.put(d / 'status.json', dict(C.rjson(d / 'status.json'), fetched_at=self.at), 0)
        self.wait(10)
        self.assertEqual(set(C.live_snapshot()['jobs']), {'old'})
        self.wait(11)
        self.assertEqual(set(C.live_snapshot()['jobs']), set())

    def test_a_gap_reads_only_what_changed(self):
        for i in range(9):
            self.add(f'old-{i}', ago=9000)
        self.add('live', 'running', status={'pid': os.getpid(), 'updated': stamp(self.at), 'runner_claimed': True})
        self.live('live')
        self.assertEqual(set(C.live_snapshot()['jobs']), {'live'})
        self.wait(600)
        self.assertFalse([p for p in self.opened(C.live_snapshot) if 'old-' in p])
        d = self.records / 'old-3'   # 隔得久的这段时间里又跑起来了
        folder = os.stat(d).st_mtime_ns
        path = d / 'status.json'
        self.put(path, dict(json.loads(path.read_text(encoding='utf-8')), state='running', updated=stamp(self.at), pid=os.getpid()), 0, atomic=False)
        os.utime(d, ns=(folder, folder))
        self.wait(30)
        self.assertEqual(set(C.live_snapshot()['jobs']), {'live', 'old-3'})


class DebateDefaultsTests(LoadEnv, unittest.TestCase):
    def test_panel_gets_the_same_defaults_a_debate_really_uses(self):
        for cfg in ({}, {'debate': {'a': 'claude', 'b': 'antigravity', 'moderator': 'codex', 'rounds': 3}}, {'debate': {'rounds': 1}}):
            with self.subTest(cfg=cfg):
                self.put(self.root / 'config.json', cfg)
                self.assertTrue(C.write_panel())
                data = json.loads(Path(C.PANEL_DATA).read_text(encoding='utf-8').split('=', 1)[1].strip().rstrip(';'))
                self.assertEqual(data['debate'], C.model_options()['current']['debate'])
                with patch.object(C, 'refresh'), patch.object(C, 'choice_context', return_value=({}, {})), \
                        patch.object(C.Participant, 'selected', lambda self, *a: self.to_dict()):
                    job = C.rjson(str(Path(C.create_debate_job('题目')) / 'job.json'))
                used = {**{k: job[k]['engine'] for k in ('a', 'b', 'moderator')}, 'rounds': job['rounds']}
                self.assertEqual({k: v.split(':')[0] if isinstance(v, str) else v for k, v in data['debate'].items()}, used)


class NotModifiedTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        test_panel_ask.PanelApiTests.setUp(self)
        (self.root / '面板素材').mkdir(exist_ok=True)
        (self.root / '面板.html').write_text('<!doctype html><body><script>let a = 1</script>面板', encoding='utf-8')
        (self.root / '面板素材' / 'a.js').write_text('let a = 1', encoding='utf-8')
        self.enterContext(patch.object(C, 'panel_icon_version', lambda: self.icons))
        self.icons = '0' * 16

    quit = test_panel_ask.PanelApiTests.quit

    def get(self, path, **headers):
        request = urllib.request.Request(f'http://127.0.0.1:{self.port}/' + urllib.request.quote(path),
                                         headers={k.replace('_', '-'): v for k, v in headers.items()})
        try:
            with self.opener.open(request, timeout=10) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def test_browser_gets_304_until_any_byte_or_icon_changes(self):
        for path in ('面板.html', '面板素材/a.js'):
            file = self.root / path
            code, headers, body = self.get(path)
            mark = headers['Last-Modified']
            self.assertEqual((code, headers['Cache-Control'], body), (200, 'no-cache', file.read_bytes()))
            self.assertLess(time.mktime(time.strptime(mark, '%a, %d %b %Y %H:%M:%S GMT')), time.time() - 86400)
            code, again, body = self.get(path, If_Modified_Since=mark)
            self.assertEqual((code, body, again['Last-Modified'], again['ETag']), (304, b'', mark, headers['ETag']))
            self.assertEqual(again['Content-Security-Policy'], headers['Content-Security-Policy'])
            # 别的日期一律重新给；带着 ETag 来问时只看 ETag
            for asked in ({'If_Modified_Since': 'Fri, 01 Jan 2100 00:00:00 GMT'}, {'If_Modified_Since': 'x'},
                          {'If_Modified_Since': mark, 'If_None_Match': 'W/"other"'}):
                self.assertEqual(self.get(path, **asked)[0], 200)
            self.assertEqual(self.get(path, If_None_Match=headers['ETag'])[0], 304)
            # 同一秒、同样大小地换掉：不能再说没变
            ns, new = os.stat(file).st_mtime_ns, file.with_name('new')
            new.write_bytes(file.read_bytes().replace(b'a = 1', b'a = 2'))
            os.utime(new, ns=(ns, ns))
            os.replace(new, file)
            code, changed, body = self.get(path, If_Modified_Since=mark, Accept_Encoding='gzip')
            self.assertEqual((code, body), (200, file.read_bytes()))
            self.assertNotEqual(changed['Last-Modified'], mark)
            self.icons = '1' * 16   # 换了图标：页面里的图标地址要跟着变
            self.assertEqual(self.get(path, If_Modified_Since=changed['Last-Modified'])[0], 200 if path == '面板.html' else 304)

    def test_data_files_and_one_time_notice(self):
        for path in ('面板数据.js', '面板索引.js', '面板统计.js'):
            code, headers, _ = self.get(path)
            self.assertEqual((code, headers['Last-Modified']), (200, None), path)
            self.assertEqual(self.get(path, If_None_Match=headers['ETag'])[0], 304)
        mark = self.get('面板.html')[1]['Last-Modified']
        C.wjson(str(self.root / 'config.json.notice'), {'message': '配置已恢复'})
        code, headers, body = self.get('面板.html', If_Modified_Since=mark)
        self.assertEqual((code, headers['Last-Modified'], '配置已恢复' in body.decode('utf-8')), (200, None, True))
        self.assertEqual(self.get('面板.html', If_Modified_Since=mark)[0], 304)

    def test_record_page_written_twice_within_a_second(self):
        rid = self.record('20260101-000001-问-a')
        path, bodies = f'会商记录/{rid}/view.js', []
        mark = None
        for i in range(4):
            C.wjson(self.records / rid / 'status.json', {'state': 'done', 'finished': stamp(time.time()), 'error': str(i)})
            C.write_view(str(self.records / rid))
            code, headers, body = self.get(path, **({'If_Modified_Since': mark} if mark else {}))
            self.assertEqual((code, body), (200, (self.records / rid / 'view.js').read_bytes()))
            bodies.append(body)
            mark = headers['Last-Modified']
            self.assertEqual(self.get(path, If_Modified_Since=mark)[0], 304)
        self.assertEqual(len(set(bodies)), 4)


if __name__ == '__main__':
    unittest.main()
