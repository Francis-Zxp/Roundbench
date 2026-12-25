import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import council

FMT = '%Y-%m-%d %H:%M:%S'


def stamp(t):
    return time.strftime(FMT, time.localtime(t))


class CouncilEnv:
    """把会商台的数据目录指到临时文件夹（混入类，用在 unittest.TestCase 里）。面板里那些要联网、查进程的部分换成空实现。"""

    def setUpEnv(self):
        tmp = tempfile.TemporaryDirectory(prefix='council-env-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.records, self.topics, self.work = self.root / '会商记录', self.root / '话题', self.root / 'workspace'
        for d in (self.records, self.topics, self.work):
            d.mkdir()
        p = patch.multiple(council, PANEL_ON=True, REC_DIR=str(self.records), TOPIC_DIR=str(self.topics),
                           WORK_DIR=str(self.work), KEEP_FILE=str(self.root / 'keep.json'),
                           PANEL_DATA=str(self.root / '面板数据.js'), PANEL_INDEX=str(self.root / '面板索引.js'),
                           PANEL_STATS=str(self.root / '面板统计.js'), STATS_CACHE=str(self.work / 'cache.json'),
                           STATS_LOG=str(self.work / 'stats.log'), SERVER_FILE=str(self.root / '面板服务.json'),
                           _IDX_LAST={}, _SUM_CACHE={}, _TXT_CACHE={}, _SEEN_CACHE={}, SEEN_MEMORY=[None], ensure_taskbar=lambda: None,
                           panel_state=lambda refresh_codex=False: {}, ag_panel_info=lambda force=False: {},
                           claude_live_cached=lambda: {}, claude_plan_usage=lambda: None, agents_list=lambda: [])
        p.start()
        self.addCleanup(p.stop)
        self.seen_file = self.root / '已读.json'

    def record(self, name, finished=None, state='done', kind='ask', **job):
        d = self.records / name
        d.mkdir()
        base = {'kind': kind, 'id': name, 'created': finished or stamp(time.time()), 'source': '终端',
                'target': {'engine': 'codex'}, 'prompt': '问题 ' + name} if kind == 'ask' else \
               {'kind': kind, 'id': name, 'created': finished or stamp(time.time()), 'source': '终端',
                'question': '问题 ' + name, 'a': {'engine': 'codex'}, 'b': {'engine': 'claude'}}
        (d / 'job.json').write_text(json.dumps(dict(base, **job), ensure_ascii=False), encoding='utf-8')
        st = {'state': state, 'started': finished or stamp(time.time())}
        if state in ('done', 'error'):
            st['finished'] = finished or stamp(time.time())
        (d / 'status.json').write_text(json.dumps(st), encoding='utf-8')
        return name

    def write_seen(self, since, ids=None):
        self.seen_file.write_text(json.dumps({'v': 1, 'since': since, 'ids': ids or {}}), encoding='utf-8')


class SeenStoreTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()

    def test_missing_file_means_nothing_is_unread(self):
        self.assertEqual(council.read_seen(), {'v': 1, 'since': None, 'ids': {}})
        name = self.record('20261128-100000-问-a')
        self.assertFalse(council.is_unread(council.job_summary(str(self.records / name), council.load_cfg()), council.read_seen()))

    def test_mark_and_read_back_with_by(self):
        r = council.mark_seen(['a', 'b'], 'widget')
        self.assertIsNotNone(r['since'])
        self.assertEqual(set(r['ids']), {'a', 'b'})
        self.assertEqual(r['ids']['a']['by'], 'widget')
        self.assertEqual(council.read_seen()['ids']['b']['by'], 'widget')
        on_disk = json.loads(self.seen_file.read_text(encoding='utf-8'))
        self.assertEqual(on_disk['v'], 1)
        self.assertEqual(set(on_disk['ids']), {'a', 'b'})
        council.mark_seen(['a'], 'panel')   # 已经记过的不改
        self.assertEqual(council.read_seen()['ids']['a']['by'], 'widget')
        council.mark_seen(['ghost-id'], 'nonsense')   # 未知编号照记；by 不认识就当 panel
        self.assertEqual(council.read_seen()['ids']['ghost-id']['by'], 'panel')

    def test_read_seen_is_cached_until_the_file_changes(self):
        self.write_seen(1.0, {'x': {'t': 1.0, 'by': 'panel'}})
        first = council.read_seen()
        self.assertIs(council.read_seen(), first)
        with patch.object(council, 'rjson', side_effect=AssertionError('不该重读')):
            council.read_seen()
        council.mark_seen(['y'], 'ai')
        self.assertIn('y', council.read_seen()['ids'])

    def test_keeps_at_most_2000_newest(self):
        ids = {f'old-{i}': {'t': float(i), 'by': 'panel'} for i in range(council.SEEN_MAX)}
        self.write_seen(1.0, ids)
        council.mark_seen(['fresh-1', 'fresh-2'], 'panel')
        got = council.read_seen()['ids']
        self.assertEqual(len(got), council.SEEN_MAX)
        self.assertIn('fresh-2', got)
        self.assertNotIn('old-0', got)
        self.assertNotIn('old-1', got)
        self.assertIn('old-2', got)

    def test_concurrent_writers_never_raise_and_most_land(self):
        errors = []

        def work(k):
            try:
                for i in range(8):
                    council.mark_seen([f'w{k}-{i}'], 'ai')
            except Exception as e:   # pragma: no cover
                errors.append(e)
        ts = [threading.Thread(target=work, args=(k,)) for k in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errors, [])
        json.loads(self.seen_file.read_text(encoding='utf-8'))   # 文件完好
        self.assertEqual(len(council.read_seen()['ids']), 48)

    def test_lock_held_by_someone_else_is_skipped_without_error(self):
        council.mark_seen(['a'], 'panel')
        Path(str(self.seen_file) + '.lock').write_text('x')
        with patch.object(council.time, 'sleep', lambda s: None), patch.object(council.os.path, 'getmtime', return_value=time.time()):
            r = council.mark_seen(['b'], 'panel')
        self.assertNotIn('b', r['ids'])
        self.assertNotIn('b', council.read_seen()['ids'])

    def test_stale_lock_is_taken_over(self):
        council.mark_seen(['a'], 'panel')
        lock = Path(str(self.seen_file) + '.lock')
        lock.write_text('x')
        old = time.time() - 60
        os.utime(lock, (old, old))
        self.assertIn('b', council.mark_seen(['b'], 'panel')['ids'])

    def test_corrupt_file_is_archived_before_rebuilding(self):
        self.seen_file.write_text('{坏了', encoding='utf-8')
        r = council.mark_seen(['a'], 'panel')
        self.assertIsNotNone(r['since'])
        self.assertIn('a', r['ids'])
        self.assertEqual(next(self.root.glob('已读.json.坏-*')).read_text(encoding='utf-8'), '{坏了')

    def test_ensure_seen_creates_once(self):
        council.ensure_seen()
        since = json.loads(self.seen_file.read_text(encoding='utf-8'))['since']
        self.assertAlmostEqual(since, time.time(), delta=5)
        time.sleep(0.02)
        council.ensure_seen()
        self.assertEqual(json.loads(self.seen_file.read_text(encoding='utf-8'))['since'], since)

    def test_unread_rules(self):
        now = time.time()
        self.write_seen(now - 600, {'20261128-110000-问-seen': {'t': now, 'by': 'panel'}})
        cfg = council.load_cfg()
        names = {
            'new': self.record('20261128-110000-问-new', stamp(now - 60)),
            'before': self.record('20261128-110000-问-before', stamp(now - 3600)),
            'seen': self.record('20261128-110000-问-seen', stamp(now - 60)),
            'err': self.record('20261128-110000-问-err', stamp(now - 30), state='error'),
            'run': self.record('20261128-110000-问-run', state='running'),
            'debate': self.record('20261128-110000-辩-d', stamp(now - 20), kind='debate'),
            'stopped': self.record('20261128-110000-问-stop', stamp(now - 10), state='stopped'),
        }
        seen = council.read_seen()
        got = {k: council.is_unread(council.job_summary(str(self.records / v), cfg), seen) for k, v in names.items()}
        self.assertEqual(got, {'new': True, 'before': False, 'seen': False, 'err': True, 'run': False, 'debate': True, 'stopped': False})
        self.assertEqual(council.unread_count(), 3)

    def test_interrupted_counts_but_timeout_does_not(self):
        now = time.time()
        self.write_seen(now - 600)
        base = {'id': 'x', 'state': 'running', 'started': stamp(now - 100), 'updated': stamp(now - 50)}
        seen = council.read_seen()
        self.assertTrue(council.is_unread(dict(base, stale_reason='exited'), seen))
        self.assertFalse(council.is_unread(dict(base, stale_reason='timeout'), seen))

    def test_memory_mode_never_touches_the_disk(self):
        council.SEEN_MEMORY[0] = {'v': 1, 'since': time.time() - 100, 'ids': {}}
        council.ensure_seen()
        council.mark_seen(['a'], 'panel')
        self.assertIn('a', council.read_seen()['ids'])
        self.assertFalse(self.seen_file.exists())
        self.assertFalse(Path(str(self.seen_file) + '.lock').exists())

    def test_preview_memory_uses_displayed_terminal_version_and_rejects_old_ack(self):
        council.SEEN_MEMORY[0] = {'v': 1, 'since': 1, 'ids': {}}
        item = {'id': 'x', 'state': 'done', 'finished': stamp(time.time()), 'result_version': 'first'}
        def sign(version):
            return council.preview_seen_receipt(['x'], 'widget', [item], {'x': version})
        with patch.object(council, 'job_status_readonly', side_effect=AssertionError('disk read')):
            self.assertEqual(sign('first'), {'ok': True, 'unread': 0, 'confirmed': ['x']})
            item['result_version'] = 'second'
            self.assertEqual(sign('first'), {'ok': True, 'unread': 1, 'confirmed': []})
            self.assertEqual(sign('second'), {'ok': True, 'unread': 0, 'confirmed': ['x']})
            self.assertEqual(sign('first')['confirmed'], [])
            self.assertEqual(council.read_seen()['ids']['x']['version'], 'second')
            self.assertFalse(self.seen_file.exists())

    def test_two_exited_attempts_in_the_same_second_have_stable_distinct_versions(self):
        directory = council.create_ask_job('mock', 'two attempts')
        with patch.object(council, 'now', return_value=stamp(time.time())), patch.object(council, 'pid_alive', return_value=False):
            def interrupted():
                council.set_status(directory, publish=False, state='running', pid=41)
                version = council.result_version(council.job_status_readonly(directory))
                self.assertEqual(version, council.job_summary(directory, council.DEFAULTS)['result_version'])
                return version
            first = interrupted()
            council.set_status(directory, publish=False, state='error', finished=council.now())
            second = interrupted()
            self.assertNotEqual(first, second)

    def test_ambiguous_windows_components_are_never_used_for_seen_lookups(self):
        with patch.object(council, 'job_status_readonly') as lookup:
            ledger = council.mark_seen(['.. ', 'bad.', 'aux', 'nested/child', 'drive:name'])
        lookup.assert_not_called()
        self.assertEqual(ledger['ids'], {})


class PanelDataTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()

    def load(self, path, var):
        text = Path(path).read_text(encoding='utf-8')
        return json.loads(text[text.index('=') + 1:].strip().rstrip(';'))

    def test_u_and_rf_are_written_to_panel_data_and_index(self):
        now = time.time()
        self.write_seen(now - 600, {'20261128-110000-问-seen': {'t': now, 'by': 'ai'}})
        self.record('20261128-110000-问-new', stamp(now - 60), ref={'id': '20261127-090000-辩-src'})
        self.record('20261128-110000-问-seen', stamp(now - 60))
        self.record('20261128-110000-问-old', stamp(now - 7200))
        self.record('20261128-110000-问-run', state='running')
        council.write_panel()
        council.write_index()
        jobs = {j['id']: j for j in self.load(self.root / '面板数据.js', 'COUNCIL_DATA')['jobs']}
        self.assertEqual(jobs['20261128-110000-问-new'].get('u'), 1)
        self.assertEqual(jobs['20261128-110000-问-new'].get('rf'), '20261127-090000-辩-src')
        for k in ('seen', 'old', 'run'):
            self.assertNotIn('u', jobs[f'20261128-110000-问-{k}'])
        self.assertNotIn('rf', jobs['20261128-110000-问-seen'])
        recs = {r['id']: r for r in self.load(self.root / '面板索引.js', 'COUNCIL_INDEX')['records']}
        self.assertEqual(recs['20261128-110000-问-new'].get('u'), 1)
        self.assertEqual(recs['20261128-110000-问-new'].get('rf'), '20261127-090000-辩-src')
        self.assertNotIn('u', recs['20261128-110000-问-seen'])

    def test_u_is_not_frozen_by_the_summary_cache(self):
        now = time.time()
        self.write_seen(now - 600)
        name = self.record('20261128-110000-问-new', stamp(now - 60))
        council.write_panel()
        self.assertEqual(self.load(self.root / '面板数据.js', 'D')['jobs'][0].get('u'), 1)
        council.mark_seen([name], 'widget')
        council.write_panel()   # job.json、status.json 都没变，摘要走缓存；u 仍要变
        self.assertNotIn('u', self.load(self.root / '面板数据.js', 'D')['jobs'][0])
        council.write_index()
        self.assertNotIn('u', self.load(self.root / '面板索引.js', 'I')['records'][0])

    def test_first_panel_write_creates_seen_file_so_old_records_stay_read(self):
        self.record('20261128-110000-问-old', stamp(time.time() - 3600))
        council.write_panel()
        self.assertTrue(self.seen_file.exists())
        self.assertNotIn('u', self.load(self.root / '面板数据.js', 'D')['jobs'][0])

    def test_old_user_delivery_is_available_to_a_cold_widget_beyond_recent_jobs(self):
        now = time.time()
        self.write_seen(now - 7200)
        old = self.record('000', stamp(now - 1800))
        directory = self.records / old
        status = council.rjson(directory / 'status.json')
        delivery = {'id': '000:2', 't': now - 1800, 'k': 'answer', 'from': 'claude', 'to': 'user'}
        fetched = dict(delivery, id='000:3', k='fetched')
        council.save_json(directory / 'status.json', dict(status, flow=[delivery, fetched, {'k': 'answer'}]))
        for number in range(1, 301):
            self.record(f'{number:03}', stamp(now - 12000))
        council.write_panel()
        data = self.load(self.root / '面板数据.js', 'D')
        self.assertEqual((len(data['jobs']), data['records_total']), (300, 301))
        self.assertNotIn(old, {j['id'] for j in data['jobs']})
        indexed = next(r for r in council.build_index()['records'] if r['id'] == old)
        self.assertEqual((indexed['u'], indexed['delivery']), (1, delivery))
        council.mark_seen([old], 'widget', {old: indexed['result_version']})
        self.assertFalse(council.is_unread(indexed))

    def test_exited_runner_view_and_summary_share_the_receipt_version(self):
        name = self.record('exited', state='running')
        directory = self.records / name
        status = directory / 'status.json'
        council.save_json(status, dict(council.rjson(status), pid=120))
        with patch.object(council, 'pid_alive', return_value=False):
            summary = council.job_summary(str(directory), council.DEFAULTS)
            council.write_view(str(directory))
        detail = json.loads((directory / 'view.js').read_text(encoding='utf-8').split('] = ', 1)[1].strip().rstrip(';'))
        self.assertEqual(summary['stale_reason'], 'exited')
        self.assertEqual(detail['result_version'], summary['result_version'])


class PreviewTests(unittest.TestCase):
    """设计预览：已读只在内存里，/api/seen 只改内存，/api/ask 403，绝不写盘。"""

    def setUp(self):
        import importlib.util
        import urllib.request
        spec = importlib.util.spec_from_file_location('design_preview', Path(__file__).resolve().parents[1] / '设计预览.py')
        self.pv = importlib.util.module_from_spec(spec)
        with patch.object(council, 'HOME', str(Path(council.__file__).parent)):
            spec.loader.exec_module(self.pv)
        tmp = tempfile.TemporaryDirectory(prefix='preview-live-')
        self.addCleanup(tmp.cleanup)
        self.live = Path(tmp.name)
        now = time.time()
        self.fin = {'new': stamp(now - 3600), 'old': stamp(now - 100 * 3600)}
        rec = lambda i, f: {'id': i, 'kind': 'ask', 'state': 'done', 'started': f, 'finished': f}
        recs = [rec('r-new', self.fin['new']), rec('r-old', self.fin['old'])]
        (self.live / '面板数据.js').write_text('window.COUNCIL_DATA = ' + json.dumps({'jobs': recs, 'agents': [{'id': 'codex'}]}) + ';\n', encoding='utf-8')
        (self.live / '面板索引.js').write_text('window.COUNCIL_INDEX = ' + json.dumps({'records': recs}) + ';\n', encoding='utf-8')
        self.seen_file = self.live / '已读.json'
        self.seen_file.write_text('unchanged sentinel', encoding='utf-8')
        self.before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.live.iterdir()}
        patches = [patch.object(self.pv, 'LIVE', self.live), patch.object(council, 'SEEN_MEMORY', [None]),
                   patch.object(council, 'seen_path', return_value=str(self.seen_file)),
                   patch.object(council, 'write_atomic', side_effect=AssertionError('预览不能写盘')),
                   patch.object(council, 'wjson', side_effect=AssertionError('预览不能写盘'))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.srv = self.pv.create_server(0)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, path, body=None):
        import urllib.error
        import urllib.request
        from urllib.parse import quote
        req = urllib.request.Request(f'http://127.0.0.1:{self.port}{quote(path)}', method='POST' if body is not None else 'GET',
                                     data=None if body is None else json.dumps(body).encode('utf-8'))
        if body is not None:
            req.add_header('X-Council', '1')
        try:
            with self.opener.open(req, timeout=10) as r:
                return r.status, r.read().decode('utf-8')
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode('utf-8')

    def load(self, text):
        return json.loads(text[text.index('=') + 1:].strip().rstrip(';'))

    def test_recent_records_are_unread_older_than_72h_are_not(self):
        data = self.load(self.call('/面板数据.js')[1])
        self.assertEqual({j['id']: j.get('u') for j in data['jobs']}, {'r-new': 1, 'r-old': None})
        idx = self.load(self.call('/面板索引.js')[1])
        self.assertEqual({j['id']: j.get('u') for j in idx['records']}, {'r-new': 1, 'r-old': None})

    def test_seen_changes_memory_only(self):
        code, body = self.call('/api/seen', {'ids': ['r-new'], 'by': 'panel'})
        self.assertEqual((code, json.loads(body)), (200, {'ok': True, 'unread': 0, 'confirmed': ['r-new']}))
        self.assertNotIn('u', self.load(self.call('/面板数据.js')[1])['jobs'][0])
        self.assertEqual(self.call('/api/seen', {'ids': 'x'})[0], 400)
        self.assertIn('r-new', council.SEEN_MEMORY[0]['ids'])

    def test_ask_is_forbidden_and_nothing_is_written(self):
        code, body = self.call('/api/ask', {'target': 'codex', 'prompt': 'x'})
        self.assertEqual((code, json.loads(body)), (403, {'ok': False, 'error': 'preview'}))
        self.assertEqual(self.call('/api/keep', {})[0], 403)
        self.call('/api/seen', {'ids': ['a', 'b']})
        after = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.live.iterdir()}
        self.assertEqual(after, self.before)
