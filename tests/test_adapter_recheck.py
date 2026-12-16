import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import council as C
from test_seen import CouncilEnv


class AdapterRecheckTests(unittest.TestCase):
    def test_windows_codex_sandbox_config_and_prompt(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, CODEX_HOME=directory), \
                patch.multiple(C, IS_WIN=True, find_codex=lambda: ['codex'], child_env=lambda _: {}):
            config = Path(directory, 'config.toml')
            for content, expected in ((None, 'unelevated'), ('[windows]\nsandbox="elevated"', 'elevated'),
                                      ('[other]\nname="test"', 'unelevated'), ('[broken', 'unelevated')):
                if content is not None:
                    config.write_text(content, encoding='utf-8')
                def run(args, prompt, *rest):
                    overrides = [v for k, v in zip(args, args[1:]) if k == '-c']
                    self.assertIn('windows.sandbox=' + expected, overrides)
                    self.assertIn('allow_login_shell=false', overrides)
                    self.assertIn('--ignore-user-config', args)
                    self.assertEqual(prompt, C.CODEX_WIN_HINT + 'question')
                    Path(args[args.index('-o') + 1]).write_text('answer', encoding='utf-8')
                    return 0, '', ''
                with self.subTest(config=content), patch.object(C, 'run_proc', run):
                    C.call_codex('question', 'model', 'high', cwd=directory, log_path=str(config) + '.log')

    def test_non_windows_codex_omits_windows_overrides_and_hint_on_resume(self):
        with tempfile.TemporaryDirectory() as directory, patch.multiple(C, IS_WIN=False, find_codex=lambda: ['codex'],
                child_env=lambda _: {}, codex_windows_sandbox=lambda: self.fail('Windows config consulted')):
            def run(args, prompt, *rest):
                self.assertIn('resume', args)
                self.assertFalse(any('windows.sandbox' in v or 'allow_login_shell' in v for v in args))
                self.assertEqual(prompt, 'question')
                Path(args[args.index('-o') + 1]).write_text('answer', encoding='utf-8')
                return 0, '', ''
            with patch.object(C, 'run_proc', run):
                C.call_codex('question', 'model', 'high', 'session', cwd=directory, log_path=directory + '/call.log')

    def test_claude_web_grants_match_available_tools(self):
        with tempfile.TemporaryDirectory() as directory, patch.multiple(C, claude_command=lambda: ['claude'],
                claude_env=lambda _: {}, note_claude_login=lambda _: None):
            for web in (False, True):
                with self.subTest(web=web), patch.object(C, 'run_proc', return_value=(
                        0, '{"type":"result","result":"ok"}', '')) as run:
                    C.call_claude('q', 'model', 'high', web=web, cwd=directory)
                    args = run.call_args.args[0]
                    self.assertEqual('--allowedTools' in args, web)
                    self.assertEqual('WebSearch' in args[args.index('--tools') + 1].split(','), web)
                    if web:
                        self.assertEqual(args[args.index('--allowedTools') + 1], 'WebSearch,WebFetch')

    def test_claude_stream_keeps_final_answer_and_only_numeric_usage_in_log(self):
        def stream(args, prompt, cwd, env, timeout, log, on_line, *, final_line):
            self.assertIn('--include-partial-messages', args)
            self.assertIsNone(log)
            rows = [{'type': 'stream_event', 'event': {'type': 'content_block_start', 'content_block': {'type': 'text'}}},
                    {'type': 'assistant', 'message': {'content': [{'thinking': 'private-thought' * 4000}]}},
                    {'type': 'result', 'result': 'final-answer', 'session_id': 'session',
                     'usage': {'input_tokens': 13, 'output_tokens': 'private'}, 'irrelevant': 'private-tool-result'}]
            selected = []
            for row in rows:
                line = json.dumps(row)
                on_line(line)
                result = final_line(line.encode())
                if result is not None:
                    selected.append(result.decode())
            self.assertEqual(len(selected), 1)
            return 0, selected[0], 'private-stderr'

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, 'call.log')
            events = []
            def observe(line):
                events.extend(C.activity_events('claude', json.loads(line)))
            with (patch.object(C, 'claude_command', return_value=['mock']), patch.object(C, 'run_proc', stream),
                  patch.object(C, 'claude_partial_messages', return_value=True),
                  patch.object(C, 'claude_env', return_value={}), patch.object(C, 'note_claude_login')):
                result = C.call_claude('private-prompt', 'opus', 'high', cwd=tmp, log_path=path, on_line=observe)
            self.assertEqual((result['text'], result['session_id']), ('final-answer', 'session'))
            self.assertEqual(events, [('write', '', None)])
            log = path.read_text(encoding='utf-8')
            self.assertEqual(json.loads(log)['usage'], {'input_tokens': 13})
            self.assertNotIn('private', log)
            self.assertNotIn(result['text'], log)

    def test_claude_earlier_auth_error_cannot_change_login_when_final_reason_missing(self):
        events = [{'type': 'assistant', 'error': 'authentication_failed'}, {'type': 'result', 'is_error': True}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(C, 'claude_command', return_value=['fake']), \
                patch.object(C, 'claude_env', return_value={}), patch.object(C, 'note_claude_login') as login, \
                patch.object(C, 'run_proc', return_value=(1, '\n'.join(map(json.dumps, events)), 'HTTP 401')):
            with self.assertRaises(C.CouncilError):
                C.call_claude('prompt', 'opus', 'high', cwd=tmp)
            login.assert_not_called()

    def test_claude_login_waits_for_concurrent_quota_commit(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(C, 'PANEL_STATE', str(Path(tmp, 'state.json'))):
            started, completed = threading.Event(), threading.Event()
            def login():
                started.set()
                C.note_claude_login(True)
                completed.set()
            with C.edit_panel_state() as state:
                worker = threading.Thread(target=login)
                worker.start()
                self.assertTrue(started.wait(2))
                self.assertFalse(completed.wait(.1))
                state['antigravity'] = {'weekly': .72}
            worker.join(5)
            self.assertFalse(worker.is_alive())
            stored = C.rjson(C.PANEL_STATE)
            self.assertEqual(stored['antigravity'], {'weekly': .72})
            self.assertTrue(stored['claude_logged_in'])


class RawCodexTests(CouncilEnv, unittest.TestCase):
    def test_cli_raw_sends_the_question_without_the_windows_hint(self):
        self.setUpEnv()
        def run(args, prompt, *rest):
            self.assertEqual(prompt, 'raw question')
            self.assertIn('windows.sandbox=unelevated', args)
            Path(args[args.index('-o') + 1]).write_text('answer', encoding='utf-8')
            return 0, '', ''
        with patch.multiple(C, PANEL_ON=False, VERBOSE=False, cli_origin=lambda _: None,
                            engine_cwd=lambda _: str(self.work), find_codex=lambda: ['codex'],
                            codex_windows_sandbox=lambda: 'unelevated', run_proc=run, child_env=lambda _: {}), \
                patch.object(C, 'call_codex', wraps=C.call_codex) as adapter:
            if not C.IS_WIN:
                self.skipTest('Windows CLI configuration')
            self.assertEqual(C.main(['ask', 'codex', 'raw question', '--raw']), 0)
            adapter.assert_called_once()


class AntigravityTopicDeliveryTests(CouncilEnv, unittest.TestCase):
    def setUp(self):
        self.setUpEnv()
        p = patch.multiple(C, AG_DIR=str(self.work / 'ag'), WIN_DIR=str(self.work / 'windows'), PANEL_ON=False,
                           ag_exe=lambda *a, **kw: 'fixture.exe', ag_hub=lambda deadline=None: {}, ag_project_id=lambda *args: None,
                           ag_rpc=lambda *a, **kw: {'clientModelConfigs': [{'label': 'Gemini 4 Hydrogen (Medium)'}]},
                           PANEL_STATE=str(self.work / 'state.json'))
        p.start()
        self.addCleanup(p.stop)
        self.topic = 'delivery fixture'
        self.jp = C.thread_paths(self.topic)[0]

    def ask(self, text):
        return C.run_job(C.create_ask_job('antigravity', text, thread=self.topic))

    def session(self):
        return C.require_topic(self.jp)['sessions'].get('antigravity')

    def test_pending_save_failure_stops_dispatch_and_launch_failure_restores_existing_binding(self):
        original_save = C.save_topic
        def fail_ticket(path, topic):
            if (topic['sessions'].get('antigravity') or {}).get('pending'):
                raise C.CouncilError('ticket write failed')
            original_save(path, topic)
        with patch.object(C, 'ag_cli') as cli, patch.object(C, 'save_topic', fail_ticket):
            with self.assertRaisesRegex(C.CouncilError, 'ticket write failed'):
                self.ask('first')
            cli.assert_not_called()
        self.assertIsNone(self.session())

        previous = {'id': 'existing', 'cwd': C.engine_cwd('antigravity'), 'notes_seen': 0}
        topic = C.require_topic(self.jp)
        topic['sessions']['antigravity'] = previous
        original_save(self.jp, topic)
        def failed_client(args, *pos, **kw):
            if args[0] == 'get-conversation-metadata':
                return 0, {}, {}
            self.assertEqual(args[:2], ['send-message', 'existing'])
            self.assertEqual(self.session()['pending']['delivery'], 'unknown')
            raise C.AgNotStarted('client could not start')
        with patch.object(C, 'ag_cli', failed_client):
            with self.assertRaisesRegex(C.CouncilError, 'client could not start'):
                self.ask('follow-up')
        self.assertEqual(self.session(), previous)

    def test_new_runner_reconciles_lost_first_receipt_and_stays_in_same_conversation(self):
        log = Path(C.AG_DIR, 'brain', 'accepted', '.system_generated', 'logs', 'transcript_full.jsonl')
        log.parent.mkdir(parents=True)
        def lose_receipt(args, *pos, **kw):
            self.assertEqual(args[0], 'new-conversation')
            session = self.session()
            self.assertIsNone(session['id'])
            self.assertEqual(session['pending']['delivery'], 'unknown')
            self.assertIn(f'[council-turn {session["pending"]["turn"]}]', args[-1])
            lines = [{'type': 'USER_INPUT', 'step_index': 0, 'content': args[-1].replace('\n', '\r\n')},
                     {'type': 'PLANNER_RESPONSE', 'step_index': 1, 'status': 'DONE', 'content': 'first answer'}]
            log.write_text(''.join(json.dumps(row) + '\n' for row in lines), encoding='utf-8')
            raise C.CouncilError('receipt lost')
        with patch.object(C, 'ag_cli', lose_receipt), self.assertRaisesRegex(C.CouncilError, 'receipt lost'):
            self.ask('first')
        sent = []
        def resume(args, *pos, **kw):
            sent.append(args[:2])
            return 0, {'response': {'sendMessage': True}}, {}
        with patch.object(C, 'AG_SETTLE', 0), patch.object(C, 'ag_cli', resume), \
                patch.object(C, 'ag_wait', return_value=('follow-up answer', {}, [])):
            self.assertIn('follow-up answer', self.ask('follow-up'))
        self.assertEqual(sent, [['get-conversation-metadata', 'accepted'], ['send-message', 'accepted']])
        self.assertEqual(self.session()['id'], 'accepted')
        self.assertNotIn('pending', self.session())


class DebateProgressTests(CouncilEnv, unittest.TestCase):
    def test_partial_round_only_counts_submitted_answers(self):
        self.setUpEnv()
        counts = []
        original = C.set_status
        def status(directory, **values):
            original(directory, **values)
            detail = values.get('progress_detail', {})
            if detail.get('stage') == 'round' and '/' in values.get('progress', ''):
                counts.append((values['progress'].split()[-1], detail['done']))
        def answer(p, prompt, **kw):
            if p.engine == 'claude':
                raise C.CouncilError('fixture failure')
            return {'text': 'submitted'}
        with patch.multiple(C, PANEL_ON=False, codex_weekly_used=lambda: None, set_status=status), patch.object(C.Participant, 'ask', answer):
            d = C.create_debate_job('部分交稿', rounds=0, a='codex', b='claude', moderator='none', verify=False)
            with self.assertRaises(C.CouncilError):
                C.run_job(d)
            self.assertEqual(C.read_job_status(d)['progress_detail'], {'stage': 'partial', 'round': 0, 'done': 1, 'total': 2})
            self.assertEqual(len(counts), 2)
            self.assertTrue(all(text == f'{done}/2' for text, done in counts), counts)

    def test_round_progress_is_available_in_status_and_summary(self):
        self.setUpEnv()
        original = C.set_status
        observed = []
        def status(directory, **values):
            original(directory, **values)
            if values.get('progress_detail', {}).get('stage') == 'round':
                observed.append(C.job_summary(directory, C.DEFAULTS)['progress_detail'])
        with patch.multiple(C, PANEL_ON=False, codex_weekly_used=lambda: None, set_status=status), \
                patch.object(C.Participant, 'ask', return_value={'text': '【分歧状态】仍有分歧：证据不足'}):
            d = C.create_debate_job('核对进度', rounds=1, a='codex', b='claude', moderator='none', verify=False)
            C.run_job(d)
            final = C.read_job_status(d)
            self.assertEqual(final['progress_detail'], {'stage': 'done'})
            self.assertEqual([e['k'] for e in final['flow']].count('challenge'), 2)
            self.assertEqual(observed, [{'stage': 'round', 'round': number, 'done': done, 'total': 2}
                                        for number in (0, 1) for done in (0, 1, 2)])


if __name__ == '__main__':
    unittest.main()
