import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from _integration import integration
from contextlib import contextmanager
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if sys.platform == 'win32':
    import 任务栏小窗 as widget

from test_seen import CouncilEnv


def legacy_receipt(by='panel'):
    return {'by': by, 't': widget.parse_time('2026-01-03 00:00:01')}


if sys.platform == 'win32':
    fake_unread = widget.council.is_unread  # 始终传入内存账本，与面板执行同一条规则。


@contextmanager
def preview_ready_child(child, errors):
    ready = queue.Queue()
    reader = threading.Thread(target=lambda: ready.put(child.stdout.readline()), daemon=True)
    reader.start()
    try:
        try:
            line = ready.get(timeout=12)
        except queue.Empty:
            raise AssertionError('preview never reported its port') from None
        if not line:
            raise AssertionError('preview closed stdout before reporting its port')
        yield json.loads(line)
    finally:
        failure = sys.exc_info()[1]
        try:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(5)
        except (OSError, subprocess.TimeoutExpired) as cleanup:
            if failure is None:
                failure = cleanup
                raise
            failure.add_note(f'preview cleanup: {cleanup}')
        finally:
            reader.join(2)
            if not reader.is_alive():
                child.stdout.close()
            if failure is not None:
                errors.seek(0)
                failure.add_note(f'preview exit {child.returncode}; stderr: {errors.read().decode("utf-8", "replace")}')


@unittest.skipUnless(sys.platform == 'win32', '任务栏小窗使用 Windows 系统库')
class TaskbarUnreadTests(unittest.TestCase):
    """已读：看过的结果不弹提示条，提示条中途被读了就淡出；未读点、副标题、单击跳转。"""

    def setUp(self):
        self.read_rule = widget.council.is_unread
        self.seen = {'v': 1, 'since': 1.0, 'ids': {}}
        self.marked = []
        for name, fn in (('read_seen', lambda: self.seen), ('is_unread', fake_unread),
                         ('mark_seen', lambda ids, by='panel': (self.marked.append((list(ids), by)), self.seen['ids'].update({i: legacy_receipt(by) for i in ids}))[1] or self.seen)):
            p = patch.object(widget.council._real(), name, fn)   # 打在真模块上：经代理 create=True 打补丁，还原时会把真模块的函数删掉
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(widget, 'PREVIEW', False)
        p.start()
        self.addCleanup(p.stop)
        self.bar = widget.Bar.__new__(widget.Bar)
        b = self.bar
        b.slot, b.mode, b.preview_until, b.hide_for_fullscreen = True, 'auto', 0, False
        b.tracked, b.seen_info, b.results, b.done_set, b.done_until, b.toast = {}, None, [], {}, 0.0, None
        b.press, b.idle_since = None, 0
        b.info = {}

    def job(self, name, state='done', engine='claude', **kw):
        return dict({'id': name, 'state': state, 'title': name, 'kind': 'ask', 'engines': [engine],
                     'finished': '2026-01-01 03:00:00' if state != 'running' else None}, **kw)

    def feed(self, now, *jobs):
        running = [j for j in jobs if j['state'] == 'running']
        outcomes = {j['id']: j for j in jobs if j['state'] != 'running'}
        S = {e: 'idle' for e in widget.ENGINES}
        self.bar.info = {'S': S, 'running': running, 'outcomes': outcomes, 'quota': {}, 'today': 3, 'agents': widget.ENGINES}
        return self.bar.wanted(now)

    def finish(self, now, job_id='a', seen_before=False):
        """一场会商从进行中走到结束（结束那一刻已读存储里有没有它由 seen_before 决定）。"""
        self.feed(now, self.job(job_id, 'running'))
        if seen_before:
            self.seen['ids'][job_id] = legacy_receipt('ai')
        return self.feed(now + 1, self.job(job_id))

    def test_a_result_already_seen_never_shows_a_toast(self):
        show, _ = self.finish(1000, seen_before=True)
        self.assertIsNone(self.bar.toast)
        self.assertFalse(show)
        self.assertEqual(self.bar.unread, ())

    def test_unseen_result_toasts_and_leaves_an_unread_dot(self):
        show, _ = self.finish(1000)
        self.assertTrue(show)
        self.assertEqual(self.bar.toast['id'], 'a')
        self.assertEqual([u['id'] for u in self.bar.unread], ['a'])
        self.assertEqual(self.bar.unread[0]['engine'], 'claude')

    def test_toast_fades_when_its_result_is_read_in_the_meantime(self):
        self.finish(1000)
        self.assertGreater(self.bar.toast['until'], 1002)
        self.assertGreater(self.bar.done_until, 1002)
        self.seen['ids']['a'] = legacy_receipt('panel')                       # 面板里打开了
        show, S = self.feed(1002, self.job('a'))
        self.assertLessEqual(self.bar.toast['until'], 1002)           # 提示条开始淡出
        self.assertEqual(self.bar.done_until, 0.0)                    # 笑脸和绿勾提前结束
        self.assertFalse(show)
        self.assertEqual(S['claude'], 'idle')
        self.assertEqual(self.bar.unread, ())

    def test_only_the_read_result_leaves_the_toast_when_there_are_several(self):
        self.feed(1000, self.job('a', 'running'), self.job('b', 'running', engine='codex'))
        self.feed(1001, self.job('a'), self.job('b', engine='codex'))
        self.assertIn('共 2 项', self.bar.toast['text'])
        until = self.bar.toast['until']
        self.seen['ids']['a'] = legacy_receipt('widget')
        self.feed(until - .01, self.job('a'), self.job('b', engine='codex'))
        self.assertEqual([j['id'] for j in self.bar.results], ['b'])
        self.assertNotIn('共', self.bar.toast['text'])
        self.assertAlmostEqual(self.bar.toast['until'], until - .01 + widget.TOAST_HOLD)
        self.assertEqual(self.bar.toast['engine'], 'codex')

    def test_reading_a_queued_reply_keeps_the_current_toast_deadline(self):
        self.feed(1000, self.job('a', 'running'), self.job('b', 'running'))
        self.feed(1001, self.job('a'), self.job('b'))
        until = self.bar.toast['until']
        self.seen['ids']['b'] = legacy_receipt('panel')
        self.feed(until - .01, self.job('a'), self.job('b'))
        self.assertEqual((self.bar.toast['id'], self.bar.toast['until']), ('a', until))

    def test_terminal_history_expires_without_replaying_old_results(self):
        def ended(jid, t):
            return self.job(jid, finished=time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t)))
        old = ended('old', 910)
        self.feed(1000, old)
        self.feed(1010)
        self.assertIn('old', self.bar.terminal_states)
        self.feed(1021)
        self.assertNotIn('old', self.bar.terminal_states)
        self.bar.update_results(dict(self.bar.info, data_error=True), 1100)
        self.assertEqual(self.bar.result_scan_at, 1021)
        self.feed(1101, old, ended('during-outage', 1080))
        self.assertEqual([j['id'] for j in self.bar.results], ['during-outage'])
        self.assertEqual(self.bar.result_scan_at, 1101)

    def test_nonfinite_quota_does_not_hide_valid_windows_or_break_next_poll(self):
        bad = json.loads('{"used":1e309,"five_hour":{"used":30}}')
        data = {'jobs': [], 'codex_quota': bad, 'claude_live': {'fetched_ts': 1000, 'five_hour': bad},
                'claude_quota': {'used_5h': -float('inf')}}
        with (patch.object(widget, 'read_panel_source', side_effect=[(data, False), ({'jobs': [], 'codex_quota': {'used': 21}}, False)]),
              patch.object(widget, 'read_live', return_value={})):
            self.bar.poll_data(1000)
            self.assertEqual(self.bar.info['quota']['codex'], 70)
            self.assertIsNone(self.bar.info['quota']['claude'])
            self.bar.poll_data(1001)
            self.assertEqual(self.bar.info['quota']['codex'], 79)
        self.assertIsNone(widget.quota_left(data, 3000)['claude'])

    def render_card_header(self, now):
        b, th = self.bar, widget.THEMES['dark']
        b.brush = None
        layout = {'card_sec': {'current': None, 'recent': [], 'timeline': ()}, 'hits': []}
        with (patch.object(widget, 'gdip', Mock()), patch.object(b, 'text') as text,
              patch.object(b, 'dot') as dot, patch.object(b, 'measure', return_value=22),
              patch.object(b, 'card_members', return_value=60)):
            b.card_content(layout, {}, th, now, 0, 0, 380, 1, 1, (0, 0))
        return [call.args[0] for call in text.call_args_list], [call.args[-1] for call in dot.call_args_list]

    def test_card_dot_matches_queued_and_disconnected_labels(self):
        th = widget.THEMES['dark']
        for failed, tone in ((False, 'ink2'), (True, 'bad')):
            self.bar.info = {'running': [self.job('q', 'queued')], 'data_error': failed}
            labels, dots = self.render_card_header(1000)
            self.assertIn(self.bar.card_status(self.bar.info['running'], 1000, th)[0], labels)
            self.assertEqual(dots, [th[tone]])

    def test_save_failure_is_visible_in_open_card_until_timeout(self):
        self.bar.card_on = True
        self.bar.info = {'running': []}
        with (patch.object(widget, 'save_prefs', side_effect=OSError),
              patch.object(widget.time, 'monotonic', return_value=1000)):
            self.bar.set_autohide(True)
        self.assertFalse(self.bar.autohide)
        message = widget.tr('save.autohide')
        self.assertIn(message, self.render_card_header(1001)[0])
        self.assertNotIn(message, self.render_card_header(1001 + widget.PREVIEW_HOLD)[0])

    def test_a_vanished_toast_is_not_revived_by_another_read(self):
        self.feed(1000, self.job('a', 'running'), self.job('b', 'running', engine='codex'))
        self.feed(1001, self.job('a'), self.job('b', engine='codex'))
        self.bar.toast = None
        self.seen['ids']['a'] = legacy_receipt('panel')
        self.feed(1010, self.job('a'), self.job('b', engine='codex'))
        self.assertIsNone(self.bar.toast)

    def test_unread_dot_goes_away_when_read_and_history_without_a_store_stays_quiet(self):
        self.feed(1000, self.job('a'), self.job('b', engine='codex'))
        self.assertEqual({u['id'] for u in self.bar.unread}, {'a', 'b'})
        self.seen['ids']['a'] = legacy_receipt('panel')
        self.feed(1001, self.job('a'), self.job('b', engine='codex'))
        self.assertEqual([u['id'] for u in self.bar.unread], ['b'])
        self.seen['since'] = None                                     # 已读存储还没建好：没有任何未读
        self.feed(1002, self.job('a'), self.job('b', engine='codex'))
        self.assertEqual(self.bar.unread, ())

    def test_unread_is_newest_first_and_dot_colour_follows_the_newest_replier(self):
        old = self.job('old', engine='claude', finished='2026-01-01 03:00:00')
        new = self.job('new', engine='codex', finished='2026-01-02 03:00:00')
        self.feed(1000, old, new)
        self.assertEqual([u['id'] for u in self.bar.unread], ['new', 'old'])
        self.assertEqual(self.bar.unread[0]['engine'], 'codex')

    def test_unread_does_not_keep_the_widget_visible_in_auto_mode(self):
        show, _ = self.feed(1000, self.job('a'))
        self.assertTrue(self.bar.unread)
        self.assertFalse(show)
        self.bar.mode = 'always'
        self.assertTrue(self.feed(1001, self.job('a'))[0])

    def test_always_mode_subtitle_counts_new_replies(self):
        self.bar.mode = 'always'
        self.feed(1000, self.job('a'), self.job('b'))
        title, sub = self.bar.summary(1000)
        self.assertEqual(sub, '2 条新回复')
        widget.set_lang('en')
        try:
            self.assertEqual(self.bar.summary(1000)[1], '2 new replies')
            self.feed(1001, self.job('a'))
            self.seen['ids']['a'] = legacy_receipt()
            self.feed(1002, self.job('a'))
            self.assertIn('sessions today', self.bar.summary(1002)[1])
            self.feed(1003, self.job('a'), self.job('c'))
            self.bar.dismiss()  # 两次采样之间结束的 c 会先显示结果，之后回到未读计数。
            self.assertEqual(self.bar.summary(1003)[1], '1 new reply')
        finally:
            widget.set_lang('zh')

    def test_click_opens_the_newest_unread_and_marks_it_read(self):
        to_user = lambda n: [{'id': n + ':1', 't': 999, 'k': 'answer', 'from': 'claude', 'to': 'user'}]
        self.feed(1000, self.job('old', finished='2026-01-01 03:00:00', flow=to_user('old')), self.job('new', finished='2026-01-02 03:00:00', flow=to_user('new')))
        self.assertEqual(self.bar.click_target(), '#job=new')
        self.assertEqual(self.marked, [])
        self.bar.mark_read(['new'])
        self.assertEqual(self.marked, [(['new'], 'widget')])
        self.assertEqual([u['id'] for u in self.bar.unread], ['old'])
        self.assertEqual(self.bar.click_target(), '#job=old')
        self.bar.mark_read(['old'])
        self.assertEqual(self.bar.click_target(), '#studio=1')        # 都读完了：回到打开工作室
        self.assertEqual(len(self.marked), 2)

    def test_click_while_a_job_runs_opens_the_running_job_not_the_unread(self):
        self.feed(1000, self.job('r', 'running'), self.job('a'))
        self.assertEqual(self.bar.click_target(), '#job=r')
        self.assertEqual(self.marked, [])
        self.assertEqual([u['id'] for u in self.bar.unread], ['a'])

    def test_toast_and_strip_open_their_painted_targets_and_wait_for_receipt(self):
        self.finish(time.time())
        self.feed(time.time() + 2, self.job('a'), self.job('b', 'running'))
        self.bar.L = {}
        self.bar.bind_targets(self.bar.L, time.time())
        self.assertEqual(self.bar.click_target('toast'), '#job=a')
        self.assertEqual(self.bar.click_target(), '#job=b')
        self.bar.info = dict(self.bar.info, running=[self.job('c', 'running')])
        self.assertEqual(self.bar.click_target(), '#job=b')
        with patch.object(widget.threading, 'Thread'):
            self.bar.open_panel(self.bar.click_target('toast'))
            self.bar.finish_panel_open(True)
        self.assertEqual(self.marked, [])
        with (patch.object(widget, 'read_panel_source', return_value=({}, False)),
              patch.object(self.bar, 'read_data', return_value=self.bar.info),
              patch.object(widget, 'read_live', return_value={})):
            self.bar.poll_data(time.time(), elapsed=time.monotonic())
            self.assertEqual(self.marked, [])
            self.seen['ids']['a'] = legacy_receipt('panel')
            self.bar.poll_data(time.time(), elapsed=time.monotonic())
        self.assertEqual(self.marked, [(['a'], 'widget')])
        self.assertEqual(self.bar.unread, ())

    def test_preview_never_writes_and_reads_the_u_flag(self):
        with patch.object(widget, 'PREVIEW', True):
            self.feed(1000, self.job('a', u=1, flow=[{'id': 'a:1', 't': 999, 'k': 'answer', 'from': 'claude', 'to': 'user'}]), self.job('b'))
            self.assertEqual([u['id'] for u in self.bar.unread], ['a'])
            self.assertEqual(self.bar.click_target(), '#job=a')
            self.assertEqual(self.marked, [])
            with (patch.object(widget, 'check_preview'), patch.object(widget, 'preview_request', return_value=b'{"ok":true,"confirmed":["a"]}') as remote):
                self.assertTrue(self.bar.mark_read(['a']))
                remote.assert_called_once_with('/api/seen', {'ids': ['a'], 'by': 'widget'})
            self.assertEqual(self.bar.unread, ())

    def test_preview_http_reads_legacy_data_and_shares_acknowledgements(self):
        from urllib.parse import unquote
        import 设计预览 as preview
        job = self.job('old-format', source='面板', flow=[
            {'id': 'old-format:1', 'k': 'ask', 'from': 'codex', 'to': 'claude', 't': 300},
            {'id': 'old-format:2', 'k': 'answer', 'from': 'claude', 'to': 'codex', 't': 310}])
        posts = []
        class Preview(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == '/api/preview':
                    body = json.dumps(preview.preview_identity())
                elif unquote(self.path) == '/面板数据.js':
                    body = 'window.COUNCIL_DATA=' + json.dumps({'jobs': [dict(job, u=1) if not posts else job]})
                elif self.path == '/api/live':
                    body = '{"jobs":{}}'
                else:
                    return self.send_error(404)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body.encode())

            def do_POST(self):
                posts.append((self.path, self.headers.get('Origin'), self.headers.get('X-Council'),
                              json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"ok":true}')

        with HTTPServer(('127.0.0.1', 0), Preview) as server, tempfile.TemporaryDirectory() as tmp:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                legacy = Path(tmp, '面板数据.js')
                legacy.write_text('window.COUNCIL_DATA=' + json.dumps({'jobs': [job]}), encoding='utf-8')
                with (patch.dict(os.environ, COUNCIL_PREVIEW_PORT=str(server.server_port)),
                      patch.object(widget, 'PREVIEW', True), patch.object(preview, 'LIVE', Path(tmp)),
                      patch.object(widget, 'preview_session', return_value=(os.getpid(), 'fixture-start')),
                      patch.object(widget, 'DATA_FILE', str(legacy))):
                    self.bar.poll_data(1000)
                    self.assertEqual([j['id'] for j in self.bar.unread_now(1000, True)], ['old-format'])
                    def panel_opens(url):
                        self.assertTrue(url.endswith('#job=old-format&src=click'))
                        widget.preview_request('/api/seen', {'ids': ['old-format'], 'by': 'panel'})
                    with patch.object(widget.time, 'time', return_value=1001):
                        with patch.object(widget.threading, 'Thread'):
                            self.bar.open_panel('#job=old-format', clicked=True)
                        with patch.object(os, 'startfile', side_effect=panel_opens):
                            self.bar.finish_preview_open(True)
                        self.bar.poll_data(1001)
                    self.assertEqual(posts, [('/api/seen', None, '1', {'ids': ['old-format'], 'by': by})
                                             for by in ('panel', 'widget')])
                    self.assertNotIn('u', self.bar.info['outcomes']['old-format'])
                    self.assertNotIn('old-format', self.bar.info['live'])
                    self.bar.await_receipt('old-format')
                    self.assertFalse(self.bar.opened_results)
                    previous = self.bar.info
                    with patch.object(widget, 'check_preview', side_effect=ConnectionRefusedError):
                        for at in (1002, 1002.5, 1003):
                            self.bar.poll_data(at)
                    self.assertTrue(self.bar.info['data_error'])
                    self.assertIs(self.bar.info['outcomes'], previous['outcomes'])
                    self.assertEqual(self.bar.info['read_at'], 1001)
                    # 相同版本 / 目录的服务重启后，内存账本会重新给出未读。
                    posts.clear()
                    self.bar.poll_data(1003)
                    self.assertEqual([j['id'] for j in self.bar.unread_now(1003, True)], ['old-format'])
                    # 已经打开的面板直接交付结果；没有小窗导航请求。
                    self.assertEqual(self.bar.info['preview_session'][0], os.getpid())
                    widget.preview_request('/api/seen', {'ids': ['old-format'], 'by': 'panel'})
                    self.bar.poll_data(1004)
                    self.assertNotIn('old-format', self.bar.info['live'])
                    posts.clear()
                    self.bar.poll_data(1005)
                    widget.preview_request('/api/seen', {'ids': ['old-format'], 'by': 'panel'})
                    with patch.object(widget, 'preview_session', return_value=(os.getpid(), 'next-start')):
                        self.bar.poll_data(1006)
                    self.assertNotIn('old-format', self.bar.info['live'])
            finally:
                server.shutdown()
                thread.join()

    def test_only_native_receipt_triggers_one_stamp_after_panel_read(self):
        answer = dict(id='j:2', k='answer', t=998, to='codex', **{'from': 'claude'})
        native = dict(answer, id='j:3', k='fetched', t=1000)
        job = self.job('j', flow=[answer])
        self.bar.info = {'outcomes': {'j': dict(job, u=1)}, 'preview_session': (10, 20)}
        activity, flights = widget.LiveActivity(), widget.FlightQueue()
        def poll(summary, now):
            info = {'preview_session': (10, 20), 'running': [], 'outcomes': {'j': summary},
                    'live': {'j': {'flow': [answer]}}}
            self.bar.poll_receipts(info, True, now)
            widget.merge_live_roles(info, now)
            self.bar.info = info
            events = activity.update(info['live'], [], now)
            for event in events:
                flights.push(event, now)
            return events
        events = poll(job, 1001)
        self.assertEqual([f['id'] for f in events], ['j:2'])
        self.assertEqual(poll(dict(job, flow=[answer, native]), 1002), [native])
        self.assertEqual(activity.rows['j'][-1], (1000, 'fetched', 'codex', None, ''))
        self.assertEqual(poll(job, 1003), [])
        activity.update({}, [], 1004)
        poll(job, 1005)
        self.assertEqual([e['event']['id'] for e in flights.pending], ['j:3'])

    @integration
    def test_open_panel_identifies_and_reuses_a_separate_preview_process(self):
        from importlib.util import module_from_spec, spec_from_file_location
        from shutil import copyfile
        self.bar.info = {'outcomes': {}}
        self.bar.hwnd = 123
        messages = queue.Queue()
        with (tempfile.TemporaryDirectory() as root, patch.object(widget, 'PREVIEW', True),
              patch.dict(os.environ, COUNCIL_LIVE_HOME=root),
              patch.object(os, 'startfile') as browser,
              patch.object(widget.u32, 'PostMessageW', side_effect=lambda *m: messages.put(m))):
            # 父、子均从私有副本加载同一版本；其他工作目录里的编辑不影响身份比较。
            source = Path(root, 'source')
            source.mkdir()
            for name in ('设计预览.py', 'council.py'):
                copyfile(Path(widget.__file__).with_name(name), source / name)
            # 设计预览用 council.HOME 当根目录：父进程也要从私有副本加载 council，否则身份里的路径是真实工作区，和子进程对不上。
            council_spec = spec_from_file_location('council', source / 'council.py')
            private_council = module_from_spec(council_spec)
            self.enterContext(patch.dict(sys.modules, {'council': private_council}))
            council_spec.loader.exec_module(private_council)
            spec = spec_from_file_location('设计预览', source / '设计预览.py')
            preview = module_from_spec(spec)
            spec.loader.exec_module(preview)
            self.enterContext(patch.dict(sys.modules, {'设计预览': preview}))
            script = ("import json, 设计预览 as p; s = p.create_server(0); "
                      "print(json.dumps([s.server_port, p.preview_identity()]), flush=True); s.serve_forever()")
            with tempfile.TemporaryFile() as errors, preview_ready_child(
                    subprocess.Popen([sys.executable, '-B', '-X', 'utf8', '-c', script], stdout=subprocess.PIPE,
                                     stderr=errors, cwd=source, creationflags=subprocess.CREATE_NO_WINDOW), errors
            ) as (port, identity):
                self.assertEqual(identity, preview.preview_identity())
                with patch.dict(os.environ, COUNCIL_PREVIEW_PORT=str(port)), patch.object(widget.subprocess, 'Popen') as launch:
                    self.bar.open_panel('#job=one')
                    self.bar.open_panel('#job=two')
                    message = messages.get(timeout=12)
                    self.assertEqual(message, (123, widget.WM_PREVIEW_READY, 1, 0))
                    browser.assert_not_called()
                    self.bar.wndproc(*message)
                    launch.assert_not_called()
                    urls = [call.args[0] for call in browser.call_args_list]
                    self.assertEqual([url.split('#')[-1] for url in urls], ['job=one', 'job=two'])
                    self.assertTrue(all(url.startswith(f'http://127.0.0.1:{port}/') for url in urls))
                    with patch.object(preview, 'PREVIEW_VERSION', 'different'), self.assertRaises(ValueError):
                        widget.check_preview()
                    with patch.object(preview, 'LIVE', Path(root) / 'other'):
                        self.bar.open_panel('#job=three')
                        self.bar.wndproc(*messages.get(timeout=12))
                    self.assertEqual(browser.call_count, 2)
                    self.assertEqual(self.bar.toast['status'], '面板未打开')

    def test_slow_preview_cleanup_reaps_child_and_preserves_first_assertion(self):
        from io import BytesIO
        child = Mock(stdout=BytesIO(b'[10000, {}]'), returncode=9)
        child.poll.return_value = None
        child.wait.side_effect = [subprocess.TimeoutExpired('preview', 5), 9]
        with self.assertRaisesRegex(AssertionError, 'original assertion') as raised:
            with preview_ready_child(child, BytesIO(b'fixture stderr')):
                self.fail('original assertion')
        child.terminate.assert_called_once_with()
        child.kill.assert_called_once_with()
        self.assertEqual(child.wait.call_count, 2)
        self.assertIn('preview exit 9; stderr: fixture stderr', raised.exception.__notes__)

    def test_cold_start_recovers_old_delivery_beyond_panel_limit_via_preview_http(self):
        import 设计预览 as preview
        old = self.job('archived')
        event = dict(id='archived:1', k='answer', t=100, **{'from': 'claude', 'to': 'user'})
        shown = [self.job(f'shown-{i}') for i in range(300)]
        with tempfile.TemporaryDirectory() as root, patch.object(preview, 'LIVE', Path(root)), patch.object(widget, 'PREVIEW', True):
            path = Path(root)
            (path / '面板数据.js').write_text('window.COUNCIL_DATA=' + json.dumps({'records_total': 301, 'jobs': shown}), encoding='utf-8')
            (path / '面板索引.js').write_text('window.COUNCIL_INDEX=' + json.dumps({'records': [*shown, old]}), encoding='utf-8')
            folder = path / '会商记录' / 'archived'
            folder.mkdir(parents=True)
            (folder / 'view.js').write_text('(window.COUNCIL_VIEW = window.COUNCIL_VIEW || {})["archived"] = ' +
                                            json.dumps(dict(old, flow=[event])) + ';', encoding='utf-8')
            ledger = {'since': 1, 'ids': {j['id']: legacy_receipt() for j in shown}}
            with (patch.object(preview, 'seen_memory', return_value=ledger),
                  patch.object(widget.council._real(), 'is_unread', self.read_rule), preview.create_server(0) as server):
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    with (patch.dict(os.environ, COUNCIL_PREVIEW_PORT=str(server.server_port)),
                          patch.object(widget, 'preview_session', return_value=(1, 2)),
                          patch.object(widget, 'record_json', side_effect=AssertionError),
                          patch.object(widget, 'read_live', return_value={}),
                          patch.object(widget, 'preview_request', wraps=widget.preview_request) as request):
                        for clock in (5000, 5008):
                            self.bar.poll_data(clock)
                            self.feed_from_snapshot(clock)
                            self.assertEqual(self.bar.user_unread_ids(), ('archived',))
                        self.assertEqual(sum(c.args[0].endswith('/view.js') for c in request.call_args_list), 1)
                        self.bar.L = {}
                        self.bar.bind_targets(self.bar.L, 5008)
                        self.assertEqual(self.bar.pointer_action('envelope'), ('open', '#job=archived'))
                finally:
                    server.shutdown()
                    thread.join()

    def feed_from_snapshot(self, now):
        self.assertFalse(self.bar.info.get('data_error'))
        self.assertTrue(self.bar.wanted(now)[0])

    def test_cold_start_reads_compact_delivery_and_legacy_status_once_per_version(self):
        event = dict(id='one:1', k='answer', t=100, **{'from': 'claude', 'to': 'user'})
        old = self.job('one', u=1)
        stable = self.job('two', u=1, delivery=dict(event, id='two:2'))
        data = {'jobs': [stable], 'unread_jobs': [old]}
        with (patch.object(widget, 'read_panel_source', return_value=(data, False)),
              patch.object(widget, 'read_live', return_value={}),
              patch.object(widget, 'record_json', return_value={'state': 'done', 'flow': [event]}) as status):
            for clock in (8000, 8008):
                self.bar.poll_data(clock)
                self.feed_from_snapshot(clock)
            self.assertEqual(set(self.bar.user_unread_ids()), {'one', 'two'})
            status.assert_called_once_with('one', 'status.json')

    def test_301st_record_reuses_local_index_but_rechecks_membership_replacement_and_failure(self):
        with tempfile.TemporaryDirectory() as root:
            data, index = Path(root, '面板数据.js'), Path(root, '面板索引.js')
            listed = [self.job(str(i)) for i in range(300)]
            archived = dict(self.job('archived', 'running'), stale_reason='exited', u=1)
            def publish(jobs):
                data.write_text('data=' + json.dumps(dict(jobs=jobs, records_total=301)), encoding='utf8')
            def replace_index(rows):
                temp = index.with_suffix('.tmp')
                temp.write_text('index=' + json.dumps(dict(records=rows)), encoding='utf8')
                temp.replace(index)
            publish(listed)
            replace_index([*listed, archived])
            with patch.object(widget, 'DATA_FILE', str(data)), patch.object(widget, 'unread_index_rows', wraps=widget.unread_index_rows) as parse:
                for _ in range(10):
                    row, = widget.read_panel_source()[0]['unread_jobs']
                    self.assertEqual((row['id'], row['state']), ('archived', 'interrupted'))
                self.assertEqual(parse.call_count, 1)
                publish([archived, *listed[1:]])
                self.assertEqual(widget.read_panel_source()[0]['unread_jobs'], [])
                self.assertEqual(parse.call_count, 1)
                replace_index([dict(archived, id='new')])
                self.assertEqual(widget.read_panel_source()[0]['unread_jobs'][0]['id'], 'new')
                self.assertEqual(parse.call_count, 2)
                index.write_text('index={')
                partial = widget.read_panel_source()[0]
                self.assertEqual(partial['unread_jobs'][0]['id'], 'new')  # 索引暂时损坏，保留上次有效的补充行
                self.assertTrue(partial['_index_retry'])
                replace_index([dict(archived, id='recovered')])
                self.assertEqual(widget.read_panel_source()[0]['unread_jobs'][0]['id'], 'recovered')

    def test_preview_reuses_unchanged_index_and_observes_acknowledgement(self):
        data = b'data={"jobs":[],"records_total":301}'
        index = {'records': [self.job('archived-http', 'error', u=1)]}
        def fetch(path):
            return data if path == '/面板数据.js' else ('index=' + json.dumps(index)).encode()
        with (patch.object(widget, 'PREVIEW', True), patch.object(widget, 'check_preview'),
              patch.object(widget, 'preview_request', side_effect=fetch),
              patch.object(widget, 'unread_index_rows', wraps=widget.unread_index_rows) as parse):
            for _ in range(10):
                self.assertEqual(widget.read_panel_source()[0]['unread_jobs'], index['records'])
            self.assertEqual(parse.call_count, 1)
            index['records'][0]['u'] = 0
            self.assertEqual(widget.read_panel_source()[0]['unread_jobs'], [])
            self.assertEqual(parse.call_count, 2)

    def test_other_unread_keeps_avatar_coordinates_through_toast_and_reply_flight(self):
        b = self.bar
        b.size, b.mode = 100, 'always'
        b.info = dict(S={}, running=[], outcomes={}, wins={})
        slot = dict(work=(0, 0, 1440, 850), left=150, right=850, top=850, h=48, y=.5, scale=1.5)
        for edge in ('right', 'bottom', None):
            with self.subTest(edge=edge):
                b.reset_motion()
                b.toast = None
                b.unread = (dict(id='older', to_user=True),)
                def layout():
                    return b.layout(dict(slot, edge=edge), 1000, {}, with_card=False)
                before = layout()
                b.unread += (dict(id='new', to_user=True),)
                b.toast = dict(id='new', engine='claude', state='done', text='ok', until=1004)
                b.flights.active = {('claude','codex'): {'mode':'flight'}}
                for until, alpha in ((1004, 0), (1004, .5), (1004, 1), (999, .5), (999, 0)):
                    b.toast.update(until=until)
                    b.toast_a = alpha
                    frame = layout()
                    self.assertEqual((frame['pill'], frame['cells'], frame['envelope']),
                                     (before['pill'], before['cells'], before['envelope']))
                    if alpha:
                        layers = b.visible_layers(frame)
                        self.assertGreater(layers.index('flights'), layers.index('toast'))
                b.unread = (dict(id='new', to_user=True),)
                b.toast.update(until=1004)
                self.assertNotIn('envelope', layout())
                b.toast = None
                self.assertIn('envelope', layout())

    def test_error_and_interruption_stay_in_auto_mail_after_hold_until_their_own_receipts(self):
        b = self.bar
        states = [self.job('broken', 'error'), self.job('stopped', 'interrupted'),
                  self.job('ai', flow=[dict(id='ai:1', k='answer', t=1000, **{'from': 'claude', 'to': 'codex'})])]
        self.feed(999, *(self.job(j['id'], 'running') for j in states))
        self.feed(1000, *states)
        b.size, b.toast, b.notice_queue = 100, None, []
        show, S = self.feed(1000 + widget.DONE_HOLD + 100, *states)
        self.assertTrue(show)
        self.assertEqual(set(b.user_unread_ids()), {'broken', 'stopped'})
        L = b.layout(dict(edge='right', y=.5, scale=1, work=(0, 0, 1000, 700)), 1300, S, with_card=False)
        self.assertTrue(L['only_mail'] and L['mail_alert'])
        self.assertEqual(L['mail_count'], 2)
        b.gfx = b.pen = None
        with (patch.object(widget, 'gdip'), patch.object(b, 'fill_round'), patch.object(b, 'stroke_round'),
              patch.object(b, 'pen_style'), patch.object(b, 'glyph') as glyph, patch.object(b, 'text') as text):
            b.draw_envelope(L, widget.THEMES['light'], 0, 0)
            self.assertEqual((glyph.call_args.args[0], text.call_args.args[0]), ('!', '2'))
        self.seen['ids']['broken'] = legacy_receipt('panel')
        self.assertTrue(self.feed(1400, *states)[0])
        self.assertEqual(b.user_unread_ids(), ('stopped',))
        self.assertTrue(b.mark_read(['stopped']))
        self.assertFalse(self.feed(1500, *states)[0])

    def test_idle_frames_and_identical_snapshots_do_not_rescan_unread_history(self):
        jobs = [self.job(str(i)) for i in range(300)]
        ledger = self.seen
        with patch.object(widget.council._real(), 'is_unread', wraps=fake_unread) as judge:
            self.feed(1000, *jobs)
            for tick in range(1001, 1011):
                self.bar.wanted(tick)
            self.feed(1011, *(dict(j) for j in jobs))
            self.assertEqual(judge.call_count, 300)
            ledger['ids']['0'] = legacy_receipt()
            self.bar.wanted(1012)
            self.assertEqual(judge.call_count, 600)
            self.assertNotIn('0', {j['id'] for j in self.bar.unread})

    def test_read_partial_failure_gets_new_envelope_toast_and_waits_for_its_own_receipt(self):
        old = self.job('retry', 'error', finished='2026-01-01 00:00:00')
        new = self.job('retry', finished='2026-01-01 01:00:00', flow=[
            dict(id='retry:3', k='answer', t=999, **{'from': 'claude', 'to': 'user'})])
        self.feed(1000, old)
        self.bar.mark_read(['retry'])
        self.seen['ids']['retry'] = {'t': widget.parse_time(old['finished']) + 1}
        self.bar.await_receipt('retry')
        self.feed(1001, self.job('retry', 'running'))
        self.feed(1002, new)
        self.assertEqual(self.bar.user_unread_ids(), ('retry',))
        self.assertEqual((self.bar.toast['id'], self.bar.toast['state']), ('retry', 'done'))
        self.bar.poll_receipts(self.bar.info, False, time.monotonic())
        self.assertFalse(self.bar.opened_results)
        self.assertEqual(len(self.marked), 1)

    def test_same_second_retry_requires_its_own_receipt_and_ignores_timestamp_edits(self):
        failed = self.job('retry', 'error', result_version='attempt-1')
        done = self.job('retry', 'done', result_version='attempt-2')
        self.seen['ids']['retry'] = {'t': widget.parse_time(done['finished']) + .8}
        self.feed(1000, failed)
        self.feed(1001, done)
        self.assertEqual(self.bar.toast['id'], 'retry')
        self.assertEqual([j['id'] for j in self.bar.unread], ['retry'])
        self.assertFalse(self.bar.mark_read(['retry']))  # 模拟的旧后端不接受 versions。
        self.assertEqual(self.marked, [])
        with patch.object(widget.council._real(), 'mark_seen', return_value=self.seen) as submit:
            self.assertFalse(self.bar.mark_read(['retry']))  # 接受参数但只返回旧回执。
            self.seen['ids']['retry']['version'] = 'attempt-1'
            self.assertFalse(self.bar.mark_read(['retry']))
            self.seen['ids']['retry']['version'] = 'attempt-2'
            self.assertTrue(self.bar.mark_read(['retry']))
            submit.assert_called_with(['retry'], 'widget', versions={'retry': 'attempt-2'})
        self.assertEqual(self.bar.unread, ())
        self.assertEqual(widget.result_version(done), widget.result_version(dict(done, finished=None, updated='resampled')))

    def test_preview_submits_only_known_versions_and_keeps_later_generation_unread(self):
        legacy = self.job('legacy', u=1)
        old = self.job('retry', u=1, result_version='old')
        new = dict(old, result_version='new')
        with patch.object(widget, 'PREVIEW', True), patch.object(widget, 'check_preview'):
            self.feed(1000, legacy, old)
            def answer(path, payload):
                self.assertEqual((path, payload), ('/api/seen', {'ids': ['legacy', 'retry'], 'by': 'widget',
                                                                  'versions': {'retry': 'old'}}))
                self.feed(1001, legacy, new)
                return b'{"ok":true,"confirmed":["legacy","retry"]}'
            with patch.object(widget, 'preview_request', side_effect=answer):
                self.assertTrue(self.bar.mark_read(['legacy', 'retry']))
            self.assertEqual([row['id'] for row in self.bar.unread], ['retry'])

    def test_failed_receipt_and_partial_preview_ack_only_hide_confirmed_versions(self):
        a, b = self.job('a', u=1), self.job('b', u=1)
        self.feed(1000, a, b)
        with patch.object(widget.council._real(), 'mark_seen', return_value=self.seen):
            self.assertFalse(self.bar.mark_read(['a']))
            self.assertEqual(len(self.bar.unread), 2)
        with (patch.object(widget, 'PREVIEW', True), patch.object(widget, 'check_preview'),
              patch.object(widget, 'preview_request', return_value=b'{"ok":true,"confirmed":["b"]}')):
            self.assertFalse(self.bar.mark_read(['a', 'b']))
            self.assertEqual([j['id'] for j in self.bar.unread], ['a'])

    def test_native_read_all_batches_and_retries_only_unconfirmed_versions(self):
        ids = [f'job-{i}' for i in range(5001)]
        jobs = {rid: self.job(rid, result_version='v1') for rid in ids}
        self.bar.info = {'outcomes': jobs}
        calls = []
        def acknowledge(batch, by, versions):
            calls.append(list(batch))
            for rid in batch[:5000]:
                if len(calls) != 1 or rid != ids[99]:
                    self.seen['ids'][rid] = {'version': versions[rid], 'by': by}
            return self.seen
        with patch.object(widget.council._real(), 'mark_seen', side_effect=acknowledge), patch.object(self.bar, 'unread_now'):
            self.assertFalse(self.bar.mark_read(ids))
            self.assertEqual(set(self.seen['ids']), set(ids) - {ids[99]})
            before = len(calls)
            self.assertTrue(self.bar.mark_read(ids))
            self.assertEqual(calls[before:], [[ids[99]]])
            jobs[ids[99]]['result_version'] = 'v2'
            self.assertTrue(self.bar.mark_read(ids))
            self.assertEqual(self.seen['ids'][ids[99]]['version'], 'v2')

    def test_rollback_does_not_keep_evicted_terminal_ids_or_stall_debounce(self):
        ended = self.job('old')
        self.bar.info = dict(S={}, running=[], outcomes={'old': ended}, read_at=5000)
        self.bar.wanted(100)
        self.bar.info = dict(S={}, running=[], outcomes={}, read_at=200)
        self.bar.wanted(110)
        self.bar.info = dict(S={}, running=[], outcomes={}, read_at=150)
        self.bar.wanted(121)
        self.assertNotIn('old', self.bar.terminal_states)
        self.assertEqual(self.bar.result_scan_at, 150)
        self.feed(122, ended)
        self.assertEqual(len(self.bar.unread), 1)
        self.seen['ids']['old'] = legacy_receipt()
        self.bar.wanted(123)
        self.assertFalse(self.bar.unread)

    def test_envelope_requires_an_explicit_delivery_and_survives_live_expiry(self):
        def event(jid, kind, to, t=990):
            return {'id': f'{jid}:{t}', 'k': kind, 'from': 'claude', 'to': to, 't': t}
        user = self.job('user-one', flow=[event('user-one', 'answer', 'user')])
        ai = self.job('ai', flow=[event('ai', 'answer', 'codex')])
        mixed = self.job('mixed', flow=[event('mixed', 'answer', 'user'), event('mixed', 'answer', 'codex', 995)])
        verify = self.job('check', flow=[event('check', 'verify', 'user')])
        show, _ = self.feed(1000, user, ai, mixed, verify, self.job('legacy'))
        self.assertTrue(show)
        self.assertEqual(self.bar.user_unread_ids(), ('user-one',))
        self.assertTrue(self.feed(5000, dict(user, flow=[]), ai)[0])
        self.bar.hide_for_fullscreen = True
        self.assertFalse(self.feed(5001, user, ai)[0])
        self.bar.reset_motion()
        self.bar.visible, self.bar.hwnd = False, None
        with patch.object(self.bar, 'quit_soon') as quit_soon:
            self.bar.paint(5002 + widget.IDLE_EXIT)
            quit_soon.assert_not_called()
        self.bar.hide_for_fullscreen, self.bar.mode = False, 'off'
        self.assertFalse(self.feed(5003 + widget.IDLE_EXIT, user, ai)[0])
        self.bar.mode = 'auto'
        self.seen['ids']['user-one'] = legacy_receipt('panel')
        self.assertFalse(self.feed(5004 + widget.IDLE_EXIT, user, ai)[0])
        self.assertEqual(self.bar.user_unread_ids(), ())

    def test_envelope_hit_and_hover_use_the_actual_taskbar_and_tucked_positions(self):
        b = self.bar
        b.size, b.unread = 100, ({'id': 'a', 'to_user': True},)
        b.info = {'running': [], 'S': {}, 'outcomes': {}, 'quota': {}}
        b.autohide, b.zone = True, 'envelope'
        taskbar = dict(work=(0, 0, 900, 600), scale=1., top=600, left=300, right=850, h=48)
        for edge in (None, *widget.EDGES):
            b.hide_k = float(bool(edge))
            b.L = b.layout(dict(taskbar, edge=edge), 1000, {}, with_card=False)
            x, y, w, h = b.L['envelope']
            self.assertEqual(b.hit((x+w/2, y+h/2)), 'envelope')
            self.assertEqual(b.L['hint_lines'], [widget.tr('unread.review', n=1)])
            if edge:
                bx, by, bw, bh = b.L['bar_hit']
                self.assertLessEqual(w if edge in ('left','right') else h, 14)
                self.assertTrue(bx <= x and by <= y and x+w <= bx+bw and y+h <= by+bh)
            else:
                self.assertTrue(b.L['only_mail'])
                self.assertNotIn('strip', b.visible_layers(b.L))

    def test_hovered_toast_pins_id_and_title_until_pointer_leaves(self):
        a = self.job('a', title='第一项完整标题')
        b = self.job('b', 'error')
        self.feed(1000, self.job('a','running'), self.job('b','running'))
        self.feed(1001, a, self.job('b','running'))
        self.bar.zone = 'toast'
        self.feed(1010, a, b)
        self.assertEqual((self.bar.toast['id'], self.bar.toast['title']), ('a', a['title']))
        self.seen['ids']['a'] = legacy_receipt()
        self.feed(1011, a, b)
        self.assertEqual(self.bar.toast['id'], 'a')
        self.bar.zone = None
        self.feed(1012, a, b)
        self.assertEqual(self.bar.toast['id'], 'b')

    def test_notice_waits_for_reading_layer_then_starts_its_full_hold(self):
        self.feed(1000, self.job('a','running'))
        self.bar.card_on = True
        self.feed(1001, self.job('a'))
        self.assertTrue(self.bar.toast['deferred'])
        self.assertTrue(self.feed(1300, self.job('a'))[0])
        self.bar.card_on = False
        self.feed(1301, self.job('a'))
        self.assertFalse(self.bar.toast['deferred'])
        self.assertEqual(self.bar.toast['until'], 1301 + widget.TOAST_HOLD)
        self.bar.zone = 'peek'
        self.feed(1302, self.job('a'), self.job('b','running'))
        self.feed(1303, self.job('a'), self.job('b','error'))
        self.seen['ids'].update(a=legacy_receipt(), b=legacy_receipt())
        self.bar.zone = None
        self.feed(1304, self.job('a'), self.job('b','error'))
        self.assertFalse(self.bar.results)
        self.assertLessEqual(self.bar.toast['until'], 1304)

    def test_result_width_full_hover_title_and_targetless_feedback(self):
        b = self.bar
        b.size, b.toast_a = 100, 1.
        title = '完整题目第' * 24 + '最后几个字'
        self.feed(1000, self.job('a', 'running'))
        self.feed(1001, self.job('a', title=title, thread='同一话题'))
        b.zone = 'toast'
        slot = dict(work=(0, 0, 244, 460), edge='right', y=.5, scale=1)
        L = b.layout(slot, 1002, {}, with_card=False)
        self.assertEqual(L['toast_parts'][1], title)
        self.assertLess(L['toast_parts'][2], b.measure(title, widget.PEEK_FONT))
        self.assertGreaterEqual(L['toast'][1][0], 0)
        self.assertEqual(''.join(L['hint_lines'][:-1]), title)
        self.assertEqual(L['hint_lines'][-1], widget.result_word('done'))
        b.unread, b.toast_a = ({'id': 'a', 'to_user': True},), 0.
        self.assertNotIn('envelope', b.layout(slot, 1002, {}, with_card=False))
        b.toast_a = 1.
        b.show_feedback('save.position')
        L = b.layout(slot, 1003, {}, with_card=False)
        self.assertEqual(L['toast_parts'][1], widget.tr('save.position'))
        with (patch.object(widget, 'gdip', Mock()), patch.object(b, 'text') as text_draw,
              patch.object(b, 'status_mark'), patch.object(b, 'chevron') as arrow,
              patch.object(b, 'shadow'), patch.object(b, 'fill_round'), patch.object(b, 'stroke_round')):
            b.draw_toast(L, widget.THEMES['light'], 0, 0)
        self.assertEqual([c.args[0] for c in text_draw.call_args_list], [widget.tr('save.position')])
        arrow.assert_not_called()

    def test_hit_uses_painted_layer_priority_and_ignores_flight(self):
        b = self.bar
        rect = (0, 0, 50, 25)
        b.L = {'card': rect, 'hits': [(rect, ('open', '#job=a'))], 'toast': (rect, rect), 'across': True,
               'inward': (0, -1), 'sc': 1, 'peek': (rect, rect), 'pill': rect, 'rows': [rect]}
        b.flights = Mock(active={'flight': True})
        b.card = b.peek_a = b.toast_a = 1
        self.assertEqual(b.visible_layers(b.L)[-1], 'card')
        self.assertEqual(b.hit((15,10)), 'card:0')
        b.card = 0
        self.assertEqual(b.hit((15,10)), 'peek')
        b.peek_a = 0
        self.assertEqual(b.hit((15,10)), 'toast')
        self.assertIsNone(b.hit((51,10)))

    def test_missing_council_interface_means_no_unread(self):
        with patch.object(widget.council, 'read_seen', None):
            self.feed(1000, self.job('a'))
            self.assertEqual(self.bar.unread, ())
            self.assertEqual(self.bar.click_target(), '#studio=1')


@unittest.skipUnless(sys.platform == 'win32', 'Windows 原生小窗')
class WidgetReceiptIntegrationTests(CouncilEnv, unittest.TestCase):
    def test_read_partial_debate_then_retry_and_read_again_on_disk(self):
        self.setUpEnv()
        backend = widget.council._real()
        self.enterContext(patch.multiple(backend, HOME=str(self.root), PANEL_STATE=str(self.root / 'panel-state.json')))
        self.enterContext(patch.multiple(widget, PREVIEW=False, REC_DIR=str(self.records), DATA_FILE=backend.PANEL_DATA))
        self.write_seen(1.0)
        finished = backend.now()
        rid = self.record('same-second-retry', finished=finished, state='running', kind='debate')
        directory = str(self.records / rid)
        bar = widget.Bar.__new__(widget.Bar)
        bar.info = {'outcomes': {}}

        def poll():
            backend.write_panel()
            bar.poll_data(time.time(), elapsed=time.monotonic())
            self.assertFalse(bar.info.get('data_error'))
            bar.unread_now(time.monotonic(), force=True)
            return bar.info['outcomes'][rid]

        event = dict(id=rid + ':1', k='error', t=time.time(), **{'from': 'claude', 'to': 'user'})
        backend.set_status(directory, publish=False, state='error', partial_round=1, finished=finished, flow=[event])
        first = poll()
        self.assertEqual(bar.user_unread_ids(), (rid,))
        bar.await_receipt(rid)
        backend.mark_seen([rid], 'panel', versions={rid: first['result_version']})
        poll()
        self.assertFalse(bar.user_unread_ids())
        self.assertFalse(bar.opened_results)

        backend.set_status(directory, publish=False, state='running', finished=None)
        event = dict(event, id=rid + ':2', k='statement')
        backend.set_status(directory, publish=False, state='done', partial_round=None, finished=finished, flow=[event])
        second = poll()
        self.assertEqual(second['finished'], first['finished'])
        self.assertNotEqual(second['result_version'], first['result_version'])
        self.assertEqual(bar.user_unread_ids(), (rid,))
        bar.await_receipt(rid)
        backend.mark_seen([rid], 'panel', versions={rid: first['result_version']})
        poll()
        self.assertEqual(bar.user_unread_ids(), (rid,))
        backend.mark_seen([rid], 'panel', versions={rid: second['result_version']})
        poll()
        self.assertFalse(bar.user_unread_ids())
        self.assertFalse(bar.opened_results)
        receipt = json.loads(self.seen_file.read_text(encoding='utf-8'))['ids'][rid]
        self.assertEqual((receipt['by'], receipt['version']), ('panel', second['result_version']))

    def test_only_migrated_terminal_version_accepts_a_timestamp_only_receipt(self):
        backend = widget.council._real()
        job = dict(id='legacy', state='done', finished='2026-01-01 03:00:00')
        seen = {'since': 1, 'ids': {'legacy': legacy_receipt()}}
        migrated = dict(job, result_version=backend.result_version(job))
        self.assertFalse(backend.is_unread(migrated, seen))
        with patch.object(backend, 'receipt_matches', wraps=backend.receipt_matches) as match:
            self.assertTrue(widget.has_receipt(migrated, seen))
            match.assert_called_once_with(migrated, seen['ids']['legacy'])
        self.assertFalse(widget.has_receipt(dict(migrated, result_version='another-attempt'), seen))
        seen['ids']['legacy'] = {}
        self.assertTrue(backend.is_unread(migrated, seen))
        self.assertFalse(widget.has_receipt(migrated, seen))


if __name__ == '__main__':
    unittest.main()
