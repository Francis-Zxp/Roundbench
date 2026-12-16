import hashlib
import json
import os
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import patch

import council as C
import mcp_server as MCP
import 设计预览 as preview
import test_panel_ask
from test_seen import CouncilEnv


class BackendTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        local = patch.multiple(C, HOME=str(self.root), CFG_PATH=str(self.root / 'config.json'),
                               WIN_DIR=str(self.work / 'windows'), PANEL_STATE=str(self.root / 'state.json'),
                               PANEL_ON=False, DEPTH=0)
        local.start()
        self.addCleanup(local.stop)

    def test_deleted_debate_cannot_be_claimed_during_recycle(self):
        d = self.records / self.record('partial', kind='debate', state='error')
        C.set_status(str(d), state='error', partial_round=0, partial_offset=0)
        def during_recycle(paths, permanent):
            with self.assertRaises(C.CouncilError), C._runner_claim(str(d)):
                pass
            raise PermissionError('record retained')
        with patch.object(C, 'recycle', side_effect=during_recycle):
            result = C.delete_items([d.name], purge=False, permanent=True)
        self.assertTrue(result['partial'])
        with C._runner_claim(str(d)):
            pass

    def test_unreadable_metadata_keeps_record(self):
        d = self.records / self.record('protected', thread='retained')
        C.save_json(C.KEEP_FILE, {'topics': [C.thread_key('retained')]})
        (d / 'job.json').write_bytes(b'{')
        result = C.delete_items([d.name], purge=False, permanent=True, dry_run=True)
        self.assertEqual(result['record_ids'], [])
        self.assertTrue(any(d.name in reason for reason in result['skipped']))

    def test_receipt_failure_ends_queued_job(self):
        d = C.create_ask_job('mock', 'receipt', thread='queue')
        save = C.save_json
        def blocked(path, data):
            if Path(path).name == 'mcp-receipt.json':
                raise PermissionError('busy')
            return save(path, data)
        with patch.object(C, 'save_json', side_effect=blocked), patch.object(C, 'spawn_runner') as spawn:
            with self.assertRaisesRegex(C.CouncilError, Path(d).name):
                MCP.start_job(d)
        spawn.assert_not_called()
        self.assertEqual(C.read_job_status(d)['state'], 'error')

    def test_queue_failure_rolls_back_only_later_submission(self):
        first = C.create_ask_job('mock', 'first', thread='queue')
        save = C.save_json
        def blocked(path, data):
            if str(path).endswith('.queue'):
                raise PermissionError('busy')
            return save(path, data)
        with patch.object(C, 'save_json', side_effect=blocked), self.assertRaises((OSError, C.CouncilError)):
            C.create_ask_job('mock', 'later', thread='queue')
        self.assertEqual(C._record_names(), [Path(first).name])

    def test_interrupted_checkpoint_resumes_only_the_missing_seat(self):
        d = Path(C.create_debate_job('checkpoint', a='mock', b='claude', moderator='none', rounds=0, verify=False))
        (d / 'transcript.md').write_text('header\n', encoding='utf-8')
        C.save_json(d / 'round-0.json', {'甲': {'text': 'stored speech', 'session_id': 'first'}})
        C.set_status(str(d), state='running', pid=124, runner_claimed=True,
                     progress_detail={'stage': 'round', 'round': 0, 'done': 1, 'total': 2})
        with patch.object(C, 'pid_alive', return_value=True), self.assertRaises(C.CouncilError):
            C.run_job(str(d))
        with patch.object(C, 'pid_alive', side_effect=lambda pid: pid != 124), \
                patch.object(C.Participant, 'ask', autospec=True, return_value={'text': 'second speech'}) as ask:
            C.run_job(str(d))
        self.assertEqual([c.args[0].engine for c in ask.call_args_list], ['claude'])
        self.assertEqual((d / 'transcript.md').read_text(encoding='utf-8').count('stored speech'), 1)

    def test_failed_export_preserves_both_main_results_and_can_be_retried(self):
        out = self.root / 'export'
        for d in (C.create_ask_job('mock', 'export', out_dir=out),
                  C.create_debate_job('export', a='mock', b='mock', moderator='none', rounds=0, verify=False, out_dir=out)):
            with self.subTest(d=d):
                out.write_bytes(b'occupied')
                C.run_job(d)
                self.assertEqual(C.read_job_status(d)['state'], 'done')
                self.assertIn('export', MCP.wait_done(d, 0)[0].lower())
                out.unlink()
                self.assertEqual(C.main(['export', Path(d).name]), 0)
                for file in out.iterdir():
                    self.assertTrue(file.stat().st_size)
                    file.unlink()
                out.rmdir()

    def test_codex_terminal_failure_retains_partial_file_as_incomplete(self):
        def failed(argv, *args):
            Path(argv[argv.index('-o') + 1]).write_text('partial text', encoding='utf-8')
            return 1, json.dumps({'type': 'turn.failed', 'error': {'message': 'failed turn'}}), ''
        with patch.object(C, 'run_proc', side_effect=failed), patch.object(C, 'find_codex', return_value=['codex']), \
                patch.object(C, 'codex_windows_sandbox', return_value='unelevated'), self.assertRaisesRegex(C.CouncilError, 'failed turn'):
            C.call_codex('hello', 'fixture', 'low', cwd=str(self.root), log_path=str(self.work / 'call'))
        self.assertEqual(next(self.work.glob('*.answer.txt')).read_text(), 'partial text')

    def test_moderator_launch_error_uses_another_member(self):
        d = C.create_debate_job('summary', a='mock', b='mock', moderator='claude', rounds=0, verify=False)
        moderators = []
        def reply(p, prompt, **kw):
            if p.engine != 'mock':
                moderators.append(p.engine)
                if len(moderators) == 1:
                    raise PermissionError('blocked')
            return {'text': 'answer'}
        with patch.object(C.Participant, 'ask', reply):
            C.run_job(d)
        self.assertEqual(len(set(moderators)), 2)
        self.assertEqual(C.read_job_status(d)['state'], 'done')

    def ask_in_session(self, engine, topic, prompt, **kwargs):
        captured = {}
        def reply(p, text, **kw):
            captured.update(old=p.session_id, prompt=text, cwd=kw['cwd'])
            p.session_id = p.session_id or 'new-session'
            return {'text': 'fixture answer'}
        d = C.create_ask_job(engine, prompt, thread=topic, **kwargs)
        with patch.object(C.Participant, 'ask', reply):
            C.run_job(d)
        return captured

    def test_moved_readonly_project_uses_new_explicit_directory(self):
        old = self.root / 'old'
        old.mkdir()
        self.ask_in_session('codex', 'move', 'first', cwd=old)
        old.rmdir()
        self.assertEqual(self.ask_in_session('codex', 'move', 'again', cwd=self.work)['cwd'], str(self.work))

    def test_new_session_gets_notes_seen_in_previous_directory(self):
        self.ask_in_session('codex', 'notes', 'first', cwd=self.root)
        C.add_topic_note('notes', 'remember the return', 'Desktop')
        self.ask_in_session('codex', 'notes', 'second', cwd=self.root)
        sent = self.ask_in_session('codex', 'notes', 'third', cwd=self.work)
        self.assertIsNone(sent['old'])
        self.assertIn('remember the return', sent['prompt'])

    def test_claude_session_scope_includes_backend_and_config_directory(self):
        self.ask_in_session('claude', 'scope', 'subscription')
        with patch.object(C, 'relay_ready', return_value=True):
            sent = self.ask_in_session('claude', 'scope', 'relay', backend='relay', model='opus', effort='high')
            self.assertIsNone(sent['old'])
            self.assertIn('subscription', sent['prompt'])
            self.assertEqual(self.ask_in_session('claude', 'scope', 'same', backend='relay', model='opus', effort='high')['old'],
                             'new-session')
            with patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.work / 'different')):
                self.assertIsNone(self.ask_in_session('claude', 'scope', 'changed', backend='relay', model='opus', effort='high')['old'])

    def test_latest_same_second_and_different_titles_follow_creation_order(self):
        import datetime
        class Frozen(datetime.datetime):
            @classmethod
            def now(cls, *args):
                return cls(2026, 12, 5, 10, 11, 12)
        with patch.object(C.dt, 'datetime', Frozen):
            for i in range(11):
                last = C.create_ask_job('mock', 'z title')
            self.assertEqual(C.resolve('latest'), last)
            last = C.create_ask_job('mock', 'a title')
            self.assertEqual(C.resolve('latest', record_only=True), last)

    def test_mcp_boolean_types_checked_before_any_action(self):
        cases = {'council_ask': ('web', 'strong'), 'council_debate': ('web', 'strong', 'show_window'),
                 'council_handoff': ('open_desktop',), 'council_topic': ('full',), 'council_panel': ('open', 'serve', 'app')}
        with patch.object(C, 'create_ask_job'), patch.object(C, 'create_debate_job'), patch.object(C, 'open_panel'), \
                patch.object(MCP, 'start_job'), patch.object(MCP, 'wait_done'), patch.object(MCP, 'handoff'), patch.object(C, 'topic_timeline'):
            for tool, fields in cases.items():
                for field in fields:
                    with self.subTest(tool=tool, field=field), self.assertRaisesRegex(C.CouncilError, field):
                        MCP.tool_call(tool, {'target': 'claude', 'prompt': 'q', 'question': 'q', 'topic': 't', 'brief': 'b', field: 'false'})

    def test_cancelled_mcp_call_cannot_deliver_or_acknowledge(self):
        started, release = threading.Event(), threading.Event()
        threads = []
        def work(name, args, receipts):
            threads.append(threading.current_thread())
            receipts.append(('fixture', {'state': 'done'}))
            started.set()
            release.wait(3)
            return 'answer', False
        with patch.object(MCP, 'tool_call', side_effect=work), patch.object(MCP, 'send') as send, \
                patch.object(MCP, 'mark_delivered') as seen:
            MCP.handle({'id': 7, 'method': 'tools/call', 'params': {'name': 'council_result'}})
            self.assertTrue(started.wait(2))
            MCP.handle({'method': 'notifications/cancelled', 'params': {'requestId': 7}})
            release.set()
            threads[0].join(3)
        send.assert_not_called()
        seen.assert_not_called()

    def test_receipt_can_be_reclaimed_only_after_submitter_exits(self):
        body = {'request_id': 'f1-register-before-create', 'target': 'mock', 'prompt': 'question'}
        path = '/api/ask'
        file = Path(C._panel_request_file(body['request_id']))
        file.parent.mkdir(exist_ok=True)
        raw = json.dumps([path, body], ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        C.save_json(file, dict(request_id=body['request_id'], fingerprint=hashlib.sha256(raw.encode()).hexdigest(),
                               path=path, state='pending', phase='registered', pid=123, birth='A'))
        with patch.object(C, 'pid_alive', return_value=True), patch.object(C, 'pid_birth', return_value='A'):
            self.assertEqual(C._panel_submit(path, body, body.get)[0], 202)
        with patch.object(C, 'pid_alive', return_value=False), patch.object(C, '_panel_action', return_value={'ok': True}) as act:
            self.assertEqual(C._panel_submit(path, body, body.get)[0], 200)
            self.assertEqual(C._panel_submit(path, body, body.get)[0], 200)
            act.assert_called_once()

    def test_matching_disk_snapshot_clears_stale_fallback(self):
        with patch.object(C, 'PANEL_ON', True), patch.object(C, '_PANEL_FALLBACK', {}):
            self.assertTrue(C.write_panel())
            C._PANEL_FALLBACK[C.PANEL_DATA] = b'old'
            self.assertTrue(C.write_panel())
            self.assertNotIn(C.PANEL_DATA, C._PANEL_FALLBACK)

    def test_live_secondary_registration_wins_over_dead_primary(self):
        primary, secondary = dict(pid=1, port=1234, code='old'), dict(pid=2, port=2345, code='new')
        C.save_json(C.SERVER_FILE, primary)
        C.save_json(C.SERVER_FILE + '.local', secondary)
        with patch.object(C, 'pid_alive', side_effect=lambda pid: pid == 2), \
                patch.object(C, '_panel_identity', side_effect=lambda row: row == secondary):
            self.assertEqual(C._server_info(), secondary)

    def test_unsaved_quota_does_not_republish_or_immediately_retry(self):
        with patch.object(C, 'panel_state', return_value={}) as read:
            for _ in range(3):
                self.assertFalse(C._quota_pass({'codex'}, set()))
            self.assertEqual(read.call_count, 1)

    def test_read_receipts_survive_when_existing_results_exceed_limit(self):
        self.write_seen(1)
        with patch.object(C, 'SEEN_MAX', 2):
            ids = [self.record(name) for name in ('first', 'second', 'third')]
            for rid in ids:
                C.mark_seen([rid])
        self.assertEqual(set(C.read_seen()['ids']), set(ids))

    def test_title_check_rejects_journal_as_title(self):
        with patch.object(C, '_get_json', return_value={'results': [{'title': 'Environments', 'publication_year': 2020}]}):
            self.assertNotIn('✅', C.verify_ref('Lee, 2020, Thermal comfort in classrooms, Environments')[0])

    def test_new_completion_after_clock_rollback_remains_unread(self):
        self.write_seen(200)
        d = self.records / self.record('new', state='running')
        with patch.object(C.time, 'time', return_value=190):
            C.set_status(str(d), publish=False, state='done')
        summary = C.job_summary(str(d), C.DEFAULTS)
        self.assertTrue(C.is_unread(summary))
        C.mark_seen([d.name])
        self.assertFalse(C.is_unread(summary))

    def test_antigravity_timeout_uses_elapsed_time(self):
        elapsed = [0]
        with patch.object(C.time, 'monotonic', side_effect=lambda: elapsed[0]), \
                patch.object(C.time, 'time', side_effect=lambda: 500 + elapsed[0] - (60 if elapsed[0] else 0)), \
                patch.object(C.time, 'sleep', side_effect=lambda n: elapsed.__setitem__(0, elapsed[0] + n)), \
                patch.object(C, 'ag_alive', return_value=True), patch.object(C, 'ag_rows', return_value=[]), \
                self.assertRaises(C.CouncilError):
            C.ag_wait('fixture', -1, {}, 3, 120, 'marker')
        self.assertLessEqual(elapsed[0], 4)

    def test_quota_accounts_have_distinct_stable_labels(self):
        samples = [dict(account_id=a, used_5h=v, sampled_ts=100) for a, v in [('A', 10), ('B', 90)]]
        def labels(values):
            return {row['used']: row.get('account') for row in C.quota_view({'claude_quota': {'samples': values}}, 105)['claude']}
        first = labels(samples)
        self.assertEqual(first, labels(samples[::-1]))
        self.assertEqual(len(set(first.values())), 2)

    def test_bounded_body_deadline_uses_remaining_total_time(self):
        from unittest.mock import Mock
        handler = Mock()
        handler.rfile.read1.return_value = b'x'
        with patch.object(C.time, 'monotonic', side_effect=[0, 0, 1, 4]), self.assertRaises(TimeoutError):
            C.read_panel_body(handler, 8, timeout=3)
        self.assertEqual(handler.rfile.read1.call_count, 2)
        self.assertTrue(handler.close_connection)

    def test_locked_preview_file_has_retry_response(self):
        from unittest.mock import Mock
        handler = Mock(path='/面板数据.js')
        handler.demo_clock.return_value = None
        f = self.work / 'fixture.js'
        f.write_bytes(b'abc')
        with patch.object(preview, 'data_file', return_value=f), patch.object(Path, 'read_bytes', side_effect=PermissionError('busy')):
            preview.Preview.do_GET(handler)
        self.assertEqual(handler.send.call_args.args[0], 503)

    def test_numeric_doi_is_queried_for_chinese_title(self):
        with patch.object(C, '_get_json', return_value={'title': '示例积木组合指南', 'publication_year': 2020}) as search:
            verdict, _ = C.verify_ref('周，2020，示例积木组合指南，10.1234/2020.001')
        self.assertIn('doi:10.1234/2020.001', search.call_args.args[0])
        self.assertIn('✅', verdict)

    def test_opening_templates_match_number_of_opponents(self):
        for opening, _, _, _ in C.TEMPLATES.values():
            sent = C.three_way(C.tpl(opening))
            for singular in ('另一位顾问', '另一位研究者', '另一位审稿人'):
                self.assertNotIn(singular, sent)

    def test_localized_windows_and_shortcut_names_keep_internal_app_id(self):
        directory = self.work / 'shortcuts'
        directory.mkdir()
        with patch.object(C, 'IS_WIN', True), patch.object(C, 'shortcut_dirs', return_value=[str(directory)]), \
                patch.object(C, 'write_lnk') as save, patch.object(C.subprocess, 'run'), \
                patch.dict('sys.modules', {'win32com.shell': None}), patch.dict(os.environ, APPDATA=str(self.work)):
            for lang, brand, widget in [('zh', 'Roundbench', 'Roundbench 小窗'), ('en', 'Roundbench', 'Roundbench Widget'),
                                        ('ko', '라운드벤치', '라운드벤치 위젯')]:
                with self.subTest(lang=lang), patch.object(C, 'load_cfg', return_value={'panel': {'lang': lang}}):
                    self.assertEqual(C.app_name(), brand)
                    self.assertEqual(C.make_shortcuts(), [str(directory / (brand + '.lnk'))])
                    self.assertEqual(save.call_args.args[-1], 'AICouncil.Panel')
                    self.assertIn(brand, save.call_args.args[-2])
                    C.taskbar_startup(True)
                    self.assertEqual(Path(save.call_args.args[0]).stem, widget)
                    self.assertIn(brand, save.call_args.args[-1])
                    with patch('builtins.print') as output:
                        self.assertEqual(C.main(['version']), 0)
                    version = output.call_args.args[0]
                    self.assertTrue(version.startswith(f'{brand} v{C.VERSION}'))
                    if lang == 'zh':
                        self.assertIn('原名白宫', version)
                    denied = C.remote_denied_page()
                    self.assertIn(f'<title>{brand}</title>', denied)
                    self.assertIn(f'<html lang="{lang}">', denied)


class HttpTests(unittest.TestCase, CouncilEnv):
    setUp = test_panel_ask.PanelApiTests.setUp
    quit = test_panel_ask.PanelApiTests.quit
    post = test_panel_ask.PanelApiTests.post

    def test_single_record_purge_is_opt_in(self):
        with patch.object(C, 'delete_items', return_value={'dry_run': True}) as delete:
            for fields, expected in (({}, False), ({'purge': True}, True)):
                self.assertEqual(self.post('/api/delete', dict(records=['one'], dry_run=True, **fields))[0], 200)
                self.assertIs(delete.call_args.args[2], expected)
