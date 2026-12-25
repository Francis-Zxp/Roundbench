"""预览服务的只读数据、内存剧情和本机 HTTP 接口。所有记录均在临时目录生成。"""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import quote, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import council


def write_json(path, value):
    path.write_text(json.dumps(value), encoding='utf-8')


def tree_bytes(root):
    return {p.relative_to(root): p.read_bytes() if p.is_file() else None for p in root.rglob('*')}


def js_data(body):
    return json.loads(body.partition('=')[2].strip().rstrip(';'))


class PreviewLiveTests(unittest.TestCase):
    def live_job(self, name, status=None, **fields):
        d = self.records / name
        d.mkdir()
        write_json(d / 'status.json', status or {'state': 'running', 'updated': self.stamp})
        data = {'v': 1, 'id': name, 't': time.time(), 'seats': {'ask': 'claude'}, 'act': {}, 'flow': []}
        data.update(fields)
        write_json(d / 'live.json', data)
        return d

    def test_bad_tasks_cannot_break_strict_json_for_healthy_jobs(self):
        now = time.time()
        act = {'e': 'claude', 'k': 'read', 'l': '字' * 40, 't': now, 'since': now, 'n': 1}
        event = {'k': 'ask', 'from': 'user', 'to': 'claude', 't': now}
        self.live_job('healthy', act={'ask': act}, flow=[dict(event, id=f'healthy:{i}') for i in range(1, 41)])
        for name, fields in [('bad-stamp', {'t': float('nan')}),
                             ('bad-flow', {'flow': [dict(event, id='bad-flow:1', t=float('-inf'))]}),
                             ('bad-count', {'act': {'ask': dict(act, n=True)}}),
                             ('bad-since', {'act': {'ask': dict(act, since=float('inf'))}}),
                             ('backward', {'act': {'ask': dict(act, since=now + 1)}}),
                             ('long-label', {'act': {'ask': dict(act, l='字' * 41)}}),
                             ('multiline', {'flow': [dict(event, id='multiline:1', l='first\nsecond')]}),
                             ('long-flow', {'flow': [dict(event, id=f'long-flow:{i}') for i in range(1, 42)]}),
                             ('bad-engine', {'seats': {'ask': 4}}), ('bad-act', {'act': {'ask': []}}),
                             ('bad-event', {'flow': [None]}), ('bad-extra', {'extra': [float('nan')]})]:
            self.live_job(name, **fields)
        self.live_job('bad-pid', {'state': 'running', 'pid': []})
        code, _, body = self.request('/api/live')
        self.assertEqual(code, 200)
        strict = json.loads(body, parse_constant=lambda token: self.fail(token))
        self.assertEqual(set(strict['jobs']), {'healthy'})

    def test_reused_pid_and_fallback_terminal_are_readonly(self):
        now = time.time()
        for name, age in (('recent', 3), ('gone', 60)):
            self.live_job(name, {'state': 'running', 'pid': 812, 'pid_birth': 'original',
                                 'updated': '2000-01-01 00:00:00'}, t=now - age)
        recovered = self.live_job('recovered', {'state': 'running', 'updated': self.stamp}, t=now - 4)
        event = {'id': 'recovered:1', 'k': 'error', 'from': 'claude', 'to': 'user', 't': now - 1}
        write_json(recovered / 'terminal.json', {'state': 'error', 'finished': now - 1, 'flow': [event]})
        before = tree_bytes(self.live)
        with patch.object(council, 'job_status_readonly', None, create=True), \
                patch.object(council, '_merged_flow', None, create=True), \
                patch.object(council, 'pid_alive', return_value=True), patch.object(council, 'pid_birth', return_value='new'):
            jobs = self.get('/api/live')['jobs']
        self.assertEqual(set(jobs), {'recent', 'recovered'})
        self.assertEqual(jobs['recovered']['flow'], [event])
        self.assertEqual(tree_bytes(self.live), before)

    def test_readonly_backend_supplies_newer_terminal_flow(self):
        now = time.time()
        events = [{'id': f'job:{i}', 'k': k, 'from': 'claude', 'to': 'codex', 't': now - 4 + i}
                  for i, k in enumerate(('ask', 'answer', 'fetched'), 1)]
        folder = self.live_job('job', flow=events[:2])
        before = tree_bytes(self.live)
        with patch.object(council, 'job_status_readonly', create=True, return_value={
                'state': 'done', 'finished': now - 60, 'fetched_at': now - 1, 'flow': events[1:]}) as readonly:
            self.assertEqual(self.get('/api/live')['jobs']['job']['flow'], events)
            readonly.assert_called_once_with(str(folder))
        self.assertEqual(tree_bytes(self.live), before)

    def test_fresh_activity_needs_a_readable_status_timestamp(self):
        now = time.time()
        act = {'ask': {'e': 'claude', 'k': 'read', 'since': now, 't': now, 'l': '', 'n': 1}}
        self.live_job('verified', act=act)
        self.live_job('unverified', {'state': 'running', 'updated': 'unknown'}, act=act)
        before = tree_bytes(self.live)
        for reader in (council.job_status_readonly, None):
            with self.subTest(reader=reader), patch.object(council, 'job_status_readonly', reader), \
                    patch.dict(self.preview._LIVE_CACHE, root=None):
                jobs = self.get('/api/live')['jobs']
                self.assertEqual(set(jobs), {'verified'})
                self.assertEqual(jobs['verified']['act'], act)
        self.assertEqual(tree_bytes(self.live), before)

    def test_pollers_share_snapshot_and_invalidate_terminal_file_signatures(self):
        now = time.time()
        folder = self.live_job('done', {'state': 'done', 'finished': now})
        ticks = [0]
        with patch.object(self.preview.time, 'monotonic', side_effect=lambda: ticks[0]), \
                patch.object(self.preview, '_checked_live_snapshot', wraps=self.preview._checked_live_snapshot) as read, \
                patch.object(os, 'scandir', wraps=os.scandir) as scan:
            with ThreadPoolExecutor(max_workers=2) as clients:
                panel = clients.submit(self.get, '/api/live')
                widget = clients.submit(self.get, '/api/live', {'X-Council': '1'})
                self.assertEqual(panel.result(), widget.result())
            self.assertEqual((scan.call_count, read.call_count), (1, 1))
            ticks[0] += 10
            self.get('/api/live')
            self.assertEqual((scan.call_count, read.call_count), (2, 1))
            event = {'id': 'done:1', 'k': 'fetched', 'from': 'claude', 'to': 'user', 't': now}
            data = json.loads((folder / 'live.json').read_bytes())
            write_json(folder / 'live.json', dict(data, flow=[event]))
            ticks[0] += 10
            self.assertEqual(self.get('/api/live')['jobs']['done']['flow'], [event])
            self.assertEqual(read.call_count, 2)
            write_json(folder / 'status.json', {'state': 'error', 'finished': now - 60})
            ticks[0] += 10
            self.assertEqual(self.get('/api/live')['jobs'], {})
            write_json(folder / 'status.json', {'state': 'running', 'updated': self.stamp})
            ticks[0] += 10
            self.assertIn('done', self.get('/api/live')['jobs'])
            other = self.live.parent / 'other'
            (other / '会商记录').mkdir(parents=True)
            with patch.object(self.preview, 'LIVE', other):
                self.assertEqual(self.get('/api/live')['jobs'], {})

    def test_legacy_jobs_probe_missing_live_files_only_when_directory_changes(self):
        old = [self.records / f'v25-{i}' for i in range(20)]
        for folder in old:
            folder.mkdir()
            write_json(folder / 'status.json', {'state': 'done', 'finished': self.stamp})
            os.utime(folder, (1_700_000_000, 1_700_000_000))
        checked = []
        locate = self.preview.contained_file

        def count_live(root, *parts):
            if parts[-1] == 'live.json':
                checked.append(parts[0])
            return locate(root, *parts)

        ticks = [0]
        with patch.object(self.preview, 'contained_file', side_effect=count_live), \
                patch.object(self.preview.time, 'monotonic', side_effect=lambda: ticks[0]):
            self.assertEqual(self.get('/api/live')['jobs'], {})
            self.assertCountEqual(checked, [folder.name for folder in old])
            checked.clear()
            for _ in range(3):
                ticks[0] += self.preview._LIVE_TTL + 1
                self.assertEqual(self.get('/api/live')['jobs'], {})
            self.assertEqual(checked, [])
            folder = old[0]
            write_json(folder / 'live.json', {'v': 1, 'id': folder.name, 't': time.time(),
                                              'seats': {}, 'act': {}, 'flow': []})
            ticks[0] += self.preview._LIVE_TTL + 1
            self.assertEqual(set(self.get('/api/live')['jobs']), {folder.name})
            self.assertEqual(checked, [folder.name])

    def test_archived_jobs_skip_file_probes_between_rechecks_and_refresh_late_receipts(self):
        now = time.time()
        old = [self.live_job(f'old-{i}', {'state': 'done', 'finished': now - 600}) for i in range(20)]
        probes = []
        original = os.stat

        def count_stat(path, *args, **kwargs):
            if not isinstance(path, int) and Path(path).name in ('live.json', 'status.json', 'terminal.json'):
                probes.append(Path(path))
            return original(path, *args, **kwargs)

        with patch.object(self.preview, 'time', wraps=time) as clock, patch.object(os, 'stat', count_stat):
            clock.monotonic.return_value = 0
            self.assertEqual(self.preview.real_live_snapshot()['jobs'], {})
            self.assertTrue({folder / 'live.json' for folder in old}.issubset(probes))
            probes.clear()
            for tick in (2, 4, 6):
                clock.monotonic.return_value = tick
                self.assertEqual(self.preview.real_live_snapshot()['jobs'], {})
            self.assertEqual(probes, [])
            folder = old[0]
            receipt = {'id': folder.name + ':1', 'k': 'fetched', 'from': 'claude', 'to': 'user', 't': now}
            write_json(folder / 'status.json', {'state': 'done', 'finished': now - 600,
                                                'fetched_at': now, 'flow': [receipt]})
            write_json(self.records / '.live-recent.json', {folder.name: now})
            clock.monotonic.return_value = 8
            self.assertEqual(self.preview.real_live_snapshot()['jobs'][folder.name]['flow'], [receipt])
            self.assertEqual({p.parent for p in probes}, {folder})

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.live = Path(tmp.name) / 'LIVE'
        self.live.mkdir()
        self.records = self.live / '会商记录'
        self.records.mkdir()
        self.stamp = time.strftime('%Y-%m-%d %H:%M:%S')
        self.write_panel([{'id': 'sample', 'state': 'done', 'finished': self.stamp, 'u': 1}])
        env = patch.dict(os.environ, {'COUNCIL_LIVE_HOME': str(self.live), 'COUNCIL_PREVIEW_PORT': '18878',
                                      'USERPROFILE': tmp.name, 'HOME': tmp.name})
        env.start()
        self.addCleanup(env.stop)
        state = patch.multiple(council, SEEN_MEMORY=[None], PANEL_STATE=str(self.live / '面板状态.json'),
                               REC_DIR=str(self.records))
        state.start()
        self.addCleanup(state.stop)
        spec = importlib.util.spec_from_file_location('preview_under_test', ROOT / '设计预览.py')
        self.preview = importlib.util.module_from_spec(spec)
        with patch.object(council, 'HOME', str(ROOT)):
            spec.loader.exec_module(self.preview)
        self.server = self.preview.create_server(0)
        self.port = self.server.server_port
        self.origin = f'http://127.0.0.1:{self.port}'
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_random_port_is_never_one_that_browsers_refuse(self):
        self.assertIn(3659, self.preview.BLOCKED_PORTS)
        seen = []

        class FirstTwo:
            def __contains__(self, port):
                seen.append(port)
                return len(seen) < 3
        with patch.object(self.preview, 'BLOCKED_PORTS', FirstTwo()):
            server = self.preview.create_server(0)
        self.addCleanup(server.server_close)
        self.assertEqual(len(seen), 3)
        self.assertEqual(server.server_port, seen[-1])
        for port in set(seen[:-1]) - {seen[-1]}:   # 换掉的端口已经放开
            self.preview.PreviewServer(('127.0.0.1', port), self.preview.Preview).server_close()

    def test_diff_preview_is_fixed_local_data(self):
        url = '/api/diff?ref=fixture-record'
        with patch.object(council, 'record_diff', side_effect=AssertionError('preview must use its fixture')):
            sample = self.get(url)
            self.assertEqual((sample['root'], sample['truncated']), ('Roundbench/demo', False))
            lines = sample['files'][0]['hunks'][0]['lines']
            self.assertEqual([(line['t'], line['old'], line['new']) for line in lines], [('-', 1, None), ('+', None, 1)])
            self.assertEqual(self.request('/api/diff')[0], 400)
            self.assertEqual(self.request(url, {'X-Forwarded-Host': 'remote.example.test'})[0], 403)

    def write_panel(self, jobs):
        for name, var, key in [('面板数据', 'COUNCIL_DATA', 'jobs'), ('面板索引', 'COUNCIL_INDEX', 'records')]:
            (self.live / (name + '.js')).write_text(f'window.{var} = ' + json.dumps({key: jobs}) + ';', encoding='utf-8')

    def request(self, path, headers=None, body=None):
        conn = HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            conn.request('GET' if body is None else 'POST', quote(path, safe='/?&='), headers=headers or {},
                         body=None if body is None else json.dumps(body).encode('utf-8'))
            resp = conn.getresponse()
            return resp.status, resp.headers, resp.read().decode('utf-8')
        finally:
            conn.close()

    def get(self, path, headers=None):
        status, _, body = self.request(path, headers)
        self.assertEqual(status, 200, (path, body))
        return json.loads(body) if path.startswith('/api/') else js_data(body)

    def test_live_only_includes_active_and_recently_finished_valid_files(self):
        self.assertEqual(self.get('/api/live')['jobs'], {})
        now = time.time()
        expected = {}
        for job, state in [('queued', 'queued'), ('running', 'running'), ('done', 'done'), ('error', 'error'),
                           ('interrupted', 'interrupted'), ('stopped', 'stopped'), ('old', 'done'), ('bad-live', 'running'),
                           ('bad-status', 'running'), ('v2.5', 'running')]:
            d = self.records / job
            d.mkdir()
            age = 45 if job in ('old', 'running') else 4
            stamp = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now - age))
            status = {'id': job, 'state': state, 'updated': stamp}
            if state not in ('queued', 'running'):
                status['finished'] = stamp
            write_json(d / 'status.json', status)
            # 旧任务刚被签收，只能用结束时间判断；运行中的任务可以超过 20 秒没有新活动。
            live = {'v': 1, 'id': job, 't': now if job == 'old' else now - age,
                    'seats': {'ask': 'claude'}, 'act': {}, 'flow': []}
            if job != 'v2.5':
                write_json(d / 'live.json', live)
            if job.startswith('bad-'):
                (d / (job[4:] + '.json')).write_text('{', encoding='utf-8')
            elif job not in ('v2.5', 'old'):
                expected[job] = live
        before = tree_bytes(self.live)
        status, headers, body = self.request('/api/live')
        self.assertEqual((status, headers.get('Cache-Control')), (200, 'no-store'))
        snap = json.loads(body)
        self.assertEqual(snap['jobs'], expected)
        self.assertLessEqual(now, snap['t'])
        self.assertEqual(tree_bytes(self.live), before)

    def test_preview_keeps_explicit_navigation_and_drops_source_panel_nav(self):
        source = {'jobs': [{'id': 'A'}, {'id': 'B'}], 'nav': {'at': time.time(), 'hash': '#record=B&src=click'}}
        path = self.live / '面板数据.js'
        path.write_text('window.COUNCIL_DATA = ' + json.dumps(source) + ';', encoding='utf-8')
        before = tree_bytes(self.live)
        # 浏览器保留 URL 中的 #record=A；这个片段不会随 HTTP 请求发给服务。
        referer = {'Referer': self.origin + '/' + quote('面板.html')}
        for headers in (referer, {'X-Council': '1'}):
            data = self.get('/面板数据.js', headers)
            self.assertNotIn('nav', data)
            self.assertEqual([r['id'] for r in data['jobs']], ['A', 'B'])
        self.assertEqual(tree_bytes(self.live), before)

    def test_readonly_handoff_capability_is_present_on_first_page_and_api(self):
        for page in ('/面板.html', '/demo-ask-1.html'):
            status, _, html = self.request(page)
            self.assertEqual(status, 200)
            self.assertIn('data-council-preview="readonly"', html.partition('</head>')[0])
        self.assertIs(self.get('/api/handoff')['can_deliver'], False)
        self.assertEqual(self.request('/api/handoff', {'X-Council': '1'}, {'target': 'claude'})[0], 403)

    def test_active_summaries_recheck_runner_and_terminal_before_widget_reads_them(self):
        self.live_job('lost', {'state': 'running', 'pid': 123, 'updated': self.stamp})
        folder = self.live_job('finished', {'state': 'running', 'updated': self.stamp})
        write_json(folder / 'terminal.json', {'state': 'error', 'finished': self.stamp, 'progress': '1/2',
                                             'moderator_used': {'engine': 'codex', 'label': 'Codex'}})
        self.write_panel([{'id': name, 'state': 'running', 'engines': ['claude'], 'kind': 'debate',
                           'moderator_engine': 'claude'} for name in ('lost', 'finished')])
        before = tree_bytes(self.live)
        with patch.object(council, 'pid_alive', return_value=False):
            panel = self.get('/面板数据.js', {'X-Council': '1'})
            self.assertEqual(self.get('/面板索引.js')['records'], panel['jobs'])
            status, _, body = self.request('/api/seen', {'X-Council': '1'}, {'ids': ['finished'], 'by': 'widget'})
            self.assertEqual((status, json.loads(body)), (200, {'ok': True, 'unread': 1, 'confirmed': ['finished']}))
            self.assertEqual([r['id'] for r in self.get('/面板索引.js')['records'] if r.get('u')], ['lost'])
        lost, finished = panel['jobs']
        self.assertTrue(lost['stale'])
        self.assertEqual((lost['stale_reason'], lost['updated']), ('exited', self.stamp))
        self.assertEqual((finished['state'], finished['finished'], finished['moderator_engine'],
                          finished['moderator']), ('error', self.stamp, 'codex', 'Codex'))
        if sys.platform == 'win32':
            import 任务栏小窗 as widget
            with patch.object(widget, 'PREVIEW', True), patch.object(widget, 'record_json', side_effect=AssertionError):
                _, active, outcomes = widget.stage(panel)
            self.assertEqual(active, [])
            self.assertEqual(outcomes['lost']['state'], 'interrupted')
            self.assertEqual(outcomes['finished']['state'], 'error')
        self.assertEqual(tree_bytes(self.live), before)

    def test_origins_hosts_and_response_policy(self):
        local = {'Origin': self.origin, 'Sec-Fetch-Site': 'same-origin'}
        for path in ('/api/live', '/面板数据.js', '/面板索引.js'):
            for allowed in (local, {'Sec-Fetch-Site': 'none'}, {'X-Council': '1'}):
                status, headers, _ = self.request(path, allowed)
                self.assertEqual((status, headers.get('Cross-Origin-Resource-Policy')), (200, 'same-origin'))
            for denied in ({'Sec-Fetch-Site': 'cross-site'}, {'Sec-Fetch-Site': 'same-site'},
                           {'Origin': 'https://other.invalid'}, {'Origin': 'null'}):
                self.assertEqual(self.request(path, denied)[0], 403, (path, denied))
        for path in ('/panel', '/api/live', '/面板.html'):
            for host in ('other.invalid:' + str(self.port), 'localhost:1'):
                self.assertEqual(self.request(path, {'Host': host})[0], 403)
        for path, status in (('/panel', 302), ('/missing', 404)):
            response, headers, _ = self.request(path)
            self.assertEqual((response, headers.get('Cross-Origin-Resource-Policy')), (status, 'same-origin'))

    def test_exited_runner_only_keeps_its_final_flow_for_twenty_seconds(self):
        now = time.time()
        for name, age in [('just-exited', 5), ('long-gone', 45)]:
            folder = self.records / name
            folder.mkdir()
            write_json(folder / 'status.json', {'state': 'running', 'pid': 123, 'updated': '2001-01-01 00:00:00'})
            write_json(folder / 'live.json', {'v': 1, 'id': name, 't': now - age, 'seats': {'ask': 'claude'},
                                              'act': {'ask': {'e': 'claude', 'k': 'read', 'since': now - age,
                                                              't': now - age, 'l': '', 'n': 1}}, 'flow': []})
        with patch.object(council, 'pid_alive', return_value=False):
            jobs = self.get('/api/live')['jobs']
        self.assertEqual(set(jobs), {'just-exited'})
        self.assertEqual(jobs['just-exited']['act'], {})

    def test_widget_and_browser_seen_use_index_and_memory_only(self):
        before = tree_bytes(self.live)
        widget = {'X-Council': '1'}
        status, headers, body = self.request('/面板数据.js', widget)
        self.assertEqual((status, js_data(body)['jobs'][0]['u']), (200, 1))
        self.assertIsNone(headers.get('X-Council-Data-Age'))
        payload = {'ids': ['sample', 'unknown'], 'by': 'widget'}
        for denied in ({}, {'Origin': self.origin, 'Sec-Fetch-Site': 'same-origin'},
                       dict(widget, Origin='https://other.invalid'), dict(widget, **{'Sec-Fetch-Site': 'cross-site'})):
            self.assertEqual(self.request('/api/seen', denied, payload)[0], 403)
        self.assertEqual(council.SEEN_MEMORY[0]['ids'], {})
        for hdrs in (widget, dict(widget, Origin=self.origin, **{'Sec-Fetch-Site': 'same-origin'})):
            status, _, body = self.request('/api/seen', hdrs, payload)
            self.assertEqual((status, json.loads(body)), (200, {'ok': True, 'unread': 0, 'confirmed': ['sample']}))
        self.assertEqual(set(council.SEEN_MEMORY[0]['ids']), {'sample'})
        self.assertFalse(self.get('/面板数据.js', widget)['jobs'][0].get('u'))
        self.assertFalse(self.get('/面板索引.js')['records'][0].get('u'))
        self.assertEqual(tree_bytes(self.live), before)

    def test_seen_rechecks_version_even_when_published_terminal_snapshot_is_old(self):
        self.write_panel([{'id': 'sample', 'state': 'done', 'finished': self.stamp, 'result_version': 'first'}])
        d = self.records / 'sample'
        d.mkdir(exist_ok=True)
        write_json(d / 'status.json', {'state': 'done', 'finished': self.stamp, 'result_version': 'second'})
        before = tree_bytes(self.live)
        for version, confirmed in [('first', []), ('second', ['sample'])]:
            status, _, body = self.request('/api/seen', {'X-Council': '1'},
                                           {'ids': ['sample'], 'versions': {'sample': version}})
            self.assertEqual((status, json.loads(body)['confirmed']), (200, confirmed))
        self.assertEqual(tree_bytes(self.live), before)

    def test_old_or_missing_view_is_served_with_current_version_without_writing(self):
        folder = self.records / 'legacy'
        folder.mkdir()
        write_json(folder / 'job.json', {'kind': 'ask', 'id': 'legacy', 'prompt': 'q'})
        write_json(folder / 'status.json', {'state': 'done', 'result_version': 'current'})
        (folder / 'answer.md').write_text('saved answer', encoding='utf-8')
        for existing in (False, True):
            if existing:
                (folder / 'view.js').write_text('window.old = {};', encoding='utf-8')
            before = tree_bytes(self.live)
            code, _, body = self.request('/会商记录/legacy/view.js')
            self.assertEqual(code, 200)
            view = json.loads(body.split('] = ', 1)[1].strip().rstrip(';'))
            self.assertEqual((view['result_version'], view['answer']), ('current', 'saved answer'))
            self.assertEqual(tree_bytes(self.live), before)

    def test_ask_preview_reads_only_selected_fixture_and_returns_basenames(self):
        d = self.records / 'original'
        d.mkdir()
        material = self.live / 'attachment.md'
        material.touch()
        write_json(d / 'job.json', {'kind': 'ask', 'target': {'engine': 'claude', 'web': True}, 'thread': 'legacy',
                                    'files': [str(material), str(self.live / 'missing.txt')]})
        before = tree_bytes(self.live)
        result = self.get('/api/ask-preview?ref=original', {'X-Council': '1'})
        self.assertEqual((result['files'], result['missing'], result['thread']), (['attachment.md'], ['missing.txt'], 'legacy'))
        self.assertNotIn(str(self.live), str(result))
        self.assertEqual(tree_bytes(self.live), before)

    def test_existing_preview_records_remain_seen_across_requests(self):
        ids = [f'job-{n}' for n in range(council.SEEN_MAX + 2)]
        self.write_panel([{'id': job, 'state': 'done', 'finished': self.stamp} for job in ids])
        for start in range(0, len(ids), 500):
            self.assertEqual(self.request('/api/seen', {'X-Council': '1'}, {'ids': ids[start:start + 500]})[0], 200)
        kept = council.SEEN_MEMORY[0]['ids']
        self.assertEqual(set(ids), set(kept))

    def test_windows_names_rejected_before_resolving_or_probing(self):
        with patch.object(Path, 'resolve', side_effect=AssertionError('invalid name resolved')), \
                patch.object(Path, 'stat', side_effect=AssertionError('invalid name probed')):
            for component in (r'sub\part', r'\root', 'D:relative', 'name:stream'):
                for path in ('/会商记录/' + component + '/view.js', '/话题/' + component + '.view.js'):
                    self.assertIsNone(self.preview.data_file(path), path)

    def test_external_directory_link_is_excluded_from_data_and_live(self):
        outside = self.live.parent / 'outside'
        outside.mkdir()
        link = self.records / 'linked'
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(outside), str(link))
        else:
            link.symlink_to(outside, target_is_directory=True)
        self.assertIsNone(self.preview.data_file('/会商记录/linked/view.js'))
        write_json(outside / 'status.json', {'id': 'linked', 'state': 'running'})
        write_json(outside / 'live.json', {'v': 1, 'id': 'linked', 't': time.time(), 'seats': {}, 'act': {}, 'flow': []})
        self.assertEqual(self.get('/api/live')['jobs'], {})

    def test_settings_refreshes_expired_models_without_changing_any_file(self):
        write_json(self.live / 'config.json', {'panel': {'lang': 'ko'}})
        write_json(Path(council.PANEL_STATE), {'ag_models_ts': 1, 'ag_models': [{'id': 'old'}], 'other': 27})
        reply = {'clientModelConfigs': [{'label': 'Gemini Preview Test (High)'}]}
        before = tree_bytes(self.live)
        with patch.object(council, 'ag_rpc', return_value=reply) as rpc:
            opts = self.get('/api/options')
        rpc.assert_called_once()
        self.assertIn('gemini-preview-test', [m['id'] for m in opts['options']['antigravity']])
        self.assertEqual(opts['current']['panel']['lang'], 'ko')
        self.assertEqual(tree_bytes(self.live), before)

    def test_settings_passes_the_read_only_flag_to_new_backend(self):
        write_json(self.live / 'config.json', {'panel': {'lang': 'en'}})
        with patch.object(council, 'model_options', return_value={'options': {}}) as options:
            self.assertEqual(self.get('/api/options'), {'options': {}})
        options.assert_called_once()
        self.assertEqual(options.call_args.args[0]['panel']['lang'], 'en')
        self.assertEqual(options.call_args.kwargs, {'persist': False})

    def test_settings_legacy_signature_caches_rpc_result_in_memory(self):
        def legacy_options(cfg):
            self.fail('calling the legacy implementation can persist its model cache')

        reply = {'clientModelConfigs': [{'label': 'Gemini Legacy Test (Medium)'}]}
        before = tree_bytes(self.live)
        with patch.object(council, 'model_options', legacy_options), patch.object(council, 'ag_rpc', return_value=reply) as rpc:
            for _ in range(2):
                opts = self.get('/api/options')['options']
                self.assertIn('gemini-legacy-test', [m['id'] for m in opts['antigravity']])
            rpc.assert_called_once()
        self.assertEqual(tree_bytes(self.live), before)

    def test_settings_uses_the_read_only_tool_probe(self):
        data = {'tools': [{'id': 'codex', 'installed': True, 'can_ask': True}]}
        write_json(self.live / 'config.json', {'antigravity': {'exe': 'from-live.exe'}})
        with patch.object(council, 'local_tools', return_value=data) as probe:
            self.assertEqual(self.get('/api/tools'), data)
            probe.assert_called_once_with(council.load_cfg(str(self.live / 'config.json')))
        with patch.object(council, 'local_tools', None):
            self.assertEqual(self.get('/api/tools'), {'tools': []})

    def freeze_demo_clock(self):
        clock = patch.object(self.preview, 'time', wraps=time)
        clock.start().time.return_value = 1_700_000_000
        self.addCleanup(clock.stop)
        return self.preview.time.time()

    def demo(self, scene, seconds):
        query = f'?scene={scene}&start={self.freeze_demo_clock() - seconds:.3f}'
        browser = {'Referer': self.origin + '/' + quote('面板.html') + query, 'Sec-Fetch-Site': 'same-origin'}
        snap = self.get('/api/live' + query)
        job_id, live = next(iter(snap['jobs'].items()))
        self.assertEqual((live['v'], live['id']), (1, job_id))
        self.assertLessEqual(live['t'], snap['t'])
        panel_job = self.get('/面板数据.js', browser)['jobs'][0]
        self.assertEqual(panel_job['id'], job_id)
        self.assertEqual(panel_job['flow'], live['flow'][-12:])
        self.assertEqual(self.get('/面板索引.js', browser)['records'][0]['id'], job_id)
        for seat, act in live['act'].items():
            self.assertEqual(act['e'], live['seats'][seat])
            self.assertIn(act['k'], ('search', 'read', 'think', 'write', 'tool', 'edit', 'shell'))
            self.assertLessEqual(act['since'], act['t'])
            self.assertLessEqual(act['t'], snap['t'])
            self.assertIsInstance(act['n'], int)
            self.assertGreaterEqual(act['n'], 0)
            self.assertLessEqual(len(act['l']), 40)
        events = live['flow']
        self.assertLessEqual(len(events), 40)
        self.assertEqual([e['t'] for e in events], sorted(e['t'] for e in events))
        for i, e in enumerate(events, start=1):
            self.assertEqual(e['id'], f'{job_id}:{i}')
            self.assertTrue(e['from'] and e['to'])
            self.assertLessEqual(len(e.get('l', '')), 40)
        return live, panel_job

    def test_demo_navigation_keeps_each_tabs_clock_in_its_referrer(self):
        self.freeze_demo_clock()
        tabs = []
        for scene in ('ask', 'debate', 'error'):
            status, headers, _ = self.request('/panel?scene=' + scene)
            self.assertEqual(status, 302)
            page = urlsplit(headers['Location'])
            self.assertEqual(page.fragment, 'studio=1')
            self.assertFalse(page.query)
            status, headers, html = self.request(page.path, {'Sec-Fetch-Mode': 'navigate', 'Sec-Fetch-Dest': 'document',
                                                           'Sec-Fetch-Site': 'cross-site'})
            self.assertEqual((status, headers.get('Referrer-Policy')), (200, 'same-origin'))
            self.assertIn('Content-Security-Policy', headers)
            self.assertIn('</html>', html)
            tabs.append((scene, {'Referer': self.origin + page.path, 'Sec-Fetch-Site': 'same-origin'}))
        for scene, headers in tabs:
            job = self.get('/面板数据.js', headers)['jobs'][0]
            snap = self.get('/api/live', headers)
            self.assertEqual(set(snap['jobs']), {job['id']})
            self.assertEqual(job['flow'], snap['jobs'][job['id']]['flow'][:len(job['flow'])])
            self.assertEqual(job['kind'], 'debate' if scene == 'debate' else 'ask')
            if scene != 'debate':
                self.assertEqual(snap['jobs'][job['id']]['seats']['ask'], 'claude' if scene == 'ask' else 'antigravity')
        self.assertEqual(self.get('/api/live')['jobs'], {})

    def test_demo_ask_tracks_activity_delivery_and_receipt(self):
        before = tree_bytes(self.live)
        for seconds, kind in [(5, 'search'), (23, 'read'), (37, 'think'), (45, 'write')]:
            live, job = self.demo('ask', seconds)
            self.assertEqual((job['state'], live['seats'], live['act']['ask']['k']),
                             ('running', {'ask': 'claude'}, kind))
        live, job = self.demo('ask', 58)
        self.assertEqual((job['state'], live['act']), ('done', {}))
        self.assertEqual([(e['k'], e['from'], e['to']) for e in live['flow']],
                         [('ask', 'codex', 'claude'), ('answer', 'claude', 'codex'), ('fetched', 'claude', 'codex')])
        self.assertEqual(tree_bytes(self.live), before)

    def test_demo_stats_and_record_view_follow_the_same_finished_job(self):
        query = f'?scene=ask&start={self.freeze_demo_clock() - 58:.3f}'
        job = self.get('/面板数据.js' + query)['jobs'][0]
        stats = self.get('/面板统计.js' + query)
        self.assertEqual(stats['counts']['total'], 1)
        self.assertEqual([(r['i'], r['s']) for r in stats['records']], [(job['id'], 'done')])
        path = f"/会商记录/{job['id']}/view.js"
        status, _, body = self.request(path + query)
        self.assertEqual(status, 200)
        detail = json.loads(body.split('] = ', 1)[1].strip().rstrip(';'))
        self.assertEqual((detail['id'], detail['flow']), (job['id'], job['flow']))
        self.assertTrue(detail['answer'])
        self.assertEqual(self.request('/会商记录/sample/view.js' + query)[0], 404)

    def test_demo_debate_tracks_each_seat_and_moderator_summary(self):
        live, job = self.demo('debate', 5)
        self.assertEqual((job['kind'], job['state']), ('debate', 'running'))
        self.assertEqual({a['k'] for a in live['act'].values()}, {'search', 'read'})
        mod = live['seats']['mod']
        self.assertEqual({(e['from'], e['to']) for e in live['flow'] if e['k'] == 'assign'},
                         {(mod, live['seats']['a']), (mod, live['seats']['b'])})
        live, job = self.demo('debate', 58)
        events = live['flow']
        kinds = [e['k'] for e in events]
        for kind in ('challenge', 'agree'):
            at = kinds.index(kind)
            self.assertEqual((events[at - 1]['k'], events[at - 1]['from']), ('statement', events[at]['from']))
        self.assertEqual((events[-1]['k'], events[-1]['from'], events[-1]['to']), ('summary', mod, 'user'))
        self.assertEqual((live['act'], job['state']), ({}, 'done'))

    def test_demo_error_returns_to_requester_and_clears_activity(self):
        live, job = self.demo('error', 10)
        self.assertEqual((live['act'], job['state']), ({}, 'error'))
        event = live['flow'][-1]
        self.assertEqual((event['k'], event['from'], event['to']), ('error', 'antigravity', 'codex'))
        self.assertTrue(event['l'])

    def test_live_config_controls_custom_tool_location_on_both_backends(self):
        exe = self.live / 'custom/language_server.exe'
        exe.parent.mkdir()
        exe.touch()
        write_json(self.live / 'config.json', {'antigravity': {'exe': str(exe)}})

        def legacy():
            return {'tools': [{'id': 'antigravity', 'installed': False, 'supported': True,
                               'can_ask': False, 'source': 'not_found'}]}

        for probe in (council.local_tools, legacy):
            with self.subTest(probe=probe.__name__), patch.object(council, 'local_tools', probe):
                items = self.get('/api/tools')['tools']
                ag = next(item for item in items if item['id'] == 'antigravity')
                self.assertEqual((ag['installed'], ag['can_ask'], ag['source']), (True, True, 'installation'))

    def test_public_demos_allow_both_navigation_hops_and_reject_embedding(self):
        nav = {'Sec-Fetch-Site': 'cross-site', 'Sec-Fetch-Mode': 'navigate', 'Sec-Fetch-Dest': 'document'}
        embed = dict(nav, **{'Sec-Fetch-Dest': 'iframe'})
        # 设计稿只在作者本机的 workspace 里：用自带的样本页，干净检出也能完整验证。
        here = (self.live.parent / 'demo-here').resolve()
        for target in (*self.preview.SHORT.values(), '/workspace/概念稿/头像.html'):
            page = here / target.lstrip('/')
            page.parent.mkdir(parents=True, exist_ok=True)
            page.write_text('<!doctype html><title>demo</title>', encoding='utf-8')
        swap = patch.object(self.preview, 'HERE', here)
        swap.start()
        self.addCleanup(swap.stop)
        for short, target in self.preview.SHORT.items():
            with self.subTest(short=short):
                status, headers, _ = self.request(short + '/?style=1', nav)
                self.assertEqual(status, 302)
                redirect = urlsplit(headers['Location'])
                self.assertEqual((unquote(redirect.path), redirect.query), (target, 'style=1'))
                status, headers, _ = self.request(target + '?' + redirect.query, nav)
                self.assertEqual((status, headers.get_content_type()), (200, 'text/html'))
                for path in (short, target):
                    self.assertEqual(self.request(path, embed)[0], 403)
        self.assertEqual(self.request('/workspace/概念稿/头像.html', nav)[0], 200)
        for path in ('/api/preview', '/api/live', '/面板数据.js', '/面板素材/语言.js', '/unlisted.html'):
            self.assertEqual(self.request(path, nav)[0], 403, path)

    def test_stats_skip_external_record_and_keep_live_index_topic_openable(self):
        from test_stats import make_ask
        outside = self.live.parent / 'external-records'
        outside.mkdir()
        make_ask(outside, 'external', self.stamp, thread='outside-only', title='outside-project')
        linked = self.records / 'external'
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(outside / 'external'), str(linked))
        else:
            linked.symlink_to(outside / 'external', target_is_directory=True)
        make_ask(self.records, 'here', self.stamp, thread='旧话题')
        topics = self.live / '话题'
        topics.mkdir()
        (topics / '旧话题.view.js').write_text('window.fixture = {"key":"旧话题"};', encoding='utf-8')
        (self.live / '面板索引.js').write_text('window.COUNCIL_INDEX = ' +
            json.dumps({'topics': [{'key': '旧话题', 'name': '旧话题'}]}) + ';', encoding='utf-8')
        before = tree_bytes(self.live)
        for modern in (True, False):
            topic_keys = getattr(council, '_stats_topic_keys', None) if modern else None
            with self.subTest(modern=modern), patch.object(council, '_stats_topic_keys', topic_keys, create=True), \
                    patch.object(self.preview, 'STATS_CACHE', self.live / 'disabled-cache'), \
                    patch.dict(self.preview._STATS, body=None):
                stats = self.get('/面板统计.js')
                self.assertEqual([r['i'] for r in stats['records']], ['here'])
                self.assertNotIn('outside', json.dumps(stats))
                key = stats['topics'][stats['records'][0]['tp']]['key']
                self.assertEqual(self.get('/话题/' + key + '.view.js'), {'key': '旧话题'})
                self.assertEqual(tree_bytes(self.live), before)

    def test_default_stats_never_requests_a_file_cache_or_writes_to_live(self):
        from test_stats import make_ask
        make_ask(self.records, 'here', self.stamp)
        before = tree_bytes(self.live)
        with patch.object(council, 'build_stats', wraps=council.build_stats) as build:
            self.assertEqual(self.get('/面板统计.js')['counts']['total'], 1)
            self.assertEqual(self.get('/面板统计.js')['counts']['total'], 1)
            build.assert_called_once()
            self.assertIs(build.call_args.kwargs['cache'], False)
            self.assertIs(build.call_args.kwargs['out'], False)
        self.assertEqual(tree_bytes(self.live), before)

    def test_live_activity_age_limits_agree_with_legacy_and_current_backends(self):
        live = self.records / 'activity.json'
        ages = (-6, -5, 0, 60, 61)
        acts = {str(age): dict(e='claude', k='read', t=100-age, since=100-age, n=0) for age in ages}
        write_json(live, dict(v=1, id='job', t=100, seats=dict.fromkeys(acts, 'claude'), act=acts, flow=[]))
        for check in (council.checked_live_snapshot, None):
            with patch.object(council, 'checked_live_snapshot', check), patch.object(time, 'time', return_value=100):
                snapshot = self.preview._checked_live_snapshot(live, 'job', {}, False)
                self.assertEqual(set(snapshot['act']), {'-5', '0', '60'})

    def test_preview_after_ttl_only_reparses_changed_records_in_memory(self):
        from test_stats import make_ask
        for rid in ('one', 'two'):
            make_ask(self.records, rid, self.stamp)
        snapshot = tree_bytes(self.live)
        with patch.object(council, 'stats_record', wraps=council.stats_record) as parse:
            self.assertEqual(self.get('/面板统计.js')['counts']['total'], 2)
            self.assertEqual(parse.call_count, 2)
            self.preview._STATS['t'] -= 31
            self.get('/面板统计.js')
            self.assertEqual(parse.call_count, 2)
            self.assertEqual(tree_bytes(self.live), snapshot)
            (self.records / 'one' / 'answer.md').write_text('different', encoding='utf-8')
            self.preview._STATS['t'] -= 31
            self.get('/面板统计.js')
            self.assertEqual(parse.call_count, 3)

    def test_stats_builder_writes_only_in_a_fresh_private_cache_directory(self):
        from test_stats import make_ask
        make_ask(self.records, 'here', self.stamp)
        cache = self.live.parent / 'preview-cache' / 'stats.json'
        before = tree_bytes(self.live)
        build = council.build_stats
        stages = []

        def checked_build(**kwargs):
            stage = Path(kwargs['cache'])
            self.assertEqual(stage.parent.parent, cache.parent)
            self.assertNotEqual(stage.parent, cache.parent)
            self.assertNotIn(stage.parent, stages)
            self.assertEqual(list(stage.parent.iterdir()), [stage] if cache.exists() else [])
            stages.append(stage.parent)
            return build(**kwargs)

        with patch.object(self.preview, 'STATS_CACHE', cache), patch.object(council, 'build_stats', checked_build):
            for _ in range(2):
                with patch.dict(self.preview._STATS, body=None):
                    self.assertEqual(self.get('/面板统计.js')['counts']['total'], 1)
                self.assertEqual(list(cache.parent.iterdir()), [cache])
            self.assertEqual(json.loads(cache.read_bytes())['recs']['here']['row']['i'], 'here')
        self.assertEqual(tree_bytes(self.live), before)


if __name__ == '__main__':
    unittest.main()
