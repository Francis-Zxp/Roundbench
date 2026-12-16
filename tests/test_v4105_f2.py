"""F2: interrupted turns, delivery receipts and topic publication, using only fixture engines."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import Mock, patch

import council as C
from test_seen import CouncilEnv
from test_v4105_backend import HUB, StartupEnv, real_cli

real_proc, real_wait = C.run_proc, C.ag_wait


class TurnTests(StartupEnv, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.multiple(C, PANEL_ON=False, AG_SETTLE=0, handoff_to=None, launch_antigravity=None))
        self.popen.side_effect = self.opened
        C.save_json(C.PANEL_STATE, dict(ag_models=C.ag_capabilities(['Gemini 4 Hydrogen (Medium)']),
                                        ag_models_ts=time.time()))

    def interrupted(self):
        jp = C.thread_paths(C.ensure_topic('topic'))[0]
        info = C.require_topic(jp)
        info['turns'] = [dict(engine='claude', question='first', answer='previous')]
        C.save_topic(jp, info)
        d = C.create_ask_job('antigravity', 'original', thread='topic')
        C.ag_wait.side_effect = C.CouncilError('interrupted')
        with self.assertRaisesRegex(C.CouncilError, 'interrupted'):
            C.run_job(d)
        C.ag_wait.side_effect = None
        ticket = C.require_topic(jp)['sessions']['antigravity']['pending']
        self.hub.return_value = dict(HUB, pid=202)
        self.cli.return_value = (0, {}, self.hub.return_value)
        self.cli.reset_mock()
        return jp, ticket

    def completed(self, ticket):
        C.ag_rows.return_value = [
            dict(type='USER_INPUT', step_index=0, content='[council-turn ' + ticket['turn'] + ']'),
            dict(type='PLANNER_RESPONSE', step_index=1, status='DONE', content='saved answer')]

    def test_history_retry_recovers_original_after_context_and_model_change(self):
        jp, ticket = self.interrupted()
        self.completed(ticket)
        self.rpc.return_value = {'clientModelConfigs': [{'label': 'Gemini 4 Hydrogen (Medium)'}]}
        C.save_json(C.PANEL_STATE, dict(ag_models=C.ag_capabilities(['Gemini 4 Hydrogen (Medium)']),
                                        ag_models_ts=time.time()))
        d = C.create_ask_job('antigravity', 'original', thread='topic')
        self.assertIn('saved answer', C.run_job(d))
        self.assertEqual(C.require_topic(jp)['sessions']['antigravity']['effort'], 'high')
        self.assertTrue(ticket['request_key'])
        self.cli.assert_not_called()

    def test_unreadable_or_unfinished_turn_never_expires_into_resend(self):
        jp, ticket = self.interrupted()
        info = C.require_topic(jp)
        session = info['sessions']['antigravity']
        session['pending']['sent_at'] = 1
        for conv, rows in [('new', None), ('new', []), (None, None)]:
            with self.subTest(conv=conv, rows=rows):
                session['id'] = conv
                C.save_topic(jp, info)
                C.ag_rows.return_value = rows
                with self.assertRaisesRegex(C.CouncilError, '没有重复投递'):
                    C.run_job(C.create_ask_job('antigravity', 'original', thread='topic'))
                self.assertEqual(C.require_topic(jp)['sessions']['antigravity']['pending']['turn'], ticket['turn'])
                self.assertTrue(all(c.args[0][0] == 'get-conversation-metadata' for c in self.cli.call_args_list))

    def test_legacy_ticket_with_uncertain_prompt_match_requires_reconciliation(self):
        jp, ticket = self.interrupted()
        info = C.require_topic(jp)
        info['sessions']['antigravity']['pending'].pop('request_key')
        C.save_topic(jp, info)
        self.completed(ticket)
        with self.assertRaisesRegex(C.CouncilError, '没有重复投递'):
            C.run_job(C.create_ask_job('antigravity', 'original', thread='topic'))
        self.assertFalse(any(c.args[0][0] in ('send-message', 'new-conversation') for c in self.cli.call_args_list))

    def test_repeat_preserves_requested_high_through_preview_and_cold_dispatch(self):
        source = C.create_ask_job('antigravity', 'q', model='gemini-4-hydrogen', effort='high')
        ref = Path(source).name
        preview = C.ask_preview(ref)
        self.assertEqual(preview['effort'], 'high')
        self.assertEqual(preview['models'][0]['efforts'], ['medium'])
        self.rpc.return_value = {'clientModelConfigs': [{'label': 'Gemini 4 Hydrogen (Medium)'},
                                                        {'label': 'Gemini 4 Hydrogen (High)'}]}
        with patch.object(C, 'spawn_runner'), patch.object(C, 'write_index'):
            out = C._panel_action('/api/ask', dict(ref=ref, prompt='q', again=True), lambda k: k == 'again')
        C.run_job(str(self.records / out['id']))
        self.assertEqual(self.cli.call_args.args[0][1], '--model=gemini-4-hydrogen-high')

    def test_host_disappearance_keeps_accepted_turn(self):
        with patch.object(C, 'ag_wait', side_effect=C.CouncilError('interrupted')):
            d = C.create_ask_job('antigravity', 'q', thread='topic')
            with self.assertRaises(C.CouncilError):
                C.run_job(d)
        with patch.object(C, 'ag_alive', return_value=False), patch.object(C.time, 'monotonic', side_effect=[0, 16]):
            with self.assertRaises(C.CouncilError) as caught:
                real_wait('new', -1, HUB, 100, 100, 'turn')
        self.assertNotIsInstance(caught.exception, C.AgStopped)

    def debate(self, b='mock'):
        return C.create_debate_job('question', a='antigravity', b=b, moderator='none', rounds=0, verify=False)

    def test_retry_recovers_uncheckpointed_debate_answer(self):
        d = self.debate()
        C.ag_wait.side_effect = C.CouncilError('interrupted')
        with self.assertRaises(C.CouncilError):
            C.run_job(d)
        marker = self.cli.call_args.args[0][-1].splitlines()[1]
        self.completed({'turn': marker.split()[1][:-1]})
        C.ag_wait.side_effect = None
        C.run_job(d)
        self.assertEqual(C.rjson(Path(d, 'round-0.json'))['甲']['text'], 'saved answer')
        self.assertEqual(sum(c.args[0][0] == 'new-conversation' for c in self.cli.call_args_list), 1)

    def test_recovered_speech_keeps_its_model_when_next_catalog_changes(self):
        d = self.debate()
        C.ag_wait.side_effect = C.CouncilError('interrupted')
        with self.assertRaises(C.CouncilError):
            C.run_job(d)
        marker = self.cli.call_args.args[0][-1].splitlines()[1]
        self.completed({'turn': marker.split()[1][:-1]})
        self.rpc.return_value = {'clientModelConfigs': [{'label': 'Gemini 4 Hydrogen (Medium)'}]}
        C.ag_wait.side_effect = None
        C.run_job(d)
        speech = C.rjson(Path(d, 'round-0.json'))['甲']
        self.assertEqual((speech['text'], speech['effort']), ('saved answer', 'high'))
        self.assertNotIn(' · medium', Path(d, 'summary.md').read_text(encoding='utf-8'))

    def test_next_round_uses_the_recovered_session_not_an_older_checkpoint(self):
        d = C.create_debate_job('question', a='antigravity', b='mock', moderator='none', rounds=2, verify=False)
        medium = {'clientModelConfigs': [{'label': 'Gemini 4 Hydrogen (Medium)'}]}
        def reply(args, *a, **kw):
            if args[0] == 'new-conversation':
                self.rpc.return_value = medium
                conv = 'first' if 'high' in args[1] else 'second'
                return 0, {'response': {'newConversation': {'conversationId': conv}}}, HUB
            return 0, {'response': {'sendMessage': True}}, HUB
        self.cli.side_effect = reply
        C.ag_wait.side_effect = [('first answer', {}, []), C.CouncilError('interrupted')]
        with self.assertRaises(C.CouncilError):
            C.run_job(d)
        marker = self.cli.call_args.args[0][-1].splitlines()[1]
        self.completed({'turn': marker.split()[1][:-1]})
        C.ag_wait.side_effect = None
        C.run_job(d)
        self.assertEqual(self.cli.call_args.args[0][:2], ['send-message', 'second'])

    def test_pending_answer_available_locally_needs_no_host_or_cli(self):
        jp, ticket = self.interrupted()
        self.completed(ticket)
        self.hub.side_effect = C.CouncilError('offline')
        self.popen.side_effect = PermissionError('must not launch')
        self.popen.reset_mock()
        d = C.create_ask_job('antigravity', 'original', thread='topic')
        self.assertIn('saved answer', C.run_job(d))
        self.popen.assert_not_called()
        self.cli.assert_not_called()

    def test_partial_retry_uses_checkpoint_in_choices_and_summary(self):
        d = self.debate()
        C.call_mock.side_effect = C.CouncilError('retry only B')
        with self.assertRaises(C.CouncilError):
            C.run_job(d)
        C.call_mock.side_effect = None
        C.run_job(d)
        self.cli.assert_called_once()
        self.assertNotIn(' · medium', Path(d, 'summary.md').read_text(encoding='utf-8'))
        self.assertIn('high', str(C.read_job_status(d)['choice_lines']))
        self.assertEqual(C.rjson(Path(d, 'job.json'))['a']['effort'], 'medium')

    def test_debate_partial_and_all_failures_publish_per_seat_start_errors(self):
        for b in ('mock', 'antigravity'):
            with self.subTest(b=b), patch.object(C, 'ensure_ag_ready', side_effect=C.AgStartupError(code='exit', value=17)):
                d = self.debate(b)
                with self.assertRaises(C.CouncilError):
                    C.run_job(d)
                expected = ['甲'] if b == 'mock' else ['甲', '乙']
                st = C.read_job_status(d)
                for row in (st, C.job_summary(d, C.load_cfg()), next(r for r in C.build_index()['records'] if r['id'] == Path(d).name)):
                    self.assertEqual([(e['seat'], e['start_error_code'], e['start_error_value']) for e in row['seat_errors']],
                                     [(n, 'exit', 17) for n in expected])
                self.assertEqual(C.rjson(Path(d, 'round-0.json'))['甲']['start_error_value'], 17)


class DeliveryTests(StartupEnv, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.opened()
        self.enterContext(patch.multiple(C, PANEL_ON=False, focus_antigravity=Mock(), is_preview=Mock(return_value=False)))

    def submit(self, rid):
        return C._panel_submit('/api/handoff', dict(request_id=rid, target='antigravity', brief='brief'), lambda k: False)

    def test_preparation_errors_are_retryable_and_preserve_written_draft(self):
        for name, value in [('save_handoff_file', PermissionError('save')), ('ensure_ag_ready', PermissionError('lock')),
                            ('windows_cmd_units', C.AG_CMDLINE_LIMIT + 1), ('ag_project_id', C.CouncilError('project'))]:
            with self.subTest(name=name), patch.object(C, name, side_effect=value if isinstance(value, Exception) else None,
                                                        return_value=value):
                status, result = self.submit(name)
                self.assertEqual((status, result['state']), (400, 'unsent'))
                if name != 'save_handoff_file':
                    self.assertTrue(Path(result['draft_path']).is_file())
                self.assertEqual(self.submit(name), (status, result))
        self.cli.assert_not_called()

    def test_rejection_and_ambiguous_response_are_distinct(self):
        for error, expected in [('InvalidArgument', 400), ('unsupported model', 400), ('connection lost', 503),
                                ('quota service unavailable', 503), ('model service unavailable', 503)]:
            self.cli.return_value = (1, {'error': error}, HUB)
            with self.subTest(error=error):
                code, result = self.submit(error.replace(' ', '-'))
                self.assertEqual((code, result['state']), (expected, 'unsent' if expected == 400 else 'unconfirmed'))
                self.assertTrue(Path(result['draft_path']).is_file())

    def test_client_creation_and_post_creation_wait_errors(self):
        proc = Mock(stdin=io.BytesIO(), stdout=io.BytesIO(), stderr=io.BytesIO())
        proc.wait.side_effect = PermissionError('wait')
        with patch.object(C, 'ag_cli', real_cli), patch.object(C, 'run_proc', wraps=real_proc), \
                patch.object(C, '_WindowsModelProcess', side_effect=[PermissionError('create'), proc]), \
                patch.object(C, 'child_env', return_value={}), patch.object(C.subprocess, 'Popen', side_effect=AssertionError):
            first, second = self.submit('create'), self.submit('wait')
            self.assertEqual((first[0], second[0]), (400, 503))
            self.assertEqual((first[1]['state'], second[1]['state']), ('unsent', 'unconfirmed'))
            proc.wait.assert_called_once()

    def test_post_create_cleanup_error_is_not_retryable(self):
        def cleanup(args, cwd, env, lifetime, created):
            created()
            raise PermissionError('post-create cleanup')
        with patch.object(C, 'ag_cli', real_cli), patch.object(C, 'run_proc', wraps=real_proc), \
                patch.object(C, '_WindowsModelProcess', side_effect=cleanup), patch.object(C, 'child_env', return_value={}):
            code, result = self.submit('cleanup')
            self.assertEqual((code, result['state']), (503, 'unconfirmed'))

    def test_final_receipt_failure_does_not_reverse_delivery(self):
        save = C.save_json
        def fail(file, value):
            if value.get('state') == 'done' and value.get('request_id') == 'receipt':
                raise PermissionError('final')
            return save(file, value)
        with patch.object(C, 'save_json', fail):
            self.assertEqual(self.submit('receipt')[1]['state'], 'delivered')
        replay = self.submit('receipt')
        self.assertEqual((replay[0], replay[1]['state']), (200, 'delivered'))
        self.cli.assert_called_once()

    def test_delivered_is_final_even_when_focus_or_history_fails(self):
        for name in ('focus_antigravity', 'note_handoff', 'topic_flow', 'handoff_result_text'):
            with self.subTest(name=name), patch.object(C, name, side_effect=OSError('late')):
                status, result = self.submit(name)
                self.assertEqual((status, result['state'], result['conv']), (200, 'delivered', 'new'))
                self.assertEqual(self.submit(name), (status, result))
        self.assertEqual(self.cli.call_count, 4)

    def test_duplicate_during_dispatch_and_after_completion_creates_one_conversation(self):
        started, release = threading.Event(), threading.Event()
        def send(*args, **kwargs):
            started.set()
            release.wait(5)
            return self.cli.return_value
        self.cli.side_effect = send
        with ThreadPoolExecutor(2) as pool:
            future = pool.submit(self.submit, 'one')
            try:
                self.assertTrue(started.wait(3))
                other = pool.submit(self.submit, 'one')
                with self.assertRaises(TimeoutError):
                    other.result(.15)
                self.assertEqual(C.rjson(C._panel_request_file('one'))['state'], 'pending')
            finally:
                release.set()
            result = future.result()
            self.assertEqual(other.result(), result)
        self.assertEqual(result[0], 200)
        self.assertEqual(result, self.submit('one'))
        self.cli.assert_called_once()


class TopicTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        self.enterContext(patch.object(C, 'HOME', str(self.root)))
        for name in ('good', 'bad'):
            C.save_json(self.topics / (name + '.json'), dict(name=name, sessions={}, updated='2026'))

    def read(self, file):
        return json.loads(Path(file).read_text(encoding='utf-8').partition('=')[2].strip().rstrip(';'))

    def test_invalid_topic_cannot_block_real_stats_add_and_remove(self):
        C.save_json(self.topics / 'bad.json', dict(name='bad', sessions={}, updated=1))
        for name in ('add', 'replace'):
            self.record(name, thread='good')
            if name == 'replace':
                (self.records / 'add').rename(self.work / 'add')
            self.assertTrue(C.write_index(strict=True))
            self.assertTrue(C.write_panel())
            self.assertEqual([t['key'] for t in self.read(C.PANEL_DATA)['threads']], ['good'])
            self.assertEqual([t['key'] for t in self.read(C.PANEL_INDEX)['topics']], ['good'])
            self.assertEqual([r['i'] for r in self.read(C.PANEL_STATS)['records']], [name])
        self.assertIn('bad.json', (self.work / '面板发布.log').read_text(encoding='utf-8'))

    def test_deleted_file_and_topic_specific_exception_are_isolated(self):
        sig, mtime = C._plain_sig, os.path.getmtime
        def disappearing(path):
            if str(path).endswith('bad.json'):
                raise FileNotFoundError(path)
            return mtime(path)
        def broken(path):
            if str(path).endswith('bad.json'):
                raise RuntimeError('fixture')
            return sig(path)
        with patch.object(os.path, 'getmtime', disappearing), patch.object(C, '_plain_sig', broken):
            self.assertTrue(C.write_panel())
            self.assertEqual([t['key'] for t in self.read(C.PANEL_DATA)['threads']], ['good'])
            self.assertEqual([t['key'] for t in C.build_index()['topics']], ['good'])

    def test_non_encodable_topic_cannot_break_publication(self):
        (self.topics / 'bad.json').write_text(json.dumps(dict(name='\ud800', sessions={})), encoding='utf-8')
        self.assertTrue(C.write_panel())
        self.assertTrue(C.write_index(strict=True))
        self.assertEqual([r['key'] for r in self.read(C.PANEL_INDEX)['topics']], ['good'])

    def test_redirected_topic_root_is_not_enumerated(self):
        outside = self.root / 'outside'
        outside.mkdir()
        C.save_json(outside / 'trap.json', dict(name='trap', sessions={}))
        real = os.path.realpath
        def redirect(path, **kw):
            return str(outside) if str(path) == C.TOPIC_DIR else real(path, **kw)
        with patch.object(os.path, 'realpath', redirect):
            self.assertEqual(C.build_index()['topics'], [])
            self.assertTrue(C.write_panel())
            self.assertEqual(self.read(C.PANEL_DATA)['threads'], [])
