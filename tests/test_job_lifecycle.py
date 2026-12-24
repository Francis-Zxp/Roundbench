import os
import json
import io
import queue
import threading
import zipfile
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from _integration import integration
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import council as C
import mcp_server as MCP


@contextmanager
def observed_process(command, **kwargs):
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          encoding='utf-8', errors='replace', creationflags=C.NO_WINDOW, **kwargs) as proc:
        lines = queue.Queue()
        def read():
            for line in proc.stdout:
                lines.put(line.rstrip())
            lines.put(None)
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        output = []
        def wait_line(phrase, timeout=10):
            deadline = time.monotonic() + timeout
            while True:
                try:
                    line = lines.get(timeout=max(0, deadline - time.monotonic()))
                except queue.Empty:
                    break
                if line is None:
                    break
                output.append(line)
                if phrase in line:
                    return line
            raise AssertionError(f'Waiting for {phrase!r}, exit={proc.poll()}, output={output!r}')
        try:
            yield proc, wait_line, output
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            reader.join(timeout=5)


class JobLifecycleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.records = root / 'records'
        self.records.mkdir()
        overrides = patch.multiple(C, REC_DIR=str(self.records), TOPIC_DIR=str(root / 'topics'),
                                   WORK_DIR=str(root / 'work'), KEEP_FILE=str(root / 'keep.json'),
                                   HOME=str(root), PANEL_ON=False, DEPTH=0)
        overrides.start()
        self.addCleanup(overrides.stop)

    def test_concurrent_same_named_job_uses_separate_directory(self):
        mkdir = os.mkdir
        def competing_create(path, *args, **kw):
            if Path(path).parent == self.records and not any(self.records.iterdir()):
                mkdir(path)
            return mkdir(path, *args, **kw)

        with patch.object(C.os, 'mkdir', side_effect=competing_create):
            d = C.new_dir('问', '同一问题')
        self.assertTrue(d.endswith('-2'))
        self.assertEqual(len(list(self.records.iterdir())), 2)

    def test_background_launch_failure_marks_record_failed(self):
        d = C.create_ask_job('mock', '启动失败')
        with patch.object(C.subprocess, 'Popen', side_effect=OSError('启动失败')):
            with self.assertRaises(C.CouncilError):
                C.spawn_runner(d)
        result, failed = MCP.wait_done(d, 0)
        self.assertTrue(failed)
        self.assertIn('启动失败', result)

    def test_exited_runner_reports_interruption_across_readers(self):
        d = C.create_ask_job('mock', '进程已退出')
        C.set_status(d, pid=123, state='running', progress='等待回复')
        with patch.object(C, 'pid_alive', return_value=False), patch.object(MCP.time, 'sleep') as sleep:
            self.assertIn('中断', C.status_text(d))
            self.assertIn('中断', C.list_text())
            self.assertEqual(C.job_summary(d, C.DEFAULTS)['stale_reason'], 'exited')
            answer, failed = MCP.wait_done(d, 3)
            sleep.assert_not_called()
        self.assertTrue(failed)
        self.assertIn('中断', answer)
        self.assertIn('等待回复', answer)

    def test_completion_while_checking_pid_wins(self):
        d = C.create_ask_job('mock', '正常结束')
        C.set_status(d, pid=123, state='running')
        answer = Path(d) / 'answer.md'
        answer.write_text('完整回答', encoding='utf-8')
        def just_finished(_pid):
            C.set_status(d, state='done', answer_file=str(answer))
            return False

        with patch.object(C, 'pid_alive', side_effect=just_finished):
            body, failed = MCP.wait_done(d, 0)
        self.assertFalse(failed)
        self.assertIn('完整回答', body)

    def test_live_runner_is_protected_when_overdue(self):
        d = C.create_ask_job('mock', '慢任务')
        with patch.object(C, 'now', return_value='2001-01-01 10:00:00'):
            C.set_status(d, pid=os.getpid(), state='running')
        result = C.delete_items(records=[os.path.basename(d)], purge=False, dry_run=True)
        self.assertEqual(result['records'], 0)
        self.assertTrue(result['skipped'])

    def assert_uncertain(self, d, reason):
        summary = C.job_summary_cached(d, C.DEFAULTS)
        self.assertTrue(summary['stale'])
        self.assertEqual(summary['stale_reason'], reason)
        self.assertIn('待核实', C.status_text(d))
        self.assertIn('待核实', C.list_text())
        with patch.object(MCP.time, 'sleep', side_effect=AssertionError('不应继续等')) as wait:
            text, failed = MCP.wait_done(d, 10)
        self.assertFalse(failed)
        self.assertIn('待核实', text)
        wait.assert_not_called()
        preview = C.delete_items(records=[os.path.basename(d)], purge=False, force=True, dry_run=True)
        self.assertEqual(preview['records'], 0)
        self.assertTrue(preview['skipped'])

    def test_timeout_without_pid_and_live_timeout_can_recover(self):
        for fields in ({'state': 'queued'}, {'state': 'running', 'pid': os.getpid()}):
            with self.subTest(fields=fields):
                d = C.create_ask_job('mock', '延迟的任务')
                with patch.object(C, 'now', return_value='2001-01-01 10:00:00'):
                    C.set_status(d, **fields)
                self.assert_uncertain(d, 'timeout')
                C.set_status(d, state='running', progress='工作已恢复', pid=os.getpid())
                self.assertFalse(C.job_summary_cached(d, C.DEFAULTS).get('stale'))
                self.assertNotIn('待核实', MCP.wait_done(d, 0)[0])

    def test_unreadable_status_does_not_become_a_running_or_deletable_job(self):
        d = C.create_ask_job('mock', '状态暂不可读')
        path = Path(d) / 'status.json'
        for value in ('{', '[1]', '{}'):
            with self.subTest(value=value):
                path.write_text(value, encoding='utf-8')
                self.assert_uncertain(d, 'unreadable')
                self.assertEqual(C.job_summary_cached(d, C.DEFAULTS)['state'], 'unknown')
        path.unlink()
        self.assert_uncertain(d, 'unreadable')
        C.wjson(str(path), {'state': 'error', 'error': '已恢复读取'})
        body, failed = MCP.wait_done(d, 0)
        self.assertTrue(failed)
        self.assertIn('已恢复读取', body)

    def test_cannot_cache_a_transient_status_read_failure(self):
        d = C.create_ask_job('mock', '文件短暂被占用')
        original = C.rjson
        def unavailable(path, default=None):
            return default if os.path.basename(path) == 'status.json' else original(path, default)

        with patch.object(C, 'rjson', side_effect=unavailable):
            self.assertEqual(C.job_summary_cached(d, C.DEFAULTS)['state'], 'unknown')
        self.assertEqual(C.job_summary_cached(d, C.DEFAULTS)['state'], 'queued')

    def test_invalid_pid_cannot_prove_exit_or_allow_deletion(self):
        d = C.create_ask_job('mock', '无有效进程号')
        C.set_status(d, pid=-1, state='running')
        self.assert_uncertain(d, 'unreadable')

    def test_deleting_a_topic_protects_unverified_record_context(self):
        d = C.create_ask_job('mock', '未知任务', thread='先前话题')
        key = C.thread_key('先前话题')
        jp, _, _ = C.thread_paths('先前话题')
        Path(jp).parent.mkdir(exist_ok=True)
        C.wjson(jp, {'sessions': {}})
        Path(d, 'status.json').unlink()
        preview = C.delete_items(records=[Path(d).name], topics=[key], force=True, purge=False, dry_run=True)
        self.assertEqual((preview['records'], preview['topics']), (0, 0))

    @unittest.skipUnless(shutil.which('pwsh') or shutil.which('powershell'), '需 PowerShell')
    @integration
    def test_watch_window_exits_with_the_record_outcome(self):
        ps = shutil.which('pwsh') or shutil.which('powershell')
        script = Path(__file__).resolve().parents[1] / 'watch.ps1'
        d = C.create_ask_job('mock', '查看窗口')
        Path(d, 'transcript.md').write_text('测试记录正文', encoding='utf-8')
        with subprocess.Popen([sys.executable, '-c', 'pass']) as child:
            child.wait(timeout=5)
            for status, expected in (({'state': 'running', 'pid': child.pid}, '已中断'),
                                     ({'state': 'done'}, '会商完成')):
                with self.subTest(status=status):
                    C.save_json(Path(d, 'status.json'), dict(state='running', pid=os.getpid(), updated=C.now(),
                                                            progress='watch-ready'))
                    with observed_process([ps, '-NoProfile', '-File', str(script), '-Dir', d, '-NoPause',
                                           '-PythonPath', sys.executable]) as (proc, wait_line, output):
                        wait_line('watch-ready')
                        C.save_json(Path(d, 'status.json'), status)
                        wait_line(expected)
                        self.assertEqual(proc.wait(timeout=5), 0, output)
                        self.assertIn('测试记录正文', output)

    def test_watch_retries_until_terminal_and_keeps_last_update(self):
        d = C.create_ask_job('mock', '监视恢复')
        statuses = [{'state': 'running', 'updated': 'recent'}, {'state': 'unknown', 'stale_reason': 'unreadable'},
                    {'state': 'running', 'stale_reason': 'timeout'}, {'state': 'done'}]
        with patch.object(C, 'read_job_status', side_effect=statuses), patch.object(C.time, 'sleep') as sleep, \
                patch('sys.stdout', new_callable=io.StringIO) as out:
            self.assertEqual(C.main(['status', d, '--watch-json']), 0)
        rows = [json.loads(s) for s in out.getvalue().splitlines()]
        self.assertEqual(sleep.call_count, 3)
        self.assertEqual([r['updated'] for r in rows[1:3]], ['recent', 'recent'])
        self.assertTrue(all(r['watch_note'] for r in rows[1:3]))
        self.assertEqual(rows[-1]['state'], 'done')

    def test_strict_creation_and_corrupt_update(self):
        original = C.wjson
        for name in ('job.json', 'status.json'):
            with self.subTest(name=name), patch.object(C, 'wjson', side_effect=lambda p, obj:
                    False if Path(p).name == name else original(p, obj)):
                with self.assertRaises(C.CouncilError):
                    C.create_ask_job('mock', name)
                self.assertFalse(list(self.records.iterdir()))
        d = C.create_ask_job('mock', '损坏状态')
        path = Path(d, 'status.json')
        for invalid in ('{', '{}'):
            path.write_text(invalid, encoding='utf-8')
            with self.assertRaises(C.CouncilError):
                C.set_status(d, progress='later')
            self.assertEqual(path.read_text(encoding='utf-8'), invalid)
        path.unlink()
        with self.assertRaises(C.CouncilError):
            C.set_status(d, state='running')

    def test_terminal_save_failure_recovers_completed_answer(self):
        d = C.create_ask_job('mock', '终态恢复')
        original = C.wjson
        def held(path, obj):
            if Path(path).name == 'status.json' and obj.get('state') == 'done':
                return False
            return original(path, obj)
        with patch.object(C, 'PANEL_ON', True), patch.object(C, 'refresh', side_effect=lambda job: C.write_view(job)), \
                patch.object(C, 'ensure_taskbar'), patch.object(C, 'wjson', side_effect=held), self.assertRaises(C.CouncilError):
            C.run_job(d)
        self.assertEqual(C.rjson(Path(d, 'status.json'))['state'], 'running')
        view = Path(d, 'view.js')
        self.assertIn('"state": "done"', view.read_text(encoding='utf-8'))
        view.write_text('stale', encoding='utf-8')
        with patch.object(C, 'PANEL_ON', True):
            body, failed = MCP.wait_done(d, 0)
        self.assertFalse(failed)
        self.assertIn('模拟回答', body)
        self.assertEqual(C.rjson(Path(d, 'status.json'))['state'], 'done')
        self.assertIn('"state": "done"', view.read_text(encoding='utf-8'))

    def test_readonly_recovery_never_writes_and_junction_cannot_redirect_repair(self):
        d = Path(C.create_ask_job('mock', '备用终态'))
        for path in (d, self.records.parent / 'outside'):
            path.mkdir(exist_ok=True)
            C.wjson(path / 'status.json', {'state': 'running', 'updated': C.now()})
            C.wjson(path / 'terminal.json', {'state': 'error', 'error': 'finished'})
        outside = self.records.parent / 'outside'
        link = self.records / 'linked'
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(outside), str(link))
        else:
            link.symlink_to(outside, target_is_directory=True)
        with patch.object(C, 'file_lock', side_effect=AssertionError('read took a lock')):
            self.assertEqual(C.job_status_readonly(d)['state'], 'error')
            self.assertEqual(C.read_job_status(link)['stale_reason'], 'unreadable')
            self.assertEqual(C.read_job_status(outside)['state'], 'error')
        self.assertEqual(C.rjson(d / 'status.json')['state'], 'running')
        self.assertEqual(C.rjson(outside / 'status.json')['state'], 'running')
        self.assertEqual(set(p.name for p in outside.iterdir()), {'status.json', 'terminal.json'})

    def test_parent_records_runner_claim_without_republishing_queued_state(self):
        d = C.create_ask_job('mock', '慢刷新')
        with patch.object(C, 'start_detached', return_value=os.getpid()), patch.object(C, 'refresh') as publish:
            C.spawn_runner(d)
            publish.assert_not_called()
        with C.file_lock(os.path.join(d, 'flow.lock'), wait=False):
            st = C.rjson(Path(d, 'status.json'))
            self.assertIs(st['runner_claimed'], False)
            self.assertEqual(st['pid'], os.getpid())

    def test_unclaimed_runner_exit_is_persisted_and_can_be_deleted(self):
        d = C.create_ask_job('mock', '退出')
        with patch.object(C, 'start_detached', return_value=42), patch.object(C, 'pid_alive', side_effect=lambda pid: pid != 42):
            with self.assertRaises(C.CouncilError):
                C.spawn_runner(d)
        st = C.rjson(Path(d, 'status.json'))
        self.assertFalse(st['runner_claimed'])
        self.assertTrue(st['pid'])
        self.assertEqual(st['state'], 'error')
        self.assertEqual(C.delete_items(records=[Path(d).name], dry_run=True, purge=False)['records'], 1)

    def test_failed_launch_registration_recovers_error_from_backup(self):
        original = C.wjson
        d = C.create_ask_job('mock', '登记失败')
        def held(path, obj):
            return False if Path(path).name == 'status.json' else original(path, obj)
        with patch.object(C, 'start_detached', return_value=42) as start, patch.object(C, 'wjson', side_effect=held), \
                patch.object(C, 'pid_alive', return_value=True), patch.object(C, '_kill_pid') as kill:
            with self.assertRaisesRegex(C.CouncilError, '启动失败'):
                C.spawn_runner(d)
        start.assert_called_once()
        kill.assert_called_once_with(42)
        self.assertEqual(C.rjson(Path(d, 'status.json'))['state'], 'queued')
        self.assertEqual(C.read_job_status(d)['state'], 'error')
        self.assertEqual(C.rjson(Path(d, 'status.json'))['state'], 'error')

    def test_active_claim_is_not_replaced_by_another_launch(self):
        d = C.create_ask_job('mock', '重复认领')
        C.set_status(d, state='running', pid=os.getpid(), runner_claimed=True)
        before = Path(d, 'status.json').read_bytes()
        with patch.object(C.subprocess, 'Popen') as proc, patch.object(C.Participant, 'ask') as ask:
            for start in (C.spawn_runner, C.run_job):
                with self.assertRaises(C.CouncilError):
                    start(d)
            proc.assert_not_called()
            ask.assert_not_called()
        self.assertEqual(Path(d, 'status.json').read_bytes(), before)

    def test_terminal_record_cannot_be_restarted_or_overwritten(self):
        for kind in ('ask', 'debate'):
            for state in ('done', 'interrupted', 'error'):
                with self.subTest(kind=kind, state=state):
                    d = C.create_ask_job('mock', kind) if kind == 'ask' else C.create_debate_job(
                        kind, rounds=0, a='mock', b='mock', moderator='none')
                    C.set_status(d, state=state, finished=C.now())
                    for name in ('answer.md', 'summary.md', 'transcript.md'):
                        Path(d, name).write_bytes(b'original answer\n')
                    files = [path for path in Path(d).iterdir() if path.name != 'flow.lock']
                    before = {path: path.read_bytes() for path in files}
                    with patch.object(C.subprocess, 'Popen') as popen, patch.object(C.Participant, 'ask') as ask:
                        for start in (C.run_job, C.spawn_runner):
                            with self.assertRaises(C.CouncilError):
                                start(d)
                        popen.assert_not_called()
                        ask.assert_not_called()
                    self.assertEqual({path: path.read_bytes() for path in files}, before)

    def test_runner_only_claims_its_assigned_pid(self):
        d = C.create_ask_job('mock', '登记后认领')
        C.set_status(d, state='queued', pid=os.getppid(), runner_claimed=False)
        with self.assertRaises(C.CouncilError):
            C.run_job(d)
        C.set_status(d, state='queued', pid=os.getpid(), pid_birth=C.pid_birth(os.getpid()), runner_claimed=False)
        with self.assertRaises(C.CouncilError):
            C.spawn_runner(d)
        with patch.object(C, 'ensure_taskbar'), patch.object(C, 'run_ask') as ask:
            C.run_job(d)
            ask.assert_called_once()
        self.assertTrue(C.read_job_status(d)['runner_claimed'])

    def test_incomplete_partial_round_cannot_launch_a_retry(self):
        for d in (C.create_ask_job('mock', '无轮次'), C.create_debate_job('缺断点', a='mock', b='mock')):
            bad = {'partial_offset': 0} if C.rjson(Path(d, 'job.json'))['kind'] == 'ask' else {}
            C.set_status(d, state='error', partial_round=0, **bad)
            before = Path(d, 'status.json').read_bytes()
            for start in (C.spawn_runner, C.run_job):
                with self.assertRaises(C.CouncilError):
                    start(d)
            self.assertEqual(Path(d, 'status.json').read_bytes(), before)

    def test_reused_pid_does_not_keep_unclaimed_job_alive(self):
        d = C.create_ask_job('mock', 'PID')
        C.set_status(d, pid=123, pid_birth='original', runner_claimed=False)
        with patch.object(C, 'pid_alive', return_value=True), patch.object(C, 'pid_birth', return_value='new'):
            self.assertEqual(C.read_job_status(d)['state'], 'error')

    def test_mcp_resolves_only_record_ids_and_fixed_results(self):
        d = C.create_ask_job('mock', '编号')
        Path(d, 'answer.md').write_text('fixed body', encoding='utf-8')
        C.set_status(d, state='done', answer_file=str(self.records.parent / 'different.md'))
        with patch.object(MCP, 'mark_delivered'):
            for tool in ('council_status', 'council_result'):
                for invalid in (d, '.', '..', ['abc']):
                    with self.assertRaises(C.CouncilError):
                        MCP.tool_call(tool, {'id': invalid})
            body, failed = MCP.tool_call('council_result', {'id': 'latest'})
            self.assertFalse(failed)
            self.assertIn('fixed body', body)
        self.assertEqual(C.resolve(d), d)
        with patch.object(C.os.path, 'realpath', side_effect=lambda p: str(p) + '.other' if str(p).endswith('answer.md') else str(p)):
            with self.assertRaises(C.CouncilError):
                C.result_text(d)

    def test_materials_are_bounded_and_snapshotted_at_submission(self):
        source = self.records.parent / 'source.txt'
        source.write_text('附件原文', encoding='utf-8')
        jobs = [C.create_ask_job('mock', '单问', files=[source]),
                C.create_debate_job('辩论', rounds=0, a='mock', b='mock', moderator='none', files=[source], verify=False)]
        source.unlink()
        for d, name in zip(jobs, ('prompt.md', '提示_开场.md')):
            C.run_job(d)
            self.assertIn('附件原文', Path(d, name).read_text(encoding='utf-8'))
        buf = io.BytesIO(('测' * 1000).encode('utf-8'))
        with patch('builtins.open', return_value=buf), patch.object(buf, 'read', wraps=buf.read) as read:
            self.assertTrue(C.read_text_file(str(source), 7).startswith('测' * 7 + '\n'))
            self.assertLess(read.call_args.args[0], 100)
        source.write_bytes('正文'.encode('utf-8-sig'))
        self.assertEqual(C.read_text_file(str(source), 2), '正文')
        source.write_bytes('正文'.encode('gb18030'))
        body, _, note = C.read_text_file(str(source), 2).partition('\n')
        self.assertEqual(body, '正文')
        self.assertIn('GB18030', note)
        docx = self.records.parent / 'doc.docx'
        with zipfile.ZipFile(docx, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('word/document.xml', '<w:p><w:r><w:t>正文 &amp; more</w:t></w:r></w:p>')
        self.assertEqual(C.read_text_file(str(docx), 50), '正文 & more\n')
        with zipfile.ZipFile(docx, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('word/document.xml', b'x' * (1024 * 1024 + 1))
        with patch.object(zipfile.ZipFile, 'open', side_effect=AssertionError('必须先拒绝解压')), self.assertRaises(C.CouncilError):
            C.read_text_file(str(docx), 50)

    def test_debate_partial_results_reach_mcp_in_seat_order(self):
        self.enterContext(patch.object(C, 'ensure_ag_ready', return_value=({}, False)))
        d = C.create_debate_job('部分完成', rounds=1, a='mock', b='claude', c='antigravity', moderator='none', verify=False)
        def answer(p, prompt, **kw):
            if p.engine == 'claude':
                raise C.CouncilError('乙席超时')
            return {'text': 'answer-' + p.engine, 'warnings': ['warn-' + p.engine]}
        with patch.object(C.Participant, 'ask', answer), self.assertRaisesRegex(C.CouncilError, '部分完成'):
            C.run_job(d)
        st = C.read_job_status(d)
        self.assertEqual((st['state'], st['progress'], st['partial_round']), ('error', '部分完成', 0))
        with patch.object(MCP, 'mark_delivered'):
            body, failed = MCP.tool_call('council_result', {'id': Path(d).name})
        self.assertTrue(failed)
        for value in ('部分完成', '乙席超时', 'warn-mock', 'answer-mock', 'answer-antigravity'):
            self.assertIn(value, body)
        self.assertLess(body.index('answer-mock'), body.index('answer-antigravity'))
        self.assertEqual(set(C.rjson(Path(d, 'round-0.json'))), set('甲乙丙'))
        self.assertFalse(Path(d, 'round-1.json').exists())

    def test_retry_partial_cross_round_calls_only_the_failed_seat(self):
        d = C.create_debate_job('重试', rounds=1, a='mock', b='claude', moderator='none', verify=False)
        calls = {'mock': 0, 'claude': 0}
        def answer(p, prompt, **kw):
            calls[p.engine] += 1
            if calls[p.engine] > 1:
                self.assertEqual(p.session_id, 'session-' + p.engine)
            if p.engine == 'claude' and calls['claude'] == 2:
                raise C.CouncilError('一次超时')
            p.session_id = 'session-' + p.engine
            return {'text': f'answer-{p.engine}-{calls[p.engine]}'}
        with patch.object(C.Participant, 'ask', answer):
            with self.assertRaisesRegex(C.CouncilError, '部分完成'):
                C.run_job(d)
            self.assertEqual(C.read_job_status(d)['partial_round'], 1)
            C.run_job(d)
        self.assertEqual(calls, {'mock': 2, 'claude': 3})
        st = C.read_job_status(d)
        self.assertEqual(st['state'], 'done')
        self.assertIsNone(st['error'])
        text = Path(d, 'transcript.md').read_text(encoding='utf-8')
        self.assertEqual(text.count('## 第 1 轮'), 1)
        self.assertIn('answer-mock-2', text)
        self.assertIn('answer-claude-3', text)
        self.assertNotIn('部分完成', text)

    def test_debate_relay_requires_both_explicit_fields(self):
        for spec in ('claude::high', 'claude:opus:', 'claude::'):
            for seat in ('a', 'moderator'):
                kw = dict(a='mock', b='mock', moderator='none', claude_backend='relay')
                kw[seat] = spec
                with self.subTest(spec=spec, seat=seat), self.assertRaises(C.CouncilError):
                    C.create_debate_job('计费', **kw)

    def test_debate_moderator_fallback_preserves_authorization(self):
        cfg = dict(C.DEFAULTS, claude=dict(C.DEFAULTS['claude'], backend='relay', model='sonnet', effort='high'))
        for backend, candidate, expect in [('sub', 'mock', ('sub', cfg['claude']['model'], cfg['claude']['effort'])),
                                            ('relay', 'claude:opus:high', ('sub', cfg['claude']['model'], cfg['claude']['effort'])),
                                            ('relay', 'mock', ('sub', cfg['claude']['model'], cfg['claude']['effort']))]:
            called = []
            def answer(p, prompt, **kw):
                if '主持' not in p.title:
                    return {'text': '席位回答'}
                if p.engine == 'claude':
                    called.append((p.backend, p.model, p.effort))
                    return {'text': '替补总结'}
                raise C.CouncilError('主持失败')
            with self.subTest(backend=backend, candidate=candidate), patch.object(C, 'load_cfg', return_value=cfg), \
                    patch.object(C.Participant, 'ask', answer):
                d = C.create_debate_job('接替', rounds=0, a=candidate, b='mock', moderator='codex', verify=False,
                                        claude_backend=backend)
                C.run_job(d)
                st = C.read_job_status(d)
                self.assertEqual(st['state'], 'done')
                self.assertEqual(called, [expect] if expect else [])
                with patch.object(MCP, 'mark_delivered'):
                    body, failed = MCP.tool_call('council_result', {'id': Path(d).name})
                self.assertFalse(failed)
                self.assertIn('替补总结' if expect else '主持人总结失败', body)
                self.assertEqual((st['moderator_used'] or {}).get('engine'), 'claude' if expect else None)

    @integration
    def test_process_exits_after_its_input_is_closed(self):
        with subprocess.Popen([sys.executable, '-c', 'import sys; sys.stdin.read()'],
                              stdin=subprocess.PIPE, creationflags=C.NO_WINDOW) as proc:
            self.assertTrue(C.pid_alive(proc.pid))
            proc.communicate(timeout=10)
            self.assertFalse(C.pid_alive(proc.pid))

    @unittest.skipUnless(os.name == 'nt', 'Windows API')
    def test_unknown_process_query_error_keeps_job_active(self):
        with patch('ctypes.WinDLL') as load, patch('ctypes.get_last_error', return_value=8):
            load.return_value.OpenProcess.return_value = 0
            self.assertTrue(C.pid_alive(123))

    def test_unreadable_topic_keeps_previous_state_and_releases_lock(self):
        for bad in ('{', '{"sessions": []}'):
            with self.subTest(bad=bad):
                jp, _, lp = map(Path, C.thread_paths('测试话题'))
                if jp.exists():   # 上一轮留下的坏文件：先清掉，这里要测的是「创建之后才损坏」
                    jp.unlink()
                d = C.create_ask_job('mock', '续问', thread='测试话题')
                jp.parent.mkdir(exist_ok=True)
                jp.write_text(bad, encoding='utf-8')
                with patch.object(C.Participant, 'ask') as ask, self.assertRaises(C.CouncilError):
                    C.run_job(d)
                ask.assert_not_called()
                self.assertEqual(jp.read_text(encoding='utf-8'), bad)
                self.assertFalse(lp.exists())

    def test_unreadable_topic_is_reported_before_creating_any_record(self):
        # 创建任务时话题文件已经读不懂：当场明确报错，不留下残缺记录、不动原文件、不占锁。
        jp, _, lp = map(Path, C.thread_paths('测试话题'))
        jp.parent.mkdir(exist_ok=True)
        for bad in ('{', '{"sessions": []}'):
            with self.subTest(bad=bad):
                jp.write_text(bad, encoding='utf-8')
                before = sorted(os.listdir(self.records))
                with self.assertRaises(C.CouncilError):
                    C.create_ask_job('mock', '续问', thread='测试话题')
                self.assertEqual(sorted(os.listdir(self.records)), before)
                self.assertEqual(jp.read_text(encoding='utf-8'), bad)
                self.assertFalse(lp.exists())

    def test_damaged_topic_does_not_stop_healthy_topics_or_purge_unknown_sessions(self):
        topics = Path(C.TOPIC_DIR)
        topics.mkdir()
        C.wjson(topics / '正常.json', {'name': '正常', 'sessions': {'codex': {'model': '示例', 'id': 'kept'}}})
        for key, invalid in [('数组', [1]), ('结构错误', {'sessions': 'broken'}), ('条目错误', {'sessions': {'codex': []}})]:
            C.wjson(topics / (key + '.json'), invalid)
        bad = topics / '结构错误.json'
        original = bad.read_bytes()
        listing = C.threads_text()
        self.assertIn('正常', listing)
        self.assertIn('结构错误', listing)
        self.assertIn('正常', {x['name'] for x in C.build_index()['topics']})
        data_file = self.records.parent / '面板数据.js'
        with patch.multiple(C, PANEL_ON=True, PANEL_DATA=str(data_file), PANEL_STATE=str(data_file.parent / 'state.json'), panel_state=lambda: {},
                            ag_panel_info=lambda: {}, claude_live_cached=lambda: {}, claude_plan_usage=lambda: {}):
            self.assertTrue(C.write_panel())
        data = json.loads(data_file.read_text(encoding='utf-8').split(' = ', 1)[1].rstrip(';\n'))
        self.assertIn('正常', {x['name'] for x in data['threads']})
        d = C.create_ask_job('mock', '清理测试')
        C.set_status(d, state='done', sessions=[{'engine': 'codex', 'id': 'candidate'}])
        external = self.records.parent / 'mock-session.jsonl'
        external.write_text('fixture', encoding='utf-8')
        with patch.object(C, '_codex_rollouts', return_value={'candidate': [(str(external), 7)]}):
            result = C.delete_items(records=[os.path.basename(d)], topics=['结构错误'], force=True, dry_run=True)
            self.assertEqual((result['records'], result['topics'], result['sessions']), (1, 0, 0))
            self.assertTrue(any('会话文件' in reason for reason in result['skipped']))
            with patch.object(C, 'recycle', return_value=1) as recycle:
                C.delete_items(records=[os.path.basename(d)], topics=['结构错误'], force=True)
            self.assertEqual(recycle.call_args.args[0], [d])
            for key in ('数组', '结构错误', '条目错误'):
                self.assertTrue((topics / (key + '.json')).exists())
            self.assertEqual(bad.read_bytes(), original)
            for key in ('数组', '结构错误', '条目错误'):
                C.wjson(topics / (key + '.json'), {'sessions': {}})
            result = C.delete_items(records=[os.path.basename(d)], purge=True, dry_run=True)
            self.assertEqual(result['sessions'], 1)


class ModelProcessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    @integration
    def test_streams_before_exit_and_preserves_log(self):
        gate = self.root / 'ack'
        script = ("import pathlib, sys, time\n"
                  "sys.stderr.buffer.write(b'E' * 131072); sys.stderr.flush()\n"
                  "print('ready', flush=True)\n"
                  "while not pathlib.Path(sys.argv[1]).exists(): time.sleep(.02)\n"
                  "sys.stdout.buffer.write(sys.stdin.buffer.read() + b'!')\n")
        seen = []
        def line(text):
            seen.append(text)
            if text == 'ready':
                gate.touch()

        log = self.root / 'call.log'
        code, out, err = C.run_proc([sys.executable, '-c', script, str(gate)], '유니코드\n' * 9000,
                                    str(self.root), os.environ, 10, str(log), line)
        self.assertEqual(code, 0)
        self.assertEqual(seen[0], 'ready')
        self.assertEqual(seen[-1], '!')
        self.assertEqual(out.splitlines()[1:], ['유니코드'] * 9000 + ['!'])
        self.assertEqual(err, 'E' * 131072)
        expected = f'--- 标准输出 ---\n{out}\n--- 错误输出 ---\n{err}\n\n'
        self.assertTrue(log.read_bytes().endswith(expected.replace('\n', os.linesep).encode('utf8')))

    def test_invalid_utf8_prompt_is_rejected_before_launch(self):
        with patch.object(C, '_WindowsModelProcess') as win, patch.object(C.subprocess, 'Popen') as posix:
            with self.assertRaises(UnicodeEncodeError):
                C.run_proc(['model'], '\ud800', str(self.root), {}, 1, None)
        win.assert_not_called()
        posix.assert_not_called()

    @integration
    def test_timeout_terminates_model_and_grandchild(self):
        script = ("import os, sys, subprocess, time; "
                  "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(20)']); "
                  "print(os.getpid(),p.pid,flush=True); time.sleep(20)")
        observed = []
        with self.assertRaisesRegex(C.CouncilError, '已终止'):
            C.run_proc([sys.executable, '-c', script], '', str(self.root), os.environ, 2, None, observed.append)
        self.assertEqual(len(observed), 1)
        if C.IS_WIN:
            pids = [int(pid) for pid in observed[0].split()]
            until = time.monotonic() + 3
            while any(C.pid_alive(pid) for pid in pids) and time.monotonic() < until:
                time.sleep(.02)
            self.assertFalse(any(C.pid_alive(pid) for pid in pids))

    @unittest.skipUnless(os.name == 'nt', 'Windows job object')
    @integration
    def test_terminating_runner_reaps_its_model_tree(self):
        model = ("import os, subprocess, sys, time; "
                 "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)']); "
                 "print('pids',os.getpid(),p.pid,flush=True); time.sleep(30)")
        runner = ("import council, os, sys; "
                  "council.run_proc([sys.executable,'-c',sys.argv[1]],'',os.getcwd(),os.environ,25,None,"
                  "lambda line: print(line,flush=True))")
        with observed_process([sys.executable, '-B', '-c', runner, model], cwd=Path(C.__file__).parent) as (proc, wait_line, _):
            pids = list(map(int, wait_line('pids ').split()[1:]))
            self.assertEqual(len(pids), 2)
            self.assertTrue(all(C.pid_alive(pid) for pid in pids))
            proc.kill()
            proc.wait(timeout=4)
        until = time.monotonic() + 3
        while any(C.pid_alive(pid) for pid in pids) and time.monotonic() < until:
            time.sleep(.02)
        self.assertFalse(any(C.pid_alive(pid) for pid in pids))

    @unittest.skipUnless(os.name == 'nt', 'taskkill /T')
    @integration
    def test_runner_outlives_a_killed_launcher_tree(self):
        # 后台提问由某个窗口的 MCP 进程发起；宿主关窗时按进程树结束它，执行进程不能被连带杀掉。
        parent = ("import council, os, sys, tempfile, time; "
                  "pid = council.start_detached([sys.executable,'-c','import time; time.sleep(30)'], os.getcwd(), os.path.join(tempfile.gettempdir(),'runner-test.log')); "
                  "print('pids', os.getpid(), pid, flush=True); time.sleep(30)")
        with observed_process([sys.executable, '-B', '-c', parent], cwd=Path(C.__file__).parent) as (proc, wait_line, _):
            owner, runner = map(int, wait_line('pids ').split()[1:])
            self.addCleanup(lambda: (C._kill_pid(runner), C._wait_pid_exit(runner, 3)))
            self.assertTrue(C.pid_alive(runner))
            killed = subprocess.run(['taskkill', '/T', '/F', '/PID', str(owner)], capture_output=True, creationflags=C.NO_WINDOW)
            self.assertEqual(killed.returncode, 0)
            proc.wait(timeout=4)
        time.sleep(.5)
        self.assertFalse(C.pid_alive(owner))
        self.assertTrue(C.pid_alive(runner))

    @unittest.skipUnless(os.name == 'nt', 'Windows job object')
    def test_unconfirmed_termination_reports_bounded_wait(self):
        with (patch.object(C, '_WindowsModelProcess') as process,
              patch.object(C.time, 'monotonic', return_value=100) as clock):
            child = process.return_value
            child.stdin, child.stdout, child.stderr = io.BytesIO(), io.BytesIO(), io.BytesIO()
            def wait_expired(*, timeout):
                self.assertAlmostEqual(timeout, .1)
                clock.return_value += timeout
                raise subprocess.TimeoutExpired(['mock'], timeout)
            child.wait.side_effect = wait_expired
            child.stop.return_value = False
            with self.assertRaisesRegex(C.CouncilError, '停止等待、进程待核实'):
                C.run_proc(['mock'], '', str(self.root), {}, .1, None)
            child.stop.assert_called_once_with(102.1)

    def test_batch_shims_never_become_model_command(self):
        npm = self.root / 'npm'
        npm.mkdir()
        def which(name):
            return str(npm / (name if name == 'node.exe' else name + '.cmd'))
        with patch.object(C, 'IS_WIN', True), patch.object(C.shutil, 'which', side_effect=which), \
                patch.dict(os.environ, APPDATA=str(self.root), LOCALAPPDATA=str(self.root)):
            self.assertEqual(C.codex_candidates(), [])
            self.assertEqual(C.claude_command(), [])
            package = npm / 'node_modules/@openai/codex'
            js = package / 'bin/codex.js'
            native = package / 'node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc/codex/codex.exe'
            claude = npm / 'node_modules/@anthropic-ai/claude-code/cli.js'
            for p in (js, native, claude):
                p.parent.mkdir(parents=True)
                p.touch()
            self.assertCountEqual(C.codex_candidates(), [[str(native)], [which('node.exe'), str(js)]])
            self.assertEqual(C.claude_command(), [which('node.exe'), str(claude)])
            with patch.object(C.shutil, 'which', side_effect=lambda name: str(npm / (name + '.cmd'))):
                self.assertEqual(C.codex_candidates(), [[str(native)]])
                self.assertEqual(C.claude_command(), [])

    def test_shared_participant_validation(self):
        with self.assertRaises(C.CouncilError):
            C.Participant('codex', C.DEFAULTS, model='bad model')
        with self.assertRaises(C.CouncilError):
            C.Participant('claude:opus:bad value', C.DEFAULTS)
        with self.assertRaises(C.CouncilError):
            C.Participant.from_dict({'engine': 'codex', 'model': '-bad'}, C.DEFAULTS)

    def claude(self, events, code=0):
        output = '\n'.join(json.dumps(event) for event in events)
        with patch.object(C, 'claude_command', return_value=['claude.exe']), patch.object(C, 'claude_env', return_value={}), \
                patch.object(C, 'run_proc', return_value=(code, output, '')) as proc:
            try:
                return C.call_claude('question', 'opus', 'high', cwd=str(self.root))
            finally:
                args = proc.call_args.args[0]
                self.assertEqual(args[args.index('--output-format') + 1], 'stream-json')
                self.assertIn('--verbose', args)
                self.assertNotIn('--include-partial-messages', args)

    def test_claude_final_result_is_last_stream_result(self):
        with patch.object(C, 'note_claude_login') as mark:
            result = self.claude([{'type': 'result', 'result': 'previous'}, {'type': 'assistant', 'message': {}},
                                  {'type': 'result', 'result': 'final', 'session_id': 'sid', 'usage': {'a': 2},
                                   'total_cost_usd': .1}, {'type': 'system'}])
        self.assertEqual(result, {'text': 'final', 'session_id': 'sid', 'usage': {'a': 2}, 'cost_usd': .1})
        mark.assert_called_once_with(True)

    def test_claude_api_failure_preserves_login_status(self):
        for reason in ('api_error', 'HTTP 429', 'HTTP 503', 'OAuth provider unavailable'):
            with self.subTest(reason=reason), patch.object(C, 'note_claude_login') as mark:
                with self.assertRaisesRegex(C.CouncilError, reason):
                    self.claude([{'type': 'result', 'is_error': True, 'terminal_reason': reason}], 1)
                mark.assert_not_called()

    def test_claude_explicit_auth_failure(self):
        for evidence in ('API Error: 401', 'Not logged in', 'authentication_error'):
            with self.subTest(evidence=evidence), patch.object(C, 'note_claude_login') as mark:
                with self.assertRaisesRegex(C.CouncilError, 'claude-login'):
                    self.claude([{'type': 'result', 'is_error': True, 'errors': [evidence]}], 1)
                mark.assert_called_once_with(False)

    def test_claude_retried_auth_event_does_not_override_final_error(self):
        events = [{'type': 'assistant', 'error': 'authentication_failed'},
                  {'type': 'result', 'is_error': True, 'result': 'HTTP 429', 'terminal_reason': 'api_error'}]
        with patch.object(C, 'note_claude_login') as mark, self.assertRaisesRegex(C.CouncilError, 'HTTP 429'):
            self.claude(events, 1)
        mark.assert_not_called()

    def test_claude_normal_answer_mentioning_auth_is_not_auth_diagnostic(self):
        events = [{'type': 'result', 'is_error': False, 'result': 'Handle HTTP 401 in your example.'}]
        with patch.object(C, 'note_claude_login') as mark, self.assertRaises(C.CouncilError):
            self.claude(events, 1)
        mark.assert_not_called()


if __name__ == '__main__':
    unittest.main()
