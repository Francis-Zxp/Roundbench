import json
import os
from pathlib import Path
import sys
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import council
from test_seen import CouncilEnv, stamp


class PanelApiTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        for p in (patch.object(council, 'ensure_taskbar', lambda: None), patch.object(council, 'spawn_runner'),
                  patch.multiple(council, HOME=str(self.root), HANDOFF_DIR=str(self.root / 'drafts'),
                                 REMOTE_FILE=str(self.root / 'remote.json'), _RC={'t': 0, 'v': {}}),
                  patch.object(council, 'backfill_origins', lambda **k: {}),
                  patch.object(council, 'tailscale_status', side_effect=AssertionError('use a simulated Tailscale'))):
            p.start()
            self.addCleanup(p.stop)
        ready = threading.Event()
        def capture(server):
            self.server = server
            ready.set()
        self.thread = threading.Thread(target=council.serve_panel, args=(0, 1), kwargs={'on_ready': capture}, daemon=True)
        self.thread.start()
        self.addCleanup(self.quit)
        self.assertTrue(ready.wait(10))
        entry = council.rjson(council.SERVER_FILE)
        self.assertEqual((entry['pid'], entry['code'], entry['port']),
                         (os.getpid(), council.LOADED_CODE, self.server.server_port))
        self.assertTrue(council._panel_identity(entry))
        self.port = entry['port']
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for worker in threading.enumerate():
            if worker.name == f'panel-{self.port}-first_index':
                worker.join(10)
                self.assertFalse(worker.is_alive(), 'first index did not finish')
        self.assertTrue(Path(council.PANEL_INDEX).is_file(), 'first index was not published')
        self.assertTrue(Path(council.PANEL_DATA).is_file(), 'first snapshot was not published')

    def snapshot_jobs(self, *ids):
        deadline = time.monotonic() + 5
        while True:
            data = Path(council.PANEL_DATA).read_text(encoding='utf-8')
            jobs = {j['id']: j for j in json.loads(data.split('=', 1)[1].strip().rstrip(';'))['jobs']}
            if set(ids) <= jobs.keys():
                return jobs
            if time.monotonic() >= deadline:
                self.fail(f'Missing {ids!r} in last snapshot: {jobs!r}')
            time.sleep(0.03)

    def quit(self):
        if not self.thread.is_alive():
            return
        if hasattr(self, 'server'):
            self.server.shutdown()
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def post(self, path, body, headers=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode('utf-8')
        h = {'X-Council': '1', 'Content-Type': 'application/json'}
        h.update(headers or {})
        req = urllib.request.Request(f'http://127.0.0.1:{self.port}{path}', data=raw, method='POST', headers=h)
        try:
            with self.opener.open(req, timeout=10) as r:
                return r.status, json.loads(r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            raw = e.read().decode('utf-8')
            return e.code, (json.loads(raw) if raw.startswith('{') else raw)

    def test_concurrent_first_stats_requests_share_one_build_and_retry_a_failure(self):
        from concurrent.futures import ThreadPoolExecutor
        from urllib.parse import quote
        path = Path(council.PANEL_STATS)
        path.unlink()
        url = f'http://127.0.0.1:{self.port}/' + quote('面板统计.js')
        with patch.object(council, 'build_stats', side_effect=OSError('busy')):
            with self.assertRaises(urllib.error.HTTPError) as error:
                self.opener.open(url)
            self.assertEqual((error.exception.code, error.exception.headers['Retry-After']), (503, '2'))
        def fetch(_):
            with self.opener.open(url) as response:
                return response.status, response.read()
        with patch.object(council.time, 'monotonic', return_value=time.monotonic() + 3), \
                patch.object(council, 'build_stats', wraps=council.build_stats) as build, ThreadPoolExecutor(6) as pool:
            replies = list(pool.map(fetch, range(6)))
        self.assertTrue(all(reply == (200, path.read_bytes()) for reply in replies))
        build.assert_called_once()

    def test_http_old_result_repairs_only_the_requested_detail(self):
        from urllib.parse import quote
        for n in range(102):
            self.record(f'r{n:03}')
        rid = 'r000'
        path = self.records / rid / 'view.js'
        path.write_text('window.old = {};', encoding='utf-8')
        url = f'http://127.0.0.1:{self.port}/' + quote('会商记录/' + rid + '/view.js')
        with patch.object(council, 'write_view', wraps=council.write_view) as publish:
            with self.opener.open(url) as response:
                self.assertIn('result_version', response.read().decode())
            with self.opener.open(url) as response:
                self.assertEqual(response.status, 200)
            publish.assert_called_once()
        self.assertEqual(list(self.records.glob('*/view.js')), [path])

    # ---- /api/seen
    def test_seen_marks_and_returns_unread_left(self):
        now = time.time()
        self.write_seen(now - 600)
        a = self.record('20261128-110000-问-a', stamp(now - 60))
        b = self.record('20261128-110000-问-b', stamp(now - 50))
        code, r = self.post('/api/seen', {'ids': [a]})
        self.assertEqual((code, r), (200, {'ok': True, 'unread': 1, 'confirmed': [a]}))
        self.assertIn(a, council.read_seen()['ids'])
        jobs = self.snapshot_jobs(a, b)
        self.assertNotIn('u', jobs[a])
        self.assertEqual(jobs[b].get('u'), 1)
        self.assertEqual(self.post('/api/seen', {'ids': [b, 'not-a-record'], 'by': 'widget'}),
                         (200, {'ok': True, 'unread': 0, 'confirmed': [b, 'not-a-record']}))
        self.assertEqual(council.read_seen()['ids'][b]['by'], 'widget')
        self.assertEqual(self.post('/api/seen', {'ids': []})[0], 200)

    def test_seen_bad_requests_are_400(self):
        for body in ({}, {'ids': 'x'}, {'ids': [1]}, {'ids': ['']}, {'ids': ['x'] * 501}, {'ids': ['y' * 301]}):
            self.assertEqual(self.post('/api/seen', body)[0], 400, body)
        self.assertEqual(self.post('/api/seen', b'not json')[0], 400)
        self.assertEqual(self.post('/api/seen', {'ids': ['x'] * 500})[0], 200)
        self.assertEqual(self.post('/api/seen', {'ids': ['a']}, {'X-Council': '0'})[0], 403)   # 没有本机写权限

    def test_same_second_retry_rejects_the_first_terminal_receipt(self):
        self.write_seen(1.0)
        rid = self.record('one-id', state='queued')
        directory = str(self.records / rid)
        def finish():
            council.set_status(directory, publish=False, state='error', finished=council.now())
            return council.job_summary(directory, council.DEFAULTS)['result_version']
        def receive(version):
            return self.post('/api/seen', {'by': 'widget', 'ids': [rid], 'versions': {rid: version}})[1]
        with patch.object(council, 'now', return_value=stamp(time.time())):
            first = finish()
            self.assertEqual(receive(first)['confirmed'], [rid])
            council.set_status(directory, state='queued', publish=False)
            second = finish()
            self.assertNotEqual(first, second)
            self.assertEqual((receive(first)['confirmed'], council.unread_count()), ([], 1))
            self.assertEqual((receive(second)['confirmed'], council.unread_count()), ([rid], 0))
            self.assertEqual(receive(second)['confirmed'], [rid])
            self.assertEqual(council.read_seen()['ids'][rid]['version'], second)

    def test_local_handoff_and_bring_persist_only_after_authorized_requests(self):
        name = 'HTTP'
        hand = {'target': 'codex', 'topic': name, 'brief': 'brief', 'project_dir': str(self.root)}
        bring = {'engine': 'codex', 'topic': name, 'text': 'result', 'files': ['report.md']}
        remote = {'enabled': True, 'port': self.port, 'dns': 'example.test', 'owner': 'reader', 'token': 'fixture'}   # 登记必须指向这个服务的真实端口
        stranger = dict(remote, port=self.port + 1)   # 指向别的端口的登记：本服务不当作远程入口
        local = {'Origin': f'http://127.0.0.1:{self.port}', 'Sec-Fetch-Site': 'same-origin'}
        with patch.object(council, 'remote_cfg', return_value=remote), \
                patch.object(council, 'codex_has_council', return_value=True), \
                patch.object(council, 'launch_codex', return_value='console') as launch:
            blocked = [{'Host': 'unknown.test'}, {'Origin': 'https://other.test'}, {'Sec-Fetch-Site': 'cross-site'},
                       {'Forwarded': 'for=192.0.2.1'}, {'X-Forwarded-For': '192.0.2.1'},
                       {'X-Forwarded-Host': 'example.test', 'Tailscale-User-Login': 'reader'}, {'X-Council': '0'}]
            for h in blocked:
                with self.subTest(headers=h):
                    self.assertEqual(self.post('/api/handoff', hand, h)[0], 403)
            launch.assert_not_called()
            self.assertFalse(Path(council.HANDOFF_DIR).exists())
            self.assertEqual(list(self.topics.glob('*.json')), [])
            code, result = self.post('/api/handoff', hand, local)
            self.assertEqual((code, result.get('state')), (200, 'delivered'), result)
            launch.assert_called_once()
            jp = Path(council.thread_paths(name)[0])
            before = jp.read_bytes()
            self.assertEqual(json.loads(before)['handoffs'][0]['file'], result['file'])
            self.assertIn('brief', Path(result['file']).read_text(encoding='utf-8'))
            for h in blocked:
                self.assertEqual(self.post('/api/bring', bring, h)[0], 403)
            self.assertEqual(jp.read_bytes(), before)
            self.assertEqual(self.post('/api/bring', bring, local), (200, {'ok': True, 'topic': name}))
            note, = json.loads(jp.read_bytes())['notes']
            self.assertEqual((note['text'], note['engine'], note['files']), ('result', 'codex', ['report.md']))

    def test_remote_reader_and_stats_file_over_http(self):
        stats = b'window.COUNCIL_STATS = {"counts":{"total":3}};'
        Path(council.PANEL_STATS).write_bytes(stats)
        url = f'http://127.0.0.1:{self.port}/' + urllib.parse.quote('面板统计.js')
        remote = {'enabled': True, 'port': self.port, 'dns': 'example.test', 'owner': 'reader', 'token': 'fixture'}   # 登记必须指向这个服务的真实端口
        stranger = dict(remote, port=self.port + 1)   # 指向别的端口的登记：本服务不当作远程入口
        headers = {'X-Forwarded-Host': 'example.test'}
        council.wjson(council.REMOTE_FILE, stranger)
        with self.assertRaises(urllib.error.HTTPError) as err:
            self.opener.open(urllib.request.Request(url, headers=dict(headers, **{'Tailscale-User-Login': 'reader'})))
        self.assertEqual(err.exception.code, 403)
        council.wjson(council.REMOTE_FILE, remote)
        for auth in ({}, {'Cookie': 'council_k=old'}):
            with self.assertRaises(urllib.error.HTTPError) as err:
                self.opener.open(urllib.request.Request(url, headers=dict(headers, **auth)))
            self.assertEqual(err.exception.code, 403)
        for auth in ({'Tailscale-User-Login': 'reader'}, {'Cookie': 'council_k=fixture'}):
            with self.opener.open(urllib.request.Request(url, headers=dict(headers, **auth))) as r:
                self.assertEqual((r.status, r.headers.get_content_type(), r.read()), (200, 'text/javascript', stats))
        council.wjson(council.REMOTE_FILE, dict(remote, token='new-token'))
        with self.assertRaises(urllib.error.HTTPError) as err:
            self.opener.open(urllib.request.Request(url, headers=dict(headers, Cookie='council_k=fixture')))
        self.assertEqual(err.exception.code, 403)
        council.wjson(council.REMOTE_FILE, {'enabled': False})   # 收尾：免得关服务时去撤真的转发

    def test_localized_install_manifests_are_served_with_versioned_icons(self):
        source = Path(__file__).resolve().parents[1] / '面板素材' / '语言'
        target = Path(council.HOME) / '面板素材' / '语言'
        target.mkdir(parents=True, exist_ok=True)
        version = council.panel_icon_version()
        for lang, title in (('en', 'Roundbench'), ('ko', '라운드벤치')):
            name = f'安装-{lang}.webmanifest'
            (target / name).write_bytes((source / name).read_bytes())
            url = f'http://127.0.0.1:{self.port}/' + urllib.parse.quote(f'面板素材/语言/{name}')
            with self.opener.open(url, timeout=10) as r:
                self.assertEqual((r.status, r.headers.get_content_type()), (200, 'application/manifest+json'))
                manifest = json.loads(r.read().decode('utf-8'))
            self.assertEqual((manifest['lang'], manifest['name']), (lang, title))
            self.assertEqual({row['src'].split('?icon=')[1] for row in manifest['icons']}, {version})
        (target / '安装-fr.webmanifest').write_bytes((source / '安装-en.webmanifest').read_bytes())   # 名单外的语言照样拒绝
        with self.assertRaises(urllib.error.HTTPError) as err:
            self.opener.open(f'http://127.0.0.1:{self.port}/' + urllib.parse.quote('面板素材/语言/安装-fr.webmanifest'), timeout=10)
        self.assertEqual(err.exception.code, 404)

    def test_panel_identity_checks_running_pid_and_build(self):
        server = council.rjson(council.SERVER_FILE)
        self.assertEqual(council._server_info(), server)
        self.assertTrue(council._panel_identity(server))
        self.assertFalse(council._panel_identity(dict(server, pid=server['pid'] + 1)))
        self.assertFalse(council._panel_identity(dict(server, code='different build')))
        with patch.object(council, '_server_registration', return_value=dict(server, code='different build')):
            self.assertIsNone(council._server_info())

    def test_quit_joins_all_maintenance_workers(self):
        prefix = f'panel-{self.port}-'
        workers = [t for t in threading.enumerate() if t.name.startswith(prefix)]
        self.assertTrue({prefix + s for s in ('watchdog', 'refresher', 'backfiller')} <= {t.name for t in workers})
        self.quit()
        self.assertTrue(all(not t.is_alive() for t in workers))

    # ---- /api/ask
    def test_ask_creates_a_job_from_the_panel(self):
        src = self.record('20261128-100000-辩-src', origin={'app': 'Claude Code', 'title': '示例窗口', 'id': 'w1'}, kind='debate')
        code, r = self.post('/api/ask', {'target': 'codex', 'prompt': '  请核对这句  ', 'ref': src, 'web': False})
        self.assertEqual(code, 200, r)
        self.assertTrue(r['ok'])
        job = json.loads((self.records / r['id'] / 'job.json').read_text(encoding='utf-8'))
        self.assertEqual((job['kind'], job['source'], job['prompt']), ('ask', '面板', '请核对这句'))
        self.assertEqual(job['target']['engine'], 'codex')
        self.assertEqual(job['ref'], {'id': src})
        self.assertEqual(job['origin'], {'app': 'Claude Code', 'title': '示例窗口', 'id': 'w1'})
        council.spawn_runner.assert_called_once()
        self.assertEqual(council.spawn_runner.call_args.args[0], str(self.records / r['id']))
        jobs = self.snapshot_jobs(r['id'])
        self.assertEqual(jobs[r['id']]['rf'], src)
        self.assertEqual(jobs[r['id']]['origin']['title'], '示例窗口')

    def test_ask_without_ref_or_origin(self):
        code, r = self.post('/api/ask', {'target': 'claude', 'prompt': 'hi', 'web': True})
        self.assertEqual(code, 200, r)
        job = json.loads((self.records / r['id'] / 'job.json').read_text(encoding='utf-8'))
        self.assertNotIn('ref', job)
        self.assertNotIn('origin', job)
        self.assertTrue(job['target'].get('web'))
        code, r = self.post('/api/ask', {'target': 'codex', 'prompt': 'x', 'ref': '20261128-no-such-record'})
        self.assertEqual(code, 200)   # 源记录不在了：照样提问，只是没有 origin

    def test_ref_uses_source_project_and_never_falls_back_to_window_cwd(self):
        origin = {'app': 'codex', 'cwd': str(self.root.parent), 'title': 'A'}
        project = self.root / 'B'
        (project / '.git').mkdir(parents=True)
        rid = self.record('source', origin=origin, project_dir=str(project))
        path = self.records / rid / 'status.json'
        status = council.rjson(path)
        council.wjson(path, dict(status, project={'root': str(project)}))
        older = self.record('legacy', origin=origin)
        old_status = self.records / older / 'status.json'
        council.wjson(old_status, dict(council.rjson(old_status), project={'root': str(project)}))
        for source, expected in [(rid, str(project)), (older, None)]:
            code, reply = self.post('/api/ask', {'target': 'codex', 'prompt': 'excerpt', 'ref': source})
            self.assertEqual(code, 200, reply)
            job = council.rjson(self.records / reply['id'] / 'job.json')
            self.assertEqual(job['origin'], origin)
            self.assertEqual(council.project_root(job, {}), expected)

    def lookup(self, rid):
        url = f'http://127.0.0.1:{self.port}/api/request?id=' + urllib.parse.quote(rid)
        with self.opener.open(url, timeout=5) as reply:
            return json.load(reply)

    def test_again_preview_and_repeat_restore_source_and_report_missing_on_replay(self):
        folder = self.root / 'project'
        folder.mkdir()
        attached = folder / 'notes.md'
        attached.write_text('current notes', encoding='utf-8')
        vanished = folder / 'removed.md'
        vanished.write_text('old', encoding='utf-8')
        sub = folder / 'papers'
        sub.mkdir()
        missing_dir = folder / 'removed-dir'
        missing_dir.mkdir()
        source = Path(council.create_ask_job('claude', 'original', files=[attached, vanished], dirs=[sub, missing_dir],
                      thread='context', model='original-model', effort='high', backend='relay', web=True, cwd=str(folder)))
        missing_dir.rmdir()
        url = f'http://127.0.0.1:{self.port}/api/ask-preview?ref=' + urllib.parse.quote(source.name)
        with self.opener.open(url) as response:
            preview = json.load(response)
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
        models = preview.pop('models')
        self.assertTrue(any(not row['available'] and row['id'] == 'original-model' for row in models))
        self.assertEqual(preview, dict(ok=True, model='original-model', effort='high', files=['notes.md', 'removed.md'], dirs=['papers'], thread='context',
                                       target='claude', backend='sub', web=True, missing=['removed-dir']))
        vanished.unlink()  # preview is advisory; submission checks again
        body = {'again': True, 'ref': source.name, 'target': 'claude', 'web': False, 'prompt': 'edited',
                'request_id': 'repeat-question'}
        original = self.post('/api/ask', body)
        self.assertEqual((original[0], original[1]['missing']), (200, ['removed.md', 'removed-dir']))
        repeated = self.records / original[1]['id']
        job = council.rjson(repeated / 'job.json')
        self.assertEqual((job['target']['engine'], job['target']['model'], job['target']['effort'], job['target']['backend']),
                         ('claude', 'opus', 'high', 'sub'))
        self.assertIn('original-model', job['target']['choice_note'])
        self.assertEqual(council.rjson(source / 'job.json')['target']['model'], 'original-model')
        self.assertEqual((job['prompt'], job['files'], job['dirs'], job['cwd'], job['thread']),
                         ('edited', [str(attached)], [str(sub)], str(folder), 'context'))
        self.assertIn('current notes', (repeated / 'materials.md').read_text(encoding='utf-8'))
        attached.unlink()
        self.assertEqual(self.post('/api/ask', body), original)
        self.assertEqual(self.lookup(body['request_id'])['result'], original[1])
        self.assertEqual(self.post('/api/ask', dict(body, prompt='different'))[0], 409)
        council.spawn_runner.assert_called_once()

    def test_repeat_with_explicit_model_and_auto_effort_recomputes_at_send(self):
        rid = self.record('repeat-auto', target={'engine':'claude', 'model':'opus', 'effort':'low'})
        code, answer = self.post('/api/ask', {'again':True, 'ref':rid, 'prompt':'请审稿', 'model':'fable', 'effort':'auto'})
        self.assertEqual(code, 200)
        selection = council.rjson(self.records / answer['id'] / 'job.json')['target']
        self.assertEqual((selection['model'],selection['effort'],selection['auto']['tier']), ('fable','high','heavy'))

    def test_again_requires_exact_single_question_ref_even_without_target(self):
        valid = self.record('source', target={'engine': 'codex', 'model': 'selected', 'effort': 'high'})
        debate = self.record('debate', kind='debate')
        for ref in (None, 'missing', '../outside', 'aux', debate):
            code, result = self.post('/api/ask', {'again': True, 'ref': ref, 'prompt': 'edited'})
            self.assertEqual((code, result['ok']), (400, False))
        self.assertEqual(self.post('/api/ask', {'again': True, 'ref': valid, 'prompt': 'edited'})[0], 200)
        url = f'http://127.0.0.1:{self.port}/api/ask-preview?ref=source'
        for headers in ({'Sec-Fetch-Site': 'cross-site'}, {'Host': 'bad.example'}):
            with self.assertRaises(urllib.error.HTTPError) as err:
                self.opener.open(urllib.request.Request(url, headers=headers))
            self.assertEqual(err.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError) as err:
            self.opener.open(url.replace('ref=source', 'ref=../outside'))
        self.assertEqual(err.exception.code, 400)

    def test_request_id_is_registered_before_launch_and_lookup_survives_lost_reply(self):
        body = {'target': 'codex', 'prompt': 'question', 'request_id': 'ask-01'}
        during = []
        def launching(directory):
            during.append(self.lookup('ask-01')['result']['state'])
            during.append(self.post('/api/ask', body)[0])
        council.spawn_runner.side_effect = launching
        first = self.post('/api/ask', body)
        self.assertEqual(first[0], 200, first)
        self.assertEqual(during, ['created', 202])
        self.assertEqual(self.post('/api/ask', dict(reversed(list(body.items())))), first)
        self.assertEqual(self.lookup('ask-01')['result'], first[1])
        self.assertEqual(self.post('/api/ask', dict(body, prompt='different'))[0], 409)
        self.assertEqual(self.post('/api/bring', body)[0], 409)
        council.spawn_runner.assert_called_once()
        record = self.records / first[1]['id']
        self.assertEqual(council.rjson(record / 'status.json')['request_id'], 'ask-01')
        job = council.rjson(record / 'job.json')
        run = council.JobRun(str(record), job)
        run.live.flow('ask', 'user', 'codex')
        run.live.finish()
        self.assertEqual(run.live.flows()[0]['request_id'], 'ask-01')
        self.assertEqual(council.build_index()['records'][0]['request_id'], 'ask-01')

    def test_handoff_and_return_replay_do_not_repeat_effects(self):
        hand = {'target': 'codex', 'topic': 'test', 'brief': 'brief', 'request_id': 'handoff-1'}
        bring = {'engine': 'codex', 'topic': 'test', 'text': 'result', 'request_id': 'bring-1'}
        with patch.object(council, 'codex_has_council', return_value=True), patch.object(council, 'launch_codex', return_value='console') as start:
            for path, body in [('/api/handoff', hand), ('/api/bring', bring)]:
                first = self.post(path, body)
                self.assertEqual(first[0], 200, first)
                self.assertEqual(self.post(path, body), first)
                self.assertEqual(self.lookup(body['request_id'])['result'], first[1])
            start.assert_called_once()
        info = council.rjson(council.thread_paths('test')[0])
        self.assertEqual([len(info[k]) for k in ('handoffs', 'notes')], [1, 1])
        history = self.records / ('topic-' + council.thread_key('test')) / 'live.json'
        self.assertEqual([(e['k'], e['request_id']) for e in council.rjson(history)['flow']],
                         [('handoff', 'handoff-1'), ('return', 'bring-1')])
        self.assertEqual(council.rjson(history.with_name('status.json'))['request_id'], 'bring-1')

    def test_request_registration_failure_prevents_launch(self):
        with patch.object(council, 'save_json', side_effect=OSError('locked')):
            code, _ = self.post('/api/ask', {'target': 'codex', 'prompt': 'q', 'request_id': 'unsaved'})
        self.assertEqual(code, 500)
        council.spawn_runner.assert_not_called()
        self.assertEqual(list(self.records.iterdir()), [])

    def test_partial_return_replay_repairs_history_without_repeating_note(self):
        with patch.object(council, 'codex_has_council', return_value=True), patch.object(council, 'launch_codex', return_value='console'):
            self.assertEqual(self.post('/api/handoff', {'target': 'codex', 'topic': 'review', 'brief': 'brief'})[0], 200)
        body = {'engine': 'codex', 'topic': 'review', 'text': 'note', 'request_id': 'partial-return'}
        with patch.object(council, 'topic_flow', side_effect=council.CouncilError('locked')):
            first = self.post('/api/bring', body)
            self.assertEqual(self.post('/api/bring', body)[1]['note_saved'], True)
        self.assertEqual((first[0], first[1]['code']), (503, 'unconfirmed'))
        partial = self.lookup(body['request_id'])
        self.assertEqual((partial['state'], partial['result']['note_saved']), ('partial', True))
        self.assertEqual(self.post('/api/bring', body), (200, {'ok': True, 'topic': 'review', 'request_id': 'partial-return'}))
        self.assertEqual(self.lookup(body['request_id'])['state'], 'done')
        history = self.records / ('topic-' + council.thread_key('review'))
        for filename in ('live.json', 'status.json'):
            events = [e for e in council.rjson(history / filename)['flow'] if e.get('request_id') == 'partial-return']
            self.assertEqual([e['k'] for e in events], ['return'])
        info = council.rjson(council.thread_paths('review')[0])
        self.assertEqual([n['text'] for n in info['notes']], ['note'])

    def test_bring_replay_repairs_markdown_and_view_exactly_once(self):
        council.ensure_topic('review')
        jp, md, _ = council.thread_paths('review')
        body = dict(topic='review', engine='codex', text='F2 returned body', request_id='bring-md')
        write = council.write_atomic
        with patch.object(council, 'write_atomic', side_effect=lambda path, data: False if str(path) == md else write(path, data)):
            self.assertEqual(self.post('/api/bring', body)[0], 503)
            self.assertEqual(self.post('/api/bring', body)[0], 202)
        with patch.object(council, 'write_thread_view', return_value=False):
            self.assertEqual(self.post('/api/bring', body)[0], 202)
            self.assertEqual(self.lookup('bring-md')['state'], 'partial')
        for _ in range(2):
            self.assertEqual(self.post('/api/bring', body)[0], 200)
            self.assertEqual(self.lookup('bring-md')['state'], 'done')
        self.assertEqual(len(council.rjson(jp)['notes']), 1)
        view = json.loads(Path(jp).with_suffix('.view.js').read_text(encoding='utf-8').split('] = ', 1)[1].strip().rstrip(';'))
        self.assertEqual(Path(md).read_text(encoding='utf-8').count(body['text']), 1)
        self.assertEqual(view['md'].count(body['text']), 1)
        self.assertEqual([event.get('request_id') for event in view['flow']], ['bring-md'])
        view_path = Path(jp).with_suffix('.view.js')
        view_path.unlink()
        self.assertEqual(self.lookup('bring-md')['state'], 'partial')
        self.assertFalse(view_path.exists())
        self.assertEqual(self.post('/api/bring', body)[0], 200)
        self.assertTrue(view_path.exists())
        self.assertEqual(Path(md).read_text(encoding='utf-8').count(body['text']), 1)

    def test_replayed_legacy_returns_with_identical_text_keep_distinct_receipts(self):
        council.ensure_topic('review')
        jp, md, _ = council.thread_paths('review')
        body = dict(topic='review', engine='codex', text='same saved text')
        ids = ('old-note-1', 'old-note-2')
        with patch.object(council, 'now', return_value='2026-03-06 10:00:00'):
            for rid in ids:
                self.assertEqual(self.post('/api/bring', dict(body, request_id=rid))[0], 200)
        info = council.rjson(jp)
        for note in info['notes']:
            note.pop('tagged')
        council.save_topic(jp, info)
        Path(md).write_text(council._RETURN_MARK.sub('', Path(md).read_text(encoding='utf-8')), encoding='utf-8')
        for rid in (*reversed(ids), *ids):
            self.assertEqual(self.post('/api/bring', dict(body, request_id=rid))[0], 200)
        raw = Path(md).read_text(encoding='utf-8')
        for rid in ids:
            self.assertEqual(raw.count(council._return_mark(rid)), 1)
        self.assertEqual(raw.count(body['text']), 2)
        view = json.loads(Path(jp).with_suffix('.view.js').read_text(encoding='utf-8').split('] = ', 1)[1].strip().rstrip(';'))
        self.assertEqual(view['md'], council._RETURN_MARK.sub('', raw))
        self.assertEqual([e['request_id'] for e in view['flow']], list(ids))

    def test_lookup_uses_runner_claim_when_final_receipt_was_not_written(self):
        body = {'target': 'codex', 'prompt': 'q', 'request_id': 'created'}
        council.spawn_runner.side_effect = OSError('cannot confirm launch')
        self.assertEqual(self.post('/api/ask', body)[0], 503)
        result = self.lookup('created')['result']
        self.assertEqual((result['state'], result['ok']), ('created', False))
        self.assertIn('cannot confirm launch', result['error'])
        d = self.records / result['id']
        council.set_status(str(d), state='running', runner_claimed=True, publish=False)
        self.assertEqual(self.lookup('created')['result'], {'ok': True, 'id': d.name, 'request_id': 'created', 'missing': []})
        self.assertEqual(self.post('/api/ask', body)[0], 200)
        council.spawn_runner.assert_called_once()

    def test_lost_handoff_receipt_uses_durable_delivery_without_relaunching(self):
        body = {'target': 'codex', 'topic': 'draft', 'brief': 'q', 'request_id': 'delivery'}
        with patch.object(council, 'codex_has_council', return_value=True), \
                patch.object(council, 'launch_codex', return_value='console') as launch, \
                patch.object(council, 'topic_flow', side_effect=OSError('cannot publish')):
            first = self.post('/api/handoff', body)
            self.assertEqual((first[0], first[1]['state']), (200, 'delivered'))
            self.assertEqual(self.lookup('delivery')['result'], first[1])
            self.assertEqual(self.post('/api/handoff', body), first)
            launch.assert_called_once()

    def test_draft_receipt_is_scrubbed_on_source_or_topic_removal_or_expiry(self):
        other = self.record('retained')
        other_body = {'target': 'claude', 'record': other, 'brief': 'retained brief', 'request_id': 'retained-draft'}
        self.assertEqual(self.post('/api/handoff', other_body)[0], 200)
        for mode in ('record', 'topic', 'expiry'):
            with self.subTest(mode=mode):
                source = self.record('record-' + mode)
                body = {'target': 'claude', 'topic': 'topic-' + mode, 'record': source,
                        'brief': 'sensitive-' + mode, 'request_id': 'draft-' + mode}
                self.assertEqual(self.post('/api/handoff', body)[0], 200)
                file = Path(council._panel_request_file(body['request_id']))
                self.assertIn(body['brief'], self.lookup(body['request_id'])['result']['brief'])
                if mode == 'expiry':
                    old = time.time() - 86401
                    os.utime(file, (old, old))
                    council._expire_panel_drafts()
                else:
                    delete = {'records': [source]} if mode == 'record' else {'topics': [council.thread_key(body['topic'])]}
                    result = council.delete_items(**delete, permanent=True, purge=False)
                    self.assertFalse(result['partial'], result)
                self.assertNotIn(body['brief'], file.read_text(encoding='utf-8'))
                self.assertEqual(self.lookup(body['request_id'])['status'], 410)
                self.assertEqual(self.post('/api/handoff', body)[0], 410)
                self.assertEqual(self.post('/api/handoff', dict(body, brief='another'))[0], 409)
                self.assertIn('retained brief', self.lookup('retained-draft')['result']['brief'])

    def test_muse_receipt_records_its_topic_and_is_retired_when_looked_up_after_deletion(self):
        council.ensure_topic('交给 Muse 的话题')
        done = {'target': 'muse', 'topic': '交给 Muse 的话题', 'text': 'full brief for muse', 'file': 'x'}
        body = {'target': 'muse', 'topic': '交给 Muse 的话题', 'brief': 'b', 'request_id': 'muse-receipt'}
        with patch.object(council, 'handoff_to', return_value=done):
            self.assertEqual(self.post('/api/handoff', body)[0], 200)
        file = Path(council._panel_request_file('muse-receipt'))
        key = council.thread_key('交给 Muse 的话题')
        self.assertEqual(council.rjson(file)['topic_key'], key)
        self.assertEqual(self.lookup('muse-receipt')['status'], 200)
        for name in list(Path(council.TOPIC_DIR).glob(key + '.*')):
            name.unlink()
        self.assertEqual(self.lookup('muse-receipt')['status'], 410)
        self.assertNotIn('full brief for muse', file.read_text(encoding='utf-8'))

    def test_legacy_draft_is_retired_with_its_topic_and_survives_unrelated_deletion(self):
        source = self.record('old-source')
        body = {'target': 'claude', 'record': source, 'topic': 'other name', 'brief': 'old sensitive text',
                'request_id': 'legacy-draft'}
        self.assertEqual(self.post('/api/handoff', body)[0], 200)
        file = Path(council._panel_request_file(body['request_id']))
        legacy = council.rjson(file)
        council.save_json(file, {k: legacy[k] for k in ('request_id', 'fingerprint', 'state', 'result', 'status')})
        result = council.delete_items([self.record('unrelated')], permanent=True, purge=False)
        self.assertFalse(result['partial'], result)
        self.assertIn('old sensitive text', self.lookup('legacy-draft')['result']['brief'])
        result = council.delete_items([source], [council.thread_key('other name')], permanent=True, purge=False)
        self.assertFalse(result['partial'], result)
        self.assertNotIn('old sensitive text', file.read_text(encoding='utf-8'))
        self.assertEqual(self.lookup('legacy-draft')['status'], 410)

    def test_delete_reports_unreadable_receipt_and_still_clears_the_known_draft(self):
        source = self.record('remove')
        body = {'target': 'claude', 'record': source, 'brief': 'removed text', 'request_id': 'clear'}
        self.assertEqual(self.post('/api/handoff', body)[0], 200)
        broken = Path(council._panel_request_file('broken'))
        broken.write_bytes(b'{')
        result = council.delete_items([source], permanent=True, purge=False)
        self.assertTrue(result['partial'])
        self.assertIn(str(broken), result['errors'])
        self.assertEqual(result['record_ids'], [source])
        self.assertNotIn('removed text', Path(council._panel_request_file('clear')).read_text(encoding='utf-8'))

    def test_query_after_response_was_not_consumed_and_after_explicit_refusal(self):
        import http.client
        body = {'request_id': 'lost-response', 'target': 'claude', 'prompt': 'question'}
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            connection.request('POST', '/api/ask', json.dumps(body), {'X-Council': '1'})
            with connection.getresponse() as response:
                self.assertEqual(response.status, 200)
        finally:
            connection.close()
        receipt = self.lookup(body['request_id'])
        self.assertEqual(receipt['state'], 'done')
        self.assertEqual(self.post('/api/ask', body), (200, receipt['result']))
        council.spawn_runner.assert_called_once()
        invalid = {'request_id': 'refused', 'target': 'claude', 'prompt': ''}
        rejection = self.post('/api/ask', invalid)
        self.assertEqual(rejection[0], 400)
        self.assertEqual(self.lookup('refused')['state'], 'error')
        self.assertEqual(self.post('/api/ask', invalid), rejection)

    def test_shutdown_waits_for_owned_forwarding_to_be_revoked(self):
        rc = {'port': self.port, 'enabled': True, 'dns': 'fixture'}
        council.wjson(council.REMOTE_FILE, rc)
        # Tailscale 连着、同一台主机，但转发撤不下来：这时才不许退出（没连上的情况见 test_remote_forwarding）。
        online = patch.object(council, 'tailscale_status', return_value={'dns': 'fixture', 'owner': 'me', 'exe': 'fixture'})
        online.start()
        self.addCleanup(online.stop)
        with patch.object(council, '_suspend_remote', side_effect=council.CouncilError('not revoked')):
            self.assertEqual(self.post('/api/quit', {})[0], 400)
            with self.assertRaises(council.CouncilError):
                self.server.shutdown()
        self.assertTrue(council._panel_identity(council.rjson(council.SERVER_FILE)))
        checked = []
        def revoke(current):
            checked.append((current, council._panel_identity(council.rjson(council.SERVER_FILE))))
        with patch.object(council, '_suspend_remote', side_effect=revoke):
            self.quit()
        self.assertEqual(checked, [(rc, True)])

    def test_ask_bad_requests_are_400_and_create_nothing(self):
        bad = [{}, {'prompt': 'x'}, {'target': 'codex'}, {'target': 'codex', 'prompt': '   '}, {'target': 'codex', 'prompt': 5},
               {'target': 'codex', 'prompt': 'x' * 20001}, {'target': 7, 'prompt': 'x'}, {'target': 'nobody', 'prompt': 'x'},
               {'target': 'codex', 'prompt': 'x', 'ref': '..'}, {'target': 'codex', 'prompt': 'x', 'ref': '../a'},
               {'target': 'codex', 'prompt': 'x', 'ref': 5}, {'target': 'codex', 'prompt': 'x', 'web': 'false'}]
        for body in bad:
            code, r = self.post('/api/ask', body)
            self.assertEqual(code, 400, body)
            self.assertFalse(r['ok'])
            self.assertTrue(r['error'])
        self.assertEqual(list(self.records.iterdir()), [])
        council.spawn_runner.assert_not_called()
        self.assertEqual(self.post('/api/ask', {'target': 'codex', 'prompt': 'x' * 20000})[0], 200)
