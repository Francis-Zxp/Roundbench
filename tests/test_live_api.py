import json
from pathlib import Path
import time
import unittest
import urllib.error
from urllib.request import Request
from unittest.mock import patch

import council as C
import test_panel_ask
from test_seen import CouncilEnv, stamp


def make_live(directory, sender='user'):
    data = {'v': 1, 't': time.time(), 'id': directory.name, 'seats': {'ask': 'claude'},
            'act': {'ask': {'e': 'claude', 'k': 'think', 'l': '', 'since': time.time(), 't': time.time(), 'n': 0}},
            'flow': []}
    C.append_flow(data, 'ask', sender, 'claude')
    C.wjson(directory / 'live.json', data)
    return data


class SnapshotTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()

    def test_time_window_bad_files_and_interrupted(self):
        for name, age, state in [('active', 1200, 'running'), ('recent', 12, 'done'), ('old', 21, 'error'),
                                 ('queued', 10, 'queued'), ('bad', 0, 'done'), ('broken', 0, 'done')]:
            self.record(name, stamp(time.time() - age), state=state)
            make_live(self.records / name)
        (self.records / 'bad' / 'live.json').write_text('{', encoding='utf-8')
        C.wjson(self.records / 'broken' / 'live.json', {'id': 'broken'})
        with patch.object(C, 'refresh'):
            C.set_status(str(self.records / 'recent'), state='interrupted')
        result = C.live_snapshot()
        self.assertEqual(set(result['jobs']), {'active', 'recent', 'queued'})
        self.assertEqual(result['jobs']['recent']['act'], {})
        self.assertIn('ask', result['jobs']['active']['act'])

    def test_summary_window_and_twelve_event_limit_even_with_warm_cache(self):
        current = time.time()
        for name, age, state in [('active', 1200, 'running'), ('new', 500, 'done'), ('old', 700, 'done')]:
            self.record(name, stamp(current - age), state=state)
            directory = self.records / name
            data = make_live(directory)
            for _ in range(15):
                C.append_flow(data, 'assign', 'user', 'codex')
            C.wjson(directory / 'live.json', data)
            path = directory / 'status.json'
            C.wjson(path, dict(C.rjson(path), flow=data['flow'][:1] if state == 'running' else data['flow']))
        def panel():
            C.write_panel()
            txt = Path(C.PANEL_DATA).read_text(encoding='utf-8')
            return {j['id']: j for j in json.loads(txt.split('=', 1)[1].strip().rstrip(';'))['jobs']}
        rows = panel()
        self.assertEqual(len(rows['active']['flow']), 12)
        self.assertEqual(rows['new']['flow'][0]['id'], 'new:5')
        self.assertNotIn('flow', rows['old'])
        with patch.object(C.time, 'time', return_value=current + 110):
            self.assertNotIn('flow', panel()['new'])

    def test_poll_checks_only_active_or_recent_records_and_compares_pid_birth(self):
        old = stamp(time.time() - 700)
        for name in ('old', 'reused', 'active'):
            self.record(name, old, state='done' if name == 'old' else 'running')
            make_live(self.records / name)
        path = self.records / 'reused' / 'status.json'
        C.wjson(path, dict(C.rjson(path), pid=123, pid_birth='previous', updated=old))
        with patch.object(C, 'pid_alive', return_value=True), patch.object(C, 'pid_birth', return_value='other'):
            self.assertEqual(set(C.live_snapshot()['jobs']), {'active'})
            with patch.object(C, 'job_status_readonly', wraps=C.job_status_readonly) as status:
                self.assertEqual(set(C.live_snapshot()['jobs']), {'active'})
                self.assertEqual([Path(c.args[0]).name for c in status.call_args_list], ['active'])
        self.assertEqual(C.rjson(path)['state'], 'running')

    def test_cli_show_publishes_late_receipts_with_their_own_window(self):
        for age in (30, 660):
            name = 'cli-' + str(age)
            d = self.records / self.record(name, stamp(time.time() - age))
            make_live(d)
            (d / 'answer.md').write_text('完整答复', encoding='utf-8')
            self.assertNotIn(name, C.live_snapshot()['jobs'])
            with patch('builtins.print', side_effect=BrokenPipeError):
                with self.assertRaises(BrokenPipeError):
                    C.main(['show', name])
            self.assertNotIn(name, C.read_seen()['ids'])
            with patch('builtins.print') as output:
                self.assertEqual(C.main(['show', name]), 0)
                self.assertTrue(output.call_args.kwargs['flush'])
                self.assertIn('完整答复', output.call_args.args[0])
            self.assertEqual(C.read_seen()['ids'][name]['by'], 'cli')
            live = C.live_snapshot()['jobs'][name]
            self.assertEqual(live['flow'][-1]['k'], 'fetched')
            text = Path(C.PANEL_DATA).read_text(encoding='utf-8')
            rows = json.loads(text.split('=', 1)[1].strip().rstrip(';'))['jobs']
            self.assertEqual(next(j for j in rows if j['id'] == name)['flow'][-1]['k'], 'fetched')
            with patch.object(C.time, 'time', return_value=live['flow'][-1]['t'] + 21):
                self.assertNotIn(name, C.live_snapshot()['jobs'])

    def test_cli_unavailable_or_empty_result_never_marks_received(self):
        for kind, filename in [('ask', 'answer.md'), ('debate', 'summary.md')]:
            name = self.record('missing-' + kind, kind=kind)
            d = self.records / name
            make_live(d)
            before = (d / 'live.json').read_bytes()
            for content in (None, b' \n', b'\xff'):
                with self.subTest(kind=kind, content=content):
                    if content is not None:
                        (d / filename).write_bytes(content)
                    with patch('builtins.print'):
                        self.assertEqual(C.main(['show', name]), 2)
                    self.assertNotIn(name, C.read_seen()['ids'])
                    self.assertEqual((d / 'live.json').read_bytes(), before)


class LiveHttpTests(unittest.TestCase, CouncilEnv):
    setUp = test_panel_ask.PanelApiTests.setUp
    quit = test_panel_ask.PanelApiTests.quit
    post = test_panel_ask.PanelApiTests.post

    def test_seen_only_confirms_saved_rows_when_ledger_write_fails(self):
        self.write_seen(time.time() - 60)
        first, second = self.record('read'), self.record('unread')
        self.assertEqual(self.post('/api/seen', {'ids': [first]})[1]['confirmed'], [first])
        with patch.object(C, '_seen_write', return_value=False):
            code, response = self.post('/api/seen', {'ids': [first, second], 'by': 'panel'})
        self.assertEqual((code, response['confirmed'], response['unread']), (200, [first], 1))
        self.assertNotIn(second, C.read_seen()['ids'])
        self.assertFalse((self.records / second / 'live.json').exists())

    def test_live_bad_numbers_and_history_only_drop_their_own_jobs(self):
        for name in ('healthy', 'bad-time', 'bad-act', 'bad-extension', 'bad-history'):
            d = self.records / self.record(name, state='done' if name == 'bad-history' else 'running')
            data = make_live(d)
            if name == 'bad-time':
                data['t'] = float('nan')
            elif name == 'bad-act':
                data['act']['ask']['t'] = float('inf')
            elif name == 'bad-extension':
                data['extra'] = [{'t': -float('inf')}]
            elif name == 'bad-history':
                st = C.rjson(d / 'status.json')
                C.save_json(d / 'status.json', dict(st, flow=[dict(data['flow'][0], t=float('nan'))]))
            C.wjson(d / 'live.json', data)
        with self.opener.open(f'http://127.0.0.1:{self.port}/api/live') as response:
            body = json.load(response, parse_constant=self.fail)
        self.assertEqual(set(body['jobs']), {'healthy'})

    def test_rerun_receipt_tracks_the_viewed_result_even_in_the_same_second(self):
        self.write_seen(time.time() - 60)
        jid = self.record('debate', state='running', kind='debate')
        d = self.records / jid
        partial = {'stage': 'partial', 'round': 1, 'done': 1, 'total': 2}
        same_second = stamp(time.time())
        C.set_status(str(d), state='error', partial_round=1, finished=same_second, progress_detail=partial)
        def post_seen(version):
            return self.post('/api/seen', {'ids': [jid], 'by': 'panel', 'versions': {jid: version}})[1]
        def detail():
            return json.loads((d / 'view.js').read_text(encoding='utf-8').split('] = ', 1)[1].strip().rstrip(';'))
        def index():
            return next(r for r in C.build_index()['records'] if r['id'] == jid)
        first = index()['result_version']
        self.assertEqual((detail()['result_version'], detail()['progress_detail'], index()['progress_detail']),
                         (first, partial, partial))
        self.assertEqual(post_seen(first)['confirmed'], [jid])
        old = C.read_seen()['ids'][jid]
        C.set_status(str(d), state='running')
        C.set_status(str(d), state='done', finished=same_second, partial_round=None)
        latest = index()
        self.assertEqual(latest['u'], 1)
        self.assertNotEqual(latest['result_version'], first)
        self.assertEqual(post_seen(first)['confirmed'], [])
        self.assertEqual(C.read_seen()['ids'][jid], old)
        self.assertEqual(post_seen(latest['result_version']), {'ok': True, 'unread': 0, 'confirmed': [jid]})
        received = C.read_seen()['ids'][jid]
        self.assertEqual(received['version'], detail()['result_version'])
        self.assertEqual(post_seen(latest['result_version'])['confirmed'], [jid])
        self.assertEqual(C.read_seen()['ids'][jid], received)

    def test_live_security_headers_content_and_seen(self):
        when = stamp(time.time() - 1)
        for name, creator in [('person', None), ('agent', {'app': 'Codex'}), ('widget', None)]:
            self.record(name, when, origin=creator, target={'engine': 'claude'})
            make_live(self.records / name)
        url = f'http://127.0.0.1:{self.port}/api/live'
        with self.opener.open(Request(url, headers={'Sec-Fetch-Site': 'same-origin'})) as r:
            self.assertEqual((r.status, r.headers.get('Cache-Control')), (200, 'no-store'))
            self.assertEqual(set(json.load(r)['jobs']), {'person', 'agent', 'widget'})
        for headers in ({'Host': 'localhost.invalid'}, {'Sec-Fetch-Site': 'cross-site'}):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.opener.open(Request(url, headers=headers))
            self.assertEqual(e.exception.code, 403)
            e.exception.close()
        self.assertEqual(self.post('/api/seen', {'ids': ['person', 'agent'], 'by': 'panel'})[0], 200)
        self.assertEqual(self.post('/api/seen', {'ids': ['widget'], 'by': 'widget'})[0], 200)
        self.post('/api/seen', {'ids': ['person'], 'by': 'panel'})
        for name, expected in [('person', 1), ('agent', 0), ('widget', 0)]:
            flow = C.rjson(self.records / name / 'live.json')['flow']
            self.assertEqual(sum(e['k'] == 'fetched' for e in flow), expected)
